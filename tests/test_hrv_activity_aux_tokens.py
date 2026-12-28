"""HrvInfoDialog / ActivityDetectDialog 内部底板接入 AuxVisualTokens 的回归测试（第四阶段 A）。

覆盖：
  · HrvInfoDialog：模块总览 panel、指标/页面说明卡 card、开关与判读说明 muted、
    免责声明卡（card + warning 语义柔光）；
  · ActivityDetectDialog：Hero / 时间线 / 蓝牙会话 panel、5 张指标卡 card（暂停态 disabled）；
  · 两个窗口改造前后命中热区（点击 + 拖拽）完全一致；
  · 主题 preview / commit / cancel 回滚与已打开窗口实时刷新、新窗口继承当前主题；
  · 玻璃 / 深色 / 浅色 / 自定义四主题渲染差异与浅色主题内部底板可读性；
  · 已验收的 SettingsDialog、ModeCenterDialog、FeatureShowcaseDialog 默认玻璃视觉基线不变。
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import os
import tempfile
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QByteArray, QBuffer, QEvent, QIODevice, QObject, QPoint, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.features import feature_spec  # noqa: E402
from heartwidget.features.activity_detect import (  # noqa: E402
    STATE_EMPTY,
    STATE_GAME,
    STATE_IDLE,
    STATE_WORK,
    ActivitySnapshot,
)
from heartwidget.features.store import FeatureStore  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import AuxThemeManager, set_active_manager  # noqa: E402
from heartwidget.ui.dialogs import activity_detect_dialog as ad  # noqa: E402
from heartwidget.ui.dialogs import feature_showcase_dialog as fsd  # noqa: E402
from heartwidget.ui.dialogs import hrv_info_dialog as hid  # noqa: E402
from heartwidget.ui.dialogs import mode_center_dialog as mcd  # noqa: E402
from heartwidget.ui.dialogs import settings_dialog as sd  # noqa: E402
from heartwidget.ui.dialogs.activity_detect_dialog import ActivityDetectDialog  # noqa: E402
from heartwidget.ui.dialogs.hrv_info_dialog import (  # noqa: E402
    HrvInfoDialog,
    disclaimer_rect,
    intro_rect,
    metric_rects,
    page_rects,
    usage_rect,
)

# 改造前基线脚本 capture_hrv_activity_baseline.py 记录的命中热区指纹
_HRV_HIT_SHA = "777add4a732f868b4a99d033ac7eb7e63321e55517623390dedb9f0781753309"
_ACTIVITY_HIT_SHA = "b98a13dd1ede26dc37fc1243deefdb9ba7585bf877604472069b214f26c4e9d7"

# 已验收窗口的默认玻璃视觉基线（阶段一/二/三复核，SHA-256）
_BASELINE_SETTINGS_TOP = "99aafba02402b028a237f6e43c3de3cee54fa2c1d831c2edd241df271fca6552"
_BASELINE_SETTINGS_AUX = "90f2b49348631ab18794ec65e66efbdbe451388456e563345c3a5731cca78e74"
_BASELINE_MODE_CENTER = "01f62eef7162adf9d8055aa27ea7331f1aa11af12cd414e4e1c9a1add9ecb461"
# 阶段三最终代码（themes 采集与本次实测一致；主目录旧图在关闭遮罩电源图标圆底填充上为更早中间版本）
_BASELINE_SHOWCASE_DISABLED = "50b4a32bf7e6603d9367f0af102daeff4bae4d73f4d343995536f400e507aa39"
_BASELINE_SHOWCASE_HRV = "5af55a557fbe68b06e2233ffe5a1c56085677fb6058e585c1a7fd247f73d0fe6"

_BASE_TS = 1766764800.0


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture()
def isolated_manager(tmp_path):
    prev = aux_theme._global_manager
    mgr = AuxThemeManager(AuxAppearanceStore(tmp_path / "aux_appearance.json"))
    set_active_manager(mgr)
    try:
        yield mgr
    finally:
        set_active_manager(prev)


@pytest.fixture()
def frozen_showcase_time(monkeypatch):
    proxy = SimpleNamespace(
        monotonic=lambda: 1000.0,
        strftime=time.strftime,
        localtime=time.localtime,
    )
    monkeypatch.setattr(fsd, "time", proxy)


# ----------------------------------------------------------------------
# 公共辅助
# ----------------------------------------------------------------------
def _digest(img: QImage) -> str:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return hashlib.sha256(bytes(ba)).hexdigest()


def _same_rect(a: QRectF, b: QRectF) -> bool:
    return (abs(a.x() - b.x()) < 1e-6 and abs(a.y() - b.y()) < 1e-6
            and abs(a.width() - b.width()) < 1e-6 and abs(a.height() - b.height()) < 1e-6)


def _render(widget, w: int, h: int) -> QImage:
    img = QImage(int(w), int(h), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    widget.render(p, QPoint(0, 0))
    p.end()
    return img


def _render_hrv(dlg: HrvInfoDialog) -> QImage:
    return _render(dlg, hid.IW, hid.IH)


def _render_activity(dlg: ActivityDetectDialog) -> QImage:
    return _render(dlg, ad.MW, ad.MH)


def _populate_activity(dlg: ActivityDetectDialog) -> None:
    """写入确定性快照/会话，覆盖 Hero、指标卡、时间线与蓝牙会话区。"""
    day0 = _BASE_TS
    segs = (
        {"state": STATE_WORK, "state_label": "工作中", "detail": "Visual Studio Code · 编写代码",
         "start": day0 + 9 * 3600, "end": day0 + 9 * 3600 + 4200, "seconds": 4200.0},
        {"state": STATE_WORK, "state_label": "工作中", "detail": "Chrome · 查阅文档",
         "start": day0 + 9 * 3600 + 4500, "end": day0 + 9 * 3600 + 7200, "seconds": 2700.0},
        {"state": STATE_IDLE, "state_label": "暂离", "detail": "无键鼠操作",
         "start": day0 + 11 * 3600, "end": day0 + 11 * 3600 + 900, "seconds": 900.0},
        {"state": STATE_EMPTY, "state_label": "无数据未采样", "detail": "识别已关闭或程序未运行",
         "start": day0 + 11 * 3600 + 900, "end": day0 + 11 * 3600 + 2400, "seconds": 1500.0},
        {"state": STATE_WORK, "state_label": "工作中", "detail": "Visual Studio Code · 调试",
         "start": day0 + 12 * 3600, "end": day0 + 12 * 3600 + 3600, "seconds": 3600.0},
        {"state": STATE_GAME, "state_label": "玩游戏", "detail": "艾尔登法环 · 探索交界地",
         "start": day0 + 20 * 3600, "end": day0 + 20 * 3600 + 3725, "seconds": 3725.0,
         "current": True},
    )
    dlg._snap = ActivitySnapshot(
        state=STATE_GAME, state_label="正在玩游戏", detail="艾尔登法环 · 探索交界地",
        app_name="ELDEN RING", exe="eldenring.exe",
        exe_path=r"D:\Games\ELDEN RING\eldenring.exe", title="ELDEN RING",
        game_name="艾尔登法环", category="游戏", activity_label="游戏中",
        idle_seconds=0.2, session_seconds=3725.0,
        key_total=312, mouse_total=188, key_recent=14, mouse_recent=9,
        started_at=day0 + 20 * 3600, updated_at=day0 + 20 * 3600 + 3725,
        history=(), totals={},
        active_seconds=5400.0, idle_total_seconds=240.0,
        key_active_seconds=3600.0, mouse_active_seconds=4200.0,
        idle_threshold=60.0, paused=False, available=True,
        day_key="2026-12-26", day_started_at=day0 + 8 * 3600,
        day_ended_at=day0 + 22 * 3600, day_segments=segs, rollover_min=0,
    )
    dlg._sessions = [
        {"connected_at": day0 + 8 * 3600 + 120, "disconnected_at": day0 + 10 * 3600 + 40,
         "device": "PulseHUD 手环", "key_seconds": 1800.0, "mouse_seconds": 2100.0,
         "reason": "蓝牙断开", "disconnect_duration": 12.0},
        {"connected_at": day0 + 10 * 3600 + 200, "disconnected_at": day0 + 13 * 3600 + 15,
         "device": "PulseHUD 手环", "key_seconds": 2600.0, "mouse_seconds": 3300.0,
         "reason": "应用退出", "disconnect_duration": 0.0},
        {"connected_at": day0 + 19 * 3600 + 50, "disconnected_at": day0 + 19 * 3600 + 3600,
         "device": "PulseHUD 手环", "key_seconds": 900.0, "mouse_seconds": 700.0,
         "reason": "蓝牙断开", "disconnect_duration": 5.0},
        {"connected_at": day0 + 20 * 3600, "disconnected_at": None,
         "device": "PulseHUD 手环", "key_seconds": 1200.0, "mouse_seconds": 1600.0,
         "reason": "", "disconnect_duration": 0.0},
    ]
    dlg._enabled = True
    dlg._scroll_follow = True
    dlg._session_follow = True
    dlg._scroll_offset = max(0, len(segs) - ad._MAX_ROWS)
    dlg._session_offset = max(0, len(dlg._sessions) - ad._SESSION_MAX_ROWS)


def _make_activity(*, enabled: bool = True) -> ActivityDetectDialog:
    dlg = ActivityDetectDialog(None, runtime=None, store=None)
    _populate_activity(dlg)
    if not enabled:
        snap = dlg._snap
        dlg._snap = ActivitySnapshot(
            state=snap.state, state_label=snap.state_label, detail=snap.detail,
            app_name=snap.app_name, exe=snap.exe, title=snap.title, game_name=snap.game_name,
            category=snap.category, idle_seconds=snap.idle_seconds,
            session_seconds=snap.session_seconds, key_total=snap.key_total,
            mouse_total=snap.mouse_total, key_recent=snap.key_recent,
            mouse_recent=snap.mouse_recent, started_at=snap.started_at,
            updated_at=snap.updated_at, active_seconds=snap.active_seconds,
            idle_total_seconds=snap.idle_total_seconds,
            key_active_seconds=snap.key_active_seconds,
            mouse_active_seconds=snap.mouse_active_seconds,
            idle_threshold=snap.idle_threshold, paused=True, available=snap.available,
            day_key=snap.day_key, day_started_at=snap.day_started_at,
            day_ended_at=snap.day_ended_at, day_segments=snap.day_segments,
            rollover_min=snap.rollover_min,
        )
        dlg._enabled = False
    dlg._refresh(force=True)
    return dlg


def _spy_panels(monkeypatch, module) -> list[dict]:
    orig = module.draw_aux_panel
    calls: list[dict] = []

    def spy(p, rect, **kw):
        calls.append({
            "role": str(kw.get("role", "card")),
            "rect": QRectF(rect),
            "selected": bool(kw.get("selected", False)),
            "hover": bool(kw.get("hover", False)),
            "disabled": bool(kw.get("disabled", False)),
            "accent": kw.get("accent"),
            "glow": bool(kw.get("glow", False)),
            "tokens": kw.get("tokens"),
        })
        return orig(p, rect, **kw)

    monkeypatch.setattr(module, "draw_aux_panel", spy)
    return calls


def _find(calls: list[dict], role: str, rect: QRectF, *,
          disabled: bool | None = None, glow: bool | None = None) -> dict | None:
    for c in calls:
        if c["role"] != role or not _same_rect(c["rect"], rect):
            continue
        if disabled is not None and c["disabled"] is not disabled:
            continue
        if glow is not None and c["glow"] is not glow:
            continue
        return c
    return None


def _hit_fingerprint_hrv(dlg: HrvInfoDialog, step: int = 4) -> tuple[str, dict[str, int]]:
    labels: dict[str, int] = {}
    h = hashlib.sha256()
    for y in range(0, int(hid.IH), step):
        for x in range(0, int(hid.IW), step):
            pos = QPointF(float(x), float(y))
            key = dlg._hit_at(pos)
            if not key and dlg._is_draggable(pos):
                key = "drag"
            if key:
                labels[key] = labels.get(key, 0) + 1
                h.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        h.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return h.hexdigest(), labels


def _hit_fingerprint_activity(dlg: ActivityDetectDialog, step: int = 4) -> tuple[str, dict[str, int]]:
    labels: dict[str, int] = {}
    h = hashlib.sha256()
    for y in range(0, int(ad.MH), step):
        for x in range(0, int(ad.MW), step):
            pos = QPointF(float(x), float(y))
            key = dlg._hit_at(pos)
            if not key and pos.y() < 44.0 and not dlg._in_top_controls(pos):
                key = "drag"
            if key:
                labels[key] = labels.get(key, 0) + 1
                h.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        h.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return h.hexdigest(), labels


# ----------------------------------------------------------------------
# 1. HrvInfoDialog Token 角色使用
# ----------------------------------------------------------------------
def test_hrv_info_uses_token_panel_roles(qapp, isolated_manager, monkeypatch):
    calls = _spy_panels(monkeypatch, hid)
    dlg = HrvInfoDialog(None)
    img = _render_hrv(dlg)
    assert not img.isNull()

    roles = Counter(c["role"] for c in calls)
    # panel: 模块总览；card: 5 指标卡 + 4 页面卡 + 1 免责声明卡；muted: 开关与判读说明
    assert roles == {"panel": 1, "card": 10, "muted": 1}
    assert all(c["tokens"] is not None and c["tokens"].style == "glass" for c in calls)
    assert all(not c["selected"] and not c["hover"] and not c["disabled"] for c in calls)

    assert _find(calls, "panel", intro_rect()) is not None
    assert _find(calls, "muted", usage_rect()) is not None
    for r in metric_rects():
        assert _find(calls, "card", r, glow=False) is not None
    for r in page_rects():
        assert _find(calls, "card", r, glow=False) is not None
    # 免责声明：统一 card 底板 + warning 语义柔光，保留暖色警示语义
    disc = _find(calls, "card", disclaimer_rect(), glow=True)
    assert disc is not None and disc["accent"] == "warning"
    dlg.close()


# ----------------------------------------------------------------------
# 2. ActivityDetectDialog Token 角色使用 + 暂停态 disabled
# ----------------------------------------------------------------------
def test_activity_uses_token_panel_roles_and_disabled_state(qapp, isolated_manager, monkeypatch):
    calls = _spy_panels(monkeypatch, ad)
    dlg = _make_activity(enabled=True)
    img = _render_activity(dlg)
    assert not img.isNull()

    roles = Counter(c["role"] for c in calls)
    # panel: Hero + 今日活动时间线 + 蓝牙连接会话；card: 5 张指标卡
    assert roles == {"panel": 3, "card": 5}
    assert all(c["tokens"] is not None and c["tokens"].style == "glass" for c in calls)
    assert all(not c["selected"] and not c["hover"] for c in calls)

    assert _find(calls, "panel", ad._HERO_RECT) is not None
    assert _find(calls, "panel", ad.timeline_rect()) is not None
    assert _find(calls, "panel", ad.session_card_rect()) is not None
    for i in range(5):
        assert _find(calls, "card", ad.metric_rect(i), disabled=False) is not None
    assert all(c["disabled"] is False for c in calls)

    # 关闭/暂停态：5 张指标卡走统一 disabled 态，三大分区仍为 panel
    calls.clear()
    dlg_off = _make_activity(enabled=False)
    _render_activity(dlg_off)
    assert Counter(c["role"] for c in calls) == {"panel": 3, "card": 5}
    for i in range(5):
        assert _find(calls, "card", ad.metric_rect(i), disabled=True) is not None
    for r in (ad._HERO_RECT, ad.timeline_rect(), ad.session_card_rect()):
        hit = _find(calls, "panel", r)
        assert hit is not None and hit["disabled"] is False
    dlg.close()
    dlg_off.close()


# ----------------------------------------------------------------------
# 3. 命中热区（点击 + 拖拽）与改造前完全一致
# ----------------------------------------------------------------------
def test_hrv_info_hit_map_unchanged(qapp):
    dlg = HrvInfoDialog(None)
    digest, labels = _hit_fingerprint_hrv(dlg)
    assert digest == _HRV_HIT_SHA
    assert "close" in labels and "drag" in labels
    dlg.close()


def test_activity_hit_map_unchanged(qapp):
    expected = {
        "drag", "settings", "book", "top_close", "rollover-", "rollover+",
        "enable", "idle-", "idle+", "clear", "close",
    }
    dlg = _make_activity(enabled=True)
    digest, labels = _hit_fingerprint_activity(dlg)
    assert digest == _ACTIVITY_HIT_SHA
    assert expected <= set(labels)
    dlg.close()

    dlg_off = _make_activity(enabled=False)
    digest_off, _labels_off = _hit_fingerprint_activity(dlg_off)
    assert digest_off == _ACTIVITY_HIT_SHA
    dlg_off.close()


# ----------------------------------------------------------------------
# 4. HrvInfoDialog：preview / commit / cancel 回滚 + 新窗口继承
# ----------------------------------------------------------------------
def test_hrv_info_theme_preview_commit_cancel_and_inherit(qapp, isolated_manager):
    dlg = HrvInfoDialog(None)
    isolated_manager.register_window(dlg)

    class PaintCounter(QObject):
        def __init__(self):
            super().__init__()
            self.count = 0

        def eventFilter(self, obj, event):  # noqa: N802 - Qt 接口命名
            if obj is dlg and event.type() == QEvent.Type.Paint:
                self.count += 1
            return False

    counter = PaintCounter()
    dlg.installEventFilter(counter)
    dlg.show()
    qapp.processEvents()
    try:
        glass = _digest(_render_hrv(dlg))
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # 预览深色：触发重绘，整窗透明度不被修改
        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="dark"))
        qapp.processEvents()
        assert counter.count > 0, "主题变化应触发已打开的 HrvInfoDialog 重绘"
        dark = _digest(_render_hrv(dlg))
        assert dark != glass
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # 提交深色：保存并保持
        isolated_manager.commit()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        assert _digest(_render_hrv(dlg)) == dark

        # 新窗口继承已提交的深色主题
        new_dlg = HrvInfoDialog(None)
        assert _digest(_render_hrv(new_dlg)) == dark
        new_dlg.close()

        # 预览浅色：实时变化；取消后回滚到已提交深色
        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="light"))
        qapp.processEvents()
        assert counter.count > 0
        light = _digest(_render_hrv(dlg))
        assert light != dark
        isolated_manager.cancel_preview()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        assert isolated_manager.config.style == "dark"
        assert _digest(_render_hrv(dlg)) == dark
    finally:
        dlg.hide()
        dlg.close()


# ----------------------------------------------------------------------
# 5. ActivityDetectDialog：preview / commit / cancel 回滚 + 新窗口继承
# ----------------------------------------------------------------------
def test_activity_theme_preview_commit_cancel_and_inherit(qapp, isolated_manager):
    dlg = _make_activity(enabled=True)
    isolated_manager.register_window(dlg)

    class PaintCounter(QObject):
        def __init__(self):
            super().__init__()
            self.count = 0

        def eventFilter(self, obj, event):  # noqa: N802 - Qt 接口命名
            if obj is dlg and event.type() == QEvent.Type.Paint:
                self.count += 1
            return False

    counter = PaintCounter()
    dlg.installEventFilter(counter)
    dlg.show()
    qapp.processEvents()
    dlg._timer.stop()
    _populate_activity(dlg)
    try:
        glass = _digest(_render_activity(dlg))
        assert dlg.windowOpacity() == pytest.approx(1.0)

        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="dark"))
        qapp.processEvents()
        assert counter.count > 0, "主题变化应触发已打开的 ActivityDetectDialog 重绘"
        dark = _digest(_render_activity(dlg))
        assert dark != glass
        assert dlg.windowOpacity() == pytest.approx(1.0)

        isolated_manager.commit()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        assert _digest(_render_activity(dlg)) == dark

        new_dlg = _make_activity(enabled=True)
        assert _digest(_render_activity(new_dlg)) == dark
        new_dlg.close()

        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="light"))
        qapp.processEvents()
        assert counter.count > 0
        light = _digest(_render_activity(dlg))
        assert light != dark
        isolated_manager.cancel_preview()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        assert isolated_manager.config.style == "dark"
        assert _digest(_render_activity(dlg)) == dark
    finally:
        dlg._timer.stop()
        dlg.hide()
        dlg.close()


# ----------------------------------------------------------------------
# 6. 四主题渲染差异与浅色主题内部底板可读性
# ----------------------------------------------------------------------
def test_hrv_activity_four_themes_render_distinct_and_light_surfaces_readable(qapp, isolated_manager):
    configs = {
        "glass": AuxAppearanceConfig(style="glass"),
        "dark": AuxAppearanceConfig(style="dark"),
        "light": AuxAppearanceConfig(style="light"),
        "custom": AuxAppearanceConfig(
            style="custom", bg_color="#4A3B66", bg_opacity=90,
            border_color="#9E8CC7", border_opacity=55,
        ),
    }
    hrv_digests: dict[str, str] = {}
    act_digests: dict[str, str] = {}
    hrv_light: QImage | None = None
    act_light: QImage | None = None
    for style, cfg in configs.items():
        isolated_manager.preview(cfg)
        hrv = HrvInfoDialog(None)
        img = _render_hrv(hrv)
        hrv_digests[style] = _digest(img)
        if style == "light":
            hrv_light = img
        hrv.close()

        act = _make_activity(enabled=True)
        img2 = _render_activity(act)
        act_digests[style] = _digest(img2)
        if style == "light":
            act_light = img2
        act.close()

    assert len(set(hrv_digests.values())) == 4
    assert len(set(act_digests.values())) == 4

    def luma(img: QImage, x: int, y: int) -> float:
        px = img.pixelColor(x, y)
        return 0.2126 * px.red() + 0.7152 * px.green() + 0.0722 * px.blue()

    # 浅色主题下内部底板（panel / card / muted）仍须保持深色可读
    assert hrv_light is not None and act_light is not None
    for x, y in ((40, 80), (40, 350), (40, 445), (40, 575)):
        assert luma(hrv_light, x, y) < 120.0, f"浅色主题 HrvInfo({x},{y}) 底板过亮"
    for x, y in ((50, 100), (40, 240), (40, 360), (40, 580)):
        assert luma(act_light, x, y) < 120.0, f"浅色主题 Activity({x},{y}) 底板过亮"


# ----------------------------------------------------------------------
# 7. 已验收窗口视觉基线保持不变
# ----------------------------------------------------------------------
class _FakeSettingsWin:
    def __init__(self, cfg):
        self._cfg = cfg.clone()
        self.cfg = cfg.clone()

    def begin_preview(self, cfg):
        self.cfg = cfg.clone()

    def set_preview_zone(self, zone):
        pass

    def update_preview(self, cfg):
        self.cfg = cfg.clone()

    def toggle_preview(self, enabled):
        pass

    def end_preview(self):
        pass

    def apply_config(self, cfg):
        self.cfg = cfg.clone()


def _populate_showcase_like_baseline(dlg: fsd.FeatureShowcaseDialog) -> None:
    """与 capture_feature_showcase_baseline.py 相同的确定性快照，用于复核阶段三基线。"""
    today = _dt.date.today().isoformat()
    base_ts = 1766764800.0
    recent = []
    for i in range(90):
        t = base_ts + i * 3.0
        recent.append({
            "ts": t, "day": today, "rw": 0.02,
            "bpm": 68.0 + 11.0 * ((i % 13) / 12.0),
            "rmssd": 38.0 + 16.0 * ((i % 17) / 16.0),
            "pnn50": 21.0 + 12.0 * ((i % 11) / 10.0),
            "sdnn": 52.0 + 18.0 * ((i % 15) / 14.0),
            "lf_hf": 1.15 + 0.8 * ((i % 9) / 8.0),
            "resp": 14.0 + 3.0 * ((i % 7) / 6.0),
        })
    dlg._recent = recent
    dlg._snap = SimpleNamespace(
        hr=74.0, rmssd_30=46.8, pnn50_60=28.4, sdnn_300=64.2,
        lf_hf=1.36, resp_rate=15.2,
        rmssd_approx=False, pnn50_approx=False, sdnn_approx=True,
        lf_hf_approx=True, resp_approx=False,
    )
    dlg._daily = {
        "avg_bpm": 74.0, "max_bpm": 112.0, "min_bpm": 58.0,
        "avg_rmssd": 43.6, "high_pct": 9.4, "sample_count": 318,
        "high_seconds": 328.0, "total_seconds": 3480.0,
        "focus_seconds": 1860.0, "distract_count": 4,
        "avg_pnn50": 25.2, "avg_sdnn": 59.4,
        "report_path": "/tmp/report_demo.html",
    }
    dlg._hrv_day = {
        "effective_seconds": 10980.0, "cap_hours": 6.0,
        "gaps": [
            {"start": base_ts + 240.0, "end": base_ts + 365.0,
             "seconds": 125.0, "reason": "手环信号弱", "open": False},
            {"start": base_ts + 1520.0, "end": base_ts + 1598.0,
             "seconds": 78.0, "reason": "佩戴松动", "open": False},
        ],
    }
    trend = []
    for i in range(14):
        day = (_dt.date.today() - _dt.timedelta(days=13 - i)).isoformat()
        trend.append({
            "day": day,
            "avg_bpm": 68.0 + 1.2 * i + (i % 3),
            "avg_rmssd": 36.0 + 2.1 * i - (i % 2),
            "high_pct": 7.0 + 0.6 * i,
            "sample_count": 280 + i * 3,
        })
    dlg._trend = trend
    dlg._hrv_weighted = {
        "has_data": True, "cap_hours": 6.0, "days_with_data": 7,
        "avg": {"rmssd": 39.8},
    }
    dlg._hourly = [
        {"label": f"{h:02d}", "rest": 18 + (h * 7) % 23,
         "normal": 14 + (h * 5) % 19, "high": 3 + (h * 3) % 9}
        for h in range(24)
    ]
    dlg._hourly_period = [
        {"label": "夜间", "rest": 42, "normal": 16, "high": 4},
        {"label": "上午", "rest": 24, "normal": 38, "high": 12},
        {"label": "下午", "rest": 19, "normal": 35, "high": 16},
        {"label": "晚间", "rest": 30, "normal": 27, "high": 8},
    ]


def test_accepted_windows_visual_baselines_unchanged(
    qapp, isolated_manager, frozen_showcase_time, monkeypatch, tmp_path
):
    # ---- SettingsDialog（阶段一参考基准）----
    monkeypatch.setattr(time, "monotonic", lambda: 0.0)
    cfg = BgCfg()
    base = tmp_path / "background.ini"
    cfg.save(base)
    sdlg = sd.SettingsDialog(None, cfg, _FakeSettingsWin(cfg), base)
    try:
        sdlg._reveal = 1.0
        sdlg._t0 = 0.0
        sdlg._scroll_y = 0.0
        sdlg._clamp_scroll()
        sdlg._invalidate()
        sdlg._render_content_cache()

        sdlg.resize(620, 860)
        sdlg.show()
        qapp.processEvents()
        img_top = _render(sdlg, 620, 860)
        assert _digest(img_top) == _BASELINE_SETTINGS_TOP

        L = sdlg._layout()
        sdlg._scroll_y = max(0.0, float(L["aux_title"]) - float(sd._BODY_TOP) - 8.0)
        sdlg._clamp_scroll()
        sdlg._invalidate()
        sdlg._render_content_cache()
        sdlg.resize(620, 860)
        sdlg.show()
        qapp.processEvents()
        img_aux = _render(sdlg, 620, 860)
        assert _digest(img_aux) == _BASELINE_SETTINGS_AUX
    finally:
        try:
            sdlg.reject()
        except Exception:
            pass

    # ---- ModeCenterDialog（阶段二）----
    m_dlg = mcd.ModeCenterDialog(None, store=FeatureStore(None), runtime=None, initial_fid=12)
    m_dlg._clock = lambda: 0.0
    m_dlg._t0 = 0.0
    m_dlg._refresh_live()
    try:
        img = _render(m_dlg, mcd.MW, mcd.MH)
        assert _digest(img) == _BASELINE_MODE_CENTER
    finally:
        m_dlg.close()

    # ---- FeatureShowcaseDialog（阶段三）：默认关闭态 + 启用 HRV 页 ----
    store_off = FeatureStore(None)
    f_off = fsd.FeatureShowcaseDialog(None, feature_spec(7), store_off, runtime=None)
    f_off._data_timer.stop()
    f_off._anim_timer.stop()
    f_off._t0 = 1000.0
    f_off._page_t = 1.0
    try:
        f_off._refresh_data()
        img = _render(f_off, fsd.FW, fsd.FH)
        assert _digest(img) == _BASELINE_SHOWCASE_DISABLED
    finally:
        f_off.close()

    store_on = FeatureStore(None)
    store_on.set_enabled(7, True)
    f_on = fsd.FeatureShowcaseDialog(None, feature_spec(7), store_on, runtime=None)
    f_on._data_timer.stop()
    f_on._anim_timer.stop()
    f_on._t0 = 1000.0
    f_on._page_t = 1.0
    try:
        _populate_showcase_like_baseline(f_on)
        f_on.page_key = "hrv"
        f_on.fid = 7
        f_on.spec = feature_spec(7)
        f_on._focus_fid = 7
        f_on._hover_key = ""
        f_on._page_t = 1.0
        img = _render(f_on, fsd.FW, fsd.FH)
        assert _digest(img) == _BASELINE_SHOWCASE_HRV
    finally:
        f_on.close()