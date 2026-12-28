"""阶段 3 第三步：SnapshotFormatter 纯格式化与 Runtime 快照缓存/动态覆盖测试。"""

from __future__ import annotations

import ast
import copy
import dataclasses
import hashlib
import time
from pathlib import Path

import pytest

from heartwidget.features.activity_detect import NullProbe, SteamLibrary
from heartwidget.features.monitor.formatting import (
    SnapshotFormatInput,
    SnapshotFormatter,
    _fmt_duration,
    _fmt_sedentary_hm,
)
from heartwidget.features.runtime import MonitorRuntime
from heartwidget.features.sedentary import NullSedentaryProbe
from heartwidget.features.store import FeatureStore

ROOT = Path(__file__).resolve().parents[1]
FORMATTING_PATH = ROOT / "heartwidget" / "features" / "monitor" / "formatting.py"
RUNTIME_PATH = ROOT / "heartwidget" / "features" / "runtime.py"

DEFAULT_VIEW = {
    "hr": 82,
    "zcolor": "normal",
    "hrv_closed": False,
    "rmssd": 32.4,
    "rmssd_approx": False,
    "pnn50": 12.3,
    "pnn50_approx": False,
    "sdnn": 45.6,
    "sdnn_approx": False,
    "lf_hf": 1.23,
    "lf_approx": False,
    "resp": 14.2,
    "resp_approx": False,
    "rr_real_count": 5,
    "rr_real_seen": True,
    "mode": "normal",
    "focus_score": 88.6,
    "focus_feature_enabled": True,
    "effective_focus_s": 3661.0,
    "distract_alerted": False,
    "distract_count": 0,
    "distracting": False,
    "body_state": "正常",
    "body_days": 14,
    "body_avg_bpm": 76.2,
    "session_active": False,
    "session_stats": {},
    "highlights_count": 2,
    "last_verdict": "平稳",
    "report_path": "C:/tmp/report.html",
    "model_path": "C:/models/mech.glb",
    "quality": "high",
    "scale_pct": 100,
    "theme": "cyan",
    "max_particles": 24000,
    "budget": "medium",
    "trans_style": "glitch",
    "duration_ms": 450,
    "sample_total": 123,
    "dashboard_sample_count": 123,
    "dashboard_avg_bpm": 78.2,
    "dashboard_avg_rmssd": 45.6,
    "dashboard_high_pct": 7.5,
    "window": "5m",
    "intensity": "normal",
    "size": "large",
    "range_value": "7d",
    "granularity": "hour",
    "breath_text": "未开始",
    "horror_text": "已关闭",
    "counter_attack_text": "已关闭",
    "activity_text": "未操作",
    "human_text": "已关闭",
    "jiao_zhu_text": "待命 · 手动开始",
}


def _view(**overrides) -> SnapshotFormatInput:
    values = dict(DEFAULT_VIEW)
    values.update(overrides)
    return SnapshotFormatInput(**values)


def _day_ts() -> float:
    return time.mktime((2026, 12, 27, 12, 0, 0, 0, 0, -1))


# ----------------------------------------------------------------------
# 纯格式化：1..38 顺序、默认值、边界与参数
# ----------------------------------------------------------------------
def test_formatter_default_view_produces_exact_1_to_38_strings():
    formatter = SnapshotFormatter()
    values = formatter.format_values(_view())

    assert list(values.keys()) == list(range(1, 39))
    assert all(isinstance(v, str) for v in values.values())
    assert values == {
        1: "82 BPM",
        2: "真实 RR · 5 拍",
        3: "过滤生效中",
        4: "5 分钟",
        5: "正常黄 82",
        6: "标准联动",
        7: "32.4 ms",
        8: "12.3 %",
        9: "45.6 ms",
        10: "1.23",
        11: "14.2 次/分",
        12: "未开启",
        13: "89 分（未在工作模式）",
        14: "01:01:01",
        15: "未触发",
        16: "已生成",
        17: "未开启",
        18: "大号看板",
        19: "未开局",
        20: "平稳",
        21: "正常（基准 76）",
        22: "2 个高光",
        23: "mech.glb · 高清",
        24: "+100%",
        25: "赛博青",
        26: "上限 24000 · 中",
        27: "故障切片 · 450 ms",
        28: "SQLite · 123 条",
        29: "均 78 · HRV 46 · 高压 8%",
        30: "近 7 天",
        31: "按小时",
        32: "",
        33: "未开始",
        34: "已关闭",
        35: "已关闭",
        36: "未操作",
        37: "已关闭",
        38: "待命 · 手动开始",
    }


def test_formatter_waiting_collecting_and_fallback_boundaries():
    values = SnapshotFormatter().format_values(_view(
        hr=0,
        zcolor="normal",
        hrv_closed=True,
        rmssd=32.4,
        pnn50=None,
        sdnn=None,
        lf_hf=None,
        resp=None,
        rr_real_seen=False,
        rr_real_count=0,
        mode="normal",
        focus_score=None,
        focus_feature_enabled=True,
        effective_focus_s=0,
        body_state="基准积累中",
        body_days=0,
        body_avg_bpm=77.0,
        session_active=True,
        session_stats={},
        highlights_count=0,
        last_verdict="",
        report_path="",
        model_path="",
        quality="unknown",
        scale_pct=0,
        theme="unknown",
        max_particles=12000,
        budget="unknown",
        trans_style="unknown",
        duration_ms=0,
        sample_total=0,
        dashboard_sample_count=0,
        window="unknown",
        intensity="unknown",
        size="unknown",
        range_value="unknown",
        granularity="period",
    ))

    assert values[1] == "等待连接"
    assert values[2] == "设备无 RR"
    assert values[4] == "5 分钟"
    assert values[5] == "正常黄"
    assert values[6] == "标准联动"
    assert values[7] == values[8] == values[9] == values[10] == values[11] == "已关闭"
    assert values[12] == "未开启" and values[17] == "未开启"
    assert values[13] == "采集中"
    assert values[14] == "00:00:00"
    assert values[15] == "未触发"
    assert values[16] == "点击生成"
    assert values[18] == "大号看板"
    assert values[19] == "未开局"
    assert values[20] == "暂无单局"
    assert values[21] == "基准积累中"
    assert values[22] == "暂无高光"
    assert values[23] == "内置模型 · 标准"
    assert values[24] == "+0%"
    assert values[25] == "跟随三色"
    assert values[26] == "上限 12000 · 低"
    assert values[27] == "缩放脉冲 · 0 ms"
    assert values[28] == "SQLite · 0 条"
    assert values[29] == "暂无数据"
    assert values[30] == "近 7 天"
    assert values[31] == "按上午/下午/晚上"


def test_formatter_hrv_collecting_approx_closed():
    collecting = SnapshotFormatter().format_values(_view(
        hrv_closed=False,
        rmssd=None, rmssd_approx=False,
        pnn50=None, pnn50_approx=False,
        sdnn=None, sdnn_approx=False,
        lf_hf=None, lf_approx=False,
        resp=None, resp_approx=False,
    ))
    assert [collecting[i] for i in range(7, 12)] == ["采集中"] * 5

    approx = SnapshotFormatter().format_values(_view(
        hrv_closed=False,
        rmssd=32.4, rmssd_approx=True,
        pnn50=12.3, pnn50_approx=True,
        sdnn=45.6, sdnn_approx=True,
        lf_hf=1.234, lf_approx=True,
        resp=14.2, resp_approx=True,
    ))
    assert [approx[i] for i in range(7, 12)] == [
        "32.4 ms · 近似", "12.3 % · 近似", "45.6 ms · 近似",
        "1.23 · 近似", "14.2 次/分 · 近似",
    ]


@pytest.mark.parametrize(
    ("mode", "focus_enabled", "score", "focus_text", "work_text", "game_text"),
    [
        ("work", True, 88.6, "89 分", "已开启", "未开启"),
        ("work", False, 88.6, "89 分（未在工作模式）", "已开启", "未开启"),
        ("work", True, None, "采集中", "已开启", "未开启"),
        ("game", True, 88.6, "89 分（未在工作模式）", "未开启", "已开启"),
        ("game", True, None, "采集中", "未开启", "已开启"),
        ("normal", True, None, "采集中", "未开启", "未开启"),
    ],
)
def test_formatter_modes_and_focus_text(mode, focus_enabled, score,
                                         focus_text, work_text, game_text):
    values = SnapshotFormatter().format_values(_view(
        mode=mode, focus_feature_enabled=focus_enabled, focus_score=score))
    assert values[12] == work_text
    assert values[13] == focus_text
    assert values[17] == game_text


@pytest.mark.parametrize(
    ("alerted", "count", "distracting", "expected"),
    [
        (True, 3, True, "已提醒 3 次"),
        (True, 0, False, "已提醒 0 次"),
        (False, 9, True, "分心中"),
        (False, 9, False, "未触发"),
    ],
)
def test_formatter_distract_tri_state(alerted, count, distracting, expected):
    values = SnapshotFormatter().format_values(_view(
        distract_alerted=alerted, distract_count=count, distracting=distracting))
    assert values[15] == expected


def test_formatter_session_body_dashboard_and_parameter_variants():
    session = _view(
        session_active=True,
        session_stats={"avg_bpm": 88.4, "max_bpm": 120, "range_bpm": 30},
        body_state="偏紧张", body_days=3, body_avg_bpm=74.6,
        dashboard_sample_count=2, dashboard_avg_bpm=0, dashboard_avg_rmssd=0,
        dashboard_high_pct=0,
        window="1m", intensity="soft", size="xl",
        model_path="C:/x/custom.glb", quality="medium", scale_pct=125,
        theme="violet", max_particles=8000, budget="high",
        trans_style="assemble", duration_ms=300,
        range_value="30d", granularity="period",
    )
    values = SnapshotFormatter().format_values(session)
    assert values[19] == "局中 · 均 88 / 峰 120"
    assert values[21] == "偏紧张（基准 75）"
    assert values[29] == "均 0 · HRV 0 · 高压 0%"
    assert values[4] == "1 分钟"
    assert values[6] == "轻联动"
    assert values[18] == "超大看板"
    assert values[23] == "custom.glb · 标准"
    assert values[24] == "+125%"
    assert values[25] == "星云紫"
    assert values[26] == "上限 8000 · 高"
    assert values[27] == "机甲拼装 · 300 ms"
    assert values[30] == "近 30 天"
    assert values[31] == "按上午/下午/晚上"

    ended = SnapshotFormatter().format_values(_view(
        session_active=False,
        session_stats={"avg_bpm": 88.4, "max_bpm": 120, "min_bpm": 90, "range_bpm": 30},
    ))
    assert ended[19] == "均 88 · 峰 120 · 幅 30"

    other_params = SnapshotFormatter().format_values(_view(
        window="30m", intensity="strong", size="normal", theme="zone",
        trans_style="pulse", dashboard_sample_count=None,
    ))
    assert other_params[4] == "30 分钟"
    assert other_params[6] == "强联动"
    assert other_params[18] == "标准看板"
    assert other_params[25] == "跟随三色"
    assert other_params[27] == "缩放脉冲 · 450 ms"
    assert other_params[29] == "暂无数据"


def test_formatter_dynamic_texts_and_no_input_mutation():
    session_stats = {"avg_bpm": 88.4, "max_bpm": 120, "range_bpm": 30}
    view = _view(
        session_stats=session_stats,
        breath_text="吸气 9.9s",
        horror_text="horror-sentinel",
        counter_attack_text="counter-sentinel",
        activity_text="activity-sentinel",
        human_text="human-sentinel",
        jiao_zhu_text="jiao-sentinel",
    )
    before = copy.deepcopy(session_stats)
    formatter = SnapshotFormatter()
    assert vars(formatter) == {}
    values = formatter.format_values(view)

    assert [values[i] for i in range(32, 39)] == [
        "", "吸气 9.9s", "horror-sentinel", "counter-sentinel",
        "activity-sentinel", "human-sentinel", "jiao-sentinel",
    ]
    assert view.session_stats == before
    assert view.session_stats is session_stats
    assert view.hr == 82 and view.breath_text == "吸气 9.9s"

    values2 = formatter.format_values(view)
    assert values2 == values and values2 is not values
    values[1] = "MUTATED"
    assert formatter.format_values(view)[1] == "82 BPM"
    with pytest.raises(dataclasses.FrozenInstanceError):
        view.hr = 100  # type: ignore[misc]


def test_pure_format_helpers_boundaries():
    assert _fmt_duration(None) == "00:00:00"
    assert _fmt_duration(-5) == "00:00:00"
    assert _fmt_duration(0) == "00:00:00"
    assert _fmt_duration(59) == "00:00:59"
    assert _fmt_duration(60) == "00:01:00"
    assert _fmt_duration(3661) == "01:01:01"
    assert _fmt_duration(360000) == "100:00:00"

    assert _fmt_sedentary_hm(None) == "0 分钟"
    assert _fmt_sedentary_hm(-60) == "0 分钟"
    assert _fmt_sedentary_hm(59.9) == "0 分钟"
    assert _fmt_sedentary_hm(60) == "1 分钟"
    assert _fmt_sedentary_hm(3599) == "59 分钟"
    assert _fmt_sedentary_hm(3600) == "1 小时 0 分"
    assert _fmt_sedentary_hm(3660) == "1 小时 1 分"
    assert _fmt_sedentary_hm(7200) == "2 小时 0 分"


def test_formatting_module_ast_guard_is_stateless_pure_and_dependency_narrow():
    tree = ast.parse(FORMATTING_PATH.read_text(encoding="utf-8"))
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.add(node.module or "")
    assert imports == {"__future__", "dataclasses", "pathlib"}

    forbidden_nodes = (
        ast.With, ast.AsyncWith, ast.Try, ast.ExceptHandler, ast.Raise,
        ast.AsyncFunctionDef, ast.Lambda, ast.Global, ast.Nonlocal,
    )
    assert not any(isinstance(n, forbidden_nodes) for n in ast.walk(tree))

    forbidden_names = {
        "MonitorRuntime", "MonitorState", "MonitorWriter", "FeatureStore",
        "HealthStore", "DerivedStats", "DerivedStatsError", "time", "threading",
        "logging", "logger", "sqlite3", "open", "connect", "transaction",
        "snapshot", "summary_text", "configure", "lock", "RLock", "Lock",
        "enabled", "param", "_values_cache", "_values_cache_key", "_body_cache",
        "_dashboard_cache", "_state", "_writer", "_derived", "_clock", "store",
    }
    used_names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    used_attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not (used_names & forbidden_names)
    assert not (used_attrs & forbidden_names)
    self_attrs = {
        n.attr for n in ast.walk(tree)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
        and n.value.id == "self"
    }
    assert self_attrs == set()

    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    assert set(classes) == {"SnapshotFormatInput", "SnapshotFormatter"}
    assert [n.name for n in classes["SnapshotFormatter"].body
            if isinstance(n, ast.FunctionDef)] == ["format_values"]
    assert dataclasses.is_dataclass(SnapshotFormatInput)
    assert SnapshotFormatInput.__dataclass_params__.frozen is True
    top_funcs = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
    assert top_funcs == ["_fmt_duration", "_fmt_sedentary_hm"]


# ----------------------------------------------------------------------
# Runtime 快照：缓存命中/未命中、32–38 覆盖与 helper 调用次数
# ----------------------------------------------------------------------
def _make_runtime(tmp_path: Path) -> MonitorRuntime:
    root = tmp_path / "runtime"
    (root / "用户数据").mkdir(parents=True, exist_ok=True)
    rt = MonitorRuntime(
        root=root,
        feature_store=FeatureStore(None),
        notify=lambda *_args, **_kwargs: None,
        clock=_day_ts,
        activity_probe=NullProbe(),
        activity_library=SteamLibrary([]),
        sedentary_probe=NullSedentaryProbe(),
    )
    # 模拟后台采样线程已在运行，snapshot 不触发 poll_activity / 真实探针。
    rt._activity_sampler_started = True
    rt._values_cache_key = None
    rt._values_cache = None
    return rt


def _spy_noarg(monkeypatch, owner, name: str, counter: dict, label: str):
    original = getattr(owner, name)

    def wrapper(*args, **kwargs):
        counter[label] += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(owner, name, wrapper)
    return original


def test_runtime_snapshot_cache_miss_and_hit_helper_call_counts(tmp_path, monkeypatch):
    rt = _make_runtime(tmp_path)
    try:
        for fid in (32, 34, 35, 37, 38):
            rt.features.set_enabled(fid, True)
        counts = {
            "format": 0, "breath": 0, "32": 0, "34": 0, "35": 0, "37": 0, "38": 0,
            "human_configure": 0, "counter_summary": 0,
        }
        for label, name in (
            ("32", "_sedentary_value_text_locked"),
            ("34", "_horror_value_text_locked"),
            ("35", "_counter_attack_value_text_locked"),
            ("37", "_human_value_text_locked"),
            ("38", "_jiao_zhu_value_text_locked"),
            ("breath", "_breath_status_locked"),
            ("format", "_format_values_locked"),
        ):
            _spy_noarg(monkeypatch, rt, name, counts, label)
        _spy_noarg(monkeypatch, rt._human, "configure", counts, "human_configure")
        _spy_noarg(monkeypatch, rt._counter_attack, "summary_text", counts, "counter_summary")

        snap1 = rt.snapshot()
        # 未命中：适配器调用 34–38 一次（不含 32/33/36 helper），覆盖阶段再调用 32 与 34–38。
        assert counts["format"] == 1
        assert counts["breath"] == 1
        assert counts["32"] == 1
        assert counts["34"] == 2
        assert counts["35"] == 2
        assert counts["37"] == 2
        assert counts["38"] == 2
        assert counts["human_configure"] == 2
        assert counts["counter_summary"] == 2
        assert rt._values_cache is not None
        assert list(snap1.values.keys()) == list(range(1, 39))
        assert all(isinstance(v, str) for v in snap1.values.values())
        assert snap1.values[32] != rt._values_cache[32]  # 缓存保存覆盖前副本，32 为 ""
        assert rt._values_cache[34] == snap1.values[34]
        assert rt._values_cache[32] == ""

        snap2 = rt.snapshot()
        # 缓存命中：适配器不执行，仅覆盖阶段各调用一次。
        assert counts["format"] == 1
        assert counts["breath"] == 2
        assert counts["32"] == 2
        assert counts["34"] == 3
        assert counts["35"] == 3
        assert counts["37"] == 3
        assert counts["38"] == 3
        assert counts["human_configure"] == 3
        assert counts["counter_summary"] == 3
        assert snap2.values == snap1.values
    finally:
        rt.close()


def test_runtime_snapshot_cache_stores_pre_override_copy_and_recomputes_32_to_38(
        tmp_path, monkeypatch):
    rt = _make_runtime(tmp_path)
    try:
        class Sequence:
            def __init__(self, name: str) -> None:
                self.name = name
                self.n = 0

            def next(self) -> str:
                self.n += 1
                return f"{self.name}-{self.n}"

        class ActivitySpy:
            def __init__(self) -> None:
                self.n = 0

            def summary_text(self) -> str:
                self.n += 1
                return f"activity-{self.n}"

        seqs = {
            32: Sequence("sed"), 34: Sequence("horror"),
            35: Sequence("counter"), 37: Sequence("human"), 38: Sequence("jiao"),
        }
        for num, name in (
            (32, "_sedentary_value_text_locked"),
            (34, "_horror_value_text_locked"),
            (35, "_counter_attack_value_text_locked"),
            (37, "_human_value_text_locked"),
            (38, "_jiao_zhu_value_text_locked"),
        ):
            monkeypatch.setattr(rt, name, lambda n=num: seqs[n].next())

        activity = ActivitySpy()
        with rt._state.transaction():
            rt._activity_view = activity
        rt._breath_status_override = "吸气 1.0s"

        fmt_calls = {"n": 0}
        original_format = rt._format_values_locked

        def wrapped_format(**kwargs):
            fmt_calls["n"] += 1
            return original_format(**kwargs)

        monkeypatch.setattr(rt, "_format_values_locked", wrapped_format)

        snap1 = rt.snapshot()
        assert fmt_calls["n"] == 1
        # 未命中：适配器取第一轮动态文本；覆盖阶段重新取第二轮。
        assert [snap1.values[i] for i in (32, 33, 34, 35, 36, 37, 38)] == [
            "sed-1", "吸气 1.0s", "horror-2", "counter-2",
            "activity-2", "human-2", "jiao-2",
        ]
        # _values_cache 保存覆盖前字典副本：32=""、33=当次 breath_text、34–38=第一轮。
        assert [rt._values_cache[i] for i in (32, 33, 34, 35, 36, 37, 38)] == [
            "", "吸气 1.0s", "horror-1", "counter-1",
            "activity-1", "human-1", "jiao-1",
        ]
        assert snap1.values is not rt._values_cache
        snap1.values[1] = "MUTATED"
        assert rt._values_cache[1] != "MUTATED"

        # breath_text 不在 cache_key 中：缓存命中仍必须覆盖 33 等 32–38。
        rt._breath_status_override = "呼气 9.9s"
        snap2 = rt.snapshot()
        assert fmt_calls["n"] == 1
        assert [snap2.values[i] for i in (32, 33, 34, 35, 36, 37, 38)] == [
            "sed-2", "呼气 9.9s", "horror-3", "counter-3",
            "activity-3", "human-3", "jiao-3",
        ]
        assert snap2.values[1] == "等待连接"
        # 缓存本体不被命中后的覆盖修改。
        assert [rt._values_cache[i] for i in (32, 33, 34, 35, 36, 37, 38)] == [
            "", "吸气 1.0s", "horror-1", "counter-1",
            "activity-1", "human-1", "jiao-1",
        ]
    finally:
        rt.close()


def test_runtime_snapshot_disabled_helpers_short_circuit_without_side_effects(
        tmp_path, monkeypatch):
    rt = _make_runtime(tmp_path)
    try:
        # 默认 32/34/35/37/38 全部关闭；禁用时不读时钟、不调用检测器、不调用 summary_text。
        def should_not_call(*_args, **_kwargs):
            raise AssertionError("禁用路径不应调用")

        def raise_clock():
            raise AssertionError("禁用久坐摘要不应读取时钟")

        monkeypatch.setattr(rt, "_clock", raise_clock)
        monkeypatch.setattr(rt.sedentary, "snapshot", should_not_call)
        monkeypatch.setattr(rt._horror, "summary_text", should_not_call)
        monkeypatch.setattr(rt._counter_attack, "summary_text", should_not_call)
        monkeypatch.setattr(rt._human, "configure", should_not_call)
        monkeypatch.setattr(rt._human, "snapshot", should_not_call)

        snap = rt.snapshot()
        assert snap.values[32] == "已关闭"
        assert snap.values[34] == "已关闭"
        assert snap.values[35] == "已关闭"
        assert snap.values[37] == "已关闭"
        assert snap.values[38] == "已关闭"
    finally:
        rt.close()


def test_runtime_snapshot_counter_music_and_jiao_zhu_short_circuit(
        tmp_path, monkeypatch):
    rt = _make_runtime(tmp_path)
    try:
        rt.features.set_enabled(35, True)
        rt.features.set_enabled(38, True)
        rt._counter_attack_music_playing = True

        def should_not_call(*_args, **_kwargs):
            raise AssertionError("音乐播放短路不应调用检测器 summary_text")

        monkeypatch.setattr(rt._counter_attack, "summary_text", should_not_call)
        snap = rt.snapshot()
        assert snap.values[35] == "反击中 · 播放音乐"
        assert snap.values[38] == "待命 · 手动开始"

        rt._jiao_zhu_running = True
        rt._jiao_zhu_mode = "篮球"
        rt.features.set_enabled(38, False)
        rt.features.set_enabled(38, True)  # 通过 feature version 使缓存失效
        snap2 = rt.snapshot()
        assert snap2.values[38] == "降世中 · 篮球"

        rt._jiao_zhu_mode = ""
        rt.features.set_enabled(38, False)
        rt.features.set_enabled(38, True)
        snap3 = rt.snapshot()
        assert snap3.values[38] == "降世中"
    finally:
        rt.close()


def test_runtime_snapshot_sedentary_exception_falls_back_and_human_exception_propagates(
        tmp_path, monkeypatch):
    rt = _make_runtime(tmp_path)
    try:
        # 32 内部单独捕获异常并回退文本，快照不应失败。
        rt.features.set_enabled(32, True)
        monkeypatch.setattr(rt.sedentary, "snapshot",
                            lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("sed boom")))
        snap = rt.snapshot()
        assert snap.values[32] == "今日未提醒"

        # 37 无额外 try 边界：检测器异常应原样传出 snapshot。
        rt.features.set_enabled(37, True)
        rt._values_cache_key = None
        rt._values_cache = None
        monkeypatch.setattr(rt._human, "snapshot",
                            lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("human boom")))
        with pytest.raises(RuntimeError, match="human boom"):
            rt.snapshot()
    finally:
        rt.close()


# ----------------------------------------------------------------------
# snapshot 完整方法 AST 与锁窗口哈希封存
# ----------------------------------------------------------------------
def _is_state_lock_expr(expr: ast.AST) -> bool:
    if (isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name)
            and expr.value.id == "self" and expr.attr == "_lock"):
        return True
    return (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Attribute)
        and expr.func.attr == "transaction"
        and isinstance(expr.func.value, ast.Attribute)
        and expr.func.value.attr == "_state"
        and isinstance(expr.func.value.value, ast.Name)
        and expr.func.value.value.id == "self"
    )


class _NormalizeStateLock(ast.NodeTransformer):
    def visit_With(self, node: ast.With) -> ast.AST:
        node = self.generic_visit(node)
        for item in node.items:
            if _is_state_lock_expr(item.context_expr):
                item.context_expr = ast.Name(id="STATE_LOCK", ctx=ast.Load())
        return node


def _sha256(node: ast.AST) -> str:
    dump = ast.dump(node, include_attributes=False)
    return hashlib.sha256(dump.encode("utf-8")).hexdigest()


def test_snapshot_method_and_lock_window_hashes_are_sealed():
    tree = ast.parse(RUNTIME_PATH.read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef)
               and n.name == "MonitorRuntime")
    snapshot = next(n for n in cls.body if isinstance(n, ast.FunctionDef)
                    and n.name == "snapshot")
    normalized = _NormalizeStateLock().visit(copy.deepcopy(snapshot))

    assert _sha256(normalized) == (
        "4581d1eb3a88921ba6024c5290bb353a3e95752178e9f4bcad2af2196bafdc8b"
    )
    assert isinstance(snapshot.body[2], ast.With)
    normalized_window = _NormalizeStateLock().visit(
        copy.deepcopy(snapshot.body[2]))
    assert _sha256(normalized_window) == (
        "58a4784190f37bd07a45dfeebd0d7c58ca9df83086a50f01ecd5ab4ca1113508"
    )