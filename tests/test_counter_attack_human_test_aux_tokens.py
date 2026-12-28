"""CounterAttackDialog / HumanTestDialog 内部底板接入 AuxVisualTokens 的回归测试（第四阶段 C）。

覆盖：
  · CounterAttackDialog：Hero / 最近记录为 panel，4 张指标卡为 card（关闭态 disabled）；
  · HumanTestDialog：综合判定 / 最近变化记录为 panel，4 张对比卡为 card（未开始且无会话时 disabled）；
  · 两窗口四种主题渲染差异、内部底板可读性与自定义色响应；
  · 主题 preview 实时刷新、commit 保留、cancel 回滚、新窗口继承当前主题，windowOpacity 始终 1.0；
  · 改造前后窗口尺寸、布局矩形、定时器间隔与命中热区指纹完全一致；
  · 保留各自功能语义色（反击：守护青 / 连败橙 / 反击粉 / 拒绝灰；测试：人类青 / 伪人红 / 待测黄 / 观察灰）。
"""

from __future__ import annotations

import hashlib
import os
import time
from collections import Counter

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QByteArray, QBuffer, QEvent, QIODevice, QObject, QPoint, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.features.counter_attack import CounterAttackEvent, CounterAttackSnapshot  # noqa: E402
from heartwidget.features.human_test import HumanEvent, HumanSnapshot  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import AuxThemeManager, set_active_manager  # noqa: E402
from heartwidget.ui.dialogs import counter_attack_dialog as cad  # noqa: E402
from heartwidget.ui.dialogs import human_test_dialog as htd  # noqa: E402
from heartwidget.ui.dialogs.counter_attack_dialog import CounterAttackDialog  # noqa: E402
from heartwidget.ui.dialogs.human_test_dialog import HumanTestDialog  # noqa: E402

# 改造前基线脚本 capture_counter_human_baseline.py 记录的命中热区指纹（step=4）
_COUNTER_HIT_SHA = "9349222fd2fa8d6c0c71e07ba4d903a5c37841a6fd97d6536571b69d9acb0e27"
_COUNTER_HIT_LABELS = {
    "drag": 1558, "settings": 56, "book": 56, "top_close": 56,
    "start": 351, "defeat": 288, "force": 243, "reset": 135, "close": 198,
}
_HUMAN_HIT_SHA = "69ace38ae9d45e77efa943c9d20800d0a71c167915e5305fac524a31e9ec1f77"
_HUMAN_HIT_LABELS = {
    "drag": 1558, "settings": 56, "book": 56, "top_close": 56,
    "start": 387, "reset": 225, "close": 198,
}

# 改造前基线记录的窗口布局（QRectF: x, y, w, h）
_COUNTER_LAYOUT_RECTS = {
    "top_close": (570.0, 16.0, 28.0, 28.0),
    "settings": (498.0, 16.0, 28.0, 28.0),
    "book": (534.0, 16.0, 28.0, 28.0),
    "close": (508.0, 594.0, 86.0, 34.0),
    "start": (26.0, 594.0, 154.0, 34.0),
    "defeat": (188.0, 594.0, 126.0, 34.0),
    "force": (322.0, 594.0, 108.0, 34.0),
    "reset": (438.0, 594.0, 60.0, 34.0),
    "hero": (26.0, 54.0, 568.0, 156.0),
    "timeline": (26.0, 324.0, 568.0, 204.0),
}
_COUNTER_METRICS = (
    (26.0, 222.0, 136.0, 88.0), (170.0, 222.0, 136.0, 88.0),
    (314.0, 222.0, 136.0, 88.0), (458.0, 222.0, 136.0, 88.0),
)
_HUMAN_LAYOUT_RECTS = {
    "top_close": (570.0, 16.0, 28.0, 28.0),
    "settings": (498.0, 16.0, 28.0, 28.0),
    "book": (534.0, 16.0, 28.0, 28.0),
    "close": (508.0, 634.0, 86.0, 34.0),
    "start": (26.0, 634.0, 172.0, 34.0),
    "reset": (208.0, 634.0, 96.0, 34.0),
    "hero": (26.0, 54.0, 568.0, 116.0),
    "timeline": (26.0, 410.0, 568.0, 170.0),
}
_HUMAN_SCHEMES = (
    (26.0, 180.0, 279.0, 94.0), (315.0, 180.0, 279.0, 94.0),
    (26.0, 284.0, 279.0, 94.0), (315.0, 284.0, 279.0, 94.0),
)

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


def _render(widget, w: float, h: float) -> QImage:
    img = QImage(int(w), int(h), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    widget.render(p, QPoint(0, 0))
    p.end()
    return img


def _rect_close(a: QRectF, b: tuple[float, float, float, float]) -> bool:
    x, y, w, h = b
    return (abs(a.x() - x) < 1e-6 and abs(a.y() - y) < 1e-6
            and abs(a.width() - w) < 1e-6 and abs(a.height() - h) < 1e-6)


def _ts(hh: int, mm: int, ss: int = 0) -> float:
    return time.mktime(time.strptime(f"{_DAY} {hh:02d}:{mm:02d}:{ss:02d}", "%Y-%m-%d %H:%M:%S"))


def _counter_snapshot(state: str) -> CounterAttackSnapshot:
    if state == "disabled":
        return CounterAttackSnapshot()
    events = (
        CounterAttackEvent(1, _ts(9, 41, 12), 10.0, "defeat", "受挫 #1", 76, True, True,
                           "心率合理 · 计入连败（1/3）"),
        CounterAttackEvent(2, _ts(9, 44, 30), 40.0, "tilt", "疑似破防", 88, True, True,
                           "4 秒内急升 +14 BPM，辅助计入连败（2/3）"),
        CounterAttackEvent(3, _ts(9, 46, 5), 70.0, "rejected", "受挫拒绝", 142, False, False,
                           "心率 142 BPM 超出合理区间，本次未计入连败"),
        CounterAttackEvent(4, _ts(9, 48, 20), 100.0, "trigger", "反击触发", 84, True, True,
                           "3 次受挫达标，开始播放反击音乐"),
        CounterAttackEvent(5, _ts(9, 51, 8), 140.0, "defeat", "受挫 #1", 80, True, True,
                           "冷却结束 · 新一轮连败（1/3）"),
    )
    if state == "guard":
        return CounterAttackSnapshot(
            enabled=True, active=True, defeat_count=4, recent_count=2, needed=3, window_s=180.0,
            current_bpm=78, hr_min=50, hr_max=125, hr_ok=True, hr_label="心率合理",
            trigger_count=1, trigger_serial=1, last_trigger_ts=_ts(9, 48, 20),
            cooldown_remaining_s=0.0, events=events[:4], summary_text="守护中",
        )
    return CounterAttackSnapshot(
        enabled=True, active=True, defeat_count=4, recent_count=0, needed=3, window_s=180.0,
        current_bpm=88, hr_min=50, hr_max=125, hr_ok=True, hr_label="心率合理",
        trigger_count=2, trigger_serial=2, last_trigger_ts=_ts(9, 48, 20),
        cooldown_remaining_s=32.0, events=events, summary_text="反击中",
    )


def _human_snapshot(state: str) -> HumanSnapshot:
    if state == "idle":
        return HumanSnapshot(verdict_hint="点击下方「开始人类测试」开始实时比对")
    if state == "human":
        events = (
            HumanEvent(1, _ts(9, 41, 12), "rise", 68, 88, 20, 20.0, 60.0, False),
            HumanEvent(2, _ts(9, 43, 30), "fall", 88, 70, -18, 21.0, 51.4, False),
            HumanEvent(3, _ts(9, 46, 5), "rise", 72, 94, 22, 24.0, 55.0, False),
            HumanEvent(4, _ts(9, 48, 20), "fall", 94, 76, -18, 22.0, 49.1, False),
        )
        return HumanSnapshot(
            active=True, has_session=True, verdict="人类", verdict_key="human",
            verdict_hint="心率升降速度符合正常人类范围（正常变化 4 次）",
            elapsed_s=342.0, current_bpm=82, slow_count=0, normal_count=4, total_count=4,
            events=events, last_rise_speed=55.0, last_fall_speed=49.1,
            min_change_bpm=15, slow_bpm_per_min=6, normal_speed_bpm_per_min=12,
            reversal_bpm=5, flat_s=120, flat_range_bpm=2,
            resting_bpm=72, resting_state="normal", resting_low_bpm=60, resting_high_bpm=100,
            hrr_status="normal", hrr_peak_bpm=104, hrr_drop_bpm=18,
            hrr_recovery_bpm=86, hrr_elapsed_s=60.0,
            rhythm_ready=True, rhythm_flat=False, rhythm_range_bpm=14,
        )
    events = (
        HumanEvent(1, _ts(9, 41, 12), "rise", 70, 86, 16, 200.0, 4.8, True),
        HumanEvent(2, _ts(9, 45, 30), "fall", 90, 100, 10, 180.0, 3.3, True),
        HumanEvent(3, _ts(9, 48, 20), "rise", 72, 90, 18, 22.0, 49.1, False),
    )
    return HumanSnapshot(
        active=True, has_session=True, verdict="伪人", verdict_key="fake",
        verdict_hint="当前上升速度 4.8 BPM/分，远低于正常人类；另有其他异常",
        elapsed_s=486.0, current_bpm=96, slow_count=2, normal_count=1, total_count=3,
        events=events, last_rise_speed=4.8, last_fall_speed=3.3,
        live_direction="rise", live_delta_bpm=16, live_speed_bpm_per_min=4.8, live_slow=True,
        min_change_bpm=15, slow_bpm_per_min=6, normal_speed_bpm_per_min=12,
        reversal_bpm=5, flat_s=120, flat_range_bpm=2,
        resting_bpm=110, resting_state="high", resting_low_bpm=60, resting_high_bpm=100,
        hrr_status="slow", hrr_peak_bpm=104, hrr_drop_bpm=2,
        hrr_recovery_bpm=102, hrr_elapsed_s=60.0,
        rhythm_ready=True, rhythm_flat=True, rhythm_range_bpm=1,
    )


def _apply_counter(dlg: CounterAttackDialog, state: str) -> None:
    dlg._timer.stop()
    dlg._snap = _counter_snapshot(state)
    dlg._status = ""
    dlg._hover = ""
    dlg._music_playing = state == "music"
    dlg._music_end_mono = time.monotonic() + 3600.0 if state == "music" else 0.0
    dlg.update()


def _make_counter(state: str = "guard") -> CounterAttackDialog:
    dlg = CounterAttackDialog(None, runtime=None, store=None)
    _apply_counter(dlg, state)
    return dlg


def _apply_human(dlg: HumanTestDialog, state: str) -> None:
    dlg._timer.stop()
    dlg._snap = _human_snapshot(state)
    dlg._status = ""
    dlg._hover = ""
    dlg.update()


def _make_human(state: str = "human") -> HumanTestDialog:
    dlg = HumanTestDialog(None, runtime=None, store=None)
    _apply_human(dlg, state)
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
          disabled: bool | None = None) -> dict | None:
    for c in calls:
        if c["role"] != role or not _rect_close(c["rect"], (
                rect.x(), rect.y(), rect.width(), rect.height())):
            continue
        if disabled is not None and c["disabled"] is not disabled:
            continue
        return c
    return None


def _hit_fingerprint(dlg, w: float, h: float, step: int = 4) -> tuple[str, dict[str, int]]:
    labels: dict[str, int] = {}
    hsh = hashlib.sha256()
    for y in range(0, int(h), step):
        for x in range(0, int(w), step):
            pos = QPointF(float(x), float(y))
            key = dlg._hit_at(pos)
            if not key and pos.y() < 44.0 and not dlg._in_top_controls(pos):
                key = "drag"
            if key:
                labels[key] = labels.get(key, 0) + 1
                hsh.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        hsh.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return hsh.hexdigest(), labels


# ----------------------------------------------------------------------
# 1. 几何、布局常量、定时器与命中热区指纹保持不变
# ----------------------------------------------------------------------
def test_layout_dimensions_timers_and_hit_maps_unchanged(qapp):
    c = _make_counter("guard")
    h = _make_human("human")
    try:
        assert c.windowTitle() == "反击"
        assert (c.width(), c.height()) == (620, 650)
        assert (c.minimumWidth(), c.minimumHeight()) == (620, 650)
        assert (c.maximumWidth(), c.maximumHeight()) == (620, 650)
        assert c._timer.interval() == 200
        c_rects = {
            "top_close": cad.top_close_rect(), "settings": cad.settings_rect(),
            "book": cad.book_rect(), "close": cad.close_rect(), "start": cad.start_rect(),
            "defeat": cad.defeat_rect(), "force": cad.force_rect(), "reset": cad.reset_rect(),
            "hero": cad.hero_rect(), "timeline": cad.timeline_rect(),
        }
        for name, expected in _COUNTER_LAYOUT_RECTS.items():
            assert _rect_close(c_rects[name], expected), f"CounterAttack {name} 布局变化"
        for i, expected in enumerate(_COUNTER_METRICS):
            assert _rect_close(cad.metric_rect(i), expected), f"CounterAttack metric[{i}] 布局变化"
        assert cad._METRIC_Y == 222.0 and cad._METRIC_H == 88.0
        assert cad._ROW_H == 36.0 and cad._MAX_ROWS == 5

        assert h.windowTitle() == "人类测试"
        assert (h.width(), h.height()) == (620, 692)
        assert (h.minimumWidth(), h.minimumHeight()) == (620, 692)
        assert (h.maximumWidth(), h.maximumHeight()) == (620, 692)
        assert h._timer.interval() == 400
        h_rects = {
            "top_close": htd.top_close_rect(), "settings": htd.settings_rect(),
            "book": htd.book_rect(), "close": htd.close_rect(), "start": htd.start_rect(),
            "reset": htd.reset_rect(), "hero": htd.hero_rect(), "timeline": htd.timeline_rect(),
        }
        for name, expected in _HUMAN_LAYOUT_RECTS.items():
            assert _rect_close(h_rects[name], expected), f"HumanTest {name} 布局变化"
        for i, expected in enumerate(_HUMAN_SCHEMES):
            assert _rect_close(htd.scheme_rect(i), expected), f"HumanTest scheme[{i}] 布局变化"
        assert htd._GRID_X == 26.0 and htd._GRID_Y == 180.0
        assert htd._GRID_GAP_X == 10.0 and htd._GRID_GAP_Y == 10.0
        assert htd._CARD_W == 279.0 and htd._CARD_H == 94.0
        assert htd._ROW_H == 34.0 and htd._MAX_ROWS == 4

        # 命中热区指纹：CounterAttack 各状态一致
        for state in ("disabled", "guard", "music"):
            dlg = _make_counter(state)
            digest, labels = _hit_fingerprint(dlg, cad.MW, cad.MH)
            assert digest == _COUNTER_HIT_SHA, f"CounterAttack {state} 命中热区变化"
            assert labels == _COUNTER_HIT_LABELS
            dlg.close()
        hover_c = _make_counter("guard")
        hover_c._hover = "defeat"
        digest, labels = _hit_fingerprint(hover_c, cad.MW, cad.MH)
        assert digest == _COUNTER_HIT_SHA and labels == _COUNTER_HIT_LABELS
        hover_c.close()

        # 命中热区指纹：HumanTest 各状态一致
        for state in ("idle", "human", "fake"):
            dlg = _make_human(state)
            digest, labels = _hit_fingerprint(dlg, htd.MW, htd.MH)
            assert digest == _HUMAN_HIT_SHA, f"HumanTest {state} 命中热区变化"
            assert labels == _HUMAN_HIT_LABELS
            dlg.close()
        hover_h = _make_human("human")
        hover_h._hover = "reset"
        digest, labels = _hit_fingerprint(hover_h, htd.MW, htd.MH)
        assert digest == _HUMAN_HIT_SHA and labels == _HUMAN_HIT_LABELS
        hover_h.close()
    finally:
        c.close()
        h.close()


# ----------------------------------------------------------------------
# 2. CounterAttackDialog Token 角色使用与语义状态
# ----------------------------------------------------------------------
def test_counter_attack_uses_token_panel_roles_and_disabled_state(qapp, isolated_manager, monkeypatch):
    calls = _spy_panels(monkeypatch, cad)
    dlg = _make_counter("guard")
    img = _render(dlg, cad.MW, cad.MH)
    assert not img.isNull()

    roles = Counter(c["role"] for c in calls)
    # panel: Hero + 最近记录；card: 4 张指标卡
    assert roles == {"panel": 2, "card": 4}
    assert all(c["tokens"] is not None and c["tokens"].style == "glass" for c in calls)
    assert all(not c["selected"] and not c["hover"] and not c["glow"] for c in calls)
    assert all(c["disabled"] is False for c in calls)

    assert _find(calls, "panel", cad.hero_rect()) is not None
    assert _find(calls, "panel", cad.timeline_rect()) is not None
    for i in range(4):
        assert _find(calls, "card", cad.metric_rect(i), disabled=False) is not None

    # 守护关闭态：4 张指标卡使用统一 disabled；Hero 与记录面板仍为 panel
    calls.clear()
    dlg_off = _make_counter("disabled")
    img_off = _render(dlg_off, cad.MW, cad.MH)
    assert not img_off.isNull() and _digest(img_off) != _digest(img)
    assert Counter(c["role"] for c in calls) == {"panel": 2, "card": 4}
    for i in range(4):
        assert _find(calls, "card", cad.metric_rect(i), disabled=True) is not None
    for rect in (cad.hero_rect(), cad.timeline_rect()):
        panel = _find(calls, "panel", rect, disabled=False)
        assert panel is not None

    # 反击音乐播放态：面板/卡片角色不变，Hero 状态光条保留粉色反击语义
    calls.clear()
    dlg_music = _make_counter("music")
    img_music = _render(dlg_music, cad.MW, cad.MH)
    assert Counter(c["role"] for c in calls) == {"panel": 2, "card": 4}
    assert _digest(img_music) != _digest(img)
    bar_guard = img.pixelColor(46, 90)
    bar_music = img_music.pixelColor(46, 90)
    assert bar_guard.green() > bar_guard.red()      # 守护中：青色状态光条
    assert bar_music.red() > bar_music.green()      # 反击中：粉色状态光条
    # 事件圆点保留语义色：触发=粉，受挫=橙，拒绝=灰
    assert img_music.pixelColor(43, 351).red() > img_music.pixelColor(43, 351).green()
    dlg.close()
    dlg_off.close()
    dlg_music.close()


# ----------------------------------------------------------------------
# 3. HumanTestDialog Token 角色使用与语义状态
# ----------------------------------------------------------------------
def test_human_test_uses_token_panel_roles_and_disabled_state(qapp, isolated_manager, monkeypatch):
    calls = _spy_panels(monkeypatch, htd)
    dlg = _make_human("human")
    img = _render(dlg, htd.MW, htd.MH)
    assert not img.isNull()

    roles = Counter(c["role"] for c in calls)
    # panel: 综合判定 + 最近变化记录；card: 4 张对比卡（附带标签由语义色绘制）
    assert roles == {"panel": 2, "card": 4}
    assert all(c["tokens"] is not None and c["tokens"].style == "glass" for c in calls)
    assert all(not c["selected"] and not c["hover"] and not c["glow"] for c in calls)
    assert all(c["disabled"] is False for c in calls)
    assert _find(calls, "panel", htd.hero_rect()) is not None
    assert _find(calls, "panel", htd.timeline_rect()) is not None
    for i in range(4):
        assert _find(calls, "card", htd.scheme_rect(i), disabled=False) is not None

    # 未开始且无会话：4 张对比卡走统一 disabled 态
    calls.clear()
    dlg_idle = _make_human("idle")
    img_idle = _render(dlg_idle, htd.MW, htd.MH)
    assert not img_idle.isNull() and _digest(img_idle) != _digest(img)
    assert Counter(c["role"] for c in calls) == {"panel": 2, "card": 4}
    for i in range(4):
        assert _find(calls, "card", htd.scheme_rect(i), disabled=True) is not None
    for rect in (htd.hero_rect(), htd.timeline_rect()):
        assert _find(calls, "panel", rect, disabled=False) is not None

    # 伪人态：仍使用 card + panel，红色/黄色/绿色语义由调用方保留
    calls.clear()
    dlg_fake = _make_human("fake")
    img_fake = _render(dlg_fake, htd.MW, htd.MH)
    assert Counter(c["role"] for c in calls) == {"panel": 2, "card": 4}
    assert _digest(img_fake) != _digest(img)
    assert all(c["disabled"] is False for c in calls)
    # 伪人 Hero 光条为红色语义（红 > 绿）；人类 Hero 光条为青色语义（绿/蓝 > 红）
    fake_bar = img_fake.pixelColor(46, 90)
    human_bar = img.pixelColor(46, 90)
    assert fake_bar.red() > fake_bar.green()
    assert human_bar.green() > human_bar.red()

    # 语义色透明度通过 tk.alpha_for() 联动
    tk = isolated_manager.tokens
    assert htd._soft_color(htd._RED, tk, 160).alpha() == tk.alpha_for(160)
    assert htd._line_color(tk, 44).alpha() == tk.alpha_for(44)
    assert cad._soft_color(cad._ORANGE, tk, 240).alpha() == tk.alpha_for(240)
    assert cad._line_color(tk, 44).alpha() == tk.alpha_for(44)
    dlg.close()
    dlg_idle.close()
    dlg_fake.close()


# ----------------------------------------------------------------------
# 4. 四主题渲染差异、浅色可读性与自定义色响应
# ----------------------------------------------------------------------
def test_counter_human_four_themes_render_distinct_and_light_surfaces_readable(
    qapp, isolated_manager, monkeypatch
):
    c_calls = _spy_panels(monkeypatch, cad)
    h_calls = _spy_panels(monkeypatch, htd)
    configs = {
        "glass": AuxAppearanceConfig(style="glass"),
        "dark": AuxAppearanceConfig(style="dark"),
        "light": AuxAppearanceConfig(style="light"),
        "custom": AuxAppearanceConfig(
            style="custom", bg_color="#4A3B66", bg_opacity=90,
            border_color="#9E8CC7", border_opacity=55,
        ),
    }
    c_digests: dict[str, str] = {}
    h_digests: dict[str, str] = {}
    c_light = h_light = c_custom = h_custom = None
    for style, cfg in configs.items():
        isolated_manager.preview(cfg)

        c_calls.clear()
        c_dlg = _make_counter("guard")
        c_img = _render(c_dlg, cad.MW, cad.MH)
        c_digests[style] = _digest(c_img)
        assert c_calls and all(c["tokens"] is not None and c["tokens"].style == style for c in c_calls)
        assert c_dlg.windowOpacity() == pytest.approx(1.0)
        if style == "light":
            c_light = c_img
        if style == "custom":
            c_custom = c_img
        c_dlg.close()

        h_calls.clear()
        h_dlg = _make_human("human")
        h_img = _render(h_dlg, htd.MW, htd.MH)
        h_digests[style] = _digest(h_img)
        assert h_calls and all(c["tokens"] is not None and c["tokens"].style == style for c in h_calls)
        assert h_dlg.windowOpacity() == pytest.approx(1.0)
        if style == "light":
            h_light = h_img
        if style == "custom":
            h_custom = h_img
        h_dlg.close()

    assert len(set(c_digests.values())) == 4
    assert len(set(h_digests.values())) == 4

    def luma(img: QImage, x: int, y: int) -> float:
        px = img.pixelColor(x, y)
        return 0.2126 * px.red() + 0.7152 * px.green() + 0.0722 * px.blue()

    # 浅色主题下内部底板（Hero panel / 指标对比 card / 记录 panel）仍须保持深色可读
    assert c_light is not None and h_light is not None
    for x, y in ((50, 100), (150, 300), (35, 360)):
        assert luma(c_light, x, y) < 120.0, f"浅色主题 CounterAttack({x},{y}) 底板过亮"
    for x, y in ((50, 100), (40, 200), (575, 365), (35, 440)):
        assert luma(h_light, x, y) < 120.0, f"浅色主题 HumanTest({x},{y}) 底板过亮"

    # 自定义紫色主题：Hero 底板响应自定义底色（保留蓝紫倾向）
    assert c_custom is not None and h_custom is not None
    for img in (c_custom, h_custom):
        px = img.pixelColor(50, 100)
        assert px.blue() > px.green() and px.red() > px.green()


# ----------------------------------------------------------------------
# 5. CounterAttackDialog：preview / commit / cancel 回滚 + 新窗口继承
# ----------------------------------------------------------------------
def test_counter_attack_theme_preview_commit_cancel_and_inherit(qapp, isolated_manager):
    dlg = _make_counter("guard")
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
    _apply_counter(dlg, "guard")
    try:
        glass = _digest(_render(dlg, cad.MW, cad.MH))
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # 预览深色：触发重绘，整窗透明度不被修改
        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="dark"))
        qapp.processEvents()
        assert counter.count > 0, "主题变化应触发已打开的 CounterAttackDialog 重绘"
        dark = _digest(_render(dlg, cad.MW, cad.MH))
        assert dark != glass
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # 提交深色：保存并保持
        isolated_manager.commit()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        assert _digest(_render(dlg, cad.MW, cad.MH)) == dark

        # 新窗口继承已提交的深色主题
        new_dlg = _make_counter("guard")
        assert _digest(_render(new_dlg, cad.MW, cad.MH)) == dark
        new_dlg.close()

        # 预览浅色：实时变化；取消后回滚到已提交深色
        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="light"))
        qapp.processEvents()
        assert counter.count > 0
        light = _digest(_render(dlg, cad.MW, cad.MH))
        assert light != dark
        assert dlg.windowOpacity() == pytest.approx(1.0)
        isolated_manager.cancel_preview()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        assert isolated_manager.config.style == "dark"
        assert _digest(_render(dlg, cad.MW, cad.MH)) == dark
        assert dlg.windowOpacity() == pytest.approx(1.0)
    finally:
        dlg._timer.stop()
        dlg.hide()
        dlg.close()


# ----------------------------------------------------------------------
# 6. HumanTestDialog：preview / commit / cancel 回滚 + 新窗口继承
# ----------------------------------------------------------------------
def test_human_test_theme_preview_commit_cancel_and_inherit(qapp, isolated_manager):
    dlg = _make_human("human")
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
    _apply_human(dlg, "human")
    try:
        glass = _digest(_render(dlg, htd.MW, htd.MH))
        assert dlg.windowOpacity() == pytest.approx(1.0)

        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="dark"))
        qapp.processEvents()
        assert counter.count > 0, "主题变化应触发已打开的 HumanTestDialog 重绘"
        dark = _digest(_render(dlg, htd.MW, htd.MH))
        assert dark != glass
        assert dlg.windowOpacity() == pytest.approx(1.0)

        isolated_manager.commit()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        assert _digest(_render(dlg, htd.MW, htd.MH)) == dark

        new_dlg = _make_human("human")
        assert _digest(_render(new_dlg, htd.MW, htd.MH)) == dark
        new_dlg.close()

        counter.count = 0
        isolated_manager.preview(AuxAppearanceConfig(style="light"))
        qapp.processEvents()
        assert counter.count > 0
        light = _digest(_render(dlg, htd.MW, htd.MH))
        assert light != dark
        assert dlg.windowOpacity() == pytest.approx(1.0)
        isolated_manager.cancel_preview()
        qapp.processEvents()
        assert isolated_manager.saved_config.style == "dark"
        assert isolated_manager.config.style == "dark"
        assert _digest(_render(dlg, htd.MW, htd.MH)) == dark
        assert dlg.windowOpacity() == pytest.approx(1.0)
    finally:
        dlg._timer.stop()
        dlg.hide()
        dlg.close()