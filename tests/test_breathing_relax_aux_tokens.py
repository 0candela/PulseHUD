"""BreathingRelaxDialog 纯容器底板接入 AuxVisualTokens 的专项回归测试（第四阶段 D）。

覆盖：
  · 修复前/后一致的窗口尺寸、布局常量、定时器（50ms）与命中热区指纹；
  · 呼吸法 Tabs / 4 张统计卡 / 说明信息卡使用现有 draw_aux_panel() 与 AuxVisualTokens；
  · 选中 Tab 保留青色语义强调、顶部指示条与 Token 选中态，悬停 Tab 使用统一 hover；
  · 呼吸球、轨道环、径向光晕、阶段进度弧、阶段指示点、阶段颜色与几何参数完整保留；
  · 动画绘制记录（drawEllipse/drawArc/drawLine/drawText、文本记录、orb 图层摘要）与改造前一致；
  · 动画图层不读取 Token、不随主题变化；四主题窗口渲染、浅色可读性与自定义色响应；
  · preview 实时刷新、commit 保留、cancel 回滚、新窗口继承，windowOpacity 始终 1.0；
  · 呼吸状态机流转（吸气→屏息→呼气→轮次）与定时器行为保持不变。
"""

from __future__ import annotations

import hashlib
import os
from collections import Counter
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
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import AuxThemeManager, set_active_manager  # noqa: E402
from heartwidget.ui.dialogs import breathing_relax_dialog as brd  # noqa: E402
from heartwidget.ui.dialogs.breathing_relax_dialog import BreathingRelaxDialog  # noqa: E402

FIXED_NOW = 1000.0
STATES = ("idle", "inhale", "hold_in", "exhale", "hold_out", "paused", "done",
          "hover_tab", "hover_primary")

# 改造前 capture_breathing_baseline.py（step=4）记录的命中热区指纹
_HIT_SHA = "5974735bdd2ced31fa3d7ff7e4d1622fd7a955858fcf767f65c3c002b01b8703"
_HIT_LABELS = {
    "drag": 1692, "settings": 56, "book": 56, "top_close": 56,
    "tech:0": 644, "tech:1": 644, "tech:2": 644,
    "primary": 387, "reset": 225, "close": 198,
}

# 改造前记录的窗口布局（QRectF: x, y, w, h）
_LAYOUT_RECTS = {
    "top_close": (570.0, 16.0, 28.0, 28.0),
    "settings": (498.0, 16.0, 28.0, 28.0),
    "book": (534.0, 16.0, 28.0, 28.0),
    "close": (508.0, 622.0, 86.0, 36.0),
    "primary": (26.0, 622.0, 170.0, 36.0),
    "reset": (206.0, 622.0, 100.0, 36.0),
    "info": (26.0, 530.0, 568.0, 68.0),
}
_TECHNIQUE_RECTS = (
    (26.0, 62.0, 182.667, 56.0),
    (218.667, 62.0, 182.667, 56.0),
    (411.333, 62.0, 182.667, 56.0),
)
_STAT_RECTS = (
    (26.0, 440.0, 136.0, 78.0), (170.0, 440.0, 136.0, 78.0),
    (314.0, 440.0, 136.0, 78.0), (458.0, 440.0, 136.0, 78.0),
)

# 改造前记录的动画绘制记录与 orb 图层摘要（固定 now=1000.0）
_ORB_LAYERS = {
    "idle": "0270ab079664e699871cb33a08c8ced5f585ea0e18eecab4ad153ecd06a0a4b9",
    "inhale": "83c4f5a5162a9534e3e9c5eead6d179c7e77cc793f61775c4b138acf7f79cf80",
    "hold_in": "59ad1714259336e9f14f140283447b4c1a5d0a557435a06a9afcf8a4bf1db145",
    "exhale": "a96c8669f78ab84e38a607d8fa0b423d7ac90153123a02fac817b9d5c85d000b",
    "hold_out": "0f54ecf1989aafbb019231509b9f49d66bba35ee48f10c038daa4a1bdab330ea",
    "paused": "c27a97f25720f87d9426e061c1d66fe31fa99871c1cf9a14a6f2750d4e11ddbe",
    "done": "db7c1d0b41be01298c8906d155340fbcbe0f5c2879cf3bcb977c67eaf8a0436d",
}
_ORB_OPS = {
    "idle": {"drawArc": 1, "drawEllipse": 8, "drawLine": 48, "drawText": 3},
    "inhale": {"drawArc": 2, "drawEllipse": 8, "drawLine": 48, "drawText": 4},
    "hold_in": {"drawArc": 2, "drawEllipse": 8, "drawLine": 48, "drawText": 4},
    "exhale": {"drawArc": 2, "drawEllipse": 8, "drawLine": 48, "drawText": 4},
    "hold_out": {"drawArc": 2, "drawEllipse": 9, "drawLine": 48, "drawText": 4},
    "paused": {"drawArc": 2, "drawEllipse": 8, "drawLine": 48, "drawText": 4},
    "done": {"drawArc": 1, "drawEllipse": 8, "drawLine": 48, "drawText": 3},
}
_ORB_EXPECT = {
    "idle": {"technique": "478", "phase_i": 0, "phase_progress": 0.0,
             "scale": 0.765178, "orb_r": 91.0768, "halo_r": 115.0768, "ring_r": 116.0,
             "phase_color": [86, 226, 255]},
    "inhale": {"technique": "478", "phase_i": 0, "phase_progress": 0.5,
               "scale": 0.82, "orb_r": 93.16, "halo_r": 117.16, "ring_r": 116.0,
               "phase_color": [86, 226, 255]},
    "hold_in": {"technique": "478", "phase_i": 1, "phase_progress": 0.5,
                "scale": 0.997538, "orb_r": 99.9064, "halo_r": 123.9064, "ring_r": 116.0,
                "phase_color": [176, 140, 255]},
    "exhale": {"technique": "478", "phase_i": 2, "phase_progress": 0.5,
               "scale": 0.82, "orb_r": 93.16, "halo_r": 117.16, "ring_r": 116.0,
               "phase_color": [96, 240, 178]},
    "hold_out": {"technique": "box", "phase_i": 3, "phase_progress": 0.5,
                 "scale": 0.65116, "orb_r": 86.7441, "halo_r": 110.7441, "ring_r": 116.0,
                 "phase_color": [132, 166, 224]},
    "paused": {"technique": "478", "phase_i": 2, "phase_progress": 0.5,
               "scale": 0.82, "orb_r": 93.16, "halo_r": 117.16, "ring_r": 116.0,
               "phase_color": [96, 240, 178]},
    "done": {"technique": "478", "phase_i": 2, "phase_progress": 1.0,
             "scale": 0.810707, "orb_r": 92.8069, "halo_r": 116.8069, "ring_r": 116.0,
             "phase_color": [86, 226, 255]},
}
# 改造前确定性状态机推进帧：(state, technique, phase_i, phase_kind, remain, rounds, elapsed, progress)
_FLOW_FRAMES = [
    ("idle", "478", 0, "inhale", 4.0, 0, 0.0, 0.0),
    ("running", "478", 0, "inhale", 4.0, 0, 0.0, 0.0),
    ("running", "478", 0, "inhale", 2.0, 0, 2.0, 0.5),
    ("running", "478", 1, "hold_in", 7.0, 0, 4.0, 0.0),
    ("running", "478", 1, "hold_in", 3.5, 0, 7.5, 0.5),
    ("running", "478", 2, "exhale", 8.0, 0, 11.0, 0.0),
    ("running", "478", 2, "exhale", 4.0, 0, 15.0, 0.5),
    ("running", "478", 0, "inhale", 4.0, 1, 19.0, 0.0),
    ("running", "478", 0, "inhale", 4.0, 2, 38.0, 0.0),
]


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
# 公共辅助
# ----------------------------------------------------------------------
def _digest(img: QImage) -> str:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return hashlib.sha256(bytes(ba)).hexdigest()


def _render(widget, w: float, h: float) -> QImage:
    img = QImage(int(w), int(h), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    widget.render(p, QPoint(0, 0))
    p.end()
    return img


def _render_breathing(dlg: BreathingRelaxDialog) -> str:
    with patch.object(brd.time, "monotonic", return_value=FIXED_NOW):
        return _digest(_render(dlg, brd.MW, brd.MH))


def _rect_close(a: QRectF, b: tuple[float, float, float, float], tol: float = 0.01) -> bool:
    x, y, w, h = b
    return (abs(a.x() - x) <= tol and abs(a.y() - y) <= tol
            and abs(a.width() - w) <= tol and abs(a.height() - h) <= tol)


def _set_session(dlg: BreathingRelaxDialog, tech_index: int, state: str, phase_i: int,
                 remain: float, rounds: int, elapsed: float) -> None:
    tech = brd.TECHNIQUES[tech_index]
    dlg._tech_index = tech_index
    dlg._state = state
    dlg._phase_i = phase_i
    dlg._phase_total = float(tech.phases[phase_i].seconds)
    dlg._phase_remain = float(remain)
    dlg._rounds_done = int(rounds)
    dlg._total_elapsed = float(elapsed)
    dlg._last_tick_mono = None


def _configure(dlg: BreathingRelaxDialog, state: str) -> None:
    dlg._timer.stop()
    dlg._status = ""
    dlg._status_until = 0.0
    dlg._hover = ""
    dlg._last_snap = SimpleNamespace(hr=72)
    _set_session(dlg, 0, "idle", 0, 4.0, 0, 0.0)
    if state == "inhale":
        _set_session(dlg, 0, "running", 0, 2.0, 0, 2.0)
    elif state == "hold_in":
        _set_session(dlg, 0, "running", 1, 3.5, 0, 7.5)
    elif state == "exhale":
        _set_session(dlg, 0, "running", 2, 4.0, 0, 15.0)
    elif state == "hold_out":
        _set_session(dlg, 1, "running", 3, 2.0, 0, 14.0)
    elif state == "paused":
        _set_session(dlg, 0, "paused", 2, 4.0, 0, 15.0)
    elif state == "done":
        _set_session(dlg, 0, "done", 2, 0.0, 4, 76.0)
    elif state == "hover_tab":
        dlg._hover = "tech:1"
    elif state == "hover_primary":
        _set_session(dlg, 0, "running", 0, 2.0, 0, 2.0)
        dlg._hover = "primary"
    dlg.update()


def _make_dialog(state: str = "idle") -> BreathingRelaxDialog:
    dlg = BreathingRelaxDialog(None, runtime=None, store=None)
    _configure(dlg, state)
    return dlg


def _spy_panels(monkeypatch) -> list[dict]:
    orig = brd.draw_aux_panel
    calls: list[dict] = []

    def spy(p, rect, **kw):
        calls.append({
            "role": str(kw.get("role", "card")),
            "rect": QRectF(rect),
            "selected": bool(kw.get("selected", False)),
            "hover": bool(kw.get("hover", False)),
            "disabled": bool(kw.get("disabled", False)),
            "accent": kw.get("accent"),
            "glow": bool(kw.get("glow", False)),
            "tokens": kw.get("tokens"),
        })
        return orig(p, rect, **kw)

    monkeypatch.setattr(brd, "draw_aux_panel", spy)
    return calls


def _find(calls: list[dict], rect: QRectF, **flags) -> dict | None:
    for c in calls:
        if not _rect_close(c["rect"], (rect.x(), rect.y(), rect.width(), rect.height())):
            continue
        if any(c[k] is not v for k, v in flags.items()):
            continue
        return c
    return None


def _hit_fingerprint(dlg, w: float, h: float, step: int = 4) -> tuple[str, dict[str, int]]:
    labels: dict[str, int] = {}
    hsh = hashlib.sha256()
    for y in range(0, int(h), step):
        for x in range(0, int(w), step):
            pos = QPointF(float(x), float(y))
            key = dlg._hit_at(pos)
            if not key and pos.y() < 46.0 and not dlg._in_top_controls(pos):
                key = "drag"
            if key:
                labels[key] = labels.get(key, 0) + 1
                hsh.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        hsh.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return hsh.hexdigest(), labels


class _TracingPainter:
    def __init__(self, painter: QPainter) -> None:
        self._p = painter
        self.ops: Counter[str] = Counter()

    def __getattr__(self, name):
        return getattr(self._p, name)

    def drawEllipse(self, *args, **kwargs):  # noqa: N802
        self.ops["drawEllipse"] += 1
        return self._p.drawEllipse(*args, **kwargs)

    def drawArc(self, *args, **kwargs):  # noqa: N802
        self.ops["drawArc"] += 1
        return self._p.drawArc(*args, **kwargs)

    def drawLine(self, *args, **kwargs):  # noqa: N802
        self.ops["drawLine"] += 1
        return self._p.drawLine(*args, **kwargs)

    def drawPath(self, *args, **kwargs):  # noqa: N802
        self.ops["drawPath"] += 1
        return self._p.drawPath(*args, **kwargs)

    def drawText(self, *args, **kwargs):  # noqa: N802
        self.ops["drawText"] += 1
        return self._p.drawText(*args, **kwargs)


def _orb_trace(dlg: BreathingRelaxDialog) -> tuple[str, dict[str, int], list[dict]]:
    img = QImage(int(brd.MW), int(brd.MH), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
    proxy = _TracingPainter(painter)
    records: list[dict] = []
    orig_draw_text = brd.draw_text

    def spy_draw_text(p, rect, text, px_size, color, **kw):
        records.append({
            "text": str(text),
            "rect": [round(float(rect.x()), 3), round(float(rect.y()), 3),
                     round(float(rect.width()), 3), round(float(rect.height()), 3)],
            "px_size": px_size,
            "color": list(color.getRgb()) if isinstance(color, QColor) else None,
        })
        return orig_draw_text(p, rect, text, px_size, color, **kw)

    brd.draw_text = spy_draw_text
    try:
        with patch.object(brd.time, "monotonic", return_value=FIXED_NOW):
            dlg._paint_orb(proxy)
    finally:
        brd.draw_text = orig_draw_text
        painter.end()
    return _digest(img), dict(proxy.ops), records


def _orb_metrics(dlg: BreathingRelaxDialog) -> dict:
    scale = float(dlg._orb_scale(FIXED_NOW))
    orb_r = 62.0 + 38.0 * scale
    return {
        "technique": dlg.technique.key,
        "phase_i": dlg._phase_i,
        "phase_progress": round(float(dlg.phase_progress()), 6),
        "scale": round(scale, 6),
        "orb_r": round(orb_r, 4),
        "halo_r": round(orb_r + 24.0, 4),
        "ring_r": 116.0,
        "phase_color": list(dlg._phase_color()),
    }


def _luma(px_rgba: tuple[int, int, int, int]) -> float:
    return 0.2126 * px_rgba[0] + 0.7152 * px_rgba[1] + 0.0722 * px_rgba[2]


# ----------------------------------------------------------------------
# 1. 尺寸、布局常量、定时器、热区指纹保持
# ----------------------------------------------------------------------
def test_window_layout_timers_and_hit_fingerprint_unchanged(qapp):
    dlg = _make_dialog("idle")
    try:
        assert dlg.windowTitle() == "引导呼吸放松"
        assert (dlg.width(), dlg.height()) == (620, 670)
        assert (dlg.minimumWidth(), dlg.minimumHeight()) == (620, 670)
        assert (dlg.maximumWidth(), dlg.maximumHeight()) == (620, 670)
        assert dlg._timer.interval() == 50

        rects = {
            "top_close": brd.top_close_rect(), "settings": brd.settings_rect(),
            "book": brd.book_rect(), "close": brd.close_rect(),
            "primary": brd.primary_rect(), "reset": brd.reset_rect(),
            "info": brd.info_rect(),
        }
        for name, expected in _LAYOUT_RECTS.items():
            assert _rect_close(rects[name], expected), f"Breathing {name} 布局变化"
        for i, expected in enumerate(_TECHNIQUE_RECTS):
            assert _rect_close(brd.technique_rect(i), expected), f"technique[{i}] 布局变化"
        for i, expected in enumerate(_STAT_RECTS):
            assert _rect_close(brd.stat_rect(i), expected), f"stat[{i}] 布局变化"
        assert (brd._ORB_CX, brd._ORB_CY) == (310.0, 278.0)
        assert (brd._TAB_Y, brd._TAB_H, brd._TAB_GAP) == (62.0, 56.0, 10.0)
        assert (brd._STAT_Y, brd._STAT_H) == (440.0, 78.0)
        assert [t.key for t in brd.TECHNIQUES] == ["478", "box", "coherent"]
        assert [len(t.phases) for t in brd.TECHNIQUES] == [3, 4, 2]
        assert [t.target_rounds for t in brd.TECHNIQUES] == [4, 12, 18]
        assert "安全提示" in brd.SAFETY_NOTE

        # 命中热区指纹：所有动画/悬停状态共用同一布局热区，与改造前完全一致
        for state in STATES:
            d = _make_dialog(state)
            digest, labels = _hit_fingerprint(d, brd.MW, brd.MH)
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
# 2. 纯容器区域使用现有 Token
# ----------------------------------------------------------------------
def test_pure_containers_use_existing_aux_tokens(qapp, isolated_manager, monkeypatch):
    calls = _spy_panels(monkeypatch)
    dlg = _make_dialog("idle")
    img = _render(dlg, brd.MW, brd.MH)
    assert not img.isNull()

    # 一次完整绘制：3 个 Tab + 4 张统计卡 + 1 张信息卡 = 8 个 card 容器
    assert len(calls) == 8
    assert all(c["role"] == "card" for c in calls)
    assert all(c["tokens"] is not None and c["tokens"].style == "glass" for c in calls)
    assert all(not c["disabled"] and not c["glow"] for c in calls)

    # Tabs：选中项使用 selected + 青色 accent；未选中使用普通 card/hover
    for i in range(3):
        tab_call = _find(calls, brd.technique_rect(i))
        assert tab_call is not None, f"tab[{i}] 未调用 draw_aux_panel"
        assert tab_call["role"] == "card"
        assert tab_call["selected"] is (i == 0)
        if i == 0:
            assert tab_call["accent"] is not None and isinstance(tab_call["accent"], QColor)
            assert list(tab_call["accent"].getRgb()) == [86, 232, 255, 255]
        else:
            assert tab_call["accent"] is None

    # 4 张统计卡 + 说明信息卡全部使用统一 card
    for i in range(4):
        c = _find(calls, brd.stat_rect(i))
        assert c is not None and c["role"] == "card"
        assert not c["selected"] and not c["hover"]
    info_call = _find(calls, brd.info_rect())
    assert info_call is not None and info_call["role"] == "card"

    # 悬停 Tab：tech:1 使用 hover=True，选中 Tab 保持 selected
    calls.clear()
    hover_tab = _make_dialog("hover_tab")
    _render(hover_tab, brd.MW, brd.MH)
    tab1 = _find(calls, brd.technique_rect(1))
    tab0 = _find(calls, brd.technique_rect(0))
    assert tab1 is not None and tab1["hover"] is True and tab1["selected"] is False
    assert tab0 is not None and tab0["selected"] is True and tab0["hover"] is False

    # 悬停主按钮不改变容器权限与数量
    calls.clear()
    hover_primary = _make_dialog("hover_primary")
    _render(hover_primary, brd.MW, brd.MH)
    assert len(calls) == 8 and all(c["role"] == "card" for c in calls)
    assert all(not c["hover"] for c in calls)

    # 选中顶部指示条仍使用青色语义色，Alpha 走 tk.alpha_for()
    tk = isolated_manager.tokens
    assert list(brd._TAB_ACCENT.getRgb()) == [86, 232, 255, 255]
    assert brd._soft_color(brd._TAB_ACCENT, tk, 210).alpha() == tk.alpha_for(210)
    assert brd._soft_color(QColor(*brd._HOLD_IN), tk, 210).getRgb()[:3] == (176, 140, 255)

    dlg.close()
    hover_tab.close()
    hover_primary.close()


# ----------------------------------------------------------------------
# 3. 呼吸球、阶段颜色与几何参数完整保留
# ----------------------------------------------------------------------
def test_breathing_orb_geometry_and_stage_colors_preserved(qapp, isolated_manager):
    for state in ("idle", "inhale", "hold_in", "exhale", "hold_out", "paused", "done"):
        dlg = _make_dialog(state)
        try:
            metrics = _orb_metrics(dlg)
            expected = _ORB_EXPECT[state]
            assert metrics["technique"] == expected["technique"]
            assert metrics["phase_i"] == expected["phase_i"]
            assert metrics["phase_progress"] == pytest.approx(expected["phase_progress"], abs=1e-6)
            assert metrics["scale"] == pytest.approx(expected["scale"], abs=1e-6)
            assert metrics["orb_r"] == pytest.approx(expected["orb_r"], abs=1e-4)
            assert metrics["halo_r"] == pytest.approx(expected["halo_r"], abs=1e-4)
            assert metrics["ring_r"] == expected["ring_r"]
            assert metrics["phase_color"] == expected["phase_color"]

            _, _, records = _orb_trace(dlg)
            texts = [r["text"] for r in records]
            if state == "idle":
                assert texts == ["准备开始", "4-7-8", "点击下方开始练习"]
            elif state == "inhale":
                assert "吸气" in texts and "2.0" in texts
                assert any(r["text"] == "吸气" and r["color"] == [86, 226, 255, 255] for r in records)
            elif state == "hold_in":
                assert "屏息" in texts and "3.5" in texts
                assert any(r["text"] == "屏息" and r["color"] == [176, 140, 255, 255] for r in records)
            elif state == "exhale":
                assert "呼气" in texts and "4.0" in texts
                assert any(r["text"] == "呼气" and r["color"] == [96, 240, 178, 255] for r in records)
            elif state == "hold_out":
                assert "停顿" in texts and "2.0" in texts
                assert any(r["text"] == "停顿" and r["color"] == [132, 166, 224, 255] for r in records)
            elif state == "paused":
                assert "已暂停" in texts and "4.0" in texts
            elif state == "done":
                assert "练习完成" in texts and "4 轮 · 01:16" in texts
        finally:
            dlg.close()


# ----------------------------------------------------------------------
# 4. 扩散环/轨道环、光晕、进度弧与阶段点的绘制记录保留
# ----------------------------------------------------------------------
def test_orbit_rings_halo_progress_arc_and_stage_dots_draw_records_preserved(qapp, isolated_manager):
    # 经代码核对：本窗口无独立粒子系统/粒子更新器；动态视觉由轨道环+刻度、径向光晕、
    # 呼吸球本体、阶段进度弧与阶段指示点组成。以下按实际实现逐项校验绘制记录。
    for state in ("idle", "inhale", "hold_in", "exhale", "hold_out", "paused", "done"):
        dlg = _make_dialog(state)
        try:
            layer_sha, ops, records = _orb_trace(dlg)
            assert layer_sha == _ORB_LAYERS[state], f"{state} orb 图层与改造前不一致"
            assert ops == _ORB_OPS[state], f"{state} 绘制调用记录变化: {ops}"
            # 外圈轨道环 2 个 + 径向光晕 1 个 + 呼吸球主体/内环 2 个 + 阶段点 (3 或 4 个)
            expected_dots = len(brd.TECHNIQUES[1 if state == "hold_out" else 0].phases)
            assert ops["drawEllipse"] == 2 + 1 + 2 + expected_dots
            assert ops["drawLine"] == 48               # 48 根外圈刻度
            # 进度弧：仅 running/paused 有 1 条阶段进度弧；内侧高光弧始终保留 1 条
            assert ops["drawArc"] == (2 if state in ("inhale", "hold_in", "exhale", "paused", "hold_out") else 1)
            assert len(records) == ops["drawText"]

            metrics = _orb_metrics(dlg)
            assert metrics["ring_r"] == 116.0
            assert metrics["halo_r"] == pytest.approx(metrics["orb_r"] + 24.0, abs=1e-4)
            assert metrics["orb_r"] == pytest.approx(62.0 + 38.0 * metrics["scale"], abs=1e-4)
        finally:
            dlg.close()

    # 悬停容器状态不影响 orb 图层绘制记录
    for hover_state, base_state in (("hover_tab", "idle"), ("hover_primary", "inhale")):
        dlg = _make_dialog(hover_state)
        try:
            layer_sha, ops, _ = _orb_trace(dlg)
            assert layer_sha == _ORB_LAYERS[base_state]
            assert ops == _ORB_OPS[base_state]
        finally:
            dlg.close()


# ----------------------------------------------------------------------
# 5. 动画图层不读取 Token、不随主题变化
# ----------------------------------------------------------------------
def test_orb_layer_is_theme_independent_and_not_tokenized(qapp, isolated_manager, monkeypatch):
    configs = {
        "glass": AuxAppearanceConfig(style="glass"),
        "dark": AuxAppearanceConfig(style="dark"),
        "light": AuxAppearanceConfig(style="light"),
        "custom": AuxAppearanceConfig(
            style="custom", bg_color="#4A3B66", bg_opacity=90,
            border_color="#9E8CC7", border_opacity=55,
        ),
    }
    calls = _spy_panels(monkeypatch)
    for style, cfg in configs.items():
        isolated_manager.preview(cfg)
        for state in ("idle", "inhale", "hold_in", "exhale", "hold_out", "paused", "done"):
            calls.clear()
            dlg = _make_dialog(state)
            try:
                layer_sha, ops, _ = _orb_trace(dlg)
                assert calls == [], f"{style}/{state} 动画绘制中不应调用容器 Token"
                assert layer_sha == _ORB_LAYERS[state], f"{style}/{state} 动画图层被主题改写"
                assert ops == _ORB_OPS[state]
            finally:
                dlg.close()


# ----------------------------------------------------------------------
# 6. 呼吸状态机流转与定时器保持不变
# ----------------------------------------------------------------------
def test_breathing_state_flow_preserved(qapp, isolated_manager):
    dlg = _make_dialog("idle")
    try:
        frames = []
        dlg._timer.stop()
        dlg._status = ""
        dlg.toggle_primary()
        s = dlg
        frames.append((s.state, s.technique.key, s._phase_i, s.phase.kind,
                       round(float(s._phase_remain), 4), s.rounds_done,
                       round(float(s.total_elapsed), 4), round(float(s.phase_progress()), 6)))
        # 第一帧（呼 toggle_primary 之前）由 idle 快照补入
        frames.insert(0, ("idle", "478", 0, "inhale", 4.0, 0, 0.0, 0.0))
        for dt in (2.0, 2.0, 3.5, 3.5, 4.0, 4.0, 19.0):
            dlg._advance(dt)
            frames.append((s.state, s.technique.key, s._phase_i, s.phase.kind,
                           round(float(s._phase_remain), 4), s.rounds_done,
                           round(float(s.total_elapsed), 4), round(float(s.phase_progress()), 6)))
        assert frames == _FLOW_FRAMES
        assert dlg._timer.interval() == 50
    finally:
        dlg.close()


# ----------------------------------------------------------------------
# 7. 四种主题窗口渲染、浅色可读性与自定义色响应
# ----------------------------------------------------------------------
def test_breathing_four_themes_render_distinct_and_containers_readable(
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
    render_states = ("idle", "inhale", "hold_in", "exhale", "hold_out", "done", "hover_tab")
    digests: dict[str, dict[str, str]] = {state: {} for state in render_states}
    images: dict[str, QImage] = {}

    for style, cfg in configs.items():
        isolated_manager.preview(cfg)
        for state in render_states:
            calls.clear()
            dlg = _make_dialog(state)
            try:
                with patch.object(brd.time, "monotonic", return_value=FIXED_NOW):
                    img = _render(dlg, brd.MW, brd.MH)
                digests[state][style] = _digest(img)
                assert len(calls) == 8
                assert all(c["role"] == "card" for c in calls)
                assert all(c["tokens"] is not None and c["tokens"].style == style for c in calls)
                assert dlg.windowOpacity() == pytest.approx(1.0)
                if state == "idle":
                    images[style] = img
            finally:
                dlg.close()

    for state in render_states:
        assert len(set(digests[state].values())) == 4, f"{state} 四主题渲染未区分: {digests[state]}"

    # 默认玻璃：外层标题栏与底部边缘与改造前一致；容器变为统一灰蓝磨砂，选中 Tab 仍亮于未选中
    glass = images["glass"]
    assert tuple(glass.pixelColor(300, 28).getRgb()) == (40, 52, 68, 230)
    assert tuple(glass.pixelColor(310, 664).getRgb()) == (25, 34, 49, 231)
    tab_sel = tuple(glass.pixelColor(200, 110).getRgb())
    tab_unsel = tuple(glass.pixelColor(393, 110).getRgb())
    stat_bg = tuple(glass.pixelColor(290, 500).getRgb())
    info_bg = tuple(glass.pixelColor(560, 590).getRgb())
    assert _luma(tab_sel) > _luma(tab_unsel) + 4.0
    assert tab_sel[2] > tab_sel[0] and tab_unsel[2] > tab_unsel[0]   # 保持灰蓝倾向
    assert stat_bg[2] > stat_bg[0] and info_bg[2] > info_bg[0]
    # 不再是最初的高饱和深蓝渐变底板（蓝红差明显收敛）
    assert stat_bg[2] - stat_bg[0] < 30
    assert info_bg[2] - info_bg[0] < 30

    # 悬停 Tab 使用统一 hover，透明底板相对普通未选中 Tab 变亮
    hover_dlg = _make_dialog("hover_tab")
    try:
        with patch.object(brd.time, "monotonic", return_value=FIXED_NOW):
            hover_img = _render(hover_dlg, brd.MW, brd.MH)
        hover_tab1 = tuple(hover_img.pixelColor(393, 110).getRgb())
        idle_tab1 = tuple(images["glass"].pixelColor(393, 110).getRgb())
        assert _luma(hover_tab1) > _luma(idle_tab1) + 3.0
    finally:
        hover_dlg.close()

    # 浅色主题：内部容器仍为深色可读底板
    light = images["light"]
    for x, y in ((200, 110), (393, 110), (290, 500), (560, 590)):
        assert _luma(tuple(light.pixelColor(x, y).getRgb())) < 120.0, f"浅色主题 ({x},{y}) 底板过亮"

    # 自定义紫色主题：容器底板响应自定义底色，保留蓝紫倾向
    custom = images["custom"]
    for x, y in ((200, 110), (393, 110), (290, 500), (560, 590)):
        px = custom.pixelColor(x, y)
        assert px.blue() > px.green() and px.red() > px.green(), f"自定义色 ({x},{y}) 未响应: {px.getRgb()}"


# ----------------------------------------------------------------------
# 8. preview / commit / cancel 回滚 + 新窗口继承 + windowOpacity 1.0
# ----------------------------------------------------------------------
def test_breathing_theme_preview_commit_cancel_and_inherit(qapp, isolated_manager):
    dlg = _make_dialog("idle")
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
    _configure(dlg, "idle")
    try:
        glass = _render_breathing(dlg)
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # 预览深色：已打开的窗口实时重绘，摘要变化；windowOpacity 保持 1.0
        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="dark"))
        qapp.processEvents()
        assert counter.count > 0, "主题变化应触发已打开的 BreathingRelaxDialog 重绘"
        dark = _render_breathing(dlg)
        assert dark != glass
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # 提交深色：保留新主题
        isolated_manager.commit()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        assert _render_breathing(dlg) == dark
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # 新窗口继承当前活动主题
        new_dlg = _make_dialog("idle")
        assert _render_breathing(new_dlg) == dark
        assert new_dlg.windowOpacity() == pytest.approx(1.0)
        new_dlg.close()

        # 预览浅色：实时刷新；cancel_preview 回滚到已提交的深色
        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="light"))
        qapp.processEvents()
        assert counter.count > 0
        light = _render_breathing(dlg)
        assert light != dark
        assert dlg.windowOpacity() == pytest.approx(1.0)
        isolated_manager.cancel_preview()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        assert isolated_manager.config.style == "dark"
        assert _render_breathing(dlg) == dark
        assert dlg.windowOpacity() == pytest.approx(1.0)
    finally:
        dlg._timer.stop()
        dlg.hide()
        dlg.close()