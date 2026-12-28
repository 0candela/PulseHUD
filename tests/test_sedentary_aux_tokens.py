"""SedentaryDialog 内部底板接入 AuxVisualTokens 的回归测试（第四阶段 B）。

覆盖：
  · SedentaryDialog：Hero / 今日久坐段 / 近 7 天趋势为 panel，4 张指标卡为 card
    （关闭态走统一 disabled 态），久坐段行为 muted（进行中行使用 selected + warning 语义），
    趋势绘图区为 canvas；
  · 改造前后命中热区（点击 + 拖拽）在启用 / 关闭 / 悬停三态下完全一致；
  · 主题 preview / commit / cancel 回滚与已打开窗口实时刷新、新窗口继承当前主题；
  · 玻璃 / 深色 / 浅色 / 自定义四主题渲染差异与浅色主题内部底板可读性；
  · 已验收的 SettingsDialog、ModeCenterDialog、FeatureShowcaseDialog、HrvInfoDialog、
    ActivityDetectDialog 默认玻璃视觉基线不变。
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import os
import tempfile
import time
from collections import Counter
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
from heartwidget.ui.dialogs import sedentary_dialog as sdlg  # noqa: E402
from heartwidget.ui.dialogs import settings_dialog as sd  # noqa: E402
from heartwidget.ui.dialogs.activity_detect_dialog import ActivityDetectDialog  # noqa: E402
from heartwidget.ui.dialogs.hrv_info_dialog import HrvInfoDialog  # noqa: E402
from heartwidget.ui.dialogs.sedentary_dialog import SedentaryDialog  # noqa: E402

# 改造前基线脚本 capture_sedentary_baseline.py 记录的命中热区指纹（step=4）
_SEDENTARY_HIT_SHA = "36ff4f30fc0f112e0abb0d6c8b7b62de2d4dafde7863103c661e427fa94ad6fc"
_SEDENTARY_HIT_LABELS = {
    "drag": 1558, "settings": 56, "book": 56, "top_close": 56,
    "thresh-": 63, "thresh+": 63, "enable": 84, "snooze": 192,
    "ignore": 160, "close": 198,
}

# 已验收窗口的默认玻璃视觉基线（阶段一~四 A 复核，SHA-256）
_BASELINE_SETTINGS_TOP = "99aafba02402b028a237f6e43c3de3cee54fa2c1d831c2edd241df271fca6552"
_BASELINE_SETTINGS_AUX = "90f2b49348631ab18794ec65e66efbdbe451388456e563345c3a5731cca78e74"
_BASELINE_MODE_CENTER = "01f62eef7162adf9d8055aa27ea7331f1aa11af12cd414e4e1c9a1add9ecb461"
_BASELINE_SHOWCASE_DISABLED = "50b4a32bf7e6603d9367f0af102daeff4bae4d73f4d343995536f400e507aa39"
_BASELINE_SHOWCASE_HRV = "5af55a557fbe68b06e2233ffe5a1c56085677fb6058e585c1a7fd247f73d0fe6"
_BASELINE_SHOWCASE_DAILY = "8d4d4bb63d8f546a97f09adee88705520a36697c383b75c9d5daf6cb40ffd102"
_BASELINE_SHOWCASE_TREND = "ca74a109ba5b90f1f24cfbc885073ff7b3437d9d7a6b0025d05b02dda77a76f1"
_BASELINE_SHOWCASE_HOUR = "ccfac59f459e5fa453259294e6f6297528f58d97cb4708015b55c2ae63fc5d8e"
_BASELINE_HRV_INFO = "70eb83d62e7244e7831f6b89809dd76d2489be3925b5e34bccc3b78b0b1c4c15"
_BASELINE_ACTIVITY_ENABLED = "b86812e857ebef27f75164bc4b49d5f81dbfc52442042a0d91deb7db8a7c3094"
_BASELINE_ACTIVITY_DISABLED = "6e7d8837b43584fdb9541a54a0b75fdb1b3adfb8f64d078b8faecf726718feda"
_BASELINE_ACTIVITY_HOVER = "8890d744162b6a8ec815414cf6b997f3d01bcf8abe65a12c7bd24eb72df37aae"

_BASE_TS = 1766764800.0
_DAY = "2026-12-26"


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


@pytest.fixture()
def frozen_showcase_date(monkeypatch, request):
    fixed = _dt.date.fromisoformat(_DAY)

    class _FixedDate(_dt.date):
        @classmethod
        def today(cls):
            return fixed

    proxy = SimpleNamespace(date=_FixedDate, timedelta=_dt.timedelta)
    monkeypatch.setattr(request.module, "_dt", proxy)
    monkeypatch.setattr(fsd, "_dt", proxy)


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


def _render_sedentary(dlg: SedentaryDialog) -> QImage:
    return _render(dlg, sdlg.MW, sdlg.MH)


def _render_activity(dlg: ActivityDetectDialog) -> QImage:
    return _render(dlg, ad.MW, ad.MH)


def _ts(day: str, hh: int, mm: int = 0, ss: int = 0) -> float:
    return time.mktime(time.strptime(f"{day} {hh:02d}:{mm:02d}:{ss:02d}", "%Y-%m-%d %H:%M:%S"))


def _make_snapshot(*, enabled: bool = True, mode: str = "normal") -> sdlg.SedentarySnapshot:
    """与 capture_sedentary_baseline.py 相同的确定性快照：4 段（最近 3 段可见，最后一段进行中）。"""
    d = _DAY
    s1 = {"start": _ts(d, 8, 40), "end": _ts(d, 9, 25), "seconds": 45 * 60.0}
    s2 = {"start": _ts(d, 9, 45), "end": _ts(d, 10, 12), "seconds": 27 * 60.0}
    s3 = {"start": _ts(d, 14, 5), "end": _ts(d, 14, 50), "seconds": 45 * 60.0}
    if mode == "alert":
        cur_seconds = 47 * 60.0
        cur_end = _ts(d, 16, 17)
        longest = 47 * 60.0
        total = 45 * 60.0 + 27 * 60.0 + 45 * 60.0 + 47 * 60.0
    else:
        cur_seconds = 32 * 60.0
        cur_end = _ts(d, 16, 2)
        longest = 45 * 60.0
        total = 45 * 60.0 + 27 * 60.0 + 45 * 60.0 + 32 * 60.0
    s4 = {"start": _ts(d, 15, 30), "end": cur_end, "seconds": cur_seconds, "current": True}
    sessions = (s1, s2, s3, s4)
    history_totals = (5400.0, 7200.0, 0.0, 8100.0, 6600.0, 4020.0, total)
    days = ["2026-12-20", "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25", "2026-12-26"]
    history = tuple(
        {"day": day, "total_seconds": val, "is_today": i == 6}
        for i, (day, val) in enumerate(zip(days, history_totals))
    )
    if not enabled:
        return sdlg.SedentarySnapshot(
            day=d, enabled=False, available=True, sitting=False,
            current_seconds=0.0, current_start=0.0, idle_seconds=42.0,
            total_seconds=45 * 60.0 + 27 * 60.0 + 45 * 60.0 + 32 * 60.0,
            longest_seconds=45 * 60.0, sessions=sessions, breaks_count=3, alerts=2,
            ignored=False, threshold_min=45.0, snooze_min=10, break_seconds=300.0,
            snooze_until=0.0, alert_due=False, history=history,
        )
    return sdlg.SedentarySnapshot(
        day=d, enabled=True, available=True, sitting=True,
        current_seconds=cur_seconds, current_start=_ts(d, 15, 30), idle_seconds=0.2,
        total_seconds=total, longest_seconds=longest, sessions=sessions,
        breaks_count=3, alerts=2 if mode == "alert" else 1, ignored=False,
        threshold_min=45.0, snooze_min=10, break_seconds=300.0,
        snooze_until=0.0, alert_due=False, history=history,
    )


def _apply_snapshot(dlg: SedentaryDialog, *, enabled: bool = True, mode: str = "normal") -> None:
    dlg._snap = _make_snapshot(enabled=enabled, mode=mode)
    dlg._enabled = bool(dlg._snap.enabled)
    dlg._status = ""
    dlg._hover = ""
    dlg._refresh()


def _make_sedentary(*, enabled: bool = True, mode: str = "normal") -> SedentaryDialog:
    dlg = SedentaryDialog(None, runtime=None, store=None)
    _apply_snapshot(dlg, enabled=enabled, mode=mode)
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
          disabled: bool | None = None, selected: bool | None = None) -> dict | None:
    for c in calls:
        if c["role"] != role or not _same_rect(c["rect"], rect):
            continue
        if disabled is not None and c["disabled"] is not disabled:
            continue
        if selected is not None and c["selected"] is not selected:
            continue
        return c
    return None


def _hit_fingerprint_sedentary(dlg: SedentaryDialog, step: int = 4) -> tuple[str, dict[str, int]]:
    labels: dict[str, int] = {}
    h = hashlib.sha256()
    for y in range(0, int(sdlg.MH), step):
        for x in range(0, int(sdlg.MW), step):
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


def _populate_activity(dlg: ActivityDetectDialog) -> None:
    """与四阶段 A 基线脚本一致的活动快照，用于复核 ActivityDetectDialog 基线。"""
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


# ----------------------------------------------------------------------
# 1. SedentaryDialog Token 角色使用（启用 / 关闭态）
# ----------------------------------------------------------------------
def test_sedentary_dialog_uses_token_panel_roles(qapp, isolated_manager, monkeypatch):
    calls = _spy_panels(monkeypatch, sdlg)
    dlg = _make_sedentary(enabled=True)
    img = _render_sedentary(dlg)
    assert not img.isNull()

    roles = Counter(c["role"] for c in calls)
    # panel: Hero + 今日久坐段 + 近 7 天趋势；card: 4 指标卡；muted: 3 行久坐段；canvas: 趋势绘图区
    assert roles == {"panel": 3, "card": 4, "muted": 3, "canvas": 1}
    assert all(c["tokens"] is not None and c["tokens"].style == "glass" for c in calls)
    assert all(not c["hover"] and not c["disabled"] and not c["glow"] for c in calls)

    assert _find(calls, "panel", sdlg._HERO_RECT) is not None
    assert _find(calls, "panel", sdlg.sessions_card_rect()) is not None
    assert _find(calls, "panel", sdlg.trend_card_rect()) is not None
    for i in range(4):
        assert _find(calls, "card", sdlg.metric_rect(i), disabled=False) is not None

    # 三行久坐段：普通行为 muted；进行中行使用统一 selected 态并保留 warning 暖色语义
    r = sdlg.sessions_card_rect()
    y0 = r.y() + sdlg._SESSION_HEADER_H + 2.0
    for i in range(3):
        row = QRectF(r.x() + 10.0, y0 + i * sdlg._SESSION_ROW_H, r.width() - 20.0, 36.0)
        hit = _find(calls, "muted", row)
        assert hit is not None
        if i == 2:
            assert hit["selected"] is True and hit["accent"] == "warning"
        else:
            assert hit["selected"] is False
    selected_calls = [c for c in calls if c["selected"]]
    assert len(selected_calls) == 1 and selected_calls[0]["accent"] == "warning"

    # 趋势绘图区使用 canvas 角色
    r2 = sdlg.trend_card_rect()
    plot = QRectF(r2.x() + 18.0, r2.y() + 32.0, r2.width() - 36.0, r2.height() - 56.0)
    assert _find(calls, "canvas", plot) is not None

    # 关闭态：4 张指标卡走统一 disabled 态；三大分区仍为 panel；命中/渲染不崩溃
    calls.clear()
    dlg_off = _make_sedentary(enabled=False)
    img_off = _render_sedentary(dlg_off)
    assert not img_off.isNull()
    assert Counter(c["role"] for c in calls) == {"panel": 3, "card": 4, "muted": 3, "canvas": 1}
    for i in range(4):
        assert _find(calls, "card", sdlg.metric_rect(i), disabled=True) is not None
    for rect in (sdlg._HERO_RECT, sdlg.sessions_card_rect(), sdlg.trend_card_rect()):
        panel = _find(calls, "panel", rect)
        assert panel is not None and panel["disabled"] is False
    dlg.close()
    dlg_off.close()


# ----------------------------------------------------------------------
# 2. 四主题渲染差异与浅色主题内部底板可读性
# ----------------------------------------------------------------------
def test_sedentary_dialog_four_themes_render_distinct_and_light_surfaces_readable(
    qapp, isolated_manager, monkeypatch
):
    calls = _spy_panels(monkeypatch, sdlg)
    configs = {
        "glass": AuxAppearanceConfig(style="glass"),
        "dark": AuxAppearanceConfig(style="dark"),
        "light": AuxAppearanceConfig(style="light"),
        "custom": AuxAppearanceConfig(
            style="custom", bg_color="#4A3B66", bg_opacity=90,
            border_color="#9E8CC7", border_opacity=55,
        ),
    }
    digests: dict[str, str] = {}
    light_img: QImage | None = None
    custom_img: QImage | None = None
    for style, cfg in configs.items():
        isolated_manager.preview(cfg)
        calls.clear()
        dlg = _make_sedentary(enabled=True)
        img = _render_sedentary(dlg)
        digests[style] = _digest(img)
        assert calls, f"{style} 主题下应调用 draw_aux_panel"
        assert all(c["tokens"] is not None and c["tokens"].style == style for c in calls)
        if style == "light":
            light_img = img
        if style == "custom":
            custom_img = img
        dlg.close()

    assert len(set(digests.values())) == 4

    def luma(img: QImage, x: int, y: int) -> float:
        px = img.pixelColor(x, y)
        return 0.2126 * px.red() + 0.7152 * px.green() + 0.0722 * px.blue()

    # 浅色主题下内部底板（panel / card / muted / canvas）仍须保持深色可读
    assert light_img is not None
    for x, y in ((50, 100), (40, 298), (32, 390), (300, 390), (35, 588), (272, 620)):
        assert luma(light_img, x, y) < 120.0, f"浅色主题 Sedentary({x},{y}) 底板过亮"

    # 自定义紫色主题：Hero 底板响应自定义底色（保留蓝紫倾向）
    assert custom_img is not None
    px = custom_img.pixelColor(50, 100)
    assert px.blue() > px.green() and px.red() > px.green()


# ----------------------------------------------------------------------
# 3. 命中热区（点击 + 拖拽）与改造前完全一致
# ----------------------------------------------------------------------
def test_sedentary_dialog_hit_maps_unchanged(qapp):
    dlg = _make_sedentary(enabled=True)
    digest, labels = _hit_fingerprint_sedentary(dlg)
    assert digest == _SEDENTARY_HIT_SHA
    assert labels == _SEDENTARY_HIT_LABELS
    dlg.close()

    dlg_off = _make_sedentary(enabled=False)
    digest_off, labels_off = _hit_fingerprint_sedentary(dlg_off)
    assert digest_off == _SEDENTARY_HIT_SHA
    assert labels_off == _SEDENTARY_HIT_LABELS
    dlg_off.close()

    dlg_hover = _make_sedentary(enabled=True)
    dlg_hover._hover = "snooze"
    digest_hover, labels_hover = _hit_fingerprint_sedentary(dlg_hover)
    assert digest_hover == _SEDENTARY_HIT_SHA
    assert labels_hover == _SEDENTARY_HIT_LABELS
    dlg_hover.close()


# ----------------------------------------------------------------------
# 4. SedentaryDialog：preview / commit / cancel 回滚 + 新窗口继承
# ----------------------------------------------------------------------
def test_sedentary_theme_preview_commit_cancel_and_inherit(qapp, isolated_manager):
    dlg = _make_sedentary(enabled=True)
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
    _apply_snapshot(dlg, enabled=True)
    try:
        glass = _digest(_render_sedentary(dlg))
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # 预览深色：触发重绘，整窗透明度不被修改
        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="dark"))
        qapp.processEvents()
        assert counter.count > 0, "主题变化应触发已打开的 SedentaryDialog 重绘"
        dark = _digest(_render_sedentary(dlg))
        assert dark != glass
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # 提交深色：保存并保持
        isolated_manager.commit()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        assert _digest(_render_sedentary(dlg)) == dark

        # 新窗口继承已提交的深色主题
        new_dlg = _make_sedentary(enabled=True)
        assert _digest(_render_sedentary(new_dlg)) == dark
        new_dlg.close()

        # 预览浅色：实时变化；取消后回滚到已提交深色
        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="light"))
        qapp.processEvents()
        assert counter.count > 0
        light = _digest(_render_sedentary(dlg))
        assert light != dark
        isolated_manager.cancel_preview()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        assert isolated_manager.config.style == "dark"
        assert _digest(_render_sedentary(dlg)) == dark
    finally:
        dlg._timer.stop()
        dlg.hide()
        dlg.close()


# ----------------------------------------------------------------------
# 5. 已验收窗口视觉基线保持不变（Settings / ModeCenter / Showcase / Hrv / Activity）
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
    qapp, isolated_manager, frozen_showcase_time, frozen_showcase_date,
    monkeypatch, tmp_path
):
    # ---- SettingsDialog（阶段一参考基准）----
    monkeypatch.setattr(time, "monotonic", lambda: 0.0)
    cfg = BgCfg()
    base = tmp_path / "background.ini"
    cfg.save(base)
    settings_dlg = sd.SettingsDialog(None, cfg, _FakeSettingsWin(cfg), base)
    try:
        settings_dlg._reveal = 1.0
        settings_dlg._t0 = 0.0
        settings_dlg._scroll_y = 0.0
        settings_dlg._clamp_scroll()
        settings_dlg._invalidate()
        settings_dlg._render_content_cache()

        settings_dlg.resize(620, 860)
        settings_dlg.show()
        qapp.processEvents()
        img_top = _render(settings_dlg, 620, 860)
        assert _digest(img_top) == _BASELINE_SETTINGS_TOP

        layout = settings_dlg._layout()
        settings_dlg._scroll_y = max(0.0, float(layout["aux_title"]) - float(sd._BODY_TOP) - 8.0)
        settings_dlg._clamp_scroll()
        settings_dlg._invalidate()
        settings_dlg._render_content_cache()
        settings_dlg.resize(620, 860)
        settings_dlg.show()
        qapp.processEvents()
        img_aux = _render(settings_dlg, 620, 860)
        assert _digest(img_aux) == _BASELINE_SETTINGS_AUX
    finally:
        try:
            settings_dlg.reject()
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

    # ---- FeatureShowcaseDialog（阶段三）：默认关闭态 + 启用四页 ----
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
        for page, fid, expected in (
            ("hrv", 7, _BASELINE_SHOWCASE_HRV),
            ("daily", 29, _BASELINE_SHOWCASE_DAILY),
            ("trend", 30, _BASELINE_SHOWCASE_TREND),
            ("hour", 31, _BASELINE_SHOWCASE_HOUR),
        ):
            f_on.page_key = page
            f_on.fid = fid
            f_on.spec = feature_spec(fid)
            f_on._focus_fid = 7
            f_on._hover_key = ""
            f_on._page_t = 1.0
            img = _render(f_on, fsd.FW, fsd.FH)
            assert _digest(img) == expected, f"FeatureShowcase {page} 基线发生变化"
    finally:
        f_on.close()

    # ---- HrvInfoDialog（阶段四 A）----
    hrv = HrvInfoDialog(None)
    try:
        img = _render(hrv, hid.IW, hid.IH)
        assert _digest(img) == _BASELINE_HRV_INFO
    finally:
        hrv.close()

    # ---- ActivityDetectDialog（阶段四 A）：启用 / 关闭 / 悬停 ----
    act = _make_activity(enabled=True)
    act_off = _make_activity(enabled=False)
    try:
        img = _render(act, ad.MW, ad.MH)
        assert _digest(img) == _BASELINE_ACTIVITY_ENABLED
        img_off = _render(act_off, ad.MW, ad.MH)
        assert _digest(img_off) == _BASELINE_ACTIVITY_DISABLED
        act._hover = "clear"
        img_hover = _render(act, ad.MW, ad.MH)
        assert _digest(img_hover) == _BASELINE_ACTIVITY_HOVER
    finally:
        act.close()
        act_off.close()