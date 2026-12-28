"""主读数区：心脏 + 渐变心率数字 + BPM + 帝王引擎 + 未连接胶囊（移植 C# `PaintMain` / `PaintGildedEngine` / `PaintPill`）。"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTransform

from ...config.settings import BgCfg
from ..theme import with_alpha
from .heart import draw_styled_heart, heart_path, heart_style_id
from .primitives import (
    draw_text, fill_rect, glow, lin_grad, map_path, norm_text_path, rgb, rounded_path, translate_path,
    holo_stops,
)
from .curve_panel import paint_spark
from .digit_effects import paint_digits
from .soundwave import paint_soundwave

# C# PaintMain 固定坐标
HEART_CX = 24.7
HEART_CY = 52.0
BPM_X = 51.4
BPM_CENTER_Y = 52.0
SOUNDWAVE_RECT = QRectF(156.0, 31.0, 140.0, 42.0)

_BPM_FAMILIES = {
    0: ["Chakra Petch"],
    1: ["Bahnschrift SemiBold Condensed", "Bahnschrift"],
    2: ["Cascadia Code SemiBold", "Cascadia Code", "Consolas"],
    3: ["Bahnschrift SemiBold", "Bahnschrift"],
    4: ["Impact"],
    5: ["Arial Black", "Arial"],
}
_BPM_SIZES = {0: 42.0, 1: 47.0, 2: 40.0, 3: 45.0, 4: 47.0, 5: 40.0}
_BPM_SCALE_X = {1: 0.96, 2: 0.95, 5: 0.88}
_BPM_SHEAR = {3: -0.17}


@dataclass
class Heart3DState:
    """主悬浮窗 3D 心脏绘制状态（灵魂同步率设置窗 / 主窗口共用）。"""
    renderer: object
    tint: QColor
    scale_pct: int = 12
    particles: int = 120
    beat_env: float = 0.0
    motion: str = "spin"
    speed: float = 1.0
    fx: str = "glow"
    gradient: tuple[QColor, QColor, QColor] | None = None
    grad_angle: float = 35.0


@dataclass
class ReadoutState:
    hr: int
    connected: bool = False
    pulse: float = 0.0
    heart_image: QPixmap | None = None
    status_text: str = ""
    show_data: bool = True  # 兼容旧字段：show_data=True 也视作已连接
    tick_time: float | None = None
    history: tuple[int, ...] | list[int] = ()
    decor_on: list[bool] | tuple[bool, ...] | None = None
    heart_3d: Heart3DState | None = None
    music_playing: bool = False


def heart_pulse_from_age(age_sec: float | None) -> float:
    if age_sec is None or age_sec < 0.0 or age_sec >= 0.45:
        return 0.0
    return 0.16 * math.exp(-age_sec * 9.0) * math.cos(age_sec * 26.0)


def has_custom_bpm_font() -> bool:
    from .. import theme
    theme.ensure_fonts()
    fams = theme._available_families or set()
    return "Chakra Petch" in fams


def build_bpm_path(text: str, kind: int, has_custom: bool, size_scale: float = 1.0) -> QPainterPath:
    kind = max(0, min(5, int(kind)))
    em = _BPM_SIZES[kind] * float(size_scale)
    bold = kind == 0
    fams = _BPM_FAMILIES.get(kind, _BPM_FAMILIES[0])
    if kind == 0 and not has_custom:
        em = 38.0
    return norm_text_path(
        text, em, families=fams, bold=bold,
        scale_x=_BPM_SCALE_X.get(kind, 1.0), shear=_BPM_SHEAR.get(kind, 0.0),
    )


def _font_stops(c1: QColor, c2: QColor):
    return [(0.0, c1), (0.30, c1), (0.70, c2), (1.0, c2)]


def _paint_default_heart(p: QPainter, path: QPainterPath, b: QRectF, tt: float, pulse_scale: float, cx: float) -> None:
    """C# 12847~12955：默认棱角心（描边 + EKG + 故障扫描切片）。"""
    dpul = 0.5 + 0.5 * math.sin(tt * 2.6)
    glow(p, b.x() + b.width() / 2, b.y() + b.height() / 2, b.width(), rgb(190, 212, 240), int(24 + 26 * dpul))
    pen = QPen(rgb(38, 190, 210, 235), 6.0)
    pen.setJoinStyle(Qt.RoundJoin)
    p.save()
    p.setBrush(Qt.NoBrush)
    p.setPen(pen)
    p.drawPath(path)
    pen2 = QPen(rgb(80, 214, 228, 246), 3.2)
    pen2.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen2)
    p.drawPath(path)
    g = lin_grad(QRectF(b.x(), b.y(), b.width(), b.height()), [(0.0, rgb(248, 251, 255)), (1.0, rgb(176, 202, 238))], 55.0)
    pen3 = QPen(QBrush(g), 1.5)
    pen3.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen3)
    p.drawPath(path)
    p.restore()

    # EKG 折线（局部 32 坐标）
    ekg_pts = [(7.6, 15.4), (11.6, 15.4), (13.1, 12.4), (15.0, 18.4), (16.8, 13.9), (18.2, 15.4), (24.4, 15.4)]
    tr = QTransform()
    tr.translate(cx, HEART_CY)
    tr.scale(pulse_scale, pulse_scale)
    tr.translate(-16.0, -16.0)
    ekg = QPainterPath()
    mapped = [tr.map(QPointF(x, y)) for x, y in ekg_pts]
    ekg.moveTo(mapped[0])
    for pt in mapped[1:]:
        ekg.lineTo(pt)
    eg = lin_grad(b, [(0.0, rgb(120, 235, 255, 220)), (1.0, rgb(255, 150, 220, 220))], 0.0)
    ep = QPen(QBrush(eg), 1.15)
    ep.setJoinStyle(Qt.RoundJoin)
    ep.setCapStyle(Qt.RoundCap)
    p.save()
    p.setBrush(Qt.NoBrush)
    p.setPen(ep)
    p.drawPath(ekg)
    p.restore()

    # 故障扫描切片
    seed = int(time.time() * 1000.0) // 170 % 0x7FFFFFFF
    rnd = random.Random(seed)
    ratios = [0.26, 0.5, 0.66, 0.84]
    heights = [2.4, 1.8, 2.2, 2.0]
    for i, (ry, rh) in enumerate(zip(ratios, heights)):
        y0 = b.y() + b.height() * ry
        dx = (rnd.random() * 2.0 - 1.0) * 2.8
        p.save()
        p.setClipRect(QRectF(b.x() - 8.0, y0, b.width() + 16.0, rh), Qt.IntersectClip)
        col = rgb(56, 232, 255, 160) if i == 1 else rgb(244, 114, 182, 160)
        pen4 = QPen(col, 1.4)
        pen4.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen4)
        p.setBrush(Qt.NoBrush)
        p.drawPath(translate_path(path, dx * 0.75, 0.0))
        pen5 = QPen(rgb(240, 246, 255, 248), 1.5)
        pen5.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen5)
        p.drawPath(translate_path(path, dx, 0.0))
        pen6 = QPen(rgb(220, 232, 250, 125), 1.0)
        p.setPen(pen6)
        mid = y0 + rh * 0.5
        p.drawLine(QPointF(b.x() - 5.0 + dx, mid), QPointF(b.x() - 0.3 + dx * 1.3, mid))
        p.drawLine(QPointF(b.right() + 0.5 + dx, mid + 0.4), QPointF(b.right() + 5.5 + dx * 1.2, mid + 0.4))
        p.restore()
        if rnd.random() < 0.45:
            gx = (b.x() - 4.5 + dx) if rnd.randrange(2) == 0 else (b.right() + 2.0 + dx)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(226, 236, 252, 165))
            p.drawRect(QRectF(gx, y0 + rh * 0.3, 2.2, 1.0))
            p.restore()


def _paint_gilded_engine(p: QPainter, min_left: float, top: float, bottom: float, right_edge: float, tt: float) -> None:
    h = bottom - top
    if h < 6.0 or right_edge - min_left < 24.0:
        return
    path = norm_text_path("帝王引擎", 24.0, families=["Microsoft YaHei UI", "Microsoft YaHei"], bold=True)
    b = path.boundingRect()
    if b.width() <= 0 or b.height() <= 0:
        return
    sc = h / b.height()
    if b.width() * sc > right_edge - min_left:
        sc = (right_edge - min_left) / b.width()
    # 先按 -0.10 shear（GDI+ 写法等价：shift = shear * y，但为贴近原图用 QTransform 同序）
    tr = QTransform()
    tr.scale(sc, sc)
    tr.shear(-0.10, 0.0)
    path = tr.map(path)
    rb = path.boundingRect()
    path = translate_path(path, right_edge - rb.right(), bottom - rb.bottom())
    rb = path.boundingRect()
    p.save()
    p.setBrush(Qt.NoBrush)
    pen = QPen(rgb(255, 170, 44, 78), 3.4)
    pen.setJoinStyle(Qt.RoundJoin)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.drawPath(path)
    pen2 = QPen(rgb(255, 214, 120, 120), 1.5)
    pen2.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen2)
    p.drawPath(path)
    gold = lin_grad(QRectF(rb.x(), rb.y() - 0.5, rb.width(), rb.height() + 1.0), [
        (0.0, rgb(255, 250, 224)), (0.28, rgb(255, 224, 130)), (0.55, rgb(247, 178, 52)),
        (0.80, rgb(196, 118, 20)), (1.0, rgb(255, 226, 138)),
    ], 90.0)
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(gold))
    p.drawPath(path)
    edge = QPen(rgb(255, 248, 220, 190), 0.7)
    edge.setJoinStyle(Qt.RoundJoin)
    p.setPen(edge)
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    # 流光
    cyc = (tt * 1000.0 % 2600.0) / 2600.0
    bx = rb.x() - 30.0 + (rb.width() + 60.0) * cyc
    p.setClipPath(path, Qt.IntersectClip)
    shine = QRectF(bx, rb.y() - 1.0, 26.0, rb.height() + 2.0)
    p.fillRect(shine, lin_grad(shine, [(0.0, rgb(255, 255, 255, 0)), (0.5, rgb(255, 255, 255, 140)),
                                        (1.0, rgb(255, 255, 255, 0))], 0.0))
    p.restore()


def paint_readout(p: QPainter, width: float, state: ReadoutState, cfg: BgCfg, t: float,
                  font_a: QColor, font_b: QColor) -> None:
    connected = bool(state.connected or state.show_data)
    hr = int(state.hr or 0) if connected else 0
    tt = state.tick_time if state.tick_time is not None else t
    pulse = float(state.pulse if connected else 0.0)
    text = str(hr) if hr > 0 else "--"
    has_custom = has_custom_bpm_font()
    fk = max(0, min(5, int(cfg.fontstyle)))

    # —— 心脏 ——
    use_3d = (cfg.heart == "preset:3d")
    if use_3d:
        h3 = state.heart_3d
        if h3 is None:
            from .glb_heart import GlbHeartRenderer, builtin_heart_model, heart3d_gradient, heart3d_tint
            h3 = Heart3DState(
                renderer=GlbHeartRenderer(builtin_heart_model(), source_key="builtin"),
                tint=heart3d_tint(cfg, hr, tt),
                scale_pct=int(cfg.heart3d_scale), particles=int(cfg.heart3d_particles),
                motion=cfg.heart3d_motion, speed=float(cfg.heart3d_speed), fx=cfg.heart3d_fx,
                gradient=heart3d_gradient(cfg), grad_angle=float(cfg.heart3d_gangle),
            )
        base = 32.0
        pulsed = max(0.15, 1.0 + pulse + (float(h3.scale_pct) / 100.0) * float(h3.beat_env) * 0.75)
        rect = QRectF(HEART_CX - base / 2.0, HEART_CY - base / 2.0, base, base)
        h3.renderer.paint(p, rect, h3.tint, tt * 36.0, pulse_scale=pulsed,
                          particles=h3.particles, t=tt, motion=h3.motion,
                          speed=h3.speed, fx=h3.fx, gradient=h3.gradient,
                          grad_angle=h3.grad_angle)
    elif state.heart_image is not None and not state.heart_image.isNull():
        hw = 30.0 * (1.0 + pulse)
        hh = 27.0 * (1.0 + pulse)
        rect = QRectF(HEART_CX - hw / 2.0, HEART_CY - hh / 2.0, hw, hh)
        p.save()
        p.setPen(Qt.NoPen)
        gr = QRectF(rect.x() - 2.0, rect.y() - 2.0, rect.width() + 4.0, rect.height() + 4.0)
        rg = glow
        rg(p, rect.center().x(), rect.center().y(), max(rect.width(), rect.height()) * 0.78, rgb(168, 220, 255), 70)
        ratio = min(hw / max(1, state.heart_image.width()), hh / max(1, state.heart_image.height()))
        dw, dh = state.heart_image.width() * ratio, state.heart_image.height() * ratio
        p.drawPixmap(QRectF(HEART_CX - dw / 2.0, HEART_CY - dh / 2.0, dw, dh), state.heart_image,
                     QRectF(state.heart_image.rect()))
        p.restore()
    else:
        scale = 27.0 / 32.0 * (1.0 + pulse)
        tr = QTransform()
        tr.translate(HEART_CX, HEART_CY)
        tr.scale(scale, scale)
        tr.translate(-16.0, -16.0)
        hp = tr.map(heart_path())
        hb = hp.boundingRect()
        style = heart_style_id(cfg.heart)
        if style != 0:
            # 原版心体绘制
            p.save()
            p.translate(0.0, 0.0)
            p.restore()
            # 平移使 bounds 中心精确落在 (24.7,52)
            hp = translate_path(hp, HEART_CX - (hb.x() + hb.width() / 2.0), HEART_CY - (hb.y() + hb.height() / 2.0))
            hb = hp.boundingRect()
            draw_styled_heart(p, style, hp, hb, tt)
        else:
            hp = translate_path(hp, HEART_CX - (hb.x() + hb.width() / 2.0), HEART_CY - (hb.y() + hb.height() / 2.0))
            hb = hp.boundingRect()
            _paint_default_heart(p, hp, hb, tt, scale, HEART_CX)

    # —— BPM 数字 ——
    b0 = build_bpm_path("0", fk, has_custom, 1.0).boundingRect()
    base_top = BPM_CENTER_Y - b0.height() / 2.0
    base_bottom = base_top + b0.height()
    digit_path = build_bpm_path(text, fk, has_custom, 1.0)
    db = digit_path.boundingRect()
    digit_path = translate_path(digit_path, BPM_X - db.x(), base_top - db.y())
    db = digit_path.boundingRect()
    dig_right = db.right()
    dig_top, dig_bottom = db.y(), db.bottom()

    p.save()
    if hr > 0:
        # 柔和深色投影：让霓虹渐变数字在亮壁纸/0% 纯透模式下依然锐利可读
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(4, 8, 18, 54))
        for dx, dy in ((-1.2, 1.0), (1.2, 1.0)):
            p.drawPath(translate_path(digit_path, dx, dy))
        p.setBrush(QColor(4, 8, 18, 132))
        p.drawPath(translate_path(digit_path, 0.0, 1.7))
        p.restore()
        paint_digits(p, digit_path, db, cfg, font_a, font_b, tt)
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(110, 118, 135))
        p.drawPath(digit_path)
    p.restore()

    # —— BPM 小标 ——
    bpm_path = norm_text_path("BPM", 7.7, families=["Microsoft YaHei UI", "Microsoft YaHei"], bold=True)
    bb = bpm_path.boundingRect()
    bpm_path = translate_path(bpm_path, db.right() + 12.0 - bb.x(), base_bottom - bb.bottom())
    bb2 = bpm_path.boundingRect()
    p.save()
    p.setPen(Qt.NoPen)
    # BPM 小标：先垫一层深色微阴影，避免亮色壁纸上粉字发虚
    p.setBrush(QColor(4, 8, 18, 150))
    p.drawPath(translate_path(bpm_path, 0.0, 1.1))
    bg = lin_grad(QRectF(bb2.x(), bb2.y(), bb2.width(), bb2.height()),
                  _font_stops(font_a, font_b), float(cfg.fontangle))
    p.setBrush(QBrush(bg))
    p.drawPath(bpm_path)
    p.restore()

    engine_active = hr >= 169 and cfg.engine
    if engine_active:
        _paint_gilded_engine(p, bb2.right() + 7.0, dig_top, dig_bottom, 308.0, tt)
    else:
        # 右侧空白区：有音乐播放时律动，无音乐时保持待机特效
        paint_soundwave(
            p, SOUNDWAVE_RECT, getattr(cfg, "soundwave_style", 0), t,
            bool(state.music_playing),
            opacity=1.0 if connected else 0.72,
        )

    if not connected:
        paint_pill(p)
    else:
        paint_spark(p, QRectF(10.0, 86.0, 300.0, 44.0), cfg, t, state.history or (), state.decor_on)


def paint_pill(p: QPainter) -> None:
    """未连接时的「连接手环」胶囊（C# PaintPill）。"""
    r = QRectF(106.0, 94.0, 108.0, 32.0)
    path = rounded_path(r, 16.0)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(90, 200, 255, 20))
    p.drawPath(path)
    pen = QPen(rgb(90, 200, 255, 70), 1.0)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    pen2 = QPen(rgb(150, 170, 200), 1.3)
    pen2.setCapStyle(Qt.RoundCap)
    p.setPen(pen2)
    x, y = r.x() + 22.0, r.y() + 7.0
    p.drawLine(QPointF(x, y), QPointF(x, y + 15.0))
    p.drawLine(QPointF(x, y), QPointF(x + 7.0, y + 4.5))
    p.drawLine(QPointF(x + 7.0, y + 4.5), QPointF(x + 2.5, y + 9.5))
    p.drawLine(QPointF(x + 2.5, y + 9.5), QPointF(x + 7.0, y + 14.0))
    p.drawLine(QPointF(x + 7.0, y + 14.0), QPointF(x, y + 18.5))
    p.restore()
    draw_text(p, QRectF(r.x() + 30.0, r.y(), r.width() - 34.0, r.height()), "连接手环", 11.0,
              rgb(205, 215, 232), bold=True, align=Qt.AlignCenter)