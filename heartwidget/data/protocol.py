"""BLE 心率协议常量与 0x2A37（Heart Rate Measurement）负载解析。"""

from __future__ import annotations

from dataclasses import dataclass

# Bluetooth SIG 标准 UUID
HEART_RATE_SERVICE_UUID = "0000180d-0000-1000-8000-00805f9b34fb"       # 0x180D 心率服务
HEART_RATE_MEASUREMENT_UUID = "00002a37-0000-1000-8000-00805f9b34fb"   # 0x2A37 心率测量特征

# 小米（Xiaomi）厂商自定义数据 Company ID（C# 里写死的 343）
XIAOMI_COMPANY_ID = 343

# 物理合理范围——与 C# V17 OnHrValueChanged 中的 `if (v < 25 || v > 230) return;` 完全一致
MIN_VALID_BPM = 25
MAX_VALID_BPM = 230


def normalize_uuid(value: object) -> str:
    """把 UUID 统一成小写 128 位完整形式（兼容 "180D" / "0x180D" 这类 16 位简写）。"""
    s = str(value).strip().strip("{}").lower()
    if s.startswith("0x"):
        s = s[2:]
    if len(s) == 4:
        return f"0000{s}-0000-1000-8000-00805f9b34fb"
    if len(s) == 8:
        return f"{s}-0000-1000-8000-00805f9b34fb"
    return s


@dataclass(frozen=True)
class HeartRateMeasurement:
    """0x2A37 通知负载解析结果。"""

    bpm: int
    sensor_contact: bool | None = None          # None=设备不支持该字段
    energy_expended: int | None = None
    rr_intervals_ms: tuple[float, ...] = ()


def parse_heart_rate_measurement(data: bytes | bytearray | memoryview) -> HeartRateMeasurement | None:
    """解析 Heart Rate Measurement 特征负载；数据不完整/非法时返回 None。

    按 GATT 规范（与 C# 里 `flags & 1 ? uint16 : uint8` 的取法一致并补齐其余字段）：
      flags bit0    心率值格式：0 = uint8，1 = uint16 小端
      flags bit1-2  传感器接触：0/1 = 不支持，2 = 未检测到，3 = 检测到
      flags bit3    是否带能量消耗字段（uint16 小端）
      flags bit4    是否带 RR 间期字段（若干个 uint16 小端，单位 1/1024 秒）
    """
    if data is None:
        return None
    buf = bytes(data)
    if len(buf) < 2:
        return None
    flags = buf[0]
    i = 1
    if flags & 0x01:
        if len(buf) < i + 2:
            return None
        bpm = buf[i] | (buf[i + 1] << 8)
        i += 2
    else:
        bpm = buf[i]
        i += 1

    contact_bits = (flags >> 1) & 0x03
    if contact_bits == 3:
        contact: bool | None = True
    elif contact_bits == 2:
        contact = False
    else:
        contact = None

    energy: int | None = None
    if flags & 0x08:
        if len(buf) < i + 2:
            return None
        energy = buf[i] | (buf[i + 1] << 8)
        i += 2

    rr: list[float] = []
    if flags & 0x10:
        while i + 2 <= len(buf):
            raw = buf[i] | (buf[i + 1] << 8)
            rr.append(raw * 1000.0 / 1024.0)
            i += 2

    return HeartRateMeasurement(
        bpm=bpm,
        sensor_contact=contact,
        energy_expended=energy,
        rr_intervals_ms=tuple(rr),
    )