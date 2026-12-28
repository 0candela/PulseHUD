"""模块预设存取与摘要（幻域投影 / 霓虹光谱 / 神经链路）。

与 UI 解耦的纯数据层：字段拷贝、保存/应用、摘要文案、持久化字段白名单。
前两类字段命名与 C# V17 的 bgp0..4 / lnkp0..4 完全一致；霓虹光谱预设因 C# 原版
尚为占位页，新增 fntp0..4（on/c1/c2/angle/style）扩展字段，C# 读取时会忽略未知键。
"""

from __future__ import annotations

import copy
from pathlib import Path

from .digit_fx import (
    apply_digit_fx_encoded,
    decode_digit_fx_values,
    digit_fx_name,
    encode_digit_fx,
    encoded_digit_fx_style,
)
from .settings import (
    BgCfg,
    DEFAULT_C1,
    DEFAULT_C2,
    DEFAULT_C3,
    DEFAULT_FONT1,
    DEFAULT_FONT2,
    parse_argb,
)

MODULE_BG = 0        # 幻域投影
MODULE_HEART = 1     # 灵魂同步率（暂未开放占位）
MODULE_FONT = 2      # 霓虹光谱
MODULE_LINK = 3      # 神经链路
MODULE_HOLO = 4      # 全息视界（齿轮走音乐播放逻辑窗口）
MODULE_PUPPET = 5    # 提线木偶（无齿轮）

PRESET_COUNT = 5
ROMAN_NAMES: tuple[str, ...] = ("一", "二", "三", "四", "五")
BG_STYLE_NAMES: tuple[str, ...] = ("默认", "玻璃", "金属", "碳纤维", "珠光")
FONT_STYLE_NAMES: tuple[str, ...] = ("霓虹锐锋", "赛博机甲", "终端代码", "电波斜体", "重装机甲", "矩阵黑体")
WAVE_STYLE_NAMES: tuple[str, ...] = ("默认", "霓虹折线", "量子点阵", "双生残影", "脉冲光轨", "虹彩丝带")

_PRESET_FIELDS: dict[int, tuple[str, ...]] = {
    MODULE_BG: ("bgp_on", "bgp_mode", "bgp_style", "bgp_c1", "bgp_c2", "bgp_c3", "bgp_angle", "bgp_image"),
    MODULE_FONT: ("fntp_on", "fntp_c1", "fntp_c2", "fntp_angle", "fntp_style", "fntp_fx"),
    MODULE_LINK: ("lnkp_on", "lnkp_decor", "lnkp_mask", "lnkp_wave"),
}

_EMPTY_SUMMARIES: dict[int, str] = {
    MODULE_BG: "空预设 · 点击「保存」记录当前背景",
    MODULE_FONT: "空预设 · 点击「保存」记录当前字体样式",
    MODULE_LINK: "空预设 · 点击「保存」记录当前组合",
}


def supports_presets(module_id: int) -> bool:
    return module_id in _PRESET_FIELDS


def preset_field_names(module_id: int) -> tuple[str, ...]:
    return _PRESET_FIELDS.get(module_id, ())


def copy_preset_fields(dst: BgCfg, src: BgCfg, module_id: int) -> None:
    """只拷贝某模块的预设槽字段（实时预览草稿与磁盘配置合并时用）。"""
    for attr in preset_field_names(module_id):
        setattr(dst, attr, copy.deepcopy(getattr(src, attr)))


def _norm_bg_mode(mode: str) -> str:
    return "image" if mode == "image" else ("color" if mode == "color" else "gradient")


def _clamp_int(v: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(v)))


def _angle_deg(v: int) -> int:
    try:
        return int(v) % 360
    except (TypeError, ValueError):
        return 0


def _argb_rgb(argb: str, default: str) -> str:
    val = parse_argb(argb or "", default)
    return "#" + val[-6:]


def has_preset(cfg: BgCfg, module_id: int, idx: int) -> bool:
    if idx < 0 or idx >= PRESET_COUNT:
        return False
    if module_id == MODULE_BG:
        return bool(cfg.bgp_on[idx])
    if module_id == MODULE_FONT:
        return bool(cfg.fntp_on[idx])
    if module_id == MODULE_LINK:
        return bool(cfg.lnkp_on[idx])
    return False


def save_preset(cfg: BgCfg, module_id: int, idx: int) -> bool:
    """把 cfg 当前值写入第 idx 个预设槽（只改进程内 cfg，写盘由调用方负责）。"""
    if idx < 0 or idx >= PRESET_COUNT:
        return False
    if module_id == MODULE_BG:
        cfg.bgp_on[idx] = True
        cfg.bgp_mode[idx] = _norm_bg_mode(cfg.mode)
        cfg.bgp_style[idx] = _clamp_int(cfg.bgstyle, 0, 4)
        cfg.bgp_c1[idx] = parse_argb(cfg.c1, DEFAULT_C1)
        cfg.bgp_c2[idx] = parse_argb(cfg.c2, DEFAULT_C2)
        cfg.bgp_c3[idx] = parse_argb(cfg.c3, DEFAULT_C3)
        cfg.bgp_angle[idx] = _angle_deg(cfg.angle)
        cfg.bgp_image[idx] = cfg.image or ""
        return True
    if module_id == MODULE_FONT:
        cfg.fntp_on[idx] = True
        cfg.fntp_c1[idx] = parse_argb(cfg.font1, DEFAULT_FONT1)
        cfg.fntp_c2[idx] = parse_argb(cfg.font2, DEFAULT_FONT2)
        cfg.fntp_angle[idx] = _angle_deg(cfg.fontangle)
        cfg.fntp_style[idx] = _clamp_int(cfg.fontstyle, 0, 5)
        cfg.fntp_fx[idx] = encode_digit_fx(cfg)
        return True
    if module_id == MODULE_LINK:
        mask = 0
        for i in range(10):
            if i < len(cfg.decor_on) and cfg.decor_on[i]:
                mask |= 1 << i
        cfg.lnkp_on[idx] = True
        cfg.lnkp_decor[idx] = bool(cfg.decor)
        cfg.lnkp_mask[idx] = mask
        cfg.lnkp_wave[idx] = _clamp_int(cfg.wave, 0, 5)
        return True
    return False


def apply_preset(cfg: BgCfg, module_id: int, idx: int) -> bool:
    """把第 idx 个预设槽写回 cfg 当前值；空槽返回 False。"""
    if not has_preset(cfg, module_id, idx):
        return False
    if module_id == MODULE_BG:
        mode = _norm_bg_mode(cfg.bgp_mode[idx])
        # Python 版用 "color" 表示自定渐变，旧 "gradient" 值映射回 "color"
        cfg.mode = "image" if mode == "image" else "color"
        cfg.bgstyle = _clamp_int(cfg.bgp_style[idx], 0, 4)
        cfg.c1 = parse_argb(cfg.bgp_c1[idx], DEFAULT_C1)
        cfg.c2 = parse_argb(cfg.bgp_c2[idx], DEFAULT_C2)
        cfg.c3 = parse_argb(cfg.bgp_c3[idx], DEFAULT_C3)
        cfg.angle = _angle_deg(cfg.bgp_angle[idx])
        cfg.image = cfg.bgp_image[idx] or ""
        return True
    if module_id == MODULE_FONT:
        cfg.font1 = parse_argb(cfg.fntp_c1[idx], DEFAULT_FONT1)
        cfg.font2 = parse_argb(cfg.fntp_c2[idx], DEFAULT_FONT2)
        cfg.fontangle = _angle_deg(cfg.fntp_angle[idx])
        cfg.fontstyle = _clamp_int(cfg.fntp_style[idx], 0, 5)
        fx_raw = cfg.fntp_fx[idx] if idx < len(cfg.fntp_fx) else ""
        if fx_raw:
            apply_digit_fx_encoded(cfg, fx_raw)
        return True
    if module_id == MODULE_LINK:
        cfg.decor = bool(cfg.lnkp_decor[idx])
        mask = _clamp_int(cfg.lnkp_mask[idx], 0, 1023)
        cfg.decor_on = [bool(mask & (1 << i)) for i in range(10)]
        cfg.wave = _clamp_int(cfg.lnkp_wave[idx], 0, 5)
        return True
    return False


def preset_summary(cfg: BgCfg, module_id: int, idx: int) -> str:
    if not has_preset(cfg, module_id, idx):
        return _EMPTY_SUMMARIES.get(module_id, "")
    if module_id == MODULE_BG:
        mode = _norm_bg_mode(cfg.bgp_mode[idx])
        if mode == "color":
            style = _clamp_int(cfg.bgp_style[idx], 0, 4)
            return "背景色 · " + BG_STYLE_NAMES[style]
        if mode == "image":
            image = cfg.bgp_image[idx] or ""
            try:
                fn = Path(image).name if image else ""
            except (OSError, ValueError):
                fn = ""
            return "自定义图片 · " + (fn or "未设置")
        c1 = _argb_rgb(cfg.bgp_c1[idx], DEFAULT_C1)
        c2 = _argb_rgb(cfg.bgp_c2[idx], DEFAULT_C2)
        c3 = _argb_rgb(cfg.bgp_c3[idx], DEFAULT_C3)
        angle = _angle_deg(cfg.bgp_angle[idx])
        return f"渐变 · {c1}/{c2}/{c3} · {angle}°"
    if module_id == MODULE_FONT:
        style = _clamp_int(cfg.fntp_style[idx], 0, 5)
        c1 = _argb_rgb(cfg.fntp_c1[idx], DEFAULT_FONT1)
        c2 = _argb_rgb(cfg.fntp_c2[idx], DEFAULT_FONT2)
        angle = _angle_deg(cfg.fntp_angle[idx])
        fx_raw = cfg.fntp_fx[idx] if idx < len(cfg.fntp_fx) else ""
        fx_vals = decode_digit_fx_values(fx_raw)
        if fx_vals is None:
            fx_part = ""
        elif bool(fx_vals.get("digit_fx_on", 1)):
            fx_style = encoded_digit_fx_style(fx_raw)
            fx_part = f" · {digit_fx_name(fx_style)}"
        else:
            fx_part = " · 特效关"
        return f"字体 · {FONT_STYLE_NAMES[style]}{fx_part} · {c1}/{c2} · {angle}°"
    if module_id == MODULE_LINK:
        decor = bool(cfg.lnkp_decor[idx])
        mask = _clamp_int(cfg.lnkp_mask[idx], 0, 1023)
        count = bin(mask).count("1")
        wave = _clamp_int(cfg.lnkp_wave[idx], 0, 5)
        head = f"全息装饰开 · {count}/10" if decor else "全息装饰关"
        return f"{head} · 波形线：{WAVE_STYLE_NAMES[wave]}"
    return ""