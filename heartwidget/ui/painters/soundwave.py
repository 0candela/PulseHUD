"""主界面右侧「声波律动」：有音乐播放时随节奏律动，无音乐时保持待机特效。

所有样式都在 44 像素高的局部坐标系内矢量绘制，按目标矩形等比缩放；
主悬浮窗（约 140×42）与设置页预览卡（560×74）共用同一套绘制代码。
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen

from .primitives import rgb, rounded_path

SOUNDWAVE_STYLES: tuple[tuple[int, str, str], ...] = (
    (0, "pulse", "脉冲律动"),
    (1, "sine", "流光正弦"),
    (2, "ripple", "环形涟漪"),
    (3, "bars", "机甲频谱"),
    (4, "dots", "星点律动"),
    (5, "helix", "双螺旋波"),
)
SOUNDWAVE_NAMES: tuple[str, ...] = tuple(name for _, _, name in SOUNDWAVE_STYLES)
SOUNDWAVE_COUNT = len(SOUNDWAVE_STYLES)

_DESIGN_H = 44.0
_DEFAULT_A = (56, 232, 255)
_DEFAULT_B = (244, 114, 182)


def soundwave_name(idx) -> str:
    try:
        i = int(idx)
    except (TypeError, ValueError):
        i = 0
    if 0 <= i < SOUNDWAVE_COUNT:
        return SOUNDWAVE_NAMES[i]
    return SOUNDWAVE_NAMES[0]


def _alpha(c: QColor, a: float) -> QColor:
    return QColor(c.red(), c.green(), c.blue(), max(0, min(255, int(a))))


def _mix(a: QColor, b: QColor, u: float, alpha: float = 255.0) -> QColor:
    u = max(0.0, min(1.0, float(u)))
    return QColor(
        int(a.red() + (b.red() - a.red()) * u),
        int(a.green() + (b.green() - a.green()) * u),
        int(a.blue() + (b.blue() - a.blue()) * u),
        max(0, min(255, int(alpha))),
    )


def _grad(lw: float, ca: QColor, cb: QColor, alpha: float = 255.0, angle: float = 0.0) -> QLinearGradient:
    g = QLinearGradient(0.0, 0.0, lw, _DESIGN_H)
    if abs(angle) < 1e-6:
        g = QLinearGradient(0.0, 0.0, lw, 0.0)
    g.setColorAt(0.0, _alpha(ca, alpha))
    g.setColorAt(1.0, _alpha(cb, alpha))
    return g


def paint_soundwave(
    p: QPainter,
    rect: QRectF,
    style: int,
    t: float,
    playing: bool,
    *,
    color_a: QColor | None = None,
    color_b: QColor | None = None,
    opacity: float = 1.0,
) -> None:
    """在 rect 内绘制声波；playing=True 为音乐律动，False 为待机特效。"""
    if rect.width() <= 2.0 or rect.height() <= 2.0 or opacity <= 0.0:
        return
    try:
        idx = int(style)
    except (TypeError, ValueError):
        idx = 0
    if not (0 <= idx < SOUNDWAVE_COUNT):
        idx = 0
    ca = QColor(color_a) if color_a is not None else rgb(*_DEFAULT_A)
    cb = QColor(color_b) if color_b is not None else rgb(*_DEFAULT_B)
    if ca.alpha() == 0:
        ca = rgb(*_DEFAULT_A)
    if cb.alpha() == 0:
        cb = rgb(*_DEFAULT_B)
    ca.setAlpha(255)
    cb.setAlpha(255)

    p.save()
    p.setClipRect(rect)
    p.setOpacity(p.opacity() * max(0.0, min(1.0, float(opacity))))
    p.setRenderHint(QPainter.Antialiasing, True)
    scale = rect.height() / _DESIGN_H
    lw = rect.width() / max(1e-6, scale)
    p.translate(rect.x(), rect.y())
    p.scale(scale, scale)
    if idx == 0:
        _paint_pulse(p, lw, t, bool(playing), ca, cb)
    elif idx == 1:
        _paint_sine(p, lw, t, bool(playing), ca, cb)
    elif idx == 2:
        _paint_ripple(p, lw, t, bool(playing), ca, cb)
    elif idx == 3:
        _paint_bars(p, lw, t, bool(playing), ca, cb)
    elif idx == 4:
        _paint_dots(p, lw, t, bool(playing), ca, cb)
    else:
        _paint_helix(p, lw, t, bool(playing), ca, cb)
    p.restore()


# ----------------------------------------------------------------------
# 1) 脉冲律动：对称竖条均衡器
# ----------------------------------------------------------------------
def _paint_pulse(p: QPainter, lw: float, t: float, playing: bool, ca: QColor, cb: QColor) -> None:
    n = 17
    cy = _DESIGN_H / 2.0
    bars: list[tuple[float, float]] = []
    for i in range(n):
        u = i / (n - 1)
        env = 0.34 + 0.66 * (math.sin(math.pi * u) ** 0.65)
        if playing:
            e = (0.5 + 0.5 * math.sin(t * 5.2 + i * 0.82)) * 0.62
            e += (0.5 + 0.5 * math.sin(t * 8.4 - i * 0.47 + 1.3)) * 0.38
            h = 2.8 + env * (3.0 + 15.0 * e)
        else:
            e = 0.5 + 0.5 * math.sin(t * 1.35 + i * 0.58)
            h = 2.2 + env * (2.4 + 4.2 * e)
        bars.append((3.5 + (lw - 7.0) * u, min(19.5, h)))

    # 底部基线
    p.setPen(QPen(rgb(120, 170, 220, 52), 0.8))
    p.drawLine(QPointF(3.0, cy), QPointF(lw - 3.0, cy))

    grad = _grad(lw, ca, cb)
    base_op = p.opacity()
    # 外层柔光
    glow_pen = QPen(QBrush(grad), 5.6)
    glow_pen.setCapStyle(Qt.RoundCap)
    p.setPen(glow_pen)
    p.setBrush(Qt.NoBrush)
    p.setOpacity(base_op * (0.16 if playing else 0.11))
    for x, h in bars:
        p.drawLine(QPointF(x, cy - h), QPointF(x, cy + h))
    p.setOpacity(base_op)
    # 主体
    pen = QPen(QBrush(grad), 2.5)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    for x, h in bars:
        p.drawLine(QPointF(x, cy - h), QPointF(x, cy + h))

    # 律动时在两端补高光点；待机时加一条缓慢巡游的扫描亮线
    if playing:
        p.setPen(Qt.NoPen)
        for i, (x, h) in enumerate(bars):
            if i % 3 == 1:
                p.setBrush(_mix(ca, cb, i / (n - 1), 225))
                p.drawEllipse(QPointF(x, cy - h), 1.5, 1.5)
                p.drawEllipse(QPointF(x, cy + h), 1.5, 1.5)
    else:
        span = max(1.0, lw - 16.0)
        sx = 8.0 + (t * 26.0) % span
        sr = QRectF(sx - 5.0, 3.0, 10.0, _DESIGN_H - 6.0)
        p.setPen(Qt.NoPen)
        g = QLinearGradient(sr.topLeft(), sr.topRight())
        g.setColorAt(0.0, rgb(56, 232, 255, 0))
        g.setColorAt(0.5, rgb(170, 245, 255, 52))
        g.setColorAt(1.0, rgb(244, 114, 182, 0))
        p.setBrush(QBrush(g))
        p.drawRoundedRect(sr, 3.0, 3.0)


# ----------------------------------------------------------------------
# 2) 流光正弦：双层发光波形 + 流动星点
# ----------------------------------------------------------------------
def _sample_wave(lw: float, t: float, playing: bool, phase: float, k: int) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    steps = 56
    for j in range(steps + 1):
        u = j / steps
        x = 2.0 + (lw - 4.0) * u
        taper = 0.62 + 0.38 * math.sin(math.pi * u)
        if k == 0:
            if playing:
                amp = (9.5 + 1.6 * math.sin(t * 3.4)) * (0.7 + 0.3 * abs(math.sin(t * 2.1)))
                y = 22.0 + math.sin(u * 12.5 + t * 5.6 + phase) * amp * taper
            else:
                y = 22.0 + math.sin(u * 9.5 + t * 1.35 + phase) * 4.6 * taper
        else:
            if playing:
                y = 22.0 + math.sin(u * 9.0 - t * 4.4 + phase + 1.4) * 5.8 * taper
            else:
                y = 22.0 + math.sin(u * 7.0 - t * 0.9 + phase + 1.1) * 2.5 * taper
        pts.append((x, y))
    return pts


def _paint_sine(p: QPainter, lw: float, t: float, playing: bool, ca: QColor, cb: QColor) -> None:
    layers = (
        (0, ca, cb, 2.1 if playing else 1.5, 255 if playing else 175),
        (1, cb, ca, 1.4, 165 if playing else 105),
    )
    paths: list[tuple[QPainterPath, QLinearGradient, float, float]] = []
    for k, c0, c1, width, alpha in layers:
        pts = _sample_wave(lw, t, playing, 0.0 if k == 0 else 0.4, k)
        path = QPainterPath()
        path.moveTo(QPointF(*pts[0]))
        for pt in pts[1:]:
            path.lineTo(QPointF(*pt))
        paths.append((path, _grad(lw, c0, c1), width, alpha))

    # 柔光
    base_op = p.opacity()
    for path, grad, width, alpha in paths:
        gp = QPen(QBrush(grad), width * 3.1)
        gp.setCapStyle(Qt.RoundCap)
        gp.setJoinStyle(Qt.RoundJoin)
        p.setPen(gp)
        p.setOpacity(base_op * 0.17)
        p.drawPath(path)
    p.setOpacity(base_op)
    # 主线条
    for path, grad, width, alpha in paths:
        sp = QPen(QBrush(_grad(lw, ca, cb, alpha)), width)
        sp.setCapStyle(Qt.RoundCap)
        sp.setJoinStyle(Qt.RoundJoin)
        p.setPen(sp)
        p.drawPath(path)

    # 流动光点：播放时在波峰跳跃；待机时缓慢巡游、带呼吸闪烁
    p.setPen(Qt.NoPen)
    pts0 = _sample_wave(lw, t, playing, 0.0, 0)
    if playing:
        for q in range(4):
            u = ((t * 0.24 + q / 4.0) % 1.0)
            x, y = pts0[min(len(pts0) - 1, int(u * (len(pts0) - 1)))]
            a = 145 + 110 * abs(math.sin(t * 4.8 + q * 1.7))
            p.setBrush(_alpha(ca if q % 2 == 0 else cb, a))
            p.drawEllipse(QPointF(x, y), 1.9, 1.9)
    else:
        for q in range(2):
            u = ((t * 0.10 + q * 0.5) % 1.0)
            x, y = pts0[min(len(pts0) - 1, int(u * (len(pts0) - 1)))]
            a = 95 + 100 * (0.5 + 0.5 * math.sin(t * 1.7 + q * 2.1))
            p.setBrush(_alpha(ca if q == 0 else cb, a))
            p.drawEllipse(QPointF(x, y), 1.6, 1.6)
        # 待机扫描微光
        sx = 3.0 + (t * 18.0) % max(1.0, lw - 6.0)
        p.setBrush(rgb(190, 245, 255, 26))
        p.drawRoundedRect(QRectF(sx - 4.0, 4.0, 8.0, _DESIGN_H - 8.0), 4.0, 4.0)


# ----------------------------------------------------------------------
# 3) 环形涟漪：中心脉冲 + 扩散椭圆涟漪
# ----------------------------------------------------------------------
def _paint_ripple(p: QPainter, lw: float, t: float, playing: bool, ca: QColor, cb: QColor) -> None:
    cx, cy = lw / 2.0, _DESIGN_H / 2.0
    max_rx = lw * 0.46
    max_ry = 19.0

    if playing:
        for k in range(4):
            ph = (t * 0.75 + k * 0.25) % 1.0
            rx = 5.0 + ph * max_rx
            ry = 2.2 + ph * max_ry
            col = _alpha(ca, (1.0 - ph) * 195.0) if k % 2 == 0 else _alpha(cb, (1.0 - ph) * 175.0)
            pen = QPen(col, 2.0 - ph * 1.0)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), rx, ry)
        pulse = 0.5 + 0.5 * math.sin(t * 6.0)
        core_r = 3.4 + 1.7 * pulse
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(180, 245, 255, 42 + 46 * pulse))
        p.drawEllipse(QPointF(cx, cy), core_r * 2.6, core_r * 2.6)
        p.setBrush(_alpha(ca, 238))
        p.drawEllipse(QPointF(cx, cy), core_r, core_r)
        p.setBrush(rgb(255, 255, 255, 225))
        p.drawEllipse(QPointF(cx, cy), core_r * 0.42, core_r * 0.42)
    else:
        for k in range(2):
            ph = (t * 0.22 + k * 0.5) % 1.0
            rx = 11.0 + ph * max_rx * 0.82
            ry = 4.0 + ph * max_ry * 0.62
            p.setPen(QPen(_alpha(ca if k == 0 else cb, (1.0 - ph) * 92.0), 1.3))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), rx, ry)
        # 中心呼吸环 + 两颗绕行微粒（待机特效）
        core = 2.6 + 0.7 * math.sin(t * 1.25)
        p.setPen(QPen(_alpha(ca, 175), 1.4))
        p.setBrush(rgb(56, 232, 255, 30))
        p.drawEllipse(QPointF(cx, cy), core, core)
        for q in range(2):
            ang = t * (0.7 + q * 0.3) + q * math.pi
            px = cx + math.cos(ang) * 15.0
            py = cy + math.sin(ang) * 5.8
            p.setPen(Qt.NoPen)
            a = 115 + 95 * (0.5 + 0.5 * math.sin(t * 2.1 + q * 2.0))
            p.setBrush(_alpha(cb if q else ca, a))
            p.drawEllipse(QPointF(px, py), 1.45, 1.45)


# ----------------------------------------------------------------------
# 4) 机甲频谱：上下镜像的分段 LED 块
# ----------------------------------------------------------------------
def _paint_bars(p: QPainter, lw: float, t: float, playing: bool, ca: QColor, cb: QColor) -> None:
    cols = 24
    rows = 4  # 中心以上 4 格，向下镜像
    row_h = 3.2
    gap_y = 1.25
    block_h = row_h
    gap_x = 1.25
    block_w = max(1.8, (lw - 6.0 - gap_x * (cols - 1)) / cols)
    start_x = 3.0
    cy = _DESIGN_H / 2.0
    scan_col = int((t * 7.0) % max(1, cols))

    p.setPen(Qt.NoPen)
    for i in range(cols):
        u = i / (cols - 1)
        env = 0.35 + 0.65 * (math.sin(math.pi * u) ** 0.6)
        if playing:
            sig = abs(math.sin(t * 4.9 + i * 0.72)) * 0.62
            sig += abs(math.sin(t * 7.6 - i * 0.31 + 0.8)) * 0.38
            level = int(max(1, min(rows, round(1 + env * sig * (rows - 0.15)))))
        else:
            level = 1
            if abs(i - scan_col) <= 1:
                level = 2
        x = start_x + i * (block_w + gap_x)
        col = _mix(ca, cb, u)
        for r in range(rows):
            dy = r * (block_h + gap_y)
            for sign in (-1, 1):
                y = cy + (dy if sign > 0 else -dy - block_h)
                rr = QRectF(x, y, block_w, block_h)
                if r < level:
                    if playing:
                        a = 230 if r == level - 1 else 185 - r * 18
                    else:
                        a = 195 if r == 0 else 150
                    p.setBrush(_alpha(col, a))
                else:
                    if playing:
                        p.setBrush(rgb(90, 120, 160, 26))
                    else:
                        a = 58 if abs(i - scan_col) <= 1 else 24
                        p.setBrush(rgb(90, 130, 170, a))
                p.drawPath(rounded_path(rr, 0.85))
    # 中轴细线
    p.setPen(QPen(rgb(150, 220, 255, 48), 0.7))
    p.drawLine(QPointF(2.5, cy), QPointF(lw - 2.5, cy))


# ----------------------------------------------------------------------
# 5) 星点律动：错落光点阵列 + 待机闪烁
# ----------------------------------------------------------------------
def _paint_dots(p: QPainter, lw: float, t: float, playing: bool, ca: QColor, cb: QColor) -> None:
    cols = 19
    rows = 5  # 上下各 2 排 + 中心
    cy = _DESIGN_H / 2.0
    dy = 5.4
    p.setPen(Qt.NoPen)
    scan_col = int((t * 5.0) % max(1, cols))
    for i in range(cols):
        u = i / (cols - 1)
        x = 4.5 + (lw - 9.0) * u
        env = 0.36 + 0.64 * (math.sin(math.pi * u) ** 0.65)
        col = _mix(ca, cb, u)
        if playing:
            sig = 0.5 + 0.5 * math.sin(t * 5.4 + i * 0.86)
            sig2 = 0.5 + 0.5 * math.sin(t * 3.1 - i * 0.37 + 1.1)
            amp = env * (1.0 + 3.4 * sig * (0.55 + 0.45 * sig2))
        else:
            amp = env * 0.75
        for r in range(-2, 3):
            y = cy + r * dy
            if playing:
                # 光点向中心聚拢并上下弹跳，越靠外越亮
                yy = cy + (r * dy) * (0.55 + 0.45 * amp / max(0.1, env + 0.01))
                is_lit = abs(r) <= max(1, min(2, int(round(amp * 0.85))))
                if is_lit:
                    a = 175 + 70 * (0.5 + 0.5 * math.sin(t * 6.0 + i * 0.7 + r))
                    rad = 1.25 + 0.55 * (abs(r) == 0)
                else:
                    a = 46
                    rad = 1.0
            else:
                yy = y
                tw = 0.5 + 0.5 * math.sin(t * 1.65 + i * 0.48 + r * 1.3)
                boost = 120 if abs(i - scan_col) <= 1 else 0
                a = 55 + 90 * tw + boost
                rad = 1.15 + 0.35 * tw
            p.setBrush(_alpha(col, a))
            p.drawEllipse(QPointF(x, yy), rad, rad)
    # 待机时一颗沿星点巡游的亮星
    if not playing:
        u = (t * 0.13) % 1.0
        sx = 4.5 + (lw - 9.0) * u
        p.setBrush(rgb(255, 255, 255, 150))
        p.drawEllipse(QPointF(sx, cy), 1.55, 1.55)
        p.setBrush(rgb(150, 242, 255, 48))
        p.drawEllipse(QPointF(sx, cy), 4.0, 4.0)


# ----------------------------------------------------------------------
# 6) 双螺旋波：正反双波交叉 + 节点连线
# ----------------------------------------------------------------------
def _paint_helix(p: QPainter, lw: float, t: float, playing: bool, ca: QColor, cb: QColor) -> None:
    steps = 52
    cy = _DESIGN_H / 2.0
    amp = 11.0 if playing else 4.2
    freq = 0.13 if playing else 0.095
    speed = t * (5.2 if playing else 1.0)
    pts_a: list[tuple[float, float]] = []
    pts_b: list[tuple[float, float]] = []
    for j in range(steps + 1):
        u = j / steps
        x = 2.0 + (lw - 4.0) * u
        taper = 0.55 + 0.45 * math.sin(math.pi * u)
        if playing:
            a = amp * (0.72 + 0.28 * abs(math.sin(t * 2.3)))
            phase = u * (lw * freq) + speed
        else:
            a = amp * (0.86 + 0.14 * math.sin(t * 0.9))
            phase = u * (lw * freq) + speed
        off = math.sin(phase) * a * taper
        pts_a.append((x, cy + off))
        pts_b.append((x, cy - off))

    # 节点连线（螺旋梯）
    step = 7 if playing else 11
    for j in range(3, len(pts_a) - 1, step):
        a = 90 if playing else 40
        p.setPen(QPen(rgb(160, 215, 255, a), 0.9))
        p.drawLine(QPointF(*pts_a[j]), QPointF(*pts_b[j]))

    paths = []
    for pts, c0, c1 in ((pts_a, ca, cb), (pts_b, cb, ca)):
        path = QPainterPath()
        path.moveTo(QPointF(*pts[0]))
        for pt in pts[1:]:
            path.lineTo(QPointF(*pt))
        paths.append((path, _grad(lw, c0, c1)))
    base_op = p.opacity()
    for path, grad in paths:
        gp = QPen(QBrush(grad), 5.2)
        gp.setCapStyle(Qt.RoundCap)
        gp.setJoinStyle(Qt.RoundJoin)
        p.setPen(gp)
        p.setOpacity(base_op * (0.17 if playing else 0.13))
        p.drawPath(path)
    p.setOpacity(base_op)
    for path, grad in paths:
        sp = QPen(QBrush(grad), 2.2 if playing else 1.7)
        sp.setCapStyle(Qt.RoundCap)
        sp.setJoinStyle(Qt.RoundJoin)
        p.setPen(sp)
        p.drawPath(path)

    p.setPen(Qt.NoPen)
    # 交叉点/端点亮点：播放时沿螺旋移动，待机时定点呼吸闪烁
    if playing:
        for q in range(3):
            j = int(((t * 0.21 + q / 3.0) % 1.0) * (len(pts_a) - 1))
            x, y = pts_a[j] if q % 2 == 0 else pts_b[j]
            p.setBrush(_alpha(ca if q % 2 == 0 else cb, 215))
            p.drawEllipse(QPointF(x, y), 1.9, 1.9)
    else:
        for j in (2, len(pts_a) // 2, len(pts_a) - 3):
            a = 90 + 80 * (0.5 + 0.5 * math.sin(t * 1.8 + j * 0.1))
            p.setBrush(rgb(180, 240, 255, a))
            p.drawEllipse(QPointF(*pts_a[j]), 1.35, 1.35)
            p.drawEllipse(QPointF(*pts_b[j]), 1.35, 1.35)