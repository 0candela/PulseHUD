"""SoundWaveSettingsDialog / MusicLogicDialog 纯容器底板 Token 专项回归（第四阶段 J）。

覆盖：
  · 两个窗口真实路径/类名、SettingsDialog / MainWindow / application 调用关系与音频依赖；
  · SoundWaveSettingsDialog：6 张声波样式卡外框接入 card / selected / hover Token，
    实时预览画布、LIVE WAVE 标记、7 路 paint_soundwave 调用、状态切换 chips、文字语义色、
    选中角标、60ms 定时器、点击/悬停/拖动/Esc/配置草稿与回调保持不变；
  · MusicLogicDialog：内容卡纯容器底板接入 card Token，标题/分隔线/chip/文字/底部状态原样，
    _zone_music.toggle_pause()/current_path/paused、隐藏兼容控件、400ms 定时器、
    点击 chip / 内容卡下缘切换、拖动/Esc/关闭释放保持不变；
  · 四种真实 Aux 主题渲染与容器像素、preview/commit/cancel、已打开窗口刷新、新窗口继承、
    windowOpacity()==1.0；布局、尺寸、命中热区指纹不变；
  · 模拟音频管理器下的暂停/继续/曲目路径读取、配置读写/重新加载、音乐文件与配置不被窗口修改；
  · 未创建第二套主题管理器/Token 系统，未修改冻结文件、18 个已验收窗口、共享音频/绘制器与全局 QSS。
"""

from __future__ import annotations

import hashlib
import inspect
import os
import types
import warnings
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import (  # noqa: E402
    QBuffer, QByteArray, QEvent, QIODevice, QPoint, QPointF, QRectF, Qt,
)
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from heartwidget.audio.zone_music import ZoneMusicManager  # noqa: E402
from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import (  # noqa: E402
    AuxThemeManager, build_aux_tokens, current_tokens, is_aux_window, set_active_manager,
)
from heartwidget.ui.dialogs import music_logic_dialog as mld  # noqa: E402
from heartwidget.ui.dialogs import music_logic_dialog  # noqa: E402
from heartwidget.ui.dialogs import soundwave_dialog as swd  # noqa: E402
from heartwidget.ui.dialogs import soundwave_dialog  # noqa: E402
from heartwidget.ui.dialogs.music_logic_dialog import MusicLogicDialog  # noqa: E402
from heartwidget.ui.dialogs.soundwave_dialog import SoundWaveSettingsDialog  # noqa: E402
from heartwidget.ui.painters import soundwave as soundwave_painter  # noqa: E402
from heartwidget.ui.painters.soundwave import SOUNDWAVE_COUNT, soundwave_name  # noqa: E402
from heartwidget.ui.theme import ensure_fonts  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TRACK = r"C:\Synthetic\Music\overload\sample_track.mp3"

THEME_CONFIGS = {
    "glass": AuxAppearanceConfig().apply_style("glass"),
    "dark": AuxAppearanceConfig().apply_style("dark"),
    "light": AuxAppearanceConfig().apply_style("light"),
    "custom": AuxAppearanceConfig(
        style="custom", bg_color="#4A3B66", bg_opacity=90,
        border_color="#9E8CC7", border_opacity=55,
    ),
}

SOUNDWAVE_AFTER_HASH = {
    "soundwave_glass_playing_style0": "ce81fac4af8e886696d951b466a0db7e90c859a58e879b715fd31cb6ca871816",
    "soundwave_dark_playing_style0": "294bef18dcfe141aba5dd939147838dad9622d2021b27ebc4878328b870123de",
    "soundwave_light_playing_style0": "49bd19490100b2e298e8a1a7a68f5274b289b8aacfa84166911bbeb541970f08",
    "soundwave_custom_playing_style0": "44cc395ef70b2a5faba8468e54a8c9d4a1b2709ad9a9cd9c836a47a9d093d1f2",
    "soundwave_glass_idle_style3": "a08ed01bbcc721bc86308fe649720c406a5b765b3e0e2bff265f585f3865586e",
    "soundwave_glass_selected_style5": "f0654979cd02d93d714d43e50d5c763d101a4a283479dc2c9d86d3e1055db2d1",
    "soundwave_glass_hover_card2": "12d52f2916cb294a252ef911b46a6c7401ba0a326a1492ac5678b76432bbbb45",
    "soundwave_glass_hover_chip_music": "c91b6c24b3439b3414bb095bbbbe9c192db2a36dc23a9ca5ee8a26c53293e782",
    "soundwave_glass_hover_close": "c13cffd91563baa6acce480c4e0862e704365e3b35e55e5571a36e331d91e37f",
}

MUSIC_AFTER_HASH = {
    "music_glass_playing_track": "fa9352c12a0376a747a47ccc79245ad3369f96aeeb6d03f25217adf9932535fe",
    "music_dark_playing_track": "076d0cd6173400e087404667d6ab82388a4b7baa10b89cb4c4a2c1651d15a2ca",
    "music_light_playing_track": "48af30774ba8060bb9e71e70e8e269a6e42b8202c40735e8552c818d90558863",
    "music_custom_playing_track": "271bfe51c816d469a65ea64b56ed6611ef74317bfcff9237e63f1df3481b529d",
    "music_glass_idle_no_music": "e35a0fcdfe53829cc5d44ad1fd1c509e99be62fc22108c1913ff80d8a2359a22",
    "music_glass_hover_close_playing": "4eeaeed76900961eb55d16ff2dd012bdf7c1a00b0c544d04c50be10fff9a9525",
}

SOUNDWAVE_CONTAINER_PIXEL = {
    "glass": (34, 60, 77, 232),
    "dark": (25, 49, 61, 213),
    "light": (96, 121, 136, 240),
    "custom": (71, 76, 118, 232),
}

MUSIC_CONTAINER_PIXEL = {
    "glass": (30, 38, 54, 232),
    "dark": (18, 24, 34, 212),
    "light": (89, 99, 113, 239),
    "custom": (65, 52, 93, 232),
}

SOUNDWAVE_HIT_SHA = "5f1d34641f6d102882db1c7facc6f9f57dd4622017611f8a6c5ccf7450dbd322"
MUSIC_HIT_SHA = "e2fb3e45b631cf18356bf8e6b6bef7d629055f3c3d5ebafec459f07085325e4f"

TARGET_SHA256 = {
    "heartwidget/ui/dialogs/soundwave_dialog.py": "fecb8d5eeee7661f8b6b1e7f74bc72e37f51bcb0f52ab04cb526fb3fb46e4adb",
    "heartwidget/ui/dialogs/music_logic_dialog.py": "92dd30b4a4ee52ca1758db9c8acd94103262c5cdbc2b60803241dfd7663ef0fd",
}

FROZEN_SHA256 = {
    # 共享主题与绘制基础设施（必须冻结）
    "heartwidget/ui/aux_theme.py": "044ffc33f602736e8a96c7f2d27c0bfd5e6c7208216f013c409a318ad2e2c736",
    "heartwidget/ui/dialogs/holo_paint.py": "d40a8bd7fd4b67489dc68045268fd6d7fd99187644c935d6d065760b2aad49b7",
    "heartwidget/ui/dialogs/hud_paint.py": "a72a71cd73c9d04d4112f78afe8836e15b486ccd160372fbfe12985254dbea01",
    "heartwidget/ui/dialogs/cyber_frame.py": "219ee5845164f9b69bdbc793a17130f0bc123d2647cf1099481e849b4858ad61",
    "heartwidget/ui/dialogs/hud_shell.py": "6805e2ddc1f23bdf5e813a77bac428a84be79fa3d349bb26afae4b217e19c9f9",
    "heartwidget/ui/painters/primitives.py": "55199a1ff90e3d355a7386eea2fb0951cc08664ab7f5c1a2694b611c02b5fb67",
    "heartwidget/ui/painters/background.py": "61a3d7839df408babe10eb595637182f158e52c3344acea2fe14259adfde29ab",
    # 共享音频与声波绘制器（必须冻结）
    "heartwidget/ui/painters/soundwave.py": "c4b0de832a1337fb23b0dd28576540de19ab5d9e504a199718d1867aee69ecf4",
    "heartwidget/audio/zone_music.py": "3c3e3848d81b3b12e86d45f144b337a7cfa178b48dbcce54f35b1280e5489e13",
    "heartwidget/audio/mci.py": "ef31b4807b16bee601dbcf2ce8be7c3770c4f1ffe63e75cc6921a8255997ef21",
    # 全局 QSS / 主题 / 已验收 18 窗口（必须冻结）
    "heartwidget/ui/styles.py": "5a2f215d8277652160be149f14704fb2464c0132ad7b4204b692b01da7b2393f",
    "heartwidget/ui/theme.py": "b76c7602c6a5955dd2e7d7e1b042bf8580e1ce799fdabc2e7e3db698267cdac0",
    "heartwidget/ui/dialogs/settings_dialog.py": "761aade2af0ae819cea7deb087063123f9f94e10766ec46a31c3f52ed4fbc780",
    "heartwidget/ui/dialogs/mode_center_dialog.py": "1eea4fbdd688fc5dfdafc0f4916d925c0ce819c1a10aec71a4a9ae84b3bed726",
    "heartwidget/ui/dialogs/feature_showcase_dialog.py": "d7611ad7f7d511aefd0db5504bd5f61fdb2c6521c2b71443343b11d7a75134e3",
    "heartwidget/ui/dialogs/hrv_info_dialog.py": "8658b0c5b4f3ba32f35820dfa75d762f9224eea77deff33a7330fa037d57030e",
    "heartwidget/ui/dialogs/activity_detect_dialog.py": "1f574526a5e3f21db6e1e46bad3477313f18ed5adeb35740cdb0ad529023bfeb",
    "heartwidget/ui/dialogs/sedentary_dialog.py": "8366dd556c9b38341e3e353fe6a8dc303d079ca8afc451bb0c7efd0f775a056e",
    "heartwidget/ui/dialogs/counter_attack_dialog.py": "b6609dfb4fc97fa208606c6efe3d6ee6e813bf35e0de9a0b81d7d53456ebf95d",
    "heartwidget/ui/dialogs/human_test_dialog.py": "0eb52ad8ac18955fadd722c3a052b4037d090e86a7d963c0380931c153a7d38f",
    "heartwidget/ui/dialogs/breathing_relax_dialog.py": "7f5c524be6a757a9ea47e3fd1495faa449a45f3cd1aa815ac980f9df0c63dc86",
    "heartwidget/ui/dialogs/horror_mode_dialog.py": "3567bdf8cf37b28a9eba6b335f17fcbb9ae68366df841c44e9c91e6f68ef094a",
    "heartwidget/ui/dialogs/world_tree_core_dialog.py": "931b168b37459589cbc34a8d84a3e822597b29b60828ef9ff7d1c444e377d4f9",
    "heartwidget/ui/glb_preview.py": "9dd7e3b2c41e1f99a57c9e8e6954f745df5bfd049be64f98f0bc93f9bb4e1ec5",
    "heartwidget/ui/dialogs/close_dialog.py": "f1ee3d4317b1b86bc07535b364f17ff76673b5a2474c608e8154b69679bda541",
    "heartwidget/ui/dialogs/feature_bundle_dialog.py": "a3f483535093da2b1eef24567737d5caa97399311e8bf6e8140e9f4cb3f2463d",
    "heartwidget/ui/dialogs/feature_info_dialog.py": "819518da60079776af1a719eb288839bf37998f655f5d10ba0a90ed16de0edd3",
    "heartwidget/ui/dialogs/feature_settings_dialog.py": "7c043f1be74817bc3dbd02228af41624785464cad795d2906bcdb6d31330b9cd",
    "heartwidget/ui/dialogs/module_settings_dialog.py": "647ae090626af7be50968fb1a0a712a3a0f04190d2a14c1c5696dd3d75013cb1",
    "heartwidget/ui/dialogs/soul_sync_dialog.py": "bb11b440ea596c70f88ab5afa5d7d61682bd32a084bc776a6879e978b2407a4f",
    "heartwidget/ui/main_window.py": "1779060283d6452150209b7d85a9420ed2b6346a0ae232b7bc90f31b49dceac2",
}


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    ensure_fonts()
    yield app


@pytest.fixture()
def isolated_manager(tmp_path):
    prev = aux_theme._global_manager
    mgr = AuxThemeManager(AuxAppearanceStore(tmp_path / "aux_appearance.json"))
    set_active_manager(mgr)
    try:
        yield mgr
    finally:
        mgr.cancel_preview()
        set_active_manager(prev)


class FakeMusic:
    def __init__(self, cur=None, paused: bool = False) -> None:
        self.current_path = cur
        self.paused = bool(paused)
        self.toggle_calls = 0

    def toggle_pause(self):
        self.toggle_calls += 1
        self.paused = not self.paused
        return self.paused


class FakeWindow:
    def __init__(self, cfg: BgCfg, mgr: FakeMusic) -> None:
        self.cfg = cfg
        self._zone_music = mgr

    def toggle_zone_music_pause(self) -> None:
        self._zone_music.toggle_pause()

    def zone_music_status(self):
        mgr = self._zone_music
        return (bool(getattr(mgr, "is_playing", bool(mgr.current_path))), bool(mgr.paused), mgr.current_path)


class FakePlayer:
    def __init__(self) -> None:
        self.current_path = None
        self.play_calls: list[tuple[str, bool]] = []
        self.pause_calls = 0
        self.resume_calls = 0
        self.stop_calls = 0
        self.close_calls = 0

    def play(self, path, loop=True):
        self.current_path = str(path)
        self.play_calls.append((str(path), bool(loop)))
        return True

    def pause(self):
        self.pause_calls += 1

    def resume(self):
        self.resume_calls += 1

    def stop(self):
        self.stop_calls += 1
        self.current_path = None

    def close(self):
        self.close_calls += 1
        self.current_path = None


def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_sw(style: int = 0, playing: bool = True, hot: int = 0, *, cfg=None,
             on_changed=None) -> SoundWaveSettingsDialog:
    if cfg is None:
        cfg = BgCfg()
    cfg.soundwave_style = int(style)
    dlg = SoundWaveSettingsDialog(None, cfg=cfg, on_changed=on_changed)
    dlg._preview_playing = bool(playing)
    dlg._hot_hit = int(hot)
    return dlg


def _make_music(*, music: bool = True, cur=None, paused: bool = False,
                hotkey: str = "Ctrl+Alt+P", hot: bool = False, hot_close: bool = False,
                window=None):
    if window is None:
        cfg = BgCfg()
        cfg.music = bool(music)
        cfg.hotkey = hotkey
        mgr = FakeMusic(cur, paused)
        window = FakeWindow(cfg, mgr)
    dlg = MusicLogicDialog(None, window)
    dlg._hot = bool(hot)
    dlg._hot_close = bool(hot_close)
    dlg.update()
    return dlg


def _send_mouse_move(widget, pos: QPoint) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        ev = QMouseEvent(QEvent.MouseMove, QPointF(pos), Qt.NoButton, Qt.NoButton, Qt.NoModifier)
    QApplication.sendEvent(widget, ev)


def _stop_dialog(dlg) -> None:
    try:
        dlg._timer.stop()
    except Exception:
        pass
    dlg.close()


def _render_sw(dlg: SoundWaveSettingsDialog, t: float = 1.25) -> QImage:
    old_time = swd.time
    swd.time = types.SimpleNamespace(monotonic=lambda: 100.0)
    dlg._t0 = 100.0 - t
    try:
        img = QImage(int(swd.MW), int(swd.MH), QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        dlg.render(p, QPoint(0, 0))
        p.end()
    finally:
        swd.time = old_time
    return img


def _render_music(dlg: MusicLogicDialog) -> QImage:
    img = QImage(int(mld._W), int(mld._H), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    dlg.render(p, QPoint(0, 0))
    p.end()
    return img


def _digest(img: QImage) -> str:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return hashlib.sha256(bytes(ba)).hexdigest()


def _px(img: QImage, x: int, y: int) -> tuple[int, int, int, int]:
    return tuple(img.pixelColor(x, y).getRgb())


def _rr(r: QRectF) -> list[float]:
    return [round(float(r.x()), 3), round(float(r.y()), 3),
            round(float(r.width()), 3), round(float(r.height()), 3)]


def _spy_panels(mod, monkeypatch) -> list[dict]:
    orig = mod.draw_aux_panel
    calls: list[dict] = []

    def spy(p, rect, **kw):
        accent = kw.get("accent")
        calls.append({
            "role": str(kw.get("role", "card")),
            "rect": QRectF(rect),
            "radius": kw.get("radius"),
            "border": bool(kw.get("border", True)),
            "selected": bool(kw.get("selected", False)),
            "hover": bool(kw.get("hover", False)),
            "disabled": bool(kw.get("disabled", False)),
            "glow": bool(kw.get("glow", False)),
            "accent": list(QColor(accent).getRgb()) if accent is not None else None,
            "tokens": kw.get("tokens"),
        })
        return orig(p, rect, **kw)

    monkeypatch.setattr(mod, "draw_aux_panel", spy)
    return calls


def _spy_waves(monkeypatch) -> list[dict]:
    orig = swd.paint_soundwave
    calls: list[dict] = []

    def spy(p, rect, style, t, playing, **kw):
        calls.append({
            "rect": QRectF(rect), "style": int(style), "t": round(float(t), 6),
            "playing": bool(playing), "opacity": round(float(kw.get("opacity", 1.0)), 4),
        })
        return orig(p, rect, style, t, playing, **kw)

    monkeypatch.setattr(swd, "paint_soundwave", spy)
    return calls


def _trace_texts(mod, dlg, w: float, h: float, *, soundwave: bool = False) -> list[dict]:
    img = QImage(int(w), int(h), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    records: list[dict] = []
    orig = mod.draw_text

    def spy(p, rect, text, px_size, color, **kw):
        col = color.getRgb() if isinstance(color, QColor) else None
        records.append({
            "text": str(text), "rect": _rr(QRectF(rect)), "px": px_size,
            "color": list(col) if col is not None else None,
            "bold": bool(kw.get("bold", False)),
            "elide": bool(kw.get("elide", False)),
        })
        return orig(p, rect, text, px_size, color, **kw)

    old_time = swd.time if soundwave else None
    module_draw = mod.draw_text
    mod.draw_text = spy
    if soundwave:
        swd.time = types.SimpleNamespace(monotonic=lambda: 100.0)
        dlg._t0 = 98.75
    try:
        dlg.render(painter, QPoint(0, 0))
    finally:
        mod.draw_text = module_draw
        if soundwave:
            swd.time = old_time
        painter.end()
    return records


def _trace_chips(mod, dlg, w: float, h: float, *, soundwave: bool = False) -> list[dict]:
    img = QImage(int(w), int(h), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    records: list[dict] = []
    orig = mod.draw_chip

    def spy(p, rect, text, active, hot=False, **kw):
        records.append({
            "text": str(text), "rect": _rr(QRectF(rect)),
            "active": bool(active), "hot": bool(hot),
        })
        return orig(p, rect, text, active, hot, **kw)

    old_time = swd.time if soundwave else None
    module_chip = mod.draw_chip
    mod.draw_chip = spy
    if soundwave:
        swd.time = types.SimpleNamespace(monotonic=lambda: 100.0)
        dlg._t0 = 98.75
    try:
        dlg.render(painter, QPoint(0, 0))
    finally:
        mod.draw_chip = module_chip
        if soundwave:
            swd.time = old_time
        painter.end()
    return records


def _sw_hit_sha(dlg: SoundWaveSettingsDialog, step: int = 4) -> str:
    digest = hashlib.sha256()
    labels: dict[str, int] = {}
    for y in range(0, int(swd.MH), step):
        for x in range(0, int(swd.MW), step):
            pos = QPointF(float(x), float(y))
            key = dlg._hit_test(pos)
            if not key and pos.y() < 44.0:
                key = "drag"
            if key:
                key = str(key)
                labels[key] = labels.get(key, 0) + 1
                digest.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        digest.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return digest.hexdigest()


def _music_hit_key(dlg: MusicLogicDialog, pos: QPointF) -> str:
    if dlg._close_rect().contains(pos):
        return "99"
    if QRectF(44, 165, 122, 24).contains(pos) or (
        QRectF(26, 80, 420, 136).contains(pos) and pos.y() > 156
    ):
        return "1"
    return "drag"


def _music_hit_sha(dlg: MusicLogicDialog, step: int = 4) -> str:
    digest = hashlib.sha256()
    labels: dict[str, int] = {}
    for y in range(0, int(mld._H), step):
        for x in range(0, int(mld._W), step):
            key = _music_hit_key(dlg, QPointF(float(x), float(y)))
            labels[key] = labels.get(key, 0) + 1
            digest.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        digest.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return digest.hexdigest()


# ----------------------------------------------------------------------
# 1. 真实路径 / 类 / 调用关系 / 音频业务依赖
# ----------------------------------------------------------------------
def test_real_paths_classes_and_call_sites():
    assert Path(swd.__file__).resolve() == ROOT / "heartwidget/ui/dialogs/soundwave_dialog.py"
    assert Path(mld.__file__).resolve() == ROOT / "heartwidget/ui/dialogs/music_logic_dialog.py"
    assert issubclass(SoundWaveSettingsDialog, QDialog)
    assert issubclass(MusicLogicDialog, QDialog)
    assert swd.SoundWaveSettingsDialog is SoundWaveSettingsDialog
    assert mld.MusicLogicDialog is MusicLogicDialog

    sd_src = (ROOT / "heartwidget/ui/dialogs/settings_dialog.py").read_text(encoding="utf-8")
    assert "from .soundwave_dialog import SoundWaveSettingsDialog" in sd_src
    assert "dlg = SoundWaveSettingsDialog(" in sd_src
    assert "on_changed=self._emit" in sd_src
    assert "def _open_music_logic(self)" in sd_src
    assert 'getattr(self.window, "open_music_logic", None)' in sd_src

    wc_src = (ROOT / "heartwidget/application/window_coordinator.py").read_text(encoding="utf-8")
    assert "from ..ui.dialogs.music_logic_dialog import MusicLogicDialog" in wc_src
    assert "dlg = MusicLogicDialog(window, window)" in wc_src
    bootstrap_src = (ROOT / "heartwidget/application/bootstrap.py").read_text(encoding="utf-8")
    assert "on_open_music_logic=open_music_logic" in bootstrap_src
    assert "on_close_music_logic=close_music_logic" in bootstrap_src

    mw_src = (ROOT / "heartwidget/ui/main_window.py").read_text(encoding="utf-8")
    assert "音乐播放逻辑…" in mw_src
    assert "self._on_open_music_logic()" in mw_src

    sw_src = Path(swd.__file__).read_text(encoding="utf-8")
    ml_src = Path(mld.__file__).read_text(encoding="utf-8")
    # 音频/声波依赖保持只读调用，不拥有音频管理器或音频设备
    assert "from ..painters.soundwave import" in sw_src
    assert "paint_soundwave(" in sw_src
    assert "ZoneMusicManager(" not in sw_src + ml_src
    assert "QMediaPlayer" not in sw_src + ml_src
    assert "QAudioOutput" not in sw_src + ml_src
    # 两个窗口都没有音量控件或音乐文件选择控件（音量/选曲由设置页与区间音乐模块负责）
    assert "QSlider" not in sw_src + ml_src
    assert "QLineEdit" not in sw_src + ml_src
    assert "音量" not in sw_src + ml_src
    assert "class MusicLogicDialog" in ml_src
    assert "self.window.toggle_zone_music_pause()" in ml_src
    assert "self.window.zone_music_status()" in ml_src
    assert "cfg.hotkey" in ml_src and "cfg.music" in ml_src


# ----------------------------------------------------------------------
# 2. 架构：接入现有 Token，无第二套主题/Token 系统，冻结文件未改
# ----------------------------------------------------------------------
def test_single_theme_and_token_architecture_and_frozen_files():
    sw_src = inspect.getsource(swd)
    ml_src = inspect.getsource(mld)
    for src in (sw_src, ml_src):
        assert "from ..aux_theme import current_tokens, draw_aux_panel" in src
        assert "AuxThemeManager(" not in src
        assert "build_aux_tokens" not in src
        assert "class AuxVisualTokens" not in src
        assert "class AuxThemeManager" not in src
        assert "setStyleSheet" not in src
    assert swd.current_tokens is aux_theme.current_tokens
    assert swd.draw_aux_panel is aux_theme.draw_aux_panel
    assert mld.current_tokens is aux_theme.current_tokens
    assert mld.draw_aux_panel is aux_theme.draw_aux_panel

    definition_hits = []
    for path in (ROOT / "heartwidget").rglob("*.py"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        if "class AuxThemeManager" in text or "class AuxVisualTokens" in text:
            definition_hits.append(path.relative_to(ROOT).as_posix())
    assert definition_hits == ["heartwidget/ui/aux_theme.py"]

    for rel, expected in FROZEN_SHA256.items():
        assert _sha_file(ROOT / rel) == expected, rel
    for rel, expected in TARGET_SHA256.items():
        assert _sha_file(ROOT / rel) == expected, rel


# ----------------------------------------------------------------------
# 3. SoundWave 容器 Token 与内容保护
# ----------------------------------------------------------------------
def test_soundwave_container_uses_tokens_and_content_untouched(qapp, isolated_manager, monkeypatch):
    panels = _spy_panels(swd, monkeypatch)
    waves = _spy_waves(monkeypatch)
    dlg = _make_sw(style=2, playing=True, hot=13)
    try:
        img = _render_sw(dlg)
    finally:
        _stop_dialog(dlg)
    assert img.size().width() == 620 and img.size().height() == 520
    tk = current_tokens()

    # 仅 6 张样式卡外框进入 draw_aux_panel，预览框不被容器化替换
    assert len(panels) == SOUNDWAVE_COUNT == 6
    for i, call in enumerate(panels):
        assert call["rect"] == swd.card_rect(i)
        assert call["role"] == "card"
        assert call["radius"] == 11.0
        assert call["selected"] is (i == 2)
        assert call["hover"] is (i == 3)
        assert call["disabled"] is False
        assert call["glow"] is False
        assert call["accent"] is None
        assert call["border"] is True
        assert call["tokens"] is tk
        assert not call["rect"].intersects(swd.preview_rect())
    assert current_tokens() is tk and tk.style == "glass"

    # 实时音频可视化调用保持 1 个大预览 + 6 张卡片，参数完全一致
    assert len(waves) == 1 + SOUNDWAVE_COUNT
    preview = waves[0]
    assert preview["rect"] == swd.preview_rect().adjusted(12.0, 8.0, -12.0, -8.0)
    assert preview["style"] == 2 and preview["playing"] is True and preview["opacity"] == 1.0
    assert preview["t"] == 1.25
    for i, call in enumerate(waves[1:]):
        r = swd.card_rect(i)
        assert call["rect"] == QRectF(r.x() + 10.0, r.y() + 7.0,
                                      r.width() - 20.0, r.height() - 31.0)
        assert call["style"] == i
        assert call["t"] == round(1.25 + i * 0.37, 6)
        assert call["playing"] is True
        assert call["opacity"] == (1.0 if i == 2 else 0.9)

    # 文字层级与语义色保持原样
    dlg2 = _make_sw(style=0, playing=True, hot=12)
    try:
        texts = _trace_texts(swd, dlg2, swd.MW, swd.MH, soundwave=True)
    finally:
        _stop_dialog(dlg2)
    expected_texts = [
        ("HOLO // SOUNDWAVE", [134, 156, 192, 255], False),
        ("当前：脉冲律动 · 音乐律动中", [142, 174, 208, 255], False),
        ("LIVE WAVE", [128, 214, 244, 190], True),
        ("音乐播放时律动 · 无音乐待机特效", [132, 158, 192, 255], False),
        ("点击下方卡片切换样式，主界面与预览即时生效", [128, 150, 184, 255], False),
        ("脉冲律动", [238, 248, 255, 255], True),
        ("流光正弦", [176, 200, 230, 255], False),
        ("环形涟漪", [176, 200, 230, 255], False),
        ("机甲频谱", [176, 200, 230, 255], False),
        ("星点律动", [176, 200, 230, 255], False),
        ("双螺旋波", [176, 200, 230, 255], False),
    ]
    assert [(t["text"], t["color"], t["bold"]) for t in texts] == expected_texts

    content_src = inspect.getsource(swd.SoundWaveSettingsDialog._paint_content)
    assert "p.fillRect(pr, rgb(6, 12, 24, 78))" in content_src
    assert "paint_soundwave(p, inner, cur, t, self._preview_playing)" in content_src
    assert "QPen(rgb(255, 255, 255, 30), 1.0)" in content_src
    assert '"LIVE WAVE"' in content_src
    card_src = inspect.getsource(swd.SoundWaveSettingsDialog._paint_card)
    assert "draw_aux_panel(" in card_src
    assert "paint_soundwave(p, wave_rect, i, t + i * 0.37, self._preview_playing" in card_src
    assert "rgb(110, 150, 210, 46)" in card_src       # 分隔线
    assert "rgb(238, 248, 255)" in card_src            # 选中文字
    assert "rgb(176, 200, 230)" in card_src            # 未选中文字
    assert "rgb(56, 232, 255, 60)" in card_src         # 选中角标外圈
    assert "rgb(125, 249, 255, 245)" in card_src       # 选中角标内点
    assert "rgb(10, 16, 30" not in card_src
    assert "rgb(56, 232, 255, 14)" not in card_src
    assert "rgb(120, 232, 255, 156)" not in card_src
    assert "rgb(255, 255, 255, 26)" not in card_src


# ----------------------------------------------------------------------
# 4. MusicLogic 容器 Token 与内容保护
# ----------------------------------------------------------------------
def test_musiclogic_container_uses_tokens_and_content_untouched(qapp, isolated_manager, monkeypatch):
    panels = _spy_panels(mld, monkeypatch)
    dlg = _make_music(cur=TRACK, paused=False)
    try:
        img = _render_music(dlg)
    finally:
        _stop_dialog(dlg)
    assert img.size().width() == 472 and img.size().height() == 272
    tk = current_tokens()
    assert len(panels) == 1
    call = panels[0]
    assert call["rect"] == QRectF(24, 82, 424, 134)
    assert call["role"] == "card"
    assert call["radius"] == 12.0
    assert call["selected"] is False and call["hover"] is False
    assert call["disabled"] is False and call["glow"] is False
    assert call["accent"] is None and call["border"] is True
    assert call["tokens"] is tk

    dlg2 = _make_music(cur=TRACK, paused=False, hot=True)
    try:
        texts = _trace_texts(mld, dlg2, mld._W, mld._H)
        chips = _trace_chips(mld, dlg2, mld._W, mld._H)
    finally:
        _stop_dialog(dlg2)
    expected_texts = [
        ("HOLO // MUSIC LOGIC", [148, 170, 200, 200], False),
        ("音乐播放逻辑配置", [238, 246, 255, 255], True),
        ("此窗口用于设置各心率档位音乐的播放逻辑。", [164, 188, 218, 255], False),
        ("切歌方式、淡入淡出、跨档衔接等规则后续在此接入。", [164, 188, 218, 255], False),
        ("各档位「循环」开关已接入区间音乐", [150, 180, 214, 255], False),
        ("后续逻辑确定后将在此窗口继续扩展", [126, 150, 180, 255], False),
        ("当前曲目：sample_track.mp3", [136, 176, 200, 255], False),
    ]
    assert [(t["text"], t["color"], t["bold"]) for t in texts] == expected_texts
    assert chips == [{
        "text": "功能入口已就绪", "rect": [42.0, 164.0, 116.0, 24.0],
        "active": True, "hot": True,
    }]

    src = inspect.getsource(mld.MusicLogicDialog.paintEvent)
    assert "draw_aux_panel(p, card, role=\"card\", radius=12.0, tokens=current_tokens())" in src
    assert "rgb(10, 16, 30, 34)" not in src
    assert "rgb(255, 255, 255, 26)" not in src
    assert "rounded_path(card" not in src
    assert "QColor(255, 255, 255, 34)" in src              # 发丝分隔线
    assert "draw_chip(p, QRectF(42, 164, 116, 24), \"功能入口已就绪\", True, self._hot)" in src
    assert "self._status.text().splitlines()[0]" in src


# ----------------------------------------------------------------------
# 5. 四种真实主题渲染 + 容器像素由 Token 驱动
# ----------------------------------------------------------------------
def test_four_themes_render_and_container_pixels_driven_by_tokens(qapp, isolated_manager):
    mgr = isolated_manager
    sw_hashes = {}
    ml_hashes = {}
    sw_pixels = {}
    ml_pixels = {}
    for theme, cfg in THEME_CONFIGS.items():
        mgr.preview(cfg)
        tk = current_tokens()
        expected_tk = build_aux_tokens(cfg)
        assert tk == expected_tk
        sw = _make_sw(style=0, playing=True)
        ml = _make_music(cur=TRACK, paused=False)
        try:
            sw_img = _render_sw(sw)
            ml_img = _render_music(ml)
            assert sw.windowOpacity() == 1.0 and ml.windowOpacity() == 1.0
        finally:
            _stop_dialog(sw)
            _stop_dialog(ml)
        sw_hashes[theme] = _digest(sw_img)
        ml_hashes[theme] = _digest(ml_img)
        sw_pixels[theme] = _px(sw_img, 32, 280)
        ml_pixels[theme] = _px(ml_img, 280, 200)
        assert sw_hashes[theme] == SOUNDWAVE_AFTER_HASH[f"soundwave_{theme}_playing_style0"]
        assert ml_hashes[theme] == MUSIC_AFTER_HASH[f"music_{theme}_playing_track"]
        assert sw_pixels[theme] == SOUNDWAVE_CONTAINER_PIXEL[theme]
        assert ml_pixels[theme] == MUSIC_CONTAINER_PIXEL[theme]
        assert sw_img.size().width() == 620 and ml_img.size().width() == 472

    assert len(set(sw_hashes.values())) == 4
    assert len(set(ml_hashes.values())) == 4
    assert len(set(sw_pixels.values())) == 4
    assert len(set(ml_pixels.values())) == 4

    # 玻璃主题补充状态（选中/悬停/空闲/芯片悬停/关闭悬停）
    mgr.preview(THEME_CONFIGS["glass"])
    extra_states = [
        ("soundwave_glass_idle_style3", "sw", dict(style=3, playing=False)),
        ("soundwave_glass_selected_style5", "sw", dict(style=5, playing=True)),
        ("soundwave_glass_hover_card2", "sw", dict(style=0, playing=True, hot=12)),
        ("soundwave_glass_hover_chip_music", "sw", dict(style=0, playing=False, hot=1)),
        ("soundwave_glass_hover_close", "sw", dict(style=0, playing=True, hot=99)),
        ("music_glass_idle_no_music", "ml", dict(cur=None, paused=False)),
        ("music_glass_hover_close_playing", "ml", dict(cur=TRACK, paused=False, hot_close=True)),
    ]
    for key, kind, kwargs in extra_states:
        if kind == "sw":
            d = _make_sw(**kwargs)
            try:
                dig = _digest(_render_sw(d))
            finally:
                _stop_dialog(d)
            assert dig == SOUNDWAVE_AFTER_HASH[key], key
        else:
            d = _make_music(**kwargs)
            try:
                dig = _digest(_render_music(d))
            finally:
                _stop_dialog(d)
            assert dig == MUSIC_AFTER_HASH[key], key


# ----------------------------------------------------------------------
# 6. preview / commit / cancel、已打开窗口刷新、新窗口继承、透明度
# ----------------------------------------------------------------------
def test_preview_commit_cancel_live_refresh_and_inheritance(qapp, isolated_manager):
    mgr = isolated_manager
    sw = _make_sw(style=0, playing=True)
    ml = _make_music(cur=TRACK, paused=False)
    try:
        sw.show()
        ml.show()
        qapp.processEvents()
        assert is_aux_window(sw) and is_aux_window(ml)
        mgr.register_window(sw)
        mgr.register_window(ml)
        assert mgr.window_count() >= 2
        assert sw.windowOpacity() == 1.0 and ml.windowOpacity() == 1.0

        # 初始默认玻璃
        assert _px(_render_sw(sw), 32, 280) == SOUNDWAVE_CONTAINER_PIXEL["glass"]
        assert _px(_render_music(ml), 280, 200) == MUSIC_CONTAINER_PIXEL["glass"]

        # preview 实时预览：已打开窗口自动 update 并读取新 Token
        changed_count = {"n": 0}
        mgr.changed.connect(lambda: changed_count.__setitem__("n", changed_count["n"] + 1))
        mgr.preview(THEME_CONFIGS["light"])
        qapp.processEvents()
        assert mgr.preview_active is True
        assert changed_count["n"] >= 1
        assert _px(_render_sw(sw), 32, 280) == SOUNDWAVE_CONTAINER_PIXEL["light"]
        assert _px(_render_music(ml), 280, 200) == MUSIC_CONTAINER_PIXEL["light"]
        assert sw.windowOpacity() == 1.0 and ml.windowOpacity() == 1.0

        # commit 提交
        mgr.commit()
        assert mgr.preview_active is False
        assert mgr.config.style == "light"
        assert AuxAppearanceStore(mgr.store.path).load().style == "light"
        assert _px(_render_sw(sw), 32, 280) == SOUNDWAVE_CONTAINER_PIXEL["light"]

        # 新打开窗口继承当前有效主题
        sw_new = _make_sw(style=0, playing=True)
        ml_new = _make_music(cur=TRACK, paused=False)
        try:
            assert _px(_render_sw(sw_new), 32, 280) == SOUNDWAVE_CONTAINER_PIXEL["light"]
            assert _px(_render_music(ml_new), 280, 200) == MUSIC_CONTAINER_PIXEL["light"]
            assert sw_new.windowOpacity() == 1.0 and ml_new.windowOpacity() == 1.0
        finally:
            _stop_dialog(sw_new)
            _stop_dialog(ml_new)

        # cancel_preview 回滚到已提交的 light，不写盘
        mgr.preview(THEME_CONFIGS["custom"])
        qapp.processEvents()
        assert _px(_render_sw(sw), 32, 280) == SOUNDWAVE_CONTAINER_PIXEL["custom"]
        assert _px(_render_music(ml), 280, 200) == MUSIC_CONTAINER_PIXEL["custom"]
        mgr.cancel_preview()
        qapp.processEvents()
        assert mgr.preview_active is False
        assert mgr.config.style == "light"
        assert AuxAppearanceStore(mgr.store.path).load().style == "light"
        assert _px(_render_sw(sw), 32, 280) == SOUNDWAVE_CONTAINER_PIXEL["light"]
        assert _px(_render_music(ml), 280, 200) == MUSIC_CONTAINER_PIXEL["light"]
        assert sw.windowOpacity() == 1.0 and ml.windowOpacity() == 1.0
    finally:
        _stop_dialog(sw)
        _stop_dialog(ml)


# ----------------------------------------------------------------------
# 7. 布局、尺寸、windowOpacity、命中热区不变
# ----------------------------------------------------------------------
def test_layout_sizes_opacity_and_hit_regions_unchanged(qapp):
    assert (swd.MW, swd.MH) == (620.0, 520.0)
    assert _rr(swd.close_rect()) == [570.0, 16.0, 28.0, 28.0]
    assert _rr(swd.preview_rect()) == [28.0, 76.0, 564.0, 132.0]
    assert [_rr(r) for r in swd.mode_chip_rects()] == [
        [28.0, 220.0, 124.0, 28.0], [160.0, 220.0, 124.0, 28.0]]
    assert [_rr(swd.card_rect(i)) for i in range(SOUNDWAVE_COUNT)] == [
        [28.0, 260.0, 180.0, 92.0], [220.0, 260.0, 180.0, 92.0],
        [412.0, 260.0, 180.0, 92.0], [28.0, 362.0, 180.0, 92.0],
        [220.0, 362.0, 180.0, 92.0], [412.0, 362.0, 180.0, 92.0],
    ]
    assert [soundwave_name(i) for i in range(SOUNDWAVE_COUNT)] == [
        "脉冲律动", "流光正弦", "环形涟漪", "机甲频谱", "星点律动", "双螺旋波"]

    sw = _make_sw(style=0)
    try:
        assert (sw.width(), sw.height()) == (620, 520)
        assert (sw.minimumWidth(), sw.minimumHeight()) == (620, 520)
        assert (sw.maximumWidth(), sw.maximumHeight()) == (620, 520)
        assert sw.windowOpacity() == 1.0
        assert sw._timer.interval() == 60
        assert sw._hit_test(swd.close_rect().center()) == 99
        assert sw._hit_test(swd.mode_chip_rects()[0].center()) == 1
        assert sw._hit_test(swd.mode_chip_rects()[1].center()) == 2
        for i in range(SOUNDWAVE_COUNT):
            assert sw._hit_test(swd.card_rect(i).center()) == 10 + i
        assert sw._hit_test(QPointF(100.0, 20.0)) == 0
        assert sw._hit_test(QPointF(610.0, 510.0)) == 0
        assert _sw_hit_sha(sw) == SOUNDWAVE_HIT_SHA
    finally:
        _stop_dialog(sw)

    assert (mld._W, mld._H) == (472.0, 272.0)
    ml = _make_music(cur=TRACK)
    try:
        assert (ml.width(), ml.height()) == (472, 272)
        assert (ml.minimumWidth(), ml.minimumHeight()) == (472, 272)
        assert (ml.maximumWidth(), ml.maximumHeight()) == (472, 272)
        assert ml.windowOpacity() == 1.0
        assert ml._timer.interval() == 400
        assert _rr(ml._close_rect()) == [422.0, 16.0, 28.0, 28.0]
        assert _music_hit_key(ml, ml._close_rect().center()) == "99"
        assert _music_hit_key(ml, QPointF(102.0, 177.0)) == "1"
        assert _music_hit_key(ml, QPointF(300.0, 180.0)) == "1"
        assert _music_hit_key(ml, QPointF(300.0, 100.0)) == "drag"
        assert _music_hit_key(ml, QPointF(100.0, 250.0)) == "drag"
        assert _music_hit_key(ml, QPointF(465.0, 265.0)) == "drag"
        assert _music_hit_sha(ml) == MUSIC_HIT_SHA
    finally:
        _stop_dialog(ml)


# ----------------------------------------------------------------------
# 8. SoundWave 业务交互、保存/重新加载、窗口生命周期
# ----------------------------------------------------------------------
def test_soundwave_interactions_config_roundtrip_and_lifecycle(qapp, tmp_path):
    cfg_path = tmp_path / "background.ini"
    cfg = BgCfg()
    cfg.soundwave_style = 1
    cfg.music = True
    cfg.hotkey = "Ctrl+Alt+P"
    cfg.save(cfg_path)
    loaded = BgCfg.load(cfg_path)
    assert loaded.soundwave_style == 1
    changed: list[int] = []
    dlg = SoundWaveSettingsDialog(None, cfg=loaded, on_changed=lambda: changed.append(1))
    try:
        dlg.show()
        qapp.processEvents()
        assert dlg.isVisible() and dlg._timer.isActive()
        assert dlg._timer.interval() == 60 and dlg.style() == 1
        assert dlg.windowOpacity() == 1.0

        # 点击样式卡 → 写草稿 + on_changed 回调 + 预览切换
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier,
                         swd.card_rect(5).center().toPoint())
        qapp.processEvents()
        assert dlg.style() == 5 and loaded.soundwave_style == 5
        assert len(changed) == 1

        # 预览模式切换（仅内部状态，不写配置）
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier,
                         swd.mode_chip_rects()[1].center().toPoint())
        qapp.processEvents()
        assert dlg._preview_playing is False and loaded.soundwave_style == 5
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier,
                         swd.mode_chip_rects()[0].center().toPoint())
        qapp.processEvents()
        assert dlg._preview_playing is True

        # 悬停卡片与离开
        _send_mouse_move(dlg, swd.card_rect(2).center().toPoint())
        qapp.processEvents()
        assert dlg._hot_hit == 12
        dlg.leaveEvent(QEvent(QEvent.Leave))
        qapp.processEvents()
        assert dlg._hot_hit == 0

        # 标题栏拖动命中
        QTest.mousePress(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(100, 20))
        assert dlg._drag is True
        QTest.mouseRelease(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(100, 20))
        assert dlg._drag is False

        # 隐藏/显示定时器启停
        dlg.hide()
        qapp.processEvents()
        assert dlg._timer.isActive() is False
        dlg.show()
        qapp.processEvents()
        assert dlg._timer.isActive() is True

        # 关闭按钮：停止定时器、窗口关闭
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier,
                         swd.close_rect().center().toPoint())
        qapp.processEvents()
        assert dlg.isVisible() is False and dlg._timer.isActive() is False

        # 配置落盘与重新加载（新窗口继承已保存样式）
        loaded.save(cfg_path)
        reloaded = BgCfg.load(cfg_path)
        assert reloaded.soundwave_style == 5
        dlg2 = SoundWaveSettingsDialog(None, cfg=reloaded)
        try:
            assert dlg2.style() == 5
            dlg2.show()
            qapp.processEvents()
            assert dlg2._timer.isActive() is True
            QTest.keyClick(dlg2, Qt.Key_Escape)
            qapp.processEvents()
            assert dlg2.isVisible() is False and dlg2._timer.isActive() is False
        finally:
            _stop_dialog(dlg2)
    finally:
        _stop_dialog(dlg)


# ----------------------------------------------------------------------
# 9. MusicLogic 业务交互、暂停/继续、区间音乐选曲与路径、配置读写
# ----------------------------------------------------------------------
def test_musiclogic_toggle_selection_config_and_timer_cleanup(qapp, tmp_path):
    root = tmp_path
    track = root / "用户数据" / "音乐" / "过载" / "sample_track.mp3"
    track.parent.mkdir(parents=True, exist_ok=True)
    track.write_bytes(b"fake-audio-content-for-test")

    cfg_path = tmp_path / "background.ini"
    cfg = BgCfg()
    cfg.music = True
    cfg.hotkey = "Ctrl+Alt+P"
    cfg.zone_on = [True] * 5
    cfg.zone_loop = [True] * 5
    cfg.zone_music[2] = "音乐\\过载\\sample_track.mp3"
    cfg.save(cfg_path)
    cfg_file_before = cfg_path.read_bytes()
    music_files_before = {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in (root / "用户数据").rglob("*") if p.is_file()
    }
    music_snapshot = {
        "music": cfg.music, "hotkey": cfg.hotkey, "musiclogic": cfg.musiclogic,
        "zone_music": list(cfg.zone_music), "zone_on": list(cfg.zone_on),
        "zone_loop": list(cfg.zone_loop), "zone_names": list(cfg.zone_names),
        "custom_music": list(cfg.custom_music), "custom_bpm": list(cfg.custom_bpm),
    }

    player = FakePlayer()
    zone_music = ZoneMusicManager(lambda: cfg, root=root, player=player)
    zone_music.sync(125, True, immediate=True)
    assert zone_music.current_path == str(track)
    assert zone_music.paused is False and zone_music.is_playing is True
    win = FakeWindow(cfg, zone_music)

    dlg = MusicLogicDialog(None, win)
    dlg.show()
    qapp.processEvents()
    try:
        assert dlg.isVisible() and dlg._timer.isActive()
        assert dlg._timer.interval() == 400 and dlg.windowOpacity() == 1.0
        assert dlg._status.text() == "当前曲目：sample_track.mp3\n状态：播放中"
        assert dlg._hotkey_label.text() == "全局热键：Ctrl+Alt+P  ·  音乐总开关：开"
        assert dlg._toggle_btn.text() == "暂停播放（热键同效）"

        # 点击 chip 暂停；缓存的 _status 第一行仍显示曲目，完整状态含“已暂停”
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(102, 177))
        qapp.processEvents()
        assert zone_music.paused is True and player.pause_calls == 1
        assert dlg._status.text() == "当前曲目：sample_track.mp3\n状态：已暂停"
        assert dlg._toggle_btn.text() == "继续播放（热键同效）"

        # 点击内容卡下缘继续播放
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(300, 180))
        qapp.processEvents()
        assert zone_music.paused is False and player.resume_calls == 1
        assert dlg._status.text() == "当前曲目：sample_track.mp3\n状态：播放中"
        assert dlg._toggle_btn.text() == "暂停播放（热键同效）"

        # 隐藏兼容按钮 clicked 信号仍连接 _toggle
        dlg._toggle_btn.click()
        qapp.processEvents()
        assert zone_music.paused is True and player.pause_calls == 2
        dlg._toggle_btn.click()
        qapp.processEvents()
        assert zone_music.paused is False and player.resume_calls == 2

        # 外部暂停后由 400ms 定时器刷新显示
        zone_music.toggle_pause()
        assert zone_music.paused is True
        QTest.qWait(460)
        qapp.processEvents()
        assert "状态：已暂停" in dlg._status.text()
        assert dlg._toggle_btn.text() == "继续播放（热键同效）"

        # 标题/底部拖动区域仍可拖动
        QTest.mousePress(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(100, 250))
        assert dlg._drag is True
        QTest.mouseRelease(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(100, 250))
        assert dlg._drag is False

        # chip 悬停状态
        _send_mouse_move(dlg, QPoint(102, 177))
        qapp.processEvents()
        assert dlg._hot is True
        dlg.leaveEvent(QEvent(QEvent.Leave))
        qapp.processEvents()
        assert dlg._hot is False and dlg._hot_close is False

        # 窗口操作不写配置、不改音乐文件
        assert cfg_path.read_bytes() == cfg_file_before
        assert {
            p.relative_to(root).as_posix(): p.read_bytes()
            for p in (root / "用户数据").rglob("*") if p.is_file()
        } == music_files_before

        # 关闭按钮：停定时器、done(0)、隐藏
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier,
                         dlg._close_rect().center().toPoint())
        qapp.processEvents()
        assert dlg.isVisible() is False and dlg._timer.isActive() is False
        assert dlg.result() == 0
    finally:
        _stop_dialog(dlg)

    # 配置与音乐字段保持不变；显式保存/重新加载后仍一致
    assert {
        "music": cfg.music, "hotkey": cfg.hotkey, "musiclogic": cfg.musiclogic,
        "zone_music": list(cfg.zone_music), "zone_on": list(cfg.zone_on),
        "zone_loop": list(cfg.zone_loop), "zone_names": list(cfg.zone_names),
        "custom_music": list(cfg.custom_music), "custom_bpm": list(cfg.custom_bpm),
    } == music_snapshot
    cfg.save(cfg_path)
    reloaded = BgCfg.load(cfg_path)
    assert reloaded.music is True and reloaded.hotkey == "Ctrl+Alt+P"
    assert list(reloaded.zone_music) == list(cfg.zone_music)
    assert list(reloaded.zone_loop) == list(cfg.zone_loop)
    assert list(reloaded.custom_music) == list(cfg.custom_music)

    # 关闭后重新打开：新窗口读取当前状态；音乐总开关关闭时显示“当前没有播放区间音乐”
    cfg.music = False
    dlg2 = MusicLogicDialog(None, win)
    dlg2.show()
    qapp.processEvents()
    try:
        assert dlg2._timer.isActive()
        assert dlg2._status.text() == "当前没有播放区间音乐"
        assert dlg2._hotkey_label.text() == "全局热键：Ctrl+Alt+P  ·  音乐总开关：关"
        QTest.keyClick(dlg2, Qt.Key_Escape)
        qapp.processEvents()
        assert dlg2.isVisible() is False and dlg2._timer.isActive() is False
    finally:
        _stop_dialog(dlg2)
    zone_music.shutdown()
    assert player.close_calls >= 1


# ----------------------------------------------------------------------
# 10. 音频内容保护与共享模块未修改
# ----------------------------------------------------------------------
def test_audio_visualization_and_music_resources_protected(qapp, isolated_manager, monkeypatch):
    # 空闲态：所有 wave 调用仍为 playing=False，样式/透明度/时间参数保持原样
    waves = _spy_waves(monkeypatch)
    dlg = _make_sw(style=3, playing=False, hot=0)
    try:
        _render_sw(dlg)
    finally:
        _stop_dialog(dlg)
    assert len(waves) == 7
    assert all(c["playing"] is False for c in waves)
    assert waves[0]["style"] == 3
    assert [c["style"] for c in waves[1:]] == list(range(SOUNDWAVE_COUNT))
    assert [c["opacity"] for c in waves[1:]] == [0.9, 0.9, 0.9, 1.0, 0.9, 0.9]

    # 选中态：仅选中卡 opacity=1.0，其余 0.9；卡片声波时间相位仍为 t + i*0.37
    waves.clear()
    dlg = _make_sw(style=5, playing=True)
    try:
        _render_sw(dlg)
    finally:
        _stop_dialog(dlg)
    assert [c["opacity"] for c in waves[1:]] == [0.9, 0.9, 0.9, 0.9, 0.9, 1.0]
    assert [c["style"] for c in waves[1:]] == [0, 1, 2, 3, 4, 5]

    # chips 绘制调用原样保留（激活/悬停语义不变）
    dlg2 = _make_sw(style=0, playing=False, hot=1)
    try:
        chips = _trace_chips(swd, dlg2, swd.MW, swd.MH, soundwave=True)
    finally:
        _stop_dialog(dlg2)
    assert chips == [
        {"text": "音乐律动", "rect": [28.0, 220.0, 124.0, 28.0], "active": False, "hot": True},
        {"text": "待机特效", "rect": [160.0, 220.0, 124.0, 28.0], "active": True, "hot": False},
    ]

    # 声波绘制器 / 区间音乐管理器为共享冻结模块，窗口使用同一个函数/管理器接口
    monkeypatch.undo()
    assert swd.paint_soundwave is soundwave_painter.paint_soundwave
    assert swd.SOUNDWAVE_COUNT == soundwave_painter.SOUNDWAVE_COUNT == 6
    assert _sha_file(ROOT / "heartwidget/ui/painters/soundwave.py") == FROZEN_SHA256[
        "heartwidget/ui/painters/soundwave.py"]
    assert _sha_file(ROOT / "heartwidget/audio/zone_music.py") == FROZEN_SHA256[
        "heartwidget/audio/zone_music.py"]
    assert _sha_file(ROOT / "heartwidget/audio/mci.py") == FROZEN_SHA256[
        "heartwidget/audio/mci.py"]

    # 窗口源码不写音乐文件/配置，只修改 cfg.soundwave_style 或读取 cfg/mgr 状态
    sw_src = Path(swd.__file__).read_text(encoding="utf-8")
    ml_src = Path(mld.__file__).read_text(encoding="utf-8")
    for src in (sw_src, ml_src):
        assert "cfg.save(" not in src
        assert "write_text(" not in src
        assert "open(" not in src
        assert ".unlink(" not in src
        assert "shutil." not in src
    assert "self.cfg.soundwave_style = idx" in sw_src
    assert "self.window.toggle_zone_music_pause()" in ml_src
    # 窗口内只读取路径 basename 显示，不触碰真实音乐文件内容
    assert "Path(cur).name" in ml_src