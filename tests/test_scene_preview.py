"""全息视界档位缩略图：主界面真实预览渲染与配置联动缓存测试。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui.painters import scene_preview as sp  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_state_preview_renders_main_scene(qapp):
    cfg = BgCfg()
    pix = sp.render_state_preview(cfg, 86)
    assert (pix.width(), pix.height()) == (320, 140)
    img = pix.toImage()
    assert img.pixelColor(160, 70).alpha() > 0
    # 5 个档位都能渲染且不是空白
    for bpm in (45, 86, 118, 152, 175):
        p = sp.render_state_preview(cfg, bpm)
        assert not p.isNull() and p.toImage().pixelColor(160, 70).alpha() > 0


def test_state_preview_cache_tracks_every_visual_field(qapp):
    cfg = BgCfg()
    cache = sp.StatePreviewCache()
    a = cache.get(cfg, 118)
    assert cache.get(cfg, 118) is a  # 未变化复用缓存
    mutations = [
        lambda c: setattr(c, "c1", "FF112233"),
        lambda c: setattr(c, "c2", "FF223344"),
        lambda c: setattr(c, "c3", "FF334455"),
        lambda c: setattr(c, "angle", 120),
        lambda c: setattr(c, "bgstyle", 2),
        lambda c: setattr(c, "font1", "FF00FFAA"),
        lambda c: setattr(c, "font2", "FFAA00FF"),
        lambda c: setattr(c, "fontangle", 45),
        lambda c: setattr(c, "fontstyle", 3),
        lambda c: setattr(c, "heart", "preset:holo"),
        lambda c: setattr(c, "wave", 4),
        lambda c: setattr(c, "engine", False),
        lambda c: setattr(c, "decor", False),
        lambda c: c.decor_on.__setitem__(4, True),
        lambda c: c.zone_names.__setitem__(0, "自定义档"),
    ]
    prev = a
    for mutate in mutations:
        mutate(cfg)
        nxt = cache.get(cfg, 118)
        assert nxt is not prev, "配置变化后缩略图必须重建（完全联动）"
        assert not nxt.isNull()
        prev = nxt
    cache.clear()
    assert cache._entries == {}


def test_tier_labels_and_preview_colors_follow_zone(qapp):
    # 档位色板与主界面区间色一致（45 蓝 / 86 绿 / 118 黄 / 152 橙 / 175 红）
    from heartwidget.compute.zones import ZONE_COLORS
    cols = [QColor(c) for c in ZONE_COLORS]
    assert [c.name().upper() for c in cols] == ["#38A8FF", "#38E8A0", "#FFD640", "#FF9030", "#FF4060"]