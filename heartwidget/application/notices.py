"""应用层通知总线：跨线程 Signal 经 Qt 队列连接转交托盘显示。"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, Qt, Signal


class NoticeBus(QObject):
    """通知信号总线：任意线程 emit(title, msg) 后排队到托盘所在线程。"""

    notice = Signal(str, str)

    def connect_tray(self, tray: Any, timeout_ms: int = 5200) -> None:
        """将通知经 Qt QueuedConnection 转交给托盘。

        保持原有通知链路：Signal(str, str) → QueuedConnection → tray.notify(title, msg, 5200)；
        不生成通知文案，也不保存业务状态。
        """
        self.notice.connect(
            lambda title, msg: tray.notify(title, msg, timeout_ms),
            Qt.ConnectionType.QueuedConnection,
        )