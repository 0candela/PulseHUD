"""声波律动独立设置窗口：6 种可预览样式，支持「音乐律动 / 待机特效」两种状态预览。"""

from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QDialog

from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.primitives import chamfer_path, draw_text, lin_grad, rgb, rounded_path
from ..painters.soundwave import (
    SOUNDWAVE_COUNT,
    paint_soundwave,
    soundwave_name,
)
from .hud_paint import draw_chip, draw_close_button, draw_holo_title, draw_section_title
from .hud_shell import begin_hud_dialog, end_hud_dialog

MW, MH = 620.0, 520.0
_CLOSE_RECT = QRectF(MW - 50.0, 16.0, 28.0, 28.0)
_PREVIEW_RECT = QRectF(28.0, 76.0, MW - 56.0, 132.0)
_CHIP_MUSIC = QRectF(28.0, 220.0, 124.0, 28.0)
_CHIP_IDLE = QRectF(160.0, 220.0, 124.0, 28.0)
_CARD_X, _CARD_Y, _CARD_W, _CARD_H = 28.0, 260.0, 180.0, 92.0
_CARD_GX, _CARD_GY = 12.0, 10.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_ACCENT_A = rgb(56, 232, 255)
_ACCENT_B = rgb(244, 114, 182)


def close_rect() -> QRectF:
    return QRectF(_CLOSE_RECT)


def preview_rect() -> QRectF:
    return QRectF(_PREVIEW_RECT)


def mode_chip_rects() -> tuple[QRectF, QRectF]:
    return QRectF(_CHIP_MUSIC), QRectF(_CHIP_IDLE)


def card_rect(i: int) -> QRectF:
    col, row = i % 3, i // 3
    return QRectF(
        _CARD_X + col * (_CARD_W + _CARD_GX),
        _CARD_Y + row * (_CARD_H + _CARD_GY),
        _CARD_W, _CARD_H,
    )


def build_wave_backdrop() -> QPixmap:
    """声波设置窗不再使用旧赛博底图：背景由统一 HUD 壳层实时绘制。"""
    pix = QPixmap(int(MW), int(MH))
    pix.fill(Qt.transparent)
    return pix


class SoundWaveSettingsDialog(QDialog):
    """声波律动独立窗口；点击样式卡立即写入 cfg 草稿并回调刷新主窗预览。"""

    def __init__(self, parent=None, *, cfg, on_changed=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self._on_changed = on_changed
        self._hot_hit = 0
        self._drag = False
        self._drag_off = QPointF()
        self._preview_playing = True
        self._t0 = time.monotonic()

        self.setWindowTitle("声波律动设置")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(MW), int(MH))
        self._bg = build_wave_backdrop()
        self.setMouseTracking(True)

        self._timer = QTimer(self)
        self._timer.setInterval(60)  # ~16fps：只在窗口可见时刷新预览与卡片声波
        self._timer.timeout.connect(self._tick)

    # ------------------------------------------------------------------
    # 状态 / 命中
    # ------------------------------------------------------------------
    def style(self) -> int:
        try:
            return max(0, min(SOUNDWAVE_COUNT - 1, int(self.cfg.soundwave_style)))
        except (TypeError, ValueError):
            return 0

    def _hit_test(self, pos: QPointF) -> int:
        if _CLOSE_RECT.contains(pos):
            return 99
        if _CHIP_MUSIC.contains(pos):
            return 1
        if _CHIP_IDLE.contains(pos):
            return 2
        for i in range(SOUNDWAVE_COUNT):
            if card_rect(i).contains(pos):
                return 10 + i
        return 0

    def _set_style(self, idx: int) -> None:
        idx = max(0, min(SOUNDWAVE_COUNT - 1, int(idx)))
        self.cfg.soundwave_style = idx
        if callable(self._on_changed):
            try:
                self._on_changed()
            except Exception:
                pass
        self.update()

    def _set_preview_mode(self, playing: bool) -> None:
        self._preview_playing = bool(playing)
        self.update()

    def _tick(self) -> None:
        if not self.isVisible():
            return
        # 只刷新预览与卡片区域，避免整窗无意义重绘
        self.update(QRectF(18.0, 70.0, MW - 36.0, 396.0).toAlignedRect())

    # ------------------------------------------------------------------
    # 事件
    # ------------------------------------------------------------------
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

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hot_hit:
            self._hot_hit = 0
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        hh = self._hit_test(pos)
        if hh == 99:
            self.close()
            return
        if pos.y() < 44.0:
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
            return
        if hh == 1:
            self._set_preview_mode(True)
        elif hh == 2:
            self._set_preview_mode(False)
        elif 10 <= hh < 10 + SOUNDWAVE_COUNT:
            self._set_style(hh - 10)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        pos = event.position()
        hh = self._hit_test(pos)
        if pos.y() < 44.0 and hh == 0:
            if self._hot_hit:
                self._hot_hit = 0
                self.update()
            self.setCursor(Qt.SizeAllCursor)
            return
        if hh != self._hot_hit:
            self._hot_hit = hh
            self.update()
        self.setCursor(Qt.PointingHandCursor if hh else Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False

    # ------------------------------------------------------------------
    # 绘制
    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        cfg, synced, _radius = begin_hud_dialog(p, self, MW, MH, scope="settings")
        t = time.monotonic() - self._t0
        self._paint_content(p, t)
        end_hud_dialog(p, cfg, synced, MW, MH, scope="settings", dpr=self.devicePixelRatioF())
        p.end()

    def _paint_content(self, p: QPainter, t: float) -> None:
        draw_holo_title(p, "声波律动 · 设置", 24.0, 14.0, 18.0, 100)
        draw_text(p, QRectF(230, 19, MW - 292, 16), "HOLO // SOUNDWAVE", 9.5,
                  rgb(134, 156, 192), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_close_button(p, _CLOSE_RECT, hot=self._hot_hit == 99)
        draw_section_title(p, "实时预览", 28.0, 52.0, t, 1)
        cur = self.style()
        mode_txt = "音乐律动中" if self._preview_playing else "待机特效"
        draw_text(p, QRectF(300, 55, MW - 326, 16),
                  f"当前：{soundwave_name(cur)} · {mode_txt}", 10.0, rgb(142, 174, 208),
                  families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter, elide=True)

        # 大预览框
        pr = QRectF(_PREVIEW_RECT)
        path = rounded_path(pr, 12.0)
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        p.fillRect(pr, rgb(6, 12, 24, 78))
        inner = pr.adjusted(12.0, 8.0, -12.0, -8.0)
        paint_soundwave(p, inner, cur, t, self._preview_playing)
        # 角落 HUD 标记
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(56, 232, 255, 170))
        p.drawEllipse(QPointF(pr.x() + 16.0, pr.y() + 15.0), 2.2, 2.2)
        draw_text(p, QRectF(pr.x() + 22.0, pr.y() + 6.0, 180.0, 18.0),
                  "LIVE WAVE", 8.6, rgb(128, 214, 244, 190), families=["Segoe UI"], bold=True)
        draw_text(p, QRectF(pr.right() - 190.0, pr.bottom() - 24.0, 176.0, 16.0),
                  "音乐播放时律动 · 无音乐待机特效", 8.8, rgb(132, 158, 192),
                  families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        p.restore()
        p.save()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgb(255, 255, 255, 30), 1.0))
        p.drawPath(path)
        p.restore()

        # 预览状态切换
        draw_chip(p, _CHIP_MUSIC, "音乐律动", self._preview_playing, self._hot_hit == 1)
        draw_chip(p, _CHIP_IDLE, "待机特效", not self._preview_playing, self._hot_hit == 2)
        draw_text(p, QRectF(300.0, 224.0, MW - 328.0, 20.0),
                  "点击下方卡片切换样式，主界面与预览即时生效", 9.4, rgb(128, 150, 184),
                  families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter, elide=True)

        for i in range(SOUNDWAVE_COUNT):
            self._paint_card(p, i, t)

    def _paint_card(self, p: QPainter, i: int, t: float) -> None:
        r = card_rect(i)
        selected = self.style() == i
        hot = self._hot_hit == 10 + i
        p.save()
        # 样式卡外框是纯容器底板：接入统一 card / selected / hover Token；卡内波形与文字语义色保持原样。
        path = draw_aux_panel(
            p, r, role="card", radius=11.0, selected=selected, hover=hot,
            tokens=current_tokens(),
        )

        # 卡片里的声波缩略预览（清晰可见，随状态律动 / 待机）
        p.setClipPath(path, Qt.IntersectClip)
        wave_rect = QRectF(r.x() + 10.0, r.y() + 7.0, r.width() - 20.0, r.height() - 31.0)
        paint_soundwave(p, wave_rect, i, t + i * 0.37, self._preview_playing,
                        opacity=1.0 if selected else 0.9)
        p.setPen(QPen(rgb(110, 150, 210, 46), 0.8))
        p.drawLine(QPointF(r.x() + 10.0, r.bottom() - 22.0),
                   QPointF(r.right() - 10.0, r.bottom() - 22.0))
        p.restore()

        draw_text(p, QRectF(r.x() + 11.0, r.bottom() - 21.0, r.width() - 40.0, 18.0),
                  soundwave_name(i), 10.8, rgb(238, 248, 255) if selected else rgb(176, 200, 230),
                  bold=selected, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)

        if selected:
            p.save()
            p.setPen(Qt.NoPen)
            cx, cy = r.right() - 16.0, r.y() + 13.0
            p.setBrush(rgb(56, 232, 255, 60))
            p.drawEllipse(QPointF(cx, cy), 6.0, 6.0)
            p.setBrush(rgb(125, 249, 255, 245))
            p.drawEllipse(QPointF(cx, cy), 3.2, 3.2)
            p.restore()

    def _paint_close_button(self, p: QPainter) -> None:
        """关闭入口已统一到右上角四段式空心 ×（见 _paint_content）。"""