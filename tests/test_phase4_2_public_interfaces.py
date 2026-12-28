"""阶段 4.2：Runtime / Window / UI 公开接口收口回归测试（全部 offscreen / fake / 临时目录）。"""

from __future__ import annotations

import datetime
import os
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from heartwidget.config.presets import MODULE_BG  # noqa: E402
from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.features import MonitorRuntime  # noqa: E402
from heartwidget.features.runtime import MODE_WORK, _day_of  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def _root(tmp_path: Path) -> Path:
    (tmp_path / "用户数据").mkdir(parents=True, exist_ok=True)
    return tmp_path


class _RuntimeProxy:
    """只转发公开成员；任何对私有成员 / store / features 的直接访问都会被记录并失败。"""

    _BLOCKED = {"store", "features"}

    def __init__(self, runtime) -> None:
        self._rt = runtime
        self.accessed: list[str] = []

    def __getattr__(self, name: str):
        if name.startswith("_") or name in self._BLOCKED:
            self.accessed.append(name)
            raise AttributeError(name)
        return getattr(self._rt, name)


class _FakeSedentaryProbe:
    def read_idle(self):
        return 0.0


class _FakeActivityProbe:
    def read(self):
        from heartwidget.features.activity_detect import ForegroundInfo, InputInfo
        return ForegroundInfo(), InputInfo()


class _FakeTime:
    def __init__(self, clock: list[float]) -> None:
        self._clock = clock

    def __getattr__(self, name: str):
        return getattr(time, name)

    def time(self) -> float:
        return self._clock[0]


def test_mode_center_refresh_does_not_access_private_runtime_clock(qapp, tmp_path, monkeypatch):
    import heartwidget.ui.dialogs.mode_center_dialog as mode_mod
    from heartwidget.ui.dialogs.mode_center_dialog import ModeCenterDialog

    clock = [1000.0]
    monkeypatch.setattr(mode_mod, "time", _FakeTime(clock))
    rt = MonitorRuntime(root=_root(tmp_path), clock=lambda: clock[0])
    try:
        today = _day_of(1000.0)
        base = datetime.date.fromisoformat(today)
        for back, avg in ((3, 69.0), (2, 71.0), (1, 70.0)):
            rt.store.upsert_daily((base - datetime.timedelta(days=back)).isoformat(),
                                  avg_bpm=avg, sample_count=300)
        rt.set_mode(MODE_WORK)
        for i in range(60):
            clock[0] = 1000.0 + i
            rt.add_sample(float(i + 1), 72 + (i % 3), (), wall=clock[0])
        clock[0] = 1060.0
        proxy = _RuntimeProxy(rt)
        dlg = ModeCenterDialog(None, store=rt.features, runtime=proxy, initial_fid=12)
        try:
            dlg.show()
            qapp.processEvents()
            ov = dlg.overview()
            assert ov["mode"] == MODE_WORK
            assert len(ov["bpm_pts"]) == 60
            assert sum(1 for d in ov["trend7"] if d["avg"]) >= 4
            assert proxy.accessed == []
        finally:
            dlg.close()
    finally:
        rt.close()


def test_sedentary_threshold_uses_public_runtime_interface(qapp, tmp_path, monkeypatch):
    from heartwidget.ui.dialogs.sedentary_dialog import SedentaryDialog

    now = time.mktime(time.strptime("2026-12-22 10:00:00", "%Y-%m-%d %H:%M:%S"))
    rt = MonitorRuntime(root=_root(tmp_path), sedentary_probe=_FakeSedentaryProbe(),
                        clock=lambda: now)
    try:
        rt.features.set_enabled(32, True)
        rt.features.set_param(32, "minutes", 45)
        calls: list[bool] = []
        original = rt.set_sedentary_enabled

        def wrapped(enabled):
            calls.append(bool(enabled))
            return original(enabled)

        monkeypatch.setattr(rt, "set_sedentary_enabled", wrapped)
        proxy = _RuntimeProxy(rt)
        dlg = SedentaryDialog(None, runtime=proxy, store=rt.features)
        try:
            dlg._do_action("thresh+")
            assert rt.features.param(32, "minutes") == 50
            assert calls == [True]
            assert proxy.accessed == []
        finally:
            dlg.close()
    finally:
        rt.close()


def test_showcase_uses_injected_recent_samples_without_runtime_store(qapp, tmp_path):
    from heartwidget.features import feature_spec
    from heartwidget.ui.dialogs.feature_showcase_dialog import FeatureShowcaseDialog

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        rt.features.set_enabled(7, True)
        calls: list[int] = []
        rows = [{"ts": 1000.0, "bpm": 77}]

        def provider(limit):
            calls.append(limit)
            return list(rows)

        proxy = _RuntimeProxy(rt)
        dlg = FeatureShowcaseDialog(None, feature_spec(7), rt.features, runtime=proxy,
                                    recent_samples=provider)
        try:
            dlg.show()
            qapp.processEvents()
            assert calls and calls[0] == 240 and all(n in (240, 180) for n in calls)
            assert dlg._recent == rows
            assert proxy.accessed == []
        finally:
            dlg.close()
    finally:
        rt.close()


def test_spark_window_injects_store_and_recent_provider_without_runtime_features(qapp, tmp_path):
    from heartwidget.ui.world_tree import PanelModeStore
    from heartwidget.ui.spark_window import SparkWindow

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        rt.features.set_enabled(7, True)
        calls: list[int] = []
        provider = lambda limit: (calls.append(limit), [{"ts": 1.0, "bpm": 70}])[1]
        proxy = _RuntimeProxy(rt)
        sp = SparkWindow(runtime=proxy, store=rt.features, mode_store=PanelModeStore(None),
                         recent_samples=provider)
        try:
            assert sp._store is rt.features
            assert sp.zone_music_status() == (False, False, None)
            sp.toggle_zone_music_pause()  # 无 zone_music 时安全无操作
            sp._open_showcase(7)
            qapp.processEvents()
            dlg = sp._showcase_dialog
            assert dlg is not None and dlg._recent == [{"ts": 1.0, "bpm": 70}]
            assert calls and calls[0] == 240 and all(n in (240, 180) for n in calls)
            assert proxy.accessed == []
            dlg.close()
        finally:
            sp.close()
    finally:
        rt.close()


def test_feature_settings_and_glb_preview_use_injected_store(qapp, tmp_path):
    from heartwidget.features import FEATURES_BY_ID
    from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        store = rt.features
        store.set_param(16, "scale_pct", 20)
        store.set_param(16, "theme", "violet")
        store.set_param(16, "max_particles", 100)
        proxy = _RuntimeProxy(rt)
        dlg = FeatureSettingsDialog(None, FEATURES_BY_ID[16], store, runtime=proxy)
        try:
            dlg._open_glb_preview()
            preview = dlg._preview
            assert preview is not None and preview._store is store
            preview.show()
            qapp.processEvents()
            assert not preview.grab().isNull()
            assert proxy.accessed == []
            preview.close()
        finally:
            dlg.close()
    finally:
        rt.close()


def test_sedentary_child_dialog_receives_store_from_settings(qapp, tmp_path):
    from heartwidget.features import FEATURES_BY_ID
    from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog

    rt = MonitorRuntime(root=_root(tmp_path), sedentary_probe=_FakeSedentaryProbe())
    try:
        proxy = _RuntimeProxy(rt)
        dlg = FeatureSettingsDialog(None, FEATURES_BY_ID[32], rt.features, runtime=proxy)
        try:
            dlg._open_sedentary_window()
            child = dlg._sedentary_window
            assert child is not None and child.store is rt.features
            assert proxy.accessed == []
            child.close()
        finally:
            dlg.close()
    finally:
        rt.close()


def test_child_feature_dialogs_accept_injected_store_without_runtime_features(qapp, tmp_path):
    from heartwidget.ui.dialogs.activity_detect_dialog import ActivityDetectDialog
    from heartwidget.ui.dialogs.breathing_relax_dialog import BreathingRelaxDialog
    from heartwidget.ui.dialogs.counter_attack_dialog import CounterAttackDialog
    from heartwidget.ui.dialogs.horror_mode_dialog import HorrorModeDialog
    from heartwidget.ui.dialogs.human_test_dialog import HumanTestDialog
    from heartwidget.ui.dialogs.jiao_zhu_dialog import JiaoZhuDialog
    from heartwidget.ui.dialogs.sedentary_dialog import SedentaryDialog

    rt = MonitorRuntime(root=_root(tmp_path), activity_probe=_FakeActivityProbe(),
                        sedentary_probe=_FakeSedentaryProbe())
    try:
        rt.features.set_enabled(36, False)
        proxy = _RuntimeProxy(rt)
        for cls in (ActivityDetectDialog, SedentaryDialog, HorrorModeDialog,
                    BreathingRelaxDialog, HumanTestDialog, CounterAttackDialog, JiaoZhuDialog):
            dlg = cls(None, runtime=proxy, store=rt.features)
            try:
                assert dlg.store is rt.features
                assert proxy.accessed == []
            finally:
                dlg.close()
    finally:
        rt.close()


class _PublicZoneMusic:
    def __init__(self, cur="X:\\音乐\\track.mp3", paused=False) -> None:
        self.current_path = cur
        self.paused = bool(paused)
        self.is_playing = bool(cur)
        self.toggle_calls = 0

    def toggle_pause(self):
        self.toggle_calls += 1
        self.paused = not self.paused
        return self.paused


def test_music_logic_and_counter_attack_use_public_zone_music_interface(qapp):
    from heartwidget.ui.dialogs.counter_attack_dialog import CounterAttackDialog
    from heartwidget.ui.dialogs.music_logic_dialog import MusicLogicDialog

    mgr = _PublicZoneMusic()
    cfg = BgCfg()
    cfg.music = True
    win = SimpleNamespace(
        cfg=cfg,
        toggle_zone_music_pause=lambda: mgr.toggle_pause(),
        zone_music_status=lambda: (mgr.is_playing, mgr.paused, mgr.current_path),
    )
    dlg = MusicLogicDialog(None, win)
    try:
        assert dlg._status.text() == "当前曲目：track.mp3\n状态：播放中"
        assert dlg._toggle_btn.text() == "暂停播放（热键同效）"
        dlg._toggle()
        assert mgr.paused is True and mgr.toggle_calls == 1
        assert "状态：已暂停" in dlg._status.text()
        assert dlg._toggle_btn.text() == "继续播放（热键同效）"
    finally:
        dlg.close()

    class MusicHost(QWidget):
        def __init__(self):
            super().__init__()
            self.calls = []

        def zone_music_status(self):
            return mgr.is_playing, mgr.paused, mgr.current_path

        def toggle_zone_music_pause(self):
            self.calls.append("toggle")
            mgr.toggle_pause()

    host = MusicHost()
    mgr.paused = False
    mgr.toggle_calls = 0
    attack = CounterAttackDialog(host, runtime=None, store=None)
    try:
        assert attack._find_zone_music() is host
        attack._duck_zone_music()
        assert mgr.paused is True and mgr.toggle_calls == 1
        attack._restore_zone_music()
        assert mgr.paused is False and mgr.toggle_calls == 2
    finally:
        attack.close()
        host.close()


def test_window_coordinator_presets_and_persist_use_public_committed_cfg(qapp, tmp_path,
                                                                         monkeypatch):
    from heartwidget.application.window_coordinator import WindowCoordinator
    from heartwidget.ui.dialogs import placement as placement_mod
    from heartwidget.ui.dialogs import settings_dialog as settings_mod
    from heartwidget.ui.dialogs.presets_dialog import PresetsDialog
    from heartwidget.ui.dialogs.settings_dialog import SettingsDialog as RealSettingsDialog

    committed = BgCfg()
    committed.c1 = "FF010203"
    window = SimpleNamespace(committed_cfg=committed, cfg=committed)
    instances = []

    class FakeSettings:
        def __init__(self, win, cfg, host, cfg_path):
            self.win = win
            self.cfg = cfg
            self.host = host
            self.cfg_path = cfg_path
            self.visible = False
            instances.append(self)

        def show(self):
            self.visible = True

        def isVisible(self):
            return self.visible

        def close(self):
            self.visible = False

        def raise_(self):
            pass

        def activateWindow(self):
            pass

        def active_child(self):
            return None

    monkeypatch.setattr(settings_mod, "SettingsDialog", FakeSettings)
    monkeypatch.setattr(placement_mod, "layout_right_chain", lambda *a, **k: None)
    coord = WindowCoordinator(window, cfg_path=tmp_path / "background.ini",
                              spark_window_factory=lambda **kw: None)
    coord.open_settings()
    assert len(instances) == 1 and instances[0].cfg is committed

    assert PresetsDialog._live_cfg(SimpleNamespace(window=window)) is committed

    draft = BgCfg()
    draft.bgp_on[0] = True
    draft.bgp_mode[0] = "image"
    draft.bgp_c1[0] = "FF112233"
    committed_cfg = BgCfg()
    base_cfg = BgCfg()
    fake_self = SimpleNamespace(
        _cfg_path=str(tmp_path / "background.ini"),
        cfg=draft,
        _base_cfg=base_cfg,
        window=SimpleNamespace(committed_cfg=committed_cfg),
        _sync_global_auto=lambda disk: None,
    )
    RealSettingsDialog._persist_presets(fake_self, MODULE_BG)
    assert committed_cfg.bgp_on[0] is True
    assert committed_cfg.bgp_mode[0] == "image"
    assert committed_cfg.bgp_c1[0] == "FF112233"
    assert base_cfg.bgp_on[0] is True


def test_main_window_exposes_public_config_device_and_music_interfaces(qapp, tmp_path):
    from heartwidget.config.position import PositionStore
    from heartwidget.ui.main_window import MainWindow

    (tmp_path / "用户数据").mkdir()

    class FakeController:
        def snapshot(self):
            return SimpleNamespace(device_name="Band X", connected=False, hr=0,
                                   zone_color="normal", panel_open=False)

        def stop(self):
            pass

        def request_stop(self):
            pass

    class FakeWorker:
        def stop(self, timeout=None):
            return True

    class FakeMusic:
        def __init__(self):
            self.is_playing = True
            self.paused = False
            self.current_path = "X:\\音乐\\track.mp3"
            self.toggle_calls = 0

        def toggle_pause(self):
            self.toggle_calls += 1
            self.paused = not self.paused

        def refresh(self):
            pass

        def set_zone_names(self, names):
            pass

        def sync(self, *args, **kwargs):
            pass

        def shutdown(self):
            pass

    events = []
    music = FakeMusic()
    win = MainWindow(
        cfg=BgCfg(),
        cfg_path=tmp_path / "用户数据" / "background.ini",
        pos_store=PositionStore(tmp_path / "用户数据" / "position.ini"),
        controller=FakeController(),
        worker=FakeWorker(),
        zone_music=music,
        root=tmp_path,
        on_open_music_logic=lambda: events.append("open") or "music-dialog",
        on_close_music_logic=lambda: events.append("close"),
    )
    try:
        assert win.app_root == tmp_path
        assert win.committed_cfg is win._cfg
        assert win.cfg is win._cfg
        win.begin_preview(BgCfg())
        assert win.cfg is not win.committed_cfg
        win.end_preview()
        assert win.current_device_name() == "Band X"
        assert win.zone_music_status() == (True, False, "X:\\音乐\\track.mp3")
        win.toggle_zone_music_pause()
        assert music.toggle_calls == 1 and music.paused is True
        assert win.zone_music_status() == (True, True, "X:\\音乐\\track.mp3")
        assert win.open_music_logic() == "music-dialog"
        win.close_music_logic()
        assert events == ["open", "close"]
    finally:
        win._timer.stop()
        win.hide()
        win.deleteLater()
        qapp.processEvents()