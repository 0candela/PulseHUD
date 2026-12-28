"""音乐播放逻辑窗口（472×272）：按 C# V17 MusicLogicDialog 全息无边框面板复刻。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QLabel, QPushButton, QDialog

from ... import paths
from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.primitives import draw_text, rgb
from .hud_paint import (
    draw_chip, draw_close_button, draw_holo_title, draw_section_title,
)
from .hud_shell import begin_hud_dialog, end_hud_dialog

_W, _H = 472.0, 272.0


class MusicLogicDialog(QDialog):
    def __init__(self, parent, window) -> None:
        super().__init__(parent)
        self.window = window
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(_W), int(_H))
        self._hot = False
        self._hot_close = False
        self._drag = False
        self._drag_off = QPointF()
        # 兼容旧接口 / 测试（不可见，逻辑照常运转）
        self._status = QLabel(self)
        self._status.hide()
        self._hotkey_label = QLabel(self)
        self._hotkey_label.hide()
        self._toggle_btn = QPushButton(self)
        self._toggle_btn.hide()
        self._toggle_btn.clicked.connect(self._toggle)
        self._timer = QTimer(self)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._refresh)
        self._timer.start()
        self._refresh()
        self.setMouseTracking(True)

    # ------------------------------------------------------------------
    def _toggle(self) -> None:
        try:
            self.window.toggle_zone_music_pause()
        except Exception:
            pass
        self._refresh()

    def _refresh(self) -> None:
        cfg = self.window.cfg
        self._hotkey_label.setText(f"全局热键：{cfg.hotkey}  ·  音乐总开关：{'开' if cfg.music else '关'}")
        _playing, paused, cur = self.window.zone_music_status()
        state = "已暂停" if paused else "播放中"
        if cfg.music and cur:
            self._status.setText(f"当前曲目：{Path(cur).name}\n状态：{state}")
        else:
            self._status.setText("当前没有播放区间音乐")
        self._toggle_btn.setText("继续播放（热键同效）" if paused else "暂停播放（热键同效）")
        self.update()

    def _close(self) -> None:
        self._timer.stop()
        self.done(0)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().closeEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self._close()
            return
        super().keyPressEvent(event)

    def _close_rect(self) -> QRectF:
        return QRectF(_W - 50.0, 16.0, 28.0, 28.0)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        if self._close_rect().contains(pos):
            self._close()
            return
        # 点击「功能入口已就绪」芯片 = 暂停 / 继续区间音乐
        if QRectF(44, 165, 122, 24).contains(pos) or QRectF(26, 80, 420, 136).contains(pos) and pos.y() > 156:
            self._toggle()
            return
        self._drag = True
        self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        pos = event.position()
        hot_close = self._close_rect().contains(pos)
        hot_chip = QRectF(44, 165, 122, 24).contains(pos)
        if hot_chip != self._hot or hot_close != self._hot_close:
            self._hot = hot_chip
            self._hot_close = hot_close
            self.setCursor(Qt.PointingHandCursor if (hot_chip or hot_close) else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hot or self._hot_close:
            self._hot = False
            self._hot_close = False
            self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False

    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        cfg, synced, _radius = begin_hud_dialog(p, self, _W, _H, scope="settings")

        # 标题
        draw_holo_title(p, "音乐播放逻辑", 24.0, 14.0, 18.0, 100)
        draw_text(p, QRectF(240, 19, 168, 16), "HOLO // MUSIC LOGIC", 9.2, rgb(148, 170, 200, 200),
                  families=["Segoe UI"], align=Qt.AlignRight | Qt.AlignVCenter)
        draw_close_button(p, self._close_rect(), hot=self._hot_close)
        # 两端渐隐的细发丝分隔线
        sep = QLinearGradient(24.0, 0.0, _W - 24.0, 0.0)
        sep.setColorAt(0.0, QColor(255, 255, 255, 0))
        sep.setColorAt(0.25, QColor(255, 255, 255, 34))
        sep.setColorAt(0.75, QColor(255, 255, 255, 34))
        sep.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.save()
        p.setPen(QPen(sep, 0.8))
        p.drawLine(QPointF(24.0, 45.0), QPointF(_W - 24.0, 45.0))
        p.restore()

        draw_section_title(p, "播放逻辑", 24.0, 52.0, 0.0, 0)

        # 内容卡：纯容器底板接入统一 card Token；文字、片状控件与分隔线保持原样。
        card = QRectF(24, 82, 424, 134)
        draw_aux_panel(p, card, role="card", radius=12.0, tokens=current_tokens())
        draw_text(p, QRectF(40, 94, 380, 20), "音乐播放逻辑配置", 12.5, rgb(238, 246, 255), bold=True,
                  families=["Microsoft YaHei UI"])
        draw_text(p, QRectF(40, 118, 390, 16), "此窗口用于设置各心率档位音乐的播放逻辑。", 10.0, rgb(164, 188, 218),
                  families=["Microsoft YaHei UI"])
        draw_text(p, QRectF(40, 136, 390, 16), "切歌方式、淡入淡出、跨档衔接等规则后续在此接入。", 10.0, rgb(164, 188, 218),
                  families=["Microsoft YaHei UI"])
        draw_chip(p, QRectF(42, 164, 116, 24), "功能入口已就绪", True, self._hot)
        draw_text(p, QRectF(172, 164, 250, 24), "各档位「循环」开关已接入区间音乐", 10.0, rgb(150, 180, 214),
                  families=["Microsoft YaHei UI"])

        # 底部状态 + 按钮
        draw_text(p, QRectF(24, 226, 300, 16), "后续逻辑确定后将在此窗口继续扩展", 9.5, rgb(126, 150, 180),
                  families=["Microsoft YaHei UI"])
        st = self._status.text().splitlines()[0] if self._status.text() else ""
        if st:
            draw_text(p, QRectF(24, 244, 300, 16), st, 9.5, rgb(136, 176, 200),
                      families=["Microsoft YaHei UI"], elide=True)
        end_hud_dialog(p, cfg, synced, _W, _H, scope="settings", dpr=self.devicePixelRatioF())
        p.end()

    def _paint_frame(self, p: QPainter) -> None:
        """兼容旧调用：底板/外框已由 HUD 壳层统一绘制。"""