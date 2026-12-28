"""展示类功能的独立全息展示窗（监测面板 > 展示类功能点击进入）。

设计参考大厂数据看板：深色全息底图 + 侧边导航 + 大数字主指标 + 环形仪表 +
实时曲线 / 趋势对比 / 时段分布。数据全部来自 MonitorRuntime 的实时快照与
本地 SQLite（recent_samples / daily_dashboard / trend / hour_distribution）。
"""

from __future__ import annotations

import datetime as _dt
import math
import time

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QDialog

from ...features import feature_spec
from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.primitives import (
    draw_text, fill_rect, glow, holo_stops, inflate, lin_grad, norm_text_path,
    rgb, rounded_path, translate_path,
)
from .cyber_frame import build_cyber_backdrop, clip_cyber_surface, paint_cyber_frame, paint_toggle_switch
from .holo_paint import draw_book_button, draw_close_button, draw_holo_title, draw_settings_button

FW, FH = 760.0, 660.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_FAM_EN = ["Bahnschrift", "Segoe UI", "Microsoft YaHei UI"]
_CLOSE_RECT = QRectF(FW - 52.0, 19.0, 30.0, 30.0)
_BOOK_RECT = QRectF(FW - 92.0, 19.0, 30.0, 30.0)   # 关闭键左侧：当前指标/页面的独立说明书
_SETTINGS_RECT = QRectF(FW - 92.0 - 8.0 - 30.0, 19.0, 30.0, 30.0)  # 书本左侧：设置齿轮入口
# 顶部模块启停开关：整个「实时 HRV 计算」展示模块（含四个展示页）默认关闭，手动点开/关闭
_ENABLE_RECT = QRectF(FW - 242.0, 22.0, 104.0, 24.0)
_SHOWCASE_MASTER_FID = 7
# HRV 页顶部五项实时指标切换条：在内容区上方横向排布，原有主指标卡/指标卡/走势图整体下移
_HRV_TAB_H = 30.0
_HRV_TAB_GAP = 8.0
_HRV_BODY_DY = 40.0
_RAIL_X = 22.0
_RAIL_Y = 86.0
_RAIL_W = 166.0
_RAIL_H = FH - 108.0
_CONTENT_X = 202.0
_CONTENT_Y = 86.0
_CONTENT_W = FW - _CONTENT_X - 24.0
_CONTENT_H = FH - _CONTENT_Y - 24.0

# 展示类功能：HRV 实时指标 + 数据看板三项（功能类保持 FeatureSettingsDialog 不变）
SHOWCASE_FEATURE_IDS: frozenset[int] = frozenset({7, 8, 9, 10, 11, 29, 30, 31})

# 页面顺序与元信息
PAGES: tuple[tuple[str, str, str, str], ...] = (
    ("hrv", "生命体征", "HRV 实时监测", "实时副交感神经与呼吸指标"),
    ("daily", "每日看板", "今日健康数据", "平均心率 · HRV · 高压负荷"),
    ("trend", "长期趋势", "周 / 月变化", "按天聚合的长期走势"),
    ("hour", "时段分布", "每日节律", "找出紧张与疲惫的时段"),
)
PAGE_KEYS: tuple[str, ...] = tuple(p[0] for p in PAGES)
PAGE_BY_KEY: dict[str, tuple[str, str, str, str]] = {p[0]: p for p in PAGES}
FEATURE_PAGE_MAP: dict[int, str] = {
    7: "hrv", 8: "hrv", 9: "hrv", 10: "hrv", 11: "hrv",
    29: "daily", 30: "trend", 31: "hour",
}
HRV_METRIC_IDS: tuple[int, ...] = (7, 8, 9, 10, 11)

# 指标元信息：id -> (英文键, 标题, 简称, 单位, 最小值, 最大值, 推荐低, 推荐高, 窗口, 小数位)
_METRICS: dict[int, dict] = {
    7: {"key": "rmssd", "name": "RMSSD", "short": "RMSSD", "cn": "实时 RMSSD",
        "unit": "ms", "min": 0.0, "max": 120.0, "good": (20.0, 80.0), "window": "30 秒窗口", "fmt": 1,
        "desc": "相邻 RR 间期差值平方均值平方根 · 反映迷走神经活性"},
    8: {"key": "pnn50", "name": "pNN50", "short": "pNN50", "cn": "实时 pNN50",
        "unit": "%", "min": 0.0, "max": 100.0, "good": (10.0, 60.0), "window": "1 分钟窗口", "fmt": 1,
        "desc": "相邻 RR 差值超过 50ms 的比例 · 副交感活跃参考"},
    9: {"key": "sdnn", "name": "SDNN", "short": "SDNN", "cn": "实时 SDNN",
        "unit": "ms", "min": 0.0, "max": 150.0, "good": (20.0, 100.0), "window": "5 分钟窗口", "fmt": 1,
        "desc": "窗口内全部正常 RR 间期的标准差 · 整体心率波动度"},
    10: {"key": "lf_hf", "name": "LF / HF", "short": "LF/HF", "cn": "HRV 频域平衡",
         "unit": "", "min": 0.0, "max": 4.0, "good": (0.5, 2.5), "window": "5 分钟窗口", "fmt": 2,
         "desc": "低频 / 高频功率比值 · 交感与迷走神经平衡参考"},
    11: {"key": "resp", "name": "RESP", "short": "呼吸频率", "cn": "实时呼吸频率",
         "unit": "次/分", "min": 6.0, "max": 28.0, "good": (10.0, 20.0), "window": "90 秒窗口", "fmt": 1,
         "desc": "由呼吸性窦性心律不齐（RSA）估算 · 安静状态下更准确"},
}

_ZONE_REST = rgb(56, 232, 160)
_ZONE_NORMAL = rgb(255, 214, 64)
_ZONE_HIGH = rgb(255, 96, 118)
_CYAN = rgb(56, 232, 255)
_PINK = rgb(244, 114, 182)
_VIOLET = rgb(168, 120, 255)
_MUTED = rgb(128, 152, 190)

_BACKDROP_CACHE: dict[tuple[int, int], QPixmap] = {}


def is_showcase_feature(fid: int) -> bool:
    return int(fid) in SHOWCASE_FEATURE_IDS


def showcase_page_for(fid: int) -> str:
    return FEATURE_PAGE_MAP.get(int(fid), "hrv")


def enable_rect() -> QRectF:
    """顶部模块启停开关的活动区域。"""
    return QRectF(_ENABLE_RECT)


def settings_rect() -> QRectF:
    """顶部齿轮设置按钮的活动区域（说明书本图标左侧）。"""
    return QRectF(_SETTINGS_RECT)


def _showcase_backdrop(w: int, h: int) -> QPixmap:
    """兼容旧调用：返回透明位图；统一背景由 paint_cyber_frame 绘制。"""
    key = (int(w), int(h))
    cached = _BACKDROP_CACHE.get(key)
    if cached is not None:
        return QPixmap(cached)
    pix = QPixmap(max(1, key[0]), max(1, key[1]))
    pix.fill(Qt.transparent)
    if len(_BACKDROP_CACHE) >= 3:
        _BACKDROP_CACHE.clear()
    _BACKDROP_CACHE[key] = pix
    return pix


def _fmt_num(v, fmt: int = 1, dash: str = "—") -> str:
    if v is None:
        return dash
    try:
        f = float(v)
    except (TypeError, ValueError):
        return dash
    if not math.isfinite(f):
        return dash
    return f"{f:.{fmt}f}"


def _fmt_duration(seconds: float) -> str:
    s = max(0, int(round(float(seconds or 0))))
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def _safe_call(fn, default):
    try:
        return fn()
    except Exception:
        return default


class FeatureShowcaseDialog(QDialog):
    """展示类功能的全息数据展示窗（单实例复用，可切换 4 个展示页）。"""

    def __init__(self, parent, spec, store, runtime=None, *, on_closed=None, recent_samples=None) -> None:
        super().__init__(parent)
        self.spec = spec
        self.store = store
        self.runtime = runtime
        self._recent_samples_provider = recent_samples
        self._on_closed = on_closed
        self.fid = int(spec.fid)
        self.page_key = showcase_page_for(self.fid)
        self._focus_fid = self.fid if self.fid in HRV_METRIC_IDS else 7
        self._trend_days = 7
        self._hour_period = False
        try:
            if str(store.param(30, "range")) == "30d":
                self._trend_days = 30
            self._hour_period = str(store.param(31, "granularity")) == "period"
        except Exception:
            pass

        self._hover_key = ""
        self._drag = False
        self._drag_off = QPointF()
        self._page_t = 1.0
        self._page_anim: QVariantAnimation | None = None
        self._info_window = None
        self._settings_window = None
        self._data_timer = QTimer(self)
        self._data_timer.setInterval(2000)
        self._data_timer.timeout.connect(self._refresh_data)
        self._update_timer_interval()
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(140)
        self._anim_timer.timeout.connect(self.update)
        self._t0 = time.monotonic()

        # 实时数据缓存
        self._snap = None
        self._recent: list[dict] = []
        self._daily: dict = {}
        self._trend: list[dict] = []
        self._hourly: list[dict] = []
        self._hourly_period: list[dict] = []
        # HRV 每日累计（断连继续累计、明确记录断开区间）与近 N 天有效时长加权趋势
        self._hrv_day: dict = {}
        self._hrv_weighted: dict = {}
        # 上次全量刷新的页面：打开 / 切页 / 重新启用时全量拉一次；之后的定时拍只刷新当前页
        self._last_refresh_page = ""

        self.setWindowTitle(f"{spec.title} · 全息展示")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(FW), int(FH))
        self.setMouseTracking(True)
        self._backdrop = _showcase_backdrop(int(FW), int(FH))
        self._refresh_data()
        self._data_timer.start()
        self._anim_timer.start()

    # ------------------------------------------------------------------
    # 外部接口（SparkWindow 调用）
    # ------------------------------------------------------------------
    def set_feature(self, fid: int) -> None:
        fid = int(fid)
        if fid not in SHOWCASE_FEATURE_IDS:
            return
        self.fid = fid
        self.spec = feature_spec(fid)
        self.setWindowTitle(f"{self.spec.title} · 全息展示")
        self.page_key = showcase_page_for(fid)
        self._update_timer_interval()
        if fid in HRV_METRIC_IDS:
            self._focus_fid = fid
        self._hover_key = ""
        self._update_timer_interval()
        self._close_settings_window()
        self._sync_info_window()
        self._start_page_anim()
        self._refresh_data()
        self.update()

    def shows_fid(self, fid: int) -> bool:
        return int(fid) == self.fid

    def is_feature_enabled(self) -> bool:
        """当前展示模块（入口 fid 7）是否已开启；默认关闭，可在窗口右上角手动打开。"""
        try:
            return bool(self.store.enabled(_SHOWCASE_MASTER_FID))
        except Exception:
            return False

    def _clear_data(self) -> None:
        self._snap = None
        self._recent = []
        self._daily = {}
        self._trend = []
        self._hourly = []
        self._hourly_period = []
        self._hrv_day = {}
        self._hrv_weighted = {}
        self._last_refresh_page = ""

    def _is_running(self) -> bool:
        return self.is_feature_enabled()

    def _toggle_enabled(self) -> bool:
        new_val = not self.is_feature_enabled()
        try:
            self.store.set_enabled(_SHOWCASE_MASTER_FID, new_val)
        except Exception:
            pass
        # 开关真正生效：关闭时清空实时缓存并让运行时停止 HRV 计算；
        # 重新开启时清掉旧缓存，下一拍采样恢复计算。
        if self.runtime is not None:
            try:
                self.runtime.reset_hrv_live()
            except Exception:
                pass
        if not new_val:
            self._clear_data()
            self._anim_timer.stop()
        else:
            self._refresh_data()
            if self.isVisible() and not self._anim_timer.isActive():
                self._anim_timer.start()
        # 同步监测面板上的卡片状态点（入口默认关闭，开启后卡片点亮）
        parent = self.parent()
        if parent is not None:
            try:
                if hasattr(parent, "_on_feature_saved"):
                    parent._on_feature_saved(_SHOWCASE_MASTER_FID)
                if hasattr(parent, "update"):
                    parent.update()
            except RuntimeError:
                pass
        self.update()
        return new_val

    # ------------------------------------------------------------------
    # 几何 / 命中
    # ------------------------------------------------------------------
    def _rail_rect(self) -> QRectF:
        return QRectF(_RAIL_X, _RAIL_Y, _RAIL_W, _RAIL_H)

    def _nav_rect(self, key: str) -> QRectF:
        idx = PAGE_KEYS.index(key) if key in PAGE_KEYS else 0
        return QRectF(_RAIL_X + 10.0, _RAIL_Y + 14.0 + idx * 60.0, _RAIL_W - 20.0, 52.0)

    def _content_rect(self) -> QRectF:
        return QRectF(_CONTENT_X, _CONTENT_Y, _CONTENT_W, _CONTENT_H)

    def _range_rect(self, key: str) -> QRectF:
        base = QRectF(_CONTENT_X + _CONTENT_W - 172.0, _CONTENT_Y + 5.0, 82.0, 28.0)
        if key == "30d":
            base.translate(90.0, 0.0)
        return base

    def _hour_mode_rect(self, key: str) -> QRectF:
        base = QRectF(_CONTENT_X + _CONTENT_W - 172.0, _CONTENT_Y + 5.0, 82.0, 28.0)
        if key == "period":
            base.translate(90.0, 0.0)
        return base

    def hrv_tab_rects(self) -> dict[int, QRectF]:
        """HRV 页顶部 5 个指标切换选项的命中矩形（按目录顺序）。"""
        gap = _HRV_TAB_GAP
        w = (_CONTENT_W - gap * (len(HRV_METRIC_IDS) - 1)) / len(HRV_METRIC_IDS)
        return {
            fid: QRectF(_CONTENT_X + i * (w + gap), _CONTENT_Y, w, _HRV_TAB_H)
            for i, fid in enumerate(HRV_METRIC_IDS)
        }

    def _hrv_metric_rects(self) -> dict[int, QRectF]:
        y = _CONTENT_Y + _HRV_BODY_DY + 188.0
        gap = 10.0
        w = (_CONTENT_W - 3.0 * gap) / 4.0
        out: dict[int, QRectF] = {}
        others = [fid for fid in HRV_METRIC_IDS if fid != self._focus_fid]
        for i, fid in enumerate(others):
            out[fid] = QRectF(_CONTENT_X + i * (w + gap), y, w, 104.0)
        return out

    def _sync_info_window(self) -> None:
        """说明书为固定完整单页：切换指标/页面时不改写、不重弹。"""
        dlg = self._info_window
        if dlg is None:
            return
        try:
            if not dlg.isVisible():
                return
        except RuntimeError:
            self._info_window = None

    def _open_settings_window(self):
        """右上角齿轮按钮：在展示窗右侧打开当前功能/指标的设置窗。"""
        from .feature_settings_dialog import FeatureSettingsDialog
        from .placement import place_beside
        dlg = self._settings_window
        if dlg is not None:
            try:
                if dlg.isVisible():
                    if self.isVisible():
                        place_beside(self, dlg, gap=10, align_top=True)
                    dlg.raise_()
                    dlg.activateWindow()
                    return dlg
            except RuntimeError:
                self._settings_window = None
        # 同一时间只保留一个辅助窗口（说明窗与设置窗互斥）
        info = self._info_window
        if info is not None:
            try:
                info.close()
            except Exception:
                pass
            self._info_window = None
        spec = feature_spec(self.fid)
        dlg = FeatureSettingsDialog(self, spec, self.store, runtime=self.runtime,
                                    on_saved=self._on_settings_saved)
        self._settings_window = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_settings_dialog(d))
        if self.isVisible():
            place_beside(self, dlg, gap=10, align_top=True)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        self.update()
        return dlg

    def _on_settings_saved(self, fid: int) -> None:
        try:
            self._refresh_data()
        except Exception:
            pass
        parent = self.parent()
        if parent is not None:
            try:
                if hasattr(parent, "_on_feature_saved"):
                    parent._on_feature_saved(fid)
            except RuntimeError:
                pass

    def _forget_settings_dialog(self, dlg) -> None:
        if self._settings_window is dlg:
            self._settings_window = None
        self.update()

    def _close_settings_window(self) -> None:
        dlg = self._settings_window
        self._settings_window = None
        if dlg is not None:
            try:
                dlg.close()
            except Exception:
                pass

    def _open_info_window(self) -> None:
        """右上角书本按钮：在展示窗右侧打开包含全部指标与页面说明的完整说明书。"""
        from .hrv_info_dialog import HrvInfoDialog
        from .placement import place_beside
        self._close_settings_window()
        dlg = self._info_window
        if dlg is not None:
            try:
                if dlg.isVisible():
                    if self.isVisible():
                        place_beside(self, dlg, gap=10, align_top=True)
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._info_window = None
        dlg = HrvInfoDialog(self)
        self._info_window = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_info_dialog(d))
        if self.isVisible():
            place_beside(self, dlg, gap=10, align_top=True)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        self.update()

    def _forget_info_dialog(self, dlg) -> None:
        if self._info_window is dlg:
            self._info_window = None
        self.update()

    def _focus_metric(self, fid: int) -> None:
        fid = int(fid)
        if fid not in HRV_METRIC_IDS or fid == self._focus_fid:
            return
        self._focus_fid = fid
        self.fid = fid
        try:
            self.spec = feature_spec(fid)
            self.setWindowTitle(f"{self.spec.title} · 全息展示")
        except Exception:
            pass
        self._close_settings_window()
        self._sync_info_window()
        self.update()

    def _hit_at(self, pos: QPointF) -> str:
        if _CLOSE_RECT.contains(pos):
            return "close"
        if _ENABLE_RECT.contains(pos):
            return "enable"
        if _BOOK_RECT.contains(pos):
            return "book"
        if _SETTINGS_RECT.contains(pos):
            return "settings"
        for key in PAGE_KEYS:
            if self._nav_rect(key).contains(pos):
                return f"nav:{key}"
        if self.page_key == "trend":
            for key in ("7d", "30d"):
                if self._range_rect(key).contains(pos):
                    return f"range:{key}"
        if self.page_key == "hour":
            for key in ("hour", "period"):
                if self._hour_mode_rect(key).contains(pos):
                    return f"hour:{key}"
        if self.page_key == "hrv":
            for fid, rect in self.hrv_tab_rects().items():
                if rect.contains(pos):
                    return f"tab:{fid}"
            for fid, rect in self._hrv_metric_rects().items():
                if rect.contains(pos):
                    return f"metric:{fid}"
        return ""

    # ------------------------------------------------------------------
    # 数据加载
    # ------------------------------------------------------------------
    def _update_timer_interval(self) -> None:
        """实时页 2 秒刷新；趋势/时段分布这类按天聚合的页面 3 秒刷新即可。"""
        interval = 2000 if self.page_key in ("hrv", "daily") else 3000
        self._data_timer.setInterval(interval)

    def _refresh_data(self, *, full: bool = False) -> None:
        # 模块总开关关闭：停止实时计算/数据库刷新，页面只显示关闭提示
        if not self._is_running():
            self._clear_data()
            if self._anim_timer.isActive():
                self._anim_timer.stop()
            self.update()
            return
        if self.isVisible() and not self._anim_timer.isActive():
            self._anim_timer.start()
        rt = self.runtime
        if rt is None:
            self._clear_data()
            self.update()
            return
        # 打开 / 切页 / 重新启用时做一次全量加载（保证各页缓存齐全）；
        # 之后的定时拍只查询当前可见页需要的数据，不再每次同时拉
        # 240 条明细 + 日看板 + 趋势 + 两套时段分布。
        page = self.page_key
        load_all = bool(full) or page != self._last_refresh_page
        self._last_refresh_page = page
        self._snap = _safe_call(rt.snapshot, None)
        if load_all or page == "hrv":
            provider = self._recent_samples_provider
            if callable(provider):
                n = 240 if load_all else 180
                self._recent = _safe_call(lambda: provider(n), []) or []
        if load_all or page == "daily":
            self._daily = _safe_call(lambda: rt.daily_dashboard(), {}) or {}
        if load_all or page in ("hrv", "daily"):
            self._hrv_day = _safe_call(lambda: rt.hrv_daily_summary(), {}) or {}
        if load_all or page == "trend":
            self._trend = _safe_call(lambda: rt.trend(days=self._trend_days), []) or []
            self._hrv_weighted = _safe_call(lambda: rt.hrv_weighted_trend(days=self._trend_days), {}) or {}
        if load_all:
            self._hourly = _safe_call(lambda: rt.hour_distribution(period=False), []) or []
            self._hourly_period = _safe_call(lambda: rt.hour_distribution(period=True), []) or []
        elif page == "hour":
            data = _safe_call(lambda: rt.hour_distribution(period=self._hour_period), []) or []
            if self._hour_period:
                self._hourly_period = data
            else:
                self._hourly = data
        self.update()

    # ------------------------------------------------------------------
    # 动画 / 事件
    # ------------------------------------------------------------------
    def _start_page_anim(self) -> None:
        if self._page_anim is not None:
            try:
                self._page_anim.stop()
                self._page_anim.deleteLater()
            except RuntimeError:
                pass
        anim = QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(220)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.valueChanged.connect(self._on_page_step)
        self._page_anim = anim
        self._page_t = 0.0
        anim.start()

    def _on_page_step(self, value) -> None:
        self._page_t = max(0.0, min(1.0, float(value)))
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._data_timer.start()
        self._anim_timer.stop()
        self._refresh_data()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._data_timer.stop()
        self._anim_timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._data_timer.stop()
        self._anim_timer.stop()
        if self._page_anim is not None:
            try:
                self._page_anim.stop()
            except RuntimeError:
                pass
        dlg = self._info_window
        if dlg is not None:
            try:
                dlg.close()
            except Exception:
                pass
            self._info_window = None
        self._close_settings_window()
        if callable(self._on_closed):
            try:
                self._on_closed(self)
            except Exception:
                pass
        super().closeEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key == Qt.Key_Escape:
            self.close()
            return
        if key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            idx = PAGE_KEYS.index(self.page_key)
            if key in (Qt.Key_Right, Qt.Key_Down):
                idx = (idx + 1) % len(PAGE_KEYS)
            else:
                idx = (idx - 1) % len(PAGE_KEYS)
            self._set_page(PAGE_KEYS[idx])
            return
        super().keyPressEvent(event)

    def _set_page(self, key: str) -> None:
        if key not in PAGE_BY_KEY or key == self.page_key:
            return
        self.page_key = key
        page_fids = [f.fid for f in (feature_spec(7), feature_spec(8), feature_spec(9),
                                     feature_spec(10), feature_spec(11), feature_spec(29),
                                     feature_spec(30), feature_spec(31))
                     if FEATURE_PAGE_MAP.get(f.fid) == key]
        if page_fids:
            # 主 fid 尽量与页面一致：HRV 保持当前 focus，其余为页面代表功能
            self.fid = self._focus_fid if key == "hrv" else page_fids[0]
            try:
                self.spec = feature_spec(self.fid)
                self.setWindowTitle(f"{self.spec.title} · 全息展示")
            except Exception:
                pass
        self._hover_key = ""
        self._update_timer_interval()
        self._close_settings_window()
        self._sync_info_window()
        self._start_page_anim()
        self._refresh_data()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        pos = event.position()
        if _CLOSE_RECT.contains(pos):
            self.close()
            return
        if _ENABLE_RECT.contains(pos):
            self._toggle_enabled()
            return
        if _BOOK_RECT.contains(pos):
            self._open_info_window()
            return
        if _SETTINGS_RECT.contains(pos):
            self._open_settings_window()
            return
        for key in PAGE_KEYS:
            if self._nav_rect(key).contains(pos):
                self._set_page(key)
                return
        if self.page_key == "trend":
            for key, days in (("7d", 7), ("30d", 30)):
                if self._range_rect(key).contains(pos):
                    if self._trend_days != days:
                        self._trend_days = days
                        self._refresh_data()
                    return
        if self.page_key == "hour":
            if self._hour_mode_rect("hour").contains(pos) and self._hour_period:
                self._hour_period = False
                self._refresh_data()
                return
            if self._hour_mode_rect("period").contains(pos) and not self._hour_period:
                self._hour_period = True
                self._refresh_data()
                return
        if self.page_key == "hrv":
            for fid, rect in self.hrv_tab_rects().items():
                if rect.contains(pos):
                    self._focus_metric(fid)
                    return
            for fid, rect in self._hrv_metric_rects().items():
                if rect.contains(pos):
                    self._focus_metric(fid)
                    return
        if pos.y() < 70.0:
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        key = self._hit_at(event.position())
        if key != self._hover_key:
            self._hover_key = key
            self.update()
        if key and key != "":
            self.setCursor(Qt.PointingHandCursor)
        elif event.position().y() < 70.0:
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover_key:
            self._hover_key = ""
            self.update()
        super().leaveEvent(event)

    # ------------------------------------------------------------------
    # 绘制入口
    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        w, h = self.width(), self.height()
        p.drawPixmap(0, 0, self._backdrop)
        clip_cyber_surface(p, w, h)
        paint_cyber_frame(p, w, h, 16.0, 8.0)
        self._paint_header(p, w)
        self._paint_rail(p)
        if not self._is_running():
            # 模块关闭：不绘制实时数字/图表/动画，只显示关闭说明遮罩
            self._paint_disabled_overlay(p)
            p.end()
            return
        # 内容区页面切换入场
        t = self._page_t
        p.save()
        p.setClipRect(QRectF(_CONTENT_X - 4.0, _CONTENT_Y - 4.0, _CONTENT_W + 8.0, _CONTENT_H + 10.0))
        p.setOpacity(0.15 + 0.85 * t)
        p.translate(14.0 * (1.0 - t), 0.0)
        if self.page_key == "hrv":
            self._paint_hrv_page(p)
        elif self.page_key == "daily":
            self._paint_daily_page(p)
        elif self.page_key == "trend":
            self._paint_trend_page(p)
        else:
            self._paint_hour_page(p)
        p.restore()
        # 顶部与底部细微扫描高光
        scan = (time.monotonic() - self._t0) * 0.22 % 1.0
        p.save()
        p.setPen(QPen(rgb(120, 232, 255, 0), 1.0))
        sy = 74.0 + scan * (h - 90.0)
        lg = QLinearGradient(0, sy - 18, 0, sy + 18)
        lg.setColorAt(0.0, rgb(120, 232, 255, 0))
        lg.setColorAt(0.5, rgb(120, 232, 255, 10))
        lg.setColorAt(1.0, rgb(120, 232, 255, 0))
        p.fillRect(QRectF(10.0, sy - 18.0, w - 20.0, 36.0), lg)
        p.restore()
        p.end()

    # ------------------------------------------------------------------
    # 通用绘制件
    # ------------------------------------------------------------------
    def _paint_disabled_overlay(self, p: QPainter) -> None:
        """模块关闭时的内容区静止遮罩：不显示任何实时数字/图表。"""
        r = self._content_rect()
        card = QRectF(r.x() + 28.0, r.y() + 116.0, r.width() - 56.0, 300.0)
        tk = current_tokens()
        draw_aux_panel(p, card, role="panel", tokens=tk)
        cx = card.center().x()
        cy = card.y() + 60.0
        # 电源图标
        p.save()
        p.setBrush(tk.canvas)
        p.setPen(QPen(rgb(140, 176, 220, 185), 1.8))
        p.drawEllipse(QPointF(cx, cy), 26.0, 26.0)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgb(170, 198, 232, 205), 2.0))
        p.drawArc(QRectF(cx - 10.0, cy - 10.0, 20.0, 20.0), 128 * 16, 284 * 16)
        p.setPen(QPen(rgb(206, 228, 250, 230), 2.2))
        p.drawLine(QPointF(cx, cy - 13.0), QPointF(cx, cy - 1.0))
        p.restore()
        draw_text(p, QRectF(card.x() + 16.0, cy + 36.0, card.width() - 32.0, 30.0),
                  "实时 HRV 模块已关闭", 18.0, rgb(226, 240, 255), bold=True, families=_FAM,
                  align=Qt.AlignCenter)
        draw_text(p, QRectF(card.x() + 24.0, cy + 74.0, card.width() - 48.0, 20.0),
                  "当前不计算 RMSSD / pNN50 / SDNN / LF-HF / 呼吸频率", 10.2,
                  rgb(164, 190, 222), families=_FAM, align=Qt.AlignCenter, elide=True)
        draw_text(p, QRectF(card.x() + 24.0, cy + 96.0, card.width() - 48.0, 20.0),
                  "所有实时数字、图表与动画均已暂停，也不再读取或刷新实时数据", 10.2,
                  rgb(148, 174, 208), families=_FAM, align=Qt.AlignCenter, elide=True)
        sep = QRectF(card.x() + 48.0, cy + 126.0, card.width() - 96.0, 1.0)
        p.save()
        p.setPen(Qt.NoPen)
        sep_col = QColor(tk.border_strong)
        sep_col.setAlpha(max(0, min(160, tk.alpha_for(90))))
        p.setBrush(lin_grad(sep, [(0.0, QColor(sep_col.red(), sep_col.green(), sep_col.blue(), 0)),
                                  (0.5, sep_col),
                                  (1.0, QColor(sep_col.red(), sep_col.green(), sep_col.blue(), 0))], 0.0))
        p.drawRect(sep)
        p.restore()
        draw_text(p, QRectF(card.x() + 20.0, cy + 136.0, card.width() - 40.0, 22.0),
                  "点击窗口右上角「已关闭」开关即可开启实时计算与全息展示", 10.4,
                  rgb(128, 226, 255), bold=True, families=_FAM, align=Qt.AlignCenter, elide=True)
        draw_text(p, QRectF(card.x() + 20.0, cy + 162.0, card.width() - 40.0, 18.0),
                  "左侧仍可切换页面；开启后恢复对应页面的实时数据与走势", 9.0,
                  rgb(128, 152, 186), families=_FAM, align=Qt.AlignCenter, elide=True)

    def _paint_header(self, p: QPainter, w: int) -> None:
        spec_title = getattr(self.spec, "title", "全息展示")
        page_title = PAGE_BY_KEY[self.page_key][1]
        draw_holo_title(p, "全息数据展示", 32.0, 18.0, 22.0, 70)
        sub = f"HOLO INSIGHT // {page_title}  ·  {spec_title}"
        draw_text(p, QRectF(33.0, 46.0, 400.0, 16.0), sub, 9.4, rgb(150, 186, 226),
                  families=_FAM, elide=True)
        # 实时状态胶囊（模块关闭时显示暂停，不再呼吸闪烁）
        running = self._is_running()
        pulse = (0.5 + 0.5 * math.sin((time.monotonic() - self._t0) * 2.6)) if running else 0.0
        live_r = QRectF(w - 350.0, 22.0, 98.0, 24.0)
        tk = current_tokens()
        draw_aux_panel(p, live_r, role="muted", radius=live_r.height() / 2.0, tokens=tk)
        dx, dy = live_r.x() + 15.0, live_r.center().y()
        if running:
            glow(p, dx, dy, 10.0, _ZONE_REST, int(80 + 90 * pulse))
        p.save()
        p.setPen(Qt.NoPen)
        if running:
            p.setBrush(rgb(120, 255, 210, int(170 + 80 * pulse)))
        else:
            p.setBrush(rgb(142, 164, 196, 185))
        p.drawEllipse(QPointF(dx, dy), 3.2, 3.2)
        p.restore()
        draw_text(p, QRectF(live_r.x() + 25.0, live_r.y(), live_r.width() - 30.0, live_r.height()),
                  "LIVE 实时同步" if running else "PAUSED 暂停", 9.0 if running else 8.8,
                  rgb(206, 248, 242) if running else rgb(168, 188, 214), bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        # 模块启停开关：位于齿轮设置按钮左侧，点击切换并持久化
        self._paint_enable_switch(p)
        # 齿轮设置按钮：打开当前功能/指标的设置窗
        self._paint_settings_button(p)
        # 书本按钮：打开包含全部指标说明的完整说明书（单页，不随切换变化）
        self._paint_book_button(p)
        # 关闭按钮
        draw_close_button(p, _CLOSE_RECT, hot=self._hover_key == "close")
        # 顶部分隔线（统一中性 Token，不再使用独立霓虹渐变）
        line = QRectF(24.0, 73.0, w - 48.0, 1.0)
        p.save()
        p.setPen(Qt.NoPen)
        div_col = QColor(tk.border_strong)
        p.setBrush(lin_grad(line, [
            (0.0, QColor(div_col.red(), div_col.green(), div_col.blue(), 0)),
            (0.22, div_col),
            (0.78, div_col),
            (1.0, QColor(div_col.red(), div_col.green(), div_col.blue(), 0)),
        ], 0.0))
        p.drawRect(line)
        p.restore()

    def _paint_enable_switch(self, p: QPainter) -> None:
        """顶部模块启停开关：胶囊内显示「已开启 / 已关闭」+ 滑动开关，点击即切换并保存。"""
        r = _ENABLE_RECT
        on = self.is_feature_enabled()
        hot = self._hover_key == "enable"
        tk = current_tokens()
        draw_aux_panel(p, r, role="card", radius=r.height() / 2.0,
                       selected=on, hover=(hot and not on), accent=_CYAN, tokens=tk)
        draw_text(p, QRectF(r.x() + 9.0, r.y(), 46.0, r.height()),
                  "已开启" if on else "已关闭", 9.0,
                  rgb(206, 250, 255) if on else rgb(160, 182, 212),
                  bold=on, families=_FAM)
        paint_toggle_switch(p, QRectF(r.right() - 45.0, r.y() + 3.0, 38.0, 18.0), on, hot=hot)

    def _paint_settings_button(self, p: QPainter) -> None:
        """书本按钮左侧的齿轮按钮：打开当前功能/指标的设置窗。"""
        opened = False
        dlg = self._settings_window
        if dlg is not None:
            try:
                opened = bool(dlg.isVisible())
            except RuntimeError:
                self._settings_window = None
        draw_settings_button(p, _SETTINGS_RECT, hot=self._hover_key == "settings", active=opened)

    def _paint_book_button(self, p: QPainter) -> None:
        """关闭键左侧的书本按钮：打开包含全部指标的完整说明书（打开时保持点亮）。"""
        opened = False
        dlg = self._info_window
        if dlg is not None:
            try:
                opened = bool(dlg.isVisible())
            except RuntimeError:
                self._info_window = None
        draw_book_button(p, _BOOK_RECT, hot=self._hover_key == "book", active=opened)

    def _paint_rail(self, p: QPainter) -> None:
        rail = self._rail_rect()
        tk = current_tokens()
        draw_aux_panel(p, rail, role="panel", tokens=tk)
        draw_text(p, QRectF(rail.x() + 16.0, rail.y() + 14.0, 130.0, 14.0), "INSIGHT MODULES", 8.0,
                  rgb(120, 160, 200), families=_FAM_EN)
        for key, label, sub, _hint in PAGES:
            r = self._nav_rect(key)
            active = key == self.page_key
            hot = self._hover_key == f"nav:{key}"
            self._paint_nav_item(p, key, label, sub, r, active, hot)
        # 底部数据源小卡
        info = QRectF(rail.x() + 10.0, rail.bottom() - 86.0, rail.width() - 20.0, 74.0)
        draw_aux_panel(p, info, role="muted", tokens=tk)
        draw_text(p, QRectF(info.x() + 12.0, info.y() + 9.0, info.width() - 24.0, 14.0),
                  "DATA SOURCE", 7.8, rgb(110, 150, 190), families=_FAM_EN)
        running = self._is_running()
        draw_text(p, QRectF(info.x() + 12.0, info.y() + 25.0, info.width() - 24.0, 16.0),
                  "本地 SQLite · 实时" if running else "本地 SQLite · 已暂停", 9.2,
                  rgb(196, 234, 250) if running else rgb(160, 184, 214), bold=True, families=_FAM)
        draw_text(p, QRectF(info.x() + 12.0, info.y() + 44.0, info.width() - 24.0, 14.0),
                  "每 1 秒自动刷新" if running else "开启后恢复刷新", 8.4,
                  rgb(126, 156, 192), families=_FAM)

    def _paint_nav_item(self, p: QPainter, key: str, label: str, sub: str, r: QRectF,
                        active: bool, hot: bool) -> None:
        tk = current_tokens()
        if active:
            draw_aux_panel(p, r, role="card", selected=True, accent=_CYAN, tokens=tk)
        else:
            draw_aux_panel(p, r, role="card", hover=hot, tokens=tk)
        # 左侧高亮条
        if active:
            p.save()
            bar = QRectF(r.x() + 2.0, r.y() + 10.0, 2.6, r.height() - 20.0)
            c0 = QColor(tk.accent)
            c0.setAlpha(tk.alpha_for(230))
            c1 = QColor(tk.accent_pink)
            c1.setAlpha(tk.alpha_for(230))
            p.setPen(Qt.NoPen)
            p.setBrush(lin_grad(bar, [(0.0, c0), (1.0, c1)], 90.0))
            p.drawPath(rounded_path(bar, 1.3))
            p.restore()
        # 图标
        ic = self._nav_icon_color(active, hot)
        cx, cy = r.x() + 26.0, r.center().y()
        p.save()
        p.setBrush(Qt.NoBrush)
        pen = QPen(ic, 1.5)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        if key == "hrv":
            # 心电折线
            path2 = QPainterPath()
            path2.moveTo(cx - 10, cy)
            path2.lineTo(cx - 5, cy)
            path2.lineTo(cx - 2.5, cy - 6)
            path2.lineTo(cx + 1.5, cy + 6)
            path2.lineTo(cx + 4.5, cy - 2)
            path2.lineTo(cx + 10, cy)
            p.drawPath(path2)
        elif key == "daily":
            # 四宫格
            for dx in (-7, 1):
                for dy in (-7, 1):
                    p.drawRoundedRect(QRectF(cx + dx, cy + dy, 6, 6), 1.2, 1.2)
        elif key == "trend":
            path2 = QPainterPath()
            path2.moveTo(cx - 9, cy + 6)
            path2.lineTo(cx - 3, cy - 1)
            path2.lineTo(cx + 2, cy + 3)
            path2.lineTo(cx + 9, cy - 7)
            p.drawPath(path2)
            p.drawLine(QPointF(cx + 4, cy - 7), QPointF(cx + 9, cy - 7))
            p.drawLine(QPointF(cx + 9, cy - 7), QPointF(cx + 9, cy - 2))
        else:
            # 柱状
            for i, hh in enumerate((6, 12, 8, 4)):
                p.drawLine(QPointF(cx - 7 + i * 4.5, cy + 7), QPointF(cx - 7 + i * 4.5, cy + 7 - hh))
        p.restore()
        draw_text(p, QRectF(r.x() + 46.0, r.y() + 7.0, r.width() - 54.0, 20.0), label, 11.4,
                  rgb(244, 252, 255) if active else rgb(196, 216, 242), bold=True, families=_FAM)
        draw_text(p, QRectF(r.x() + 46.0, r.y() + 26.0, r.width() - 54.0, 15.0), sub, 8.2,
                  rgb(158, 206, 238) if active else rgb(112, 138, 174), families=_FAM, elide=True)

    @staticmethod
    def _nav_icon_color(active: bool, hot: bool) -> QColor:
        if active:
            return rgb(150, 246, 255)
        return rgb(188, 216, 246) if hot else rgb(126, 152, 190)

    def _paint_card(self, p: QPainter, r: QRectF, *, accent: QColor | None = None,
                    hot: bool = False, fill_a: int = 168, ch: float = 10.0,
                    role: str = "card") -> None:
        # fill_a / ch 保留旧调用签名；底板颜色与圆角统一由当前 Token 派生。
        tk = current_tokens()
        accent = accent or _CYAN
        draw_aux_panel(p, r, role=role, hover=hot, accent=accent, tokens=tk)
        # 顶部短语义强调线（比例受 Token 透明度联动，不再画整条霓虹边框）
        p.save()
        top_line = QRectF(r.x() + 12.0, r.y() + 1.0, min(92.0, r.width() * 0.30), 1.5)
        top_col = QColor(accent)
        top_col.setAlpha(min(190, tk.alpha_for(150 if hot else 88)))
        p.setPen(Qt.NoPen)
        p.setBrush(top_col)
        p.drawRect(top_line)
        p.restore()

    def _paint_section_label(self, p: QPainter, x: float, y: float, text: str,
                             color: QColor | None = None) -> None:
        color = color or rgb(150, 190, 232)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(x + 3.0, y + 8.0), 2.4, 2.4)
        p.restore()
        draw_text(p, QRectF(x + 12.0, y, 360.0, 16.0), text, 10.0, color, bold=True, families=_FAM)

    def _draw_big_value(self, p: QPainter, x: float, y: float, text: str, px: float = 46.0,
                        *, stops=None, glow_color: QColor | None = None) -> float:
        """渐变大字（返回渲染宽度）。"""
        stops = stops or holo_stops()
        path = translate_path(norm_text_path(text, px, families=_FAM_EN, bold=True), x, y)
        b = path.boundingRect()
        if glow_color is not None:
            glow(p, b.center().x(), b.center().y(), max(b.width(), b.height()) * 0.58, glow_color, 46)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(lin_grad(QRectF(b.x(), b.y(), max(1.0, b.width()), max(1.0, b.height())),
                                   stops, 0.0)))
        p.drawPath(path)
        p.restore()
        return float(b.width())

    def _draw_ring(self, p: QPainter, cx: float, cy: float, radius: float, ratio: float,
                   color: QColor, *, thickness: float = 8.0, track: bool = True,
                   start_deg: float = 90.0, span_deg: float = 360.0, ticks: bool = True) -> None:
        ratio = max(0.0, min(1.0, float(ratio)))
        rr = QRectF(cx - radius, cy - radius, radius * 2.0, radius * 2.0)
        p.save()
        p.setBrush(Qt.NoBrush)
        if track:
            pen = QPen(rgb(120, 170, 230, 40), thickness)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawArc(rr, int(start_deg * 16), int(-span_deg * 16))
        if ratio > 0.005:
            pen = QPen(color, thickness)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            # Qt 角度逆时针为正；从 start 顺时针扫 span*ratio
            p.drawArc(rr, int(start_deg * 16), int(-span_deg * ratio * 16))
        if ticks:
            p.setPen(QPen(rgb(150, 220, 255, 90), 1.0))
            for i in range(36):
                ang = math.radians(90.0 - i * 10.0)
                inner = radius + thickness * 0.5 + 3.0
                outer = inner + (5.0 if i % 3 == 0 else 2.4)
                p.drawLine(QPointF(cx + math.cos(ang) * inner, cy - math.sin(ang) * inner),
                           QPointF(cx + math.cos(ang) * outer, cy - math.sin(ang) * outer))
        p.restore()

    def _draw_metric_tile(self, p: QPainter, r: QRectF, fid: int, *, focused: bool = False) -> None:
        m = _METRICS[fid]
        val, approx = self._metric_value(fid)
        hot = self._hover_key == f"metric:{fid}"
        accent = _VIOLET if fid in (10, 11) else _CYAN
        self._paint_card(p, r, accent=accent, hot=hot or focused, fill_a=150 if not focused else 185, ch=9.0)
        if focused:
            bar = QRectF(r.x() + 2.0, r.y() + 12.0, 2.6, r.height() - 24.0)
            p.save()
            tk = current_tokens()
            bar_col = QColor(tk.accent)
            bar_col.setAlpha(tk.alpha_for(230))
            p.setPen(Qt.NoPen)
            p.setBrush(bar_col)
            p.drawPath(rounded_path(bar, 1.3))
            p.restore()
        draw_text(p, QRectF(r.x() + 14.0, r.y() + 10.0, r.width() - 24.0, 16.0), m["short"], 9.6,
                  rgb(156, 204, 238), bold=True, families=_FAM, elide=True)
        val_txt = _fmt_num(val, m["fmt"])
        draw_text(p, QRectF(r.x() + 14.0, r.y() + 28.0, r.width() - 22.0, 34.0), val_txt, 24.0,
                  rgb(242, 252, 255), bold=True, families=_FAM_EN, elide=True)
        if m["unit"]:
            draw_text(p, QRectF(r.x() + 14.0, r.y() + 58.0, r.width() - 24.0, 14.0), m["unit"], 8.6,
                      rgb(146, 184, 222), families=_FAM)
        elif approx and val is not None:
            draw_text(p, QRectF(r.x() + 14.0, r.y() + 58.0, r.width() - 24.0, 14.0), "近似比值", 8.4,
                      rgb(146, 184, 222), families=_FAM)
        # 推荐区间进度条
        lo, hi = m["good"]
        span = max(1e-6, m["max"] - m["min"])
        bar = QRectF(r.x() + 14.0, r.bottom() - 20.0, r.width() - 28.0, 4.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(100, 140, 200, 48))
        p.drawRoundedRect(bar, 2.0, 2.0)
        g0 = (lo - m["min"]) / span
        g1 = (hi - m["min"]) / span
        p.setBrush(rgb(90, 230, 190, 110))
        p.drawRoundedRect(QRectF(bar.x() + bar.width() * g0, bar.y(), bar.width() * (g1 - g0), 4.0), 2.0, 2.0)
        if val is not None:
            frac = max(0.0, min(1.0, (float(val) - m["min"]) / span))
            p.setBrush(accent)
            p.drawEllipse(QPointF(bar.x() + bar.width() * frac, bar.center().y()), 4.2, 4.2)
            glow(p, bar.x() + bar.width() * frac, bar.center().y(), 9.0, accent, 110)
        p.restore()
        if approx and val is not None:
            draw_text(p, QRectF(r.right() - 42.0, r.y() + 10.0, 32.0, 14.0), "近似", 7.6,
                      rgb(255, 200, 120, 210), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)

    # ------------------------------------------------------------------
    # 数据取值辅助
    # ------------------------------------------------------------------
    def _metric_value(self, fid: int) -> tuple[float | None, bool]:
        snap = self._snap
        if snap is None:
            return None, True
        attr = {7: "rmssd_30", 8: "pnn50_60", 9: "sdnn_300", 10: "lf_hf", 11: "resp_rate"}[fid]
        flag = {7: "rmssd_approx", 8: "pnn50_approx", 9: "sdnn_approx",
                10: "lf_hf_approx", 11: "resp_approx"}[fid]
        val = getattr(snap, attr, None)
        approx = bool(getattr(snap, flag, True))
        return val, approx

    def _today_samples(self) -> list[dict]:
        today = _dt.date.today().isoformat()
        return [r for r in self._recent if str(r.get("day") or "") == today]

    # ------------------------------------------------------------------
    # 页面 1：HRV 实时生命体征
    # ------------------------------------------------------------------
    def _paint_hrv_tabs(self, p: QPainter) -> None:
        """HRV 页顶部五项指标切换条：点击切换当前主指标（原有指标卡/走势图保持不动）。"""
        for fid, r in self.hrv_tab_rects().items():
            m = _METRICS[fid]
            active = fid == self._focus_fid
            hot = self._hover_key == f"tab:{fid}"
            tk = current_tokens()
            draw_aux_panel(p, r, role="muted", selected=active,
                           hover=(hot and not active), accent=_CYAN, tokens=tk)
            if active:
                p.save()
                line_col = QColor(150, 246, 255)
                line_col.setAlpha(tk.alpha_for(235))
                p.setPen(QPen(line_col, 2.2))
                p.drawLine(QPointF(r.x() + 16.0, r.bottom() - 1.0),
                           QPointF(r.right() - 16.0, r.bottom() - 1.0))
                p.restore()
            draw_text(p, r, m["short"], 9.4,
                      rgb(238, 252, 255) if active else (rgb(206, 232, 252) if hot else rgb(150, 184, 220)),
                      bold=active, families=_FAM, align=Qt.AlignCenter)

    def _paint_hrv_page(self, p: QPainter) -> None:
        x, y0, w = _CONTENT_X, _CONTENT_Y, _CONTENT_W
        m = _METRICS[self._focus_fid]
        val, approx = self._metric_value(self._focus_fid)
        self._paint_hrv_tabs(p)
        y = y0 + _HRV_BODY_DY
        # Hero 主指标卡
        hero = QRectF(x, y, w, 176.0)
        self._paint_card(p, hero, accent=_CYAN, fill_a=190, ch=12.0, role="panel")
        # 左侧柔光
        glow(p, hero.x() + 70.0, hero.y() + 80.0, 150.0, rgb(56, 232, 255), 28)
        self._paint_section_label(p, hero.x() + 20.0, hero.y() + 15.0,
                                  f"PRIMARY INDEX // {m['name']}", rgb(128, 214, 246))
        draw_text(p, QRectF(hero.x() + 20.0, hero.y() + 36.0, 300.0, 22.0), m["cn"], 12.8,
                  rgb(206, 228, 252), bold=True, families=_FAM)
        val_txt = _fmt_num(val, m["fmt"])
        if val is None:
            val_txt = "--"
        vw = self._draw_big_value(p, hero.x() + 20.0, hero.y() + 63.0, val_txt, 48.0,
                                  stops=holo_stops(), glow_color=_CYAN)
        if m["unit"]:
            draw_text(p, QRectF(hero.x() + 28.0 + vw, hero.y() + 88.0, 80.0, 22.0), m["unit"], 11.0,
                      rgb(160, 214, 242), bold=True, families=_FAM)
        # 状态徽标
        badge = QRectF(hero.x() + 20.0, hero.y() + 126.0, 96.0, 22.0)
        badge_txt = "采集中" if val is None else ("近似值 · 仅趋势" if approx else "真实 RR 计算")
        badge_col = rgb(255, 196, 120) if (val is None or approx) else rgb(104, 242, 196)
        bp = rounded_path(badge, 11.0)
        p.save()
        p.setPen(QPen(QColor(badge_col.red(), badge_col.green(), badge_col.blue(), 170), 1.0))
        p.setBrush(QColor(badge_col.red(), badge_col.green(), badge_col.blue(), 34))
        p.drawPath(bp)
        p.restore()
        draw_text(p, badge, badge_txt, 8.8, badge_col, bold=True, families=_FAM, align=Qt.AlignCenter)
        today_eff = float((self._hrv_day or {}).get("effective_seconds") or 0.0)
        win_txt = m["window"] + (f" · 今日有效 {_fmt_duration(today_eff)}" if today_eff > 0 else "")
        draw_text(p, QRectF(hero.x() + 124.0, hero.y() + 126.0, 220.0, 22.0), win_txt, 9.0,
                  rgb(136, 170, 208), families=_FAM, elide=True)
        draw_text(p, QRectF(hero.x() + 20.0, hero.y() + 150.0, 292.0, 16.0), m["desc"], 8.6,
                  rgb(126, 156, 194), families=_FAM, elide=True)
        # 右侧环形仪表
        cx, cy = hero.right() - 108.0, hero.center().y() + 2.0
        ratio = 0.0 if val is None else (float(val) - m["min"]) / max(1e-6, m["max"] - m["min"])
        lo, hi = m["good"]
        in_good = val is not None and lo <= float(val) <= hi
        ring_col = rgb(96, 240, 204) if in_good else (rgb(255, 190, 104) if val is not None else rgb(96, 128, 168))
        glow(p, cx, cy, 86.0, ring_col, 38)
        self._draw_ring(p, cx, cy, 62.0, ratio, ring_col, thickness=8.0)
        draw_text(p, QRectF(cx - 56.0, cy - 22.0, 112.0, 18.0), m["name"], 9.4,
                  rgb(150, 204, 238), bold=True, families=_FAM_EN, align=Qt.AlignCenter)
        draw_text(p, QRectF(cx - 56.0, cy - 3.0, 112.0, 22.0),
                  "偏稳" if in_good else ("偏离区间" if val is not None else "等待数据"), 12.0,
                  rgb(238, 252, 255), bold=True, families=_FAM, align=Qt.AlignCenter)
        draw_text(p, QRectF(cx - 56.0, cy + 19.0, 112.0, 14.0),
                  f"参考 {lo:g}–{hi:g}", 8.0, rgb(126, 160, 198), families=_FAM, align=Qt.AlignCenter)

        # 其余四项指标卡
        for fid, rect in self._hrv_metric_rects().items():
            self._draw_metric_tile(p, rect, fid)

        # 实时走势卡
        chart = QRectF(x, y + 304.0, w, _CONTENT_H - _HRV_BODY_DY - 304.0)
        self._paint_series_chart_card(p, chart, self._focus_fid, m)

    def _paint_series_chart_card(self, p: QPainter, card: QRectF, fid: int, m: dict) -> None:
        self._paint_card(p, card, accent=_CYAN, fill_a=152, ch=10.0, role="panel")
        key = m["key"]
        pts: list[tuple[float, float | None]] = []
        for row in self._recent[-180:]:
            v = row.get(key)
            try:
                vv = float(v) if v is not None else None
            except (TypeError, ValueError):
                vv = None
            if vv is not None and not math.isfinite(vv):
                vv = None
            pts.append((float(row.get("ts") or 0.0), vv))
        vals = [v for _, v in pts if v is not None]
        self._paint_section_label(p, card.x() + 18.0, card.y() + 12.0, f"实时走势 · {m['cn']}")
        if vals:
            avg = sum(vals) / len(vals)
            draw_text(p, QRectF(card.right() - 240.0, card.y() + 11.0, 222.0, 16.0),
                      f"均值 {avg:.{m['fmt']}f}  峰值 {max(vals):.{m['fmt']}f}  最新 {vals[-1]:.{m['fmt']}f}",
                      8.8, rgb(150, 196, 232), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        plot = QRectF(card.x() + 46.0, card.y() + 46.0, card.width() - 64.0, card.height() - 86.0)
        self._paint_plot_frame(p, plot, m["unit"])
        if len(vals) < 2:
            draw_text(p, plot, "等待实时样本 · 连接手环后自动绘制", 10.0, rgb(120, 152, 190),
                      families=_FAM, align=Qt.AlignCenter)
            return
        vmin, vmax = min(vals), max(vals)
        if abs(vmax - vmin) < 1e-6:
            vmax = vmin + 1.0
        pad = (vmax - vmin) * 0.18
        lo, hi = vmin - pad, vmax + pad
        color = _VIOLET if fid in (10, 11) else _CYAN
        # 推荐区间淡带
        g0, g1 = m["good"]
        if hi > g0 and lo < g1:
            y_hi = plot.bottom() - (max(lo, min(hi, g1)) - lo) / (hi - lo) * plot.height()
            y_lo = plot.bottom() - (max(lo, min(hi, g0)) - lo) / (hi - lo) * plot.height()
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(90, 230, 190, 18))
            p.drawRect(QRectF(plot.x(), y_hi, plot.width(), max(1.0, y_lo - y_hi)))
            p.restore()
        # 网格与 y 轴标签
        for i in range(5):
            yy = plot.bottom() - plot.height() * i / 4.0
            p.save()
            p.setPen(QPen(rgb(120, 170, 230, 24), 1.0))
            p.drawLine(QPointF(plot.x(), yy), QPointF(plot.right(), yy))
            p.restore()
            vv = lo + (hi - lo) * i / 4.0
            draw_text(p, QRectF(card.x() + 6.0, yy - 8.0, 36.0, 16.0), f"{vv:.0f}", 7.6,
                      rgb(110, 142, 182), families=_FAM_EN, align=Qt.AlignRight | Qt.AlignVCenter)
        # 路径（按连续非空段）
        n = len(pts)
        step_x = plot.width() / max(1, n - 1)
        segments: list[list[tuple[float, float]]] = []
        cur: list[tuple[float, float]] = []
        for i, (_ts, v) in enumerate(pts):
            if v is None:
                if cur:
                    segments.append(cur)
                    cur = []
                continue
            px = plot.x() + i * step_x
            py = plot.bottom() - (v - lo) / (hi - lo) * plot.height()
            cur.append((px, py))
        if cur:
            segments.append(cur)
        for seg in segments:
            if len(seg) < 2:
                continue
            line = QPainterPath()
            line.moveTo(seg[0][0], seg[0][1])
            for px, py in seg[1:]:
                line.lineTo(px, py)
            area = QPainterPath(line)
            area.lineTo(seg[-1][0], plot.bottom())
            area.lineTo(seg[0][0], plot.bottom())
            area.closeSubpath()
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(lin_grad(plot, [
                (0.0, QColor(color.red(), color.green(), color.blue(), 74)),
                (1.0, QColor(color.red(), color.green(), color.blue(), 0)),
            ], 90.0))
            p.drawPath(area)
            p.setBrush(Qt.NoBrush)
            pen = QPen(color, 2.0)
            pen.setJoinStyle(Qt.RoundJoin)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawPath(line)
            p.restore()
        # 末端发光点
        last_seg = segments[-1] if segments else []
        if last_seg:
            lx, ly = last_seg[-1]
            glow(p, lx, ly, 12.0, color, 130)
            p.save()
            p.setPen(QPen(rgb(255, 255, 255, 235), 1.2))
            p.setBrush(rgb(236, 254, 255))
            p.drawEllipse(QPointF(lx, ly), 3.2, 3.2)
            p.restore()
        # x 轴时间标签
        if pts:
            def _label(ts: float) -> str:
                try:
                    return time.strftime("%H:%M:%S", time.localtime(ts))
                except Exception:
                    return ""
            idx_last = n - 1
            for i in sorted(set([0, n // 2, n - 1])):
                ts = pts[i][0]
                lx = plot.x() + i * step_x
                if i == 0:
                    lab_rect, al = QRectF(lx - 4.0, plot.bottom() + 8.0, 90.0, 16.0), Qt.AlignLeft
                elif i == idx_last:
                    lab_rect, al = QRectF(lx - 86.0, plot.bottom() + 8.0, 90.0, 16.0), Qt.AlignRight
                else:
                    lab_rect, al = QRectF(lx - 45.0, plot.bottom() + 8.0, 90.0, 16.0), Qt.AlignHCenter
                draw_text(p, lab_rect, _label(ts), 7.8,
                          rgb(110, 142, 182), families=_FAM, align=al | Qt.AlignVCenter)

    def _paint_plot_frame(self, p: QPainter, plot: QRectF, unit: str) -> None:
        tk = current_tokens()
        draw_aux_panel(p, plot, role="canvas", tokens=tk)

    # ------------------------------------------------------------------
    # 页面 2：每日健康数据看板
    # ------------------------------------------------------------------
    def _paint_daily_page(self, p: QPainter) -> None:
        x, y, w = _CONTENT_X, _CONTENT_Y, _CONTENT_W
        d = self._daily or {}
        snap = self._snap
        avg_bpm = d.get("avg_bpm") or (getattr(snap, "hr", 0) if snap else 0)
        max_bpm = d.get("max_bpm") or 0
        min_bpm = d.get("min_bpm") or 0
        avg_rmssd = d.get("avg_rmssd") or (getattr(snap, "rmssd_30", 0) / 2.0 if snap and getattr(snap, "rmssd_30", None) else 0)
        high_pct = float(d.get("high_pct") or 0.0)
        samples = int(d.get("sample_count") or 0)
        # HRV 每日累计（断连继续累计、只做断点标记）与今日断开记录
        hd = self._hrv_day or {}
        eff_sec = float(hd.get("effective_seconds") or 0.0)
        gaps = [g for g in (hd.get("gaps") or []) if isinstance(g, dict)]
        cap_h = float(hd.get("cap_hours") or 6.0)
        gap_total = sum(float(g.get("seconds") or 0.0) for g in gaps)
        # 顶部 4 张 KPI
        gap = 10.0
        kw = (w - 3.0 * gap) / 4.0
        kpis = [
            ("平均心率", _fmt_num(avg_bpm, 0), "BPM", "AVG BPM", _CYAN,
             f"峰值 {max_bpm} · 谷值 {min_bpm}" if samples else "等待今日样本"),
            ("平均 HRV", _fmt_num(avg_rmssd, 1), "ms", "AVG RMSSD", _VIOLET,
             f"有效累计 {_fmt_duration(eff_sec)}" if eff_sec > 0 else ("RMSSD 日均值" if samples else "等待今日样本")),
            ("高压占比", _fmt_num(high_pct, 1), "%", "HIGH LOAD", _ZONE_HIGH,
             f"高压 {float(d.get('high_seconds') or 0):.0f} 秒" if samples else "等待今日样本"),
            ("有效专注", _fmt_duration(d.get("focus_seconds") or 0), "", "FOCUS TIME", _ZONE_REST,
             f"分心提醒 {int(d.get('distract_count') or 0)} 次"),
        ]
        for i, (label, val, unit, en, accent, sub) in enumerate(kpis):
            r = QRectF(x + i * (kw + gap), y, kw, 110.0)
            self._paint_card(p, r, accent=accent, fill_a=165, ch=9.0)
            glow(p, r.x() + 16.0, r.y() + 12.0, 42.0, accent, 22)
            draw_text(p, QRectF(r.x() + 14.0, r.y() + 11.0, r.width() - 24.0, 15.0), en, 7.4,
                      QColor(accent.red(), accent.green(), accent.blue(), 180), families=_FAM_EN)
            draw_text(p, QRectF(r.x() + 14.0, r.y() + 27.0, r.width() - 24.0, 16.0), label, 9.4,
                      rgb(178, 208, 238), bold=True, families=_FAM)
            vw = self._draw_big_value(p, r.x() + 14.0, r.y() + 45.0, val, 26.0,
                                      stops=[(0.0, rgb(238, 252, 255)),
                                             (1.0, QColor(accent.red(), accent.green(), accent.blue(), 255))],
                                      glow_color=None)
            if unit:
                draw_text(p, QRectF(r.x() + 18.0 + vw, r.y() + 55.0, 48.0, 14.0), unit, 8.2,
                          rgb(140, 178, 216), families=_FAM)
            draw_text(p, QRectF(r.x() + 14.0, r.bottom() - 25.0, r.width() - 26.0, 15.0), sub, 8.0,
                      rgb(120, 152, 190), families=_FAM, elide=True)

        # 第二行：负荷环 + 今日摘要
        row2_y = y + 124.0
        left = QRectF(x, row2_y, 238.0, 188.0)
        self._paint_card(p, left, accent=_ZONE_HIGH, fill_a=165, ch=10.0)
        self._paint_section_label(p, left.x() + 16.0, left.y() + 12.0, "高压负荷占比")
        cx, cy = left.x() + 76.0, left.y() + 104.0
        ring_col = _ZONE_REST if high_pct < 12 else (_ZONE_NORMAL if high_pct < 25 else _ZONE_HIGH)
        self._draw_ring(p, cx, cy, 48.0, high_pct / 100.0, ring_col, thickness=7.0)
        draw_text(p, QRectF(cx - 40.0, cy - 16.0, 80.0, 24.0), f"{high_pct:.1f}%", 17.0,
                  rgb(242, 252, 255), bold=True, families=_FAM_EN, align=Qt.AlignCenter)
        draw_text(p, QRectF(cx - 40.0, cy + 9.0, 80.0, 14.0), "高压区间", 7.8,
                  rgb(136, 170, 208), families=_FAM, align=Qt.AlignCenter)
        # 右侧说明
        info_x = left.x() + 140.0
        rows = [
            ("高压时长", f"{float(d.get('high_seconds') or 0):.0f} s"),
            ("数据覆盖", f"{float(d.get('total_seconds') or 0) / 60.0:.1f} min"),
            ("最高 / 最低", f"{max_bpm} / {min_bpm}" if samples else "—"),
        ]
        for i, (k, v) in enumerate(rows):
            yy = left.y() + 44.0 + i * 38.0
            draw_text(p, QRectF(info_x, yy, 86.0, 15.0), k, 8.4, rgb(126, 158, 196), families=_FAM)
            draw_text(p, QRectF(info_x, yy + 15.0, 88.0, 18.0), v, 11.2, rgb(230, 246, 255),
                      bold=True, families=_FAM, elide=True)

        right = QRectF(x + 248.0, row2_y, w - 248.0, 188.0)
        self._paint_card(p, right, accent=_CYAN, fill_a=165, ch=10.0)
        self._paint_section_label(p, right.x() + 16.0, right.y() + 12.0, "今日状态摘要")
        if gaps:
            gap_val, gap_col = f"{len(gaps)} 次 · 共 {_fmt_duration(gap_total)}", rgb(255, 190, 104)
        elif eff_sec > 0:
            gap_val, gap_col = "无断连", _ZONE_REST
        else:
            gap_val, gap_col = "—", rgb(120, 152, 190)
        summary = [
            ("平均 pNN50", _fmt_num(d.get("avg_pnn50"), 1) + " %" if samples else "—", _CYAN,
             min(1.0, float(d.get("avg_pnn50") or 0) / 100.0)),
            ("平均 SDNN", _fmt_num(d.get("avg_sdnn"), 1) + " ms" if samples else "—", _VIOLET,
             min(1.0, float(d.get("avg_sdnn") or 0) / 120.0)),
            ("HRV 有效累计", _fmt_duration(eff_sec) if eff_sec > 0 else "—", _CYAN,
             min(1.0, eff_sec / max(1.0, cap_h * 3600.0))),
            ("今日断连", gap_val, gap_col, 1.0 if gaps else (0.25 if eff_sec <= 0 else 0.5)),
            ("今日报告", "已生成" if str(d.get("report_path") or "").strip() else "未生成（跨天自动生成）",
             rgb(255, 190, 104), 1.0 if d.get("report_path") else 0.18),
        ]
        for i, (k, v, col, frac) in enumerate(summary):
            yy = right.y() + 33.0 + i * 30.0
            draw_text(p, QRectF(right.x() + 18.0, yy, 120.0, 15.0), k, 8.8, rgb(160, 192, 228), families=_FAM)
            draw_text(p, QRectF(right.x() + 106.0, yy - 2.0, right.width() - 124.0, 18.0), v, 9.6,
                      rgb(232, 246, 255), bold=True, families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter, elide=True)
            bar = QRectF(right.x() + 18.0, yy + 16.0, right.width() - 36.0, 3.0)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(100, 140, 200, 42))
            p.drawRoundedRect(bar, 1.5, 1.5)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * max(0.02, min(1.0, frac)), 3.0), 1.5, 1.5)
            p.restore()

        # 底部：今日心率走势
        chart = QRectF(x, row2_y + 200.0, w, _CONTENT_H - 324.0)
        self._paint_card(p, chart, accent=_CYAN, fill_a=152, ch=10.0, role="panel")
        self._paint_section_label(p, chart.x() + 18.0, chart.y() + 12.0, "今日心率走势")
        rows_today = self._today_samples()
        pts: list[tuple[float, float | None]] = []
        for r in rows_today[-240:]:
            try:
                v = float(r.get("bpm"))
            except (TypeError, ValueError):
                v = None
            pts.append((float(r.get("ts") or 0.0), v))
        vals = [v for _, v in pts if v is not None]
        if vals:
            draw_text(p, QRectF(chart.right() - 260.0, chart.y() + 11.0, 242.0, 16.0),
                      f"均值 {sum(vals) / len(vals):.0f}  峰值 {max(vals):.0f}  最近 {vals[-1]:.0f} BPM",
                      8.8, rgb(150, 196, 232), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        # HRV 每日累计口径说明 + 今日断开记录（什么时候断过、断了多久、原因）
        if gaps:
            parts = []
            for g in gaps[:3]:
                gs = time.strftime("%H:%M", time.localtime(float(g.get("start") or 0.0)))
                ge = "现在" if g.get("open") else time.strftime("%H:%M", time.localtime(float(g.get("end") or 0.0)))
                sec = float(g.get("seconds") or 0.0)
                parts.append(f"{gs}–{ge} {str(g.get('reason') or '断开')}（{_fmt_duration(sec)}）")
            more = f" 等共 {len(gaps)} 次" if len(gaps) > 3 else ""
            gap_line = f"HRV 有效累计 {_fmt_duration(eff_sec)} · 今日断连 " + "、".join(parts) + more
            gap_col = rgb(255, 190, 104)
        elif eff_sec > 0:
            gap_line = f"HRV 有效累计 {_fmt_duration(eff_sec)} · 今日未断连（断连不清零，重连继续累计）"
            gap_col = rgb(120, 172, 214)
        else:
            gap_line = "HRV 有效累计 00:00:00 · 打开实时 HRV 后按有效时长累计，断连只标记不清零"
            gap_col = rgb(120, 152, 190)
        draw_text(p, QRectF(chart.x() + 18.0, chart.y() + 28.0, chart.width() - 36.0, 15.0),
                  gap_line, 8.2, gap_col, families=_FAM, elide=True)
        plot = QRectF(chart.x() + 46.0, chart.y() + 60.0, chart.width() - 64.0, chart.height() - 92.0)
        self._paint_plot_frame(p, plot, "BPM")
        if len(vals) < 2:
            draw_text(p, plot, "今日暂无足够样本 · 持续监测后自动绘制", 10.0, rgb(120, 152, 190),
                      families=_FAM, align=Qt.AlignCenter)
            return
        self._paint_bpm_line(p, plot, pts, vals)

    def _paint_bpm_line(self, p: QPainter, plot: QRectF,
                        pts: list[tuple[float, float | None]], vals: list[float]) -> None:
        vmin, vmax = min(vals), max(vals)
        lo = min(vmin - 6.0, 60.0 if vmin < 90 else vmin - 10.0)
        hi = max(vmax + 6.0, 120.0 if vmax < 115 else vmax + 10.0)
        if hi - lo < 10.0:
            hi = lo + 10.0
        for i in range(5):
            yy = plot.bottom() - plot.height() * i / 4.0
            p.save()
            p.setPen(QPen(rgb(120, 170, 230, 24), 1.0))
            p.drawLine(QPointF(plot.x(), yy), QPointF(plot.right(), yy))
            p.restore()
            draw_text(p, QRectF(plot.x() - 40.0, yy - 8.0, 36.0, 16.0), f"{lo + (hi - lo) * i / 4.0:.0f}",
                      7.6, rgb(110, 142, 182), families=_FAM_EN, align=Qt.AlignRight | Qt.AlignVCenter)
        n = len(pts)
        step_x = plot.width() / max(1, n - 1)
        cur: list[tuple[float, float]] = []
        segments: list[list[tuple[float, float]]] = []
        for i, (_ts, v) in enumerate(pts):
            if v is None:
                if cur:
                    segments.append(cur)
                    cur = []
                continue
            cur.append((plot.x() + i * step_x,
                        plot.bottom() - (v - lo) / (hi - lo) * plot.height()))
        if cur:
            segments.append(cur)
        for seg in segments:
            if len(seg) < 2:
                continue
            line = QPainterPath()
            line.moveTo(seg[0][0], seg[0][1])
            for px, py in seg[1:]:
                line.lineTo(px, py)
            area = QPainterPath(line)
            area.lineTo(seg[-1][0], plot.bottom())
            area.lineTo(seg[0][0], plot.bottom())
            area.closeSubpath()
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(lin_grad(plot, [(0.0, rgb(56, 232, 255, 68)), (1.0, rgb(56, 232, 255, 0))], 90.0))
            p.drawPath(area)
            pen = QPen(_CYAN, 1.9)
            pen.setJoinStyle(Qt.RoundJoin)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(line)
            p.restore()
        if segments:
            lx, ly = segments[-1][-1]
            glow(p, lx, ly, 11.0, _CYAN, 120)
            p.save()
            p.setPen(QPen(rgb(255, 255, 255, 230), 1.1))
            p.setBrush(rgb(238, 254, 255))
            p.drawEllipse(QPointF(lx, ly), 3.0, 3.0)
            p.restore()
        if pts:
            for i in sorted(set([0, n // 2, n - 1])):
                try:
                    lab = time.strftime("%H:%M", time.localtime(pts[i][0]))
                except Exception:
                    lab = ""
                lx = plot.x() + i * step_x
                if i == 0:
                    lab_rect, al = QRectF(lx - 3.0, plot.bottom() + 8.0, 80.0, 15.0), Qt.AlignLeft
                elif i == n - 1:
                    lab_rect, al = QRectF(lx - 77.0, plot.bottom() + 8.0, 80.0, 15.0), Qt.AlignRight
                else:
                    lab_rect, al = QRectF(lx - 40.0, plot.bottom() + 8.0, 80.0, 15.0), Qt.AlignHCenter
                draw_text(p, lab_rect, lab, 7.6,
                          rgb(110, 142, 182), families=_FAM, align=al | Qt.AlignVCenter)

    # ------------------------------------------------------------------
    # 页面 3：周 / 月长期趋势
    # ------------------------------------------------------------------
    def _trend_series(self) -> tuple[list[str], list[float | None], list[float | None], list[float | None]]:
        today = _dt.date.today()
        days = [today - _dt.timedelta(days=i) for i in range(self._trend_days - 1, -1, -1)]
        by_day: dict[str, dict] = {}
        for row in self._trend:
            if isinstance(row, dict) and row.get("day"):
                by_day[str(row["day"])] = row
        labels: list[str] = []
        bpms: list[float | None] = []
        rms: list[float | None] = []
        highs: list[float | None] = []
        for d in days:
            key = d.isoformat()
            labels.append(d.strftime("%m/%d"))
            row = by_day.get(key)
            if row is None:
                bpms.append(None)
                rms.append(None)
                highs.append(None)
                continue
            try:
                bpms.append(float(row["avg_bpm"]) if row.get("avg_bpm") is not None else None)
            except (TypeError, ValueError):
                bpms.append(None)
            try:
                rms.append(float(row["avg_rmssd"]) if row.get("avg_rmssd") is not None else None)
            except (TypeError, ValueError):
                rms.append(None)
            try:
                highs.append(float(row["high_pct"]) if row.get("high_pct") is not None else None)
            except (TypeError, ValueError):
                highs.append(None)
        return labels, bpms, rms, highs

    def _paint_trend_page(self, p: QPainter) -> None:
        x, y, w = _CONTENT_X, _CONTENT_Y, _CONTENT_W
        draw_text(p, QRectF(x + 4.0, y + 9.0, 220.0, 22.0), "长期趋势对比", 13.0, rgb(232, 244, 255),
                  bold=True, families=_FAM)
        draw_text(p, QRectF(x + 4.0, y + 30.0, 330.0, 15.0),
                  "按天聚合 · HRV 按每日有效时长加权（每日上限 6h）", 8.4,
                  rgb(122, 152, 190), families=_FAM, elide=True)
        # 范围切换
        for key, days, label in (("7d", 7, "近 7 天"), ("30d", 30, "近 30 天")):
            r = self._range_rect(key)
            active = self._trend_days == days
            hot = self._hover_key == f"range:{key}"
            self._paint_segment(p, r, label, active, hot)
        labels, bpms, rms, highs = self._trend_series()
        valid_bpm = [v for v in bpms if v is not None]
        valid_rmssd = [v for v in rms if v is not None]
        chart = QRectF(x, y + 52.0, w, 292.0)
        self._paint_card(p, chart, accent=_VIOLET, fill_a=165, ch=10.0, role="panel")
        self._paint_section_label(p, chart.x() + 18.0, chart.y() + 12.0, f"趋势曲线 · 近 {self._trend_days} 天")
        # 图例
        lx = chart.right() - 210.0
        for col, txt in ((_CYAN, "平均心率 BPM"), (_PINK, "平均 RMSSD ms")):
            p.save()
            p.setPen(QPen(col, 2.2))
            p.drawLine(QPointF(lx, chart.y() + 21.0), QPointF(lx + 16.0, chart.y() + 21.0))
            p.restore()
            draw_text(p, QRectF(lx + 20.0, chart.y() + 13.0, 92.0, 16.0), txt, 8.2,
                      rgb(172, 204, 238), families=_FAM)
            lx += 108.0
        plot = QRectF(chart.x() + 48.0, chart.y() + 54.0, chart.width() - 108.0, chart.height() - 106.0)
        self._paint_plot_frame(p, plot, "")
        if len(valid_bpm) < 2 and len(valid_rmssd) < 2:
            draw_text(p, plot, "暂无跨日汇总数据 · 持续佩戴后自动生成趋势", 10.0,
                      rgb(120, 152, 190), families=_FAM, align=Qt.AlignCenter)
            self._paint_trend_summary(p, x, y + 356.0, w, labels, bpms, rms, highs)
            return
        # 左轴 BPM 范围
        if valid_bpm:
            b_lo = min(valid_bpm) - 8.0
            b_hi = max(valid_bpm) + 8.0
        else:
            b_lo, b_hi = 50.0, 120.0
        if b_hi - b_lo < 10.0:
            b_hi = b_lo + 10.0
        # 右轴 RMSSD 范围
        if valid_rmssd:
            r_lo = max(0.0, min(valid_rmssd) - 5.0)
            r_hi = max(valid_rmssd) + 5.0
        else:
            r_lo, r_hi = 0.0, 80.0
        if r_hi - r_lo < 10.0:
            r_hi = r_lo + 10.0
        for i in range(5):
            yy = plot.bottom() - plot.height() * i / 4.0
            p.save()
            p.setPen(QPen(rgb(120, 170, 230, 24), 1.0))
            p.drawLine(QPointF(plot.x(), yy), QPointF(plot.right(), yy))
            p.restore()
            draw_text(p, QRectF(plot.x() - 42.0, yy - 8.0, 38.0, 16.0),
                      f"{b_lo + (b_hi - b_lo) * i / 4.0:.0f}", 7.4, rgb(110, 172, 212),
                      families=_FAM_EN, align=Qt.AlignRight | Qt.AlignVCenter)
            draw_text(p, QRectF(plot.right() + 4.0, yy - 8.0, 38.0, 16.0),
                      f"{r_lo + (r_hi - r_lo) * i / 4.0:.0f}", 7.4, rgb(206, 136, 196),
                      families=_FAM_EN, align=Qt.AlignLeft | Qt.AlignVCenter)
        n = len(labels)
        step_x = plot.width() / max(1, n - 1)
        self._paint_trend_line(p, plot, bpms, b_lo, b_hi, _CYAN, n, step_x, dots=True)
        self._paint_trend_line(p, plot, rms, r_lo, r_hi, _PINK, n, step_x, dots=True)
        # x 轴标签（稀疏）
        if self._trend_days <= 7:
            idxs = list(range(n))
        else:
            idxs = [0, 5, 10, 15, 20, 25, n - 1]
        for i in sorted(set(i for i in idxs if 0 <= i < n)):
            lx = plot.x() + i * step_x
            draw_text(p, QRectF(lx - 22.0, plot.bottom() + 8.0, 44.0, 15.0), labels[i], 7.4,
                      rgb(110, 142, 182), families=_FAM_EN, align=Qt.AlignCenter)
        self._paint_trend_summary(p, x, y + 356.0, w, labels, bpms, rms, highs)

    @staticmethod
    def _paint_trend_line(p: QPainter, plot: QRectF, values: list[float | None], lo: float, hi: float,
                          color: QColor, n: int, step_x: float, *, dots: bool = True) -> None:
        if hi - lo < 1e-6:
            hi = lo + 1.0
        # 缺失的日期直接跨过连接，避免长期趋势被拆成孤立的点
        pts = [(plot.x() + i * step_x, plot.bottom() - (v - lo) / (hi - lo) * plot.height())
               for i, v in enumerate(values) if v is not None]
        if len(pts) >= 2:
            line = QPainterPath()
            line.moveTo(pts[0][0], pts[0][1])
            for px, py in pts[1:]:
                line.lineTo(px, py)
            area = QPainterPath(line)
            area.lineTo(pts[-1][0], plot.bottom())
            area.lineTo(pts[0][0], plot.bottom())
            area.closeSubpath()
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(lin_grad(plot, [
                (0.0, QColor(color.red(), color.green(), color.blue(), 48)),
                (1.0, QColor(color.red(), color.green(), color.blue(), 0)),
            ], 90.0))
            p.drawPath(area)
            pen = QPen(color, 2.0)
            pen.setJoinStyle(Qt.RoundJoin)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(line)
            p.restore()
        if dots and pts:
            p.save()
            p.setPen(QPen(rgb(10, 18, 40, 255), 1.4))
            p.setBrush(color)
            for px, py in pts:
                p.drawEllipse(QPointF(px, py), 3.0, 3.0)
            p.restore()

    def _paint_trend_summary(self, p: QPainter, x: float, y: float, w: float,
                             labels: list[str], bpms, rms, highs) -> None:
        gap = 10.0
        cw = (w - 2.0 * gap) / 3.0
        def _avg(vals):
            vv = [v for v in vals if v is not None]
            return sum(vv) / len(vv) if vv else None
        def _max(vals):
            vv = [v for v in vals if v is not None]
            return max(vv) if vv else None
        wt = self._hrv_weighted or {}
        cap_h = float(wt.get("cap_hours") or 6.0)
        wt_avg = wt.get("avg") or {}
        wt_days = int(wt.get("days_with_data") or 0)
        weighted_rmssd = wt_avg.get("rmssd") if wt.get("has_data") else None
        if weighted_rmssd is not None:
            rmssd_val = _fmt_num(weighted_rmssd, 1)
            rmssd_sub = f"按有效时长加权 · 有效 {wt_days} 天 · 每日≤{cap_h:g}h"
        else:
            rmssd_val = _fmt_num(_avg(rms), 1)
            rmssd_sub = "跨日 HRV 均值（暂无有效时长加权数据）"
        items = [
            ("区间平均心率", _fmt_num(_avg(bpms), 1), "BPM", "最高日均 " + _fmt_num(_max(bpms), 0), _CYAN),
            ("区间平均 RMSSD", rmssd_val, "ms", rmssd_sub, _PINK),
            ("区间平均高压占比", _fmt_num(_avg(highs), 1), "%", f"有效天数 {sum(1 for v in bpms if v is not None)} 天", _VIOLET),
        ]
        for i, (label, val, unit, sub, accent) in enumerate(items):
            r = QRectF(x + i * (cw + gap), y, cw, 128.0)
            self._paint_card(p, r, accent=accent, fill_a=160, ch=9.0)
            draw_text(p, QRectF(r.x() + 16.0, r.y() + 13.0, r.width() - 30.0, 16.0), label, 9.2,
                      rgb(164, 198, 232), bold=True, families=_FAM)
            vw = self._draw_big_value(p, r.x() + 16.0, r.y() + 38.0, val, 30.0,
                                      stops=[(0.0, rgb(238, 252, 255)),
                                             (1.0, QColor(accent.red(), accent.green(), accent.blue(), 255))])
            if unit:
                draw_text(p, QRectF(r.x() + 22.0 + vw, r.y() + 50.0, 46.0, 15.0), unit, 8.4,
                          rgb(140, 178, 216), families=_FAM)
            draw_text(p, QRectF(r.x() + 16.0, r.bottom() - 28.0, r.width() - 30.0, 16.0), sub, 8.4,
                      rgb(124, 156, 194), families=_FAM, elide=True)

    # ------------------------------------------------------------------
    # 页面 4：每日时段状态分布
    # ------------------------------------------------------------------
    def _paint_hour_page(self, p: QPainter) -> None:
        x, y, w = _CONTENT_X, _CONTENT_Y, _CONTENT_W
        draw_text(p, QRectF(x + 4.0, y + 9.0, 240.0, 22.0), "今日时段状态分布", 13.0, rgb(232, 244, 255),
                  bold=True, families=_FAM)
        draw_text(p, QRectF(x + 4.0, y + 30.0, 300.0, 15.0), "静息 / 正常 / 偏高 三段占比 · 找出紧张时段", 8.4,
                  rgb(122, 152, 190), families=_FAM)
        for key, label in (("hour", "按小时"), ("period", "四时段")):
            r = self._hour_mode_rect(key)
            active = (key == "period") == self._hour_period
            hot = self._hover_key == f"hour:{key}"
            self._paint_segment(p, r, label, active, hot)

        data = self._hourly_period if self._hour_period else self._hourly
        if not data:
            data = [{"label": f"{h:02d}", "rest": 0, "normal": 0, "high": 0} for h in range(4 if self._hour_period else 24)]
        chart = QRectF(x, y + 52.0, w, 316.0)
        self._paint_card(p, chart, accent=_CYAN, fill_a=165, ch=10.0, role="panel")
        self._paint_section_label(p, chart.x() + 18.0, chart.y() + 12.0,
                                  "24 小时节律" if not self._hour_period else "一天四时段状态构成")
        # 图例
        lx = chart.right() - 230.0
        for col, txt in ((_ZONE_REST, "静息"), (_ZONE_NORMAL, "正常"), (_ZONE_HIGH, "偏高")):
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(lx, chart.y() + 17.0, 10.0, 8.0), 2.0, 2.0)
            p.restore()
            draw_text(p, QRectF(lx + 14.0, chart.y() + 12.0, 48.0, 16.0), txt, 8.4,
                      rgb(172, 204, 238), families=_FAM)
            lx += 64.0
        plot = QRectF(chart.x() + 40.0, chart.y() + 54.0, chart.width() - 58.0, chart.height() - 108.0)
        self._paint_plot_frame(p, plot, "采样点数")
        totals = [int(r.get("rest") or 0) + int(r.get("normal") or 0) + int(r.get("high") or 0) for r in data]
        max_total = max(totals) if totals else 0
        if max_total <= 0:
            draw_text(p, plot, "今日暂无时段样本 · 持续监测后自动聚合", 10.0,
                      rgb(120, 152, 190), families=_FAM, align=Qt.AlignCenter)
            self._paint_hour_insights(p, x, y + 380.0, w, data)
            return
        for i in range(5):
            yy = plot.bottom() - plot.height() * i / 4.0
            p.save()
            p.setPen(QPen(rgb(120, 170, 230, 24), 1.0))
            p.drawLine(QPointF(plot.x(), yy), QPointF(plot.right(), yy))
            p.restore()
            draw_text(p, QRectF(plot.x() - 38.0, yy - 8.0, 34.0, 16.0), f"{max_total * i / 4.0:.0f}", 7.4,
                      rgb(110, 142, 182), families=_FAM_EN, align=Qt.AlignRight | Qt.AlignVCenter)
        n = len(data)
        slot = plot.width() / n
        bar_w = slot * 0.62 if n > 8 else min(58.0, slot * 0.58)
        for i, item in enumerate(data):
            rest = int(item.get("rest") or 0)
            normal = int(item.get("normal") or 0)
            high = int(item.get("high") or 0)
            total = rest + normal + high
            bx = plot.x() + i * slot + (slot - bar_w) / 2.0
            by = plot.bottom()
            for count, col in ((rest, _ZONE_REST), (normal, _ZONE_NORMAL), (high, _ZONE_HIGH)):
                if count <= 0:
                    continue
                hh = max(2.0, plot.height() * count / max_total)
                seg = QRectF(bx, by - hh, bar_w, hh)
                p.save()
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(col.red(), col.green(), col.blue(), 196))
                p.drawRoundedRect(seg, 2.0, 2.0)
                p.setBrush(rgb(255, 255, 255, 26))
                p.drawRoundedRect(QRectF(seg.x(), seg.y(), bar_w * 0.42, hh), 2.0, 2.0)
                p.restore()
                if col is _ZONE_HIGH:
                    glow(p, seg.center().x(), seg.y() + 3.0, 9.0, _ZONE_HIGH, 90)
                by -= hh
            if n > 8:
                if i % 3 == 0 or i == n - 1:
                    draw_text(p, QRectF(bx - 12.0, plot.bottom() + 8.0, bar_w + 24.0, 15.0),
                              str(item.get("label") or ""), 7.2, rgb(110, 142, 182), families=_FAM_EN,
                              align=Qt.AlignCenter)
            else:
                draw_text(p, QRectF(bx - 10.0, plot.bottom() + 8.0, bar_w + 20.0, 15.0),
                          str(item.get("label") or ""), 8.2, rgb(140, 172, 210), families=_FAM,
                          align=Qt.AlignCenter)
        self._paint_hour_insights(p, x, y + 380.0, w, data)

    def _paint_hour_insights(self, p: QPainter, x: float, y: float, w: float, data: list[dict]) -> None:
        n = len(data)
        def _parts(idx):
            item = data[idx]
            rest = int(item.get("rest") or 0)
            normal = int(item.get("normal") or 0)
            high = int(item.get("high") or 0)
            total = rest + normal + high
            return rest, normal, high, total
        peak_high_i, peak_high_ratio = -1, 0.0
        calm_i, calm_ratio = -1, -1.0
        peak_all_i, peak_all = -1, 0
        for i in range(n):
            rest, normal, high, total = _parts(i)
            if total > 0:
                hr = high / total
                rr = rest / total
                if hr > peak_high_ratio:
                    peak_high_ratio, peak_high_i = hr, i
                if rr > calm_ratio:
                    calm_ratio, calm_i = rr, i
            if total > peak_all:
                peak_all, peak_all_i = total, i
        def _lab(i):
            return str(data[i].get("label") or "—") if 0 <= i < n else "—"
        if n == 24:
            hi_val = f"{_lab(peak_high_i)}:00" if peak_high_i >= 0 else "—"
            calm_val = f"{_lab(calm_i)}:00" if calm_i >= 0 else "—"
            peak_val = f"{_lab(peak_all_i)}:00" if peak_all_i >= 0 else "—"
        else:
            hi_val = _lab(peak_high_i)
            calm_val = _lab(calm_i)
            peak_val = _lab(peak_all_i)
        items = [
            ("高压高发时段", hi_val, f"偏高占该时段 {peak_high_ratio * 100.0:.0f}%" if peak_high_i >= 0 else "暂无偏高样本", _ZONE_HIGH),
            ("最平稳时段", calm_val, f"静息占该时段 {max(0.0, calm_ratio) * 100.0:.0f}%" if calm_i >= 0 else "暂无样本", _ZONE_REST),
            ("采样峰值时段", peak_val, f"该时段 {peak_all} 个样本" if peak_all_i >= 0 else "暂无样本", _CYAN),
        ]
        gap = 10.0
        cw = (w - 2.0 * gap) / 3.0
        for i, (label, val, sub, accent) in enumerate(items):
            r = QRectF(x + i * (cw + gap), y, cw, 128.0)
            self._paint_card(p, r, accent=accent, fill_a=160, ch=9.0)
            draw_text(p, QRectF(r.x() + 16.0, r.y() + 13.0, r.width() - 30.0, 16.0), label, 9.2,
                      rgb(164, 198, 232), bold=True, families=_FAM)
            draw_text(p, QRectF(r.x() + 16.0, r.y() + 38.0, r.width() - 30.0, 34.0), val, 23.0,
                      rgb(240, 252, 255), bold=True, families=_FAM, elide=True)
            draw_text(p, QRectF(r.x() + 16.0, r.bottom() - 32.0, r.width() - 30.0, 18.0), sub, 8.4,
                      rgb(132, 164, 202), families=_FAM, elide=True)

    # ------------------------------------------------------------------
    # 通用小控件：分段切换按钮
    # ------------------------------------------------------------------
    def _paint_segment(self, p: QPainter, r: QRectF, text: str, active: bool, hot: bool) -> None:
        tk = current_tokens()
        draw_aux_panel(p, r, role="muted", selected=active,
                       hover=(hot and not active), accent=_CYAN, tokens=tk)
        draw_text(p, r, text, 9.2, rgb(240, 252, 255) if active else rgb(164, 190, 224),
                  bold=active, families=_FAM, align=Qt.AlignCenter)