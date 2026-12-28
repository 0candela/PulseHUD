"""FeatureBundleDialog / FeatureInfoDialog / FeatureSettingsDialog 纯容器底板 Token 专项回归（第四阶段 H）。

覆盖：
  · 三个功能窗口真实尺寸、布局常量/矩形、命中热区指纹、定时器、opacity 保持不变；
  · FeatureBundleDialog：Hero 面板使用 panel Token、功能卡使用 card Token（hover/分类 accent 保留）、
    徽标与参数行使用 muted Token；工作青 / 游戏紫分类语义、状态条、顶部装饰线、文字与动作标签保留；
  · FeatureInfoDialog：说明卡片使用 card Token，普通分隔线使用 border Token；说明文案与 set_spec 切换保留；
  · FeatureSettingsDialog：分类标签与参数行使用 muted Token（不可用功能 disabled），控件/按钮/开关/
    参数读写/校验与语义色保持不变；
  · 三个窗口无图表、动画或特殊画布，未新增子画布/渲染控件，实时刷新仍由原 600ms 定时器驱动；
  · 三个窗口四种 Aux 主题渲染、关键像素、preview 实时刷新、commit 保留、cancel 恢复、
    新建窗口继承当前主题、windowOpacity() 始终 1.0；
  · 功能入口、按钮悬停/点击、参数读写、页面/模式切换、关闭与 Esc 行为保持不变。
"""

from __future__ import annotations

import dataclasses
import hashlib
import inspect
import os
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import (  # noqa: E402
    QBuffer, QByteArray, QEvent, QIODevice, QObject, QPoint, QPointF, QRectF, Qt,
)
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QWidget  # noqa: E402

from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.features.catalog import FEATURES_BY_ID  # noqa: E402
from heartwidget.features.store import FeatureStore  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import AuxThemeManager, set_active_manager  # noqa: E402
from heartwidget.ui.dialogs import feature_bundle_dialog as fb  # noqa: E402
from heartwidget.ui.dialogs import feature_info_dialog as fi  # noqa: E402
from heartwidget.ui.dialogs import feature_settings_dialog as fs  # noqa: E402
from heartwidget.ui.dialogs.feature_bundle_dialog import (  # noqa: E402
    FeatureBundleDialog, bundle_layout, card_for, display_param_value, param_widgets,
)
from heartwidget.ui.dialogs.feature_info_dialog import FeatureInfoDialog  # noqa: E402
from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog  # noqa: E402
from heartwidget.ui.theme import ensure_fonts  # noqa: E402

WORK_VALUES = {
    13: "专注度 82", 14: "有效 36 分钟", 15: "分心 2 次", 16: "今日 3 条",
    19: "—", 20: "—", 21: "—", 22: "—",
}
GAME_VALUES = {
    13: "—", 14: "—", 15: "—", 16: "—",
    19: "1 局 · 108 BPM", 20: "状态：稳定", 21: "基准正常", 22: "2 个高光",
}

THEME_CONFIGS = {
    "glass": AuxAppearanceConfig(style="glass"),
    "dark": AuxAppearanceConfig(style="dark"),
    "light": AuxAppearanceConfig(style="light"),
    "custom": AuxAppearanceConfig(
        style="custom", bg_color="#4A3B66", bg_opacity=90,
        border_color="#9E8CC7", border_opacity=55,
    ),
}

BUNDLE_HASH_AFTER = {
    "glass_work_active": "a9a8a17d031e52b8ea9b6488224970385c0591983da21a2d3a4846b6bb54d449",
    "dark_work_active": "c523119153aabf43bed5e72341c200308ab4ebd31eaa75de55d203b175fba5c0",
    "light_work_active": "d9a769517f39ea67d92a2285d49376fb8815d81796114b3e0d5a5ced531d6245",
    "custom_work_active": "57e43c81555a3694f96a1ea6bef538a16ab1c526782c656cd9920e4ed63c285c",
    "glass_work_hover_card": "7d8cd9d3f16dc0bb31c9bf56a6338662777c1d5b8249c542840dc3648fe8295f",
}
INFO_HASH_AFTER = {
    "glass_spec36": "1552e3fad449fb993322786e12c78ae3572aab57fdb4db825adee73d3505f56b",
    "dark_spec36": "f76111036abc355a127724f5473af2e3437d5a9fc5eb50ab9f9b485d7f6ef1af",
    "light_spec36": "df43c91ea800c67a90e9f1585a9f30ba9b389819d2404ad81886f88dcbb892e6",
    "custom_spec36": "4c4771135ef30e6d4432b596dba02fe479183daa81ac9f75d960be2b846257ec",
    "glass_no_spec": "a445bd564d49bb053f15fe47fd5fe551c23b8704219c7dd881c30110258afa4e",
}
SETTINGS_HASH_AFTER = {
    "glass_fid32_default": "59330d3e25df60fb5dabbbf4de71683fcae07f64d1c138965e6d4de061747e51",
    "dark_fid32_default": "648f9b4dd126bf01310c8822a9d5e94b1f05cca4f7382963bdd4bdb2e6ff7ebc",
    "light_fid32_default": "26977d18aace2821da5b9374132b3ac7a1d141d5b168b1525886b762e2031ca6",
    "custom_fid32_default": "bc437b8000d75748dedcef7324b20fc257839645e743d94373d7253846328a13",
    "glass_fid32_hover_param": "a21e93c4684a60d44909677cd37cc35515af0459c02ac14cb87164df445239f3",
    "glass_fid33_unavailable": "5a8e606a5da13e75031e3b0de2cde6321780a819ba1f651091a137d33b79fdf3",
}

BUNDLE_HIT_SHA = {
    "work": "2274bba192862c05eec2c25611d0695e096ab3395019d46b61470810842aa8a9",
    "game": "1308e8f3088f7ddf58a4c629e99605e704232ba4e908695b0a8475cccd2c1463",
    "work_no_runtime": "2274bba192862c05eec2c25611d0695e096ab3395019d46b61470810842aa8a9",
}
INFO_HIT_SHA = "dcd30b0499bb3efa277b5fc86df50212dad00ef5b685c90c0d5436da1e95b3ef"
SETTINGS_HIT_SHA = {
    "fid33_empty": "24811c4cfc52ee583b2d33461bb29fd80920d1bb6627d6ab750d8bcb0b81c99e",
    "fid33_unavailable": "a8de0f574bf9b3d70f724590c23f3b8bed278c032235010258c7913d79ff3192",
    "fid32_default": "31f46dc32aac38fdbf697da517a57edcf56fb37c26d6d315dfbc089e87a1afd7",
    "fid36_default": "36b1c17dc1437e8082f230f75f0d021d989c1981010b9b2886fb43de10d95484",
    "fid38_default": "54c57bae978882e9f8d88adc2f29e6c94aba21b86e85385b29ba2c8e06b61028",
    "fid23_default": "03d3b39dfd01ba12dd9cb691ba109d8d4232cf457a765edf9ec5dc258f7720cf",
    "fid27_default": "77dd66335027efe69a8077b21f551f705deb7c8986ce8ebaccd9fa99a37cf995",
}

CONTAINER_PIXELS = {
    "glass": {
        "bundle_hero": (34, 49, 64, 234),
        "bundle_card14": (31, 41, 54, 232),
        "bundle_param": (28, 38, 53, 233),
        "info_card": (29, 38, 53, 232),
        "info_sep": (45, 58, 75, 232),
        "settings_row": (31, 41, 54, 231),
    },
    "dark": {
        "bundle_hero": (33, 44, 59, 233),
        "bundle_card14": (31, 41, 54, 232),
        "bundle_param": (28, 38, 53, 233),
        "info_card": (29, 38, 53, 232),
        "info_sep": (44, 56, 73, 232),
        "settings_row": (31, 41, 54, 231),
    },
    "light": {
        "bundle_hero": (21, 31, 46, 245),
        "bundle_card14": (21, 30, 43, 244),
        "bundle_param": (20, 28, 43, 245),
        "info_card": (20, 29, 43, 244),
        "info_sep": (29, 42, 57, 244),
        "settings_row": (22, 30, 44, 244),
    },
    "custom": {
        "bundle_hero": (72, 59, 102, 233),
        "bundle_card14": (69, 56, 98, 232),
        "bundle_param": (66, 54, 95, 233),
        "info_card": (66, 54, 95, 232),
        "info_sep": (86, 76, 121, 232),
        "settings_row": (71, 57, 100, 231),
    },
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
        set_active_manager(prev)


class _FakeRuntime:
    def __init__(self, *, mode: str = "normal", session_active: bool = False,
                 values=None) -> None:
        self.mode = mode
        self.session_active = bool(session_active)
        self._values = dict(values or {})
        self.calls: list[str] = []

    def snapshot(self):
        return SimpleNamespace(mode=self.mode, session_active=self.session_active,
                               values=dict(self._values))

    def toggle_work_mode(self):
        self.calls.append("toggle_work_mode")
        self.mode = "normal" if self.mode == "work" else "work"
        return self.mode

    def toggle_game_mode(self):
        self.calls.append("toggle_game_mode")
        self.mode = "normal" if self.mode == "game" else "game"
        return self.mode

    def start_game_session(self):
        self.calls.append("start_game_session")
        if self.session_active:
            return False
        self.session_active = True
        return True

    def end_game_session(self):
        self.calls.append("end_game_session")
        self.session_active = False
        return {"verdict": "稳定"}

    def generate_daily_report(self):
        self.calls.append("generate_daily_report")
        return Path("daily_report_test.md")

    def set_activity_enabled(self, value):
        self.calls.append(f"set_activity_enabled:{value}")

    def set_sedentary_enabled(self, value):
        self.calls.append(f"set_sedentary_enabled:{value}")

    def snooze_sedentary(self):
        self.calls.append("snooze_sedentary")

    def ignore_sedentary_today(self):
        self.calls.append("ignore_sedentary_today")


def _make_bundle(fid: int = 12, *, mode: str = "normal", session_active: bool = False,
                 runtime: bool = True, hot: str = "", msg: str = "") -> FeatureBundleDialog:
    store = FeatureStore(None)
    rt = None
    if runtime:
        vals = WORK_VALUES if int(fid) == 12 else GAME_VALUES
        rt = _FakeRuntime(mode=mode, session_active=session_active, values=vals)
    dlg = FeatureBundleDialog(None, FEATURES_BY_ID[int(fid)], store, runtime=rt)
    dlg._timer.stop()
    dlg._refresh_live()
    dlg._timer.stop()
    dlg._hot_key = hot
    dlg._status_msg = msg
    dlg.update()
    return dlg


def _make_info(spec=FEATURES_BY_ID[36], *, hot: str = "") -> FeatureInfoDialog:
    dlg = FeatureInfoDialog(None, spec)
    dlg._hot_key = hot
    dlg.update()
    return dlg


def _make_settings(fid_or_spec=32, *, enabled: bool = True, live: str = "",
                   hot: str = "", msg: str = "") -> FeatureSettingsDialog:
    spec = fid_or_spec if hasattr(fid_or_spec, "fid") else FEATURES_BY_ID[int(fid_or_spec)]
    store = FeatureStore(None)
    if enabled and spec.status != "暂未实现":
        store.set_enabled(spec.fid, True)
    rt = _FakeRuntime(values={spec.fid: live}) if live else None
    dlg = FeatureSettingsDialog(None, spec, store, runtime=rt)
    dlg._timer.stop()
    dlg._refresh_live()
    dlg._timer.stop()
    dlg._hot_key = hot
    dlg._status_msg = msg
    dlg.update()
    return dlg


def _render(dlg, w: float, h: float) -> QImage:
    img = QImage(int(w), int(h), QImage.Format_ARGB32_Premultiplied)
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


def _rect_eq(r: QRectF, exp: tuple[float, float, float, float], tol: float = 0.01) -> bool:
    return (abs(r.x() - exp[0]) <= tol and abs(r.y() - exp[1]) <= tol
            and abs(r.width() - exp[2]) <= tol and abs(r.height() - exp[3]) <= tol)


def _trace_draw_text(module, dlg, w: float, h: float) -> list[dict]:
    img = QImage(int(w), int(h), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    records: list[dict] = []
    orig = module.draw_text

    def spy(p, rect, text, px_size, color, **kw):
        col = color.getRgb() if isinstance(color, QColor) else None
        records.append({
            "text": str(text),
            "rect": (round(float(rect.x()), 3), round(float(rect.y()), 3),
                     round(float(rect.width()), 3), round(float(rect.height()), 3)),
            "px": px_size,
            "color": tuple(col) if col is not None else None,
            "bold": bool(kw.get("bold", False)),
            "elide": bool(kw.get("elide", False)),
        })
        return orig(p, rect, text, px_size, color, **kw)

    module.draw_text = spy
    try:
        dlg.paintEvent(None)
    finally:
        module.draw_text = orig
        painter.end()
    return records


def _trace_info_records(dlg: FeatureInfoDialog) -> list[dict]:
    records: list[dict] = []
    orig_draw = fi.draw_text
    orig_wrap = FeatureInfoDialog._draw_wrapped

    def draw_spy(p, rect, text, px_size, color, **kw):
        col = color.getRgb() if isinstance(color, QColor) else None
        records.append({
            "kind": "draw_text", "text": str(text),
            "rect": (round(float(rect.x()), 3), round(float(rect.y()), 3),
                     round(float(rect.width()), 3), round(float(rect.height()), 3)),
            "px": px_size, "color": tuple(col) if col is not None else None,
            "bold": bool(kw.get("bold", False)),
        })
        return orig_draw(p, rect, text, px_size, color, **kw)

    def wrap_spy(self, p, rect, text, px=10.5, color=None):
        actual = color if color is not None else fi.rgb(214, 232, 252)
        records.append({
            "kind": "wrapped", "text": str(text or "—"),
            "rect": (round(float(rect.x()), 3), round(float(rect.y()), 3),
                     round(float(rect.width()), 3), round(float(rect.height()), 3)),
            "px": px, "color": tuple(actual.getRgb()),
        })
        if color is None:
            return orig_wrap(self, p, rect, text, px)
        return orig_wrap(self, p, rect, text, px, color)

    fi.draw_text = draw_spy
    FeatureInfoDialog._draw_wrapped = wrap_spy
    try:
        dlg.paintEvent(None)
    finally:
        fi.draw_text = orig_draw
        FeatureInfoDialog._draw_wrapped = orig_wrap
    return records


def _spy_panels(module, monkeypatch) -> list[dict]:
    orig = module.draw_aux_panel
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


def _bundle_hit_fingerprint(dlg: FeatureBundleDialog, step: int = 4) -> str:
    digest = hashlib.sha256()
    labels: dict[str, int] = {}
    for y in range(0, int(fb.FH), step):
        for x in range(0, int(fb.FW), step):
            pos = QPointF(float(x), float(y))
            key = dlg._hit_at(pos)
            if not key and dlg._is_header_drag(pos):
                key = "drag"
            if key:
                labels[key] = labels.get(key, 0) + 1
                digest.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        digest.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return digest.hexdigest()


def _info_hit_fingerprint(dlg: FeatureInfoDialog, step: int = 4) -> str:
    digest = hashlib.sha256()
    labels: dict[str, int] = {}
    for y in range(0, int(fi.IH), step):
        for x in range(0, int(fi.IW), step):
            pos = QPointF(float(x), float(y))
            key = dlg._hit_at(pos)
            if not key and dlg._is_draggable(pos):
                key = "head"
            if key:
                labels[key] = labels.get(key, 0) + 1
                digest.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        digest.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return digest.hexdigest()


def _settings_hit_fingerprint(dlg: FeatureSettingsDialog, step: int = 4) -> str:
    digest = hashlib.sha256()
    labels: dict[str, int] = {}
    for y in range(0, int(fs.FH), step):
        for x in range(0, int(fs.FW), step):
            pos = QPointF(float(x), float(y))
            key = dlg._hit_at(pos)
            if not key and dlg._is_draggable(pos):
                key = "head"
            if key:
                labels[key] = labels.get(key, 0) + 1
                digest.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        digest.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return digest.hexdigest()


# ----------------------------------------------------------------------
# 1. 规格、窗口尺寸、布局、热区、定时器与公共 API 不变
# ----------------------------------------------------------------------
def test_layout_sizes_hit_maps_timers_and_public_api_preserved(qapp, isolated_manager):
    # ---------- 模块级常量 / 公共函数 / 类名 ----------
    assert (fb.FW, fb.FH) == (620.0, 660.0)
    assert (fb._MARGIN, fb._INNER_W, fb._COL_GAP, fb._COL_W) == (26, 568, 10, 279)
    assert _rect_eq(fb._HERO_RECT, (26.0, 56.0, 568.0, 92.0))
    assert _rect_eq(fb._HEAD_CLOSE_RECT, (570.0, 16.0, 28.0, 28.0))
    assert _rect_eq(fb._BOOK_RECT, (534.0, 16.0, 28.0, 28.0))
    assert _rect_eq(fb._SETTINGS_RECT, (498.0, 16.0, 28.0, 28.0))
    assert _rect_eq(fb._SAVE_RECT, (492.0, 612.0, 102.0, 32.0))
    assert fb.SAVE_LABEL == "保存并关闭"
    assert callable(bundle_layout) and callable(card_for) and callable(param_widgets)
    assert callable(display_param_value)
    assert len(bundle_layout(12)) == 5 and len(bundle_layout(17)) == 6
    assert card_for(12, 14) is not None and card_for(17, 18) is not None
    row, minus_r, value_r, plus_r = param_widgets(fb._HERO_RECT, 0)
    assert row.width() == fb._HERO_RECT.width() - 24
    assert minus_r.width() == plus_r.width() == 22.0

    assert (fi.IW, fi.IH) == (460.0, 412.0)
    assert _rect_eq(fi.close_rect(), (410.0, 16.0, 28.0, 28.0))
    assert _rect_eq(fi.what_card_rect(), (26.0, 86.0, 408.0, 116.0))
    assert _rect_eq(fi.how_card_rect(), (26.0, 238.0, 408.0, 148.0))

    assert (fs.FW, fs.FH) == (600.0, 330.0)
    assert _rect_eq(fs._CLOSE_RECT, (550.0, 16.0, 28.0, 28.0))
    assert _rect_eq(fs._BOOK_RECT, (514.0, 16.0, 28.0, 28.0))
    assert _rect_eq(fs._SETTINGS_RECT, (478.0, 16.0, 28.0, 28.0))
    assert _rect_eq(fs._ENABLE_RECT, (528.0, 61.0, 42.0, 22.0))
    assert _rect_eq(fs._ACTION_RECT, (334.0, 278.0, 128.0, 32.0))
    assert _rect_eq(fs._SAVE_RECT, (472.0, 278.0, 102.0, 32.0))
    assert _rect_eq(fs._SNOOZE_RECT, (26.0, 280.0, 94.0, 28.0))
    assert _rect_eq(fs._IGNORE_RECT, (128.0, 280.0, 94.0, 28.0))
    assert _rect_eq(fs.book_rect(), (514.0, 16.0, 28.0, 28.0))
    assert _rect_eq(fs.settings_rect(), (478.0, 16.0, 28.0, 28.0))
    assert fs.SAVE_LABEL == "保存并关闭"
    assert issubclass(FeatureBundleDialog, QDialog)
    assert issubclass(FeatureInfoDialog, QDialog)
    assert issubclass(FeatureSettingsDialog, QDialog)

    # ---------- 窗口尺寸 / 标题 / min-max / opacity ----------
    d = _make_bundle(12, mode="work")
    try:
        assert d.windowTitle() == "任务模式"
        assert (d.width(), d.height()) == (620, 660)
        assert (d.minimumWidth(), d.minimumHeight()) == (620, 660)
        assert (d.maximumWidth(), d.maximumHeight()) == (620, 660)
        assert d.windowOpacity() == pytest.approx(1.0)
        assert d._timer.interval() == 600
        assert d._hit_at(fb._HEAD_CLOSE_RECT.center()) == "close"
        assert d._hit_at(fb._BOOK_RECT.center()) == "book"
        assert d._hit_at(fb._SETTINGS_RECT.center()) == "settings"
        assert d._hit_at(fb._SAVE_RECT.center()) == "save"
        btn = card_for(12, 12).button_rect
        assert btn is not None and d._hit_at(btn.center()) == "act:toggle_work"
        assert d._hit_at(fb._SAVE_RECT.center() + QPointF(-30, -20)) == ""
        assert d._is_header_drag(QPointF(120.0, 24.0)) is True
        assert d._is_header_drag(fb._HEAD_CLOSE_RECT.center()) is False
    finally:
        d.close()

    d = _make_bundle(17)
    try:
        assert d.windowTitle() == "游戏模式"
        assert (d.width(), d.height()) == (620, 660)
        assert d.windowOpacity() == pytest.approx(1.0)
    finally:
        d.close()

    for state, fid in (("work", 12), ("game", 17), ("work_no_runtime", 12)):
        d = _make_bundle(fid, runtime=(state != "work_no_runtime"))
        try:
            assert _bundle_hit_fingerprint(d) == BUNDLE_HIT_SHA[state]
        finally:
            d.close()

    for spec, state in ((FEATURES_BY_ID[36], "spec36"), (None, "no_spec")):
        d = _make_info(spec)
        try:
            assert d.windowTitle() == ("动态识别 · 功能说明" if spec is not None else "")
            assert (d.width(), d.height()) == (460, 412)
            assert (d.minimumWidth(), d.minimumHeight()) == (460, 412)
            assert (d.maximumWidth(), d.maximumHeight()) == (460, 412)
            assert d.windowOpacity() == pytest.approx(1.0)
            assert d._hit_at(fi._CLOSE_RECT.center()) == "close"
            assert d._hit_at(QPointF(200.0, 200.0)) == ""
            assert d._is_draggable(QPointF(120.0, 24.0)) is True
            assert d._is_draggable(QPointF(120.0, 200.0)) is False
            assert _info_hit_fingerprint(d) == INFO_HIT_SHA
            assert not hasattr(d, "_timer")
        finally:
            d.close()

    for fid, state in ((33, "fid33_empty"), (33, "fid33_unavailable"), (32, "fid32_default"),
                       (36, "fid36_default"), (38, "fid38_default"), (23, "fid23_default"),
                       (27, "fid27_default")):
        if state == "fid33_unavailable":
            spec = dataclasses.replace(FEATURES_BY_ID[33], status="暂未实现")
            d = _make_settings(spec, enabled=False)
        else:
            d = _make_settings(fid, enabled=True)
        try:
            assert (d.width(), d.height()) == (600, 330)
            assert (d.minimumWidth(), d.minimumHeight()) == (600, 330)
            assert (d.maximumWidth(), d.maximumHeight()) == (600, 330)
            assert d.windowOpacity() == pytest.approx(1.0)
            assert d._timer.interval() == 600
            assert d._hit_at(fs._CLOSE_RECT.center()) == "close"
            assert d._hit_at(fs._BOOK_RECT.center()) == "book"
            assert d._hit_at(fs._SETTINGS_RECT.center()) == "settings"
            assert d._hit_at(fs._SAVE_RECT.center()) == "save"
            assert _settings_hit_fingerprint(d) == SETTINGS_HIT_SHA[state]
        finally:
            d.close()

    # 定时器在 show 启动 / hide 停止（原生命周期不变）
    rt = _FakeRuntime(values=WORK_VALUES)
    b = FeatureBundleDialog(None, FEATURES_BY_ID[12], FeatureStore(None), runtime=rt)
    try:
        assert not b._timer.isActive()
        b.show()
        qapp.processEvents()
        assert b._timer.isActive() and b._timer.interval() == 600
        b.hide()
        qapp.processEvents()
        assert not b._timer.isActive()
    finally:
        b.close()
    s = FeatureSettingsDialog(None, FEATURES_BY_ID[32], FeatureStore(None),
                              runtime=_FakeRuntime(values={32: "已坐 12 分钟"}))
    try:
        assert not s._timer.isActive()
        s.show()
        qapp.processEvents()
        assert s._timer.isActive() and s._timer.interval() == 600
        s.hide()
        qapp.processEvents()
        assert not s._timer.isActive()
    finally:
        s.close()


# ----------------------------------------------------------------------
# 2. FeatureBundleDialog：Token 使用、语义色、hover 与旧底板移除
# ----------------------------------------------------------------------
def test_bundle_containers_use_aux_tokens_and_semantic_accents(qapp, isolated_manager, monkeypatch):
    calls = _spy_panels(fb, monkeypatch)
    ct_calls = _spy_current_tokens(fb, monkeypatch)

    work = _make_bundle(12, mode="work")
    try:
        img = _render(work, fb.FW, fb.FH)
        assert _digest(img) == BUNDLE_HASH_AFTER["glass_work_active"]
        assert len(ct_calls) == 2 and all(tk.style == "glass" for tk in ct_calls)
        panels = [c for c in calls if c["role"] == "panel"]
        muted = [c for c in calls if c["role"] == "muted"]
        cards = [c for c in calls if c["role"] == "card"]
        assert len(panels) == 1
        hero = panels[0]
        assert _rect_eq(hero["rect"], (26.0, 56.0, 568.0, 92.0))
        assert hero["tokens"] is not None and hero["tokens"].style == "glass"
        assert hero["accent"] == [86, 224, 255, 255]
        assert hero["glow"] is True
        assert not hero["hover"] and not hero["selected"] and not hero["disabled"]

        # 徽标 + 5 个参数行使用 muted Token
        assert len(muted) == 1 + 5
        assert _rect_eq(muted[0]["rect"], (426.0, 70.0, 150.0, 24.0))
        assert muted[0]["radius"] == 12.0 and muted[0]["border"] is False
        assert muted[0]["accent"] is None and muted[0]["tokens"].style == "glass"
        expected_rows = []
        for card in bundle_layout(12):
            for i in range(len(card.params)):
                expected_rows.append(param_widgets(card.rect, i)[0])
        assert [_rect_eq(c["rect"], (r.x(), r.y(), r.width(), r.height())) for c, r in zip(muted[1:], expected_rows)]
        assert len(expected_rows) == 5
        assert all(c["role"] == "muted" and not c["disabled"] and not c["hover"] for c in muted[1:])

        assert len(cards) == 5
        layouts = bundle_layout(12)
        for call, card in zip(cards, layouts):
            assert _rect_eq(call["rect"], (card.rect.x(), card.rect.y(), card.rect.width(), card.rect.height()))
            assert call["accent"] == [86, 224, 255, 255]
            assert call["tokens"].style == "glass"
            assert not call["hover"] and not call["selected"] and not call["disabled"] and not call["glow"]
    finally:
        work.close()

    # hover 功能卡：仅被悬停的卡片传 hover=True，其余卡片/面板不变
    calls.clear(); ct_calls.clear()
    hov = _make_bundle(12, mode="work", hot="param:14:min_hold_s:+",
                       msg="参数已修改，点击「保存并关闭」生效")
    try:
        img = _render(hov, fb.FW, fb.FH)
        assert _digest(img) == BUNDLE_HASH_AFTER["glass_work_hover_card"]
        cards = [c for c in calls if c["role"] == "card"]
        assert [c["hover"] for c in cards] == [False, False, True, False, False]
        assert all(c["role"] in ("panel", "muted", "card") for c in calls)
    finally:
        hov.close()

    # 游戏模式：Hero / 功能卡使用游戏紫 accent
    calls.clear(); ct_calls.clear()
    game = _make_bundle(17, mode="game", session_active=True)
    try:
        _render(game, fb.FW, fb.FH)
        hero = next(c for c in calls if c["role"] == "panel")
        assert hero["accent"] == [172, 146, 255, 255] and hero["glow"] is True
        game_cards = [c for c in calls if c["role"] == "card"]
        assert len(game_cards) == 6
        assert all(c["accent"] == [172, 146, 255, 255] for c in game_cards)
        assert len([c for c in calls if c["role"] == "muted" and c["radius"] != 12.0]) == 5
    finally:
        game.close()

    # 旧硬编码深蓝底板/独立强调色实线框已移除；统一接入现有 Token API
    hero_src = inspect.getsource(FeatureBundleDialog._paint_hero)
    cards_src = inspect.getsource(FeatureBundleDialog._paint_cards)
    for banned in ("rgb(10, 16, 30, 44", "rgb(10, 16, 30, 34", "rgb(10, 16, 30, 36",
                   "rounded_path(r, 14.0)"):
        assert banned not in hero_src, f"_paint_hero 仍含旧底板: {banned}"
    for banned in ("rgb(10, 16, 30, 46", "rgb(10, 16, 30, 36", "rgb(10, 16, 30, 40",
                   "rounded_path(r, 12.0)", "drawRoundedRect(row, 7.0, 7.0)"):
        assert banned not in cards_src, f"_paint_cards 仍含旧底板: {banned}"
    for required in ("draw_aux_panel", 'role="panel"', 'role="muted"', "current_tokens",
                     "tk.alpha_for", "accent", "glow=active"):
        assert required in hero_src, f"_paint_hero 缺少: {required}"
    for required in ("draw_aux_panel", 'role="card"', 'role="muted"', "current_tokens",
                     "tk.alpha_for", "hover=hot", "accent=accent"):
        assert required in cards_src, f"_paint_cards 缺少: {required}"
    assert "AuxThemeManager" not in hero_src + cards_src
    assert "setStyleSheet" not in hero_src + cards_src


def test_bundle_semantic_colors_texts_hover_and_special_regions(qapp, isolated_manager):
    # 状态色/分类色/无运行时颜色保持不变
    d = _make_bundle(12, mode="work")
    try:
        assert d._accent().getRgb()[:3] == (86, 224, 255)
        texts = _trace_draw_text(fb, d, fb.FW, fb.FH)
        tmap = {t["text"]: t for t in texts}
        assert tmap["工作中"]["color"] == (126, 244, 214, 255)
        assert tmap["专注度 82"]["color"] == (160, 242, 255, 255)
        assert d._action_label("toggle_work") == "退出工作模式"
        assert "整合 10 项功能" in tmap
        assert tmap["整合 10 项功能"]["color"] == (186, 232, 248, 255)
        img = _render(d, fb.FW, fb.FH)
        assert _px(img, 41, 100) == (73, 183, 210, 250)
    finally:
        d.close()

    d = _make_bundle(12, mode="normal")
    try:
        tmap = {t["text"]: t for t in _trace_draw_text(fb, d, fb.FW, fb.FH)}
        assert tmap["未开启"]["color"] == (170, 190, 216, 255)
        assert d._action_label("toggle_work") == "进入工作模式"
    finally:
        d.close()

    d = _make_bundle(12, runtime=False)
    try:
        records = _trace_draw_text(fb, d, fb.FW, fb.FH)
        dash_records = [r for r in records if r["text"] == "—"]
        # 非全宽卡（13/14/15）无运行时数据使用灰蓝；全宽日报卡沿用原固定青色
        assert len(dash_records) == 5
        assert all(r["color"] == (138, 160, 190, 255) for r in dash_records if r["px"] == 14.6)
        assert [r["color"] for r in dash_records if r["px"] == 13.8] == [(160, 242, 255, 255)]
        tmap = {r["text"]: r for r in records}
        assert "运行时未接入" in next(t for t in tmap if "运行时未接入" in t)
    finally:
        d.close()

    game = _make_bundle(17, mode="game", session_active=True)
    try:
        assert game._accent().getRgb()[:3] == (172, 146, 255)
        tmap = {t["text"]: t for t in _trace_draw_text(fb, game, fb.FW, fb.FH)}
        assert tmap["游戏中"]["color"] == (126, 244, 214, 255)
        assert game._action_label("toggle_game") == "退出游戏模式"
        assert game._action_label("game_session") == "结束本局"
        img = _render(game, fb.FW, fb.FH)
        assert _px(img, 41, 100) == (139, 123, 210, 250)
    finally:
        game.close()

    # 悬停卡与普通卡像素可区分，且不污染其他卡片（Token hover + 顶部分类线）
    normal = _make_bundle(12, mode="work")
    hover = _make_bundle(12, mode="work", hot="param:14:min_hold_s:+")
    try:
        im_n = _render(normal, fb.FW, fb.FH)
        im_h = _render(hover, fb.FW, fb.FH)
        assert _px(im_n, 40, 310) == (31, 41, 54, 232)
        assert _px(im_h, 40, 310) == (43, 51, 65, 233)
        assert _px(im_n, 330, 310) == _px(im_h, 330, 310) == (31, 41, 54, 232)
        assert normal._hot_key == "" and hover._hot_key == "param:14:min_hold_s:+"
    finally:
        normal.close()
        hover.close()

    # 这三个功能窗口没有独立图表/动画/3D 画布；未引入任何子画布或 role="canvas"
    for cls in (FeatureBundleDialog, FeatureInfoDialog, FeatureSettingsDialog):
        src = inspect.getsource(cls)
        for banned in ("QOpenGLWidget", "QGraphicsView", "QChart", "QPropertyAnimation",
                       'role="canvas"', "draw_aux_panel(p, r, role=\"canvas\""):
            assert banned not in src
    # 三窗口均无任何新增子 QWidget 画布（全部由 paintEvent 绘制）
    for dlg in (_make_bundle(12), _make_info(), _make_settings(32)):
        try:
            assert dlg.findChildren(QWidget) == []
        finally:
            dlg.close()

    # 实时刷新仍由原 600ms 定时器驱动，_refresh_live 使用 runtime.snapshot() 原逻辑
    rt = _FakeRuntime(mode="normal", values=WORK_VALUES)
    d = FeatureBundleDialog(None, FEATURES_BY_ID[12], FeatureStore(None), runtime=rt)
    try:
        assert d._snap_mode == "normal" and d._live[14] == "有效 36 分钟"
        rt.mode = "work"
        rt._values[14] = "有效 44 分钟"
        d._refresh_live()
        assert d._live[14] == "有效 44 分钟" and d._active() is True
    finally:
        d.close()
    rt2 = _FakeRuntime(values={32: "已坐 3 分钟"})
    s = FeatureSettingsDialog(None, FEATURES_BY_ID[32], FeatureStore(None), runtime=rt2)
    try:
        assert s._live_text == "已坐 3 分钟"
        rt2._values[32] = "已坐 9 分钟"
        s._refresh_live()
        assert s._live_text == "已坐 9 分钟"
    finally:
        s.close()


# ----------------------------------------------------------------------
# 3. FeatureInfoDialog：说明卡片 / 分隔线 / set_spec / 文案
# ----------------------------------------------------------------------
def test_info_containers_divider_texts_and_page_switch_use_tokens(qapp, isolated_manager, monkeypatch):
    calls = _spy_panels(fi, monkeypatch)
    ct_calls = _spy_current_tokens(fi, monkeypatch)
    d = _make_info(FEATURES_BY_ID[36])
    try:
        img = _render(d, fi.IW, fi.IH)
        assert _digest(img) == INFO_HASH_AFTER["glass_spec36"]
        assert len(calls) == 2
        assert [c["role"] for c in calls] == ["card", "card"]
        assert _rect_eq(calls[0]["rect"], (26.0, 86.0, 408.0, 116.0))
        assert _rect_eq(calls[1]["rect"], (26.0, 238.0, 408.0, 148.0))
        assert all(c["tokens"].style == "glass" for c in calls)
        for c in calls:
            assert not c["hover"] and not c["selected"] and not c["disabled"] and not c["glow"]
            assert c["accent"] is None
        # header 分隔线 1 次 + 两张说明卡各 1 次
        assert len(ct_calls) == 3 and all(tk.style == "glass" for tk in ct_calls)
        assert d.windowOpacity() == pytest.approx(1.0)
    finally:
        d.close()

    calls.clear(); ct_calls.clear()
    no_spec = _make_info(None)
    try:
        img = _render(no_spec, fi.IW, fi.IH)
        assert _digest(img) == INFO_HASH_AFTER["glass_no_spec"]
        assert calls == []
        assert len(ct_calls) == 1 and ct_calls[0].style == "glass"
        records = _trace_info_records(no_spec)
        fallback = [r for r in records if r["kind"] == "draw_text"]
        assert any(r["text"] == "未选择功能" and r["color"] == (150, 176, 212, 255)
                   and _rect_eq(QRectF(*r["rect"]), (26.0, 86.0, 408.0, 116.0)) for r in fallback)
    finally:
        no_spec.close()

    # 说明卡片 / 分隔线源码守卫：旧深蓝卡片底板和白色渐变分隔线已替换为 Token
    card_src = inspect.getsource(FeatureInfoDialog._paint_card)
    for banned in ("rgb(10, 16, 30, 34)", "rgb(255, 255, 255, 26)", "rounded_path(card, 12.0)"):
        assert banned not in card_src
    for required in ("draw_aux_panel", 'role="card"', "current_tokens"):
        assert required in card_src
    header_src = inspect.getsource(FeatureInfoDialog._paint_header)
    for banned in ("QColor(255, 255, 255, 32)", "QPen(sep, 0.8)", "QColor(255, 255, 255, 0)"):
        assert banned not in header_src
    assert "tk.border" in header_src and "tk.hairline_width" in header_src
    assert "QLinearGradient(22.0, 0.0, IW - 22.0, 0.0)" in header_src

    # 说明文案与标题、换行文本区域保持原样
    d = _make_info(FEATURES_BY_ID[36])
    try:
        records = _trace_info_records(d)
        wrapped = [r for r in records if r["kind"] == "wrapped"]
        assert [r["text"] for r in wrapped] == [FEATURES_BY_ID[36].what, FEATURES_BY_ID[36].how]
        assert all(r["px"] == 10.5 and r["color"] == (214, 232, 252, 255) for r in wrapped)
        assert _rect_eq(QRectF(*wrapped[0]["rect"]), (40.0, 96.0, 380.0, 98.0))
        assert _rect_eq(QRectF(*wrapped[1]["rect"]), (40.0, 248.0, 380.0, 130.0))
        texts = [r for r in records if r["kind"] == "draw_text"]
        for rec in texts:
            assert rec["text"] == "动态识别"
            assert _rect_eq(QRectF(*rec["rect"]), (112.0, 19.0, 284.0, 16.0))
            assert rec["px"] == 9.8 and rec["color"] == (156, 194, 232, 255)
    finally:
        d.close()

    # set_spec 页面切换保留：标题、spec 与绘制内容同步更新
    d = _make_info(FEATURES_BY_ID[36])
    try:
        assert d.windowTitle() == "动态识别 · 功能说明"
        before_hash = _digest(_render(d, fi.IW, fi.IH))
        d.set_spec(FEATURES_BY_ID[7])
        assert d.spec.fid == 7 and d.windowTitle() == "实时 HRV 计算 · 功能说明"
        assert d.spec.what == FEATURES_BY_ID[7].what and d.spec.how == FEATURES_BY_ID[7].how
        after_hash = _digest(_render(d, fi.IW, fi.IH))
        assert after_hash != before_hash
        wrapped = [r for r in _trace_info_records(d) if r["kind"] == "wrapped"]
        assert [r["text"] for r in wrapped] == [FEATURES_BY_ID[7].what, FEATURES_BY_ID[7].how]
        assert d.windowOpacity() == pytest.approx(1.0)
    finally:
        d.close()


# ----------------------------------------------------------------------
# 4. FeatureSettingsDialog：标签 / 参数行 / disabled / 语义色 / 控件保护
# ----------------------------------------------------------------------
def test_settings_containers_disabled_state_and_semantic_colors(qapp, isolated_manager, monkeypatch):
    calls = _spy_panels(fs, monkeypatch)
    ct_calls = _spy_current_tokens(fs, monkeypatch)
    d = _make_settings(32, enabled=True, live="已坐 12 分钟")
    try:
        img = _render(d, fs.FW, fs.FH)
        assert _digest(img) == SETTINGS_HASH_AFTER["glass_fid32_default"]
        assert len(ct_calls) == 2 and all(tk.style == "glass" for tk in ct_calls)
        assert len(calls) == 1 + 5
        pill = calls[0]
        assert pill["role"] == "muted"
        assert _rect_eq(pill["rect"], (26.0, 55.0, 84.0, 22.0))
        assert pill["radius"] == 11.0 and pill["border"] is False
        assert pill["tokens"].style == "glass" and pill["accent"] is None
        rows = calls[1:]
        assert [c["role"] for c in rows] == ["muted"] * 5
        for i, c in enumerate(rows):
            assert c["disabled"] is False and c["hover"] is False
            assert c["tokens"].style == "glass" and c["accent"] is None
            assert _rect_eq(c["rect"], (26.0, 142.0 + i * 27.0, 548.0, 24.0))
    finally:
        d.close()

    # 不可用功能 + 带参数：参数行容器使用 disabled Token
    calls.clear(); ct_calls.clear()
    unavailable = dataclasses.replace(FEATURES_BY_ID[7], status="暂未实现")
    d = _make_settings(unavailable, enabled=False)
    try:
        _render(d, fs.FW, fs.FH)
        assert d._available is False
        rows = [c for c in calls if c["role"] == "muted" and c["rect"].y() >= fs._PARAM_TOP]
        assert rows and all(c["disabled"] is True for c in rows)
        assert len(rows) == len(FEATURES_BY_ID[7].params)
    finally:
        d.close()

    # 无参数功能只绘制分类 pill，不绘制参数行
    calls.clear(); ct_calls.clear()
    empty = _make_settings(33, enabled=False)
    try:
        _render(empty, fs.FW, fs.FH)
        assert len(calls) == 1 and _rect_eq(calls[0]["rect"], (26.0, 55.0, 84.0, 22.0))
    finally:
        empty.close()

    # 可用性/禁用态镜像：未实现功能禁用且无动作区
    d = _make_settings(dataclasses.replace(FEATURES_BY_ID[33], status="暂未实现"), enabled=False)
    try:
        assert d._available is False and d._show_action is False
        assert _digest(_render(d, fs.FW, fs.FH)) == SETTINGS_HASH_AFTER["glass_fid33_unavailable"]
        assert d.windowOpacity() == pytest.approx(1.0)
    finally:
        d.close()

    # 语义色与文案：分类青、实时状态青、状态提示青、参数标签与开关文字原色保留
    d = _make_settings(32, enabled=True, live="已坐 12 分钟", msg="已修改启用状态，点击「保存并关闭」生效")
    try:
        texts = _trace_draw_text(fs, d, fs.FW, fs.FH)
        tmap = {t["text"]: t for t in texts}
        assert tmap["健康提醒"]["color"] == (170, 232, 246, 255)
        assert tmap["状态：可用"]["color"] == (150, 176, 212, 255)
        assert tmap["启用此功能"]["color"] == (205, 226, 252, 255)
        live_txt = next(t for t in tmap if t.startswith("当前："))
        assert live_txt == "当前：已坐 12 分钟" and tmap[live_txt]["color"] == (162, 244, 255, 255)
        assert tmap["已修改启用状态，点击「保存并关闭」生效"]["color"] == (162, 244, 255, 255)
        for label in ("连续多久提醒", "起身判定", "延迟提醒", "免打扰开始", "免打扰结束"):
            assert tmap[label]["color"] == (196, 216, 242, 255)
    finally:
        d.close()

    # 旧参数行深色底板/白色描边已替换为 Token；pill 青色描边语义保留
    header_src = inspect.getsource(FeatureSettingsDialog._paint_header)
    params_src = inspect.getsource(FeatureSettingsDialog._paint_params)
    for banned in ("rgb(10, 16, 30, 34)", "rgb(120, 220, 255, 46)"):
        assert banned not in header_src
    for required in ("draw_aux_panel", 'role="muted"', 'radius=11.0', "border=False",
                     "current_tokens", "tk.alpha_for(46)", "rgb(120, 220, 255"):
        assert required in header_src
    for banned in ("rgb(10, 16, 30, 26)", "rgb(255, 255, 255, 24)",
                   "rounded_path(r, 9.0)", "drawRoundedRect"):
        assert banned not in params_src
    for required in ("draw_aux_panel", 'role="muted"', "disabled=not self._available",
                     "current_tokens", "paint_neon_button", "paint_toggle_switch"):
        assert required in params_src
    assert "AuxThemeManager" not in header_src + params_src
    assert "setStyleSheet" not in header_src + params_src


# ----------------------------------------------------------------------
# 5. 四主题渲染、像素响应与无 canvas 约束
# ----------------------------------------------------------------------
def test_three_windows_four_themes_render_and_tokens_drive_containers(
    qapp, isolated_manager, monkeypatch
):
    b_calls = _spy_panels(fb, monkeypatch)
    i_calls = _spy_panels(fi, monkeypatch)
    s_calls = _spy_panels(fs, monkeypatch)
    b_ct = _spy_current_tokens(fb, monkeypatch)
    i_ct = _spy_current_tokens(fi, monkeypatch)
    s_ct = _spy_current_tokens(fs, monkeypatch)

    for theme, cfg in THEME_CONFIGS.items():
        isolated_manager.preview(cfg)
        # Bundle
        b_calls.clear(); b_ct.clear()
        b = _make_bundle(12, mode="work")
        try:
            im = _render(b, fb.FW, fb.FH)
            assert _digest(im) == BUNDLE_HASH_AFTER[f"{theme}_work_active"]
            assert len(b_ct) == 2 and all(tk.style == theme for tk in b_ct)
            assert all(c["role"] in ("panel", "card", "muted") for c in b_calls)
            assert all(c["tokens"] is not None and c["tokens"].style == theme for c in b_calls)
            assert _px(im, 60, 140) == CONTAINER_PIXELS[theme]["bundle_hero"]
            assert _px(im, 40, 310) == CONTAINER_PIXELS[theme]["bundle_card14"]
            assert _px(im, 60, 363) == CONTAINER_PIXELS[theme]["bundle_param"]
            if theme == "custom":
                assert im.pixelColor(60, 140).blue() > im.pixelColor(60, 140).green()
            assert b.windowOpacity() == pytest.approx(1.0)
        finally:
            b.close()

        # Info
        i_calls.clear(); i_ct.clear()
        info = _make_info(FEATURES_BY_ID[36])
        try:
            im = _render(info, fi.IW, fi.IH)
            assert _digest(im) == INFO_HASH_AFTER[f"{theme}_spec36"]
            assert len(i_ct) == 3 and all(tk.style == theme for tk in i_ct)
            assert len(i_calls) == 2 and all(c["role"] == "card" for c in i_calls)
            assert all(c["tokens"] is not None and c["tokens"].style == theme for c in i_calls)
            assert _px(im, 40, 260) == CONTAINER_PIXELS[theme]["info_card"]
            assert _px(im, 230, 54) == CONTAINER_PIXELS[theme]["info_sep"]
            assert info.windowOpacity() == pytest.approx(1.0)
        finally:
            info.close()

        # Settings
        s_calls.clear(); s_ct.clear()
        st = _make_settings(32, enabled=True, live="已坐 12 分钟")
        try:
            im = _render(st, fs.FW, fs.FH)
            assert _digest(im) == SETTINGS_HASH_AFTER[f"{theme}_fid32_default"]
            assert len(s_ct) == 2 and all(tk.style == theme for tk in s_ct)
            assert len(s_calls) == 6
            assert all(c["role"] == "muted" and c["tokens"].style == theme for c in s_calls)
            assert _px(im, 300, 153) == CONTAINER_PIXELS[theme]["settings_row"]
            assert st.windowOpacity() == pytest.approx(1.0)
        finally:
            st.close()

    isolated_manager.cancel_preview()
    # 四种主题整窗摘要互不相同（主题确实驱动画面变化）
    for table, key in ((BUNDLE_HASH_AFTER, "work_active"), (INFO_HASH_AFTER, "spec36"),
                       (SETTINGS_HASH_AFTER, "fid32_default")):
        values = [table[f"{t}_{key}"] for t in THEME_CONFIGS]
        assert len(set(values)) == 4

    # hover 状态画面与默认态不同且仍按主题渲染
    isolated_manager.preview(THEME_CONFIGS["glass"])
    hover_b = _make_bundle(12, mode="work", hot="param:14:min_hold_s:+",
                           msg="参数已修改，点击「保存并关闭」生效")
    hover_s = _make_settings(32, enabled=True, live="已坐 12 分钟", hot="param:minutes:+")
    try:
        assert _digest(_render(hover_b, fb.FW, fb.FH)) == BUNDLE_HASH_AFTER["glass_work_hover_card"]
        assert _digest(_render(hover_s, fs.FW, fs.FH)) == SETTINGS_HASH_AFTER["glass_fid32_hover_param"]
    finally:
        hover_b.close()
        hover_s.close()


# ----------------------------------------------------------------------
# 6. 按钮状态 / 悬停 / 点击 / 参数读写 / 页面切换行为保留
# ----------------------------------------------------------------------
def test_entries_hover_click_parameter_io_and_page_switches_preserved(qapp, isolated_manager):
    # ---------- FeatureBundleDialog ----------
    store = FeatureStore(None)
    rt = _FakeRuntime(mode="normal", values=WORK_VALUES)
    d = FeatureBundleDialog(None, FEATURES_BY_ID[12], store, runtime=rt)
    d.show(); qapp.processEvents()
    d._timer.stop()
    try:
        # 悬停：参数按钮光标/热键；标题栏拖拽光标；离开恢复
        card14 = card_for(12, 14)
        plus_r = param_widgets(card14.rect, 0)[3]
        ev = QMouseEvent(QEvent.MouseMove, plus_r.center(), plus_r.center(),
                         Qt.NoButton, Qt.NoButton, Qt.NoModifier)
        d.mouseMoveEvent(ev)
        assert d._hot_key == "param:14:min_hold_s:+" and d.cursor().shape() == Qt.PointingHandCursor
        d._hot_key = ""  # 便于验证点击修改参数
        ev_top = QMouseEvent(QEvent.MouseMove, QPointF(120.0, 24.0), QPointF(120.0, 24.0),
                             Qt.NoButton, Qt.NoButton, Qt.NoModifier)
        d.mouseMoveEvent(ev_top)
        assert d._hot_key == "" and d.cursor().shape() == Qt.SizeAllCursor
        d.leaveEvent(QEvent(QEvent.Leave))
        assert d._hot_key == "" and d.cursor().shape() == Qt.ArrowCursor

        # 参数 +：写入内存并提示保存；保存写 store 后关闭
        old = d._params[(14, "min_hold_s")]
        step = card14.params[0].step
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier, plus_r.center().toPoint())
        qapp.processEvents()
        assert d._params[(14, "min_hold_s")] == old + step
        assert "参数已修改" in d._status_msg
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier, fb._SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert store.param(14, "min_hold_s") == old + step
        assert d.isVisible() is False
    finally:
        d.close()

    # 快捷动作：调用原 runtime 方法且不关闭窗口
    rt = _FakeRuntime(mode="normal", values=WORK_VALUES)
    d = FeatureBundleDialog(None, FEATURES_BY_ID[12], FeatureStore(None), runtime=rt)
    d.show(); qapp.processEvents(); d._timer.stop()
    try:
        btn = card_for(12, 12).button_rect
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier, btn.center().toPoint())
        qapp.processEvents()
        assert rt.mode == "work" and d._snap_mode == "work"
        assert "已进入工作模式" in d._status_msg and d.isVisible()
        assert d._action_label("toggle_work") == "退出工作模式"
    finally:
        d.close()

    # 书本入口打开说明窗并跟随关闭；关闭键/Esc 关闭；顶部拖拽仍可移动
    d = FeatureBundleDialog(None, FEATURES_BY_ID[12], FeatureStore(None), runtime=_FakeRuntime(values=WORK_VALUES))
    d.show(); qapp.processEvents(); d._timer.stop()
    try:
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier, fb._BOOK_RECT.center().toPoint())
        qapp.processEvents()
        info = d._info_window
        assert isinstance(info, FeatureInfoDialog) and info.isVisible() and info.spec is d.spec
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier, fb._HEAD_CLOSE_RECT.center().toPoint())
        qapp.processEvents()
        assert not d.isVisible()
        assert not info.isVisible()
        assert not d._timer.isActive()
    finally:
        d.close()

    d = FeatureBundleDialog(None, FEATURES_BY_ID[12], FeatureStore(None), runtime=_FakeRuntime(values=WORK_VALUES))
    d.show(); qapp.processEvents(); d._timer.stop()
    try:
        QTest.keyClick(d, Qt.Key_Escape)
        qapp.processEvents()
        assert not d.isVisible()
    finally:
        d.close()

    # ---------- FeatureInfoDialog 关闭 / Esc / 拖拽 ----------
    info = FeatureInfoDialog(None, FEATURES_BY_ID[36])
    info.show(); qapp.processEvents()
    try:
        QTest.mouseClick(info, Qt.LeftButton, Qt.NoModifier, fi._CLOSE_RECT.center().toPoint())
        qapp.processEvents()
        assert not info.isVisible()
    finally:
        info.close()
    info = FeatureInfoDialog(None, FEATURES_BY_ID[36])
    info.show(); qapp.processEvents()
    try:
        QTest.keyClick(info, Qt.Key_Escape)
        qapp.processEvents()
        assert not info.isVisible()
    finally:
        info.close()

    # ---------- FeatureSettingsDialog ----------
    store = FeatureStore(None)
    rt = _FakeRuntime(values={7: "监测中"})
    d = FeatureSettingsDialog(None, FEATURES_BY_ID[7], store, runtime=rt)
    d.show(); qapp.processEvents(); d._timer.stop()
    try:
        assert d._enabled is False and store.enabled(7) is False
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier, fs._ENABLE_RECT.center().toPoint())
        assert d._enabled is True
        cr = d._param_control_rect(0)
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier,
                         QPoint(int(cr.right() - 10), int(cr.center().y())))
        assert d._params["window_s"] == 35
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier, fs._SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert store.enabled(7) is True and store.param(7, "window_s") == 35
        assert d.isVisible() is False
    finally:
        d.close()

    # choice / bool 控件、路径选择（mock QFileDialog）读写逻辑不变
    store = FeatureStore(None)
    d = FeatureSettingsDialog(None, FEATURES_BY_ID[36], store, runtime=_FakeRuntime(values={36: "识别中"}))
    d.show(); qapp.processEvents(); d._timer.stop()
    try:
        old = d._params["rollover_time"]
        cr = d._param_control_rect(2)
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier,
                         QPoint(int(cr.right() - 10), int(cr.center().y())))
        assert d._params["rollover_time"] != old
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier, fs._SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert store.param(36, "rollover_time") == d._params["rollover_time"]
    finally:
        d.close()

    store = FeatureStore(None)
    d = FeatureSettingsDialog(None, FEATURES_BY_ID[27], store, runtime=_FakeRuntime(values={27: "转场就绪"}))
    d.show(); qapp.processEvents(); d._timer.stop()
    try:
        old = d._params["enabled"]
        cr = d._param_control_rect(2)
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier,
                         QPoint(int(cr.right() - 10), int(cr.center().y())))
        assert d._params["enabled"] is (not old)
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier, fs._SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert store.param(27, "enabled") is (not old)
    finally:
        d.close()

    store = FeatureStore(None)
    d = FeatureSettingsDialog(None, FEATURES_BY_ID[23], store, runtime=_FakeRuntime(values={23: "模型：内置"}))
    d.show(); qapp.processEvents(); d._timer.stop()
    try:
        cr = d._param_control_rect(0)
        orig_get = QFileDialog.getOpenFileName
        QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (r"D:\模型\demo.glb", ""))
        try:
            QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier,
                             QPoint(int(cr.right() - 10), int(cr.center().y())))
            qapp.processEvents()
        finally:
            QFileDialog.getOpenFileName = orig_get
        assert d._params["model_path"] == r"D:\模型\demo.glb"
        assert "已选择模型" in d._status_msg
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier, fs._SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert store.param(23, "model_path") == r"D:\模型\demo.glb"
    finally:
        d.close()

    # 快捷动作按钮（工作模式）：静默保存、保留窗口、更新动作文字
    store = FeatureStore(None); rt = _FakeRuntime(values={12: "专注度 82"})
    d = FeatureSettingsDialog(None, FEATURES_BY_ID[12], store, runtime=rt)
    d.show(); qapp.processEvents(); d._timer.stop()
    try:
        assert d._action_label() == "切换到工作模式"
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier, fs._ACTION_RECT.center().toPoint())
        qapp.processEvents()
        assert rt.mode == "work" and d._action_label() == "退出工作模式"
        assert d.isVisible() is True and "已进入工作模式" in d._status_msg
    finally:
        d.close()

    # 久坐快捷按钮（延迟 / 忽略）与书本说明入口 / 关闭清理保留
    store = FeatureStore(None)
    d = FeatureSettingsDialog(None, FEATURES_BY_ID[32], store, runtime=_FakeRuntime(values={32: "已坐 12 分钟"}))
    d.show(); qapp.processEvents(); d._timer.stop()
    try:
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier, fs._SNOOZE_RECT.center().toPoint())
        assert "延迟" in d._status_msg
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier, fs._IGNORE_RECT.center().toPoint())
        assert "不再提醒" in d._status_msg
        QTest.mouseClick(d, Qt.LeftButton, Qt.NoModifier, fs._BOOK_RECT.center().toPoint())
        qapp.processEvents()
        info = d._info_window
        assert isinstance(info, FeatureInfoDialog) and info.isVisible() and info.spec is d.spec
        d.close(); qapp.processEvents()
        assert not info.isVisible() and not d._timer.isActive()
    finally:
        d.close()


# ----------------------------------------------------------------------
# 7. preview / commit / cancel / 新建窗口继承 / opacity
# ----------------------------------------------------------------------
class _PaintCounter(QObject):
    def __init__(self) -> None:
        super().__init__()
        self.count = 0

    def eventFilter(self, obj, event):  # noqa: N802
        if event.type() == QEvent.Type.Paint:
            self.count += 1
        return False


_LIFECYCLE_HASH = {
    "bundle": {
        "glass": BUNDLE_HASH_AFTER["glass_work_active"],
        "dark": BUNDLE_HASH_AFTER["dark_work_active"],
        "light": BUNDLE_HASH_AFTER["light_work_active"],
    },
    "info": {
        "glass": INFO_HASH_AFTER["glass_spec36"],
        "dark": INFO_HASH_AFTER["dark_spec36"],
        "light": INFO_HASH_AFTER["light_spec36"],
    },
    "settings": {
        "glass": SETTINGS_HASH_AFTER["glass_fid32_default"],
        "dark": SETTINGS_HASH_AFTER["dark_fid32_default"],
        "light": SETTINGS_HASH_AFTER["light_fid32_default"],
    },
}


def _build_lifecycle_dialog(kind: str):
    if kind == "bundle":
        return _make_bundle(12, mode="work")
    if kind == "info":
        return _make_info(FEATURES_BY_ID[36])
    return _make_settings(32, enabled=True, live="已坐 12 分钟")


def _render_lifecycle(kind: str, dlg) -> str:
    if kind == "bundle":
        return _digest(_render(dlg, fb.FW, fb.FH))
    if kind == "info":
        return _digest(_render(dlg, fi.IW, fi.IH))
    return _digest(_render(dlg, fs.FW, fs.FH))


def _stop_timers(kind: str, dlg) -> None:
    if kind in ("bundle", "settings"):
        dlg._timer.stop()


@pytest.mark.parametrize("kind", ["bundle", "info", "settings"])
def test_theme_preview_commit_cancel_and_new_window_inherit(kind, qapp, isolated_manager, tmp_path):
    expected = _LIFECYCLE_HASH[kind]
    dlg = _build_lifecycle_dialog(kind)
    manager = isolated_manager
    manager.register_window(dlg)
    counter = _PaintCounter()
    dlg.installEventFilter(counter)
    dlg.show()
    qapp.processEvents()
    _stop_timers(kind, dlg)
    dlg.update()
    qapp.processEvents()
    try:
        glass = _render_lifecycle(kind, dlg)
        assert glass == expected["glass"]
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # preview 深色：实时重绘
        counter.count = 0
        manager.preview(THEME_CONFIGS["dark"])
        qapp.processEvents()
        assert counter.count > 0, f"{kind} 主题 preview 未触发实时重绘"
        dark = _render_lifecycle(kind, dlg)
        assert dark == expected["dark"] and dark != glass
        assert dlg.windowOpacity() == pytest.approx(1.0)

        # commit：保留深色
        manager.commit()
        qapp.processEvents()
        assert manager.saved_config.style == "dark" and manager.config.style == "dark"
        assert _render_lifecycle(kind, dlg) == dark
        new_dark = _build_lifecycle_dialog(kind)
        try:
            assert _render_lifecycle(kind, new_dark) == dark
            assert new_dark.windowOpacity() == pytest.approx(1.0)
        finally:
            new_dark.close()

        # preview 浅色：实时刷新，新建窗口继承当前预览主题
        counter.count = 0
        manager.preview(THEME_CONFIGS["light"])
        qapp.processEvents()
        assert counter.count > 0
        light = _render_lifecycle(kind, dlg)
        assert light == expected["light"] and light != dark
        new_light = _build_lifecycle_dialog(kind)
        try:
            assert _render_lifecycle(kind, new_light) == light
            assert new_light.windowOpacity() == pytest.approx(1.0)
        finally:
            new_light.close()

        # cancel：恢复已提交的深色
        manager.cancel_preview()
        qapp.processEvents()
        assert manager.saved_config.style == "dark" and manager.config.style == "dark"
        assert _render_lifecycle(kind, dlg) == dark
        new_cancel = _build_lifecycle_dialog(kind)
        try:
            assert _render_lifecycle(kind, new_cancel) == dark
            assert new_cancel.windowOpacity() == pytest.approx(1.0)
        finally:
            new_cancel.close()
    finally:
        _stop_timers(kind, dlg)
        dlg.hide()
        dlg.close()


# ----------------------------------------------------------------------
# 8. 架构守卫：仅接现有 Token API、不改共享绘制器/全局 QSS、不删公共函数
# ----------------------------------------------------------------------
def test_architecture_boundaries_and_public_surface_preserved():
    for module in (fb, fi, fs):
        src = inspect.getsource(module)
        assert "from ..aux_theme import current_tokens, draw_aux_panel" in src
        assert "AuxThemeManager(" not in src
        assert "set_active_manager" not in src
        assert "setStyleSheet" not in src
        assert "set_active_manager" not in src
    # 三窗口仍使用共享 hud_shell 外框（不改共享外框）；原有 paintEvent 绘制顺序保留
    bpe = inspect.getsource(FeatureBundleDialog.paintEvent)
    ipe = inspect.getsource(FeatureInfoDialog.paintEvent)
    spe = inspect.getsource(FeatureSettingsDialog.paintEvent)
    for src in (bpe, ipe, spe):
        assert "begin_hud_dialog" in src and "end_hud_dialog" in src
    b_methods = ["_paint_header", "_paint_hero", "_paint_section", "_paint_cards", "_paint_footer"]
    assert [bpe.index(m) for m in b_methods] == sorted(bpe.index(m) for m in b_methods)
    s_methods = ["_paint_header", "_paint_params", "_paint_footer"]
    assert [spe.index(m) for m in s_methods] == sorted(spe.index(m) for m in s_methods)
    assert "paint_cyber_frame" not in bpe and "paint_cyber_frame" not in ipe and "paint_cyber_frame" not in spe

    # 公共函数/类名/模块级 API 未删除
    for name in ("bundle_layout", "card_for", "param_widgets", "display_param_value",
                 "FeatureBundleDialog", "BundleCardLayout"):
        assert hasattr(fb, name), f"feature_bundle_dialog 缺少公共 API: {name}"
    for name in ("close_rect", "what_card_rect", "how_card_rect", "FeatureInfoDialog"):
        assert hasattr(fi, name), f"feature_info_dialog 缺少公共 API: {name}"
    for name in ("book_rect", "settings_rect", "FeatureSettingsDialog"):
        assert hasattr(fs, name), f"feature_settings_dialog 缺少公共 API: {name}"
    for cls, methods in (
        (FeatureBundleDialog, ("paintEvent", "_paint_header", "_paint_hero", "_paint_section",
                               "_paint_cards", "_paint_footer", "_refresh_live", "save_changes",
                               "_adjust_param", "_run_action", "_hit_at", "_is_header_drag")),
        (FeatureInfoDialog, ("paintEvent", "_paint_header", "_paint_card", "_draw_wrapped",
                             "_paint_sections", "set_spec", "_hit_at", "_is_draggable")),
        (FeatureSettingsDialog, ("paintEvent", "_paint_header", "_paint_params", "_paint_footer",
                                 "_refresh_live", "save_changes", "_adjust_param", "_pick_path",
                                 "_run_action", "_hit_at", "_is_draggable", "_open_info_window")),
    ):
        for method in methods:
            assert callable(getattr(cls, method, None)), f"{cls.__name__} 缺少方法: {method}"