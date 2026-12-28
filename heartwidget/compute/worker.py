"""中层计算线程：消费底层 HeartRateEvent，产出 HRV 指标 + 双模式状态。"""

from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Callable

from .hrv import HRVCalculator, HRVMetrics
from .state import ComputeState, STATE_MODE_ZONE, evaluate
from .zones import ZONE_NAMES

logger = logging.getLogger(__name__)


class ComputeWorker(threading.Thread):
    """独立线程 heartwidget-compute：提交样本 → 计算 → on_result(state) → 更新 latest()。"""

    def __init__(
        self,
        *,
        mode: str = STATE_MODE_ZONE,
        zone_names: tuple[str, ...] = ZONE_NAMES,
        on_result: Callable[[ComputeState], None] | None = None,
        monitor=None,
    ) -> None:
        super().__init__(name="heartwidget-compute", daemon=True)
        self._queue: queue.Queue = queue.Queue(maxsize=512)
        self._stop_event = threading.Event()
        self._calculator = HRVCalculator()
        self._lock = threading.Lock()
        self._latest: ComputeState | None = None
        self._mode = mode
        self._zone_names = tuple(zone_names)
        self._on_result = on_result
        self._monitor = monitor
        self._last_bpm = 0
        self.dropped_samples = 0  # 队列满时丢弃的样本数（用于健康诊断）

    @property
    def monitor(self):
        return self._monitor

    # ---- 任意线程调用 ----
    def submit(self, sample) -> None:
        """sample: heartwidget.data.models.HeartSample（或带 mono/bpm 属性的对象）。"""
        try:
            rr = tuple(getattr(sample, "rr_intervals_ms", ()) or ())
            wall = float(getattr(sample, "timestamp", time.time()) or time.time())
            self._queue.put_nowait((float(sample.mono), int(sample.bpm), rr, wall))
        except queue.Full:
            self.dropped_samples += 1
            # 不再静默丢弃：第 1 次以及之后每 200 条打印一次告警，避免刷屏
            if self.dropped_samples == 1 or self.dropped_samples % 200 == 0:
                logger.warning(
                    "计算队列已满（容量 %d），已累计丢弃 %d 条样本",
                    self._queue.maxsize, self.dropped_samples,
                )

    def set_mode(self, mode: str) -> None:
        with self._lock:
            self._mode = mode

    def set_zone_names(self, names) -> None:
        with self._lock:
            self._zone_names = tuple(names)

    def reset(self) -> None:
        """连接重置（连接成功/断开时由上层调用）。"""
        with self._lock:
            self._calculator.reset()
            self._last_bpm = 0
            self._latest = None
            monitor = self._monitor
        if monitor is not None:
            try:
                monitor.reset_stream()
            except Exception:
                logger.exception("MonitorRuntime reset 异常")

    def latest(self) -> ComputeState | None:
        with self._lock:
            return self._latest

    def stop(self, timeout: float = 5.0) -> bool:
        """请求线程退出并等待收尾；返回线程是否已在超时内结束（供上层判断能否安全关库）。"""
        self._stop_event.set()
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        if self.is_alive() and threading.current_thread() is not self:
            self.join(timeout=max(0.0, float(timeout)))
        return not self.is_alive()

    # ---- 线程主体 ----
    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                item = self._queue.get(timeout=0.25)
            except queue.Empty:
                continue
            if item is None:
                break
            mono, bpm, rr, wall = item
            try:
                monitor = self._monitor
                if monitor is not None:
                    # 生产路径：HRV / 频域 / 状态评估全部由 MonitorRuntime 统一计算，
                    # 这里只做队列转发，不再维护第二套 HRVCalculator + evaluate（省一半 CPU）。
                    try:
                        monitor.add_sample(mono, bpm, rr, wall=wall)
                    except Exception:
                        logger.exception("MonitorRuntime 采样异常")
                    continue
                with self._lock:
                    self._calculator.add(mono, bpm, rr)
                    metrics: HRVMetrics = self._calculator.compute()
                    mode = self._mode
                    names = self._zone_names
                state = evaluate(mode, bpm, metrics, names)
                with self._lock:
                    self._latest = state
                callback = self._on_result
                if callback is not None:
                    try:
                        callback(state)
                    except Exception:
                        logger.exception("ComputeWorker 回调异常")
            except Exception:
                logger.exception("ComputeWorker 计算异常")