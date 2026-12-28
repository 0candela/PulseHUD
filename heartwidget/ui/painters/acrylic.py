"""Windows 毛玻璃（Acrylic）背景模糊辅助。

用 user32.SetWindowCompositionAttribute(ACCENT_ENABLE_ACRYLICBLURBEHIND) 让系统对窗口
背后的桌面做实时模糊；仅在本机 Windows 平台且窗口允许半透明时生效，任何失败都静默回退到
QPainter 自绘的半透明毛玻璃底，不影响离屏测试或其它平台。
"""

from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

_WCA_ACCENT_POLICY = 19
_ACCENT_DISABLED = 0
_ACCENT_ENABLE_ACRYLICBLURBEHIND = 4
_ACCENT_FLAG_DRAW_ALL = 2


def _is_windows_platform() -> bool:
    if sys.platform != "win32":
        return False
    if QGuiApplication.instance() is None:
        return False
    try:
        return str(QGuiApplication.platformName()).startswith("windows")
    except Exception:
        return False


class _AccentPolicy(ctypes.Structure):
    _fields_ = [
        ("AccentState", ctypes.c_int),
        ("AccentFlags", ctypes.c_int),
        ("GradientColor", ctypes.c_uint),
        ("AnimationId", ctypes.c_int),
    ]


class _WindowCompositionAttribData(ctypes.Structure):
    _fields_ = [
        ("Attribute", ctypes.c_int),
        ("Data", ctypes.c_void_p),
        ("SizeOfData", ctypes.c_size_t),
    ]


def _apply_accent(widget, state: int, flags: int, gradient: int) -> bool:
    if not _is_windows_platform():
        return False
    try:
        if not widget.testAttribute(Qt.WA_TranslucentBackground):
            widget.setAttribute(Qt.WA_TranslucentBackground, True)
        hwnd = int(widget.winId())
        if not hwnd:
            return False
        policy = _AccentPolicy(int(state), int(flags), int(gradient) & 0xFFFFFFFF, 0)
        data = _WindowCompositionAttribData(
            _WCA_ACCENT_POLICY,
            ctypes.cast(ctypes.pointer(policy), ctypes.c_void_p),
            ctypes.sizeof(policy),
        )
        fn = ctypes.windll.user32.SetWindowCompositionAttribute
        fn.argtypes = [ctypes.c_void_p, ctypes.POINTER(_WindowCompositionAttribData)]
        fn.restype = ctypes.c_int
        return bool(fn(ctypes.c_void_p(hwnd), ctypes.byref(data)))
    except Exception:
        return False


def disable_acrylic(widget) -> bool:
    """关闭系统毛玻璃并恢复普通透明分层窗口（0% 纯透模式必须关闭，否则会残留黑色底框）。"""
    return _apply_accent(widget, _ACCENT_DISABLED, 0, 0)


def enable_acrylic(widget, tint: tuple[int, int, int] = (15, 20, 32), alpha: int = 84) -> bool:
    """给顶层窗口开启系统级毛玻璃背景模糊；失败返回 False（调用方已有 QPainter 兜底）。

    alpha<=0 时不使用 ACCENT_ENABLE_ACRYLICBLURBEHIND（Windows 会在 alpha=0 时留下黑色底框），
    改为关闭窗口 Accent，让 Qt 的 WA_TranslucentBackground 恢复真正的 0% 纯透桌面。
    """
    a = max(0, min(255, int(alpha)))
    if a <= 0:
        return disable_acrylic(widget)
    r = max(0, min(255, int(tint[0])))
    g = max(0, min(255, int(tint[1])))
    b = max(0, min(255, int(tint[2])))
    # GradientColor 为 ABGR（0xAABBGGRR）
    gradient = (a << 24) | (b << 16) | (g << 8) | r
    return _apply_accent(widget, _ACCENT_ENABLE_ACRYLICBLURBEHIND, _ACCENT_FLAG_DRAW_ALL, gradient)