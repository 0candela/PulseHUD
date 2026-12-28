"""霓虹光谱 · BPM 数字特效绘制（6 种样式 + 统一色彩/强度/发光/柔化等参数）。

设计要点：
- 主界面与设置页预览共用 `paint_digits`，保证所见即所得；
- 所有特效均为矢量/渐变叠层，不依赖位图模糊，刷新开销可控；
- 颜色调整（对比度/亮度/饱和度/色相）作用于数字与特效的整组配色；
- 动画相位统一乘以速度，角度作用于光带/扫描/星尘/故障方向。
"""

from __future__ import annotations

import colorsys
import math
from dataclasses import dataclass
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QTransform

from ...config.digit_fx import (
    DIGIT_FX_COUNT,
    DIGIT_FX_PARAM_BY_ATTR,
    DIGIT_FX_PARAMS,
    clamp_digit_fx_value,
)
from ..theme import color as qcolor


def _clampf(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def _c4(r: float, g: float, b: float, a: float = 255.0) -> QColor:
    return QColor(
        int(max(0, min(255, round(r)))),
        int(max(0, min(255, round(g)))),
        int(max(0, min(255, round(b)))),
        int(max(0, min(255, round(a)))),
    )


def _with_alpha(c: QColor, a: float) -> QColor:
    out = QColor(c)
    out.setAlpha(int(max(0, min(255, round(a)))))
    return out


def _mix(a: QColor, b: QColor, u: float) -> QColor:
    u = _clampf(u)
    return _c4(
        a.red() + (b.red() - a.red()) * u,
        a.green() + (b.green() - a.green()) * u,
        a.blue() + (b.blue() - a.blue()) * u,
        a.alpha() + (b.alpha() - a.alpha()) * u,
    )


def _adjust_color(c: QColor, contrast: float, brightness: float, saturation: float, hue_deg: float) -> QColor:
    """对数字/特效配色做统一调色：亮度→对比度→饱和度→色相偏移。"""
    r = c.redF() * brightness
    g = c.greenF() * brightness
    b = c.blueF() * brightness
    r = (r - 0.5) * contrast + 0.5
    g = (g - 0.5) * contrast + 0.5
    b = (b - 0.5) * contrast + 0.5
    r, g, b = _clampf(r), _clampf(g), _clampf(b)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    s = _clampf(s * saturation)
    h = (h + hue_deg / 360.0) % 1.0
    r, g, b = colorsys.hls_to_rgb(h, l, s)
    return _c4(r * 255.0, g * 255.0, b * 255.0, c.alpha())


def _pval(cfg, attr: str) -> int:
    spec = DIGIT_FX_PARAM_BY_ATTR.get(attr)
    default = spec.default if spec is not None else 0
    return clamp_digit_fx_value(attr, getattr(cfg, attr, default))


def _hash01(v: float) -> float:
    """确定性伪随机 0..1（同一时间步结果稳定，避免星点/故障闪烁抖动）。"""
    x = math.sin(v * 12.9898 + 78.233) * 43758.5453
    return x - math.floor(x)


def _axis(db: QRectF, angle_deg: float) -> tuple[QPointF, QPointF, float, float]:
    cx, cy = db.center().x(), db.center().y()
    rad = math.radians(float(angle_deg))
    dx, dy = math.cos(rad), math.sin(rad)
    half = max(1.0, abs(dx) * db.width() / 2.0 + abs(dy) * db.height() / 2.0)
    return (QPointF(cx - dx * half, cy - dy * half),
            QPointF(cx + dx * half, cy + dy * half), dx, dy)


def _band_gradient(db: QRectF, angle_deg: float, u: float, half_w: float,
                   outer: QColor, inner: QColor, a_outer: float, a_inner: float) -> QLinearGradient:
    start, end, _, _ = _axis(db, angle_deg)
    g = QLinearGradient(start, end)
    stops: list[tuple[float, QColor]] = [
        (0.0, _with_alpha(outer, 0.0)),
        (1.0, _with_alpha(outer, 0.0)),
    ]

    def add(pos: float, col: QColor) -> None:
        if 0.0 < pos < 1.0:
            stops.append((_clampf(pos), col))

    if a_outer > 0.0 and half_w > 0.0:
        add(u - half_w, _with_alpha(outer, 0.0))
        add(u - half_w * 0.42, _with_alpha(outer, a_outer))
        add(u + half_w * 0.42, _with_alpha(outer, a_outer))
        add(u + half_w, _with_alpha(outer, 0.0))
    core_w = max(0.001, half_w * 0.42)
    if a_inner > 0.0:
        add(u - core_w, _with_alpha(inner, 0.0))
        add(u, _with_alpha(inner, a_inner))
        add(u + core_w, _with_alpha(inner, 0.0))
    stops.sort(key=lambda item: item[0])
    prev = -1.0
    for pos, col in stops:
        if pos <= prev + 1e-4:
            continue
        g.setColorAt(pos, col)
        prev = pos
    return g


def _star_path(cx: float, cy: float, radius: float, inner_ratio: float = 0.30) -> QPainterPath:
    path = QPainterPath()
    for i in range(8):
        ang = -math.pi / 2.0 + i * math.pi / 4.0
        r = radius if i % 2 == 0 else radius * inner_ratio
        pt = QPointF(cx + math.cos(ang) * r, cy + math.sin(ang) * r)
        if i == 0:
            path.moveTo(pt)
        else:
            path.lineTo(pt)
    path.closeSubpath()
    return path


def _stroke_halo(p: QPainter, path: QPainterPath, color: QColor, width: float, alpha: float) -> None:
    if alpha <= 0.5 or width <= 0.15:
        return
    pen = QPen(_with_alpha(color, alpha), max(0.4, width))
    pen.setJoinStyle(Qt.RoundJoin)
    pen.setCapStyle(Qt.RoundCap)
    p.save()
    p.setBrush(Qt.NoBrush)
    p.setPen(pen)
    p.drawPath(path)
    p.restore()


@dataclass
class _Fx:
    style: int
    t: float
    ea: float
    strength: float
    glow: float
    spread: float
    soft: float
    band: float
    angle: float
    c1: QColor
    c2: QColor
    hi: QColor
    white: QColor
    dark: QColor


# ----------------------------------------------------------------------
# 各样式：底层（数字下方 / 外发光）与顶层（叠在数字上 / 周围碎光）
# ----------------------------------------------------------------------
def _under_sweep(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    base = 4.0 + fx.spread * 10.0
    _stroke_halo(p, path, fx.c2, base, 95.0 * fx.ea * fx.glow)
    _stroke_halo(p, path, fx.hi, base * 0.55, 140.0 * fx.ea * fx.glow)


def _over_sweep(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    period = 2.6
    ph = ((fx.t + 0.70) % period) / period
    if ph >= 0.64:
        return
    prog = ph / 0.64
    u = -0.15 + 1.30 * prog
    bw = 0.035 + 0.175 * fx.band
    pad = db.adjusted(-4.0, -4.0, 4.0, 4.0)
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    if fx.soft > 0.02:
        p.fillRect(pad, _band_gradient(db, fx.angle, u, bw * (1.35 + fx.soft * 1.0),
                                       fx.hi, fx.white, 105.0 * fx.ea * fx.glow, 155.0 * fx.ea * fx.glow))
    p.fillRect(pad, _band_gradient(db, fx.angle, u, bw, fx.hi, fx.white,
                                   210.0 * fx.ea, 255.0 * fx.ea))
    p.restore()


def _under_nameplate(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    _stroke_halo(p, path, fx.c2, 4.5 + fx.spread * 6.0, 78.0 * fx.ea * fx.glow)
    off_far = 2.0 + 2.6 * fx.strength
    off_near = 1.0 + 1.3 * fx.strength
    far_col = _mix(fx.c2, fx.dark, 0.88)
    near_col = _mix(fx.c2, fx.dark, 0.64)
    p.save()
    for off, col in ((off_far, far_col), (off_near, near_col)):
        p.save()
        p.translate(off * 0.55, off)
        p.setPen(Qt.NoPen)
        p.setBrush(_with_alpha(col, 240.0 * fx.ea))
        p.drawPath(path)
        p.restore()
    p.restore()


def _over_nameplate(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    pad = db.adjusted(-3.0, -3.0, 3.0, 3.0)
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    # 斜向金属明暗倒角
    start, end, _, _ = _axis(db, fx.angle)
    bevel = QLinearGradient(start, end)
    bevel.setColorAt(0.0, _with_alpha(fx.white, 195.0 * fx.ea))
    bevel.setColorAt(0.26, _with_alpha(fx.white, 32.0 * fx.ea))
    bevel.setColorAt(0.50, _with_alpha(fx.white, 0.0))
    bevel.setColorAt(0.74, _with_alpha(fx.dark, 0.0))
    bevel.setColorAt(1.0, _with_alpha(fx.dark, 205.0 * fx.ea))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(bevel))
    p.fillRect(pad, QBrush(bevel))
    # 横向金属拉丝亮带（静态微光，增强名牌质感）
    brush_g = _band_gradient(db, fx.angle, 0.5, 0.10 + 0.20 * fx.band,
                             fx.hi, fx.white, 52.0 * fx.ea, 74.0 * fx.ea)
    p.fillRect(pad, brush_g)
    # 周期性镜面闪光
    period = 3.1
    ph = ((fx.t + 0.65) % period) / period
    if ph < 0.52:
        u = -0.10 + 1.20 * (ph / 0.52)
        bw = 0.022 + 0.075 * fx.band
        if fx.soft > 0.02:
            p.fillRect(pad, _band_gradient(db, fx.angle, u, bw * (1.2 + fx.soft * 1.4),
                                           fx.hi, fx.white, 105.0 * fx.ea, 155.0 * fx.ea))
        p.fillRect(pad, _band_gradient(db, fx.angle, u, bw, fx.hi, fx.white,
                                       210.0 * fx.ea, 255.0 * fx.ea))
    # 亮边勾线
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(_with_alpha(fx.white, 220.0 * fx.ea), 1.0))
    p.drawPath(path)
    p.restore()
    # 名牌右上角星芒
    sx = db.right() - db.width() * 0.16
    sy = db.top() + db.height() * 0.16
    pulse = 0.55 + 0.45 * math.sin(fx.t * 3.1)
    r = (3.5 + 5.5 * fx.strength) * (0.72 + 0.38 * pulse)
    p.save()
    if fx.soft > 0.05:
        p.setPen(Qt.NoPen)
        p.setBrush(_with_alpha(fx.hi, 110.0 * fx.ea * fx.soft))
        p.drawEllipse(QPointF(sx, sy), r * 1.9, r * 1.9)
    p.setPen(Qt.NoPen)
    p.setBrush(_with_alpha(fx.white, 250.0 * fx.ea))
    p.drawPath(_star_path(sx, sy, r))
    p.setBrush(_with_alpha(fx.hi, 160.0 * fx.ea))
    p.drawEllipse(QPointF(sx, sy), max(0.8, r * 0.28), max(0.8, r * 0.28))
    p.restore()


def _under_neon(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    pulse = 0.68 + 0.32 * math.sin(fx.t * 2.5)
    base_w = (4.5 + fx.spread * 11.0) * (0.82 + 0.18 * fx.strength)
    a0 = fx.ea * fx.glow * pulse
    _stroke_halo(p, path, fx.c2, base_w * (1.55 + 0.4 * fx.soft),
                 95.0 * a0 * (0.7 + 0.5 * fx.soft))
    _stroke_halo(p, path, fx.c2, base_w * 1.05, 150.0 * a0)
    _stroke_halo(p, path, fx.hi, base_w * 0.62, 215.0 * a0)


def _over_neon(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    pulse = 0.68 + 0.32 * math.sin(fx.t * 2.5)
    pad = db.adjusted(-3.0, -3.0, 3.0, 3.0)
    start, end, _, _ = _axis(db, fx.angle)
    g = QLinearGradient(start, end)
    g.setColorAt(0.0, _with_alpha(fx.c2, (34.0 + 36.0 * pulse) * fx.ea))
    g.setColorAt(0.55, _with_alpha(fx.hi, (28.0 + 32.0 * pulse) * fx.ea))
    g.setColorAt(1.0, _with_alpha(fx.white, (36.0 + 38.0 * pulse) * fx.ea))
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    p.fillRect(pad, QBrush(g))
    p.setBrush(Qt.NoBrush)
    pen = QPen(_with_alpha(fx.white, (150.0 + 95.0 * pulse) * fx.ea), 0.9 + 0.55 * pulse)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.drawPath(path)
    if fx.soft > 0.05:
        pen2 = QPen(_with_alpha(fx.hi, 95.0 * fx.ea * fx.soft), 1.6 + fx.soft * 2.0)
        p.setPen(pen2)
        p.drawPath(path)
    p.restore()


def _under_scan(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    _stroke_halo(p, path, fx.c2, 3.8 + fx.spread * 6.0, 80.0 * fx.ea * fx.glow)


def _over_scan(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    pad = db.adjusted(-3.0, -3.0, 3.0, 3.0)
    start, end, dx, dy = _axis(db, fx.angle)
    cx, cy = db.center().x(), db.center().y()
    half = max(db.width(), db.height()) * 0.62 + 4.0
    nx, ny = -dy, dx
    spacing = 2.2 + 2.0 * (1.0 - fx.band)
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    # 细密扫描线（垂直于光束方向）
    p.setPen(QPen(_with_alpha(fx.hi, 112.0 * fx.ea * (0.55 + 0.65 * fx.soft)), 0.9))
    s = -half
    count = 0
    while s <= half and count < 64:
        ax = cx + nx * s - dx * half
        ay = cy + ny * s - dy * half
        bx = cx + nx * s + dx * half
        by = cy + ny * s + dy * half
        p.drawLine(QPointF(ax, ay), QPointF(bx, by))
        s += max(1.8, spacing)
        count += 1
    # 自一端扫向另一端的激光束
    period = 1.85
    ph = ((fx.t + 0.52) % period) / period
    u = -0.12 + 1.24 * ph
    bw = 0.028 + 0.14 * fx.band
    if fx.soft > 0.02:
        p.fillRect(pad, _band_gradient(db, fx.angle, u, bw * (1.5 + fx.soft),
                                       fx.c2, fx.white, 100.0 * fx.ea * fx.glow, 150.0 * fx.ea * fx.glow))
    p.fillRect(pad, _band_gradient(db, fx.angle, u, bw, fx.hi, fx.white,
                                   220.0 * fx.ea, 255.0 * fx.ea))
    # 光束拖尾
    u_tail = u - (0.035 + 0.08 * fx.band)
    p.fillRect(pad, _band_gradient(db, fx.angle, u_tail, bw * 0.75, fx.c2, fx.hi,
                                   150.0 * fx.ea, 210.0 * fx.ea))
    p.restore()


def _under_stardust(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    _stroke_halo(p, path, fx.c2, 3.8 + fx.spread * 5.5, 72.0 * fx.ea * fx.glow)


def _sparkle(p: QPainter, x: float, y: float, radius: float, color: QColor, alpha: float,
             soft: float) -> None:
    if alpha <= 3.0 or radius <= 0.25:
        return
    p.save()
    p.setPen(Qt.NoPen)
    if soft > 0.04:
        p.setBrush(_with_alpha(color, alpha * 0.28 * soft))
        p.drawEllipse(QPointF(x, y), radius * 2.0, radius * 2.0)
        p.setBrush(_with_alpha(color, alpha * 0.45 * soft))
        p.drawEllipse(QPointF(x, y), radius * 1.35, radius * 1.35)
    p.setBrush(_with_alpha(color, alpha))
    p.drawPath(_star_path(x, y, radius))
    p.setBrush(_with_alpha(QColor(255, 255, 255), alpha))
    p.drawEllipse(QPointF(x, y), max(0.5, radius * 0.20), max(0.5, radius * 0.20))
    p.restore()


def _over_stardust(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    pad = db.adjusted(-4.0, -4.0, 4.0, 4.0)
    # 字面缓慢流过的宽幅星辉
    u = ((fx.t * 0.24) % 1.0) * 1.2 - 0.1
    bw = 0.14 + 0.26 * fx.band
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    p.fillRect(pad, _band_gradient(db, fx.angle, u, bw, fx.hi, fx.white,
                                   88.0 * fx.ea, 150.0 * fx.ea))
    # 字面内部星点
    n_in = 10
    for i in range(n_in):
        hx = _hash01(i * 3.17 + 1.3)
        hy = _hash01(i * 5.41 + 2.7)
        tw = 0.5 + 0.5 * math.sin(fx.t * (3.4 + (i % 3) * 0.7) + i * 1.9)
        if tw < 0.18:
            continue
        x = db.left() + (hx * 0.94 + 0.03) * db.width() + math.sin(fx.t * 0.8 + i) * 1.2
        y = db.top() + (hy * 0.94 + 0.03) * db.height() + math.cos(fx.t * 0.7 + i * 1.4) * 1.0
        rad = (0.95 + 1.85 * fx.strength) * (0.7 + 0.5 * tw)
        col = fx.white if i % 2 == 0 else fx.hi
        _sparkle(p, x, y, rad, col, (165.0 + 90.0 * tw) * fx.ea, fx.soft * 0.7)
    p.restore()
    # 数字周围的星尘
    n_out = 16
    pad_out = 2.0 + fx.spread * 9.0
    area = db.adjusted(-pad_out, -pad_out * 0.85, pad_out, pad_out * 0.85)
    p.save()
    for i in range(n_out):
        hx = _hash01(i * 4.37 + 9.1)
        hy = _hash01(i * 7.13 + 3.3)
        tw = 0.5 + 0.5 * math.sin(fx.t * (2.6 + (i % 4) * 0.55) + i * 2.3)
        if tw < 0.12:
            continue
        x = area.left() + hx * area.width() + math.sin(fx.t * 0.6 + i * 1.7) * (1.0 + fx.spread * 2.0)
        y = area.top() + hy * area.height() + math.cos(fx.t * 0.55 + i * 0.9) * (0.8 + fx.spread * 2.0)
        rad = (1.0 + 2.4 * fx.strength) * (0.65 + 0.55 * tw)
        col = (fx.white, fx.hi, fx.c2)[i % 3]
        _sparkle(p, x, y, rad, col, (150.0 + 105.0 * tw) * fx.ea, fx.soft)
    p.restore()


def _glitch_burst(t: float) -> tuple[int, float]:
    step = int(math.floor(t * 8.0))
    h = _hash01(step * 1.73 + 0.4)
    return step, (1.0 if h > 0.68 else 0.22)


def _under_glitch(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    step, burst = _glitch_burst(fx.t)
    ang = math.radians(fx.angle)
    dx = (0.6 + 3.2 * fx.strength) * burst
    ox, oy = dx * abs(math.cos(ang)) + dx * 0.35, dx * math.sin(ang) * 0.45
    cool = _mix(fx.c2, QColor(0, 238, 255), 0.58)
    warm = _mix(fx.c1, QColor(255, 58, 138), 0.58)
    alpha = (145.0 + 95.0 * burst) * fx.ea * (0.55 + 0.55 * fx.glow) * (0.75 + 0.25 * fx.soft)
    p.save()
    p.setPen(Qt.NoPen)
    for sign, col in ((-1.0, cool), (1.0, warm)):
        p.save()
        p.translate(sign * ox, sign * oy)
        p.setBrush(_with_alpha(col, alpha))
        p.drawPath(path)
        p.restore()
    if burst > 0.6:
        p.save()
        p.translate(ox * 1.7, -oy)
        p.setBrush(_with_alpha(fx.hi, alpha * 0.45))
        p.drawPath(path)
        p.restore()
    p.restore()


def _over_glitch(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    step, burst = _glitch_burst(fx.t)
    pad = db.adjusted(-5.0, -5.0, 5.0, 5.0)
    cool = _mix(fx.c2, QColor(0, 238, 255), 0.52)
    white = fx.white
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    # 横向撕裂切片
    n_slices = 6
    for k in range(n_slices):
        h1 = _hash01(step * 3.13 + k * 5.71 + 1.0)
        h2 = _hash01(step * 2.41 + k * 7.93 + 2.0)
        h3 = _hash01(step * 4.57 + k * 1.37 + 3.0)
        sh = db.height() * (0.035 + 0.085 * h2) * (0.65 + 0.55 * fx.band)
        y0 = db.top() + h1 * max(0.0, db.height() - sh)
        shift = (h3 - 0.5) * 2.0 * (1.4 + 6.5 * fx.strength) * burst
        if abs(shift) < 0.25:
            continue
        p.save()
        p.setClipRect(QRectF(db.left() - 8.0, y0, db.width() + 16.0, sh), Qt.IntersectClip)
        p.translate(shift, 0.0)
        col = white if k % 2 == 0 else cool
        p.fillPath(path, _with_alpha(col, (120.0 + 125.0 * burst) * fx.ea))
        p.restore()
    # 横向电光细条
    n_bars = 2 if burst < 0.6 else 3
    for k in range(n_bars):
        hy = _hash01(step * 5.19 + k * 2.91 + 7.0)
        bh = 0.8 + 1.2 * _hash01(step * 1.91 + k * 3.7)
        y = db.top() + hy * db.height()
        p.fillRect(QRectF(pad.left(), y, pad.width(), bh),
                   _with_alpha(white if k == 0 else cool, (155.0 + 95.0 * burst) * fx.ea))
    p.restore()


def _relic_burst(t: float) -> tuple[int, float]:
    step = int(math.floor(t * 7.5))
    h = _hash01(step * 2.13 + 0.7)
    return step, (1.0 if h > 0.62 else 0.28)


def _under_relic(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    """赛博侵蚀（2077 Relic 式数字崩坏）：红青故障重影 + 红晕描边。"""
    step, burst = _relic_burst(fx.t)
    cyan = QColor(0, 232, 255)
    red = QColor(255, 38, 84)
    amp = (0.8 + 3.4 * fx.strength) * burst
    alpha = (95.0 + 95.0 * burst) * fx.ea * (0.55 + 0.5 * fx.glow) * (0.72 + 0.28 * fx.soft)
    _stroke_halo(p, path, red, 3.4 + fx.spread * 6.0, 85.0 * fx.ea * fx.glow * (0.6 + 0.5 * burst))
    _stroke_halo(p, path, cyan, 2.2 + fx.spread * 4.0, 72.0 * fx.ea * fx.glow)
    p.save()
    p.setPen(Qt.NoPen)
    for sign, col in ((-1.0, red), (1.0, cyan)):
        p.save()
        p.translate(sign * amp, sign * amp * 0.3)
        p.setBrush(_with_alpha(col, alpha))
        p.drawPath(path)
        p.restore()
    p.restore()


def _over_relic(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    """赛博侵蚀覆盖层：像素侵蚀缺口 + 扫描噪点 + 红青切片 + 脱落像素碎屑。"""
    step, burst = _relic_burst(fx.t)
    cyan = QColor(0, 234, 255)
    red = QColor(255, 42, 86)
    amber = QColor(255, 216, 96)
    dark = QColor(3, 2, 9)
    pad = db.adjusted(-5.0, -5.0, 5.0, 5.0)
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    # 1) 数字内部横向扫描噪线
    p.setPen(QPen(_with_alpha(dark, (85.0 + 45.0 * burst) * fx.ea), 0.8))
    y = db.top() + 1.0
    row = 0
    while y < db.bottom():
        p.drawLine(QPointF(db.left() - 2.0, y), QPointF(db.right() + 2.0, y))
        y += 3.0 if row % 2 == 0 else 4.0
        row += 1
    # 2) 像素侵蚀缺口：挖掉一块块数字，并在一侧留下红/青故障边
    n_chunks = 10
    for k in range(n_chunks):
        if _hash01(k * 4.19 + 0.6) < 0.18:
            continue
        hx = _hash01(k * 3.91 + 11.0)
        hy = _hash01(k * 5.33 + 4.2)
        w = 2.2 + 3.8 * _hash01(k * 2.17 + 6.0) * (0.75 + 0.35 * fx.strength)
        h = 1.8 + 2.6 * _hash01(k * 6.7 + 8.0)
        x = db.left() + hx * max(0.1, db.width() - w)
        yy = db.top() + hy * max(0.1, db.height() - h)
        p.fillRect(QRectF(x, yy, w, h), _with_alpha(dark, (178.0 + 62.0 * burst) * fx.ea))
        if k % 3 == 0:
            p.fillRect(QRectF(x, yy, w, 1.1), _with_alpha(red, (150.0 + 80.0 * burst) * fx.ea))
        elif k % 3 == 1:
            p.fillRect(QRectF(x + w - 1.1, yy, 1.1, h), _with_alpha(cyan, (128.0 + 80.0 * burst) * fx.ea))
    # 3) 故障切片：横向错位块
    for k in range(3):
        hy = _hash01(step * 1.71 + k * 3.37 + 2.2)
        hh = db.height() * (0.04 + 0.08 * _hash01(step * 2.31 + k * 5.17))
        y0 = db.top() + hy * max(0.0, db.height() - hh)
        shift = (_hash01(step * 4.13 + k * 1.91 + 5.0) - 0.5) * 2.0 * (1.4 + 6.5 * fx.strength) * burst
        if abs(shift) < 0.4:
            continue
        p.save()
        p.setClipRect(QRectF(db.left() - 6.0, y0, db.width() + 12.0, hh), Qt.IntersectClip)
        p.translate(shift, 0.0)
        p.fillPath(path, _with_alpha(cyan if k % 2 == 0 else red, (96.0 + 82.0 * burst) * fx.ea))
        p.restore()
    # 4) 数字内部的赛博电路蚀纹
    p.setPen(QPen(_with_alpha(cyan, 70.0 * fx.ea), 0.7))
    for k in range(2):
        yy = db.top() + db.height() * (0.32 + 0.36 * k)
        p.drawLine(QPointF(db.left() + db.width() * 0.08, yy),
                   QPointF(db.right() - db.width() * 0.12, yy - db.height() * 0.08))
    p.restore()

    # 5) 剥落漂浮的像素碎屑（红 / 青 / 少量警示黄）
    area = pad.adjusted(-fx.spread * 7.0, -fx.spread * 5.0, fx.spread * 7.0, fx.spread * 5.0)
    p.save()
    p.setPen(Qt.NoPen)
    for k in range(16):
        if _hash01(k * 3.7 + 0.9 + step * 0.31) < 0.34:
            continue
        hx = _hash01(k * 4.1 + 2.0)
        hy = _hash01(k * 6.3 + 1.4)
        ah = max(1.0, area.height())
        drift = (fx.t * (4.0 + 7.0 * _hash01(k * 1.17 + 3.1)) + hy * ah) % ah
        x = area.left() + hx * area.width() + math.sin(fx.t * 1.3 + k * 1.7) * 1.8
        x += (burst - 0.5) * 2.4 * (_hash01(k * 2.21 + 0.3) - 0.5)
        yy = area.bottom() - drift
        size = 1.1 + 2.3 * fx.strength * _hash01(k * 7.13 + 3.0)
        col = red if k % 3 == 0 else (amber if k % 7 == 0 else cyan)
        a = (95.0 + 140.0 * _hash01(step * 1.3 + k * 2.7 + 0.2)) * fx.ea
        p.setBrush(_with_alpha(col, a))
        p.drawRect(QRectF(x, yy, size, size))
        if burst > 0.64 and k % 4 == 0:
            p.setBrush(_with_alpha(red, a * 0.62))
            p.drawRect(QRectF(x - size * 1.35, yy + size * 0.3, size * 1.2, size * 0.7))
    p.restore()
    _stroke_halo(p, path, cyan, 1.0, 88.0 * fx.ea * (0.5 + 0.5 * burst))


def _under_pgr(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    """黑红侵蚀（战双帕弥什式）：暗红血晕外发光 + 沿字形边缘生长的荆棘残片。"""
    pulse = 0.72 + 0.28 * math.sin(fx.t * 2.1)
    crimson = QColor(196, 14, 40)
    bright = QColor(255, 46, 62)
    _stroke_halo(p, path, QColor(74, 2, 10), 9.0 + fx.spread * 12.0, 135.0 * fx.ea * fx.glow)
    _stroke_halo(p, path, crimson, 5.0 + fx.spread * 6.5, 168.0 * fx.ea * fx.glow * pulse)
    _stroke_halo(p, path, bright, 1.8 + fx.spread * 2.4, 138.0 * fx.ea * (0.6 + 0.4 * pulse))
    if path.length() <= 0.5:
        return
    center = db.center()
    base_alpha = (118.0 + 72.0 * pulse) * fx.ea * (0.6 + 0.5 * fx.glow)
    p.save()
    for k in range(10):
        frac = (k + 0.35 + 0.3 * _hash01(k * 3.7 + 1.0)) / 10.0
        pt = path.pointAtPercent(_clampf(frac))
        vx, vy = pt.x() - center.x(), pt.y() - center.y()
        norm = max(1e-3, math.hypot(vx, vy))
        nx, ny = vx / norm, vy / norm
        px_, py_ = -ny, nx
        ln = (6.0 + 10.0 * fx.strength) * (0.55 + 0.6 * _hash01(k * 4.1 + 2.0))
        bend = (_hash01(k * 2.7 + 4.0) - 0.5) * 0.9
        mid = QPointF(pt.x() + nx * ln * 0.5 + px_ * ln * bend * 0.35,
                      pt.y() + ny * ln * 0.5 + py_ * ln * bend * 0.35)
        end = QPointF(pt.x() + nx * ln + px_ * ln * bend,
                      pt.y() + ny * ln + py_ * ln * bend)
        spike = QPainterPath(pt)
        spike.lineTo(mid)
        spike.lineTo(end)
        pen = QPen(_with_alpha(QColor(20, 0, 4), base_alpha * 0.95), 2.6 + 1.2 * fx.strength)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setBrush(Qt.NoBrush)
        p.setPen(pen)
        p.drawPath(spike)
        pen2 = QPen(_with_alpha(crimson, base_alpha * 1.15), 1.2 + 0.7 * fx.strength)
        pen2.setCapStyle(Qt.RoundCap)
        pen2.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen2)
        p.drawPath(spike)
        p.setPen(Qt.NoPen)
        p.setBrush(_with_alpha(bright, min(240.0, base_alpha * 1.45)))
        p.drawEllipse(end, 1.0 + 0.6 * fx.strength, 1.0 + 0.6 * fx.strength)
    p.restore()


def _over_pgr(p: QPainter, path: QPainterPath, db: QRectF, fx: _Fx) -> None:
    """黑红侵蚀覆盖层：数字黑化渐变 + 猩红裂纹脉络 + 黑斑侵蚀 + 飘散余烬。"""
    pulse = 0.72 + 0.28 * math.sin(fx.t * 2.1)
    crimson = QColor(206, 18, 46)
    bright = QColor(255, 48, 66)
    ember = QColor(255, 124, 86)
    black = QColor(4, 1, 3)
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    # 1) 数字黑化：黑 → 深血红渐变覆盖在基础字色上，保留一点原有明暗
    g_dark = QLinearGradient(db.topLeft(), db.bottomRight())
    g_dark.setColorAt(0.0, _with_alpha(black, 212.0 * fx.ea))
    g_dark.setColorAt(0.50, _with_alpha(QColor(46, 3, 14), 196.0 * fx.ea))
    g_dark.setColorAt(1.0, _with_alpha(QColor(138, 9, 28), 176.0 * fx.ea))
    p.fillPath(path, g_dark)
    g_glow = QLinearGradient(db.bottomLeft(), db.topRight())
    g_glow.setColorAt(0.0, _with_alpha(QColor(172, 12, 34), 128.0 * fx.ea))
    g_glow.setColorAt(0.55, _with_alpha(QColor(64, 2, 15), 42.0 * fx.ea))
    g_glow.setColorAt(1.0, _with_alpha(QColor(0, 0, 0), 0.0))
    p.fillPath(path, g_glow)
    # 2) 不规则黑斑：侵蚀凹陷的暗块
    p.setPen(Qt.NoPen)
    for k in range(8):
        hx = _hash01(k * 3.13 + 5.0)
        hy = _hash01(k * 5.71 + 2.0)
        cx = db.left() + hx * db.width()
        cy = db.top() + hy * db.height()
        rr = 1.5 + 3.3 * fx.strength * _hash01(k * 2.37 + 1.0)
        p.setBrush(_with_alpha(QColor(2, 0, 2), 168.0 * fx.ea))
        p.drawEllipse(QPointF(cx, cy), rr * 1.45, rr)
    # 3) 猩红裂纹脉络（从字形上部向下蔓延，逐段分叉）
    p.setBrush(Qt.NoBrush)
    for k in range(5):
        x = db.left() + db.width() * (0.12 + 0.76 * _hash01(k * 3.77 + 2.0))
        y = db.top() + db.height() * 0.12 * _hash01(k * 1.91 + 9.0)
        qp = QPainterPath(QPointF(x, y))
        segs = 4 + int(2 * _hash01(k * 4.3 + 1.0))
        for j in range(segs):
            x += (db.width() / (segs * 1.7)) * (_hash01(k * 7.1 + j * 3.3 + 1.0) * 1.5 - 0.35)
            y += (db.height() / segs) * 0.9
            qp.lineTo(QPointF(x, y))
            if j == segs // 2 and k % 2 == 0:
                bx = x + db.width() * 0.08 * (_hash01(k * 2.9 + j * 5.2 + 0.5) - 0.5) * 2.0
                by = y + db.height() * 0.13
                penb = QPen(_with_alpha(bright, 150.0 * fx.ea), max(0.7, 0.9 + 0.4 * fx.strength))
                penb.setCapStyle(Qt.RoundCap)
                p.setPen(penb)
                p.drawLine(QPointF(x, y), QPointF(bx, by))
        pen0 = QPen(_with_alpha(QColor(18, 0, 4), 215.0 * fx.ea), 1.0 + 3.0 * fx.strength)
        pen0.setJoinStyle(Qt.RoundJoin)
        pen0.setCapStyle(Qt.RoundCap)
        p.setPen(pen0)
        p.drawPath(qp)
        pen1 = QPen(_with_alpha(crimson, 232.0 * fx.ea * (0.7 + 0.3 * pulse)), 1.7 + 0.8 * fx.strength)
        pen1.setJoinStyle(Qt.RoundJoin)
        pen1.setCapStyle(Qt.RoundCap)
        p.setPen(pen1)
        p.drawPath(qp)
        pen2 = QPen(_with_alpha(ember, 160.0 * fx.ea), 0.8)
        pen2.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen2)
        p.drawPath(qp)
    # 4) 外轮廓猩红描边，保证黑化数字在深色背景上仍清晰可读
    pen_r = QPen(_with_alpha(bright, 212.0 * fx.ea), 1.05)
    pen_r.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen_r)
    p.drawPath(path)
    p.restore()

    # 5) 周围上升的黑红余烬
    area = db.adjusted(-4.0 - fx.spread * 7.0, -6.0 - fx.spread * 8.0,
                       4.0 + fx.spread * 7.0, 4.0 + fx.spread * 7.0)
    p.save()
    p.setPen(Qt.NoPen)
    ah = max(1.0, area.height())
    for k in range(13):
        hx = _hash01(k * 4.3 + 1.2)
        hy = _hash01(k * 6.1 + 3.3)
        x = area.left() + hx * area.width() + math.sin(fx.t * 0.9 + k * 1.7) * (1.4 + fx.spread * 2.6)
        drift = (fx.t * (5.0 + 7.0 * _hash01(k * 2.23 + 0.7)) + hy * ah) % ah
        yy = area.bottom() - drift
        tw = 0.45 + 0.55 * math.sin(fx.t * (2.2 + (k % 3) * 0.6) + k * 1.9)
        if tw < 0.15:
            continue
        rr = (1.0 + 1.8 * fx.strength) * (0.65 + 0.35 * tw)
        col = (bright, ember, crimson)[k % 3]
        p.setBrush(_with_alpha(col, (125.0 + 102.0 * tw) * fx.ea))
        p.drawEllipse(QPointF(x, yy), rr, rr)
    p.restore()


_UNDER = {
    "sweep": _under_sweep,
    "nameplate": _under_nameplate,
    "neon": _under_neon,
    "scan": _under_scan,
    "stardust": _under_stardust,
    "glitch": _under_glitch,
    "relic": _under_relic,
    "pgr": _under_pgr,
}
_OVER = {
    "sweep": _over_sweep,
    "nameplate": _over_nameplate,
    "neon": _over_neon,
    "scan": _over_scan,
    "stardust": _over_stardust,
    "glitch": _over_glitch,
    "relic": _over_relic,
    "pgr": _over_pgr,
}
_STYLE_KEYS = ("sweep", "nameplate", "neon", "scan", "stardust", "glitch", "relic", "pgr")


# ----------------------------------------------------------------------
# 对外主入口：主界面 / 设置页预览 / 样式卡共用
# ----------------------------------------------------------------------
def paint_digits(p: QPainter, digit_path: QPainterPath, db: QRectF, cfg,
                 font_a: QColor, font_b: QColor, t: float, *,
                 style_override: int | None = None,
                 on_override: bool | None = None) -> None:
    """按配置绘制一整组 BPM 数字（基础渐变 + 可叠加的 6 种数字特效）。"""
    contrast = _pval(cfg, "digit_fx_contrast") / 100.0
    brightness = _pval(cfg, "digit_fx_brightness") / 100.0
    saturation = _pval(cfg, "digit_fx_saturation") / 100.0
    hue = _pval(cfg, "digit_fx_hue")
    c1 = _adjust_color(font_a, contrast, brightness, saturation, hue)
    c2 = _adjust_color(font_b, contrast, brightness, saturation, hue)
    digit_opacity = _pval(cfg, "digit_fx_digit_opacity") / 100.0
    fx_on = bool(getattr(cfg, "digit_fx_on", True)) if on_override is None else bool(on_override)
    style_idx = clamp_digit_fx_value(
        "digit_fx_style",
        getattr(cfg, "digit_fx_style", 0) if style_override is None else style_override,
    )
    style_idx = max(0, min(DIGIT_FX_COUNT - 1, style_idx))
    style = _STYLE_KEYS[style_idx]
    fx_opacity = _pval(cfg, "digit_fx_opacity") / 100.0
    strength = _pval(cfg, "digit_fx_strength") / 100.0
    contrast_factor = 0.35 + 0.65 * min(1.6, contrast)
    ea = fx_opacity * strength * contrast_factor
    fx_active = fx_on and ea > 0.002
    speed = _pval(cfg, "digit_fx_speed") / 100.0
    fx = _Fx(
        style=style_idx,
        t=float(t) * speed,
        ea=ea,
        strength=strength,
        glow=_pval(cfg, "digit_fx_glow") / 100.0,
        spread=_pval(cfg, "digit_fx_spread") / 100.0,
        soft=_pval(cfg, "digit_fx_softness") / 100.0,
        band=_pval(cfg, "digit_fx_band") / 100.0,
        angle=float(_pval(cfg, "digit_fx_angle")),
        c1=c1, c2=c2,
        hi=_mix(c2, QColor(255, 255, 255), 0.68),
        white=QColor(248, 253, 255),
        dark=QColor(6, 10, 24),
    )
    p.save()
    if digit_opacity < 0.999:
        p.setOpacity(p.opacity() * digit_opacity)

    if fx_active:
        _UNDER[style](p, digit_path, db, fx)

    # —— 原版基础绘制（渐变 + 外发光 + 细描边），配色走统一调色 ——
    gpen = QPen(_with_alpha(c2, 72.0), 3.2)
    gpen.setJoinStyle(Qt.RoundJoin)
    p.setBrush(Qt.NoBrush)
    p.setPen(gpen)
    p.drawPath(digit_path)

    grad_rect = QRectF(db.x(), db.y(), db.width(), db.height())
    start, end, _, _ = _axis(grad_rect, float(getattr(cfg, "fontangle", 0)))
    grad = QLinearGradient(start, end)
    grad.setColorAt(0.0, c1)
    grad.setColorAt(0.30, c1)
    grad.setColorAt(0.70, c2)
    grad.setColorAt(1.0, c2)
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(grad))
    p.drawPath(digit_path)
    edge = QPen(QBrush(grad), 0.75)
    edge.setJoinStyle(Qt.RoundJoin)
    p.setPen(edge)
    p.setBrush(Qt.NoBrush)
    p.drawPath(digit_path)

    if fx_active:
        _OVER[style](p, digit_path, db, fx)
    p.restore()


@lru_cache(maxsize=64)
def _cached_bpm_path(text: str, font_style: int) -> tuple[QPainterPath, QRectF]:
    from .readout import build_bpm_path, has_custom_bpm_font
    path = build_bpm_path(str(text), int(font_style), has_custom_bpm_font(), 1.0)
    return path, QRectF(path.boundingRect())


def paint_digits_preview(p: QPainter, rect: QRectF, text: str, cfg, t: float, *,
                         style_override: int | None = None,
                         on_override: bool | None = None) -> None:
    """把数字按当前字体/渐变/数字特效适配缩放到任意预览框内（设置页实时预览与 6 张样式卡）。"""
    font_style = max(0, min(5, int(getattr(cfg, "fontstyle", 0) or 0)))
    base_path, b = _cached_bpm_path(str(text), font_style)
    if b.width() <= 0.01 or b.height() <= 0.01 or rect.width() <= 1.0 or rect.height() <= 1.0:
        return
    sc = min(rect.height() * 0.80 / b.height(), rect.width() * 0.86 / b.width())
    tr = QTransform()
    tr.translate(rect.center().x(), rect.center().y())
    tr.scale(sc, sc)
    tr.translate(-(b.x() + b.width() / 2.0), -(b.y() + b.height() / 2.0))
    mapped = tr.map(base_path)
    db = QRectF(mapped.boundingRect())
    fa = qcolor(getattr(cfg, "font1", "FF38E8FF") or "FF38E8FF")
    fb = qcolor(getattr(cfg, "font2", "FFF472B6") or "FFF472B6")
    paint_digits(p, mapped, db, cfg, fa, fb, t,
                 style_override=style_override, on_override=on_override)