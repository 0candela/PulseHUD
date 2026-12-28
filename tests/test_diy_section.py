"""全息视界 · DIY 五档（档位 1~5 BPM 输入 / 播放 / 音乐选择）逐项验收。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from heartwidget.audio.zone_music import ZoneMusicManager  # noqa: E402
from heartwidget.compute.zones import zone_index  # noqa: E402
from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui.dialogs import holo_paint  # noqa: E402
from heartwidget.ui.dialogs.settings_dialog import SettingsDialog  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


class _FakeWindow:
    def __init__(self, root: Path, cfg: BgCfg | None = None) -> None:
        self._root = root
        self.cfg = cfg.clone() if cfg is not None else BgCfg()
        self.applied: BgCfg | None = None
        self.previewing = False

    @property
    def app_root(self) -> Path:
        return self._root

    @property
    def committed_cfg(self) -> BgCfg:
        return self.cfg

    def begin_preview(self, cfg: BgCfg) -> None:
        self.cfg = cfg.clone()

    def set_preview_zone(self, zone: int) -> None:
        pass

    def update_preview(self, cfg: BgCfg) -> None:
        self.cfg = cfg.clone()

    def toggle_preview(self, enabled: bool) -> None:
        self.previewing = bool(enabled)

    def end_preview(self) -> None:
        self.previewing = False

    def apply_config(self, cfg: BgCfg) -> None:
        self.applied = cfg.clone()
        self.cfg = cfg.clone()

    def open_music_logic(self) -> None:
        pass

    def close_music_logic(self) -> None:
        pass


def _make_dialog(qapp, tmp_path, cfg: BgCfg | None = None):
    win = _FakeWindow(tmp_path, cfg)
    dlg = SettingsDialog(None, win.cfg, win, tmp_path / "background.ini")
    dlg._reveal = 1.0
    dlg.show()
    qapp.processEvents()
    return dlg, win


def _scroll_to(dlg, qapp, key: str, margin: float = 220.0) -> None:
    dlg._scroll_y = max(0.0, float(dlg._layout()[key]) - margin)
    dlg._clamp_scroll()
    dlg._invalidate()
    qapp.processEvents()


def _viewport_pt(dlg, content_pt: QPointF) -> QPoint:
    return QPoint(int(round(content_pt.x())), int(round(content_pt.y() - dlg._scroll_y)))


def _click_content(dlg, content_pt: QPointF) -> None:
    QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _viewport_pt(dlg, content_pt))


def _hits(dlg):
    if dlg._content_dirty or dlg._content_pix is None:
        dlg._render_content_cache()
    return list(dlg._hits)


def _hit_rect(dlg, action: str, arg=None):
    for rect, act, a in _hits(dlg):
        if act == action and (arg is None or a == arg):
            return rect
    raise AssertionError(f"hit not found: {action} {arg!r}")


def _write_music_files(root: Path) -> None:
    base = root / "用户数据" / "音乐"
    (base / "同调").mkdir(parents=True, exist_ok=True)
    (base / "过载").mkdir(parents=True, exist_ok=True)
    (base / "爆星").mkdir(parents=True, exist_ok=True)
    (base / "同调" / "sync.mp3").write_bytes(b"sync")
    (base / "过载" / "雨爱DJ.mp3").write_bytes(b"rain")
    (base / "爆星" / "star.mp3").write_bytes(b"star")


# ----------------------------------------------------------------------
# 1. 五档存在、位置/尺寸与 C# 一致；默认档位开启时锁定，全关时解锁
# ----------------------------------------------------------------------
def test_diy_five_rows_geometry_and_unlock_rule(qapp, tmp_path):
    cfg = BgCfg()
    cfg.zone_on = [True] * 5
    dlg, win = _make_dialog(qapp, tmp_path, cfg)
    _scroll_to(dlg, qapp, "diy_rows", margin=220.0)
    L = dlg._layout()
    # 五档尺寸/坐标（C# CustomRowRect / CustomBpmRect / CustomMusicRect）
    for i in range(5):
        row = holo_paint.diy_row_rect(L["diy_rows"], i)
        assert row == QRectF(30, L["diy_rows"] + i * 36, 560, 32)
        assert holo_paint.diy_bpm_rect(L["diy_rows"], i) == QRectF(106, row.y() + 4, 64, 24)
        assert holo_paint.diy_music_rect(L["diy_rows"], i) == QRectF(250, row.y() + 4, 330, 24)

    # 默认五档任一开启 → DIY 5 行整体禁用，不注册输入/音乐命中
    acts = [(a, arg) for _r, a, arg in _hits(dlg) if a in ("custom_bpm", "custom_music")]
    assert acts == []
    assert not dlg._custom_unlocked()
    dlg._activate("custom_bpm", 0)
    assert dlg._custom_edit_row == -1
    dlg._activate("custom_music", 0)
    assert dlg._custom_music_drop == -1
    assert not dlg.grab().isNull()

    # 全部禁用 → DIY 解锁，5 个 BPM 框 + 5 个音乐框全部登记
    dlg._activate("tier_all", False)
    qapp.processEvents()
    _scroll_to(dlg, qapp, "diy_rows", margin=220.0)
    L = dlg._layout()
    hits = _hits(dlg)
    bpm_args = sorted(arg for _r, a, arg in hits if a == "custom_bpm")
    mus_args = sorted(arg for _r, a, arg in hits if a == "custom_music")
    assert bpm_args == [0, 1, 2, 3, 4]
    assert mus_args == [0, 1, 2, 3, 4]
    assert dlg._custom_unlocked()
    # 每行都能单独点开 BPM 编辑
    for i in range(5):
        _scroll_to(dlg, qapp, "diy_rows", margin=220.0)
        br = holo_paint.diy_bpm_rect(dlg._layout()["diy_rows"], i)
        _click_content(dlg, br.center())
        qapp.processEvents()
        assert dlg._custom_edit_row == i
        QTest.keyClick(dlg, Qt.Key_Escape)  # 取消编辑
        qapp.processEvents()
        assert dlg._custom_edit_row == -1

    # 解锁状态下启用任一默认档位 → DIY 重新锁定；正在输入的 BPM 会先提交（C# CustomUnlocked）
    _scroll_to(dlg, qapp, "diy_rows", margin=220.0)
    br = holo_paint.diy_bpm_rect(dlg._layout()["diy_rows"], 1)
    _click_content(dlg, br.center())
    qapp.processEvents()
    QTest.keyClick(dlg, Qt.Key_1)
    QTest.keyClick(dlg, Qt.Key_2)
    QTest.keyClick(dlg, Qt.Key_5)
    qapp.processEvents()
    dlg._set_zone_on(2, True)
    qapp.processEvents()
    assert not dlg._custom_unlocked()
    assert dlg._custom_edit_row == -1
    assert dlg.cfg.custom_bpm[1] == 125
    _scroll_to(dlg, qapp, "diy_rows", margin=220.0)
    acts = [(a, arg) for _r, a, arg in _hits(dlg) if a in ("custom_bpm", "custom_music")]
    assert acts == []

    # 再次全部禁用 → 解锁且刚提交的值仍在
    dlg._activate("tier_all", False)
    qapp.processEvents()
    _scroll_to(dlg, qapp, "diy_rows", margin=220.0)
    assert dlg.cfg.custom_bpm[1] == 125
    assert sum(1 for _r, a, _arg in _hits(dlg) if a == "custom_bpm") == 5
    dlg.close()


# ----------------------------------------------------------------------
# 2. BPM 输入：数字 / 退格 / Enter / Esc / 点击别处提交 / 0~250 限制 / 保存
# ----------------------------------------------------------------------
def test_diy_bpm_input_edit_commit_cancel_clamp_and_persist(qapp, tmp_path):
    cfg = BgCfg()
    cfg.zone_on = [False] * 5
    cfg.custom_bpm = [0, 0, 0, 0, 180]
    cfg.custom_music = ["", "", "", "", r"音乐\爆星\star.mp3"]
    dlg, win = _make_dialog(qapp, tmp_path, cfg)
    _scroll_to(dlg, qapp, "diy_rows", margin=200.0)
    y0 = dlg._layout()["diy_rows"]

    # 档位 1：点击输入框 → 输入 123 → Enter 提交
    _click_content(dlg, holo_paint.diy_bpm_rect(y0, 0).center())
    qapp.processEvents()
    assert dlg._custom_edit_row == 0 and dlg._custom_edit_buf == ""
    QTest.keyClick(dlg, Qt.Key_1)
    QTest.keyClick(dlg, Qt.Key_2)
    QTest.keyClick(dlg, Qt.Key_3)
    qapp.processEvents()
    assert dlg._custom_edit_buf == "123"
    assert not dlg.grab().isNull()  # 编辑态渲染（含光标）
    QTest.keyClick(dlg, Qt.Key_Return)
    qapp.processEvents()
    assert dlg._custom_edit_row == -1
    assert dlg.cfg.custom_bpm[0] == 123

    # 档位 2：最多 3 位数字，Backspace 删除后提交
    _click_content(dlg, holo_paint.diy_bpm_rect(y0, 1).center())
    qapp.processEvents()
    QTest.keyClick(dlg, Qt.Key_9)
    QTest.keyClick(dlg, Qt.Key_9)
    QTest.keyClick(dlg, Qt.Key_9)
    QTest.keyClick(dlg, Qt.Key_9)  # 第 4 位被忽略
    qapp.processEvents()
    assert dlg._custom_edit_buf == "999"
    QTest.keyClick(dlg, Qt.Key_Backspace)
    qapp.processEvents()
    assert dlg._custom_edit_buf == "99"
    QTest.keyClick(dlg, Qt.Key_Enter)
    qapp.processEvents()
    assert dlg.cfg.custom_bpm[1] == 99

    # 档位 3：999 → 提交时钳到 250
    _click_content(dlg, holo_paint.diy_bpm_rect(y0, 2).center())
    qapp.processEvents()
    for key in (Qt.Key_9, Qt.Key_9, Qt.Key_9):
        QTest.keyClick(dlg, key)
    QTest.keyClick(dlg, Qt.Key_Return)
    qapp.processEvents()
    assert dlg.cfg.custom_bpm[2] == 250

    # 档位 4：输入 0 → 提交为 0（渲染显示 —）
    _click_content(dlg, holo_paint.diy_bpm_rect(y0, 3).center())
    qapp.processEvents()
    QTest.keyClick(dlg, Qt.Key_0)
    QTest.keyClick(dlg, Qt.Key_Return)
    qapp.processEvents()
    assert dlg.cfg.custom_bpm[3] == 0
    assert not dlg.grab().isNull()

    # 档位 5：Esc 取消，保留原值 180；不关闭设置窗
    _click_content(dlg, holo_paint.diy_bpm_rect(y0, 4).center())
    qapp.processEvents()
    assert dlg._custom_edit_buf == "180"
    QTest.keyClick(dlg, Qt.Key_Backspace)
    QTest.keyClick(dlg, Qt.Key_5)
    qapp.processEvents()
    assert dlg._custom_edit_buf == "185"
    QTest.keyClick(dlg, Qt.Key_Escape)
    qapp.processEvents()
    assert dlg._custom_edit_row == -1
    assert dlg.cfg.custom_bpm[4] == 180
    assert dlg.isVisible()

    # 点击输入框以外（空白处）自动提交
    _click_content(dlg, holo_paint.diy_bpm_rect(y0, 4).center())
    qapp.processEvents()
    QTest.keyClick(dlg, Qt.Key_Backspace)
    QTest.keyClick(dlg, Qt.Key_Backspace)
    QTest.keyClick(dlg, Qt.Key_Backspace)
    for key in (Qt.Key_2, Qt.Key_0, Qt.Key_0):
        QTest.keyClick(dlg, key)
    qapp.processEvents()
    assert dlg._custom_edit_buf == "200"
    L = dlg._layout()
    _click_content(dlg, QPointF(300.0, L["diy_title"] - 1.0))  # 帝王引擎与 DIY 标题之间的空白
    qapp.processEvents()
    assert dlg._custom_edit_row == -1
    assert dlg.cfg.custom_bpm[4] == 200

    # 保存并持久化
    dlg._save()
    qapp.processEvents()
    expected = [123, 99, 250, 0, 200]
    assert BgCfg.load(tmp_path / "background.ini").custom_bpm == expected
    assert win.applied is not None and win.applied.custom_bpm == expected
    assert win.applied.custom_music[4] == r"音乐\爆星\star.mp3"


# ----------------------------------------------------------------------
# 3. 音乐选择下拉：列表 / 选中 / 浏览本地文件（目录内相对路径 / 目录外复制）
# ----------------------------------------------------------------------
def test_diy_music_dropdown_select_browse_and_close_behavior(qapp, tmp_path):
    _write_music_files(tmp_path)
    base = tmp_path / "用户数据" / "音乐"
    (base / "ignore.txt").write_text("x", encoding="utf-8")
    (base / "临界").mkdir(parents=True, exist_ok=True)
    (base / "临界" / "edge.mp3").write_bytes(b"edge")

    cfg = BgCfg()
    cfg.zone_on = [False] * 5
    dlg, win = _make_dialog(qapp, tmp_path, cfg)
    _scroll_to(dlg, qapp, "diy_rows", margin=220.0)
    y0 = dlg._layout()["diy_rows"]

    # 点档位 1 音乐框展开下拉：列表 = 浏览本地文件… + 根目录 音乐 下全部音频（递归 / 过滤 / 排序）
    _click_content(dlg, holo_paint.diy_music_rect(y0, 0).center())
    qapp.processEvents()
    assert dlg._custom_music_drop == 0
    labels = dlg._custom_music_drop_labels()
    assert labels[0] == "浏览本地文件…"
    assert labels[1:] == [
        r"音乐\同调\sync.mp3", r"音乐\临界\edge.mp3", r"音乐\爆星\star.mp3", r"音乐\过载\雨爱DJ.mp3",
    ] or sorted(labels[1:], key=str.lower) == sorted(
        [r"音乐\同调\sync.mp3", r"音乐\临界\edge.mp3", r"音乐\爆星\star.mp3", r"音乐\过载\雨爱DJ.mp3"],
        key=str.lower,
    )
    assert all("ignore.txt" not in x for x in labels)
    assert not dlg.grab().isNull()
    pick_hits = [(r, a, arg) for r, a, arg in _hits(dlg) if a == "custom_music_pick"]
    assert len(pick_hits) == len(labels)

    # 选中一个已有文件 → 写入 custom_music[0] 并关闭下拉
    target_label = r"音乐\同调\sync.mp3"
    mi = labels.index(target_label)
    hit = next(r for r, a, arg in pick_hits if arg == (0, mi))
    _click_content(dlg, hit.center())
    qapp.processEvents()
    assert dlg._custom_music_drop == -1
    assert dlg.cfg.custom_music[0] == target_label
    assert win.applied is None  # 仅草稿 / 实时预览，保存前不提交配置
    assert not dlg.grab().isNull()

    # 重新展开档位 2：点击下拉面板以外 → 只关闭下拉，不改配置、不触发底层控件
    _scroll_to(dlg, qapp, "diy_rows", margin=220.0)
    _click_content(dlg, holo_paint.diy_music_rect(dlg._layout()["diy_rows"], 1).center())
    qapp.processEvents()
    assert dlg._custom_music_drop == 1
    engine_before = dlg.cfg.engine
    _click_content(dlg, QPointF(100.0, dlg._layout()["diy_title"] - 1.0))  # 下拉面板左下方空白
    qapp.processEvents()
    assert dlg._custom_music_drop == -1
    assert dlg.cfg.engine == engine_before
    assert dlg.cfg.custom_music[1] == ""
    assert dlg.isVisible()

    # Esc 先关下拉，再按才关闭设置窗
    _scroll_to(dlg, qapp, "diy_rows", margin=220.0)
    _click_content(dlg, holo_paint.diy_music_rect(dlg._layout()["diy_rows"], 2).center())
    qapp.processEvents()
    assert dlg._custom_music_drop == 2
    QTest.keyClick(dlg, Qt.Key_Escape)
    qapp.processEvents()
    assert dlg._custom_music_drop == -1
    assert dlg.isVisible()

    # 浏览本地文件：目录外文件 → 复制到 用户数据\音乐\<档位名>DIY\ 并写相对路径
    external = tmp_path / "outside" / "new_song.ogg"
    external.parent.mkdir(parents=True, exist_ok=True)
    external.write_bytes(b"newsong")
    _scroll_to(dlg, qapp, "diy_rows", margin=220.0)
    _click_content(dlg, holo_paint.diy_music_rect(dlg._layout()["diy_rows"], 3).center())
    qapp.processEvents()
    assert dlg._custom_music_drop == 3
    dlg.pick_file = lambda *a: str(external)
    browse_hit = _hit_rect(dlg, "custom_music_pick", (3, 0))
    _click_content(dlg, browse_hit.center())
    qapp.processEvents()
    assert dlg._custom_music_drop == -1
    assert dlg.cfg.custom_music[3] == r"音乐\临界DIY\new_song.ogg"
    copied = tmp_path / "用户数据" / "音乐" / "临界DIY" / "new_song.ogg"
    assert copied.is_file() and copied.read_bytes() == b"newsong"

    # 浏览本地文件：目录内文件 → 直接保存相对 用户数据 的路径，不复制
    inside = tmp_path / "用户数据" / "音乐" / "同调" / "local.flac"
    inside.write_bytes(b"local")
    _scroll_to(dlg, qapp, "diy_rows", margin=220.0)
    _click_content(dlg, holo_paint.diy_music_rect(dlg._layout()["diy_rows"], 4).center())
    qapp.processEvents()
    assert dlg._custom_music_drop == 4
    dlg.pick_file = lambda *a: str(inside)
    browse_hit = _hit_rect(dlg, "custom_music_pick", (4, 0))
    _click_content(dlg, browse_hit.center())
    qapp.processEvents()
    assert dlg.cfg.custom_music[4] == r"音乐\同调\local.flac"
    # 与 C# 一致：初始目录会预先建立，但目录内文件不会被重复复制进去
    assert not (tmp_path / "用户数据" / "音乐" / "爆星DIY" / "local.flac").exists()

    # 取消浏览对话框（返回 None/""）→ 不改任何配置
    _scroll_to(dlg, qapp, "diy_rows", margin=220.0)
    _click_content(dlg, holo_paint.diy_music_rect(dlg._layout()["diy_rows"], 1).center())
    qapp.processEvents()
    dlg.pick_file = lambda *a: ""
    before_music = list(dlg.cfg.custom_music)
    _click_content(dlg, _hit_rect(dlg, "custom_music_pick", (1, 0)).center())
    qapp.processEvents()
    assert dlg.cfg.custom_music == before_music

    # 新文件进入目录后重新展开下拉可立即看到
    _scroll_to(dlg, qapp, "diy_rows", margin=220.0)
    _click_content(dlg, holo_paint.diy_music_rect(dlg._layout()["diy_rows"], 0).center())
    qapp.processEvents()
    assert r"音乐\临界DIY\new_song.ogg" in dlg._custom_music_drop_labels()
    QTest.keyClick(dlg, Qt.Key_Escape)
    qapp.processEvents()

    # 保存配置
    dlg._save()
    qapp.processEvents()
    saved = BgCfg.load(tmp_path / "background.ini")
    assert saved.custom_music == [
        r"音乐\同调\sync.mp3", "", "", r"音乐\临界DIY\new_song.ogg", r"音乐\同调\local.flac",
    ]
    assert win.applied is not None and win.applied.custom_music == saved.custom_music


# ----------------------------------------------------------------------
# 4. 恢复默认：DIY 五档清空，不重置区间开关/区间音乐
# ----------------------------------------------------------------------
def test_restore_defaults_clears_diy_and_keeps_zone_music(qapp, tmp_path):
    cfg = BgCfg()
    cfg.zone_on = [False] * 5
    cfg.zone_music[0] = r"音乐\巡航\cruise.mp3"
    cfg.custom_bpm = [90, 110, 0, 0, 0]
    cfg.custom_music = [r"音乐\巡航\cruise.mp3", r"音乐\同调\sync.mp3", "", "", ""]
    dlg, win = _make_dialog(qapp, tmp_path, cfg)
    # 直接点恢复默认按钮
    QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(80, 821))
    qapp.processEvents()
    assert dlg.cfg.custom_bpm == [0] * 5
    assert dlg.cfg.custom_music == [""] * 5
    assert dlg.cfg.zone_music[0] == r"音乐\巡航\cruise.mp3"
    assert dlg.cfg.zone_on == [False] * 5
    assert win.cfg.custom_bpm == [0] * 5
    # 仍处于解锁态，五档输入/选歌命中仍在
    _scroll_to(dlg, qapp, "diy_rows", margin=220.0)
    assert sum(1 for _r, a, _arg in _hits(dlg) if a == "custom_bpm") == 5
    dlg.close()


# ----------------------------------------------------------------------
# 5. DIY 保存后接入音频层：默认五档全禁用才解锁，心率 >= 阈值取最高阈值一档
# ----------------------------------------------------------------------
def test_diy_saved_config_drives_music_manager(qapp, tmp_path):
    _write_music_files(tmp_path)
    cfg = BgCfg()
    cfg.zone_on = [False] * 5
    cfg.zone_loop = [False] * 5  # DIY 始终循环，不受五档 loop 开关影响
    cfg.custom_bpm = [0, 90, 120, 0, 180]
    cfg.custom_music = [
        "", r"音乐\同调\sync.mp3", r"音乐\过载\雨爱DJ.mp3", "", r"音乐\爆星\star.mp3",
    ]
    dlg, win = _make_dialog(qapp, tmp_path, cfg)
    dlg._save()
    qapp.processEvents()
    saved = win.applied
    assert saved is not None
    assert saved.custom_bpm == [0, 90, 120, 0, 180]
    assert saved.custom_music == cfg.custom_music

    class FakePlayer:
        def __init__(self):
            self.current_path = None
            self.actions = []

        def play(self, path, loop=True):
            self.current_path = str(path)
            self.actions.append(("play", Path(path).name, loop))
            return True

        def pause(self):
            self.actions.append(("pause",))

        def resume(self):
            self.actions.append(("resume",))

        def stop(self):
            self.actions.append(("stop",))

        def close(self):
            self.actions.append(("close",))

    player = FakePlayer()
    mgr = ZoneMusicManager(lambda: saved, root=tmp_path, player=player)
    # 选择逻辑直接核对
    assert mgr.select(saved, 89) is None
    c90 = mgr.select(saved, 90)
    assert c90 is not None and c90[0] == 1 and c90[1].name == "sync.mp3" and c90[2] is True
    c120 = mgr.select(saved, 130)
    assert c120 is not None and c120[0] == 2 and c120[1].name == "雨爱DJ.mp3" and c120[2] is True
    c180 = mgr.select(saved, 200)
    assert c180 is not None and c180[0] == 4 and c180[1].name == "star.mp3" and c180[2] is True
    # 无阈值被满足 → 不播放
    assert mgr.select(saved, 50) is None
    # 完整 sync 流程：达到阈值播放，低于全部阈值停止，跨阈值切换
    mgr.sync(95, True, immediate=True)
    assert player.actions[-1] == ("play", "sync.mp3", True)
    mgr.sync(135, True, immediate=True)
    assert player.actions[-1] == ("play", "雨爱DJ.mp3", True)
    mgr.sync(200, True, immediate=True)
    assert player.actions[-1] == ("play", "star.mp3", True)
    mgr.sync(70, True, immediate=True)
    assert player.actions[-1] == ("stop",)

    # 只要默认五档仍有一档开启，DIY 立即不生效（即使心率命中 DIY 阈值）
    cfg_zone = saved.clone()
    cfg_zone.zone_on = [True, False, False, False, False]
    mgr2 = ZoneMusicManager(lambda: cfg_zone, root=tmp_path, player=FakePlayer())
    assert zone_index(95) == 1  # 同调档位被禁用
    assert mgr2.select(cfg_zone, 95) is None
    dlg.close()