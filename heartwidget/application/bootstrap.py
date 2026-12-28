"""PulseHUD 应用组合根：对象图构建、启动顺序与退出清理。"""

from __future__ import annotations

import ctypes
import logging
import os
import sys


def _shutdown_aware_main_window_class(base_cls, qapplication_cls):
    """为生产主窗口注入关闭前置回调，保持 ui/main_window.py 源码冻结兼容。"""
    class ShutdownAwareMainWindow(base_cls):
        def __init__(self, *, on_shutdown_start=None, **kwargs):
            self._on_shutdown_start = on_shutdown_start
            super().__init__(**kwargs)

        def _quit(self) -> None:
            if self._closing:
                return
            self._closing = True
            self._timer.stop()
            if os.name == "nt" and self._hotkey_ok and self._hotkey_hwnd:
                try:
                    ctypes.windll.user32.UnregisterHotKey(self._hotkey_hwnd, self.HOTKEY_ID)
                except Exception:
                    pass
                self._hotkey_ok = False
            try:
                self._save_pos()
            except Exception:
                pass
            hook = getattr(self, "_on_shutdown_start", None)
            if callable(hook):
                try:
                    hook()
                except Exception:
                    pass
            request_stop = getattr(self._controller, "request_stop", None)
            if callable(request_stop):
                controller_stop = request_stop
            else:
                controller_stop = self._controller.stop
            for fn in (controller_stop, self._zone_music.shutdown, self._worker.stop):
                try:
                    fn()
                except Exception:
                    pass
            try:
                self.hide()
            except Exception:
                pass
            qapplication_cls.quit()

    return ShutdownAwareMainWindow


def _finalize_runtime(*, ble_bridge, controller, worker, runtime, zone_music, cleanup_single_instance) -> None:
    """退出收尾：顺序幂等清理；允许部分初始化对象为 None，单项异常不阻断后续清理。"""
    close_bridge = getattr(ble_bridge, "close", None)
    if callable(close_bridge):
        try:
            close_bridge()
        except Exception:
            pass

    stop_controller = getattr(controller, "stop", None)
    if callable(stop_controller):
        try:
            stop_controller()
        except Exception:
            pass

    stop_worker = getattr(worker, "stop", None)
    if callable(stop_worker):
        worker_stopped = False
        try:
            worker_stopped = bool(stop_worker(timeout=5.0))
        except Exception:
            pass
        if not worker_stopped:
            logging.getLogger("heartwidget.app").warning(
                "计算线程未在超时内退出；runtime.close 的 _compute_lock 会等待当前样本结束后再关库"
            )

    close_runtime = getattr(runtime, "close", None)
    if callable(close_runtime):
        try:
            close_runtime()
        except Exception:
            pass

    shutdown_music = getattr(zone_music, "shutdown", None)
    if callable(shutdown_music):
        try:
            shutdown_music()
        except Exception:
            pass

    if callable(cleanup_single_instance):
        try:
            cleanup_single_instance()
        except Exception:
            pass


def _ensure_license(root, icon=None) -> bool:
    """启动授权门：总开关关闭时直接放行（解压即用）；启用后本机有有效离线授权直接放行，否则弹授权验证窗口。"""
    from ..licensing import LICENSE_ENFORCEMENT_ENABLED, check_license
    if not LICENSE_ENFORCEMENT_ENABLED:
        return True
    res = check_license(root)
    if res.valid:
        return True
    from PySide6.QtWidgets import QDialog
    from ..ui.dialogs.license_dialog import LicenseDialog
    dlg = LicenseDialog(root, res, icon=icon)
    return dlg.exec() == QDialog.Accepted


def run(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    args = list(sys.argv) if argv is None else list(argv)
    if "--self-check" in args:
        from ..app import _self_check
        return _self_check()

    # 应用唯一性：真实启动（run.py / exe 都会带 argv）时先抢跨进程单实例锁，
    # 拿不到锁说明已有实例，只唤醒已有窗口后退出，绝不创建第二个窗口。
    # 测试里 main([]) 的空参数调用不参与全局锁，避免与正在运行的应用互相干扰。
    use_single_instance = bool(args)
    instance_lock = None
    if use_single_instance:
        from ..single_instance import SingleInstanceLock, signal_existing_instance
        instance_lock = SingleInstanceLock()
        if not instance_lock.acquire():
            signaled = False
            try:
                signaled = bool(signal_existing_instance())
            except Exception:
                signaled = False
            if signaled:
                instance_lock.release()
                return 0
            # 没找到可唤醒的已有窗口：可能是上一个实例刚退出、锁尚未释放；
            # 短暂重试抢锁，抢到就正常启动，避免用户这次点击完全没有反应。
            import time as _time
            deadline = _time.monotonic() + 2.5
            acquired = False
            while _time.monotonic() < deadline:
                _time.sleep(0.12)
                if instance_lock.acquire():
                    acquired = True
                    break
            if not acquired:
                instance_lock.release()
                return 0

    from PySide6.QtCore import QObject
    from PySide6.QtWidgets import QApplication

    from .. import paths
    from ..audio import ZoneMusicManager
    from ..compute import ComputeWorker
    from ..config import BgCfg, PositionStore
    from ..data import AcquisitionController
    from ..features import MonitorRuntime
    from ..ui.aux_theme import AuxThemeWindowFilter, get_manager
    from ..ui.close_flow import CloseCoordinator
    from ..ui.icons import app_icon
    from ..ui.main_window import MainWindow
    from ..ui.theme import ensure_fonts
    from ..ui.tray import TrayIcon
    from ..ui.win_icon import WindowClassIconFilter, apply_window_class_icon
    from .ble_bridge import BleBridge
    from .notices import NoticeBus
    from .window_coordinator import WindowCoordinator

    root = paths.find_app_root()
    app = QApplication(list(argv) if argv else sys.argv)
    app.setApplicationName("PulseHUD")
    app.setQuitOnLastWindowClosed(False)
    ensure_fonts()
    icon = app_icon()
    app.setWindowIcon(icon)
    # Qt 注册的窗口类默认带系统通用图标；同步成应用图标，避免未固定到任务栏时显示默认图标
    if isinstance(app, QObject) and hasattr(app, "installEventFilter"):
        icon_class_filter = WindowClassIconFilter(icon, app)
        app.installEventFilter(icon_class_filter)
    # 辅助窗口统一外观：加载独立 aux_appearance.json，自动把后续显示的普通辅助窗口加入主题刷新
    aux_manager = get_manager()
    if isinstance(app, QObject) and hasattr(app, "installEventFilter"):
        aux_theme_filter = AuxThemeWindowFilter(aux_manager, app)
        app.installEventFilter(aux_theme_filter)

    holder: dict = {}
    notice_bridge = NoticeBus()
    instance_signal = None
    single_instance_cleaned = False
    pending_activate = {"pending": False}

    def _activate_existing() -> None:
        """第二实例请求唤起：恢复主窗口（含托盘隐藏 / 最小化）并抬到最前。"""
        win = holder.get("window")
        if win is None:
            pending_activate["pending"] = True
            return
        window_coordinator.activate_existing()

    def _cleanup_single_instance() -> None:
        nonlocal single_instance_cleaned
        if single_instance_cleaned:
            return
        single_instance_cleaned = True
        if instance_signal is not None:
            try:
                instance_signal.close()
            except Exception:
                pass
        if instance_lock is not None:
            try:
                instance_lock.release()
            except Exception:
                pass

    ble_bridge = None
    controller = None
    worker = None
    runtime = None
    zone_music = None
    try:
        if use_single_instance:
            from ..single_instance import InstanceSignalServer
            instance_signal = InstanceSignalServer()
            instance_signal.activated.connect(_activate_existing)

        # 离线一机一码授权（受 licensing.LICENSE_ENFORCEMENT_ENABLED 总开关控制，当前关闭）：
        # 启用后未授权 / 机器码不符 / 过期时先弹授权验证窗口，导入有效 license.key 才继续；
        # --self-check 不经过此门，总开关关闭时直接放行。
        if not _ensure_license(root, icon):
            _cleanup_single_instance()
            return 0

        pos_store = PositionStore(paths.position_file(root))
        cfg_path = paths.background_file(root)
        cfg = BgCfg.load_or_recover(cfg_path)
        zone_names = tuple(cfg.zone_name(i) for i in range(5))

        runtime = MonitorRuntime(root=root, notify=notice_bridge.notice.emit)
        worker = ComputeWorker(zone_names=zone_names, monitor=runtime)
        zone_music = ZoneMusicManager(lambda: holder["window"].cfg if "window" in holder else cfg, root=root)
        ble_bridge = BleBridge(
            worker, runtime, zone_music,
            on_last_address_changed=pos_store.update_last_address,
        )
        controller = AcquisitionController(
            last_address=pos_store.load().last_address,
            on_last_address_changed=ble_bridge.on_last_address_changed,
        )
        controller.subscribe(ble_bridge.on_event)

        def _spark_window_factory(*, cfg_provider):
            from ..ui.spark_window import SparkWindow
            return SparkWindow(
                runtime=runtime, store=runtime.features, zone_music=zone_music,
                cfg_provider=cfg_provider, recent_samples=runtime.store.recent_samples,
            )

        window_coordinator = WindowCoordinator(
            cfg_path=cfg_path,
            spark_window_factory=_spark_window_factory,
        )
        open_settings = window_coordinator.open_settings
        open_music_logic = window_coordinator.open_music_logic
        close_music_logic = window_coordinator.close_music_logic
        open_presets = window_coordinator.open_presets
        open_spark = window_coordinator.open_spark
        close_secondary_windows = window_coordinator.close_secondary_windows
        request_close_window = window_coordinator.request_close_window

        window_cls = _shutdown_aware_main_window_class(MainWindow, QApplication)
        window = window_cls(
            cfg=cfg,
            cfg_path=cfg_path,
            pos_store=pos_store,
            controller=controller,
            worker=worker,
            zone_music=zone_music,
            root=root,
            on_open_settings=open_settings,
            on_open_music_logic=open_music_logic,
            on_close_music_logic=close_music_logic,
            on_open_presets=open_presets,
            on_open_spark=open_spark,
            on_lock_engaged=close_secondary_windows,
            on_request_close=request_close_window,
            on_shutdown_start=ble_bridge.close,
        )
        window_coordinator.bind_window(window)
        holder["window"] = window
        window.setWindowIcon(icon)
        apply_window_class_icon(window, icon)

        tray = TrayIcon(icon, window)
        notice_bridge.connect_tray(tray)
        close_coordinator = CloseCoordinator(
            window, tray, close_others=close_secondary_windows, on_quit=window.quit_now,
        )
        window_coordinator.bind_close_handlers(
            request_close=close_coordinator.request_close,
            show_from_tray=close_coordinator.show_from_tray,
        )
        tray.show_requested.connect(close_coordinator.show_from_tray)
        tray.quit_requested.connect(close_coordinator.quit_all)
        tray.show_icon()

        worker.start()
        window.show()
        if pending_activate["pending"]:
            pending_activate["pending"] = False
            _activate_existing()
        window.register_hotkey(cfg.hotkey)
        controller.start()
        # 动态识别（功能 36）：后台低优先级线程按节拍采样并维护活动时间段，
        # 不再由界面线程 / 多个窗口的 snapshot() 驱动系统探针。
        starter = getattr(runtime, "start_activity_sampler", None)
        if callable(starter):
            starter(0.5)
        return int(app.exec())
    finally:
        _finalize_runtime(
            ble_bridge=ble_bridge,
            controller=controller,
            worker=worker,
            runtime=runtime,
            zone_music=zone_music,
            cleanup_single_instance=_cleanup_single_instance,
        )