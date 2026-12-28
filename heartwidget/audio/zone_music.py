"""区间音乐管理：五档自动切歌 / 循环 / 开关 / DIY 五档阈值播放 / Ctrl+Alt+P 暂停继续。

规则与 V17 一致：
  • 任意一档 zoneon 为 1 → 五档模式：按当前心率档位播放该档音乐（zoneon=0 的档位静音）；
  • 五档全禁用 → 解锁 DIY 模式：bpm ≥ custombpm[i] 的档位参与竞争，取「阈值最高的满足档」，
    仅当 custommusic[i] 非空且有 custombpm[i] > 0 才生效；
  • 文件路径相对 用户数据\\ 或 用户数据\\音乐\\ 解析（background.ini 里写的是 音乐\\过载\\xxx.mp3，
    也兼容只写文件名、自动去 音乐\\<档位名>\\ 下找）。

音乐专用阈值：第三档「过载」从 120 BPM 起触发（60~119 同调、120~139 过载），界面五档不变。
实时心率切歌带 3 秒防抖：目标档位连续稳定 3 秒才切换/停止；设置页预览切换保持立即生效。
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Callable

from ..config.settings import BgCfg
from ..compute.zones import music_zone_index
from ..paths import data_dir
from .mci import MciPlayer

logger = logging.getLogger(__name__)

MUSIC_SWITCH_DEBOUNCE_S = 3.0
_NO_PENDING = object()


def _has_unsafe_path_chars(text: str) -> bool:
    return any(ch in text for ch in ('"', "\r", "\n", "\x00"))


def _is_within(path: Path, base: Path) -> bool:
    try:
        path.resolve().relative_to(base.resolve())
        return True
    except (OSError, ValueError):
        return False


def resolve_music_file(raw: str, *, zone_name: str = "", zone_index_hint: int = 0, root=None) -> Path | None:
    """把配置里的音乐路径解析成实际存在的文件；找不到返回 None。

    安全约束：含引号/换行等 MCI 控制字符的路径直接拒绝；相对路径解析后必须位于
    ``用户数据`` 目录内（拒绝 ``..`` 越界）；绝对路径（用户在文件选择框里手动挑选）保持兼容。
    """
    entry = (raw or "").strip()
    if not entry or _has_unsafe_path_chars(entry):
        return None
    norm = entry.replace("\\", "/")
    p = Path(norm)
    base = data_dir(root)
    if p.is_absolute():
        return p if p.is_file() else None
    if ".." in [part for part in p.parts if part]:
        # 相对路径只允许指向 用户数据 内部，禁止用 .. 跳出数据目录
        resolved = (base / norm)
        if not _is_within(resolved, base):
            return None
        return resolved if resolved.is_file() else None
    candidates: list[Path] = [base / norm, base / "音乐" / norm]
    if "/" not in norm:
        if zone_name:
            candidates.append(base / "音乐" / zone_name / norm)
        for folder in ("巡航", "同调", "过载", "临界", "爆星"):
            candidates.append(base / "音乐" / folder / norm)
    for c in candidates:
        try:
            if _is_within(c, base) and c.is_file():
                return c
        except OSError:
            continue
    return None


def _cfg_music_token(cfg: BgCfg) -> tuple:
    """用于 20Hz sync 的轻量配置指纹：只有音乐相关配置变化才重新做文件探测。"""
    return (
        bool(cfg.music),
        tuple(bool(x) for x in cfg.zone_on),
        tuple(str(x or "") for x in cfg.zone_music),
        tuple(int(x or 0) for x in cfg.custom_bpm),
        tuple(str(x or "") for x in cfg.custom_music),
        tuple(bool(x) for x in cfg.zone_loop),
        tuple(str(x or "") for x in cfg.zone_names),
    )


class ZoneMusicManager:
    def __init__(
        self,
        cfg_provider: Callable[[], BgCfg],
        root=None,
        player: MciPlayer | None = None,
        *,
        clock: Callable[[], float] | None = None,
        debounce_s: float = MUSIC_SWITCH_DEBOUNCE_S,
    ) -> None:
        self._cfg_provider = cfg_provider
        self._root = root
        self._player = player or MciPlayer()
        self._clock = clock or time.monotonic
        self._debounce_s = max(0.0, float(debounce_s))
        self._current: tuple[str, int, str, bool] | None = None
        self._pending_key: object = _NO_PENDING
        self._pending_since = 0.0
        self._paused = False
        self._last_sync_token: tuple | None = None

    # ---------------- 选择逻辑 ----------------
    def select(self, cfg: BgCfg, bpm: int) -> tuple[int, Path, bool] | None:
        """返回 (档位下标, 文件路径, 是否循环)；不播放返回 None。"""
        if int(bpm) <= 0:
            return None
        zone_mode = any(cfg.zone_on)
        if zone_mode:
            i = music_zone_index(bpm)
            if i >= 5 or not cfg.zone_on[i]:
                return None
            path = resolve_music_file(cfg.zone_music[i], zone_name=cfg.zone_name(i), zone_index_hint=i, root=self._root)
            if path is None:
                return None
            return i, path, bool(cfg.zone_loop[i])
        # DIY 模式：五档全禁用才解锁
        best: tuple[int, Path, bool] | None = None
        best_th = -1
        for i in range(5):
            th = int(cfg.custom_bpm[i]) if 0 <= i < len(cfg.custom_bpm) else 0
            mus = cfg.custom_music[i] if 0 <= i < len(cfg.custom_music) else ""
            if th <= 0 or not (mus or "").strip():
                continue
            if int(bpm) >= th and th > best_th:
                path = resolve_music_file(mus, zone_name=cfg.zone_name(i), zone_index_hint=i, root=self._root)
                if path is not None:
                    best_th = th
                    best = (i, path, True)
        return best

    # ---------------- 对外接口 ----------------
    @property
    def paused(self) -> bool:
        return self._paused

    @property
    def is_playing(self) -> bool:
        """当前是否真的有音乐在播放（已选到曲目、播放器已打开且未暂停）。"""
        return self._current is not None and not self._paused and self._player.current_path is not None

    @property
    def current_path(self) -> str | None:
        if self._current is None:
            return None
        return self._player.current_path

    def sync(self, bpm: int, connected: bool, *, immediate: bool = False) -> None:
        """UI 定时器每帧调用：根据心率与配置保持当前播放状态。

        实时心率：目标档位需连续稳定 `debounce_s` 秒才切换/停止（防止临界值抖动切歌）；
        immediate=True（设置页预览）：立即生效。
        """
        cfg = self._cfg_provider()
        if not cfg.music or not connected:
            self._last_sync_token = None
            self._stop()
            return
        bpm_i = int(bpm or 0)
        # 20Hz 轮询优化：输入（配置/心率/连接）未变且没有等待防抖的候选曲目时直接返回，
        # 不再每次都对多个候选路径做 is_file() 系统调用。
        token = (_cfg_music_token(cfg), bpm_i, bool(immediate))
        if not immediate and token == self._last_sync_token and self._pending_key is _NO_PENDING:
            return
        self._last_sync_token = token
        try:
            choice = self.select(cfg, bpm)
        except Exception:
            logger.exception("选择区间音乐失败")
            choice = None
        # 心率为 0 / 无有效信号：立即停止，不等待防抖
        if choice is None and int(bpm or 0) <= 0:
            self._stop()
            return
        if choice is None:
            key: tuple[str, int, str, bool] | None = None
        else:
            idx, path, loop = choice
            key = ("zone", idx, str(path), loop)
        if key == self._current:
            self._pending_key = _NO_PENDING
            return
        now = self._clock()
        if immediate:
            self._pending_key = _NO_PENDING
            self._apply_choice(choice, key)
            return
        if self._pending_key != key:
            self._pending_key = key
            self._pending_since = now
            return
        if (now - self._pending_since) + 1e-9 < self._debounce_s:
            return
        self._pending_key = _NO_PENDING
        self._apply_choice(choice, key)

    def _apply_choice(
        self,
        choice: tuple[int, Path, bool] | None,
        key: tuple[str, int, str, bool] | None,
    ) -> None:
        if choice is None:
            self._stop()
            return
        idx, path, loop = choice
        # 切到新曲目：先清掉旧状态；暂停状态跨曲目保留
        ok = self._player.play(path, loop=loop)
        if not ok:
            self._current = None
            self._last_sync_token = None
            return
        self._current = key
        if self._paused:
            self._player.pause()

    def refresh(self) -> None:
        """强制重新判定（配置保存后调用，下一帧 sync 生效）。"""
        self._stop()

    def toggle_pause(self) -> bool:
        """Ctrl+Alt+P：暂停 / 继续当前 BGM。无正在播放的曲目时不改变状态。"""
        if self._current is None:
            return self._paused
        self._paused = not self._paused
        if self._paused:
            self._player.pause()
        else:
            self._player.resume()
        return self._paused

    def stop(self) -> None:
        self._stop()

    def shutdown(self) -> None:
        self._current = None
        self._pending_key = _NO_PENDING
        self._player.close()

    def _stop(self) -> None:
        self._pending_key = _NO_PENDING
        self._last_sync_token = None
        if self._current is not None:
            self._player.stop()
            self._current = None