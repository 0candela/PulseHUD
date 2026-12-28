"""SparkWindow：监测面板（鼠标从主界面曲线左→右滑动后展开）。

两种展示模式（通过右上角关闭按钮左侧的切换键切换，选择保存到 用户数据\\monitor_panel.json）：
  · 简洁模式：两列卡片网格，点整块卡片直接进入对应模块；
  · 世界树模式：以《战双帕弥什》世界树为参考的机械-有机巨树，七个枝头节点对应七组分类，
    点击节点展开该分类下的功能列表，再点功能进入模块。

窗口 520×600，可拖动、Esc / 右上角 × 关闭。
"""

from __future__ import annotations

import math
import time
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import (
    QBrush, QColor, QFontMetricsF, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen,
)
from PySide6.QtWidgets import QWidget

from .. import paths
from ..config.world_tree import WorldTreeConfig, WorldTreeConfigStore
from ..features import (
    LISTED_FEATURES, SIMPLE_FEATURES, FeatureStore, bundle_members, feature_spec,
)
from ..features.runtime import MODE_GAME, MODE_WORK, MonitorSnapshot
from .aux_theme import aux_surface_path, current_config
from .dialogs.cyber_frame import paint_cyber_frame
from .dialogs.placement import place_beside
from .hud_motion import DUR_IN, SHIFT_Y, hud_ease
from .painters.acrylic import disable_acrylic
from .painters.header import paint_holo_close_x
from .painters.primitives import chamfer_path, draw_text, make_text_font, rgb
from .world_tree import (
    MODE_LABELS, MODE_SIMPLE, MODE_WORLD_TREE, OVERLAY_BACK_RECT, OVERLAY_RECT,
    OVERLAY_ROW_Y0, WORLD_CATEGORIES, WORLD_CATEGORIES_BY_KEY, PanelModeStore, core_at,
    get_world_tree_renderer, node_at, overlay_row_at,
)

_PANEL_W = 520
_PANEL_H = 600
_HEADER_H = 50.0
_VIEW_TOP = 50.0
_VIEW_BOTTOM_PAD = 10.0
_COLS = 1
_MARGIN_X = 14.0
_GAP_X = 0.0
_ROW_W = _PANEL_W - 2.0 * _MARGIN_X          # 492
_ROW_H = 42.0
_ROW_STEP = 44.0
_TILE_W = _ROW_W
_TILE_H = _ROW_H
_TILE_GAP_Y = _ROW_STEP - _ROW_H
_TILE_STEP = _ROW_STEP
_GROUP_H = 24.0
_GROUP_GAP = 6.0
_TOP_PAD = 6.0
_SCROLL_W = 2.0
_CLOSE_W = 34.0
_CLOSE_H = 34.0
_MODE_W = 34.0
_MODE_H = 34.0
_MODE_GAP = 2.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_ZONE_COLORS = {"rest": rgb(56, 232, 160), "normal": rgb(255, 214, 64), "high": rgb(255, 96, 118)}
_TITLE_PX_CACHE: dict[tuple[str, float], float] = {}

# 简洁模式：无框全息清单分组（严格按功能分组，组内保持 SIMPLE_FEATURES 顺序）
_SIMPLE_GROUPS = (
    ("监测与存储", (7, 28)),
    ("提醒与模式", (12, 32, 33, 34)),
    ("交互与事件", (35, 36, 37, 38)),
)
# 面板展示文案覆盖（其余沿用 features.catalog 的 summary）
_SIMPLE_SUMMARY_OVERRIDES = {
    12: "专注 · 单核 · 状态 · 统计",
    35: "心率合理 · 逢败破防时播放反击",
    38: "桌面客体融盘 · 教主降临",
}

# 世界树核心圆球：连续快速点击 5 次打开右侧独立的「世界树核心」窗口（与恐怖片模式无关）
_CORE_CLICK_COUNT = 5
_CORE_CLICK_GAP_S = 0.65     # 相邻两次点击的最大间隔
_CORE_CLICK_WINDOW_S = 2.5   # 5 次点击须落在该时间窗内


def _fit_title_px(text: str, width: float, default: float = 11.8, minimum: float = 8.0) -> float:
    """标题较长时按宽度自适应缩小字号，保证整句完整显示而不被省略。"""
    key = (text, width)
    cached = _TITLE_PX_CACHE.get(key)
    if cached is not None:
        return cached
    size = default
    while size > minimum:
        fm = QFontMetricsF(make_text_font(size, bold=True, families=_FAM))
        if fm.horizontalAdvance(text) <= width:
            break
        size -= 0.25
    size = max(minimum, round(size, 2))
    _TITLE_PX_CACHE[key] = size
    return size


def _build_simple_layout():
    """生成简洁模式分组清单布局：返回（分组标题列表[(标题, y)]、行索引->内容 y、总内容高）。"""
    by_fid = {spec.fid: i for i, spec in enumerate(SIMPLE_FEATURES)}
    headers: list[tuple[str, float]] = []
    rows: dict[int, float] = {}
    used: set[int] = set()
    cursor = _TOP_PAD
    for gi, (title, fids) in enumerate(_SIMPLE_GROUPS):
        idxs = [by_fid[f] for f in fids if f in by_fid and by_fid[f] not in used]
        if not idxs:
            continue
        if headers:
            cursor += _GROUP_GAP
        headers.append((title, cursor))
        cursor += _GROUP_H
        for idx in idxs:
            rows[idx] = cursor
            used.add(idx)
            cursor += _ROW_STEP
    leftover = [i for i in range(len(SIMPLE_FEATURES)) if i not in used]
    if leftover:
        if headers:
            cursor += _GROUP_GAP
        headers.append(("其他", cursor))
        cursor += _GROUP_H
        for idx in leftover:
            rows[idx] = cursor
            cursor += _ROW_STEP
    total = max((top + _ROW_H for top in rows.values()), default=0.0)
    return headers, rows, total


_SIMPLE_HEADERS, _SIMPLE_ROWS, _SIMPLE_CONTENT_H = _build_simple_layout()


def _row_count() -> int:
    return len(SIMPLE_FEATURES)


def row_height(index: int) -> float:
    """第 index 行在内容坐标系里的纵向偏移（不含滚动）。"""
    return _SIMPLE_ROWS.get(int(index), 0.0)


def content_height() -> float:
    return float(_SIMPLE_CONTENT_H)


def _simple_summary(spec) -> str:
    return _SIMPLE_SUMMARY_OVERRIDES.get(int(spec.fid), spec.summary)


class SparkWindow(QWidget):
    def __init__(self, parent=None, *, runtime=None, store: FeatureStore | None = None,
                 on_open_settings=None, mode_store: PanelModeStore | None = None,
                 zone_music=None, cfg_provider=None, recent_samples=None) -> None:
        super().__init__(parent)
        self._cfg_provider = cfg_provider
        self._main_window = None
        self.setWindowTitle("监测面板")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.resize(_PANEL_W, _PANEL_H)
        self._runtime = runtime
        self._zone_music = zone_music
        self._recent_samples = recent_samples
        self._store = store or FeatureStore(None)
        self._on_open_settings = on_open_settings
        self._dragging = False
        self._offset = QPoint()
        self._grow = 1.0
        self._grow_anim: QVariantAnimation | None = None
        self._scroll_y = 0.0
        self._scroll_drag = False
        self._scroll_drag_offset = 0.0
        self._hover_key = ""
        self._snap: MonitorSnapshot | None = None
        self._settings_dialog = None
        self._mode_center_dialog = None
        self._activity_dialog = None
        self._sedentary_dialog = None
        self._showcase_dialog = None
        self._horror_dialog = None
        self._breathing_dialog = None
        self._human_dialog = None
        self._counter_attack_dialog = None
        self._jiao_zhu_dialog = None
        self._core_dialog = None
        self._tree_style_dialog = None
        self._keep_style_on_core_close = False
        self._core_click_times: list[float] = []
        # 展示模式（简洁模式 / 世界树模式）与当前展开的世界树分类
        self._mode_store = mode_store or self._build_mode_store(runtime, self._store)
        self._mode = self._mode_store.mode
        self._world_category = ""
        self._world_renderer = get_world_tree_renderer()
        self._tree_cfg_store = self._build_tree_store(runtime, self._store, self._mode_store)
        self._tree_cfg = self._tree_cfg_store.config.copy()
        self._wt_pointer = QPointF(0.0, 0.0)
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._refresh_live)
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(55)
        self._anim_timer.timeout.connect(self._on_anim_tick)
        self._refresh_live()

    def toggle_zone_music_pause(self) -> None:
        """切换面板关联的背景区间音乐暂停状态。"""
        if self._zone_music is not None:
            self._zone_music.toggle_pause()

    def zone_music_status(self) -> tuple[bool, bool, str | None]:
        """返回背景区间音乐状态：(正在播放, 已暂停, 当前曲目路径)。"""
        zm = self._zone_music
        if zm is None:
            return False, False, None
        try:
            return (
                bool(getattr(zm, "is_playing", False)),
                bool(getattr(zm, "paused", False)),
                getattr(zm, "current_path", None),
            )
        except Exception:
            return False, False, None

    @staticmethod
    def _build_mode_store(runtime, store) -> PanelModeStore:
        root = getattr(runtime, "root", None)
        if root is not None:
            return PanelModeStore(paths.monitor_panel_file(root))
        spath = getattr(store, "path", None)
        if spath is not None:
            try:
                return PanelModeStore(Path(spath).parent / "monitor_panel.json")
            except TypeError:
                pass
        return PanelModeStore(None)

    @staticmethod
    def _build_tree_store(runtime, store, mode_store) -> WorldTreeConfigStore:
        root = getattr(runtime, "root", None)
        if root is not None:
            return WorldTreeConfigStore(paths.world_tree_style_file(root))
        mpath = getattr(mode_store, "path", None)
        if mpath is not None:
            return WorldTreeConfigStore(Path(mpath).parent / "world_tree.json")
        spath = getattr(store, "path", None)
        if spath is not None:
            try:
                return WorldTreeConfigStore(Path(spath).parent / "world_tree.json")
            except TypeError:
                pass
        return WorldTreeConfigStore(None)

    def _world_settings_rect(self) -> QRectF:
        """世界树模式左上角精简后的「树样式」细线性图标入口（视觉重心让给世界树）。"""
        return QRectF(16.0, 15.0, 62.0, 22.0)

    # ------------------------------------------------------------------
    # 展示模式切换
    # ------------------------------------------------------------------
    def _mode_rect(self) -> QRectF:
        """右上角切换按钮（位于关闭按钮左边）。"""
        return QRectF(self.width() - _CLOSE_W - _MODE_W - _MODE_GAP - 2.0, 3.0, _MODE_W, _MODE_H)

    def _mode_label(self) -> str:
        return MODE_LABELS.get(self._mode, MODE_LABELS[MODE_SIMPLE])

    def _toggle_mode(self) -> None:
        new_mode = MODE_WORLD_TREE if self._mode == MODE_SIMPLE else MODE_SIMPLE
        self._set_mode(new_mode)

    def _set_mode(self, mode: str, *, persist: bool = True) -> None:
        if mode not in MODE_LABELS:
            return
        changed = mode != self._mode
        self._mode = mode
        self._hover_key = ""
        self._world_category = ""
        self._core_click_times = []
        self._wt_pointer = QPointF(0.0, 0.0)
        if persist:
            self._mode_store.set_mode(mode)
        if mode == MODE_SIMPLE:
            self._clamp_scroll()
        if self.isVisible() and mode == MODE_WORLD_TREE:
            self._anim_timer.start()
        else:
            self._anim_timer.stop()
        if changed:
            self.update()

    def _on_anim_tick(self) -> None:
        if self.isVisible() and self._mode == MODE_WORLD_TREE:
            self.update()

    def _open_world_category(self, key: str) -> None:
        if key in WORLD_CATEGORIES_BY_KEY:
            self._world_category = key
            self._core_click_times = []
            # 点击反馈：花苞舒展绽放 + 涟漪 + 向上飘散的光点
            self._world_renderer.note_click(key)
            self.update()

    def _close_world_category(self) -> None:
        if self._world_category:
            # 返回世界树时枝头花苞再轻轻绽放一次
            self._world_renderer.note_click(self._world_category)
            self._world_category = ""
            self.update()

    def _active_world_categories(self) -> tuple[str, ...]:
        """已激活 / 正在运行的分类（枝头花苞饱满发光、轻轻呼吸）；其余保持含苞灰白的半透明状态。"""
        keys: list[str] = []
        for cat in WORLD_CATEGORIES:
            try:
                if any(self._feature_enabled(fid) for fid in cat.fids):
                    keys.append(cat.key)
            except Exception:
                continue
        return tuple(keys)

    def _mode_active(self, target: str) -> bool:
        rt = self._runtime
        if rt is not None:
            try:
                if str(getattr(rt, "mode", "normal")) == target:
                    return True
            except Exception:
                pass
        if self._snap is not None:
            try:
                return str(getattr(self._snap, "mode", "normal")) == target
            except Exception:
                pass
        return False

    def _feature_enabled(self, fid: int) -> bool:
        """卡片/节点亮灭：任务模式卡在进入工作或游戏模式时点亮；其余子卡跟随对应模式。"""
        fid = int(fid)
        if fid == 12:
            return self._mode_active(MODE_WORK) or self._mode_active(MODE_GAME)
        if fid in (13, 14, 15, 16):
            return self._mode_active(MODE_WORK)
        if fid in (17, 18, 19, 20, 21, 22):
            return self._mode_active(MODE_GAME)
        try:
            return bool(self._store.enabled(fid))
        except Exception:
            return False

    # ------------------------------------------------------------------
    # 显示 / 动画
    # ------------------------------------------------------------------
    def show_below(self, main_window, *, beside=None) -> None:
        """显示监测面板：始终排在主界面右侧（与设置页互斥，不再与设置页并排）。"""
        self._main_window = main_window
        try:
            from .dialogs.placement import layout_right_chain
            layout_right_chain(main_window, [self], gap=10)
        except Exception:
            pass
        self._grow = 0.0
        self.setFixedSize(_PANEL_W, _PANEL_H)
        self.show()
        self.raise_()
        self._timer.start()
        if self._mode == MODE_WORLD_TREE:
            self._anim_timer.start()
        self._refresh_live()
        if self._grow_anim is not None:
            try:
                self._grow_anim.stop()
                self._grow_anim.deleteLater()
            except RuntimeError:
                pass
        # 200ms 淡入 + 6px 上移 + 扫描线（缓动在绘制端按 cubic-bezier(0.22,1,0.36,1) 应用）
        anim = QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(DUR_IN)
        anim.setEasingCurve(QEasingCurve.Linear)
        anim.valueChanged.connect(self._on_grow_step)
        anim.finished.connect(self._on_grow_done)
        self._grow_anim = anim
        anim.start()

    def _place_task_window(self, dlg) -> None:
        """把监测面板打开的任务窗紧贴面板右侧，必要时整排左移主界面与面板让出屏幕空间。"""
        if not self.isVisible():
            return
        main = getattr(self, "_main_window", None)
        if main is not None:
            try:
                from .dialogs.placement import layout_task_beside_panel
                layout_task_beside_panel(main, self, dlg, gap=10)
                return
            except Exception:
                pass
        place_beside(self, dlg, gap=10, align_top=True)

    def _on_grow_step(self, value) -> None:
        self._grow = max(0.0, min(1.0, float(value)))
        self.update()

    def _on_grow_done(self) -> None:
        self._grow = 1.0
        if self.width() != _PANEL_W or self.height() != _PANEL_H:
            self.setFixedSize(_PANEL_W, _PANEL_H)
        self.update()

    # ------------------------------------------------------------------
    # 数据 / 设置窗
    # ------------------------------------------------------------------
    def _refresh_live(self) -> None:
        if self._runtime is not None:
            try:
                self._snap = self._runtime.snapshot()
            except Exception:
                self._snap = None
        self.update()

    def _value_for(self, fid: int) -> str:
        if self._snap is not None:
            return str(self._snap.values.get(fid) or "—")
        if fid == 4:
            return {"1m": "1 分钟", "5m": "5 分钟", "30m": "30 分钟"}.get(
                str(self._store.param(4, "window")), "5 分钟")
        return "—"

    def _close_dialog_attr(self, attr: str) -> None:
        """关闭并清空 SparkWindow 持有的独立弹窗引用。"""
        dlg = getattr(self, attr, None)
        if dlg is None:
            return
        setattr(self, attr, None)
        try:
            dlg.close()
        except Exception:
            pass

    def _close_feature_windows(self, keep: str = "") -> None:
        """各功能弹窗互斥：打开任一功能时关闭其余功能弹窗，只保留当前要打开的这一个。

        keep 取值：""（全关）、"settings"（功能/整合设置窗）、"mode_center"（任务模式窗）、
        "showcase"（全息展示窗）、"activity"（动态识别窗）、"sedentary"（智能久坐提醒窗）、
        "horror"（恐怖片模式窗）、"breathing"（引导呼吸放松窗）、"human"（人类测试窗）、
        "counter_attack"（反击窗）、"jiao_zhu"（教主降世窗）。
        """
        if keep != "settings":
            self._close_dialog_attr("_settings_dialog")
        if keep != "mode_center":
            self._close_dialog_attr("_mode_center_dialog")
        if keep != "showcase":
            self._close_showcase()
        if keep != "activity":
            self._close_dialog_attr("_activity_dialog")
        if keep != "sedentary":
            self._close_dialog_attr("_sedentary_dialog")
        if keep != "horror":
            self._close_dialog_attr("_horror_dialog")
        if keep != "breathing":
            self._close_dialog_attr("_breathing_dialog")
        if keep != "human":
            self._close_dialog_attr("_human_dialog")
        if keep != "counter_attack":
            self._close_dialog_attr("_counter_attack_dialog")
        if keep != "jiao_zhu":
            self._close_dialog_attr("_jiao_zhu_dialog")

    def _close_aux_windows(self) -> None:
        """打开功能弹窗时顺带关闭世界树核心圆球窗与树样式窗。"""
        self._close_dialog_attr("_core_dialog")
        self._close_dialog_attr("_tree_style_dialog")

    def _open_feature(self, fid: int) -> None:
        fid = int(fid)
        if fid == 36:
            self._open_activity_detect()
            return
        if fid == 32:
            self._open_sedentary()
            return
        if fid == 34:
            self._open_horror_mode()
            return
        if fid == 33:
            self._open_breathing_relax()
            return
        if fid == 37:
            self._open_human_test()
            return
        if fid == 35:
            self._open_counter_attack()
            return
        if fid == 38:
            self._open_jiao_zhu()
            return
        if fid in (12, 17, 27):
            self._open_mode_center(fid)
            return
        from .dialogs.feature_showcase_dialog import is_showcase_feature
        if is_showcase_feature(fid):
            self._open_showcase(fid)
            return
        self._close_aux_windows()
        self._close_feature_windows(keep="settings")
        dlg = self._settings_dialog
        if dlg is not None:
            try:
                if dlg.isVisible() and getattr(dlg, "spec", None) is not None and dlg.spec.fid == fid:
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._settings_dialog = None
            self._close_dialog_attr("_settings_dialog")
        from .dialogs.feature_bundle_dialog import FeatureBundleDialog
        from .dialogs.feature_settings_dialog import FeatureSettingsDialog
        spec = feature_spec(fid)
        if bundle_members(fid):
            dlg = FeatureBundleDialog(self, spec, self._store, runtime=self._runtime,
                                      on_saved=self._on_feature_saved)
        else:
            dlg = FeatureSettingsDialog(self, spec, self._store, runtime=self._runtime,
                                        on_saved=self._on_feature_saved)
        self._settings_dialog = dlg
        if self.isVisible():
            self._place_task_window(dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _on_feature_saved(self, fid: int) -> None:
        self._refresh_live()

    def refresh_frame_views(self) -> None:
        """设置页预览/保存边框配置时立即刷新监测面板与任务模式页（如正打开）。"""
        self.update()
        dlg = self._mode_center_dialog
        if dlg is not None:
            try:
                dlg.update()
            except RuntimeError:
                self._mode_center_dialog = None

    def _open_mode_center(self, fid: int) -> None:
        """功能 12「任务模式」：原工作模式 / 游戏模式 / 3D 转场三合一窗口（单实例复用）。

        12 与 17 都打开同一个「任务模式」窗口（工作与游戏已合并为一个功能）；
        从 27 进入时额外打开转场设置。
        """
        from .dialogs.mode_center_dialog import ModeCenterDialog
        fid = int(fid)
        self._close_aux_windows()
        self._close_feature_windows(keep="mode_center")
        dlg = self._mode_center_dialog
        if dlg is not None:
            try:
                if dlg.isVisible():
                    if fid == 27:
                        dlg.open_transition_settings()
                    dlg.raise_()
                    dlg.activateWindow()
                    self.update()
                    return
            except RuntimeError:
                self._mode_center_dialog = None
            self._close_dialog_attr("_mode_center_dialog")
        dlg = ModeCenterDialog(self, store=self._store, runtime=self._runtime,
                               initial_fid=fid, on_saved=self._on_feature_saved,
                               cfg_provider=self._cfg_provider)
        self._mode_center_dialog = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_mode_center_dialog(d))
        if self.isVisible():
            self._place_task_window(dlg)
        dlg.show()
        if fid == 27:
            dlg.open_transition_settings()
        dlg.raise_()
        dlg.activateWindow()
        self.update()

    def _forget_mode_center_dialog(self, dlg) -> None:
        if self._mode_center_dialog is dlg:
            self._mode_center_dialog = None
        self.update()

    def _open_showcase(self, fid: int) -> None:
        """展示类功能：打开全息数据展示窗（单实例复用，可在 4 个展示页间切换）。"""
        from .dialogs.feature_showcase_dialog import FeatureShowcaseDialog
        self._close_aux_windows()
        self._close_feature_windows(keep="showcase")
        dlg = self._showcase_dialog
        if dlg is not None:
            try:
                if dlg.isVisible():
                    dlg.set_feature(fid)
                    dlg.raise_()
                    dlg.activateWindow()
                    self.update()
                    return
            except RuntimeError:
                self._showcase_dialog = None
            self._close_dialog_attr("_showcase_dialog")
        dlg = FeatureShowcaseDialog(self, feature_spec(fid), self._store, runtime=self._runtime,
                                    on_closed=self._forget_showcase,
                                    recent_samples=self._recent_samples)
        self._showcase_dialog = dlg
        if self.isVisible():
            self._place_task_window(dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        self.update()

    def _close_showcase(self) -> None:
        self._close_dialog_attr("_showcase_dialog")

    def _forget_showcase(self, dlg) -> None:
        if self._showcase_dialog is dlg:
            self._showcase_dialog = None
        self.update()

    def _open_activity_detect(self) -> None:
        """功能 36「动态识别」：直接打开独立实时活动窗口（单实例复用）。"""
        self._close_aux_windows()
        self._close_feature_windows(keep="activity")
        dlg = self._activity_dialog
        if dlg is not None:
            try:
                if dlg.isVisible():
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._activity_dialog = None
            self._close_dialog_attr("_activity_dialog")
        from .dialogs.activity_detect_dialog import ActivityDetectDialog
        dlg = ActivityDetectDialog(self, runtime=self._runtime, store=self._store)
        self._activity_dialog = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_activity_dialog(d))
        if self.isVisible():
            self._place_task_window(dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _forget_activity_dialog(self, dlg) -> None:
        if self._activity_dialog is dlg:
            self._activity_dialog = None
        self.update()

    def _open_sedentary(self) -> None:
        """功能 32「智能久坐提醒」：直接打开独立久坐窗口（单实例复用）。"""
        self._close_aux_windows()
        self._close_feature_windows(keep="sedentary")
        dlg = self._sedentary_dialog
        if dlg is not None:
            try:
                if dlg.isVisible():
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._sedentary_dialog = None
            self._close_dialog_attr("_sedentary_dialog")
        from .dialogs.sedentary_dialog import SedentaryDialog
        dlg = SedentaryDialog(self, runtime=self._runtime, store=self._store)
        self._sedentary_dialog = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_sedentary_dialog(d))
        if self.isVisible():
            self._place_task_window(dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _forget_sedentary_dialog(self, dlg) -> None:
        if self._sedentary_dialog is dlg:
            self._sedentary_dialog = None
        self.update()

    def _open_horror_mode(self) -> None:
        """功能 34「恐怖片模式」：打开独立惊吓统计窗口（仅由特色模式功能入口进入）。"""
        self._close_aux_windows()
        self._close_feature_windows(keep="horror")
        dlg = self._horror_dialog
        if dlg is not None:
            try:
                if dlg.isVisible():
                    if self.isVisible():
                        self._place_task_window(dlg)
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._horror_dialog = None
            self._close_dialog_attr("_horror_dialog")
        self._core_click_times = []
        from .dialogs.horror_mode_dialog import HorrorModeDialog
        dlg = HorrorModeDialog(self, runtime=self._runtime, store=self._store)
        self._horror_dialog = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_horror_dialog(d))
        if self.isVisible():
            self._place_task_window(dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _open_breathing_relax(self) -> None:
        """功能 33「引导呼吸放松」：直接打开独立呼吸引导窗口，不再进入参数设置页。"""
        self._close_aux_windows()
        self._close_feature_windows(keep="breathing")
        dlg = self._breathing_dialog
        if dlg is not None:
            try:
                if dlg.isVisible():
                    if self.isVisible():
                        self._place_task_window(dlg)
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._breathing_dialog = None
            self._close_dialog_attr("_breathing_dialog")
        from .dialogs.breathing_relax_dialog import BreathingRelaxDialog
        dlg = BreathingRelaxDialog(self, runtime=self._runtime, store=self._store)
        self._breathing_dialog = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_breathing_dialog(d))
        if self.isVisible():
            self._place_task_window(dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _forget_breathing_dialog(self, dlg) -> None:
        if self._breathing_dialog is dlg:
            self._breathing_dialog = None
        self.update()

    def _forget_horror_dialog(self, dlg) -> None:
        if self._horror_dialog is dlg:
            self._horror_dialog = None
        self.update()

    def _open_human_test(self) -> None:
        """功能 37「人类测试」：打开独立四路心率比对窗口（单实例复用）。"""
        self._close_aux_windows()
        self._close_feature_windows(keep="human")
        dlg = self._human_dialog
        if dlg is not None:
            try:
                if dlg.isVisible():
                    if self.isVisible():
                        self._place_task_window(dlg)
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._human_dialog = None
            self._close_dialog_attr("_human_dialog")
        from .dialogs.human_test_dialog import HumanTestDialog
        dlg = HumanTestDialog(self, runtime=self._runtime, store=self._store)
        self._human_dialog = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_human_dialog(d))
        if self.isVisible():
            self._place_task_window(dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _forget_human_dialog(self, dlg) -> None:
        if self._human_dialog is dlg:
            self._human_dialog = None
        self.update()

    def _open_counter_attack(self) -> None:
        """功能 35「反击」：打开独立连败守护与反击音乐窗口（单实例复用）。"""
        self._close_aux_windows()
        self._close_feature_windows(keep="counter_attack")
        dlg = self._counter_attack_dialog
        if dlg is not None:
            try:
                if dlg.isVisible():
                    if self.isVisible():
                        self._place_task_window(dlg)
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._counter_attack_dialog = None
            self._close_dialog_attr("_counter_attack_dialog")
        from .dialogs.counter_attack_dialog import CounterAttackDialog
        dlg = CounterAttackDialog(self, runtime=self._runtime, store=self._store)
        self._counter_attack_dialog = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_counter_attack_dialog(d))
        if self.isVisible():
            self._place_task_window(dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _forget_counter_attack_dialog(self, dlg) -> None:
        if self._counter_attack_dialog is dlg:
            self._counter_attack_dialog = None
        self.update()

    def _open_jiao_zhu(self) -> None:
        """功能 38「教主降世」：打开 DesktopDance 全息风格控制台（单实例复用）。"""
        self._close_aux_windows()
        self._close_feature_windows(keep="jiao_zhu")
        dlg = self._jiao_zhu_dialog
        if dlg is not None:
            try:
                if dlg.isVisible():
                    if self.isVisible():
                        self._place_task_window(dlg)
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._jiao_zhu_dialog = None
            self._close_dialog_attr("_jiao_zhu_dialog")
        from .dialogs.jiao_zhu_dialog import JiaoZhuDialog
        dlg = JiaoZhuDialog(self, runtime=self._runtime, store=self._store)
        self._jiao_zhu_dialog = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_jiao_zhu_dialog(d))
        if self.isVisible():
            self._place_task_window(dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _forget_jiao_zhu_dialog(self, dlg) -> None:
        if self._jiao_zhu_dialog is dlg:
            self._jiao_zhu_dialog = None
        self.update()

    def _open_world_core(self) -> None:
        """世界树核心圆球连点 5 次：打开独立的「世界树核心」窗口（不是恐怖片模式）。"""
        self._close_feature_windows()
        dlg = self._core_dialog
        if dlg is not None:
            try:
                if dlg.isVisible():
                    if self.isVisible():
                        self._place_task_window(dlg)
                    dlg.set_config(self._tree_cfg)
                    if self.isVisible():
                        self._place_task_window(dlg)
                    style = self._tree_style_dialog
                    if style is not None:
                        try:
                            if style.isVisible():
                                place_beside(dlg, style, gap=10, align_top=True)
                                style.raise_()
                        except RuntimeError:
                            self._tree_style_dialog = None
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._core_dialog = None
            self._close_dialog_attr("_core_dialog")
        # 新开世界树核心时收起旧的树样式窗，避免留下无主辅助窗
        self._close_dialog_attr("_tree_style_dialog")
        self._core_click_times = []
        from .dialogs.world_tree_core_dialog import WorldTreeCoreDialog
        dlg = WorldTreeCoreDialog(
            self, self._tree_cfg,
            on_open_style=lambda: self._open_tree_style_dialog(
                anchor=self._core_dialog, keep_core=True),
        )
        self._core_dialog = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_core_dialog(d))
        if self.isVisible():
            self._place_task_window(dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _forget_core_dialog(self, dlg) -> None:
        if self._core_dialog is dlg:
            self._core_dialog = None
        # 世界树核心窗口关闭时，一起收起它右侧的树样式设置窗，避免留下无主辅助窗
        if not self._keep_style_on_core_close:
            self._close_dialog_attr("_tree_style_dialog")
        self.update()

    def _open_tree_style_dialog(self, anchor=None, *, keep_core: bool = False) -> None:
        """世界树样式设置窗（左上角设置键 / 世界树核心齿轮共用）。

        · 从主面板打开：关闭当前功能窗与世界树核心窗；
        · 从世界树核心窗打开（keep_core=True）：保留核心窗，并把样式窗贴在核心窗右侧。
        """
        self._close_feature_windows()
        if not keep_core:
            # 从面板切到样式设置：仅关闭核心窗，样式窗保留并重新贴靠面板
            self._keep_style_on_core_close = True
            try:
                self._close_dialog_attr("_core_dialog")
            finally:
                self._keep_style_on_core_close = False
        anchor_win = anchor
        if anchor_win is None:
            anchor_win = self if self.isVisible() else None
        dlg = self._tree_style_dialog
        if dlg is not None:
            try:
                if dlg.isVisible():
                    if anchor_win is not None and anchor_win.isVisible():
                        if anchor_win is self:
                            self._place_task_window(dlg)
                        else:
                            place_beside(anchor_win, dlg, gap=10, align_top=True)
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._tree_style_dialog = None
        from .dialogs.world_tree_style_dialog import WorldTreeStyleDialog
        dlg = WorldTreeStyleDialog(self, self._tree_cfg, on_changed=self._on_tree_config_changed)
        self._tree_style_dialog = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_tree_style_dialog(d))
        try:
            anchor_visible = anchor_win is not None and anchor_win.isVisible()
        except RuntimeError:
            anchor_visible = False
        if anchor_visible:
            if anchor_win is self:
                self._place_task_window(dlg)
            else:
                place_beside(anchor_win, dlg, gap=10, align_top=True)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _forget_tree_style_dialog(self, dlg) -> None:
        if self._tree_style_dialog is dlg:
            self._tree_style_dialog = None
        self.update()

    def _on_tree_config_changed(self, cfg: WorldTreeConfig) -> None:
        self._tree_cfg = self._tree_cfg_store.update(**cfg.to_dict()).copy()
        cdlg = self._core_dialog
        if cdlg is not None:
            try:
                cdlg.set_config(self._tree_cfg)
            except RuntimeError:
                self._core_dialog = None
        self.update()

    def _register_core_click(self, now: float | None = None) -> bool:
        """记录一次核心圆球点击；在时间窗内快速连续第 5 次点击时打开「世界树核心」独立窗口。"""
        now = time.monotonic() if now is None else float(now)
        # 点击反馈：露珠晶核扩散涟漪
        self._world_renderer.note_click("__core__")
        times = [t for t in self._core_click_times if 0.0 <= now - t <= _CORE_CLICK_WINDOW_S]
        if times and now - times[-1] > _CORE_CLICK_GAP_S:
            times = []
        times.append(now)
        if len(times) >= _CORE_CLICK_COUNT:
            self._core_click_times = []
            self._open_world_core()
            return True
        self._core_click_times = times
        return False

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # 不使用系统 Acrylic：原生模糊会在圆角外垫出深色矩形底（四角黑框），
        # 改由 QPainter 在圆角路径内自绘半透明底，圆角外保持真正透明。
        try:
            disable_acrylic(self)
        except Exception:
            pass
        if not self._timer.isActive():
            self._timer.start()
        if self._mode == MODE_WORLD_TREE and not self._anim_timer.isActive():
            self._anim_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self._anim_timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._grow_anim is not None:
            try:
                self._grow_anim.stop()
            except RuntimeError:
                pass
        self._timer.stop()
        self._anim_timer.stop()
        self._world_category = ""
        dlg = self._settings_dialog
        if dlg is not None:
            try:
                dlg.close()
            except Exception:
                pass
            self._settings_dialog = None
        mcdlg = self._mode_center_dialog
        if mcdlg is not None:
            try:
                mcdlg.close()
            except Exception:
                pass
            self._mode_center_dialog = None
        adlg = self._activity_dialog
        if adlg is not None:
            try:
                adlg.close()
            except Exception:
                pass
            self._activity_dialog = None
        sedlg = self._sedentary_dialog
        if sedlg is not None:
            try:
                sedlg.close()
            except Exception:
                pass
            self._sedentary_dialog = None
        self._close_showcase()
        bdlg = self._breathing_dialog
        if bdlg is not None:
            try:
                bdlg.close()
            except Exception:
                pass
            self._breathing_dialog = None
        hdlg = self._horror_dialog
        if hdlg is not None:
            try:
                hdlg.close()
            except Exception:
                pass
            self._horror_dialog = None
        humdlg = self._human_dialog
        if humdlg is not None:
            try:
                humdlg.close()
            except Exception:
                pass
            self._human_dialog = None
        cadlg = self._counter_attack_dialog
        if cadlg is not None:
            try:
                cadlg.close()
            except Exception:
                pass
            self._counter_attack_dialog = None
        jzdlg = self._jiao_zhu_dialog
        if jzdlg is not None:
            try:
                jzdlg.close()
            except Exception:
                pass
            self._jiao_zhu_dialog = None
        cdlg = self._core_dialog
        if cdlg is not None:
            try:
                cdlg.close()
            except Exception:
                pass
            self._core_dialog = None
        sdlg = self._tree_style_dialog
        if sdlg is not None:
            try:
                sdlg.close()
            except Exception:
                pass
            self._tree_style_dialog = None
        self._core_click_times = []
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # 滚动 / 网格布局命中
    # ------------------------------------------------------------------
    def _view_height(self) -> float:
        return max(40.0, self.height() - _VIEW_TOP - _VIEW_BOTTOM_PAD)

    def _max_scroll(self) -> float:
        return max(0.0, content_height() - self._view_height())

    def _clamp_scroll(self) -> None:
        self._scroll_y = max(0.0, min(self._max_scroll(), self._scroll_y))

    def _tile_rect(self, index: int) -> QRectF:
        top = _SIMPLE_ROWS.get(int(index), 0.0)
        y = _VIEW_TOP + top - self._scroll_y
        return QRectF(_MARGIN_X, y, _ROW_W, _ROW_H)

    # 兼容旧调用名（每项是一行无框清单项）
    def _row_rect(self, index: int) -> QRectF:
        return self._tile_rect(index)

    def _scrollbar_track(self) -> QRectF:
        return QRectF(_PANEL_W - 8.0, _VIEW_TOP + 2.0, _SCROLL_W, self._view_height() - 4.0)

    def _scrollbar_thumb(self) -> QRectF:
        track = self._scrollbar_track()
        ch = content_height()
        if ch <= 0:
            return track
        vh = self._view_height()
        th = max(36.0, track.height() * (vh / ch))
        max_s = self._max_scroll()
        frac = (self._scroll_y / max_s) if max_s > 0 else 0.0
        ty = track.y() + (track.height() - th) * frac
        return QRectF(track.x(), ty, track.width(), th)

    def _tile_at(self, pos: QPointF) -> int:
        if pos.y() < _VIEW_TOP or pos.y() > self.height() - _VIEW_BOTTOM_PAD:
            return -1
        if pos.x() < _MARGIN_X - 4.0 or pos.x() > _MARGIN_X + _ROW_W + 4.0:
            return -1
        cy = pos.y() - _VIEW_TOP + self._scroll_y
        for idx, top in _SIMPLE_ROWS.items():
            if top <= cy <= top + _ROW_H:
                return idx
        return -1

    def _row_at(self, pos: QPointF) -> int:
        return self._tile_at(pos)

    def _overlay_row_at(self, pos: QPointF, cat) -> int:
        """浮层功能行命中；整合模块的浮层在主行下方还有明细区，整块内容区都对应主行。"""
        ri = overlay_row_at(pos, len(cat.fids))
        if ri >= 0:
            return ri
        if (len(cat.fids) == 1 and bundle_members(cat.fids[0])
                and OVERLAY_RECT.contains(pos) and pos.y() >= OVERLAY_ROW_Y0):
            return 0
        return -1

    def _hit_key(self, pos: QPointF) -> str:
        # 切换按钮不参与悬停：放上去不产生任何视觉/状态效果，只有点击才切换模式
        if self._mode_rect().contains(pos):
            return ""
        if pos.x() >= self.width() - _CLOSE_W and pos.y() <= _CLOSE_H:
            return "close"
        if self._mode == MODE_WORLD_TREE:
            if self._world_settings_rect().contains(pos):
                return "wt_style"
            if self._world_category:
                if OVERLAY_BACK_RECT.contains(pos):
                    return "wt_back"
                cat = WORLD_CATEGORIES_BY_KEY.get(self._world_category)
                if cat is not None:
                    ri = self._overlay_row_at(pos, cat)
                    if ri >= 0:
                        return f"wt_row:{ri}"
                if OVERLAY_RECT.contains(pos):
                    return ""
                if pos.y() < _HEADER_H and pos.x() < self._mode_rect().x():
                    return "header"
                return "wt_backdrop"
            if pos.y() < _HEADER_H:
                return "header" if pos.x() < self._mode_rect().x() else ""
            key = node_at(pos)
            if key:
                return f"wt_node:{key}"
            return ""
        if pos.y() < _HEADER_H:
            return "header" if pos.x() < self._mode_rect().x() else ""
        if self._max_scroll() > 1.0 and self._scrollbar_track().adjusted(-4, 0, 4, 0).contains(pos):
            return "scroll"
        idx = self._tile_at(pos)
        if idx >= 0:
            return f"tile:{idx}"
        return ""

    # ------------------------------------------------------------------
    # 绘制
    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()
        world = self._mode == MODE_WORLD_TREE
        revealing = self._grow < 0.999
        ge = hud_ease(self._grow) if revealing else 1.0
        surface_rect = QRectF(0.0, 0.0, float(w), float(h))
        path = aux_surface_path(surface_rect, current_config())
        if revealing:
            # 进场：200ms 淡入 + 6px 上移，扫描线在外层单独绘制（不随内容位移）
            p.save()
            p.translate(0.0, SHIFT_Y * (1.0 - ge))
            p.setOpacity(max(0.15, ge))
        # 统一辅助窗口表面：直接复用设置页/功能窗同一套 aux_appearance 底色、圆角、阴影与边框
        paint_cyber_frame(p, w, h)
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        if world:
            # 世界树场景（裁切到面板圆角内，顶栏以下绘制）
            # 关键：始终按完整设计尺寸（520×600）绘制并复用同一张静态底图。
            # 向下展开动画期间窗口高度每帧都在变化，如果按当前高度传参会导致每帧都缓存未命中、
            # 重复绘制整棵高成本世界树静态底图；改为固定完整尺寸后，展开/关闭重开都只需裁切显示缓存。
            p.save()
            p.setClipRect(QRectF(1.0, _HEADER_H, w - 2.0, max(0.0, h - _HEADER_H - 1.0)), Qt.IntersectClip)
            hover_cat = self._hover_key[8:] if self._hover_key.startswith("wt_node:") else ""
            self._world_renderer.paint_scene(
                p, _PANEL_W, _PANEL_H, time_s=time.monotonic(), hover_category=hover_cat,
                active_category=self._world_category, dpr=self.devicePixelRatioF(),
                config=self._tree_cfg, pointer_x=self._wt_pointer.x(),
                pointer_y=self._wt_pointer.y(),
                active_categories=self._active_world_categories(),
            )
            cat = WORLD_CATEGORIES_BY_KEY.get(self._world_category)
            if cat is not None:
                self._world_renderer.paint_overlay(
                    p, w, h, cat, hover_key=self._hover_key,
                    is_enabled=self._feature_enabled, value_for=self._value_for,
                )
            p.restore()
        self._paint_header(p, w, h, world=world)

        if not world:
            p.save()
            p.setClipRect(QRectF(0, _VIEW_TOP, w, self._view_height()))
            t = time.monotonic()
            self._paint_simple_headers(p, t)
            for idx in range(len(SIMPLE_FEATURES)):
                self._paint_tile(p, idx)
            p.restore()
            self._paint_scrollbar(p)
        p.restore()

        if revealing:
            p.restore()
            # 水平扫描线：自顶栏下方扫到面板底部，青→白→粉，中段最亮两端淡出
            y = _VIEW_TOP + max(0.0, (h - _VIEW_TOP - 10.0)) * ge
            fade = max(0.0, math.sin(math.pi * max(0.0, min(1.0, self._grow))))
            p.save()
            p.setClipPath(path)
            p.setPen(Qt.NoPen)
            lg = QLinearGradient(12.0, 0.0, w - 12.0, 0.0)
            lg.setColorAt(0.0, QColor(56, 232, 255, 0))
            lg.setColorAt(0.28, QColor(56, 232, 255, int(120 * fade)))
            lg.setColorAt(0.5, QColor(255, 255, 255, int(170 * fade)))
            lg.setColorAt(0.72, QColor(244, 114, 182, int(120 * fade)))
            lg.setColorAt(1.0, QColor(244, 114, 182, 0))
            p.setBrush(QBrush(lg))
            p.drawRect(QRectF(12.0, y, w - 24.0, 1.4))
            halo = QLinearGradient(12.0, 0.0, w - 12.0, 0.0)
            halo.setColorAt(0.0, QColor(56, 232, 255, 0))
            halo.setColorAt(0.5, QColor(150, 236, 255, int(34 * fade)))
            halo.setColorAt(1.0, QColor(244, 114, 182, 0))
            p.setBrush(QBrush(halo))
            p.drawRect(QRectF(60.0, y - 2.2, w - 120.0, 5.6))
            p.restore()
        p.end()

    def _paint_header(self, p: QPainter, w: int, h: int, *, world: bool) -> None:
        # 顶栏不再垫厚重深色底：世界树模式下直接沿用通透毛玻璃，视觉重心完全交给世界树
        if not world:
            draw_text(p, QRectF(16, 8, 220, 26), "监测面板", 14.5,
                      rgb(224, 238, 255, 240), bold=True, families=_FAM,
                      align=Qt.AlignVCenter | Qt.AlignLeft)
            sub = f"MONITOR // {len(LISTED_FEATURES)} FEATURES · {self._mode_label()}"
            draw_text(p, QRectF(112, 15, 300, 16), sub, 9.0,
                      rgb(140, 164, 198, 214), families=_FAM)
        else:
            # 世界树模式：左上角只保留极简线性的「树样式」入口（不显示「监测面板」标题）
            self._paint_world_style_button(p)
        # 发丝级分隔线，两端渐隐
        sep = QLinearGradient(16.0, 0.0, w - 16.0, 0.0)
        sep.setColorAt(0.0, QColor(255, 255, 255, 0))
        sep.setColorAt(0.22, QColor(255, 255, 255, 26))
        sep.setColorAt(0.78, QColor(255, 255, 255, 26))
        sep.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(QPen(QBrush(sep), 0.8))
        p.drawLine(QPointF(16.0, _HEADER_H - 1.0), QPointF(w - 16.0, _HEADER_H - 1.0))
        self._paint_mode_button(p, world=world)
        # 与调律设置页/主界面一致的四段式空心关闭 ×（仅悬停时有一层极淡的白色雾圈）
        paint_holo_close_x(p, w - 20.0, 20.0, hot=self._hover_key == "close", scale=1.0)

    def _paint_world_style_button(self, p: QPainter) -> None:
        """世界树左上角「树样式」入口：去掉厚重底框，常态只留极细线性齿轮 + 小号浅色文字。"""
        r = self._world_settings_rect()
        hot = self._hover_key == "wt_style"
        p.save()
        if hot:
            # 悬停只浮现一层极淡的白色雾胶囊
            hp = QPainterPath()
            hp.addRoundedRect(r, 11.0, 11.0)
            p.fillPath(hp, QColor(255, 255, 255, 16))
            p.setPen(QPen(QColor(255, 255, 255, 26), 0.8))
            p.setBrush(Qt.NoBrush)
            p.drawPath(hp)
        # 极细线性齿轮图标
        gx, gy = r.left() + 9.0, r.center().y()
        pen = QPen(QColor(214, 232, 250, 228 if hot else 198), 1.0)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(gx, gy), 2.7, 2.7)
        for k in range(8):
            ang = k * math.pi / 4.0 + math.pi / 8.0
            ca, sa = math.cos(ang), math.sin(ang)
            p.drawLine(QPointF(gx + ca * 3.4, gy + sa * 3.4),
                       QPointF(gx + ca * 5.0, gy + sa * 5.0))
        # 小号浅色文字
        draw_text(p, QRectF(r.left() + 19.0, r.top(), r.width() - 20.0, r.height()), "树样式",
                  8.8, QColor(216, 232, 250, 216 if hot else 196), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter)
        p.restore()

    def _paint_mode_button(self, p: QPainter, *, world: bool) -> None:
        """关闭按钮左侧的切换键：去掉厚重底框，只留细线性上下箭头，只有点击才切换模式。"""
        r = self._mode_rect()
        cx, cy = r.center().x(), r.center().y()
        p.save()
        pen = QPen(QColor(212, 230, 248, 200 if world else 188), 1.25)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        ay1, ay2 = cy - 4.4, cy + 4.4
        # 上：左箭头 ←
        p.drawLine(QPointF(cx - 4.8, ay1), QPointF(cx + 4.4, ay1))
        p.drawLine(QPointF(cx - 4.8, ay1), QPointF(cx - 1.8, ay1 - 2.8))
        p.drawLine(QPointF(cx - 4.8, ay1), QPointF(cx - 1.8, ay1 + 2.8))
        # 下：右箭头 →
        p.drawLine(QPointF(cx - 4.4, ay2), QPointF(cx + 4.8, ay2))
        p.drawLine(QPointF(cx + 4.8, ay2), QPointF(cx + 1.8, ay2 - 2.8))
        p.drawLine(QPointF(cx + 4.8, ay2), QPointF(cx + 1.8, ay2 + 2.8))
        p.restore()

    def _paint_tile(self, p: QPainter, idx: int) -> None:
        spec = SIMPLE_FEATURES[idx]
        r = self._tile_rect(idx)
        if r.bottom() < _VIEW_TOP or r.y() > self.height():
            return
        unavailable = spec.status == "暂未实现"
        enabled = self._feature_enabled(spec.fid) and not unavailable
        hot = self._hover_key == f"tile:{idx}"
        selected = (self._settings_dialog is not None and self._settings_dialog.isVisible()
                    and getattr(self._settings_dialog, "spec", None) is not None
                    and self._settings_dialog.spec.fid == spec.fid)
        if not selected and self._showcase_dialog is not None:
            try:
                selected = bool(self._showcase_dialog.isVisible()
                                and self._showcase_dialog.shows_fid(spec.fid))
            except RuntimeError:
                self._showcase_dialog = None
        if not selected and spec.fid == 12 and self._mode_center_dialog is not None:
            try:
                selected = bool(self._mode_center_dialog.isVisible())
            except RuntimeError:
                self._mode_center_dialog = None
        if not selected and spec.fid == 36 and self._activity_dialog is not None:
            try:
                selected = bool(self._activity_dialog.isVisible())
            except RuntimeError:
                self._activity_dialog = None
        if not selected and spec.fid == 32 and self._sedentary_dialog is not None:
            try:
                selected = bool(self._sedentary_dialog.isVisible())
            except RuntimeError:
                self._sedentary_dialog = None
        if not selected and spec.fid == 33 and self._breathing_dialog is not None:
            try:
                selected = bool(self._breathing_dialog.isVisible())
            except RuntimeError:
                self._breathing_dialog = None
        if not selected and spec.fid == 37 and self._human_dialog is not None:
            try:
                selected = bool(self._human_dialog.isVisible())
            except RuntimeError:
                self._human_dialog = None
        if not selected and spec.fid == 35 and self._counter_attack_dialog is not None:
            try:
                selected = bool(self._counter_attack_dialog.isVisible())
            except RuntimeError:
                self._counter_attack_dialog = None
        if not selected and spec.fid == 38 and self._jiao_zhu_dialog is not None:
            try:
                selected = bool(self._jiao_zhu_dialog.isVisible())
            except RuntimeError:
                self._jiao_zhu_dialog = None

        # 无框全息清单：不画卡片底/独立边框，选中仅柔和青粉光晕，悬停仅极淡白雾
        if selected:
            path = QPainterPath()
            path.addRoundedRect(r.adjusted(1.0, 1.0, -1.0, -1.0), 9.0, 9.0)
            p.save()
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(rgb(56, 232, 255, 22), 4.5))
            p.drawPath(path)
            sg = QLinearGradient(r.topLeft(), r.topRight())
            sg.setColorAt(0.0, rgb(56, 232, 255, 20))
            sg.setColorAt(0.55, rgb(120, 190, 255, 9))
            sg.setColorAt(1.0, rgb(244, 114, 182, 16))
            p.setPen(Qt.NoPen)
            p.fillPath(path, sg)
            p.setPen(QPen(rgb(120, 226, 255, 46), 0.8))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            p.restore()
        elif hot:
            path = QPainterPath()
            path.addRoundedRect(r.adjusted(1.0, 1.0, -1.0, -1.0), 9.0, 9.0)
            p.save()
            p.setPen(QPen(QColor(255, 255, 255, 18), 0.8))
            p.setBrush(QColor(255, 255, 255, 10))
            p.drawPath(path)
            p.restore()

        # 行底极淡发丝分割线（左右渐隐，无边框）
        if idx < len(SIMPLE_FEATURES) - 1 and not selected:
            dg = QLinearGradient(r.x() + 26.0, 0.0, r.right() - 12.0, 0.0)
            dg.setColorAt(0.0, QColor(255, 255, 255, 0))
            dg.setColorAt(0.12, QColor(255, 255, 255, 18))
            dg.setColorAt(0.88, QColor(255, 255, 255, 12))
            dg.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.save()
            p.setPen(QPen(QBrush(dg), 0.7))
            p.drawLine(QPointF(r.x() + 26.0, r.bottom() - 0.5), QPointF(r.right() - 12.0, r.bottom() - 0.5))
            p.restore()

        # 左侧状态脉冲点：激活=青蓝核心 + 青粉呼吸光晕；未激活/待机=灰蓝小点
        pulse = 0.5 + 0.5 * math.sin(time.monotonic() * 2.3 + idx * 0.64)
        dot = QPointF(r.x() + 13.0, r.center().y())
        p.save()
        p.setPen(Qt.NoPen)
        if enabled and not selected and not hot:
            p.setBrush(rgb(56, 232, 255, int(20 + 16 * (1.0 - pulse))))
            p.drawEllipse(dot, 5.6 + 1.3 * pulse, 5.6 + 1.3 * pulse)
            p.setBrush(rgb(244, 114, 182, int(14 + 10 * pulse)))
            p.drawEllipse(dot, 3.6, 3.6)
        elif enabled:
            p.setBrush(rgb(56, 232, 255, 44))
            p.drawEllipse(dot, 6.2, 6.2)
        p.setBrush(rgb(120, 240, 255, 244) if enabled else rgb(104, 124, 152, 196))
        p.drawEllipse(dot, 2.5 if enabled else 2.0, 2.5 if enabled else 2.0)
        p.restore()

        # 标题 + 说明（两行紧凑排布，右侧留给实时值）
        arm_w = 176.0
        arrow_w = 22.0
        text_x = r.x() + 25.0
        text_w = r.width() - 25.0 - arm_w - arrow_w
        title_color = rgb(240, 249, 255, 248) if enabled else rgb(206, 222, 242, 236)
        title_px = min(11.2, _fit_title_px(spec.title, text_w))
        title_rect = QRectF(text_x, r.y() + 4.0, text_w, 18.0)
        # 文字深色微阴影，避免压在微光/粒子上发糊
        draw_text(p, title_rect.translated(0.0, 1.2), spec.title, title_px, QColor(0, 0, 0, 150),
                  bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        draw_text(p, title_rect, spec.title, title_px, title_color,
                  bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        sub_rect = QRectF(text_x, r.y() + 21.0, text_w, 15.0)
        sub_color = rgb(142, 172, 204, 226) if enabled else rgb(122, 142, 168, 210)
        draw_text(p, sub_rect, _simple_summary(spec), 8.7, sub_color,
                  families=_FAM, elide=True, align=Qt.AlignLeft | Qt.AlignVCenter)

        # 右侧实时值（右对齐，激活浅青 / 待机灰蓝）
        val_color = rgb(164, 242, 255, 244) if enabled else rgb(148, 170, 198, 228)
        if self._snap is not None and spec.fid == 5:
            val_color = _ZONE_COLORS.get(self._snap.zone_color, val_color)
        val_rect = QRectF(r.right() - arrow_w - arm_w, r.y() + 6.0, arm_w - 8.0, r.height() - 12.0)
        val_px = 9.6
        draw_text(p, val_rect.translated(0.0, 1.0), self._value_for(spec.fid), val_px, QColor(0, 0, 0, 140),
                  bold=True, families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter, elide=True)
        draw_text(p, val_rect, self._value_for(spec.fid), val_px, val_color,
                  bold=True, families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter, elide=True)

        # 最右侧纤细箭头 ›（1.1px 线性）
        p.save()
        ac = (210 if selected else (176 if hot else 96))
        pen = QPen(QColor(190, 220, 246, ac), 1.1)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        cx, cy = r.right() - 12.5, r.center().y()
        p.drawLine(QPointF(cx - 2.6, cy - 3.8), QPointF(cx + 1.0, cy))
        p.drawLine(QPointF(cx + 1.0, cy), QPointF(cx - 2.6, cy + 3.8))
        p.restore()

    def _paint_simple_headers(self, p: QPainter, t: float) -> None:
        """无框分组头：小渐变竖线 + 橙灰小标题 + 右侧渐隐细线。"""
        for title, top in _SIMPLE_HEADERS:
            y = _VIEW_TOP + top - self._scroll_y  # 与 _tile_rect 保持同一坐标系（视口坐标）
            bar = QRectF(_MARGIN_X + 4.0, y + 7.5, 2.0, 10.5)
            bg = QLinearGradient(bar.left(), bar.top(), bar.left(), bar.bottom())
            bg.setColorAt(0.0, rgb(56, 232, 255, 210))
            bg.setColorAt(1.0, rgb(244, 114, 182, 190))
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(bg))
            p.drawRoundedRect(bar, 1.0, 1.0)
            p.restore()
            draw_text(p, QRectF(_MARGIN_X + 12.0, y + 4.0, 120.0, 17.0), title, 9.5,
                      rgb(174, 188, 208, 224), bold=True, families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter)
            # 右侧渐隐细线
            lx0 = _MARGIN_X + 104.0
            lx1 = _PANEL_W - _MARGIN_X - 2.0
            dg = QLinearGradient(lx0, 0.0, lx1, 0.0)
            dg.setColorAt(0.0, QColor(255, 255, 255, 0))
            dg.setColorAt(0.18, QColor(255, 255, 255, 22))
            dg.setColorAt(0.8, QColor(255, 255, 255, 12))
            dg.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.save()
            p.setPen(QPen(QBrush(dg), 0.7))
            p.drawLine(QPointF(lx0, y + 12.8), QPointF(lx1, y + 12.8))
            p.restore()

    def _paint_scrollbar(self, p: QPainter) -> None:
        if self._max_scroll() <= 1.0:
            return
        track = self._scrollbar_track()
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 12))
        p.drawRoundedRect(track, 1.0, 1.0)
        thumb = self._scrollbar_thumb()
        p.setPen(Qt.NoPen)
        # 2px 细线全息轨：青→粉，带极淡柔光
        grad = QLinearGradient(thumb.x(), thumb.y(), thumb.x(), thumb.bottom())
        grad.setColorAt(0.0, rgb(56, 232, 255, 170))
        grad.setColorAt(1.0, rgb(244, 114, 182, 150))
        p.setBrush(rgb(56, 232, 255, 26))
        p.drawRoundedRect(thumb.adjusted(-1.6, 0.0, 1.6, 0.0), 2.0, 2.0)
        p.setBrush(QBrush(grad))
        p.drawRoundedRect(thumb, 1.0, 1.0)
        p.restore()

    # ------------------------------------------------------------------
    # 鼠标 / 滚轮 / 键盘
    # ------------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        pos = event.position()
        if self._mode_rect().contains(pos):
            self._toggle_mode()
            return
        if pos.x() >= self.width() - _CLOSE_W and pos.y() <= _CLOSE_H:
            self.close()
            return
        if self._mode == MODE_WORLD_TREE:
            if self._world_settings_rect().contains(pos):
                self._open_tree_style_dialog()
                return
            if self._world_category:
                if OVERLAY_BACK_RECT.contains(pos):
                    self._close_world_category()
                    return
                cat = WORLD_CATEGORIES_BY_KEY.get(self._world_category)
                if cat is not None:
                    ri = self._overlay_row_at(pos, cat)
                    if ri >= 0:
                        fid = cat.fids[ri]
                        self._world_category = ""
                        # 进入功能后浮层收起，枝头花苞在树景里绽放一次
                        self._world_renderer.note_click(cat.key)
                        self.update()
                        self._open_feature(fid)
                        return
                if OVERLAY_RECT.contains(pos):
                    return
                if pos.y() < _HEADER_H and pos.x() < self._mode_rect().x():
                    self._dragging = True
                    self._offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                    return
                self._close_world_category()
                return
            key = node_at(pos)
            if key:
                self._open_world_category(key)
                return
            if core_at(pos):
                self._register_core_click()
                return
            if pos.y() < _HEADER_H and pos.x() < self._mode_rect().x():
                self._dragging = True
                self._offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            return
        if self._scrollbar_thumb().adjusted(-4, 0, 4, 0).contains(pos):
            self._scroll_drag = True
            self._scroll_drag_offset = pos.y() - self._scrollbar_thumb().y()
            return
        if self._scrollbar_track().adjusted(-5, 0, 5, 0).contains(pos):
            self._scroll_to_thumb_center(pos.y())
            self._scroll_drag = True
            self._scroll_drag_offset = self._scrollbar_thumb().height() / 2.0
            return
        idx = self._tile_at(pos)
        if idx >= 0:
            # 整块卡片就是入口：点击直接进入对应模块（不再有单独的「设置」按钮）
            self._open_feature(SIMPLE_FEATURES[idx].fid)
            return
        if pos.y() < _HEADER_H:
            self._dragging = True
            self._offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def _scroll_to_thumb_center(self, mouse_y: float) -> None:
        track = self._scrollbar_track()
        thumb = self._scrollbar_thumb()
        avail = track.height() - thumb.height()
        if avail <= 0:
            return
        top = max(track.y(), min(mouse_y - thumb.height() / 2.0, track.y() + avail))
        frac = (top - track.y()) / avail
        self._scroll_y = frac * self._max_scroll()
        self._clamp_scroll()
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging:
            self.move(event.globalPosition().toPoint() - self._offset)
            return
        if self._scroll_drag:
            track = self._scrollbar_track()
            thumb = self._scrollbar_thumb()
            avail = track.height() - thumb.height()
            if avail > 0:
                top = max(track.y(), min(event.position().y() - self._scroll_drag_offset, track.y() + avail))
                self._scroll_y = (top - track.y()) / avail * self._max_scroll()
                self._clamp_scroll()
                self.update()
            return
        if self._mode == MODE_WORLD_TREE:
            nx = max(-1.0, min(1.0, (event.position().x() - _PANEL_W / 2.0) / (_PANEL_W / 2.0)))
            ny = max(-1.0, min(1.0, (event.position().y() - _PANEL_H / 2.0) / (_PANEL_H / 2.0)))
            if abs(nx - self._wt_pointer.x()) > 0.012 or abs(ny - self._wt_pointer.y()) > 0.012:
                self._wt_pointer = QPointF(nx, ny)
                self.update()
        key = self._hit_key(event.position())
        if key != self._hover_key:
            self._hover_key = key
            self.update()
        if (key in ("close", "wt_back", "wt_style") or key.startswith("tile:")
                or key.startswith("wt_node:") or key.startswith("wt_row:")):
            self.setCursor(Qt.PointingHandCursor)
        elif key == "header":
            self.setCursor(Qt.SizeAllCursor)
        elif key == "scroll":
            self.setCursor(Qt.SizeVerCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._dragging = False
        self._scroll_drag = False

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover_key:
            self._hover_key = ""
            self.update()
        if self._wt_pointer.x() != 0.0 or self._wt_pointer.y() != 0.0:
            self._wt_pointer = QPointF(0.0, 0.0)
            self.update()
        super().leaveEvent(event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self._mode == MODE_WORLD_TREE:
            event.accept()
            return
        delta = event.angleDelta().y()
        if delta == 0:
            delta = event.pixelDelta().y() * 4
        steps = delta / 120.0
        self._scroll_y -= steps * _TILE_STEP * 1.4
        self._clamp_scroll()
        self.update()
        event.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key == Qt.Key_Escape:
            if self._mode == MODE_WORLD_TREE and self._world_category:
                self._close_world_category()
                return
            self.close()
            return
        if self._mode == MODE_WORLD_TREE:
            if key in (Qt.Key_Left, Qt.Key_Right):
                self._toggle_mode()
                return
            super().keyPressEvent(event)
            return
        page = max(_TILE_STEP, self._view_height() - _TILE_STEP)
        if key in (Qt.Key_Down, Qt.Key_Up):
            self._scroll_y += (_TILE_STEP if key == Qt.Key_Down else -_TILE_STEP)
        elif key in (Qt.Key_PageDown, Qt.Key_PageUp):
            self._scroll_y += (page if key == Qt.Key_PageDown else -page)
        elif key == Qt.Key_Home:
            self._scroll_y = 0.0
        elif key == Qt.Key_End:
            self._scroll_y = self._max_scroll()
        else:
            super().keyPressEvent(event)
            return
        self._clamp_scroll()
        self.update()