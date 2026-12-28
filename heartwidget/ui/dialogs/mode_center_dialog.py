"""任务模式窗口：原「工作模式 (12)」「游戏模式 (17)」与「3D 转场 (27)」合并为单一功能。

结构（1060×952 全息赛博窗）：
  · 顶部 Hero：左侧 3D 核心舞台——普通 / 工作 / 游戏三态各用一张独立的 3D 造型
    （冰蓝水晶待机核心 / 青蓝蜂窝护盾专注核心 / 紫红机甲战斗核心，见 mode_art），
    切换模式时按 27 的转场样式（缩放脉冲+扫描线 / 机甲拼装 / 故障切片）播放一次过渡动画；
    右侧是当前模式大字、连接/心率、「普通 / 工作 / 游戏」三态切换条与当前转场说明。
    模式切换只保留这一条三态切换条（页签与一键切换卡片已删除）。
  · 中部三块统计面板（实时刷新）：
      ① 专注度统计：环形实时专注分 + 今日有效专注 / 分心次数 / 阈值 + 近 120 秒专注曲线（2D）
      ② 状态判定：身体状态标签 + 今日均值 / 历史基准 / 相对基准 + 分档对比条
                  + 本局或最近判定 + 近 180 秒实时心率曲线（2D）
      ③ 近 7 天趋势：7 天日平均心率的 3D 等轴测柱状图（柱高=日均心率，暖色=高于基准，虚线=个人基准）
  · 下方三列设置卡片（8 张，参数 ± 与「生成今日报表 / 开始本局·结束本局」动作不变，
    参数统一按「保存并关闭」写入 FeatureStore）：
      工作 · 专注设置：有效专注时长统计 / 分心状态智能提醒 / 每日专注报表
      游戏 · 对战设置：高对比度大数字看板 / 单局心率全量统计 / 单局结束判定与报告
      游戏 · 判定与高光：当日身体状态判定 / 高光时刻自动标记
  · 右上角齿轮 → 功能 27 独立设置窗（转场演法 / 时长 / 开关）；书本 → 任务模式入口说明。
"""

from __future__ import annotations

import datetime
import math
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QDialog

from ... import paths
from ...features.catalog import ParamSpec, feature_spec
from ...features.store import FeatureStore
from ..aux_theme import aux_panel_path, current_tokens, draw_aux_panel
from ..painters.background import paint_page_outer_frame
from ..painters.primitives import blend, chamfer_path, draw_text, glow, lin_grad, rgb, rounded_path
from .cyber_frame import build_cyber_backdrop, clip_cyber_surface, paint_cyber_frame, paint_neon_button
from .feature_aux import FeatureAuxWindows
from .feature_bundle_dialog import _PARAM_HINTS, _PLAIN_HINTS, display_param_value
from .holo_paint import (
    draw_assembly_reveal, draw_book_button, draw_holo_title, draw_round_close_button,
    draw_section_title, draw_settings_button,
)
from .mode_art import art_pixmap

MW, MH = 1060.0, 952.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_FAM_EN = ["Bahnschrift", "Segoe UI", "Microsoft YaHei UI"]
_MARGIN = 24.0
_GAP = 12.0
_INNER_W = MW - 2.0 * _MARGIN
_COL_W = (_INNER_W - 2.0 * _GAP) / 3.0
_CARD_GAP = 8.0

# 顶栏右上角：齿轮（转场设置）+ 书本说明 + 关闭窗口
_TOP_CLOSE_RECT = QRectF(MW - 50.0, 16.0, 28.0, 28.0)
_BOOK_RECT = QRectF(MW - 50.0 - 8.0 - 28.0, 16.0, 28.0, 28.0)
_SETTINGS_RECT = QRectF(MW - 50.0 - 8.0 - 28.0 - 8.0 - 28.0, 16.0, 28.0, 28.0)

# Hero：左侧 3D 舞台 + 右侧三态切换条
_HERO_RECT = QRectF(_MARGIN, 54.0, _INNER_W, 176.0)
_STAGE_RECT = QRectF(36.0, 62.0, 316.0, 160.0)
_STAGE_INNER = QRectF(44.0, 68.0, 300.0, 148.0)
_SEG_LABELS: tuple[tuple[str, str], ...] = (("normal", "普通"), ("work", "工作"), ("game", "游戏"))
_SEG_X0, _SEG_Y = 384.0, 140.0
_SEG_W, _SEG_H, _SEG_GAP = 152.0, 38.0, 10.0

# 中部三块统计面板
_PANEL_Y = 238.0
_PANEL_H = 228.0
# 下方设置区
_SECTION_Y = 474.0
_CARDS_TOP = 500.0

_SAVE_RECT = QRectF(MW - 212.0, MH - 48.0, 104.0, 32.0)
_FOOTER_CLOSE_RECT = QRectF(MW - 96.0, MH - 48.0, 72.0, 32.0)
SAVE_LABEL = "保存并关闭"

MODE_TITLES = {"normal": "普通模式", "work": "工作模式", "game": "游戏模式"}
_MODE_COLORS = {
    "normal": rgb(120, 232, 200),
    "work": rgb(86, 224, 255),
    "game": rgb(172, 146, 255),
}
_STATE_COLORS = {
    "轻松": rgb(96, 232, 170),
    "正常": rgb(86, 224, 255),
    "偏紧张": rgb(250, 200, 96),
    "需休息": rgb(255, 110, 130),
    "基准积累中": rgb(150, 168, 196),
}
# 与 catalog 里 fid 27 的 style 选项保持一致（仅用于本窗口的显示文案）
TRANSITION_STYLES: tuple[tuple[str, str], ...] = (
    ("pulse", "缩放脉冲 + 扫描线"),
    ("assemble", "机甲拼装"),
    ("glitch", "故障切片 + 色彩闪切"),
)
_STYLE_LABELS = dict(TRANSITION_STYLES)

# 三列设置卡片：(列标题, 该列卡片 fid)
_COLUMNS: tuple[tuple[str, tuple[int, ...]], ...] = (
    ("工作 · 专注设置", (14, 15, 16)),
    ("游戏 · 对战设置", (18, 19, 20)),
    ("游戏 · 判定与高光", (21, 22)),
)
_COL_ACCENTS = (rgb(86, 224, 255), rgb(172, 146, 255), rgb(172, 146, 255))
_TASK_PARAM_KEYS: dict[int, tuple[str, ...]] = {
    14: ("min_hold_s", "good_score"),
    15: ("distract_score", "hold_s", "cooldown_min"),
    18: ("size",),
    21: ("baseline_days", "min_days"),
    22: ("delta_bpm", "gap_min"),
}
_TASK_ACTIONS: dict[int, str] = {16: "daily_report", 19: "game_session"}
_TASK_TITLES: dict[int, str] = {
    14: "有效专注时长统计", 15: "分心状态智能提醒", 16: "每日专注报表",
    18: "高对比度大数字看板", 19: "单局心率全量统计", 20: "单局结束判定与报告",
    21: "当日身体状态判定", 22: "高光时刻自动标记",
}
_CARD_HEAD = 50.0       # 卡片顶部：标题 + 实时值
_CARD_ROW_H = 24.0
_CARD_ROW_STEP = 28.0
_ACTION_CARD_H = 96.0
_PLAIN_CARD_H = 80.0
_LEGEND_H = 100.0
_LEGEND_LINES: tuple[str, ...] = (
    "· 专注度：环内为实时专注分，下方曲线为近 120 秒走势",
    "· 状态判定：今日均值对比历史基准，曲线为近 180 秒心率",
    "· 近 7 天趋势：3D 柱高为当日平均心率，虚线为个人基准",
)


@dataclass(frozen=True)
class TaskCard:
    fid: int
    title: str
    rect: QRectF
    params: tuple[ParamSpec, ...]
    action: str = ""
    button_rect: QRectF | None = None
    column: int = 0


def col_x(index: int) -> float:
    i = max(0, min(len(_COLUMNS) - 1, int(index)))
    return _MARGIN + i * (_COL_W + _GAP)


def stat_panel_rect(index: int) -> QRectF:
    i = max(0, min(len(_COLUMNS) - 1, int(index)))
    return QRectF(col_x(i), _PANEL_Y, _COL_W, _PANEL_H)


def seg_rect(index: int) -> QRectF:
    i = max(0, min(len(_SEG_LABELS) - 1, int(index)))
    return QRectF(_SEG_X0 + i * (_SEG_W + _SEG_GAP), _SEG_Y, _SEG_W, _SEG_H)


def transition_styles() -> tuple[tuple[str, str], ...]:
    return TRANSITION_STYLES


def task_card_height(fid: int) -> float:
    """设置卡片高度：动作卡 / 纯说明卡 / 参数卡（头部 50 + 每行 28 + 底部留白，带提示多 16）。"""
    fid = int(fid)
    if fid in _TASK_ACTIONS:
        return _ACTION_CARD_H
    if fid in _TASK_PARAM_KEYS:
        h = _CARD_HEAD + _CARD_ROW_STEP * len(_TASK_PARAM_KEYS[fid]) + 6.0
        if fid in _PARAM_HINTS:
            h += 16.0
        return h
    return _PLAIN_CARD_H


def task_param_widgets(card_rect: QRectF, index: int) -> tuple[QRectF, QRectF, QRectF, QRectF]:
    """参数行、减号键、数值区、加号键的矩形（卡片内紧凑排布）。"""
    row = QRectF(card_rect.x() + 12.0, card_rect.y() + _CARD_HEAD + index * _CARD_ROW_STEP,
                 card_rect.width() - 24.0, _CARD_ROW_H)
    minus_r = QRectF(row.right() - 118.0, row.y() + 1.0, 22.0, 22.0)
    plus_r = QRectF(row.right() - 24.0, row.y() + 1.0, 22.0, 22.0)
    value_r = QRectF(minus_r.right() + 2.0, row.y(),
                     plus_r.left() - 2.0 - (minus_r.right() + 2.0), _CARD_ROW_H)
    return row, minus_r, value_r, plus_r


def task_card_layout() -> tuple[TaskCard, ...]:
    """返回任务模式 8 张设置卡片的三列布局（纯几何计算，供绘制、命中与测试共用）。"""
    out: list[TaskCard] = []
    for col, (_header, fids) in enumerate(_COLUMNS):
        x = col_x(col)
        y = _CARDS_TOP
        for fid in fids:
            spec = feature_spec(fid)
            keys = _TASK_PARAM_KEYS.get(fid, ())
            by_key = {p.key: p for p in spec.params}
            params = tuple(by_key[k] for k in keys if k in by_key)
            action = _TASK_ACTIONS.get(fid, "")
            h = task_card_height(fid)
            rect = QRectF(x, y, _COL_W, h)
            btn = None
            if action:
                btn = QRectF(rect.x() + 12.0, rect.y() + 58.0, rect.width() - 24.0, 28.0)
            out.append(TaskCard(
                fid=fid, title=_TASK_TITLES.get(fid, spec.title), rect=rect,
                params=params, action=action, button_rect=btn, column=col,
            ))
            y += h + _CARD_GAP
    return tuple(out)


def legend_rect() -> QRectF:
    """第三列底部「统计说明」小卡片的矩形（紧接该列最后一张设置卡）。"""
    col2 = [c for c in task_card_layout() if c.column == len(_COLUMNS) - 1]
    top = (max(c.rect.bottom() for c in col2) + _CARD_GAP) if col2 else _CARDS_TOP
    return QRectF(col_x(len(_COLUMNS) - 1), top, _COL_W, _LEGEND_H)


_LEGEND_RECT = legend_rect()


def _fmt_hms(seconds: float) -> str:
    s = max(0, int(round(float(seconds or 0))))
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def _ease_in_out(t: float) -> float:
    v = max(0.0, min(1.0, float(t)))
    return v * v * (3.0 - 2.0 * v)


def _pulse_scale(progress: float) -> float:
    """演法①缩放脉冲曲线：原尺寸 → 收缩 → 过冲 → 回稳。"""
    v = max(0.0, min(1.0, float(progress)))
    if v < 0.32:
        return 1.0 - 0.32 * (1.0 - (1.0 - v / 0.32) ** 2)
    if v < 0.68:
        return 0.68 + 0.52 * (1.0 - (1.0 - (v - 0.32) / 0.36) ** 2)
    return 1.20 - 0.20 * _ease_in_out((v - 0.68) / 0.32)


def _contain_rect(pix: QPixmap, rect: QRectF, scale: float = 1.0) -> QRectF:
    """等比缩放 pix 使其完整放入 rect，再按 scale 绕中心放大/缩小。"""
    k = min(rect.width() / max(1, pix.width()), rect.height() / max(1, pix.height()))
    k *= max(0.05, float(scale))
    w, h = pix.width() * k, pix.height() * k
    c = rect.center()
    return QRectF(c.x() - w / 2.0, c.y() - h / 2.0, w, h)


def _zone_color(zone: str) -> QColor:
    return {"rest": rgb(120, 236, 176), "high": rgb(255, 120, 140)}.get(str(zone), rgb(120, 228, 255))


def _paint_pill(p: QPainter, rect: QRectF, text: str, col: QColor) -> None:
    path = chamfer_path(rect, 6.0)
    p.save()
    p.fillPath(path, rgb(col.red(), col.green(), col.blue(), 46))
    p.setPen(QPen(rgb(col.red(), col.green(), col.blue(), 195), 1.0))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()
    draw_text(p, rect, text, 8.8,
              rgb(min(255, col.red() + 50), min(255, col.green() + 40), min(255, col.blue() + 30)),
              bold=True, families=_FAM, align=Qt.AlignCenter)


class ModeCenterDialog(QDialog):
    """任务模式窗口（单实例由 SparkWindow 持有；原 12 / 17 / 27 均打开本窗口）。"""

    def __init__(self, parent=None, *, store: FeatureStore | None,
                 runtime=None, initial_fid: int = 12, on_saved=None,
                 cfg_provider=None) -> None:
        super().__init__(parent)
        self.store = store
        self.runtime = runtime
        self._cfg_provider = cfg_provider
        self._fallback_frame_cfg = None
        self._fallback_frame_mtime = None
        self._on_saved = on_saved
        self._aux = FeatureAuxWindows(self)
        self._initial_fid = int(initial_fid or 12)
        self._cards = task_card_layout()
        self._params: dict[tuple[int, str], object] = {}
        self._param_specs: dict[tuple[int, str], ParamSpec] = {}
        for card in self._cards:
            for sp in card.params:
                self._param_specs[(card.fid, sp.key)] = sp
                self._params[(card.fid, sp.key)] = (
                    store.param(card.fid, sp.key) if store is not None else sp.default)
        self._live: dict[int, str] = {}
        self._snap_mode = "normal"
        self._snap_active = False
        self._last_mode = "normal"
        self._status_msg = ""
        self._hot_key = ""
        self._drag = False
        self._drag_off = QPointF()
        self._trans: dict | None = None
        self._clock = time.monotonic
        self._t0 = self._clock()
        self._ov: dict = {
            "mode": "normal", "hr": 0, "zone": "normal", "connected": False,
            "focus": None, "focus_s": 0.0, "distract": 0, "distracting": False,
            "body": {"label": "基准积累中", "days": 0, "avg_bpm": 0.0, "today_avg": 0.0},
            "trend7": [], "focus_pts": [], "bpm_pts": [], "now": time.time(),
            "session_active": False, "session": {}, "verdict": "", "highlights": 0,
        }

        self.setWindowTitle("任务模式")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(MW), int(MH))
        self._bg = build_cyber_backdrop(MW, MH)
        self.setMouseTracking(True)

        self._timer = QTimer(self)
        self._timer.setInterval(600)
        self._timer.timeout.connect(self._refresh_live)

        self._anim = QTimer(self)
        self._anim.setInterval(16)
        self._anim.timeout.connect(self._tick_transition)

        self._refresh_live()
        # 打开窗口时的既有模式只作静态展示，不播转场
        self._last_mode = self._snap_mode
        self._trans = None
        self._anim.stop()

    # ------------------------------------------------------------------
    # 对外状态
    # ------------------------------------------------------------------
    def current_mode(self) -> str:
        return self._snap_mode

    def overview(self) -> dict:
        """返回最近一次刷新的统计总览（供测试与自检读取）。"""
        return dict(self._ov)

    def transition_config(self) -> dict:
        style, duration, enabled = "pulse", 320, True
        if self.store is not None:
            try:
                style = str(self.store.param(27, "style"))
            except Exception:
                style = "pulse"
            try:
                duration = int(self.store.param(27, "duration_ms"))
            except Exception:
                duration = 320
            try:
                enabled = bool(self.store.param(27, "enabled"))
            except Exception:
                enabled = True
        if style not in _STYLE_LABELS:
            style = "pulse"
        return {"style": style, "duration": max(0, min(5000, duration)), "enabled": enabled}

    def current_transition(self) -> dict | None:
        tr = self._trans
        if tr is None:
            return None
        return dict(tr)

    def switch_mode(self, target: str) -> str:
        """切换运行模式；变化时按 27 当前配置播放一次转场。"""
        target = target if target in MODE_TITLES else "normal"
        cur = self._snap_mode
        if target == cur:
            return cur
        if self.runtime is not None:
            try:
                self.runtime.set_mode(target)
            except Exception as exc:
                self._status_msg = f"模式切换失败：{exc}"
                self.update()
                return cur
        self._snap_mode = target
        self._last_mode = target
        self._begin_transition(cur, target)
        self._status_msg = f"已切换到{MODE_TITLES[target]}"
        self._refresh_live()
        return target

    def _begin_transition(self, from_mode: str, to_mode: str) -> bool:
        if from_mode == to_mode:
            return False
        cfg = self.transition_config()
        if not cfg["enabled"] or cfg["duration"] <= 0:
            self._trans = None
            self._anim.stop()
            return False
        self._trans = {
            "from": from_mode if from_mode in MODE_TITLES else "normal",
            "to": to_mode if to_mode in MODE_TITLES else "normal",
            "style": cfg["style"],
            "duration": float(cfg["duration"]) / 1000.0,
            "start": self._clock(),
            "progress": 0.0,
        }
        if not self._anim.isActive():
            self._anim.start()
        return True

    def _tick_transition(self, now: float | None = None) -> None:
        tr = self._trans
        if tr is None:
            if self._anim.isActive():
                self._anim.stop()
            return
        now_v = self._clock() if now is None else float(now)
        prog = (now_v - tr["start"]) / max(1e-3, float(tr["duration"]))
        if prog >= 1.0:
            tr["progress"] = 1.0
            self._trans = None
            self._anim.stop()
        else:
            tr["progress"] = max(0.0, float(prog))
        self.update()

    # ------------------------------------------------------------------
    # 实时数据（统计面板数据源）
    # ------------------------------------------------------------------
    def _build_trend7(self, rt, now_ts: float) -> list[dict]:
        """近 7 天（含今天）槽位：每天一条日汇总；无数据的日期 avg=None。"""
        today = time.strftime("%Y-%m-%d", time.localtime(float(now_ts)))
        rows: dict[str, dict] = {}
        if rt is not None:
            try:
                for row in (rt.trend(7) or []):
                    if isinstance(row, dict) and row.get("day"):
                        rows[str(row["day"])] = dict(row)
            except Exception:
                rows = {}
        try:
            base_date = datetime.date.fromisoformat(today)
        except ValueError:
            base_date = datetime.date.today()
        out: list[dict] = []
        for i in range(6, -1, -1):
            d = base_date - datetime.timedelta(days=i)
            ds = d.isoformat()
            row = rows.get(ds) or {}
            avg = row.get("avg_bpm")
            try:
                avg_v: float | None = float(avg) if avg not in (None, "") else None
            except (TypeError, ValueError):
                avg_v = None
            if avg_v is not None and avg_v <= 0:
                avg_v = None
            try:
                n = int(row.get("sample_count") or 0)
            except (TypeError, ValueError):
                n = 0
            out.append({
                "day": ds, "label": "今天" if i == 0 else f"{d.month}/{d.day}",
                "today": i == 0, "avg": avg_v, "samples": n,
            })
        return out

    def _refresh_live(self) -> None:
        rt = self.runtime
        mode = "normal"
        active = False
        live: dict[int, str] = {}
        snap = None
        if rt is not None:
            try:
                snap = rt.snapshot()
            except Exception:
                snap = None
        if snap is not None:
            mode = str(getattr(snap, "mode", "normal") or "normal")
            active = bool(getattr(snap, "session_active", False))
            live = {int(k): str(v) for k, v in dict(snap.values).items()}
        if mode not in MODE_TITLES:
            mode = "normal"
        now = time.time()
        body: dict = {"label": "基准积累中", "days": 0, "avg_bpm": 0.0, "today_avg": 0.0}
        focus_pts: list = []
        bpm_pts: list = []
        trend7: list[dict] = []
        if rt is not None:
            try:
                b = rt.body_state()
                if isinstance(b, dict):
                    body = dict(b)
            except Exception:
                pass
            try:
                focus_pts = list(rt.focus_series(120.0) or [])
            except Exception:
                focus_pts = []
            try:
                bpm_pts = list(rt.bpm_series(180.0) or [])
            except Exception:
                bpm_pts = []
            try:
                trend7 = self._build_trend7(rt, now)
            except Exception:
                trend7 = []
            try:
                dash = rt.daily_dashboard()
                t_avg = float(dash.get("avg_bpm") or 0.0)
                if trend7 and t_avg > 0:
                    trend7[-1]["avg"] = t_avg
                    trend7[-1]["samples"] = int(dash.get("sample_count") or 0)
            except Exception:
                pass
            # 曲线右边界：不早于最新样本时间，断连后曲线不会立刻被推出窗口
            if bpm_pts:
                try:
                    now = max(now, float(bpm_pts[-1][0]))
                except (TypeError, ValueError, IndexError):
                    pass
            if focus_pts:
                try:
                    now = max(now, float(focus_pts[-1][0]))
                except (TypeError, ValueError, IndexError):
                    pass
        else:
            trend7 = self._build_trend7(None, now)

        self._ov = {
            "mode": mode,
            "hr": int(getattr(snap, "hr", 0) or 0) if snap is not None else 0,
            "zone": str(getattr(snap, "zone_color", "normal") or "normal") if snap is not None else "normal",
            "connected": bool(getattr(snap, "connected", False)) if snap is not None else False,
            "focus": getattr(snap, "focus_score", None) if snap is not None else None,
            "focus_s": float(getattr(snap, "focus_seconds", 0.0) or 0.0) if snap is not None else 0.0,
            "distract": int(getattr(snap, "distract_count", 0) or 0) if snap is not None else 0,
            "distracting": bool(getattr(snap, "distracting", False)) if snap is not None else False,
            "body": body,
            "trend7": trend7,
            "focus_pts": focus_pts,
            "bpm_pts": bpm_pts,
            "now": float(now),
            "session_active": active,
            "session": dict(getattr(snap, "session_stats", {}) or {}) if snap is not None else {},
            "verdict": str(getattr(snap, "last_verdict", "") or "") if snap is not None else "",
            "highlights": len(getattr(snap, "highlights", ()) or ()) if snap is not None else 0,
        }

        self._snap_mode = mode
        self._snap_active = active
        self._live = live
        if mode != self._last_mode:
            frm = self._last_mode
            self._last_mode = mode
            self._begin_transition(frm, mode)
        self.update()

    def _live_value(self, fid: int) -> str:
        if self.runtime is None:
            return "—"
        return self._live.get(int(fid), "—")

    def _live_summary(self) -> str:
        if self.runtime is None:
            return "运行时未接入，可先调整参数"
        if self._snap_mode == "work":
            return (f"专注度 {self._live_value(13)} · 有效专注 {self._live_value(14)}"
                    f" · 分心 {self._live_value(15)} · 日报 {self._live_value(16)}")
        if self._snap_mode == "game":
            return (f"单局 {self._live_value(19)} · 判定 {self._live_value(20)}"
                    f" · 身体 {self._live_value(21)} · 高光 {self._live_value(22)}")
        hr = int(self._ov.get("hr") or 0)
        if self._ov.get("connected") and hr > 0:
            return f"当前心率 {hr} BPM · 待机中 · 点上方切换条进入工作 / 游戏模式"
        return "待机中 · 点上方切换条进入工作 / 游戏模式；三块统计面板实时刷新"

    def _action_label(self, key: str) -> str:
        if key == "game_session":
            return "结束本局" if self._snap_active else "开始本局"
        if key == "daily_report":
            return "生成今日报表"
        if key == "toggle_work":
            return "退出工作模式" if self._snap_mode == "work" else "进入工作模式"
        if key == "toggle_game":
            return "退出游戏模式" if self._snap_mode == "game" else "进入游戏模式"
        return "执行"

    def _mode_color(self, mode: str):
        return _MODE_COLORS.get(str(mode), _MODE_COLORS["normal"])

    def _display_color(self):
        tr = self._trans
        if tr is None:
            return self._mode_color(self._snap_mode)
        prog = max(0.0, min(1.0, float(tr.get("progress", 0.0))))
        return blend(self._mode_color(tr["from"]), self._mode_color(tr["to"]), _ease_in_out(prog))

    # ------------------------------------------------------------------
    # 参数 / 保存 / 快捷动作
    # ------------------------------------------------------------------
    def _adjust_param(self, fid: int, key: str, step: int) -> None:
        sp = self._param_specs.get((fid, key))
        if sp is None:
            return
        cur = self._params.get((fid, key), sp.default)
        if sp.kind == "choice":
            values = [k for k, _ in sp.options]
            idx = values.index(str(cur)) if str(cur) in values else 0
            new_val = values[(idx + step) % len(values)]
        else:
            try:
                val = int(cur)
            except (TypeError, ValueError):
                val = int(sp.default)
            val += step * max(1, int(sp.step))
            if sp.minimum is not None:
                val = max(int(sp.minimum), val)
            if sp.maximum is not None:
                val = min(int(sp.maximum), val)
            new_val = val
        self._params[(fid, key)] = new_val
        self._status_msg = "参数已修改，点击「保存并关闭」生效"
        self.update()

    def save_changes(self, *, silent: bool = False) -> None:
        if self.store is not None:
            for (fid, key), value in self._params.items():
                self.store.set_param(fid, key, value)
        if self._on_saved is not None:
            try:
                self._on_saved(12)
            except Exception:
                pass
        if not silent:
            self._status_msg = "已保存"
        self.update()
        if not silent:
            # 「保存并关闭」：保存成功即关闭窗口；快捷动作内部静默保存不关闭
            self.close()

    def _run_action(self, key: str) -> None:
        rt = self.runtime
        if rt is None:
            self._status_msg = "运行时未接入，无法执行操作"
            self.update()
            return
        self.save_changes(silent=True)
        try:
            if key == "game_session":
                if bool(getattr(rt, "session_active", False)):
                    stats = rt.end_game_session() or {}
                    verdict = stats.get("verdict") or ""
                    self._status_msg = f"本局结束：{verdict}" if verdict else "本局已结束"
                else:
                    started = rt.start_game_session()
                    self._status_msg = "本局已开始" if started is not False else "本局已在进行中"
            elif key == "daily_report":
                path = rt.generate_daily_report()
                self._status_msg = f"报表已生成：{Path(str(path)).name}"
            elif key == "toggle_work":
                mode = rt.toggle_work_mode()
                self._status_msg = "已进入工作模式" if mode == "work" else "已退出工作模式"
            elif key == "toggle_game":
                mode = rt.toggle_game_mode()
                self._status_msg = "已进入游戏模式" if mode == "game" else "已退出游戏模式"
            else:
                self._status_msg = "未识别的操作"
        except Exception as exc:
            self._status_msg = f"操作失败：{exc}"
        self._refresh_live()
        self.update()
        if callable(self._on_saved):
            try:
                self._on_saved(12)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # 设置窗 / 说明窗 / 关闭
    # ------------------------------------------------------------------
    def open_transition_settings(self):
        if self.store is None:
            self._status_msg = "运行时未接入，无法打开转场设置"
            self.update()
            return None
        return self._aux.open_settings(
            27, self.store, self.runtime,
            on_saved=self._on_settings_saved, show_action=False,
        )

    def _on_settings_saved(self, fid: int) -> None:
        self._status_msg = "转场设置已更新"
        self.update()
        parent = self.parent()
        if parent is not None and hasattr(parent, "_on_feature_saved"):
            try:
                parent._on_feature_saved(int(fid))
            except Exception:
                pass

    def _open_info_window(self) -> None:
        self._aux.open_info(12)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._timer.isActive():
            self._timer.start()
        if self._trans is not None and not self._anim.isActive():
            self._anim.start()
        self._refresh_live()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self._anim.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self._anim.stop()
        self._aux.close_all()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # 命中 / 鼠标 / 键盘
    # ------------------------------------------------------------------
    def _hit_at(self, pos: QPointF) -> str:
        if _TOP_CLOSE_RECT.contains(pos):
            return "close"
        if _BOOK_RECT.contains(pos):
            return "book"
        if _SETTINGS_RECT.contains(pos):
            return "settings"
        if _SAVE_RECT.contains(pos):
            return "save"
        if _FOOTER_CLOSE_RECT.contains(pos):
            return "footer_close"
        for i, (mode, _label) in enumerate(_SEG_LABELS):
            if seg_rect(i).contains(pos):
                return f"seg:{mode}"
        for card in self._cards:
            if card.action and card.button_rect is not None and card.button_rect.contains(pos):
                return f"act:{card.action}"
            for i, sp in enumerate(card.params):
                _row, minus_r, _value_r, plus_r = task_param_widgets(card.rect, i)
                if minus_r.adjusted(-2, -3, 2, 3).contains(pos):
                    return f"param:{card.fid}:{sp.key}:-"
                if plus_r.adjusted(-2, -3, 2, 3).contains(pos):
                    return f"param:{card.fid}:{sp.key}:+"
        return ""

    def _is_header_drag(self, pos: QPointF) -> bool:
        if pos.y() > 44.0:
            return False
        if (_TOP_CLOSE_RECT.contains(pos) or _BOOK_RECT.contains(pos)
                or _SETTINGS_RECT.contains(pos)):
            return False
        return True

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        key = self._hit_at(pos)
        if key in ("close", "footer_close"):
            self.close()
            return
        if key == "book":
            self._open_info_window()
            return
        if key == "settings":
            self.open_transition_settings()
            return
        if key == "save":
            self.save_changes()
            return
        if key.startswith("seg:"):
            self.switch_mode(key.split(":", 1)[1])
            return
        if key.startswith("act:"):
            self._run_action(key.split(":", 1)[1])
            return
        if key.startswith("param:"):
            _, fid_s, pkey, op = key.split(":", 3)
            self._adjust_param(int(fid_s), pkey, 1 if op == "+" else -1)
            return
        if self._is_header_drag(pos):
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        pos = event.position()
        key = self._hit_at(pos)
        if key != self._hot_key:
            self._hot_key = key
            self.update()
        if key:
            self.setCursor(Qt.PointingHandCursor)
        elif self._is_header_drag(pos):
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hot_key:
            self._hot_key = ""
            self.update()
        self.setCursor(Qt.ArrowCursor)
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    # 绘制：总入口
    # ------------------------------------------------------------------
    def _page_frame_cfg(self):
        """读取当前边框配置：优先主窗实时配置，其次运行时根目录下的 background.ini。"""
        if callable(self._cfg_provider):
            try:
                cfg = self._cfg_provider()
                if cfg is not None:
                    return cfg
            except Exception:
                pass
        root = getattr(self.runtime, "root", None)
        if root is None:
            return None
        try:
            path = paths.background_file(root)
            mtime = path.stat().st_mtime_ns
            if self._fallback_frame_cfg is None or self._fallback_frame_mtime != mtime:
                from ...config.settings import BgCfg
                self._fallback_frame_cfg = BgCfg.load_or_recover(path)
                self._fallback_frame_mtime = mtime
            return self._fallback_frame_cfg
        except Exception:
            return self._fallback_frame_cfg

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        frame_cfg = self._page_frame_cfg()
        p.save()
        clip_cyber_surface(p, MW, MH)
        p.drawPixmap(0, 0, self._bg)
        paint_cyber_frame(p, MW, MH)
        self._paint_header(p)
        self._paint_hero(p)
        self._paint_stats(p)
        self._paint_sections(p)
        self._paint_cards(p)
        self._paint_legend_card(p)
        self._paint_footer(p)
        p.restore()
        p.end()

    def _paint_header(self, p: QPainter) -> None:
        draw_holo_title(p, "任务模式", 24.0, 14.0, 17.5, 90)
        draw_text(p, QRectF(260.0, 19.0, _SETTINGS_RECT.left() - 12.0 - 260.0, 16.0),
                  "TASK MODE // 专注 · 对战 · 统计", 9.2,
                  rgb(134, 156, 192), families=_FAM_EN, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_settings_button(p, _SETTINGS_RECT, hot=self._hot_key == "settings",
                             active=self._aux.settings_open)
        draw_book_button(p, _BOOK_RECT, hot=self._hot_key == "book",
                         active=self._aux.info_open)
        draw_round_close_button(p, _TOP_CLOSE_RECT, hot=self._hot_key == "close")

    # ---- Hero / 3D 舞台 ------------------------------------------------
    def _paint_hero(self, p: QPainter) -> None:
        r = _HERO_RECT
        acc = self._display_color()
        active = self._snap_mode in ("work", "game")
        tk = current_tokens()
        draw_aux_panel(p, r, role="panel", tokens=tk)
        p.save()
        bar = QRectF(r.x() + 12.0, r.y() + 14.0, 3.0, r.height() - 28.0)
        bar_col = QColor(acc)
        bar_col.setAlpha(min(230, tk.alpha_for(230 if active else 140)))
        p.setPen(Qt.NoPen)
        p.setBrush(bar_col)
        p.drawRoundedRect(bar, 1.5, 1.5)
        p.restore()

        self._paint_stage(p)

        x0 = _SEG_X0
        draw_text(p, QRectF(x0, 65.0, 320.0, 14.0), "CURRENT MODE // 当前模式", 8.2,
                  rgb(acc.red(), acc.green(), acc.blue(), 205), families=_FAM_EN)
        title_col = (rgb(242, 250, 255) if self._snap_mode == "normal"
                     else rgb(acc.red(), acc.green(), acc.blue()))
        draw_text(p, QRectF(x0, 80.0, 300.0, 34.0), MODE_TITLES[self._snap_mode], 24.0,
                  title_col, bold=True, families=_FAM)

        # 右侧连接 / 心率小标签
        ov = self._ov
        hr = int(ov.get("hr") or 0)
        if ov.get("connected") and hr > 0:
            conn_txt = f"● 已连接 · {hr} BPM"
            conn_col = _zone_color(ov.get("zone"))
        elif ov.get("connected"):
            conn_txt = "● 已连接 · 等待心率"
            conn_col = rgb(150, 196, 226)
        else:
            conn_txt = "○ 未连接手环"
            conn_col = rgb(140, 160, 192)
        draw_text(p, QRectF(x0 + 240.0, 86.0, MW - _MARGIN - 10.0 - (x0 + 240.0), 24.0), conn_txt,
                  10.0, conn_col, bold=hr > 0, families=_FAM,
                  align=Qt.AlignRight | Qt.AlignVCenter, elide=True)

        draw_text(p, QRectF(x0, 115.0, MW - _MARGIN - x0 - 4.0, 18.0), self._live_summary(), 8.8,
                  rgb(150, 184, 218), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        for i, (mode, label) in enumerate(_SEG_LABELS):
            paint_neon_button(p, seg_rect(i), label, primary=(mode == self._snap_mode),
                              hot=self._hot_key == f"seg:{mode}", px=12.5)

        tr = self._trans
        cfg = self.transition_config()
        if tr is not None:
            style_label = _STYLE_LABELS.get(tr["style"], tr["style"])
            trans_txt = f"转场中：{style_label} · {int(round(tr['duration'] * 1000.0))} ms"
            trans_col = rgb(acc.red(), acc.green(), acc.blue(), 235)
        elif cfg["enabled"]:
            style_label = _STYLE_LABELS.get(cfg["style"], cfg["style"])
            trans_txt = f"转场：{style_label} · {cfg['duration']} ms · 右上角齿轮可改样式 / 时长 / 开关"
            trans_col = rgb(134, 164, 200)
        else:
            trans_txt = "转场已关闭 · 右上角齿轮可开启或改样式与时长"
            trans_col = rgb(134, 164, 200)
        draw_text(p, QRectF(x0, 186.0, MW - _MARGIN - x0 - 4.0, 18.0), trans_txt, 8.8, trans_col,
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _stage_time(self) -> float:
        return max(0.0, self._clock() - self._t0)

    # 三态 3D 美术绘制 ------------------------------------------------
    def _paint_art(self, p: QPainter, key: str, rect: QRectF, *, scale: float = 1.0,
                   opacity: float = 1.0, dx: float = 0.0, dy: float = 0.0) -> None:
        pix = art_pixmap(key)
        if pix is None:
            return
        target = _contain_rect(pix, rect, scale).translated(dx, dy)
        p.save()
        p.setOpacity(max(0.0, min(1.0, float(opacity))))
        p.drawPixmap(target, pix, QRectF(pix.rect()))
        p.restore()

    def _art_layer(self, key: str, w: int, h: int, *, scale: float = 1.0) -> QPixmap:
        """把三态 3D 图按 contain 方式画到 w×h 透明图层上（转场用）。"""
        w = max(1, int(w))
        h = max(1, int(h))
        pix = QPixmap(w, h)
        pix.fill(Qt.transparent)
        art = art_pixmap(key)
        if art is None:
            return pix
        qp = QPainter(pix)
        qp.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform, True)
        target = _contain_rect(art, QRectF(0, 0, w, h), scale)
        qp.drawPixmap(target, art, QRectF(art.rect()))
        qp.end()
        return pix

    @staticmethod
    def _tinted_layer(src: QPixmap, color: QColor) -> QPixmap:
        out = QPixmap(src.size())
        out.fill(Qt.transparent)
        qp = QPainter(out)
        qp.drawPixmap(0, 0, src)
        qp.setCompositionMode(QPainter.CompositionMode_SourceIn)
        qp.fillRect(out.rect(), color)
        qp.end()
        return out

    def _paint_stage(self, p: QPainter) -> None:
        r = _STAGE_RECT
        acc = self._display_color()
        tk = current_tokens()
        draw_aux_panel(p, r, role="canvas", tokens=tk)
        p.save()
        draw_text(p, QRectF(r.x() + 12.0, r.y() + 6.0, 150.0, 12.0), "3D // TASK CORE",
                  7.4, rgb(acc.red(), acc.green(), acc.blue(), 175), families=_FAM_EN)
        draw_text(p, QRectF(r.right() - 104.0, r.y() + 6.0, 90.0, 12.0), "LIVE RENDER",
                  7.0, rgb(120, 152, 190), families=_FAM_EN,
                  align=Qt.AlignRight | Qt.AlignVCenter)
        p.restore()

        cx = _STAGE_INNER.center().x()
        cy = _STAGE_INNER.center().y() + 2.0
        p.save()
        p.setClipPath(aux_panel_path(_STAGE_INNER, role="canvas", tokens=tk), Qt.IntersectClip)
        halo = QRadialGradient(QPointF(cx, cy), 128.0)
        halo.setColorAt(0.0, rgb(acc.red(), acc.green(), acc.blue(), 78))
        halo.setColorAt(0.55, rgb(acc.red(), acc.green(), acc.blue(), 26))
        halo.setColorAt(1.0, rgb(acc.red(), acc.green(), acc.blue(), 0))
        p.setPen(Qt.NoPen)
        p.setBrush(halo)
        p.drawRect(_STAGE_INNER)
        self._paint_stage_rings(p, cx, cy + 52.0, acc)
        p.restore()

        p.save()
        p.setClipPath(aux_panel_path(_STAGE_INNER.adjusted(-4.0, -2.0, 4.0, 2.0),
                                    role="canvas", tokens=tk), Qt.IntersectClip)
        tr = self._trans
        t = self._stage_time()
        if tr is None:
            self._paint_stage_idle(p, t, acc)
        else:
            prog = max(0.0, min(1.0, float(tr.get("progress", 0.0))))
            style = tr.get("style", "pulse")
            if style == "assemble":
                self._paint_trans_assemble(p, tr, prog, t)
            elif style == "glitch":
                self._paint_trans_glitch(p, tr, prog, t)
            else:
                self._paint_trans_pulse(p, tr, prog, t)
        p.restore()

        # 底部转场进度条
        if tr is not None:
            prog = max(0.0, min(1.0, float(tr.get("progress", 0.0))))
            bar = QRectF(_STAGE_INNER.x(), _STAGE_RECT.bottom() - 11.0, _STAGE_INNER.width(), 3.0)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(120, 160, 210, 60))
            p.drawRoundedRect(bar, 1.5, 1.5)
            p.setBrush(rgb(acc.red(), acc.green(), acc.blue(), 230))
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * prog, bar.height()), 1.5, 1.5)
            p.restore()

    @staticmethod
    def _paint_stage_rings(p: QPainter, cx: float, cy: float, acc: QColor) -> None:
        p.save()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgb(acc.red(), acc.green(), acc.blue(), 74), 1.1))
        p.drawEllipse(QPointF(cx, cy), 104.0, 17.0)
        p.setPen(QPen(rgb(acc.red(), acc.green(), acc.blue(), 120), 1.0, Qt.DashLine))
        p.drawEllipse(QPointF(cx, cy), 72.0, 11.5)
        p.setPen(QPen(rgb(acc.red(), acc.green(), acc.blue(), 60), 0.9))
        p.drawLine(QPointF(cx - 122.0, cy), QPointF(cx - 108.0, cy))
        p.drawLine(QPointF(cx + 108.0, cy), QPointF(cx + 122.0, cy))
        p.restore()

    def _paint_stage_sparks(self, p: QPainter, acc: QColor, t: float) -> None:
        inner = _STAGE_INNER
        p.save()
        p.setPen(Qt.NoPen)
        for i in range(10):
            ph = (t * 0.16 + i * 0.173) % 1.0
            x = inner.x() + 26.0 + ((i * 67) % max(1, int(inner.width() - 52)))
            y = inner.bottom() - 8.0 - ph * (inner.height() - 22.0)
            tw = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(t * 2.4 + i * 1.7))
            a = int(150 * (1.0 - ph) * tw)
            p.setBrush(rgb(acc.red(), acc.green(), acc.blue(), a))
            p.drawEllipse(QPointF(x, y), 1.4, 1.4)
        p.restore()

    def _paint_stage_idle(self, p: QPainter, t: float, acc: QColor) -> None:
        scale = 1.0 + 0.024 * math.sin(t * 2.2)
        self._paint_art(p, self._snap_mode, _STAGE_INNER, scale=scale)
        self._paint_stage_sparks(p, acc, t)

    # 演法①：缩放脉冲 + 扫描线
    def _paint_trans_pulse(self, p: QPainter, tr: dict, prog: float, t: float) -> None:
        frm, to = tr["from"], tr["to"]
        to_c = self._mode_color(to)
        inner = _STAGE_INNER
        out_a = max(0.0, 1.0 - prog / 0.42)
        if out_a > 0.01:
            self._paint_art(p, frm, inner, scale=1.0 - 0.28 * min(1.0, prog / 0.42), opacity=out_a)
        in_a = max(0.0, min(1.0, (prog - 0.18) / 0.32))
        if in_a > 0.01:
            self._paint_art(p, to, inner, scale=_pulse_scale(prog), opacity=in_a)
        # 扫描线自上而下扫过
        sy = inner.y() - 6.0 + (inner.height() + 12.0) * _ease_in_out(prog)
        if inner.top() - 8.0 <= sy <= inner.bottom() + 8.0:
            x0 = inner.x() - 4.0
            w = inner.width() + 8.0
            band = QRectF(x0, sy - 11.0, w, 22.0)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(lin_grad(band, [
                (0.0, rgb(to_c.red(), to_c.green(), to_c.blue(), 0)),
                (0.42, rgb(to_c.red(), to_c.green(), to_c.blue(), 76)),
                (0.5, rgb(255, 255, 255, 220)),
                (0.58, rgb(to_c.red(), to_c.green(), to_c.blue(), 76)),
                (1.0, rgb(to_c.red(), to_c.green(), to_c.blue(), 0)),
            ], 90.0)))
            p.drawRect(band)
            p.setBrush(rgb(240, 253, 255, 235))
            p.drawRect(QRectF(x0 + 3.0, sy - 1.0, w - 6.0, 2.0))
            p.restore()
        # 脉冲扩散环（两圈错峰）
        cx, cy = inner.center().x(), inner.center().y()
        p.save()
        p.setBrush(Qt.NoBrush)
        for lag, a_mul in ((0.0, 1.0), (0.22, 0.55)):
            rp = max(0.0, prog - lag)
            if rp <= 0.0:
                continue
            rr = inner.width() * (0.18 + 0.48 * rp)
            alpha = int(220 * a_mul * max(0.0, 1.0 - rp))
            p.setPen(QPen(rgb(to_c.red(), to_c.green(), to_c.blue(), alpha), 2.0))
            p.drawEllipse(QPointF(cx, cy), rr, rr * 0.72)
        p.restore()

    # 演法②：机甲拼装（复用全息窗的装甲板滑入 + 锁扣闪光）
    def _paint_trans_assemble(self, p: QPainter, tr: dict, prog: float, t: float) -> None:
        frm, to = tr["from"], tr["to"]
        inner = _STAGE_INNER
        w, h = int(inner.width()), int(inner.height())
        if prog < 0.72:
            self._paint_art(p, frm, inner, opacity=max(0.0, 1.0 - prog / 0.72))
        after = self._art_layer(to, w, h)
        p.save()
        p.translate(inner.x(), inner.y())
        draw_assembly_reveal(p, after, prog, frame=QRect(0, 0, w, h), cols=3, rows=3)
        p.restore()
        # 拼装收尾：一道斜向锁扣闪光线
        if prog > 0.8:
            lp = (prog - 0.8) / 0.2
            lx = inner.x() + inner.width() * (1.0 - lp)
            p.save()
            p.setOpacity(max(0.0, 1.0 - lp) * 0.8)
            p.setPen(QPen(rgb(190, 248, 255, 220), 1.6))
            p.drawLine(QPointF(lx, inner.y()), QPointF(lx + 26.0, inner.bottom()))
            p.restore()

    # 演法③：故障切片 + 色彩闪切
    def _paint_trans_glitch(self, p: QPainter, tr: dict, prog: float, t: float) -> None:
        frm, to = tr["from"], tr["to"]
        inner = _STAGE_INNER
        w, h = int(inner.width()), int(inner.height())
        after = self._art_layer(to, w, h)
        if prog < 0.6:
            self._paint_art(p, frm, inner, opacity=max(0.0, 1.0 - prog / 0.6))
        amp = 1.0 - _ease_in_out(prog)
        step = int(prog * 14)
        # 青 / 粉分离残影
        if amp > 0.05:
            ghost = max(1.0, 4.0 * amp)
            for gcol, dx in ((rgb(56, 232, 255), -ghost), (rgb(244, 114, 182), ghost)):
                gp = self._tinted_layer(after, gcol)
                p.save()
                p.setOpacity(min(0.6, 0.6 * amp))
                p.drawPixmap(QRectF(inner.x() + dx, inner.y(), w, h), gp, QRectF(0, 0, w, h))
                p.restore()
        # 横向切片错位
        slices = 10
        sh = h / slices
        for i in range(slices):
            y0 = i * sh
            seed = (i * 37 + step * 53 + 11) % 29
            off = ((seed / 14.0) - 1.0) * 24.0 * amp
            p.drawPixmap(QRectF(inner.x() + off, inner.y() + y0, w, sh),
                         after, QRectF(0, y0, w, sh))
        # 色彩闪切 + 故障亮条（前 55%）
        if prog < 0.55:
            flash = 1.0 - prog / 0.55
            fc = rgb(56, 232, 255) if (step + 1) % 2 == 0 else rgb(244, 114, 182)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(fc.red(), fc.green(), fc.blue(), int(72 * flash)))
            p.drawRect(inner)
            p.setBrush(rgb(240, 253, 255, int(180 * flash)))
            for k in range(3):
                yy = inner.y() + h * (((k * 0.31 + step * 0.137) % 1.0))
                p.drawRect(QRectF(inner.x(), yy, w, 1.6))
            p.restore()

    # ---- 统计面板 ------------------------------------------------------
    def _paint_panel_shell(self, p: QPainter, r: QRectF, accent: QColor, title: str,
                           right_text: str = "", right_col: QColor | None = None) -> None:
        tk = current_tokens()
        draw_aux_panel(p, r, role="panel", accent=accent, tokens=tk)
        p.save()
        bar_col = QColor(accent)
        bar_col.setAlpha(min(230, tk.alpha_for(220)))
        p.setPen(Qt.NoPen)
        p.setBrush(bar_col)
        p.drawRoundedRect(QRectF(r.x() + 14.0, r.y() + 13.0, 3.0, 14.0), 1.5, 1.5)
        draw_text(p, QRectF(r.x() + 24.0, r.y() + 9.0, r.width() - 112.0, 22.0), title, 11.6,
                  rgb(232, 244, 255), bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        if right_text:
            draw_text(p, QRectF(r.right() - 104.0, r.y() + 9.0, 90.0, 22.0), right_text, 8.4,
                      right_col or rgb(140, 170, 204), families=_FAM,
                      align=Qt.AlignRight | Qt.AlignVCenter, elide=True)
        rule_col = QColor(accent)
        rule_col.setAlpha(min(90, tk.alpha_for(46)))
        p.setPen(QPen(rule_col, 1.0))
        p.drawLine(QPointF(r.x() + 14.0, r.y() + 34.0), QPointF(r.right() - 14.0, r.y() + 34.0))
        p.restore()

    def _paint_stats(self, p: QPainter) -> None:
        self._paint_focus_panel(p, stat_panel_rect(0))
        self._paint_state_panel(p, stat_panel_rect(1))
        self._paint_trend3d_panel(p, stat_panel_rect(2))

    # 面板① 专注度统计
    def _paint_focus_panel(self, p: QPainter, r: QRectF) -> None:
        acc = _MODE_COLORS["work"]
        working = self._snap_mode == "work"
        self._paint_panel_shell(p, r, acc, "专注度统计",
                                "工作中" if working else "待机",
                                acc if working else rgb(128, 156, 190))
        ov = self._ov
        score = ov.get("focus")
        # ---- 环形专注分 ----
        cx, cy, R = r.x() + 72.0, r.y() + 88.0, 41.0
        arc_rect = QRectF(cx - R, cy - R, 2.0 * R, 2.0 * R)
        p.save()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgb(acc.red(), acc.green(), acc.blue(), 46), 8.0, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(arc_rect, 225 * 16, -270 * 16)
        if score is not None:
            try:
                v = max(0.0, min(100.0, float(score)))
            except (TypeError, ValueError):
                v = 0.0
            val_col = acc if working else rgb(150, 196, 226)
            span = int(-270 * 16 * v / 100.0)
            p.setPen(QPen(rgb(val_col.red(), val_col.green(), val_col.blue(), 60), 13.0,
                          Qt.SolidLine, Qt.RoundCap))
            p.drawArc(arc_rect, 225 * 16, span)
            p.setPen(QPen(val_col, 8.0, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(arc_rect, 225 * 16, span)
        p.restore()
        if score is None:
            draw_text(p, QRectF(cx - 40.0, cy - 25.0, 80.0, 34.0), "--", 24.0, rgb(150, 176, 204),
                      bold=True, families=_FAM, align=Qt.AlignCenter)
        else:
            draw_text(p, QRectF(cx - 40.0, cy - 25.0, 80.0, 34.0), f"{float(score):.0f}", 25.0,
                      rgb(240, 252, 255), bold=True, families=_FAM, align=Qt.AlignCenter)
        draw_text(p, QRectF(cx - 46.0, cy + 9.0, 92.0, 14.0), "实时专注分", 7.8, rgb(146, 178, 212),
                  families=_FAM, align=Qt.AlignCenter)
        if not working:
            draw_text(p, QRectF(cx - 52.0, cy + 23.0, 104.0, 13.0), "未在工作模式", 7.0,
                      rgb(126, 152, 186), families=_FAM, align=Qt.AlignCenter)

        # ---- 右侧三项统计 ----
        sx = r.x() + 130.0
        sw = r.width() - 130.0 - 14.0
        good = int(self._params.get((14, "good_score"), 60))
        hold = int(self._params.get((14, "min_hold_s"), 60))
        distract = int(ov.get("distract") or 0)
        distracting = bool(ov.get("distracting"))
        blocks = (
            ("今日有效专注", _fmt_hms(float(ov.get("focus_s") or 0.0)), rgb(160, 242, 255), 14.0),
            ("今日分心次数", f"{distract} 次" + (" · 分心中" if distracting else ""),
             rgb(255, 150, 160) if distracting else rgb(160, 242, 255), 13.0),
            ("计入专注阈值", f"≥{good}分 · 保持{hold}秒", rgb(206, 232, 252), 9.8),
        )
        for i, (label, value, col, vpx) in enumerate(blocks):
            by = r.y() + 38.0 + i * 36.0
            draw_text(p, QRectF(sx, by, sw, 13.0), label, 7.9, rgb(140, 170, 206), families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter)
            draw_text(p, QRectF(sx, by + 13.0, sw, 20.0), value, vpx, col, bold=True,
                      families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        # ---- 近 120 秒专注曲线（2D）----
        cap_y = r.y() + 146.0
        draw_text(p, QRectF(r.x() + 14.0, cap_y, 170.0, 14.0), "近 120 秒专注曲线", 7.8,
                  rgb(140, 170, 206), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        draw_text(p, QRectF(r.right() - 156.0, cap_y, 142.0, 14.0), f"虚线 = 计入阈值 {good} 分", 7.4,
                  rgb(150, 170, 196), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        plot = QRectF(r.x() + 14.0, r.y() + 164.0, r.width() - 28.0, 52.0)
        self._paint_curve2d(p, plot, ov.get("focus_pts") or [], acc, window_s=120.0,
                            vmin=0.0, vmax=100.0, threshold=float(good),
                            empty_text="暂无专注采样 · 手环连接后自动绘制")

    # 面板② 状态判定
    def _paint_state_panel(self, p: QPainter, r: QRectF) -> None:
        ov = self._ov
        body = ov.get("body") or {}
        label = str(body.get("label") or "基准积累中")
        col = _STATE_COLORS.get(label, _STATE_COLORS["基准积累中"])
        self._paint_panel_shell(p, r, _MODE_COLORS["game"], "状态判定")
        _paint_pill(p, QRectF(r.right() - 98.0, r.y() + 8.0, 84.0, 24.0), label, col)

        today_avg = float(body.get("today_avg") or 0.0)
        base = float(body.get("avg_bpm") or 0.0)
        days = int(body.get("days") or 0)
        min_days = int(self._params.get((21, "min_days"), 3))
        delta = ((today_avg - base) / base * 100.0) if (base > 0 and today_avg > 0) else 0.0

        # ---- 三项统计：今日均值 / 历史基准 / 相对基准 ----
        bw = (r.width() - 28.0) / 3.0
        stats = (
            ("今日均值", (f"{today_avg:.1f} BPM" if today_avg > 0 else "--"), rgb(160, 242, 255)),
            (f"历史基准·{days}天", (f"{base:.1f} BPM" if base > 0 else "--"), rgb(206, 226, 252)),
            ("相对基准", (f"{delta:+.1f}%" if (base > 0 and today_avg > 0) else "--"), col),
        )
        for i, (lab, val, vcol) in enumerate(stats):
            bx = r.x() + 14.0 + i * bw
            draw_text(p, QRectF(bx, r.y() + 36.0, bw - 4.0, 13.0), lab, 7.9, rgb(140, 170, 206),
                      families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            draw_text(p, QRectF(bx, r.y() + 49.0, bw - 4.0, 21.0), val, 12.4, vcol, bold=True,
                      families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        # ---- 分档对比条：轻松 ≤-3% / 正常 -3~+5% / 偏紧张 +5~+12% / 需休息 >+12% ----
        bar = QRectF(r.x() + 14.0, r.y() + 92.0, r.width() - 28.0, 7.0)
        lo, hi = -12.0, 16.0

        def xp(v: float) -> float:
            return bar.x() + (max(lo, min(hi, float(v))) - lo) / (hi - lo) * bar.width()

        p.save()
        p.setPen(Qt.NoPen)
        for a, b, c in (
            (lo, -3.0, rgb(96, 224, 168)),
            (-3.0, 5.0, rgb(86, 224, 255)),
            (5.0, 12.0, rgb(250, 200, 96)),
            (12.0, hi, rgb(255, 110, 130)),
        ):
            seg = QRectF(xp(a), bar.y(), max(0.0, xp(b) - xp(a) - 1.0), bar.height())
            p.setBrush(rgb(c.red(), c.green(), c.blue(), 92 if (days >= min_days) else 46))
            p.drawRoundedRect(seg, 2.5, 2.5)
        zx = xp(0.0)
        p.setPen(QPen(rgb(230, 244, 255, 195), 1.0))
        p.drawLine(QPointF(zx, bar.y() - 4.0), QPointF(zx, bar.bottom() + 4.0))
        p.restore()
        for v in (-3.0, 0.0, 5.0, 12.0):
            txt = "0" if v == 0 else (f"{v:+.0f}%")
            draw_text(p, QRectF(xp(v) - 18.0, bar.bottom() + 4.0, 36.0, 12.0), txt, 6.7,
                      rgb(122, 152, 186), families=_FAM, align=Qt.AlignCenter)
        if base > 0 and today_avg > 0 and days >= min_days:
            mx = xp(delta)
            p.save()
            glow(p, mx, bar.center().y(), 9.0, col, 155)
            p.setPen(QPen(rgb(250, 253, 255), 1.3))
            p.setBrush(col)
            p.drawEllipse(QPointF(mx, bar.center().y()), 4.2, 4.2)
            p.restore()

        # ---- 本局 / 最近判定 / 基准积累提示 ----
        sess = ov.get("session") or {}
        if ov.get("session_active"):
            try:
                s_avg = float(sess.get("avg_bpm") or 0.0)
                s_max = int(sess.get("max_bpm") or 0)
                s_min = int(sess.get("min_bpm") or 0)
                s_rng = int(sess.get("range_bpm") or 0)
                info = f"本局进行中 · 均值 {s_avg:.1f} · 峰值 {s_max} · 谷值 {s_min} · 波动 {s_rng}"
            except (TypeError, ValueError):
                info = "本局进行中"
            icol = rgb(200, 236, 255)
        elif days < min_days:
            info = f"基准积累中 · 已有 {days}/{min_days} 天（至少 {min_days} 天开始判定）"
            icol = rgb(214, 186, 130)
        elif ov.get("verdict"):
            info = f"最近单局判定：{ov.get('verdict')}"
            icol = rgb(190, 224, 250)
        else:
            info = "暂无单局记录 · 游戏模式点击“开始本局”"
            icol = rgb(134, 164, 200)
        draw_text(p, QRectF(r.x() + 14.0, r.y() + 117.0, r.width() - 28.0, 16.0), info, 8.2, icol,
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        # ---- 近 180 秒实时心率曲线（2D）----
        cap_y = r.y() + 137.0
        draw_text(p, QRectF(r.x() + 14.0, cap_y, 160.0, 14.0), "近 180 秒实时心率", 7.8,
                  rgb(140, 170, 206), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        hr = int(ov.get("hr") or 0)
        draw_text(p, QRectF(r.right() - 150.0, cap_y, 136.0, 14.0),
                  (f"当前 {hr} BPM" if hr > 0 else "等待心率采样"), 8.2,
                  _zone_color(ov.get("zone")), bold=True, families=_FAM,
                  align=Qt.AlignRight | Qt.AlignVCenter)
        plot = QRectF(r.x() + 14.0, r.y() + 155.0, r.width() - 28.0, 63.0)
        pts = ov.get("bpm_pts") or []
        vals = [float(v) for _ts, v in pts]
        if vals:
            ylo, yhi = min(vals), max(vals)
            if yhi - ylo < 16.0:
                mid = (yhi + ylo) / 2.0
                ylo, yhi = mid - 8.0, mid + 8.0
            ylo -= 3.0
            yhi += 3.0
        else:
            ylo, yhi = 50.0, 110.0
        self._paint_curve2d(p, plot, pts, _zone_color(ov.get("zone")), window_s=180.0,
                            vmin=ylo, vmax=yhi,
                            empty_text="等待心率采样 · 手环连接后自动绘制")

    # 2D 曲线通用绘制
    def _paint_curve2d(self, p: QPainter, rect: QRectF, pts, color: QColor, *,
                       window_s: float, vmin: float, vmax: float,
                       threshold: float | None = None, empty_text: str = "") -> None:
        tk = current_tokens()
        draw_aux_panel(p, rect, role="canvas", tokens=tk)
        p.save()
        p.setPen(QPen(rgb(120, 160, 210, 34), 1.0))
        for k in (1, 2):
            yy = rect.top() + rect.height() * k / 3.0
            p.drawLine(QPointF(rect.left() + 4.0, yy), QPointF(rect.right() - 4.0, yy))
        span_v = max(1e-6, float(vmax) - float(vmin))
        if threshold is not None:
            k = max(0.0, min(1.0, (float(threshold) - vmin) / span_v))
            ty = rect.bottom() - 3.0 - k * (rect.height() - 6.0)
            p.setPen(QPen(rgb(250, 198, 96, 160), 1.0, Qt.DashLine))
            p.drawLine(QPointF(rect.left() + 4.0, ty), QPointF(rect.right() - 4.0, ty))
        try:
            now = float(self._ov.get("now") or time.time())
        except (TypeError, ValueError):
            now = time.time()
        t0 = now - float(window_s)
        span = max(1.0, float(window_s))
        good: list[tuple[float, float]] = []
        for item in pts or ():
            try:
                ts, v = float(item[0]), float(item[1])
            except (TypeError, ValueError, IndexError):
                continue
            if ts >= t0 - 1.0:
                good.append((ts, v))
        if not good:
            p.restore()
            draw_text(p, rect, empty_text or "暂无数据", 8.0, rgb(120, 148, 182),
                      families=_FAM, align=Qt.AlignCenter)
            return

        def map_pt(ts: float, v: float) -> QPointF:
            x = rect.left() + 4.0 + (max(t0, min(now, ts)) - t0) / span * (rect.width() - 8.0)
            k = max(0.0, min(1.0, (v - float(vmin)) / span_v))
            y = rect.bottom() - 3.0 - k * (rect.height() - 6.0)
            return QPointF(x, y)

        path = QPainterPath()
        first = map_pt(*good[0])
        path.moveTo(first)
        for ts, v in good[1:]:
            path.lineTo(map_pt(ts, v))
        if len(good) >= 2:
            last = map_pt(*good[-1])
            fill = QPainterPath(path)
            fill.lineTo(QPointF(last.x(), rect.bottom() - 1.0))
            fill.lineTo(QPointF(first.x(), rect.bottom() - 1.0))
            fill.closeSubpath()
            g = QLinearGradient(0.0, rect.top(), 0.0, rect.bottom())
            g.setColorAt(0.0, rgb(color.red(), color.green(), color.blue(), 80))
            g.setColorAt(1.0, rgb(color.red(), color.green(), color.blue(), 4))
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawPath(fill)
            p.setPen(QPen(color, 1.7))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        ex, ey = map_pt(*good[-1]).x(), map_pt(*good[-1]).y()
        glow(p, ex, ey, 7.0, color, 150)
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(244, 252, 255))
        p.drawEllipse(QPointF(ex, ey), 2.1, 2.1)
        p.restore()

    # 面板③ 近 7 天趋势（3D 等轴测柱状图）
    def _paint_trend3d_panel(self, p: QPainter, r: QRectF) -> None:
        acc = rgb(120, 214, 255)
        ov = self._ov
        body = ov.get("body") or {}
        base = float(body.get("avg_bpm") or 0.0)
        days_list: list[dict] = list(ov.get("trend7") or [])
        today_vals = [d.get("avg") for d in days_list if d.get("avg")]
        right = f"今日 {today_vals[-1]:.0f} BPM" if today_vals else "3D · 日均心率"
        self._paint_panel_shell(p, r, acc, "近 7 天趋势", right,
                                rgb(160, 226, 255) if today_vals else rgb(128, 156, 190))
        plot = QRectF(r.x() + 12.0, r.y() + 38.0, r.width() - 24.0, 156.0)

        n = 7
        sx, sy = 32.0, 5.5
        depth_x, depth_y = 11.0, -6.0
        bar_w = 24.0
        x_start = plot.x() + 34.0
        y_last = plot.bottom() - 16.0
        y_first = y_last - sy * (n - 1)
        vals = [d.get("avg") for d in days_list]
        present = [float(v) for v in vals if v]
        if len(days_list) < n:
            days_list = (days_list + [{"day": "", "label": "", "today": False, "avg": None, "samples": 0}] * n)[:n]
            vals = [d.get("avg") for d in days_list]
            present = [float(v) for v in vals if v]

        # 3D 底板
        a0 = QPointF(x_start - 18.0, y_first + 4.0)
        b0 = QPointF(x_start + sx * (n - 1) + 18.0, y_last + 4.0)
        floor = QPolygonF([
            a0, b0,
            QPointF(b0.x() + depth_x + 8.0, b0.y() + depth_y - 2.0),
            QPointF(a0.x() + depth_x + 8.0, a0.y() + depth_y - 2.0),
        ])
        p.save()
        p.setPen(QPen(rgb(120, 180, 240, 46), 1.0))
        p.setBrush(rgb(60, 120, 200, 20))
        p.drawPolygon(floor)
        p.restore()

        if not present:
            draw_text(p, plot, "暂无每日汇总数据 · 采样满 1 分钟后自动生成", 8.4,
                      rgb(124, 152, 186), families=_FAM, align=Qt.AlignCenter)
        else:
            vmax = max(max(present), base if base > 0 else 0.0, 80.0) * 1.06
            vmin = 40.0
            hmax = 92.0

            def raw_h(v: float) -> float:
                return max(0.0, min(1.0, (float(v) - vmin) / max(1e-6, vmax - vmin))) * hmax

            # 个人基准虚线（画在柱子后方）
            if base > 0:
                hb = raw_h(base)
                pts_line = [QPointF(x_start + i * sx, y_first + i * sy - hb) for i in range(n)]
                p.save()
                p.setPen(QPen(rgb(250, 200, 96, 200), 1.2, Qt.DashLine))
                p.drawLine(pts_line[0], pts_line[-1])
                p.setPen(QPen(rgb(250, 200, 96, 200), 1.2))
                p.drawLine(QPointF(plot.right() - 52.0, pts_line[-1].y()),
                           QPointF(plot.right() - 6.0, pts_line[-1].y()))
                p.restore()
                draw_text(p, QRectF(plot.right() - 70.0, pts_line[-1].y() - 15.0, 68.0, 13.0),
                          f"基准 {base:.0f}", 7.0, rgb(250, 206, 116), families=_FAM,
                          align=Qt.AlignRight | Qt.AlignVCenter)

            for i, d in enumerate(days_list):
                v = d.get("avg")
                bx = x_start + i * sx
                by = y_first + i * sy
                today = bool(d.get("today"))
                warm = bool(v is not None and base > 0 and float(v) > base + 5.0)
                if warm:
                    top, front, side = rgb(255, 222, 160), rgb(240, 158, 92), rgb(140, 78, 44)
                else:
                    top, front, side = rgb(150, 208, 255), rgb(70, 136, 224), rgb(32, 68, 138)
                if today:
                    top = blend(top, rgb(224, 250, 255), 0.35)
                    front = blend(front, rgb(86, 224, 255), 0.38)
                    side = blend(side, rgb(42, 124, 186), 0.28)
                fx0, fx1 = bx - bar_w / 2.0, bx + bar_w / 2.0
                if v is None:
                    flat = QPolygonF([
                        QPointF(fx0, by), QPointF(fx1, by),
                        QPointF(fx1 + depth_x, by + depth_y), QPointF(fx0 + depth_x, by + depth_y),
                    ])
                    p.save()
                    p.setPen(QPen(rgb(130, 150, 180, 120), 1.0))
                    p.setBrush(rgb(80, 100, 130, 46))
                    p.drawPolygon(flat)
                    p.restore()
                else:
                    v_f = float(v)
                    h = max(3.0, raw_h(v_f))
                    front_p = QPolygonF([
                        QPointF(fx0, by - h), QPointF(fx1, by - h),
                        QPointF(fx1, by), QPointF(fx0, by),
                    ])
                    side_p = QPolygonF([
                        QPointF(fx1, by - h), QPointF(fx1 + depth_x, by + depth_y - h),
                        QPointF(fx1 + depth_x, by + depth_y), QPointF(fx1, by),
                    ])
                    top_p = QPolygonF([
                        QPointF(fx0, by - h), QPointF(fx1, by - h),
                        QPointF(fx1 + depth_x, by + depth_y - h),
                        QPointF(fx0 + depth_x, by + depth_y - h),
                    ])
                    p.save()
                    if today:
                        glow(p, bx + depth_x / 2.0, by - h / 2.0, 34.0, rgb(86, 224, 255), 46)
                    p.setPen(QPen(rgb(8, 16, 34, 200), 0.8))
                    p.setBrush(front)
                    p.drawPolygon(front_p)
                    p.setBrush(side)
                    p.drawPolygon(side_p)
                    p.setBrush(top)
                    p.drawPolygon(top_p)
                    p.setPen(QPen(rgb(255, 255, 255, 130 if today else 70), 1.0))
                    p.drawLine(top_p[0], top_p[1])
                    p.drawLine(top_p[1], top_p[2])
                    p.restore()
                    draw_text(p, QRectF(bx - 18.0, by - h + depth_y - 15.0, 36.0, 12.0),
                              f"{v_f:.0f}", 7.2,
                              rgb(230, 246, 255) if today else rgb(186, 214, 244),
                              bold=today, families=_FAM, align=Qt.AlignCenter)
                draw_text(p, QRectF(bx - 20.0, by + 7.0, 40.0, 12.0), str(d.get("label") or ""), 7.2,
                          rgb(160, 242, 255) if today else rgb(136, 166, 200), bold=today,
                          families=_FAM, align=Qt.AlignCenter)

        # 图例
        ly = r.y() + 204.0
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(70, 136, 224))
        p.drawRect(QRectF(r.x() + 16.0, ly + 3.0, 7.0, 7.0))
        draw_text(p, QRectF(r.x() + 26.0, ly, 84.0, 13.0), "柱高=日均心率", 7.2, rgb(136, 164, 198),
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        p.setBrush(rgb(240, 158, 92))
        p.drawRect(QRectF(r.x() + 108.0, ly + 3.0, 7.0, 7.0))
        draw_text(p, QRectF(r.x() + 118.0, ly, 84.0, 13.0), "暖色=高于基准", 7.2, rgb(136, 164, 198),
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        p.setPen(QPen(rgb(250, 200, 96, 200), 1.2, Qt.DashLine))
        p.drawLine(QPointF(r.x() + 206.0, ly + 6.5), QPointF(r.x() + 220.0, ly + 6.5))
        draw_text(p, QRectF(r.x() + 224.0, ly, 80.0, 13.0), "个人基准线", 7.2, rgb(136, 164, 198),
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        p.restore()

    # ---- 设置区：列标题 / 卡片 / 说明小卡 / 底栏 --------------------------
    def _paint_sections(self, p: QPainter) -> None:
        for col, (header, _fids) in enumerate(_COLUMNS):
            draw_section_title(p, header, col_x(col), _SECTION_Y, 0.0, 0)
        draw_text(p, QRectF(MW - 384.0, _SECTION_Y + 2.0, 360.0, 16.0),
                  f"共 {len(self._cards)} 项设置 · 修改后点击「保存并关闭」生效", 8.6,
                  rgb(134, 164, 200), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)

    def _paint_cards(self, p: QPainter) -> None:
        tk = current_tokens()
        for card in self._cards:
            accent = _COL_ACCENTS[min(len(_COL_ACCENTS) - 1, int(card.column))]
            r = card.rect
            hot = (self._hot_key.startswith(f"param:{card.fid}:")
                   or (bool(card.action) and self._hot_key == f"act:{card.action}"))
            draw_aux_panel(p, r, role="card", hover=hot, accent=accent, tokens=tk)
            p.save()
            top_line = QRectF(r.x() + 12.0, r.y() + 1.0, min(92.0, r.width() * 0.30), 1.5)
            top_col = QColor(accent)
            top_col.setAlpha(min(190, tk.alpha_for(150 if hot else 88)))
            p.setPen(Qt.NoPen)
            p.setBrush(top_col)
            p.drawRect(top_line)

            tx = r.x() + 12.0
            tw = r.width() - 24.0
            draw_text(p, QRectF(tx, r.y() + 8.0, tw, 19.0), card.title, 10.3, rgb(226, 240, 255),
                      bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            lv = self._live_value(card.fid)
            lv_px = 13.6 if len(lv) <= 12 else (11.6 if len(lv) <= 18 else 10.2)
            draw_text(p, QRectF(tx, r.y() + 27.0, tw, 20.0), lv, lv_px,
                      rgb(160, 242, 255) if self.runtime is not None else rgb(138, 160, 190),
                      bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

            if card.action and card.button_rect is not None:
                paint_neon_button(
                    p, card.button_rect, self._action_label(card.action),
                    primary=(card.action == "game_session" and self._snap_active),
                    hot=self._hot_key == f"act:{card.action}", enabled=True, px=10.2,
                )

            if not card.action and not card.params:
                hint = _PLAIN_HINTS.get(card.fid) or feature_spec(card.fid).summary
                draw_text(p, QRectF(tx, r.y() + _CARD_HEAD + 4.0, tw, 16.0), hint, 8.4,
                          rgb(132, 162, 198), families=_FAM,
                          align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

            for i, sp in enumerate(card.params):
                row, minus_r, value_r, plus_r = task_param_widgets(r, i)
                draw_aux_panel(p, row, role="muted", tokens=tk)
                label_r = QRectF(row.x() + 8.0, row.y(), minus_r.x() - (row.x() + 8.0) - 2.0,
                                 row.height())
                draw_text(p, label_r, sp.label, 8.5, rgb(166, 192, 224), families=_FAM,
                          align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
                paint_neon_button(p, minus_r, "−",
                                  hot=self._hot_key == f"param:{card.fid}:{sp.key}:-", px=9.5)
                paint_neon_button(p, plus_r, "＋",
                                  hot=self._hot_key == f"param:{card.fid}:{sp.key}:+", px=9.0)
                val = self._params.get((card.fid, sp.key), sp.default)
                draw_text(p, value_r, display_param_value(sp, val), 9.2, rgb(212, 244, 255),
                          bold=True, families=_FAM, align=Qt.AlignCenter, elide=True)
            phint = _PARAM_HINTS.get(card.fid)
            if phint and card.params:
                hint_y = r.y() + _CARD_HEAD + len(card.params) * _CARD_ROW_STEP + 4.0
                if hint_y + 15.0 <= r.bottom() - 2.0:
                    draw_text(p, QRectF(tx, hint_y, tw, 15.0), phint, 8.2, rgb(124, 154, 192),
                              families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            p.restore()

    def _paint_legend_card(self, p: QPainter) -> None:
        r = _LEGEND_RECT
        tk = current_tokens()
        draw_aux_panel(p, r, role="card", tokens=tk)
        p.save()
        draw_text(p, QRectF(r.x() + 14.0, r.y() + 9.0, r.width() - 28.0, 18.0), "统计说明", 10.0,
                  rgb(206, 228, 250), bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter)
        for i, line in enumerate(_LEGEND_LINES):
            draw_text(p, QRectF(r.x() + 14.0, r.y() + 33.0 + i * 20.0, r.width() - 26.0, 18.0),
                      line, 7.9, rgb(138, 172, 208), families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        p.restore()

    def _paint_footer(self, p: QPainter) -> None:
        msg = self._status_msg or "参数保存在本地用户数据目录 · 顶部三态切换条即时生效"
        col = rgb(162, 244, 255) if self._status_msg else rgb(128, 158, 194)
        draw_text(p, QRectF(_MARGIN, MH - 62.0, _SAVE_RECT.left() - _MARGIN - 16.0, 20.0), msg, 9.0,
                  col, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        paint_neon_button(p, _SAVE_RECT, SAVE_LABEL, primary=True,
                          hot=self._hot_key == "save", px=10.2)
        paint_neon_button(p, _FOOTER_CLOSE_RECT, "关闭",
                          hot=self._hot_key == "footer_close", px=10.5)