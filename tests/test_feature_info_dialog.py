"""功能设置窗改版：书本按钮打开独立「这是什么 / 怎么用」说明窗。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from heartwidget.features.catalog import FEATURES_BY_ID, LISTED_FEATURES  # noqa: E402
from heartwidget.features.store import FeatureStore  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def test_settings_dialog_removes_description_blocks_and_has_book_button(qapp, monkeypatch):
    from heartwidget.ui.dialogs import feature_settings_dialog as fs
    from heartwidget.ui.dialogs.feature_settings_dialog import (
        FeatureSettingsDialog, FH, SAVE_LABEL, _CLOSE_BTN, _CLOSE_RECT, _PARAM_TOP,
        _PARAM_H, book_rect, settings_rect,
    )

    spec = FEATURES_BY_ID[36]  # 文字最长的功能之一
    dlg = FeatureSettingsDialog(None, spec, FeatureStore(None))
    dlg.show()
    qapp.processEvents()
    assert not dlg.grab().isNull()
    # 设置窗本体不再绘制「功能说明 / 使用方法」两大段
    assert not hasattr(dlg, "_paint_text_sections")
    captured: list[str] = []
    monkeypatch.setattr(fs, "draw_text", lambda p, rect, text, *a, **k: captured.append(str(text)))
    dlg.update()
    dlg.repaint()
    qapp.processEvents()
    assert not any("这是什么" in t or "怎么用" in t for t in captured)
    assert all(spec.what not in t and spec.how not in t for t in captured)

    # 标题不再带「· 设置」，底部按钮为「保存并关闭」
    assert dlg.windowTitle() == spec.title
    assert "· 设置" not in dlg.windowTitle()
    assert SAVE_LABEL == "保存并关闭"
    # 书本按钮在关闭键左侧，齿轮设置按钮在书本左侧，均不参与拖拽
    br = book_rect()
    sr = settings_rect()
    assert br.right() < _CLOSE_RECT.left()
    assert sr.right() < br.left() and sr.top() == pytest.approx(br.top())
    assert br.top() == pytest.approx(_CLOSE_RECT.top())
    assert dlg._hit_at(br.center()) == "book"
    assert dlg._hit_at(sr.center()) == "settings"
    assert dlg._hit_at(_CLOSE_RECT.center()) == "close"
    assert not dlg._is_draggable(br.center())
    assert not dlg._is_draggable(sr.center())
    assert dlg._is_draggable(QPointF(120.0, 24.0))
    # 紧凑布局：4 个参数的功能也不能压到底部按钮
    spec4 = FEATURES_BY_ID[32]
    dlg4 = FeatureSettingsDialog(None, spec4, FeatureStore(None))
    last_bottom = _PARAM_TOP + (len(spec4.params) - 1) * _PARAM_H + (_PARAM_H - 3.0)
    assert last_bottom < FH - 52.0
    assert dlg4.height() == int(FH) <= 360
    assert not dlg4.grab().isNull()
    dlg4.close()
    dlg.close()
    qapp.processEvents()


def test_book_button_opens_info_window_on_right_and_closes_with_settings(qapp, monkeypatch):
    from heartwidget.ui.dialogs import feature_info_dialog as fi
    from heartwidget.ui.dialogs.feature_info_dialog import (
        FeatureInfoDialog, close_rect, how_card_rect, what_card_rect,
    )
    from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog, book_rect
    from heartwidget.ui.dialogs.placement import beside_point

    spec = FEATURES_BY_ID[36]
    dlg = FeatureSettingsDialog(None, spec, FeatureStore(None))
    # 移到屏幕左侧之外，确保右侧有足够空间，验证优先落在设置窗右侧
    dlg.move(-500, 80)
    dlg.show()
    qapp.processEvents()

    drawn: list[str] = []
    titles: list[str] = []
    orig_wrapped = FeatureInfoDialog._draw_wrapped

    def spy_wrapped(self, p, rect, text, *a, **k):
        drawn.append(str(text))
        return orig_wrapped(self, p, rect, text, *a, **k)

    monkeypatch.setattr(FeatureInfoDialog, "_draw_wrapped", spy_wrapped)
    monkeypatch.setattr(fi, "draw_section_title",
                        lambda p, text, *a, **k: titles.append(str(text)))

    before_pos = dlg.pos()
    QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, book_rect().center().toPoint())
    qapp.processEvents()
    info = dlg._info_window
    assert isinstance(info, FeatureInfoDialog) and info.isVisible()
    assert info.spec is spec
    # 点击书本不触发设置窗拖拽
    assert dlg.pos() == before_pos
    # 位置在设置窗右侧（空间足够时优先右侧）
    assert info.pos() == beside_point(dlg, info, gap=10, align_top=True)
    assert info.x() >= dlg.x() + dlg.width() + 8
    # 说明窗内确实绘制了「这是什么 / 怎么用」两项及完整原文
    QTest.qWait(30)
    assert any("功能说明 · 这是什么" in t for t in titles)
    assert any("使用方法 · 怎么用" in t for t in titles)
    assert spec.what in drawn and spec.how in drawn
    assert not info.grab().isNull()
    assert what_card_rect().height() >= 100 and how_card_rect().height() >= 120

    # 再次点击书本复用同一个说明窗实例
    QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, book_rect().center().toPoint())
    qapp.processEvents()
    assert dlg._info_window is info

    # 说明窗自己的关闭键可用，关闭后引用清空
    QTest.mouseClick(info, Qt.LeftButton, Qt.NoModifier, close_rect().center().toPoint())
    qapp.processEvents()
    assert not info.isVisible()
    assert dlg._info_window is None

    # 再打开后关闭设置窗，说明窗随设置窗一并关闭
    QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, book_rect().center().toPoint())
    qapp.processEvents()
    info2 = dlg._info_window
    assert isinstance(info2, FeatureInfoDialog) and info2.isVisible()
    dlg.close()
    qapp.processEvents()
    assert not info2.isVisible()


def test_all_feature_descriptions_fit_in_separate_info_window(qapp):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QFontMetricsF
    from heartwidget.ui.dialogs.feature_info_dialog import (
        FeatureInfoDialog, how_card_rect, what_card_rect,
    )
    from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog, book_rect
    from heartwidget.ui.theme import make_font

    fm = QFontMetricsF(make_font(10.5, 0, bold=False))
    for spec in LISTED_FEATURES:
        # 每个有说明内容的功能设置窗都提供书本入口
        sd = FeatureSettingsDialog(None, spec, FeatureStore(None))
        assert sd._hit_at(book_rect().center()) == "book"
        sd.close()
        info = FeatureInfoDialog(None, spec)
        for card, text in ((what_card_rect(), spec.what), (how_card_rect(), spec.how)):
            inner = card.width() - 28.0
            br = fm.boundingRect(QRectF(0.0, 0.0, inner, 1000.0),
                                 int(Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap), text)
            assert br.height() <= card.height() - 14.0, (
                f"fid={spec.fid} text clipped: need {br.height():.1f}px, card {card.height():.1f}px"
            )
        info.close()
    qapp.processEvents()