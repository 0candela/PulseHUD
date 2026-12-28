"""HUD 心率曲线面板：1:1 移植 C# `PaintSpark` / `DrawWaveLine` / `WavePreviewPoints` / `WaveRamp`。

6 种波形样式（background.ini 的 wave）：0 渐变平滑丝带 · 1 折线菱形 · 2 散点 · 3 残影 · 4 虚线彗星 · 5 虹彩丝带。
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF

from ...config.settings import BgCfg
from .decor import draw_decor_glyph
from .primitives import blend, chamfer_path, holo_stops, inflate, lin_grad, rgb, rounded_path

HISTORY_MAX = 90


# ----------------------------------------------------------------------
# 波形基础
# ----------------------------------------------------------------------
def wave_preview_points(area: QRectF, count: int, tt: float) -> list[QPointF]:
    pts: list[QPointF] = []
    mid = area.y() + area.height() * 0.56
    for k in range(count):
        u = k / max(1, count - 1)
        sub = (u * 2.15 + tt * 0.16) % 1.0
        v = 0.055 * math.sin(u * 22.0 + tt * 2.2)
        if 0.24 < sub < 0.34:
            v -= 0.13 * math.sin((sub - 0.24) / 0.10 * math.pi)
        if 0.37 < sub < 0.415:
            v += 0.76 * math.sin((sub - 0.37) / 0.045 * math.pi)
        if 0.415 < sub < 0.47:
            v -= 0.34 * math.sin((sub - 0.415) / 0.055 * math.pi)
        if 0.55 < sub < 0.72:
            v -= 0.13 * math.sin((sub - 0.55) / 0.17 * math.pi)
        v = max(-0.6, min(1.0, v))
        pts.append(QPointF(area.x() + area.width() * u, mid - v * area.height() * 0.45))
    return pts


def wave_ramp(u: float) -> QColor:
    u = max(0.0, min(1.0, float(u)))
    if u < 0.5:
        return blend(rgb(56, 232, 255), rgb(129, 140, 248), u / 0.5)
    return blend(rgb(129, 140, 248), rgb(244, 114, 182), (u - 0.5) / 0.5)


def smooth_path(points: list[QPointF], tension: float = 0.6) -> QPainterPath:
    """等价 GDI+ `GraphicsPath.AddCurve(points, tension)` 的基数样条。"""
    path = QPainterPath()
    n = len(points)
    if n == 0:
        return path
    path.moveTo(points[0])
    if n == 1:
        return path
    k = tension / 3.0
    for i in range(n - 1):
        p0 = points[i - 1] if i > 0 else points[i]
        p1 = points[i]
        p2 = points[i + 1]
        p3 = points[i + 2] if i + 2 < n else points[i + 1]
        c1 = QPointF(p1.x() + (p2.x() - p0.x()) * k, p1.y() + (p2.y() - p0.y()) * k)
        c2 = QPointF(p2.x() - (p3.x() - p1.x()) * k, p2.y() - (p3.y() - p1.y()) * k)
        path.cubicTo(c1, c2, p2)
    return path


def _closed_fill(path: QPainterPath, pts: list[QPointF], bottom: float) -> QPainterPath:
    fill = QPainterPath(path)
    fill.lineTo(pts[-1].x(), bottom)
    fill.lineTo(pts[0].x(), bottom)
    fill.closeSubpath()
    return fill


def _stroke(p: QPainter, path: QPainterPath, brush, width: float, join=Qt.RoundJoin, dash=None, dash_off=0.0) -> None:
    pen = QPen(QBrush(brush) if isinstance(brush, (QColor,)) else brush, float(width))
    pen.setJoinStyle(join)
    pen.setCapStyle(Qt.RoundCap)
    if dash is not None:
        pen.setDashPattern(dash)
        pen.setDashOffset(dash_off)
    p.save()
    p.setBrush(Qt.NoBrush)
    p.setPen(pen)
    p.drawPath(path)
    p.restore()


def _fill(p: QPainter, path: QPainterPath, brush) -> None:
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(brush) if isinstance(brush, QColor) else brush)
    p.drawPath(path)
    p.restore()


def _poly(pts) -> QPolygonF:
    out: list[QPointF] = []
    for pt in pts:
        if isinstance(pt, QPointF):
            out.append(pt)
        else:
            out.append(QPointF(pt[0], pt[1]))
    return QPolygonF(out)


def draw_wave_line(p: QPainter, rect: QRectF, pts: list[QPointF], style: int, tt: float, mini: bool = False) -> None:
    if len(pts) < 2:
        return
    style = max(0, min(5, int(style)))
    last = len(pts) - 1

    if style == 0:
        path = smooth_path(pts, 0.6)
        fb = lin_grad(rect, [(0.0, rgb(140, 110, 250, 92)), (1.0, rgb(56, 232, 255, 0))], 90.0)
        _fill(p, _closed_fill(path, pts, rect.bottom()), fb)
        _stroke(p, path, rgb(168, 120, 255, 58), 3.0 if mini else 4.2)
        lg = lin_grad(rect, holo_stops(), 0.0)
        _stroke(p, path, line_brush(lg), 1.25 if mini else 1.6)
        return

    if style == 1:
        path = QPainterPath()
        path.moveTo(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        fb = lin_grad(rect, [(0.0, rgb(56, 232, 255, 28 if mini else 42)), (1.0, rgb(168, 85, 247, 0))], 90.0)
        _fill(p, _closed_fill(path, pts, rect.bottom()), fb)
        _stroke(p, path, rgb(56, 232, 255, 70), 3.6 if mini else 5.4, join=Qt.MiterJoin)
        lg = lin_grad(rect, [(0.0, rgb(0, 244, 255)), (1.0, rgb(255, 80, 200))], 0.0)
        _stroke(p, path, line_brush(lg), 1.8 if mini else 2.5, join=Qt.MiterJoin)
        _stroke(p, path, rgb(244, 252, 255, 205), 0.75 if mini else 1.0, join=Qt.MiterJoin)
        step1 = max(4, len(pts) // 10)
        sz = 1.6 if mini else 2.1
        for i in range(step1 // 2, last, step1):
            pt = pts[i]
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(226, 250, 255, 210))
            p.drawPolygon(_poly([(pt.x(), pt.y() - sz), (pt.x() + sz, pt.y()),
                                 (pt.x(), pt.y() + sz), (pt.x() - sz, pt.y())]))
            p.restore()
        return

    if style == 2:
        path = QPainterPath()
        path.moveTo(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        _stroke(p, path, rgb(110, 220, 255, 74), 0.8 if mini else 1.0)
        for i in range(0, len(pts), 2):
            u = i / last
            c = wave_ramp(u)
            pulse = 0.5 + 0.5 * math.sin(tt * 3.4 + i * 0.6)
            rad = (0.85 if mini else 1.15) + pulse * (0.55 if mini else 0.8)
            pt = pts[i]
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c.red(), c.green(), c.blue(), 48))
            p.drawEllipse(pt, rad * 2.3, rad * 2.3)
            p.setBrush(QColor(c.red(), c.green(), c.blue(), 228))
            p.drawEllipse(pt, rad, rad)
            if i % 8 == 0:
                p.setBrush(rgb(248, 252, 255, 235))
                p.drawEllipse(pt, rad * 0.45, rad * 0.45)
            p.restore()
        return

    if style == 3:
        ox1 = 4.0 if mini else 8.0
        ox2 = 2.0 if mini else 4.0
        g1 = [QPointF(max(rect.x(), pt.x() - ox1), max(rect.y(), pt.y() - (1.2 if mini else 2.2))) for pt in pts]
        g2 = [QPointF(min(rect.right(), pt.x() + ox2), min(rect.bottom(), pt.y() + (0.8 if mini else 1.4))) for pt in pts]
        _stroke(p, smooth_path(g1, 0.6), rgb(56, 232, 255, 88), 1.4 if mini else 2.0)
        _stroke(p, smooth_path(g2, 0.6), rgb(180, 120, 255, 54), 1.1 if mini else 1.5)
        path = smooth_path(pts, 0.6)
        fb = lin_grad(rect, [(0.0, rgb(244, 114, 182, 22 if mini else 34)), (1.0, rgb(56, 232, 255, 0))], 90.0)
        _fill(p, _closed_fill(path, pts, rect.bottom()), fb)
        _stroke(p, smooth_path(pts, 0.6), line_brush(lin_grad(rect, holo_stops(), 0.0)), 1.5 if mini else 2.1)
        return

    if style == 4:
        path = smooth_path(pts, 0.55)
        _stroke(p, path, rgb(120, 210, 255, 40), 0.9 if mini else 1.2)
        dash_off = -(tt * 12.0)
        # GDI+ DashPattern 以线宽倍数计；Qt DashPattern 亦为线宽倍数
        _stroke(p, path, rgb(56, 232, 255, 58), 3.4 if mini else 4.8, dash=[1.5, 1.2], dash_off=dash_off)
        _stroke(p, path, line_brush(lin_grad(rect, holo_stops(), 0.0)), 1.5 if mini else 2.1,
                dash=[2.6, 2.2], dash_off=dash_off)
        u = (tt * 0.22) % 1.0
        pidx = max(0, min(last, int(u * last)))
        pp = pts[pidx]
        pr = 2.2 if mini else 3.0
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(56, 232, 255, 70))
        p.drawEllipse(pp, pr * 1.8, pr * 1.8)
        p.setBrush(rgb(250, 255, 255, 245))
        p.drawEllipse(pp, pr * 0.65, pr * 0.65)
        p.restore()
        return

    # style 5 虹彩丝带
    path = smooth_path(pts, 0.6)
    fb = lin_grad(rect, [(0.0, rgb(140, 110, 255, 46 if mini else 72)), (1.0, rgb(56, 232, 255, 0))], 90.0)
    _fill(p, _closed_fill(path, pts, rect.bottom()), fb)
    _stroke(p, path, rgb(140, 110, 255, 44), 6.5 if mini else 9.5)
    _stroke(p, path, line_brush(lin_grad(rect, holo_stops(), 0.0)), 2.9 if mini else 4.0)
    _stroke(p, path, rgb(245, 252, 255, 140), 1.0 if mini else 1.4)
    # 扫光
    p.save()
    p.setClipRect(rect, Qt.IntersectClip)
    span = rect.width() + 60.0
    bx = rect.x() - 30.0 + ((tt * 52.0) % span)
    p.setClipRect(QRectF(bx, rect.y() - 2.0, 22.0 if mini else 40.0, rect.height() + 4.0), Qt.IntersectClip)
    _stroke(p, path, rgb(255, 255, 255, 230), 1.5 if mini else 2.1)
    p.restore()


def line_brush(grad) -> QBrush:
    """QPen 接收 QBrush(QLinearGradient)；部分封装需要显式转换。"""
    return QBrush(grad)


# ----------------------------------------------------------------------
# PaintSpark：HUD 面板
# ----------------------------------------------------------------------
def paint_spark(p: QPainter, panel: QRectF, cfg: BgCfg, tt: float, history, decor_on=None) -> None:
    path = chamfer_path(panel, 7.0)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(4, 12, 28, 66))
    p.drawPath(path)
    pen = QPen(rgb(120, 205, 255, 58), 1.0)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()

    rect = QRectF(panel.x() + 5.0, panel.y() + 5.0, panel.width() - 10.0, panel.height() - 10.0)
    p.save()
    grid = QPen(rgb(255, 255, 255, 15), 1.0)
    p.setPen(grid)
    for i in range(1, 4):
        gy = rect.y() + rect.height() * i / 4.0
        p.drawLine(QPointF(rect.x(), gy), QPointF(rect.right(), gy))
    for j in range(1, 6):
        gx = rect.x() + rect.width() * j / 6.0
        p.drawLine(QPointF(gx, rect.y()), QPointF(gx, rect.bottom()))
    p.restore()

    x0, y0, right, bottom = panel.x(), panel.y(), panel.right(), panel.bottom()
    p.save()
    accent_pen = QPen(rgb(56, 232, 255, 190), 1.4)
    p.setPen(accent_pen)
    p.drawLine(QPointF(x0, y0 + 7.0), QPointF(x0 + 7.0, y0))
    p.drawLine(QPointF(right - 7.0, y0), QPointF(right, y0 + 7.0))
    p.drawLine(QPointF(right, bottom - 7.0), QPointF(right - 7.0, bottom))
    p.drawLine(QPointF(x0 + 7.0, bottom), QPointF(x0, bottom - 7.0))
    p.restore()

    # 上下刻度
    p.save()
    thin = QPen(rgb(120, 215, 255, 72), 1.0)
    hot = QPen(rgb(56, 232, 255, 150), 1.0)
    tx = panel.x() + 7.0 + 9.0
    idx = 0
    while tx <= panel.right() - 7.0 - 9.0:
        tl = 4.6 if idx % 5 == 0 else 2.2
        p.setPen(hot if idx % 5 == 0 else thin)
        p.drawLine(QPointF(tx, panel.y()), QPointF(tx, panel.y() + tl))
        p.drawLine(QPointF(tx, panel.bottom() - tl), QPointF(tx, panel.bottom()))
        tx += 9.0
        idx += 1
    p.restore()

    # 全息装饰
    if cfg.decor:
        flags = decor_on if decor_on is not None else cfg.decor_on
        dr = inflate(panel, 2.0)
        for dk in range(10):
            if flags is None or dk >= len(flags) or bool(flags[dk]):
                draw_decor_glyph(p, dk, dr, True, tt, False)

    hist = [float(v) for v in (history or ())]
    if len(hist) < 2:
        return
    lo = min(hist) - 7.0
    hi = max(hist) + 7.0
    span = max(14.0, hi - lo)
    pts = []
    for l, v in enumerate(hist):
        px = rect.x() + rect.width() * l / float(HISTORY_MAX - 1)
        py = rect.bottom() - (v - lo) / span * rect.height()
        pts.append(QPointF(px, py))
    draw_wave_line(p, rect, pts, int(cfg.wave), tt, False)
    n37 = len(hist) - 1
    last_x = rect.x() + rect.width() * n37 / float(HISTORY_MAX - 1)
    last_y = rect.bottom() - (hist[n37] - lo) / span * rect.height()
    p.save()
    p.setPen(QPen(rgb(56, 232, 255, 55), 1.0))
    p.drawLine(QPointF(last_x, rect.y() + 2.0), QPointF(last_x, rect.bottom() - 2.0))
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(244, 114, 182, 70))
    p.drawEllipse(QPointF(last_x, last_y), 5.0, 5.0)
    p.setBrush(rgb(244, 114, 182, 255))
    p.drawEllipse(QPointF(last_x, last_y), 2.0, 2.0)
    p.restore()


# ----------------------------------------------------------------------
# 兼容旧 API
# ----------------------------------------------------------------------
def paint_curve_panel(
    p: QPainter, rect: QRectF, data: list[int], *, wave: int, font_a: QColor | None = None,
    font_b: QColor | None = None, t: float = 0.0, cfg: BgCfg | None = None,
    decor: bool = True, decor_on=None,
) -> None:
    """旧调用：仅 HUD 面板 + 曲线（字体颜色参数保留以兼容测试）。"""
    if cfg is None:
        class _Cfg:
            pass
        c = _Cfg()
        c.decor = decor
        c.decor_on = decor_on
        c.wave = wave
    else:
        c = cfg
    paint_spark(p, rect, c, t, data, decor_on)