"""可复用交互控件与表单部件（设置弹窗 / 调色器等共用，避免重复拼同样的小部件）。"""

from __future__ import annotations

import time

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QSlider

from ..painters.heart import paint_heart
from ..styles import color_button_qss
from ..theme import color, make_font, to_argb


class ColorButton(QPushButton):
    """颜色值按钮：背景即当前颜色（AARRGGBB 带透明度），自动黑/白文字。"""

    def __init__(self, label: str, argb: str, parent=None) -> None:
        super().__init__(parent)
        self._label = label
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumWidth(170)
        self.set_argb(argb)

    def set_argb(self, argb: str) -> None:
        c = color(argb)
        text_col = "#081020" if c.lightness() > 145 else "#FFFFFF"
        self.setText(f"{self._label}  {to_argb(c)}")
        self.setStyleSheet(color_button_qss(c.red(), c.green(), c.blue(), c.alpha(), text_col))


class HeartCardButton(QPushButton):
    """心脏选择卡片：上方绘制迷你动态心脏，下方名称；可选中。"""

    def __init__(self, key: str, label: str, parent=None) -> None:
        super().__init__(parent)
        self._key = key
        self._label = label
        self._t0 = time.monotonic()
        self.setCheckable(True)
        self.setFixedSize(102, 68)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(label)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        path = QPainterPath()
        path.addRoundedRect(r, 10, 10)
        if self.isChecked():
            p.fillPath(path, QColor(56, 232, 255, 54))
            p.setPen(QPen(QColor(56, 232, 255), 1.6))
        else:
            p.fillPath(path, QColor(28, 44, 86, 150))
            p.setPen(QPen(QColor(90, 130, 190, 120), 1.0))
        p.drawPath(path)
        paint_heart(p, self.width() / 2.0, 25.0, 30.0, 26.0, self._key, time.monotonic() - self._t0)
        p.setFont(make_font(11, 0, bold=False))
        p.setPen(QColor(220, 235, 255, 235))
        p.drawText(QRectF(2, 45, self.width() - 4, 19), Qt.AlignCenter, self._label)
        p.end()


def add_labeled_combo(layout, label: str, items: list[str], current: int, on_change, *, label_width: int = 92) -> QComboBox:
    """向 layout 添加「标签 + 下拉框」一行，返回 QComboBox。"""
    row = QHBoxLayout()
    lbl = QLabel(label)
    lbl.setFixedWidth(label_width)
    combo = QComboBox()
    combo.addItems(items)
    combo.setCurrentIndex(max(0, min(len(items) - 1, int(current))))
    combo.currentIndexChanged.connect(on_change)
    row.addWidget(lbl)
    row.addWidget(combo, 1)
    layout.addLayout(row)
    return combo


def add_labeled_slider(
    layout, label: str, value: int, maxv: int, suffix: str, on_change, *, label_width: int = 92,
) -> QSlider:
    """向 layout 添加「标签 + 滑块 + 数值」一行，返回 QSlider。"""
    row = QHBoxLayout()
    lbl = QLabel(label)
    lbl.setFixedWidth(label_width)
    sl = QSlider(Qt.Horizontal)
    sl.setRange(0, maxv)
    sl.setValue(int(value))
    val = QLabel(f"{int(value)}{suffix}")
    val.setFixedWidth(44)

    def changed(v: int) -> None:
        val.setText(f"{v}{suffix}")
        on_change(v)

    sl.valueChanged.connect(changed)
    row.addWidget(lbl)
    row.addWidget(sl, 1)
    row.addWidget(val)
    layout.addLayout(row)
    return sl