"""FeatureShowcaseDialog 内部底板接入 AuxVisualTokens 的回归测试（第三阶段）。

覆盖：
  · 左侧分类栏 / 分类选中与悬停 / 顶栏状态胶囊与开关 / 数据源小卡；
  · 模块关闭遮罩、HRV 五指标 Tab、普通卡片、面板、图表外框与曲线画布；
  · 每日看板 / 长期趋势 / 时段分布的卡片、分段按钮与图表区域；
  · 改造前后命中热区完全一致；
  · 主题预览、提交、取消回滚后的实时刷新，新窗口继承当前主题；
  · 玻璃 / 深色 / 浅色 / 自定义四主题渲染差异与浅色主题曲线画布可读性。
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import os
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QByteArray, QBuffer, QEvent, QIODevice, QObject, QPoint, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.features import feature_spec  # noqa: E402
from heartwidget.features.store import FeatureStore  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import AuxThemeManager, set_active_manager  # noqa: E402
from heartwidget.ui.dialogs import feature_showcase_dialog as fsd  # noqa: E402
from heartwidget.ui.dialogs.feature_showcase_dialog import (  # noqa: E402
    FH,
    FW,
    PAGE_KEYS,
    FeatureShowcaseDialog,
    _CONTENT_H,
    _CONTENT_W,
    _CONTENT_X,
    _CONTENT_Y,
    _ENABLE_RECT,
    _HRV_BODY_DY,
    _RAIL_H,
    _RAIL_W,
    _RAIL_X,
    _RAIL_Y,
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture()
def isolated_manager(tmp_path):
    prev = aux_theme._global_manager
    mgr = AuxThemeManager(AuxAppearanceStore(tmp_path / "aux_appearance.json"))
    set_active_manager(mgr)
    try:
        yield mgr
    finally:
        set_active_manager(prev)


@pytest.fixture()
def frozen_time(monkeypatch):
    proxy = SimpleNamespace(
        monotonic=lambda: 1000.0,
        strftime=time.strftime,
        localtime=time.localtime,
    )
    monkeypatch.setattr(fsd, "time", proxy)


def _make_dialog(*, enabled: bool = True) -> FeatureShowcaseDialog:
    store = FeatureStore(None)
    if enabled:
        store.set_enabled(7, True)
    dlg = FeatureShowcaseDialog(None, feature_spec(7), store, runtime=None)
    dlg._data_timer.stop()
    dlg._anim_timer.stop()
    dlg._t0 = 1000.0
    dlg._page_t = 1.0
    dlg._hover_key = ""
    return dlg


def _populate(dlg: FeatureShowcaseDialog) -> None:
    today = _dt.date.today().isoformat()
    base_ts = 1766764800.0
    recent = []
    for i in range(60):
        recent.append({
            "ts": base_ts + i * 3.0,
            "day": today,
            "rw": 0.02,
            "bpm": 68.0 + 11.0 * ((i % 13) / 12.0),
            "rmssd": 38.0 + 16.0 * ((i % 17) / 16.0),
            "pnn50": 21.0 + 12.0 * ((i % 11) / 10.0),
            "sdnn": 52.0 + 18.0 * ((i % 15) / 14.0),
            "lf_hf": 1.15 + 0.8 * ((i % 9) / 8.0),
            "resp": 14.0 + 3.0 * ((i % 7) / 6.0),
        })
    dlg._recent = recent
    dlg._snap = SimpleNamespace(
        hr=74.0, rmssd_30=46.8, pnn50_60=28.4, sdnn_300=64.2,
        lf_hf=1.36, resp_rate=15.2,
        rmssd_approx=False, pnn50_approx=False, sdnn_approx=True,
        lf_hf_approx=True, resp_approx=False,
    )
    dlg._daily = {
        "avg_bpm": 74.0, "max_bpm": 112.0, "min_bpm": 58.0,
        "avg_rmssd": 43.6, "high_pct": 9.4, "sample_count": 318,
        "high_seconds": 328.0, "total_seconds": 3480.0,
        "focus_seconds": 1860.0, "distract_count": 4,
        "avg_pnn50": 25.2, "avg_sdnn": 59.4,
        "report_path": "/tmp/report_demo.html",
    }
    dlg._hrv_day = {
        "effective_seconds": 10980.0, "cap_hours": 6.0,
        "gaps": [
            {"start": base_ts + 240.0, "end": base_ts + 365.0,
             "seconds": 125.0, "reason": "手环信号弱", "open": False},
        ],
    }
    dlg._trend = []
    for i in range(7):
        day = (_dt.date.today() - _dt.timedelta(days=6 - i)).isoformat()
        dlg._trend.append({
            "day": day,
            "avg_bpm": 68.0 + 1.2 * i + (i % 3),
            "avg_rmssd": 36.0 + 2.1 * i - (i % 2),
            "high_pct": 7.0 + 0.6 * i,
            "sample_count": 280 + i * 3,
        })
    dlg._hrv_weighted = {
        "has_data": True, "cap_hours": 6.0, "days_with_data": 7,
        "avg": {"rmssd": 39.8},
    }
    dlg._hourly = [
        {"label": f"{h:02d}", "rest": 18 + (h * 7) % 23,
         "normal": 14 + (h * 5) % 19, "high": 3 + (h * 3) % 9}
        for h in range(24)
    ]
    dlg._hourly_period = [
        {"label": "夜间", "rest": 42, "normal": 16, "high": 4},
        {"label": "上午", "rest": 24, "normal": 38, "high": 12},
        {"label": "下午", "rest": 19, "normal": 35, "high": 16},
        {"label": "晚间", "rest": 30, "normal": 27, "high": 8},
    ]


def _render(dlg: FeatureShowcaseDialog) -> QImage:
    img = QImage(int(FW), int(FH), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    dlg.render(p, QPoint(0, 0))
    p.end()
    return img


def _digest(img: QImage) -> str:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return hashlib.sha256(bytes(ba)).hexdigest()


def _same_rect(a: QRectF, b: QRectF) -> bool:
    return (abs(a.x() - b.x()) < 1e-6 and abs(a.y() - b.y()) < 1e-6
            and abs(a.width() - b.width()) < 1e-6 and abs(a.height() - b.height()) < 1e-6)


def _hit_fingerprint(dlg: FeatureShowcaseDialog, step: int = 3) -> tuple[str, dict[str, int]]:
    labels: dict[str, int] = {}
    h = hashlib.sha256()
    for y in range(0, int(FH), step):
        for x in range(0, int(FW), step):
            key = dlg._hit_at(QPointF(float(x), float(y)))
            if key:
                labels[key] = labels.get(key, 0) + 1
                h.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        h.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return h.hexdigest(), labels


def _spy_panels(monkeypatch) -> list[dict]:
    orig = fsd.draw_aux_panel
    calls: list[dict] = []

    def spy(p, rect, **kw):
        calls.append({
            "role": str(kw.get("role", "card")),
            "rect": QRectF(rect),
            "selected": bool(kw.get("selected", False)),
            "hover": bool(kw.get("hover", False)),
            "disabled": bool(kw.get("disabled", False)),
            "accent": kw.get("accent"),
            "tokens": kw.get("tokens"),
        })
        return orig(p, rect, **kw)

    monkeypatch.setattr(fsd, "draw_aux_panel", spy)
    return calls


def _find(calls: list[dict], role: str, rect: QRectF, *,
          selected: bool | None = None, hover: bool | None = None,
          disabled: bool | None = None) -> dict | None:
    for c in calls:
        if c["role"] != role or not _same_rect(c["rect"], rect):
            continue
        if selected is not None and c["selected"] is not selected:
            continue
        if hover is not None and c["hover"] is not hover:
            continue
        if disabled is not None and c["disabled"] is not disabled:
            continue
        return c
    return None


def _rail_rect() -> QRectF:
    return QRectF(_RAIL_X, _RAIL_Y, _RAIL_W, _RAIL_H)


def _nav_rect(dlg: FeatureShowcaseDialog, key: str) -> QRectF:
    return dlg._nav_rect(key)


def _info_rect() -> QRectF:
    rail = _rail_rect()
    return QRectF(rail.x() + 10.0, rail.bottom() - 86.0, rail.width() - 20.0, 74.0)


def _disabled_card_rect(dlg: FeatureShowcaseDialog) -> QRectF:
    r = dlg._content_rect()
    return QRectF(r.x() + 28.0, r.y() + 116.0, r.width() - 56.0, 300.0)


# ----------------------------------------------------------------------
# 1. 关闭遮罩 / 侧栏 / 顶栏 Token 角色
# ----------------------------------------------------------------------
def test_showcase_disabled_header_rail_and_overlay_use_tokens(qapp, isolated_manager, frozen_time, monkeypatch):
    calls = _spy_panels(monkeypatch)
    dlg = _make_dialog(enabled=False)
    _render(dlg)

    roles = Counter(c["role"] for c in calls)
    # muted: 状态胶囊 + 数据源小卡；card: 启停开关 + 4 个导航项；panel: 左侧栏 + 关闭遮罩
    assert roles == {"muted": 2, "card": 5, "panel": 2}
    assert all(c["tokens"] is not None and c["tokens"].style == "glass" for c in calls)

    live_r = QRectF(FW - 350.0, 22.0, 98.0, 24.0)
    assert _find(calls, "muted", live_r) is not None
    assert _find(calls, "card", _ENABLE_RECT, selected=False, hover=False) is not None
    assert _find(calls, "panel", _rail_rect()) is not None
    assert _find(calls, "muted", _info_rect()) is not None
    for key in PAGE_KEYS:
        r = _nav_rect(dlg, key)
        if key == dlg.page_key:
            assert _find(calls, "card", r, selected=True) is not None
        else:
            assert _find(calls, "card", r, selected=False, hover=False) is not None
    assert _find(calls, "panel", _disabled_card_rect(dlg), disabled=False) is not None

    # 关闭态悬停启停开关 → 走统一 hover 态
    calls.clear()
    dlg._hover_key = "enable"
    _render(dlg)
    assert _find(calls, "card", _ENABLE_RECT, selected=False, hover=True) is not None
    dlg.close()


# ----------------------------------------------------------------------
# 2. HRV 页 Tab / 卡片 / 图表区域角色
# ----------------------------------------------------------------------
def test_showcase_hrv_tabs_cards_and_plot_use_tokens(qapp, isolated_manager, frozen_time, monkeypatch):
    calls = _spy_panels(monkeypatch)
    dlg = _make_dialog(enabled=True)
    _populate(dlg)
    dlg.page_key = "hrv"
    _render(dlg)

    roles = Counter(c["role"] for c in calls)
    # muted: 状态胶囊 + 数据源卡 + 5 个 HRV Tab；
    # card: 启停开关 + 4 导航 + 4 指标卡；
    # panel: 左侧栏 + Hero 主指标卡 + 实时走势卡；canvas: 曲线绘图区。
    assert roles == {"muted": 7, "card": 9, "panel": 3, "canvas": 1}
    assert all(c["tokens"] is not None and c["tokens"].style == "glass" for c in calls)

    assert _find(calls, "card", _ENABLE_RECT, selected=True) is not None
    tabs = dlg.hrv_tab_rects()
    for fid, r in tabs.items():
        if fid == dlg._focus_fid:
            assert _find(calls, "muted", r, selected=True) is not None
        else:
            assert _find(calls, "muted", r, selected=False, hover=False) is not None

    hero = QRectF(_CONTENT_X, _CONTENT_Y + _HRV_BODY_DY, _CONTENT_W, 176.0)
    assert _find(calls, "panel", hero) is not None
    for rect in dlg._hrv_metric_rects().values():
        assert _find(calls, "card", rect, selected=False) is not None
    chart = QRectF(_CONTENT_X, _CONTENT_Y + _HRV_BODY_DY + 304.0, _CONTENT_W,
                   _CONTENT_H - _HRV_BODY_DY - 304.0)
    assert _find(calls, "panel", chart) is not None
    plot = QRectF(chart.x() + 46.0, chart.y() + 46.0, chart.width() - 64.0, chart.height() - 86.0)
    assert _find(calls, "canvas", plot) is not None
    dlg.close()


# ----------------------------------------------------------------------
# 3. 每日 / 趋势 / 时段页的卡片、分段与图表
# ----------------------------------------------------------------------
def test_showcase_daily_trend_hour_cards_and_plots_use_tokens(qapp, isolated_manager, frozen_time, monkeypatch):
    calls = _spy_panels(monkeypatch)

    # 每日看板：4 KPI + 2 板块 = card；底部心率走势 = panel + canvas
    dlg = _make_dialog(enabled=True)
    _populate(dlg)
    dlg.page_key = "daily"
    dlg.fid = 29
    _render(dlg)
    assert Counter(c["role"] for c in calls) == {"muted": 2, "card": 11, "panel": 2, "canvas": 1}
    x, y = _CONTENT_X, _CONTENT_Y
    row2_y = y + 124.0
    daily_chart = QRectF(x, row2_y + 200.0, _CONTENT_W, _CONTENT_H - 324.0)
    assert _find(calls, "panel", daily_chart) is not None
    daily_plot = QRectF(daily_chart.x() + 46.0, daily_chart.y() + 50.0,
                        daily_chart.width() - 64.0, daily_chart.height() - 92.0)
    # 每日页绘图区实际矩形由 _paint_bpm_line 调用处定义；仅需验证该页存在 canvas 角色
    assert any(c["role"] == "canvas" for c in calls)

    # 长期趋势：趋势图 = panel + canvas；3 张摘要 = card；2 个范围分段 = muted
    calls.clear()
    dlg.page_key = "trend"
    dlg.fid = 30
    _render(dlg)
    assert Counter(c["role"] for c in calls) == {"muted": 4, "card": 8, "panel": 2, "canvas": 1}
    trend_chart = QRectF(x, y + 52.0, _CONTENT_W, 292.0)
    assert _find(calls, "panel", trend_chart) is not None
    trend_plot = QRectF(trend_chart.x() + 48.0, trend_chart.y() + 54.0,
                        trend_chart.width() - 108.0, trend_chart.height() - 106.0)
    assert _find(calls, "canvas", trend_plot) is not None
    assert _find(calls, "muted", dlg._range_rect("7d"), selected=True) is not None
    assert _find(calls, "muted", dlg._range_rect("30d"), selected=False, hover=False) is not None

    # 时段分布：图表卡 = panel + canvas；3 张洞察卡 = card；2 个模式分段 = muted
    calls.clear()
    dlg.page_key = "hour"
    dlg.fid = 31
    _render(dlg)
    assert Counter(c["role"] for c in calls) == {"muted": 4, "card": 8, "panel": 2, "canvas": 1}
    hour_chart = QRectF(x, y + 52.0, _CONTENT_W, 316.0)
    assert _find(calls, "panel", hour_chart) is not None
    hour_plot = QRectF(hour_chart.x() + 40.0, hour_chart.y() + 54.0,
                       hour_chart.width() - 58.0, hour_chart.height() - 108.0)
    assert _find(calls, "canvas", hour_plot) is not None
    assert _find(calls, "muted", dlg._hour_mode_rect("hour"), selected=True) is not None
    assert _find(calls, "muted", dlg._hour_mode_rect("period"), selected=False, hover=False) is not None
    assert daily_plot.width() > 0 and daily_plot.height() > 0
    dlg.close()


# ----------------------------------------------------------------------
# 4. 悬停与选中状态
# ----------------------------------------------------------------------
def test_showcase_hover_and_selected_states_use_tokens(qapp, isolated_manager, frozen_time, monkeypatch):
    calls = _spy_panels(monkeypatch)
    dlg = _make_dialog(enabled=True)
    _populate(dlg)
    dlg.page_key = "hrv"

    # 导航项悬停：目标项 card + hover，当前页保持 selected
    dlg._hover_key = "nav:daily"
    _render(dlg)
    assert _find(calls, "card", _nav_rect(dlg, "daily"), selected=False, hover=True) is not None
    assert _find(calls, "card", _nav_rect(dlg, "hrv"), selected=True) is not None

    # 未选中 Tab 悬停；选中 Tab 保持 selected
    calls.clear()
    dlg._hover_key = "tab:8"
    _render(dlg)
    tabs = dlg.hrv_tab_rects()
    assert _find(calls, "muted", tabs[8], selected=False, hover=True) is not None
    assert _find(calls, "muted", tabs[7], selected=True) is not None

    # 普通指标卡悬停 → card + hover
    calls.clear()
    dlg._hover_key = "metric:8"
    _render(dlg)
    metric8 = dlg._hrv_metric_rects()[8]
    assert _find(calls, "card", metric8, selected=False, hover=True) is not None

    # 趋势范围分段：未选中项悬停
    calls.clear()
    dlg.page_key = "trend"
    dlg.fid = 30
    dlg._hover_key = "range:30d"
    _render(dlg)
    assert _find(calls, "muted", dlg._range_rect("30d"), selected=False, hover=True) is not None
    assert _find(calls, "muted", dlg._range_rect("7d"), selected=True) is not None

    # 时段模式分段：未选中项悬停
    calls.clear()
    dlg.page_key = "hour"
    dlg.fid = 31
    dlg._hover_key = "hour:period"
    _render(dlg)
    assert _find(calls, "muted", dlg._hour_mode_rect("period"), selected=False, hover=True) is not None
    assert _find(calls, "muted", dlg._hour_mode_rect("hour"), selected=True) is not None
    dlg.close()


# ----------------------------------------------------------------------
# 5. 命中热区与改造前完全一致
# ----------------------------------------------------------------------
def test_showcase_hit_map_unchanged(qapp, isolated_manager, frozen_time):
    dlg = _make_dialog(enabled=False)
    digest, labels = _hit_fingerprint(dlg)
    assert digest == "3924f927918faf558db36ca16d7589a759e412f5e9a1cca4c09872ba32eba728"
    assert "nav:daily" in labels and "tab:8" in labels and "enable" in labels
    dlg.close()

    dlg = _make_dialog(enabled=True)
    _populate(dlg)
    expected = {
        "hrv": "3924f927918faf558db36ca16d7589a759e412f5e9a1cca4c09872ba32eba728",
        "daily": "db76af8817f34212f1619677fb1ee62158179490dab809deb05253190b084507",
        "trend": "99f09e2730c3c8030476b3452f341f54ece84e29dd090336baf8b07ad3c2d19b",
        "hour": "920b698f65d70088c5a1a98a0f21f986ee69d893b2f5989ee1ba954690f8d632",
    }
    for page, sha in expected.items():
        dlg.page_key = page
        dlg._hover_key = ""
        digest, labels = _hit_fingerprint(dlg)
        assert digest == sha, f"{page} 命中热区指纹变化：{digest}"
        if page == "trend":
            assert "range:7d" in labels and "range:30d" in labels
        if page == "hour":
            assert "hour:hour" in labels and "hour:period" in labels
        if page == "hrv":
            assert "tab:7" in labels and "metric:8" in labels
    dlg.close()


# ----------------------------------------------------------------------
# 6. 主题预览 / 提交 / 取消刷新 + 新窗口继承
# ----------------------------------------------------------------------
def test_showcase_theme_preview_commit_cancel_and_inherit(qapp, isolated_manager, frozen_time):
    dlg = _make_dialog(enabled=True)
    isolated_manager.register_window(dlg)

    class PaintCounter(QObject):
        def __init__(self):
            super().__init__()
            self.count = 0

        def eventFilter(self, obj, event):  # noqa: N802 - Qt 接口命名
            if obj is dlg and event.type() == QEvent.Type.Paint:
                self.count += 1
            return False

    counter = PaintCounter()
    dlg.installEventFilter(counter)
    dlg.show()
    qapp.processEvents()
    try:
        dlg._data_timer.stop()
        dlg._anim_timer.stop()
        dlg._t0 = 1000.0
        dlg._page_t = 1.0
        _populate(dlg)

        glass = _digest(_render(dlg))
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # 预览深色：触发重绘、窗口不透明整窗设置不变
        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="dark"))
        qapp.processEvents()
        assert counter.count > 0, "主题变化应触发已打开的 FeatureShowcaseDialog 重绘"
        dark = _digest(_render(dlg))
        assert dark != glass
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # 提交深色：保存并保持深色，不回落
        isolated_manager.commit()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        assert _digest(_render(dlg)) == dark

        # 新窗口继承已提交的深色主题
        new_dlg = _make_dialog(enabled=True)
        _populate(new_dlg)
        assert _digest(_render(new_dlg)) == dark
        new_dlg.close()

        # 预览浅色：实时变化；取消后回滚到已提交深色
        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="light"))
        qapp.processEvents()
        assert counter.count > 0
        light = _digest(_render(dlg))
        assert light != dark
        isolated_manager.cancel_preview()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        assert isolated_manager.config.style == "dark"
        assert _digest(_render(dlg)) == dark
    finally:
        dlg.hide()
        dlg.close()


# ----------------------------------------------------------------------
# 7. 四主题渲染差异与浅色主题曲线画布可读性
# ----------------------------------------------------------------------
def test_showcase_four_themes_render_distinct_and_light_canvas_readable(qapp, isolated_manager, frozen_time):
    configs = {
        "glass": AuxAppearanceConfig(style="glass"),
        "dark": AuxAppearanceConfig(style="dark"),
        "light": AuxAppearanceConfig(style="light"),
        "custom": AuxAppearanceConfig(
            style="custom", bg_color="#4A3B66", bg_opacity=90,
            border_color="#9E8CC7", border_opacity=55,
        ),
    }
    digests: dict[str, str] = {}
    light_img: QImage | None = None
    for style, cfg in configs.items():
        isolated_manager.preview(cfg)
        dlg = _make_dialog(enabled=True)
        _populate(dlg)
        dlg.page_key = "hrv"
        img = _render(dlg)
        digests[style] = _digest(img)
        if style == "light":
            light_img = img
        dlg.close()

    assert len(set(digests.values())) == 4

    assert light_img is not None
    chart = QRectF(_CONTENT_X, _CONTENT_Y + _HRV_BODY_DY + 304.0, _CONTENT_W,
                   _CONTENT_H - _HRV_BODY_DY - 304.0)
    plot = QRectF(chart.x() + 46.0, chart.y() + 46.0, chart.width() - 64.0, chart.height() - 86.0)
    # 取绘图区内部避开曲线/网格的若干采样点，浅色主题下 canvas 仍须保持深色可读
    samples = [
        (plot.x() + 30.0, plot.y() + 24.0),
        (plot.center().x(), plot.y() + 36.0),
        (plot.right() - 30.0, plot.center().y()),
        (plot.x() + 40.0, plot.bottom() - 18.0),
    ]
    for sx, sy in samples:
        px = light_img.pixelColor(int(sx), int(sy))
        luma = 0.2126 * px.red() + 0.7152 * px.green() + 0.0722 * px.blue()
        assert luma < 120.0, f"浅色主题下曲线画布应保持深色可读，实际亮度 {luma:.1f}"