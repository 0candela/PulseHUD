"""任务栏 / 系统托盘 / 关闭选择流程回归测试（offscreen，不需要真实桌面托盘）。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QSystemTrayIcon  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


class FakeTray:
    def __init__(self, available: bool = True) -> None:
        self.available = available
        self.shown = 0
        self.hidden = 0
        self.icon_visible = False
        self.messages: list[tuple[str, str]] = []

    def show_icon(self):
        self.shown += 1
        if not self.available:
            return False
        self.icon_visible = True
        return True

    def hide_icon(self):
        self.hidden += 1
        self.icon_visible = False

    def notify(self, title, message, msecs=2600):
        self.messages.append((title, message))


class FakeWindow:
    def __init__(self) -> None:
        self.visible = True
        self.minimized = False
        self.raised = 0
        self.activated = 0
        self.quit_calls = 0

    def hide(self):
        self.visible = False

    def show(self):
        self.visible = True
        self.minimized = False

    def showMinimized(self):
        self.visible = True
        self.minimized = True

    def isVisible(self):
        return self.visible

    def isMinimized(self):
        return self.minimized

    def showNormal(self):
        self.visible = True
        self.minimized = False

    def raise_(self):
        self.raised += 1

    def activateWindow(self):
        self.activated += 1

    def quit_now(self):
        self.quit_calls += 1


def test_app_icon_renders_multiple_sizes(qapp):
    from heartwidget.ui.icons import app_icon

    icon = app_icon()
    assert not icon.isNull()
    for size in (16, 32, 64):
        pix = icon.pixmap(size, size)
        assert not pix.isNull()
        assert pix.width() == size and pix.height() == size
        img = pix.toImage()
        assert img.width() == size and img.height() == size


def test_exe_icon_asset_contains_taskbar_sizes(qapp):
    """打包用 app.ico 必须存在并包含任务栏/快捷方式常用尺寸，避免 exe 回落成默认图标。"""
    import struct
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    ico = root / "tools" / "app.ico"
    assert ico.is_file(), "缺少 tools/app.ico，请先运行 tools/make_app_icon.py"
    data = ico.read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data, 0)
    assert (reserved, kind) == (0, 1)
    sizes = set()
    for i in range(count):
        w, h = struct.unpack_from("<BB", data, 6 + i * 16)
        sizes.add((w or 256, h or 256))
    assert {(16, 16), (24, 24), (32, 32), (48, 48), (256, 256)} <= sizes


def test_tray_icon_menu_and_activation_signals(qapp):
    from heartwidget.ui.icons import app_icon
    from heartwidget.ui.tray import TrayIcon

    tray = TrayIcon(app_icon())
    acts = [a for a in tray.menu.actions() if not a.isSeparator()]
    assert [a.text() for a in acts] == ["显示主界面", "彻底退出"]
    seen: list[str] = []
    tray.show_requested.connect(lambda: seen.append("show"))
    tray.quit_requested.connect(lambda: seen.append("quit"))
    acts[0].trigger()
    acts[1].trigger()
    assert seen == ["show", "quit"]
    tray.tray.activated.emit(QSystemTrayIcon.Trigger)
    tray.tray.activated.emit(QSystemTrayIcon.DoubleClick)
    assert seen == ["show", "quit", "show", "show"]
    # 右键菜单不应触发显示
    tray.tray.activated.emit(QSystemTrayIcon.Context)
    assert seen == ["show", "quit", "show", "show"]


def test_close_dialog_cards_and_close_button(qapp):
    from PySide6.QtTest import QTest
    from heartwidget.ui.dialogs.close_dialog import CloseChoiceDialog

    dlg = CloseChoiceDialog()
    dlg.show()
    qapp.processEvents()
    assert dlg._hit(dlg.tray_rect().center()) == "tray"
    assert dlg._hit(dlg.quit_rect().center()) == "quit"
    assert dlg._hit(dlg.close_rect().center()) == "close"
    assert not dlg.grab().isNull()
    QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, dlg.tray_rect().center().toPoint())
    assert dlg.result() == CloseChoiceDialog.RESULT_TRAY

    dlg2 = CloseChoiceDialog()
    dlg2.show()
    qapp.processEvents()
    QTest.mouseClick(dlg2, Qt.LeftButton, Qt.NoModifier, dlg2.quit_rect().center().toPoint())
    assert dlg2.result() == CloseChoiceDialog.RESULT_QUIT

    dlg3 = CloseChoiceDialog()
    dlg3.show()
    qapp.processEvents()
    QTest.mouseClick(dlg3, Qt.LeftButton, Qt.NoModifier, dlg3.close_rect().center().toPoint())
    assert dlg3.result() == 0


def test_coordinator_minimize_restore_and_quit_flow(qapp):
    from heartwidget.ui.close_flow import CloseCoordinator
    from heartwidget.ui.dialogs.close_dialog import CloseChoiceDialog

    class DlgTray:
        def __init__(self, parent):
            self.parent = parent

        def exec(self):
            return CloseChoiceDialog.RESULT_TRAY

    class DlgQuit:
        def __init__(self, parent):
            self.parent = parent

        def exec(self):
            return CloseChoiceDialog.RESULT_QUIT

    class DlgCancel:
        def __init__(self, parent):
            self.parent = parent

        def exec(self):
            return 0

    win = FakeWindow()
    tray = FakeTray()
    events: list[str] = []
    coord = CloseCoordinator(
        win, tray, close_others=lambda: events.append("close_others"),
        on_quit=lambda: events.append("quit"), dialog_factory=DlgTray,
    )
    coord.request_close()
    assert events == ["close_others"]
    assert win.visible is False
    assert tray.icon_visible is True and tray.shown == 1 and len(tray.messages) == 1
    assert win.quit_calls == 0

    coord.show_from_tray()
    assert win.visible is True and win.raised == 1 and win.activated == 1

    # 取消：什么都不做，窗口仍在
    coord_cancel = CloseCoordinator(
        win, tray, close_others=lambda: events.append("should_not"), on_quit=lambda: events.append("quit_no"),
        dialog_factory=DlgCancel,
    )
    coord_cancel.request_close()
    assert events == ["close_others"] and win.visible is True

    # 彻底退出：先关子弹窗 → 隐藏托盘 → 结束主窗口/全部后台
    coord_quit = CloseCoordinator(
        win, tray, close_others=lambda: events.append("close_secondary"),
        on_quit=lambda: events.append("quit_all"), dialog_factory=DlgQuit,
    )
    coord_quit.request_close()
    assert events == ["close_others", "close_secondary", "quit_all"]
    assert tray.icon_visible is False and tray.hidden == 1
    # 幂等：重复调用不重复退出
    coord_quit.quit_all()
    assert events.count("quit_all") == 1


def test_coordinator_without_tray_falls_back_to_minimized(qapp):
    from heartwidget.ui.close_flow import CloseCoordinator

    win = FakeWindow()
    tray = FakeTray(available=False)
    closed: list[int] = []
    coord = CloseCoordinator(win, tray, close_others=lambda: closed.append(1), on_quit=lambda: None)
    coord.minimize_to_tray()
    assert closed == [1]
    assert win.visible is True and win.minimized is True
    assert tray.shown == 0 and tray.icon_visible is False