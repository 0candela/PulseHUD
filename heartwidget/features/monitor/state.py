"""MonitorRuntime 的运行期内存状态与唯一状态锁。

本模块只保存内存状态，不访问 SQLite、报告文件、FeatureStore 或系统探针。
MonitorRuntime 通过同名属性代理读写这里的数据，每个字段只有本对象这一份数据源。
"""

from __future__ import annotations

import threading
from collections import deque

from ..activity_detect import ActivitySnapshot

MODE_NORMAL = "normal"
MODE_WORK = "work"
MODE_GAME = "game"


class MonitorState:
    """MonitorRuntime 的状态容器；`transaction()` 返回唯一状态锁。"""

    def __init__(self, *, day: str, activity_enabled: bool = False,
                 activity_view: ActivitySnapshot | None = None) -> None:
        # 唯一状态锁：Runtime 只能通过 transaction() 使用。
        self._lock = threading.RLock()

        # 动态识别快照与序列号
        self._activity_view = activity_view if activity_view is not None else ActivitySnapshot()
        self._activity_enabled = bool(activity_enabled)
        self._activity_seq = 0

        # 样本窗口（mono 秒）
        self._bpm: deque[tuple[float, float, int]] = deque(maxlen=3000)  # (mono, wall, bpm)
        self._rr_real: deque[tuple[float, float]] = deque(maxlen=3000)   # (mono, rr_ms)
        self._rr_pseudo: deque[tuple[float, float]] = deque(maxlen=3000)
        self._rr_real_seen = False
        self._last_sample_mono: float | None = None
        self._last_bpm = 0
        self._last_wall = 0.0
        self._day = day
        self._sample_total = 0

        # 当日工作模式累计
        self._mode = MODE_NORMAL
        self._effective_focus_s = 0.0
        self._distract_count = 0
        self._work_last_mono: float | None = None
        self._focus_run_s = 0.0
        self._focus_run_counted = False
        self._distract_since: float | None = None
        self._distract_episode = False
        self._last_distract_alert_mono = -1e18
        self._last_focus_score: float | None = None

        # 游戏单局
        self._session: dict | None = None
        self._last_verdict = ""
        self._last_highlights: list[dict] = []
        self._last_session_stats: dict = {}

        # 呼吸引导（引导呼吸放松窗口同步状态）
        self._breath_on = False
        self._breath_start_mono = 0.0
        self._breath_status_override: str | None = None

        # 派生缓存
        self._last_derived_wall = -1e18
        self._body_cache: dict = {"label": "基准积累中", "days": 0, "avg_bpm": 0.0, "today_avg": 0.0}
        self._dashboard_cache: dict = {}
        self._trend_cache: list[dict] = []
        self._live: dict = {
            "rmssd": None, "rmssd_approx": True, "pnn50": None, "pnn50_approx": True,
            "sdnn": None, "sdnn_approx": True, "lf_hf": None, "lf_approx": True,
            "resp": None, "resp_approx": True, "focus": None,
        }
        self._values_cache_key: tuple | None = None
        self._values_cache: dict[int, str] | None = None

        # 生命周期与功能标志
        self._closed = False
        self._counter_attack_music_playing = False
        self._jiao_zhu_running = False
        self._jiao_zhu_mode = ""

    def transaction(self):
        """返回唯一状态锁（RLock），用于保持原有的 with self._lock 锁窗口。"""
        return self._lock