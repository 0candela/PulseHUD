"""配置读写层（与 V17 的用户数据文件完全兼容）。

  position.py  position.ini → x,y,locked,lastAddr
  settings.py  background.ini → BgCfg（背景/字体/心脏/区间音乐/装饰/预设）
  presets.py   模块预设存取与摘要（幻域投影 / 霓虹光谱 / 神经链路）
"""

from .position import PositionFile, PositionStore
from .settings import (
    BgCfg, DEFAULT_C1, DEFAULT_C2, DEFAULT_C3, DEFAULT_FONT1, DEFAULT_FONT2,
    DEFAULT_ZONE_MUSIC, DEFAULT_ZONE_NAMES, is_default_background, parse_argb,
)

__all__ = [
    "BgCfg", "PositionFile", "PositionStore",
    "DEFAULT_C1", "DEFAULT_C2", "DEFAULT_C3", "DEFAULT_FONT1", "DEFAULT_FONT2",
    "DEFAULT_ZONE_MUSIC", "DEFAULT_ZONE_NAMES",
    "is_default_background", "parse_argb",
]