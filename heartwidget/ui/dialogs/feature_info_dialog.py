"""监测功能说明窗：单独承载「功能说明 · 这是什么」与「使用方法 · 怎么用」。

由功能设置窗顶栏（关闭键左侧）的书本按钮打开，位置放在设置窗右侧；
设置窗本体不再展示这两大段文字，保持紧凑。
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QDialog

from ...features.catalog import FeatureSpec
from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.header import paint_holo_close_x
from ..painters.primitives import draw_text, rgb, rounded_path
from ..theme import make_font
from .hud_paint import draw_holo_title, draw_section_title
from .hud_shell import begin_hud_dialog, end_hud_dialog

IW, IH = 460.0, 412.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_CLOSE_RECT = QRectF(IW - 50.0, 16.0, 28.0, 28.0)
_WHAT_CARD = QRectF(26.0, 86.0, IW - 52.0, 116.0)
_HOW_CARD = QRectF(26.0, 238.0, IW - 52.0, 148.0)


def close_rect() -> QRectF:
    return QRectF(_CLOSE_RECT)


def what_card_rect() -> QRectF:
    return QRectF(_WHAT_CARD)


def how_card_rect() -> QRectF:
    return QRectF(_HOW_CARD)


class FeatureInfoDialog(QDialog):
    """独立功能说明窗口：显示当前功能的「这是什么」和「怎么用」。"""

    def __init__(self, parent=None, spec: FeatureSpec | None = None) -> None:
        super().__init__(parent)
        self.spec = spec
        self._hot_key = ""
        self._drag = False
        self._drag_off = QPointF()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(IW), int(IH))
        self.setMouseTracking(True)
        if spec is not None:
            self.setWindowTitle(f"{spec.title} · 功能说明")

    def set_spec(self, spec: FeatureSpec) -> None:
        self.spec = spec
        self.setWindowTitle(f"{spec.title} · 功能说明")
        self.update()

    # ------------------------------------------------------------------
    def _hit_at(self, pos: QPointF) -> str:
        if _CLOSE_RECT.contains(pos):
            return "close"
        return ""

    def _is_draggable(self, pos: QPointF) -> bool:
        return pos.y() < 48.0 and not _CLOSE_RECT.contains(pos) and pos.y() >= 4.0

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        if self._is_draggable(pos):
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
            return
        if self._hit_at(pos) == "close":
            self.close()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        pos = event.position()
        key = "head" if self._is_draggable(pos) else self._hit_at(pos)
        if key != self._hot_key:
            self._hot_key = key
            self.update()
        self.setCursor(Qt.PointingHandCursor if key == "close" else
                       (Qt.SizeAllCursor if key == "head" else Qt.ArrowCursor))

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
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        cfg, synced, _radius = begin_hud_dialog(p, self, IW, IH, scope="panel")
        self._paint_header(p)
        self._paint_sections(p)
        end_hud_dialog(p, cfg, synced, IW, IH, scope="panel", dpr=self.devicePixelRatioF())
        p.end()

    def _paint_header(self, p: QPainter) -> None:
        draw_holo_title(p, "功能说明", 24.0, 14.0, 17.5, 90)
        if self.spec is not None:
            draw_text(p, QRectF(112.0, 19.0, IW - 112.0 - 64.0, 16.0), self.spec.title, 9.8,
                      rgb(156, 194, 232), families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        # 与调律设置页/监测面板/主界面一致的关闭 ×
        cr = _CLOSE_RECT
        hot = self._hot_key == "close"
        cx, cy = cr.center().x(), cr.center().y()
        paint_holo_close_x(p, cx, cy, hot=hot, scale=1.0)
        # 普通分隔线：使用 Theme Token 的 border 颜色与发丝线宽
        tk = current_tokens()
        border_col = QColor(tk.border)
        clear = QColor(border_col)
        clear.setAlpha(0)
        sep = QLinearGradient(22.0, 0.0, IW - 22.0, 0.0)
        sep.setColorAt(0.0, clear)
        sep.setColorAt(0.25, border_col)
        sep.setColorAt(0.75, border_col)
        sep.setColorAt(1.0, clear)
        p.setPen(QPen(sep, tk.hairline_width))
        p.drawLine(QPointF(22.0, 54.0), QPointF(IW - 22.0, 54.0))

    def _paint_card(self, p: QPainter, card: QRectF) -> None:
        tk = current_tokens()
        # 说明卡片：统一 card 底板与主题边框（文字内容与位置原样保留）
        draw_aux_panel(p, card, role="card", tokens=tk)

    def _draw_wrapped(self, p: QPainter, rect: QRectF, text: str, px: float = 10.5,
                      color=rgb(214, 232, 252)) -> None:
        p.save()
        p.setFont(make_font(px, 0, bold=False))
        p.setPen(color)
        p.drawText(rect, int(Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap), text or "—")
        p.restore()

    def _paint_sections(self, p: QPainter) -> None:
        spec = self.spec
        if spec is None:
            draw_text(p, _WHAT_CARD, "未选择功能", 11.0, rgb(150, 176, 212), families=_FAM,
                      align=Qt.AlignCenter)
            return
        draw_section_title(p, "功能说明 · 这是什么", 26.0, 60.0, 0.0, 0)
        self._paint_card(p, _WHAT_CARD)
        self._draw_wrapped(p, _WHAT_CARD.adjusted(14, 10, -14, -8), spec.what)
        draw_section_title(p, "使用方法 · 怎么用", 26.0, 212.0, 0.0, 0)
        self._paint_card(p, _HOW_CARD)
        self._draw_wrapped(p, _HOW_CARD.adjusted(14, 10, -14, -8), spec.how)