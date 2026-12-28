"""WorldTreeStyleDialog 纯容器底板 Token 专项回归（第四阶段 L2）。

覆盖：
  · 真实路径 / 类名 / 调用入口、begin_hud_dialog(scope="panel") 外壳与共享绘制依赖；
  · 四张树样式卡片外框接入 card / selected / hover（含选中强调色 accent 透传）；
  · 三条滑杆底板接入 muted，恢复默认按钮底板接入 card（普通 / hover，本窗口无 disabled）；
  · 四种树样式各自的 accent / 渐变 / 径向渐变样式球 / 小树剪影 / 勾选柔光圆点勾线 /
    样式名称与说明文字 / 滑杆渐变进度条 / 刻度点 / 滑杆圆形滑钮 / 标签与数值文字全部保护；
  · preview / commit / cancel_preview 与已打开窗口刷新、新窗口继承、windowOpacity 不变、
    无重复注册 / 无重复信号连接 / 无定时器；
  · 布局、尺寸、命中热区指纹、样式选择 / 滑杆拖动 / 恢复默认 / Esc / 关闭 / 标题栏拖动交互回归；
  · 配置读写、WorldTreeConfigStore 持久化格式与重新加载、恢复默认写盘；
  · 四种真实 Aux 主题（glass / dark / light / custom）× 20 状态 = 80 张渲染哈希与容器像素；
  · 未创建第二套主题管理器 / Token 系统，未修改冻结文件与全局 QSS。
  所有配置读写均在 pytest tmp_path 临时目录中进行，不触碰真实用户数据。
"""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import warnings
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.config.world_tree import (  # noqa: E402
    WORLD_TREE_STYLE_ORDER, WORLD_TREE_STYLES, WorldTreeConfig, WorldTreeConfigStore, style_spec,
)
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import (  # noqa: E402
    AuxThemeManager, current_tokens, is_aux_window, set_active_manager,
)
from heartwidget.ui.dialogs import world_tree_style_dialog as wtsd  # noqa: E402
from heartwidget.ui.dialogs.world_tree_style_dialog import WorldTreeStyleDialog  # noqa: E402
from heartwidget.ui.theme import ensure_fonts  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SW, SH = 500.0, 514.0

THEME_CONFIGS = {
    "glass": AuxAppearanceConfig().apply_style("glass"),
    "dark": AuxAppearanceConfig().apply_style("dark"),
    "light": AuxAppearanceConfig().apply_style("light"),
    "custom": AuxAppearanceConfig(
        style="custom", bg_color="#4A3B66", bg_opacity=90,
        border_color="#9E8CC7", border_opacity=55,
    ),
}

# 20 个权威采集状态：4 种选中 + 8 种悬停 + 3 组滑杆数值 + 3 个滑杆悬停/拖动 + 恢复默认悬停 + 关闭悬停
STATES = (
    ("silver_selected", dict(style="silver", particle_density=70, depth_3d=65, anim_speed=100), "", -1),
    ("ice_selected", dict(style="ice", particle_density=70, depth_3d=65, anim_speed=100), "", -1),
    ("gold_selected", dict(style="gold", particle_density=70, depth_3d=65, anim_speed=100), "", -1),
    ("crimson_selected", dict(style="crimson", particle_density=70, depth_3d=65, anim_speed=100), "", -1),
    ("hover_selected_silver", dict(style="silver", particle_density=70, depth_3d=65, anim_speed=100), "style:0", -1),
    ("hover_selected_ice", dict(style="ice", particle_density=70, depth_3d=65, anim_speed=100), "style:1", -1),
    ("hover_selected_gold", dict(style="gold", particle_density=70, depth_3d=65, anim_speed=100), "style:2", -1),
    ("hover_selected_crimson", dict(style="crimson", particle_density=70, depth_3d=65, anim_speed=100), "style:3", -1),
    ("hover_style0_silver", dict(style="crimson", particle_density=70, depth_3d=65, anim_speed=100), "style:0", -1),
    ("hover_style1_ice", dict(style="silver", particle_density=70, depth_3d=65, anim_speed=100), "style:1", -1),
    ("hover_style2_gold", dict(style="silver", particle_density=70, depth_3d=65, anim_speed=100), "style:2", -1),
    ("hover_style3_crimson", dict(style="silver", particle_density=70, depth_3d=65, anim_speed=100), "style:3", -1),
    ("sliders_low", dict(style="silver", particle_density=0, depth_3d=0, anim_speed=50), "", -1),
    ("sliders_high", dict(style="ice", particle_density=100, depth_3d=100, anim_speed=200), "", -1),
    ("sliders_mixed", dict(style="gold", particle_density=35, depth_3d=80, anim_speed=160), "", -1),
    ("hover_slider0", dict(style="silver", particle_density=70, depth_3d=65, anim_speed=100), "slider:0", -1),
    ("drag_slider1", dict(style="gold", particle_density=35, depth_3d=80, anim_speed=160), "slider:1", 1),
    ("hover_slider2", dict(style="crimson", particle_density=0, depth_3d=0, anim_speed=50), "slider:2", -1),
    ("hover_reset", dict(style="silver", particle_density=70, depth_3d=65, anim_speed=100), "reset", -1),
    ("hover_close", dict(style="silver", particle_density=70, depth_3d=65, anim_speed=100), "close", -1),
)

# 第四阶段 L2 改造后权威视觉基线：4 主题 × 20 状态 = 80 张（内存预乘缓冲 sha256）
AFTER_HASH = {
    "glass/silver_selected": "504570a18e9688efd5cbe92e10c3a9332f0f7e98e787ebeaa3a3a8317d22a520",
    "glass/ice_selected": "c00f81eb86db7c55f78214f2c469fde30ab41e02f9e9750763ef5a7150328609",
    "glass/gold_selected": "ff1c8abd6643f9653f59567a71e4a6b9d5bc2b7aa74746da4ec5e202fc476be8",
    "glass/crimson_selected": "add12afd97ed04bb4a67c77af94f22b50c0fee5b8c3cf309f5c9a65bc6930c44",
    "glass/hover_selected_silver": "504570a18e9688efd5cbe92e10c3a9332f0f7e98e787ebeaa3a3a8317d22a520",
    "glass/hover_selected_ice": "c00f81eb86db7c55f78214f2c469fde30ab41e02f9e9750763ef5a7150328609",
    "glass/hover_selected_gold": "ff1c8abd6643f9653f59567a71e4a6b9d5bc2b7aa74746da4ec5e202fc476be8",
    "glass/hover_selected_crimson": "add12afd97ed04bb4a67c77af94f22b50c0fee5b8c3cf309f5c9a65bc6930c44",
    "glass/hover_style0_silver": "6773fbde6a1053330078a09fbf7c147687be156b95cdf8948c0630b4d8bc1e97",
    "glass/hover_style1_ice": "f81c089eac591d665a8e7e40b55bf7c1a2e5e1608ea119f5a6b9c831d2f56b53",
    "glass/hover_style2_gold": "e38cf09ed31ad9103e28afa3e96fed71bf352d8a42ccb78d1c42131a38b7e352",
    "glass/hover_style3_crimson": "aebcf6ca28e1f42e2afdac988ac907a140dc215550b78380ceeba1d87562d06d",
    "glass/sliders_low": "dfd17229924b7541faf4c25b95c8784823ac3f571468b5271668ab611a01740e",
    "glass/sliders_high": "8a9acfbb736086507d1f151483cbd232531cb0b93e230501340fb964ab6acc2b",
    "glass/sliders_mixed": "9af5cef3b050e7dc4beac7909cdcacfed70d9cd941d9de9cacf079ad712ff45e",
    "glass/hover_slider0": "9af5f83adccf2ec94fdcbd96a25c52b6d165a173bdefcea554eb325ccda8cf38",
    "glass/drag_slider1": "73c302ceb1493c8558b535bc3938a11befda55b5045ffa557527d6e17248ed0e",
    "glass/hover_slider2": "4674b7d966472f985bf08eeaa228b9e3065e3c783213b865631e06ff1f0646a3",
    "glass/hover_reset": "056fed555f60a46d984b71f4ca11f25b54005fbcf653a1674d3e74d6162b386e",
    "glass/hover_close": "3c49a99def9c425ac23e1f2ad61b89a6fe0331498dbd6a84d87e098e470fa29b",
    "dark/silver_selected": "18629fff13ac5940abbe57bd8236c1f2a6a7cf7be447ede17b3ffaf029973730",
    "dark/ice_selected": "080e872f9e25e2797da5c1a71e246cbf845c6e39fd2c9bc7c700f18f2678f4c9",
    "dark/gold_selected": "0a3945dc7e9ebcf611dc96b5da8333d250612ab6a0680f053d7c1f1cd0c1f239",
    "dark/crimson_selected": "31704a943be12ce789d149b0085447750f318436c351768bac4f706019fa08be",
    "dark/hover_selected_silver": "18629fff13ac5940abbe57bd8236c1f2a6a7cf7be447ede17b3ffaf029973730",
    "dark/hover_selected_ice": "080e872f9e25e2797da5c1a71e246cbf845c6e39fd2c9bc7c700f18f2678f4c9",
    "dark/hover_selected_gold": "0a3945dc7e9ebcf611dc96b5da8333d250612ab6a0680f053d7c1f1cd0c1f239",
    "dark/hover_selected_crimson": "31704a943be12ce789d149b0085447750f318436c351768bac4f706019fa08be",
    "dark/hover_style0_silver": "73b0e6a708ef4c5fa9ab08cadf390db68ce5ad1211921a9ea03c2e2c405eff1a",
    "dark/hover_style1_ice": "713696e9e8713201d77055a9c629a7b394fe32fc1276c521ad9d7c1f0ed44271",
    "dark/hover_style2_gold": "1c1f7c5d7bef3975875467cba962e6ce836289528b79830845cf14ecef83a080",
    "dark/hover_style3_crimson": "a808725fcd39f15e11f8b190b16da806a0146a79cf6730d3157c913ec12e3d1d",
    "dark/sliders_low": "a82878307ebb030baed10afb9ad5bf9dade6aeb33eddccd92b766a590fc7e1ad",
    "dark/sliders_high": "994282350f26a3360438dd18b8899bfdf0853805a6c31b2bce6441b23f76024d",
    "dark/sliders_mixed": "aa7795d706e2961163c69e16acc53c5e9213e2bd5c0824d3a555e48a711fa673",
    "dark/hover_slider0": "25839fdf726a0bae288fa927826fd2daa7aaf384acce1f0b31b32a0fb21cda8d",
    "dark/drag_slider1": "d261192ae26dbdfef975ef720fb8f71417395fb31583b749ac203d3a10562cfb",
    "dark/hover_slider2": "4d3f0bc8585c9b625f5b8a1765840b073966995dedffd9e137b3ca8f40ae429a",
    "dark/hover_reset": "8030c414006d3a8154fd01bbadb06b51c7c16c9ba8c40f4e1d2c352b9f3dcc36",
    "dark/hover_close": "3184682bf99e3872e6c834c9b5b99cfcea5bdb007ac76f4433624fd6b23b1783",
    "light/silver_selected": "b456708a0cb087b7183eb8a8fdd2f3ec6c1fd23afc064902ce939467cfec9d35",
    "light/ice_selected": "22c2cb55fc82e0043441026081a6ea4491630cc205954b450c6c310a013eab22",
    "light/gold_selected": "2530ad32e115e0e9c97ef923400c3961b60592b0b1b66247c1ebc243221f85de",
    "light/crimson_selected": "5523f7e4b005ee25276e2c9a69eafe3c0d47e5aea36c5a2fc97806a27d8fae29",
    "light/hover_selected_silver": "b456708a0cb087b7183eb8a8fdd2f3ec6c1fd23afc064902ce939467cfec9d35",
    "light/hover_selected_ice": "22c2cb55fc82e0043441026081a6ea4491630cc205954b450c6c310a013eab22",
    "light/hover_selected_gold": "2530ad32e115e0e9c97ef923400c3961b60592b0b1b66247c1ebc243221f85de",
    "light/hover_selected_crimson": "5523f7e4b005ee25276e2c9a69eafe3c0d47e5aea36c5a2fc97806a27d8fae29",
    "light/hover_style0_silver": "6b81acf1b23118a8205c531499a096e48239a9bef3602e02001be73b09c5e205",
    "light/hover_style1_ice": "285745bea39e12d124a9cb70e9b58e929a6e9f823814d3e15c4dfb1d68147c1f",
    "light/hover_style2_gold": "b8740fcdffbab0149d694930d6ce8f531f87cfd3f863704d08641ddf7e2649a4",
    "light/hover_style3_crimson": "73f7ea398e544544d0e8eaf01ee1b648cdb8329f8604b6926dea0c88bbefed1f",
    "light/sliders_low": "801de84290d6c84db8335ac63a17867db68dc629b2149cfa95cc2ee3e5c2a15a",
    "light/sliders_high": "dd3ac192c381b59398899251098ec25711f08e5896fc9dd207b515cfd4c5df19",
    "light/sliders_mixed": "be6b910720d2601afeee510c67f6e3fe4e4997638005c6e367cf15609a16419c",
    "light/hover_slider0": "339b9742c85b9e82d28bb8a8954e1743e8a99008ece2c1a5f5556462428000b7",
    "light/drag_slider1": "d9b5dbcf932572778612e0c6a1c46f3d030f984de5471c77f9bc7a429a207350",
    "light/hover_slider2": "248d35a93c3d93708a8464fdc4dab2e9452da4d50b7f4b5aa9ed840dcda87edc",
    "light/hover_reset": "5c0df56c4704dfcddf2089ccb61d690863be4902f330e904d3c0051c1057a8c8",
    "light/hover_close": "f2cd6fe99fd1d90531938acc226c21c677c8670f4c5be0caa7319c470999cc4b",
    "custom/silver_selected": "874faac4166f07e1054d12bde13a4b2ad8fd04367c4db9e1c2a5322198a2acaa",
    "custom/ice_selected": "d00d6f8d67b6a43d540aeba5d30808335a390725a199b1bcb681d1fb5ff30638",
    "custom/gold_selected": "420c4543ca11586966da8c2a354d8314579a83567e44b6bdf4970af43223aeca",
    "custom/crimson_selected": "5e4e7877d652ce18189859b2da97b5404ab60d82d785a44cf5292547f1e7c507",
    "custom/hover_selected_silver": "874faac4166f07e1054d12bde13a4b2ad8fd04367c4db9e1c2a5322198a2acaa",
    "custom/hover_selected_ice": "d00d6f8d67b6a43d540aeba5d30808335a390725a199b1bcb681d1fb5ff30638",
    "custom/hover_selected_gold": "420c4543ca11586966da8c2a354d8314579a83567e44b6bdf4970af43223aeca",
    "custom/hover_selected_crimson": "5e4e7877d652ce18189859b2da97b5404ab60d82d785a44cf5292547f1e7c507",
    "custom/hover_style0_silver": "cacee44f1cc6a89be1a7eba87fee96e3d78bf7091105eea6479ced057360c894",
    "custom/hover_style1_ice": "b02cb8998e20822fa74a4a395c28c85e4cb526fcf69cea5427c77aa6109db605",
    "custom/hover_style2_gold": "321dbacab652bb6910237c039829f18b975d38064fba38229d53c4666611d8d5",
    "custom/hover_style3_crimson": "b6177b7b9c2f693251e08f5e65ce3dcf8c0c1557b34830c9773d29f66bee3549",
    "custom/sliders_low": "e695978c82ca699eccd6f53517b80bca172421ee677f24cb25ae98e29d15f16d",
    "custom/sliders_high": "647ad8f86a379416e1e3d1fd8047878d106493fd8c631cc7197f81e4f822e074",
    "custom/sliders_mixed": "0e71e6a9372a55ef736bd1bd396b66d88bd0df391bf4ac981f536bd0e9525935",
    "custom/hover_slider0": "ad3c771a4646b115c4a5fdf9c955473af72e1791192570bb1f04d7709687bb38",
    "custom/drag_slider1": "4c1032021a8cbd20828d01e1e7eba6a7a8e4783e1bd8d2462b020a9823140700",
    "custom/hover_slider2": "4a2ea03bdae168067d95e9842c0d839b200cfe86d88a043c2b5dab98d58a3db9",
    "custom/hover_reset": "3bae21c88ee0d46453b9bd8a126011663efce4d66e1e6ddfcff78e033631e13e",
    "custom/hover_close": "b0333ea949b5503619c81821c462cb1a97e8bdc44b543977f89c58ee6e246172",
}

# 四主题容器 / 功能像素采样（silver_selected；均为像素坐标，tol=1）：
# 选中卡 (36,132) / 普通卡 (266,132) / 恢复默认底板 (70,476) / 未填充滑轨 (400,326) /
# 滑杆渐变进度条 (150,326) / 样式球中心 (60,132)
PIX_THEME = {
    "glass": {"selected_card_left": (48, 71, 89, 233), "normal_card_left": (34, 44, 59, 232),
              "reset_bg": (26, 35, 51, 232), "track_right": (30, 39, 54, 231),
              "slider_fill": (161, 188, 208, 249), "ball_center": (187, 235, 253, 255)},
    "dark": {"selected_card_left": (37, 53, 67, 213), "normal_card_left": (23, 30, 42, 212),
             "reset_bg": (17, 23, 32, 212), "track_right": (18, 24, 36, 211),
             "slider_fill": (161, 188, 208, 244), "ball_center": (187, 235, 253, 255)},
    "light": {"selected_card_left": (108, 124, 139, 240), "normal_card_left": (97, 106, 118, 239),
              "reset_bg": (84, 95, 111, 239), "track_right": (93, 102, 117, 239),
              "slider_fill": (175, 202, 222, 251), "ball_center": (187, 235, 253, 255)},
    "custom": {"selected_card_left": (85, 80, 123, 232), "normal_card_left": (74, 59, 103, 232),
               "reset_bg": (60, 49, 91, 232), "track_right": (67, 55, 97, 231),
               "slider_fill": (169, 193, 218, 249), "ball_center": (187, 235, 253, 255)},
}

# 四种样式径向渐变样式球（四张卡各自固定配色，与主题无关；玻璃主题采样）
BALL_PIX = {
    "card0": {"a": (51, 100, 119, 255), "b": (95, 187, 218, 255), "center": (187, 235, 253, 255)},
    "card1": {"a": (25, 79, 120, 255), "b": (48, 147, 218, 255), "center": (150, 214, 254, 255)},
    "card2": {"a": (115, 74, 33, 255), "b": (217, 139, 61, 255), "center": (253, 211, 160, 255)},
    "card3": {"a": (59, 8, 19, 255), "b": (109, 15, 34, 255), "center": (195, 124, 136, 255)},
}

# 选中卡的强调色容器像素 + 勾选柔光 / 圆点 / 勾线 + 卡底（glass）
STYLE_SELECTED_PIX = {
    "silver": {"card_bg_left": (48, 71, 89, 233), "check_center": (11, 18, 34, 255),
               "check_dot": (142, 219, 241, 253), "check_glow": (58, 75, 95, 234),
               "card_bg_br": (47, 59, 78, 232)},
    "ice": {"card_bg_left": (42, 65, 84, 232), "check_center": (10, 18, 34, 255),
            "check_dot": (89, 209, 241, 253), "check_glow": (50, 72, 94, 234),
            "card_bg_br": (45, 58, 77, 232)},
    "gold": {"card_bg_left": (55, 58, 64, 232), "check_center": (13, 18, 31, 255),
             "check_dot": (239, 195, 108, 253), "check_glow": (69, 68, 70, 234),
             "card_bg_br": (51, 54, 65, 232)},
    "crimson": {"card_bg_left": (55, 46, 62, 232), "check_center": (13, 15, 31, 255),
                "check_dot": (239, 76, 94, 253), "check_glow": (69, 51, 69, 234),
                "card_bg_br": (51, 47, 64, 232)},
}

# 三条滑杆不同数值的进度条渐变 / 刻度 / 滑钮采样（headless 内存渲染，tol=1）
SLIDER_PIX = {
    "sliders_low": {
        "s0_fill@138,326": (228, 243, 251, 254), "s0_knob_center@136,326": (70, 82, 99, 255),
        "s0_knob_ring@130,326": (125, 173, 191, 247), "s0_track_right@402,326": (30, 39, 54, 231),
        "s1_knob_center@136,368": (70, 82, 99, 255), "s1_fill@138,368": (228, 243, 251, 254),
        "s2_knob_center@136,410": (70, 82, 99, 255), "s2_fill@138,410": (228, 243, 251, 254),
    },
    "sliders_high": {
        "s0_fill@273,326": (124, 198, 224, 251), "s0_knob_center@410,326": (67, 79, 96, 254),
        "s0_knob_ring@404,326": (111, 222, 251, 254), "s0_track_right@402,326": (90, 211, 242, 253),
        "s1_knob_center@410,368": (67, 79, 96, 254), "s1_knob_ring@404,368": (111, 222, 251, 254),
        "s2_knob_center@410,410": (67, 79, 96, 254), "s2_knob_ring@404,410": (111, 222, 251, 254),
    },
    "sliders_mixed": {
        "s0_fill@183,326": (175, 188, 188, 249), "s0_knob_center@231,326": (70, 82, 98, 255),
        "s0_knob_ring@226,326": (234, 209, 151, 254), "s0_track_right@402,326": (30, 39, 54, 231),
        "s1_fill@245,368": (194, 190, 166, 250), "s1_knob_center@355,368": (68, 79, 96, 254),
        "s1_knob_ring@349,368": (238, 203, 130, 253),
        "s2_fill@236,410": (191, 189, 169, 250), "s2_knob_center@336,410": (71, 82, 97, 255),
        "s2_knob_ring@331,410": (241, 208, 143, 254),
    },
}

HIT_SAMPLES = {
    "title_area": "drag", "drag_area": "drag", "close_center": "close",
    "card0_center": "style:0", "card1_center": "style:1", "card2_center": "style:2",
    "card3_center": "style:3", "card_gap": None, "section_gap": None,
    "slider0_center": "slider:0", "slider1_center": "slider:1", "slider2_center": "slider:2",
    "slider0_left": "slider:0", "slider0_right": "slider:0", "label0": None, "value0": None,
    "reset_center": "reset", "footer_text": None, "corner": None,
}
HIT_SAMPLE_POINTS = (
    ("title_area", 100.0, 26.0), ("drag_area", 250.0, 40.0), ("close_center", 468.0, 30.0),
    ("card0_center", 135.0, 132.0), ("card1_center", 365.0, 132.0),
    ("card2_center", 135.0, 226.0), ("card3_center", 365.0, 226.0),
    ("card_gap", 250.0, 130.0), ("section_gap", 250.0, 280.0),
    ("slider0_center", 273.0, 326.0), ("slider1_center", 273.0, 368.0),
    ("slider2_center", 273.0, 410.0), ("slider0_left", 137.0, 322.0),
    ("slider0_right", 409.0, 330.0), ("label0", 60.0, 326.0),
    ("value0", 440.0, 326.0), ("reset_center", 82.0, 484.0),
    ("footer_text", 250.0, 484.0), ("corner", 496.0, 510.0),
)
HIT_SHA = "7393e45ac9cda653d439ebb2c398abc5b44805344b1828168d332219b15bf647"

TARGET_SHA256 = {
    "heartwidget/ui/dialogs/world_tree_style_dialog.py": "e96f1a7a9ed6a67ffb7db314f562c7cf696582aa5e6e47bbe0a45f17fada7e54",
}

FROZEN_SHA256 = {
    "heartwidget/config/global_presets.py": "49ff9bf28821b1100203c971bb8e9e928ef1daba5db4f2cd743897e80f503302",
    "heartwidget/config/settings.py": "381dea3841414f3cfc3e9cdef60927a23b692519d5d11afc6f9f7d86f1d94da2",
    "heartwidget/config/world_tree.py": "7ac52bb1d994087fb37110a1405a9c2901385c34902fe38d0176ed6f76cc1612",
    "heartwidget/ui/aux_theme.py": "044ffc33f602736e8a96c7f2d27c0bfd5e6c7208216f013c409a318ad2e2c736",
    "heartwidget/ui/desktop_dance_stage.py": "eb0dd9aaefb15a29dba2f5ba5e032e5fb4b4c8adbe64ec260ee891e1f04537fc",
    "heartwidget/ui/dialogs/activity_detect_dialog.py": "1f574526a5e3f21db6e1e46bad3477313f18ed5adeb35740cdb0ad529023bfeb",
    "heartwidget/ui/dialogs/base.py": "e69926594542b9d95f55519dea95253402980e2f4af977283d63216dea367abb",
    "heartwidget/ui/dialogs/base_pattern_dialog.py": "010d5fec58f11fe11ff7c77e21bcb5838d00af76b6ce99b4b8300a343828ca04",
    "heartwidget/ui/dialogs/breathing_relax_dialog.py": "7f5c524be6a757a9ea47e3fd1495faa449a45f3cd1aa815ac980f9df0c63dc86",
    "heartwidget/ui/dialogs/close_dialog.py": "f1ee3d4317b1b86bc07535b364f17ff76673b5a2474c608e8154b69679bda541",
    "heartwidget/ui/dialogs/color_picker.py": "0cd676f5a7b68f2d5dfda6a4cc3a974300e0c14cc4bf6e4bb08e236d5f6978d2",
    "heartwidget/ui/dialogs/counter_attack_dialog.py": "b6609dfb4fc97fa208606c6efe3d6ee6e813bf35e0de9a0b81d7d53456ebf95d",
    "heartwidget/ui/dialogs/cyber_frame.py": "219ee5845164f9b69bdbc793a17130f0bc123d2647cf1099481e849b4858ad61",
    "heartwidget/ui/dialogs/feature_aux.py": "a5bcf83c3685e260c7e1377dff4f73b170fc5b4bc819df2edc6099c3b7f90504",
    "heartwidget/ui/dialogs/feature_bundle_dialog.py": "a3f483535093da2b1eef24567737d5caa97399311e8bf6e8140e9f4cb3f2463d",
    "heartwidget/ui/dialogs/feature_info_dialog.py": "819518da60079776af1a719eb288839bf37998f655f5d10ba0a90ed16de0edd3",
    "heartwidget/ui/dialogs/feature_settings_dialog.py": "7c043f1be74817bc3dbd02228af41624785464cad795d2906bcdb6d31330b9cd",
    "heartwidget/ui/dialogs/feature_showcase_dialog.py": "d7611ad7f7d511aefd0db5504bd5f61fdb2c6521c2b71443343b11d7a75134e3",
    "heartwidget/ui/dialogs/global_presets_dialog.py": "3b655ba92edb28a0f7166a55042a972d12277a5a8c2ca7f999e894024872b2db",
    "heartwidget/ui/dialogs/holo_paint.py": "d40a8bd7fd4b67489dc68045268fd6d7fd99187644c935d6d065760b2aad49b7",
    "heartwidget/ui/dialogs/horror_mode_dialog.py": "3567bdf8cf37b28a9eba6b335f17fcbb9ae68366df841c44e9c91e6f68ef094a",
    "heartwidget/ui/dialogs/hrv_info_dialog.py": "8658b0c5b4f3ba32f35820dfa75d762f9224eea77deff33a7330fa037d57030e",
    "heartwidget/ui/dialogs/hud_paint.py": "a72a71cd73c9d04d4112f78afe8836e15b486ccd160372fbfe12985254dbea01",
    "heartwidget/ui/dialogs/hud_shell.py": "6805e2ddc1f23bdf5e813a77bac428a84be79fa3d349bb26afae4b217e19c9f9",
    "heartwidget/ui/dialogs/human_test_dialog.py": "0eb52ad8ac18955fadd722c3a052b4037d090e86a7d963c0380931c153a7d38f",
    "heartwidget/ui/dialogs/jiao_zhu_dialog.py": "38286c1993189a8cea89ccc9a5b6f427d8fa2648ca880fff5a516e2c14b8a0c5",
    "heartwidget/ui/dialogs/license_dialog.py": "b4c8c44357a2ed373efa7a8a75838526169f94cf7995d42d5c1a62ebeb3fc30f",
    "heartwidget/ui/dialogs/mode_center_dialog.py": "1eea4fbdd688fc5dfdafc0f4916d925c0ce819c1a10aec71a4a9ae84b3bed726",
    "heartwidget/ui/dialogs/module_settings_dialog.py": "647ae090626af7be50968fb1a0a712a3a0f04190d2a14c1c5696dd3d75013cb1",
    "heartwidget/ui/dialogs/music_logic_dialog.py": "92dd30b4a4ee52ca1758db9c8acd94103262c5cdbc2b60803241dfd7663ef0fd",
    "heartwidget/ui/dialogs/placement.py": "b9ecb8b501f4cf09775919d5aca8c3da7b6025dc2f18368322dbc6792403bd8a",
    "heartwidget/ui/dialogs/presets_dialog.py": "809f820fc3c190dc14432f334f56133f71b8f1c883b97238825d7c43d5d14cf4",
    "heartwidget/ui/dialogs/sedentary_dialog.py": "8366dd556c9b38341e3e353fe6a8dc303d079ca8afc451bb0c7efd0f775a056e",
    "heartwidget/ui/dialogs/settings_dialog.py": "761aade2af0ae819cea7deb087063123f9f94e10766ec46a31c3f52ed4fbc780",
    "heartwidget/ui/dialogs/soul_sync_dialog.py": "bb11b440ea596c70f88ab5afa5d7d61682bd32a084bc776a6879e978b2407a4f",
    "heartwidget/ui/dialogs/soundwave_dialog.py": "fecb8d5eeee7661f8b6b1e7f74bc72e37f51bcb0f52ab04cb526fb3fb46e4adb",
    "heartwidget/ui/dialogs/world_tree_core_dialog.py": "931b168b37459589cbc34a8d84a3e822597b29b60828ef9ff7d1c444e377d4f9",
    "heartwidget/ui/glb_preview.py": "9dd7e3b2c41e1f99a57c9e8e6954f745df5bfd049be64f98f0bc93f9bb4e1ec5",
    "heartwidget/ui/main_window.py": "1779060283d6452150209b7d85a9420ed2b6346a0ae232b7bc90f31b49dceac2",
    "heartwidget/ui/painters/acrylic.py": "df91784e1b9f8bc8b35b24048e8c26432e89828fde5b8c5a651aa82e940cf93e",
    "heartwidget/ui/painters/background.py": "61a3d7839df408babe10eb595637182f158e52c3344acea2fe14259adfde29ab",
    "heartwidget/ui/painters/base_pattern.py": "6f17aef32b2e64b8084e6001615174f47f0610814c6f2f24b5d181f8ec30d298",
    "heartwidget/ui/painters/header.py": "243622a965d2786f677f7aae58f1769fb4ce467df57eb85f75b1ae7aa55fa2fd",
    "heartwidget/ui/painters/primitives.py": "55199a1ff90e3d355a7386eea2fb0951cc08664ab7f5c1a2694b611c02b5fb67",
    "heartwidget/ui/painters/soundwave.py": "c4b0de832a1337fb23b0dd28576540de19ab5d9e504a199718d1867aee69ecf4",
    "heartwidget/ui/spark_window.py": "fd1488321953d3e19602f285f313c65ca319fa51751278f647f4991bb97ea71a",
    "heartwidget/ui/styles.py": "5a2f215d8277652160be149f14704fb2464c0132ad7b4204b692b01da7b2393f",
    "heartwidget/ui/theme.py": "b76c7602c6a5955dd2e7d7e1b042bf8580e1ce799fdabc2e7e3db698267cdac0",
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


# ----------------------------------------------------------------------
# 辅助
# ----------------------------------------------------------------------
def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rr(r: QRectF) -> list[float]:
    return [round(float(r.x()), 3), round(float(r.y()), 3),
            round(float(r.width()), 3), round(float(r.height()), 3)]


def _make(cfg_kwargs: dict | None = None, hot: str = "", drag_slider: int = -1, *, on_changed=None):
    cfg = WorldTreeConfig(**(cfg_kwargs or {}))
    dlg = WorldTreeStyleDialog(None, cfg, on_changed=on_changed)
    dlg._hot_key = hot
    dlg._drag_slider = drag_slider
    dlg.update()
    return dlg


def _render(dlg: WorldTreeStyleDialog) -> QImage:
    img = QImage(int(SW), int(SH), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    dlg.render(p, QPoint(0, 0))
    p.end()
    return img


def _digest(img: QImage) -> str:
    return hashlib.sha256(img.constBits().tobytes()).hexdigest()


def _px(img: QImage, x: int, y: int) -> tuple[int, int, int, int]:
    return tuple(img.pixelColor(x, y).getRgb())


def _px_eq(img: QImage, x: int, y: int, want: tuple[int, int, int, int], tag: str = "", tol: int = 1) -> None:
    got = _px(img, x, y)
    assert all(abs(int(a) - int(b)) <= tol for a, b in zip(got, want)), f"{tag} ({x},{y}): {got} != {want}"


def _stop(dlg) -> None:
    try:
        dlg.close()
    except Exception:
        pass


_ORIG_PANEL = {}


def _spy_panels(monkeypatch) -> list[dict]:
    orig = _ORIG_PANEL.setdefault(id(wtsd), wtsd.draw_aux_panel)
    calls: list[dict] = []

    def spy(p, rect, **kw):
        accent = kw.get("accent")
        calls.append({
            "role": str(kw.get("role", "card")),
            "rect": _rr(QRectF(rect)),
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

    monkeypatch.setattr(wtsd, "draw_aux_panel", spy)
    return calls


def _trace_texts(dlg: WorldTreeStyleDialog) -> list[dict]:
    img = QImage(int(SW), int(SH), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    records: list[dict] = []
    orig = wtsd.draw_text

    def spy(p, rect, text, px_size, color, **kw):
        records.append({
            "text": str(text), "rect": _rr(QRectF(rect)), "px": px_size,
            "color": list(color.getRgb()) if isinstance(color, QColor) else None,
            "bold": bool(kw.get("bold", False)),
        })
        return orig(p, rect, text, px_size, color, **kw)

    wtsd.draw_text = spy
    try:
        dlg.render(painter, QPoint(0, 0))
    finally:
        wtsd.draw_text = orig
        painter.end()
    return records


def _send_mouse_move(widget, pos: QPoint) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        ev = QMouseEvent(QEvent.MouseMove, QPointF(pos), Qt.NoButton, Qt.NoButton, Qt.NoModifier)
    QApplication.sendEvent(widget, ev)


def _hit_key(dlg: WorldTreeStyleDialog, pos: QPointF) -> str | None:
    k = dlg._hit_at(pos)
    if k:
        return k
    if dlg._is_draggable(pos):
        return "drag"
    return None


def _hit_sha(dlg: WorldTreeStyleDialog, step: int = 4) -> str:
    labels: dict[str, int] = {}
    digest = hashlib.sha256()
    for y in range(0, int(SH), step):
        for x in range(0, int(SW), step):
            key = _hit_key(dlg, QPointF(float(x), float(y)))
            if key:
                labels[key] = labels.get(key, 0) + 1
                digest.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        digest.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return digest.hexdigest()


def _expected_panels(cfg_style: str, hot: str = "") -> list[dict]:
    exp: list[dict] = []
    for i, key in enumerate(WORLD_TREE_STYLE_ORDER):
        spec = style_spec(key)
        selected = cfg_style == key
        exp.append({
            "kind": f"card{i}", "role": "card", "rect": _rr(wtsd.style_card_rect(i)),
            "radius": 13.0, "selected": selected, "hover": hot == f"style:{i}",
            "disabled": False, "accent": [int(c) for c in spec.accent] + [255] if selected else None,
            "border": True, "glow": False,
        })
    for i in range(3):
        r = wtsd.slider_rect(i)
        cy = r.center().y()
        exp.append({
            "kind": f"track{i}", "role": "muted",
            "rect": _rr(QRectF(r.left(), cy - 2.2, r.width(), 4.4)),
            "radius": 2.2, "selected": False, "hover": False, "disabled": False,
            "accent": None, "border": True, "glow": False,
        })
    exp.append({
        "kind": "reset", "role": "card", "rect": _rr(wtsd.reset_rect()),
        "radius": 16.0, "selected": False, "hover": hot == "reset", "disabled": False,
        "accent": None, "border": True, "glow": False,
    })
    return exp


def _assert_panels(panels: list[dict], expected: list[dict]) -> None:
    assert len(panels) == len(expected), (len(panels), len(expected))
    for got, exp in zip(panels, expected):
        kind = exp["kind"]
        assert got["role"] == exp["role"], kind
        assert got["rect"] == exp["rect"], kind
        assert got["radius"] == exp["radius"], kind
        assert got["selected"] is exp["selected"], kind
        assert got["hover"] is exp["hover"], kind
        assert got["disabled"] is exp["disabled"], kind
        assert got["accent"] == exp["accent"], kind
        assert got["border"] is exp["border"] and got["glow"] is exp["glow"], kind
        assert got["tokens"] is current_tokens(), kind


# ----------------------------------------------------------------------
# 1. 真实路径 / 类名 / 调用入口
# ----------------------------------------------------------------------
def test_real_path_class_and_call_sites(qapp):
    assert Path(wtsd.__file__).resolve() == ROOT / "heartwidget/ui/dialogs/world_tree_style_dialog.py"
    assert WorldTreeStyleDialog.__name__ == "WorldTreeStyleDialog"
    assert issubclass(WorldTreeStyleDialog, QDialog)
    assert wtsd.WorldTreeStyleDialog is WorldTreeStyleDialog
    assert WorldTreeStyleDialog.__module__ == "heartwidget.ui.dialogs.world_tree_style_dialog"

    spark_src = (ROOT / "heartwidget/ui/spark_window.py").read_text(encoding="utf-8")
    assert "from .dialogs.world_tree_style_dialog import WorldTreeStyleDialog" in spark_src
    assert "dlg = WorldTreeStyleDialog(self, self._tree_cfg, on_changed=self._on_tree_config_changed)" in spark_src

    src = Path(wtsd.__file__).read_text(encoding="utf-8")
    assert "from .hud_shell import begin_hud_dialog, end_hud_dialog" in src
    assert 'begin_hud_dialog(p, self, SW, SH, scope="panel")' in src
    assert 'end_hud_dialog(p, cfg, synced, SW, SH, scope="panel", dpr=self.devicePixelRatioF())' in src
    assert 'scope="settings"' not in src
    assert "def _paint_style_cards(self, p: QPainter)" in src
    assert "def _paint_sliders(self, p: QPainter)" in src
    assert "def _paint_glass_button(self, p: QPainter, rect: QRectF, text: str, *, primary: bool, hot: bool)" in src
    assert "self._paint_footer(p, _RESET_RECT, \"恢复默认\", primary=False, hot=self._hot_key == \"reset\")" not in src
    assert 'self._paint_glass_button(p, _RESET_RECT, "恢复默认", primary=False, hot=self._hot_key == "reset")' in src


# ----------------------------------------------------------------------
# 2. 架构：现有 Token 体系 / 无第二套主题管理器 / 冻结文件未改
# ----------------------------------------------------------------------
def test_single_theme_and_token_architecture_and_frozen_files():
    src = inspect.getsource(wtsd)
    assert "from ..aux_theme import current_tokens, draw_aux_panel" in src
    assert wtsd.current_tokens is aux_theme.current_tokens
    assert wtsd.draw_aux_panel is aux_theme.draw_aux_panel
    assert "AuxThemeManager(" not in src
    assert "build_aux_tokens" not in src
    assert "class AuxVisualTokens" not in src
    assert "class AuxThemeManager" not in src
    assert "setStyleSheet" not in src
    assert "DIALOG_QSS" not in src
    assert ".connect(" not in src
    assert "QTimer" not in src and "startTimer" not in src and "singleShot" not in src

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
# 3. 四张样式卡片 card / selected / hover Token 接入
# ----------------------------------------------------------------------
def test_style_cards_card_selected_hover_tokens(qapp, isolated_manager, monkeypatch):
    for style in WORLD_TREE_STYLE_ORDER:
        panels = _spy_panels(monkeypatch)
        dlg = _make(dict(style=style), hot="")
        try:
            img = _render(dlg)
        finally:
            _stop(dlg)
        assert img.width() == 500 and img.height() == 514
        assert len(panels) == 8
        _assert_panels(panels, _expected_panels(style, ""))
        card_calls = panels[:4]
        assert [c["role"] for c in card_calls] == ["card"] * 4
        assert [c["selected"] for c in card_calls] == [key == style for key in WORLD_TREE_STYLE_ORDER]
        assert [c["hover"] for c in card_calls] == [False] * 4
        sel_idx = WORLD_TREE_STYLE_ORDER.index(style)
        spec = style_spec(style)
        assert card_calls[sel_idx]["accent"] == [int(c) for c in spec.accent] + [255]
        assert all(c["accent"] is None for i, c in enumerate(card_calls) if i != sel_idx)

    # 悬停未选中卡：仅被悬停卡片 hover=True，选中卡不受影响
    for hot_idx, style in ((0, "crimson"), (1, "silver"), (2, "silver"), (3, "silver")):
        panels = _spy_panels(monkeypatch)
        dlg = _make(dict(style=style), hot=f"style:{hot_idx}")
        try:
            img_hover = _render(dlg)
        finally:
            _stop(dlg)
        _assert_panels(panels, _expected_panels(style, f"style:{hot_idx}"))
        assert [c["hover"] for c in panels[:4]] == [i == hot_idx for i in range(4)]
        # 悬停卡与普通态像素确实不同
        r = wtsd.style_card_rect(hot_idx)
        x, y = int(r.x() + 10), int(r.y() + 42)
        dlg_n = _make(dict(style=style), hot="")
        try:
            img_norm = _render(dlg_n)
        finally:
            _stop(dlg_n)
        assert _px(img_hover, x, y) != _px(img_norm, x, y), hot_idx
        # 未悬停的其它普通卡与普通态一致
        for i in range(4):
            if i == hot_idx or WORLD_TREE_STYLE_ORDER[i] == style:
                continue
            ri = wtsd.style_card_rect(i)
            assert _px(img_hover, int(ri.x() + 10), int(ri.y() + 42)) == \
                _px(img_norm, int(ri.x() + 10), int(ri.y() + 42)), (hot_idx, i)

    # 选中卡悬停：selected 与 hover 同时传入（保留原有状态语义；glass 下与单纯选中态逐字节一致）
    panels = _spy_panels(monkeypatch)
    dlg = _make(dict(style="ice"), hot="style:1")
    try:
        img = _render(dlg)
    finally:
        _stop(dlg)
    _assert_panels(panels, _expected_panels("ice", "style:1"))
    c1 = panels[1]
    assert c1["selected"] is True and c1["hover"] is True
    assert _digest(img) == AFTER_HASH["glass/hover_selected_ice"]


# ----------------------------------------------------------------------
# 4. 三条滑杆 muted 底板 + 三个滑杆悬停/拖动状态
# ----------------------------------------------------------------------
def test_three_sliders_muted_base_tokens(qapp, isolated_manager, monkeypatch):
    for state_name, cfg_kw, hot, drag in (
        ("sliders_low", dict(style="silver", particle_density=0, depth_3d=0, anim_speed=50), "", -1),
        ("sliders_high", dict(style="ice", particle_density=100, depth_3d=100, anim_speed=200), "", -1),
        ("sliders_mixed", dict(style="gold", particle_density=35, depth_3d=80, anim_speed=160), "", -1),
        ("hover_slider0", dict(style="silver"), "slider:0", -1),
        ("drag_slider1", dict(style="gold", particle_density=35, depth_3d=80, anim_speed=160), "slider:1", 1),
        ("hover_slider2", dict(style="crimson", particle_density=0, depth_3d=0, anim_speed=50), "slider:2", -1),
    ):
        panels = _spy_panels(monkeypatch)
        dlg = _make(cfg_kw, hot=hot, drag_slider=drag)
        try:
            _ = _render(dlg)
        finally:
            _stop(dlg)
        _assert_panels(panels, _expected_panels(dlg_cfg_style(cfg_kw), hot))
        muted = [p for p in panels if p["role"] == "muted"]
        assert len(muted) == 3, state_name
        assert [m["rect"] for m in muted] == [
            [136.0, 323.8, 274.0, 4.4],
            [136.0, 365.8, 274.0, 4.4],
            [136.0, 407.8, 274.0, 4.4],
        ]
        assert all(m["radius"] == 2.2 and m["selected"] is False and m["hover"] is False
                   and m["disabled"] is False and m["accent"] is None for m in muted)
        # 滑轨底板不因滑杆悬停/拖动而改变 Token 调用参数（滑杆悬停仅改变滑钮柔光与数值/滑钮）
        assert all(m == muted[0] | {"rect": m["rect"]} for m in muted)


def dlg_cfg_style(cfg_kw: dict) -> str:
    return str(cfg_kw.get("style", "silver"))


# ----------------------------------------------------------------------
# 5. 恢复默认按钮 card 底板（普通 / hover；本窗口无 disabled）
# ----------------------------------------------------------------------
def test_reset_button_card_token_normal_and_hover(qapp, isolated_manager, monkeypatch):
    panels = _spy_panels(monkeypatch)
    dlg = _make(dict(style="silver"), hot="")
    try:
        img_norm = _render(dlg)
    finally:
        _stop(dlg)
    reset = panels[-1]
    assert reset["role"] == "card"
    assert reset["rect"] == [26.0, 468.0, 112.0, 32.0]
    assert reset["radius"] == 16.0
    assert reset["selected"] is False and reset["hover"] is False and reset["disabled"] is False
    assert reset["accent"] is None and reset["border"] is True and reset["glow"] is False
    assert reset["tokens"] is current_tokens()

    panels_h = _spy_panels(monkeypatch)
    dlg_h = _make(dict(style="silver"), hot="reset")
    try:
        img_hover = _render(dlg_h)
    finally:
        _stop(dlg_h)
    _assert_panels(panels_h, _expected_panels("silver", "reset"))
    reset_h = panels_h[-1]
    assert reset_h["hover"] is True and reset_h["selected"] is False and reset_h["disabled"] is False
    # 悬停只改变 reset 按钮底板 hover Token，不改变卡片/滑轨调用
    assert panels_h[:-1] == panels[:-1]
    _px_eq(img_norm, 70, 476, (26, 35, 51, 232), "reset normal")
    _px_eq(img_hover, 70, 476, (38, 46, 61, 233), "reset hover")
    assert _px(img_hover, 70, 476) != _px(img_norm, 70, 476)

    # 本窗口没有禁用态：源码与实现均无 disabled 分支；primary 分支保留但未用于恢复默认
    src = Path(wtsd.__file__).read_text(encoding="utf-8")
    assert "disabled=" not in src and "setEnabled(False)" not in src
    assert "if primary:" in src
    assert "rg.setColorAt(0.0, rgb(accent[0], accent[1], accent[2], 34 if hot else 20))" in src
    assert "rg.setColorAt(1.0, rgb(accent[0], accent[1], accent[2], 0))" in src
    assert "p.drawEllipse(rect.center(), rect.width() * 0.78, rect.height() * 1.1)" in src
    assert "hl.setColorAt(0.5, QColor(255, 255, 255, 44))" in src
    # 恢复默认按钮文字保持原样
    texts = _trace_texts(_make(dict(style="silver")))
    reset_texts = [t for t in texts if t["text"] == "恢复默认"]
    assert len(reset_texts) == 1
    assert reset_texts[0]["rect"] == [26.0, 468.0, 112.0, 32.0]
    assert reset_texts[0]["color"] == [212, 228, 248, 216]
    assert reset_texts[0]["px"] == 10.2 and reset_texts[0]["bold"] is False


# ----------------------------------------------------------------------
# 6. 四种树样式功能视觉保护：accent / 渐变 / 样式球 / 小树剪影 / 勾选柔光
# ----------------------------------------------------------------------
def test_four_style_accents_gradients_balls_silhouette_and_check_preserved(qapp, isolated_manager):
    # 四种样式的独立规范色（数据层未变）
    assert list(WORLD_TREE_STYLE_ORDER) == ["silver", "ice", "gold", "crimson"]
    specs = {k: style_spec(k) for k in WORLD_TREE_STYLE_ORDER}
    assert [list(specs[k].accent) for k in WORLD_TREE_STYLE_ORDER] == [
        [150, 232, 255], [92, 222, 255], [255, 206, 112], [255, 78, 96],
    ]
    assert [(specs[k].title, specs[k].desc) for k in WORLD_TREE_STYLE_ORDER] == [
        ("银白全息", "冷灰蓝微光 · 露珠晶核"),
        ("冰蓝幻境", "冰蓝星雾 · 霜晶微光"),
        ("暗金圣树", "暗金暖线 · 琥珀流萤"),
        ("猩红侵蚀", "绛红侵蚀 · 血色晶核"),
    ]
    assert len({tuple(specs[k].accent) for k in WORLD_TREE_STYLE_ORDER}) == 4

    # 四种选中态：玻璃主题像素级检查样式球（径向渐变）、勾选柔光/圆点/勾线、选中卡强调色底
    for idx, key in enumerate(WORLD_TREE_STYLE_ORDER):
        dlg = _make(dict(style=key))
        try:
            img = _render(dlg)
        finally:
            _stop(dlg)
        # 四张卡的样式球像素在任意一种选中态下完全一致（样式球自身配色独立于选中与否）
        for ci in range(4):
            r = wtsd.style_card_rect(ci)
            cx, cy = int(r.left() + 34.0), int(r.center().y())
            bp = BALL_PIX[f"card{ci}"]
            _px_eq(img, cx + 10, cy + 10, bp["a"], f"{key}:card{ci}:ball_a")
            _px_eq(img, cx + 12, cy - 6, bp["b"], f"{key}:card{ci}:ball_b")
            _px_eq(img, cx, cy, bp["center"], f"{key}:card{ci}:ball_center")
        # 选中卡容器强调色 + 勾选柔光/圆点/勾线（各样式不同）
        r = wtsd.style_card_rect(idx)
        exp = STYLE_SELECTED_PIX[key]
        _px_eq(img, int(r.x() + 10), int(r.y() + 42), exp["card_bg_left"], f"{key}:card_bg_left")
        _px_eq(img, int(r.x() + 180), int(r.y() + 60), exp["card_bg_br"], f"{key}:card_bg_br")
        bx, by = int(r.right() - 20.0), int(r.top() + 20.0)
        _px_eq(img, bx, by, exp["check_center"], f"{key}:check_center")
        _px_eq(img, bx + 2, by + 2, exp["check_dot"], f"{key}:check_dot")
        _px_eq(img, bx + 10, by, exp["check_glow"], f"{key}:check_glow")

    # 样式球 / 小树剪影 / 勾选柔光的绘制源码保持原样
    src = Path(wtsd.__file__).read_text(encoding="utf-8")
    for literal in (
        "g = QRadialGradient(QPointF(ccx - 6.0, ccy - 7.0), r * 1.5)",
        "g.setColorAt(0.0, rgb(*spec.swatch_a))",
        "g.setColorAt(0.55, rgb(*spec.swatch_b))",
        "g.setColorAt(1.0, rgb(spec.bg_bottom[0], spec.bg_bottom[1], spec.bg_bottom[2]))",
        "p.setPen(QPen(rgb(*spec.accent, 156 if selected else 96), 0.9))",
        "p.setBrush(g)",
        "p.drawEllipse(QPointF(ccx, ccy), r, r)",
        "p.setPen(QPen(rgb(255, 255, 255, 178), 1.1))",
        "p.drawLine(QPointF(ccx, ccy + 12.0), QPointF(ccx, ccy - 7.0))",
        "p.drawLine(QPointF(ccx, ccy + 2.0), QPointF(ccx - 8.0, ccy - 5.0))",
        "p.drawLine(QPointF(ccx, ccy - 1.0), QPointF(ccx + 8.0, ccy - 8.0))",
        "p.drawLine(QPointF(ccx, ccy + 7.0), QPointF(ccx - 6.0, ccy + 1.0))",
        "rg = QRadialGradient(QPointF(bx, by), 14.0)",
        "rg.setColorAt(0.0, rgb(spec.accent[0], spec.accent[1], spec.accent[2], 76))",
        "rg.setColorAt(1.0, rgb(spec.accent[0], spec.accent[1], spec.accent[2], 0))",
        "p.setBrush(rgb(spec.accent[0], spec.accent[1], spec.accent[2], 226))",
        "p.drawEllipse(QPointF(bx, by), 14.0, 14.0)",
        "p.drawEllipse(QPointF(bx, by), 6.4, 6.4)",
        "p.setPen(QPen(QColor(8, 14, 30), 1.6))",
        "p.drawLine(QPointF(bx - 2.9, by + 0.1), QPointF(bx - 0.7, by + 2.4))",
        "p.drawLine(QPointF(bx - 0.7, by + 2.4), QPointF(bx + 3.1, by - 2.4))",
        # 卡片说明文字：原始 QPainter 绘制保留（不经过 draw_text）
        "p.setFont(make_font(8.4, 0, bold=False))",
        "p.setPen(rgb(158, 178, 206, 220))",
        "p.drawText(QRectF(tx, rect.top() + 36.0, rect.width() - 74.0, 34.0),",
        "int(Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap), spec.desc)",
    ):
        assert literal in src, literal


# ----------------------------------------------------------------------
# 7. 滑杆渐变进度条 / 刻度点 / 圆形滑钮 保护
# ----------------------------------------------------------------------
def test_slider_gradient_ticks_and_knob_preserved(qapp, isolated_manager):
    for state_name, cfg_kw, _, _ in STATES:
        if state_name not in SLIDER_PIX:
            continue
        dlg = _make(cfg_kw)
        try:
            img = _render(dlg)
        finally:
            _stop(dlg)
        for key, want in SLIDER_PIX[state_name].items():
            _name, coord = key.split("@")
            x, y = (int(v) for v in coord.split(","))
            _px_eq(img, x, y, want, f"{state_name}:{key}")

    # 滑杆数值文字随当前样式 accent 变色（语义色保留）
    for key in WORLD_TREE_STYLE_ORDER:
        spec = style_spec(key)
        dlg = _make(dict(style=key))
        try:
            texts = _trace_texts(dlg)
        finally:
            _stop(dlg)
        vals = [t for t in texts if t["text"] in ("70%", "65%", "100%")]
        assert [t["text"] for t in vals] == ["70%", "65%", "100%"]
        assert all(t["color"] == [int(c) for c in spec.accent] + [255] for t in vals), key
        assert all(t["rect"][0] == 418.0 and t["rect"][2] == 56.0 for t in vals)

    src = Path(wtsd.__file__).read_text(encoding="utf-8")
    for literal in (
        "fill_w = max(4.4, rect.width() * frac)",
        "lg = QLinearGradient(rect.left(), 0.0, rect.right(), 0.0)",
        "lg.setColorAt(0.0, QColor(204, 234, 255, 188))",
        "lg.setColorAt(1.0, rgb(accent[0], accent[1], accent[2], 236))",
        "p.setBrush(lg)",
        "p.drawRoundedRect(QRectF(rect.left(), cy - 2.2, fill_w, 4.4), 2.2, 2.2)",
        "for k in range(5):",
        "tx = rect.left() + rect.width() * k / 4.0",
        "p.setPen(QPen(QColor(255, 255, 255, 26), 0.7))",
        "p.drawLine(QPointF(tx, cy + 7.0), QPointF(tx, cy + 9.6))",
        "hx = rect.left() + rect.width() * frac",
        "rg = QRadialGradient(QPointF(hx, cy), 13.0)",
        "rg.setColorAt(0.0, rgb(accent[0], accent[1], accent[2], 76 if hot else 46))",
        "rg.setColorAt(1.0, rgb(accent[0], accent[1], accent[2], 0))",
        "p.drawEllipse(QPointF(hx, cy), 13.0, 13.0)",
        "p.setPen(QPen(rgb(accent[0], accent[1], accent[2], 170), 0.9))",
        "p.setBrush(rgb(236, 248, 255, 240 if hot else 226))",
        "p.drawEllipse(QPointF(hx, cy), 6.2 if hot else 5.4, 6.2 if hot else 5.4)",
        "p.setBrush(rgb(16, 28, 48, 190))",
        "p.drawEllipse(QPointF(hx, cy), 1.9, 1.9)",
    ):
        assert literal in src, literal


# ----------------------------------------------------------------------
# 8. 全部文字、标签与说明保留
# ----------------------------------------------------------------------
def test_texts_labels_and_descriptions_preserved(qapp, isolated_manager):
    dlg = _make(dict(style="gold", particle_density=35, depth_3d=80, anim_speed=160))
    try:
        texts = _trace_texts(dlg)
    finally:
        _stop(dlg)
    expected = [
        ("世界树样式", [24.0, 12.0, 220.0, 26.0], [238, 246, 255, 244], 15.5, True),
        ("WORLD TREE // STYLE", [250.0, 18.0, 198.0, 16.0], [148, 170, 200, 196], 8.6, False),
        ("树体样式", [26.0, 59.0, 140.0, 18.0], [210, 226, 246, 228], 10.2, True),
        ("点击即应用 · 自动保存", [270.0, 61.0, 204.0, 14.0], [128, 150, 182, 196], 8.4, False),
        ("银白全息", [90.0, 103.0, 138.0, 20.0], [238, 246, 255, 244], 11.4, True),
        ("冰蓝幻境", [320.0, 103.0, 138.0, 20.0], [238, 246, 255, 244], 11.4, True),
        ("暗金圣树", [90.0, 197.0, 138.0, 20.0], [238, 246, 255, 244], 11.4, True),
        ("猩红侵蚀", [320.0, 197.0, 138.0, 20.0], [238, 246, 255, 244], 11.4, True),
        ("动态与景深", [26.0, 283.0, 160.0, 18.0], [210, 226, 246, 228], 10.2, True),
        ("实时生效", [260.0, 285.0, 214.0, 14.0], [128, 150, 182, 196], 8.4, False),
        ("粒子密度", [26.0, 316.0, 104.0, 20.0], [214, 232, 252, 226], 10.2, True),
        ("35%", [418.0, 316.0, 56.0, 20.0], [255, 206, 112, 255], 9.8, True),
        ("3D 景深", [26.0, 358.0, 104.0, 20.0], [214, 232, 252, 226], 10.2, True),
        ("80%", [418.0, 358.0, 56.0, 20.0], [255, 206, 112, 255], 9.8, True),
        ("动效速度", [26.0, 400.0, 104.0, 20.0], [214, 232, 252, 226], 10.2, True),
        ("160%", [418.0, 400.0, 56.0, 20.0], [255, 206, 112, 255], 9.8, True),
        ("更改即时生效 · 独立保存到用户数据", [150.0, 470.0, 324.0, 28.0], [126, 148, 180, 196], 8.4, False),
        ("恢复默认", [26.0, 468.0, 112.0, 32.0], [212, 228, 248, 216], 10.2, False),
    ]
    got = [(t["text"], t["rect"], t["color"], t["px"], t["bold"]) for t in texts]
    assert got == expected
    # 四张卡标题/描述数据在布局中保留（描述由原始 QPainter.drawText 绘制）
    for idx, key in enumerate(WORLD_TREE_STYLE_ORDER):
        spec = style_spec(key)
        assert texts[4 + idx]["text"] == spec.title
    src = Path(wtsd.__file__).read_text(encoding="utf-8")
    assert "p.drawText(QRectF(tx, rect.top() + 36.0, rect.width() - 74.0, 34.0)," in src
    assert "int(Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap), spec.desc)" in src


# ----------------------------------------------------------------------
# 9. 四主题渲染 + 全量 80 张哈希
# ----------------------------------------------------------------------
def test_four_themes_container_pixels_and_all_after_hashes(qapp, isolated_manager):
    seen = {k: set() for k in ("selected_card_left", "normal_card_left", "reset_bg", "track_right", "slider_fill")}
    mismatches = []
    ball_pixels = set()
    for theme in ("glass", "dark", "light", "custom"):
        isolated_manager.preview(THEME_CONFIGS[theme])
        exp = PIX_THEME[theme]
        # 容器像素随主题变化 + 功能像素（样式球 / 滑杆渐变进度条）保护
        dlg = _make(dict(style="silver"))
        try:
            img = _render(dlg)
        finally:
            _stop(dlg)
        assert _digest(img) == AFTER_HASH[f"{theme}/silver_selected"], theme
        _px_eq(img, 36, 132, exp["selected_card_left"], f"{theme}:selected_card_left")
        _px_eq(img, 266, 132, exp["normal_card_left"], f"{theme}:normal_card_left")
        _px_eq(img, 70, 476, exp["reset_bg"], f"{theme}:reset_bg")
        _px_eq(img, 400, 326, exp["track_right"], f"{theme}:track_right")
        _px_eq(img, 150, 326, exp["slider_fill"], f"{theme}:slider_fill")
        _px_eq(img, 60, 132, exp["ball_center"], f"{theme}:ball_center")
        ball_pixels.add(_px(img, 60, 132))
        for k in seen:
            seen[k].add(exp[k])

        for state, cfg_kw, hot, drag in STATES:
            d = _make(cfg_kw, hot=hot, drag_slider=drag)
            try:
                dig = _digest(_render(d))
            finally:
                _stop(d)
            name = f"{theme}/{state}"
            if dig != AFTER_HASH[name]:
                mismatches.append((name, dig, AFTER_HASH[name]))
    isolated_manager.cancel_preview()
    assert mismatches == []
    # 四主题下 5 类容器像素各不相同
    for k, colors in seen.items():
        assert len(colors) == 4, k
    # 样式球中心像素在四主题下保持不变（功能视觉保护）
    assert ball_pixels == {(187, 235, 253, 255)}


# ----------------------------------------------------------------------
# 10. 布局 / 尺寸 / 命中热区不变
# ----------------------------------------------------------------------
def test_layout_sizes_hit_regions_and_window_properties_unchanged(qapp, isolated_manager):
    assert (wtsd.SW, wtsd.SH) == (500.0, 514.0)
    assert _rr(wtsd.close_rect()) == [454.0, 16.0, 28.0, 28.0]
    assert _rr(wtsd.done_rect()) == [454.0, 16.0, 28.0, 28.0]
    assert _rr(wtsd.reset_rect()) == [26.0, 468.0, 112.0, 32.0]
    assert (wtsd._CARD_GAP, wtsd._CARD_W, wtsd._CARD_H, wtsd._CARD_Y0, wtsd._CARD_STEP) == \
        (12.0, 218.0, 84.0, 90.0, 94.0)
    assert [_rr(wtsd.style_card_rect(i)) for i in range(4)] == [
        [26.0, 90.0, 218.0, 84.0], [256.0, 90.0, 218.0, 84.0],
        [26.0, 184.0, 218.0, 84.0], [256.0, 184.0, 218.0, 84.0],
    ]
    assert (wtsd._SLIDER_Y0, wtsd._SLIDER_STEP, wtsd._SLIDER_X, wtsd._SLIDER_W, wtsd._SLIDER_H) == \
        (316.0, 42.0, 136.0, 274.0, 20.0)
    assert [list(s) for s in wtsd._SLIDER_SPECS] == [
        ["particle_density", "粒子密度", 0, 100],
        ["depth_3d", "3D 景深", 0, 100],
        ["anim_speed", "动效速度", 50, 200],
    ]
    assert [_rr(wtsd.slider_rect(i)) for i in range(3)] == [
        [136.0, 316.0, 274.0, 20.0], [136.0, 358.0, 274.0, 20.0], [136.0, 400.0, 274.0, 20.0],
    ]

    dlg = _make(dict(style="silver"))
    try:
        assert (dlg.width(), dlg.height()) == (500, 514)
        assert (dlg.minimumWidth(), dlg.minimumHeight()) == (500, 514)
        assert (dlg.maximumWidth(), dlg.maximumHeight()) == (500, 514)
        assert dlg.windowTitle() == "世界树样式设置"
        assert dlg.windowOpacity() == 1.0
        assert dlg.testAttribute(Qt.WA_TranslucentBackground) is True
        assert is_aux_window(dlg) is True
        assert _hit_sha(dlg) == HIT_SHA
        for name, x, y in HIT_SAMPLE_POINTS:
            assert _hit_key(dlg, QPointF(x, y)) == HIT_SAMPLES[name], name
        assert dlg._is_draggable(QPointF(100.0, 26.0)) is True
        assert dlg._is_draggable(QPointF(468.0, 30.0)) is False
        assert dlg._is_draggable(QPointF(100.0, 60.0)) is False
    finally:
        _stop(dlg)


# ----------------------------------------------------------------------
# 11. 样式选择 / 滑杆写入 / 恢复默认 业务逻辑（鼠标事件）
# ----------------------------------------------------------------------
def test_style_select_slider_write_and_reset_interactions(qapp, isolated_manager):
    changes: list[dict] = []
    dlg = _make(on_changed=lambda c: changes.append(c.to_dict()))
    try:
        dlg.show()
        qapp.processEvents()
        # 悬停跟踪
        _send_mouse_move(dlg, wtsd.style_card_rect(1).center().toPoint())
        assert dlg._hot_key == "style:1"
        _send_mouse_move(dlg, wtsd.slider_rect(1).center().toPoint())
        assert dlg._hot_key == "slider:1"
        _send_mouse_move(dlg, wtsd.close_rect().center().toPoint())
        assert dlg._hot_key == "close"
        _send_mouse_move(dlg, wtsd.reset_rect().center().toPoint())
        assert dlg._hot_key == "reset"
        _send_mouse_move(dlg, QPoint(250, 280))
        assert dlg._hot_key == ""
        dlg.leaveEvent(QEvent(QEvent.Leave))
        assert dlg._hot_key == ""

        # 点击样式卡：无条件应用并回调（同一样式再次点击也回调，保持原行为）
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, wtsd.style_card_rect(0).center().toPoint())
        assert dlg.config.style == "silver" and changes[-1]["style"] == "silver"
        assert len(changes) == 1
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, wtsd.style_card_rect(2).center().toPoint())
        assert dlg.config.style == "gold" and len(changes) == 2
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, wtsd.style_card_rect(2).center().toPoint())
        assert dlg.config.style == "gold" and len(changes) == 3
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, wtsd.style_card_rect(3).center().toPoint())
        assert dlg.config.style == "crimson" and len(changes) == 4

        # 点击滑杆：按位置换算数值并回调
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(204, 326))
        assert dlg.config.particle_density == 25 and len(changes) == 5
        # 拖动滑杆：按下、移动到 50%、释放
        QTest.mousePress(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(204, 326))
        assert dlg._drag_slider == 0
        _send_mouse_move(dlg, QPoint(273, 326))
        assert dlg.config.particle_density == 50 and len(changes) == 6
        QTest.mouseRelease(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(273, 326))
        assert dlg._drag_slider == -1
        # 第 2 条滑杆最右 → 100%，第 3 条（动效速度 50..200）最左 → 51%
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(409, 368))
        assert dlg.config.depth_3d == 100 and len(changes) == 7
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(137, 410))
        assert dlg.config.anim_speed == 51 and len(changes) == 8
        # 两侧越界仍夹紧；同值短路不回调
        dlg._set_slider_from_x(0, 20.0)
        assert dlg.config.particle_density == 0 and len(changes) == 9
        dlg._set_slider_from_x(0, 999.0)
        assert dlg.config.particle_density == 100 and len(changes) == 10
        dlg._set_slider_from_x(0, 999.0)
        assert dlg.config.particle_density == 100 and len(changes) == 10
        dlg._set_slider_from_x(2, 136.0)
        assert dlg.config.anim_speed == 50 and len(changes) == 11

        # 恢复默认：恢复 WorldTreeConfig() 全部默认值并回调
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, wtsd.reset_rect().center().toPoint())
        assert dlg.config.to_dict() == {"style": "silver", "particle_density": 70,
                                        "depth_3d": 65, "anim_speed": 100}
        assert len(changes) == 12
        assert changes[-1] == dlg.config.to_dict()
        # 已是默认时再次点击恢复默认仍回调（无条件 _apply）
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, wtsd.reset_rect().center().toPoint())
        assert len(changes) == 13

        # 标题栏拖动：y < 48 且非关闭按钮 → 拖动窗口；滑动区不触发
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(135, 132))
        pos_before = dlg.pos()
        QTest.mousePress(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(300, 20))
        assert dlg._drag is True
        _send_mouse_move(dlg, QPoint(340, 50))
        QTest.mouseRelease(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(340, 50))
        assert dlg._drag is False
        assert dlg.pos() != pos_before
        assert len(changes) == 14  # 拖动不改变配置

        # Esc 关闭
        QTest.keyClick(dlg, Qt.Key_Escape)
        assert dlg.isVisible() is False
    finally:
        _stop(dlg)


# ----------------------------------------------------------------------
# 12. 配置读写 / 持久化 / 夹紧 / 恢复默认写盘（临时目录隔离）
# ----------------------------------------------------------------------
def test_config_persistence_store_format_and_clamp(qapp, tmp_path):
    assert WorldTreeConfig().to_dict() == {"style": "silver", "particle_density": 70,
                                          "depth_3d": 65, "anim_speed": 100}
    clamp_cases = [
        ({"style": "gold", "particle_density": 35, "depth_3d": 80, "anim_speed": 160},
         {"style": "gold", "particle_density": 35, "depth_3d": 80, "anim_speed": 160}),
        ({"style": "crimson", "particle_density": -5, "depth_3d": 150, "anim_speed": 10},
         {"style": "crimson", "particle_density": 0, "depth_3d": 100, "anim_speed": 50}),
        ({"style": "bogus", "particle_density": "x", "depth_3d": None, "anim_speed": 400},
         {"style": "silver", "particle_density": 70, "depth_3d": 65, "anim_speed": 200}),
        ({"style": "silver", "particle_density": 0, "depth_3d": 0, "anim_speed": 50},
         {"style": "silver", "particle_density": 0, "depth_3d": 0, "anim_speed": 50}),
    ]
    for raw, want in clamp_cases:
        cfg = WorldTreeConfig.from_dict(raw)
        assert cfg.to_dict() == want
        assert WorldTreeConfig.from_dict(cfg.to_dict()).to_dict() == want

    store_path = tmp_path / "world_tree.json"
    store = WorldTreeConfigStore(store_path)
    assert store.config.to_dict() == WorldTreeConfig().to_dict()
    upd = store.update(style="gold", particle_density=35, depth_3d=80, anim_speed=160)
    assert upd.to_dict() == {"style": "gold", "particle_density": 35, "depth_3d": 80, "anim_speed": 160}
    raw_text = store_path.read_text(encoding="utf-8")
    assert raw_text == ('{\n  "style": "gold",\n  "particle_density": 35,\n'
                        '  "depth_3d": 80,\n  "anim_speed": 160\n}')
    reloaded = WorldTreeConfigStore(store_path)
    assert reloaded.config.to_dict() == upd.to_dict()
    rst = store.reset()
    assert rst.to_dict() == WorldTreeConfig().to_dict()
    assert store_path.read_text(encoding="utf-8") == (
        '{\n  "style": "silver",\n  "particle_density": 70,\n'
        '  "depth_3d": 65,\n  "anim_speed": 100\n}')
    # 损坏 / 缺失文件安全回退默认
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert WorldTreeConfigStore(bad).config.to_dict() == WorldTreeConfig().to_dict()
    assert WorldTreeConfigStore(tmp_path / "missing.json").config.to_dict() == WorldTreeConfig().to_dict()

    # 窗口 → 回调写盘 → 重新加载 → 恢复默认写盘
    flow_path = tmp_path / "flow" / "world_tree.json"
    st = WorldTreeConfigStore(flow_path)
    changes: list[dict] = []

    def on_changed(cfg: WorldTreeConfig) -> None:
        changes.append(cfg.to_dict())
        st.update(**cfg.to_dict())

    dlg = WorldTreeStyleDialog(None, st.config.copy(), on_changed=on_changed)
    try:
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, wtsd.style_card_rect(1).center().toPoint())
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(273, 368))
        expect = {"style": "ice", "particle_density": 70, "depth_3d": 50, "anim_speed": 100}
        assert dlg.config.to_dict() == expect
        assert json.loads(flow_path.read_text(encoding="utf-8")) == expect
        assert WorldTreeConfigStore(flow_path).config.to_dict() == expect

        # 新窗口从持久化配置恢复
        dlg2 = WorldTreeStyleDialog(None, WorldTreeConfigStore(flow_path).config.copy())
        try:
            assert dlg2.config.to_dict() == expect
            QTest.mouseClick(dlg2, Qt.LeftButton, Qt.NoModifier, wtsd.reset_rect().center().toPoint())
            # 无回调时仅更新内存配置，不改写存储
            assert dlg2.config.to_dict() == WorldTreeConfig().to_dict()
            assert WorldTreeConfigStore(flow_path).config.to_dict() == expect
        finally:
            _stop(dlg2)

        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, wtsd.reset_rect().center().toPoint())
        assert dlg.config.to_dict() == WorldTreeConfig().to_dict()
        assert json.loads(flow_path.read_text(encoding="utf-8")) == WorldTreeConfig().to_dict()
        assert changes[-1] == WorldTreeConfig().to_dict()
    finally:
        _stop(dlg)


# ----------------------------------------------------------------------
# 13. 关闭行为 / windowOpacity / 窗口互斥注册
# ----------------------------------------------------------------------
def test_close_behavior_window_opacity_and_registration(qapp, isolated_manager):
    mgr = isolated_manager
    dlg = _make(dict(style="silver"))
    dlg2 = _make(dict(style="ice"))
    try:
        dlg.show()
        dlg2.show()
        qapp.processEvents()
        assert dlg.windowOpacity() == 1.0 and dlg2.windowOpacity() == 1.0
        # 渲染触发 begin_hud_dialog → 自动注册；重复渲染 / 手动重复注册不会产生重复条目
        _ = _render(dlg)
        _ = _render(dlg2)
        count0 = mgr.window_count()
        assert count0 >= 2
        _ = _render(dlg)
        mgr.register_window(dlg)
        mgr.register_window(dlg)
        assert mgr.window_count() == count0
        assert dlg.findChildren(QTimer) == []

        # 关闭按钮 × 关闭
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, wtsd.close_rect().center().toPoint())
        assert dlg.isVisible() is False
        assert dlg.windowOpacity() == 1.0
        # Esc 关闭 dlg2
        QTest.keyClick(dlg2, Qt.Key_Escape)
        assert dlg2.isVisible() is False
        assert dlg2.windowOpacity() == 1.0
        assert dlg2.findChildren(QTimer) == []
    finally:
        _stop(dlg)
        _stop(dlg2)


# ----------------------------------------------------------------------
# 14. preview / commit / cancel_preview 联动 + 新窗口继承 + 无重复刷新
# ----------------------------------------------------------------------
def test_preview_commit_cancel_live_refresh_and_new_window_inheritance(qapp, isolated_manager):
    mgr = isolated_manager
    dlg = _make(dict(style="silver"))
    try:
        dlg.show()
        qapp.processEvents()
        assert is_aux_window(dlg) is True
        _ = _render(dlg)  # 触发 begin_hud_dialog 自动注册
        count0 = mgr.window_count()
        assert count0 >= 1
        assert dlg.windowOpacity() == 1.0
        # 初始默认玻璃
        _px_eq(_render(dlg), 36, 132, PIX_THEME["glass"]["selected_card_left"], "initial glass")

        # 监测预览刷新次数：每个窗口每次 preview 只应 update 一次（无重复注册/重复连接）
        updates = {"n": 0}
        orig_update = dlg.update

        def counting_update(*args, **kwargs):
            updates["n"] += 1
            return orig_update(*args, **kwargs)

        dlg.update = counting_update
        changed = {"n": 0}
        mgr.changed.connect(lambda: changed.__setitem__("n", changed["n"] + 1))

        # preview：已打开窗口即时读取新 Token
        mgr.preview(THEME_CONFIGS["light"])
        qapp.processEvents()
        assert mgr.preview_active is True
        assert changed["n"] == 1
        assert updates["n"] == 1
        assert dlg.windowOpacity() == 1.0
        _px_eq(_render(dlg), 36, 132, PIX_THEME["light"]["selected_card_left"], "preview light")
        assert mgr.window_count() == count0

        # commit：保存并生效
        mgr.commit()
        qapp.processEvents()
        assert mgr.preview_active is False
        assert mgr.config.style == "light"
        assert AuxAppearanceStore(mgr.store.path).load().style == "light"
        assert changed["n"] == 2
        assert updates["n"] == 2
        _px_eq(_render(dlg), 36, 132, PIX_THEME["light"]["selected_card_left"], "commit light")
        assert dlg.windowOpacity() == 1.0

        # 新窗口继承当前已提交主题（light）
        new_dlg = _make(dict(style="silver"))
        try:
            _px_eq(_render(new_dlg), 36, 132, PIX_THEME["light"]["selected_card_left"], "new inherits light")
            assert new_dlg.windowOpacity() == 1.0
        finally:
            _stop(new_dlg)

        # 再次 preview custom → 已打开窗口即时刷新；cancel_preview 回滚到已提交 light，不写盘
        mgr.preview(THEME_CONFIGS["custom"])
        qapp.processEvents()
        assert changed["n"] == 3
        assert updates["n"] == 3
        _px_eq(_render(dlg), 36, 132, PIX_THEME["custom"]["selected_card_left"], "preview custom")
        assert dlg.windowOpacity() == 1.0
        mgr.cancel_preview()
        qapp.processEvents()
        assert mgr.preview_active is False
        assert changed["n"] == 4
        assert updates["n"] == 4
        assert mgr.config.style == "light"
        assert AuxAppearanceStore(mgr.store.path).load().style == "light"
        _px_eq(_render(dlg), 36, 132, PIX_THEME["light"]["selected_card_left"], "cancel back to light")
        assert dlg.windowOpacity() == 1.0
        # 回滚后新窗口仍继承 light
        new_dlg2 = _make(dict(style="silver"))
        try:
            _px_eq(_render(new_dlg2), 36, 132, PIX_THEME["light"]["selected_card_left"], "new2 light")
            assert new_dlg2.windowOpacity() == 1.0
        finally:
            _stop(new_dlg2)
        assert dlg.findChildren(QTimer) == []
    finally:
        _stop(dlg)