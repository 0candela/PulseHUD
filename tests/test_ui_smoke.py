"""UI 层冒烟测试（offscreen）：模块可导入、主窗可构造并完成一次绘制、设置弹窗可打开/取消。"""

from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from heartwidget.config import BgCfg, PositionStore  # noqa: E402
from heartwidget.data.models import AcquisitionSnapshot  # noqa: E402
from heartwidget.ui import constants  # noqa: E402
from heartwidget.ui.hotkey import parse_hotkey  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


class _Ctrl:
    def __init__(self, snap: AcquisitionSnapshot) -> None:
        self.snap = snap

    def snapshot(self):
        return self.snap

    def visible_devices(self):
        return []

    def connect_to(self, address):
        pass

    def rescan(self):
        pass

    def close_device_panel(self):
        pass

    def open_device_panel(self):
        pass

    def manual_connect(self):
        pass

    def stop(self):
        pass


class _Worker:
    def set_zone_names(self, names):
        pass

    def stop(self):
        pass


class _Music:
    def sync(self, *a, **k):
        pass

    def refresh(self):
        pass

    def toggle_pause(self):
        return False

    def stop(self):
        pass

    def shutdown(self):
        pass


def _snap(**kw) -> AcquisitionSnapshot:
    base = dict(
        status="已连接", panel_message="", panel_open=False, connected=True, busy=False,
        device_name="OPPO Watch 3 Pro", last_address=0, hr=118, history=(100, 110, 118),
        last_beat_wall=time.time() - 0.02,
    )
    base.update(kw)
    return AcquisitionSnapshot(**base)


def test_parse_hotkey_known_specs():
    mods, vk = parse_hotkey("Ctrl+Alt+P")
    assert mods == 0x0002 | 0x0001
    assert vk == ord("P")
    assert parse_hotkey("") == (0, None)
    assert parse_hotkey("Ctrl+Alt+不存在的键")[1] is None


def test_geometry_constants_sane(qapp):
    from heartwidget.ui.painters.header import header_layout
    assert constants.WIDTH == 320 and constants.HEIGHT_MAIN == 140 and constants.HEIGHT_PANEL == 292
    assert constants.LOCK_RECT.right() <= constants.CLOSE_RECT.left()
    ly = header_layout(("巡航", "同调", "过载", "临界", "爆星"))
    assert ly.pal_l < ly.lock_l < ly.close_l
    assert ly.z_right == ly.close_l - 8.0


def test_main_window_and_settings_dialog_smoke(qapp, tmp_path):
    from heartwidget.ui.dialogs.settings_dialog import SettingsDialog
    from heartwidget.ui.main_window import MainWindow

    (tmp_path / "用户数据").mkdir()
    store = PositionStore(tmp_path / "用户数据" / "position.ini")
    root = tmp_path
    cfg = BgCfg()
    win = MainWindow(
        cfg=cfg, cfg_path=root / "用户数据" / "background.ini", pos_store=store,
        controller=_Ctrl(_snap()), worker=_Worker(), zone_music=_Music(), root=root,
    )
    win.setGeometry(20, 20, win.width(), win.height())
    win.show()
    qapp.processEvents()
    win._tick()
    qapp.processEvents()
    pix = win.grab()
    assert pix.width() == constants.WIDTH and pix.height() == constants.HEIGHT_MAIN

    dlg = SettingsDialog(win, cfg, win, root / "用户数据" / "background.ini")
    dlg.show()
    qapp.processEvents()
    assert dlg.size().width() == 620 and dlg.size().height() == 860
    dlg.reject()
    qapp.processEvents()

    win._closing = True
    win._timer.stop()
    win.close()