"""主悬浮窗：状态 / 定时刷新 / 鼠标交互 / 热键 / 预览编排。

绘制顺序严格照 C# V17 `PaintScene`：
  底色层 → 状态点+设备名 → 设备页或主内容 → 关闭× → 区间名 → 锁 → 齿轮 → 磨砂玻璃外框
所有矢量细节在 ui.painters 包中按原版 `Widget.cs` 逐函数移植。
"""

from __future__ import annotations

import ctypes
import math
import os
import time
from typing import Callable

from PySide6.QtCore import QEasingCurve, QPoint, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from .. import paths
from ..audio.zone_music import ZoneMusicManager
from ..compute.zones import MUSIC_ZONE_PRESETS, ZONE_COLORS, ZONE_PRESETS, zone_index
from ..config.position import PositionStore
from ..config.settings import BgCfg, FRAME_STYLE_COUNT
from .brightness import apply_cfg_brightness
from .constants import (
    CANCEL_RECT, CONNECT_RECT, HEIGHT_MAIN, HEIGHT_PANEL, HISTORY_CAP,
    REFRESH_RECT, SWIPE_END_RIGHT_MARGIN, SWIPE_MIN_DX, SWIPE_ZONE_TOP, TICK_MS, WIDTH,
)
from .hotkey import MOD_NOREPEAT, WM_HOTKEY, parse_hotkey
from .hud_motion import DUR_IN, DUR_OUT, SHIFT_Y, hud_ease
from .painters.acrylic import disable_acrylic
from .painters.background import BackgroundCache, outer_frame_pixmap, paint_outer_frame
from .painters.device_panel import paint_device_panel
from .painters.header import (
    HeaderLayout, HeaderState, header_layout, header_slot_rects, paint_close_x, paint_header, paint_status,
    resolve_device_display_name,
)
from .painters.primitives import rounded_path
from .painters.readout import Heart3DState, ReadoutState, heart_pulse_from_age, paint_readout
from .styles import MENU_QSS
from .theme import color


class MainWindow(QWidget):
    HOTKEY_ID = 0x4857  # 'HW'

    def __init__(
        self,
        *,
        cfg: BgCfg,
        cfg_path,
        pos_store: PositionStore,
        controller,
        worker,
        zone_music: ZoneMusicManager,
        root=None,
        on_open_settings: Callable[[], None] | None = None,
        on_open_music_logic: Callable[[], None] | None = None,
        on_close_music_logic: Callable[[], None] | None = None,
        on_open_presets: Callable[[], None] | None = None,
        on_open_spark: Callable[[], None] | None = None,
        on_lock_engaged: Callable[[], None] | None = None,
        on_request_close: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(None)
        self._cfg = cfg.clone()
        self._cfg_path = cfg_path
        self._pos_store = pos_store
        self._controller = controller
        self._worker = worker
        self._zone_music = zone_music
        self._root = root
        self._on_open_settings = on_open_settings
        self._on_open_music_logic = on_open_music_logic
        self._on_close_music_logic = on_close_music_logic
        self._on_open_presets = on_open_presets
        self._on_open_spark = on_open_spark
        self._on_lock_engaged = on_lock_engaged
        self._on_request_close = on_request_close

        self._preview_cfg: BgCfg | None = None
        self._preview_listeners: list = []
        self.preview_bpm: int | None = None
        self._preview_zone = 2

        self.setWindowTitle("PulseHUD")
        # 普通顶层窗口（Qt.Window）才会出现在 Windows 任务栏；Qt.Tool 会隐藏任务栏按钮
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMouseTracking(True)

        self._locked = False
        self._panel_open = False
        self._dragging = False
        self._drag_offset = QPoint()
        self._curve_swiping = False
        self._curve_swipe_start_x = 0.0
        self._curve_swipe_max_x = 0.0
        self._closing = False
        self._start = time.monotonic()
        self._pulse = 0.0
        self._beat_env = 0.0
        self._bg_cache = BackgroundCache()
        self._heart_pixmaps: dict[str, QPixmap | None] = {}
        self._heart3d_renderers: dict[tuple[str, str], object] = {}
        self._row_rects: list[tuple[QRectF, int]] = []
        self._layout: HeaderLayout | None = None
        self._hotkey_ok = False
        self._hotkey_hwnd = 0
        # 轻量化 HUD 动效：入场 6px 上移淡入 + 鼠标移入展开快捷控制
        self._show_p = 1.0
        self._show_anim: QVariantAnimation | None = None
        self._hover_p = 0.0
        self._hover_anim: QVariantAnimation | None = None
        self._close_hover = False

        self._init_geometry()
        # 启动即按配置应用全局亮度（默认 100 时不挂任何特效）
        apply_cfg_brightness(self._cfg)
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ================================================================
    # 几何 / 位置持久化
    # ================================================================
    def _init_geometry(self) -> None:
        pos = self._pos_store.load()
        self._locked = bool(pos.locked)
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen is not None else None
        x, y = int(pos.x), int(pos.y)
        if avail is not None:
            out = (x < avail.x() - 40 or x > avail.x() + avail.width() - 60
                   or y < avail.y() - 20 or y > avail.y() + avail.height() - 40)
            if (pos.x == 0 and pos.y == 0) or out:
                x = avail.x() + avail.width() - WIDTH - 18
                y = avail.y() + avail.height() - HEIGHT_MAIN - 18
        self.setGeometry(x, y, WIDTH, HEIGHT_MAIN)

    def _save_pos(self) -> None:
        pos = self._pos_store.load()
        pos.x, pos.y, pos.locked = int(self.x()), int(self.y()), bool(self._locked)
        try:
            self._pos_store.save(pos)
        except Exception:
            pass

    def _resize_to(self, height: int) -> None:
        if height == self.height():
            return
        bottom = self.y() + self.height()
        self.setGeometry(self.x(), bottom - height, WIDTH, height)

    # ================================================================
    # 配置 / 预览接口（由设置弹窗与主程序调用）
    # ================================================================
    @property
    def cfg(self) -> BgCfg:
        return self._preview_cfg if self._preview_cfg is not None else self._cfg

    @property
    def committed_cfg(self) -> BgCfg:
        """当前已应用（非设置预览）的背景配置。"""
        return self._cfg

    @property
    def app_root(self):
        """应用根目录（启动时注入；未提供时为 None）。"""
        return self._root

    def current_device_name(self) -> str:
        """当前已连接设备名称；不可用时返回空字符串。"""
        try:
            snap = self._controller.snapshot()
            return str(getattr(snap, "device_name", "") or "").strip()
        except Exception:
            return ""

    def toggle_zone_music_pause(self) -> None:
        """切换背景区间音乐暂停状态。"""
        self._zone_music.toggle_pause()

    def zone_music_status(self) -> tuple[bool, bool, str | None]:
        """返回背景区间音乐状态：(正在播放, 已暂停, 当前曲目路径)。"""
        try:
            return (
                bool(getattr(self._zone_music, "is_playing", False)),
                bool(getattr(self._zone_music, "paused", False)),
                getattr(self._zone_music, "current_path", None),
            )
        except Exception:
            return False, False, None

    def open_music_logic(self):
        """请求打开音乐播放逻辑窗；未接入回调时返回 None。"""
        if self._on_open_music_logic is not None:
            return self._on_open_music_logic()
        return None

    def close_music_logic(self) -> None:
        """请求关闭音乐播放逻辑窗；未接入回调时无操作。"""
        if self._on_close_music_logic is not None:
            self._on_close_music_logic()

    def _sync_acrylic(self) -> None:
        """不使用系统 Acrylic 毛玻璃（Windows 在低不透明度下会留下黑色底板、0→1% 跳变），
        改为纯 QPainter 半透明底随不透明度线性淡入淡出；这里确保关闭可能残留的窗口 Accent。"""
        try:
            disable_acrylic(self)
        except Exception:
            pass

    def apply_config(self, new_cfg: BgCfg) -> None:
        self._cfg = new_cfg.clone()
        self._preview_cfg = None
        self._bg_cache = BackgroundCache()
        self._sync_acrylic()
        try:
            self._worker.set_zone_names(tuple(self._cfg.zone_name(i) for i in range(5)))
            self._zone_music.refresh()
        except Exception:
            pass
        if self.preview_bpm is None:
            self._register_hotkey()
        apply_cfg_brightness(self._cfg)
        self.update()
        self._notify_preview_listeners()

    def add_preview_listener(self, callback) -> None:
        """注册配置预览变化回调（监测面板/任务页借此与设置页实时同步边框）。"""
        if callable(callback) and callback not in self._preview_listeners:
            self._preview_listeners.append(callback)

    def _notify_preview_listeners(self) -> None:
        for cb in list(self._preview_listeners):
            try:
                cb()
            except Exception:
                pass

    def begin_preview(self, cfg: BgCfg) -> None:
        self._preview_cfg = cfg.clone()
        self._sync_acrylic()
        apply_cfg_brightness(self._preview_cfg)
        self.update()
        self._notify_preview_listeners()

    def update_preview(self, cfg: BgCfg) -> None:
        self._preview_cfg = cfg.clone()
        self._sync_acrylic()
        apply_cfg_brightness(self._preview_cfg)
        if self.preview_bpm is not None:
            self._sync_zone_music()
        self.update()
        self._notify_preview_listeners()

    def end_preview(self) -> None:
        self._preview_cfg = None
        self.preview_bpm = None
        self._sync_acrylic()
        # 退出预览（取消 / 关闭未保存）立即回滚到已保存配置的全局亮度
        apply_cfg_brightness(self._cfg)
        # 退出预览立即回到真实状态（不等待实时切歌的 3 秒防抖），避免预览音乐残留
        self._sync_zone_music(immediate=True)
        self.update()
        self._notify_preview_listeners()

    def set_preview_zone(self, zone: int) -> None:
        self._preview_zone = max(0, min(4, int(zone)))

    def toggle_preview(self, enabled: bool) -> None:
        self.preview_bpm = ZONE_PRESETS[self._preview_zone] if enabled else None
        self._sync_zone_music(immediate=True)
        self.update()

    def _sync_zone_music(self, *, immediate: bool = False) -> None:
        """按当前状态同步区间音乐：预览时按预览 BPM（视为已连接），否则仅在真实心率信号新鲜时播放。"""
        try:
            if self.preview_bpm is not None:
                # 预览界面仍按原版预设心率显示；音频第三档门槛为 120，因此预览音速单独取 120
                z = max(0, min(4, int(self._preview_zone)))
                self._zone_music.sync(int(MUSIC_ZONE_PRESETS[z]), True, immediate=True)
            else:
                snap = self._controller.snapshot()
                # 防御「已连接但手环早就停止广播」：超过 10 秒没有新心跳就按未连接处理，
                # 避免蓝牙断开回调延迟/丢失时区间音乐一直循环。
                fresh = (
                    bool(snap.connected)
                    and snap.last_beat_wall is not None
                    and (time.time() - snap.last_beat_wall) <= 10.0
                )
                self._zone_music.sync(int(snap.hr or 0), fresh, immediate=immediate)
        except Exception:
            pass

    # ================================================================
    # 定时刷新：心跳动画包络 + 区间音乐联动 + 面板开合跟随
    # ================================================================
    def _tick(self) -> None:
        if self._closing:
            return
        snap = self._controller.snapshot()
        dt = time.time() - snap.last_beat_wall if snap.last_beat_wall else 999.0
        self._pulse = heart_pulse_from_age(dt if snap.connected else None)
        self._beat_env = math.exp(-3.5 * dt) if 0.0 <= dt < 3.0 else 0.0
        if snap.panel_open != self._panel_open:
            self._panel_open = bool(snap.panel_open)
            self._resize_to(HEIGHT_PANEL if self._panel_open else HEIGHT_MAIN)
        self._sync_zone_music()
        self.update()

    # ================================================================
    # 绘制（只做组装，具体绘制在 painters 包）
    # ================================================================
    def _start_anim(self, attr: str, anim_attr: str, start: float, end: float, dur: int) -> None:
        old = getattr(self, anim_attr, None)
        if old is not None:
            try:
                old.stop()
                old.deleteLater()
            except RuntimeError:
                pass
        anim = QVariantAnimation(self)
        anim.setStartValue(float(start))
        anim.setEndValue(float(end))
        anim.setDuration(int(dur))
        anim.setEasingCurve(QEasingCurve.Linear)

        def _step(v):
            setattr(self, attr, max(0.0, min(1.0, float(v))))
            self.update()

        anim.valueChanged.connect(_step)
        anim.finished.connect(lambda: (_step(end)))
        setattr(self, anim_attr, anim)
        anim.start()

    def showEvent(self, event) -> None:  # noqa: N802
        self._sync_acrylic()
        self._show_p = 0.0
        self._start_anim("_show_p", "_show_anim", 0.0, 1.0, DUR_IN)
        super().showEvent(event)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._start_anim("_hover_p", "_hover_anim", self._hover_p, 1.0, DUR_IN)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._close_hover:
            self._close_hover = False
            self.update()
        if not (self._dragging or self._curve_swiping):
            self._start_anim("_hover_p", "_hover_anim", self._hover_p, 0.0, DUR_OUT)
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()
        cfg = self.cfg
        t = time.monotonic() - self._start
        show_e = hud_ease(self._show_p)
        # 原版窗口 Region 为圆角 20 外形，圆角以外必须透明，不能留方形底
        p.setClipPath(rounded_path(QRectF(0, 0, w, h), 20.0), Qt.IntersectClip)
        p.save()
        if self._show_p < 0.999:
            p.translate(0.0, SHIFT_Y * (1.0 - show_e))
            p.setOpacity(max(0.12, show_e))

        # 1) 底色层（0% 纯透时不画底，仅保留背景透明 + 轻量发丝外框）
        snap = self._controller.snapshot()
        preview = self.preview_bpm is not None
        panel_open = bool(snap.panel_open) and not preview
        connected = True if preview else bool(snap.connected)
        p.drawPixmap(0, 0, self._bg_cache.get(
            QSize(w, h), cfg, self._root, mask_curve=(not panel_open) and connected))

        # 外框：frame_style=1「极简发丝」作为底层轻量 HUD 外框；其余 0/2..9 在最后叠在最上层
        frame_on = bool(getattr(cfg, "frame_on", True))
        try:
            frame_style = int(getattr(cfg, "frame_style", 0)) if frame_on else 1
        except Exception:
            frame_style = 0
        frame_style = max(0, min(FRAME_STYLE_COUNT - 1, frame_style))
        bg_op = float(getattr(cfg, "bg_opacity", 100))
        dpr = float(self.devicePixelRatioF())
        if frame_style == 1:
            try:
                p.drawPixmap(0, 0, outer_frame_pixmap(float(w), float(h), dpr, bg_op, style=1))
            except Exception:
                paint_outer_frame(p, float(h), float(w), bg_op, style=1)

        font_a = color(cfg.font1)
        font_b = color(cfg.font2)
        zones = tuple(cfg.zone_name(i) for i in range(5))
        layout = header_layout(zones)
        self._layout = layout

        busy = False if preview else bool(snap.busy)
        hr = int(self.preview_bpm) if (preview and self.preview_bpm is not None) else int(snap.hr or 0)
        actual_name = snap.device_name or "心率设备"
        if preview:
            # 5 档预览不再按背景材质硬编码设备名：跟随当前设备名（或用户自定义名称）
            dev_name = resolve_device_display_name(cfg, actual_name)
            status = "预览模式"
        else:
            dev_name = resolve_device_display_name(cfg, actual_name)
            status = snap.status or "等待手环广播…"
        dot_col = color(cfg.dot_color) if getattr(cfg, "dot_color", "") else None
        dot_show = bool(getattr(cfg, "dot_show", True))

        # 2) 状态点 + 设备名/状态（C# PaintScene 第一段）
        if panel_open:
            paint_status(p, connected, busy, "选择设备", dot_show=dot_show, dot_color=dot_col)
            devices = self._controller.visible_devices()
            self._row_rects = paint_device_panel(
                p, w, message=snap.panel_message, devices=devices, accent=font_a, font_a=font_a, font_b=font_b,
            )
        else:
            paint_status(p, connected, busy, dev_name if connected else status,
                         dot_show=dot_show, dot_color=dot_col)
            self._paint_main_scene(p, snap, cfg, t, preview, connected, hr, font_a, font_b, zones, layout)

        # 3) 顶栏右侧（关闭 × / 区间名 / 锁 / 齿轮）：默认隐藏，鼠标移入后淡入展开
        label, zcolor = self._header_label(snap, cfg, preview, connected, hr)
        hp = 1.0 if (panel_open or self._show_p < 0.999) else hud_ease(self._hover_p)
        if hp > 0.005:
            p.save()
            p.setOpacity(p.opacity() * min(1.0, max(0.0, hp)))
            p.translate(0.0, -4.0 * (1.0 - hp))
            paint_header(p, w, HeaderState(
                locked=self._locked, panel_open=panel_open, label=label, label_color=zcolor,
                accent=font_a, hr=(hr if connected else 0), zones=zones, layout=layout,
                close_hot=self._close_hover,
            ))
            p.restore()
        p.restore()

        # 外框样式（原版玻璃/冰晶/暖金/霓虹/水光/黑曜/樱雾/极光/鎏金）：
        # 与旧版一致最后叠在最上层，保留各自的罩层、柔光、磨砂与镜面高光
        if frame_style != 1:
            try:
                p.drawPixmap(0, 0, outer_frame_pixmap(float(w), float(h), dpr, bg_op, style=frame_style))
            except Exception:
                paint_outer_frame(p, float(h), float(w), bg_op, style=frame_style)

        # 入场扫描线淡入淡出
        if self._show_p < 0.999:
            import math as _m
            fade = _m.sin(max(0.0, min(1.0, self._show_p)) * _m.pi)
            a = int(78 * fade)
            if a > 2:
                y = 8.0 + (h - 16.0) * show_e
                from .painters.primitives import lin_grad as _lg, rgb as _rgb
                line = QRectF(16.0, y, w - 32.0, 1.2)
                p.save()
                p.setClipPath(rounded_path(QRectF(0, 0, w, h), 20.0), Qt.IntersectClip)
                p.setPen(Qt.NoPen)
                p.fillRect(line, _lg(line, [
                    (0.0, _rgb(56, 232, 255, 0)), (0.3, _rgb(56, 232, 255, a)),
                    (0.5, _rgb(236, 252, 255, min(210, a + 60))), (0.72, _rgb(244, 114, 182, a)),
                    (1.0, _rgb(244, 114, 182, 0)),
                ], 0.0))
                p.restore()
        p.end()

    def _paint_main_scene(self, p: QPainter, snap, cfg: BgCfg, t: float, preview: bool, connected: bool,
                          hr: int, font_a: QColor, font_b: QColor, zones, layout: HeaderLayout) -> None:
        if preview:
            history = self._preview_history(hr)
            cycle = (t * 1.15) % 1.0
            pulse = heart_pulse_from_age(cycle)
        else:
            history = list(snap.history)[-HISTORY_CAP:]
            pulse = self._pulse if connected else 0.0
        heart_3d = None
        if cfg.heart == "preset:3d":
            from .painters.glb_heart import heart3d_gradient, heart3d_tint
            beat_env = max(0.0, pulse / 0.16) if preview else (self._beat_env if connected else 0.0)
            heart_3d = Heart3DState(
                renderer=self._heart3d_renderer(cfg.heart3d),
                tint=heart3d_tint(cfg, int(hr), t),
                scale_pct=int(cfg.heart3d_scale),
                particles=int(cfg.heart3d_particles),
                beat_env=beat_env,
                motion=cfg.heart3d_motion, speed=float(cfg.heart3d_speed), fx=cfg.heart3d_fx,
                gradient=heart3d_gradient(cfg), grad_angle=float(cfg.heart3d_gangle),
            )
        paint_readout(
            p, self.width(),
            ReadoutState(
                hr=int(hr), connected=connected, show_data=connected, pulse=pulse,
                heart_image=self._heart_pixmap(cfg.heart), status_text="", tick_time=t,
                history=history, decor_on=cfg.decor_on, heart_3d=heart_3d,
                music_playing=bool(getattr(self._zone_music, "is_playing", False)),
            ),
            cfg, t, font_a, font_b,
        )

    def _header_label(self, snap, cfg: BgCfg, preview: bool, connected: bool | None = None,
                      hr: int | None = None) -> tuple[str, QColor]:
        if connected is None:
            connected = True if preview else bool(snap.connected)
            hr = int(self.preview_bpm) if (preview and self.preview_bpm is not None) else int(snap.hr or 0)
        if connected and hr and hr > 0:
            zi = zone_index(int(hr))
            return cfg.zone_name(zi), QColor(ZONE_COLORS[zi])
        return "待机", QColor(110, 118, 135)

    @staticmethod
    def _preview_history(bpm: int) -> list[int]:
        vals = []
        for i in range(64):
            v = bpm + 7.0 * math.sin(i * 0.23) + 3.5 * math.sin(i * 0.71 + 1.0) + 2.0 * math.sin(i * 1.9)
            vals.append(max(25, min(230, int(round(v)))))
        return vals

    def _heart3d_renderer(self, model_path: str):
        ck = (str(self._root or ""), str(model_path or ""))
        rend = self._heart3d_renderers.get(ck)
        if rend is None:
            from .painters.glb_heart import get_heart_renderer
            rend = get_heart_renderer(model_path, self._root)
            self._heart3d_renderers[ck] = rend
        return rend

    def _heart_pixmap(self, key: str) -> QPixmap | None:
        if not key or key.startswith("preset:"):
            return None
        if key in self._heart_pixmaps:
            return self._heart_pixmaps[key]
        from .painters.scene_preview import load_heart_pixmap
        pix = load_heart_pixmap(key, self._root)
        self._heart_pixmaps[key] = pix
        return pix

    # ================================================================
    # 命中检测（按当前区间名动态布局，与 C# 一致）
    # ================================================================
    def _layout_now(self) -> HeaderLayout:
        if self._layout is None:
            cfg = self.cfg
            self._layout = header_layout(tuple(cfg.zone_name(i) for i in range(5)))
        return self._layout

    def _in_header_slot(self, pos, key: str) -> bool:
        rect = header_slot_rects(self._layout_now())[key]
        return rect.contains(float(pos.x()), float(pos.y()))

    def _in_close(self, pos) -> bool:
        return self._in_header_slot(pos, "close")

    def _in_zone_label(self, pos) -> bool:
        """顶栏右侧的区间名（巡航/同调/过载/临界/爆星）区域：只显示状态，不响应双击。"""
        return self._in_header_slot(pos, "label")

    def _in_lock(self, pos) -> bool:
        return self._in_header_slot(pos, "lock")

    def _in_gear(self, pos) -> bool:
        return self._in_header_slot(pos, "gear")

    # ================================================================
    # 鼠标 / 右键
    # ================================================================
    def _in_panel_mode(self) -> bool:
        return bool(self._controller.snapshot().panel_open) and self.preview_bpm is None

    def _close_other_pages(self) -> None:
        """锁定时收掉主页面以外的所有页面：设置（含子窗）/音乐逻辑/预设/监测面板/设备选择页。

        锁定后只允许主页面存在；解锁后设置等页面才能重新打开。
        """
        self._dragging = False
        self._curve_swiping = False
        self._curve_swipe_start_x = 0.0
        self._curve_swipe_max_x = 0.0
        if self._on_lock_engaged is not None:
            try:
                self._on_lock_engaged()
            except Exception:
                pass
        try:
            if self._controller.snapshot().panel_open:
                self._controller.close_device_panel()
        except Exception:
            pass

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            pos = event.position()
            if self._in_panel_mode():
                for rect, address in self._row_rects:
                    if rect.contains(pos):
                        self._controller.connect_to(address)
                        return
                if REFRESH_RECT.contains(pos):
                    self._controller.rescan()
                    return
                if CANCEL_RECT.contains(pos):
                    self._controller.close_device_panel()
                    return
                if not self._locked and self._in_close(pos):
                    self._controller.close_device_panel()
                    return
                if not self._locked and pos.y() <= 24:
                    self._begin_drag(event)
                return
            if not self._locked and self._in_close(pos):
                if self._controller.snapshot().panel_open:
                    self._controller.close_device_panel()
                else:
                    self.request_close()
                return
            if not self._locked and self._in_gear(pos):
                if self._on_open_settings:
                    self._on_open_settings()
                return
            if self._in_lock(pos):
                self._locked = not self._locked
                if self._locked:
                    # 锁上的一瞬间：关闭设置/监测面板/设备页等所有非主页面窗口
                    self._close_other_pages()
                self._save_pos()
                self.update()
                return
            snap = self._controller.snapshot()
            show_data = self.preview_bpm is not None or (snap.connected and snap.hr > 0)
            if not show_data and CONNECT_RECT.contains(pos):
                if not self._locked:
                    self._controller.open_device_panel()
                return
            # 右滑打开监测面板：标题栏以下任意位置都能起手，短暂无心率数据时也可滑出面板
            if not self._locked and pos.y() > SWIPE_ZONE_TOP:
                self._curve_swiping = True
                self._curve_swipe_start_x = float(pos.x())
                self._curve_swipe_max_x = float(pos.x())
                return
            if not self._locked and pos.y() <= 22:
                self._begin_drag(event)
        super().mousePressEvent(event)

    def _begin_drag(self, event) -> None:
        self._dragging = True
        self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def _swipe_should_open(self, x: float) -> bool:
        if self._locked or self._on_open_spark is None:
            return False
        reached_right = x >= float(self.width()) - SWIPE_END_RIGHT_MARGIN
        return reached_right and (x - self._curve_swipe_start_x) >= SWIPE_MIN_DX

    def _finish_swipe_if_ready(self, x: float) -> bool:
        """记录拖动过程中到过的最右位置；达到右侧宽限范围立即触发打开（松手时也会兜底再判一次）。"""
        self._curve_swipe_max_x = max(self._curve_swipe_max_x, x)
        if not self._swipe_should_open(self._curve_swipe_max_x):
            return False
        self._curve_swiping = False
        self._curve_swipe_start_x = 0.0
        self._curve_swipe_max_x = 0.0
        if self._on_open_spark is not None:
            self._on_open_spark()
        return True

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
        elif self._curve_swiping:
            self._finish_swipe_if_ready(float(event.position().x()))
        else:
            hot = self._in_close(event.position().toPoint())
            if hot != self._close_hover:
                self._close_hover = hot
                self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self._dragging:
            self._dragging = False
            self._save_pos()
        if event.button() == Qt.LeftButton and self._curve_swiping:
            end_x = max(float(event.position().x()), self._curve_swipe_max_x)
            if not self._finish_swipe_if_ready(end_x):
                self._curve_swiping = False
                self._curve_swipe_start_x = 0.0
                self._curve_swipe_max_x = 0.0
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        if (event.button() == Qt.LeftButton and not self._locked and pos.y() <= 24
                and not self._in_zone_label(pos)
                and not self._in_close(pos) and not self._in_lock(pos) and not self._in_gear(pos)):
            if not self._in_panel_mode() and self._on_open_settings:
                self._on_open_settings()
                return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)
        menu.setStyleSheet(MENU_QSS)
        if self._locked:
            # 锁定状态只保留主页面：不给设置/连接/音乐/预设入口，仅留退出
            hint = menu.addAction("已锁定 · 解锁后可打开设置与其他页面")
            hint.setEnabled(False)
            menu.addSeparator()
            act_exit = menu.addAction("退出")
            chosen = menu.exec(event.globalPos())
            if chosen is act_exit:
                self._quit()
            return
        act_settings = menu.addAction("设置（样式 / 功能 / 预览）")
        act_connect = menu.addAction("连接 / 换设备")
        act_music = menu.addAction("音乐播放逻辑…")
        act_presets = menu.addAction("预设管理…")
        menu.addSeparator()
        act_exit = menu.addAction("退出")
        chosen = menu.exec(event.globalPos())
        if chosen is act_settings:
            if self._on_open_settings:
                self._on_open_settings()
        elif chosen is act_connect:
            self._controller.manual_connect()
        elif chosen is act_music:
            if self._on_open_music_logic:
                self._on_open_music_logic()
        elif chosen is act_presets:
            if self._on_open_presets:
                self._on_open_presets()
        elif chosen is act_exit:
            self._quit()

    # ================================================================
    # 全局热键（Ctrl+Alt+P 暂停/继续 BGM）
    # ================================================================
    def register_hotkey(self, spec: str | None = None) -> bool:
        self._register_hotkey(spec if spec is not None else self._cfg.hotkey)
        return self._hotkey_ok

    def _register_hotkey(self, spec: str | None = None) -> None:
        if os.name != "nt":
            return
        user32 = ctypes.windll.user32
        hwnd = int(self.winId())
        if self._hotkey_ok and self._hotkey_hwnd:
            try:
                user32.UnregisterHotKey(self._hotkey_hwnd, self.HOTKEY_ID)
            except Exception:
                pass
            self._hotkey_ok = False
        mods, vk = parse_hotkey(spec or self._cfg.hotkey or "Ctrl+Alt+P")
        if vk is None:
            return
        try:
            ok = bool(user32.RegisterHotKey(hwnd, self.HOTKEY_ID, mods | MOD_NOREPEAT, vk))
        except Exception:
            ok = False
        self._hotkey_ok = ok
        self._hotkey_hwnd = hwnd if ok else 0

    def _on_hotkey(self) -> None:
        try:
            self._zone_music.toggle_pause()
        except Exception:
            pass
        self.update()

    def nativeEvent(self, event_type, message):  # noqa: N802
        if self._hotkey_ok:
            try:
                from ctypes import wintypes
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and int(msg.wParam) == self.HOTKEY_ID:
                    self._on_hotkey()
                    return True, 0
            except Exception:
                pass
        return super().nativeEvent(event_type, message)

    # ================================================================
    # 关闭 / 退出
    # ================================================================
    def request_close(self) -> None:
        """关闭请求统一入口：由 app 接入弹窗（最小化托盘 / 彻底退出），未接入时直接退出。"""
        if self._closing:
            return
        if self._on_request_close is not None:
            self._on_request_close()
        else:
            self._quit()

    def quit_now(self) -> None:
        """彻底退出（跳过关闭询问）：停止采集 / 计算 / 音乐 / 热键并结束事件循环。"""
        self._quit()

    def _quit(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._timer.stop()
        if os.name == "nt" and self._hotkey_ok and self._hotkey_hwnd:
            try:
                ctypes.windll.user32.UnregisterHotKey(self._hotkey_hwnd, self.HOTKEY_ID)
            except Exception:
                pass
            self._hotkey_ok = False
        try:
            self._save_pos()
        except Exception:
            pass
        for fn in (self._zone_music.shutdown, self._controller.stop, self._worker.stop):
            try:
                fn()
            except Exception:
                pass
        QApplication.quit()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._closing:
            event.accept()
            return
        event.ignore()
        self.request_close()