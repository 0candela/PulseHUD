"""V12 预设管理窗口（480×420）：背景预设 5 槽位的保存 / 应用 / 清空。

对应 background.ini 的 bgp0~4 字段组（mode / style / c1 / c2 / c3 / angle / image）。
lnkp0~4 神经链路预设字段在配置层完整读写保留，界面入口后续可在此窗口继续扩展。
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ..aux_theme import AuxVisualTokens, current_tokens
from ..painters.header import paint_holo_close_x
from ..painters.primitives import draw_text, rgb
from .base import GlassDialog
from .hud_paint import draw_holo_title
from .hud_shell import begin_hud_dialog, end_hud_dialog

_PW, _PH = 480.0, 420.0
_CLOSE_RECT = QRectF(_PW - 50.0, 16.0, 28.0, 28.0)


def _qss_rgba(color: QColor, alpha: int | None = None) -> str:
    """把 Token / QColor 转成 Qt 样式表 rgba() 字面量。"""
    c = QColor(color)
    a = c.alpha() if alpha is None else max(0, min(255, int(alpha)))
    return f"rgba({c.red()},{c.green()},{c.blue()},{a})"


def _preset_fg(tokens: AuxVisualTokens, toward_light: float, alpha: int = 255) -> QColor:
    """由当前 AuxVisualTokens 派生文字前景色（不另建主题色表）。

    · 普通/深色/浅色主题：以 effective_rgb 为底向白混入，保持浅底深雾上的浅字可读；
    · 自定义亮色底（is_bright_surface）：以 ink_rgb 为底向 surface_rgb 回混，保持深字可读。
    """
    t = max(0.0, min(1.0, float(toward_light)))
    if tokens.is_bright_surface:
        dark, light = tokens.ink_rgb, tokens.surface_rgb
        rgb_vals = tuple(int(round(dark[i] + (light[i] - dark[i]) * (1.0 - t))) for i in range(3))
    else:
        base = tokens.effective_rgb
        rgb_vals = tuple(int(round(base[i] + (255 - base[i]) * t)) for i in range(3))
    return QColor(rgb_vals[0], rgb_vals[1], rgb_vals[2], max(0, min(255, int(alpha))))


def _preset_qss(tokens: AuxVisualTokens | None = None) -> str:
    """按当前 AuxVisualTokens 动态生成 PresetsDialog 内部 QSS。

    保留原有字体、字号、圆角、内边距与控件语义；颜色全部取自 Token：
      · 按钮 / 悬停 / 禁用底板：card / hover / disabled，禁用边框 card_border；
      · 按钮描边与主按钮：accent（配合 Token.alpha_for 映射旧 Alpha）/ selected；
      · 文字：由 effective_rgb / ink_rgb 按表面明暗派生（亮色自定义底自动用深墨）。
    """
    tk = tokens if tokens is not None else current_tokens()
    label = _qss_rgba(_preset_fg(tk, 0.78))
    title = _qss_rgba(_preset_fg(tk, 0.95))
    dim = _qss_rgba(_preset_fg(tk, 0.60))
    btn_text = _qss_rgba(_preset_fg(tk, 0.86))
    btn_text_hover = _qss_rgba(_preset_fg(tk, 0.99))
    btn_text_disabled = _qss_rgba(_preset_fg(tk, 0.42))
    btn_bg = _qss_rgba(tk.card)
    btn_hover_bg = _qss_rgba(tk.hover)
    btn_disabled_bg = _qss_rgba(tk.disabled)
    btn_border = _qss_rgba(tk.accent, tk.alpha_for(38))
    btn_hover_border = _qss_rgba(tk.accent, tk.alpha_for(120))
    btn_disabled_border = _qss_rgba(tk.card_border)
    primary_text = _qss_rgba(_preset_fg(tk, 0.95))
    primary_bg = _qss_rgba(tk.selected)
    primary_hover_bg = _qss_rgba(tk.accent, tk.alpha_for(42))
    primary_border = _qss_rgba(tk.accent, tk.alpha_for(120))
    return (
        "QLabel { color: %s; background: transparent; font-family: \"Microsoft YaHei UI\"; font-size: 12px; }\n"
        "QLabel#titleLabel { color: %s; font-size: 16px; font-weight: bold; }\n"
        "QLabel#dimLabel { color: %s; }\n"
        "QPushButton { background: %s; color: %s; border: 1px solid %s;\n"
        "              border-radius: 9px; padding: 5px 12px; font-family: \"Microsoft YaHei UI\"; font-size: 12px; }\n"
        "QPushButton:hover { border-color: %s; background: %s; color: %s; }\n"
        "QPushButton:disabled { color: %s; border-color: %s; background: %s; }\n"
        "QPushButton#primaryButton { background: %s; color: %s; font-weight: bold;\n"
        "                           border: 1px solid %s; }\n"
        "QPushButton#primaryButton:hover { background: %s; }\n"
    ) % (
        label, title, dim,
        btn_bg, btn_text, btn_border,
        btn_hover_border, btn_hover_bg, btn_text_hover,
        btn_text_disabled, btn_disabled_border, btn_disabled_bg,
        primary_bg, primary_text, primary_border, primary_hover_bg,
    )


class PresetsDialog(GlassDialog):
    def __init__(self, parent, window, cfg_path) -> None:
        super().__init__(parent, "预设管理")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._drag = False
        self._drag_off = QPointF()
        self._hot_close = False
        self.window = window
        self._cfg_path = cfg_path
        self.setFixedSize(int(_PW), int(_PH))
        self.setMouseTracking(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 54, 22, 16)
        outer.setSpacing(10)

        title = QLabel("预设管理 · 背景预设")
        title.setObjectName("titleLabel")
        outer.addWidget(title)
        tip = QLabel("把当前主窗的背景（模式 / 三色 / 角度 / 图片）存入槽位，之后可一键应用。")
        tip.setObjectName("dimLabel")
        tip.setWordWrap(True)
        outer.addWidget(tip)

        self._rows: list[QPushButton] = []
        for i in range(5):
            row = QHBoxLayout()
            lbl = QLabel(f"背景预设 {i + 1}")
            lbl.setFixedWidth(92)
            row.addWidget(lbl)
            save_btn = QPushButton("保存当前")
            save_btn.clicked.connect(lambda checked=False, idx=i: self._save_slot(idx))
            row.addWidget(save_btn)
            apply_btn = QPushButton("应用")
            apply_btn.clicked.connect(lambda checked=False, idx=i: self._apply_slot(idx))
            row.addWidget(apply_btn)
            clear_btn = QPushButton("清空")
            clear_btn.clicked.connect(lambda checked=False, idx=i: self._clear_slot(idx))
            row.addWidget(clear_btn)
            outer.addLayout(row)
            self._rows.append(apply_btn)

        note = QLabel("提示：神经链路预设（lnkp0~4）字段已与 C# V17 兼容读写，界面入口将在后续版本接入。")
        note.setObjectName("dimLabel")
        note.setWordWrap(True)
        outer.addWidget(note)
        outer.addStretch(1)
        self._refresh()
        self._apply_theme_qss()

    def _repolish_widget(self, widget) -> None:
        """对单个控件执行 unpolish / polish 并安排重绘，确保动态 QSS 立即生效。"""
        try:
            style = widget.style()
            if style is not None:
                style.unpolish(widget)
                style.polish(widget)
            widget.update()
        except RuntimeError:
            pass

    def _apply_theme_qss(self) -> None:
        """按当前 AuxVisualTokens 重新生成并应用内部 QSS（不重建窗口或控件树）。"""
        tokens = current_tokens()
        self._theme_tokens = tokens
        self.setStyleSheet(_preset_qss(tokens))
        self._repolish_widget(self)
        for w in self.findChildren(QLabel):
            self._repolish_widget(w)
        for w in self.findChildren(QPushButton):
            self._repolish_widget(w)

    def _on_aux_theme_changed(self) -> None:
        """AuxThemeManager 主题变化（preview / commit / cancel_preview / reset / reload）回调。"""
        self._apply_theme_qss()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        cfg, synced, _radius = begin_hud_dialog(p, self, _PW, _PH, scope="settings")
        draw_holo_title(p, "预设管理", 24.0, 14.0, 18.0, 100)
        draw_text(p, QRectF(270, 19, 140, 16), "HOLO // PRESETS", 9.2, rgb(148, 170, 200, 200),
                  families=["Segoe UI"], align=Qt.AlignRight | Qt.AlignVCenter)
        cr = _CLOSE_RECT
        paint_holo_close_x(p, cr.center().x(), cr.center().y(), hot=self._hot_close, scale=1.0)
        sep = QLinearGradient(24.0, 0.0, 456.0, 0.0)
        sep.setColorAt(0.0, QColor(255, 255, 255, 0))
        sep.setColorAt(0.25, QColor(255, 255, 255, 34))
        sep.setColorAt(0.75, QColor(255, 255, 255, 34))
        sep.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(QPen(sep, 0.8))
        p.drawLine(QPointF(24.0, 46.0), QPointF(456.0, 46.0))
        end_hud_dialog(p, cfg, synced, _PW, _PH, scope="settings", dpr=self.devicePixelRatioF())
        p.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and _CLOSE_RECT.contains(event.position()):
            self.reject()
        elif event.button() == Qt.LeftButton and event.position().y() < 48:
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        pos = event.position()
        hot_close = _CLOSE_RECT.contains(pos)
        if hot_close != self._hot_close:
            self._hot_close = hot_close
            self.setCursor(Qt.PointingHandCursor if hot_close else
                           (Qt.SizeAllCursor if pos.y() < 48 else Qt.ArrowCursor))
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hot_close:
            self._hot_close = False
            self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)

    def _live_cfg(self):
        return self.window.committed_cfg

    def _sync_auto(self, cfg) -> None:
        try:
            from ...config.global_presets import GlobalPresetStore
            GlobalPresetStore.for_cfg_path(self._cfg_path).save_auto(cfg)
        except Exception:
            pass

    def _persist(self) -> None:
        cfg = self._live_cfg()
        try:
            cfg.save(self._cfg_path, full=True)
            self._sync_auto(cfg)
        except Exception:
            pass
        self._refresh()

    def _refresh(self) -> None:
        cfg = self._live_cfg()
        for i, btn in enumerate(self._rows):
            btn.setEnabled(bool(cfg.bgp_on[i]))

    def _save_slot(self, idx: int) -> None:
        cfg = self._live_cfg()
        cfg.bgp_on[idx] = True
        cfg.bgp_mode[idx] = cfg.mode
        cfg.bgp_style[idx] = cfg.bgstyle
        cfg.bgp_c1[idx] = cfg.c1
        cfg.bgp_c2[idx] = cfg.c2
        cfg.bgp_c3[idx] = cfg.c3
        cfg.bgp_angle[idx] = cfg.angle
        cfg.bgp_image[idx] = cfg.image
        self._persist()

    def _apply_slot(self, idx: int) -> None:
        cfg = self._live_cfg()
        if not cfg.bgp_on[idx]:
            return
        new_cfg = cfg.clone()
        new_cfg.mode = cfg.bgp_mode[idx] or "color"
        new_cfg.bgstyle = int(cfg.bgp_style[idx])
        if cfg.bgp_c1[idx]:
            new_cfg.c1 = cfg.bgp_c1[idx]
        if cfg.bgp_c2[idx]:
            new_cfg.c2 = cfg.bgp_c2[idx]
        if cfg.bgp_c3[idx]:
            new_cfg.c3 = cfg.bgp_c3[idx]
        new_cfg.angle = int(cfg.bgp_angle[idx])
        new_cfg.image = cfg.bgp_image[idx]
        try:
            new_cfg.save(self._cfg_path, full=True)
            self._sync_auto(new_cfg)
        except Exception:
            pass
        self.window.apply_config(new_cfg)
        self._refresh()

    def _clear_slot(self, idx: int) -> None:
        cfg = self._live_cfg()
        cfg.bgp_on[idx] = False
        cfg.bgp_mode[idx] = ""
        cfg.bgp_style[idx] = 0
        cfg.bgp_c1[idx] = cfg.bgp_c2[idx] = cfg.bgp_c3[idx] = ""
        cfg.bgp_angle[idx] = 0
        cfg.bgp_image[idx] = ""
        self._persist()