"""position.ini 读写——与 C# V17 的 LoadPos / SavePos 完全同格式。

文件内容只有一行：``x,y,locked,lastAddr``
  例：``1115,805,0,18838586676582``
    x, y     窗口左上角坐标（像素，int）
    locked   "1" 锁定 / "0" 未锁定
    lastAddr 上次成功连接的手环蓝牙地址（十进制 48 位整数，0 表示还没有）

C# 用 ``File.WriteAllText`` 写入：UTF-8 无 BOM、无换行，这里保持一模一样，
这样 C# 版与 Python 版可以无缝互相读取对方的存档。
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from pathlib import Path


@dataclass
class PositionFile:
    x: int = 0
    y: int = 0
    locked: bool = False
    last_address: int = 0

    @classmethod
    def load(cls, path: str | Path) -> "PositionFile":
        """容错读取：文件不存在 / 内容损坏时返回默认值（全 0）。"""
        try:
            text = Path(path).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return cls()
        parts = text.split(",")
        if len(parts) < 2:
            return cls()
        try:
            x = int(parts[0].strip())
            y = int(parts[1].strip())
        except ValueError:
            return cls()
        locked = len(parts) >= 3 and parts[2].strip() == "1"
        last_address = 0
        if len(parts) >= 4:
            try:
                last_address = int(parts[3].strip())
            except ValueError:
                last_address = 0
        return cls(x=x, y=y, locked=locked, last_address=last_address)

    def to_line(self) -> str:
        return f"{self.x},{self.y},{1 if self.locked else 0},{self.last_address}"

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        # 写临时文件再原子替换：进程被杀/断电时不会留下半截 position.ini
        tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
        tmp.write_text(self.to_line(), encoding="utf-8")  # UTF-8 无 BOM，无换行
        os.replace(tmp, p)


class PositionStore:
    """带锁的 position.ini 访问器。

    采集线程会在连接成功时更新 lastAddr；后续 UI 线程会更新 x/y/locked。
    两边都通过同一个 PositionStore 走「读-改-写」，互不覆盖。
    """

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._lock = threading.RLock()

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> PositionFile:
        with self._lock:
            return PositionFile.load(self._path)

    def save(self, pos: PositionFile) -> PositionFile:
        with self._lock:
            pos.save(self._path)
            return pos

    def update_last_address(self, address: int) -> PositionFile:
        """只改第 4 项 lastAddr，保留 x / y / locked 原值。"""
        with self._lock:
            pos = PositionFile.load(self._path)
            pos.last_address = int(address)
            pos.save(self._path)
            return pos