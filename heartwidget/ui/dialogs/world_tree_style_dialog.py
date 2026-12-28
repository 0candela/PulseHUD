"""世界树样式设置窗：选择树体样式 + 调整粒子密度 / 3D 景深 / 动效速度。

从世界树监测面板左上角「树样式」入口打开，放在面板右侧；修改即时生效并保存到
用户数据/world_tree.json（独立于作者更新文件）。

视觉：与主面板一致的极简通透毛玻璃——极低不透明度深色底（配合系统级 Acrylic 背景模糊）、
1px 发丝级半透明边框、仅顶部保留一条极微弱渐隐高光；样式卡片选中态用柔和微光晕染代替粗亮边框。
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QDialog

from ...config.world_tree import (
    WORLD_TREE_STYLE_ORDER, WORLD_TREE_STYLES, WorldTreeConfig, style_spec,
)
from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.acrylic import disable_acrylic
from ..painters.header import paint_holo_close_x
from ..painters.primitives import draw_text, rgb
from ..theme import make_font
from .hud_shell import begin_hud_dialog, end_hud_dialog

SW, SH = 500.0, 514.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_CLOSE_RECT = QRectF(SW - 46.0, 16.0, 28.0, 28.0)
_RESET_RECT = QRectF(26.0, 468.0, 112.0, 32.0)
# 底部不再保留「关闭」按钮：关闭入口统一为右上角四段式空心 ×（done_rect 仅为旧测试保留别名）
_CARD_GAP = 12.0
_CARD_W = (SW - 52.0 - _CARD_GAP) / 2.0  # 218
_CARD_H = 84.0
_CARD_Y0 = 90.0
_CARD_STEP = 94.0

_SLIDER_SPECS: tuple[tuple[str, str, int, int], ...] = (
    ("particle_density", "粒子密度", 0, 100),
    ("depth_3d", "3D 景深", 0, 100),
    ("anim_speed", "动效速度", 50, 200),
)
_SLIDER_Y0 = 316.0
_SLIDER_STEP = 42.0
_SLIDER_X = 136.0
_SLIDER_W = 274.0
_SLIDER_H = 20.0


def close_rect() -> QRectF:
    return QRectF(_CLOSE_RECT)


def reset_rect() -> QRectF:
    return QRectF(_RESET_RECT)


def done_rect() -> QRectF:
    """兼容旧接口：原底部关闭键已统一到右上角关闭 ×。"""
    return close_rect()


def style_card_rect(index: int) -> QRectF:
    row, col = divmod(int(index), 2)
    return QRectF(26.0 + col * (_CARD_W + _CARD_GAP), _CARD_Y0 + row * _CARD_STEP, _CARD_W, _CARD_H)


def slider_rect(index: int) -> QRectF:
    return QRectF(_SLIDER_X, _SLIDER_Y0 + int(index) * _SLIDER_STEP, _SLIDER_W, _SLIDER_H)


def _rounded(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


class WorldTreeStyleDialog(QDialog):
    """树样式设置窗口：4 个树体样式卡片 + 3 条实时滑杆 + 恢复默认/关闭（极简毛玻璃风格）。"""

    def __init__(self, parent=None, config: WorldTreeConfig | None = None, *, on_changed=None) -> None:
        super().__init__(parent)
        self.config = (config.copy() if isinstance(config, WorldTreeConfig) else WorldTreeConfig())
        self._on_changed = on_changed
        self._hot_key = ""
        self._drag = False
        self._drag_off = QPointF()
        self._drag_slider = -1
        self.setWindowTitle("世界树样式设置")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(SW), int(SH))
        self.setMouseTracking(True)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # 禁用原生 Acrylic，改由 HUD 壳层按背景不透明度在圆角内自绘，避免 0% 时垫黑矩形
        disable_acrylic(self)

    # ------------------------------------------------------------------
    def _hit_at(self, pos: QPointF) -> str:
        if _CLOSE_RECT.contains(pos):
            return "close"
        if _RESET_RECT.contains(pos):
            return "reset"
        for i in range(len(WORLD_TREE_STYLE_ORDER)):
            if style_card_rect(i).contains(pos):
                return f"style:{i}"
        for i in range(len(_SLIDER_SPECS)):
            if slider_rect(i).contains(pos):
                return f"slider:{i}"
        return ""

    def _is_draggable(self, pos: QPointF) -> bool:
        return 4.0 <= pos.y() < 48.0 and not _CLOSE_RECT.contains(pos)

    def _apply(self, cfg: WorldTreeConfig) -> None:
        self.config = cfg
        self.update()
        if self._on_changed is not None:
            self._on_changed(self.config.copy())

    def _slider_value(self, index: int) -> int:
        key = _SLIDER_SPECS[index][0]
        return int(getattr(self.config, key))

    def _slider_fraction(self, index: int) -> float:
        _, _, lo, hi = _SLIDER_SPECS[index]
        val = max(lo, min(hi, self._slider_value(index)))
        return (val - lo) / float(hi - lo)

    def _set_slider_from_x(self, index: int, x: float) -> None:
        key, _, lo, hi = _SLIDER_SPECS[index]
        rect = slider_rect(index)
        frac = (float(x) - rect.left()) / max(1.0, rect.width())
        frac = max(0.0, min(1.0, frac))
        val = int(round(lo + frac * (hi - lo)))
        if val == self._slider_value(index):
            return
        data = self.config.to_dict()
        data[key] = val
        self._apply(WorldTreeConfig.from_dict(data))

    # ------------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        if self._is_draggable(pos):
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
            return
        key = self._hit_at(pos)
        if key.startswith("style:"):
            idx = int(key.split(":", 1)[1])
            if 0 <= idx < len(WORLD_TREE_STYLE_ORDER):
                style_key = WORLD_TREE_STYLE_ORDER[idx]
                data = self.config.to_dict()
                data["style"] = style_key
                self._apply(WorldTreeConfig.from_dict(data))
            return
        if key.startswith("slider:"):
            idx = int(key.split(":", 1)[1])
            self._drag_slider = idx
            self._set_slider_from_x(idx, pos.x())
            return
        if key == "close":
            self.close()
            return
        if key == "reset":
            self._apply(WorldTreeConfig())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        pos = event.position()
        if self._drag_slider >= 0:
            self._set_slider_from_x(self._drag_slider, pos.x())
            return
        key = self._hit_at(pos)
        if key != self._hot_key:
            self._hot_key = key
            self.update()
        if key.startswith("slider:"):
            self.setCursor(Qt.SizeHorCursor)
        elif key.startswith("style:") or key in ("close", "reset"):
            self.setCursor(Qt.PointingHandCursor)
        elif self._is_draggable(pos):
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False
        self._drag_slider = -1

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hot_key:
            self._hot_key = ""
            self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True)
        cfg, synced, _radius = begin_hud_dialog(p, self, SW, SH, scope="panel")
        self._paint_header(p)
        self._paint_style_cards(p)
        self._paint_sliders(p)
        self._paint_footer(p)
        end_hud_dialog(p, cfg, synced, SW, SH, scope="panel", dpr=self.devicePixelRatioF())
        p.end()

    def _paint_header(self, p: QPainter) -> None:
        draw_text(p, QRectF(24.0, 12.0, 220.0, 26.0), "世界树样式", 15.5, rgb(238, 246, 255, 244),
                  bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        draw_text(p, QRectF(250.0, 18.0, SW - 250.0 - 52.0, 16.0), "WORLD TREE // STYLE", 8.6,
                  rgb(148, 170, 200, 196), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        # 与调律设置页/监测面板/主界面一致的四段式空心关闭 × + 淡雾悬停圆
        cr = _CLOSE_RECT
        hot = self._hot_key == "close"
        cx, cy = cr.center().x(), cr.center().y()
        paint_holo_close_x(p, cx, cy, hot=hot, scale=1.0)
        # 两端渐隐的发丝分隔线
        sep = QLinearGradient(22.0, 0.0, SW - 22.0, 0.0)
        sep.setColorAt(0.0, QColor(255, 255, 255, 0))
        sep.setColorAt(0.2, QColor(255, 255, 255, 26))
        sep.setColorAt(0.8, QColor(255, 255, 255, 26))
        sep.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(QPen(sep, 0.8))
        p.drawLine(QPointF(22.0, 54.0), QPointF(SW - 22.0, 54.0))

    def _paint_style_cards(self, p: QPainter) -> None:
        draw_text(p, QRectF(26.0, 59.0, 140.0, 18.0), "树体样式", 10.2, rgb(210, 226, 246, 228),
                  bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        draw_text(p, QRectF(270.0, 61.0, SW - 270.0 - 26.0, 14.0), "点击即应用 · 自动保存",
                  8.4, rgb(128, 150, 182, 196), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        tk = current_tokens()
        for idx, key in enumerate(WORLD_TREE_STYLE_ORDER):
            spec = style_spec(key)
            rect = style_card_rect(idx)
            selected = self.config.style == key
            hot = self._hot_key == f"style:{idx}"
            accent = rgb(*spec.accent)
            # 卡片外框是纯容器底板：接入统一 card / selected / hover Token；
            # 四种树样式各自的 accent 语义经 selected 强调色保留，
            # 卡内样式球 / 小树剪影 / 勾选柔光 / 文字仍使用各自原始绘制。
            draw_aux_panel(
                p, rect, role="card", radius=13.0, selected=selected, hover=hot,
                accent=(accent if selected else None), tokens=tk,
            )
            p.save()
            # 圆形样式球：径向渐变 + 小树剪影，一眼区分四种配色
            ccx, ccy, r = rect.left() + 34.0, rect.center().y(), 20.0
            g = QRadialGradient(QPointF(ccx - 6.0, ccy - 7.0), r * 1.5)
            g.setColorAt(0.0, rgb(*spec.swatch_a))
            g.setColorAt(0.55, rgb(*spec.swatch_b))
            g.setColorAt(1.0, rgb(spec.bg_bottom[0], spec.bg_bottom[1], spec.bg_bottom[2]))
            p.setPen(QPen(rgb(*spec.accent, 156 if selected else 96), 0.9))
            p.setBrush(g)
            p.drawEllipse(QPointF(ccx, ccy), r, r)
            p.setPen(QPen(rgb(255, 255, 255, 178), 1.1))
            p.drawLine(QPointF(ccx, ccy + 12.0), QPointF(ccx, ccy - 7.0))
            p.drawLine(QPointF(ccx, ccy + 2.0), QPointF(ccx - 8.0, ccy - 5.0))
            p.drawLine(QPointF(ccx, ccy - 1.0), QPointF(ccx + 8.0, ccy - 8.0))
            p.drawLine(QPointF(ccx, ccy + 7.0), QPointF(ccx - 6.0, ccy + 1.0))
            # 标题 / 描述
            tx = rect.left() + 64.0
            draw_text(p, QRectF(tx, rect.top() + 13.0, rect.width() - 80.0, 20.0), spec.title,
                      11.4, rgb(238, 246, 255, 244), bold=True, families=_FAM)
            p.setFont(make_font(8.4, 0, bold=False))
            p.setPen(rgb(158, 178, 206, 220))
            p.drawText(QRectF(tx, rect.top() + 36.0, rect.width() - 74.0, 34.0),
                       int(Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap), spec.desc)
            # 选中勾（带一圈柔光的小圆点）
            if selected:
                bx, by = rect.right() - 20.0, rect.top() + 20.0
                rg = QRadialGradient(QPointF(bx, by), 14.0)
                rg.setColorAt(0.0, rgb(spec.accent[0], spec.accent[1], spec.accent[2], 76))
                rg.setColorAt(1.0, rgb(spec.accent[0], spec.accent[1], spec.accent[2], 0))
                p.setPen(Qt.NoPen)
                p.setBrush(rg)
                p.drawEllipse(QPointF(bx, by), 14.0, 14.0)
                p.setBrush(rgb(spec.accent[0], spec.accent[1], spec.accent[2], 226))
                p.drawEllipse(QPointF(bx, by), 6.4, 6.4)
                p.setPen(QPen(QColor(8, 14, 30), 1.6))
                p.drawLine(QPointF(bx - 2.9, by + 0.1), QPointF(bx - 0.7, by + 2.4))
                p.drawLine(QPointF(bx - 0.7, by + 2.4), QPointF(bx + 3.1, by - 2.4))
            p.restore()

    def _paint_sliders(self, p: QPainter) -> None:
        draw_text(p, QRectF(26.0, 283.0, 160.0, 18.0), "动态与景深", 10.2, rgb(210, 226, 246, 228),
                  bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        draw_text(p, QRectF(260.0, 285.0, SW - 260.0 - 26.0, 14.0), "实时生效", 8.4,
                  rgb(128, 150, 182, 196), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        accent = self.config.spec.accent
        accent_col = rgb(*accent)
        tk = current_tokens()
        for i, (key, label, lo, hi) in enumerate(_SLIDER_SPECS):
            rect = slider_rect(i)
            cy = rect.center().y()
            val = self._slider_value(i)
            draw_text(p, QRectF(26.0, cy - 10.0, 104.0, 20.0), label, 10.2, rgb(214, 232, 252, 226),
                      bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
            value_text = f"{val}%"
            draw_text(p, QRectF(SW - 82.0, cy - 10.0, 56.0, 20.0), value_text, 9.8,
                      accent_col, bold=True, families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
            p.save()
            p.setPen(Qt.NoPen)
            # 滑轨底板是纯容器：接入统一 muted Token；渐变进度条、刻度点与圆形滑钮保持原样。
            draw_aux_panel(
                p, QRectF(rect.left(), cy - 2.2, rect.width(), 4.4), role="muted", radius=2.2,
                tokens=tk,
            )
            frac = self._slider_fraction(i)
            fill_w = max(4.4, rect.width() * frac)
            lg = QLinearGradient(rect.left(), 0.0, rect.right(), 0.0)
            lg.setColorAt(0.0, QColor(204, 234, 255, 188))
            lg.setColorAt(1.0, rgb(accent[0], accent[1], accent[2], 236))
            p.setBrush(lg)
            p.drawRoundedRect(QRectF(rect.left(), cy - 2.2, fill_w, 4.4), 2.2, 2.2)
            # 刻度点
            for k in range(5):
                tx = rect.left() + rect.width() * k / 4.0
                p.setPen(QPen(QColor(255, 255, 255, 26), 0.7))
                p.drawLine(QPointF(tx, cy + 7.0), QPointF(tx, cy + 9.6))
            hx = rect.left() + rect.width() * frac
            hot = self._hot_key == f"slider:{i}" or self._drag_slider == i
            # 滑块：柔光晕 + 露珠小圆
            rg = QRadialGradient(QPointF(hx, cy), 13.0)
            rg.setColorAt(0.0, rgb(accent[0], accent[1], accent[2], 76 if hot else 46))
            rg.setColorAt(1.0, rgb(accent[0], accent[1], accent[2], 0))
            p.setPen(Qt.NoPen)
            p.setBrush(rg)
            p.drawEllipse(QPointF(hx, cy), 13.0, 13.0)
            p.setPen(QPen(rgb(accent[0], accent[1], accent[2], 170), 0.9))
            p.setBrush(rgb(236, 248, 255, 240 if hot else 226))
            p.drawEllipse(QPointF(hx, cy), 6.2 if hot else 5.4, 6.2 if hot else 5.4)
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(16, 28, 48, 190))
            p.drawEllipse(QPointF(hx, cy), 1.9, 1.9)
            p.restore()

    def _paint_glass_button(self, p: QPainter, rect: QRectF, text: str, *, primary: bool, hot: bool) -> None:
        accent = self.config.spec.accent
        path = _rounded(rect, rect.height() / 2.0)
        p.save()
        if primary:
            rg = QRadialGradient(rect.center(), rect.width() * 0.78)
            rg.setColorAt(0.0, rgb(accent[0], accent[1], accent[2], 34 if hot else 20))
            rg.setColorAt(1.0, rgb(accent[0], accent[1], accent[2], 0))
            p.setPen(Qt.NoPen)
            p.setBrush(rg)
            p.drawEllipse(rect.center(), rect.width() * 0.78, rect.height() * 1.1)
            g = QLinearGradient(rect.topLeft(), rect.bottomRight())
            g.setColorAt(0.0, rgb(accent[0], accent[1], accent[2], 72 if hot else 54))
            g.setColorAt(1.0, rgb(accent[0], accent[1], accent[2], 30))
            p.fillPath(path, g)
            p.setPen(QPen(rgb(accent[0], accent[1], accent[2], 138 if hot else 108), 0.9))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            hl = QLinearGradient(rect.left() + 10.0, 0.0, rect.right() - 10.0, 0.0)
            hl.setColorAt(0.0, QColor(255, 255, 255, 0))
            hl.setColorAt(0.5, QColor(255, 255, 255, 44))
            hl.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.setPen(QPen(hl, 0.7))
            p.drawLine(QPointF(rect.left() + 12.0, rect.top() + 1.2),
                       QPointF(rect.right() - 12.0, rect.top() + 1.2))
        else:
            # 恢复默认按钮底板是纯容器：接入统一 card 底板（悬停走 hover Token）；
            # 按钮文字、点击区域与恢复默认逻辑保持原样（本窗口无禁用态）。
            draw_aux_panel(
                p, rect, role="card", radius=rect.height() / 2.0, hover=hot,
                tokens=current_tokens(),
            )
        draw_text(p, rect, text, 10.2, rgb(240, 249, 255, 238) if primary else rgb(212, 228, 248, 216),
                  bold=primary, families=_FAM, align=Qt.AlignCenter)
        p.restore()

    def _paint_footer(self, p: QPainter) -> None:
        draw_text(p, QRectF(150.0, 470.0, SW - 176.0, 28.0), "更改即时生效 · 独立保存到用户数据",
                  8.4, rgb(126, 148, 180, 196), families=_FAM, align=Qt.AlignCenter)
        self._paint_glass_button(p, _RESET_RECT, "恢复默认", primary=False, hot=self._hot_key == "reset")