"""SnapshotFormatter：MonitorRuntime 的纯显示值格式化。

只接收不可变/只读的纯值输入并生成 1..38 的显示文本；不持有业务状态，
不访问 FeatureStore/HealthStore/Runtime/State/检测器，不调用时钟或文件，
不获取锁，不捕获异常，不读写缓存，不修改传入对象。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


def _fmt_duration(seconds: float) -> str:
    s = max(0, int(round(float(seconds or 0))))
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def _fmt_sedentary_hm(seconds: float) -> str:
    """久坐时长摘要：不足 1 小时按分钟，否则 X 小时 Y 分。"""
    m = int(max(0.0, float(seconds or 0.0)) // 60)
    if m < 60:
        return f"{m} 分钟"
    return f"{m // 60} 小时 {m % 60} 分"


@dataclass(frozen=True)
class SnapshotFormatInput:
    """Runtime 在状态锁内解析后的只读显示输入快照。"""

    hr: int
    zcolor: str
    hrv_closed: bool
    rmssd: float | None
    rmssd_approx: bool
    pnn50: float | None
    pnn50_approx: bool
    sdnn: float | None
    sdnn_approx: bool
    lf_hf: float | None
    lf_approx: bool
    resp: float | None
    resp_approx: bool
    rr_real_count: int
    rr_real_seen: bool
    mode: str
    focus_score: float | None
    focus_feature_enabled: bool
    effective_focus_s: float
    distract_alerted: bool
    distract_count: int
    distracting: bool
    body_state: str
    body_days: int
    body_avg_bpm: float
    session_active: bool
    session_stats: dict
    highlights_count: int
    last_verdict: str
    report_path: str
    model_path: str
    quality: str
    scale_pct: int
    theme: str
    max_particles: int
    budget: str
    trans_style: str
    duration_ms: int
    sample_total: int
    dashboard_sample_count: object
    dashboard_avg_bpm: float
    dashboard_avg_rmssd: float
    dashboard_high_pct: float
    window: str
    intensity: str
    size: str
    range_value: str
    granularity: str
    breath_text: str
    horror_text: str
    counter_attack_text: str
    activity_text: str
    human_text: str
    jiao_zhu_text: str


class SnapshotFormatter:
    """无状态的 38 行显示值纯格式化器。"""

    def format_values(self, view: SnapshotFormatInput) -> dict[int, str]:
        def approx(v, flag, fmt, unit="") -> str:
            if v is None:
                return "采集中"
            return f"{fmt.format(v)}{unit}" + (" · 近似" if flag else "")

        def hrv_text(v, flag, fmt, unit="") -> str:
            if view.hrv_closed:
                return "已关闭"
            return approx(v, flag, fmt, unit)

        mode_text = {"normal": "未开启", "work": "工作中", "game": "游戏中"}[view.mode]
        work_text = "已开启" if view.mode == "work" else "未开启"
        game_text = "已开启" if view.mode == "game" else "未开启"

        body_text = view.body_state
        if view.body_days > 0:
            body_text += f"（基准 {view.body_avg_bpm:.0f}）"
        if view.session_active and view.session_stats:
            session_text = (
                f"局中 · 均 {view.session_stats.get('avg_bpm', 0):.0f} / 峰 {view.session_stats.get('max_bpm', 0)}"
            )
        elif view.session_stats:
            session_text = (
                f"均 {view.session_stats.get('avg_bpm', 0):.0f} · 峰 {view.session_stats.get('max_bpm', 0)}"
                f" · 幅 {view.session_stats.get('range_bpm', 0)}"
            )
        else:
            session_text = "未开局"

        report_text = "已生成" if view.report_path else "点击生成"
        model_text = Path(view.model_path).name if view.model_path else "内置模型"
        quality_text = {"low": "低占用", "medium": "标准", "high": "高清"}.get(
            view.quality, "标准")
        theme_text = {"zone": "跟随三色", "cyan": "赛博青", "violet": "星云紫"}.get(
            view.theme, "跟随三色")
        budget_text = {"low": "低", "medium": "中", "high": "高"}.get(
            view.budget, "低")
        trans_style_text = {"pulse": "缩放脉冲", "assemble": "机甲拼装", "glitch": "故障切片"}.get(
            view.trans_style, "缩放脉冲")
        focus_label = view.focus_feature_enabled and view.mode == "work"
        focus_text = (f"{view.focus_score:.0f} 分" if view.focus_score is not None else "采集中") if focus_label else (
            "采集中" if view.focus_score is None else f"{view.focus_score:.0f} 分（未在工作模式）")
        if view.distract_alerted:
            distract_text = f"已提醒 {view.distract_count} 次"
        else:
            distract_text = "分心中" if view.distracting else "未触发"

        dashboard_text = (
            f"均 {view.dashboard_avg_bpm:.0f} · "
            f"HRV {view.dashboard_avg_rmssd:.0f} · "
            f"高压 {view.dashboard_high_pct:.0f}%"
        ) if view.dashboard_sample_count else "暂无数据"

        return {
            1: f"{view.hr} BPM" if view.hr > 0 else "等待连接",
            2: f"真实 RR · {view.rr_real_count} 拍" if view.rr_real_seen else "设备无 RR",
            3: "过滤生效中",
            4: {"1m": "1 分钟", "5m": "5 分钟", "30m": "30 分钟"}.get(view.window, "5 分钟"),
            5: {"rest": "静息绿", "normal": "正常黄", "high": "偏高红"}[view.zcolor]
               + (f" {view.hr}" if view.hr else ""),
            6: {"soft": "轻", "normal": "标准", "strong": "强"}.get(view.intensity, "标准") + "联动",
            7: hrv_text(view.rmssd, view.rmssd_approx, "{:.1f}", " ms"),
            8: hrv_text(view.pnn50, view.pnn50_approx, "{:.1f}", " %"),
            9: hrv_text(view.sdnn, view.sdnn_approx, "{:.1f}", " ms"),
            10: hrv_text(view.lf_hf, view.lf_approx, "{:.2f}"),
            11: hrv_text(view.resp, view.resp_approx, "{:.1f}", " 次/分"),
            12: work_text,
            13: focus_text,
            14: _fmt_duration(view.effective_focus_s),
            15: distract_text,
            16: report_text,
            17: game_text,
            18: {"normal": "标准", "large": "大号", "xl": "超大"}.get(view.size, "大号") + "看板",
            19: session_text,
            20: view.last_verdict or "暂无单局",
            21: body_text,
            22: f"{view.highlights_count} 个高光" if view.highlights_count else "暂无高光",
            23: f"{model_text} · {quality_text}",
            24: f"+{view.scale_pct}%",
            25: theme_text,
            26: f"上限 {view.max_particles} · {budget_text}",
            27: f"{trans_style_text} · {view.duration_ms} ms",
            28: f"SQLite · {view.sample_total} 条",
            29: dashboard_text,
            30: {"7d": "近 7 天", "30d": "近 30 天"}.get(view.range_value, "近 7 天"),
            31: "按小时" if view.granularity == "hour" else "按上午/下午/晚上",
            32: "",
            33: view.breath_text,
            34: view.horror_text,
            35: view.counter_attack_text,
            36: view.activity_text,
            37: view.human_text,
            38: view.jiao_zhu_text,
        }