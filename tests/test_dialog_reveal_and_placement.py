"""设置弹窗：拼装入场动画、右上角关闭按钮、子弹窗右侧定位回归测试。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QWidget  # noqa: E402

from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui.dialogs import settings_dialog as sd  # noqa: E402
from heartwidget.ui.dialogs.placement import beside_point, place_beside  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


class _DummyWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.cfg = BgCfg()

    def begin_preview(self, c):
        pass

    def set_preview_zone(self, i):
        pass

    def update_preview(self, c):
        pass

    def toggle_preview(self, b):
        pass

    def end_preview(self):
        pass

    def apply_config(self, c):
        pass


def test_place_beside_prefers_right_and_clamps(qapp):
    anchor = QWidget()
    anchor.setGeometry(40, 120, 120, 100)
    anchor.show()
    qapp.processEvents()
    dlg = QDialog(anchor)
    dlg.resize(180, 120)
    pt = place_beside(anchor, dlg)
    ag = anchor.frameGeometry()
    assert dlg.x() == pt.x() == ag.right() + 1 + 8
    assert dlg.y() == ag.top()
    assert beside_point(anchor, dlg) == pt
    dlg.close()
    anchor.close()


def test_place_beside_continues_right_of_current_rightmost_window(qapp):
    """已有多个并排窗口时，新任务窗必须排到最右窗口右边，而不是压在锚点右侧已有窗上。"""
    from PySide6.QtCore import QRect

    windows = []
    dlg = QDialog()
    try:
        for x in (20, 150, 280):
            w = QWidget()
            w.setGeometry(x, 100, 120, 100)
            w.show()
            windows.append(w)
        qapp.processEvents()

        dlg.resize(140, 110)
        # 从最左窗口发起打开，也得看当前真正最右的窗口
        pt = place_beside(windows[0], dlg, gap=10)

        right_geo = windows[-1].frameGeometry()
        assert dlg.pos() == pt
        assert pt.x() == right_geo.x() + right_geo.width() + 10
        assert pt.y() == right_geo.y()
        rect = QRect(pt.x(), pt.y(), dlg.width(), dlg.height())
        for w in windows:
            assert not rect.intersects(w.frameGeometry())
    finally:
        dlg.close()
        for w in windows:
            w.close()


def test_place_beside_uses_largest_free_gap_when_right_side_full(qapp):
    """右侧放不下时，应利用屏幕左侧更大的空白区，而不是盖在已有窗口上。"""
    from PySide6.QtCore import QRect

    windows = []
    dlg = QDialog()
    try:
        for x in (300, 470):
            w = QWidget()
            w.setGeometry(x, 100, 150, 100)
            w.show()
            windows.append(w)
        qapp.processEvents()

        dlg.resize(220, 120)
        pt = place_beside(windows[-1], dlg, gap=10)

        # 可用屏幕宽 800：右侧剩余 180 放不下 220，左侧完整空档更大。
        left_geo = windows[0].frameGeometry()
        right_geo = windows[-1].frameGeometry()
        assert pt.x() == left_geo.x() - 10 - 220
        assert pt.y() == right_geo.y()
        rect = QRect(pt.x(), pt.y(), dlg.width(), dlg.height())
        for w in windows:
            assert not rect.intersects(w.frameGeometry())
    finally:
        dlg.close()
        for w in windows:
            w.close()


def test_place_beside_uses_internal_gap_between_windows(qapp):
    """左右都放不下时，窗口之间的完整空档也要利用起来。"""
    from PySide6.QtCore import QRect

    windows = []
    dlg = QDialog()
    try:
        w1 = QWidget()
        w1.setGeometry(100, 100, 150, 100)
        w2 = QWidget()
        w2.setGeometry(600, 100, 150, 100)
        for w in (w1, w2):
            w.show()
            windows.append(w)
        qapp.processEvents()

        dlg.resize(260, 110)
        pt = place_beside(w1, dlg, gap=10)
        left_geo = w1.frameGeometry()
        assert pt.x() == left_geo.x() + left_geo.width() + 10
        assert pt.y() == w2.frameGeometry().y()
        rect = QRect(pt.x(), pt.y(), dlg.width(), dlg.height())
        for w in windows:
            assert not rect.intersects(w.frameGeometry())
    finally:
        dlg.close()
        for w in windows:
            w.close()


def test_settings_assembly_reveal_and_close_button(qapp, tmp_path):
    win = _DummyWindow()
    win.setGeometry(40, 40, 300, 140)
    win.show()
    qapp.processEvents()
    cfg_path = Path(tmp_path) / "background.ini"
    dlg = sd.SettingsDialog(win, BgCfg(), win, cfg_path)
    dlg.show()
    # 打开即在最终位置（不再向右滑动），入场是原位拼装揭示
    assert dlg.x() == dlg._enter_target.x()
    assert 0.0 <= dlg._reveal < 1.0
    QTest.qWait(700)
    assert dlg._reveal >= 0.999
    assert dlg._assemble_pix is None
    # 右上角关闭按钮可点击关闭
    QTest.mouseClick(dlg, Qt.LeftButton, pos=sd._RCLOSE.center().toPoint())
    qapp.processEvents()
    assert not dlg.isVisible()
    win.close()