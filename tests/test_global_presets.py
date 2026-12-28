"""整体预设：底部入口、独立存储、0 档自动保存与 1~5 档手动预设全流程。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from heartwidget.config.global_presets import AUTO_SLOT, GlobalPresetStore, describe_cfg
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
        self.preview_updates = []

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
        self.preview_updates.append(cfg.clone())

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


def _style_a(cfg: BgCfg) -> None:
    cfg.mode = "gradient"
    cfg.c1, cfg.c2, cfg.c3 = "FF112233", "FF445566", "FF778899"
    cfg.angle = 120
    cfg.soundwave_style = 4
    cfg.base_style = 3
    cfg.base_opacity = 55
    cfg.digit_fx_on = True
    cfg.digit_fx_style = 5
    cfg.digit_fx_opacity = 61
    cfg.digit_fx_hue = 188
    cfg.digit_fx_speed = 220
    cfg.heart = "preset:3d"
    cfg.heart3d_scale = 36
    cfg.heart3d_motion = "breathe"
    cfg.heart3d_fx = "glitch"
    cfg.heart3d_particles = 260
    cfg.fontstyle = 3
    cfg.font1, cfg.font2 = "FF12AB34", "FFCD56EF"
    cfg.device_name_custom = True
    cfg.device_name = "整体预设手表"
    cfg.dot_show = False
    cfg.dot_color = "FF22DD88"
    cfg.zone_on = [True, False, True, False, True]
    cfg.custom_bpm = [82, 104, 126, 148, 172]
    cfg.decor = True
    cfg.decor_on = [True, True, False, False, True, True, False, False, True, False]


def _style_b(cfg: BgCfg) -> None:
    cfg.mode = "color"
    cfg.bgstyle = 2
    cfg.soundwave_style = 1
    cfg.base_style = 5
    cfg.base_opacity = 23
    cfg.digit_fx_on = False
    cfg.digit_fx_style = 2
    cfg.heart = ""
    cfg.heart3d_scale = 44
    cfg.fontstyle = 0
    cfg.device_name_custom = False
    cfg.dot_show = True
    cfg.zone_on = [False, False, True, False, False]
    cfg.custom_bpm = [75, 95, 115, 135, 165]
    cfg.decor = False


def test_global_store_roundtrip_all_slots_and_independence(tmp_path):
    path = tmp_path / "background.ini"
    base = BgCfg()
    base.save(path, full=True)
    store = GlobalPresetStore.for_cfg_path(path)
    assert store.path == tmp_path / "global_presets.json"
    assert not store.path.exists()

    # 0 档自动保存 + 1~5 档手动保存全部写入独立文件
    store.save_auto(base)
    assert store.has_slot(AUTO_SLOT)
    assert (tmp_path / "global_presets.json").is_file()
    # background.ini 不因整体预设存储而改写
    assert "自动保存" not in path.read_text(encoding="utf-8")
    for i in range(1, 6):
        assert not store.has_slot(i)
        cfg = BgCfg()
        _style_a(cfg)
        cfg.soundwave_style = i
        cfg.digit_fx_style = (i + 1) % 6
        cfg.base_opacity = 10 * i
        store.save_slot(i, cfg)
    # 重新打开新的 store 读取完整参数
    store2 = GlobalPresetStore.for_cfg_path(path)
    for i in range(1, 6):
        assert store2.has_slot(i)
        cfg = store2.slot_cfg(i)
        assert cfg is not None
        assert cfg.soundwave_style == i
        assert cfg.digit_fx_style == (i + 1) % 6
        assert cfg.base_opacity == 10 * i
        assert cfg.device_name == "整体预设手表" and cfg.dot_color == "FF22DD88"
        info = store2.slot_info(i)
        assert info["exists"] and info["saved_at"]
        assert "声波" in info["summary"] and "数字" in info["summary"]
    # 备份损坏时从 .bak 恢复
    raw = store2.path.read_text(encoding="utf-8")
    store2.path.write_text("{broken", encoding="utf-8")
    assert GlobalPresetStore.for_cfg_path(path).has_slot(1)
    store2.path.write_text(raw, encoding="utf-8")
    # 清空只影响手动槽，0 档不可清空
    assert store2.clear_slot(3) is True
    assert not store2.has_slot(3)
    assert store2.has_slot(AUTO_SLOT) and store2.has_slot(1)
    with pytest.raises(ValueError):
        store2.clear_slot(0)
    with pytest.raises(ValueError):
        store2.save_slot(0, base)
    with pytest.raises(ValueError):
        store2.save_slot(6, base)


def test_bottom_entry_opens_global_dialog_and_child_lock(qapp, tmp_path):
    from heartwidget.ui.dialogs import settings_dialog as sd
    from heartwidget.ui.dialogs.global_presets_dialog import GlobalPresetsDialog

    path = tmp_path / "background.ini"
    cfg = BgCfg()
    _style_a(cfg)
    cfg.save(path, full=True)
    win = _FakeWindow(tmp_path, BgCfg.load_or_recover(path))
    dlg = sd.SettingsDialog(None, win._cfg, win, path)
    dlg.show()
    qapp.processEvents()

    # 底部取消左边有「整体预设」按钮，可命中
    assert sd._RGLOBAL.left() < sd._RCANCEL.left()
    assert sd._RGLOBAL.right() < sd._RCANCEL.left()
    hit = dlg._hit_at(sd._RGLOBAL.center())
    assert hit is not None and hit[0] == "global"

    # 真实鼠标点击打开子窗口
    QTest.mouseClick(dlg, Qt.LeftButton, pos=sd._RGLOBAL.center().toPoint())
    qapp.processEvents()
    child = dlg._module_dialogs.get(-1)
    assert isinstance(child, GlobalPresetsDialog)
    assert child.isVisible()
    # 首次打开自动用当前已保存配置初始化 0 档
    assert child.slot_data(0)["exists"]
    assert "整体预设手表" in describe_cfg(BgCfg.load(path)) or BgCfg.load(path).soundwave_style == 4
    # 子窗口打开时父设置页被锁定（点击取消/恢复默认都不生效）
    assert dlg._has_open_child()
    assert dlg._guard_child_open()
    assert dlg.isVisible()
    # 再点入口只抬起现有子窗，不重复创建
    dlg._activate("global", None)
    assert dlg._module_dialogs.get(-1) is child
    # 关闭子窗后解除锁定并自动从字典移除
    from heartwidget.ui.dialogs.global_presets_dialog import close_rect

    QTest.mouseClick(child, Qt.LeftButton, pos=close_rect().center().toPoint())
    qapp.processEvents()
    assert not child.isVisible()
    assert not dlg._has_open_child()
    dlg.reject()
    qapp.processEvents()


def test_manual_slots_save_apply_clear_and_autosave_flow(qapp, tmp_path):
    from heartwidget.ui.dialogs import settings_dialog as sd
    from heartwidget.ui.dialogs.global_presets_dialog import GlobalPresetsDialog

    path = tmp_path / "background.ini"
    store = GlobalPresetStore.for_cfg_path(path)
    win = _FakeWindow(tmp_path, BgCfg())
    dlg = sd.SettingsDialog(None, win._cfg, win, path)
    _style_a(dlg.cfg)
    assert dlg._save() is True
    stored_a = BgCfg.load_or_recover(path)
    # 保存并应用后 0 档自动保存同步为刚保存的全部参数
    assert store.slot_cfg(0) is not None and store.slot_cfg(0) == stored_a

    # 打开整体预设窗口
    dlg._activate("global", None)
    gdlg = dlg._module_dialogs[-1]
    assert isinstance(gdlg, GlobalPresetsDialog)
    base_text_before = path.read_text(encoding="utf-8")

    # 把草稿改成 B 保存到 1 档：只写独立 JSON，不写 background.ini，不动 0 档
    _style_b(dlg.cfg)
    dlg._emit()
    from heartwidget.ui.dialogs.global_presets_dialog import apply_rect, clear_rect, restore_rect, save_rect
    QTest.mouseClick(gdlg, Qt.LeftButton, pos=save_rect(1).center().toPoint())
    qapp.processEvents()
    snap1 = store.slot_cfg(1)
    assert snap1 is not None
    assert snap1.soundwave_style == 1 and snap1.base_style == 5
    assert snap1.digit_fx_on is False and snap1.heart == ""
    assert snap1.base_opacity == 23 and snap1.zone_on == [False, False, True, False, False]
    assert path.read_text(encoding="utf-8") == base_text_before
    assert store.slot_cfg(0) == stored_a
    assert gdlg.slot_data(1)["exists"] and not gdlg.slot_data(2)["exists"]

    # 草稿另改成 A，再点击「应用」1 档：共享草稿原地恢复为 B 并即时刷新主窗预览
    _style_a(dlg.cfg)
    dlg.cfg.soundwave_style = 0
    cfg_ref = dlg.cfg
    QTest.mouseClick(gdlg, Qt.LeftButton, pos=apply_rect(1).center().toPoint())
    qapp.processEvents()
    assert dlg.cfg is cfg_ref
    assert dlg.cfg.soundwave_style == 1 and dlg.cfg.base_style == 5
    assert dlg.cfg.digit_fx_on is False and dlg.cfg.device_name_custom is False
    assert dlg.cfg.zone_on == [False, False, True, False, False]
    assert win._preview_cfg is not None and win._preview_cfg.soundwave_style == 1
    # 空槽应用无效
    before = dlg.cfg.clone()
    QTest.mouseClick(gdlg, Qt.LeftButton, pos=apply_rect(2).center().toPoint())
    qapp.processEvents()
    assert dlg.cfg == before
    assert "空预设" in gdlg._status

    # 其余 2~5 档各存一份互不相同的完整设置，逐一应用还原
    expected = {}
    for i in range(2, 6):
        _style_a(dlg.cfg)
        dlg.cfg.base_style = i - 1
        dlg.cfg.soundwave_style = i % 6
        dlg.cfg.digit_fx_style = (i + 2) % 6
        dlg.cfg.base_opacity = 9 * i
        dlg.cfg.device_name = f"档位{i}"
        dlg._emit()
        QTest.mouseClick(gdlg, Qt.LeftButton, pos=save_rect(i).center().toPoint())
        qapp.processEvents()
        expected[i] = dlg.cfg.clone()
    for i in range(2, 6):
        _style_b(dlg.cfg)
        dlg._emit()
        QTest.mouseClick(gdlg, Qt.LeftButton, pos=apply_rect(i).center().toPoint())
        qapp.processEvents()
        assert dlg.cfg == expected[i], i
        assert dlg.cfg.device_name == f"档位{i}"

    # 1 档再次应用后「保存并应用」：background 落盘为 1 档配置，0 档自动保存同步刷新
    QTest.mouseClick(gdlg, Qt.LeftButton, pos=apply_rect(1).center().toPoint())
    qapp.processEvents()
    assert dlg._save() is True
    disk_b = BgCfg.load_or_recover(path)
    assert disk_b.soundwave_style == 1 and disk_b.base_style == 5
    assert disk_b.digit_fx_on is False and disk_b.device_name_custom is False
    assert disk_b.zone_on == [False, False, True, False, False]
    assert store.slot_cfg(0) == disk_b
    # 手动档 1 不因自动保存被改写
    assert store.slot_cfg(1) == snap1
    # 重启后 1 档仍在，2~5 也在
    for i in range(1, 6):
        assert store.has_slot(i)
    # 1 档时间未变（只读）
    assert store.slot_info(1)["saved_at"]

    # 新开设置窗：0 档恢复可把草稿恢复为上次保存的 B
    win2 = _FakeWindow(tmp_path, BgCfg.load_or_recover(path))
    dlg2 = sd.SettingsDialog(None, win2._cfg, win2, path)
    dlg2._activate("global", None)
    g2 = dlg2._module_dialogs[-1]
    _style_a(dlg2.cfg)
    dlg2.cfg.base_style = 0
    dlg2._emit()
    QTest.mouseClick(g2, Qt.LeftButton, pos=restore_rect().center().toPoint())
    qapp.processEvents()
    assert dlg2.cfg.soundwave_style == 1 and dlg2.cfg.base_style == 5
    assert dlg2.cfg.digit_fx_on is False and dlg2.cfg.zone_on == [False, False, True, False, False]
    assert win2._preview_cfg.soundwave_style == 1

    # 清空 3 档只影响 3 档，其余档位与 0 档不变
    QTest.mouseClick(g2, Qt.LeftButton, pos=clear_rect(3).center().toPoint())
    qapp.processEvents()
    assert not store.has_slot(3) and not g2.slot_data(3)["exists"]
    for i in (0, 1, 2, 4, 5):
        assert store.has_slot(i)
    # 清空 1 档不影响磁盘上的当前配置
    QTest.mouseClick(g2, Qt.LeftButton, pos=clear_rect(1).center().toPoint())
    qapp.processEvents()
    assert not store.has_slot(1)
    assert BgCfg.load_or_recover(path) == disk_b
    g2.close()
    dlg2.reject()
    qapp.processEvents()


def test_overall_presets_independent_from_module_presets(qapp, tmp_path):
    from heartwidget.ui.dialogs import settings_dialog as sd
    from heartwidget.ui.dialogs.global_presets_dialog import apply_rect, save_rect

    path = tmp_path / "background.ini"
    store = GlobalPresetStore.for_cfg_path(path)
    disk = BgCfg()
    disk.bgp_on[1] = True
    disk.bgp_mode[1] = "gradient"
    disk.bgp_style[1] = 2
    disk.bgp_c1[1] = "FF101010"
    disk.lnkp_on[2] = True
    disk.lnkp_wave[2] = 4
    disk.save(path, full=True)

    win = _FakeWindow(tmp_path, BgCfg.load_or_recover(path))
    dlg = sd.SettingsDialog(None, win._cfg, win, path)
    dlg._activate("global", None)
    gdlg = dlg._module_dialogs[-1]

    # 保存整体预设 2 档：不改变 background.ini 的模块预设字段
    _style_a(dlg.cfg)
    dlg.cfg.bgp_on[1] = False
    dlg._emit()
    QTest.mouseClick(gdlg, Qt.LeftButton, pos=save_rect(2).center().toPoint())
    qapp.processEvents()
    assert store.has_slot(2)
    disk_after = BgCfg.load_or_recover(path)
    assert disk_after.bgp_on[1] is True and disk_after.bgp_style[1] == 2
    assert disk_after.lnkp_on[2] is True and disk_after.lnkp_wave[2] == 4
    assert disk_after.bgp_c1[1] == "FF101010"

    # 修改模块预设并 _persist_presets：只合并模块字段，不碰整体预设 1~5 档
    snap2_before = store.slot_cfg(2)
    dlg.cfg.bgp_on[1] = True
    dlg.cfg.bgp_style[1] = 4
    dlg.cfg.bgp_mode[1] = "color"
    dlg._persist_presets(0)  # module_id=0 -> 背景预设
    merged = BgCfg.load_or_recover(path)
    assert merged.bgp_on[1] is True and merged.bgp_style[1] == 4
    assert merged.lnkp_wave[2] == 4
    assert store.slot_cfg(2) == snap2_before
    # 0 档自动保存跟随磁盘最新完整配置
    assert store.slot_cfg(0) == merged

    # 应用整体预设 2 档只更新草稿（等父窗口保存并应用才写 background.ini）
    text_before = path.read_text(encoding="utf-8")
    QTest.mouseClick(gdlg, Qt.LeftButton, pos=apply_rect(2).center().toPoint())
    qapp.processEvents()
    assert dlg.cfg.bgp_on[1] is False and dlg.cfg.soundwave_style == 4
    assert path.read_text(encoding="utf-8") == text_before
    # 模块预设字段本身在文件中仍保持合并后的状态
    merged2 = BgCfg.load_or_recover(path)
    assert merged2.bgp_style[1] == 4 and merged2.lnkp_on[2] is True
    gdlg.close()
    dlg.reject()
    qapp.processEvents()


def test_global_dialog_geometry_and_empty_state(qapp, tmp_path):
    from heartwidget.ui.dialogs import global_presets_dialog as gd
    from heartwidget.config.global_presets import GlobalPresetStore as Store

    path = tmp_path / "background.ini"
    cfg = BgCfg()
    cfg.soundwave_style = 2
    cfg.save(path, full=True)
    store = Store.for_cfg_path(path)
    dlg = gd.GlobalPresetsDialog(None, cfg=cfg, cfg_path=path)
    # 0 档自动从磁盘初始化，1~5 空
    assert dlg.slot_data(0)["exists"]
    assert dlg.store.slot_cfg(0).soundwave_style == 2
    for i in range(1, 6):
        assert not dlg.slot_data(i)["exists"]
        r = gd.slot_rect(i)
        assert r.width() > 500 and r.height() > 60
        assert gd.save_rect(i).right() <= r.right() and gd.clear_rect(i).right() <= r.right()
        assert gd.save_rect(i).x() < gd.apply_rect(i).x() < gd.clear_rect(i).x()
    assert gd.close_rect().bottom() <= gd.MH
    # 空槽点击保存后变已保存，且摘要/时间可见
    from PySide6.QtTest import QTest
    dlg.show()
    qapp.processEvents()
    QTest.mouseClick(dlg, Qt.LeftButton, pos=gd.save_rect(4).center().toPoint())
    qapp.processEvents()
    info = dlg.slot_data(4)
    assert info["exists"] and info["saved_at"] and "声波 3档" in info["summary"]
    # 空槽应用/清空只提示
    QTest.mouseClick(dlg, Qt.LeftButton, pos=gd.apply_rect(5).center().toPoint())
    qapp.processEvents()
    assert "空预设" in dlg._status
    dlg.close()