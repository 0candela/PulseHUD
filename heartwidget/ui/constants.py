"""主悬浮窗几何与关键区域常量（逻辑像素，数值与 C# V17 `Widget.cs` 一致）。"""

from __future__ import annotations

from PySide6.QtCore import QRectF

WIDTH = 320
HEIGHT_MAIN = 140
HEIGHT_PANEL = 292
RADIUS = 20
HISTORY_CAP = 90

# 顶栏命中区（默认 5 档区间名时的近似值；运行时 MainWindow 用 header_layout(zones) 精确计算）
GEAR_RECT = QRectF(229, 1, 16, 22)
LOCK_RECT = QRectF(248, 1, 18, 22)
CLOSE_RECT = QRectF(294, 0, 18, 25)
ZONE_TEXT_RIGHT_UNLOCKED = 290.0

# 主界面：心脏 / 心率数字 / 未连接胶囊 / 曲线面板 / 装饰区域（C# PaintMain / PaintSpark 坐标）
HEART_CX, HEART_CY = 24.7, 52.0
HEART_W, HEART_H = 30.0, 27.0
DIGIT_X, DIGIT_TOP, DIGIT_SIZE = 51.4, 14.0, 48
CONNECT_RECT = QRectF(106, 94, 108, 32)
CURVE_RECT = QRectF(10, 86, 300, 44)
DECOR_RECT = QRectF(8, 84, 304, 48)

# 主体区域右滑打开监测面板：
# · 标题栏以下任意位置都能起手（不再限制必须从某个 x 或某条窄带开始）；
# · 滑到右缘附近（右侧 90px 内）即触发，不要求恰好拖到最右端；
# · 只要向右滑过至少 SWIPE_MIN_DX 就生效，且以拖动过程中到达过的最右位置为准。
SWIPE_ZONE_TOP = 22.0
SWIPE_END_RIGHT_MARGIN = 90.0
SWIPE_MIN_DX = 60.0

# 设备选择页底部按钮（C# PaintPanel）
REFRESH_RECT = QRectF(12, 246, 140, 32)
CANCEL_RECT = QRectF(168, 246, 140, 32)

# 动画刷新间隔（C# uiTimer 50ms）
TICK_MS = 50