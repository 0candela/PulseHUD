"""底层采集控制器：独立线程 + asyncio 事件循环驱动 BLE 状态机。

行为与 C# V17（Widget.cs 的蓝牙部分）逐条对齐：
  * 启动后立即主动扫描广播；收到「像心率设备」的广播自动连接（ConnectToAuto）；
  * 2.5 秒内没看到任何合格广播且保存过上次地址 → 直连上次的手环（AutoDirectConnect）；
  * 扫描超过 6 秒没收到任何广播 → 看门狗重启扫描（uiTimer 里的 lastScanTick 判定）；
  * 连接失败 / 意外断开 → 5 秒后重新扫描（retryTimer）；
  * 设备选择页打开（show_panel）时只收集附近设备、不自动连接；
  * 心率负载按 0x2A37 解析 → 25~230 硬范围 + 跳变连续确认过滤 → 有效样本对外广播。

线程模型：
  start() 创建名为 heartwidget-ble 的后台线程，线程内跑一个 asyncio 事件循环，
  bleak 的所有调用都在这个循环里完成；界面线程（后续 PySide6）与中层计算线程
  通过下面两类接口交互，全部线程安全：
    * subscribe(callback)  —— 事件推送（HeartRateEvent / ConnectedEvent / StatusChanged …）
    * snapshot() / visible_devices() —— 随时可取的线程安全快照（相当于 C# 里 UI 轮询字段）
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass
from typing import Callable

from .filter import HeartRateFilter
from .models import (
    HISTORY_LENGTH,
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
from .protocol import parse_heart_rate_measurement
from .qualification import advertisement_qualifies, device_visible, display_name
from .source import Advertisement, BleBackend, BleError

logger = logging.getLogger(__name__)

EventCallback = Callable[[object], None]


@dataclass
class _FoundEntry:
    """对应 C# DevInfo + found 字典里的记录。"""

    name: str = ""
    rssi: int = 0
    seen: float = 0.0
    qualifies: bool = False


def _short_message(text: str, limit: int = 14) -> str:
    """对应 C# Widget.Short(string)：空 → "连接失败"；超过 14 个字符截断。"""
    if not text:
        return "连接失败"
    return text[:limit] if len(text) > limit else text


class AcquisitionController:
    def __init__(
        self,
        *,
        last_address: int = 0,
        backend: BleBackend | None = None,
        heart_filter: HeartRateFilter | None = None,
        on_last_address_changed: Callable[[int], None] | None = None,
        tick_interval: float = 0.05,          # C# uiTimer.Interval = 50 ms
        scan_restart_interval: float = 6.0,   # C# nowTick - lastScanTick > 6000
        auto_direct_delay: float = 2.5,       # C# nowTick - lastQualTick > 2500
        retry_delay: float = 5.0,             # C# retryTimer.Interval = 5000
        device_visible_ttl: float = 15.0,     # C# VisibleDevices：15 秒内出现过才显示
        clock: Callable[[], float] = time.monotonic,
        auto_retry_cooldown: float = 30.0,    # 自动连接命中了无心率服务的设备后，暂时跳过它的时间
    ) -> None:
        if backend is None:
            from .bleak_backend import BleakBackend

            backend = BleakBackend()
        self._backend: BleBackend = backend
        self._filter = heart_filter or HeartRateFilter()
        self._last_address = int(last_address or 0)
        self._on_last_address_changed = on_last_address_changed
        self._tick_interval = float(tick_interval)
        self._scan_restart_interval = float(scan_restart_interval)
        self._auto_direct_delay = float(auto_direct_delay)
        self._retry_delay = float(retry_delay)
        self._device_visible_ttl = float(device_visible_ttl)
        self._clock = clock
        self._auto_retry_cooldown = float(auto_retry_cooldown)
        # 自动连接失败且确认「没有心率服务/无法订阅」的设备，在冷却期内不再自动重试，
        # 避免附近有不广播心率的普通手表/手环时，扫描一直被它抢占。
        self._auto_failed_until: dict[int, float] = {}

        self._lock = threading.RLock()
        self._subscribers: list[EventCallback] = []

        # ---- 对外快照状态（字段语义与 C# Widget 同名成员一致） ----
        self._status = "等待手环广播…"
        self._panel_message = "正在扫描附近设备…"
        self._show_panel = False
        self._connected = False
        self._busy = False
        self._device_name = "心率设备"
        self._hr = 0
        self._history: deque[int] = deque(maxlen=HISTORY_LENGTH)
        self._last_beat_wall: float | None = None
        self._found: dict[int, _FoundEntry] = {}

        # ---- 以下只在事件循环线程里访问 ----
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._stop_event: asyncio.Event | None = None
        self._watchdog_task: asyncio.Task | None = None
        self._tasks: set[asyncio.Task] = set()
        self._retry_handle: asyncio.TimerHandle | None = None
        self._running = False
        self._last_qual_tick = 0.0
        self._last_scan_tick = 0.0
        self._auto_direct_tried = False

    # ================================================================
    # 生命周期（可在任意线程调用）
    # ================================================================
    @property
    def running(self) -> bool:
        thread = self._thread
        return bool(thread is not None and thread.is_alive())

    def start(self, timeout: float = 5.0) -> None:
        """启动采集线程并立刻开始扫描（非阻塞）。重复调用无效果。"""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._running = True
            self._ready.clear()
            self._thread = threading.Thread(
                target=self._thread_main, name="heartwidget-ble", daemon=True
            )
            self._thread.start()
        self._ready.wait(timeout)

    def request_stop(self) -> None:
        """请求停止采集线程（非阻塞）；可重复调用，不等待线程退出。"""
        self._running = False
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._signal_stop)
        except RuntimeError:
            pass

    def stop(self, timeout: float = 5.0) -> None:
        """停止采集线程：停扫描、断蓝牙、退出事件循环；超时后保留存活线程引用。"""
        self.request_stop()
        thread = self._thread
        if thread is None:
            return
        if thread is threading.current_thread():
            # 从 BLE 线程自身调用时不得 join 自身，也不清空仍存活的线程引用。
            return
        thread.join(timeout)
        if not thread.is_alive():
            with self._lock:
                if self._thread is thread and not thread.is_alive():
                    self._thread = None

    def _signal_stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()

    def _thread_main(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._run())
        except Exception:
            logger.error("采集线程异常退出\n%s", traceback.format_exc())
        finally:
            try:
                pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
                for task in pending:
                    task.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            loop.close()
            self._loop = None

    async def _run(self) -> None:
        self._stop_event = asyncio.Event()
        if not self._running:
            self._stop_event.set()
        self._tasks = set()
        # 对应 C# OnHandleCreated：启动即扫描，并重置两个看门狗时间戳
        self._last_qual_tick = self._clock()
        self._last_scan_tick = self._clock()
        self._auto_direct_tried = False
        self._watchdog_task = asyncio.create_task(self._watchdog(), name="heartwidget-watchdog")
        self._ready.set()
        try:
            await self._start_scan()
            await self._stop_event.wait()
        finally:
            await self._shutdown()

    async def _shutdown(self) -> None:
        self._running = False
        self._cancel_retry()
        watchdog, self._watchdog_task = self._watchdog_task, None
        if watchdog is not None:
            watchdog.cancel()
            try:
                await watchdog
            except BaseException:
                pass
        pending = [t for t in self._tasks if not t.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._tasks.clear()
        await self._stop_ble()

    def _spawn(self, coro) -> asyncio.Task:
        task = self._loop.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    # ================================================================
    # 看门狗：对应 C# uiTimer.Tick 里 50ms 一次的两条判定
    # ================================================================
    async def _watchdog(self) -> None:
        while True:
            await asyncio.sleep(self._tick_interval)
            try:
                self._tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.error("看门狗 tick 异常\n%s", traceback.format_exc())

    def _tick(self) -> None:
        if not self._connected and not self._busy:
            now = self._clock()
            # 扫描超过 6 秒没收到任何广播 → 重启扫描
            if now - self._last_scan_tick > self._scan_restart_interval:
                self._last_scan_tick = now
                self._spawn(self._start_scan())
            # 2.5 秒内没看到合格广播且保存过上次地址 → 直连上次的手环（每次启动只尝试一次）
            if (
                not self._show_panel
                and self._last_address != 0
                and not self._auto_direct_tried
                and now - self._last_qual_tick > self._auto_direct_delay
            ):
                self._auto_direct_tried = True
                self._spawn(self._auto_direct_connect())

    # ================================================================
    # 扫描 / 重试：对应 C# StartScan / OnWatcherStopped / ScheduleRetry
    # ================================================================
    async def _start_scan(self) -> None:
        if not self._running or self._connected or self._busy:
            return
        self._cancel_retry()                 # retryTimer.Stop()
        self._last_scan_tick = self._clock()
        await self._stop_ble()               # StopBle()
        try:
            await self._backend.start_scan(self._on_advertisement)
        except Exception as exc:
            # C#：watcher.Start() 失败/状态不对 → 面板或主界面提示 + 5 秒后重试
            if self._show_panel:
                self._set_panel_message("蓝牙不可用，请检查系统蓝牙开关")
            else:
                self._set_status("蓝牙未开启")
            logger.warning("启动 BLE 扫描失败：%s", exc)
            self._schedule_retry()
            return
        if not self._show_panel:
            self._set_status("等待手环广播…")

    async def _stop_ble(self) -> None:
        """对应 C# StopBle()：停扫描并释放连接。"""
        try:
            await self._backend.stop_scan()
        except Exception:
            pass
        try:
            await self._backend.disconnect()
        except Exception:
            pass

    def _schedule_retry(self) -> None:
        """对应 C# ScheduleRetry()：只在没有待触发的重试时安排一次。"""
        if self._retry_handle is None and self._running:
            self._spawn(self._arm_retry())

    async def _arm_retry(self) -> None:
        await self._stop_ble()               # StopBle()
        if self._retry_handle is None and self._running:
            self._retry_handle = self._loop.call_later(self._retry_delay, self._retry_fire)

    def _retry_fire(self) -> None:
        self._retry_handle = None
        if self._running and not self._connected and not self._busy:
            self._spawn(self._start_scan())

    def _cancel_retry(self) -> None:
        if self._retry_handle is not None:
            self._retry_handle.cancel()
            self._retry_handle = None

    # ================================================================
    # 广播处理：对应 C# OnAdvertisement
    # ================================================================
    def _on_advertisement(self, adv: Advertisement) -> None:
        if not self._running:
            return
        self._last_scan_tick = self._clock()  # 任何广播都刷新 lastScanTick
        is_last = self._last_address != 0 and adv.address == self._last_address
        qualifies = advertisement_qualifies(
            name=adv.name,
            service_uuids=adv.service_uuids,
            service_data_uuids=adv.service_data_uuids,
            manufacturer_ids=adv.manufacturer_ids,
            address=adv.address,
            last_address=self._last_address,
        )
        visible = device_visible(qualifies=qualifies, rssi=adv.rssi)
        if visible:
            self._last_qual_tick = self._clock()
        if self._show_panel:
            # 设备选择页：屏蔽不像手环/手表的设备与过远弱信号（RSSI < -80 dBm）
            if visible:
                with self._lock:
                    entry = self._found.get(adv.address)
                    if entry is None:
                        entry = _FoundEntry()
                        self._found[adv.address] = entry
                    entry.name = display_name(adv.name, is_last)
                    entry.rssi = int(adv.rssi)
                    entry.seen = self._clock()
                    entry.qualifies = qualifies
                if self._panel_message not in ("连接中…", "正在直接连接上次的设备…"):
                    self._set_panel_message("选择要连接的设备")
        elif not self._busy and not self._connected and visible and not self._auto_blocked(adv.address):
            self._connect_to_auto(adv.address)

    def _auto_blocked(self, address: int) -> bool:
        until = self._auto_failed_until.get(int(address))
        if until is None:
            return False
        if self._clock() >= until:
            self._auto_failed_until.pop(int(address), None)
            return False
        return True

    def _note_auto_failure(self, address: int, message: str) -> None:
        """设备确实没有标准心率服务/无法订阅时，记入自动连接冷却名单。"""
        if any(token in message for token in ("设备没有心率服务", "没有心率测量特征", "订阅心率失败")):
            self._auto_failed_until[int(address)] = self._clock() + self._auto_retry_cooldown

    # ================================================================
    # 连接流程：对应 C# ConnectToAuto / AutoDirectConnect / ManualConnect / ConnectTo / Connect
    # ================================================================
    def _connect_to_auto(self, address: int) -> None:
        if self._busy or self._connected:
            return
        self._busy = True
        self._set_status("连接中…")
        self._spawn(self._do_connect_to_auto(address))

    async def _do_connect_to_auto(self, address: int) -> None:
        try:
            await self._connect(address)
            self._close_panel()
        except Exception as exc:
            self._busy = False
            message = str(exc)
            self._note_auto_failure(address, message)
            self._set_status(_short_message(message))
            self._schedule_retry()

    async def _auto_direct_connect(self) -> None:
        address = self._last_address
        if address == 0 or self._connected or self._busy:
            return
        self._busy = True
        self._set_status("正在连接上次的手环…")
        try:
            await self._connect(address)
            self._close_panel()
        except Exception:
            self._busy = False
            if not self._connected:
                self._set_status("等待手环广播…")
                now = self._clock()
                self._last_qual_tick = now
                self._last_scan_tick = now
                await self._start_scan()

    async def _manual_connect(self) -> None:
        """右键「连接 / 换设备」：展开设备页并先尝试直连上次设备。"""
        self._open_panel()
        address = self._last_address
        if address == 0:
            return
        self._busy = True
        self._set_panel_message("正在直接连接上次的设备…")
        try:
            await self._connect(address)
            self._close_panel()
        except Exception:
            self._busy = False
            self._set_panel_message("上次的设备连不上，从下面的列表选")

    async def _connect_to_from_list(self, address: int) -> None:
        """在设备列表里点选某个设备。"""
        if self._busy:
            return
        self._busy = True
        self._set_panel_message("连接中…")
        try:
            await self._connect(address)
            self._close_panel()
        except Exception as exc:
            self._busy = False
            self._set_panel_message("连接失败：" + _short_message(str(exc)))
            await self._start_scan()

    async def _connect(self, address: int) -> None:
        """C# Connect(addr)：连接 → 订阅 → 成功后的收尾。busy 由调用方置 True。"""
        try:
            name = await self._backend.connect(address, self._on_heart_value, self._on_disconnected)
        except BleError:
            raise
        except Exception as exc:
            raise BleError("连接失败") from exc

        # —— 连接成功（对应 C# Connect 末尾 Post 的收尾动作）——
        self._auto_failed_until.pop(int(address), None)
        self._busy = False
        self._connected = True
        self._device_name = (name or "").strip() or "心率设备"
        self._last_address = int(address)
        self._notify_last_address_changed(address)
        with self._lock:
            self._hr = 0
            self._history.clear()
            self._last_beat_wall = None
        self._filter.reset()                 # 新连接清空滤波基线（同 C# hist.Clear / lastBeat 重置）
        self._set_status("已连接")
        self._emit(ConnectedEvent(self._device_name, int(address)))

    def _notify_last_address_changed(self, address: int) -> None:
        callback = self._on_last_address_changed
        if callback is None:
            return
        try:
            callback(int(address))
        except Exception:
            logger.exception("on_last_address_changed 回调异常")

    # ================================================================
    # 心率通知 / 断开：对应 C# OnHrValueChanged / OnConnStatus
    # ================================================================
    def _on_heart_value(self, data: bytes) -> None:
        measurement = parse_heart_rate_measurement(data)
        if measurement is None:
            return
        mono = self._clock()
        result = self._filter.feed(measurement.bpm, mono)
        if not result.accepted:
            self._emit(SampleRejectedEvent(result.raw_bpm, result.reason))
            return
        wall = time.time()
        sample = HeartSample(
            bpm=int(result.bpm),
            timestamp=wall,
            mono=mono,
            sensor_contact=measurement.sensor_contact,
            energy_expended=measurement.energy_expended,
            rr_intervals_ms=measurement.rr_intervals_ms,
            raw=bytes(data),
        )
        with self._lock:
            self._connected = True          # 能收到有效心率即视为已连接（与 C# 一致）
            self._hr = sample.bpm
            self._last_beat_wall = wall
            self._history.append(sample.bpm)
        if self._status != "已连接":
            self._set_status("已连接")
        self._emit(HeartRateEvent(sample))

    def _on_disconnected(self, reason: str = "意外断开") -> None:
        if not self._running or not self._connected:
            return
        self._connected = False
        self._set_status("已断开，重新搜索…")
        self._emit(DisconnectedEvent(reason=str(reason or "意外断开")))
        self._schedule_retry()

    # ================================================================
    # 对外控制接口（任意线程调用；内部投递到事件循环执行）
    # ================================================================
    def _post(self, fn) -> None:
        loop = self._loop
        if not self._running or loop is None:
            return
        try:
            loop.call_soon_threadsafe(fn)
        except RuntimeError:
            pass

    def open_device_panel(self) -> None:
        """主界面「连接手环」按钮：展开设备选择页并开始扫描（不自动连接）。"""
        self._post(self._open_panel)

    def _open_panel(self) -> None:
        if not self._show_panel:
            self._show_panel = True
            self._set_panel_message("正在扫描附近设备…")
            self._spawn(self._start_scan())

    def close_device_panel(self) -> None:
        """设备选择页「取消」/ 右上角关闭。"""
        self._post(self._close_panel)

    def _close_panel(self) -> None:
        if self._show_panel:
            self._show_panel = False

    def manual_connect(self) -> None:
        """右键菜单「连接 / 换设备」。"""
        self._post(lambda: self._spawn(self._manual_connect()))

    def connect_to(self, address: int) -> None:
        """在设备列表里点选某个设备发起连接。"""
        addr = int(address)
        self._post(lambda: self._spawn(self._connect_to_from_list(addr)))

    def rescan(self) -> None:
        """设备选择页「重新扫描」：清空列表 → 提示正在扫描 → 重新 StartScan。"""
        self._post(self._do_rescan)

    def _do_rescan(self) -> None:
        with self._lock:
            self._found.clear()
        self._auto_failed_until.clear()
        self._set_panel_message("正在扫描附近设备…")
        self._spawn(self._start_scan())

    # ================================================================
    # 事件订阅 / 快照查询（任意线程调用）
    # ================================================================
    def subscribe(self, callback: EventCallback) -> Callable[[], None]:
        """注册事件回调，返回取消订阅函数。

        注意：回调在采集线程的事件循环里被调用——里面不要做耗时操作；
        后续 Qt 界面层应通过 signal / queue 把事件转投到 UI 线程。
        """
        with self._lock:
            self._subscribers.append(callback)

        def unsubscribe() -> None:
            with self._lock:
                try:
                    self._subscribers.remove(callback)
                except ValueError:
                    pass

        return unsubscribe

    def _emit(self, event: object) -> None:
        with self._lock:
            subscribers = list(self._subscribers)
        for callback in subscribers:
            try:
                callback(event)
            except Exception:
                logger.exception("事件订阅回调异常")

    def _set_status(self, status: str) -> None:
        with self._lock:
            if self._status == status:
                return
            self._status = status
        self._emit(StatusChanged(status))

    def _set_panel_message(self, message: str) -> None:
        with self._lock:
            if self._panel_message == message:
                return
            self._panel_message = message
        self._emit(PanelMessageChanged(message))

    def visible_devices(self) -> list[DeviceInfo]:
        """设备选择页当前可见的设备：仅像手环/手表且信号足够近，按 RSSI 降序排列。"""
        now = self._clock()
        with self._lock:
            last = self._last_address
            items = [
                DeviceInfo(
                    address=address,
                    name=entry.name,
                    rssi=entry.rssi,
                    seen=entry.seen,
                    qualifies=entry.qualifies,
                    is_last=(address == last),
                )
                for address, entry in self._found.items()
                if (now - entry.seen <= self._device_visible_ttl)
                and device_visible(qualifies=entry.qualifies, rssi=entry.rssi)
            ]
        # 离接收设备最近（RSSI 最大）的优先；同信号时上次连接设备优先，再按地址稳定排序
        items.sort(key=lambda d: (-int(d.rssi), 0 if d.is_last else 1, int(d.address)))
        return items

    def snapshot(self) -> AcquisitionSnapshot:
        """线程安全状态快照：UI 可 50ms 轮询，也可结合 subscribe 的事件按需刷新。"""
        with self._lock:
            return AcquisitionSnapshot(
                status=self._status,
                panel_message=self._panel_message,
                panel_open=self._show_panel,
                connected=self._connected,
                busy=self._busy,
                device_name=self._device_name,
                last_address=self._last_address,
                hr=self._hr,
                history=tuple(self._history),
                last_beat_wall=self._last_beat_wall,
            )