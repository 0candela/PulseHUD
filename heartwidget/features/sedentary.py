"""智能久坐提醒（功能 32）核心：用键鼠实际操作估算久坐时长 + 每日久坐记录 + 提醒节奏。

口径（2026-12-23 改版，替代旧版「心率平稳猜久坐」）：
  · 跟键盘 / 鼠标的实际操作挂钩：只要键鼠持续有操作，就算在坐着用电脑；
  · 连续无任何键鼠操作达到「起身判定」（默认 5 分钟）→ 这一段久坐结束（判定起身）；
  · 一段久坐的时长 = 本段「最后一次键鼠操作时间 − 本段开始时间」，
    所以“连续使用 45 分钟，就是坐了 45 分钟”；
  · 每天（本地自然日）累计：今日已坐、当前连续、今日最长、起身次数、提醒次数，
    持久化到 用户数据\\sedentary_log.json，跨蓝牙断连 / 程序重启连续累计；
  · 程序被强制结束 / 崩溃时，进行中的这一段靠周期快照恢复（与连接会话日志一致）。
"""

from __future__ import annotations

import ctypes
import datetime as _dt
import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_BREAK_S = 300.0        # 连续多久没有键鼠操作算「起身」
DEFAULT_ACTIVE_GAP_S = 8.0     # 距最后一次键鼠操作多少秒内算「正在操作」
DEFAULT_HISTORY_DAYS = 7
_SAVE_INTERVAL_S = 5.0         # 「进行中」快照的常规落盘间隔（秒）
_MAX_SESSIONS_PER_DAY = 64
_KEEP_DAYS = 40


def _day_of(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(float(ts)))


def _day_start(ts: float) -> float:
    lt = time.localtime(float(ts))
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))


def _new_unit(day: str) -> dict:
    return {"day": day, "sessions": [], "alerts": 0, "ignored": False}


@dataclass(frozen=True)
class SedentarySnapshot:
    """界面线程只读快照。时间单位为秒，时间戳为 Unix 秒。"""

    day: str = ""
    enabled: bool = True
    available: bool = False          # 是否拿到了键鼠空闲探针数据
    sitting: bool = False            # 当前是否处于久坐段
    current_seconds: float = 0.0     # 当前连续久坐（最后一次操作 − 本段开始）
    current_start: float = 0.0
    idle_seconds: float = 0.0        # 当前距最后一次键鼠操作多久
    total_seconds: float = 0.0       # 今日累计久坐（已结束段 + 进行中段）
    longest_seconds: float = 0.0     # 今日最长一段
    sessions: tuple[dict, ...] = ()  # 今日各段（进行中那段 current=True，排最后）
    breaks_count: int = 0            # 今日起身次数（已结束的段数）
    alerts: int = 0                  # 今日已提醒次数
    ignored: bool = False            # 今日已忽略
    threshold_min: float = 45.0      # 连续多久提醒（分钟）
    snooze_min: int = 10             # 延迟间隔（分钟）
    break_seconds: float = DEFAULT_BREAK_S
    snooze_until: float = 0.0
    alert_due: bool = False          # 本次 poll 触发了一次提醒（仅当次有效）
    history: tuple[dict, ...] = ()   # 近 7 天（含今天，升序）：{day, total_seconds, sessions, breaks, is_today}


# ----------------------------------------------------------------------
# 键鼠空闲探针
# ----------------------------------------------------------------------
class NullSedentaryProbe:
    """非 Windows / 测试环境：没有键鼠空闲数据。"""

    def read_idle(self) -> float | None:
        return None


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


class WindowsIdleProbe:
    """Windows 轻量空闲探针：GetLastInputInfo → 距最后一次键盘 / 鼠标输入过了多少秒。

    不需要 Raw Input 线程，开销只有每拍一次 user32 调用；鼠标移动、点击、滚轮、
    任意按键都会刷新 GetLastInputInfo 的计时，因此可直接当作「键鼠是否在操作」。
    """

    def __init__(self) -> None:
        self._user32 = None
        self._kernel32 = None
        self._broken = False

    def read_idle(self) -> float | None:
        if os.name != "nt" or self._broken:
            return None
        try:
            if self._user32 is None:
                self._user32 = ctypes.WinDLL("user32")
                self._kernel32 = ctypes.WinDLL("kernel32")
                self._kernel32.GetTickCount64.restype = ctypes.c_ulonglong
            lii = _LASTINPUTINFO()
            lii.cbSize = ctypes.sizeof(lii)
            if not self._user32.GetLastInputInfo(ctypes.byref(lii)):
                return None
            tick = int(lii.dwTime)
            uptime = int(self._kernel32.GetTickCount64()) & 0xFFFFFFFF
            diff = (uptime - tick) & 0xFFFFFFFF
            if diff >= 0x80000000:   # 负数（时钟回绕异常）：忽略这一拍
                return None
            return diff / 1000.0
        except Exception:
            self._broken = True
            return None


def create_sedentary_probe():
    return WindowsIdleProbe() if os.name == "nt" else NullSedentaryProbe()


# ----------------------------------------------------------------------
# 久坐跟踪器
# ----------------------------------------------------------------------
class SedentaryTracker:
    """线程安全：poll 来自后台采样线程，snapshot / 按钮来自 UI 线程。"""

    def __init__(self, path: str | Path | None = None, *, probe=None,
                 break_seconds: float = DEFAULT_BREAK_S,
                 active_gap_seconds: float = DEFAULT_ACTIVE_GAP_S,
                 clock=time.time) -> None:
        self._path = Path(path) if path else None
        self._probe = probe if probe is not None else create_sedentary_probe()
        self._break_s = float(break_seconds)
        self._active_gap_s = float(active_gap_seconds)
        self._clock = clock
        self._lock = threading.RLock()
        self._days: dict[str, dict] = {}
        self._current: dict | None = None      # {"start": ts, "last_input": ts}
        self._day = ""
        self._snooze_until = 0.0
        self._snooze_day = ""
        self._last_save_mono = 0.0
        self._cfg = {"enabled": True, "threshold_min": 45.0, "snooze_min": 10,
                     "quiet": False, "available": False, "idle_seconds": 0.0}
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
        if not isinstance(raw, dict):
            return
        days = raw.get("days")
        if isinstance(days, dict):
            for key, item in days.items():
                if not isinstance(item, dict):
                    continue
                day = str(item.get("day") or key or "")
                if not day:
                    continue
                unit = _new_unit(day)
                for s in item.get("sessions") or ():
                    if not isinstance(s, dict):
                        continue
                    try:
                        start = float(s.get("start") or 0.0)
                        end = float(s.get("end") or 0.0)
                    except (TypeError, ValueError):
                        continue
                    if start <= 0.0 or end < start:
                        continue
                    rec = {"start": start, "end": end, "seconds": round(end - start, 1)}
                    if s.get("restored"):
                        rec["restored"] = True
                    unit["sessions"].append(rec)
                unit["sessions"] = unit["sessions"][-_MAX_SESSIONS_PER_DAY:]
                try:
                    unit["alerts"] = max(0, int(item.get("alerts") or 0))
                except (TypeError, ValueError):
                    unit["alerts"] = 0
                unit["ignored"] = bool(item.get("ignored"))
                self._days[day] = unit
        # 上次运行没走正常收尾（被强制结束 / 崩溃）：把进行中的段按最后操作时间恢复
        cur = raw.get("current")
        if isinstance(cur, dict):
            try:
                start = float(cur.get("start") or 0.0)
                last_input = float(cur.get("last_input") or cur.get("last_seen") or start)
            except (TypeError, ValueError):
                start = last_input = 0.0
            if start > 0.0 and last_input >= start:
                day = str(cur.get("day") or _day_of(last_input))
                unit = self._days.setdefault(day, _new_unit(day))
                sec = round(last_input - start, 1)
                if sec >= 1.0:
                    unit["sessions"].append({
                        "start": start, "end": last_input, "seconds": sec, "restored": True,
                    })
        self._days = dict(sorted(self._days.items())[-_KEEP_DAYS:])

    def _save_locked(self, *, force: bool = False) -> None:
        if self._path is None:
            return
        now_mono = time.monotonic()
        if not force and now_mono - self._last_save_mono < _SAVE_INTERVAL_S:
            return
        self._last_save_mono = now_mono
        cur = None
        if self._current is not None:
            cur = {
                "day": self._day,
                "start": float(self._current["start"]),
                "last_input": float(self._current["last_input"]),
                "seconds": round(self._session_seconds_locked(self._current), 1),
            }
        payload = {
            "version": 1,
            "saved_at": time.time(),
            "days": {
                day: {
                    "day": day,
                    "sessions": [dict(s) for s in unit["sessions"]],
                    "alerts": int(unit.get("alerts") or 0),
                    "ignored": bool(unit.get("ignored")),
                }
                for day, unit in self._days.items()
            },
            "current": cur,
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_name(self._path.name + ".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self._path)
        except OSError:
            pass

    # ------------------------------------------------------------------
    # 内部工具（须持锁）
    # ------------------------------------------------------------------
    @staticmethod
    def _session_seconds_locked(cur: dict) -> float:
        return max(0.0, float(cur.get("last_input") or 0.0) - float(cur.get("start") or 0.0))

    def _append_session_locked(self, day: str, start: float, end: float) -> None:
        sec = max(0.0, float(end) - float(start))
        if sec < 1.0:
            return
        unit = self._days.setdefault(day, _new_unit(day))
        unit["sessions"].append({"start": round(float(start), 1), "end": round(float(end), 1),
                                 "seconds": round(sec, 1)})
        unit["sessions"] = unit["sessions"][-_MAX_SESSIONS_PER_DAY:]

    def _close_current_locked(self, day: str) -> None:
        cur = self._current
        if cur is None:
            return
        start = float(cur["start"])
        end = max(start, float(cur.get("last_input") or start))
        self._append_session_locked(day, start, end)
        self._current = None

    def _roll_day_locked(self, now: float, day: str, idle_seconds: float | None = None) -> None:
        old = self._day
        if old == day:
            return
        cur = self._current
        if old and cur is not None:
            boundary = _day_start(now)
            start = float(cur["start"])
            last_in = float(cur.get("last_input") or start)
            if idle_seconds is not None:
                # 刚跨过午夜、仍在操作：以本拍空闲秒数还原真实的最后一次键鼠操作时间
                last_in = max(last_in, now - max(0.0, float(idle_seconds)))
            end = max(start, min(boundary, last_in))
            self._append_session_locked(old, start, end)
            # 跨过午夜还在连续使用：在新的一天从 0 点续上这一段
            if 0.0 <= now - last_in < self._break_s:
                self._current = {"start": boundary, "last_input": max(boundary, last_in)}
            else:
                self._current = None
        self._day = day
        self._days.setdefault(day, _new_unit(day))
        if len(self._days) > _KEEP_DAYS:
            for k in sorted(self._days)[:-_KEEP_DAYS]:
                self._days.pop(k, None)

    def _read_idle(self) -> float | None:
        try:
            val = self._probe.read_idle() if self._probe is not None else None
        except Exception:
            return None
        if val is None:
            return None
        try:
            v = float(val)
        except (TypeError, ValueError):
            return None
        if v != v or v < 0.0:  # NaN / 负数
            return None
        return v

    def _history_locked(self, now: float, days: int = DEFAULT_HISTORY_DAYS) -> tuple[dict, ...]:
        today = _dt.date.fromtimestamp(now)
        today_key = today.isoformat()
        out: list[dict] = []
        for i in range(days - 1, -1, -1):
            key = (today - _dt.timedelta(days=i)).isoformat()
            unit = self._days.get(key)
            total = 0.0
            count = 0
            if unit is not None:
                total = sum(float(s.get("seconds") or 0.0) for s in unit["sessions"])
                count = len(unit["sessions"])
            if key == today_key and self._day == today_key and self._current is not None:
                total += self._session_seconds_locked(self._current)
                count += 1
            out.append({"day": key, "total_seconds": round(total, 1), "sessions": count,
                        "is_today": key == today_key})
        return tuple(out)

    # ------------------------------------------------------------------
    # 采样 / 判定（后台采样线程每个节拍调用一次）
    # ------------------------------------------------------------------
    def poll(self, now: float | None = None, *, enabled: bool = True,
             threshold_min: float = 45.0, snooze_min: int = 10,
             quiet: bool = False, idle_seconds: float | None = None) -> SedentarySnapshot:
        now = float(self._clock() if now is None else now)
        day = _day_of(now)
        alert_due = False
        with self._lock:
            avail = False
            if enabled:
                if idle_seconds is None:
                    idle_seconds = self._read_idle()
                avail = idle_seconds is not None
                if avail:
                    idle_seconds = max(0.0, float(idle_seconds))
            self._roll_day_locked(now, day, idle_seconds if avail else None)
            unit = self._days.setdefault(day, _new_unit(day))
            self._cfg = {
                "enabled": bool(enabled), "threshold_min": float(threshold_min),
                "snooze_min": int(snooze_min), "quiet": bool(quiet),
                "available": avail, "idle_seconds": float(idle_seconds or 0.0),
            }
            if not enabled:
                if self._current is not None:
                    self._close_current_locked(day)
                    self._save_locked(force=True)
            elif avail:
                idle = max(0.0, float(idle_seconds))
                last_input = max(0.0, now - idle)
                cur = self._current
                if cur is None:
                    # 距最后一次键鼠操作很近 → 用户正开始使用，开启新的一段久坐
                    if idle <= self._active_gap_s:
                        self._current = {"start": last_input, "last_input": last_input}
                        self._save_locked(force=False)
                elif idle < self._break_s:
                    # 还在本次久坐段里（短暂停手没到起身阈值）：刷新最后一次操作时间
                    if last_input > float(cur.get("last_input") or 0.0):
                        cur["last_input"] = last_input
                else:
                    # 连续 idle ≥ 起身阈值：判定起身，本段收尾在最后一次操作时间
                    self._close_current_locked(day)
                    self._snooze_until = 0.0
                    self._snooze_day = ""
                    self._save_locked(force=True)
                cur = self._current
                if cur is not None:
                    cur_sec = self._session_seconds_locked(cur)
                    threshold_s = max(60.0, float(threshold_min) * 60.0)
                    snooze_active = self._snooze_day == day and self._snooze_until > now
                    if (not unit.get("ignored") and not quiet
                            and cur_sec >= threshold_s and not snooze_active):
                        unit["alerts"] = int(unit.get("alerts") or 0) + 1
                        self._snooze_until = now + max(1, int(snooze_min)) * 60.0
                        self._snooze_day = day
                        alert_due = True
                        self._save_locked(force=True)
                self._save_locked(force=False)
            snap = self._build_snapshot_locked(now, day, alert_due=alert_due)
        return snap

    def _build_snapshot_locked(self, now: float, day: str, *, alert_due: bool = False) -> SedentarySnapshot:
        unit = self._days.get(day) or _new_unit(day)
        sessions = [dict(s) for s in unit["sessions"]]
        cur = self._current if self._day == day else None
        cur_sec = 0.0
        if cur is not None:
            cur_sec = self._session_seconds_locked(cur)
            sessions.append({
                "start": float(cur["start"]), "end": float(cur["last_input"]),
                "seconds": round(cur_sec, 1), "current": True,
            })
        total = sum(float(s.get("seconds") or 0.0) for s in sessions)
        longest = max((float(s.get("seconds") or 0.0) for s in sessions), default=0.0)
        cfg = self._cfg
        return SedentarySnapshot(
            day=day,
            enabled=bool(cfg.get("enabled", True)),
            available=bool(cfg.get("available", False)),
            sitting=cur is not None,
            current_seconds=cur_sec,
            current_start=float(cur["start"]) if cur is not None else 0.0,
            idle_seconds=float(cfg.get("idle_seconds", 0.0)),
            total_seconds=round(total, 1),
            longest_seconds=round(longest, 1),
            sessions=tuple(sessions),
            breaks_count=len(unit["sessions"]),
            alerts=int(unit.get("alerts") or 0),
            ignored=bool(unit.get("ignored")),
            threshold_min=float(cfg.get("threshold_min", 45.0)),
            snooze_min=int(cfg.get("snooze_min", 10)),
            break_seconds=self._break_s,
            snooze_until=float(self._snooze_until) if self._snooze_day == day else 0.0,
            alert_due=alert_due,
            history=self._history_locked(now),
        )

    def snapshot(self, now: float | None = None) -> SedentarySnapshot:
        now = float(self._clock() if now is None else now)
        with self._lock:
            day = _day_of(now)
            if self._day and self._day != day:
                # 界面读的是新的一天但采样还没轮到：按现有数据给快照（不产生写入）
                return self._build_snapshot_locked(now, day)
            return self._build_snapshot_locked(now, self._day or day)

    # ------------------------------------------------------------------
    # 用户操作（UI 线程）
    # ------------------------------------------------------------------
    def snooze(self, minutes: int | None = None, now: float | None = None) -> float:
        """延迟提醒：从现在起 N 分钟内不再提醒（默认用参数里的延迟分钟数）。"""
        with self._lock:
            now = float(self._clock() if now is None else now)
            mins = int(minutes) if minutes is not None else int(self._cfg.get("snooze_min", 10))
            mins = max(1, mins)
            day = _day_of(now)
            self._snooze_until = now + mins * 60.0
            self._snooze_day = day
            return self._snooze_until

    def ignore_today(self, now: float | None = None) -> None:
        """今日不再提醒（当天有效，次日自动恢复）。"""
        with self._lock:
            now = float(self._clock() if now is None else now)
            day = _day_of(now)
            self._roll_day_locked(now, day)
            unit = self._days.setdefault(day, _new_unit(day))
            unit["ignored"] = True
            self._save_locked(force=True)

    def close(self, now: float | None = None) -> None:
        """程序正常退出：把进行中的一段收尾到「最后一次键鼠操作」并落盘。"""
        with self._lock:
            now = float(self._clock() if now is None else now)
            day = _day_of(now)
            self._roll_day_locked(now, day)
            if self._current is not None:
                self._close_current_locked(day)
            self._save_locked(force=True)

    def set_break_seconds(self, seconds: float) -> None:
        """同步「起身判定」阈值（连续多久无键鼠操作算离开）。"""
        with self._lock:
            self._break_s = max(60.0, float(seconds))

    def reset_snooze(self) -> None:
        with self._lock:
            self._snooze_until = 0.0
            self._snooze_day = ""