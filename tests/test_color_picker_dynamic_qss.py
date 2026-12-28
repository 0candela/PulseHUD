"""ColorPickerDialog 动态 QSS 主题适配专项测试（第四阶段 L4）。

覆盖：
  · 静态模块级 _PICKER_QSS 已移除，QSS 由现有 AuxVisualTokens / current_tokens() 动态生成；
  · 默认玻璃（glass）、深色（dark）、浅色（light）、自定义（custom）及自定义亮色表面；
  · 保留原有字体、字号、圆角、内边距、选择器及功能语义色（accent / accent_pink / selected / hover / disabled）；
  · preview 立即刷新、commit 正确保持并落盘、cancel_preview 恢复原主题、新窗口继承当前主题；
  · 强制 repolish 覆盖窗口自身及 33 个主题控件（16 QLabel / 1 QLineEdit / 7 QSlider / 9 非 swatch QPushButton），
    并通过 Qt StyleChange 事件与真实渲染像素变化验证刷新链路；
  · 三个功能画布 _SVSquare / _HueBar / _Preview 的类定义、源码哈希、尺寸、绘制区域、渲染像素、
    颜色计算与鼠标交互完整保留；72 个逐色 swatch 的颜色、数量、样式、布局、渲染与点击选色完整保留；
  · 主题切换不改变窗口布局、尺寸、控件数量/类型/对象身份，不改变业务状态与交互行为；
  · 真实 SoulSyncSettingsDialog → ColorPickerDialog 调用链路（含 _SVSquare / _HueBar / _Preview /
    72 swatch / 确定 / 取消 / Esc / 多次开关 / 主题变化）回归；
  · 窗口关闭 / 销毁后无异常回调、无失效引用、无重复注册或重复连接；
  · 未创建第二套主题管理器，不修改共享 aux_theme 管理器及其他文件。
  所有配置读写均在 pytest tmp_path 临时目录中进行，不触碰真实用户数据。
"""

from __future__ import annotations

import gc
import hashlib
import inspect
import os
import re
import traceback
import weakref
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QPointF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QImage, QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QLabel, QLineEdit, QPushButton, QSlider, QWidget,
)

from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import (  # noqa: E402
    AuxThemeManager, build_aux_tokens, current_tokens, set_active_manager,
)
from heartwidget.ui.dialogs import color_picker as cp  # noqa: E402
from heartwidget.ui.dialogs.base import GlassDialog  # noqa: E402
from heartwidget.ui.dialogs.color_picker import (  # noqa: E402
    ColorPickerDialog, _HueBar, _Preview, _SVSquare,
)
from heartwidget.ui.dialogs.soul_sync_dialog import SoulSyncSettingsDialog  # noqa: E402
from heartwidget.ui.styles import swatch_qss  # noqa: E402
from heartwidget.ui.theme import ensure_fonts  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CW, CH = 440, 620
INITIAL_RGBA = (0x38, 0xE8, 0xFF, 255)

THEME_CONFIGS = {
    "glass": AuxAppearanceConfig().apply_style("glass"),
    "dark": AuxAppearanceConfig().apply_style("dark"),
    "light": AuxAppearanceConfig().apply_style("light"),
    "custom": AuxAppearanceConfig(
        style="custom", bg_color="#4A3B66", bg_opacity=90,
        border_color="#9E8CC7", border_opacity=55,
    ),
    "bright": AuxAppearanceConfig(
        style="custom", bg_color="#F2E8D5", bg_opacity=90,
        border_color="#8C7B5A", border_opacity=55,
    ),
}

# ----------------------------------------------------------------------
# 改造前基线常量（读取自改造前备份源码 / 离屏基线）
# ----------------------------------------------------------------------
CLASS_SOURCE_SHA = {
    "_SVSquare": "9dcc4cca2f4d478893a375a453a69e693da0d308bba8dfcf07fc39d133a84090",
    "_HueBar": "9713d6c44cd363d9a24490d6f126ceb1f3a71bd1586bfef9afcda520ff1b3a0a",
    "_Preview": "8ec0aae83c5c06a8b2249a084957803ec244a01c70c8e08aba4265fe4c0d0d8e",
}
CLASS_METHOD_SHA = {
    "_SVSquare": {
        "__init__": "c16d1ca9a50d780890eea731e4888acd61b98183f81b8c0e62ef668a4368f3da",
        "paintEvent": "7bd3f51a3fe8ae38aab131a0bc6a7d44086507ad12195987320922601b932283",
        "_apply": "fd20602954f7819ae7e886bbd5b3ce7a885671c313f3c50d243a2948079c5a67",
        "mousePressEvent": "635d2a05be56307938e95a51ea7be8ec368a2785cb06f387655e5f740f136129",
        "mouseMoveEvent": "d4748bbf4adb4651b841c1f23fea2da13144aefe7136f22fecdfecc463f077f6",
    },
    "_HueBar": {
        "__init__": "dcc69e7c3a9301144dd2a18fb17dbc1ea0c028bfb628a668bcefdefe8642ed30",
        "paintEvent": "02f3a84262b4dbaae07dce93bacb00b977f43dde1c9b22e6486d2867396192b6",
        "_apply": "725888b47e775bb765b28529c2adb862387c7a2d03ddfe9ad8948fe7f1534f81",
        "mousePressEvent": "635d2a05be56307938e95a51ea7be8ec368a2785cb06f387655e5f740f136129",
        "mouseMoveEvent": "d4748bbf4adb4651b841c1f23fea2da13144aefe7136f22fecdfecc463f077f6",
    },
    "_Preview": {
        "__init__": "ca74eec395986aa49e2289574e94a07dda76ffad83e6a415e397e776b6ea0c9b",
        "paintEvent": "db18815eb935367c95631e755bfa3d50fdb8d624e768613efe60aebac3765b13",
    },
}
PALETTE_FUNC_SHA = "68f7a6027017ad91765a1dcbabceef19a177a6ce9148ae1738623ae3c603cbdb"
CANVAS_GEOMETRY = {"sv": [18, 79, 200, 150], "hue": [225, 48, 200, 16], "preview": [225, 70, 200, 44]}
CANVAS_FIXED = {"sv": (200, 150), "hue": (200, 16), "preview": (200, 44)}
CANVAS_GRAB_SHA = {
    "sv": "5731d3bb29df0753e8e38d75f26734ee978adef1ed280a394abddb3520c2a735",
    "hue": "0c59ed01249db8de026f70afb79d988626cdd70e2ae8a478cf47a1200bdb8c77",
    "preview": "0f2c122e12c61ae6e30968467a33b5dd4e18ebf7bba5ca166b3c567d5c638f90",
}
CANVAS_CROP_SHA = {
    "sv": "742f945e42ae54699d6327aa4cd4b0b8060f44876e5034b1ce969ec4981a8715",
    "hue": "0c59ed01249db8de026f70afb79d988626cdd70e2ae8a478cf47a1200bdb8c77",
    "preview": "0f2c122e12c61ae6e30968467a33b5dd4e18ebf7bba5ca166b3c567d5c638f90",
}
PALETTE_BASELINE = (
    (255, 0, 0, 255), (255, 85, 85, 255), (180, 0, 0, 255), (180, 81, 81, 255),
    (110, 0, 0, 255), (110, 63, 63, 255), (255, 128, 0, 255), (255, 170, 85, 255),
    (180, 90, 0, 255), (180, 131, 81, 255), (110, 55, 0, 255), (110, 86, 63, 255),
    (255, 255, 0, 255), (255, 255, 85, 255), (180, 180, 0, 255), (180, 180, 81, 255),
    (110, 110, 0, 255), (110, 110, 63, 255), (128, 255, 0, 255), (170, 255, 85, 255),
    (90, 180, 0, 255), (131, 180, 81, 255), (55, 110, 0, 255), (86, 110, 63, 255),
    (0, 255, 0, 255), (85, 255, 85, 255), (0, 180, 0, 255), (81, 180, 81, 255),
    (0, 110, 0, 255), (63, 110, 63, 255), (0, 255, 128, 255), (85, 255, 170, 255),
    (0, 180, 90, 255), (81, 180, 131, 255), (0, 110, 55, 255), (63, 110, 86, 255),
    (0, 255, 255, 255), (85, 255, 255, 255), (0, 180, 180, 255), (81, 180, 180, 255),
    (0, 110, 110, 255), (63, 110, 110, 255), (0, 128, 255, 255), (85, 170, 255, 255),
    (0, 90, 180, 255), (81, 131, 180, 255), (0, 55, 110, 255), (63, 86, 110, 255),
    (0, 0, 255, 255), (85, 85, 255, 255), (0, 0, 180, 255), (81, 81, 180, 255),
    (0, 0, 110, 255), (63, 63, 110, 255), (128, 0, 255, 255), (170, 85, 255, 255),
    (90, 0, 180, 255), (131, 81, 180, 255), (55, 0, 110, 255), (86, 63, 110, 255),
    (255, 0, 255, 255), (255, 85, 255, 255), (180, 0, 180, 255), (180, 81, 180, 255),
    (110, 0, 110, 255), (110, 63, 110, 255), (255, 0, 128, 255), (255, 85, 170, 255),
    (180, 0, 90, 255), (180, 81, 131, 255), (110, 0, 55, 255), (110, 63, 86, 255),
)
SWATCH_GRAB_SHA = (
    "8ccef8cecce70f57a81aa4000dd57323cfd0ed82294baa3aa42e2155057d98f5",
    "295a9348a762013192e0e6bd66214012f02221249435425cdc5dcd5ded4449e0",
    "3df44315970cb774c8752e880274cf6146f5b09fa0aa2db47f61c416e72248bf",
    "b12e77dbce90b53ed2ae5dd8773438cd5e572c42e8b89cfda6fb99c1d2fef142",
    "bbe5f0db77eea3190ac6fadc3cbb8e5f7913338ca8e482c87a622bfd09836cc7",
    "002df786dd9ad98b1e01f106e8f71992219e55c7665221c77b38b1c7627cdc9f",
    "2507dc6f1b22a46f1d7a753398afd4b8deca2a2c3d8793c63e975a9a117aefd0",
    "b4904a50f70a98cb3ca76f94ffc6385057f4c4a6c4c51f283c48f991d3d581c9",
    "d916f351a6aa4c9e138307e9451081d80f0c37cad173af57a37398b0c68e7c12",
    "4008dc9a7453e28d965db21e81707717af2844409e90c4dc5a7a6ae9fc427256",
    "eb5c392fec8800d2d4ecf13ef88163e5e1ef798e40ab04a86a9e404522dc6c38",
    "f67f429b2cce12b3e06c31ab2bf946c9ecb50bcf0a99a612dd1a68ebed356cc0",
    "ef4955c3be1dd29686a7da0eaa9ef388b49a687d341018635bdacf88d3d043bd",
    "859ba3afa8f53280ae4a670a37248f814232ba2da5867780a4449b7c618b5d62",
    "e75eebfbfcdfa92814c8528fbf8160fafa6c2ce336cdde72083eb6b1b8859565",
    "71e1fcc0372a1eff71cb6281f6964f89a352e9f5536b7c3aa4c8fdb313ef35d0",
    "ab808e0b918f403f4a39135c439fc3478aa6173e47d0a231dd02bca463221f8f",
    "fe889e668be7f6c8fee5df9c539563c9b3a1e9f7ad4496c9853f4bac6bfd1f40",
    "1ff9dba1d8e4342dbdd84665defb12e0192b21bffe5f9bfdb8eb7437f68eed33",
    "02e16ae15616b266f122891f0d1f77a338ead9d3dd89f7ea90c940541c34abe5",
    "7d16d27c9c49cbc870fa1663eeff0dba002386c083c782b1ad5f0a9ab586c6a3",
    "2293f4fe1dd1fbf4247d9c6628001dd1d726134d88cf28791ba33c4debf2cd95",
    "eda56dc3558565dda1d5d5462b2cfa8cab121467fec3f0b9413693a40a5002db",
    "d2e29c3f2d2a5be7b32439dbdfa369fb3bda3c2c9970ec5da125241a957dc2a8",
    "9181ab794eeebffd3ffd71d474fa97f9477d416cd74ccb05c8e8e4fc1b39eb93",
    "307c63f294e1379031786adfe87f8f881d9614fb642dd415adde49ca345273c0",
    "06d4013b44bb8cc9254c3efb0ac272860c364ec0c489f3e2718e5c611ca60b5c",
    "6685f3306009b641781109dfbad402bfececfe6846b1b1f26bc06e900447d3fe",
    "c97534f297e56e87c58dd8634c63ac14386421636be6a1ddcc7211e8e41237ae",
    "6bc84e4e440fc6ef2fbff4b9d18f83e780422da4fd3d47c33b950cfda29ce3e9",
    "4183c9c8d6840d6db1e466e2646af01ccbd2b70e8728c6cc7997b24fc98c1cd5",
    "b0f974eaea62548e8d7a653983a12723882f936de9ade7bcfc680f64ec43e878",
    "d2b74c37aea7ffcd4f96a8b32fb17046548458edfed448c46dede21904bb0581",
    "1bbcf78b3d448d40213470560bf04520463c3d5178f8b0133f72f8fd7a30755f",
    "8f0352c58df744961a179778a9205212c9eb4cc1071ffd31436803c69e232bb9",
    "7586ad05a705dbae0bbd9b4b676833fc4a4109251deb61aecacd2aad88d60e36",
    "17d6206116bbe5f22e05ac57b8cf8c18123035773a2040993f8b2edb1790ebbf",
    "3daaa86b992c8d0671dcc6c748a34515a6b0d72af78b35d6a95846ea347a6ea2",
    "b918eb7cef1adbcdd45282123ce345fcd92b3e88ac53ecd8fa15439b72caa8aa",
    "a17685e32cd4b13b8698b8bddd1161a3545e37f71c7c9ea017de594657e1ff38",
    "6f1b709751f9e644159cefb4af681c434a83bc4020356ab1603ebc626b30c460",
    "1e9244ca2c9beb372178ef57c6387f7a588442334449cb9fe8ca75a9ca1e041e",
    "bcba9735bd1eafbb98344e5ab3dfcbdbf450d8bec5273f6688e5a1b7a5dba282",
    "42fc2e28b83bb77b1c2b0f8399970504dd26a5ef8c929f2545808ebb520468d2",
    "6afbf873bf06b6589a81f600d3231da4616c5c8ca0d734a6b665187d0d4877c9",
    "6d7f89b5dc0e1274324a269b5995ddfa042cc2701e570feff34d17ec3438e0e1",
    "ad6ea5334897350ce64af3832b2f22a5da9bbefd0303f8bd19fa46fa352f25a0",
    "2a7d4ff78808cf9168adfb14d73724c9dd757c6de1d4f1e29929ba2d12fa576c",
    "107d4d0b892c347f3d239d819a6158a4652b300b7a12dbda1eada908762a2ee7",
    "02dbba7d4ea11e35cc5e0c56afa280dc38a9a90ce8f17e7a096673b46b2118fe",
    "5aa7d5b20c5a2140f65896e71c50d8009e566a7eec6b46b5b089dc52b3bc4ab0",
    "84d039b4b657bca74426f435400a2ddaf31676a8f70f313213bdb12b25a0f25f",
    "528f13ec6dfc822115a5ab81168e87185e1894b58e5086a377d56ba3586ad796",
    "0d93bcd43cbff5c3a9e69b260daae23cb507fc3acb0cee89b00710348cc6f52f",
    "e7a19287688c7186bd61597bcc06c6738fb62238b74a15a3be764daef3a12e81",
    "100471791245ba07a37d9b2a619c42226f45ce0d24db54aefe51b8ab3d790805",
    "72dffccd0e3346fa2bcedaad6b81ee4a28ec588df382202e49fb88e2e5665a79",
    "2f6dbf07564ae95107cf44815ee125466c7f3cd609b443d90b10e44fdc424ee1",
    "9c20c3963c65ee174afc44983c7f1f9a3917a0e9a6d2030ebee4723d7b32ca2b",
    "7570509ed6d65c8c97de06f5049af36472b8c0311dd5e5c7eaa08f8321db51b1",
    "7f1cacac35ea55e06d67a89f5fca65f3a9d4e3f0abf5fba09a5bfcedb0d75251",
    "840acc9ef18d7f6641512044c137217916fa4bed8bf51bc050ee68490f6469c6",
    "d55f20b8e878280d00c6ea923ef05f41991c6d18ffeebc839b1b8b2fb7f46cd5",
    "4292a5d15062c3f96412553d888a1f01ab7ed6924cc38a29fcf4a0ca51b13888",
    "f7422ff43a816f3dafd434d7e098ca58afda3627eeb19c5b16ea0c4475128b97",
    "416d7af929d9bc9224b6a555bb06c79f2796b0a44ae0cb926011b62b16bee2ad",
    "59839af27b76b6b01274ba4292b9d6fc286a9b33bc8d80b7345c800ac713342a",
    "c08e10dbc4fb19f6dc879b47ea8f88b301f4e0c1a45062bfccf7dfa4a32caa0c",
    "edd198a2eb9edfeb1906822552eaac64aee8d48698904e78cc57f6386539ae97",
    "752b48f2d1ec09285470415f525937d7564dd0cf009bdbe4d86ff351b85c6764",
    "5a322113178a113cfaf65556c8d8205531862a2b207f3e1b4f2a033535224448",
    "41e6157714193efa6c4ce81f242f4512a6b30cbf5080b55e94eceecae875972f",
)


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


# ----------------------------------------------------------------------
# 辅助对象与工具
# ----------------------------------------------------------------------
def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _rgba(c: QColor) -> list[int]:
    return [int(c.red()), int(c.green()), int(c.blue()), int(c.alpha())]


def _rect(w: QWidget) -> list[int]:
    g = w.geometry()
    return [g.x(), g.y(), g.width(), g.height()]


def _image_digest(img: QImage) -> str:
    conv = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    return _sha_bytes(conv.constBits().tobytes())


def _grab_image(widget) -> QImage:
    return widget.grab().toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied)


def _widget_digest(widget) -> str:
    return _image_digest(widget.grab().toImage())


def _diff_pixels(a: QImage, b: QImage) -> int:
    if (a.width(), a.height()) != (b.width(), b.height()):
        return -1
    ba = a.convertToFormat(QImage.Format_ARGB32_Premultiplied).constBits().tobytes()
    bb = b.convertToFormat(QImage.Format_ARGB32_Premultiplied).constBits().tobytes()
    return sum(1 for i in range(0, len(ba), 4) if ba[i:i + 4] != bb[i:i + 4])


def _make_dialog(qapp, initial: QColor | None = None, *, on_preview=None, title="高级调色器", show=True):
    c = QColor(*(INITIAL_RGBA if initial is None else initial))
    dlg = ColorPickerDialog(None, c, on_preview=on_preview, title=title)
    if show:
        dlg.show()
        qapp.processEvents()
        dlg.grab()  # 触发 paintEvent 中的 begin_hud_dialog 注册
        qapp.processEvents()
        qapp.processEvents()
    return dlg


def _dispose_dialog(dlg, qapp) -> None:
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


def _swatch_grid(dlg: ColorPickerDialog):
    return dlg.layout().itemAt(9).layout()


def _swatches(dlg: ColorPickerDialog) -> list[QPushButton]:
    grid = _swatch_grid(dlg)
    return [grid.itemAt(i).widget() for i in range(grid.count())]


def _styled_widgets(dlg: ColorPickerDialog) -> list:
    swatch_ids = {id(w) for w in dlg._swatch_buttons}
    buttons = [b for b in dlg.findChildren(QPushButton) if id(b) not in swatch_ids]
    return (
        [dlg]
        + list(dlg.findChildren(QLabel))
        + list(dlg.findChildren(QLineEdit))
        + list(dlg.findChildren(QSlider))
        + buttons
    )


def _quick_buttons(dlg: ColorPickerDialog) -> dict[str, QPushButton]:
    buttons = [w for w in _styled_widgets(dlg)[1:] if isinstance(w, QPushButton)]
    return {b.text(): b for b in buttons if b.text() not in ("取消", "确定")}


def _cancel_ok_buttons(dlg: ColorPickerDialog) -> tuple[QPushButton, QPushButton]:
    buttons = [w for w in dlg.findChildren(QPushButton) if id(w) not in {id(s) for s in dlg._swatch_buttons}]
    cancel = next(b for b in buttons if b.text() == "取消")
    ok = next(b for b in buttons if b.objectName() == "primaryButton")
    return cancel, ok


def _counts(dlg: ColorPickerDialog) -> dict[str, int]:
    return {
        "QLabel": len(dlg.findChildren(QLabel)),
        "QLineEdit": len(dlg.findChildren(QLineEdit)),
        "QSlider": len(dlg.findChildren(QSlider)),
        "QPushButton": len(dlg.findChildren(QPushButton)),
        "all_QWidget_children": len(dlg.findChildren(QWidget)),
    }


def _layout_signature(dlg: ColorPickerDialog) -> tuple:
    root = dlg.layout()
    m = root.contentsMargins()
    items = []
    for i in range(root.count()):
        sub = root.itemAt(i).layout()
        items.append((type(sub).__name__, sub.count(), sub.spacing()))
    return (type(root).__name__, [m.left(), m.top(), m.right(), m.bottom()], root.spacing(), root.count(), items)


LAYOUT_BASELINE = (
    "QVBoxLayout", [18, 48, 18, 8], 4, 11,
    [("QHBoxLayout", 2, 10)]
    + [("QHBoxLayout", 3, 4)] * 7
    + [("QGridLayout", 7, 3), ("QGridLayout", 72, 2), ("QHBoxLayout", 3, 4)],
)


def _inventory(dlg: ColorPickerDialog) -> list[tuple]:
    out = []
    for w in dlg.findChildren(QWidget):
        f = w.font()
        rec = [
            type(w).__name__, w.objectName(), bool(w.isEnabled()),
            w.geometry().getRect(),
            (w.minimumWidth(), w.minimumHeight(), w.maximumWidth(), w.maximumHeight()),
            (f.family(), f.pointSizeF(), f.pixelSize(), bool(f.bold())),
        ]
        if hasattr(w, "text") and callable(w.text):
            rec.append(w.text())
        if isinstance(w, QSlider):
            rec.extend([w.minimum(), w.maximum(), w.value()])
        if isinstance(w, QLineEdit):
            rec.extend([w.text(), w.maxLength(), w.placeholderText()])
        out.append(tuple(rec))
    out.sort(key=repr)
    return out


class _StyleProbe(QObject):
    """记录各控件收到的 Qt 样式刷新事件。"""

    def __init__(self) -> None:
        super().__init__()
        self.style_changed: dict[int, int] = {}
        self.polished: dict[int, int] = {}

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if ev.type() == QEvent.Type.StyleChange:
            self.style_changed[id(obj)] = self.style_changed.get(id(obj), 0) + 1
        elif ev.type() == QEvent.Type.Polish:
            self.polished[id(obj)] = self.polished.get(id(obj), 0) + 1
        return False


def _install_probe(widgets: list) -> _StyleProbe:
    probe = _StyleProbe()
    for w in widgets:
        w.installEventFilter(probe)
    return probe


def _class_source_sha(cls) -> str:
    path = Path(inspect.getsourcefile(cls)).resolve()
    src_lines = path.read_text(encoding="utf-8").splitlines()
    lines, start = inspect.getsourcelines(cls)
    end = start + len(lines) - 1
    return _sha_bytes("\n".join(src_lines[start - 1:end]).encode("utf-8"))


def _func_source_sha(fn) -> str:
    lines, _ = inspect.getsourcelines(fn)
    return _sha_bytes("\n".join(lines).encode("utf-8"))


# ----------------------------------------------------------------------
# QSS 解析与期望值
# ----------------------------------------------------------------------
def _rule(qss: str, selector: str) -> str:
    m = re.search(rf"(?:^|\n){re.escape(selector)}\s*\{{([^}}]*)\}}", qss)
    assert m, f"QSS 缺少规则 {selector!r}:\n{qss}"
    return m.group(1)


def _prop(body: str, name: str) -> str:
    m = re.search(rf"(?:^|;)\s*{re.escape(name)}\s*:\s*([^;]+);", body)
    assert m, f"QSS 规则缺少属性 {name!r}: {body!r}"
    return m.group(1).strip()


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _rgba_str(r: int, g: int, b: int, a: int) -> str:
    return f"rgba({int(r)},{int(g)},{int(b)},{int(a)})"


def _color_rgba(c, alpha: int | None = None) -> str:
    a = c.alpha() if alpha is None else int(alpha)
    return _rgba_str(c.red(), c.green(), c.blue(), a)


def _expected_fg(tk, toward_light: float) -> str:
    t = max(0.0, min(1.0, float(toward_light)))
    if tk.is_bright_surface:
        dark, light = tk.ink_rgb, tk.surface_rgb
        r, g, b = (int(round(dark[i] + (light[i] - dark[i]) * (1.0 - t))) for i in range(3))
    else:
        base = tk.effective_rgb
        r, g, b = (int(round(base[i] + (255 - base[i]) * t)) for i in range(3))
    return _rgba_str(r, g, b, 255)


def _expected_canvas_fg(tk, toward_light: float = 0.90) -> str:
    t = max(0.0, min(1.0, float(toward_light)))
    base = tk.surface_rgb
    r, g, b = (int(round(base[i] + (255 - base[i]) * t)) for i in range(3))
    return _rgba_str(r, g, b, 255)


def _expected_handle_bg(tk) -> QColor:
    acc = tk.accent
    r, g, b = (int(round(255 + (c - 255) * 0.06)) for c in (acc.red(), acc.green(), acc.blue()))
    return QColor(r, g, b, 255)


def _rgba_luma(value: str) -> float:
    m = re.fullmatch(r"rgba\((\d+),(\d+),(\d+),(\d+)\)", value)
    assert m, value
    r, g, b = (int(m.group(i)) for i in (1, 2, 3))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _assert_qss_matches_tokens(qss: str, tk) -> None:
    label = _rule(qss, "QLabel")
    assert _prop(label, "color") == _expected_fg(tk, 0.78)
    assert _prop(label, "background") == "transparent"
    assert _prop(label, "font-family") == '"Microsoft YaHei UI"'
    assert _prop(label, "font-size") == "12px"

    line = _rule(qss, "QLineEdit")
    assert _prop(line, "background") == _color_rgba(tk.canvas)
    assert _prop(line, "color") == _expected_canvas_fg(tk, 0.90)
    assert _prop(line, "border") == f"1px solid {_color_rgba(tk.accent, tk.alpha_for(60))}"
    assert _prop(line, "border-radius") == "8px"
    assert _prop(line, "padding") == "4px 8px"
    assert _prop(line, "font-family") == '"Segoe UI"'

    focus = _rule(qss, "QLineEdit:focus")
    assert _prop(focus, "background") == _color_rgba(tk.canvas, min(255, tk.canvas.alpha() + 24))
    assert _prop(focus, "border") == f"1px solid {_color_rgba(tk.accent, tk.alpha_for(170))}"

    groove = _rule(qss, "QSlider::groove:horizontal")
    assert _prop(groove, "height") == "4px"
    assert _prop(groove, "background") == _color_rgba(QColor(*tk.ink_rgb), tk.alpha_for(110))
    assert _prop(groove, "border-radius") == "2px"

    sub = _rule(qss, "QSlider::sub-page:horizontal")
    expected_grad = (
        "qlineargradient(x1:0,y1:0,x2:1,y2:0, "
        f"stop:0 {_color_rgba(tk.accent, tk.alpha_for(190))}, "
        f"stop:1 {_color_rgba(tk.accent_pink, tk.alpha_for(170))})"
    )
    assert _norm(_prop(sub, "background")) == expected_grad
    assert _prop(sub, "border-radius") == "2px"

    handle = _rule(qss, "QSlider::handle:horizontal")
    assert _prop(handle, "width") == "10px"
    assert _prop(handle, "margin") == "-4px 0"
    assert _prop(handle, "border-radius") == "5px"
    assert _prop(handle, "background") == _color_rgba(_expected_handle_bg(tk), tk.alpha_for(230))
    assert _prop(handle, "border") == f"1px solid {_color_rgba(tk.accent, tk.alpha_for(140))}"

    btn = _rule(qss, "QPushButton")
    assert _prop(btn, "background") == _color_rgba(QColor(*tk.ink_rgb), tk.alpha_for(22))
    assert _prop(btn, "color") == _expected_fg(tk, 0.86)
    assert _prop(btn, "border") == f"1px solid {_color_rgba(tk.accent, tk.alpha_for(38))}"
    assert _prop(btn, "border-radius") == "8px"
    assert _prop(btn, "padding") == "4px 8px"
    assert _prop(btn, "font-family") == '"Microsoft YaHei UI"'
    assert _prop(btn, "font-size") == "12px"

    hover = _rule(qss, "QPushButton:hover")
    assert _prop(hover, "border-color") == _color_rgba(tk.accent, tk.alpha_for(120))
    assert _prop(hover, "background") == _color_rgba(tk.hover)
    assert _prop(hover, "color") == _expected_fg(tk, 1.0)

    disabled = _rule(qss, "QPushButton:disabled")
    assert _prop(disabled, "color") == _expected_fg(tk, 0.42)
    assert _prop(disabled, "border-color") == _color_rgba(tk.card_border)
    assert _prop(disabled, "background") == _color_rgba(tk.disabled)

    primary = _rule(qss, "QPushButton#primaryButton")
    assert _prop(primary, "background") == _color_rgba(tk.selected)
    assert _prop(primary, "color") == _expected_fg(tk, 0.95)
    assert _prop(primary, "font-weight") == "bold"
    assert _prop(primary, "border") == f"1px solid {_color_rgba(tk.accent, tk.alpha_for(130))}"
    assert _prop(primary, "padding") == "6px 18px"

    primary_hover = _rule(qss, "QPushButton#primaryButton:hover")
    assert _prop(primary_hover, "background") == _color_rgba(tk.accent, tk.alpha_for(44))

    primary_disabled = _rule(qss, "QPushButton#primaryButton:disabled")
    assert _prop(primary_disabled, "color") == _expected_fg(tk, 0.42)
    assert _prop(primary_disabled, "border-color") == _color_rgba(tk.card_border)
    assert _prop(primary_disabled, "background") == _color_rgba(tk.disabled)

    # 不再残留改造前的静态硬编码色值
    assert re.search(r"#[0-9a-fA-F]{3,8}\b", qss) is None
    for legacy in ("#cbd8e8", "#e8f4ff", "#effaffe6", "#d6e4f5", "#f0f8ff", "#ffffff",
                   "rgba(10,16,30,90)", "rgba(120,220,255,60)", "rgba(120,220,255,38)",
                   "rgba(120,232,255,140)", "rgba(120,232,255,120)", "rgba(120,232,255,130)",
                   "rgba(255,255,255,14)"):
        assert legacy not in qss, f"QSS 仍含旧静态色 {legacy}"

    # 语义色保留：普通 / hover / disabled / primary 互不相同，不是统一灰色
    assert _prop(btn, "background") != _prop(hover, "background")
    assert _prop(btn, "background") != _prop(disabled, "background")
    assert _prop(btn, "border") != _prop(disabled, "border-color")
    assert _prop(primary, "background") != _prop(btn, "background")
    assert _prop(primary, "background") != _prop(disabled, "background")
    assert _color_rgba(tk.accent, tk.alpha_for(190)) != _color_rgba(tk.accent_pink, tk.alpha_for(170))


def _send_mouse_move(widget: QWidget, x: int, y: int, buttons=Qt.LeftButton) -> None:
    local = QPointF(float(x), float(y))
    glob = QPointF(widget.mapToGlobal(QPoint(x, y)))
    ev = QMouseEvent(
        QEvent.Type.MouseMove, local, glob,
        Qt.MouseButton.NoButton, buttons, Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, ev)


def _find_visible_picker() -> ColorPickerDialog | None:
    active = QApplication.activeModalWidget()
    if isinstance(active, ColorPickerDialog):
        return active
    for w in QApplication.topLevelWidgets():
        if isinstance(w, ColorPickerDialog) and w.isVisible():
            return w
    for w in QApplication.allWidgets():
        if isinstance(w, ColorPickerDialog) and w.isVisible():
            return w
    return None


def _run_modal(invoke, interact, timeout_ms: int = 4000):
    """真实模态 exec 调用：定时在事件循环内操作真实 ColorPickerDialog。"""
    state: dict = {"error": None, "timeout": False, "data": {}, "picker_ref": None}
    trigger = QTimer()
    trigger.setSingleShot(True)
    watchdog = QTimer()
    watchdog.setSingleShot(True)

    def cb():
        try:
            p = _find_visible_picker()
            if p is None:
                raise AssertionError("未找到真实可见的 ColorPickerDialog")
            state["picker_ref"] = weakref.ref(p)
            interact(p, state["data"])
        except Exception:
            state["error"] = traceback.format_exc()
            p = QApplication.activeModalWidget()
            if isinstance(p, ColorPickerDialog):
                p.reject()

    def on_timeout():
        state["timeout"] = True
        p = QApplication.activeModalWidget()
        if isinstance(p, ColorPickerDialog):
            p.reject()

    trigger.timeout.connect(cb)
    watchdog.timeout.connect(on_timeout)
    trigger.start(60)
    watchdog.start(timeout_ms)
    try:
        ret = invoke()
    finally:
        trigger.stop()
        watchdog.stop()
    return ret, state


def _make_soul(qapp, tmp_path, *, cfg=None, on_changed=None):
    cfg = cfg if cfg is not None else BgCfg()
    root = tmp_path / "soul_root"
    root.mkdir(exist_ok=True)
    soul = SoulSyncSettingsDialog(None, cfg=cfg, on_changed=on_changed, root=str(root))
    soul.show()
    qapp.processEvents()
    soul.grab()
    qapp.processEvents()
    return soul, cfg


def _dispose_soul(soul, qapp) -> None:
    try:
        soul.close()
        qapp.processEvents()
    except Exception:
        pass
    try:
        soul.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qapp.processEvents()
    except Exception:
        pass


# ----------------------------------------------------------------------
# 1. 静态 _PICKER_QSS 移除 / 单主题管理器架构
# ----------------------------------------------------------------------
def test_static_picker_qss_removed_and_single_theme_manager_architecture(qapp, isolated_manager):
    assert not hasattr(cp, "_PICKER_QSS")
    src_path = Path(cp.__file__).resolve()
    assert src_path == ROOT / "heartwidget/ui/dialogs/color_picker.py"
    src = src_path.read_text(encoding="utf-8")
    assert "_PICKER_QSS" not in src
    assert "AuxThemeManager(" not in src
    assert "class AuxThemeManager" not in src
    assert "build_aux_tokens" not in src
    assert "current_tokens" in src

    for helper in ("_on_aux_theme_changed", "_apply_theme_qss", "_repolish_widget"):
        assert callable(getattr(ColorPickerDialog, helper))
    for helper in ("_qss_rgba", "_picker_fg", "_picker_canvas_fg", "_picker_handle_bg", "_picker_qss"):
        assert callable(getattr(cp, helper))
    assert issubclass(ColorPickerDialog, GlassDialog)

    dlg = _make_dialog(qapp, show=False)
    try:
        assert isinstance(dlg.styleSheet(), str) and len(dlg.styleSheet()) > 100
        assert dlg._theme_tokens.style == "glass"
        assert dlg.styleSheet() == cp._picker_qss()
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 2. 默认主题（glass）QSS 生成
# ----------------------------------------------------------------------
def test_default_glass_theme_qss_generated_from_tokens(qapp, isolated_manager):
    tk = current_tokens()
    assert tk.style == "glass"
    assert isolated_manager.preview_active is False
    dlg = _make_dialog(qapp)
    try:
        qss = dlg.styleSheet()
        assert qss == cp._picker_qss(tk)
        assert qss == cp._picker_qss()
        assert dlg._theme_tokens.to_dict() == tk.to_dict()
        _assert_qss_matches_tokens(qss, tk)
        # 选择器覆盖范围：仅有控件容器规则，无画布 / swatch 覆盖
        for sel in ("QLabel", "QLineEdit", "QLineEdit:focus",
                    "QSlider::groove:horizontal", "QSlider::sub-page:horizontal",
                    "QSlider::handle:horizontal", "QPushButton", "QPushButton:hover",
                    "QPushButton:disabled", "QPushButton#primaryButton",
                    "QPushButton#primaryButton:hover", "QPushButton#primaryButton:disabled"):
            assert _rule(qss, sel)
        for forbidden in ("_SVSquare", "_HueBar", "_Preview", "swatch", "QWidget"):
            assert forbidden not in qss
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 3/4/5/6. 四主题 QSS 生成（glass / dark / light / custom + 自定义亮色）
# ----------------------------------------------------------------------
@pytest.mark.parametrize("theme", ["glass", "dark", "light", "custom"])
def test_qss_generated_for_each_theme(qapp, isolated_manager, theme):
    isolated_manager.preview(THEME_CONFIGS[theme])
    tk = current_tokens()
    assert tk.style == theme
    dlg = _make_dialog(qapp)
    try:
        qss = dlg.styleSheet()
        assert qss == cp._picker_qss(tk)
        assert qss == cp._picker_qss()
        assert dlg._theme_tokens.to_dict() == tk.to_dict()
        _assert_qss_matches_tokens(qss, tk)
        for other, cfg in THEME_CONFIGS.items():
            if other == theme:
                continue
            assert qss != cp._picker_qss(build_aux_tokens(cfg)), f"{theme} 与 {other} QSS 不应相同"
    finally:
        _dispose_dialog(dlg, qapp)


def test_bright_custom_surface_uses_dark_ink_text_and_light_canvas_input(qapp, isolated_manager):
    isolated_manager.preview(THEME_CONFIGS["bright"])
    tk = current_tokens()
    assert tk.style == "custom" and tk.is_bright_surface is True
    dlg = _make_dialog(qapp)
    try:
        qss = dlg.styleSheet()
        assert qss == cp._picker_qss(tk)
        assert dlg._theme_tokens.to_dict() == tk.to_dict()
        _assert_qss_matches_tokens(qss, tk)

        # 亮色自定义底：窗口上的标签 / 普通按钮 / hover / primary 均为深墨文字
        for sel, prop in (("QLabel", "color"), ("QPushButton", "color"),
                          ("QPushButton:hover", "color"), ("QPushButton#primaryButton", "color")):
            val = _prop(_rule(qss, sel), prop)
            assert _rgba_luma(val) < 140, f"亮色自定义底应切深墨文字: {sel} {prop}={val}"
        dis_val = _prop(_rule(qss, "QPushButton:disabled"), "color")
        assert _rgba_luma(dis_val) < 160
        assert _rgba_luma(dis_val) < tk.surface_luma - 60

        # QLineEdit 使用 canvas 深色内容底板 + 深色底浅字（不因亮色窗口底板变浅字落亮底）
        line = _rule(qss, "QLineEdit")
        bg_val = _prop(line, "background")
        fg_val = _prop(line, "color")
        assert _rgba_luma(bg_val) < 120
        assert _rgba_luma(fg_val) > 200
        assert fg_val == _expected_canvas_fg(tk, 0.90)
        assert fg_val != _expected_fg(tk, 0.78)
        focus_bg = _prop(_rule(qss, "QLineEdit:focus"), "background")
        assert _rgba_luma(focus_bg) < 120
        # 边框/强调仍取 Token，不是统一灰
        assert _prop(_rule(qss, "QPushButton"), "border") == f"1px solid {_color_rgba(tk.accent, tk.alpha_for(38))}"
        assert _prop(_rule(qss, "QPushButton#primaryButton"), "border").endswith(
            _color_rgba(tk.accent, tk.alpha_for(130)))

        # 亮色主题真实渲染与 glass 明显不同，且 QSS 各主题互异
        qapp.processEvents()
        bright_img = _grab_image(dlg)
        assert _image_digest(bright_img) != CANVAS_GRAB_SHA["sv"]  # 整窗图像有效且非画布占位
        isolated_manager.preview(THEME_CONFIGS["glass"])
        qapp.processEvents()
        glass_dlg = _make_dialog(qapp)
        try:
            glass_img = _grab_image(glass_dlg)
            assert _image_digest(bright_img) != _image_digest(glass_img)
            assert _diff_pixels(bright_img, glass_img) > 100
        finally:
            _dispose_dialog(glass_dlg, qapp)
        glass_tk = build_aux_tokens(THEME_CONFIGS["glass"])
        assert qss != cp._picker_qss(glass_tk)
        isolated_manager.cancel_preview()
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 7. preview 立即刷新 + QLineEdit / QSlider / QPushButton 实际刷新链路
# ----------------------------------------------------------------------
def test_preview_immediately_updates_qss_controls_and_repaints(qapp, isolated_manager):
    mgr = isolated_manager
    dlg = _make_dialog(qapp)
    try:
        assert mgr.window_count() == 1
        styled = _styled_widgets(dlg)
        expected_ids = [id(w) for w in styled]
        assert len(styled) == 34
        label = dlg._alpha_label
        hex_edit = dlg._hex
        slider = dlg._sliders["A"][0]
        quick_btn = _quick_buttons(dlg)["互补色"]
        _cancel, primary_btn = _cancel_ok_buttons(dlg)

        widgets = (("dialog", dlg), ("label", label), ("lineedit", hex_edit),
                   ("slider", slider), ("button", quick_btn), ("primary", primary_btn))
        initial_qss = dlg.styleSheet()
        assert initial_qss == cp._picker_qss(current_tokens())
        initial = {name: _grab_image(w) for name, w in widgets}
        initial_swatch_style = dlg._swatch_buttons[0].styleSheet()
        initial_swatch_digest = _widget_digest(dlg._swatch_buttons[0])
        initial_canvas = {n: _widget_digest(w) for n, w in
                          (("sv", dlg._sv), ("hue", dlg._hue_bar), ("preview", dlg._preview))}

        repolish_calls: list[int] = []
        orig_repolish = dlg._repolish_widget

        def spy_repolish(widget):
            repolish_calls.append(id(widget))
            orig_repolish(widget)

        dlg._repolish_widget = spy_repolish
        probe = _install_probe(styled)

        images: dict[str, dict[str, QImage]] = {"glass": initial}
        digests: dict[str, dict[str, str]] = {
            "glass": {name: _image_digest(img) for name, img in initial.items()}
        }
        qss_by_theme = {"glass": initial_qss}
        prev_theme = "glass"
        probe_cleared_once = False

        for theme in ("dark", "light", "custom", "bright"):
            repolish_calls.clear()
            if probe_cleared_once:
                probe.style_changed.clear()
            probe_cleared_once = True
            mgr.preview(THEME_CONFIGS[theme])
            tk = current_tokens()
            assert dlg.styleSheet() == cp._picker_qss(tk)
            assert dlg.styleSheet() != qss_by_theme[prev_theme]
            assert dlg._theme_tokens.to_dict() == tk.to_dict()
            assert dlg._theme_tokens.style == tk.style
            assert sorted(repolish_calls) == sorted(expected_ids)
            assert len(repolish_calls) == len(set(repolish_calls)) == 34
            assert all(probe.style_changed.get(id(w), 0) >= 1 for w in styled)
            qapp.processEvents()
            imgs = {name: _grab_image(w) for name, w in widgets}
            images[theme] = imgs
            digests[theme] = {name: _image_digest(img) for name, img in imgs.items()}
            qss_by_theme[theme] = dlg.styleSheet()
            _assert_qss_matches_tokens(dlg.styleSheet(), tk)
            # 实际渲染已刷新：对话框、输入框、滑块、普通按钮、主按钮、标签像素变化
            prev = prev_theme
            assert digests[theme]["dialog"] != digests[prev]["dialog"]
            assert digests[theme]["lineedit"] != digests[prev]["lineedit"]
            assert digests[theme]["slider"] != digests[prev]["slider"]
            assert digests[theme]["button"] != digests[prev]["button"]
            assert digests[theme]["primary"] != digests[prev]["primary"]
            assert _diff_pixels(images[prev]["dialog"], imgs["dialog"]) > 100
            assert _diff_pixels(images[prev]["lineedit"], imgs["lineedit"]) > 20
            assert _diff_pixels(images[prev]["slider"], imgs["slider"]) > 20
            assert _diff_pixels(images[prev]["button"], imgs["button"]) > 20
            assert _diff_pixels(images[prev]["primary"], imgs["primary"]) > 20
            # 72 swatch 与三个画布不因主题切换发生变化
            assert dlg._swatch_buttons[0].styleSheet() == initial_swatch_style
            assert _widget_digest(dlg._swatch_buttons[0]) == initial_swatch_digest
            assert {n: _widget_digest(w) for n, w in
                    (("sv", dlg._sv), ("hue", dlg._hue_bar), ("preview", dlg._preview))} == initial_canvas
            prev_theme = theme

        # 五种主题 QSS 与整窗渲染均互不相同；每个受 QSS 覆盖控件也都有多种实际渲染
        assert len(set(qss_by_theme.values())) == 5
        assert len({digests[t]["dialog"] for t in ("glass", "dark", "light", "custom", "bright")}) == 5
        for name in ("label", "lineedit", "slider", "button", "primary"):
            assert len({digests[t][name] for t in ("glass", "dark", "light", "custom", "bright")}) >= 2, name

        # cancel_preview 回滚到 preview 前 glass：QSS 与渲染像素精确恢复
        repolish_calls.clear()
        probe.style_changed.clear()
        mgr.cancel_preview()
        assert mgr.preview_active is False
        assert current_tokens().style == "glass"
        assert dlg.styleSheet() == initial_qss
        assert dlg._theme_tokens.to_dict() == current_tokens().to_dict()
        assert len(repolish_calls) == len(set(repolish_calls)) == 34
        assert set(repolish_calls) == set(expected_ids)
        assert all(probe.style_changed.get(id(w), 0) >= 1 for w in styled)
        qapp.processEvents()
        for name, w in widgets:
            assert _image_digest(_grab_image(w)) == digests["glass"][name], name
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 7b. QLineEdit 焦点态与 QPushButton 禁用态的实际渲染刷新
# ----------------------------------------------------------------------
def test_focus_and_disabled_button_states_render_for_each_theme(qapp, isolated_manager):
    mgr = isolated_manager
    dlg = _make_dialog(qapp)
    try:
        hex_edit = dlg._hex
        cancel, _ok = _cancel_ok_buttons(dlg)
        btn = _quick_buttons(dlg)["互补色"]

        # 构造失焦 -> 聚焦状态，验证 QLineEdit:focus 规则真实影响渲染
        cancel.setFocus()
        qapp.processEvents()
        assert not hex_edit.hasFocus()
        unfocused_img = _grab_image(hex_edit)
        hex_edit.setFocus()
        qapp.processEvents()
        assert hex_edit.hasFocus()
        focused_img = _grab_image(hex_edit)
        assert _image_digest(focused_img) != _image_digest(unfocused_img)
        assert _diff_pixels(unfocused_img, focused_img) > 10

        # 保持焦点状态切换主题：焦点边框随当前 Token accent 立即刷新
        mgr.preview(THEME_CONFIGS["dark"])
        qapp.processEvents()
        assert hex_edit.hasFocus()
        dark_focus = _grab_image(hex_edit)
        assert _diff_pixels(focused_img, dark_focus) > 10
        assert _prop(_rule(dlg.styleSheet(), "QLineEdit:focus"), "border").endswith(
            _color_rgba(current_tokens().accent, current_tokens().alpha_for(170)))

        # 禁用态按钮在 dark -> light 主题切换时真实重绘，且与启用态渲染不同
        btn.setEnabled(False)
        qapp.processEvents()
        dark_disabled = _grab_image(btn)
        assert not btn.isEnabled()
        mgr.preview(THEME_CONFIGS["light"])
        qapp.processEvents()
        assert not btn.isEnabled()
        light_disabled = _grab_image(btn)
        assert _diff_pixels(dark_disabled, light_disabled) > 10
        cancel.setFocus()
        qapp.processEvents()
        light_unfocused = _grab_image(hex_edit)
        assert _diff_pixels(light_unfocused, dark_focus) > 10
        btn.setEnabled(True)
        qapp.processEvents()
        light_enabled = _grab_image(btn)
        assert _diff_pixels(light_disabled, light_enabled) > 10
        # 亮色自定义底：聚焦输入框仍是深色 canvas 浅字，且渲染随 bright 主题刷新
        mgr.preview(THEME_CONFIGS["bright"])
        qapp.processEvents()
        bright_enabled = _grab_image(btn)
        assert _diff_pixels(light_enabled, bright_enabled) > 10
        line_fg = _prop(_rule(dlg.styleSheet(), "QLineEdit"), "color")
        assert _rgba_luma(line_fg) > 200
        mgr.cancel_preview()
        qapp.processEvents()
        assert dlg.styleSheet() == cp._picker_qss(current_tokens())
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 8. commit 保持 + 落盘 + 新窗口继承当前主题
# ----------------------------------------------------------------------
def test_commit_keeps_qss_and_new_window_inherits_current_theme(qapp, isolated_manager, tmp_path):
    mgr = isolated_manager
    dlg = _make_dialog(qapp)
    dlg2 = None
    dlg3 = None
    dlg4 = None
    try:
        expected_ids = {id(w) for w in _styled_widgets(dlg)}
        repolish_calls: list[int] = []
        orig_repolish = dlg._repolish_widget

        def spy_repolish(widget):
            repolish_calls.append(id(widget))
            orig_repolish(widget)

        dlg._repolish_widget = spy_repolish

        mgr.preview(THEME_CONFIGS["dark"])
        dark_qss = cp._picker_qss(current_tokens())
        qapp.processEvents()
        dark_dlg_img = _grab_image(dlg)
        assert dlg.styleSheet() == dark_qss and mgr.preview_active is True

        repolish_calls.clear()
        mgr.commit()
        assert mgr.preview_active is False
        assert mgr.config.style == "dark" and mgr.saved_config.style == "dark"
        assert (tmp_path / "aux_appearance.json").is_file()
        assert AuxAppearanceStore(tmp_path / "aux_appearance.json").load().style == "dark"
        assert current_tokens().style == "dark"
        assert dlg.styleSheet() == dark_qss == cp._picker_qss(current_tokens())
        assert dlg._theme_tokens.to_dict() == current_tokens().to_dict()
        assert set(repolish_calls) == expected_ids and len(repolish_calls) == 34
        qapp.processEvents()
        assert _image_digest(_grab_image(dlg)) == _image_digest(dark_dlg_img)
        dark_label_digest = _widget_digest(dlg._alpha_label)
        dark_slider_digest = _widget_digest(dlg._sliders["A"][0])

        # commit 后新建窗口直接继承已提交的 dark 主题（无需等待主题变化）
        dlg2 = _make_dialog(qapp)
        assert dlg2.styleSheet() == dark_qss
        assert dlg2._theme_tokens.style == "dark"
        assert dlg2._theme_tokens.to_dict() == current_tokens().to_dict()
        qapp.processEvents()
        assert cp._picker_qss(current_tokens()) == dark_qss
        assert _widget_digest(dlg2._sv) == CANVAS_GRAB_SHA["sv"]
        assert _widget_digest(dlg2._swatch_buttons[0]) == SWATCH_GRAB_SHA[0]

        # preview light 期间新建窗口继承当前 preview 主题；cancel 后全部恢复 dark
        mgr.preview(THEME_CONFIGS["light"])
        light_qss = cp._picker_qss(current_tokens())
        assert current_tokens().style == "light"
        qapp.processEvents()
        light_dlg_img = _grab_image(dlg)
        assert dlg.styleSheet() == light_qss and light_qss != dark_qss
        assert _image_digest(light_dlg_img) != _image_digest(dark_dlg_img)
        dlg3 = _make_dialog(qapp)
        assert dlg3.styleSheet() == light_qss and dlg3._theme_tokens.style == "light"
        mgr.cancel_preview()
        assert current_tokens().style == "dark"
        assert dlg.styleSheet() == dark_qss
        assert dlg3.styleSheet() == dark_qss and dlg3._theme_tokens.style == "dark"
        qapp.processEvents()
        assert dlg.styleSheet() == dark_qss
        assert dlg._theme_tokens.to_dict() == current_tokens().to_dict()
        assert dlg._theme_tokens.style == "dark"
        assert _widget_digest(dlg._alpha_label) == dark_label_digest
        assert _widget_digest(dlg._sliders["A"][0]) == dark_slider_digest
        _dispose_dialog(dlg3, qapp)
        dlg3 = None

        # 未经 preview 直接 commit(light)：同样立即刷新 QSS / repolish / 实际渲染并落盘
        repolish_calls.clear()
        mgr.commit(THEME_CONFIGS["light"])
        assert mgr.preview_active is False and mgr.config.style == "light"
        assert AuxAppearanceStore(tmp_path / "aux_appearance.json").load().style == "light"
        assert dlg.styleSheet() == light_qss == cp._picker_qss(current_tokens())
        assert dlg2.styleSheet() == light_qss
        assert dlg._theme_tokens.style == "light"
        assert set(repolish_calls) == expected_ids and len(repolish_calls) == 34
        qapp.processEvents()
        assert _image_digest(_grab_image(dlg)) != _image_digest(dark_dlg_img)
        dlg4 = _make_dialog(qapp)
        assert dlg4.styleSheet() == light_qss and dlg4._theme_tokens.style == "light"
    finally:
        for d in (dlg4, dlg3, dlg2, dlg):
            if d is not None:
                _dispose_dialog(d, qapp)


# ----------------------------------------------------------------------
# 9. 布局 / 控件类型数量 / 几何 / 对象身份在主题切换下保持不变
# ----------------------------------------------------------------------
def test_layout_canvas_types_counts_and_geometry_preserved_across_themes(qapp, isolated_manager):
    mgr = isolated_manager
    dlg = _make_dialog(qapp)
    try:
        assert (dlg.width(), dlg.height(), dlg.minimumWidth(), dlg.maximumWidth()) == (CW, CH, CW, CW)
        assert (dlg.minimumHeight(), dlg.maximumHeight()) == (CH, CH)
        assert _layout_signature(dlg) == LAYOUT_BASELINE
        counts = _counts(dlg)
        assert counts == {"QLabel": 16, "QLineEdit": 1, "QSlider": 7,
                          "QPushButton": 81, "all_QWidget_children": 108}
        assert len(_styled_widgets(dlg)) == 34
        assert len(dlg._swatch_buttons) == 72
        assert len(_swatches(dlg)) == 72

        # 三个功能画布的真实类名 / 类型 / 数量 / 几何与固定尺寸
        assert type(dlg._sv) is _SVSquare
        assert type(dlg._hue_bar) is _HueBar
        assert type(dlg._preview) is _Preview
        assert _SVSquare is not QWidget and _HueBar is not QWidget and _Preview is not QWidget
        for cls in (_SVSquare, _HueBar, _Preview):
            assert not issubclass(cls, (QLabel, QPushButton, QLineEdit, QSlider))
        assert len(dlg.findChildren(_SVSquare)) == 1
        assert len(dlg.findChildren(_HueBar)) == 1
        assert len(dlg.findChildren(_Preview)) == 1
        assert dlg._sv.parent() is dlg and dlg._hue_bar.parent() is dlg and dlg._preview.parent() is dlg
        assert _rect(dlg._sv) == CANVAS_GEOMETRY["sv"]
        assert _rect(dlg._hue_bar) == CANVAS_GEOMETRY["hue"]
        assert _rect(dlg._preview) == CANVAS_GEOMETRY["preview"]
        assert (dlg._sv.width(), dlg._sv.height(), dlg._sv.minimumWidth(), dlg._sv.maximumWidth(),
                dlg._sv.minimumHeight(), dlg._sv.maximumHeight()) == (200, 150, 200, 200, 150, 150)
        assert (dlg._hue_bar.width(), dlg._hue_bar.height(), dlg._hue_bar.minimumWidth(),
                dlg._hue_bar.maximumWidth(), dlg._hue_bar.minimumHeight(),
                dlg._hue_bar.maximumHeight()) == (200, 16, 200, 200, 16, 16)
        assert (dlg._preview.width(), dlg._preview.height(), dlg._preview.minimumWidth(),
                dlg._preview.maximumWidth(), dlg._preview.minimumHeight(),
                dlg._preview.maximumHeight()) == (200, 44, 200, 200, 44, 44)
        assert dlg._sv.cursor().shape() == Qt.CursorShape.CrossCursor
        assert dlg._hue_bar.cursor().shape() == Qt.CursorShape.PointingHandCursor

        # 72 swatch 几何 / 网格位置基线
        grid = _swatch_grid(dlg)
        for i, sw in enumerate(_swatches(dlg)):
            assert sw is dlg._swatch_buttons[i]
            assert sw.parent() is dlg
            assert _rect(sw) == [28 + 33 * (i % 12), 474 + 18 * (i // 12), 21, 16]
            assert grid.getItemPosition(i)[:2] == (i // 12, i % 12)
            assert (sw.minimumSize().width(), sw.minimumSize().height(),
                    sw.maximumSize().width(), sw.maximumSize().height()) == (21, 16, 21, 16)

        # 原有文字 / 滑块范围 / 按钮结构
        labels = [w.text() for w in dlg.findChildren(QLabel)]
        assert labels == [
            "HEX", "RGBA 56,232,255,255 · 100%",
            "透明", "255", "色相", "186", "饱和", "199", "明度", "255",
            "红", "56", "绿", "232", "蓝", "255",
        ]
        assert list(dlg._sliders.keys()) == ["A", "H", "S", "V", "R", "G", "B"]
        assert dlg._hex.maxLength() == 9 and dlg._hex.placeholderText() == "AARRGGBB"
        for key, maxv in (("A", 255), ("H", 359), ("S", 255), ("V", 255), ("R", 255), ("G", 255), ("B", 255)):
            sl, lbl = dlg._sliders[key]
            assert (sl.minimum(), sl.maximum(), sl.height()) == (0, maxv, 18)
            assert lbl.width() == 34
        quick = _quick_buttons(dlg)
        assert list(quick.keys()) == ["互补色", "反相", "提亮", "压暗", "去饱和", "随机", "还原"]
        cancel, ok = _cancel_ok_buttons(dlg)
        assert (cancel.text(), cancel.width(), cancel.height()) == ("取消", 78, 28)
        assert (ok.text(), ok.width(), ok.height(), ok.objectName()) == ("确定", 90, 28, "primaryButton")
        # 顶层 QSS 控件不是统一灰：主按钮 objectName 与普通按钮不同
        assert ok.objectName() == "primaryButton"

        # 主题切换后所有对象身份、几何、布局、数量、类型、文字、业务值完全不变
        widget_ids_before = [id(w) for w in dlg.findChildren(QWidget)]
        object_links = {
            "sv": dlg._sv, "hue": dlg._hue_bar, "preview": dlg._preview,
            "hex": dlg._hex, "swatches": list(dlg._swatch_buttons),
            "styled": list(_styled_widgets(dlg)),
        }
        inventory_before = _inventory(dlg)
        state_before = (dlg.selected_color().getRgb(), (dlg.hue, dlg.sat, dlg.val, dlg.alpha), dlg._hex.text())

        for theme in ("dark", "light", "custom", "bright", "glass"):
            mgr.preview(THEME_CONFIGS[theme])
            qapp.processEvents()
            tk = current_tokens()
            assert dlg._theme_tokens.to_dict() == tk.to_dict()
            assert dlg._theme_tokens.is_bright_surface == tk.is_bright_surface
            assert _layout_signature(dlg) == LAYOUT_BASELINE
            assert _counts(dlg) == counts
            assert [id(w) for w in dlg.findChildren(QWidget)] == widget_ids_before
            assert _inventory(dlg) == inventory_before
            assert dlg._sv is object_links["sv"] and dlg._hue_bar is object_links["hue"]
            assert dlg._preview is object_links["preview"] and dlg._hex is object_links["hex"]
            assert [id(w) for w in dlg._swatch_buttons] == [id(w) for w in object_links["swatches"]]
            assert [id(w) for w in _styled_widgets(dlg)] == [id(w) for w in object_links["styled"]]
            assert _rect(dlg._sv) == CANVAS_GEOMETRY["sv"]
            assert _rect(dlg._hue_bar) == CANVAS_GEOMETRY["hue"]
            assert _rect(dlg._preview) == CANVAS_GEOMETRY["preview"]
            assert [w.text() for w in dlg.findChildren(QLabel)] == labels
            assert (dlg.selected_color().getRgb(), (dlg.hue, dlg.sat, dlg.val, dlg.alpha), dlg._hex.text()) == state_before
            assert len(dlg._swatch_buttons) == 72
            assert _counts(dlg)["all_QWidget_children"] == 108
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 10. 三个功能画布保护：源码、绘制算法、尺寸渲染、颜色计算、鼠标交互
# ----------------------------------------------------------------------
def test_canvas_sources_paint_rendering_and_interactions_unchanged(qapp, isolated_manager):
    # 源码/方法哈希与改造前备份完全一致
    for name, cls in (("_SVSquare", _SVSquare), ("_HueBar", _HueBar), ("_Preview", _Preview)):
        assert _class_source_sha(cls) == CLASS_SOURCE_SHA[name], name
        for mname, expected in CLASS_METHOD_SHA[name].items():
            assert mname in cls.__dict__, f"{name}.{mname} 必须仍是本类自有实现"
            assert _func_source_sha(cls.__dict__[mname]) == expected, f"{name}.{mname} 源码被改动"
    assert _sha_bytes(inspect.getsource(cp._palette).encode("utf-8")) == PALETTE_FUNC_SHA

    # 五个主题下分别实例化：画布与对话框裁剪区域像素与改造前基线逐字节一致
    for theme, cfg in THEME_CONFIGS.items():
        isolated_manager.preview(cfg)
        dlg = _make_dialog(qapp)
        try:
            qss = dlg.styleSheet()
            for forbidden in ("_SVSquare", "_HueBar", "_Preview"):
                assert forbidden not in qss
            dlg_img = dlg.grab().toImage()
            for cname, w in (("sv", dlg._sv), ("hue", dlg._hue_bar), ("preview", dlg._preview)):
                assert type(w).__name__ == {"sv": "_SVSquare", "hue": "_HueBar", "preview": "_Preview"}[cname]
                assert w.styleSheet() == ""
                assert w.objectName() == ""
                assert _rect(w) == CANVAS_GEOMETRY[cname]
                assert _image_digest(w.grab().toImage()) == CANVAS_GRAB_SHA[cname], (theme, cname)
                assert _image_digest(dlg_img.copy(w.geometry())) == CANVAS_CROP_SHA[cname], (theme, cname)
        finally:
            _dispose_dialog(dlg, qapp)

    # 交互与绘制更新链路（使用 preview 回滚到初始配置）
    isolated_manager.cancel_preview()
    dlg = _make_dialog(qapp)
    try:
        assert _widget_digest(dlg._sv) == CANVAS_GRAB_SHA["sv"]
        assert _widget_digest(dlg._hue_bar) == CANVAS_GRAB_SHA["hue"]
        assert _widget_digest(dlg._preview) == CANVAS_GRAB_SHA["preview"]

        # _SVSquare 点击 (5,5) -> hue 保持 186，sat=6，val=246
        QTest.mouseClick(dlg._sv, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
        qapp.processEvents()
        assert (dlg.hue, dlg.sat, dlg.val) == (186, 6, 246)
        assert _rgba(dlg.selected_color()) == [240, 245, 246, 255]
        assert _widget_digest(dlg._sv) != CANVAS_GRAB_SHA["sv"]
        dlg._q_restore()
        qapp.processEvents()
        assert _rgba(dlg.selected_color()) == list(INITIAL_RGBA)
        assert _widget_digest(dlg._sv) == CANVAS_GRAB_SHA["sv"]

        # _SVSquare 点击 (150,120) -> hue 186，sat=191，val=50
        QTest.mouseClick(dlg._sv, Qt.LeftButton, Qt.NoModifier, QPoint(150, 120))
        qapp.processEvents()
        assert (dlg.hue, dlg.sat, dlg.val) == (186, 191, 50)
        assert _rgba(dlg.selected_color()) == [13, 46, 50, 255]
        dlg._q_restore()
        qapp.processEvents()

        # _SVSquare 按住拖动：mouseMoveEvent 使用 LeftButton 才更新
        QTest.mousePress(dlg._sv, Qt.LeftButton, Qt.NoModifier, QPoint(20, 20))
        _send_mouse_move(dlg._sv, 160, 110, Qt.LeftButton)
        qapp.processEvents()
        assert (dlg.hue, dlg.sat, dlg.val) == (186, 204, 68)
        QTest.mouseRelease(dlg._sv, Qt.LeftButton, Qt.NoModifier, QPoint(160, 110))
        before_move = (dlg.sat, dlg.val)
        _send_mouse_move(dlg._sv, 10, 10, Qt.NoButton)
        assert (dlg.sat, dlg.val) == before_move
        dlg._q_restore()
        qapp.processEvents()

        # _HueBar 点击中心 -> hue 180，颜色 (56,255,255,255)
        QTest.mouseClick(dlg._hue_bar, Qt.LeftButton, Qt.NoModifier, QPoint(100, 5))
        qapp.processEvents()
        assert dlg.hue == 180
        assert _rgba(dlg.selected_color()) == [56, 255, 255, 255]
        assert _widget_digest(dlg._hue_bar) != CANVAS_GRAB_SHA["hue"]
        dlg._q_restore()
        qapp.processEvents()
        assert _widget_digest(dlg._hue_bar) == CANVAS_GRAB_SHA["hue"]

        # _HueBar 拖动 -> hue 跟随 x 改变；还原后渲染精确恢复
        QTest.mousePress(dlg._hue_bar, Qt.LeftButton, Qt.NoModifier, QPoint(20, 8))
        _send_mouse_move(dlg._hue_bar, 150, 8, Qt.LeftButton)
        qapp.processEvents()
        assert dlg.hue == 270
        QTest.mouseRelease(dlg._hue_bar, Qt.LeftButton, Qt.NoModifier, QPoint(150, 8))
        before_move = dlg.hue
        _send_mouse_move(dlg._hue_bar, 10, 8, Qt.NoButton)
        assert dlg.hue == before_move
        dlg._q_restore()
        qapp.processEvents()
        assert dlg.hue == 186

        # _Preview 反映原始色（左半）与当前选择色（右半）
        pv_img = dlg._preview.grab().toImage()
        assert _rgba(pv_img.pixelColor(50, 22)) == list(INITIAL_RGBA)
        assert _rgba(pv_img.pixelColor(150, 22)) == list(INITIAL_RGBA)
        QTest.mouseClick(dlg._swatch_buttons[24], Qt.LeftButton)
        qapp.processEvents()
        assert _rgba(dlg.selected_color()) == [0, 255, 0, 255]
        assert _widget_digest(dlg._preview) != CANVAS_GRAB_SHA["preview"]
        pv_img = dlg._preview.grab().toImage()
        assert _rgba(pv_img.pixelColor(50, 22)) == list(INITIAL_RGBA)
        assert _rgba(pv_img.pixelColor(150, 22)) == [0, 255, 0, 255]
        dlg._q_restore()
        qapp.processEvents()
        assert _widget_digest(dlg._preview) == CANVAS_GRAB_SHA["preview"]
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 11. 72 个逐色 swatch 完整保护：数量 / 原始色 / 样式 / 布局 / 渲染 / 点击
# ----------------------------------------------------------------------
def test_swatch_72_colors_styles_rendering_layout_and_clicks_unchanged(qapp, isolated_manager):
    mgr = isolated_manager
    previews: list[list[int]] = []

    def on_preview(c):
        previews.append(_rgba(c))

    dlg = _make_dialog(qapp, on_preview=on_preview)
    try:
        swatches = _swatches(dlg)
        assert swatches == dlg._swatch_buttons
        assert len(swatches) == 72
        assert tuple(tuple(_rgba(c)) for c in cp._PALETTE) == PALETTE_BASELINE

        dialog_img = dlg.grab().toImage()
        for i, (sw, col) in enumerate(zip(swatches, PALETTE_BASELINE)):
            r, g, b, _a = col
            assert sw.styleSheet() == swatch_qss(r, g, b), i
            assert _rect(sw) == [28 + 33 * (i % 12), 474 + 18 * (i // 12), 21, 16], i
            assert (sw.width(), sw.height()) == (21, 16)
            assert _widget_digest(sw) == SWATCH_GRAB_SHA[i], i
            center = sw.mapTo(dlg, QPoint(10, 8))
            px = dialog_img.pixelColor(center.x(), center.y())
            assert [px.red(), px.green(), px.blue()] == [r, g, b], i

        # 逐个点击 72 色块：选色、HEX、透明度标签、回调均与原实现一致
        # 首次点击会先因 _hex 失焦触发 editingFinished（原实现既有行为），随后才是 swatch 选色回调。
        for i, (sw, col) in enumerate(zip(swatches, PALETTE_BASELINE)):
            r, g, b, _a = col
            before_count = len(previews)
            QTest.mouseClick(sw, Qt.LeftButton)
            qapp.processEvents()
            assert _rgba(dlg.selected_color()) == [r, g, b, 255], i
            assert _rgba(dlg.current_color()) == [r, g, b, 255], i
            assert dlg._hex.text() == f"FF{r:02X}{g:02X}{b:02X}", i
            assert dlg._alpha_label.text() == f"RGBA {r},{g},{b},255 · 100%", i
            assert previews[-1] == [r, g, b, 255], i
            if i == 0:
                assert previews[before_count:-1] in ([], [list(INITIAL_RGBA)])
                assert len(previews) - before_count in (1, 2)
            else:
                assert len(previews) == before_count + 1, i
            previews.clear()
        assert previews == []
        dlg._q_restore()
        qapp.processEvents()
        assert _rgba(dlg.selected_color()) == list(INITIAL_RGBA)
        previews.clear()

        # 保留 alpha=64 时逐色点击：RGB 取 swatch 原色、alpha 保持不变
        dlg._sliders["A"][0].setValue(64)
        qapp.processEvents()
        assert dlg.alpha == 64
        for i, (sw, col) in enumerate(zip(swatches, PALETTE_BASELINE)):
            r, g, b, _a = col
            QTest.mouseClick(sw, Qt.LeftButton)
            qapp.processEvents()
            assert _rgba(dlg.selected_color()) == [r, g, b, 64], i
            assert dlg._hex.text() == f"40{r:02X}{g:02X}{b:02X}", i
            assert dlg._alpha_label.text() == f"RGBA {r},{g},{b},64 · 25%", i
        dlg._q_restore()
        qapp.processEvents()
        assert _rgba(dlg.selected_color()) == list(INITIAL_RGBA)

        # 任意主题切换后 swatch 数量 / 样式 / 渲染 / 点击选色完全不变
        for theme in ("dark", "light", "custom", "bright", "glass"):
            mgr.preview(THEME_CONFIGS[theme])
            qapp.processEvents()
            assert len(dlg._swatch_buttons) == 72
            cur = _swatches(dlg)
            assert cur == swatches and len(cur) == 72
            for i, (sw, col) in enumerate(zip(cur, PALETTE_BASELINE)):
                r, g, b, _a = col
                assert sw.styleSheet() == swatch_qss(r, g, b), (theme, i)
                assert _widget_digest(sw) == SWATCH_GRAB_SHA[i], (theme, i)
            QTest.mouseClick(cur[24], Qt.LeftButton)
            qapp.processEvents()
            assert _rgba(dlg.selected_color()) == [0, 255, 0, 255], theme
            dlg._q_restore()
            qapp.processEvents()
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 12. 主题切换不改变业务状态与确定性交互结果
# ----------------------------------------------------------------------
def test_theme_switches_keep_business_state_and_deterministic_interactions(qapp, isolated_manager):
    mgr = isolated_manager
    previews: list[list[int]] = []
    dlg = _make_dialog(qapp, on_preview=lambda c: previews.append(_rgba(c)))
    try:
        # 初始状态基线
        assert _rgba(dlg.current_color()) == [56, 232, 255, 255]
        assert _rgba(dlg.selected_color()) == [56, 232, 255, 255]
        assert dlg._hex.text() == "FF38E8FF"
        assert dlg._alpha_label.text() == "RGBA 56,232,255,255 · 100%"
        assert (dlg.hue, dlg.sat, dlg.val, dlg.alpha) == (186, 199, 255, 255)
        assert {k: sl.value() for k, (sl, _l) in dlg._sliders.items()} == {
            "A": 255, "H": 186, "S": 199, "V": 255, "R": 56, "G": 232, "B": 255,
        }
        assert previews == []

        # set_hsv / hex 输入 / 快捷动作 / 随机 / 还原 基线
        dlg.set_hsv(hue=120, sat=200, val=180)
        qapp.processEvents()
        assert _rgba(dlg.current_color()) == [39, 180, 39, 255]
        assert (dlg.hue, dlg.sat, dlg.val) == (120, 200, 180)
        assert len(previews) == 1

        dlg._hex.setText("80FF0000")
        dlg._hex_entered()
        qapp.processEvents()
        assert _rgba(dlg.selected_color()) == [255, 0, 0, 128]
        dlg._q_invert()
        assert _rgba(dlg.selected_color()) == [0, 255, 255, 128]
        dlg._q_hsv(dv=+28)
        assert _rgba(dlg.selected_color()) == [0, 255, 255, 128]
        dlg._q_hsv(sat_scale=0.28)
        assert _rgba(dlg.selected_color()) == [184, 255, 255, 128]
        dlg._q_complement()
        assert dlg.hue == 0
        dlg._q_restore()
        qapp.processEvents()
        assert _rgba(dlg.selected_color()) == [56, 232, 255, 255]
        dlg._q_random()
        assert dlg.selected_color().isValid()
        dlg._q_restore()
        qapp.processEvents()

        # 主题预览只改变外观：业务色 / HSV / 滑块 / 文本 / 回调次数不变
        state_before = (_rgba(dlg.selected_color()), (dlg.hue, dlg.sat, dlg.val, dlg.alpha),
                        dlg._hex.text(), dlg._alpha_label.text(),
                        [sl.value() for sl, _l in dlg._sliders.values()], len(previews),
                        [b.text() for b in _styled_widgets(dlg)[1:] if isinstance(b, QPushButton)],
                        [lbl.text() for lbl in dlg.findChildren(QLabel)])
        for theme in ("dark", "light", "custom", "bright", "glass"):
            mgr.preview(THEME_CONFIGS[theme])
            qapp.processEvents()
            assert dlg._theme_tokens.style == current_tokens().style
            state_now = (_rgba(dlg.selected_color()), (dlg.hue, dlg.sat, dlg.val, dlg.alpha),
                         dlg._hex.text(), dlg._alpha_label.text(),
                         [sl.value() for sl, _l in dlg._sliders.values()], len(previews),
                         [b.text() for b in _styled_widgets(dlg)[1:] if isinstance(b, QPushButton)],
                         [lbl.text() for lbl in dlg.findChildren(QLabel)])
            assert state_now == state_before, theme

        # 主题切换后逐步执行确定性交互，结果与改造前基线一致
        mgr.preview(THEME_CONFIGS["light"])
        qapp.processEvents()
        QTest.mouseClick(dlg._sv, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
        qapp.processEvents()
        assert (dlg.hue, dlg.sat, dlg.val) == (186, 6, 246)
        assert _rgba(dlg.selected_color()) == [240, 245, 246, 255]
        dlg._q_restore()
        QTest.mouseClick(dlg._sv, Qt.LeftButton, Qt.NoModifier, QPoint(150, 120))
        qapp.processEvents()
        assert (dlg.hue, dlg.sat, dlg.val) == (186, 191, 50)
        assert _rgba(dlg.selected_color()) == [13, 46, 50, 255]
        dlg._q_restore()
        QTest.mouseClick(dlg._hue_bar, Qt.LeftButton, Qt.NoModifier, QPoint(100, 5))
        qapp.processEvents()
        assert dlg.hue == 180 and _rgba(dlg.selected_color()) == [56, 255, 255, 255]
        dlg._q_restore()
        qapp.processEvents()

        dlg._sliders["A"][0].setValue(64)
        qapp.processEvents()
        assert dlg.alpha == 64 and _rgba(dlg.selected_color()) == [56, 232, 255, 64]
        assert dlg._sliders["A"][1].text() == "64"
        dlg._sliders["H"][0].setValue(100)
        qapp.processEvents()
        assert dlg.hue == 100 and _rgba(dlg.selected_color()) == [122, 255, 56, 64]
        assert dlg._sliders["H"][1].text() == "100"
        dlg._q_restore()
        qapp.processEvents()
        dlg._sliders["R"][0].setValue(33)
        qapp.processEvents()
        assert _rgba(dlg.selected_color()) == [33, 232, 255, 255]
        assert dlg._sliders["R"][1].text() == "33"
        dlg._q_restore()
        qapp.processEvents()

        # 快捷按钮真实点击仍生效
        quick = _quick_buttons(dlg)
        QTest.mouseClick(quick["反相"], Qt.LeftButton)
        qapp.processEvents()
        assert _rgba(dlg.selected_color()) == [199, 23, 0, 255]
        QTest.mouseClick(quick["还原"], Qt.LeftButton)
        qapp.processEvents()
        assert _rgba(dlg.selected_color()) == [56, 232, 255, 255]

        # 关闭交互：取消 / Esc / 关闭符号 / 确定 均保持原结果
        QTest.mouseClick(_cancel_ok_buttons(dlg)[0], Qt.LeftButton)
        qapp.processEvents()
        assert dlg.result() == QDialog.Rejected and not dlg.isVisible()
        assert _rgba(dlg.selected_color()) == [56, 232, 255, 255]
        assert dlg.styleSheet() == cp._picker_qss(current_tokens())
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 13. repolish 正确执行（unpolish + polish + update，仅主题控件）
# ----------------------------------------------------------------------
def test_repolish_executed_for_window_and_styled_controls_only(qapp, isolated_manager):
    mgr = isolated_manager
    dlg = _make_dialog(qapp)
    try:
        styled = _styled_widgets(dlg)
        expected_ids = [id(w) for w in styled]
        swatch_ids = {id(w) for w in dlg._swatch_buttons}
        canvas_ids = {id(dlg._sv), id(dlg._hue_bar), id(dlg._preview)}
        all_ids = {id(dlg)} | {id(w) for w in dlg.findChildren(QWidget)}
        assert len(styled) == 34
        assert len(swatch_ids) == 72 and len(canvas_ids) == 3
        assert set(expected_ids) | swatch_ids | canvas_ids == all_ids
        assert (set(expected_ids) & swatch_ids) == set()
        assert (set(expected_ids) & canvas_ids) == set()
        assert (swatch_ids & canvas_ids) == set()

        # _repolish_widget 的顺序必须是 unpolish -> polish -> update
        orig_repolish = dlg._repolish_widget
        events: list[str] = []

        class _RecStyle:
            def unpolish(self, _w):
                events.append("unpolish")

            def polish(self, _w):
                events.append("polish")

        class _RecWidget:
            def style(self):
                return _RecStyle()

            def update(self):
                events.append("update")

        orig_repolish(_RecWidget())
        assert events == ["unpolish", "polish", "update"]

        calls: list[int] = []

        def spy(widget):
            calls.append(id(widget))
            orig_repolish(widget)

        dlg._repolish_widget = spy
        probe = _install_probe(styled + dlg._swatch_buttons + [dlg._sv, dlg._hue_bar, dlg._preview])
        swatch_style = [sw.styleSheet() for sw in dlg._swatch_buttons]
        swatch_digest = [_widget_digest(sw) for sw in dlg._swatch_buttons]
        canvas_digest = {n: _widget_digest(w) for n, w in
                         (("sv", dlg._sv), ("hue", dlg._hue_bar), ("preview", dlg._preview))}

        # 直接调用 hook：34 个主题控件按固定顺序各 repolish 一次，不触碰 72 swatch 与 3 画布
        dlg._on_aux_theme_changed()
        assert calls == expected_ids
        assert len(set(calls)) == 34
        for w in styled:
            assert w.style() is not None
            assert probe.style_changed.get(id(w), 0) >= 1
        assert dlg.styleSheet() == cp._picker_qss(current_tokens())
        assert [sw.styleSheet() for sw in dlg._swatch_buttons] == swatch_style
        assert [_widget_digest(sw) for sw in dlg._swatch_buttons] == swatch_digest
        assert {n: _widget_digest(w) for n, w in
                (("sv", dlg._sv), ("hue", dlg._hue_bar), ("preview", dlg._preview))} == canvas_digest

        # 通过 manager preview 再验证：同样仅 34 个主题控件，各一次 repolish + StyleChange
        calls.clear()
        probe.style_changed.clear()
        mgr.preview(THEME_CONFIGS["dark"])
        assert set(calls) == set(expected_ids) and len(calls) == len(set(calls)) == 34
        for w in styled:
            assert probe.style_changed.get(id(w), 0) >= 1
        assert dlg._theme_tokens.style == "dark"
        assert dlg.styleSheet() == cp._picker_qss(current_tokens())
        assert [sw.styleSheet() for sw in dlg._swatch_buttons] == swatch_style
        assert [_widget_digest(sw) for sw in dlg._swatch_buttons] == swatch_digest
        assert {n: _widget_digest(w) for n, w in
                (("sv", dlg._sv), ("hue", dlg._hue_bar), ("preview", dlg._preview))} == canvas_digest
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 14. 多次主题切换不产生重复刷新 / 重复连接 / QSS 叠加
# ----------------------------------------------------------------------
def test_multiple_theme_switches_do_not_duplicate_refresh_or_connections(qapp, isolated_manager):
    mgr = isolated_manager
    baseline_receivers = mgr.receivers("2changed()")
    dlg = _make_dialog(qapp)
    try:
        expected_ids = {id(w) for w in _styled_widgets(dlg)}
        calls: list[int] = []
        orig_repolish = dlg._repolish_widget

        def spy(widget):
            calls.append(id(widget))
            orig_repolish(widget)

        dlg._repolish_widget = spy
        initial_qss = dlg.styleSheet()
        qapp.processEvents()
        initial_dlg_digest = _widget_digest(dlg)
        swatch_style = [sw.styleSheet() for sw in dlg._swatch_buttons]
        swatch_digest = [_widget_digest(sw) for sw in dlg._swatch_buttons]
        canvas_digest = {n: _widget_digest(w) for n, w in
                         (("sv", dlg._sv), ("hue", dlg._hue_bar), ("preview", dlg._preview))}

        for theme in ("dark", "light", "custom", "bright", "glass", "dark", "glass"):
            calls.clear()
            mgr.preview(THEME_CONFIGS[theme])
            qapp.processEvents()
            assert set(calls) == expected_ids and len(calls) == len(set(calls)) == 34, theme
            assert dlg.styleSheet() == cp._picker_qss(current_tokens()), theme
            assert dlg._theme_tokens.style == current_tokens().style, theme
            assert dlg._theme_tokens.is_bright_surface == current_tokens().is_bright_surface, theme
            assert dlg.styleSheet().count("QLabel {") == 1
            assert dlg.styleSheet().count("QLineEdit:focus") == 1
            assert dlg.styleSheet().count("QPushButton#primaryButton {") == 1
            assert mgr.window_count() == 1
            assert mgr.receivers("2changed()") == baseline_receivers
            assert len(mgr._windows) == 1 and mgr._windows[0]() is dlg
            assert [sw.styleSheet() for sw in dlg._swatch_buttons] == swatch_style
            assert [_widget_digest(sw) for sw in dlg._swatch_buttons] == swatch_digest
            assert {n: _widget_digest(w) for n, w in
                    (("sv", dlg._sv), ("hue", dlg._hue_bar), ("preview", dlg._preview))} == canvas_digest

        # 回到 glass 与最初 QSS / 整窗渲染逐字节一致
        assert dlg.styleSheet() == initial_qss
        assert _widget_digest(dlg) == initial_dlg_digest

        # 重复 preview 同一主题不重复触发；cancel_preview 仍按一次刷新恢复
        calls.clear()
        mgr.preview(THEME_CONFIGS["glass"])
        assert calls == []
        assert dlg.styleSheet() == initial_qss
        mgr.cancel_preview()
        assert set(calls) == expected_ids and len(calls) == 34
        assert dlg.styleSheet() == initial_qss
        assert mgr.window_count() == 1
        assert mgr.receivers("2changed()") == baseline_receivers
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 15. 窗口关闭 / 销毁后无异常回调、无失效引用、无遗留连接
# ----------------------------------------------------------------------
def test_closed_and_destroyed_window_has_no_callbacks_or_stale_refs(qapp, isolated_manager, tmp_path):
    mgr = isolated_manager
    baseline_receivers = mgr.receivers("2changed()")
    dlg = _make_dialog(qapp)
    try:
        assert mgr.window_count() == 1
        assert mgr.receivers("2changed()") == baseline_receivers
        assert len(mgr._windows) == 1 and mgr._windows[0]() is dlg
        dlg_weak = weakref.ref(dlg)

        dlg.close()
        qapp.processEvents()
        assert not dlg.isVisible()
        # 关闭但未销毁：多次主题 preview / commit / cancel 安全刷新，不抛异常
        for theme in ("dark", "light", "custom", "bright", "glass"):
            mgr.preview(THEME_CONFIGS[theme])
            qapp.processEvents()
            assert dlg.styleSheet() == cp._picker_qss(current_tokens())
            assert dlg._theme_tokens.style == current_tokens().style
            assert not dlg.isVisible()
            assert dlg.windowOpacity() == 1.0
        mgr.preview(THEME_CONFIGS["dark"])
        mgr.commit()
        assert mgr.config.style == "dark"
        mgr.preview(THEME_CONFIGS["light"])
        mgr.cancel_preview()
        assert mgr.config.style == "dark"
        assert dlg.styleSheet() == cp._picker_qss(current_tokens())

        # 真正销毁：deleteLater + DeferredDelete
        dlg.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qapp.processEvents()
        del dlg
        gc.collect()
        qapp.processEvents()
        assert dlg_weak() is None
        dlg = None

        # 销毁后管理器刷新自动清理失效 weakref，不触发异常回调
        mgr.refresh_all()
        assert mgr.window_count() == 0
        for theme in ("glass", "light", "custom", "dark", "bright"):
            mgr.preview(THEME_CONFIGS[theme])
            mgr.commit()
            qapp.processEvents()
            assert mgr.window_count() == 0
        mgr.preview(THEME_CONFIGS["light"])
        mgr.cancel_preview()
        mgr.changed.emit()  # 直接再触发一次刷新
        qapp.processEvents()
        assert mgr.window_count() == 0
        assert mgr.receivers("2changed()") == baseline_receivers
        # 配置写盘仅发生在隔离 tmp_path，不触碰用户目录
        assert (tmp_path / "aux_appearance.json").is_file()
    finally:
        try:
            if dlg is not None:
                _dispose_dialog(dlg, qapp)
        except Exception:
            pass


# ----------------------------------------------------------------------
# 16. SoulSyncSettingsDialog 真实调用链路：打开 / 画布 / swatch / 确定 / 接收颜色
# ----------------------------------------------------------------------
def test_soulsync_opens_real_picker_inherits_theme_and_receives_color(qapp, isolated_manager, tmp_path):
    mgr = isolated_manager
    base_receivers = mgr.receivers("2changed()")
    # 在 preview dark 状态下打开：验证模态颜色选择器继承当前主题并动态刷新
    mgr.preview(THEME_CONFIGS["dark"])
    dark_tk = current_tokens()
    dark_qss = cp._picker_qss(dark_tk)
    changed: list[int] = []
    soul = None
    try:
        soul, cfg = _make_soul(qapp, tmp_path, on_changed=lambda: changed.append(1))
        assert soul.isVisible() and (soul.width(), soul.height()) == (740, 700)
        assert cfg.heart3d_theme == "zone" and cfg.heart3d_color == "FF38E8FF"
        base_receivers = mgr.receivers("2changed()")
        assert base_receivers == mgr.receivers("2changed()")

        def interact(p: ColorPickerDialog, data: dict) -> None:
            assert isinstance(p, ColorPickerDialog)
            data["class"] = type(p).__name__
            data["title"] = p.windowTitle()
            data["size"] = [p.width(), p.height()]
            data["visible"] = p.isVisible()
            data["modal"] = p.isModal()
            data["counts"] = _counts(p)
            data["theme_style"] = p._theme_tokens.style
            data["tokens_match"] = p._theme_tokens.to_dict() == current_tokens().to_dict()
            data["qss_match"] = p.styleSheet() == cp._picker_qss(current_tokens())
            data["qss_len"] = len(p.styleSheet())
            data["initial_selected"] = _rgba(p.selected_color())
            data["initial_hex"] = p._hex.text()
            assert p._theme_tokens.style == "dark"
            assert p._theme_tokens.to_dict() == dark_tk.to_dict()
            assert p.styleSheet() == dark_qss
            assert p.windowTitle() == "3D 心脏自选颜色"

            # _SVSquare 真实点击
            QTest.mouseClick(p._sv, Qt.LeftButton, Qt.NoModifier, QPoint(150, 120))
            QApplication.processEvents()
            data["after_sv"] = {
                "hsv": [p.hue, p.sat, p.val],
                "selected": _rgba(p.selected_color()),
                "changed": _rgba(p.selected_color()) != data["initial_selected"],
            }
            assert data["after_sv"]["hsv"] == [186, 191, 50]
            assert data["after_sv"]["selected"] == [13, 46, 50, 255]

            # _HueBar 真实点击
            QTest.mouseClick(p._hue_bar, Qt.LeftButton, Qt.NoModifier, QPoint(50, 5))
            QApplication.processEvents()
            data["after_hue"] = {
                "hue": p.hue,
                "selected": _rgba(p.selected_color()),
                "hex": p._hex.text(),
            }
            assert data["after_hue"]["hue"] == 90
            assert data["after_hue"]["selected"] == [31, 50, 13, 255]
            assert data["after_hue"]["hex"] == "FF1F320D"

            # 72 swatch 中的 24 号（绿色）真实点击，并验证 _Preview 左右半区
            assert len(p._swatch_buttons) == 72
            QTest.mouseClick(p._swatch_buttons[24], Qt.LeftButton)
            QApplication.processEvents()
            data["after_swatch_24"] = {
                "selected": _rgba(p.selected_color()),
                "hex": p._hex.text(),
                "alpha_label": p._alpha_label.text(),
                "preview_sha": _widget_digest(p._preview),
                "preview_before": CANVAS_GRAB_SHA["preview"],
            }
            assert data["after_swatch_24"]["selected"] == [0, 255, 0, 255]
            assert data["after_swatch_24"]["hex"] == "FF00FF00"
            assert data["after_swatch_24"]["alpha_label"] == "RGBA 0,255,0,255 · 100%"
            assert data["after_swatch_24"]["preview_sha"] != CANVAS_GRAB_SHA["preview"]
            pv = p._preview.grab().toImage()
            assert _rgba(pv.pixelColor(50, 22)) == list(INITIAL_RGBA)
            assert _rgba(pv.pixelColor(150, 22)) == [0, 255, 0, 255]

            # 确定按钮：返回 Accepted，真实关闭
            cancel, ok = _cancel_ok_buttons(p)
            assert ok.text() == "确定" and cancel.text() == "取消"
            QTest.mouseClick(ok, Qt.LeftButton)
            QApplication.processEvents()
            data["result"] = p.result()
            assert p.result() == QDialog.Accepted

        ret, state = _run_modal(soul._pick_custom_color, interact)
        assert ret is None
        assert state["timeout"] is False, state
        assert state["error"] is None, state["error"]
        data = state["data"]
        assert data["class"] == "ColorPickerDialog"
        assert data["title"] == "3D 心脏自选颜色"
        assert data["size"] == [CW, CH]
        assert data["visible"] is True and data["modal"] is True
        assert data["counts"] == {"QLabel": 16, "QLineEdit": 1, "QSlider": 7,
                                  "QPushButton": 81, "all_QWidget_children": 108}
        assert data["theme_style"] == "dark" and data["tokens_match"] is True and data["qss_match"] is True
        assert data["initial_selected"] == [56, 232, 255, 255]
        assert data["initial_hex"] == "FF38E8FF"
        assert data["after_sv"]["changed"] is True
        assert data["result"] == QDialog.Accepted

        # SoulSyncSettingsDialog 正确接收选定颜色并更新业务状态
        assert cfg.heart3d_theme == "custom"
        assert cfg.heart3d_color == "FF00FF00"
        assert cfg.heart3d_color_mode == "solid"
        assert soul._status_msg == "已设置自选颜色 #00FF00"
        assert len(changed) == 1
        assert soul.isVisible()
        assert _find_visible_picker() is None
        assert mgr.receivers("2changed()") == base_receivers

        # 模态结束后 cancel_preview 恢复 glass：存活窗口（含隐藏子 picker）安全刷新无异常
        mgr.cancel_preview()
        qapp.processEvents()
        assert current_tokens().style == "glass"
        assert soul.isVisible()
        assert cfg.heart3d_color == "FF00FF00"
        picker_ref = state["picker_ref"]
        assert picker_ref is not None
        picker = picker_ref()
        if picker is not None:
            assert picker.styleSheet() == cp._picker_qss(current_tokens())
            del picker
        assert _find_visible_picker() is None
    finally:
        if soul is not None:
            _dispose_soul(soul, qapp)
            soul = None
            gc.collect()
            qapp.processEvents()
        mgr.refresh_all()
        assert mgr.window_count() == 0
        assert mgr.receivers("2changed()") == base_receivers


# ----------------------------------------------------------------------
# 17. SoulSync 链路：swatch 选色 / 取消 / Esc / 多次开关 / 无连接泄漏与状态污染
# ----------------------------------------------------------------------
def test_soulsync_cancel_and_multiple_open_close_chain_without_pollution(qapp, isolated_manager, tmp_path):
    mgr = isolated_manager
    base_receivers = mgr.receivers("2changed()")
    changed: list[int] = []
    soul = None
    picker_refs: list[weakref.ref] = []
    try:
        soul, cfg = _make_soul(qapp, tmp_path, on_changed=lambda: changed.append(1))
        assert soul.isVisible()
        assert mgr.receivers("2changed()") == base_receivers
        initial_state = (cfg.heart3d_theme, cfg.heart3d_color, cfg.heart3d_color_mode,
                         cfg.heart3d_g1, soul._status_msg, len(changed))
        assert initial_state == ("zone", "FF38E8FF", "solid", "FF38E8FF", "", 0)

        # 1) 自选颜色：点击 swatch 0 后取消，状态完全不变
        def interact_cancel(p: ColorPickerDialog, data: dict) -> None:
            data["title"] = p.windowTitle()
            data["initial_selected"] = _rgba(p.selected_color())
            QTest.mouseClick(p._swatch_buttons[0], Qt.LeftButton)
            QApplication.processEvents()
            data["after_swatch"] = _rgba(p.selected_color())
            cancel, _ok = _cancel_ok_buttons(p)
            QTest.mouseClick(cancel, Qt.LeftButton)
            QApplication.processEvents()
            data["result"] = p.result()

        _ret, st1 = _run_modal(soul._pick_custom_color, interact_cancel)
        assert st1["error"] is None, st1["error"]
        assert st1["timeout"] is False
        picker_refs.append(st1["picker_ref"])
        assert st1["data"]["title"] == "3D 心脏自选颜色"
        assert st1["data"]["initial_selected"] == [56, 232, 255, 255]
        assert st1["data"]["after_swatch"] == [255, 0, 0, 255]
        assert st1["data"]["result"] == QDialog.Rejected
        assert (cfg.heart3d_theme, cfg.heart3d_color, cfg.heart3d_color_mode,
                cfg.heart3d_g1, soul._status_msg, len(changed)) == initial_state
        assert soul.isVisible() and _find_visible_picker() is None

        # 2) 渐变起始色：点击 swatch 12（黄）后确定，SoulSync 接收 g1 并记录状态
        def interact_gradient(p: ColorPickerDialog, data: dict) -> None:
            data["title"] = p.windowTitle()
            data["initial_selected"] = _rgba(p.selected_color())
            QTest.mouseClick(p._swatch_buttons[12], Qt.LeftButton)
            QApplication.processEvents()
            data["after_swatch"] = _rgba(p.selected_color())
            data["hex"] = p._hex.text()
            _cancel, ok = _cancel_ok_buttons(p)
            QTest.mouseClick(ok, Qt.LeftButton)
            QApplication.processEvents()
            data["result"] = p.result()

        _ret, st2 = _run_modal(
            lambda: soul._pick_gradient_color("heart3d_g1", "3D 心脏起始色"),
            interact_gradient,
        )
        assert st2["error"] is None, st2["error"]
        assert st2["timeout"] is False
        picker_refs.append(st2["picker_ref"])
        assert st2["data"]["title"] == "3D 心脏起始色"
        assert st2["data"]["initial_selected"] == [56, 232, 255, 255]
        assert st2["data"]["after_swatch"] == [255, 255, 0, 255]
        assert st2["data"]["hex"] == "FFFFFF00"
        assert st2["data"]["result"] == QDialog.Accepted
        assert cfg.heart3d_g1 == "FFFFFF00"
        assert cfg.heart3d_theme == "zone" and cfg.heart3d_color == "FF38E8FF"
        assert cfg.heart3d_color_mode == "solid"
        assert soul._status_msg == "3D 心脏起始色：#FFFF00"
        assert len(changed) == 1
        assert soul.isVisible()

        # 3) 自选颜色：点击 swatch 36（青）后 Esc 取消，状态与上次成功一致
        state_after_gradient = (cfg.heart3d_theme, cfg.heart3d_color, cfg.heart3d_color_mode,
                                cfg.heart3d_g1, soul._status_msg, len(changed))

        def interact_escape(p: ColorPickerDialog, data: dict) -> None:
            data["title"] = p.windowTitle()
            QTest.mouseClick(p._swatch_buttons[36], Qt.LeftButton)
            QApplication.processEvents()
            data["after_swatch"] = _rgba(p.selected_color())
            QTest.keyClick(p, Qt.Key_Escape)
            QApplication.processEvents()
            data["result"] = p.result()

        _ret, st3 = _run_modal(soul._pick_custom_color, interact_escape)
        assert st3["error"] is None, st3["error"]
        assert st3["timeout"] is False
        picker_refs.append(st3["picker_ref"])
        assert st3["data"]["title"] == "3D 心脏自选颜色"
        assert st3["data"]["after_swatch"] == [0, 255, 255, 255]
        assert st3["data"]["result"] == QDialog.Rejected
        assert (cfg.heart3d_theme, cfg.heart3d_color, cfg.heart3d_color_mode,
                cfg.heart3d_g1, soul._status_msg, len(changed)) == state_after_gradient
        assert soul.isVisible()

        # 4) 再次打开自选颜色：初始色仍为未污染的 FF38E8FF；swatch 48（蓝）确定
        def interact_accept_again(p: ColorPickerDialog, data: dict) -> None:
            data["title"] = p.windowTitle()
            data["initial_selected"] = _rgba(p.selected_color())
            QTest.mouseClick(p._swatch_buttons[48], Qt.LeftButton)
            QApplication.processEvents()
            data["after_swatch"] = _rgba(p.selected_color())
            _cancel, ok = _cancel_ok_buttons(p)
            QTest.mouseClick(ok, Qt.LeftButton)
            QApplication.processEvents()
            data["result"] = p.result()

        _ret, st4 = _run_modal(soul._pick_custom_color, interact_accept_again)
        assert st4["error"] is None, st4["error"]
        assert st4["timeout"] is False
        picker_refs.append(st4["picker_ref"])
        assert st4["data"]["title"] == "3D 心脏自选颜色"
        assert st4["data"]["initial_selected"] == [56, 232, 255, 255]
        assert st4["data"]["after_swatch"] == [0, 0, 255, 255]
        assert st4["data"]["result"] == QDialog.Accepted
        assert cfg.heart3d_theme == "custom"
        assert cfg.heart3d_color == "FF0000FF"
        assert cfg.heart3d_color_mode == "solid"
        assert cfg.heart3d_g1 == "FFFFFF00"
        assert soul._status_msg == "已设置自选颜色 #0000FF"
        assert len(changed) == 2
        assert soul.isVisible() and _find_visible_picker() is None

        # 多次开关：每个真实 picker 实例独立注册一次，无重复连接/重复注册
        assert len(picker_refs) == 4 and all(ref() is not None for ref in picker_refs)
        assert len({id(ref()) for ref in picker_refs}) == 4
        hidden = soul.findChildren(ColorPickerDialog)
        assert len(hidden) == 4
        assert all(not p.isVisible() for p in hidden)
        assert mgr.window_count() == 5  # SoulSync + 4 个已关闭的隐藏子 picker
        assert len(mgr._windows) == 5 and len({id(ref) for ref in mgr._windows}) == 5
        assert mgr.receivers("2changed()") == base_receivers
        assert len(changed) == 2
        state_after_accepts = (cfg.heart3d_theme, cfg.heart3d_color, cfg.heart3d_color_mode,
                               cfg.heart3d_g1, soul._status_msg, len(changed))

        # 隐藏的子 picker 同样能收到主题 preview / cancel 刷新且无异常回调，状态不受污染
        glass_qss = cp._picker_qss(current_tokens())
        assert all(p.styleSheet() == glass_qss and p._theme_tokens.style == "glass" for p in hidden)
        mgr.preview(THEME_CONFIGS["dark"])
        qapp.processEvents()
        dark_qss = cp._picker_qss(current_tokens())
        assert current_tokens().style == "dark"
        assert all(p.styleSheet() == dark_qss and p._theme_tokens.style == "dark" for p in hidden)
        assert soul.isVisible() and _find_visible_picker() is None
        assert (cfg.heart3d_theme, cfg.heart3d_color, cfg.heart3d_color_mode,
                cfg.heart3d_g1, soul._status_msg, len(changed)) == state_after_accepts
        mgr.cancel_preview()
        qapp.processEvents()
        assert current_tokens().style == "glass"
        assert all(p.styleSheet() == glass_qss and p._theme_tokens.style == "glass" for p in hidden)
        assert (cfg.heart3d_theme, cfg.heart3d_color, cfg.heart3d_color_mode,
                cfg.heart3d_g1, soul._status_msg, len(changed)) == state_after_accepts
        assert mgr.receivers("2changed()") == base_receivers

        # 关闭 SoulSync 后状态正常，销毁后所有子 picker 与 weakref 清理干净
        soul.close()
        qapp.processEvents()
        assert not soul.isVisible()
        del hidden
        _dispose_soul(soul, qapp)
        soul = None
        gc.collect()
        qapp.processEvents()
        mgr.refresh_all()
        assert mgr.window_count() == 0
        assert len(mgr._windows) == 0
        assert all(ref() is None for ref in picker_refs)
        assert mgr.receivers("2changed()") == base_receivers
        mgr.changed.emit()
        qapp.processEvents()
        assert mgr.window_count() == 0
    finally:
        try:
            if soul is not None:
                _dispose_soul(soul, qapp)
        except Exception:
            pass