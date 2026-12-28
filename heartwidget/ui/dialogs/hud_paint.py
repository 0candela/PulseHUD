"""轻量化赛博全息 HUD 绘制件（「调律」设置窗口专用）。

几何/命中与 `holo_paint` 完全一致（直接复用其几何函数），只把视觉件改成：
- 低透磨砂 / 0% 纯透底 + 1px 发丝边 + 顶部微高光，无粗黄线/无全包围亮框/无切角重框
- 青蓝 #38E8FF / 霓虹粉 #F472B6 仅作状态点缀；正文浅灰白 + 深色微阴影
- 进出动效：180~240ms cubic-bezier(0.22,1,0.36,1) + 6px 垂直位移 + 扫描线淡入淡出
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from ..aux_theme import AuxVisualTokens, current_tokens
from ..hud_motion import (
    CYAN, PINK, GLASS_ALPHA, HAIR_ALPHA, SHIFT_Y, glass_alpha_for, hud_ease,
)
from ..painters.header import paint_holo_close_x
from ..painters.primitives import (
    chamfer_path, glow, inflate, lin_grad, rgb, rounded_path,
)
from . import holo_paint as _hp

CW, CH = _hp.CW, _hp.CH
_BTN_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_SEC_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_BG_STYLE_NAMES = ("默认", "玻璃", "金属", "破碎镜", "珠光")
_FONT_NAMES = _hp._FONT_NAMES
_TIER_COLORS = _hp._TIER_COLORS

# 几何 / 非视觉件直接复用 holo_paint
diy_bpm_rect = _hp.diy_bpm_rect
diy_music_drop_geometry = _hp.diy_music_drop_geometry
diy_music_rect = _hp.diy_music_rect
diy_row_rect = _hp.diy_row_rect
font_style_families = _hp.font_style_families
font_style_name = _hp.font_style_name
section_title_size = _hp.section_title_size
zone_drop_geometry = _hp.zone_drop_geometry
zone_drop_loop_hit_rect = _hp.zone_drop_loop_hit_rect
zone_drop_view_rect = _hp.zone_drop_view_rect
zone_pill_rect = _hp.zone_pill_rect

_CYAN = rgb(*CYAN)
_PINK = rgb(*PINK)
_TEXT = rgb(232, 242, 252)
_SUB = rgb(162, 184, 210)
_DIM = rgb(122, 142, 168)
_HAIR = rgb(120, 220, 255, HAIR_ALPHA)


# ----------------------------------------------------------------------
# 基础工具
# ----------------------------------------------------------------------
def build_backdrop(w: int = 620, h: int = 860) -> QPixmap:
    """调律窗口不再预渲染厚重底图：返回透明位图，毛玻璃/纯透底由 paint_hud_shell 实时绘制。"""
    pix = QPixmap(int(w), int(h))
    pix.fill(Qt.transparent)
    return pix


def draw_text_hud(p: QPainter, rect, text: str, px_size: float, color: QColor, *,
                  bold: bool = False, families=None, align=Qt.AlignLeft | Qt.AlignVCenter,
                  elide: bool = False, style_index: int = 0) -> None:
    """浅灰白正文 + 深色微阴影，保证在亮壁纸/发光枝条上也清晰锐利。"""
    sh_a = 188 if px_size >= 15.0 else (150 if px_size >= 11.0 else 126)
    if isinstance(rect, QRectF):
        srect = QRectF(rect.x(), rect.y() + 1.4, rect.width(), rect.height())
    else:
        srect = QPointF(rect.x(), rect.y() + 1.4)
    _hp.draw_text(p, srect, text, px_size, rgb(0, 0, 0, sh_a), bold=bold, families=families,
                  align=align, elide=elide, style_index=style_index)
    _hp.draw_text(p, rect, text, px_size, color, bold=bold, families=families,
                  align=align, elide=elide, style_index=style_index)


def _soft_card(p: QPainter, r: QRectF, *, selected: bool = False, hot: bool = False,
               radius: float = 8.0, fill_a: int = 14) -> QPainterPath:
    """无框极淡卡片底：无实心块面、无粗描边；选中仅用柔和青粉微光晕染。"""
    path = rounded_path(r, radius)
    p.save()
    if selected:
        pen = QPen(rgb(56, 180, 235, 34), 4.2)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(lin_grad(r, [(0.0, rgb(56, 232, 255, 26)), (0.6, rgb(150, 140, 250, 18)),
                                (1.0, rgb(244, 114, 182, 24))], 20.0))
        p.drawPath(path)
        p.setPen(QPen(rgb(150, 228, 255, 64), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    elif hot:
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(255, 255, 255, 12))
        p.drawPath(path)
        p.setPen(QPen(rgb(200, 236, 255, 40), 0.9))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(10, 16, 30, fill_a))
        p.drawPath(path)
        p.setPen(QPen(rgb(150, 215, 255, 16), 0.8))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    p.restore()
    return path


draw_soft_card = _soft_card


def paint_hud_shell(p: QPainter, rect: QRectF, *, bg_opacity: float = 100.0, radius: float = 16.0,
                    border: bool = True, base_alpha: int = GLASS_ALPHA) -> None:
    """主窗口极简通透毛玻璃底：0% 纯透仅极淡描边+顶微光；低透磨砂 rgba(10,16,30,0.28)。"""
    alpha = glass_alpha_for(bg_opacity, base_alpha)
    p.save()
    p.setClipPath(rounded_path(rect, radius), Qt.IntersectClip)
    if alpha > 0:
        # 与主悬浮窗一致：底色 alpha 随不透明度连续缩放，0%→1% 无跳变
        p.fillRect(rect, lin_grad(rect, [
            (0.0, rgb(12, 18, 34, min(255, int(round(alpha * 1.10))))),
            (0.55, rgb(10, 16, 30, alpha)),
            (1.0, rgb(7, 12, 24, max(0, int(round(alpha * 0.82))))),
        ], 90.0))
    # 左上极淡氛围微光（0% 纯透时也保留一点点轮廓感）
    rg = QRectF(rect.x() - 20, rect.y() - 24, rect.width() * 0.72, rect.height() * 0.52)
    p.setPen(Qt.NoPen)
    p.setBrush(lin_grad(rg, [(0.0, rgb(56, 232, 255, 12)), (1.0, rgb(56, 232, 255, 0))], 35.0))
    p.drawEllipse(rg)
    p.restore()
    if not border:
        return
    # 1px 发丝边（底边与右侧淡出）
    p.save()
    p.setBrush(Qt.NoBrush)
    pen = QPen(QBrush(lin_grad(QRectF(rect.x(), rect.y(), 1.0, rect.height()), [
        (0.0, rgb(120, 220, 255, 42)), (0.55, rgb(120, 220, 255, 22)),
        (1.0, rgb(120, 220, 255, 4)),
    ], 90.0)), 1.0)
    p.setPen(pen)
    p.drawPath(rounded_path(rect.adjusted(0.5, 0.5, -0.5, -0.5), radius - 0.5))
    p.restore()
    # 顶部微高光（只在顶部边缘保留一条渐隐高光）
    p.save()
    p.setPen(Qt.NoPen)
    hl_r = QRectF(rect.x() + radius + 6.0, rect.y() + 0.8, rect.width() - 2 * radius - 20.0, 1.0)
    p.fillRect(hl_r, lin_grad(hl_r, [
        (0.0, rgb(255, 255, 255, 0)), (0.18, rgb(255, 255, 255, 20)),
        (0.5, rgb(255, 255, 255, 42)), (0.82, rgb(255, 255, 255, 16)),
        (1.0, rgb(255, 255, 255, 0)),
    ], 0.0))
    p.restore()


def paint_scanline(p: QPainter, rect: QRectF, progress: float, *, alpha: int = 86) -> None:
    """扫描线淡入淡出：细微横向光线 + 上方拖尾。"""
    e = hud_ease(progress)
    fade = math.sin(max(0.0, min(1.0, progress)) * math.pi)
    a = int(alpha * fade * (0.55 + 0.45 * (1.0 - abs(progress - 0.5) * 2.0)))
    if a <= 2:
        return
    y = rect.top() + 2.0 + (rect.height() - 4.0) * e
    p.save()
    p.setClipPath(rounded_path(rect, 16.0), Qt.IntersectClip)
    trail = QRectF(rect.x(), y - 22.0, rect.width(), 22.0)
    p.fillRect(trail, lin_grad(trail, [(0.0, rgb(56, 232, 255, 0)), (1.0, rgb(56, 232, 255, max(4, a // 5)))], 90.0))
    line = QRectF(rect.x() + 14.0, y, rect.width() - 28.0, 1.3)
    p.fillRect(line, lin_grad(line, [
        (0.0, rgb(56, 232, 255, 0)), (0.28, rgb(56, 232, 255, a)),
        (0.5, rgb(236, 252, 255, min(220, a + 70))), (0.74, rgb(244, 114, 182, a)),
        (1.0, rgb(244, 114, 182, 0)),
    ], 0.0))
    p.restore()


# ----------------------------------------------------------------------
# 外框 / 标题 / 顶部图标
# ----------------------------------------------------------------------
def draw_holo_frame(p: QPainter, t: float = 0.0) -> None:
    """兼容旧调用：只画发丝边与顶部微光，底由 paint_hud_shell 负责。"""
    paint_hud_shell(p, QRectF(8, 8, CW - 16, CH - 16), bg_opacity=100.0, radius=16.0)


def holo_title_color(tokens: AuxVisualTokens | None = None, *, theme_aware: bool = False) -> QColor:
    """标题前景：默认保持原固定浅色；仅显式 theme_aware=True 时极亮表面改用 ink_rgb。"""
    if theme_aware:
        tk = tokens if tokens is not None else current_tokens()
        if tk.is_bright_surface:
            return QColor(*tk.ink_rgb)
    return rgb(244, 250, 255)


def draw_holo_title(p: QPainter, text: str, x: float, y: float, em: float = 21.0, glow_a: int = 66,
                    *, theme_aware: bool = False) -> None:
    draw_text_hud(p, QRectF(x, y - 4.0, 320.0, em + 8.0), text, em,
                  holo_title_color(theme_aware=theme_aware), bold=True,
                  families=_BTN_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
    # 标题左侧极细青粉点缀竖线
    bar = QRectF(x - 11.0, y + 1.0, 2.0, em - 2.0)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(lin_grad(bar, [(0.0, rgb(56, 232, 255, 220)), (1.0, rgb(244, 114, 182, 200))], 90.0))
    p.drawPath(rounded_path(bar, 1.0))
    p.restore()


def draw_section_title(p: QPainter, text: str, x: float, y: float, t: float, fx: int = 0) -> None:
    bar = QRectF(x, y + 2.5, 2.4, 12.5)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(lin_grad(bar, [(0.0, rgb(56, 232, 255, 216)), (1.0, rgb(244, 114, 182, 196))], 90.0))
    p.drawPath(rounded_path(bar, 1.2))
    p.restore()
    draw_text_hud(p, QRectF(x + 7.0, y, 300.0, 18.0), text, 13.2, rgb(232, 242, 252), bold=True,
                  families=_SEC_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)


def draw_fold_button(p: QPainter, r: QRectF, folded: bool, hot: bool = False) -> None:
    cx, cy = r.center().x(), r.center().y()
    if hot:
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(255, 255, 255, 14))
        p.drawPath(rounded_path(r, 5.0))
        p.restore()
    pts = ([(cx - 2.2, cy - 3.6), (cx + 1.8, cy), (cx - 2.2, cy + 3.6)] if folded
           else [(cx - 3.7, cy - 2.1), (cx, cy + 1.8), (cx + 3.7, cy - 2.1)])
    p.save()
    pen = QPen(rgb(244, 250, 255) if hot else rgb(154, 220, 246, 196), 1.35)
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
    col = rgb(244, 250, 255, 244) if hot else rgb(164, 210, 238, 196)
    p.save()
    p.setBrush(Qt.NoBrush)
    pen = QPen(col, 1.05)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.drawEllipse(QPointF(cx, cy), 5.2, 5.2)
    for i in range(6):
        a = i * math.pi / 3.0
        p.drawLine(QPointF(cx + math.cos(a) * 6.3, cy + math.sin(a) * 6.3),
                   QPointF(cx + math.cos(a) * 8.3, cy + math.sin(a) * 8.3))
    p.drawEllipse(QPointF(cx, cy), 1.8, 1.8)
    p.restore()


def draw_close_button(p: QPainter, r: QRectF, hot: bool = False) -> None:
    """顶部关闭：与主界面/监测面板共用四段式空心 ×，仅悬停淡雾。"""
    c = r.center()
    paint_holo_close_x(p, c.x(), c.y(), hot=hot, scale=1.0)


def theme_close_x_colors(tokens: AuxVisualTokens | None = None) -> tuple[QColor, QColor, QColor]:
    """主题感知关闭 X 颜色 (normal, hot, hover_disc)：仅亮色自定义表面切深墨，其余保持原色。"""
    tk = tokens if tokens is not None else current_tokens()
    if tk.is_bright_surface:
        ink = QColor(*tk.ink_rgb)
        normal = QColor(ink)
        normal.setAlpha(220)
        hot = QColor(ink)
        hot.setAlpha(255)
        disc = QColor(ink)
        disc.setAlpha(22)
        return normal, hot, disc
    return rgb(176, 210, 236, 200), rgb(248, 252, 255, 246), rgb(255, 255, 255, 16)


def draw_theme_close_button(p: QPainter, r: QRectF, hot: bool = False,
                            tokens: AuxVisualTokens | None = None) -> None:
    """ColorPickerDialog 专用主题感知关闭 X；非亮色表面严格复用原全息关闭绘制。

    几何、尺寸、线宽、悬停雾圆半径与 painters.header.paint_holo_close_x 完全一致；
    仅通过 current_tokens() 在 is_bright_surface=True 时将前景/悬停雾改为 ink_rgb 深墨派生色。
    不改变其他窗口使用的 draw_close_button / draw_round_close_button。
    """
    tk = tokens if tokens is not None else current_tokens()
    if not tk.is_bright_surface:
        c = r.center()
        paint_holo_close_x(p, c.x(), c.y(), hot=hot, scale=1.0)
        return
    normal, hot_col, disc_col = theme_close_x_colors(tk)
    c = r.center()
    cx, cy = c.x(), c.y()
    if hot:
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(disc_col)
        p.drawEllipse(QPointF(cx, cy), 12.0, 12.0)
        p.restore()
    inner = 4.6
    outer = 6.9
    p.save()
    pen = QPen(hot_col if hot else normal, 1.25)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        p.drawLine(QPointF(cx + dx * inner, cy + dy * inner),
                   QPointF(cx + dx * outer, cy + dy * outer))
    p.restore()


def draw_round_close_button(p: QPainter, r: QRectF, hot: bool = False) -> None:
    """兼容旧命名的全息关闭键：统一为四段式空心 × + 悬停淡雾圆。"""
    draw_close_button(p, r, hot=hot)


def _icon_hover_disc(p: QPainter, r: QRectF, hot: bool, active: bool = False) -> None:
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
    """极简线性设置齿轮：无实心圆底框，悬停/激活只留极淡雾圈。"""
    _icon_hover_disc(p, r, hot, active)
    draw_logic_icon(p, r, hot=bool(hot or active))


def draw_book_button(p: QPainter, r: QRectF, hot: bool = False,
                     active: bool = False) -> None:
    """极简线性书本说明键：与设置齿轮一致的通透线性图标。"""
    _icon_hover_disc(p, r, hot, active)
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


# ----------------------------------------------------------------------
# 通用控件
# ----------------------------------------------------------------------
def draw_chamfer_glass(p: QPainter, r: QRectF, ch: float = 8.0, fill_a: int = 34,
                       border: QColor | None = None, border_w: float = 1.0, glow_on: bool = False) -> None:
    """轻量圆角雾面行：去掉切角重框，极淡底 + 发丝边。"""
    radius = min(9.0, max(4.0, float(ch) + 2.0))
    path = rounded_path(r, radius)
    p.save()
    if glow_on:
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(56, 232, 255, 16))
        p.drawPath(rounded_path(inflate(r, 2.0), radius + 2.0))
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(10, 16, 30, max(10, min(34, int(fill_a * 0.55)))))
    p.drawPath(path)
    bcol = border or _HAIR
    if border is not None:
        bcol = rgb(border.red(), border.green(), border.blue(), min(84, max(22, int(border.alpha() * 0.34))))
    p.setPen(QPen(bcol, 0.9))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()


def draw_holo_button(p: QPainter, r: QRectF, text: str, primary: bool = False, hot: bool = False) -> None:
    """底部操作栏：无底框文本 / 幽灵胶囊键。"""
    path = rounded_path(r, r.height() / 2.0)
    p.save()
    if primary:
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(56, 232, 255, 30 if hot else 18))
        p.drawPath(path)
        p.setPen(QPen(rgb(120, 232, 255, 148 if hot else 96), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    elif hot:
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(255, 255, 255, 16))
        p.drawPath(path)
        p.setPen(QPen(rgb(200, 236, 255, 46), 0.9))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    p.restore()
    draw_text_hud(p, r, text, 11.6, rgb(244, 250, 255) if (primary or hot) else rgb(206, 222, 242),
                  bold=primary or hot, families=_BTN_FAM, align=Qt.AlignCenter)


def draw_chip(p: QPainter, r: QRectF, text: str, active: bool, hot: bool = False) -> None:
    path = rounded_path(r, 8.0)
    p.save()
    p.setPen(Qt.NoPen)
    if active:
        p.setBrush(rgb(56, 232, 255, 22))
        p.drawPath(path)
        p.setPen(QPen(rgb(120, 232, 255, 74), 0.9))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    elif hot:
        p.setBrush(rgb(255, 255, 255, 14))
        p.drawPath(path)
        p.setPen(QPen(rgb(200, 236, 255, 34), 0.8))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    cx, cy = r.x() + 13.0, r.center().y()
    dia = QPolygonF([QPointF(cx, cy - 3.0), QPointF(cx + 3.0, cy), QPointF(cx, cy + 3.0), QPointF(cx - 3.0, cy)])
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(96, 238, 255, 240) if active else rgb(120, 140, 168, 120))
    p.drawPolygon(dia)
    p.restore()
    draw_text_hud(p, QRectF(r.x() + 11.0, r.y(), r.width() - 12.0, r.height()), text, 11.6,
                  rgb(240, 250, 255) if active else rgb(160, 178, 204), bold=active,
                  families=_BTN_FAM, align=Qt.AlignCenter)


def draw_swatch(p: QPainter, r: QRectF, col: QColor, cap: str, enabled: bool = True, hot: bool = False,
                show_pill: bool = True, hash_prefix: bool = False) -> None:
    path = rounded_path(r, 7.0)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(10, 16, 30, 30 if enabled else 16))
    p.drawPath(path)
    if hot and enabled:
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(56, 232, 255, 14))
        p.drawPath(path)
    p.setPen(QPen(rgb(150, 220, 255, 44 if hot else 24), 0.9))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()
    cap_col = rgb(230, 242, 254) if enabled else rgb(126, 140, 164)
    hex_col = rgb(176, 202, 232) if enabled else rgb(112, 126, 152)
    draw_text_hud(p, QPointF(r.x() + 10.0, r.bottom() - 12.0), cap, 11.6, cap_col, bold=True, families=_BTN_FAM)
    hexs = f"{col.red():02X}{col.green():02X}{col.blue():02X}"
    if hash_prefix:
        hexs = "#" + hexs
    draw_text_hud(p, QRectF(r.x(), r.y() + 6.0, r.width() - 10.0, 15.0), hexs, 9.6, hex_col,
                  families=_BTN_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
    if show_pill:
        pr = QRectF(r.right() - 52.0, r.bottom() - 20.0, 42.0, 8.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(col if enabled else col.darker(180))
        p.drawPath(rounded_path(pr, 4.0))
        p.restore()


def draw_toggle_row(p: QPainter, r: QRectF, title: str, sub: str, on: bool, hot: bool, t: float,
                    accent: QColor | None = None) -> None:
    p.save()
    if on:
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(56, 232, 255, 10))
        p.drawPath(rounded_path(r, 6.0))
        side = QRectF(r.x() + 1.0, r.y() + 7.0, 2.0, r.height() - 14.0)
        p.setBrush(lin_grad(side, [(0.0, rgb(56, 232, 255, 220)), (1.0, rgb(244, 114, 182, 220))], 90.0))
        p.drawPath(rounded_path(side, 1.0))
    elif hot:
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(255, 255, 255, 10))
        p.drawPath(rounded_path(r, 6.0))
    # 底部分割发丝线
    p.setPen(QPen(rgb(150, 220, 255, 16), 0.8))
    p.drawLine(QPointF(r.x() + 4.0, r.bottom()), QPointF(r.right() - 4.0, r.bottom()))
    p.restore()
    draw_text_hud(p, QRectF(r.x() + 14.0, r.y() + 3.0, r.width() - 70.0, 18.0), title, 11.6,
                  rgb(240, 248, 255) if on else rgb(178, 196, 220), bold=True, families=_BTN_FAM)
    draw_text_hud(p, QRectF(r.x() + 14.0, r.y() + 20.0, r.width() - 70.0, 16.0), sub, 9.6,
                  rgb(146, 190, 218) if on else rgb(124, 144, 172), families=_BTN_FAM, elide=True)
    sw = QRectF(r.right() - 48.0, r.y() + (r.height() - 14.0) / 2.0, 33.0, 14.0)
    swp = rounded_path(sw, 7.0)
    p.save()
    if on:
        p.setPen(Qt.NoPen)
        p.setBrush(lin_grad(sw, [(0.0, rgb(56, 232, 255, 220)), (1.0, rgb(244, 114, 182, 214))], 0.0))
        p.drawPath(swp)
    else:
        p.setPen(QPen(rgb(150, 190, 228, 70), 0.8))
        p.setBrush(rgb(10, 16, 30, 42))
        p.drawPath(swp)
    tx = (sw.right() - 7.5) if on else (sw.x() + 7.5)
    ty = sw.center().y()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(250, 253, 255) if on else rgb(158, 176, 202))
    p.drawEllipse(QPointF(tx, ty), 4.6, 4.6)
    p.restore()


def draw_heart_card(p: QPainter, r: QRectF, key: str, label: str, selected: bool, hot: bool, t: float) -> None:
    _soft_card(p, r, selected=selected, hot=hot, radius=8.0)
    _hp.paint_heart(p, r.center().x(), r.y() + r.height() * 0.42, r.width() * 0.40, r.height() * 0.40,
                    key, t, pulse=1.0)
    draw_text_hud(p, QRectF(r.x(), r.bottom() - 22.0, r.width(), 18.0), label, 9.8,
                  rgb(242, 250, 255) if selected else rgb(166, 190, 218), bold=selected,
                  families=_BTN_FAM, align=Qt.AlignCenter)


def draw_decor_card(p: QPainter, r: QRectF, idx: int, on: bool, hot: bool, t: float) -> None:
    _soft_card(p, r, selected=on, hot=hot and not on, radius=8.0)
    icon_r = QRectF(r.x() + 8.0, r.y() + 8.0, r.width() - 16.0, r.height() - 34.0)
    p.save()
    p.setClipRect(icon_r)
    _hp.draw_decor_glyph(p, idx, icon_r, on, t, True)
    p.restore()
    pill = QRectF(r.right() - 20.0, r.y() + 5.0, 13.0, 4.5)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(lin_grad(pill, [(0.0, rgb(56, 232, 255, 230)), (1.0, rgb(244, 114, 182, 220))], 0.0)
               if on else rgb(120, 145, 178, 80))
    p.drawPath(rounded_path(pill, 2.2))
    p.restore()
    draw_text_hud(p, QRectF(r.x(), r.bottom() - 24.0, r.width(), 18.0), _hp.DECOR_NAMES[idx], 9.8,
                  rgb(238, 248, 255) if on else rgb(148, 170, 198), bold=on,
                  families=_BTN_FAM, align=Qt.AlignCenter)


def draw_wave_card(p: QPainter, r: QRectF, idx: int, selected: bool, t: float) -> None:
    _soft_card(p, r, selected=selected, hot=False, radius=8.0)
    area = QRectF(r.x() + 6.0, r.y() + 8.0, r.width() - 12.0, r.height() - 28.0)
    pts = _hp.wave_preview_points(area, 34, t)
    _hp.draw_wave_line(p, area, pts, idx, t, True)
    draw_text_hud(p, QRectF(r.x(), r.bottom() - 20.0, r.width(), 16.0), f"波形 {idx + 1}", 9.8,
                  rgb(238, 248, 255) if selected else rgb(148, 170, 198), bold=selected,
                  families=_BTN_FAM, align=Qt.AlignCenter)


def draw_style_card(p: QPainter, r: QRectF, idx: int, selected: bool, preview: QPixmap | None, t: float) -> None:
    path = _soft_card(p, r, selected=selected, hot=False, radius=8.0, fill_a=24)
    if preview is not None and not preview.isNull():
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        pr = QRectF(r.x() + 5.0, r.y() + 5.0, r.width() - 10.0, r.height() - 24.0)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.setOpacity(0.92 if selected else 0.78)
        p.drawPixmap(pr, preview, QRectF(preview.rect()))
        p.restore()
    draw_text_hud(p, QRectF(r.x(), r.bottom() - 20.0, r.width(), 18.0),
                  _BG_STYLE_NAMES[idx] if idx < len(_BG_STYLE_NAMES) else _hp._BG_STYLE_NAMES[idx], 9.6,
                  rgb(242, 250, 255) if selected else rgb(176, 198, 226), bold=selected,
                  families=_BTN_FAM, align=Qt.AlignCenter)


def draw_frame_style_card(p: QPainter, r: QRectF, label: str, selected: bool,
                          preview: QPixmap | None, hot: bool = False) -> None:
    """主界面边框样式卡：与背景材质卡同尺寸（上预览 + 下名称条）。"""
    path = _soft_card(p, r, selected=selected, hot=hot, radius=8.0, fill_a=24)
    if preview is not None and not preview.isNull():
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        pr = QRectF(r.x() + 5.0, r.y() + 5.0, r.width() - 10.0, r.height() - 24.0)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.setOpacity(1.0 if selected else 0.82)
        p.drawPixmap(pr, preview, QRectF(preview.rect()))
        p.restore()
    if selected:
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(56, 232, 255, 38))
        p.drawEllipse(QPointF(r.right() - 10.0, r.y() + 10.0), 4.6, 4.6)
        p.setBrush(rgb(250, 253, 255, 240))
        p.drawEllipse(QPointF(r.right() - 10.0, r.y() + 10.0), 2.0, 2.0)
        p.restore()
    draw_text_hud(p, QRectF(r.x(), r.bottom() - 20.0, r.width(), 18.0),
                  label, 9.6,
                  rgb(242, 250, 255) if selected else rgb(176, 198, 226), bold=selected,
                  families=_BTN_FAM, align=Qt.AlignCenter)


def draw_frame_sync_chip(p: QPainter, r: QRectF, label: str, active: bool, hot: bool = False) -> None:
    """主界面边框标题旁的小开关胶囊（设置 / 功能设置）：开启时青粉点缀，关闭时幽灵态。"""
    path = rounded_path(r, r.height() / 2.0)
    p.save()
    p.setPen(Qt.NoPen)
    if active:
        p.setBrush(rgb(56, 232, 255, 18))
        p.drawPath(path)
        p.setPen(QPen(rgb(120, 232, 255, 92), 0.9))
    elif hot:
        p.setBrush(rgb(255, 255, 255, 12))
        p.drawPath(path)
        p.setPen(QPen(rgb(200, 236, 255, 48), 0.8))
    else:
        p.setBrush(rgb(255, 255, 255, 5))
        p.drawPath(path)
        p.setPen(QPen(rgb(150, 210, 245, 26), 0.8))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    # 迷你拨动开关
    track = QRectF(r.x() + 8.0, r.center().y() - 5.5, 22.0, 11.0)
    p.setPen(Qt.NoPen)
    if active:
        p.setBrush(lin_grad(track, [(0.0, rgb(56, 232, 255, 200)), (1.0, rgb(244, 114, 182, 200))], 0.0))
    else:
        p.setBrush(rgb(120, 145, 175, 74))
    p.drawPath(rounded_path(track, 5.5))
    kx = track.right() - 5.5 if active else track.left() + 5.5
    p.setBrush(rgb(250, 253, 255, 245) if active else rgb(190, 206, 226, 190))
    p.drawEllipse(QPointF(kx, track.center().y()), 3.6, 3.6)
    p.restore()
    draw_text_hud(p, QRectF(r.x() + 35.0, r.y(), r.width() - 40.0, r.height()),
                  label, 9.4,
                  rgb(238, 250, 255) if active else rgb(150, 172, 200), bold=active,
                  families=_BTN_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)


def draw_tier_card(p: QPainter, r: QRectF, preview: QPixmap | None, idx: int,
                   selected: bool, enabled: bool) -> None:
    path = rounded_path(r, 7.0)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(8, 13, 24, 54))
    p.drawPath(path)
    if preview is not None and not preview.isNull():
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.setOpacity(1.0 if enabled else 0.55)
        p.drawPixmap(r, preview, QRectF(preview.rect()))
        p.restore()
    if selected:
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(56, 232, 255, 12))
        p.drawPath(path)
        p.setPen(QPen(rgb(140, 238, 255, 200), 1.1))
    else:
        p.setPen(QPen(rgb(150, 220, 255, 62 if enabled else 26), 0.8))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()


def draw_tier_music_button(p: QPainter, r: QRectF, has_music: bool, enabled: bool, hot: bool = False) -> None:
    path = rounded_path(r, r.height() / 2.0)
    p.save()
    p.setPen(Qt.NoPen)
    if enabled:
        p.setBrush(rgb(255, 196, 96, 22) if has_music else rgb(56, 232, 255, 16))
    p.drawPath(path)
    if enabled:
        border = rgb(255, 206, 120, 120) if has_music else rgb(130, 224, 255, 82)
    else:
        border = rgb(120, 140, 166, 36)
    if hot:
        border = rgb(238, 250, 255, 170)
    p.setPen(QPen(border, 0.9))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()
    col = (rgb(255, 226, 164) if has_music else rgb(202, 226, 244)) if enabled else rgb(104, 120, 142)
    _note_label(p, r, "换音乐" if has_music else "自定义音乐", 9.6, col)


def draw_tier_switch(p: QPainter, r: QRectF, on: bool, hot: bool = False) -> None:
    path = rounded_path(r, r.height() / 2.0)
    p.save()
    p.setPen(QPen(rgb(56, 232, 255, 96 if hot else 62) if on else rgb(140, 170, 208, 60), 0.9))
    p.setBrush(rgb(56, 232, 255, 12) if on else rgb(10, 16, 30, 22))
    p.drawPath(path)
    p.restore()
    draw_text_hud(p, QRectF(r.x() + 8.0, r.y(), 32.0, r.height()), "启用", 9.6,
                  rgb(232, 244, 255) if on else rgb(128, 146, 172), families=_BTN_FAM)
    sw = QRectF(r.right() - 33.0, r.y() + 5.0, 27.0, 13.0)
    sp = rounded_path(sw, 6.5)
    p.save()
    p.setPen(Qt.NoPen)
    if on:
        p.setBrush(lin_grad(sw, [(0.0, rgb(56, 232, 255, 224)), (1.0, rgb(244, 114, 182, 220))], 0.0))
    else:
        p.setBrush(rgb(150, 180, 216, 40))
    p.drawPath(sp)
    kx = (sw.right() - 6.5) if on else (sw.x() + 6.5)
    p.setBrush(rgb(250, 252, 255) if on else rgb(144, 162, 188))
    p.drawEllipse(QPointF(kx, sw.center().y()), 4.6, 4.6)
    p.restore()


def draw_tier_all_button(p: QPainter, r: QRectF, text: str, hot: bool = False, active: bool = False) -> None:
    path = rounded_path(r, r.height() / 2.0)
    p.save()
    p.setPen(Qt.NoPen)
    if active:
        p.setBrush(rgb(56, 232, 255, 24 if hot else 16))
        p.drawPath(path)
        p.setPen(QPen(rgb(140, 236, 255, 130), 0.9))
    else:
        if hot:
            p.setBrush(rgb(255, 255, 255, 14))
            p.drawPath(path)
        p.setPen(QPen(rgb(150, 220, 255, 46 if hot else 28), 0.8))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()
    draw_text_hud(p, r, text, 9.6, rgb(244, 250, 255) if (active or hot) else rgb(214, 232, 250),
                  bold=active, families=_BTN_FAM, align=Qt.AlignCenter)


# ----------------------------------------------------------------------
# 区间音乐 / 下拉
# ----------------------------------------------------------------------
def _note_label(p: QPainter, rect: QRectF, text: str, px_size: float, color: QColor, *,
                align=Qt.AlignCenter) -> None:
    from PySide6.QtGui import QFontMetricsF
    from ..painters.primitives import make_text_font
    font = make_text_font(px_size, families=_BTN_FAM)
    tw = QFontMetricsF(font).horizontalAdvance(text)
    note_w, gap = 7.0, 3.0
    total = note_w + gap + tw
    if int(align) & int(Qt.AlignRight):
        x0 = rect.right() - total
    elif int(align) & int(Qt.AlignLeft):
        x0 = rect.x()
    else:
        x0 = rect.center().x() - total / 2.0
    _hp._draw_note_glyph(p, x0, rect.center().y(), color)
    draw_text_hud(p, QRectF(x0 + note_w + gap, rect.y(), tw + 2.0, rect.height()), text, px_size, color,
                  families=_BTN_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)


def _drop_panel(p: QPainter, r: QRectF) -> None:
    path = rounded_path(r, 10.0)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(10, 16, 30, 224))
    p.drawPath(path)
    p.setPen(QPen(rgb(120, 220, 255, 42), 0.9))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()


def draw_zone_music_row(p: QPainter, r: QRectF, enabled_n: int, open_: bool, hot: bool = False,
                        t: float = 0.0) -> None:
    draw_chamfer_glass(p, r, 7.0, 42 if open_ else 22,
                       rgb(56, 232, 255, 150) if open_ else rgb(140, 170, 220, 84), 1.0, open_)
    draw_text_hud(p, QRectF(r.x() + 14.0, r.y() + 4.0, 220.0, 18.0), "区间音乐", 11.8,
                  rgb(242, 250, 255) if open_ else rgb(210, 226, 246), bold=True, families=_BTN_FAM)
    draw_text_hud(p, QRectF(r.x() + 14.0, r.y() + 22.0, 380.0, 16.0),
                  f"已开启 {enabled_n}/5 · 点击设置各档位", 9.6, rgb(128, 152, 182), families=_BTN_FAM)
    pill = zone_pill_rect(r)
    p.save()
    p.setPen(QPen(rgb(120, 220, 255, 70), 0.8))
    p.setBrush(rgb(56, 232, 255, 14))
    p.drawPath(rounded_path(pill, 9.0))
    p.restore()
    draw_text_hud(p, QRectF(pill.x(), pill.y(), pill.width() - 15.0, pill.height()), "5 档", 9.6,
                  rgb(224, 240, 255), families=_BTN_FAM, align=Qt.AlignCenter)
    chx, chy = pill.right() - 13.0, pill.y() + pill.height() / 2.0
    pen = QPen(rgb(206, 238, 255, 180), 1.25)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.save()
    p.setPen(pen)
    if open_:
        p.drawPolyline(QPolygonF([QPointF(chx - 4.0, chy + 2.4), QPointF(chx, chy - 2.0), QPointF(chx + 4.0, chy + 2.4)]))
    else:
        p.drawPolyline(QPolygonF([QPointF(chx - 4.0, chy - 2.4), QPointF(chx, chy + 2.0), QPointF(chx + 4.0, chy - 2.4)]))
    p.restore()


def draw_zone_dropdown(p: QPainter, drop: QRectF, rows: list[QRectF], items: list[dict], hot=None) -> None:
    _drop_panel(p, drop)
    for i, row in enumerate(rows):
        if i >= len(items):
            break
        it = items[i]
        h_action, h_idx = hot if isinstance(hot, tuple) and len(hot) == 2 else (None, -1)
        rhot = h_idx == i and h_action in ("zone_toggle", "zone_view", "zone_loop")
        if rhot:
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(255, 255, 255, 12))
            p.drawPath(rounded_path(row, 5.0))
            p.restore()
        col = it.get("color") or _CYAN
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawEllipse(QPointF(row.x() + 11.0, row.center().y()), 2.6, 2.6)
        p.restore()
        on = bool(it.get("on", True))
        loop = bool(it.get("loop", True))
        has_music = bool(it.get("has_music", False))
        draw_text_hud(p, QRectF(row.x() + 20.0, row.y(), 96.0, row.height()),
                      f"{it.get('name', '')} {it.get('bpm', '')}", 9.8,
                      rgb(234, 244, 255) if on else rgb(146, 162, 188), families=_BTN_FAM)
        if has_music:
            _note_label(p, QRectF(row.x() + 78.0, row.y(), 124.0, row.height()), "已设置", 9.6,
                        rgb(224, 212, 154), align=Qt.AlignRight | Qt.AlignVCenter)
        else:
            draw_text_hud(p, QRectF(row.x() + 78.0, row.y(), 124.0, row.height()), "未设置", 9.6,
                          rgb(112, 134, 164), families=_BTN_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        vb = zone_drop_view_rect(row)
        hot_view = (h_action, h_idx) == ("zone_view", i)
        p.save()
        p.setPen(QPen(rgb(140, 220, 255, 110 if hot_view else 46), 0.8))
        p.setBrush(rgb(56, 232, 255, 16 if hot_view else 6))
        p.drawPath(rounded_path(vb, 5.0))
        p.restore()
        draw_text_hud(p, vb, "查看", 9.6, rgb(228, 244, 255), families=_BTN_FAM, align=Qt.AlignCenter)
        draw_text_hud(p, QRectF(row.right() - 156.0, row.y(), 34.0, row.height()), "循环", 9.6,
                      rgb(208, 232, 255, 210) if loop else rgb(128, 146, 174), families=_BTN_FAM)
        _hp._draw_zone_switch(p, QRectF(row.right() - 124.0, row.y() + 4.0, 36.0, 15.0), loop, loop=True)
        draw_text_hud(p, QRectF(row.right() - 80.0, row.y(), 34.0, row.height()), "开启", 9.6,
                      rgb(222, 242, 255, 210) if on else rgb(128, 146, 174), families=_BTN_FAM)
        _hp._draw_zone_switch(p, QRectF(row.right() - 42.0, row.y() + 4.0, 36.0, 15.0), on)


def draw_zone_music_view(p: QPainter, r: QRectF, *, title: str, music_raw: str,
                         display_path: str, exists: bool, loop_on: bool) -> None:
    _drop_panel(p, r)
    draw_text_hud(p, QRectF(r.x() + 18.0, r.y() + 13.0, r.width() - 36.0, 18.0), title, 11.8,
                  rgb(244, 250, 255), bold=True, families=_BTN_FAM)
    if not (music_raw or "").strip():
        draw_text_hud(p, QRectF(r.x() + 18.0, r.y() + 39.0, r.width() - 36.0, 26.0),
                      "尚未设置音乐", 13.6, rgb(150, 172, 200), bold=True, families=_BTN_FAM)
        draw_text_hud(p, QRectF(r.x() + 18.0, r.y() + 72.0, r.width() - 36.0, 16.0),
                      "在下方「全息视界」点「换音乐 / 自定义音乐」选择音频", 9.6,
                      rgb(130, 154, 186), families=_BTN_FAM)
    else:
        name = music_raw.replace("\\", "/").rsplit("/", 1)[-1]
        draw_text_hud(p, QRectF(r.x() + 18.0, r.y() + 36.0, r.width() - 36.0, 24.0), name, 13.6,
                      rgb(255, 226, 164), bold=True, families=_BTN_FAM, elide=True)
        draw_text_hud(p, QRectF(r.x() + 18.0, r.y() + 64.0, r.width() - 36.0, 16.0),
                      "配置路径：" + music_raw, 9.6, rgb(130, 154, 186), families=_BTN_FAM, elide=True)
        draw_text_hud(p, QRectF(r.x() + 18.0, r.y() + 82.0, r.width() - 36.0, 15.0),
                      "文件地址：" + (display_path or music_raw), 9.6, rgb(164, 218, 240),
                      families=_BTN_FAM, elide=True)
        draw_text_hud(p, QRectF(r.x() + 18.0, r.y() + 101.0, r.width() - 36.0, 16.0),
                      ("● 音频文件已就绪" if exists else "● 未找到音频文件") + "    循环：" + ("开启" if loop_on else "关闭"),
                      9.6, rgb(118, 236, 168) if exists else rgb(255, 156, 116), families=_BTN_FAM)
    draw_text_hud(p, QRectF(r.x(), r.bottom() - 24.0, r.width() - 18.0, 16.0), "点击任意位置关闭", 9.6,
                  rgb(114, 138, 168), families=_BTN_FAM, align=Qt.AlignRight | Qt.AlignVCenter)


# ----------------------------------------------------------------------
# 全息视界 DIY
# ----------------------------------------------------------------------
def draw_diy_header(p: QPainter, label_y: float, unlocked: bool) -> None:
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(100, 232, 255, 210) if unlocked else rgb(124, 142, 166, 140))
    p.drawPolygon(QPolygonF([
        QPointF(30.0, label_y + 5.0), QPointF(35.0, label_y + 9.0),
        QPointF(30.0, label_y + 13.0), QPointF(25.0, label_y + 9.0),
    ]))
    p.restore()
    draw_text_hud(p, QRectF(42.0, label_y - 4.0, 80.0, 20.0), "DIY", 10.8,
                  rgb(214, 236, 252) if unlocked else rgb(124, 138, 160), bold=True, families=["Segoe UI"])
    hint = ("达到设定 BPM 时播放指定音乐 · 多档满足取最高阈值" if unlocked
            else "默认五档全部禁用后解锁 DIY 档位")
    draw_text_hud(p, QRectF(240.0, label_y + 1.0, 350.0, 15.0), hint, 9.2,
                  rgb(130, 154, 188) if unlocked else rgb(124, 142, 166),
                  families=_BTN_FAM, align=Qt.AlignRight | Qt.AlignVCenter)


def draw_diy_row(p: QPainter, row: QRectF, idx: int, *, unlocked: bool, editing: bool,
                 bpm_text: str, bpm_has_value: bool, music_text: str, has_music: bool,
                 bpm_hot: bool = False, music_hot: bool = False, music_open: bool = False) -> None:
    p.save()
    p.setPen(QPen(rgb(150, 220, 255, 14), 0.8))
    p.drawLine(QPointF(row.x() + 4.0, row.bottom()), QPointF(row.right() - 4.0, row.bottom()))
    p.restore()
    draw_text_hud(p, QRectF(42.0, row.y(), 60.0, row.height()), f"档位 {idx + 1}", 9.8,
                  rgb(210, 228, 250) if unlocked else rgb(112, 126, 146), families=_BTN_FAM)
    br = QRectF(106.0, row.y() + 4.0, 64.0, 24.0)
    bp = rounded_path(br, 5.0)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(10, 16, 30, 40 if unlocked else 14))
    p.drawPath(bp)
    if not unlocked:
        bc = rgb(120, 140, 164, 34)
    elif editing:
        bc = rgb(120, 232, 255, 200)
    elif bpm_hot:
        bc = rgb(190, 230, 255, 130)
    else:
        bc = rgb(140, 210, 245, 52)
    p.setPen(QPen(bc, 1.0))
    p.setBrush(Qt.NoBrush)
    p.drawPath(bp)
    p.restore()
    if unlocked:
        tcol = rgb(250, 252, 255) if editing else (rgb(226, 242, 255) if bpm_has_value else rgb(116, 138, 168))
    else:
        tcol = rgb(96, 110, 130)
    draw_text_hud(p, br, bpm_text, 10.8, tcol, bold=editing, families=["Segoe UI", "Microsoft YaHei UI"],
                  align=Qt.AlignCenter)
    label_col = rgb(136, 160, 190) if unlocked else rgb(92, 106, 126)
    draw_text_hud(p, QRectF(176.0, row.y(), 36.0, row.height()), "BPM", 9.6, label_col, families=_BTN_FAM)
    draw_text_hud(p, QRectF(214.0, row.y(), 34.0, row.height()), "播放", 9.6, label_col, families=_BTN_FAM)
    mr = QRectF(250.0, row.y() + 4.0, 330.0, 24.0)
    mp = rounded_path(mr, 5.0)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(10, 16, 30, 44 if unlocked else 14))
    p.drawPath(mp)
    if not unlocked:
        mc = rgb(120, 140, 164, 32)
    elif music_open:
        mc = rgb(120, 232, 255, 190)
    elif music_hot:
        mc = rgb(185, 228, 255, 120)
    else:
        mc = rgb(140, 210, 245, 48)
    p.setPen(QPen(mc, 1.0))
    p.setBrush(Qt.NoBrush)
    p.drawPath(mp)
    p.restore()
    mt = rgb(94, 108, 128) if not unlocked else (rgb(124, 146, 178) if not has_music else rgb(218, 242, 254))
    draw_text_hud(p, QRectF(mr.x() + 9.0, mr.y(), mr.width() - 30.0, mr.height()), music_text, 9.8,
                  mt, families=_BTN_FAM, elide=True)
    ax = mr.right() - 14.0
    ay = mr.center().y()
    p.save()
    pen = QPen(rgb(214, 242, 255, 176) if unlocked else rgb(106, 126, 150, 72), 1.15)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.drawPolyline(QPolygonF([QPointF(ax - 4.0, ay - 2.0), QPointF(ax, ay + 2.2), QPointF(ax + 4.0, ay - 2.0)]))
    p.restore()


def draw_diy_music_drop(p: QPainter, drop: QRectF, rows: list[QRectF], labels: list[str], hot=None) -> None:
    _drop_panel(p, drop)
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
            p.setBrush(rgb(255, 255, 255, 14))
            p.drawPath(rounded_path(rr, 5.0))
            p.restore()
        draw_text_hud(p, QRectF(rr.x() + 8.0, rr.y(), rr.width() - 12.0, rr.height()), labels[i], 9.8,
                      rgb(166, 234, 254, 232) if i == 0 else rgb(226, 240, 252),
                      families=_BTN_FAM, elide=True)


# ----------------------------------------------------------------------
# 入场动效：轻量淡入 + 6px 垂直位移 + 扫描线
# ----------------------------------------------------------------------
def draw_assembly_reveal(p: QPainter, pix: QPixmap, progress: float,
                         frame: QRect = QRect(8, 8, 604, 844), cols: int = 4, rows: int = 6) -> None:
    e = hud_ease(max(0.0, min(1.0, float(progress))))
    dy = SHIFT_Y * (1.0 - e)
    p.save()
    p.setOpacity(0.12 + 0.88 * e)
    p.drawPixmap(QPointF(0.0, dy), pix)
    p.restore()
    fr = QRectF(frame)
    paint_scanline(p, fr, float(progress), alpha=92)


def draw_dialog_chrome(p: QPainter, w: float, h: float) -> None:
    paint_hud_shell(p, QRectF(8, 8, w - 16, h - 16), bg_opacity=100.0, radius=14.0)