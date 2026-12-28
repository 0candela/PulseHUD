"""ModuleSettingsDialog / SoulSyncSettingsDialog 纯容器底板 Token 专项回归（第四阶段 I）。

覆盖：
  · 两个窗口真实路径/类名/继承与 SettingsDialog 调用关系；
  · ModuleSettingsDialog：占位卡片与 5 行预设行使用 card Token（selected/hover），
    预设文字语义色、保存/应用按钮、空槽禁用态、点击/悬停/Esc/拖动/预设回调保持不变；
  · SoulSyncSettingsDialog：动态轨迹 10 卡与发光特效 5 卡外框使用 card Token（selected/hover），
    参数行使用 muted Token；3D 预览视口、色卡、渐变面板、滑块、轨迹/粒子/光效等特殊画布与控件原样保留；
  · 两个窗口四种 Aux 主题渲染与容器像素、preview/commit/cancel、新建窗口继承、windowOpacity()==1.0；
  · 面板切换（固定颜色 ⇄ 渐变）、参数读写、配置保存/重新加载、选中/悬停/禁用反馈；
  · 未创建第二套主题/Token 系统，未修改共享绘制器、已验收窗口、冻结文件与全局 QSS。
"""

from __future__ import annotations

import hashlib
import inspect
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import (  # noqa: E402
    QBuffer, QByteArray, QEvent, QIODevice, QObject, QPoint, QPointF, QRectF, Qt,
)
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.config.presets import (  # noqa: E402
    MODULE_BG, MODULE_FONT, MODULE_HOLO, MODULE_LINK, save_preset,
)
from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import AuxThemeManager, set_active_manager  # noqa: E402
from heartwidget.ui.dialogs import module_settings_dialog as msd  # noqa: E402
from heartwidget.ui.dialogs import soul_sync_dialog as ssd  # noqa: E402
from heartwidget.ui.dialogs.module_settings_dialog import (  # noqa: E402
    MODULE_TITLES, ModuleSettingsDialog, apply_rect, close_rect, row_rect, save_rect,
)
from heartwidget.ui.dialogs.soul_sync_dialog import (  # noqa: E402
    SoulSyncSettingsDialog, soul_close_rect,
)
from heartwidget.ui.theme import ensure_fonts  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

THEME_CONFIGS = {
    "glass": AuxAppearanceConfig(style="glass"),
    "dark": AuxAppearanceConfig(style="dark"),
    "light": AuxAppearanceConfig(style="light"),
    "custom": AuxAppearanceConfig(
        style="custom", bg_color="#4A3B66", bg_opacity=90,
        border_color="#9E8CC7", border_opacity=55,
    ),
}

MODULE_HASH_AFTER = {
    "glass_bg_saved": "917bbf63d33372fcec00c141ed48715cbc98e516edb270306661e531bc2fd9c0",
    "dark_bg_saved": "70608bdb89a87eb2e0549f4d09bf624326632ed9475f9bbaae9f9b1d522dd2dd",
    "light_bg_saved": "e9c52bdbfaf6670249663091b6f10a1d6fb91c0d5adf0edff5a15765dffa2d1c",
    "custom_bg_saved": "b28745af234d44dbb97b138013aaa0c03a928fcbb02767f58ec6a7fc1cac3b7f",
    "glass_bg_applied": "b6ea9b609435ccd0b6ac42be42478f50383ea50d3dad6c4786b646ae20acd8c2",
    "glass_bg_hover_row": "8decc3a1e1da19304eeed9a5c10958ad404b2a9620d71868b993fc5efbf36346",
    "glass_placeholder": "517dfd633147437627af5c1993c5782b541b6b4c08d8a4a8f1c78e2cc111536e",
    "glass_font_saved": "74a5eabff7c2b098a7f7303081aea78b4cf926bf9b4c0b1e9e660476cefce7d0",
}

SOUL_HASH_AFTER = {
    "glass_active_3d": "ac1f80e8a38443bf7920bb185de9e80ec20fe972d7d3ae4ce5a38fb58a0411be",
    "dark_active_3d": "0b7e63c729910456d0e4909defc4652506c6878022abfffb14404a1093dc9b84",
    "light_active_3d": "56ce04b9c42ce6fcb59e047700c8cf45d6d38c0fc6fae265033f458fb59d886c",
    "custom_active_3d": "359be8f139c6b58ef673b95b8d04066dc5ab61640cc6b68e134043a7ecc0ed96",
    "glass_default_off": "850d11057678de82520b51f058e118b6ae809096fb76d1c4c4aa3e15111bae77",
    "glass_gradient_mode": "4a10b03261caf157cb1f8251f25096abefa80d48195c6eb459fa7cf534787787",
    "glass_gradient_hover": "61591ea8e265fc0a4a781e159fb53d32bc9a81ceb829abb5ecfe2c1391d2ed0f",
    "glass_solid_selected": "a0b41e57dab1477131b1c0a2c7c2e5232745de2591b4bba38bf45404d72327e4",
    "glass_solid_hover_cell": "b44272475ece2424f17fd207f5f3133c62436ebf6be83de3269e5916d7cb588e",
    "glass_motion_selected": "b083b96cb3631bdbc77f8b6add89b0dc4b021fa0eca0ac447bded05c306558ed",
    "glass_fx_selected": "dcbdfce20b93434d796cb3df3dd567ea181758fbff49319a73c9064fda36c953",
    "glass_params_hover": "29ac701ac5c045d1fa2b66b7f80d8fd304d13edf09de9115769ecf1a4e59e60e",
    "glass_particles_off_status": "f98cdce58a249e17b373f10784d890922314915b993f939789a749234a735059",
}

MODULE_HIT_SHA = {
    "bg_empty": "cc9492acc341c43fbb7a72d057abc6dd530486cd9ed1418b311fa4f756099f52",
    "bg_saved": "ca5099bae8cf6cc5bc76b9cb6ea8a1013622d37806e1eec4a84ac56606a66953",
    "placeholder": "95c1964d88a92ce25c8c52a4bcd5c63f9a12103149317d1977be5d8da23f0ac2",
}
SOUL_HIT_SHA = {
    "default_off": "d7b7a4b7a4e11ccac3dbe4b3ba1ff678d84c666050d640ea6bd579ef26c09f93",
    "gradient_mode": "3544ed1ffd5993e84a825d6dfc0ef5fd81bc9d2a0e32a266729260b4e213a51c",
}

MODULE_CONTAINER_PIXELS = {
    "glass": {
        "saved_row0": (33, 42, 57, 232), "saved_row2": (30, 38, 53, 232),
        "saved_footer": (28, 37, 52, 230),
        "applied_row0": (43, 53, 75, 232), "applied_row1": (31, 41, 54, 232),
        "hover_row0": (45, 53, 68, 233),
    },
    "dark": {
        "saved_row0": (33, 42, 57, 232), "saved_row2": (30, 38, 53, 232),
        "saved_footer": (28, 37, 51, 230),
        "applied_row0": (43, 53, 75, 232), "applied_row1": (31, 41, 54, 232),
    },
    "light": {
        "saved_row0": (21, 31, 45, 244), "saved_row2": (20, 29, 43, 244),
        "saved_footer": (20, 28, 42, 243),
        "applied_row0": (30, 42, 63, 244), "applied_row1": (21, 30, 43, 244),
    },
    "custom": {
        "saved_row0": (73, 58, 101, 232), "saved_row2": (67, 54, 96, 232),
        "saved_footer": (64, 52, 94, 230),
        "applied_row0": (81, 68, 118, 232), "applied_row1": (69, 56, 98, 232),
    },
}

SOUL_CONTAINER_PIXELS = {
    "glass": {
        (40, 282): (37, 62, 78, 232), (175, 282): (32, 42, 56, 232),
        (40, 468): (29, 38, 53, 232), (175, 468): (33, 59, 76, 232),
        (600, 555): (30, 39, 54, 231), (600, 585): (30, 38, 55, 231),
        (600, 615): (30, 38, 56, 232),
    },
    "dark": {
        (40, 282): (37, 62, 78, 232), (175, 282): (32, 42, 56, 232),
        (40, 468): (29, 38, 53, 232), (175, 468): (33, 59, 76, 232),
        (600, 555): (28, 36, 52, 231), (600, 585): (28, 36, 51, 231),
        (600, 615): (26, 36, 51, 231),
    },
    "light": {
        (40, 282): (27, 50, 66, 244), (175, 282): (21, 30, 44, 244),
        (40, 468): (20, 29, 43, 244), (175, 468): (25, 50, 66, 244),
        (600, 555): (20, 28, 43, 244), (600, 585): (20, 28, 43, 244),
        (600, 615): (20, 28, 43, 244),
    },
    "custom": {
        (40, 282): (76, 77, 119, 232), (175, 282): (71, 57, 99, 232),
        (40, 468): (66, 53, 95, 232), (175, 468): (69, 74, 115, 232),
        (600, 555): (65, 53, 95, 231), (600, 585): (64, 52, 94, 231),
        (600, 615): (63, 52, 94, 231),
    },
}

SOUL_PREVIEW_PIXELS = {
    "glass": (29, 42, 58, 239),
    "dark": (28, 38, 51, 238),
    "light": (19, 28, 41, 247),
    "custom": (55, 48, 81, 238),
}

SOUL_MOTION_SELECTED_PIXELS = {
    (40, 282): (32, 42, 56, 232),   # 旋转卡失去 selected
    (175, 282): (44, 53, 67, 233),  # 第二张卡 hover
}
SOUL_FX_SELECTED_PIXELS = {
    (40, 468): (40, 49, 63, 233),   # 第一张特效卡 hover
    (175, 468): (29, 38, 53, 232),  # 能量辉光失去 selected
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
    # 已验收窗口（必须冻结）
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
    # 全局 QSS / 主窗口相关文件（冻结基线）
    "heartwidget/ui/styles.py": "5a2f215d8277652160be149f14704fb2464c0132ad7b4204b692b01da7b2393f",
    "heartwidget/ui/theme.py": "b76c7602c6a5955dd2e7d7e1b042bf8580e1ce799fdabc2e7e3db698267cdac0",
    "heartwidget/ui/main_window.py": "1779060283d6452150209b7d85a9420ed2b6346a0ae232b7bc90f31b49dceac2",
}


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    ensure_fonts()
    yield app


@pytest.fixture(autouse=True)
def isolated_manager(tmp_path):
    prev = aux_theme._global_manager
    mgr = AuxThemeManager(AuxAppearanceStore(tmp_path / "isolated_aux_appearance.json"))
    set_active_manager(mgr)
    try:
        yield mgr
    finally:
        set_active_manager(prev)


def _bg_preset_cfg() -> BgCfg:
    cfg = BgCfg()
    cfg.mode = "image"
    cfg.image = "D:\\背景\\星云.png"
    cfg.bgstyle = 2
    cfg.c1, cfg.c2, cfg.c3 = "FF112233", "FF223344", "FF334455"
    cfg.angle = 120
    save_preset(cfg, MODULE_BG, 0)
    cfg.mode = "color"
    cfg.image = ""
    cfg.bgstyle = 3
    cfg.c1, cfg.c2, cfg.c3 = "FF050914", "FF0C112C", "FF09081A"
    cfg.angle = 10
    save_preset(cfg, MODULE_BG, 1)
    return cfg


def _font_preset_cfg() -> BgCfg:
    cfg = BgCfg()
    cfg.font1, cfg.font2 = "FF00FF88", "FFAA44FF"
    cfg.fontangle = 60
    cfg.fontstyle = 3
    cfg.digit_fx_on = True
    cfg.digit_fx_style = 5
    cfg.digit_fx_strength = 42
    cfg.digit_fx_hue = 120
    save_preset(cfg, MODULE_FONT, 0)
    return cfg


def _make_module(module_id: int = MODULE_BG, *, saved: str = "", hot: int = 0,
                 last_apply: int = -1, status: str = "", cfg: BgCfg | None = None,
                 on_changed=None, on_persist_preset=None) -> ModuleSettingsDialog:
    if cfg is None:
        if saved == "bg":
            cfg = _bg_preset_cfg()
        elif saved == "font":
            cfg = _font_preset_cfg()
        else:
            cfg = BgCfg()
    dlg = ModuleSettingsDialog(
        None, module_id=module_id, title=MODULE_TITLES.get(module_id, "模块"),
        cfg=cfg, on_changed=on_changed, on_persist_preset=on_persist_preset,
    )
    dlg._hot_hit = int(hot)
    dlg._last_apply = int(last_apply)
    dlg._status_msg = str(status)
    dlg.update()
    return dlg


def _make_soul(root: Path, **kwargs) -> SoulSyncSettingsDialog:
    cfg = BgCfg()
    cfg.heart = str(kwargs.get("heart", ""))
    if "theme" in kwargs:
        cfg.heart3d_theme = str(kwargs["theme"])
    if "color_mode" in kwargs:
        cfg.heart3d_color_mode = str(kwargs["color_mode"])
    if "gangle" in kwargs:
        cfg.heart3d_gangle = int(kwargs["gangle"])
    if "motion" in kwargs:
        cfg.heart3d_motion = str(kwargs["motion"])
    if "fx" in kwargs:
        cfg.heart3d_fx = str(kwargs["fx"])
    if "scale" in kwargs:
        cfg.heart3d_scale = int(kwargs["scale"])
    if "particles" in kwargs:
        cfg.heart3d_particles = int(kwargs["particles"])
    if "speed" in kwargs:
        cfg.heart3d_speed = str(kwargs["speed"])
    dlg = SoulSyncSettingsDialog(None, cfg=cfg, on_changed=None, root=root)
    dlg._hot_hit = int(kwargs.get("hot", 0))
    dlg._status_msg = str(kwargs.get("status", ""))
    dlg._time = 0.0
    dlg._last_ts = None
    dlg.update()
    return dlg


MODULE_STATE_AFTER_HASH = {
    "glass_bg_saved": (MODULE_BG, dict(saved="bg")),
    "dark_bg_saved": (MODULE_BG, dict(saved="bg")),
    "light_bg_saved": (MODULE_BG, dict(saved="bg")),
    "custom_bg_saved": (MODULE_BG, dict(saved="bg")),
    "glass_bg_applied": (MODULE_BG, dict(saved="bg", last_apply=0, status="已应用预设一")),
    "glass_bg_hover_row": (MODULE_BG, dict(saved="bg", hot=6)),
    "glass_placeholder": (MODULE_HOLO, dict()),
    "glass_font_saved": (MODULE_FONT, dict(saved="font")),
}

SOUL_STATE_AFTER_HASH = {
    "glass_active_3d": dict(heart="preset:3d"),
    "dark_active_3d": dict(heart="preset:3d"),
    "light_active_3d": dict(heart="preset:3d"),
    "custom_active_3d": dict(heart="preset:3d"),
    "glass_default_off": dict(heart=""),
    "glass_gradient_mode": dict(heart="preset:3d", color_mode="gradient", gangle=145),
    "glass_gradient_hover": dict(heart="preset:3d", color_mode="gradient", gangle=145, hot=51),
    "glass_solid_selected": dict(heart="preset:3d", theme="rose"),
    "glass_solid_hover_cell": dict(heart="preset:3d", theme="cyan", hot=33),
    "glass_motion_selected": dict(heart="preset:3d", motion="spiral", hot=201),
    "glass_fx_selected": dict(heart="preset:3d", fx="holo", hot=300),
    "glass_params_hover": dict(heart="preset:3d", scale=20, particles=90, speed="1.5", hot=11),
    "glass_particles_off_status": dict(heart="preset:3d", particles=0, status="心率驱动粒子：关闭"),
}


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


def _rect_tuple(r: QRectF) -> tuple[float, float, float, float]:
    return (round(float(r.x()), 3), round(float(r.y()), 3),
            round(float(r.width()), 3), round(float(r.height()), 3))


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


def _trace_texts(module, dlg, w: float, h: float) -> list[dict]:
    img = QImage(int(w), int(h), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    records: list[dict] = []
    orig = module.draw_text

    def spy(p, rect, text, px_size, color, **kw):
        col = color.getRgb() if isinstance(color, QColor) else None
        records.append({
            "text": str(text),
            "rect": _rect_tuple(QRectF(rect)),
            "px": px_size,
            "color": tuple(col) if col is not None else None,
            "bold": bool(kw.get("bold", False)),
        })
        return orig(p, rect, text, px_size, color, **kw)

    module.draw_text = spy
    try:
        dlg.render(painter, QPoint(0, 0))
    finally:
        module.draw_text = orig
        painter.end()
    return records


def _module_hit_sha(dlg: ModuleSettingsDialog, step: int = 4) -> str:
    digest = hashlib.sha256()
    labels: dict[str, int] = {}
    for y in range(0, int(msd.MH), step):
        for x in range(0, int(msd.MW), step):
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


def _soul_hit_sha(dlg: SoulSyncSettingsDialog, step: int = 4) -> str:
    digest = hashlib.sha256()
    labels: dict[str, int] = {}
    for y in range(0, int(ssd.MH), step):
        for x in range(0, int(ssd.MW), step):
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


def _move(widget, pos: QPointF) -> None:
    ev = QMouseEvent(QEvent.MouseMove, pos, widget.mapToGlobal(pos),
                     Qt.NoButton, Qt.NoButton, Qt.NoModifier)
    widget.mouseMoveEvent(ev)


def _leave(widget) -> None:
    widget.leaveEvent(QEvent(QEvent.Leave))


def _click(widget, pos: QPointF, qapp) -> None:
    QTest.mouseClick(widget, Qt.LeftButton, Qt.NoModifier, pos.toPoint())
    qapp.processEvents()


# ---------------------------------------------------------------------------
# 1. 真实路径、继承与架构边界
# ---------------------------------------------------------------------------
def test_real_classes_paths_and_call_relationship():
    assert ModuleSettingsDialog.__module__ == "heartwidget.ui.dialogs.module_settings_dialog"
    assert SoulSyncSettingsDialog.__module__ == "heartwidget.ui.dialogs.soul_sync_dialog"
    assert inspect.isclass(ModuleSettingsDialog) and inspect.isclass(SoulSyncSettingsDialog)
    assert issubclass(SoulSyncSettingsDialog, ModuleSettingsDialog)
    mod_src = inspect.getsource(msd)
    soul_src = inspect.getsource(ssd)
    assert mod_src.count("class ModuleSettingsDialog") == 1
    assert soul_src.count("class SoulSyncSettingsDialog") == 1
    from heartwidget.ui.dialogs.settings_dialog import SettingsDialog
    open_src = inspect.getsource(SettingsDialog._open_module_settings)
    assert "SoulSyncSettingsDialog(" in open_src and "ModuleSettingsDialog(" in open_src
    assert "idx == 1" in open_src or "idx == 1:" in open_src or "idx == 1" in open_src


def test_frozen_files_global_qss_and_architecture_boundaries():
    for rel, expected in FROZEN_SHA256.items():
        path = ROOT / rel
        assert path.exists(), rel
        got = hashlib.sha256(path.read_bytes()).hexdigest()
        assert got == expected, f"frozen file changed: {rel}"
    for module in (msd, ssd):
        src = inspect.getsource(module)
        assert "from ..aux_theme import current_tokens, draw_aux_panel" in src
        assert "setStyleSheet" not in src
        assert "AuxThemeManager(" not in src
        assert "set_active_manager" not in src
        assert "class AuxVisualTokens" not in src
        assert "class AuxThemeManager" not in src
        assert "draw_chamfer_glass" not in src or module is ssd
    # 旧 Module 容器绘制不再使用 draw_chamfer_glass
    assert "draw_chamfer_glass" not in inspect.getsource(msd)
    # 两窗口仍依赖共享 HUD 壳层，不绕过 AuxThemeManager 注册机制
    assert "begin_hud_dialog" in inspect.getsource(ModuleSettingsDialog.paintEvent)
    assert "begin_hud_dialog" in inspect.getsource(SoulSyncSettingsDialog.paintEvent)
    # SoulSync 重写的绘制函数未被替换为 Module 的占位绘制
    assert SoulSyncSettingsDialog.paintEvent is not ModuleSettingsDialog.paintEvent
    assert SoulSyncSettingsDialog._paint_content is ModuleSettingsDialog._paint_content


def test_layout_sizes_hit_maps_and_public_api_preserved(qapp, tmp_path):
    assert (msd.MW, msd.MH) == (480.0, 420.0)
    assert (ssd.MW, ssd.MH) == (740, 700)
    assert _rect_tuple(close_rect()) == (430.0, 16.0, 28.0, 28.0)
    assert _rect_tuple(soul_close_rect()) == (690.0, 16.0, 28.0, 28.0)
    assert [_rect_tuple(row_rect(i)) for i in range(5)] == [
        (26.0, 104.0, 428.0, 48.0), (26.0, 158.0, 428.0, 48.0),
        (26.0, 212.0, 428.0, 48.0), (26.0, 266.0, 428.0, 48.0),
        (26.0, 320.0, 428.0, 48.0),
    ]
    assert _rect_tuple(ssd._PREVIEW) == (26.0, 52.0, 206.0, 190.0)
    assert _rect_tuple(ssd._BTN_TOGGLE) == (244.0, 52.0, 178.0, 30.0)
    assert _rect_tuple(ssd._BTN_PICK) == (244.0, 88.0, 178.0, 30.0)
    assert _rect_tuple(ssd._BTN_RESET) == (244.0, 124.0, 178.0, 30.0)
    assert _rect_tuple(ssd._ROW_RECTS[0]) == (26.0, 548.0, 688.0, 26.0)
    assert _rect_tuple(ssd._ROW_RECTS[1]) == (26.0, 578.0, 688.0, 26.0)
    assert _rect_tuple(ssd._ROW_RECTS[2]) == (26.0, 608.0, 688.0, 26.0)
    assert len(ssd._MOTION_CARD_ITEMS) == 10 and len(ssd._FX_CARD_ITEMS) == 5
    assert len(ssd._hit_rects()) > 0 and len(ssd._palette_hit_rects()) == 11
    # 命中热区指纹（窗口内全部 4px 采样点）与改造前一致
    m = _make_module(MODULE_BG)
    try:
        assert (m.width(), m.height()) == (480, 420)
        assert (m.minimumWidth(), m.minimumHeight()) == (480, 420)
        assert (m.maximumWidth(), m.maximumHeight()) == (480, 420)
        assert float(m.windowOpacity()) == 1.0
        assert m.windowTitle() == "幻域投影设置"
        assert m.has_presets is True
        assert m._hit_test(close_rect().center()) == 99
        assert m._hit_test(save_rect(0).center()) == 1
        assert m._hit_test(apply_rect(0).center()) == 0  # 空槽禁用
        assert _module_hit_sha(m) == MODULE_HIT_SHA["bg_empty"]
    finally:
        m.close()
    m2 = _make_module(MODULE_BG, saved="bg")
    try:
        assert _module_hit_sha(m2) == MODULE_HIT_SHA["bg_saved"]
    finally:
        m2.close()
    p = _make_module(MODULE_HOLO)
    try:
        assert p.has_presets is False
        assert p._hit_test(close_rect().center()) == 99
        assert p._hit_test(QPointF(40.0, 120.0)) == 0
        assert _module_hit_sha(p) == MODULE_HIT_SHA["placeholder"]
    finally:
        p.close()
    s = _make_soul(tmp_path, heart="")
    try:
        assert (s.width(), s.height()) == (740, 700)
        assert (s.minimumWidth(), s.minimumHeight()) == (740, 700)
        assert (s.maximumWidth(), s.maximumHeight()) == (740, 700)
        assert float(s.windowOpacity()) == 1.0
        assert s.windowTitle() == "灵魂同步率设置"
        assert s.has_presets is False
        assert s._timer.interval() == 60 and s._timer.isActive() is False
        assert s._hit_test(soul_close_rect().center()) == 99
        assert s._hit_test(ssd._BTN_TOGGLE.center()) == 1
        assert s._hit_test(ssd._PALETTE_RECTS["rose"].center()) == 33
        assert s._hit_test(ssd._GRAD_CARDS[0][2].center()) == 30  # 固定颜色模式下重叠命中色卡
        assert s._hit_test(ssd._MOTION_CARD_ITEMS[0][2].center()) == 200
        assert s._hit_test(ssd._FX_CARD_ITEMS[0][2].center()) == 300
        assert _soul_hit_sha(s) == SOUL_HIT_SHA["default_off"]
    finally:
        s.close()
    s2 = _make_soul(tmp_path, heart="preset:3d", color_mode="gradient", gangle=145)
    try:
        assert s2._hit_test(ssd._PALETTE_RECTS["cyan"].center()) == 51  # 渐变卡与旧色卡区域重叠
        assert s2._hit_test(ssd._GRAD_CARDS[0][2].center()) == 51
        assert s2._hit_test(ssd._GRAD_ANGLE_HIT.center()) == 54
        assert _soul_hit_sha(s2) == SOUL_HIT_SHA["gradient_mode"]
    finally:
        s2.close()


# ---------------------------------------------------------------------------
# 2. ModuleSettingsDialog Token 接入与语义保留
# ---------------------------------------------------------------------------
def test_module_containers_use_aux_tokens_and_semantic_colors(qapp, monkeypatch):
    panel_calls = _spy_panels(msd, monkeypatch)
    token_calls = _spy_current_tokens(msd, monkeypatch)

    dlg = _make_module(MODULE_BG)  # 5 个空预设槽（非占位页）
    try:
        img = _render(dlg, msd.MW, msd.MH)
        assert len(panel_calls) == 5
        assert len(token_calls) == 6  # _paint_content 1 次 + 5 行各 1 次
        for i, call in enumerate(panel_calls):
            assert call["role"] == "card"
            assert _rect_tuple(call["rect"]) == _rect_tuple(row_rect(i))
            assert call["radius"] == 9.0
            assert call["selected"] is False and call["hover"] is False
            assert call["tokens"] is token_calls[-1] and call["tokens"].style == "glass"
        texts = _trace_texts(msd, dlg, msd.MW, msd.MH)
        by_text: dict[str, list[tuple[int, int, int, int] | None]] = {}
        for rec in texts:
            by_text.setdefault(rec["text"], []).append(rec["color"])
        assert by_text["预设一"][0] == (150, 172, 200, 255)
        assert by_text["空位"][0] == (112, 134, 162, 255)
        assert by_text["空预设 · 点击「保存」记录当前背景"][0] == (118, 138, 166, 255)
        assert img.width() == 480 and img.height() == 420
    finally:
        dlg.close()

    panel_calls.clear()
    token_calls.clear()
    dlg = _make_module(MODULE_BG, saved="bg")
    try:
        img = _render(dlg, msd.MW, msd.MH)
        assert len(panel_calls) == 5
        assert len(token_calls) == 6  # _paint_content 1 次 + 5 行各 1 次
        for i, call in enumerate(panel_calls):
            assert call["role"] == "card"
            assert _rect_tuple(call["rect"]) == _rect_tuple(row_rect(i))
            assert call["radius"] == 9.0
            assert call["selected"] is False and call["hover"] is False
            assert call["tokens"] is not None and call["tokens"].style == "glass"
        # 预设语义文字色保持不变（filled / empty / hint）
        texts = _trace_texts(msd, dlg, msd.MW, msd.MH)
        by_text: dict[str, list[tuple[int, int, int, int] | None]] = {}
        for rec in texts:
            by_text.setdefault(rec["text"], []).append(rec["color"])
        assert by_text["预设一"][0] == (236, 246, 255, 255)
        assert by_text["预设三"][0] == (150, 172, 200, 255)
        assert by_text["已保存"][0] == (126, 224, 244, 255)
        assert by_text["空位"][0] == (112, 134, 162, 255)
        assert by_text["自定义图片 · 星云.png"][0] == (200, 222, 246, 255)
        assert by_text["空预设 · 点击「保存」记录当前背景"][0] == (118, 138, 166, 255)
        assert by_text["保存当前已确定的背景颜色与模式；点击「应用」立即还原。"][0] == (146, 172, 204, 255)
        assert _px(img, 250, 146) == MODULE_CONTAINER_PIXELS["glass"]["saved_row0"]
    finally:
        dlg.close()

    # applied：第一行 selected=True；状态文字语义青色保留
    panel_calls.clear()
    dlg = _make_module(MODULE_BG, saved="bg", last_apply=0, status="已应用预设一")
    try:
        _render(dlg, msd.MW, msd.MH)
        assert [c["selected"] for c in panel_calls] == [True, False, False, False, False]
        assert [c["hover"] for c in panel_calls] == [False] * 5
        texts = _trace_texts(msd, dlg, msd.MW, msd.MH)
        status = [r for r in texts if r["text"] == "已应用预设一"]
        assert status and status[0]["color"] == (162, 244, 255, 255)
    finally:
        dlg.close()

    # hover：第 0 行 hover=True，其它行不受影响
    panel_calls.clear()
    dlg = _make_module(MODULE_BG, saved="bg", hot=6)
    try:
        img = _render(dlg, msd.MW, msd.MH)
        assert [c["hover"] for c in panel_calls] == [True, False, False, False, False]
        assert [c["selected"] for c in panel_calls] == [False] * 5
        assert _px(img, 250, 146) == MODULE_CONTAINER_PIXELS["glass"]["hover_row0"]
    finally:
        dlg.close()

    # 占位页：纯容器卡片使用 card Token，字号/文字语义色不变
    panel_calls.clear()
    dlg = _make_module(MODULE_HOLO)
    try:
        _render(dlg, msd.MW, msd.MH)
        assert len(panel_calls) == 1
        assert panel_calls[0]["role"] == "card"
        assert _rect_tuple(panel_calls[0]["rect"]) == (26.0, 86.0, 428.0, 88.0)
        texts = {r["text"]: r for r in _trace_texts(msd, dlg, msd.MW, msd.MH)}
        assert texts["功能暂未开放"]["color"] == (240, 248, 255, 255)
        assert texts["功能暂未开放"]["px"] == 12.5
        assert texts["此分区设置页面已预留，后续逻辑将在此接入。"]["color"] == (146, 172, 204, 255)
    finally:
        dlg.close()

    # 绘制实现边界：旧硬编码底板已移除，共享绘制器未被替换
    row_src = inspect.getsource(ModuleSettingsDialog._paint_preset_row)
    assert 'draw_aux_panel(p, row, role="card"' in row_src
    assert "selected=applied" in row_src and "hover=row_hot" in row_src
    assert "current_tokens()" in row_src and "draw_chamfer_glass" not in row_src
    assert "rgb(120, 232, 255, 116)" not in row_src and "rgb(200, 236, 255, 56)" not in row_src
    content_src = inspect.getsource(ModuleSettingsDialog._paint_content)
    assert 'draw_aux_panel(p, card, role="card"' in content_src
    assert "draw_chamfer_glass" not in content_src
    btn_src = inspect.getsource(ModuleSettingsDialog._paint_preset_button)
    assert "paint_neon_button(" in btn_src


def test_module_buttons_hover_disabled_and_click_business_preserved(qapp, tmp_path):
    persist_calls: list[int] = []
    changed_calls: list[int] = []
    cfg = BgCfg()
    cfg.mode = "image"
    cfg.image = "D:\\背景\\星云.png"
    cfg.bgstyle = 2
    cfg.c1, cfg.c2, cfg.c3 = "FF112233", "FF223344", "FF334455"
    cfg.angle = 120
    dlg = _make_module(
        MODULE_BG, cfg=cfg,
        on_changed=lambda: changed_calls.append(1),
        on_persist_preset=lambda mid: persist_calls.append(mid),
    )
    dlg.show()
    qapp.processEvents()
    try:
        # 悬停：保存按钮(1) / 应用按钮(6) / 关闭(99) / 顶部拖动区
        _move(dlg, save_rect(0).center())
        assert dlg._hot_hit == 1 and dlg.cursor().shape() == Qt.PointingHandCursor
        _move(dlg, QPointF(100.0, 20.0))
        assert dlg._hot_hit == 0 and dlg.cursor().shape() == Qt.SizeAllCursor
        _move(dlg, close_rect().center())
        assert dlg._hot_hit == 99 and dlg.cursor().shape() == Qt.PointingHandCursor
        _leave(dlg)
        assert dlg._hot_hit == 0

        # 点击保存：写入预设槽并触发仅预设持久化回调
        _click(dlg, save_rect(0).center(), qapp)
        assert dlg.has_preset(0) is True
        assert dlg.summary(0) == "自定义图片 · 星云.png"
        assert dlg._status_msg == "已保存到预设一"
        assert persist_calls == [MODULE_BG] and changed_calls == []
        # 悬停已保存的「应用」按钮命中 6
        _move(dlg, apply_rect(0).center())
        assert dlg._hot_hit == 6
        # 改乱草稿后点击应用：还原预设并回调
        dlg.cfg.mode = "color"
        dlg.cfg.image = ""
        dlg.cfg.bgstyle = 0
        dlg.cfg.c1, dlg.cfg.c2, dlg.cfg.c3 = "FF000000", "FF000000", "FF000000"
        dlg.cfg.angle = 0
        _click(dlg, apply_rect(0).center(), qapp)
        assert (dlg.cfg.mode, dlg.cfg.image, dlg.cfg.bgstyle, dlg.cfg.c1, dlg.cfg.angle) == (
            "image", "D:\\背景\\星云.png", 2, "FF112233", 120)
        assert dlg._last_apply == 0 and dlg._status_msg == "已应用预设一"
        assert changed_calls == [1] and persist_calls == [MODULE_BG]
        # 空槽（第 2 行）应用按钮 disabled：点击无效，不产生回调
        _click(dlg, apply_rect(1).center(), qapp)
        assert dlg._last_apply == 0 and dlg._status_msg == "已应用预设一"
        assert changed_calls == [1]

        # 按钮绘制语义：保存始终可用，应用仅已填槽可用；悬停 hot 正确传入共享按钮
        button_calls: list[dict] = []
        orig_btn = msd.paint_neon_button
        msd.paint_neon_button = lambda p, r, text, **kw: (
            button_calls.append({"rect": QRectF(r), "text": text, **kw}),
            orig_btn(p, r, text, **kw),
        )[1]
        try:
            dlg._hot_hit = 6
            img = _render(dlg, msd.MW, msd.MH)
        finally:
            msd.paint_neon_button = orig_btn
        assert len(button_calls) == 10
        saves = [c for c in button_calls if c["text"] == "保存"]
        applies = [c for c in button_calls if c["text"] == "应用"]
        assert len(saves) == 5 and all(c["enabled"] is True for c in saves)
        assert [c["enabled"] for c in applies] == [True, False, False, False, False]
        assert saves[0]["hot"] is False
        assert applies[0]["hot"] is True  # hot=6 高亮应用按钮，同时行0 hover
        assert applies[1]["enabled"] is False
        # 行0 已应用（selected）且 hot=6，Token selected 优先于 hover
        assert _px(img, 250, 146) == MODULE_CONTAINER_PIXELS["glass"]["applied_row0"]

        # 拖动区：按下进入拖动，释放结束；不改变布局常量
        ev = QMouseEvent(QEvent.MouseButtonPress, QPointF(100.0, 20.0),
                         dlg.mapToGlobal(QPointF(100.0, 20.0)),
                         Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
        dlg.mousePressEvent(ev)
        assert dlg._drag is True
        rel = QMouseEvent(QEvent.MouseButtonRelease, QPointF(100.0, 20.0),
                          dlg.mapToGlobal(QPointF(100.0, 20.0)),
                          Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
        dlg.mouseReleaseEvent(rel)
        assert dlg._drag is False
        # 点击关闭
        _click(dlg, close_rect().center(), qapp)
        assert not dlg.isVisible()
    finally:
        dlg.close()

    # Esc 关闭 + 占位页无预设操作
    p = _make_module(MODULE_HOLO)
    p.show()
    qapp.processEvents()
    try:
        _click(p, save_rect(0).center(), qapp)
        _click(p, apply_rect(0).center(), qapp)
        assert p._status_msg == "" and p._last_apply == -1
        QTest.keyClick(p, Qt.Key_Escape)
        qapp.processEvents()
        assert not p.isVisible()
    finally:
        p.close()


# ---------------------------------------------------------------------------
# 3. SoulSyncSettingsDialog Token 接入、特殊画布与语义保留
# ---------------------------------------------------------------------------
def test_soul_containers_use_aux_tokens_and_special_canvases_untouched(qapp, tmp_path, monkeypatch):
    panel_calls = _spy_panels(ssd, monkeypatch)
    token_calls = _spy_current_tokens(ssd, monkeypatch)
    dlg = _make_soul(tmp_path, heart="preset:3d")
    try:
        renderer_paint = 0
        trail_calls: list[str] = []
        orig_paint = dlg._renderer.paint
        orig_trail = dlg._paint_motion_trail

        def paint_spy(*a, **kw):
            nonlocal renderer_paint
            renderer_paint += 1
            return orig_paint(*a, **kw)

        def trail_spy(p, r, key):
            trail_calls.append(key)
            return orig_trail(p, r, key)

        dlg._renderer.paint = paint_spy
        dlg._paint_motion_trail = trail_spy
        try:
            img = _render(dlg, ssd.MW, ssd.MH)
        finally:
            dlg._renderer.paint = orig_paint
            dlg._paint_motion_trail = orig_trail
        # 10 张运动卡 + 5 张特效卡 = 15 个 card Token；3 行参数 = 3 个 muted Token
        assert len(panel_calls) == 18
        assert len(token_calls) == 16  # 15 个 card 帧各 1 次 + _paint_params 1 次
        assert all(tk.style == "glass" for tk in token_calls)
        motion_calls = panel_calls[:10]
        fx_calls = panel_calls[10:15]
        param_calls = panel_calls[15:]
        for i, ((key, _label, rect), call) in enumerate(zip(ssd._MOTION_CARD_ITEMS, motion_calls)):
            assert call["role"] == "card"
            assert _rect_tuple(call["rect"]) == _rect_tuple(rect)
            assert call["radius"] == 11.0
            assert call["selected"] is (key == dlg.cfg.heart3d_motion)
            assert call["hover"] is False
            assert call["tokens"] is not None and call["tokens"].style == "glass"
        for i, ((key, _label, rect), call) in enumerate(zip(ssd._FX_CARD_ITEMS, fx_calls)):
            assert call["role"] == "card"
            assert _rect_tuple(call["rect"]) == _rect_tuple(rect)
            assert call["radius"] == 11.0
            assert call["selected"] is (key == dlg.cfg.heart3d_fx)
            assert call["hover"] is False
        for i, call in enumerate(param_calls):
            assert call["role"] == "muted"
            assert _rect_tuple(call["rect"]) == _rect_tuple(ssd._ROW_RECTS[i])
            assert call["radius"] == 8.0
            assert call["selected"] is False and call["hover"] is False and call["disabled"] is False
            assert call["tokens"] is not None and call["tokens"].style == "glass"
        # 特殊内容画布绝不被替换成普通卡片：preview 不在 Token rect 中
        preview = _rect_tuple(ssd._PREVIEW)
        assert all(_rect_tuple(c["rect"]) != preview for c in panel_calls)
        # 3D 内容：预览 1 次 + 10 运动卡 + 5 特效卡 = 16 次，轨迹 10 次
        assert renderer_paint == 16
        assert trail_calls == [item[0] for item in ssd._MOTION_CARD_ITEMS]
        # 参数行内 −/+ 控件仍由 paint_neon_button 绘制（3 行 × 2），另有 3 个动作按钮
        btn_texts: list[str] = []
        orig_btn = ssd.paint_neon_button

        def btn_spy(p, r, text, **kw):
            btn_texts.append(str(text))
            return orig_btn(p, r, text, **kw)

        ssd.paint_neon_button = btn_spy
        try:
            _render(dlg, ssd.MW, ssd.MH)
        finally:
            ssd.paint_neon_button = orig_btn
        assert len(btn_texts) == 9
        assert btn_texts.count("−") == 3 and btn_texts.count("+") == 3
        assert _px(img, 40, 282) == SOUL_CONTAINER_PIXELS["glass"][(40, 282)]
        assert _px(img, 600, 555) == SOUL_CONTAINER_PIXELS["glass"][(600, 555)]
        assert _px(img, 40, 100) == SOUL_PREVIEW_PIXELS["glass"]
    finally:
        dlg.close()

    # motion 选中与悬停、fx 选中与悬停分别由 Token 驱动
    panel_calls.clear()
    dlg = _make_soul(tmp_path, heart="preset:3d", motion="spiral", hot=201)
    try:
        img = _render(dlg, ssd.MW, ssd.MH)
        motion_calls = panel_calls[:10]
        motion_keys = [item[0] for item in ssd._MOTION_CARD_ITEMS]
        assert [c["selected"] for c in motion_calls] == [k == "spiral" for k in motion_keys]
        assert [c["hover"] for c in motion_calls] == [i == 1 for i in range(10)]
        assert _px(img, 40, 282) == SOUL_MOTION_SELECTED_PIXELS[(40, 282)]
        assert _px(img, 175, 282) == SOUL_MOTION_SELECTED_PIXELS[(175, 282)]
    finally:
        dlg.close()

    panel_calls.clear()
    dlg = _make_soul(tmp_path, heart="preset:3d", fx="holo", hot=300)
    try:
        img = _render(dlg, ssd.MW, ssd.MH)
        fx_calls = panel_calls[10:15]
        fx_keys = [item[0] for item in ssd._FX_CARD_ITEMS]
        assert [c["selected"] for c in fx_calls] == [k == "holo" for k in fx_keys]
        assert [c["hover"] for c in fx_calls] == [i == 0 for i in range(5)]
        assert _px(img, 40, 468) == SOUL_FX_SELECTED_PIXELS[(40, 468)]
        assert _px(img, 175, 468) == SOUL_FX_SELECTED_PIXELS[(175, 468)]
    finally:
        dlg.close()

    # 绘制实现边界：纯容器迁移，特殊画布/控件源码未接入 Token
    frame_src = inspect.getsource(SoulSyncSettingsDialog._card_frame)
    assert 'draw_aux_panel(p, r, role="card"' in frame_src
    assert "selected=selected" in frame_src and "hover=hot" in frame_src
    assert "current_tokens()" in frame_src
    assert "rgb(56, 232, 255, 22)" not in frame_src and "rgb(10, 16, 30, 42)" not in frame_src
    params_src = inspect.getsource(SoulSyncSettingsDialog._paint_params)
    assert 'draw_aux_panel(p, row, role="muted"' in params_src
    assert "current_tokens()" in params_src and "paint_neon_button(" in params_src
    assert "rgb(10, 16, 30, 30)" not in params_src
    for name in ("_paint_preview", "_paint_palette_cell", "_paint_grad_card",
                 "_paint_motion_trail", "_paint_gradient_panel", "_paint_actions"):
        src = inspect.getsource(getattr(SoulSyncSettingsDialog, name))
        assert "draw_aux_panel" not in src, name
        assert "current_tokens" not in src, name
    preview_src = inspect.getsource(SoulSyncSettingsDialog._paint_preview)
    assert "_renderer.paint" in preview_src and "heart3d_tint" in preview_src
    assert "heart3d_gradient" in preview_src


def test_soul_semantic_colors_palette_and_gradient_cards_preserved(qapp, tmp_path):
    from heartwidget.ui.painters.glb_heart import HEART3D_COLOR_PRESETS, color_from_argb

    dlg = _make_soul(tmp_path, heart="preset:3d")
    try:
        texts = _trace_texts(ssd, dlg, ssd.MW, ssd.MH)
        by_text: dict[str, list[dict]] = {}
        for rec in texts:
            by_text.setdefault(rec["text"], []).append(rec)
        # 选中/悬停/普通项文字语义色与粗体保留
        assert by_text["旋转"][0]["color"] == (162, 244, 255, 255)
        assert by_text["旋转"][0]["bold"] is True
        assert by_text["摇摆"][0]["color"] == (170, 192, 222, 255)
        assert by_text["摇摆"][0]["bold"] is False
        # fx 默认 glow：能量辉光文字出现两次（预览标题 + 选中卡），选中卡为亮青粗体
        fx_label = [r for r in by_text["能量辉光"] if r["color"] == (162, 244, 255, 255)]
        assert fx_label and fx_label[0]["bold"] is True
        assert by_text["无特效"][0]["color"] == (170, 192, 222, 255)
        assert by_text["模型：内置 3D 心脏"][0]["color"] == (162, 244, 255, 255)
        assert by_text["3D 心脏 · 自动"][0]["color"] == (112, 226, 250, 255)
        assert by_text["1.0×"][0]["color"] == (162, 244, 255, 255)
        assert by_text["预览 · 72 BPM"][0]["color"] == (150, 236, 255, 255)
        assert "保存设置后生效 · 主悬浮窗实时预览 · 设置窗仅保留一个" in by_text
        # 关闭/启用状态文字颜色与原来一致
        assert len(texts) == 39
    finally:
        dlg.close()

    # 固定颜色色卡：四种主题下用户可选颜色保持原值，不被 Aux Token 覆盖
    presets = {k: QColor(*c) for k, _l, c in HEART3D_COLOR_PRESETS if c is not None}
    for style in ("glass", "dark", "light", "custom"):
        # 使用独立 manager 验证四种主题
        prev = aux_theme._global_manager
        mgr = AuxThemeManager(AuxAppearanceStore(tmp_path / f"aux_{style}.json"))
        set_active_manager(mgr)
        try:
            mgr.preview(THEME_CONFIGS[style])
            d = _make_soul(tmp_path, heart="preset:3d")
            try:
                img = _render(d, ssd.MW, ssd.MH)
                for key in ("cyan", "rose", "violet", "gold"):
                    c = presets[key]
                    x = int(round(ssd._PALETTE_RECTS[key].center().x()))
                    y = int(round(ssd._PALETTE_RECTS[key].center().y()))
                    assert _px(img, x, y) == c.getRgb()
            finally:
                d.close()
        finally:
            set_active_manager(prev)

    # 渐变模式：三张渐变卡色块保持配置颜色，不因主题中性化
    prev = aux_theme._global_manager
    mgr = AuxThemeManager(AuxAppearanceStore(tmp_path / "aux_grad.json"))
    set_active_manager(mgr)
    try:
        mgr.preview(THEME_CONFIGS["custom"])
        d = _make_soul(tmp_path, heart="preset:3d", color_mode="gradient", gangle=145)
        try:
            d.cfg.heart3d_g1 = "FF123456"
            d.cfg.heart3d_g2 = "FFABCDEF"
            d.cfg.heart3d_g3 = "FF654321"
            img = _render(d, ssd.MW, ssd.MH)
            for i, (_attr, _label, rect) in enumerate(ssd._GRAD_CARDS):
                attr = ssd._GRAD_CARD_ATTRS[i]  # 绘制实际使用的是按索引的 ATTRS 表
                expect = color_from_argb(getattr(d.cfg, attr)).getRgb()
                cx = int(round(rect.right() - 23.0))
                cy = int(round(rect.bottom() - 11.5))
                assert _px(img, cx, cy) == expect
            # 渐变面板切换后仍由原 hit 逻辑决定：旧色卡位置落在渐变卡/角度区命中上
            assert d._hit_test(ssd._GRAD_CARDS[0][2].center()) == 51
            assert d._hit_test(ssd._GRAD_CARDS[1][2].center()) == 52
            assert d._hit_test(ssd._GRAD_CARDS[2][2].center()) == 53
            assert d._hit_test(ssd._PALETTE_RECTS["cyan"].center()) == 51
            assert d._hit_test(ssd._PALETTE_RECTS["cyan"].center()) != 31
        finally:
            d.close()
    finally:
        set_active_manager(prev)


def test_soul_panel_switch_and_controls_interaction_preserved(qapp, tmp_path, monkeypatch):
    root = tmp_path / "soul_root"
    cfg = BgCfg()
    changed: list[int] = []
    dlg = SoulSyncSettingsDialog(None, cfg=cfg, on_changed=lambda: changed.append(1), root=root)
    dlg.show()
    qapp.processEvents()
    try:
        # 悬停反馈：关闭 / 顶部拖动区 / 运动卡 / 参数按钮 / 离开
        _move(dlg, soul_close_rect().center())
        assert dlg._hot_hit == 99
        _move(dlg, QPointF(100.0, 20.0))
        assert dlg._hot_hit == 0 and dlg.cursor().shape() == Qt.SizeAllCursor
        _move(dlg, ssd._MOTION_CARD_ITEMS[2][2].center())
        assert dlg._hot_hit == 202 and dlg.cursor().shape() == Qt.PointingHandCursor
        _move(dlg, ssd._ROW_BTNS[1][1].center())
        assert dlg._hot_hit == 11 and dlg.cursor().shape() == Qt.PointingHandCursor
        _leave(dlg)
        assert dlg._hot_hit == 0

        # 3D 开关（按钮入口）
        _click(dlg, ssd._BTN_TOGGLE.center(), qapp)
        assert cfg.heart == "preset:3d" and dlg._status_msg == "已启用 3D 心脏"
        assert changed and changed[-1] == 1
        _click(dlg, ssd._BTN_TOGGLE.center(), qapp)
        assert cfg.heart == "" and dlg._status_msg == "已切回 2D 心脏"
        _click(dlg, ssd._BTN_TOGGLE.center(), qapp)
        assert cfg.heart == "preset:3d"

        # 固定色卡：点选玫红 -> 选中状态与文字语义变化，颜色值不变
        _click(dlg, ssd._PALETTE_RECTS["rose"].center(), qapp)
        assert cfg.heart3d_theme == "rose" and cfg.heart3d_color_mode == "solid"
        assert dlg._status_msg == "已切换配色：霓虹粉"
        assert dlg._hit_test(ssd._PALETTE_RECTS["rose"].center()) == 33
        img_rose = _render(dlg, ssd.MW, ssd.MH)
        texts = _trace_texts(ssd, dlg, ssd.MW, ssd.MH)
        assert dlg._theme_label() == "霓虹粉"
        assert any(r["text"] == "已切换配色：霓虹粉" for r in texts)
        assert _px(img_rose, 597, 107) == (244, 114, 182, 255)

        # 自选颜色：调色器回调写回 custom 与颜色值
        class _FakePicker:
            def __init__(self, parent, initial, on_preview=None, title=""):
                self.title = title

            def exec(self):
                return QDialog.Accepted

            def selected_color(self):
                return QColor(18, 200, 120)

        monkeypatch.setattr(ssd, "ColorPickerDialog", _FakePicker)
        _click(dlg, ssd._PALETTE_RECTS["custom"].center(), qapp)
        assert cfg.heart3d_theme == "custom" and cfg.heart3d_color == "FF12C878"
        assert cfg.heart3d_color_mode == "solid"
        assert dlg._status_msg == "已设置自选颜色 #12C878"
        _click(dlg, ssd._PALETTE_RECTS["cyan"].center(), qapp)
        assert cfg.heart3d_theme == "cyan"

        # 面板切换：固定颜色 <-> 渐变；命中区域随之切换
        _click(dlg, ssd._COLOR_CHIP_GRAD.center(), qapp)
        assert cfg.heart3d_color_mode == "gradient"
        assert dlg._status_msg == "配色模式：渐变"
        assert dlg._hit_test(ssd._GRAD_CARDS[0][2].center()) == 51
        assert dlg._hit_test(ssd._PALETTE_RECTS["cyan"].center()) == 51  # 旧色卡坐标落于渐变卡1
        img_grad = _render(dlg, ssd.MW, ssd.MH)
        texts = _trace_texts(ssd, dlg, ssd.MW, ssd.MH)
        assert any(r["text"] == "渐变：起始色 → 中间色 → 结束色" for r in texts)
        assert not any(r["text"] == "当前：赛博青" for r in texts)
        assert _px(img_grad, int(ssd._GRAD_CARDS[0][2].right() - 23),
                   int(ssd._GRAD_CARDS[0][2].bottom() - 11.5)) == (56, 232, 255, 255)

        # 渐变三张色卡调色器 + 角度滑块（拖到中点约 180°）
        _click(dlg, ssd._GRAD_CARDS[0][2].center(), qapp)
        assert cfg.heart3d_g1 == "FF12C878"
        assert dlg._status_msg == "3D 心脏起始色：#12C878"
        _click(dlg, QPointF(ssd._GRAD_TRACK.center().x(), ssd._GRAD_ANGLE_HIT.center().y()), qapp)
        assert 175 <= int(cfg.heart3d_gangle) <= 185
        assert dlg._status_msg.startswith("渐变角度：")
        _click(dlg, ssd._COLOR_CHIP_SOLID.center(), qapp)
        assert cfg.heart3d_color_mode == "solid" and dlg._status_msg == "配色模式：固定颜色"
        assert dlg._hit_test(ssd._PALETTE_RECTS["cyan"].center()) == 31
        assert dlg._hit_test(ssd._GRAD_CARDS[0][2].center()) == 30  # 固定颜色模式重叠命中色卡

        # 动态轨迹：10 张卡逐张点击，状态与 cfg 同步
        for idx, (key, label, rect) in enumerate(ssd._MOTION_CARD_ITEMS):
            _click(dlg, rect.center(), qapp)
            assert cfg.heart3d_motion == key
            assert dlg._status_msg == f"动态轨迹：{label}"
            assert dlg._hit_test(rect.center()) == 200 + idx
        # 发光特效：5 张卡逐张点击
        for idx, (key, label, rect) in enumerate(ssd._FX_CARD_ITEMS):
            _click(dlg, rect.center(), qapp)
            assert cfg.heart3d_fx == key
            assert dlg._status_msg == f"发光特效：{label}"
            assert dlg._hit_test(rect.center()) == 300 + idx

        # 参数行：速度循环、跳动幅度钳制 2..40、粒子钳制 0..400
        cfg.heart3d_speed = "1.0"
        _click(dlg, ssd._ROW_BTNS[0][1].center(), qapp)
        assert cfg.heart3d_speed == "1.5" and dlg._status_msg == "动态速度：1.5×"
        _click(dlg, ssd._ROW_BTNS[0][0].center(), qapp)
        assert cfg.heart3d_speed == "1.0"
        cfg.heart3d_scale = 38
        _click(dlg, ssd._ROW_BTNS[1][1].center(), qapp)
        assert cfg.heart3d_scale == 40
        cfg.heart3d_scale = 4
        _click(dlg, ssd._ROW_BTNS[1][0].center(), qapp)
        assert cfg.heart3d_scale == 2
        cfg.heart3d_scale = 12
        _click(dlg, ssd._ROW_BTNS[1][1].center(), qapp)
        assert cfg.heart3d_scale == 14
        cfg.heart3d_particles = 10
        _click(dlg, ssd._ROW_BTNS[2][0].center(), qapp)
        assert cfg.heart3d_particles == 0
        assert dlg._status_msg == "心率驱动粒子：关闭"
        cfg.heart3d_particles = 390
        _click(dlg, ssd._ROW_BTNS[2][1].center(), qapp)
        assert cfg.heart3d_particles == 400
        _click(dlg, ssd._ROW_BTNS[2][0].center(), qapp)
        assert cfg.heart3d_particles == 370

        # 恢复内置 3D 心脏
        _click(dlg, ssd._BTN_RESET.center(), qapp)
        assert cfg.heart == "preset:3d" and cfg.heart3d == ""
        assert dlg._model.source == "内置 3D 心脏"
        assert dlg._status_msg == "已恢复内置 3D 心脏"

        # 关闭时定时器停止
        assert dlg._timer.isActive() is True
        _click(dlg, soul_close_rect().center(), qapp)
        assert not dlg.isVisible()
        assert dlg._timer.isActive() is False
    finally:
        dlg._timer.stop()
        dlg.close()

    # Esc 关闭
    d2 = SoulSyncSettingsDialog(None, cfg=BgCfg(), root=root)
    d2.show()
    qapp.processEvents()
    assert d2._timer.isActive() is True
    try:
        QTest.keyClick(d2, Qt.Key_Escape)
        qapp.processEvents()
        assert not d2.isVisible() and d2._timer.isActive() is False
    finally:
        d2._timer.stop()
        d2.close()


def test_soul_config_roundtrip_reload_and_lifecycle(qapp, tmp_path):
    root = tmp_path / "soul_root"
    cfg = BgCfg()
    cfg.heart = "preset:3d"
    cfg.heart3d_scale = 18
    cfg.heart3d_theme = "custom"
    cfg.heart3d_color = "FF12C878"
    cfg.heart3d_color_mode = "gradient"
    cfg.heart3d_g1, cfg.heart3d_g2, cfg.heart3d_g3 = "FF123456", "FFABCDEF", "FF654321"
    cfg.heart3d_gangle = 145
    cfg.heart3d_motion = "spiral"
    cfg.heart3d_speed = "1.5"
    cfg.heart3d_fx = "holo"
    cfg.heart3d_particles = 90
    dlg = SoulSyncSettingsDialog(None, cfg=cfg, root=root)
    dlg.show()
    qapp.processEvents()
    dlg._timer.stop()
    try:
        # 读取：新建窗口从同一 cfg 读取现有参数
        assert int(dlg.cfg.heart3d_scale) == 18
        assert dlg._theme_label() == "渐变"
        assert dlg._preview_bpm() == 72
        assert dlg._hit_test(ssd._GRAD_CARDS[0][2].center()) == 51
        # 修改：点击应用后写入草稿（共享 cfg）
        _click(dlg, ssd._ROW_BTNS[1][1].center(), qapp)
        assert cfg.heart3d_scale == 20
        _click(dlg, ssd._BTN_TOGGLE.center(), qapp)
        assert cfg.heart == ""
        _click(dlg, ssd._BTN_TOGGLE.center(), qapp)
        assert cfg.heart == "preset:3d"
        # 保存到磁盘并重新加载
        ini = tmp_path / "background.ini"
        cfg.save(ini)
        loaded = BgCfg.load(ini)
        assert loaded.heart == "preset:3d" and loaded.heart3d_scale == 20
        assert loaded.heart3d_theme == "custom" and loaded.heart3d_color == "FF12C878"
        assert loaded.heart3d_color_mode == "gradient"
        assert (loaded.heart3d_g1, loaded.heart3d_g2, loaded.heart3d_g3) == (
            "FF123456", "FFABCDEF", "FF654321")
        assert loaded.heart3d_gangle == 145 and loaded.heart3d_motion == "spiral"
        assert loaded.heart3d_speed == "1.5" and loaded.heart3d_fx == "holo"
        assert loaded.heart3d_particles == 90
        # 关闭后重新打开新窗口：读取加载后的参数
        dlg.close()
        dlg2 = SoulSyncSettingsDialog(None, cfg=loaded, root=root)
        dlg2.show()
        qapp.processEvents()
        dlg2._timer.stop()
        try:
            assert int(dlg2.cfg.heart3d_scale) == 20
            assert dlg2._theme_label() == "渐变"
            assert dlg2.cfg.heart3d_motion == "spiral" and dlg2.cfg.heart3d_fx == "holo"
            assert float(dlg2.windowOpacity()) == 1.0
            assert dlg2._hit_test(ssd._GRAD_CARDS[0][2].center()) == 51
            _click(dlg2, soul_close_rect().center(), qapp)
            assert not dlg2.isVisible() and dlg2._timer.isActive() is False
        finally:
            dlg2._timer.stop()
            dlg2.close()
    finally:
        dlg._timer.stop()
        dlg.close()


# ---------------------------------------------------------------------------
# 4. 四主题渲染、Token 像素 / 透明度联动与特殊画布像素
# ---------------------------------------------------------------------------
def test_four_themes_tokens_pixels_alpha_and_opacity_one(qapp, tmp_path):
    prev = aux_theme._global_manager
    mgr = AuxThemeManager(AuxAppearanceStore(tmp_path / "aux_appearance.json"))
    set_active_manager(mgr)
    try:
        for style in ("glass", "dark", "light", "custom"):
            mgr.preview(THEME_CONFIGS[style])
            # --- ModuleSettingsDialog ---
            m = _make_module(MODULE_BG, saved="bg")
            try:
                assert float(m.windowOpacity()) == 1.0
                mimg = _render(m, msd.MW, msd.MH)
                assert _digest(mimg) == MODULE_HASH_AFTER[f"{style}_bg_saved"]
                exp = MODULE_CONTAINER_PIXELS[style]
                assert _px(mimg, 250, 146) == exp["saved_row0"]
                assert _px(mimg, 250, 254) == exp["saved_row2"]
                assert _px(mimg, 250, 395) == exp["saved_footer"]
            finally:
                m.close()
            m_app = _make_module(MODULE_BG, saved="bg", last_apply=0, status="已应用预设一")
            try:
                assert float(m_app.windowOpacity()) == 1.0
                mimg = _render(m_app, msd.MW, msd.MH)
                if style == "glass":
                    assert _digest(mimg) == MODULE_HASH_AFTER["glass_bg_applied"]
                assert _px(mimg, 250, 146) == MODULE_CONTAINER_PIXELS[style]["applied_row0"]
                assert _px(mimg, 250, 200) == MODULE_CONTAINER_PIXELS[style]["applied_row1"]
            finally:
                m_app.close()
            # --- SoulSyncSettingsDialog ---
            s = _make_soul(tmp_path, heart="preset:3d")
            try:
                assert float(s.windowOpacity()) == 1.0
                simg = _render(s, ssd.MW, ssd.MH)
                assert _digest(simg) == SOUL_HASH_AFTER[f"{style}_active_3d"]
                for (x, y), expected in SOUL_CONTAINER_PIXELS[style].items():
                    assert _px(simg, x, y) == expected, (style, x, y)
                assert _px(simg, 40, 100) == SOUL_PREVIEW_PIXELS[style]
            finally:
                s.close()
            # 其它关键状态在 glass 主题下哈希与改造后基线一致
            if style == "glass":
                for key, (mid, kwargs) in MODULE_STATE_AFTER_HASH.items():
                    if not key.startswith("glass_") or key in ("glass_bg_saved", "glass_bg_applied"):
                        continue
                    d = _make_module(mid, **kwargs)
                    try:
                        assert _digest(_render(d, msd.MW, msd.MH)) == MODULE_HASH_AFTER[key], key
                    finally:
                        d.close()
                for key, kwargs in SOUL_STATE_AFTER_HASH.items():
                    if key in ("glass_active_3d",) or not key.startswith("glass_"):
                        continue
                    d = _make_soul(tmp_path, **kwargs)
                    try:
                        assert _digest(_render(d, ssd.MW, ssd.MH)) == SOUL_HASH_AFTER[key], key
                    finally:
                        d.close()
        # 容器 Alpha 随 bg_opacity 联动（Token 内部 alpha_for 驱动 draw_aux_panel）
        mgr.preview(THEME_CONFIGS["custom"])
        m90 = _make_module(MODULE_BG, saved="bg")
        try:
            a90 = _render(m90, msd.MW, msd.MH).pixelColor(250, 146).alpha()
        finally:
            m90.close()
        low = AuxAppearanceConfig(style="custom", bg_color="#4A3B66", bg_opacity=60,
                                  border_color="#9E8CC7", border_opacity=55)
        mgr.preview(low)
        m60 = _make_module(MODULE_BG, saved="bg")
        try:
            img60 = _render(m60, msd.MW, msd.MH)
            a60 = img60.pixelColor(250, 146).alpha()
            assert float(m60.windowOpacity()) == 1.0
        finally:
            m60.close()
        assert a60 < a90
        s60 = _make_soul(tmp_path, heart="preset:3d")
        try:
            simg60 = _render(s60, ssd.MW, ssd.MH)
            assert simg60.pixelColor(600, 555).alpha() < SOUL_CONTAINER_PIXELS["custom"][(600, 555)][3]
            assert float(s60.windowOpacity()) == 1.0
        finally:
            s60.close()
    finally:
        set_active_manager(prev)


# ---------------------------------------------------------------------------
# 5. preview / commit / cancel 主题生命周期与继承
# ---------------------------------------------------------------------------
class _PaintCounter(QObject):
    def __init__(self) -> None:
        super().__init__()
        self.count = 0

    def eventFilter(self, obj, event):  # noqa: N802
        if event.type() == QEvent.Paint:
            self.count += 1
        return False


def _lifecycle_make(kind: str, tmp_path: Path):
    if kind == "module":
        return _make_module(MODULE_BG, saved="bg"), msd.MW, msd.MH, \
            MODULE_HASH_AFTER["glass_bg_saved"], MODULE_HASH_AFTER["dark_bg_saved"], \
            MODULE_HASH_AFTER["light_bg_saved"]
    return _make_soul(tmp_path, heart="preset:3d"), ssd.MW, ssd.MH, \
        SOUL_HASH_AFTER["glass_active_3d"], SOUL_HASH_AFTER["dark_active_3d"], \
        SOUL_HASH_AFTER["light_active_3d"]


@pytest.mark.parametrize("kind", ["module", "soul"])
def test_preview_commit_cancel_and_new_window_inherit(qapp, tmp_path, kind):
    prev = aux_theme._global_manager
    mgr = AuxThemeManager(AuxAppearanceStore(tmp_path / f"aux_{kind}.json"))
    set_active_manager(mgr)
    try:
        dlg, w, h, h_glass, h_dark, h_light = _lifecycle_make(kind, tmp_path)
        counter = _PaintCounter()
        dlg.installEventFilter(counter)
        dlg.show()
        qapp.processEvents()
        if kind == "soul":
            dlg._timer.stop()
            dlg._time = 0.0
            dlg._last_ts = None
        try:
            mgr.register_window(dlg)
            assert float(dlg.windowOpacity()) == 1.0
            assert _digest(_render(dlg, w, h)) == h_glass

            # preview -> 已打开窗口实时刷新（事件过滤器捕获 Paint）
            counter.count = 0
            mgr.preview(THEME_CONFIGS["dark"])
            qapp.processEvents()
            assert counter.count > 0
            assert float(dlg.windowOpacity()) == 1.0
            assert _digest(_render(dlg, w, h)) == h_dark

            # 新窗口继承当前 preview 有效主题
            new_preview, _, _, _, _, _ = _lifecycle_make(kind, tmp_path)
            try:
                assert float(new_preview.windowOpacity()) == 1.0
                assert _digest(_render(new_preview, w, h)) == h_dark
            finally:
                if kind == "soul":
                    new_preview._timer.stop()
                new_preview.close()

            # commit 保留深色主题
            mgr.commit()
            qapp.processEvents()
            assert mgr.saved_config.style == "dark" and mgr.config.style == "dark"
            assert float(dlg.windowOpacity()) == 1.0
            assert _digest(_render(dlg, w, h)) == h_dark
            new_commit, _, _, _, _, _ = _lifecycle_make(kind, tmp_path)
            try:
                assert float(new_commit.windowOpacity()) == 1.0
                assert _digest(_render(new_commit, w, h)) == h_dark
            finally:
                if kind == "soul":
                    new_commit._timer.stop()
                new_commit.close()

            # preview 浅色后 cancel_preview -> 恢复已提交的深色
            counter.count = 0
            mgr.preview(THEME_CONFIGS["light"])
            qapp.processEvents()
            assert counter.count > 0
            assert float(dlg.windowOpacity()) == 1.0
            assert _digest(_render(dlg, w, h)) == h_light
            mgr.cancel_preview()
            qapp.processEvents()
            assert mgr.saved_config.style == "dark" and mgr.config.style == "dark"
            assert float(dlg.windowOpacity()) == 1.0
            assert _digest(_render(dlg, w, h)) == h_dark
            new_cancel, _, _, _, _, _ = _lifecycle_make(kind, tmp_path)
            try:
                assert float(new_cancel.windowOpacity()) == 1.0
                assert _digest(_render(new_cancel, w, h)) == h_dark
            finally:
                if kind == "soul":
                    new_cancel._timer.stop()
                new_cancel.close()
        finally:
            if kind == "soul":
                dlg._timer.stop()
            dlg.removeEventFilter(counter)
            dlg.close()
    finally:
        set_active_manager(prev)