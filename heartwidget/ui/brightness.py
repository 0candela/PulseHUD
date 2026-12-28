"""全局亮度：按页面作用范围对顶层窗口压暗 / 提亮（不碰系统屏幕亮度）。

做法：给每个顶层窗口挂一个轻量 ``QGraphicsEffect``（``_BrightnessEffect``）：
- 0%..100%：在离屏合成层里用 ``SourceAtop`` 叠一层纯黑遮罩——只压暗已有像素，
  不会把透明圆角 / 异形窗的透明区域涂黑。
- 100%..200%：对窗口像素做 RGB 乘法提亮（100%=原始亮度，200%=两倍亮度），
  只改颜色不碰 alpha，透明圆角 / 异形区域仍保持透明。
通过 ``QApplication`` 事件过滤器在窗口 ``Show`` 时自动接管后创建的新窗口
（监测面板、设置窗、任务模式页、各类功能窗等），无需逐窗改 ``paintEvent``。

页面作用范围（``brightness_scopes`` 位掩码）：
- 1 = 主页面，2 = 设置页面，4 = 功能页面，7 = 全部页面（默认，兼容旧版全局亮度）
- 勾选哪些页面，这些页面按滑杆亮度生效；未勾选的页面固定按 100% 原始亮度显示。
- 0 = 一个都不勾，所有页面都按 100% 显示。

取值约定：``brightness`` 为 0..200 的整数百分比：
- 100 = 原始亮度（不挂特效）
- 0 = 最暗（按 ``MAX_DIM`` 压到原亮度的约 16%，保留最低可见度以便还能拖回来）
- 200 = 两倍软件提亮（RGB × 2.0）
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QGraphicsEffect, QWidget

from ..config.settings import (
    BRIGHTNESS_SCOPE_FEATURE,
    BRIGHTNESS_SCOPE_MAIN,
    BRIGHTNESS_SCOPE_SETTINGS,
    BRIGHTNESS_SCOPES_ALL,
    clamp_brightness_scopes,
)

# 100% → 0% 时最多压暗 84%（0% 仍有约 16% 原始亮度）
MAX_DIM = 0.84
MAX_BRIGHTNESS = 200
DEFAULT_BRIGHTNESS = 100

_SCOPE_BITS = {
    "main": BRIGHTNESS_SCOPE_MAIN,
    "settings": BRIGHTNESS_SCOPE_SETTINGS,
    "feature": BRIGHTNESS_SCOPE_FEATURE,
}
# 顶层窗口所属模块 → 页面分组；未登记的功能窗默认归「功能页面」，未知弹窗按父窗口链继承。
_MODULE_SCOPES = {
    "heartwidget.ui.main_window": "main",
    "heartwidget.ui.dialogs.close_dialog": "main",
    "heartwidget.ui.dialogs.license_dialog": "main",
    "heartwidget.ui.dialogs.settings_dialog": "settings",
    "heartwidget.ui.dialogs.module_settings_dialog": "settings",
    "heartwidget.ui.dialogs.soundwave_dialog": "settings",
    "heartwidget.ui.dialogs.base_pattern_dialog": "settings",
    "heartwidget.ui.dialogs.soul_sync_dialog": "settings",
    "heartwidget.ui.dialogs.music_logic_dialog": "settings",
    "heartwidget.ui.dialogs.global_presets_dialog": "settings",
    "heartwidget.ui.dialogs.presets_dialog": "settings",
    "heartwidget.ui.dialogs.color_picker": "settings",
}


def _widget_scope_hint(widget) -> str | None:
    if widget is None:
        return None
    try:
        prop = widget.property("brightness_scope")
        if isinstance(prop, str) and prop in _SCOPE_BITS:
            return prop
        attr = getattr(widget, "brightness_scope", None)
        if isinstance(attr, str) and attr in _SCOPE_BITS:
            return attr
        return _MODULE_SCOPES.get(type(widget).__module__)
    except RuntimeError:
        return None


def window_scope(widget) -> str:
    """返回窗口所属页面：``main``（主页面）/ ``settings``（设置页面）/ ``feature``（功能页面）。"""
    current = widget
    depth = 0
    while current is not None and depth < 8:
        scope = _widget_scope_hint(current)
        if scope is not None:
            return scope
        try:
            current = current.parentWidget() if isinstance(current, QWidget) else None
        except RuntimeError:
            break
        depth += 1
    return "feature"


def scope_bit(scope: str) -> int:
    return _SCOPE_BITS.get(str(scope), BRIGHTNESS_SCOPE_FEATURE)


def window_scope_bit(widget) -> int:
    return scope_bit(window_scope(widget))


def clamp_brightness(value) -> int:
    """把任意输入钳到 0..200 的整数；非法值回落到默认 100。"""
    try:
        v = int(round(float(value)))
    except (TypeError, ValueError):
        return DEFAULT_BRIGHTNESS
    return max(0, min(MAX_BRIGHTNESS, v))


def dim_alpha(brightness) -> int:
    """0..100% → 黑色遮罩 alpha（0..255）；≥100% 返回 0（不提亮也不压暗）。"""
    try:
        v = max(0.0, min(100.0, float(brightness)))
    except (TypeError, ValueError):
        v = 100.0
    return int(round((100.0 - v) / 100.0 * MAX_DIM * 255.0))


def bright_gain(brightness) -> float:
    """100..200% → RGB 乘法增益（1.0..2.0）；≤100% 返回 1.0。"""
    try:
        v = max(100.0, min(float(MAX_BRIGHTNESS), float(brightness)))
    except (TypeError, ValueError):
        v = 100.0
    return 1.0 + (v - 100.0) / 100.0


class _BrightnessEffect(QGraphicsEffect):
    """统一亮度特效：低亮度用黑色遮罩压暗，高亮度用 RGB 乘法提亮，均保留源 alpha。"""

    def __init__(self, alpha: int = 0, gain: float = 1.0) -> None:
        super().__init__()
        self._alpha = 0
        self._gain = 1.0
        self._lut: np.ndarray | None = None
        self.set_params(alpha, gain)

    def alpha(self) -> int:
        return self._alpha

    def gain(self) -> float:
        return self._gain

    def set_params(self, alpha: int, gain: float) -> None:
        new_alpha = max(0, min(255, int(alpha)))
        try:
            new_gain = max(1.0, min(2.0, float(gain)))
        except (TypeError, ValueError):
            new_gain = 1.0
        if abs(new_gain - 1.0) <= 1e-6:
            new_gain = 1.0
        changed = new_alpha != self._alpha or abs(new_gain - self._gain) > 1e-6
        self._alpha = new_alpha
        self._gain = new_gain
        if new_gain > 1.0:
            # 预计算 0..255 颜色查找表：输出 = clamp(round(输入 × 增益), 0, 255)
            self._lut = np.clip(
                np.rint(np.arange(256, dtype=np.float32) * new_gain), 0, 255
            ).astype(np.uint8)
        else:
            self._lut = None
        if changed:
            self.update()

    def set_alpha(self, alpha: int) -> None:
        self.set_params(alpha, self._gain)

    def set_gain(self, gain: float) -> None:
        self.set_params(self._alpha, gain)

    def _brighten(self, src: QPixmap) -> QPixmap | None:
        """按增益乘法提亮像素；只改 RGB，保留 alpha 与设备像素比。"""
        if self._lut is None:
            return None
        img = src.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        w, h = img.width(), img.height()
        if w <= 0 or h <= 0:
            return None
        bpl = img.bytesPerLine()
        raw = bytes(img.constBits())
        if len(raw) < bpl * h:
            return None
        arr = np.frombuffer(raw, dtype=np.uint8).reshape(h, bpl).copy()
        view = arr[:, : w * 4].reshape(h, w, 4)  # little-endian ARGB32 内存序为 B,G,R,A
        view[..., :3] = self._lut[view[..., :3]]
        out_img = QImage(arr.tobytes(), w, h, bpl, QImage.Format.Format_ARGB32).copy()
        if out_img.isNull():
            return None
        out = QPixmap.fromImage(out_img)
        if out.isNull():
            return None
        dpr = src.devicePixelRatio()
        if dpr > 0 and abs(dpr - 1.0) > 1e-6:
            out.setDevicePixelRatio(dpr)
        return out

    def draw(self, painter: QPainter) -> None:  # noqa: N802
        if self._alpha <= 0 and self._gain <= 1.0:
            self.drawSource(painter)
            return
        # 本特效不重写 boundingRect，源 pixmap 与窗口客户区等大，偏移恒为 (0, 0)
        src = self.sourcePixmap(Qt.LogicalCoordinates)
        if src is None or src.isNull():
            return
        if self._alpha > 0:
            shaded = QPixmap(src)
            p = QPainter(shaded)
            p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
            p.fillRect(shaded.rect(), QColor(0, 0, 0, self._alpha))
            p.end()
            painter.drawPixmap(0, 0, shaded)
            return
        bright = self._brighten(src)
        if bright is None:
            self.drawSource(painter)
        else:
            painter.drawPixmap(0, 0, bright)


# 兼容旧名称（历史测试 / 外部引用）
_DimEffect = _BrightnessEffect


class GlobalBrightness(QObject):
    """应用级全局亮度管理器（单例见 ``manager()``）。"""

    def __init__(self) -> None:
        super().__init__()
        self._level = DEFAULT_BRIGHTNESS
        self._scopes = BRIGHTNESS_SCOPES_ALL
        self._app = None
        self._hooked = False
        # 强引用持有的特效表（id(窗口) → _BrightnessEffect）：PySide 不会因 setGraphicsEffect
        # 自动转移 Python 侧所有权，若不持有引用，临时对象会被 GC 回收导致特效失效。
        self._effects: dict[int, _BrightnessEffect] = {}

    # ------------------------------------------------------------------
    def level(self) -> int:
        return self._level

    def scopes(self) -> int:
        return self._scopes

    def effective_level(self, widget) -> int:
        """该窗口当前实际生效的亮度百分比（未勾选页面恒为 100）。"""
        if (self._scopes & window_scope_bit(widget)) == 0:
            return DEFAULT_BRIGHTNESS
        return self._level

    def ensure_installed(self) -> None:
        """在当前 QApplication 上安装窗口事件过滤器（可重复调用）。"""
        app = QApplication.instance()
        if app is None:
            return
        if self._hooked and self._app is app:
            return
        self._app = app
        self._hooked = True
        try:
            app.installEventFilter(self)
        except RuntimeError:
            self._hooked = False

    def set_level(self, brightness, scopes=BRIGHTNESS_SCOPES_ALL) -> int:
        """设置全局亮度（0..200）与作用页面掩码（默认 7=全部），立即刷新所有顶层窗口。"""
        v = clamp_brightness(brightness)
        self._level = v
        self._scopes = clamp_brightness_scopes(scopes)
        self.ensure_installed()
        self._apply_all()
        return v

    def set_scopes(self, scopes) -> int:
        """只改作用页面掩码（保留滑杆亮度值），返回钳制后的掩码。"""
        self._scopes = clamp_brightness_scopes(scopes)
        self.ensure_installed()
        self._apply_all()
        return self._scopes

    # ------------------------------------------------------------------
    def _apply_all(self) -> None:
        app = QApplication.instance()
        if app is None:
            return
        try:
            windows = list(app.topLevelWidgets())
        except RuntimeError:
            return
        for w in windows:
            self._apply_window(w)
        # 清理已销毁窗口的残留引用
        if self._effects:
            alive = set()
            for w in windows:
                try:
                    alive.add(id(w))
                except Exception:
                    pass
            for key in list(self._effects):
                if key not in alive:
                    self._effects.pop(key, None)

    def _apply_window(self, w) -> None:
        if w is None:
            return
        try:
            if not w.isWindow():
                return
            level = self.effective_level(w)
            alpha = dim_alpha(level)
            gain = bright_gain(level)
            active = alpha > 0 or gain > 1.0
            eff = w.graphicsEffect()
            if not active:
                # 只摘掉自己挂的特效，别动其他机制可能装的 effect
                if isinstance(eff, _BrightnessEffect):
                    self._effects.pop(id(w), None)
                    w.setGraphicsEffect(None)
                return
            if isinstance(eff, _BrightnessEffect):
                eff.set_params(alpha, gain)
                self._effects[id(w)] = eff
            elif eff is None:
                neff = _BrightnessEffect(alpha, gain)
                neff.setParent(w)  # 让 C++ 侧（窗口）也持有，窗口销毁时随之释放
                w.setGraphicsEffect(neff)
                self._effects[id(w)] = neff
        except RuntimeError:
            # 底层 C++ 对象已被销毁（窗口正在关闭/析构）
            self._effects.pop(id(w), None)
        except Exception:
            pass

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        try:
            if (event.type() == QEvent.Show and self._level != DEFAULT_BRIGHTNESS
                    and self._scopes != 0
                    and isinstance(obj, QWidget) and obj.isWindow()):
                self._apply_window(obj)
        except RuntimeError:
            pass
        except Exception:
            pass
        return False


_manager: GlobalBrightness | None = None


def manager() -> GlobalBrightness:
    global _manager
    if _manager is None:
        _manager = GlobalBrightness()
    return _manager


def set_brightness(brightness, scopes=BRIGHTNESS_SCOPES_ALL) -> int:
    """设置全局亮度（0..200）与作用页面掩码（默认 7=全部页面），立即应用到顶层窗口。"""
    return manager().set_level(brightness, scopes)


def set_brightness_scopes(scopes) -> int:
    """只切换亮度作用页面掩码（1 主页面 / 2 设置页面 / 4 功能页面，可用按位或组合）。"""
    return manager().set_scopes(scopes)


def brightness_level() -> int:
    return manager().level()


def brightness_scopes() -> int:
    return manager().scopes()


def apply_cfg_brightness(cfg) -> None:
    """按 BgCfg.brightness + BgCfg.brightness_scopes 同步全局亮度（cfg 为空按 100%/全部页面）。"""
    if cfg is None:
        set_brightness(DEFAULT_BRIGHTNESS, BRIGHTNESS_SCOPES_ALL)
        return
    set_brightness(
        getattr(cfg, "brightness", DEFAULT_BRIGHTNESS),
        clamp_brightness_scopes(getattr(cfg, "brightness_scopes", BRIGHTNESS_SCOPES_ALL)),
    )