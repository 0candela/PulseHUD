"""background.ini 读写——字段名、默认值、解析规则与 C# V17 的 BgCfg / LoadBgCfg 完全兼容。

直接读写 用户数据\\background.ini，与 C# 版共用同一份配置：C# 写过的文件 Python 版能读，
Python 版保存后 C# 版也能读。颜色统一用 8 位大写 "AARRGGBB" 字符串（与 ColorHex 输出一致）。
"""

from __future__ import annotations

import copy
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .digit_fx import (
    DIGIT_FX_ATTR_BY_KEY,
    DIGIT_FX_FILE_KEYS,
    DIGIT_FX_PARAMS,
    DIGIT_FX_PARAM_BY_ATTR,
    clamp_digit_fx_value,
)

DEFAULT_ZONE_NAMES = ("巡航", "同调", "过载", "临界", "爆星")
DEFAULT_ZONE_MUSIC = ("", "", "雨爱DJ.mp3", "Borderline.mp2", "拉海洛之心.mp3")

DEFAULT_C1 = "FF050914"
DEFAULT_C2 = "FF0C112C"
DEFAULT_C3 = "FF09081A"
DEFAULT_FONT1 = "FF38E8FF"
DEFAULT_FONT2 = "FFF472B6"

# 主界面边框样式（10 席，与「背景材质」同款卡片位）——索引即持久化值 framestyle
FRAME_STYLE_NAMES = (
    "原版玻璃", "极简发丝", "冰晶棱镜", "暖金琉璃", "赛博霓虹",
    "毛玻璃", "黑曜金属", "樱花粉雾", "极光幻彩", "暗夜鎏金",
)
FRAME_STYLE_COUNT = len(FRAME_STYLE_NAMES)

# 全局亮度作用页面位掩码（brightnessscopes）：1=主页面，2=设置页面，4=功能页面，7=全部
BRIGHTNESS_SCOPE_MAIN = 1
BRIGHTNESS_SCOPE_SETTINGS = 2
BRIGHTNESS_SCOPE_FEATURE = 4
BRIGHTNESS_SCOPES_ALL = BRIGHTNESS_SCOPE_MAIN | BRIGHTNESS_SCOPE_SETTINGS | BRIGHTNESS_SCOPE_FEATURE


def clamp_brightness_scopes(value, default: int = BRIGHTNESS_SCOPES_ALL) -> int:
    """把亮度作用页面位掩码钳到 0..7；非法值用 default（默认 7=全部页面）。"""
    try:
        v = int(value)
    except (TypeError, ValueError):
        return default
    return max(0, min(BRIGHTNESS_SCOPES_ALL, v))


def _parse_bool(text: str, default: bool = True) -> bool:
    t = text.strip()
    if t == "":
        return default
    return t != "0" and t.lower() != "false"


def _parse_int(text: str, default: int = 0) -> int:
    try:
        return int(text.strip())
    except (ValueError, AttributeError):
        return default


def _parse_angle(text: str, default: int) -> int:
    try:
        return int(text.strip()) % 360
    except (ValueError, AttributeError):
        return default


def _backup_path(path: str | Path) -> Path:
    p = Path(path)
    return p.with_name(p.name + ".bak")


def parse_argb(text: str, default: str) -> str:
    """接受 FF050914 / #050914 / 0xAARRGGBB；统一返回大写 8 位 AARRGGBB。"""
    try:
        s = text.strip().lstrip("#")
        if s.lower().startswith("0x"):
            s = s[2:]
        value = int(s, 16)
        if len(s) <= 6:
            value |= 0xFF000000
        return f"{value & 0xFFFFFFFF:08X}"
    except (ValueError, AttributeError):
        return default


@dataclass
class BgCfg:
    # —— 背景 / 幻域投影 ——
    mode: str = "color"               # "color" 背景色(背景材质) | "gradient" 渐变 | "image" 自定义图片
    c1: str = DEFAULT_C1
    c2: str = DEFAULT_C2
    c3: str = DEFAULT_C3
    angle: int = 35
    bg_opacity: int = 100              # 0..100 背景色/渐变整体不透明度百分比
    brightness: int = 100              # 0..200 全局亮度百分比（100=原始亮度；0..100 压暗，100..200 软件提亮）
    brightness_scopes: int = BRIGHTNESS_SCOPES_ALL  # 作用页面位掩码：1 主页面 / 2 设置页面 / 4 功能页面；0=全部按 100%
    frame_on: bool = True              # 旧版外框开关（兼容旧配置；新样式面板统一以 frame_style 选择）
    frame_style: int = 0               # 主界面边框样式 0..9（见 FRAME_STYLE_NAMES）
    frame_sync_settings: bool = False  # 「设置」开关：设置面板跟随主界面边框样式
    frame_sync_panel: bool = False     # 「功能设置」开关：监测面板/任务模式页跟随主界面边框样式
    image: str = ""
    bgstyle: int = 0                   # 0 默认 / 1 玻璃 / 2 金属 / 3 碳纤维 / 4 珠光
    wave: int = 0                      # 波形线样式 0..5
    soundwave_style: int = 0           # 主界面声波律动样式 0..5
    # —— 设备名称 / 状态圆点（显示层，可在设置页直接编辑） ——
    device_name: str = ""              # 自定义设备名称（允许为空=留白）；device_name_custom=False 时跟随实际设备名
    device_name_custom: bool = False   # 是否启用自定义设备名称
    dot_show: bool = True              # 左上角状态圆点是否显示
    dot_color: str = "FF35D07F"        # 状态圆点颜色（AARRGGBB，默认原版绿）
    # —— 底色样式（背景底色叠加纹样，不透明度管理；默认蜂巢网格 30%） ——
    base_style: int = 0                # 0..5：蜂巢网格/赛博方格/电路蚀刻/菱形晶格/点阵光幕/等高波纹
    base_opacity: int = 30             # 0..100 不透明度百分比
    # —— 字体 / 霓虹光谱 ——
    font1: str = DEFAULT_FONT1
    font2: str = DEFAULT_FONT2
    fontangle: int = 0
    fontstyle: int = 0                 # 0..5 六档字体
    # —— 霓虹光谱 · 数字特效（叠加在 BPM 数字上；默认流光掠影开启） ——
    digit_fx_on: bool = True           # 数字特效总开关
    digit_fx_style: int = 0            # 0..5：流光掠影/名牌高光/霓虹呼吸/镭射扫描/星尘闪烁/电光故障
    digit_fx_digit_opacity: int = 100  # 数字整体不透明度 0..100%
    digit_fx_opacity: int = 100        # 特效层不透明度 0..100%
    digit_fx_strength: int = 100       # 特效强度 0..100%
    digit_fx_contrast: int = 100       # 对比度 0..200%
    digit_fx_brightness: int = 100     # 亮度 0..200%
    digit_fx_saturation: int = 100     # 饱和度 0..200%
    digit_fx_hue: int = 0              # 色相偏移 0..360°
    digit_fx_glow: int = 75            # 发光强度 0..100%
    digit_fx_spread: int = 55          # 光晕范围 0..100%
    digit_fx_softness: int = 35        # 柔化 0..100%
    digit_fx_band: int = 60            # 光带宽度 0..100%
    digit_fx_angle: int = 35           # 特效角度 0..360°
    digit_fx_speed: int = 100          # 动画速度 10..300%（100=1.00×）
    # —— 心脏 / 灵魂同步率 ——
    heart: str = ""                    # ""=默认；preset:xxx 预设（preset:3d=3D 心脏）；其它=自定义图片相对路径
    heart3d: str = ""                  # 3D 心脏 GLB 模型路径（空=内置 3D 心脏）
    heart3d_scale: int = 12            # 3D 心脏心跳跳动幅度（%）
    heart3d_theme: str = "zone"        # 3D 心脏配色：zone/cyan/violet/rose/crimson/ember/gold/emerald/ice/rainbow/custom
    heart3d_color: str = "FF38E8FF"    # 自选颜色（AARRGGBB，theme=custom 时生效）
    heart3d_color_mode: str = "solid"  # 3D 配色模式：solid 固定颜色 / gradient 渐变
    heart3d_g1: str = "FF38E8FF"       # 渐变起始色
    heart3d_g2: str = "FFA878F8"       # 渐变中间色
    heart3d_g3: str = "FFF472B6"       # 渐变结束色
    heart3d_gangle: int = 35           # 渐变角度 0..360
    heart3d_motion: str = "spin"       # 动态轨迹：spin/sway/float/breathe/beat/orbit/bounce/wave/tilt/spiral
    heart3d_speed: str = "1.0"         # 动态速度：0.5/1.0/1.5/2.0
    heart3d_fx: str = "glow"           # 发光特效：none/glow/neon/holo/glitch
    heart3d_particles: int = 120       # 3D 心脏周围心率驱动粒子数上限（0=关闭）
    # —— 音乐 / 神经链路 ——
    music: bool = True
    musiclogic: int = 0
    hotkey: str = "Ctrl+Alt+P"
    engine: bool = True
    decor: bool = True
    decor_on: list[bool] = field(default_factory=lambda: [True, True, True, False, False, False, False, False, False, False])
    zone_music: list[str] = field(default_factory=lambda: list(DEFAULT_ZONE_MUSIC))
    zone_on: list[bool] = field(default_factory=lambda: [True] * 5)
    zone_loop: list[bool] = field(default_factory=lambda: [True] * 5)
    zone_names: list[str] = field(default_factory=lambda: list(DEFAULT_ZONE_NAMES))
    custom_bpm: list[int] = field(default_factory=lambda: [0] * 5)
    custom_music: list[str] = field(default_factory=lambda: [""] * 5)
    diy_dir: list[str] = field(default_factory=lambda: [""] * 5)
    # —— 预设（V12）：bgp0..4 / lnkp0..4 ——
    bgp_on: list[bool] = field(default_factory=lambda: [False] * 5)
    bgp_mode: list[str] = field(default_factory=lambda: [""] * 5)
    bgp_style: list[int] = field(default_factory=lambda: [0] * 5)
    bgp_c1: list[str] = field(default_factory=lambda: [""] * 5)
    bgp_c2: list[str] = field(default_factory=lambda: [""] * 5)
    bgp_c3: list[str] = field(default_factory=lambda: [""] * 5)
    bgp_angle: list[int] = field(default_factory=lambda: [0] * 5)
    bgp_image: list[str] = field(default_factory=lambda: [""] * 5)
    lnkp_on: list[bool] = field(default_factory=lambda: [False] * 5)
    lnkp_decor: list[bool] = field(default_factory=lambda: [False] * 5)
    lnkp_mask: list[int] = field(default_factory=lambda: [0] * 5)
    lnkp_wave: list[int] = field(default_factory=lambda: [0] * 5)
    # —— 霓虹光谱（字体）预设：fntp0..4 ——
    fntp_on: list[bool] = field(default_factory=lambda: [False] * 5)
    fntp_c1: list[str] = field(default_factory=lambda: [""] * 5)
    fntp_c2: list[str] = field(default_factory=lambda: [""] * 5)
    fntp_angle: list[int] = field(default_factory=lambda: [0] * 5)
    fntp_style: list[int] = field(default_factory=lambda: [0] * 5)
    fntp_fx: list[str] = field(default_factory=lambda: [""] * 5)  # v1:on,style,params...（旧预设为空=未记录）
    # —— 未识别键原样保留，保存时写回 ——
    extra: dict[str, str] = field(default_factory=dict)

    # ------------------------------------------------------------------
    def clone(self) -> "BgCfg":
        return copy.deepcopy(self)

    def copy_from(self, other: "BgCfg") -> None:
        """原地覆盖全部字段（供共享草稿引用的整体预设恢复使用）。"""
        for f in self.__dataclass_fields__.values():
            setattr(self, f.name, copy.deepcopy(getattr(other, f.name)))

    def reset_visual_defaults(self) -> None:
        """对应设置弹窗「恢复默认」：背景、字体渐变、心脏、全息装饰、DIY 档位复位；
        不重置区间音乐（music0~4）与区间音乐开关（zoneon0~4）及档位名。"""
        self.mode = "color"
        self.c1, self.c2, self.c3 = DEFAULT_C1, DEFAULT_C2, DEFAULT_C3
        self.angle = 35
        self.bg_opacity = 100
        self.brightness = 100
        self.brightness_scopes = BRIGHTNESS_SCOPES_ALL
        self.frame_on = True
        self.frame_style = 0
        self.frame_sync_settings = False
        self.frame_sync_panel = False
        self.image = ""
        self.bgstyle = 0
        self.wave = 0
        self.soundwave_style = 0
        self.device_name = ""
        self.device_name_custom = False
        self.dot_show = True
        self.dot_color = "FF35D07F"
        self.base_style = 0
        self.base_opacity = 30
        self.font1, self.font2, self.fontangle = DEFAULT_FONT1, DEFAULT_FONT2, 0
        self.fontstyle = 0
        self.digit_fx_on = True
        self.digit_fx_style = 0
        for _p in DIGIT_FX_PARAMS:
            setattr(self, _p.attr, _p.default)
        self.heart = ""
        self.heart3d = ""
        self.heart3d_scale = 12
        self.heart3d_theme = "zone"
        self.heart3d_color = "FF38E8FF"
        self.heart3d_color_mode = "solid"
        self.heart3d_g1 = "FF38E8FF"
        self.heart3d_g2 = "FFA878F8"
        self.heart3d_g3 = "FFF472B6"
        self.heart3d_gangle = 35
        self.heart3d_motion = "spin"
        self.heart3d_speed = "1.0"
        self.heart3d_fx = "glow"
        self.heart3d_particles = 120
        self.decor = True
        self.decor_on = [True, True, True, False, False, False, False, False, False, False]
        self.custom_bpm = [0] * 5
        self.custom_music = [""] * 5

    def zone_name(self, i: int) -> str:
        try:
            n = self.zone_names[i].strip()
            return n or DEFAULT_ZONE_NAMES[i]
        except (IndexError, AttributeError):
            return DEFAULT_ZONE_NAMES[i]

    # ------------------------------------------------------------------
    @classmethod
    def from_lines(cls, text: str) -> "BgCfg":
        cfg = cls()
        raw_text = str(text or "")
        has_new_sync_keys = False
        for raw in raw_text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip().lower()
            value = value.strip()
            if key in ("framesyncset", "framesyncpanel"):
                has_new_sync_keys = True
            if not cls._apply(cfg, key, value):
                cfg.extra[key] = value
        # 兼容旧版单一「同步所有页面」键 framesync：仅当新双开关键都不存在时，
        # 才把它迁移为两个开关同时开启；一旦写入了新键，旧键不再覆盖新选择。
        if not has_new_sync_keys:
            for raw in raw_text.splitlines():
                line = raw.strip()
                if line.lower().startswith("framesync=") and "=" in line:
                    legacy = _parse_bool(line.split("=", 1)[1].strip(), False)
                    cfg.frame_sync_settings = legacy
                    cfg.frame_sync_panel = legacy
                    break
        return cfg

    @classmethod
    def load(cls, path: str | Path) -> "BgCfg":
        p = Path(path)
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return cls()
        return cls.from_lines(text)

    @staticmethod
    def _looks_like_config(text: str) -> bool:
        # 正常写出的配置一定含 mode= 键；用于识别空文件/被截断/乱码的主配置
        return any(ln.strip().lower().startswith("mode=") for ln in text.splitlines())

    @classmethod
    def load_or_recover(cls, path: str | Path) -> "BgCfg":
        """读取配置；若主文件缺失/为空/被截断，则自动从最近一次保存的 .bak 备份恢复。"""
        p = Path(path)
        bak = _backup_path(p)
        try:
            raw = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            raw = ""
        if cls._looks_like_config(raw):
            return cls.load(p)
        if bak.is_file():
            try:
                bak_raw = bak.read_text(encoding="utf-8", errors="ignore")
                if cls._looks_like_config(bak_raw):
                    return cls.load(bak)
            except OSError:
                pass
        return cls.load(p) if raw else cls()

    @staticmethod
    def _apply(cfg: "BgCfg", key: str, value: str) -> bool:
        if key.startswith("bgp") and len(key) >= 5 and key[3].isdigit():
            pi = int(key[3])
            fld = key[4:]
            if 0 <= pi < 5:
                if fld == "on":
                    cfg.bgp_on[pi] = _parse_bool(value, False)
                elif fld == "mode":
                    cfg.bgp_mode[pi] = (
                        "" if not value else
                        ("image" if value == "image" else ("color" if value == "color" else "gradient"))
                    )
                elif fld == "style":
                    cfg.bgp_style[pi] = max(0, min(4, _parse_int(value, 0)))
                elif fld == "c1":
                    cfg.bgp_c1[pi] = value
                elif fld == "c2":
                    cfg.bgp_c2[pi] = value
                elif fld == "c3":
                    cfg.bgp_c3[pi] = value
                elif fld == "angle":
                    cfg.bgp_angle[pi] = _parse_angle(value, 0)
                elif fld == "image":
                    cfg.bgp_image[pi] = value
                else:
                    return False
                return True
        if key.startswith("lnkp") and len(key) >= 6 and key[4].isdigit():
            pi = int(key[4])
            fld = key[5:]
            if 0 <= pi < 5:
                if fld == "on":
                    cfg.lnkp_on[pi] = _parse_bool(value, False)
                elif fld == "decor":
                    cfg.lnkp_decor[pi] = _parse_bool(value, True)
                elif fld == "mask":
                    cfg.lnkp_mask[pi] = max(0, min(1023, _parse_int(value, 0)))
                elif fld == "wave":
                    cfg.lnkp_wave[pi] = max(0, min(5, _parse_int(value, 0)))
                else:
                    return False
                return True
        if key.startswith("fntp") and len(key) >= 6 and key[4].isdigit():
            pi = int(key[4])
            fld = key[5:]
            if 0 <= pi < 5:
                if fld == "on":
                    cfg.fntp_on[pi] = _parse_bool(value, False)
                elif fld == "c1":
                    cfg.fntp_c1[pi] = value
                elif fld == "c2":
                    cfg.fntp_c2[pi] = value
                elif fld == "angle":
                    cfg.fntp_angle[pi] = _parse_angle(value, 0)
                elif fld == "style":
                    cfg.fntp_style[pi] = max(0, min(5, _parse_int(value, 0)))
                elif fld == "fx":
                    cfg.fntp_fx[pi] = value
                else:
                    return False
                return True

        if key in DIGIT_FX_ATTR_BY_KEY:
            attr = DIGIT_FX_ATTR_BY_KEY[key]
            if attr == "digit_fx_on":
                cfg.digit_fx_on = _parse_bool(value, True)
            elif attr == "digit_fx_style":
                cfg.digit_fx_style = clamp_digit_fx_value(
                    attr, _parse_int(value, 0))
            else:
                spec = DIGIT_FX_PARAM_BY_ATTR[attr]
                cfg_val = _parse_int(value, spec.default)
                setattr(cfg, attr, max(spec.lo, min(spec.hi, cfg_val)))
            return True

        if key.startswith("decor") and len(key) == 6 and key[5].isdigit():
            i = int(key[5])
            if 0 <= i < 10:
                cfg.decor_on[i] = _parse_bool(value, True)
                return True
        if key.startswith("zoneon") and len(key) == 7 and key[6].isdigit():
            i = int(key[6])
            if 0 <= i < 5:
                cfg.zone_on[i] = _parse_bool(value, True)
                return True
        if key.startswith("loop") and len(key) == 5 and key[4].isdigit():
            i = int(key[4])
            if 0 <= i < 5:
                cfg.zone_loop[i] = _parse_bool(value, True)
                return True
        if key.startswith("music") and len(key) == 6 and key[5].isdigit():
            i = int(key[5])
            if 0 <= i < 5:
                cfg.zone_music[i] = value
                return True
        if key.startswith("zonename") and len(key) == 9 and key[8].isdigit():
            i = int(key[8])
            if 0 <= i < 5 and value:
                cfg.zone_names[i] = value
                return True
        if key.startswith("custombpm") and len(key) == 10 and key[9].isdigit():
            i = int(key[9])
            if 0 <= i < 5:
                cfg.custom_bpm[i] = max(0, min(250, _parse_int(value, 0)))
                return True
        if key.startswith("custommusic") and len(key) == 12 and key[11].isdigit():
            i = int(key[11])
            if 0 <= i < 5:
                cfg.custom_music[i] = value
                return True
        if key.startswith("diydir") and len(key) == 7 and key[6].isdigit():
            i = int(key[6])
            if 0 <= i < 5:
                cfg.diy_dir[i] = value
                return True

        if key == "mode":
            cfg.mode = "image" if value == "image" else ("color" if value == "color" else "gradient")
        elif key == "bgstyle":
            v = _parse_int(value, 0)
            cfg.bgstyle = v if 0 <= v <= 4 else 0
        elif key == "c1":
            cfg.c1 = parse_argb(value, cfg.c1)
        elif key == "c2":
            cfg.c2 = parse_argb(value, cfg.c2)
        elif key == "c3":
            cfg.c3 = parse_argb(value, cfg.c3)
        elif key == "angle":
            cfg.angle = _parse_angle(value, cfg.angle)
        elif key == "bgopacity":
            cfg.bg_opacity = max(0, min(100, _parse_int(value, 100)))
        elif key == "brightness":
            cfg.brightness = max(0, min(200, _parse_int(value, 100)))
        elif key == "brightnessscopes":
            cfg.brightness_scopes = clamp_brightness_scopes(value)
        elif key == "frameon":
            cfg.frame_on = _parse_bool(value, True)
        elif key == "framestyle":
            cfg.frame_style = max(0, min(FRAME_STYLE_COUNT - 1, _parse_int(value, 0)))
            cfg.frame_on = True
        elif key in ("framesync", "framesyncset", "framesyncpanel"):
            # framesync 为旧版单开关兼容键，仅由 from_lines 在无新键时迁移
            if key == "framesyncset":
                cfg.frame_sync_settings = _parse_bool(value, False)
            elif key == "framesyncpanel":
                cfg.frame_sync_panel = _parse_bool(value, False)
            return True
        elif key == "image":
            cfg.image = value
        elif key == "music":
            cfg.music = _parse_bool(value, True)
        elif key == "musiclogic":
            cfg.musiclogic = 1 if value in ("1", "true", "True") else 0
        elif key == "hotkey":
            if value:
                cfg.hotkey = value
        elif key == "wave":
            v = _parse_int(value, 0)
            cfg.wave = v if 0 <= v <= 5 else 0
        elif key == "soundwavestyle":
            cfg.soundwave_style = max(0, min(5, _parse_int(value, 0)))
        elif key == "devicename":
            cfg.device_name = value[:48]
        elif key == "devicecustom":
            cfg.device_name_custom = _parse_bool(value, False)
        elif key == "dotshow":
            cfg.dot_show = _parse_bool(value, True)
        elif key == "dotcolor":
            cfg.dot_color = parse_argb(value, "FF35D07F")
        elif key == "basestyle":
            cfg.base_style = max(0, min(5, _parse_int(value, 0)))
        elif key == "baseopacity":
            cfg.base_opacity = max(0, min(100, _parse_int(value, 30)))
        elif key == "engine":
            cfg.engine = _parse_bool(value, True)
        elif key == "decor":
            cfg.decor = _parse_bool(value, True)
        elif key == "font1":
            cfg.font1 = parse_argb(value, cfg.font1)
        elif key == "font2":
            cfg.font2 = parse_argb(value, cfg.font2)
        elif key == "fontangle":
            cfg.fontangle = _parse_angle(value, cfg.fontangle)
        elif key == "fontstyle":
            cfg.fontstyle = max(0, min(5, _parse_int(value, 0)))
        elif key == "heart":
            cfg.heart = value
        elif key == "heart3d":
            cfg.heart3d = value
        elif key == "heart3dscale":
            cfg.heart3d_scale = max(2, min(40, _parse_int(value, 12)))
        elif key == "heart3dtheme":
            themes = ("zone", "cyan", "violet", "rose", "crimson", "ember", "gold",
                      "emerald", "ice", "rainbow", "custom")
            cfg.heart3d_theme = value if value in themes else "zone"
        elif key == "heart3dcolor":
            cfg.heart3d_color = parse_argb(value, "FF38E8FF")
        elif key == "heart3dcolormode":
            cfg.heart3d_color_mode = value if value in ("solid", "gradient") else "solid"
        elif key == "heart3dg1":
            cfg.heart3d_g1 = parse_argb(value, "FF38E8FF")
        elif key == "heart3dg2":
            cfg.heart3d_g2 = parse_argb(value, "FFA878F8")
        elif key == "heart3dg3":
            cfg.heart3d_g3 = parse_argb(value, "FFF472B6")
        elif key == "heart3dgangle":
            cfg.heart3d_gangle = _parse_angle(value, 35)
        elif key == "heart3dmotion":
            cfg.heart3d_motion = value if value in (
                "spin", "sway", "float", "breathe", "beat",
                "orbit", "bounce", "wave", "tilt", "spiral",
            ) else "spin"
        elif key == "heart3dspeed":
            cfg.heart3d_speed = value if value in ("0.5", "1.0", "1.5", "2.0") else "1.0"
        elif key == "heart3dfx":
            cfg.heart3d_fx = value if value in ("none", "glow", "neon", "holo", "glitch") else "glow"
        elif key == "heart3dparticles":
            cfg.heart3d_particles = max(0, min(400, _parse_int(value, 120)))
        else:
            return False
        return True

    # ------------------------------------------------------------------
    def to_lines(self) -> list[str]:
        c = self
        lines = [
            f"mode={c.mode}",
            f"c1={c.c1}", f"c2={c.c2}", f"c3={c.c3}", f"angle={c.angle}", f"image={c.image}",
            f"font1={c.font1}", f"font2={c.font2}", f"fontangle={c.fontangle}", f"fontstyle={c.fontstyle}",
            f"heart={c.heart}",
        ]
        # 3D 心脏扩展字段：默认值不写，保持与 C# 版 background.ini 键集合兼容
        if c.heart3d:
            lines.append(f"heart3d={c.heart3d}")
        if int(c.heart3d_scale) != 12:
            lines.append(f"heart3dscale={int(c.heart3d_scale)}")
        if c.heart3d_theme != "zone":
            lines.append(f"heart3dtheme={c.heart3d_theme}")
        if c.heart3d_color.upper() != "FF38E8FF":
            lines.append(f"heart3dcolor={c.heart3d_color.upper()}")
        if c.heart3d_color_mode != "solid":
            lines.append(f"heart3dcolormode={c.heart3d_color_mode}")
        if c.heart3d_g1.upper() != "FF38E8FF":
            lines.append(f"heart3dg1={c.heart3d_g1.upper()}")
        if c.heart3d_g2.upper() != "FFA878F8":
            lines.append(f"heart3dg2={c.heart3d_g2.upper()}")
        if c.heart3d_g3.upper() != "FFF472B6":
            lines.append(f"heart3dg3={c.heart3d_g3.upper()}")
        if int(c.heart3d_gangle) != 35:
            lines.append(f"heart3dgangle={int(c.heart3d_gangle)}")
        if c.heart3d_motion != "spin":
            lines.append(f"heart3dmotion={c.heart3d_motion}")
        if str(c.heart3d_speed) != "1.0":
            lines.append(f"heart3dspeed={c.heart3d_speed}")
        if c.heart3d_fx != "glow":
            lines.append(f"heart3dfx={c.heart3d_fx}")
        if int(c.heart3d_particles) != 120:
            lines.append(f"heart3dparticles={int(c.heart3d_particles)}")
        if int(c.soundwave_style) != 0:
            lines.append(f"soundwavestyle={int(c.soundwave_style)}")
        if c.device_name_custom:
            lines.append("devicecustom=1")
            lines.append(f"devicename={c.device_name}")
        if not c.dot_show:
            lines.append("dotshow=0")
        if c.dot_color.upper() != "FF35D07F":
            lines.append(f"dotcolor={c.dot_color.upper()}")
        if int(c.base_style) != 0:
            lines.append(f"basestyle={int(c.base_style)}")
        if int(c.base_opacity) != 30:
            lines.append(f"baseopacity={int(c.base_opacity)}")
        if int(getattr(c, "bg_opacity", 100)) != 100:
            lines.append(f"bgopacity={int(c.bg_opacity)}")
        if int(getattr(c, "brightness", 100)) != 100:
            lines.append(f"brightness={int(c.brightness)}")
        _scopes = clamp_brightness_scopes(getattr(c, "brightness_scopes", BRIGHTNESS_SCOPES_ALL))
        if _scopes != BRIGHTNESS_SCOPES_ALL:
            lines.append(f"brightnessscopes={_scopes}")
        if not bool(getattr(c, "frame_on", True)):
            lines.append("frameon=0")
        if int(getattr(c, "frame_style", 0)) != 0:
            lines.append(f"framestyle={int(c.frame_style)}")
        if bool(getattr(c, "frame_sync_settings", False)):
            lines.append("framesyncset=1")
        if bool(getattr(c, "frame_sync_panel", False)):
            lines.append("framesyncpanel=1")
        if not bool(getattr(c, "digit_fx_on", True)):
            lines.append(f"{DIGIT_FX_FILE_KEYS['digit_fx_on']}=0")
        if int(getattr(c, "digit_fx_style", 0)) != 0:
            lines.append(f"{DIGIT_FX_FILE_KEYS['digit_fx_style']}={clamp_digit_fx_value('digit_fx_style', c.digit_fx_style)}")
        for _p in DIGIT_FX_PARAMS:
            _v = clamp_digit_fx_value(_p.attr, getattr(c, _p.attr, _p.default))
            if _v != _p.default:
                lines.append(f"{DIGIT_FX_FILE_KEYS[_p.attr]}={_v}")
        lines += [
            f"music={1 if c.music else 0}", f"musiclogic={c.musiclogic}", f"hotkey={c.hotkey}",
            f"wave={c.wave}", f"bgstyle={c.bgstyle}",
            f"engine={1 if c.engine else 0}", f"decor={1 if c.decor else 0}",
        ]
        for i in range(5):
            lines.append(f"music{i}={c.zone_music[i]}")
        for i in range(5):
            lines.append(f"zoneon{i}={1 if c.zone_on[i] else 0}")
        for i in range(5):
            lines.append(f"loop{i}={1 if c.zone_loop[i] else 0}")
        for i in range(5):
            lines.append(f"zonename{i}={c.zone_names[i]}")
        for i in range(10):
            lines.append(f"decor{i}={1 if c.decor_on[i] else 0}")
        for i in range(5):
            lines.append(f"custombpm{i}={c.custom_bpm[i]}")
        for i in range(5):
            lines.append(f"custommusic{i}={c.custom_music[i]}")
        for i in range(5):
            lines.append(f"diydir{i}={c.diy_dir[i]}")
        for i in range(5):
            lines.append(f"bgp{i}on={1 if c.bgp_on[i] else 0}")
            if c.bgp_mode[i]:
                lines.append(f"bgp{i}mode={c.bgp_mode[i]}")
            if c.bgp_style[i]:
                lines.append(f"bgp{i}style={c.bgp_style[i]}")
            if c.bgp_c1[i]:
                lines.append(f"bgp{i}c1={c.bgp_c1[i]}")
            if c.bgp_c2[i]:
                lines.append(f"bgp{i}c2={c.bgp_c2[i]}")
            if c.bgp_c3[i]:
                lines.append(f"bgp{i}c3={c.bgp_c3[i]}")
            if c.bgp_angle[i]:
                lines.append(f"bgp{i}angle={c.bgp_angle[i]}")
            if c.bgp_image[i]:
                lines.append(f"bgp{i}image={c.bgp_image[i]}")
        for i in range(5):
            lines.append(f"lnkp{i}on={1 if c.lnkp_on[i] else 0}")
            if c.lnkp_decor[i]:
                lines.append(f"lnkp{i}decor=1")
            if c.lnkp_mask[i]:
                lines.append(f"lnkp{i}mask={c.lnkp_mask[i]}")
            if c.lnkp_wave[i]:
                lines.append(f"lnkp{i}wave={c.lnkp_wave[i]}")
        for i in range(5):
            # 霓虹光谱预设为 Python 扩展字段：全部为空时不写键，保持与 C# 版 background.ini 键集合兼容
            if (c.fntp_on[i] or c.fntp_c1[i] or c.fntp_c2[i]
                    or c.fntp_angle[i] or c.fntp_style[i] or c.fntp_fx[i]):
                lines.append(f"fntp{i}on={1 if c.fntp_on[i] else 0}")
                if c.fntp_c1[i]:
                    lines.append(f"fntp{i}c1={c.fntp_c1[i]}")
                if c.fntp_c2[i]:
                    lines.append(f"fntp{i}c2={c.fntp_c2[i]}")
                if c.fntp_angle[i]:
                    lines.append(f"fntp{i}angle={c.fntp_angle[i]}")
                if c.fntp_style[i]:
                    lines.append(f"fntp{i}style={c.fntp_style[i]}")
                if c.fntp_fx[i]:
                    lines.append(f"fntp{i}fx={c.fntp_fx[i]}")
        for key, value in c.extra.items():
            lines.append(f"{key}={value}")
        return lines

    def to_full_lines(self) -> list[str]:
        """完整状态快照：把全部可调参数（含等于默认值的项）都显式写出来。

        用于“保存并应用”/自动保存，避免以后新增功能或调整默认值时，
        旧配置因缺少键而被回落到新的默认值。读取端与 to_lines() 完全一致。
        """
        c = self
        lines = [
            f"mode={c.mode}",
            f"c1={c.c1}", f"c2={c.c2}", f"c3={c.c3}", f"angle={int(c.angle)}",
            f"bgopacity={int(getattr(c, 'bg_opacity', 100))}",
            f"brightness={int(getattr(c, 'brightness', 100))}",
            f"brightnessscopes={clamp_brightness_scopes(getattr(c, 'brightness_scopes', BRIGHTNESS_SCOPES_ALL))}",
            f"frameon={1 if bool(getattr(c, 'frame_on', True)) else 0}",
            f"framestyle={int(getattr(c, 'frame_style', 0))}",
            f"framesyncset={1 if bool(getattr(c, 'frame_sync_settings', False)) else 0}",
            f"framesyncpanel={1 if bool(getattr(c, 'frame_sync_panel', False)) else 0}",
            f"image={c.image}",
            f"bgstyle={int(c.bgstyle)}", f"wave={int(c.wave)}",
            f"soundwavestyle={int(c.soundwave_style)}",
            f"devicecustom={1 if c.device_name_custom else 0}",
            f"devicename={c.device_name}",
            f"dotshow={1 if c.dot_show else 0}", f"dotcolor={c.dot_color.upper()}",
            f"basestyle={int(c.base_style)}", f"baseopacity={int(c.base_opacity)}",
            f"font1={c.font1}", f"font2={c.font2}", f"fontangle={int(c.fontangle)}", f"fontstyle={int(c.fontstyle)}",
            f"{DIGIT_FX_FILE_KEYS['digit_fx_on']}={1 if c.digit_fx_on else 0}",
            f"{DIGIT_FX_FILE_KEYS['digit_fx_style']}={int(c.digit_fx_style)}",
        ]
        for _p in DIGIT_FX_PARAMS:
            lines.append(f"{DIGIT_FX_FILE_KEYS[_p.attr]}={int(getattr(c, _p.attr, _p.default))}")
        lines += [
            f"heart={c.heart}",
            f"heart3d={c.heart3d}",
            f"heart3dscale={int(c.heart3d_scale)}",
            f"heart3dtheme={c.heart3d_theme}",
            f"heart3dcolor={c.heart3d_color.upper()}",
            f"heart3dcolormode={c.heart3d_color_mode}",
            f"heart3dg1={c.heart3d_g1.upper()}",
            f"heart3dg2={c.heart3d_g2.upper()}",
            f"heart3dg3={c.heart3d_g3.upper()}",
            f"heart3dgangle={int(c.heart3d_gangle)}",
            f"heart3dmotion={c.heart3d_motion}",
            f"heart3dspeed={c.heart3d_speed}",
            f"heart3dfx={c.heart3d_fx}",
            f"heart3dparticles={int(c.heart3d_particles)}",
            f"music={1 if c.music else 0}", f"musiclogic={int(c.musiclogic)}",
            f"hotkey={c.hotkey}",
            f"engine={1 if c.engine else 0}", f"decor={1 if c.decor else 0}",
        ]
        for i in range(5):
            lines.append(f"music{i}={c.zone_music[i]}")
        for i in range(5):
            lines.append(f"zoneon{i}={1 if c.zone_on[i] else 0}")
        for i in range(5):
            lines.append(f"loop{i}={1 if c.zone_loop[i] else 0}")
        for i in range(5):
            lines.append(f"zonename{i}={c.zone_names[i]}")
        for i in range(10):
            lines.append(f"decor{i}={1 if c.decor_on[i] else 0}")
        for i in range(5):
            lines.append(f"custombpm{i}={int(c.custom_bpm[i])}")
        for i in range(5):
            lines.append(f"custommusic{i}={c.custom_music[i]}")
        for i in range(5):
            lines.append(f"diydir{i}={c.diy_dir[i]}")
        for i in range(5):
            lines.append(f"bgp{i}on={1 if c.bgp_on[i] else 0}")
            lines.append(f"bgp{i}mode={c.bgp_mode[i]}")
            lines.append(f"bgp{i}style={int(c.bgp_style[i])}")
            lines.append(f"bgp{i}c1={c.bgp_c1[i]}")
            lines.append(f"bgp{i}c2={c.bgp_c2[i]}")
            lines.append(f"bgp{i}c3={c.bgp_c3[i]}")
            lines.append(f"bgp{i}angle={int(c.bgp_angle[i])}")
            lines.append(f"bgp{i}image={c.bgp_image[i]}")
        for i in range(5):
            lines.append(f"lnkp{i}on={1 if c.lnkp_on[i] else 0}")
            lines.append(f"lnkp{i}decor={1 if c.lnkp_decor[i] else 0}")
            lines.append(f"lnkp{i}mask={int(c.lnkp_mask[i])}")
            lines.append(f"lnkp{i}wave={int(c.lnkp_wave[i])}")
        for i in range(5):
            lines.append(f"fntp{i}on={1 if c.fntp_on[i] else 0}")
            lines.append(f"fntp{i}c1={c.fntp_c1[i]}")
            lines.append(f"fntp{i}c2={c.fntp_c2[i]}")
            lines.append(f"fntp{i}angle={int(c.fntp_angle[i])}")
            lines.append(f"fntp{i}style={int(c.fntp_style[i])}")
            lines.append(f"fntp{i}fx={c.fntp_fx[i]}")
        for key, value in c.extra.items():
            lines.append(f"{key}={value}")
        return lines

    def save(self, path: str | Path, *, full: bool = False) -> None:
        """保存配置。full=True 时写入完整参数快照；写入采用临时文件 + 原子替换并保留 .bak。"""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        lines = self.to_full_lines() if full else self.to_lines()
        text = "\n".join(lines) + "\n"
        tmp = p.with_name(p.name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp, p)
        # 备份始终保留最近一次成功保存的完整内容，主文件被清空/截断时可自动恢复
        try:
            shutil.copy2(p, _backup_path(p))
        except OSError:
            pass


# C# BgCfg.IsDefault() 对应：仅当自定渐变回到深空默认三色
def is_default_background(cfg: BgCfg) -> bool:
    return (
        cfg.mode in ("gradient", "color")
        and cfg.angle == 35
        and cfg.c1 == DEFAULT_C1 and cfg.c2 == DEFAULT_C2 and cfg.c3 == DEFAULT_C3
    )