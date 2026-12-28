"""监测面板功能弹窗互斥：同一时刻只允许一个功能窗口打开，点另一个即关闭上一个。"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
if str(PROJECT) not in sys.path:
    sys.path.insert(0, str(PROJECT))

from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from heartwidget.features import MonitorRuntime, SIMPLE_FEATURES  # noqa: E402
from heartwidget.ui.dialogs.activity_detect_dialog import ActivityDetectDialog  # noqa: E402
from heartwidget.ui.dialogs.mode_center_dialog import ModeCenterDialog  # noqa: E402
from heartwidget.ui.dialogs.feature_showcase_dialog import FeatureShowcaseDialog  # noqa: E402
from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog  # noqa: E402
from heartwidget.ui.dialogs.horror_mode_dialog import HorrorModeDialog  # noqa: E402
from heartwidget.ui.dialogs.world_tree_core_dialog import WorldTreeCoreDialog  # noqa: E402
from heartwidget.ui.dialogs.world_tree_style_dialog import WorldTreeStyleDialog  # noqa: E402
from heartwidget.ui.spark_window import SparkWindow  # noqa: E402
from heartwidget.ui.world_tree import PanelModeStore  # noqa: E402


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "exclusive_windows"
    if root.exists():
        shutil.rmtree(root)
    (root / "用户数据").mkdir(parents=True, exist_ok=True)
    return root


def _visible_feature_attrs(sp: SparkWindow) -> list[str]:
    out = []
    for attr in ("_settings_dialog", "_mode_center_dialog", "_showcase_dialog", "_activity_dialog",
                 "_sedentary_dialog", "_horror_dialog", "_breathing_dialog"):
        dlg = getattr(sp, attr, None)
        if dlg is not None:
            try:
                if dlg.isVisible():
                    out.append(attr)
            except RuntimeError:
                pass
    return out


def _visible_aux_attrs(sp: SparkWindow) -> list[str]:
    out = []
    for attr in ("_core_dialog", "_tree_style_dialog"):
        dlg = getattr(sp, attr, None)
        if dlg is not None:
            try:
                if dlg.isVisible():
                    out.append(attr)
            except RuntimeError:
                pass
    return out


def test_feature_windows_are_mutually_exclusive(qapp, tmp_path):
    rt = MonitorRuntime(root=_root(tmp_path))
    sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples, mode_store=PanelModeStore(None))
    try:
        sp.show()
        qapp.processEvents()

        # 1) 实时 HRV 计算 → 全息展示窗
        sp._open_feature(7)
        qapp.processEvents()
        showcase = sp._showcase_dialog
        assert isinstance(showcase, FeatureShowcaseDialog) and showcase.isVisible()
        assert _visible_feature_attrs(sp) == ["_showcase_dialog"]

        # 2) 工作模式 → 模式中心窗（工作页签）；展示窗必须关闭
        sp._open_feature(12)
        qapp.processEvents()
        bundle = sp._mode_center_dialog
        assert isinstance(bundle, ModeCenterDialog) and bundle.isVisible()
        assert bundle.windowTitle() == "任务模式" and sp._settings_dialog is None
        assert not showcase.isVisible()
        assert _visible_feature_attrs(sp) == ["_mode_center_dialog"]

        # 3) 恐怖片模式 → 恐怖片窗；工作模式窗必须关闭
        sp._open_feature(34)
        qapp.processEvents()
        horror = sp._horror_dialog
        assert isinstance(horror, HorrorModeDialog) and horror.isVisible()
        assert not bundle.isVisible()
        assert _visible_feature_attrs(sp) == ["_horror_dialog"]

        # 4) 实时 HRV 计算 → 展示窗；恐怖片窗必须关闭
        sp._open_feature(7)
        qapp.processEvents()
        showcase2 = sp._showcase_dialog
        assert isinstance(showcase2, FeatureShowcaseDialog) and showcase2.isVisible()
        assert not horror.isVisible()
        assert _visible_feature_attrs(sp) == ["_showcase_dialog"]

        # 5) 动态识别 → 动态识别窗；展示窗必须关闭
        sp._open_feature(36)
        qapp.processEvents()
        activity = sp._activity_dialog
        assert isinstance(activity, ActivityDetectDialog) and activity.isVisible()
        assert not showcase2.isVisible()
        assert _visible_feature_attrs(sp) == ["_activity_dialog"]

        # 6) 游戏模式 → 模式中心窗（游戏页签）；动态识别窗必须关闭
        sp._open_feature(17)
        qapp.processEvents()
        game = sp._mode_center_dialog
        assert isinstance(game, ModeCenterDialog) and game.isVisible()
        assert game.windowTitle() == "任务模式"
        assert not activity.isVisible()
        assert _visible_feature_attrs(sp) == ["_mode_center_dialog"]

        # 7) 恐怖片模式 → 恐怖片窗；游戏模式窗必须关闭；重复点击同一功能复用同一窗口
        sp._open_feature(34)
        qapp.processEvents()
        horror2 = sp._horror_dialog
        assert isinstance(horror2, HorrorModeDialog) and horror2.isVisible()
        assert not game.isVisible()
        sp._open_feature(34)
        qapp.processEvents()
        assert sp._horror_dialog is horror2 and horror2.isVisible()
        assert _visible_feature_attrs(sp) == ["_horror_dialog"]

        # 8) 世界树核心窗（圆球连点 5 次）→ 恐怖片窗必须关闭
        sp._open_world_core()
        qapp.processEvents()
        core = sp._core_dialog
        assert isinstance(core, WorldTreeCoreDialog) and core.isVisible()
        assert not horror2.isVisible()
        assert _visible_feature_attrs(sp) == []
        assert "_core_dialog" in _visible_aux_attrs(sp)

        # 9) 再点功能卡片 → 核心窗必须关闭
        sp._open_feature(12)
        qapp.processEvents()
        assert sp._mode_center_dialog is not None and sp._mode_center_dialog.isVisible()
        assert not core.isVisible()
        assert _visible_aux_attrs(sp) == []

        # 10) 世界树左上角树样式 → 功能窗关闭
        sp._open_tree_style_dialog()
        qapp.processEvents()
        style = sp._tree_style_dialog
        assert isinstance(style, WorldTreeStyleDialog) and style.isVisible()
        assert _visible_feature_attrs(sp) == []

        # 11) 从面板卡片点击（动态识别）→ 样式窗关闭，只留动态识别窗
        sp._scroll_y = 0.0
        idx36 = next(i for i, f in enumerate(SIMPLE_FEATURES) if f.fid == 36)
        tile = sp._tile_rect(idx36)
        assert sp._tile_at(tile.center()) == idx36
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, tile.center().toPoint())
        qapp.processEvents()
        assert isinstance(sp._activity_dialog, ActivityDetectDialog) and sp._activity_dialog.isVisible()
        assert not style.isVisible()
        assert _visible_feature_attrs(sp) == ["_activity_dialog"]

        # 12) 直接打开单项功能设置窗（fid 28）→ 动态识别窗关闭
        sp._open_feature(28)
        qapp.processEvents()
        single = sp._settings_dialog
        assert isinstance(single, FeatureSettingsDialog) and single.isVisible()
        assert sp._activity_dialog is None
        assert _visible_feature_attrs(sp) == ["_settings_dialog"]

        # 关闭面板会关闭当前打开的最后一个功能窗
        sp.close()
        qapp.processEvents()
        assert not single.isVisible()
        assert _visible_feature_attrs(sp) == []
    finally:
        try:
            sp.close()
        except Exception:
            pass
        rt.close()


def test_feature_aux_windows_stay_exclusive_when_switching_features(qapp, tmp_path):
    """功能主窗的右侧设置/说明辅助窗随主窗关闭，切换功能时不残留、不叠窗。"""
    from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog

    rt = MonitorRuntime(root=_root(tmp_path))
    sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples, mode_store=PanelModeStore(None))
    try:
        sp.show()
        qapp.processEvents()

        # 恐怖片主窗 + 齿轮设置窗
        sp._open_feature(34)
        qapp.processEvents()
        horror = sp._horror_dialog
        assert isinstance(horror, HorrorModeDialog) and horror.isVisible()
        sd_h = horror._aux.open_settings(34, rt.features, rt, show_action=False)
        qapp.processEvents()
        assert isinstance(sd_h, FeatureSettingsDialog) and sd_h.isVisible()
        assert _visible_feature_attrs(sp) == ["_horror_dialog"]

        # 切到动态识别：恐怖片主窗与其设置窗一并关闭，只留动态识别主窗
        sp._open_feature(36)
        qapp.processEvents()
        activity = sp._activity_dialog
        assert isinstance(activity, ActivityDetectDialog) and activity.isVisible()
        assert not horror.isVisible() and not sd_h.isVisible()
        assert _visible_feature_attrs(sp) == ["_activity_dialog"]

        # 动态识别 + 齿轮设置窗 → 切到引导呼吸：前两者都关闭
        sd_a = activity._aux.open_settings(36, rt.features, rt, show_action=False)
        qapp.processEvents()
        assert sd_a.isVisible()
        sp._open_feature(33)
        qapp.processEvents()
        breath = sp._breathing_dialog
        assert breath is not None and breath.isVisible()
        assert not activity.isVisible() and not sd_a.isVisible()
        assert _visible_feature_attrs(sp) == ["_breathing_dialog"]

        # 呼吸 → 全息展示 → 打开设置窗 → 切回恐怖片：设置窗与展示窗一起关闭
        sp._open_feature(7)
        qapp.processEvents()
        showcase = sp._showcase_dialog
        assert isinstance(showcase, FeatureShowcaseDialog) and showcase.isVisible()
        assert not breath.isVisible()
        sd_s = showcase._open_settings_window()
        qapp.processEvents()
        assert isinstance(sd_s, FeatureSettingsDialog) and sd_s.isVisible()
        sp._open_feature(34)
        qapp.processEvents()
        horror2 = sp._horror_dialog
        assert isinstance(horror2, HorrorModeDialog) and horror2.isVisible()
        assert not showcase.isVisible() and not sd_s.isVisible()
        assert _visible_feature_attrs(sp) == ["_horror_dialog"]

        # 关闭监测面板：所有主窗与辅助窗清空
        sd_h2 = horror2._aux.open_settings(34, rt.features, rt, show_action=False)
        qapp.processEvents()
        assert sd_h2.isVisible()
        sp.close()
        qapp.processEvents()
        assert _visible_feature_attrs(sp) == []
        assert not horror2.isVisible() and not sd_h2.isVisible()
    finally:
        try:
            sp.close()
        except Exception:
            pass
        rt.close()


def test_selected_showcase_tile_paints_without_qrect_api_error(qapp, tmp_path):
    """选中「实时 HRV 计算」时监测面板高亮行必须能正常绘制，不能抛 QRectF API 异常。"""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPainter, QPixmap

    rt = MonitorRuntime(root=_root(tmp_path))
    sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples, mode_store=PanelModeStore(None))
    try:
        sp.show()
        qapp.processEvents()
        sp._open_feature(7)
        qapp.processEvents()
        assert sp._showcase_dialog is not None and sp._showcase_dialog.isVisible()
        assert sp._showcase_dialog.shows_fid(7)

        idx = next(i for i, f in enumerate(SIMPLE_FEATURES) if f.fid == 7)
        pix = QPixmap(int(sp.width()), int(sp.height()))
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        try:
            sp._paint_tile(p, idx)
        finally:
            p.end()
        assert not pix.isNull()
    finally:
        try:
            sp.close()
        except Exception:
            pass
        rt.close()


def test_mode_center_window_opens_beside_panel_and_chain_shifts_left(qapp, tmp_path, monkeypatch):
    """主界面靠右打开监测面板后，任务模式窗仍紧贴面板右侧，整排左移后完整落在 2560 屏内。"""
    import heartwidget.ui.dialogs.placement as placement

    class FakeScreen:
        def availableGeometry(self):
            return QRect(0, 0, 2560, 1392)

    class FakeMain:
        def __init__(self):
            self.x, self.y, self.w, self.h = 2222, 1234, 320, 140

        def frameGeometry(self):
            return QRect(self.x, self.y, self.w, self.h)

        def move(self, x, y):
            self.x, self.y = int(x), int(y)

        def screen(self):
            return FakeScreen()

    main = FakeMain()
    rt = MonitorRuntime(root=_root(tmp_path))
    sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples, mode_store=PanelModeStore(None))
    try:
        sp.show_below(main)
        qapp.processEvents()
        assert sp.x() == main.x + main.w + 10

        monkeypatch.setattr(placement, "_screen_for", lambda anchor, dialog: FakeScreen())
        sp._open_feature(12)
        qapp.processEvents()

        dlg = sp._mode_center_dialog
        assert isinstance(dlg, ModeCenterDialog) and dlg.isVisible()
        assert main.x == 640
        assert sp.x() == main.x + main.w + 10 == 970
        assert dlg.x() == sp.x() + sp.width() + 10 == 1500
        assert dlg.x() + dlg.width() <= 2560
        assert sp.y() >= 0 and sp.y() + sp.height() <= 1392
        assert dlg.y() >= 0 and dlg.y() + dlg.height() <= 1392
    finally:
        try:
            sp.close()
        except Exception:
            pass
        rt.close()