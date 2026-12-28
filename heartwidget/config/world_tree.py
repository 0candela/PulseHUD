"""世界树样式配置（独立于作者更新文件，保存到 用户数据/world_tree.json）。

用户要求世界树支持设置样式，并且后续版本更新不能覆盖用户选择：
  · style           树体样式（银白全息 / 冰蓝幻境 / 暗金圣树 / 猩红侵蚀），只染树体不染背景
  · particle_density 粒子密度 0~100
  · depth_3d        3D 景深 / 视差强度 0~100
  · anim_speed      动效速度 50~200（百分比，100 为原速）
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path

DEFAULT_WORLD_TREE_STYLE = "silver"


@dataclass(frozen=True)
class WorldTreeStyleSpec:
    key: str
    title: str
    desc: str
    accent: tuple[int, int, int]
    accent2: tuple[int, int, int]
    leaf: tuple[int, int, int]
    particle: tuple[int, int, int]
    particle_alt: tuple[int, int, int]
    core: tuple[int, int, int]
    bg_top: tuple[int, int, int]
    bg_bottom: tuple[int, int, int]
    swatch_a: tuple[int, int, int]
    swatch_b: tuple[int, int, int]
    # 树体材质色阶（按亮度 0~1 映射）：分别控制叶片材质与树干/枝干/树根金属材质，
    # 只作用于树体图层，不给背景加滤镜。
    canopy_stops: tuple[tuple[float, tuple[int, int, int]], ...] = ()
    wood_stops: tuple[tuple[float, tuple[int, int, int]], ...] = ()


WORLD_TREE_STYLES: dict[str, WorldTreeStyleSpec] = {
    "silver": WorldTreeStyleSpec(
        key="silver",
        title="银白全息",
        desc="冷灰蓝微光 · 露珠晶核",
        accent=(150, 232, 255),
        accent2=(190, 160, 255),
        leaf=(224, 242, 255),
        particle=(176, 234, 255),
        particle_alt=(255, 252, 240),
        core=(226, 250, 255),
        bg_top=(5, 11, 22),
        bg_bottom=(2, 5, 11),
        swatch_a=(196, 224, 244),
        swatch_b=(112, 220, 255),
    ),
    "ice": WorldTreeStyleSpec(
        key="ice",
        title="冰蓝幻境",
        desc="冰蓝星雾 · 霜晶微光",
        accent=(92, 222, 255),
        accent2=(88, 164, 255),
        leaf=(182, 242, 255),
        particle=(132, 238, 255),
        particle_alt=(232, 252, 255),
        core=(220, 252, 255),
        bg_top=(3, 14, 28),
        bg_bottom=(1, 5, 14),
        swatch_a=(126, 212, 250),
        swatch_b=(56, 172, 255),
        canopy_stops=(
            (0.0, (8, 20, 40)), (0.34, (34, 92, 148)), (0.60, (82, 174, 226)),
            (0.82, (174, 236, 255)), (1.0, (246, 254, 255)),
        ),
        wood_stops=(
            (0.0, (5, 14, 28)), (0.30, (20, 54, 90)), (0.58, (96, 158, 206)),
            (0.82, (190, 230, 250)), (1.0, (244, 252, 255)),
        ),
    ),
    "gold": WorldTreeStyleSpec(
        key="gold",
        title="暗金圣树",
        desc="暗金暖线 · 琥珀流萤",
        accent=(255, 206, 112),
        accent2=(255, 150, 72),
        leaf=(255, 226, 154),
        particle=(255, 212, 122),
        particle_alt=(255, 246, 214),
        core=(255, 240, 194),
        bg_top=(12, 10, 7),
        bg_bottom=(4, 3, 2),
        swatch_a=(246, 212, 144),
        swatch_b=(255, 164, 72),
        canopy_stops=(
            (0.0, (22, 14, 6)), (0.30, (84, 52, 16)), (0.58, (176, 118, 32)),
            (0.82, (246, 204, 108)), (1.0, (255, 248, 220)),
        ),
        wood_stops=(
            (0.0, (12, 9, 6)), (0.28, (62, 42, 20)), (0.58, (142, 98, 42)),
            (0.82, (226, 190, 108)), (1.0, (255, 246, 214)),
        ),
    ),
    "crimson": WorldTreeStyleSpec(
        key="crimson",
        title="猩红侵蚀",
        desc="绛红侵蚀 · 血色晶核",
        accent=(255, 78, 96),
        accent2=(190, 34, 68),
        leaf=(255, 122, 128),
        particle=(255, 92, 104),
        particle_alt=(255, 174, 154),
        core=(255, 190, 180),
        bg_top=(16, 4, 8),
        bg_bottom=(4, 1, 3),
        swatch_a=(204, 82, 94),
        swatch_b=(128, 18, 40),
        canopy_stops=(
            (0.0, (14, 4, 8)), (0.30, (66, 10, 20)), (0.58, (146, 20, 40)),
            (0.82, (240, 62, 82)), (1.0, (255, 198, 188)),
        ),
        wood_stops=(
            (0.0, (8, 4, 6)), (0.30, (48, 14, 20)), (0.58, (112, 24, 36)),
            (0.82, (194, 54, 66)), (1.0, (255, 172, 158)),
        ),
    ),
}
WORLD_TREE_STYLE_ORDER: tuple[str, ...] = ("silver", "ice", "gold", "crimson")


def style_spec(key: str) -> WorldTreeStyleSpec:
    return WORLD_TREE_STYLES.get(key, WORLD_TREE_STYLES[DEFAULT_WORLD_TREE_STYLE])


def _clamp_int(value, lo: int, hi: int, default: int) -> int:
    try:
        v = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


@dataclass
class WorldTreeConfig:
    style: str = DEFAULT_WORLD_TREE_STYLE
    particle_density: int = 70
    depth_3d: int = 65
    anim_speed: int = 100

    def __post_init__(self) -> None:
        self.style = self.style if self.style in WORLD_TREE_STYLES else DEFAULT_WORLD_TREE_STYLE
        self.particle_density = _clamp_int(self.particle_density, 0, 100, 70)
        self.depth_3d = _clamp_int(self.depth_3d, 0, 100, 65)
        self.anim_speed = _clamp_int(self.anim_speed, 50, 200, 100)

    @property
    def spec(self) -> WorldTreeStyleSpec:
        return style_spec(self.style)

    def copy(self) -> "WorldTreeConfig":
        return replace(self)

    def to_dict(self) -> dict:
        return {
            "style": self.style,
            "particle_density": int(self.particle_density),
            "depth_3d": int(self.depth_3d),
            "anim_speed": int(self.anim_speed),
        }

    @classmethod
    def from_dict(cls, raw) -> "WorldTreeConfig":
        if not isinstance(raw, dict):
            return cls()
        return cls(
            style=str(raw.get("style", DEFAULT_WORLD_TREE_STYLE)),
            particle_density=raw.get("particle_density", 70),
            depth_3d=raw.get("depth_3d", 65),
            anim_speed=raw.get("anim_speed", 100),
        )


class WorldTreeConfigStore:
    """世界树样式配置持久化（损坏 / 缺失时安全回退默认；不触碰作者侧文件）。"""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else None
        self.config = WorldTreeConfig()
        self.load()

    def load(self) -> None:
        if self.path is None:
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return
        self.config = WorldTreeConfig.from_dict(raw)

    def save(self) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp.write_text(json.dumps(self.config.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def update(self, **kwargs) -> WorldTreeConfig:
        data = self.config.to_dict()
        data.update(kwargs)
        self.config = WorldTreeConfig.from_dict(data)
        self.save()
        return self.config

    def reset(self) -> WorldTreeConfig:
        self.config = WorldTreeConfig()
        self.save()
        return self.config