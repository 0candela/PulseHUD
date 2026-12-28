"""应用单实例保护：同一时间只允许一个 PulseHUD 实例创建窗口。

用法：
- 启动最早期获取 ``SingleInstanceLock``；拿不到锁说明已有实例，调用
  ``signal_existing_instance()`` 唤醒已有窗口后直接退出，不再创建 QApplication / 主窗口。
- 首个实例在 QApplication 创建后启动 ``InstanceSignalServer``，收到
  "show" 信号即抬起主窗口（即使已最小化或隐藏到系统托盘）。

Windows 用命名互斥体保证「同时双击两次」时也只有一个赢家；本地命名管道
（``QLocalServer``）用于把已有窗口叫到前台。拿不到管道时退回 Win32 枚举主窗口。
"""
from __future__ import annotations

import ctypes
import os
import sys
import tempfile
import time
from pathlib import Path

_BASE_KEY = "PulseHUDPython_SingleInstance_v1"
_ERROR_ALREADY_EXISTS = 183
_ERROR_ACCESS_DENIED = 5
_MAIN_WINDOW_TITLE = "PulseHUD"

_kernel32 = None


def _get_kernel32():
    global _kernel32
    if _kernel32 is None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        from ctypes import wintypes

        k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL
        k32.GetCurrentProcessId.argtypes = []
        k32.GetCurrentProcessId.restype = wintypes.DWORD
        k32.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        k32.ProcessIdToSessionId.restype = wintypes.BOOL
        _kernel32 = k32
    return _kernel32


def instance_key() -> str:
    """按当前登录会话隔离的实例键（同一用户会话内只允许一个实例）。"""
    if os.name == "nt":
        try:
            k32 = _get_kernel32()
            from ctypes import wintypes

            sid = wintypes.DWORD(0)
            if k32.ProcessIdToSessionId(k32.GetCurrentProcessId(), ctypes.byref(sid)):
                return f"{_BASE_KEY}_s{int(sid.value)}"
        except Exception:
            pass
    return _BASE_KEY


def mutex_name(key: str | None = None) -> str:
    return "Local\\" + (key or instance_key())


def server_name(key: str | None = None) -> str:
    return key or instance_key()


class SingleInstanceLock:
    """跨进程单实例锁；进程存活期间必须一直持有，退出时释放。"""

    def __init__(self, key: str | None = None) -> None:
        self.key = key or instance_key()
        self._handle = None
        self._fd: int | None = None
        self._owned = False

    @property
    def owned(self) -> bool:
        return self._owned

    def acquire(self) -> bool:
        """尝试成为唯一实例。已有实例持有锁时返回 False。"""
        if self._owned:
            return True
        if os.name == "nt":
            k32 = _get_kernel32()
            handle = k32.CreateMutexW(None, False, mutex_name(self.key))
            err = ctypes.get_last_error()
            if not handle:
                if err == _ERROR_ACCESS_DENIED:
                    # 另一个提权实例已持有同名互斥体
                    return False
                # 极端权限/策略问题：不要因此把正常启动误判成第二实例
                self._owned = True
                return True
            if err == _ERROR_ALREADY_EXISTS:
                k32.CloseHandle(handle)
                return False
            self._handle = handle
            self._owned = True
            return True
        # 非 Windows 的开发 / 测试环境兜底
        import fcntl

        lock_path = Path(tempfile.gettempdir()) / f"{self.key}.lock"
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        self._fd = fd
        self._owned = True
        return True

    def release(self) -> None:
        self._owned = False
        if self._handle is not None:
            try:
                _get_kernel32().CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None

    def __enter__(self) -> "SingleInstanceLock":
        if not self.acquire():
            raise RuntimeError("another instance is already running")
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()

    def __del__(self) -> None:
        try:
            self.release()
        except Exception:
            pass


def _bring_window_to_front() -> bool:
    """拿不到本地管道时的兜底：枚举标题为「PulseHUD」的窗口并抬到前台。"""
    if os.name != "nt":
        return False
    try:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL
        user32.BringWindowToTop.argtypes = [wintypes.HWND]
        user32.BringWindowToTop.restype = wintypes.BOOL

        found: list[int] = []
        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd, _lparam):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if buf.value == _MAIN_WINDOW_TITLE:
                found.append(int(hwnd))
            return True

        user32.EnumWindows(enum_proc(_cb), 0)
        activated = False
        for hwnd in found:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            elif not user32.IsWindowVisible(hwnd):
                user32.ShowWindow(hwnd, 5)  # SW_SHOW
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            activated = True
        return activated
    except Exception:
        return False


def signal_existing_instance(key: str | None = None, timeout: float = 4.0) -> bool:
    """通知已有实例把主窗口抬到前台；成功通知或兜底抬起返回 True。"""
    try:
        from PySide6.QtCore import QCoreApplication
        from PySide6.QtNetwork import QLocalSocket
    except Exception:
        return _bring_window_to_front()

    try:
        if QCoreApplication.instance() is None:
            QCoreApplication([])
    except Exception:
        pass

    deadline = time.monotonic() + max(0.2, float(timeout))
    sock = None
    connected = False
    while True:
        sock = QLocalSocket()
        sock.connectToServer(server_name(key), QLocalSocket.OpenModeFlag.ReadWrite)
        wait_ms = max(50, min(300, int((deadline - time.monotonic()) * 1000)))
        if sock.waitForConnected(wait_ms):
            connected = True
            break
        sock.abort()
        sock = None
        if time.monotonic() >= deadline:
            break
        time.sleep(0.06)
    if connected and sock is not None:
        acked = False
        try:
            sock.write(b"show\n")
            sock.flush()
            sock.waitForBytesWritten(500)
            # 等到已有实例回一个字节，确认它已经真正处理了唤醒请求
            if sock.waitForReadyRead(1500):
                try:
                    sock.readAll()
                except Exception:
                    pass
                acked = True
        except Exception:
            pass
        finally:
            try:
                sock.disconnectFromServer()
            except Exception:
                pass
            try:
                sock.abort()
            except Exception:
                pass
        if acked:
            return True
    # 没连上，或连上却未获确认（已有实例可能正忙 / 正在退出）：枚举已有主窗口兜底抬起
    return _bring_window_to_front()


# ---------------------------------------------------------------------------
# Qt 侧：首个实例监听唤醒信号
# ---------------------------------------------------------------------------
try:  # 允许只导入锁逻辑时不强依赖 QtWidgets
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtNetwork import QLocalServer
except Exception:  # pragma: no cover - 仅缺 Qt 环境
    QObject = object  # type: ignore[assignment]
    Signal = None  # type: ignore[assignment]
    QLocalServer = None  # type: ignore[assignment]


if Signal is not None:
    class InstanceSignalServer(QObject):
        """监听第二实例的唤醒请求；收到后发出 ``activated``。"""

        activated = Signal()

        def __init__(self, key: str | None = None, parent=None) -> None:
            super().__init__(parent)
            self.key = key or instance_key()
            self._seen: set[int] = set()
            self._server = QLocalServer(self)
            self._server.newConnection.connect(self._on_new_connection)
            name = server_name(self.key)
            try:
                QLocalServer.removeServer(name)
            except Exception:
                pass
            self._listening = bool(self._server.listen(name))

        @property
        def listening(self) -> bool:
            return self._listening

        def _on_new_connection(self) -> None:
            while self._server.hasPendingConnections():
                sock = self._server.nextPendingConnection()
                if sock is None:
                    break
                key = id(sock)
                if key in self._seen:
                    continue
                self._seen.add(key)
                sock.disconnected.connect(lambda s=sock: self._forget_socket(s))
                # 本管道只用于「单实例唤起」：任何来自同用户的新连接都视为显示请求
                try:
                    sock.write(b"ok\n")
                    sock.flush()
                except Exception:
                    pass
                self.activated.emit()

        def _forget_socket(self, sock) -> None:
            self._seen.discard(id(sock))
            try:
                sock.deleteLater()
            except RuntimeError:
                pass

        def close(self) -> None:
            try:
                self._server.close()
            except Exception:
                pass
else:  # pragma: no cover
    class InstanceSignalServer:  # type: ignore[no-redef]
        def __init__(self, key=None, parent=None) -> None:
            self._listening = False

        @property
        def listening(self) -> bool:
            return False

        def close(self) -> None:
            pass