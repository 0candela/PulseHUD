"""独立「世界树核心」窗口：快速连点世界树核心圆球 5 次后弹出的隐藏终端。

它与「恐怖片模式」完全独立：只展示世界树核心全息动画、当前树样式 / 粒子 / 3D 景深，
并可一键打开树样式设置。窗口默认弹出在监测面板右侧。
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QDialog

from ...config.world_tree import WorldTreeConfig, style_spec
from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.primitives import chamfer_path, draw_text, rgb
from .cyber_frame import build_cyber_backdrop, clip_cyber_surface, paint_cyber_frame, paint_neon_button
from .holo_paint import draw_holo_title, draw_settings_button

CW, CH = 460.0, 432.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_CLOSE_RECT = QRectF(CW - 46.0, 16.0, 28.0, 28.0)
_SETTINGS_RECT = QRectF(CW - 46.0 - 8.0 - 28.0, 16.0, 28.0, 28.0)
_HERO_RECT = QRectF(26.0, 66.0, CW - 52.0, 190.0)
_STAT_Y, _STAT_H, _STAT_GAP = 272.0, 66.0, 8.0
_STYLE_BTN_RECT = QRectF(26.0, CH - 50.0, 154.0, 32.0)
_CLOSE_BTN_RECT = QRectF(CW - 102.0, CH - 50.0, 76.0, 32.0)

_PARTICLES = [
    # (angle, orbit_radius, size, angular_speed, phase, alt)
    (0.2, 116.0, 1.5, 0.42, 0.3, False), (1.4, 94.0, 1.1, -0.55, 1.8, True),
    (2.3, 132.0, 1.7, 0.30, 2.5, False), (3.1, 76.0, 1.0, 0.72, 0.9, False),
    (3.9, 108.0, 1.4, -0.46, 3.0, True), (4.7, 142.0, 1.2, 0.26, 1.2, False),
    (5.5, 88.0, 1.6, 0.62, 2.1, False), (0.9, 152.0, 1.0, -0.33, 4.0, True),
    (2.8, 60.0, 0.9, 0.86, 0.5, False), (4.2, 122.0, 1.3, 0.38, 2.9, False),
    (5.9, 100.0, 1.1, -0.58, 1.1, True), (1.9, 70.0, 1.5, 0.66, 3.6, False),
    (0.5, 138.0, 0.9, 0.28, 2.0, False), (3.5, 112.0, 1.2, -0.40, 0.8, True),
    (4.9, 82.0, 1.0, 0.52, 3.2, False), (2.1, 146.0, 1.4, 0.24, 1.6, False),
    (5.3, 126.0, 1.0, -0.34, 2.7, False), (1.1, 104.0, 1.3, 0.48, 4.3, True),
    (3.3, 64.0, 0.9, 0.78, 1.4, False), (4.4, 136.0, 1.1, -0.29, 0.2, False),
    (0.0, 90.0, 1.4, 0.58, 2.4, True), (2.6, 118.0, 1.0, -0.44, 3.9, False),
    (5.8, 74.0, 1.2, 0.70, 1.0, False), (3.7, 150.0, 0.9, 0.24, 2.2, False),
]

_STATS = (
    ("当前树样式", lambda cfg: style_spec(cfg.style).title),
    ("粒子密度", lambda cfg: f"{int(cfg.particle_density)}%"),
    ("3D 景深", lambda cfg: f"{int(cfg.depth_3d)}%"),
)


def _line_color(tk, base_alpha: int) -> QColor:
    """普通分隔线：取统一边框色相，Alpha 随背景不透明度联动。"""
    col = QColor(tk.border_strong)
    col.setAlpha(max(1, min(255, int(tk.alpha_for(base_alpha)))))
    return col


def close_rect() -> QRectF:
    return QRectF(_CLOSE_RECT)


def settings_rect() -> QRectF:
    return QRectF(_SETTINGS_RECT)


def hero_rect() -> QRectF:
    return QRectF(_HERO_RECT)


def style_button_rect() -> QRectF:
    return QRectF(_STYLE_BTN_RECT)


def close_button_rect() -> QRectF:
    return QRectF(_CLOSE_BTN_RECT)


def stat_rect(index: int) -> QRectF:
    w = (_HERO_RECT.width() - _STAT_GAP * 2.0) / 3.0
    return QRectF(_HERO_RECT.left() + int(index) * (w + _STAT_GAP), _STAT_Y, w, _STAT_H)


def _glow_at(p: QPainter, x: float, y: float, radius: float, col: tuple[int, int, int], alpha: float) -> None:
    if alpha <= 0.004 or radius <= 0.5:
        return
    g = QRadialGradient(QPointF(x, y), radius)
    g.setColorAt(0.0, rgb(col[0], col[1], col[2], int(255 * alpha)))
    g.setColorAt(0.35, rgb(col[0], col[1], col[2], int(150 * alpha)))
    g.setColorAt(0.7, rgb(col[0], col[1], col[2], int(42 * alpha)))
    g.setColorAt(1.0, rgb(col[0], col[1], col[2], 0))
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(g))
    p.drawEllipse(QPointF(x, y), radius, radius)
    p.restore()


class WorldTreeCoreDialog(QDialog):
    """世界树核心隐藏终端（圆球五连点的独立弹窗，不是恐怖片模式）。"""

    def __init__(self, parent=None, config: WorldTreeConfig | None = None, *, on_open_style=None) -> None:
        super().__init__(parent)
        self.config = (config.copy() if isinstance(config, WorldTreeConfig) else WorldTreeConfig())
        self._on_open_style = on_open_style
        self._hot_key = ""
        self._drag = False
        self._drag_off = QPointF()
        self._t0 = time.monotonic()
        self._bg = build_cyber_backdrop(CW, CH)
        self.setWindowTitle("世界树核心")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(CW), int(CH))
        self.setMouseTracking(True)
        self._timer = QTimer(self)
        self._timer.setInterval(55)
        self._timer.timeout.connect(self._tick)

    # ------------------------------------------------------------------
    def set_config(self, config: WorldTreeConfig) -> None:
        if isinstance(config, WorldTreeConfig):
            self.config = config.copy()
            self.update()

    def _tick(self) -> None:
        if self.isVisible():
            self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        self._t0 = time.monotonic()
        if not self._timer.isActive():
            self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    def _hit_at(self, pos: QPointF) -> str:
        if _CLOSE_RECT.contains(pos) or _CLOSE_BTN_RECT.contains(pos):
            return "close"
        if _SETTINGS_RECT.contains(pos):
            return "settings"
        if _STYLE_BTN_RECT.contains(pos):
            return "style"
        return ""

    def _is_draggable(self, pos: QPointF) -> bool:
        return (4.0 <= pos.y() < 48.0 and not _CLOSE_RECT.contains(pos)
                and not _SETTINGS_RECT.contains(pos))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        if self._is_draggable(pos):
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
            return
        key = self._hit_at(pos)
        if key == "close":
            self.close()
        elif key in ("style", "settings"):
            if self._on_open_style is not None:
                self._on_open_style()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        pos = event.position()
        key = self._hit_at(pos)
        if key != self._hot_key:
            self._hot_key = key
            self.update()
        if key in ("close", "style", "settings"):
            self.setCursor(Qt.PointingHandCursor)
        elif self._is_draggable(pos):
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hot_key:
            self._hot_key = ""
            self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True)
        clip_cyber_surface(p, CW, CH)
        p.drawPixmap(0, 0, self._bg)
        paint_cyber_frame(p, CW, CH)
        self._paint_header(p)
        self._paint_hero(p)
        self._paint_stats(p)
        self._paint_footer(p)
        p.end()

    def _paint_header(self, p: QPainter) -> None:
        spec = self.config.spec
        draw_holo_title(p, "世界树核心", 24.0, 14.0, 17.5, 88)
        draw_text(p, QRectF(236.0, 20.0, _SETTINGS_RECT.left() - 8.0 - 236.0, 16.0),
                  "WORLD TREE // CORE", 9.0,
                  rgb(146, 182, 222), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_settings_button(p, _SETTINGS_RECT, hot=self._hot_key == "settings")
        cr = _CLOSE_RECT
        hot = self._hot_key == "close"
        p.save()
        p.setBrush(rgb(56, 232, 255, 44) if hot else rgb(18, 30, 56, 120))
        p.setPen(Qt.NoPen)
        p.drawEllipse(cr)
        p.setPen(QPen(rgb(214, 240, 255, 230), 1.8))
        cx, cy = cr.center().x(), cr.center().y()
        p.drawLine(QPointF(cx - 5, cy - 5), QPointF(cx + 5, cy + 5))
        p.drawLine(QPointF(cx + 5, cy - 5), QPointF(cx - 5, cy + 5))
        p.restore()
        p.setPen(QPen(rgb(spec.accent[0], spec.accent[1], spec.accent[2], 90), 1.0))
        p.drawLine(QPointF(22.0, 54.0), QPointF(CW - 22.0, 54.0))

    def _paint_hero(self, p: QPainter) -> None:
        spec = self.config.spec
        t = time.monotonic() - self._t0
        card = _HERO_RECT
        path = chamfer_path(card, 9.0)
        cx, cy = card.center().x(), card.center().y() + 2.0
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        bg = QLinearGradient(card.left(), card.top(), card.right(), card.bottom())
        bg.setColorAt(0.0, rgb(spec.bg_top[0], spec.bg_top[1], spec.bg_top[2], 236))
        bg.setColorAt(0.55, rgb(7, 14, 30, 224))
        bg.setColorAt(1.0, rgb(spec.bg_bottom[0], spec.bg_bottom[1], spec.bg_bottom[2], 236))
        p.fillRect(card, bg)
        _glow_at(p, cx, cy, 140.0, spec.accent, 0.20)
        # 背景透视网格线
        p.setPen(QPen(rgb(spec.accent[0], spec.accent[1], spec.accent[2], 28), 0.8))
        for yy in (card.top() + 36.0, card.top() + 72.0, card.bottom() - 36.0):
            p.drawLine(QPointF(card.left(), yy), QPointF(card.right(), yy))
        for xx in (card.left() + 68.0, card.left() + 136.0, card.right() - 136.0, card.right() - 68.0):
            p.drawLine(QPointF(xx, card.top()), QPointF(cx + (xx - cx) * 0.45, card.bottom()))
        # 绕核粒子
        prim = spec.particle
        alt = spec.particle_alt
        for ang0, orbit, size, speed, phase, is_alt in _PARTICLES:
            ang = ang0 + t * speed
            rad = orbit * (0.78 + 0.22 * math.sin(t * 0.85 + phase))
            px = cx + math.cos(ang) * rad
            py = cy + math.sin(ang) * rad * 0.56 + math.sin(t * 1.1 + phase * 1.7) * 3.0
            twinkle = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(t * 1.8 + phase * 2.2))
            col = alt if is_alt else prim
            _glow_at(p, px, py, size * 8.0, col, 0.22 * twinkle)
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(*col, int(232 * twinkle)))
            p.drawEllipse(QPointF(px, py), size * 0.72, size * 0.72)
        # 三条倾角不同的旋转全息轨道
        for rx, ry, base_deg, speed, span_deg, width in (
            (106.0, 32.0, -16.0, 36.0, 120.0, 1.4),
            (94.0, 27.0, 58.0, -48.0, 96.0, 1.2),
            (116.0, 35.0, 112.0, 28.0, 78.0, 1.0),
        ):
            p.save()
            p.translate(cx, cy)
            p.rotate(base_deg + math.sin(t * 0.35 + rx * 0.01) * 5.0)
            angle = math.radians(t * speed % 360.0)
            rect = QRectF(-rx, -ry, rx * 2.0, ry * 2.0)
            pen = QPen(rgb(spec.accent[0], spec.accent[1], spec.accent[2], 164), width)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawArc(rect, int(math.degrees(angle) * 16.0), int(span_deg * 16.0))
            p.drawArc(rect, int((math.degrees(angle) + 180.0) * 16.0), int(span_deg * 12.0))
            # 轨道上的光点
            a = angle % math.tau
            for k in range(2):
                ak = a - k * 0.16 * (1 if speed > 0 else -1)
                ox = math.cos(ak) * rx
                oy = math.sin(ak) * ry
                _glow_at(p, ox, oy, 12.0 - k * 3.0, spec.core, (0.85 - k * 0.28) * 0.75)
                p.setPen(Qt.NoPen)
                p.setBrush(rgb(*spec.core, int(238 - k * 60)))
                p.drawEllipse(QPointF(ox, oy), 2.4 - k * 0.5, 2.4 - k * 0.5)
            p.restore()
        # 核心呼吸 + 扩散脉冲环
        pulse = 0.5 + 0.5 * math.sin(t * 1.75)
        _glow_at(p, cx, cy, 66.0 + 9.0 * pulse, spec.accent, 0.30 + 0.20 * pulse)
        _glow_at(p, cx, cy, 36.0 + 4.0 * pulse, spec.core, 0.46 + 0.26 * pulse)
        ring_t = (t * 0.62) % 1.0
        ring_r = 26.0 + ring_t * 42.0
        ring_a = int(150 * (1.0 - ring_t))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgb(*spec.core, ring_a), 1.2))
        p.drawEllipse(QPointF(cx, cy), ring_r, ring_r * 0.92)
        # 中央核心球体
        orb_r = 24.0
        og = QRadialGradient(QPointF(cx - 8.0, cy - 9.0), orb_r * 1.9)
        og.setColorAt(0.0, rgb(255, 255, 255, 245))
        og.setColorAt(0.28, rgb(*spec.core, 238))
        og.setColorAt(0.62, rgb(*spec.accent, 224))
        og.setColorAt(1.0, rgb(spec.bg_top[0] + 10, spec.bg_top[1] + 18, spec.bg_top[2] + 34, 240))
        p.setPen(QPen(rgb(*spec.core, 228), 1.4))
        p.setBrush(QBrush(og))
        p.drawEllipse(QPointF(cx, cy), orb_r, orb_r)
        p.setPen(QPen(rgb(255, 255, 255, 150), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(cx - orb_r - 5.0, cy - orb_r - 5.0, (orb_r + 5) * 2.0, (orb_r + 5) * 2.0),
                  int((t * 80.0) % 360 * 16), int(70 * 16))
        p.drawArc(QRectF(cx - orb_r - 11.0, cy - orb_r - 11.0, (orb_r + 11) * 2.0, (orb_r + 11) * 2.0),
                  int((-t * 55.0 + 140.0) % 360 * 16), int(38 * 16))
        # 核心内高光
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(255, 255, 255, 150))
        p.drawEllipse(QPointF(cx - 8.5, cy - 9.0), 6.2, 4.2)
        # 四角标签
        draw_text(p, QRectF(card.left() + 14.0, card.top() + 10.0, 170.0, 14.0),
                  "CORE LINK // ONLINE", 8.2, rgb(spec.leaf[0], spec.leaf[1], spec.leaf[2], 196),
                  families=_FAM)
        draw_text(p, QRectF(card.right() - 154.0, card.bottom() - 24.0, 140.0, 14.0),
                  "TAP ×5 // HIDDEN NODE", 8.2, rgb(spec.accent[0], spec.accent[1], spec.accent[2], 188),
                  families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        p.restore()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgb(spec.accent[0], spec.accent[1], spec.accent[2], 120), 1.0))
        p.drawPath(path)

    def _paint_stats(self, p: QPainter) -> None:
        spec = self.config.spec
        tk = current_tokens()
        for i, (label, getter) in enumerate(_STATS):
            r = stat_rect(i)
            # 普通统计卡：统一 card 底板；树样式语义色仅保留在数值文字与低透明强调 Glow
            draw_aux_panel(p, r, role="card", accent=QColor(*spec.accent),
                           glow=True, tokens=tk)
            draw_text(p, QRectF(r.left() + 12.0, r.top() + 9.0, r.width() - 24.0, 16.0), label,
                      8.6, rgb(138, 168, 204), families=_FAM)
            draw_text(p, QRectF(r.left() + 12.0, r.top() + 31.0, r.width() - 24.0, 24.0),
                      getter(self.config), 12.8, rgb(*spec.leaf), bold=True, families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter)
        draw_text(p, QRectF(26.0, 348.0, CW - 52.0, 18.0),
                  "核心已唤醒 · 世界树样式设置实时联动", 9.2, rgb(158, 190, 224), families=_FAM)
        draw_text(p, QRectF(26.0, 348.0, CW - 52.0, 18.0),
                  "INDEPENDENT // CORE", 8.2, rgb(spec.accent[0], spec.accent[1], spec.accent[2], 165),
                  families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)

    def _paint_footer(self, p: QPainter) -> None:
        tk = current_tokens()
        p.setPen(QPen(_line_color(tk, 70), 1.0))
        p.drawLine(QPointF(22.0, CH - 60.0), QPointF(CW - 22.0, CH - 60.0))
        paint_neon_button(p, _STYLE_BTN_RECT, "树样式设置", hot=self._hot_key == "style", px=10.4)
        paint_neon_button(p, _CLOSE_BTN_RECT, "关闭", primary=True, hot=self._hot_key == "close", px=10.6)