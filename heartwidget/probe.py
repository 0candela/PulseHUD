"""底层自检工具（命令行）。

在项目根目录下运行（使用虚拟环境中的 Python）：

  扫描附近设备（看哪些会被判定为“像心率设备”）
      .venv\\Scripts\\python.exe -m heartwidget.probe scan --seconds 8

  用采集控制器实跑一遍（自动直连上次手环 / 扫描 / 实时打印过滤后的心率与异常丢弃）
      .venv\\Scripts\\python.exe -m heartwidget.probe watch --seconds 30
      .venv\\Scripts\\python.exe -m heartwidget.probe watch --seconds 30 --address 11:22:33:44:55:66
      .venv\\Scripts\\python.exe -m heartwidget.probe watch --seconds 30 --no-save   # 不改 position.ini
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time

from . import paths
from .config.position import PositionStore
from .data.controller import AcquisitionController
from .data.models import (
    ConnectedEvent,
    DisconnectedEvent,
    HeartRateEvent,
    SampleRejectedEvent,
    StatusChanged,
)
from .data.protocol import HEART_RATE_SERVICE_UUID, normalize_uuid
from .data.profiles import broadcast_tip_for, profile_for_name
from .data.qualification import address_to_int, advertisement_qualifies, int_to_address


def _ensure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _stamp() -> str:
    return time.strftime("%H:%M:%S")


# ----------------------------------------------------------------------
# scan：直接调用 bleak 扫描，显示每条设备的判定依据
# ----------------------------------------------------------------------
async def _collect(seconds: float) -> dict:
    from bleak import BleakScanner

    found: dict[str, tuple] = {}

    def on_detection(device, adv) -> None:
        found[device.address] = (device, adv)

    scanner = BleakScanner(detection_callback=on_detection, scanning_mode="active")
    await scanner.start()
    try:
        await asyncio.sleep(seconds)
    finally:
        try:
            await scanner.stop()
        except Exception:
            pass
    return found


def cmd_scan(args: argparse.Namespace) -> int:
    print(f"[scan] 主动扫描 {args.seconds:g} 秒（BLE 4.0+ / 电脑蓝牙需打开）…")
    try:
        found = asyncio.run(_collect(args.seconds))
    except Exception as exc:
        print(f"[scan] 扫描失败：{type(exc).__name__}: {exc}")
        print("       请确认系统蓝牙已打开、适配器支持 BLE（蓝牙 4.0 以上）。")
        return 1

    rows = []
    for address, (device, adv) in found.items():
        try:
            addr_int = address_to_int(address)
        except Exception:
            addr_int = 0
        service_uuids = tuple(str(u) for u in (adv.service_uuids or ()))
        service_data = getattr(adv, "service_data", None) or {}
        service_data_uuids = tuple(str(k) for k in service_data)
        manufacturer_ids = tuple(int(k) for k in (adv.manufacturer_data or {}))
        name = str(getattr(adv, "local_name", None) or getattr(device, "name", "") or "")
        qualifies = advertisement_qualifies(
            name=name,
            service_uuids=service_uuids,
            service_data_uuids=service_data_uuids,
            manufacturer_ids=manufacturer_ids,
            address=addr_int,
        )
        hr_service = any(
            normalize_uuid(u) == normalize_uuid(HEART_RATE_SERVICE_UUID)
            for u in (*service_uuids, *service_data_uuids)
        )
        rows.append((qualifies, int(adv.rssi), address, name, service_uuids, manufacturer_ids, hr_service))

    rows.sort(key=lambda r: (0 if r[0] else 1, -r[1]))
    print(f"[scan] 共发现 {len(rows)} 个广播源；带 * 的会被自动连接判定命中：")
    if not rows:
        print("       （没有收到任何广播：手环心率广播没开 / 距离太远 / 蓝牙被占用）")
    for qualifies, rssi, address, name, service_uuids, manufacturer_ids, hr_service in rows:
        mark = "*" if qualifies else " "
        print(f" {mark} {address}  {rssi:>4} dBm  {name or '(无名称)'}")
        if qualifies:
            reasons = []
            if hr_service or any(normalize_uuid(u) == normalize_uuid(HEART_RATE_SERVICE_UUID) for u in service_uuids):
                reasons.append("含 0x180D 心率服务")
            if 343 in manufacturer_ids:
                reasons.append("含小米厂商数据(343)")
            profile = profile_for_name(name)
            print(f"     判定依据: {'、'.join(reasons) or '名称关键字命中'}"
                  + (f"（{profile.display}）" if profile else ""))
            if profile:
                print(f"     开启提示: {broadcast_tip_for(name)}")
        if service_uuids:
            print(f"     services: {', '.join(service_uuids[:4])}{' …' if len(service_uuids) > 4 else ''}")
        if manufacturer_ids:
            print(f"     manufacturer ids: {manufacturer_ids}")
    return 0


# ----------------------------------------------------------------------
# watch：用 AcquisitionController 实跑完整状态机
# ----------------------------------------------------------------------
def cmd_watch(args: argparse.Namespace) -> int:
    store = PositionStore(paths.position_file())
    pos = store.load()
    last_desc = f"{int_to_address(pos.last_address)}" if pos.last_address else "无"
    print(f"[watch] 根目录      : {paths.find_app_root()}")
    print(f"[watch] position.ini: x={pos.x} y={pos.y} locked={int(pos.locked)} lastAddr={pos.last_address} ({last_desc})")

    on_change = None if args.no_save else store.update_last_address
    controller = AcquisitionController(last_address=pos.last_address, on_last_address_changed=on_change)
    started_at = time.monotonic()

    def on_event(event: object) -> None:
        elapsed = time.monotonic() - started_at
        tag = f"[watch {elapsed:5.1f}s]"
        if isinstance(event, StatusChanged):
            print(f"{tag} 状态: {event.status}")
        elif isinstance(event, HeartRateEvent):
            s = event.sample
            print(f"{tag} 心率: {s.bpm} bpm  (contact={s.sensor_contact}, rr={len(s.rr_intervals_ms)} 个)")
        elif isinstance(event, SampleRejectedEvent):
            print(f"{tag} 丢弃异常值: {event.raw_bpm} bpm  原因={event.reason}")
        elif isinstance(event, ConnectedEvent):
            print(f"{tag} 已连接: {event.device_name}  ({int_to_address(event.address)})")
        elif isinstance(event, DisconnectedEvent):
            print(f"{tag} 连接断开")

    controller.subscribe(on_event)
    controller.start()
    try:
        if args.address:
            try:
                target = address_to_int(args.address)
            except ValueError:
                print(f"[watch] 地址格式不对：{args.address!r}（应形如 11:22:33:44:55:66）")
                return 2
            print(f"[watch] 指定设备 {int_to_address(target)}，发起连接…")
            controller.connect_to(target)
        deadline = time.monotonic() + args.seconds
        while time.monotonic() < deadline:
            time.sleep(0.1)
    except KeyboardInterrupt:
        print("\n[watch] 收到 Ctrl+C，结束")
    finally:
        snap = controller.snapshot()
        print(
            f"[watch] 结束快照: status={snap.status!r} connected={snap.connected} "
            f"device={snap.device_name!r} hr={snap.hr} history={len(snap.history)} 条"
        )
        controller.stop()
    return 0


def main(argv: list[str] | None = None) -> int:
    _ensure_utf8_stdio()
    parser = argparse.ArgumentParser(prog="python -m heartwidget.probe", description="PulseHUD Python 版 · 底层自检")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="扫描附近 BLE 广播并显示判定结果")
    p_scan.add_argument("--seconds", type=float, default=8.0)
    p_scan.set_defaults(func=cmd_scan)

    p_watch = sub.add_parser("watch", help="用采集控制器实跑：自动连接 + 实时心率")
    p_watch.add_argument("--seconds", type=float, default=30.0)
    p_watch.add_argument("--address", default=None, help="直接连接指定地址（不填则按 V17 逻辑自动找手环）")
    p_watch.add_argument("--no-save", action="store_true", help="不把 lastAddr 写回 position.ini")
    p_watch.set_defaults(func=cmd_watch)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())