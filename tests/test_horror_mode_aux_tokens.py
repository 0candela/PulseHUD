"""HorrorModeDialog 纯容器底板接入 AuxVisualTokens 的专项回归测试（第四阶段 E）。

覆盖：
  · 窗口尺寸、布局常量、500ms 定时器与命中热区指纹与改造前一致；
  · Hero 使用 panel、4 张指标卡使用 card、最近惊吓记录分区使用 panel，
    全部通过现有 draw_aux_panel() + current_tokens()，不引入第二套 Token；
  · 红色危险语义色 rgb(255,96,118)、等级色（红/橙/黄/青）与状态标签完整保留；
  · 时间线事件点、事件标签、详情、时间戳、分隔线与状态/页脚文案绘制记录保持不变；
  · 四种主题渲染、浅色可读、自定义色响应、默认玻璃像素层级与语义色取样；
  · preview 实时刷新、commit 保留、cancel 回滚、新窗口继承，windowOpacity 始终 1.0；
  · 关键业务状态文案、按钮 hover/primary 状态与画面差异保持不变。
"""

from __future__ import annotations

import hashlib
import inspect
import os
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import (  # noqa: E402
    QBuffer, QByteArray, QEvent, QIODevice, QObject, QPoint, QPointF, QRectF, Qt,
)
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.features.horror_mode import HorrorEvent, HorrorSnapshot, tolerance_for_count  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import AuxThemeManager, set_active_manager  # noqa: E402
from heartwidget.ui.dialogs import horror_mode_dialog as hmd  # noqa: E402
from heartwidget.ui.dialogs.horror_mode_dialog import HorrorModeDialog  # noqa: E402

FIXED_NOW = 1000.0
TS0 = 1767225600.0
STATES = (
    "idle", "active0", "active1", "active_warn", "active_danger", "ended",
    "status", "hover_start", "hover_reset", "hover_settings",
)

# 改造前基线（step=4）记录的命中热区指纹
_HIT_SHA = "f8a0d732c19ad644ce597f8d0b5ab6687476d37b41a24c33f290a67870edd117"
_HIT_LABELS = {
    "drag": 1558, "settings": 56, "book": 56, "top_close": 56,
    "start": 351, "reset": 225, "close": 198,
}

# 改造前布局常量（QRectF: x, y, w, h）
_LAYOUT_RECTS = {
    "top_close": (570.0, 16.0, 28.0, 28.0),
    "settings": (498.0, 16.0, 28.0, 28.0),
    "book": (534.0, 16.0, 28.0, 28.0),
    "close": (508.0, 594.0, 86.0, 34.0),
    "start": (26.0, 594.0, 156.0, 34.0),
    "reset": (192.0, 594.0, 96.0, 34.0),
    "hero": (26.0, 56.0, 568.0, 152.0),
    "timeline": (26.0, 320.0, 568.0, 212.0),
}
_METRIC_RECTS = (
    (26.0, 218.0, 136.0, 88.0), (170.0, 218.0, 136.0, 88.0),
    (314.0, 218.0, 136.0, 88.0), (458.0, 218.0, 136.0, 88.0),
)
_LEVEL_EXPECT = {
    0: (166, 186, 214, 255),
    1: (255, 86, 108, 255),
    2: (255, 156, 112, 255),
    3: (255, 214, 120, 255),
    4: (128, 236, 255, 255),
    5: (125, 249, 255, 255),
}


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


# ----------------------------------------------------------------------
# 快照 / 对话框状态构造
# ----------------------------------------------------------------------
def _events(count: int) -> tuple[HorrorEvent, ...]:
    out = []
    for i in range(1, count + 1):
        delta = 18 + (i % 4) * 3
        peak = 96 + (i % 3) * 4
        out.append(HorrorEvent(
            index=i, ts=TS0 + (i - 1) * 45.0, mono=1000.0 + (i - 1) * 45.0,
            from_bpm=peak - delta, peak_bpm=peak, delta_bpm=delta,
            rise_s=round(2.0 + (i % 3) * 0.4, 1),
        ))
    return tuple(out)


def _snapshot(state: str) -> HorrorSnapshot:
    active = state in ("active0", "active1", "active_warn", "active_danger",
                       "status", "hover_start", "hover_reset", "hover_settings")
    count = {
        "idle": 0, "active0": 0, "active1": 1, "active_warn": 3,
        "active_danger": 10, "ended": 1, "status": 1,
        "hover_start": 3, "hover_reset": 3, "hover_settings": 3,
    }[state]
    elapsed = {
        "idle": 0.0, "active0": 42.3, "active1": 86.4, "active_warn": 312.5,
        "active_danger": 1240.0, "ended": 86.4, "status": 86.4,
        "hover_start": 312.5, "hover_reset": 312.5, "hover_settings": 312.5,
    }[state]
    if not active and count == 0:
        label, hint, level = "未评估", "开始恐怖片模式后自动评估", 0
    else:
        label, hint, level = tolerance_for_count(count)
    events = _events(count)
    summary = "未开始" if (not active and count == 0) else (
        f"{count} 次惊吓 · 承受力{label}" + ("" if active else "（已结束）")
    )
    return HorrorSnapshot(
        active=active, count=count, tolerance_label=label, tolerance_hint=hint,
        tolerance_level=level, elapsed_s=elapsed,
        current_bpm=0 if state == "idle" else (84 + (count % 5) * 3),
        peak_bpm=0 if state == "idle" else (96 + (count % 5) * 4),
        baseline_bpm=0 if state == "idle" else 72,
        events=events, delta_bpm=15, rise_s=6.0, cooldown_s=20.0,
        summary_text=summary,
    )


def _configure(dlg: HorrorModeDialog, state: str) -> None:
    dlg._timer.stop()
    dlg._status = ""
    dlg._status_until = 0.0
    dlg._hover = ""
    dlg._snap = _snapshot(state)
    if state == "status":
        dlg._status = "本场已结束：1 次惊吓 · 承受力较强"
        dlg._status_until = FIXED_NOW + 4.0
    elif state.startswith("hover_"):
        dlg._hover = state.split("_", 1)[1]
    dlg.update()


def _make_dialog(state: str = "idle") -> HorrorModeDialog:
    dlg = HorrorModeDialog(None, runtime=None, store=None)
    _configure(dlg, state)
    return dlg


# ----------------------------------------------------------------------
# 渲染 / 摘要 / 像素
# ----------------------------------------------------------------------
def _digest_img(img: QImage) -> str:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return hashlib.sha256(bytes(ba)).hexdigest()


def _render_img(dlg: HorrorModeDialog) -> QImage:
    img = QImage(int(hmd.MW), int(hmd.MH), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    dlg.render(p, QPoint(0, 0))
    p.end()
    return img


def _render_fixed(dlg: HorrorModeDialog) -> tuple[QImage, str]:
    with patch.object(hmd.time, "monotonic", return_value=FIXED_NOW):
        img = _render_img(dlg)
    return img, _digest_img(img)


def _px(img: QImage, x: int, y: int) -> tuple[int, int, int, int]:
    return tuple(img.pixelColor(x, y).getRgb())


def _luma(px_rgba: tuple[int, int, int, int]) -> float:
    return 0.2126 * px_rgba[0] + 0.7152 * px_rgba[1] + 0.0722 * px_rgba[2]


# ----------------------------------------------------------------------
# 容器调用记录 / 文本与绘制记录
# ----------------------------------------------------------------------
def _spy_panels(monkeypatch) -> list[dict]:
    orig = hmd.draw_aux_panel
    calls: list[dict] = []

    def spy(p, rect, **kw):
        accent = kw.get("accent")
        calls.append({
            "role": str(kw.get("role", "card")),
            "rect": QRectF(rect),
            "selected": bool(kw.get("selected", False)),
            "hover": bool(kw.get("hover", False)),
            "disabled": bool(kw.get("disabled", False)),
            "glow": bool(kw.get("glow", False)),
            "accent": list(QColor(accent).getRgb()) if accent is not None else None,
            "tokens": kw.get("tokens"),
        })
        return orig(p, rect, **kw)

    monkeypatch.setattr(hmd, "draw_aux_panel", spy)
    return calls


def _rect_close(a: QRectF, b: tuple[float, float, float, float], tol: float = 0.01) -> bool:
    x, y, w, h = b
    return (abs(a.x() - x) <= tol and abs(a.y() - y) <= tol
            and abs(a.width() - w) <= tol and abs(a.height() - h) <= tol)


def _find(calls: list[dict], rect: QRectF, **flags) -> dict | None:
    for c in calls:
        if not _rect_close(c["rect"], (rect.x(), rect.y(), rect.width(), rect.height())):
            continue
        if any(c[k] is not v for k, v in flags.items()):
            continue
        return c
    return None


def _trace_texts(dlg: HorrorModeDialog, method_name: str, *args) -> list[dict]:
    img = QImage(int(hmd.MW), int(hmd.MH), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    records: list[dict] = []
    orig = hmd.draw_text

    def spy(p, rect, text, px_size, color, **kw):
        records.append({
            "text": str(text),
            "rect": [round(float(rect.x()), 3), round(float(rect.y()), 3),
                     round(float(rect.width()), 3), round(float(rect.height()), 3)],
            "px": px_size,
            "color": list(color.getRgb()) if isinstance(color, QColor) else None,
            "bold": bool(kw.get("bold", False)),
        })
        return orig(p, rect, text, px_size, color, **kw)

    hmd.draw_text = spy
    try:
        with patch.object(hmd.time, "monotonic", return_value=FIXED_NOW):
            getattr(dlg, method_name)(painter, *args)
    finally:
        hmd.draw_text = orig
        painter.end()
    return records


class _TracePainter:
    def __init__(self, painter: QPainter) -> None:
        self._p = painter
        self.ellipses: list[dict] = []
        self.lines: list[list[int]] = []

    def __getattr__(self, name):
        return getattr(self._p, name)

    def drawEllipse(self, *args, **kwargs):  # noqa: N802
        center = args[0] if args and isinstance(args[0], QPointF) else None
        self.ellipses.append({
            "center": [round(center.x(), 3), round(center.y(), 3)] if center else None,
            "brush": list(self._p.brush().color().getRgb()),
        })
        return self._p.drawEllipse(*args, **kwargs)

    def drawLine(self, *args, **kwargs):  # noqa: N802
        self.lines.append(list(self._p.pen().color().getRgb()))
        return self._p.drawLine(*args, **kwargs)


def _trace_timeline(dlg: HorrorModeDialog) -> tuple[list[dict], list[dict], list[list[int]]]:
    img = QImage(int(hmd.MW), int(hmd.MH), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    proxy = _TracePainter(painter)
    records: list[dict] = []
    orig = hmd.draw_text

    def spy(p, rect, text, px_size, color, **kw):
        records.append({
            "text": str(text),
            "rect": [round(float(rect.x()), 3), round(float(rect.y()), 3),
                     round(float(rect.width()), 3), round(float(rect.height()), 3)],
            "px": px_size,
            "color": list(color.getRgb()) if isinstance(color, QColor) else None,
        })
        return orig(p, rect, text, px_size, color, **kw)

    hmd.draw_text = spy
    try:
        with patch.object(hmd.time, "monotonic", return_value=FIXED_NOW):
            dlg._paint_timeline(proxy)
    finally:
        hmd.draw_text = orig
        painter.end()
    return records, proxy.ellipses, proxy.lines


def _hit_fingerprint(dlg, w: float, h: float, step: int = 4) -> tuple[str, dict[str, int]]:
    labels: dict[str, int] = {}
    hsh = hashlib.sha256()
    for y in range(0, int(h), step):
        for x in range(0, int(w), step):
            pos = QPointF(float(x), float(y))
            key = dlg._hit_at(pos)
            if not key and pos.y() < 44.0 and not dlg._in_top_controls(pos):
                key = "drag"
            if key:
                labels[key] = labels.get(key, 0) + 1
                hsh.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        hsh.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return hsh.hexdigest(), labels


# ----------------------------------------------------------------------
# 1. 尺寸、布局常量、定时器、热区指纹
# ----------------------------------------------------------------------
def test_window_layout_timers_and_hit_fingerprint_unchanged(qapp):
    dlg = _make_dialog("idle")
    try:
        assert dlg.windowTitle() == "恐怖片模式"
        assert (dlg.width(), dlg.height()) == (620, 650)
        assert (dlg.minimumWidth(), dlg.minimumHeight()) == (620, 650)
        assert (dlg.maximumWidth(), dlg.maximumHeight()) == (620, 650)
        assert dlg._timer.interval() == 500

        rects = {
            "top_close": hmd.top_close_rect(), "settings": hmd.settings_rect(),
            "book": hmd.book_rect(), "close": hmd.close_rect(),
            "start": hmd.start_rect(), "reset": hmd.reset_rect(),
            "hero": hmd.hero_rect(), "timeline": hmd.timeline_rect(),
        }
        for name, expected in _LAYOUT_RECTS.items():
            assert _rect_close(rects[name], expected), f"Horror {name} 布局变化"
        for i, expected in enumerate(_METRIC_RECTS):
            assert _rect_close(hmd.metric_rect(i), expected), f"metric[{i}] 布局变化"
        assert (hmd._METRIC_Y, hmd._METRIC_H) == (218.0, 88.0)
        assert (hmd._ROW_H, hmd._MAX_ROWS) == (36.0, 5)
        assert list(hmd._HERO_RECT.getRect()) == [26, 56, 568, 152]
        assert list(hmd._TIMELINE_CARD.getRect()) == [26, 320, 568, 212]
        for level, expected in _LEVEL_EXPECT.items():
            assert hmd._LEVEL_COLOR[level].getRgb() == expected

        for state in STATES:
            d = _make_dialog(state)
            digest, labels = _hit_fingerprint(d, hmd.MW, hmd.MH)
            assert digest == _HIT_SHA, f"{state} 命中热区指纹变化"
            assert labels == _HIT_LABELS
            d.close()

        # 定时器：showEvent 启动，hideEvent 停止
        dlg.show()
        qapp.processEvents()
        assert dlg._timer.isActive()
        dlg.hide()
        qapp.processEvents()
        assert not dlg._timer.isActive()
    finally:
        dlg.close()


# ----------------------------------------------------------------------
# 2. Hero / 指标卡 / 时间线纯容器使用现有 Token
# ----------------------------------------------------------------------
def test_pure_containers_use_existing_aux_tokens(qapp, isolated_manager, monkeypatch):
    calls = _spy_panels(monkeypatch)
    orig_ct = hmd.current_tokens
    ct_calls: list[int] = []

    def ct_spy():
        ct_calls.append(1)
        return orig_ct()

    monkeypatch.setattr(hmd, "current_tokens", ct_spy)

    dlg = _make_dialog("idle")
    _, digest = _render_fixed(dlg)
    assert digest
    assert len(calls) == 6
    assert len(ct_calls) == 6
    assert all(c["tokens"] is not None and c["tokens"].style == "glass" for c in calls)
    assert all(not c["selected"] and not c["hover"] and not c["disabled"] for c in calls)

    hero = _find(calls, hmd.hero_rect())
    assert hero is not None and hero["role"] == "panel"
    assert hero["glow"] is False
    assert hero["accent"] == [150, 176, 212, 255]

    for i in range(4):
        c = _find(calls, hmd.metric_rect(i))
        assert c is not None and c["role"] == "card"
        assert c["accent"] is None and c["glow"] is False

    timeline = _find(calls, hmd.timeline_rect())
    assert timeline is not None and timeline["role"] == "panel"
    assert timeline["accent"] is None and timeline["glow"] is False

    # 业务状态：Hero 使用 panel + 等级语义 accent/glow，指标卡始终 card，时间线始终 panel
    expected_accent = {
        "active0": [125, 249, 255, 255],
        "active1": [128, 236, 255, 255],
        "active_warn": [255, 214, 120, 255],
        "active_danger": [255, 86, 108, 255],
        "ended": [128, 236, 255, 255],
    }
    for state, accent in expected_accent.items():
        calls.clear()
        d = _make_dialog(state)
        try:
            _render_fixed(d)
            assert len(calls) == 6
            hero = _find(calls, hmd.hero_rect())
            assert hero is not None and hero["role"] == "panel"
            assert hero["glow"] is True
            assert hero["accent"] == accent
            for i in range(4):
                c = _find(calls, hmd.metric_rect(i))
                assert c is not None and c["role"] == "card"
            tl = _find(calls, hmd.timeline_rect())
            assert tl is not None and tl["role"] == "panel"
        finally:
            d.close()

    # 悬停按钮/设置图标不改变内部容器 Token 调用
    for state in ("hover_start", "hover_reset", "hover_settings"):
        calls.clear()
        d = _make_dialog(state)
        try:
            _render_fixed(d)
            assert len(calls) == 6
            assert all(not c["selected"] and not c["hover"] for c in calls)
        finally:
            d.close()

    # 语义色 Alpha 联动：保留色相，仅用 tk.alpha_for() 联动不透明度
    tk = isolated_manager.tokens
    soft = hmd._soft_color(hmd.rgb(255, 96, 118), tk, 240)
    assert soft.getRgb()[:3] == (255, 96, 118)
    assert soft.alpha() == tk.alpha_for(240) == 240
    soft_end = hmd._soft_color(hmd.rgb(255, 96, 118), tk, 70)
    assert soft_end.getRgb()[:3] == (255, 96, 118)
    assert soft_end.alpha() == tk.alpha_for(70) == 70
    line = hmd._line_color(tk, 44)
    border = QColor(tk.border_strong)
    assert line.getRgb()[:3] == border.getRgb()[:3]
    assert line.alpha() == tk.alpha_for(44) == 44

    # 旧深蓝高不透明度底板 / 切角 / 独立霓虹边框已移除
    src = inspect.getsource(hmd)
    for legacy in ("chamfer_path", "rgb(8, 14, 34", "rgb(10, 18, 40",
                   "rgb(96, 150, 214", "rgb(100, 140, 196"):
        assert legacy not in src, f"遗留旧底板绘制: {legacy}"

    dlg.close()


# ----------------------------------------------------------------------
# 3. 红色危险语义色与等级色完整保留
# ----------------------------------------------------------------------
def test_red_danger_and_warning_semantic_colors_preserved(qapp, isolated_manager):
    # 危险等级色与红色状态语义色原值保留
    assert hmd._LEVEL_COLOR[1].getRgb() == (255, 86, 108, 255)
    assert hmd._LEVEL_COLOR[2].getRgb() == (255, 156, 112, 255)
    assert hmd._LEVEL_COLOR[3].getRgb() == (255, 214, 120, 255)
    assert hmd._LEVEL_COLOR[4].getRgb() == (128, 236, 255, 255)
    assert hmd._LEVEL_COLOR[5].getRgb() == (125, 249, 255, 255)
    assert hmd.rgb(255, 96, 118).getRgb() == (255, 96, 118, 255)

    # Hero 文案：运行状态红点/红字、等级主标题与大号次数颜色
    active1 = _make_dialog("active1")
    texts = _trace_texts(active1, "_paint_hero")
    status = next(r for r in texts if r["text"] == "● 正在统计")
    assert status["color"] == [255, 96, 118, 255]
    assert status["rect"] == [60.0, 112.0, 240.0, 18.0]
    assert next(r for r in texts if r["text"] == "承受能力 · 较强")["color"] == [128, 236, 255, 255]
    assert next(r for r in texts if r["text"] == "1")["color"] == [128, 236, 255, 255]

    active_warn = _make_dialog("active_warn")
    texts = _trace_texts(active_warn, "_paint_hero")
    assert next(r for r in texts if r["text"] == "承受能力 · 一般")["color"] == [255, 214, 120, 255]
    assert next(r for r in texts if r["text"] == "3")["color"] == [255, 214, 120, 255]

    active_danger = _make_dialog("active_danger")
    texts = _trace_texts(active_danger, "_paint_hero")
    assert next(r for r in texts if r["text"] == "承受能力 · 弱")["color"] == [255, 86, 108, 255]
    assert next(r for r in texts if r["text"] == "10")["color"] == [255, 86, 108, 255]

    # 指标卡语义色：危险红、警告黄、正常青
    m0 = _trace_texts(active_danger, "_paint_metric", 0)
    assert next(r for r in m0 if r["text"] == "10 次")["color"] == [255, 86, 108, 255]
    m1 = _trace_texts(active_danger, "_paint_metric", 1)
    assert next(r for r in m1 if r["text"] == "弱")["color"] == [255, 86, 108, 255]
    mw0 = _trace_texts(active_warn, "_paint_metric", 0)
    assert next(r for r in mw0 if r["text"] == "3 次")["color"] == [255, 214, 120, 255]
    ma0 = _trace_texts(active1, "_paint_metric", 0)
    assert next(r for r in ma0 if r["text"] == "1 次")["color"] == [128, 236, 255, 255]

    # 时间线事件标签红色 & 事件圆点红色语义（rgb(255,96,118)）
    t_texts, ellipses, _ = _trace_timeline(active1)
    label = next(r for r in t_texts if r["text"] == "惊吓 #1")
    assert label["color"] == [255, 132, 146, 255]
    assert len(ellipses) == 1
    assert ellipses[0]["brush"] == [255, 96, 118, 255]

    # 页脚状态提示红色与默认判定中性色
    status_dlg = _make_dialog("status")
    f_status = _trace_texts(status_dlg, "_paint_footer")
    assert f_status[0]["text"] == "本场已结束：1 次惊吓 · 承受力较强"
    assert f_status[0]["color"] == [255, 176, 190, 255]
    f_default = _trace_texts(active1, "_paint_footer")
    assert f_default[0]["text"].startswith("判定：6 秒内较近期低点骤升 ≥ 15 BPM")
    assert f_default[0]["color"] == [132, 156, 190, 255]

    for d in (active1, active_warn, active_danger, status_dlg):
        d.close()


# ----------------------------------------------------------------------
# 4. 时间线事件、分隔线、状态标签与几何/文字绘制记录
# ----------------------------------------------------------------------
def test_timeline_events_separators_and_status_labels_preserved(qapp, isolated_manager):
    tk = isolated_manager.tokens

    # 空状态
    idle = _make_dialog("idle")
    texts, ellipses, lines = _trace_timeline(idle)
    assert len(texts) == 1
    assert texts[0]["text"] == "暂无惊吓记录 · 开始后出现猛然心率提升会按时间记录在这里"
    assert texts[0]["rect"] == [44.0, 336.0, 532.0, 24.0]
    assert texts[0]["color"] == [132, 156, 190, 255]
    assert ellipses == [] and lines == []
    idle.close()

    # 5 条事件：倒序显示 #10..#6，4 条分隔线，5 个红点
    danger = _make_dialog("active_danger")
    texts, ellipses, lines = _trace_timeline(danger)
    labels = [r["text"] for r in texts if r["text"].startswith("惊吓 #")]
    assert labels == ["惊吓 #10", "惊吓 #9", "惊吓 #8", "惊吓 #7", "惊吓 #6"]
    assert len(ellipses) == 5
    for i, dot in enumerate(ellipses):
        assert dot["brush"] == [255, 96, 118, 255]
        assert dot["center"] == [43.0, 347.0 + i * 36.0]
    assert len(lines) == 4
    expected_line = list(hmd._line_color(tk, 44).getRgb())
    assert all(line == expected_line for line in lines)

    # 第一条显示行（最新事件 #10）的文字矩形与颜色
    time_text = texts[0]
    assert time_text["text"] == hmd._fmt_time(TS0 + 9 * 45.0)
    assert time_text["rect"] == [53.0, 329.0, 78.0, 36.0]
    assert time_text["color"] == [148, 178, 214, 255]
    label_text = texts[1]
    assert label_text["text"] == "惊吓 #10"
    assert label_text["rect"] == [130.0, 329.0, 68.0, 36.0]
    assert label_text["color"] == [255, 132, 146, 255]
    detail_text = texts[2]
    assert detail_text["text"] == "心率 76 → 100 BPM（+24） · 猛然提升 · 用时 2.4 秒"
    assert detail_text["rect"] == [204.0, 329.0, 378.0, 36.0]
    assert detail_text["color"] == [224, 238, 252, 255]
    danger.close()

    # Hero 状态标签颜色：未开始 / 正在统计（红） / 本场已结束
    idle = _make_dialog("idle")
    t = _trace_texts(idle, "_paint_hero")
    st = next(r for r in t if r["text"] == "○ 未开始")
    assert st["color"] == [150, 174, 206, 255]
    idle.close()

    ended = _make_dialog("ended")
    t = _trace_texts(ended, "_paint_hero")
    st = next(r for r in t if r["text"] == "■ 本场已结束")
    assert st["color"] == [176, 198, 224, 255]
    assert next(r for r in t if r["text"] == "承受能力 · 较强")["color"] == [128, 236, 255, 255]
    ended.close()


# ----------------------------------------------------------------------
# 5. 关键业务状态视觉输出、按钮状态与 hover
# ----------------------------------------------------------------------
def test_key_business_states_visual_outputs_and_controls_preserved(
    qapp, isolated_manager, monkeypatch
):
    orig_btn = hmd.paint_neon_button
    buttons: list[dict] = []

    def btn_spy(p, rect, text, **kw):
        buttons.append({
            "rect": (round(float(rect.x()), 3), round(float(rect.y()), 3),
                     round(float(rect.width()), 3), round(float(rect.height()), 3)),
            "text": str(text),
            "primary": bool(kw.get("primary", False)),
            "hot": bool(kw.get("hot", False)),
        })
        return orig_btn(p, rect, text, **kw)

    monkeypatch.setattr(hmd, "paint_neon_button", btn_spy)

    expected_hero = {
        "idle": ("等待开始统计", "○ 未开始", "0"),
        "active0": ("承受能力 · 极强", "● 正在统计", "0"),
        "active1": ("承受能力 · 较强", "● 正在统计", "1"),
        "active_warn": ("承受能力 · 一般", "● 正在统计", "3"),
        "active_danger": ("承受能力 · 弱", "● 正在统计", "10"),
        "ended": ("承受能力 · 较强", "■ 本场已结束", "1"),
    }
    digests: dict[str, str] = {}
    for state, (headline, status, count_text) in expected_hero.items():
        dlg = _make_dialog(state)
        try:
            t = _trace_texts(dlg, "_paint_hero")
            texts = [r["text"] for r in t]
            assert headline in texts
            assert status in texts
            assert count_text in texts
            buttons.clear()
            _trace_texts(dlg, "_paint_footer")
            start_btn = next(b for b in buttons if b["rect"] == (26.0, 594.0, 156.0, 34.0))
            reset_btn = next(b for b in buttons if b["rect"] == (192.0, 594.0, 96.0, 34.0))
            close_btn = next(b for b in buttons if b["rect"] == (508.0, 594.0, 86.0, 34.0))
            assert start_btn["text"] == ("结束本场" if dlg._snap.active else "开始恐怖片模式")
            assert start_btn["primary"] is True
            assert reset_btn["text"] == "清空统计"
            assert close_btn["text"] == "关闭"
            assert not start_btn["hot"] and not reset_btn["hot"] and not close_btn["hot"]
            _, digests[state] = _render_fixed(dlg)
        finally:
            dlg.close()

    assert len(set(digests.values())) == len(digests)

    # 状态提示条：仅 status 状态显示红色提示并区别于 active1
    status_dlg = _make_dialog("status")
    try:
        footer = _trace_texts(status_dlg, "_paint_footer")
        assert footer[0]["color"] == [255, 176, 190, 255]
        _, status_digest = _render_fixed(status_dlg)
        assert status_digest != digests["active1"]
    finally:
        status_dlg.close()

    # 悬停状态：按钮 hot 标志与画面变化，容器调用不变
    calls = _spy_panels(monkeypatch)
    for state, target, target_hot in (
        ("hover_start", "start", True),
        ("hover_reset", "reset", True),
        ("hover_settings", "settings", False),
    ):
        calls.clear()
        buttons.clear()
        dlg = _make_dialog(state)
        try:
            _, d = _render_fixed(dlg)
            assert len(calls) == 6
            assert all(not c["selected"] and not c["hover"] for c in calls)
            # 直接追踪按钮 hot 状态
            _trace_texts(dlg, "_paint_footer")
            start_btn = next(b for b in buttons if b["rect"] == (26.0, 594.0, 156.0, 34.0))
            reset_btn = next(b for b in buttons if b["rect"] == (192.0, 594.0, 96.0, 34.0))
            assert start_btn["hot"] is (target == "start" and target_hot)
            assert reset_btn["hot"] is (target == "reset" and target_hot)
            assert d != digests["active_warn"]
        finally:
            dlg.close()


# ----------------------------------------------------------------------
# 6. 四主题渲染、层级与语义像素
# ----------------------------------------------------------------------
def test_horror_four_themes_render_distinct_and_containers_readable(
    qapp, isolated_manager, monkeypatch
):
    calls = _spy_panels(monkeypatch)
    configs = {
        "glass": AuxAppearanceConfig(style="glass"),
        "dark": AuxAppearanceConfig(style="dark"),
        "light": AuxAppearanceConfig(style="light"),
        "custom": AuxAppearanceConfig(
            style="custom", bg_color="#4A3B66", bg_opacity=90,
            border_color="#9E8CC7", border_opacity=55,
        ),
    }
    render_states = ("idle", "active1", "active_warn", "active_danger", "ended", "status", "hover_start")
    digests: dict[str, dict[str, str]] = {s: {} for s in render_states}
    images: dict[tuple[str, str], QImage] = {}
    for style, cfg in configs.items():
        isolated_manager.preview(cfg)
        for state in render_states:
            calls.clear()
            dlg = _make_dialog(state)
            try:
                img, digest = _render_fixed(dlg)
                digests[state][style] = digest
                assert len(calls) == 6
                assert all(c["role"] in ("panel", "card") for c in calls)
                assert all(c["tokens"] is not None and c["tokens"].style == style for c in calls)
                assert dlg.windowOpacity() == pytest.approx(1.0)
                images[(style, state)] = img
            finally:
                dlg.close()

    for state in render_states:
        assert len(set(digests[state].values())) == 4, f"{state} 四主题渲染未区分: {digests[state]}"

    # 默认玻璃：外层标题/底部边缘不变；内部容器统一灰蓝磨砂
    glass_idle = images[("glass", "idle")]
    assert _px(glass_idle, 300, 28) == (40, 52, 68, 230)
    assert _px(glass_idle, 310, 640) == (25, 35, 50, 231)
    hero_bg = _px(glass_idle, 38, 196)
    metric_bg = _px(glass_idle, 150, 296)
    metric3_bg = _px(glass_idle, 582, 296)
    timeline_bg = _px(glass_idle, 570, 520)
    assert hero_bg == (33, 44, 58, 233)
    assert metric_bg == metric3_bg == (31, 41, 54, 232)
    assert timeline_bg == (30, 37, 54, 233)
    # 旧深蓝底板取样值不再出现
    assert hero_bg != (17, 24, 41, 247)
    assert metric_bg != (20, 27, 47, 244)
    assert timeline_bg != (20, 26, 45, 242)
    # 容器层级：panel(Hero) > card(指标卡) > panel(时间线) 递减
    assert _luma(hero_bg) > _luma(metric_bg) > _luma(timeline_bg)

    # 语义色：危险红点像素原值保留；Hero 光条危险红/警告黄/正常青色相保留
    glass_danger = images[("glass", "active_danger")]
    assert _px(glass_danger, 43, 347) == (255, 96, 118, 255)
    danger_bar = _px(glass_danger, 46, 92)
    assert danger_bar[0] > danger_bar[1] + 60 and danger_bar[0] > danger_bar[2] + 60
    warn_bar = _px(images[("glass", "active_warn")], 46, 92)
    assert warn_bar[0] > warn_bar[1] > warn_bar[2]
    cyan_bar = _px(images[("glass", "active1")], 46, 92)
    assert cyan_bar[2] > cyan_bar[0] and cyan_bar[1] > cyan_bar[0]
    # 状态消息红色仍保留在 status 画面（与 active1 不同）
    assert digests["status"]["glass"] != digests["active1"]["glass"]

    # 浅色主题：内部容器仍为深色可读底板
    light_idle = images[("light", "idle")]
    for x, y in ((38, 196), (150, 296), (582, 296), (570, 520)):
        assert _luma(_px(light_idle, x, y)) < 120.0, f"浅色主题 ({x},{y}) 底板过亮"
    assert _px(images[("light", "active_danger")], 43, 347) == (255, 96, 118, 255)

    # 自定义紫色主题：内部容器响应自定义底色
    custom_idle = images[("custom", "idle")]
    hero_bg = _px(custom_idle, 38, 196)
    metric_bg = _px(custom_idle, 150, 296)
    timeline_bg = _px(custom_idle, 570, 520)
    for px in (hero_bg, metric_bg, timeline_bg):
        assert px[2] > px[1] and px[0] > px[1], f"自定义色未响应: {px}"
    assert _px(images[("custom", "active_danger")], 43, 347) == (255, 96, 118, 255)


# ----------------------------------------------------------------------
# 7. preview / commit / cancel 回滚 + 新窗口继承 + windowOpacity 1.0
# ----------------------------------------------------------------------
def test_horror_theme_preview_commit_cancel_and_inherit(qapp, isolated_manager):
    dlg = _make_dialog("active1")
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
    dlg._timer.stop()
    _configure(dlg, "active1")
    try:
        _, glass = _render_fixed(dlg)
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # preview 深色：已打开窗口实时重绘，画面变化；windowOpacity 保持 1.0
        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="dark"))
        qapp.processEvents()
        assert counter.count > 0, "主题变化应触发已打开的 HorrorModeDialog 重绘"
        _, dark = _render_fixed(dlg)
        assert dark != glass
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # commit 深色：保留新主题
        isolated_manager.commit()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        _, after_commit = _render_fixed(dlg)
        assert after_commit == dark
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # 新窗口继承当前活动主题
        new_dlg = _make_dialog("active1")
        try:
            _, new_digest = _render_fixed(new_dlg)
            assert new_digest == dark
            assert new_dlg.windowOpacity() == pytest.approx(1.0)
        finally:
            new_dlg.close()

        # preview 浅色实时刷新；cancel_preview 回滚到已提交的深色
        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="light"))
        qapp.processEvents()
        assert counter.count > 0
        _, light = _render_fixed(dlg)
        assert light != dark
        assert dlg.windowOpacity() == pytest.approx(1.0)
        isolated_manager.cancel_preview()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        assert isolated_manager.config.style == "dark"
        _, after_cancel = _render_fixed(dlg)
        assert after_cancel == dark
        assert dlg.windowOpacity() == pytest.approx(1.0)
    finally:
        dlg._timer.stop()
        dlg.hide()
        dlg.close()