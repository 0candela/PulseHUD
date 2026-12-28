"""已知设备档案与广播开启提示（主流手环 / 手表 / 心率带）。

筛选逻辑本身是「通用标准心率服务 0x180D + 品牌/品类名称关键字 + 厂商数据」，
这里把各品牌的名称关键字、厂商 ID、开启心率广播的提示集中管理，
新增手表/手环型号时只改这一处。

兼容原则：只要设备支持标准 BLE Heart Rate Service（0x180D + 0x2A37）并开启
「心率广播 / Share HR / Broadcast HR」，即使不在下面的品牌表里，也会通过
广播里的 0x180D 服务或名称里的 watch/band/手表/手环 等通用词被识别。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DeviceProfile:
    key: str
    display: str
    name_keywords: tuple[str, ...]
    manufacturer_ids: tuple[int, ...] = ()
    broadcast_tip: str = ""


DEVICE_PROFILES: tuple[DeviceProfile, ...] = (
    DeviceProfile(
        key="xiaomi-smart-band-10",
        display="小米手环 10",
        # 广播名常见："Xiaomi Smart Band 10 XXXX"（Pro 版带 Pro）、"小米手环 10"。
        name_keywords=(
            "xiaomi smart band 10", "xiaomi band 10", "smart band 10",
            "小米手环 10", "小米手环10", "小米手環 10", "小米手環10",
        ),
        manufacturer_ids=(343,),
        broadcast_tip=(
            "小米手环 10：在手环应用列表 →「设置」→「心率广播 (Share HR)」→「开启」，"
            "停留在显示 Xiaomi Smart Band 10 XXXX 的页面后再连接；"
            "电脑连接时尽量不要让手机 App 同时占用连接。"
        ),
    ),
    DeviceProfile(
        key="xiaomi-band",
        display="小米 / 红米手环手表",
        name_keywords=(
            "xiaomi smart band", "xiaomi band", "xiaomi watch", "mi band", "miband",
            "mi watch", "redmi watch", "redmi band", "smart band",
            "红米手表", "红米手环", "小米手表", "小米手环",
        ),
        manufacturer_ids=(343,),
        broadcast_tip=(
            "小米 / 红米手环手表：在手环应用列表 → 设置 → 心率广播 (Share HR) → 开启；"
            "旧款不支持心率广播的型号无法通过标准 BLE 连接。"
        ),
    ),
    DeviceProfile(
        key="huawei-honor",
        display="华为 / 荣耀手环手表",
        name_keywords=(
            "huawei band", "huawei watch", "huawei fit", "honor band", "honor watch",
            "honor choice", "华为手环", "华为手表", "荣耀手环", "荣耀手表",
        ),
        broadcast_tip=(
            "华为 / 荣耀：在手环/手表 设置 → 心率广播（或运动 → 心率广播）中开启；"
            "部分型号需在「华为运动健康」设备设置里打开「心率广播」。"
        ),
    ),
    DeviceProfile(
        key="samsung-galaxy-watch",
        display="三星 Galaxy Watch / Fit",
        name_keywords=(
            "galaxy watch", "galaxy fit", "samsung watch", "samsung band",
            "sm-r", "三星手表", "三星手环",
        ),
        broadcast_tip=(
            "三星 Galaxy Watch / Fit：在手表 设置 → 心率广播（或 Samsung Health → 设置 → 心率广播）中开启。"
        ),
    ),
    DeviceProfile(
        key="garmin",
        display="佳明 Garmin",
        name_keywords=(
            "garmin", "forerunner", "fenix", "fēnix", "venu", "vivoactive",
            "vívoactive", "instinct", "epix", "enduro", "tactix", "approach",
            "lily", "vivomove", "vivosmart", "vivosport", "vivolife", "quatix",
            "marq", "descent", "佳明",
        ),
        broadcast_tip=(
            "佳明 Garmin：在手表的 设置 → 传感器与配件 → 心率广播（Broadcast Heart Rate）中开启；"
            "部分机型可用 Connect IQ 的 Broadcast HR 小工具。"
        ),
    ),
    DeviceProfile(
        key="amazfit-zepp",
        display="Amazfit / Zepp",
        name_keywords=("amazfit", "zepp", "华米"),
        broadcast_tip=(
            "Amazfit / Zepp：在手表 设置 → 心率广播（或运动设置 → 心率分享）中开启。"
        ),
    ),
    DeviceProfile(
        key="oppo-watch3",
        display="OPPO / OnePlus / realme 手表手环",
        # 广播名常见："OPPO Watch 3"、"OPPO Watch 3 Pro"、"OPPO Watch3-XXXX"、"OPPO Watch Free"。
        # 只匹配带 Watch/Band 的词，避免把 "OPPO Enco" 耳机误判成心率设备。
        name_keywords=(
            "oppo watch", "oppo-watch", "欧珀手表",
            "oneplus watch", "一加手表", "realme watch", "realme band", "真我手表",
        ),
        broadcast_tip=(
            "OPPO Watch 3 / OPPO / OnePlus / realme：在手表 设置 → 健康/运动 → 开启「心率广播」（运动中心率共享）后再连接。"
        ),
    ),
    DeviceProfile(
        key="vivo-iqoo",
        display="vivo / iQOO 手表手环",
        name_keywords=("vivo watch", "iqoo watch", "vivo band", "vivowatch", "vivo 手表"),
        broadcast_tip="vivo / iQOO：在手表 设置 → 心率广播（或运动健康 App 设备页）中开启。",
    ),
    DeviceProfile(
        key="polar-coros-suunto-wahoo",
        display="Polar / COROS / Suunto / Wahoo",
        name_keywords=(
            "polar", "coros", "suunto", "wahoo", "tickr", "trackr", "高驰", "颂拓", "博能",
        ),
        broadcast_tip=(
            "Polar / COROS / Suunto / Wahoo：在设备或 App 中开启「心率广播 / Broadcast HR」；"
            "Polar H10 等心率带可同时连接多个接收端。"
        ),
    ),
    DeviceProfile(
        key="heart-rate-straps",
        display="心率带 / 通用心率设备",
        name_keywords=(
            "hrm", "heart rate", "heartrate", "pulse", "cardio", "coospo",
            "magene", "xoss", "bryton", "scosche", "rhythm+", "igpsport", "geoid",
            "迈金", "百锐腾", "心率带", "心率",
        ),
        broadcast_tip=(
            "心率带 / 通用心率设备：确认已开启标准蓝牙心率广播（Heart Rate Service 0x180D），"
            "若支持双模请切换到 BLE 模式。"
        ),
    ),
    DeviceProfile(
        key="fitbit-whoop-withings",
        display="Fitbit / WHOOP / Withings",
        name_keywords=("fitbit", "whoop", "withings", "scanwatch", "steel hr"),
        broadcast_tip=(
            "Fitbit / WHOOP / Withings：在设备或 App 中开启「心率广播 / Share HR」；"
            "部分型号（如 Fitbit Charge 6、WHOOP 4.0/5.0）支持标准 BLE 心率广播。"
        ),
    ),
    DeviceProfile(
        key="generic-hrs",
        display="通用手表 / 手环 (0x180D)",
        # 品类通用词放最后兜底，覆盖未列品牌；任何带 0x180D 广播的设备本来就会直接命中。
        name_keywords=(
            "smart watch", "smartwatch", "watch", "手表", "腕表",
            "band", "手环", "fitness", "tracker", "wear", "sport",
        ),
        broadcast_tip=(
            "通用设备：确认已开启标准蓝牙心率广播（Heart Rate Service 0x180D），"
            "部分手表需在运动/健康设置里打开「心率广播 / Broadcast HR」。"
        ),
    ),
)

BROADCAST_HINT = "没看到设备？请确认手环/手表已开启「心率广播」"


def profile_for_name(name: str) -> DeviceProfile | None:
    lowered = (name or "").lower()
    if not lowered:
        return None
    for profile in DEVICE_PROFILES:
        if any(k in lowered for k in profile.name_keywords):
            return profile
    return None


def broadcast_tip_for(name: str) -> str:
    profile = profile_for_name(name)
    return profile.broadcast_tip if profile else BROADCAST_HINT


def all_name_keywords() -> tuple[str, ...]:
    words: list[str] = []
    for profile in DEVICE_PROFILES:
        for k in profile.name_keywords:
            if k not in words:
                words.append(k)
    return tuple(words)


def all_manufacturer_ids() -> tuple[int, ...]:
    ids: list[int] = []
    for profile in DEVICE_PROFILES:
        for mid in profile.manufacturer_ids:
            if mid not in ids:
                ids.append(mid)
    return tuple(ids)