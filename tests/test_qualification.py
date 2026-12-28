from heartwidget.data.protocol import HEART_RATE_SERVICE_UUID
from heartwidget.data.qualification import (
    MIN_DEVICE_RSSI,
    address_to_int,
    advertisement_qualifies,
    device_visible,
    display_name,
    int_to_address,
    name_matches_keyword,
)


def test_name_keywords_case_insensitive():
    for name in [
        "Mi Band 8", "小米手环 10", "HRM-Pro", "Polar H10", "GARMIN HRM",
        "COROS POD", "Amazfit Band 7", "ZEPP", "HUAWEI Band", "Honor Band",
        "华为手环", "荣耀手环", "心率带",
    ]:
        assert name_matches_keyword(name), name
    for name in ["", "Mi TV", "iPhone", "Some Speaker"]:
        assert not name_matches_keyword(name), name


def test_qualifies_by_xiaomi_manufacturer_id():
    assert advertisement_qualifies(manufacturer_ids=(343,))
    assert not advertisement_qualifies(manufacturer_ids=(76, 6))


def test_qualifies_by_heart_rate_service_uuid():
    assert advertisement_qualifies(service_uuids=(HEART_RATE_SERVICE_UUID.upper(),))
    assert advertisement_qualifies(service_uuids=("180D",))
    assert not advertisement_qualifies(service_uuids=("0000180f-0000-1000-8000-00805f9b34fb",))


def test_qualifies_by_last_address_even_without_name():
    assert advertisement_qualifies(address=0x112233445566, last_address=0x112233445566)
    assert not advertisement_qualifies(address=0x112233445566, last_address=0x665544332211)
    assert not advertisement_qualifies(address=0x112233445566, last_address=0)


def test_device_visible_filters_non_band_and_far_signal():
    assert MIN_DEVICE_RSSI == -80
    assert device_visible(qualifies=True, rssi=-80)
    assert not device_visible(qualifies=True, rssi=-81)
    assert not device_visible(qualifies=False, rssi=-20)
    assert not device_visible(qualifies=True, rssi="bad")


def test_display_name_fallback():
    assert display_name("Xiaomi Smart Band 10", is_last=True) == "Xiaomi Smart Band 10"
    assert display_name("", is_last=True) == "上次的心率设备"
    assert display_name("", is_last=False) == "心率设备"


def test_address_conversion_round_trip_with_generic_test_value():
    # 通用测试数据：验证十进制整数与 MAC / 无分隔十六进制格式的往返转换
    assert int_to_address(18838586676582) == "11:22:33:44:55:66"
    assert address_to_int("11:22:33:44:55:66") == 18838586676582
    assert address_to_int("11:22:33:44:55:66") == 18838586676582
    assert address_to_int("112233445566") == 18838586676582