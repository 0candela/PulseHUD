"""底色样式独立设置窗口：6 种底色纹样 + 透明度滑杆 + 大预览。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QPainter, QPen
from PySide6.QtWidgets import QDialog

from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.base_pattern import BASE_PATTERN_COUNT, base_pattern_name, paint_base_pattern
from ..painters.primitives import draw_text, lin_grad, rgb, rounded_path
from .hud_paint import draw_close_button, draw_holo_title, draw_section_title
from .hud_shell import begin_hud_dialog, end_hud_dialog

MW, MH = 620.0, 520.0
_CLOSE_RECT = QRectF(MW - 50.0, 16.0, 28.0, 28.0)
_PREVIEW_RECT = QRectF(28.0, 76.0, MW - 56.0, 140.0)
_SLIDER_ROW = QRectF(28.0, 226.0, MW - 56.0, 28.0)
_TRACK_RECT = QRectF(140.0, 240.0, 380.0, 6.0)
_CARD_X, _CARD_Y, _CARD_W, _CARD_H = 28.0, 266.0, 180.0, 92.0
_CARD_GX, _CARD_GY = 12.0, 10.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]


def close_rect() -> QRectF:
    return QRectF(_CLOSE_RECT)


def preview_rect() -> QRectF:
    return QRectF(_PREVIEW_RECT)


def slider_hit_rect() -> QRectF:
    return QRectF(28.0, 222.0, MW - 56.0, 36.0)


def slider_track_rect() -> QRectF:
    return QRectF(_TRACK_RECT)


def card_rect(i: int) -> QRectF:
    col, row = i % 3, i // 3
    return QRectF(
        _CARD_X + col * (_CARD_W + _CARD_GX),
        _CARD_Y + row * (_CARD_H + _CARD_GY),
        _CARD_W, _CARD_H,
    )


def _paint_dark_base(p: QPainter, r: QRectF, alpha: int = 255) -> None:
    p.fillRect(r, lin_grad(r, [
        (0.0, rgb(8, 16, 36, alpha)), (0.5, rgb(15, 22, 52, alpha)), (1.0, rgb(17, 14, 38, alpha)),
    ], 25.0))


class BasePatternSettingsDialog(QDialog):
    """底色样式独立窗口；点击样式卡或拖动不透明度滑杆立即写入 cfg 草稿并回调。"""

    def __init__(self, parent=None, *, cfg, on_changed=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self._on_changed = on_changed
        self._hot_hit = 0
        self._drag_win = False
        self._drag_off = QPointF()
        self._slider_drag = False

        self.setWindowTitle("底色样式设置")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(MW), int(MH))
        self.setMouseTracking(True)

    def style(self) -> int:
        try:
            return max(0, min(BASE_PATTERN_COUNT - 1, int(self.cfg.base_style)))
        except (TypeError, ValueError):
            return 0

    def opacity_pct(self) -> int:
        try:
            return max(0, min(100, int(self.cfg.base_opacity)))
        except (TypeError, ValueError):
            return 30

    def _hit_test(self, pos: QPointF) -> int:
        if _CLOSE_RECT.contains(pos):
            return 99
        if slider_hit_rect().contains(pos):
            return 2
        for i in range(BASE_PATTERN_COUNT):
            if card_rect(i).contains(pos):
                return 10 + i
        return 0

    def _notify(self) -> None:
        if callable(self._on_changed):
            try:
                self._on_changed()
            except Exception:
                pass
        self.update()

    def _set_style(self, idx: int) -> None:
        idx = max(0, min(BASE_PATTERN_COUNT - 1, int(idx)))
        if self.style() == idx and getattr(self.cfg, "base_style", None) == idx:
            self.update()
            return
        self.cfg.base_style = idx
        self._notify()

    def _set_opacity(self, pct: int) -> None:
        pct = max(0, min(100, int(pct)))
        if self.opacity_pct() == pct:
            return
        self.cfg.base_opacity = pct
        self._notify()

    def _set_opacity_from_x(self, x: float) -> None:
        tr = _TRACK_RECT
        u = (float(x) - tr.x()) / max(1.0, tr.width())
        self._set_opacity(int(round(max(0.0, min(1.0, u)) * 100.0)))

    # ------------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)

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
            self._drag_win = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
            return
        if hh == 2:
            self._slider_drag = True
            self._set_opacity_from_x(pos.x())
        elif 10 <= hh < 10 + BASE_PATTERN_COUNT:
            self._set_style(hh - 10)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_win:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        if self._slider_drag:
            self._set_opacity_from_x(event.position().x())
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
        self._drag_win = False
        self._slider_drag = False

    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        cfg, synced, _radius = begin_hud_dialog(p, self, MW, MH, scope="settings")
        self._paint_content(p)
        end_hud_dialog(p, cfg, synced, MW, MH, scope="settings", dpr=self.devicePixelRatioF())
        p.end()

    def _paint_content(self, p: QPainter) -> None:
        draw_holo_title(p, "底色样式 · 设置", 24.0, 14.0, 18.0, 100)
        draw_text(p, QRectF(230, 19, MW - 292, 16), "HOLO // BASEPATTERN", 9.5,
                  rgb(134, 156, 192), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_close_button(p, _CLOSE_RECT, hot=self._hot_hit == 99)
        draw_section_title(p, "实时预览", 28.0, 52.0, 0.0, 1)
        cur = self.style()
        op_pct = self.opacity_pct()
        draw_text(p, QRectF(300, 55, MW - 326, 16),
                  f"当前：{base_pattern_name(cur)} · 不透明度 {op_pct}%", 10.0, rgb(142, 174, 208),
                  families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter, elide=True)

        # 大预览
        pr = QRectF(_PREVIEW_RECT)
        path = rounded_path(pr, 12.0)
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        _paint_dark_base(p, pr)
        paint_base_pattern(p, pr, cur, op_pct / 100.0)
        p.restore()
        p.save()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgb(255, 255, 255, 30), 1.0))
        p.drawPath(path)
        p.restore()

        # 不透明度滑杆
        row = _SLIDER_ROW
        draw_text(p, QRectF(row.x(), row.y(), 100.0, row.height()), "不透明度", 11.0,
                  rgb(210, 226, 246), bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        tr = _TRACK_RECT
        p.save()
        # 滑轨底板是纯容器：接入统一 muted Token（胶囊圆角保持原值）；渐变进度条与滑钮保持原样。
        draw_aux_panel(p, tr, role="muted", radius=tr.height() / 2.0, tokens=current_tokens())
        fill_w = tr.width() * op_pct / 100.0
        track_pen = QPen(rgb(255, 255, 255, 26), 0.8)
        if fill_w > 0.0:
            fr = QRectF(tr.x(), tr.y(), max(tr.height(), fill_w), tr.height())
            p.setPen(track_pen)
            p.setBrush(lin_grad(fr, [(0.0, rgb(56, 232, 255, 190)), (1.0, rgb(244, 114, 182, 180))], 0.0))
            p.drawRoundedRect(fr, tr.height() / 2.0, tr.height() / 2.0)
        # 滑钮
        kx = tr.x() + fill_w
        ky = tr.center().y()
        p.setPen(track_pen)
        p.setBrush(rgb(56, 232, 255, 34))
        p.drawEllipse(QPointF(kx, ky), 9.0, 9.0)
        p.setBrush(rgb(240, 252, 255, 244))
        p.drawEllipse(QPointF(kx, ky), 4.6, 4.6)
        p.restore()
        draw_text(p, QRectF(MW - 104.0, row.y(), 76.0, row.height()), f"{op_pct}%", 11.0,
                  rgb(190, 244, 255), bold=True, families=["Segoe UI"],
                  align=Qt.AlignRight | Qt.AlignVCenter)

        # 6 张样式卡
        tk = current_tokens()
        for i in range(BASE_PATTERN_COUNT):
            r = card_rect(i)
            selected = cur == i
            hot = self._hot_hit == 10 + i
            # 样式卡外框是纯容器底板：接入统一 card / selected / hover Token；
            # 卡内缩略纹样（paint_base_pattern）、选中角标与文字语义色保持原样。
            cpath = draw_aux_panel(
                p, r, role="card", radius=11.0, selected=selected, hover=hot, tokens=tk,
            )
            p.save()
            p.setClipPath(cpath, Qt.IntersectClip)
            mini = QRectF(r.x() + 4.0, r.y() + 4.0, r.width() - 8.0, r.height() - 26.0)
            # 卡片缩略图固定用较高不透明度，保证 6 种纹样形态清晰可辨
            paint_base_pattern(p, mini, i, max(0.90, op_pct / 100.0))
            p.restore()
            draw_text(p, QRectF(r.x() + 11.0, r.bottom() - 22.0, r.width() - 36.0, 18.0),
                      base_pattern_name(i), 10.8,
                      rgb(238, 248, 255) if selected else rgb(176, 200, 230),
                      bold=selected, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
            if selected:
                p.save()
                p.setPen(Qt.NoPen)
                cx, cy = r.right() - 15.0, r.y() + 13.0
                p.setBrush(rgb(56, 232, 255, 60))
                p.drawEllipse(QPointF(cx, cy), 6.0, 6.0)
                p.setBrush(rgb(125, 249, 255, 245))
                p.drawEllipse(QPointF(cx, cy), 3.2, 3.2)
                p.restore()

    def _paint_close_button(self, p: QPainter) -> None:
        """关闭入口已统一到右上角四段式空心 ×（见 _paint_content）。"""