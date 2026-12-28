"""10 种全息装饰：逐行移植 C# V17 `DrawDecorGlyph`（主界面与设置卡片共用 `mini` 模式）。

序号与 background.ini 的 decor0~decor9 一致：
  0 扫描光带  1 雷达  2 悬浮几何  3 数据雨  4 星环轨道
  5 噪声脉冲  6 极光波纹  7 坐标刻度  8 粒子星尘  9 量子涟漪
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF

from .primitives import glow, inflate, lin_grad, rounded_path, with_alpha

DECOR_NAMES: tuple[str, ...] = (
    "扫描光带", "雷达", "悬浮几何", "数据雨", "星环轨道",
    "噪声脉冲", "极光波纹", "坐标刻度", "粒子星尘", "量子涟漪",
)


def _hash(n: float) -> float:
    v = math.sin(n * 12.9898 + 78.233) * 43758.5453
    return v - math.floor(v)


def _fade(c: QColor, k: float) -> QColor:
    k = max(0.0, min(1.0, float(k)))
    return QColor(c.red(), c.green(), c.blue(), int(round(c.alpha() * k)))


def _poly(pts) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in pts])


def _line(p: QPainter, x1, y1, x2, y2) -> None:
    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))


def draw_decor_glyph(p: QPainter, kind: int, r: QRectF, on: bool, tt: float, mini: bool = False) -> None:
    if r.width() <= 2.0 or r.height() <= 2.0:
        return
    w, h = r.width(), r.height()
    cx, cy = r.x() + w / 2.0, r.y() + h / 2.0
    k = (1.0 if mini else 0.58) if on else (0.34 if mini else 0.20)
    lw = 1.0 if mini else 1.2
    cyan = QColor(56, 232, 255, int(230 * k))
    pink = QColor(244, 114, 182, int(230 * k))
    violet = QColor(178, 132, 252, int(230 * k))
    ice = QColor(236, 250, 255, int(230 * k))

    p.save()
    clip = rounded_path(inflate(r, -0.5), 5.0 if mini else 7.0)
    p.setClipPath(clip, Qt.IntersectClip)
    kind = int(kind) % 10

    if kind == 0:
        bw = max(5.0, w * 0.24)
        ph = (tt * 0.44) % 1.0
        bx = r.x() - bw + ph * (w + bw * 2.0)
        br = QRectF(bx - bw, r.y() - 1.0, max(4.0, bw * 2.0), h + 2.0)
        p.fillRect(br, lin_grad(br, [
            (0.0, QColor(56, 232, 255, 0)), (0.45, QColor(140, 242, 255, int(96 * k))),
            (0.62, QColor(244, 114, 182, int(70 * k))), (1.0, QColor(244, 114, 182, 0)),
        ], 0.0))
        p.setPen(QPen(_fade(QColor(250, 255, 255, 220), k), 0.75))
        _line(p, bx, r.y(), bx, r.bottom())
        p.setPen(QPen(_fade(pink, k * 0.8), 0.7))
        _line(p, bx + bw * 0.55, r.y(), bx + bw * 0.55, r.bottom())

    elif kind == 1:
        rad = min(w, h) * 0.78
        rcx, rcy = r.right() - rad * 0.10, r.y() + rad * 0.10
        sweep = (tt * 88.0) % 360.0
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(56, 232, 255, int(46 * k)))
        p.drawPie(QRectF(rcx - rad, rcy - rad, rad * 2, rad * 2), int(-sweep * 16), int(-44 * 16))
        p.setBrush(Qt.NoBrush)
        for i in range(1, 4):
            rr = rad * i / 3.0
            p.setPen(QPen(cyan if i == 3 else _fade(cyan, 0.6), lw * 0.85))
            p.drawEllipse(QPointF(rcx, rcy), rr, rr)
        ang = tt * 1.5
        ex, ey = rcx + math.cos(ang) * rad, rcy + math.sin(ang) * rad
        p.setPen(QPen(_fade(QColor(150, 245, 255, 235), k), lw))
        _line(p, rcx, rcy, ex, ey)
        p.setPen(Qt.NoPen)
        p.setBrush(_fade(QColor(244, 254, 255, 255), k))
        p.drawEllipse(QPointF(ex, ey), 1.6, 1.6)
        p.drawEllipse(QPointF(rcx, rcy), 1.9, 1.9)
        p.setPen(QPen(_fade(QColor(150, 235, 255, 180), k * 0.8), 0.7))
        for a in range(0, 12, 3):
            aa = math.radians(a * 30.0) + tt * 0.25
            _line(p, rcx + math.cos(aa) * rad * 0.82, rcy + math.sin(aa) * rad * 0.82,
                  rcx + math.cos(aa) * rad, rcy + math.sin(aa) * rad)

    elif kind == 2:
        unit = min(w, h) * 0.17
        bob1 = math.sin(tt * 1.6) * h * 0.09
        bob2 = math.sin(tt * 1.9 + 1.1) * h * 0.09
        bob3 = math.sin(tt * 1.35 + 2.2) * h * 0.08
        dx, dy = r.x() + w * 0.20, cy + bob1
        dia = [(dx, dy - unit * 1.15), (dx + unit * 0.85, dy), (dx, dy + unit * 1.15), (dx - unit * 0.85, dy)]
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(56, 232, 255, int(44 * k)))
        p.drawPolygon(_poly(dia))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(cyan, lw))
        p.drawPolygon(_poly(dia))
        tx, ty = cx + w * 0.03, cy + bob2
        tri = [(tx, ty - unit), (tx + unit * 0.95, ty + unit * 0.8), (tx - unit * 0.95, ty + unit * 0.8)]
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(244, 114, 182, int(44 * k)))
        p.drawPolygon(_poly(tri))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(pink, lw))
        p.drawPolygon(_poly(tri))
        qx, qy = r.x() + w * 0.82, cy + bob3
        sq = QRectF(qx - unit * 0.55, qy - unit * 0.55, unit * 1.1, unit * 1.1)
        p.setPen(QPen(violet, lw))
        p.drawRect(sq)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(178, 132, 252, int(60 * k)))
        p.drawRect(sq)
        link = QPen(QColor(160, 224, 255, int(90 * k)), 0.7)
        link.setDashPattern([2.0, 2.5])
        p.setPen(link)
        _line(p, dx + unit, dy, tx - unit * 0.8, ty - unit * 0.2)
        _line(p, tx + unit * 0.8, ty, qx - unit * 0.7, qy)

    elif kind == 3:
        cols = 7 if mini else 12
        cw = w / cols
        for i in range(cols):
            x = r.x() + (i + 0.5) * cw
            sp = 0.34 + _hash(i + 3) * 0.38
            ph = (tt * sp + _hash(i + 11)) % 1.0
            head_y = r.y() - h * 0.12 + ph * (h * 1.30)
            trail = h * 0.30
            cc = QColor(56, 232, 255) if i % 3 == 0 else (QColor(178, 132, 252) if i % 3 == 1 else QColor(244, 114, 182))
            tw = max(1.2, cw * 0.26)
            tr = QRectF(x - max(0.6, cw * 0.13), head_y - trail, tw, trail)
            p.fillRect(tr, lin_grad(tr, [(0.0, QColor(cc.red(), cc.green(), cc.blue(), 0)),
                                          (1.0, QColor(cc.red(), cc.green(), cc.blue(), int(175 * k)))], 90.0))
            hs = max(1.2, cw * 0.3)
            p.fillRect(QRectF(x - hs / 2, head_y - hs, hs, hs + 0.8), QColor(240, 253, 255, int(225 * k)))

    elif kind == 4:
        for ring in range(2):
            rx = w * (0.40 if ring == 0 else 0.34)
            ry = h * (0.20 if ring == 0 else 0.30)
            rot = -20.0 if ring == 0 else 24.0
            p.save()
            p.translate(cx, cy)
            p.rotate(rot)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(cyan if ring == 0 else pink, lw))
            p.drawEllipse(QPointF(0, 0), rx, ry)
            ang = tt * (1.7 if ring == 0 else -1.25) + ring * 2.0
            px, py = math.cos(ang) * rx, math.sin(ang) * ry
            glow(p, px, py, max(4.0, h * 0.18), QColor(56, 232, 255) if ring == 0 else QColor(244, 114, 182), int(130 * k))
            osz = 2.4 if mini else 3.2
            p.setPen(Qt.NoPen)
            p.setBrush(_fade(QColor(248, 254, 255, 255), k))
            p.drawEllipse(QPointF(px, py), osz / 2, osz / 2)
            p.restore()
        st = 0.5 + 0.5 * math.sin(tt * 3.1)
        p.setPen(QPen(_fade(QColor(255, 250, 255, 230), k), 0.85))
        sr = (2.2 if mini else 3.0) + st * 2.0
        _line(p, cx - sr, cy, cx + sr, cy)
        _line(p, cx, cy - sr, cx, cy + sr)

    elif kind == 5:
        frame = int(math.floor(tt * 9.0))
        for j in range(3):
            by = r.y() + h * (0.25 + 0.25 * j) + (_hash(frame * 7 + j) - 0.5) * h * 0.12
            jitter = (_hash(frame * 3 + j + 9) - 0.5) * w * 0.2
            p.setPen(QPen(QColor(56, 232, 255, int(82 * k)), lw * 0.8))
            _line(p, r.x() + w * 0.06, by, r.right() - w * 0.06, by)
            if _hash(frame + j * 5) > 0.22:
                bw2 = w * (0.10 + 0.22 * _hash(frame + j * 13))
                bx2 = r.x() + w * 0.10 + _hash(frame * 5 + j) * w * 0.52 + jitter
                if bx2 + bw2 > r.right() - 2:
                    bw2 = max(2.0, r.right() - 2 - bx2)
                p.fillRect(QRectF(bx2, by - max(0.7, lw * 0.7), bw2, max(1.4, lw * 1.4)),
                           QColor(56, 232, 255, int(175 * k)) if j % 2 == 0 else QColor(244, 114, 182, int(175 * k)))
        if _hash(frame * 17) > 0.45:
            p.fillRect(QRectF(r.x() + w * 0.15 + _hash(frame * 2) * w * 0.6, r.y() + h * 0.18,
                              max(1.5, w * 0.04), max(1.2, h * 0.07)), QColor(236, 250, 255, int(140 * k)))

    elif kind == 6:
        for layer in range(3):
            base_y = r.y() + h * (0.32 + 0.17 * layer)
            amp = h * 0.11
            lc = QColor(56, 232, 255) if layer == 0 else (QColor(178, 132, 252) if layer == 1 else QColor(244, 114, 182))
            p.setPen(QPen(QColor(lc.red(), lc.green(), lc.blue(), int((150 + layer * 18) * k)), lw * 1.05))
            segs = 14 if mini else 24
            prev = None
            for j in range(segs + 1):
                x = r.x() + w * j / segs
                y = base_y + math.sin(j * 0.52 + tt * (1.4 + layer * 0.42) + layer * 1.7) * amp
                if prev is not None:
                    _line(p, prev[0], prev[1], x, y)
                prev = (x, y)

    elif kind == 7:
        ticks = 14 if mini else 22
        p.setPen(QPen(QColor(120, 220, 255, int(145 * k)), 0.8))
        for i in range(ticks + 1):
            x = r.x() + 4.0 + (w - 8.0) * i / ticks
            tl = min(8.0, h * 0.26) if i % 5 == 0 else min(3.6, h * 0.13)
            _line(p, x, r.y() + 1.5, x, r.y() + 1.5 + tl)
            _line(p, x, r.bottom() - 1.5, x, r.bottom() - 1.5 - tl)
        px = r.x() + 4.0 + ((tt * 0.24) % 1.0) * (w - 8.0)
        p.setPen(QPen(_fade(QColor(150, 240, 255, 120), k), 0.75))
        _line(p, r.x() + 3.0, cy, r.right() - 3.0, cy)
        p.setPen(QPen(_fade(QColor(236, 252, 255, 235), k), 1.05))
        _line(p, px, r.y() + 2.0, px, r.bottom() - 2.0)
        ds = 3.2 if mini else 4.4
        p.setPen(Qt.NoPen)
        p.setBrush(_fade(QColor(248, 254, 255, 245), k))
        p.drawPolygon(_poly([(px, cy - ds), (px + ds, cy), (px, cy + ds), (px - ds, cy)]))
        p.setBrush(_fade(QColor(244, 114, 182, 200), k))
        p.drawEllipse(QPointF(r.right() - 9.8, r.y() + 6.2), 1.2, 1.2)

    elif kind == 8:
        pn = 14 if mini else 22
        p.setPen(Qt.NoPen)
        for i in range(pn):
            bx = r.x() + _hash(i * 3 + 1) * w + math.sin(tt * 0.5 + i * 0.8) * (3.0 if mini else 5.0)
            by = r.bottom() - ((_hash(i * 7 + 2) * h + tt * (3.5 + _hash(i + 9) * 8.0)) % h)
            tw = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(tt * (2.2 + _hash(i + 4) * 2.4) + i * 1.1))
            sz = (1.1 if mini else 1.5) + _hash(i + 13) * (1.0 if mini else 1.5)
            sc = QColor(244, 114, 182) if i % 3 == 0 else (QColor(56, 232, 255) if i % 3 == 1 else QColor(236, 250, 255))
            p.setBrush(QColor(sc.red(), sc.green(), sc.blue(), int(tw * 230 * k)))
            p.drawEllipse(QPointF(bx, by), sz / 2, sz / 2)
            if i % 5 == 0 and tw > 0.62:
                p.setPen(QPen(QColor(236, 250, 255, int(tw * 180 * k)), 0.65))
                _line(p, bx - sz * 1.5, by, bx + sz * 1.5, by)
                _line(p, bx, by - sz * 1.5, bx, by + sz * 1.5)

    else:  # 9 量子涟漪
        p.setBrush(Qt.NoBrush)
        for ring in range(3):
            ph = (tt * 0.55 + ring / 3.0) % 1.0
            rx, ry = w * (0.07 + ph * 0.46), h * (0.07 + ph * 0.46)
            a2 = int((1 - ph) * (1 - ph) * 205 * k)
            p.setPen(QPen(QColor(56 if ring % 2 == 0 else 244, 232 if ring % 2 == 0 else 114,
                                 255 if ring % 2 == 0 else 182, a2), lw))
            p.drawEllipse(QPointF(cx, cy), rx, ry)
        cp = 0.5 + 0.5 * math.sin(tt * 4.2)
        glow(p, cx, cy, max(5.0, h * 0.22), QColor(220, 255, 255, 120), int((70 + 70 * cp) * k))
        cs = (2.4 if mini else 3.4) + cp * 1.4
        p.setPen(Qt.NoPen)
        p.setBrush(_fade(QColor(240, 252, 255, 240), k))
        p.drawEllipse(QPointF(cx, cy), cs / 2, cs / 2)
    p.restore()


def paint_decor(p: QPainter, rect: QRectF, on_list, t: float, accent: QColor | None = None,
                beat: float = 0.0) -> None:
    """兼容旧调用：按开关数组绘制全部装饰（主界面使用 PaintSpark 内逐项调用）。"""
    for dk in range(10):
        on = True if on_list is None or dk >= len(on_list) else bool(on_list[dk])
        if on:
            draw_decor_glyph(p, dk, rect, True, t, False)