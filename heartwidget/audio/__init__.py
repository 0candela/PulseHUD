"""音频层：区间音乐（Windows MCI，无第三方依赖）。

  mci.py         mciSendStringW 的 ctypes 封装（MciPlayer）
  zone_music.py  五档区间音乐 / DIY 阈值播放 / Ctrl+Alt+P 暂停继续
"""

from .mci import MciPlayer
from .zone_music import ZoneMusicManager, resolve_music_file

__all__ = ["MciPlayer", "ZoneMusicManager", "resolve_music_file"]