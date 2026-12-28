"""测试公共设施：FakeBackend 与控制器测试夹具（不需要真实蓝牙）。"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from heartwidget.data.controller import AcquisitionController  # noqa: E402
from heartwidget.data.source import Advertisement, BleBackend, BleError  # noqa: E402


class FakeBackend(BleBackend):
    """可编程的假蓝牙后端：完全在控制器的事件循环线程里被调用。"""

    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.scan_callback = None
        self.scan_starts = 0
        self.scan_stops = 0
        self.connect_attempts: list[int] = []
        # ("ok", 设备名) / ("error", 中文原因) / ("hang", None)
        self.connect_result: tuple[str, str | None] = ("ok", "Xiaomi Smart Band 10 Pro 16BD")
        self.on_value = None
        self.on_disconnect = None
        self.is_connected = False
        self.disconnect_calls = 0

    async def start_scan(self, callback):
        self.loop = asyncio.get_running_loop()
        self.scan_callback = callback
        self.scan_starts += 1

    async def stop_scan(self):
        self.scan_stops += 1
        self.scan_callback = None

    async def connect(self, address, on_value, on_disconnect):
        self.loop = asyncio.get_running_loop()
        self.connect_attempts.append(int(address))
        kind, payload = self.connect_result
        if kind == "hang":
            await asyncio.sleep(3600)
        if kind == "error":
            raise BleError(payload or "连接失败")
        self.is_connected = True
        self.on_value = on_value
        self.on_disconnect = on_disconnect
        return payload or ""

    async def disconnect(self):
        self.disconnect_calls += 1
        self.is_connected = False
        self.on_value = None
        self.on_disconnect = None

    # ---- 以下由测试线程调用：把事件投递到控制器的事件循环 ----
    def emit_adv(self, address, name="", rssi=-50, service_uuids=(), manufacturer_ids=(),
                 service_data_uuids=()):
        adv = Advertisement(
            address=int(address),
            name=name,
            rssi=int(rssi),
            service_uuids=tuple(service_uuids),
            manufacturer_ids=tuple(manufacturer_ids),
            service_data_uuids=tuple(service_data_uuids),
        )

        def deliver():
            cb = self.scan_callback
            if cb is not None:
                cb(adv)

        self.loop.call_soon_threadsafe(deliver)

    def emit_hr(self, data: bytes):
        def deliver():
            cb = self.on_value
            if cb is not None:
                cb(bytes(data))

        self.loop.call_soon_threadsafe(deliver)

    def simulate_disconnect(self):
        def deliver():
            cb = self.on_disconnect
            if cb is not None:
                cb()

        self.loop.call_soon_threadsafe(deliver)


def wait_until(predicate, timeout: float = 4.0, interval: float = 0.01) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return bool(predicate())


def events_of(events, cls):
    return [e for e in events if isinstance(e, cls)]


@pytest.fixture
def harness():
    """返回 make(**overrides) → SimpleNamespace(controller, backend, events, last_addrs)。"""
    created: list[AcquisitionController] = []

    def make(**overrides):
        backend = FakeBackend()
        events: list[object] = []
        last_addrs: list[int] = []
        params = dict(
            last_address=0,
            backend=backend,
            on_last_address_changed=last_addrs.append,
            tick_interval=0.01,
            scan_restart_interval=30.0,  # 单测默认拉长看门狗，避免干扰
            auto_direct_delay=30.0,
            retry_delay=0.15,
            device_visible_ttl=0.3,
        )
        params.update(overrides)
        controller = AcquisitionController(**params)
        controller.subscribe(events.append)
        created.append(controller)
        return SimpleNamespace(controller=controller, backend=backend, events=events, last_addrs=last_addrs)

    yield make
    for controller in created:
        controller.stop()