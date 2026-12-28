"""智能久坐提醒（功能 32）改版测试：键鼠口径久坐判定、提醒节奏、持久化、跨天与窗口交互。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
if str(PROJECT) not in sys.path:
    sys.path.insert(0, str(PROJECT))

from PySide6.QtCore import Qt  # noqa: E402

from heartwidget.features.sedentary import (  # noqa: E402
    NullSedentaryProbe, SedentaryTracker, create_sedentary_probe,
)


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _ts(day: str, hh: int, mm: int = 0, ss: int = 0) -> float:
    return time.mktime(time.strptime(f"{day} {hh:02d}:{mm:02d}:{ss:02d}", "%Y-%m-%d %H:%M:%S"))


class _FakeProbe:
    def __init__(self, idle: float | None = 0.0) -> None:
        self.idle = idle

    def read_idle(self):
        return self.idle


# ----------------------------------------------------------------------
# 核心判定：键鼠口径
# ----------------------------------------------------------------------
def test_continuous_keyboard_mouse_use_is_counted_as_sitting():
    probe = _FakeProbe(0.0)
    tr = SedentaryTracker(None, probe=probe)
    t0 = _ts("2026-12-22", 10, 0)

    snap = tr.poll(t0, threshold_min=45, snooze_min=10)
    assert snap.available and snap.sitting and snap.current_seconds == 0.0
    assert snap.alert_due is False

    # 连续键鼠操作 44 分钟：还没到阈值
    snap = tr.poll(t0 + 44 * 60, threshold_min=45, snooze_min=10)
    assert snap.sitting and snap.current_seconds == pytest.approx(44 * 60)
    assert snap.alerts == 0 and snap.alert_due is False

    # 连续使用 45 分钟 = 坐了 45 分钟 → 提醒一次
    snap = tr.poll(t0 + 45 * 60, threshold_min=45, snooze_min=10)
    assert snap.alert_due is True and snap.alerts == 1
    assert snap.total_seconds == pytest.approx(45 * 60)

    # 延迟期内继续坐着不重复提醒
    snap = tr.poll(t0 + 46 * 60, threshold_min=45, snooze_min=10)
    assert snap.alert_due is False and snap.alerts == 1

    # 连续 5 分钟没有任何键鼠操作 → 判定起身，本段收尾在最后一次操作时间
    snap = tr.poll(t0 + 46 * 60 + 5 * 60 + 1, threshold_min=45, snooze_min=10, idle_seconds=301.0)
    assert snap.sitting is False
    assert snap.breaks_count == 1
    assert snap.total_seconds == pytest.approx(46 * 60, abs=1.5)
    assert snap.longest_seconds == pytest.approx(46 * 60, abs=1.5)
    s = snap.sessions[0]
    assert "current" not in s
    assert s["start"] == pytest.approx(t0, abs=1.0)
    assert s["end"] == pytest.approx(t0 + 46 * 60, abs=1.5)


def test_short_pause_does_not_break_session_and_next_session_accumulates():
    tr = SedentaryTracker(None, probe=_FakeProbe())
    t0 = _ts("2026-12-22", 9, 0)
    tr.poll(t0)
    # 停手 3 分钟（< 5 分钟起身阈值）不算起身，段继续
    snap = tr.poll(t0 + 30 * 60, idle_seconds=180.0)
    assert snap.sitting and snap.breaks_count == 0
    last_input = t0 + 30 * 60 - 180.0
    assert last_input > t0
    # 恢复操作 10 分钟后再坐满
    snap = tr.poll(t0 + 45 * 60, idle_seconds=0.0)
    assert snap.current_seconds == pytest.approx(45 * 60)
    # 起身
    snap = tr.poll(t0 + 45 * 60 + 301.0, idle_seconds=301.0)
    assert snap.sitting is False and snap.breaks_count == 1
    first_total = snap.total_seconds
    assert first_total == pytest.approx(45 * 60, abs=1.5)

    # 第二次久坐（新的一段）继续累计到同一天
    t1 = t0 + 2 * 3600
    tr.poll(t1, idle_seconds=0.0)
    snap = tr.poll(t1 + 20 * 60, idle_seconds=0.0)
    assert snap.sitting and snap.current_seconds == pytest.approx(20 * 60)
    assert snap.breaks_count == 1 and len(snap.sessions) == 2
    assert snap.sessions[-1]["current"] is True
    assert snap.total_seconds == pytest.approx(first_total + 20 * 60, abs=1.5)
    assert snap.longest_seconds == pytest.approx(first_total, abs=1.5)


def test_disable_closes_session_and_quiet_or_ignore_suppresses_alerts():
    tr = SedentaryTracker(None, probe=_FakeProbe())
    t0 = _ts("2026-12-22", 13, 0)
    tr.poll(t0)
    # 免打扰时段：照常计时，只是不提醒
    snap = tr.poll(t0 + 50 * 60, threshold_min=45, quiet=True)
    assert snap.sitting and snap.alerts == 0 and snap.alert_due is False
    assert snap.total_seconds == pytest.approx(50 * 60)

    # 关闭开关：当前段收尾、数据不丢，也不再新增
    snap = tr.poll(t0 + 52 * 60, enabled=False)
    assert snap.enabled is False and snap.sitting is False
    assert snap.total_seconds == pytest.approx(50 * 60, abs=1.5)

    # 重新开启：新的一段，今日累计沿用
    t1 = t0 + 3600
    tr.poll(t1, threshold_min=45, snooze_min=5, idle_seconds=0.0)
    snap = tr.poll(t1 + 10 * 60, threshold_min=45, snooze_min=5, idle_seconds=0.0)
    assert snap.sitting and snap.total_seconds == pytest.approx(60 * 60, abs=2.0)

    # 延迟：到点前不提醒（第 40 分钟点延迟 10 分钟 → 第 50 分钟前都不提醒）
    tr.snooze(minutes=10, now=t1 + 40 * 60)
    snap = tr.poll(t1 + 46 * 60, threshold_min=45, snooze_min=5, idle_seconds=0.0)
    assert snap.alerts == 0 and snap.alert_due is False and snap.snooze_until > 0
    # 延迟过期且仍连续超阈值：再提醒
    snap = tr.poll(t1 + 52 * 60, threshold_min=45, snooze_min=5, idle_seconds=0.0)
    assert snap.alerts == 1 and snap.alert_due is True

    # 今日忽略：不再提醒
    tr.ignore_today(now=t1 + 52 * 60)
    snap = tr.poll(t1 + 120 * 60, threshold_min=45, snooze_min=5, idle_seconds=0.0)
    assert snap.ignored is True and snap.alerts == 1 and snap.alert_due is False

    # 傍晚起身（连续 5 分钟无键鼠操作）→ 收尾当前段
    snap = tr.poll(t1 + 120 * 60 + 400, idle_seconds=400.0)
    assert snap.sitting is False

    # 次日自动恢复：忽略标记不带到明天
    nd = _ts("2026-12-23", 10, 0)
    snap = tr.poll(nd, threshold_min=45, idle_seconds=0.0)
    assert snap.day == "2026-12-23" and snap.ignored is False
    assert snap.total_seconds == 0.0
    snap = tr.poll(nd + 46 * 60, threshold_min=45, idle_seconds=0.0)
    assert snap.alerts == 1 and snap.alert_due is True


def test_persistence_restore_and_crash_recovery(tmp_path):
    path = tmp_path / "sedentary_log.json"
    t0 = _ts("2026-12-22", 10, 0)
    tr = SedentaryTracker(path, probe=_FakeProbe())
    tr.poll(t0, threshold_min=45)
    snap = tr.poll(t0 + 30 * 60, threshold_min=45)
    assert snap.total_seconds == pytest.approx(30 * 60)
    # 正常退出：进行中的一段收尾落盘
    tr.close(now=t0 + 30 * 60 + 10)
    assert path.is_file()
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["current"] is None
    day_unit = raw["days"]["2026-12-22"]
    assert len(day_unit["sessions"]) == 1
    assert day_unit["sessions"][0]["seconds"] == pytest.approx(30 * 60, abs=1.5)

    # 重启（同一天换新实例）：已保存的段恢复，继续累计
    tr2 = SedentaryTracker(path, probe=_FakeProbe())
    snap = tr2.snapshot(now=t0 + 3600)
    assert snap.total_seconds == pytest.approx(30 * 60, abs=1.5)
    t1 = t0 + 2 * 3600
    tr2.poll(t1)
    snap = tr2.poll(t1 + 15 * 60, threshold_min=45)
    assert snap.total_seconds == pytest.approx(45 * 60, abs=2.0)
    assert snap.breaks_count == 1

    # 程序被强制结束 / 崩溃：文件里留有进行中的 current 快照 → 下次启动恢复为一段（restored）
    crash = {
        "version": 1,
        "days": {"2026-12-22": {"day": "2026-12-22", "sessions": [], "alerts": 0, "ignored": False}},
        "current": {"day": "2026-12-22", "start": t0, "last_input": t0 + 12 * 60, "seconds": 720.0},
    }
    crash_path = tmp_path / "crash.json"
    crash_path.write_text(json.dumps(crash), encoding="utf-8")
    tr3 = SedentaryTracker(crash_path, probe=_FakeProbe())
    snap = tr3.snapshot(now=t0 + 30 * 60)
    assert snap.total_seconds == pytest.approx(12 * 60, abs=1.0)
    assert snap.sessions[0].get("restored") is True
    assert snap.breaks_count == 1


def test_midnight_rollover_and_seven_day_history():
    tr = SedentaryTracker(None, probe=_FakeProbe())
    day1 = "2026-12-22"
    day2 = "2026-12-23"
    t0 = _ts(day1, 23, 30)
    midnight = _ts(day2, 0, 0)

    tr.poll(t0, idle_seconds=0.0)
    # 跨过午夜仍在连续使用（距最后一次操作 10 秒 → 最后一次操作在 00:00:50）
    snap = tr.poll(midnight + 60.0, idle_seconds=10.0)
    assert snap.day == day2 and snap.sitting is True
    assert snap.current_seconds == pytest.approx(50.0)
    assert snap.total_seconds == pytest.approx(50.0)
    assert len(snap.sessions) == 1 and snap.sessions[0]["current"] is True
    assert tr.snapshot(now=midnight + 60.0).day == day2

    # 前一天的段收在午夜
    hist = snap.history
    assert len(hist) == 7
    assert hist[-1]["day"] == day2 and hist[-1]["is_today"] is True
    assert hist[-2]["day"] == day1
    assert hist[-2]["total_seconds"] == pytest.approx(30 * 60, abs=1.0)
    assert hist[-1]["total_seconds"] == pytest.approx(50.0, abs=1.0)
    assert all(h["day"] < hist[-1]["day"] for h in hist[:-1])


def test_default_probe_types():
    assert isinstance(NullSedentaryProbe().read_idle(), type(None))
    probe = create_sedentary_probe()
    val = probe.read_idle()
    assert val is None or val >= 0.0


# ----------------------------------------------------------------------
# 独立窗口（SedentaryDialog）与面板路由
# ----------------------------------------------------------------------
def test_sedentary_dialog_renders_and_controls_work(qapp, tmp_path):
    from PySide6.QtTest import QTest
    from heartwidget.features import MonitorRuntime
    from heartwidget.ui.dialogs import sedentary_dialog as sd

    probe = _FakeProbe(0.0)
    now = [_ts("2026-12-22", 10, 0)]
    rt = MonitorRuntime(root=tmp_path / "sd", sedentary_probe=probe, clock=lambda: now[0])
    try:
        rt.features.set_enabled(32, True)
        rt._poll_sedentary(now[0])
        now[0] = _ts("2026-12-22", 10, 20)
        rt._poll_sedentary(now[0])

        dlg = sd.SedentaryDialog(None, runtime=rt, store=rt.features)
        dlg.show()
        qapp.processEvents()
        assert not dlg.grab().isNull()
        snap = dlg._snap
        assert snap.sitting is True and snap.total_seconds == pytest.approx(20 * 60, abs=1.0)
        assert dlg._enabled is True

        # 阈值 +
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, sd.thresh_plus_rect().center().toPoint())
        qapp.processEvents()
        assert rt.features.param(32, "minutes") == 50
        # 阈值 −（恢复 45）
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, sd.thresh_minus_rect().center().toPoint())
        qapp.processEvents()
        assert rt.features.param(32, "minutes") == 45

        # 延迟 10 分钟
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, sd.snooze_rect().center().toPoint())
        qapp.processEvents()
        assert rt.sedentary_snapshot().snooze_until > now[0]

        # 今日忽略
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, sd.ignore_rect().center().toPoint())
        qapp.processEvents()
        assert "今日已忽略" in rt.snapshot().values[32]

        # 开关 → 关闭
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, sd.enable_rect().center().toPoint())
        qapp.processEvents()
        assert dlg._enabled is False and rt.features.enabled(32) is False
        assert "已关闭" in rt.snapshot().values[32]
        assert not dlg.grab().isNull()

        # 再点开关 → 启用
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, sd.enable_rect().center().toPoint())
        qapp.processEvents()
        assert dlg._enabled is True and rt.features.enabled(32) is True

        # 关闭按钮
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, sd.close_rect().center().toPoint())
        qapp.processEvents()
        assert dlg.isVisible() is False
    finally:
        rt.close()


def test_spark_window_routes_fid32_to_sedentary_dialog(qapp, tmp_path):
    from heartwidget.features import MonitorRuntime
    from heartwidget.ui.dialogs.sedentary_dialog import SedentaryDialog
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.world_tree import PanelModeStore

    rt = MonitorRuntime(root=tmp_path / "sp", sedentary_probe=_FakeProbe(0.0))
    sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples, mode_store=PanelModeStore(None))
    try:
        sp.show()
        qapp.processEvents()
        sp._open_feature(32)
        qapp.processEvents()
        dlg = sp._sedentary_dialog
        assert isinstance(dlg, SedentaryDialog) and dlg.isVisible()
        assert sp._settings_dialog is None
        # 再点一次复用同一个窗口
        sp._open_feature(32)
        qapp.processEvents()
        assert sp._sedentary_dialog is dlg and dlg.isVisible()
        # 打开别的功能窗口 → 久坐窗被关闭（互斥）
        sp._open_feature(7)
        qapp.processEvents()
        assert sp._sedentary_dialog is None and dlg.isVisible() is False
    finally:
        sp.close()
        rt.close()