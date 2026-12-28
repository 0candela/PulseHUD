"""应用图标：运行时程序化绘制，任务栏 / 系统托盘 / 窗口标题栏共用同一枚图标。

不依赖外部 .ico/.png 文件，源码运行与 PyInstaller 单文件 exe 行为一致。
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QIcon, QPainter, QPainterPath, QPen, QPixmap

from .painters.primitives import lin_grad, rgb, rounded_path

_ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
_PULSE_POINTS = (
    (0.16, 0.55), (0.31, 0.55), (0.39, 0.36), (0.50, 0.77),
    (0.58, 0.42), (0.65, 0.55), (0.84, 0.55),
)


def _render_icon(size: int) -> QPixmap:
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform, True)
    s = float(size)
    inset = s * 0.055
    box = QRectF(inset, inset, s - 2.0 * inset, s - 2.0 * inset)
    bg = rounded_path(box, s * 0.22)
    p.setPen(Qt.NoPen)
    p.setBrush(lin_grad(box, [(0.0, rgb(8, 20, 46)), (1.0, rgb(18, 30, 66))], 90.0))
    p.drawPath(bg)
    p.setPen(QPen(QBrush(lin_grad(box, [(0.0, rgb(56, 232, 255, 235)),
                                         (0.55, rgb(129, 140, 248, 235)),
                                         (1.0, rgb(244, 114, 182, 235))], 35.0)), max(1.0, s * 0.06)))
    p.setBrush(Qt.NoBrush)
    p.drawPath(bg)

    # 心电图折线：粗线条保证 16px 托盘/任务栏下仍清晰可辨
    line = QPainterPath()
    pts = [QPointF(x * s, y * s) for x, y in _PULSE_POINTS]
    line.moveTo(pts[0])
    for pt in pts[1:]:
        line.lineTo(pt)
    pulse_pen = QPen(QBrush(lin_grad(box, [(0.0, rgb(92, 238, 255)), (0.55, rgb(168, 180, 255)),
                                            (1.0, rgb(255, 130, 198))], 0.0)), max(2.0, s * 0.105))
    pulse_pen.setCapStyle(Qt.RoundCap)
    pulse_pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pulse_pen)
    p.setBrush(Qt.NoBrush)
    p.drawPath(line)
    p.end()
    return pix


@lru_cache(maxsize=1)
def app_icon() -> QIcon:
    """任务栏 / 托盘图标（多尺寸缓存，返回同一 QIcon 实例）。"""
    icon = QIcon()
    for size in _ICON_SIZES:
        icon.addPixmap(_render_icon(size))
    return icon