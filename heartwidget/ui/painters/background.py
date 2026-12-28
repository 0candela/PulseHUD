"""主悬浮窗背景：1:1 移植 C# V17 的 `PaintOuterFrame` / `DrawBackdropCore` / `DrawBgMaterial`。

背景分两层（与 C# 相同）：
  1. 底色层：DrawBackdropCore → 默认深空渐变 / 玻璃 / 金属 / 碳纤维 / 珠光 / 图片
  2. 外框层：PaintOuterFrame → 磨砂乳白罩层 + 光斑 + 噪点 + 玻璃边线 + 内倒角 + 高光/内阴影
"""

from __future__ import annotations

import math
import random
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
    QPolygonF, QRadialGradient,
)

from ... import paths
from ...config.settings import BgCfg, FRAME_STYLE_COUNT
from ..constants import CURVE_RECT, HEIGHT_MAIN
from ..theme import color, with_alpha
from .base_pattern import paint_base_pattern
from .primitives import (
    blend, brighten, chamfer_path, fill_rect, glow, grad2, inflate, lin_grad,
    make_frost_noise, rounded_path, rgb,
)

_FROST_IMAGE: QImage | None = None


def _frost() -> QImage:
    global _FROST_IMAGE
    if _FROST_IMAGE is None or _FROST_IMAGE.isNull():
        _FROST_IMAGE = make_frost_noise()
    return _FROST_IMAGE


def _decor_hash(n: int) -> float:
    v = math.sin(n * 12.9898 + 78.233) * 43758.5453
    return v - math.floor(v)


# ----------------------------------------------------------------------
# PaintOuterFrame（原版磨砂玻璃外框 / 轻量化赛博全息 HUD 外框）
# ----------------------------------------------------------------------
def _paint_legacy_outer_frame(p: QPainter, total_h: float, w: float) -> None:
    """原版磨砂玻璃外框：乳白罩层 + 柔光斑 + 磨砂噪点 + 多层边缘微光 + 玻璃边线 + 内倒角/高光/内阴影。"""
    outer = QRectF(0.5, 0.5, w - 1.0, total_h - 1.0)
    outer_p = rounded_path(outer, 20.0)

    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    # 1) 乳白罩层
    milk = lin_grad(outer, [
        (0.0, rgb(255, 255, 255, 74)),
        (0.24, rgb(240, 248, 255, 30)),
        (0.55, rgb(220, 235, 255, 12)),
        (0.82, rgb(235, 230, 255, 20)),
        (1.0, rgb(255, 255, 255, 40)),
    ], 55.0)
    fill_rect(p, outer, milk)
    # 2) 扩散柔光斑
    glow(p, 24.0, 2.0, 130.0, rgb(255, 255, 255), 42)
    glow(p, w - 20.0, total_h * 0.12, 110.0, rgb(180, 230, 255), 30)
    glow(p, w * 0.80, total_h + 14.0, 110.0, rgb(255, 175, 235), 24)
    # 3) 磨砂颗粒
    p.drawImage(0, 0, _frost())
    p.restore()

    inner = inflate(outer, -2.4)
    inner_p = rounded_path(inner, 17.6)
    # 4) 边缘微光：三层向内叠加
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    p.setBrush(Qt.NoBrush)
    for width, col in ((16.0, rgb(200, 240, 255, 18)), (8.0, rgb(220, 245, 255, 28)), (3.5, rgb(240, 250, 255, 44))):
        p.setPen(QPen(col, width))
        p.drawPath(outer_p)
    p.restore()
    # 5) 玻璃边缘线
    rim = lin_grad(QRectF(0, 0, w, total_h), [
        (0.0, rgb(255, 255, 255, 248)),
        (0.35, rgb(235, 248, 255, 176)),
        (0.72, rgb(150, 225, 255, 102)),
        (1.0, rgb(195, 238, 255, 160)),
    ], 45.0)
    p.save()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QBrush(rim), 1.5))
    p.drawPath(outer_p)
    # 6) 内侧倒角反光
    hl = lin_grad(QRectF(0, 0, w, total_h), [(0.0, rgb(255, 255, 255, 120)), (1.0, rgb(255, 255, 255, 14))], 45.0)
    p.setPen(QPen(QBrush(hl), 1.1))
    p.drawPath(inner_p)
    p.restore()

    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    # 7) 顶部镜面高光条 + 底部冷白内反射
    spec = lin_grad(QRectF(0, 1.0, w, 5.0), [(0.0, rgb(255, 255, 255, 130)), (1.0, rgb(255, 255, 255, 0))], 90.0)
    fill_rect(p, QRectF(22.0, 1.3, w - 44.0, 4.6), spec)
    bot = lin_grad(QRectF(0, total_h - 12.0, w, 12.0), [(0.0, rgb(230, 245, 255, 0)), (1.0, rgb(235, 248, 255, 28))], 90.0)
    fill_rect(p, QRectF(0.0, total_h - 12.0, w, 12.0), bot)
    # 8) 极轻内阴影
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(rgb(4, 8, 22, 12), 9.0))
    p.drawPath(outer_p)
    p.setPen(QPen(rgb(4, 8, 22, 18), 3.5))
    p.drawPath(outer_p)
    p.restore()


def _paint_hud_outer_frame(p: QPainter, total_h: float, w: float, bg_opacity: float) -> None:
    """轻量化赛博全息 HUD 外框：无厚重玻璃边/无四角亮角。

    - 低透磨砂（bg_opacity>0）：极低透明度深色底 rgba(10,16,30,0.28 左右) + 顶部微光
    - 0% 纯透（bg_opacity<=0）：只保留 1px 发丝边、顶部微高光与极细微光
    """
    from ..hud_motion import glass_alpha_for

    alpha = glass_alpha_for(bg_opacity, 71)
    outer = QRectF(0.5, 0.5, w - 1.0, total_h - 1.0)
    outer_p = rounded_path(outer, 20.0)

    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    if alpha > 0:
        # 底色 alpha 随「背景不透明度」连续缩放（0% 完全不画，1% 仅极淡一层），避免 0→1% 跳变
        p.fillRect(outer, lin_grad(outer, [
            (0.0, rgb(14, 20, 36, min(255, int(round(alpha * 1.12))))),
            (0.5, rgb(10, 16, 30, alpha)),
            (1.0, rgb(7, 12, 24, max(0, int(round(alpha * 0.78))))),
        ], 90.0))
    # 极淡的氛围微光（左上青蓝 / 右下霓虹粉，alpha 很克制）
    glow(p, 18.0, 2.0, 128.0, rgb(56, 232, 255), 12 if alpha > 0 else 9)
    glow(p, w - 16.0, total_h - 4.0, 108.0, rgb(244, 114, 182), 9 if alpha > 0 else 6)
    p.restore()

    # 1px 发丝边：顶亮底淡，右侧淡出
    rim = lin_grad(QRectF(0, 0, w, total_h), [
        (0.0, rgb(120, 220, 255, 58)),
        (0.42, rgb(120, 220, 255, 34)),
        (1.0, rgb(120, 220, 255, 8)),
    ], 90.0)
    p.save()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QBrush(rim), 1.0))
    p.drawPath(outer_p)
    p.restore()

    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    # 顶部微高光（仅在顶边保留一条渐隐高光）
    hl_r = QRectF(18.0, 0.9, w - 40.0, 1.0)
    p.setPen(Qt.NoPen)
    p.fillRect(hl_r, lin_grad(hl_r, [
        (0.0, rgb(255, 255, 255, 0)),
        (0.22, rgb(255, 255, 255, 28)),
        (0.5, rgb(255, 255, 255, 44)),
        (0.78, rgb(255, 255, 255, 22)),
        (1.0, rgb(255, 255, 255, 0)),
    ], 0.0))
    # 左上角一丝极淡弧光
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(rgb(220, 245, 255, 34), 1.0))
    arc = QRectF(10.0, 10.0, w - 20.0, 36.0)
    p.drawArc(arc, 42 * 16, 96 * 16)
    p.restore()


def _frame_geometry(total_h: float, w: float):
    outer = QRectF(0.5, 0.5, w - 1.0, total_h - 1.0)
    outer_p = rounded_path(outer, 20.0)
    inner = inflate(outer, -2.4)
    inner_p = rounded_path(inner, 17.6)
    return outer, outer_p, inner, inner_p


def _frame_edge_glow(p: QPainter, outer_p: QPainterPath, layers) -> None:
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    p.setBrush(Qt.NoBrush)
    for width, col in layers:
        p.setPen(QPen(col, width))
        p.drawPath(outer_p)
    p.restore()


def _frame_grad_stroke(p: QPainter, path: QPainterPath, rect: QRectF, stops, angle: float, width: float) -> None:
    p.save()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QBrush(lin_grad(rect, stops, angle)), width))
    p.drawPath(path)
    p.restore()


def _frame_spec_and_shadow(p: QPainter, outer_p: QPainterPath, total_h: float, w: float,
                           top_stops, bottom_col, shadow=(4, 8, 22)) -> None:
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    fill_rect(p, QRectF(22.0, 1.3, w - 44.0, 4.6),
              lin_grad(QRectF(0, 1.0, w, 5.0), top_stops, 90.0))
    fill_rect(p, QRectF(0.0, total_h - 12.0, w, 12.0),
              lin_grad(QRectF(0, total_h - 12.0, w, 12.0),
                       [(0.0, rgb(bottom_col.red(), bottom_col.green(), bottom_col.blue(), 0)),
                        (1.0, bottom_col)], 90.0))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(rgb(shadow[0], shadow[1], shadow[2], 12), 9.0))
    p.drawPath(outer_p)
    p.setPen(QPen(rgb(shadow[0], shadow[1], shadow[2], 18), 3.5))
    p.drawPath(outer_p)
    p.restore()


def _paint_ice_crystal(p: QPainter, total_h: float, w: float, bg_opacity: float) -> None:
    """冰晶棱镜：冷白/冰蓝半透玻璃 + 切面三角反光 + 菱形星芒。"""
    outer, outer_p, inner, inner_p = _frame_geometry(total_h, w)
    rect = QRectF(0, 0, w, total_h)
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    fill_rect(p, outer, lin_grad(outer, [
        (0.0, rgb(225, 248, 255, 52)), (0.30, rgb(160, 225, 255, 10)),
        (0.68, rgb(135, 205, 255, 12)), (1.0, rgb(190, 235, 255, 36)),
    ], 55.0))
    glow(p, 26.0, 2.0, 130.0, rgb(232, 252, 255), 38)
    glow(p, w - 20.0, total_h * 0.16, 115.0, rgb(140, 222, 255), 28)
    glow(p, w * 0.62, total_h + 12.0, 108.0, rgb(180, 170, 255), 18)
    # 两处切面三角：左上冷白、右下淡紫
    p.setPen(Qt.NoPen)
    p.setBrush(lin_grad(rect, [(0.0, rgb(255, 255, 255, 36)), (1.0, rgb(255, 255, 255, 0))], 35.0))
    p.drawPolygon(QPolygonF([QPointF(0, 0), QPointF(w * 0.36, 0), QPointF(0, total_h * 0.58)]))
    p.setBrush(lin_grad(rect, [(0.0, rgb(195, 180, 255, 0)), (1.0, rgb(195, 180, 255, 30))], 35.0))
    p.drawPolygon(QPolygonF([QPointF(w, total_h), QPointF(w * 0.60, total_h), QPointF(w, total_h * 0.42)]))
    # 斜向冰晶光束
    streak = QPainterPath()
    streak.moveTo(w * 0.16, -4.0)
    streak.lineTo(w * 0.30, -4.0)
    streak.lineTo(w * 0.05, total_h + 4.0)
    streak.lineTo(-w * 0.09, total_h + 4.0)
    streak.closeSubpath()
    p.setBrush(lin_grad(rect, [(0.0, rgb(255, 255, 255, 0)), (0.5, rgb(255, 255, 255, 24)),
                               (1.0, rgb(255, 255, 255, 0))], 60.0))
    p.drawPath(streak)
    p.setOpacity(0.55)
    p.drawImage(0, 0, _frost())
    p.restore()

    _frame_edge_glow(p, outer_p, ((15.0, rgb(170, 235, 255, 17)), (7.5, rgb(210, 248, 255, 28)),
                                  (3.2, rgb(245, 255, 255, 44))))
    _frame_grad_stroke(p, outer_p, rect, [
        (0.0, rgb(255, 255, 255, 246)), (0.35, rgb(185, 240, 255, 182)),
        (0.70, rgb(130, 205, 255, 124)), (1.0, rgb(225, 245, 255, 192)),
    ], 45.0, 1.55)
    _frame_grad_stroke(p, inner_p, rect, [
        (0.0, rgb(255, 255, 255, 138)), (0.55, rgb(190, 238, 255, 52)), (1.0, rgb(255, 255, 255, 16)),
    ], 45.0, 1.05)
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    for cx, cy, s, a in ((w - 30.0, 14.0, 5.0, 150), (24.0, total_h - 18.0, 3.5, 110)):
        p.setPen(QPen(rgb(245, 253, 255, a), 0.95))
        p.drawLine(QPointF(cx - s, cy), QPointF(cx + s, cy))
        p.drawLine(QPointF(cx, cy - s), QPointF(cx, cy + s))
    p.restore()
    _frame_spec_and_shadow(p, outer_p, total_h, w,
                           [(0.0, rgb(255, 255, 255, 142)), (1.0, rgb(255, 255, 255, 0))],
                           rgb(220, 248, 255, 30), shadow=(4, 12, 28))


def _paint_warm_amber(p: QPainter, total_h: float, w: float, bg_opacity: float) -> None:
    """暖金琉璃：香槟金/琥珀柔光罩层 + 双层鎏金细边。"""
    outer, outer_p, inner, inner_p = _frame_geometry(total_h, w)
    rect = QRectF(0, 0, w, total_h)
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    fill_rect(p, outer, lin_grad(outer, [
        (0.0, rgb(255, 235, 190, 54)), (0.38, rgb(255, 205, 130, 10)),
        (0.76, rgb(255, 185, 110, 16)), (1.0, rgb(255, 215, 150, 38)),
    ], 55.0))
    glow(p, 26.0, 2.0, 130.0, rgb(255, 240, 210), 40)
    glow(p, w - 22.0, total_h * 0.15, 110.0, rgb(255, 205, 120), 28)
    glow(p, w * 0.72, total_h + 12.0, 105.0, rgb(255, 150, 120), 20)
    p.setOpacity(0.45)
    p.drawImage(0, 0, _frost())
    p.restore()

    _frame_edge_glow(p, outer_p, ((15.0, rgb(255, 225, 170, 18)), (7.5, rgb(255, 235, 195, 30)),
                                  (3.2, rgb(255, 245, 220, 44))))
    # 内侧第二道细金线
    _frame_grad_stroke(p, rounded_path(inflate(outer, -6.2), 14.0), rect, [
        (0.0, rgb(255, 236, 190, 88)), (0.5, rgb(255, 210, 140, 42)), (1.0, rgb(255, 230, 176, 72)),
    ], 45.0, 0.8)
    _frame_grad_stroke(p, outer_p, rect, [
        (0.0, rgb(255, 248, 225, 246)), (0.36, rgb(255, 225, 165, 186)),
        (0.72, rgb(235, 170, 85, 138)), (1.0, rgb(255, 230, 180, 198)),
    ], 45.0, 1.55)
    _frame_grad_stroke(p, inner_p, rect, [
        (0.0, rgb(255, 250, 232, 148)), (0.55, rgb(255, 222, 160, 54)), (1.0, rgb(255, 238, 204, 18)),
    ], 45.0, 1.05)
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    # 四角小弧金丝
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(rgb(255, 226, 168, 110), 1.0))
    p.drawArc(QRectF(9.0, 9.0, 38.0, 38.0), 44 * 16, 72 * 16)
    p.drawArc(QRectF(w - 47.0, total_h - 47.0, 38.0, 38.0), 224 * 16, 72 * 16)
    p.restore()
    _frame_spec_and_shadow(p, outer_p, total_h, w,
                           [(0.0, rgb(255, 250, 228, 146)), (1.0, rgb(255, 250, 228, 0))],
                           rgb(255, 218, 150, 32), shadow=(22, 12, 4))


def _paint_cyber_neon(p: QPainter, total_h: float, w: float, bg_opacity: float) -> None:
    """赛博霓虹：深色玻璃 + 青蓝/霓虹粉双色发光线 + 四角 HUD 折角。"""
    from ..hud_motion import glass_alpha_for

    alpha = glass_alpha_for(bg_opacity, 74)
    outer, outer_p, inner, inner_p = _frame_geometry(total_h, w)
    rect = QRectF(0, 0, w, total_h)
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    if alpha > 0:
        p.fillRect(outer, lin_grad(outer, [
            (0.0, rgb(14, 26, 54, min(255, int(round(alpha * 1.10))))),
            (0.5, rgb(8, 14, 32, alpha)),
            (1.0, rgb(26, 10, 42, max(0, int(round(alpha * 0.86))))),
        ], 60.0))
    glow(p, 24.0, 2.0, 130.0, rgb(56, 232, 255), 42)
    glow(p, w - 18.0, total_h - 2.0, 130.0, rgb(244, 114, 182), 42)
    p.restore()

    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    p.setBrush(Qt.NoBrush)
    for width, a in ((16.0, 16), (7.0, 28)):
        g = lin_grad(rect, [(0.0, rgb(56, 232, 255, a)), (0.5, rgb(170, 150, 255, a)),
                            (1.0, rgb(244, 114, 182, a))], 45.0)
        p.setPen(QPen(QBrush(g), width))
        p.drawPath(outer_p)
    p.restore()

    _frame_grad_stroke(p, outer_p, rect, [
        (0.0, rgb(120, 244, 255, 238)), (0.45, rgb(225, 246, 255, 232)),
        (0.72, rgb(255, 188, 228, 220)), (1.0, rgb(244, 114, 182, 238)),
    ], 45.0, 1.7)
    _frame_grad_stroke(p, inner_p, rect, [
        (0.0, rgb(120, 244, 255, 92)), (0.5, rgb(255, 255, 255, 40)), (1.0, rgb(255, 150, 214, 92)),
    ], 45.0, 1.0)
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    # 左上青蓝折角 / 右下霓虹粉折角
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(rgb(120, 244, 255, 170), 1.35))
    p.drawLine(QPointF(16.0, 28.0), QPointF(16.0, 16.0))
    p.drawLine(QPointF(16.0, 16.0), QPointF(28.0, 16.0))
    p.setPen(QPen(rgb(255, 150, 214, 170), 1.35))
    p.drawLine(QPointF(w - 16.0, total_h - 28.0), QPointF(w - 16.0, total_h - 16.0))
    p.drawLine(QPointF(w - 16.0, total_h - 16.0), QPointF(w - 28.0, total_h - 16.0))
    # 顶部扫描短线
    line = QRectF(34.0, 7.5, w - 68.0, 1.0)
    p.setPen(Qt.NoPen)
    p.fillRect(line, lin_grad(line, [
        (0.0, rgb(56, 232, 255, 0)), (0.3, rgb(150, 246, 255, 130)),
        (0.7, rgb(255, 180, 224, 120)), (1.0, rgb(244, 114, 182, 0)),
    ], 0.0))
    p.restore()


def _paint_frosted_glass(p: QPainter, total_h: float, w: float, bg_opacity: float) -> None:
    """毛玻璃（轻量磨砂版，Qt 自绘，不启用系统 Acrylic，避免低 alpha 黑底板）。

    - 纯透（bg_opacity=0）：不铺任何底色（transparent），只保留极淡边缘微光与发丝描边；
    - 半透（bg_opacity>0）：底色上限严格为 rgba(18,24,38,0.16)≈alpha 41，随不透明度线性淡入，
      叠加低强度磨砂颗粒/顶部柔光/玻璃高光；外发光不裁剪在圆角内（挂在外层），避免露出方形黑框。
    """
    from ..hud_motion import glass_alpha_for

    alpha = glass_alpha_for(bg_opacity, 41)  # 0.16 × 255 ≈ 41
    k = alpha / 41.0 if alpha > 0 else 0.0
    outer, outer_p, inner, inner_p = _frame_geometry(total_h, w)
    rect = QRectF(0, 0, w, total_h)

    # 底色 + 磨砂雾面：全部裁进圆角路径；0% 时完全不画，中心保持透明
    if alpha > 0:
        p.save()
        p.setClipPath(outer_p, Qt.IntersectClip)
        p.fillRect(outer, rgb(18, 24, 38, alpha))
        # 低强度雾面：顶部柔白、底部冷反射（按不透明度等比缩放，不形成大片实色块）
        p.fillRect(outer, lin_grad(outer, [
            (0.0, rgb(238, 247, 255, int(round(16 * k)))),
            (0.35, rgb(214, 234, 255, int(round(4 * k)))),
            (0.70, rgb(200, 226, 255, 0)),
            (1.0, rgb(224, 240, 255, int(round(9 * k)))),
        ], 55.0))
        # 磨砂颗粒（很轻，只提供雾面质感，不压暗画面）
        p.setOpacity(0.36 * k)
        p.drawImage(0, 0, _frost())
        p.setOpacity(1.0)
        p.restore()

    # 外层柔光：只按窗口圆角外形裁剪（不裁进内层玻璃路径，相当于父层 drop-shadow），
# 淡淡晕在发丝边线外侧，四角保持透明、不会露出方形底框
    host_path = rounded_path(QRectF(0.0, 0.0, w, total_h), 20.0)
    p.save()
    p.setClipPath(host_path, Qt.IntersectClip)
    glow(p, 22.0, 2.0, 122.0, rgb(225, 244, 255), int(round(12 + 8 * k)))
    glow(p, w - 18.0, total_h - 4.0, 112.0, rgb(175, 222, 255), int(round(9 + 7 * k)))
    bloom_path = rounded_path(outer.adjusted(1.6, 1.6, -1.6, -1.6), 18.4)
    p.setBrush(Qt.NoBrush)
    for width, col in ((7.0, rgb(190, 235, 255, 10)), (3.4, rgb(216, 245, 255, 18))):
        p.setPen(QPen(col, width))
        p.drawPath(bloom_path)
    p.restore()

    # 玻璃发丝边线：任何不透明度都保留，0% 时只靠这层微光勾边
    rim_top = 208 if alpha > 0 else 176
    _frame_grad_stroke(p, outer_p, rect, [
        (0.0, rgb(252, 254, 255, rim_top)), (0.40, rgb(214, 238, 255, 150 if alpha > 0 else 124)),
        (0.72, rgb(164, 216, 250, 104 if alpha > 0 else 82)), (1.0, rgb(232, 246, 255, 162 if alpha > 0 else 132)),
    ], 45.0, 1.25)
    # 内侧倒角反光
    _frame_grad_stroke(p, inner_p, rect, [
        (0.0, rgb(255, 255, 255, int(round(90 + 34 * k)))), (0.55, rgb(230, 245, 255, 30)),
        (1.0, rgb(255, 255, 255, 14)),
    ], 45.0, 0.9)

    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    # 顶部一条极细镜面高光 + 底部冷白内反射
    fill_rect(p, QRectF(22.0, 1.2, w - 44.0, 3.2),
              lin_grad(QRectF(0, 1.0, w, 4.0), [(0.0, rgb(255, 255, 255, int(round(104 + 30 * k)))),
                                                (1.0, rgb(255, 255, 255, 0))], 90.0))
    fill_rect(p, QRectF(0.0, total_h - 10.0, w, 10.0),
              lin_grad(QRectF(0, total_h - 10.0, w, 10.0),
                       [(0.0, rgb(228, 244, 255, 0)),
                        (1.0, rgb(230, 246, 255, int(round(14 + 8 * k))))], 90.0))
    # 极轻内阴影（不铺满、不压暗中心）
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(rgb(6, 12, 24, 8 if alpha > 0 else 5), 7.0))
    p.drawPath(outer_p)
    p.restore()


def _paint_obsidian_metal(p: QPainter, total_h: float, w: float, bg_opacity: float) -> None:
    """黑曜金属：深色黑曜底板 + 斜向金属拉丝高光 + 冷银倒角。"""
    from ..hud_motion import glass_alpha_for

    alpha = glass_alpha_for(bg_opacity, 76)
    outer, outer_p, inner, inner_p = _frame_geometry(total_h, w)
    rect = QRectF(0, 0, w, total_h)
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    if alpha > 0:
        p.fillRect(outer, lin_grad(outer, [
            (0.0, rgb(28, 34, 48, alpha)), (0.5, rgb(9, 12, 20, alpha)),
            (1.0, rgb(24, 28, 40, max(0, int(round(alpha * 0.94))))),
        ], 70.0))
    # 斜向金属光带
    sheen = lin_grad(rect, [
        (0.0, rgb(255, 255, 255, 0)), (0.16, rgb(255, 255, 255, 34)),
        (0.28, rgb(255, 255, 255, 4)), (0.52, rgb(255, 255, 255, 0)),
        (0.78, rgb(255, 255, 255, 16)), (1.0, rgb(255, 255, 255, 0)),
    ], 58.0)
    p.fillRect(outer, sheen)
    glow(p, 22.0, 2.0, 120.0, rgb(190, 215, 245), 22)
    # 上下边缘细拉丝
    for i in range(4):
        y0 = 7.0 + i * 2.2
        p.setPen(QPen(rgb(255, 255, 255, 8 - i), 0.6))
        p.drawLine(QPointF(20.0, y0), QPointF(w - 20.0, y0))
        y1 = total_h - 7.0 - i * 2.2
        p.setPen(QPen(rgb(210, 230, 255, 7 - i), 0.6))
        p.drawLine(QPointF(20.0, y1), QPointF(w - 20.0, y1))
    p.restore()

    _frame_edge_glow(p, outer_p, ((14.0, rgb(180, 200, 225, 12)), (6.0, rgb(220, 235, 250, 24)),
                                  (2.5, rgb(245, 250, 255, 36))))
    _frame_grad_stroke(p, outer_p, rect, [
        (0.0, rgb(255, 255, 255, 235)), (0.30, rgb(170, 190, 215, 170)),
        (0.62, rgb(245, 250, 255, 190)), (1.0, rgb(120, 140, 165, 150)),
    ], 45.0, 1.8)
    _frame_grad_stroke(p, inner_p, rect, [
        (0.0, rgb(255, 255, 255, 150)), (0.5, rgb(180, 200, 225, 30)), (1.0, rgb(255, 255, 255, 12)),
    ], 45.0, 1.0)
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    # 四角小铆钉
    p.setPen(Qt.NoPen)
    for cx, cy in ((12.5, 12.5), (w - 12.5, 12.5), (12.5, total_h - 12.5), (w - 12.5, total_h - 12.5)):
        p.setBrush(rgb(20, 26, 36, 150))
        p.drawEllipse(QPointF(cx, cy), 2.3, 2.3)
        p.setBrush(rgb(230, 240, 252, 170))
        p.drawEllipse(QPointF(cx - 0.3, cy - 0.3), 1.1, 1.1)
    p.restore()
    _frame_spec_and_shadow(p, outer_p, total_h, w,
                           [(0.0, rgb(255, 255, 255, 150)), (1.0, rgb(255, 255, 255, 0))],
                           rgb(190, 210, 235, 24), shadow=(0, 2, 8))


def _paint_sakura_mist(p: QPainter, total_h: float, w: float, bg_opacity: float) -> None:
    """樱花粉雾：柔粉雾面玻璃 + 樱瓣微光与星点。"""
    outer, outer_p, inner, inner_p = _frame_geometry(total_h, w)
    rect = QRectF(0, 0, w, total_h)
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    fill_rect(p, outer, lin_grad(outer, [
        (0.0, rgb(255, 232, 244, 52)), (0.35, rgb(255, 205, 228, 10)),
        (0.70, rgb(250, 190, 220, 14)), (1.0, rgb(255, 215, 235, 36)),
    ], 55.0))
    glow(p, 24.0, 2.0, 130.0, rgb(255, 225, 240), 40)
    glow(p, w - 18.0, total_h * 0.16, 115.0, rgb(255, 190, 220), 30)
    glow(p, w * 0.78, total_h + 12.0, 110.0, rgb(230, 170, 230), 22)
    p.setOpacity(0.5)
    p.drawImage(0, 0, _frost())
    p.restore()

    _frame_edge_glow(p, outer_p, ((16.0, rgb(255, 220, 238, 18)), (8.0, rgb(255, 235, 245, 28)),
                                  (3.5, rgb(255, 247, 251, 42))))
    _frame_grad_stroke(p, outer_p, rect, [
        (0.0, rgb(255, 250, 253, 246)), (0.34, rgb(255, 196, 224, 182)),
        (0.70, rgb(242, 160, 202, 132)), (1.0, rgb(255, 230, 242, 194)),
    ], 45.0, 1.55)
    _frame_grad_stroke(p, inner_p, rect, [
        (0.0, rgb(255, 255, 255, 148)), (0.55, rgb(255, 214, 234, 52)), (1.0, rgb(255, 244, 249, 18)),
    ], 45.0, 1.05)
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    # 花瓣与小星点（只在边缘区域，避免干扰文字）
    petals = ((22.0, 13.0, 2.0), (46.0, 25.0, 1.2), (w - 34.0, 17.0, 2.1),
              (w - 22.0, 34.0, 1.1), (w - 44.0, total_h - 15.0, 1.6),
              (34.0, total_h - 17.0, 1.5), (18.0, total_h - 32.0, 1.0))
    for cx, cy, s in petals:
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(255, 246, 251, 152))
        p.drawEllipse(QPointF(cx, cy), s * 1.5, s * 0.95)
        p.setBrush(rgb(255, 196, 224, 96))
        p.drawEllipse(QPointF(cx + s * 0.8, cy - s * 0.35), s * 0.85, s * 0.6)
    p.restore()
    _frame_spec_and_shadow(p, outer_p, total_h, w,
                           [(0.0, rgb(255, 252, 254, 146)), (1.0, rgb(255, 252, 254, 0))],
                           rgb(255, 214, 234, 30), shadow=(26, 8, 20))


def _paint_aurora_iridescent(p: QPainter, total_h: float, w: float, bg_opacity: float) -> None:
    """极光幻彩：深色底 + 青绿/蓝紫/粉极光带与虹彩描边。"""
    from ..hud_motion import glass_alpha_for

    alpha = glass_alpha_for(bg_opacity, 58)
    outer, outer_p, inner, inner_p = _frame_geometry(total_h, w)
    rect = QRectF(0, 0, w, total_h)
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    if alpha > 0:
        p.fillRect(outer, lin_grad(outer, [
            (0.0, rgb(8, 26, 38, alpha)), (0.45, rgb(10, 20, 45, alpha)),
            (1.0, rgb(24, 14, 46, max(0, int(round(alpha * 0.95))))),
        ], 60.0))
    glow(p, 22.0, 2.0, 130.0, rgb(70, 255, 210), 38)
    glow(p, w - 16.0, total_h * 0.12, 120.0, rgb(70, 190, 255), 32)
    glow(p, w * 0.72, total_h + 10.0, 115.0, rgb(170, 110, 255), 36)
    glow(p, w - 12.0, total_h * 0.62, 95.0, rgb(255, 120, 205), 24)
    # 两道极光带（三次贝塞尔曲线）
    ribbons = (
        (QPointF(-8.0, total_h * 0.42), QPointF(w * 0.28, -4.0),
         QPointF(w * 0.56, total_h * 0.62), QPointF(w + 10.0, total_h * 0.16), 26, 12.0),
        (QPointF(-8.0, total_h * 0.84), QPointF(w * 0.32, total_h * 0.46),
         QPointF(w * 0.64, total_h * 1.02), QPointF(w + 10.0, total_h * 0.60), 20, 9.0),
    )
    for p0, c1, c2, p3, a, lw in ribbons:
        path = QPainterPath()
        path.moveTo(p0)
        path.cubicTo(c1, c2, p3)
        p.setBrush(Qt.NoBrush)
        g = lin_grad(rect, [
            (0.0, rgb(80, 255, 205, 0)), (0.32, rgb(80, 255, 205, a)),
            (0.62, rgb(90, 200, 255, a)), (0.86, rgb(180, 110, 255, a)),
            (1.0, rgb(255, 130, 210, 0)),
        ], 10.0)
        p.setPen(QPen(QBrush(g), lw))
        p.drawPath(path)
        p.setPen(QPen(QBrush(g), max(3.0, lw * 0.35)))
        p.drawPath(path)
    p.restore()

    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    p.setBrush(Qt.NoBrush)
    for width, a in ((16.0, 17), (7.5, 27), (3.4, 42)):
        g = lin_grad(rect, [
            (0.0, rgb(80, 255, 205, a)), (0.35, rgb(80, 210, 255, a)),
            (0.68, rgb(170, 120, 255, a)), (1.0, rgb(255, 130, 210, a)),
        ], 45.0)
        p.setPen(QPen(QBrush(g), width))
        p.drawPath(outer_p)
    p.restore()

    _frame_grad_stroke(p, outer_p, rect, [
        (0.0, rgb(160, 255, 228, 240)), (0.32, rgb(140, 224, 255, 205)),
        (0.64, rgb(196, 166, 255, 220)), (0.86, rgb(255, 166, 220, 205)),
        (1.0, rgb(255, 226, 172, 220)),
    ], 45.0, 1.65)
    _frame_grad_stroke(p, inner_p, rect, [
        (0.0, rgb(170, 255, 230, 128)), (0.35, rgb(160, 228, 255, 72)),
        (0.68, rgb(205, 178, 255, 78)), (1.0, rgb(255, 182, 228, 112)),
    ], 45.0, 1.0)
    _frame_spec_and_shadow(p, outer_p, total_h, w,
                           [(0.0, rgb(225, 255, 248, 138)), (0.55, rgb(255, 255, 255, 38)),
                            (1.0, rgb(255, 255, 255, 0))],
                           rgb(195, 170, 255, 26), shadow=(4, 8, 28))


def _paint_midnight_gold(p: QPainter, total_h: float, w: float, bg_opacity: float) -> None:
    """暗夜鎏金：深海军蓝底 + 香槟金双层描边与顶部菱形金饰。"""
    from ..hud_motion import glass_alpha_for

    alpha = glass_alpha_for(bg_opacity, 76)
    outer, outer_p, inner, inner_p = _frame_geometry(total_h, w)
    rect = QRectF(0, 0, w, total_h)
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    if alpha > 0:
        p.fillRect(outer, lin_grad(outer, [
            (0.0, rgb(16, 22, 38, alpha)), (0.5, rgb(7, 11, 22, alpha)),
            (1.0, rgb(20, 16, 26, max(0, int(round(alpha * 0.96))))),
        ], 65.0))
    glow(p, 20.0, 2.0, 120.0, rgb(255, 214, 140), 24)
    glow(p, w - 18.0, total_h * 0.3, 105.0, rgb(190, 160, 100), 16)
    p.restore()

    _frame_edge_glow(p, outer_p, ((14.0, rgb(255, 220, 150, 12)), (6.0, rgb(255, 230, 178, 22)),
                                  (2.5, rgb(255, 242, 206, 34))))
    # 内侧细金线
    _frame_grad_stroke(p, rounded_path(inflate(outer, -5.6), 14.5), rect, [
        (0.0, rgb(255, 232, 184, 86)), (0.5, rgb(226, 182, 108, 38)), (1.0, rgb(255, 226, 172, 78)),
    ], 45.0, 0.8)
    _frame_grad_stroke(p, outer_p, rect, [
        (0.0, rgb(255, 240, 205, 242)), (0.35, rgb(226, 186, 110, 204)),
        (0.72, rgb(170, 130, 70, 156)), (1.0, rgb(250, 220, 160, 212)),
    ], 45.0, 1.6)
    _frame_grad_stroke(p, inner_p, rect, [
        (0.0, rgb(255, 240, 210, 120)), (0.5, rgb(220, 180, 110, 32)), (1.0, rgb(255, 228, 180, 14)),
    ], 45.0, 0.95)
    p.save()
    p.setClipPath(outer_p, Qt.IntersectClip)
    # 顶部中央菱形金饰 + 两侧细金线
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(rgb(255, 224, 168, 118), 0.9))
    p.drawLine(QPointF(24.0, 9.0), QPointF(w * 0.5 - 14.0, 9.0))
    p.drawLine(QPointF(w * 0.5 + 14.0, 9.0), QPointF(w - 24.0, 9.0))
    cx, cy = w * 0.5, 9.0
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(255, 230, 180, 190))
    p.drawPolygon(QPolygonF([QPointF(cx, cy - 3.6), QPointF(cx + 3.6, cy),
                             QPointF(cx, cy + 3.6), QPointF(cx - 3.6, cy)]))
    p.setBrush(rgb(255, 248, 226, 150))
    p.drawEllipse(QPointF(cx, cy), 1.0, 1.0)
    # 底部两侧细金线
    p.setPen(QPen(rgb(230, 190, 120, 88), 0.8))
    p.drawLine(QPointF(28.0, total_h - 9.0), QPointF(w * 0.5 - 8.0, total_h - 9.0))
    p.drawLine(QPointF(w * 0.5 + 8.0, total_h - 9.0), QPointF(w - 28.0, total_h - 9.0))
    p.restore()
    _frame_spec_and_shadow(p, outer_p, total_h, w,
                           [(0.0, rgb(255, 244, 214, 132)), (1.0, rgb(255, 244, 214, 0))],
                           rgb(244, 206, 140, 24), shadow=(0, 2, 10))


_FRAME_STYLE_PAINTERS = {
    2: _paint_ice_crystal,
    3: _paint_warm_amber,
    4: _paint_cyber_neon,
    5: _paint_frosted_glass,
    6: _paint_obsidian_metal,
    7: _paint_sakura_mist,
    8: _paint_aurora_iridescent,
    9: _paint_midnight_gold,
}


def paint_outer_frame(p: QPainter, total_h: float, w: float = 320.0, bg_opacity: float = 100.0,
                      legacy: bool = True, style: int | None = None) -> None:
    """绘制主界面外框。

    style 缺省时按旧参数 legacy 映射（True→0 原版玻璃，False→1 极简发丝）；
    style=0..9 对应 config.settings.FRAME_STYLE_NAMES 中的 10 种边框样式。
    """
    if style is None:
        idx = 0 if legacy else 1
    else:
        try:
            idx = int(style)
        except Exception:
            idx = 0
    idx = max(0, min(FRAME_STYLE_COUNT - 1, idx))
    if idx == 0:
        _paint_legacy_outer_frame(p, total_h, w)
    elif idx == 1:
        _paint_hud_outer_frame(p, total_h, w, bg_opacity)
    else:
        painter = _FRAME_STYLE_PAINTERS.get(idx, _paint_legacy_outer_frame)
        if idx in _FRAME_STYLE_PAINTERS:
            painter(p, total_h, w, bg_opacity)
        else:
            painter(p, total_h, w)


_OUTER_FRAME_CACHE: dict[tuple[int, int, int, int, int], QPixmap] = {}
_OUTER_FRAME_CACHE_MAX = 24


def outer_frame_pixmap(w: float, total_h: float, dpr: float = 1.0, bg_opacity: float = 100.0,
                       legacy: bool = True, style: int | None = None) -> QPixmap:
    """外框按 (尺寸, DPR, 背景不透明度, 外框样式) 缓存成 QPixmap。"""
    ratio = max(1.0, float(dpr or 1.0))
    try:
        op_key = int(round(max(0.0, min(100.0, float(bg_opacity)))))
    except Exception:
        op_key = 100
    if style is None:
        resolved_style = 0 if legacy else 1
    else:
        try:
            resolved_style = int(style)
        except Exception:
            resolved_style = 0
    resolved_style = max(0, min(FRAME_STYLE_COUNT - 1, resolved_style))
    key = (int(round(float(w))), int(round(float(total_h))), int(round(ratio * 100)), op_key, resolved_style)
    cached = _OUTER_FRAME_CACHE.get(key)
    if cached is not None and not cached.isNull():
        return cached
    pix = QPixmap(max(1, int(round(float(w) * ratio))), max(1, int(round(float(total_h) * ratio))))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.transparent)
    pp = QPainter(pix)
    pp.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True)
    pp.scale(ratio, ratio)
    paint_outer_frame(pp, float(total_h), float(w), float(op_key), style=resolved_style)
    pp.end()
    if len(_OUTER_FRAME_CACHE) >= _OUTER_FRAME_CACHE_MAX:
        _OUTER_FRAME_CACHE.pop(next(iter(_OUTER_FRAME_CACHE)))
    _OUTER_FRAME_CACHE[key] = pix
    return pix


def page_frame_sync_enabled(cfg, scope: str = "panel") -> bool:
    """按开关作用域读取是否同步主界面边框：settings=「设置」开关，panel=「功能设置」开关。"""
    if cfg is None:
        return False
    if scope == "settings":
        if hasattr(cfg, "frame_sync_settings"):
            return bool(getattr(cfg, "frame_sync_settings", False))
        return bool(getattr(cfg, "frame_sync_all", False))
    if scope == "panel":
        if hasattr(cfg, "frame_sync_panel"):
            return bool(getattr(cfg, "frame_sync_panel", False))
        return bool(getattr(cfg, "frame_sync_all", False))
    return (bool(getattr(cfg, "frame_sync_settings", False))
            or bool(getattr(cfg, "frame_sync_panel", False)))


def paint_page_outer_frame(p: QPainter, w: float, h: float, cfg, dpr: float = 1.0, *,
                           scope: str = "panel") -> bool:
    """对应开关开启时，给设置页/监测面板/任务页叠加与主界面一致的外框。

    scope="settings" 对应「设置」开关；scope="panel" 对应「功能设置」开关（监测面板与任务页）。
    仅当对应开关为 True 时绘制；返回是否实际绘制。
    带外框的页面须在调用前恢复自身的圆角裁剪（不能把外框裁进旧 clip 里）。
    """
    if not page_frame_sync_enabled(cfg, scope):
        return False
    frame_on = bool(getattr(cfg, "frame_on", True))
    style = int(getattr(cfg, "frame_style", 0)) if frame_on else 1
    style = max(0, min(FRAME_STYLE_COUNT - 1, style))
    bg_op = float(getattr(cfg, "bg_opacity", 100))
    p.drawPixmap(0, 0, outer_frame_pixmap(float(w), float(h), dpr, bg_op, style=style))
    return True


def render_frame_style_preview(style: int, size: QSize = QSize(94, 44)) -> QPixmap:
    """为调律窗「主界面边框」样式卡渲染缩略图：小尺寸实测外框，线条在卡片上仍清晰可辨。"""
    sw, sh = 141, 66
    img = QImage(sw, sh, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    pp = QPainter(img)
    pp.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True)
    sample = QRectF(0, 0, sw, sh)
    pp.fillRect(sample, lin_grad(sample, [
        (0.0, rgb(22, 66, 92)), (0.5, rgb(46, 38, 92)), (1.0, rgb(96, 34, 68)),
    ], 50.0))
    glow(pp, 28.0, 8.0, 68.0, rgb(90, 210, 235), 135)
    glow(pp, 116.0, 58.0, 66.0, rgb(246, 124, 184), 135)
    glow(pp, 72.0, 30.0, 52.0, rgb(255, 214, 156), 95)
    paint_outer_frame(pp, float(sh), float(sw), 100.0, style=style)
    pp.end()
    return QPixmap.fromImage(img.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation))


# ----------------------------------------------------------------------
# DrawGlassPreviewBg（玻璃材质预览底板）
# ----------------------------------------------------------------------
def draw_glass_preview_bg(p: QPainter, r: QRectF) -> None:
    lb = lin_grad(r, [
        (0.0, rgb(22, 48, 110)),
        (0.28, rgb(76, 82, 188)),
        (0.58, rgb(178, 102, 190)),
        (0.82, rgb(244, 150, 130)),
        (1.0, rgb(255, 208, 150)),
    ], 55.0)
    fill_rect(p, r, lb)
    # 太阳柔光
    sx, sy, sr = r.x() + r.width() * 0.58, r.y() + r.height() * 0.10, r.height() * 0.56
    g = QRadialGradient(QPointF(sx + sr / 2, sy + sr / 2), sr / 2)
    g.setColorAt(0.0, rgb(255, 236, 190, 235))
    g.setColorAt(1.0, rgb(255, 180, 120, 0))
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(g))
    p.drawEllipse(QRectF(sx, sy, sr, sr))
    p.restore()
    # 山峦
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(18, 22, 58, 150))
    p.drawPolygon(_pts([
        (r.x(), r.bottom()), (r.x(), r.y() + r.height() * 0.72),
        (r.x() + r.width() * 0.18, r.y() + r.height() * 0.54),
        (r.x() + r.width() * 0.36, r.y() + r.height() * 0.76),
        (r.x() + r.width() * 0.56, r.y() + r.height() * 0.58),
        (r.right(), r.y() + r.height() * 0.82), (r.right(), r.bottom()),
    ]))
    p.setBrush(rgb(10, 14, 42, 120))
    p.drawPolygon(_pts([
        (r.x(), r.bottom()), (r.x() + r.width() * 0.28, r.y() + r.height() * 0.78),
        (r.x() + r.width() * 0.55, r.y() + r.height() * 0.88),
        (r.x() + r.width() * 0.78, r.y() + r.height() * 0.70),
        (r.right(), r.y() + r.height() * 0.88), (r.right(), r.bottom()),
    ]))
    p.setBrush(rgb(230, 236, 255, 96))
    p.drawPolygon(_pts([
        (r.x() + r.width() * 0.56, r.y() + r.height() * 0.58),
        (r.x() + r.width() * 0.62, r.y() + r.height() * 0.50),
        (r.x() + r.width() * 0.66, r.y() + r.height() * 0.60),
    ]))
    p.restore()


def _pts(seq):
    from PySide6.QtGui import QPolygonF
    return QPolygonF([QPointF(x, y) for x, y in seq])


# ----------------------------------------------------------------------
# DrawBgMaterial：0 默认深空渐变 / 1 玻璃 / 2 金属 / 3 碳纤维 / 4 珠光
# ----------------------------------------------------------------------
def draw_bg_material(p: QPainter, rect: QRectF, style: int, preview: bool, tt: float = 0.0) -> None:
    style = max(0, min(4, int(style)))
    if style == 0:
        lb = lin_grad(rect, [(0.0, rgb(5, 9, 20)), (0.5, rgb(12, 17, 44)), (1.0, rgb(9, 8, 26))], 35.0)
        fill_rect(p, rect, lb)
        glow(p, rect.x() + rect.width() * 0.08, rect.y(), rect.width() * 0.55, rgb(56, 232, 255), 64)
        glow(p, rect.x() + rect.width() * 0.92, rect.y() + rect.height() * 0.22, rect.width() * 0.48, rgb(168, 85, 247), 52)
        glow(p, rect.x() + rect.width() * 0.72, rect.bottom() + 12.0, rect.width() * 0.45, rgb(236, 72, 153), 40)
        p.save()
        p.setPen(QPen(rgb(255, 255, 255, 8), 1.0))
        y = rect.y() + 1.0
        while y < rect.bottom():
            p.drawLine(QPointF(rect.x(), y), QPointF(rect.right(), y))
            y += 4.0
        p.restore()
        return

    p.save()
    p.setClipRect(rect, Qt.IntersectClip)
    if style == 1:
        if preview:
            draw_glass_preview_bg(p, rect)
        gt1 = rgb(238, 249, 255, 26) if preview else rgb(9, 20, 36)
        gt2 = rgb(165, 218, 248, 16) if preview else rgb(15, 32, 53)
        gt3 = rgb(220, 242, 255, 32) if preview else rgb(10, 23, 41)
        fill_rect(p, rect, lin_grad(rect, [(0.0, gt1), (0.52, gt2), (1.0, gt3)], 55.0))
        top_veil = lin_grad(rect, [(0.0, rgb(235, 250, 255, 22 if preview else 20)), (1.0, rgb(235, 250, 255, 0))], 72.0)
        fill_rect(p, rect, top_veil)
        sh = lin_grad(rect, [
            (0.0, rgb(255, 255, 255, 0)),
            (0.18, rgb(255, 255, 255, 56 if preview else 18)),
            (0.38, rgb(255, 255, 255, 14 if preview else 4)),
            (0.46, rgb(255, 255, 255, 78 if preview else 24)),
            (0.53, rgb(255, 255, 255, 26 if preview else 8)),
            (1.0, rgb(255, 255, 255, 0)),
        ], 24.0)
        fill_rect(p, rect, sh)
        p.save()
        p.setPen(QPen(rgb(255, 255, 255, 120 if preview else 48), 1.1 if preview else 1.0))
        p.drawLine(QPointF(rect.x() + rect.width() * 0.20, rect.bottom()), QPointF(rect.x() + rect.width() * 0.46, rect.y()))
        p.setPen(QPen(rgb(255, 255, 255, 190 if preview else 92), 1.0))
        p.drawLine(QPointF(rect.x() + 2.0, rect.y() + 1.0), QPointF(rect.right() - 2.0, rect.y() + 1.0))
        p.setPen(QPen(rgb(150, 230, 255, 110 if preview else 58), 1.0))
        p.drawLine(QPointF(rect.x() + 2.0, rect.bottom() - 1.0), QPointF(rect.right() - 2.0, rect.bottom() - 1.0))
        p.restore()
    elif style == 2:
        mb = lin_grad(rect, [
            (0.0, rgb(5, 8, 13)), (0.12, rgb(12, 18, 26)), (0.26, rgb(22, 31, 42)),
            (0.37, rgb(34, 46, 59)), (0.44, rgb(52, 66, 82)), (0.50, rgb(30, 42, 56)),
            (0.62, rgb(14, 21, 31)), (0.76, rgb(7, 11, 17)), (0.89, rgb(18, 26, 36)),
            (1.0, rgb(30, 41, 54)),
        ], 22.0)
        fill_rect(p, rect, mb)
        cross = lin_grad(rect, [
            (0.0, rgb(255, 255, 255, 0)), (0.14, rgb(255, 255, 255, 28 if preview else 14)),
            (0.30, rgb(255, 255, 255, 0)), (0.44, rgb(220, 240, 255, 18 if preview else 8)),
            (0.60, rgb(255, 255, 255, 0)), (0.78, rgb(255, 255, 255, 14 if preview else 7)),
            (1.0, rgb(255, 255, 255, 0)),
        ], 118.0)
        fill_rect(p, rect, cross)
        lines = 34 if preview else 110
        p.save()
        for i in range(lines):
            y = rect.y() + (i + 0.5) * rect.height() / lines
            hv = _decor_hash(i * 17 + 3)
            a = 6 + int(hv * (20 if preview else 13))
            p.setPen(QPen(rgb(242, 248, 255, a), 0.55 if preview else 0.62))
            p.drawLine(QPointF(rect.x(), y), QPointF(rect.right(), y))
            if i % 6 == 0:
                p.setPen(QPen(rgb(0, 4, 12, 12), 0.7))
                p.drawLine(QPointF(rect.x(), y + 0.65), QPointF(rect.right(), y + 0.65))
            if hv > 0.78:
                p.setPen(QPen(rgb(235, 246, 255, 30 if preview else 18), 0.7))
                p.drawLine(QPointF(rect.x() + rect.width() * (0.08 + hv * 0.30), y),
                           QPointF(rect.right() - rect.width() * (0.08 + (1.0 - hv) * 0.34), y))
        p.restore()
        sh = lin_grad(rect, [
            (0.0, rgb(255, 255, 255, 0)), (0.42, rgb(255, 255, 255, 34 if preview else 22)),
            (0.455, rgb(246, 252, 255, 58 if preview else 28)), (0.49, rgb(214, 234, 255, 24 if preview else 10)),
            (1.0, rgb(255, 255, 255, 0)),
        ], 22.0)
        fill_rect(p, rect, sh)
        glow(p, rect.x() + rect.width() * 0.30, rect.y() + rect.height() * 0.30, rect.width() * 0.30,
             QColor(255, 255, 255), 26 if preview else 14)
        p.save()
        p.setPen(QPen(rgb(248, 252, 255, 150 if preview else 105), 1.0))
        p.drawLine(QPointF(rect.x(), rect.y() + 0.8), QPointF(rect.right(), rect.y() + 0.8))
        p.setPen(QPen(rgb(210, 236, 255, 74), 1.0))
        p.drawLine(QPointF(rect.right() - 0.8, rect.y()), QPointF(rect.right() - 0.8, rect.bottom()))
        p.setPen(QPen(rgb(3, 6, 12, 150), 1.5 if preview else 1.8))
        p.drawLine(QPointF(rect.x(), rect.bottom() - 1.0), QPointF(rect.right(), rect.bottom() - 1.0))
        p.setPen(QPen(rgb(255, 255, 255, 58), 1.0))
        p.drawLine(QPointF(rect.x() + 0.8, rect.y()), QPointF(rect.x() + 0.8, rect.bottom()))
        p.restore()
    elif style == 3:
        fill_rect(p, rect, rgb(6, 8, 12))
        cell = 6.4 if preview else 9.4
        cols = int(math.ceil(rect.width() / cell)) + 2
        rows = int(math.ceil(rect.height() / cell)) + 2
        p.save()
        for gy in range(-1, rows):
            for gx in range(-1, cols):
                phase = ((gx - gy) % 4 + 4) % 4
                warp = phase < 2
                cr = QRectF(rect.x() + gx * cell - 0.35, rect.y() + gy * cell - 0.35, cell + 0.7, cell + 0.7)
                c_dark = rgb(6, 8, 12)
                c_mid = rgb(46, 56, 70) if warp else rgb(35, 44, 57)
                fill_rect(p, cr, lin_grad(cr, [(0.0, c_dark), (0.48, c_mid), (1.0, c_dark)], 90.0 if warp else 0.0))
                p.setPen(QPen(rgb(4, 6, 10, 46), 0.5))
                for k in (1, 2):
                    if warp:
                        fy = cr.y() + cr.height() * (k / 3.0)
                        p.drawLine(QPointF(cr.x(), fy), QPointF(cr.right(), fy))
                    else:
                        fx = cr.x() + cr.width() * (k / 3.0)
                        p.drawLine(QPointF(fx, cr.y()), QPointF(fx, cr.bottom()))
        p.restore()
        coat = lin_grad(rect, [
            (0.0, rgb(255, 255, 255, 0)), (0.20, rgb(235, 248, 255, 36 if preview else 20)),
            (0.35, rgb(255, 255, 255, 0)), (0.42, rgb(245, 252, 255, 72 if preview else 42)),
            (0.47, rgb(255, 255, 255, 12 if preview else 6)), (0.70, rgb(200, 232, 255, 26 if preview else 14)),
            (1.0, rgb(255, 255, 255, 0)),
        ], 28.0)
        fill_rect(p, rect, coat)
        glow(p, rect.x() + rect.width() * 0.78, rect.bottom() + rect.height() * 0.06, rect.width() * 0.40,
             rgb(120, 200, 255), 34 if preview else 22)
        p.save()
        p.setPen(QPen(rgb(225, 242, 255, 150 if preview else 88), 1.0))
        p.drawLine(QPointF(rect.x() + 2.0, rect.y() + 1.0), QPointF(rect.right() - 2.0, rect.y() + 1.0))
        p.setPen(QPen(rgb(100, 145, 190, 92 if preview else 52), 1.0))
        p.drawLine(QPointF(rect.x() + 2.0, rect.bottom() - 1.0), QPointF(rect.right() - 2.0, rect.bottom() - 1.0))
        p.restore()
    else:
        base_b = lin_grad(rect, [
            (0.0, rgb(9, 13, 28)), (0.24, rgb(18, 23, 46)), (0.50, rgb(26, 30, 58)),
            (0.76, rgb(18, 30, 49)), (1.0, rgb(11, 19, 36)),
        ], 36.0)
        fill_rect(p, rect, base_b)
        band = lin_grad(rect, [
            (0.0, rgb(160, 220, 255, 0)), (0.12, rgb(140, 220, 255, 90 if preview else 66)),
            (0.26, rgb(190, 175, 255, 38 if preview else 26)), (0.39, rgb(255, 175, 225, 112 if preview else 84)),
            (0.52, rgb(160, 240, 255, 40 if preview else 28)), (0.64, rgb(255, 220, 185, 80 if preview else 58)),
            (0.77, rgb(180, 170, 255, 68 if preview else 48)), (0.90, rgb(160, 235, 255, 30 if preview else 18)),
            (1.0, rgb(180, 220, 255, 0)),
        ], 34.0)
        fill_rect(p, rect, band)
        cross = lin_grad(rect, [
            (0.0, rgb(235, 245, 255, 0)), (0.26, rgb(235, 245, 255, 30 if preview else 18)),
            (0.46, rgb(235, 245, 255, 0)), (0.70, rgb(190, 225, 255, 22 if preview else 12)),
            (1.0, rgb(235, 245, 255, 0)),
        ], 122.0)
        fill_rect(p, rect, cross)
        glow(p, rect.x() + rect.width() * 0.26, rect.y() + rect.height() * 0.18, rect.width() * 0.46,
             rgb(255, 245, 240), 76 if preview else 54)
        glow(p, rect.x() + rect.width() * 0.86, rect.y() + rect.height() * 0.82, rect.width() * 0.38,
             rgb(150, 230, 255), 56 if preview else 40)
        dots = 96 if preview else 240
        p.save()
        p.setPen(Qt.NoPen)
        for i in range(dots):
            hx = _decor_hash(i * 13 + 5)
            hy = _decor_hash(i * 29 + 11)
            hz = _decor_hash(i * 7 + 23)
            px = rect.x() + hx * rect.width()
            py = rect.y() + hy * rect.height()
            rr = (0.5 if preview else 0.55) + hz * (0.65 if preview else 0.8)
            sc = (rgb(255, 255, 255) if i % 4 == 0 else rgb(255, 190, 235) if i % 4 == 1
                  else rgb(170, 230, 255) if i % 4 == 2 else rgb(255, 235, 200))
            da = (20 if preview else 10) + int(hz * (30 if preview else 20))
            p.setBrush(with_alpha(sc, da))
            p.drawEllipse(QPointF(px, py), rr, rr)
        p.restore()
        p.save()
        p.setPen(QPen(rgb(255, 242, 252, 165 if preview else 86), 1.0))
        p.drawLine(QPointF(rect.x() + 2.0, rect.y() + 1.0), QPointF(rect.right() - 2.0, rect.y() + 1.0))
        p.setPen(QPen(rgb(200, 190, 255, 105 if preview else 56), 1.0))
        p.drawLine(QPointF(rect.x() + 2.0, rect.bottom() - 1.0), QPointF(rect.right() - 2.0, rect.bottom() - 1.0))
        p.restore()
    p.restore()


# ----------------------------------------------------------------------
# DrawBackdropCore（底色）
# ----------------------------------------------------------------------
def _overlay_bg_pattern(p: QPainter, rect: QRectF, cfg: BgCfg, enabled: bool,
                        *, mask_curve: bool = False) -> None:
    """底色样式叠加层（带不透明度管理）；只进入背景缓存，不增加逐帧绘制成本。

    mask_curve=True 且为主界面高度时，在心电图曲线框（含 2px 外围装饰区）内不绘制纹样，
    让曲线框保持独立特效，纹样只出现在框以外的底色区域。
    """
    if not enabled:
        return
    try:
        op = max(0, min(100, int(getattr(cfg, "base_opacity", 30)))) / 100.0
        style = int(getattr(cfg, "base_style", 0))
        # 底色纹样跟随「背景不透明度」：0% 纯透模式不画纹样，仅保留外框微光与文字阴影维持可读性
        bg_op = max(0, min(100, int(getattr(cfg, "bg_opacity", 100)))) / 100.0
    except (TypeError, ValueError):
        return
    op *= bg_op
    if op <= 0.0:
        return
    if mask_curve and abs(rect.height() - float(HEIGHT_MAIN)) < 1.0:
        clip = QPainterPath()
        clip.addRect(rect)
        hole = chamfer_path(inflate(CURVE_RECT, 2.0), 8.0)
        clip = clip.subtracted(hole)
        p.save()
        p.setClipPath(clip, Qt.IntersectClip)
        paint_base_pattern(p, rect, style, op)
        p.restore()
    else:
        paint_base_pattern(p, rect, style, op)


_IMAGE_PIX_CACHE: dict[tuple[str, int, int], QPixmap] = {}
_IMAGE_PIX_CACHE_MAX = 4


def _load_image_pixmap(path: Path) -> QPixmap:
    """自定义背景图按 (路径, mtime, 大小) 缓存，避免每次重建背景都从磁盘解码大图。"""
    try:
        st = path.stat()
        key = (str(path), int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        return QPixmap()
    cached = _IMAGE_PIX_CACHE.get(key)
    if cached is not None and not cached.isNull():
        return cached
    pix = QPixmap(str(path))
    if not pix.isNull():
        if len(_IMAGE_PIX_CACHE) >= _IMAGE_PIX_CACHE_MAX:
            _IMAGE_PIX_CACHE.pop(next(iter(_IMAGE_PIX_CACHE)))
        _IMAGE_PIX_CACHE[key] = pix
    return pix


def draw_backdrop_core(p: QPainter, total_h: float, cfg: BgCfg, root=None, *,
                       pattern: bool = True, mask_curve: bool = False) -> None:
    rect = QRectF(0.0, 0.0, 320.0, total_h)
    try:
        bg_opacity = max(0, min(100, int(getattr(cfg, "bg_opacity", 100)))) / 100.0
    except (TypeError, ValueError):
        bg_opacity = 1.0
    if cfg.mode == "color" and 1 <= int(cfg.bgstyle) <= 4:
        p.save()
        if bg_opacity < 0.999:
            p.setOpacity(p.opacity() * bg_opacity)
        draw_bg_material(p, rect, int(cfg.bgstyle), False, 0.0)
        p.setPen(QPen(rgb(255, 255, 255, 6), 1.0))
        sy = 0.5
        while sy < total_h:
            p.drawLine(QPointF(0.0, sy), QPointF(320.0, sy))
            sy += 3.0
        p.restore()
        _overlay_bg_pattern(p, rect, cfg, pattern, mask_curve=mask_curve)
        return

    if cfg.mode == "image" and cfg.image:
        img_path = Path(cfg.image)
        if not img_path.is_absolute():
            img_path = paths.data_dir(root) / img_path
        pix = _load_image_pixmap(img_path) if img_path.is_file() else QPixmap()
        if not pix.isNull():
            scale = max(320.0 / pix.width(), total_h / pix.height())
            dw, dh = pix.width() * scale, pix.height() * scale
            p.drawPixmap(QRectF((320.0 - dw) / 2.0, (total_h - dh) / 2.0, dw, dh), pix, QRectF(pix.rect()))
            cover = lin_grad(rect, [
                (0.0, rgb(4, 8, 20, 70)), (0.45, rgb(4, 8, 20, 64)), (1.0, rgb(4, 8, 20, 118)),
            ], 90.0)
            fill_rect(p, rect, cover)
            p.save()
            p.setPen(QPen(rgb(255, 255, 255, 7), 1.0))
            sy = 0.5
            while sy < total_h:
                p.drawLine(QPointF(0.0, sy), QPointF(320.0, sy))
                sy += 3.0
            p.restore()
            _overlay_bg_pattern(p, rect, cfg, pattern, mask_curve=mask_curve)
            return

    c1, c2, c3 = color(cfg.c1), color(cfg.c2), color(cfg.c3)
    def_cols = (cfg.c1.upper() == "FF050914" and cfg.c2.upper() == "FF0C112C" and cfg.c3.upper() == "FF09081A")
    ang = int(cfg.angle) % 360
    p.save()
    if bg_opacity < 0.999:
        p.setOpacity(p.opacity() * bg_opacity)
    fill_rect(p, rect, lin_grad(rect, [(0.0, c1), (0.5, c2), (1.0, c3)], ang))
    glow(p, -18.0, -26.0, 150.0, rgb(34, 211, 238) if def_cols else brighten(c1, 0.55), 62)
    glow(p, 326.0, total_h * 0.18, 132.0, rgb(168, 85, 247) if def_cols else brighten(c3, 0.55), 50)
    glow(p, 230.4, total_h + 22.0, 118.0, rgb(236, 72, 153) if def_cols else brighten(c2, 0.6), 40)
    sheen = lin_grad(QRectF(-80.0, -50.0, 480.0, total_h * 1.9), [
        (0.0, rgb(120, 220, 255, 0)), (0.46, rgb(150, 225, 255, 26)), (1.0, rgb(200, 160, 255, 0)),
    ], 68.0)
    fill_rect(p, rect, sheen)
    p.setPen(QPen(rgb(255, 255, 255, 7), 1.0))
    sy = 0.5
    while sy < total_h:
        p.drawLine(QPointF(0.0, sy), QPointF(320.0, sy))
        sy += 3.0
    p.restore()
    _overlay_bg_pattern(p, rect, cfg, pattern, mask_curve=mask_curve)


# ----------------------------------------------------------------------
# 缓存 / 对外接口
# ----------------------------------------------------------------------
class BackgroundCache:
    """按 (宽高, 背景相关配置, 曲线框屏蔽标记) 缓存底色 QPixmap（与 C# bgCache 等价）。"""

    def __init__(self) -> None:
        self._key = None
        self._pix: QPixmap | None = None

    @staticmethod
    def _key_of(size: QSize, cfg: BgCfg, root, mask_curve: bool = False) -> tuple:
        return (
            size.width(), size.height(), cfg.mode, cfg.c1, cfg.c2, cfg.c3,
            int(cfg.angle), int(getattr(cfg, "bg_opacity", 100)),
            int(cfg.bgstyle), cfg.image, str(root or ""),
            int(getattr(cfg, "base_style", 0)), int(getattr(cfg, "base_opacity", 30)),
            bool(mask_curve),
        )

    def get(self, size: QSize, cfg: BgCfg, root=None, *, mask_curve: bool = False) -> QPixmap:
        key = self._key_of(size, cfg, root, mask_curve)
        if self._pix is not None and self._key == key:
            return self._pix
        self._pix = render_background(size, cfg, root=root, mask_curve=mask_curve)
        self._key = key
        return self._pix


def render_background(size: QSize, cfg: BgCfg, root=None, preview: bool = False,
                      *, mask_curve: bool = False) -> QPixmap:
    w, h = max(1, int(size.width())), max(1, int(size.height()))
    pix = QPixmap(w, h)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    if preview and cfg.mode == "color" and 1 <= int(cfg.bgstyle) <= 4:
        # 预览卡片使用对应材质（玻璃带场景底板）
        draw_bg_material(p, QRectF(0.0, 0.0, w, h), int(cfg.bgstyle), True, 0.0)
    else:
        draw_backdrop_core(p, float(h), cfg, root, pattern=not preview, mask_curve=mask_curve)
    p.end()
    return pix