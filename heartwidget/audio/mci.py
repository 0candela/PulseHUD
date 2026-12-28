"""Windows MCI（winmm）音频播放封装——与 C# V17 共用同一套 mciSendString 机制，零额外依赖。

只在 Windows 上真正出声；其它平台安全地返回 False，方便单元测试跨平台运行。
"""

from __future__ import annotations

import ctypes
import logging
import os
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

_IS_WINDOWS = os.name == "nt"


class _Winmm:
    def __init__(self) -> None:
        self._dll = ctypes.WinDLL("winmm", use_last_error=True)
        self._send = self._dll.mciSendStringW
        self._send.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_void_p]
        self._send.restype = ctypes.c_uint32
        self._err = self._dll.mciGetErrorStringW
        self._err.argtypes = [ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_uint32]
        self._err.restype = ctypes.c_bool

    def send(self, command: str) -> int:
        return int(self._send(command, None, 0, None))

    def error_text(self, code: int) -> str:
        buf = ctypes.create_unicode_buffer(256)
        try:
            self._err(code, buf, 256)
        except Exception:
            return f"mci error {code}"
        return buf.value or f"mci error {code}"


_winmm: _Winmm | None = None
_winmm_failed = False
_winmm_lock = threading.Lock()


def _get_winmm() -> _Winmm | None:
    global _winmm, _winmm_failed
    if not _IS_WINDOWS or _winmm_failed:
        return None
    with _winmm_lock:
        if _winmm is None:
            try:
                _winmm = _Winmm()
            except Exception:
                logger.exception("加载 winmm 失败，区间音乐将不可用")
                _winmm_failed = True
    return _winmm


def _has_unsafe_mci_chars(path_text: str) -> bool:
    """MCI 命令串里用双引号包裹路径：含引号 / 换行 / 空字符会提前闭合引号并拼接额外命令。"""
    return any(ch in path_text for ch in ('"', "\r", "\n", "\x00"))


class MciPlayer:
    """单个 MCI 别名播放器：play(path, loop) / pause() / resume() / stop() / close()。"""

    def __init__(self, alias: str = "heartwidget_bgm") -> None:
        self._alias = alias
        self._lock = threading.RLock()
        self._opened = False
        self._path: str | None = None

    @property
    def current_path(self) -> str | None:
        with self._lock:
            return self._path

    def _send(self, command: str) -> bool:
        winmm = _get_winmm()
        if winmm is None:
            return False
        code = winmm.send(command)
        if code != 0:
            logger.debug("mciSendString(%r) -> %s", command, winmm.error_text(code))
            return False
        return True

    def play(self, path: str | Path, loop: bool = True) -> bool:
        p = Path(path)
        with self._lock:
            self.close()
            path_text = str(p)
            if _has_unsafe_mci_chars(path_text):
                logger.warning("音乐路径包含 MCI 非法字符（引号/换行），已拒绝：%r", path_text)
                return False
            if not p.is_file():
                logger.debug("音乐文件不存在：%s", p)
                return False
            winmm = _get_winmm()
            if winmm is None:
                return False
            cmd = f'open "{path_text}" type mpegvideo alias {self._alias}'
            if not self._send(cmd):
                # 某些 mp2/mp3 不能按 mpegvideo 打开时退回不指定类型
                if not self._send(f'open "{path_text}" alias {self._alias}'):
                    return False
            self._opened = True
            self._path = str(p)
            play_cmd = f"play {self._alias} repeat" if loop else f"play {self._alias}"
            if not self._send(play_cmd):
                self.close()
                return False
            return True

    def pause(self) -> None:
        with self._lock:
            if self._opened:
                self._send(f"pause {self._alias}")

    def resume(self) -> None:
        with self._lock:
            if self._opened:
                self._send(f"resume {self._alias}")

    def stop(self) -> None:
        with self._lock:
            if self._opened:
                self._send(f"stop {self._alias}")
                self._send(f"close {self._alias}")
                self._opened = False
                self._path = None

    def close(self) -> None:
        self.stop()