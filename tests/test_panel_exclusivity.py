"""设置面板与监测面板互斥：打开一个会关闭另一个；监测面板打开的任务窗紧贴面板右侧。"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QRect

PROJECT = Path(__file__).resolve().parents[1]
if str(PROJECT) not in sys.path:
    sys.path.insert(0, str(PROJECT))


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def test_settings_and_spark_panels_are_mutually_exclusive(qapp, tmp_path, monkeypatch):
    import heartwidget.app as app_mod
    import heartwidget.application.bootstrap as bootstrap_mod
    import heartwidget.audio as audio_mod
    import heartwidget.compute as compute_mod
    import heartwidget.data as data_mod
    import heartwidget.features as features_mod
    import heartwidget.paths as paths_mod
    from PySide6 import QtWidgets
    import heartwidget.ui.close_flow as close_flow_mod
    import heartwidget.ui.icons as icons_mod
    import heartwidget.ui.main_window as main_window_mod
    import heartwidget.ui.theme as theme_mod
    import heartwidget.ui.tray as tray_mod
    import heartwidget.ui.spark_window as spark_mod
    import heartwidget.ui.dialogs.settings_dialog as settings_mod

    monkeypatch.setattr(paths_mod, "find_app_root", lambda: tmp_path)
    monkeypatch.setattr(bootstrap_mod, "_ensure_license", lambda root, icon=None: True)
    monkeypatch.setattr(theme_mod, "ensure_fonts", lambda: None)
    monkeypatch.setattr(icons_mod, "app_icon", lambda: object())

    class FakeApp:
        def __init__(self, argv=None):
            pass

        def setApplicationName(self, name):
            pass

        def setQuitOnLastWindowClosed(self, flag):
            pass

        def setWindowIcon(self, icon):
            pass

        def exec(self):
            return 0

    monkeypatch.setattr(QtWidgets, "QApplication", FakeApp)

    class FakeRuntime:
        def __init__(self, **kw):
            self.closed = False
            self.features = None
            self.store = SimpleNamespace(recent_samples=lambda limit=10: [])

        def poll_activity(self):
            pass

        def close(self):
            self.closed = True

    class FakeWorker:
        def __init__(self, **kw):
            self.started = False

        def start(self):
            self.started = True

        def stop(self):
            pass

    class FakeMusic:
        def __init__(self, *a, **kw):
            self.closed = False

        def stop(self):
            pass

        def shutdown(self):
            self.closed = True

    class FakeController:
        def __init__(self, **kw):
            self.started = False

        def subscribe(self, cb):
            pass

        def start(self):
            self.started = True

        def stop(self):
            pass

    class FakeScreen:
        def availableGeometry(self):
            return QRect(0, 0, 1600, 900)

    SCREEN = FakeScreen()

    class FakeMainWindow:
        instances = []

        def __init__(self, **kw):
            self.kw = kw
            self._cfg = kw.get("cfg")
            self._preview_cfg = None
            self.cfg = self._cfg
            self.shown = False
            self.icon = None
            self.x, self.y, self.w, self.h = 1200, 600, 320, 140
            FakeMainWindow.instances.append(self)

        @property
        def committed_cfg(self):
            return self._cfg

        def frameGeometry(self):
            return QRect(self.x, self.y, self.w, self.h)

        def screen(self):
            return SCREEN

        def move(self, x, y):
            self.x, self.y = int(x), int(y)

        def add_preview_listener(self, cb):
            pass

        def setWindowIcon(self, icon):
            self.icon = icon

        def show(self):
            self.shown = True

        def register_hotkey(self, spec):
            pass

        def quit_now(self):
            pass

        def end_preview(self):
            self._preview_cfg = None

        def apply_config(self, cfg):
            self._cfg = cfg

    class FakeSignal:
        def connect(self, *a, **kw):
            pass

    class FakeTray:
        instances = []

        def __init__(self, icon, window):
            self.show_requested = FakeSignal()
            self.quit_requested = FakeSignal()
            self.shown_icon = False
            FakeTray.instances.append(self)

        def show_icon(self):
            self.shown_icon = True

        def notify(self, *a, **kw):
            pass

    class FakeCoordinator:
        def __init__(self, *a, **kw):
            pass

        def request_close(self):
            pass

        def quit_all(self):
            pass

        def show_from_tray(self):
            pass

    class FakeSettings:
        instances = []

        def __init__(self, window, cfg, host, cfg_path):
            self.window = window
            self.cfg = cfg
            self.cfg_path = cfg_path
            self.visible = False
            self.closed = 0
            self.raised = 0
            self.w, self.h = 620, 860
            self.x, self.y = 0, 0
            FakeSettings.instances.append(self)

        def width(self):
            return self.w

        def height(self):
            return self.h

        def move(self, x, y):
            self.x, self.y = int(x), int(y)

        def show(self):
            self.visible = True

        def isVisible(self):
            return self.visible

        def raise_(self):
            self.raised += 1

        def activateWindow(self):
            pass

        def active_child(self):
            return None

        def close(self):
            self.closed += 1
            self.visible = False
            self.window.end_preview()

    class FakeSpark:
        instances = []

        def __init__(self, runtime=None, zone_music=None, cfg_provider=None, **kwargs):
            self.runtime = runtime
            self.zone_music = zone_music
            self.cfg_provider = cfg_provider
            self.extra = kwargs
            self.visible = False
            self.shown_below = 0
            self.beside = []
            self.closed = 0
            self.w, self.h = 520, 600
            self.x, self.y = 0, 0
            FakeSpark.instances.append(self)

        def width(self):
            return self.w

        def height(self):
            return self.h

        def move(self, x, y):
            self.x, self.y = int(x), int(y)

        def refresh_frame_views(self):
            pass

        def show_below(self, main_window, *, beside=None):
            from heartwidget.ui.dialogs.placement import layout_right_chain
            self.visible = True
            self.shown_below += 1
            self.beside.append(beside)
            layout_right_chain(main_window, [self], gap=10)

        def isVisible(self):
            return self.visible

        def raise_(self):
            pass

        def activateWindow(self):
            pass

        def close(self):
            self.visible = False
            self.closed += 1

    monkeypatch.setattr(features_mod, "MonitorRuntime", FakeRuntime)
    monkeypatch.setattr(compute_mod, "ComputeWorker", FakeWorker)
    monkeypatch.setattr(audio_mod, "ZoneMusicManager", FakeMusic)
    monkeypatch.setattr(data_mod, "AcquisitionController", FakeController)
    monkeypatch.setattr(close_flow_mod, "CloseCoordinator", FakeCoordinator)
    monkeypatch.setattr(main_window_mod, "MainWindow", FakeMainWindow)
    monkeypatch.setattr(tray_mod, "TrayIcon", FakeTray)
    monkeypatch.setattr(settings_mod, "SettingsDialog", FakeSettings)
    monkeypatch.setattr(spark_mod, "SparkWindow", FakeSpark)

    assert app_mod.main([]) == 0
    assert FakeMainWindow.instances
    window = FakeMainWindow.instances[-1]
    open_settings = window.kw["on_open_settings"]
    open_spark = window.kw["on_open_spark"]

    # 打开设置 → 设置可见且独占主界面右侧；监测面板不创建
    open_settings()
    s1 = FakeSettings.instances[-1]
    assert s1.visible and s1.closed == 0
    assert not FakeSpark.instances
    assert s1.x == window.x + window.w + 10

    # 打开监测 → 关闭设置，监测面板排到主界面右侧
    open_spark()
    assert len(FakeSpark.instances) == 1
    sp1 = FakeSpark.instances[-1]
    assert sp1.visible and sp1.shown_below == 1
    assert sp1.beside[-1] is None
    assert s1.closed == 1 and not s1.visible
    assert sp1.x == window.x + window.w + 10

    # 再打开设置 → 关闭监测，创建新设置窗并排在主界面右侧
    open_settings()
    assert len(FakeSettings.instances) == 2
    s2 = FakeSettings.instances[-1]
    assert s2 is not s1 and s2.visible
    assert not sp1.visible and sp1.closed == 1
    assert s2.x == window.x + window.w + 10

    # 再打开监测 → 关闭设置，复用同一个监测面板实例（避免重建卡顿）
    open_spark()
    assert len(FakeSpark.instances) == 1
    assert sp1.visible and sp1.shown_below == 2
    assert not s2.visible and s2.closed == 1

    # 再打开设置 → 再次关闭监测；重复点设置不重复新建
    open_settings()
    assert not sp1.visible and sp1.closed == 2
    assert len(FakeSettings.instances) == 3
    s3 = FakeSettings.instances[-1]
    assert s3.visible and s3.closed == 0
    open_settings()
    assert FakeSettings.instances[-1] is s3 and s3.visible and s3.raised >= 1
    assert not sp1.visible


def test_task_window_layouts_beside_monitoring_panel_and_fits_screen():
    """任务模式窗（1060×952）紧贴监测面板右侧；主界面靠右时整排左移，不压窗口。"""
    from heartwidget.ui.dialogs.placement import layout_task_beside_panel

    class Scr:
        def availableGeometry(self):
            return QRect(0, 0, 2560, 1392)

    class W:
        def __init__(self, w, h, x=0, y=0, visible=True):
            self.w, self.h, self.x, self.y = w, h, x, y
            self.visible = visible

        def width(self):
            return self.w

        def height(self):
            return self.h

        def frameGeometry(self):
            return QRect(self.x, self.y, self.w, self.h)

        def move(self, x, y):
            self.x, self.y = int(x), int(y)

        def isVisible(self):
            return self.visible

        def screen(self):
            return Scr()

    main = W(320, 140, x=2222, y=1234)
    panel = W(520, 600)
    task = W(1060, 952, visible=False)
    layout_task_beside_panel(main, panel, task, gap=10)
    assert main.x == 640
    assert panel.x == main.x + main.w + 10 == 970
    assert task.x == panel.x + panel.w + 10 == 1500
    assert task.x + task.w == 2560
    assert panel.y >= 0 and panel.y + panel.h <= 1392
    assert task.y >= 0 and task.y + task.h <= 1392