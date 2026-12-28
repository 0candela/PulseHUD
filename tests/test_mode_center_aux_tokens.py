"""ModeCenterDialog 内部底板接入 AuxVisualTokens 的回归测试。

覆盖：
  · Hero / Stage / 统计面板 / 任务卡片 / 图例 / 参数行 / 曲线背景均走统一绘制入口与角色 Token；
  · 改造前后命中热区完全一致；
  · 主题预览触发已打开窗口实时刷新，取消预览恢复进入前外观；
  · 新窗口自动继承当前主题；
  · 玻璃 / 深色 / 浅色 / 自定义四种主题均生效，浅色主题下曲线画布保持深色可读。
"""

from __future__ import annotations

import hashlib
import os
from collections import Counter
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QByteArray, QBuffer, QEvent, QIODevice, QObject, QPoint, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.features.store import FeatureStore  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import AuxThemeManager, set_active_manager  # noqa: E402
from heartwidget.ui.dialogs import mode_center_dialog as mcd  # noqa: E402
from heartwidget.ui.dialogs.mode_center_dialog import (  # noqa: E402
    MH,
    MW,
    ModeCenterDialog,
    _HERO_RECT,
    _STAGE_RECT,
    legend_rect,
    stat_panel_rect,
    task_param_widgets,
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


def _make_dialog() -> ModeCenterDialog:
    dlg = ModeCenterDialog(None, store=FeatureStore(None), runtime=None, initial_fid=12)
    dlg._clock = lambda: 0.0
    dlg._t0 = 0.0
    return dlg


def _render(dlg: ModeCenterDialog) -> QImage:
    img = QImage(int(MW), int(MH), QImage.Format_ARGB32_Premultiplied)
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


def _hit_fingerprint(dlg: ModeCenterDialog, step: int = 4) -> tuple[str, dict[str, int]]:
    labels: dict[str, int] = {}
    h = hashlib.sha256()
    for y in range(0, int(MH), step):
        for x in range(0, int(MW), step):
            key = dlg._hit_at(QPointF(float(x), float(y)))
            if key:
                labels[key] = labels.get(key, 0) + 1
                h.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        h.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return h.hexdigest(), labels


# ----------------------------------------------------------------------
# 1. 内部底板统一接入 Token 角色
# ----------------------------------------------------------------------
def test_mode_center_internal_surfaces_use_unified_token_roles(qapp, isolated_manager, monkeypatch):
    orig = mcd.draw_aux_panel
    calls: list[tuple[str, QRectF, bool, object]] = []

    def spy(p, rect, **kw):
        calls.append((str(kw.get("role", "card")), QRectF(rect), bool(kw.get("hover", False)),
                      kw.get("tokens")))
        return orig(p, rect, **kw)

    monkeypatch.setattr(mcd, "draw_aux_panel", spy)
    dlg = _make_dialog()
    _render(dlg)

    roles = Counter(role for role, _r, _hot, _tok in calls)
    # panel: Hero + 3 统计面板；canvas: Stage + 2 曲线画布；
    # card: 8 任务卡片 + 1 图例；muted: 10 个参数行。
    assert roles == {"panel": 4, "canvas": 3, "card": 9, "muted": 10}
    assert all(tok is not None and tok.style == "glass" for _role, _r, _hot, tok in calls)

    def has(role: str, rect: QRectF, *, hot: bool | None = None) -> bool:
        for r_role, r_rect, r_hot, _tok in calls:
            if r_role == role and _same_rect(r_rect, rect) and (hot is None or r_hot is hot):
                return True
        return False

    # Hero、Stage、三块统计面板
    assert has("panel", _HERO_RECT)
    assert has("canvas", _STAGE_RECT)
    for i in range(3):
        assert has("panel", stat_panel_rect(i))

    # 任务卡片、图例、参数行
    for card in dlg._cards:
        assert has("card", card.rect)
        for i in range(len(card.params)):
            row = task_param_widgets(card.rect, i)[0]
            assert has("muted", row)
    assert has("card", legend_rect())

    # 两条 2D 曲线画布（专注度 / 心率）
    r0 = stat_panel_rect(0)
    r1 = stat_panel_rect(1)
    plot0 = QRectF(r0.x() + 14.0, r0.y() + 164.0, r0.width() - 28.0, 52.0)
    plot1 = QRectF(r1.x() + 14.0, r1.y() + 155.0, r1.width() - 28.0, 63.0)
    assert has("canvas", plot0)
    assert has("canvas", plot1)

    # 悬停任务卡时走统一 hover 态（不改变卡片几何）
    calls.clear()
    dlg._hot_key = "param:14:min_hold_s:+"
    _render(dlg)
    card14 = next(c for c in dlg._cards if c.fid == 14)
    assert has("card", card14.rect, hot=True)
    dlg.close()


# ----------------------------------------------------------------------
# 2. 命中热区与改造前完全一致
# ----------------------------------------------------------------------
def test_mode_center_hit_map_unchanged(qapp):
    dlg = _make_dialog()
    dlg._refresh_live()
    digest, labels = _hit_fingerprint(dlg)
    # 与第二阶段改造前基线脚本 capture_mode_center_baseline.py 生成的热区指纹一致
    assert digest == "f2ef1886291b9d0c5a43873f2beaced7a1b4bbba9c47e6972675106ccb3c0566"
    assert "param:14:min_hold_s:+" in labels
    assert "act:game_session" in labels
    assert "seg:work" in labels
    assert "settings" in labels and "save" in labels
    dlg.close()


# ----------------------------------------------------------------------
# 3. 主题预览实时刷新 + 取消回滚
# ----------------------------------------------------------------------
def test_mode_center_preview_refresh_and_cancel_rollback(qapp, isolated_manager):
    dlg = _make_dialog()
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
        glass = _digest(_render(dlg))
        assert dlg.windowOpacity() == pytest.approx(1.0)

        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="dark"))
        qapp.processEvents()
        assert counter.count > 0, "主题变化应触发已打开的 ModeCenterDialog 重绘"
        dark = _digest(_render(dlg))
        assert dark != glass
        assert dlg.windowOpacity() == pytest.approx(1.0)

        isolated_manager.cancel_preview()
        qapp.processEvents()
        restored = _digest(_render(dlg))
        assert restored == glass
    finally:
        dlg.hide()
        dlg.close()


# ----------------------------------------------------------------------
# 4. 新窗口继承当前主题
# ----------------------------------------------------------------------
def test_mode_center_new_window_inherits_current_theme(qapp, isolated_manager):
    existing = _make_dialog()
    isolated_manager.register_window(existing)
    glass = _digest(_render(existing))

    custom_cfg = AuxAppearanceConfig(
        style="custom", bg_color="#4A3B66", bg_opacity=90,
        border_color="#9E8CC7", border_opacity=55,
    )
    isolated_manager.preview(custom_cfg)
    qapp.processEvents()
    existing_custom = _digest(_render(existing))
    assert existing_custom != glass

    new_dlg = _make_dialog()
    new_custom = _digest(_render(new_dlg))
    assert new_custom != glass
    assert new_custom == existing_custom

    new_dlg.close()
    existing.close()


# ----------------------------------------------------------------------
# 5. 四主题渲染与浅色主题曲线画布可读性
# ----------------------------------------------------------------------
def test_mode_center_four_themes_render_distinct_and_light_canvas_readable(qapp, isolated_manager):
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
        dlg = _make_dialog()
        img = _render(dlg)
        digests[style] = _digest(img)
        if style == "light":
            light_img = img
        dlg.close()

    assert len(set(digests.values())) == 4

    assert light_img is not None
    r0 = stat_panel_rect(0)
    plot0 = QRectF(r0.x() + 14.0, r0.y() + 164.0, r0.width() - 28.0, 52.0)
    px = light_img.pixelColor(int(plot0.x() + 8), int(plot0.y() + 8))
    luma = 0.2126 * px.red() + 0.7152 * px.green() + 0.0722 * px.blue()
    assert luma < 120.0, f"浅色主题下曲线画布应保持深色可读，实际亮度 {luma:.1f}"