"""GlbPreviewDialog / CloseChoiceDialog 普通容器接入 AuxVisualTokens 的专项回归（第四阶段 G）。

覆盖：
  · 两个窗口尺寸、布局矩形、按钮热区指纹、定时器与原有业务交互保持不变；
  · GlbPreviewWidget：仅视口外次级信息区使用 draw_aux_panel(role="muted") +
    current_tokens()；3D 视口背景、边框、裁剪、粒子、模型投影、光照、材质、
    光晕、相机参数与逐像素结果保持原样，视口/模型绘制不引用任何 Aux Token；
  · CloseChoiceDialog：外层 begin_aux_surface 保持不变；次级说明区使用 muted Token；
    两张普通选项卡使用 card Token（accent 柔光/hover 由 Token 机制处理），
    托盘青蓝与退出粉红危险语义、图标徽标、警示文案、悬停指示线全部保留；
  · GLB 解析/回退、模型旋转缩放、定时器 tick、关闭/Esc/拖拽行为不变；
  · 两种窗口四种辅助主题渲染、关键像素、preview 实时刷新、commit 保留、
    cancel 恢复、新建窗口继承当前主题、windowOpacity() 始终 1.0。
"""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import struct
import time as _time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import (  # noqa: E402
    QBuffer, QByteArray, QEvent, QIODevice, QObject, QPoint, QPointF, QRectF, Qt,
)
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPen  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui import glb_preview as glb  # noqa: E402
from heartwidget.ui.aux_theme import AuxThemeManager, set_active_manager  # noqa: E402
from heartwidget.ui.dialogs import close_dialog as cd  # noqa: E402
from heartwidget.ui.dialogs.close_dialog import CloseChoiceDialog  # noqa: E402
from heartwidget.ui.glb_preview import (  # noqa: E402
    GlbPreviewDialog, GlbPreviewWidget, load_glb_model, open_glb_preview,
)
from heartwidget.ui.theme import ensure_fonts  # noqa: E402

GLB_ANGLE = 450.0
GLB_PULSE = 0.35
GLB_STATES = ("default", "model", "rest", "high", "cyan", "error")
CLOSE_STATES = ("idle", "hover_tray", "hover_quit", "hover_close")

# 改造后（隔离环境，四主题）整窗基线 SHA-256
_CLOSE_GLASS_AFTER = {
    "idle": "1428e6e734a6af4df480a70f6c3ded60097800db27f8236f67faf86a207d52a2",
    "hover_tray": "9656abe6152075898cd0cc07d38b2be2c7d9e8b35dc67fb0795194c54c5991f8",
    "hover_quit": "71a83bd6e95d027667f07f080d3558d5218caf2568b7c300cdacb7467d2f4b3c",
    "hover_close": "44e4c4ed2060ca8e5a82d3679b0071e86032f99952e0f11c9d92284fef076110",
}
_GLB_GLASS_AFTER = {
    "default": "1a4902d1094580f897b92814a7590c675c288defcbe597fc4af5722592eef3b7",
    "model": "12e6838263917df711e478858ec4a786b506f0b8d710581db530aeab0745de8a",
    "rest": "4c95ff2c63f5edfbb30639647f171a74616de202c4b1e3713baee23080c1f50f",
    "high": "6aecb6b13f82e926daf0017aad3defb9824abfd4654724517f1cd3dc91c224bd",
    "cyan": "cd9365bd31b5ee352fd6c73bf16bfcfc933d840fb6675b4d7c6ab822040efc3d",
    "error": "df52b3b87bc939613a32440ad48fe1a1e32aad3c33a7d04c3641f559ce815c3e",
}
_THEME_CLOSE_IDLE_AFTER = {
    "glass": "1428e6e734a6af4df480a70f6c3ded60097800db27f8236f67faf86a207d52a2",
    "dark": "7e5fcdf84b34df425dbd2b5861c20e2c114a8dfc2157ce9e742f56bd7930daf4",
    "light": "b91a35535882d8c8d1276ca20389f3b68bc748deddff1e09c7a654e5cbd709b3",
    "custom": "431f7e4e9794405d07dbc915611d227ee866b746083fbdd4e5518c3cef8911b6",
}
_THEME_CLOSE_HOVER_QUIT_AFTER = {
    "glass": "71a83bd6e95d027667f07f080d3558d5218caf2568b7c300cdacb7467d2f4b3c",
    "dark": "2d53ea98fe64b0cf3056fbe100d9097ea7b5bc271661cac2a5caf27e3911e71e",
    "light": "3f4c87bb86a0c4932aaab7e2f96181784a26ffbaf4787ca35569371cdf12ed58",
    "custom": "b3f9a857e4bc557dce2899c6267c108b24b1e45d5bbd28b9a7a15b26c130f922",
}
_THEME_GLB_DEFAULT_AFTER = {
    "glass": "1a4902d1094580f897b92814a7590c675c288defcbe597fc4af5722592eef3b7",
    "dark": "a598c06f8190caf93f9d517beceaefedd2c8c93523912e4b9cd848b16e4ff640",
    "light": "4481f28715b11f95322681c68b2242a2435027fcb84824c7f417a09767ce0472",
    "custom": "c55c6c3a04856bbb69fe4a0f18df9161c54e3e932aad9265a4b956400fd9a98d",
}
_THEME_GLB_HIGH_AFTER = {
    "glass": "6aecb6b13f82e926daf0017aad3defb9824abfd4654724517f1cd3dc91c224bd",
    "dark": "a4257baf5bee3bc7aa6970e689ed8839d95331d489b2a5bb6f70fae303cf62c7",
    "light": "55401c3d681068488fe726fafab97240760a0e9179b1175881de0a95551203b2",
    "custom": "a91313ebea5ea3fed5df4aa8b3c7d327c31f81270517a7f5dd2f364e4fa96045",
}

# 独立 3D 模型层 / 粒子层 SHA-256（固定 t=12.5；改造前后逐字节一致）
_GLB_LAYERS_AFTER = {
    "default": {
        "model": "aafd2c595b6bf22e5ca80588f6c185f0f9cf01b786d25692c964dfa418dc429e",
        "particles": "e95de45894ef9d3ba25c641bb404c7fbae7a54ed51e8bf65cbbe1956e76e1a23",
    },
    "model": {
        "model": "f43dec7b9ca7b0270c26bc9c74cd7e7a561ae9e99d52a0d0d4fc05116e10227a",
        "particles": "e95de45894ef9d3ba25c641bb404c7fbae7a54ed51e8bf65cbbe1956e76e1a23",
    },
    "rest": {
        "model": "cf9f279043a3162ebe77db5e6551bd0efca68372274bc78d71605c341a3660fc",
        "particles": "61d8296ea4a37072f90b6c8b32b0608898f20c7d465005a1e8d793f0b0c028af",
    },
    "high": {
        "model": "e556120f8e3396b1b9f9b5eba617e0035dd49e056c4f5f98a26ff6a5197e3c2a",
        "particles": "19d0da876234eab1224ad1d34d7fe0f023503db28bdae1122590fe8cdf84139c",
    },
    "cyan": {
        "model": "a1fbc4c520db493ea1ed8fb9984b439a02852dd7cae7e6a54496c68b7d0d5753",
        "particles": "d2b337229f558e960044b26b927d378aac4ccaff1b197f7fea49e83c0411cef6",
    },
    "error": {
        "model": "aafd2c595b6bf22e5ca80588f6c185f0f9cf01b786d25692c964dfa418dc429e",
        "particles": "e95de45894ef9d3ba25c641bb404c7fbae7a54ed51e8bf65cbbe1956e76e1a23",
    },
}

# 3D 视口矩形裁剪层（24,64,452,380）SHA-256：改造前后完全一致
_VIEWPORT_CROPS = {
    "glb_glass_default": "e75b44968c90379df4d317ee760c4f978c0e4d60729cc402a34a3bb937df0281",
    "glb_glass_model": "1537932e75791fa3b1cf846dfdc3fdcf415f71e3b0746b36035a193aa420fe12",
    "glb_glass_rest": "6f7ded5cfbf68ee2fce3e0d144066c9dfb2cc316245931d5b66af80619ff8bba",
    "glb_glass_high": "f0499f5c6c28e0195329b75573b7e9f475362e9314b5a393f7e2a22ec0116129",
    "glb_glass_cyan": "6bf50a2f34bb0d80f598ccbd66d8f29610f1f51cafd3c2e7550906bcdf588cb0",
    "glb_glass_error": "e75b44968c90379df4d317ee760c4f978c0e4d60729cc402a34a3bb937df0281",
    "glb_dark_default": "1b2a9a15de9fb49378a6aff956f4ffd09e5cb83e590d72d428a7f59701faebb5",
    "glb_light_default": "856d538c6e09ce1fd206418239380512dbc069ba7ce8d12d82356e28221c8f70",
    "glb_custom_default": "44dbe8de30e311542ba3e9e7295a8fa071c5a54816d98438abfc4dd084281f8a",
}

# 命中热区指纹（step=4，改造前后一致）
_GLB_HIT_SHA = "ab49b698dae25dafa74e956301db83103e7f280013efb45844b9965b9bcdc543"
_GLB_HIT_LABELS = {"drag": 1380, "close": 248}
_CLOSE_HIT_SHA = "950e7f6cf1c1698ae11a39e548b19cd68fc21fad4e86bab79a54dcaa88e2b1a8"
_CLOSE_HIT_LABELS = {"drag": 1392, "close": 64, "tray": 1152, "quit": 1152}

_THEME_CONFIGS = {
    "glass": AuxAppearanceConfig(style="glass"),
    "dark": AuxAppearanceConfig(style="dark"),
    "light": AuxAppearanceConfig(style="light"),
    "custom": AuxAppearanceConfig(
        style="custom", bg_color="#4A3B66", bg_opacity=90,
        border_color="#9E8CC7", border_opacity=55,
    ),
}

_GLB_INFO = {
    "default": "模型：内置默认模型 · 16 三角面",
    "model": "模型：tri.glb · 1 三角面",
    "rest": "模型：内置默认模型 · 16 三角面",
    "high": "模型：内置默认模型 · 16 三角面",
    "cyan": "模型：内置默认模型 · 16 三角面",
    "error": "模型读取失败：不是合法的 GLB 文件（已回退内置模型）",
}
_GLB_LIVE = {
    "default": "当前心率：未连接（演示 72 BPM）",
    "model": "当前心率：未连接（演示 72 BPM）",
    "rest": "当前心率：68 BPM",
    "high": "当前心率：132 BPM",
    "cyan": "当前心率：96 BPM",
    "error": "当前心率：未连接（演示 72 BPM）",
}

_CLOSE_TEXTS = [
    ("关闭 PulseHUD", (28.0, 14.0, 260.0, 26.0), 18.0, (168, 238, 255, 255), True),
    ("HOLO // CLOSE", (250.0, 19.0, 140.0, 16.0), 9.0, (140, 184, 222, 190), True),
    ("请选择关闭方式", (26.0, 56.0, 300.0, 18.0), 12.0, (234, 246, 255, 255), True),
    ("应用仍在运行中：可隐藏到右下角托盘继续后台工作，或彻底停止全部功能。",
     (26.0, 78.0, 396.0, 15.0), 9.5, (146, 174, 206, 255), False),
    ("最小化到托盘", (78.0, 120.0, 128.0, 20.0), 13.5, (242, 250, 255, 255), True),
    ("隐藏窗口，后台继续运行", (78.0, 146.0, 128.0, 16.0), 9.5, (166, 198, 230, 255), False),
    ("保留托盘图标与热键", (78.0, 166.0, 128.0, 15.0), 9.0, (116, 152, 190, 255), False),
    ("彻底退出", (284.0, 120.0, 128.0, 20.0), 13.5, (242, 250, 255, 255), True),
    ("关闭全部窗口并停止后台", (284.0, 146.0, 128.0, 16.0), 9.5, (224, 174, 198, 255), False),
    ("停止采集 / 音乐 / 热键", (284.0, 166.0, 128.0, 15.0), 9.0, (190, 136, 166, 255), False),
    ("Esc 取消  ·  点击卡片或右上角 × 关闭本提示",
     (26.0, 208.0, 396.0, 14.0), 9.0, (112, 140, 176, 255), False),
]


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
        set_active_manager(prev)


# ----------------------------------------------------------------------
# 测试素材 / 渲染与摘要辅助
# ----------------------------------------------------------------------
class _FakeFeatures:
    def __init__(self, *, theme: str = "normal", scale_pct: int = 12, max_particles: int = 120) -> None:
        self.values = {"theme": theme, "scale_pct": scale_pct, "max_particles": max_particles}

    def param(self, fid: int, key: str):
        return self.values.get(key)


class _FakeRuntime:
    def __init__(self, *, hr: int, zone_color: str, theme: str = "normal",
                 scale_pct: int = 12, max_particles: int = 120) -> None:
        self._snap = SimpleNamespace(hr=hr, zone_color=zone_color)
        self.features = _FakeFeatures(theme=theme, scale_pct=scale_pct, max_particles=max_particles)

    def snapshot(self):
        return self._snap


def _write_triangle_glb(path: Path) -> Path:
    pos = struct.pack("<9f", 0.0, 0.0, 0.0, 2.0, 0.0, 0.0, 0.0, 4.0, 0.0)
    idx = struct.pack("<3H", 0, 1, 2) + b"\x00\x00"
    bin_data = pos + idx
    doc = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_data)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
            {"buffer": 0, "byteOffset": len(pos), "byteLength": 6},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "nodes": [{"mesh": 0}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    j = json.dumps(doc).encode("utf-8")
    j += b" " * ((4 - len(j) % 4) % 4)
    total = 12 + 8 + len(j) + 8 + len(bin_data)
    path.write_bytes(
        b"glTF" + struct.pack("<II", 2, total)
        + struct.pack("<II", len(j), 0x4E4F534A) + j
        + struct.pack("<II", len(bin_data), 0x004E4942) + bin_data
    )
    return path


def _make_glb(state: str, tmp_path: Path, *, quality: str = "medium") -> GlbPreviewWidget:
    model_path = ""
    runtime = None
    if state == "model":
        model_path = str(_write_triangle_glb(tmp_path / "tri.glb"))
    elif state == "error":
        bad = tmp_path / "bad.glb"
        bad.write_bytes(b"not a glb")
        model_path = str(bad)
    elif state == "rest":
        runtime = _FakeRuntime(hr=68, zone_color="rest", theme="normal", scale_pct=12, max_particles=120)
    elif state == "high":
        runtime = _FakeRuntime(hr=132, zone_color="high", theme="normal", scale_pct=18, max_particles=110)
    elif state == "cyan":
        runtime = _FakeRuntime(hr=96, zone_color="high", theme="cyan", scale_pct=10, max_particles=90)
    dlg = GlbPreviewWidget(None, runtime=runtime, store=runtime.features if runtime else None,
                           model_path=model_path, quality=quality)
    dlg._timer.stop()
    dlg._angle = GLB_ANGLE
    dlg._pulse_phase = GLB_PULSE
    dlg.update()
    return dlg


def _make_close(state: str) -> CloseChoiceDialog:
    dlg = CloseChoiceDialog()
    dlg._hover = None if state == "idle" else state.split("_", 1)[1]
    dlg.update()
    return dlg


def _digest_img(img: QImage) -> str:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return hashlib.sha256(bytes(ba)).hexdigest()


def _render_glb(dlg: GlbPreviewWidget) -> QImage:
    img = QImage(int(dlg.W), int(dlg.H), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    dlg.render(p, QPoint(0, 0))
    p.end()
    return img


def _render_close(dlg: CloseChoiceDialog) -> QImage:
    img = QImage(int(cd._W), int(cd._H), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    dlg.render(p, QPoint(0, 0))
    p.end()
    return img


def _px(img: QImage, x: int, y: int) -> tuple[int, int, int, int]:
    return tuple(img.pixelColor(x, y).getRgb())


def _glb_bpm(state: str) -> int:
    return {"rest": 68, "high": 132, "cyan": 96}.get(state, 0)


def _glb_tint(state: str) -> QColor:
    if state == "rest":
        return QColor(56, 232, 160)
    if state == "high":
        return QColor(255, 96, 118)
    if state == "cyan":
        return QColor(56, 232, 255)
    return QColor(255, 214, 64)


def _glb_layer_digests(dlg: GlbPreviewWidget, state: str) -> dict[str, str]:
    bpm = _glb_bpm(state)
    tint = _glb_tint(state)
    out: dict[str, str] = {}
    for kind in ("model", "particles"):
        img = QImage(int(dlg.W), int(dlg.H), QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        if kind == "model":
            dlg._paint_model(p, dlg._VIEW, tint, bpm)
        else:
            dlg._paint_particles(p, dlg._VIEW, bpm)
        p.end()
        out[kind] = _digest_img(img)
    return out


def _trace_texts(module, dlg, *, method: str | None = None) -> list[dict]:
    img = QImage(int(glb.GlbPreviewWidget.W if module is glb else cd._W),
                 int(glb.GlbPreviewWidget.H if module is glb else cd._H),
                 QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    records: list[dict] = []
    orig = module.draw_text

    def spy(p, rect, text, px_size, color, **kw):
        col = color.getRgb() if isinstance(color, QColor) else None
        records.append({
            "text": str(text),
            "rect": tuple(round(float(v), 3) for v in (rect.x(), rect.y(), rect.width(), rect.height())),
            "px": px_size,
            "color": tuple(col) if col is not None else None,
            "bold": bool(kw.get("bold", False)),
            "elide": bool(kw.get("elide", False)),
        })
        return orig(p, rect, text, px_size, color, **kw)

    module.draw_text = spy
    try:
        if method is not None:
            getattr(dlg, method)(painter)
        else:
            dlg.paintEvent(None)
    finally:
        module.draw_text = orig
        painter.end()
    return records


def _spy_panels(module, monkeypatch) -> list[dict]:
    orig = module.draw_aux_panel
    calls: list[dict] = []

    def spy(p, rect, **kw):
        accent = kw.get("accent")
        calls.append({
            "role": str(kw.get("role", "card")),
            "rect": QRectF(rect),
            "selected": bool(kw.get("selected", False)),
            "hover": bool(kw.get("hover", False)),
            "disabled": bool(kw.get("disabled", False)),
            "glow": bool(kw.get("glow", False)),
            "accent": list(QColor(accent).getRgb()) if accent is not None else None,
            "tokens": kw.get("tokens"),
        })
        return orig(p, rect, **kw)

    monkeypatch.setattr(module, "draw_aux_panel", spy)
    return calls


def _spy_current_tokens(module, monkeypatch) -> list[object]:
    orig = module.current_tokens
    calls: list[object] = []

    def spy():
        tk = orig()
        calls.append(tk)
        return tk

    monkeypatch.setattr(module, "current_tokens", spy)
    return calls


def _rect_eq(r: QRectF, expected: tuple[float, float, float, float], tol: float = 0.01) -> bool:
    return (abs(r.x() - expected[0]) <= tol and abs(r.y() - expected[1]) <= tol
            and abs(r.width() - expected[2]) <= tol and abs(r.height() - expected[3]) <= tol)


def _glb_hit_fingerprint(dlg: GlbPreviewWidget, step: int = 4) -> tuple[str, dict[str, int]]:
    labels: dict[str, int] = {}
    digest = hashlib.sha256()
    for y in range(0, int(dlg.H), step):
        for x in range(0, int(dlg.W), step):
            pos = QPointF(float(x), float(y))
            key = ""
            if dlg._CLOSE.contains(pos) or (pos.x() >= dlg.width() - 40 and pos.y() <= 44):
                key = "close"
            elif pos.y() < 46:
                key = "drag"
            if key:
                labels[key] = labels.get(key, 0) + 1
                digest.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        digest.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return digest.hexdigest(), labels


def _close_hit_fingerprint(dlg: CloseChoiceDialog, step: int = 4) -> tuple[str, dict[str, int]]:
    labels: dict[str, int] = {}
    digest = hashlib.sha256()
    for y in range(0, int(cd._H), step):
        for x in range(0, int(cd._W), step):
            pos = QPointF(float(x), float(y))
            key = dlg._hit(pos)
            if not key and pos.y() <= 48:
                key = "drag"
            if key:
                labels[key] = labels.get(key, 0) + 1
                digest.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        digest.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return digest.hexdigest(), labels


# ----------------------------------------------------------------------
# 1. 窗口尺寸、布局、按钮热区、定时器不变
# ----------------------------------------------------------------------
def test_layout_sizes_hit_maps_and_timers_unchanged(qapp, tmp_path):
    # ---------- CloseChoiceDialog ----------
    assert CloseChoiceDialog.RESULT_TRAY == 1
    assert CloseChoiceDialog.RESULT_QUIT == 2
    assert (cd._W, cd._H) == (448.0, 238.0)
    for state in CLOSE_STATES:
        dlg = _make_close(state)
        try:
            assert dlg.windowTitle() == "关闭 PulseHUD"
            assert (dlg.width(), dlg.height()) == (448, 238)
            assert (dlg.minimumWidth(), dlg.minimumHeight()) == (448, 238)
            assert (dlg.maximumWidth(), dlg.maximumHeight()) == (448, 238)
            assert _rect_eq(dlg.close_rect(), (400.0, 16.0, 28.0, 28.0))
            assert _rect_eq(dlg.tray_rect(), (26.0, 104.0, 190.0, 92.0))
            assert _rect_eq(dlg.quit_rect(), (232.0, 104.0, 190.0, 92.0))
            assert dlg._hit(dlg.tray_rect().center()) == "tray"
            assert dlg._hit(dlg.quit_rect().center()) == "quit"
            assert dlg._hit(dlg.close_rect().center()) == "close"
            assert dlg._hit(QPointF(224.0, 70.0)) is None
            assert dlg._hit(QPointF(224.0, 4.0)) is None  # 顶部空白拖拽区不命中按钮
            digest, labels = _close_hit_fingerprint(dlg)
            assert digest == _CLOSE_HIT_SHA
            assert labels == _CLOSE_HIT_LABELS
            assert dlg.windowOpacity() == pytest.approx(1.0)
        finally:
            dlg.close()

    # ---------- GlbPreviewDialog（真实类名 GlbPreviewWidget） ----------
    assert GlbPreviewDialog is GlbPreviewWidget
    assert callable(open_glb_preview)
    assert (GlbPreviewWidget.W, GlbPreviewWidget.H) == (500.0, 520.0)
    for state in GLB_STATES:
        dlg = _make_glb(state, tmp_path)
        try:
            assert dlg.windowTitle() == "3D 图标预览"
            assert (dlg.width(), dlg.height()) == (500, 520)
            assert (dlg.minimumWidth(), dlg.minimumHeight()) == (500, 520)
            assert (dlg.maximumWidth(), dlg.maximumHeight()) == (500, 520)
            assert _rect_eq(dlg._VIEW, (24.0, 64.0, 452.0, 380.0))
            assert _rect_eq(dlg._CLOSE, (414.0, 470.0, 62.0, 30.0))
            assert dlg._timer.interval() == 33
            assert not dlg._timer.isActive()  # 测试助手构造后已停止
            assert dlg.windowOpacity() == pytest.approx(1.0)
            digest, labels = _glb_hit_fingerprint(dlg)
            assert digest == _GLB_HIT_SHA
            assert labels == _GLB_HIT_LABELS
        finally:
            dlg.close()

    # 质量档位只改变定时器间隔，不影响尺寸/布局
    low = _make_glb("default", tmp_path, quality="low")
    try:
        assert low._timer.interval() == 50
        assert (low.width(), low.height()) == (500, 520)
    finally:
        low.close()
    live = GlbPreviewWidget(None)
    try:
        assert live._timer.isActive()
        assert live._timer.interval() == 33
        live.close()
        assert not live._timer.isActive()
    finally:
        live.close()


# ----------------------------------------------------------------------
# 2. GlbPreviewDialog：视口外说明区使用 muted Token；3D 视口完全保持原样
# ----------------------------------------------------------------------
def test_glb_footer_uses_muted_token_and_3d_viewport_untouched(qapp, isolated_manager, monkeypatch, tmp_path):
    calls = _spy_panels(glb, monkeypatch)
    ct_calls = _spy_current_tokens(glb, monkeypatch)
    dlg = _make_glb("default", tmp_path)
    try:
        img = _render_glb(dlg)
        assert _digest_img(img) == _GLB_GLASS_AFTER["default"]

        # 只有视口外的次级信息区域使用一次 draw_aux_panel(role="muted")
        assert len(calls) == 1
        c = calls[0]
        assert c["role"] == "muted"
        assert _rect_eq(c["rect"], (20.0, 446.0, 460.0, 60.0))
        assert c["tokens"] is not None and c["tokens"].style == "glass"
        assert not c["selected"] and not c["hover"] and not c["disabled"]
        assert c["glow"] is False and c["accent"] is None
        assert len(ct_calls) == 1 and ct_calls[0].style == "glass"
        # 容器不进入 3D 视口，且完整包住原有两行状态文字与关闭按钮（位置不变）
        assert not c["rect"].intersects(dlg._VIEW)
        assert c["rect"].contains(QRectF(24.0, 454.0, 452.0, 18.0))
        assert c["rect"].contains(QRectF(24.0, 474.0, 280.0, 18.0))
        assert c["rect"].contains(dlg._CLOSE)

        # 绘制顺序：3D 视口粒子/模型绘制完并 restore 后才绘制 muted 容器
        src = inspect.getsource(GlbPreviewWidget.paintEvent)
        viewport_part, footer_part = src.split("视口外的次级信息区域", 1)
        assert "QColor(6, 12, 28, 220)" in viewport_part
        assert "QColor(14, 10, 32, 220)" in viewport_part
        assert "QColor(96, 170, 244, 90)" in viewport_part
        assert "chamfer_path(vr, 10.0)" in viewport_part
        assert "self._paint_particles(p, vr, bpm)" in viewport_part
        assert "self._paint_model(p, vr, tint, bpm)" in viewport_part
        for banned in ("draw_aux_panel", "current_tokens", "aux_theme", "AuxVisualTokens"):
            assert banned not in viewport_part, f"3D 视口绘制不得引用 Aux Token: {banned}"
        assert "draw_aux_panel" in footer_part and 'role="muted"' in footer_part
        restore_idx = src.rfind("p.restore()", 0, src.index("draw_aux_panel"))
        assert restore_idx > src.index("self._paint_model(p, vr, tint, bpm)") > src.index(
            "self._paint_particles(p, vr, bpm)")

        # 视口/粒子/模型绘制自身不触发任何 Aux Token 调用
        calls.clear()
        ct_calls.clear()
        _glb_layer_digests(dlg, "default")
        assert calls == [] and ct_calls == []

        # 3D 独立图层（模型投影/光照/材质/光晕与粒子）与改造前逐字节一致
        for state in GLB_STATES:
            d = _make_glb(state, tmp_path)
            try:
                layers = _glb_layer_digests(d, state)
                assert layers == _GLB_LAYERS_AFTER[state], f"{state} 3D 模型/粒子层变化"
            finally:
                d.close()

        # 模型绘制参数源码守卫（相机、视角、光照、缩放、光晕、粒子公式）
        mp_src = inspect.getsource(GlbPreviewWidget._paint_model)
        for token in ("cam_z = 4.2", "ax = math.radians(-18.0)", "* 0.31", "* 0.75",
                      "exp(-5.0 * self._pulse_phase)", "np.array([0.35, 0.55, 0.76])",
                      "bpm >= 118", "base * 1.45", "QColor(220, 248, 255, 70), 0.8",
                      "QColor(tint.red(), tint.green(), tint.blue(), 22)"):
            assert token in mp_src, f"_paint_model 缺少原参数: {token}"
        for banned in ("draw_aux_panel", "current_tokens", "aux_theme", "AuxVisualTokens"):
            assert banned not in mp_src
        pp_src = inspect.getsource(GlbPreviewWidget._paint_particles)
        for token in ("raw_bpm = bpm or 60", "int(24 + (raw_bpm - 50) * 0.9)",
                      "max(12, min(cap", "_angle / 36.0", "QColor(120, 220, 255, alpha)",
                      "1.2, 1.2"):
            assert token in pp_src, f"_paint_particles 缺少原参数: {token}"
        for banned in ("draw_aux_panel", "current_tokens", "aux_theme", "AuxVisualTokens"):
            assert banned not in pp_src

        # 视口裁剪层逐像素不变（玻璃全状态 + 其余三主题）
        img_after: dict[str, QImage] = {}
        for state in GLB_STATES:
            d = _make_glb(state, tmp_path)
            try:
                img_after[state] = _render_glb(d)
            finally:
                d.close()
        for state in GLB_STATES:
            assert _digest_img(img_after[state]) == _GLB_GLASS_AFTER[state]
        for state in GLB_STATES:
            crop = img_after[state].copy(24, 64, 452, 380)
            assert _digest_img(crop) == _VIEWPORT_CROPS[f"glb_glass_{state}"]
        assert _px(img_after["default"], 60, 410) == (12, 15, 33, 252)
        assert _px(img_after["default"], 250, 254) == (220, 196, 99, 255)
        assert _px(img_after["high"], 250, 254) == (223, 116, 132, 255)
        assert _px(img_after["rest"], 250, 254) == (88, 208, 161, 255)
        assert _px(img_after["cyan"], 250, 254) == (88, 208, 224, 255)
        assert _px(img_after["model"], 250, 254) == (55, 62, 79, 252)

        for theme, cfg in _THEME_CONFIGS.items():
            isolated_manager.preview(cfg)
            d = _make_glb("default", tmp_path)
            try:
                im = _render_glb(d)
                assert _digest_img(im) == _THEME_GLB_DEFAULT_AFTER[theme]
                assert _digest_img(im.copy(24, 64, 452, 380)) == _VIEWPORT_CROPS[f"glb_{theme}_default"]
                assert _px(im, 250, 254) == (220, 196, 99, 255)  # 3D 核心不随 Aux 主题变色
                assert d.windowOpacity() == pytest.approx(1.0)
            finally:
                d.close()
        isolated_manager.cancel_preview()
        assert _px(img, 350, 490) == (30, 37, 55, 232)  # glass muted 容器底色
        assert _px(img, 230, 26) == (40, 54, 71, 230)    # 标题区保持不变
    finally:
        dlg.close()


# ----------------------------------------------------------------------
# 3. CloseChoiceDialog：说明 muted、两个普通选项 card Token
# ----------------------------------------------------------------------
def test_close_choice_cards_and_description_use_existing_tokens(qapp, isolated_manager, monkeypatch):
    calls = _spy_panels(cd, monkeypatch)
    ct_calls = _spy_current_tokens(cd, monkeypatch)
    for state in CLOSE_STATES:
        calls.clear()
        ct_calls.clear()
        dlg = _make_close(state)
        try:
            img = _render_close(dlg)
            assert _digest_img(img) == _CLOSE_GLASS_AFTER[state]
            assert len(calls) == 3
            assert len(ct_calls) == 3 and all(tk.style == "glass" for tk in ct_calls)
            desc, tray, quit_ = calls
            assert desc["role"] == "muted"
            assert _rect_eq(desc["rect"], (20.0, 50.0, 408.0, 50.0))
            assert desc["tokens"] is not None and desc["tokens"].style == "glass"
            assert desc["accent"] is None and desc["glow"] is False
            assert not desc["selected"] and not desc["hover"] and not desc["disabled"]

            assert tray["role"] == "card" and _rect_eq(tray["rect"], (26.0, 104.0, 190.0, 92.0))
            assert quit_["role"] == "card" and _rect_eq(quit_["rect"], (232.0, 104.0, 190.0, 92.0))
            assert tray["accent"] == [56, 232, 255, 255]
            assert quit_["accent"] == [244, 114, 182, 255]
            assert tray["glow"] is True and quit_["glow"] is True
            assert tray["tokens"] is not None and tray["tokens"].style == "glass"
            assert quit_["tokens"] is not None and quit_["tokens"].style == "glass"
            assert not tray["selected"] and not tray["disabled"]
            assert not quit_["selected"] and not quit_["disabled"]
            assert tray["hover"] is (state == "hover_tray")
            assert quit_["hover"] is (state == "hover_quit")
            assert dlg.windowOpacity() == pytest.approx(1.0)
        finally:
            dlg.close()

    # 旧深蓝/深粉高不透明底板与独立渐变霓虹边框已从卡片函数移除
    card_src = inspect.getsource(CloseChoiceDialog._paint_card)
    for banned in ("rgb(18, 40, 72", "rgb(56, 22, 48", "lin_grad(r,", "1.8 if hot else 1.1"):
        assert banned not in card_src, f"_paint_card 仍含旧卡片底板/边框: {banned}"
    for required in ("draw_aux_panel", 'role="card"', "current_tokens", "tk.alpha_for",
                     "rounded_path", "drawArc", "最小化到托盘", "彻底退出"):
        assert required in card_src, f"_paint_card 缺少: {required}"
    pe_src = inspect.getsource(CloseChoiceDialog.paintEvent)
    assert "begin_aux_surface" in pe_src and "end_aux_surface" in pe_src
    assert "draw_close_button" in pe_src
    assert "draw_aux_panel" in pe_src and 'role="muted"' in pe_src
    assert "请选择关闭方式" in pe_src


# ----------------------------------------------------------------------
# 4. CloseChoiceDialog：危险语义色、图标与悬停反馈保留
# ----------------------------------------------------------------------
class _PenTracePainter:
    def __init__(self, painter: QPainter) -> None:
        self._p = painter
        self.paths: list[dict] = []
        self.lines: list[dict] = []
        self.arcs: list[dict] = []

    def __getattr__(self, name):
        return getattr(self._p, name)

    def drawPath(self, path):  # noqa: N802
        br = path.boundingRect()
        self.paths.append({
            "pen": tuple(self._p.pen().color().getRgb()),
            "brush": tuple(self._p.brush().color().getRgb()),
            "size": (round(br.width(), 2), round(br.height(), 2)),
        })
        return self._p.drawPath(path)

    def drawLine(self, *args, **kwargs):  # noqa: N802
        color = tuple(self._p.pen().color().getRgb())
        pts = []
        for a in args:
            if isinstance(a, QPointF):
                pts.append((round(a.x(), 2), round(a.y(), 2)))
        self.lines.append({"pen": color, "pts": pts})
        return self._p.drawLine(*args, **kwargs)

    def drawArc(self, *args, **kwargs):  # noqa: N802
        self.arcs.append({"pen": tuple(self._p.pen().color().getRgb())})
        return self._p.drawArc(*args, **kwargs)


def _trace_card_pens(dlg: CloseChoiceDialog, rect: QRectF, kind: str, hot: bool) -> _PenTracePainter:
    img = QImage(int(dlg.width()), int(dlg.height()), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    proxy = _PenTracePainter(p)
    dlg._paint_card(proxy, rect, kind, hot)
    p.end()
    return proxy


def test_close_choice_danger_semantics_and_hover_feedback_preserved(qapp, isolated_manager):
    tk = isolated_manager.tokens
    dlg = CloseChoiceDialog()
    try:
        # 图标徽标与悬停指示线：托盘青色、退出粉红危险色均由语义 accent 驱动
        for kind, rect, accent in (
            ("tray", cd._CARD_TRAY, (56, 232, 255)),
            ("quit", cd._CARD_QUIT, (244, 114, 182)),
        ):
            for hot in (False, True):
                trace = _trace_card_pens(dlg, rect, kind, hot)
                badge_paths = [x for x in trace.paths if x["size"] == (28.0, 28.0)]
                assert len(badge_paths) == 1
                assert badge_paths[0]["pen"] == (*accent, tk.alpha_for(190))
                assert badge_paths[0]["brush"] == (8, 18, 38, tk.alpha_for(180))
                # 徽标 glyph 固定浅色
                glyph_lines = [ln for ln in trace.lines if ln["pen"] == (210, 246, 255, 255)]
                if kind == "tray":
                    assert len(glyph_lines) == 4
                    assert trace.arcs == []
                else:
                    assert len(trace.arcs) == 1
                    assert trace.arcs[0]["pen"] == (210, 246, 255, 255)
                    assert len(glyph_lines) == 1
                # 悬停语义指示线只在 hot 时出现，颜色为对应 accent 并联动 alpha_for()
                underlines = [ln for ln in trace.lines
                              if len(ln["pts"]) == 2 and ln["pts"][0][1] == ln["pts"][1][1] == round(rect.bottom() - 5.0, 2)]
                if hot:
                    assert len(underlines) == 1
                    assert underlines[0]["pen"] == (*accent, tk.alpha_for(190))
                else:
                    assert underlines == []

        # 危险色不是普通中性色：退出 accent 红通道主导
        quit_rgb = (244, 114, 182)
        assert quit_rgb[0] > quit_rgb[1] and quit_rgb[0] > quit_rgb[2]

        # 文案与语义色原样保留
        texts = {t["text"]: t for t in _trace_texts(cd, dlg)}
        assert texts["彻底退出"]["color"] == (242, 250, 255, 255)
        assert texts["关闭全部窗口并停止后台"]["color"] == (224, 174, 198, 255)
        assert texts["停止采集 / 音乐 / 热键"]["color"] == (190, 136, 166, 255)
        assert texts["最小化到托盘"]["color"] == (242, 250, 255, 255)
        assert texts["隐藏窗口，后台继续运行"]["color"] == (166, 198, 230, 255)
        assert texts["保留托盘图标与热键"]["color"] == (116, 152, 190, 255)
        assert texts["应用仍在运行中：可隐藏到右下角托盘继续后台工作，或彻底停止全部功能。"]["color"] == (146, 174, 206, 255)

        # 四种交互状态画面均不同；hover 指示线像素出现对应语义色
        imgs = {}
        for state in CLOSE_STATES:
            d = _make_close(state)
            try:
                im = _render_close(d)
                imgs[state] = im
                assert _digest_img(im) == _CLOSE_GLASS_AFTER[state]
                assert d.windowOpacity() == pytest.approx(1.0)
            finally:
                d.close()
        assert len(set(_CLOSE_GLASS_AFTER.values())) == 4
        assert _px(imgs["idle"], 120, 191) == (29, 37, 54, 232)
        assert _px(imgs["hover_tray"], 120, 191) == (47, 122, 140, 241)
        assert _px(imgs["hover_quit"], 326, 191) == (121, 76, 114, 242)
        assert _px(imgs["hover_tray"], 195, 112) == (44, 54, 67, 233)
        assert _px(imgs["hover_tray"], 405, 112) == (33, 42, 58, 232)  # 悬停托盘不影响退出卡
        assert _px(imgs["hover_quit"], 405, 112) == (45, 53, 69, 233)
        assert _px(imgs["hover_quit"], 195, 112) == (32, 43, 56, 232)  # 悬停退出不影响托盘卡
    finally:
        dlg.close()


# ----------------------------------------------------------------------
# 5. GLB 模型加载/回退、旋转缩放、动画与交互行为不变
# ----------------------------------------------------------------------
def test_glb_model_loading_projection_animation_and_interactions_preserved(
    qapp, isolated_manager, tmp_path, monkeypatch
):
    # load_glb_model 解析与错误回退
    builtin = load_glb_model()
    assert builtin.triangles == 16 and builtin.source == "内置默认模型"
    tri_path = _write_triangle_glb(tmp_path / "tri.glb")
    model = load_glb_model(tri_path)
    assert model.triangles == 1 and model.source == "tri.glb"
    assert model.positions.shape == (3, 3) and model.indices.shape == (1, 3)
    assert abs(float(model.positions.max())) <= 1.0 + 1e-6
    bad = tmp_path / "bad.glb"
    bad.write_bytes(b"not a glb")
    with pytest.raises(ValueError):
        load_glb_model(bad)

    for state in GLB_STATES:
        d = _make_glb(state, tmp_path)
        try:
            if state == "model":
                assert d._error == "" and d._model.source == "tri.glb" and d._model.triangles == 1
                assert hashlib.sha256(d._model.positions.tobytes()).hexdigest() == (
                    "f5654aefd2dc528e650c79fbb2bba883a5979d29ba42fc28cd2847b474f5c537")
            elif state == "error":
                assert d._error == "不是合法的 GLB 文件"
                assert d._model.source == "内置默认模型" and d._model.triangles == 16
            else:
                assert d._error == "" and d._model.source == "内置默认模型" and d._model.triangles == 16
                assert hashlib.sha256(d._model.positions.tobytes()).hexdigest() == (
                    "cc80d22b1c9fb028b7289e203316887ee568749b01b63138dd38da81e2e9d9d0")
            assert d._timer.interval() == 33
        finally:
            d.close()

    # 模型旋转/脉冲缩放由定时器参数驱动：不同角度/脉冲相位产生不同模型层
    d = _make_glb("default", tmp_path)
    try:
        base_layers = _glb_layer_digests(d, "default")
        assert base_layers == _GLB_LAYERS_AFTER["default"]
        d._angle += 30.0
        rot_layers = _glb_layer_digests(d, "default")
        assert rot_layers["model"] != base_layers["model"], "模型旋转应改变投影画面"
        assert rot_layers["particles"] != base_layers["particles"], "粒子相位应随角度变化"
        d._angle = GLB_ANGLE
        d._pulse_phase = 0.10
        pulse_layers = _glb_layer_digests(d, "default")
        assert pulse_layers["model"] != base_layers["model"], "脉冲相位应影响模型缩放"
        d._pulse_phase = GLB_PULSE

        # 鼠标左键仅关闭/拖拽，无滚轮/键盘相机控制（原实现即无）
        assert "wheelEvent" not in GlbPreviewWidget.__dict__
        assert "keyPressEvent" in GlbPreviewWidget.__dict__
        assert "mouseMoveEvent" in GlbPreviewWidget.__dict__
        mm_src = inspect.getsource(GlbPreviewWidget.mouseMoveEvent)
        assert "self._drag" in mm_src and "self.move(" in mm_src
        # 视口内点击不会触发拖拽或关闭
        frame_tl = d.frameGeometry().topLeft()
        press_view = QMouseEvent(
            QEvent.MouseButtonPress, QPointF(200.0, 200.0),
            QPointF(frame_tl.x() + 200.0, frame_tl.y() + 200.0),
            Qt.LeftButton, Qt.LeftButton, Qt.NoModifier,
        )
        d.mousePressEvent(press_view)
        assert d._drag is False
        # 顶部空白开始拖拽；松开结束
        press_top = QMouseEvent(
            QEvent.MouseButtonPress, QPointF(100.0, 20.0),
            QPointF(frame_tl.x() + 100.0, frame_tl.y() + 20.0),
            Qt.LeftButton, Qt.LeftButton, Qt.NoModifier,
        )
        d.mousePressEvent(press_top)
        assert d._drag is True
        move_ev = QMouseEvent(
            QEvent.MouseMove, QPointF(120.0, 30.0),
            QPointF(frame_tl.x() + 120.0, frame_tl.y() + 30.0),
            Qt.NoButton, Qt.LeftButton, Qt.NoModifier,
        )
        d.mouseMoveEvent(move_ev)
        release = QMouseEvent(
            QEvent.MouseButtonRelease, QPointF(120.0, 30.0),
            QPointF(frame_tl.x() + 120.0, frame_tl.y() + 30.0),
            Qt.LeftButton, Qt.NoButton, Qt.NoModifier,
        )
        d.mouseReleaseEvent(release)
        assert d._drag is False
    finally:
        d.close()

    # _tick 时间步进与 bpm/缩放/粒子逻辑保持原值
    updates: list[bool] = []

    class _CountingGlb(GlbPreviewWidget):
        def __init__(self, *args, **kwargs):
            self.update_count = 0
            super().__init__(*args, **kwargs)

        def update(self):  # noqa: N802
            self.update_count += 1
            super().update()

    rt = _FakeRuntime(hr=96, zone_color="normal", theme="normal", scale_pct=10, max_particles=90)
    td = _CountingGlb(None, runtime=rt)
    try:
        td._timer.stop()
        td._angle = 0.0
        td._pulse_phase = 0.0
        td._last_ts = None
        with patch.object(_time, "monotonic", return_value=100.0):
            td._tick()
        assert td._last_ts == 100.0
        assert td._angle == pytest.approx(0.033 * 36.0)
        assert td._pulse_phase == pytest.approx((0.033 * 96 / 60.0) % 1.0)
        with patch.object(_time, "monotonic", return_value=100.5):
            td._tick()
        assert td._angle == pytest.approx(0.033 * 36.0 + 0.1 * 36.0)  # dt 被夹到 0.1
        assert td._pulse_phase == pytest.approx((0.033 * 1.6 + 0.1 * 1.6) % 1.0)
        assert td.update_count >= 2
    finally:
        td.close()

    # 未连接时 tick 用默认 72 BPM；runtime.snapshot 异常也不崩溃
    class _BadRuntime:
        features = _FakeFeatures()

        def snapshot(self):
            raise RuntimeError("boom")

    for runtime, expected_bpm in ((None, 72), (_BadRuntime(), 72)):
        td2 = _CountingGlb(None, runtime=runtime)
        try:
            td2._timer.stop()
            td2._angle = 0.0
            td2._pulse_phase = 0.0
            td2._last_ts = None
            with patch.object(_time, "monotonic", return_value=10.0):
                td2._tick()
            assert td2._pulse_phase == pytest.approx((0.033 * expected_bpm / 60.0) % 1.0)
        finally:
            td2.close()

    # 点击关闭按钮 / 右上角关闭 / Esc 关闭原行为保留
    for click_point in (QPoint(445, 485), QPoint(480, 20)):
        dlg = _make_glb("default", tmp_path)
        try:
            dlg._timer.start()
            dlg.show()
            qapp.processEvents()
            QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, click_point)
            qapp.processEvents()
            assert not dlg.isVisible()
            assert not dlg._timer.isActive()
        finally:
            dlg.close()
    dlg = _make_glb("default", tmp_path)
    try:
        dlg._timer.start()
        dlg.show()
        qapp.processEvents()
        QTest.keyClick(dlg, Qt.Key_Escape)
        qapp.processEvents()
        assert not dlg.isVisible()
        assert not dlg._timer.isActive()
    finally:
        dlg.close()


# ----------------------------------------------------------------------
# 6. 四种辅助主题渲染与关键像素
# ----------------------------------------------------------------------
def test_both_dialogs_four_aux_themes_render_and_use_theme_tokens(
    qapp, isolated_manager, monkeypatch, tmp_path
):
    glb_calls = _spy_panels(glb, monkeypatch)
    glb_ct = _spy_current_tokens(glb, monkeypatch)
    close_calls = _spy_panels(cd, monkeypatch)
    close_ct = _spy_current_tokens(cd, monkeypatch)

    close_imgs: dict[str, QImage] = {}
    glb_imgs: dict[str, QImage] = {}
    close_hover_imgs: dict[str, QImage] = {}
    glb_high_imgs: dict[str, QImage] = {}
    for theme, cfg in _THEME_CONFIGS.items():
        isolated_manager.preview(cfg)
        # CloseChoiceDialog
        close_calls.clear()
        close_ct.clear()
        d = _make_close("idle")
        try:
            im = _render_close(d)
            close_imgs[theme] = im
            assert _digest_img(im) == _THEME_CLOSE_IDLE_AFTER[theme]
            assert len(close_calls) == 3 and len(close_ct) == 3
            assert all(tk.style == theme for tk in close_ct)
            assert close_calls[0]["role"] == "muted"
            assert close_calls[1]["role"] == "card" and close_calls[2]["role"] == "card"
            assert close_calls[1]["accent"] == [56, 232, 255, 255]
            assert close_calls[2]["accent"] == [244, 114, 182, 255]
            assert d.windowOpacity() == pytest.approx(1.0)
        finally:
            d.close()
        d = _make_close("hover_quit")
        try:
            im = _render_close(d)
            close_hover_imgs[theme] = im
            assert _digest_img(im) == _THEME_CLOSE_HOVER_QUIT_AFTER[theme]
            assert d.windowOpacity() == pytest.approx(1.0)
        finally:
            d.close()

        # GlbPreviewWidget
        glb_calls.clear()
        glb_ct.clear()
        d = _make_glb("default", tmp_path)
        try:
            im = _render_glb(d)
            glb_imgs[theme] = im
            assert _digest_img(im) == _THEME_GLB_DEFAULT_AFTER[theme]
            assert len(glb_calls) == 1 and len(glb_ct) == 1
            assert glb_calls[0]["role"] == "muted" and glb_calls[0]["tokens"].style == theme
            assert glb_ct[0].style == theme
            assert d.windowOpacity() == pytest.approx(1.0)
        finally:
            d.close()
        d = _make_glb("high", tmp_path)
        try:
            im = _render_glb(d)
            glb_high_imgs[theme] = im
            assert _digest_img(im) == _THEME_GLB_HIGH_AFTER[theme]
            assert d.windowOpacity() == pytest.approx(1.0)
        finally:
            d.close()
    isolated_manager.cancel_preview()

    assert len(set(_THEME_CLOSE_IDLE_AFTER.values())) == 4
    assert len(set(_THEME_GLB_DEFAULT_AFTER.values())) == 4
    assert len(set(_THEME_CLOSE_HOVER_QUIT_AFTER.values())) == 4
    assert len(set(_THEME_GLB_HIGH_AFTER.values())) == 4

    # 关键像素：CloseChoice 说明/卡片底板响应四主题
    assert _px(close_imgs["glass"], 415, 94) == (34, 43, 59, 231)
    assert _px(close_imgs["glass"], 195, 112) == (32, 43, 56, 232)
    assert _px(close_imgs["glass"], 405, 112) == (33, 42, 58, 232)
    assert _px(close_imgs["glass"], 224, 228) == (28, 35, 51, 231)
    assert _px(close_imgs["dark"], 195, 112) == (31, 41, 54, 232)
    assert _px(close_imgs["light"], 195, 112) == (21, 30, 43, 244)
    assert _px(close_imgs["custom"], 195, 112) == (69, 56, 98, 232)
    assert _px(close_imgs["custom"], 405, 112) == (69, 56, 98, 232)
    assert close_imgs["custom"].pixelColor(195, 112).blue() > close_imgs["custom"].pixelColor(195, 112).green()
    assert _px(close_imgs["light"], 224, 228) == (19, 27, 41, 243)
    # hover 指示线颜色仍为语义青/粉
    assert _px(close_hover_imgs["glass"], 326, 191) == (121, 76, 114, 242)
    assert _px(close_hover_imgs["custom"], 326, 191) == (140, 84, 133, 241)

    # 关键像素：Glb 视口核心不随辅助主题变化，footer muted 容器响应四主题
    viewport_bg_px = {
        "glass": (12, 15, 33, 252),
        "dark": (12, 15, 33, 252),
        "light": (11, 14, 32, 253),
        "custom": (16, 17, 38, 252),
    }
    for theme, im in glb_imgs.items():
        assert _px(im, 250, 254) == (220, 196, 99, 255)
        assert _px(im, 60, 410) == viewport_bg_px[theme]
    assert _px(glb_imgs["glass"], 350, 490) == (30, 37, 55, 232)
    assert _px(glb_imgs["dark"], 350, 490) == (26, 35, 50, 231)
    assert _px(glb_imgs["light"], 350, 490) == (20, 27, 42, 244)
    assert _px(glb_imgs["custom"], 350, 490) == (62, 51, 93, 231)
    # 高心率下四种主题 3D 核心均保持高心率红色（不受 Aux 主题覆盖）
    for theme, im in glb_high_imgs.items():
        assert _px(im, 250, 254) == (223, 116, 132, 255)
        assert _px(im, 350, 490) == _px(glb_imgs[theme], 350, 490)


# ----------------------------------------------------------------------
# 7. preview / commit / cancel / 新建窗口继承 / windowOpacity 1.0
# ----------------------------------------------------------------------
class _PaintCounter(QObject):
    def __init__(self) -> None:
        super().__init__()
        self.count = 0

    def eventFilter(self, obj, event):  # noqa: N802
        if event.type() == QEvent.Type.Paint:
            self.count += 1
        return False


def _run_theme_lifecycle(kind: str, manager: AuxThemeManager, qapp, tmp_path: Path) -> None:
    def build(make_state: str = "idle"):
        if kind == "glb":
            return _make_glb("default", tmp_path)
        return _make_close("idle")

    def render(dlg) -> str:
        if kind == "glb":
            return _digest_img(_render_glb(dlg))
        return _digest_img(_render_close(dlg))

    expected = _THEME_GLB_DEFAULT_AFTER if kind == "glb" else _THEME_CLOSE_IDLE_AFTER
    dlg = build()
    manager.register_window(dlg)
    counter = _PaintCounter()
    dlg.installEventFilter(counter)
    dlg.show()
    qapp.processEvents()
    if kind == "glb":
        dlg._timer.stop()
        dlg._angle = GLB_ANGLE
        dlg._pulse_phase = GLB_PULSE
        dlg.update()
        qapp.processEvents()
    try:
        glass = render(dlg)
        assert glass == expected["glass"]
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # preview 深色：已打开窗口实时重绘
        counter.count = 0
        manager.preview(_THEME_CONFIGS["dark"])
        qapp.processEvents()
        assert counter.count > 0, f"{kind} 主题 preview 未触发实时重绘"
        dark = render(dlg)
        assert dark == expected["dark"] and dark != glass
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # commit 深色：保留新主题
        manager.commit()
        qapp.processEvents()
        assert manager.saved_config.style == "dark"
        assert manager.config.style == "dark"
        assert render(dlg) == dark
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # 新建窗口继承已提交的深色主题
        new1 = build()
        try:
            assert render(new1) == dark
            assert new1.windowOpacity() == pytest.approx(1.0)
        finally:
            new1.close()

        # preview 浅色：实时刷新，新建窗口继承当前预览主题
        counter.count = 0
        manager.preview(_THEME_CONFIGS["light"])
        qapp.processEvents()
        assert counter.count > 0
        light = render(dlg)
        assert light == expected["light"] and light != dark
        assert dlg.windowOpacity() == pytest.approx(1.0)
        new2 = build()
        try:
            assert render(new2) == light
            assert new2.windowOpacity() == pytest.approx(1.0)
        finally:
            new2.close()

        # cancel：恢复已提交的深色主题
        manager.cancel_preview()
        qapp.processEvents()
        assert manager.saved_config.style == "dark"
        assert manager.config.style == "dark"
        assert render(dlg) == dark
        assert dlg.windowOpacity() == pytest.approx(1.0)
        new3 = build()
        try:
            assert render(new3) == dark
            assert new3.windowOpacity() == pytest.approx(1.0)
        finally:
            new3.close()
    finally:
        if kind == "glb":
            dlg._timer.stop()
        dlg.hide()
        dlg.close()


@pytest.mark.parametrize("kind", ["glb", "close"])
def test_theme_preview_commit_cancel_and_inherit(kind, qapp, isolated_manager, tmp_path):
    _run_theme_lifecycle(kind, isolated_manager, qapp, tmp_path)


# ----------------------------------------------------------------------
# 8. 两个窗口原有文案、业务状态、悬停与点击动作保留
# ----------------------------------------------------------------------
def test_business_states_texts_hover_and_actions_preserved(qapp, isolated_manager, tmp_path):
    # ---------- GLB：全状态文案、错误回退、bpm 语义 ----------
    for state in GLB_STATES:
        d = _make_glb(state, tmp_path)
        try:
            records = _trace_texts(glb, d)
            assert len(records) == 3
            title, info, live = records
            assert title["text"] == "GLB // 轻量 3D 预览"
            assert title["rect"] == (190.0, 20.0, 240.0, 16.0)
            assert title["px"] == 9.0 and title["color"] == (134, 156, 192, 255)
            assert title["bold"] is False
            assert info["text"] == _GLB_INFO[state]
            assert info["rect"] == (24.0, 454.0, 452.0, 18.0)
            assert info["px"] == 9.5 and info["color"] == (150, 176, 212, 255)
            assert info["elide"] is True
            assert live["text"] == _GLB_LIVE[state]
            assert live["rect"] == (24.0, 474.0, 280.0, 18.0)
            assert live["px"] == 9.5 and live["color"] == (162, 244, 255, 255)
            assert live["elide"] is False
            assert d.windowOpacity() == pytest.approx(1.0)
        finally:
            d.close()

    # ---------- CloseChoice：完整 11 行文案与颜色不变 ----------
    dlg = _make_close("idle")
    try:
        records = _trace_texts(cd, dlg)
        assert len(records) == len(_CLOSE_TEXTS) == 11
        actual = [(r["text"], r["rect"], r["px"], r["color"], r["bold"]) for r in records]
        assert actual == _CLOSE_TEXTS
        # 悬停不改变任何文字内容/位置/颜色
        for state in ("hover_tray", "hover_quit", "hover_close"):
            d = _make_close(state)
            try:
                records2 = _trace_texts(cd, d)
                actual2 = [(r["text"], r["rect"], r["px"], r["color"], r["bold"]) for r in records2]
                assert actual2 == _CLOSE_TEXTS
            finally:
                d.close()
    finally:
        dlg.close()

    # ---------- CloseChoice：hover 状态、光标与点击结果 ----------
    dlg = _make_close("idle")
    try:
        dlg.show()
        qapp.processEvents()

        def move_to(pos: QPointF) -> None:
            ev = QMouseEvent(QEvent.MouseMove, pos, pos, Qt.NoButton, Qt.NoButton, Qt.NoModifier)
            dlg.mouseMoveEvent(ev)

        move_to(dlg.tray_rect().center())
        assert dlg._hover == "tray" and dlg.cursor().shape() == Qt.PointingHandCursor
        move_to(dlg.quit_rect().center())
        assert dlg._hover == "quit" and dlg.cursor().shape() == Qt.PointingHandCursor
        move_to(dlg.close_rect().center())
        assert dlg._hover == "close" and dlg.cursor().shape() == Qt.PointingHandCursor
        move_to(QPointF(224.0, 70.0))
        assert dlg._hover is None and dlg.cursor().shape() == Qt.ArrowCursor
        assert dlg.windowOpacity() == pytest.approx(1.0)
    finally:
        dlg.close()

    for point_kind, expected_result in (("tray", 1), ("quit", 2), ("close", 0)):
        d = _make_close("idle")
        try:
            d.show()
            qapp.processEvents()
            rect = {"tray": d.tray_rect(), "quit": d.quit_rect(), "close": d.close_rect()}[point_kind]
            QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier, rect.center().toPoint())
            qapp.processEvents()
            assert d.result() == expected_result
            assert d.windowOpacity() == pytest.approx(1.0)
        finally:
            d.close()
    d = _make_close("idle")
    try:
        d.show()
        qapp.processEvents()
        QTest.keyClick(d, Qt.Key_Escape)
        qapp.processEvents()
        assert d.result() == 0
    finally:
        d.close()

    # 原有公共入口/静态辅助方法未被删除；绘制源仍保留原按钮与边框路径
    for fn in ("tray_rect", "quit_rect", "close_rect", "_hit", "_paint_card", "paintEvent"):
        assert hasattr(CloseChoiceDialog, fn)
    assert "show_beside" in GlbPreviewWidget.__dict__
    assert "load_glb_model" in glb.__dict__ and "GlbModel" in glb.__dict__
    close_src = inspect.getsource(cd.CloseChoiceDialog.paintEvent)
    assert "draw_close_button(p, _RCLOSE, self._hover == \"close\")" in close_src