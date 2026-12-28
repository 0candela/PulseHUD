"""顶栏（状态点 + 设备名/状态、关闭 ×、区间名、锁、设置齿轮）：移植 C# `PaintScene` 顶栏段。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen

from ..theme import with_alpha
from .primitives import (
    brighten, draw_text, glow, holo_stops, lin_grad, lock_grad, norm_text_path, rgb, rounded_path,
    translate_path,
)

_ZONE_FAMILIES = ["DengXian", "等线", "Microsoft YaHei UI"]
_NAME_SIZE = 10  # Microsoft YaHei UI 7.5pt ≈ 10px

# 右上角悬浮控件（齿轮 / 锁 / 区间文字 / 关闭 ×）共用同一槽位尺寸与垂直中心线。
HEADER_SLOT_W = 24.0
HEADER_SLOT_H = 22.0
HEADER_SLOT_GAP = 2.0
HEADER_CENTER_Y = 14.2
# 四个元素共享同一视觉高度：图标外框 11.6（与关闭 × 可见外廓一致），文字字号 11.8
# （文字路径高度约 11.1，与图标外框一致）；视觉间距从关闭 × 向左依次按 9.0 排布。
HEADER_LABEL_SIZE = 11.8
HEADER_ICON_SIZE = 11.6
HEADER_LOCK_W = 10.8
HEADER_OPTICAL_GAP = 9.0


@dataclass(frozen=True)
class HeaderLayout:
    close_l: float
    z_right: float
    lock_l: float
    lock_t: float
    pal_l: float
    zone_max: float
    slot_w: float = HEADER_SLOT_W
    slot_h: float = HEADER_SLOT_H
    slot_gap: float = HEADER_SLOT_GAP
    center_y: float = HEADER_CENTER_Y


def header_layout(zone_names) -> HeaderLayout:
    """右上角悬浮控件按统一槽位高度、宽度、间距和中心线排布。

    区间名较长时统一加宽全部槽位，避免文字溢出到相邻控件。
    """
    max_w = 0.0
    for name in zone_names:
        w = norm_text_path(name or "", HEADER_LABEL_SIZE, families=_ZONE_FAMILIES).boundingRect().width()
        max_w = max(max_w, w)
    slot_w = max(HEADER_SLOT_W, max_w)
    close_l = 299.0
    z_right = close_l - 8.0
    close_cx = close_l + 5.0
    pitch = slot_w + HEADER_SLOT_GAP
    lock_l = close_cx - 2.0 * pitch - slot_w / 2.0
    lock_t = HEADER_CENTER_Y - HEADER_SLOT_H / 2.0
    pal_l = close_cx - 3.0 * pitch - slot_w / 2.0
    return HeaderLayout(close_l, z_right, lock_l, lock_t, pal_l, max_w, slot_w=slot_w)


def header_slot_rects(layout: HeaderLayout) -> dict[str, QRectF]:
    """返回四个悬浮控件共用的等尺寸点击/布局槽位（左→右：齿轮、锁、文字、关闭）。"""
    pitch = layout.slot_w + layout.slot_gap
    cx = layout.close_l + 5.0
    top = layout.center_y - layout.slot_h / 2.0
    slots: dict[str, QRectF] = {}
    for key in ("close", "label", "lock", "gear"):
        slots[key] = QRectF(cx - layout.slot_w / 2.0, top, layout.slot_w, layout.slot_h)
        cx -= pitch
    return {
        "gear": slots["gear"],
        "lock": slots["lock"],
        "label": slots["label"],
        "close": slots["close"],
    }


def header_optical_centers(layout: HeaderLayout) -> dict[str, float]:
    """以关闭 × 为基准向左依次排布：可见间距一致，文字按最宽区间名预留宽度。"""
    half_icon = HEADER_ICON_SIZE / 2.0
    half_label = max(layout.zone_max, 0.0) / 2.0
    close_cx = layout.close_l + 5.0
    right = close_cx - half_icon - HEADER_OPTICAL_GAP
    label_cx = right - half_label
    right = label_cx - half_label - HEADER_OPTICAL_GAP
    lock_cx = right - half_icon
    right = lock_cx - half_icon - HEADER_OPTICAL_GAP
    gear_cx = right - half_icon
    return {
        "gear": gear_cx,
        "lock": lock_cx,
        "label": label_cx,
        "close": close_cx,
    }


@dataclass
class HeaderState:
    locked: bool = False
    panel_open: bool = False
    label: str = "待机"
    label_color: QColor | None = None
    accent: QColor | None = None
    hr: int = 0
    zones: tuple[str, ...] | None = None
    layout: HeaderLayout | None = None
    close_hot: bool = False


def resolve_device_display_name(cfg, actual_name: str) -> str:
    """左上角设备名称：自定义过则按自定义值（允许空字符串=留白），否则跟随实际设备名。"""
    if bool(getattr(cfg, "device_name_custom", False)):
        return str(getattr(cfg, "device_name", "") or "")
    return str(actual_name or "心率设备")


def paint_status(p: QPainter, connected: bool, busy: bool, text: str, *,
                 dot_show: bool = True, dot_color: QColor | None = None) -> None:
    """左上角状态点 + 设备名/状态文字（C# PaintScene 10330~10353）。

    dot_show=False 时隐藏圆点；dot_color 仅在已连接时替换原版绿色圆点。
    """
    if dot_show:
        if connected and dot_color is not None:
            dot = QColor(dot_color)
            dot.setAlpha(255)
        elif connected:
            dot = rgb(53, 208, 127)
        else:
            dot = rgb(255, 176, 46) if busy else rgb(88, 96, 116)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(dot)
        p.drawEllipse(QRectF(12.0, 9.0, 6.0, 6.0))
        p.restore()
    # 0% 纯透/低透磨砂下都保持可读：浅灰白 + 深色微阴影
    draw_text(p, QRectF(23.0, 5.4, 182.0, 17.0), text or "", _NAME_SIZE, rgb(0, 0, 0, 150),
              align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
    draw_text(p, QRectF(23.0, 4.0, 182.0, 17.0), text or "", _NAME_SIZE, rgb(206, 224, 244),
              align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)


def paint_holo_close_x(p: QPainter, cx: float, cy: float, *,
                       hot: bool = False, scale: float = 1.0, shadow: bool = False) -> None:
    """全息关闭 ×：四段短斜线围出中心留缝的空心 ×，悬停带淡雾圆。

    调律设置页、监测面板与主界面共用同一套几何与配色。
    """
    if hot:
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(255, 255, 255, 16))
        p.drawEllipse(QPointF(cx, cy), 12.0 * scale, 12.0 * scale)
        p.restore()
    inner = 4.6 * scale
    outer = 6.9 * scale
    if shadow:
        p.save()
        pen_sh = QPen(rgb(0, 0, 0, 140), 2.0 * scale)
        pen_sh.setCapStyle(Qt.RoundCap)
        p.setPen(pen_sh)
        for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            p.drawLine(QPointF(cx + dx * inner, cy + dy * inner + 1.2 * scale),
                       QPointF(cx + dx * outer, cy + dy * outer + 1.2 * scale))
        p.restore()
    p.save()
    pen = QPen(rgb(248, 252, 255, 246) if hot else rgb(176, 210, 236, 200), 1.25 * scale)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        p.drawLine(QPointF(cx + dx * inner, cy + dy * inner),
                   QPointF(cx + dx * outer, cy + dy * outer))
    p.restore()


# 主悬浮窗右上角关闭 × 的绘制缩放：比设置页/监测面板的关闭键更小一号，视觉更轻。
MAIN_CLOSE_SCALE = 0.74


def paint_close_x(p: QPainter, layout: HeaderLayout, *, hot: bool = False) -> None:
    """右上角关闭 ×：与调律设置页一致的四段式空心 × + 深色投影，缩小于其他页面。"""
    slot = header_slot_rects(layout)["close"]
    paint_holo_close_x(p, slot.center().x(), layout.center_y, hot=hot,
                       scale=MAIN_CLOSE_SCALE, shadow=True)


def _paint_header_lock(p: QPainter, cx: float, cy: float, locked: bool) -> None:
    """锁图标：开/闭锁共用同一外框与垂直中心，颜色、渐变、光晕风格保持不变。"""
    h = HEADER_ICON_SIZE
    w = HEADER_LOCK_W
    pen_w = 1.5
    top = cy - h / 2.0 + pen_w / 2.0
    bottom = cy + h / 2.0
    body_h = h * 0.52
    body_top = bottom - body_h
    x = cx - w / 2.0
    body = QRectF(x, body_top, w, body_h)
    # 开/闭锁使用同一光晕半径，仅保留亮度差异，避免状态切换时视觉外廓变化。
    glow(p, cx, cy, 10.0, rgb(56, 232, 255), 96 if locked else 78)
    p.save()
    g = lock_grad(QRectF(x, top - 1.0, w, h))
    pen = QPen(QBrush(g), pen_w)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    arc_h = (body_top - top) + 0.8
    if locked:
        sx, sw = x + w * 0.15, w * 0.70
        yy = top + arc_h / 2.0
        p.drawArc(QRectF(sx, top, sw, arc_h), 0, 180 * 16)
        p.drawLine(QPointF(sx, yy), QPointF(sx, body_top + 0.6))
        p.drawLine(QPointF(sx + sw, yy), QPointF(sx + sw, body_top + 0.6))
    else:
        sx, sw = x + w * 0.28, w * 0.66
        yy = top + arc_h / 2.0
        p.drawArc(QRectF(sx, top, sw, arc_h), 0, 180 * 16)
        p.drawLine(QPointF(sx, yy), QPointF(sx, body_top + 0.6))
    p.restore()
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(lock_grad(body)))
    p.drawPath(rounded_path(body, 2.0))
    p.setBrush(rgb(10, 18, 40))
    key_y = body_top + body_h * 0.47
    p.drawEllipse(QPointF(cx, key_y), 1.15, 1.15)
    p.drawRect(QRectF(cx - 0.58, key_y + 0.45, 1.16, 2.1))
    p.restore()


def _paint_header_gear(p: QPainter, cx: float, cy: float) -> None:
    """设置齿轮：以 (cx, cy) 为统一视觉中心，外框尺寸与锁、关闭 × 一致。"""
    r = HEADER_ICON_SIZE / 2.0
    glow(p, cx, cy, 9.2, rgb(56, 232, 255), 58)
    p.save()
    g = lock_grad(QRectF(cx - r, cy - r, HEADER_ICON_SIZE, HEADER_ICON_SIZE))
    pen_w = 1.3
    pen = QPen(QBrush(g), pen_w)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    end_r = r - pen_w / 2.0
    ring_r = end_r * 0.66
    hub_r = end_r * 0.38
    dot_r = end_r * 0.29
    for j in range(8):
        ang = j * math.pi / 4.0
        dx, dy = math.cos(ang), math.sin(ang)
        p.drawLine(QPointF(cx + dx * hub_r, cy + dy * hub_r),
                   QPointF(cx + dx * end_r, cy + dy * end_r))
    p.drawEllipse(QPointF(cx, cy), ring_r, ring_r)
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(12, 20, 42))
    p.drawEllipse(QPointF(cx, cy), dot_r, dot_r)
    p.setPen(QPen(QBrush(g), 1.05))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(cx, cy), dot_r, dot_r)
    p.restore()


def paint_header(p: QPainter, width: float, state: HeaderState) -> None:
    """顶栏右侧（区间名 / 关闭 / 锁 / 齿轮）。旧签名保持不变，供测试与旧调用使用。"""
    layout = state.layout or header_layout(state.zones or ("巡航", "同调", "过载", "临界", "爆星"))
    centers = header_optical_centers(layout)
    accent = state.accent or QColor(56, 232, 255)

    if not state.locked or state.panel_open:
        paint_close_x(p, layout, hot=state.close_hot)

    if not state.panel_open:
        color = state.label_color or rgb(110, 118, 135)
        path = norm_text_path(state.label or "", HEADER_LABEL_SIZE, families=_ZONE_FAMILIES)
        b = path.boundingRect()
        path = translate_path(path, centers["label"] - b.width() / 2.0,
                              layout.center_y - b.height() / 2.0)
        p.save()
        # 深色投影保证亮壁纸下清晰
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(0, 0, 0, 150))
        p.drawPath(translate_path(path, 0.0, 1.4))
        if state.hr > 0:
            pen = QPen(rgb(accent.red(), accent.green(), accent.blue(), 34), 3.0)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            p.setPen(Qt.NoPen)
            p.setBrush(brighten(accent, 0.42))
            p.drawPath(path)
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(142, 152, 172))
            p.drawPath(path)
        p.restore()

    if state.panel_open:
        return

    _paint_header_lock(p, centers["lock"], layout.center_y, state.locked)

    if state.locked:
        return

    _paint_header_gear(p, centers["gear"], layout.center_y)