"""主界面状态缩略图渲染（对应 C# `RenderStatePreviewEx` / 设置弹窗 `GetPreview`）。

全息视界的 5 个档位小框不是简化图标，而是把主悬浮窗 320×140 的真实场景
（背景 / 设备名 / 心脏 / BPM 字体 / 波形 / 全息装饰 / 顶栏 / 外框）按档位 BPM 渲染后
缩略显示；配置变化时按 key 失效重建，最多缓存 5 张（与 C# prevCache 等价）。
"""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap

from ... import paths
from ...compute.zones import ZONE_COLORS, zone_index
from ...config.settings import BgCfg
from ..constants import HEIGHT_MAIN, WIDTH
from ..theme import color
from .background import BackgroundCache, paint_outer_frame
from .header import HeaderState, header_layout, paint_header, paint_status, resolve_device_display_name
from .primitives import rounded_path
from .readout import Heart3DState, ReadoutState, paint_readout

_HEART_PIX_CACHE: dict[tuple[str, str], QPixmap | None] = {}


def load_heart_pixmap(key: str, root=None) -> QPixmap | None:
    """加载自定义心脏图片（预设 key 返回 None，走矢量绘制）。"""
    if not key or key.startswith("preset:"):
        return None
    ck = (key, str(root or ""))
    if ck in _HEART_PIX_CACHE:
        return _HEART_PIX_CACHE[ck]
    pix: QPixmap | None = None
    try:
        p = Path(key.replace("\\", "/"))
        candidates = [p] if p.is_absolute() else [
            paths.data_dir(root) / p, paths.data_dir(root) / "心脏" / p,
        ]
        for c in candidates:
            if c.is_file():
                loaded = QPixmap(str(c))
                if not loaded.isNull():
                    pix = loaded
                    break
    except Exception:
        pix = None
    _HEART_PIX_CACHE[ck] = pix
    return pix


def preview_history(bpm: int) -> list[int]:
    """与 C# `RenderStatePreviewEx` 一致的 72 点历史曲线（保证缩略波形同款）。"""
    vals: list[int] = []
    for i in range(72):
        num = int(bpm) + int(round(math.sin(i * 0.24) * 4.0 + math.sin(i * 0.09 + 1.2) * 2.5))
        if num < 30:
            num = 30
        vals.append(num)
    return vals


def state_preview_key(cfg: BgCfg, bpm: int, root=None, device_name: str = "") -> tuple:
    """缩略图缓存 key：覆盖所有会影响主界面外观的配置项（任一变化即重建）。"""
    decor_on = tuple(bool(x) for x in (cfg.decor_on or ()))
    zone_names = tuple(cfg.zone_name(i) for i in range(5))
    return (
        int(bpm), str(root or ""), cfg.mode, cfg.c1, cfg.c2, cfg.c3, int(cfg.angle),
        int(getattr(cfg, "bg_opacity", 100)),
        1 if bool(getattr(cfg, "frame_on", True)) else 0,
        int(getattr(cfg, "frame_style", 0)) if bool(getattr(cfg, "frame_on", True)) else 1,
        cfg.image, int(cfg.bgstyle), cfg.font1, cfg.font2, int(cfg.fontangle),
        int(cfg.fontstyle), cfg.heart, cfg.heart3d, int(cfg.heart3d_scale), cfg.heart3d_theme,
        cfg.heart3d_color, cfg.heart3d_color_mode, cfg.heart3d_g1, cfg.heart3d_g2,
        cfg.heart3d_g3, int(cfg.heart3d_gangle), cfg.heart3d_motion, cfg.heart3d_speed,
        cfg.heart3d_fx, int(cfg.heart3d_particles), int(cfg.wave), int(cfg.soundwave_style),
        bool(cfg.engine), bool(cfg.decor),
        decor_on, zone_names,
        bool(getattr(cfg, "device_name_custom", False)), str(getattr(cfg, "device_name", "") or ""),
        bool(getattr(cfg, "dot_show", True)), str(getattr(cfg, "dot_color", "") or ""),
        int(getattr(cfg, "base_style", 0)), int(getattr(cfg, "base_opacity", 30)),
        bool(getattr(cfg, "digit_fx_on", True)), int(getattr(cfg, "digit_fx_style", 0)),
        int(getattr(cfg, "digit_fx_digit_opacity", 100)), int(getattr(cfg, "digit_fx_opacity", 100)),
        int(getattr(cfg, "digit_fx_strength", 100)), int(getattr(cfg, "digit_fx_contrast", 100)),
        int(getattr(cfg, "digit_fx_brightness", 100)), int(getattr(cfg, "digit_fx_saturation", 100)),
        int(getattr(cfg, "digit_fx_hue", 0)), int(getattr(cfg, "digit_fx_glow", 75)),
        int(getattr(cfg, "digit_fx_spread", 55)), int(getattr(cfg, "digit_fx_softness", 35)),
        int(getattr(cfg, "digit_fx_band", 60)), int(getattr(cfg, "digit_fx_angle", 35)),
        int(getattr(cfg, "digit_fx_speed", 100)),
        str(device_name or ""),
    )


def render_state_preview(cfg: BgCfg, bpm: int, *, root=None, bg_cache: BackgroundCache | None = None,
                         t: float = 0.0, music_playing: bool = False,
                         device_name: str = "心率设备") -> QPixmap:
    """按给定配置与 BPM 渲染一张 320×140 主界面预览图（对应 C# RenderStatePreviewEx）。"""
    w, h = int(WIDTH), int(HEIGHT_MAIN)
    pix = QPixmap(w, h)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True)
    p.setClipPath(rounded_path(QRectF(0, 0, w, h), 20.0), Qt.IntersectClip)

    cache = bg_cache if bg_cache is not None else BackgroundCache()
    p.drawPixmap(0, 0, cache.get(QSize(w, h), cfg, root, mask_curve=True))

    font_a = color(cfg.font1)
    font_b = color(cfg.font2)
    zones = tuple(cfg.zone_name(i) for i in range(5))
    layout = header_layout(zones)
    dev_name = resolve_device_display_name(cfg, device_name)
    paint_status(p, True, False, dev_name,
                 dot_show=bool(getattr(cfg, "dot_show", True)),
                 dot_color=color(getattr(cfg, "dot_color", "FF35D07F") or "FF35D07F"))
    heart_3d = None
    if cfg.heart == "preset:3d":
        from .glb_heart import get_heart_renderer, heart3d_gradient, heart3d_tint
        heart_3d = Heart3DState(
            renderer=get_heart_renderer(cfg.heart3d, root),
            tint=heart3d_tint(cfg, int(bpm), t),
            scale_pct=int(cfg.heart3d_scale),
            particles=int(cfg.heart3d_particles),
            motion=cfg.heart3d_motion, speed=float(cfg.heart3d_speed), fx=cfg.heart3d_fx,
            gradient=heart3d_gradient(cfg), grad_angle=float(cfg.heart3d_gangle),
        )
    paint_readout(
        p, float(w),
        ReadoutState(
            hr=int(bpm), connected=True, show_data=True, pulse=0.0,
            heart_image=load_heart_pixmap(cfg.heart, root), status_text="", tick_time=t,
            history=preview_history(int(bpm)), decor_on=cfg.decor_on, heart_3d=heart_3d,
            music_playing=bool(music_playing),
        ),
        cfg, t, font_a, font_b,
    )
    zi = zone_index(int(bpm))
    label = cfg.zone_name(zi)
    zcol = QColor(ZONE_COLORS[zi])
    paint_header(p, float(w), HeaderState(
        locked=False, panel_open=False, label=label, label_color=zcol, accent=font_a,
        hr=int(bpm), zones=zones, layout=layout,
    ))
    paint_outer_frame(p, float(h), float(w), float(getattr(cfg, "bg_opacity", 100)),
                      style=(int(getattr(cfg, "frame_style", 0))
                             if bool(getattr(cfg, "frame_on", True)) else 1))
    p.end()
    return pix


class StatePreviewCache:
    """5 张档位缩略图的轻量缓存（复用一个背景缓存，配置变化自动失效）。"""

    def __init__(self, root=None, device_name_provider=None) -> None:
        self.root = root
        self._device_name_provider = device_name_provider
        self._bg = BackgroundCache()
        self._entries: dict[int, tuple[tuple, QPixmap]] = {}

    def _device_name(self) -> str:
        if callable(self._device_name_provider):
            try:
                return str(self._device_name_provider() or "")
            except Exception:
                return ""
        return ""

    def get(self, cfg: BgCfg, bpm: int) -> QPixmap:
        dev_name = self._device_name()
        key = state_preview_key(cfg, int(bpm), self.root, dev_name)
        entry = self._entries.get(int(bpm))
        if entry is not None and entry[0] == key:
            return entry[1]
        pix = render_state_preview(cfg, int(bpm), root=self.root, bg_cache=self._bg,
                                   device_name=dev_name or "心率设备")
        self._entries[int(bpm)] = (key, pix)
        return pix

    def clear(self) -> None:
        self._entries.clear()