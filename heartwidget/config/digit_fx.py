"""霓虹光谱 · 数字特效：样式目录、可调参数规格与编解码（配置 / 预设共用）。

纯数据层，不依赖 PySide6；设置读写、预设摘要与界面绘制都从这里取同一份定义，
避免默认值或取值范围出现两份。
"""

from __future__ import annotations

from dataclasses import dataclass


DIGIT_FX_STYLES: tuple[tuple[int, str, str, str], ...] = (
    (0, "sweep", "流光掠影", "斜向流光带定时掠过数字表面"),
    (1, "nameplate", "名牌高光", "金属倒角与周期性镜面闪光"),
    (2, "neon", "霓虹呼吸", "呼吸律动的霓虹外发光晕"),
    (3, "scan", "镭射扫描", "扫描光束配合细密激光纹路"),
    (4, "stardust", "星尘闪烁", "星点碎光在数字周围明灭漂移"),
    (5, "glitch", "电光故障", "RGB 色散重影与横向电流撕裂"),
    (6, "relic", "赛博侵蚀", "2077 式数字侵蚀：像素剥落、侵蚀缺口与红青故障断层"),
    (7, "pgr", "黑红侵蚀", "战双帕弥什式黑红侵蚀：黑化渐变、猩红裂纹与荆棘残片"),
)
DIGIT_FX_COUNT = len(DIGIT_FX_STYLES)
DIGIT_FX_NAMES: tuple[str, ...] = tuple(s[2] for s in DIGIT_FX_STYLES)
DIGIT_FX_KEYS: tuple[str, ...] = tuple(s[1] for s in DIGIT_FX_STYLES)
DIGIT_FX_DESCS: tuple[str, ...] = tuple(s[3] for s in DIGIT_FX_STYLES)


@dataclass(frozen=True)
class DigitFxParam:
    attr: str
    label: str
    lo: int
    hi: int
    default: int
    unit: str = "%"


# 顺序即设置页滑杆顺序（两列逐行排布）
DIGIT_FX_PARAMS: tuple[DigitFxParam, ...] = (
    DigitFxParam("digit_fx_digit_opacity", "数字不透明度", 0, 100, 100, "%"),
    DigitFxParam("digit_fx_opacity", "特效不透明度", 0, 100, 100, "%"),
    DigitFxParam("digit_fx_strength", "特效强度", 0, 100, 100, "%"),
    DigitFxParam("digit_fx_contrast", "对比度", 0, 200, 100, "%"),
    DigitFxParam("digit_fx_brightness", "亮度", 0, 200, 100, "%"),
    DigitFxParam("digit_fx_saturation", "饱和度", 0, 200, 100, "%"),
    DigitFxParam("digit_fx_hue", "色相偏移", 0, 360, 0, "°"),
    DigitFxParam("digit_fx_glow", "发光强度", 0, 100, 75, "%"),
    DigitFxParam("digit_fx_spread", "光晕范围", 0, 100, 55, "%"),
    DigitFxParam("digit_fx_softness", "柔化", 0, 100, 35, "%"),
    DigitFxParam("digit_fx_band", "光带宽度", 0, 100, 60, "%"),
    DigitFxParam("digit_fx_angle", "特效角度", 0, 360, 35, "°"),
    DigitFxParam("digit_fx_speed", "动画速度", 10, 300, 100, "×"),
)
DIGIT_FX_PARAM_BY_ATTR: dict[str, DigitFxParam] = {p.attr: p for p in DIGIT_FX_PARAMS}
DIGIT_FX_DEFAULT_ON = True
DIGIT_FX_DEFAULT_STYLE = 0

DIGIT_FX_FILE_KEYS: dict[str, str] = {
    "digit_fx_on": "dfxon",
    "digit_fx_style": "dfxstyle",
    "digit_fx_digit_opacity": "dfxdigitopacity",
    "digit_fx_opacity": "dfxopacity",
    "digit_fx_strength": "dfxstrength",
    "digit_fx_contrast": "dfxcontrast",
    "digit_fx_brightness": "dfxbrightness",
    "digit_fx_saturation": "dfxsaturation",
    "digit_fx_hue": "dfxhue",
    "digit_fx_glow": "dfxglow",
    "digit_fx_spread": "dfxspread",
    "digit_fx_softness": "dfxsoftness",
    "digit_fx_band": "dfxband",
    "digit_fx_angle": "dfxangle",
    "digit_fx_speed": "dfxspeed",
}
DIGIT_FX_ATTR_BY_KEY: dict[str, str] = {v: k for k, v in DIGIT_FX_FILE_KEYS.items()}
DIGIT_FX_ALL_ATTRS: tuple[str, ...] = (
    "digit_fx_on", "digit_fx_style", *(p.attr for p in DIGIT_FX_PARAMS),
)
DIGIT_FX_ATTRS_FOR_PREVIEW_KEY: tuple[str, ...] = DIGIT_FX_ALL_ATTRS


def digit_fx_name(idx: int) -> str:
    i = max(0, min(DIGIT_FX_COUNT - 1, int(idx)))
    return DIGIT_FX_NAMES[i]


def digit_fx_desc(idx: int) -> str:
    i = max(0, min(DIGIT_FX_COUNT - 1, int(idx)))
    return DIGIT_FX_DESCS[i]


def digit_fx_param(attr: str) -> DigitFxParam | None:
    return DIGIT_FX_PARAM_BY_ATTR.get(attr)


def clamp_digit_fx_value(attr: str, value) -> int:
    try:
        v = int(round(float(value)))
    except (TypeError, ValueError):
        v = 0
    if attr == "digit_fx_style":
        return max(0, min(DIGIT_FX_COUNT - 1, v))
    p = DIGIT_FX_PARAM_BY_ATTR.get(attr)
    if p is not None:
        return max(p.lo, min(p.hi, v))
    return v


def fmt_digit_fx_value(attr: str, value) -> str:
    """设置页滑杆右侧数值文案（速度用 0.10×~3.00×，其余用百分比/角度）。"""
    try:
        v = int(round(float(value)))
    except (TypeError, ValueError):
        v = 0
    if attr == "digit_fx_speed":
        return f"{v / 100.0:.2f}×"
    p = DIGIT_FX_PARAM_BY_ATTR.get(attr)
    unit = p.unit if p is not None else ""
    return f"{v}{unit}"


def digit_fx_to_dict(cfg) -> dict[str, object]:
    out: dict[str, object] = {
        "digit_fx_on": bool(getattr(cfg, "digit_fx_on", DIGIT_FX_DEFAULT_ON)),
        "digit_fx_style": clamp_digit_fx_value(
            "digit_fx_style", getattr(cfg, "digit_fx_style", DIGIT_FX_DEFAULT_STYLE)),
    }
    for p in DIGIT_FX_PARAMS:
        out[p.attr] = clamp_digit_fx_value(p.attr, getattr(cfg, p.attr, p.default))
    return out


def encode_digit_fx(cfg) -> str:
    """把当前霓虹光谱数字特效整套设置压成一个预设字符串：v1:on,style,param..."""
    vals = digit_fx_to_dict(cfg)
    order = ("digit_fx_on", "digit_fx_style", *(p.attr for p in DIGIT_FX_PARAMS))
    parts = []
    for a in order:
        v = vals[a]
        if a == "digit_fx_on":
            parts.append("1" if bool(v) else "0")
        else:
            parts.append(str(int(v)))
    return "v1:" + ",".join(parts)


def decode_digit_fx_values(text: str) -> dict[str, int] | None:
    """解析 encode_digit_fx 的结果；空串/旧格式/损坏返回 None（不改当前值）。"""
    s = str(text or "").strip()
    if not s.startswith("v1:"):
        return None
    raw = s[3:].split(",")
    order = ("digit_fx_on", "digit_fx_style", *(p.attr for p in DIGIT_FX_PARAMS))
    if len(raw) != len(order):
        return None
    out: dict[str, int] = {}
    try:
        for a, item in zip(order, raw):
            v = int(item.strip())
            if a == "digit_fx_on":
                out[a] = 1 if v else 0
            elif a == "digit_fx_style":
                out[a] = max(0, min(DIGIT_FX_COUNT - 1, v))
            else:
                p = DIGIT_FX_PARAM_BY_ATTR[a]
                out[a] = max(p.lo, min(p.hi, v))
    except (TypeError, ValueError):
        return None
    return out


def apply_digit_fx_encoded(cfg, text: str) -> bool:
    vals = decode_digit_fx_values(text)
    if vals is None:
        return False
    cfg.digit_fx_on = bool(vals["digit_fx_on"])
    cfg.digit_fx_style = int(vals["digit_fx_style"])
    for p in DIGIT_FX_PARAMS:
        setattr(cfg, p.attr, int(vals[p.attr]))
    return True


def encoded_digit_fx_style(text: str, default: int = -1) -> int:
    """从预设字符串里取样式编号（旧预设/损坏返回 default）。"""
    vals = decode_digit_fx_values(text)
    if vals is None:
        return default
    return int(vals["digit_fx_style"])