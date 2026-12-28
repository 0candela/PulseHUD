"""健康数据 SQLite 持久化仓库（stdlib sqlite3，本地单文件）。

表结构：
  samples    原始采样（心率 / 三窗口 HRV / 频域 / 呼吸 / 专注分 / 模式）
  daily      按天汇总缓存（平均心率 / 平均 HRV / 高压占比 / 有效专注秒数 / 报告路径）
  sessions   游戏单局记录（统计 + 判定 + 报告路径）
  highlights 单局高光节点

查询约定：日内统计（daily_stats / hour_distribution）在每天首次查询时
从 SQLite 构建一次增量状态（样本数/均值累加和/高压时长按心率分桶权重/
24 小时分桶），之后每条新样本在 insert_sample 里 O(1) 更新该状态，页面
反复刷新只需读内存。高压阈值统一由 ``pressure_threshold()`` 产出
（daily_stats 与 hour_distribution 共用同一口径）。
"""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path


def pressure_threshold(high_bpm: int = 118, high_delta: int = 30,
                       resting_bpm: float | None = None) -> int:
    """全项目唯一的高压判定阈值：max(下限, 个人静息 + 上浮) 取较小值的高压线。

    与历史行为保持一致：默认 118；有个人静息基准时取 ``min(high_bpm, resting + delta)``。
    """
    threshold = int(high_bpm)
    if resting_bpm and resting_bpm > 0:
        threshold = min(threshold, int(round(float(resting_bpm) + float(high_delta))))
    return threshold


class HealthStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=5.0)
        self._conn.row_factory = sqlite3.Row
        self._pending_inserts = 0
        # 按天增量统计缓存（懒加载：首次查询某天时从库构建，之后随新样本增量更新）
        self._day_states: dict[str, dict] = {}
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._create_schema()

    def _create_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS samples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL NOT NULL,
                day TEXT NOT NULL,
                bpm INTEGER NOT NULL,
                zone INTEGER NOT NULL DEFAULT 1,
                rmssd REAL,
                pnn50 REAL,
                sdnn REAL,
                lf_hf REAL,
                resp REAL,
                focus REAL,
                mode TEXT DEFAULT 'normal',
                rr_n INTEGER DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_samples_day ON samples(day);
            CREATE INDEX IF NOT EXISTS idx_samples_day_ts ON samples(day, ts);
            CREATE INDEX IF NOT EXISTS idx_samples_ts ON samples(ts);
            CREATE TABLE IF NOT EXISTS daily (
                day TEXT PRIMARY KEY,
                avg_bpm REAL,
                avg_rmssd REAL,
                avg_sdnn REAL,
                high_pct REAL,
                focus_seconds REAL DEFAULT 0,
                distract_count INTEGER DEFAULT 0,
                sample_count INTEGER DEFAULT 0,
                report_path TEXT DEFAULT '',
                updated_at REAL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT DEFAULT 'game',
                started_at REAL NOT NULL,
                ended_at REAL,
                avg_bpm REAL,
                min_bpm INTEGER,
                max_bpm INTEGER,
                range_bpm INTEGER,
                verdict TEXT DEFAULT '',
                report_path TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS highlights (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                ts REAL NOT NULL,
                bpm INTEGER NOT NULL,
                note TEXT DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_highlights_session ON highlights(session_id);
            """
        )
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.commit()
                self._conn.close()
            except Exception:
                pass
            self._day_states.clear()

    def flush(self) -> None:
        """提交延迟写入的样本批次（runtime 在采样锁外按秒/按条数调用）。"""
        with self._lock:
            if self._pending_inserts:
                self._conn.commit()
                self._pending_inserts = 0

    # ================================================================
    # 按天增量统计状态（内部实现，调用方需已持 self._lock）
    # ================================================================
    @staticmethod
    def _empty_day_state() -> dict:
        return {
            "n": 0,
            "sum_bpm": 0.0, "max_bpm": None, "min_bpm": None,
            "sum_rmssd": 0.0, "n_rmssd": 0,
            "sum_sdnn": 0.0, "n_sdnn": 0,
            "sum_pnn50": 0.0, "n_pnn50": 0,
            "total": 0.0,            # 当日样本时长权重总和（含末条 1s）
            "weights": {},           # bpm -> 该心率贡献的时长权重总和
            "last_ts": None, "last_bpm": None,
            "hour_total": [0] * 24,
            "hour_rest": [0] * 24,   # zone <= 0
            "hour_zone_high": [0] * 24,  # zone >= 2（兼容旧口径）
            "hour_bpm": [None] * 24,  # 每小时的心率计数分布 {bpm: count}
        }

    @staticmethod
    def _add_sample_to_hour_state(st: dict, ts: float, bpm: int, zone: int) -> None:
        h = int(time.localtime(float(ts)).tm_hour) % 24
        st["hour_total"][h] += 1
        if zone <= 0:
            st["hour_rest"][h] += 1
        if zone >= 2:
            st["hour_zone_high"][h] += 1
        hb = st["hour_bpm"][h]
        if hb is None:
            hb = {}
            st["hour_bpm"][h] = hb
        hb[bpm] = hb.get(bpm, 0) + 1

    def _build_day_state_locked(self, day: str) -> dict:
        """从 SQLite 构建某天的统计状态（等价于旧的全量聚合结果）。"""
        st = self._empty_day_state()
        agg = self._conn.execute(
            "SELECT COUNT(*) AS n, SUM(bpm) AS sum_bpm, MAX(bpm) AS max_bpm,"
            " MIN(bpm) AS min_bpm, SUM(rmssd) AS sum_rmssd, COUNT(rmssd) AS n_rmssd,"
            " SUM(sdnn) AS sum_sdnn, COUNT(sdnn) AS n_sdnn,"
            " SUM(pnn50) AS sum_pnn50, COUNT(pnn50) AS n_pnn50"
            " FROM samples WHERE day=?",
            (day,),
        ).fetchone()
        n = int(agg["n"] or 0) if agg is not None else 0
        if n > 0:
            st["n"] = n
            st["sum_bpm"] = float(agg["sum_bpm"] or 0.0)
            st["max_bpm"] = int(agg["max_bpm"])
            st["min_bpm"] = int(agg["min_bpm"])
            st["sum_rmssd"] = float(agg["sum_rmssd"] or 0.0)
            st["n_rmssd"] = int(agg["n_rmssd"] or 0)
            st["sum_sdnn"] = float(agg["sum_sdnn"] or 0.0)
            st["n_sdnn"] = int(agg["n_sdnn"] or 0)
            st["sum_pnn50"] = float(agg["sum_pnn50"] or 0.0)
            st["n_pnn50"] = int(agg["n_pnn50"] or 0)
        rows = self._conn.execute(
            "SELECT ts, bpm, zone FROM samples WHERE day=? ORDER BY ts ASC, id ASC",
            (day,),
        ).fetchall()
        weights: dict[int, float] = st["weights"]
        total = 0.0
        last_ts = None
        last_bpm = None
        for i, r in enumerate(rows):
            ts = float(r["ts"])
            bpm = int(r["bpm"])
            zone = int(r["zone"])
            if i + 1 < len(rows):
                dt = max(0.0, min(5.0, float(rows[i + 1]["ts"]) - ts))
            else:
                dt = 1.0
            total += dt
            weights[bpm] = weights.get(bpm, 0.0) + dt
            self._add_sample_to_hour_state(st, ts, bpm, zone)
            last_ts = ts
            last_bpm = bpm
        st["total"] = total
        st["last_ts"] = last_ts
        st["last_bpm"] = last_bpm
        self._day_states[day] = st
        return st

    def _apply_sample_to_day_state_locked(self, st: dict, ts: float, bpm: int,
                                          zone: int, rmssd, pnn50, sdnn) -> bool:
        """把一条新样本增量并入已有状态；时间倒序时返回 False 由调用方失效重建。"""
        last_ts = st["last_ts"]
        if last_ts is not None and ts < float(last_ts):
            return False
        weights: dict[int, float] = st["weights"]
        if last_ts is None:
            st["total"] += 1.0
            weights[bpm] = weights.get(bpm, 0.0) + 1.0
        else:
            gap = max(0.0, min(5.0, ts - float(last_ts)))
            st["total"] += gap
            last_bpm = int(st["last_bpm"])
            weights[last_bpm] = weights.get(last_bpm, 0.0) + (gap - 1.0)
            weights[bpm] = weights.get(bpm, 0.0) + 1.0
        st["last_ts"] = ts
        st["last_bpm"] = bpm
        st["n"] += 1
        st["sum_bpm"] += float(bpm)
        st["max_bpm"] = bpm if st["max_bpm"] is None else max(int(st["max_bpm"]), bpm)
        st["min_bpm"] = bpm if st["min_bpm"] is None else min(int(st["min_bpm"]), bpm)
        if rmssd is not None:
            st["sum_rmssd"] += float(rmssd)
            st["n_rmssd"] += 1
        if sdnn is not None:
            st["sum_sdnn"] += float(sdnn)
            st["n_sdnn"] += 1
        if pnn50 is not None:
            st["sum_pnn50"] += float(pnn50)
            st["n_pnn50"] += 1
        self._add_sample_to_hour_state(st, ts, bpm, zone)
        return True

    def _day_state_locked(self, day: str) -> dict:
        st = self._day_states.get(day)
        if st is None:
            st = self._build_day_state_locked(day)
        return st

    # ================================================================
    # samples
    # ================================================================
    def insert_sample(self, *, ts: float, day: str, bpm: int, zone: int = 1,
                      rmssd: float | None = None, pnn50: float | None = None,
                      sdnn: float | None = None, lf_hf: float | None = None,
                      resp: float | None = None, focus: float | None = None,
                      mode: str = "normal", rr_n: int = 0, commit: bool = True) -> None:
        """写入一条样本。

        ``commit=False`` 时先挂起，最多积累 8 条或由调用方 ``flush()`` 后统一提交，
        避免每秒一次磁盘提交卡住采样线程/界面快照。默认仍立即提交（兼容旧调用与测试）。
        """
        with self._lock:
            self._conn.execute(
                "INSERT INTO samples(ts,day,bpm,zone,rmssd,pnn50,sdnn,lf_hf,resp,focus,mode,rr_n)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (float(ts), day, int(bpm), int(zone), rmssd, pnn50, sdnn,
                 lf_hf, resp, focus, mode, int(rr_n)),
            )
            st = self._day_states.get(day)
            if st is not None:
                if not self._apply_sample_to_day_state_locked(
                    st, float(ts), int(bpm), int(zone), rmssd, pnn50, sdnn
                ):
                    # 时间倒序（极少见）：丢弃缓存，下次查询按时间序重建
                    self._day_states.pop(day, None)
            if commit:
                self._conn.commit()
                self._pending_inserts = 0
            else:
                self._pending_inserts += 1
                if self._pending_inserts >= 8:
                    self._conn.commit()
                    self._pending_inserts = 0

    def samples_for_day(self, day: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM samples WHERE day=? ORDER BY ts ASC", (day,)
            ).fetchall()
        return [dict(r) for r in rows]

    def recent_samples(self, limit: int = 10) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM samples ORDER BY ts DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def series_since(self, day: str, since_ts: float,
                     until_ts: float | None = None) -> list[tuple[float, int, float | None]]:
        """返回某天 ``since_ts`` 起的逐样本 ``(ts, bpm, focus)`` 序列，按时间升序。

        用于任务模式窗口的实时心率曲线（bpm）与专注度曲线（focus，未在工作模式时为 None）。
        与 ``insert_sample(commit=False)`` 共用同一连接，尚未提交的样本同样可见。
        """
        with self._lock:
            if until_ts is None:
                rows = self._conn.execute(
                    "SELECT ts, bpm, focus FROM samples WHERE day=? AND ts>=? ORDER BY ts ASC",
                    (str(day), float(since_ts)),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT ts, bpm, focus FROM samples WHERE day=? AND ts>=? AND ts<=? ORDER BY ts ASC",
                    (str(day), float(since_ts), float(until_ts)),
                ).fetchall()
        return [(float(r[0]), int(r[1]), None if r[2] is None else float(r[2])) for r in rows]

    def sample_days(self) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT DISTINCT day FROM samples ORDER BY day ASC"
            ).fetchall()
        return [str(r[0]) for r in rows]

    def cleanup_before(self, cutoff_day: str) -> int:
        """清理 cutoff_day 之前的所有数据：原始样本 / 日汇总 / 已结束的旧单局与高光。"""
        with self._lock:
            cur = self._conn.execute("DELETE FROM samples WHERE day < ?", (cutoff_day,))
            deleted_samples = int(cur.rowcount or 0)
            try:
                self._conn.execute("DELETE FROM daily WHERE day < ?", (cutoff_day,))
                cutoff_ts = time.mktime(time.strptime(cutoff_day, "%Y-%m-%d"))
                self._conn.execute(
                    "DELETE FROM highlights WHERE session_id IN"
                    " (SELECT id FROM sessions WHERE started_at < ?)", (cutoff_ts,)
                )
                self._conn.execute("DELETE FROM sessions WHERE started_at < ?", (cutoff_ts,))
            except ValueError:
                pass
            # 顺带清理没有归属的孤儿高光
            self._conn.execute(
                "DELETE FROM highlights WHERE session_id NOT IN (SELECT id FROM sessions)"
            )
            self._conn.commit()
            self._pending_inserts = 0
            self._day_states.clear()
            return deleted_samples

    def delete_old_sessions(self, before_ts: float | None = None) -> int:
        """删除已结束的单局及其高光；给定 before_ts 时只删开始于该时间之前的。"""
        with self._lock:
            if before_ts is None:
                ids = [int(r[0]) for r in self._conn.execute(
                    "SELECT id FROM sessions WHERE ended_at IS NOT NULL").fetchall()]
            else:
                ids = [int(r[0]) for r in self._conn.execute(
                    "SELECT id FROM sessions WHERE ended_at IS NOT NULL AND started_at < ?",
                    (float(before_ts),)).fetchall()]
            for sid in ids:
                self._conn.execute("DELETE FROM highlights WHERE session_id=?", (sid,))
                self._conn.execute("DELETE FROM sessions WHERE id=?", (sid,))
            if ids:
                self._conn.commit()
            return len(ids)

    # ================================================================
    # daily
    # ================================================================
    def daily_row(self, day: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM daily WHERE day=?", (day,)).fetchone()
        return dict(row) if row is not None else None

    def upsert_daily(self, day: str, **fields) -> dict:
        """一次 SQL 完成合并写入（不再先 SELECT 再整行覆盖），未传入的列保留原值。"""
        allowed = ("avg_bpm", "avg_rmssd", "avg_sdnn", "high_pct", "focus_seconds",
                   "distract_count", "sample_count", "report_path")
        vals = {k: fields.get(k) for k in allowed}
        with self._lock:
            self._conn.execute(
                "INSERT INTO daily(day,avg_bpm,avg_rmssd,avg_sdnn,high_pct,focus_seconds,"
                "distract_count,sample_count,report_path,updated_at)"
                " VALUES(?,?,?,?,?,COALESCE(?,0),COALESCE(?,0),COALESCE(?,0),COALESCE(?,''),?)"
                " ON CONFLICT(day) DO UPDATE SET"
                " avg_bpm=COALESCE(excluded.avg_bpm, daily.avg_bpm),"
                " avg_rmssd=COALESCE(excluded.avg_rmssd, daily.avg_rmssd),"
                " avg_sdnn=COALESCE(excluded.avg_sdnn, daily.avg_sdnn),"
                " high_pct=COALESCE(excluded.high_pct, daily.high_pct),"
                " focus_seconds=COALESCE(excluded.focus_seconds, daily.focus_seconds),"
                " distract_count=COALESCE(excluded.distract_count, daily.distract_count),"
                " sample_count=COALESCE(excluded.sample_count, daily.sample_count),"
                " report_path=COALESCE(excluded.report_path, daily.report_path),"
                " updated_at=excluded.updated_at",
                (
                    day, vals["avg_bpm"], vals["avg_rmssd"], vals["avg_sdnn"],
                    vals["high_pct"],
                    None if vals["focus_seconds"] is None else float(vals["focus_seconds"]),
                    None if vals["distract_count"] is None else int(vals["distract_count"]),
                    None if vals["sample_count"] is None else int(vals["sample_count"]),
                    None if vals["report_path"] is None else str(vals["report_path"]),
                    time.time(),
                ),
            )
            self._conn.commit()
            self._pending_inserts = 0
            row = self._conn.execute("SELECT * FROM daily WHERE day=?", (day,)).fetchone()
        return dict(row) if row is not None else {"day": day, **vals}

    def daily_stats(self, day: str, *, high_bpm: int = 118,
                    high_delta: int = 30, resting_bpm: float | None = None) -> dict:
        """当日统计：读取按天增量状态（首次查询构建一次，之后 O(1) 读取）。"""
        with self._lock:
            st = self._day_state_locked(day)
            daily = self._conn.execute("SELECT * FROM daily WHERE day=?", (day,)).fetchone()
            daily = dict(daily) if daily is not None else {}
            n = int(st["n"])
            if n <= 0:
                return {
                    "day": day, "sample_count": 0, "avg_bpm": 0.0, "max_bpm": 0, "min_bpm": 0,
                    "avg_rmssd": 0.0, "avg_sdnn": 0.0, "avg_pnn50": 0.0,
                    "high_pct": 0.0, "high_seconds": 0.0, "total_seconds": 0.0,
                    "focus_seconds": float(daily.get("focus_seconds") or 0.0),
                    "distract_count": int(daily.get("distract_count") or 0),
                    "report_path": str(daily.get("report_path") or ""),
                }
            threshold = pressure_threshold(high_bpm, high_delta, resting_bpm)
            total = float(st["total"])
            high = 0.0
            for bpm_val, weight in st["weights"].items():
                if int(bpm_val) >= threshold:
                    high += float(weight)

            def _avg(sum_key: str, n_key: str) -> float:
                cnt = int(st[n_key])
                return round(float(st[sum_key]) / cnt, 1) if cnt > 0 else 0.0

            return {
                "day": day,
                "sample_count": n,
                "avg_bpm": _avg("sum_bpm", "n"),
                "max_bpm": int(st["max_bpm"]),
                "min_bpm": int(st["min_bpm"]),
                "avg_rmssd": _avg("sum_rmssd", "n_rmssd"),
                "avg_sdnn": _avg("sum_sdnn", "n_sdnn"),
                "avg_pnn50": _avg("sum_pnn50", "n_pnn50"),
                "high_pct": round(high / total * 100.0, 1) if total > 0 else 0.0,
                "high_seconds": round(high, 1),
                "total_seconds": round(total, 1),
                "focus_seconds": float(daily.get("focus_seconds") or 0.0),
                "distract_count": int(daily.get("distract_count") or 0),
                "report_path": str(daily.get("report_path") or ""),
            }

    def trend(self, end_day: str, days: int) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM daily WHERE day <= ? ORDER BY day DESC LIMIT ?",
                (end_day, int(days)),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def baseline(self, before_day: str, days: int) -> dict:
        """取 before_day 之前最多 days 天的日汇总作为个人基准。"""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM daily WHERE day < ? AND sample_count > 0"
                " ORDER BY day DESC LIMIT ?",
                (before_day, int(days)),
            ).fetchall()
        items = [dict(r) for r in reversed(rows)]
        valid = [r for r in items if r.get("avg_bpm")]
        if not valid:
            return {"days": len(items), "avg_bpm": 0.0, "avg_rmssd": 0.0,
                    "avg_sdnn": 0.0, "resting_bpm": 0.0}
        avg_bpm = sum(float(r["avg_bpm"]) for r in valid) / len(valid)
        rms = [float(r["avg_rmssd"]) for r in valid if r.get("avg_rmssd")]
        sdns = [float(r["avg_sdnn"]) for r in valid if r.get("avg_sdnn")]
        return {
            "days": len(valid),
            "avg_bpm": round(avg_bpm, 1),
            "avg_rmssd": round(sum(rms) / len(rms), 1) if rms else 0.0,
            "avg_sdnn": round(sum(sdns) / len(sdns), 1) if sdns else 0.0,
            "resting_bpm": round(min(float(r["avg_bpm"]) for r in valid), 1),
        }

    def hour_distribution(self, day: str, period: bool = False, *,
                          high_bpm: int | None = None, high_delta: int = 30,
                          resting_bpm: float | None = None) -> list[dict]:
        """时段状态分布（读取按天增量状态，桶定义与旧 SQL 版完全一致）。

        传入 ``high_bpm`` 时，高压桶使用与 ``daily_stats`` 完全相同的
        ``pressure_threshold(high_bpm, high_delta, resting_bpm)`` 判定；
        未传入时兼容旧行为按样本 zone=2 计数。静息桶始终使用三色显示 zone<=0。
        """
        with self._lock:
            st = self._day_state_locked(day)
            threshold = None if high_bpm is None else pressure_threshold(
                high_bpm, high_delta, resting_bpm
            )
            hourly: list[tuple[int, int, int, int]] = []  # (total, rest, high, normal)
            for h in range(24):
                total_n = int(st["hour_total"][h])
                rest_n = int(st["hour_rest"][h])
                if threshold is None:
                    high_n = int(st["hour_zone_high"][h])
                else:
                    hb = st["hour_bpm"][h] or {}
                    high_n = sum(int(cnt) for bval, cnt in hb.items() if int(bval) >= threshold)
                normal_n = max(0, total_n - rest_n - high_n)
                hourly.append((total_n, rest_n, high_n, normal_n))
        if period:
            out = [
                {"label": "凌晨", "rest": 0, "normal": 0, "high": 0},
                {"label": "上午", "rest": 0, "normal": 0, "high": 0},
                {"label": "下午", "rest": 0, "normal": 0, "high": 0},
                {"label": "晚上", "rest": 0, "normal": 0, "high": 0},
            ]
            for h in range(24):
                idx = 0 if h < 6 else (1 if h < 12 else (2 if h < 18 else 3))
                _total, rest_n, high_n, normal_n = hourly[h]
                out[idx]["rest"] += rest_n
                out[idx]["high"] += high_n
                out[idx]["normal"] += normal_n
            return out
        out = [{"label": f"{h:02d}", "rest": 0, "normal": 0, "high": 0} for h in range(24)]
        for h in range(24):
            _total, rest_n, high_n, normal_n = hourly[h]
            out[h]["rest"] = rest_n
            out[h]["high"] = high_n
            out[h]["normal"] = normal_n
        return out

    # ================================================================
    # sessions / highlights
    # ================================================================
    def create_session(self, started_at: float, kind: str = "game") -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO sessions(kind,started_at) VALUES(?,?)", (kind, float(started_at))
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def finish_session(self, session_id: int, *, ended_at: float, avg_bpm: float,
                       min_bpm: int, max_bpm: int, range_bpm: int,
                       verdict: str, report_path: str = "") -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET ended_at=?, avg_bpm=?, min_bpm=?, max_bpm=?,"
                " range_bpm=?, verdict=?, report_path=? WHERE id=?",
                (float(ended_at), float(avg_bpm), int(min_bpm), int(max_bpm),
                 int(range_bpm), verdict, report_path, int(session_id)),
            )
            self._conn.commit()

    def add_highlight(self, session_id: int, ts: float, bpm: int, note: str = "") -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO highlights(session_id,ts,bpm,note) VALUES(?,?,?,?)",
                (int(session_id), float(ts), int(bpm), note),
            )
            self._conn.commit()

    def session_highlights(self, session_id: int) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM highlights WHERE session_id=? ORDER BY ts ASC", (int(session_id),)
            ).fetchall()
        return [dict(r) for r in rows]

    def latest_session(self) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM sessions WHERE ended_at IS NOT NULL ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return dict(row) if row is not None else None

    def session_count(self, day: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM sessions WHERE ended_at IS NOT NULL AND date(ended_at,'unixepoch','localtime')=?",
                (day,),
            ).fetchone()
        return int(row[0]) if row else 0