"""本地 HTML 报告生成（每日专注/健康报表、游戏单局报告），纯标准库字符串模板。"""

from __future__ import annotations

import html
import os
from pathlib import Path


def _atomic_write_text(path: Path, text: str) -> None:
    """先写同目录临时文件再原子替换，避免生成报告途中崩溃留下半截 HTML。"""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


_CSS = """
body{margin:0;background:#070b16;color:#dbe8ff;font-family:'Microsoft YaHei UI','Microsoft YaHei',sans-serif}
.wrap{max-width:860px;margin:0 auto;padding:28px 22px 40px}
h1{font-size:24px;margin:0 0 4px;color:#8febff;letter-spacing:1px}
.sub{color:#7f93b8;font-size:12px;margin-bottom:22px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:22px}
.card{background:linear-gradient(145deg,#101b38,#0c1228);border:1px solid #2f4a78;border-radius:10px;padding:14px 16px}
.card .k{font-size:12px;color:#8aa0c6}
.card .v{font-size:24px;font-weight:700;color:#f3f8ff;margin-top:6px}
.card .u{font-size:12px;color:#7f93b8;margin-left:4px;font-weight:400}
h2{font-size:15px;color:#9cecff;margin:22px 0 10px;border-left:3px solid #38e8ff;padding-left:8px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{padding:7px 9px;border-bottom:1px solid #1c2b4e;text-align:left}
th{color:#8aa0c6;font-weight:500}
.tag{display:inline-block;padding:2px 8px;border-radius:10px;background:#122a4a;color:#8febff;font-size:12px}
.foot{margin-top:26px;color:#5f7396;font-size:11px}
"""


def _fmt_seconds(seconds: float) -> str:
    s = max(0, int(round(float(seconds or 0))))
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def _page(title: str, subtitle: str, body: str) -> str:
    return (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
        f"<title>{html.escape(title)}</title><style>{_CSS}</style></head><body>"
        f"<div class='wrap'><h1>{html.escape(title)}</h1>"
        f"<div class='sub'>{html.escape(subtitle)}</div>{body}"
        "<div class='foot'>心率监测显示 · 本地生成报告</div></div></body></html>"
    )


def write_daily_report(path: str | Path, day: str, stats: dict, baseline: dict,
                       hourly: list[dict], body_state: str, report_extra: dict | None = None) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    extra = report_extra or {}
    cards = [
        ("平均心率", f"{float(stats.get('avg_bpm') or 0):.0f}", "BPM"),
        ("最高 / 最低", f"{int(stats.get('max_bpm') or 0)} / {int(stats.get('min_bpm') or 0)}", "BPM"),
        ("平均 RMSSD", f"{float(stats.get('avg_rmssd') or 0):.1f}", "ms"),
        ("平均 SDNN", f"{float(stats.get('avg_sdnn') or 0):.1f}", "ms"),
        ("高压时长占比", f"{float(stats.get('high_pct') or 0):.1f}", "%"),
        ("有效专注", _fmt_seconds(stats.get("focus_seconds") or 0), ""),
        ("分心次数", str(int(stats.get("distract_count") or 0)), "次"),
        ("采样点", str(int(stats.get("sample_count") or 0)), "条"),
    ]
    cards_html = "".join(
        f"<div class='card'><div class='k'>{k}</div><div class='v'>{v}"
        f"<span class='u'>{u}</span></div></div>" for k, v, u in cards
    )
    rows = "".join(
        f"<tr><td>{html.escape(str(h['label']))}</td><td>{h['rest']}</td>"
        f"<td>{h['normal']}</td><td>{h['high']}</td></tr>"
        for h in hourly
        if h["rest"] or h["normal"] or h["high"]
    ) or "<tr><td colspan='4'>暂无时段分布数据</td></tr>"
    horizon = "近 30 天" if extra.get("trend_range") == "30d" else "近 7 天"
    trend_rows = extra.get("trend") or []
    trend_html = "".join(
        f"<tr><td>{html.escape(str(r.get('day')))}</td><td>{float(r.get('avg_bpm') or 0):.1f}</td>"
        f"<td>{float(r.get('avg_rmssd') or 0):.1f}</td><td>{float(r.get('avg_sdnn') or 0):.1f}</td>"
        f"<td>{float(r.get('high_pct') or 0):.1f}%</td>"
        f"<td>{_fmt_seconds(r.get('focus_seconds') or 0)}</td></tr>"
        for r in trend_rows
    ) or "<tr><td colspan='6'>暂无历史趋势数据</td></tr>"
    base_html = (
        f"<p>个人历史基准：{float(baseline.get('avg_bpm') or 0):.1f} BPM"
        f"（累计 {int(baseline.get('days') or 0)} 天）</p>"
    )
    body = (
        f"<div class='cards'>{cards_html}</div>"
        f"<h2>当日身体状态</h2><p><span class='tag'>{html.escape(body_state)}</span></p>{base_html}"
        f"<h2>每日时段状态分布</h2><table><tr><th>时段</th><th>静息</th><th>正常</th><th>偏高</th></tr>"
        f"{rows}</table>"
        f"<h2>{horizon}趋势</h2><table><tr><th>日期</th><th>平均心率</th><th>RMSSD</th>"
        f"<th>SDNN</th><th>高压占比</th><th>有效专注</th></tr>{trend_html}</table>"
    )
    _atomic_write_text(
        p,
        _page(f"每日健康与专注报表 · {day}", "HEALTH // FOCUS DAILY REPORT", body),
    )
    return str(p)


def write_session_report(path: str | Path, session: dict, highlights: list[dict],
                         baseline: dict) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    cards = [
        ("平均心率", f"{float(session.get('avg_bpm') or 0):.0f}", "BPM"),
        ("峰值", str(int(session.get('max_bpm') or 0)), "BPM"),
        ("谷值", str(int(session.get('min_bpm') or 0)), "BPM"),
        ("波动幅度", str(int(session.get('range_bpm') or 0)), "BPM"),
        ("状态判定", html.escape(str(session.get("verdict") or "-")), ""),
        ("高光节点", str(len(highlights)), "个"),
    ]
    cards_html = "".join(
        f"<div class='card'><div class='k'>{k}</div><div class='v'>{v}"
        f"<span class='u'>{u}</span></div></div>" for k, v, u in cards
    )
    hs = "".join(
        f"<tr><td>{html.escape(str(time_text))}</td><td>{int(h['bpm'])}</td>"
        f"<td>{html.escape(str(h.get('note') or ''))}</td></tr>"
        for time_text, h in highlights
    ) or "<tr><td colspan='3'>本局没有触发高光节点</td></tr>"
    body = (
        f"<div class='cards'>{cards_html}</div>"
        f"<h2>个人历史基准</h2><p>平均心率 {float(baseline.get('avg_bpm') or 0):.1f} BPM"
        f"（{int(baseline.get('days') or 0)} 天）</p>"
        f"<h2>高光时刻</h2><table><tr><th>时间</th><th>心率</th><th>说明</th></tr>{hs}</table>"
    )
    _atomic_write_text(p, _page("游戏单局心率报告", "GAME SESSION REPORT", body))
    return str(p)