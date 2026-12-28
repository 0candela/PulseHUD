"""V13 高级调色器：HSV 方块 + 色相条 + 7 滑块 + 7 快捷按钮 + 72 色板 + AARRGGBB 输入。"""

from __future__ import annotations

import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSlider, QVBoxLayout, QWidget,
)

from ..aux_theme import AuxVisualTokens, current_tokens
from ..painters.primitives import draw_text, rgb
from ..styles import swatch_qss
from .base import GlassDialog
from .hud_paint import draw_holo_title, draw_theme_close_button
from .hud_shell import begin_hud_dialog, end_hud_dialog

_CW, _CH = 440.0, 620.0
_CLOSE_RECT = QRectF(_CW - 50.0, 16.0, 28.0, 28.0)


def _qss_rgba(color: QColor, alpha: int | None = None) -> str:
    """把 Token / QColor 转成 Qt 样式表 rgba() 字面量。"""
    c = QColor(color)
    a = c.alpha() if alpha is None else max(0, min(255, int(alpha)))
    return f"rgba({c.red()},{c.green()},{c.blue()},{a})"


def _picker_fg(tokens: AuxVisualTokens, toward_light: float, alpha: int = 255) -> QColor:
    """由当前 AuxVisualTokens 派生文字前景色（不另建主题色表）。

    · 普通/深色/浅色主题：以 effective_rgb 为底向白混入，保持当前表面上的浅色字可读；
    · 自定义亮色底（is_bright_surface）：以 ink_rgb 为底向 surface_rgb 回混，保持深字可读。
    """
    t = max(0.0, min(1.0, float(toward_light)))
    if tokens.is_bright_surface:
        dark, light = tokens.ink_rgb, tokens.surface_rgb
        rgb_vals = tuple(int(round(dark[i] + (light[i] - dark[i]) * (1.0 - t))) for i in range(3))
    else:
        base = tokens.effective_rgb
        rgb_vals = tuple(int(round(base[i] + (255 - base[i]) * t)) for i in range(3))
    return QColor(rgb_vals[0], rgb_vals[1], rgb_vals[2], max(0, min(255, int(alpha))))


def _picker_subtitle_color(tokens: AuxVisualTokens | None = None) -> QColor:
    """HOLO // PICKER 副标题前景：普通主题保持原色，极亮自定义底使用 ink 派生深色。"""
    tk = tokens if tokens is not None else current_tokens()
    if tk.is_bright_surface:
        return _picker_fg(tk, 1.0, 235)
    return rgb(148, 170, 200, 200)


def _picker_canvas_fg(tokens: AuxVisualTokens, toward_light: float = 0.90, alpha: int = 255) -> QColor:
    """深色内容底板（QLineEdit 使用的 canvas Token）上的浅色前景。

    输入框底色始终为深色 canvas，因此前景不随 is_bright_surface 切深墨，
    统一由 surface_rgb 向白混合，保证亮色自定义底上的输入文字依然清晰。
    """
    t = max(0.0, min(1.0, float(toward_light)))
    base = tokens.surface_rgb
    rgb_vals = tuple(int(round(base[i] + (255 - base[i]) * t)) for i in range(3))
    return QColor(rgb_vals[0], rgb_vals[1], rgb_vals[2], max(0, min(255, int(alpha))))


def _picker_handle_bg(tokens: AuxVisualTokens) -> QColor:
    """滑块手柄浅色填充：白色微调当前 accent 语义色（不引入独立主题色表）。"""
    acc = tokens.accent
    rgb_vals = tuple(int(round(255 + (c - 255) * 0.06)) for c in (acc.red(), acc.green(), acc.blue()))
    return QColor(rgb_vals[0], rgb_vals[1], rgb_vals[2], 255)


def _picker_qss(tokens: AuxVisualTokens | None = None) -> str:
    """按当前 AuxVisualTokens 动态生成 ColorPickerDialog 内部 QSS。

    只覆盖控件容器（QLabel / QLineEdit / QSlider / QPushButton），
    保留原有字体、字号、圆角、内边距、尺寸与功能语义色：
      · 文字前景：由 effective_rgb / ink_rgb 按表面明暗派生（亮色自定义底自动用深墨）；
      · 输入框：canvas 深色内容底板 + 深色底浅字，焦点态使用 accent 强调边框；
      · 滑轨/已填充条/手柄：ink_rgb 轨道、accent→accent_pink 渐变、accent 手柄描边；
      · 按钮：ink_rgb 轻底板 / hover / disabled / primary 选中强调态；
      · 三个功能画布（_SVSquare / _HueBar / _Preview）与 72 个逐色 swatch 自带独立绘制/样式，
        不在本 QSS 选择器覆盖范围内。
    """
    tk = tokens if tokens is not None else current_tokens()
    label = _qss_rgba(_picker_fg(tk, 0.78))
    input_bg = _qss_rgba(tk.canvas)
    input_focus_bg = _qss_rgba(tk.canvas, min(255, tk.canvas.alpha() + 24))
    input_fg = _qss_rgba(_picker_canvas_fg(tk, 0.90))
    input_border = _qss_rgba(tk.accent, tk.alpha_for(60))
    input_focus_border = _qss_rgba(tk.accent, tk.alpha_for(170))
    groove_bg = _qss_rgba(QColor(*tk.ink_rgb), tk.alpha_for(110))
    sub_page_start = _qss_rgba(tk.accent, tk.alpha_for(190))
    sub_page_end = _qss_rgba(tk.accent_pink, tk.alpha_for(170))
    handle_bg = _qss_rgba(_picker_handle_bg(tk), tk.alpha_for(230))
    handle_border = _qss_rgba(tk.accent, tk.alpha_for(140))
    btn_bg = _qss_rgba(QColor(*tk.ink_rgb), tk.alpha_for(22))
    btn_fg = _qss_rgba(_picker_fg(tk, 0.86))
    btn_border = _qss_rgba(tk.accent, tk.alpha_for(38))
    btn_hover_border = _qss_rgba(tk.accent, tk.alpha_for(120))
    btn_hover_bg = _qss_rgba(tk.hover)
    btn_hover_fg = _qss_rgba(_picker_fg(tk, 1.0))
    btn_disabled_fg = _qss_rgba(_picker_fg(tk, 0.42))
    btn_disabled_border = _qss_rgba(tk.card_border)
    btn_disabled_bg = _qss_rgba(tk.disabled)
    primary_bg = _qss_rgba(tk.selected)
    primary_fg = _qss_rgba(_picker_fg(tk, 0.95))
    primary_border = _qss_rgba(tk.accent, tk.alpha_for(130))
    primary_hover_bg = _qss_rgba(tk.accent, tk.alpha_for(44))
    return (
        "QLabel { color: %s; background: transparent; font-family: \"Microsoft YaHei UI\"; font-size: 12px; }\n"
        "QLineEdit { background: %s; color: %s; border: 1px solid %s;\n"
        "            border-radius: 8px; padding: 4px 8px; font-family: \"Segoe UI\"; }\n"
        "QLineEdit:focus { background: %s; border: 1px solid %s; }\n"
        "QSlider::groove:horizontal { height: 4px; background: %s; border-radius: 2px; }\n"
        "QSlider::sub-page:horizontal { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 %s,\n"
        "                           stop:1 %s); border-radius: 2px; }\n"
        "QSlider::handle:horizontal { width: 10px; margin: -4px 0; border-radius: 5px; background: %s;\n"
        "                             border: 1px solid %s; }\n"
        "QPushButton { background: %s; color: %s; border: 1px solid %s;\n"
        "              border-radius: 8px; padding: 4px 8px; font-family: \"Microsoft YaHei UI\"; font-size: 12px; }\n"
        "QPushButton:hover { border-color: %s; background: %s; color: %s; }\n"
        "QPushButton:disabled { color: %s; border-color: %s; background: %s; }\n"
        "QPushButton#primaryButton { background: %s; color: %s; font-weight: bold;\n"
        "                           border: 1px solid %s; padding: 6px 18px; }\n"
        "QPushButton#primaryButton:hover { background: %s; }\n"
        "QPushButton#primaryButton:disabled { color: %s; border-color: %s; background: %s; }\n"
    ) % (
        label,
        input_bg, input_fg, input_border,
        input_focus_bg, input_focus_border,
        groove_bg,
        sub_page_start, sub_page_end,
        handle_bg, handle_border,
        btn_bg, btn_fg, btn_border,
        btn_hover_border, btn_hover_bg, btn_hover_fg,
        btn_disabled_fg, btn_disabled_border, btn_disabled_bg,
        primary_bg, primary_fg, primary_border, primary_hover_bg,
        btn_disabled_fg, btn_disabled_border, btn_disabled_bg,
    )


def _palette() -> list[QColor]:
    colors: list[QColor] = []
    for hi in range(12):
        h = hi * 30
        for s, v in ((255, 255), (170, 255), (255, 180), (140, 180), (255, 110), (110, 110)):
            colors.append(QColor.fromHsv(h, s, v))
    return colors


_PALETTE = _palette()


class _SVSquare(QWidget):
    def __init__(self, dialog: "ColorPickerDialog") -> None:
        super().__init__(dialog)
        self._dlg = dialog
        self.setFixedSize(200, 150)
        self.setCursor(Qt.CrossCursor)

    def paintEvent(self, e) -> None:  # noqa: N802
        p = QPainter(self)
        w, h = self.width(), self.height()
        hue = QColor.fromHsv(self._dlg.hue, 255, 255)
        g1 = QLinearGradient(0, 0, w, 0)
        g1.setColorAt(0.0, QColor(255, 255, 255))
        g1.setColorAt(1.0, hue)
        p.fillRect(0, 0, w, h, g1)
        g2 = QLinearGradient(0, 0, 0, h)
        g2.setColorAt(0.0, QColor(0, 0, 0, 0))
        g2.setColorAt(1.0, QColor(0, 0, 0, 255))
        p.fillRect(0, 0, w, h, g2)
        x = self._dlg.sat / 255.0 * w
        y = (1.0 - self._dlg.val / 255.0) * h
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0), 3))
        p.drawEllipse(QPointF(x, y), 6, 6)
        p.setPen(QPen(QColor(255, 255, 255), 1.8))
        p.drawEllipse(QPointF(x, y), 6, 6)
        p.end()

    def _apply(self, event) -> None:
        pos = event.position()
        s = int(max(0.0, min(1.0, pos.x() / self.width())) * 255)
        v = int((1.0 - max(0.0, min(1.0, pos.y() / self.height()))) * 255)
        self._dlg.set_hsv(sat=s, val=v)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        self._apply(e)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if e.buttons() & Qt.LeftButton:
            self._apply(e)


class _HueBar(QWidget):
    def __init__(self, dialog: "ColorPickerDialog") -> None:
        super().__init__(dialog)
        self._dlg = dialog
        self.setFixedSize(200, 16)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, e) -> None:  # noqa: N802
        p = QPainter(self)
        w, h = self.width(), self.height()
        g = QLinearGradient(0, 0, w, 0)
        for i in range(7):
            g.setColorAt(i / 6.0, QColor.fromHsv(min(359, i * 60), 255, 255))
        p.fillRect(0, 0, w, h, g)
        x = self._dlg.hue / 360.0 * w
        p.setPen(QPen(QColor(0, 0, 0), 2))
        p.drawRect(QRectF(x - 3, 0, 6, h))
        p.setPen(QPen(QColor(255, 255, 255), 1.4))
        p.drawRect(QRectF(x - 3, 0, 6, h))
        p.end()

    def _apply(self, event) -> None:
        self._dlg.set_hsv(hue=int(max(0.0, min(1.0, event.position().x() / self.width())) * 360) % 360)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        self._apply(e)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if e.buttons() & Qt.LeftButton:
            self._apply(e)


class _Preview(QWidget):
    def __init__(self, dialog: "ColorPickerDialog") -> None:
        super().__init__(dialog)
        self._dlg = dialog
        self.setFixedSize(200, 44)

    def paintEvent(self, e) -> None:  # noqa: N802
        p = QPainter(self)
        w, h = self.width(), self.height()
        # 棋盘格底（显示透明度）
        cell = 8
        for gy in range(0, h, cell):
            for gx in range(0, w, cell):
                p.fillRect(gx, gy, cell, cell, QColor(40, 44, 58) if ((gx // cell + gy // cell) % 2 == 0) else QColor(26, 30, 42))
        p.fillRect(0, 0, w // 2, h, self._dlg.original_color)
        p.fillRect(w // 2, 0, w - w // 2, h, self._dlg.current_color())
        p.setPen(QPen(QColor(255, 255, 255, 120), 1))
        p.drawRect(0, 0, w - 1, h - 1)
        p.end()


class ColorPickerDialog(GlassDialog):
    def __init__(self, parent, initial: QColor, on_preview=None, title: str = "高级调色器") -> None:
        super().__init__(parent, title)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(_CW), int(_CH))
        self.setMouseTracking(True)
        self._title = title
        self._drag = False
        self._drag_off = QPointF()
        self._hot_close = False
        self._on_preview = on_preview
        self.original_color = QColor(initial)
        self.alpha = max(0, min(255, initial.alpha()))
        h, s, v, _ = initial.getHsv()
        self.hue = max(0, h)
        self.sat = max(0, s)
        self.val = max(0, v)
        self._updating = False
        self._exact_color: QColor | None = QColor(initial)  # 精确保留 RGB，避免 HSV 往返丢 1~3 级
        self._build()
        self._sync_widgets()
        self._apply_theme_qss()

    # ------------------------------------------------------------------
    def _repolish_widget(self, widget) -> None:
        """对单个控件执行 unpolish / polish 并安排重绘，确保动态 QSS 立即生效。"""
        try:
            style = widget.style()
            if style is not None:
                style.unpolish(widget)
                style.polish(widget)
            widget.update()
        except RuntimeError:
            pass

    def _apply_theme_qss(self) -> None:
        """按当前 AuxVisualTokens 重新生成并应用内部 QSS（不重建窗口或控件树）。

        72 个逐色 swatch 使用各自独立的功能色 QSS，_SVSquare / _HueBar / _Preview
        使用独立 paintEvent 绘制，均不进入本方法的 repolish 范围，避免主题切换触碰功能色/画布。
        """
        tokens = current_tokens()
        self._theme_tokens = tokens
        self.setStyleSheet(_picker_qss(tokens))
        self._repolish_widget(self)
        for w in self.findChildren(QLabel):
            self._repolish_widget(w)
        for w in self.findChildren(QLineEdit):
            self._repolish_widget(w)
        for w in self.findChildren(QSlider):
            self._repolish_widget(w)
        swatch_ids = {id(w) for w in getattr(self, "_swatch_buttons", [])}
        for w in self.findChildren(QPushButton):
            if id(w) in swatch_ids:
                continue
            self._repolish_widget(w)

    def _on_aux_theme_changed(self) -> None:
        """AuxThemeManager 主题变化（preview / commit / cancel_preview / reset / reload）回调。"""
        self._apply_theme_qss()

    # ------------------------------------------------------------------
    def current_color(self) -> QColor:
        if self._exact_color is not None:
            c = QColor(self._exact_color)
            c.setAlpha(self.alpha)
            return c
        c = QColor.fromHsv(min(359, self.hue), self.sat, self.val, self.alpha)
        return c if c.isValid() else QColor(0, 0, 0, self.alpha)

    def selected_color(self) -> QColor:
        return self.current_color()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 48, 18, 8)
        root.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(10)
        self._sv = _SVSquare(self)
        top.addWidget(self._sv)
        right = QVBoxLayout()
        right.setSpacing(6)
        self._hue_bar = _HueBar(self)
        right.addWidget(self._hue_bar)
        self._preview = _Preview(self)
        right.addWidget(self._preview)
        hex_row = QHBoxLayout()
        hex_row.addWidget(QLabel("HEX"))
        self._hex = QLineEdit()
        self._hex.setMaxLength(9)
        self._hex.setPlaceholderText("AARRGGBB")
        self._hex.editingFinished.connect(self._hex_entered)
        hex_row.addWidget(self._hex, 1)
        right.addLayout(hex_row)
        self._alpha_label = QLabel("")
        right.addWidget(self._alpha_label)
        right.addStretch(1)
        top.addLayout(right)
        root.addLayout(top)

        # 7 个滑块：A H S V R G B
        self._sliders: dict[str, tuple[QSlider, QLabel]] = {}
        for key, label, maxv in (("A", "透明", 255), ("H", "色相", 359), ("S", "饱和", 255),
                                 ("V", "明度", 255), ("R", "红", 255), ("G", "绿", 255), ("B", "蓝", 255)):
            row = QHBoxLayout()
            lbl = QLabel(label)
            lbl.setFixedWidth(34)
            sl = QSlider(Qt.Horizontal)
            sl.setRange(0, maxv)
            sl.setFixedHeight(18)
            val = QLabel("0")
            val.setFixedWidth(34)
            sl.valueChanged.connect(lambda v, k=key: self._slider_changed(k, v))
            row.addWidget(lbl)
            row.addWidget(sl, 1)
            row.addWidget(val)
            root.addLayout(row)
            self._sliders[key] = (sl, val)

        # 7 个快捷按钮
        quick = QGridLayout()
        quick.setSpacing(3)
        actions = (("互补色", self._q_complement), ("反相", self._q_invert), ("提亮", lambda: self._q_hsv(dv=+28)),
                   ("压暗", lambda: self._q_hsv(dv=-28)), ("去饱和", lambda: self._q_hsv(sat_scale=0.28)),
                   ("随机", self._q_random), ("还原", self._q_restore))
        for i, (text, fn) in enumerate(actions):
            btn = QPushButton(text)
            btn.setFixedHeight(24)
            btn.clicked.connect(fn)
            quick.addWidget(btn, i // 4, i % 4)
        root.addLayout(quick)

        # 72 色板 12x6（逐色 swatch 保留独立功能色 QSS，不参与动态主题重刷）
        grid = QGridLayout()
        grid.setSpacing(2)
        self._swatch_buttons: list[QPushButton] = []
        for i, col in enumerate(_PALETTE):
            b = QPushButton()
            b.setFixedSize(21, 16)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(swatch_qss(col.red(), col.green(), col.blue()))
            b.clicked.connect(lambda checked=False, c=col: self._set_from_qcolor(QColor(c.red(), c.green(), c.blue(), self.alpha)))
            grid.addWidget(b, i // 12, i % 12)
            self._swatch_buttons.append(b)
        root.addLayout(grid)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setFixedSize(78, 28)
        cancel.clicked.connect(self.reject)
        ok = QPushButton("确定")
        ok.setObjectName("primaryButton")
        ok.setFixedSize(90, 28)
        ok.clicked.connect(self.accept)
        bottom.addWidget(cancel)
        bottom.addWidget(ok)
        root.addLayout(bottom)

    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        cfg, synced, _radius = begin_hud_dialog(p, self, _CW, _CH, scope="settings")
        tk = current_tokens()
        draw_holo_title(p, self._title or "高级调色器", 24.0, 14.0, 18.0, 100, theme_aware=True)
        draw_text(p, QRectF(248, 19, 132, 16), "HOLO // PICKER", 9.2, _picker_subtitle_color(tk),
                  families=["Segoe UI"], align=Qt.AlignRight | Qt.AlignVCenter)
        cr = _CLOSE_RECT
        draw_theme_close_button(p, cr, hot=self._hot_close, tokens=tk)
        sep = QLinearGradient(24.0, 0.0, 416.0, 0.0)
        sep.setColorAt(0.0, QColor(255, 255, 255, 0))
        sep.setColorAt(0.25, QColor(255, 255, 255, 34))
        sep.setColorAt(0.75, QColor(255, 255, 255, 34))
        sep.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(QPen(sep, 0.8))
        p.drawLine(QPointF(24.0, 46.0), QPointF(416.0, 46.0))
        end_hud_dialog(p, cfg, synced, _CW, _CH, scope="settings", dpr=self.devicePixelRatioF())
        p.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and _CLOSE_RECT.contains(event.position()):
            self.reject()
            return
        if event.button() == Qt.LeftButton and event.position().y() < 46:
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        hot_close = _CLOSE_RECT.contains(event.position())
        if hot_close != self._hot_close:
            self._hot_close = hot_close
            self.setCursor(Qt.PointingHandCursor if hot_close else Qt.ArrowCursor)
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hot_close:
            self._hot_close = False
            self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    def set_hsv(self, *, hue: int | None = None, sat: int | None = None, val: int | None = None) -> None:
        self._exact_color = None
        if hue is not None:
            self.hue = max(0, min(359, int(hue)))
        if sat is not None:
            self.sat = max(0, min(255, int(sat)))
        if val is not None:
            self.val = max(0, min(255, int(val)))
        self._emit()

    def _set_from_qcolor(self, c: QColor) -> None:
        h, s, v, _ = c.getHsv()
        self.hue = max(0, h)
        self.sat = max(0, s)
        self.val = max(0, v)
        self.alpha = max(0, min(255, c.alpha()))
        self._exact_color = QColor(c)
        self._emit()

    def _emit(self) -> None:
        self._sync_widgets()
        if self._on_preview is not None:
            try:
                self._on_preview(self.current_color())
            except Exception:
                pass

    def _sync_widgets(self) -> None:
        self._updating = True
        try:
            c = self.current_color()
            rgb = (c.red(), c.green(), c.blue())
            values = {"A": self.alpha, "H": self.hue, "S": self.sat, "V": self.val,
                      "R": rgb[0], "G": rgb[1], "B": rgb[2]}
            for key, (sl, val_label) in self._sliders.items():
                sl.blockSignals(True)
                sl.setValue(values[key])
                sl.blockSignals(False)
                val_label.setText(str(values[key]))
            self._hex.blockSignals(True)
            self._hex.setText(f"{c.alpha():02X}{c.red():02X}{c.green():02X}{c.blue():02X}")
            self._hex.blockSignals(False)
            self._alpha_label.setText(f"RGBA {c.red()},{c.green()},{c.blue()},{c.alpha()} · {int(c.alpha() / 255 * 100)}%")
            self._sv.update()
            self._hue_bar.update()
            self._preview.update()
        finally:
            self._updating = False

    def _slider_changed(self, key: str, value: int) -> None:
        if self._updating:
            return
        if key == "A":
            self.alpha = value
            self._emit()
        elif key == "H":
            self.hue = value
            self._exact_color = None
            self._emit()
        elif key == "S":
            self.sat = value
            self._exact_color = None
            self._emit()
        elif key == "V":
            self.val = value
            self._exact_color = None
            self._emit()
        else:
            c = self.current_color()
            r, g, b = c.red(), c.green(), c.blue()
            if key == "R":
                r = value
            elif key == "G":
                g = value
            else:
                b = value
            self._set_from_qcolor(QColor(r, g, b, self.alpha))

    def _hex_entered(self) -> None:
        text = self._hex.text().strip().lstrip("#")
        try:
            if len(text) <= 6:
                text = "FF" + text.zfill(6)
            v = int(text, 16)
            c = QColor((v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF, (v >> 24) & 0xFF)
            if c.isValid():
                self._set_from_qcolor(c)
        except ValueError:
            self._sync_widgets()

    # ---- 快捷动作 ----
    def _q_complement(self) -> None:
        self.set_hsv(hue=(self.hue + 180) % 360)

    def _q_invert(self) -> None:
        c = self.current_color()
        self._set_from_qcolor(QColor(255 - c.red(), 255 - c.green(), 255 - c.blue(), self.alpha))

    def _q_hsv(self, *, dv: int = 0, sat_scale: float | None = None) -> None:
        sat = self.sat if sat_scale is None else int(self.sat * sat_scale)
        self.set_hsv(sat=sat, val=max(0, min(255, self.val + dv)))

    def _q_random(self) -> None:
        self.set_hsv(hue=random.randrange(360), sat=120 + random.randrange(136), val=150 + random.randrange(106))

    def _q_restore(self) -> None:
        self._set_from_qcolor(QColor(self.original_color))