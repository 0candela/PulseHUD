"""设备筛选与地址换算——逐条对应 C# V17 的 OnAdvertisement 判定。"""

from __future__ import annotations

import re

from .profiles import all_manufacturer_ids, all_name_keywords
from .protocol import (
    HEART_RATE_MEASUREMENT_UUID,
    HEART_RATE_SERVICE_UUID,
    XIAOMI_COMPANY_ID,
    normalize_uuid,
)

# 名称关键字（不区分大小写；中文按原样包含匹配）
# 在 C# OnAdvertisement 原有列表基础上，经 data/profiles.py 追加了主流手环/手表/心率带型号与品类词
NAME_KEYWORDS: tuple[str, ...] = all_name_keywords()
_KNOWN_MANUFACTURER_IDS: frozenset[int] = frozenset((*all_manufacturer_ids(), XIAOMI_COMPANY_ID))

_HR_SERVICE = normalize_uuid(HEART_RATE_SERVICE_UUID)
_HR_MEASUREMENT = normalize_uuid(HEART_RATE_MEASUREMENT_UUID)

# 明确不是穿戴心率设备的广播（电视 / 耳机 / 手机等）：即使厂商数据或品类词误命中也不自动连接
_NON_WEARABLE_RE = re.compile(
    r"\b(tv|television|speaker|soundbar|sound bar|buds|earbuds|freebuds|airpods|enco|"
    r"phone|iphone|ipad|tablet|macbook|laptop|notebook|printer|router|camera|bandlab|"
    r"apple watch)\b",
    re.IGNORECASE,
)
_NON_WEARABLE_CJK = ("电视", "音箱", "耳机", "手机", "平板", "电脑")

# 设备选择页过滤：弱于 -80 dBm 视为离得太远；且只保留「像手环/手表」的合格广播
MIN_DEVICE_RSSI = -80


def name_matches_keyword(name: str) -> bool:
    if not name:
        return False
    lowered = name.lower()
    if _looks_like_non_wearable(lowered):
        return False
    return any(k in lowered for k in NAME_KEYWORDS)


def _looks_like_non_wearable(name: str) -> bool:
    lowered = str(name or "").lower()
    if not lowered:
        return False
    if _NON_WEARABLE_RE.search(lowered):
        return True
    return any(k in lowered for k in _NON_WEARABLE_CJK)


def has_heart_rate_service(service_uuids) -> bool:
    """标准心率服务 0x180D 或心率测量特征 0x2A37 出现在服务列表/服务数据里。"""
    for uuid in service_uuids or ():
        try:
            norm = normalize_uuid(uuid)
        except Exception:
            continue
        if norm in (_HR_SERVICE, _HR_MEASUREMENT):
            return True
    return False


def has_xiaomi_manufacturer_data(manufacturer_ids) -> bool:
    for company_id in manufacturer_ids or ():
        try:
            if int(company_id) == XIAOMI_COMPANY_ID:
                return True
        except (TypeError, ValueError):
            continue
    return False


def has_known_manufacturer_data(manufacturer_ids) -> bool:
    """广播带已知心率穿戴厂商的自定义数据（小米 / 档案里登记的品牌）。"""
    for company_id in manufacturer_ids or ():
        try:
            if int(company_id) in _KNOWN_MANUFACTURER_IDS:
                return True
        except (TypeError, ValueError):
            continue
    return False


def advertisement_qualifies(
    *,
    name: str = "",
    service_uuids=(),
    service_data_uuids=(),
    manufacturer_ids=(),
    address: int = 0,
    last_address: int = 0,
) -> bool:
    """这条广播是否值得自动连接（C# 的 flag || flag2 || flag3 || isLast）。

    命中任意一条即算「像心率设备」：
      * 广播/扫描响应/服务数据里带 0x180D 心率服务或 0x2A37 心率测量 UUID
      * 本地名包含主流手环、手表、心率带品牌或通用穿戴词
      * 广播带小米厂商自定义数据（Company ID 343）
      * 地址等于 position.ini 里保存的上次设备地址
    电视/耳机/手机等明确非穿戴设备名称会先被排除，避免误自动连接。
    """
    if _looks_like_non_wearable(name):
        return False
    if last_address and address == last_address:
        return True
    if has_heart_rate_service(service_uuids) or has_heart_rate_service(service_data_uuids):
        return True
    if name_matches_keyword(name):
        return True
    return has_known_manufacturer_data(manufacturer_ids)


def device_visible(*, qualifies: bool, rssi: int) -> bool:
    """设备选择页是否展示该设备：像手环/手表 + 距离足够近（RSSI ≥ -80 dBm）。"""
    try:
        strength = int(rssi)
    except (TypeError, ValueError):
        return False
    return bool(qualifies) and strength >= MIN_DEVICE_RSSI


def display_name(local_name: str, is_last: bool) -> str:
    """设备选择页里的显示名（C#：空名 → 上次的心率设备 / 心率设备）。"""
    if local_name:
        return local_name
    return "上次的心率设备" if is_last else "心率设备"


def address_to_int(address: str) -> int:
    """'11:22:33:44:55:66' / '112233445566' → 整数（与 position.ini 的 lastAddr 一致）。"""
    s = str(address).strip().replace(":", "").replace("-", "")
    if not s:
        raise ValueError("empty bluetooth address")
    return int(s, 16)


def int_to_address(address: int) -> str:
    """整数 → '11:22:33:44:55:66'（bleak / WinRT 使用的 MAC 字符串形式）。"""
    value = int(address)
    if value < 0 or value > 0xFFFFFFFFFFFF:
        raise ValueError(f"bluetooth address out of range: {address!r}")
    return ":".join(f"{(value >> shift) & 0xFF:02X}" for shift in (40, 32, 24, 16, 8, 0))