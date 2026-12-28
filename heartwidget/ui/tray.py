"""系统托盘（右下角通知区域）封装：托盘图标、右键菜单、点击恢复与气泡提示。"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from .styles import MENU_QSS


class TrayIcon(QObject):
    """管理 QSystemTrayIcon；只发信号，具体显示/恢复/退出由 CloseCoordinator 与 app 决定。"""

    show_requested = Signal()
    quit_requested = Signal()

    def __init__(self, icon: QIcon, parent=None) -> None:
        super().__init__(parent)
        self._tray = QSystemTrayIcon(icon, self)
        self._tray.setToolTip("PulseHUD")
        self._menu = QMenu()
        self._menu.setStyleSheet(MENU_QSS)
        self._act_show = self._menu.addAction("显示主界面")
        self._menu.addSeparator()
        self._act_quit = self._menu.addAction("彻底退出")
        self._act_show.triggered.connect(self.show_requested.emit)
        self._act_quit.triggered.connect(self.quit_requested.emit)
        self._tray.setContextMenu(self._menu)
        self._tray.activated.connect(self._on_activated)

    # ------------------------------------------------------------------
    @property
    def available(self) -> bool:
        return bool(QSystemTrayIcon.isSystemTrayAvailable())

    @property
    def tray(self) -> QSystemTrayIcon:
        return self._tray

    @property
    def menu(self) -> QMenu:
        return self._menu

    def show_icon(self) -> bool:
        """显示托盘图标；系统未提供托盘区域时返回 False。"""
        if not self.available:
            return False
        self._tray.show()
        return True

    def hide_icon(self) -> None:
        self._tray.hide()

    def is_visible(self) -> bool:
        return bool(self._tray.isVisible())

    def notify(self, title: str, message: str, msecs: int = 2600) -> None:
        if not self.available or not self._tray.isVisible():
            return
        try:
            if QSystemTrayIcon.supportsMessages():
                self._tray.showMessage(title, message, QSystemTrayIcon.Information, int(msecs))
        except Exception:
            pass

    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_requested.emit()