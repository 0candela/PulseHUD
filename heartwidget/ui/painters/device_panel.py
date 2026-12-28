"""设备选择页：逐行移植 C# `PaintPanel` / `PaintButton` / `RowRect`。

固定布局（窗口宽 320，面板态高 292）：
  消息 (12,28,296,18) · 4 行设备 (10, 52 + i*40, 300, 33) · 底部按钮 (12/168, 246, 140, 32)
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from ..constants import CANCEL_RECT, REFRESH_RECT
from .primitives import draw_text, rgb, rounded_path

ROW_X, ROW_TOP, ROW_W, ROW_H, ROW_STEP, MAX_ROWS = 10.0, 52.0, 300.0, 33.0, 40.0, 4


def row_rect(i: int) -> QRectF:
    return QRectF(ROW_X, ROW_TOP + i * ROW_STEP, ROW_W, ROW_H)


def paint_device_button(p: QPainter, r: QRectF, text: str, primary: bool) -> None:
    path = rounded_path(r, 16.0)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(rgb(255, 255, 255, 28 if primary else 16))
    p.drawPath(path)
    pen = QPen(rgb(255, 255, 255, 40 if primary else 30), 1.0)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()
    draw_text(p, r, text, 10.0, rgb(220, 228, 242) if primary else rgb(175, 186, 205),
              bold=True, align=Qt.AlignCenter)


def paint_device_panel(
    p: QPainter, width: float, *, message: str, devices, accent: QColor | None = None,
    font_a: QColor | None = None, font_b: QColor | None = None,
) -> list[tuple[QRectF, int]]:
    draw_text(p, QRectF(12.0, 28.0, 296.0, 18.0), message or "正在扫描手环广播…", 10.0,
              rgb(145, 170, 200), align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    dev_list = list(devices or [])[:MAX_ROWS]
    rows: list[tuple[QRectF, int]] = []
    for i in range(MAX_ROWS):
        r = row_rect(i)
        path = rounded_path(r, 9.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(255, 255, 255, 16))
        p.drawPath(path)
        p.setPen(QPen(rgb(255, 255, 255, 20), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.restore()
        if i >= len(dev_list):
            continue
        dev = dev_list[i]
        name = getattr(dev, "name", "") or "未命名设备"
        is_xiaomi = bool(getattr(dev, "xiaomi", True))
        rows.append((r, int(getattr(dev, "address", 0))))
        draw_text(p, QRectF(r.x() + 12.0, r.y(), r.width() - 76.0, r.height()), name, 11.33,
                  rgb(225, 233, 245) if is_xiaomi else rgb(170, 180, 198),
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        rssi = getattr(dev, "rssi", 0)
        draw_text(p, QRectF(r.x(), r.y(), r.width() - 12.0, r.height()), f"{int(rssi)} dBm", 10.0,
                  rgb(110, 120, 140), align=Qt.AlignRight | Qt.AlignVCenter)

    paint_device_button(p, QRectF(12.0, 246.0, 140.0, 32.0), "重新扫描", False)
    paint_device_button(p, QRectF(168.0, 246.0, 140.0, 32.0), "取消", True)
    return rows