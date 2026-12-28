"""底层：数据采集层。

模块划分（每一块只做一件事，方便单测与后续迭代）：
  protocol.py        BLE 心率测量特征 0x2A37 的负载解析（纯函数）
  qualification.py   广播是否「像心率设备」的判定 + 地址换算（纯函数）
  filter.py          异常值过滤：25~230 物理范围 + 跳变识别 + 连续确认（纯逻辑）
  source.py          抽象后端接口 BleBackend / 数据结构 Advertisement / 异常 BleError
  bleak_backend.py   bleak 的真实实现（扫描 / 连接 / 校验服务与特征 / 订阅通知 / 断开回调）
  controller.py      AcquisitionController：独立线程 + asyncio 循环驱动完整重连状态机
  models.py          对外数据模型（DeviceInfo / HeartSample / 事件 / 状态快照）
"""

from .controller import AcquisitionController
from .filter import FilterResult, HeartRateFilter
from .models import (
    AcquisitionSnapshot,
    ConnectedEvent,
    DeviceInfo,
    DisconnectedEvent,
    HeartRateEvent,
    HeartSample,
    PanelMessageChanged,
    SampleRejectedEvent,
    StatusChanged,
)
from .profiles import (
    BROADCAST_HINT,
    DEVICE_PROFILES,
    DeviceProfile,
    broadcast_tip_for,
    profile_for_name,
)
from .protocol import (
    HEART_RATE_MEASUREMENT_UUID,
    HEART_RATE_SERVICE_UUID,
    HeartRateMeasurement,
    MAX_VALID_BPM,
    MIN_VALID_BPM,
    parse_heart_rate_measurement,
)
from .source import Advertisement, BleBackend, BleError, BleUnavailableError

__all__ = [
    "AcquisitionController",
    "AcquisitionSnapshot",
    "Advertisement",
    "BROADCAST_HINT",
    "BleBackend",
    "BleError",
    "BleUnavailableError",
    "ConnectedEvent",
    "DEVICE_PROFILES",
    "DeviceInfo",
    "DeviceProfile",
    "DisconnectedEvent",
    "FilterResult",
    "broadcast_tip_for",
    "HEART_RATE_MEASUREMENT_UUID",
    "HEART_RATE_SERVICE_UUID",
    "HeartRateEvent",
    "HeartRateFilter",
    "HeartRateMeasurement",
    "HeartSample",
    "MAX_VALID_BPM",
    "MIN_VALID_BPM",
    "PanelMessageChanged",
    "SampleRejectedEvent",
    "StatusChanged",
    "parse_heart_rate_measurement",
    "profile_for_name",
]