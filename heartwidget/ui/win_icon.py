"""Windows 窗口类图标同步：让任务栏使用 PulseHUD 的心电图标。

Qt 在 Windows 注册的顶层窗口类（``Qt6xxxQWindowIcon`` 等）自带系统默认窗口类图标，
而 Windows 11 任务栏在应用未固定（没有快捷方式图标可借用）时会显示这个通用默认图标，
即使窗口自身的 ``WM_SETICON`` 已经是自定义图标。

这里在窗口首次显示前，把 Qt 窗口类的 ``GCLP_HICON`` / ``GCLP_HICONSM`` 也替换成
运行时绘制的应用图标，并且用应用级事件过滤器覆盖后续动态创建的所有弹窗/任务窗。
非 Windows 平台或离屏平台下所有函数安全空操作。
"""

from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QIcon, QImage
from PySide6.QtWidgets import QWidget

_GCLP_HICON = -14
_GCLP_HICONSM = -34
_ICON_BIG_SIZE = 64
_ICON_SMALL_SIZE = 32

# 进程级缓存：HICON 必须一直存活到进程退出，窗口类只保存句柄指针；
# 同时持有 QIcon 引用，防止对象释放后 id() 复用导致取到错误图标。
_HICON_CACHE: dict[int, tuple[QIcon, int, int]] = {}


if os.name == "nt":
    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class _BITMAPINFO(ctypes.Structure):
        _fields_ = [
            ("bmiHeader", _BITMAPINFOHEADER),
            ("bmiColors", wintypes.DWORD * 3),
        ]

    class _ICONINFO(ctypes.Structure):
        _fields_ = [
            ("fIcon", wintypes.BOOL),
            ("xHotspot", wintypes.DWORD),
            ("yHotspot", wintypes.DWORD),
            ("hbmMask", wintypes.HBITMAP),
            ("hbmColor", wintypes.HBITMAP),
        ]

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

    _user32.SetClassLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_size_t]
    _user32.SetClassLongPtrW.restype = ctypes.c_size_t
    _user32.GetDC.argtypes = [wintypes.HWND]
    _user32.GetDC.restype = wintypes.HDC
    _user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    _user32.ReleaseDC.restype = ctypes.c_int
    _user32.CreateIconIndirect.argtypes = [ctypes.POINTER(_ICONINFO)]
    _user32.CreateIconIndirect.restype = wintypes.HICON

    _gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    _gdi32.CreateCompatibleDC.restype = wintypes.HDC
    _gdi32.DeleteDC.argtypes = [wintypes.HDC]
    _gdi32.DeleteDC.restype = wintypes.BOOL
    _gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC,
        ctypes.c_void_p,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p),
        wintypes.HANDLE,
        wintypes.DWORD,
    ]
    _gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    _gdi32.CreateBitmap.argtypes = [
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.c_void_p,
    ]
    _gdi32.CreateBitmap.restype = wintypes.HBITMAP
    _gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    _gdi32.DeleteObject.restype = wintypes.BOOL


def _qicon_to_hicon(icon: QIcon, size: int) -> int:
    """把 QIcon 渲染成指定像素尺寸的 32 位 ARGB HICON；失败返回 0。"""
    if os.name != "nt":
        return 0
    try:
        pixmap = icon.pixmap(size, size)
        image = pixmap.toImage()
        if image.isNull():
            return 0
        image = image.convertToFormat(QImage.Format.Format_ARGB32)
        width, height = int(image.width()), int(image.height())
        if width <= 0 or height <= 0:
            return 0

        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height  # 顶行在前
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0  # BI_RGB

        hdc = _user32.GetDC(None)
        if not hdc:
            return 0
        mem_dc = _gdi32.CreateCompatibleDC(hdc)
        _user32.ReleaseDC(None, hdc)
        if not mem_dc:
            return 0

        bits = ctypes.c_void_p()
        hbm_color = _gdi32.CreateDIBSection(
            mem_dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0,
        )
        _gdi32.DeleteDC(mem_dc)
        if not hbm_color or not bits.value:
            if hbm_color:
                _gdi32.DeleteObject(hbm_color)
            return 0

        raw = bytes(image.constBits())
        stride = int(image.bytesPerLine())
        row_bytes = width * 4
        for y in range(height):
            start = y * stride
            ctypes.memmove(bits.value + y * row_bytes, raw[start:start + row_bytes], row_bytes)

        hbm_mask = _gdi32.CreateBitmap(width, height, 1, 1, None)
        if not hbm_mask:
            _gdi32.DeleteObject(hbm_color)
            return 0
        info = _ICONINFO(True, 0, 0, hbm_mask, hbm_color)
        hicon = _user32.CreateIconIndirect(ctypes.byref(info))
        _gdi32.DeleteObject(hbm_mask)
        _gdi32.DeleteObject(hbm_color)
        return int(hicon or 0)
    except Exception:
        return 0


def _class_hicons(icon: QIcon) -> tuple[int, int]:
    key = id(icon)
    cached = _HICON_CACHE.get(key)
    if cached and cached[0] is icon and cached[1] and cached[2]:
        return cached[1], cached[2]
    pair = (_qicon_to_hicon(icon, _ICON_BIG_SIZE), _qicon_to_hicon(icon, _ICON_SMALL_SIZE))
    _HICON_CACHE[key] = (icon, pair[0], pair[1])
    return pair


def apply_window_class_icon(widget: QWidget | None, icon: QIcon | None = None) -> bool:
    """把顶层窗口所用 Qt 窗口类的图标替换为应用图标；返回是否有写入成功。"""
    if os.name != "nt" or widget is None:
        return False
    try:
        if not widget.isWindow():
            return False
        if icon is None:
            from .icons import app_icon
            icon = app_icon()
        hwnd = int(widget.winId())
        if not hwnd:
            return False
        big, small = _class_hicons(icon)
        applied = False
        if big:
            ctypes.set_last_error(0)
            _user32.SetClassLongPtrW(wintypes.HWND(hwnd), _GCLP_HICON, big)
            if ctypes.get_last_error() == 0:
                applied = True
        if small:
            ctypes.set_last_error(0)
            _user32.SetClassLongPtrW(wintypes.HWND(hwnd), _GCLP_HICONSM, small)
            if ctypes.get_last_error() == 0:
                applied = True
        return applied
    except Exception:
        return False


class WindowClassIconFilter(QObject):
    """应用级事件过滤器：任意顶层窗口首次 Show 前同步窗口类图标。"""

    def __init__(self, icon: QIcon | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._icon = icon

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt 接口命名
        try:
            if event.type() == QEvent.Type.Show and isinstance(watched, QWidget):
                if watched.isWindow():
                    icon = self._icon
                    if icon is None:
                        from .icons import app_icon
                        icon = app_icon()
                    apply_window_class_icon(watched, icon)
        except Exception:
            pass
        return False