"""10 种动态心脏：逐行移植 C# V17 `HeartPath` / `DrawStyledHeart` / `DrawAemeath*` / `DrawSingularityHeart`。

预设 key 与 background.ini 的 heart 字段一致：
  "" 默认棱角心 · preset:holo / pulse / glitch / orbit / prism
  preset:aemeathBlue / aemeathRed / aemeathDual / singularity
  其它非空字符串 = 自定义图片（由调用方加载 QPixmap 传入 image）
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTransform

from ..theme import color, with_alpha
from .primitives import blend, glow, lin_grad, pen_of, rgb, rounded_path

HEART_PRESETS: tuple[tuple[str, str], ...] = (
    ("", "默认"),
    ("preset:holo", "全息"),
    ("preset:pulse", "熔核"),
    ("preset:glitch", "故障"),
    ("preset:orbit", "星环"),
    ("preset:prism", "棱镜"),
    ("preset:aemeathBlue", "爱弥斯蓝"),
    ("preset:aemeathRed", "爱弥斯红"),
    ("preset:aemeathDual", "双生爱弥斯"),
    ("preset:singularity", "奇点"),
)

_HEART_POINTS = (
    (16.0, 28.5), (6.2, 19.4), (4.0, 15.2), (4.0, 9.4), (7.4, 5.6), (12.2, 5.6),
    (16.0, 9.4), (19.8, 5.6), (24.6, 5.6), (28.0, 9.4), (28.0, 15.2), (25.8, 19.4),
    (16.0, 28.5),
)


def heart_style_id(h: str) -> int:
    return {
        "preset:holo": 1, "preset:pulse": 2, "preset:glitch": 3, "preset:orbit": 4,
        "preset:prism": 5, "preset:aemeathBlue": 6, "preset:aemeathRed": 7,
        "preset:aemeathDual": 8, "preset:singularity": 9,
    }.get(h or "", 0)


def heart_path() -> QPainterPath:
    path = QPainterPath()
    path.moveTo(*_HEART_POINTS[0])
    for x, y in _HEART_POINTS[1:]:
        path.lineTo(x, y)
    path.closeSubpath()
    return path


def _heart_lerp(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        int(round(a.red() + (b.red() - a.red()) * t)),
        int(round(a.green() + (b.green() - a.green()) * t)),
        int(round(a.blue() + (b.blue() - a.blue()) * t)),
    )


def ordered_heart_points() -> tuple[tuple[float, float], ...]:
    return _HEART_POINTS


def _decor_hash(n: int) -> float:
    v = math.sin(n * 12.9898 + 78.233) * 43758.5453
    return v - math.floor(v)


def _poly(pts) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in pts])


def _pen(brush, width: float) -> QPen:
    pen = QPen(QBrush(brush) if isinstance(brush, QColor) else brush, float(width))
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def _fill_grad(p: QPainter, path: QPainterPath, rect: QRectF, stops, angle: float) -> None:
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(lin_grad(rect, stops, angle)))
    p.drawPath(path)
    p.restore()


def _stroke(p: QPainter, path: QPainterPath, brush, width: float) -> None:
    p.save()
    p.setBrush(Qt.NoBrush)
    pen = _pen(brush, width)
    p.setPen(pen)
    p.drawPath(path)
    p.restore()


def _line(p: QPainter, pen: QPen, x1, y1, x2, y2) -> None:
    p.save()
    p.setPen(pen)
    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    p.restore()


def _rect_grad_stroke(p: QPainter, path: QPainterPath, rect: QRectF, stops, angle: float, width: float) -> None:
    p.save()
    p.setBrush(Qt.NoBrush)
    p.setPen(_pen(lin_grad(rect, stops, angle), width))
    p.drawPath(path)
    p.restore()


# ----------------------------------------------------------------------
# 爱弥斯 / 奇点（style 6~9）
# ----------------------------------------------------------------------
def draw_aemeath_heart(p: QPainter, path: QPainterPath, b: QRectF, tt: float, red: bool) -> None:
    w, h = b.width(), b.height()
    cx, cy = b.x() + w / 2.0, b.y() + h / 2.0
    pul = 0.5 + 0.5 * math.sin(tt * (5.4 if red else 3.2))
    glow_c = rgb(255, 72, 142) if red else rgb(70, 190, 255)
    glow(p, cx, cy, w * (1.06 + 0.08 * pul), glow_c, int(74 + 52 * pul))
    c_top = rgb(255, 236, 246) if red else rgb(238, 244, 255)
    c_mid1 = rgb(255, 128, 200) if red else rgb(128, 244, 255)
    c_mid2 = rgb(240, 38, 112) if red else rgb(48, 134, 255)
    c_bot = rgb(156, 8, 62) if red else rgb(20, 56, 196)
    _fill_grad(p, path, QRectF(b.x(), b.y() - 1.0, w, h + 2.0),
               [(0.0, c_top), (0.28, c_mid1), (0.62, c_mid2), (1.0, c_bot)], 90.0)

    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    # 晶体核心菱形
    diamond = [
        (cx, b.y() + h * 0.18), (cx + w * 0.155, cy - h * 0.02),
        (cx, b.bottom() - h * 0.02), (cx - w * 0.155, cy - h * 0.02),
    ]
    p.setPen(Qt.NoPen)
    dr = QRectF(cx - w * 0.17, b.y() + h * 0.16, w * 0.34, h * 0.82)
    p.setBrush(lin_grad(dr, [
        (0.0, rgb(255, 255, 255, int(150 + 80 * pul))),
        (1.0, rgb(255 if red else 150, 170 if red else 240, 214 if red else 255, 70)),
    ], 90.0))
    p.drawPolygon(_poly(diamond))
    p.setPen(QPen(rgb(255, 255, 255, 220), 0.9))
    p.drawPolygon(_poly(diamond))
    # 竖向晶脊
    p.setPen(_pen(rgb(255, 255, 255, 95), 3.2))
    p.drawLine(QPointF(cx, b.y() + h * 0.12), QPointF(cx, b.bottom() - h * 0.015))
    p.setPen(_pen(rgb(255, 255, 255, 236), 1.2))
    p.drawLine(QPointF(cx, b.y() + h * 0.12), QPointF(cx, b.bottom() - h * 0.015))
    # 翼状晶面折线
    notch = (cx, b.y() + h * 0.365)
    wing_y = cy - h * 0.03
    lw, rw = (cx - w * 0.335, wing_y), (cx + w * 0.335, wing_y)
    lp = (cx, b.bottom() - h * 0.01)
    lt, rt = (cx - w * 0.245, b.y() + h * 0.17), (cx + w * 0.245, b.y() + h * 0.17)
    fc = QPen(rgb(255, 255, 255, int(120 + 70 * pul)), 0.78)
    for a, c in ((lt, lw), (lw, lp), (rt, rw), (rw, lp), (lt, notch), (rt, notch),
                 (lw, diamond[1]), (rw, diamond[1]), (lw, diamond[3]), (rw, diamond[3]),
                 (notch, diamond[0]), (diamond[1], diamond[2]), (diamond[3], diamond[2])):
        p.setPen(fc)
        p.drawLine(QPointF(*a), QPointF(*c))
    # 翼面微光三角
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(255, 255, 255, int(40 + 34 * pul)))
    p.drawPolygon(_poly([lt, lw, (cx - w * 0.06, cy - h * 0.02)]))
    p.drawPolygon(_poly([rt, rw, (cx + w * 0.06, cy - h * 0.02)]))
    # 流动高光扫过
    hp = (tt * (0.58 if red else 0.40)) % 1.0
    hx = b.x() - w * 0.45 + hp * (w * 1.9)
    p.save()
    p.translate(hx + w * 0.15, cy)
    p.rotate(-18.0)
    p.translate(-(hx + w * 0.15), -cy)
    sh_rect = QRectF(hx, b.y() - h * 0.4, max(2.0, w * 0.30), h * 1.8)
    p.fillRect(sh_rect, lin_grad(sh_rect, [(0.0, rgb(255, 255, 255, 0)), (0.5, rgb(255, 255, 255, 120)), (1.0, rgb(255, 255, 255, 0))], 0.0))
    p.restore()
    # 星屑
    sp_n = 10 if red else 7
    for i in range(sp_n):
        ang = tt * (1.4 if red else 0.9) + i * 1.37
        rad = 0.20 + 0.20 * _decor_hash(i * 5 + (3 if red else 11))
        px = cx + math.cos(ang) * w * rad
        py = cy + math.sin(ang * 1.3) * h * rad * 0.9
        tw = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(tt * (8.5 if red else 5.2) + i * 1.9))
        sc = rgb(255, 255, 255) if i % 2 == 0 else (rgb(255, 214, 236) if red else rgb(200, 250, 255))
        ss = 1.1 + 1.5 * tw
        p.setPen(Qt.NoPen)
        p.setBrush(with_alpha(sc, int(230 * tw)))
        p.drawEllipse(QPointF(px, py), ss / 2, ss / 2)
    # 四芒星
    stw = 0.5 + 0.5 * math.sin(tt * (6.0 if red else 3.6))
    sx, sy = cx + w * 0.19, b.y() + h * 0.115
    star = QPen(rgb(255, 255, 255, int(150 + 90 * stw)), 0.85)
    sr = 2.0 + 2.4 * stw
    p.setPen(star)
    p.drawLine(QPointF(sx - sr, sy), QPointF(sx + sr, sy))
    p.drawLine(QPointF(sx, sy - sr), QPointF(sx, sy + sr))
    p.restore()

    # 外发光与描边
    _stroke(p, path, with_alpha(glow_c, 74 if red else 62), 4.6)
    e1 = rgb(255, 228, 242) if red else rgb(222, 248, 255)
    e2 = rgb(255, 84, 166) if red else rgb(88, 184, 255)
    _rect_grad_stroke(p, path, QRectF(b.x(), b.y(), w, h), [(0.0, e1), (1.0, e2)], 60.0, 1.7)
    _stroke(p, path, rgb(255, 255, 255, 190), 0.7)


def draw_aemeath_dual(p: QPainter, path: QPainterPath, b: QRectF, tt: float) -> None:
    w, h = b.width(), b.height()
    cx, cy = b.x() + w / 2.0, b.y() + h / 2.0
    pul = 0.5 + 0.5 * math.sin(tt * 4.2)
    glow(p, cx - w * 0.20, cy, w * 0.86, rgb(70, 190, 255), int(54 + 42 * pul))
    glow(p, cx + w * 0.20, cy, w * 0.86, rgb(255, 72, 142), int(54 + 42 * (1 - pul)))
    _fill_grad(p, path, QRectF(b.x(), b.y(), w, h), [
        (0.0, rgb(24, 72, 224)), (0.22, rgb(80, 200, 255)), (0.47, rgb(250, 252, 255)),
        (0.54, rgb(255, 226, 244)), (0.78, rgb(255, 92, 162)), (1.0, rgb(156, 8, 62)),
    ], 0.0)
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    diamond = [
        (cx, b.y() + h * 0.18), (cx + w * 0.155, cy - h * 0.02),
        (cx, b.bottom() - h * 0.02), (cx - w * 0.155, cy - h * 0.02),
    ]
    p.setPen(Qt.NoPen)
    p.setBrush(lin_grad(QRectF(cx - w * 0.17, b.y() + h * 0.16, w * 0.34, h * 0.82), [
        (0.0, rgb(220, 250, 255, int(170 + 70 * pul))), (1.0, rgb(255, 170, 216, 150)),
    ], 0.0))
    p.drawPolygon(_poly(diamond))
    p.setPen(QPen(rgb(255, 255, 255, 230), 0.95))
    p.drawPolygon(_poly(diamond))
    # 竖向晶脊
    rg = QRectF(cx - 1.0, b.y() + h * 0.12, 2.0, h * 0.86)
    p.setPen(_pen(lin_grad(rg, [(0.0, rgb(180, 246, 255, 240)), (1.0, rgb(255, 200, 232, 240))], 90.0), 1.3))
    p.drawLine(QPointF(cx, b.y() + h * 0.12), QPointF(cx, b.bottom() - h * 0.015))
    p.setPen(_pen(rgb(255, 255, 255, 90), 3.2))
    p.drawLine(QPointF(cx, b.y() + h * 0.15), QPointF(cx, b.bottom() - h * 0.03))
    # 翼状晶面折线
    notch = (cx, b.y() + h * 0.365)
    wing_y = cy - h * 0.03
    lw, rw = (cx - w * 0.335, wing_y), (cx + w * 0.335, wing_y)
    lp = (cx, b.bottom() - h * 0.01)
    lt, rt = (cx - w * 0.245, b.y() + h * 0.17), (cx + w * 0.245, b.y() + h * 0.17)
    fc = QPen(rgb(255, 255, 255, int(135 + 65 * pul)), 0.8)
    for a, c in ((lt, lw), (lw, lp), (rt, rw), (rw, lp), (lt, notch), (rt, notch),
                 (lw, diamond[1]), (rw, diamond[1]), (lw, diamond[3]), (rw, diamond[3]), (notch, diamond[0])):
        p.setPen(fc)
        p.drawLine(QPointF(*a), QPointF(*c))
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(190, 240, 255, int(46 + 34 * pul)))
    p.drawPolygon(_poly([lt, lw, (cx - w * 0.06, cy - h * 0.02)]))
    p.setBrush(rgb(255, 206, 232, int(46 + 34 * (1 - pul))))
    p.drawPolygon(_poly([rt, rw, (cx + w * 0.06, cy - h * 0.02)]))
    # 对角流动高光
    hp = (tt * 0.52) % 1.0
    hx = b.x() - w * 0.4 + hp * (w * 1.8)
    p.save()
    p.translate(hx + w * 0.13, cy)
    p.rotate(-18.0)
    p.translate(-(hx + w * 0.13), -cy)
    sr = QRectF(hx, b.y() - h * 0.5, max(2.0, w * 0.26), h * 2.0)
    p.fillRect(sr, lin_grad(sr, [(0.0, rgb(190, 240, 255, 0)), (1.0, rgb(255, 220, 240, 170))], 0.0))
    p.restore()
    # 双色星屑
    for i in range(12):
        ang = tt * 1.15 + i * 1.13
        rad = 0.16 + 0.22 * _decor_hash(i * 7 + 5)
        px = cx + math.cos(ang) * w * rad
        py = cy + math.sin(ang * 1.25) * h * rad * 0.9
        tw = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(tt * 6.8 + i * 1.7))
        sc = rgb(205, 248, 255) if i % 2 == 0 else rgb(255, 198, 228)
        ss = 1.1 + 1.6 * tw
        p.setPen(Qt.NoPen)
        p.setBrush(with_alpha(sc, int(235 * tw)))
        p.drawEllipse(QPointF(px, py), ss / 2, ss / 2)
    stw = 0.5 + 0.5 * math.sin(tt * 4.8)
    sr = 2.0 + 2.3 * stw
    sx = cx + (w * 0.19 if pul > 0.5 else -w * 0.21)
    sy = b.y() + h * 0.115
    p.setPen(QPen(rgb(255, 255, 255, int(155 + 85 * stw)), 0.85))
    p.drawLine(QPointF(sx - sr, sy), QPointF(sx + sr, sy))
    p.drawLine(QPointF(sx, sy - sr), QPointF(sx, sy + sr))
    p.restore()

    _rect_grad_stroke(p, path, QRectF(b.x(), b.y(), w, h),
                      [(0.0, rgb(70, 190, 255, 72)), (1.0, rgb(255, 92, 166, 72))], 0.0, 4.6)
    _rect_grad_stroke(p, path, QRectF(b.x(), b.y(), w, h),
                      [(0.0, rgb(222, 248, 255)), (1.0, rgb(255, 120, 188))], 0.0, 1.7)
    _stroke(p, path, rgb(255, 255, 255, 195), 0.7)


def draw_singularity_heart(p: QPainter, path: QPainterPath, b: QRectF, tt: float) -> None:
    w, h = b.width(), b.height()
    cx, cy = b.x() + w / 2.0, b.y() + h / 2.0
    pul = 0.5 + 0.5 * math.sin(tt * 2.4)
    glow(p, cx, cy, w * (1.08 + 0.10 * pul), rgb(150, 72, 255), int(58 + 46 * pul))
    glow(p, cx, cy, w * 0.70, rgb(255, 140, 70), int(34 + 28 * (1 - pul)))
    sweep = (tt * 160.0) % 360.0

    # 背后吸积盘
    p.save()
    p.translate(cx, cy + h * 0.04)
    p.rotate(-22.0)
    disc = QRectF(-w * 0.70, -h * 0.23, w * 1.40, h * 0.46)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(rgb(255, 150, 70, 190), 1.7))
    p.drawArc(disc, int(sweep * 16), int(96 * 16))
    p.setPen(QPen(rgb(168, 90, 255, 180), 1.4))
    d2 = QRectF(disc.x() + 3, disc.y() + 2, disc.width() - 6, disc.height() - 4)
    p.drawArc(d2, int((sweep + 118) * 16), int(78 * 16))
    p.setPen(QPen(rgb(90, 220, 255, 165), 1.15))
    d3 = QRectF(disc.x() - 3, disc.y() - 2.5, disc.width() + 6, disc.height() + 5)
    p.drawArc(d3, int((sweep + 236) * 16), int(62 * 16))
    p.setPen(Qt.NoPen)
    for i in range(10):
        a = math.radians(sweep * 2 + i * 36)
        rx = disc.width() / 2 + (0 if i % 2 == 0 else 4)
        ry = disc.height() / 2 + (0 if i % 2 == 0 else 2.5)
        px, py = math.cos(a) * rx, math.sin(a) * ry
        pc = rgb(255, 180, 255) if i % 3 == 0 else (rgb(255, 220, 140) if i % 3 == 1 else rgb(170, 240, 255))
        ss = 2.1 if i % 2 == 0 else 1.5
        p.setBrush(rgb(pc.red(), pc.green(), pc.blue(), 210))
        p.drawEllipse(QPointF(px, py), ss / 2, ss / 2)
    p.restore()

    # 深空黑紫心体
    _fill_grad(p, path, QRectF(b.x(), b.y(), w, h), [
        (0.0, rgb(76, 34, 124)), (0.34, rgb(34, 14, 68)), (0.72, rgb(16, 8, 36)), (1.0, rgb(6, 4, 16)),
    ], 90.0)
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    glow(p, cx, cy + h * 0.02, w * (0.42 + 0.14 * pul), rgb(255, 220, 250), int(82 + 60 * pul))
    glow(p, cx, cy + h * 0.02, w * (0.22 + 0.06 * pul), rgb(255, 190, 110), int(70 + 40 * (1 - pul)))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(rgb(180, 130, 255, 170), 1.0))
    p.drawArc(QRectF(cx - w * 0.30, cy - h * 0.24, w * 0.60, h * 0.48), int((sweep + 20) * 16), int(110 * 16))
    p.setPen(QPen(rgb(255, 150, 100, 140), 0.9))
    p.drawArc(QRectF(cx - w * 0.24, cy - h * 0.19, w * 0.48, h * 0.38), int((sweep + 170) * 16), int(92 * 16))
    # 坠入粒子
    p.setPen(Qt.NoPen)
    for i in range(11):
        phase = (tt * 0.42 + i / 11.0) % 1.0
        frac = 1.0 - phase
        ang = i * 2.399 + tt * 0.45
        px = cx + math.cos(ang) * w * 0.34 * frac
        py = cy + math.sin(ang) * h * 0.32 * frac + h * 0.03
        pc = rgb(255, 214, 140) if i % 3 == 0 else (rgb(180, 140, 255) if i % 3 == 1 else rgb(160, 236, 255))
        ss = 1.2 + 1.5 * phase
        p.setBrush(rgb(pc.red(), pc.green(), pc.blue(), int(40 + 215 * phase)))
        p.drawEllipse(QPointF(px, py), ss / 2, ss / 2)
    # 黑洞核心与吸积环
    core_r = w * (0.105 + 0.012 * pul)
    p.setBrush(rgb(2, 2, 8, 250))
    p.drawEllipse(QPointF(cx, cy + h * 0.02), core_r, core_r)
    p.setPen(QPen(rgb(255, 220, 250, 235), 1.25))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(cx, cy + h * 0.02), core_r, core_r)
    p.setPen(QPen(rgb(255, 170, 86, int(180 + 60 * pul)), 2.1))
    p.drawArc(QRectF(cx - core_r - 2.2, cy + h * 0.02 - core_r - 2.2, (core_r + 2.2) * 2, (core_r + 2.2) * 2),
              int((sweep % 360) * 16), int(150 * 16))
    # 高光扫掠
    hp = (tt * 0.36) % 1.0
    hx = b.x() - w * 0.4 + hp * (w * 1.8)
    srect = QRectF(hx, b.y(), max(2.0, w * 0.22), h)
    p.fillRect(srect, lin_grad(srect, [(0.0, rgb(255, 255, 255, 0)), (0.5, rgb(230, 200, 255, 92)), (1.0, rgb(255, 255, 255, 0))], 0.0))
    p.restore()

    # 前侧吸积弧
    p.save()
    p.translate(cx, cy + h * 0.04)
    p.rotate(-22.0)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(rgb(255, 196, 120, 205), 1.8))
    p.drawArc(QRectF(-w * 0.62, -h * 0.20, w * 1.24, h * 0.40), int((sweep + 20) * 16), int(72 * 16))
    p.restore()

    _rect_grad_stroke(p, path, QRectF(b.x(), b.y(), w, h),
                      [(0.0, rgb(168, 90, 255, 72)), (1.0, rgb(255, 130, 86, 76))], 40.0, 4.4)
    _rect_grad_stroke(p, path, QRectF(b.x(), b.y(), w, h),
                      [(0.0, rgb(255, 190, 140)), (1.0, rgb(250, 238, 255, 226))], 80.0, 1.7)
    _stroke(p, path, rgb(210, 160, 255, 190), 0.85)


# ----------------------------------------------------------------------
# DrawStyledHeart（0..9）
# ----------------------------------------------------------------------
def draw_styled_heart(p: QPainter, style: int, path: QPainterPath, b: QRectF, tt: float) -> None:
    w, h = b.width(), b.height()
    cx, cy = b.x() + w / 2.0, b.y() + h / 2.0
    style = int(style)

    if style == 0:
        pv = 0.5 + 0.5 * math.sin(tt * 2.6)
        glow(p, cx, cy, w * 0.98, rgb(186, 210, 242), int(28 + 28 * pv))
        _stroke(p, path, rgb(190, 214, 244, int(54 + 24 * pv)), 4.2)
        _rect_grad_stroke(p, path, b, [
            (0.0, rgb(250, 252, 255)),
            (0.5, _heart_lerp(rgb(214, 228, 252), rgb(255, 255, 255), pv)),
            (1.0, rgb(158, 190, 236)),
        ], 55.0, 1.55)
        gp = (tt * 0.55) % 1.0
        gx, gy = b.x() + w * (0.18 + 0.64 * gp), b.y() + h * (0.18 + 0.14 * math.sin(tt * 2.2))
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(235, 248, 255, int(140 + 80 * pv)))
        p.drawEllipse(QPointF(gx, gy), 1.1, 1.1)
        p.restore()
        return

    if style == 1:
        pv = 0.5 + 0.5 * math.sin(tt * 2.4)
        glow(p, cx, cy, w * (0.92 + 0.08 * pv), rgb(56, 232, 255), int(56 + 40 * pv))
        _fill_grad(p, path, b, [(0.0, rgb(56, 232, 255, 34)), (1.0, rgb(168, 85, 247, 22))],
                   30.0 + 30.0 * math.sin(tt * 0.8))
        _stroke(p, path, rgb(56, 232, 255, 46), 5.2)
        _rect_grad_stroke(p, path, QRectF(b.x() - 2, b.y(), w + 4, h),
                          [(0.0, rgb(56, 232, 255)), (1.0, rgb(178, 120, 255))],
                          25.0 + 20.0 * math.sin(tt * 1.1), 1.85)
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        sy = b.y() + h * ((tt * 0.55) % 1.0)
        sr = QRectF(b.x() - 2, sy - 4, w + 4, 8)
        p.fillRect(sr, lin_grad(sr, [(0.0, rgb(150, 245, 255, 0)), (0.5, rgb(230, 252, 255, 130)), (1.0, rgb(150, 245, 255, 0))], 90.0))
        p.restore()
        p.save()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgb(96, 238, 255, 150), 1.0))
        p.drawLine(QPointF(b.x() + 3, cy), QPointF(cx - 2, cy))
        p.drawLine(QPointF(cx + 2, cy), QPointF(b.right() - 3, cy))
        p.drawLine(QPointF(cx, cy), QPointF(cx, b.bottom() - 3))
        p.drawRect(QRectF(cx - 2.4, cy - 2.4, 4.8, 4.8))
        p.setPen(Qt.NoPen)
        bl = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(tt * 4.2))
        p.setBrush(rgb(220, 250, 255, min(255, int(150 + 105 * bl))))
        for px, py in ((b.x() + 2, cy - 1.6), (b.right() - 5.2, cy - 1.6), (cx - 1.6, b.bottom() - 4.4)):
            p.drawEllipse(QPointF(px + 1.6, py + 1.6), 1.6, 1.6)
        p.restore()
        return

    if style == 2:
        pv = 0.5 + 0.5 * math.sin(tt * 3.6)
        glow(p, cx, cy, w * (1.0 + 0.10 * pv), rgb(255, 150, 90), int(72 + 46 * pv))
        _fill_grad(p, path, b, [(0.0, rgb(255, 206, 110, int(60 + 34 * pv))), (1.0, rgb(244, 114, 182, int(34 + 20 * pv)))], 60.0)
        _stroke(p, path, rgb(255, 170, 90, 50), 5.0)
        _rect_grad_stroke(p, path, b, [(0.0, rgb(255, 232, 146)), (1.0, rgb(255, 108, 152))], 35.0, 1.95)
        sc = 0.62 + 0.10 * pv
        inner = QPainterPath(path)
        tr = QTransform()
        tr.translate(cx, cy)
        tr.scale(sc, sc)
        tr.translate(-cx, -cy)
        inner = tr.map(inner)
        _stroke(p, inner, rgb(255, 242, 196, int(90 + 100 * pv)), 1.1)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(255, 246, 208, int(70 + 90 * pv)))
        p.drawEllipse(QRectF(cx - w * 0.13, cy - h * 0.07, w * 0.26, h * 0.28))
        p.setClipPath(path, Qt.IntersectClip)
        for i in range(6):
            ph = (tt * 0.52 + i / 6.0) % 1.0
            ex = cx + math.sin(ph * 6.0 + i * 1.7) * w * 0.26
            ey = b.bottom() - ph * h * 1.04
            ea = math.sin(ph * math.pi)
            es = 1.2 + 1.5 * (1.0 - ph)
            p.setBrush(rgb(255, 226, 150, int(210 * ea)))
            p.drawEllipse(QPointF(ex, ey), es / 2, es / 2)
        p.restore()
        return

    if style == 3:
        pv = 0.5 + 0.5 * math.sin(tt * 5.4)
        glow(p, cx, cy, w * 0.9, rgb(168, 85, 247), int(54 + 30 * pv))
        _rect_grad_stroke(p, path, b, [(0.0, rgb(120, 240, 255)), (1.0, rgb(255, 120, 210))],
                          20.0 + 16.0 * math.sin(tt * 1.7), 1.7)
        sp = math.sin(tt * 17.0)
        if sp > 0.1:
            from .primitives import translate_path
            for k in range(2):
                copy = translate_path(path, (-1 if k == 0 else 1) * (1.1 + 1.2 * sp), 0.0)
                _stroke(p, copy, rgb(56, 232, 255, 125) if k == 0 else rgb(244, 114, 182, 125), 1.2)
        frame = int(math.floor(tt * 10.0))
        for i in range(4):
            band_y = b.y() + h * (0.16 + 0.19 * i + 0.05 * (_decor_hash(frame * 7 + i) - 0.5))
            band_h = h * (0.035 + 0.045 * _decor_hash(frame * 3 + i + 5))
            offx = (_decor_hash(frame * 11 + i * 3) - 0.5) * w * 0.26
            if _decor_hash(frame + i * 9) < 0.25:
                continue
            from .primitives import translate_path
            copy = translate_path(path, offx, 0.0)
            p.save()
            p.setClipRect(QRectF(b.x() - 8, band_y, w + 16, band_h), Qt.IntersectClip)
            _stroke(p, copy, rgb(56, 232, 255, 185) if i % 2 == 0 else rgb(244, 114, 182, 185), 1.35)
            _stroke(p, copy, rgb(240, 246, 255, 220), 1.4)
            p.restore()
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(230, 244, 255, 170))
        p.drawRect(QRectF(b.x() - 4, b.y() + h * 0.42, 3, 1.2))
        p.drawRect(QRectF(b.right() + 1, b.y() + h * 0.66, 3.4, 1.2))
        p.restore()
        return

    if style == 4:
        pv = 0.5 + 0.5 * math.sin(tt * 2.0)
        glow(p, cx, cy, w * 1.0, rgb(120, 150, 255), int(56 + 34 * pv))
        for ring in range(2):
            rx = w * (0.60 + 0.06 * ring)
            ry = h * (0.20 + 0.07 * ring)
            rot = -24.0 if ring == 0 else 26.0
            rc = rgb(96, 232, 255, 200) if ring == 0 else rgb(244, 114, 182, 190)
            p.save()
            p.translate(cx, cy)
            p.rotate(rot)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(rc, 1.05))
            p.drawEllipse(QPointF(0, 0), rx, ry)
            ang = tt * (1.8 if ring == 0 else -1.35) + ring * 2.1
            px, py = math.cos(ang) * rx, math.sin(ang) * ry
            glow(p, px, py, 5.0, rgb(56, 232, 255) if ring == 0 else rgb(244, 114, 182), 150)
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(255, 220, 252, 255) if ring == 0 else rgb(255, 224, 242, 255))
            p.drawEllipse(QPointF(px, py), 1.7, 1.7)
            p.restore()
        _fill_grad(p, path, b, [(0.0, rgb(48, 66, 190, 42)), (1.0, rgb(168, 85, 247, 30))], 45.0)
        _rect_grad_stroke(p, path, b, [(0.0, rgb(124, 232, 255)), (1.0, rgb(194, 132, 252))],
                          40.0 + 16.0 * math.sin(tt * 1.2), 1.8)
        sr = 0.5 + 0.5 * math.sin(tt * 3.2)
        p.save()
        p.setPen(QPen(rgb(255, 255, 255, int(160 + 70 * sr)), 0.9))
        r0 = 2.2 + 2.6 * sr
        p.drawLine(QPointF(cx - r0, cy), QPointF(cx + r0, cy))
        p.drawLine(QPointF(cx, cy - r0), QPointF(cx, cy + r0))
        p.drawLine(QPointF(cx - r0 * 0.45, cy - r0 * 0.45), QPointF(cx + r0 * 0.45, cy + r0 * 0.45))
        p.drawLine(QPointF(cx - r0 * 0.45, cy + r0 * 0.45), QPointF(cx + r0 * 0.45, cy - r0 * 0.45))
        p.restore()
        return

    if style == 5:
        pv = 0.5 + 0.5 * math.sin(tt * 2.8)
        glow(p, cx, cy, w * 1.0, rgb(190, 160, 255), int(58 + 38 * pv))
        _fill_grad(p, path, b, [(0.0, rgb(255, 255, 255, 46)), (1.0, rgb(160, 220, 255, 26))], 75.0)
        pal = [rgb(110, 240, 255), rgb(110, 170, 255), rgb(190, 132, 252), rgb(255, 120, 210), rgb(255, 214, 130), rgb(110, 240, 255)]
        stops = []
        shift = int(tt * 3.0) % 6
        for k in range(6):
            stops.append((k * 0.2, pal[(k + shift) % 6]))
        _rect_grad_stroke(p, path, b, stops, 25.0 + 40.0 * math.sin(tt * 1.1), 2.0)
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        notch = (cx, b.y() + h * 0.30)
        lw, rw = (b.x() + w * 0.12, cy + h * 0.02), (b.right() - w * 0.12, cy + h * 0.02)
        bot = (cx, b.bottom() - h * 0.01)
        top_l, top_r = (b.x() + w * 0.26, b.y() + h * 0.12), (b.right() - w * 0.26, b.y() + h * 0.12)
        p.setPen(Qt.NoPen)
        for col, pts in ((rgb(110, 240, 255, 40), [top_l, notch, lw]),
                         (rgb(255, 120, 210, 40), [top_r, notch, rw]),
                         (rgb(255, 214, 130, 40), [lw, bot, rw])):
            p.setBrush(col)
            p.drawPolygon(_poly(pts))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgb(255, 255, 255, 180), 0.85))
        for a, c in ((top_l, notch), (top_r, notch), (notch, lw), (notch, rw), (lw, bot), (rw, bot), (notch, bot)):
            p.drawLine(QPointF(*a), QPointF(*c))
        hp = (tt * 0.45) % 1.0
        hx = b.x() - w * 0.3 + hp * (w * 1.6)
        srect = QRectF(hx, b.y(), max(2.0, w * 0.22), h)
        p.fillRect(srect, lin_grad(srect, [(0.0, rgb(255, 255, 255, 0)), (0.5, rgb(255, 250, 255, 140)), (1.0, rgb(255, 255, 255, 0))], 0.0))
        p.restore()
        _stroke(p, path, rgb(255, 255, 255, 170), 0.7)
        return

    if style == 6:
        draw_aemeath_heart(p, path, b, tt, False)
    elif style == 7:
        draw_aemeath_heart(p, path, b, tt, True)
    elif style == 8:
        draw_aemeath_dual(p, path, b, tt)
    elif style == 9:
        draw_singularity_heart(p, path, b, tt)


# ----------------------------------------------------------------------
# 对外：主窗口 / 卡片预览
# ----------------------------------------------------------------------
def paint_sigil_heart(p: QPainter, style: int, cx: float, cy: float, scale: float, tt: float) -> QRectF:
    """按主窗口 C# 的方式绘制：HeartPath 以 (cx, cy) 为中心、缩放 scale，返回路径 bounds。"""
    tr = QTransform()
    tr.translate(cx, cy)
    tr.scale(scale, scale)
    tr.translate(-16.0, -16.0)
    path = tr.map(heart_path())
    b = path.boundingRect()
    if style != 0:
        draw_styled_heart(p, style, path, b, tt)
    else:
        # 默认棱角心：C# PaintMain 的默认画法（无样式时）
        dpul = 0.5 + 0.5 * math.sin(tt * 2.6)
        glow(p, b.x() + b.width() / 2, b.y() + b.height() / 2, b.width(), rgb(190, 212, 240), int(24 + 26 * dpul))
        _stroke(p, path, rgb(38, 190, 210, 235), 6.0)
        _stroke(p, path, rgb(80, 214, 228, 246), 3.2)
        _rect_grad_stroke(p, path, QRectF(b.x(), b.y(), b.width(), b.height()),
                          [(0.0, rgb(248, 251, 255)), (1.0, rgb(176, 202, 238))], 55.0, 1.5)
    return b


def paint_heart(
    p: QPainter, cx: float, cy: float, w: float, h: float, key: str, t: float, *,
    pulse: float = 1.0, col_a: QColor | None = None, col_b: QColor | None = None,
    image: QPixmap | None = None,
) -> None:
    """卡片 / 设置弹窗用：在 (cx, cy) 为中心、w×h 的框内画指定心脏（对应 DrawHeartMini）。"""
    k = (key or "").strip()
    name = k[7:] if k.startswith("preset:") else None
    if k and name is None:
        if image is not None and not image.isNull():
            p.save()
            tw, th = w * pulse, h * pulse
            sc = min(tw / max(1, image.width()), th / max(1, image.height()))
            dw, dh = image.width() * sc, image.height() * sc
            glow(p, cx, cy, max(dw, dh) * 0.62, rgb(168, 220, 255), 70)
            p.drawPixmap(QRectF(cx - dw / 2, cy - dh / 2, dw, dh), image, QRectF(image.rect()))
            p.restore()
            return
        name = "default"
    style = heart_style_id(k) if name is not None else 0
    box = QRectF(cx - w / 2.0, cy - h / 2.0, w, h)
    sc = min(box.width() / 32.0, box.height() / 32.0) * 0.88 * max(0.05, pulse)
    tr = QTransform()
    tr.translate(cx, cy)
    tr.scale(sc, sc)
    tr.translate(-16.0, -16.0)
    path = tr.map(heart_path())
    b = path.boundingRect()
    # DrawHeartMini 对 style 0 也走 DrawStyledHeart(0) 的默认风格
    draw_styled_heart(p, style, path, b, t)


def preset_label(key: str) -> str:
    if key == "preset:3d":
        return "3D 心脏"
    for k, label in HEART_PRESETS:
        if k == key:
            return label
    return "自定义图片" if key else HEART_PRESETS[0][1]