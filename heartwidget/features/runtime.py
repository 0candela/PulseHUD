"""监测运行时：消费底层心率样本，计算扩展指标并落 SQLite。

线程安全：由中层计算线程调用 ``add_sample``，Qt 界面线程调用 ``snapshot`` /
报告 / 切换模式等方法。所有网络/磁盘/通知操作都集中在这里，界面只读快照。
"""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .. import paths
from ..data.health_store import HealthStore, pressure_threshold
from ..features.report import write_daily_report, write_session_report
from ..features.store import FeatureStore
from .activity_detect import (
    STATE_GAME, STATE_IDLE, STATE_PAUSED, STATE_WORK, ActivityDetector, ActivitySnapshot,
    normalize_rollover_value, rollover_minutes,
)
from .connect_log import REASON_APP_EXIT, ConnectSessionLog
from .counter_attack import CounterAttackDetector, CounterAttackSnapshot
from .horror_mode import HorrorDetector, HorrorSnapshot
from .hrv_daily import HrvDailyLog
from .human_test import HumanSnapshot, HumanTestDetector
from .sedentary import SedentarySnapshot, SedentaryTracker
from ..compute import focus as compute_focus, live as compute_live
from ..compute.zones import zone_index  # noqa: F401
from .monitor.derived import DerivedStats
from .monitor.formatting import SnapshotFormatInput, SnapshotFormatter, _fmt_sedentary_hm
from .monitor.session_analysis import pick_session_highlights, session_verdict
from .monitor.state import MODE_GAME, MODE_NORMAL, MODE_WORK, MonitorState
from .monitor.writer import MonitorWriter

logger = logging.getLogger(__name__)

MODE_LABELS = {MODE_NORMAL: "普通模式", MODE_WORK: "工作模式", MODE_GAME: "游戏模式"}


def _day_of(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(float(ts)))


@dataclass(frozen=True)
class MonitorSnapshot:
    mode: str = MODE_NORMAL
    hr: int = 0
    zone_color: str = "normal"           # rest / normal / high
    connected: bool = False
    rmssd_30: float | None = None
    rmssd_approx: bool = True
    pnn50_60: float | None = None
    pnn50_approx: bool = True
    sdnn_300: float | None = None
    sdnn_approx: bool = True
    lf_hf: float | None = None
    lf_hf_approx: bool = True
    resp_rate: float | None = None
    resp_approx: bool = True
    focus_score: float | None = None
    focus_seconds: float = 0.0
    distract_count: int = 0
    distracting: bool = False
    body_state: str = "基准积累中"
    session_active: bool = False
    session_stats: dict = field(default_factory=dict)
    last_verdict: str = ""
    highlights: tuple = ()
    rr_real_count: int = 0
    values: dict[int, str] = field(default_factory=dict)


class _StateProxy:
    """把 MonitorRuntime 的同名字段代理到 MonitorState，自身不保存任何数据。"""

    __slots__ = ("_name",)

    def __init__(self, name: str) -> None:
        self._name = name

    def __get__(self, obj, owner=None):
        if obj is None:
            return self
        return getattr(obj._state, self._name)

    def __set__(self, obj, value) -> None:
        setattr(obj._state, self._name, value)


class MonitorRuntime:
    # 全部运行期内存状态只保存在 MonitorState；这里只做数据源转发。
    _activity_view = _StateProxy("_activity_view")
    _activity_enabled = _StateProxy("_activity_enabled")
    _activity_seq = _StateProxy("_activity_seq")
    _bpm = _StateProxy("_bpm")
    _rr_real = _StateProxy("_rr_real")
    _rr_pseudo = _StateProxy("_rr_pseudo")
    _rr_real_seen = _StateProxy("_rr_real_seen")
    _last_sample_mono = _StateProxy("_last_sample_mono")
    _last_bpm = _StateProxy("_last_bpm")
    _last_wall = _StateProxy("_last_wall")
    _day = _StateProxy("_day")
    _sample_total = _StateProxy("_sample_total")
    _mode = _StateProxy("_mode")
    _effective_focus_s = _StateProxy("_effective_focus_s")
    _distract_count = _StateProxy("_distract_count")
    _work_last_mono = _StateProxy("_work_last_mono")
    _focus_run_s = _StateProxy("_focus_run_s")
    _focus_run_counted = _StateProxy("_focus_run_counted")
    _distract_since = _StateProxy("_distract_since")
    _distract_episode = _StateProxy("_distract_episode")
    _last_distract_alert_mono = _StateProxy("_last_distract_alert_mono")
    _last_focus_score = _StateProxy("_last_focus_score")
    _session = _StateProxy("_session")
    _last_verdict = _StateProxy("_last_verdict")
    _last_highlights = _StateProxy("_last_highlights")
    _last_session_stats = _StateProxy("_last_session_stats")
    _breath_on = _StateProxy("_breath_on")
    _breath_start_mono = _StateProxy("_breath_start_mono")
    _breath_status_override = _StateProxy("_breath_status_override")
    _last_derived_wall = _StateProxy("_last_derived_wall")
    _body_cache = _StateProxy("_body_cache")
    _dashboard_cache = _StateProxy("_dashboard_cache")
    _trend_cache = _StateProxy("_trend_cache")
    _live = _StateProxy("_live")
    _values_cache_key = _StateProxy("_values_cache_key")
    _values_cache = _StateProxy("_values_cache")
    _closed = _StateProxy("_closed")
    _counter_attack_music_playing = _StateProxy("_counter_attack_music_playing")
    _jiao_zhu_running = _StateProxy("_jiao_zhu_running")
    _jiao_zhu_mode = _StateProxy("_jiao_zhu_mode")

    def __init__(self, root: str | Path | None = None, *, store: HealthStore | None = None,
                 feature_store: FeatureStore | None = None,
                 notify=None, clock=time.time,
                 activity_probe=None, activity_library=None,
                 sedentary_probe=None) -> None:
        self.root = Path(root) if root is not None else paths.find_app_root()
        self.store = store or HealthStore(paths.health_db_file(self.root))
        self.features = feature_store or FeatureStore(paths.feature_config_file(self.root))
        self.activity = ActivityDetector(
            probe=activity_probe, library=activity_library,
            timeline_path=paths.activity_timeline_file(self.root),
        )
        self.connect_log = ConnectSessionLog(paths.connect_sessions_file(self.root))
        # 智能久坐提醒（功能 32）：键鼠连续使用估算久坐 + 每日记录（独立于动态识别开关）
        self.sedentary = SedentaryTracker(
            paths.sedentary_log_file(self.root), probe=sedentary_probe,
        )
        # 实时 HRV 每日累计（有效时长 / 累计均值），跨断连 / 重启连续
        self.hrv_daily = HrvDailyLog(paths.hrv_daily_file(self.root))
        self._clock = clock
        self._notify = notify
        activity_enabled = self._enabled(36)
        self._activity_bg_stop = threading.Event()
        self._activity_bg_wake = threading.Event()
        self._activity_bg_thread: threading.Thread | None = None
        self._activity_sampler_started = False
        # 恐怖片模式：惊吓刺激计数 / 承受能力评估（会话状态只保存在本次运行内存）
        self._horror = HorrorDetector()
        # 人类测试：四路心率特征并行比对（会话状态只保存在本次运行内存）
        self._human = HumanTestDetector()
        # 反击（功能 35）：心率合理但连续受挫时播放反击音乐（音乐由独立窗口播放）
        self._counter_attack = CounterAttackDetector()
        # 采样计算锁：保护 add_sample / reset_stream / close 的串行执行；
        # 重计算（HRV/频谱/呼吸/专注分）只持这把锁，不阻塞界面线程读取 snapshot 的 _state.transaction()。
        self._compute_lock = threading.RLock()
        self._writer = MonitorWriter(self.store)
        self._derived = DerivedStats(self.store)
        self._formatter = SnapshotFormatter()
        if self._enabled(35):
            self._sync_counter_attack_tuning_locked()
            self._counter_attack.start(mono=None, wall=float(self._clock()), bpm=0)
        self._reports_dir = paths.reports_dir(self.root)
        # 全部运行期内存状态与唯一状态锁由 MonitorState 持有；同名属性仅作代理。
        self._state = MonitorState(
            day=_day_of(self._clock()),
            activity_enabled=activity_enabled,
            activity_view=ActivitySnapshot(),
        )

        # 清理过期原始数据（默认保留 90 天）
        try:
            retention = int(self.features.param(28, "retention_days"))
            cutoff = _day_of(self._clock() - retention * 86400)
            self._writer.cleanup_before(cutoff)
        except Exception:
            logger.exception("清理过期健康数据失败")
        self._refresh_derived_locked(self._clock(), force=True)

    # ================================================================
    # 回调 / 配置辅助
    # ================================================================
    def set_notifier(self, callback) -> None:
        self._notify = callback

    def _send_notice(self, notices: list[tuple[str, str]]) -> None:
        cb = self._notify
        if cb is None:
            return
        for title, message in notices:
            try:
                cb(title, message)
            except Exception:
                logger.exception("通知回调异常")

    def _enabled(self, fid: int) -> bool:
        try:
            return self.features.enabled(fid)
        except Exception:
            return True

    def _param(self, fid: int, key: str):
        try:
            return self.features.param(fid, key)
        except Exception:
            return None

    # ================================================================
    # 动态识别（功能 36：键盘/鼠标活跃度 + 前台窗口/游戏识别）
    # ================================================================
    def poll_activity(self, now: float | None = None, *, force: bool = False) -> ActivitySnapshot:
        """采样一次动态识别（内部按 sample_ms 节流）；关闭功能时返回“已关闭”快照。"""
        try:
            enabled = self._enabled(36)
            idle_s = float(self._param(36, "idle_s") or 60)
            sample_ms = int(self._param(36, "sample_ms") or 400)
            rollover_min = rollover_minutes(self._param(36, "rollover_time") or "24:00")
            ts = self._clock() if now is None else now
            snap = self.activity.poll(
                now=ts, idle_threshold=idle_s, paused=not enabled,
                min_interval=max(0.1, (sample_ms / 1000.0) * 0.8), force=force,
                rollover_min=rollover_min,
            )
            # 周期刷新「进行中」连接会话的时长快照（内部按真实时间节流），
            # 程序被强制结束 / 崩溃时下次启动还能恢复这条连接记录。
            try:
                self.connect_log.touch(ts, *self.activity.active_durations())
            except Exception:
                logger.exception("刷新连接会话快照失败")
            # 智能久坐提醒（功能 32）跟同一拍采样走：只读 GetLastInputInfo 空闲秒数，
            # 即使动态识别（36）关着，只要久坐提醒开着也照常统计。
            self._poll_sedentary(ts)
            with self._state.transaction():
                self._activity_view = snap
                self._activity_enabled = enabled
                self._activity_seq += 1
            return snap
        except Exception:
            logger.exception("动态识别采样失败")
            with self._state.transaction():
                return self._activity_view

    # ------------------------------------------------------------------
    # 智能久坐提醒（功能 32）
    # ------------------------------------------------------------------
    def _sedentary_quiet_hours(self, ts: float) -> bool:
        """免打扰时段（参数 quiet_start / quiet_end，小时，支持跨午夜）。"""
        try:
            hour = time.localtime(ts).tm_hour
            qs = int(self._param(32, "quiet_start"))
            qe = int(self._param(32, "quiet_end"))
            return (hour >= qs or hour < qe) if qs > qe else (qs <= hour < qe)
        except Exception:
            return False

    def _poll_sedentary(self, ts: float) -> SedentarySnapshot | None:
        try:
            enabled = self._enabled(32)
            threshold = float(self._param(32, "minutes") or 45)
            snooze_min = int(self._param(32, "snooze_min") or 10)
            break_min = float(self._param(32, "break_min") or 5)
            self.sedentary.set_break_seconds(max(1.0, break_min) * 60.0)
            snap = self.sedentary.poll(
                now=float(ts), enabled=enabled, threshold_min=threshold,
                snooze_min=snooze_min, quiet=self._sedentary_quiet_hours(float(ts)),
            )
            if snap.alert_due:
                self._send_notice([(
                    "久坐提醒",
                    f"已连续坐着用电脑约 {int(round(threshold))} 分钟，起身活动一下，放松肩颈。",
                )])
            return snap
        except Exception:
            logger.exception("久坐采样失败")
            return None

    def sedentary_snapshot(self) -> SedentarySnapshot:
        """界面线程只读的久坐快照（不读系统探针）。"""
        with self._state.transaction():
            return self.sedentary.snapshot(now=self._clock())

    def set_sedentary_enabled(self, enabled: bool) -> SedentarySnapshot:
        try:
            self.features.set_enabled(32, bool(enabled))
        except Exception:
            logger.exception("保存久坐提醒开关失败")
        self._poll_sedentary(self._clock())
        return self.sedentary_snapshot()

    # ------------------------------------------------------------------
    # 后台动态识别采样线程（界面线程不再驱动系统探针）
    # ------------------------------------------------------------------
    def start_activity_sampler(self, interval_s: float = 0.5) -> None:
        """启动低优先级后台线程按节拍采样动态识别；snapshot() 只读缓存。"""
        if self._activity_bg_thread is not None and self._activity_bg_thread.is_alive():
            return
        self._activity_bg_stop.clear()
        self._activity_bg_wake.clear()
        interval = max(0.15, float(interval_s))
        self._activity_sampler_started = True

        def _loop() -> None:
            while not self._activity_bg_stop.is_set():
                try:
                    self.poll_activity(now=self._clock())
                except Exception:
                    logger.exception("后台动态识别采样失败")
                # 采样节拍跟随“采样间隔”设置（默认 400ms）；设置变更后立即唤醒
                wait_s = interval
                try:
                    ms = float(self._param(36, "sample_ms") or 400)
                    wait_s = max(0.15, min(interval, ms / 1000.0))
                except Exception:
                    pass
                woke = self._activity_bg_wake.wait(wait_s)
                self._activity_bg_wake.clear()
                if woke and self._activity_bg_stop.is_set():
                    break

        t = threading.Thread(target=_loop, name="heartwidget-activity", daemon=True)
        self._activity_bg_thread = t
        t.start()

    def stop_activity_sampler(self) -> None:
        self._activity_bg_stop.set()
        self._activity_bg_wake.set()
        t = self._activity_bg_thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=1.5)
        self._activity_bg_thread = None
        self._activity_bg_wake.clear()

    def _activity_bg_running(self) -> bool:
        t = self._activity_bg_thread
        return bool(t is not None and t.is_alive())

    def activity_view(self) -> ActivitySnapshot:
        """界面线程只读的最近一次动态识别快照（不触发任何系统探针）。"""
        with self._state.transaction():
            return self._activity_view

    def _activity_after_setting(self) -> ActivitySnapshot:
        """设置变更后：后台采样在运行时只唤醒线程，界面线程不做探针读取；
        未启动后台线程的场景（测试/脚本）保持同步强制采样。"""
        if self._activity_sampler_started and self._activity_bg_running():
            self._activity_bg_wake.set()
            return self.activity_view()
        return self.poll_activity(now=self._clock(), force=True)

    def activity_snapshot(self, force: bool = False) -> ActivitySnapshot:
        if not force and self._activity_sampler_started:
            return self.activity_view()
        return self.poll_activity(now=self._clock(), force=force)

    def clear_activity_history(self) -> ActivitySnapshot:
        self.activity.clear_history()
        with self._state.transaction():
            self._activity_view = self.activity.snapshot()
            return self._activity_view

    # ------------------------------------------------------------------
    # 连接会话日志（功能 36 附带的「每次蓝牙连接」记录）
    # ------------------------------------------------------------------
    def note_connected(self, device_name: str, address: int) -> None:
        """BLE 连接成功时记一笔会话起点。键鼠时长用程序启动以来的累计值，断开时算增量。"""
        try:
            k, m = self.activity.active_durations()
            self.connect_log.on_connected(self._clock(), device_name, address, k, m)
        except Exception:
            logger.exception("记录连接会话起点失败")

    def note_disconnected(self, reason: str) -> None:
        """BLE 意外断开时收尾当前会话（累计历史，不覆盖）。"""
        try:
            k, m = self.activity.active_durations()
            self.connect_log.on_disconnected(self._clock(), reason, k, m)
        except Exception:
            logger.exception("记录连接会话断开失败")

    def connect_sessions(self) -> list[dict]:
        """界面线程只读的连接会话历史（按连接时间升序）。"""
        return self.connect_log.snapshot()

    def clear_connect_sessions(self) -> None:
        self.connect_log.clear()

    def set_activity_enabled(self, enabled: bool) -> ActivitySnapshot:
        self.features.set_enabled(36, bool(enabled))
        return self._activity_after_setting()

    def set_activity_idle_threshold(self, seconds: int) -> ActivitySnapshot:
        val = max(10, min(600, int(seconds)))
        self.features.set_param(36, "idle_s", val)
        return self._activity_after_setting()

    def set_activity_rollover_time(self, value) -> ActivitySnapshot:
        """设置每日更新时间（24:00 或次日 00:30～06:00），保存后立即按新日界刷新。"""
        valid = normalize_rollover_value(value)
        self.features.set_param(36, "rollover_time", valid)
        return self._activity_after_setting()

    # ================================================================
    # 恐怖片模式（功能 34：惊吓刺激计数 + 承受能力评估）
    # ================================================================
    def _sync_horror_tuning_locked(self) -> None:
        self._horror.configure(
            delta_bpm=int(self._param(34, "delta_bpm") or 15),
            rise_s=float(self._param(34, "rise_s") or 6),
            cooldown_s=float(self._param(34, "cooldown_s") or 20),
        )

    def start_horror_mode(self) -> HorrorSnapshot:
        """开始恐怖片模式本场统计（自动启用功能 34，历史惊吓计数清零）。"""
        with self._state.transaction():
            if not self._enabled(34):
                self.features.set_enabled(34, True)
            self._sync_horror_tuning_locked()
            mono = self._last_sample_mono if self._last_sample_mono is not None else time.monotonic()
            wall = self._last_wall or self._clock()
            self._horror.start(mono=mono, wall=wall)
            self._horror.prime_bpm(int(self._last_bpm or 0))
            return self._horror.snapshot(now_mono=mono)

    def stop_horror_mode(self) -> HorrorSnapshot:
        with self._state.transaction():
            now_mono = self._last_sample_mono if self._last_sample_mono is not None else time.monotonic()
            self._horror.stop(now_mono=now_mono)
            return self._horror.snapshot(now_mono=now_mono)

    def reset_horror_mode(self) -> HorrorSnapshot:
        with self._state.transaction():
            now_mono = self._last_sample_mono if self._last_sample_mono is not None else time.monotonic()
            wall = self._last_wall or self._clock()
            self._horror.reset(mono=now_mono, wall=wall)
            self._horror.prime_bpm(int(self._last_bpm or 0))
            return self._horror.snapshot(now_mono=now_mono)

    def horror_snapshot(self) -> HorrorSnapshot:
        with self._state.transaction():
            self._sync_horror_tuning_locked()
            now_mono = self._last_sample_mono
            return self._horror.snapshot(now_mono=now_mono)

    def set_horror_enabled(self, enabled: bool) -> HorrorSnapshot:
        with self._state.transaction():
            self.features.set_enabled(34, bool(enabled))
            if not enabled and self._horror.active:
                now_mono = self._last_sample_mono if self._last_sample_mono is not None else time.monotonic()
                self._horror.stop(now_mono=now_mono)
            return self._horror.snapshot(now_mono=self._last_sample_mono)

    def _update_horror_locked(self, mono: float, wall: float, bpm: int) -> None:
        if not self._enabled(34):
            if self._horror.active:
                self._horror.stop(now_mono=mono)
            return
        self._sync_horror_tuning_locked()
        if self._horror.active:
            self._horror.add_sample(mono, wall, bpm)

    # ================================================================
    # 人类测试（功能 37：升降速度 / 一分钟恢复 / 静息范围 / 节律自然度）
    # ================================================================
    def _sync_human_tuning_locked(self) -> None:
        self._human.configure(
            min_change_bpm=int(self._param(37, "min_change_bpm") or 15),
            slow_bpm_per_min=int(self._param(37, "slow_speed") or 6),
            reversal_bpm=int(self._param(37, "reversal_bpm") or 5),
            flat_s=int(self._param(37, "flat_s") or 120),
        )

    def start_human_test(self) -> HumanSnapshot:
        """开始一场人类测试（自动启用功能 37，清空上一场记录）。"""
        with self._state.transaction():
            if not self._enabled(37):
                self.features.set_enabled(37, True)
            self._sync_human_tuning_locked()
            mono = self._last_sample_mono if self._last_sample_mono is not None else time.monotonic()
            wall = self._last_wall or self._clock()
            self._human.start(mono=mono, wall=wall)
            self._human.prime_bpm(int(self._last_bpm or 0))
            return self._human.snapshot(now_mono=mono)

    def stop_human_test(self) -> HumanSnapshot:
        with self._state.transaction():
            now_mono = self._last_sample_mono if self._last_sample_mono is not None else time.monotonic()
            self._human.stop(now_mono=now_mono)
            return self._human.snapshot(now_mono=now_mono)

    def reset_human_test(self) -> HumanSnapshot:
        with self._state.transaction():
            now_mono = self._last_sample_mono if self._last_sample_mono is not None else time.monotonic()
            wall = self._last_wall or self._clock()
            self._human.reset(mono=now_mono, wall=wall)
            self._human.prime_bpm(int(self._last_bpm or 0))
            return self._human.snapshot(now_mono=now_mono)

    def human_snapshot(self) -> HumanSnapshot:
        with self._state.transaction():
            self._sync_human_tuning_locked()
            now_mono = self._last_sample_mono
            return self._human.snapshot(now_mono=now_mono)

    def set_human_enabled(self, enabled: bool) -> HumanSnapshot:
        with self._state.transaction():
            self.features.set_enabled(37, bool(enabled))
            if not enabled and self._human.active:
                now_mono = self._last_sample_mono if self._last_sample_mono is not None else time.monotonic()
                self._human.stop(now_mono=now_mono)
            return self._human.snapshot(now_mono=self._last_sample_mono)

    def _update_human_locked(self, mono: float, wall: float, bpm: int) -> None:
        if not self._enabled(37):
            if self._human.active:
                self._human.stop(now_mono=mono)
            return
        self._sync_human_tuning_locked()
        # 未开始本场时也把最新心率喂给检测器，便于窗口显示当前心率；
        # 检测器内部仅在 active 时累计变化段与判定记录。
        self._human.add_sample(mono, wall, bpm)

    # ================================================================
    # 反击（功能 35：心率合理但连续受挫时播放反击音乐）
    # ================================================================
    def _sync_counter_attack_tuning_locked(self) -> None:
        self._counter_attack.configure(
            defeats_needed=int(self._param(35, "deaths") or 3),
            window_s=float(self._param(35, "window_s") or 180),
            hr_min=int(self._param(35, "hr_min") or 50),
            hr_max=int(self._param(35, "hr_max") or 125),
        )

    def _counter_attack_now_locked(self) -> tuple[float, float]:
        mono = self._last_sample_mono if self._last_sample_mono is not None else time.monotonic()
        wall = self._last_wall or self._clock()
        return float(mono), float(wall)

    def start_counter_attack(self) -> CounterAttackSnapshot:
        """开始反击守护（自动启用功能 35，清空上一轮连败记录）。"""
        with self._state.transaction():
            if not self._enabled(35):
                self.features.set_enabled(35, True)
            self._sync_counter_attack_tuning_locked()
            mono, wall = self._counter_attack_now_locked()
            self._counter_attack.start(mono=mono, wall=wall, bpm=int(self._last_bpm or 0))
            return self._counter_attack.snapshot(now_mono=mono, enabled=True)

    def stop_counter_attack(self) -> CounterAttackSnapshot:
        """暂停反击守护并关闭功能开关（保留本轮记录供查看）。"""
        with self._state.transaction():
            self.features.set_enabled(35, False)
            self._counter_attack_music_playing = False
            mono, _wall = self._counter_attack_now_locked()
            self._counter_attack.stop(now_mono=mono)
            return self._counter_attack.snapshot(now_mono=mono, enabled=False)

    def reset_counter_attack(self) -> CounterAttackSnapshot:
        with self._state.transaction():
            mono, wall = self._counter_attack_now_locked()
            self._counter_attack.reset(mono=mono, wall=wall)
            self._counter_attack_music_playing = False
            return self._counter_attack.snapshot(now_mono=mono, enabled=self._enabled(35))

    def counter_attack_snapshot(self) -> CounterAttackSnapshot:
        with self._state.transaction():
            self._sync_counter_attack_tuning_locked()
            now_mono = self._last_sample_mono
            return self._counter_attack.snapshot(now_mono=now_mono, enabled=self._enabled(35))

    def set_counter_attack_enabled(self, enabled: bool) -> CounterAttackSnapshot:
        with self._state.transaction():
            self.features.set_enabled(35, bool(enabled))
            mono, wall = self._counter_attack_now_locked()
            if enabled:
                self._sync_counter_attack_tuning_locked()
                if not self._counter_attack.active:
                    self._counter_attack.start(mono=mono, wall=wall, bpm=int(self._last_bpm or 0))
            else:
                self._counter_attack_music_playing = False
                if self._counter_attack.active:
                    self._counter_attack.stop(now_mono=mono)
            return self._counter_attack.snapshot(now_mono=mono, enabled=bool(enabled))

    def set_counter_attack_music_playing(self, playing: bool) -> None:
        with self._state.transaction():
            self._counter_attack_music_playing = bool(playing)

    def record_counter_attack_defeat(self) -> CounterAttackSnapshot:
        """记录一次游戏被击杀；击败次数达标且心率合理时递增触发序号。"""
        with self._state.transaction():
            if not self._enabled(35):
                self.features.set_enabled(35, True)
            self._sync_counter_attack_tuning_locked()
            mono, wall = self._counter_attack_now_locked()
            if not self._counter_attack.active:
                self._counter_attack.start(mono=mono, wall=wall, bpm=int(self._last_bpm or 0))
            self._counter_attack.record_defeat(mono, wall, int(self._last_bpm or 0))
            return self._counter_attack.snapshot(now_mono=mono, enabled=True)

    def force_counter_attack(self) -> CounterAttackSnapshot:
        """手动立即播放反击音乐（同时启用并开始守护）。"""
        with self._state.transaction():
            if not self._enabled(35):
                self.features.set_enabled(35, True)
            self._sync_counter_attack_tuning_locked()
            mono, wall = self._counter_attack_now_locked()
            if not self._counter_attack.active:
                self._counter_attack.start(mono=mono, wall=wall, bpm=int(self._last_bpm or 0))
            self._counter_attack.force_trigger(mono, wall, int(self._last_bpm or 0))
            return self._counter_attack.snapshot(now_mono=mono, enabled=True)

    def _update_counter_attack_locked(self, mono: float, wall: float, bpm: int) -> None:
        if not self._enabled(35):
            if self._counter_attack.active:
                self._counter_attack.stop(now_mono=mono)
            self._counter_attack_music_playing = False
            return
        self._sync_counter_attack_tuning_locked()
        if not self._counter_attack.active:
            self._counter_attack.start(mono=mono, wall=wall, bpm=bpm)
        self._counter_attack.add_sample(mono, wall, bpm)

    # ================================================================
    # 教主降世（功能 38：桌面图标舞蹈；舞台由独立窗口持有）
    # ================================================================
    def set_jiao_zhu_enabled(self, enabled: bool) -> None:
        with self._state.transaction():
            self.features.set_enabled(38, bool(enabled))
            if not enabled:
                self._jiao_zhu_running = False
                self._jiao_zhu_mode = ""

    def set_jiao_zhu_state(self, active: bool, mode_label: str = "") -> None:
        with self._state.transaction():
            self._jiao_zhu_running = bool(active)
            self._jiao_zhu_mode = str(mode_label or "")

    def jiao_zhu_state(self) -> tuple[bool, str]:
        with self._state.transaction():
            return bool(self._jiao_zhu_running), str(self._jiao_zhu_mode)

    def _reset_work_tracking_locked(self) -> None:
        """清空工作模式的连续计时/分心状态（切换模式、开新单局、跨天、断流共用）。"""
        self._work_last_mono = None
        self._focus_run_s = 0.0
        self._focus_run_counted = False
        self._distract_since = None
        self._distract_episode = False

    def reset_stream(self) -> None:
        """连接重置：清空实时窗口，保留 SQLite 历史与当日累计。"""
        with self._compute_lock:
            with self._state.transaction():
                self._bpm.clear()
                self._rr_real.clear()
                self._rr_pseudo.clear()
                self._last_sample_mono = None
                self._last_bpm = 0
                self._reset_work_tracking_locked()
                self._live = {
                    "rmssd": None, "rmssd_approx": True, "pnn50": None, "pnn50_approx": True,
                    "sdnn": None, "sdnn_approx": True, "lf_hf": None, "lf_approx": True,
                    "resp": None, "resp_approx": True, "focus": None,
                }
                self._last_focus_score = None

    def close(self) -> None:
        with self._compute_lock:
            with self._state.transaction():
                if self._closed:
                    return
                self._closed = True
                if self._day and self._sample_total > 0:
                    try:
                        self.generate_daily_report(self._day)
                    except Exception:
                        logger.exception("退出时生成日报失败")
                self._breath_on = False
            self.stop_activity_sampler()
            try:
                self.activity.close(now=self._clock())
            except Exception:
                logger.exception("退出时保存动态识别时间线失败")
            try:
                self.note_disconnected(REASON_APP_EXIT)
            except Exception:
                logger.exception("退出时收尾连接会话失败")
            try:
                # 正常退出：把进行中的久坐段收尾到「最后一次键鼠操作」并落盘
                self.sedentary.close(now=self._clock())
            except Exception:
                logger.exception("退出时保存久坐记录失败")
            try:
                # 实时 HRV 每日累计落盘（断连 / 重启都接着累计，不清零）
                self.hrv_daily.close(now=self._clock())
            except Exception:
                logger.exception("退出时保存 HRV 每日累计失败")
            try:
                self._writer.flush()
            except Exception:
                logger.exception("退出时提交样本批次失败")
            self._writer.close()

    # ================================================================
    # 模式 / 快速动作
    # ================================================================
    @property
    def mode(self) -> str:
        with self._state.transaction():
            return self._mode

    @property
    def session_active(self) -> bool:
        with self._state.transaction():
            return self._session is not None

    @property
    def breathing(self) -> bool:
        with self._state.transaction():
            return bool(self._breath_on)

    def set_mode(self, mode: str) -> str:
        if mode not in (MODE_NORMAL, MODE_WORK, MODE_GAME):
            mode = MODE_NORMAL
        with self._state.transaction():
            self._mode = mode
            self._reset_work_tracking_locked()
        return mode

    def toggle_work_mode(self) -> str:
        with self._state.transaction():
            return self.set_mode(MODE_NORMAL if self._mode == MODE_WORK else MODE_WORK)

    def toggle_game_mode(self) -> str:
        with self._state.transaction():
            return self.set_mode(MODE_NORMAL if self._mode == MODE_GAME else MODE_GAME)

    def start_game_session(self) -> bool:
        with self._state.transaction():
            if self._session is not None:
                return False
            wall = self._clock()
            mono = self._last_sample_mono if self._last_sample_mono is not None else time.monotonic()
            sid = self._writer.create_session(wall, "game")
            self._mode = MODE_GAME
            # 从工作模式直接开一局时不能沿用旧的分心/专注连续计时
            self._reset_work_tracking_locked()
            self._session = {
                "id": sid,
                "start_mono": mono,
                "start_wall": wall,
                "samples": deque(),
                # 局中实时统计的增量累加器（避免每次 snapshot 遍历整局样本）
                "bpm_n": 0, "bpm_sum": 0, "bpm_min": 0, "bpm_max": 0,
            }
        return True

    def end_game_session(self) -> dict | None:
        notices: list[tuple[str, str]] = []
        with self._state.transaction():
            sess = self._session
            if sess is None:
                return None
            self._session = None
            samples = list(sess["samples"])
            if not samples:
                samples = [(self._last_wall or self._clock(), self._last_bpm or 0)]
            bpms = [int(b) for _, b in samples if int(b) > 0]
            if not bpms:
                bpms = [0]
            avg_bpm = round(sum(bpms) / len(bpms), 1)
            min_bpm, max_bpm = min(bpms), max(bpms)
            range_bpm = max_bpm - min_bpm
            day = _day_of(sess["start_wall"])
            baseline_days = int(self._param(21, "baseline_days"))
            min_days = int(self._param(21, "min_days"))
            baseline = self._derived.baseline(day, baseline_days)
            verdict = self._verdict(avg_bpm, baseline, min_days)
            highlights = self._pick_highlights(samples, baseline, min_days)
            end_wall = self._clock()
            stats = {
                "id": sess["id"], "started_at": sess["start_wall"], "ended_at": end_wall,
                "avg_bpm": avg_bpm, "min_bpm": min_bpm, "max_bpm": max_bpm,
                "range_bpm": range_bpm, "verdict": verdict,
                "highlights": highlights,
            }
            report_path = self._session_report_path(sess["id"], sess["start_wall"])
            stats["report_path"] = str(report_path)
            self._writer.finish_session(
                sess["id"], ended_at=end_wall, avg_bpm=avg_bpm, min_bpm=min_bpm,
                max_bpm=max_bpm, range_bpm=range_bpm, verdict=verdict,
                report_path=str(report_path),
            )
            for h in highlights:
                self._writer.add_highlight(sess["id"], h["ts"], h["bpm"], h["note"])
            try:
                report_highlights = [
                    (time.strftime("%H:%M:%S", time.localtime(h["ts"])), h) for h in highlights
                ]
                write_session_report(report_path, stats, report_highlights, baseline)
            except Exception:
                logger.exception("写入单局报告失败")
            self._last_verdict = verdict
            self._last_highlights = highlights
            self._last_session_stats = stats
            self._body_cache = self._compute_body_state(day)
            notices.append(("单局结束", f"平均 {avg_bpm:.0f} BPM · 峰值 {max_bpm} · {verdict}"))
        self._send_notice(notices)
        return stats

    def _session_report_path(self, sid: int, started_wall: float) -> Path:
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(started_wall))
        return self._reports_dir / "单局" / f"{stamp}_局{sid}.html"

    @staticmethod
    def _verdict(avg_bpm: float, baseline: dict, min_days: int) -> str:
        return session_verdict(avg_bpm, baseline, min_days)

    def _pick_highlights(self, samples: list[tuple[float, int]], baseline: dict,
                         min_days: int) -> list[dict]:
        bpms = [int(b) for _, b in samples if int(b) > 0]
        if not bpms:
            return []
        delta_bpm = float(self._param(22, "delta_bpm"))
        gap_s = float(self._param(22, "gap_min")) * 60.0
        return pick_session_highlights(
            samples, baseline, min_days, delta_bpm=delta_bpm, gap_s=gap_s,
        )

    def snooze_sedentary(self, minutes: int | None = None) -> None:
        mins = int(minutes if minutes is not None else (self._param(32, "snooze_min") or 10))
        try:
            self.sedentary.snooze(mins, now=self._clock())
        except Exception:
            logger.exception("延迟久坐提醒失败")

    def ignore_sedentary_today(self) -> None:
        try:
            self.sedentary.ignore_today(now=self._clock())
        except Exception:
            logger.exception("忽略今日久坐提醒失败")

    def start_breathing(self, status_text: str | None = None) -> None:
        with self._state.transaction():
            self._breath_on = True
            self._breath_status_override = str(status_text) if status_text else None
            self._breath_start_mono = (
                self._last_sample_mono if self._last_sample_mono is not None else time.monotonic()
            )

    def set_breathing_status(self, status_text: str | None) -> None:
        """由「引导呼吸放松」窗口写入当前阶段文本（如 吸气 3.2s / 已暂停）。"""
        with self._state.transaction():
            if self._breath_on:
                self._breath_status_override = str(status_text) if status_text else None

    def stop_breathing(self) -> None:
        with self._state.transaction():
            self._breath_on = False
            self._breath_status_override = None

    def finish_breathing(self, status_text: str | None = None) -> None:
        """结束呼吸练习但保留完成文案（如 已完成 18 轮），重置/关闭时再清空。"""
        with self._state.transaction():
            self._breath_on = False
            self._breath_status_override = str(status_text) if status_text else None

    def reset_hrv_live(self) -> None:
        """清空实时 HRV 数值缓存（模块开关关闭 / 重新开启时避免残留旧数值）。"""
        with self._state.transaction():
            for k in ("rmssd", "pnn50", "sdnn", "lf_hf", "resp"):
                self._live[k] = None
            for k in ("rmssd_approx", "pnn50_approx", "sdnn_approx", "lf_approx", "resp_approx"):
                self._live[k] = True

    @staticmethod
    def _validate_day(day) -> str:
        """校验 YYYY-MM-DD（用于报表文件名与 SQL 条件，非法值直接拒绝）。"""
        if isinstance(day, str):
            s = day.strip()
        else:
            s = time.strftime("%Y-%m-%d", time.localtime(float(day)))
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            raise ValueError(f"无效日期格式（应为 YYYY-MM-DD）：{day!r}")
        try:
            time.strptime(s, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError(f"无效日期：{day!r}") from exc
        return s

    def _pressure_kwargs(self, day: str) -> dict:
        """统一高压判定的三要素（high_bpm / high_delta / 个人静息），供各统计入口共用。"""
        baseline = self._derived.baseline(day, int(self._param(21, "baseline_days")))
        return {
            "high_bpm": int(self._param(29, "high_bpm")),
            "high_delta": int(self._param(29, "high_delta")),
            "resting_bpm": baseline.get("resting_bpm") or None,
        }

    def generate_daily_report(self, day: str | None = None) -> str:
        with self._state.transaction():
            target = self._validate_day(day or self._day)
            is_today = target == self._day
            baseline = self._derived.baseline(target, int(self._param(21, "baseline_days")))
            stats = self._derived.daily_stats(target, **self._pressure_kwargs(target))
            body = self._compute_body_state(target)
            hourly = self._derived.hour_distribution(
                target, period=str(self._param(31, "granularity")) == "period",
                **self._pressure_kwargs(target),
            )
            trend_days = 30 if str(self._param(30, "range")) == "30d" else 7
            trend = self._derived.trend(target, trend_days)
            report_path = self._reports_dir / "每日" / f"{target}.html"
            write_daily_report(
                report_path, target, stats, baseline, hourly, body["label"],
                {"trend": trend, "trend_range": str(self._param(30, "range"))},
            )
            # 一次写入完整日汇总：平均值/高压占比/样本数（跨天补报表时同理），
            # 当天的专注与分心计数用运行时实时值。
            fields: dict = {
                "avg_bpm": stats.get("avg_bpm"),
                "avg_rmssd": stats.get("avg_rmssd"),
                "avg_sdnn": stats.get("avg_sdnn"),
                "high_pct": stats.get("high_pct"),
                "sample_count": stats.get("sample_count"),
                "report_path": str(report_path),
            }
            if is_today:
                fields["focus_seconds"] = round(self._effective_focus_s, 1)
                fields["distract_count"] = self._distract_count
            self._writer.upsert_daily(target, **fields)
            if is_today:
                self._dashboard_cache = {**stats, "report_path": str(report_path)}
                self._body_cache = body
            return str(report_path)

    # ================================================================
    # 核心采样入口
    # ================================================================
    def add_sample(self, mono: float, bpm: int, rr_intervals_ms=(), wall: float | None = None) -> None:
        mono = float(mono)
        bpm = int(bpm)
        if bpm <= 0:
            return
        wall = float(wall if wall is not None else self._clock())
        notices: list[tuple[str, str]] = []
        prev_day: str | None = None
        with self._compute_lock:
            day = _day_of(wall)
            # 第一步：只更新窗口与轻量状态（持状态锁极短时间，界面 snapshot 不被重计算卡住）
            with self._state.transaction():
                if self._closed:
                    return
                prev_mono = self._last_sample_mono
                if day != self._day:
                    prev_day = self._day
                    self._writer.upsert_daily(
                        prev_day, focus_seconds=round(self._effective_focus_s, 1),
                        distract_count=self._distract_count, sample_count=self._sample_total,
                    )
                    self._day = day
                    self._effective_focus_s = 0.0
                    self._distract_count = 0
                    self._reset_work_tracking_locked()
                    self._last_derived_wall = -1e18

                self._bpm.append((mono, wall, bpm))
                self._last_sample_mono = mono
                self._last_bpm = bpm
                self._last_wall = wall
                self._sample_total += 1

                # RR 间期（真实优先；否则生成带 “近似” 标记的伪 RR）
                rr = tuple(float(x) for x in (rr_intervals_ms or ()))
                if rr:
                    self._rr_real_seen = True
                    cursor = mono
                    for val in reversed(rr):
                        if 250.0 <= val <= 2500.0:
                            self._rr_real.append((cursor, val))
                            cursor -= val / 1000.0
                else:
                    self._rr_pseudo.append((mono, 60000.0 / max(20, bpm)))

                # 清理旧窗口
                keep_mono = mono - 1820.0
                while self._bpm and self._bpm[0][0] < keep_mono:
                    self._bpm.popleft()
                while self._rr_real and self._rr_real[0][0] < mono - 620.0:
                    self._rr_real.popleft()
                while self._rr_pseudo and self._rr_pseudo[0][0] < mono - 620.0:
                    self._rr_pseudo.popleft()

                if self._session is not None:
                    self._session["samples"].append((wall, bpm))
                    if bpm > 0:
                        n = int(self._session.get("bpm_n", 0)) + 1
                        self._session["bpm_n"] = n
                        self._session["bpm_sum"] = int(self._session.get("bpm_sum", 0)) + bpm
                        cur_min = int(self._session.get("bpm_min", 0) or 0)
                        cur_max = int(self._session.get("bpm_max", 0) or 0)
                        self._session["bpm_min"] = bpm if cur_min <= 0 else min(cur_min, bpm)
                        self._session["bpm_max"] = max(cur_max, bpm)

            # 第二步：HRV / 频谱 / 呼吸 / 专注分重计算 —— 只持 _compute_lock，
            # reset_stream/close 会等它算完，但界面线程的 snapshot() 无需等待。
            if self._enabled(7):
                rmssd, rmssd_approx = self._window_indicator(mono, float(self._param(7, "window_s")), "rmssd")
                pnn50, pnn50_approx = self._window_indicator(mono, float(self._param(8, "window_s")), "pnn50")
                sdnn, sdnn_approx = self._window_indicator(mono, float(self._param(9, "window_s")), "sdnn")
                lf_hf, lf_approx = self._spectral_ratio(mono)
                resp_rate, resp_approx = self._respiration(mono)
            else:
                rmssd = pnn50 = sdnn = lf_hf = resp_rate = None
                rmssd_approx = pnn50_approx = sdnn_approx = lf_approx = resp_approx = True
            focus_score = self._compute_focus(mono, rmssd)

            # 第三步：写回状态、告警判定、落 SQLite（延迟提交，锁外按秒批量 flush）
            with self._state.transaction():
                if self._closed:
                    return
                if self._mode == MODE_WORK:
                    notices.extend(self._update_focus_locked(mono, focus_score))

                self._update_horror_locked(mono, wall, bpm)
                self._update_human_locked(mono, wall, bpm)
                self._update_counter_attack_locked(mono, wall, bpm)

                green_max = int(self._param(5, "green_max"))
                red_min = int(self._param(5, "red_min"))
                color_zone = 0 if bpm < green_max else (2 if bpm >= red_min else 1)
                self._writer.record_sample(
                    ts=wall, day=day, bpm=bpm, zone=color_zone,
                    rmssd=rmssd, pnn50=pnn50, sdnn=sdnn,
                    lf_hf=lf_hf, resp=resp_rate, focus=focus_score,
                    mode=self._mode, rr_n=len(rr),
                )
                self._last_focus_score = focus_score
                self._live = {
                    "rmssd": rmssd, "rmssd_approx": rmssd_approx,
                    "pnn50": pnn50, "pnn50_approx": pnn50_approx,
                    "sdnn": sdnn, "sdnn_approx": sdnn_approx,
                    "lf_hf": lf_hf, "lf_approx": lf_approx,
                    "resp": resp_rate, "resp_approx": resp_approx,
                    "focus": focus_score,
                }
                # 实时 HRV 每日累计：只要这次算出了 HRV 指标就按采样间隔计入当天的
                # 有效时长与累计和 / 计数 —— 存在 hrv_daily.json，蓝牙断开重连、
                # 程序重启都接着同一天继续累计（不随 reset_stream 清零）。
                if self._enabled(7) and any(
                    v is not None for v in (rmssd, pnn50, sdnn, lf_hf, resp_rate)
                ):
                    dt = 1.0 if prev_mono is None else max(0.0, min(5.0, mono - prev_mono))
                    try:
                        self.hrv_daily.add_sample(wall, dt, {
                            "rmssd": rmssd, "pnn50": pnn50, "sdnn": sdnn,
                            "lf_hf": lf_hf, "resp": resp_rate,
                        })
                    except Exception:
                        logger.exception("记录 HRV 每日累计失败")

                need_derived = wall - self._last_derived_wall >= 30.0 or self._last_derived_wall < 0

            # 派生统计放在 _lock 之外执行（重活是 SQLite 聚合/趋势查询），
            # 只在首尾短暂加锁读写，界面 snapshot() 不再被它阻塞。
            if need_derived:
                self._refresh_derived_locked(mono, force=True)

            # 锁外批量提交样本（store 自带锁；最多延迟 1 秒 / 8 条）
            now_mono = time.monotonic()
            try:
                self._writer.flush_if_due(now_mono)
            except Exception:
                logger.exception("提交健康样本批次失败")

            # 跨天：新的日期写入后，再为昨天补写完整日报，并清理过期数据
            if prev_day:
                try:
                    self.generate_daily_report(prev_day)
                except Exception:
                    logger.exception("跨天生成日报失败")
                try:
                    retention = int(self._param(28, "retention_days"))
                    cutoff = _day_of(self._clock() - retention * 86400)
                    self._writer.cleanup_before(cutoff)
                except Exception:
                    logger.exception("跨天清理过期健康数据失败")

        self._send_notice(notices)

    # ================================================================
    # 指标计算
    # ================================================================
    def _window_rr(self, mono: float, window_s: float) -> tuple[list[tuple[float, float]], bool]:
        return compute_live.window_rr(mono, window_s, self._bpm, self._rr_real)

    def _window_indicator(self, mono: float, window_s: float, kind: str) -> tuple[float | None, bool]:
        return compute_live.window_indicator(mono, window_s, kind, self._bpm, self._rr_real)

    def _spectral_series(self, mono: float, window_s: float) -> tuple[np.ndarray, np.ndarray, bool] | None:
        return compute_live.spectral_series(mono, window_s, self._bpm, self._rr_real)

    def _spectral_ratio(self, mono: float) -> tuple[float | None, bool]:
        window_s = float(self._param(10, "window_s"))
        return compute_live.spectral_ratio(mono, window_s, self._bpm, self._rr_real)

    def _respiration(self, mono: float) -> tuple[float | None, bool]:
        window_s = float(self._param(11, "window_s"))
        return compute_live.respiration_rate(mono, window_s, self._bpm, self._rr_real)

    def _compute_focus(self, mono: float, rmssd: float | None) -> float | None:
        return compute_focus.focus_score(mono, self._bpm, rmssd)

    def _update_focus_locked(self, mono: float, score: float | None) -> list[tuple[str, str]]:
        notices: list[tuple[str, str]] = []
        if score is None:
            return notices
        good_score = float(self._param(14, "good_score"))
        distract_score = float(self._param(15, "distract_score"))
        min_hold = float(self._param(14, "min_hold_s"))
        hold_s = float(self._param(15, "hold_s"))
        cooldown_s = float(self._param(15, "cooldown_min")) * 60.0
        if self._work_last_mono is None:
            dt = 1.0
        else:
            dt = max(0.0, min(5.0, mono - self._work_last_mono))
        self._work_last_mono = mono

        if score >= good_score:
            self._focus_run_s += dt
            if not self._focus_run_counted and self._focus_run_s >= min_hold:
                self._effective_focus_s += self._focus_run_s
                self._focus_run_counted = True
            elif self._focus_run_counted:
                self._effective_focus_s += dt
        else:
            self._focus_run_s = 0.0
            self._focus_run_counted = False

        if score < distract_score:
            if self._distract_since is None:
                self._distract_since = mono
            if (mono - self._distract_since >= hold_s
                    and mono >= self._last_distract_alert_mono + cooldown_s
                    and self._enabled(15)):
                self._last_distract_alert_mono = mono
                self._distract_count += 1
                self._distract_episode = True
                notices.append(("专注度提醒", f"当前专注分 {score:.0f}，已持续分心一段时间，休息一下再继续。"))
        else:
            self._distract_since = None
            self._distract_episode = False
        return notices

    # ================================================================
    # 实时 HRV 每日累计 / 断连说明 / 近 7 天加权趋势
    # ================================================================
    def hrv_daily_summary(self, day: str | None = None) -> dict:
        """某天（默认今天）的 HRV 每日累计：有效时长、各指标均值、断连缺口。"""
        now = self._clock()
        out = self.hrv_daily.summary(day, now=now)
        today = _day_of(now) if not day else self._validate_day(day)
        out["day"] = today
        out["gaps"] = self._hrv_day_gaps(today, now=now)
        return out

    def hrv_weighted_trend(self, days: int = 7, end_day: str | None = None) -> dict:
        """近 N 天长期趋势的加权汇总：每天权重 = min(当日有效 HRV 时长, 6h)。"""
        return self.hrv_daily.weighted_summary(days=days, end_day=end_day, now=self._clock())

    def _hrv_day_gaps(self, day: str, now: float | None = None) -> list[dict]:
        """某一天「断过」的时段：来自连接会话日志（何时断开 / 何时重连 / 多久 / 原因）。

        包含两种：① 已结束的断开段（断在当天，或断开跨进当天）；② 当前仍未连上的一段。
        正在连接中的会话不算断开。
        """
        now = float(self._clock() if now is None else now)
        try:
            d0 = time.mktime(time.strptime(day, "%Y-%m-%d"))
        except (ValueError, OverflowError):
            return []
        d1 = d0 + 86400.0
        sessions = self.connect_log.snapshot()
        gaps: list[dict] = []
        for i, s in enumerate(sessions):
            disc = s.get("disconnected_at")
            if not disc:
                continue        # 正在连接中的会话不算断开
            disc = float(disc)
            reason = str(s.get("reason") or "意外断开")
            nxt = sessions[i + 1] if i + 1 < len(sessions) else None
            if nxt is None:
                # 最后一条已断开的会话至今没重连 → 从断开到现在的「进行中断开段」
                if now > disc and disc < d1 and now > d0:
                    gaps.append({
                        "start": disc, "end": None, "open": True,
                        "seconds": max(0.0, now - disc), "reason": reason,
                    })
                continue
            conn = float(nxt.get("connected_at") or 0.0)
            if conn > disc and disc < d1 and conn > d0:
                gaps.append({
                    "start": disc, "end": conn, "open": False,
                    "seconds": max(0.0, conn - disc), "reason": reason,
                })
        return gaps

    def _sedentary_value_text_locked(self) -> str:
        """监测面板功能 32 卡片上的一行摘要（现算，不读系统探针）。"""
        try:
            enabled = self._enabled(32)
        except Exception:
            enabled = True
        if not enabled:
            return "已关闭"
        try:
            snap = self.sedentary.snapshot(now=self._clock())
        except Exception:
            return "今日未提醒"
        if snap.ignored:
            return "今日已忽略"
        total = _fmt_sedentary_hm(snap.total_seconds)
        if snap.alerts > 0:
            return f"已坐 {total} · 提醒 {snap.alerts} 次"
        return f"已坐 {total}"

    # ================================================================
    # 派生统计（看板 / 基准 / 趋势）
    # ================================================================
    def _compute_body_state(self, day: str) -> dict:
        baseline_days = int(self._param(21, "baseline_days"))
        min_days = int(self._param(21, "min_days"))
        return self._derived.body_state(
            day, baseline_days=baseline_days, min_days=min_days,
        )

    def _refresh_derived_locked(self, mono: float, force: bool = False) -> None:
        """刷新身体状态 / 日看板 / 趋势缓存。

        SQLite 聚合与趋势查询都在 runtime._lock 之外执行，只在开头与结尾短暂
        加锁：add_sample 持 _compute_lock 调用，与 reset_stream/close 串行，
        但界面线程的 snapshot() 等查询不会再被整段刷新阻塞。
        """
        with self._state.transaction():
            wall = self._last_wall or self._clock()
            if not force and wall - self._last_derived_wall < 30.0:
                return
            self._last_derived_wall = wall
            day = self._day
        body = None
        try:
            body = self._compute_body_state(day)
        except Exception:
            logger.exception("刷新身体状态失败")
        dashboard = None
        trend: list[dict] = []
        try:
            baseline = self._derived.baseline(day, int(self._param(21, "baseline_days")))
            dashboard = self._derived.daily_stats(
                day, high_bpm=int(self._param(29, "high_bpm")),
                high_delta=int(self._param(29, "high_delta")),
                resting_bpm=baseline.get("resting_bpm") or None,
            )
            trend_days = 30 if str(self._param(30, "range")) == "30d" else 7
            trend = self._derived.trend(day, trend_days)
            with self._state.transaction():
                focus_s = self._effective_focus_s
                distract = self._distract_count
            self._writer.upsert_daily(
                day, avg_bpm=dashboard.get("avg_bpm"),
                avg_rmssd=dashboard.get("avg_rmssd"),
                avg_sdnn=dashboard.get("avg_sdnn"),
                high_pct=dashboard.get("high_pct"),
                focus_seconds=round(focus_s, 1),
                distract_count=distract,
                sample_count=dashboard.get("sample_count"),
            )
        except Exception:
            logger.exception("刷新每日看板失败")
        with self._state.transaction():
            if self._closed or day != self._day:
                return
            if body is not None:
                self._body_cache = body
            if dashboard is not None:
                self._dashboard_cache = dashboard
                self._trend_cache = trend

    def body_state(self, day: str | None = None) -> dict:
        with self._state.transaction():
            target = self._validate_day(day) if day else self._day
            is_today = target == self._day
        if not is_today:
            return self._compute_body_state(target)
        result = self._compute_body_state(target)
        with self._state.transaction():
            if target == self._day:
                self._body_cache = result
        return result

    def daily_dashboard(self, day: str | None = None) -> dict:
        with self._state.transaction():
            target = self._validate_day(day or self._day)
            is_today = target == self._day
            focus_s = round(self._effective_focus_s, 1)
            distract = self._distract_count
        stats = self._derived.daily_stats(target, **self._pressure_kwargs(target))
        if is_today:
            stats["focus_seconds"] = focus_s
            stats["distract_count"] = distract
        return stats

    def trend(self, days: int | None = None, end_day: str | None = None) -> list[dict]:
        with self._state.transaction():
            target = self._validate_day(end_day or self._day)
        if days is None:
            days = 30 if str(self._param(30, "range")) == "30d" else 7
        return self._derived.trend(target, int(days))

    def _sample_series(self, since: float, until: float) -> list[tuple[float, int, float | None]]:
        """读取 [since, until] 时间段的逐样本 ``(ts, bpm, focus)``，跨天时按天分别查询再合并。"""
        days = sorted({_day_of(since), _day_of(until)})
        rows: list[tuple[float, int, float | None]] = []
        for d in days:
            rows.extend(self._derived.series_since(d, since, until))
        rows.sort(key=lambda r: r[0])
        return rows

    def focus_series(self, seconds: float = 120.0) -> list[tuple[float, float]]:
        """最近 seconds 秒（默认 120）的实时专注曲线：``[(ts, focus)]``，只保留有专注分的样本。

        供任务模式窗口的 2D 专注曲线使用；直接读 SQLite 里已落库的样本（含未提交批次），
        所以断开重连、切出工作模式后仍能看到最近一段的真实走势。
        """
        now = max(float(self._clock()), float(self._last_wall or 0.0))
        since = now - max(10.0, float(seconds))
        try:
            rows = self._sample_series(since, now)
        except Exception:
            logger.exception("读取专注曲线失败")
            return []
        return [(ts, float(focus)) for ts, _bpm, focus in rows if focus is not None]

    def bpm_series(self, seconds: float = 180.0) -> list[tuple[float, int]]:
        """最近 seconds 秒（默认 180）的实时心率曲线：``[(ts, bpm)]``，供状态判定面板 2D 曲线使用。"""
        now = max(float(self._clock()), float(self._last_wall or 0.0))
        since = now - max(10.0, float(seconds))
        try:
            rows = self._sample_series(since, now)
        except Exception:
            logger.exception("读取心率曲线失败")
            return []
        return [(ts, int(bpm)) for ts, bpm, _focus in rows]

    def hour_distribution(self, day: str | None = None, period: bool | None = None) -> list[dict]:
        with self._state.transaction():
            target = self._validate_day(day or self._day)
        if period is None:
            period = str(self._param(31, "granularity")) == "period"
        return self._derived.hour_distribution(
            target, bool(period), **self._pressure_kwargs(target)
        )

    # ================================================================
    # 快照（界面线程只读）
    # ================================================================
    def snapshot(self) -> MonitorSnapshot:
        # 后台采样线程运行时，界面线程只读缓存；未启动后台线程的场景（测试/脚本）
        # 仍保持旧的“调用即采样”语义。彻底杜绝多个窗口的 snapshot 驱动系统探针。
        bg = self._activity_bg_thread
        if not self._activity_sampler_started and (bg is None or not bg.is_alive()):
            try:
                self.poll_activity(now=self._clock())
            except Exception:
                logger.exception("动态识别快照刷新失败")
        with self._state.transaction():
            mono = self._last_sample_mono
            live = self._live
            hrv_on = self._enabled(7)
            if hrv_on:
                rmssd_30, rmssd_approx = live["rmssd"], bool(live["rmssd_approx"])
                pnn50_60, pnn50_approx = live["pnn50"], bool(live["pnn50_approx"])
                sdnn_300, sdnn_approx = live["sdnn"], bool(live["sdnn_approx"])
                lf_hf, lf_approx = live["lf_hf"], bool(live["lf_approx"])
                resp_rate, resp_approx = live["resp"], bool(live["resp_approx"])
            else:
                rmssd_30 = pnn50_60 = sdnn_300 = lf_hf = resp_rate = None
                rmssd_approx = pnn50_approx = sdnn_approx = lf_approx = resp_approx = True
            focus_score = live["focus"]
            green_max = int(self._param(5, "green_max"))
            red_min = int(self._param(5, "red_min"))
            hr = int(self._last_bpm or 0)
            if hr <= 0:
                zcolor = "normal"
            elif hr < green_max:
                zcolor = "rest"
            elif hr >= red_min:
                zcolor = "high"
            else:
                zcolor = "normal"
            session_stats = dict(self._last_session_stats)
            if self._session is not None:
                n_sess = int(self._session.get("bpm_n", 0) or 0)
                if n_sess > 0:
                    s_min = int(self._session.get("bpm_min", 0) or 0)
                    s_max = int(self._session.get("bpm_max", 0) or 0)
                    session_stats = {
                        "avg_bpm": round(float(self._session.get("bpm_sum", 0)) / n_sess, 1),
                        "max_bpm": s_max, "min_bpm": s_min,
                        "range_bpm": s_max - s_min,
                    }
            body_state = str(self._body_cache.get("label") or "基准积累中")
            breath_phase, breath_text = self._breath_status_locked(mono)
            # 38 行 formatted values 缓存：两次样本之间 / 配置未变时直接复用；
            # 关键依赖做进 cache_key，任何一项变化都会重新格式化。
            cache_key = (
                int(self.features.version), hr, zcolor,
                rmssd_30, rmssd_approx, pnn50_60, pnn50_approx,
                sdnn_300, sdnn_approx, lf_hf, lf_approx, resp_rate, resp_approx,
                focus_score, self._mode,
                body_state, int(self._body_cache.get("days") or 0),
                float(self._body_cache.get("avg_bpm") or 0.0),
                self._session is not None, tuple(sorted(session_stats.items())),
                self._last_verdict, len(self._last_highlights),
                str(self._dashboard_cache.get("report_path") or ""),
                self._dashboard_cache.get("sample_count"),
                self._dashboard_cache.get("avg_bpm"),
                self._dashboard_cache.get("avg_rmssd"),
                self._dashboard_cache.get("high_pct"),
                self._distract_count, self._distract_since is not None,
                self._last_distract_alert_mono > -1e17,
                round(self._effective_focus_s, 1), self._sample_total,
                len(self._rr_real), self._rr_real_seen,
                self._last_sample_mono, self._activity_seq,
            )
            if cache_key == self._values_cache_key and self._values_cache is not None:
                values = dict(self._values_cache)
            else:
                values = self._format_values_locked(
                    hr=hr, zcolor=zcolor, rmssd=rmssd_30, rmssd_approx=rmssd_approx,
                    pnn50=pnn50_60, pnn50_approx=pnn50_approx, sdnn=sdnn_300, sdnn_approx=sdnn_approx,
                    lf_hf=lf_hf, lf_approx=lf_approx, resp=resp_rate, resp_approx=resp_approx,
                    focus_score=focus_score, body_state=body_state, session_stats=session_stats,
                    breath_text=breath_text,
                )
                self._values_cache_key = cache_key
                self._values_cache = dict(values)
            # 随计时/会话状态实时变化的几行始终现算（summary_text 内部很轻）
            values[32] = self._sedentary_value_text_locked()
            values[33] = breath_text
            values[34] = self._horror_value_text_locked()
            values[35] = self._counter_attack_value_text_locked()
            values[36] = (
                self._activity_view.summary_text() if self._activity_view is not None else "识别中…"
            )
            values[37] = self._human_value_text_locked()
            values[38] = self._jiao_zhu_value_text_locked()
            return MonitorSnapshot(
                mode=self._mode, hr=hr, zone_color=zcolor,
                connected=self._last_sample_mono is not None,
                rmssd_30=rmssd_30, rmssd_approx=rmssd_approx,
                pnn50_60=pnn50_60, pnn50_approx=pnn50_approx,
                sdnn_300=sdnn_300, sdnn_approx=sdnn_approx,
                lf_hf=lf_hf, lf_hf_approx=lf_approx,
                resp_rate=resp_rate, resp_approx=resp_approx,
                focus_score=focus_score,
                focus_seconds=round(self._effective_focus_s, 1),
                distract_count=self._distract_count,
                distracting=bool(self._distract_since is not None),
                body_state=body_state,
                session_active=self._session is not None,
                session_stats=session_stats,
                last_verdict=self._last_verdict,
                highlights=tuple(self._last_highlights),
                rr_real_count=len(self._rr_real),
                values=values,
            )

    def _breath_status_locked(self, mono: float | None) -> tuple[str, str]:
        if self._breath_status_override:
            text = self._breath_status_override
            return text.split(" ", 1)[0], text
        if not self._breath_on:
            return "未开始", "未开始"
        bpm = max(40, int(self._last_bpm or 60))
        inhale_s = int(self._param(33, "inhale_beats") or 4) * 60.0 / bpm
        exhale_s = int(self._param(33, "exhale_beats") or 6) * 60.0 / bpm
        cycle = max(0.5, inhale_s + exhale_s)
        now = mono if mono is not None else time.monotonic()
        elapsed = max(0.0, now - self._breath_start_mono) % cycle
        if elapsed < inhale_s:
            remain = inhale_s - elapsed
            phase = "吸气"
        else:
            remain = cycle - elapsed
            phase = "呼气"
        return phase, f"{phase} {remain:.1f}s"

    def _horror_value_text_locked(self) -> str:
        if not self._enabled(34):
            return "已关闭"
        return self._horror.summary_text()

    def _human_value_text_locked(self) -> str:
        if not self._enabled(37):
            return "已关闭"
        self._sync_human_tuning_locked()
        return self._human.snapshot(now_mono=self._last_sample_mono).summary_text()

    def _counter_attack_value_text_locked(self) -> str:
        if not self._enabled(35):
            return "已关闭"
        if self._counter_attack_music_playing:
            return "反击中 · 播放音乐"
        return self._counter_attack.summary_text(enabled=True, now_mono=self._last_sample_mono)

    def _jiao_zhu_value_text_locked(self) -> str:
        if not self._enabled(38):
            return "已关闭"
        if self._jiao_zhu_running:
            return f"降世中 · {self._jiao_zhu_mode}" if self._jiao_zhu_mode else "降世中"
        return "待命 · 手动开始"

    def _format_values_locked(self, *, hr: int, zcolor: str, rmssd, rmssd_approx,
                              pnn50, pnn50_approx, sdnn, sdnn_approx, lf_hf, lf_approx,
                              resp, resp_approx, focus_score, body_state,
                              session_stats: dict, breath_text: str) -> dict[int, str]:
        hrv_closed = not self._enabled(7)
        mode = self._mode
        body = self._body_cache
        body_days = int(body.get("days") or 0)
        body_avg_bpm = body.get("avg_bpm", 0) if body_days > 0 else 0
        session_active = self._session is not None
        hl_count = len(self._last_highlights)
        last_report = self._dashboard_cache.get("report_path") or ""
        model_path = str(self._param(23, "model_path") or "")
        quality = str(self._param(23, "quality"))
        theme = str(self._param(25, "theme"))
        budget = str(self._param(26, "budget"))
        trans_style = str(self._param(27, "style"))
        focus_feature_enabled = self.features.enabled(13)

        if self._last_distract_alert_mono > -1e17:
            distract_alerted = True
            distract_count = self._distract_count
            distracting = False
        else:
            distract_alerted = False
            distract_count = 0
            distracting = self._distract_since is not None

        if self._rr_real_seen:
            rr_real_seen = True
            rr_real_count = len(self._rr_real)
        else:
            rr_real_seen = False
            rr_real_count = 0

        window = str(self._param(4, "window"))
        intensity = str(self._param(6, "intensity"))
        effective_focus_s = self._effective_focus_s
        size = str(self._param(18, "size"))
        verdict = self._last_verdict
        scale_pct = int(self._param(24, "scale_pct"))
        max_particles = int(self._param(26, "max_particles"))
        duration_ms = int(self._param(27, "duration_ms"))
        sample_total = self._sample_total
        dashboard_sample_count = self._dashboard_cache.get("sample_count")
        if dashboard_sample_count:
            dashboard_avg_bpm = self._dashboard_cache.get("avg_bpm", 0)
            dashboard_avg_rmssd = self._dashboard_cache.get("avg_rmssd", 0)
            dashboard_high_pct = self._dashboard_cache.get("high_pct", 0)
        else:
            dashboard_avg_bpm = dashboard_avg_rmssd = dashboard_high_pct = 0
        range_value = str(self._param(30, "range"))
        granularity = str(self._param(31, "granularity"))
        horror_text = self._horror_value_text_locked()
        counter_attack_text = self._counter_attack_value_text_locked()
        activity_text = self._activity_view.summary_text() if self._activity_view is not None else "识别中…"
        human_text = self._human_value_text_locked()
        jiao_zhu_text = self._jiao_zhu_value_text_locked()

        return self._formatter.format_values(SnapshotFormatInput(
            hr=hr, zcolor=zcolor, hrv_closed=hrv_closed,
            rmssd=rmssd, rmssd_approx=rmssd_approx,
            pnn50=pnn50, pnn50_approx=pnn50_approx,
            sdnn=sdnn, sdnn_approx=sdnn_approx,
            lf_hf=lf_hf, lf_approx=lf_approx,
            resp=resp, resp_approx=resp_approx,
            rr_real_count=rr_real_count, rr_real_seen=rr_real_seen,
            mode=mode, focus_score=focus_score,
            focus_feature_enabled=focus_feature_enabled,
            effective_focus_s=effective_focus_s,
            distract_alerted=distract_alerted,
            distract_count=distract_count, distracting=distracting,
            body_state=body_state, body_days=body_days, body_avg_bpm=body_avg_bpm,
            session_active=session_active, session_stats=session_stats,
            highlights_count=hl_count, last_verdict=verdict,
            report_path=last_report, model_path=model_path,
            quality=quality, scale_pct=scale_pct, theme=theme,
            max_particles=max_particles, budget=budget,
            trans_style=trans_style, duration_ms=duration_ms,
            sample_total=sample_total,
            dashboard_sample_count=dashboard_sample_count,
            dashboard_avg_bpm=dashboard_avg_bpm,
            dashboard_avg_rmssd=dashboard_avg_rmssd,
            dashboard_high_pct=dashboard_high_pct,
            window=window, intensity=intensity, size=size,
            range_value=range_value, granularity=granularity,
            breath_text=breath_text,
            horror_text=horror_text, counter_attack_text=counter_attack_text,
            activity_text=activity_text, human_text=human_text,
            jiao_zhu_text=jiao_zhu_text,
        ))