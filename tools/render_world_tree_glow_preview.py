"""开发工具：offscreen 渲染「世界树 · 微光生态 / 赛博玻璃态（第二轮）」预览图到 截图预览\\。

第二轮改动：自然 S 型主干 + 错落主枝/二级三级细枝、节点文字微胶囊底托、主窗与样式窗毛玻璃轻量化。
离屏渲染没有真实桌面壁纸，这里用一块模拟「模糊桌面壁纸」作为玻璃底，让半透明毛玻璃效果可见。

用法（在项目根目录下）：
    .venv\\Scripts\\python.exe tools\\render_world_tree_glow_preview.py
输出：
    140_监测面板_世界树_微光生态_激活与含苞.png
    141_世界树_微光生态_悬停能量线.png
    142_世界树_微光生态_点击绽放.png
    143_世界树_微光生态_四样式对比.png
    144_监测面板_世界树微光生态_整窗.png
    145_监测面板_世界树_毛玻璃主窗.png
    146_世界树样式_毛玻璃设置窗.png
    147_监测面板_简洁模式_毛玻璃卡片.png
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QRadialGradient  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from heartwidget.config.world_tree import WORLD_TREE_STYLE_ORDER, WorldTreeConfig, style_spec  # noqa: E402
from heartwidget.features.runtime import MonitorRuntime  # noqa: E402
from heartwidget.ui.dialogs.world_tree_style_dialog import WorldTreeStyleDialog  # noqa: E402
from heartwidget.ui.spark_window import SparkWindow  # noqa: E402
from heartwidget.ui.world_tree import (  # noqa: E402
    MODE_SIMPLE, MODE_WORLD_TREE, PanelModeStore, WorldTreeRenderer,
)

OUT = ROOT / "截图预览"
OUT.mkdir(exist_ok=True)
app = QApplication.instance() or QApplication([])
renderer = WorldTreeRenderer()


def wallpaper(w: int, h: int, seed: int = 0) -> QImage:
    """模拟一块被系统 Acrylic 模糊后的桌面壁纸：冷蓝星空 + 紫/青/暖光斑。"""
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor(22, 32, 56))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    g = QLinearGradient(0, 0, w, h)
    g.setColorAt(0.0, QColor(46, 78, 132))
    g.setColorAt(0.45, QColor(32, 46, 84))
    g.setColorAt(1.0, QColor(46, 36, 72))
    p.fillRect(0, 0, w, h, g)
    blobs = (
        (0.16, 0.18, 0.46, QColor(96, 160, 236, 170)),
        (0.86, 0.12, 0.40, QColor(186, 150, 110, 120)),
        (0.82, 0.58, 0.52, QColor(136, 96, 196, 150)),
        (0.20, 0.78, 0.48, QColor(52, 152, 164, 130)),
        (0.52, 0.42, 0.30, QColor(70, 110, 180, 90)),
        (0.60, 0.92, 0.32, QColor(206, 120, 140, 80)),
    )
    for fx, fy, fr, col in blobs:
        cx = fx * w + seed * 17
        cy = fy * h - seed * 9
        rr = fr * max(w, h)
        rg = QRadialGradient(QPointF(cx, cy), rr)
        rg.setColorAt(0.0, col)
        mid = QColor(col.red(), col.green(), col.blue(), int(col.alpha() * 0.45))
        rg.setColorAt(0.55, mid)
        rg.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
        p.fillRect(0, 0, w, h, QBrush(rg))
    # 几缕斜向柔光，让玻璃的 backdrop blur 有层次可辨
    for i, (x0, y0, x1, y1, a) in enumerate(((0.0, 0.32, w, 0.06, 26), (0.0, 0.86, w, 0.52, 18), (w * 0.3, 0.0, w * 0.9, h, 16))):
        lg = QLinearGradient(x0, y0, x1, y1)
        lg.setColorAt(0.0, QColor(255, 255, 255, 0))
        lg.setColorAt(0.45, QColor(255, 255, 255, a))
        lg.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(0, 0, w, h, QBrush(lg))
    p.end()
    return img


def scene_image(style: str = "silver", t: float = 2.4, px: float = 0.0, py: float = 0.0,
                seed: int = 0, **kw) -> QImage:
    """在模拟模糊壁纸 + 窗口毛玻璃 tint 上渲染世界树场景（与主窗口真实绘制层次一致）。"""
    img = wallpaper(520, 600, seed=seed)
    p = QPainter(img)
    p.fillRect(0, 0, 520, 600, QColor(15, 20, 32, 84))
    cfg = WorldTreeConfig(style=style, particle_density=70, depth_3d=65, anim_speed=100)
    renderer.paint_scene(p, 520, 600, time_s=t, dpr=1.0, config=cfg, pointer_x=px, pointer_y=py, **kw)
    p.end()
    return img


def save_scene(name: str, **kw) -> None:
    img = scene_image(**kw)
    img.save(str(OUT / name))
    print(name)


def four_styles_sheet() -> None:
    imgs = {key: scene_image(style=key, seed=i) for i, key in enumerate(WORLD_TREE_STYLE_ORDER)}
    sheet = QImage(1040, 1200, QImage.Format_ARGB32_Premultiplied)
    sheet.fill(QColor(4, 8, 16))
    p = QPainter(sheet)
    f = QFont("Microsoft YaHei UI")
    f.setPixelSize(16)
    f.setBold(True)
    p.setFont(f)
    for i, key in enumerate(WORLD_TREE_STYLE_ORDER):
        x = (i % 2) * 520
        y = (i // 2) * 600
        p.drawImage(x, y, imgs[key])
        spec = style_spec(key)
        p.fillRect(x + 10, y + 552, 300, 38, QColor(8, 12, 22, 168))
        p.setPen(QColor(224, 246, 255))
        p.drawText(QRectF(x + 20, y + 552, 286, 38), Qt.AlignLeft | Qt.AlignVCenter,
                   f"{spec.title} · {spec.desc}")
    p.end()
    sheet.save(str(OUT / "143_世界树_微光生态_四样式对比.png"))
    print("143_世界树_微光生态_四样式对比.png")


def render_panel(filename: str, *, mode: str = MODE_WORLD_TREE, hover_key: str = "",
                 tree_cfg: WorldTreeConfig | None = None) -> None:
    tmp_root = Path(tempfile.mkdtemp(prefix="wt_glow_preview_"))
    (tmp_root / "用户数据").mkdir(parents=True, exist_ok=True)
    rt = MonitorRuntime(root=tmp_root)
    sp = None
    try:
        sp = SparkWindow(runtime=rt, mode_store=PanelModeStore(None, default=MODE_WORLD_TREE))
        if mode != MODE_WORLD_TREE:
            sp._set_mode(mode, persist=False)
        sp._tree_cfg = tree_cfg or WorldTreeConfig(style="silver", particle_density=70, depth_3d=65, anim_speed=100)
        # 演示：任务模式、数据看板已激活（花苞饱满发光），其余含苞
        sp._feature_enabled = lambda fid: int(fid) in (12, 28)  # type: ignore[method-assign]
        sp._hover_key = hover_key
        sp.resize(520, 600)
        sp.show()
        app.processEvents()
        sp.update()
        app.processEvents()
        img = wallpaper(520, 600, seed=2)
        p = QPainter(img)
        sp.render(p, QPoint(0, 0))
        p.end()
        img.save(str(OUT / filename))
        print(filename)
    finally:
        if sp is not None:
            sp.close()
        rt.close()


def render_style_dialog(filename: str) -> None:
    dlg = WorldTreeStyleDialog(None, WorldTreeConfig(style="gold", particle_density=70, depth_3d=65, anim_speed=100))
    try:
        dlg.show()
        app.processEvents()
        dlg.update()
        app.processEvents()
        img = wallpaper(500, 514, seed=5)
        p = QPainter(img)
        dlg.render(p, QPoint(0, 0))
        p.end()
        img.save(str(OUT / filename))
        print(filename)
    finally:
        dlg.close()


save_scene("140_监测面板_世界树_微光生态_激活与含苞.png",
           active_categories=("work", "data"), seed=0)
save_scene("141_世界树_微光生态_悬停能量线.png",
           hover_category="work", active_categories=("data",), seed=1)
# 点击「任务模式」后 0.35s：花苞绽放 + 涟漪 + 上飘光点
renderer._click_key = "work"
renderer._click_at = time.monotonic() - 0.35
save_scene("142_世界树_微光生态_点击绽放.png",
           active_category="work", active_categories=("data",), seed=2)
renderer._click_key = ""
renderer._click_at = -1e9
four_styles_sheet()
render_panel("144_监测面板_世界树微光生态_整窗.png", mode=MODE_WORLD_TREE, hover_key="wt_node:hrv")
render_panel("145_监测面板_世界树_毛玻璃主窗.png", mode=MODE_WORLD_TREE, hover_key="wt_style")
render_style_dialog("146_世界树样式_毛玻璃设置窗.png")
render_panel("147_监测面板_简洁模式_毛玻璃卡片.png", mode=MODE_SIMPLE)
print("previews done")