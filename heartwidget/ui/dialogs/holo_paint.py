"""设置弹窗 / 调色器 / 预设管理等全息面板的可复用绘制件（移植 C# `DrawFrame`/`DrawHoloTitle`/`DrawChamferGlass` 等）。"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFontMetricsF, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from ...config.settings import BgCfg
from ...config.presets import BG_STYLE_NAMES, FONT_STYLE_NAMES
from ..painters.curve_panel import draw_wave_line, wave_preview_points
from ..painters.decor import DECOR_NAMES, draw_decor_glyph
from ..painters.heart import paint_heart
from ..painters.header import paint_holo_close_x
from ..painters.primitives import (
    brighten, chamfer_path, draw_text, fill_rect, glow, holo_stops, inflate, lin_grad,
    make_text_font, norm_text_path, paint_close, rgb, rounded_path, translate_path,
)

CW, CH = 620.0, 860.0
_TITLE_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_SEC_FAM = ["DengXian", "等线", "Microsoft YaHei UI"]
_BTN_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_BG_STYLE_NAMES = BG_STYLE_NAMES
_FONT_NAMES = FONT_STYLE_NAMES
_TIER_COLORS = (rgb(56, 168, 255), rgb(56, 232, 160), rgb(255, 214, 64), rgb(255, 144, 48), rgb(255, 64, 96))


_BACKDROP_CACHE: dict[tuple[int, int], QPixmap] = {}


def build_backdrop(w: int = 620, h: int = 860) -> QPixmap:
    cached = _BACKDROP_CACHE.get((w, h))
    if cached is not None:
        return QPixmap(cached)
    pix = QPixmap(w, h)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    r = QRectF(0, 0, CW, CH)
    p.scale(w / CW, h / CH)
    fill_rect(p, r, lin_grad(r, [(0.0, rgb(13, 19, 40)), (0.42, rgb(19, 30, 62)),
                                  (0.74, rgb(36, 24, 72)), (1.0, rgb(15, 16, 44))], 35.0))
    glow(p, -16, -24, 200, rgb(34, 211, 238), 68)
    glow(p, CW + 8, CH * 0.16, 180, rgb(168, 85, 247), 58)
    glow(p, CW * 0.72, CH + 24, 160, rgb(236, 72, 153), 46)
    # 超空间网格
    p.save()
    p.setPen(QPen(rgb(120, 200, 255, 9), 0.7))
    gx = 20.0
    while gx < CW:
        p.drawLine(QPointF(gx, 0), QPointF(gx, CH))
        gx += 34.0
    gy = 18.0
    while gy < CH:
        p.drawLine(QPointF(0, gy), QPointF(CW, gy))
        gy += 34.0
    p.setPen(QPen(rgb(150, 210, 255, 14), 0.8))
    for k in range(-4, 10):
        p.drawLine(QPointF(k * 90.0, 0), QPointF(k * 90.0 + 240.0, CH))
    p.restore()
    # 斜向高光
    fill_rect(p, r, lin_grad(QRectF(-CW * 0.25, -60, CW * 1.5, CH * 1.9), [
        (0.0, rgb(120, 220, 255, 0)), (0.46, rgb(150, 225, 255, 20)), (1.0, rgb(200, 160, 255, 0)),
    ], 68.0))
    p.save()
    p.setPen(QPen(rgb(255, 255, 255, 7), 1.0))
    y = 0.5
    while y < CH:
        p.drawLine(QPointF(0, y), QPointF(CW, y))
        y += 3.0
    p.restore()
    p.end()
    if len(_BACKDROP_CACHE) >= 6:
        _BACKDROP_CACHE.clear()
    _BACKDROP_CACHE[(w, h)] = pix
    return pix


def draw_holo_frame(p: QPainter, t: float = 0.0) -> None:
    rect = QRectF(8, 8, CW - 16, CH - 16)
    path = chamfer_path(rect, 16.0)
    p.save()
    p.setBrush(Qt.NoBrush)
    pen = QPen(rgb(56, 232, 255, 34), 6.0)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.drawPath(path)
    g = lin_grad(rect, [(0.0, rgb(54, 66, 96)), (0.25, rgb(150, 172, 208)), (0.48, rgb(214, 228, 248)),
                         (0.75, rgb(88, 106, 142)), (1.0, rgb(172, 192, 224))], 55.0)
    pen2 = QPen(QBrush(g), 5.0)
    pen2.setJoinStyle(Qt.MiterJoin)
    p.setPen(pen2)
    p.drawPath(path)

    r2 = inflate(rect, -3.2)
    p.setPen(QPen(rgb(2, 4, 10, 170), 1.6))
    p.drawPath(chamfer_path(r2, 13.0))

    r3 = inflate(rect, -5.2)
    p.setPen(QPen(lin_grad(r3, [(0.0, rgb(34, 211, 238, 180)), (1.0, rgb(168, 85, 247, 180))], 30.0), 1.0))
    p.drawPath(chamfer_path(r3, 11.0))

    p.setPen(QPen(rgb(56, 232, 255, 210), 1.6))
    x0, y0, x1, y1 = rect.x(), rect.y(), rect.right(), rect.bottom()
    p.drawLine(QPointF(x0, y0 + 16), QPointF(x0 + 16, y0))
    p.drawLine(QPointF(x1 - 16, y0), QPointF(x1, y0 + 16))
    p.drawLine(QPointF(x1, y1 - 16), QPointF(x1 - 16, y1))
    p.drawLine(QPointF(x0 + 16, y1), QPointF(x0, y1 - 16))

    p.setPen(QPen(rgb(120, 215, 255, 90), 1.0))
    tx = x0 + 16 + 8
    idx = 0
    while tx <= x1 - 16 - 8:
        tl = 4.0 if idx % 5 == 0 else 2.0
        p.drawLine(QPointF(tx, 13.5), QPointF(tx, 13.5 + tl))
        p.drawLine(QPointF(tx, CH - 13.5 - tl), QPointF(tx, CH - 13.5))
        tx += 10.0
        idx += 1

    n6 = math.sin(t * 1.3) * 1.2
    p.setPen(QPen(rgb(56, 232, 255, 120), 1.0))
    p.drawPolygon(QPolygonF([QPointF(282, 22 + n6), QPointF(285, 25 + n6), QPointF(282, 28 + n6), QPointF(279, 25 + n6)]))
    p.setPen(QPen(rgb(244, 114, 182, 115), 1.0))
    p.drawEllipse(QPointF(22.0, CH - 36 + n6), 2.3, 2.3)
    cx, cy = 176.0, CH - 14 + n6
    p.drawLine(QPointF(cx - 2.4, cy), QPointF(cx + 2.4, cy))
    p.drawLine(QPointF(cx, cy - 2.4), QPointF(cx, cy + 2.4))
    p.setPen(QPen(rgb(120, 215, 255, 110), 1.0))
    cxx, cyy = CW - 30, 25 - n6
    p.drawLine(QPointF(cxx - 2.4, cyy), QPointF(cxx + 2.4, cyy))
    p.drawLine(QPointF(cxx, cyy - 2.4), QPointF(cxx, cyy + 2.4))
    p.drawEllipse(QPointF(CW - 44.2, CH - 54.2 - n6), 1.8, 1.8)
    p.restore()


def draw_holo_title(p: QPainter, text: str, x: float, y: float, em: float = 21.0, glow_a: int = 66) -> None:
    path = norm_text_path(text, em, families=_TITLE_FAM, bold=True)
    path = translate_path(path, x, y)
    p.save()
    p.setBrush(Qt.NoBrush)
    pen = QPen(rgb(56, 232, 255, glow_a), 3.2)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.drawPath(path)
    b = path.boundingRect()
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(lin_grad(b, holo_stops(), 0.0)))
    p.drawPath(path)
    p.restore()


def draw_section_title(p: QPainter, text: str, x: float, y: float, t: float, fx: int = 0) -> None:
    bar = QRectF(x, y + 2, 3.2, 13)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(lin_grad(bar, [(0.0, rgb(56, 232, 255)), (1.0, rgb(244, 114, 182))], 90.0))
    p.drawPath(rounded_path(bar, 1.5))
    p.restore()
    path = norm_text_path(text, 14.0, families=_SEC_FAM)
    path = translate_path(path, x + 8.0, y)
    b = path.boundingRect()
    p.save()
    if fx == 0:
        p.setBrush(Qt.NoBrush)
        pen = QPen(rgb(56, 232, 255, 42), 3.2)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(lin_grad(inflate(b, 2, 0), [(0.0, rgb(244, 250, 255)), (1.0, rgb(170, 236, 252))], 0.0)))
        p.drawPath(path)
    else:
        p.setBrush(Qt.NoBrush)
        pen = QPen(rgb(56, 232, 255, 46), 4.2)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(lin_grad(b, [(0.0, rgb(238, 252, 255)), (0.32, rgb(130, 238, 255)),
                                       (0.66, rgb(188, 144, 255)), (1.0, rgb(255, 140, 224))], 0.0)))
        p.drawPath(path)
        p.setClipPath(path, Qt.IntersectClip)
        span = max(1.0, b.width()) + 36.0
        for k in range(2):
            px = b.x() - 18.0 + ((t * (98.0 + k * 26.0) + k * span * 0.5) % span)
            sr = QRectF(px - 10.0, b.y() - 2.0, 20.0, b.height() + 4.0)
            p.fillRect(sr, lin_grad(sr, [(0.0, rgb(255, 255, 255, 0)), (0.45, rgb(236, 252, 255, 185 if k == 0 else 90)),
                                          (1.0, rgb(255, 255, 255, 0))], 0.0))
    p.restore()


def section_title_size(text: str) -> tuple[float, float]:
    b = norm_text_path(text, 14.0, families=_SEC_FAM).boundingRect()
    return b.width(), b.height()


def draw_fold_button(p: QPainter, r: QRectF, folded: bool, hot: bool = False) -> None:
    if hot:
        hp = rounded_path(r, 4.0)
        p.save()
        p.setPen(QPen(rgb(150, 230, 255, 195), 1.0))
        p.setBrush(rgb(56, 232, 255, 70))
        p.drawPath(hp)
        p.restore()
    cx, cy = r.center().x(), r.center().y()
    pts = ([(cx - 2.2, cy - 3.7), (cx + 1.9, cy), (cx - 2.2, cy + 3.7)] if folded
           else [(cx - 3.8, cy - 2.1), (cx, cy + 1.9), (cx + 3.8, cy - 2.1)])
    p.save()
    pen = QPen(rgb(246, 252, 255) if hot else rgb(150, 232, 255, 224), 1.7)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    path = QPainterPath()
    path.moveTo(pts[0][0], pts[0][1])
    for x, y in pts[1:]:
        path.lineTo(x, y)
    p.drawPath(path)
    p.restore()


def draw_logic_icon(p: QPainter, r: QRectF, hot: bool = False) -> None:
    cx, cy = r.center().x(), r.center().y()
    p.save()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(rgb(236, 250, 255) if hot else rgb(160, 214, 248, 200), 1.4))
    p.drawEllipse(QPointF(cx, cy), 5.4, 5.4)
    for i in range(6):
        a = i * math.pi / 3.0
        p.drawLine(QPointF(cx + math.cos(a) * 6.6, cy + math.sin(a) * 6.6),
                   QPointF(cx + math.cos(a) * 8.8, cy + math.sin(a) * 8.8))
    p.drawEllipse(QPointF(cx, cy), 2.0, 2.0)
    p.restore()


def _light_icon_disc(p: QPainter, r: QRectF, hot: bool, active: bool = False) -> None:
    if not (hot or active):
        return
    disc = r.adjusted(1.5, 1.5, -1.5, -1.5)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(255, 255, 255, 14) if hot else rgb(56, 232, 255, 16))
    p.drawEllipse(disc)
    if active:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgb(120, 220, 255, 44), 0.8))
        p.drawEllipse(disc)
    p.restore()


def draw_settings_button(p: QPainter, r: QRectF, hot: bool = False,
                         active: bool = False) -> None:
    """极简线性「设置」齿轮按钮：无实心圆底框，悬停/激活只留极淡雾圈。"""
    _light_icon_disc(p, r, hot, active)
    draw_logic_icon(p, r, hot=bool(hot or active))


def draw_book_button(p: QPainter, r: QRectF, hot: bool = False,
                     active: bool = False) -> None:
    """极简线性「说明书」书本按钮：与设置齿轮一致的通透线性图标。"""
    _light_icon_disc(p, r, hot, active)
    lit = bool(hot or active)
    cx, cy = r.center().x(), r.center().y()
    p.save()
    pen = QPen(rgb(242, 250, 255, 238) if lit else rgb(176, 210, 236, 200), 1.25)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(rgb(120, 220, 255, 18) if lit else Qt.NoBrush)
    left = QPainterPath()
    left.moveTo(cx - 0.8, cy - 4.6)
    left.cubicTo(cx - 3.2, cy - 6.3, cx - 6.2, cy - 6.3, cx - 8.2, cy - 5.2)
    left.lineTo(cx - 8.2, cy + 4.8)
    left.cubicTo(cx - 6.2, cy + 3.7, cx - 3.2, cy + 3.9, cx - 0.8, cy + 5.7)
    right = QPainterPath()
    right.moveTo(cx + 0.8, cy - 4.6)
    right.cubicTo(cx + 3.2, cy - 6.3, cx + 6.2, cy - 6.3, cx + 8.2, cy - 5.2)
    right.lineTo(cx + 8.2, cy + 4.8)
    right.cubicTo(cx + 6.2, cy + 3.7, cx + 3.2, cy + 3.9, cx + 0.8, cy + 5.7)
    p.drawPath(left)
    p.drawPath(right)
    p.drawLine(QPointF(cx, cy - 4.4), QPointF(cx, cy + 5.8))
    p.setPen(QPen(rgb(180, 226, 250, 140), 0.9))
    p.drawLine(QPointF(cx - 6.2, cy - 2.6), QPointF(cx - 2.4, cy - 3.1))
    p.drawLine(QPointF(cx - 6.2, cy + 0.4), QPointF(cx - 2.4, cy - 0.1))
    p.drawLine(QPointF(cx + 2.4, cy - 3.1), QPointF(cx + 6.2, cy - 2.6))
    p.drawLine(QPointF(cx + 2.4, cy - 0.1), QPointF(cx + 6.2, cy + 0.4))
    p.restore()


def draw_round_close_button(p: QPainter, r: QRectF, hot: bool = False) -> None:
    """全息关闭键：四段式空心 × + 悬停淡雾圆。"""
    c = r.center()
    paint_holo_close_x(p, c.x(), c.y(), hot=hot, scale=1.0)


def draw_chamfer_glass(p: QPainter, r: QRectF, ch: float = 8.0, fill_a: int = 34,
                       border: QColor | None = None, border_w: float = 1.0, glow_on: bool = False) -> None:
    border = border or rgb(120, 190, 240, 110)
    path = chamfer_path(r, ch)
    p.save()
    if glow_on:
        pen = QPen(rgb(border.red(), border.green(), border.blue(), 60), border_w + 3.2)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(8, 14, 32, fill_a))
    p.drawPath(path)
    p.setPen(QPen(border, border_w))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()


def draw_chip(p: QPainter, r: QRectF, text: str, active: bool, hot: bool = False) -> None:
    path = chamfer_path(r, 7.0)
    p.save()
    if active:
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(24, 48, 92, 58))
        p.drawPath(path)
        pen = QPen(QBrush(lin_grad(r, [(0.0, rgb(56, 232, 255)), (1.0, rgb(244, 114, 182))], 0.0)), 1.7)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(255, 255, 255, 30 if hot else 16))
        p.drawPath(path)
        p.setPen(QPen(rgb(150, 190, 240, 140 if hot else 70), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    cx, cy = r.x() + 13.0, r.center().y()
    dia = QPolygonF([QPointF(cx, cy - 3.4), QPointF(cx + 3.4, cy), QPointF(cx, cy + 3.4), QPointF(cx - 3.4, cy)])
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(125, 249, 255, 255) if active else rgb(120, 140, 170, 120))
    p.drawPolygon(dia)
    if active:
        draw_text(p, QRectF(r.x() + 11.0, r.y() + 0.6, r.width() - 12.0, r.height()), text, 12.0,
                  rgb(56, 232, 255, 70), bold=True, families=_BTN_FAM, align=Qt.AlignCenter)
    draw_text(p, QRectF(r.x() + 12.0, r.y(), r.width() - 12.0, r.height()), text, 12.0,
              rgb(236, 248, 255) if active else rgb(142, 156, 182), bold=True, families=_BTN_FAM,
              align=Qt.AlignCenter)
    p.restore()


def draw_swatch(p: QPainter, r: QRectF, col: QColor, cap: str, enabled: bool = True, hot: bool = False,
                show_pill: bool = True, hash_prefix: bool = False) -> None:
    """原版 DrawSwatch：深色切角玻璃卡 + 左下名称 + 右上 HEX + 右下色条。"""
    path = chamfer_path(r, 9.0)
    p.save()
    if hot and enabled:
        pen = QPen(rgb(56, 232, 255, 70), 4.0)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(8, 14, 34, 172))
    p.drawPath(path)
    # 底部极淡的主题色反光
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    p.fillRect(QRectF(r.x(), r.bottom() - 16.0, r.width(), 16.0),
               lin_grad(QRectF(r.x(), r.bottom() - 16.0, r.width(), 16.0),
                        [(0.0, rgb(col.red(), col.green(), col.blue(), 0)),
                         (1.0, rgb(col.red(), col.green(), col.blue(), 44))], 90.0))
    p.restore()
    p.setPen(QPen(QBrush(lin_grad(r, [(0.0, rgb(70, 84, 116)), (1.0, rgb(206, 222, 246))], 60.0)), 2.2))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    if not enabled:
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(6, 8, 20, 120))
        p.drawPath(path)
    cap_col = rgb(228, 240, 255) if enabled else rgb(120, 134, 158)
    hex_col = rgb(190, 214, 244) if enabled else rgb(110, 124, 150)
    draw_text(p, QPointF(r.x() + 10.0, r.bottom() - 12.0), cap, 12.0, cap_col, bold=True, families=_BTN_FAM)
    hexs = f"{col.red():02X}{col.green():02X}{col.blue():02X}"
    if hash_prefix:
        hexs = "#" + hexs
    draw_text(p, QRectF(r.x(), r.y() + 7.0, r.width() - 10.0, 15.0), hexs, 10.0, hex_col,
              families=_BTN_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
    if show_pill:
        pr = QRectF(r.right() - 58.0, r.bottom() - 24.0, 48.0, 14.0)
        p.setPen(Qt.NoPen)
        p.setBrush(col if enabled else col.darker(180))
        p.drawPath(rounded_path(pr, 7.0))
        p.setBrush(lin_grad(pr, [(0.0, rgb(255, 255, 255, 120)), (1.0, rgb(255, 255, 255, 0))], 90.0))
        p.drawPath(rounded_path(pr, 7.0))
    p.restore()


def draw_holo_button(p: QPainter, r: QRectF, text: str, primary: bool = False, hot: bool = False) -> None:
    path = chamfer_path(r, 8.0)
    p.save()
    if primary:
        pen = QPen(rgb(90, 220, 255, 100 if hot else 62), 4.0)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        if hot:
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(140, 232, 255, 255))
            p.drawPath(path)
            p.setBrush(lin_grad(r, [(0.0, rgb(110, 240, 255)), (1.0, rgb(255, 150, 205))], 0.0))
            p.drawPath(path)
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(lin_grad(r, [(0.0, rgb(56, 232, 255)), (1.0, rgb(244, 114, 182))], 0.0))
            p.drawPath(path)
        p.setPen(QPen(rgb(230, 248, 255, 200), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        draw_text(p, r, text, 12.0, rgb(10, 16, 34), bold=True, families=_BTN_FAM, align=Qt.AlignCenter)
    else:
        if hot:
            pen = QPen(rgb(56, 232, 255, 64), 4.0)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(40, 64, 110, 40 if hot else 22))
        p.drawPath(path)
        p.setPen(QPen(lin_grad(r, [(0.0, rgb(140, 168, 210, 130 if hot else 80)),
                                    (1.0, rgb(96, 116, 160, 190 if hot else 120))], 55.0), 1.3))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        draw_text(p, r, text, 12.0, rgb(240, 248, 255) if hot else rgb(196, 210, 234), bold=True,
                  families=_BTN_FAM, align=Qt.AlignCenter)
    p.restore()


def draw_toggle_row(p: QPainter, r: QRectF, title: str, sub: str, on: bool, hot: bool, t: float,
                    accent: QColor | None = None) -> None:
    path = chamfer_path(r, 7.0)
    p.save()
    if on:
        pen = QPen(rgb(56, 232, 255, 56), 4.2)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(12, 24, 54, 44) if on else rgb(8, 14, 30, 22))
    p.drawPath(path)
    if on:
        stops = holo_stops()
        shift = (t * 0.08) % 1.0
        rotated = [((pos - shift) % 1.0, col) for pos, col in stops]
        rotated.sort(key=lambda x: x[0])
        p.setPen(QPen(QBrush(lin_grad(r, rotated, 20.0)), 1.35))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        side = QRectF(r.x() + 1.2, r.y() + 5.0, 2.6, r.height() - 10.0)
        p.setPen(Qt.NoPen)
        p.setBrush(lin_grad(side, [(0.0, rgb(56, 232, 255, 236)), (1.0, rgb(244, 114, 182, 236))], 90.0))
        p.drawPath(rounded_path(side, 1.3))
    else:
        p.setPen(QPen(rgb(140, 170, 220, 78), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    p.restore()
    draw_text(p, QRectF(r.x() + 14.0, r.y() + 3.0, r.width() - 66.0, 18.0), title, 12.0,
              rgb(244, 250, 255) if on else rgb(160, 178, 204), bold=True, families=_BTN_FAM)
    draw_text(p, QRectF(r.x() + 14.0, r.y() + 20.0, r.width() - 66.0, 16.0), sub, 10.0,
              rgb(150, 196, 226) if on else rgb(116, 138, 168), families=_BTN_FAM, elide=True)
    sw = QRectF(r.right() - 48.0, r.y() + (r.height() - 15.0) / 2.0, 34.0, 15.0)
    swp = rounded_path(sw, 7.5)
    p.save()
    if on:
        p.setPen(QPen(rgb(120, 220, 255, 64), 3.2))
        p.setBrush(Qt.NoBrush)
        p.drawPath(swp)
        p.setPen(Qt.NoPen)
        p.setBrush(lin_grad(sw, [(0.0, rgb(56, 232, 255)), (0.35, rgb(129, 140, 248)),
                                  (0.68, rgb(192, 132, 252)), (1.0, rgb(244, 114, 182))], 0.0))
        p.drawPath(swp)
        p.setPen(QPen(rgb(255, 255, 255, 130), 0.8))
        p.setBrush(Qt.NoBrush)
        p.drawPath(swp)
    else:
        p.setPen(QPen(rgb(130, 160, 210, 104), 0.9))
        p.setBrush(rgb(12, 20, 40, 74))
        p.drawPath(swp)
    p.restore()
    tx = (sw.right() - 8.0) if on else (sw.x() + 8.0)
    ty = sw.center().y()
    if on:
        glow(p, tx, ty, 9.0, rgb(236, 255, 255), 96)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(255, 255, 255) if on else rgb(176, 192, 216))
    p.drawEllipse(QPointF(tx, ty), 5.0, 5.0)
    if on:
        p.setPen(QPen(rgb(255, 160, 230, 220), 0.8))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(tx, ty), 5.0, 5.0)
    p.restore()
    if hot:
        p.save()
        p.setPen(QPen(rgb(56, 232, 255, 76), 3.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(chamfer_path(r, 7.0))
        p.restore()


def draw_heart_card(p: QPainter, r: QRectF, key: str, label: str, selected: bool, hot: bool, t: float) -> None:
    path = chamfer_path(r, 8.0)
    p.save()
    if selected:
        p.setPen(QPen(rgb(56, 232, 255, 56), 4.2))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(16, 26, 56, 155) if selected else rgb(10, 16, 38, 95))
    p.drawPath(path)
    p.setPen(QPen(QBrush(lin_grad(r, [(0.0, rgb(125, 249, 255)), (1.0, rgb(244, 114, 182))], 0.0)), 1.6)
              if selected else QPen(rgb(140, 175, 220, 125 if hot else 58), 0.9))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()
    paint_heart(p, r.center().x(), r.y() + r.height() * 0.42, r.width() * 0.42, r.height() * 0.42,
                key, t, pulse=1.0)
    draw_text(p, QRectF(r.x(), r.bottom() - 22.0, r.width(), 18.0), label, 10.0,
              rgb(244, 250, 255) if selected else rgb(160, 184, 214), bold=selected,
              families=_BTN_FAM, align=Qt.AlignCenter)


def draw_decor_card(p: QPainter, r: QRectF, idx: int, on: bool, hot: bool, t: float) -> None:
    path = chamfer_path(r, 8.0)
    p.save()
    if on or hot:
        pen = QPen(rgb(56, 232, 255, 62 if on else 30), 4.0)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(8, 18, 44, 52) if on else rgb(8, 14, 30, 24))
    p.drawPath(path)
    if on:
        p.setPen(QPen(QBrush(lin_grad(r, holo_stops(), 18.0 + idx * 13.0)), 1.55))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    else:
        p.setPen(QPen(rgb(140, 170, 214, 140 if hot else 72), 0.9))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    p.restore()
    icon_r = QRectF(r.x() + 8.0, r.y() + 8.0, r.width() - 16.0, r.height() - 34.0)
    ip = rounded_path(icon_r, 5.0)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(4, 10, 26, 46 if on else 22))
    p.drawPath(ip)
    p.setClipPath(ip, Qt.IntersectClip)
    draw_decor_glyph(p, idx, icon_r, on, t, True)
    p.restore()
    pill = QRectF(r.right() - 21.0, r.y() + 5.0, 15.0, 6.0)
    p.save()
    p.setPen(Qt.NoPen)
    if on:
        p.setBrush(lin_grad(pill, holo_stops(), 0.0))
    else:
        p.setBrush(rgb(20, 30, 52, 90))
    p.drawPath(rounded_path(pill, 3.0))
    p.restore()
    draw_text(p, QRectF(r.x(), r.bottom() - 24.0, r.width(), 18.0), DECOR_NAMES[idx], 10.0,
              rgb(240, 250, 255) if on else rgb(138, 160, 190), families=_BTN_FAM, align=Qt.AlignCenter)
    if hot:
        p.save()
        p.setPen(QPen(rgb(226, 246, 255, 160), 1.1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(chamfer_path(inflate(r, 1.5), 9.0))
        p.restore()


def draw_wave_card(p: QPainter, r: QRectF, idx: int, selected: bool, t: float) -> None:
    path = chamfer_path(r, 8.0)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(14, 30, 62, 190) if selected else rgb(8, 14, 32, 120))
    p.drawPath(path)
    p.setPen(QPen(QBrush(lin_grad(r, [(0.0, rgb(125, 249, 255)), (1.0, rgb(244, 114, 182))], 0.0)), 1.5)
              if selected else QPen(rgb(140, 170, 214, 78), 0.9))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()
    area = QRectF(r.x() + 6.0, r.y() + 8.0, r.width() - 12.0, r.height() - 28.0)
    pts = wave_preview_points(area, 34, t)
    draw_wave_line(p, area, pts, idx, t, True)
    draw_text(p, QRectF(r.x(), r.bottom() - 20.0, r.width(), 16.0), f"波形 {idx + 1}", 10.0,
              rgb(238, 248, 255) if selected else rgb(140, 162, 192), families=_BTN_FAM, align=Qt.AlignCenter)


def draw_style_card(p: QPainter, r: QRectF, idx: int, selected: bool, preview: QPixmap | None, t: float) -> None:
    """背景材质卡（C# DrawBgStyleCard：上部 94×39 真实底色预览 + 底部名称条）。"""
    path = chamfer_path(r, 8.0)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(10, 16, 34, 178))
    p.drawPath(path)
    if preview is not None and not preview.isNull():
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        pr = QRectF(r.x() + 5.0, r.y() + 5.0, r.width() - 10.0, r.height() - 24.0)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawPixmap(pr, preview, QRectF(preview.rect()))
        p.restore()
    # 名称底条
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(6, 10, 24, 150))
    p.drawRect(QRectF(r.x(), r.bottom() - 20.0, r.width(), 20.0))
    p.restore()
    if selected:
        p.setPen(QPen(rgb(56, 232, 255, 58), 3.6))
        p.setBrush(Qt.NoBrush)
        p.drawPath(chamfer_path(inflate(r, 1.5), 9.0))
    p.setPen(QPen(QBrush(lin_grad(r, [(0.0, rgb(125, 249, 255)), (1.0, rgb(244, 114, 182))], 0.0)), 1.6)
              if selected else QPen(rgb(140, 175, 220, 110), 0.9))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()
    draw_text(p, QRectF(r.x(), r.bottom() - 20.0, r.width(), 18.0), _BG_STYLE_NAMES[idx], 9.6,
              rgb(244, 250, 255) if selected else rgb(170, 194, 224), bold=selected,
              families=_BTN_FAM, align=Qt.AlignCenter)


def draw_tier_card(p: QPainter, r: QRectF, preview: QPixmap | None, idx: int,
                   selected: bool, enabled: bool) -> None:
    """全息视界档位缩略图（按 C# V17 4547~4596 行复刻）：直接绘制主界面 320×140 真实预览缩略图。"""
    col = _TIER_COLORS[idx]
    path = rounded_path(r, 6.0)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(5, 8, 18, 238))
    p.drawPath(path)
    if preview is not None and not preview.isNull():
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawPixmap(r, preview, QRectF(preview.rect()))
        if not enabled:
            p.fillRect(r, rgb(58, 64, 82, 176))
        p.restore()
    p.restore()
    # 档位边框 / 选中外发光
    p.save()
    if enabled:
        border = QColor(col.red(), col.green(), col.blue(), 205 if (idx == 4 or selected) else 110)
        width = 1.8 if selected else (1.6 if idx == 4 else 1.0)
    else:
        border = rgb(106, 124, 152, 86)
        width = 1.0
    p.setPen(QPen(border, width))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    if selected:
        p.setPen(QPen(rgb(56, 232, 255, 85), 3.6))
        p.drawPath(rounded_path(inflate(r, 2), 8.0))
        p.setPen(QPen(rgb(240, 252, 255, 238), 1.2))
        p.drawPath(rounded_path(inflate(r, 2), 8.0))
    p.restore()


def _draw_note_glyph(p: QPainter, x: float, cy: float, color: QColor) -> None:
    """矢量八分音符（7×11）：不依赖系统字体里的 ♪ 字形，避免出现方框。"""
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.save()
    p.translate(x + 2.2, cy + 2.9)
    p.rotate(-18.0)
    p.drawEllipse(QPointF(0.0, 0.0), 2.35, 1.75)
    p.restore()
    pen = QPen(color, 1.1)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.drawLine(QPointF(x + 4.1, cy + 2.6), QPointF(x + 4.1, cy - 4.7))
    flag = QPen(color, 1.25)
    flag.setCapStyle(Qt.RoundCap)
    p.setPen(flag)
    path = QPainterPath(QPointF(x + 4.1, cy - 4.7))
    path.cubicTo(QPointF(x + 6.6, cy - 4.1), QPointF(x + 7.1, cy - 2.5), QPointF(x + 6.2, cy - 0.9))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()


def draw_note_label(p: QPainter, rect: QRectF, text: str, px_size: float, color: QColor, *,
                    bold: bool = False, families=None, align=Qt.AlignCenter) -> None:
    """八分音符图标 + 文字（水平按 align 对齐，垂直居中）。"""
    fams = families or ["Microsoft YaHei UI", "Microsoft YaHei"]
    font = make_text_font(px_size, bold=bold, families=fams)
    tw = QFontMetricsF(font).horizontalAdvance(text)
    note_w, gap = 7.0, 3.0
    total = note_w + gap + tw
    if int(align) & int(Qt.AlignRight):
        x0 = rect.right() - total
    elif int(align) & int(Qt.AlignLeft):
        x0 = rect.x()
    else:
        x0 = rect.center().x() - total / 2.0
    _draw_note_glyph(p, x0, rect.center().y(), color)
    draw_text(p, QRectF(x0 + note_w + gap, rect.y(), tw + 2.0, rect.height()), text, px_size, color,
              bold=bold, families=fams, align=Qt.AlignLeft | Qt.AlignVCenter)


def draw_tier_music_button(p: QPainter, r: QRectF, has_music: bool, enabled: bool, hot: bool = False) -> None:
    """档位「♪ 自定义音乐 / ♪ 换音乐」胶囊（C# 4607~4637 行）。"""
    path = rounded_path(r, 10.0)
    p.save()
    p.setPen(Qt.NoPen)
    if enabled:
        p.setBrush(rgb(255, 196, 96, 58) if has_music else rgb(66, 116, 206, 44))
    else:
        p.setBrush(rgb(56, 64, 82, 34))
    p.drawPath(path)
    if enabled:
        border = rgb(255, 204, 108, 214) if has_music else rgb(128, 194, 255, 156)
    else:
        border = rgb(104, 122, 148, 84)
    if hot:
        border = rgb(236, 250, 255, 255)
    p.setPen(QPen(border, 1.0))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()
    if enabled:
        text_col = rgb(255, 226, 160) if has_music else rgb(196, 216, 238)
    else:
        text_col = rgb(100, 114, 134)
    draw_note_label(p, r, "换音乐" if has_music else "自定义音乐", 10.0, text_col)


def draw_tier_switch(p: QPainter, r: QRectF, on: bool, hot: bool = False) -> None:
    """档位启用开关胶囊（C# DrawTierSwitch 4834~4892 行）：左文字「启用」+ 右侧滑动开关。"""
    path = rounded_path(r, 12.0)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(8, 16, 38, 46 if on else 26))
    p.drawPath(path)
    if on:
        g = lin_grad(r, [(0.0, rgb(120, 226, 255, 235 if hot else 170)),
                         (1.0, rgb(244, 160, 220, 235 if hot else 170))], 0.0)
        p.setPen(QPen(QBrush(g), 1.4 if hot else 1.0))
    else:
        p.setPen(QPen(rgb(130, 160, 206, 170 if hot else 90), 1.0))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()
    draw_text(p, QRectF(r.x() + 8.0, r.y() + 4.0, 32.0, r.height() - 8.0), "启用", 10.0,
              rgb(226, 242, 255) if on else rgb(118, 136, 164),
              families=["Microsoft YaHei UI", "Microsoft YaHei"], align=Qt.AlignLeft | Qt.AlignVCenter)
    sw = QRectF(r.right() - 34.0, r.y() + 5.0, 28.0, 14.0)
    sp = rounded_path(sw, 7.0)
    p.save()
    p.setPen(Qt.NoPen)
    if on:
        p.setBrush(lin_grad(sw, [(0.0, rgb(56, 232, 255)), (1.0, rgb(244, 114, 182))], 0.0))
        p.drawPath(sp)
    else:
        p.setBrush(rgb(10, 16, 34, 84))
        p.drawPath(sp)
        p.setPen(QPen(rgb(110, 130, 166), 0.8))
        p.setBrush(Qt.NoBrush)
        p.drawPath(sp)
    p.restore()
    kx = (sw.right() - 13.0) if on else (sw.x() + 1.5)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(250, 252, 255) if on else rgb(132, 150, 178))
    p.drawEllipse(QRectF(kx, sw.y() + 1.5, 11.0, 11.0))
    p.restore()


def draw_tier_all_button(
    p: QPainter, r: QRectF, text: str, hot: bool = False, active: bool = False
) -> None:
    """「一键启用 / 一键禁用」小胶囊（C# DrawDecorAllButton 4806~4832 行）。

    active=True 时使用高亮青粉渐变（用于全息视界里处于预览中的预览按钮）。
    """
    path = rounded_path(r, 10.0)
    p.save()
    p.setPen(Qt.NoPen)
    if active:
        p.setBrush(lin_grad(r, [(0.0, rgb(110, 240, 255) if hot else rgb(56, 232, 255)),
                                (1.0, rgb(255, 150, 205) if hot else rgb(244, 114, 182))], 0.0))
    else:
        p.setBrush(lin_grad(r, [(0.0, rgb(56, 232, 255, 120 if hot else 62)),
                                (1.0, rgb(244, 114, 182, 120 if hot else 62))], 0.0))
    p.drawPath(path)
    p.setPen(QPen(QBrush(lin_grad(r, [(0.0, rgb(120, 226, 255, 235 if hot else 150)),
                                      (1.0, rgb(244, 160, 220, 235 if hot else 150))], 0.0)), 1.0))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()
    if active:
        draw_text(p, r, text, 10.0, rgb(10, 16, 34), bold=True,
                  families=["Microsoft YaHei UI", "Microsoft YaHei"], align=Qt.AlignCenter)
    else:
        draw_text(p, r, text, 10.0, rgb(248, 254, 255) if hot else rgb(226, 238, 252),
                  families=["Microsoft YaHei UI", "Microsoft YaHei"], align=Qt.AlignCenter)


# ----------------------------------------------------------------------
# 区间音乐：行内胶囊 / 5 档下拉（C# DrawMusicDropRow / DrawZoneDrop / DrawMusicView）
# ----------------------------------------------------------------------
def zone_pill_rect(row: QRectF) -> QRectF:
    """区间音乐行右侧「5 档」胶囊（54×20，贴右 12px）。"""
    return QRectF(row.right() - 66.0, row.y() + 12.0, 54.0, 20.0)


def zone_drop_geometry(music_row_y: float) -> tuple[QRectF, list[QRectF]]:
    """返回 5 档下拉面板与 5 行内容的几何（C# ZoneDropRect / ZoneRowRect，右对齐 420×132）。"""
    drop = QRectF(170.0, music_row_y + 46.0 + 4.0, 420.0, 132.0)
    rows = [QRectF(174.0, drop.y() + 4.0 + i * 25.0, 412.0, 23.0) for i in range(5)]
    return drop, rows


def zone_drop_view_rect(row: QRectF) -> QRectF:
    """下拉每行的「查看」按钮。"""
    return QRectF(row.x() + 210.0, row.y() + 2.5, 42.0, 18.0)


def zone_drop_loop_hit_rect(row: QRectF) -> QRectF:
    """下拉每行的「循环」命中区（含文字 + 小开关）。"""
    return QRectF(row.right() - 162.0, row.y(), 78.0, row.height())


def _draw_zone_switch(p: QPainter, cap: QRectF, on: bool, *, loop: bool = False) -> None:
    """下拉行里的 36×15 小滑动开关（循环=紫粉渐变；开启=青蓝渐变）。"""
    path = rounded_path(cap, cap.height() / 2.0)
    p.save()
    p.setPen(Qt.NoPen)
    if on:
        if loop:
            p.setBrush(lin_grad(cap, [(0.0, rgb(168, 85, 247)), (1.0, rgb(236, 72, 153))], 0.0))
        else:
            p.setBrush(lin_grad(cap, [(0.0, rgb(56, 232, 255)), (1.0, rgb(120, 190, 255))], 0.0))
        p.drawPath(path)
    else:
        p.setBrush(rgb(14, 22, 42, 70))
        p.drawPath(path)
        p.setPen(QPen(rgb(130, 160, 210, 110), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    kx = (cap.right() - 7.5) if on else (cap.x() + 7.5)
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(250, 252, 255))
    p.drawEllipse(QPointF(kx, cap.center().y()), 5.0, 5.0)
    p.restore()


def _draw_drop_panel(p: QPainter, r: QRectF, border_a: int = 200) -> None:
    """下拉 / 查看卡共用的深色圆角面板：外发光 + 深底 + 青紫渐变描边。"""
    p.save()
    glow_pen = QPen(rgb(56, 232, 255, 60), 5.0)
    glow_pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(glow_pen)
    p.setBrush(Qt.NoBrush)
    p.drawPath(rounded_path(inflate(r, 1.5), 11.0))
    path = rounded_path(r, 9.0)
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(7, 11, 28, 250))
    p.drawPath(path)
    p.setPen(QPen(QBrush(lin_grad(r, [(0.0, rgb(56, 232, 255, border_a)),
                                       (1.0, rgb(168, 85, 247, border_a))], 25.0)), 1.2))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()


def draw_zone_music_row(p: QPainter, r: QRectF, enabled_n: int, open_: bool, hot: bool = False,
                        t: float = 0.0) -> None:
    """神经链路「区间音乐」行（C# DrawMusicDropRow）：切角玻璃 + 副标题 + 「5 档」胶囊与箭头。"""
    draw_chamfer_glass(
        p, r, 7.0, 42 if open_ else 22,
        rgb(56, 232, 255, 140) if open_ else rgb(140, 170, 220, 84), 1.0, open_)
    draw_text(p, QRectF(r.x() + 14.0, r.y() + 4.0, 220.0, 18.0), "区间音乐", 12.0,
              rgb(244, 250, 255) if open_ else rgb(206, 222, 244), bold=True,
              families=["Microsoft YaHei UI", "Microsoft YaHei"])
    draw_text(p, QRectF(r.x() + 14.0, r.y() + 22.0, 380.0, 16.0),
              f"已开启 {enabled_n}/5 · 点击设置各档位", 10.0, rgb(124, 150, 182),
              families=["Microsoft YaHei UI", "Microsoft YaHei"])
    pill = zone_pill_rect(r)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(56, 232, 255, 52))
    p.drawPath(rounded_path(pill, 9.0))
    p.setPen(QPen(rgb(120, 220, 255, 150), 1.0))
    p.setBrush(Qt.NoBrush)
    p.drawPath(rounded_path(pill, 9.0))
    p.restore()
    draw_text(p, QRectF(pill.x(), pill.y(), pill.width() - 15.0, pill.height()), "5 档", 10.0,
              rgb(220, 238, 255), families=["Microsoft YaHei UI", "Microsoft YaHei"],
              align=Qt.AlignCenter)
    chx, chy = pill.right() - 13.0, pill.y() + pill.height() / 2.0
    pen = QPen(rgb(226, 248, 255, 190), 1.4)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.save()
    p.setPen(pen)
    if open_:
        p.drawPolyline(QPolygonF([QPointF(chx - 4.0, chy + 2.5), QPointF(chx, chy - 2.0), QPointF(chx + 4.0, chy + 2.5)]))
    else:
        p.drawPolyline(QPolygonF([QPointF(chx - 4.0, chy - 2.5), QPointF(chx, chy + 2.0), QPointF(chx + 4.0, chy - 2.5)]))
    p.restore()
    if hot and not open_:
        p.save()
        hp = QPen(rgb(56, 232, 255, 70), 3.0)
        hp.setJoinStyle(Qt.RoundJoin)
        p.setPen(hp)
        p.setBrush(Qt.NoBrush)
        p.drawPath(chamfer_path(r, 7.0))
        p.restore()


def draw_zone_dropdown(p: QPainter, drop: QRectF, rows: list[QRectF], items: list[dict],
                       hot=None) -> None:
    """5 档区间音乐下拉面板（C# DrawZoneDrop）。

    items[i] = {"name","bpm","color","has_music","loop","on"}；hot 为 (action, idx)。
    """
    _draw_drop_panel(p, drop)
    for i, row in enumerate(rows):
        if i >= len(items):
            break
        it = items[i]
        h_action, h_idx = hot if isinstance(hot, tuple) and len(hot) == 2 else (None, -1)
        rhot = h_idx == i and h_action in ("zone_toggle", "zone_view", "zone_loop")
        p.save()
        if rhot:
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(90, 150, 230, 52))
            p.drawPath(rounded_path(row, 5.0))
        p.restore()
        col = it.get("color") or rgb(56, 232, 255)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawEllipse(QPointF(row.x() + 11.0, row.center().y()), 3.0, 3.0)
        p.restore()
        on = bool(it.get("on", True))
        loop = bool(it.get("loop", True))
        has_music = bool(it.get("has_music", False))
        draw_text(p, QRectF(row.x() + 20.0, row.y(), 96.0, row.height()),
                  f"{it.get('name', '')} {it.get('bpm', '')}", 10.0,
                  rgb(238, 246, 255) if on else rgb(140, 156, 184),
                  families=["Microsoft YaHei UI", "Microsoft YaHei"])
        if has_music:
            draw_note_label(p, QRectF(row.x() + 78.0, row.y(), 124.0, row.height()), "已设置", 10.0,
                            rgb(214, 200, 140), align=Qt.AlignRight | Qt.AlignVCenter)
        else:
            draw_text(p, QRectF(row.x() + 78.0, row.y(), 124.0, row.height()), "未设置", 10.0,
                      rgb(104, 126, 158), families=["Microsoft YaHei UI", "Microsoft YaHei"],
                      align=Qt.AlignRight | Qt.AlignVCenter)
        vb = zone_drop_view_rect(row)
        hot_view = (h_action, h_idx) == ("zone_view", i)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(62, 132, 220, 66) if hot_view else rgb(42, 84, 156, 34))
        p.drawPath(rounded_path(vb, 5.0))
        p.setPen(QPen(rgb(120, 196, 255, 200 if hot_view else 138), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(rounded_path(vb, 5.0))
        p.restore()
        draw_text(p, vb, "查看", 10.0, rgb(226, 244, 255),
                  families=["Microsoft YaHei UI", "Microsoft YaHei"], align=Qt.AlignCenter)
        draw_text(p, QRectF(row.right() - 156.0, row.y(), 34.0, row.height()), "循环", 10.0,
                  rgb(208, 234, 255, 214) if loop else rgb(124, 142, 172),
                  families=["Microsoft YaHei UI", "Microsoft YaHei"])
        _draw_zone_switch(p, QRectF(row.right() - 124.0, row.y() + 4.0, 36.0, 15.0), loop, loop=True)
        draw_text(p, QRectF(row.right() - 80.0, row.y(), 34.0, row.height()), "开启", 10.0,
                  rgb(224, 244, 255, 212) if on else rgb(124, 142, 172),
                  families=["Microsoft YaHei UI", "Microsoft YaHei"])
        _draw_zone_switch(p, QRectF(row.right() - 42.0, row.y() + 4.0, 36.0, 15.0), on)


def draw_zone_music_view(p: QPainter, r: QRectF, *, title: str, music_raw: str,
                         display_path: str, exists: bool, loop_on: bool) -> None:
    """「查看」当前音乐信息卡（C# DrawMusicView，320×152 居中）。"""
    _draw_drop_panel(p, r, border_a=210)
    draw_text(p, QRectF(r.x() + 18.0, r.y() + 13.0, r.width() - 36.0, 18.0), title, 12.0,
              rgb(246, 250, 255), bold=True,
              families=["Microsoft YaHei UI", "Microsoft YaHei"])
    if not (music_raw or "").strip():
        draw_text(p, QRectF(r.x() + 18.0, r.y() + 39.0, r.width() - 36.0, 26.0),
                  "尚未设置音乐", 14.0, rgb(150, 170, 200), bold=True,
                  families=["Microsoft YaHei UI", "Microsoft YaHei"])
        draw_text(p, QRectF(r.x() + 18.0, r.y() + 72.0, r.width() - 36.0, 16.0),
                  "在下方「全息视界」点「换音乐 / 自定义音乐」选择音频", 10.0,
                  rgb(126, 152, 186), families=["Microsoft YaHei UI", "Microsoft YaHei"])
    else:
        name = music_raw.replace("\\", "/").rsplit("/", 1)[-1]
        draw_text(p, QRectF(r.x() + 18.0, r.y() + 36.0, r.width() - 36.0, 24.0),
                  name, 14.0, rgb(255, 222, 150), bold=True,
                  families=["Microsoft YaHei UI", "Microsoft YaHei"], elide=True)
        draw_text(p, QRectF(r.x() + 18.0, r.y() + 64.0, r.width() - 36.0, 16.0),
                  "配置路径：" + music_raw, 10.0, rgb(126, 152, 186),
                  families=["Microsoft YaHei UI", "Microsoft YaHei"], elide=True)
        draw_text(p, QRectF(r.x() + 18.0, r.y() + 82.0, r.width() - 36.0, 15.0),
                  "文件地址：" + (display_path or music_raw), 10.0, rgb(164, 222, 244),
                  families=["Microsoft YaHei UI", "Microsoft YaHei"], elide=True)
        draw_text(p, QRectF(r.x() + 18.0, r.y() + 101.0, r.width() - 36.0, 16.0),
                  ("● 音频文件已就绪" if exists else "● 未找到音频文件") + "    循环：" + ("开启" if loop_on else "关闭"),
                  10.0, rgb(118, 236, 168) if exists else rgb(255, 150, 110),
                  families=["Microsoft YaHei UI", "Microsoft YaHei"])
    draw_text(p, QRectF(r.x(), r.bottom() - 24.0, r.width() - 18.0, 16.0), "点击任意位置关闭", 10.0,
              rgb(108, 132, 164), families=["Microsoft YaHei UI", "Microsoft YaHei"],
              align=Qt.AlignRight | Qt.AlignVCenter)


def font_style_families(idx: int) -> list[str]:
    return [
        ["Chakra Petch", "Bahnschrift"],
        ["Bahnschrift SemiBold SemiCondensed", "Bahnschrift"],
        ["Cascadia Code SemiBold", "Cascadia Code", "Consolas"],
        ["Bahnschrift SemiBold", "Bahnschrift"],
        ["Impact", "Arial Black"],
        ["Arial Black", "Bahnschrift"],
    ][max(0, min(5, idx))]


def font_style_name(idx: int) -> str:
    return _FONT_NAMES[max(0, min(5, idx))]


def draw_close_button(p: QPainter, r: QRectF, hot: bool = False) -> None:
    """全息面板关闭按钮：统一四段式空心 × + 悬停淡雾圆。"""
    c = r.center()
    paint_holo_close_x(p, c.x(), c.y(), hot=hot, scale=1.0)


def _ease_out_back(t: float) -> float:
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * (t - 1.0) ** 3 + c1 * (t - 1.0) ** 2


def draw_assembly_reveal(p: QPainter, pix: QPixmap, progress: float,
                         frame: QRect = QRect(8, 8, 604, 844), cols: int = 4, rows: int = 6) -> None:
    """机甲拼装式入场：整窗按装甲板分块，逐块从侧面滑入锁定，带能量槽/扫描线/锁扣闪光。

    只做揭示遮罩，不改动窗口位置与最终布局；progress 到 1 后直接整图输出，保证与静态界面完全一致。
    """
    v = max(0.0, min(1.0, float(progress)))
    if v <= 0.0:
        return
    if v >= 0.999:
        p.drawPixmap(0, 0, pix)
        return
    outer = chamfer_path(QRectF(frame), 16.0)
    xs = [frame.x() + (frame.width() * i) // cols for i in range(cols + 1)]
    ys = [frame.y() + (frame.height() * j) // rows for j in range(rows + 1)]
    total = cols * rows
    stagger = 0.58
    span = 1.0 - stagger
    order: list[tuple[int, int, bool]] = []
    for rr in range(rows):
        left_to_right = (rr % 2 == 0)
        rng = range(cols) if left_to_right else range(cols - 1, -1, -1)
        for cc in rng:
            order.append((rr, cc, left_to_right))
    p.save()
    p.setClipPath(outer, Qt.IntersectClip)
    for idx, (rr, cc, ltr) in enumerate(order):
        delay = stagger * idx / max(1, total - 1)
        local = max(0.0, min(1.0, (v - delay) / span))
        if local <= 0.0:
            continue
        cell = QRect(xs[cc], ys[rr], xs[cc + 1] - xs[cc], ys[rr + 1] - ys[rr])
        ease = _ease_out_back(local)
        start_dx = -26.0 if ltr else 26.0
        dx = int(round(start_dx * (1.0 - ease)))
        dy = int(round(-6.0 * (1.0 - min(1.0, local))))
        # 1) 装甲板内容：按最终槽位裁切，整块从侧面滑入
        p.save()
        p.setClipRect(cell.adjusted(-1, -1, 1, 1), Qt.IntersectClip)
        p.setOpacity(min(1.0, 0.22 + 0.78 * min(1.0, local / 0.55)))
        p.drawPixmap(QRect(cell.x() + dx, cell.y() + dy, cell.width(), cell.height()), pix, cell)
        p.restore()
        # 2) 未锁定阶段的能量槽 / 边光 / 扫描线
        if local < 0.999:
            edge = QRectF(cell).adjusted(1.0, 1.0, -1.0, -1.0)
            ep = chamfer_path(edge, 7.0)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(56, 232, 255, int(28 * (1.0 - local))))
            p.drawPath(ep)
            a = int(70 + 150 * (1.0 - local))
            p.setPen(QPen(QBrush(lin_grad(edge, [
                (0.0, rgb(56, 232, 255, a)), (0.5, rgb(255, 255, 255, min(255, a + 40))),
                (1.0, rgb(244, 114, 182, a))], 0.0)), 1.6))
            p.setBrush(Qt.NoBrush)
            p.drawPath(ep)
            if local < 0.94:
                sy = cell.y() + cell.height() * local
                p.setPen(Qt.NoPen)
                p.setBrush(rgb(56, 232, 255, int(130 * (1.0 - local))))
                p.drawRect(QRectF(cell.x() + 2.0, sy, cell.width() - 4.0, 2.0))
                p.setBrush(rgb(255, 255, 255, int(150 * (1.0 - local))))
                p.drawRect(QRectF(cell.x() + 4.0, sy, cell.width() - 8.0, 1.0))
            # 四角机甲锁扣刻度
            tick = rgb(210, 248, 255, int(190 * (1.0 - local)))
            p.setPen(QPen(tick, 1.4))
            ln = 7.0
            x0, y0, x1, y1 = edge.left(), edge.top(), edge.right(), edge.bottom()
            p.drawLine(QPointF(x0, y0 + ln), QPointF(x0, y0))
            p.drawLine(QPointF(x0, y0), QPointF(x0 + ln, y0))
            p.drawLine(QPointF(x1 - ln, y0), QPointF(x1, y0))
            p.drawLine(QPointF(x1, y0), QPointF(x1, y0 + ln))
            p.restore()
    p.restore()


def draw_dialog_chrome(p: QPainter, w: float, h: float) -> None:
    """通用全息弹窗外框（切角描边 + 四角高亮 + 刻度 + 顶部菱形），供小尺寸弹窗复用。"""
    fr = QRectF(8, 8, w - 16, h - 16)
    path = chamfer_path(fr, 16.0)
    p.save()
    p.setPen(QPen(rgb(56, 232, 255, 28), 8.0))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.setPen(QPen(QBrush(lin_grad(fr, [(0.0, rgb(70, 84, 116)), (0.5, rgb(140, 160, 200)),
                                        (1.0, rgb(206, 222, 246))], 55.0)), 3.0))
    p.drawPath(path)
    p.setPen(QPen(rgb(56, 232, 255, 150), 1.2))
    p.drawLine(QPointF(fr.x() + 3, fr.y() + 24), QPointF(fr.x() + 3, fr.y() + 56))
    p.drawLine(QPointF(fr.right() - 3, fr.bottom() - 56), QPointF(fr.right() - 3, fr.bottom() - 24))
    p.drawLine(QPointF(fr.x() + 24, fr.y() + 3), QPointF(fr.x() + 56, fr.y() + 3))
    p.drawLine(QPointF(fr.right() - 56, fr.bottom() - 3), QPointF(fr.right() - 24, fr.bottom() - 3))
    p.restore()
    # 刻度
    p.save()
    p.setPen(QPen(rgb(120, 200, 255, 70), 1.0))
    for i in range(24):
        x = fr.x() + 34 + i * 15.5
        if x < fr.right() - 34:
            hh = 4.0 if i % 5 == 0 else 2.2
            p.drawLine(QPointF(x, fr.y() + 2), QPointF(x, fr.y() + 2 + hh))
            p.drawLine(QPointF(x, fr.bottom() - 2), QPointF(x, fr.bottom() - 2 - hh))
    # 顶部菱形装饰
    p.setPen(QPen(rgb(120, 220, 255, 160), 1.0))
    cx, cy = w / 2.0, fr.y() + 16.0
    p.drawPath(chamfer_path(QRectF(cx - 4, cy - 4, 8, 8), 1.0))
    p.restore()

# ----------------------------------------------------------------------
# 全息视界 · DIY 五档（C# DrawCustomSection / DrawCustomMusicDrop）
# ----------------------------------------------------------------------
DIY_ROW_H = 32.0
DIY_ROW_STEP = 36.0


def diy_row_rect(rows_y: float, i: int) -> QRectF:
    return QRectF(30.0, float(rows_y) + float(i) * DIY_ROW_STEP, 560.0, DIY_ROW_H)


def diy_bpm_rect(rows_y: float, i: int) -> QRectF:
    return QRectF(106.0, diy_row_rect(rows_y, i).y() + 4.0, 64.0, 24.0)


def diy_music_rect(rows_y: float, i: int) -> QRectF:
    return QRectF(250.0, diy_row_rect(rows_y, i).y() + 4.0, 330.0, 24.0)


def diy_music_drop_geometry(rows_y: float, row: int, count: int) -> tuple[QRectF, list[QRectF]]:
    """音乐选择下拉：与 C# CustomMusicDropRect/RowRect 相同，向上展开在音乐框上方。"""
    count = max(1, int(count))
    box = diy_music_rect(rows_y, row)
    h = float(count) * 26.0 + 6.0
    drop = QRectF(box.x(), box.y() - h - 2.0, box.width(), h)
    rows = [QRectF(drop.x() + 4.0, drop.y() + 3.0 + float(i) * 26.0, drop.width() - 8.0, 24.0)
            for i in range(count)]
    return drop, rows


def draw_diy_header(p: QPainter, label_y: float, unlocked: bool) -> None:
    """◆ DIY 标题与右侧解锁/提示文案。"""
    p.save()
    lb = lin_grad(QRectF(25.0, label_y, 110.0, 15.0),
                  [(0.0, rgb(120, 232, 255)), (1.0, rgb(244, 148, 210))], 0.0)
    p.setPen(Qt.NoPen)
    p.setBrush(lb)
    p.drawPolygon(QPolygonF([
        QPointF(30.0, label_y + 5.0), QPointF(35.0, label_y + 9.0),
        QPointF(30.0, label_y + 13.0), QPointF(25.0, label_y + 9.0),
    ]))
    p.restore()
    draw_text(p, QRectF(42.0, label_y - 4.0, 80.0, 20.0), "DIY", 11.0,
              rgb(206, 232, 250) if unlocked else rgb(118, 132, 154),
              bold=True, families=["Segoe UI"])
    hint = ("达到设定 BPM 时播放指定音乐 · 多档满足取最高阈值" if unlocked
            else "默认五档全部禁用后解锁 DIY 档位")
    draw_text(p, QRectF(240.0, label_y + 1.0, 350.0, 15.0), hint, 9.5,
              rgb(124, 150, 186) if unlocked else rgb(120, 140, 164),
              families=_BTN_FAM, align=Qt.AlignRight | Qt.AlignVCenter)


def draw_diy_row(p: QPainter, row: QRectF, idx: int, *, unlocked: bool, editing: bool,
                 bpm_text: str, bpm_has_value: bool, music_text: str, has_music: bool,
                 bpm_hot: bool = False, music_hot: bool = False, music_open: bool = False) -> None:
    """DIY 单行：档位 N | BPM 输入框 | BPM 播放 | 音乐选择框。"""
    rp = rounded_path(row, 6.0)
    p.save()
    p.setPen(QPen(rgb(120, 160, 220, 58) if unlocked else rgb(96, 112, 138, 38), 0.8))
    p.setBrush(rgb(8, 16, 38, 28) if unlocked else rgb(34, 40, 54, 20))
    p.drawPath(rp)
    p.restore()
    draw_text(p, QRectF(42.0, row.y(), 60.0, row.height()), f"档位 {idx + 1}", 10.0,
              rgb(206, 226, 248) if unlocked else rgb(108, 122, 142), families=_BTN_FAM)

    # BPM 输入框
    br = QRectF(106.0, row.y() + 4.0, 64.0, 24.0)
    bp = rounded_path(br, 4.5)
    p.save()
    p.setPen(Qt.NoPen)
    if unlocked:
        p.setBrush(rgb(6, 12, 30, 78 if editing else 40))
    else:
        p.setBrush(rgb(40, 46, 62, 26))
    p.drawPath(bp)
    if not unlocked:
        bc = rgb(100, 116, 140, 60)
    elif editing:
        bc = rgb(120, 232, 255, 240)
    elif bpm_hot:
        bc = rgb(190, 230, 255, 220)
    else:
        bc = rgb(130, 170, 225, 120)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(bc, 1.4 if editing else 1.0))
    p.drawPath(bp)
    p.restore()
    if unlocked:
        tcol = rgb(250, 252, 255) if editing else (rgb(222, 242, 255) if bpm_has_value else rgb(112, 134, 164))
    else:
        tcol = rgb(92, 106, 126)
    draw_text(p, br, bpm_text, 11.0, tcol, bold=editing, families=["Segoe UI", "Microsoft YaHei UI"],
              align=Qt.AlignCenter)

    label_col = rgb(132, 156, 188) if unlocked else rgb(88, 102, 122)
    draw_text(p, QRectF(176.0, row.y(), 36.0, row.height()), "BPM", 10.0, label_col, families=_BTN_FAM)
    draw_text(p, QRectF(214.0, row.y(), 34.0, row.height()), "播放", 10.0, label_col, families=_BTN_FAM)

    # 音乐选择框
    mr = QRectF(250.0, row.y() + 4.0, 330.0, 24.0)
    mp = rounded_path(mr, 4.5)
    p.save()
    if unlocked:
        a = 74 if music_open else 44
        p.setPen(Qt.NoPen)
        p.setBrush(lin_grad(mr, [(0.0, rgb(12, 24, 52, a)), (1.0, rgb(24, 18, 62, a))], 0.0))
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(40, 46, 62, 26))
    p.drawPath(mp)
    if not unlocked:
        mc = rgb(98, 114, 138, 58)
    elif music_open:
        mc = rgb(120, 232, 255, 230)
    elif music_hot:
        mc = rgb(185, 228, 255, 205)
    else:
        mc = rgb(130, 170, 225, 110)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(mc, 1.3 if music_open else 1.0))
    p.drawPath(mp)
    p.restore()
    if not unlocked:
        mt = rgb(90, 104, 124)
    else:
        mt = rgb(118, 140, 172) if not has_music else rgb(214, 240, 252)
    draw_text(p, QRectF(mr.x() + 9.0, mr.y(), mr.width() - 30.0, mr.height()), music_text, 10.0,
              mt, families=_BTN_FAM, elide=True)
    ax = mr.right() - 14.0
    ay = mr.center().y()
    p.save()
    p.setPen(QPen(rgb(220, 244, 255, 190) if unlocked else rgb(102, 122, 146, 84), 1.3))
    p.drawPolyline(QPolygonF([QPointF(ax - 4.0, ay - 2.0), QPointF(ax, ay + 2.2), QPointF(ax + 4.0, ay - 2.0)]))
    p.restore()


def draw_diy_music_drop(p: QPainter, drop: QRectF, rows: list[QRectF], labels: list[str], hot=None) -> None:
    """DIY 音乐选择下拉面板（第一行为「浏览本地文件…」）。"""
    p.save()
    p.setPen(QPen(rgb(56, 232, 255, 56), 4.0))
    p.setBrush(Qt.NoBrush)
    p.drawPath(rounded_path(inflate(drop, 1.5), 8.0))
    path = rounded_path(drop, 7.0)
    p.setBrush(rgb(7, 11, 28, 250))
    p.setPen(Qt.NoPen)
    p.drawPath(path)
    p.setPen(QPen(lin_grad(drop, [(0.0, rgb(56, 232, 255, 200)), (1.0, rgb(168, 85, 247, 200))], 25.0), 1.1))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()
    for i, rr in enumerate(rows):
        if i >= len(labels):
            break
        if isinstance(hot, tuple) and len(hot) == 2 and hot[0] == "custom_music_pick":
            arg = hot[1]
            is_hot = isinstance(arg, tuple) and len(arg) == 2 and int(arg[1]) == i
        else:
            is_hot = False
        if is_hot:
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(90, 150, 230, 52))
            p.drawPath(rounded_path(rr, 4.0))
            p.restore()
        draw_text(p, QRectF(rr.x() + 8.0, rr.y(), rr.width() - 12.0, rr.height()), labels[i], 10.0,
                  rgb(170, 236, 255, 235) if i == 0 else rgb(226, 240, 252),
                  families=_BTN_FAM, elide=True)
