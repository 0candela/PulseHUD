"""设置类弹窗共用的赛博边框/底图绘制件（按尺寸缓存，避免各窗口重复实现）。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QPainter, QPen, QPixmap

from ..painters.primitives import chamfer_path, draw_text, fill_rect, glow, lin_grad, rgb

_BACKDROP_CACHE: dict[tuple[int, int], QPixmap] = {}


def build_cyber_backdrop(w: float, h: float) -> QPixmap:
    """兼容旧调用：返回透明位图；统一背景由 paint_cyber_frame 绘制。"""
    key = (int(w), int(h))
    cached = _BACKDROP_CACHE.get(key)
    if cached is not None:
        return QPixmap(cached)
    pix = QPixmap(max(1, key[0]), max(1, key[1]))
    pix.fill(Qt.transparent)
    if len(_BACKDROP_CACHE) >= 4:
        _BACKDROP_CACHE.clear()
    _BACKDROP_CACHE[key] = pix
    return pix


def clip_cyber_surface(p: QPainter, w: float, h: float) -> None:
    """按统一辅助外观圆角裁剪任务/功能窗口。"""
    from ..aux_theme import aux_surface_path, current_config

    cfg = current_config()
    p.setClipPath(aux_surface_path(QRectF(0.0, 0.0, float(w), float(h)), cfg), Qt.IntersectClip)


def paint_cyber_frame(p: QPainter, w: float, h: float, chamfer: float = 16.0,
                      margin: float = 8.0) -> None:
    """统一辅助窗口表面入口：所有 Cyber 窗口共用背景/边框/圆角/阴影。"""
    from ..aux_theme import aux_surface_path, current_config, draw_aux_surface

    cfg = current_config()
    rect = QRectF(0.0, 0.0, float(w), float(h))
    p.save()
    p.setClipPath(aux_surface_path(rect, cfg), Qt.IntersectClip)
    draw_aux_surface(p, rect, cfg, radius=float(cfg.radius))
    p.restore()


def paint_neon_button(p: QPainter, rect: QRectF, text: str, *, primary: bool = False,
                      hot: bool = False, enabled: bool = True, px: float = 11.0) -> None:
    """轻量化全息幽灵按钮（设置窗内按钮统一为细发丝边胶囊，去掉切角实心块面）。"""
    from ..painters.primitives import rounded_path

    path = rounded_path(rect, min(9.0, rect.height() / 2.0))
    p.save()
    p.setBrush(Qt.NoBrush)
    if not enabled:
        fill = rgb(10, 16, 30, 24)
    elif primary:
        fill = rgb(56, 232, 255, 28 if hot else 16)
    elif hot:
        fill = rgb(255, 255, 255, 16)
    else:
        fill = rgb(10, 16, 30, 18)
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    p.drawPath(path)
    if not enabled:
        border = rgb(120, 140, 168, 30)
    elif primary:
        border = rgb(120, 232, 255, 152 if hot else 100)
    elif hot:
        border = rgb(190, 228, 255, 60)
    else:
        border = rgb(120, 220, 255, 34)
    p.setPen(QPen(border, 1.0))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()
    if not enabled:
        tc = rgb(104, 122, 146)
    elif primary or hot:
        tc = rgb(244, 250, 255)
    else:
        tc = rgb(206, 222, 242)
    draw_text(p, rect, text, px, tc, bold=bool(primary or hot),
              families=["Microsoft YaHei UI", "Microsoft YaHei"], align=Qt.AlignCenter)


def paint_toggle_switch(p: QPainter, rect: QRectF, on: bool, *, hot: bool = False) -> None:
    """轻量化全息胶囊开关：青蓝细线 + 微光，不使用高饱和渐变实心块。"""
    r = rect.adjusted(1, 1, -1, -1)
    rad = r.height() / 2.0
    p.save()
    if on:
        p.setPen(QPen(rgb(120, 232, 255, 146 if hot else 112), 1.0))
        p.setBrush(rgb(56, 232, 255, 34 if hot else 24))
    else:
        p.setPen(QPen(rgb(120, 140, 170, 62 if hot else 40), 1.0))
        p.setBrush(rgb(10, 16, 30, 36))
    p.drawRoundedRect(r, rad, rad)
    knob_r = max(2.0, rad - 3.2)
    cx = (r.right() - rad + 1.0) if on else (r.left() + rad - 1.0)
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(238, 252, 255, 240) if on else rgb(150, 168, 194, 176))
    p.drawEllipse(QPointF(cx, r.center().y()), knob_r, knob_r)
    p.restore()