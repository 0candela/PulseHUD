"""连接会话日志：记录每次手环蓝牙连接的起止时间、断开原因、断开时长与期间有效键鼠操作时长。

与动态识别（功能 36）的「每日时间线」是两回事：这里只关心「蓝牙连接会话」这一维度，
每次连接 / 断开各记一条，跨每日更新时间、跨程序重启都持久化保存，重连不会覆盖历史。

断开原因只能来自底层回调，无法自动区分「超距 / 手环没电 / 手环蓝牙被关」这些场景，
它们统一记为「意外断开」；只有「心率读取连续失败」「程序退出」等内部原因才单独标注。
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

DEFAULT_REASON = "意外断开"
REASON_APP_EXIT = "程序退出"
REASON_RECONNECT = "重新连接"
REASON_CRASH = "程序异常退出"

_MAX_SESSIONS = 200
# 「进行中」会话快照的最小落盘间隔（秒）：程序被强制结束时，下次启动最多丢失这么多时长
_TOUCH_INTERVAL_S = 10.0


class ConnectSessionLog:
    """线程安全：连接事件来自 BLE 采集线程，读取来自 UI 线程，各自加锁。"""

    def __init__(self, path: str | Path | None = None) -> None:
        self._path = Path(path) if path else None
        self._lock = threading.RLock()
        self._sessions: list[dict] = []
        self._current: dict | None = None
        self._last_disconnect_at: float | None = None
        self._last_touch_mono = 0.0
        self._load()

    # ------------------------------------------------------------------
    # 持久化
    # ------------------------------------------------------------------
    def _load(self) -> None:
        if self._path is None:
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return
        sessions = raw.get("sessions") if isinstance(raw, dict) else None
        if not isinstance(sessions, list):
            return
        for item in sessions:
            if not isinstance(item, dict):
                continue
            try:
                connected = float(item.get("connected_at") or 0.0)
                if connected <= 0.0:
                    continue
                disconnected = float(item.get("disconnected_at") or 0.0)
                rec = {
                    "connected_at": connected,
                    "disconnected_at": disconnected or None,
                    "device": str(item.get("device") or "心率设备").strip() or "心率设备",
                    "address": int(item.get("address") or 0),
                    "reason": str(item.get("reason") or ""),
                    "duration": max(0.0, disconnected - connected) if disconnected else 0.0,
                    "key_seconds": max(0.0, float(item.get("key_seconds") or 0.0)),
                    "mouse_seconds": max(0.0, float(item.get("mouse_seconds") or 0.0)),
                    "disconnect_duration": max(0.0, float(item.get("disconnect_duration") or 0.0)),
                }
                self._sessions.append(rec)
            except (TypeError, ValueError):
                continue
        # 上次运行没有走正常断开流程（被强制结束 / 崩溃）：把遗留的「进行中」会话
        # 按最后一次心跳快照收尾为「程序异常退出」，不丢失这次连接的记录。
        cur = raw.get("current")
        if isinstance(cur, dict):
            try:
                connected = float(cur.get("connected_at") or 0.0)
                last_seen = float(cur.get("last_seen") or raw.get("saved_at") or connected)
            except (TypeError, ValueError):
                connected = last_seen = 0.0
            if connected > 0.0:
                last_seen = max(connected, last_seen)
                self._sessions.append({
                    "connected_at": connected,
                    "disconnected_at": last_seen,
                    "device": str(cur.get("device") or "心率设备").strip() or "心率设备",
                    "address": int(cur.get("address") or 0),
                    "reason": REASON_CRASH,
                    "duration": max(0.0, last_seen - connected),
                    "key_seconds": max(0.0, float(cur.get("key_seconds") or 0.0)),
                    "mouse_seconds": max(0.0, float(cur.get("mouse_seconds") or 0.0)),
                    "disconnect_duration": 0.0,
                })
        self._sessions.sort(key=lambda r: float(r["connected_at"]))
        self._sessions = self._sessions[-_MAX_SESSIONS:]

    def _save(self) -> None:
        if self._path is None:
            return
        try:
            cur = None
            if self._current is not None:
                cur = self._serialize(self._current)
                cur["last_seen"] = float(self._current.get("last_seen") or self._current.get("connected_at") or 0.0)
            payload = {
                "version": 2,
                "saved_at": time.time(),
                "sessions": [self._serialize(r) for r in self._sessions],
                "current": cur,
            }
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_name(self._path.name + ".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self._path)
        except OSError:
            pass

    @staticmethod
    def _serialize(rec: dict) -> dict:
        return {
            "connected_at": float(rec.get("connected_at") or 0.0),
            "disconnected_at": float(rec.get("disconnected_at") or 0.0)
                               if rec.get("disconnected_at") else None,
            "device": str(rec.get("device") or "心率设备"),
            "address": int(rec.get("address") or 0),
            "reason": str(rec.get("reason") or ""),
            "duration": float(rec.get("duration") or 0.0),
            "key_seconds": float(rec.get("key_seconds") or 0.0),
            "mouse_seconds": float(rec.get("mouse_seconds") or 0.0),
            "disconnect_duration": float(rec.get("disconnect_duration") or 0.0),
        }

    # ------------------------------------------------------------------
    # 连接 / 断开事件（来自采集线程）
    # ------------------------------------------------------------------
    def on_connected(self, ts: float, device_name: str, address: int,
                     key_seconds: float, mouse_seconds: float) -> None:
        """开启一次新会话。key_seconds / mouse_seconds 是「程序启动以来累计」的键鼠有效时长（单调）。"""
        ts = float(ts or time.time())
        with self._lock:
            # 上一条已断开的会话，补上「断开多久」（从断开到本次重连）
            if self._sessions:
                prev = self._sessions[-1]
                if prev.get("disconnected_at") and not prev.get("disconnect_duration"):
                    prev["disconnect_duration"] = max(
                        0.0, ts - float(prev["disconnected_at"])
                    )
            # 理论上不该出现「已连接又收到连接」；若有（手动换设备等），先按重连收尾当前会话
            if self._current is not None:
                self._close_current(ts, REASON_RECONNECT, key_seconds, mouse_seconds)
            self._current = {
                "connected_at": ts,
                "disconnected_at": None,
                "device": str(device_name or "心率设备").strip() or "心率设备",
                "address": int(address or 0),
                "reason": "",
                "duration": 0.0,
                "key_start": float(key_seconds or 0.0),
                "mouse_start": float(mouse_seconds or 0.0),
                "key_seconds": 0.0,
                "mouse_seconds": 0.0,
                "disconnect_duration": 0.0,
                "last_seen": ts,
            }
            self._last_disconnect_at = None
            self._last_touch_mono = 0.0
            self._save()

    def on_disconnected(self, ts: float, reason: str,
                        key_seconds: float, mouse_seconds: float) -> None:
        """收尾当前会话。key_seconds / mouse_seconds 同上，为程序启动以来的累计值。"""
        ts = float(ts or time.time())
        with self._lock:
            if self._current is None:
                return
            self._close_current(ts, reason, key_seconds, mouse_seconds)
            self._last_disconnect_at = ts
            self._save()

    def touch(self, ts: float, key_seconds: float, mouse_seconds: float) -> None:
        """周期刷新「进行中」会话的时长快照并落盘（按真实时间节流）。

        这样即使程序被强制结束 / 崩溃来不及走断开流程，下次启动也能从最近一次快照
        恢复出这一条连接记录（原因为「程序异常退出」）。
        """
        now_mono = time.monotonic()
        with self._lock:
            cur = self._current
            if cur is None:
                return
            if now_mono - self._last_touch_mono < _TOUCH_INTERVAL_S:
                return
            self._last_touch_mono = now_mono
            ts = float(ts or time.time())
            cur["last_seen"] = max(float(cur.get("connected_at") or 0.0), ts)
            cur["duration"] = max(0.0, float(ts) - float(cur["connected_at"]))
            cur["key_seconds"] = max(0.0, float(key_seconds or 0.0) - float(cur.get("key_start") or 0.0))
            cur["mouse_seconds"] = max(0.0, float(mouse_seconds or 0.0) - float(cur.get("mouse_start") or 0.0))
            self._save()

    def _close_current(self, ts: float, reason: str,
                       key_seconds: float, mouse_seconds: float) -> None:
        cur = self._current
        if cur is None:
            return
        connected = float(cur["connected_at"])
        cur["disconnected_at"] = ts
        cur["reason"] = str(reason or DEFAULT_REASON)
        cur["duration"] = max(0.0, ts - connected)
        cur["key_seconds"] = max(0.0, float(key_seconds or 0.0) - float(cur.get("key_start") or 0.0))
        cur["mouse_seconds"] = max(0.0, float(mouse_seconds or 0.0) - float(cur.get("mouse_start") or 0.0))
        cur.pop("key_start", None)
        cur.pop("mouse_start", None)
        cur.pop("last_seen", None)
        self._sessions.append(cur)
        self._sessions = self._sessions[-_MAX_SESSIONS:]
        self._current = None

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()
            self._current = None
            self._last_disconnect_at = None
            self._save()

    # ------------------------------------------------------------------
    # 读取（UI 线程）
    # ------------------------------------------------------------------
    def snapshot(self) -> list[dict]:
        """返回按连接时间升序的会话列表；当前正在进行的会话排最后、disconnected_at 为 None。"""
        with self._lock:
            out = [dict(r) for r in self._sessions]
            if self._current is not None:
                cur = dict(self._current)
                cur.pop("key_start", None)
                cur.pop("mouse_start", None)
                cur["duration"] = max(0.0, time.time() - float(cur["connected_at"]))
                out.append(cur)
            return out
