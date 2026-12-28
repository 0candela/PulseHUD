"""阶段 4.1：BLE 主线程事件桥、Controller 停止与关闭生命周期回归测试。"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from conftest import wait_until

_BG_JOIN_TIMEOUT = 2.0


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _wait_qt(qapp, predicate, timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.005)
    qapp.processEvents()
    return bool(predicate())


def _run_in_thread(fn) -> list[BaseException]:
    errors: list[BaseException] = []

    def target() -> None:
        try:
            fn()
        except BaseException as exc:  # noqa: BLE001 - 测试记录后台线程异常
            errors.append(exc)

    thread = threading.Thread(target=target)
    thread.start()
    thread.join(_BG_JOIN_TIMEOUT)
    assert not thread.is_alive()
    return errors


class _Runtime:
    def __init__(self, events):
        self.events = events
        self.connected_calls = []
        self.disconnected_calls = []

    def note_connected(self, device_name, address):
        self.connected_calls.append((device_name, address))
        self.events.append(("note_connected", device_name, address, threading.get_ident()))

    def note_disconnected(self, reason):
        self.disconnected_calls.append(reason)
        self.events.append(("note_disconnected", reason, threading.get_ident()))


class _Music:
    def __init__(self, events):
        self.events = events

    def stop(self):
        self.events.append(("zone_music.stop", threading.get_ident()))


class _Worker:
    def __init__(self, events, *, fail=False):
        self.events = events
        self.fail = fail
        self.submitted = []

    def submit(self, sample):
        self.submitted.append(sample)
        self.events.append(("submit", sample.bpm, threading.get_ident()))
        if self.fail:
            raise RuntimeError("worker submit failure")


# ---------------------------------------------------------------- BleBridge
def test_ble_bridge_connected_from_background_thread_runs_on_main_thread(qapp):
    from heartwidget.application.ble_bridge import BleBridge
    from heartwidget.data.models import ConnectedEvent

    main_tid = threading.get_ident()
    events = []
    bridge = BleBridge(_Worker(events), _Runtime(events), _Music(events))

    errors = _run_in_thread(
        lambda: bridge.on_event(ConnectedEvent(device_name="Mi Band", address=0x112233445566))
    )
    assert errors == []
    assert events == []
    assert _wait_qt(qapp, lambda: len(events) == 1)
    assert events == [("note_connected", "Mi Band", 0x112233445566, main_tid)]


def test_ble_bridge_disconnected_from_background_thread_runs_on_main_thread(qapp):
    from heartwidget.application.ble_bridge import BleBridge
    from heartwidget.data.models import DisconnectedEvent

    main_tid = threading.get_ident()
    events = []
    bridge = BleBridge(_Worker(events), _Runtime(events), _Music(events))

    errors = _run_in_thread(lambda: bridge.on_event(DisconnectedEvent(reason="连接超时")))
    assert errors == []
    assert events == []
    assert _wait_qt(qapp, lambda: len(events) == 2)
    assert events == [
        ("zone_music.stop", main_tid),
        ("note_disconnected", "连接超时", main_tid),
    ]


def test_ble_bridge_main_thread_events_stay_synchronous(qapp):
    from heartwidget.application.ble_bridge import BleBridge
    from heartwidget.data.models import ConnectedEvent, DisconnectedEvent

    main_tid = threading.get_ident()
    events = []
    bridge = BleBridge(_Worker(events), _Runtime(events), _Music(events))

    bridge.on_event(ConnectedEvent(device_name="Mi Band", address=7))
    assert events == [("note_connected", "Mi Band", 7, main_tid)]
    bridge.on_event(DisconnectedEvent(reason="手动断开"))
    assert events == [
        ("note_connected", "Mi Band", 7, main_tid),
        ("zone_music.stop", main_tid),
        ("note_disconnected", "手动断开", main_tid),
    ]


def test_ble_bridge_heart_rate_still_submits_directly_and_propagates_error(qapp):
    from heartwidget.application.ble_bridge import BleBridge
    from heartwidget.data.models import HeartRateEvent, HeartSample

    events = []
    bridge = BleBridge(_Worker(events), _Runtime(events), _Music(events))
    sample = HeartSample(bpm=72, timestamp=1.0, mono=2.0)
    bg_tid = []

    def emit_from_background():
        bg_tid.append(threading.get_ident())
        bridge.on_event(HeartRateEvent(sample=sample))

    errors = _run_in_thread(emit_from_background)
    assert errors == []
    assert events == [("submit", 72, bg_tid[0])]
    assert bg_tid[0] != threading.get_ident()

    failing = BleBridge(_Worker(events, fail=True), _Runtime(events), _Music(events))
    with pytest.raises(RuntimeError, match="worker submit failure"):
        failing.on_event(HeartRateEvent(sample=sample))


def test_ble_bridge_address_update_runs_on_main_thread_before_connected(qapp):
    from heartwidget.application.ble_bridge import BleBridge
    from heartwidget.data.models import ConnectedEvent

    main_tid = threading.get_ident()
    events = []

    def update_address(address):
        events.append(("address", address, threading.get_ident()))

    bridge = BleBridge(
        _Worker(events), _Runtime(events), _Music(events),
        on_last_address_changed=update_address,
    )

    def emit_sequence():
        bridge.on_last_address_changed(0x112233445566)
        bridge.on_event(ConnectedEvent(device_name="Mi Band", address=0x112233445566))

    errors = _run_in_thread(emit_sequence)
    assert errors == []
    assert events == []
    assert _wait_qt(qapp, lambda: len(events) == 2)
    assert events == [
        ("address", 0x112233445566, main_tid),
        ("note_connected", "Mi Band", 0x112233445566, main_tid),
    ]


def test_controller_address_callback_reaches_bridge_queue_before_connected(qapp):
    from conftest import FakeBackend
    from heartwidget.application.ble_bridge import BleBridge
    from heartwidget.data.controller import AcquisitionController

    main_tid = threading.get_ident()
    events = []
    backend = FakeBackend()
    bridge = BleBridge(
        _Worker(events), _Runtime(events), _Music(events),
        on_last_address_changed=lambda addr: events.append(("address", addr, threading.get_ident())),
    )
    controller = AcquisitionController(
        last_address=0,
        backend=backend,
        on_last_address_changed=bridge.on_last_address_changed,
        tick_interval=0.01,
        scan_restart_interval=30.0,
        auto_direct_delay=30.0,
        retry_delay=0.15,
    )
    controller.subscribe(bridge.on_event)
    controller.start()
    try:
        assert wait_until(lambda: backend.scan_starts >= 1)
        backend.emit_adv(0x112233445566, name="Xiaomi Smart Band 10", rssi=-48)
        assert _wait_qt(
            qapp,
            lambda: any(e[0] == "note_connected" for e in events),
            timeout=3.0,
        )
    finally:
        controller.stop()
    assert [(e[0], e[1]) for e in events[:2]] == [
        ("address", 0x112233445566),
        ("note_connected", "Xiaomi Smart Band 10 Pro 16BD"),
    ]
    assert all(e[-1] == main_tid for e in events[:2])


def test_ble_bridge_address_callback_exception_logs_without_breaking_connected(qapp, caplog):
    from heartwidget.application.ble_bridge import BleBridge
    from heartwidget.data.models import ConnectedEvent

    main_tid = threading.get_ident()
    events = []

    def bad_update(address):
        events.append(("address", address, threading.get_ident()))
        raise RuntimeError("位置配置写入失败")

    bridge = BleBridge(
        _Worker(events), _Runtime(events), _Music(events),
        on_last_address_changed=bad_update,
    )

    def emit_sequence():
        bridge.on_last_address_changed(0x55)
        bridge.on_event(ConnectedEvent(device_name="Mi Band", address=0x55))

    with caplog.at_level(logging.ERROR):
        errors = _run_in_thread(emit_sequence)
        assert errors == []
        assert _wait_qt(qapp, lambda: len(events) == 2)
    assert events == [
        ("address", 0x55, main_tid),
        ("note_connected", "Mi Band", 0x55, main_tid),
    ]
    error_records = [
        record for record in caplog.records
        if record.name == "heartwidget.data.controller"
        and "on_last_address_changed 回调异常" in record.getMessage()
    ]
    assert len(error_records) == 1
    record = error_records[0]
    assert record.levelno == logging.ERROR
    assert record.exc_info is not None
    assert record.exc_info[0] is RuntimeError
    assert "位置配置写入失败" in str(record.exc_info[1])
    assert not any(
        record.name == "heartwidget.application.ble_bridge"
        and "on_last_address_changed 回调异常" in record.getMessage()
        for record in caplog.records
    )


def test_ble_bridge_close_drops_direct_events_and_address_updates(qapp):
    from heartwidget.application.ble_bridge import BleBridge
    from heartwidget.data.models import ConnectedEvent, DisconnectedEvent, HeartRateEvent, HeartSample

    events = []
    bridge = BleBridge(
        _Worker(events), _Runtime(events), _Music(events),
        on_last_address_changed=lambda addr: events.append(("address", addr)),
    )
    bridge.close()
    bridge.close()  # 幂等

    bridge.on_event(HeartRateEvent(sample=HeartSample(bpm=80, timestamp=1.0, mono=2.0)))
    bridge.on_event(ConnectedEvent(device_name="Mi Band", address=1))
    bridge.on_event(DisconnectedEvent(reason="关闭后断开"))
    bridge.on_last_address_changed(2)
    qapp.processEvents()
    assert events == []


def test_ble_bridge_close_drops_events_already_queued(qapp):
    from heartwidget.application.ble_bridge import BleBridge
    from heartwidget.data.models import ConnectedEvent, DisconnectedEvent, HeartRateEvent, HeartSample

    events = []
    bridge = BleBridge(
        _Worker(events), _Runtime(events), _Music(events),
        on_last_address_changed=lambda addr: events.append(("address", addr)),
    )

    def emit_sequence():
        bridge.on_last_address_changed(0x66)
        bridge.on_event(ConnectedEvent(device_name="Mi Band", address=0x66))
        bridge.on_event(DisconnectedEvent(reason="迟到断开"))

    errors = _run_in_thread(emit_sequence)
    assert errors == []
    assert events == []
    bridge.close()
    assert _run_in_thread(
        lambda: bridge.on_event(HeartRateEvent(sample=HeartSample(bpm=81, timestamp=1.0, mono=2.0)))
    ) == []
    qapp.processEvents()
    assert events == []
    bridge.close()


# ---------------------------------------------------------------- Controller
def test_request_stop_is_nonblocking_repeatable_and_stop_clears_thread(harness):
    h = harness()
    h.controller.start()
    assert wait_until(lambda: h.backend.scan_starts >= 1)
    release = threading.Event()
    entered = threading.Event()

    async def slow_disconnect():
        entered.set()
        while not release.is_set():
            await asyncio.sleep(0.01)

    h.backend.disconnect = slow_disconnect
    started = time.monotonic()
    h.controller.request_stop()
    assert time.monotonic() - started < 0.2
    assert wait_until(entered.is_set, timeout=2.0)
    thread = h.controller._thread
    assert thread is not None and thread.is_alive()
    h.controller.request_stop()
    h.controller.request_stop()
    assert h.controller._thread is thread

    release.set()
    assert wait_until(lambda: not thread.is_alive(), timeout=2.0)
    h.controller.stop(timeout=1.0)
    assert h.controller._thread is None
    assert not h.controller.running
    h.controller.request_stop()  # 事件循环关闭后重复调用安全


def test_stop_timeout_retains_alive_thread_and_blocks_new_start(harness):
    h = harness()
    h.controller.start()
    assert wait_until(lambda: h.backend.scan_starts >= 1)
    release = threading.Event()
    entered = threading.Event()

    async def slow_disconnect():
        entered.set()
        while not release.is_set():
            await asyncio.sleep(0.01)

    h.backend.disconnect = slow_disconnect
    started = time.monotonic()
    h.controller.stop(timeout=0.05)
    assert time.monotonic() - started >= 0.04
    original = h.controller._thread
    assert original is not None and original.is_alive()
    assert h.controller.running is True

    # 旧线程仍存活时不能启动新 BLE 线程
    h.controller.start()
    assert h.controller._thread is original
    assert wait_until(entered.is_set, timeout=2.0)

    # 超时后仍保留线程引用，再次 stop 可继续等待
    h.controller.stop(timeout=0.03)
    assert h.controller._thread is original and original.is_alive()
    release.set()
    assert wait_until(lambda: not original.is_alive(), timeout=2.0)
    h.controller.stop(timeout=1.0)
    assert h.controller._thread is None
    assert not h.controller.running


def test_stop_from_ble_thread_does_not_join_self_or_clear_alive_reference(harness):
    h = harness()
    h.controller.start()
    assert wait_until(lambda: h.backend.loop is not None and h.backend.scan_starts >= 1)
    done = threading.Event()
    seen = {}

    def self_stop():
        seen["thread"] = threading.current_thread()
        h.controller.stop(timeout=0.01)
        seen["thread_ref"] = h.controller._thread
        seen["alive"] = threading.current_thread().is_alive()
        done.set()

    h.backend.loop.call_soon_threadsafe(self_stop)
    assert done.wait(timeout=2.0)
    assert seen["thread"] is seen["thread_ref"]
    assert seen["alive"] is True
    assert wait_until(lambda: not h.controller.running, timeout=2.0)
    assert h.controller._thread is seen["thread"]
    h.controller.stop(timeout=1.0)
    assert h.controller._thread is None


def test_stop_after_normal_exit_clears_thread_reference(harness):
    h = harness()
    h.controller.start()
    assert wait_until(lambda: h.backend.scan_starts >= 1)
    h.controller.stop(timeout=2.0)
    assert not h.controller.running
    assert h.controller._thread is None


# ---------------------------------------------------------------- Close lifecycle
def test_shutdown_aware_main_window_orders_bridge_close_before_stop_and_is_idempotent(qapp, tmp_path):
    from heartwidget.application.bootstrap import _shutdown_aware_main_window_class
    from heartwidget.config.position import PositionStore
    from heartwidget.config.settings import BgCfg
    from heartwidget.ui.main_window import MainWindow

    events = []

    class FakeQApp:
        @staticmethod
        def quit():
            events.append(("qapp.quit",))

    class FakeController:
        def __init__(self):
            self.stop_calls = 0

        def request_stop(self):
            events.append(("controller.request_stop",))

        def stop(self):
            self.stop_calls += 1
            events.append(("controller.stop",))

    class FakeMusic:
        def shutdown(self):
            events.append(("zone_music.shutdown",))

    class FakeWorker:
        def stop(self):
            events.append(("worker.stop",))

    controller = FakeController()
    (tmp_path / "用户数据").mkdir()
    store = PositionStore(tmp_path / "用户数据" / "position.ini")
    window_cls = _shutdown_aware_main_window_class(MainWindow, FakeQApp)
    win = window_cls(
        cfg=BgCfg(),
        cfg_path=tmp_path / "用户数据" / "background.ini",
        pos_store=store,
        controller=controller,
        worker=FakeWorker(),
        zone_music=FakeMusic(),
        root=tmp_path,
        on_shutdown_start=lambda: events.append(("bridge.close",)),
    )
    win._save_pos = lambda: events.append(("save_pos",))
    original_hide = win.hide
    win.hide = lambda: (events.append(("window.hide",)), original_hide())

    win._quit()
    expected = [
        ("save_pos",),
        ("bridge.close",),
        ("controller.request_stop",),
        ("zone_music.shutdown",),
        ("worker.stop",),
        ("window.hide",),
        ("qapp.quit",),
    ]
    assert events == expected
    assert controller.stop_calls == 0
    assert win._closing is True

    # 重复调用不得重复清理或退出
    win._quit()
    assert events == expected
    win._timer.stop()
    win.deleteLater()
    qapp.processEvents()


def test_shutdown_aware_window_falls_back_to_stop_without_request_stop(qapp):
    from heartwidget.application.bootstrap import _shutdown_aware_main_window_class

    events = []

    class FakeQApp:
        @staticmethod
        def quit():
            events.append(("qapp.quit",))

    class DummyTimer:
        def stop(self):
            events.append(("timer.stop",))

    class ControllerWithoutRequestStop:
        def stop(self):
            events.append(("controller.stop",))

    class DummyWindow:
        def __init__(self, **kwargs):
            self._closing = False
            self._hotkey_ok = False
            self._hotkey_hwnd = 0
            self._timer = DummyTimer()
            self._controller = kwargs["controller"]
            self._zone_music = kwargs["zone_music"]
            self._worker = kwargs["worker"]

        def _save_pos(self):
            events.append(("save_pos",))

        def hide(self):
            events.append(("window.hide",))

    class Music:
        def shutdown(self):
            events.append(("zone_music.shutdown",))

    class Worker:
        def stop(self):
            events.append(("worker.stop",))

    window_cls = _shutdown_aware_main_window_class(DummyWindow, FakeQApp)
    win = window_cls(
        controller=ControllerWithoutRequestStop(),
        zone_music=Music(),
        worker=Worker(),
        on_shutdown_start=None,
    )
    win._quit()
    assert events == [
        ("timer.stop",),
        ("save_pos",),
        ("controller.stop",),
        ("zone_music.shutdown",),
        ("worker.stop",),
        ("window.hide",),
        ("qapp.quit",),
    ]
    win._quit()
    assert len(events) == 7


def test_finalize_runtime_order_and_repeated_cleanup_is_safe():
    from heartwidget.application.bootstrap import _finalize_runtime

    events = []

    class Bridge:
        def __init__(self):
            self.closed = False

        def close(self):
            if not self.closed:
                self.closed = True
                events.append(("bridge.close",))

    class Controller:
        def __init__(self):
            self.stopped = False

        def stop(self):
            if not self.stopped:
                self.stopped = True
                events.append(("controller.stop",))

    class Worker:
        def __init__(self):
            self.stopped = False
            self.stop_calls = 0

        def stop(self, timeout=5.0):
            self.stop_calls += 1
            if not self.stopped:
                self.stopped = True
                events.append(("worker.stop", timeout))
            return True

    class Runtime:
        def __init__(self):
            self.closed = False

        def close(self):
            if not self.closed:
                self.closed = True
                events.append(("runtime.close",))

    class Music:
        def __init__(self):
            self.closed = False

        def shutdown(self):
            if not self.closed:
                self.closed = True
                events.append(("zone_music.shutdown",))

    cleaned = []

    def cleanup_single_instance():
        if not cleaned:
            cleaned.append(True)
            events.append(("cleanup_single_instance",))

    worker = Worker()
    kwargs = dict(
        ble_bridge=Bridge(),
        controller=Controller(),
        worker=worker,
        runtime=Runtime(),
        zone_music=Music(),
        cleanup_single_instance=cleanup_single_instance,
    )
    _finalize_runtime(**kwargs)
    expected = [
        ("bridge.close",),
        ("controller.stop",),
        ("worker.stop", 5.0),
        ("runtime.close",),
        ("zone_music.shutdown",),
        ("cleanup_single_instance",),
    ]
    assert events == expected

    # 重复清理不得抛异常或产生重复副作用
    _finalize_runtime(**kwargs)
    assert events == expected
    assert worker.stop_calls == 2


def test_finalize_runtime_continues_after_failures_and_handles_partial_state():
    from heartwidget.application.bootstrap import _finalize_runtime

    attempts = []

    class FailingBridge:
        def close(self):
            attempts.append("bridge.close")
            raise RuntimeError("bridge close failed")

    class FailingController:
        def stop(self):
            attempts.append("controller.stop")
            raise RuntimeError("controller stop failed")

    class FailingWorker:
        def stop(self, timeout=5.0):
            attempts.append(("worker.stop", timeout))
            raise RuntimeError("worker stop failed")

    class FailingRuntime:
        def close(self):
            attempts.append("runtime.close")
            raise RuntimeError("runtime close failed")

    class GoodMusic:
        def shutdown(self):
            attempts.append("zone_music.shutdown")

    def cleanup():
        attempts.append("cleanup_single_instance")

    _finalize_runtime(
        ble_bridge=FailingBridge(),
        controller=FailingController(),
        worker=FailingWorker(),
        runtime=FailingRuntime(),
        zone_music=GoodMusic(),
        cleanup_single_instance=cleanup,
    )
    assert attempts == [
        "bridge.close",
        "controller.stop",
        ("worker.stop", 5.0),
        "runtime.close",
        "zone_music.shutdown",
        "cleanup_single_instance",
    ]

    # 部分初始化：缺少对象或对象没有清理方法时安全跳过，后续资源仍清理
    attempts.clear()

    class GoodRuntime:
        def close(self):
            attempts.append("runtime.close")

    _finalize_runtime(
        ble_bridge=None,
        controller=object(),
        worker=None,
        runtime=GoodRuntime(),
        zone_music=None,
        cleanup_single_instance=cleanup,
    )
    assert attempts == ["runtime.close", "cleanup_single_instance"]


def _install_bootstrap_fakes(
    monkeypatch, tmp_path, *, fail_window=False, fail_controller_start=False, license_ok=True,
):
    from PySide6 import QtWidgets
    import heartwidget.application.bootstrap as bootstrap_mod
    import heartwidget.application.ble_bridge as ble_bridge_mod
    import heartwidget.audio as audio_mod
    import heartwidget.compute as compute_mod
    import heartwidget.data as data_mod
    import heartwidget.features as features_mod
    import heartwidget.paths as paths_mod
    import heartwidget.single_instance as single_instance_mod
    import heartwidget.ui.aux_theme as aux_theme_mod
    import heartwidget.ui.icons as icons_mod
    import heartwidget.ui.main_window as main_window_mod
    import heartwidget.ui.theme as theme_mod
    import heartwidget.ui.tray as tray_mod
    import heartwidget.ui.win_icon as win_icon_mod

    events = []

    class FakeSignal:
        def connect(self, *args, **kwargs):
            pass

    class FakeQApp:
        def __init__(self, argv=None):
            events.append(("qapp.create",))

        def setApplicationName(self, name):
            pass

        def setQuitOnLastWindowClosed(self, flag):
            pass

        def setWindowIcon(self, icon):
            pass

        def exec(self):
            events.append(("qapp.exec",))
            return 0

        @staticmethod
        def quit():
            events.append(("qapp.quit",))

    class FakeRuntime:
        def __init__(self, **kwargs):
            events.append(("runtime.create",))

        def start_activity_sampler(self, interval=0.5):
            events.append(("runtime.start_activity_sampler", interval))

        def close(self):
            events.append(("runtime.close",))

    class FakeWorker:
        def __init__(self, **kwargs):
            events.append(("worker.create",))

        def start(self):
            events.append(("worker.start",))

        def stop(self, timeout=5.0):
            events.append(("worker.stop", timeout))
            return True

    class FakeMusic:
        def __init__(self, *args, **kwargs):
            events.append(("zone_music.create",))

        def stop(self):
            events.append(("zone_music.stop",))

        def shutdown(self):
            events.append(("zone_music.shutdown",))

    class FakeBridge:
        def __init__(self, worker, runtime, zone_music, *, on_last_address_changed=None):
            events.append(("bridge.create",))

        def on_event(self, event):
            pass

        def on_last_address_changed(self, address):
            pass

        def close(self):
            events.append(("bridge.close",))

    class FakeController:
        def __init__(self, *, last_address=0, on_last_address_changed=None, **kwargs):
            events.append(("controller.create",))

        def subscribe(self, callback):
            pass

        def start(self):
            events.append(("controller.start",))
            if fail_controller_start:
                raise RuntimeError("controller start failed")

        def request_stop(self):
            events.append(("controller.request_stop",))

        def stop(self):
            events.append(("controller.stop",))

    class FakeTimer:
        def stop(self):
            pass

    class FakeMainWindow:
        instances = []

        def __init__(self, **kwargs):
            if fail_window:
                raise RuntimeError("window create failed")
            events.append(("window.create",))
            self._closing = False
            self._timer = FakeTimer()
            self._hotkey_ok = False
            self._hotkey_hwnd = 0
            self._controller = kwargs["controller"]
            self._zone_music = kwargs["zone_music"]
            self._worker = kwargs["worker"]
            self._cfg = kwargs.get("cfg")
            self._preview_cfg = None
            self.cfg = self._cfg
            FakeMainWindow.instances.append(self)

        def setWindowIcon(self, icon):
            pass

        def show(self):
            events.append(("window.show",))

        def hide(self):
            events.append(("window.hide",))

        def register_hotkey(self, spec):
            events.append(("window.register_hotkey",))

        def _save_pos(self):
            events.append(("window.save_pos",))

        def quit_now(self):
            self._quit()

    class FakeTray:
        def __init__(self, icon, window):
            events.append(("tray.create",))
            self.show_requested = FakeSignal()
            self.quit_requested = FakeSignal()
            self.available = True

        def show_icon(self):
            events.append(("tray.show_icon",))

        def hide_icon(self):
            events.append(("tray.hide_icon",))

        def notify(self, *args, **kwargs):
            pass

    class FakeLock:
        def __init__(self):
            events.append(("lock.create",))
            self.owned = False

        def acquire(self):
            self.owned = True
            events.append(("lock.acquire",))
            return True

        def release(self):
            self.owned = False
            events.append(("lock.release",))

    class FakeInstanceSignal:
        def __init__(self):
            events.append(("instance_signal.create",))
            self.activated = FakeSignal()

        def close(self):
            events.append(("instance_signal.close",))

    monkeypatch.setattr(paths_mod, "find_app_root", lambda: tmp_path)
    monkeypatch.setattr(bootstrap_mod, "_ensure_license", lambda root, icon=None: license_ok)
    monkeypatch.setattr(ble_bridge_mod, "BleBridge", FakeBridge)
    monkeypatch.setattr(theme_mod, "ensure_fonts", lambda: None)
    monkeypatch.setattr(icons_mod, "app_icon", lambda: object())
    monkeypatch.setattr(aux_theme_mod, "get_manager", lambda: object())
    monkeypatch.setattr(win_icon_mod, "apply_window_class_icon", lambda *a, **k: None)
    monkeypatch.setattr(QtWidgets, "QApplication", FakeQApp)
    monkeypatch.setattr(audio_mod, "ZoneMusicManager", FakeMusic)
    monkeypatch.setattr(compute_mod, "ComputeWorker", FakeWorker)
    monkeypatch.setattr(data_mod, "AcquisitionController", FakeController)
    monkeypatch.setattr(features_mod, "MonitorRuntime", FakeRuntime)
    monkeypatch.setattr(main_window_mod, "MainWindow", FakeMainWindow)
    monkeypatch.setattr(tray_mod, "TrayIcon", FakeTray)
    monkeypatch.setattr(single_instance_mod, "SingleInstanceLock", FakeLock)
    monkeypatch.setattr(single_instance_mod, "InstanceSignalServer", FakeInstanceSignal)
    monkeypatch.setattr(single_instance_mod, "signal_existing_instance", lambda *a, **k: False)
    return events, bootstrap_mod


def test_bootstrap_window_creation_failure_cleans_created_resources(qapp, tmp_path, monkeypatch):
    events, bootstrap_mod = _install_bootstrap_fakes(monkeypatch, tmp_path, fail_window=True)

    with pytest.raises(RuntimeError, match="window create failed"):
        bootstrap_mod.run(["--test"])

    for created in (
        "runtime.create", "worker.create", "zone_music.create",
        "bridge.create", "controller.create", "instance_signal.create",
    ):
        assert (created,) in events
    assert ("window.create",) not in events
    assert events[-7:] == [
        ("bridge.close",),
        ("controller.stop",),
        ("worker.stop", 5.0),
        ("runtime.close",),
        ("zone_music.shutdown",),
        ("instance_signal.close",),
        ("lock.release",),
    ]
    assert events.count(("lock.release",)) == 1
    assert events.count(("instance_signal.close",)) == 1


def test_bootstrap_controller_start_failure_cleans_worker_and_bridge_first(qapp, tmp_path, monkeypatch):
    events, bootstrap_mod = _install_bootstrap_fakes(
        monkeypatch, tmp_path, fail_controller_start=True,
    )

    with pytest.raises(RuntimeError, match="controller start failed"):
        bootstrap_mod.run(["--test"])

    assert ("worker.start",) in events
    assert ("window.show",) in events
    assert ("window.register_hotkey",) in events
    start_index = events.index(("controller.start",))
    assert events[start_index + 1:] == [
        ("bridge.close",),
        ("controller.stop",),
        ("worker.stop", 5.0),
        ("runtime.close",),
        ("zone_music.shutdown",),
        ("instance_signal.close",),
        ("lock.release",),
    ]
    assert events.count(("lock.release",)) == 1


def test_bootstrap_license_rejection_cleanup_is_idempotent(qapp, tmp_path, monkeypatch):
    events, bootstrap_mod = _install_bootstrap_fakes(
        monkeypatch, tmp_path, license_ok=False,
    )

    assert bootstrap_mod.run(["--test"]) == 0
    assert ("instance_signal.create",) in events
    assert events.count(("instance_signal.close",)) == 1
    assert events.count(("lock.release",)) == 1
    assert ("bridge.create",) not in events
    assert ("runtime.create",) not in events


def test_close_coordinator_closes_secondary_before_bridge_gate_and_shutdown(qapp, tmp_path):
    from heartwidget.application.bootstrap import _shutdown_aware_main_window_class
    from heartwidget.config.position import PositionStore
    from heartwidget.config.settings import BgCfg
    from heartwidget.ui.close_flow import CloseCoordinator
    from heartwidget.ui.dialogs.close_dialog import CloseChoiceDialog
    from heartwidget.ui.main_window import MainWindow

    events = []

    class FakeQApp:
        @staticmethod
        def quit():
            events.append(("qapp.quit",))

    class FakeController:
        def request_stop(self):
            events.append(("controller.request_stop",))

    class FakeMusic:
        def shutdown(self):
            events.append(("zone_music.shutdown",))

    class FakeWorker:
        def stop(self):
            events.append(("worker.stop",))

    class FakeTray:
        available = True

        def hide_icon(self):
            events.append(("tray.hide_icon",))

    class DlgQuit:
        def __init__(self, parent):
            pass

        def exec(self):
            return CloseChoiceDialog.RESULT_QUIT

    (tmp_path / "用户数据").mkdir()
    store = PositionStore(tmp_path / "用户数据" / "position.ini")
    window_cls = _shutdown_aware_main_window_class(MainWindow, FakeQApp)
    win = window_cls(
        cfg=BgCfg(),
        cfg_path=tmp_path / "用户数据" / "background.ini",
        pos_store=store,
        controller=FakeController(),
        worker=FakeWorker(),
        zone_music=FakeMusic(),
        root=tmp_path,
        on_shutdown_start=lambda: events.append(("bridge.close",)),
    )
    win._save_pos = lambda: events.append(("save_pos",))
    original_hide = win.hide
    win.hide = lambda: (events.append(("window.hide",)), original_hide())

    coordinator = CloseCoordinator(
        win,
        FakeTray(),
        close_others=lambda: events.append(("close_secondary",)),
        on_quit=win.quit_now,
        dialog_factory=DlgQuit,
    )
    coordinator.request_close()
    assert events == [
        ("close_secondary",),
        ("tray.hide_icon",),
        ("save_pos",),
        ("bridge.close",),
        ("controller.request_stop",),
        ("zone_music.shutdown",),
        ("worker.stop",),
        ("window.hide",),
        ("qapp.quit",),
    ]

    win._timer.stop()
    win.deleteLater()
    qapp.processEvents()