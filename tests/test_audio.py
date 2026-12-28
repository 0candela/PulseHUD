"""音频层测试：音乐路径解析、五档 / DIY 选择逻辑、切歌与暂停（用假播放器，不依赖 winmm）。"""

from heartwidget.audio.zone_music import ZoneMusicManager, resolve_music_file
from heartwidget.compute.zones import music_zone_index, zone_index
from heartwidget.config.settings import BgCfg


class FakePlayer:
    def __init__(self):
        self.played = []
        self.actions = []
        self.current_path = None

    def play(self, path, loop=True):
        self.played.append((str(path), loop))
        self.actions.append(("play", str(path), loop))
        self.current_path = str(path)
        return True

    def pause(self):
        self.actions.append(("pause",))

    def resume(self):
        self.actions.append(("resume",))

    def stop(self):
        self.actions.append(("stop",))

    def close(self):
        self.actions.append(("close",))
        self.current_path = None


def _make_music_tree(tmp_path):
    root = tmp_path
    for folder, name in (("巡航", "cruise.mp3"), ("同调", "sync.mp3"), ("过载", "雨爱DJ.mp3"), ("临界", "edge.mp2"), ("爆星", "star.mp3")):
        d = root / "用户数据" / "音乐" / folder
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_bytes(b"fake")
    return root


def test_resolve_music_file_variants(tmp_path):
    root = _make_music_tree(tmp_path)
    assert resolve_music_file("音乐\\过载\\雨爱DJ.mp3", root=root).name == "雨爱DJ.mp3"
    assert resolve_music_file("音乐/临界/edge.mp2", root=root).name == "edge.mp2"
    assert resolve_music_file("雨爱DJ.mp3", zone_name="过载", root=root).name == "雨爱DJ.mp3"
    assert resolve_music_file("missing.mp3", root=root) is None
    assert resolve_music_file("", root=root) is None


def test_five_zone_mode_selects_current_zone_and_respects_switch(tmp_path):
    root = _make_music_tree(tmp_path)
    cfg = BgCfg()
    cfg.zone_music = ["", "", "音乐\\过载\\雨爱DJ.mp3", "音乐\\临界\\edge.mp2", "音乐\\爆星\\star.mp3"]
    mgr = ZoneMusicManager(lambda: cfg, root=root, player=FakePlayer())
    sel = mgr.select(cfg, 120)
    assert sel is not None and sel[0] == 2 and sel[1].name == "雨爱DJ.mp3" and sel[2] is True
    cfg.zone_on[2] = False
    assert mgr.select(cfg, 120) is None
    assert mgr.select(cfg, 175)[0] == 4
    assert mgr.select(cfg, 0) is None


def test_zone_loop_flag_propagates(tmp_path):
    root = _make_music_tree(tmp_path)
    cfg = BgCfg()
    cfg.zone_music[0] = "音乐\\巡航\\cruise.mp3"
    cfg.zone_loop[0] = False
    mgr = ZoneMusicManager(lambda: cfg, root=root, player=FakePlayer())
    assert mgr.select(cfg, 50)[2] is False


def test_diy_mode_only_unlocks_when_all_zones_off(tmp_path):
    root = _make_music_tree(tmp_path)
    cfg = BgCfg()
    cfg.zone_music = ["", "音乐\\同调\\sync.mp3", "音乐\\过载\\雨爱DJ.mp3", "", ""]
    cfg.custom_bpm = [90, 110, 0, 0, 0]
    cfg.custom_music = ["音乐\\巡航\\cruise.mp3", "音乐\\同调\\sync.mp3", "", "", ""]
    mgr = ZoneMusicManager(lambda: cfg, root=root, player=FakePlayer())
    # 还有档位启用 → DIY 不生效，按五档走
    assert mgr.select(cfg, 95)[0] == 1
    cfg.zone_on = [False] * 5
    assert mgr.select(cfg, 95)[0] == 0
    sel = mgr.select(cfg, 130)          # ≥ 110 优先最高满足档
    assert sel[0] == 1 and sel[1].name == "sync.mp3"
    assert mgr.select(cfg, 60) is None   # 未达任何阈值


def test_sync_plays_once_and_switches_on_zone_change(tmp_path):
    root = _make_music_tree(tmp_path)
    cfg = BgCfg()
    cfg.zone_music = ["", "", "音乐\\过载\\雨爱DJ.mp3", "音乐\\临界\\edge.mp2", ""]
    player = FakePlayer()
    mgr = ZoneMusicManager(lambda: cfg, root=root, player=player)
    mgr.sync(120, connected=True, immediate=True)
    mgr.sync(125, connected=True, immediate=True)
    assert len(player.played) == 1 and player.played[0][0].endswith("雨爱DJ.mp3")
    mgr.sync(150, connected=True, immediate=True)
    assert len(player.played) == 2 and player.played[1][0].endswith("edge.mp2")
    mgr.sync(150, connected=False)
    assert player.actions[-1] == ("stop",)
    mgr.sync(150, connected=False)
    assert player.actions.count(("stop",)) == 1


def test_music_switch_off_stops_and_toggle_pause(tmp_path):
    root = _make_music_tree(tmp_path)
    cfg = BgCfg()
    cfg.zone_music[0] = "音乐\\巡航\\cruise.mp3"
    player = FakePlayer()
    mgr = ZoneMusicManager(lambda: cfg, root=root, player=player)
    mgr.sync(50, connected=True, immediate=True)
    assert mgr.toggle_pause() is True
    assert ("pause",) in player.actions
    assert mgr.toggle_pause() is False
    assert player.actions[-1] == ("resume",)
    cfg.music = False
    mgr.sync(50, connected=True)
    assert player.actions[-1] == ("stop",)


def test_disconnected_stop_clears_track_and_hotkey_cannot_restart(tmp_path):
    root = _make_music_tree(tmp_path)
    cfg = BgCfg()
    cfg.zone_music[2] = "音乐\\过载\\雨爱DJ.mp3"
    player = FakePlayer()  # 故意保留 current_path 不清理，验证管理器自身不会误报正在播放
    mgr = ZoneMusicManager(lambda: cfg, root=root, player=player)
    mgr.sync(120, connected=True, immediate=True)
    assert mgr.current_path and mgr.current_path.endswith("雨爱DJ.mp3")
    mgr.sync(120, connected=False)
    assert mgr.current_path is None
    plays = len(player.played)
    assert mgr.toggle_pause() is False
    assert len(player.played) == plays
    # 无连接状态下重复 sync 不重新播放
    mgr.sync(120, connected=False)
    assert len(player.played) == plays


def test_mci_stop_closes_alias_and_clears_path():
    from heartwidget.audio.mci import MciPlayer

    p = MciPlayer(alias="hw_test_bgm")
    p._opened = True
    p._path = "demo.mp3"
    sent: list[str] = []
    p._send = lambda cmd: sent.append(cmd) or True  # type: ignore[method-assign]
    p.stop()
    assert sent == ["stop hw_test_bgm", "close hw_test_bgm"]
    assert p.current_path is None
    p.stop()  # 幂等：已关闭后不再发送命令
    assert len(sent) == 2


def test_music_third_zone_threshold_is_120_but_ui_zone_unchanged():
    # 界面五档保持原版 60/100/140/169
    assert zone_index(99) == 1 and zone_index(100) == 2
    # 音乐专用：第三档「过载」120 才触发
    assert [music_zone_index(v) for v in (59, 60, 99, 100, 119, 120, 139, 140, 169)] == [0, 1, 1, 1, 1, 2, 2, 3, 4]


def test_music_third_zone_does_not_trigger_at_100_via_select(tmp_path):
    root = _make_music_tree(tmp_path)
    cfg = BgCfg()
    cfg.zone_music = ["", "音乐\\同调\\sync.mp3", "音乐\\过载\\雨爱DJ.mp3", "音乐\\临界\\edge.mp2", ""]
    mgr = ZoneMusicManager(lambda: cfg, root=root, player=FakePlayer())
    assert mgr.select(cfg, 99)[0] == 1 and mgr.select(cfg, 99)[1].name == "sync.mp3"
    assert mgr.select(cfg, 100)[0] == 1 and mgr.select(cfg, 100)[1].name == "sync.mp3"
    assert mgr.select(cfg, 119)[0] == 1
    assert mgr.select(cfg, 120)[0] == 2 and mgr.select(cfg, 120)[1].name == "雨爱DJ.mp3"
    assert mgr.select(cfg, 139)[0] == 2
    assert mgr.select(cfg, 140)[0] == 3


def test_music_switch_requires_3s_stable_target(tmp_path):
    root = _make_music_tree(tmp_path)
    cfg = BgCfg()
    cfg.zone_music = ["", "", "音乐\\过载\\雨爱DJ.mp3", "音乐\\临界\\edge.mp2", "音乐\\爆星\\star.mp3"]
    now = [100.0]
    player = FakePlayer()
    mgr = ZoneMusicManager(lambda: cfg, root=root, player=player, clock=lambda: now[0])
    # 100 BPM 只属于同调档，不再触发第三档「过载」音乐
    mgr.sync(100, True)
    now[0] += 5.0
    mgr.sync(100, True)
    assert player.played == []
    # 进入过载档：不足 3 秒不切换
    mgr.sync(120, True)
    now[0] += 2.9
    mgr.sync(125, True)
    assert player.played == []
    # 中途跌回 119（同调无音乐），防抖重新计时
    mgr.sync(119, True)
    now[0] += 0.2
    mgr.sync(120, True)
    now[0] += 2.9
    mgr.sync(130, True)
    assert player.played == []
    now[0] += 0.1
    mgr.sync(130, True)
    assert len(player.played) == 1 and player.played[-1][0].endswith("雨爱DJ.mp3")
    # 跨档到临界：同样需要连续 3 秒
    mgr.sync(145, True)
    assert len(player.played) == 1
    now[0] += 2.9
    mgr.sync(145, True)
    assert len(player.played) == 1
    now[0] += 0.1
    mgr.sync(145, True)
    assert len(player.played) == 2 and player.played[-1][0].endswith("edge.mp2")
    # 同调配置音乐后，跌回 119 需稳定 3 秒才切回同调
    cfg.zone_music[1] = "音乐\\同调\\sync.mp3"
    mgr.sync(119, True)
    assert len(player.played) == 2 and mgr.current_path.endswith("edge.mp2")
    now[0] += 3.0
    mgr.sync(119, True)
    assert len(player.played) == 3 and player.played[-1][0].endswith("sync.mp3")
    # 跌到巡航（无音乐）：稳定 3 秒后停止
    mgr.sync(50, True)
    assert mgr.current_path and mgr.current_path.endswith("sync.mp3")
    now[0] += 3.0
    mgr.sync(50, True)
    assert mgr.current_path is None and player.actions[-1] == ("stop",)
    # 重新进入过载后，断开连接立即停止，不等防抖
    mgr.sync(120, True)
    now[0] += 3.0
    mgr.sync(120, True)
    assert mgr.current_path.endswith("雨爱DJ.mp3")
    mgr.sync(120, False)
    assert mgr.current_path is None and player.actions[-1] == ("stop",)