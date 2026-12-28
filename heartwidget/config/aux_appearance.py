"""辅助窗口统一外观独立配置（用户数据/aux_appearance.json）。

只控制主面板以外的普通辅助窗口：
  · style             glass 深色磨砂玻璃 / dark 深色半透明 / light 浅色半透明 / custom 自定义颜色
  · bg_color          背景颜色 #RRGGBB
  · bg_opacity        背景不透明度 50~100（只影响背景 Alpha，不是整窗透明度）
  · border_on         是否显示边框
  · border_color      边框颜色 #RRGGBB
  · border_opacity    边框不透明度 0~100
  · border_width      边框粗细 1~4px
  · radius            圆角 0~24px
  · shadow_on         是否启用阴影
  · shadow_strength   阴影强度 0~100
  · shadow_blur       阴影模糊程度 0~40px

不读取、不写入 background.ini，与主界面配置完全隔离。
"""

from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

STYLE_ORDER: tuple[str, ...] = ("glass", "dark", "light", "custom")
STYLE_LABELS: dict[str, str] = {
    "glass": "深色磨砂玻璃",
    "dark": "深色半透明",
    "light": "浅色半透明",
    "custom": "自定义颜色",
}

STYLE_PRESETS: dict[str, dict] = {
    "glass": {"bg_color": "#202A38", "bg_opacity": 90, "border_color": "#526176", "border_opacity": 45},
    "dark": {"bg_color": "#151B26", "bg_opacity": 82, "border_color": "#3C485A", "border_opacity": 45},
    "light": {"bg_color": "#DCE7F3", "bg_opacity": 86, "border_color": "#FFFFFF", "border_opacity": 60},
    "custom": {"bg_color": "#202A38", "bg_opacity": 90, "border_color": "#526176", "border_opacity": 45},
}

_HEX_RE = re.compile(r"^#?([0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$")
_BOOL_TRUE = {"1", "true", "yes", "on", "是", "开"}
_BOOL_FALSE = {"0", "false", "no", "off", "否", "关"}


def normalize_color(value, default: str) -> str:
    """解析 #RRGGBB / #AARRGGBB / RRGGBB，统一成 #RRGGBB；非法值回退默认色。"""
    if isinstance(value, str):
        m = _HEX_RE.match(value.strip())
        if m:
            digits = m.group(1).upper()
            if len(digits) == 8:
                # 兼容 AARRGGBB：取后 6 位 RGB（背景透明度由 bg_opacity 独立控制）
                digits = digits[2:]
            return f"#{digits}"
    return normalize_color(default, "#202A38") if value is not default else default


def _clamp_int(value, lo: int, hi: int, default: int) -> int:
    try:
        if isinstance(value, bool):
            v = int(value)
        else:
            v = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def _parse_bool(value, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if value in (0, 1):
            return bool(value)
        return default
    if isinstance(value, str):
        s = value.strip().lower()
        if s in _BOOL_TRUE:
            return True
        if s in _BOOL_FALSE:
            return False
    return default


@dataclass
class AuxAppearanceConfig:
    style: str = "glass"
    bg_color: str = "#202A38"
    bg_opacity: int = 90
    border_on: bool = True
    border_color: str = "#526176"
    border_opacity: int = 45
    border_width: int = 1
    radius: int = 12
    shadow_on: bool = True
    shadow_strength: int = 40
    shadow_blur: int = 18
    extra: dict = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.style = self.style if self.style in STYLE_ORDER else "glass"
        preset = STYLE_PRESETS.get(self.style, STYLE_PRESETS["glass"])
        self.bg_color = normalize_color(self.bg_color, preset["bg_color"])
        self.bg_opacity = _clamp_int(self.bg_opacity, 50, 100, 90)
        self.border_on = _parse_bool(self.border_on, True)
        self.border_color = normalize_color(self.border_color, preset["border_color"])
        self.border_opacity = _clamp_int(self.border_opacity, 0, 100, 45)
        self.border_width = _clamp_int(self.border_width, 1, 4, 1)
        self.radius = _clamp_int(self.radius, 0, 24, 12)
        self.shadow_on = _parse_bool(self.shadow_on, True)
        self.shadow_strength = _clamp_int(self.shadow_strength, 0, 100, 40)
        self.shadow_blur = _clamp_int(self.shadow_blur, 0, 40, 18)
        if not isinstance(self.extra, dict):
            self.extra = {}
        else:
            self.extra = copy.deepcopy(self.extra)

    def copy(self) -> "AuxAppearanceConfig":
        return replace(
            self,
            bg_color=self.bg_color,
            border_color=self.border_color,
            extra=copy.deepcopy(self.extra),
        )

    def reset(self) -> "AuxAppearanceConfig":
        return AuxAppearanceConfig()

    def apply_style(self, style: str) -> "AuxAppearanceConfig":
        """切换背景样式预设；保留边框开关/粗细、圆角与阴影参数。"""
        key = style if style in STYLE_ORDER else "glass"
        if key == "custom":
            out = self.copy()
            out.style = "custom"
            return out
        preset = STYLE_PRESETS[key]
        out = self.copy()
        out.style = key
        out.bg_color = preset["bg_color"]
        out.bg_opacity = preset["bg_opacity"]
        out.border_color = preset["border_color"]
        out.border_opacity = preset["border_opacity"]
        return out

    def default_bg_color(self) -> str:
        return STYLE_PRESETS.get(self.style, STYLE_PRESETS["glass"])["bg_color"]

    def default_border_color(self) -> str:
        return STYLE_PRESETS.get(self.style, STYLE_PRESETS["glass"])["border_color"]

    def to_dict(self) -> dict:
        data = copy.deepcopy(self.extra) if isinstance(self.extra, dict) else {}
        data.update({
            "style": self.style,
            "bg_color": self.bg_color,
            "bg_opacity": int(self.bg_opacity),
            "border_on": bool(self.border_on),
            "border_color": self.border_color,
            "border_opacity": int(self.border_opacity),
            "border_width": int(self.border_width),
            "radius": int(self.radius),
            "shadow_on": bool(self.shadow_on),
            "shadow_strength": int(self.shadow_strength),
            "shadow_blur": int(self.shadow_blur),
        })
        return data

    @classmethod
    def from_dict(cls, raw) -> "AuxAppearanceConfig":
        """缺失字段回退默认，非法字段回退默认；未知字段原样保留到 extra。"""
        if not isinstance(raw, dict):
            return cls()
        defaults = cls()
        known = {
            "style", "bg_color", "bg_opacity", "border_on", "border_color",
            "border_opacity", "border_width", "radius", "shadow_on",
            "shadow_strength", "shadow_blur", "extra",
        }
        extra = {k: copy.deepcopy(v) for k, v in raw.items() if k not in known}
        style_raw = raw.get("style", defaults.style)
        style = style_raw if isinstance(style_raw, str) and style_raw in STYLE_ORDER else defaults.style
        preset = STYLE_PRESETS[style]
        cfg = cls(
            style=style,
            bg_color=normalize_color(raw.get("bg_color", preset["bg_color"]), preset["bg_color"]),
            bg_opacity=_clamp_int(raw.get("bg_opacity", preset["bg_opacity"]), 50, 100, 90),
            border_on=_parse_bool(raw.get("border_on", True), True),
            border_color=normalize_color(raw.get("border_color", preset["border_color"]), preset["border_color"]),
            border_opacity=_clamp_int(raw.get("border_opacity", preset["border_opacity"]), 0, 100, 45),
            border_width=_clamp_int(raw.get("border_width", 1), 1, 4, 1),
            radius=_clamp_int(raw.get("radius", 12), 0, 24, 12),
            shadow_on=_parse_bool(raw.get("shadow_on", True), True),
            shadow_strength=_clamp_int(raw.get("shadow_strength", 40), 0, 100, 40),
            shadow_blur=_clamp_int(raw.get("shadow_blur", 18), 0, 40, 18),
            extra=extra,
        )
        return cfg


class AuxAppearanceStore:
    """独立辅助外观配置持久化：缺文件/缺字段/异常回退、原子写入和 .bak 备份。"""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path: Path | None = Path(path) if path is not None else None
        self.config = AuxAppearanceConfig()
        self.recovered = False
        self.loaded_from_backup = False
        self.load()

    def _read_path(self, path: Path) -> AuxAppearanceConfig | None:
        try:
            text = path.read_text(encoding="utf-8")
            raw = json.loads(text)
        except (OSError, ValueError, TypeError):
            return None
        if not isinstance(raw, dict):
            return None
        return AuxAppearanceConfig.from_dict(raw)

    def load(self) -> AuxAppearanceConfig:
        self.recovered = False
        self.loaded_from_backup = False
        if self.path is None:
            self.config = AuxAppearanceConfig()
            return self.config.copy()
        if self.path.is_file():
            cfg = self._read_path(self.path)
            if cfg is not None:
                self.config = cfg
                return cfg.copy()
            self.recovered = True
        bak = self.path.with_name(self.path.name + ".bak")
        if bak.is_file():
            cfg = self._read_path(bak)
            if cfg is not None:
                self.config = cfg
                self.loaded_from_backup = True
                self.recovered = True
                return cfg.copy()
            self.recovered = True
        self.config = AuxAppearanceConfig()
        return self.config.copy()

    def save(self, cfg: AuxAppearanceConfig | None = None) -> AuxAppearanceConfig:
        target = (cfg or self.config).copy()
        # 保存前再次做一次字段校验，保证落盘内容始终合法
        target = AuxAppearanceConfig.from_dict(target.to_dict())
        self.config = target
        if self.path is None:
            return target.copy()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        bak = self.path.with_name(self.path.name + ".bak")
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            # 只有当前主文件内容仍是合法 JSON 对象时才更新备份，避免用损坏内容覆盖好备份
            if self.path.is_file():
                try:
                    old = json.loads(self.path.read_text(encoding="utf-8"))
                except (OSError, ValueError, TypeError):
                    old = None
                if isinstance(old, dict):
                    bak.write_text(self.path.read_text(encoding="utf-8"), encoding="utf-8")
            payload = json.dumps(target.to_dict(), ensure_ascii=False, indent=2)
            tmp.write_text(payload, encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return target.copy()

    def update(self, **kwargs) -> AuxAppearanceConfig:
        data = self.config.to_dict()
        data.update(kwargs)
        return self.save(AuxAppearanceConfig.from_dict(data))

    def reset(self) -> AuxAppearanceConfig:
        return self.save(AuxAppearanceConfig())