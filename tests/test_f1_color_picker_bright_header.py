"""F1 专项测试：ColorPickerDialog 极亮自定义背景下标题/副标题/关闭 X 对比度修复。

覆盖：
  · 五种主题：glass / dark / light / 普通 custom / 极亮 custom(#EAF0F7)；
  · 标题、HOLO // PICKER 副标题、关闭按钮 X 的亮/暗派生色与对比度；
  · 极亮表面真实渲染像素可读性，关闭 X 悬停态可读性、悬停/离开/点击交互与点击区域保持；
  · preview / commit / cancel_preview 后标题区即时刷新，新窗口继承当前主题；
  · glass / dark / light / custom 整窗与修复前基线逐像素一致，极亮主题仅 header 区域变化，
    y>=48 的正文、三个功能画布、72 个 swatch 与全部控件像素保持不变；
  · 共享 hud_paint.draw_holo_title 在四种标准主题下对全部调用方保持原渲染，
    其他窗口的 draw_close_button / draw_round_close_button 保持原颜色与行为；
  · 所有配置读写均使用 pytest tmp_path，不触碰真实用户数据。
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import (  # noqa: E402
    AuxThemeManager, build_aux_tokens, current_tokens, set_active_manager,
)
from heartwidget.ui.dialogs import color_picker as cp  # noqa: E402
from heartwidget.ui.dialogs import hud_paint as hp  # noqa: E402
from heartwidget.ui.dialogs.color_picker import ColorPickerDialog  # noqa: E402
from heartwidget.ui.theme import ensure_fonts  # noqa: E402

THEME_CONFIGS = {
    "glass": AuxAppearanceConfig().apply_style("glass"),
    "dark": AuxAppearanceConfig().apply_style("dark"),
    "light": AuxAppearanceConfig().apply_style("light"),
    "custom": AuxAppearanceConfig(
        style="custom", bg_color="#4A3B66", bg_opacity=90,
        border_color="#9E8CC7", border_opacity=55,
    ),
    "bright": AuxAppearanceConfig(
        style="custom", bg_color="#EAF0F7", bg_opacity=90,
        border_color="#8C7B5A", border_opacity=55,
    ),
}
OTHER_WINDOW_TITLE_CASES = [
    ("base_pattern_dialog", "底色样式 · 设置", 24.0, 14.0, 18.0, 100),
    ("presets_dialog", "预设管理", 24.0, 14.0, 18.0, 100),
    ("global_presets_dialog", "整体预设 · 设置", 24.0, 14.0, 18.0, 100),
    ("music_logic_dialog", "音乐播放逻辑", 24.0, 14.0, 18.0, 100),
    ("soundwave_dialog", "声波律动 · 设置", 24.0, 14.0, 18.0, 100),
    ("soul_sync_dialog", "灵魂同步率 · 设置", 24.0, 14.0, 18.0, 100),
    ("module_settings_dialog", "幻域投影 · 设置", 24.0, 14.0, 18.0, 100),
    ("feature_settings_dialog", "任务模式", 24.0, 14.0, 17.5, 90),
    ("feature_info_dialog", "功能说明", 24.0, 14.0, 17.5, 90),
    ("feature_bundle_dialog", "任务模式", 24.0, 14.0, 17.5, 90),
    ("settings_dialog", "调律", 30.0, 18.0, 21.0, 66),
]
OTHER_WINDOW_FILES = tuple(f"{name}.py" for name, *_ in OTHER_WINDOW_TITLE_CASES)

HEADER_RECT = (0, 0, 440, 46)
BODY_RECT = (0, 48, 440, 572)
CLOSE_ROI = (391, 15, 28, 30)
TITLE_ROI = (22, 10, 220, 30)
SUBTITLE_ROI = (248, 18, 134, 18)

# 修复前（2026-12-26）离屏采集的基线摘要
HEADER_SHA = {
    "glass": "be0dd3d881c8be3c2c25bb483b26898a01d68fdb0acadae8c254a4e945cd7c87",
    "dark": "a5dc96175c9b8e042617ff2f199ff3f881062aeee5180c8b8b25dadd6404c303",
    "light": "63728286e83593ba2a87b6c098a5e59bbaa0e14c3e29162863a7af0d4b4b24ee",
    "custom": "b3ec200a4de79e157a2f65d497699816fde6bd3556e5cd6df2783262d0773c2f",
}
HOT_HEADER_SHA = {
    "glass": "0529407816db88a395c12b86ac5ed99ebc4ae8833acdb3ab92f4d579c51f190d",
    "dark": "bba7a812a474d6f4e53ec675f423fcfb47c8b6202c6719373d018a36d74690c7",
    "light": "256af9bae4a2cdad85d2955a6d1150100469b233ac5a27c71542dcbd3a51b71b",
    "custom": "747e69d11ec08a4ef160808c67a6c720df29c242bff5ccd2378dd38c1da802dc",
}
BRIGHT_HEADER_BEFORE_SHA = "57871339d895174069bca203e1fabfdb51bcfa0f8f609450883081578ed5d792"
CANVAS_GRAB_SHA = {
    "sv": "5731d3bb29df0753e8e38d75f26734ee978adef1ed280a394abddb3520c2a735",
    "hue": "0c59ed01249db8de026f70afb79d988626cdd70e2ae8a478cf47a1200bdb8c77",
    "preview": "0f2c122e12c61ae6e30968467a33b5dd4e18ebf7bba5ca166b3c567d5c638f90",
}
# F1 修改前（pre-F1）原始 draw_holo_title 对 11 个其他窗口调用参数 × 5 主题的逐像素基线
ORIGINAL_TITLE_SHA = {
    "glass:base_pattern_dialog": "0b90e6824d6a0b073b545c81cd662a3770a8eb1a8c7bb2462ab809500dfcaad3",
    "glass:presets_dialog": "bba78d45fe4d17ff2805ed1b89620019c441de75568f88260aa94419e0a8afd2",
    "glass:global_presets_dialog": "a0b2a67e998359d806d8f4e6bed79774c28dc8b83765bc56d452c01242689dba",
    "glass:music_logic_dialog": "1c6079fc68df1b09e987dfdb4355debe04d9ca6725be2337856efb25ddad9935",
    "glass:soundwave_dialog": "19568813c9a8aeaf6394a8911bc0f600d8019f62d87803d1c825d95bf7601775",
    "glass:soul_sync_dialog": "4abfdcb4592336678c5c2fbb267af5a1d987d1cc7ddad3b4adf6eb9911311e04",
    "glass:module_settings_dialog": "71e894b5c21dcfca4e521645a45f467f8deb6fbbaef3ea78df774874055cba27",
    "glass:feature_settings_dialog": "0f9a5cce79aa759b7abec4a59e81f8cfada78c7d7ad20a401b390b81936580bd",
    "glass:feature_info_dialog": "3ce9201f00e128d0245d6daff10f99e47ff30c8e65243d68279dbade4f17b061",
    "glass:feature_bundle_dialog": "0f9a5cce79aa759b7abec4a59e81f8cfada78c7d7ad20a401b390b81936580bd",
    "glass:settings_dialog": "5a6de27c9c21a7a6910c7b8c814501bbaf9dfedfc187c946d9b2f15c4ace116c",
    "dark:base_pattern_dialog": "cc91f09a2ae01f826330fa416e520f77c2dc2a010cc1cc96385015a81f454fa2",
    "dark:presets_dialog": "02ddb833a5dd7d14ceb6d41d8e0e8ae88108a341f94a16a88e124c5e9ef2500f",
    "dark:global_presets_dialog": "2fdbd0b66791831a308613018f158455f916c8bac470421228097b0f3df06dc6",
    "dark:music_logic_dialog": "f6635fdea9549c11b5f8b717f2b1830ae0510f88a9f0b3a3059de1f8059347cb",
    "dark:soundwave_dialog": "6c515c3a989316d91c2264bee941fce74117dd7ce18585047dd4eaa77c2f1d54",
    "dark:soul_sync_dialog": "2025f5daaf67c4a832d20239b2d7f0d5af4cc58d7dd58569b6a68a91507bc22f",
    "dark:module_settings_dialog": "5faef8a9f1407e8ae3435b9eec7147d48ea3b9acfa4eaec96201d981cd1349d9",
    "dark:feature_settings_dialog": "ac20043f95782d2e9bc923ee951f7ce5b99b12ff3f42faa83d9463a8696ba094",
    "dark:feature_info_dialog": "b0647584284f367ca94dfb1a4e7bab360a933020532b13d24ecc4c28058906a1",
    "dark:feature_bundle_dialog": "ac20043f95782d2e9bc923ee951f7ce5b99b12ff3f42faa83d9463a8696ba094",
    "dark:settings_dialog": "147bdc3171d2490507e897fddea4675df1fc2f00a443dcda4b841a492a6b701f",
    "light:base_pattern_dialog": "4d039ec1d701a90f601cb34cef52ec0fbb58b77965ca34bbbe9a200f3ca528b1",
    "light:presets_dialog": "a43ec0187fd2a6701d28d70861b47a6f6a69c81e69b6dd90542cf64c91a62cd1",
    "light:global_presets_dialog": "ad10bd50979a3aa1c72a26088d96e9fb2479135e3440779f4ba56f7767f8226e",
    "light:music_logic_dialog": "9e24ad652d7d0779a02203e050561eaab4161dbf7b0dd2788b490bd33917a7f4",
    "light:soundwave_dialog": "0ed8e2b0ac8a07c3bd8342f69ef746d7f80814f507da5545bea3d4d1c88751c7",
    "light:soul_sync_dialog": "3da86e64b7ba9b7334648a24f50f4b061179df380e96b07522c484696c90cbef",
    "light:module_settings_dialog": "9309d1c8222f5f1ad0bee6ceb5070d2215755c89839d39c5ff1d640ed49d82d0",
    "light:feature_settings_dialog": "a7e88b7ad76067b9bd47eb4871e2e339cd640382365cc32ba7cf46d938018aab",
    "light:feature_info_dialog": "36da723f889b14d88f1903e89974cab111fd5eb3df256a2dad555b60a38530b9",
    "light:feature_bundle_dialog": "a7e88b7ad76067b9bd47eb4871e2e339cd640382365cc32ba7cf46d938018aab",
    "light:settings_dialog": "955298a84177aade5b98a084a76877b69f8bf873eddbf1b98b345af6bfdbfa1c",
    "custom:base_pattern_dialog": "32b6abf6b3f4b50a48eac55a2b231bee1f47ae447a56ec7db76c9a689608bfb0",
    "custom:presets_dialog": "9a6a7d1ecfa3a03d1f366934716522c0112813560390f97a3dfea08527e14a13",
    "custom:global_presets_dialog": "3a2b8191ed0b3b59ae72933e228747f270951ce342ce4bef5ff16ceee00e2bce",
    "custom:music_logic_dialog": "0b87ef01fc25ee24fc0c09bf249d0b2392bfe56e970b55d455151565a95929df",
    "custom:soundwave_dialog": "8e0fccf886e186dccc6fe3e0ab182061185c9e8759ffae136306dddce81305db",
    "custom:soul_sync_dialog": "39a911233ed197308d7dff8d827c0378edfbc7b8dd7e7bb9e857494f5a8e199c",
    "custom:module_settings_dialog": "a83c8c17099bbbfec18bdc0b955663340bfdb527b96a712d17fa6932cd2f1228",
    "custom:feature_settings_dialog": "82b5a2b3ce4ca5a341bcfed183a4683a8086cd120e20c7b53c79be510b65a1b3",
    "custom:feature_info_dialog": "cd9f6c89e54bc8f94fe677c8c2eb7d80cbbc125164c54a0ba53a8c965978abde",
    "custom:feature_bundle_dialog": "82b5a2b3ce4ca5a341bcfed183a4683a8086cd120e20c7b53c79be510b65a1b3",
    "custom:settings_dialog": "a6d666b3624c35d9689706225b078ecbf57f876398ab61f5be2f9a1f529c192b",
    "bright:base_pattern_dialog": "ffdc580d30fca0fe598d460332e857d71bfdd39f861f0001e83d724405b51225",
    "bright:presets_dialog": "1a949888e3d538692653c5879dd3ed9a6e1ada059dbc12fb1080a40c1d1269a2",
    "bright:global_presets_dialog": "4a17881fa1525c2840b9517769668bcdee12cc35c2cb63c19583fe353dd2f5e6",
    "bright:music_logic_dialog": "df145d7c6dc4d6786f8b895a8081252c2c74d5700c81ba94a3fc23870a5785c9",
    "bright:soundwave_dialog": "f386defa9aa634bc13043542a53556cd6701fcb55124d04a94b74d96351f2a02",
    "bright:soul_sync_dialog": "8aa3f95f75fd54fdf6ff44fadddcfaf305630ab9004e4088594c94f0321d6ce9",
    "bright:module_settings_dialog": "4be7ea353b03ca1734e274ae837d40a33e450667da9d663eb45edfaf1ab7f5a7",
    "bright:feature_settings_dialog": "e7622e51a948a1be93480a64327a29edb5c45af3af1f5ae810b7bf50caec7cab",
    "bright:feature_info_dialog": "be9e3f7223faa96634521ccddb7903c17717e03e04773fc56d09b9bb95d683f7",
    "bright:feature_bundle_dialog": "e7622e51a948a1be93480a64327a29edb5c45af3af1f5ae810b7bf50caec7cab",
    "bright:settings_dialog": "9236f22923b32dd9ca679f9a4ba468aa3998e848ee4e3472e1cb5a3e44d2a0bc",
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
        try:
            mgr.cancel_preview()
        except Exception:
            pass
        set_active_manager(prev)


def _digest(img: QImage) -> str:
    conv = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    return hashlib.sha256(conv.constBits().tobytes()).hexdigest()


def _grab(widget) -> QImage:
    return widget.grab().toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied)


def _crop(img: QImage, rect: tuple[int, int, int, int]) -> QImage:
    x, y, w, h = rect
    return img.copy(x, y, w, h).convertToFormat(QImage.Format_ARGB32_Premultiplied)


def _header_grab(dlg) -> QImage:
    return _crop(_grab(dlg), HEADER_RECT)


def _body_grab(dlg) -> QImage:
    return _crop(_grab(dlg), BODY_RECT)


def _luma(c: QColor) -> float:
    return 0.2126 * c.red() + 0.7152 * c.green() + 0.0722 * c.blue()


def _roi_stats(img: QImage, rect: tuple[int, int, int, int]) -> tuple[float, int, int]:
    """返回 (最低亮度, <30 深色像素数, <120 深色像素数)。"""
    x, y, w, h = rect
    vals = []
    d30 = d120 = 0
    for yy in range(y, y + h):
        for xx in range(x, x + w):
            c = img.pixelColor(xx, yy)
            lum = _luma(c)
            vals.append(lum)
            if lum < 30.0:
                d30 += 1
            if lum < 120.0:
                d120 += 1
    return min(vals), d30, d120


def _blend(fg: QColor, alpha: int, bg: tuple[int, int, int]) -> tuple[int, int, int]:
    a = alpha / 255.0
    return tuple(int(round(c * a + b * (1.0 - a))) for c, b in zip((fg.red(), fg.green(), fg.blue()), bg))


def _contrast(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    def lin(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    la = 0.2126 * lin(a[0]) + 0.7152 * lin(a[1]) + 0.0722 * lin(a[2])
    lb = 0.2126 * lin(b[0]) + 0.7152 * lin(b[1]) + 0.0722 * lin(b[2])
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _new_dialog(qapp) -> ColorPickerDialog:
    dlg = ColorPickerDialog(None, QColor(56, 232, 255, 255), title="高级调色器")
    dlg.show()
    qapp.processEvents()
    dlg.grab()
    qapp.processEvents()
    return dlg


def _dispose_dialog(qapp, dlg) -> None:
    try:
        dlg.close()
    except Exception:
        pass
    try:
        dlg.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    except Exception:
        pass
    qapp.processEvents()


# ----------------------------------------------------------------------
# 1. 颜色派生与对比度
# ----------------------------------------------------------------------
def test_f1_header_colors_derive_from_existing_tokens_with_bright_contrast():
    toks = {name: build_aux_tokens(cfg) for name, cfg in THEME_CONFIGS.items()}
    assert not toks["glass"].is_bright_surface
    assert not toks["dark"].is_bright_surface
    assert not toks["light"].is_bright_surface
    assert not toks["custom"].is_bright_surface
    assert toks["bright"].is_bright_surface
    assert toks["bright"].ink_rgb == (10, 16, 30)

    for name in ("glass", "dark", "light", "custom"):
        tk = toks[name]
        assert hp.holo_title_color(tk).getRgb() == (244, 250, 255, 255)
        assert hp.holo_title_color(tk, theme_aware=True).getRgb() == (244, 250, 255, 255)
        assert cp._picker_subtitle_color(tk).getRgb() == (148, 170, 200, 200)
        normal, hot, disc = hp.theme_close_x_colors(tk)
        assert normal.getRgb() == (176, 210, 236, 200)
        assert hot.getRgb() == (248, 252, 255, 246)
        assert disc.getRgb() == (255, 255, 255, 16)

    tk = toks["bright"]
    default_title = hp.holo_title_color(tk)
    title = hp.holo_title_color(tk, theme_aware=True)
    subtitle = cp._picker_subtitle_color(tk)
    normal, hot, disc = hp.theme_close_x_colors(tk)
    # 默认标题颜色保持修改前固定浅色；仅 ColorPicker 显式启用时切深墨色
    assert default_title.getRgb() == (244, 250, 255, 255)
    assert title.getRgb() == (10, 16, 30, 255)
    assert subtitle.getRgb() == (10, 16, 30, 235)
    assert normal.getRgb() == (10, 16, 30, 220)
    assert hot.getRgb() == (10, 16, 30, 255)
    assert disc.getRgb() == (10, 16, 30, 22)

    bg = tk.surface_rgb
    for label, col, alpha, minimum in (
        ("title", title, title.alpha(), 7.0),
        ("subtitle", subtitle, subtitle.alpha(), 7.0),
        ("close_normal", normal, normal.alpha(), 7.0),
        ("close_hot", hot, hot.alpha(), 7.0),
    ):
        ratio = _contrast(_blend(col, alpha, bg), bg)
        assert ratio >= minimum, f"{label} contrast {ratio:.2f} < {minimum}"

    # 旧浅色在极亮表面上对比不足，用于证明修复具有实际可读性收益
    old_bg = tk.surface_rgb
    old_title_ratio = _contrast(_blend(QColor(244, 250, 255), 255, old_bg), old_bg)
    old_sub_ratio = _contrast(_blend(QColor(148, 170, 200), 200, old_bg), old_bg)
    old_close_ratio = _contrast(_blend(QColor(176, 210, 236), 200, old_bg), old_bg)
    assert old_title_ratio < 1.3
    assert old_sub_ratio < 2.2
    assert old_close_ratio < 1.8


# ----------------------------------------------------------------------
# 2. 四种标准主题：整窗 header / body 逐像素不变
# ----------------------------------------------------------------------
def test_f1_standard_themes_headers_identical_to_pre_fix_and_body_stable(qapp, isolated_manager):
    mgr = isolated_manager
    for name in ("glass", "dark", "light", "custom"):
        mgr.preview(THEME_CONFIGS[name])
        qapp.processEvents()
        dlg = _new_dialog(qapp)
        try:
            assert _digest(_header_grab(dlg)) == HEADER_SHA[name], name
            body_normal = _digest(_body_grab(dlg))
            assert cp._picker_subtitle_color() == QColor(148, 170, 200, 200)
            assert hp.holo_title_color() == QColor(244, 250, 255, 255)
            dlg._hot_close = True
            dlg.update()
            qapp.processEvents()
            assert _digest(_header_grab(dlg)) == HOT_HEADER_SHA[name], name
            # 悬停只重绘 header，正文、画布、72 swatch 不受影响
            assert _digest(_body_grab(dlg)) == body_normal, name
        finally:
            _dispose_dialog(qapp, dlg)


# ----------------------------------------------------------------------
# 3. 极亮自定义表面：实际渲染深字、对比度、悬停与离开
# ----------------------------------------------------------------------
def test_f1_bright_theme_real_render_is_dark_readable_and_hover_updates(qapp, isolated_manager):
    mgr = isolated_manager
    mgr.preview(THEME_CONFIGS["bright"])
    qapp.processEvents()
    dlg = _new_dialog(qapp)
    try:
        assert current_tokens().is_bright_surface
        normal_header = _header_grab(dlg)
        assert _digest(normal_header) != BRIGHT_HEADER_BEFORE_SHA
        normal_body = _digest(_body_grab(dlg))
        assert normal_body == _digest(_body_grab(dlg))

        title_min, title_d30, _ = _roi_stats(normal_header, TITLE_ROI)
        sub_min, _, sub_d120 = _roi_stats(normal_header, SUBTITLE_ROI)
        close_min, close_d30, close_d120 = _roi_stats(normal_header, CLOSE_ROI)
        assert title_min < 30.0 and title_d30 >= 200
        assert sub_min < 60.0 and sub_d120 >= 80
        assert close_min < 80.0 and close_d120 >= 8
        # 背景保持极亮，说明深色文字/图标确实落在亮色底板上
        bg = normal_header.pixelColor(300, 8)
        assert _luma(bg) > 230.0

        # 悬停：真实鼠标移动触发 hot 状态、手型光标与深墨 X，悬停雾圆可见
        QTest.mouseMove(dlg, QPoint(10, 300))
        qapp.processEvents()
        QTest.mouseMove(dlg, QPoint(404, 30))
        qapp.processEvents()
        assert dlg._hot_close is True
        assert dlg.cursor().shape() == Qt.PointingHandCursor
        hot_header = _header_grab(dlg)
        assert _digest(hot_header) != _digest(normal_header)
        hot_min, hot_d30, _ = _roi_stats(hot_header, CLOSE_ROI)
        assert hot_min < 30.0 and hot_d30 >= 8
        assert hot_header.pixelColor(404, 30) != normal_header.pixelColor(404, 30)
        assert _digest(_body_grab(dlg)) == normal_body

        # 离开：回到非 hot 状态，header 整像恢复原样，正文仍保持不变
        dlg.leaveEvent(QEvent(QEvent.Type.Leave))
        qapp.processEvents()
        assert dlg._hot_close is False
        assert _digest(_header_grab(dlg)) == _digest(normal_header)
        assert _digest(_body_grab(dlg)) == normal_body
    finally:
        _dispose_dialog(qapp, dlg)


# ----------------------------------------------------------------------
# 4. 关闭 X 几何、悬停/离开/点击交互保持不变
# ----------------------------------------------------------------------
def test_f1_close_button_geometry_and_mouse_behavior_unchanged(qapp, isolated_manager):
    mgr = isolated_manager
    mgr.preview(THEME_CONFIGS["bright"])
    qapp.processEvents()
    assert cp._CLOSE_RECT == QRectF(390.0, 16.0, 28.0, 28.0)
    dlg = _new_dialog(qapp)
    try:
        QTest.mouseMove(dlg, QPoint(10, 300))
        qapp.processEvents()
        QTest.mouseMove(dlg, QPoint(404, 30))
        qapp.processEvents()
        assert dlg._hot_close is True
        assert dlg.cursor().shape() == Qt.PointingHandCursor

        move_ev = QMouseEvent(
            QEvent.Type.MouseMove, QPointF(200.0, 300.0),
            QPointF(dlg.mapToGlobal(QPoint(200, 300))),
            Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        )
        dlg.mouseMoveEvent(move_ev)
        qapp.processEvents()
        assert dlg._hot_close is False
        assert dlg.cursor().shape() == Qt.ArrowCursor

        QTest.mouseClick(dlg, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(404, 30))
        qapp.processEvents()
        assert dlg.result() == QDialog.Rejected
        assert not dlg.isVisible()
    finally:
        _dispose_dialog(qapp, dlg)


# ----------------------------------------------------------------------
# 5. preview / commit / cancel_preview / 新窗口继承
# ----------------------------------------------------------------------
def test_f1_preview_commit_cancel_header_refresh_and_new_window_inherit(qapp, isolated_manager):
    mgr = isolated_manager
    app = qapp
    glass_dlg = _new_dialog(app)
    bright_dlg = new_dlg = None
    try:
        glass_header = _header_grab(glass_dlg)
        assert _digest(glass_header) == HEADER_SHA["glass"]

        mgr.preview(THEME_CONFIGS["dark"])
        app.processEvents()
        assert _digest(_header_grab(glass_dlg)) == HEADER_SHA["dark"]
        assert cp._picker_subtitle_color() == QColor(148, 170, 200, 200)

        mgr.preview(THEME_CONFIGS["bright"])
        app.processEvents()
        bright_header = _header_grab(glass_dlg)
        assert _digest(bright_header) != _digest(glass_header)
        # 共享函数默认恢复固定浅色；ColorPicker 的显式 theme_aware 仍为深墨色
        assert hp.holo_title_color() == QColor(244, 250, 255, 255)
        assert hp.holo_title_color(theme_aware=True) == QColor(10, 16, 30, 255)
        assert cp._picker_subtitle_color() == QColor(10, 16, 30, 235)
        assert _roi_stats(bright_header, TITLE_ROI)[1] >= 200
        assert _roi_stats(bright_header, SUBTITLE_ROI)[2] >= 80
        assert _roi_stats(bright_header, CLOSE_ROI)[2] >= 8

        mgr.cancel_preview()
        app.processEvents()
        assert current_tokens().is_bright_surface is False
        assert _digest(_header_grab(glass_dlg)) == _digest(glass_header)
        assert hp.holo_title_color() == QColor(244, 250, 255, 255)

        # preview -> commit：保持极亮 header 与 Token，新窗口继承当前主题
        mgr.preview(THEME_CONFIGS["bright"])
        app.processEvents()
        bright_header = _header_grab(glass_dlg)
        mgr.commit()
        app.processEvents()
        assert mgr.preview_active is False
        assert current_tokens().is_bright_surface is True
        assert _digest(_header_grab(glass_dlg)) == _digest(bright_header)
        bright_dlg = _new_dialog(app)
        new_dlg = bright_dlg
        assert _digest(_header_grab(bright_dlg)) == _digest(bright_header)
        assert hp.holo_title_color() == QColor(244, 250, 255, 255)
        assert hp.holo_title_color(theme_aware=True) == QColor(10, 16, 30, 255)
        assert cp._picker_subtitle_color() == QColor(10, 16, 30, 235)
    finally:
        if new_dlg is not None:
            _dispose_dialog(app, new_dlg)
        _dispose_dialog(app, glass_dlg)


# ----------------------------------------------------------------------
# 6. 三个功能画布、72 个 swatch、布局/尺寸完整保护
# ----------------------------------------------------------------------
def test_f1_bright_theme_canvases_swatches_and_layout_untouched(qapp, isolated_manager):
    mgr = isolated_manager
    mgr.preview(THEME_CONFIGS["bright"])
    qapp.processEvents()
    dlg = _new_dialog(qapp)
    try:
        assert (dlg.width(), dlg.height()) == (440, 620)
        assert cp._CLOSE_RECT == QRectF(390.0, 16.0, 28.0, 28.0)
        assert type(dlg._sv).__name__ == "_SVSquare"
        assert type(dlg._hue_bar).__name__ == "_HueBar"
        assert type(dlg._preview).__name__ == "_Preview"
        assert (dlg._sv.x(), dlg._sv.y(), dlg._sv.width(), dlg._sv.height()) == (18, 79, 200, 150)
        assert (dlg._hue_bar.x(), dlg._hue_bar.y(), dlg._hue_bar.width(), dlg._hue_bar.height()) == (225, 48, 200, 16)
        assert (dlg._preview.x(), dlg._preview.y(), dlg._preview.width(), dlg._preview.height()) == (225, 70, 200, 44)
        assert len(dlg._swatch_buttons) == 72
        for i, btn in enumerate(dlg._swatch_buttons):
            assert (btn.x(), btn.y(), btn.width(), btn.height()) == (
                28 + 33 * (i % 12), 474 + 18 * (i // 12), 21, 16,
            )
        # 三个功能画布渲染逐字节保持 L4 冻结基线（与修复前完全一致）
        assert _digest(dlg._sv.grab().toImage()) == CANVAS_GRAB_SHA["sv"]
        assert _digest(dlg._hue_bar.grab().toImage()) == CANVAS_GRAB_SHA["hue"]
        assert _digest(dlg._preview.grab().toImage()) == CANVAS_GRAB_SHA["preview"]
    finally:
        _dispose_dialog(qapp, dlg)


# ----------------------------------------------------------------------
# 7. 其他 hud_paint 调用窗口：标准主题标题逐像素不变，旧关闭按钮不变
# ----------------------------------------------------------------------
def _render_title(case, tk, *, theme_aware: bool = False) -> QImage:
    _, text, x, y, em, glow_a = case
    img = QImage(360, 50, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor(*tk.effective_rgb))
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
    hp.draw_holo_title(p, text, x, y, em, glow_a, theme_aware=theme_aware)
    p.end()
    return img


def _render_close(fn, hot: bool) -> QImage:
    img = QImage(40, 40, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    if fn is hp.draw_close_button:
        fn(p, QRectF(6.0, 6.0, 28.0, 28.0), hot=hot)
    elif fn is hp.draw_round_close_button:
        fn(p, QRectF(6.0, 6.0, 28.0, 28.0), hot=hot)
    else:
        fn(p, 20.0, 20.0, hot=hot)
    p.end()
    return img


def test_f1_other_hud_paint_callers_titles_and_close_buttons_unaffected(qapp, isolated_manager):
    from heartwidget.ui.painters.header import paint_holo_close_x

    mgr = isolated_manager
    toks = {name: build_aux_tokens(cfg) for name, cfg in THEME_CONFIGS.items()}
    # 全部 11 个其他调用方 × 5 种主题：默认标题绘制结果必须与 F1 修改前原始基线逐字节一致
    for name in THEME_CONFIGS:
        mgr.preview(THEME_CONFIGS[name])
        qapp.processEvents()
        tk = toks[name]
        for case in OTHER_WINDOW_TITLE_CASES:
            img = _render_title(case, tk)
            assert _digest(img) == ORIGINAL_TITLE_SHA[f"{name}:{case[0]}"], (name, case[0])
            if name == "bright":
                # 极亮主题下其他窗口默认标题仍为原固定浅色，不得出现深色标题像素
                assert _roi_stats(img, (0, 0, 360, 50))[1] == 0, case[0]

    # ColorPicker 显式开启 theme_aware 后仍正常派生深色标题（非亮色保持浅色）
    picker_case = ("color_picker", "高级调色器", 24.0, 14.0, 18.0, 100)
    for name in ("glass", "dark", "light", "custom"):
        mgr.preview(THEME_CONFIGS[name])
        qapp.processEvents()
        aware_img = _render_title(picker_case, toks[name], theme_aware=True)
        default_img = _render_title(picker_case, toks[name], theme_aware=False)
        assert _digest(aware_img) == _digest(default_img), name
    mgr.preview(THEME_CONFIGS["bright"])
    qapp.processEvents()
    bright_img = _render_title(picker_case, toks["bright"], theme_aware=True)
    assert _digest(bright_img) != _digest(_render_title(picker_case, toks["bright"], theme_aware=False))
    assert _roi_stats(bright_img, (0, 0, 360, 50))[1] >= 200

    # draw_close_button / draw_round_close_button 不读取主题，5 个主题（含 bright）均保持旧行为
    for name in THEME_CONFIGS:
        mgr.preview(THEME_CONFIGS[name])
        qapp.processEvents()
        for hot in (False, True):
            ref = _render_close(paint_holo_close_x, hot)
            assert _digest(_render_close(hp.draw_close_button, hot)) == _digest(ref), (name, hot)
            assert _digest(_render_close(hp.draw_round_close_button, hot)) == _digest(ref), (name, hot)


def test_f1_only_color_picker_explicitly_enables_theme_aware_title():
    sig = inspect.signature(hp.draw_holo_title)
    param = sig.parameters["theme_aware"]
    assert param.kind == inspect.Parameter.KEYWORD_ONLY
    assert param.default is False
    assert sig.parameters["x"].default is inspect.Parameter.empty
    # 原调用方式（6 个位置参数）仍可正常调用
    img = QImage(360, 50, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.black)
    p = QPainter(img)
    hp.draw_holo_title(p, "兼容性", 24.0, 14.0, 18.0, 100)
    p.end()

    dialogs_dir = Path(__file__).resolve().parents[1] / "heartwidget" / "ui" / "dialogs"
    for fname in OTHER_WINDOW_FILES:
        tree = ast.parse((dialogs_dir / fname).read_text(encoding="utf-8"))
        calls = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "draw_holo_title"
        ]
        assert calls, fname
        for call in calls:
            assert all(kw.arg != "theme_aware" for kw in call.keywords), fname
            assert not call.keywords, fname
            assert not any(isinstance(arg, ast.Starred) for arg in call.args), fname
            assert len(call.args) <= 6, fname

    cp_tree = ast.parse((dialogs_dir / "color_picker.py").read_text(encoding="utf-8"))
    cp_calls = [
        node for node in ast.walk(cp_tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        and node.func.id == "draw_holo_title"
    ]
    assert len(cp_calls) == 1
    keywords = {kw.arg: kw.value for kw in cp_calls[0].keywords}
    assert set(keywords) == {"theme_aware"}
    assert isinstance(keywords["theme_aware"], ast.Constant)
    assert keywords["theme_aware"].value is True