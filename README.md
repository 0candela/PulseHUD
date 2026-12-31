# PulseHUD v0.1

纯 Python 重构的桌面心率 HUD：**bleak（BLE 采集）+ numpy（HRV 计算）+ PySide6（UI / 全息特效）**。
程序运行目录分为 `程序\`（程序资源区）与 `用户数据\`（用户配置、历史数据与音乐等）；源码运行与 PyInstaller 打包产物共用同一套目录规则。打包后根目录 `PulseHUD.exe` 是固定启动器，核心程序在 `程序\PulseHUD.exe`（详见「目录与更新规则」）。

- 设备说明：实际测试设备为 **小米手环 10 Pro NFC**；其他设备尚未进行真实设备测试（详见第三节）。
- 功能与样式覆盖 V17 版本的主要特性：主窗、顶栏、十种动态心脏、十种全息装饰、六档字体、四种材质、六种波形、区间音乐、帝王引擎、设备选择页、设置弹窗、高级调色器、预设管理、音乐逻辑窗、监测面板（简洁模式 / 世界树模式）
- 版本号：`0.1.0`（`pyproject.toml` / `heartwidget/__init__.py`），不维护版本历史
- 授权状态：**当前版本暂不启用离线授权验证，用户无需提供授权文件。**

## 🎬 项目视频介绍 | Video Introduction

### 中文视频（Chinese）

想了解 PulseHUD 的实际运行效果和完整功能？欢迎观看 B 站视频：

👉 **[点击观看 PulseHUD 完整介绍视频](https://www.bilibili.com/video/BV1qL2szwErY/)**

视频内容包括：
- 实时心率监测与 HUD 展示
- HRV 分析与状态观察
- 桌面界面与样式自定义
- 心率区间音乐联动
- 软件实际运行演示

### English

Want to see PulseHUD in action? Watch the complete feature demonstration on Bilibili.

👉 **[Watch the PulseHUD Video Introduction](https://www.bilibili.com/video/BV1qL2szwErY/)**

*Note: The video is currently available in Chinese.*

---

## 一、三层架构

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ 上层  heartwidget.ui + audio    PySide6 透明悬浮窗；QPainter 逐帧矢量/粒子绘制   │
│        · MainWindow 33ms 定时刷新：心跳包络 + 区间音乐联动 + 鼠标/热键/预览编排   │
├──────────────────────────────────────────────────────────────────────────────┤
│ 中层  heartwidget.compute       独立线程 ComputeWorker：numpy HRV + 双模式状态   │
│        · mode="zone" 五档心率区间（巡航/同调/过载/临界/爆星）                     │
│        · mode="hrv"  RMSSD 状态（恢复/平衡/紧张/过载/采集中）                     │
├──────────────────────────────────────────────────────────────────────────────┤
│ 底层  heartwidget.data          bleak 后台线程 + asyncio 事件循环 + 状态机       │
│        · 扫描看门狗 / 自动直连 / 断线重连 / 0x2A37 解析 / 异常值过滤 / 线程安全接口 │
└──────────────────────────────────────────────────────────────────────────────┘
```

| 层 | 包 | 职责 |
| --- | --- | --- |
| 底层 | `data/` | `protocol`（0x2A37 解析、RR 间期）、`qualification`（广播资格判定）、`profiles`（设备档案：品牌/系列关键字与开启提示，不代表已实测兼容）、`filter`（硬范围 25~230 + 跳变连续确认）、`bleak_backend`、`controller`（采集状态机）、`models` |
| 配置 | `config/` + `paths.py` | `BgCfg`（`background.ini` 全键兼容、未知键写入 `extra` 不丢）、`PositionStore`（`position.ini`）、`paths`（目录/字体/音乐定位） |
| 中层 | `compute/` | `zones`（五档阈值 45/86/118/152/175）、`hrv`（SDNN / RMSSD / pNN50，numpy 滑窗）、`state`（双模式判定）、`worker`（后台线程，`submit()` 喂样本、`latest()` 取结果） |
| 音频 | `audio/` | `mci`（`winmm.dll` MCI 播放 mp3/wav/mp2/m4a/flac/ogg）、`zone_music`（五档自动切歌、每档开关/循环、DIY 阈值档、暂停继续） |
| 上层 | `ui/` | 见第四节目录结构 |
| 应用 | `application/` | 启动组合根、BLE 桥接、窗口协调与通知（`bootstrap` / `ble_bridge` / `window_coordinator` / `notices`） |

### HRV 双路径说明（如实标注）

- 若设备 0x2A37 通知带 **真实 RR 间期**（flags bit4）：直接用 RR 间期算 SDNN / RMSSD / pNN50（`from_rr=True`）。
- 小米手环 10 Pro NFC 的广播/通知通常只有 BPM、没有 RR：退回按 **BPM 序列 4Hz 插值伪 RR** 近似计算，数值仅作趋势参考，非医学级。

---

## 二、快速开始

### 环境要求

- Windows 10/11 x64
- Python 3.11 或更高版本（64 位）
- 运行依赖：`bleak`、`numpy`、`PySide6-Essentials`（定义在 `pyproject.toml`；`requirements.txt` 为兼容的纯运行依赖清单）
- 连接真实设备时需要支持 BLE 的适配器，并在手环 / 手表上开启心率广播

### 1. 创建虚拟环境

在项目根目录（包含 `run.py` 的目录）打开 PowerShell：

```powershell
py -3 -m venv .venv
# 如果没有 py 启动器，也可以用：python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
```

### 2. 安装运行依赖

普通用户只需安装运行依赖（使用 `pyproject.toml` 中定义的依赖组，不包含测试与打包工具）：

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
# 兼容方式：.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

该命令会安装 `pyproject.toml` 声明的全部运行依赖（`bleak`、`numpy`、`PySide6-Essentials`；Windows 下由 `bleak` 自动安装其所需的 WinRT 组件），并注册 `heartwidget` 命令。

### 3. 启动程序

```powershell
.\.venv\Scripts\python.exe run.py
# 或：.\.venv\Scripts\python.exe -m heartwidget
```

启动真实设备前，请先确认没有其他程序（如手机 App 或其他心率悬浮窗）占用蓝牙连接。

### 4. 监测面板打开方式

**操作前提**：心率设备已连接，主界面已显示心率波形图。

1. 在主界面标题栏下方的区域（包含心率波形图显示区域），按住**鼠标左键**。
1. 保持按住，从左向右拖动到窗口右侧附近。
1. 横向拖动达到触发条件后，主界面右侧会打开「监测面板」（`SparkWindow`）。

> 注意：该操作是鼠标左键拖动，不是普通按钮点击或页面切换；右滑打开的就是「监测面板」，不是另一个独立的「功能页面」窗口。按当前实现，主窗口未锁定时，标题栏下方任意位置均可起手，短暂无心率数据时也可滑出监测面板。

### 5. 开发者：安装测试与打包依赖

开发、测试与打包依赖定义在 `pyproject.toml` 的 `dev` 依赖组中：

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

### 6. 常用命令

```powershell
# 打包 / 环境自检（不启动蓝牙与界面）
.\.venv\Scripts\python.exe -m heartwidget --self-check

# 重新打包 exe（生成 程序\PulseHUD.exe 并编译根目录固定启动器）
.\.venv\Scripts\python.exe tools\build_exe.py

# 单元测试（默认离线；真实数据集成测试会被默认排除）
.\.venv\Scripts\python.exe -m pytest -q

# 真机扫描 / 实跑采集（需蓝牙适配器和设备开启心率广播）
.\.venv\Scripts\python.exe -m heartwidget.probe scan --seconds 8
.\.venv\Scripts\python.exe -m heartwidget.probe watch --seconds 30

# 离屏渲染 8 张界面预览到 截图预览\
.\.venv\Scripts\python.exe tools\render_preview.py
```

### 目录与更新规则（程序资源区 vs 用户数据区）

运行目录分成两块：**发更新包只替换 `程序\`，`用户数据\` 永远不动**：

| 位置 | 归属 | 内容 | 更新时 |
| --- | --- | --- | --- |
| `PulseHUD.exe`（根目录） | 固定启动器 | 只负责拉起 `程序\PulseHUD.exe`（缺文件会弹提示），普通更新不需要换它；源码 `tools\launcher.cs` | 不动 |
| `程序\` | **程序资源区** | 核心程序 `PulseHUD.exe`、`字体\`，以及后续新增的默认资源 | **整包替换** |
| `用户数据\` | **用户数据区** | `background.ini`、`global_presets.json`（整体预设独立文件）、`position.ini`、`monitor_features.json`、`health_data.sqlite3`、`音乐\`、`报告\`、用户自己加的图案/背景 | **不删不改** |

- 整体预设（0 档自动保存 + 1~5 档手动预设）单独存在 `用户数据\global_presets.json`（带 `.bak`），不写进 `background.ini`，也不打进 exe；后续版本加新配置项时，旧预设文本按 `BgCfg.from_lines` 缺省值兼容读取，不会因为更新被重置。
- `tools\build_exe.py` 只写 `程序\`、`构建\`（临时）和根目录启动器，不会碰 `用户数据\`。

---

## 三、设备实际测试与协议兼容性说明

- **实际测试设备：小米手环 10 Pro NFC。**
- **协议兼容性说明**：程序按照标准 BLE Heart Rate Service（HRS，0x180D）及 Heart Rate Measurement（0x2A37）协议接收心率数据。其他符合相关标准的设备在协议层面可能具备兼容性，但目前尚未进行真实设备测试，不能保证实际连接和运行效果；不同品牌、型号及固件版本可能存在差异。

- **小米手环 10 Pro NFC 开启步骤**：手环应用列表 →「设置」→「心率广播 (Share HR)」→「开启」，停留在显示设备名称的页面后再连接；电脑连接时尽量不要让手机 App 同时占用连接。小米手环 10 Pro NFC 的广播/通知通常只有 BPM、没有 RR，HRV 自动走 BPM 近似并标注“近似”。
- **设备档案与筛选规则**（`data/profiles.py`）：`DeviceProfile` 集中维护各品牌关键字与开启提示，仅用于设备筛选与连接提示，不代表对应品牌、型号或系列已经过实际测试；品牌关键字只匹配穿戴系列（如 `huawei watch/band`、`xiaomi watch/band`），不写裸品牌名，避免把同品牌手机误判成手表；电视 / 耳机 / 手机 / Apple Watch 等从筛选里显式排除。
- **广播识别**（`data/qualification.py` + `data/bleak_backend.py`）：除名称关键字和小米厂商数据外，同时识别 Service UUIDs 与 **Service Data** 里的 `0x180D / 0x2A37`；`adv.local_name` 为空时回退 `device.name`。
- **特征发现与订阅**：优先在标准 `0x180D` 服务下找 `0x2A37`，找不到时回退全部服务（厂商自定义服务）；多个候选优先可 `notify/indicate` 的特征；连接后等待服务发现并重试订阅通知（最多 2 次）。
- **只读设备兜底**：少数只有 `read` 没有 `notify/indicate` 的心率设备，退化为每秒主动读取一次。
- **初始值与 RR**：订阅成功后若特征是 Read+Notify，主动读一次；设备在 0x2A37 中上报真实 RR 时自动走真实 RR 计算 HRV。
- **自动连接不卡死**：某台附近的普通手表/手环被尝试连接但确认「设备没有心率服务 / 没有心率测量特征 / 订阅心率失败」后，30 秒冷却期内不再自动抢占；扫描继续寻找真正在广播心率的设备，设备列表里仍可手动选择它重试；点「重新扫描」会清空冷却名单。
- **错误提示**：区分找不到设备、蓝牙响应超时、蓝牙未开启/不可用、蓝牙正忙、设备需要配对、设备已断开、读取服务失败等中文原因。

> 限制说明：在本程序采用的连接方式下，Apple Watch 通常不向第三方开放标准 BLE 心率服务，可能无法按本方式接入；不同型号、系统版本及连接方式可能存在差异，本程序未对 Apple Watch 进行真实设备测试。只支持私有协议、未提供标准 BLE 心率服务（0x180D）的老款手环也无法通过本方式接入。设备选择页无设备时请确认手环/手表已开启「心率广播 / Share HR / Broadcast HR」，不同固件名称略有差异。

---

## 四、目录结构（职责分离 + 样式复用）

```
PulseHUD/
├─ run.py / README.md / 功能对照清单.md / THIRD_PARTY_NOTICES.md
├─ requirements.txt / pyproject.toml / .gitignore
├─ 程序\                                程序资源区（打包后生成/更新）
│  ├─ PulseHUD.exe                       核心程序（PyInstaller 单文件，自带 Python + 依赖）
│  └─ 字体\
│     ├─ ChakraPetch-Bold.ttf            界面字体
│     └─ OFL.txt                         SIL Open Font License 1.1 许可证文本
├─ tools\
│  ├─ build_exe.py                       PyInstaller 打包脚本：输出 程序\ + 编译根目录启动器（可重复执行）
│  ├─ launcher.cs                        根目录固定启动器源码（C# / csc 编译）
│  ├─ make_app_icon.py                   生成 tools\app.ico
│  ├─ render_preview.py                  offscreen 渲染预览图工具
│  └─ render_world_tree_glow_preview.py  世界树预览渲染工具
├─ tests\                                pytest 用例（含 FakeBackend、UI 交互、真实配置/音频/热键、目录定位）
└─ heartwidget\
   ├─ __init__.py / __main__.py          包版本信息与 `python -m heartwidget` 入口
   ├─ application\                       应用组合根（启动、BLE 桥接、窗口协调、通知）
   ├─ paths.py                           目录/字体定位（按 AppRoot 解析 程序\ 与 用户数据\）
   ├─ probe.py                           命令行自检（scan / watch）
   ├─ app.py                             程序入口与 --self-check 自检
   ├─ data\                              底层采集（见上表）
   ├─ compute\                           中层计算（zones / hrv / state / worker 等）
   ├─ config\                            settings（BgCfg）/ position（PositionStore）等配置
   ├─ features\                          功能模块（含 monitor\ 监测分析子模块与功能 38「教主降世」）
   ├─ audio\                             mci / zone_music
   └─ ui\
      ├─ theme.py                        字体回退链与 CJK 加载、颜色解析/转换（唯一入口）
      ├─ styles.py                       全部 QSS：DIALOG_QSS / MENU_QSS / color_button_qss / swatch_qss（唯一样式来源）
      ├─ constants.py                    窗口尺寸、圆角、控件命中矩形等几何常量
      ├─ hotkey.py                       Win32 全局热键解析与常量
      ├─ main_window.py                  主窗薄控制器：状态/定时/鼠标/菜单/热键/预览编排（不做具体绘制）
      ├─ spark_window.py                 「监测面板」窗口（简洁 / 世界树模式）
      ├─ world_tree.py                   世界树模式渲染、分类布局与粒子效果
      ├─ painters\                       纯绘制函数（输入 QPainter + 数据，无窗口状态）
      │  ├─ primitives.py                圆角/切角路径、渐变文字、玻璃按钮、齿轮/锁/关闭图标
      │  ├─ background.py                背景渲染（渐变/光晕/光带/扫描纹/四种材质/图片）+ 缓存
      │  ├─ heart.py                     十种动态心脏 + HEART_PRESETS + preset_label
      │  ├─ decor.py                     十种全息装饰 + DECOR_NAMES + paint_decor
      │  ├─ readout.py                   读数区（心脏 + 心率数字 + BPM + 连接胶囊 + 帝王引擎）
      │  ├─ curve_panel.py               区间曲线 HUD（六种波形）
      │  ├─ device_panel.py              设备选择页
      │  └─ header.py                    顶栏（区间名 + 齿轮/锁/关闭）
      ├─ widgets\controls.py             可复用控件：ColorButton / HeartCardButton / add_labeled_combo / add_labeled_slider
      └─ dialogs\
         ├─ base.py                      GlassDialog 基类：统一 QSS、pick_color、relative_to_data、pick_file
         ├─ settings_dialog.py           设置弹窗 620×860（五分区折叠 + 恢复默认/取消/预览/保存并应用）
         ├─ color_picker.py              高级调色器（HSV + 色相条 + 7 滑块 + 快捷 + 72 色板 + AARRGGBB）
         ├─ music_logic_dialog.py        音乐播放逻辑窗口
         └─ presets_dialog.py            预设管理 480×420（背景预设 5 槽位）
```

运行时或构建还会生成以下目录（均不应提交到版本库）：

- `用户数据\`：`background.ini`、`global_presets.json`、`position.ini`、用户音乐/背景与历史数据
- `构建\`：PyInstaller 临时构建目录
- `截图预览\`：`tools\render_preview.py` 生成的界面预览
- 根目录 `PulseHUD.exe` 与 `程序\PulseHUD.exe`：打包产物

**复用约定（后续迭代请遵守）**

- 新绘制逻辑 → 放进 `ui/painters/` 的纯函数；`main_window.py` 只做状态与事件编排。
- 新 QSS/颜色样式 → 加到 `ui/styles.py`（或 `theme.py`），禁止在窗口/弹窗里散写 `setStyleSheet("...")`。
- 新弹窗 → 继承 `dialogs/base.py` 的 `GlassDialog`，颜色/文件/路径选择全走基类方法。
- 新输入控件 → 优先复用 `widgets/controls.py` 里的 `ColorButton` / `HeartCardButton` / `add_labeled_*`。
- 几何与命中区域 → 统一写在 `ui/constants.py`，不要在多个文件里各写一份坐标。
- 新设备兼容 → 只改 `data/profiles.py` 档案表 + 必要时 `bleak_backend`，不要在各处加 if 设备名。
- 样式验收：改完 UI 后运行以下命令，检查 `截图预览\` 是否有回归：

  ```powershell
  python -m pytest -q
  python tools\render_preview.py
  ```

---

## 五、配置与数据兼容

- `用户数据\background.ini`：所有 V17 键（`mode/c1/c2/c3/angle/image/font1/font2/fontangle/fontstyle/heart/music/engine/decor/decor0~9/zoneon0~4/loop0~4/music0~4/zonename0~4/custombpm0~4/custommusic0~4/diydir0~4/bgp*/lnkp*/...`）全部读写；未知键存 `extra` 原样写回。该文件属于本地用户数据，不应提交到版本库。
- `用户数据\position.ini`：`x,y,locked,lastAddr`，UTF-8 无 BOM，兼容旧版配置格式；连接成功自动回写 `lastAddr`。
- `用户数据\global_presets.json`：整体预设独立文件（0 档自动保存 + 1~5 档手动整体预设，每档为 `BgCfg` 完整快照，原子写入并带 `.bak`）；与 `background.ini`、`程序\` 完全解耦，更新不碰。
- `用户数据\monitor_features.json` / `health_data.sqlite3` / `报告\`：监测面板功能开关、心率历史与报告，同样属于用户数据区。
- 其他运行数据：`用户数据\` 下还会按功能生成 `monitor_panel.json`、`aux_appearance.json`、`world_tree.json`、`hrv_daily.json`、`activity_timeline.json`、`connect_sessions.json`、`sedentary_log.json` 等，均属于用户数据区。
- 设置弹窗内所有修改只做**实时预览**，点「保存并应用」才写盘；「取消」/关闭自动还原。
- 「恢复默认」只重置视觉项（背景/字体/心脏/装饰/材质/波形），不动区间音乐与 `zoneon` 开关。

---

## 六、双模式状态判定

- `zone`（默认，与手表心率区间一致）：按心率五档区间输出 区间名 + 颜色 —— 巡航 <60 / 同调 <100 / 过载 <140 / 临界 <169 / 爆星 ≥169（阈值与颜色常量在 `compute/zones.py`）；各档预设/预览心率 45 / 86 / 118 / 152 / 175。
- `hrv`：按 RMSSD 分层 —— ≥60 恢复、≥35 平衡、≥20 紧张、其余过载，样本不足显示「采集中」。以上 HRV 分层仅为程序内部的趋势展示规则，不属于医学分级标准，不应据此判断个人健康状况。
- 阈值与文案集中在 `compute/state.py` / `compute/zones.py` 顶部常量，便于后续按需调整。

---

## 七、已知差异与后续可迭代点（如实说明）

- **自定义背景 / 心脏 / 音乐归档**：当前选择自定义背景图、心脏图或区间音乐时，仅记录并引用所选文件路径，不自动复制归档到 `用户数据\` 内的背景/心脏/音乐档位目录。
- **预设管理**：界面目前仅提供背景预设 5 槽位（`bgp0~4`）；神经链路预设字段（`lnkp0~4`）配置层完整保留读写，界面入口待扩展。
- **监测面板（`SparkWindow`）**：打开方式见第二节「监测面板打开方式」；右滑打开的就是监测面板，不是独立于监测面板的另一个「功能页面」窗口。面板内提供「简洁模式 / 世界树模式」两种功能入口，各功能模块从监测面板进入，不再是预留空白窗。
- **音乐逻辑窗**：当前为规则展示 + 手动暂停/继续（热键同效）；淡入淡出、切歌策略等后续在此窗口接入。
- **视觉细节**：设置弹窗采用统一的深色玻璃 QSS 风格，相比早期版本逐像素手绘的金属拉丝边框/流动标题有简化；功能项完整。
- **HRV 精度**：非 RR 设备的 RMSSD/SDNN 为 BPM 插值近似值，仅作趋势参考。

---

## 八、许可证与第三方声明

- **PulseHUD 整体许可证尚未确定**：在作者另行明确前，PulseHUD 整体代码未授予任何统一的开源许可证；作者署名为 **清戌渡**。第三方组件的许可仅适用于对应组件，不改变 PulseHUD 整体代码的授权状态。
- **功能 38「教主降世」**：该功能参考 DesktopDance（原作者 Jennifer Fang，GitHub：jiafufang63-cpu，原项目地址：[DesktopDance 原项目](https://github.com/jiafufang63-cpu/DesktopDance)）的公开源码，以 Python + PySide6 重新实现并适配，仅限非商业用途，遵循 **PolyForm Noncommercial License 1.0.0**。涉及文件：`heartwidget/features/desktop_dance.py`、`heartwidget/ui/desktop_dance_stage.py`、`heartwidget/ui/dialogs/jiao_zhu_dialog.py`、`heartwidget/features/catalog.py`。原始版权声明、Required Notice 与许可证全文见 `THIRD_PARTY_NOTICES.md`。
- **Chakra Petch 字体**：`程序\字体\ChakraPetch-Bold.ttf` 的版权声明为 `Copyright 2018 The Chakra Petch Project Authors`（[Chakra Petch 项目](https://github.com/m4rc1e/Chakra-Petch.git)），采用 **SIL Open Font License 1.1**；许可证全文见 `程序\字体\OFL.txt`，并已在 `THIRD_PARTY_NOTICES.md` 中登记。字体许可仅适用于该字体资源。

---

## 九、公开发布说明与反馈

- **支持平台**：Windows 10/11 x64；Python 3.11 或更高版本（64 位）。
- **运行测试**：首次正常启动程序时会自动创建 `用户数据\` 目录（用于运行时配置与历史数据，不提交到版本库）；若直接从未启动过的全新源码副本运行测试，请先创建空的 `用户数据\` 目录，再安装开发依赖并执行测试。默认配置会排除标记为 `real_data` 的真实数据 / 真实音频集成测试，请勿在公开环境启用真实数据测试。

  ```powershell
  New-Item -ItemType Directory -Force 用户数据
  .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
  .\.venv\Scripts\python.exe -m pytest -q
  ```

- **自行打包**：先安装开发依赖，再执行打包脚本；产物为 `程序\PulseHUD.exe` 和根目录固定启动器 `PulseHUD.exe`。

  ```powershell
  .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
  .\.venv\Scripts\python.exe tools\build_exe.py
  ```

- **已知限制**：详见第七节；设备实际测试与协议兼容性说明详见第三节；HRV 为趋势参考，不能替代医疗设备。

  **健康数据免责声明**

  本程序仅用于个人心率及相关生理指标的日常观察、记录与趋势参考，不属于医疗器械，未经医疗用途验证。程序显示的心率、HRV 及相关状态评估结果可能受到设备精度、数据采集条件、算法估算和信号质量等因素影响，不保证相关数据及分析结果的准确性、完整性、连续性或医学有效性。

  尤其是基于 BPM 序列估算的 HRV 数据，仅供趋势观察，不应视为真实 RR 间期测量结果或医学检测数据。

  本程序提供的信息不能替代专业医疗设备的测量、医生的诊断或医疗建议，不得用于疾病诊断、治疗决策或紧急医疗判断。如出现身体不适或异常症状，请及时寻求专业医疗帮助。

- **Bug 或功能建议**：公开 GitHub 仓库建立后，请通过仓库 Issues 提交，并附 Windows 版本、Python 版本、复现步骤、相关日志或截图。提交前请移除真实设备地址、授权文件、健康数据、音乐文件等隐私信息；公开仓库尚未建立时，请通过项目维护者后续公布的渠道反馈。
