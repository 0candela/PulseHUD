"""辅助窗口统一外观主题管理器与统一表面绘制入口。

职责：
  · AuxThemeManager：独立主题状态、草稿预览、保存提交、取消回滚、恢复默认、changed 信号；
  · 已打开辅助窗口的自动/显式注册，主题变化时实时刷新；新窗口绘制时自动读取当前主题；
  · 统一表面绘制（背景、边框、圆角、窗口内柔和阴影），只改变背景 Alpha，
    不修改窗口整体透明度，也不触碰 MainWindow / SparkWindow / WorldTree；
  · 内部视觉 Token（AuxVisualTokens）：由同一份辅助外观配置派生 panel/card/muted/canvas、
    边框、悬停/选中/禁用与语义强调色，并提供 draw_aux_panel() 统一内部底板绘制入口。

禁止主题管理器调用 MainWindow.apply_config()。
"""

from __future__ import annotations

import math
import weakref
from dataclasses import dataclass, fields
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from .. import paths
from ..config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore

# 内部视觉 Token 支持的基底角色（选中/悬停/禁用通过 draw_aux_panel 状态参数表达）
AUX_PANEL_ROLES: tuple[str, ...] = ("panel", "card", "muted", "canvas")

_DARK_INK_RGB = (10, 16, 30)
_VIEWPORT_RGB = (7, 12, 24)
_BORDER_HIGHLIGHT_RGB = (150, 215, 255)

_AUX_ACCENT_RGB: dict[str, tuple[int, int, int]] = {
    "primary": (56, 232, 255),
    "selected": (56, 232, 255),
    "info": (56, 232, 255),
    "accent": (56, 232, 255),
    "success": (88, 232, 166),
    "ok": (88, 232, 166),
    "warning": (255, 196, 96),
    "warn": (255, 196, 96),
    "danger": (255, 100, 124),
    "error": (255, 100, 124),
    "violet": (150, 140, 250),
    "pink": (244, 114, 182),
}

_EXCLUDED_WIDGETS = {
    ("heartwidget.ui.main_window", "MainWindow"),
    ("heartwidget.ui.spark_window", "SparkWindow"),
    ("heartwidget.ui.desktop_dance_stage", "DesktopDanceStage"),
    ("heartwidget.ui.dialogs.license_dialog", "LicenseDialog"),
}


def _hex_rgb(value: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    try:
        s = str(value).strip().lstrip("#")
        if len(s) == 8:
            s = s[2:]
        if len(s) == 6:
            return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    except (TypeError, ValueError):
        pass
    return fallback


def _mix_rgb(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, float(t)))
    return (
        int(round(a[0] + (b[0] - a[0]) * t)),
        int(round(a[1] + (b[1] - a[1]) * t)),
        int(round(a[2] + (b[2] - a[2]) * t)),
    )


def _luma(rgb: tuple[int, int, int]) -> float:
    return 0.2126 * float(rgb[0]) + 0.7152 * float(rgb[1]) + 0.0722 * float(rgb[2])


def _clamp_int(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(value)))


@dataclass(frozen=True)
class AuxVisualTokens:
    """辅助窗口内部视觉 Token（由 AuxAppearanceConfig 纯函数派生，只读使用）。

    角色说明：
      · panel  内部功能分区 / 大面板底板（同色系、比 card 略深一层）
      · card   普通内容卡片底板
      · muted  次级背景 / 参数行 / 轻量分区
      · canvas 明确例外的内容画布（3D 视口、图表区、全息核心区），始终保证深色可读
      · border / border_strong / card_border / hover_border 中性边框与状态边框
      · hover / disabled / selected* 状态填充与描边
      · accent* 功能语义强调色（主/成功/警告/危险/紫/粉），不随主题底色改变语义

    派生原则：
      · 所有底板的色相来自当前辅助窗口 bg_color（light 预设结合内层阅读雾计算有效底色）；
      · 所有底板 Alpha 与 bg_opacity 联动（默认 90% 时锚定为设置窗现有观感）；
      · 中性边框颜色/透明度由 border_color / border_opacity 派生，关闭边框时中性边框透明；
      · 圆角由 cfg.radius 派生：panel ≤ 16px、card ≤ 12px、control ≤ 10px；
      · 有效底色过亮（自定义亮色）时自动切换为深色阅读底板与更高 Alpha，避免浅字失焦。
    """

    style: str
    bg_color: str
    bg_opacity: int
    border_on: bool
    border_opacity: int
    border_width: int
    surface_rgb: tuple[int, int, int]
    effective_rgb: tuple[int, int, int]
    surface_luma: float
    is_bright_surface: bool
    ink_rgb: tuple[int, int, int]
    panel: QColor
    card: QColor
    muted: QColor
    canvas: QColor
    hover: QColor
    disabled: QColor
    border: QColor
    border_strong: QColor
    card_border: QColor
    hover_border: QColor
    selected: QColor
    selected_alt: QColor
    selected_warm: QColor
    selected_border: QColor
    selected_glow: QColor
    accent: QColor
    accent_success: QColor
    accent_warning: QColor
    accent_danger: QColor
    accent_violet: QColor
    accent_pink: QColor
    radius_window: int
    radius_panel: int
    radius_card: int
    radius_control: int
    hairline_width: float

    def copy(self) -> "AuxVisualTokens":
        values = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if isinstance(value, QColor):
                values[f.name] = QColor(value)
            elif isinstance(value, tuple):
                values[f.name] = tuple(value)
            else:
                values[f.name] = value
        return AuxVisualTokens(**values)

    def accent_for(self, name: str = "primary") -> QColor:
        """按语义取强调色：primary/selected/info、success、warning、danger、violet、pink。"""
        key = str(name or "primary").strip().lower()
        mapping = {
            "primary": self.accent,
            "selected": self.accent,
            "info": self.accent,
            "accent": self.accent,
            "success": self.accent_success,
            "ok": self.accent_success,
            "warning": self.accent_warning,
            "warn": self.accent_warning,
            "danger": self.accent_danger,
            "error": self.accent_danger,
            "violet": self.accent_violet,
            "pink": self.accent_pink,
        }
        return QColor(mapping.get(key, self.accent))

    def role_color(self, role: str = "card") -> QColor:
        key = str(role or "card").strip().lower()
        mapping = {
            "panel": self.panel,
            "card": self.card,
            "muted": self.muted,
            "canvas": self.canvas,
            "hover": self.hover,
            "disabled": self.disabled,
            "border": self.border,
            "border_strong": self.border_strong,
            "card_border": self.card_border,
            "hover_border": self.hover_border,
            "selected": self.selected,
            "accent": self.accent,
        }
        return QColor(mapping.get(key, self.card))

    def role_radius(self, role: str = "card") -> int:
        key = str(role or "card").strip().lower()
        if key in ("panel", "canvas"):
            return self.radius_panel
        if key == "muted":
            return self.radius_control
        return self.radius_card

    def border_for(self, role: str = "card") -> QColor:
        key = str(role or "card").strip().lower()
        if key == "panel":
            return QColor(self.border)
        if key == "card":
            return QColor(self.card_border)
        if key == "canvas":
            return QColor(self.card_border)
        if key == "selected":
            return QColor(self.selected_border)
        if key == "hover":
            return QColor(self.hover_border)
        if key == "strong":
            return QColor(self.border_strong)
        return QColor(self.card_border)

    def alpha_for(self, base_alpha: int, minimum: int = 1) -> int:
        """将旧绘制代码在 90% 默认玻璃下的固定 Alpha 映射到当前背景不透明度。"""
        factor = max(0.35, min(1.15, float(self.bg_opacity) / 90.0))
        return max(int(minimum), min(255, int(round(float(base_alpha) * factor))))

    def to_dict(self) -> dict:
        out = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if isinstance(value, QColor):
                out[f.name] = list(value.getRgb())
            elif isinstance(value, tuple):
                out[f.name] = list(value)
            else:
                out[f.name] = value
        return out


def build_aux_tokens(cfg: AuxAppearanceConfig | None = None) -> AuxVisualTokens:
    """由辅助窗口外观配置派生内部视觉 Token（纯函数，默认玻璃锚定设置窗现有观感）。"""
    cfg = cfg.copy() if isinstance(cfg, AuxAppearanceConfig) else AuxAppearanceConfig()
    surface_rgb = _hex_rgb(cfg.bg_color, (32, 42, 56))

    if cfg.style == "light":
        # 与第一阶段浅色预设的内层阅读雾保持一致：合成后的有效底色用于派生内部底板。
        fog = (14, 22, 36)
        fog_a = 136.0 / 255.0
        effective_rgb = tuple(
            int(round(surface_rgb[i] * (1.0 - fog_a) + fog[i] * fog_a)) for i in range(3)
        )
    else:
        effective_rgb = surface_rgb

    surface_luma = _luma(effective_rgb)
    is_bright_surface = surface_luma >= 165.0

    if cfg.style == "light" or is_bright_surface:
        ink_rgb = _DARK_INK_RGB
    else:
        # 默认玻璃 #202A38 精确派生 (10,16,30)，与设置窗原有卡片填充一致。
        ink_rgb = (
            int(round(surface_rgb[0] * 0.31)),
            int(round(surface_rgb[1] * 0.38)),
            int(round(surface_rgb[2] * 0.54)),
        )

    opacity_factor = max(0.45, min(1.15, float(cfg.bg_opacity) / 90.0))
    style_boost = 1.25 if cfg.style == "light" else 1.0

    if is_bright_surface:
        # 自定义亮色：内部底板保持深色阅读面板并提高 Alpha，避免浅色文字失焦。
        panel_a = _clamp_int(max(110, round(140 * opacity_factor)), 110, 240)
        card_a = _clamp_int(max(84, round(108 * opacity_factor)), 84, 220)
        muted_a = _clamp_int(max(54, round(74 * opacity_factor)), 54, 190)
        canvas_a = _clamp_int(max(170, round(190 * opacity_factor)), 170, 235)
    else:
        panel_a = _clamp_int(round(28 * opacity_factor * style_boost), 10, 180)
        card_a = _clamp_int(round(16 * opacity_factor * style_boost), 5, 120)
        muted_a = _clamp_int(round(12 * opacity_factor * style_boost), 4, 96)
        canvas_a = _clamp_int(round(132 * max(0.72, opacity_factor)), 94, 170)

    panel = QColor(*ink_rgb, panel_a)
    card = QColor(*ink_rgb, card_a)
    muted = QColor(*ink_rgb, muted_a)
    canvas = QColor(*_VIEWPORT_RGB, canvas_a)
    hover = QColor(255, 255, 255, _clamp_int(round(12 * opacity_factor), 4, 22))
    disabled = QColor(*ink_rgb, _clamp_int(round(8 * opacity_factor), 3, 18))

    border_rgb = _hex_rgb(cfg.border_color, (82, 97, 118))
    border_cfg_a = int(round(255.0 * float(cfg.border_opacity) / 100.0))
    if cfg.border_on and border_cfg_a > 0:
        border_mix = _mix_rgb(border_rgb, _BORDER_HIGHLIGHT_RGB, 0.38)
        border_strong_mix = _mix_rgb(border_rgb, _BORDER_HIGHLIGHT_RGB, 0.24)
        card_border_mix = _mix_rgb(border_rgb, _BORDER_HIGHLIGHT_RGB, 0.28)
        hover_border_mix = _mix_rgb(border_rgb, (210, 238, 255), 0.62)
        border_a = _clamp_int(round(border_cfg_a * 0.32), 14, 96)
        strong_a = _clamp_int(round(border_cfg_a * 0.62), 26, 150)
        card_border_a = _clamp_int(round(border_cfg_a * 0.22), 10, 64)
        hover_border_a = _clamp_int(round(border_cfg_a * 0.42), 18, 100)
        if is_bright_surface:
            border_a = max(border_a, 36)
            strong_a = max(strong_a, 70)
            card_border_a = max(card_border_a, 30)
            hover_border_a = max(hover_border_a, 42)
    else:
        border_mix = border_strong_mix = card_border_mix = hover_border_mix = border_rgb
        border_a = strong_a = card_border_a = hover_border_a = 0

    border = QColor(*border_mix, border_a)
    border_strong = QColor(*border_strong_mix, strong_a)
    card_border = QColor(*card_border_mix, card_border_a)
    hover_border = QColor(*hover_border_mix, hover_border_a)

    sel_factor = max(0.55, opacity_factor)
    sel_boost = 1.3 if is_bright_surface else 1.0
    sel_a = _clamp_int(round(26 * sel_factor * sel_boost), 10, 72)
    alt_a = _clamp_int(round(18 * sel_factor * sel_boost), 6, 58)
    warm_a = _clamp_int(round(24 * sel_factor * sel_boost), 8, 64)
    sel_border_a = _clamp_int(round(64 * sel_factor * sel_boost), 24, 110)
    sel_glow_a = _clamp_int(round(34 * sel_factor * sel_boost), 12, 72)
    accent_rgb = _AUX_ACCENT_RGB["primary"]

    selected = QColor(*accent_rgb, sel_a)
    selected_alt = QColor(*_AUX_ACCENT_RGB["violet"], alt_a)
    selected_warm = QColor(*_AUX_ACCENT_RGB["pink"], warm_a)
    selected_border = QColor(150, 228, 255, sel_border_a)
    selected_glow = QColor(56, 180, 235, sel_glow_a)

    accent = QColor(*_AUX_ACCENT_RGB["primary"])
    accent_success = QColor(*_AUX_ACCENT_RGB["success"])
    accent_warning = QColor(*_AUX_ACCENT_RGB["warning"])
    accent_danger = QColor(*_AUX_ACCENT_RGB["danger"])
    accent_violet = QColor(*_AUX_ACCENT_RGB["violet"])
    accent_pink = QColor(*_AUX_ACCENT_RGB["pink"])

    radius_window = int(cfg.radius)
    radius_panel = _clamp_int(round(radius_window * 0.85), 0, 16)
    radius_card = _clamp_int(round(radius_window * 0.67), 0, 12)
    radius_control = _clamp_int(round(radius_window * 0.50), 0, 10)
    hairline_width = round(max(0.8, min(1.5, 0.9 + 0.15 * max(0, int(cfg.border_width) - 1))), 2)

    return AuxVisualTokens(
        style=cfg.style,
        bg_color=cfg.bg_color,
        bg_opacity=int(cfg.bg_opacity),
        border_on=bool(cfg.border_on),
        border_opacity=int(cfg.border_opacity),
        border_width=int(cfg.border_width),
        surface_rgb=tuple(surface_rgb),
        effective_rgb=tuple(effective_rgb),
        surface_luma=float(surface_luma),
        is_bright_surface=bool(is_bright_surface),
        ink_rgb=tuple(ink_rgb),
        panel=panel,
        card=card,
        muted=muted,
        canvas=canvas,
        hover=hover,
        disabled=disabled,
        border=border,
        border_strong=border_strong,
        card_border=card_border,
        hover_border=hover_border,
        selected=selected,
        selected_alt=selected_alt,
        selected_warm=selected_warm,
        selected_border=selected_border,
        selected_glow=selected_glow,
        accent=accent,
        accent_success=accent_success,
        accent_warning=accent_warning,
        accent_danger=accent_danger,
        accent_violet=accent_violet,
        accent_pink=accent_pink,
        radius_window=radius_window,
        radius_panel=radius_panel,
        radius_card=radius_card,
        radius_control=radius_control,
        hairline_width=float(hairline_width),
    )


def is_aux_window(widget) -> bool:
    """判断顶层窗口是否属于普通辅助窗口；主面板、舞台与授权窗明确排除。"""
    if not isinstance(widget, QWidget):
        return False
    try:
        if not widget.isWindow():
            return False
    except RuntimeError:
        return False
    cls = type(widget)
    if (cls.__module__, cls.__name__) in _EXCLUDED_WIDGETS:
        return False
    # 只自动接管本项目自己的窗口，避免误碰 Qt 内部弹窗 / 菜单 / 提示
    return str(cls.__module__).startswith("heartwidget.")


class AuxThemeManager(QObject):
    """辅助窗口外观独立状态机（不读取、不修改 background.ini）。"""

    changed = Signal()

    def __init__(self, store: AuxAppearanceStore | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._store = store if store is not None else AuxAppearanceStore(None)
        self._config = self._store.config.copy()
        self._saved = self._config.copy()
        self._tokens = build_aux_tokens(self._config)
        self._preview_active = False
        self._windows: list[weakref.ReferenceType] = []
        self._strong_windows: list[QWidget] = []
        self.changed.connect(self.refresh_all)

    def _sync_tokens(self) -> None:
        self._tokens = build_aux_tokens(self._config)

    # ------------------------------------------------------------------
    # 配置状态
    # ------------------------------------------------------------------
    @property
    def store(self) -> AuxAppearanceStore:
        return self._store

    @property
    def config(self) -> AuxAppearanceConfig:
        return self._config.copy()

    @property
    def tokens(self) -> AuxVisualTokens:
        """当前配置对应的内部视觉 Token（随 preview / commit / cancel / reload 同步更新）。"""
        return self._tokens

    @property
    def saved_config(self) -> AuxAppearanceConfig:
        return self._saved.copy()

    @property
    def preview_active(self) -> bool:
        return self._preview_active

    def reload(self) -> AuxAppearanceConfig:
        self._config = self._store.load().copy()
        self._saved = self._config.copy()
        self._sync_tokens()
        self._preview_active = False
        self.changed.emit()
        return self.config

    def begin_preview(self) -> AuxAppearanceConfig:
        """进入草稿预览：记录进入前的已保存快照，用于取消/Esc 回滚。"""
        if not self._preview_active:
            self._saved = self._config.copy()
            self._preview_active = True
        return self.config

    def preview(self, cfg: AuxAppearanceConfig) -> AuxAppearanceConfig:
        """实时预览草稿（不立即写盘）；所有已注册辅助窗口会收到 changed 信号并重绘。"""
        if not self._preview_active:
            self._saved = self._config.copy()
            self._preview_active = True
        new_cfg = AuxAppearanceConfig.from_dict(cfg.to_dict()) if isinstance(cfg, AuxAppearanceConfig) else AuxAppearanceConfig()
        changed = new_cfg.to_dict() != self._config.to_dict()
        self._config = new_cfg
        self._sync_tokens()
        if changed:
            self.changed.emit()
        return self.config

    def commit(self, cfg: AuxAppearanceConfig | None = None) -> AuxAppearanceConfig:
        """保存并提交当前草稿（或传入的新配置），只写入 aux_appearance.json。"""
        target = (cfg if cfg is not None else self._config).copy()
        target = AuxAppearanceConfig.from_dict(target.to_dict())
        self._store.save(target)
        self._config = target.copy()
        self._saved = target.copy()
        self._sync_tokens()
        self._preview_active = False
        self.changed.emit()
        return self.config

    def cancel_preview(self) -> AuxAppearanceConfig:
        """取消草稿预览并回滚到进入预览前的状态；不写盘。"""
        if self._preview_active:
            self._config = self._saved.copy()
            self._sync_tokens()
            self._preview_active = False
            self.changed.emit()
        return self.config

    def reset_defaults(self) -> AuxAppearanceConfig:
        """恢复默认外观：预览中则回滚草稿，非预览状态则直接保存默认配置。"""
        if self._preview_active:
            return self.preview(AuxAppearanceConfig())
        return self.commit(AuxAppearanceConfig())

    # ------------------------------------------------------------------
    # 辅助窗口注册与实时刷新
    # ------------------------------------------------------------------
    def register_window(self, widget) -> None:
        if not isinstance(widget, QWidget):
            return
        if any(ref() is widget for ref in self._windows if ref() is not None):
            return
        if widget in self._strong_windows:
            return
        try:
            self._windows.append(weakref.ref(widget))
        except TypeError:
            # 极端情况下底层对象不支持 weakref 时退回强引用（随窗口生命周期有限）
            self._strong_windows.append(widget)

    def _live_windows(self) -> list[QWidget]:
        out: list[QWidget] = []
        alive: list[weakref.ReferenceType] = []
        for ref in self._windows:
            w = ref()
            if w is not None:
                alive.append(ref)
                out.append(w)
        self._windows = alive
        for w in list(self._strong_windows):
            try:
                w.isVisible()
            except RuntimeError:
                self._strong_windows.remove(w)
                continue
            out.append(w)
        return out

    def refresh_all(self) -> None:
        for w in self._live_windows():
            try:
                hook = getattr(w, "_on_aux_theme_changed", None)
                if callable(hook):
                    hook()
            except Exception:
                pass
            try:
                w.update()
            except RuntimeError:
                pass

    def window_count(self) -> int:
        return len(self._live_windows())


_global_manager: AuxThemeManager | None = None


def get_manager() -> AuxThemeManager:
    global _global_manager
    if _global_manager is None:
        _global_manager = AuxThemeManager(AuxAppearanceStore(paths.aux_appearance_file()))
    return _global_manager


def manager_for_path(path: str | Path | None) -> AuxThemeManager:
    """按配置文件路径取得管理器：默认用户数据路径共享全局实例，临时路径隔离。"""
    global _global_manager
    default_path = paths.aux_appearance_file().resolve()
    target = Path(path).resolve() if path is not None else default_path
    if target == default_path:
        return get_manager()
    return AuxThemeManager(AuxAppearanceStore(target))


def set_active_manager(manager: AuxThemeManager | None) -> None:
    """测试/应用初始化注入当前活动管理器（None 则下次懒加载默认配置）。"""
    global _global_manager
    _global_manager = manager


def reset_active_manager() -> None:
    set_active_manager(None)


def current_config() -> AuxAppearanceConfig:
    return get_manager().config


def register_aux_window(widget, manager: AuxThemeManager | None = None) -> None:
    if not isinstance(widget, QWidget):
        return
    try:
        (manager or get_manager()).register_window(widget)
    except Exception:
        pass


# ----------------------------------------------------------------------
# 内部视觉 Token 与公共绘制接口
# ----------------------------------------------------------------------
def get_aux_tokens(cfg: AuxAppearanceConfig | AuxVisualTokens | None = None) -> AuxVisualTokens:
    """取当前内部视觉 Token；传配置则即时派生，传 None 则读当前活动管理器。"""
    if isinstance(cfg, AuxVisualTokens):
        return cfg
    if isinstance(cfg, AuxAppearanceConfig):
        return build_aux_tokens(cfg)
    return get_manager().tokens


def current_tokens() -> AuxVisualTokens:
    """当前活动管理器的内部视觉 Token（只读使用）。"""
    return get_manager().tokens


def _coerce_tokens(tokens: AuxVisualTokens | AuxAppearanceConfig | None) -> AuxVisualTokens:
    if isinstance(tokens, AuxVisualTokens):
        return tokens
    if isinstance(tokens, AuxAppearanceConfig):
        return build_aux_tokens(tokens)
    return get_aux_tokens()


def resolve_aux_accent(accent: QColor | str | None = None,
                       tokens: AuxVisualTokens | AuxAppearanceConfig | None = None) -> QColor:
    """解析语义强调色：可传 QColor 或 primary/selected/success/warning/danger 等名称。"""
    tk = _coerce_tokens(tokens)
    if isinstance(accent, QColor):
        return QColor(accent)
    return tk.accent_for(str(accent) if accent else "primary")


def aux_role_color(role: str = "card",
                   tokens: AuxVisualTokens | AuxAppearanceConfig | None = None) -> QColor:
    """按 Token 角色取颜色：panel/card/muted/canvas/selected/hover/disabled/border/accent。"""
    return _coerce_tokens(tokens).role_color(role)


def aux_border_color(role: str = "card",
                     tokens: AuxVisualTokens | AuxAppearanceConfig | None = None) -> QColor:
    """按角色取边框色：panel/card/muted/canvas 使用中性边框，selected/hover/strong 使用对应状态边框。"""
    tk = _coerce_tokens(tokens)
    key = str(role or "card").strip().lower()
    if key == "muted":
        key = "card"
    return tk.border_for(key)


def aux_role_radius(role: str = "card",
                    tokens: AuxVisualTokens | AuxAppearanceConfig | None = None) -> int:
    """按角色取圆角：panel/canvas ≤16、card ≤12、muted/control ≤10，均由 cfg.radius 派生。"""
    tk = _coerce_tokens(tokens)
    return tk.role_radius(role)


def aux_panel_path(rect: QRectF, *, role: str = "card", radius: float | None = None,
                   tokens: AuxVisualTokens | AuxAppearanceConfig | None = None) -> QPainterPath:
    """生成内部面板/卡片的圆角路径；圆角默认取角色 Token 并夹紧到矩形尺寸以内。"""
    tk = _coerce_tokens(tokens)
    key = str(role or "card").strip().lower()
    if key not in AUX_PANEL_ROLES:
        key = "card"
    r = QRectF(rect)
    rad = float(tk.role_radius(key) if radius is None else radius)
    rad = max(0.0, min(rad, min(r.width(), r.height()) / 2.0))
    path = QPainterPath()
    if rad <= 0.01:
        path.addRect(r)
    else:
        path.addRoundedRect(r, rad, rad)
    return path


def _diag_gradient(rect: QRectF, stops: list[tuple[float, QColor]], angle: float = 20.0) -> QLinearGradient:
    """与设置窗选中卡片一致的斜向渐变（默认 20°）。"""
    cx, cy = rect.center().x(), rect.center().y()
    rad = math.radians(float(angle))
    ux, uy = math.cos(rad), math.sin(rad)
    half = (abs(ux) * rect.width() + abs(uy) * rect.height()) / 2.0
    grad = QLinearGradient(cx - ux * half, cy - uy * half, cx + ux * half, cy + uy * half)
    for pos, col in stops:
        grad.setColorAt(max(0.0, min(1.0, float(pos))), col)
    return grad


def draw_aux_panel(p: QPainter, rect: QRectF, *, role: str = "card",
                   radius: float | None = None,
                   selected: bool = False, hover: bool = False, disabled: bool = False,
                   accent: QColor | str | None = None, border: bool = True,
                   glow: bool = False,
                   tokens: AuxVisualTokens | AuxAppearanceConfig | None = None) -> QPainterPath:
    """统一的辅助窗口内部底板绘制入口（不修改调用方的文字/图标/控件不透明度）。

    参数：
      · rect       目标矩形（逻辑坐标）。
      · role       基底角色：panel（功能分区）、card（内容卡片）、muted（次级背景）、
                   canvas（内容画布，深色可读例外）。
      · radius     显式圆角；省略时使用角色 Token（由辅助窗口圆角配置派生）。
      · selected   选中态：使用统一低透明度强调色渐变 + 柔光 + 选中描边。
      · hover      悬停态：叠加 Token 悬停薄雾并切换到 hover 边框。
      · disabled   禁用态：降低底板 Alpha 并弱化边框，文字由调用方按原逻辑处理。
      · accent     语义强调色（QColor 或 success/warning/danger/selected 等名称）；
                   仅影响选中/悬停光效，不改变统一底板色。
      · border     是否绘制描边/光效描边；False 时只保留填充。
      · glow       非选中态也绘制强调色柔光描边（用于提示/高优先级卡片）。
      · tokens     显式 Token（测试或特殊预览使用）；省略时读取当前 AuxThemeManager。

    返回绘制使用的 QPainterPath，调用方可继续 setClipPath(path) 绘制内容。
    """
    tk = _coerce_tokens(tokens)
    key = str(role or "card").strip().lower()
    if key not in AUX_PANEL_ROLES:
        key = "card"
    r = QRectF(rect)
    if r.width() <= 0 or r.height() <= 0:
        return QPainterPath()
    path = aux_panel_path(r, role=key, radius=radius, tokens=tk)
    accent_color = resolve_aux_accent(accent, tk) if accent is not None else QColor(tk.accent)
    accent_rgb = (accent_color.red(), accent_color.green(), accent_color.blue())

    p.save()
    if selected:
        if accent is not None:
            fill0 = QColor(*accent_rgb, tk.selected.alpha())
            fill1 = QColor(*_mix_rgb(accent_rgb, (150, 140, 250), 0.50), tk.selected_alt.alpha())
            fill2 = QColor(*_mix_rgb(accent_rgb, (244, 114, 182), 0.40), tk.selected_warm.alpha())
            sel_border = QColor(*_mix_rgb(accent_rgb, (235, 250, 255), 0.55), tk.selected_border.alpha())
            sel_glow = QColor(*_mix_rgb(accent_rgb, (0, 0, 0), 0.18), tk.selected_glow.alpha())
        else:
            fill0 = QColor(tk.selected)
            fill1 = QColor(tk.selected_alt)
            fill2 = QColor(tk.selected_warm)
            sel_border = QColor(tk.selected_border)
            sel_glow = QColor(tk.selected_glow)
        if border and sel_glow.alpha() > 0:
            glow_pen = QPen(sel_glow, 4.2)
            glow_pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(glow_pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        grad = _diag_gradient(r, [(0.0, fill0), (0.6, fill1), (1.0, fill2)], 20.0)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(grad))
        p.drawPath(path)
        if border and sel_border.alpha() > 0:
            p.setPen(QPen(sel_border, tk.hairline_width))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
    elif disabled:
        fill = QColor(tk.role_color(key))
        fill.setAlpha(max(4, int(round(fill.alpha() * 0.55))))
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawPath(path)
        if border and tk.card_border.alpha() > 0:
            weak = QColor(tk.card_border)
            weak.setAlpha(max(0, weak.alpha() // 2))
            if weak.alpha() > 0:
                p.setPen(QPen(weak, tk.hairline_width))
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)
    else:
        if glow and border:
            glow_col = QColor(accent_color)
            glow_col.setAlpha(tk.selected_glow.alpha())
            glow_pen = QPen(glow_col, max(2.4, tk.hairline_width * 3.0))
            glow_pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(glow_pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        fill = QColor(tk.role_color(key))
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawPath(path)
        if hover:
            p.setPen(Qt.NoPen)
            p.setBrush(tk.hover)
            p.drawPath(path)
            border_col = QColor(tk.hover_border)
        else:
            border_col = tk.border_for(key)
        if border and border_col.alpha() > 0:
            width = max(tk.hairline_width, 1.0) if key == "panel" else tk.hairline_width
            p.setPen(QPen(border_col, width))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
    p.restore()
    return path


class AuxThemeWindowFilter(QObject):
    """应用级事件过滤器：辅助窗口首次 Show 时自动加入主题刷新注册表。"""

    def __init__(self, manager: AuxThemeManager | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._manager = manager

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt 接口命名
        try:
            if event.type() == QEvent.Type.Show and is_aux_window(watched):
                register_aux_window(watched, self._manager)
        except Exception:
            pass
        return False


# ----------------------------------------------------------------------
# 统一表面绘制
# ----------------------------------------------------------------------
def aux_surface_path(rect: QRectF, cfg: AuxAppearanceConfig | None = None, *,
                     radius: float | None = None) -> QPainterPath:
    cfg = cfg or current_config()
    rad = float(cfg.radius if radius is None else radius)
    rad = max(0.0, min(rad, min(rect.width(), rect.height()) / 2.0))
    path = QPainterPath()
    if rad <= 0.01:
        path.addRect(rect)
    else:
        path.addRoundedRect(rect, rad, rad)
    return path


def aux_radius(cfg: AuxAppearanceConfig | None = None) -> float:
    return float((cfg or current_config()).radius)


def draw_aux_surface(p: QPainter, rect: QRectF, cfg: AuxAppearanceConfig | None = None, *,
                     radius: float | None = None) -> None:
    """在 rect 内绘制统一辅助窗口表面（背景 + 柔和阴影 + 边框）。

    只对背景填充使用 bg_opacity 对应的 Alpha；窗口内容（文字/图标/按钮/输入框）
    由各窗口原样绘制，不整体透明。调用方负责裁剪后续内容时使用 begin_aux_surface。
    """
    cfg = cfg or current_config()
    rect = QRectF(rect)
    w, h = rect.width(), rect.height()
    if w <= 0 or h <= 0:
        return
    rad = float(cfg.radius if radius is None else radius)
    rad = max(0.0, min(rad, min(w, h) / 2.0))
    path = aux_surface_path(rect, cfg, radius=rad)

    br, bg, bb = _hex_rgb(cfg.bg_color, (32, 42, 56))
    alpha = max(0, min(255, int(round(255.0 * float(cfg.bg_opacity) / 100.0))))

    # 1) 背景填充：同色系轻微上下渐变，保持背景不透明度恒定；文字等控件不受影响
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    top = QColor(min(255, br + 9), min(255, bg + 11), min(255, bb + 13), alpha)
    mid = QColor(br, bg, bb, alpha)
    bot = QColor(max(0, int(br * 0.86)), max(0, int(bg * 0.88)), max(0, int(bb * 0.92)), alpha)
    grad.setColorAt(0.0, top)
    grad.setColorAt(0.45, mid)
    grad.setColorAt(1.0, bot)
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(grad))
    p.drawPath(path)

    if cfg.style == "glass":
        # 深色磨砂玻璃：左上青蓝微光 + 右下淡紫微光，保持低 Alpha
        halo = QRadialGradient(rect.left() + w * 0.12, rect.top() + h * 0.02, max(90.0, min(220.0, w * 0.65)))
        halo.setColorAt(0.0, QColor(74, 214, 255, 18))
        halo.setColorAt(1.0, QColor(74, 214, 255, 0))
        p.fillPath(path, QBrush(halo))
        halo2 = QRadialGradient(rect.right() - w * 0.08, rect.bottom() - h * 0.02, max(80.0, min(200.0, w * 0.55)))
        halo2.setColorAt(0.0, QColor(168, 132, 255, 13))
        halo2.setColorAt(1.0, QColor(168, 132, 255, 0))
        p.fillPath(path, QBrush(halo2))
    elif cfg.style == "light":
        # 浅色半透明：浅色磨砂底 + 可读性内层深色薄雾，避免原有浅色文字在浅底上失焦；
        # 边缘仍保留浅色玻璃边框与高光观感。
        inner = rect.adjusted(3.0, 3.0, -3.0, -3.0)
        if inner.width() > 2 and inner.height() > 2:
            inner_path = aux_surface_path(inner, cfg, radius=max(0.0, rad - 3.0))
            p.fillPath(inner_path, QColor(14, 22, 36, 136))

    # 2) 窗口内柔和阴影（不改变窗口尺寸/命中区；强度与模糊可调）
    if cfg.shadow_on and cfg.shadow_strength > 0:
        strength = float(cfg.shadow_strength) / 100.0
        blur = float(cfg.shadow_blur)
        max_a = max(0, min(80, int(round(58 * strength))))
        if blur > 0.5:
            strip_h = min(h * 0.38, max(8.0, blur * 0.85 + 4.0))
            sg = QLinearGradient(0.0, rect.bottom() - strip_h, 0.0, rect.bottom())
            sg.setColorAt(0.0, QColor(0, 0, 0, 0))
            sg.setColorAt(0.55, QColor(0, 0, 0, int(max_a * 0.35)))
            sg.setColorAt(1.0, QColor(0, 0, 0, int(max_a * 0.85)))
            p.fillRect(QRectF(rect.left(), rect.bottom() - strip_h, w, strip_h), QBrush(sg))

            steps = max(2, min(10, int(round(blur / 4.0)) or 2))
            edge_span = min(blur * 0.55, min(w, h) * 0.10)
            for i in range(steps):
                frac = float(i + 1) / float(steps)
                inset = frac * edge_span * 0.72
                a = max(0, int(round(22 * strength * (1.0 - frac) ** 1.4)))
                if a <= 0:
                    continue
                p.setBrush(Qt.NoBrush)
                pen = QPen(QColor(0, 0, 0, a), max(1.4, blur / float(steps)))
                pen.setJoinStyle(Qt.RoundJoin)
                p.setPen(pen)
                p.drawPath(aux_surface_path(rect.adjusted(inset, inset, -inset, -inset),
                                            cfg, radius=max(0.0, rad - inset)))
        else:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(0, 0, 0, max_a), 1.6))
            inner = rect.adjusted(1.0, 1.0, -1.0, -1.0)
            p.drawPath(aux_surface_path(inner, cfg, radius=max(0.0, rad - 1.0)))
    p.restore()

    # 3) 边框
    if cfg.border_on and cfg.border_width > 0 and cfg.border_opacity > 0:
        cr, cg, cb = _hex_rgb(cfg.border_color, (82, 97, 118))
        ba = max(0, min(255, int(round(255.0 * float(cfg.border_opacity) / 100.0))))
        bw = float(cfg.border_width)
        inset = bw / 2.0
        border_rect = rect.adjusted(inset, inset, -inset, -inset)
        bpath = aux_surface_path(border_rect, cfg, radius=max(0.0, rad - inset))
        p.save()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(cr, cg, cb, ba), bw))
        p.drawPath(bpath)
        p.restore()


def begin_aux_surface(p: QPainter, rect: QRectF | None = None, cfg: AuxAppearanceConfig | None = None, *,
                      radius: float | None = None, clip: bool = True):
    """绘制统一表面并保存 painter 状态；返回 (cfg, False, radius)，需调用 end_aux_surface。

    兼容旧 begin_hud_dialog/end_hud_dialog 的三元组返回签名。
    """
    cfg = (cfg or current_config()).copy()
    rect = QRectF(rect) if rect is not None else QRectF(0, 0, 0, 0)
    rad = float(cfg.radius if radius is None else radius)
    p.save()
    if clip:
        p.setClipPath(aux_surface_path(rect, cfg, radius=rad), Qt.IntersectClip)
    draw_aux_surface(p, rect, cfg, radius=rad)
    return cfg, False, rad


def end_aux_surface(p: QPainter) -> None:
    p.restore()