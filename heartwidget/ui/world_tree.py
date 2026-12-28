"""监测面板的展示模式与「世界树模式」绘制。

两种模式：
  · 简洁模式（simple）：两列卡片网格，默认模式，保持原有交互；
  · 世界树模式（world_tree）：微光生态 / 赛博玻璃态的夜星之树——
    极暗星空蓝背景，贝塞尔细线勾勒的半透明冷灰蓝枝干（伴一缕暖金细线），
    树冠不画满叶子，而用半透明渐变光晕与漂浮微光粒子勾出轮廓，虚实结合；
    主干中心是发光露珠晶核，六个枝头花苞对应六组分类功能：
      - 未激活的花苞含苞待放、半透明灰白；
      - 已激活的花苞饱满发光、轻轻呼吸起伏；
    悬停时花苞放大发光，从树根到该节点的整条枝干流过一道高光能量线，其余枝干压暗；
    点击时花苞舒展绽放、扩散涟漪并释放向上飘散的光点；
    无人操作时整树缓慢呼吸摇曳，偶尔有数据粒子像萤火虫一样沿枝干从根部爬到枝头闪烁消失。

模式选择保存在 用户数据/monitor_panel.json，重启后沿用上次选择的模式。
"""

from __future__ import annotations

import json
import math
import random
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient,
)

from ..config.world_tree import WORLD_TREE_STYLES, WorldTreeConfig, style_spec
from ..features.catalog import LISTED_FEATURES, bundle_members, feature_spec
from .painters.primitives import chamfer_path, draw_text, glow, rgb

# ======================================================================
# 模式与持久化
# ======================================================================
MODE_SIMPLE = "simple"
MODE_WORLD_TREE = "world_tree"
MODE_LABELS = {MODE_SIMPLE: "简洁模式", MODE_WORLD_TREE: "世界树模式"}
MODE_ORDER = (MODE_SIMPLE, MODE_WORLD_TREE)


class PanelModeStore:
    """监测面板展示模式持久化（用户数据/monitor_panel.json，损坏时安全回退简洁模式）。"""

    def __init__(self, path: str | Path | None = None, default: str = MODE_SIMPLE) -> None:
        self.path = Path(path) if path is not None else None
        self.mode = default if default in MODE_LABELS else MODE_SIMPLE
        self.load()

    def load(self) -> None:
        if self.path is None:
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return
        mode = raw.get("mode") if isinstance(raw, dict) else None
        if mode in MODE_LABELS:
            self.mode = str(mode)

    def save(self) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp.write_text(json.dumps({"mode": self.mode}, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def set_mode(self, mode: str) -> str:
        self.mode = mode if mode in MODE_LABELS else MODE_SIMPLE
        self.save()
        return self.mode


# ======================================================================
# 世界树分类（功能按相近程度归到 6 个枝头节点）
# ======================================================================
@dataclass(frozen=True)
class WorldCategory:
    key: str
    title: str
    hint: str
    fids: tuple[int, ...]
    accent: tuple[int, int, int] = (150, 232, 255)


WORLD_CATEGORIES: tuple[WorldCategory, ...] = (
    WorldCategory("hrv", "呼吸与 HRV", "HRV · 呼吸 · 神经", (7,)),
    WorldCategory("work", "任务模式", "专注 · 单局 · 状态 · 统计", (12,)),
    WorldCategory("data", "数据看板", "SQLite 本地存储", (28,)),
    WorldCategory("health", "健康提醒", "久坐 · 呼吸引导", (32, 33)),
    WorldCategory("smart", "智能与动效", "动态识别", (36,)),
    WorldCategory("special", "特色模式", "惊吓 · 人类 · 教主 · 反击", (34, 37, 38, 35), (222, 166, 255)),
)
WORLD_CATEGORIES_BY_KEY = {c.key: c for c in WORLD_CATEGORIES}

# ======================================================================
# 几何：面板内的枝头节点 / 分类浮层
# ======================================================================
NODE_W = 116.0
NODE_H = 34.0
NODE_RECTS: dict[str, QRectF] = {
    "special": QRectF(202.0, 66.0, NODE_W, NODE_H),
    "hrv": QRectF(38.0, 136.0, NODE_W, NODE_H),
    "work": QRectF(38.0, 218.0, NODE_W, NODE_H),
    "data": QRectF(366.0, 218.0, NODE_W, NODE_H),
    "health": QRectF(38.0, 300.0, NODE_W, NODE_H),
    "smart": QRectF(366.0, 300.0, NODE_W, NODE_H),
}

OVERLAY_RECT = QRectF(34.0, 66.0, 452.0, 490.0)
OVERLAY_BACK_RECT = QRectF(394.0, 78.0, 74.0, 26.0)

# 世界树树干中央的银蓝发光核心圆球：命中区域（快速连点 5 次打开独立的「世界树核心」窗口）
WORLD_CORE_CENTER = QPointF(260.0, 452.0)
WORLD_CORE_RADIUS = 28.0
OVERLAY_ROW_X = 50.0
OVERLAY_ROW_Y0 = 148.0
OVERLAY_ROW_W = 420.0
OVERLAY_ROW_H = 56.0
OVERLAY_ROW_GAP = 7.0
OVERLAY_ROW_STEP = OVERLAY_ROW_H + OVERLAY_ROW_GAP
OVERLAY_BUNDLE_SUB_Y0 = OVERLAY_ROW_Y0 + OVERLAY_ROW_STEP + 8.0   # 219
OVERLAY_BUNDLE_SUB_H = 40.0
OVERLAY_BUNDLE_SUB_STEP = 46.0
OVERLAY_BUNDLE_SUB_W = OVERLAY_ROW_W
# 子功能明细超过 4 项（「任务模式」整合 9 项子功能）时改为双列，避免超出浮层卡片底部
OVERLAY_SUB_COL1_MAX = 4
OVERLAY_SUB_COL_GAP = 12.0
# 整合模块浮层内「包含功能」明细区：点击任意位置等同点击第 0 行进入整合窗口
OVERLAY_BUNDLE_AREA = QRectF(OVERLAY_ROW_X, OVERLAY_BUNDLE_SUB_Y0, OVERLAY_BUNDLE_SUB_W,
                             OVERLAY_BUNDLE_SUB_H + 4 * OVERLAY_BUNDLE_SUB_STEP)
FOOTER_HINT_RECT = QRectF(132.0, 566.0, 256.0, 22.0)


def node_at(pos: QPointF) -> str:
    """返回命中的枝头节点 key；未命中返回空字符串。"""
    for key, r in NODE_RECTS.items():
        if r.contains(pos):
            return key
    return ""


def core_at(pos: QPointF) -> bool:
    """是否点中树干中央的发光核心圆球。"""
    dx = float(pos.x()) - WORLD_CORE_CENTER.x()
    dy = float(pos.y()) - WORLD_CORE_CENTER.y()
    return dx * dx + dy * dy <= WORLD_CORE_RADIUS * WORLD_CORE_RADIUS


def overlay_row_rect(index: int) -> QRectF:
    return QRectF(OVERLAY_ROW_X, OVERLAY_ROW_Y0 + index * OVERLAY_ROW_STEP, OVERLAY_ROW_W, OVERLAY_ROW_H)


def overlay_row_at(pos: QPointF, count: int) -> int:
    if not OVERLAY_RECT.contains(pos):
        return -1
    for i in range(count):
        if overlay_row_rect(i).contains(pos):
            return i
    return -1


def world_all_fids() -> tuple[int, ...]:
    out: list[int] = []
    for c in WORLD_CATEGORIES:
        out.extend(c.fids)
    return tuple(out)


def _bundle_sub_cols(subs: int) -> int:
    """子功能明细列数：4 项以内单列，超过则双列。"""
    return 2 if subs > OVERLAY_SUB_COL1_MAX else 1


def _bundle_sub_slots(subs: int) -> list[tuple[int, int]]:
    """子功能明细的 (列, 行) 槽位：单列自上而下；双列时左列放前一半（专注设置）、右列放后一半（对战设置）。"""
    if subs <= 0:
        return []
    if subs <= OVERLAY_SUB_COL1_MAX:
        return [(0, i) for i in range(subs)]
    rows = math.ceil(subs / 2)
    first = subs - rows
    return [(0, i) if i < first else (1, i - first) for i in range(subs)]


def bundle_subrows_rect(category: WorldCategory) -> QRectF:
    """整合模块浮层中「包含功能」明细区的命中矩形；非整合分类返回空矩形。"""
    if len(category.fids) != 1:
        return QRectF()
    members = bundle_members(category.fids[0])
    slots = _bundle_sub_slots(max(0, len(members) - 1))
    if not slots:
        return QRectF()
    rows = max(r for _, r in slots) + 1
    return QRectF(OVERLAY_ROW_X, OVERLAY_BUNDLE_SUB_Y0, OVERLAY_BUNDLE_SUB_W,
                  OVERLAY_BUNDLE_SUB_H + (rows - 1) * OVERLAY_BUNDLE_SUB_STEP)


# ======================================================================
# 绘制辅助
# ======================================================================
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_FAM_EN = ["Chakra Petch", "Bahnschrift", "Microsoft YaHei UI"]


def _c(r: int, g: int, b: int, a: int = 255) -> QColor:
    return QColor(int(r), int(g), int(b), int(a))


def _with_alpha(col, a: int) -> QColor:
    if isinstance(col, (tuple, list)) and len(col) >= 3:
        base_a = int(col[3]) if len(col) > 3 else 255
        c = _c(int(col[0]), int(col[1]), int(col[2]), base_a)
    else:
        c = QColor(col)
    c.setAlpha(max(0, min(255, int(a))))
    return c


def _mix_col(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, float(t)))
    return _c(
        int(round(a.red() + (b.red() - a.red()) * t)),
        int(round(a.green() + (b.green() - a.green()) * t)),
        int(round(a.blue() + (b.blue() - a.blue()) * t)),
    )


def _node_accent(cat: WorldCategory, spec) -> QColor:
    """枝头花苞强调色：银白 / 冰蓝保留分类本色（冰蓝 / 淡紫），暗金与猩红随树体主色统一。"""
    base = _c(*cat.accent)
    style_key = getattr(spec, "key", "silver")
    if style_key in ("silver", "ice"):
        return base
    a = _c(*spec.accent)
    return _mix_col(base, a, 0.74)


def _cubic(p0, p1, p2, p3, n: int = 30) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(n + 1):
        t = i / float(n)
        u = 1.0 - t
        x = u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0]
        y = u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1]
        pts.append((float(x), float(y)))
    return pts


def _join(*curves: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for i, pts in enumerate(curves):
        out.extend(pts if i == 0 else pts[1:])
    return out


def _path_from_pts(pts: list[tuple[float, float]]) -> QPainterPath:
    path = QPainterPath()
    if not pts:
        return path
    path.moveTo(*pts[0])
    for pt in pts[1:]:
        path.lineTo(*pt)
    return path


def _normals(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    n = len(pts)
    out: list[tuple[float, float]] = []
    for i in range(n):
        if i == 0:
            dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        elif i == n - 1:
            dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        else:
            dx, dy = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]
        ln = math.hypot(dx, dy) or 1.0
        out.append((-dy / ln, dx / ln))
    return out


def _ribbon_path(pts: list[tuple[float, float]], w0: float, w1: float) -> QPainterPath:
    n = len(pts)
    if n < 2:
        return QPainterPath()
    nrm = _normals(pts)
    left: list[tuple[float, float]] = []
    right: list[tuple[float, float]] = []
    for i, (x, y) in enumerate(pts):
        t = i / float(n - 1)
        w = w0 + (w1 - w0) * t
        # 轻微粗细起伏，避免像尺子画出来的等宽管
        w *= 0.94 + 0.08 * math.sin(t * math.pi * 3.0 + 0.7)
        nx, ny = nrm[i]
        hx, hy = nx * w * 0.5, ny * w * 0.5
        left.append((x + hx, y + hy))
        right.append((x - hx, y - hy))
    path = QPainterPath()
    path.moveTo(*left[0])
    for pt in left[1:]:
        path.lineTo(*pt)
    for pt in reversed(right):
        path.lineTo(*pt)
    path.closeSubpath()
    return path


def _offset_pts(pts: list[tuple[float, float]], w0: float, w1: float, frac: float) -> list[tuple[float, float]]:
    nrm = _normals(pts)
    n = len(pts)
    out: list[tuple[float, float]] = []
    for i, (x, y) in enumerate(pts):
        t = i / float(max(1, n - 1))
        w = w0 + (w1 - w0) * t
        nx, ny = nrm[i]
        out.append((x + nx * w * frac, y + ny * w * frac))
    return out


def _offset_pts_var(pts: list[tuple[float, float]], widths: list[float], frac: float) -> list[tuple[float, float]]:
    """按每个采样点的局部宽度做法向偏移（与 _ribbon_path_var 的粗细变化一致）。"""
    nrm = _normals(pts)
    out: list[tuple[float, float]] = []
    for i, (x, y) in enumerate(pts):
        w = widths[i] if i < len(widths) else widths[-1]
        nx, ny = nrm[i]
        out.append((x + nx * w * frac, y + ny * w * frac))
    return out


def _stroke_polyline(p: QPainter, pts: list[tuple[float, float]], color: QColor, width: float,
                     cap=Qt.RoundCap) -> None:
    if len(pts) < 2:
        return
    path = _path_from_pts(pts)
    pen = QPen(color, width)
    pen.setCapStyle(cap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)


def _leaf_path(length: float, width: float) -> QPainterPath:
    path = QPainterPath()
    hl, hw = length * 0.5, width * 0.5
    path.moveTo(-hl, 0.0)
    path.cubicTo(-hl * 0.35, -hw * 1.25, hl * 0.45, -hw * 1.05, hl, 0.0)
    path.cubicTo(hl * 0.45, hw * 1.05, -hl * 0.35, hw * 1.25, -hl, 0.0)
    path.closeSubpath()
    return path


def _draw_leaf(p: QPainter, x: float, y: float, angle_deg: float, length: float, width: float,
               color: QColor, vein: QColor | None = None, outline: QColor | None = None) -> None:
    p.save()
    p.translate(x, y)
    p.rotate(angle_deg)
    path = _leaf_path(length, width)
    if outline is not None:
        p.setPen(QPen(outline, 0.8))
    else:
        p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawPath(path)
    if vein is not None:
        p.setPen(QPen(vein, 0.7))
        p.drawLine(QPointF(-length * 0.36, 0.0), QPointF(length * 0.38, 0.0))
    p.restore()


def _draw_glass_leaf(p: QPainter, x: float, y: float, angle_deg: float, length: float, width: float,
                     fill: QColor, edge: QColor | None = None, vein: QColor | None = None) -> None:
    """玻璃叶片：半透明渐变填充 + 细轮廓 + 细叶脉，轻而透，不抢枝干。"""
    p.save()
    p.translate(x, y)
    p.rotate(angle_deg)
    path = _leaf_path(length, width)
    g = QLinearGradient(-length * 0.5, 0.0, length * 0.5, 0.0)
    g.setColorAt(0.0, _with_alpha(fill, max(0, fill.alpha() // 3)))
    g.setColorAt(0.6, fill)
    g.setColorAt(1.0, _with_alpha(fill, max(0, int(fill.alpha() * 0.6))))
    if edge is not None:
        p.setPen(QPen(edge, 0.7))
    else:
        p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawPath(path)
    if vein is not None:
        p.setPen(QPen(vein, 0.55))
        p.drawLine(QPointF(-length * 0.36, 0.0), QPointF(length * 0.4, 0.0))
    p.restore()


# ======================================================================
# 世界树骨架：主干 / 树根 / 主枝 / 细枝（贝塞尔曲线，同时用于静态绘制和悬停高亮）
# ======================================================================
# 树干中心线：底部 → 主干顶梢（固定层，不随枝冠摆动）。
# 多段三次贝塞尔 S 型微弯：底部略偏右 → 中段左摆回旋 → 上段再略右 → 顶端收细成主梢，
# 中段恰好穿过露珠晶核 WORLD_CORE_CENTER(260,452)；各主枝从这条主干的不同高度错落分出。
_TRUNK_SEGMENTS: tuple[tuple[tuple[float, float], ...], ...] = (
    ((258.0, 548.0), (240.0, 516.0), (282.0, 486.0), (260.0, 452.0)),
    ((260.0, 452.0), (236.0, 428.0), (268.0, 398.0), (252.0, 366.0)),
    ((252.0, 366.0), (238.0, 346.0), (250.0, 324.0), (244.0, 300.0)),
    ((244.0, 300.0), (240.0, 280.0), (238.0, 260.0), (238.0, 238.0)),
    ((238.0, 238.0), (238.0, 220.0), (234.0, 204.0), (236.0, 188.0)),
)
_TRUNK_SEG_STEPS = (18, 18, 16, 12, 10)


def _trunk_curve() -> list[tuple[float, float]]:
    return _join(*[_cubic(*seg, steps) for seg, steps in zip(_TRUNK_SEGMENTS, _TRUNK_SEG_STEPS)])


# 主干中心线采样点（底部 → 顶梢），主枝分叉点直接落在这些采样点上保证衔接无缝
_TRUNK_CENTER_PTS = _trunk_curve()


def _trunk_width(t: float) -> float:
    """主干局部粗细：根部最粗，向上沿曲线自然收细到纤细主梢。"""
    t = max(0.0, min(1.0, float(t)))
    return 30.0 * ((1.0 - t) ** 1.25) + 2.0


def _trunk_widths(n: int) -> list[float]:
    denom = float(max(1, n - 1))
    return [_trunk_width(i / denom) for i in range(n)]


def _ribbon_path_var(pts: list[tuple[float, float]], widths: list[float]) -> QPainterPath:
    """按每个采样点各自的宽度铺一条渐变粗细的带状路径（用于收细的主干 / 玻璃藤线）。"""
    n = len(pts)
    if n < 2:
        return QPainterPath()
    nrm = _normals(pts)
    left: list[tuple[float, float]] = []
    right: list[tuple[float, float]] = []
    for i, (x, y) in enumerate(pts):
        w = widths[i] if i < len(widths) else widths[-1]
        nx, ny = nrm[i]
        hx, hy = nx * w * 0.5, ny * w * 0.5
        left.append((x + hx, y + hy))
        right.append((x - hx, y - hy))
    path = QPainterPath()
    path.moveTo(*left[0])
    for pt in left[1:]:
        path.lineTo(*pt)
    for pt in reversed(right):
        path.lineTo(*pt)
    path.closeSubpath()
    return path


# 六条主枝：主干上错落的六个分叉点（主干采样点下标）+ 两段连续三次贝塞尔
# (c1, c2, 中继点, c4, 枝头花苞)。第二段的起始控制点由中继点切线自动延展，保证衔接平滑。
# 分叉高度自下而上：health → smart → work → data → hrv → special，左右错落、不对称。
_BRANCH_SPECS: dict[str, tuple[int, tuple[float, float], tuple[float, float],
                                tuple[float, float], tuple[float, float], tuple[float, float]]] = {
    "health": (22, (205.0, 462.0), (182.0, 436.0), (150.0, 404.0), (100.0, 356.0), (56.0, 317.0)),
    "smart": (30, (310.0, 436.0), (346.0, 420.0), (382.0, 394.0), (438.0, 364.0), (464.0, 317.0)),
    "work": (38, (202.0, 398.0), (168.0, 372.0), (130.0, 340.0), (92.0, 306.0), (56.0, 235.0)),
    "data": (46, (300.0, 370.0), (334.0, 344.0), (364.0, 318.0), (418.0, 274.0), (464.0, 235.0)),
    "hrv": (53, (202.0, 330.0), (170.0, 300.0), (140.0, 262.0), (104.0, 214.0), (56.0, 153.0)),
    "special": (61, (236.0, 242.0), (256.0, 212.0), (270.0, 178.0), (268.0, 124.0), (220.0, 83.0)),
}


def _branch_paths() -> dict[str, list[tuple[float, float]]]:
    out: dict[str, list[tuple[float, float]]] = {}
    last = len(_TRUNK_CENTER_PTS) - 1
    for key, (jidx, c1, c2, mid, c4, end) in _BRANCH_SPECS.items():
        start = _TRUNK_CENTER_PTS[max(0, min(last, jidx))]
        c3 = (mid[0] + (mid[0] - c2[0]) * 0.85, mid[1] + (mid[1] - c2[1]) * 0.85)
        out[key] = _join(_cubic(start, c1, c2, mid, 20), _cubic(mid, c3, c4, end, 20))
    return out


def _branch_widths() -> dict[str, tuple[float, float]]:
    return {
        "hrv": (5.4, 1.8), "work": (5.8, 1.9), "health": (5.8, 1.8),
        "data": (5.6, 1.9), "smart": (5.8, 1.8),
        "special": (6.0, 1.9),
    }


def node_bud_pos(key: str) -> tuple[float, float]:
    """枝头花苞（露珠晶核）中心：左列 / 顶部节点花苞靠外，右列节点花苞靠外，文字朝树心一侧排布。"""
    r = NODE_RECTS[key]
    cy = r.center().y()
    if key in ("data", "smart"):
        return (r.right() - 18.0, cy)
    return (r.x() + 18.0, cy)


def _tangent_deg(pts: list[tuple[float, float]], idx: int) -> float:
    a = pts[max(0, idx - 2)]
    b = pts[min(len(pts) - 1, idx + 2)]
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


def _curved_twig(p0: tuple[float, float], p3: tuple[float, float], ang0: float, ang3: float,
                 n: int = 16, k: float = 0.42) -> list[tuple[float, float]]:
    """从起点出发、按两端切线方向弯曲的一段细枝（三次贝塞尔）。"""
    d = math.hypot(p3[0] - p0[0], p3[1] - p0[1])
    c1 = (p0[0] + math.cos(math.radians(ang0)) * d * k, p0[1] + math.sin(math.radians(ang0)) * d * k)
    c2 = (p3[0] - math.cos(math.radians(ang3)) * d * k, p3[1] - math.sin(math.radians(ang3)) * d * k)
    return _cubic(p0, c1, c2, p3, n)


# 装饰细枝：直接「长」在各自主枝的不同位置（主枝 key、沿枝比例、偏转角、长度、两端切线偏角、根粗细、梢粗细），
# 每条细枝再在中段自然分叉出一条更细的三级小枝；主梢上也有几缕向上舒展的枝芽。
_TWIG_SPECS = (
    # health / smart 两条低垂主枝上的上扬细枝
    ("health", 0.40, -52.0, 66.0, 12.0, -22.0, 2.8, 0.9),
    ("health", 0.66, -36.0, 52.0, 8.0, -18.0, 2.4, 0.8),
    ("smart", 0.38, -50.0, 62.0, 10.0, -22.0, 2.8, 0.9),
    ("smart", 0.52, -44.0, 54.0, 8.0, -20.0, 2.4, 0.8),
    ("smart", 0.64, -38.0, 50.0, 6.0, -16.0, 2.4, 0.8),
    ("smart", 0.82, 22.0, 32.0, 4.0, 20.0, 2.0, 0.7),
    # work / data 中段主枝上的向上舒展细枝
    ("work", 0.16, -34.0, 46.0, 6.0, -18.0, 2.2, 0.7),
    ("work", 0.32, -46.0, 68.0, 10.0, -24.0, 2.8, 0.9),
    ("work", 0.56, -42.0, 58.0, 8.0, -18.0, 2.6, 0.8),
    ("work", 0.80, 24.0, 34.0, 4.0, 22.0, 2.0, 0.7),
    ("data", 0.16, -34.0, 44.0, 6.0, -18.0, 2.2, 0.7),
    ("data", 0.34, -50.0, 66.0, 10.0, -22.0, 2.8, 0.9),
    ("data", 0.58, -46.0, 56.0, 8.0, -18.0, 2.6, 0.8),
    ("data", 0.80, 28.0, 36.0, 4.0, 24.0, 2.0, 0.7),
    # hrv 左上主枝
    ("hrv", 0.34, 38.0, 60.0, -8.0, 22.0, 2.6, 0.8),
    ("hrv", 0.56, -42.0, 56.0, 8.0, -18.0, 2.6, 0.8),
    ("hrv", 0.78, -32.0, 42.0, 4.0, -16.0, 2.2, 0.7),
    # special 顶部主枝向两侧分出的树冠梢
    ("special", 0.30, -42.0, 58.0, 10.0, -22.0, 2.6, 0.8),
    ("special", 0.50, 44.0, 68.0, 8.0, 24.0, 2.8, 0.9),
    ("special", 0.72, 32.0, 46.0, 4.0, 18.0, 2.2, 0.7),
)
# 主梢上的枝芽：(主干采样点下标, 偏转角, 长度)
_LEADER_TWIG_SPECS = (
    (64, -72.0, 52.0),
    (68, 34.0, 56.0),
    (73, -48.0, 44.0),
)


def _twig_specs() -> list[tuple[list[tuple[float, float]], float, float]]:
    """由主枝几何程序化生成的二级 / 三级细枝（含分叉），返回 (路径点, 根粗细, 梢粗细)。"""
    branches = _branch_paths()
    out: list[tuple[list[tuple[float, float]], float, float]] = []
    for bkey, frac, turn, length, a0, a3, w0, w1 in _TWIG_SPECS:
        pts = branches[bkey]
        idx = max(2, min(len(pts) - 3, int(round(frac * (len(pts) - 1)))))
        start = pts[idx]
        th = _tangent_deg(pts, idx)
        end = (start[0] + math.cos(math.radians(th + turn)) * length,
               start[1] + math.sin(math.radians(th + turn)) * length)
        tp = _curved_twig(start, end, th + a0, th + turn + a3, 16)
        out.append((tp, w0, w1))
        # 二级细枝中段再自然分叉出一条更细的三级小枝
        fidx = int(len(tp) * 0.55)
        fs = tp[fidx]
        fth = _tangent_deg(tp, fidx)
        fsign = 1.0 if math.sin(math.radians(th + turn)) < 0.0 else -1.0
        flen = length * 0.52
        fend = (fs[0] + math.cos(math.radians(fth - fsign * 36.0)) * flen,
                fs[1] + math.sin(math.radians(fth - fsign * 36.0)) * flen)
        if not (40.0 < fend[0] < 480.0 and 60.0 < fend[1] < 380.0):
            fend = (fs[0] + math.cos(math.radians(fth + fsign * 36.0)) * flen,
                    fs[1] + math.sin(math.radians(fth + fsign * 36.0)) * flen)
        fork_ang = math.degrees(math.atan2(fend[1] - fs[1], fend[0] - fs[0]))
        fp = _curved_twig(fs, fend, fth + 6.0, fork_ang - 4.0, 12, 0.36)
        out.append((fp, w0 * 0.62, 0.6))
    for idx, turn, length in _LEADER_TWIG_SPECS:
        idx = max(2, min(len(_TRUNK_CENTER_PTS) - 3, int(idx)))
        start = _TRUNK_CENTER_PTS[idx]
        th = _tangent_deg(_TRUNK_CENTER_PTS, idx)
        end = (start[0] + math.cos(math.radians(th + turn)) * length,
               start[1] + math.sin(math.radians(th + turn)) * length)
        tp = _curved_twig(start, end, th + turn * 0.4, th + turn - 8.0, 14, 0.42)
        out.append((tp, 2.4, 0.7))
    return out


# 树冠光晕团（相对 520×600 面板坐标）：用柔和的渐变光团勾出树冠轮廓，不画满叶片。
# 左侧高挑（hrv 长枝）、顶部居中偏右、右下次之，刻意不对称；最左光晕左缘远离面板角落。
_CANOPY_BLOBS = (
    (248, 112, 42), (292, 132, 32), (204, 132, 30), (222, 104, 24),
    (258, 168, 34), (214, 174, 28), (302, 172, 30), (336, 122, 24),
    (120, 182, 28), (156, 158, 24),
    (94, 226, 26), (132, 222, 28),
    (112, 292, 24), (150, 268, 24),
    (396, 190, 28), (358, 226, 28), (428, 244, 24),
    (390, 276, 26), (300, 262, 26),
    (164, 306, 22), (110, 342, 22),
    (382, 330, 22), (330, 332, 22),
    (144, 376, 22), (360, 366, 20),
)

# 枝头花苞下方的短标签（浮层里有完整说明，树上保持极简一眼可读）
_NODE_HINTS = {
    "hrv": "HRV 呼吸",
    "work": "专注/统计",
    "data": "SQLite",
    "health": "久坐/呼吸",
    "smart": "动态识别",
    "special": "特色玩法",
}

# 枝干/树冠摆动的固定支点：位于主干上部各主枝分叉点之间，主干本身完全固定不参与任何变换
_TREE_CROWN_PIVOT = QPointF(250.0, 335.0)


class WorldTreeRenderer:
    """世界树场景：分层静态底图（背景 / 后树冠 / 固定主干 / 枝干 / 前树冠）+ 3D 景深动态。

    视觉语言：微光生态 · 赛博玻璃态。
      · 背景：极暗星空蓝，星点 + 树冠后的冷调星云微光；
      · 树体：贝塞尔细线勾勒的半透明冷灰蓝枝干（伴缕暖金细线），树冠由渐变光晕与漂浮微光粒子勾出；
      · 节点：枝头花苞 / 露珠晶核（未激活含苞灰白，已激活饱满发光呼吸）；
      · 联动：悬停高亮整条路径并压暗无关枝干，点击绽放 + 涟漪 + 上飘光点；空闲时整树缓慢呼吸摇曳，
        偶尔有萤火虫般的数据光点沿枝干从根部爬到枝头闪烁消失。

    空间层次（由远到近）：背景远景（反向视差）→ 后层树冠（轻微视差）→ 固定主干（零位移锚点）
    → 摆动的枝干与前层树冠 → 近景粒子 / 光斑。树体样式只重映射树体材质色阶，背景保持原样不加滤镜。
    """

    _MAX_PARTICLES = 72
    _MAX_BOKEH = 10

    def __init__(self) -> None:
        self._static_cache: dict[tuple[int, int, float, str], QPixmap] = {}
        self._base_layer_cache: dict[tuple[int, int, float], tuple[QPixmap, ...]] = {}
        self._style_layer_cache: dict[tuple[int, int, float, str], tuple[QPixmap, ...]] = {}
        self._glow_sprites: dict[tuple[int, int, int], QPixmap] = {}
        self._particles = self._make_particles()
        self._bokeh = self._make_bokeh()
        self._shimmer_clusters = self._make_shimmer_clusters()
        self._branches = _branch_paths()
        self._branch_w = _branch_widths()
        self._twigs = _twig_specs()
        self._trunk_center = list(_TRUNK_CENTER_PTS)
        self._trunk_widths = _trunk_widths(len(self._trunk_center))
        self._trunk_path = _path_from_pts(self._trunk_center)
        self._branch_path_objs: dict[str, QPainterPath] = {
            key: _path_from_pts(pts) for key, pts in self._branches.items()
        }
        self._flow_paths: dict[str, tuple[QPainterPath, QPainterPath, float]] = {}
        for key, pts in self._branches.items():
            root_pts = self._root_flow_pts(key)
            root_path = _path_from_pts(root_pts)
            branch_path = _path_from_pts(pts)
            lr = max(1e-3, float(root_path.length()))
            lb = max(1e-3, float(branch_path.length()))
            self._flow_paths[key] = (root_path, branch_path, lr / (lr + lb))
        self._falling_leaves = self._make_falling_leaves()
        self._near_leaves = self._make_near_leaves()
        self._fireflies = self._make_fireflies()
        self._motes = self._make_click_motes()
        # 点击反馈：记录被点击的节点（分类 key 或 "__core__"）与时刻（真实秒）
        self._click_key = ""
        self._click_at = -1e9

    # ------------------------------------------------------------------
    # 点击反馈入口（由 SparkWindow 调用）
    # ------------------------------------------------------------------
    def note_click(self, key: str) -> None:
        """记录一次节点 / 核心点击：驱动花苞绽放、涟漪与上飘光点动画。"""
        self._click_key = str(key or "")
        self._click_at = time.monotonic()

    def _click_state(self, speed: float) -> tuple[str, float]:
        key = self._click_key
        if not key:
            return "", -1.0
        age = (time.monotonic() - self._click_at) * max(0.25, float(speed))
        if age < 0.0 or age > 1.35:
            return "", -1.0
        return key, age

    # ------------------------------------------------------------------
    # 静态底图 / 分层与树体材质重映射（全部缓存，展开动画不会每帧重画）
    # ------------------------------------------------------------------
    def _new_pixmap(self, width: int, height: int, dpr: float) -> QPixmap:
        pm = QPixmap(int(round(width * dpr)), int(round(height * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        return pm

    def _render_layer(self, width: int, height: int, dpr: float, painter_fn) -> QPixmap:
        pm = self._new_pixmap(width, height, dpr)
        p = QPainter(pm)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True)
        painter_fn(p)
        p.end()
        return pm

    def _layer_pixmaps(self, width: int, height: int, dpr: float) -> tuple[QPixmap, ...]:
        """返回 5 张基础图层：背景、后树冠、固定主干、枝干、前树冠（首次渲染后缓存）。

        拆层目的：
          · 主干/树根/晶核固定在主干层，任何动态都不做变换；
          · 枝干、后树冠、前树冠可绕分叉支点摆动；
          · 样式染色时树冠与木质部分分别按各自材质色阶重映射，背景不参与；
          · 5 层用同一 rng 序列连续生成，保证拆层后与整树渲染完全一致。
        """
        key = (int(width), int(height), dpr)
        cached = self._base_layer_cache.get(key)
        if cached is not None:
            return cached
        back = self._render_layer(width, height, dpr, lambda p: self._paint_back_layer(p, width, height))
        rng = random.Random(20261220)
        canopy_back = self._render_layer(width, height, dpr, lambda p: self._paint_canopy(p, rng, front=False))
        trunk = self._render_layer(width, height, dpr,
                                   lambda p: self._paint_trunk_layer(p, width, height))
        branches = self._render_layer(width, height, dpr,
                                      lambda p: self._paint_branches_layer(p, width, height))
        canopy_front = self._render_layer(width, height, dpr,
                                          lambda p: self._paint_canopy_front_layer(p, rng))
        layers = (back, canopy_back, trunk, branches, canopy_front)
        if len(self._base_layer_cache) >= 3:
            self._base_layer_cache.clear()
        self._base_layer_cache[key] = layers
        return layers

    def _style_tree_layer(self, src: QPixmap, stops, width: int, height: int, dpr: float) -> QPixmap:
        """把单个树体图层按亮度映射到样式材质色阶（只改变树，不处理背景）。"""
        if not stops:
            return src
        import numpy as np
        from PySide6.QtGui import QImage

        img = src.toImage().convertToFormat(QImage.Format_RGBA8888)
        iw, ih = img.width(), img.height()
        bpl = img.bytesPerLine()
        raw = np.frombuffer(img.constBits(), dtype=np.uint8, count=ih * bpl)
        arr = raw.reshape(ih, bpl)[:, :iw * 4].reshape(ih, iw, 4).copy()
        rgb = arr[..., :3].astype(np.float32)
        lum = (rgb[..., 0] * 0.2126 + rgb[..., 1] * 0.7152 + rgb[..., 2] * 0.0722) / 255.0
        xs = np.array([s[0] for s in stops], dtype=np.float32)
        for ch in range(3):
            chan = np.array([s[1][ch] for s in stops], dtype=np.float32)
            arr[..., ch] = np.clip(np.interp(lum, xs, chan), 0.0, 255.0).astype(np.uint8)
        out = QImage(arr.data, iw, ih, iw * 4, QImage.Format_RGBA8888).copy()
        pm = QPixmap.fromImage(out)
        pm.setDevicePixelRatio(dpr)
        return pm

    def _styled_layers(self, width: int, height: int, dpr: float,
                       style_key: str = "silver") -> tuple[QPixmap, ...]:
        style_key = style_key if style_key in WORLD_TREE_STYLES else "silver"
        key = (int(width), int(height), dpr, style_key)
        cached = self._style_layer_cache.get(key)
        if cached is not None:
            return cached
        base = self._layer_pixmaps(width, height, dpr)
        if style_key == "silver":
            result = base
        else:
            spec = style_spec(style_key)
            back, canopy_back, trunk, branches, canopy_front = base
            result = (
                back,  # 背景保持原样，不随树体样式加滤镜
                self._style_tree_layer(canopy_back, spec.canopy_stops, width, height, dpr),
                self._style_tree_layer(trunk, spec.wood_stops, width, height, dpr),
                self._style_tree_layer(branches, spec.wood_stops, width, height, dpr),
                self._style_tree_layer(canopy_front, spec.canopy_stops, width, height, dpr),
            )
        if len(self._style_layer_cache) >= 8:
            self._style_layer_cache.clear()
        self._style_layer_cache[key] = result
        return result

    def static_pixmap(self, width: int, height: int, dpr: float = 1.0,
                      style: str = "silver") -> QPixmap:
        """完整静态合成图（指定样式，按尺寸/DPR 缓存；兼容旧调用与测试）。"""
        dpr = max(1.0, round(float(dpr or 1.0), 2))
        style = style if style in WORLD_TREE_STYLES else "silver"
        key = (int(width), int(height), dpr, style)
        cached = self._static_cache.get(key)
        if cached is not None:
            return cached
        layers = self._styled_layers(width, height, dpr, style)
        pm = self._new_pixmap(width, height, dpr)
        p = QPainter(pm)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True)
        for layer in layers:
            p.drawPixmap(0, 0, layer)
        p.end()
        if len(self._static_cache) >= 12:
            self._static_cache.clear()
        self._static_cache[key] = pm
        return pm

    def _paint_static(self, p: QPainter, w: int, h: int) -> None:
        """完整静态绘制（银白原版）；保留给缩略图/兼容用途。"""
        self._paint_back_layer(p, w, h)
        self._paint_tree_layer(p, w, h)

    # ------------------------------------------------------------------
    # 背景层：极暗星空蓝
    # ------------------------------------------------------------------
    def _paint_back_layer(self, p: QPainter, w: int, h: int) -> None:
        rng = random.Random(20261220)
        # 深空底色：半透明极暗星空蓝（叠加在毛玻璃窗底上，让被模糊的背景微光自然透出）
        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0.0, _c(5, 8, 17, 148))
        bg.setColorAt(0.36, _c(8, 14, 27, 132))
        bg.setColorAt(0.72, _c(4, 8, 16, 122))
        bg.setColorAt(1.0, _c(2, 4, 9, 138))
        p.fillRect(QRectF(0, 0, w, h), bg)

        # 树冠后方的冷调星云微光
        rg = QRadialGradient(QPointF(260, 190), 272)
        rg.setColorAt(0.0, _c(96, 140, 205, 46))
        rg.setColorAt(0.42, _c(58, 84, 148, 24))
        rg.setColorAt(0.76, _c(30, 44, 92, 10))
        rg.setColorAt(1.0, _c(0, 0, 0, 0))
        p.fillRect(QRectF(0, 50, w, 430), rg)

        # 底部低处的淡蓝余辉，衬托根部
        rg2 = QRadialGradient(QPointF(260, 520), 240)
        rg2.setColorAt(0.0, _c(64, 96, 152, 28))
        rg2.setColorAt(0.6, _c(40, 62, 110, 12))
        rg2.setColorAt(1.0, _c(0, 0, 0, 0))
        p.fillRect(QRectF(0, 300, w, 300), rg2)

        # 星点：细小、低对比，少数暖色星
        p.setPen(Qt.NoPen)
        for _ in range(180):
            x = rng.uniform(0.0, float(w))
            y = rng.uniform(54.0, 560.0)
            r = rng.uniform(0.35, 1.15)
            roll = rng.random()
            a = rng.randint(14, 96) if roll > 0.14 else rng.randint(110, 196)
            warm = rng.random() < 0.18
            p.setBrush(_c(255, 236, 204, a) if warm else _c(206, 228, 255, a))
            p.drawEllipse(QPointF(x, y), r, r)

        # 少量带柔光的亮星
        for _ in range(9):
            x = rng.uniform(24.0, w - 24.0)
            y = rng.uniform(62.0, 520.0)
            warm = rng.random() < 0.28
            col = _c(255, 232, 196) if warm else _c(190, 228, 255)
            glow(p, x, y, rng.uniform(6.0, 11.0), col, rng.randint(34, 70))
            p.setPen(Qt.NoPen)
            p.setBrush(_with_alpha(col, 228))
            p.drawEllipse(QPointF(x, y), 1.25, 1.25)

        # 底部薄雾 + 四周暗角
        self._paint_mist(p, w, h)

    def _paint_mist(self, p: QPainter, w: int, h: int) -> None:
        p.save()
        # 底部冷蓝薄雾
        for y0, y1, a in ((498, 600, 22), (538, 600, 32)):
            g = QLinearGradient(0, y0, 0, y1)
            g.setColorAt(0.0, _c(130, 200, 255, 0))
            g.setColorAt(0.55, _c(130, 200, 255, a))
            g.setColorAt(1.0, _c(28, 52, 96, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(g))
            p.drawRect(QRectF(0, y0, w, y1 - y0))
        # 几缕低雾
        for cx, cy, rx, ry, a in ((132, 550, 152, 22, 20), (390, 554, 160, 24, 17), (260, 572, 220, 26, 24)):
            g = QRadialGradient(QPointF(cx, cy), rx)
            g.setColorAt(0.0, _c(168, 218, 255, a))
            g.setColorAt(0.6, _c(110, 164, 232, a // 2))
            g.setColorAt(1.0, _c(0, 0, 0, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(g))
            p.drawEllipse(QPointF(cx, cy), rx, ry)
        # 四周暗角（深蓝黑）
        vg = QRadialGradient(QPointF(260, 300), 360)
        vg.setColorAt(0.0, _c(0, 0, 0, 0))
        vg.setColorAt(0.70, _c(2, 5, 12, 30))
        vg.setColorAt(1.0, _c(1, 3, 8, 138))
        p.setBrush(QBrush(vg))
        p.drawRect(QRectF(0, 50, w, h - 50))
        p.restore()

    def _paint_tree_layer(self, p: QPainter, w: int, h: int) -> None:
        """兼容整树绘制：按原顺序输出后树冠→固定主干→枝干→前树冠。"""
        rng = random.Random(20261220)
        self._paint_canopy(p, rng, front=False)
        self._paint_trunk_layer(p, w, h)
        self._paint_branches_layer(p, w, h)
        self._paint_canopy_front_layer(p, rng)

    def _paint_trunk_layer(self, p: QPainter, w: int, h: int) -> None:
        """固定层：根部光池 + 树根 + 主干（玻璃藤线）+ 露珠晶核。动态场景里这一层不做任何变换。"""
        self._paint_pedestal(p)
        self._paint_roots(p)
        self._paint_trunk(p)

    def _paint_branches_layer(self, p: QPainter, w: int, h: int) -> None:
        """运动层（木质）：主枝与细枝，绕主干分叉支点摆动。"""
        self._paint_branches(p)
        self._paint_twigs(p)

    def _paint_canopy_front_layer(self, p: QPainter, rng: random.Random) -> None:
        """运动层（光雾/微光）：枝头垂丝 + 前层光晕、微光粒子、玻璃叶轮廓，与枝干同步摆动。"""
        self._paint_tendrils(p, rng)
        self._paint_canopy(p, rng, front=True)

    # ------------------------------------------------------------------
    # 树冠：渐变光晕 + 漂浮微光粒子勾出轮廓
    # ------------------------------------------------------------------
    def _paint_canopy(self, p: QPainter, rng: random.Random, front: bool) -> None:
        if not front:
            # 后层：大而柔的冷调渐变光晕，铺出树冠体积，边缘自然消散
            for cx, cy, rad in _CANOPY_BLOBS:
                rx, ry = rad * 1.72, rad * 1.30
                g = QRadialGradient(QPointF(cx, cy), rx)
                g.setColorAt(0.0, _c(124, 174, 234, 40))
                g.setColorAt(0.52, _c(74, 106, 172, 20))
                g.setColorAt(1.0, _c(0, 0, 0, 0))
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(g))
                p.drawEllipse(QPointF(cx, cy), rx, ry)
            # 后层零星微光尘埃（比前层更暗更小）
            p.setPen(Qt.NoPen)
            for _ in range(48):
                cx, cy, rad = _CANOPY_BLOBS[rng.randrange(len(_CANOPY_BLOBS))]
                ang = rng.uniform(0.0, math.tau)
                d = rad * rng.uniform(0.20, 1.45)
                x = cx + math.cos(ang) * d * 1.15
                y = cy + math.sin(ang) * d * 0.86
                if y < 58.0 or y > 348.0:
                    continue
                r = rng.uniform(0.6, 1.5)
                p.setBrush(_c(170, 212, 250, rng.randint(26, 84)))
                p.drawEllipse(QPointF(x, y), r, r)
            return

        # 前层：内层更亮的光雾，让树冠中心有通透的微光
        for cx, cy, rad in _CANOPY_BLOBS:
            rx, ry = rad * 0.92, rad * 0.72
            g = QRadialGradient(QPointF(cx, cy), rx)
            g.setColorAt(0.0, _c(202, 232, 255, 30))
            g.setColorAt(0.55, _c(148, 204, 250, 12))
            g.setColorAt(1.0, _c(0, 0, 0, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(g))
            p.drawEllipse(QPointF(cx, cy), rx, ry)

        # 漂浮的微光粒子：沿光晕轮廓分布，少量暖金点缀
        palette = [(236, 246, 255), (186, 228, 255), (150, 212, 250), (226, 238, 252), (255, 232, 190)]
        for _ in range(118):
            cx, cy, rad = _CANOPY_BLOBS[rng.randrange(len(_CANOPY_BLOBS))]
            ang = rng.uniform(0.0, math.tau)
            d = rad * (rng.random() ** 0.58) * 1.5
            x = cx + math.cos(ang) * d * 1.24
            y = cy + math.sin(ang) * d * 0.84
            if y < 56.0 or y > 344.0 or x < 36.0 or x > 484.0:
                continue
            r = rng.uniform(0.55, 1.9)
            roll = rng.random()
            if roll < 0.08:
                col = palette[4]
            elif roll < 0.55:
                col = palette[0]
            else:
                col = palette[1 + rng.randrange(3)]
            a = rng.randint(70, 205)
            if r > 1.45 and rng.random() < 0.5:
                glow(p, x, y, r * 4.6, _c(*col), int(a * 0.32))
            p.setPen(Qt.NoPen)
            p.setBrush(_c(*col, a))
            p.drawEllipse(QPointF(x, y), r, r)

        # 稀疏的玻璃叶片：只勾半透明轮廓，虚实结合，不画满
        leaf_cols = [(226, 242, 255), (170, 224, 255), (255, 230, 188)]
        for _ in range(26):
            cx, cy, rad = _CANOPY_BLOBS[rng.randrange(len(_CANOPY_BLOBS))]
            ang = rng.uniform(0.0, math.tau)
            d = rad * rng.uniform(0.15, 1.12)
            x = cx + math.cos(ang) * d * 1.18
            y = cy + math.sin(ang) * d * 0.84
            if y < 58.0 or y > 342.0 or x < 40.0 or x > 480.0:
                continue
            col = leaf_cols[rng.randrange(len(leaf_cols))]
            ln = rng.uniform(8.0, 13.5)
            _draw_glass_leaf(
                p, x, y, rng.uniform(0.0, 360.0), ln, ln * 0.44,
                _c(*col, rng.randint(14, 30)), _c(*col, rng.randint(60, 112)),
                _c(*col, rng.randint(38, 76)),
            )

    # ------------------------------------------------------------------
    # 根部光池 / 树根 / 主干 / 露珠晶核
    # ------------------------------------------------------------------
    def _paint_pedestal(self, p: QPainter) -> None:
        """根部光池：取代机械圆台，用柔光与几圈细光环保留「落点感」。"""
        p.save()
        cx, cy = 260.0, 552.0
        glow(p, cx, cy, 146, _c(96, 158, 232), 36)
        glow(p, cx, cy, 70, _c(150, 206, 255), 20)
        g = QRadialGradient(QPointF(cx, cy), 150)
        g.setColorAt(0.0, _c(150, 208, 255, 44))
        g.setColorAt(0.52, _c(72, 112, 190, 18))
        g.setColorAt(1.0, _c(0, 0, 0, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), 150, 24)
        # 细光环：由内向外渐淡
        for rx, ry, a, wdt, dash in ((92, 13, 84, 1.0, None), (126, 19, 56, 0.9, [2.0, 6.0]), (154, 25, 34, 0.8, None)):
            pen = QPen(_c(176, 226, 255, a), wdt)
            if dash is not None:
                pen.setDashPattern(dash)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), rx, ry)
        # 池心一点亮核
        p.setPen(Qt.NoPen)
        p.setBrush(_c(226, 246, 255, 138))
        p.drawEllipse(QPointF(cx, cy), 4.0, 1.6)
        p.restore()

    def _paint_roots(self, p: QPainter) -> None:
        """根系：从主干底部向四周散开的细线，越往末梢越透明，末梢挂几颗微光露珠。"""
        root_specs = [
            # (cubic, w0, w1, 亮度)
            (((256, 540), (206, 546), (146, 556), (92, 586)), 6.0, 1.0, 1.00),
            (((254, 544), (210, 556), (166, 572), (124, 594)), 5.2, 0.9, 0.86),
            (((258, 546), (232, 560), (204, 574), (186, 594)), 4.6, 0.8, 0.78),
            (((262, 540), (312, 546), (372, 556), (426, 586)), 6.0, 1.0, 1.00),
            (((264, 544), (308, 556), (352, 572), (394, 594)), 5.2, 0.9, 0.86),
            (((260, 546), (286, 560), (314, 574), (332, 594)), 4.6, 0.8, 0.78),
            (((258, 548), (254, 566), (264, 580), (258, 598)), 4.2, 0.8, 0.90),
        ]
        warm_tips = {(92, 586), (426, 586), (124, 594), (394, 594)}
        for cub, w0, w1, lum in root_specs:
            pts = _cubic(*cub, 28)
            # 柔光底
            _stroke_polyline(p, pts, _c(110, 180, 255, 18), max(2.4, (w0 + w1) * 0.9))
            path = _ribbon_path(pts, w0, w1)
            p.setPen(Qt.NoPen)
            g = QLinearGradient(pts[0][0], pts[0][1], pts[-1][0], pts[-1][1])
            g.setColorAt(0.0, _c(int(200 * lum), int(226 * lum), int(250 * lum), 226))
            g.setColorAt(0.40, _c(int(132 * lum), int(166 * lum), int(204 * lum), 190))
            g.setColorAt(0.78, _c(int(74 * lum), int(100 * lum), int(140 * lum), 116))
            g.setColorAt(1.0, _c(int(40 * lum), int(60 * lum), int(96 * lum), 0))
            p.setBrush(g)
            p.drawPath(path)
            # 受光细边 + 一缕冰蓝能量缝
            hi = _offset_pts(pts, w0, w1, -0.28)
            _stroke_polyline(p, hi, _c(240, 250, 255, int(132 * lum)), 0.8)
            vein = _offset_pts(pts, w0, w1, 0.08)
            _stroke_polyline(p, vein, _c(160, 226, 255, int(84 * lum)), 0.75)
            # 末梢露珠
            ex, ey = pts[-1]
            if (int(ex), int(ey)) in warm_tips:
                glow(p, ex, ey, 8.0, _c(255, 214, 150), 66)
                p.setPen(Qt.NoPen)
                p.setBrush(_c(255, 232, 190, 196))
                p.drawEllipse(QPointF(ex, ey), 1.7, 1.7)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(_c(206, 236, 255, 118))
                p.drawEllipse(QPointF(ex, ey), 1.2, 1.2)

    def _paint_trunk(self, p: QPainter) -> None:
        """主干：几股半透明玻璃藤线顺着 S 型主干缠绕上行、随主干一起收细，纤维间透出冰蓝微光，中心嵌露珠晶核。"""
        center = self._trunk_center
        widths = self._trunk_widths
        n = len(center)
        nrm = _normals(center)

        # 1) 玻璃体柔光底：半透明宽幅光带，随主干由粗到细，让主干像一块通透的暗色玻璃
        soft = _ribbon_path_var(center, [w * 1.38 for w in widths])
        gs = QLinearGradient(226, 0, 294, 0)
        gs.setColorAt(0.0, _c(28, 46, 74, 0))
        gs.setColorAt(0.28, _c(88, 126, 176, 30))
        gs.setColorAt(0.50, _c(150, 198, 244, 40))
        gs.setColorAt(0.72, _c(88, 126, 176, 30))
        gs.setColorAt(1.0, _c(28, 46, 74, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(gs)
        p.drawPath(soft)

        # 2) 五条缠绕的玻璃藤线（冷灰蓝半透明细带，受光面有银白高光）：偏移与粗细都随主干局部宽度收束
        strands = (
            (0.00, 0.190), (1.30, 0.165), (2.65, 0.200),
            (4.00, 0.155), (5.40, 0.135),
        )
        for phase, wf in strands:
            pts: list[tuple[float, float]] = []
            ws: list[float] = []
            for i, (x, y) in enumerate(center):
                t = i / float(n - 1)          # 0 底部 → 1 顶梢
                w = widths[i]
                amp = w * 0.30
                off = math.sin(t * math.pi * 3.1 + phase) * amp
                nx, ny = nrm[i]
                pts.append((x + nx * off, y + ny * off))
                ws.append(max(0.6, w * wf))
            path = _ribbon_path_var(pts, ws)
            p.setPen(QPen(_c(10, 20, 36, 110), 0.55))
            sg = QLinearGradient(226, 0, 294, 0)
            sg.setColorAt(0.0, _c(30, 48, 74, 196))
            sg.setColorAt(0.24, _c(104, 138, 178, 220))
            sg.setColorAt(0.42, _c(206, 230, 252, 228))
            sg.setColorAt(0.62, _c(118, 152, 192, 216))
            sg.setColorAt(0.86, _c(46, 68, 98, 202))
            sg.setColorAt(1.0, _c(24, 38, 60, 186))
            p.setBrush(sg)
            p.drawPath(path)
            # 镜面高光边 + 深槽
            hi = _offset_pts_var(pts, ws, -0.30)
            _stroke_polyline(p, hi, _c(248, 252, 255, 146), 0.75)
            lo = _offset_pts_var(pts, ws, 0.30)
            _stroke_polyline(p, lo, _c(12, 24, 42, 108), 0.7)

        # 3) 两条明亮的能量细线贴着主干螺旋上行
        for phase, a, wdt in ((0.95, 150, 1.25), (3.60, 104, 1.05)):
            pts = []
            for i, (x, y) in enumerate(center):
                t = i / float(n - 1)
                w = widths[i]
                off = math.sin(t * math.pi * 4.2 + phase) * (w * 0.34)
                nx, ny = nrm[i]
                pts.append((x + nx * off, y + ny * off))
            _stroke_polyline(p, pts, _c(168, 228, 255, a), wdt)
            _stroke_polyline(p, pts[3:-3], _c(238, 250, 255, max(26, a // 3)), min(2.4, wdt + 0.9))

        # 4) 藤线交汇处的微光结点（带一缕暖金）
        for i, warm in ((int(n * 0.42), False), (int(n * 0.56), True), (int(n * 0.70), False)):
            x, y = center[i]
            rad = 4.6 + 4.2 * (1.0 - i / float(max(1, n - 1)))
            if warm:
                glow(p, x, y, rad, _c(255, 216, 156), 60)
                p.setPen(Qt.NoPen)
                p.setBrush(_c(255, 238, 208, 196))
            else:
                glow(p, x, y, rad, _c(170, 226, 255), 62)
                p.setPen(Qt.NoPen)
                p.setBrush(_c(232, 248, 255, 196))
            p.drawEllipse(QPointF(x, y), 1.25, 1.25)

        # 5) 露珠晶核（主干中央的核心数据入口，连点 5 次打开「世界树核心」窗口）
        self._paint_core_crystal(p, WORLD_CORE_CENTER.x(), WORLD_CORE_CENTER.y())

    def _paint_core_crystal(self, p: QPainter, cx: float, cy: float) -> None:
        """露珠形晶核：上尖下圆的半透明水滴，内含高光与折射弧线。"""
        p.save()
        glow(p, cx, cy, 31.0, _c(136, 220, 255), 64)
        glow(p, cx, cy, 15.0, _c(206, 244, 255), 70)
        drop = QPainterPath()
        drop.moveTo(cx, cy - 16.5)
        drop.cubicTo(cx + 4.5, cy - 8.0, cx + 12.8, cy - 1.5, cx + 11.8, cy + 5.5)
        drop.cubicTo(cx + 10.6, cy + 12.8, cx + 5.2, cy + 16.5, cx, cy + 16.5)
        drop.cubicTo(cx - 5.2, cy + 16.5, cx - 10.6, cy + 12.8, cx - 11.8, cy + 5.5)
        drop.cubicTo(cx - 12.8, cy - 1.5, cx - 4.5, cy - 8.0, cx, cy - 16.5)
        drop.closeSubpath()
        rg = QRadialGradient(QPointF(cx - 3.5, cy - 1.0), 20.0)
        rg.setColorAt(0.0, _c(255, 255, 255, 250))
        rg.setColorAt(0.30, _c(200, 244, 255, 238))
        rg.setColorAt(0.64, _c(112, 190, 248, 200))
        rg.setColorAt(0.92, _c(52, 108, 196, 172))
        rg.setColorAt(1.0, _c(30, 74, 156, 112))
        p.setPen(QPen(_c(224, 246, 255, 190), 1.1))
        p.setBrush(rg)
        p.drawPath(drop)
        # 内部折射弧线 + 露珠高光
        p.setPen(QPen(_c(255, 255, 255, 116), 0.8))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(cx - 7.4, cy - 5.0, 14.8, 14.8), 200 * 16, 96 * 16)
        p.setPen(Qt.NoPen)
        p.setBrush(_c(255, 255, 255, 204))
        p.drawEllipse(QPointF(cx - 4.0, cy - 2.2), 2.4, 1.7)
        # 晶核中心十字微光
        p.setPen(QPen(_c(255, 255, 255, 148), 0.8))
        p.drawLine(QPointF(cx - 2.2, cy + 4.2), QPointF(cx + 2.2, cy + 4.2))
        p.drawLine(QPointF(cx, cy + 2.0), QPointF(cx, cy + 6.4))
        p.restore()

    # ------------------------------------------------------------------
    # 枝干：半透明冷灰蓝细线（伴一缕暖金）、贝塞尔弧度
    # ------------------------------------------------------------------
    def _draw_limb(self, p: QPainter, pts: list[tuple[float, float]], w0: float, w1: float,
                   *, glow_a: int = 18, dim: float = 1.0) -> None:
        # 柔光层（在底色下面托一层冷光）
        _stroke_polyline(p, pts, _c(118, 188, 255, glow_a), max(3.2, (w0 + w1) * 0.95))
        # 半透明细带：根部偏暗、中段透亮、末梢带冰蓝
        path = _ribbon_path(pts, w0, w1)
        p.setPen(Qt.NoPen)
        g = QLinearGradient(pts[0][0], pts[0][1], pts[-1][0], pts[-1][1])
        if dim < 1.0:
            g.setColorAt(0.0, _c(52, 76, 110, 190))
            g.setColorAt(0.36, _c(112, 148, 188, 196))
            g.setColorAt(0.68, _c(156, 190, 226, 200))
            g.setColorAt(1.0, _c(170, 208, 240, 206))
        else:
            g.setColorAt(0.0, _c(64, 92, 130, 212))
            g.setColorAt(0.30, _c(140, 178, 218, 220))
            g.setColorAt(0.62, _c(190, 222, 248, 226))
            g.setColorAt(0.86, _c(150, 194, 232, 214))
            g.setColorAt(1.0, _c(208, 236, 255, 226))
        p.setBrush(g)
        p.drawPath(path)
        # 受光细边 / 背光细边
        _stroke_polyline(p, _offset_pts(pts, w0, w1, -0.28), _c(240, 250, 255, 162), 0.8)
        _stroke_polyline(p, _offset_pts(pts, w0, w1, 0.32), _c(16, 30, 52, 116), 0.75)

    def _paint_branches(self, p: QPainter) -> None:
        # 后画低处、先画高处，让交叠处自然；所有枝干都是柔和弧线的细线
        for key in ("health", "smart", "work", "data", "hrv", "special"):
            pts = self._branches[key]
            w0, w1 = self._branch_w[key]
            self._draw_limb(p, pts, w0, w1, glow_a=18)
            # 一缕暖金伴线，沿枝干外侧缠绕上行（冷灰蓝 + 暖金双线）
            warm = _offset_pts(pts, w0, w1, 0.36)
            _stroke_polyline(p, warm, _c(255, 214, 154, 66), 0.8)
            # 分叉处的光结点
            jx, jy = pts[int(len(pts) * 0.58)]
            glow(p, jx, jy, 7.0, _c(170, 228, 255), 58)
            p.setPen(Qt.NoPen)
            p.setBrush(_c(230, 246, 255, 196))
            p.drawEllipse(QPointF(jx, jy), 1.25, 1.25)
            # 枝梢与花苞衔接处留一圈柔光（花苞绘制时会压在上面）
            ex, ey = pts[-1]
            glow(p, ex, ey, 15.0, _c(176, 232, 255), 62)

    def _paint_twigs(self, p: QPainter) -> None:
        for pts, w0, w1 in self._twigs:
            self._draw_limb(p, pts, w0, w1, glow_a=12, dim=0.78)
            # 枝梢的玻璃叶芽与小光点（细枝越细，叶芽越小）
            ex, ey = pts[-1]
            ang = math.degrees(math.atan2(pts[-1][1] - pts[-3][1], pts[-1][0] - pts[-3][0]))
            leaf_k = 0.72 + 0.17 * min(2.8, max(1.2, w0))
            _draw_glass_leaf(p, ex, ey, ang, 7.2 * leaf_k, 3.0 * leaf_k,
                             _c(196, 228, 252, 92), _c(228, 246, 255, 164), _c(240, 252, 255, 116))
            _draw_glass_leaf(p, ex, ey, ang + 34.0, 5.4 * leaf_k, 2.3 * leaf_k,
                             _c(190, 222, 250, 68), _c(220, 242, 255, 126), None)
            glow(p, ex, ey, 6.2 + 1.3 * leaf_k, _c(170, 228, 255), 60)
            p.setPen(Qt.NoPen)
            p.setBrush(_c(238, 250, 255, 212))
            p.drawEllipse(QPointF(ex, ey), 1.35, 1.35)

    def _paint_tendrils(self, p: QPainter, rng: random.Random) -> None:
        # 从树冠垂下的微光细丝（带发光露珠端头），随枝冠一起轻轻摇摆
        anchors = [
            (168, 300, 32, -10), (352, 298, 34, 9), (206, 252, 26, 7),
            (314, 250, 28, -8), (144, 214, 24, -7), (378, 214, 22, 8),
            (236, 186, 20, -5), (286, 186, 18, 6),
        ]
        for idx, (x, y, length, bend) in enumerate(anchors):
            path = QPainterPath()
            path.moveTo(float(x), float(y))
            path.cubicTo(x + bend, y + length * 0.4, x - bend * 1.3, y + length * 0.75,
                         x + bend * 0.35, y + length)
            p.setBrush(Qt.NoBrush)
            pen = QPen(_c(90, 150, 220, 60), 2.6)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawPath(path)
            violet = idx % 3 == 2
            main_col = _c(204, 186, 255, 176) if violet else _c(184, 232, 255, 190)
            pen = QPen(main_col, 1.0)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawPath(path)
            ex, ey = x + bend * 0.35, y + length
            tip_col = _c(214, 192, 255) if violet else _c(178, 228, 255)
            glow(p, ex, ey, 8.0, tip_col, 108)
            p.setPen(Qt.NoPen)
            p.setBrush(_c(240, 250, 255, 230))
            p.drawEllipse(QPointF(ex, ey), 1.7, 1.7)

    # ------------------------------------------------------------------
    # 动态场景（底图 + 呼吸微光 + 浮游光点 + 枝头花苞）
    # ------------------------------------------------------------------
    def _root_flow_pts(self, key: str) -> list[tuple[float, float]]:
        """树根/主干 → 分叉点的路径点：从主干底端沿中心线爬到该枝的分叉口，再接到枝根。"""
        pts = self._branches[key]
        sx, sy = pts[0]
        center = self._trunk_center
        k = min(range(len(center)), key=lambda i: (center[i][0] - sx) ** 2 + (center[i][1] - sy) ** 2)
        out = list(center[:k + 1])
        out.append((sx, sy))
        return out

    def _make_fireflies(self) -> list[tuple[str, float, float, float]]:
        """沿枝干爬行的「萤火虫」数据光点：key、周期（秒）、相位偏移、大小系数。"""
        rng = random.Random(20261224)
        keys = ("hrv", "work", "health", "data", "smart", "special")
        out: list[tuple[str, float, float, float]] = []
        for key in keys:
            n = 2 if key in ("work", "data", "special") else 1
            for _ in range(n):
                out.append((key, rng.uniform(8.5, 13.5), rng.random(), rng.uniform(0.8, 1.25)))
        return out

    def _make_click_motes(self) -> dict[str, list[tuple[float, float, float, float, float]]]:
        """点击后从花苞向上飘散的光点种子：横向偏移、上升系数、大小、延迟。"""
        out: dict[str, list[tuple[float, float, float, float, float]]] = {}
        for idx, cat in enumerate(WORLD_CATEGORIES):
            rng = random.Random(20261225 + idx)
            out[cat.key] = [
                (rng.uniform(-0.6, 0.6), rng.uniform(0.55, 1.0), rng.uniform(1.2, 2.2), rng.uniform(0.0, 0.24))
                for _ in range(12)
            ]
        return out

    def _make_falling_leaves(self) -> list[tuple[float, float, float, float, int, float]]:
        rng = random.Random(31415)
        out = []
        for _ in range(5):
            out.append((rng.uniform(80, 440), rng.uniform(90, 320), rng.uniform(4.5, 7.0),
                        rng.uniform(5.0, 10.0), rng.randint(0, 360), rng.uniform(0, math.tau)))
        return out

    def _make_near_leaves(self) -> list[tuple[float, float, float, float, int, float]]:
        """近镜头的大叶片：尺寸大、视差远大于中景，用于强化前景纵深。"""
        rng = random.Random(27182)
        return [
            (52.0, 286.0, 23.0, 9.0, 28, rng.uniform(0, math.tau)),
            (470.0, 242.0, 20.0, 7.0, 142, rng.uniform(0, math.tau)),
            (104.0, 420.0, 17.0, 8.0, -64, rng.uniform(0, math.tau)),
            (424.0, 470.0, 16.0, 6.0, 204, rng.uniform(0, math.tau)),
        ]

    def _make_particles(self) -> list[tuple[float, float, float, float, float, float, float]]:
        """确定性的 3D 粒子池：x0, y0, 深度 z(0~1), 半径, 速度, 相位, 闪烁系数。"""
        rng = random.Random(20261221)
        out: list[tuple[float, float, float, float, float, float, float]] = []
        for _ in range(self._MAX_PARTICLES):
            out.append((
                rng.uniform(28.0, 492.0),
                rng.uniform(66.0, 556.0),
                rng.random(),
                rng.uniform(0.85, 2.15),
                rng.uniform(0.22, 1.0),
                rng.uniform(0.0, math.tau),
                rng.uniform(0.75, 1.35),
            ))
        return out

    def _make_bokeh(self) -> list[tuple[float, float, float, float, float, float]]:
        """近景大光斑（镜头景深层）：x, y, z(0.72~1), 半径, 相位, 闪烁系数。"""
        rng = random.Random(20261223)
        anchors = (
            (46, 468), (474, 438), (86, 388), (432, 516),
            (30, 304), (492, 334), (118, 544), (400, 552),
            (62, 146), (462, 124), (204, 556), (330, 566),
        )
        out = []
        for ax, ay in anchors:
            out.append((
                float(ax + rng.uniform(-10.0, 10.0)),
                float(ay + rng.uniform(-12.0, 12.0)),
                rng.uniform(0.74, 1.0),
                rng.uniform(15.0, 32.0),
                rng.uniform(0.0, math.tau),
                rng.uniform(0.65, 1.0),
            ))
        return out

    def _make_shimmer_clusters(self) -> list[tuple[float, float, float, float]]:
        rng = random.Random(20261222)
        return [(float(cx), float(cy), float(rad), rng.uniform(0.0, math.tau))
                for cx, cy, rad in _CANOPY_BLOBS]

    def _glow_sprite(self, color) -> QPixmap:
        """64×64 预渲染柔光点，供粒子 / 呼吸光 / 花苞柔光复用（避免每帧新建径向渐变）。"""
        if isinstance(color, QColor):
            c = (int(color.red()), int(color.green()), int(color.blue()))
        else:
            c = (int(color[0]), int(color[1]), int(color[2]))
        cached = self._glow_sprites.get(c)
        if cached is not None:
            return cached
        pm = QPixmap(64, 64)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        g = QRadialGradient(QPointF(32.0, 32.0), 32.0)
        g.setColorAt(0.0, _c(*c, 255))
        g.setColorAt(0.26, _c(*c, 186))
        g.setColorAt(0.56, _c(*c, 58))
        g.setColorAt(1.0, _c(*c, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QRectF(0.0, 0.0, 64.0, 64.0))
        p.end()
        if len(self._glow_sprites) >= 48:
            self._glow_sprites.clear()
        self._glow_sprites[c] = pm
        return pm

    @staticmethod
    def _draw_sprite(p: QPainter, x: float, y: float, radius: float,
                     sprite: QPixmap, opacity: float) -> None:
        if opacity <= 0.004 or radius <= 0.2:
            return
        old = p.opacity()
        p.setOpacity(old * max(0.0, min(1.0, opacity)))
        p.drawPixmap(QRectF(x - radius, y - radius, radius * 2.0, radius * 2.0),
                     sprite, QRectF(0.0, 0.0, float(sprite.width()), float(sprite.height())))
        p.setOpacity(old)

    def _paint_particles(self, p: QPainter, t: float, cfg: WorldTreeConfig,
                         spec, depth: float, px: float, py: float, *, near: bool) -> None:
        """3D 景深粒子：z 越大越亮、越快、视差位移越大；分为树后远层与树前近层。"""
        count = int(round(self._MAX_PARTICLES * (cfg.particle_density / 100.0)))
        if count <= 0:
            return
        primary = self._glow_sprite(spec.particle)
        alt = self._glow_sprite(spec.particle_alt)
        span = 498.0
        for idx, (x0, y0, z, r0, speed_n, phase, tw_n) in enumerate(self._particles[:count]):
            is_near = z >= 0.52
            if is_near != near:
                continue
            speed = (6.0 + 13.0 * z) * speed_n
            yy = 558.0 - ((558.0 - y0 + t * speed) % span)
            xx = x0 + math.sin(t * (0.35 + 0.45 * z) + phase) * (5.0 + 13.0 * z)
            # 鼠标 3D 视差：近处粒子位移更大，和树体/背景形成层次
            xx += px * (4.0 + 15.0 * z) * depth
            yy += py * (2.0 + 6.0 * z) * depth
            if yy < 56.0 or yy > 562.0:
                continue
            twinkle = 0.56 + 0.44 * math.sin(t * (1.05 + 1.2 * z) * tw_n + phase * 2.3)
            fade_edge = min(1.0, max(0.0, (562.0 - yy) / 46.0)) if yy > 516.0 else 1.0
            alpha = (0.24 + 0.76 * z) * twinkle * fade_edge * (1.0 if near else 0.72)
            r = r0 * (0.55 + z * 1.15) * (1.0 + 0.10 * math.sin(t * 2.0 + phase))
            is_alt = idx % 4 == 0
            sprite = alt if is_alt else primary
            self._draw_sprite(p, xx, yy, r * 4.8, sprite, alpha * 0.85)
            p.save()
            p.setPen(Qt.NoPen)
            col = spec.particle_alt if is_alt else spec.leaf
            p.setBrush(_with_alpha(col, int(235 * alpha)))
            p.drawEllipse(QPointF(xx, yy), r * 0.62, r * 0.62)
            p.restore()

    def _paint_bokeh(self, p: QPainter, t: float, cfg: WorldTreeConfig, spec,
                     depth: float, px: float, py: float) -> None:
        """近景虚化光斑：位移最大、尺寸最大、透明度最低，与远景形成明显景深层次。"""
        count = int(round(self._MAX_BOKEH * (0.35 + 0.65 * cfg.particle_density / 100.0)))
        if count <= 0:
            return
        sprites = (self._glow_sprite(spec.accent), self._glow_sprite(spec.core),
                   self._glow_sprite(spec.leaf))
        for i, (x0, y0, z, r0, phase, tw_n) in enumerate(self._bokeh[:count]):
            yy = y0 + math.sin(t * (0.42 + 0.2 * z) + phase) * 12.0 - ((t * (2.4 + 2.0 * z)) % 18.0)
            xx = x0 + math.cos(t * (0.33 + 0.18 * z) + phase * 1.4) * 10.0
            # 近景视差：比远景大一个量级，鼠标移动时产生强烈的前后纵深
            xx += px * (18.0 + 16.0 * z) * depth
            yy += py * (8.0 + 8.0 * z) * depth
            if yy < 60.0 or yy > 574.0:
                continue
            tw = 0.5 + 0.5 * math.sin(t * (0.85 + 0.5 * z) * tw_n + phase)
            alpha = (0.07 + 0.085 * tw) * (0.65 + 0.35 * z)
            self._draw_sprite(p, xx, yy, r0 * (1.75 + 0.45 * z), sprites[i % len(sprites)], alpha)
            p.save()
            p.setPen(QPen(_with_alpha(spec.accent, int(13 * (0.6 + 0.4 * tw))), 0.9))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(xx, yy), r0 * 1.22, r0 * 1.22)
            p.restore()

    def _paint_floor_rings(self, p: QPainter, t: float, spec, depth: float,
                           px: float, py: float) -> None:
        """根部光池的呼吸投影波纹：扁椭圆由底座向外扩散，强化地面纵深。"""
        cx = 260.0 + px * 2.0 * depth
        cy = 552.0 + py * 0.8 * depth
        p.save()
        p.setBrush(Qt.NoBrush)
        for k in range(3):
            ph = (t * 0.16 + k / 3.0) % 1.0
            rx = 100.0 + ph * 136.0
            ry = rx * 0.165
            a = int(70.0 * math.sin(ph * math.pi))
            if a <= 2:
                continue
            pen = QPen(_with_alpha(spec.accent, a), 1.4 - 0.8 * ph)
            p.setPen(pen)
            p.drawEllipse(QPointF(cx, cy), rx, ry)
            pen2 = QPen(_with_alpha(spec.core, max(0, a - 22)), 0.8)
            p.setPen(pen2)
            p.drawEllipse(QPointF(cx, cy), rx * 0.84, ry * 0.84)
        p.restore()

    def _paint_canopy_shimmer(self, p: QPainter, t: float, spec) -> None:
        """树冠光晕呼吸（调用方已套用枝冠摆动变换，光晕跟随枝叶移动）。"""
        leaf_sp = self._glow_sprite(spec.leaf)
        acc_sp = self._glow_sprite(spec.accent)
        for i, (cx, cy, rad, ph) in enumerate(self._shimmer_clusters):
            pulse = 0.5 + 0.5 * math.sin(t * 1.05 + ph)
            self._draw_sprite(p, cx, cy, rad * 1.55 * (0.94 + 0.08 * pulse),
                              leaf_sp if i % 3 else acc_sp, 0.035 + 0.075 * pulse)

    def _paint_branch_energy(self, p: QPainter, t: float, spec) -> None:
        """沿六条主枝缓行的细微能量流光（调用方已套用枝冠摆动变换）。"""
        acc = _with_alpha(spec.accent, 72)
        for i, (key, path) in enumerate(self._branch_path_objs.items()):
            p.save()
            dash_pen = QPen(acc, 1.2)
            dash_pen.setCapStyle(Qt.RoundCap)
            dash_pen.setJoinStyle(Qt.RoundJoin)
            dash_pen.setDashPattern([2.5, 24.0])
            dash_pen.setDashOffset(-((t * 22.0 + i * 7.0) % 26.5))
            p.setPen(dash_pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            p.restore()

    def _paint_trunk_energy_pulse(self, p: QPainter, t: float, spec) -> None:
        """固定主干中向上攀升的能量光团（不随枝冠摆动）。"""
        sprite = self._glow_sprite(spec.accent)
        core_sp = self._glow_sprite(spec.core)
        for k in range(3):
            ph = ((t * 0.24) + k / 3.0) % 1.0
            pos = self._trunk_path.pointAtPercent(ph)
            op = 0.52 * (math.sin(ph * math.pi) ** 0.8)
            self._draw_sprite(p, pos.x(), pos.y(), 11.0 + ph * 7.0, sprite, op)
            self._draw_sprite(p, pos.x(), pos.y(), 4.0 + ph * 2.0, core_sp, op * 0.9)

    def _paint_fireflies(self, p: QPainter, t: float, cfg: WorldTreeConfig, spec,
                         part: str, dim_factor: float = 1.0) -> None:
        """萤火虫般的数据光点：沿「树根 → 主干 → 枝干 → 花苞」缓慢上爬，到枝头闪烁一下消失。

        part="trunk" 时只画位于树根/主干段的光点（不套枝冠变换）；part="branch" 时画枝干段
        （调用方已套用枝冠变换）。数量随粒子密度设置缩放，密度为 0 时不出现。
        """
        count = int(round(len(self._fireflies) * (cfg.particle_density / 100.0)))
        if count <= 0:
            return
        acc_sp = self._glow_sprite(spec.accent)
        core_sp = self._glow_sprite(spec.core)
        for key, period, offset, size in self._fireflies[:count]:
            u = (t / period + offset) % 1.0
            if u > 0.62:
                continue  # 爬完一段后留白，偶尔才出现
            prog = u / 0.62
            root_path, br_path, frac = self._flow_paths[key]
            if part == "trunk":
                if prog > frac:
                    continue
                pos = root_path.pointAtPercent(prog / frac)
            else:
                if prog <= frac:
                    continue
                pos = br_path.pointAtPercent((prog - frac) / (1.0 - frac))
            fade = min(1.0, prog / 0.08)
            tail = 0.55 + 0.45 * math.sin(prog * math.pi)
            alpha = fade * tail * (0.92 if part == "branch" else 0.78) * dim_factor
            # 爬到枝头时闪烁一下再消失
            flash = 1.0 + max(0.0, (prog - 0.90) / 0.10) * 1.1
            r = (3.0 + 2.4 * prog) * size * flash
            self._draw_sprite(p, pos.x(), pos.y(), r * 2.3, acc_sp, alpha * 0.85)
            self._draw_sprite(p, pos.x(), pos.y(), r * 1.05, core_sp, alpha * 0.9)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(_with_alpha(spec.core, int(238 * min(1.0, alpha))))
            p.drawEllipse(pos, 1.35 * size, 1.35 * size)
            if prog > 0.90:
                p.setPen(QPen(_with_alpha(spec.core, int(170 * alpha)), 0.8))
                s = 4.2 * size
                p.drawLine(QPointF(pos.x() - s, pos.y()), QPointF(pos.x() + s, pos.y()))
                p.drawLine(QPointF(pos.x(), pos.y() - s), QPointF(pos.x(), pos.y() + s))
            p.restore()

    def _draw_fixed_trunk(self, p: QPainter, trunk_pm: QPixmap) -> None:
        """在未施加任何变换的画笔上绘制固定主干层（根部光池 + 树根 + 主干 + 露珠晶核）。"""
        p.drawPixmap(0, 0, trunk_pm)

    def _apply_crown_transform(self, p: QPainter, t: float, depth: float,
                               px: float, py: float) -> None:
        """绕主干分叉支点摆动：像被微风拂过的极缓慢摇曳 + 呼吸缩放；分叉处始终贴合固定主干。"""
        if depth <= 0.0:
            return
        ang = (math.sin(t * 0.55) * 0.95 + math.sin(t * 0.91 + 0.8) * 0.35 + px * 1.45) * depth
        sx = 1.0 + (0.012 * math.sin(t * 0.78) + 0.005 * math.sin(t * 0.37 + 1.1)) * depth
        sy = 1.0 + (0.016 * math.sin(t * 0.78 + 0.35) + 0.006 * math.sin(t * 0.45 + 0.4)) * depth
        shear = (math.sin(t * 0.47) * 0.014 + math.sin(t * 0.83 + 2.0) * 0.005
                 + px * 0.016 + py * 0.012) * depth
        p.translate(_TREE_CROWN_PIVOT.x(), _TREE_CROWN_PIVOT.y())
        p.rotate(ang)
        p.shear(shear, 0.0)
        p.scale(sx, sy)
        p.translate(-_TREE_CROWN_PIVOT.x(), -_TREE_CROWN_PIVOT.y())

    def _paint_core_rings(self, p: QPainter, t: float, spec, depth: float) -> None:
        """露珠晶核的呼吸柔光、旋转轨道弧与缓慢扩散的露珠涟漪。"""
        cx, cy = WORLD_CORE_CENTER.x(), WORLD_CORE_CENTER.y()
        pulse = 0.5 + 0.5 * math.sin(t * 1.5 + 0.6)
        self._draw_sprite(p, cx, cy, 54.0 + 8.0 * pulse,
                          self._glow_sprite(spec.accent), 0.16 + 0.16 * pulse)
        self._draw_sprite(p, cx, cy, 26.0 + 4.0 * pulse,
                          self._glow_sprite(spec.core), 0.42 + 0.24 * pulse)
        for rx, ry, rot, spd, span_deg in ((34.0, 12.5, 0.0, 0.40, 108.0),
                                           (25.0, 9.0, 68.0, -0.62, 84.0)):
            p.save()
            p.translate(cx, cy)
            p.rotate(rot + math.degrees(t * spd))
            pen = QPen(_with_alpha(spec.accent, 160), 1.3)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            rect = QRectF(-rx, -ry, rx * 2.0, ry * 2.0)
            p.drawArc(rect, 0, int(span_deg * 16.0))
            p.drawArc(rect, 180 * 16, int(span_deg * 12.0))
            p.setPen(QPen(_with_alpha(spec.core, 142), 0.8))
            p.drawArc(rect, 70 * 16, int(42 * 16))
            p.restore()
        # 轨道上的小光点
        ang = t * 0.82
        ox, oy = cx + math.cos(ang) * 34.0, cy + math.sin(ang) * 12.5
        self._draw_sprite(p, ox, oy, 8.0, self._glow_sprite(spec.core), 0.72)
        p.setPen(Qt.NoPen)
        p.setBrush(_with_alpha(spec.core, 235))
        p.drawEllipse(QPointF(ox, oy), 1.8, 1.8)
        # 露珠涟漪：每隔几秒从核心向外轻轻扩散一圈
        ring_t = (t * 0.22) % 1.0
        rr = 17.0 + ring_t * 34.0
        ra = int(74.0 * ((1.0 - ring_t) ** 2))
        if ra > 2:
            p.setPen(QPen(_with_alpha(spec.accent, ra), 1.0))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), rr, rr * 0.94)

    def _paint_flow_strokes(self, p: QPainter, path: QPainterPath, accent: QColor, t: float,
                            offset: float = 0.0) -> None:
        """悬停能量线：柔光底 + 强调色主线 + 白芯 + 顺着路径流动的高光虚线。"""
        p.save()
        for col, alpha, wdt in ((accent, 44, 9.0), (accent, 148, 2.6), (_c(255, 255, 255), 160, 0.9)):
            pen = QPen(_with_alpha(col, alpha), wdt)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        dash = QPen(_c(255, 255, 255, 186), 1.8)
        dash.setCapStyle(Qt.RoundCap)
        dash.setJoinStyle(Qt.RoundJoin)
        dash.setDashPattern([7.0, 26.0])
        dash.setDashOffset(-((t * 54.0 + offset * 30.0) % 33.0))
        p.setPen(dash)
        p.drawPath(path)
        p.restore()

    def _paint_comet(self, p: QPainter, pos: QPointF, spec) -> None:
        self._draw_sprite(p, pos.x(), pos.y(), 15.0, self._glow_sprite(spec.accent), 0.58)
        self._draw_sprite(p, pos.x(), pos.y(), 7.5, self._glow_sprite(spec.core), 0.85)
        p.setPen(Qt.NoPen)
        p.setBrush(_c(255, 255, 255, 235))
        p.drawEllipse(pos, 1.8, 1.8)

    def paint_scene(self, p: QPainter, width: int, height: int, *, time_s: float,
                    hover_category: str = "", active_category: str = "", dpr: float = 1.0,
                    config: WorldTreeConfig | None = None,
                    pointer_x: float = 0.0, pointer_y: float = 0.0,
                    active_categories=None) -> None:
        cfg = config if isinstance(config, WorldTreeConfig) else WorldTreeConfig()
        spec = cfg.spec
        speed = cfg.anim_speed / 100.0
        t = float(time_s) * speed
        depth = cfg.depth_3d / 100.0
        px = max(-1.0, min(1.0, float(pointer_x or 0.0)))
        py = max(-1.0, min(1.0, float(pointer_y or 0.0)))
        # active_categories: 已激活（开启/运行中）的分类 key 集合；None 表示全部视为已激活
        lit_set = None if active_categories is None else {str(k) for k in active_categories}
        click_key, click_age = self._click_state(speed)

        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True)

        layers = self._styled_layers(width, height, dpr, cfg.style)
        back_pm, canopy_back_pm, trunk_pm, branches_pm, canopy_front_pm = layers

        # 兜底底色（所有样式保持一致，背景不随树体样式套滤镜）：低不透明度深色，透出窗口毛玻璃
        bg = QLinearGradient(0.0, 0.0, 0.0, height)
        bg.setColorAt(0.0, _c(8, 13, 26, 104))
        bg.setColorAt(1.0, _c(4, 8, 18, 124))
        p.fillRect(QRectF(0.0, 0.0, width, height), bg)

        # 1. 远景背景层：与鼠标反向的明显视差 + 2% 放大（比树干动得多，形成镜头纵深）
        p.save()
        p.translate(width / 2.0 - px * 5.0 * depth, height / 2.0 - py * 3.0 * depth)
        p.scale(1.020, 1.020)
        p.translate(-width / 2.0, -height / 2.0)
        p.drawPixmap(0, 0, back_pm)
        p.restore()

        # 树冠后的呼吸氛围微光
        breath = 0.5 + 0.5 * math.sin(t * 0.9)
        self._draw_sprite(p, 260.0, 190.0, 205.0 + 12.0 * breath,
                          self._glow_sprite(spec.accent), 0.06 + 0.06 * breath)
        self._draw_sprite(p, 260.0, 150.0, 150.0 + 8.0 * breath,
                          self._glow_sprite(spec.leaf), 0.05 + 0.05 * breath)

        # 2. 根部光池的呼吸投影波纹（在树体之后，强化水平面）
        self._paint_floor_rings(p, t, spec, depth, px, py)

        # 3. 远层粒子（在树体后面）
        self._paint_particles(p, t, cfg, spec, depth, px, py, near=False)

        # 4. 后层树冠：绕分叉支点摆动 + 轻微附加视差，透明度略降拉开前后层次
        p.save()
        self._apply_crown_transform(p, t, depth, px, py)
        p.translate(px * 2.5 * depth, py * 1.4 * depth)
        p.setOpacity(0.92)
        p.drawPixmap(0, 0, canopy_back_pm)
        p.restore()

        # 5. 固定主干层（根部光池 + 树根 + 主干 + 露珠晶核）：不做任何平移/旋转/缩放
        self._draw_fixed_trunk(p, trunk_pm)

        # 5b. 固定主干上的动态：上升能量光团、萤火虫（树根→主干段）、晶核呼吸轨道
        self._paint_trunk_energy_pulse(p, t, spec)
        self._paint_fireflies(p, t, cfg, spec, "trunk")
        self._paint_core_rings(p, t, spec, depth)

        # 6. 枝干层：仅绕主干分叉支点摆动；有节点悬停/选中时无关枝干压暗
        hi_key = active_category or hover_category
        if hi_key and hi_key not in self._flow_paths:
            hi_key = ""
        dimmed = bool(hi_key)
        p.save()
        self._apply_crown_transform(p, t, depth, px, py)
        if dimmed:
            p.setOpacity(0.40)
        p.drawPixmap(0, 0, branches_pm)
        p.restore()

        # 7. 前层树冠：与枝干共享完全相同的摆动变换，光雾随枝动、不会脱节
        p.save()
        self._apply_crown_transform(p, t, depth, px, py)
        if dimmed:
            p.setOpacity(0.78)
        p.drawPixmap(0, 0, canopy_front_pm)
        p.restore()

        # 8. 树冠呼吸微光 + 枝干流光 + 萤火虫（枝干段）：套用同一枝冠变换
        p.save()
        self._apply_crown_transform(p, t, depth, px, py)
        self._paint_canopy_shimmer(p, t, spec)
        self._paint_branch_energy(p, t, spec)
        self._paint_fireflies(p, t, cfg, spec, "branch", dim_factor=0.45 if dimmed else 1.0)
        p.restore()

        # 8b. 悬停 / 选中联动：从树根一路延伸到该节点的整条枝干流过一道高光能量线
        if hi_key:
            cat = WORLD_CATEGORIES_BY_KEY.get(hi_key)
            accent = _node_accent(cat, spec) if cat is not None else _c(*spec.accent)
            root_path, br_path, frac = self._flow_paths[hi_key]
            self._paint_flow_strokes(p, root_path, accent, t, offset=0.0)
            p.save()
            self._apply_crown_transform(p, t, depth, px, py)
            self._paint_flow_strokes(p, br_path, accent, t, offset=0.35)
            p.restore()
            # 沿整条路径奔跑的能量光点（根部→枝头连续不断）
            for k in range(2):
                pc = (t * 0.42 + k * 0.5) % 1.0
                if pc <= frac:
                    pos = root_path.pointAtPercent(pc / frac)
                    self._paint_comet(p, pos, spec)
                else:
                    pos = br_path.pointAtPercent((pc - frac) / (1.0 - frac))
                    p.save()
                    self._apply_crown_transform(p, t, depth, px, py)
                    self._paint_comet(p, pos, spec)
                    p.restore()

        # 9. 缓缓飘落的微光叶（按当前树样式着色，速度跟随动效倍率）
        for x0, y0, ln, fall, rot0, phase in self._falling_leaves:
            tl = t * 0.55 + phase
            yy = 72.0 + ((y0 - 72.0 + tl * fall * 2.4) % 390.0)
            xx = x0 + math.sin(tl * 1.3) * 16.0 + px * 9.0 * depth
            _draw_glass_leaf(p, xx, yy, rot0 + 34.0 * math.sin(tl), ln, ln * 0.44,
                             _with_alpha(spec.leaf, 74), _with_alpha(spec.accent, 118),
                             _with_alpha(spec.accent, 70))

        # 10. 近景虚化光斑（放在节点和提示条之下，避免遮挡可点击内容）
        self._paint_bokeh(p, t, cfg, spec, depth, px, py)

        # 11. 最近镜头层的大玻璃叶：大视差 + 低透明度，像飘过镜头前方的叶子
        for x0, y0, ln, fall, rot0, phase in self._near_leaves:
            tl = t * 0.48 + phase
            yy = 58.0 + ((y0 - 58.0 + tl * fall * 2.1) % 495.0)
            xx = (x0 + math.sin(tl * 1.15) * 20.0
                  + px * 24.0 * depth + py * 4.0 * depth)
            yy += py * 12.0 * depth
            _draw_glass_leaf(p, xx, yy, rot0 + 26.0 * math.sin(tl), ln, ln * 0.45,
                             _with_alpha(spec.leaf, 34), _with_alpha(spec.accent2, 78),
                             _with_alpha(spec.accent, 44))

        # 12. 底部提示条（玻璃胶囊）
        self.paint_footer_hint(p)

        # 13. 枝头花苞 + 标签（点击涟漪 / 上飘光点也在这里画）
        for idx, cat in enumerate(WORLD_CATEGORIES):
            lit = True if lit_set is None else (cat.key in lit_set)
            self._paint_node(p, cat, NODE_RECTS[cat.key],
                             hover=(hover_category == cat.key),
                             active=(active_category == cat.key), time_s=time_s, t=t,
                             lit=lit, index=idx, spec=spec,
                             click_age=(click_age if click_key == cat.key else -1.0))

        # 14. 点击核心露珠的涟漪反馈
        if click_key == "__core__" and click_age >= 0.0:
            self._paint_core_click_fx(p, click_age, spec)

        p.restore()

    def _paint_core_click_fx(self, p: QPainter, age: float, spec) -> None:
        u = min(1.0, age / 1.15)
        cx, cy = WORLD_CORE_CENTER.x(), WORLD_CORE_CENTER.y()
        for k, delay in enumerate((0.0, 0.16)):
            uu = u - delay
            if uu <= 0.0:
                continue
            rr = 16.0 + 58.0 * (1.0 - (1.0 - uu) ** 2)
            a = int(150 * ((1.0 - uu) ** 1.7))
            if a <= 0:
                continue
            pen = QPen(_with_alpha(spec.accent, a), 1.5 - 0.6 * uu)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), rr, rr * 0.94)
            p.setPen(QPen(_with_alpha(spec.core, int(a * 0.55)), 0.8))
            p.drawEllipse(QPointF(cx, cy), rr * 0.8, rr * 0.75)

    def paint_footer_hint(self, p: QPainter) -> None:
        """底部提示：极简毛玻璃胶囊（发丝级半透明描边 + 顶部微高光）。"""
        r = FOOTER_HINT_RECT
        path = QPainterPath()
        path.addRoundedRect(r, 11.0, 11.0)
        p.save()
        g = QLinearGradient(r.left(), r.top(), r.right(), r.bottom())
        g.setColorAt(0.0, _c(16, 24, 42, 122))
        g.setColorAt(0.55, _c(10, 16, 30, 104))
        g.setColorAt(1.0, _c(6, 10, 22, 118))
        p.fillPath(path, g)
        p.setPen(QPen(_c(255, 255, 255, 30), 0.8))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.setPen(QPen(_c(255, 255, 255, 40), 0.7))
        p.drawLine(QPointF(r.left() + 14.0, r.top() + 1.1),
                   QPointF(r.right() - 14.0, r.top() + 1.1))
        draw_text(p, r, "点击枝头花苞 · 进入分类功能", 8.4, _c(210, 228, 246, 214),
                  families=_FAM, align=Qt.AlignCenter)
        p.restore()

    # ------------------------------------------------------------------
    # 枝头花苞 / 露珠晶核节点
    # ------------------------------------------------------------------
    def _paint_node(self, p: QPainter, cat: WorldCategory, rect: QRectF, *, hover: bool,
                    active: bool, time_s: float, t: float | None = None, lit: bool = True,
                    index: int = 0, spec=None, click_age: float = -1.0) -> None:
        t = float(time_s) if t is None else float(t)
        accent = _node_accent(cat, spec) if spec is not None else _c(*cat.accent)
        phase = index * 1.13
        cy = rect.center().y()
        right_side = cat.key in ("data", "smart")
        bx, by = node_bud_pos(cat.key)
        pulse = 0.5 + 0.5 * math.sin(t * 1.45 + phase)
        boost = 0.0
        if 0.0 <= click_age <= 1.2:
            boost = max(0.0, 1.0 - click_age / 0.95)
        hot = hover or active

        # 绽放程度：0 = 含苞（灰白半透明），1 = 盛放（饱满发光、轻轻呼吸）
        if active:
            bloom = 1.0
        elif hover:
            bloom = 0.9 + 0.06 * pulse
        elif lit:
            bloom = 0.46 + 0.12 * pulse
        else:
            bloom = 0.08
        bloom = max(0.0, min(1.25, bloom + 0.42 * boost))

        # ---- 点击涟漪：从花苞向外扩散的细环 ----
        if 0.0 <= click_age <= 1.25:
            u = min(1.0, click_age / 1.15)
            ring_col = accent if (lit or hot) else _c(208, 220, 234)
            for delay in (0.0, 0.16):
                uu = u - delay
                if uu <= 0.0:
                    continue
                rr = 10.0 + 52.0 * (1.0 - (1.0 - uu) ** 2)
                a = int(150 * ((1.0 - uu) ** 1.7))
                if a <= 0:
                    continue
                p.setPen(QPen(_with_alpha(ring_col, a), 1.5 - 0.6 * uu))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(bx, by), rr, rr * 0.94)
                p.setPen(QPen(_c(255, 255, 255, int(a * 0.55)), 0.8))
                p.drawEllipse(QPointF(bx, by), rr * 0.8, rr * 0.75)

        # ---- 悬停 / 选中 / 点击瞬间的玻璃态底衬（默认无框，节点直接长在枝头）----
        glass_a = (1.0 if hot else (0.45 + 0.55 * boost))
        if hot or boost > 0.02:
            glass = rect.adjusted(-3.0, 2.0, 3.0, -2.0)
            gp = QPainterPath()
            gp.addRoundedRect(glass, 17.0, 17.0)
            ga = int((26 if hot else 18) * glass_a)
            gg = QLinearGradient(glass.topLeft(), glass.bottomRight())
            gg.setColorAt(0.0, _c(226, 242, 255, ga))
            gg.setColorAt(0.45, _c(120, 170, 230, ga // 3))
            gg.setColorAt(1.0, _c(30, 60, 110, ga // 2))
            p.fillPath(gp, gg)
            p.setPen(QPen(_with_alpha(accent, 96 if active else 82), 0.9))
            p.setBrush(Qt.NoBrush)
            p.drawPath(gp)
            # 顶部玻璃高光细线
            p.setPen(QPen(_c(255, 255, 255, 56), 0.8))
            p.drawLine(QPointF(glass.left() + 14.0, glass.top() + 1.2),
                       QPointF(glass.left() + glass.width() * 0.6, glass.top() + 1.2))

        # ---- 花苞 / 露珠晶核 ----
        breathe_scale = 1.0 + 0.06 * boost
        self._draw_bud(p, bx, by, 9.4 * breathe_scale, accent, bloom, pulse,
                       lit or hot, hot, t, phase)

        # ---- 文字标签（轻薄深色毛玻璃微胶囊底托 + 向外偏移 + 柔和深色外发光/阴影）----
        count = len(cat.fids)
        members = bundle_members(cat.fids[0]) if count == 1 else ()
        n_show = len(members) if members else count
        hint_short = _NODE_HINTS.get(cat.key, cat.hint)
        meta = f"{n_show} 项 · {hint_short}"
        tw = 92.0
        if right_side:
            tx = bx - 28.0 - tw
            align = Qt.AlignRight | Qt.AlignVCenter
            cap_x = tx - 6.5
        else:
            tx = bx + 28.0
            align = Qt.AlignLeft | Qt.AlignVCenter
            cap_x = tx - 6.5
        title_rect = QRectF(tx, rect.y() + 2.0, tw, 16.5)
        meta_rect = QRectF(tx, rect.y() + 17.8, tw, 13.5)

        # 微胶囊底托：极低不透明度深色 + 发丝级高光描边，无论背后是光晕还是枝条文字都清晰锐利
        cap = QRectF(cap_x, rect.y() + 0.5, tw + 13.0, 32.0)
        cap_path = QPainterPath()
        cap_path.addRoundedRect(cap, 9.5, 9.5)
        cap_a = 140 if (lit or hot) else 120
        cg = QLinearGradient(cap.topLeft(), cap.bottomLeft())
        cg.setColorAt(0.0, _c(12, 17, 30, cap_a + (10 if hot else 0)))
        cg.setColorAt(1.0, _c(7, 11, 22, cap_a - 12))
        p.fillPath(cap_path, cg)
        if hot:
            # 悬停 / 选中：极淡强调色柔光晕染，代替粗实线框
            halo = QRadialGradient(cap.center(), max(cap.width(), cap.height()) * 0.62)
            halo.setColorAt(0.0, _with_alpha(accent, 34))
            halo.setColorAt(0.7, _with_alpha(accent, 12))
            halo.setColorAt(1.0, _with_alpha(accent, 0))
            p.fillPath(cap_path, halo)
        p.setPen(QPen(_c(255, 255, 255, 34 if hot else 20), 0.8))
        p.setBrush(Qt.NoBrush)
        p.drawPath(cap_path)
        p.setPen(QPen(_c(255, 255, 255, 36 if hot else 22), 0.7))
        p.drawLine(QPointF(cap.left() + 13.0, cap.top() + 1.1),
                   QPointF(cap.left() + cap.width() * 0.56, cap.top() + 1.1))

        title_col = _c(244, 249, 255, 252) if (lit or hot) else _c(186, 198, 214, 222)
        # 柔和深色外发光 / 阴影：先铺一层 2px 下沉暗影，再叠左右 ±1.2px 柔影，最后写正文
        for dx, dy, col in ((0.0, 2.2, _c(0, 0, 0, 228)), (1.2, 2.0, _c(0, 0, 0, 108)),
                            (-1.2, 2.0, _c(0, 0, 0, 108))):
            draw_text(p, title_rect.translated(dx, dy), cat.title, 9.8, col,
                      bold=True, families=_FAM, align=align, elide=True)
        draw_text(p, title_rect, cat.title, 9.8, title_col, bold=True, families=_FAM,
                  align=align, elide=True)
        # 副标题用冷白 / 浅蓝灰（而不是直接取强调色），避免在暗底上偏暗偏糊；
        # 强调色只保留在花苞、晕染与胶囊描边里。
        meta_col = (_c(218, 231, 248, 232) if hot else _c(204, 219, 238, 216)) if (lit or hot) \
            else _c(168, 182, 200, 212)
        for dx, dy, col in ((0.0, 1.9, _c(0, 0, 0, 218)), (1.0, 1.7, _c(0, 0, 0, 96)),
                            (-1.0, 1.7, _c(0, 0, 0, 96))):
            draw_text(p, meta_rect.translated(dx, dy), meta, 7.4, col,
                      families=_FAM, align=align, elide=True)
        draw_text(p, meta_rect, meta, 7.4, meta_col, families=_FAM, align=align, elide=True)

        # ---- 点击后向上飘散的光点 ----
        if 0.0 <= click_age <= 1.35:
            seeds = self._motes.get(cat.key, ())
            mote_col = accent if (lit or hot) else _c(206, 218, 232)
            sprite = self._glow_sprite(mote_col)
            for ang_k, rise, size, delay in seeds:
                local = click_age - delay
                if local <= 0.0:
                    continue
                u = local / 1.0
                if u >= 1.0:
                    continue
                dx = ang_k * (10.0 + 28.0 * u) + math.sin(local * 5.0 + ang_k * 10.0) * 2.4
                dy = -(8.0 + 48.0 * rise * (u ** 0.85))
                alpha = min(1.0, math.sin(math.pi * min(1.0, u * 1.05)) * 1.05)
                rad = size * (0.85 + 0.6 * u)
                self._draw_sprite(p, bx + dx, by + dy, rad * 5.4, sprite, alpha * 0.95)
                p.setPen(Qt.NoPen)
                p.setBrush(_c(255, 255, 255, int(238 * alpha)))
                p.drawEllipse(QPointF(bx + dx, by + dy), rad * 0.72, rad * 0.72)

    def _draw_bud(self, p: QPainter, cx: float, cy: float, r: float, accent: QColor,
                  bloom: float, pulse: float, lit: bool, hot: bool, t: float, phase: float) -> None:
        """花苞 / 露珠晶核：五枚半透明花瓣 + 发光花心；bloom 控制含苞↔盛放。"""
        if lit:
            glow_sprite = self._glow_sprite(accent)
            base_a = 0.24 + 0.15 * pulse
        else:
            glow_sprite = self._glow_sprite(_c(176, 192, 210))
            base_a = 0.09
        gr = r * (2.3 + 1.5 * bloom) * ((0.96 + 0.08 * pulse) if lit else 1.0)
        self._draw_sprite(p, cx, cy, gr, glow_sprite,
                          min(0.85, base_a + 0.28 * bloom + (0.18 if hot else 0.0)))
        # 悬停 / 盛放时的外圈光晕细环
        if hot or bloom > 0.7:
            ring_col = accent if lit else _c(214, 224, 236)
            p.save()
            p.setPen(QPen(_with_alpha(ring_col, int(66 + 52 * pulse)), 0.9))
            p.setBrush(Qt.NoBrush)
            rr = r * (1.55 + 0.35 * bloom + 0.12 * pulse)
            p.drawEllipse(QPointF(cx, cy), rr, rr)
            p.restore()

        # 五枚花瓣：含苞时短而收拢，绽放时舒展外翻；随微风极轻地摆动
        n_pet = 5
        for i in range(n_pet):
            ang = (-90.0 + i * (360.0 / n_pet)
                   + math.sin(t * 0.6 + phase + i * 1.3) * (1.2 + 2.6 * bloom))
            length = r * (1.05 + 1.45 * bloom)
            width = r * (0.62 + 0.30 * bloom)
            p.save()
            p.translate(cx, cy)
            p.rotate(ang)
            path = QPainterPath()
            path.moveTo(0.0, 0.0)
            path.cubicTo(width, -length * 0.28, width * 0.72, -length * 0.86, 0.0, -length)
            path.cubicTo(-width * 0.72, -length * 0.86, -width, -length * 0.28, 0.0, 0.0)
            path.closeSubpath()
            g = QLinearGradient(0.0, 0.0, 0.0, -length)
            if lit:
                g.setColorAt(0.0, _with_alpha(accent, int(118 + 90 * bloom)))
                g.setColorAt(0.55, _with_alpha(accent, int(58 + 88 * bloom)))
                g.setColorAt(1.0, _c(255, 255, 255, int(40 + 88 * bloom)))
                edge = _with_alpha(accent, int(148 + 70 * bloom))
            else:
                g.setColorAt(0.0, _c(196, 208, 222, 112))
                g.setColorAt(0.6, _c(170, 184, 200, 82))
                g.setColorAt(1.0, _c(222, 232, 244, 104))
                edge = _c(212, 224, 238, 128)
            p.setPen(QPen(edge, 0.75))
            p.setBrush(g)
            p.drawPath(path)
            if bloom > 0.25:
                p.setPen(QPen(_c(255, 255, 255, int(40 + 68 * bloom)), 0.55))
                p.drawLine(QPointF(0.0, -length * 0.12), QPointF(0.0, -length * 0.78))
            p.restore()

        # 花心露珠 / 晶核
        orb_r = r * (0.60 + 0.32 * bloom)
        rg = QRadialGradient(QPointF(cx - orb_r * 0.28, cy - orb_r * 0.30), orb_r * 1.9)
        if lit:
            rg.setColorAt(0.0, _c(255, 255, 255, 252))
            rg.setColorAt(0.34, _with_alpha(accent, 238))
            rg.setColorAt(0.74, _with_alpha(accent, 170))
            rg.setColorAt(1.0, _with_alpha(accent, 24))
        else:
            rg.setColorAt(0.0, _c(244, 248, 255, 230))
            rg.setColorAt(0.40, _c(206, 218, 232, 194))
            rg.setColorAt(0.80, _c(176, 190, 208, 118))
            rg.setColorAt(1.0, _c(176, 190, 208, 10))
        p.setPen(Qt.NoPen)
        p.setBrush(rg)
        p.drawEllipse(QPointF(cx, cy), orb_r, orb_r)
        # 露珠高光
        p.setBrush(_c(255, 255, 255, 208 if lit else 148))
        p.drawEllipse(QPointF(cx - orb_r * 0.30, cy - orb_r * 0.32), orb_r * 0.24, orb_r * 0.17)

    # ------------------------------------------------------------------
    # 分类浮层（点击枝头节点后展开该分类下的功能列表）
    # ------------------------------------------------------------------
    def paint_overlay(self, p: QPainter, width: int, height: int, category: WorldCategory, *,
                      hover_key: str = "", is_enabled=None, value_for=None) -> None:
        # 压暗后面的世界树（略留通透，保持玻璃态层次）
        p.fillRect(QRectF(0, 50, width, height - 50), _c(2, 6, 14, 118))
        card = OVERLAY_RECT
        accent = _c(*category.accent)
        glow(p, card.center().x(), card.center().y(), 270, accent, 22)
        # 极简通透毛玻璃卡片：大圆角 + 低不透明度深色底 + 1px 发丝半透明边框 + 顶部渐隐高光
        path = QPainterPath()
        path.addRoundedRect(card, 18.0, 18.0)
        g = QLinearGradient(card.topLeft(), card.bottomRight())
        g.setColorAt(0.0, _c(15, 20, 32, 216))
        g.setColorAt(0.55, _c(11, 16, 28, 208))
        g.setColorAt(1.0, _c(6, 10, 20, 218))
        p.fillPath(path, g)
        # 强调色只做极淡的边缘光晕晕染，不画粗亮边框
        edge = QLinearGradient(card.left(), 0.0, card.right(), 0.0)
        edge.setColorAt(0.0, _with_alpha(accent, 0))
        edge.setColorAt(0.5, _with_alpha(accent, 26))
        edge.setColorAt(1.0, _with_alpha(accent, 0))
        p.save()
        p.setClipPath(path)
        p.fillRect(QRectF(card.left(), card.bottom() - 64.0, card.width(), 64.0), edge)
        # 顶部渐隐高光
        hl = QLinearGradient(card.left(), 0.0, card.right(), 0.0)
        hl.setColorAt(0.0, _c(255, 255, 255, 0))
        hl.setColorAt(0.5, _c(255, 255, 255, 56))
        hl.setColorAt(1.0, _c(255, 255, 255, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(hl)
        p.drawRect(QRectF(card.left() + 18.0, card.top() + 0.8, card.width() - 36.0, 1.0))
        p.restore()
        p.setPen(QPen(_c(255, 255, 255, 30), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        inner = card.adjusted(5, 5, -5, -5)
        inner_path = QPainterPath()
        inner_path.addRoundedRect(inner, 14.0, 14.0)
        p.setPen(QPen(_c(255, 255, 255, 10), 0.8))
        p.drawPath(inner_path)

        # 标题区
        draw_text(p, QRectF(54, 76, 240, 14), "WORLD TREE // BRANCH NODE", 8.0,
                  _c(accent.red(), accent.green(), accent.blue(), 165), families=_FAM_EN,
                  align=Qt.AlignLeft | Qt.AlignVCenter)
        draw_text(p, QRectF(54, 89, 300, 27), category.title, 14.0, _c(246, 251, 255),
                  bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        bundle = bundle_members(category.fids[0]) if len(category.fids) == 1 else ()
        meta = (f"整合 {len(bundle)} 项功能 · {category.hint}" if bundle
                else f"{len(category.fids)} 项功能 · {category.hint}")
        draw_text(p, QRectF(54, 117, 330, 16), meta, 9.0,
                  _c(170, 204, 236), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)

        # 返回按钮：毛玻璃胶囊 + 细线箭头
        back_hot = hover_key == "wt_back"
        brect = OVERLAY_BACK_RECT
        bpath = QPainterPath()
        bpath.addRoundedRect(brect, 13.0, 13.0)
        if back_hot:
            bg = QLinearGradient(brect.topLeft(), brect.bottomRight())
            bg.setColorAt(0.0, _with_alpha(accent, 58))
            bg.setColorAt(1.0, _with_alpha(accent, 22))
            p.fillPath(bpath, bg)
        else:
            p.fillPath(bpath, _c(255, 255, 255, 14))
        p.setPen(QPen(_with_alpha(accent, 150) if back_hot else _c(255, 255, 255, 30), 0.9))
        p.setBrush(Qt.NoBrush)
        p.drawPath(bpath)
        # 左箭头（1.2px 细线）
        ax, ay = brect.x() + 15.0, brect.center().y()
        p.setPen(QPen(_with_alpha(accent, 235), 1.2))
        p.drawLine(QPointF(ax + 4, ay - 4), QPointF(ax, ay))
        p.drawLine(QPointF(ax, ay), QPointF(ax + 4, ay + 4))
        p.drawLine(QPointF(ax, ay), QPointF(ax + 7, ay))
        draw_text(p, QRectF(brect.x() + 25, brect.y(), brect.width() - 29, brect.height()),
                  "返回", 9.2, _c(232, 246, 252) if back_hot else _c(186, 208, 222),
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)

        p.setPen(QPen(_c(255, 255, 255, 22), 0.8))
        p.drawLine(QPointF(52, 140.0), QPointF(card.right() - 18, 140.0))

        # 功能列表
        for i, fid in enumerate(category.fids):
            spec = feature_spec(fid)
            row = overlay_row_rect(i)
            hot = hover_key == f"wt_row:{i}"
            unavailable = spec.status == "暂未实现"
            enabled = bool(is_enabled(fid)) if is_enabled is not None else True
            enabled = enabled and not unavailable
            rpath = QPainterPath()
            rpath.addRoundedRect(row, 10.0, 10.0)
            if hot:
                rg = QLinearGradient(row.topLeft(), row.topRight())
                rg.setColorAt(0.0, _with_alpha(accent, 54))
                rg.setColorAt(0.55, _with_alpha(accent, 24))
                rg.setColorAt(1.0, _c(255, 255, 255, 12))
                p.fillPath(rpath, rg)
            else:
                p.fillPath(rpath, _c(255, 255, 255, 9))
            p.setPen(QPen(_with_alpha(accent, 118) if hot else _c(255, 255, 255, 20), 0.9))
            p.setBrush(Qt.NoBrush)
            p.drawPath(rpath)
            if hot:
                # 选中态：左侧一缕极细强调色柔光，代替粗实线框
                glow(p, row.x() + 2.0, row.center().y(), 8.0, accent, 66)
                p.setPen(QPen(_with_alpha(accent, 170), 1.2))
                p.drawLine(QPointF(row.x() + 2.0, row.y() + 14.0),
                           QPointF(row.x() + 2.0, row.bottom() - 14.0))

            # 状态点
            dx, dy = row.x() + 16.0, row.center().y()
            dot_col = _c(100, 236, 250, 235) if enabled else _c(112, 130, 146, 190)
            glow(p, dx, dy, 8, dot_col, 80 if enabled else 35)
            p.setPen(Qt.NoPen)
            p.setBrush(dot_col)
            p.drawEllipse(QPointF(dx, dy), 3.1, 3.1)

            title_col = _c(240, 248, 255) if not unavailable else _c(150, 166, 182)
            draw_text(p, QRectF(row.x() + 27, row.y() + 7, 236, 19), spec.title, 11.0,
                      title_col, bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            draw_text(p, QRectF(row.x() + 27, row.y() + 27, 238, 16), spec.summary, 8.6,
                      _c(150, 180, 214) if not unavailable else _c(102, 118, 136), families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

            val = str(value_for(fid)) if value_for is not None else "—"
            val_col = _c(180, 240, 255) if enabled else _c(124, 146, 164)
            draw_text(p, QRectF(row.right() - 148, row.y() + 10, 122, 36), val, 10.0,
                      val_col, bold=True, families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter, elide=True)

            # 右箭头
            cx, cy = row.right() - 18.0, row.center().y()
            p.setPen(QPen(_c(accent.red(), accent.green(), accent.blue(), 200 if hot else 105), 1.4))
            p.drawLine(QPointF(cx - 3.5, cy - 4.5), QPointF(cx + 1.0, cy))
            p.drawLine(QPointF(cx + 1.0, cy), QPointF(cx - 3.5, cy + 4.5))

        # 整合模块：入口行下方展示整合进来的子功能明细（仅展示，整块区域点击都进入整合窗口）
        if bundle:
            sub_members = bundle[1:]
            cols = _bundle_sub_cols(len(sub_members))
            slots = _bundle_sub_slots(len(sub_members))
            rows = (max(r for _, r in slots) + 1) if slots else 0
            cell_w = ((OVERLAY_BUNDLE_SUB_W - OVERLAY_SUB_COL_GAP * (cols - 1)) / cols) if cols > 1 else OVERLAY_BUNDLE_SUB_W
            for j, sfid in enumerate(sub_members):
                sspec = feature_spec(sfid)
                col, row_i = slots[j]
                sx = OVERLAY_ROW_X + col * (cell_w + OVERLAY_SUB_COL_GAP)
                sy = OVERLAY_BUNDLE_SUB_Y0 + row_i * OVERLAY_BUNDLE_SUB_STEP
                sr = QRectF(sx, sy, cell_w, OVERLAY_BUNDLE_SUB_H)
                spath = QPainterPath()
                spath.addRoundedRect(sr, 8.0, 8.0)
                p.fillPath(spath, _c(255, 255, 255, 8))
                p.setPen(QPen(_c(255, 255, 255, 18), 0.8))
                p.setBrush(Qt.NoBrush)
                p.drawPath(spath)
                sd_x, sd_y = sr.x() + 12.0, sr.center().y()
                p.setPen(Qt.NoPen)
                p.setBrush(_with_alpha(accent, 195))
                p.drawEllipse(QPointF(sd_x, sd_y), 2.2, 2.2)
                stitle = sspec.title
                for prefix in ("任务模式 · ", "工作模式 · ", "游戏模式 · "):
                    if stitle.startswith(prefix):
                        stitle = stitle[len(prefix):]
                if cols == 1:
                    draw_text(p, QRectF(sr.x() + 26, sr.y() + 3, 268, 17), stitle, 9.4,
                              _c(222, 238, 252), bold=True, families=_FAM,
                              align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
                    draw_text(p, QRectF(sr.x() + 26, sr.y() + 20, 268, 15), sspec.summary, 7.8,
                              _c(128, 158, 194), families=_FAM,
                              align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
                    sval = str(value_for(sfid)) if value_for is not None else "—"
                    draw_text(p, QRectF(sr.right() - 132, sr.y() + 4, 118, 32), sval, 9.2,
                              _c(180, 240, 255), bold=True, families=_FAM,
                              align=Qt.AlignRight | Qt.AlignVCenter, elide=True)
                else:
                    draw_text(p, QRectF(sr.x() + 20, sr.y() + 3, cell_w - 26, 17), stitle, 8.8,
                              _c(222, 238, 252), bold=True, families=_FAM,
                              align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
                    draw_text(p, QRectF(sr.x() + 20, sr.y() + 20, cell_w - 26, 15), sspec.summary, 7.4,
                              _c(128, 158, 194), families=_FAM,
                              align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            last_bottom = (OVERLAY_BUNDLE_SUB_Y0 + (rows - 1) * OVERLAY_BUNDLE_SUB_STEP
                           + OVERLAY_BUNDLE_SUB_H)
            note_y = last_bottom + 12.0
            draw_text(p, QRectF(card.x() + 24, note_y, card.width() - 48, 16),
                      f"{len(bundle)} 项功能已合并为一个入口 · 点击浮层内任意位置进入整合窗口",
                      8.2, _c(136, 178, 206), families=_FAM, align=Qt.AlignCenter)

        hint_text = ("点击功能进入对应模块 · 点击空白处或 Esc 返回世界树" if not bundle
                     else "点击整合模块进入统一窗口 · 点击空白处或 Esc 返回世界树")
        draw_text(p, QRectF(card.x() + 20, card.bottom() - 22, card.width() - 40, 16),
                  hint_text, 8.4, _c(120, 160, 156),
                  families=_FAM, align=Qt.AlignCenter)


# 全局共用渲染器（静态底图按尺寸/DPR 缓存）
_RENDERER: WorldTreeRenderer | None = None


def get_world_tree_renderer() -> WorldTreeRenderer:
    global _RENDERER
    if _RENDERER is None:
        _RENDERER = WorldTreeRenderer()
    return _RENDERER
