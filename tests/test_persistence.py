"""设置持久化：完整参数快照、关闭自动保存、重启回读与备份恢复。"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from heartwidget.config.settings import BgCfg


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


class _FakeWindow:
    def __init__(self, root: Path, cfg: BgCfg) -> None:
        self._root = root
        self._cfg = cfg.clone()
        self.cfg = cfg.clone()
        self._preview_cfg = None
        self.applied = []

    @property
    def app_root(self) -> Path:
        return self._root

    @property
    def committed_cfg(self) -> BgCfg:
        return self._cfg

    def begin_preview(self, cfg: BgCfg) -> None:
        self._preview_cfg = cfg.clone()
        self.cfg = cfg.clone()

    def set_preview_zone(self, zone: int) -> None:
        self.zone = int(zone)

    def update_preview(self, cfg: BgCfg) -> None:
        self._preview_cfg = cfg.clone()
        self.cfg = cfg.clone()

    def toggle_preview(self, enabled: bool) -> None:
        self.previewing = bool(enabled)

    def end_preview(self) -> None:
        self._preview_cfg = None
        self.previewing = False
        self.cfg = self._cfg.clone()

    def apply_config(self, cfg: BgCfg) -> None:
        self._cfg = cfg.clone()
        self.cfg = cfg.clone()
        self.applied.append(cfg.clone())


def _decorate(cfg: BgCfg) -> None:
    cfg.mode = "gradient"
    cfg.c1, cfg.c2, cfg.c3 = "FF102030", "FF405060", "FF708090"
    cfg.angle = 128
    cfg.bgstyle = 3
    cfg.wave = 4
    cfg.soundwave_style = 5
    cfg.base_style = 4
    cfg.base_opacity = 67
    cfg.device_name_custom = True
    cfg.device_name = "我的测试手表"
    cfg.dot_show = False
    cfg.dot_color = "FFFFB02E"
    cfg.fontstyle = 4
    cfg.font1, cfg.font2 = "FF112233", "FFAABBCC"
    cfg.fontangle = 77
    cfg.digit_fx_on = True
    cfg.digit_fx_style = 5
    cfg.digit_fx_opacity = 63
    cfg.digit_fx_hue = 210
    cfg.digit_fx_speed = 180
    cfg.heart = "preset:3d"
    cfg.heart3d_scale = 33
    cfg.heart3d_color_mode = "gradient"
    cfg.heart3d_theme = "rainbow"
    cfg.heart3d_motion = "breathe"
    cfg.heart3d_speed = "2.0"
    cfg.heart3d_fx = "glitch"
    cfg.heart3d_particles = 240
    cfg.music = False
    cfg.engine = False
    cfg.decor = True
    cfg.decor_on = [True, False, True, False, True, False, True, False, True, False]
    cfg.zone_on = [False, True, False, True, True]
    cfg.zone_loop = [False, False, True, False, True]
    cfg.zone_names = ["一", "二", "三", "四", "五"]
    cfg.custom_bpm = [80, 100, 120, 140, 170]
    cfg.hotkey = "Ctrl+Shift+F9"
    cfg.bgp_on[1] = True
    cfg.bgp_mode[1] = "gradient"
    cfg.bgp_style[1] = 2
    cfg.bgp_c1[1], cfg.bgp_c2[1], cfg.bgp_c3[1] = "FF111111", "FF222222", "FF333333"
    cfg.bgp_angle[1] = 45
    cfg.lnkp_on[2] = True
    cfg.lnkp_decor[2] = True
    cfg.lnkp_mask[2] = 129
    cfg.lnkp_wave[2] = 3
    cfg.fntp_on[0] = True
    cfg.fntp_c1[0], cfg.fntp_c2[0] = "FF00FF88", "FFAA44FF"
    cfg.fntp_angle[0], cfg.fntp_style[0] = 60, 3


def test_full_snapshot_saves_every_parameter_and_recovers_from_backup(tmp_path):
    path = tmp_path / "background.ini"
    cfg = BgCfg()
    _decorate(cfg)
    cfg.save(path, full=True)
    text = path.read_text(encoding="utf-8")
    # 等于默认值的键也必须显式写入，保证所有可调项都是持久参数
    for key in (
        "mode=", "soundwavestyle=", "basestyle=", "baseopacity=", "dfxon=", "dfxstyle=",
        "dfxopacity=63", "dfxhue=210", "dfxspeed=180", "heart3dscale=33",
        "heart3dmotion=breathe", "devicename=我的测试手表", "devicecustom=1",
        "dotshow=0", "dotcolor=FFFFB02E", "fntp0fx=", "bgp1mode=gradient",
    ):
        assert key in text, key
    loaded = BgCfg.load(path)
    assert loaded == cfg
    # 重启后新建主窗口读取配置，应与保存前完全一致
    win = _FakeWindow(tmp_path, BgCfg.load_or_recover(path))
    assert win._cfg.digit_fx_style == 5
    assert win._cfg.soundwave_style == 5
    assert win._cfg.base_style == 4
    assert win._cfg.heart3d_particles == 240

    # 主文件损坏时从最近一次保存的 .bak 恢复完整配置
    assert (tmp_path / "background.ini.bak").is_file()
    path.write_text("broken without keys\n", encoding="utf-8")
    recovered = BgCfg.load_or_recover(path)
    assert recovered == cfg


def test_settings_apply_click_saves_and_reopen_from_disk_restores_everything(qapp, tmp_path):
    from heartwidget.ui.dialogs.settings_dialog import SettingsDialog

    path = tmp_path / "background.ini"
    win = _FakeWindow(tmp_path, BgCfg())
    dlg = SettingsDialog(None, win._cfg, win, path)
    _decorate(dlg.cfg)
    assert dlg._save() is True
    assert path.is_file()
    disk = BgCfg.load(path)
    assert disk.soundwave_style == 5 and disk.base_style == 4
    assert disk.digit_fx_style == 5 and disk.digit_fx_opacity == 63
    assert disk.heart3d_particles == 240 and disk.heart3d_fx == "glitch"
    assert disk.device_name == "我的测试手表" and disk.dot_color == "FFFFB02E"
    assert disk.fntp_on[0] and disk.bgp_on[1] and disk.lnkp_on[2]
    # 主窗口使用的是刚写入磁盘并回读的状态
    assert win.applied and win.applied[-1] == disk

    # 模拟重启：从文件重新加载并打开设置窗，各项高亮/数值应保持
    reloaded = BgCfg.load_or_recover(path)
    win2 = _FakeWindow(tmp_path, reloaded)
    dlg2 = SettingsDialog(None, win2._cfg, win2, path)
    assert dlg2.cfg == reloaded
    assert dlg2.cfg.digit_fx_style == 5
    assert dlg2.cfg.soundwave_style == 5
    assert dlg2.cfg.base_style == 4
    assert dlg2.cfg.device_name_custom and dlg2.cfg.device_name == "我的测试手表"
    dlg2.reject()


def test_close_button_autosaves_while_cancel_discards(qapp, tmp_path):
    from heartwidget.ui.dialogs.settings_dialog import SettingsDialog

    path = tmp_path / "background.ini"
    win = _FakeWindow(tmp_path, BgCfg())
    dlg = SettingsDialog(None, win._cfg, win, path)
    dlg.show()
    qapp.processEvents()
    dlg.cfg.soundwave_style = 3
    dlg.cfg.base_style = 2
    dlg.cfg.digit_fx_style = 4
    dlg.cfg.heart3d_scale = 28
    dlg._emit()
    # 右上角关闭 = 自动保存并应用，不再丢设置
    dlg._activate("close", None)
    qapp.processEvents()
    assert not dlg.isVisible()
    saved = BgCfg.load(path)
    assert (saved.soundwave_style, saved.base_style, saved.digit_fx_style, saved.heart3d_scale) == (3, 2, 4, 28)
    assert win.applied and win.applied[-1].digit_fx_style == 4

    # 底部取消仍按原语义放弃改动，不影响上次保存
    dlg2 = SettingsDialog(None, win.cfg, win, path)
    dlg2.cfg.soundwave_style = 0
    dlg2.cfg.base_style = 0
    dlg2.reject()
    qapp.processEvents()
    after = BgCfg.load(path)
    assert (after.soundwave_style, after.base_style) == (3, 2)


def test_preserve_real_user_config_key_roundtrip(tmp_path):
    # 旧版 77 行左右的非完整配置也能被完整读取，并在下次保存后升级为完整快照
    path = tmp_path / "background.ini"
    path.write_text(
        "mode=color\nc1=FF050914\nc2=FF0C112C\nc3=FF09081A\nangle=35\nimage=\n"
        "font1=FF38E8FF\nfont2=FFF472B6\nfontangle=0\nfontstyle=0\nheart=preset:3d\n"
        "heart3dscale=40\nheart3dcolormode=gradient\nsoundwavestyle=1\nbasestyle=2\n"
        "dfxstyle=2\nhotkey=Ctrl+Alt+P\n",
        encoding="utf-8",
    )
    cfg = BgCfg.load_or_recover(path)
    assert (cfg.soundwave_style, cfg.base_style, cfg.digit_fx_style, cfg.heart3d_scale) == (1, 2, 2, 40)
    cfg.save(path, full=True)
    assert len(path.read_text(encoding="utf-8").splitlines()) >= 180
    assert BgCfg.load_or_recover(path) == cfg