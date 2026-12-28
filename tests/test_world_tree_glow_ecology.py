"""世界树「微光生态 / 赛博玻璃态」联动测试：激活态花苞、悬停高亮路径、点击绽放反馈。"""

from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from heartwidget.config.world_tree import WorldTreeConfig
from heartwidget.ui.world_tree import (
    NODE_RECTS, WorldTreeRenderer, node_bud_pos,
)


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _render(r: WorldTreeRenderer, cfg: WorldTreeConfig | None = None, **kw):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter, QPixmap

    pm = QPixmap(520, 600)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    kw.setdefault("time_s", 1.4)
    kw.setdefault("dpr", 1.0)
    r.paint_scene(p, 520, 600, config=cfg or WorldTreeConfig(), pointer_x=0.0, pointer_y=0.0, **kw)
    p.end()
    return pm.toImage().convertToFormat(QImage.Format_RGBA8888)


def _roi(img, x: int, y: int, w: int, h: int) -> bytes:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QImage

    part = img.copy(QRect(int(x), int(y), int(w), int(h))).convertToFormat(QImage.Format_RGBA8888)
    return bytes(part.constBits())


def _roi_brightness(img, x: int, y: int, w: int, h: int) -> int:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QImage

    part = img.copy(QRect(int(x), int(y), int(w), int(h))).convertToFormat(QImage.Format_RGBA8888)
    raw = bytes(part.constBits())
    return sum(raw[0::4]) + sum(raw[1::4]) + sum(raw[2::4])


def test_world_tree_bud_positions_sit_on_node_rects():
    for key, rect in NODE_RECTS.items():
        bx, by = node_bud_pos(key)
        assert abs(by - rect.center().y()) < 1e-6
        assert rect.left() < bx < rect.right()


def test_world_tree_active_category_buds_bloom_and_others_stay_closed(qapp):
    r = WorldTreeRenderer()
    cfg = WorldTreeConfig(particle_density=0)
    closed = _render(r, cfg, active_categories=())
    one_lit = _render(r, cfg, active_categories=("work",))
    # work 花苞区域明显变亮（饱满发光呼吸），未激活的 hrv 花苞保持灰白含苞
    assert _roi_brightness(one_lit, 24, 205, 74, 62) > _roi_brightness(closed, 24, 205, 74, 62) + 600
    assert _roi(_render(r, cfg, active_categories=("work",), time_s=1.4), 34, 136, 44, 36) == _roi(closed, 34, 136, 44, 36)
    # 已激活花苞带呼吸：不同时刻 work 花苞区域不同
    later = _render(r, cfg, active_categories=("work",), time_s=2.9)
    assert _roi(one_lit, 24, 205, 74, 62) != _roi(later, 24, 205, 74, 62)


def test_world_tree_hover_lights_path_and_dims_unrelated_branches(qapp):
    r = WorldTreeRenderer()
    cfg = WorldTreeConfig(particle_density=0)
    plain = _render(r, cfg)
    hover_work = _render(r, cfg, hover_category="work")
    hover_health = _render(r, cfg, hover_category="health")
    # work 枝中段（新树形：主干 y≈358 分叉后向左下方划出柔弧，再折向枝头花苞）
    work_mid = (152, 344, 46, 32)
    assert _roi(plain, *work_mid) != _roi(hover_work, *work_mid)
    # work 被悬停时：work 枝中段（高亮能量线）比悬停 health 时明显更亮
    assert _roi_brightness(hover_work, *work_mid) > _roi_brightness(hover_health, *work_mid) + 900
    # work 被悬停时：无关的 health 枝中段（低垂主枝，y≈396 一带）被压暗
    health_mid = (142, 390, 48, 32)
    assert _roi_brightness(hover_work, *health_mid) < _roi_brightness(hover_health, *health_mid) - 300
    # 悬停时主干段也有能量线（根部 → 分叉）
    assert _roi_brightness(hover_work, 240, 430, 36, 60) > _roi_brightness(plain, 240, 430, 36, 60)


def test_world_tree_note_click_blooms_and_fades(qapp):
    r = WorldTreeRenderer()
    cfg = WorldTreeConfig(particle_density=0)
    bud_roi = (10, 190, 116, 118)
    plain = _render(r, cfg)
    r._click_key = "work"
    r._click_at = time.monotonic() - 0.30
    clicked = _render(r, cfg)
    assert _roi(clicked, *bud_roi) != _roi(plain, *bud_roi)
    assert _roi_brightness(clicked, *bud_roi) > _roi_brightness(plain, *bud_roi)
    # 超过动画时长后回到普通帧（不残留点击特效）
    r._click_at = time.monotonic() - 5.0
    expired = _render(r, cfg)
    assert _roi(expired, *bud_roi) == _roi(plain, *bud_roi)
    # 点击核心露珠：核心周围扩散涟漪
    core_roi = (196, 396, 128, 116)
    r._click_key = "__core__"
    r._click_at = time.monotonic() - 0.30
    core_clicked = _render(r, cfg)
    assert _roi(core_clicked, *core_roi) != _roi(plain, *core_roi)


def _firefly_alpha(r: WorldTreeRenderer, cfg: WorldTreeConfig, part: str) -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter, QPixmap

    pm = QPixmap(520, 600)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    best = 0
    for step in range(0, 60):
        t = step * 0.25
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(0, 0, 520, 600, Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        r._paint_fireflies(p, t, cfg, cfg.spec, part)
        img = pm.toImage().convertToFormat(QImage.Format_RGBA8888)
        raw = bytes(img.constBits())
        best = max(best, sum(raw[3::4]))
    p.end()
    return best


def test_world_tree_fireflies_follow_particle_density(qapp):
    r = WorldTreeRenderer()
    assert {k for k, *_ in r._fireflies} == set(NODE_RECTS)
    assert len(r._fireflies) >= 6
    for key, (root_path, br_path, frac) in r._flow_paths.items():
        assert 0.0 < frac < 1.0 and root_path.length() > 1.0 and br_path.length() > 1.0
        # 树根→分叉路径的终点与主枝起点衔接（能量线 / 萤火虫连续不跳变）
        assert abs(root_path.pointAtPercent(1.0).x() - br_path.pointAtPercent(0.0).x()) < 1e-3
        assert abs(root_path.pointAtPercent(1.0).y() - br_path.pointAtPercent(0.0).y()) < 1e-3
    # 粒子密度 0：不出现萤火虫；密度 100：树干段与枝干段都有光点沿路径爬行
    cfg0 = WorldTreeConfig(particle_density=0)
    cfg100 = WorldTreeConfig(particle_density=100)
    assert _firefly_alpha(r, cfg0, "trunk") == 0
    assert _firefly_alpha(r, cfg0, "branch") == 0
    assert _firefly_alpha(r, cfg100, "trunk") > 0
    assert _firefly_alpha(r, cfg100, "branch") > 0