"""设计令牌：颜色解析（AARRGGBB）、字体加载、六档字体样式。

只负责「颜色 / 字体」这类基础设计变量；控件 QSS 样式工厂在 styles.py，
矢量绘制原语在 painters/ 包，交互控件在 widgets/ 包。
"""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase

from .. import paths
from ..config.presets import FONT_STYLE_NAMES

_FONT_CANDIDATES: tuple[tuple[str, ...], ...] = (
    ("Chakra Petch", "Chakra Petch SemiBold", "Bahnschrift", "Segoe UI"),
    ("Bahnschrift SemiBold SemiCondensed", "Bahnschrift", "Segoe UI"),
    ("Cascadia Code SemiBold", "Cascadia Code", "Cascadia Mono", "Consolas", "Courier New"),
    ("Bahnschrift SemiBold", "Bahnschrift", "Segoe UI"),
    ("Impact", "Haettenschweiler", "Arial Black"),
    ("Arial Black", "Bahnschrift", "Segoe UI"),
)

# 中文回退字体链：主字体（Chakra Petch 等）没有中文字形时，Qt 按顺序逐字回退
CJK_FALLBACK_FAMILIES: tuple[str, ...] = (
    "Microsoft YaHei UI", "Microsoft YaHei", "SimHei", "Noto Sans CJK SC",
    "Noto Sans SC", "WenQuanYi Micro Hei", "PingFang SC", "Segoe UI",
)

_fonts_loaded = False
_available_families: set[str] | None = None


def ensure_fonts() -> None:
    """加载 程序\\字体 目录下的字体，并确保系统中文字体可用。只执行一次。"""
    global _fonts_loaded, _available_families
    if _fonts_loaded:
        return
    _fonts_loaded = True
    fdir = paths.fonts_dir()
    if fdir.is_dir():
        for f in sorted(fdir.iterdir()):
            if f.suffix.lower() in (".ttf", ".otf", ".ttc"):
                try:
                    QFontDatabase.addApplicationFont(str(f))
                except Exception:
                    pass
    # 部分渲染后端（例如离屏渲染）默认字体库缺少中文字体，这里显式挂载 Windows 自带中文字体
    if os.name == "nt":
        win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        for name in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf"):
            fp = win_fonts / name
            if fp.is_file():
                try:
                    QFontDatabase.addApplicationFont(str(fp))
                except Exception:
                    pass
    _available_families = set(QFontDatabase.families())


def color(argb: str, fallback: str = "#38E8FF", alpha: int | None = None) -> QColor:
    """'FF38E8FF' / '#38E8FF' / '0xAARRGGBB' → QColor；alpha 指定时覆盖透明度。"""
    c = QColor(fallback)
    s = (argb or "").strip().lstrip("#")
    if s.lower().startswith("0x"):
        s = s[2:]
    try:
        v = int(s, 16)
        if len(s) <= 6:
            v |= 0xFF000000
        parsed = QColor((v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF, (v >> 24) & 0xFF)
        if parsed.isValid():
            c = parsed
    except (ValueError, TypeError):
        pass
    if alpha is not None:
        c.setAlpha(max(0, min(255, int(alpha))))
    return c


def to_argb(c: QColor) -> str:
    """QColor → 8 位大写 'AARRGGBB'（与 C# ColorHex 一致）。"""
    return f"{c.alpha():02X}{c.red():02X}{c.green():02X}{c.blue():02X}"


def with_alpha(c: QColor, alpha: int) -> QColor:
    out = QColor(c)
    out.setAlpha(max(0, min(255, int(alpha))))
    return out


def rgba(r: int, g: int, b: int, a: int = 255) -> str:
    return f"rgba({r}, {g}, {b}, {a})"


def _first_family(style_index: int) -> str:
    ensure_fonts()
    fams = _available_families or set()
    for name in _FONT_CANDIDATES[max(0, min(5, int(style_index)))]:
        if name in fams:
            return name
    return "Segoe UI"


def make_font(pixel_size: int, style_index: int = 0, bold: bool = True, letter_spacing: float = 0.0) -> QFont:
    """按六档字体样式构造 QFont；pixel_size 为像素高度；自动附带中文回退字体链。"""
    ensure_fonts()
    idx = max(0, min(5, int(style_index)))
    primary = _first_family(idx)
    f = QFont()
    families = [primary] + [x for x in CJK_FALLBACK_FAMILIES if x != primary]
    f.setFamilies(families)
    f.setPixelSize(max(1, int(pixel_size)))
    f.setBold(bold)
    if idx == 3:
        f.setItalic(True)
    if idx == 2:
        f.setStyleHint(QFont.Monospace)
    if idx in (4, 5):
        f.setWeight(QFont.Weight.Black)
    if letter_spacing:
        f.setLetterSpacing(QFont.PercentageSpacing, 100 + letter_spacing)
    return f