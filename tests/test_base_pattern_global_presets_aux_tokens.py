"""BasePatternSettingsDialog / GlobalPresetsDialog 纯容器底板 Token 专项回归（第四阶段 L1）。

覆盖：
  · 两个窗口真实路径/类名、SettingsDialog 调用入口、scope="settings" 外壳与共享绘制依赖；
  · BasePatternSettingsDialog：6 张样式卡外框接入 card / selected / hover，滑轨底板接入 muted，
    大预览（_PREVIEW_RECT + _paint_dark_base + paint_base_pattern）、卡片缩略纹样、滑轨渐变、
    滑钮、选中角标、样式名称与文字语义色、配置读写与点击/拖动交互保持不变；
  · GlobalPresetsDialog：6 行档位卡（card / selected / disabled）、序号徽标（muted）、
    恢复/保存/应用/清空四个小按钮底板（card）接入 Token，自动档青色语义、清空危险粉色语义、
    档位标题/摘要/时间戳/状态提示、排序与持久化格式保持不变；
  · 四种真实 Aux 主题渲染（glass / dark / light / custom）、容器像素随 Token 变化、
    preview / commit / cancel_preview、已打开窗口刷新、新窗口继承、windowOpacity()==1.0；
  · 布局、尺寸、命中热区指纹不变；点击 / 悬停 / 拖动 / Esc / 关闭行为回归；
  · 配置读写、档位存储 JSON 格式与重新加载回归（全部使用临时目录，不触碰真实用户数据）；
  · 未创建第二套主题管理器/Token 系统，未修改冻结文件（含 painters/base_pattern.py、
    styles.py、theme.py、18 个已验收窗口与 J 阶段窗口）与全局 QSS。
"""

from __future__ import annotations

import copy
import hashlib
import inspect
import json
import os
import warnings
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import (  # noqa: E402
    QBuffer, QByteArray, QEvent, QIODevice, QPoint, QPointF, QRectF, Qt,
)
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from heartwidget.config import global_presets as gp_mod  # noqa: E402
from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.config.global_presets import (  # noqa: E402
    AUTO_SLOT, MANUAL_SLOT_COUNT, GlobalPresetStore,
)
from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import (  # noqa: E402
    AuxThemeManager, current_tokens, is_aux_window, set_active_manager,
)
from heartwidget.ui.dialogs import base_pattern_dialog as bpd  # noqa: E402
from heartwidget.ui.dialogs import global_presets_dialog as gpd  # noqa: E402
from heartwidget.ui.dialogs.base_pattern_dialog import BasePatternSettingsDialog  # noqa: E402
from heartwidget.ui.dialogs.global_presets_dialog import GlobalPresetsDialog  # noqa: E402
from heartwidget.ui.painters.base_pattern import BASE_PATTERN_COUNT, base_pattern_name  # noqa: E402
from heartwidget.ui.theme import ensure_fonts  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FIXED_STAMP = "2026-12-26 12:00:00"

THEME_CONFIGS = {
    "glass": AuxAppearanceConfig().apply_style("glass"),
    "dark": AuxAppearanceConfig().apply_style("dark"),
    "light": AuxAppearanceConfig().apply_style("light"),
    "custom": AuxAppearanceConfig(
        style="custom", bg_color="#4A3B66", bg_opacity=90,
        border_color="#9E8CC7", border_opacity=55,
    ),
}

BASE_STATES = (
    ("style0_op30", dict(style=0, opacity=30)),
    ("style1_op100", dict(style=1, opacity=100)),
    ("style2_op0", dict(style=2, opacity=0)),
    ("style3_op65", dict(style=3, opacity=65)),
    ("style4_op30", dict(style=4, opacity=30)),
    ("style5_op30", dict(style=5, opacity=30)),
    ("hover_card2", dict(style=0, opacity=30, hot=12)),
    ("hover_selected_card5", dict(style=5, opacity=30, hot=15)),
    ("hover_card1_op100", dict(style=1, opacity=100, hot=11)),
    ("hover_slider", dict(style=0, opacity=30, hot=2)),
    ("hover_close", dict(style=0, opacity=30, hot=99)),
)

PRESET_STATES = (
    ("auto_only", dict(filled=(), hover=None, actions=())),
    ("mixed_slots", dict(filled=(1, 2, 5), hover=None, actions=())),
    ("all_filled", dict(filled=(1, 2, 3, 4, 5), hover=None, actions=())),
    ("applied_2", dict(filled=(1, 2, 5), hover=None, actions=(("apply", 2),))),
    ("restored_auto", dict(filled=(1, 2, 5), hover=None, actions=(("restore_auto", 0),))),
    ("hover_restore_auto", dict(filled=(1, 2, 5), hover=("restore_auto", 0))),
    ("hover_save_1", dict(filled=(1, 2, 5), hover=("save", 1))),
    ("hover_apply_2", dict(filled=(1, 2, 5), hover=("apply", 2))),
    ("hover_clear_1", dict(filled=(1, 2, 5), hover=("clear", 1))),
    ("hover_apply_empty3", dict(filled=(1, 2, 5), hover=("apply", 3))),
    ("hover_clear_empty3", dict(filled=(1, 2, 5), hover=("clear", 3))),
    ("hover_close", dict(filled=(1, 2, 5), hover=("close", None))),
    ("status_saved_3", dict(filled=(1, 2, 5), actions=(("save", 3),))),
    ("status_applied_5", dict(filled=(1, 2, 5), actions=(("apply", 5),))),
    ("status_empty_apply_4", dict(filled=(1, 2, 5), actions=(("apply", 4),))),
    ("status_cleared_1", dict(filled=(1, 2, 5), actions=(("clear", 1),))),
)

# 改造后（第四阶段 L1）权威视觉基线哈希：4 主题 × 11 状态 = 44 张
BASE_AFTER_HASH = {
    "base_glass_style0_op30": "828d72305414a49f7a57696a70f4e1daf9d27745ca0b92d1a45609ce2702acc8",
    "base_glass_style1_op100": "4aceaa2133ba00a3cb06a8b7aab070994677b65a69e66eeac3dc3252925887df",
    "base_glass_style2_op0": "643820f998bbe59d89c4c206d045de033eff258666c17f40f4a5baaa2e8d4040",
    "base_glass_style3_op65": "98f29fe312e2589dd5336a85f27270932eb738b0d038e16fd5dbe34dc148d524",
    "base_glass_style4_op30": "af1dd186e5fc457fde6155d453455b39bb26482bb15251c222c2df90e46aa614",
    "base_glass_style5_op30": "e3c5f01ca67ee80cb3f3425460030c14f760913d3efaeba43a630f160a37da24",
    "base_glass_hover_card2": "fe9a22f8ee11c45242b94e6f012adbe66d9625b1fe79ec7f3d623387f31ca169",
    "base_glass_hover_selected_card5": "e3c5f01ca67ee80cb3f3425460030c14f760913d3efaeba43a630f160a37da24",
    "base_glass_hover_card1_op100": "4aceaa2133ba00a3cb06a8b7aab070994677b65a69e66eeac3dc3252925887df",
    "base_glass_hover_slider": "828d72305414a49f7a57696a70f4e1daf9d27745ca0b92d1a45609ce2702acc8",
    "base_glass_hover_close": "f48a0a05bd94b41a6b0c35272e27b7b15b76d06ed8432e56c0b85a2e632aebc8",
    "base_dark_style0_op30": "23936d9a3f65d7d4a9d32da514fab0d259deb858df69d5f2b991417a34eadbcb",
    "base_dark_style1_op100": "4ff8a2948dfd0f274dc6ff2cf3ef9f6b246535b27e94a3951b8cbada863cde93",
    "base_dark_style2_op0": "302c0d356cc0f283b38027ea5bdc1bcfc179fb435f7b6216de121a7db6e29b2f",
    "base_dark_style3_op65": "a2dbef46674a313e82308facec7530c6c5e57a5032985d3bc5e618146a6fe94c",
    "base_dark_style4_op30": "d1d83bc0aa0561c1595b0042accb1da712a46ccff78985f3ecd494d4ad6a7829",
    "base_dark_style5_op30": "183b58b3bb4df131314e2351e167994062ff700246d0cf4b4a64d7d2e08f8be7",
    "base_dark_hover_card2": "8c268674dd7659007c6d710cd0d15180c84842986e87b68dda96721eb55cbaa8",
    "base_dark_hover_selected_card5": "183b58b3bb4df131314e2351e167994062ff700246d0cf4b4a64d7d2e08f8be7",
    "base_dark_hover_card1_op100": "4ff8a2948dfd0f274dc6ff2cf3ef9f6b246535b27e94a3951b8cbada863cde93",
    "base_dark_hover_slider": "23936d9a3f65d7d4a9d32da514fab0d259deb858df69d5f2b991417a34eadbcb",
    "base_dark_hover_close": "9821223691c839f1a00a9637ddbac025d077c20fd28769994aba6f6a0a095dc9",
    "base_light_style0_op30": "306820ab42774d58ecb650a9900da90e163eab47c3ffff6953f75541d90c9b11",
    "base_light_style1_op100": "e6ab0e2eebe80a9181f4310861b11e8e25f7ee7d86110fae54929b6bed62a898",
    "base_light_style2_op0": "a10b33c2e1cfcd6815099d178cb9e733fb6ac23704471e0b30e4b963a6821db5",
    "base_light_style3_op65": "a364f40bbea5b9c6abedc2cdaba383daa6e8d11b06a3a16dfcf26c44be606195",
    "base_light_style4_op30": "4e253a2587afedba87c2ee080cfe1f124b5cceb5c14cd1ca06f3e2472ebbd16b",
    "base_light_style5_op30": "1b7b2832258be4a016799ad7c2914b237067571a113b819b995549e60771edf1",
    "base_light_hover_card2": "ac34a1316757b2757c231fc419b2ba54a3054c20f853bdf57d9acc4497a46e72",
    "base_light_hover_selected_card5": "1b7b2832258be4a016799ad7c2914b237067571a113b819b995549e60771edf1",
    "base_light_hover_card1_op100": "e6ab0e2eebe80a9181f4310861b11e8e25f7ee7d86110fae54929b6bed62a898",
    "base_light_hover_slider": "306820ab42774d58ecb650a9900da90e163eab47c3ffff6953f75541d90c9b11",
    "base_light_hover_close": "1b7b7d15c687b7e66a71d61c53dd243dbe59cc08b9f811982202aefd2f0267bd",
    "base_custom_style0_op30": "85c4579c374f59c227641e6abc68bf41976ccbe998252c6023646ce80ddca62c",
    "base_custom_style1_op100": "9f80f55e9ad4f882a3c6c1ba916e3d7c4ea51d9badec70f25df7ed1c619b2ed5",
    "base_custom_style2_op0": "508d1d773b2443328fd69b808e4982a4982c117ce85ff9d0b57e44a39b62db52",
    "base_custom_style3_op65": "f323a6d4a108a17117fb799bf13c96ca01511bec98aa6c3ce64d26df6473ff83",
    "base_custom_style4_op30": "c9badbafa040bd387c94b4a9f74c9740dc612572d08fbb0e2fe90dff08031b61",
    "base_custom_style5_op30": "0d328cf4e4ec76965b886bf11598c7993c4271134d4c3f96b471805986890175",
    "base_custom_hover_card2": "bce43a7bc994dc8e07bf04d38f13db1fff6faf7512b910e63db2f0794d1bd38c",
    "base_custom_hover_selected_card5": "0d328cf4e4ec76965b886bf11598c7993c4271134d4c3f96b471805986890175",
    "base_custom_hover_card1_op100": "9f80f55e9ad4f882a3c6c1ba916e3d7c4ea51d9badec70f25df7ed1c619b2ed5",
    "base_custom_hover_slider": "85c4579c374f59c227641e6abc68bf41976ccbe998252c6023646ce80ddca62c",
    "base_custom_hover_close": "d0c4c2c9567944a9e4a04053bcc9848ed2b9719781ac9b7dd97c7749c2873f2f",
}

# 改造后权威视觉基线哈希：4 主题 × 16 状态 = 64 张
PRESET_AFTER_HASH = {
    "presets_glass_auto_only": "0c598c58eac05bbb95fcf34dc3ef41e1fbc1c07c9ae159b61c1021b621da30b1",
    "presets_glass_mixed_slots": "7f5601a284282d25654d9eab2e83990606af7f13ca841aa6f4e4dc5ec75c5c14",
    "presets_glass_all_filled": "0ba739b3d8e6e7abcc1fb29c85c03e4bee28de7e1cc2a16de90ad3601b435eab",
    "presets_glass_applied_2": "1b5ecffd16ac4526e00c442a4403883886260cf4cbe9a5db69519b88ad2418d5",
    "presets_glass_restored_auto": "a524b46757d990d9ea6b276e7bd83917b5e67ef2c4f0cd19d23a2d11e4a59942",
    "presets_glass_hover_restore_auto": "627b9ef6be1039d8fbb24ffa42589f76e212c5917830c71900448d5b11fbf9f1",
    "presets_glass_hover_save_1": "9210bb1e062c1ef3db86fabc341c46164cfa306f720adcf364b5241fd7f5551e",
    "presets_glass_hover_apply_2": "61cc2f6aedbda289503264bb75219be3c5a95bb64e59a43f98065abf1196e587",
    "presets_glass_hover_clear_1": "bfd7f0310b3d0e0ac9dc8c8a799bcf30688051ebf95db1cdd4ee2693b0ea2960",
    "presets_glass_hover_apply_empty3": "7f5601a284282d25654d9eab2e83990606af7f13ca841aa6f4e4dc5ec75c5c14",
    "presets_glass_hover_clear_empty3": "7f5601a284282d25654d9eab2e83990606af7f13ca841aa6f4e4dc5ec75c5c14",
    "presets_glass_hover_close": "5376ecbcb06a343a1d196882f9e079090795d9d029812b9b277302dd866c9bcf",
    "presets_glass_status_saved_3": "23166ce482c10b8bff77a127902b393333e4be489b4b403159ca13464923c6c5",
    "presets_glass_status_applied_5": "f2c5249779dd8d43074dfbcfc15faf3709fb1a51127bebc5c086428ccc7a9efa",
    "presets_glass_status_empty_apply_4": "359e3412315dd19a32949eb8bb88a6fd19989733eff97fb27f3c9b5341746191",
    "presets_glass_status_cleared_1": "35ce3896d5b63215a2035efbd6350ebe4521e8ba3138715a8b0455089e4a37fe",
    "presets_dark_auto_only": "32430119f03e5d980327ecb4a0b3cfeb02a92dde332531b498ed879283039f4c",
    "presets_dark_mixed_slots": "7f93e96f95c5991d6bc60f352ec63a565ddc975a12afb41d1983a9437485d20d",
    "presets_dark_all_filled": "5f510693ed7a7aef7c807885d22c1bd6babced2caa352408659512a498fd77f9",
    "presets_dark_applied_2": "70432ee4a6ccbbb726a0d844406cc0055d7f0f269ef12b762cc12ba9f0c804a9",
    "presets_dark_restored_auto": "072d2d91f7aa90070ba28ecf383596a9ac18823aaa30af395ac7f5d73077c53d",
    "presets_dark_hover_restore_auto": "bbda1f367b46c23abd5e00190b03dfb37120b0146ad7b3c8d0914371dcb64ee7",
    "presets_dark_hover_save_1": "3a4d959afba3678badc6f2480776dace8121aba8535d9eb9dcb2329aec8464c3",
    "presets_dark_hover_apply_2": "31e8642c739a15cdaeff57cf1aee27e05c4798a1007d92afd3323c8c018858a7",
    "presets_dark_hover_clear_1": "a98659fe47d57aff4f792f8f4d4bf56ed0f06304db72dd5193b228e1f20383b2",
    "presets_dark_hover_apply_empty3": "7f93e96f95c5991d6bc60f352ec63a565ddc975a12afb41d1983a9437485d20d",
    "presets_dark_hover_clear_empty3": "7f93e96f95c5991d6bc60f352ec63a565ddc975a12afb41d1983a9437485d20d",
    "presets_dark_hover_close": "0fd6e4ec515dd0b57255942b7637ee0b7e9c069239f92710575fc4bbf311599a",
    "presets_dark_status_saved_3": "48e8499ed8cf7d5a67833588a13291b7e76f0362effbd6493299ebf449d20ca6",
    "presets_dark_status_applied_5": "4e3cb80a27fcfe2a8afc042760de0a6fcbb32926349ce82e413c746c23b8d8cf",
    "presets_dark_status_empty_apply_4": "c06fe7fce407537acaa55e924f86bc689fed8c3c43659a63735afa2617855257",
    "presets_dark_status_cleared_1": "70c59888e2d600d3c74645fc45a616df11d287bf2c43d7b953a7255464a60134",
    "presets_light_auto_only": "57d713f9114ce34f2f0e1777cf725b126aa035102d179734e5670946ea54a32e",
    "presets_light_mixed_slots": "e9f585f485ab6f7f25df350e2a2f0153cf42c1ea9b436e94dee891f5447dd0d2",
    "presets_light_all_filled": "2e54d64b40531abd5189c839e2df51c77b1449466e2d803609f93cc27d90d5e3",
    "presets_light_applied_2": "0f4d862ab1162fea67956604ffa999dd679e1571d83043c7c348a2f582a96865",
    "presets_light_restored_auto": "0b9dec6110dfb4c6e26aae3a07e6087948b0d683590be0dc04a5e689f9cc1d38",
    "presets_light_hover_restore_auto": "6a821d64675e8a1d9203971d6ec4e2795b13db2294b0ad5528e7a2c7eb0ba512",
    "presets_light_hover_save_1": "5aebab7a2d5f9c9ea5d7dde1b6d1acd11ad0955a1a6e7121d529d9bbf7c8d291",
    "presets_light_hover_apply_2": "073811f054c24b83ec9be32a8852cc156bf9bd4c2d22e1189951c16e6cca147d",
    "presets_light_hover_clear_1": "4ad817d4ec9bebaec803683537692de229677c55b09d8eced9fc05aa4c037ab2",
    "presets_light_hover_apply_empty3": "e9f585f485ab6f7f25df350e2a2f0153cf42c1ea9b436e94dee891f5447dd0d2",
    "presets_light_hover_clear_empty3": "e9f585f485ab6f7f25df350e2a2f0153cf42c1ea9b436e94dee891f5447dd0d2",
    "presets_light_hover_close": "54961377eb34ba39b6a06a6df25d78736f2e063464513fac3fee4370f62eed9c",
    "presets_light_status_saved_3": "183255dd055a5519f402d7bb1db71c88d61b4631cbeac87903a72a20d43e59ec",
    "presets_light_status_applied_5": "d7cb6e5a0dd886ee7d354e6a60666c41a733028e6c781187756fa5734c2cc7bd",
    "presets_light_status_empty_apply_4": "5dcebf69b1a9042064be2b72d37023a33020b5dff68d25e0e3e5b8476e9e1ee5",
    "presets_light_status_cleared_1": "3bf0b7e8e2348fd3634d38e9c15ff1a2ce7abccc72a4219525f6bd86450dbdb2",
    "presets_custom_auto_only": "0ce9156c54ba293d17f53a37c5fb8aa9c74526fa737399e0cc52827f9764a400",
    "presets_custom_mixed_slots": "a502b36c41dec357d65c48a63b7758c1883e4702166ec58a06c84990f0680462",
    "presets_custom_all_filled": "c59e9f318872b607a3879c5ad067890a591973010272b97a9223137e1944e9c8",
    "presets_custom_applied_2": "b5027b328f1950b3430909a5fb275e8dfc6adb87df3176d9f24559b3b8dd1b23",
    "presets_custom_restored_auto": "e92ca83bfd3fd5a742b9383ca6a521e73e4a1553d12ebb19f6dffa7138ec7603",
    "presets_custom_hover_restore_auto": "ec59cec6e53f172d13ee25b70021b00b02fcfc9126cda83160dedd5ecab0f71e",
    "presets_custom_hover_save_1": "5d99b75959f64316d17cecea5f289638b669e1f513b1fca12fa68ccb82fe7c4c",
    "presets_custom_hover_apply_2": "582b2b98d89641c7fdcac6267cedfef8ca0f97c8e9ad7e94440c54303761be28",
    "presets_custom_hover_clear_1": "599e0e9f95d83eb2e89d70b400521dd45f02cf6b6a1094f00e1151641d2c9c09",
    "presets_custom_hover_apply_empty3": "a502b36c41dec357d65c48a63b7758c1883e4702166ec58a06c84990f0680462",
    "presets_custom_hover_clear_empty3": "a502b36c41dec357d65c48a63b7758c1883e4702166ec58a06c84990f0680462",
    "presets_custom_hover_close": "9ab2cdbb490e8a4f636b712da934b3cb4ba3d430112c1d2edbaafedfbde6b23a",
    "presets_custom_status_saved_3": "02c4de8f6ae6a8b58c5388ca955bd594eb8a2de6853493ad582e7025cfc1baeb",
    "presets_custom_status_applied_5": "292dd7be1f92677b5693abc404b678a472790e3676e186b2088609dc359f7cc5",
    "presets_custom_status_empty_apply_4": "bfe42fb67f91f00dddbf7cdd27c09c60e75f53ace4edb9366a41fd51918729cc",
    "presets_custom_status_cleared_1": "5baaa6719d83911de7c49639275285c4ee6e4ad5fca916fa8b437e6b731612f7",
}

# 容器像素（改造后；采样点：选中卡 193,346 / 普通卡 385,346 / 悬停卡 577,346 /
# 未填充滑轨 500,243 / 预览中心 310,146 / 渐变段 160,243 / 滑钮 254,243）
BASE_PIX = {
    "glass": {"selected_card": (49, 48, 68, 232), "normal_card": (29, 38, 53, 232),
              "hover_card": (43, 50, 66, 233), "track_unfilled": (31, 41, 54, 231),
              "preview_center": (15, 22, 52, 255), "slider_fill": (74, 170, 197, 249),
              "knob": (233, 245, 248, 254)},
    "dark": {"selected_card": (40, 35, 53, 213), "normal_card": (18, 25, 35, 212),
             "hover_card": (30, 37, 46, 214), "track_unfilled": (19, 25, 37, 211),
             "preview_center": (15, 22, 52, 255), "slider_fill": (72, 170, 196, 243),
             "knob": (233, 245, 249, 253)},
    "light": {"selected_card": (109, 108, 127, 239), "normal_card": (91, 100, 114, 239),
              "hover_card": (98, 107, 120, 240), "track_unfilled": (97, 106, 119, 239),
              "preview_center": (15, 22, 52, 255), "slider_fill": (90, 185, 211, 251),
              "knob": (235, 247, 251, 254)},
    "custom": {"selected_card": (85, 62, 108, 232), "normal_card": (66, 53, 95, 232),
               "hover_card": (76, 63, 103, 233), "track_unfilled": (71, 57, 100, 231),
               "preview_center": (15, 22, 52, 255), "slider_fill": (84, 174, 208, 249),
               "knob": (234, 245, 250, 254)},
}

# 档位容器像素（mixed_slots 状态）：自动档行 / 已保存行 / 空档位行 / 徽标 / 各按钮底板
PRESET_PIX = {
    "glass": {
        "row0_bg_bottom@218,149": (42, 62, 81, 232),
        "row1_bg_bottom@218,225": (32, 42, 57, 232),
        "row3_bg_bottom@218,377": (30, 40, 53, 231),
        "row0_badge_top@59,107": (46, 85, 106, 235),
        "row1_badge_top@59,183": (33, 44, 59, 233),
        "row3_badge_top@59,335": (29, 40, 54, 232),
        "btn_restore_bg@514,111": (43, 58, 77, 233),
        "btn_save1_bg@412,187": (33, 42, 57, 233),
        "btn_apply2_bg@472,263": (30, 39, 54, 233),
        "btn_clear1_bg@532,187": (33, 42, 57, 233),
    },
    "dark": {
        "row0_bg_bottom@218,149": (30, 48, 63, 212),
        "row1_bg_bottom@218,225": (22, 29, 38, 212),
        "row3_bg_bottom@218,377": (19, 24, 36, 210),
        "row0_badge_top@59,107": (34, 68, 85, 216),
        "row1_badge_top@59,183": (21, 29, 41, 214),
        "row3_badge_top@59,335": (19, 25, 36, 211),
        "btn_restore_bg@514,111": (32, 46, 60, 215),
        "btn_save1_bg@412,187": (21, 30, 39, 215),
        "btn_apply2_bg@472,263": (19, 27, 36, 215),
        "btn_clear1_bg@532,187": (21, 30, 39, 215),
    },
    "light": {
        "row0_bg_bottom@218,149": (101, 123, 138, 239),
        "row1_bg_bottom@218,225": (96, 105, 117, 239),
        "row3_bg_bottom@218,377": (93, 106, 118, 239),
        "row0_badge_top@59,107": (99, 133, 149, 241),
        "row1_badge_top@59,183": (92, 101, 114, 240),
        "row3_badge_top@59,335": (92, 105, 116, 239),
        "btn_restore_bg@514,111": (100, 113, 128, 240),
        "btn_save1_bg@412,187": (89, 99, 112, 240),
        "btn_apply2_bg@472,263": (88, 98, 111, 240),
        "btn_clear1_bg@532,187": (89, 99, 112, 240),
    },
    "custom": {
        "row0_bg_bottom@218,149": (79, 77, 121, 232),
        "row1_bg_bottom@218,225": (71, 58, 100, 232),
        "row3_bg_bottom@218,377": (70, 55, 98, 231),
        "row0_badge_top@59,107": (78, 93, 136, 234),
        "row1_badge_top@59,183": (71, 57, 101, 233),
        "row3_badge_top@59,335": (69, 56, 99, 232),
        "btn_restore_bg@514,111": (79, 73, 116, 233),
        "btn_save1_bg@412,187": (69, 56, 98, 233),
        "btn_apply2_bg@472,263": (67, 55, 95, 233),
        "btn_clear1_bg@532,187": (69, 56, 98, 233),
    },
}

TARGET_SHA256 = {
    "heartwidget/ui/dialogs/base_pattern_dialog.py": "010d5fec58f11fe11ff7c77e21bcb5838d00af76b6ce99b4b8300a343828ca04",
    "heartwidget/ui/dialogs/global_presets_dialog.py": "3b655ba92edb28a0f7166a55042a972d12277a5a8c2ca7f999e894024872b2db",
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
    # 功能纹样绘制模块与其他共享绘制器（必须冻结）
    "heartwidget/ui/painters/base_pattern.py": "6f17aef32b2e64b8084e6001615174f47f0610814c6f2f24b5d181f8ec30d298",
    "heartwidget/ui/painters/soundwave.py": "c4b0de832a1337fb23b0dd28576540de19ab5d9e504a199718d1867aee69ecf4",
    "heartwidget/ui/painters/header.py": "243622a965d2786f677f7aae58f1769fb4ce467df57eb85f75b1ae7aa55fa2fd",
    "heartwidget/ui/painters/acrylic.py": "df91784e1b9f8bc8b35b24048e8c26432e89828fde5b8c5a651aa82e940cf93e",
    # 全局 QSS / 主题 / 配置层（必须冻结）
    "heartwidget/ui/styles.py": "5a2f215d8277652160be149f14704fb2464c0132ad7b4204b692b01da7b2393f",
    "heartwidget/ui/theme.py": "b76c7602c6a5955dd2e7d7e1b042bf8580e1ce799fdabc2e7e3db698267cdac0",
    "heartwidget/config/world_tree.py": "7ac52bb1d994087fb37110a1405a9c2901385c34902fe38d0176ed6f76cc1612",
    "heartwidget/config/global_presets.py": "49ff9bf28821b1100203c971bb8e9e928ef1daba5db4f2cd743897e80f503302",
    "heartwidget/config/settings.py": "381dea3841414f3cfc3e9cdef60927a23b692519d5d11afc6f9f7d86f1d94da2",
    # 已验收窗口（A–J）与设置主窗（必须冻结）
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
    "heartwidget/ui/dialogs/module_settings_dialog.py": "647ae090626af7be50968fb1a0a712a3a0f04190d2a14c1c5696dd3d75013cb1",
    "heartwidget/ui/dialogs/soul_sync_dialog.py": "bb11b440ea596c70f88ab5afa5d7d61682bd32a084bc776a6879e978b2407a4f",
    "heartwidget/ui/dialogs/soundwave_dialog.py": "fecb8d5eeee7661f8b6b1e7f74bc72e37f51bcb0f52ab04cb526fb3fb46e4adb",
    "heartwidget/ui/dialogs/music_logic_dialog.py": "92dd30b4a4ee52ca1758db9c8acd94103262c5cdbc2b60803241dfd7663ef0fd",
    # 未迁移 / 被排除窗口（本阶段同样禁止修改）
    "heartwidget/ui/dialogs/jiao_zhu_dialog.py": "38286c1993189a8cea89ccc9a5b6f427d8fa2648ca880fff5a516e2c14b8a0c5",
    "heartwidget/ui/dialogs/presets_dialog.py": "809f820fc3c190dc14432f334f56133f71b8f1c883b97238825d7c43d5d14cf4",
    "heartwidget/ui/dialogs/color_picker.py": "0cd676f5a7b68f2d5dfda6a4cc3a974300e0c14cc4bf6e4bb08e236d5f6978d2",
    "heartwidget/ui/dialogs/world_tree_style_dialog.py": "e96f1a7a9ed6a67ffb7db314f562c7cf696582aa5e6e47bbe0a45f17fada7e54",
    "heartwidget/ui/dialogs/base.py": "e69926594542b9d95f55519dea95253402980e2f4af977283d63216dea367abb",
    "heartwidget/ui/dialogs/license_dialog.py": "b4c8c44357a2ed373efa7a8a75838526169f94cf7995d42d5c1a62ebeb3fc30f",
    "heartwidget/ui/main_window.py": "1779060283d6452150209b7d85a9420ed2b6346a0ae232b7bc90f31b49dceac2",
    "heartwidget/ui/spark_window.py": "fd1488321953d3e19602f285f313c65ca319fa51751278f647f4991bb97ea71a",
    "heartwidget/ui/desktop_dance_stage.py": "eb0dd9aaefb15a29dba2f5ba5e032e5fb4b4c8adbe64ec260ee891e1f04537fc",
    "heartwidget/ui/dialogs/placement.py": "b9ecb8b501f4cf09775919d5aca8c3da7b6025dc2f18368322dbc6792403bd8a",
    "heartwidget/ui/dialogs/feature_aux.py": "a5bcf83c3685e260c7e1377dff4f73b170fc5b4bc819df2edc6099c3b7f90504",
}

BASE_HIT_SHA = "70e38137b5fb64ca109923a9f254ada9903d405854f0e2d54712bff3104edc22"
PRESET_HIT_SHA = "518fdf9efc0ff2225a6e14d02f4714386af3fbf25cdfda67bd2ed7834e42c97e"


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


@pytest.fixture()
def fixed_stamp(monkeypatch):
    monkeypatch.setattr(gp_mod, "_now_text", lambda: FIXED_STAMP)


# ----------------------------------------------------------------------
# 构造与渲染辅助
# ----------------------------------------------------------------------
def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rr(r: QRectF) -> list[float]:
    return [round(float(r.x()), 3), round(float(r.y()), 3),
            round(float(r.width()), 3), round(float(r.height()), 3)]


def _make_base(style: int = 0, opacity: int = 30, hot: int = 0, *, cfg=None,
               on_changed=None) -> BasePatternSettingsDialog:
    if cfg is None:
        cfg = BgCfg()
    cfg.base_style = int(style)
    cfg.base_opacity = int(opacity)
    dlg = BasePatternSettingsDialog(None, cfg=cfg, on_changed=on_changed)
    dlg._hot_hit = int(hot)
    dlg.update()
    return dlg


def _slot_variant(idx: int) -> BgCfg:
    c = BgCfg()
    c.base_style = int(idx) % BASE_PATTERN_COUNT
    c.base_opacity = min(100, 15 + int(idx) * 13)
    c.bgstyle = int(idx) % 5
    c.fontstyle = int(idx) % 2
    return c


def _initial_cfg() -> BgCfg:
    c = BgCfg()
    c.base_style = 2
    c.base_opacity = 45
    return c


def _make_presets(tmp_path: Path, tag: str, *, filled=(), hover=None, actions=(),
                  on_changed=None, cfg_path: Path | None = None):
    """在临时目录构造 GlobalPresetsDialog；流程与视觉基线采集脚本完全一致。"""
    work = tmp_path / tag
    work.mkdir(parents=True, exist_ok=True)
    cfg = _initial_cfg()
    if cfg_path is None:
        cfg_path = work / "background.ini"
        cfg.save(cfg_path)
    else:
        cfg = BgCfg.load_or_recover(cfg_path)
    store = GlobalPresetStore.for_cfg_path(cfg_path)
    for idx in filled:
        store.save_slot(int(idx), _slot_variant(int(idx)))
    dlg = GlobalPresetsDialog(None, cfg=cfg, cfg_path=cfg_path, on_changed=on_changed)
    for action, arg in actions:
        dlg._do_action(action, arg)
    dlg._hover = hover
    dlg.update()
    return dlg, cfg, store, cfg_path


def _render_base(dlg: BasePatternSettingsDialog) -> QImage:
    img = QImage(int(bpd.MW), int(bpd.MH), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    dlg.render(p, QPoint(0, 0))
    p.end()
    return img


def _render_presets(dlg: GlobalPresetsDialog) -> QImage:
    img = QImage(int(gpd.MW), int(gpd.MH), QImage.Format_ARGB32_Premultiplied)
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


def _px_eq(img: QImage, x: int, y: int, want: tuple[int, int, int, int],
           tag: str = "", tol: int = 1) -> None:
    """比较像素。alpha<255 的预乘 QImage 反预乘存在 ±1 取整，与落盘 PNG 解码值允许 ±1 误差。"""
    got = _px(img, x, y)
    assert all(abs(int(a) - int(b)) <= tol for a, b in zip(got, want)), f"{tag} ({x},{y}): {got} != {want}"


def _stop(dlg) -> None:
    try:
        dlg.close()
    except Exception:
        pass


# 保存真实绘制函数，保证同一测试内多次 _spy_* 不会层层套娃（不会叠加拦截）
_ORIG_DRAW = {}


def _spy_panels(mod, monkeypatch) -> list[dict]:
    orig = _ORIG_DRAW.setdefault(("panels", id(mod)), mod.draw_aux_panel)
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

    monkeypatch.setattr(mod, "draw_aux_panel", spy)
    return calls


def _spy_base_pattern(monkeypatch) -> list[dict]:
    orig = _ORIG_DRAW.setdefault(("base_pattern", id(bpd)), bpd.paint_base_pattern)
    calls: list[dict] = []

    def spy(p, rect, style, opacity=1.0, **kw):
        calls.append({"rect": _rr(QRectF(rect)), "style": int(style),
                      "opacity": round(float(opacity), 4)})
        return orig(p, rect, style, opacity, **kw)

    monkeypatch.setattr(bpd, "paint_base_pattern", spy)
    return calls


def _spy_dark_base(monkeypatch) -> list[dict]:
    orig = _ORIG_DRAW.setdefault(("dark_base", id(bpd)), bpd._paint_dark_base)
    calls: list[dict] = []

    def spy(p, r, alpha=255):
        calls.append({"rect": _rr(QRectF(r)), "alpha": int(alpha)})
        return orig(p, r, alpha)

    monkeypatch.setattr(bpd, "_paint_dark_base", spy)
    return calls


def _trace_texts(mod, dlg, w: float, h: float) -> list[dict]:
    img = QImage(int(w), int(h), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    records: list[dict] = []
    orig = mod.draw_text

    def spy(p, rect, text, px_size, color, **kw):
        col = color.getRgb() if isinstance(color, QColor) else None
        records.append({
            "text": str(text), "rect": _rr(QRectF(rect)), "px": px_size,
            "color": list(col) if col is not None else None,
            "bold": bool(kw.get("bold", False)),
        })
        return orig(p, rect, text, px_size, color, **kw)

    mod.draw_text = spy
    try:
        dlg.render(painter, QPoint(0, 0))
    finally:
        mod.draw_text = orig
        painter.end()
    return records


def _send_mouse_move(widget, pos: QPoint) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        ev = QMouseEvent(QEvent.MouseMove, QPointF(pos), Qt.NoButton, Qt.NoButton, Qt.NoModifier)
    QApplication.sendEvent(widget, ev)


def _base_hit_key(dlg: BasePatternSettingsDialog, pos: QPointF) -> str | None:
    hh = dlg._hit_test(pos)
    if hh == 99:
        return "close"
    if hh == 2:
        return "slider"
    if 10 <= hh < 10 + BASE_PATTERN_COUNT:
        return f"card{hh - 10}"
    if pos.y() < 44.0:
        return "drag"
    return None


def _base_hit_sha(dlg: BasePatternSettingsDialog, step: int = 4) -> str:
    digest = hashlib.sha256()
    labels: dict[str, int] = {}
    for y in range(0, int(bpd.MH), step):
        for x in range(0, int(bpd.MW), step):
            key = _base_hit_key(dlg, QPointF(float(x), float(y)))
            if key:
                labels[key] = labels.get(key, 0) + 1
                digest.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        digest.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return digest.hexdigest()


def _preset_hit_key(dlg: GlobalPresetsDialog, pos: QPointF) -> str | None:
    hit = dlg._hit_test(pos)
    if hit is None:
        return "drag" if pos.y() < 44.0 else None
    return f"{hit[0]}:{hit[1]}"


def _preset_hit_sha(dlg: GlobalPresetsDialog, step: int = 4) -> str:
    digest = hashlib.sha256()
    labels: dict[str, int] = {}
    for y in range(0, int(gpd.MH), step):
        for x in range(0, int(gpd.MW), step):
            key = _preset_hit_key(dlg, QPointF(float(x), float(y)))
            if key:
                labels[key] = labels.get(key, 0) + 1
                digest.update(f"{x},{y}:{key}\n".encode("ascii"))
    for key in sorted(labels):
        digest.update(f"#{key}={labels[key]}\n".encode("utf-8"))
    return digest.hexdigest()


def _badge_rect(i: int) -> QRectF:
    r = gpd.slot_rect(i)
    return QRectF(r.x() + 14.0, r.y() + 17.0, 34.0, 34.0)


# ----------------------------------------------------------------------
# 1. 真实路径 / 类 / 调用关系
# ----------------------------------------------------------------------
def test_real_paths_classes_and_call_sites():
    assert Path(bpd.__file__).resolve() == ROOT / "heartwidget/ui/dialogs/base_pattern_dialog.py"
    assert Path(gpd.__file__).resolve() == ROOT / "heartwidget/ui/dialogs/global_presets_dialog.py"
    assert BasePatternSettingsDialog.__name__ == "BasePatternSettingsDialog"
    assert GlobalPresetsDialog.__name__ == "GlobalPresetsDialog"
    assert issubclass(BasePatternSettingsDialog, QDialog)
    assert issubclass(GlobalPresetsDialog, QDialog)
    assert bpd.BasePatternSettingsDialog is BasePatternSettingsDialog
    assert gpd.GlobalPresetsDialog is GlobalPresetsDialog
    assert BasePatternSettingsDialog.__module__ == "heartwidget.ui.dialogs.base_pattern_dialog"
    assert GlobalPresetsDialog.__module__ == "heartwidget.ui.dialogs.global_presets_dialog"

    sd_src = (ROOT / "heartwidget/ui/dialogs/settings_dialog.py").read_text(encoding="utf-8")
    assert "from .base_pattern_dialog import BasePatternSettingsDialog" in sd_src
    assert "dlg = BasePatternSettingsDialog(" in sd_src
    assert "from .global_presets_dialog import GlobalPresetsDialog" in sd_src
    assert "dlg = GlobalPresetsDialog(" in sd_src
    assert "cfg_path=self._cfg_path" in sd_src

    b_src = Path(bpd.__file__).read_text(encoding="utf-8")
    g_src = Path(gpd.__file__).read_text(encoding="utf-8")
    for src in (b_src, g_src):
        # 外壳继续走现有 begin_hud_dialog / end_hud_dialog（不重构窗口基类）
        assert "from .hud_shell import begin_hud_dialog, end_hud_dialog" in src
        assert "begin_hud_dialog(p, self, MW, MH, scope=\"settings\")" in src
        assert "end_hud_dialog(p, cfg, synced, MW, MH, scope=\"settings\"" in src
        assert "scope=\"panel\"" not in src
    # 共享功能纹样绘制模块只读调用，不拥有纹样/配置实现
    assert "from ..painters.base_pattern import BASE_PATTERN_COUNT, base_pattern_name, paint_base_pattern" in b_src
    assert "paint_base_pattern(p, pr, cur, op_pct / 100.0)" in b_src
    assert "paint_base_pattern(p, mini, i, max(0.90, op_pct / 100.0))" in b_src
    assert "cfg.base_style" in b_src and "cfg.base_opacity" in b_src
    assert "GlobalPresetStore.for_cfg_path(cfg_path)" in g_src
    assert "BgCfg.load_or_recover(cfg_path)" in g_src
    assert "cfg.copy_from(snapshot.clone())" in g_src


# ----------------------------------------------------------------------
# 2. 架构：单一 Token 体系、冻结文件与全局 QSS 未修改
# ----------------------------------------------------------------------
def test_single_theme_and_token_architecture_and_frozen_files():
    b_src = inspect.getsource(bpd)
    g_src = inspect.getsource(gpd)
    for src in (b_src, g_src):
        assert "from ..aux_theme import current_tokens, draw_aux_panel" in src
        assert "AuxThemeManager(" not in src
        assert "build_aux_tokens" not in src
        assert "class AuxVisualTokens" not in src
        assert "class AuxThemeManager" not in src
        assert "setStyleSheet" not in src
        assert "DIALOG_QSS" not in src
    assert bpd.current_tokens is aux_theme.current_tokens
    assert bpd.draw_aux_panel is aux_theme.draw_aux_panel
    assert gpd.current_tokens is aux_theme.current_tokens
    assert gpd.draw_aux_panel is aux_theme.draw_aux_panel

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
# 3. BasePatternSettingsDialog：卡片 / 滑轨 Token 接入与内容保护
# ----------------------------------------------------------------------
def test_base_pattern_cards_and_track_use_tokens(qapp, isolated_manager, monkeypatch):
    panels = _spy_panels(bpd, monkeypatch)
    patterns = _spy_base_pattern(monkeypatch)
    darks = _spy_dark_base(monkeypatch)
    dlg = _make_base(style=2, opacity=65, hot=13)
    try:
        _ = _render_base(dlg)
    finally:
        _stop(dlg)

    # 7 次 Token 绘制：1 条滑轨底板 + 6 张样式卡外框，全部使用当前 Token
    assert len(panels) == 7
    track, cards = panels[0], panels[1:]
    assert track["role"] == "muted"
    assert _rr(track["rect"]) == [140.0, 240.0, 380.0, 6.0]
    assert track["radius"] == 3.0
    assert track["selected"] is False and track["hover"] is False and track["disabled"] is False
    assert track["tokens"] is current_tokens()

    assert [c["role"] for c in cards] == ["card"] * BASE_PATTERN_COUNT
    assert [_rr(c["rect"]) for c in cards] == [_rr(bpd.card_rect(i)) for i in range(BASE_PATTERN_COUNT)]
    assert [c["radius"] for c in cards] == [11.0] * BASE_PATTERN_COUNT
    assert [(c["selected"], c["hover"], c["disabled"]) for c in cards] == [
        (False, False, False), (False, False, False), (True, False, False),
        (False, True, False), (False, False, False), (False, False, False),
    ]
    assert all(c["tokens"] is current_tokens() for c in cards)
    assert all(c["accent"] is None and c["border"] is True and c["glow"] is False for c in cards)

    # paint_base_pattern 调用轨迹不变：大预览 1 次 + 卡片缩略 6 次，参数完全一致
    assert len(patterns) == 1 + BASE_PATTERN_COUNT
    assert patterns[0] == {"rect": _rr(bpd.preview_rect()), "style": 2, "opacity": 0.65}
    assert patterns[1:] == [
        {"rect": _rr(QRectF(r.x() + 4.0, r.y() + 4.0, r.width() - 8.0, r.height() - 26.0)),
         "style": i, "opacity": 0.90}
        for i, r in enumerate(bpd.card_rect(i) for i in range(BASE_PATTERN_COUNT))
    ]
    # 大预览 _paint_dark_base(p, pr) 保持原样；卡内深色底板已由 card Token 取代
    assert darks == [{"rect": _rr(bpd.preview_rect()), "alpha": 255}]


def test_base_pattern_selected_hover_states(qapp, isolated_manager, monkeypatch):
    # 选中卡忽略 hover：hover 在选中卡上与原选中态逐字节一致（与改造前一致）
    d_sel = _make_base(style=5, opacity=30, hot=0)
    d_sel_hot = _make_base(style=5, opacity=30, hot=15)
    d_hover = _make_base(style=0, opacity=30, hot=12)
    try:
        assert _digest(_render_base(d_sel)) == BASE_AFTER_HASH["base_glass_style5_op30"]
        assert _digest(_render_base(d_sel_hot)) == BASE_AFTER_HASH["base_glass_hover_selected_card5"]
        assert _digest(_render_base(d_hover)) == BASE_AFTER_HASH["base_glass_hover_card2"]
    finally:
        _stop(d_sel)
        _stop(d_sel_hot)
        _stop(d_hover)

    # hover 卡 / 普通卡 / 选中卡三者容器像素互不相同，悬停态确实来自 hover Token
    img_hover = None
    d_h = _make_base(style=0, opacity=30, hot=12)
    d_n = _make_base(style=0, opacity=30, hot=0)
    try:
        img_hover = _render_base(d_h)
        img_n = _render_base(d_n)
    finally:
        _stop(d_h)
        _stop(d_n)
    g = BASE_PIX["glass"]
    # 采样点说明：card0 右下角 (193,346) / card1 右下角 (385,346) / card2 右下角 (577,346)；
    # 卡片底板为半透明 Token，叠加在半透明外壳表面上，card1 与 card2 采样点存在 1~2 级固有差异。
    assert _px(img_n, 193, 346) == g["selected_card"]       # card0 选中
    assert _px(img_n, 385, 346) == g["normal_card"]         # card1 普通
    _px_eq(img_n, 577, 346, (31, 40, 55, 232), "card2 normal")
    _px_eq(img_hover, 577, 346, g["hover_card"], "card2 hover")
    # 悬停开关只改被悬停的那一张卡
    assert _px(img_hover, 193, 346) == g["selected_card"]
    assert _px(img_hover, 385, 346) == g["normal_card"]
    # 悬停态与普通态在 card2 采样点确实不同（hover Token 生效）
    assert _px(img_hover, 577, 346) != _px(img_n, 577, 346)


def test_base_pattern_texts_and_semantic_colors_preserved(qapp, isolated_manager):
    dlg = _make_base(style=3, opacity=65)
    try:
        texts = _trace_texts(bpd, dlg, bpd.MW, bpd.MH)
    finally:
        _stop(dlg)
    by_text = {}
    for rec in texts:
        by_text.setdefault(rec["text"], []).append(rec)
    assert "HOLO // BASEPATTERN" in by_text
    assert by_text["HOLO // BASEPATTERN"][0]["color"] == [134, 156, 192, 255]
    assert "当前：菱形晶格 · 不透明度 65%" in by_text
    assert by_text["当前：菱形晶格 · 不透明度 65%"][0]["color"] == [142, 174, 208, 255]
    assert "不透明度" in by_text
    assert by_text["不透明度"][0]["color"] == [210, 226, 246, 255]
    assert "65%" in by_text
    assert by_text["65%"][0]["color"] == [190, 244, 255, 255]
    # 6 张样式名称：选中项 (3) 高亮加粗，其余常规色
    for i in range(BASE_PATTERN_COUNT):
        recs = by_text.get(base_pattern_name(i)) or []
        assert len(recs) == 1, base_pattern_name(i)
        rec = recs[0]
        if i == 3:
            assert rec["color"] == [238, 248, 255, 255] and rec["bold"] is True
        else:
            assert rec["color"] == [176, 200, 230, 255] and rec["bold"] is False
        assert rec["rect"] == _rr(QRectF(bpd.card_rect(i).x() + 11.0,
                                          bpd.card_rect(i).bottom() - 22.0,
                                          bpd.card_rect(i).width() - 36.0, 18.0))

    # 语义色与功能内容绘制常量仍在源码中
    src = Path(bpd.__file__).read_text(encoding="utf-8")
    assert "rgb(56, 232, 255, 60)" in src and "rgb(125, 249, 255, 245)" in src       # 选中角标
    assert "rgb(56, 232, 255, 190)" in src and "rgb(244, 114, 182, 180)" in src      # 滑轨渐变
    assert "QPen(rgb(255, 255, 255, 26), 0.8)" in src                                 # 渐变条/滑钮描边
    assert "rgb(240, 252, 255, 244)" in src and "rgb(56, 232, 255, 34)" in src       # 滑钮
    assert "QPen(rgb(255, 255, 255, 30), 1.0)" in src                                 # 大预览描边
    assert "_paint_dark_base(p, pr)" in src
    assert "rgb(8, 16, 36, alpha)" in src and "rgb(15, 22, 52, alpha)" in src


# ----------------------------------------------------------------------
# 4. GlobalPresetsDialog：档位卡 / 徽标 / 按钮 Token 接入
# ----------------------------------------------------------------------
def _expected_preset_panels(filled, *, hover=None, last_applied=-1):
    """按绘制顺序给出期望的 draw_aux_panel 调用结构（行卡、徽标、按钮）。"""
    exp = []
    filled = set(int(i) for i in filled)
    for i in range(0, MANUAL_SLOT_COUNT + 1):
        is_auto = i == AUTO_SLOT
        active = is_auto or last_applied == i
        exists = is_auto or i in filled
        exp.append({"kind": f"row{i}", "role": "card", "rect": _rr(gpd.slot_rect(i)),
                    "radius": 11.0, "selected": active, "hover": False,
                    "disabled": (not active and not exists),
                    "accent": [56, 232, 255, 255] if is_auto else None})
        exp.append({"kind": f"badge{i}", "role": "muted", "rect": _rr(_badge_rect(i)),
                    "radius": 9.0, "selected": is_auto, "hover": False,
                    "disabled": (not is_auto and not exists),
                    "accent": [56, 232, 255, 255] if is_auto else None})
        if is_auto:
            exp.append({"kind": "restore", "role": "card", "rect": _rr(gpd.restore_rect()),
                        "radius": 7.0, "selected": False,
                        "hover": hover == ("restore_auto", AUTO_SLOT),
                        "disabled": False, "accent": None})
        else:
            exp.append({"kind": f"save{i}", "role": "card", "rect": _rr(gpd.save_rect(i)),
                        "radius": 7.0, "selected": False,
                        "hover": hover == ("save", i), "disabled": False, "accent": None})
            exp.append({"kind": f"apply{i}", "role": "card", "rect": _rr(gpd.apply_rect(i)),
                        "radius": 7.0, "selected": False,
                        "hover": bool(exists and hover == ("apply", i)),
                        "disabled": not exists, "accent": None})
            exp.append({"kind": f"clear{i}", "role": "card", "rect": _rr(gpd.clear_rect(i)),
                        "radius": 7.0, "selected": False,
                        "hover": bool(exists and hover == ("clear", i)),
                        "disabled": not exists, "accent": None})
    return exp


def _assert_panels(panels: list[dict], expected: list[dict]) -> None:
    assert len(panels) == len(expected), (len(panels), len(expected))
    for got, exp in zip(panels, expected):
        assert got["role"] == exp["role"], exp["kind"]
        assert _rr(got["rect"]) == exp["rect"], exp["kind"]
        assert got["radius"] == exp["radius"], exp["kind"]
        assert got["selected"] is exp["selected"], exp["kind"]
        assert got["hover"] is exp["hover"], exp["kind"]
        assert got["disabled"] is exp["disabled"], exp["kind"]
        assert got["accent"] == exp["accent"], exp["kind"]
        assert got["border"] is True and got["glow"] is False, exp["kind"]
        assert got["tokens"] is current_tokens(), exp["kind"]


def test_global_presets_rows_badges_buttons_use_tokens(qapp, isolated_manager, fixed_stamp, tmp_path, monkeypatch):
    # mixed_slots：0(自动) + 1/2/5 已保存，3/4 空档位
    panels = _spy_panels(gpd, monkeypatch)
    dlg, _cfg, _store, _cp = _make_presets(tmp_path, "spy_mixed", filled=(1, 2, 5))
    try:
        _ = _render_presets(dlg)
    finally:
        _stop(dlg)
    assert len(panels) == 28
    _assert_panels(panels, _expected_preset_panels((1, 2, 5)))

    # applied_2：最近应用的第 2 档与自动档同为 selected
    panels2 = _spy_panels(gpd, monkeypatch)
    dlg, _cfg, _store, _cp = _make_presets(tmp_path, "spy_applied", filled=(1, 2, 5),
                                           actions=(("apply", 2),))
    try:
        _ = _render_presets(dlg)
    finally:
        _stop(dlg)
    _assert_panels(panels2, _expected_preset_panels((1, 2, 5), last_applied=2))
    row_sel = [p["selected"] for p in panels2 if p["role"] == "card" and p["radius"] == 11.0]
    assert row_sel == [True, False, True, False, False, False]
    badge_sel = [p["selected"] for p in panels2 if p["role"] == "muted"]
    assert badge_sel == [True, False, False, False, False, False]   # 仅自动档徽标保留青色 selected

    # 悬停态：只有被悬停按钮 hover=True
    for tag, hover, idx_kind in (
        ("hover_save_1", ("save", 1), "save1"),
        ("hover_apply_2", ("apply", 2), "apply2"),
        ("hover_clear_1", ("clear", 1), "clear1"),
        ("hover_restore_auto", ("restore_auto", 0), "restore"),
    ):
        panels_h = _spy_panels(gpd, monkeypatch)
        dlg, _cfg, _store, _cp = _make_presets(tmp_path, f"spy_{tag}", filled=(1, 2, 5), hover=hover)
        try:
            _ = _render_presets(dlg)
        finally:
            _stop(dlg)
        exp = _expected_preset_panels((1, 2, 5), hover=hover)
        _assert_panels(panels_h, exp)
        assert [e["kind"] for e in exp if e["hover"]] == [idx_kind]

    # 禁用按钮（空档位的应用/清空）即使被悬停也不进入 hover 态
    panels_d = _spy_panels(gpd, monkeypatch)
    dlg, _cfg, _store, _cp = _make_presets(tmp_path, "spy_hover_empty", filled=(1, 2, 5),
                                           hover=("apply", 3))
    try:
        img_hover_empty = _render_presets(dlg)
    finally:
        _stop(dlg)
    _assert_panels(panels_d, _expected_preset_panels((1, 2, 5)))
    assert not any(p["hover"] for p in panels_d)

    # 仅自动档：1~5 档全部为 disabled，0 档 selected
    panels_auto = _spy_panels(gpd, monkeypatch)
    dlg_auto, _c, _s, _p = _make_presets(tmp_path, "spy_auto_only")
    try:
        _ = _render_presets(dlg_auto)
    finally:
        _stop(dlg_auto)
    _assert_panels(panels_auto, _expected_preset_panels(()))
    auto_rows = [p for p in panels_auto if p["radius"] == 11.0]
    assert [p["disabled"] for p in auto_rows] == [False, True, True, True, True, True]

    # 关闭按钮悬停只影响外壳关闭按钮本身，不改变任何容器底板 Token 调用（与 mixed_slots 完全一致）
    panels_c = _spy_panels(gpd, monkeypatch)
    dlg_c, _c, _s, _p = _make_presets(tmp_path, "spy_close", filled=(1, 2, 5),
                                      hover=("close", None))
    try:
        img_c = _render_presets(dlg_c)
    finally:
        _stop(dlg_c)
    _assert_panels(panels_c, _expected_preset_panels((1, 2, 5)))
    assert _digest(img_c) == PRESET_AFTER_HASH["presets_glass_hover_close"]


# ----------------------------------------------------------------------
# 5. 四主题渲染：容器像素随 Token 变化，预览 / 语义色保持
# ----------------------------------------------------------------------
def test_base_pattern_four_themes_container_pixels(qapp, isolated_manager):
    seen = {k: set() for k in ("selected_card", "normal_card", "hover_card", "track_unfilled")}
    for theme in ("glass", "dark", "light", "custom"):
        isolated_manager.preview(THEME_CONFIGS[theme])
        d = _make_base(style=0, opacity=30)
        dh = _make_base(style=0, opacity=30, hot=12)
        try:
            img = _render_base(d)
            img_h = _render_base(dh)
        finally:
            _stop(d)
            _stop(dh)
        exp = BASE_PIX[theme]
        assert _digest(img) == BASE_AFTER_HASH[f"base_{theme}_style0_op30"], theme
        assert _digest(img_h) == BASE_AFTER_HASH[f"base_{theme}_hover_card2"], theme
        _px_eq(img, 193, 346, exp["selected_card"], f"{theme}:selected_card")
        _px_eq(img, 385, 346, exp["normal_card"], f"{theme}:normal_card")
        _px_eq(img_h, 577, 346, exp["hover_card"], f"{theme}:hover_card")
        _px_eq(img, 500, 243, exp["track_unfilled"], f"{theme}:track_unfilled")
        _px_eq(img, 310, 146, exp["preview_center"], f"{theme}:preview_center")
        _px_eq(img, 160, 243, exp["slider_fill"], f"{theme}:slider_fill")
        _px_eq(img, 254, 243, exp["knob"], f"{theme}:knob")
        assert exp["preview_center"] == (15, 22, 52, 255)   # 大预览底板与主题无关（内容保护）
        for k in seen:
            seen[k].add(exp[k])
    # 四种主题下容器颜色确实不同
    for k, colors in seen.items():
        assert len(colors) == 4, k
    isolated_manager.cancel_preview()


def test_global_presets_four_themes_container_pixels(qapp, isolated_manager, fixed_stamp, tmp_path):
    seen = {k: set() for k in ("row0", "row1", "row3", "badge0", "restore", "save1")}
    for theme in ("glass", "dark", "light", "custom"):
        isolated_manager.preview(THEME_CONFIGS[theme])
        dlg, _cfg, _store, _cp = _make_presets(tmp_path, f"pix_{theme}", filled=(1, 2, 5))
        try:
            img = _render_presets(dlg)
        finally:
            _stop(dlg)
        exp = PRESET_PIX[theme]
        assert _digest(img) == PRESET_AFTER_HASH[f"presets_{theme}_mixed_slots"], theme
        for key, want in exp.items():
            _name, coord = key.split("@")
            x, y = (int(v) for v in coord.split(","))
            _px_eq(img, x, y, want, f"{theme}:{key}")
        seen["row0"].add(exp["row0_bg_bottom@218,149"])
        seen["row1"].add(exp["row1_bg_bottom@218,225"])
        seen["row3"].add(exp["row3_bg_bottom@218,377"])
        seen["badge0"].add(exp["row0_badge_top@59,107"])
        seen["restore"].add(exp["btn_restore_bg@514,111"])
        seen["save1"].add(exp["btn_save1_bg@412,187"])
    for k, colors in seen.items():
        assert len(colors) == 4, k
    isolated_manager.cancel_preview()


def test_base_pattern_full_after_image_hashes(qapp, isolated_manager):
    mismatches = []
    for theme in ("glass", "dark", "light", "custom"):
        isolated_manager.preview(THEME_CONFIGS[theme])
        for state, kw in BASE_STATES:
            dlg = _make_base(**kw)
            try:
                dig = _digest(_render_base(dlg))
            finally:
                _stop(dlg)
            name = f"base_{theme}_{state}"
            if dig != BASE_AFTER_HASH[name]:
                mismatches.append((name, dig, BASE_AFTER_HASH[name]))
    isolated_manager.cancel_preview()
    assert mismatches == []


def test_global_presets_full_after_image_hashes(qapp, isolated_manager, fixed_stamp, tmp_path):
    mismatches = []
    for theme in ("glass", "dark", "light", "custom"):
        isolated_manager.preview(THEME_CONFIGS[theme])
        for state, kw in PRESET_STATES:
            dlg, _cfg, _store, _cp = _make_presets(tmp_path, f"hash_{theme}_{state}", **kw)
            try:
                dig = _digest(_render_presets(dlg))
            finally:
                _stop(dlg)
            name = f"presets_{theme}_{state}"
            if dig != PRESET_AFTER_HASH[name]:
                mismatches.append((name, dig, PRESET_AFTER_HASH[name]))
    isolated_manager.cancel_preview()
    assert mismatches == []


def test_global_presets_semantic_colors_and_texts_preserved(qapp, isolated_manager, fixed_stamp, tmp_path):
    dlg, _cfg, _store, _cp = _make_presets(tmp_path, "semantic", filled=(1, 2, 5))
    try:
        img = _render_presets(dlg)
        texts = _trace_texts(gpd, dlg, gpd.MW, gpd.MH)
    finally:
        _stop(dlg)

    by_text = {}
    for rec in texts:
        by_text.setdefault(rec["text"], []).append(rec)
    # 自动档青色语义
    assert by_text["0 档 · 自动保存"][0]["color"] == [150, 244, 255, 255]
    assert by_text["0 档 · 自动保存"][0]["bold"] is True
    assert by_text["1 档 · 整体预设"][0]["color"] == [238, 250, 255, 255]
    assert by_text["3 档 · 空预设"][0]["color"] == [146, 168, 198, 255]
    assert by_text["0 档 · 自动保存"][0]["rect"] == _rr(QRectF(28.0 + 62.0, 86.0 + 7.0, 404.0 - 90.0 - 10.0, 20.0))
    # 徽标编号：自动档青色 / 已保存亮色 / 空档位灰蓝
    assert by_text["0"][0]["color"] == [150, 240, 255, 255]
    assert by_text["1"][0]["color"] == [232, 248, 255, 255]
    assert by_text["3"][0]["color"] == [140, 160, 190, 255]
    assert [by_text[str(i)][0]["rect"] for i in range(0, 6)] == [_rr(_badge_rect(i)) for i in range(0, 6)]
    # 四个操作按钮文字
    assert by_text["恢复"][0]["rect"] == _rr(gpd.restore_rect())
    assert by_text["保存"][0]["rect"] == _rr(gpd.save_rect(1))
    assert by_text["应用"][0]["rect"] == _rr(gpd.apply_rect(1))
    assert by_text["清空"][0]["rect"] == _rr(gpd.clear_rect(1))
    assert by_text["恢复"][0]["color"] == [206, 222, 242, 255]
    assert by_text["保存"][0]["color"] == [206, 222, 242, 255]
    # 空档位的应用 / 清空文字为禁用色
    empty_apply = [r for r in by_text["应用"] if r["rect"] == _rr(gpd.apply_rect(3))]
    assert empty_apply and empty_apply[0]["color"] == [104, 122, 150, 255]
    empty_clear = [r for r in by_text["清空"] if r["rect"] == _rr(gpd.clear_rect(3))]
    assert empty_clear and empty_clear[0]["color"] == [104, 122, 150, 255]

    # 语义色描边保留（glass mixed_slots 边框像素）：保存/恢复 青，清空 粉，自动档行/徽标 青
    _px_eq(img, 431, 183, (51, 79, 98, 238), "save1 edge")        # 保存(1) 青色描边
    _px_eq(img, 542, 107, (60, 92, 113, 238), "restore edge")     # 恢复 青色描边
    _px_eq(img, 551, 183, (69, 56, 82, 237), "clear1 edge")       # 清空(1) 危险粉色描边
    _px_eq(img, 310, 86, (57, 101, 119, 237), "auto row edge")    # 自动档行 青色描边
    _px_eq(img, 59, 103, (59, 119, 139, 240), "auto badge edge")  # 自动档徽标 青色描边
    _px_eq(img, 310, 162, (38, 48, 65, 233), "filled row edge")   # 已保存行 card 描边
    _px_eq(img, 310, 314, (31, 43, 56, 231), "empty row edge")    # 空档位行 弱化描边
    # 清空按钮描边 R>G（粉） / 保存按钮描边 B>R（青）
    r, g, b, _a = _px(img, 551, 183)
    assert r > g
    r, g, b, _a = _px(img, 431, 183)
    assert b > r and g > r

    src = Path(gpd.__file__).read_text(encoding="utf-8")
    assert "_ACCENT_A = rgb(56, 232, 255)" in src
    assert "_ACCENT_B = rgb(244, 114, 182)" in src
    assert "QPen(rgb(120, 232, 255, 132 if hot else 86), 1.0)" in src
    assert "QPen(rgb(244, 114, 182, 128 if hot else 72), 1.0)" in src
    assert "rgb(248, 252, 255)" in src and "rgb(236, 190, 218)" in src
    assert "rgb(150, 244, 255)" in src and "rgb(238, 250, 255)" in src and "rgb(146, 168, 198)" in src
    assert "rgb(150, 240, 255)" in src and "rgb(232, 248, 255)" in src and "rgb(140, 160, 190)" in src


# ----------------------------------------------------------------------
# 6. preview / commit / cancel_preview：实时预览、继承、windowOpacity
# ----------------------------------------------------------------------
def test_preview_commit_cancel_live_refresh_and_inheritance(qapp, isolated_manager, fixed_stamp, tmp_path):
    mgr = isolated_manager
    base = _make_base(style=0, opacity=30)
    presets, _cfg, _store, _cp = _make_presets(tmp_path, "live", filled=(1, 2, 5))
    try:
        base.show()
        presets.show()
        qapp.processEvents()
        assert is_aux_window(base) and is_aux_window(presets)
        mgr.register_window(base)
        mgr.register_window(presets)
        assert mgr.window_count() >= 2
        assert base.windowOpacity() == 1.0 and presets.windowOpacity() == 1.0

        # 初始默认玻璃
        assert _px(_render_base(base), 193, 346) == BASE_PIX["glass"]["selected_card"]
        assert _px(_render_presets(presets), 218, 149) == PRESET_PIX["glass"]["row0_bg_bottom@218,149"]

        # preview 实时预览：已打开窗口刷新并读取新 Token
        changed_count = {"n": 0}
        mgr.changed.connect(lambda: changed_count.__setitem__("n", changed_count["n"] + 1))
        mgr.preview(THEME_CONFIGS["light"])
        qapp.processEvents()
        assert mgr.preview_active is True
        assert changed_count["n"] >= 1
        assert _px(_render_base(base), 193, 346) == BASE_PIX["light"]["selected_card"]
        assert _px(_render_presets(presets), 218, 149) == PRESET_PIX["light"]["row0_bg_bottom@218,149"]
        assert base.windowOpacity() == 1.0 and presets.windowOpacity() == 1.0

        # commit 提交
        mgr.commit()
        assert mgr.preview_active is False
        assert mgr.config.style == "light"
        assert AuxAppearanceStore(mgr.store.path).load().style == "light"
        assert _px(_render_base(base), 193, 346) == BASE_PIX["light"]["selected_card"]
        assert presets.windowOpacity() == 1.0

        # 新窗口继承当前有效主题
        base_new = _make_base(style=0, opacity=30)
        presets_new, _c, _s, _p = _make_presets(tmp_path, "live_new", filled=(1, 2, 5))
        try:
            assert _px(_render_base(base_new), 193, 346) == BASE_PIX["light"]["selected_card"]
            assert _px(_render_presets(presets_new), 218, 149) == PRESET_PIX["light"]["row0_bg_bottom@218,149"]
            assert base_new.windowOpacity() == 1.0 and presets_new.windowOpacity() == 1.0
        finally:
            _stop(base_new)
            _stop(presets_new)

        # cancel_preview 回滚到已提交的 light，不写盘
        mgr.preview(THEME_CONFIGS["custom"])
        qapp.processEvents()
        assert _px(_render_base(base), 193, 346) == BASE_PIX["custom"]["selected_card"]
        assert _px(_render_presets(presets), 218, 149) == PRESET_PIX["custom"]["row0_bg_bottom@218,149"]
        mgr.cancel_preview()
        qapp.processEvents()
        assert mgr.preview_active is False
        assert mgr.config.style == "light"
        assert AuxAppearanceStore(mgr.store.path).load().style == "light"
        assert _px(_render_base(base), 193, 346) == BASE_PIX["light"]["selected_card"]
        assert _px(_render_presets(presets), 218, 149) == PRESET_PIX["light"]["row0_bg_bottom@218,149"]
        assert base.windowOpacity() == 1.0 and presets.windowOpacity() == 1.0
    finally:
        _stop(base)
        _stop(presets)


# ----------------------------------------------------------------------
# 7. 布局、尺寸、命中热区不变
# ----------------------------------------------------------------------
def test_layout_sizes_opacity_and_hit_regions_unchanged(qapp, isolated_manager):
    assert (bpd.MW, bpd.MH) == (620.0, 520.0)
    assert _rr(bpd.close_rect()) == [570.0, 16.0, 28.0, 28.0]
    assert _rr(bpd.preview_rect()) == [28.0, 76.0, 564.0, 140.0]
    assert _rr(bpd.slider_hit_rect()) == [28.0, 222.0, 564.0, 36.0]
    assert _rr(bpd.slider_track_rect()) == [140.0, 240.0, 380.0, 6.0]
    assert [_rr(bpd.card_rect(i)) for i in range(BASE_PATTERN_COUNT)] == [
        [28.0, 266.0, 180.0, 92.0], [220.0, 266.0, 180.0, 92.0], [412.0, 266.0, 180.0, 92.0],
        [28.0, 368.0, 180.0, 92.0], [220.0, 368.0, 180.0, 92.0], [412.0, 368.0, 180.0, 92.0],
    ]
    assert (bpd._CARD_W, bpd._CARD_H, bpd._CARD_GX, bpd._CARD_GY) == (180.0, 92.0, 12.0, 10.0)
    assert [base_pattern_name(i) for i in range(BASE_PATTERN_COUNT)] == [
        "蜂巢网格", "赛博方格", "电路蚀刻", "菱形晶格", "点阵光幕", "等高波纹"]

    base = _make_base(style=0, opacity=30)
    try:
        assert (base.width(), base.height()) == (620, 520)
        assert (base.minimumWidth(), base.minimumHeight()) == (620, 520)
        assert (base.maximumWidth(), base.maximumHeight()) == (620, 520)
        assert base.windowTitle() == "底色样式设置"
        assert base.windowOpacity() == 1.0
        assert base.testAttribute(Qt.WA_TranslucentBackground) is True
        assert base._hit_test(bpd.close_rect().center()) == 99
        assert base._hit_test(bpd.slider_hit_rect().center()) == 2
        assert base._hit_test(QPointF(30.0, 243.0)) == 2
        for i in range(BASE_PATTERN_COUNT):
            assert base._hit_test(bpd.card_rect(i).center()) == 10 + i
        assert base._hit_test(QPointF(100.0, 20.0)) == 0
        assert base._hit_test(QPointF(300.0, 250.0)) == 2
        assert base._hit_test(QPointF(610.0, 510.0)) == 0
        assert _base_hit_sha(base) == BASE_HIT_SHA
    finally:
        _stop(base)

    assert (gpd.MW, gpd.MH) == (620.0, 620.0)
    assert _rr(gpd.close_rect()) == [570.0, 16.0, 28.0, 28.0]
    assert [_rr(gpd.slot_rect(i)) for i in range(0, MANUAL_SLOT_COUNT + 1)] == [
        [28.0, 86.0, 564.0, 68.0], [28.0, 162.0, 564.0, 68.0], [28.0, 238.0, 564.0, 68.0],
        [28.0, 314.0, 564.0, 68.0], [28.0, 390.0, 564.0, 68.0], [28.0, 466.0, 564.0, 68.0],
    ]
    assert _rr(gpd.restore_rect()) == [506.0, 107.0, 72.0, 26.0]
    assert [_rr(gpd.save_rect(i)) for i in range(1, MANUAL_SLOT_COUNT + 1)] == [
        [404.0, 183.0, 54.0, 26.0], [404.0, 259.0, 54.0, 26.0], [404.0, 335.0, 54.0, 26.0],
        [404.0, 411.0, 54.0, 26.0], [404.0, 487.0, 54.0, 26.0],
    ]
    assert [_rr(gpd.apply_rect(i)) for i in range(1, MANUAL_SLOT_COUNT + 1)] == [
        [464.0, 183.0, 54.0, 26.0], [464.0, 259.0, 54.0, 26.0], [464.0, 335.0, 54.0, 26.0],
        [464.0, 411.0, 54.0, 26.0], [464.0, 487.0, 54.0, 26.0],
    ]
    assert [_rr(gpd.clear_rect(i)) for i in range(1, MANUAL_SLOT_COUNT + 1)] == [
        [524.0, 183.0, 54.0, 26.0], [524.0, 259.0, 54.0, 26.0], [524.0, 335.0, 54.0, 26.0],
        [524.0, 411.0, 54.0, 26.0], [524.0, 487.0, 54.0, 26.0],
    ]
    assert (gpd._BTN_W, gpd._BTN_H, gpd._BTN_GAP) == (54.0, 26.0, 6.0)
    assert (gpd._ROW_X, gpd._ROW_Y0, gpd._ROW_W, gpd._ROW_H, gpd._ROW_GAP) == (28.0, 86.0, 564.0, 68.0, 8.0)
    assert (AUTO_SLOT, MANUAL_SLOT_COUNT) == (0, 5)

    # 档位命中热区（使用临时目录隔离，不触碰真实用户数据）
    import shutil
    import tempfile
    td = Path(tempfile.mkdtemp(prefix="l1_layout_"))
    try:
        dlg, _c, _s, _p = _make_presets(td, "layout")
        try:
            assert (dlg.width(), dlg.height()) == (620, 620)
            assert (dlg.minimumWidth(), dlg.minimumHeight()) == (620, 620)
            assert (dlg.maximumWidth(), dlg.maximumHeight()) == (620, 620)
            assert dlg.windowTitle() == "整体预设"
            assert dlg.windowOpacity() == 1.0
            assert dlg.testAttribute(Qt.WA_TranslucentBackground) is True
            assert dlg._hit_test(gpd.close_rect().center()) == ("close", None)
            assert dlg._hit_test(gpd.restore_rect().center()) == ("restore_auto", 0)
            assert dlg._hit_test(gpd.save_rect(1).center()) == ("save", 1)
            assert dlg._hit_test(gpd.apply_rect(2).center()) == ("apply", 2)
            assert dlg._hit_test(gpd.clear_rect(1).center()) == ("clear", 1)
            assert dlg._hit_test(gpd.apply_rect(3).center()) == ("apply", 3)
            assert dlg._hit_test(gpd.clear_rect(3).center()) == ("clear", 3)
            assert dlg._hit_test(gpd.slot_rect(1).center()) is None
            assert dlg._hit_test(QPointF(600.0, 20.0)) is None
            assert dlg._hit_test(QPointF(610.0, 610.0)) is None
            assert _preset_hit_sha(dlg) == PRESET_HIT_SHA
        finally:
            _stop(dlg)
    finally:
        shutil.rmtree(td, ignore_errors=True)


# ----------------------------------------------------------------------
# 8. 业务交互 / 配置读写回归
# ----------------------------------------------------------------------
def test_base_pattern_interactions_config_roundtrip_and_persistence(qapp, tmp_path, isolated_manager):
    cfg_path = tmp_path / "background.ini"
    cfg = BgCfg()
    cfg.base_style = 1
    cfg.base_opacity = 40
    cfg.save(cfg_path)
    cfg = BgCfg.load_or_recover(cfg_path)
    assert (cfg.base_style, cfg.base_opacity) == (1, 40)
    other_before = {k: copy.deepcopy(v) for k, v in vars(cfg).items()
                    if k not in ("base_style", "base_opacity")}

    changed = {"n": 0}
    dlg = BasePatternSettingsDialog(None, cfg=cfg, on_changed=lambda: changed.__setitem__("n", changed["n"] + 1))
    try:
        dlg.show()
        qapp.processEvents()
        # 悬停跟踪
        _send_mouse_move(dlg, bpd.card_rect(2).center().toPoint())
        assert dlg._hot_hit == 12
        _send_mouse_move(dlg, QPoint(100, 20))
        assert dlg._hot_hit == 0
        _send_mouse_move(dlg, bpd.close_rect().center().toPoint())
        assert dlg._hot_hit == 99
        dlg.leaveEvent(QEvent(QEvent.Leave))
        assert dlg._hot_hit == 0

        # 点击样式卡 → 立即写 cfg 草稿并回调
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, bpd.card_rect(4).center().toPoint())
        assert dlg.style() == 4 and cfg.base_style == 4 and changed["n"] == 1
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, bpd.card_rect(4).center().toPoint())
        assert changed["n"] == 1   # 同一样式不重复回调

        # 点击滑轨 → 不透明度按位置换算（380 宽，x=425 → 75%）
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(425, 243))
        assert dlg.opacity_pct() == 75 and cfg.base_opacity == 75 and changed["n"] == 2
        # 拖动滑轨：从最左拖到最右
        QTest.mousePress(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(140, 243))
        assert dlg.opacity_pct() == 0
        _send_mouse_move(dlg, QPoint(520, 243))
        assert dlg.opacity_pct() == 100 and cfg.base_opacity == 100
        QTest.mouseRelease(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(520, 243))
        assert dlg._slider_drag is False

        # 持久化：保存后重新加载一致；其他字段未被窗口改动
        cfg.save(cfg_path)
        reloaded = BgCfg.load_or_recover(cfg_path)
        assert (reloaded.base_style, reloaded.base_opacity) == (4, 100)
        other_after = {k: copy.deepcopy(v) for k, v in vars(cfg).items()
                       if k not in ("base_style", "base_opacity")}
        assert other_after == other_before

        # Esc 关闭
        QTest.keyClick(dlg, Qt.Key_Escape)
        assert dlg.isVisible() is False
    finally:
        _stop(dlg)


def test_base_pattern_close_button_and_opacity_edges(qapp, tmp_path):
    dlg = _make_base(style=0, opacity=30)
    try:
        dlg.show()
        qapp.processEvents()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, bpd.close_rect().center().toPoint())
        assert dlg.isVisible() is False
    finally:
        _stop(dlg)
    # 极端不透明度：0% 与 100% 仍能正常渲染
    for op in (0, 100):
        d = _make_base(style=2, opacity=op)
        try:
            img = _render_base(d)
            assert img.width() == 620 and img.height() == 520
            assert d.opacity_pct() == op
        finally:
            _stop(d)


def test_global_presets_actions_persistence_and_interactions(qapp, tmp_path, isolated_manager, fixed_stamp):
    work = tmp_path / "biz"
    work.mkdir()
    cfg_path = work / "background.ini"
    cfg = _initial_cfg()
    cfg.save(cfg_path)
    changed = {"n": 0}
    dlg = GlobalPresetsDialog(None, cfg=cfg, cfg_path=cfg_path,
                              on_changed=lambda: changed.__setitem__("n", changed["n"] + 1))
    store = GlobalPresetStore.for_cfg_path(cfg_path)
    try:
        dlg.show()
        qapp.processEvents()
        assert dlg.store.path == store.path
        # 构造时已用已保存配置初始化 0 档
        assert dlg.slot_data(0)["exists"] is True
        assert dlg.slot_data(1)["exists"] is False
        assert dlg.slot_data(0)["saved_at"] == FIXED_STAMP

        # 悬停跟踪（按钮 → _hover；行体 → None）
        _send_mouse_move(dlg, gpd.save_rect(1).center().toPoint())
        assert dlg._hover == ("save", 1)
        _send_mouse_move(dlg, gpd.slot_rect(1).center().toPoint())
        assert dlg._hover is None
        _send_mouse_move(dlg, QPoint(300, 20))
        assert dlg._hover is None
        dlg.leaveEvent(QEvent(QEvent.Leave))
        assert dlg._hover is None

        # 保存：点击「保存」把当前全部设置写入 1 档
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, gpd.save_rect(1).center().toPoint())
        assert dlg._status == "已把当前全部设置保存到 1 档"
        assert dlg.slot_data(1)["exists"] is True
        assert dlg.slot_data(1)["saved_at"] == FIXED_STAMP
        snap = store.slot_cfg(1)
        assert snap is not None and (snap.base_style, snap.base_opacity) == (2, 45)
        assert dlg._last_applied == -1

        # 改变草稿 → 应用 1 档 → 恢复保存时的全部设置并回调
        cfg.base_style = 5
        cfg.base_opacity = 10
        before_apply_cb = changed["n"]
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, gpd.apply_rect(1).center().toPoint())
        assert (cfg.base_style, cfg.base_opacity) == (2, 45)
        assert dlg._last_applied == 1
        assert dlg._status.startswith("已应用 1 档")
        assert changed["n"] == before_apply_cb + 1

        # 恢复 0 档（自动保存）
        cfg.base_style = 4
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, gpd.restore_rect().center().toPoint())
        assert (cfg.base_style, cfg.base_opacity) == (2, 45)
        assert dlg._last_applied == AUTO_SLOT
        assert dlg._status.startswith("已恢复 0 档自动保存")

        # 空档位点击「应用」「清空」只提示、不改存储
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, gpd.apply_rect(3).center().toPoint())
        assert dlg._status == "3 档是空预设，请先保存"
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, gpd.clear_rect(3).center().toPoint())
        assert dlg._status == "3 档本来就是空的"
        assert dlg.slot_data(3)["exists"] is False

        # 持久化格式：JSON 版本 1，slots["0"/"1"] 含 saved_at + data
        raw = json.loads(store.path.read_text(encoding="utf-8"))
        assert raw["version"] == 1
        assert set(raw["slots"].keys()) == {"0", "1"}
        assert set(raw["slots"]["1"].keys()) == {"saved_at", "data"}
        assert raw["slots"]["1"]["saved_at"] == FIXED_STAMP
        assert "basestyle=2" in raw["slots"]["1"]["data"]
        assert "baseopacity=45" in raw["slots"]["1"]["data"]
        # 重新加载：新 store 读到相同档位
        store2 = GlobalPresetStore.for_cfg_path(cfg_path)
        infos = store2.slot_infos(MANUAL_SLOT_COUNT)
        assert infos[0]["exists"] is True and infos[1]["exists"] is True and infos[2]["exists"] is False
        assert infos[1]["summary"] == dlg.slot_data(1)["summary"]

        # 再次应用 1 档，使最近应用档位回到 1 档
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, gpd.apply_rect(1).center().toPoint())
        assert dlg._last_applied == 1

        # 清空 1 档：最近应用档位随清空复位
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, gpd.clear_rect(1).center().toPoint())
        assert dlg._status == "已清空 1 档"
        assert dlg.slot_data(1)["exists"] is False
        assert dlg._last_applied == -1
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, gpd.clear_rect(1).center().toPoint())
        assert dlg._status == "1 档本来就是空的"
        raw2 = json.loads(store.path.read_text(encoding="utf-8"))
        assert set(raw2["slots"].keys()) == {"0"}

        # 拖动（标题栏 y<44）不改状态；Esc 关闭
        QTest.mousePress(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(300, 20))
        assert dlg._drag is True
        QTest.mouseRelease(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(300, 20))
        assert dlg._drag is False
        QTest.keyClick(dlg, Qt.Key_Escape)
        assert dlg.isVisible() is False
    finally:
        _stop(dlg)


def test_global_presets_close_button(qapp, tmp_path, isolated_manager, fixed_stamp):
    dlg, _cfg, _store, _cp = _make_presets(tmp_path, "close_btn", filled=(1,))
    try:
        dlg.show()
        qapp.processEvents()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, gpd.close_rect().center().toPoint())
        assert dlg.isVisible() is False
    finally:
        _stop(dlg)