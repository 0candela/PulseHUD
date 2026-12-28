"""阶段 2 应用层基础模块：NoticeBus 队列通知与 BleBridge 事件转发。"""

from __future__ import annotations

import os
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


class _OrderedRuntime:
    def __init__(self, order=None, *, fail_connected=False, fail_disconnected=False):
        self.order = order if order is not None else []
        self.fail_connected = fail_connected
        self.fail_disconnected = fail_disconnected
        self.connected_calls = []
        self.disconnected_calls = []

    def note_connected(self, device_name, address):
        self.connected_calls.append((device_name, address))
        self.order.append(("note_connected", device_name, address))
        if self.fail_connected:
            raise RuntimeError("connected hook failure")

    def note_disconnected(self, reason):
        self.disconnected_calls.append(reason)
        self.order.append(("note_disconnected", reason))
        if self.fail_disconnected:
            raise RuntimeError("disconnected hook failure")


class _OrderedWorker:
    def __init__(self, order=None, *, fail_submit=False):
        self.order = order if order is not None else []
        self.fail_submit = fail_submit
        self.submitted = []

    def submit(self, sample):
        self.submitted.append(sample)
        self.order.append(("submit", sample.bpm))
        if self.fail_submit:
            raise RuntimeError("worker submit failure")


class _OrderedMusic:
    def __init__(self, order=None, *, fail_stop=False):
        self.order = order if order is not None else []
        self.fail_stop = fail_stop
        self.stop_count = 0

    def stop(self):
        self.stop_count += 1
        self.order.append(("zone_music.stop",))
        if self.fail_stop:
            raise RuntimeError("zone music stop failure")


def test_notice_bus_queues_signal_to_tray_on_main_thread(qapp):
    from heartwidget.application.notices import NoticeBus

    calls = []
    main_thread = threading.get_ident()

    class FakeTray:
        def notify(self, title, msg, timeout):
            calls.append((title, msg, timeout, threading.get_ident()))

    bus = NoticeBus()
    bus.connect_tray(FakeTray())

    emitter = threading.Thread(target=lambda: bus.notice.emit("心率提醒", "该活动一下了"))
    emitter.start()
    emitter.join(timeout=2.0)
    assert not emitter.is_alive()
    # QueuedConnection：后台线程 emit 不会在工作线程直接调用托盘
    assert calls == []

    deadline = time.monotonic() + 2.0
    while not calls and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.005)
    assert calls == [("心率提醒", "该活动一下了", 5200, main_thread)]


def test_ble_bridge_forwards_heart_rate_to_worker():
    from heartwidget.application.ble_bridge import BleBridge
    from heartwidget.data.models import HeartRateEvent, HeartSample

    order = []
    worker = _OrderedWorker(order)
    runtime = _OrderedRuntime(order)
    zone_music = _OrderedMusic(order)
    bridge = BleBridge(worker, runtime, zone_music)
    sample = HeartSample(bpm=72, timestamp=1.0, mono=2.0)

    bridge.on_event(HeartRateEvent(sample=sample))

    assert worker.submitted == [sample]
    assert runtime.connected_calls == []
    assert runtime.disconnected_calls == []
    assert zone_music.stop_count == 0
    assert order == [("submit", 72)]


def test_ble_bridge_forwards_connected_event_to_runtime():
    from heartwidget.application.ble_bridge import BleBridge
    from heartwidget.data.models import ConnectedEvent

    order = []
    worker = _OrderedWorker(order)
    runtime = _OrderedRuntime(order)
    zone_music = _OrderedMusic(order)
    bridge = BleBridge(worker, runtime, zone_music)

    bridge.on_event(ConnectedEvent(device_name="Mi Band", address=0x112233445566))

    assert runtime.connected_calls == [("Mi Band", 0x112233445566)]
    assert worker.submitted == []
    assert runtime.disconnected_calls == []
    assert zone_music.stop_count == 0
    assert order == [("note_connected", "Mi Band", 0x112233445566)]


def test_ble_bridge_stops_zone_music_before_noting_disconnect():
    from heartwidget.application.ble_bridge import BleBridge
    from heartwidget.data.models import DisconnectedEvent

    order = []
    worker = _OrderedWorker(order)
    runtime = _OrderedRuntime(order)
    zone_music = _OrderedMusic(order)
    bridge = BleBridge(worker, runtime, zone_music)

    bridge.on_event(DisconnectedEvent(reason="连接超时"))

    assert zone_music.stop_count == 1
    assert runtime.disconnected_calls == ["连接超时"]
    assert order == [
        ("zone_music.stop",),
        ("note_disconnected", "连接超时"),
    ]


def test_ble_bridge_preserves_exception_swallowing_scope():
    from heartwidget.application.ble_bridge import BleBridge
    from heartwidget.data.models import ConnectedEvent, DisconnectedEvent, HeartRateEvent, HeartSample

    order = []
    worker = _OrderedWorker(order, fail_submit=True)
    runtime = _OrderedRuntime(order, fail_connected=True, fail_disconnected=True)
    zone_music = _OrderedMusic(order, fail_stop=True)
    bridge = BleBridge(worker, runtime, zone_music)

    # ConnectedEvent：runtime 异常被吞掉，不向外抛出
    assert bridge.on_event(ConnectedEvent(device_name="Mi Band", address=1)) is None
    assert runtime.connected_calls == [("Mi Band", 1)]

    # DisconnectedEvent：先 stop 音乐（异常吞掉），仍继续 note_disconnected（异常同样吞掉）
    assert bridge.on_event(DisconnectedEvent(reason="意外断开")) is None
    assert zone_music.stop_count == 1
    assert runtime.disconnected_calls == ["意外断开"]
    assert order == [
        ("note_connected", "Mi Band", 1),
        ("zone_music.stop",),
        ("note_disconnected", "意外断开"),
    ]

    # HeartRateEvent.submit 当前不被吞掉，保持原行为
    with pytest.raises(RuntimeError, match="worker submit failure"):
        bridge.on_event(HeartRateEvent(sample=HeartSample(bpm=80, timestamp=1.0, mono=2.0)))


def test_ble_bridge_ignores_unrelated_events():
    from heartwidget.application.ble_bridge import BleBridge
    from heartwidget.data.models import StatusChanged

    order = []
    worker = _OrderedWorker(order)
    runtime = _OrderedRuntime(order)
    zone_music = _OrderedMusic(order)
    bridge = BleBridge(worker, runtime, zone_music)

    bridge.on_event(StatusChanged(status="scanning"))
    bridge.on_event(object())

    assert order == []