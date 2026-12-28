"""设置弹窗（620×860）：按 C# V17 全息自绘面板复刻的无边框窗口。

外观结构（对应 `Widget.cs` DrawFrame / DrawHoloTitle / DrawContent）：
  标题「调律」+ HOLO // TUNING → 幻域投影 → 灵魂同步率 → 霓虹光谱 → 神经链路 → 全息视界 → 提线木偶
  底部固定：恢复默认 / 取消 / 保存并应用（预览按钮位于全息视界「一键启用」左侧）；内容区可滚轮滚动，分区可折叠。
交互接口与旧版保持兼容（_set_fontstyle / _set_heart / pick_color / _save 等）。
"""

from __future__ import annotations

import copy
import re
import shutil
import time
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication, QLineEdit, QMessageBox, QPushButton

from ... import paths
from ...audio.zone_music import resolve_music_file
from ...compute.zones import ZONE_COLORS, ZONE_PRESETS
from ...config.settings import (
    BgCfg,
    FRAME_STYLE_COUNT,
    FRAME_STYLE_NAMES,
)
from ...config.aux_appearance import AuxAppearanceConfig, STYLE_LABELS, STYLE_ORDER
from ..aux_theme import aux_surface_path, draw_aux_surface, manager_for_path
from ...config.digit_fx import (
    DIGIT_FX_COUNT,
    DIGIT_FX_PARAMS,
    DIGIT_FX_PARAM_BY_ATTR,
    clamp_digit_fx_value,
    digit_fx_desc,
    digit_fx_name,
    fmt_digit_fx_value,
)
from ..painters.background import paint_page_outer_frame, render_background, render_frame_style_preview
from ..painters.digit_effects import paint_digits_preview
from ..painters.decor import DECOR_NAMES
from ..painters.heart import HEART_PRESETS, preset_label
from ..painters.scene_preview import StatePreviewCache
from ..painters.primitives import brighten, chamfer_path, inflate, lin_grad, rgb, rounded_path
from ..painters.acrylic import disable_acrylic
from ..painters.base_pattern import BASE_PATTERN_COUNT, base_pattern_name, paint_base_pattern
from ..painters.soundwave import SOUNDWAVE_COUNT, paint_soundwave, soundwave_name
from ..painters.header import resolve_device_display_name
from ..theme import color as qcolor, to_argb
from .base import GlassDialog
from .hud_paint import (
    CW, CH, draw_assembly_reveal, draw_chamfer_glass, draw_chip, draw_close_button,
    draw_decor_card, draw_fold_button, draw_heart_card, draw_holo_button, draw_holo_frame,
    draw_holo_title, draw_logic_icon, draw_section_title, draw_style_card, draw_frame_style_card,
    draw_swatch,
    draw_tier_all_button, draw_tier_card, draw_tier_music_button, draw_tier_switch,
    draw_toggle_row, draw_wave_card, draw_zone_dropdown, draw_zone_music_row, draw_zone_music_view,
    draw_diy_header, draw_diy_music_drop, draw_diy_row,
    diy_bpm_rect, diy_music_drop_geometry, diy_music_rect, diy_row_rect,
    font_style_families, font_style_name, section_title_size, zone_drop_geometry,
    zone_drop_loop_hit_rect, zone_drop_view_rect, zone_pill_rect,
    draw_text_hud as draw_text, draw_soft_card, paint_hud_shell, paint_scanline,
)

_BODY_TOP = 52.0
_BODY_BOTTOM = 794.0
_RDEF = QRectF(30, 804, 104, 34)
_RGLOBAL = QRectF(310, 804, 100, 34)
_RCANCEL = QRectF(420, 804, 78, 34)
_ROK = QRectF(504, 804, 86, 34)
_RCLOSE = QRectF(CW - 58, 17, 28, 28)
_RGEAR = QRectF(CW - 94, 17, 28, 28)
_SWATCH_ATTRS = {"c1": "起始色", "c2": "中间色", "c3": "结束色", "font1": "字体起始色", "font2": "字体结束色"}
# 数字特效样式卡：单行横向滑轨（下方滑动框可左右拖动查看/切换 8 种样式）
_FX_CARD_W = 176.0
_FX_CARD_H = 60.0
_FX_CARD_STEP = 188.0
_FX_VIEW_X = 30.0
_FX_VIEW_W = 560.0
_FX_TRACK_H = 8.0
_FX_SCROLL_MAX = max(0.0, DIGIT_FX_COUNT * _FX_CARD_STEP - (_FX_CARD_STEP - _FX_CARD_W) - _FX_VIEW_W)
DOT_COLOR_PRESETS: tuple[tuple[str, str], ...] = (
    ("FF35D07F", "绿"), ("FF38E8FF", "青"), ("FF5B8CFF", "蓝"),
    ("FFA878F8", "紫"), ("FFF472B6", "粉"), ("FFFFB02E", "橙"),
)


def _tier_preview_rect(ay: float) -> QRectF:
    """全息视界「预览」按钮：位于「一键启用 / 一键禁用」左侧，同高的小胶囊。"""
    return QRectF(392.0, ay, 78.0, 22.0)


class _CompatButton:
    """兼容旧测试 / 调用方的小对象：只有 click()/text()/setText()，由面板命中逻辑真正执行。"""

    def __init__(self, click=None, text=None):
        self._click = click
        self._text = text if text is not None else ""

    def click(self):
        if self._click:
            self._click()

    def text(self) -> str:
        return str(self._text() if callable(self._text) else self._text)

    def setText(self, t: str) -> None:  # noqa: N802
        self._text = t


class _CompatEnabled:
    def __init__(self, fn):
        self._fn = fn

    def isEnabled(self) -> bool:  # noqa: N802
        return bool(self._fn())


class SettingsDialog(GlassDialog):
    def __init__(self, parent, cfg: BgCfg, window, cfg_path) -> None:
        super().__init__(parent, "设置")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(CW), int(CH))
        self.setStyleSheet("")
        self.cfg = cfg.clone()
        # 打开时的基线快照：保存时用于与磁盘做字段级三方合并（磁盘被别人改过的字段不被旧草稿覆盖）
        self._base_cfg = cfg.clone()
        self.window = window
        self._cfg_path = cfg_path
        # 辅助窗口统一外观：独立 aux_appearance.json，绝不写入 background.ini，也不调用主窗口 apply_config
        aux_path = (Path(cfg_path).with_name("aux_appearance.json")
                    if cfg_path is not None else paths.aux_appearance_file())
        self._aux_path = aux_path
        self._aux_mgr = manager_for_path(aux_path)
        self._aux_mgr.begin_preview()
        self._aux_cfg = self._aux_mgr.config
        self._aux_drag: str | None = None
        self._completed = False
        self._previewing = False
        self._preview_zone = 2
        self._selected_tile = 2
        self._heart_page = 0
        self._scroll_y = 0.0
        _style0 = clamp_digit_fx_value("digit_fx_style", getattr(self.cfg, "digit_fx_style", 0))
        self._fx_scroll_x = max(0.0, min(_FX_SCROLL_MAX, _style0 * _FX_CARD_STEP - (_FX_VIEW_W - _FX_CARD_W) * 0.5))
        self._fx_hscroll_drag = False
        self._fx_hscroll_offset = 0.0
        self._folded = [False] * 10
        self._zone_drop_open = False
        self._view_zone = -1
        self._custom_edit_row = -1
        self._custom_edit_buf = ""
        self._custom_music_drop = -1
        self._hotkey_capture = False
        self._module_dialogs: dict[int, object] = {}
        self._music_dialog = None
        self._music_fallback_open = False
        self._child_hint_until = 0.0
        self._child_hint_text = ""
        self._hits: list[tuple[QRectF, str, object]] = []
        self._drag = False
        self._drag_off = QPoint()
        self._hover = None
        self._t0 = time.monotonic()
        self._preview_cache: dict[int, QPixmap] = {}
        self._frame_preview_cache: dict[int, QPixmap] = {}
        self._heart_pix: dict[str, QPixmap] = {}
        # 全息视界缩略图：真实主界面渲染缓存（配置变化自动按 key 重建，无常驻刷新定时器）
        self._tier_preview_cache = StatePreviewCache(root=getattr(window, "app_root", None),
                                                      device_name_provider=self._actual_device_name)
        self._content_pix: QPixmap | None = None
        self._content_dirty = True
        self._reveal = 1.0
        self._assemble_pix: QPixmap | None = None
        self._enter_target = QPoint(0, 0)
        self._enter_anim: QVariantAnimation | None = None
        # 声波律动预览：仅设置窗可见且该分区展开时刷新（~14fps，局部重绘，低占用）
        self._wave_timer = QTimer(self)
        self._wave_timer.setInterval(70)
        self._wave_timer.timeout.connect(self._tick_wave)
        self._bp_dragging = False
        self._fx_param_drag: str | None = None
        self._angle_drag: str | None = None
        self._bg_opacity_drag = False
        self._brightness_drag = False
        self._seen_actual_device = self._actual_device_name()
        # 设备名称直接编辑框（无独立设置窗，嵌在「设备名称」分区行内）
        self._dev_edit = QLineEdit(self)
        self._dev_edit.setObjectName("deviceNameEdit")
        self._dev_edit.setMaxLength(48)
        self._dev_edit.setPlaceholderText("留空则隐藏名称")
        self._dev_edit.setClearButtonEnabled(False)
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(12)
        f.setBold(True)
        self._dev_edit.setFont(f)
        self._dev_edit.setStyleSheet(
            "QLineEdit{background:rgba(10,16,30,70);color:#e8f4ff;border:1px solid rgba(120,220,255,44);"
            "border-radius:6px;padding:0 8px;selection-background-color:rgba(56,232,255,96);}"
            "QLineEdit:focus{border:1px solid rgba(120,232,255,150);background:rgba(10,16,30,96);}"
        )
        self._dev_edit.textEdited.connect(self._on_device_name_edited)
        self._dev_edit.returnPressed.connect(self._dev_edit.clearFocus)
        self._dev_edit.hide()
        self._build_compat()

        self.window.begin_preview(self.cfg)
        self.window.set_preview_zone(self._preview_zone)
        self._emit()

    # ------------------------------------------------------------------
    # 兼容引用
    # ------------------------------------------------------------------
    def _build_compat(self) -> None:
        self._preview_btn = _CompatButton(
            lambda: self._toggle_preview(), lambda: "停止预览" if self._previewing else "预览")
        self._color_buttons = {
            n: _CompatButton(lambda n=n: self._pick_color(n), lambda n=n: getattr(self.cfg, n))
            for n in _SWATCH_ATTRS
        }
        self._music_labels = {
            ("zone_music", i): _CompatButton(text=lambda i=i: Path(self.cfg.zone_music[i]).name or "自定义音乐")
            for i in range(5)
        }
        self._heart_label = _CompatButton(text=lambda: "当前：" + preset_label(self.cfg.heart))
        self._diy_rows = [_CompatEnabled(lambda: not any(self.cfg.zone_on)) for _ in range(5)]
        self._decor_buttons = []
        self._zone_buttons = []
        self._heart_buttons = {}
        self._image_label = None
        # 10 个分区折叠按钮（隐藏的真实 QPushButton，供无障碍/测试调用 .click()）
        self._section_buttons: list[QPushButton] = []
        for i in range(10):
            b = QPushButton(self)
            b.setObjectName("sectionHeader")
            b.setText("收起")
            b.setGeometry(0, 0, 1, 1)
            b.setVisible(False)
            b.clicked.connect(lambda _=False, i=i: self._toggle_fold(i))
            self._section_buttons.append(b)
        self.setMouseTracking(True)

    def _invalidate(self) -> None:
        self._content_dirty = True
        if getattr(self, "_assemble_pix", None) is not None:
            self._assemble_pix = None

    def _on_aux_theme_changed(self) -> None:
        self._invalidate()

    def _toggle_fold(self, i: int) -> None:
        self._folded[i] = not self._folded[i]
        if i == 4 and self._folded[i]:
            self._zone_drop_open = False
            self._custom_music_drop = -1
            if self._custom_edit_row >= 0:
                self._commit_custom_bpm_edit()
            if isinstance(self._hover, tuple) and (
                    str(self._hover[0]).startswith("zone_") or str(self._hover[0]).startswith("custom_")):
                self._hover = None
        b = self._section_buttons[i]
        b.setText("展开" if self._folded[i] else "收起")
        self._clamp_scroll()
        self._invalidate()
        self.update()

    def _clamp_scroll(self) -> None:
        self._scroll_y = max(0.0, min(self._scroll_y, max(0.0, self._content_bottom() - _BODY_BOTTOM + 8.0)))
        self._sync_dev_edit_geometry()

    # ------------------------------------------------------------------
    # 区间音乐下拉 / 查看当前音乐
    # ------------------------------------------------------------------
    def _zone_drop_hits(self) -> list[tuple[QRectF, str, object]]:
        if not self._zone_drop_open or self._folded[4]:
            return []
        _drop, rows = zone_drop_geometry(self._layout()["music_row"])
        hits: list[tuple[QRectF, str, object]] = []
        for i, row in enumerate(rows):
            hits.append((row, "zone_toggle", i))
            hits.append((zone_drop_view_rect(row), "zone_view", i))
            hits.append((zone_drop_loop_hit_rect(row), "zone_loop", i))
        return hits

    def _open_zone_drop(self) -> None:
        if self._folded[4]:
            return
        self._zone_drop_open = True
        drop, _rows = zone_drop_geometry(self._layout()["music_row"])
        # need 要按“视口坐标”计算：drop.bottom 是内容坐标，需扣掉当前滚动量
        need = drop.bottom() - self._scroll_y + 8.0 - _BODY_BOTTOM
        if need > 0.0:
            self._scroll_y += need
            self._clamp_scroll()
        self._hover = None
        self._invalidate()
        self.update()

    def _close_zone_drop(self) -> None:
        if not self._zone_drop_open:
            return
        self._zone_drop_open = False
        if isinstance(self._hover, tuple) and str(self._hover[0]).startswith("zone_"):
            self._hover = None
        self._invalidate()
        self.update()

    def _toggle_zone_drop(self) -> None:
        if self._zone_drop_open:
            self._close_zone_drop()
        else:
            self._open_zone_drop()

    # ------------------------------------------------------------------
    # 配置操作（兼容旧 API）
    # ------------------------------------------------------------------
    def _emit(self) -> None:
        # 任何一档默认档位开启时 DIY 立即锁定：提交未完成的 BPM 编辑并关闭音乐下拉
        if not self._custom_unlocked():
            if self._custom_edit_row >= 0:
                self._commit_custom_bpm_edit()
            if self._custom_music_drop >= 0:
                self._custom_music_drop = -1
        self.window.update_preview(self.cfg)
        if self._previewing:
            self.window.set_preview_zone(self._preview_zone)
            self.window.toggle_preview(True)
        self._invalidate()
        self.update()

    def _bg_pix_dirty(self) -> None:
        self._preview_cache.clear()

    def _rebuild(self) -> None:
        self._preview_cache.clear()
        self._heart_pix.clear()
        self._clamp_scroll()
        self._invalidate()
        self.update()

    def _set_fontstyle(self, idx: int) -> None:
        self.cfg.fontstyle = max(0, min(5, int(idx)))
        self._emit()

    def _set_heart(self, key: str) -> None:
        self.cfg.heart = key or ""
        self._emit()

    def _set_all_decor(self, on: bool) -> None:
        self.cfg.decor_on = [bool(on)] * 10
        self._emit()

    def _toggle_decor(self, idx: int, on: bool | None = None) -> None:
        """单个全息装饰模块切换（C# ToggleDecorOn）：总开关关闭时点卡片会自动打开并选中该模块；
        总开关开启时只翻转该模块；总开关不改变其他已选模块，也不做全开/全关。"""
        while len(self.cfg.decor_on) < 10:
            self.cfg.decor_on.append(False)
        idx = max(0, min(9, int(idx)))
        if on is None:
            if not self.cfg.decor:
                self.cfg.decor = True
                self.cfg.decor_on[idx] = True
            else:
                self.cfg.decor_on[idx] = not bool(self.cfg.decor_on[idx])
        else:
            if on and not self.cfg.decor:
                self.cfg.decor = True
            self.cfg.decor_on[idx] = bool(on)
        self._emit()

    def _zone_enabled(self, idx: int) -> bool:
        try:
            return bool(self.cfg.zone_on[idx])
        except (IndexError, TypeError):
            return True

    def _selected_zone_enabled(self) -> bool:
        return self._zone_enabled(max(0, min(4, int(self._preview_zone))))

    def _stop_preview_if_disabled(self) -> None:
        """关闭当前预览档位时同步退出预览（对应 C# OnZoneEnableChanged）。"""
        if self._previewing and not self._selected_zone_enabled():
            self._previewing = False
            try:
                self.window.toggle_preview(False)
            except Exception:
                pass

    def _set_zone_on(self, idx: int, on: bool) -> None:
        while len(self.cfg.zone_on) < 5:
            self.cfg.zone_on.append(True)
        self.cfg.zone_on[idx] = bool(on)
        self._stop_preview_if_disabled()
        self._emit()

    def _toggle_zone_loop(self, idx: int) -> None:
        while len(self.cfg.zone_loop) < 5:
            self.cfg.zone_loop.append(True)
        idx = max(0, min(4, int(idx)))
        self.cfg.zone_loop[idx] = not bool(self.cfg.zone_loop[idx])
        self._emit()

    def _set_custom_bpm(self, idx: int, bpm: int) -> None:
        self.cfg.custom_bpm[idx] = max(0, min(250, int(bpm)))
        self._emit()

    # ------------------------------------------------------------------
    # 全息视界 · DIY 五档（C# DrawCustomSection / 输入 / 选歌 / 匹配）
    # ------------------------------------------------------------------
    def _app_root(self) -> Path:
        root = getattr(self.window, "app_root", None)
        try:
            if root is not None:
                return Path(root)
        except Exception:
            pass
        return paths.find_app_root()

    def _data_dir(self) -> Path:
        return paths.data_dir(self._app_root())

    def _custom_unlocked(self) -> bool:
        """默认五档全部禁用时 DIY 才解锁（C# CustomUnlocked）。"""
        try:
            return not any(bool(x) for x in self.cfg.zone_on[:5])
        except (AttributeError, TypeError):
            return False

    @staticmethod
    def _safe_folder_name(name: str) -> str:
        bad = set('<>:"/\\|?*')
        s = "".join(ch for ch in str(name).strip() if ch not in bad and ord(ch) >= 32)
        return s.strip(" .")

    def _diy_folder_name(self, idx: int) -> str:
        from ...config.settings import DEFAULT_ZONE_NAMES
        default = DEFAULT_ZONE_NAMES[idx]
        try:
            nm = (self.cfg.zone_names[idx] or "").strip()
        except (IndexError, AttributeError):
            nm = ""
        if not nm or nm == default:
            return default + "DIY"
        safe = self._safe_folder_name(nm)
        if not safe:
            return default + "DIY"
        if safe in DEFAULT_ZONE_NAMES:
            return safe + "DIY"
        return safe

    def _available_music_files(self) -> list[str]:
        """递归枚举 用户数据\\音乐 下的音频文件，输出形如 音乐\\巡航\\xxx.mp3（C# AvailableMusicFiles）。"""
        base = self._data_dir() / "音乐"
        exts = {".mp3", ".wav", ".mp2", ".flac", ".m4a", ".ogg"}
        out: list[str] = []
        try:
            if base.is_dir():
                for pth in base.rglob("*"):
                    try:
                        if pth.is_file() and pth.suffix.lower() in exts:
                            inside = str(pth.relative_to(base)).replace("/", "\\")
                            out.append("音乐\\" + inside)
                    except OSError:
                        continue
        except OSError:
            pass
        out.sort(key=lambda s: s.lower())
        return out

    def _custom_music_drop_labels(self, files: list[str] | None = None) -> list[str]:
        files = self._available_music_files() if files is None else files
        return ["浏览本地文件…", *files]

    def _custom_drop_hits(self) -> list[tuple[QRectF, str, object]]:
        row = self._custom_music_drop
        if row < 0 or self._folded[4] or not self._custom_unlocked():
            return []
        y0 = self._layout()["diy_rows"]
        labels = self._custom_music_drop_labels()
        _drop, rects = diy_music_drop_geometry(y0, row, len(labels))
        return [(rr, "custom_music_pick", (row, mi)) for mi, rr in enumerate(rects)]

    def _begin_custom_bpm_edit(self, row: int) -> None:
        if not self._custom_unlocked():
            return
        row = max(0, min(4, int(row)))
        if self._custom_edit_row >= 0 and self._custom_edit_row != row:
            self._commit_custom_bpm_edit()
        self._custom_edit_row = row
        val = int(self.cfg.custom_bpm[row]) if row < len(self.cfg.custom_bpm) else 0
        self._custom_edit_buf = str(val) if val > 0 else ""
        self._invalidate()
        self.update()

    def _commit_custom_bpm_edit(self, *, silent: bool = False) -> None:
        row = self._custom_edit_row
        if row < 0:
            return
        buf = self._custom_edit_buf.strip()
        try:
            v = int(buf) if buf else 0
        except ValueError:
            v = 0
        v = max(0, min(250, v))
        while len(self.cfg.custom_bpm) < 5:
            self.cfg.custom_bpm.append(0)
        self.cfg.custom_bpm[row] = v
        self._custom_edit_row = -1
        self._custom_edit_buf = ""
        self._invalidate()
        if not silent:
            self.update()

    def _cancel_custom_bpm_edit(self) -> None:
        self._custom_edit_row = -1
        self._custom_edit_buf = ""
        self._invalidate()
        self.update()

    def _close_custom_music_drop(self) -> None:
        if self._custom_music_drop < 0:
            return
        self._custom_music_drop = -1
        if isinstance(self._hover, tuple) and self._hover[0] == "custom_music_pick":
            self._hover = None
        self._invalidate()
        self.update()

    def _toggle_custom_music_drop(self, row: int) -> None:
        if not self._custom_unlocked():
            return
        row = max(0, min(4, int(row)))
        if self._zone_drop_open:
            self._zone_drop_open = False
        if self._custom_music_drop == row:
            self._close_custom_music_drop()
            return
        self._custom_music_drop = row
        self._hover = None
        self._invalidate()
        self.update()

    def _pick_custom_music(self, row: int, mi: int) -> None:
        files = self._available_music_files()
        idx = max(0, min(4, int(row)))
        self._custom_music_drop = -1
        self._hover = None
        if int(mi) == 0:
            self._choose_custom_music_file(idx)
        else:
            fi = int(mi) - 1
            if 0 <= fi < len(files):
                while len(self.cfg.custom_music) < 5:
                    self.cfg.custom_music.append("")
                self.cfg.custom_music[idx] = files[fi]
        self._invalidate()
        self.update()

    def _choose_custom_music_file(self, row: int) -> None:
        data = self._data_dir()
        folder = self._diy_folder_name(row)
        diy_dir = data / "音乐" / folder
        try:
            diy_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        pth = self.pick_file(
            self, "选择自定义档位音乐", diy_dir,
            "音频文件（MP3 / WAV / MP2 / FLAC / M4A / OGG） (*.mp3 *.wav *.mp2 *.flac *.m4a *.ogg);;所有文件 (*.*)")
        if not pth:
            return
        while len(self.cfg.custom_music) < 5:
            self.cfg.custom_music.append("")
        try:
            base = data.resolve()
            full = Path(pth).resolve()
            try:
                rel = full.relative_to(base)
                self.cfg.custom_music[row] = str(rel).replace("/", "\\")
            except ValueError:
                dst = diy_dir / full.name
                try:
                    if dst.resolve() != full:
                        shutil.copyfile(full, dst)
                    self.cfg.custom_music[row] = f"音乐\\{folder}\\{full.name}"
                except OSError:
                    self.cfg.custom_music[row] = str(full)
        except OSError:
            self.cfg.custom_music[row] = str(pth)
        self._invalidate()
        self.update()

    def _select_preview_zone(self, idx: int) -> None:
        idx = max(0, min(4, int(idx)))
        if not self._zone_enabled(idx):
            return
        if self._previewing and idx != self._preview_zone:
            # 对应 C# SelectTile：预览中切换档位先停止预览
            self._previewing = False
            try:
                self.window.toggle_preview(False)
            except Exception:
                pass
        self._preview_zone = idx
        self._selected_tile = idx
        self.window.set_preview_zone(self._preview_zone)
        self._invalidate()
        self.update()

    def _pick_color(self, attr: str) -> None:
        old = getattr(self.cfg, attr)

        def on_preview(c: QColor) -> None:
            value = to_argb(c)
            setattr(self.cfg, attr, value)
            self._emit()

        new_value = self.pick_color(old, on_preview=on_preview)
        setattr(self.cfg, attr, new_value if new_value is not None else old)
        self._emit()

    # ------------------------------------------------------------------
    # 辅助窗口统一外观（第十折叠分区，独立配置 aux_appearance.json）
    # ------------------------------------------------------------------
    def _apply_aux_draft(self) -> None:
        self._aux_mgr.preview(self._aux_cfg)
        self._aux_cfg = self._aux_mgr.config
        self._invalidate()
        self.update()

    @staticmethod
    def _argb_to_hex6(value: str) -> str | None:
        try:
            s = str(value).strip().lstrip("#").upper()
            if len(s) >= 6:
                int(s[-6:], 16)
                return "#" + s[-6:]
        except (TypeError, ValueError):
            pass
        return None

    def _pick_aux_color(self, kind: str) -> None:
        kind = "border" if str(kind) == "border" else "bg"
        old_color = self._aux_cfg.bg_color if kind == "bg" else self._aux_cfg.border_color
        old_style = self._aux_cfg.style

        def on_preview(c: QColor) -> None:
            hx = f"#{c.red():02X}{c.green():02X}{c.blue():02X}"
            if kind == "bg":
                self._aux_cfg.bg_color = hx
                self._aux_cfg.style = "custom"
            else:
                self._aux_cfg.border_color = hx
            self._apply_aux_draft()

        raw_old = to_argb(qcolor(old_color))
        new_value = self.pick_color(
            raw_old, on_preview=on_preview,
            title="辅助窗口背景颜色" if kind == "bg" else "辅助窗口边框颜色",
        )
        if new_value is None:
            if kind == "bg":
                self._aux_cfg.bg_color = old_color
                self._aux_cfg.style = old_style
            else:
                self._aux_cfg.border_color = old_color
        else:
            hx = self._argb_to_hex6(new_value) or old_color
            if kind == "bg":
                self._aux_cfg.bg_color = hx
                self._aux_cfg.style = "custom"
            else:
                self._aux_cfg.border_color = hx
        self._apply_aux_draft()

    def _reset_aux_defaults(self) -> None:
        """只重置辅助窗口外观草稿，绝不调用主界面 _restore_defaults()。"""
        self._aux_cfg = AuxAppearanceConfig()
        self._apply_aux_draft()

    def _set_aux_slider_from_x(self, name: str, x: float) -> None:
        mapping = {
            "bg_opacity": ("bg_opacity", 50, 100),
            "border_opacity": ("border_opacity", 0, 100),
            "border_width": ("border_width", 1, 4),
            "radius": ("radius", 0, 24),
            "shadow_strength": ("shadow_strength", 0, 100),
            "shadow_blur": ("shadow_blur", 0, 40),
        }
        spec = mapping.get(str(name))
        if spec is None:
            return
        attr, lo, hi = spec
        frac = max(0.0, min(1.0, (float(x) - 30.0) / 560.0))
        val = int(round(float(lo) + frac * float(hi - lo)))
        if int(getattr(self._aux_cfg, attr)) == val:
            return
        setattr(self._aux_cfg, attr, val)
        self._apply_aux_draft()

    def _pick_background_image(self) -> None:
        path = self.pick_file(self, "选择背景图片", paths.data_dir(),
                              "图片 (*.png *.jpg *.jpeg *.bmp *.webp *.gif);;所有文件 (*.*)")
        if path:
            self.cfg.image = self.relative_to_data(path)
            self.cfg.mode = "image"
            self._emit()

    def _pick_music(self, list_attr: str, idx: int) -> None:
        arr = getattr(self.cfg, list_attr)
        start = paths.data_dir()
        if arr[idx]:
            p = paths.data_dir() / arr[idx]
            if p.parent.is_dir():
                start = p.parent
        path = self.pick_file(self, "选择区间音乐", start,
                              "音频 (*.mp3 *.wav *.flac *.ogg *.m4a *.wma);;所有文件 (*.*)")
        if path:
            arr[idx] = self.relative_to_data(path)
            self._emit()

    def _pick_heart_image(self) -> None:
        start = paths.data_dir() / "心脏"
        if not start.is_dir():
            start = paths.data_dir()
        path = self.pick_file(self, "选择心脏图片", start,
                              "图片 (*.png *.jpg *.jpeg *.bmp *.webp *.gif);;所有文件 (*.*)")
        if path:
            self._set_heart(self.relative_to_data(path))

    def _restore_defaults(self) -> None:
        self._custom_edit_row = -1
        self._custom_edit_buf = ""
        self._custom_music_drop = -1
        self.cfg.reset_visual_defaults()
        self._sync_dev_edit(force_text=True)
        self._rebuild()
        self._emit()

    def _toggle_preview(self) -> None:
        if not self._previewing and not self._selected_zone_enabled():
            return
        self._previewing = not self._previewing
        self.window.set_preview_zone(self._preview_zone)
        self.window.update_preview(self.cfg)
        self.window.toggle_preview(self._previewing)
        self.update()

    @staticmethod
    def _cfg_fields_equal(a: BgCfg, b: BgCfg) -> bool:
        try:
            return all(getattr(a, n) == getattr(b, n) for n in BgCfg.__dataclass_fields__)
        except Exception:
            return True

    @classmethod
    def _merge_with_disk(cls, base: BgCfg, draft: BgCfg, disk: BgCfg) -> BgCfg:
        """字段级三方合并：磁盘相对打开时基线有变化的字段保留磁盘值，其余取草稿值。"""
        merged = draft.clone()
        for name in BgCfg.__dataclass_fields__:
            try:
                base_v = getattr(base, name)
                draft_v = getattr(draft, name)
                disk_v = getattr(disk, name)
            except Exception:
                continue
            if disk_v != base_v and draft_v == base_v:
                setattr(merged, name, copy.deepcopy(disk_v))
        return merged

    def _save(self) -> bool:
        if self._custom_edit_row >= 0:
            self._commit_custom_bpm_edit(silent=True)
        self._custom_music_drop = -1
        try:
            # 保存前磁盘比对：设置窗打开期间若预设窗/模块预设改过同一文件，
            # 用字段级合并保留外部改动，避免旧草稿整份覆盖。
            # 仅当磁盘上已有配置文件时才做比对：首次保存（文件不存在，磁盘值只是
            # 默认值）不能拿默认值去覆盖用户草稿里的自定义档位/音乐。
            disk_before = BgCfg.load_or_recover(self._cfg_path)
            cfg_path = Path(self._cfg_path)
            had_disk = cfg_path.is_file() or (cfg_path.parent / f"{cfg_path.name}.bak").is_file()
            base = getattr(self, "_base_cfg", None)
            if had_disk and base is not None and not self._cfg_fields_equal(disk_before, base):
                self.cfg = self._merge_with_disk(base, self.cfg, disk_before)
            # 完整参数快照 + 原子写入：所有可调项都落盘，下次启动原样恢复
            self.cfg.save(self._cfg_path, full=True)
            disk_cfg = BgCfg.load_or_recover(self._cfg_path)
            self._base_cfg = disk_cfg.clone()
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", f"写入 background.ini 失败：{exc}")
            return False
        # 辅助窗口外观只写入独立 aux_appearance.json，绝不附加到 background.ini
        try:
            self._aux_cfg = self._aux_mgr.commit(self._aux_cfg)
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", f"写入 aux_appearance.json 失败：{exc}")
            return False
        self._previewing = False
        self.window.end_preview()
        # 用刚刚从磁盘读回的状态刷新主窗口，确保“保存了什么”和“应用了什么”一致
        self.window.apply_config(disk_cfg)
        self._sync_global_auto(disk_cfg)
        self._finish_accept()
        return True

    def _sync_global_auto(self, cfg: BgCfg) -> None:
        """整体预设 0 档（自动保存）：每次成功保存配置时同步更新，写入独立 JSON。"""
        try:
            from ...config.global_presets import GlobalPresetStore
            GlobalPresetStore.for_cfg_path(self._cfg_path).save_auto(cfg)
        except Exception:
            pass

    def _finish_accept(self) -> None:
        self._completed = True
        self._close_module_dialogs()
        self._previewing = False
        self.setResult(1)
        self.accept()

    def reject(self) -> None:  # noqa: D401
        self._completed = True
        self._close_module_dialogs()
        self._previewing = False
        try:
            self._aux_cfg = self._aux_mgr.cancel_preview()
        except Exception:
            pass
        self.window.end_preview()
        self.setResult(0)
        super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802
        # 右上角关闭 / Alt+F4 / 随程序退出：自动保存并应用；底部「取消」与 Esc 才放弃改动
        if not self._completed:
            if not self._save():
                event.ignore()
                return
        else:
            self._close_module_dialogs()
            self._previewing = False
            self.window.end_preview()
        super().closeEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self._guard_child_open():
            return
        if self._hotkey_capture:
            if event.key() == Qt.Key_Escape:
                self._hotkey_capture = False
                self._hover = None
                self.update()
                return
            from ..hotkey import hotkey_from_event
            combo = hotkey_from_event(event)
            if combo:
                self.cfg.hotkey = combo
                self._hotkey_capture = False
                self._hover = None
                self.update()
            return
        if self._custom_edit_row >= 0:
            if event.key() == Qt.Key_Escape:
                self._cancel_custom_bpm_edit()
                return
            if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                self._commit_custom_bpm_edit()
                return
            if event.key() == Qt.Key_Backspace:
                self._custom_edit_buf = self._custom_edit_buf[:-1]
                self._invalidate()
                self.update()
                return
            txt = event.text() or ""
            if len(txt) == 1 and txt.isdigit():
                if len(self._custom_edit_buf) < 3:
                    self._custom_edit_buf += txt
                    self._invalidate()
                    self.update()
                return
            event.accept()
            return
        if event.key() == Qt.Key_Escape:
            if self._view_zone >= 0:
                self._view_zone = -1
                self._hover = None
                self.update()
                return
            if self._custom_music_drop >= 0:
                self._close_custom_music_drop()
                return
            if self._zone_drop_open:
                self._close_zone_drop()
                return
            self.reject()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    # 布局计算
    # ------------------------------------------------------------------
    def _layout(self) -> dict:
        """按原版紧凑顺序计算各分区 y（幻域投影→灵魂同步率→霓虹光谱→神经链路→全息视界→声波律动→提线木偶）。"""
        L: dict = {}
        y = 60.0
        L["bg_title"] = y
        if not self._folded[0]:
            L["bg_mode_y"] = y + 28.0
            mode = str(self.cfg.mode or "color")
            if mode == "color":
                # C# DrawBgStyleSection：背景色模式下为 10 席背景材质卡（5 种已开放 + 5 席待补）
                L["bg_mat_title"] = y + 66.0
                L["bg_style_cards"] = y + 84.0
                L["bg_opacity_y"] = y + 236.0
                L["bg_frame_title"] = y + 266.0
                L["bg_frame_cards"] = y + 284.0
                # 幻域投影末尾：全局亮度滑杆（三种背景模式统一出现）
                L["bg_bright_y"] = y + 440.0
                y = L["bg_bright_y"] + 38.0
            elif mode == "gradient":
                L["bg_cards"] = y + 68.0
                L["bg_angle_y"] = y + 134.0
                L["bg_opacity_y"] = y + 168.0
                L["bg_frame_title"] = y + 200.0
                L["bg_frame_cards"] = y + 218.0
                L["bg_img_btn"] = y + 68.0
                L["bg_bright_y"] = y + 374.0
                y = L["bg_bright_y"] + 38.0
            else:
                L["bg_cards"] = y + 68.0
                L["bg_angle_y"] = y + 134.0
                L["bg_opacity_y"] = y + 168.0
                L["bg_img_btn"] = y + 68.0
                L["bg_frame_title"] = y + 164.0
                L["bg_frame_cards"] = y + 182.0
                L["bg_bright_y"] = y + 338.0
                y = L["bg_bright_y"] + 38.0
        else:
            y += 18.0
        L["heart_title"] = y
        if not self._folded[1]:
            L["heart_cards"] = y + 18.0
            y = L["heart_cards"] + 156.0
        else:
            y += 18.0
        L["font_title"] = y
        if not self._folded[2]:
            L["font_y"] = y + 18.0
            fy = y + 18.0
            # 霓虹光谱 · 数字特效（字体卡下方）：开关 + 实时预览 + 3×2 样式卡 + 两列参数滑杆
            L["fx_title"] = fy + 234.0
            L["fx_toggle"] = fy + 254.0
            L["fx_preview"] = fy + 300.0
            L["fx_cards"] = fy + 386.0
            L["fx_cards_end"] = L["fx_cards"] + 78.0
            L["fx_params"] = L["fx_cards_end"] + 8.0
            fx_rows = (len(DIGIT_FX_PARAMS) + 1) // 2
            L["fx_params_end"] = L["fx_params"] + fx_rows * 36.0
            y = L["fx_params_end"] + 12.0
        else:
            y += 18.0
        L["func_title"] = y
        if not self._folded[3]:
            # 与 C# V17 一致：神经链路只含全息装饰 + 10 张装饰卡 + 波形样式
            L["func_row"] = y + 28.0
            L["decor_cards"] = L["func_row"] + 48.0
            L["wave_title"] = L["decor_cards"] + 194.0
            L["wave_cards"] = L["wave_title"] + 20.0
            y = L["wave_cards"] + 76.0 + 14.0
        else:
            y += 18.0
        L["status_title"] = y
        if not self._folded[4]:
            L["tiers"] = y + 34.0
            L["tier_music"] = L["tiers"] + 68.0
            L["tier_switches"] = L["tiers"] + 94.0
            L["tier_all"] = L["tiers"] + 124.0
            # 区间音乐 / 帝王引擎 / DIY 五档归入全息视界（C# DrawContent 5979~6040 / DrawCustomSection）
            L["music_row"] = L["tiers"] + 154.0
            L["engine_row"] = L["music_row"] + 54.0
            L["diy_title"] = L["engine_row"] + 40.0 + 4.0
            L["diy_rows"] = L["diy_title"] + 20.0
            L["diy_end"] = L["diy_rows"] + 5.0 * 36.0 - 4.0
            y = L["diy_rows"] + 196.0
        else:
            y += 18.0
        # 声波律动：设置栏独立分区（实时预览 + 6 张样式卡），位于全息视界后、提线木偶前
        L["sw_title"] = y
        if not self._folded[6]:
            L["sw_preview"] = y + 20.0
            L["sw_cards"] = y + 102.0
            y = L["sw_cards"] + 128.0 + 12.0
        else:
            y += 18.0
        # 底色样式（idx7）：位于声波律动下方，实时预览 + 不透明度滑杆 + 6 张纹样卡
        L["bp_title"] = y
        if not self._folded[7]:
            L["bp_preview"] = y + 20.0
            L["bp_opacity_y"] = y + 100.0
            L["bp_cards"] = y + 132.0
            y = L["bp_cards"] + 128.0 + 12.0
        else:
            y += 18.0
        L["puppet_title"] = y
        L["puppet_row"] = y + 28.0
        y = L["puppet_row"] + 50.0 + 14.0
        # 设备名称（idx8）：提线木偶下方，直接编辑名称 + 圆点显隐 / 颜色；无齿轮
        L["dev_title"] = y
        if not self._folded[8]:
            L["dev_name_row"] = y + 28.0
            L["dev_dot_row"] = y + 80.0
            L["dev_color_row"] = y + 128.0
            y = L["dev_color_row"] + 44.0 + 14.0
        else:
            y += 18.0
        # 10) 辅助窗口外观（独立配置 aux_appearance.json，仅影响主面板以外的普通辅助窗口）
        L["aux_title"] = y
        if not self._folded[9]:
            L["aux_style_y"] = y + 28.0
            L["aux_colors_y"] = y + 64.0
            L["aux_quick_y"] = y + 124.0
            L["aux_bgop_y"] = y + 158.0
            L["aux_bdop_y"] = y + 190.0
            L["aux_bdwidth_y"] = y + 222.0
            L["aux_radius_y"] = y + 254.0
            L["aux_shadow_y"] = y + 286.0
            L["aux_shstrength_y"] = y + 320.0
            L["aux_shblur_y"] = y + 352.0
            L["aux_reset_y"] = y + 392.0
            y = L["aux_reset_y"] + 42.0
        else:
            y += 18.0
        L["bottom"] = y + 14.0
        return L

    def _content_bottom(self) -> float:
        return float(self._layout()["bottom"])

    # ------------------------------------------------------------------
    # 设备名称直接编辑 / 状态圆点 / 底色样式不透明度
    # ------------------------------------------------------------------
    def _actual_device_name(self) -> str:
        win = getattr(self, "window", None)
        getter = getattr(win, "current_device_name", None)
        if callable(getter):
            try:
                name = str(getter() or "").strip()
                if name:
                    return name
            except Exception:
                pass
        return "心率设备"

    def _display_device_name(self) -> str:
        return resolve_device_display_name(self.cfg, self._actual_device_name())

    def _dev_edit_rect_from_layout(self, L: dict) -> QRectF:
        return QRectF(118.0, float(L["dev_name_row"]) + 8.0, 300.0, 28.0)

    def _sync_dev_edit(self, *, force_text: bool = False) -> None:
        edit = getattr(self, "_dev_edit", None)
        if edit is None:
            return
        if force_text or not self.cfg.device_name_custom:
            text = self.cfg.device_name if self.cfg.device_name_custom else self._actual_device_name()
            if edit.text() != text:
                edit.blockSignals(True)
                edit.setText(text)
                edit.blockSignals(False)

    def _sync_dev_edit_geometry(self) -> None:
        edit = getattr(self, "_dev_edit", None)
        if edit is None:
            return
        if (not self.isVisible() or self._folded[8] or self._has_open_child()
                or self._view_zone >= 0 or getattr(self, "_reveal", 1.0) < 0.999):
            if edit.isVisible():
                edit.hide()
            return
        L = self._layout()
        if "dev_name_row" not in L:
            if edit.isVisible():
                edit.hide()
            return
        r = self._dev_edit_rect_from_layout(L)
        y = r.y() - self._scroll_y
        # 仅当编辑框完整处于正文视口内才显示，避免子控件盖住顶栏或底栏按钮
        if y < _BODY_TOP + 1.0 or y + r.height() > _BODY_BOTTOM - 1.0:
            if edit.isVisible():
                edit.hide()
            return
        edit.setGeometry(int(round(r.x())), int(round(y)), int(round(r.width())), int(round(r.height())))
        if not edit.isVisible():
            edit.show()
        edit.raise_()

    def _on_device_name_edited(self, text: str) -> None:
        self.cfg.device_name_custom = True
        self.cfg.device_name = str(text)[:48]
        self._emit()
        self._sync_dev_edit_geometry()

    def _bp_track_rect(self, L: dict) -> QRectF:
        return QRectF(130.0, float(L["bp_opacity_y"]) + 10.0, 370.0, 6.0)

    def _set_bp_opacity_from_x(self, x: float) -> None:
        L = self._layout()
        if "bp_opacity_y" not in L:
            return
        tr = self._bp_track_rect(L)
        u = max(0.0, min(1.0, (float(x) - tr.x()) / max(1.0, tr.width())))
        pct = int(round(u * 100.0))
        if int(self.cfg.base_opacity) == pct:
            return
        self.cfg.base_opacity = pct
        self._emit()

    def _tick_wave(self) -> None:
        """定时局部刷新声波律动 / 数字特效预览区；不可见或已收起时不重绘。"""
        if not self.isVisible():
            return
        L = self._layout()
        dirty: list[QRectF] = []
        if not self._folded[6] and "sw_title" in L:
            top = float(L["sw_title"]) + 16.0
            bottom = float(L["sw_cards"]) + 128.0
            dirty.append(QRectF(20.0, top, CW - 40.0, bottom - top))
        if not self._folded[2] and "fx_preview" in L:
            top = float(L["fx_preview"]) - 2.0
            bottom = float(L["fx_cards"]) + 78.0
            dirty.append(QRectF(20.0, top, CW - 40.0, bottom - top))
        for rr in dirty:
            ty = max(rr.top() - self._scroll_y, _BODY_TOP)
            by = min(rr.bottom() - self._scroll_y, _BODY_BOTTOM)
            if by - ty > 1.0:
                self.update(QRectF(rr.x(), ty, rr.width(), by - ty).toAlignedRect())

    # ------------------------------------------------------------------
    # 预览小图
    # ------------------------------------------------------------------
    def _style_preview(self, i: int) -> QPixmap:
        if i in self._preview_cache:
            return self._preview_cache[i]
        c = self.cfg.clone()
        c.mode = "color"
        c.bgstyle = i
        key = (i, c.c1, c.c2, c.c3, c.angle, c.bgstyle)
        cache_key = hash(key)
        pix = render_background(QSize(94, 38), c, preview=True)
        self._preview_cache[i] = pix
        return pix

    def _heart_pixmap(self, key: str) -> QPixmap | None:
        if not key or key.startswith("preset:"):
            return None
        if key in self._heart_pix:
            return self._heart_pix[key]
        from ...config.settings import BgCfg as _C
        pix = QPixmap()
        p = Path(key.replace("\\", "/"))
        for cand in ([p] if p.is_absolute() else [paths.data_dir() / p, paths.data_dir() / "心脏" / p]):
            if cand.is_file():
                pix = QPixmap(str(cand))
                break
        self._heart_pix[key] = pix
        return pix

    # ------------------------------------------------------------------
    # 动画（仅局部刷新全息视界缩略图，降低 CPU / GPU 占用）
    # ------------------------------------------------------------------
    def _target_pos_beside_parent(self) -> QPoint | None:
        """主悬浮窗右侧（右侧空间不足时回退左侧），并保证完整落在屏幕可用区域内。"""
        parent = self.parentWidget()
        if parent is None or not parent.isVisible():
            return None
        from .placement import beside_point
        return beside_point(parent, self)

    def _place_beside_parent(self) -> None:
        target = self._target_pos_beside_parent()
        if target is not None:
            self.move(target)

    # 机甲拼装式入场：位置直接在最终目标点，逐块"装甲板"滑入锁定（约 220ms）
    def _on_enter_step(self, value) -> None:
        self._reveal = max(0.0, min(1.0, float(value)))
        self.update()

    def _on_enter_done(self) -> None:
        self._reveal = 1.0
        self._assemble_pix = None
        self._sync_dev_edit_geometry()
        self.update()

    def _ensure_assemble_pix(self) -> QPixmap:
        if self._assemble_pix is None:
            if self._content_dirty or self._content_pix is None:
                self._render_content_cache()
            pix = QPixmap(int(CW), int(CH))
            pix.fill(Qt.transparent)
            pp = QPainter(pix)
            pp.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing |
                              QPainter.SmoothPixmapTransform, True)
            self._paint_scene(pp, time.monotonic() - self._t0)
            pp.end()
            self._assemble_pix = pix
        return self._assemble_pix

    def _sync_acrylic(self) -> None:
        """不使用系统 Acrylic（避免低不透明度黑底板），背景由 paint_hud_shell 按 bg_opacity 线性绘制。"""
        try:
            disable_acrylic(self)
        except Exception:
            pass

    def showEvent(self, event) -> None:  # noqa: N802
        self._sync_acrylic()
        if not self._wave_timer.isActive():
            self._wave_timer.start()
        target = self._target_pos_beside_parent()
        if target is not None:
            self._enter_target = target
            # 立即定位到主窗右侧（不再向右滑动）；只做原位机甲拼装揭示
            self.move(target)
            self._reveal = 0.0
            self._assemble_pix = None
            if self._enter_anim is not None:
                try:
                    self._enter_anim.stop()
                    self._enter_anim.deleteLater()
                except RuntimeError:
                    pass
            anim = QVariantAnimation(self)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setDuration(200)
            anim.setEasingCurve(QEasingCurve.Linear)
            anim.valueChanged.connect(self._on_enter_step)
            anim.finished.connect(self._on_enter_done)
            self._enter_anim = anim
            anim.start()
        else:
            self._reveal = 1.0
        super().showEvent(event)
        self._sync_dev_edit(force_text=True)
        self._sync_dev_edit_geometry()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._wave_timer.stop()
        # 设置窗口一旦隐藏（含异常关闭/最小化）必须同步退出预览，避免无手环时预览音乐残留播放
        if self._previewing:
            self._previewing = False
            try:
                self.window.end_preview()
            except Exception:
                pass
        if self._enter_anim is not None:
            try:
                self._enter_anim.stop()
            except RuntimeError:
                pass
        self._reveal = 1.0
        # 关闭/隐藏后释放离屏缓存（正文约 1.8MB + 拼装帧 + 5 张档位缩略图），下次打开按需重建
        self._content_pix = None
        self._assemble_pix = None
        self._content_dirty = True
        self._tier_preview_cache.clear()
        super().hideEvent(event)

    def _paint_tiers(self, p: QPainter, L: dict, t: float, record_hits: bool, draw: bool = True) -> None:
        ty = L["tiers"]
        # 当前可见内容区（正文坐标系）：不可见的档位缩略图不渲染，避免配置变化时白白重画 5 张图
        viewport = QRectF(0.0, _BODY_TOP + self._scroll_y, CW, _BODY_BOTTOM - _BODY_TOP)
        for i in range(5):
            r = QRectF(30 + i * 112.75, ty, 104, 50)
            enabled = self.cfg.zone_on[i] if i < len(self.cfg.zone_on) else True
            if draw and viewport.intersects(r):
                preview = self._tier_preview_cache.get(self.cfg, ZONE_PRESETS[i])
                draw_tier_card(p, r, preview, i, i == self._selected_tile and enabled, enabled)
            if record_hits and enabled:
                self._hits.append((r, "tier", i))

    def _render_content_cache(self) -> None:
        """把除档位缩略图以外的静态正文绘制到离屏位图，交互/动画时只做贴图 + 局部重绘。"""
        h = int(_BODY_BOTTOM - _BODY_TOP)
        pix = QPixmap(int(CW), h)
        pix.fill(Qt.transparent)
        cp = QPainter(pix)
        cp.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True)
        cp.setClipRect(QRectF(0, 0, CW, h))
        # 正文坐标本身是窗口绝对坐标（标题 y=60 等）；离屏位图对应视口 y=52..794
        cp.translate(0.0, -self._scroll_y - _BODY_TOP)
        self._hits = []
        old_hover = self._hover
        self._hover = None
        self._paint_sections(cp, self._layout(), 0.0, draw_tiers=False, draw_wave=False)
        self._hits.extend(self._zone_drop_hits())
        self._hits.extend(self._custom_drop_hits())
        self._hover = old_hover
        cp.end()
        self._content_pix = pix
        self._content_dirty = False

    def _paint_assemble(self, p: QPainter, t: float) -> None:
        """入场拼装帧：整窗先画到离屏 pixmap，再按装甲板逐块揭示。"""
        pix = self._ensure_assemble_pix()
        draw_assembly_reveal(p, pix, self._reveal)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = time.monotonic() - self._t0
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True)
        if self._reveal < 0.999:
            self._paint_assemble(p, t)
            p.end()
            return
        actual_now = self._actual_device_name()
        if actual_now != self._seen_actual_device:
            # 真实设备名变化时：跟随模式的编辑框与 5 档缩略图同步刷新（自定义名称不受影响）
            self._seen_actual_device = actual_now
            if not self.cfg.device_name_custom:
                self._sync_dev_edit(force_text=True)
            self._invalidate()
        self._paint_scene(p, t)
        p.end()

    def _paint_scene(self, p: QPainter, t: float) -> None:
        """完整静态场景绘制（正常显示与拼装帧共用）。"""
        if self._content_dirty or self._content_pix is None:
            self._render_content_cache()
        # 设置页属于辅助窗口，统一读取 aux_appearance.json（独立于主界面 background.ini）
        shell = QRectF(0.0, 0.0, CW, CH)
        p.save()
        p.setClipPath(aux_surface_path(shell, self._aux_cfg), Qt.IntersectClip)
        draw_aux_surface(p, shell, self._aux_cfg)

        # 标题 + 顶部设置/关闭线性图标（极简，无厚重底框）
        draw_holo_title(p, "调律", 30, 18, 21, 66)
        draw_text(p, QRectF(286, 24, 226, 16), "HOLO // TUNING", 9.0, rgb(156, 206, 238, 138),
                  bold=True, families=["Segoe UI"], align=Qt.AlignRight | Qt.AlignVCenter)
        draw_logic_icon(p, _RGEAR, self._hover == "global")
        draw_close_button(p, _RCLOSE, self._hover == "close")
        line_r = QRectF(30, 48.5, 560, 1.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.fillRect(line_r, lin_grad(line_r, [(0.0, rgb(150, 220, 255, 0)),
                                              (0.16, rgb(150, 220, 255, 34)),
                                              (0.84, rgb(150, 220, 255, 22)),
                                              (1.0, rgb(150, 220, 255, 0))], 0.0))
        p.restore()

        L = self._layout()
        body = QRectF(0, _BODY_TOP, CW, _BODY_BOTTOM - _BODY_TOP)
        p.save()
        p.setClipRect(body)
        # 静态正文：直接贴离屏位图
        p.drawPixmap(0, int(_BODY_TOP), self._content_pix)
        # 动态部分：霓虹光谱数字特效实时预览 + 6 张动态样式卡
        if not self._folded[2] and "fx_preview" in L:
            top = float(L["fx_preview"]) - 3.0
            bottom = float(L["fx_cards"]) + 78.0
            viewport = QRectF(0.0, _BODY_TOP + self._scroll_y, CW, _BODY_BOTTOM - _BODY_TOP)
            if QRectF(0.0, top, CW, bottom - top).intersects(viewport):
                p.save()
                p.translate(0.0, -self._scroll_y)
                self._paint_font_fx_dynamic(p, L, t)
                p.restore()
        # 动态部分：全息视界缩略图（随心跳动、随心脏/字体/波形配置变化）
        if not self._folded[4]:
            p.save()
            p.translate(0.0, -self._scroll_y)
            self._paint_tiers(p, L, t, False)
            pr = _tier_preview_rect(L["tier_all"])
            viewport = QRectF(0.0, _BODY_TOP + self._scroll_y, CW, _BODY_BOTTOM - _BODY_TOP)
            if pr.intersects(viewport):
                draw_tier_all_button(p, pr, "停止预览" if self._previewing else "预览",
                                     self._hover == "prev", active=self._previewing)
            p.restore()
        # 动态部分：声波律动实时预览与 6 张样式卡（选中/悬停描边仍由命中层处理）
        if not self._folded[6]:
            top = float(L["sw_title"]) + 16.0
            bottom = float(L["sw_cards"]) + 128.0
            viewport = QRectF(0.0, _BODY_TOP + self._scroll_y, CW, _BODY_BOTTOM - _BODY_TOP)
            if QRectF(0.0, top, CW, bottom - top).intersects(viewport):
                p.save()
                p.translate(0.0, -self._scroll_y)
                self._paint_wave_section(p, L, t, draw=True, record_hits=False)
                p.restore()
        # 区间音乐 5 档下拉：动态层绘制（随滚动移动、悬停高亮不重建正文缓存）
        if self._zone_drop_open and not self._folded[4]:
            p.save()
            p.translate(0.0, -self._scroll_y)
            self._paint_zone_drop(p, L)
            p.restore()
        # DIY 音乐选择下拉：与 C# DrawCustomMusicDrop 一致，动态层绘制
        if self._custom_music_drop >= 0 and not self._folded[4] and self._custom_unlocked():
            p.save()
            p.translate(0.0, -self._scroll_y)
            labels = self._custom_music_drop_labels()
            drop, rows = diy_music_drop_geometry(L["diy_rows"], self._custom_music_drop, len(labels))
            draw_diy_music_drop(p, drop, rows, labels, self._hover)
            p.restore()
        # 悬停描边（替代整窗重绘）
        hover_action = self._hover[0] if isinstance(self._hover, tuple) else self._hover
        if self._hover and hover_action not in ("def", "global", "cancel", "prev", "ok", "close",
                                                "auxreset",
                                                "zone_toggle", "zone_view", "zone_loop",
                                                "custom_music_pick"):
            for rect, action, arg in self._hits:
                if (action, arg) == self._hover:
                    vr = rect.translated(0.0, -self._scroll_y)
                    if vr.intersects(body):
                        p.save()
                        p.setPen(Qt.NoPen)
                        p.setBrush(rgb(255, 255, 255, 10))
                        p.drawPath(rounded_path(vr, 8.0))
                        glow_pen = QPen(rgb(56, 196, 244, 36), 3.6)
                        glow_pen.setJoinStyle(Qt.RoundJoin)
                        p.setPen(glow_pen)
                        p.setBrush(Qt.NoBrush)
                        p.drawPath(rounded_path(vr, 8.0))
                        p.setPen(QPen(rgb(150, 232, 255, 44), 0.8))
                        p.drawPath(rounded_path(vr, 8.0))
                        p.restore()
                    break
        p.restore()

        # 滚动条：2px 细线全息轨
        max_scroll = max(0.0, L["bottom"] - _BODY_BOTTOM + 8.0)
        if max_scroll > 1.0:
            track = QRectF(602, 58, 2, CH - 130)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(150, 210, 245, 26))
            p.drawRoundedRect(track, 1.0, 1.0)
            vis = _BODY_BOTTOM - _BODY_TOP
            th = max(34.0, track.height() * vis / (vis + max_scroll))
            ty = track.y() + (track.height() - th) * (self._scroll_y / max_scroll)
            thumb = QRectF(track.x(), ty, track.width(), th)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(rgb(56, 232, 255, 32), 4.0))
            p.drawRoundedRect(thumb, 1.0, 1.0)
            p.setPen(Qt.NoPen)
            p.setBrush(lin_grad(thumb, [(0.0, rgb(56, 232, 255, 205)), (0.5, rgb(129, 170, 248, 185)),
                                         (1.0, rgb(244, 114, 182, 200))], 90.0))
            p.drawRoundedRect(thumb, 1.0, 1.0)
            p.restore()

        # 底部按钮
        draw_holo_button(p, _RDEF, "恢复默认", False, self._hover == "def")
        draw_holo_button(p, _RGLOBAL, "整体预设", False, self._hover == "global")
        draw_holo_button(p, _RCANCEL, "取消", False, self._hover == "cancel")
        draw_holo_button(p, _ROK, "保存并应用", True, self._hover == "ok")

        # 查看当前音乐：整窗压暗 + 中央信息卡（盖住底部按钮，点击任意位置关闭）
        if self._view_zone >= 0:
            self._paint_music_view(p)

        # 子设置窗未关时的操作提示（点击父设置页只抬起子窗，不响应父页点击）
        if self._child_hint_until and time.monotonic() < self._child_hint_until:
            pill = QRectF(CW / 2.0 - 132.0, 748.0, 264.0, 32.0)
            p.save()
            p.setPen(QPen(rgb(120, 220, 255, 44), 0.9))
            p.setBrush(rgb(10, 16, 30, 176))
            p.drawPath(rounded_path(pill, 16.0))
            p.restore()
            draw_text(p, pill, self._child_hint_text or "请先关闭当前子设置窗口", 10.2,
                      rgb(206, 238, 255), bold=True, families=["Microsoft YaHei UI"], align=Qt.AlignCenter)
        p.restore()
        # 辅助窗口不再套用主界面旧「设置」外框同步开关，保持全辅助窗口统一外观

    def _zone_drop_items(self) -> list[dict]:
        items: list[dict] = []
        for i in range(5):
            raw = self.cfg.zone_music[i] if i < len(self.cfg.zone_music) else ""
            items.append({
                "name": self.cfg.zone_name(i),
                "bpm": ZONE_PRESETS[i],
                "color": qcolor(ZONE_COLORS[i]),
                "has_music": bool(str(raw or "").strip()),
                "loop": bool(self.cfg.zone_loop[i]) if i < len(self.cfg.zone_loop) else True,
                "on": bool(self.cfg.zone_on[i]) if i < len(self.cfg.zone_on) else True,
            })
        return items

    def _paint_zone_drop(self, p: QPainter, L: dict) -> None:
        drop, rows = zone_drop_geometry(L["music_row"])
        draw_zone_dropdown(p, drop, rows, self._zone_drop_items(), self._hover)

    def _paint_music_view(self, p: QPainter) -> None:
        idx = max(0, min(4, int(self._view_zone)))
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(3, 5, 12, 150))
        p.drawRect(QRectF(0, 0, CW, CH))
        p.restore()
        raw = self.cfg.zone_music[idx] if idx < len(self.cfg.zone_music) else ""
        raw_s = str(raw or "")
        zone_name = self.cfg.zone_name(idx)
        resolved = resolve_music_file(raw_s, zone_name=zone_name, zone_index_hint=idx)
        if resolved is None and raw_s.strip():
            norm = raw_s.replace("\\", "/")
            pth = Path(norm)
            if pth.is_absolute():
                display = str(pth)
            else:
                rel = norm[3:] if norm.startswith("音乐/") else norm
                display = str(paths.data_dir() / "音乐" / rel)
        else:
            display = str(resolved) if resolved is not None else ""
        loop_on = bool(self.cfg.zone_loop[idx]) if idx < len(self.cfg.zone_loop) else True
        draw_zone_music_view(
            p, QRectF(150.0, (CH - 152.0) / 2.0, 320.0, 152.0),
            title=f"当前音乐 · {zone_name} {ZONE_PRESETS[idx]}",
            music_raw=raw_s, display_path=display, exists=resolved is not None, loop_on=loop_on,
        )

    def _section_header(self, p: QPainter, text: str, y: float, idx: int, fx: int, t: float) -> None:
        draw_section_title(p, text, 30, y, t, fx)
        w, h = section_title_size(text)
        fold = QRectF(30 + 8 + w + 8, y, 20, h)
        gear = QRectF(CW - 50, y, 20, h)
        draw_fold_button(p, fold, self._folded[idx], self._hover == ("fold", idx))
        self._hits.append((fold, "fold", idx))
        # 提线木偶（idx5）、设备名称（idx8）与辅助窗口外观（idx9）不提供齿轮
        if idx not in (5, 8, 9):
            draw_logic_icon(p, gear, self._hover == ("gear", idx))
            self._hits.append((gear, "gear", idx))
        if self._folded[idx]:
            from .hud_paint import draw_text_hud as draw_text
            draw_text(p, QRectF(450, y, 110, 15), "已收起", 10.0, rgb(110, 132, 164),
                      families=["Microsoft YaHei UI"], align=Qt.AlignRight | Qt.AlignVCenter)

    def _paint_bg_style_section(self, p: QPainter, L: dict) -> None:
        """幻域投影 · 背景色：C# DrawBgStyleSection 的 10 席背景材质卡。"""
        from .hud_paint import draw_text_hud as draw_text
        ty = float(L["bg_mat_title"])
        cy = float(L["bg_style_cards"])
        dia = QPolygonF([QPointF(35.0, ty + 9.0), QPointF(39.5, ty + 4.6),
                         QPointF(44.0, ty + 9.0), QPointF(39.5, ty + 13.4)])
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(125, 249, 255, 220))
        p.drawPolygon(dia)
        p.restore()
        draw_text(p, QRectF(51, ty, 120, 18), "背景材质", 11.0, rgb(226, 242, 255),
                  families=["Microsoft YaHei UI"])
        draw_text(p, QRectF(180, ty, 410, 18), "10 席材质位 · 已开放 5 种 · 其余待补", 9.0,
                  rgb(116, 138, 170), families=["Microsoft YaHei UI"], align=Qt.AlignRight | Qt.AlignVCenter)
        for i in range(10):
            col, row = i % 5, i // 5
            r = QRectF(30.0 + col * 114.0, cy + row * 76.0, 104.0, 68.0)
            if i < 5:
                draw_style_card(p, r, i, int(self.cfg.bgstyle) == i,
                                self._style_preview(i), self._hover == ("bgstyle", i))
                self._hits.append((r, "bgstyle", i))
            else:
                # 未开放槽位：极淡虚线点阵（无重框、无底色块）
                r = r.adjusted(2.0, 2.0, -2.0, -2.0)
                p.save()
                p.setPen(Qt.NoPen)
                p.setBrush(rgb(150, 210, 245, 22))
                step = 11.0
                yy = r.y() + 5.0
                while yy < r.bottom() - 12.0:
                    xx = r.x() + 5.0
                    while xx < r.right() - 3.0:
                        p.drawEllipse(QPointF(xx, yy), 0.85, 0.85)
                        xx += step
                    yy += step
                p.restore()
                draw_text(p, QRectF(r.x(), r.center().y() - 17.0, r.width(), 20.0), "待补充", 9.4,
                          rgb(118, 138, 166, 150), families=["Microsoft YaHei UI"], align=Qt.AlignCenter)
                draw_text(p, QRectF(r.x(), r.bottom() - 21.0, r.width(), 15.0), f"空位 {i - 4:02d}", 8.2,
                          rgb(108, 128, 156, 130), families=["Microsoft YaHei UI"], align=Qt.AlignCenter)
        oy = float(L.get("bg_opacity_y", cy + 152.0))
        self._paint_slider(p, oy, "背景不透明度",
                           float(getattr(self.cfg, "bg_opacity", 100)), 100.0, suffix="%")
        self._hits.append((QRectF(30, oy, 560, 26), "bgopacity", None))

    def _frame_preview(self, i: int) -> QPixmap:
        cache = self._frame_preview_cache
        if i not in cache:
            cache[i] = render_frame_style_preview(i)
        return cache[i]

    def _paint_frame_section(self, p: QPainter, L: dict) -> None:
        """幻域投影 · 主界面边框：与「背景材质」同款 10 席卡片网格（5×2），点击即换外框样式。"""
        ty = float(L["bg_frame_title"])
        cy = float(L["bg_frame_cards"])
        dia = QPolygonF([QPointF(35.0, ty + 9.0), QPointF(39.5, ty + 4.6),
                         QPointF(44.0, ty + 9.0), QPointF(39.5, ty + 13.4)])
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(255, 214, 150, 210))
        p.drawPolygon(dia)
        p.restore()
        draw_text(p, QRectF(51, ty, 132, 18), "主界面边框", 11.0, rgb(226, 242, 255),
                  families=["Microsoft YaHei UI"])
        draw_text(p, QRectF(322, ty, 268, 18), "10 席边框位 · 已开放 10 种", 9.0,
                  rgb(116, 138, 170), families=["Microsoft YaHei UI"], align=Qt.AlignRight | Qt.AlignVCenter)
        cur = max(0, min(FRAME_STYLE_COUNT - 1, int(getattr(self.cfg, "frame_style", 0))))
        for i in range(FRAME_STYLE_COUNT):
            col, row = i % 5, i // 5
            r = QRectF(30.0 + col * 114.0, cy + row * 76.0, 104.0, 68.0)
            draw_frame_style_card(p, r, FRAME_STYLE_NAMES[i], cur == i, self._frame_preview(i),
                                  self._hover == ("framestyle", i))
            self._hits.append((r, "framestyle", i))

    def _paint_bg_image_section(self, p: QPainter, L: dict) -> None:
        """幻域投影 · 自定义图片：上传按钮 + 当前文件 + 提示（C# DrawBackgroundSection image 分支）。"""
        from .hud_paint import draw_text_hud as draw_text
        by = float(L["bg_img_btn"])
        btn = QRectF(30.0, by, 180.0, 38.0)
        bp = rounded_path(btn, 8.0)
        hot = self._hover == ("bgimg", None)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(56, 232, 255, 18 if hot else 8))
        p.drawPath(bp)
        p.setPen(QPen(rgb(130, 230, 255, 128 if hot else 58), 0.9))
        p.setBrush(Qt.NoBrush)
        p.drawPath(bp)
        p.restore()
        draw_text(p, btn, "选择背景图片…", 10.4, rgb(232, 246, 255),
                  bold=True, families=["Microsoft YaHei UI"], align=Qt.AlignCenter)
        self._hits.append((btn, "bgimg", None))
        name = str(self.cfg.image or "")
        info = QRectF(222.0, by, 368.0, 38.0)
        draw_text(p, info, name if name else "（未选择图片）", 10.0,
                  rgb(188, 220, 246) if name else rgb(118, 140, 170),
                  families=["Microsoft YaHei UI"], align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(30, by + 50, 560, 16),
                  "点击按钮选择一张图片作为背景，自动铺满并压缩到 320 宽", 9.4, rgb(128, 150, 184),
                  families=["Microsoft YaHei UI"], elide=True)
        draw_text(p, QRectF(30, by + 68, 560, 16),
                  "支持 PNG / JPG / BMP / GIF / WEBP", 9.4, rgb(128, 150, 184),
                  families=["Microsoft YaHei UI"], elide=True)

    def _paint_sections(self, p: QPainter, L: dict, t: float, draw_tiers: bool = True,
                        draw_wave: bool = True) -> None:
        from .hud_paint import draw_text_hud as draw_text

        # 1) 幻域投影（严格对照 C# DrawBackgroundSection：背景色 / 渐变 / 自定义图片）
        self._section_header(p, "幻域投影", L["bg_title"], 0, 1, t)
        if not self._folded[0]:
            my = L["bg_mode_y"]
            mode = str(self.cfg.mode or "color")
            r1 = QRectF(30, my, 181, 30)
            r2 = QRectF(219, my, 181, 30)
            r3 = QRectF(408, my, 182, 30)
            draw_chip(p, r1, "背景色", mode == "color", self._hover == ("bgmode", "color"))
            draw_chip(p, r2, "渐变", mode == "gradient", self._hover == ("bgmode", "gradient"))
            draw_chip(p, r3, "自定义图片", mode == "image", self._hover == ("bgmode", "image"))
            self._hits += [(r1, "bgmode", "color"), (r2, "bgmode", "gradient"), (r3, "bgmode", "image")]
            if mode == "color":
                self._paint_bg_style_section(p, L)
            elif mode == "gradient":
                y = L["bg_cards"]
                for i, attr in enumerate(("c1", "c2", "c3")):
                    r = QRectF(30 + i * 186, y, 176, 58)
                    draw_swatch(p, r, qcolor(getattr(self.cfg, attr)), _SWATCH_ATTRS[attr],
                                True, self._hover == ("sw", attr), show_pill=True, hash_prefix=True)
                    self._hits.append((r, "sw", attr))
                ay = L["bg_angle_y"]
                self._paint_slider(p, ay, "渐变角度", float(self.cfg.angle), 360.0)
                self._hits.append((QRectF(30, ay, 560, 26), "bgangle", None))
                oy = L["bg_opacity_y"]
                self._paint_slider(p, oy, "背景不透明度",
                                   float(getattr(self.cfg, "bg_opacity", 100)), 100.0, suffix="%")
                self._hits.append((QRectF(30, oy, 560, 26), "bgopacity", None))
            else:
                self._paint_bg_image_section(p, L)
            if "bg_frame_title" in L:
                self._paint_frame_section(p, L)
            if "bg_bright_y" in L:
                bry = float(L["bg_bright_y"])
                self._paint_slider(p, bry, "全局亮度",
                                   float(getattr(self.cfg, "brightness", 100)), 200.0, suffix="%")
                self._hits.append((QRectF(30, bry, 560, 26), "brightness", None))

        # 2) 灵魂同步率
        self._section_header(p, "灵魂同步率", L["heart_title"], 1, 5, t)
        cur = self._heart_label.text().replace("当前：", "")
        if not cur:
            cur = "默认"
        cur_name = "自定义" if (self.cfg.heart and not self.cfg.heart.startswith("preset:") and self.cfg.heart != "") else cur
        if not cur_name.endswith("心脏"):
            cur_name += "心脏"
        draw_text(p, QRectF(310, L["heart_title"], 252, 15), f"当前：{cur_name}", 10.0,
                  rgb(132, 160, 194), families=["Microsoft YaHei UI"], align=Qt.AlignRight | Qt.AlignVCenter)
        if not self._folded[1]:
            y = L["heart_cards"]
            start = 0 if self._heart_page == 0 else 2
            for j in range(8):
                i = start + j
                key, label = HEART_PRESETS[i]
                col, row = j % 4, j // 4
                r = QRectF(30 + col * 98, y + row * 76, 90, 68)
                if key and not key.startswith("preset:"):
                    label = Path(key).stem or "自定义"
                draw_heart_card(p, r, key, label, self.cfg.heart == key, self._hover == ("heart", key), t)
                self._hits.append((r, "heart", key))
            sb = QRectF(30, y + 151, 394, 5)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(120, 150, 200, 35))
            p.drawPath(rounded_path(QRectF(30, y + 152.5, 394, 2), 1.0))
            frac = 0.0 if self._heart_page == 0 else 0.5
            p.setBrush(lin_grad(sb, [(0.0, rgb(168, 85, 247)), (1.0, rgb(244, 114, 182))], 0.0))
            p.drawPath(rounded_path(QRectF(30 + 394 * frac, y + 152.5, 197, 2), 1.0))
            p.restore()
            self._hits.append((QRectF(30, y + 144, 394, 12), "heartpage", None))
            b1 = QRectF(432, y + 22, 158, 30)
            b2 = QRectF(432, y + 60, 158, 30)
            draw_holo_button(p, b1, "换心脏…", False, self._hover == "pickheart")
            draw_holo_button(p, b2, "恢复默认", False, self._hover == "resetheart")
            self._hits += [(b1, "pickheart", None), (b2, "resetheart", None)]
            draw_text(p, QRectF(432, y + 100, 180, 16), "10 种动态 · 齿轮换 3D 心脏", 9.5, rgb(110, 132, 164),
                      families=["Microsoft YaHei UI"])

        # 3) 霓虹光谱
        self._section_header(p, "霓虹光谱", L["font_title"], 2, 2, t)
        if not self._folded[2]:
            fy = L["font_y"]
            r1 = QRectF(30, fy + 24, 268, 52)
            r2 = QRectF(322, fy + 24, 268, 52)
            draw_swatch(p, r1, qcolor(self.cfg.font1), _SWATCH_ATTRS["font1"], True,
                        self._hover == ("sw", "font1"), show_pill=True, hash_prefix=True)
            draw_swatch(p, r2, qcolor(self.cfg.font2), _SWATCH_ATTRS["font2"], True,
                        self._hover == ("sw", "font2"), show_pill=True, hash_prefix=True)
            self._hits += [(r1, "sw", "font1"), (r2, "sw", "font2")]
            ay = fy + 86
            self._paint_slider(p, ay, "字体渐变角度", float(self.cfg.fontangle), 360.0)
            self._hits.append((QRectF(30, ay, 560, 26), "fontangle", None))
            for i in range(6):
                col, row = i % 3, i // 3
                r = QRectF(30 + col * 192, fy + 122 + row * 54, 176, 46)
                self._paint_font_card(p, r, i, self.cfg.fontstyle == i)
                self._hits.append((r, "fontstyle", i))
            self._paint_font_fx_static(p, L, t)

        # 4) 神经链路：全息装饰 + 10 张装饰卡 + 波形样式（C# V17）
        self._section_header(p, "神经链路", L["func_title"], 3, 3, t)
        if not self._folded[3]:
            # 全息装饰：只有行尾总开关，不再有一键打开 / 一键关闭按钮
            on_count = sum(1 for x in self.cfg.decor_on if x)
            r = QRectF(30, L["func_row"], 560, 40)
            draw_toggle_row(p, r, "全息装饰", f"独立模块 {on_count}/10", bool(self.cfg.decor),
                            self._hover == "tog_decor", t)
            self._hits.append((r, "tog_decor", None))
            # 装饰卡片
            dy = L["decor_cards"]
            p.save()
            p.setClipRect(QRectF(30, dy - 2, 560, 2 * 86 + 12))
            for i in range(10):
                col, row = i % 5, i // 5
                cr = QRectF(30 + col * 113, dy + row * 94, 104, 86)
                on = bool(self.cfg.decor) and (i < len(self.cfg.decor_on) and bool(self.cfg.decor_on[i]))
                draw_decor_card(p, cr, i, on, self._hover == ("decor", i), t)
                self._hits.append((cr, "decor", i))
            p.restore()
            # 波形样式
            wy = L["wave_title"]
            draw_section_title(p, "波形样式", 30, wy, t, 0)
            for i in range(6):
                wr = QRectF(30 + i * 92, L["wave_cards"], 88, 76)
                draw_wave_card(p, wr, i, int(self.cfg.wave) == i % 6, t)
                self._hits.append((wr, "wave", i))

        # 5) 全息视界
        self._section_header(p, "全息视界", L["status_title"], 4, 4, t)
        draw_text(p, QRectF(240, L["status_title"], 320, 15), "选中档位后点「预览」可临时显示到主界面", 10.0,
                  rgb(132, 160, 194), families=["Microsoft YaHei UI"], align=Qt.AlignRight | Qt.AlignVCenter)
        if not self._folded[4]:
            ty = L["tiers"]
            self._paint_tiers(p, L, t, True, draw=draw_tiers)
            for i in range(5):
                r = QRectF(30 + i * 112.75, ty, 104, 50)
                enabled = self.cfg.zone_on[i] if i < len(self.cfg.zone_on) else True
                selected = (i == self._selected_tile and enabled)
                label_col = (rgb(248, 252, 255) if selected else
                             (brighten(qcolor(ZONE_COLORS[i]), 0.24) if enabled else rgb(118, 130, 148)))
                draw_text(p, QRectF(r.x(), ty + 53, 104, 13), f"{self.cfg.zone_name(i)} · {ZONE_PRESETS[i]}", 10.0,
                          label_col, families=["Microsoft YaHei UI"], align=Qt.AlignCenter)
                mr2 = QRectF(r.x() + 10, L["tier_music"], 84, 20)
                zm = self.cfg.zone_music[i] if i < len(self.cfg.zone_music) else ""
                has_music = bool(str(zm or "").strip())
                draw_tier_music_button(p, mr2, has_music, enabled, self._hover == ("music", i))
                if enabled:
                    self._hits.append((mr2, "music", i))
            sy = L["tier_switches"]
            for i in range(5):
                sw = QRectF(30 + i * 112.75 + 12, sy, 80, 24)
                enabled = self.cfg.zone_on[i] if i < len(self.cfg.zone_on) else True
                draw_tier_switch(p, sw, enabled, self._hover == ("tiersw", i))
                self._hits.append((sw, "tiersw", i))
            ay = L["tier_all"]
            b1, b2 = QRectF(478, ay, 54, 22), QRectF(536, ay, 54, 22)
            draw_tier_all_button(p, b1, "一键启用", self._hover == "tier_on")
            draw_tier_all_button(p, b2, "一键禁用", self._hover == "tier_off")
            # 预览按钮画在 _paint_scene 的动态层（随预览状态/悬停实时变化），这里只登记命中区
            self._hits.append((_tier_preview_rect(ay), "prev", None))
            self._hits += [(b1, "tier_all", True), (b2, "tier_all", False)]

            # 区间音乐（点击 5 档或整行在下方展开 5 档下拉）
            my = L["music_row"]
            mr = QRectF(30, my, 560, 46)
            enabled_n = sum(1 for x in self.cfg.zone_on if x)
            draw_zone_music_row(p, mr, enabled_n, self._zone_drop_open, self._hover == "music_drop", t)
            mb = zone_pill_rect(mr)
            self._hits += [(mr, "music_drop", None), (mb, "music_drop", None)]
            # 帝王引擎
            er = QRectF(30, L["engine_row"], 560, 40)
            draw_toggle_row(p, er, "帝王引擎", "红区显示鎏金称号", bool(self.cfg.engine),
                            self._hover == "tog_engine", t)
            self._hits.append((er, "tog_engine", None))
            # DIY 五档：默认五档全部禁用后解锁；BPM 输入 + 音乐选择下拉
            unlocked = self._custom_unlocked()
            draw_diy_header(p, L["diy_title"], unlocked)
            for i in range(5):
                row = diy_row_rect(L["diy_rows"], i)
                editing = unlocked and self._custom_edit_row == i
                if editing:
                    bpm_txt = self._custom_edit_buf + "|"
                    has_val = bool(self._custom_edit_buf)
                else:
                    v = int(self.cfg.custom_bpm[i]) if i < len(self.cfg.custom_bpm) else 0
                    bpm_txt = str(v) if v > 0 else "—"
                    has_val = v > 0
                mp = str(self.cfg.custom_music[i]) if i < len(self.cfg.custom_music) else ""
                mshow = Path(mp).name if mp else "选择音乐…"
                draw_diy_row(
                    p, row, i, unlocked=unlocked, editing=editing,
                    bpm_text=bpm_txt, bpm_has_value=has_val,
                    music_text=mshow, has_music=bool(mp),
                    bpm_hot=unlocked and self._hover == ("custom_bpm", i),
                    music_hot=unlocked and self._hover == ("custom_music", i),
                    music_open=unlocked and self._custom_music_drop == i,
                )
                if unlocked:
                    self._hits.append((diy_bpm_rect(L["diy_rows"], i), "custom_bpm", i))
                    self._hits.append((diy_music_rect(L["diy_rows"], i), "custom_music", i))

        # 6) 声波律动：独立分区（实时预览 + 6 张可视图样卡）
        self._section_header(p, "声波律动", L["sw_title"], 6, 6, t)
        if not self._folded[6]:
            draw_text(p, QRectF(310, L["sw_title"], 252, 15),
                      f"当前：{soundwave_name(self.cfg.soundwave_style)}", 10.0,
                      rgb(132, 160, 194), families=["Microsoft YaHei UI"],
                      align=Qt.AlignRight | Qt.AlignVCenter)
            self._paint_wave_section(p, L, t, draw=draw_wave, record_hits=True)

        # 7) 底色样式：声波律动下方（实时预览 + 不透明度管理 + 6 张纹样卡）
        self._section_header(p, "底色样式", L["bp_title"], 7, 7, t)
        if not self._folded[7]:
            draw_text(p, QRectF(300, L["bp_title"], 262, 15),
                      f"当前：{base_pattern_name(self.cfg.base_style)} · 不透明度 {int(self.cfg.base_opacity)}%",
                      10.0, rgb(132, 160, 194), families=["Microsoft YaHei UI"],
                      align=Qt.AlignRight | Qt.AlignVCenter, elide=True)
            self._paint_base_pattern_section(p, L, t)

        # 8) 提线木偶
        self._section_header(p, "提线木偶", L["puppet_title"], 5, 1, t)
        pr = QRectF(30, L["puppet_row"], 560, 50)
        hot = self._hover == "hotkey"
        draw_chamfer_glass(p, pr, 7.0, 42 if (hot or self._hotkey_capture) else 28,
                           rgb(130, 190, 240, 130) if (hot or self._hotkey_capture) else rgb(120, 170, 226, 90),
                           1.0, False)
        draw_text(p, QRectF(pr.x() + 14, pr.y() + 5, 380, 18), "音乐暂停 / 继续", 12.0, rgb(238, 246, 255),
                  bold=True, families=["Microsoft YaHei UI"])
        draw_text(p, QRectF(pr.x() + 14, pr.y() + 24, 384, 16),
                  "请按下新的快捷键（需含 Ctrl / Alt / Shift，Esc 取消）" if self._hotkey_capture
                  else "全局快捷键（播放中随时暂停 / 继续当前 BGM）", 10.0, rgb(142, 166, 198),
                  families=["Microsoft YaHei UI"])
        kr = QRectF(430, pr.y() + 11, 146, 28)
        draw_chamfer_glass(p, kr, 6.0, 44, rgb(140, 210, 255, 170) if self._hotkey_capture
                           else rgb(130, 190, 240, 120), 1.0, False)
        draw_text(p, kr, "按下快捷键…" if self._hotkey_capture else (self.cfg.hotkey or "Ctrl+Alt+P"),
                  11.0, rgb(214, 236, 255), bold=True, families=["Segoe UI"], align=Qt.AlignCenter)
        self._hits.append((pr, "hotkey", None))

        # 9) 设备名称：直接编辑（无齿轮）+ 圆点显隐 / 颜色
        self._section_header(p, "设备名称", L["dev_title"], 8, 8, t)
        if not self._folded[8]:
            self._paint_device_section(p, L, t)

        # 10) 辅助窗口外观：独立配置，只控制主面板以外的普通辅助窗口
        self._section_header(p, "辅助窗口外观", L["aux_title"], 9, 9, t)
        if not self._folded[9]:
            self._paint_aux_section(p, L)

    def _paint_aux_section(self, p: QPainter, L: dict) -> None:
        from .hud_paint import draw_text_hud as draw_text
        cfg = self._aux_cfg
        sy = float(L["aux_style_y"])
        for i, key in enumerate(STYLE_ORDER):
            r = QRectF(30.0 + i * 140.0, sy, 134.0, 28.0)
            draw_chip(p, r, STYLE_LABELS[key], cfg.style == key, self._hover == ("aux_style", key))
            self._hits.append((r, "aux_style", key))
        cy = float(L["aux_colors_y"])
        rbg = QRectF(30.0, cy, 268.0, 52.0)
        rbd = QRectF(322.0, cy, 268.0, 52.0)
        draw_swatch(p, rbg, qcolor(cfg.bg_color), "辅助窗口背景色", True,
                    self._hover == ("aux_color", "bg"), show_pill=True, hash_prefix=True)
        draw_swatch(p, rbd, qcolor(cfg.border_color), "边框颜色", bool(cfg.border_on),
                    self._hover == ("aux_color", "border"), show_pill=True, hash_prefix=True)
        self._hits.append((rbg, "aux_color", "bg"))
        self._hits.append((rbd, "aux_color", "border"))

        qy = float(L["aux_quick_y"])
        r_reset_c = QRectF(30.0, qy, 128.0, 26.0)
        r_border = QRectF(164.0, qy, 128.0, 26.0)
        draw_chip(p, r_reset_c, "恢复默认颜色", False, self._hover == ("aux_reset", "color"))
        draw_chip(p, r_border, "显示边框", bool(cfg.border_on), self._hover == ("aux_toggle", "border"))
        draw_text(p, QRectF(304.0, qy, 286.0, 26.0), "仅作用于辅助窗口，主面板不变", 9.0,
                  rgb(120, 142, 174), families=["Microsoft YaHei UI"],
                  align=Qt.AlignRight | Qt.AlignVCenter)
        self._hits.append((r_reset_c, "aux_reset", "color"))
        self._hits.append((r_border, "aux_toggle", "border"))

        rows = (
            ("bg_opacity", "aux_bgop_y", "背景不透明度", int(cfg.bg_opacity), 50, 100, "%"),
            ("border_opacity", "aux_bdop_y", "边框不透明度", int(cfg.border_opacity), 0, 100, "%"),
            ("border_width", "aux_bdwidth_y", "边框粗细", int(cfg.border_width), 1, 4, "px"),
            ("radius", "aux_radius_y", "圆角", int(cfg.radius), 0, 24, "px"),
        )
        for name, key, label, val, lo, hi, suffix in rows:
            y = float(L[key])
            self._paint_aux_slider(p, y, label, val, lo, hi, suffix)
            self._hits.append((QRectF(30.0, y, 560.0, 28.0), "aux_slider", name))

        r_shadow = QRectF(30.0, float(L["aux_shadow_y"]), 152.0, 26.0)
        draw_chip(p, r_shadow, "启用阴影", bool(cfg.shadow_on), self._hover == ("aux_toggle", "shadow"))
        self._hits.append((r_shadow, "aux_toggle", "shadow"))
        for name, key, label, val, lo, hi, suffix in (
            ("shadow_strength", "aux_shstrength_y", "阴影强度", int(cfg.shadow_strength), 0, 100, "%"),
            ("shadow_blur", "aux_shblur_y", "阴影模糊程度", int(cfg.shadow_blur), 0, 40, "px"),
        ):
            y = float(L[key])
            self._paint_aux_slider(p, y, label, val, lo, hi, suffix)
            self._hits.append((QRectF(30.0, y, 560.0, 28.0), "aux_slider", name))

        ry = float(L["aux_reset_y"])
        rdef = QRectF(30.0, ry, 186.0, 30.0)
        draw_holo_button(p, rdef, "恢复默认（仅辅助窗口）", False, self._hover == "auxreset")
        self._hits.append((rdef, "auxreset", None))
        draw_text(p, QRectF(228.0, ry, 362.0, 30.0),
                  "只重置辅助窗口背景 / 边框 / 圆角 / 阴影，不影响主界面", 9.0,
                  rgb(120, 142, 174), families=["Microsoft YaHei UI"],
                  align=Qt.AlignRight | Qt.AlignVCenter)

    def _paint_aux_slider(self, p: QPainter, y: float, label: str, value: int,
                          lo: int, hi: int, suffix: str) -> None:
        from .hud_paint import draw_text_hud as draw_text
        draw_text(p, QRectF(30, y, 240, 14), label, 10.0, rgb(150, 180, 214),
                  families=["Microsoft YaHei UI"])
        draw_text(p, QRectF(440, y, 150, 14), f"{int(round(value))}{suffix}", 10.0, rgb(196, 228, 255),
                  families=["Microsoft YaHei UI"], align=Qt.AlignRight | Qt.AlignVCenter)
        span = max(1.0, float(hi - lo))
        frac = max(0.0, min(1.0, (float(value) - float(lo)) / span))
        track = QRectF(30, y + 19, 560, 4)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(150, 210, 245, 24))
        p.drawPath(rounded_path(track, 1.5))
        fill = QRectF(30, y + 19, max(2.0, 560 * frac), 4)
        p.setBrush(lin_grad(fill, [(0.0, rgb(56, 232, 255, 205)), (1.0, rgb(244, 114, 182, 195))], 0.0))
        p.drawPath(rounded_path(fill, 1.5))
        kx = 30 + 560 * frac
        p.setBrush(rgb(56, 232, 255, 40))
        p.drawEllipse(QPointF(kx, y + 21), 7.0, 7.0)
        p.setBrush(rgb(244, 250, 255))
        p.drawEllipse(QPointF(kx, y + 21), 3.6, 3.6)
        p.restore()

    def _paint_base_pattern_section(self, p: QPainter, L: dict, t: float) -> None:
        """底色样式分区内容：实时预览条 + 不透明度滑杆 + 3×2 纹样卡（静态矢量，写入背景缓存）。"""
        style = max(0, min(BASE_PATTERN_COUNT - 1, int(getattr(self.cfg, "base_style", 0) or 0)))
        pct = max(0, min(100, int(getattr(self.cfg, "base_opacity", 30) or 0)))
        pv = QRectF(30.0, float(L["bp_preview"]), 560.0, 74.0)
        path = rounded_path(pv, 10.0)
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        p.fillRect(pv, rgb(10, 16, 30, 36))
        paint_base_pattern(p, pv, style, pct / 100.0)
        p.restore()
        p.save()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgb(140, 224, 255, 44), 0.9))
        p.drawPath(path)
        p.restore()
        draw_text(p, QRectF(pv.right() - 108.0, pv.y() + 5.0, 98.0, 14.0),
                  "实时预览", 8.2, rgb(156, 202, 232, 170),
                  families=["Microsoft YaHei UI"], align=Qt.AlignRight | Qt.AlignVCenter)

        # 不透明度滑杆（0%–100%，拖动时写入 cfg.base_opacity 并实时刷新主窗与预览）
        oy = float(L["bp_opacity_y"])
        draw_text(p, QRectF(30.0, oy, 96.0, 26.0), "不透明度", 11.0, rgb(210, 226, 246),
                  bold=True, families=["Microsoft YaHei UI"], align=Qt.AlignLeft | Qt.AlignVCenter)
        tr = self._bp_track_rect(L)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(26, 40, 72, 210))
        p.drawRoundedRect(tr, tr.height() / 2.0, tr.height() / 2.0)
        fill_w = tr.width() * pct / 100.0
        if fill_w > 0.0:
            fr = QRectF(tr.x(), tr.y(), max(tr.height(), fill_w), tr.height())
            p.setBrush(lin_grad(fr, [(0.0, rgb(56, 232, 255)), (1.0, rgb(244, 114, 182))], 0.0))
            p.drawRoundedRect(fr, tr.height() / 2.0, tr.height() / 2.0)
        kx = tr.x() + fill_w
        ky = tr.center().y()
        p.setBrush(rgb(56, 232, 255, 54))
        p.drawEllipse(QPointF(kx, ky), 8.6, 8.6)
        p.setBrush(rgb(240, 252, 255, 250))
        p.drawEllipse(QPointF(kx, ky), 4.6, 4.6)
        p.restore()
        draw_text(p, QRectF(520.0, oy, 70.0, 26.0), f"{pct}%", 11.0, rgb(190, 244, 255),
                  bold=True, families=["Segoe UI"], align=Qt.AlignRight | Qt.AlignVCenter)
        self._hits.append((QRectF(30.0, oy, 560.0, 26.0), "bp_opacity", None))

        # 3×2 纹样卡
        cards_y = float(L["bp_cards"])
        for i in range(BASE_PATTERN_COUNT):
            r = QRectF(30.0 + (i % 3) * 192.0, cards_y + (i // 3) * 68.0, 176.0, 60.0)
            selected = style == i
            hot = self._hover == ("basestyle", i)
            cpath = draw_soft_card(p, r, selected=selected, hot=hot, radius=8.0, fill_a=16)

            p.save()
            p.setClipPath(cpath, Qt.IntersectClip)
            mini = QRectF(r.x() + 4.0, r.y() + 3.0, r.width() - 8.0, r.height() - 24.0)
            p.fillRect(mini, rgb(10, 16, 30, 46))
            # 缩略图固定用较高不透明度，保证 6 种纹样形态清晰可辨（实际叠加仍由上方滑杆控制）
            paint_base_pattern(p, mini, i, max(0.88, pct / 100.0))
            p.setPen(QPen(rgb(150, 210, 245, 22), 0.7))
            p.drawLine(QPointF(r.x() + 10.0, r.bottom() - 21.0),
                       QPointF(r.right() - 10.0, r.bottom() - 21.0))
            p.restore()

            draw_text(p, QRectF(r.x() + 11.0, r.bottom() - 20.0, r.width() - 34.0, 17.0),
                      base_pattern_name(i), 10.0,
                      rgb(240, 249, 255) if selected else rgb(174, 196, 224),
                      bold=selected, families=["Microsoft YaHei UI"],
                      align=Qt.AlignLeft | Qt.AlignVCenter)
            if selected:
                p.save()
                p.setPen(Qt.NoPen)
                cx, cy = r.right() - 14.0, r.y() + 11.0
                p.setBrush(rgb(56, 232, 255, 46))
                p.drawEllipse(QPointF(cx, cy), 4.6, 4.6)
                p.setBrush(rgb(140, 246, 255, 238))
                p.drawEllipse(QPointF(cx, cy), 2.2, 2.2)
                p.restore()
            self._hits.append((r, "basestyle", i))

    def _paint_device_section(self, p: QPainter, L: dict, t: float) -> None:
        """设备名称分区：名称直接编辑框占位行 + 状态圆点显隐 + 圆点颜色。"""
        # 名称行（QLineEdit 作为子控件叠在 x=118..418 区域）
        nr = QRectF(30.0, float(L["dev_name_row"]), 560.0, 44.0)
        n_hot = self._hover == ("dev_edit", None)
        draw_chamfer_glass(p, nr, 7.0, 42 if n_hot else 28,
                           rgb(130, 190, 240, 130) if n_hot else rgb(120, 170, 226, 90),
                           1.0, False)
        draw_text(p, QRectF(nr.x() + 14.0, nr.y(), 96.0, nr.height()), "设备名称", 12.0,
                  rgb(238, 246, 255), bold=True, families=["Microsoft YaHei UI"],
                  align=Qt.AlignLeft | Qt.AlignVCenter)
        hint = "留空则只保留状态圆点" if self.cfg.device_name_custom else "跟随当前设备，可直接修改"
        draw_text(p, QRectF(426.0, nr.y(), 152.0, nr.height()), hint, 9.2, rgb(142, 166, 198),
                  families=["Microsoft YaHei UI"], align=Qt.AlignRight | Qt.AlignVCenter, elide=True)
        self._hits.append((nr, "dev_edit", None))

        # 状态圆点开关
        dr = QRectF(30.0, float(L["dev_dot_row"]), 560.0, 40.0)
        show_dot = bool(getattr(self.cfg, "dot_show", True))
        draw_toggle_row(p, dr, "状态圆点", "显示" if show_dot else "隐藏", show_dot,
                        self._hover == ("dot_show", None), t)
        self._hits.append((dr, "dot_show", None))

        # 圆点颜色：6 个预设色点 + 自选颜色 + 当前 HEX
        cr = QRectF(30.0, float(L["dev_color_row"]), 560.0, 44.0)
        draw_chamfer_glass(p, cr, 7.0, 26, rgb(120, 170, 226, 84), 1.0, False)
        draw_text(p, QRectF(cr.x() + 14.0, cr.y(), 96.0, cr.height()), "圆点颜色", 12.0,
                  rgb(238, 246, 255), bold=True, families=["Microsoft YaHei UI"],
                  align=Qt.AlignLeft | Qt.AlignVCenter)
        cur_hex = str(getattr(self.cfg, "dot_color", "FF35D07F") or "FF35D07F").upper()
        presets = {h for h, _n in DOT_COLOR_PRESETS}
        cy = cr.center().y()
        for i, (hexv, _name) in enumerate(DOT_COLOR_PRESETS):
            cx = 132.0 + i * 32.0
            swr = QRectF(cx - 13.0, cy - 13.0, 26.0, 26.0)
            selected = cur_hex == hexv
            hot = self._hover == ("dotcolor", hexv)
            p.save()
            p.setPen(Qt.NoPen)
            if selected or hot:
                p.setBrush(rgb(56, 232, 255, 110) if selected else rgb(160, 220, 255, 70))
                p.drawEllipse(QPointF(cx, cy), 12.5, 12.5)
            p.setPen(QPen(rgb(6, 12, 26, 220), 1.2))
            p.setBrush(qcolor(hexv))
            p.drawEllipse(QPointF(cx, cy), 8.2, 8.2)
            if selected:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(rgb(235, 252, 255, 245), 1.3))
                p.drawEllipse(QPointF(cx, cy), 10.6, 10.6)
            p.restore()
            self._hits.append((swr, "dotcolor", hexv))

        chip = QRectF(338.0, cr.y() + 9.0, 92.0, 26.0)
        custom_active = cur_hex not in presets
        chip_hot = self._hover == ("dotcustom", None)
        draw_chamfer_glass(p, chip, 6.0, 46 if (custom_active or chip_hot) else 30,
                           rgb(56, 232, 255, 190) if custom_active
                           else (rgb(130, 190, 240, 140) if chip_hot else rgb(120, 170, 226, 90)),
                           1.0, False)
        draw_text(p, chip, "自选颜色", 10.2,
                  rgb(214, 242, 255) if custom_active else rgb(190, 214, 238),
                  bold=custom_active, families=["Microsoft YaHei UI"], align=Qt.AlignCenter)
        self._hits.append((chip, "dotcustom", None))
        draw_text(p, QRectF(438.0, cr.y(), 138.0, cr.height()), f"#{cur_hex[-6:]}", 10.5,
                  rgb(166, 206, 236), families=["Consolas", "Segoe UI"],
                  align=Qt.AlignRight | Qt.AlignVCenter)

    def _paint_slider(self, p: QPainter, y: float, label: str, value: float, maxv: float,
                      suffix: str = "°") -> None:
        from .hud_paint import draw_text_hud as draw_text
        draw_text(p, QRectF(30, y, 240, 14), label, 10.0, rgb(150, 180, 214),
                  families=["Microsoft YaHei UI"])
        draw_text(p, QRectF(440, y, 150, 14), f"{int(round(value))}{suffix}", 10.0, rgb(196, 228, 255),
                  families=["Microsoft YaHei UI"], align=Qt.AlignRight | Qt.AlignVCenter)
        frac = max(0.0, min(1.0, value / maxv))
        track = QRectF(30, y + 19, 560, 4)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(150, 210, 245, 24))
        p.drawPath(rounded_path(track, 1.5))
        fill = QRectF(30, y + 19, max(2.0, 560 * frac), 4)
        p.setBrush(lin_grad(fill, [(0.0, rgb(56, 232, 255, 205)), (1.0, rgb(244, 114, 182, 195))], 0.0))
        p.drawPath(rounded_path(fill, 1.5))
        kx = 30 + 560 * frac
        p.setBrush(rgb(56, 232, 255, 40))
        p.drawEllipse(QPointF(kx, y + 21), 7.0, 7.0)
        p.setBrush(rgb(244, 250, 255))
        p.drawEllipse(QPointF(kx, y + 21), 3.6, 3.6)
        p.restore()

    def _paint_wave_section(self, p: QPainter, L: dict, t: float, *,
                            draw: bool = True, record_hits: bool = True) -> None:
        """声波律动分区内容：上方实时预览条 + 下方 3×2 样式卡（支持动态局部刷新）。"""
        style = max(0, min(SOUNDWAVE_COUNT - 1, int(getattr(self.cfg, "soundwave_style", 0) or 0)))
        cards_y = float(L["sw_cards"])
        cards = [
            (i, QRectF(30.0 + (i % 3) * 192.0, cards_y + (i // 3) * 68.0, 176.0, 60.0))
            for i in range(SOUNDWAVE_COUNT)
        ]
        if draw:
            pv = QRectF(30.0, float(L["sw_preview"]), 560.0, 74.0)
            path = rounded_path(pv, 10.0)
            p.save()
            p.setClipPath(path, Qt.IntersectClip)
            p.fillRect(pv, rgb(10, 16, 30, 38))
            paint_soundwave(p, pv.adjusted(14.0, 6.0, -14.0, -6.0), style, t, True)
            p.restore()
            p.save()
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(rgb(140, 224, 255, 44), 0.9))
            p.drawPath(path)
            p.restore()
            draw_text(p, QRectF(pv.right() - 108.0, pv.y() + 5.0, 98.0, 14.0),
                      "实时预览", 8.2, rgb(156, 202, 232, 170),
                      families=["Microsoft YaHei UI"], align=Qt.AlignRight | Qt.AlignVCenter)

            for i, r in cards:
                selected = style == i
                hot = self._hover == ("soundwave", i)
                cpath = draw_soft_card(p, r, selected=selected, hot=hot, radius=8.0, fill_a=16)

                p.save()
                p.setClipPath(cpath, Qt.IntersectClip)
                wave_rect = QRectF(r.x() + 10.0, r.y() + 4.0, r.width() - 20.0, r.height() - 27.0)
                paint_soundwave(p, wave_rect, i, t + i * 0.35, True,
                                opacity=1.0 if selected else 0.82)
                p.setPen(QPen(rgb(150, 210, 245, 22), 0.7))
                p.drawLine(QPointF(r.x() + 10.0, r.bottom() - 21.0),
                           QPointF(r.right() - 10.0, r.bottom() - 21.0))
                p.restore()

                draw_text(p, QRectF(r.x() + 11.0, r.bottom() - 20.0, r.width() - 34.0, 17.0),
                          soundwave_name(i), 10.0,
                          rgb(240, 249, 255) if selected else rgb(172, 194, 222),
                          bold=selected, families=["Microsoft YaHei UI"],
                          align=Qt.AlignLeft | Qt.AlignVCenter)
                if selected:
                    p.save()
                    p.setPen(Qt.NoPen)
                    cx, cy = r.right() - 14.0, r.y() + 11.0
                    p.setBrush(rgb(56, 232, 255, 46))
                    p.drawEllipse(QPointF(cx, cy), 4.6, 4.6)
                    p.setBrush(rgb(140, 246, 255, 238))
                    p.drawEllipse(QPointF(cx, cy), 2.2, 2.2)
                    p.restore()
        if record_hits:
            for _i, r in cards:
                self._hits.append((r, "soundwave", _i))

    def _paint_font_card(self, p: QPainter, r: QRectF, idx: int, selected: bool) -> None:
        from .hud_paint import draw_text_hud as draw_text
        draw_soft_card(p, r, selected=selected, hot=False, radius=7.0, fill_a=16)
        draw_text(p, QRectF(r.x() + 12, r.y() + 4, 100, 20), font_style_name(idx), 13.4,
                  rgb(240, 250, 255) if selected else rgb(180, 202, 230), bold=selected,
                  families=font_style_families(idx))
        draw_text(p, QRectF(r.x() + 12, r.y() + 23, 160, 18), "88 BPM", 12.0,
                  qcolor(self.cfg.font1), bold=False, families=font_style_families(idx))
        if selected:
            draw_text(p, QRectF(r.right() - 34, r.y() + 5, 26, 16), "●", 10.0, rgb(125, 249, 255),
                      families=["Segoe UI"], align=Qt.AlignCenter)

    # ------------------------------------------------------------------
    # 霓虹光谱 · 数字特效（静态：小标题 / 开关 / 13 项滑杆；动态：预览 + 6 卡）
    # ------------------------------------------------------------------
    def _fx_card_rects(self, L: dict) -> list[tuple[int, QRectF]]:
        cy = float(L["fx_cards"])
        return [
            (i, QRectF(_FX_VIEW_X + i * _FX_CARD_STEP - self._fx_scroll_x, cy, _FX_CARD_W, _FX_CARD_H))
            for i in range(DIGIT_FX_COUNT)
        ]

    def _fx_scroll_track(self, L: dict) -> QRectF:
        return QRectF(_FX_VIEW_X, float(L["fx_cards"]) + _FX_CARD_H + 6.0, _FX_VIEW_W, _FX_TRACK_H)

    def _fx_scroll_thumb(self, L: dict) -> QRectF:
        track = self._fx_scroll_track(L)
        total = max(1.0, DIGIT_FX_COUNT * _FX_CARD_STEP - (_FX_CARD_STEP - _FX_CARD_W))
        tw = max(46.0, track.width() * (_FX_VIEW_W / total))
        tw = min(track.width(), tw)
        frac = (self._fx_scroll_x / _FX_SCROLL_MAX) if _FX_SCROLL_MAX > 0 else 0.0
        frac = max(0.0, min(1.0, frac))
        return QRectF(track.x() + (track.width() - tw) * frac, track.y(), tw, track.height())

    def _set_fx_scroll_from_x(self, x: float, offset: float | None = None) -> None:
        L = self._layout()
        track = self._fx_scroll_track(L)
        total = max(1.0, DIGIT_FX_COUNT * _FX_CARD_STEP - (_FX_CARD_STEP - _FX_CARD_W))
        tw = min(track.width(), max(46.0, track.width() * (_FX_VIEW_W / total)))
        avail = track.width() - tw
        if avail <= 0.0 or _FX_SCROLL_MAX <= 0.0:
            return
        off = self._fx_hscroll_offset if offset is None else offset
        tx = max(track.x(), min(float(x) - off, track.x() + avail))
        new_x = (tx - track.x()) / avail * _FX_SCROLL_MAX
        if abs(new_x - self._fx_scroll_x) < 0.5:
            return
        self._fx_scroll_x = max(0.0, min(_FX_SCROLL_MAX, new_x))
        self._invalidate()
        self.update()

    def _fx_param_rects(self, L: dict) -> list[tuple[object, QRectF]]:
        py = float(L["fx_params"])
        out: list[tuple[object, QRectF]] = []
        for idx, spec in enumerate(DIGIT_FX_PARAMS):
            col, row = idx % 2, idx // 2
            x = 30.0 + col * 290.0
            y = py + row * 36.0
            out.append((spec, QRectF(x, y, 270.0, 34.0)))
        return out

    def _paint_font_fx_static(self, p: QPainter, L: dict, t: float) -> None:
        from .hud_paint import draw_text_hud as draw_text
        style = clamp_digit_fx_value("digit_fx_style", getattr(self.cfg, "digit_fx_style", 0))
        on = bool(getattr(self.cfg, "digit_fx_on", True))
        ty = float(L["fx_title"])
        draw_section_title(p, "数字特效", 30, ty, t, 0)
        cur = digit_fx_name(style) + ("" if on else "（已关闭）")
        draw_text(p, QRectF(300, ty, 262, 15), f"当前：{cur}", 10.0, rgb(132, 160, 194),
                  families=["Microsoft YaHei UI"], align=Qt.AlignRight | Qt.AlignVCenter, elide=True)

        # 总开关
        tr = QRectF(30, float(L["fx_toggle"]), 560, 40)
        sub = (f"已开启 · 当前：{digit_fx_name(style)} · 13 项参数实时生效"
               if on else "已关闭 · 点击右侧开关启用数字特效")
        draw_toggle_row(p, tr, "数字特效", sub, on, self._hover == "fx_toggle", t)
        self._hits.append((tr, "fx_toggle", None))

        # 样式卡命中区（视觉在动态层绘制，随选择/滑杆/横向滑动框实时刷新）
        cy_cards = float(L["fx_cards"])
        fx_view = QRectF(_FX_VIEW_X, cy_cards - 2.0, _FX_VIEW_W, _FX_CARD_H + 4.0)
        for i, r in self._fx_card_rects(L):
            vis = r.intersected(fx_view)
            if vis.width() > 2.0:
                self._hits.append((vis, "fxstyle", i))
        self._hits.append((self._fx_scroll_track(L).adjusted(0, -6.0, 0, 8.0), "fxhbar", None))

        # 13 项参数滑杆（两列 × 7 行）
        for spec, r in self._fx_param_rects(L):
            val = clamp_digit_fx_value(spec.attr, getattr(self.cfg, spec.attr, spec.default))
            draw_text(p, QRectF(r.x(), r.y(), 158, 14), spec.label, 9.8, rgb(150, 180, 214),
                      families=["Microsoft YaHei UI"])
            draw_text(p, QRectF(r.x() + 160, r.y(), 110, 14), fmt_digit_fx_value(spec.attr, val),
                      9.8, rgb(196, 228, 255), families=["Microsoft YaHei UI"],
                      align=Qt.AlignRight | Qt.AlignVCenter)
            frac = (val - spec.lo) / max(1.0, float(spec.hi - spec.lo))
            frac = max(0.0, min(1.0, frac))
            track = QRectF(r.x(), r.y() + 20.0, r.width(), 4.0)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(150, 210, 245, 24))
            p.drawPath(rounded_path(track, 1.5))
            fill = QRectF(track.x(), track.y(), max(2.0, track.width() * frac), 4.0)
            p.setBrush(lin_grad(fill, [(0.0, rgb(56, 232, 255, 205)), (1.0, rgb(244, 114, 182, 195))], 0.0))
            p.drawPath(rounded_path(fill, 1.5))
            kx = track.x() + track.width() * frac
            p.setBrush(rgb(56, 232, 255, 40))
            p.drawEllipse(QPointF(kx, track.y() + 2.0), 6.4, 6.4)
            p.setBrush(rgb(244, 250, 255))
            p.drawEllipse(QPointF(kx, track.y() + 2.0), 3.4, 3.4)
            p.restore()
            self._hits.append((r, "fxparam", spec.attr))

    def _paint_font_fx_dynamic(self, p: QPainter, L: dict, t: float) -> None:
        from .hud_paint import draw_text_hud as draw_text
        style = clamp_digit_fx_value("digit_fx_style", getattr(self.cfg, "digit_fx_style", 0))
        on = bool(getattr(self.cfg, "digit_fx_on", True))

        # 实时预览条（轻量圆角雾面 + 发丝边）
        pv = QRectF(30.0, float(L["fx_preview"]), 560.0, 78.0)
        path = rounded_path(pv, 10.0)
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        p.fillRect(pv, rgb(10, 16, 30, 42))
        # 预览框内侧极淡角标
        p.setPen(QPen(rgb(160, 224, 248, 34), 0.9))
        p.drawLine(QPointF(pv.x() + 12, pv.y() + 12), QPointF(pv.x() + 30, pv.y() + 12))
        p.drawLine(QPointF(pv.right() - 30, pv.bottom() - 12), QPointF(pv.right() - 12, pv.bottom() - 12))
        dr = QRectF(pv.x() + 28.0, pv.y() + 5.0, pv.width() - 56.0, pv.height() - 12.0)
        paint_digits_preview(p, dr, "128", self.cfg, t + 0.45)
        p.restore()
        p.save()
        p.setBrush(Qt.NoBrush)
        edge_col = rgb(120, 228, 255, 58) if on else rgb(140, 168, 198, 34)
        p.setPen(QPen(edge_col, 0.9))
        p.drawPath(path)
        p.restore()
        draw_text(p, QRectF(pv.right() - 108.0, pv.y() + 5.0, 98.0, 14.0),
                  "实时预览", 8.4, rgb(138, 190, 224, 175),
                  families=["Microsoft YaHei UI"], align=Qt.AlignRight | Qt.AlignVCenter)
        badge = QRectF(pv.x() + 11.0, pv.y() + 5.0, 110.0, 14.0)
        draw_text(p, badge, "● 特效开启" if on else "○ 特效关闭", 8.4,
                  rgb(112, 242, 190, 210) if on else rgb(150, 164, 188, 190),
                  bold=True, families=["Microsoft YaHei UI"])
        desc = digit_fx_desc(style) + ("" if on else " · 当前未启用")
        draw_text(p, QRectF(pv.x() + 12.0, pv.bottom() - 18.0, pv.width() - 24.0, 14.0),
                  f"{style + 1}. {digit_fx_name(style)} · {desc}", 8.5,
                  rgb(168, 198, 232, 195), families=["Microsoft YaHei UI"],
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        # 单行横向样式卡：可拖动下方滑动框向右滑查看全部 8 种样式
        fx_view = QRectF(_FX_VIEW_X, float(L["fx_cards"]) - 2.0, _FX_VIEW_W, _FX_CARD_H + 4.0)
        p.save()
        p.setClipRect(fx_view)
        for i, r in self._fx_card_rects(L):
            if r.right() < fx_view.left() - 1.0 or r.left() > fx_view.right() + 1.0:
                continue
            selected = on and style == i
            hot = self._hover == ("fxstyle", i)
            cpath = draw_soft_card(p, r, selected=selected, hot=hot, radius=8.0, fill_a=14)

            p.save()
            p.setClipPath(cpath, Qt.IntersectClip)
            if not selected:
                p.setOpacity(0.86)
            dr = QRectF(r.x() + 10.0, r.y() + 3.0, r.width() - 20.0, r.height() - 27.0)
            paint_digits_preview(p, dr, "88", self.cfg, t + 0.3 + i * 0.37,
                                 style_override=i, on_override=True)
            p.setOpacity(1.0)
            p.setPen(QPen(rgb(150, 210, 245, 22), 0.7))
            p.drawLine(QPointF(r.x() + 10.0, r.bottom() - 21.0),
                       QPointF(r.right() - 10.0, r.bottom() - 21.0))
            p.restore()
            draw_text(p, QRectF(r.x() + 8.0, r.bottom() - 20.0, r.width() - 32.0, 17.0),
                      f"{i + 1}. {digit_fx_name(i)}", 9.8,
                      rgb(240, 250, 255) if selected else rgb(174, 196, 224),
                      bold=selected, families=["Microsoft YaHei UI"],
                      align=Qt.AlignLeft | Qt.AlignVCenter)
            if selected:
                p.save()
                p.setPen(Qt.NoPen)
                cx, cy = r.right() - 14.0, r.y() + 11.0
                p.setBrush(rgb(56, 232, 255, 46))
                p.drawEllipse(QPointF(cx, cy), 4.6, 4.6)
                p.setBrush(rgb(140, 246, 255, 238))
                p.drawEllipse(QPointF(cx, cy), 2.2, 2.2)
                p.restore()
        p.restore()

        # 下方横向滑动框（细线全息轨）
        track = self._fx_scroll_track(L)
        thumb = self._fx_scroll_thumb(L)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(150, 210, 245, 24))
        p.drawRoundedRect(track, 2.0, 2.0)
        tcy = track.center().y()
        p.setBrush(rgb(160, 214, 246, 150 if self._fx_scroll_x > 0.5 else 50))
        p.drawPolygon(QPolygonF([QPointF(track.x() - 8.0, tcy), QPointF(track.x() - 3.0, tcy - 3.0),
                                 QPointF(track.x() - 3.0, tcy + 3.0)]))
        p.setBrush(rgb(160, 214, 246, 150 if self._fx_scroll_x < _FX_SCROLL_MAX - 0.5 else 50))
        p.drawPolygon(QPolygonF([QPointF(track.right() + 5.0, tcy), QPointF(track.right() + 10.0, tcy - 3.0),
                                 QPointF(track.right() + 10.0, tcy + 3.0)]))
        g = QLinearGradient(thumb.topLeft(), thumb.bottomRight())
        g.setColorAt(0.0, rgb(56, 232, 255, 210 if self._fx_hscroll_drag else 180))
        g.setColorAt(1.0, rgb(244, 114, 182, 200 if self._fx_hscroll_drag else 170))
        p.setBrush(QBrush(g))
        p.drawRoundedRect(thumb, 3.0, 3.0)
        p.setBrush(rgb(248, 253, 255, 130))
        p.drawRoundedRect(QRectF(thumb.center().x() - 7.0, thumb.center().y() - 0.8, 14.0, 1.6), 0.8, 0.8)
        p.restore()

    def _set_fx_param_from_x(self, attr: str, x: float) -> None:
        spec = DIGIT_FX_PARAM_BY_ATTR.get(attr)
        if spec is None:
            return
        idx = next((i for i, s in enumerate(DIGIT_FX_PARAMS) if s.attr == attr), -1)
        if idx < 0:
            return
        L = self._layout()
        if "fx_params" not in L:
            return
        col = idx % 2
        tx = 30.0 + col * 290.0
        frac = max(0.0, min(1.0, (float(x) - tx) / 270.0))
        val = int(round(spec.lo + frac * (spec.hi - spec.lo)))
        val = max(spec.lo, min(spec.hi, val))
        if int(getattr(self.cfg, attr, spec.default)) == val:
            return
        setattr(self.cfg, attr, val)
        self._emit()

    # ------------------------------------------------------------------
    # 鼠标 / 键盘 / 滚轮
    # ------------------------------------------------------------------
    def _hit_at(self, pos: QPointF):
        # 底部按钮是视口坐标；正文命中区来自离屏缓存（滚动内容坐标），需要加回 scroll_y
        p = QPointF(pos)
        if self._view_zone >= 0:
            return None
        if _RGEAR.contains(p):
            return "global", None, _RGEAR
        if _RCLOSE.contains(p):
            return "close", None, _RCLOSE
        if self._content_dirty or self._content_pix is None:
            self._render_content_cache()
        in_body = _BODY_TOP <= pos.y() <= _BODY_BOTTOM
        p_body = QPointF(pos.x(), pos.y() + self._scroll_y)
        if self._zone_drop_open and not self._folded[4]:
            for rect, action, arg in reversed(self._hits):
                if action in ("zone_toggle", "zone_view", "zone_loop") and in_body and rect.contains(p_body):
                    return action, arg, rect
            return None
        if self._custom_music_drop >= 0 and not self._folded[4]:
            for rect, action, arg in reversed(self._hits):
                if action == "custom_music_pick" and in_body and rect.contains(p_body):
                    return action, arg, rect
            return None
        for rect, action in ((_RDEF, "def"), (_RGLOBAL, "global"), (_RCANCEL, "cancel"), (_ROK, "ok")):
            if rect.contains(p):
                return action, None, rect
        for rect, action, arg in reversed(self._hits):
            if in_body and rect.contains(p_body):
                return action, arg, rect
        return None

    def _set_angle_from_x(self, attr: str, x: float) -> None:
        frac = max(0.0, min(0.9999, (x - 30.0) / 560.0))
        setattr(self.cfg, attr, int(round(frac * 360.0)))
        self._emit()

    def _set_bg_opacity_from_x(self, x: float) -> None:
        frac = max(0.0, min(1.0, (x - 30.0) / 560.0))
        pct = int(round(frac * 100.0))
        if int(getattr(self.cfg, "bg_opacity", 100)) == pct:
            return
        self.cfg.bg_opacity = pct
        self._emit()
        if self.isVisible():
            self._sync_acrylic()

    def _set_brightness_from_x(self, x: float) -> None:
        """全局亮度滑杆：0..200%，拖动即写草稿并经 _emit → update_preview 实时压暗/提亮已勾选页面。"""
        frac = max(0.0, min(1.0, (x - 30.0) / 560.0))
        pct = int(round(frac * 200.0))
        if int(getattr(self.cfg, "brightness", 100)) == pct:
            return
        self.cfg.brightness = pct
        self._emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        if self._guard_child_open():
            return
        self._dev_edit.clearFocus()
        self._fx_param_drag = None
        self._angle_drag = None
        self._bg_opacity_drag = False
        self._brightness_drag = False
        self._fx_hscroll_drag = False
        self._aux_drag = None
        pos = event.position()
        if self._hotkey_capture:
            self._hotkey_capture = False  # C# OnMouseDown：点击别处取消热键录制
        if self._view_zone >= 0:
            self._view_zone = -1
            self._hover = None
            self.update()
            return
        # 点击 BPM 输入框之外提交编辑（C# DrawContent OnMouseDown 2678）
        if self._custom_edit_row >= 0 and not self._folded[4]:
            y0 = self._layout()["diy_rows"]
            br = diy_bpm_rect(y0, self._custom_edit_row)
            p_body = QPointF(pos.x(), pos.y() + self._scroll_y)
            if not br.contains(p_body):
                self._commit_custom_bpm_edit()
        if self._custom_music_drop >= 0 and not self._folded[4]:
            h = self._hit_at(pos)
            if h is not None and h[0] == "custom_music_pick":
                self._activate(h[0], h[1])
            else:
                self._close_custom_music_drop()
            return
        if self._zone_drop_open and not self._folded[4]:
            h = self._hit_at(pos)
            if h is not None:
                action, arg, _rect = h
                if action == "close":
                    self._activate("close", None)
                else:
                    self._activate(action, arg)
            else:
                self._close_zone_drop()
            return
        h = self._hit_at(pos)
        if h is not None:
            action, arg, rect = h
            if action in ("bgangle", "fontangle"):
                self._angle_drag = action
                self._set_angle_from_x(action, pos.x())
            elif action == "fxhbar":
                L = self._layout()
                track = self._fx_scroll_track(L)
                thumb = self._fx_scroll_thumb(L)
                y_body = pos.y() + self._scroll_y
                on_thumb = (abs(y_body - track.center().y()) <= 12.0
                            and thumb.x() <= pos.x() <= thumb.right())
                if on_thumb:
                    self._fx_hscroll_offset = pos.x() - thumb.x()
                else:
                    self._fx_hscroll_offset = thumb.width() / 2.0
                    self._set_fx_scroll_from_x(pos.x())
                self._fx_hscroll_drag = True
            elif action == "bgopacity":
                self._bg_opacity_drag = True
                self._set_bg_opacity_from_x(pos.x())
            elif action == "brightness":
                self._brightness_drag = True
                self._set_brightness_from_x(pos.x())
            elif action == "bp_opacity":
                self._bp_dragging = True
                self._set_bp_opacity_from_x(pos.x())
            elif action == "fxparam":
                self._fx_param_drag = str(arg)
                self._set_fx_param_from_x(str(arg), pos.x())
            elif action == "aux_slider":
                self._aux_drag = str(arg)
                self._set_aux_slider_from_x(str(arg), pos.x())
            else:
                self._activate(action, arg)
            return
        if pos.y() < 52:
            self._drag = True
            self._drag_off = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        elif pos.y() > _BODY_TOP and pos.y() < _BODY_BOTTOM:
            # 点击内容区空白：若落在角度条/未注册卡片不处理
            pass

    def _activate(self, action: str, arg) -> None:
        if action == "def":
            self._restore_defaults()
        elif action == "cancel":
            self.reject()
        elif action == "global":
            self._open_global_presets()
        elif action == "close":
            self.close()
        elif action == "prev":
            self._toggle_preview()
        elif action == "ok":
            self._save()
        elif action == "fold":
            self._toggle_fold(int(arg))
        elif action == "gear":
            self._open_module_settings(int(arg))
        elif action == "bgstyle":
            self.cfg.mode = "color"
            self.cfg.bgstyle = int(arg)
            self._emit()
        elif action == "bgmode":
            new_mode = str(arg)
            if new_mode == "image" and not self.cfg.image:
                # 未选图时取消文件选择则保持原模式
                self._pick_background_image()
            else:
                self.cfg.mode = new_mode
                self._emit()
        elif action == "bgimg":
            self._pick_background_image()
        elif action == "sw":
            self._pick_color(str(arg))
        elif action == "heart":
            self._set_heart(str(arg))
        elif action == "pickheart":
            self._pick_heart_image()
        elif action == "resetheart":
            self._set_heart("")
        elif action == "fontstyle":
            self._set_fontstyle(int(arg))
        elif action == "heartpage":
            self._heart_page = 1 - self._heart_page
            self._invalidate()
            self.update()
        elif action == "music":
            if self._zone_enabled(int(arg)):
                self._pick_music("zone_music", int(arg))
        elif action == "music_drop":
            self._toggle_zone_drop()
        elif action == "zone_view":
            self._zone_drop_open = False
            self._view_zone = max(0, min(4, int(arg)))
            self._hover = None
            self._invalidate()
            self.update()
        elif action == "zone_loop":
            self._toggle_zone_loop(int(arg))
        elif action == "zone_toggle":
            idx = int(arg)
            cur = bool(self.cfg.zone_on[idx]) if idx < len(self.cfg.zone_on) else True
            self._set_zone_on(idx, not cur)
        elif action in ("bgangle", "fontangle"):
            pass  # 由 mousePress/mouseMove 按 x 坐标直接设置并支持拖动
        elif action == "bgopacity":
            pass  # 由 mousePress/mouseMove 按 x 坐标直接设置并支持拖动
        elif action == "brightness":
            pass  # 由 mousePress/mouseMove 按 x 坐标直接设置并支持拖动（全局亮度）
        elif action == "framestyle":
            self.cfg.frame_style = max(0, min(FRAME_STYLE_COUNT - 1, int(arg)))
            self.cfg.frame_on = True
            self._emit()
        elif action == "fxhbar":
            pass  # 由 mousePress/mouseMove 横向拖动滑动框
        elif action == "tog_decor":
            # 仅翻转总开关：关闭只隐藏，开启只恢复此前已选模块；绝不改写 decor_on 选择集合
            self.cfg.decor = not bool(self.cfg.decor)
            self._emit()
        elif action == "decor":
            self._toggle_decor(int(arg))
        elif action == "hotkey":
            self._hotkey_capture = True
            self._hover = None
            self.update()
        elif action == "wave":
            self.cfg.wave = int(arg)
            self._emit()
        elif action == "soundwave":
            self.cfg.soundwave_style = max(0, min(SOUNDWAVE_COUNT - 1, int(arg)))
            self._emit()
        elif action == "basestyle":
            self.cfg.base_style = max(0, min(BASE_PATTERN_COUNT - 1, int(arg)))
            self._emit()
        elif action == "bp_opacity":
            pass  # 由 mousePress/mouseMove 按 x 坐标直接设置
        elif action == "fx_toggle":
            self.cfg.digit_fx_on = not bool(getattr(self.cfg, "digit_fx_on", True))
            self._emit()
        elif action == "fxstyle":
            self.cfg.digit_fx_style = max(0, min(DIGIT_FX_COUNT - 1, int(arg)))
            # 点选样式卡即启用该特效，避免开关关闭时点了没反应
            self.cfg.digit_fx_on = True
            self._emit()
        elif action == "fxparam":
            pass  # 由 mousePress/mouseMove 按 x 坐标直接设置
        elif action == "dev_edit":
            if not self._has_open_child():
                self._sync_dev_edit_geometry()
                self._dev_edit.show()
                self._dev_edit.setFocus()
                self._dev_edit.selectAll()
        elif action == "dot_show":
            self.cfg.dot_show = not bool(getattr(self.cfg, "dot_show", True))
            self._emit()
        elif action == "dotcolor":
            self.cfg.dot_color = str(arg).upper()
            self._emit()
        elif action == "dotcustom":
            self._pick_color("dot_color")
        elif action == "tier":
            self._select_preview_zone(int(arg))
        elif action == "tiersw":
            idx = int(arg)
            self._set_zone_on(idx, not self._zone_enabled(idx))
        elif action == "tier_all":
            for i in range(5):
                self.cfg.zone_on[i] = bool(arg)
            self._stop_preview_if_disabled()
            self._emit()
        elif action == "music_logic":
            self._open_music_logic()
        elif action == "tog_engine":
            self.cfg.engine = not bool(self.cfg.engine)
            self._emit()
        elif action == "custom_bpm":
            if self._custom_unlocked():
                self._begin_custom_bpm_edit(int(arg))
        elif action == "custom_music":
            if self._custom_unlocked():
                self._toggle_custom_music_drop(int(arg))
        elif action == "custom_music_pick":
            row, mi = arg
            self._pick_custom_music(int(row), int(mi))
        elif action == "aux_style":
            key = str(arg)
            if key == "custom":
                self._aux_cfg.style = "custom"
            else:
                self._aux_cfg = self._aux_cfg.apply_style(key)
            self._apply_aux_draft()
        elif action == "aux_color":
            self._pick_aux_color(str(arg))
        elif action == "aux_toggle":
            if str(arg) == "border":
                self._aux_cfg.border_on = not bool(self._aux_cfg.border_on)
            elif str(arg) == "shadow":
                self._aux_cfg.shadow_on = not bool(self._aux_cfg.shadow_on)
            self._apply_aux_draft()
        elif action == "aux_reset":
            if str(arg) == "color":
                self._aux_cfg.bg_color = self._aux_cfg.default_bg_color()
                self._apply_aux_draft()
        elif action == "auxreset":
            self._reset_aux_defaults()
        elif action == "aux_slider":
            pass  # 由 mousePress/mouseMove 按 x 坐标直接设置并支持拖动

    def active_child(self):
        """当前最上层可见的设置子窗口（模块设置窗 / 音乐播放逻辑窗）。"""
        md = self._music_dialog
        if md is not None:
            try:
                if md.isVisible():
                    return md
            except RuntimeError:
                self._music_dialog = None
        for dlg in reversed(list(self._module_dialogs.values())):
            try:
                if dlg is not None and dlg.isVisible():
                    return dlg
            except RuntimeError:
                continue
        return None

    def _has_open_child(self) -> bool:
        return self.active_child() is not None or bool(self._music_fallback_open)

    def _guard_child_open(self) -> bool:
        """子设置窗打开时锁住父设置页（最子页面优先，关闭子窗后才能继续操作父页）。"""
        if not self._has_open_child():
            return False
        self._sync_dev_edit_geometry()
        ch = self.active_child()
        if ch is not None:
            try:
                ch.raise_()
                ch.activateWindow()
            except RuntimeError:
                pass
        self._show_child_hint("请先关闭当前子设置窗口")
        return True

    def _show_child_hint(self, text: str) -> None:
        self._child_hint_text = text
        self._child_hint_until = time.monotonic() + 1.7
        self.update()
        QTimer.singleShot(1750, self._clear_child_hint)

    def _clear_child_hint(self) -> None:
        self._child_hint_until = 0.0
        self.update()

    def _forget_music_dialog(self, dlg=None) -> None:
        if self._music_dialog is dlg or dlg is None:
            self._music_dialog = None
        self._music_fallback_open = False
        self._sync_dev_edit_geometry()

    def _open_music_logic(self) -> None:
        if self._guard_child_open():
            return
        self._zone_drop_open = False
        self._view_zone = -1
        self._invalidate()
        fn = getattr(self.window, "open_music_logic", None)
        if callable(fn):
            res = fn()
            if res is not None and hasattr(res, "finished"):
                self._music_dialog = res
                self._music_fallback_open = False
                try:
                    res.finished.connect(lambda *_a, d=res: self._forget_music_dialog(d))
                except Exception:
                    pass
            else:
                # 兼容测试桩/旧回调：没有可跟踪的窗口对象时按“已打开”处理
                self._music_fallback_open = True
        self._sync_dev_edit_geometry()

    # ------------------------------------------------------------------
    # 分区独立设置窗口（幻域投影 / 灵魂同步率 / 霓虹光谱 / 神经链路）
    # ------------------------------------------------------------------
    def secondary_windows(self) -> list:
        """当前仍存活的模块设置子窗口（用于弹窗定位找最右侧锚点）。"""
        out = []
        for dlg in list(self._module_dialogs.values()):
            try:
                if dlg is not None and dlg.isVisible():
                    out.append(dlg)
            except RuntimeError:
                continue
        return out

    def _close_modules_only(self) -> None:
        for dlg in list(self._module_dialogs.values()):
            try:
                dlg.close()
            except RuntimeError:
                pass
        self._module_dialogs.clear()

    def _close_other_module_dialogs(self, keep_idx: int) -> None:
        """只保留 keep_idx 对应的模块窗，关闭其余模块窗与音乐播放逻辑窗。"""
        for i, dlg in list(self._module_dialogs.items()):
            if i == keep_idx:
                continue
            try:
                dlg.close()
            except RuntimeError:
                pass
            if self._module_dialogs.get(i) is dlg:
                self._module_dialogs.pop(i, None)
        self._close_music_logic_window()

    def _close_module_dialogs(self) -> None:
        self._close_modules_only()
        self._close_music_logic_window()

    def _close_music_logic_window(self) -> None:
        self._music_dialog = None
        self._music_fallback_open = False
        fn = getattr(self.window, "close_music_logic", None)
        if callable(fn):
            try:
                fn()
            except Exception:
                pass
        self._sync_dev_edit_geometry()

    def _forget_module_dialog(self, idx: int, dlg) -> None:
        if self._module_dialogs.get(idx) is dlg:
            self._module_dialogs.pop(idx, None)
        self._sync_dev_edit_geometry()

    def _open_module_settings(self, idx: int) -> None:
        if idx in (5, 8):
            return
        if idx == 4:
            self._open_music_logic()
            return
        from .module_settings_dialog import MODULE_TITLES, ModuleSettingsDialog
        from .placement import place_beside, rightmost_visible

        existing = self._module_dialogs.get(idx)
        if existing is not None:
            try:
                if existing.isVisible():
                    existing.raise_()
                    existing.activateWindow()
                    return
            except RuntimeError:
                if self._module_dialogs.get(idx) is existing:
                    self._module_dialogs.pop(idx, None)
        # 新规则：已有子设置窗（含音乐播放逻辑窗）打开时，父设置页不可继续点击/切换
        if self._guard_child_open():
            return
        self._zone_drop_open = False
        self._view_zone = -1
        self._hover = None
        self._invalidate()
        if idx == 6:
            from .soundwave_dialog import SoundWaveSettingsDialog
            dlg = SoundWaveSettingsDialog(
                self,
                cfg=self.cfg,
                on_changed=self._emit,
            )
        elif idx == 7:
            from .base_pattern_dialog import BasePatternSettingsDialog
            dlg = BasePatternSettingsDialog(
                self,
                cfg=self.cfg,
                on_changed=self._emit,
            )
        elif idx == 1:
            from .soul_sync_dialog import SoulSyncSettingsDialog
            dlg = SoulSyncSettingsDialog(
                self,
                cfg=self.cfg,
                on_changed=self._emit,
                root=getattr(getattr(self, "window", None), "app_root", None),
            )
        else:
            dlg = ModuleSettingsDialog(
                self,
                module_id=idx,
                title=MODULE_TITLES.get(idx, "模块"),
                cfg=self.cfg,
                on_changed=self._emit,
                on_persist_preset=self._persist_presets,
            )
        self._module_dialogs[idx] = dlg
        dlg.finished.connect(lambda _result, i=idx, d=dlg: self._forget_module_dialog(i, d))
        candidates = [self, getattr(self, "window", None), *self._module_dialogs.values()]
        anchor = rightmost_visible(candidates, fallback=self)
        place_beside(anchor, dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        self._sync_dev_edit_geometry()

    def _open_global_presets(self) -> None:
        """打开「整体预设」独立子窗口（纳入子窗口互斥/锁定规则）。"""
        from .global_presets_dialog import GlobalPresetsDialog
        from .placement import place_beside, rightmost_visible

        idx = -1
        existing = self._module_dialogs.get(idx)
        if existing is not None:
            try:
                if existing.isVisible():
                    existing.raise_()
                    existing.activateWindow()
                    return
            except RuntimeError:
                if self._module_dialogs.get(idx) is existing:
                    self._module_dialogs.pop(idx, None)
        if self._guard_child_open():
            return
        self._zone_drop_open = False
        self._view_zone = -1
        self._hover = None
        self._invalidate()
        dlg = GlobalPresetsDialog(
            self,
            cfg=self.cfg,
            cfg_path=self._cfg_path,
            on_changed=self._emit,
        )
        self._module_dialogs[idx] = dlg
        dlg.finished.connect(lambda _result, i=idx, d=dlg: self._forget_module_dialog(i, d))
        candidates = [self, getattr(self, "window", None), *self._module_dialogs.values()]
        anchor = rightmost_visible(candidates, fallback=self)
        place_beside(anchor, dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        self._sync_dev_edit_geometry()

    def _persist_presets(self, module_id: int) -> None:
        """预设槽保存后立即落盘：只合并该模块的预设字段，不提前提交其余草稿。"""
        from ...config.presets import copy_preset_fields
        try:
            disk = BgCfg.load_or_recover(self._cfg_path)
        except Exception:
            disk = BgCfg()
        copy_preset_fields(disk, self.cfg, module_id)
        try:
            disk.save(self._cfg_path, full=True)
            self._sync_global_auto(disk)
        except Exception:
            pass
        base_cfg = getattr(self.window, "committed_cfg", None)
        if base_cfg is not None:
            try:
                copy_preset_fields(base_cfg, self.cfg, module_id)
            except Exception:
                pass
        # 模块预设落盘也属于“本窗自己的改动”，同步更新基线避免保存时误判为外部修改
        try:
            copy_preset_fields(self._base_cfg, self.cfg, module_id)
        except Exception:
            pass

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._has_open_child():
            return
        if self._fx_hscroll_drag:
            self._set_fx_scroll_from_x(event.position().x())
            return
        if self._angle_drag is not None:
            attr = "angle" if self._angle_drag == "bgangle" else "fontangle"
            self._set_angle_from_x(attr, event.position().x())
            return
        if self._bg_opacity_drag:
            self._set_bg_opacity_from_x(event.position().x())
            return
        if self._brightness_drag:
            self._set_brightness_from_x(event.position().x())
            return
        if self._fx_param_drag is not None:
            self._set_fx_param_from_x(self._fx_param_drag, event.position().x())
            return
        if self._bp_dragging:
            self._set_bp_opacity_from_x(event.position().x())
            return
        if self._aux_drag is not None:
            self._set_aux_slider_from_x(self._aux_drag, event.position().x())
            return
        if self._drag:
            self.move(event.globalPosition().toPoint() - self._drag_off)
            return
        h = self._hit_at(event.position())
        standalone = ("def", "global", "cancel", "prev", "ok", "close", "hotkey", "auxreset")
        key = (h[0], h[1]) if h and h[0] not in standalone else (h[0] if h else None)
        if h and h[0] in standalone:
            key = h[0]
        if key != self._hover:
            self._hover = key
            self.update()
        self.setCursor(Qt.PointingHandCursor if h is not None else Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False
        self._bp_dragging = False
        self._fx_param_drag = None
        self._angle_drag = None
        self._bg_opacity_drag = False
        self._brightness_drag = False
        self._fx_hscroll_drag = False
        self._aux_drag = None

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self._guard_child_open():
            event.accept()
            return
        delta = event.angleDelta().y()
        if self._view_zone >= 0 or self._custom_music_drop >= 0:
            event.accept()
            return
        if delta:
            pos = event.position()
            L = self._layout()
            if (not self._folded[2] and "fx_cards" in L and _BODY_TOP < pos.y() < _BODY_BOTTOM
                    and QRectF(_FX_VIEW_X, float(L["fx_cards"]) - 2.0, _FX_VIEW_W,
                               _FX_CARD_H + _FX_TRACK_H + 18.0).contains(
                        QPointF(pos.x(), pos.y() + self._scroll_y))):
                steps = delta / 120.0
                self._fx_scroll_x = max(0.0, min(_FX_SCROLL_MAX, self._fx_scroll_x + steps * _FX_CARD_STEP))
                self._invalidate()
                self.update()
                event.accept()
                return
            if (not self._folded[1] and _BODY_TOP < pos.y() < _BODY_BOTTOM
                    and QRectF(30, L["heart_cards"], 394, 152).contains(
                        QPointF(pos.x(), pos.y() + self._scroll_y))):
                self._heart_page = 1 - self._heart_page
                self._invalidate()
                self.update()
                event.accept()
                return
            self._scroll_y -= delta / 120.0 * 56.0
            self._clamp_scroll()
            self._invalidate()
            self.update()
            event.accept()
            return
        super().wheelEvent(event)