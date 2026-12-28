"""Windows 窗口类图标同步回归测试（offscreen 也能验证 HICON 生成与事件过滤器接线）。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtGui import QShowEvent  # noqa: E402
from PySide6.QtWidgets import QWidget  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def test_windows_class_hicons_created_and_cached(qapp):
    if os.name != "nt":
        pytest.skip("仅 Windows 需要窗口类图标")
    from heartwidget.ui import win_icon
    from heartwidget.ui.icons import app_icon

    icon = app_icon()
    big, small = win_icon._class_hicons(icon)
    assert big and small
    assert win_icon._class_hicons(icon) == (big, small)


def test_apply_window_class_icon_handles_non_windows_and_children(qapp):
    from heartwidget.ui import win_icon

    assert win_icon.apply_window_class_icon(None) is False
    parent = QWidget()
    child = QWidget(parent)
    assert win_icon.apply_window_class_icon(child) is False


def test_window_class_icon_filter_applies_on_top_level_show(qapp, monkeypatch):
    from heartwidget.ui import win_icon
    from heartwidget.ui.icons import app_icon

    calls = []
    monkeypatch.setattr(
        win_icon, "apply_window_class_icon",
        lambda widget, icon=None: calls.append((widget, icon)) or True,
    )
    icon = app_icon()
    flt = win_icon.WindowClassIconFilter(icon)
    top = QWidget()
    child = QWidget(top)

    assert flt.eventFilter(watched=child, event=QShowEvent()) is False
    assert calls == []
    assert flt.eventFilter(watched=top, event=QShowEvent()) is False
    assert calls == [(top, icon)]