"""心率异常值过滤。

背景：C# V17 的 OnHrValueChanged 只做了 ``25 <= v <= 230`` 的物理范围筛选。
Python 版保留这条硬范围，同时新增「跳变识别 + 连续确认」的抗伪影逻辑：
手环在晃动、摘戴、接触不良时会偶尔吐出一个离群的瞬时尖刺，直接透传会
污染 90 秒曲线，后续还会污染 HRV 指标和特效联动（爆星档位音乐被误触发等）。

规则（默认参数，可按需构造调整）：
  1. 硬范围：bpm < 25 或 > 230 → 拒绝（reason: below_min / above_max），与 C# 一致。
  2. 正常样本：与最近已接受样本的中位数（基线）相差 <= jump_limit（默认 20）→ 接受。
  3. 疑似跳变：相差 > jump_limit → 先拒绝（reason: jump），记为「待确认」。
       · 下一个样本回到基线附近 → 它是伪影尖刺，丢弃待确认项，正常样本照常接受；
       · 下一个样本仍落在前一个待确认值附近（相差 <= jump_limit）→ 连续 confirm_needed
         个（默认 2）一致的样本说明心率水平真的变了（运动开始、起身、受惊等），接受并把
         基线整体切到新水平。
  4. 间隔超过 gap_reset_s（默认 10 秒）没有收到范围内样本 → 清空基线重新开始
     （重连后心率水平可能完全不同，不能拿旧基线去卡新数据）。
  5. 连接成功建立时由控制器调用 reset() 清空基线（与 C# 连接时 hist.Clear() 对齐）。
"""

from __future__ import annotations

import statistics
import time
from collections import deque
from dataclasses import dataclass

from .protocol import MAX_VALID_BPM, MIN_VALID_BPM

REASON_OK = "ok"
REASON_BELOW_MIN = "below_min"
REASON_ABOVE_MAX = "above_max"
REASON_JUMP = "jump"


@dataclass(frozen=True)
class FilterResult:
    accepted: bool
    raw_bpm: int
    bpm: int | None       # 接受时为输出值（策略是原值透传），拒绝时为 None
    reason: str           # "ok" | "below_min" | "above_max" | "jump"


class HeartRateFilter:
    def __init__(
        self,
        *,
        min_bpm: int = MIN_VALID_BPM,
        max_bpm: int = MAX_VALID_BPM,
        window: int = 5,
        jump_limit: int = 20,
        confirm_needed: int = 2,
        gap_reset_s: float = 10.0,
    ) -> None:
        if min_bpm >= max_bpm:
            raise ValueError("min_bpm must be < max_bpm")
        if window < 1:
            raise ValueError("window must be >= 1")
        if confirm_needed < 1:
            raise ValueError("confirm_needed must be >= 1")
        self.min_bpm = int(min_bpm)
        self.max_bpm = int(max_bpm)
        self.window = int(window)
        self.jump_limit = int(jump_limit)
        self.confirm_needed = int(confirm_needed)
        self.gap_reset_s = float(gap_reset_s)

        self._accepted: deque[int] = deque(maxlen=self.window)
        self._pending: list[int] = []
        self._last_mono: float | None = None

        # 统计（只增不减，供诊断 / 探针输出）
        self.accepted_count = 0
        self.rejected_range = 0
        self.rejected_jump = 0
        self.last_reject_reason: str | None = None

    # ---------------- 查询 ----------------
    @property
    def baseline(self) -> tuple[int, ...]:
        """最近已接受的样本（最多 window 个），用于诊断/测试。"""
        return tuple(self._accepted)

    @property
    def pending(self) -> tuple[int, ...]:
        """尚未确认的疑似跳变值。"""
        return tuple(self._pending)

    # ---------------- 控制 ----------------
    def reset(self) -> None:
        """清空基线与待确认项（重连成功时调用）。统计计数保留。"""
        self._accepted.clear()
        self._pending.clear()
        self._last_mono = None

    # ---------------- 主入口 ----------------
    def feed(self, bpm: int, now: float | None = None) -> FilterResult:
        """送入一个原始心率值；now 为单调时钟秒（默认取 time.monotonic()）。"""
        value = int(bpm)
        mono = time.monotonic() if now is None else float(now)

        # 1) 物理范围（与 C# 的 25~230 硬范围一致）
        if value < self.min_bpm:
            return self._reject(value, REASON_BELOW_MIN)
        if value > self.max_bpm:
            return self._reject(value, REASON_ABOVE_MAX)

        # 2) 长时间没有范围内样本：重新建立基线
        if self._last_mono is not None and mono - self._last_mono > self.gap_reset_s:
            self._accepted.clear()
            self._pending.clear()
        self._last_mono = mono

        # 3) 还没有基线 → 第一个样本直接接受
        if not self._accepted:
            return self._accept(value)

        # 4) 与基线中位数比较
        base = statistics.median(self._accepted)
        if abs(value - base) <= self.jump_limit:
            self._pending.clear()
            return self._accept(value)

        # 5) 疑似跳变：看是否与此前的待确认值一致（持续处于新水平 = 真实变化）
        if self._pending and abs(value - self._pending[-1]) <= self.jump_limit:
            self._pending.append(value)
        else:
            self._pending = [value]

        if len(self._pending) >= self.confirm_needed:
            # 连续多个一致的样本 → 判定为真实的心率水平变化：基线整体切到新水平
            confirmed = list(self._pending)
            self._pending.clear()
            self._accepted.clear()
            self._accepted.extend(confirmed)   # 末尾元素就是当前 value
            self.accepted_count += 1
            return FilterResult(True, value, value, REASON_OK)

        return self._reject(value, REASON_JUMP)

    # ---------------- 内部 ----------------
    def _accept(self, value: int) -> FilterResult:
        self._accepted.append(value)
        self.accepted_count += 1
        return FilterResult(True, value, value, REASON_OK)

    def _reject(self, value: int, reason: str) -> FilterResult:
        if reason == REASON_JUMP:
            self.rejected_jump += 1
        else:
            self.rejected_range += 1
        self.last_reject_reason = reason
        return FilterResult(False, value, None, reason)