"""PulseHUD（Python 重构版，包名 heartwidget）。

技术栈（与用户确认的三层架构对应）：
  底层 heartwidget.data       —— bleak 读手环 + 异常值过滤 + 重连状态机（已实现，本次重构）
  中层 heartwidget.compute    —— HRV 指标 + 双模式状态判定（待接入，numpy 加速）
  上层 heartwidget.ui         —— PySide6 全息 UI + 动态特效（待接入）

运行目录使用独立的「程序 / 用户数据」布局：
源码运行与打包运行共用 用户数据\\（background.ini、position.ini、音乐等）。
"""

__version__ = "0.1.0"
__author__ = "清戌渡"
__developer__ = "清戌渡"