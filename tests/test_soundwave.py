"""主界面右侧声波律动：6 种样式绘制、音乐/待机状态、配置读写与主读数区接入。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402

from heartwidget.audio.zone_music import ZoneMusicManager  # noqa: E402
from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui.painters.readout import ReadoutState, SOUNDWAVE_RECT, paint_readout  # noqa: E402
from heartwidget.ui.painters.scene_preview import state_preview_key  # noqa: E402
from heartwidget.ui.painters.soundwave import (  # noqa: E402
    SOUNDWAVE_COUNT,
    SOUNDWAVE_NAMES,
    paint_soundwave,
    soundwave_name,
)


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _wave_image(style: int, playing: bool, t: float = 1.37, size=(168, 48)):
    img = QImage(size[0], size[1], QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor(0, 0, 0, 0))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    paint_soundwave(p, QRectF(4.0, 3.0, size[0] - 8.0, size[1] - 6.0), style, t, playing)
    p.end()
    return img


def _alpha_pixels(img: QImage) -> int:
    n = 0
    for y in range(img.height()):
        for x in range(img.width()):
            if img.pixelColor(x, y).alpha() > 20:
                n += 1
    return n


def _cropped_wave(cfg: BgCfg, playing: bool, style: int | None = None) -> QImage:
    if style is not None:
        cfg.soundwave_style = style
    c = cfg.clone()
    img = QImage(320, 140, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#0a1226"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    st = ReadoutState(hr=87, connected=True, show_data=True, pulse=0.0,
                      status_text="", history=(), music_playing=playing)
    paint_readout(p, 320.0, st, c, 1.37, QColor("#38E8FF"), QColor("#F472B6"))
    p.end()
    r = SOUNDWAVE_RECT.toAlignedRect()
    return img.copy(r)


def test_soundwave_config_roundtrip_clamp_reset(tmp_path):
    cfg = BgCfg()
    assert cfg.soundwave_style == 0
    assert len(cfg.to_lines()) == 73  # 默认配置不新增行，保持 C# 键集合兼容
    assert not any(line.startswith("soundwavestyle=") for line in cfg.to_lines())
    cfg.soundwave_style = 4
    assert "soundwavestyle=4" in cfg.to_lines()
    p = tmp_path / "background.ini"
    cfg.save(p)
    assert BgCfg.load(p).soundwave_style == 4
    p.write_text("soundwavestyle=99\n", encoding="utf-8")
    assert BgCfg.load(p).soundwave_style == 5
    p.write_text("soundwavestyle=-3\n", encoding="utf-8")
    assert BgCfg.load(p).soundwave_style == 0
    cfg.reset_visual_defaults()
    assert cfg.soundwave_style == 0


def test_six_soundwave_styles_are_distinct_and_play_idle_differ(qapp):
    assert SOUNDWAVE_COUNT == 6
    assert soundwave_name(0) == "脉冲律动"
    assert soundwave_name(5) == "双螺旋波"
    assert soundwave_name(99) == "脉冲律动"
    shots: dict[tuple[int, bool], bytes] = {}
    for style in range(SOUNDWAVE_COUNT):
        play = _wave_image(style, True)
        idle = _wave_image(style, False)
        assert _alpha_pixels(play) > 80, f"style {style} playing too sparse"
        assert _alpha_pixels(idle) > 40, f"style {style} idle too sparse"
        play_bytes = play.constBits().tobytes()
        idle_bytes = idle.constBits().tobytes()
        assert play_bytes != idle_bytes, f"style {style} idle and playing must differ"
        shots[(style, True)] = play_bytes
        shots[(style, False)] = idle_bytes
    # 6 种样式两两不同（可视觉区分）
    play_shots = [shots[(i, True)] for i in range(SOUNDWAVE_COUNT)]
    assert len(set(play_shots)) == SOUNDWAVE_COUNT
    # 同一时刻 t 不同帧也不同（不是静态图）
    img_a = _wave_image(0, True, t=0.4)
    img_b = _wave_image(0, True, t=1.1)
    assert img_a.constBits().tobytes() != img_b.constBits().tobytes()


def test_main_readout_wave_reacts_to_music_and_style(qapp):
    cfg = BgCfg()
    idle = _cropped_wave(cfg, False, style=0)
    play = _cropped_wave(cfg, True, style=0)
    assert _alpha_pixels(idle) > 30 and _alpha_pixels(play) > 30
    assert idle.constBits().tobytes() != play.constBits().tobytes()
    other = _cropped_wave(cfg, True, style=2)
    assert play.constBits().tobytes() != other.constBits().tobytes()

    a = BgCfg(); b = BgCfg(); b.soundwave_style = 3
    assert state_preview_key(a, 87, None) != state_preview_key(b, 87, None)


class _FakePlayer:
    def __init__(self):
        self.current_path = None

    def play(self, path, loop=True):
        self.current_path = str(path)
        return True

    def pause(self):
        pass

    def resume(self):
        pass

    def stop(self):
        self.current_path = None

    def close(self):
        self.current_path = None


def test_zone_music_is_playing_tracks_actual_playback(tmp_path):
    root = tmp_path
    d = root / "用户数据" / "音乐" / "过载"
    d.mkdir(parents=True, exist_ok=True)
    (d / "雨爱DJ.mp3").write_bytes(b"fake")
    cfg = BgCfg()
    cfg.zone_music[2] = "音乐\\过载\\雨爱DJ.mp3"
    mgr = ZoneMusicManager(lambda: cfg, root=root, player=_FakePlayer())
    assert mgr.is_playing is False  # 尚未选到曲目
    choice = mgr.select(cfg, 120)
    assert choice is not None and mgr.is_playing is False  # select 只判定，尚未真正播放
    mgr.sync(120, True, immediate=True)
    assert mgr.is_playing is True
    assert mgr.toggle_pause() is True and mgr.is_playing is False  # 暂停时切换为待机特效
    assert mgr.toggle_pause() is False and mgr.is_playing is True
    mgr.stop()
    assert mgr.is_playing is False
    # 非音乐区间不会误判为播放中
    assert mgr.select(cfg, 50) is None and mgr.is_playing is False