"""AcquisitionController 状态机测试（FakeBackend 驱动，不需要真实蓝牙）。"""

import time

import pytest

from conftest import events_of, wait_until
from heartwidget.data.models import (
    ConnectedEvent,
    DisconnectedEvent,
    HeartRateEvent,
    PanelMessageChanged,
    SampleRejectedEvent,
    StatusChanged,
)
from heartwidget.data.protocol import HEART_RATE_SERVICE_UUID


def _start_and_scan(harness, **overrides):
    h = harness(**overrides)
    h.controller.start()
    assert wait_until(lambda: h.backend.scan_starts >= 1)
    assert wait_until(lambda: h.backend.loop is not None)
    return h


def _connect_via_adv(harness, address=0x010203040506, name="Xiaomi Smart Band 10", **overrides):
    h = _start_and_scan(harness, **overrides)
    h.backend.emit_adv(address, name=name, rssi=-52)
    assert wait_until(lambda: h.controller.snapshot().connected)
    return h


# ---------------------------------------------------------------- 启动 / 扫描
def test_start_creates_thread_and_scans(harness):
    h = harness()
    assert not h.controller.running
    h.controller.start()
    assert h.controller.running
    assert wait_until(lambda: h.backend.scan_starts == 1)
    snap = h.controller.snapshot()
    assert snap.status == "等待手环广播…"
    assert not snap.connected and not snap.busy and not snap.panel_open
    assert snap.device_name == "心率设备"
    assert snap.hr == 0 and snap.history == ()


def test_non_qualifying_advertisement_is_ignored(harness):
    h = _start_and_scan(harness)
    h.backend.emit_adv(0x112233445566, name="Mi TV", rssi=-70)
    time.sleep(0.08)
    assert h.backend.connect_attempts == []
    assert h.controller.snapshot().status == "等待手环广播…"


def test_auto_connect_flow_on_qualifying_advertisement(harness):
    h = harness()
    h.controller.start()
    assert wait_until(lambda: h.backend.scan_callback is not None)

    h.backend.emit_adv(0xAABBCCDDEEFF, name="Xiaomi Smart Band 10", rssi=-48)
    assert wait_until(lambda: h.controller.snapshot().connected)

    snap = h.controller.snapshot()
    assert snap.status == "已连接"
    assert snap.busy is False
    assert snap.device_name == "Xiaomi Smart Band 10 Pro 16BD"
    assert snap.last_address == 0xAABBCCDDEEFF
    assert h.backend.connect_attempts == [0xAABBCCDDEEFF]
    assert h.last_addrs == [0xAABBCCDDEEFF]

    statuses = [e.status for e in events_of(h.events, StatusChanged)]
    assert statuses[0] == "连接中…"
    assert statuses[-1] == "已连接"
    connected = events_of(h.events, ConnectedEvent)
    assert len(connected) == 1
    assert connected[0].device_name == "Xiaomi Smart Band 10 Pro 16BD"
    assert connected[0].address == 0xAABBCCDDEEFF


def test_empty_device_name_falls_back_to_generic_heart_device(harness):
    h = _start_and_scan(harness)
    h.backend.connect_result = ("ok", "")
    h.backend.emit_adv(0x010203040506, name="Mi Band 8", rssi=-40)
    assert wait_until(lambda: h.controller.snapshot().connected)
    assert h.controller.snapshot().device_name == "心率设备"


@pytest.mark.parametrize(
    "adv_kwargs",
    [
        dict(name="", service_uuids=(HEART_RATE_SERVICE_UUID.upper(),)),
        dict(name="", manufacturer_ids=(343,)),
        dict(name="HRM-123"),
        dict(name="小米手环 10"),
        dict(name="Mi Band"),
    ],
)
def test_each_qualification_rule_triggers_auto_connect(harness, adv_kwargs):
    h = _start_and_scan(harness)
    h.backend.emit_adv(0x010203040506, rssi=-45, **adv_kwargs)
    assert wait_until(lambda: h.controller.snapshot().connected)
    assert h.backend.connect_attempts == [0x010203040506]


# ---------------------------------------------------------------- 心率数据链路
def test_heart_rate_samples_filtered_and_recorded(harness):
    h = _connect_via_adv(harness)

    h.backend.emit_hr(bytes([0x00, 72]))
    assert wait_until(lambda: h.controller.snapshot().hr == 72)

    h.backend.emit_hr(bytes([0x00, 73]))
    assert wait_until(lambda: len(h.controller.snapshot().history) == 2)

    # 越界值（>230）被硬范围过滤，与 C# 一致
    h.backend.emit_hr(bytes([0x00, 250]))
    assert wait_until(
        lambda: any(isinstance(e, SampleRejectedEvent) and e.reason == "above_max" for e in h.events)
    )

    # 单次跳变尖刺被拒，不污染 hr / 曲线
    h.backend.emit_hr(bytes([0x00, 180]))
    assert wait_until(
        lambda: any(isinstance(e, SampleRejectedEvent) and e.reason == "jump" for e in h.events)
    )
    assert h.controller.snapshot().hr == 73
    assert h.controller.snapshot().history == (72, 73)

    # 正常样本回来后照常放行
    h.backend.emit_hr(bytes([0x00, 74]))
    assert wait_until(lambda: h.controller.snapshot().hr == 74)

    # uint16 格式（flags bit0=1）走小端解析
    h.backend.emit_hr(bytes([0x01, 75, 0x00]))
    assert wait_until(lambda: h.controller.snapshot().hr == 75)

    snap = h.controller.snapshot()
    assert snap.history == (72, 73, 74, 75)
    assert snap.last_beat_wall is not None

    samples = [e.sample for e in events_of(h.events, HeartRateEvent)]
    assert [s.bpm for s in samples] == [72, 73, 74, 75]
    assert samples[0].raw == bytes([0x00, 72])
    assert samples[0].sensor_contact is None

    # 截断的垃圾负载直接忽略，不产生任何事件
    before = len(events_of(h.events, HeartRateEvent))
    h.backend.emit_hr(b"\x01\x48")
    time.sleep(0.05)
    assert len(events_of(h.events, HeartRateEvent)) == before


def test_history_is_capped_at_90(harness):
    h = _connect_via_adv(harness)
    for i in range(100):
        h.backend.emit_hr(bytes([0x00, 70 + (i % 3)]))
    # 队列还在异步消费：等满 90 条且最后一条已处理完，避免在第 90 条时提前返回
    assert wait_until(
        lambda: len(h.controller.snapshot().history) == 90
        and h.controller.snapshot().hr == 70 + (99 % 3)
    )
    snap = h.controller.snapshot()
    assert len(snap.history) == 90
    assert snap.hr == 70 + (99 % 3)


def test_sensor_contact_and_rr_are_exposed_on_sample(harness):
    h = _connect_via_adv(harness)
    h.backend.emit_hr(bytes([0x1E, 80, 0x34, 0x12, 0x00, 0x04]))  # contact=3, energy, rr=1024
    assert wait_until(lambda: h.controller.snapshot().hr == 80)
    sample = events_of(h.events, HeartRateEvent)[-1].sample
    assert sample.sensor_contact is True
    assert sample.energy_expended == 0x1234
    assert sample.rr_intervals_ms == (1000.0,)


# ---------------------------------------------------------------- 断开 / 重连
def test_disconnect_marks_status_and_retries_scan(harness):
    h = _connect_via_adv(harness, retry_delay=0.1)
    starts_before = h.backend.scan_starts

    h.backend.simulate_disconnect()
    assert wait_until(lambda: h.controller.snapshot().status == "已断开，重新搜索…")
    assert h.controller.snapshot().connected is False
    assert len(events_of(h.events, DisconnectedEvent)) == 1

    # 5 秒重试定时器（这里缩成 0.1s）到点后重新扫描
    assert wait_until(lambda: h.backend.scan_starts > starts_before, timeout=3)
    assert wait_until(lambda: h.controller.snapshot().status == "等待手环广播…")


def test_reconnect_resets_hr_history_and_filter(harness):
    h = _connect_via_adv(harness, retry_delay=0.1)
    h.backend.emit_hr(bytes([0x00, 72]))
    h.backend.emit_hr(bytes([0x00, 73]))
    assert wait_until(lambda: h.controller.snapshot().history == (72, 73))
    starts_before = h.backend.scan_starts

    h.backend.simulate_disconnect()
    assert wait_until(lambda: h.backend.scan_starts > starts_before, timeout=3)

    h.backend.emit_adv(0x010203040506, name="Xiaomi Smart Band 10", rssi=-50)
    assert wait_until(lambda: h.controller.snapshot().connected)
    snap = h.controller.snapshot()
    assert snap.hr == 0
    assert snap.history == ()
    # 重连后第一个样本直接放行（滤波基线已在连接成功时 reset）
    h.backend.emit_hr(bytes([0x00, 150]))
    assert wait_until(lambda: h.controller.snapshot().hr == 150)


# ---------------------------------------------------------------- 自动直连上次设备
def test_auto_direct_connect_to_last_address(harness):
    last = 0xAABBCCDDEEFF
    h = harness(last_address=last, auto_direct_delay=0.08)
    h.controller.start()
    assert wait_until(lambda: h.controller.snapshot().connected, timeout=3)
    assert h.backend.connect_attempts == [last]
    snap = h.controller.snapshot()
    assert snap.status == "已连接"
    assert snap.last_address == last
    statuses = [e.status for e in events_of(h.events, StatusChanged)]
    assert "正在连接上次的手环…" in statuses


def test_auto_direct_connect_failure_falls_back_to_scanning(harness):
    last = 0xAABBCCDDEEFF
    h = harness(last_address=last, auto_direct_delay=0.08)
    h.backend.connect_result = ("error", "找不到设备")
    h.controller.start()
    assert wait_until(lambda: len(h.backend.connect_attempts) == 1, timeout=3)
    assert wait_until(lambda: h.backend.scan_starts >= 2, timeout=3)
    assert wait_until(lambda: h.controller.snapshot().status == "等待手环广播…")
    snap = h.controller.snapshot()
    assert not snap.connected and not snap.busy
    # 每次启动只自动直连一次
    time.sleep(0.15)
    assert len(h.backend.connect_attempts) == 1


def test_connect_to_auto_failure_shows_truncated_status(harness):
    """ConnectToAuto 失败：状态栏显示 Short(ex.Message)（空→连接失败，超过 14 字符截断）。"""
    h = _start_and_scan(harness, retry_delay=0.1)
    h.backend.connect_result = ("error", "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    h.backend.emit_adv(0x010203040506, name="Mi Band 8", rssi=-40)
    assert wait_until(lambda: any(e.status == "ABCDEFGHIJKLMN" for e in events_of(h.events, StatusChanged)))
    assert h.controller.snapshot().connected is False
    assert h.controller.snapshot().busy is False


# ---------------------------------------------------------------- 设备选择页
def test_device_panel_lists_devices_sorted_and_blocks_auto_connect(harness):
    h = _start_and_scan(harness)
    h.controller.open_device_panel()
    assert wait_until(lambda: h.controller.snapshot().panel_open)
    assert h.controller.snapshot().panel_message == "正在扫描附近设备…"
    assert wait_until(lambda: h.backend.scan_starts >= 2)  # 打开面板时重新 StartScan

    h.backend.emit_adv(0x111111111111, name="Xiaomi Smart Band 10", rssi=-60)
    h.backend.emit_adv(0x222222222222, name="HRM-abc", rssi=-40)
    h.backend.emit_adv(0x333333333333, name="Some TV", rssi=-20)       # 不像手环/手表 → 屏蔽
    h.backend.emit_adv(0x444444444444, name="Mi Band 9", rssi=-86)     # 太远（<-80 dBm）→ 屏蔽
    h.backend.emit_adv(0x555555555555, name="OPPO Watch 3 Pro", rssi=-50)
    assert wait_until(lambda: len(h.controller.visible_devices()) == 3)

    devices = h.controller.visible_devices()
    # 只保留像手环/手表且信号够近的设备，按 RSSI 从强到弱（离得最近）排序
    assert [d.address for d in devices] == [0x222222222222, 0x555555555555, 0x111111111111]
    assert [d.rssi for d in devices] == [-40, -50, -60]
    assert all(d.qualifies for d in devices)
    assert h.controller.snapshot().panel_message == "选择要连接的设备"
    time.sleep(0.05)
    assert h.backend.connect_attempts == []   # 面板打开时绝不自动连接

    # 点选列表里的设备 → 连接成功 → 面板自动关闭
    h.controller.connect_to(0x111111111111)
    assert wait_until(lambda: h.controller.snapshot().connected)
    snap = h.controller.snapshot()
    assert snap.panel_open is False
    assert snap.status == "已连接"
    assert h.backend.connect_attempts == [0x111111111111]


def test_panel_names_for_unnamed_devices_and_15s_ttl(harness):
    last = 0x999999999999
    h = _start_and_scan(harness, last_address=last, device_visible_ttl=0.3)
    h.controller.open_device_panel()
    assert wait_until(lambda: h.controller.snapshot().panel_open and h.backend.scan_callback is not None)

    h.backend.emit_adv(last, name="", rssi=-55)
    h.backend.emit_adv(0x888888888888, name="", rssi=-70, service_uuids=(HEART_RATE_SERVICE_UUID,))
    assert wait_until(lambda: len(h.controller.visible_devices()) == 2)
    names = {d.address: d.name for d in h.controller.visible_devices()}
    assert names[last] == "上次的心率设备"
    assert names[0x888888888888] == "心率设备"

    # 超过 TTL（测试里缩成 0.3s）没有再出现 → 自动从列表消失
    assert wait_until(lambda: h.controller.visible_devices() == [], timeout=2)


def test_rescan_clears_device_list(harness):
    h = _start_and_scan(harness)
    h.controller.open_device_panel()
    assert wait_until(lambda: h.controller.snapshot().panel_open and h.backend.scan_callback is not None)
    h.backend.emit_adv(0x111111111111, name="Mi Band 8", rssi=-60)
    assert wait_until(lambda: len(h.controller.visible_devices()) == 1)

    starts_before = h.backend.scan_starts
    h.controller.rescan()
    assert wait_until(lambda: h.controller.visible_devices() == [])
    assert wait_until(lambda: h.backend.scan_starts > starts_before)
    assert h.controller.snapshot().panel_message == "正在扫描附近设备…"


def test_connect_to_failure_shows_short_reason_and_rescans(harness):
    h = _start_and_scan(harness)
    h.backend.connect_result = ("error", "蓝牙响应超时")
    h.controller.open_device_panel()
    assert wait_until(lambda: h.controller.snapshot().panel_open and h.backend.scan_callback is not None)
    h.backend.emit_adv(0xABC, name="Mi Band 8", rssi=-50)
    assert wait_until(lambda: len(h.controller.visible_devices()) == 1)

    starts_before = h.backend.scan_starts
    h.controller.connect_to(0xABC)
    assert wait_until(lambda: h.controller.snapshot().panel_message == "连接失败：蓝牙响应超时")
    assert wait_until(lambda: h.backend.scan_starts > starts_before)
    snap = h.controller.snapshot()
    assert snap.panel_open is True
    assert snap.connected is False and snap.busy is False
    messages = [e.message for e in events_of(h.events, PanelMessageChanged)]
    assert "连接中…" in messages
    assert "连接失败：蓝牙响应超时" in messages


# ---------------------------------------------------------------- 右键「连接 / 换设备」
def test_manual_connect_without_last_address_only_opens_panel(harness):
    h = _start_and_scan(harness)
    h.controller.manual_connect()
    assert wait_until(lambda: h.controller.snapshot().panel_open)
    assert h.backend.connect_attempts == []
    assert h.controller.snapshot().panel_message == "正在扫描附近设备…"


def test_manual_connect_direct_success(harness):
    last = 0xABCDEF
    h = _start_and_scan(harness, last_address=last)
    h.controller.manual_connect()
    assert wait_until(lambda: h.controller.snapshot().connected)
    snap = h.controller.snapshot()
    assert snap.panel_open is False
    assert snap.last_address == last
    assert h.backend.connect_attempts == [last]
    messages = [e.message for e in events_of(h.events, PanelMessageChanged)]
    assert "正在直接连接上次的设备…" in messages


def test_manual_connect_direct_failure_hints_to_pick_from_list(harness):
    last = 0xABCDEF
    h = _start_and_scan(harness, last_address=last)
    h.backend.connect_result = ("error", "找不到设备")
    h.controller.manual_connect()
    assert wait_until(lambda: h.controller.snapshot().panel_message == "上次的设备连不上，从下面的列表选")
    snap = h.controller.snapshot()
    assert snap.panel_open is True
    assert snap.connected is False and snap.busy is False
    messages = [e.message for e in events_of(h.events, PanelMessageChanged)]
    assert "正在直接连接上次的设备…" in messages


# ---------------------------------------------------------------- 看门狗 / 蓝牙不可用 / 停止
def test_watchdog_restarts_scan_when_no_advertisements(harness):
    h = harness(scan_restart_interval=0.12, tick_interval=0.01)
    h.controller.start()
    assert wait_until(lambda: h.backend.scan_starts >= 1)
    assert wait_until(lambda: h.backend.scan_starts >= 3, timeout=3)


def test_scan_unavailable_sets_status_and_retries(harness):
    h = harness(retry_delay=0.08)
    calls = {"n": 0}

    async def broken_start_scan(callback):
        calls["n"] += 1
        raise RuntimeError("Bluetooth off")

    h.backend.start_scan = broken_start_scan  # type: ignore[method-assign]
    h.controller.start()
    assert wait_until(lambda: h.controller.snapshot().status == "蓝牙未开启")
    # 重试定时器到点后会再试（计数增加）；仍然失败就仍然是“蓝牙未开启”
    assert wait_until(lambda: calls["n"] >= 2, timeout=2)
    assert h.controller.snapshot().status == "蓝牙未开启"


def test_scan_unavailable_while_panel_open_shows_panel_message(harness):
    h = harness(retry_delay=30.0)

    async def broken_start_scan(callback):
        raise RuntimeError("off")

    h.backend.start_scan = broken_start_scan  # type: ignore[method-assign]
    h.controller.start()
    h.controller.open_device_panel()
    assert wait_until(
        lambda: h.controller.snapshot().panel_message == "蓝牙不可用，请检查系统蓝牙开关"
    )


def test_stop_terminates_thread_and_backend(harness):
    h = _connect_via_adv(harness)
    assert h.controller.running
    h.controller.stop()
    assert not h.controller.running
    assert h.backend.is_connected is False
    # 停止后调用任何控制接口都不应抛异常
    h.controller.connect_to(0x123456789ABC)
    h.controller.stop()