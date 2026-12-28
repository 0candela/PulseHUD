"""蓝牙后端的抽象接口与公共数据类型。

AcquisitionController 只依赖这里的 BleBackend 抽象：
  * 生产环境注入 BleakBackend（真实 bleak 实现）；
  * 单元测试注入 FakeBackend（tests/conftest.py），无需真实蓝牙即可验证整个状态机。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Advertisement:
    """一条 BLE 广播（由后端从 bleak 的 device + AdvertisementData 归一化而来）。"""

    address: int
    name: str
    rssi: int
    service_uuids: tuple[str, ...] = ()
    manufacturer_ids: tuple[int, ...] = ()
    # 部分设备把 0x180D 放在 Service Data 里而不是 Service UUIDs 列表里
    service_data_uuids: tuple[str, ...] = ()


class BleError(Exception):
    """底层蓝牙操作失败。str(exc) 是给用户看的中文原因（对应 C# 里 ex.Message 的文案）。"""

    def __init__(self, message: str, *, kind: str = "error") -> None:
        super().__init__(message)
        self.kind = kind


class BleUnavailableError(BleError):
    """蓝牙适配器不可用 / 扫描启动失败（对应 C# StartScan 的 catch → “蓝牙未开启”）。"""

    def __init__(self, message: str = "蓝牙不可用") -> None:
        super().__init__(message, kind="unavailable")


class BleBackend(ABC):
    """蓝牙后端抽象（所有 async 方法都在控制器的事件循环线程里被调用）。"""

    @abstractmethod
    async def start_scan(self, callback: Callable[[Advertisement], None]) -> None:
        """开始主动扫描；每收到一条广播调用 callback(Advertisement)。失败抛 BleUnavailableError。"""

    @abstractmethod
    async def stop_scan(self) -> None:
        """停止扫描（幂等，不抛异常）。"""

    @abstractmethod
    async def connect(
        self,
        address: int,
        on_value: Callable[[bytes], None],
        on_disconnect: Callable[[str], None],
    ) -> str:
        """连接设备、校验心率服务 0x180D / 特征 0x2A37 并订阅通知。

        返回设备名（可能为空字符串，由控制器兜底成「小米手环」）。
        失败抛 BleError，消息与 C# Connect 的中文提示一致：
          找不到设备 / 蓝牙响应超时 / 读取服务失败，可能被手机占用 /
          设备没有心率服务 / 没有心率测量特征 / 订阅心率失败
        on_value 收到的是 0x2A37 的原始负载 bytes；on_disconnect 仅在「连接期间意外断开」时调用，
        参数是中文断开原因（如「意外断开」「心率读取连续失败」）。
        """

    @abstractmethod
    async def disconnect(self) -> None:
        """主动断开并释放连接（幂等；主动断开不应触发 on_disconnect）。"""