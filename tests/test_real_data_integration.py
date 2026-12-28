r"""真实资源与运行环境集成测试：用户配置读写、字体加载、真实音频文件与 Windows MCI 播放。

默认安全隔离：本模块全部测试均需显式设置环境变量
``PULSEHUD_RUN_REAL_DATA_INTEGRATION=1`` 且通过 ``-m real_data`` 显式选中才会执行；
默认 ``pytest`` 不执行本模块，不读取真实用户数据，也不调用真实 MCI 播放设备。
显式独立入口（仅在获得人工授权后使用，PowerShell）：
    $env:PULSEHUD_RUN_REAL_DATA_INTEGRATION = "1"
    .\.venv\Scripts\python.exe -m pytest -m real_data tests/test_real_data_integration.py
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from heartwidget.audio.zone_music import ZoneMusicManager
from heartwidget.config import BgCfg, PositionStore

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REAL_DATA = PROJECT_ROOT / "用户数据"
REAL_MUSIC = REAL_DATA / "音乐"
_REAL_DATA_OPT_IN_ENV = "PULSEHUD_RUN_REAL_DATA_INTEGRATION"
_REAL_DATA_ENABLED = os.environ.get(_REAL_DATA_OPT_IN_ENV) == "1"

pytestmark = [
    pytest.mark.real_data,
    pytest.mark.skipif(
        not _REAL_DATA_ENABLED,
        reason=(
            "真实数据/真实音频集成测试默认跳过；仅在获得人工授权并显式设置 "
            f"{_REAL_DATA_OPT_IN_ENV}=1 后，通过 -m real_data 运行 "
            "tests/test_real_data_integration.py"
        ),
    ),
]


def _parse_ini(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def test_real_background_ini_roundtrip_preserves_every_key(tmp_path):
    src = REAL_DATA / "background.ini"
    if not src.is_file():
        pytest.skip("用户数据/background.ini 不存在")
    raw = _parse_ini(src.read_text(encoding="utf-8"))
    cfg = BgCfg.load(src)
    dst = tmp_path / "background.ini"
    # 用户配置已经是全量快照（每次保存都会显式写入全部参数），写回同样保持全量
    cfg.save(dst, full=True)
    out = _parse_ini(dst.read_text(encoding="utf-8"))
    # 新增的可调参数会在全量快照中显式写出；旧版单开关 framesync 被双开关取代，允许迁移移除
    assert set(out) - set(raw) <= {
        "bgopacity", "brightness", "brightnessscopes",
        "frameon", "framestyle", "framesyncset", "framesyncpanel",
    }
    assert set(raw) - set(out) <= {"framesync"}
    assert out.get("bgopacity") == raw.get("bgopacity", "100")
    assert out.get("brightness") == raw.get("brightness", "100")
    assert out.get("brightnessscopes") == raw.get("brightnessscopes", "7")
    assert out.get("frameon") == raw.get("frameon", "1")
    assert out.get("framestyle") == raw.get("framestyle", "0")
    assert out.get("framesyncset") == ("1" if cfg.frame_sync_settings else "0")
    assert out.get("framesyncpanel") == ("1" if cfg.frame_sync_panel else "0")
    if "framesync" in raw and "framesyncset" not in raw and "framesyncpanel" not in raw:
        legacy_on = raw["framesync"].strip().lower() not in ("0", "false", "")
        assert cfg.frame_sync_settings is legacy_on and cfg.frame_sync_panel is legacy_on
    for key, value in raw.items():
        if key == "framesync":
            continue
        assert out[key] == value


def test_real_position_ini_copy_roundtrip(tmp_path):
    src = REAL_DATA / "position.ini"
    if not src.is_file():
        pytest.skip("用户数据/position.ini 不存在")
    dst = tmp_path / "position.ini"
    dst.write_bytes(src.read_bytes())
    store = PositionStore(dst)
    pos = store.load()
    store.save(pos)
    assert _parse_ini(dst.read_text(encoding="utf-8")) == _parse_ini(src.read_text(encoding="utf-8"))


def test_real_fonts_and_config_are_found():
    from heartwidget import paths

    root = paths.find_app_root()
    assert root == PROJECT_ROOT.resolve()
    assert (paths.data_dir(root) / "background.ini").is_file()
    assert (paths.fonts_dir(root) / "ChakraPetch-Bold.ttf").is_file()


def test_real_zone_music_files_resolve(tmp_path):
    class FakePlayer:
        def __init__(self):
            self.played = []
            self.current_path = None

        def play(self, path, loop=True):
            self.played.append((str(path), loop))
            self.current_path = str(path)
            return True

        def pause(self):
            pass

        def resume(self):
            pass

        def stop(self):
            pass

        def close(self):
            self.current_path = None

    cfg = BgCfg()
    cfg.zone_music = ["", "", "音乐\\过载\\雨爱DJ.mp3", "音乐\\临界\\Borderline.mp2", "音乐\\爆星\\拉海洛之心.mp3"]
    player = FakePlayer()
    mgr = ZoneMusicManager(lambda: cfg, root=PROJECT_ROOT, player=player)
    assert mgr.select(cfg, 119) is None  # 第三档「过载」从 120 起触发
    assert mgr.select(cfg, 120)[1] == REAL_MUSIC / "过载" / "雨爱DJ.mp3"
    assert mgr.select(cfg, 160)[1] == REAL_MUSIC / "临界" / "Borderline.mp2"
    assert mgr.select(cfg, 190)[1] == REAL_MUSIC / "爆星" / "拉海洛之心.mp3"
    assert mgr.select(cfg, 50) is None
    mgr.sync(160, True, immediate=True)
    assert player.played and player.played[-1][0].endswith("Borderline.mp2")


@pytest.mark.skipif(os.name != "nt", reason="MCI 仅 Windows")
def test_real_mci_play_pause_resume_stop_all_tracks():
    from heartwidget.audio.mci import MciPlayer, _get_winmm

    tracks = [REAL_MUSIC / "过载" / "雨爱DJ.mp3", REAL_MUSIC / "临界" / "Borderline.mp2", REAL_MUSIC / "爆星" / "拉海洛之心.mp3"]
    missing = [str(t) for t in tracks if not t.is_file()]
    if missing:
        pytest.skip(f"缺少音乐文件：{missing}")
    player = MciPlayer("heartwidget_selftest")
    winmm = _get_winmm()
    assert winmm is not None
    try:
        for track in tracks:
            assert player.play(track, loop=False), f"MCI 打不开 {track.name}"
            assert player.current_path == str(track)
            if winmm is not None:
                winmm.send("setaudio heartwidget_selftest volume to 1")  # 测试时几乎静音
            time.sleep(0.05)
            player.pause()
            player.resume()
            player.stop()
            # stop 等同于原版 StopBgm：停止并关闭别名、清空当前曲目，避免停播后状态仍显示“播放中”
            assert player.current_path is None
            player.close()
            assert player.current_path is None
    finally:
        player.close()


def test_theme_fonts_loaded_include_chakra():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtWidgets import QApplication

    from heartwidget.ui.theme import ensure_fonts, make_font

    app = QApplication.instance() or QApplication([])
    ensure_fonts()
    families = set(QFontDatabase.families())
    assert "Chakra Petch" in families
    assert "Microsoft YaHei" in families or "Microsoft YaHei UI" in families
    for style in range(6):
        f = make_font(20, style, bold=True)
        assert f.pixelSize() == 20
        assert len(f.families()) >= 2