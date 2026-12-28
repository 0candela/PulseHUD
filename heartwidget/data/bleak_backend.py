"""bleak 实现的 BLE 后端（Windows 上 bleak 走 WinRT，与 C# 用的同一套系统蓝牙栈）。

面向市面主流手环 / 手表 / 心率带的标准 BLE 心率广播（HRS 0x180D + 0x2A37）做了兼容：
  * 广播名取 adv.local_name，缺失时回退 device.name；
  * 同时识别 Service UUIDs / Service Data 里的 0x180D / 0x2A37；
  * 0x2A37 可挂在标准 0x180D 服务或厂商自定义服务下，多个候选时优先可 notify/indicate 的；
  * 连接后等待服务发现并重试订阅通知（部分手表刚连上时首包较慢）；
  * 只有 Read 没有 Notify 的心率设备，退化为 1 秒轮询读取；
  * 认证失败 / 蓝牙被占用 / 适配器关闭等错误给出明确中文原因。
"""

from __future__ import annotations

import asyncio
import logging
from typing import Callable

from .protocol import HEART_RATE_MEASUREMENT_UUID, HEART_RATE_SERVICE_UUID, normalize_uuid
from .qualification import address_to_int, int_to_address
from .source import Advertisement, BleBackend, BleError, BleUnavailableError

logger = logging.getLogger(__name__)

_HR_SERVICE = normalize_uuid(HEART_RATE_SERVICE_UUID)
_HR_MEASUREMENT = normalize_uuid(HEART_RATE_MEASUREMENT_UUID)

# 订阅通知重试：个别手表连接后 GATT 表还没就绪，立刻 start_notify 会偶发失败
_NOTIFY_ATTEMPTS = 2
_NOTIFY_RETRY_DELAY = 0.25
_SERVICE_RETRY_DELAY = 0.25
_POLL_INTERVAL = 1.0
_POLL_MAX_FAILURES = 3


def _iter_services(services) -> list:
    try:
        return list(services)
    except Exception:
        pass
    try:
        return list(services.services.values())
    except Exception:
        return []


def _char_properties(characteristic) -> set[str]:
    try:
        return {str(p).lower() for p in (characteristic.properties or ())}
    except Exception:
        return set()


def find_heart_rate_characteristic(services):
    """在已发现的服务里定位 0x2A37 心率测量特征，返回 (characteristic, has_hrs_service)。

    兼容性增强（OPPO Watch 3、主流手表/心率带）：
      1. 0x2A37 可挂在标准 0x180D 心率服务下，也可挂在厂商自定义服务下（全服务搜索）；
      2. 存在多个 0x2A37 时，优先支持 notify/indicate 的那个（其次才是标准服务里的只读特征）；
      3. 同条件下优先标准 0x180D 服务下的特征。
    """
    has_hrs = False
    candidates: list[tuple[bool, object]] = []
    for service in _iter_services(services):
        svc_uuid = normalize_uuid(getattr(service, "uuid", ""))
        in_hrs = svc_uuid == _HR_SERVICE
        if in_hrs:
            has_hrs = True
        for ch in getattr(service, "characteristics", ()) or ():
            if normalize_uuid(getattr(ch, "uuid", "")) == _HR_MEASUREMENT:
                candidates.append((in_hrs, ch))
    if not candidates:
        return None, has_hrs

    def score(item) -> tuple[int, int, int]:
        in_hrs, ch = item
        props = _char_properties(ch)
        can_notify = 1 if ("notify" in props or "indicate" in props) else 0
        can_read = 1 if "read" in props else 0
        return (can_notify, 1 if in_hrs else 0, can_read)

    candidates.sort(key=score, reverse=True)
    return candidates[0][1], has_hrs


def resolve_device_name(client, target) -> str:
    """连接成功后的设备名：client.name 缺失时回退扫描时缓存的设备名。"""
    try:
        name = str(getattr(client, "name", "") or "").strip()
        if name:
            return name
    except Exception:
        pass
    try:
        return str(getattr(target, "name", "") or "").strip()
    except Exception:
        return ""


async def _load_services(client):
    """读取 GATT 服务表；部分系统/固件连接后要稍等才完成服务发现，短暂重试一次。"""
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            services = getattr(client, "services", None)
            if services is None:
                getter = getattr(client, "get_services", None)
                if getter is not None:
                    services = await getter()
            if services is not None and (_iter_services(services) or attempt == 1):
                return services
        except Exception as exc:
            last_exc = exc
        if attempt == 0:
            await asyncio.sleep(_SERVICE_RETRY_DELAY)
    raise last_exc if last_exc is not None else RuntimeError("service discovery failed")


class BleakBackend(BleBackend):
    def __init__(self, *, connect_timeout: float = 20.0) -> None:
        self._connect_timeout = float(connect_timeout)
        self._scanner = None
        self._scan_callback: Callable[[Advertisement], None] | None = None
        self._client = None
        self._value_callback: Callable[[bytes], None] | None = None
        self._disconnect_callback: Callable[[str], None] | None = None
        self._poll_task: asyncio.Task | None = None
        # 扫描期间见过的 BLEDevice（整数地址 → BLEDevice），直连时直接复用，省去重新查找
        self._seen_devices: dict[int, object] = {}

    # ---------------- 扫描 ----------------
    def _handle_detection(self, device, adv) -> None:
        cb = self._scan_callback
        if cb is None:
            return
        try:
            address = address_to_int(device.address)
            self._seen_devices[address] = device
            service_data = getattr(adv, "service_data", None) or {}
            advertisement = Advertisement(
                address=address,
                name=str(getattr(adv, "local_name", None) or getattr(device, "name", "") or ""),
                rssi=int(adv.rssi),
                service_uuids=tuple(str(u) for u in (adv.service_uuids or ())),
                manufacturer_ids=tuple(int(k) for k in (adv.manufacturer_data or {})),
                service_data_uuids=tuple(str(k) for k in service_data),
            )
        except Exception:  # 单条异常广播不影响整个扫描
            logger.debug("忽略无法解析的广播", exc_info=True)
            return
        try:
            cb(advertisement)
        except Exception:
            logger.exception("广播回调异常")

    async def start_scan(self, callback: Callable[[Advertisement], None]) -> None:
        from bleak import BleakScanner

        await self.stop_scan()
        self._scan_callback = callback
        try:
            scanner = BleakScanner(
                detection_callback=self._handle_detection,
                scanning_mode="active",
            )
            await scanner.start()
        except Exception as exc:
            self._scan_callback = None
            message = str(exc).strip() or "蓝牙不可用"
            raise BleUnavailableError(message) from exc
        self._scanner = scanner

    async def stop_scan(self) -> None:
        self._scan_callback = None
        scanner, self._scanner = self._scanner, None
        if scanner is not None:
            try:
                await scanner.stop()
            except Exception:
                logger.debug("停止扫描时出现异常（已忽略）", exc_info=True)

    # ---------------- 连接 ----------------
    async def connect(
        self,
        address: int,
        on_value: Callable[[bytes], None],
        on_disconnect: Callable[[], None],
    ) -> str:
        from bleak import BleakClient

        await self.stop_scan()   # C# Connect 开头先 watcher.Stop()
        await self.disconnect()

        target = self._seen_devices.get(address) or int_to_address(address)
        self._value_callback = on_value
        self._disconnect_callback = on_disconnect
        client = BleakClient(
            target,
            disconnected_callback=self._handle_disconnected,
            timeout=self._connect_timeout,
        )
        self._client = client
        try:
            await client.connect()
        except Exception as exc:
            self._client = None
            self._value_callback = None
            self._disconnect_callback = None
            raise BleError(self._map_connect_error(exc)) from exc

        # —— 逐级校验：心率服务 → 心率测量特征 → 订阅通知 / 轮询 ——
        try:
            services = await _load_services(client)
        except Exception as exc:
            await self.disconnect()
            raise BleError("读取服务失败，可能被手机占用") from exc
        characteristic, has_hrs_service = find_heart_rate_characteristic(services)
        if characteristic is None:
            await self.disconnect()
            if has_hrs_service:
                raise BleError("没有心率测量特征")
            raise BleError("设备没有心率服务")

        props = _char_properties(characteristic)
        can_notify = "notify" in props or "indicate" in props
        can_read = "read" in props

        if can_notify:
            subscribed = False
            for attempt in range(_NOTIFY_ATTEMPTS):
                try:
                    await client.start_notify(characteristic, self._handle_notification)
                    subscribed = True
                    break
                except Exception:
                    if attempt + 1 < _NOTIFY_ATTEMPTS:
                        await asyncio.sleep(_NOTIFY_RETRY_DELAY)
            if not subscribed:
                await self.disconnect()
                raise BleError("订阅心率失败")

            # 部分设备（如个别 ColorOS / Wear OS / 手环）连接后首包不会立刻推送：
            # 若特征是 Read+Notify 的，主动读一次，bleak 忽略失败即可。
            if can_read:
                try:
                    initial = await client.read_gatt_char(characteristic)
                    if initial:
                        self._handle_notification(characteristic, initial)
                except Exception:
                    logger.debug("读取初始心率值失败（已忽略）", exc_info=True)
        elif can_read:
            # 少数只读心率设备没有 notify/indicate：退化为每秒主动读取一次
            self._poll_task = asyncio.create_task(self._poll_heart_rate(client, characteristic))
        else:
            await self.disconnect()
            raise BleError("订阅心率失败")

        return resolve_device_name(client, target)

    async def _poll_heart_rate(self, client, characteristic) -> None:
        """只读特征设备的轮询兜底；连续失败则当作断开交给控制器重连。"""
        failures = 0
        try:
            while self._client is client:
                try:
                    data = await client.read_gatt_char(characteristic)
                    failures = 0
                    if data:
                        self._handle_notification(characteristic, data)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    failures += 1
                    logger.debug("轮询心率失败（第 %d 次）", failures, exc_info=True)
                    if failures >= _POLL_MAX_FAILURES:
                        if self._client is client:
                            self._handle_disconnected(client, reason="心率读取连续失败")
                        return
                await asyncio.sleep(_POLL_INTERVAL)
        except asyncio.CancelledError:
            return

    def _cancel_poll_task(self) -> None:
        task, self._poll_task = self._poll_task, None
        if task is not None and not task.done():
            task.cancel()

    def _handle_notification(self, _characteristic, data) -> None:
        cb = self._value_callback
        if cb is None:
            return
        try:
            cb(bytes(data))
        except Exception:
            logger.exception("心率通知回调异常")

    def _handle_disconnected(self, client, reason: str = "意外断开") -> None:
        if client is not self._client:
            return
        # 连接已经断了：清掉本端引用，只把「意外断开」通知给控制器一次
        self._cancel_poll_task()
        self._client = None
        self._value_callback = None
        cb, self._disconnect_callback = self._disconnect_callback, None
        if cb is not None:
            try:
                cb(str(reason or "意外断开"))
            except Exception:
                logger.exception("断开回调异常")

    async def disconnect(self) -> None:
        # 主动断开：先摘掉回调，避免触发控制器的「意外断开 → 重连」逻辑
        self._cancel_poll_task()
        self._value_callback = None
        self._disconnect_callback = None
        client, self._client = self._client, None
        if client is not None:
            try:
                await client.disconnect()
            except Exception:
                logger.debug("断开连接时出现异常（已忽略）", exc_info=True)

    @staticmethod
    def _map_connect_error(exc: Exception) -> str:
        name = type(exc).__name__
        text = str(exc).lower()
        if name == "BleakDeviceNotFoundError" or "not found" in text:
            return "找不到设备"
        if isinstance(exc, (asyncio.TimeoutError, TimeoutError)) or "timeout" in text or "timed out" in text:
            return "蓝牙响应超时"
        if any(k in text for k in (
            "access is denied", "access denied", "unauthorized", "radio", "bluetooth is off",
            "adapter", "not available", "winerror 5",
        )):
            return "蓝牙不可用，请检查系统蓝牙开关"
        if any(k in text for k in (
            "operation already in progress", "in progress", "busy", "resource busy",
        )):
            return "蓝牙正忙，请稍后重试"
        if any(k in text for k in (
            "authentication", "not paired", "pairing", "insufficient encryption",
            "insufficient authentication", "security",
        )):
            return "设备需要配对，请先在系统蓝牙里配对"
        if any(k in text for k in ("not connected", "disconnected", "device is not connected")):
            return "设备已断开"
        return "读取服务失败，可能被手机占用"