"""WorldTreeCoreDialog 普通容器接入 AuxVisualTokens 的专项回归测试（第四阶段 F）。

覆盖：
  · 窗口尺寸、布局常量、55ms 定时器、命中热区指纹与改造前一致；
  · 3 张统计卡通过现有 draw_aux_panel() + current_tokens() 使用 card Token，
    页脚中性分隔线使用 _line_color(tk, 70) 与 tk.alpha_for() 联动；无第二套 Token；
  · Hero 树形区域继续完全由 WorldTreeConfig / style_spec 驱动，
    spec.accent / spec.bg_top / spec.core / spec.particle / spec.leaf 等原值保留，
    不调用 draw_aux_panel() / current_tokens()，不受 Aux 主题影响；
  · 四种树样式画面互不相同，树形绘制层与改造前逐像素一致，动画时间参数不变；
  · 统计卡保留树样式数值颜色、标签文案、字号、矩形布局；
  · 四种辅助窗口主题渲染、关键像素、preview 实时刷新、commit 保留、cancel 恢复、
    新建窗口继承当前主题、windowOpacity() 始终 1.0；
  · 关键业务/配置状态、hover 状态、样式回调、定时器与关闭行为保持不变。
"""

from __future__ import annotations

import hashlib
import inspect
import json
import os
from collections import Counter
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import (  # noqa: E402
    QBuffer, QByteArray, QEvent, QIODevice, QObject, QPoint, QPointF, QRectF, Qt,
)
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.config.world_tree import WORLD_TREE_STYLE_ORDER, WorldTreeConfig, style_spec  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import AuxThemeManager, set_active_manager  # noqa: E402
from heartwidget.ui.dialogs import world_tree_core_dialog as wcd  # noqa: E402
from heartwidget.ui.dialogs.world_tree_core_dialog import WorldTreeCoreDialog  # noqa: E402

FIXED_NOW = 1000.0
FIXED_T = 12.5
STATES = (
    "silver", "ice", "gold", "crimson", "silver_min", "gold_max",
    "hover_style", "hover_close", "hover_settings",
)
_STATE_CONFIG = {
    "silver": dict(style="silver", particle_density=70, depth_3d=65, anim_speed=100),
    "ice": dict(style="ice", particle_density=33, depth_3d=44, anim_speed=120),
    "gold": dict(style="gold", particle_density=85, depth_3d=72, anim_speed=90),
    "crimson": dict(style="crimson", particle_density=12, depth_3d=34, anim_speed=150),
    "silver_min": dict(style="silver", particle_density=0, depth_3d=0, anim_speed=50),
    "gold_max": dict(style="gold", particle_density=100, depth_3d=100, anim_speed=200),
    "hover_style": dict(style="silver", particle_density=70, depth_3d=65, anim_speed=100),
    "hover_close": dict(style="silver", particle_density=70, depth_3d=65, anim_speed=100),
    "hover_settings": dict(style="silver", particle_density=70, depth_3d=65, anim_speed=100),
}
_HOT_KEY = {"hover_style": "style", "hover_close": "close", "hover_settings": "settings"}

# 改造前基线（step=4）记录的命中热区指纹
_HIT_SHA = "7f54cf6337b0c24b94e92dc817f15d19a45533a0ca1f62cbd098d5910241a439"
_HIT_LABELS = {"drag": 1153, "settings": 56, "close": 208, "style": 312}

# 改造前布局常量（QRectF: x, y, w, h）
_LAYOUT_RECTS = {
    "close": (414.0, 16.0, 28.0, 28.0),
    "settings": (378.0, 16.0, 28.0, 28.0),
    "hero": (26.0, 66.0, 408.0, 190.0),
    "style_button": (26.0, 382.0, 154.0, 32.0),
    "close_button": (358.0, 382.0, 76.0, 32.0),
}
_STAT_RECTS = (
    (26.0, 272.0, 130.667, 66.0),
    (164.667, 272.0, 130.667, 66.0),
    (303.333, 272.0, 130.667, 66.0),
)

# 改造前 Hero 绘制层（固定 t=12.5，透明画布仅 _paint_hero）SHA-256
_HERO_LAYER_SHA = {
    "silver": "4777b9adf23fa3f5acf10b82a846783a58b8c96c432e80920ab59b7b35fda373",
    "ice": "feb652a8c9c8d2356db7f55312b619416f96e14405250da08daf709024e0ef12",
    "gold": "1dd833965b288cec0d616f4b5955c7ac6e3942d4734d7a69fc1589a48197e3f3",
    "crimson": "0d5bc8b29e1922d74a9de28355217282be9738015dd07542bd81468f0f2eaf1b",
}
_HERO_OPS = {"drawArc": 8, "drawEllipse": 66, "drawLine": 7, "drawPath": 1, "drawText": 2}
_PARTICLE_SHA = "b0d6f6ba3e1536123848c9208c9b7f67190f30bbb443d6d4166f33565e49bb56"

# 四种树样式的 spec 关键字段原值（不得被 Aux Token 覆盖）
_SPEC_FIELDS = {
    "silver": {
        "accent": (150, 232, 255), "bg_top": (5, 11, 22), "core": (226, 250, 255),
        "particle": (176, 234, 255), "leaf": (224, 242, 255),
    },
    "ice": {
        "accent": (92, 222, 255), "bg_top": (3, 14, 28), "core": (220, 252, 255),
        "particle": (132, 238, 255), "leaf": (182, 242, 255),
    },
    "gold": {
        "accent": (255, 206, 112), "bg_top": (12, 10, 7), "core": (255, 240, 194),
        "particle": (255, 212, 122), "leaf": (255, 226, 154),
    },
    "crimson": {
        "accent": (255, 78, 96), "bg_top": (16, 4, 8), "core": (255, 190, 180),
        "particle": (255, 92, 104), "leaf": (255, 122, 128),
    },
}

# 改造后默认（隔离环境）整窗基线 SHA-256
_GLASS_AFTER = {
    "silver": "5435194aa62f607a189fe86eb41a29745aa71a114fb92f32bc7e100473ae8c41",
    "ice": "d0a79648405b48625d54b906f0d10e4cf2f29ad369c913775e1bba0935828f5a",
    "gold": "ceabb1cb2e4f3b90a63893c0a178bb5463549f2b4dd2e873836f9874b373b390",
    "crimson": "ac92456260c3becaaddd5ebd15a8e4c3963a772f5df6737e1f8d4c76aa6cae5d",
    "silver_min": "1a5baadee5e61d31eb93e1931685942bf9efe35bf4f8736e897b03e647bf67aa",
    "gold_max": "871d0c2d774adbe2955fb7004d11da278a7e98802bed9acbd00798a79dfb9bbf",
    "hover_style": "d7b5fb2db387153b1a73d1feddc53cb451de293cb311e94530d028cdb0eb01e6",
    "hover_close": "e7db24db71a3e7b070c720ed66d561d84b34d4a8fb549708a2fc3a579146ca5d",
    "hover_settings": "55c2c9d41c8c69d70abfec4016cdf09f49e40805abfcd8b52412ac90de3ed0df",
}
_THEME_SILVER_AFTER = {
    "glass": _GLASS_AFTER["silver"],
    "dark": "27f01925b3040829019dfb0c383e316e547fdedf5362db6cba6b4bd1102e750d",
    "light": "8c8c20884406fe2509526b92382ce09261d0f20b8c07fabcbc6944f5a8bbf94d",
    "custom": "2fade0cbc5ba53e4f62b4221f28d18cb52487c92c2f7ae0950efeb0f698fe506",
}
_THEME_CONFIGS = {
    "glass": AuxAppearanceConfig(style="glass"),
    "dark": AuxAppearanceConfig(style="dark"),
    "light": AuxAppearanceConfig(style="light"),
    "custom": AuxAppearanceConfig(
        style="custom", bg_color="#4A3B66", bg_opacity=90,
        border_color="#9E8CC7", border_opacity=55,
    ),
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
# 对话框构造 / 渲染 / 摘要
# ----------------------------------------------------------------------
def _make_dialog(state: str = "silver", *, on_open_style=None) -> WorldTreeCoreDialog:
    dlg = WorldTreeCoreDialog(
        None, WorldTreeConfig(**_STATE_CONFIG[state]),
        on_open_style=on_open_style if on_open_style is not None else (lambda: None),
    )
    dlg._t0 = FIXED_NOW - FIXED_T
    dlg._hot_key = _HOT_KEY.get(state, "")
    dlg.update()
    return dlg


def _digest_img(img: QImage) -> str:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return hashlib.sha256(bytes(ba)).hexdigest()


def _render_img(dlg: WorldTreeCoreDialog) -> QImage:
    img = QImage(int(wcd.CW), int(wcd.CH), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    dlg.render(p, QPoint(0, 0))
    p.end()
    return img


def _render_fixed(dlg: WorldTreeCoreDialog) -> tuple[QImage, str]:
    with patch.object(wcd.time, "monotonic", return_value=FIXED_NOW):
        img = _render_img(dlg)
    return img, _digest_img(img)


def _px(img: QImage, x: int, y: int) -> tuple[int, int, int, int]:
    return tuple(img.pixelColor(x, y).getRgb())


def _luma(px_rgba: tuple[int, int, int, int]) -> float:
    return 0.2126 * px_rgba[0] + 0.7152 * px_rgba[1] + 0.0722 * px_rgba[2]


def _rect_close(a: QRectF, b: tuple[float, float, float, float], tol: float = 0.01) -> bool:
    x, y, w, h = b
    return (abs(a.x() - x) <= tol and abs(a.y() - y) <= tol
            and abs(a.width() - w) <= tol and abs(a.height() - h) <= tol)


# ----------------------------------------------------------------------
# 绘制调用 / 文本 / Hero 图层记录
# ----------------------------------------------------------------------
def _spy_panels(monkeypatch) -> list[dict]:
    orig = wcd.draw_aux_panel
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

    monkeypatch.setattr(wcd, "draw_aux_panel", spy)
    return calls


def _spy_current_tokens(monkeypatch) -> list[object]:
    orig = wcd.current_tokens
    calls: list[object] = []

    def spy():
        tk = orig()
        calls.append(tk)
        return tk

    monkeypatch.setattr(wcd, "current_tokens", spy)
    return calls


def _find(calls: list[dict], rect: QRectF) -> dict | None:
    for c in calls:
        if _rect_close(c["rect"], (rect.x(), rect.y(), rect.width(), rect.height())):
            return c
    return None


def _trace_texts(dlg: WorldTreeCoreDialog, method_name: str) -> list[dict]:
    img = QImage(int(wcd.CW), int(wcd.CH), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    records: list[dict] = []
    orig = wcd.draw_text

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

    wcd.draw_text = spy
    try:
        getattr(dlg, method_name)(painter)
    finally:
        wcd.draw_text = orig
        painter.end()
    return records


class _HeroTracePainter:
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


def _hero_trace(dlg: WorldTreeCoreDialog, *, t: float = FIXED_T) -> dict:
    """仅渲染 _paint_hero 到透明画布，返回图层摘要、绘制次数与文字记录。"""
    dlg._t0 = FIXED_NOW - t
    img = QImage(int(wcd.CW), int(wcd.CH), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    painter.setRenderHints(
        QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True
    )
    proxy = _HeroTracePainter(painter)
    texts: list[dict] = []
    orig = wcd.draw_text

    def spy(p, rect, text, px_size, color, **kw):
        texts.append({
            "text": str(text),
            "rect": [round(float(rect.x()), 3), round(float(rect.y()), 3),
                     round(float(rect.width()), 3), round(float(rect.height()), 3)],
            "px": px_size,
            "color": list(color.getRgb()) if isinstance(color, QColor) else None,
            "bold": bool(kw.get("bold", False)),
        })
        return orig(p, rect, text, px_size, color, **kw)

    wcd.draw_text = spy
    try:
        with patch.object(wcd.time, "monotonic", return_value=FIXED_NOW):
            dlg._paint_hero(proxy)
    finally:
        wcd.draw_text = orig
        painter.end()
    return {"sha256": _digest_img(img), "ops": dict(sorted(proxy.ops.items())), "texts": texts}


class _LineTracePainter:
    def __init__(self, painter: QPainter) -> None:
        self._p = painter
        self.lines: list[dict] = []

    def __getattr__(self, name):
        return getattr(self._p, name)

    def drawLine(self, *args, **kwargs):  # noqa: N802
        color = list(self._p.pen().color().getRgb())
        if len(args) >= 2 and isinstance(args[0], QPointF) and isinstance(args[1], QPointF):
            self.lines.append({
                "color": color,
                "p1": [round(args[0].x(), 3), round(args[0].y(), 3)],
                "p2": [round(args[1].x(), 3), round(args[1].y(), 3)],
            })
        return self._p.drawLine(*args, **kwargs)


def _trace_footer_lines(dlg: WorldTreeCoreDialog) -> list[dict]:
    img = QImage(int(wcd.CW), int(wcd.CH), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    proxy = _LineTracePainter(painter)
    try:
        dlg._paint_footer(proxy)
    finally:
        painter.end()
    return proxy.lines


def _hit_fingerprint(dlg: WorldTreeCoreDialog, w: float, h: float, step: int = 4) -> tuple[str, dict[str, int]]:
    labels: dict[str, int] = {}
    hsh = hashlib.sha256()
    for y in range(0, int(h), step):
        for x in range(0, int(w), step):
            pos = QPointF(float(x), float(y))
            key = dlg._hit_at(pos)
            if not key and dlg._is_draggable(pos):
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
    dlg = _make_dialog("silver")
    try:
        assert dlg.windowTitle() == "世界树核心"
        assert (dlg.width(), dlg.height()) == (460, 432)
        assert (dlg.minimumWidth(), dlg.minimumHeight()) == (460, 432)
        assert (dlg.maximumWidth(), dlg.maximumHeight()) == (460, 432)
        assert (wcd.CW, wcd.CH) == (460.0, 432.0)
        assert dlg._timer.interval() == 55

        rects = {
            "close": wcd.close_rect(),
            "settings": wcd.settings_rect(),
            "hero": wcd.hero_rect(),
            "style_button": wcd.style_button_rect(),
            "close_button": wcd.close_button_rect(),
        }
        for name, expected in _LAYOUT_RECTS.items():
            assert _rect_close(rects[name], expected), f"WorldTreeCore {name} 布局变化"
        for i, expected in enumerate(_STAT_RECTS):
            assert _rect_close(wcd.stat_rect(i), expected), f"stat[{i}] 布局变化"
        assert (wcd._STAT_Y, wcd._STAT_H, wcd._STAT_GAP) == (272.0, 66.0, 8.0)
        assert list(wcd._HERO_RECT.getRect()) == [26, 66, 408, 190]
        assert list(wcd._CLOSE_RECT.getRect()) == [414, 16, 28, 28]
        assert list(wcd._SETTINGS_RECT.getRect()) == [378, 16, 28, 28]
        assert list(wcd._STYLE_BTN_RECT.getRect()) == [26, 382, 154, 32]
        assert list(wcd._CLOSE_BTN_RECT.getRect()) == [358, 382, 76, 32]
        assert [item[0] for item in wcd._STATS] == ["当前树样式", "粒子密度", "3D 景深"]

        # 命中标签与拖拽区（与改造前一致）
        assert dlg._hit_at(wcd.close_rect().center()) == "close"
        assert dlg._hit_at(wcd.close_button_rect().center()) == "close"
        assert dlg._hit_at(wcd.settings_rect().center()) == "settings"
        assert dlg._hit_at(wcd.style_button_rect().center()) == "style"
        assert dlg._hit_at(QPointF(230.0, 200.0)) == ""
        assert dlg._is_draggable(QPointF(230.0, 28.0)) is True
        assert dlg._is_draggable(QPointF(230.0, 3.0)) is False
        assert dlg._is_draggable(wcd.close_rect().center()) is False
        assert dlg._is_draggable(wcd.settings_rect().center()) is False

        for state in STATES:
            d = _make_dialog(state)
            try:
                digest, labels = _hit_fingerprint(d, wcd.CW, wcd.CH)
                assert digest == _HIT_SHA, f"{state} 命中热区指纹变化"
                assert labels == _HIT_LABELS
            finally:
                d.close()

        # 定时器：showEvent 启动，hideEvent / closeEvent 停止
        dlg.show()
        qapp.processEvents()
        assert dlg._timer.isActive()
        dlg.hide()
        qapp.processEvents()
        assert not dlg._timer.isActive()
        dlg.show()
        qapp.processEvents()
        assert dlg._timer.isActive()
    finally:
        dlg.close()


# ----------------------------------------------------------------------
# 2. 统计卡与页脚分隔线使用现有 AuxVisualTokens
# ----------------------------------------------------------------------
def test_stats_cards_and_footer_separator_use_existing_aux_tokens(qapp, isolated_manager, monkeypatch):
    calls = _spy_panels(monkeypatch)
    ct_calls = _spy_current_tokens(monkeypatch)

    dlg = _make_dialog("silver")
    try:
        _, digest = _render_fixed(dlg)
        assert digest == _GLASS_AFTER["silver"]
        # 仅 3 张统计卡调用 draw_aux_panel()；Hero / 标题 / 按钮 / 页脚分隔线均不调用
        assert len(calls) == 3
        # _paint_stats() 与 _paint_footer() 各取一次 current_tokens()
        assert len(ct_calls) == 2
        assert all(tk is not None and tk.style == "glass" for tk in ct_calls)
        for i in range(3):
            c = _find(calls, wcd.stat_rect(i))
            assert c is not None, f"stat card {i} 未使用 draw_aux_panel"
            assert c["role"] == "card"
            assert c["glow"] is True
            assert c["accent"] == [150, 232, 255, 255]  # spec.accent(银白全息) 语义强调
            assert c["tokens"] is not None and c["tokens"].style == "glass"
            assert not c["selected"] and not c["hover"] and not c["disabled"]

        # 四种树样式：统计卡始终 card，强调 Glow 随树样式 spec.accent 联动
        for style in WORLD_TREE_STYLE_ORDER:
            calls.clear()
            d = _make_dialog(style)
            try:
                _, _ = _render_fixed(d)
                assert len(calls) == 3
                expected_accent = list(QColor(*style_spec(style).accent).getRgb())
                for i in range(3):
                    c = _find(calls, wcd.stat_rect(i))
                    assert c is not None and c["role"] == "card" and c["glow"] is True
                    assert c["accent"] == expected_accent
            finally:
                d.close()

        # 页脚分隔线：取统一 border_strong 色相，Alpha 经 tk.alpha_for() 联动
        tk = isolated_manager.tokens
        line = wcd._line_color(tk, 70)
        assert line.getRgb()[:3] == QColor(tk.border_strong).getRgb()[:3]
        assert line.alpha() == tk.alpha_for(70) == 70
        lines = _trace_footer_lines(dlg)
        separator = [ln for ln in lines if ln["p1"] == [22.0, 372.0] and ln["p2"] == [438.0, 372.0]]
        assert len(separator) == 1
        assert separator[0]["color"] == list(line.getRgb())

        # 主题联动：浅色主题下 alpha_for() 与边框色相同步变化
        isolated_manager.preview(_THEME_CONFIGS["light"])
        tk_light = isolated_manager.tokens
        line_light = wcd._line_color(tk_light, 70)
        assert line_light.getRgb()[:3] == QColor(tk_light.border_strong).getRgb()[:3]
        assert line_light.alpha() == tk_light.alpha_for(70)
        assert tk_light.style == "light"
        isolated_manager.cancel_preview()

        # 旧式深蓝统计卡底板、切角路径与硬编码页脚线已从对应函数移除
        stats_src = inspect.getsource(wcd.WorldTreeCoreDialog._paint_stats)
        footer_src = inspect.getsource(wcd.WorldTreeCoreDialog._paint_footer)
        assert "draw_aux_panel" in stats_src and 'role="card"' in stats_src
        assert "current_tokens" in stats_src
        assert "chamfer_path" not in stats_src
        for legacy in ("rgb(8, 16, 34", "rgb(8, 16, 34, 132)"):
            assert legacy not in stats_src
        assert "draw_aux_panel" not in footer_src
        assert "_line_color(tk, 70)" in footer_src
        assert "rgb(120, 190, 245" not in footer_src
        # Hero 仍需要切角内容画布路径，公共导入不可删除
        assert "chamfer_path" in inspect.getsource(wcd.WorldTreeCoreDialog._paint_hero)
    finally:
        dlg.close()


# ----------------------------------------------------------------------
# 3. 统计卡文字保留树语义色、字号与布局
# ----------------------------------------------------------------------
def test_stats_texts_keep_spec_leaf_colors_and_layout(qapp, isolated_manager):
    expected = {
        "silver": ["银白全息", "70%", "65%"],
        "ice": ["冰蓝幻境", "33%", "44%"],
        "gold": ["暗金圣树", "85%", "72%"],
        "crimson": ["猩红侵蚀", "12%", "34%"],
    }
    for style, values in expected.items():
        dlg = _make_dialog(style)
        try:
            texts = _trace_texts(dlg, "_paint_stats")
            assert len(texts) == 8  # 3 组统计文字 + 下方 2 行原有说明文字
            spec = style_spec(style)
            for i in range(3):
                label, value = texts[i * 2], texts[i * 2 + 1]
                x = round(wcd.stat_rect(i).left() + 12.0, 3)
                assert label["text"] == ("当前树样式", "粒子密度", "3D 景深")[i]
                assert label["rect"] == [x, 281.0, 106.667, 16.0]
                assert label["px"] == 8.6 and label["bold"] is False
                assert label["color"] == [138, 168, 204, 255]
                assert value["text"] == values[i]
                assert value["rect"] == [x, 303.0, 106.667, 24.0]
                assert value["px"] == 12.8 and value["bold"] is True
                assert value["color"] == [*spec.leaf, 255]
            # 下方说明文字不属于独立容器，原样保留（右侧文字仍随 spec.accent 联动）
            assert texts[6]["text"] == "核心已唤醒 · 世界树样式设置实时联动"
            assert texts[6]["rect"] == [26.0, 348.0, 408.0, 18.0]
            assert texts[6]["px"] == 9.2 and texts[6]["color"] == [158, 190, 224, 255]
            assert texts[7]["text"] == "INDEPENDENT // CORE"
            assert texts[7]["rect"] == [26.0, 348.0, 408.0, 18.0]
            assert texts[7]["px"] == 8.2 and texts[7]["color"] == [*spec.accent, 165]
        finally:
            dlg.close()

    # 配置边界状态：slider 极值文字直接反映 WorldTreeConfig
    for state, values in (
        ("silver_min", ["银白全息", "0%", "0%"]),
        ("gold_max", ["暗金圣树", "100%", "100%"]),
    ):
        dlg = _make_dialog(state)
        try:
            texts = _trace_texts(dlg, "_paint_stats")
            assert [texts[1]["text"], texts[3]["text"], texts[5]["text"]] == values
        finally:
            dlg.close()


# ----------------------------------------------------------------------
# 4. Hero 树形主题仍由 WorldTreeConfig / spec 驱动，绝不被 Aux Token 覆盖
# ----------------------------------------------------------------------
def test_hero_stays_tree_spec_driven_and_never_uses_aux_tokens(qapp, isolated_manager, monkeypatch):
    src = inspect.getsource(wcd.WorldTreeCoreDialog._paint_hero)
    for field in ("spec.accent", "spec.bg_top", "spec.bg_bottom", "spec.core",
                  "spec.particle", "spec.particle_alt", "spec.leaf"):
        assert field in src, f"Hero 树形绘制缺少 {field}"
    for banned in ("draw_aux_panel", "current_tokens", "AuxVisualTokens", "aux_theme"):
        assert banned not in src, f"Hero 不应引用 Aux Token: {banned}"

    # 四个关键 spec 字段（及 leaf）原值完整保留，且与 style_spec 一致
    for style, fields in _SPEC_FIELDS.items():
        spec = style_spec(style)
        for name, rgb_expected in fields.items():
            assert tuple(getattr(spec, name)) == rgb_expected, f"{style}.{name} 被改写"

    orig_panel = wcd.draw_aux_panel
    orig_ct = wcd.current_tokens
    forbidden: list[str] = []

    def panel_guard(*args, **kwargs):
        forbidden.append("draw_aux_panel")
        return orig_panel(*args, **kwargs)

    def ct_guard():
        forbidden.append("current_tokens")
        return orig_ct()

    monkeypatch.setattr(wcd, "draw_aux_panel", panel_guard)
    monkeypatch.setattr(wcd, "current_tokens", ct_guard)

    for theme, cfg in _THEME_CONFIGS.items():
        isolated_manager.preview(cfg)
        for style in WORLD_TREE_STYLE_ORDER:
            spec = style_spec(style)
            forbidden.clear()
            dlg = _make_dialog(style)
            try:
                trace = _hero_trace(dlg)
                assert forbidden == [], f"Hero 绘制调用了 Aux Token: {style}/{theme}/{forbidden}"
                assert trace["sha256"] == _HERO_LAYER_SHA[style], (
                    f"Hero 图层在 Aux 主题 {theme} / 树样式 {style} 下发生变化"
                )
                assert trace["ops"] == _HERO_OPS
                assert len(trace["texts"]) == 2
                top, bottom = trace["texts"]
                assert top["text"] == "CORE LINK // ONLINE"
                assert top["rect"] == [40.0, 76.0, 170.0, 14.0]
                assert top["px"] == 8.2 and top["bold"] is False
                assert top["color"] == [*spec.leaf, 196]
                assert bottom["text"] == "TAP ×5 // HIDDEN NODE"
                assert bottom["rect"] == [280.0, 232.0, 140.0, 14.0]
                assert bottom["px"] == 8.2 and bottom["bold"] is False
                assert bottom["color"] == [*spec.accent, 188]
            finally:
                dlg.close()
    isolated_manager.cancel_preview()


# ----------------------------------------------------------------------
# 5. 四种树样式画面差异 & 树形动画/粒子参数不变
# ----------------------------------------------------------------------
def test_four_tree_styles_visuals_and_animation_parameters_unchanged(qapp, isolated_manager):
    isolated_manager.preview(_THEME_CONFIGS["glass"])
    full_digests: dict[str, str] = {}
    hero_digests: dict[str, str] = {}
    core_pixels: dict[str, tuple[int, int, int, int]] = {}
    for style in WORLD_TREE_STYLE_ORDER:
        dlg = _make_dialog(style)
        try:
            img, digest = _render_fixed(dlg)
            full_digests[style] = digest
            assert digest == _GLASS_AFTER[style]
            hero_digests[style] = _hero_trace(dlg)["sha256"]
            core_pixels[style] = _px(img, 230, 163)
        finally:
            dlg.close()

    assert len(set(hero_digests.values())) == 4, "四种树样式 Hero 图层必须不同"
    assert hero_digests == _HERO_LAYER_SHA
    assert len(set(full_digests.values())) == 4, "四种树样式整窗画面必须不同"
    # 核心球中心颜色由 spec.core 主导，随树样式明显不同
    assert core_pixels["silver"] == (222, 246, 252, 255)
    assert core_pixels["ice"] == (215, 248, 252, 255)
    assert core_pixels["gold"] == (252, 237, 191, 255)
    assert core_pixels["crimson"] == (252, 186, 177, 255)

    # 粒子表（24 项）完整未改
    particles = [list(p) for p in wcd._PARTICLES]
    assert len(particles) == 24
    assert hashlib.sha256(
        json.dumps(particles, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest() == _PARTICLE_SHA

    # 树形动画时间函数保持原样：同一 t 完全一致，不同 t 发生动态变化
    dlg = _make_dialog("silver")
    try:
        a = _hero_trace(dlg, t=12.5)["sha256"]
        b = _hero_trace(dlg, t=12.5)["sha256"]
        c = _hero_trace(dlg, t=13.7)["sha256"]
        assert a == b == _HERO_LAYER_SHA["silver"]
        assert c != a, "Hero 树形动画应随时间动态变化"
        # 配置边界状态：Hero 图层仍只由树样式 spec 决定（silver_min / gold_max）
        d_min = _make_dialog("silver_min")
        d_max = _make_dialog("gold_max")
        try:
            assert _hero_trace(d_min)["sha256"] == _HERO_LAYER_SHA["silver"]
            assert _hero_trace(d_max)["sha256"] == _HERO_LAYER_SHA["gold"]
        finally:
            d_min.close()
            d_max.close()
    finally:
        dlg.close()


# ----------------------------------------------------------------------
# 6. 关键业务/配置状态、hover、回调与视觉输出
# ----------------------------------------------------------------------
def test_business_states_hover_and_visual_outputs_preserved(qapp, isolated_manager, monkeypatch):
    isolated_manager.preview(_THEME_CONFIGS["glass"])
    calls = _spy_panels(monkeypatch)
    expected_values = {
        "silver": ["银白全息", "70%", "65%"],
        "ice": ["冰蓝幻境", "33%", "44%"],
        "gold": ["暗金圣树", "85%", "72%"],
        "crimson": ["猩红侵蚀", "12%", "34%"],
        "silver_min": ["银白全息", "0%", "0%"],
        "gold_max": ["暗金圣树", "100%", "100%"],
        "hover_style": ["银白全息", "70%", "65%"],
        "hover_close": ["银白全息", "70%", "65%"],
        "hover_settings": ["银白全息", "70%", "65%"],
    }
    for state in STATES:
        calls.clear()
        dlg = _make_dialog(state)
        try:
            assert [fn(dlg.config) for _, fn in wcd._STATS] == expected_values[state]
            _, digest = _render_fixed(dlg)
            assert digest == _GLASS_AFTER[state], f"{state} 画面输出变化"
            assert len(calls) == 3
            assert all(c["role"] == "card" and c["tokens"].style == "glass" for c in calls)
            assert dlg.windowOpacity() == pytest.approx(1.0)
        finally:
            dlg.close()

    # 悬停状态在统计卡之外仅改变控件反馈：3 张卡仍为普通 card，无 selected/hover
    assert len({_GLASS_AFTER[s] for s in ("silver", "hover_style", "hover_close", "hover_settings")}) == 4
    dlg = _make_dialog("silver")
    try:
        assert _GLASS_AFTER["hover_style"] != _GLASS_AFTER["silver"]
        dlg.set_config(WorldTreeConfig(style="crimson", particle_density=12, depth_3d=34))
        assert dlg.config.style == "crimson"
        assert [fn(dlg.config) for _, fn in wcd._STATS] == ["猩红侵蚀", "12%", "34%"]
        # 配置对象是副本：外部修改不影响已设置配置
        src_cfg = WorldTreeConfig(style="gold")
        dlg.set_config(src_cfg)
        src_cfg.style = "ice"
        assert dlg.config.style == "gold"
    finally:
        dlg.close()


def test_style_settings_close_callbacks_and_timer_lifecycle_preserved(qapp, isolated_manager):
    from PySide6.QtTest import QTest

    opened: list[bool] = []
    dlg = WorldTreeCoreDialog(
        None, WorldTreeConfig(style="silver"),
        on_open_style=lambda: opened.append(True),
    )
    try:
        dlg.show()
        qapp.processEvents()
        assert dlg._timer.isActive()
        assert dlg._timer.interval() == 55
        img = dlg.grab().toImage()
        assert not img.isNull() and (img.width(), img.height()) == (460, 432)

        # 样式按钮与右上角设置图标均走原有回调
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, wcd.style_button_rect().center().toPoint())
        qapp.processEvents()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, wcd.settings_rect().center().toPoint())
        qapp.processEvents()
        assert opened == [True, True]

        # 离开事件清空 hover
        dlg._hot_key = "style"
        dlg.leaveEvent(QEvent(QEvent.Type.Leave))
        assert dlg._hot_key == ""
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # 右上角关闭按钮保持原有 close + 停止定时器行为
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, wcd.close_rect().center().toPoint())
        qapp.processEvents()
        assert not dlg.isVisible() and not dlg._timer.isActive()
    finally:
        dlg.close()

    # 底部关闭按钮 + Esc 关闭
    dlg2 = WorldTreeCoreDialog(None, WorldTreeConfig(style="ice"))
    try:
        dlg2.show()
        qapp.processEvents()
        assert dlg2._timer.isActive()
        QTest.mouseClick(dlg2, Qt.LeftButton, Qt.NoModifier, wcd.close_button_rect().center().toPoint())
        qapp.processEvents()
        assert not dlg2.isVisible() and not dlg2._timer.isActive()
    finally:
        dlg2.close()
    dlg3 = WorldTreeCoreDialog(None)
    try:
        dlg3.show()
        qapp.processEvents()
        QTest.keyClick(dlg3, Qt.Key_Escape)
        qapp.processEvents()
        assert not dlg3.isVisible() and not dlg3._timer.isActive()
    finally:
        dlg3.close()


# ----------------------------------------------------------------------
# 7. 四种辅助窗口主题渲染与关键像素
# ----------------------------------------------------------------------
def test_world_tree_four_aux_themes_render_and_containers_readable(
    qapp, isolated_manager, monkeypatch
):
    calls = _spy_panels(monkeypatch)
    digests: dict[str, dict[str, str]] = {theme: {} for theme in _THEME_CONFIGS}
    images: dict[tuple[str, str], QImage] = {}
    for theme, cfg in _THEME_CONFIGS.items():
        isolated_manager.preview(cfg)
        for style in WORLD_TREE_STYLE_ORDER:
            calls.clear()
            dlg = _make_dialog(style)
            try:
                img, digest = _render_fixed(dlg)
                digests[theme][style] = digest
                images[(theme, style)] = img
                assert len(calls) == 3
                assert all(c["role"] == "card" for c in calls)
                assert all(c["tokens"] is not None and c["tokens"].style == theme for c in calls)
                assert all(c["accent"] == list(QColor(*style_spec(style).accent).getRgb()) for c in calls)
                assert dlg.windowOpacity() == pytest.approx(1.0)
            finally:
                dlg.close()

    for style in WORLD_TREE_STYLE_ORDER:
        values = [digests[theme][style] for theme in _THEME_CONFIGS]
        assert len(set(values)) == 4, f"树样式 {style} 四种辅助主题未区分: {values}"
    assert digests["glass"]["silver"] == _THEME_SILVER_AFTER["glass"]
    assert digests["dark"]["silver"] == _THEME_SILVER_AFTER["dark"]
    assert digests["light"]["silver"] == _THEME_SILVER_AFTER["light"]
    assert digests["custom"]["silver"] == _THEME_SILVER_AFTER["custom"]

    # 默认玻璃关键像素：外层/页脚空白与 Hero 中心保持不变；3 张统计卡统一灰蓝磨砂
    glass = images[("glass", "silver")]
    assert _px(glass, 230, 28) == (40, 53, 70, 230)
    assert _px(glass, 230, 380) == (28, 38, 52, 230)
    assert _px(glass, 230, 420) == (26, 35, 50, 231)
    assert _px(glass, 38, 240) == (8, 14, 27, 253)      # Hero 背景未被 Aux 替换
    assert _px(glass, 230, 163) == (222, 246, 252, 255)  # Hero 核心球
    stat_px = [_px(glass, 145, 328), _px(glass, 284, 328), _px(glass, 422, 328)]
    assert stat_px == [(27, 37, 52, 232), (29, 38, 54, 232), (32, 40, 58, 233)]
    for px_old, px_new in zip(((18, 26, 43, 243), (18, 26, 44, 243), (19, 27, 46, 243)), stat_px):
        assert px_new != px_old
        assert _luma(px_new) > _luma(px_old), "统计卡应由旧深蓝底板变为更亮的灰蓝磨砂"
    # 页脚分隔线改用中性 border_strong 色相
    assert _px(glass, 230, 372) == (39, 50, 68, 233)

    # 深色主题
    dark = images[("dark", "silver")]
    assert _px(dark, 230, 28) == (40, 51, 67, 230)
    assert _px(dark, 38, 240) == (8, 14, 27, 253)
    assert _px(dark, 230, 163) == (222, 246, 252, 255)
    assert [_px(dark, x, 328) for x in (145, 284, 422)] == [(27, 37, 52, 232)] * 3
    assert _px(dark, 230, 372) == (39, 50, 68, 233)

    # 浅色主题：统计卡保持深色可读，Hero 中心不变
    light = images[("light", "silver")]
    assert _px(light, 230, 28) == (25, 35, 49, 243)
    assert _px(light, 38, 240) == (7, 14, 26, 254)
    assert _px(light, 230, 163) == (222, 246, 252, 255)
    light_stat = _px(light, 145, 328)
    assert light_stat == (20, 28, 42, 244)
    assert [_px(light, x, 328) for x in (145, 284, 422)] == [light_stat] * 3
    assert _luma(light_stat) < 80.0
    assert _px(light, 230, 372) == (31, 43, 58, 245)

    # 自定义紫色主题：统计卡响应自定义底色并保留树样式强调色
    custom = images[("custom", "silver")]
    assert _px(custom, 230, 28) == (82, 69, 113, 230)
    assert _px(custom, 230, 163) == (222, 246, 252, 255)
    custom_stat = _px(custom, 145, 328)
    assert custom_stat == (64, 52, 93, 232)
    assert [_px(custom, x, 328) for x in (145, 284, 422)] == [custom_stat] * 3
    assert custom_stat[2] > custom_stat[1] and custom_stat[0] > custom_stat[1]
    assert _px(custom, 230, 372) == (80, 69, 113, 233)

    # 四种树样式在每种主题下均保持各自 Hero 核心颜色（未被 Aux 主题同化）
    for theme in _THEME_CONFIGS:
        assert _px(images[(theme, "ice")], 230, 163) == (215, 248, 252, 255)
        assert _px(images[(theme, "gold")], 230, 163) == (252, 237, 191, 255)
        assert _px(images[(theme, "crimson")], 230, 163) == (252, 186, 177, 255)


# ----------------------------------------------------------------------
# 8. preview / commit / cancel + 新窗口继承 + windowOpacity 1.0
# ----------------------------------------------------------------------
def test_world_tree_theme_preview_commit_cancel_and_inherit(qapp, isolated_manager):
    dlg = _make_dialog("silver")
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
    dlg._t0 = FIXED_NOW - FIXED_T
    dlg.update()
    qapp.processEvents()
    try:
        _, glass = _render_fixed(dlg)
        assert glass == _THEME_SILVER_AFTER["glass"]
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # preview 深色：已打开窗口实时重绘，画面变化；windowOpacity 保持 1.0
        counter.count = 0
        isolated_manager.preview(_THEME_CONFIGS["dark"])
        qapp.processEvents()
        assert counter.count > 0, "主题变化应触发已打开的 WorldTreeCoreDialog 重绘"
        _, dark = _render_fixed(dlg)
        assert dark == _THEME_SILVER_AFTER["dark"]
        assert dark != glass
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # commit 深色：保留新主题
        isolated_manager.commit()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        _, after_commit = _render_fixed(dlg)
        assert after_commit == dark
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # 新窗口继承当前活动主题（深色）
        new_dlg = _make_dialog("silver")
        try:
            _, new_digest = _render_fixed(new_dlg)
            assert new_digest == dark
            assert new_dlg.windowOpacity() == pytest.approx(1.0)
        finally:
            new_dlg.close()

        # preview 浅色实时刷新；cancel_preview 回滚到已提交的深色
        counter.count = 0
        isolated_manager.preview(_THEME_CONFIGS["light"])
        qapp.processEvents()
        assert counter.count > 0
        _, light = _render_fixed(dlg)
        assert light == _THEME_SILVER_AFTER["light"]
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