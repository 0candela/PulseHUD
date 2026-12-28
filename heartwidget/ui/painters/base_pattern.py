"""底色样式：叠加在背景底色的 6 种纹样（蜂巢网格 / 赛博方格 / 电路蚀刻 / 菱形晶格 / 点阵光幕 / 等高波纹）。

所有纹样按目标矩形尺寸自适应密度，绘制结果写入背景缓存；主悬浮窗不增加逐帧开销。
不透明度由 opacity（0..1）统一控制。
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen

from .primitives import rgb

BASE_PATTERNS: tuple[tuple[int, str, str], ...] = (
    (0, "honeycomb", "蜂巢网格"),
    (1, "grid", "赛博方格"),
    (2, "circuit", "电路蚀刻"),
    (3, "diamond", "菱形晶格"),
    (4, "dots", "点阵光幕"),
    (5, "contour", "等高波纹"),
)
BASE_PATTERN_NAMES: tuple[str, ...] = tuple(name for _, _, name in BASE_PATTERNS)
BASE_PATTERN_COUNT = len(BASE_PATTERNS)


def base_pattern_name(idx) -> str:
    try:
        i = int(idx)
    except (TypeError, ValueError):
        i = 0
    if 0 <= i < BASE_PATTERN_COUNT:
        return BASE_PATTERN_NAMES[i]
    return BASE_PATTERN_NAMES[0]


def _mix(a: QColor, b: QColor, u: float, alpha: float) -> QColor:
    u = max(0.0, min(1.0, float(u)))
    return QColor(
        int(a.red() + (b.red() - a.red()) * u),
        int(a.green() + (b.green() - a.green()) * u),
        int(a.blue() + (b.blue() - a.blue()) * u),
        max(0, min(255, int(alpha))),
    )


def paint_base_pattern(p: QPainter, rect: QRectF, style: int,
                       opacity: float = 1.0, *,
                       color_a: QColor | None = None,
                       color_b: QColor | None = None) -> None:
    """在 rect 内绘制底色纹样；opacity=0 时不绘制，1.0 为纹样基准透明度。"""
    w, h = float(rect.width()), float(rect.height())
    op = max(0.0, min(1.0, float(opacity)))
    if w <= 2.0 or h <= 2.0 or op <= 0.0:
        return
    try:
        idx = int(style)
    except (TypeError, ValueError):
        idx = 0
    if not (0 <= idx < BASE_PATTERN_COUNT):
        idx = 0
    ca = QColor(color_a) if color_a is not None else rgb(86, 206, 255)
    cb = QColor(color_b) if color_b is not None else rgb(156, 118, 250)
    ca.setAlpha(255)
    cb.setAlpha(255)
    lw = max(0.7, min(1.35, h * 0.0105))

    p.save()
    # 与调用方预设的裁剪区域（例如挖掉心电图框）相交，而不是覆盖掉外层裁剪
    p.setClipRect(rect, Qt.IntersectClip)
    p.setRenderHint(QPainter.Antialiasing, True)
    base_op = p.opacity()
    p.translate(rect.x(), rect.y())
    if idx == 0:
        _honeycomb(p, w, h, lw, op, ca, cb)
    elif idx == 1:
        _grid(p, w, h, lw, op, ca, cb)
    elif idx == 2:
        _circuit(p, w, h, lw, op, ca, cb)
    elif idx == 3:
        _diamond(p, w, h, lw, op, ca, cb)
    elif idx == 4:
        _dots(p, w, h, op, ca, cb)
    else:
        _contour(p, w, h, lw, op, ca, cb)
    p.setOpacity(base_op)
    p.restore()


# ----------------------------------------------------------------------
# 0) 蜂巢网格
# ----------------------------------------------------------------------
def _honeycomb(p: QPainter, w: float, h: float, lw: float, op: float, ca: QColor, cb: QColor) -> None:
    r = max(4.8, min(14.0, h * 0.095))
    dx = r * 1.5
    dy = r * math.sqrt(3.0)
    grad = QLinearGradient(0.0, 0.0, w, h)
    grad.setColorAt(0.0, _mix(ca, cb, 0.0, 172.0 * op))
    grad.setColorAt(0.5, _mix(ca, cb, 0.5, 205.0 * op))
    grad.setColorAt(1.0, _mix(ca, cb, 1.0, 165.0 * op))
    cols = int(w / dx) + 2
    rows = int(h / dy) + 2
    for col in range(-1, cols):
        cx = col * dx
        for row in range(-1, rows):
            cy = row * dy + (dy * 0.5 if (col & 1) else 0.0)
            path = QPainterPath()
            for k in range(6):
                ang = math.radians(60.0 * k)
                pt = QPointF(cx + math.cos(ang) * r, cy + math.sin(ang) * r)
                if k == 0:
                    path.moveTo(pt)
                else:
                    path.lineTo(pt)
            path.closeSubpath()
            u = max(0.0, min(1.0, cx / max(1.0, w)))
            if (col * 3 + row * 5) % 11 == 0:
                p.setPen(Qt.NoPen)
                p.setBrush(_mix(ca, cb, u, 24.0 * op))
                p.drawPath(path)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QBrush(grad), lw))
            p.drawPath(path)
            # 每隔几格加一个发光节点，增强科技感
            if (col * 2 + row) % 5 == 0:
                p.setPen(Qt.NoPen)
                p.setBrush(_mix(ca, cb, u, 150.0 * op))
                p.drawEllipse(QPointF(cx, cy), max(0.75, lw * 0.85), max(0.75, lw * 0.85))


# ----------------------------------------------------------------------
# 1) 赛博方格
# ----------------------------------------------------------------------
def _grid(p: QPainter, w: float, h: float, lw: float, op: float, ca: QColor, cb: QColor) -> None:
    sp = max(8.0, min(28.0, h * 0.20))
    # 细网格
    p.setPen(QPen(_mix(ca, cb, 0.15, 88.0 * op), lw * 0.8))
    x = sp
    i = 1
    while x < w:
        p.drawLine(QPointF(x, 0.0), QPointF(x, h))
        x += sp
        i += 1
    y = sp
    while y < h:
        p.drawLine(QPointF(0.0, y), QPointF(w, y))
        y += sp
    # 主网格 + 交点十字
    p.setPen(QPen(_mix(ca, cb, 0.4, 178.0 * op), lw))
    for cx in range(4):
        gx = sp * 2.0 + cx * sp * 4.0
        if gx < w:
            p.drawLine(QPointF(gx, 0.0), QPointF(gx, h))
    for cy in range(4):
        gy = sp * 2.0 + cy * sp * 4.0
        if gy < h:
            p.drawLine(QPointF(0.0, gy), QPointF(w, gy))
    # 节点
    p.setPen(Qt.NoPen)
    for gx_i in range(3):
        gx = sp * 2.0 + gx_i * sp * 4.0
        if gx >= w:
            break
        for gy_i in range(3):
            gy = sp * 2.0 + gy_i * sp * 4.0
            if gy >= h:
                break
            p.setBrush(_mix(ca, cb, 0.35 + 0.2 * ((gx_i + gy_i) % 2), 185.0 * op))
            s = max(1.0, lw * 1.1)
            p.drawRect(QRectF(gx - s, gy - s, s * 2.0, s * 2.0))
            # 四角短刻度
            p.setPen(QPen(_mix(ca, cb, 0.55, 130.0 * op), lw * 0.8))
            p.drawLine(QPointF(gx - 7.0, gy), QPointF(gx - 3.0, gy))
            p.drawLine(QPointF(gx + 3.0, gy), QPointF(gx + 7.0, gy))
            p.setPen(Qt.NoPen)


# ----------------------------------------------------------------------
# 2) 电路蚀刻
# ----------------------------------------------------------------------
def _circuit(p: QPainter, w: float, h: float, lw: float, op: float, ca: QColor, cb: QColor) -> None:
    sp = max(7.0, min(24.0, h * 0.24))
    rows = int(h / sp) + 1
    for r in range(-1, rows + 1):
        y = sp * 0.55 + r * sp
        if y < -sp * 0.5 or y > h + sp * 0.5:
            continue
        u = max(0.0, min(1.0, y / max(1.0, h)))
        col_main = _mix(ca, cb, u, 145.0 * op)
        col_soft = _mix(ca, cb, 1.0 - u, 95.0 * op)
        x = -sp * (0.4 + ((r * 5) % 4) * 0.35)
        seg_i = 0
        while x < w + sp * 0.3:
            seg = sp * (1.2 + ((r * 7 + seg_i * 3) % 4) * 0.42)
            x2 = min(w + sp * 0.5, x + seg)
            jog = sp * 0.28 * (1 if (r + seg_i) % 2 == 0 else -1)
            mid = x + seg * 0.5
            path = QPainterPath()
            path.moveTo(QPointF(x, y))
            path.lineTo(QPointF(mid - sp * 0.28, y))
            path.lineTo(QPointF(mid, y + jog))
            path.lineTo(QPointF(x2, y + jog))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(col_main, lw))
            p.drawPath(path)
            # 端点焊盘
            p.setPen(QPen(col_soft, lw))
            p.drawLine(QPointF(mid - sp * 0.28, y), QPointF(mid - sp * 0.28, y + jog * 1.6))
            p.setPen(Qt.NoPen)
            p.setBrush(col_main)
            rr = max(1.15, lw * 1.2)
            p.drawEllipse(QPointF(x, y), rr, rr)
            p.drawEllipse(QPointF(x2, y + jog), rr, rr)
            # 竖向过孔
            if seg_i % 2 == 0:
                p.setBrush(col_soft)
                p.drawEllipse(QPointF(mid, y + jog), max(0.9, rr * 0.75), max(0.9, rr * 0.75))
            x = x2 + sp * 0.42
            seg_i += 1


# ----------------------------------------------------------------------
# 3) 菱形晶格
# ----------------------------------------------------------------------
def _diamond(p: QPainter, w: float, h: float, lw: float, op: float, ca: QColor, cb: QColor) -> None:
    sp = max(9.0, min(30.0, h * 0.22))
    k = -int(h / sp) - 1
    idx = 0
    while k * sp < w + h:
        x0 = k * sp
        major = (idx % 4 == 0)
        col = _mix(ca, cb, 0.5 + 0.5 * math.sin(idx * 0.7), (172.0 if major else 92.0) * op)
        p.setPen(QPen(col, lw * (1.05 if major else 0.8)))
        p.drawLine(QPointF(x0, 0.0), QPointF(x0 + h, h))
        p.drawLine(QPointF(x0 + h, 0.0), QPointF(x0, h))
        k += 1
        idx += 1
    # 节点菱形光点
    p.setPen(Qt.NoPen)
    for row in range(int(h / sp) + 2):
        for col_i in range(int(w / sp) + 2):
            cx = col_i * sp + (sp * 0.5 if row & 1 else 0.0)
            cy = row * sp * 0.5
            if (row + col_i) % 2 != 0:
                continue
            u = max(0.0, min(1.0, cx / max(1.0, w)))
            size = max(1.0, lw * (1.7 if (row + col_i) % 6 == 0 else 1.0))
            dpath = QPainterPath()
            dpath.moveTo(cx, cy - size)
            dpath.lineTo(cx + size, cy)
            dpath.lineTo(cx, cy + size)
            dpath.lineTo(cx - size, cy)
            dpath.closeSubpath()
            p.setBrush(_mix(ca, cb, u, (190.0 if (row + col_i) % 6 == 0 else 105.0) * op))
            p.drawPath(dpath)


# ----------------------------------------------------------------------
# 4) 点阵光幕
# ----------------------------------------------------------------------
def _dots(p: QPainter, w: float, h: float, op: float, ca: QColor, cb: QColor) -> None:
    sp = max(5.0, min(15.0, h * 0.115))
    cols = max(2, int(w / sp) + 1)
    rows = max(2, int(h / sp) + 1)
    p.setPen(Qt.NoPen)
    for j in range(rows):
        v = j / max(1, rows - 1)
        for i in range(cols):
            u = i / max(1, cols - 1)
            cx = i * sp + (sp * 0.5 if j & 1 else 0.0)
            cy = j * sp
            wave = 0.5 + 0.5 * math.sin(u * 8.0 + v * 3.0)
            rad = max(0.65, sp * (0.10 + 0.12 * wave))
            alpha = (55.0 + 155.0 * wave) * op
            p.setBrush(_mix(ca, cb, 0.35 + 0.6 * u, alpha))
            p.drawEllipse(QPointF(cx, cy), rad, rad)
    # 横向光幕扫描带（静态渐变，写入背景缓存）
    band = QLinearGradient(0.0, 0.0, 0.0, h)
    band.setColorAt(0.0, _mix(ca, cb, 0.2, 0.0))
    band.setColorAt(0.42, _mix(ca, cb, 0.35, 34.0 * op))
    band.setColorAt(0.52, _mix(ca, cb, 0.5, 52.0 * op))
    band.setColorAt(0.62, _mix(ca, cb, 0.65, 30.0 * op))
    band.setColorAt(1.0, _mix(ca, cb, 0.8, 0.0))
    p.fillRect(QRectF(0.0, 0.0, w, h), band)


# ----------------------------------------------------------------------
# 5) 等高波纹
# ----------------------------------------------------------------------
def _contour(p: QPainter, w: float, h: float, lw: float, op: float, ca: QColor, cb: QColor) -> None:
    # 小尺寸（设置页预览条 / 卡片缩略图）用更少线条 + 更大振幅，避免被压成直线
    small = h < 90.0
    lines = 4 if small else 7
    steps = 42 if small else 54
    for k in range(lines):
        base_y = h * (k + 0.5) / lines
        amp = h * ((0.13 + 0.06 * (k % 2)) if small else (0.07 + 0.05 * (k % 2)))
        phase = k * 0.9
        path = QPainterPath()
        for j in range(steps + 1):
            x = w * j / steps
            u = j / steps
            y = (base_y + math.sin(u * 7.2 + phase) * amp
                 + math.sin(u * 15.5 - phase * 1.4) * amp * 0.34)
            if j == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        grad = QLinearGradient(0.0, 0.0, w, 0.0)
        grad.setColorAt(0.0, _mix(ca, cb, k / max(1, lines - 1), 150.0 * op))
        grad.setColorAt(0.5, _mix(ca, cb, (k + 1) / lines, 195.0 * op))
        grad.setColorAt(1.0, _mix(ca, cb, 1.0 - k / max(1, lines - 1), 125.0 * op))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QBrush(grad), lw * (1.15 if k in (2, 3, 4) else 0.85)))
        p.drawPath(path)
        # 波峰标记点
        if k % 2 == 0:
            u = 0.18 + 0.26 * ((k // 2) % 3)
            x = w * u
            y = (base_y + math.sin(u * 7.2 + phase) * amp
                 + math.sin(u * 15.5 - phase * 1.4) * amp * 0.34)
            p.setPen(Qt.NoPen)
            p.setBrush(_mix(ca, cb, 0.4, 190.0 * op))
            rr = max(1.0, lw * 1.15)
            p.drawEllipse(QPointF(x, y), rr, rr)