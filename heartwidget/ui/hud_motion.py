"""全息 HUD 统一动效与材质参数（三面板共用）。

- 进出动效：180~240ms，cubic-bezier(0.22, 1, 0.36, 1)，垂直位移 6px，扫描线淡入淡出
- 材质：0% 纯透 / 低透磨砂（rgba(10,16,30,0.28) + blur 14），发丝边 rgba(120,220,255,0.14)
"""

from __future__ import annotations

# cubic-bezier(0.22, 1, 0.36, 1) 等价于 easeOutQuint
DUR_IN = 200
DUR_OUT = 180
SHIFT_Y = 6.0

CYAN = (56, 232, 255)
PINK = (244, 114, 182)
GLASS_TINT = (10, 16, 30)
GLASS_ALPHA = 71          # 0.28 * 255（主窗/监测面板轻量半透）
SETTINGS_GLASS_ALPHA = 128  # 0.50 * 255（设置页底板：稍加强对比度，保证文字清晰又不厚重）
HAIR_ALPHA = 36           # 0.14 * 255
TOP_HIGHLIGHT_ALPHA = 41  # 0.16 * 255


def hud_ease(x: float) -> float:
    """cubic-bezier(0.22, 1, 0.36, 1) / easeOutQuint。"""
    t = max(0.0, min(1.0, float(x)))
    u = 1.0 - t
    return 1.0 - u * u * u * u * u


def glass_alpha_for(bg_opacity: float | None, base: int = GLASS_ALPHA) -> int:
    """按背景不透明度线性取半透明底 alpha：0→0，1%→1，100%→base（约 0.28），过渡连续无跳变。"""
    try:
        v = max(0.0, min(100.0, float(bg_opacity)))
    except Exception:
        v = 100.0
    if v <= 0.0:
        return 0
    return max(1, min(255, int(round(base * v / 100.0))))


def scanline_y(rect_top: float, rect_h: float, progress: float) -> float:
    e = hud_ease(progress)
    return rect_top + rect_h * e