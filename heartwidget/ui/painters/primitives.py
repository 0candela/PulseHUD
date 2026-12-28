"""绘制原语：与 C# V17 `Widget.cs` 的 GDI+ 调用一一对应的 Qt 封装。

这里只放「跨视图复用」的底层能力：颜色/渐变/辉光、圆角与切角路径、
按 C# `GraphicsPath.AddString` 语义构建文字路径（bounds 归一化到 0,0）、
以及旧版 UI 仍引用的小图标函数。
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Iterable, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontMetricsF, QGradient, QImage, QLinearGradient, QPainter,
    QPainterPath, QPen, QPixmap, QPolygonF, QRadialGradient, QTransform,
)

from ..theme import CJK_FALLBACK_FAMILIES, ensure_fonts, make_font, with_alpha


# ----------------------------------------------------------------------
# 颜色 / 渐变
# ----------------------------------------------------------------------
def rgb(r: int, g: int, b: int, a: int = 255) -> QColor:
    return QColor(int(r), int(g), int(b), int(a))


def blend(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        int(round(a.red() + (b.red() - a.red()) * t)),
        int(round(a.green() + (b.green() - a.green()) * t)),
        int(round(a.blue() + (b.blue() - a.blue()) * t)),
        int(round(a.alpha() + (b.alpha() - a.alpha()) * t)),
    )


def brighten(c: QColor, t: float) -> QColor:
    return QColor(
        int(c.red() + (255 - c.red()) * t),
        int(c.green() + (255 - c.green()) * t),
        int(c.blue() + (255 - c.blue()) * t),
        c.alpha(),
    )


def lin_grad(rect: QRectF, stops: Sequence[tuple[float, QColor]], angle: float = 0.0, wrap_flip: bool = False) -> QLinearGradient:
    """等价 GDI+ `LinearGradientBrush(rect, c1, c2, angle)` + ColorBlend。

    GDI+ 角度 0° 为左→右，90° 为上→下；渐变轴按矩形在该方向上的投影长度铺满。
    """
    cx, cy = rect.center().x(), rect.center().y()
    rad = math.radians(float(angle))
    ux, uy = math.cos(rad), math.sin(rad)
    half = (abs(ux) * rect.width() + abs(uy) * rect.height()) / 2.0
    g = QLinearGradient(cx - ux * half, cy - uy * half, cx + ux * half, cy + uy * half)
    for pos, col in stops:
        g.setColorAt(max(0.0, min(1.0, float(pos))), col)
    if wrap_flip:
        g.setSpread(QGradient.RepeatSpread)
    return g


def grad2(rect: QRectF, c1: QColor, c2: QColor, angle: float = 0.0) -> QLinearGradient:
    return lin_grad(rect, [(0.0, c1), (1.0, c2)], angle)


def holo_stops() -> list[tuple[float, QColor]]:
    """C# HoloBlend()：青 → 靛 → 紫 → 粉。"""
    return [
        (0.0, rgb(56, 232, 255)), (0.35, rgb(129, 140, 248)),
        (0.68, rgb(192, 132, 252)), (1.0, rgb(244, 114, 182)),
    ]


def lock_grad(rect: QRectF) -> QLinearGradient:
    """C# LockBrush()：竖直（90°）三色渐变。"""
    return lin_grad(rect, [
        (0.0, rgb(125, 249, 255)), (0.45, rgb(56, 232, 255)), (1.0, rgb(168, 85, 247)),
    ], 90.0)


def glow(p: QPainter, cx: float, cy: float, r: float, c: QColor, a: int) -> None:
    """对应 C# `Glow(g, cx, cy, r, c, a)`：中心 alpha=a 向外衰减到 0 的圆形柔光。"""
    if r <= 0 or a <= 0:
        return
    g = QRadialGradient(QPointF(cx, cy), r)
    g.setColorAt(0.0, with_alpha(c, a))
    g.setColorAt(0.55, with_alpha(c, int(a * 0.38)))
    g.setColorAt(1.0, with_alpha(c, 0))
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(g))
    p.drawEllipse(QPointF(cx, cy), r, r)
    p.restore()


def fill_rect(p: QPainter, rect: QRectF, brush) -> None:
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(brush) if isinstance(brush, (QColor, QLinearGradient, QRadialGradient)) else brush)
    p.drawRect(rect)
    p.restore()


def fill_grad(p: QPainter, rect: QRectF, c1: QColor, c2: QColor, angle: float = 0.0) -> None:
    fill_rect(p, rect, grad2(rect, c1, c2, angle))


# ----------------------------------------------------------------------
# 几何路径
# ----------------------------------------------------------------------
def rounded_path(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def chamfer_path(rect: QRectF, cut: float) -> QPainterPath:
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    c = min(cut, w / 2.0, h / 2.0)
    path = QPainterPath()
    path.moveTo(x + c, y)
    path.lineTo(x + w - c, y)
    path.lineTo(x + w, y + c)
    path.lineTo(x + w, y + h - c)
    path.lineTo(x + w - c, y + h)
    path.lineTo(x + c, y + h)
    path.lineTo(x, y + h - c)
    path.lineTo(x, y + c)
    path.closeSubpath()
    return path


def inflate(rect: QRectF, dx: float, dy: float | None = None) -> QRectF:
    if dy is None:
        dy = dx
    return QRectF(rect.x() - dx, rect.y() - dy, rect.width() + 2 * dx, rect.height() + 2 * dy)


def poly_path(points: Iterable[tuple[float, float]], close: bool = True) -> QPainterPath:
    pts = list(points)
    path = QPainterPath()
    if not pts:
        return path
    path.moveTo(pts[0][0], pts[0][1])
    for x, y in pts[1:]:
        path.lineTo(x, y)
    if close:
        path.closeSubpath()
    return path


# ----------------------------------------------------------------------
# 字体 / 文字路径
# ----------------------------------------------------------------------
@lru_cache(maxsize=16)
def _families_for_cached(index: int) -> tuple[str, ...]:
    ensure_fonts()
    f = make_font(16, index, bold=True)
    fams = f.families()
    out = [x for x in fams if x]
    for x in CJK_FALLBACK_FAMILIES:
        if x not in out:
            out.append(x)
    return tuple(out)


def families_for(index: int = 0) -> list[str]:
    """返回六档字体样式的主字体 + 中文回退链（共用 theme.make_font 的选择逻辑）。"""
    return list(_families_for_cached(max(0, min(5, int(index)))))


@lru_cache(maxsize=256)
def _norm_text_path_cached(
    text: str, px_size: float, families: tuple[str, ...] | None, bold: bool, italic: bool,
    weight: int | None, scale_x: float, shear: float, letter_spacing: float,
) -> QPainterPath:
    ensure_fonts()
    f = QFont()
    f.setFamilies(list(families) if families else ["Microsoft YaHei UI"] + [x for x in CJK_FALLBACK_FAMILIES if x != "Microsoft YaHei UI"])
    f.setPixelSize(64)
    f.setBold(bool(bold))
    f.setItalic(bool(italic))
    if weight is not None:
        f.setWeight(QFont.Weight(int(weight)))
    if letter_spacing:
        f.setLetterSpacing(QFont.PercentageSpacing, 100 + letter_spacing)
    raw = QPainterPath()
    raw.addText(0.0, 0.0, f, text or " ")
    k = float(px_size) / 64.0
    tr = QTransform()
    if scale_x != 1.0 or shear != 0.0:
        if scale_x != 1.0:
            tr.scale(scale_x, 1.0)
        if shear != 0.0:
            tr.shear(shear, 0.0)
        tr.scale(k, k)
    else:
        tr.scale(k, k)
    out = tr.map(raw)
    b = out.boundingRect()
    out.translate(-b.x(), -b.y())
    return out


def norm_text_path(
    text: str,
    px_size: float,
    *,
    families: Sequence[str] | None = None,
    bold: bool = False,
    italic: bool = False,
    weight: int | None = None,
    scale_x: float = 1.0,
    shear: float = 0.0,
    letter_spacing: float = 0.0,
) -> QPainterPath:
    """按 C# `GraphicsPath.AddString(..., emSize, PointF(0,0))` 构建路径。

    返回路径的 bounds 归一化到左上角 (0, 0)，与 GDI+ GetBounds() 的用法一致。
    文字路径按键缓存（返回副本，调用方可安全地平移/变换）。
    """
    fams = tuple(families) if families is not None else None
    return QPainterPath(_norm_text_path_cached(
        text or "", float(px_size), fams, bool(bold), bool(italic), weight,
        float(scale_x), float(shear), float(letter_spacing)))


def path_bounds(path: QPainterPath) -> QRectF:
    return path.boundingRect()


def map_path(path: QPainterPath, *, dx: float = 0.0, dy: float = 0.0, sx: float = 1.0, sy: float = 1.0,
             cx: float = 0.0, cy: float = 0.0) -> QPainterPath:
    """等价 GDI+：Translate(cx,cy) · Scale(sx,sy) · Translate(-cx,-cy) 后再平移 dx,dy。"""
    tr = QTransform()
    tr.translate(cx + dx, cy + dy)
    tr.scale(sx, sy)
    tr.translate(-cx, -cy)
    return tr.map(path)


def translate_path(path: QPainterPath, dx: float, dy: float) -> QPainterPath:
    tr = QTransform()
    tr.translate(dx, dy)
    return tr.map(path)


def text_path(x: float, baseline: float, font: QFont, text: str) -> QPainterPath:
    path = QPainterPath()
    path.addText(float(x), float(baseline), font, text)
    return path


@lru_cache(maxsize=256)
def _font_cached(px_size: int, bold: bool, families: tuple[str, ...], italic: bool) -> QFont:
    ensure_fonts()
    f = QFont()
    f.setFamilies(list(families))
    f.setPixelSize(max(1, int(px_size)))
    f.setBold(bool(bold))
    f.setItalic(bool(italic))
    return f


def make_text_font(px_size: float, *, bold: bool = False, families: Sequence[str] | None = None,
                   italic: bool = False, style_index: int | None = None) -> QFont:
    fams = tuple(families) if families else tuple(families_for(style_index or 0))
    f = _font_cached(max(1, int(round(px_size))), bool(bold), fams, bool(italic))
    return QFont(f)


def draw_text(p: QPainter, rect: QRectF | QPointF, text: str, px_size: float, color: QColor, *,
              bold: bool = False, families: Sequence[str] | None = None,
              align: Qt.AlignmentFlag | int = Qt.AlignLeft | Qt.AlignVCenter,
              elide: bool = False, style_index: int = 0) -> None:
    """对应 GDI+ `DrawString` 的基础版本（左上/居中/右对齐由 align 指定）。"""
    f = make_text_font(px_size, bold=bold, families=families, style_index=style_index)
    p.save()
    p.setFont(f)
    p.setPen(QPen(color))
    if isinstance(rect, QRectF):
        txt = text
        if elide:
            fm = QFontMetricsF(f)
            txt = fm.elidedText(text, Qt.ElideRight, rect.width())
        if int(align) & int(Qt.AlignHCenter) or int(align) & int(Qt.AlignCenter):
            # Qt.AlignCenter 值同时包含 HCenter/VCenter，但直接位与不通用，单独判断
            pass
        if align == Qt.AlignCenter:
            p.drawText(rect, Qt.AlignCenter, txt)
        else:
            p.drawText(rect, align, txt)
    else:
        p.drawText(rect, text)
    p.restore()


def fill_path(p: QPainter, path: QPainterPath, brush, dx: float = 0.0, dy: float = 0.0) -> None:
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(brush) if isinstance(brush, (QColor, QLinearGradient, QRadialGradient)) else brush)
    if dx or dy:
        p.translate(dx, dy)
    p.drawPath(path)
    p.restore()


def stroke_path(p: QPainter, path: QPainterPath, pen: QPen) -> None:
    p.save()
    p.setBrush(Qt.NoBrush)
    p.setPen(pen)
    p.drawPath(path)
    p.restore()


def pen_of(brush, width: float, cap=Qt.RoundCap, join=Qt.RoundJoin) -> QPen:
    pen = QPen(QBrush(brush) if isinstance(brush, QColor) else brush, float(width))
    pen.setCapStyle(cap)
    pen.setJoinStyle(join)
    return pen


# ----------------------------------------------------------------------
# 旧版导出：渐变文字 / 玻璃按钮 / 顶栏小图标（spark_window 等仍引用）
# ----------------------------------------------------------------------
def draw_gradient_text(p: QPainter, x: float, baseline: float, font: QFont, text: str, gradient: QLinearGradient,
                       glow_color: QColor | None = None, *, dx: float = 0.0, dy: float = 1.2) -> float:
    width = QFontMetricsF(font).horizontalAdvance(text)
    path = text_path(x, baseline, font, text)
    if glow_color is not None:
        fill_path(p, path, glow_color, dx, dy)
    fill_path(p, path, gradient)
    return width


def draw_gradient_text_right(p: QPainter, right: float, baseline: float, font: QFont, text: str,
                             gradient: QLinearGradient, glow_color: QColor | None = None) -> float:
    width = QFontMetricsF(font).horizontalAdvance(text)
    draw_gradient_text(p, right - width, baseline, font, text, gradient, glow_color)
    return width


def draw_glass_button(p: QPainter, rect: QRectF, text: str, font_a: QColor, font_b: QColor, *,
                      radius: float | None = None, primary: bool = True, font: QFont | None = None,
                      text_color: QColor | None = None, alpha_fill: int = 46) -> None:
    r = rect.height() / 2.0 if radius is None else radius
    path = rounded_path(rect, r)
    p.save()
    g = QLinearGradient(rect.topLeft(), rect.bottomRight())
    g.setColorAt(0.0, with_alpha(font_a, alpha_fill))
    g.setColorAt(1.0, with_alpha(font_b, alpha_fill))
    p.fillPath(path, g)
    edge = QLinearGradient(rect.left(), 0, rect.right(), 0)
    edge.setColorAt(0.0, with_alpha(font_a, 200 if primary else 120))
    edge.setColorAt(1.0, with_alpha(font_b, 200 if primary else 120))
    p.setPen(QPen(QBrush(edge), 1.2))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.setFont(font or make_font(13, 0, bold=True))
    p.setPen(text_color or QColor(232, 244, 255))
    p.drawText(rect, Qt.AlignCenter, text)
    p.restore()


def paint_gear(p: QPainter, cx: float, cy: float, r: float, col: QColor) -> None:
    p.save()
    p.setBrush(Qt.NoBrush)
    pen = QPen(with_alpha(col, col.alpha()), 1.6)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.drawEllipse(QPointF(cx, cy), r * 0.58, r * 0.58)
    for i in range(8):
        a = math.radians(i * 45.0)
        p.drawLine(QPointF(cx + math.cos(a) * r * 0.66, cy + math.sin(a) * r * 0.66),
                   QPointF(cx + math.cos(a) * r * 0.98, cy + math.sin(a) * r * 0.98))
    p.setPen(Qt.NoPen)
    p.setBrush(col)
    p.drawEllipse(QPointF(cx, cy), 1.8, 1.8)
    p.restore()


def paint_lock(p: QPainter, cx: float, cy: float, locked: bool, accent: QColor) -> None:
    p.save()
    col = accent if locked else QColor(206, 226, 255, 190)
    pen = QPen(col, 1.6)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.setBrush(with_alpha(col, 46) if locked else Qt.NoBrush)
    body = QRectF(cx - 6.5, cy - 1.5, 13, 10.5)
    p.drawRoundedRect(body, 2.4, 2.4)
    p.setBrush(Qt.NoBrush)
    if locked:
        p.drawArc(QRectF(cx - 4.2, cy - 9.0, 8.4, 12.0), 0, 180 * 16)
        p.drawLine(QPointF(cx - 4.2, cy - 3.0), QPointF(cx - 4.2, cy - 1.6))
        p.drawLine(QPointF(cx + 4.2, cy - 3.0), QPointF(cx + 4.2, cy - 1.6))
    else:
        p.drawArc(QRectF(cx - 1.2, cy - 9.2, 8.0, 11.0), 20 * 16, 160 * 16)
        p.drawLine(QPointF(cx - 1.2, cy - 4.4), QPointF(cx - 1.2, cy - 1.8))
    p.setPen(Qt.NoPen)
    p.setBrush(col)
    p.drawEllipse(QPointF(cx, cy + 3.4), 1.4, 1.4)
    p.restore()


def paint_close(p: QPainter, cx: float, cy: float, col: QColor, size: float = 5.0) -> None:
    p.save()
    pen = QPen(col, 1.8)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.drawLine(QPointF(cx - size, cy - size), QPointF(cx + size, cy + size))
    p.drawLine(QPointF(cx + size, cy - size), QPointF(cx - size, cy + size))
    p.restore()


def make_frost_noise() -> QImage:
    """对应 C# `EnsureFrostNoise`：320×300 的细颗粒磨砂噪声图（固定随机种子）。"""
    import random
    rnd = random.Random(20261218)
    img = QImage(320, 300, QImage.Format_ARGB32)
    img.fill(0)
    ptr = img.bits()
    try:
        import numpy as np
        arr = np.frombuffer(ptr, dtype=np.uint8).reshape((300, 320, 4))
        for y in range(300):
            for x in range(320):
                v = rnd.randrange(3)
                a = rnd.randrange(4, 14) if v == 0 else (rnd.randrange(3, 10) if v == 1 else 0)
                # Format_ARGB32 在小端机上字节序为 B,G,R,A
                arr[y, x, 0] = 255 if v == 0 else 0
                arr[y, x, 1] = 255 if v == 0 else 0
                arr[y, x, 2] = 255 if v == 0 else 0
                arr[y, x, 3] = a
    except Exception:
        pass
    return img