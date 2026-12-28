"""动态识别（功能 36）：游戏/工作/未操作识别、Steam 库匹配、独立窗口与面板接入测试。"""

from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from heartwidget.features.activity_detect import (
    STATE_GAME,
    STATE_IDLE,
    STATE_OTHER,
    STATE_WORK,
    ActivityDetector,
    ForegroundInfo,
    InputInfo,
    SteamLibrary,
    classify_app,
    identify_game,
)
from heartwidget.features.runtime import MonitorRuntime


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


class FakeProbe:
    def __init__(self) -> None:
        self.fg = ForegroundInfo()
        self.inp = InputInfo()
        self.reads = 0

    def set(self, fg: ForegroundInfo, *, idle: float = 0.0, key_total: int | None = None,
            mouse_total: int | None = None) -> None:
        self.fg = fg
        self.inp = InputInfo(
            idle_seconds=idle,
            cursor_x=0, cursor_y=0,
            key_total=self.inp.key_total if key_total is None else key_total,
            mouse_total=self.inp.mouse_total if mouse_total is None else mouse_total,
            input_tick=0,
        )

    def read(self):
        self.reads += 1
        return self.fg, self.inp


def _root(tmp_path: Path) -> Path:
    (tmp_path / "用户数据").mkdir(parents=True, exist_ok=True)
    return tmp_path


def _midday() -> float:
    return time.mktime((2026, 12, 20, 14, 0, 0, 0, 0, -1))


# ======================================================================
# 游戏识别 / 应用分类 / Steam 库
# ======================================================================
def test_game_identification_rules_and_exclusions(tmp_path):
    cases = [
        (ForegroundInfo(exe="eldenring.exe", exe_path=r"D:\Games\ELDEN RING\Game\eldenring.exe",
                        title="ELDEN RING"), "艾尔登法环"),
        (ForegroundInfo(exe="nightreign.exe", exe_path=r"D:\Games\Nightreign\nightreign.exe",
                        title="ELDEN RING NIGHTREIGN"), "艾尔登法环 黑夜君临"),
        (ForegroundInfo(exe="client-win64-shipping.exe",
                        exe_path=r"D:\Games\Wuthering Waves\Wuthering Waves Game\Client-Win64-Shipping.exe",
                        title="鸣潮"), "鸣潮"),
        (ForegroundInfo(exe="punishing-windows.exe", title="Punishing: Gray Raven"), "战双帕弥什"),
        (ForegroundInfo(exe="calabiyau.exe", title="卡拉彼丘"), "卡拉彼丘"),
        (ForegroundInfo(exe="crossfire.exe", title="穿越火线"), "穿越火线"),
        (ForegroundInfo(exe="java.exe", title="WitchSpring R"), "魔女之泉 R"),
        (ForegroundInfo(exe="ffxiv_dx11.exe", title="Final Fantasy XIV"), "最终幻想14"),
        (ForegroundInfo(exe="phantombladezero-win64-shipping.exe", title="影之刃零"), "影之刃零"),
        (ForegroundInfo(exe="unknown.exe", exe_path=r"E:\Games\Phantom Blade Zero\game.exe",
                        title="x"), "影之刃零"),
    ]
    lib = SteamLibrary([])
    for fg, expected in cases:
        assert identify_game(fg, lib) == expected, fg
    # 浏览器标题里出现游戏名（查攻略/看视频）不能误判为在玩游戏
    assert identify_game(ForegroundInfo(exe="chrome.exe", title="艾尔登法环 wiki - Chrome"), lib) == ""
    assert identify_game(ForegroundInfo(exe="code.exe", title="eldenring.py - VS Code"), lib) == ""
    # 通用 UE 进程但目录/标题不是已知游戏时不能乱认
    assert identify_game(ForegroundInfo(exe="client-win64-shipping.exe", exe_path=r"D:\OtherGame\bin\x.exe",
                                         title="Some Game"), lib) == ""
    # 普通游戏平台启动器不算正在玩游戏
    assert identify_game(ForegroundInfo(exe="steam.exe", title="Steam"), lib) == ""


def test_steam_library_manifest_matching(tmp_path):
    root = tmp_path / "Steam"
    (root / "steamapps").mkdir(parents=True)
    (root / "steamapps" / "libraryfolders.vdf").write_text(
        '"libraryfolders"\n{\n  "0" { "path" "C:\\\\Steam" }\n}\n', encoding="utf-8")
    (root / "steamapps" / "appmanifest_999001.acf").write_text(
        '"AppState"\n{\n  "appid" "999001"\n  "name" "星海测试游戏"\n  "installdir" "StarSea Test"\n}\n',
        encoding="utf-8")
    lib = SteamLibrary([root])
    assert lib.match(r"C:\Steam\steamapps\common\StarSea Test\StarSea.exe") == "星海测试游戏"
    assert lib.match(r"C:\Steam\steamapps\common\OtherFolder\Other.exe") == ""
    assert lib.match(r"C:\Program Files\App\app.exe") == ""
    fg = ForegroundInfo(exe="starsea.exe", exe_path=r"C:\Steam\steamapps\common\StarSea Test\StarSea.exe",
                        title="Star Sea")
    assert identify_game(fg, lib) == "星海测试游戏"
    # 目录不在 Steam 库时不会报错
    assert identify_game(ForegroundInfo(exe="x.exe", exe_path=""), SteamLibrary([tmp_path / "missing"])) == ""


def test_app_classification():
    assert classify_app("code.exe", "main.py - VS Code") == ("开发编程", "编写代码", "VS Code")
    assert classify_app("chrome.exe", "百度一下") == ("网页浏览", "浏览网页", "Chrome")
    assert classify_app("explorer.exe", "下载") == ("系统操作", "文件管理", "文件资源管理器")
    assert classify_app("steam.exe", "Steam")[0] == "游戏平台"
    assert classify_app("unknown_tool.exe", "标题")[0] == "其他"
    assert classify_app("", "桌面")[0] == "其他"
    # 豆包 / 企业微信 / 腾讯会议 / 剪映等常见办公与创作应用归入工作分类，不再落到「其他活动」
    assert classify_app("doubao.exe", "豆包") == ("沟通协作", "智能助手", "豆包")
    assert classify_app("wxwork.exe", "企业微信")[0] == "沟通协作"
    assert classify_app("wemeetapp.exe", "腾讯会议")[0] == "沟通协作"
    assert classify_app("jianyingpro.exe", "剪映专业版")[0] == "设计创作"


# ======================================================================
# 识别核心
# ======================================================================
def test_detector_game_work_idle_other_and_history():
    probe = FakeProbe()
    det = ActivityDetector(probe, library=SteamLibrary([]))
    t0 = _midday()

    probe.set(ForegroundInfo(exe="code.exe", exe_path=r"C:\VS\Code.exe", title="main.py - VS Code"),
              idle=1.0, key_total=5, mouse_total=2)
    s1 = det.poll(now=t0, idle_threshold=60, force=True)
    assert s1.available and s1.state == STATE_WORK
    assert s1.state_label == "工作中"
    assert s1.activity_label == "编写代码" and s1.app_name == "VS Code"
    assert s1.detail == "编写代码 · VS Code"
    assert s1.summary_text() == "工作中 · 编写代码"
    assert s1.key_recent == 0 and s1.key_total == 5
    assert s1.totals[STATE_WORK] == 0.0

    probe.set(ForegroundInfo(exe="code.exe", exe_path=r"C:\VS\Code.exe", title="main.py - VS Code"),
              idle=0.4, key_total=15, mouse_total=9)
    s2 = det.poll(now=t0 + 1.0, idle_threshold=60, force=True)
    assert s2.state == STATE_WORK and s2.key_recent == 10 and s2.mouse_recent == 7
    assert s2.session_seconds == 1.0
    assert s2.totals[STATE_WORK] == 1.0

    # 切到游戏：识别出游戏名，历史里留下上一段工作记录
    probe.set(ForegroundInfo(exe="eldenring.exe", exe_path=r"D:\Games\ELDEN RING\eldenring.exe",
                             title="ELDEN RING"), idle=0.2, key_total=20, mouse_total=12)
    s3 = det.poll(now=t0 + 3.0, idle_threshold=60, force=True)
    assert s3.state == STATE_GAME and s3.game_name == "艾尔登法环"
    assert s3.state_label == "正在游戏"
    assert s3.summary_text() == "正在玩《艾尔登法环》"
    assert s3.detail == "正在玩《艾尔登法环》"
    assert s3.history and s3.history[0]["state"] == STATE_WORK
    assert s3.history[0]["detail"] == "编写代码 · VS Code"
    assert s3.history[0]["seconds"] >= 1.0

    # 无操作超过阈值 → 未操作
    probe.set(ForegroundInfo(exe="eldenring.exe", title="ELDEN RING"), idle=12.0,
              key_total=20, mouse_total=12)
    s4 = det.poll(now=t0 + 5.0, idle_threshold=10, force=True)
    assert s4.state == STATE_IDLE and s4.state_label == "未操作"
    assert s4.idle_seconds == 12.0
    assert s4.summary_text().startswith("未操作")
    assert s4.history[0]["state"] == STATE_GAME

    # 浏览器是工作/使用电脑，文件管理器是其他活动
    probe.set(ForegroundInfo(exe="chrome.exe", title="文档 - Chrome"), idle=0.5,
              key_total=25, mouse_total=14)
    s5 = det.poll(now=t0 + 6.0, idle_threshold=10, force=True)
    assert s5.state == STATE_WORK and s5.activity_label == "浏览网页"
    assert s5.summary_text() == "工作中 · 浏览网页"

    probe.set(ForegroundInfo(exe="explorer.exe", title="下载"), idle=0.5, key_total=26, mouse_total=14)
    s6 = det.poll(now=t0 + 7.0, idle_threshold=10, force=True)
    assert s6.state == STATE_OTHER and s6.activity_label == "文件管理"
    assert s6.summary_text().startswith("其他活动 · 文件管理")

    # 暂停（功能关闭）
    paused = det.poll(now=t0 + 8.0, paused=True, force=True)
    assert paused.paused and paused.summary_text() == "已关闭"
    assert paused.state_label == "已关闭"
    assert det.current() is None

    # 清空历史与累计
    det.clear_history()
    s7 = det.poll(now=t0 + 9.0, idle_threshold=10, paused=True, force=True)
    assert s7.history == () and s7.totals[STATE_WORK] == 0.0

    # 节流：非 force 的紧邻 poll 不重复读探针
    probe.set(ForegroundInfo(exe="code.exe", title="a.py"), idle=0.1, key_total=30, mouse_total=15)
    det.poll(now=t0 + 20.0, idle_threshold=60, force=True)
    reads = probe.reads
    det.poll(now=t0 + 20.1, idle_threshold=60, min_interval=0.3, force=False)
    assert probe.reads == reads
    det.poll(now=t0 + 20.5, idle_threshold=60, min_interval=0.3, force=False)
    assert probe.reads == reads + 1


# ======================================================================
# 本体前台忽略 / 键盘快速敲击计数
# ======================================================================
def test_self_foreground_is_ignored_and_never_recorded_as_activity():
    """点击PulseHUD/动态识别窗（前台变成本体进程）不能把当前活动刷成“其他活动·PulseHUD”，
    也不能把本体写进最近活动记录；真实活动（游戏/办公）保持不变并继续累计时长。"""
    from heartwidget.features.activity_detect import is_own_foreground

    probe = FakeProbe()
    det = ActivityDetector(probe, library=SteamLibrary([]))
    t0 = _midday()

    # 程序刚启动、前台就是本体：等待采样，不创建“PulseHUD”记录
    probe.set(ForegroundInfo(exe="pulsehud.exe", title="PulseHUD", pid=os.getpid()),
              idle=0.1, key_total=1, mouse_total=1)
    s0 = det.poll(now=t0, idle_threshold=60, force=True)
    assert s0.available is False and s0.history == () and det.current() is None
    assert "PulseHUD" in s0.detail

    # 真正在玩《鸣潮》
    game_fg = ForegroundInfo(
        exe="client-win64-shipping.exe",
        exe_path=r"D:\Games\Wuthering Waves\Wuthering Waves Game\Client-Win64-Shipping.exe",
        title="鸣潮", pid=4321,
    )
    assert not is_own_foreground(game_fg)
    assert is_own_foreground(ForegroundInfo(exe="pulsehud.exe", pid=0))
    assert is_own_foreground(ForegroundInfo(exe="python.exe", pid=os.getpid()))
    probe.set(game_fg, idle=0.1, key_total=20, mouse_total=8)
    s1 = det.poll(now=t0 + 1.0, idle_threshold=60, force=True)
    assert s1.state == STATE_GAME and s1.game_name == "鸣潮"
    assert s1.session_seconds == 0.0

    # 点了一下悬浮窗/动态识别窗口：前台变成自己进程 → 仍是「正在游戏《鸣潮》」，时长继续走
    probe.set(ForegroundInfo(exe="pulsehud.exe", exe_path=r"D:\x\程序\PulseHUD.exe",
                             title="动态识别", pid=os.getpid()), idle=0.2, key_total=25, mouse_total=10)
    s2 = det.poll(now=t0 + 3.0, idle_threshold=60, force=True)
    assert s2.state == STATE_GAME and s2.game_name == "鸣潮"
    assert s2.summary_text() == "正在玩《鸣潮》" and s2.detail == "正在玩《鸣潮》"
    assert s2.exe == game_fg.exe and s2.title == "鸣潮"          # 展示的是上一次真实前台
    assert s2.session_seconds == pytest.approx(2.0, abs=0.05)
    assert s2.history == ()                                       # 没有产生任何本体记录
    assert "PulseHUD" not in s2.detail + s2.app_name + s2.exe

    # 继续盯着面板看 2 秒：还是同一段游戏，不是新开一段“其他活动”
    probe.set(ForegroundInfo(exe="python.exe", title="PulseHUD", pid=os.getpid()),
              idle=0.3, key_total=26, mouse_total=11)
    s3 = det.poll(now=t0 + 5.0, idle_threshold=60, force=True)
    assert s3.state == STATE_GAME and s3.session_seconds == pytest.approx(4.0, abs=0.05)
    assert s3.history == ()

    # 切到豆包 → 工作中（智能助手），上一段游戏（截止到上一次采样的 4 秒）才进历史
    probe.set(ForegroundInfo(exe="doubao.exe", title="豆包", pid=5555), idle=0.1,
              key_total=40, mouse_total=12)
    s4 = det.poll(now=t0 + 6.0, idle_threshold=60, force=True)
    assert s4.state == STATE_WORK and s4.state_label == "工作中"
    assert s4.app_name == "豆包" and s4.detail == "智能助手 · 豆包"
    assert s4.summary_text() == "工作中 · 智能助手"
    assert len(s4.history) == 1 and s4.history[0]["state"] == STATE_GAME
    assert s4.history[0]["seconds"] == pytest.approx(4.0, abs=0.05)
    assert "PulseHUD" not in str(s4.history[0])

    # 再点一下本体窗口 → 仍是「工作中 · 智能助手 · 豆包」
    probe.set(ForegroundInfo(exe="pulsehud.exe", title="监测面板", pid=os.getpid()),
              idle=0.1, key_total=41, mouse_total=13)
    s5 = det.poll(now=t0 + 8.0, idle_threshold=60, force=True)
    assert s5.state == STATE_WORK and s5.app_name == "豆包" and s5.detail == "智能助手 · 豆包"
    assert s5.session_seconds == pytest.approx(2.0, abs=0.05)
    assert len(s5.history) == 1

    # 所有历史记录里都不会出现PulseHUD本体
    for ent in det._history:
        blob = str(ent.get("app_name", "")) + str(ent.get("exe", "")) + str(ent.get("detail", ""))
        assert "PulseHUD" not in blob and "pulsehud" not in blob


@pytest.mark.skipif(os.name != "nt", reason="WindowsActivityProbe 仅在 Windows 可用")
def test_windows_probe_counts_quick_key_taps_via_low_bit_and_ignores_key_repeat():
    """GetAsyncKeyState 最低位 0x0001 = 上次调用后按下过：600ms 采样间隔内快速敲一下就松开
    的按键也必须计入键盘输入；按住不放（自动重复）只算一次；快速鼠标点击同理。"""
    from heartwidget.features import activity_detect as ad

    probe = ad.WindowsActivityProbe()
    states: dict[int, int] = {}

    class FakeUser32:
        def GetLastInputInfo(self, ref):
            return 0

        def GetCursorPos(self, ref):
            return 0

        def GetAsyncKeyState(self, vk):
            return states.get(int(vk), 0)

    probe._user32 = FakeUser32()
    probe._down_keys.clear()
    probe._down_mouse.clear()
    base = probe._input()
    assert base.key_total == 0 and base.mouse_total == 0

    # 两次采样之间快速按下又松开：最高位=0，只剩最低位=1（旧实现只看 0x8000 会记成 0 次）
    states[0x41] = 0x0001          # 'A'
    a = probe._input()
    assert a.key_total == 1 and a.mouse_total == 0

    # 最低位被这次读取消费；没有新按键就不再增长
    states[0x41] = 0x0000
    b = probe._input()
    assert b.key_total == 1

    # 按住不放（即使自动重复再次置位最低位）只算 1 次
    states[0x42] = 0x8001          # 'B'
    c = probe._input()
    assert c.key_total == 2
    states[0x42] = 0x8001
    d = probe._input()
    assert d.key_total == 2
    states[0x42] = 0x0000
    probe._input()

    # 鼠标左键快速点击（采样间隙内完成）按最低位计数
    states[0x01] = 0x0001
    e = probe._input()
    assert e.mouse_total == 1 and e.key_total == 2
    states[0x01] = 0x0000
    probe._input()
    # 再按一次同样能计入（低位每次读取后复位）
    states[0x41] = 0x0001
    f = probe._input()
    assert f.key_total == 3 and f.mouse_total == 1


# ======================================================================
# 运行时与监测面板接入
# ======================================================================
def test_runtime_snapshot_row_value_and_toggle(tmp_path):
    probe = FakeProbe()
    clock = [_midday()]
    rt = MonitorRuntime(root=_root(tmp_path / "rt"), activity_probe=probe,
                        activity_library=SteamLibrary([]), clock=lambda: clock[0])
    try:
        # 动态识别默认关闭，手动开启后再采样
        assert rt.features.enabled(36) is False
        rt.features.set_enabled(36, True)
        probe.set(ForegroundInfo(exe="eldenring.exe", exe_path=r"D:\Games\ELDEN RING\eldenring.exe",
                                 title="ELDEN RING"), idle=0.1, key_total=10, mouse_total=3)
        snap = rt.snapshot()
        assert snap.values[36] == "正在玩《艾尔登法环》"
        assert rt.features.enabled(36) is True
        # 默认参数
        assert rt.features.param(36, "idle_s") == 60
        assert rt.features.param(36, "sample_ms") == 400

        # 关闭功能 → 面板行显示已关闭，状态快照 paused
        clock[0] += 1.0
        rt.set_activity_enabled(False)
        assert rt.features.enabled(36) is False
        snap = rt.snapshot()
        assert snap.values[36] == "已关闭"
        assert rt.activity_snapshot().paused is True

        # 重新启用，阈值可调且会钳制
        clock[0] += 1.0
        rt.set_activity_enabled(True)
        rt.set_activity_idle_threshold(45)
        assert rt.features.param(36, "idle_s") == 45
        rt.set_activity_idle_threshold(5)
        assert rt.features.param(36, "idle_s") == 10
        rt.set_activity_idle_threshold(9999)
        assert rt.features.param(36, "idle_s") == 600
        rt.set_activity_idle_threshold(45)

        # 工作 / 空闲
        probe.set(ForegroundInfo(exe="code.exe", title="main.py - VS Code"), idle=0.2,
                  key_total=20, mouse_total=6)
        clock[0] += 1.0
        assert rt.snapshot().values[36] == "工作中 · 编写代码"
        probe.set(ForegroundInfo(exe="code.exe", title="main.py - VS Code"), idle=60.0,
                  key_total=20, mouse_total=6)
        clock[0] += 2.0
        assert rt.snapshot().values[36].startswith("未操作")

        # 清空历史
        rt.clear_activity_history()
        assert rt.activity_snapshot().history == ()
    finally:
        rt.close()


def test_activity_dialog_controls_and_layout(qapp, tmp_path):
    from heartwidget.ui.dialogs import activity_detect_dialog as ad

    assert ad.MW == 620 and ad.MH == 826
    for i in range(4):
        mr = ad.metric_rect(i)
        assert mr.right() <= ad.MW - 20 and mr.bottom() < ad.timeline_rect().y()
    assert ad.timeline_rect().bottom() < 550
    assert ad.enable_rect().right() < ad.idle_minus_rect().left()
    assert ad.idle_plus_rect().right() < ad.clear_rect().left()
    assert ad.clear_rect().right() < ad.close_rect().left()
    assert ad.close_rect().bottom() <= ad.MH

    probe = FakeProbe()
    clock = [_midday()]
    rt = MonitorRuntime(root=_root(tmp_path / "ui"), activity_probe=probe,
                        activity_library=SteamLibrary([]), clock=lambda: clock[0])
    try:
        rt.set_activity_enabled(True)
        probe.set(ForegroundInfo(exe="eldenring.exe", exe_path=r"D:\Games\ELDEN RING\eldenring.exe",
                                 title="ELDEN RING"), idle=0.1, key_total=12, mouse_total=4)
        rt.poll_activity(now=clock[0], force=True)
        dlg = ad.ActivityDetectDialog(None, runtime=rt, store=rt.features)
        dlg.show()
        qapp.processEvents()
        assert dlg._enabled is True
        assert dlg._snap.state == STATE_GAME and dlg._snap.game_name == "艾尔登法环"
        assert not dlg.grab().isNull()
        assert "艾尔登法环" in dlg._snap.summary_text()

        # 通过窗口按钮关闭识别
        QTest.mouseClick(dlg, Qt.LeftButton, pos=ad.enable_rect().center().toPoint())
        qapp.processEvents()
        assert rt.features.enabled(36) is False
        assert dlg._snap.paused is True
        assert rt.snapshot().values[36] == "已关闭"
        # 再打开
        QTest.mouseClick(dlg, Qt.LeftButton, pos=ad.enable_rect().center().toPoint())
        qapp.processEvents()
        assert rt.features.enabled(36) is True
        assert dlg._snap.paused is False

        # 阈值 + / −
        assert rt.features.param(36, "idle_s") == 60
        QTest.mouseClick(dlg, Qt.LeftButton, pos=ad.idle_plus_rect().center().toPoint())
        qapp.processEvents()
        assert rt.features.param(36, "idle_s") == 70
        QTest.mouseClick(dlg, Qt.LeftButton, pos=ad.idle_minus_rect().center().toPoint())
        qapp.processEvents()
        assert rt.features.param(36, "idle_s") == 60

        # 切换到工作 → 记录历史 → 清空记录
        probe.set(ForegroundInfo(exe="code.exe", title="main.py - VS Code"), idle=0.2,
                  key_total=22, mouse_total=8)
        clock[0] += 2.0
        rt.poll_activity(now=clock[0], force=True)
        assert rt.activity_snapshot().history
        QTest.mouseClick(dlg, Qt.LeftButton, pos=ad.clear_rect().center().toPoint())
        qapp.processEvents()
        assert rt.activity_snapshot().history == ()
        assert rt.activity_snapshot().totals[STATE_WORK] == 0.0

        # 关闭按钮
        QTest.mouseClick(dlg, Qt.LeftButton, pos=ad.close_rect().center().toPoint())
        qapp.processEvents()
        assert not dlg.isVisible()
    finally:
        rt.close()


def test_spark_window_row_and_feature_settings_open_activity_window(qapp, tmp_path):
    from heartwidget.features.catalog import FEATURES_BY_ID, LISTED_FEATURES, SIMPLE_FEATURES
    from heartwidget.ui.dialogs.activity_detect_dialog import ActivityDetectDialog
    from heartwidget.ui.spark_window import SparkWindow

    assert LISTED_FEATURES[-1].fid == 38
    probe = FakeProbe()
    clock = [_midday()]
    rt = MonitorRuntime(root=_root(tmp_path / "spark"), activity_probe=probe,
                        activity_library=SteamLibrary([]), clock=lambda: clock[0])
    sp = None
    try:
        rt.set_activity_enabled(True)
        probe.set(ForegroundInfo(exe="client-win64-shipping.exe",
                                 exe_path=r"D:\Games\Wuthering Waves\Wuthering Waves Game\Client-Win64-Shipping.exe",
                                 title="鸣潮"), idle=0.1, key_total=30, mouse_total=11)
        rt.poll_activity(now=clock[0], force=True)
        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples)
        sp.show()
        qapp.processEvents()
        assert len(sp._runtime.snapshot().values) == 38
        assert sp._value_for(36) == "正在玩《鸣潮》"
        # 滚到底部，点击「动态识别」卡片（整块可点）→ 打开独立窗口
        # 按 SIMPLE_FEATURES 定位动态识别卡片
        idx36 = next(i for i, f in enumerate(SIMPLE_FEATURES) if f.fid == 36)
        sp._scroll_y = sp._max_scroll()
        sp.update()
        qapp.processEvents()
        tile = sp._tile_rect(idx36)
        assert tile.top() >= 50 and tile.bottom() <= sp.height()
        assert sp._tile_at(tile.center()) == idx36
        QTest.mouseClick(sp, Qt.LeftButton, pos=tile.center().toPoint())
        qapp.processEvents()
        dlg = sp._activity_dialog
        assert isinstance(dlg, ActivityDetectDialog) and dlg.isVisible()
        assert dlg._snap.game_name == "鸣潮"
        # 再次点击复用同一独立窗口
        sp._open_feature(36)
        assert sp._activity_dialog is dlg
        # 关闭监测面板会顺带关闭独立窗口
        sp.close()
        qapp.processEvents()
        assert not dlg.isVisible()
        sp = None

        # 功能设置窗里的快捷按钮也能打开独立窗口，并有说明按钮文案
        from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog, _ACTION_RECT
        spec = FEATURES_BY_ID[36]
        fdlg = FeatureSettingsDialog(None, spec, rt.features, runtime=rt)
        fdlg.show()
        qapp.processEvents()
        assert fdlg._action_label() == "打开动态识别窗"
        QTest.mouseClick(fdlg, Qt.LeftButton, pos=_ACTION_RECT.center().toPoint())
        qapp.processEvents()
        assert fdlg._activity_window is not None and fdlg._activity_window.isVisible()
        fdlg.close()
        qapp.processEvents()
    finally:
        if sp is not None:
            try:
                sp.close()
            except Exception:
                pass
        rt.close()


# ======================================================================
# 按天时间线：开始/结束识别时间、无数据未采样缺口、每日更新时间、持久化
# ======================================================================
def _ts(y, m, d, hh, mm, ss=0) -> float:
    return time.mktime((y, m, d, hh, mm, ss, 0, 0, -1))


def test_activity_daily_unit_start_end_and_unsampled_gap(tmp_path):
    from heartwidget.features.activity_detect import STATE_EMPTY

    probe = FakeProbe()
    probe.set(ForegroundInfo(exe="code.exe", exe_path=r"C:\VS\Code.exe", title="main.py - VS Code"),
              idle=0.2, key_total=5, mouse_total=2)
    det = ActivityDetector(probe, library=SteamLibrary([]),
                           timeline_path=tmp_path / "activity_timeline.json")
    t0 = _ts(2026, 12, 20, 14, 0, 0)

    s1 = det.poll(now=t0, force=True)
    assert s1.day_key == "2026-12-20"
    assert s1.day_started_at == t0 and s1.day_ended_at == t0
    assert len(s1.day_segments) == 1 and s1.day_segments[0]["current"] is True
    assert s1.day_segments[0]["state"] == STATE_WORK

    s2 = det.poll(now=t0 + 5, force=True)
    assert s2.day_started_at == t0 and s2.day_ended_at == t0 + 5
    assert s2.day_segments[0]["end"] == t0 + 5
    assert s2.day_segments[0]["seconds"] == pytest.approx(5.0)

    # 关闭识别：最后一段截在最后一次采样，结束本次识别时间停在关闭时刻
    s3 = det.poll(now=t0 + 10, paused=True, force=True)
    assert s3.paused is True
    assert s3.day_started_at == t0
    assert s3.day_ended_at == t0 + 10
    assert s3.day_segments[-1]["end"] == t0 + 5
    assert not any(seg.get("current") for seg in s3.day_segments)

    # 关闭期间不再采样，结束时间保持不变
    s4 = det.poll(now=t0 + 20, paused=True, force=True)
    assert s4.day_ended_at == t0 + 10

    # 重新启用：关闭的 20 秒补成「无数据未采样」，时间线保持连续
    s5 = det.poll(now=t0 + 30, force=True)
    states = [seg["state"] for seg in s5.day_segments]
    assert states == [STATE_WORK, STATE_EMPTY, STATE_WORK]
    gap = s5.day_segments[1]
    assert gap["state_label"] == "无数据未采样"
    assert gap["start"] == t0 + 10 and gap["end"] == t0 + 30
    assert gap["seconds"] == pytest.approx(20.0)
    assert s5.day_started_at == t0 and s5.day_ended_at == t0 + 30
    assert s5.day_segments[-1]["current"] is True
    assert s5.day_segments[-1]["start"] == t0 + 30

    # 写入本地用户时间线文件
    assert (tmp_path / "activity_timeline.json").exists()


def test_activity_daily_rollover_default_midnight_and_configurable():
    from heartwidget.features.activity_detect import (
        ROLLOVER_CHOICES,
        normalize_rollover_value,
        rollover_label,
        rollover_minutes,
    )

    assert ROLLOVER_CHOICES[0] == "24:00" and ROLLOVER_CHOICES[-1] == "06:00"
    assert rollover_minutes("24:00") == 0
    assert rollover_minutes("00:00") == 0
    assert rollover_minutes("03:30") == 210
    assert rollover_label(0) == "24:00"
    assert rollover_label(180) == "03:00"
    assert rollover_label(360) == "06:00"
    assert normalize_rollover_value("00:00") == "24:00"
    assert normalize_rollover_value("03:00") == "03:00"
    assert normalize_rollover_value("03:15") == "03:30"

    probe = FakeProbe()
    probe.set(ForegroundInfo(exe="eldenring.exe", exe_path=r"D:\Games\ELDEN RING\eldenring.exe",
                             title="ELDEN RING"), idle=0.2, key_total=5, mouse_total=2)
    det = ActivityDetector(probe, library=SteamLibrary([]))
    t_2350 = _ts(2026, 12, 20, 23, 50, 0)
    t_0005 = _ts(2026, 12, 21, 0, 5, 0)
    s1 = det.poll(now=t_2350, force=True)
    assert s1.day_key == "2026-12-20"
    s2 = det.poll(now=t_0005, force=True)
    assert s2.day_key == "2026-12-21"
    assert s2.day_started_at == _ts(2026, 12, 21, 0, 0, 0)
    assert s2.day_ended_at == t_0005
    assert len(s2.day_segments) == 1
    assert s2.day_segments[0]["start"] == _ts(2026, 12, 21, 0, 0, 0)
    assert s2.day_segments[0]["end"] == t_0005
    old = det.day_unit("2026-12-20")
    assert old["started_at"] == t_2350
    assert old["ended_at"] == _ts(2026, 12, 21, 0, 0, 0)
    assert old["segments"][-1]["end"] == _ts(2026, 12, 21, 0, 0, 0)

    # 改成 03:00 更新：凌晨 01:00 仍属于前一个识别日，03:30 才切到新一天
    det3 = ActivityDetector(probe, library=SteamLibrary([]))
    t_0100 = _ts(2026, 12, 21, 1, 0, 0)
    t_0330 = _ts(2026, 12, 21, 3, 30, 0)
    r1 = det3.poll(now=t_0100, force=True, rollover_min=180)
    assert r1.day_key == "2026-12-20"
    r2 = det3.poll(now=t_0330, force=True, rollover_min=180)
    assert r2.day_key == "2026-12-21"
    assert r2.day_started_at == _ts(2026, 12, 21, 3, 0, 0)

    # 运行中把更新时间往回改（日 key 回退）不能在新一天造出跨小时的假活动段
    det4 = ActivityDetector(probe, library=SteamLibrary([]))
    t_0100 = _ts(2026, 12, 21, 1, 0, 0)
    t_0110 = _ts(2026, 12, 21, 1, 10, 0)
    b1 = det4.poll(now=t_0100, force=True, rollover_min=0)
    assert b1.day_key == "2026-12-21"
    b2 = det4.poll(now=t_0110, force=True, rollover_min=180)
    assert b2.day_key == "2026-12-20"
    assert b2.day_started_at == t_0110
    assert b2.day_segments[-1]["start"] == t_0110
    old_b = det4.day_unit("2026-12-21")
    assert old_b["segments"][-1]["end"] == t_0100


def test_activity_timeline_persists_across_restart_and_runtime_rollover(tmp_path):
    import json

    from heartwidget import paths
    from heartwidget.features.activity_detect import STATE_EMPTY

    root = _root(tmp_path / "persist")
    probe = FakeProbe()
    probe.set(ForegroundInfo(exe="code.exe", title="main.py - VS Code"),
              idle=0.2, key_total=10, mouse_total=4)
    t0 = _ts(2026, 12, 20, 14, 0, 0)
    clock = [t0]
    rt = MonitorRuntime(root=root, activity_probe=probe, activity_library=SteamLibrary([]),
                        clock=lambda: clock[0])
    assert rt.activity._timeline_path == paths.activity_timeline_file(root)
    try:
        rt.set_activity_enabled(True)
        s1 = rt.poll_activity(force=True)
        assert s1.day_key == "2026-12-20" and s1.day_started_at == t0
        clock[0] = t0 + 30
        rt.poll_activity(force=True)
    finally:
        rt.close()
    timeline_file = paths.activity_timeline_file(root)
    assert timeline_file.exists()
    saved = json.loads(timeline_file.read_text(encoding="utf-8"))
    day_rec = saved["days"]["2026-12-20"]
    assert day_rec["started_at"] == t0
    assert day_rec["ended_at"] == t0 + 30
    assert any(seg["state"] == STATE_WORK for seg in day_rec["segments"])

    # 程序关掉 100 秒后重启：自动把关闭的空档记成「无数据未采样」
    probe2 = FakeProbe()
    probe2.set(ForegroundInfo(exe="code.exe", title="main.py - VS Code"),
               idle=0.2, key_total=15, mouse_total=5)
    clock2 = [t0 + 130]
    rt2 = MonitorRuntime(root=root, activity_probe=probe2, activity_library=SteamLibrary([]),
                         clock=lambda: clock2[0])
    try:
        s2 = rt2.poll_activity(force=True)
        assert s2.day_key == "2026-12-20"
        assert s2.day_started_at == t0
        states = [seg["state"] for seg in s2.day_segments]
        assert states == [STATE_WORK, STATE_EMPTY, STATE_WORK]
        gap = s2.day_segments[1]
        assert gap["state_label"] == "无数据未采样"
        assert gap["start"] == t0 + 30 and gap["end"] == t0 + 130
        assert gap["seconds"] == pytest.approx(100.0)
        assert s2.day_segments[-1]["start"] == t0 + 130

        # 每日更新时间：可选参数 + 运行时可调 + 立即生效
        spec = next(p for p in __import__("heartwidget.features.catalog", fromlist=["FEATURES_BY_ID"]).FEATURES_BY_ID[36].params
                    if p.key == "rollover_time")
        assert spec.kind == "choice" and spec.default == "24:00"
        vals = [v for v, _ in spec.options]
        assert vals[0] == "24:00" and vals[-1] == "06:00"
        s3 = rt2.set_activity_rollover_time("03:00")
        assert rt2.features.param(36, "rollover_time") == "03:00"
        assert s3.rollover_min == 180
        s4 = rt2.set_activity_rollover_time("00:00")
        assert rt2.features.param(36, "rollover_time") == "24:00"
        assert s4.rollover_min == 0
    finally:
        rt2.close()


def test_activity_dialog_daily_timeline_rollover_controls_and_scroll(qapp, tmp_path):
    from heartwidget.ui.dialogs import activity_detect_dialog as ad

    assert ad.timeline_rect().bottom() < 550
    card = ad.timeline_rect()
    minus_r, plus_r = ad.rollover_minus_rect(), ad.rollover_plus_rect()
    assert minus_r.left() > card.x() + 300 and plus_r.right() <= card.right() - 10
    assert minus_r.right() < plus_r.left()
    assert minus_r.top() >= card.y() and plus_r.bottom() <= card.y() + 54

    probe = FakeProbe()
    clock = [_ts(2026, 12, 20, 14, 0, 0)]
    rt = MonitorRuntime(root=_root(tmp_path / "ui2"), activity_probe=probe,
                        activity_library=SteamLibrary([]), clock=lambda: clock[0])
    try:
        rt.set_activity_enabled(True)
        code_fg = ForegroundInfo(exe="code.exe", title="main.py - VS Code")
        game_fg = ForegroundInfo(exe="eldenring.exe", exe_path=r"D:\Games\ELDEN RING\eldenring.exe",
                                 title="ELDEN RING")
        browser_fg = ForegroundInfo(exe="chrome.exe", title="文档 - Chrome")
        steer_fg = ForegroundInfo(exe="explorer.exe", title="下载")
        probe.set(code_fg, idle=0.2, key_total=5, mouse_total=2)
        clock[0] += 1.0
        rt.poll_activity(force=True)
        clock[0] += 4.0
        rt.poll_activity(force=True)
        # 连续切换多个状态 + 中间关闭一次 → 7 段（含 1 段无数据），超过 4 行可滚动
        probe.set(game_fg, idle=0.2, key_total=12, mouse_total=5)
        clock[0] += 1.0
        rt.poll_activity(force=True)
        clock[0] += 4.0
        rt.poll_activity(force=True)
        probe.set(browser_fg, idle=0.2, key_total=18, mouse_total=8)
        clock[0] += 1.0
        rt.poll_activity(force=True)
        clock[0] += 4.0
        rt.poll_activity(force=True)
        clock[0] += 1.0
        rt.set_activity_enabled(False)
        clock[0] += 10.0
        rt.poll_activity(force=True)
        clock[0] += 20.0
        rt.set_activity_enabled(True)
        clock[0] += 1.0
        rt.poll_activity(force=True)                     # 重开后先确认一次工作
        probe.set(steer_fg, idle=0.2, key_total=22, mouse_total=9)
        clock[0] += 1.0
        rt.poll_activity(force=True)
        clock[0] += 4.0
        rt.poll_activity(force=True)
        probe.set(code_fg, idle=0.2, key_total=30, mouse_total=12)
        clock[0] += 1.0
        rt.poll_activity(force=True)
        clock[0] += 4.0
        rt.poll_activity(force=True)

        dlg = ad.ActivityDetectDialog(None, runtime=rt, store=rt.features)
        dlg.show()
        qapp.processEvents()
        entries = dlg._timeline_entries()
        assert len(entries) >= 6
        states = [e["state"] for e in entries]
        assert "empty" in states
        assert any(e["state_label"] == "无数据未采样" for e in entries)
        starts = [float(e["start"]) for e in entries]
        assert starts == sorted(starts)
        assert dlg._scroll_follow is True
        max_off = len(entries) - ad._MAX_ROWS
        assert dlg._scroll_offset == max_off
        assert not dlg.grab().isNull()
        assert dlg._scroll_timeline(-1)
        assert dlg._scroll_offset == max_off - 1 and dlg._scroll_follow is False
        assert not dlg.grab().isNull()          # 往上滚查看更早的时间线也能正常绘制
        assert dlg._scroll_timeline(1) and dlg._scroll_follow is True

        # 每日更新 ± 按钮：24:00 → 00:30 → 03:00 … → 06:00；往回同理
        assert rt.features.param(36, "rollover_time") == "24:00"
        assert dlg._rollover_value() == "24:00"
        QTest.mouseClick(dlg, Qt.LeftButton, pos=plus_r.center().toPoint())
        qapp.processEvents()
        assert rt.features.param(36, "rollover_time") == "00:30"
        assert dlg._snap.rollover_min == 30
        for _ in range(11):
            dlg._do_action("rollover+")
        qapp.processEvents()
        assert rt.features.param(36, "rollover_time") == "06:00"
        assert dlg._rollover_value() == "06:00"
        for _ in range(12):
            dlg._do_action("rollover-")
        qapp.processEvents()
        assert rt.features.param(36, "rollover_time") == "24:00"
        assert not dlg.grab().isNull()
        dlg.close()
        qapp.processEvents()
    finally:
        rt.close()


def test_activity_dialog_top_controls_settings_popup_and_close(qapp, tmp_path):
    """动态识别：右上角齿轮弹独立设置窗、书本说明、关闭窗口，设置与主窗互斥收起。"""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    import heartwidget.ui.dialogs.activity_detect_dialog as ad
    from heartwidget.ui.dialogs.feature_info_dialog import FeatureInfoDialog
    from heartwidget.ui.dialogs.feature_settings_dialog import (
        FeatureSettingsDialog, _ACTION_RECT, _SAVE_RECT,
    )
    from heartwidget.ui.dialogs.placement import beside_point

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        dlg = ad.ActivityDetectDialog(None, runtime=rt, store=rt.features)
        dlg.move(-500, 80)
        dlg.show()
        qapp.processEvents()
        assert not dlg.grab().isNull()
        for r, key in ((ad.settings_rect(), "settings"), (ad.book_rect(), "book"),
                       (ad.top_close_rect(), "top_close")):
            assert dlg._hit_at(r.center()) == key
            assert dlg._in_top_controls(r.center())

        # 点齿轮：右侧打开独立设置窗，隐藏「打开动态识别窗」快捷动作
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, ad.settings_rect().center().toPoint())
        qapp.processEvents()
        sd = dlg._aux.settings_window
        assert isinstance(sd, FeatureSettingsDialog) and sd.isVisible()
        assert sd.spec.fid == 36 and sd._show_action is False
        assert sd._hit_at(_ACTION_RECT.center()) != "action"
        assert sd.pos() == beside_point(dlg, sd, gap=10, align_top=True)

        # 改空闲阈值并保存并关闭：设置窗关闭、主窗保留且阈值立即同步
        before = int(rt.features.param(36, "idle_s"))
        cr = sd._param_control_rect(0)
        QTest.mouseClick(sd, Qt.LeftButton, Qt.NoModifier,
                         QPoint(int(cr.right() - 10), int(cr.center().y())))
        QTest.mouseClick(sd, Qt.LeftButton, Qt.NoModifier, _SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert int(rt.features.param(36, "idle_s")) == before + 10
        assert not sd.isVisible() and dlg.isVisible()
        assert dlg._idle_threshold() == before + 10

        # 书本说明与设置窗互斥
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, ad.settings_rect().center().toPoint())
        qapp.processEvents()
        sd2 = dlg._aux.settings_window
        assert isinstance(sd2, FeatureSettingsDialog) and sd2.isVisible()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, ad.book_rect().center().toPoint())
        qapp.processEvents()
        info = dlg._aux.info_window
        assert isinstance(info, FeatureInfoDialog) and info.isVisible()
        assert info.spec.fid == 36 and not sd2.isVisible()

        # 右上角关闭窗口 → 主窗和说明书一起关闭
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, ad.top_close_rect().center().toPoint())
        qapp.processEvents()
        assert not dlg.isVisible() and not info.isVisible()
    finally:
        rt.close()


# ======================================================================
# 全天有效键鼠操作时长 + 蓝牙连接会话日志（功能 36 新口径）
# ======================================================================
def test_daily_key_mouse_active_duration_accumulates_and_rolls_over():
    probe = FakeProbe()
    det = ActivityDetector(probe, library=SteamLibrary([]))
    t0 = _ts(2026, 12, 20, 14, 0, 0)

    # 第一次采样只建基线，不累计
    probe.set(ForegroundInfo(exe="code.exe", title="a.py"), idle=0.2, key_total=5, mouse_total=2)
    s1 = det.poll(now=t0, force=True)
    assert s1.key_active_seconds == 0.0 and s1.mouse_active_seconds == 0.0

    # 第二个采样区间内既有按键又有鼠标动作 → 各累计 1 秒
    probe.set(ForegroundInfo(exe="code.exe", title="a.py"), idle=0.2, key_total=15, mouse_total=9)
    s2 = det.poll(now=t0 + 1.0, force=True)
    assert s2.key_active_seconds == pytest.approx(1.0)
    assert s2.mouse_active_seconds == pytest.approx(1.0)

    # 只有鼠标动、键盘没动 → 只有鼠标累计
    probe.set(ForegroundInfo(exe="code.exe", title="a.py"), idle=0.2, key_total=15, mouse_total=14)
    s3 = det.poll(now=t0 + 3.0, force=True)
    assert s3.key_active_seconds == pytest.approx(1.0)
    assert s3.mouse_active_seconds == pytest.approx(3.0)

    # 跨日（跨日这次采样没有新键鼠动作）→ 新一天从 0 开始，昨天的一整天仍可读
    t_next = _ts(2026, 12, 21, 0, 0, 1)
    probe.set(ForegroundInfo(exe="code.exe", title="a.py"), idle=0.2, key_total=15, mouse_total=14)
    s4 = det.poll(now=t_next, force=True)
    assert s4.day_key == "2026-12-21"
    assert s4.key_active_seconds == 0.0 and s4.mouse_active_seconds == 0.0
    yesterday = det.day_unit("2026-12-20")
    assert yesterday["key_active_seconds"] == pytest.approx(1.0)
    assert yesterday["mouse_active_seconds"] == pytest.approx(3.0)


def test_connect_session_log_records_each_session_and_gap(tmp_path):
    from heartwidget.features.connect_log import ConnectSessionLog

    path = tmp_path / "connect_sessions.json"
    log = ConnectSessionLog(path)

    log.on_connected(100.0, "小米手环", 0x010203, key_seconds=0.0, mouse_seconds=0.0)
    log.on_disconnected(130.0, "意外断开", key_seconds=10.0, mouse_seconds=20.0)
    log.on_connected(190.0, "小米手环", 0x010203, key_seconds=10.0, mouse_seconds=20.0)
    log.on_disconnected(210.0, "心率读取连续失败", key_seconds=12.0, mouse_seconds=26.0)

    sessions = log.snapshot()
    assert len(sessions) == 2
    s0, s1 = sessions
    assert s0["connected_at"] == 100.0 and s0["disconnected_at"] == 130.0
    assert s0["reason"] == "意外断开"
    assert s0["key_seconds"] == pytest.approx(10.0)
    assert s0["mouse_seconds"] == pytest.approx(20.0)
    assert s0["disconnect_duration"] == pytest.approx(60.0)      # 190 - 130
    assert s1["reason"] == "心率读取连续失败"
    assert s1["key_seconds"] == pytest.approx(2.0)               # 12 - 10
    assert s1["mouse_seconds"] == pytest.approx(6.0)             # 26 - 20

    # 持久化后重新加载不丢
    log2 = ConnectSessionLog(path)
    assert len(log2.snapshot()) == 2
    assert log2.snapshot()[0]["disconnect_duration"] == pytest.approx(60.0)


def test_connect_session_log_recovers_unclean_exit_from_snapshot(tmp_path):
    import json

    from heartwidget.features.connect_log import REASON_CRASH, ConnectSessionLog

    path = tmp_path / "connect_sessions.json"
    log = ConnectSessionLog(path)
    log.on_connected(1000.0, "小米手环", 0x010203, key_seconds=0.0, mouse_seconds=0.0)
    log.touch(1010.0, key_seconds=4.0, mouse_seconds=6.0)     # 首次 touch 必落盘
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["current"] is not None and raw["current"]["last_seen"] == 1010.0

    # 程序被强制结束（没走 on_disconnected / close）：重新加载时把未收尾的会话恢复出来
    log2 = ConnectSessionLog(path)
    sessions = log2.snapshot()
    assert len(sessions) == 1
    s = sessions[0]
    assert s["reason"] == REASON_CRASH
    assert s["connected_at"] == 1000.0 and s["disconnected_at"] == 1010.0
    assert s["duration"] == pytest.approx(10.0)
    assert s["key_seconds"] == pytest.approx(4.0) and s["mouse_seconds"] == pytest.approx(6.0)

    # 恢复后再次连接：上一条的「断开多久」照常补上，新会话进行中
    log2.on_connected(1060.0, "小米手环", 0x010203, key_seconds=10.0, mouse_seconds=10.0)
    sessions = log2.snapshot()
    assert sessions[0]["disconnect_duration"] == pytest.approx(50.0)
    assert sessions[-1]["disconnected_at"] is None


def test_runtime_connect_sessions_via_notes(tmp_path):
    from heartwidget.features.connect_log import REASON_APP_EXIT

    probe = FakeProbe()
    clock = [_midday()]
    rt = MonitorRuntime(root=_root(tmp_path / "sess"), activity_probe=probe,
                        activity_library=SteamLibrary([]), clock=lambda: clock[0])
    try:
        rt.set_activity_enabled(True)
        probe.set(ForegroundInfo(exe="code.exe", title="a.py"), idle=0.2, key_total=5, mouse_total=2)
        rt.poll_activity(force=True)
        clock[0] += 1.0
        probe.set(ForegroundInfo(exe="code.exe", title="a.py"), idle=0.2, key_total=10, mouse_total=5)
        rt.poll_activity(force=True)

        rt.note_connected("小米手环", 0x010203)
        clock[0] += 2.0
        probe.set(ForegroundInfo(exe="code.exe", title="a.py"), idle=0.2, key_total=15, mouse_total=8)
        rt.poll_activity(force=True)
        rt.note_disconnected("意外断开")

        sessions = rt.connect_sessions()
        assert len(sessions) == 1
        s = sessions[0]
        assert s["device"] == "小米手环" and s["reason"] == "意外断开"
        assert s["key_seconds"] > 0 and s["mouse_seconds"] > 0

        # 再次连接：历史累积不覆盖，进行中会话排最后且没有断开时间
        rt.note_connected("小米手环", 0x010203)
        sessions = rt.connect_sessions()
        assert len(sessions) == 2
        assert sessions[-1]["disconnected_at"] is None
    finally:
        rt.close()
        # 退出时把进行中的会话收尾为「程序退出」
        last = rt.connect_sessions()[-1]
        assert last["reason"] == REASON_APP_EXIT
        assert last["disconnected_at"] is not None