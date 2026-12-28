from heartwidget.data.protocol import (
    HEART_RATE_MEASUREMENT_UUID,
    HEART_RATE_SERVICE_UUID,
    normalize_uuid,
    parse_heart_rate_measurement,
)


def test_parse_uint8_bpm():
    m = parse_heart_rate_measurement(bytes([0x00, 72]))
    assert m is not None
    assert m.bpm == 72
    assert m.sensor_contact is None
    assert m.energy_expended is None
    assert m.rr_intervals_ms == ()


def test_parse_uint16_bpm_little_endian():
    m = parse_heart_rate_measurement(bytes([0x01, 0x2C, 0x01]))  # 0x012C = 300
    assert m is not None and m.bpm == 300


def test_parse_contact_energy_and_rr():
    # flags = 0b0001_1110：uint8、接触=3(检测到)、能量=有、RR=有
    data = bytes([0x1E, 80, 0x34, 0x12, 0x00, 0x04])
    m = parse_heart_rate_measurement(data)
    assert m is not None
    assert m.bpm == 80
    assert m.sensor_contact is True
    assert m.energy_expended == 0x1234
    assert m.rr_intervals_ms == (1000.0,)  # 0x0400 = 1024 → 1024/1024 s = 1000 ms


def test_parse_multiple_rr_intervals():
    # flags = 0b0001_0000：uint8 + RR；RR 原始值 1024、512 → 1000 ms、500 ms
    data = bytes([0x10, 60, 0x00, 0x04, 0x00, 0x02])
    m = parse_heart_rate_measurement(data)
    assert m is not None
    assert m.bpm == 60
    assert m.rr_intervals_ms == (1000.0, 500.0)


def test_contact_bits():
    assert parse_heart_rate_measurement(bytes([0x00, 70])).sensor_contact is None      # bits=0 不支持
    assert parse_heart_rate_measurement(bytes([0x04, 70])).sensor_contact is False     # bits=2 未检测到
    assert parse_heart_rate_measurement(bytes([0x06, 70])).sensor_contact is True      # bits=3 检测到


def test_invalid_or_truncated_payload_returns_none():
    assert parse_heart_rate_measurement(b"") is None
    assert parse_heart_rate_measurement(b"\x00") is None
    assert parse_heart_rate_measurement(b"\x01\x48") is None       # 声明 uint16 却只有 1 字节
    assert parse_heart_rate_measurement(b"\x08\x48\x00") is None   # 声明有能量字段但缺失
    assert parse_heart_rate_measurement(b"\x00\x48\x00") is not None  # 多余的尾字节不影响解析


def test_normalize_uuid_forms():
    assert normalize_uuid("180D") == HEART_RATE_SERVICE_UUID
    assert normalize_uuid("0x180d") == HEART_RATE_SERVICE_UUID
    assert normalize_uuid("{00002A37-0000-1000-8000-00805F9B34FB}") == HEART_RATE_MEASUREMENT_UUID
    assert normalize_uuid(HEART_RATE_SERVICE_UUID.upper()) == HEART_RATE_SERVICE_UUID