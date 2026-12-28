"""路径解析：PulseHUD 使用独立的「程序 / 用户数据」目录布局。

项目根目录（PulseHUD/）：
  用户数据\\        background.ini / position.ini / global_presets.json / 音乐\\ / 自定义图案与背景
  程序\\            程序资源区：PulseHUD.exe + 字体\\（更新时整包替换）
  PulseHUD.exe      根目录固定启动器（只负责拉起 程序\\ 里的核心 exe，更新不用换）

定位规则：从当前模块（打包后为 exe 所在目录）开始向上找同时带有
「用户数据」的目录作为 AppRoot；因此源码运行与打包 exe 运行共用同一份 用户数据。
也可以用环境变量 HEARTWIDGET_ROOT 显式指定根目录。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ENV_ROOT = "HEARTWIDGET_ROOT"


def _start_path() -> Path:
    """源码运行时从本文件出发；PyInstaller 冻结运行时从 exe 所在目录出发。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve()


def _fallback_root() -> Path:
    """找不到 用户数据 时的确定性回退：程序自身所在目录，不依赖启动时的 CWD。"""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        # 核心 exe 位于 程序\ 时，根目录是它的上级
        return exe_dir.parent if exe_dir.name == "程序" else exe_dir
    return Path(__file__).resolve().parent.parent


def find_app_root(start: Path | str | None = None) -> Path:
    """定位 Python 版的根目录（包含 用户数据 的目录）。"""
    env = os.environ.get(ENV_ROOT)
    if env:
        env_path = Path(env).expanduser()
        # 只接受已存在的绝对路径，避免相对环境变量随 CWD 漂移
        if env_path.is_absolute() and env_path.is_dir():
            return env_path.resolve()
    p = Path(start).resolve() if start is not None else _start_path()
    candidates = [p, *p.parents] if p.is_dir() else [p.parent, *p.parents]
    for parent in candidates:
        if (parent / "用户数据").is_dir():
            return parent
    return _fallback_root()


def _root(root: Path | str | None) -> Path:
    return Path(root) if root is not None else find_app_root()


def data_dir(root: Path | str | None = None) -> Path:
    """用户数据目录（与 C# 的 Widget.DataDir 相同）。"""
    return _root(root) / "用户数据"


def fonts_dir(root: Path | str | None = None) -> Path:
    """字体目录（程序\\字体，与 C# 的 BaseDirectory\\字体 相同）。"""
    return _root(root) / "程序" / "字体"


def position_file(root: Path | str | None = None) -> Path:
    """position.ini：窗口坐标 / 锁定状态 / 上次连接的手环地址。"""
    return data_dir(root) / "position.ini"


def background_file(root: Path | str | None = None) -> Path:
    """background.ini：全部样式与功能配置（上层接入时由配置模块读写）。"""
    return data_dir(root) / "background.ini"


def global_presets_file(root: Path | str | None = None) -> Path:
    """整体预设（0 档自动保存 + 1~5 档手动预设）：独立于 background.ini 保存。"""
    return data_dir(root) / "global_presets.json"


def aux_appearance_file(root: Path | str | None = None) -> Path:
    """辅助窗口统一外观配置：用户数据\\aux_appearance.json（独立于 background.ini）。"""
    return data_dir(root) / "aux_appearance.json"


def music_dir(root: Path | str | None = None) -> Path:
    """区间音乐目录：用户数据\\音乐\\{巡航,同调,过载,临界,爆星,...}。"""
    return data_dir(root) / "音乐"


def feature_config_file(root: Path | str | None = None) -> Path:
    """监测面板功能开关与参数：用户数据\\monitor_features.json。"""
    return data_dir(root) / "monitor_features.json"


def monitor_panel_file(root: Path | str | None = None) -> Path:
    """监测面板展示模式（简洁模式 / 世界树模式）：用户数据\\monitor_panel.json。"""
    return data_dir(root) / "monitor_panel.json"


def activity_timeline_file(root: Path | str | None = None) -> Path:
    """动态识别每日时间线（开始/结束识别、缺失未采样段、每日更新时间）：用户数据\\activity_timeline.json。"""
    return data_dir(root) / "activity_timeline.json"


def connect_sessions_file(root: Path | str | None = None) -> Path:
    """连接会话日志（每次蓝牙连接的起止时间 / 断开原因 / 断开时长 / 期间有效键鼠操作时长）：用户数据\\connect_sessions.json。"""
    return data_dir(root) / "connect_sessions.json"


def sedentary_log_file(root: Path | str | None = None) -> Path:
    """智能久坐提醒每日记录（键鼠连续使用估算的久坐段 / 提醒次数 / 今日忽略）：用户数据\\sedentary_log.json。"""
    return data_dir(root) / "sedentary_log.json"


def hrv_daily_file(root: Path | str | None = None) -> Path:
    """实时 HRV 每日累计（有效统计时长 / 各指标累计和与计数）：用户数据\\hrv_daily.json。"""
    return data_dir(root) / "hrv_daily.json"


def world_tree_style_file(root: Path | str | None = None) -> Path:
    """世界树样式设置（样式 / 粒子密度 / 3D 景深 / 动效速度）：用户数据\\world_tree.json。"""
    return data_dir(root) / "world_tree.json"


def health_db_file(root: Path | str | None = None) -> Path:
    """健康数据 SQLite 数据库：用户数据\\health_data.sqlite3。"""
    return data_dir(root) / "health_data.sqlite3"


def reports_dir(root: Path | str | None = None) -> Path:
    """每日/单局 HTML 报告目录：用户数据\\报告。"""
    return data_dir(root) / "报告"


def license_file(root: Path | str | None = None) -> Path:
    """离线授权文件：用户数据\\license.key（导入授权时写入这里）。"""
    return data_dir(root) / "license.key"