"""关闭选择弹窗：点击主悬浮窗关闭 / 任务栏关闭 / Alt+F4 时选择去向。

两个选项：
  • 最小化到托盘：隐藏主窗口与所有子弹窗，后台采集 / 音乐 / 热键继续运行，右下角保留托盘图标；
  • 彻底退出：关闭所有窗口并停止采集、计算、音乐与全局热键。
样式复用全息弹窗公共框架（build_backdrop + draw_dialog_chrome + draw_holo_button 同源件）。
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QDialog

from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.primitives import chamfer_path, draw_text, lin_grad, rgb, rounded_path
from .holo_paint import draw_close_button

_W, _H = 448.0, 238.0
_RESULT_TRAY = 1
_RESULT_QUIT = 2
_RCLOSE = QRectF(_W - 48, 16, 28, 28)
_CARD_TRAY = QRectF(26, 104, 190, 92)
_CARD_QUIT = QRectF(232, 104, 190, 92)
_YAHEI = ["Microsoft YaHei UI", "Microsoft YaHei"]


class CloseChoiceDialog(QDialog):
    RESULT_TRAY = _RESULT_TRAY
    RESULT_QUIT = _RESULT_QUIT

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(_W), int(_H))
        self.setWindowTitle("关闭 PulseHUD")
        self.setStyleSheet("")
        self._hover: str | None = None
        self._drag = False
        self._drag_off = QPointF()
        self.setMouseTracking(True)
        self._center_over_parent(parent)

    # ------------------------------------------------------------------
    @staticmethod
    def tray_rect() -> QRectF:
        return QRectF(_CARD_TRAY)

    @staticmethod
    def quit_rect() -> QRectF:
        return QRectF(_CARD_QUIT)

    @staticmethod
    def close_rect() -> QRectF:
        return QRectF(_RCLOSE)

    def _center_over_parent(self, parent) -> None:
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen is not None else None
        if parent is not None:
            try:
                center = parent.frameGeometry().center()
                x = center.x() - self.width() // 2
                y = center.y() - self.height() // 2
            except Exception:
                x, y = 0, 0
        elif avail is not None:
            x = avail.center().x() - self.width() // 2
            y = avail.center().y() - self.height() // 2
        else:
            x, y = 0, 0
        if avail is not None:
            x = max(avail.left() + 8, min(x, avail.right() - self.width() - 8))
            y = max(avail.top() + 8, min(y, avail.bottom() - self.height() - 8))
        self.move(int(x), int(y))

    # ------------------------------------------------------------------
    def _hit(self, pos: QPointF) -> str | None:
        if _RCLOSE.contains(pos):
            return "close"
        if _CARD_TRAY.contains(pos):
            return "tray"
        if _CARD_QUIT.contains(pos):
            return "quit"
        return None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        pos = event.position()
        hit = self._hit(pos)
        if hit == "close":
            self.reject()
            return
        if hit == "tray":
            self.done(_RESULT_TRAY)
            return
        if hit == "quit":
            self.done(_RESULT_QUIT)
            return
        if pos.y() <= 48:
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        key = self._hit(event.position())
        if key != self._hover:
            self._hover = key
            self.update()
        self.setCursor(Qt.PointingHandCursor if key else Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    def _paint_card(self, p: QPainter, r: QRectF, kind: str, hot: bool) -> None:
        tray = kind == "tray"
        accent = rgb(56, 232, 255) if tray else rgb(244, 114, 182)
        tk = current_tokens()
        # 普通选项卡片：统一 card 底板 + Token hover 薄雾/状态边框；
        # 托盘/退出的语义色保留在 accent 柔光、图标徽标与悬停语义指示线上。
        draw_aux_panel(p, r, role="card", hover=hot, accent=accent,
                       glow=True, tokens=tk)
        if hot:
            indicator = QColor(accent)
            indicator.setAlpha(tk.alpha_for(190))
            p.save()
            p.setPen(QPen(indicator, 1.0))
            p.drawLine(QPointF(r.left() + 14.0, r.bottom() - 5.0),
                       QPointF(r.right() - 14.0, r.bottom() - 5.0))
            p.restore()

        # 图标徽标（特殊图标视觉，语义强调色保留）
        badge = QRectF(r.x() + 14.0, r.y() + 15.0, 28.0, 28.0)
        p.save()
        badge_border = QColor(accent)
        badge_border.setAlpha(tk.alpha_for(190))
        badge_fill = QColor(8, 18, 38, tk.alpha_for(180))
        p.setPen(QPen(badge_border, 1.2))
        p.setBrush(badge_fill)
        p.drawPath(rounded_path(badge, 8.0))
        glyph_pen = QPen(rgb(210, 246, 255), 1.8)
        glyph_pen.setCapStyle(Qt.RoundCap)
        glyph_pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(glyph_pen)
        p.setBrush(Qt.NoBrush)
        cx, cy = badge.center().x(), badge.center().y()
        if tray:
            # 向下箭头 + 托盘横线
            p.drawLine(QPointF(cx, cy - 7.0), QPointF(cx, cy + 3.0))
            p.drawLine(QPointF(cx - 4.5, cy - 1.0), QPointF(cx, cy + 3.5))
            p.drawLine(QPointF(cx + 4.5, cy - 1.0), QPointF(cx, cy + 3.5))
            p.drawLine(QPointF(cx - 7.0, cy + 7.0), QPointF(cx + 7.0, cy + 7.0))
        else:
            # 电源符号
            p.drawArc(QRectF(cx - 6.5, cy - 5.5, 13.0, 13.0), 125 * 16, 290 * 16)
            p.drawLine(QPointF(cx, cy - 7.5), QPointF(cx, cy - 1.0))
        p.restore()

        tx = r.x() + 52.0
        tw = r.width() - 62.0
        draw_text(p, QRectF(tx, r.y() + 16.0, tw, 20.0), "最小化到托盘" if tray else "彻底退出",
                  13.5, rgb(242, 250, 255), bold=True, families=_YAHEI)
        desc = "隐藏窗口，后台继续运行" if tray else "关闭全部窗口并停止后台"
        draw_text(p, QRectF(tx, r.y() + 42.0, tw, 16.0), desc, 9.5,
                  rgb(166, 198, 230) if tray else rgb(224, 174, 198), families=_YAHEI)
        tag = "保留托盘图标与热键" if tray else "停止采集 / 音乐 / 热键"
        draw_text(p, QRectF(tx, r.y() + 62.0, tw, 15.0), tag, 9.0,
                  rgb(116, 152, 190) if tray else rgb(190, 136, 166), families=_YAHEI)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        from ..aux_theme import begin_aux_surface, end_aux_surface
        begin_aux_surface(p, QRectF(0.0, 0.0, _W, _H))

        draw_text(p, QRectF(28, 14, 260, 26), "关闭 PulseHUD", 18.0, rgb(168, 238, 255),
                  bold=True, families=_YAHEI)
        draw_text(p, QRectF(250, 19, 140, 16), "HOLO // CLOSE", 9.0, rgb(140, 184, 222, 190),
                  bold=True, families=["Segoe UI"], align=Qt.AlignRight | Qt.AlignVCenter)
        draw_close_button(p, _RCLOSE, self._hover == "close")

        line = QRectF(26, 46, _W - 52, 2)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(lin_grad(line, [(0.0, rgb(56, 232, 255, 175)), (0.55, rgb(168, 85, 247, 110)),
                                   (1.0, rgb(244, 114, 182, 130))], 0.0))
        p.drawRect(QRectF(26, 46, _W - 52, 1.4))
        p.restore()

        # 次级说明区域：统一 muted 容器承载关闭方式说明，文字位置保持不变
        tk = current_tokens()
        draw_aux_panel(p, QRectF(20.0, 50.0, _W - 40.0, 50.0), role="muted", tokens=tk)

        draw_text(p, QRectF(26, 56, 300, 18), "请选择关闭方式", 12.0, rgb(234, 246, 255),
                  bold=True, families=_YAHEI)
        draw_text(p, QRectF(26, 78, _W - 52, 15),
                  "应用仍在运行中：可隐藏到右下角托盘继续后台工作，或彻底停止全部功能。",
                  9.5, rgb(146, 174, 206), families=_YAHEI)

        self._paint_card(p, _CARD_TRAY, "tray", self._hover == "tray")
        self._paint_card(p, _CARD_QUIT, "quit", self._hover == "quit")

        draw_text(p, QRectF(26, 208, _W - 52, 14),
                  "Esc 取消  ·  点击卡片或右上角 × 关闭本提示", 9.0, rgb(112, 140, 176),
                  families=_YAHEI, align=Qt.AlignCenter)
        end_aux_surface(p)
        p.end()