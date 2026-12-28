"""开发工具：offscreen 渲染主界面 / 设备页 / 设置弹窗 / 心脏总览到 PNG，便于回归比对。

用法（在项目根目录下）：
    .venv\\Scripts\\python.exe tools\\render_preview.py
输出到 截图预览\\。
"""

from __future__ import annotations

import math
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from heartwidget.config import BgCfg, PositionStore  # noqa: E402
from heartwidget.data.models import AcquisitionSnapshot, DeviceInfo  # noqa: E402
from heartwidget.ui.painters.heart import HEART_PRESETS, paint_heart  # noqa: E402
from heartwidget.ui.main_window import MainWindow  # noqa: E402
from heartwidget.ui.theme import ensure_fonts, make_font  # noqa: E402


class FakeController:
    def __init__(self, snap: AcquisitionSnapshot, devices=()):
        self.snap = snap
        self.devices = list(devices)

    def snapshot(self):
        return self.snap

    def visible_devices(self):
        return self.devices

    def connect_to(self, address):
        pass

    def rescan(self):
        pass

    def close_device_panel(self):
        pass

    def open_device_panel(self):
        pass

    def manual_connect(self):
        pass

    def stop(self):
        pass


class FakeWorker:
    def set_zone_names(self, names):
        pass

    def stop(self):
        pass


class FakeMusic:
    paused = False
    current_path = None

    def sync(self, *a, **k):
        pass

    def refresh(self):
        pass

    def toggle_pause(self):
        self.paused = not self.paused
        return self.paused

    def stop(self):
        pass

    def shutdown(self):
        pass


def _snap(**kw) -> AcquisitionSnapshot:
    base = dict(
        status="已连接", panel_message="", panel_open=False, connected=False, busy=False,
        device_name="OPPO Watch 3 Pro", last_address=0x112233445566, hr=0, history=(),
        last_beat_wall=None,
    )
    base.update(kw)
    return AcquisitionSnapshot(**base)


def _history(center=118, n=76):
    return tuple(max(25, min(230, int(center + 9 * math.sin(i * 0.25) + 4 * math.sin(i * 0.7 + 0.4)))) for i in range(n))


def main() -> int:
    app = QApplication([])
    ensure_fonts()
    out = ROOT / "截图预览"
    out.mkdir(exist_ok=True)
    real_cfg_path = ROOT.parent / "用户数据" / "background.ini"
    cfg = BgCfg.load(real_cfg_path) if real_cfg_path.is_file() else BgCfg()

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "用户数据").mkdir()
        store = PositionStore(root / "用户数据" / "position.ini")

        def render(name: str, snap, devices=(), cfg_override=None) -> None:
            c = cfg_override or cfg
            ctrl = FakeController(snap, devices)
            win = MainWindow(
                cfg=c, cfg_path=root / "用户数据" / "background.ini", pos_store=store,
                controller=ctrl, worker=FakeWorker(), zone_music=FakeMusic(), root=root,
            )
            win.setGeometry(60, 60, win.width(), win.height())
            win.show()
            app.processEvents()
            win._tick()
            app.processEvents()
            win.grab().save(str(out / name))
            win._closing = True
            win._timer.stop()
            win.close()

        hist = _history()
        render("01_主界面_已连接_OPPO.png", _snap(connected=True, hr=hist[-1], history=hist, last_beat_wall=time.time() - 0.02))
        render("02_主界面_未连接.png", _snap(status="等待手环广播…"))
        now = time.monotonic()
        cands = [
            DeviceInfo(address=0x112233445566, name="OPPO Watch 3 Pro", rssi=-46, seen=now, qualifies=True, is_last=False),
            DeviceInfo(address=0x112233445566, name="Xiaomi Smart Band 10", rssi=-58, seen=now, qualifies=True, is_last=False),
            DeviceInfo(address=0xA1B2C3D4E5F6, name="HRM-123", rssi=-71, seen=now, qualifies=True, is_last=False),
        ]
        render("03_设备选择页.png", _snap(status="等待手环广播…", panel_open=True, panel_message="选择要连接的设备"), cands)
        hot_hist = _history(186, 70)[:-1] + (188,)
        render("04_主界面_爆星_帝王引擎.png", _snap(connected=True, hr=hot_hist[-1], history=hot_hist, last_beat_wall=time.time() - 0.02))
        cfg_all = cfg.clone()
        cfg_all.heart = "preset:aemeathBlue"
        cfg_all.decor = True
        cfg_all.decor_on = [True] * 10
        render("05_预览_爱弥斯蓝_全装饰.png", _snap(connected=True, hr=hist[-1], history=hist, last_beat_wall=time.time() - 0.02), cfg_override=cfg_all)

        # 设置弹窗
        from heartwidget.ui.dialogs.settings_dialog import SettingsDialog
        ctrl = FakeController(_snap())
        win = MainWindow(cfg=cfg, cfg_path=root / "用户数据" / "background.ini", pos_store=store,
                         controller=ctrl, worker=FakeWorker(), zone_music=FakeMusic(), root=root)
        win.show()
        app.processEvents()
        dlg = SettingsDialog(win, cfg, win, root / "用户数据" / "background.ini")
        dlg.show()
        app.processEvents()
        dlg.grab().save(str(out / "06_设置弹窗.png"))
        dlg.reject()

        from heartwidget.ui.dialogs.color_picker import ColorPickerDialog
        picker = ColorPickerDialog(win, QColor(0x38, 0xE8, 0xFF, 255))
        picker.show()
        app.processEvents()
        picker.grab().save(str(out / "07_高级调色器.png"))
        picker.reject()
        win._closing = True
        win._timer.stop()
        win.close()

    # 十种心脏总览
    sheet = QPixmap(1000, 420)
    sheet.fill(QColor("#070B1C"))
    p = QPainter(sheet)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
    for i, (key, label) in enumerate(HEART_PRESETS):
        col, row = i % 5, i // 5
        cx = col * 200 + 100
        cy = row * 210 + 85
        paint_heart(p, cx, cy, 96, 88, key, 1.3)
        p.setFont(make_font(14, 0, bold=False))
        p.setPen(QColor(210, 228, 255))
        p.drawText(QRectF(col * 200, row * 210 + 160, 200, 24), Qt.AlignCenter, label)
    p.end()
    sheet.save(str(out / "08_十种心脏总览.png"))
    print("saved to", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())