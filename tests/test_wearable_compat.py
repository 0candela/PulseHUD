"""主流手环 / 手表心率广播兼容测试（含小米手环 10 与通用 HRS 设备）。"""

import asyncio
import time
from types import SimpleNamespace

import pytest

from conftest import wait_until
from heartwidget.data import bleak_backend
from heartwidget.data.bleak_backend import (
    BleakBackend,
    find_heart_rate_characteristic,
    resolve_device_name,
)
from heartwidget.data.profiles import broadcast_tip_for, profile_for_name
from heartwidget.data.protocol import HEART_RATE_MEASUREMENT_UUID, HEART_RATE_SERVICE_UUID
from heartwidget.data.qualification import advertisement_qualifies, name_matches_keyword
from heartwidget.data.source import BleError


# ------------------------------------------------------------------ 小米手环 10
@pytest.mark.parametrize("name", [
    "Xiaomi Smart Band 10",
    "Xiaomi Smart Band 10 Pro 16BD",
    "Xiaomi Band 10",
    "小米手环 10",
    "小米手环10",
])
def test_xiaomi_smart_band_10_qualifies(name):
    assert name_matches_keyword(name)
    assert advertisement_qualifies(name=name)
    assert profile_for_name(name).key == "xiaomi-smart-band-10"


def test_xiaomi_band_10_tip_mentions_share_hr_and_settings():
    tip = broadcast_tip_for("Xiaomi Smart Band 10")
    assert "Share HR" in tip and "心率广播" in tip and "设置" in tip
    assert "Xiaomi Smart Band 10" in tip


# ------------------------------------------------------------------ 主流品牌 / 型号
@pytest.mark.parametrize("name, display_part", [
    ("HUAWEI WATCH GT 4", "华为"),
    ("HUAWEI Band 9", "华为"),
    ("HONOR Band 9", "华为"),
    ("华为手环 9", "华为"),
    ("Galaxy Watch6-ABCD", "三星"),
    ("Galaxy Fit3", "三星"),
    ("Garmin Forerunner 265", "佳明"),
    ("fenix 7 Pro", "佳明"),
    ("vívoactive 5", "佳明"),
    ("Amazfit GTR 4", "Amazfit"),
    ("Zepp Z", "Amazfit"),
    ("vivo WATCH 3", "vivo"),
    ("iQOO Watch GT", "vivo"),
    ("realme Watch 3", "OPPO"),
    ("Redmi Watch 5", "小米"),
    ("OPPO Watch 3 Pro", "OPPO"),
    ("OnePlus Watch 2", "OPPO"),
    ("Polar H10", "Polar"),
    ("COROS Pace 3", "Polar"),
    ("Suunto Race", "Polar"),
    ("Wahoo TICKR X", "Polar"),
    ("Magene H64", "心率带"),
    ("Coospo H808S", "心率带"),
    ("XOSS Heart Rate Monitor", "心率带"),
    ("Fitbit Charge 6", "Fitbit"),
    ("WHOOP 5.0", "Fitbit"),
    ("Withings ScanWatch", "Fitbit"),
    ("Smart Watch X1", "通用"),
    ("Fitness Tracker 2", "通用"),
])
def test_mainstream_wearable_names_qualify(name, display_part):
    assert name_matches_keyword(name), name
    assert advertisement_qualifies(name=name), name
    p = profile_for_name(name)
    assert p is not None and display_part in p.display, (name, p)


@pytest.mark.parametrize("name", [
    "Mi TV", "Xiaomi TV S Pro", "Some TV", "Some Speaker",
    "OPPO Enco X2", "OPPO Enco Air3", "Redmi Buds 4", "HUAWEI FreeBuds Pro",
    "Apple Watch Series 9", "iPhone 15", "HUAWEI P60", "Xiaomi 14", "Galaxy S24",
])
def test_non_wearable_names_do_not_qualify(name):
    assert not name_matches_keyword(name), name
    assert not advertisement_qualifies(name=name), name


def test_non_wearable_not_rescued_by_xiaomi_manufacturer_id():
    assert not advertisement_qualifies(name="Mi TV", manufacturer_ids=(343,))


# ------------------------------------------------------------------ 通用 HRS 广播识别
def test_service_data_heart_rate_uuid_qualifies():
    assert advertisement_qualifies(service_data_uuids=(HEART_RATE_SERVICE_UUID,))
    assert advertisement_qualifies(service_data_uuids=("180d",))
    assert advertisement_qualifies(service_data_uuids=(HEART_RATE_MEASUREMENT_UUID,))
    assert not advertisement_qualifies(service_data_uuids=("0000180f-0000-1000-8000-00805f9b34fb",))


def test_controller_auto_connects_by_service_data(harness):
    h = harness()
    h.controller.start()
    assert wait_until(lambda: h.backend.scan_callback is not None)
    h.backend.emit_adv(0x010203040507, name="", rssi=-45,
                       service_data_uuids=(HEART_RATE_SERVICE_UUID,))
    assert wait_until(lambda: h.controller.snapshot().connected)
    assert h.backend.connect_attempts == [0x010203040507]


# ------------------------------------------------------------------ 特征选择 / 名称 / 错误映射
class _Char:
    def __init__(self, uuid, props=("notify",)):
        self.uuid = uuid
        self.properties = list(props)


class _Svc:
    def __init__(self, uuid, chars):
        self.uuid = uuid
        self.characteristics = chars


def test_characteristic_prefers_notify_over_readonly_standard_service():
    std_read = _Char(HEART_RATE_MEASUREMENT_UUID, props=("read",))
    vendor_notify = _Char(HEART_RATE_MEASUREMENT_UUID.upper(), props=("notify",))
    services = [
        _Svc(HEART_RATE_SERVICE_UUID, [std_read]),
        _Svc("0000fee0-0000-1000-8000-00805f9b34fb", [vendor_notify]),
    ]
    ch, has_hrs = find_heart_rate_characteristic(services)
    assert ch is vendor_notify and has_hrs is True


def test_characteristic_prefers_standard_service_when_both_notify():
    vendor_notify = _Char(HEART_RATE_MEASUREMENT_UUID, props=("notify",))
    std_notify = _Char(HEART_RATE_MEASUREMENT_UUID, props=("indicate",))
    services = [
        _Svc("0000fee0-0000-1000-8000-00805f9b34fb", [vendor_notify]),
        _Svc(HEART_RATE_SERVICE_UUID, [std_notify]),
    ]
    ch, has_hrs = find_heart_rate_characteristic(services)
    assert ch is std_notify and has_hrs is True


def test_resolve_device_name_falls_back_to_scan_target():
    client = SimpleNamespace(name="")
    target = SimpleNamespace(name="Xiaomi Smart Band 10")
    assert resolve_device_name(client, target) == "Xiaomi Smart Band 10"
    assert resolve_device_name(SimpleNamespace(name="Polar H10"), target) == "Polar H10"
    assert resolve_device_name(SimpleNamespace(name=""), "AA:BB") == ""


@pytest.mark.parametrize("exc, expected_part", [
    (asyncio.TimeoutError(), "超时"),
    (RuntimeError("Access is denied."), "蓝牙不可用"),
    (RuntimeError("Operation already in progress"), "蓝牙正忙"),
    (RuntimeError("Authentication failed"), "配对"),
    (RuntimeError("device is not connected"), "已断开"),
    (RuntimeError("some unknown gatt error"), "读取服务失败"),
])
def test_connect_error_mapping(exc, expected_part):
    assert expected_part in BleakBackend._map_connect_error(exc)


# ------------------------------------------------------------------ BleakBackend 连接流程（假 bleak client）
class _FakeAdv:
    def __init__(self, service_data=None):
        self.local_name = None
        self.rssi = -50
        self.service_uuids = []
        self.manufacturer_data = {}
        self.service_data = service_data or {}


def test_handle_detection_uses_device_name_and_service_data():
    backend = BleakBackend()
    captured = []
    backend._scan_callback = captured.append
    device = SimpleNamespace(address="AA:BB:CC:DD:EE:FF", name="Xiaomi Smart Band 10")
    backend._handle_detection(device, _FakeAdv(service_data={HEART_RATE_SERVICE_UUID: b"\x00"}))
    assert len(captured) == 1
    adv = captured[0]
    assert adv.name == "Xiaomi Smart Band 10"
    assert adv.service_data_uuids == (HEART_RATE_SERVICE_UUID,)


def test_bleak_backend_read_only_device_uses_polling(monkeypatch):
    values = []

    class FakeChar:
        uuid = HEART_RATE_MEASUREMENT_UUID
        properties = ["read"]

    class FakeSvc:
        uuid = HEART_RATE_SERVICE_UUID
        characteristics = [FakeChar()]

    class FakeClient:
        def __init__(self, target, disconnected_callback=None, timeout=0):
            self.name = ""
            self.services = [FakeSvc()]
            self.started_notify = False
            self.reads = 0

        async def connect(self):
            return True

        async def disconnect(self):
            return True

        async def start_notify(self, characteristic, callback):
            self.started_notify = True

        async def read_gatt_char(self, characteristic):
            self.reads += 1
            return bytes([0x00, 72])

    monkeypatch.setattr("bleak.BleakClient", FakeClient)
    backend = BleakBackend()
    target = SimpleNamespace(name="Xiaomi Smart Band 10")
    backend._seen_devices[0x112233445566] = target

    async def run():
        name = await backend.connect(0x112233445566, values.append, lambda: None)
        await asyncio.sleep(0.08)
        await backend.disconnect()
        return name

    name = asyncio.run(run())
    assert name == "Xiaomi Smart Band 10"
    assert values and values[0] == bytes([0x00, 72])
    assert backend._poll_task is None


def test_bleak_backend_retries_notify_and_reads_initial(monkeypatch):
    monkeypatch.setattr(bleak_backend, "_NOTIFY_RETRY_DELAY", 0.01)
    values = []
    attempts = {"n": 0}

    class FakeChar:
        uuid = HEART_RATE_MEASUREMENT_UUID
        properties = ["read", "notify"]

    class FakeSvc:
        uuid = HEART_RATE_SERVICE_UUID
        characteristics = [FakeChar()]

    class FakeClient:
        def __init__(self, target, disconnected_callback=None, timeout=0):
            self.name = "Polar H10"
            self.services = [FakeSvc()]

        async def connect(self):
            return True

        async def disconnect(self):
            return True

        async def start_notify(self, characteristic, callback):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise RuntimeError("not ready")

        async def read_gatt_char(self, characteristic):
            return bytes([0x00, 66])

    monkeypatch.setattr("bleak.BleakClient", FakeClient)
    backend = BleakBackend()

    async def run():
        name = await backend.connect(0x112233445577, values.append, lambda: None)
        await backend.disconnect()
        return name

    assert asyncio.run(run()) == "Polar H10"
    assert attempts["n"] == 2
    assert values and values[0] == bytes([0x00, 66])


def test_bleak_backend_auth_error_maps_to_pairing_hint(monkeypatch):
    class BadClient:
        def __init__(self, target, disconnected_callback=None, timeout=0):
            self.name = ""

        async def connect(self):
            raise RuntimeError("Authentication failed")

    monkeypatch.setattr("bleak.BleakClient", BadClient)
    backend = BleakBackend()
    with pytest.raises(BleError) as ei:
        asyncio.run(backend.connect(0x112233445566, lambda _d: None, lambda: None))
    assert "配对" in str(ei.value)


# ------------------------------------------------------------------ 自动连接冷却
def test_auto_connect_skips_device_without_hr_service_and_tries_next(harness):
    bad, good = 0xAAA000000001, 0xBBB000000002
    h = harness(retry_delay=0.1)
    h.controller.start()
    assert wait_until(lambda: h.backend.scan_starts >= 1)

    h.backend.connect_result = ("error", "设备没有心率服务")
    h.backend.emit_adv(bad, name="Xiaomi Smart Band 10", rssi=-50)
    assert wait_until(lambda: len(h.backend.connect_attempts) == 1 and not h.controller.snapshot().busy)
    # 失败后控制器 0.1s 后自动重启扫描，等扫描恢复后再验证冷却逻辑
    assert wait_until(lambda: h.backend.scan_starts >= 2, timeout=2)
    h.backend.emit_adv(bad, name="Xiaomi Smart Band 10", rssi=-50)
    time.sleep(0.05)
    assert h.backend.connect_attempts == [bad]

    # 真正带心率服务/可连接的另一台设备仍能被自动连接
    h.backend.connect_result = ("ok", "Polar H10")
    h.backend.emit_adv(good, name="Polar H10", rssi=-48)
    assert wait_until(lambda: h.controller.snapshot().connected)
    assert h.controller.snapshot().last_address == good
    assert h.backend.connect_attempts == [bad, good]