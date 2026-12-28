"""生成应用图标文件 tools/app.ico（与运行时 app_icon() 完全同源）。

用于打包时把同一枚图标嵌入 exe：
- 根目录启动器（csc /win32icon）
- 程序\\PulseHUD.exe（PyInstaller --icon）
这样 Windows 任务栏 / 固定快捷方式读取的 exe 图标与窗口运行时图标保持一致，不会来回变化。

用法（在项目根目录下）：
    .venv\\Scripts\\python.exe tools\\make_app_icon.py
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
ICON_PATH = ROOT / "tools" / "app.ico"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def _icon_entries() -> list[tuple[int, bytes]]:
    """离屏渲染各尺寸图标，返回 (size, ICO 帧数据)。

    256px 使用 PNG 帧；其余尺寸使用 32 位 BMP(DIB) 帧，兼容 csc / Win32 资源编译器。
    """
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from heartwidget.ui.icons import app_icon

    icon = app_icon()
    entries: list[tuple[int, bytes]] = []
    for size in SIZES:
        pix = icon.pixmap(size, size)
        img = pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        if img.width() != size or img.height() != size:
            img = img.scaled(size, size)
        if size >= 256:
            from PySide6.QtCore import QBuffer, QIODevice

            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            img.save(buf, "PNG")
            entries.append((size, bytes(buf.data())))
            continue
        # DIB：BITMAPINFOHEADER + 自下而上 BGRA + 全 0 AND 掩码（32 位 alpha 生效）
        pixels = bytearray()
        for y in range(size - 1, -1, -1):
            for x in range(size):
                c = img.pixelColor(x, y)
                pixels += bytes((c.blue(), c.green(), c.red(), c.alpha()))
        header = struct.pack(
            "<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(pixels), 0, 0, 0, 0,
        )
        mask_row = ((size + 31) // 32) * 4
        mask = b"\x00" * (mask_row * size)
        entries.append((size, header + bytes(pixels) + mask))
    return entries


def build_ico(path: Path = ICON_PATH) -> Path:
    entries = _icon_entries()
    count = len(entries)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    directory = bytearray()
    payload = bytearray()
    for size, data in entries:
        wh = 0 if size >= 256 else size
        directory += struct.pack(
            "<BBBBHHII", wh, wh, 0, 0, 1, 32, len(data), offset,
        )
        payload += data
        offset += len(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + bytes(directory) + bytes(payload))
    return path


def main() -> int:
    path = build_ico()
    print(f"icon written: {path} ({path.stat().st_size} bytes, sizes={SIZES})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())