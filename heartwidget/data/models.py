"""底层对外数据模型与事件定义。"""

from __future__ import annotations

from dataclasses import dataclass

# C# Widget.hist：最多保留 90 个有效心率样本（对应最近约 90 秒的曲线）
HISTORY_LENGTH = 90


@dataclass(frozen=True)
class DeviceInfo:
    """设备选择页里的一个候选设备（对应 C# Widget.DevInfo）。"""

    address: int            # 48 位蓝牙地址（整数，与 position.ini 第 4 项 lastAddr 同格式）
    name: str               # 显示名：本地名；本地名为空时为「上次的心率设备」/「心率设备」
    rssi: int               # 信号强度 dBm
    seen: float             # time.monotonic() 时间戳；超过 15 秒未再出现即从列表消失
    qualifies: bool         # 对应 C# DevInfo.Xiaomi：小米厂商数据 / 名称关键字 / 心率服务 / 上次地址
    is_last: bool = False   # 是否为上次连接过的设备


@dataclass(frozen=True)
class HeartSample:
    """一个通过异常值过滤的有效心率样本（上层 UI 与中层 HRV 都消费它）。"""

    bpm: int
    timestamp: float                              # time.time() 墙钟秒
    mono: float                                   # time.monotonic() 秒（用于间隔/滑动窗口计算）
    sensor_contact: bool | None = None            # 0x2A37 flags 里的传感器接触状态
    energy_expended: int | None = None            # 能量消耗（若设备上报）
    rr_intervals_ms: tuple[float, ...] = ()       # RR 间期毫秒（若设备上报；小米手环广播通常不带）
    raw: bytes = b""                              # 原始负载


@dataclass(frozen=True)
class AcquisitionSnapshot:
    """线程安全的状态快照，字段与 C# Widget 里同名概念一一对应。"""

    status: str                      # 对应 C# status：主界面状态文字
    panel_message: str               # 对应 C# panelMsg：设备选择页提示
    panel_open: bool                 # 对应 C# showPanel
    connected: bool
    busy: bool
    device_name: str                 # 对应 C# devName
    last_address: int                # 对应 C# lastAddr
    hr: int                          # 最近一个有效心率；0 = 尚无读数（UI 显示 "--"）
    history: tuple[int, ...]         # 对应 C# hist：最近 <=90 个有效样本
    last_beat_wall: float | None     # 对应 C# lastBeat：最后一次收到有效心率的 time.time()


# ---------------- 事件（AcquisitionController.subscribe 回调收到的对象） ----------------

@dataclass(frozen=True)
class StatusChanged:
    status: str


@dataclass(frozen=True)
class PanelMessageChanged:
    message: str


@dataclass(frozen=True)
class ConnectedEvent:
    device_name: str
    address: int


@dataclass(frozen=True)
class DisconnectedEvent:
    reason: str = "意外断开"


@dataclass(frozen=True)
class HeartRateEvent:
    sample: HeartSample


@dataclass(frozen=True)
class SampleRejectedEvent:
    raw_bpm: int
    reason: str  # "below_min" | "above_max" | "jump"