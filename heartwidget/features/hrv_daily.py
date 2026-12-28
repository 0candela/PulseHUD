"""实时 HRV 每日累计：每天的有效 HRV 统计持久化，蓝牙断开 / 程序重启都不清零。

口径：
  · 有效时长 = 当天真正算出 HRV 指标（RMSSD 等非空）的采样时长之和；
  · 每日各指标均值 = 当天全部有效样本的算术平均（由累计和 / 计数得到，可断点续算）；
  · 近 7 天长期趋势用「按有效时长加权」：每天权重 = min(当日有效时长, 每日上限)，
    不足上限按有效时间算，达到或超过上限都按上限算 —— 默认上限 6 小时
    （清醒时段约 12~16 小时，取半天 6 小时做权重封顶，避免某一天戴得久就主导均值；
    即使某天超过 6 小时，也按 6 小时计入，不额外放大权重）；
  · 「什么时候断过」复用连接会话日志 connect_sessions.json（断开开始 / 重新连上 / 原因）。
"""

from __future__ import annotations

import datetime as _dt
import json
import math
import threading
import time
from pathlib import Path

METRICS: tuple[str, ...] = ("rmssd", "pnn50", "sdnn", "lf_hf", "resp")
DEFAULT_WEEK_DAYS = 7
DEFAULT_CAP_HOURS = 6.0
_SAVE_INTERVAL_S = 5.0
_KEEP_DAYS = 61
_MAX_DT_S = 5.0     # 单次样本最多计入哪么多秒（防止程序卡顿 / 长间隔把有效时长算多）


def _new_unit(day: str) -> dict:
    return {
        "day": day,
        "effective_seconds": 0.0,
        "samples": 0,
        "sums": {m: 0.0 for m in METRICS},
        "counts": {m: 0 for m in METRICS},
    }


class HrvDailyLog:
    """线程安全：add_sample 来自采集线程，summary / weighted 来自 UI 线程。"""

    def __init__(self, path: str | Path | None = None, *,
                 cap_hours: float = DEFAULT_CAP_HOURS, clock=time.time) -> None:
        self._path = Path(path) if path else None
        self._cap_s = max(0.0, float(cap_hours)) * 3600.0
        self._clock = clock
        self._lock = threading.RLock()
        self._days: dict[str, dict] = {}
        self._last_save_mono = 0.0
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
        if not isinstance(days, dict):
            return
        for key, item in days.items():
            if not isinstance(item, dict):
                continue
            day = str(item.get("day") or key or "")
            if not day:
                continue
            unit = _new_unit(day)
            try:
                unit["effective_seconds"] = max(0.0, float(item.get("effective_seconds") or 0.0))
                unit["samples"] = max(0, int(item.get("samples") or 0))
            except (TypeError, ValueError):
                continue
            sums = item.get("sums") if isinstance(item.get("sums"), dict) else {}
            counts = item.get("counts") if isinstance(item.get("counts"), dict) else {}
            for m in METRICS:
                try:
                    s = float(sums.get(m) or 0.0)
                    c = max(0, int(counts.get(m) or 0))
                except (TypeError, ValueError):
                    s, c = 0.0, 0
                if not math.isfinite(s) or s < 0.0:
                    s = 0.0
                if c <= 0:
                    s, c = 0.0, 0
                unit["sums"][m] = s
                unit["counts"][m] = c
            self._days[day] = unit
        if len(self._days) > _KEEP_DAYS:
            self._days = dict(sorted(self._days.items())[-_KEEP_DAYS:])

    def _save_locked(self, *, force: bool = False) -> None:
        if self._path is None:
            return
        now_mono = time.monotonic()
        if not force and now_mono - self._last_save_mono < _SAVE_INTERVAL_S:
            return
        self._last_save_mono = now_mono
        payload = {
            "version": 1,
            "saved_at": time.time(),
            "cap_hours": round(self._cap_s / 3600.0, 2),
            "days": {day: unit for day, unit in self._days.items()},
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_name(self._path.name + ".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self._path)
        except OSError:
            pass

    # ------------------------------------------------------------------
    # 累计
    # ------------------------------------------------------------------
    def add_sample(self, wall: float, dt: float, values: dict) -> bool:
        """记一次 HRV 样本。values: 指标名 → 数值或 None；全部为空则不计有效时长。"""
        if not isinstance(values, dict):
            return False
        clean: dict[str, float] = {}
        for m in METRICS:
            v = values.get(m)
            if v is None:
                continue
            try:
                fv = float(v)
            except (TypeError, ValueError):
                continue
            if math.isfinite(fv):
                clean[m] = fv
        if not clean:
            return False
        try:
            dt_f = float(dt)
        except (TypeError, ValueError):
            return False
        if not math.isfinite(dt_f) or dt_f <= 0.0:
            return False
        dt_f = min(_MAX_DT_S, dt_f)
        wall = float(wall if wall is not None else self._clock())
        day = time.strftime("%Y-%m-%d", time.localtime(wall))
        with self._lock:
            unit = self._days.setdefault(day, _new_unit(day))
            unit["effective_seconds"] = float(unit["effective_seconds"]) + dt_f
            unit["samples"] = int(unit["samples"]) + 1
            for m, v in clean.items():
                unit["sums"][m] = float(unit["sums"].get(m, 0.0)) + v
                unit["counts"][m] = int(unit["counts"].get(m, 0)) + 1
            if len(self._days) > _KEEP_DAYS:
                for k in sorted(self._days)[:-_KEEP_DAYS]:
                    self._days.pop(k, None)
            self._save_locked(force=False)
        return True

    def close(self, now: float | None = None) -> None:
        with self._lock:
            self._save_locked(force=True)

    # ------------------------------------------------------------------
    # 读取
    # ------------------------------------------------------------------
    def _unit_avg_locked(self, unit: dict | None) -> dict[str, float | None]:
        avg: dict[str, float | None] = {}
        for m in METRICS:
            c = int((unit or {}).get("counts", {}).get(m, 0) or 0)
            s = float((unit or {}).get("sums", {}).get(m, 0.0) or 0.0)
            avg[m] = round(s / c, 3) if c > 0 else None
        return avg

    def summary(self, day: str | None = None, now: float | None = None) -> dict:
        """某一天的 HRV 累计摘要（默认今天）。"""
        if not day:
            now = float(self._clock() if now is None else now)
            day = time.strftime("%Y-%m-%d", time.localtime(now))
        with self._lock:
            unit = self._days.get(day)
            if unit is None:
                return {
                    "day": day, "effective_seconds": 0.0, "weight_seconds": 0.0,
                    "samples": 0, "avg": {m: None for m in METRICS},
                    "has_data": False, "cap_hours": round(self._cap_s / 3600.0, 2),
                }
            eff = float(unit["effective_seconds"])
            return {
                "day": day,
                "effective_seconds": round(eff, 1),
                "weight_seconds": round(min(eff, self._cap_s), 1),
                "samples": int(unit["samples"]),
                "avg": self._unit_avg_locked(unit),
                "has_data": eff > 0.0,
                "cap_hours": round(self._cap_s / 3600.0, 2),
            }

    def weighted_summary(self, days: int = DEFAULT_WEEK_DAYS, end_day: str | None = None,
                         now: float | None = None) -> dict:
        """近 N 天按「有效时长（每日封顶）加权」的汇总，供长期趋势使用。"""
        days = max(1, int(days))
        now = float(self._clock() if now is None else now)
        end = _dt.date.fromisoformat(end_day) if end_day else _dt.date.fromtimestamp(now)
        with self._lock:
            items: list[dict] = []
            for i in range(days - 1, -1, -1):
                key = (end - _dt.timedelta(days=i)).isoformat()
                unit = self._days.get(key)
                eff = float(unit["effective_seconds"]) if unit else 0.0
                weight = min(eff, self._cap_s)
                items.append({
                    "day": key,
                    "effective_seconds": round(eff, 1),
                    "weight_seconds": round(weight, 1),
                    "samples": int(unit["samples"]) if unit else 0,
                    "avg": self._unit_avg_locked(unit),
                })
            agg: dict[str, float | None] = {}
            for m in METRICS:
                num = 0.0
                den = 0.0
                for it in items:
                    v = it["avg"].get(m)
                    w = float(it["weight_seconds"])
                    if v is None or w <= 0.0:
                        continue
                    num += w * float(v)
                    den += w
                agg[m] = round(num / den, 3) if den > 0.0 else None
            total_w = sum(float(it["weight_seconds"]) for it in items)
            return {
                "days": days,
                "cap_hours": round(self._cap_s / 3600.0, 2),
                "cap_seconds": self._cap_s,
                "items": items,
                "weight_seconds": round(total_w, 1),
                "days_with_data": sum(1 for it in items if it["effective_seconds"] > 0.0),
                "avg": agg,
                "has_data": total_w > 0.0,
            }