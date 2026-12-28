"""关闭流程协调：关闭提示、最小化到托盘、从托盘恢复、彻底退出全部后台。

主窗口只负责发关闭请求（request_close），不直接依赖弹窗 / 托盘，保持 UI 与系统托盘解耦。
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject

from .dialogs.close_dialog import CloseChoiceDialog

_MIN_MSG = "已最小化到系统托盘，后台继续运行；点击右下角图标可恢复窗口"


class CloseCoordinator(QObject):
    def __init__(
        self,
        window,
        tray,
        *,
        close_others: Callable[[], None] | None = None,
        on_quit: Callable[[], None] | None = None,
        dialog_factory: Callable | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._window = window
        self._tray = tray
        self._close_others = close_others
        self._on_quit = on_quit
        self._dialog_factory = dialog_factory or (lambda parent: CloseChoiceDialog(parent))
        self._prompting = False
        self._quitting = False

    # ------------------------------------------------------------------
    def request_close(self) -> None:
        """主窗口 X / 任务栏关闭 / Alt+F4 的统一入口：先询问去向。"""
        if self._quitting or self._prompting:
            return
        self._prompting = True
        try:
            dlg = self._dialog_factory(self._window)
            result = int(dlg.exec())
        finally:
            self._prompting = False
        if result == CloseChoiceDialog.RESULT_TRAY:
            self.minimize_to_tray()
        elif result == CloseChoiceDialog.RESULT_QUIT:
            self.quit_all()

    def minimize_to_tray(self) -> None:
        """隐藏主窗口与所有子弹窗，保留托盘图标和后台线程；无托盘时退回普通最小化。"""
        if self._quitting:
            return
        self._close_secondary()
        if getattr(self._tray, "available", False):
            self._window.hide()
            self._tray.show_icon()
            try:
                self._tray.notify("PulseHUD", _MIN_MSG)
            except Exception:
                pass
        else:
            # 极端环境没有系统托盘：不要藏起窗口导致无法恢复
            self._window.showMinimized()

    def show_from_tray(self) -> None:
        if self._quitting:
            return
        if self._window.isMinimized():
            self._window.showNormal()
        elif not self._window.isVisible():
            self._window.show()
        self._window.raise_()
        self._window.activateWindow()

    def quit_all(self) -> None:
        """彻底退出：关闭所有窗口、停止后台线程与音乐、隐藏托盘并结束事件循环。"""
        if self._quitting:
            return
        self._quitting = True
        try:
            self._close_secondary()
        finally:
            try:
                self._tray.hide_icon()
            except Exception:
                pass
            if self._on_quit is not None:
                self._on_quit()
            else:
                self._window.quit_now()

    def _close_secondary(self) -> None:
        if self._close_others is not None:
            try:
                self._close_others()
            except Exception:
                pass