"""动态识别：通过键盘/鼠标活跃度 + 前台窗口识别当前是在玩游戏、工作还是未操作。

实现原则：
- 只统计「按键次数 / 鼠标操作次数 / 无操作时长」以及前台窗口的进程名、窗口标题；
  不记录具体按了哪个键，也不截取屏幕或窗口内容。
- Windows 下使用 GetForegroundWindow / QueryFullProcessImageNameW / GetLastInputInfo /
  GetAsyncKeyState / GetCursorPos，不需要管理员权限，不安装全局键盘钩子。
- 游戏识别：内置常见游戏进程/目录规则，并读取本机 Steam libraryfolders.vdf 与
  appmanifest_*.acf 匹配 Steam 游戏名称；非 Windows 或读取失败时安全降级。
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import threading
import time
from collections import deque
from dataclasses import dataclass, field, replace
from pathlib import Path

STATE_GAME = "game"
STATE_WORK = "work"
STATE_IDLE = "idle"
STATE_OTHER = "other"
STATE_PAUSED = "paused"
STATE_EMPTY = "empty"          # 无数据未采样（关闭识别或程序未运行的时间段）

STATE_LABELS = {
    STATE_GAME: "正在游戏",
    STATE_WORK: "工作中",
    STATE_IDLE: "未操作",
    STATE_OTHER: "其他活动",
    STATE_PAUSED: "已关闭",
    STATE_EMPTY: "无数据未采样",
}

# 每日更新/换日时间选项：默认 24:00（午夜），可在 24:00～次日 06:00 间以 30 分钟调整
ROLLOVER_CHOICES: tuple[str, ...] = (
    "24:00", "00:30", "01:00", "01:30", "02:00", "02:30",
    "03:00", "03:30", "04:00", "04:30", "05:00", "05:30", "06:00",
)
_MIN_GAP_SECONDS = 1.0
_EMPTY_DETAIL = "该时段未采样（识别关闭或程序未运行）"

# 计入「工作中」的分类；影音/游戏平台/系统操作归到「其他活动」
WORK_CATEGORIES = {"开发编程", "文档办公", "沟通协作", "网页浏览", "设计创作", "学习阅读"}


def fmt_duration_short(seconds: float) -> str:
    s = max(0, int(round(float(seconds or 0))))
    if s < 60:
        return f"{s} 秒"
    if s < 3600:
        return f"{s // 60} 分 {s % 60} 秒"
    return f"{s // 3600} 小时 {(s % 3600) // 60} 分"


def rollover_minutes(value) -> int:
    """把 24:00 / 03:00 / 180 之类的配置转成 0～360 的「距 0 点分钟数」。"""
    if value is None or isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        minutes = int(round(float(value)))
    else:
        s = str(value).strip()
        if s in ("", "24:00", "24点", "24"):
            return 0
        m = re.fullmatch(r"(\d{1,2})\s*[:：]\s*(\d{2})", s)
        if not m:
            return 0
        minutes = int(m.group(1)) * 60 + int(m.group(2))
    return max(0, min(360, minutes))


def rollover_label(minutes) -> str:
    m = max(0, min(360, int(minutes or 0)))
    if m == 0:
        return "24:00"
    return f"{m // 60:02d}:{m % 60:02d}"


def normalize_rollover_value(value) -> str:
    s = str(value).strip() if value is not None else ""
    if s in ROLLOVER_CHOICES:
        return s
    m = rollover_minutes(value)
    snapped = ((int(m) + 15) // 30) * 30
    snapped = max(0, min(360, snapped))
    if snapped == 0:
        return "24:00"
    return f"{snapped // 60:02d}:{snapped % 60:02d}"


def unit_bounds(ts: float, rollover_min: int = 0) -> tuple[str, float, float]:
    """返回 (识别日 key, 该日单位开始时间戳, 结束时间戳)。

    识别日从每天设定的更新时间开始，到次日同一时间结束；默认 24:00 即自然日。
    """
    import datetime as _dt

    rm = max(0, min(360, int(rollover_min or 0)))
    dt = _dt.datetime.fromtimestamp(float(ts))
    shifted = dt - _dt.timedelta(minutes=rm)
    date = shifted.date()
    start_dt = _dt.datetime.combine(date, _dt.time(0, 0)) + _dt.timedelta(minutes=rm)
    return date.isoformat(), start_dt.timestamp(), (start_dt + _dt.timedelta(days=1)).timestamp()


# ======================================================================
# 进程 / 输入探针
# ======================================================================
@dataclass(frozen=True)
class ForegroundInfo:
    exe: str = ""            # 小写进程文件名，如 code.exe
    exe_path: str = ""       # 完整路径（可能因权限拿不到）
    title: str = ""          # 窗口标题
    pid: int = 0


@dataclass(frozen=True)
class InputInfo:
    idle_seconds: float = 0.0
    cursor_x: int = 0
    cursor_y: int = 0
    key_total: int = 0       # 探针生命周期内累计按键次数（近似）
    mouse_total: int = 0     # 探针生命周期内累计鼠标移动/点击次数（近似）
    input_tick: int = 0      # GetLastInputInfo.dwTime


# PulseHUD 本体的进程名（小写）。点击悬浮窗/监测面板/动态识别窗口时前台会变成自己，
# 这不是用户“在做的事”，识别时要忽略并沿用上一段真实活动，也不能写进最近活动记录。
_SELF_EXES = {
    "pulsehud.exe",
    "heartwidget.exe",
}


def is_own_foreground(fg: ForegroundInfo, self_pid: int | None = None) -> bool:
    """前台窗口是否属于 PulseHUD 本体（同一进程 pid，或本体 exe 名）。"""
    if fg is None:
        return False
    try:
        if int(fg.pid or 0) and int(fg.pid) == int(os.getpid() if self_pid is None else self_pid):
            return True
    except Exception:
        pass
    return (fg.exe or "").strip().lower() in _SELF_EXES


class NullProbe:
    """非 Windows / 测试环境的空探针：不读取真实输入，只返回空前台窗口。"""

    def read(self) -> tuple[ForegroundInfo, InputInfo]:
        return ForegroundInfo(), InputInfo()


# 常见按键虚拟键码（键盘计数采样用）：0x30~0x5A 数字/字母及符号，常用编辑/修饰/方向/功能键。
_COMMON_SAMPLE_VKS: tuple[int, ...] = tuple(sorted(set(
    list(range(0x30, 0x5B))  # 0-9、A-Z 及标点
    + [0x08, 0x09, 0x0D, 0x10, 0x11, 0x12, 0x13, 0x14, 0x1B, 0x20,
       0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28,
       0x5B, 0x5C, 0x5D, 0x60, 0x61, 0x62, 0x63, 0x64, 0x65, 0x66, 0x67,
       0x68, 0x69, 0x6A, 0x6B, 0x6C, 0x6D, 0x6E, 0x6F, 0x70, 0x71, 0x72,
       0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7A, 0x7B, 0x7C, 0x7D, 0x7E, 0x7F,
       0x90, 0x91, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5,
       0xBA, 0xBB, 0xBC, 0xBD, 0xBE, 0xBF, 0xC0, 0xDB,
       0xDC, 0xDD, 0xDE, 0xDF, 0xE2]
    + list(range(0x70, 0x88))  # F1~F24
)))


class _RawInputCounter:
    """后台 Raw Input 计数器：隐藏窗口 + 消息循环，精确统计键盘按下与鼠标点击/滚轮/移动。

    使用 RIDEV_INPUTSINK 注册键盘(0x01/0x06)与鼠标(0x01/0x02)，即使焦点在其他
    程序或全屏游戏里也能收到事件；不安装全局钩子，不记录按键内容（只计数）。
    """

    def __init__(self, user32, kernel32, wintypes) -> None:
        self._user32 = user32
        self._kernel32 = kernel32
        self._wintypes = wintypes
        self._lock = threading.Lock()
        self._key_events = 0
        self._mouse_events = 0
        self._moved = False
        self._down_keys: set[int] = set()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="heartwidget-rawinput", daemon=True)
        self.ok = False
        self._hwnd = None
        self._tid = 0
        self._wndproc_ref = None
        self._RAWINPUT = None
        self._RAWINPUTHEADER_SIZE = 0
        self._GetRawInputData = None
        self._thread.start()

    def wait_ready(self, timeout: float = 0.5) -> bool:
        self._ready.wait(timeout)
        return bool(self.ok)

    def consume(self) -> tuple[int, int, bool]:
        """取走自上次调用以来的 (键盘按下次数, 鼠标点击+滚轮次数, 是否有移动)。"""
        with self._lock:
            k, m, mv = self._key_events, self._mouse_events, self._moved
            self._key_events = 0
            self._mouse_events = 0
            self._moved = False
        return k, m, mv

    def stop(self) -> None:
        if self._tid:
            try:
                self._user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)  # WM_QUIT
            except Exception:
                pass
        try:
            if self._thread.is_alive() and self._thread is not threading.current_thread():
                self._thread.join(timeout=0.5)
        except Exception:
            pass

    def _on_raw_input(self, lparam: int) -> None:
        try:
            mask = (1 << (8 * ctypes.sizeof(ctypes.c_void_p))) - 1
            hraw = ctypes.c_void_p(int(lparam) & mask)
            size = self._wintypes.UINT(0)
            self._GetRawInputData(
                hraw, 0x10000003, None, ctypes.byref(size), self._RAWINPUTHEADER_SIZE
            )
            if size.value <= 0 or size.value > 4096:
                return
            alloc = max(int(size.value), ctypes.sizeof(self._RAWINPUT))
            buf = ctypes.create_string_buffer(alloc)
            ret = self._GetRawInputData(
                hraw, 0x10000003, buf, ctypes.byref(size), self._RAWINPUTHEADER_SIZE
            )
            if ret == 0xFFFFFFFF or ret == 0:
                return
            raw = ctypes.cast(buf, ctypes.POINTER(self._RAWINPUT)).contents
            dw_type = int(raw.header.dwType)
            if dw_type == 2:  # RIM_TYPEKEYBOARD
                kb = raw.data.keyboard
                vk = int(kb.VKey)
                if not vk or vk == 0xFF:
                    return
                if int(kb.Flags) & 0x01:  # RI_KEY_BREAK：抬起
                    self._down_keys.discard(vk)
                    return
                # 首次按下才计数（长按自动重复的 WM_KEYDOWN 不重复计）
                if vk not in self._down_keys:
                    self._down_keys.add(vk)
                    with self._lock:
                        self._key_events += 1
            elif dw_type == 1:  # RIM_TYPEMOUSE
                ms = raw.data.mouse
                bf = int(ms.buttons.pair.usButtonFlags)
                clicks = bin(bf & 0x0155).count("1") if (bf & 0x0155) else 0
                wheel = 0
                if bf & 0x0400 or bf & 0x0800:  # WHEEL / HWHEEL
                    delta = int(ctypes.c_short(ms.buttons.pair.usButtonData).value)
                    if delta:
                        wheel = max(1, abs(delta) // 120)
                if clicks or wheel:
                    with self._lock:
                        self._mouse_events += clicks + wheel
                if int(ms.lLastX) or int(ms.lLastY):
                    self._moved = True
        except Exception:
            pass

    def _run(self) -> None:
        wc = None
        cls = ""
        hinst = None
        user32 = self._user32
        kernel32 = self._kernel32
        wt = self._wintypes
        try:
            WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

            class WNDCLASSEXW(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wt.UINT),
                    ("style", wt.UINT),
                    ("lpfnWndProc", WNDPROC),
                    ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int),
                    ("hInstance", wt.HINSTANCE),
                    ("hIcon", wt.HANDLE),
                    ("hCursor", wt.HANDLE),
                    ("hbrBackground", wt.HANDLE),
                    ("lpszMenuName", wt.LPCWSTR),
                    ("lpszClassName", wt.LPCWSTR),
                    ("hIconSm", wt.HANDLE),
                ]

            class RAWINPUTDEVICE(ctypes.Structure):
                _fields_ = [
                    ("usUsagePage", wt.USHORT),
                    ("usUsage", wt.USHORT),
                    ("dwFlags", wt.DWORD),
                    ("hwndTarget", wt.HWND),
                ]

            class RAWINPUTHEADER(ctypes.Structure):
                _fields_ = [
                    ("dwType", wt.DWORD),
                    ("dwSize", wt.DWORD),
                    ("hDevice", wt.HANDLE),
                    ("wParam", wt.WPARAM),
                ]

            class RAWKEYBOARD(ctypes.Structure):
                _fields_ = [
                    ("MakeCode", wt.USHORT),
                    ("Flags", wt.USHORT),
                    ("Reserved", wt.USHORT),
                    ("VKey", wt.USHORT),
                    ("Message", wt.UINT),
                    ("ExtraInformation", wt.ULONG),
                ]

            class _BUTTON_PAIR(ctypes.Structure):
                _fields_ = [("usButtonFlags", wt.USHORT), ("usButtonData", wt.USHORT)]

            class _BUTTONS(ctypes.Union):
                _fields_ = [("ulButtons", wt.ULONG), ("pair", _BUTTON_PAIR)]

            class RAWMOUSE(ctypes.Structure):
                _fields_ = [
                    ("usFlags", wt.USHORT),
                    ("_pad", wt.USHORT),
                    ("buttons", _BUTTONS),
                    ("ulRawButtons", wt.ULONG),
                    ("lLastX", wt.LONG),
                    ("lLastY", wt.LONG),
                    ("ulExtraInformation", wt.ULONG),
                ]

            class _RAWDATA(ctypes.Union):
                _fields_ = [
                    ("mouse", RAWMOUSE),
                    ("keyboard", RAWKEYBOARD),
                    ("_pad", ctypes.c_byte * 64),
                ]

            class RAWINPUT(ctypes.Structure):
                _fields_ = [("header", RAWINPUTHEADER), ("data", _RAWDATA)]

            self._RAWINPUT = RAWINPUT
            self._RAWINPUTHEADER_SIZE = ctypes.sizeof(RAWINPUTHEADER)

            kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
            kernel32.GetModuleHandleW.restype = wt.HINSTANCE
            kernel32.GetCurrentThreadId.restype = wt.DWORD
            hinst = kernel32.GetModuleHandleW(None)
            user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
            user32.DefWindowProcW.restype = ctypes.c_ssize_t
            user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
            user32.RegisterClassExW.restype = wt.USHORT
            user32.CreateWindowExW.argtypes = [
                wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                wt.HWND, getattr(wt, "HMENU", wt.HANDLE), wt.HINSTANCE, ctypes.c_void_p,
            ]
            user32.CreateWindowExW.restype = wt.HWND
            user32.RegisterRawInputDevices.argtypes = [
                ctypes.POINTER(RAWINPUTDEVICE), wt.UINT, wt.UINT,
            ]
            user32.RegisterRawInputDevices.restype = wt.BOOL
            user32.GetRawInputData.argtypes = [
                wt.HANDLE, wt.UINT, ctypes.c_void_p, ctypes.POINTER(wt.UINT), wt.UINT,
            ]
            user32.GetRawInputData.restype = wt.UINT
            user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
            user32.GetMessageW.restype = ctypes.c_int
            user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
            user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
            user32.DispatchMessageW.restype = ctypes.c_ssize_t
            user32.DestroyWindow.argtypes = [wt.HWND]
            user32.UnregisterClassW.argtypes = [wt.LPCWSTR, wt.HINSTANCE]
            user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
            self._GetRawInputData = user32.GetRawInputData

            def _wndproc(hwnd, msg, wparam, lparam):
                try:
                    if msg == 0x00FF:  # WM_INPUT
                        self._on_raw_input(int(lparam))
                        return 0
                except Exception:
                    pass
                return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

            self._wndproc_ref = WNDPROC(_wndproc)
            cls = f"HeartWidgetRawInput_{os.getpid()}_{id(self)}"
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.lpfnWndProc = self._wndproc_ref
            wc.hInstance = hinst
            wc.lpszClassName = cls
            if not user32.RegisterClassExW(ctypes.byref(wc)):
                raise OSError("RegisterClassExW failed")
            hwnd = user32.CreateWindowExW(
                0, cls, "HeartWidgetRawInputSink", 0x00CF0000, 0, 0, 0, 0,
                None, None, hinst, None,
            )
            if not hwnd:
                raise OSError("CreateWindowExW failed")
            self._hwnd = hwnd
            devices = (RAWINPUTDEVICE * 2)(
                RAWINPUTDEVICE(0x01, 0x06, 0x00000100, hwnd),  # keyboard, RIDEV_INPUTSINK
                RAWINPUTDEVICE(0x01, 0x02, 0x00000100, hwnd),  # mouse, RIDEV_INPUTSINK
            )
            if not user32.RegisterRawInputDevices(devices, 2, ctypes.sizeof(RAWINPUTDEVICE)):
                raise OSError("RegisterRawInputDevices failed")
            self._tid = int(kernel32.GetCurrentThreadId())
            self.ok = True
            self._ready.set()
            msg = wt.MSG()
            while int(user32.GetMessageW(ctypes.byref(msg), None, 0, 0)) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            self.ok = False
            self._ready.set()
        finally:
            self._ready.set()
            try:
                if self._hwnd:
                    user32.DestroyWindow(self._hwnd)
                if cls:
                    user32.UnregisterClassW(cls, hinst)
            except Exception:
                pass
            self._hwnd = None


class WindowsActivityProbe:
    """Windows 原生只读探针：前台窗口 + 空闲时长 + 按键/鼠标累计次数。"""

    def __init__(self) -> None:
        from ctypes import wintypes

        self._user32 = ctypes.windll.user32
        self._kernel32 = ctypes.windll.kernel32
        self._wintypes = wintypes
        self._user32.GetForegroundWindow.restype = wintypes.HWND
        self._user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        self._user32.GetWindowTextLengthW.restype = ctypes.c_int
        self._user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self._user32.GetWindowTextW.restype = ctypes.c_int
        # 跨进程读取窗口标题时不能用 GetWindowTextW：它会向目标窗口同步发送
        # WM_GETTEXT，目标游戏/程序未响应时会一直阻塞（探针线程卡死 → 整个程序
        # “未响应”）。改用带超时的 SendMessageTimeoutW，超时即返回空标题。
        self._user32.SendMessageTimeoutW.argtypes = [
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
            wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t),
        ]
        self._user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
        self._user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self._user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        self._user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self._user32.GetAsyncKeyState.restype = ctypes.c_short
        self._kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self._kernel32.OpenProcess.restype = wintypes.HANDLE
        self._kernel32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
        ]
        self._kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        self._kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._kernel32.CloseHandle.restype = wintypes.BOOL
        self._kernel32.GetTickCount64.restype = ctypes.c_uint64

        class _LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        class _POINT(ctypes.Structure):
            _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

        self._LASTINPUTINFO = _LASTINPUTINFO
        self._POINT = _POINT
        self._down_keys: set[int] = set()
        self._down_mouse: set[int] = set()
        self._key_total = 0
        self._mouse_total = 0
        self._last_cursor: tuple[int, int] | None = None
        self._last_tick = 0
        self._mouse_vks = (0x01, 0x02, 0x04, 0x05, 0x06)  # 左/右/中键、侧键
        # 只轮询常见输入键（字母/数字/功能键/修饰键/方向键/编辑导航键，约 110 个），
        # 不再逐个 GetAsyncKeyState 扫描 0x08~0xFF 全部 248 个虚拟键。
        self._sample_keys = _COMMON_SAMPLE_VKS
        # 真实键盘/鼠标次数优先用 Raw Input 后台窗口统计（不受游戏轮询
        # GetAsyncKeyState 清低位、鼠标锁定隐藏光标的影响）；仅在注册失败时
        # 退回 GetAsyncKeyState 轮询（也用于直接调用 _input() 的单元测试）。
        self._raw = None
        self._raw_failed = False

    def _window_title(self, hwnd) -> str:
        """带超时读取窗口标题，目标窗口无响应时最多等待 60ms 后返回空串。"""
        try:
            buf = ctypes.create_unicode_buffer(512)
            result = ctypes.c_size_t(0)
            ok = self._user32.SendMessageTimeoutW(
                hwnd, 0x000D, 512, ctypes.addressof(buf), 0x0002 | 0x0001, 60,
                ctypes.byref(result),
            )
            if ok:
                n = max(0, min(int(result.value), 511))
                return buf.value[:n].strip() if n else ""
        except Exception:
            pass
        return ""

    def _foreground(self) -> ForegroundInfo:
        hwnd = self._user32.GetForegroundWindow()
        if not hwnd:
            return ForegroundInfo()
        title = self._window_title(hwnd)
        pid = self._wintypes.DWORD(0)
        self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        pid_val = int(pid.value)
        exe_path = ""
        exe = ""
        if pid_val:
            handle = self._kernel32.OpenProcess(0x1000, False, pid_val)  # PROCESS_QUERY_LIMITED_INFORMATION
            if handle:
                try:
                    size = self._wintypes.DWORD(1024)
                    buf = ctypes.create_unicode_buffer(1024)
                    if self._kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                        exe_path = buf.value
                        exe = os.path.basename(exe_path).lower()
                finally:
                    self._kernel32.CloseHandle(handle)
        return ForegroundInfo(exe=exe, exe_path=exe_path, title=title, pid=pid_val)

    def _input(self) -> InputInfo:
        # 1) 空闲时长 + 输入时间戳（只调用一次 GetLastInputInfo）
        idle_seconds = 0.0
        tick = 0
        try:
            lii = self._LASTINPUTINFO()
            lii.cbSize = ctypes.sizeof(lii)
            if self._user32.GetLastInputInfo(ctypes.byref(lii)):
                tick = int(lii.dwTime)
                uptime32 = int(self._kernel32.GetTickCount64()) & 0xFFFFFFFF
                diff = (uptime32 - tick) & 0xFFFFFFFF
                if diff < 0x80000000:
                    idle_seconds = diff / 1000.0
        except Exception:
            idle_seconds = 0.0
            tick = 0

        # 2) 光标位置 + 鼠标移动
        cursor_x = cursor_y = 0
        moved = False
        try:
            pt = self._POINT()
            if self._user32.GetCursorPos(ctypes.byref(pt)):
                cursor_x, cursor_y = int(pt.x), int(pt.y)
                if self._last_cursor is not None:
                    dx = cursor_x - self._last_cursor[0]
                    dy = cursor_y - self._last_cursor[1]
                    if dx * dx + dy * dy >= 4:
                        moved = True
                self._last_cursor = (cursor_x, cursor_y)
        except Exception:
            pass

        # 3) 鼠标按键与键盘按键（只计数，不保存键值内容）
        key_new = 0
        mouse_new = 0
        if self._raw is not None:
            # Raw Input 精确计数：每次按下算 1 次，长按不重复；滚轮按格数；
            # 鼠标移动按采样周期合并为 1 次操作（光标被游戏锁定也能通过相对位移感知）
            raw_key, raw_mouse, raw_moved = self._raw.consume()
            key_new = int(raw_key)
            mouse_new = int(raw_mouse)
            if raw_moved:
                moved = True
            # Raw Input 已覆盖键盘/鼠标全部按键，不再用 tick_changed 猜“未知操作”，
            # 避免把没识别到的键盘输入错记成鼠标操作。
            self._last_tick = tick
        else:
            # 兜底轮询（Raw Input 注册失败时）：GetAsyncKeyState 返回值最高位
            # 0x8000 = 当前按住；最低位 0x0001 = 上次调用之后发生过按下。
            # 上一轮已按住不放的键不重复计数（避免长按自动重复虚增）。
            for vk in self._mouse_vks:
                try:
                    raw = int(self._user32.GetAsyncKeyState(vk)) & 0xFFFF
                except Exception:
                    raw = 0
                down = bool(raw & 0x8000)
                was_down = vk in self._down_mouse
                if not was_down and (down or bool(raw & 0x0001)):
                    mouse_new += 1
                if down:
                    self._down_mouse.add(vk)
                else:
                    self._down_mouse.discard(vk)
            for vk in self._sample_keys:
                try:
                    raw = int(self._user32.GetAsyncKeyState(vk)) & 0xFFFF
                except Exception:
                    raw = 0
                down = bool(raw & 0x8000)
                was_down = vk in self._down_keys
                if not was_down and (down or bool(raw & 0x0001)):
                    key_new += 1
                if down:
                    self._down_keys.add(vk)
                else:
                    self._down_keys.discard(vk)

            tick_changed = tick != self._last_tick
            if tick_changed and key_new == 0 and mouse_new == 0 and not moved:
                mouse_new = 1  # 滚轮等未被按键采样捕获的输入也算一次操作
            self._last_tick = tick

        self._key_total += key_new
        self._mouse_total += mouse_new + (1 if moved else 0)
        return InputInfo(
            idle_seconds=idle_seconds, cursor_x=cursor_x, cursor_y=cursor_y,
            key_total=self._key_total, mouse_total=self._mouse_total, input_tick=tick,
        )

    def _ensure_raw_input(self) -> None:
        if self._raw is not None or self._raw_failed:
            return
        try:
            raw = _RawInputCounter(self._user32, self._kernel32, self._wintypes)
            if raw.wait_ready(0.5) and raw.ok:
                self._raw = raw
            else:
                raw.stop()
                self._raw_failed = True
        except Exception:
            self._raw_failed = True

    def close(self) -> None:
        raw, self._raw = self._raw, None
        if raw is not None:
            try:
                raw.stop()
            except Exception:
                pass

    def read(self) -> tuple[ForegroundInfo, InputInfo]:
        self._ensure_raw_input()
        try:
            fg = self._foreground()
        except Exception:
            fg = ForegroundInfo()
        try:
            inp = self._input()
        except Exception:
            inp = InputInfo()
        return fg, inp


def create_probe():
    try:
        if os.name == "nt":
            return WindowsActivityProbe()
    except Exception:
        pass
    return NullProbe()


# ======================================================================
# 游戏目录与分类
# ======================================================================
@dataclass(frozen=True)
class _GameRule:
    name: str
    exes: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()


_GAME_RULES: tuple[_GameRule, ...] = (
    _GameRule("艾尔登法环", ("eldenring.exe",), ("elden ring", "eldenring", "艾尔登法环")),
    _GameRule("艾尔登法环 黑夜君临", ("nightreign.exe",), ("nightreign", "黑夜君临")),
    _GameRule("黑暗之魂3", ("darksouls3.exe",), ("dark souls iii", "dark souls 3", "黑暗之魂3")),
    _GameRule("只狼：影逝二度", ("sekiro.exe",), ("sekiro", "只狼")),
    _GameRule("装甲核心6", ("armoredcore6.exe",), ("armored core", "装甲核心")),
    _GameRule("鸣潮", ("wuthering waves.exe", "wutheringwaves.exe"),
              ("wuthering waves", "wutheringwaves", "鸣潮")),
    _GameRule("穿越火线", ("crossfire.exe", "cf.exe"), ("crossfire", "穿越火线")),
    _GameRule("卡拉彼丘", ("calabiyau.exe", "calabiyau-win64-shipping.exe"),
              ("calabiyau", "strinova", "卡拉彼丘")),
    _GameRule("战双帕弥什", ("pgr.exe", "punishing.exe", "punishing-windows.exe"),
              ("punishing", "gray raven", "战双", "pgr")),
    _GameRule("魔女之泉 R", ("witchspringr.exe",), ("witchspring r", "witchspringr", "魔女之泉 r")),
    _GameRule("魔女之泉3", ("witchspring3.exe",), ("witchspring 3", "witchspring3", "魔女之泉3")),
    _GameRule("魔女之泉4", ("witchspring4.exe",), ("witchspring 4", "witchspring4", "魔女之泉4")),
    _GameRule("魔女之泉", (), ("witchspring", "魔女之泉")),
    _GameRule("最终幻想14", ("ffxiv_dx11.exe", "ffxiv.exe"), ("final fantasy xiv", "ffxiv", "最终幻想14")),
    _GameRule("最终幻想7 重制版", ("ff7remake.exe",), ("ff7remake", "final fantasy vii remake", "最终幻想7")),
    _GameRule("最终幻想7 重生", ("ff7rebirth.exe",), ("ff7rebirth", "final fantasy vii rebirth")),
    _GameRule("最终幻想16", ("ffxvi.exe",), ("final fantasy xvi", "ffxvi", "最终幻想16")),
    _GameRule("最终幻想15", ("ffxv_s.exe", "ffxv.exe"), ("final fantasy xv", "ffxv", "最终幻想15")),
    _GameRule("最终幻想", (), ("final fantasy", "最终幻想")),
    _GameRule("影之刃零", ("phantombladezero-win64-shipping.exe", "phantombladezero.exe"),
              ("phantom blade zero", "phantombladezero", "影之刃零")),
    _GameRule("黑神话：悟空", ("b1-win64-shipping.exe", "blackmythwukong.exe"),
              ("black myth wukong", "b1-win64-shipping", "黑神话")),
    _GameRule("原神", ("genshinimpact.exe",), ("genshin impact", "原神")),
    _GameRule("崩坏：星穹铁道", ("starrail.exe",), ("star rail", "星穹铁道")),
    _GameRule("绝区零", ("zenlesszonezero.exe",), ("zenless zone zero", "绝区零")),
    _GameRule("英雄联盟", ("league of legends.exe",), ("league of legends", "英雄联盟")),
    _GameRule("无畏契约", ("valorant.exe", "valorant-win64-shipping.exe"), ("valorant", "无畏契约")),
    _GameRule("反恐精英2", ("cs2.exe",), ("counter-strike 2", "反恐精英")),
    _GameRule("DOTA2", ("dota2.exe",), ("dota 2", "dota2")),
    _GameRule("永劫无间", ("narakabladepoint.exe", "naraka.exe"), ("naraka", "永劫无间")),
    _GameRule("PUBG", ("tslgame.exe", "pubg.exe"), ("pubg", "绝地求生")),
    _GameRule("Apex 英雄", ("apex_legends.exe", "r5apex.exe"), ("apex legends", "apex英雄")),
    _GameRule("守望先锋", ("overwatch.exe",), ("overwatch", "守望先锋")),
    _GameRule("火箭联盟", ("rocketleague.exe",), ("rocket league", "火箭联盟")),
    _GameRule("我的世界", ("minecraft.windows.exe", "minecraft.exe"), ("minecraft", "我的世界")),
    _GameRule("巫师3", ("witcher3.exe",), ("witcher 3", "巫师3")),
    _GameRule("赛博朋克2077", ("cyberpunk2077.exe",), ("cyberpunk 2077", "赛博朋克2077")),
    _GameRule("GTA5", ("gta5.exe",), ("grand theft auto v", "gta5")),
    _GameRule("荒野大镖客2", ("rdr2.exe",), ("red dead redemption 2", "荒野大镖客2")),
    _GameRule("怪物猎人：荒野", ("monsterhunterwilds.exe",), ("monster hunter wilds", "怪物猎人：荒野")),
    _GameRule("怪物猎人：世界", ("monsterhunterworld.exe",), ("monster hunter world", "怪物猎人：世界")),
    _GameRule("博德之门3", ("bg3.exe", "bg3_dx11.exe"), ("baldur's gate 3", "baldur's gate", "博德之门3")),
    _GameRule("流放之路", ("pathofexile.exe", "pathofexile2.exe", "poe2.exe"), ("path of exile", "流放之路")),
    _GameRule("星际战甲", ("warframe.x64.exe",), ("warframe", "星际战甲")),
    _GameRule("命运2", ("destiny2.exe",), ("destiny 2", "命运2")),
    _GameRule("逃离塔科夫", ("escapefromtarkov.exe", "tarkov.exe"), ("escape from tarkov", "逃离塔科夫")),
    _GameRule("黎明杀机", ("deadbydaylight-win64-shipping.exe",), ("dead by daylight", "黎明杀机")),
    _GameRule("恐鬼症", ("phasmophobia.exe",), ("phasmophobia", "恐鬼症")),
    _GameRule("空洞骑士", ("hollow_knight.exe",), ("hollow knight", "空洞骑士")),
    _GameRule("泰拉瑞亚", ("terraria.exe",), ("terraria", "泰拉瑞亚")),
    _GameRule("星露谷物语", ("stardew valley.exe",), ("stardew valley", "星露谷物语")),
    _GameRule("饥荒联机版", ("dontstarve_steam.exe",), ("dont starve", "饥荒")),
    _GameRule("炉石传说", ("hearthstone.exe",), ("hearthstone", "炉石传说")),
    _GameRule("魔兽世界", ("wow.exe", "wowclassic.exe"), ("world of warcraft", "魔兽世界")),
    _GameRule("彩虹六号：围攻", ("rainbow6.exe", "rainbowsix.exe"), ("rainbow six", "彩虹六号")),
    _GameRule("求生之路2", ("left4dead2.exe",), ("left 4 dead 2", "求生之路")),
    _GameRule("双人成行", ("ittakestwo.exe",), ("it takes two", "双人成行")),
    _GameRule("幻兽帕鲁", ("palworld-win64-shipping.exe",), ("palworld", "幻兽帕鲁")),
)

_GAME_BY_EXE: dict[str, str] = {}
for _rule in _GAME_RULES:
    for _exe in _rule.exes:
        _GAME_BY_EXE.setdefault(_exe.lower(), _rule.name)

# 这些进程即使窗口标题里出现游戏名（如浏览器里的攻略、编辑器里的游戏代码）也绝不判为游戏
_TITLE_EXCLUDE_EXES = {
    "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "arc.exe",
    "360se.exe", "360chrome.exe", "qqbrowser.exe", "explorer.exe", "code.exe",
    "devenv.exe", "pycharm64.exe", "idea64.exe", "webstorm64.exe", "goland64.exe",
    "cursor.exe", "notepad.exe", "notepad++.exe", "sublime_text.exe", "winword.exe",
    "excel.exe", "powerpnt.exe", "wps.exe", "wechat.exe", "weixin.exe", "qq.exe",
    "feishu.exe", "lark.exe", "dingtalk.exe", "teams.exe", "discord.exe", "streamlit.exe",
    "potplayer.exe", "potplayer64.exe", "vlc.exe", "explorer.exe",
}

_GENERIC_GAME_HOSTS = {
    "client-win64-shipping.exe", "game.exe", "client.exe", "b1-win64-shipping.exe",
    "javaw.exe", "java.exe", "unityplayer.exe", "xxxx-win64-shipping.exe",
    "calabiyau-win64-shipping.exe", "phantombladezero-win64-shipping.exe",
}

# exe -> (分类, 行为文案, 应用显示名)
APP_CATEGORIES: dict[str, tuple[str, str, str]] = {
    # 开发编程
    "code.exe": ("开发编程", "编写代码", "VS Code"),
    "code - insiders.exe": ("开发编程", "编写代码", "VS Code Insiders"),
    "cursor.exe": ("开发编程", "编写代码", "Cursor"),
    "trae.exe": ("开发编程", "编写代码", "Trae"),
    "windsurf.exe": ("开发编程", "编写代码", "Windsurf"),
    "devenv.exe": ("开发编程", "编写代码", "Visual Studio"),
    "pycharm64.exe": ("开发编程", "编写代码", "PyCharm"),
    "idea64.exe": ("开发编程", "编写代码", "IntelliJ IDEA"),
    "webstorm64.exe": ("开发编程", "编写代码", "WebStorm"),
    "goland64.exe": ("开发编程", "编写代码", "GoLand"),
    "clion64.exe": ("开发编程", "编写代码", "CLion"),
    "rider64.exe": ("开发编程", "编写代码", "Rider"),
    "androidstudio64.exe": ("开发编程", "编写代码", "Android Studio"),
    "eclipse.exe": ("开发编程", "编写代码", "Eclipse"),
    "windowsterminal.exe": ("开发编程", "终端操作", "Windows Terminal"),
    "wt.exe": ("开发编程", "终端操作", "Windows Terminal"),
    "powershell.exe": ("开发编程", "终端操作", "PowerShell"),
    "pwsh.exe": ("开发编程", "终端操作", "PowerShell"),
    "cmd.exe": ("开发编程", "终端操作", "命令提示符"),
    "git-bash.exe": ("开发编程", "终端操作", "Git Bash"),
    "mintty.exe": ("开发编程", "终端操作", "Git Bash"),
    "postman.exe": ("开发编程", "接口调试", "Postman"),
    "dbeaver.exe": ("开发编程", "数据库操作", "DBeaver"),
    "navicat.exe": ("开发编程", "数据库操作", "Navicat"),
    # 文档办公
    "winword.exe": ("文档办公", "文档编辑", "Word"),
    "wps.exe": ("文档办公", "文档编辑", "WPS"),
    "excel.exe": ("文档办公", "表格处理", "Excel"),
    "et.exe": ("文档办公", "表格处理", "WPS 表格"),
    "powerpnt.exe": ("文档办公", "演示制作", "PowerPoint"),
    "wpp.exe": ("文档办公", "演示制作", "WPS 演示"),
    "notepad.exe": ("文档办公", "文本编辑", "记事本"),
    "notepad++.exe": ("文档办公", "文本编辑", "Notepad++"),
    "sublime_text.exe": ("文档办公", "文本编辑", "Sublime Text"),
    "typora.exe": ("文档办公", "文档编辑", "Typora"),
    "obsidian.exe": ("文档办公", "笔记整理", "Obsidian"),
    "notion.exe": ("文档办公", "笔记整理", "Notion"),
    "onenote.exe": ("文档办公", "笔记整理", "OneNote"),
    "acrobat.exe": ("文档办公", "阅读 PDF", "Acrobat"),
    "acrord32.exe": ("文档办公", "阅读 PDF", "Acrobat Reader"),
    "outlook.exe": ("沟通协作", "邮件处理", "Outlook"),
    # 沟通协作
    "doubao.exe": ("沟通协作", "智能助手", "豆包"),
    "feishu.exe": ("沟通协作", "沟通协作", "飞书"),
    "lark.exe": ("沟通协作", "沟通协作", "Lark"),
    "dingtalk.exe": ("沟通协作", "沟通协作", "钉钉"),
    "wxwork.exe": ("沟通协作", "沟通协作", "企业微信"),
    "wemeetapp.exe": ("沟通协作", "视频会议", "腾讯会议"),
    "wechat.exe": ("沟通协作", "沟通协作", "微信"),
    "weixin.exe": ("沟通协作", "沟通协作", "微信"),
    "qq.exe": ("沟通协作", "沟通协作", "QQ"),
    "slack.exe": ("沟通协作", "沟通协作", "Slack"),
    "teams.exe": ("沟通协作", "沟通协作", "Teams"),
    "telegram.exe": ("沟通协作", "沟通协作", "Telegram"),
    # 网页浏览
    "chrome.exe": ("网页浏览", "浏览网页", "Chrome"),
    "msedge.exe": ("网页浏览", "浏览网页", "Edge"),
    "firefox.exe": ("网页浏览", "浏览网页", "Firefox"),
    "brave.exe": ("网页浏览", "浏览网页", "Brave"),
    "opera.exe": ("网页浏览", "浏览网页", "Opera"),
    "arc.exe": ("网页浏览", "浏览网页", "Arc"),
    "360se.exe": ("网页浏览", "浏览网页", "360 浏览器"),
    "360chrome.exe": ("网页浏览", "浏览网页", "360 极速浏览器"),
    "qqbrowser.exe": ("网页浏览", "浏览网页", "QQ 浏览器"),
    # 设计创作
    "photoshop.exe": ("设计创作", "设计创作", "Photoshop"),
    "illustrator.exe": ("设计创作", "设计创作", "Illustrator"),
    "figma.exe": ("设计创作", "设计创作", "Figma"),
    "blender.exe": ("设计创作", "3D 建模", "Blender"),
    "obs64.exe": ("设计创作", "录制/直播", "OBS Studio"),
    "obs32.exe": ("设计创作", "录制/直播", "OBS Studio"),
    "premiere.exe": ("设计创作", "视频剪辑", "Premiere Pro"),
    "afterfx.exe": ("设计创作", "视频特效", "After Effects"),
    "jianyingpro.exe": ("设计创作", "视频剪辑", "剪映专业版"),
    # 系统操作 / 其他
    "explorer.exe": ("系统操作", "文件管理", "文件资源管理器"),
    "taskmgr.exe": ("系统操作", "系统管理", "任务管理器"),
    "steam.exe": ("游戏平台", "游戏平台", "Steam"),
    "steamwebhelper.exe": ("游戏平台", "游戏平台", "Steam"),
    "epicgameslauncher.exe": ("游戏平台", "游戏平台", "Epic Games"),
    "wegame.exe": ("游戏平台", "游戏平台", "WeGame"),
    "battle.net.exe": ("游戏平台", "游戏平台", "战网"),
    "riotclientux.exe": ("游戏平台", "游戏平台", "Riot Client"),
    "galaxyclient.exe": ("游戏平台", "游戏平台", "GOG Galaxy"),
    "ubisoftconnect.exe": ("游戏平台", "游戏平台", "Ubisoft Connect"),
    "eaapp.exe": ("游戏平台", "游戏平台", "EA App"),
    # 影音娱乐
    "potplayer.exe": ("影音娱乐", "影音播放", "PotPlayer"),
    "potplayer64.exe": ("影音娱乐", "影音播放", "PotPlayer"),
    "vlc.exe": ("影音娱乐", "影音播放", "VLC"),
    "cloudmusic.exe": ("影音娱乐", "听音乐", "网易云音乐"),
    "qqmusic.exe": ("影音娱乐", "听音乐", "QQ 音乐"),
    "spotify.exe": ("影音娱乐", "听音乐", "Spotify"),
    "bilibili.exe": ("影音娱乐", "影音娱乐", "哔哩哔哩"),
    "youku.exe": ("影音娱乐", "影音播放", "优酷"),
    "iqiyi.exe": ("影音娱乐", "影音播放", "爱奇艺"),
}


def classify_app(exe: str, title: str = "") -> tuple[str, str, str]:
    """返回 (分类, 行为文案, 应用显示名)。"""
    key = (exe or "").strip().lower()
    hit = APP_CATEGORIES.get(key)
    if hit is not None:
        return hit
    if key:
        label = os.path.splitext(key)[0]
        return "其他", "使用应用", label
    if title:
        return "其他", "使用应用", title[:24]
    return "其他", "无前台应用", "桌面/锁屏"


class SteamLibrary:
    """读取本机 Steam libraryfolders.vdf / appmanifest 的游戏名称目录（带缓存）。"""

    def __init__(self, steam_roots: list[str | Path] | None = None, ttl: float = 300.0) -> None:
        self._explicit_roots = [Path(p) for p in (steam_roots or [])]
        self._ttl = float(ttl)
        self._apps: dict[str, str] = {}
        self._loaded_at = -1e18

    def _find_roots(self) -> list[Path]:
        roots = [p for p in self._explicit_roots if p and p.exists()]
        if roots:
            return roots
        if os.name != "nt":
            return []
        candidates: list[Path] = []
        try:
            import winreg
            for hive, sub, value in (
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
            ):
                try:
                    with winreg.OpenKey(hive, sub) as key:
                        val, _ = winreg.QueryValueEx(key, value)
                        if val:
                            candidates.append(Path(str(val)))
                except OSError:
                    continue
        except Exception:
            pass
        for p in candidates:
            if p.exists() and p not in roots:
                roots.append(p)
        return roots

    def _refresh(self) -> None:
        now = time.monotonic()
        if self._loaded_at > 0 and now - self._loaded_at < self._ttl:
            return
        self._loaded_at = now
        self._explicit_roots = [p for p in self._explicit_roots if p and p.exists()] if self._explicit_roots else []
        apps: dict[str, str] = {}
        pair_re = re.compile(r'"([^"]+)"\s+"([^"]*)"')
        for root in self._find_roots():
            libs = [root]
            vdf = root / "steamapps" / "libraryfolders.vdf"
            try:
                text = vdf.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                text = ""
            for key, value in pair_re.findall(text):
                if key.lower() == "path" and value:
                    p = Path(value.replace("\\\\", "\\"))
                    if p not in libs:
                        libs.append(p)
            for lib in libs:
                steamapps = lib / "steamapps"
                try:
                    acfs = list(steamapps.glob("appmanifest_*.acf"))
                except OSError:
                    continue
                for acf in acfs:
                    try:
                        body = acf.read_text(encoding="utf-8", errors="ignore")
                    except OSError:
                        continue
                    name = installdir = ""
                    for key, value in pair_re.findall(body):
                        k = key.lower()
                        if k == "name" and not name:
                            name = value.strip()
                        elif k == "installdir" and not installdir:
                            installdir = value.strip()
                    if name and installdir:
                        apps.setdefault(installdir.lower(), name)
        self._apps = apps

    def match(self, exe_path: str) -> str:
        if not exe_path:
            return ""
        normalized = exe_path.replace("/", "\\").lower()
        marker = "\\steamapps\\common\\"
        if marker not in normalized:
            return ""
        tail = normalized.split(marker, 1)[1]
        folder = tail.split("\\", 1)[0].strip()
        if not folder:
            return ""
        try:
            self._refresh()
        except Exception:
            return ""
        # 有些 manifest 的 installdir 与目录大小写/空格略有差异，这里再做一次包含匹配
        hit = self._apps.get(folder)
        if hit:
            return hit
        for installdir, name in self._apps.items():
            if installdir and (installdir in folder or folder in installdir):
                return name
        return ""


_DEFAULT_LIBRARY: SteamLibrary | None = None


def get_steam_library() -> SteamLibrary:
    global _DEFAULT_LIBRARY
    if _DEFAULT_LIBRARY is None:
        _DEFAULT_LIBRARY = SteamLibrary()
    return _DEFAULT_LIBRARY


def identify_game(fg: ForegroundInfo, library: SteamLibrary | None = None) -> str:
    """根据前台窗口识别游戏名；无法识别返回空字符串。"""
    exe = (fg.exe or "").strip().lower()
    path = (fg.exe_path or "").replace("/", "\\").lower()
    title = (fg.title or "").strip().lower()
    if exe:
        direct = _GAME_BY_EXE.get(exe)
        if direct:
            return direct
    allow_title = (not exe) or (exe in _GENERIC_GAME_HOSTS)
    for rule in _GAME_RULES:
        for kw in rule.keywords:
            k = kw.lower()
            if "\\" in k or "/" in k:
                if path and (k.replace("/", "\\") in path):
                    return rule.name
                continue
            if path and k in path:
                # 仅当关键词足够具体（避免通用目录误判），且不在浏览器/编辑器进程里
                if exe not in _TITLE_EXCLUDE_EXES:
                    return rule.name
            if k in title and (allow_title or exe not in _TITLE_EXCLUDE_EXES) and (not exe or exe not in _TITLE_EXCLUDE_EXES):
                return rule.name
    lib = library if library is not None else get_steam_library()
    try:
        hit = lib.match(fg.exe_path)
    except Exception:
        hit = ""
    return hit or ""


# ======================================================================
# 识别器与快照
# ======================================================================
def _unit_active(unit: dict | None, key: str) -> float:
    """读取每日单位里保存的有效键鼠操作时长（秒），缺失/损坏一律按 0 处理。"""
    try:
        return max(0.0, float((unit or {}).get(key) or 0.0))
    except (TypeError, ValueError):
        return 0.0


@dataclass(frozen=True)
class ActivitySnapshot:
    state: str = STATE_OTHER
    state_label: str = "等待采样"
    detail: str = "正在等待第一次采样…"
    app_name: str = ""
    exe: str = ""
    exe_path: str = ""
    title: str = ""
    game_name: str = ""
    category: str = ""
    activity_label: str = ""
    idle_seconds: float = 0.0
    session_seconds: float = 0.0
    key_total: int = 0
    mouse_total: int = 0
    key_recent: int = 0
    mouse_recent: int = 0
    started_at: float = 0.0
    updated_at: float = 0.0
    history: tuple[dict, ...] = ()
    totals: dict = field(default_factory=dict)
    # 今日累计：已操作时间（游戏+工作+其他活动）与无操作时间（未操作状态累计）
    active_seconds: float = 0.0
    idle_total_seconds: float = 0.0
    # 今日有效键鼠操作时长（按键 / 鼠标有动作的采样区间累计，从每日更新起算，跨断连持续）
    key_active_seconds: float = 0.0
    mouse_active_seconds: float = 0.0
    idle_threshold: float = 60.0
    paused: bool = False
    available: bool = False
    # 每天一个识别单位的完整时间线（开始识别时间、结束本次识别时间、活动段与无数据未采样缺口）
    day_key: str = ""
    day_started_at: float = 0.0
    day_ended_at: float = 0.0
    day_segments: tuple[dict, ...] = ()
    rollover_min: int = 0

    def summary_text(self) -> str:
        if self.paused:
            return "已关闭"
        if not self.available:
            return "识别中…"
        if self.state == STATE_GAME and self.game_name:
            return f"正在玩《{self.game_name}》"
        if self.state == STATE_WORK:
            return f"工作中 · {self.activity_label or self.app_name or '使用电脑'}"
        if self.state == STATE_IDLE:
            return f"未操作 · {fmt_duration_short(self.idle_seconds)}"
        label = self.activity_label or self.app_name or "使用电脑"
        return f"其他活动 · {label}"


class ActivityDetector:
    """活动识别核心：当前活动、每日时间线（开始/结束识别、未采样缺口）与持久化。"""

    def __init__(self, probe=None, library: SteamLibrary | None = None,
                 timeline_path: str | Path | None = None) -> None:
        self.probe = probe if probe is not None else create_probe()
        self.library = library if library is not None else get_steam_library()
        self._timeline_path = Path(timeline_path) if timeline_path else None
        self._lock = threading.RLock()
        self._last_poll_wall = -1e18
        self._last_wall: float | None = None
        self._baseline_ready = False
        self._prev_key_total = 0
        self._prev_mouse_total = 0
        self._key_active_total = 0.0
        self._mouse_active_total = 0.0
        self._day_key_active_s = 0.0
        self._day_mouse_active_s = 0.0
        self._samples: deque[tuple[float, int, int]] = deque(maxlen=80)
        self._totals: dict[str, float] = self._zero_totals()
        self._totals_day = ""
        self._current: dict | None = None
        self._current_day = ""
        self._history: list[dict] = []
        self._paused = False
        self._last_real_fg: ForegroundInfo | None = None   # 最近一次「非本体」前台窗口
        self._days: dict[str, dict] = {}
        self._day_key = ""
        self._rollover_min = 0
        self._pending_gap_from: float | None = None
        self._gap_from_pause: float | None = None
        self._last_save_real = 0.0
        self._load_timeline()
        self._snapshot = ActivitySnapshot(totals=dict(self._totals))

    # ------------------------------------------------------------------
    # 每日单位 / 持久化
    # ------------------------------------------------------------------
    @staticmethod
    def _zero_totals() -> dict[str, float]:
        return {STATE_GAME: 0.0, STATE_WORK: 0.0, STATE_OTHER: 0.0, STATE_IDLE: 0.0}

    @staticmethod
    def _clean_segment(raw: dict, *, line_now: float | None = None) -> dict | None:
        if not isinstance(raw, dict):
            return None
        try:
            start = float(raw.get("start") or 0.0)
            end = float(raw.get("end") or start)
        except (TypeError, ValueError):
            return None
        if line_now is not None:
            end = max(start, line_now)
        if start <= 0.0 or end < start:
            return None
        state = str(raw.get("state") or STATE_OTHER)
        if state == STATE_PAUSED or state not in STATE_LABELS:
            state = STATE_OTHER if state == STATE_PAUSED else state
            if state not in STATE_LABELS:
                state = STATE_OTHER
        label = STATE_LABELS.get(state, str(raw.get("state_label") or ""))
        if state not in (STATE_EMPTY, STATE_PAUSED) and raw.get("state_label"):
            label = str(raw.get("state_label") or label)
        seg = {
            "state": state,
            "state_label": label,
            "detail": str(raw.get("detail") or ("无数据未采样" if state == STATE_EMPTY else "")),
            "app_name": str(raw.get("app_name") or ""),
            "exe": str(raw.get("exe") or ""),
            # 隐私：时间线不持久化窗口标题与完整 exe 路径（可能暴露文档/视频文件名），
            # 旧版本已写入的字段在读取时同样丢弃。
            "exe_path": "",
            "title": "",
            "game_name": str(raw.get("game_name") or ""),
            "activity_label": str(raw.get("activity_label") or ""),
            "category": str(raw.get("category") or ""),
            "start": start,
            "end": max(start, end),
            "seconds": max(0.0, end - start),
        }
        if raw.get("current"):
            seg["current"] = True
        return seg

    def _load_timeline(self) -> None:
        self._days = {}
        if self._timeline_path is None:
            return
        try:
            raw = json.loads(self._timeline_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            self._backup_corrupt_timeline()
            return
        days = raw.get("days") if isinstance(raw, dict) else None
        if not isinstance(days, dict):
            self._backup_corrupt_timeline()
            return
        for key, raw_unit in days.items():
            if not isinstance(raw_unit, dict):
                continue
            try:
                day = str(raw_unit.get("day") or key).strip()
                if not day:
                    continue
                raw_segments = raw_unit.get("segments")
                if not isinstance(raw_segments, list):
                    # segments 不是列表（手工改坏/被截断）→ 丢弃该天记录，不让整份时间线崩掉
                    continue
                segs: list[dict] = []
                for item in raw_segments:
                    seg = self._clean_segment(item)
                    if seg is not None:
                        segs.append(seg)
                segs.sort(key=lambda s: (float(s["start"]), float(s["end"])))
                try:
                    started = float(raw_unit.get("started_at") or 0.0)
                    ended = float(raw_unit.get("ended_at") or 0.0)
                except (TypeError, ValueError):
                    started = ended = 0.0
                if segs and started <= 0.0:
                    started = float(segs[0]["start"])
                if segs and ended <= 0.0:
                    ended = float(segs[-1]["end"])
                totals = self._zero_totals()
                raw_totals = raw_unit.get("totals")
                if isinstance(raw_totals, dict):
                    for k in totals:
                        try:
                            totals[k] = max(0.0, float(raw_totals.get(k) or 0.0))
                        except (TypeError, ValueError):
                            pass
                if not any(totals.values()) and segs:
                    for seg in segs:
                        if seg["state"] in totals:
                            totals[seg["state"]] += float(seg.get("seconds") or 0.0)
                self._days[day] = {
                    "day": day,
                    "started_at": max(0.0, started),
                    "ended_at": max(0.0, ended),
                    "segments": segs,
                    "totals": totals,
                    "key_active_seconds": _unit_active(raw_unit, "key_active_seconds"),
                    "mouse_active_seconds": _unit_active(raw_unit, "mouse_active_seconds"),
                }
            except Exception:
                # 单天记录结构异常只跳过这一天，不影响其它历史
                continue
        self._prune_days_locked()

    def _backup_corrupt_timeline(self) -> None:
        if self._timeline_path is None:
            return
        try:
            if not self._timeline_path.is_file():
                return
            bak = self._timeline_path.with_suffix(self._timeline_path.suffix + ".corrupt")
            if not bak.exists():
                shutil.copyfile(self._timeline_path, bak)
        except OSError:
            pass

    def _prune_days_locked(self) -> None:
        if len(self._days) > 14:
            for key in sorted(self._days)[:-14]:
                self._days.pop(key, None)

    def _ensure_unit_locked(self, day: str) -> dict:
        unit = self._days.get(day)
        if unit is None:
            unit = {
                "day": day,
                "started_at": 0.0,
                "ended_at": 0.0,
                "segments": [],
                "totals": self._zero_totals(),
                "key_active_seconds": 0.0,
                "mouse_active_seconds": 0.0,
            }
            self._days[day] = unit
            self._prune_days_locked()
            return unit
        unit.setdefault("day", day)
        unit.setdefault("started_at", 0.0)
        unit.setdefault("ended_at", 0.0)
        unit.setdefault("segments", [])
        totals = self._zero_totals()
        raw_totals = unit.get("totals")
        if isinstance(raw_totals, dict):
            for k in totals:
                try:
                    totals[k] = max(0.0, float(raw_totals.get(k) or 0.0))
                except (TypeError, ValueError):
                    pass
        unit["totals"] = totals
        unit["key_active_seconds"] = _unit_active(unit, "key_active_seconds")
        unit["mouse_active_seconds"] = _unit_active(unit, "mouse_active_seconds")
        return unit

    def _unit_totals_locked(self, unit: dict | None) -> dict[str, float]:
        totals = self._zero_totals()
        if isinstance(unit, dict):
            raw = unit.get("totals")
            if isinstance(raw, dict):
                for k in totals:
                    try:
                        totals[k] = max(0.0, float(raw.get(k) or 0.0))
                    except (TypeError, ValueError):
                        pass
        return totals

    def _rounded_totals_locked(self) -> dict[str, float]:
        return {k: round(float(v), 1) for k, v in self._totals.items()}

    def _active_seconds_locked(self) -> float:
        """今日已操作时间：游戏 + 工作 + 其他活动（不含未操作与未采样）累计。"""
        t = self._totals
        return round(float(t.get(STATE_GAME, 0.0)) + float(t.get(STATE_WORK, 0.0))
                     + float(t.get(STATE_OTHER, 0.0)), 1)

    def _idle_total_seconds_locked(self) -> float:
        return round(float(self._totals.get(STATE_IDLE, 0.0)), 1)

    def _save_locked(self, *, force: bool = False) -> None:
        if self._timeline_path is None:
            return
        real_now = time.time()
        if not force and real_now - self._last_save_real < 5.0:
            return
        try:
            days_payload: dict[str, dict] = {}
            for key, unit in self._days.items():
                days_payload[key] = {
                    "day": key,
                    "started_at": float(unit.get("started_at") or 0.0),
                    "ended_at": float(unit.get("ended_at") or 0.0),
                    "segments": [{k: v for k, v in seg.items() if k not in ("current", "title", "exe_path")}
                                 for seg in (unit.get("segments") or [])],
                    "totals": {k: round(float(v), 2) for k, v in
                               self._unit_totals_locked(unit).items()},
                    "key_active_seconds": round(_unit_active(unit, "key_active_seconds"), 2),
                    "mouse_active_seconds": round(_unit_active(unit, "mouse_active_seconds"), 2),
                }
            if self._day_key and self._current is not None:
                cur_seg = self._segment_from_current_locked()
                if cur_seg is not None:
                    unit_payload = days_payload.setdefault(self._day_key, {
                        "day": self._day_key,
                        "started_at": float(self._current.get("start") or 0.0),
                        "ended_at": float(cur_seg.get("end") or 0.0),
                        "segments": [],
                        "totals": {k: round(float(v), 2) for k, v in self._totals.items()},
                        "key_active_seconds": round(self._day_key_active_s, 2),
                        "mouse_active_seconds": round(self._day_mouse_active_s, 2),
                    })
                    unit_payload["segments"].append(
                        {k: v for k, v in cur_seg.items() if k not in ("current", "title", "exe_path")}
                    )
                    unit_payload["ended_at"] = max(float(unit_payload.get("ended_at") or 0.0),
                                                   float(cur_seg.get("end") or 0.0))
                    if float(unit_payload.get("started_at") or 0.0) <= 0.0:
                        unit_payload["started_at"] = float(cur_seg.get("start") or 0.0)
            payload = {"version": 1, "saved_at": real_now, "days": days_payload}
            self._timeline_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._timeline_path.with_suffix(self._timeline_path.suffix + ".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self._timeline_path)
            self._last_save_real = real_now
        except OSError:
            pass

    def _segment_from_current_locked(self) -> dict | None:
        cur = self._current
        if cur is None:
            return None
        start = float(cur.get("start") or 0.0)
        end = max(start, float(cur.get("end") or start))
        seg = {k: v for k, v in cur.items() if k not in ("key", "current")}
        seg["start"] = start
        seg["end"] = end
        seg["seconds"] = max(0.0, end - start)
        return seg

    def _append_segment_locked(self, day: str, seg: dict) -> None:
        unit = self._ensure_unit_locked(day)
        clean = dict(seg)
        clean.pop("key", None)
        clean.pop("current", None)
        segs: list[dict] = unit["segments"]
        state = str(clean.get("state") or STATE_OTHER)
        if state == STATE_EMPTY and segs and segs[-1].get("state") == STATE_EMPTY:
            prev = segs[-1]
            if abs(float(clean.get("start") or 0.0) - float(prev.get("end") or 0.0)) <= 2.0:
                prev["end"] = max(float(prev.get("end") or 0.0), float(clean.get("end") or 0.0))
                prev["seconds"] = max(0.0, float(prev["end"]) - float(prev.get("start") or 0.0))
                unit["ended_at"] = max(float(unit.get("ended_at") or 0.0), float(prev["end"]))
                return
        segs.append(clean)
        if len(segs) > 600:
            del segs[:-600]
        if state != STATE_EMPTY:
            start = float(clean.get("start") or 0.0)
            if float(unit.get("started_at") or 0.0) <= 0.0 or (start > 0.0 and start < float(unit["started_at"])):
                unit["started_at"] = start
        unit["ended_at"] = max(float(unit.get("ended_at") or 0.0), float(clean.get("end") or 0.0))

    def _day_view_locked(self, now: float | None = None) -> tuple[list[dict], float, float]:
        if not self._day_key:
            return [], 0.0, 0.0
        unit = self._ensure_unit_locked(self._day_key)
        segs = [dict(s) for s in (unit.get("segments") or [])]
        if self._current is not None:
            cur_seg = self._segment_from_current_locked()
            if cur_seg is not None:
                cur_seg["current"] = True
                segs.append(cur_seg)
        started = float(unit.get("started_at") or 0.0)
        ended = float(unit.get("ended_at") or 0.0)
        if not segs:
            started = ended = 0.0
        else:
            if started <= 0.0:
                started = min(float(s.get("start") or 0.0) for s in segs)
            if ended <= 0.0:
                ended = max(float(s.get("end") or 0.0) for s in segs)
        return segs, started, ended

    # ------------------------------------------------------------------
    def _sync_day_locked(self, now: float, rollover_min: int, *, paused_now: bool = False) -> None:
        day_key, day_start, _day_end = unit_bounds(now, rollover_min)
        self._rollover_min = int(rollover_min)
        if not self._day_key:
            existing = self._days.get(day_key)
            had_segments = bool(existing and (existing.get("segments") or []))
            unit = self._ensure_unit_locked(day_key)
            self._day_key = day_key
            self._totals_day = day_key
            self._totals = self._unit_totals_locked(unit)
            self._day_key_active_s = _unit_active(unit, "key_active_seconds")
            self._day_mouse_active_s = _unit_active(unit, "mouse_active_seconds")
            if had_segments:
                end = float(unit.get("ended_at") or 0.0)
                if end <= 0.0:
                    end = max((float(s.get("end") or 0.0) for s in unit.get("segments") or []),
                              default=0.0)
                if end > 0.0:
                    self._pending_gap_from = end
            self._last_wall = None
            return
        if day_key == self._day_key:
            return

        # 换日：把前一天的当前段截到日切点；若识别持续运行则在新一天从日切点继续
        old_key = self._day_key
        old_unit = self._ensure_unit_locked(old_key)
        boundary = day_start
        carry: dict | None = None
        had_current = self._current is not None
        was_paused = self._paused
        cur_start = boundary
        cur_last_end = boundary
        if self._current is not None:
            carry = dict(self._current)
            cur_start = float(carry.get("start") or boundary)
            cur_last_end = max(cur_start, float(carry.get("end") or cur_start))
            # 正常跨日把当前段截到日切点；若用户把更新时间往回调导致日 key 回退，则保留原段到最后采样点
            cut = boundary if boundary >= cur_start else cur_last_end
            self._close_current_locked(end_ts=cut, target_day=old_key)
        if had_current and not was_paused:
            if float(old_unit.get("started_at") or 0.0) > 0.0:
                stop = boundary if boundary >= cur_start else cur_last_end
                old_unit["ended_at"] = max(float(old_unit.get("ended_at") or 0.0), stop)

        new_unit = self._ensure_unit_locked(day_key)
        self._day_key = day_key
        self._totals_day = day_key
        self._totals = self._unit_totals_locked(new_unit)
        self._day_key_active_s = _unit_active(new_unit, "key_active_seconds")
        self._day_mouse_active_s = _unit_active(new_unit, "mouse_active_seconds")
        self._pending_gap_from = None
        self._gap_from_pause = None
        if carry is not None and not paused_now and not was_paused and boundary >= cur_start:
            nc = dict(carry)
            nc["start"] = boundary
            nc["end"] = boundary
            nc["seconds"] = 0.0
            self._current = nc
            self._current_day = day_key
            if float(new_unit.get("started_at") or 0.0) <= 0.0:
                new_unit["started_at"] = boundary
            new_unit["ended_at"] = max(float(new_unit.get("ended_at") or 0.0), boundary)
        else:
            self._current = None
            self._current_day = ""
        self._save_locked(force=True)

    def _add_gap_locked(self, start: float, end: float, day: str | None = None) -> None:
        start = float(start)
        end = float(end)
        day = day or self._day_key
        if not day or end <= start:
            return
        unit = self._ensure_unit_locked(day)
        if float(unit.get("started_at") or 0.0) <= 0.0:
            return
        # 缺口必须落在最近一次已记录时间之后，避免和上一段重叠
        floor_ts = float(unit.get("ended_at") or 0.0)
        for seg in unit.get("segments") or []:
            floor_ts = max(floor_ts, float(seg.get("end") or 0.0))
        start = max(start, floor_ts)
        if end - start < _MIN_GAP_SECONDS:
            return
        seg = {
            "state": STATE_EMPTY,
            "state_label": STATE_LABELS[STATE_EMPTY],
            "detail": _EMPTY_DETAIL,
            "app_name": "", "exe": "", "exe_path": "", "title": "",
            "game_name": "", "activity_label": "", "category": "",
            "start": start, "end": end, "seconds": end - start,
        }
        self._append_segment_locked(day, seg)
        unit["ended_at"] = max(float(unit.get("ended_at") or 0.0), end)

    # ------------------------------------------------------------------
    def poll(self, now: float | None = None, *, idle_threshold: float = 60.0,
             paused: bool = False, min_interval: float = 0.15, force: bool = False,
             rollover_min: int = 0) -> ActivitySnapshot:
        now = float(time.time() if now is None else now)
        idle_threshold = max(1.0, float(idle_threshold or 60.0))
        rm = max(0, min(360, int(rollover_min or 0)))
        with self._lock:
            self._sync_day_locked(now, rm, paused_now=bool(paused))
            if paused:
                if not self._paused:
                    had_current = self._current is not None
                    self._close_current_locked()
                    unit = self._ensure_unit_locked(self._day_key)
                    if had_current:
                        if float(unit.get("started_at") or 0.0) > 0.0:
                            unit["ended_at"] = max(float(unit.get("ended_at") or 0.0), now)
                            self._gap_from_pause = float(unit["ended_at"])
                            if self._pending_gap_from is None:
                                self._pending_gap_from = self._gap_from_pause
                    elif float(unit.get("started_at") or 0.0) > 0.0 and float(unit.get("ended_at") or 0.0) > 0.0:
                        if self._gap_from_pause is None:
                            self._gap_from_pause = float(unit["ended_at"])
                        if self._pending_gap_from is None:
                            self._pending_gap_from = self._gap_from_pause
                    self._paused = True
                    self._baseline_ready = False
                    self._last_wall = None
                    self._save_locked(force=True)
                segs, started, ended = self._day_view_locked(now)
                self._snapshot = replace(
                    self._snapshot, paused=True, state=STATE_PAUSED, state_label=STATE_LABELS[STATE_PAUSED],
                    detail="动态识别已关闭，可在本窗口或功能设置里重新启用",
                    idle_threshold=idle_threshold, updated_at=now,
                    history=tuple(reversed(self._history[-24:])),
                    totals=self._rounded_totals_locked(),
                    active_seconds=self._active_seconds_locked(),
                    idle_total_seconds=self._idle_total_seconds_locked(),
                    key_active_seconds=self._day_key_active_s,
                    mouse_active_seconds=self._day_mouse_active_s,
                    day_key=self._day_key, day_started_at=started, day_ended_at=ended,
                    day_segments=tuple(segs), rollover_min=rm, session_seconds=0.0,
                )
                return self._snapshot
            if not force and not self._paused and now - self._last_poll_wall < min_interval:
                return self._snapshot
            if self._paused:
                self._paused = False
                self._baseline_ready = False
                self._last_wall = None
            try:
                fg, inp = self.probe.read()
            except Exception:
                fg, inp = ForegroundInfo(), InputInfo()
            key_total = max(0, int(inp.key_total))
            mouse_total = max(0, int(inp.mouse_total))
            if not self._baseline_ready or key_total < self._prev_key_total or mouse_total < self._prev_mouse_total:
                # 探针重启 / 计数回退：重置基线，本次不做增量，避免把整段累计误计为一次操作
                key_delta = 0
                mouse_delta = 0
                self._prev_key_total = key_total
                self._prev_mouse_total = mouse_total
                self._baseline_ready = True
                self._samples.clear()
            else:
                key_delta = max(0, key_total - self._prev_key_total)
                mouse_delta = max(0, mouse_total - self._prev_mouse_total)
            self._samples.append((now, key_total, mouse_total))
            while len(self._samples) > 2 and self._samples[0][0] < now - 10.0:
                self._samples.popleft()
            ref_key, ref_mouse = self._samples[0][1], self._samples[0][2]
            key_recent = max(0, key_total - ref_key)
            mouse_recent = max(0, mouse_total - ref_mouse)
            self._prev_key_total = key_total
            self._prev_mouse_total = mouse_total

            idle = max(0.0, float(inp.idle_seconds or 0.0))
            # 前台是本程序自己的窗口时不当作活动切换：沿用上一次真实前台窗口
            if is_own_foreground(fg):
                if self._last_real_fg is None:
                    segs, started, ended = self._day_view_locked(now)
                    snap = replace(
                        self._snapshot, paused=False, state=STATE_OTHER, state_label="等待采样",
                        detail="PulseHUD 在前台 · 切换到其他应用后开始识别",
                        app_name="", exe="", exe_path="", title="", game_name="", category="",
                        activity_label="", idle_seconds=idle,
                        key_total=key_total, mouse_total=mouse_total,
                        key_recent=key_recent, mouse_recent=mouse_recent,
                        key_active_seconds=self._day_key_active_s,
                        mouse_active_seconds=self._day_mouse_active_s,
                        updated_at=now, idle_threshold=idle_threshold, available=False,
                        history=tuple(reversed(self._history[-24:])),
                        totals=self._rounded_totals_locked(),
                        active_seconds=self._active_seconds_locked(),
                        idle_total_seconds=self._idle_total_seconds_locked(),
                        day_key=self._day_key, day_started_at=started, day_ended_at=ended,
                        day_segments=tuple(segs), rollover_min=rm,
                    )
                    self._snapshot = snap
                    self._last_poll_wall = now
                    self._last_wall = now
                    return snap
                fg = self._last_real_fg
            else:
                self._last_real_fg = fg
            game = identify_game(fg, self.library)
            category, activity_label, app_name = classify_app(fg.exe, fg.title)

            if game:
                app_name = game
                category = "游戏"
            if idle >= idle_threshold:
                state = STATE_IDLE
                detail = f"连续 {fmt_duration_short(idle)}未操作"
                if game:
                    detail += f" · 前台游戏《{game}》"
                activity_label = "无操作"
            elif game:
                state = STATE_GAME
                detail = f"正在玩《{game}》"
                activity_label = "玩游戏"
            elif category in WORK_CATEGORIES:
                state = STATE_WORK
                detail = f"{activity_label} · {app_name}"
            else:
                state = STATE_OTHER
                detail = f"{activity_label or '使用应用'} · {app_name}"

            # 从暂停/关闭/上次退出中恢复识别：在真正采样到活动前补上「无数据未采样」缺口
            if self._current is None:
                gap_start = self._pending_gap_from if self._pending_gap_from is not None else self._gap_from_pause
                if gap_start is not None:
                    self._pending_gap_from = None
                    self._gap_from_pause = None
                    gap_key, _gap_day_start, _gap_day_end = unit_bounds(float(gap_start), rm)
                    if gap_key == self._day_key and now - float(gap_start) >= _MIN_GAP_SECONDS:
                        self._add_gap_locked(float(gap_start), now, day=self._day_key)

            unit = self._ensure_unit_locked(self._day_key)
            _, day_start, _ = unit_bounds(now, rm)
            dt = 0.0 if self._last_wall is None else max(0.0, min(3.0, now - self._last_wall))
            self._totals[state] = self._totals.get(state, 0.0) + dt
            unit["totals"] = {k: round(float(v), 2) for k, v in self._totals.items()}
            # 今日有效键鼠操作时长：只有本采样区间确有按键/鼠标动作才累计 dt；
            # 从每日更新起按天累计（跨蓝牙断连持续），另维护一份「程序启动以来累计」供会话增量计算
            if key_delta > 0:
                self._key_active_total += dt
                self._day_key_active_s += dt
            if mouse_delta > 0:
                self._mouse_active_total += dt
                self._day_mouse_active_s += dt
            unit["key_active_seconds"] = round(self._day_key_active_s, 2)
            unit["mouse_active_seconds"] = round(self._day_mouse_active_s, 2)

            seg_key = (state, game or fg.exe or app_name, activity_label if state != STATE_IDLE else "idle")
            cur = self._current
            changed = False
            if cur is None or cur.get("key") != seg_key:
                self._close_current_locked()
                start = now - idle if state == STATE_IDLE else now
                start = max(start, day_start)
                if state == STATE_IDLE:
                    floor_ts = float(unit.get("started_at") or 0.0)
                    for old_seg in unit.get("segments") or []:
                        floor_ts = max(floor_ts, float(old_seg.get("end") or 0.0))
                    start = max(start, floor_ts)
                start = min(start, now)
                cur = {
                    "key": seg_key, "state": state, "state_label": STATE_LABELS[state],
                    "detail": detail, "app_name": app_name, "exe": fg.exe,
                    "exe_path": fg.exe_path, "category": category,
                    "title": fg.title, "game_name": game, "activity_label": activity_label,
                    "start": start, "end": now, "seconds": 0.0,
                }
                self._current = cur
                self._current_day = self._day_key
                if float(unit.get("started_at") or 0.0) <= 0.0:
                    unit["started_at"] = start
                unit["ended_at"] = max(float(unit.get("ended_at") or 0.0), now)
                changed = True
            else:
                cur.update({
                    "detail": detail, "app_name": app_name, "exe": fg.exe,
                    "exe_path": fg.exe_path, "category": category,
                    "title": fg.title, "game_name": game, "activity_label": activity_label,
                })
                cur["end"] = now
                if float(unit.get("started_at") or 0.0) <= 0.0:
                    unit["started_at"] = float(cur.get("start") or now)
                unit["ended_at"] = max(float(unit.get("ended_at") or 0.0), now)
            seg_start = float(cur.get("start") or now)
            cur["end"] = max(now, seg_start)
            cur["seconds"] = max(0.0, cur["end"] - seg_start)
            session_seconds = cur["seconds"]

            segs, started, ended = self._day_view_locked(now)
            snapshot = ActivitySnapshot(
                state=state, state_label=STATE_LABELS[state], detail=detail,
                app_name=app_name, exe=fg.exe, exe_path=fg.exe_path, title=fg.title,
                game_name=game, category=category, activity_label=activity_label,
                idle_seconds=idle, session_seconds=session_seconds,
                key_total=key_total, mouse_total=mouse_total,
                key_recent=key_recent, mouse_recent=mouse_recent,
                key_active_seconds=self._day_key_active_s,
                mouse_active_seconds=self._day_mouse_active_s,
                started_at=seg_start, updated_at=now,
                history=tuple(reversed(self._history[-24:])),
                totals=self._rounded_totals_locked(),
                active_seconds=self._active_seconds_locked(),
                idle_total_seconds=self._idle_total_seconds_locked(),
                idle_threshold=idle_threshold, paused=False, available=True,
                day_key=self._day_key, day_started_at=started, day_ended_at=ended,
                day_segments=tuple(segs), rollover_min=rm,
            )
            self._snapshot = snapshot
            self._save_locked(force=changed)
            self._last_poll_wall = now
            self._last_wall = now
            return snapshot

    def _close_current_locked(self, end_ts: float | None = None,
                              target_day: str | None = None) -> None:
        cur = self._current
        if cur is None:
            return
        start = float(cur.get("start") or 0.0)
        last_end = float(cur.get("end") or start)
        if end_ts is not None:
            end = max(start, float(end_ts))
        else:
            end = max(start, last_end)
        seg = {k: v for k, v in cur.items() if k != "key"}
        seg["start"] = start
        seg["end"] = end
        seg["seconds"] = max(0.0, end - start)
        self._history.append(seg)
        if len(self._history) > 40:
            del self._history[:-40]
        day = target_day or self._current_day or self._day_key
        if day:
            self._append_segment_locked(day, seg)
        self._current = None
        self._current_day = ""

    def close(self, now: float | None = None) -> None:
        """退出程序时收尾当前段并落盘；下次启动会把空缺标为无数据未采样。"""
        with self._lock:
            if self._current is not None:
                seg = self._segment_from_current_locked()
                last_end = float(seg.get("end") or 0.0) if seg else 0.0
                self._close_current_locked()
                unit = self._ensure_unit_locked(self._day_key)
                stop = max(float(unit.get("ended_at") or 0.0), last_end,
                           float(now) if now is not None else last_end)
                if float(unit.get("started_at") or 0.0) > 0.0:
                    unit["ended_at"] = stop
            self._save_locked(force=True)
            probe_close = getattr(self.probe, "close", None)
            if callable(probe_close):
                try:
                    probe_close()
                except Exception:
                    pass

    def clear_history(self) -> None:
        with self._lock:
            self._history.clear()
            self._current = None
            self._current_day = ""
            self._totals = self._zero_totals()
            self._key_active_total = 0.0
            self._mouse_active_total = 0.0
            self._day_key_active_s = 0.0
            self._day_mouse_active_s = 0.0
            self._days.clear()
            self._pending_gap_from = None
            self._gap_from_pause = None
            self._snapshot = replace(
                self._snapshot, history=(), totals=dict(self._totals), session_seconds=0.0,
                active_seconds=0.0, idle_total_seconds=0.0,
                key_active_seconds=0.0, mouse_active_seconds=0.0,
                day_segments=(), day_started_at=0.0, day_ended_at=0.0,
            )
            self._save_locked(force=True)

    def day_unit(self, day: str | None = None) -> dict:
        """返回指定识别日的单位记录副本（默认当前日）。"""
        with self._lock:
            key = day or self._day_key
            unit = self._days.get(key)
            if unit is None:
                return {"day": key, "started_at": 0.0, "ended_at": 0.0,
                        "segments": [], "totals": self._zero_totals(),
                        "key_active_seconds": 0.0, "mouse_active_seconds": 0.0}
            return {
                "day": key,
                "started_at": float(unit.get("started_at") or 0.0),
                "ended_at": float(unit.get("ended_at") or 0.0),
                "segments": [dict(s) for s in (unit.get("segments") or [])],
                "totals": dict(self._unit_totals_locked(unit)),
                "key_active_seconds": _unit_active(unit, "key_active_seconds"),
                "mouse_active_seconds": _unit_active(unit, "mouse_active_seconds"),
            }

    def snapshot(self) -> ActivitySnapshot:
        with self._lock:
            return self._snapshot

    def active_durations(self) -> tuple[float, float]:
        """返回程序启动以来累计的有效键鼠操作时长（单调递增，用于连接会话的增量计算）。"""
        with self._lock:
            return float(self._key_active_total), float(self._mouse_active_total)

    def current(self) -> dict | None:
        with self._lock:
            return dict(self._current) if self._current else None