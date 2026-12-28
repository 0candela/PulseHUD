"""应用层 BLE 事件桥：将采集层事件投递到 Qt 主线程后转发给计算、运行时与区间音乐。"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Any, Callable

from PySide6.QtCore import QObject, Qt, Signal, Slot

from ..data.models import ConnectedEvent, DisconnectedEvent, HeartRateEvent

logger = logging.getLogger(__name__)
# 地址回调异常日志保持原先 Controller._notify_last_address_changed() 的 logger 归属。
address_logger = logging.getLogger("heartwidget.data.controller")


@dataclass(frozen=True)
class _AddressUpdate:
    address: int


class BleBridge(QObject):
    """BLE 事件桥：连接/断开业务与地址写盘经 Qt 队列投递到对象所属主线程。

    HeartRateEvent 保持原有直通路径，直接提交给计算线程，不经过 Qt 队列。
    close() 为幂等关闭门闩：关闭后直接事件与已排队未执行事件都直接丢弃。
    """

    _dispatch = Signal(object)

    def __init__(
        self,
        worker: Any,
        runtime: Any,
        zone_music: Any,
        *,
        on_last_address_changed: Callable[[int], None] | None = None,
    ) -> None:
        super().__init__()
        self._worker = worker
        self._runtime = runtime
        self._zone_music = zone_music
        self._on_last_address_changed = on_last_address_changed
        self._lock = threading.RLock()
        self._closed = False
        # AutoConnection：主线程直调同步执行，后台线程自动投递到主线程。
        self._dispatch.connect(self._handle_dispatch, Qt.ConnectionType.AutoConnection)

    def close(self) -> None:
        """幂等关闭门闩；不销毁对象，保持仍可能存在的 Qt 排队槽函数引用安全。"""
        with self._lock:
            self._closed = True

    def on_event(self, event: object) -> None:
        """按原有分支与顺序处理采集事件；仅维持既有异常吞掉范围。"""
        if isinstance(event, HeartRateEvent):
            with self._lock:
                if self._closed:
                    return
                self._worker.submit(event.sample)
            return
        if isinstance(event, (ConnectedEvent, DisconnectedEvent)):
            with self._lock:
                if self._closed:
                    return
                self._dispatch.emit(event)

    def on_last_address_changed(self, address: int) -> None:
        """Controller 地址更新回调入口：与 ConnectedEvent 共用同一 Qt 事件队列。"""
        with self._lock:
            if self._closed:
                return
            self._dispatch.emit(_AddressUpdate(int(address)))

    @Slot(object)
    def _handle_dispatch(self, payload: object) -> None:
        with self._lock:
            if self._closed:
                return
            if isinstance(payload, _AddressUpdate):
                callback = self._on_last_address_changed
                if callback is None:
                    return
                try:
                    callback(payload.address)
                except Exception:
                    address_logger.exception("on_last_address_changed 回调异常")
                return
            if isinstance(payload, ConnectedEvent):
                try:
                    self._runtime.note_connected(payload.device_name, payload.address)
                except Exception:
                    pass
            elif isinstance(payload, DisconnectedEvent):
                try:
                    self._zone_music.stop()
                except Exception:
                    pass
                try:
                    self._runtime.note_disconnected(payload.reason)
                except Exception:
                    pass