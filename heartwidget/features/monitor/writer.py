"""MonitorWriter：MonitorRuntime 的 HealthStore 写入协调者。

只转发 SQLite 写入调用，不持有锁、不创建连接、不吞异常、不合并事务。
调用方继续负责既有锁窗口、异常边界与报告/其他持久化职责。
"""

from __future__ import annotations

import time

from ...data.health_store import HealthStore


class MonitorWriter:
    """仅协调 HealthStore 写入；不访问 MonitorState 或 MonitorRuntime。"""

    def __init__(self, store: HealthStore) -> None:
        self.store = store
        self._last_flush_mono = time.monotonic()

    def record_sample(self, *, ts: float, day: str, bpm: int, zone: int = 1,
                      rmssd: float | None = None, pnn50: float | None = None,
                      sdnn: float | None = None, lf_hf: float | None = None,
                      resp: float | None = None, focus: float | None = None,
                      mode: str = "normal", rr_n: int = 0) -> None:
        self.store.insert_sample(
            ts=ts, day=day, bpm=bpm, zone=zone,
            rmssd=rmssd, pnn50=pnn50, sdnn=sdnn,
            lf_hf=lf_hf, resp=resp, focus=focus,
            mode=mode, rr_n=rr_n, commit=False,
        )

    def upsert_daily(self, day: str, **fields) -> dict:
        return self.store.upsert_daily(day, **fields)

    def create_session(self, started_at: float, kind: str = "game") -> int:
        return self.store.create_session(started_at, kind)

    def finish_session(self, session_id: int, *, ended_at: float, avg_bpm: float,
                       min_bpm: int, max_bpm: int, range_bpm: int,
                       verdict: str, report_path: str = "") -> None:
        return self.store.finish_session(
            session_id, ended_at=ended_at, avg_bpm=avg_bpm,
            min_bpm=min_bpm, max_bpm=max_bpm, range_bpm=range_bpm,
            verdict=verdict, report_path=report_path,
        )

    def add_highlight(self, session_id: int, ts: float, bpm: int, note: str = "") -> None:
        return self.store.add_highlight(session_id, ts, bpm, note)

    def cleanup_before(self, cutoff_day: str) -> int:
        return self.store.cleanup_before(cutoff_day)

    def flush(self) -> None:
        return self.store.flush()

    def flush_if_due(self, now_mono: float) -> bool:
        if now_mono - self._last_flush_mono >= 1.0:
            self._last_flush_mono = now_mono
            self.flush()
            return True
        return False

    def close(self) -> None:
        return self.store.close()