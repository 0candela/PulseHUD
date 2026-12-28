"""所有设置类弹窗共用的轻量化赛博全息 HUD 壳层。

把「调律」设置页 / 监测面板的材质规则统一到各个子设置窗：
- 0% 背景不透明度：纯透，不垫黑底，只保留 1px 发丝边与顶部微高光；
- 非 0%：按 background.ini 的 bg_opacity 线性缩放 rgba(10,16,30,0.50) 磨砂底；
- 圆角 18px；开启「主界面边框 → 设置 / 功能设置」同步时改为 20px 圆角并叠加所选外框；
- 不使用系统 Acrylic，避免低不透明度时垫出黑色矩形底板。
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter

from ..hud_motion import GLASS_ALPHA, SETTINGS_GLASS_ALPHA
from ..painters.background import page_frame_sync_enabled, paint_page_outer_frame
from ..painters.primitives import rounded_path


def _valid_cfg(cfg) -> bool:
    return cfg is not None and hasattr(cfg, "bg_opacity")


def resolve_hud_cfg(owner):
    """沿窗口父子链寻找当前背景配置；都找不到时回退读取 background.ini。"""
    seen: set[int] = set()
    cur = owner
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        for attr in ("cfg", "_cfg"):
            try:
                cfg = getattr(cur, attr, None)
            except Exception:
                cfg = None
            if _valid_cfg(cfg):
                return cfg
        for attr in ("_page_frame_cfg", "_cfg_provider", "cfg_provider"):
            try:
                getter = getattr(cur, attr, None)
            except Exception:
                getter = None
            if callable(getter):
                try:
                    cfg = getter()
                except Exception:
                    cfg = None
                if _valid_cfg(cfg):
                    return cfg
        try:
            cur = cur.parent()
        except Exception:
            break
    try:
        from ...config.settings import BgCfg
        return BgCfg()
    except Exception:
        return None


def hud_bg_opacity(cfg) -> float:
    try:
        return max(0.0, min(100.0, float(getattr(cfg, "bg_opacity", 100))))
    except (TypeError, ValueError):
        return 100.0


def begin_hud_dialog(p: QPainter, owner, w: float, h: float, *, scope: str = "settings"):
    """绘制统一辅助窗口表面并设置圆角裁剪；返回 (cfg, synced, radius)，最后需调用 end_hud_dialog。

    统一辅助外观上线后，所有普通 HUD 辅助窗口只读取 aux_appearance.json，
    不再跟随 background.ini 的 bg_opacity / frame_sync_settings / frame_sync_panel。
    """
    from ..aux_theme import begin_aux_surface, register_aux_window

    register_aux_window(owner)
    return begin_aux_surface(p, QRectF(0.0, 0.0, float(w), float(h)))


def end_hud_dialog(p: QPainter, cfg, synced: bool, w: float, h: float, *,
                   scope: str = "settings", dpr: float = 1.0) -> None:
    """关闭 begin_hud_dialog 的裁剪保存；旧主界面外框同步已停用。"""
    p.restore()


def dialog_is_synced(owner, *, scope: str = "settings") -> bool:
    """兼容接口：辅助窗口不再根据主界面旧同步开关叠加外框。"""
    return False