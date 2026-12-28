"""应用组装入口：底层采集（bleak）→ 中层计算（numpy HRV）→ 上层 UI（PySide6）。

启动方式：
    python run.py
或：
    python -m heartwidget
"""

from __future__ import annotations

import sys


def _self_check() -> int:
    """打包自检：验证关键模块可导入、目录/配置可读、Qt 可初始化（不启动蓝牙与界面）。"""
    import os

    from . import paths
    from .audio import ZoneMusicManager  # noqa: F401
    from .compute import ComputeWorker  # noqa: F401
    from .config import BgCfg, PositionStore
    from .data import AcquisitionController  # noqa: F401
    from .data.bleak_backend import BleakBackend  # noqa: F401
    from .features import FeatureStore, MonitorRuntime, load_glb_model  # noqa: F401
    from .features.activity_detect import ActivityDetector, WindowsActivityProbe  # noqa: F401
    from .licensing import LICENSE_ENFORCEMENT_ENABLED, check_license, machine_code  # noqa: F401
    from .ui.dialogs.license_dialog import LicenseDialog  # noqa: F401
    from .ui.glb_preview import GlbPreviewDialog  # noqa: F401
    from .ui import brightness as _brightness  # noqa: F401
    from .ui import spark_window  # noqa: F401
    from .ui.close_flow import CloseCoordinator  # noqa: F401
    from .ui.icons import app_icon
    from .ui.main_window import MainWindow  # noqa: F401
    from .ui.theme import ensure_fonts
    from .ui.tray import TrayIcon  # noqa: F401

    from PySide6.QtWidgets import QApplication, QSystemTrayIcon

    try:
        from bleak.backends.winrt import client as _winrt_client  # noqa: F401
        winrt_status = "ok"
    except Exception as exc:  # pragma: no cover - 仅在缺依赖/打包缺模块时触发
        winrt_status = f"{type(exc).__name__}: {exc}"

    root = paths.find_app_root()
    lic = check_license(root)
    cfg = BgCfg.load_or_recover(paths.background_file(root))
    pos = PositionStore(paths.position_file(root)).load()
    app = QApplication.instance() or QApplication([])
    ensure_fonts()
    app.setWindowIcon(app_icon())
    tray_available = QSystemTrayIcon.isSystemTrayAvailable()
    report = (
        f"self-check ok\nroot={root}\n"
        f"data_dir={paths.data_dir(root)}\nfonts_dir={paths.fonts_dir(root)}\n"
        f"cfg_keys={len(cfg.to_lines())}\npos={pos.x},{pos.y},{pos.locked}\n"
        f"qt_platform={app.platformName()}\nwinrt_backend={winrt_status}\n"
        f"tray_available={tray_available}\n"
        f"license_enforcement={'enabled' if LICENSE_ENFORCEMENT_ENABLED else 'disabled'}\n"
        f"license_valid={lic.valid}\nlicense_machine_code={lic.machine_code}\n"
        f"frozen={bool(getattr(sys, 'frozen', False))}\n"
    )
    report_path = os.environ.get("HEARTWIDGET_SELFCHECK_REPORT")
    if report_path:
        # 只允许写入用户目录 / 临时目录 / 应用根目录内，避免环境变量把任意路径当写文件目标
        import tempfile
        from pathlib import Path
        target = Path(report_path).expanduser().resolve()
        allowed = (
            Path.home().resolve(),
            Path(tempfile.gettempdir()).resolve(),
            paths.find_app_root().resolve(),
        )
        if any(target.is_relative_to(base) for base in allowed):
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(report)
        elif sys.stderr is not None:
            print(f"self-check report path rejected: {target}", file=sys.stderr)
    if sys.stdout is not None:
        print(report.strip())
    return 0


def main(argv=None) -> int:
    """应用主入口：委托 application 组合根。"""
    from .application import run
    return run(argv)


if __name__ == "__main__":
    sys.exit(main())