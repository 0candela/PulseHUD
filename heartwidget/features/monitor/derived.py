"""DerivedStats：MonitorRuntime 的 HealthStore 只读聚合器。

只转发只读统计查询与身体状态公式；不持有 Runtime/MonitorState/MonitorWriter/
FeatureStore，不创建连接、锁或线程，不读写缓存，不捕获异常。
"""

from __future__ import annotations

from ...data.health_store import HealthStore


class DerivedStats:
    """只读查询 HealthStore；不吸收任何写入、提交或清理职责。"""

    def __init__(self, store: HealthStore) -> None:
        self.store = store

    def baseline(self, before_day: str, days: int) -> dict:
        return self.store.baseline(before_day, int(days))

    def body_state(self, day: str, *, baseline_days: int, min_days: int) -> dict:
        baseline = self.store.baseline(day, baseline_days)
        stats = self.store.daily_stats(day)
        today_avg = float(stats.get("avg_bpm") or 0.0)
        days = int(baseline.get("days") or 0)
        if days < min_days or not baseline.get("avg_bpm"):
            label = "基准积累中"
        else:
            base = float(baseline["avg_bpm"])
            pct = (today_avg - base) / base * 100.0 if today_avg > 0 else 0.0
            if pct <= -3.0:
                label = "轻松"
            elif pct <= 5.0:
                label = "正常"
            elif pct <= 12.0:
                label = "偏紧张"
            else:
                label = "需休息"
        return {"label": label, "days": days, "avg_bpm": float(baseline.get("avg_bpm") or 0.0),
                "today_avg": today_avg}

    def daily_stats(self, day: str, *, high_bpm: int, high_delta: int,
                    resting_bpm: float | None = None) -> dict:
        return self.store.daily_stats(
            day, high_bpm=high_bpm, high_delta=high_delta, resting_bpm=resting_bpm,
        )

    def trend(self, end_day: str, days: int) -> list[dict]:
        return self.store.trend(end_day, int(days))

    def hour_distribution(self, day: str, period: bool, *, high_bpm: int | None,
                          high_delta: int, resting_bpm: float | None = None) -> list[dict]:
        return self.store.hour_distribution(
            day, period, high_bpm=high_bpm, high_delta=high_delta, resting_bpm=resting_bpm,
        )

    def series_since(self, day: str, since_ts: float,
                     until_ts: float | None = None) -> list[tuple[float, int, float | None]]:
        return self.store.series_since(day, since_ts, until_ts)