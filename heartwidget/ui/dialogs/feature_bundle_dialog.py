"""整合模块设置窗：把工作模式 5 项 / 游戏模式 6 项功能收进同一个窗口。

顶部状态区实时显示模块是否开启与关键指标，下方按功能卡片分区：
  · 模式切换 / 单局开始结束 / 生成报表：卡片内按钮即时执行；
  · 阈值与选项参数：卡片内直接调整，点击保存统一写入 FeatureStore；
  · 右上角书本按钮：打开独立的「这是什么 · 怎么用」说明窗；
  · 只保留入口 fid（12 工作模式 / 17 游戏模式）在简洁网格与世界树枝头，内部 fid 与参数路径不变。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QDialog

from ...features.catalog import (
    GAME_BUNDLE, WORK_BUNDLE, FeatureSpec, ParamSpec, bundle_members, feature_spec,
)
from ...features.store import FeatureStore
from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.primitives import chamfer_path, draw_text, lin_grad, rgb, rounded_path
from .cyber_frame import paint_neon_button
from .hud_paint import (
    draw_book_button, draw_holo_title, draw_round_close_button, draw_section_title,
    draw_settings_button,
)
from .hud_shell import begin_hud_dialog, end_hud_dialog

FW, FH = 620.0, 660.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_FAM_EN = ["Bahnschrift", "Segoe UI", "Microsoft YaHei UI"]
_MARGIN = 26.0
_INNER_W = FW - 2.0 * _MARGIN
_COL_GAP = 10.0
_COL_W = (_INNER_W - _COL_GAP) / 2.0
_HERO_RECT = QRectF(_MARGIN, 56.0, _INNER_W, 92.0)
_SECTION_Y = 160.0
_CARDS_TOP = 186.0
_HEAD_CLOSE_RECT = QRectF(FW - 50.0, 16.0, 28.0, 28.0)
_BOOK_RECT = QRectF(FW - 50.0 - 8.0 - 28.0, 16.0, 28.0, 28.0)
_SETTINGS_RECT = QRectF(FW - 50.0 - 8.0 - 28.0 - 8.0 - 28.0, 16.0, 28.0, 28.0)
_SAVE_RECT = QRectF(FW - _MARGIN - 102.0, FH - 48.0, 102.0, 32.0)
# 底部不再保留「关闭」按钮：关闭入口统一为右上角四段式空心 ×（保留空矩形兼容旧引用）
_FOOTER_CLOSE_RECT = QRectF()
SAVE_LABEL = "保存并关闭"

_WORK_ROWS: tuple[tuple[int, ...], ...] = ((12, 13), (14, 15), (16,))
_GAME_ROWS: tuple[tuple[int, ...], ...] = ((17, 18), (19, 20), (21, 22))
_PARAM_KEYS: dict[int, dict[int, tuple[str, ...]]] = {
    12: {14: ("min_hold_s", "good_score"),
         15: ("distract_score", "hold_s", "cooldown_min")},
    17: {18: ("size",),
         21: ("baseline_days", "min_days"),
         22: ("delta_bpm", "gap_min")},
}
_ACTIONS: dict[int, dict[int, str]] = {
    12: {12: "toggle_work", 16: "daily_report"},
    17: {17: "toggle_game", 19: "game_session"},
}
_SHORT_TITLES: dict[int, str] = {
    12: "一键切换", 13: "实时专注度评分", 14: "有效专注时长统计", 15: "分心状态智能提醒",
    16: "每日专注报表", 17: "一键切换", 18: "高对比度大数字看板", 19: "单局心率全量统计",
    20: "单局结束判定与报告", 21: "当日身体状态判定", 22: "高光时刻自动标记",
}
_PARAM_HINTS: dict[int, str] = {
    14: "连续保持达标后才开始累计有效专注",
}
_PLAIN_HINTS: dict[int, str] = {
    13: "最近 1 分钟心率稳定度 + HRV 综合评分",
    20: "结束后给出状态判定并生成本地单局报告",
}


@dataclass(frozen=True)
class BundleCardLayout:
    fid: int
    title: str
    rect: QRectF
    params: tuple[ParamSpec, ...]
    action: str = ""
    button_rect: QRectF | None = None
    full_width: bool = False


def _param_specs_for(bundle_fid: int, fid: int) -> tuple[ParamSpec, ...]:
    keys = _PARAM_KEYS.get(bundle_fid, {}).get(fid, ())
    if not keys:
        return ()
    by_key = {p.key: p for p in feature_spec(fid).params}
    return tuple(by_key[k] for k in keys if k in by_key)


def _card_height(params: tuple[ParamSpec, ...], action: str, full_width: bool) -> float:
    if full_width:
        return 78.0
    if action:
        return 102.0
    if params:
        return 74.0 + 28.0 * len(params)
    return 86.0


def bundle_layout(bundle_fid: int) -> tuple[BundleCardLayout, ...]:
    """返回整合模块的卡片布局（纯几何计算，供绘制、命中与测试共用）。"""
    bundle_fid = int(bundle_fid)
    if bundle_fid == 12:
        rows = _WORK_ROWS
    elif bundle_fid == 17:
        rows = _GAME_ROWS
    else:
        return ()
    out: list[BundleCardLayout] = []
    y = _CARDS_TOP
    for row in rows:
        full = len(row) == 1
        specs_row = []
        for fid in row:
            params = _param_specs_for(bundle_fid, fid)
            action = _ACTIONS.get(bundle_fid, {}).get(fid, "")
            specs_row.append((fid, params, action))
        row_h = max(_card_height(params, action, full) for _, params, action in specs_row)
        for col, (fid, params, action) in enumerate(specs_row):
            if full:
                rect = QRectF(_MARGIN, y, _INNER_W, row_h)
                btn = QRectF(rect.right() - 140.0, rect.y() + 24.0, 128.0, 30.0) if action else None
            else:
                rect = QRectF(_MARGIN + col * (_COL_W + _COL_GAP), y, _COL_W, row_h)
                btn = (QRectF(rect.x() + 12.0, rect.y() + 66.0, rect.width() - 24.0, 26.0)
                       if action else None)
            out.append(BundleCardLayout(
                fid=fid, title=_SHORT_TITLES.get(fid, feature_spec(fid).title),
                rect=rect, params=params, action=action, button_rect=btn, full_width=full,
            ))
        y += row_h + 10.0
    return tuple(out)


def card_for(bundle_fid: int, member_fid: int) -> BundleCardLayout | None:
    for card in bundle_layout(bundle_fid):
        if card.fid == int(member_fid):
            return card
    return None


def param_widgets(card_rect: QRectF, index: int) -> tuple[QRectF, QRectF, QRectF, QRectF]:
    """参数行、减号键、数值区、加号键的矩形。"""
    row = QRectF(card_rect.x() + 12.0, card_rect.y() + 62.0 + index * 28.0,
                 card_rect.width() - 24.0, 26.0)
    minus_r = QRectF(row.right() - 122.0, row.y() + 2.0, 22.0, 22.0)
    plus_r = QRectF(row.right() - 24.0, row.y() + 2.0, 22.0, 22.0)
    value_r = QRectF(minus_r.right() + 2.0, row.y(), plus_r.left() - 2.0 - (minus_r.right() + 2.0), 26.0)
    return row, minus_r, value_r, plus_r


def display_param_value(param: ParamSpec, value) -> str:
    if param.kind == "choice":
        for key, label in param.options:
            if str(key) == str(value):
                return label
        return str(value)
    text = f"{value} {param.unit}".strip()
    return text


class FeatureBundleDialog(QDialog):
    def __init__(self, parent, spec: FeatureSpec, store: FeatureStore,
                 runtime=None, on_saved=None) -> None:
        super().__init__(parent)
        self.spec = spec
        self.store = store
        self.runtime = runtime
        self._on_saved = on_saved
        self._members = bundle_members(spec.fid) or (
            WORK_BUNDLE if int(spec.fid) == 12 else GAME_BUNDLE)
        self._cards = bundle_layout(spec.fid)
        self._params: dict[tuple[int, str], object] = {}
        self._param_specs: dict[tuple[int, str], ParamSpec] = {}
        for card in self._cards:
            for sp in card.params:
                self._param_specs[(card.fid, sp.key)] = sp
                self._params[(card.fid, sp.key)] = store.param(card.fid, sp.key)
        self._live: dict[int, str] = {}
        self._snap_mode = "normal"
        self._snap_active = False
        self._status_msg = ""
        self._hot_key = ""
        self._drag = False
        self._drag_off = QPointF()
        self._info_window = None

        self.setWindowTitle(spec.title)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(FW), int(FH))
        self._bg = None
        self.setMouseTracking(True)

        self._timer = QTimer(self)
        self._timer.setInterval(600)
        self._timer.timeout.connect(self._refresh_live)
        self._refresh_live()

    # ------------------------------------------------------------------
    # 动作分类与实时数据
    # ------------------------------------------------------------------
    @property
    def is_work(self) -> bool:
        return int(self.spec.fid) == 12

    def _accent(self):
        return rgb(86, 224, 255) if self.is_work else rgb(172, 146, 255)

    def _handler_key(self) -> str:
        return "工作" if self.is_work else "游戏"

    def _refresh_live(self) -> None:
        self._snap_mode = "normal"
        self._snap_active = False
        if self.runtime is None:
            self._live = {}
        else:
            try:
                snap = self.runtime.snapshot()
            except Exception:
                snap = None
            if snap is not None:
                self._snap_mode = str(getattr(snap, "mode", "normal") or "normal")
                self._snap_active = bool(getattr(snap, "session_active", False))
                self._live = {int(k): str(v) for k, v in dict(snap.values).items()}
        self.update()

    def _live_value(self, fid: int) -> str:
        if self.runtime is None:
            return "—"
        return self._live.get(int(fid), "—")

    def _active(self) -> bool:
        if self.is_work:
            return self._snap_mode == "work"
        return self._snap_mode == "game"

    def _hero_status_text(self) -> str:
        if self.is_work:
            return "工作中" if self._active() else "未开启"
        return "游戏中" if self._active() else "未开启"

    def _hero_stats_text(self) -> str:
        if self.runtime is None:
            return f"整合 {len(self._members)} 项功能 · 运行时未接入，可先调整参数"
        if self.is_work:
            return (f"专注度 {self._live_value(13)} · 有效专注 {self._live_value(14)} · "
                    f"分心提醒 {self._live_value(15)} · 日报 {self._live_value(16)}")
        return (f"单局 {self._live_value(19)} · 判定 {self._live_value(20)} · "
                f"身体 {self._live_value(21)} · 高光 {self._live_value(22)}")

    def _action_label(self, key: str) -> str:
        if key == "toggle_work":
            return "退出工作模式" if self._snap_mode == "work" else "进入工作模式"
        if key == "toggle_game":
            return "退出游戏模式" if self._snap_mode == "game" else "进入游戏模式"
        if key == "game_session":
            return "结束本局" if self._snap_active else "开始本局"
        if key == "daily_report":
            return "生成今日报表"
        return "执行"

    # ------------------------------------------------------------------
    # 参数 / 保存 / 快捷动作
    # ------------------------------------------------------------------
    def _adjust_param(self, fid: int, key: str, step: int) -> None:
        sp = self._param_specs.get((fid, key))
        if sp is None:
            return
        cur = self._params.get((fid, key), sp.default)
        if sp.kind == "choice":
            values = [k for k, _ in sp.options]
            idx = values.index(str(cur)) if str(cur) in values else 0
            new_val = values[(idx + step) % len(values)]
        else:
            try:
                val = int(cur)
            except (TypeError, ValueError):
                val = int(sp.default)
            val += step * max(1, int(sp.step))
            if sp.minimum is not None:
                val = max(int(sp.minimum), val)
            if sp.maximum is not None:
                val = min(int(sp.maximum), val)
            new_val = val
        self._params[(fid, key)] = new_val
        self._status_msg = "参数已修改，点击「保存并关闭」生效"
        self.update()

    def save_changes(self, *, silent: bool = False) -> None:
        for (fid, key), value in self._params.items():
            self.store.set_param(fid, key, value)
        if self._on_saved is not None:
            try:
                self._on_saved(int(self.spec.fid))
            except Exception:
                pass
        if not silent:
            self._status_msg = "已保存"
        self.update()
        if not silent:
            # 「保存并关闭」：保存成功即关闭窗口；快捷动作内部静默保存不关闭
            self.close()

    def _run_action(self, key: str) -> None:
        rt = self.runtime
        if rt is None:
            self._status_msg = "运行时未接入，无法执行操作"
            self.update()
            return
        self.save_changes(silent=True)
        try:
            if key == "toggle_work":
                mode = rt.toggle_work_mode()
                self._status_msg = "已进入工作模式" if mode == "work" else "已退出工作模式"
            elif key == "toggle_game":
                mode = rt.toggle_game_mode()
                self._status_msg = "已进入游戏模式" if mode == "game" else "已退出游戏模式"
            elif key == "game_session":
                if bool(getattr(rt, "session_active", False)):
                    stats = rt.end_game_session() or {}
                    verdict = stats.get("verdict") or ""
                    self._status_msg = f"本局结束：{verdict}" if verdict else "本局已结束"
                else:
                    started = rt.start_game_session()
                    self._status_msg = "本局已开始" if started is not False else "本局已在进行中"
            elif key == "daily_report":
                path = rt.generate_daily_report()
                self._status_msg = f"报表已生成：{Path(str(path)).name}"
            else:
                self._status_msg = "未识别的操作"
        except Exception as exc:
            self._status_msg = f"操作失败：{exc}"
        self._refresh_live()
        self.update()
        if callable(self._on_saved):
            try:
                self._on_saved(int(self.spec.fid))
            except Exception:
                pass

    # ------------------------------------------------------------------
    # 说明窗 / 关闭
    # ------------------------------------------------------------------
    def _open_info_window(self) -> None:
        from .feature_info_dialog import FeatureInfoDialog
        from .placement import place_beside
        dlg = self._info_window
        if dlg is not None:
            try:
                if dlg.isVisible():
                    dlg.set_spec(self.spec)
                    if self.isVisible():
                        place_beside(self, dlg, gap=10, align_top=True)
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._info_window = None
        dlg = FeatureInfoDialog(self, self.spec)
        self._info_window = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_info_dialog(d))
        if self.isVisible():
            place_beside(self, dlg, gap=10, align_top=True)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        self.update()

    def _forget_info_dialog(self, dlg) -> None:
        if self._info_window is dlg:
            self._info_window = None
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._timer.isActive():
            self._timer.start()
        self._refresh_live()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        dlg = self._info_window
        if dlg is not None:
            try:
                dlg.close()
            except Exception:
                pass
            self._info_window = None
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # 命中 / 鼠标 / 键盘
    # ------------------------------------------------------------------
    def _hit_at(self, pos: QPointF) -> str:
        if _HEAD_CLOSE_RECT.contains(pos):
            return "close"
        if _BOOK_RECT.contains(pos):
            return "book"
        if _SETTINGS_RECT.contains(pos):
            return "settings"
        if _SAVE_RECT.contains(pos):
            return "save"
        for card in self._cards:
            if card.action and card.button_rect is not None and card.button_rect.contains(pos):
                return f"act:{card.action}"
            for i, sp in enumerate(card.params):
                _row, minus_r, _value_r, plus_r = param_widgets(card.rect, i)
                if minus_r.adjusted(-2, -3, 2, 3).contains(pos):
                    return f"param:{card.fid}:{sp.key}:-"
                if plus_r.adjusted(-2, -3, 2, 3).contains(pos):
                    return f"param:{card.fid}:{sp.key}:+"
        return ""

    def _is_header_drag(self, pos: QPointF) -> bool:
        if pos.y() > 44.0:
            return False
        if (_HEAD_CLOSE_RECT.contains(pos) or _BOOK_RECT.contains(pos)
                or _SETTINGS_RECT.contains(pos)):
            return False
        return True

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        key = self._hit_at(pos)
        if key == "close":
            self.close()
            return
        if key == "book":
            self._open_info_window()
            return
        if key == "settings":
            self._status_msg = "当前已在设置页，顶部齿轮为设置入口"
            self.update()
            return
        if key == "save":
            self.save_changes()
            return
        if key.startswith("act:"):
            self._run_action(key.split(":", 1)[1])
            return
        if key.startswith("param:"):
            _, fid_s, pkey, op = key.split(":", 3)
            self._adjust_param(int(fid_s), pkey, 1 if op == "+" else -1)
            return
        if self._is_header_drag(pos):
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        pos = event.position()
        key = self._hit_at(pos)
        if key != self._hot_key:
            self._hot_key = key
            self.update()
        if key:
            self.setCursor(Qt.PointingHandCursor)
        elif self._is_header_drag(pos):
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hot_key:
            self._hot_key = ""
            self.update()
        self.setCursor(Qt.ArrowCursor)
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    # 绘制
    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        cfg, synced, _radius = begin_hud_dialog(p, self, FW, FH, scope="panel")
        self._paint_header(p)
        self._paint_hero(p)
        self._paint_section(p)
        self._paint_cards(p)
        self._paint_footer(p)
        end_hud_dialog(p, cfg, synced, FW, FH, scope="panel", dpr=self.devicePixelRatioF())
        p.end()

    def _paint_header(self, p: QPainter) -> None:
        draw_holo_title(p, self.spec.title, 24.0, 14.0, 17.5, 90)
        tag = "WORK // BUNDLE" if self.is_work else "GAME // BUNDLE"
        draw_text(p, QRectF(286, 19, _SETTINGS_RECT.left() - 8.0 - 286.0, 16), tag, 9.2,
                  rgb(134, 156, 192), families=_FAM_EN, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_settings_button(p, _SETTINGS_RECT, hot=self._hot_key == "settings", active=True)
        self._paint_book_button(p)
        draw_round_close_button(p, _HEAD_CLOSE_RECT, hot=self._hot_key == "close")

    def _paint_book_button(self, p: QPainter) -> None:
        opened = False
        dlg = self._info_window
        if dlg is not None:
            try:
                opened = bool(dlg.isVisible())
            except RuntimeError:
                self._info_window = None
        draw_book_button(p, _BOOK_RECT, hot=self._hot_key == "book", active=opened)

    def _paint_hero(self, p: QPainter) -> None:
        r = _HERO_RECT
        accent = self._accent()
        active = self._active()
        tk = current_tokens()
        # 主状态面板：统一 panel 底板；工作青/游戏紫分类语义色保留在柔光、状态条与徽标描边
        draw_aux_panel(p, r, role="panel", accent=accent, glow=active, tokens=tk)
        p.save()
        # 左侧状态条（语义色保留，Alpha 随背景不透明度联动）
        bar = QRectF(r.x() + 14.0, r.y() + 16.0, 2.5, r.height() - 32.0)
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(accent.red(), accent.green(), accent.blue(),
                       tk.alpha_for(190 if active else 92)))
        p.drawRoundedRect(bar, 1.25, 1.25)
        draw_text(p, QRectF(r.x() + 28.0, r.y() + 10.0, 260.0, 14.0),
                  "MODE STATUS // 当前状态", 8.0,
                  rgb(accent.red(), accent.green(), accent.blue(), tk.alpha_for(190)),
                  families=_FAM_EN)
        st_col = rgb(126, 244, 214) if active else rgb(170, 190, 216)
        draw_text(p, QRectF(r.x() + 28.0, r.y() + 24.0, 250.0, 34.0),
                  self._hero_status_text(), 23.0, st_col, bold=True, families=_FAM)
        # 右侧整合徽标：次级底用 muted Token，分类强调色描边保留
        badge = QRectF(r.right() - 168.0, r.y() + 14.0, 150.0, 24.0)
        draw_aux_panel(p, badge, role="muted", radius=12.0, border=False, tokens=tk)
        p.setPen(QPen(rgb(accent.red(), accent.green(), accent.blue(), tk.alpha_for(64)), 0.9))
        p.setBrush(Qt.NoBrush)
        p.drawPath(rounded_path(badge, 12.0))
        draw_text(p, badge, f"整合 {len(self._members)} 项功能", 9.2,
                  rgb(186, 232, 248), families=_FAM, align=Qt.AlignCenter)
        # 底部关键指标
        draw_text(p, QRectF(r.x() + 28.0, r.y() + 62.0, r.width() - 50.0, 18.0),
                  self._hero_stats_text(), 9.0, rgb(163, 194, 226),
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        p.restore()

    def _paint_section(self, p: QPainter) -> None:
        draw_section_title(p, "整合功能", _MARGIN, _SECTION_Y, 0.0, 0)
        draw_text(p, QRectF(FW - 330.0, _SECTION_Y + 1.0, 304.0, 16.0),
                  f"共 {len(self._cards)} 项 · 修改参数后点击「保存并关闭」生效", 8.8,
                  rgb(134, 164, 200), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)

    def _paint_cards(self, p: QPainter) -> None:
        accent = self._accent()
        tk = current_tokens()
        for card in self._cards:
            r = card.rect
            hot = (self._hot_key.startswith(f"param:{card.fid}:")
                   or (card.action and self._hot_key == f"act:{card.action}"))
            # 普通功能卡片：统一 card 底板 + Token hover 薄雾；工作/游戏分类色保留在顶部装饰线
            draw_aux_panel(p, r, role="card", hover=hot, accent=accent, tokens=tk)
            p.save()
            top_line = QRectF(r.x() + 14.0, r.y() + 1.0, min(92.0, r.width() * 0.36), 1.2)
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(accent.red(), accent.green(), accent.blue(),
                           tk.alpha_for(120 if hot else 64)))
            p.drawRect(top_line)

            tx = r.x() + 12.0
            tw = r.width() - 24.0
            if card.full_width:
                btn = card.button_rect
                tw_left = (btn.x() - tx - 12.0) if btn is not None else tw
                draw_text(p, QRectF(tx, r.y() + 9.0, tw_left, 20.0), card.title, 10.4,
                          rgb(226, 240, 255), bold=True, families=_FAM,
                          align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
                lv = self._live_value(card.fid)
                draw_text(p, QRectF(tx, r.y() + 32.0, tw_left, 24.0), lv,
                          13.8 if len(lv) <= 10 else 12.0, rgb(160, 242, 255),
                          bold=True, families=_FAM,
                          align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            else:
                draw_text(p, QRectF(tx, r.y() + 9.0, tw, 20.0), card.title, 10.2,
                          rgb(226, 240, 255), bold=True, families=_FAM,
                          align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
                lv = self._live_value(card.fid)
                lv_px = 14.6 if len(lv) <= 9 else (12.6 if len(lv) <= 15 else 11.2)
                draw_text(p, QRectF(tx, r.y() + 31.0, tw, 25.0), lv, lv_px,
                          rgb(160, 242, 255) if self.runtime is not None else rgb(138, 160, 190),
                          bold=True, families=_FAM,
                          align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

            if card.action and card.button_rect is not None:
                hot_btn = self._hot_key == f"act:{card.action}"
                paint_neon_button(
                    p, card.button_rect, self._action_label(card.action),
                    primary=card.action in ("toggle_work", "toggle_game"),
                    hot=hot_btn, enabled=True, px=10.0,
                )

            if not card.action and not card.params:
                hint = _PLAIN_HINTS.get(card.fid, self.spec.summary)
                draw_text(p, QRectF(tx, r.y() + 60.0, tw, 16.0), hint, 8.4,
                          rgb(132, 162, 198), families=_FAM,
                          align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

            for i, sp in enumerate(card.params):
                row, minus_r, value_r, plus_r = param_widgets(r, i)
                draw_aux_panel(p, row, role="muted", tokens=tk)
                label_r = QRectF(row.x() + 8.0, row.y(), minus_r.x() - (row.x() + 8.0) - 2.0, row.height())
                draw_text(p, label_r, sp.label, 8.5, rgb(166, 192, 224), families=_FAM,
                          align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
                paint_neon_button(p, minus_r, "−", hot=self._hot_key == f"param:{card.fid}:{sp.key}:-",
                                  px=9.5)
                paint_neon_button(p, plus_r, "＋", hot=self._hot_key == f"param:{card.fid}:{sp.key}:+",
                                  px=9.0)
                val = self._params.get((card.fid, sp.key), sp.default)
                draw_text(p, value_r, display_param_value(sp, val), 9.2,
                          rgb(212, 244, 255), bold=True, families=_FAM,
                          align=Qt.AlignCenter, elide=True)
            phint = _PARAM_HINTS.get(card.fid)
            if phint and card.params:
                hint_y = r.y() + 62.0 + len(card.params) * 28.0 + 4.0
                if hint_y + 15.0 <= r.bottom() - 4.0:
                    draw_text(p, QRectF(tx, hint_y, tw, 15.0), phint, 8.2,
                              rgb(124, 154, 192), families=_FAM,
                              align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            p.restore()

    def _paint_footer(self, p: QPainter) -> None:
        msg = self._status_msg or "参数保存在本地用户数据目录 · 模式切换与生成报表立即生效"
        col = rgb(162, 244, 255) if self._status_msg else rgb(128, 158, 194)
        draw_text(p, QRectF(_MARGIN, FH - 76.0, FW - 2 * _MARGIN, 20.0), msg, 9.0, col,
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        paint_neon_button(p, _SAVE_RECT, SAVE_LABEL, primary=True,
                          hot=self._hot_key == "save", px=10.2)