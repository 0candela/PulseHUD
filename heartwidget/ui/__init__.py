"""上层：UI + 特效渲染（PySide6，QPainter 逐帧自绘，不依赖 Qt3D / Ursina）。

目录约定（职责分层，禁止把绘制细节堆回窗口类）：
  theme.py        字体加载与回退、颜色解析/转换（唯一入口）
  styles.py       全部 QSS：弹窗/菜单/颜色按钮/色板（唯一样式来源）
  constants.py    窗口尺寸、圆角、控件命中矩形等几何常量
  hotkey.py       Win32 全局热键解析与常量
  main_window.py  主悬浮窗薄控制器（状态 / 定时 / 鼠标 / 菜单 / 热键 / 预览编排）
  spark_window.py SparkWindow「监测面板」预留窗口

  painters/       纯绘制函数（无状态，输入 QPainter + 数据）：
    primitives.py   圆角/切角路径、渐变文字、玻璃按钮、齿轮/锁/关闭图标
    background.py   背景渲染（深空渐变 / 光晕 / 扫描纹 / 四种材质 / 图片）与缓存
    heart.py        10 种动态心脏 + 预设清单 HEART_PRESETS
    decor.py        10 个全息装饰模块 DECOR_NAMES + paint_decor
    readout.py      主读数区（心脏 + 心率数字 + 状态/连接胶囊）
    curve_panel.py  区间曲线 HUD（6 种波形样式）
    device_panel.py 设备选择页
    header.py       顶栏（区间名 + 齿轮/锁/关闭）

  widgets/        可复用自定义控件（controls.py：ColorButton / HeartCardButton / 表单 helper）
  dialogs/        弹窗（base.py 统一基类 GlassDialog）+ settings_dialog / color_picker /
                  music_logic_dialog / presets_dialog
"""
