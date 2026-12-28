"""阶段 0C：12 项持久化入口安全回环测试。

安全约束：
  - 全部使用 pytest tmp_path，显式注入 临时根/用户数据/<文件名>；
  - autouse fixture 删除 HEARTWIDGET_ROOT 并把 paths.find_app_root 替换为抛错函数，
    任何回退到真实用户数据目录的尝试都会直接失败；
  - 所有输入为确定性合成数据；不读取、不复制、不修改任何真实用户数据或备份；
  - 不统一各 Store 原有损坏处理策略，逐项锁定其实际行为。
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from heartwidget import paths
from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore
from heartwidget.config.global_presets import GlobalPresetStore
from heartwidget.config.position import PositionFile, PositionStore
from heartwidget.config.settings import BgCfg
from heartwidget.config.world_tree import WorldTreeConfig, WorldTreeConfigStore
from heartwidget.data.health_store import HealthStore
from heartwidget.features.activity_detect import (
    STATE_WORK,
    ActivityDetector,
    ForegroundInfo,
    InputInfo,
    SteamLibrary,
)
from heartwidget.features.connect_log import ConnectSessionLog
from heartwidget.features.hrv_daily import HrvDailyLog
from heartwidget.features.sedentary import NullSedentaryProbe, SedentaryTracker
from heartwidget.features.store import FeatureStore
from heartwidget.ui.world_tree import MODE_SIMPLE, MODE_WORLD_TREE, PanelModeStore

SYNTH_ADDRESS = 18838586676582  # 脱敏虚构地址（11:22:33:44:55:66 / 0x112233445566）


@pytest.fixture(autouse=True)
def _forbid_real_user_root(monkeypatch):
    """保护：禁止任何代码在本测试文件中回退到默认用户数据根目录。"""
    monkeypatch.delenv(paths.ENV_ROOT, raising=False)

    def _boom(*_args, **_kwargs):
        raise AssertionError("阶段 0C 测试禁止访问默认用户数据目录")

    monkeypatch.setattr(paths, "find_app_root", _boom)


def _user_file(tmp_path: Path, name: str) -> Path:
    """显式构造位于当前测试 tmp_path 内的用户数据文件路径。"""
    path = tmp_path / "用户数据" / name
    assert path.resolve().is_relative_to(tmp_path.resolve())
    return path


def _json_text(data) -> str:
    """本机文本模式写入的预期文本：indent=2、ensure_ascii=False、换行随 os.linesep。"""
    return json.dumps(data, ensure_ascii=False, indent=2).replace("\n", os.linesep)


def _assert_tmp_tree(tmp_path: Path) -> None:
    """确认当前测试临时目录内所有已产生文件均在 tmp_path 内。"""
    root = tmp_path.resolve()
    for item in tmp_path.rglob("*"):
        if item.is_file():
            assert item.resolve().is_relative_to(root)


# ---------------------------------------------------------------------------
# 1. background.ini
# ---------------------------------------------------------------------------
def _decorate_bgcfg() -> BgCfg:
    cfg = BgCfg()
    cfg.mode = "gradient"
    cfg.c1, cfg.c2, cfg.c3 = "FF102030", "FF405060", "FF708090"
    cfg.angle = 128
    cfg.bgstyle = 3
    cfg.wave = 4
    cfg.soundwave_style = 5
    cfg.base_style = 4
    cfg.base_opacity = 67
    cfg.device_name_custom = True
    cfg.device_name = "合成设备"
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
    cfg.extra["future_key"] = "保留值"
    return cfg


def test_background_ini_roundtrip_format_and_backup(tmp_path):
    path = _user_file(tmp_path, "background.ini")
    cfg = _decorate_bgcfg()
    cfg.save(path)

    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" not in raw and raw.endswith(b"\n")
    text = raw.decode("utf-8")
    lines = text.splitlines()
    assert [ln.split("=", 1)[0] for ln in lines[:11]] == [
        "mode", "c1", "c2", "c3", "angle", "image",
        "font1", "font2", "fontangle", "fontstyle", "heart",
    ]
    assert "future_key=保留值" in lines
    assert "zonename0=一" in lines
    assert (tmp_path / "用户数据" / "background.ini.bak").is_file()

    loaded = BgCfg.load(path)
    assert loaded == cfg

    full_path = _user_file(tmp_path, "background_full.ini")
    cfg.save(full_path, full=True)
    full_text = full_path.read_text(encoding="utf-8")
    for key in ("brightness=100", "framesyncset=0", "heart3d=", "soundwavestyle=5"):
        assert key in full_text, key
    assert BgCfg.load(full_path) == cfg

    # 本 Store 原策略：主文件损坏且无 mode= 时从最近 .bak 恢复
    path.write_text("broken without keys\n", encoding="utf-8")
    assert BgCfg.load_or_recover(path) == cfg
    _assert_tmp_tree(tmp_path)


# ---------------------------------------------------------------------------
# 2. position.ini
# ---------------------------------------------------------------------------
def test_position_ini_roundtrip_exact_format_and_corrupt_defaults(tmp_path):
    path = _user_file(tmp_path, "position.ini")
    pos = PositionFile(x=320, y=240, locked=True, last_address=SYNTH_ADDRESS)
    pos.save(path)

    raw = path.read_bytes()
    assert raw == b"320,240,1,18838586676582"
    assert not raw.endswith(b"\n") and not raw.startswith(b"\xef\xbb\xbf")
    assert PositionFile.load(path) == pos

    store = PositionStore(path)
    updated = store.update_last_address(SYNTH_ADDRESS)
    assert updated == pos
    assert path.read_bytes() == raw

    path2 = _user_file(tmp_path, "position_update.ini")
    store2 = PositionStore(path2)
    updated2 = store2.update_last_address(SYNTH_ADDRESS)
    assert updated2 == PositionFile(x=0, y=0, locked=False, last_address=SYNTH_ADDRESS)
    assert path2.read_bytes() == b"0,0,0,18838586676582"

    # 本 Store 原策略：缺失/损坏返回默认值，非法 lastAddr 仅该字段归零
    assert PositionFile.load(tmp_path / "missing.ini") == PositionFile()
    bad = _user_file(tmp_path, "position_bad.ini")
    bad.write_text("bad,data", encoding="utf-8")
    assert PositionFile.load(bad) == PositionFile()
    partial = _user_file(tmp_path, "position_partial.ini")
    partial.write_text("10,20,1,not-a-number", encoding="utf-8")
    assert PositionFile.load(partial) == PositionFile(x=10, y=20, locked=True, last_address=0)
    _assert_tmp_tree(tmp_path)


# ---------------------------------------------------------------------------
# 3. global_presets.json
# ---------------------------------------------------------------------------
def test_global_presets_json_roundtrip_format_and_backup(tmp_path):
    path = _user_file(tmp_path, "global_presets.json")
    store = GlobalPresetStore(path)

    cfg0 = _decorate_bgcfg()
    cfg0.zone_names[0] = "合成档"
    cfg0.extra["合成键"] = "保留"
    cfg2 = BgCfg()
    cfg2.mode = "color"
    cfg2.c1 = "FF223344"
    cfg2.angle = 45
    cfg2.zone_names[1] = "第二档"

    store.save_auto(cfg0)
    store.save_slot(2, cfg2)

    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert raw.endswith(b"\n") and b"\r\n" not in raw
    text = raw.decode("utf-8")
    data = json.loads(text)
    assert list(data.keys()) == ["version", "slots"]
    assert data["version"] == 1
    assert list(data["slots"].keys()) == ["0", "2"]
    for entry in data["slots"].values():
        assert list(entry.keys()) == ["saved_at", "data"]
        assert isinstance(entry["saved_at"], str) and len(entry["saved_at"]) == 19
        assert entry["data"].startswith("mode=") and entry["data"].endswith("\n")
    assert "saved_at" in data["slots"]["0"]
    assert "合成档" in text
    bak = tmp_path / "用户数据" / "global_presets.json.bak"
    assert bak.is_file() and bak.read_bytes() == raw

    reloaded = GlobalPresetStore(path)
    assert reloaded.slot_cfg(0) == cfg0
    assert reloaded.slot_cfg(2) == cfg2
    assert reloaded.has_slot(0) and reloaded.has_slot(2) and not reloaded.has_slot(1)
    info = reloaded.slot_info(2)
    assert info["exists"] is True and isinstance(info["saved_at"], str) and info["summary"]

    # 本 Store 原策略：主 JSON 损坏时回退到 .bak
    path.write_text("not-json", encoding="utf-8")
    fallback = GlobalPresetStore(path)
    assert fallback.slot_cfg(0) == cfg0 and fallback.slot_cfg(2) == cfg2

    path.write_bytes(raw)
    cleared = GlobalPresetStore(path)
    assert cleared.clear_slot(2) is True
    assert cleared.has_slot(2) is False and cleared.slot_cfg(0) == cfg0
    _assert_tmp_tree(tmp_path)


# ---------------------------------------------------------------------------
# 4. aux_appearance.json
# ---------------------------------------------------------------------------
def test_aux_appearance_json_roundtrip_format_and_backup(tmp_path):
    path = _user_file(tmp_path, "aux_appearance.json")
    cfg = AuxAppearanceConfig(
        style="custom", bg_color="#123456", bg_opacity=88, border_on=False,
        border_color="#ABCDEF", border_opacity=33, border_width=3, radius=9,
        shadow_on=False, shadow_strength=22, shadow_blur=7,
        extra={"future_flag": "保留"},
    )
    store = AuxAppearanceStore(path)
    saved = store.save(cfg)
    assert saved == cfg

    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and not raw.endswith(b"\n")
    text = raw.decode("utf-8")
    data = json.loads(text)
    assert text == _json_text(data)
    assert data["style"] == "custom" and data["bg_color"] == "#123456"
    assert data["border_on"] is False and data["shadow_blur"] == 7
    assert data["future_flag"] == "保留"

    reloaded = AuxAppearanceStore(path)
    assert reloaded.config == cfg and reloaded.recovered is False

    # 第二次保存把旧主文件写入 .bak；主文件损坏时回退 .bak
    store.update(bg_opacity=95)
    bak = tmp_path / "用户数据" / "aux_appearance.json.bak"
    assert bak.is_file() and bak.read_bytes() == raw
    path.write_text("{broken", encoding="utf-8")
    recovered = AuxAppearanceStore(path)
    assert recovered.loaded_from_backup is True and recovered.recovered is True
    assert recovered.config == cfg

    # 无 .bak 的损坏文件：回退默认并标记 recovered
    bad_path = _user_file(tmp_path, "aux_bad.json")
    bad_path.write_text("{broken", encoding="utf-8")
    bad = AuxAppearanceStore(bad_path)
    assert bad.config == AuxAppearanceConfig()
    assert bad.recovered is True and bad.loaded_from_backup is False
    _assert_tmp_tree(tmp_path)


# ---------------------------------------------------------------------------
# 5. world_tree.json
# ---------------------------------------------------------------------------
def test_world_tree_json_roundtrip_format_and_defaults(tmp_path):
    path = _user_file(tmp_path, "world_tree.json")
    store = WorldTreeConfigStore(path)
    cfg = store.update(style="ice", particle_density=88, depth_3d=44, anim_speed=160)

    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and not raw.endswith(b"\n")
    text = raw.decode("utf-8")
    data = json.loads(text)
    assert list(data.keys()) == ["style", "particle_density", "depth_3d", "anim_speed"]
    assert data == {"style": "ice", "particle_density": 88, "depth_3d": 44, "anim_speed": 160}
    assert text == _json_text(data)
    assert cfg == WorldTreeConfig(style="ice", particle_density=88, depth_3d=44, anim_speed=160)
    assert WorldTreeConfigStore(path).config == cfg

    # 本 Store 原策略：损坏 JSON 静默回退默认，不生成 .bak/.corrupt
    path.write_text("{broken", encoding="utf-8")
    bad = WorldTreeConfigStore(path)
    assert bad.config == WorldTreeConfig()
    assert not (tmp_path / "用户数据" / "world_tree.json.bak").exists()
    assert not (tmp_path / "用户数据" / "world_tree.json.corrupt").exists()
    assert bad.reset() == WorldTreeConfig()
    assert WorldTreeConfigStore(path).config == WorldTreeConfig()
    _assert_tmp_tree(tmp_path)


# ---------------------------------------------------------------------------
# 6. monitor_features.json
# ---------------------------------------------------------------------------
def test_monitor_features_json_roundtrip_fields_and_inheritance(tmp_path):
    path = _user_file(tmp_path, "monitor_features.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    synthetic = {
        "features": {
            "7": {"enabled": True, "params": {"window_s": 45, "future_param": "保留"}},
            "8": {"params": {"window_s": 20}},
            "9": "bad-entry",
            "10": {"unknown": 1},
        }
    }
    path.write_text(json.dumps(synthetic, ensure_ascii=False), encoding="utf-8")
    store = FeatureStore(path)

    assert store.enabled(7) is True
    assert store.enabled(8) is True  # 未保存 enabled 的子功能跟随整合入口 7
    assert store.param(7, "window_s") == 45
    assert store.param(7, "future_param") == "保留"

    store.update_feature(7, enabled=True, params={"window_s": 60})
    store.update_feature(8, params={"window_s": 30})

    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and not raw.endswith(b"\n")
    data = json.loads(raw.decode("utf-8"))
    assert list(data.keys()) == ["features"]
    assert list(data["features"].keys()) == ["7", "8"]
    assert data["features"]["7"]["enabled"] is True
    assert data["features"]["7"]["params"] == {"window_s": 60, "future_param": "保留"}
    assert "enabled" not in data["features"]["8"]
    assert data["features"]["8"]["params"] == {"window_s": 30}
    assert raw.decode("utf-8") == _json_text(data)

    reloaded = FeatureStore(path)
    assert reloaded.enabled(7) is True and reloaded.enabled(8) is True
    assert reloaded.param(7, "window_s") == 60
    reloaded.set_enabled(7, False)
    assert reloaded.enabled(7) is False
    assert reloaded.enabled(8) is False  # 继续继承入口 7
    reloaded.set_enabled(8, True)
    assert reloaded.enabled(8) is True

    # 本 Store 原策略：JSON 损坏时保留原始副本 .corrupt 并回退为空
    corrupt_path = _user_file(tmp_path, "monitor_features_corrupt.json")
    corrupt_path.parent.mkdir(parents=True, exist_ok=True)
    corrupt_path.write_text("{broken", encoding="utf-8")
    bad = FeatureStore(corrupt_path)
    assert bad.enabled(7) is False
    corrupt_copy = tmp_path / "用户数据" / "monitor_features_corrupt.json.corrupt"
    assert corrupt_copy.is_file() and corrupt_copy.read_text(encoding="utf-8") == "{broken"
    _assert_tmp_tree(tmp_path)


# ---------------------------------------------------------------------------
# 7. activity_timeline.json
# ---------------------------------------------------------------------------
class _FakeActivityProbe:
    def __init__(self) -> None:
        self.fg = ForegroundInfo(
            exe="code.exe",
            exe_path=r"C:\Synthetic\Secret\Code.exe",
            title="合成窗口标题 不应落盘.py - VS Code",
        )
        self.inp = InputInfo(idle_seconds=0.2, key_total=5, mouse_total=2)

    def read(self):
        return self.fg, self.inp


def test_activity_timeline_json_roundtrip_privacy_and_corrupt_copy(tmp_path):
    path = _user_file(tmp_path, "activity_timeline.json")
    t0 = time.mktime((2026, 12, 20, 14, 0, 0, 0, 0, -1))
    det = ActivityDetector(_FakeActivityProbe(), library=SteamLibrary([]), timeline_path=path)
    s1 = det.poll(now=t0, force=True)
    assert s1.day_key == "2026-12-20" and s1.day_segments[0]["state"] == STATE_WORK
    det.poll(now=t0 + 5.0, force=True)
    det.close(now=t0 + 5.0)

    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and not raw.endswith(b"\n")
    text = raw.decode("utf-8")
    assert "合成窗口标题" not in text
    assert "C:\\Synthetic" not in text and "Code.exe" not in text
    data = json.loads(text)
    assert list(data.keys()) == ["version", "saved_at", "days"]
    assert data["version"] == 1
    unit = data["days"]["2026-12-20"]
    assert list(unit.keys()) == [
        "day", "started_at", "ended_at", "segments", "totals",
        "key_active_seconds", "mouse_active_seconds",
    ]
    assert len(unit["segments"]) == 1
    seg = unit["segments"][0]
    assert "title" not in seg and "exe_path" not in seg and "current" not in seg
    assert seg["exe"] == "code.exe" and seg["state"] == STATE_WORK
    assert seg["start"] == t0 and seg["end"] == t0 + 5.0
    assert seg["seconds"] == pytest.approx(5.0)
    assert text == _json_text(data)

    reloaded = ActivityDetector(_FakeActivityProbe(), library=SteamLibrary([]), timeline_path=path)
    loaded_unit = reloaded.day_unit("2026-12-20")
    assert len(loaded_unit["segments"]) == 1
    assert loaded_unit["segments"][0]["exe"] == "code.exe"
    assert loaded_unit["segments"][0]["state"] == STATE_WORK
    assert loaded_unit["segments"][0]["seconds"] == pytest.approx(5.0)

    # 本 Store 原策略：损坏 JSON 保留 .corrupt 副本并回退为空时间线
    path.write_text("{broken", encoding="utf-8")
    bad = ActivityDetector(_FakeActivityProbe(), library=SteamLibrary([]), timeline_path=path)
    assert bad.day_unit("2026-12-20")["segments"] == []
    corrupt_copy = tmp_path / "用户数据" / "activity_timeline.json.corrupt"
    assert corrupt_copy.is_file() and corrupt_copy.read_text(encoding="utf-8") == "{broken"
    _assert_tmp_tree(tmp_path)


# ---------------------------------------------------------------------------
# 8. connect_sessions.json
# ---------------------------------------------------------------------------
def test_connect_sessions_json_roundtrip_format_and_crash_recovery(tmp_path):
    path = _user_file(tmp_path, "connect_sessions.json")
    log = ConnectSessionLog(path)
    log.on_connected(
        ts=1700000001.0, device_name="合成手环", address=SYNTH_ADDRESS,
        key_seconds=100.0, mouse_seconds=50.0,
    )
    log.on_disconnected(
        ts=1700000061.0, reason="合成断开", key_seconds=160.0, mouse_seconds=70.0,
    )

    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and not raw.endswith(b"\n")
    text = raw.decode("utf-8")
    data = json.loads(text)
    assert list(data.keys()) == ["version", "saved_at", "sessions", "current"]
    assert data["version"] == 2 and data["current"] is None
    assert len(data["sessions"]) == 1
    rec = data["sessions"][0]
    assert list(rec.keys()) == [
        "connected_at", "disconnected_at", "device", "address", "reason",
        "duration", "key_seconds", "mouse_seconds", "disconnect_duration",
    ]
    assert rec["connected_at"] == 1700000001.0
    assert rec["disconnected_at"] == 1700000061.0
    assert rec["device"] == "合成手环" and rec["address"] == SYNTH_ADDRESS
    assert rec["reason"] == "合成断开"
    assert rec["duration"] == 60.0 and rec["key_seconds"] == 60.0
    assert rec["mouse_seconds"] == 20.0 and rec["disconnect_duration"] == 0.0
    assert text == _json_text(data)

    reloaded = ConnectSessionLog(path)
    assert reloaded.snapshot() == [rec]

    # 崩溃遗留 current：下次加载按「程序异常退出」收尾（本 Store 原策略）
    crash_path = _user_file(tmp_path, "connect_sessions_crash.json")
    live = ConnectSessionLog(crash_path)
    live.on_connected(
        ts=1700000100.0, device_name="合成手环2", address=SYNTH_ADDRESS,
        key_seconds=0.0, mouse_seconds=0.0,
    )
    assert json.loads(crash_path.read_text(encoding="utf-8"))["current"] is not None
    crashed = ConnectSessionLog(crash_path)
    snap = crashed.snapshot()
    assert len(snap) == 1
    assert snap[0]["device"] == "合成手环2"
    assert snap[0]["reason"] == "程序异常退出"
    assert snap[0]["disconnected_at"] == 1700000100.0
    assert snap[0]["duration"] == 0.0
    _assert_tmp_tree(tmp_path)


# ---------------------------------------------------------------------------
# 9. sedentary_log.json
# ---------------------------------------------------------------------------
def test_sedentary_log_json_roundtrip_format_and_restore(tmp_path):
    path = _user_file(tmp_path, "sedentary_log.json")
    t0 = time.mktime((2026, 12, 20, 10, 0, 0, 0, 0, -1))
    tracker = SedentaryTracker(path, probe=NullSedentaryProbe(), clock=lambda: t0)
    snap1 = tracker.poll(
        now=t0, enabled=True, threshold_min=45.0, snooze_min=10, quiet=True, idle_seconds=0.0,
    )
    assert snap1.sitting is True
    snap2 = tracker.poll(
        now=t0 + 60.0, enabled=True, threshold_min=45.0, snooze_min=10, quiet=True,
        idle_seconds=0.0,
    )
    assert snap2.current_seconds == pytest.approx(60.0)
    tracker.close(now=t0 + 60.0)

    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and not raw.endswith(b"\n")
    text = raw.decode("utf-8")
    data = json.loads(text)
    assert list(data.keys()) == ["version", "saved_at", "days", "current"]
    assert data["version"] == 1 and data["current"] is None
    unit = data["days"]["2026-12-20"]
    assert list(unit.keys()) == ["day", "sessions", "alerts", "ignored"]
    assert unit["alerts"] == 0 and unit["ignored"] is False
    assert len(unit["sessions"]) == 1
    session = unit["sessions"][0]
    assert list(session.keys()) == ["start", "end", "seconds"]
    assert session["start"] == t0 and session["end"] == t0 + 60.0
    assert session["seconds"] == pytest.approx(60.0)
    assert text == _json_text(data)

    reloaded = SedentaryTracker(path, probe=NullSedentaryProbe(), clock=lambda: t0 + 60.0)
    restored = reloaded.snapshot(now=t0 + 60.0)
    assert restored.day == "2026-12-20"
    assert restored.sitting is False
    assert restored.total_seconds == pytest.approx(60.0)
    assert restored.longest_seconds == pytest.approx(60.0)
    assert restored.breaks_count == 1
    assert len(restored.sessions) == 1
    assert restored.sessions[0]["seconds"] == pytest.approx(60.0)
    _assert_tmp_tree(tmp_path)


# ---------------------------------------------------------------------------
# 10. hrv_daily.json
# ---------------------------------------------------------------------------
def test_hrv_daily_json_roundtrip_aggregation_and_dt_cap(tmp_path):
    path = _user_file(tmp_path, "hrv_daily.json")
    wall = time.mktime((2026, 12, 20, 12, 0, 0, 0, 0, -1))
    day = "2026-12-20"
    log = HrvDailyLog(path, cap_hours=6.0, clock=lambda: wall)

    assert log.add_sample(wall, 3.0, {
        "rmssd": 40.0, "pnn50": 20.0, "sdnn": 50.0, "lf_hf": 2.5, "resp": 14.0,
    }) is True
    assert log.add_sample(wall + 10.0, 2.0, {
        "rmssd": 44.0, "pnn50": 26.0, "sdnn": 54.0, "lf_hf": 3.1, "resp": 16.0,
    }) is True
    assert log.add_sample(wall, 5.0, {"rmssd": None}) is False
    # dt 上限 _MAX_DT_S=5.0：传入 30 秒只累计 5 秒
    next_wall = wall + 86400.0
    next_day = time.strftime("%Y-%m-%d", time.localtime(next_wall))
    assert log.add_sample(next_wall, 30.0, {"rmssd": 50.0}) is True
    log.close(now=wall)

    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and not raw.endswith(b"\n")
    text = raw.decode("utf-8")
    data = json.loads(text)
    assert list(data.keys()) == ["version", "saved_at", "cap_hours", "days"]
    assert data["version"] == 1 and data["cap_hours"] == 6.0
    unit = data["days"][day]
    assert list(unit.keys()) == ["day", "effective_seconds", "samples", "sums", "counts"]
    assert unit["effective_seconds"] == pytest.approx(5.0)
    assert unit["samples"] == 2
    assert list(unit["sums"].keys()) == ["rmssd", "pnn50", "sdnn", "lf_hf", "resp"]
    assert list(unit["counts"].keys()) == ["rmssd", "pnn50", "sdnn", "lf_hf", "resp"]
    assert unit["sums"]["rmssd"] == pytest.approx(84.0)
    assert unit["counts"]["rmssd"] == 2
    assert unit["sums"]["lf_hf"] == pytest.approx(5.6)
    assert unit["sums"]["resp"] == pytest.approx(30.0)
    assert data["days"][next_day]["effective_seconds"] == pytest.approx(5.0)
    assert data["days"][next_day]["samples"] == 1
    assert text == _json_text(data)

    summary = log.summary(day=day)
    assert summary["effective_seconds"] == pytest.approx(5.0)
    assert summary["weight_seconds"] == pytest.approx(5.0)
    assert summary["samples"] == 2 and summary["has_data"] is True
    assert summary["cap_hours"] == 6.0
    assert summary["avg"]["rmssd"] == pytest.approx(42.0)
    assert summary["avg"]["pnn50"] == pytest.approx(23.0)
    assert summary["avg"]["sdnn"] == pytest.approx(52.0)
    assert summary["avg"]["lf_hf"] == pytest.approx(2.8)
    assert summary["avg"]["resp"] == pytest.approx(15.0)

    reloaded = HrvDailyLog(path, clock=lambda: wall)
    assert reloaded.summary(day=day) == summary

    # 本 Store 原策略：损坏 JSON 静默回退为空，不生成 .bak/.corrupt
    corrupt_path = _user_file(tmp_path, "hrv_daily_corrupt.json")
    corrupt_path.write_text("{broken", encoding="utf-8")
    bad = HrvDailyLog(corrupt_path)
    assert bad.summary(day=day)["has_data"] is False
    assert not (tmp_path / "用户数据" / "hrv_daily_corrupt.json.bak").exists()
    assert not (tmp_path / "用户数据" / "hrv_daily_corrupt.json.corrupt").exists()
    _assert_tmp_tree(tmp_path)


# ---------------------------------------------------------------------------
# 11. health_data.sqlite3
# ---------------------------------------------------------------------------
def test_health_sqlite_schema_roundtrip_and_session_data(tmp_path):
    path = _user_file(tmp_path, "health_data.sqlite3")
    day = "2026-12-20"
    base = time.mktime((2026, 12, 20, 12, 0, 0, 0, 0, -1))
    store = HealthStore(path)
    assert store.path.resolve().is_relative_to(tmp_path.resolve())

    store.insert_sample(
        ts=base, day=day, bpm=72, zone=1, rmssd=41.25, pnn50=22.5,
        sdnn=48.0, lf_hf=1.75, resp=15.2, focus=81.3,
        mode="work", rr_n=8, commit=False,
    )
    store.insert_sample(
        ts=base + 1.0, day=day, bpm=74, zone=1, rmssd=44.75, pnn50=27.5,
        sdnn=52.0, lf_hf=2.25, resp=16.4, focus=78.5,
        mode="work", rr_n=8, commit=False,
    )
    # commit=False 尚未提交，但同一连接内可读（供实时曲线使用）
    assert store.series_since(day, base) == [
        (base, 72, 81.3), (base + 1.0, 74, 78.5),
    ]
    store.flush()
    assert len(store.samples_for_day(day)) == 2

    daily = store.upsert_daily(
        day, avg_bpm=73.0, avg_rmssd=43.0, avg_sdnn=50.0, high_pct=0.0,
        focus_seconds=180.0, distract_count=2, sample_count=2,
        report_path="报告/合成.html",
    )
    assert daily["day"] == day and daily["focus_seconds"] == 180.0
    assert daily["distract_count"] == 2 and daily["report_path"] == "报告/合成.html"

    # KNOWN_DEFECT：HealthStore.upsert_daily 局部更新的已知缺陷基线（特征化测试）
    # 当前实际行为：局部 upsert 时，未传入的 distract_count、sample_count、
    #   report_path 被重置为默认值 0、0、""（VALUES 中 COALESCE 先填了默认值）。
    # 原有 health_store.py docstring 描述：未传入的列应保留原值。
    # 后续修复目标：局部更新时，未传入字段应保留已有值。
    # 当前断言记录的是现状，不是正确的目标行为；后续修复业务源码时，
    # 必须同步修改本段测试的预期结果（distract_count=3、sample_count=4、
    # report_path="报告/部分.html"）。
    partial_day = "2026-12-19"
    store.upsert_daily(
        partial_day, avg_bpm=70.0, avg_rmssd=40.0, avg_sdnn=45.0, high_pct=12.5,
        focus_seconds=10.0, distract_count=3, sample_count=4,
        report_path="报告/部分.html",
    )
    partial = store.upsert_daily(partial_day, focus_seconds=25.0)
    assert (partial["avg_bpm"], partial["avg_rmssd"], partial["avg_sdnn"]) == (70.0, 40.0, 45.0)
    assert partial["high_pct"] == pytest.approx(12.5)
    assert partial["focus_seconds"] == 25.0
    # KNOWN_DEFECT 现状断言，非目标行为：未传字段被重置为默认值
    assert partial["distract_count"] == 0 and partial["sample_count"] == 0
    assert partial["report_path"] == ""

    sid = store.create_session(started_at=base + 100.0, kind="game")
    store.finish_session(
        sid, ended_at=base + 220.0, avg_bpm=75.5, min_bpm=68, max_bpm=91,
        range_bpm=23, verdict="合成判定", report_path="报告/单局.html",
    )
    store.add_highlight(sid, ts=base + 150.0, bpm=88, note="高光一")
    store.add_highlight(sid, ts=base + 170.0, bpm=92, note="高光二")
    store.close()

    assert path.read_bytes()[:16] == b"SQLite format 3\x00"
    assert all(p.resolve().is_relative_to(tmp_path.resolve())
               for p in tmp_path.rglob("health_data.sqlite3*"))

    conn = sqlite3.connect(path)
    try:
        tables = {
            row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        assert tables == {"samples", "daily", "sessions", "highlights"}
        assert [r[1] for r in conn.execute("PRAGMA table_info(samples)")] == [
            "id", "ts", "day", "bpm", "zone", "rmssd", "pnn50", "sdnn",
            "lf_hf", "resp", "focus", "mode", "rr_n",
        ]
        assert [r[1] for r in conn.execute("PRAGMA table_info(daily)")] == [
            "day", "avg_bpm", "avg_rmssd", "avg_sdnn", "high_pct",
            "focus_seconds", "distract_count", "sample_count", "report_path", "updated_at",
        ]
        assert [r[1] for r in conn.execute("PRAGMA table_info(sessions)")] == [
            "id", "kind", "started_at", "ended_at", "avg_bpm", "min_bpm",
            "max_bpm", "range_bpm", "verdict", "report_path",
        ]
        assert [r[1] for r in conn.execute("PRAGMA table_info(highlights)")] == [
            "id", "session_id", "ts", "bpm", "note",
        ]
    finally:
        conn.close()

    reopened = HealthStore(path)
    try:
        rows = reopened.samples_for_day(day)
        assert len(rows) == 2
        r0, r1 = rows
        assert (r0["ts"], r0["bpm"], r0["zone"], r0["rmssd"], r0["pnn50"], r0["sdnn"],
                r0["lf_hf"], r0["resp"], r0["focus"], r0["mode"], r0["rr_n"]) == (
            base, 72, 1, 41.25, 22.5, 48.0, 1.75, 15.2, 81.3, "work", 8,
        )
        assert (r1["ts"], r1["bpm"], r1["rmssd"], r1["sdnn"], r1["focus"]) == (
            base + 1.0, 74, 44.75, 52.0, 78.5,
        )
        row = reopened.daily_row(day)
        assert row is not None
        assert (row["avg_bpm"], row["avg_rmssd"], row["avg_sdnn"], row["high_pct"]) == (
            73.0, 43.0, 50.0, 0.0,
        )
        assert (row["focus_seconds"], row["distract_count"], row["sample_count"]) == (180.0, 2, 2)
        assert row["report_path"] == "报告/合成.html"
        stats = reopened.daily_stats(day)
        assert stats["sample_count"] == 2
        assert stats["avg_bpm"] == pytest.approx(73.0)
        assert stats["max_bpm"] == 74 and stats["min_bpm"] == 72
        assert stats["avg_rmssd"] == pytest.approx(43.0)
        assert stats["avg_sdnn"] == pytest.approx(50.0)
        assert stats["avg_pnn50"] == pytest.approx(25.0)
        assert stats["high_pct"] == pytest.approx(0.0)
        assert stats["focus_seconds"] == 180.0
        assert stats["distract_count"] == 2
        assert stats["report_path"] == "报告/合成.html"

        latest = reopened.latest_session()
        assert latest is not None
        assert latest["id"] == sid and latest["kind"] == "game"
        assert latest["started_at"] == base + 100.0 and latest["ended_at"] == base + 220.0
        assert latest["avg_bpm"] == 75.5
        assert (latest["min_bpm"], latest["max_bpm"], latest["range_bpm"]) == (68, 91, 23)
        assert latest["verdict"] == "合成判定" and latest["report_path"] == "报告/单局.html"
        highlights = reopened.session_highlights(sid)
        assert [(h["ts"], h["bpm"], h["note"]) for h in highlights] == [
            (base + 150.0, 88, "高光一"), (base + 170.0, 92, "高光二"),
        ]
        assert reopened.session_count(day) == 1
    finally:
        reopened.close()
    _assert_tmp_tree(tmp_path)


# ---------------------------------------------------------------------------
# 12. monitor_panel.json
# ---------------------------------------------------------------------------
def test_monitor_panel_json_roundtrip_defaults_and_corrupt_fallback(tmp_path):
    path = _user_file(tmp_path, "monitor_panel.json")
    store = PanelModeStore(path)
    assert store.mode == MODE_SIMPLE

    assert store.set_mode(MODE_WORLD_TREE) == MODE_WORLD_TREE
    raw = path.read_bytes()
    assert raw == '{\n  "mode": "world_tree"\n}'.replace("\n", os.linesep).encode("utf-8")
    assert not raw.endswith(b"\n") and not raw.startswith(b"\xef\xbb\xbf")
    assert PanelModeStore(path).mode == MODE_WORLD_TREE

    assert store.set_mode("bogus") == MODE_SIMPLE
    assert path.read_text(encoding="utf-8") == '{\n  "mode": "simple"\n}'

    # 本 Store 原策略：损坏 JSON 回退默认简洁模式，保留原文件不删除
    path.write_text("{broken", encoding="utf-8")
    bad = PanelModeStore(path)
    assert bad.mode == MODE_SIMPLE
    assert path.read_text(encoding="utf-8") == "{broken"
    assert not (tmp_path / "用户数据" / "monitor_panel.json.bak").exists()
    assert not (tmp_path / "用户数据" / "monitor_panel.json.corrupt").exists()
    _assert_tmp_tree(tmp_path)