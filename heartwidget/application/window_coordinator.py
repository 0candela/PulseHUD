"""应用层窗口协调：窗口实例持有、打开关闭、互斥、定位与唤起回调。"""

from __future__ import annotations

from typing import Any, Callable


class WindowCoordinator:
    """持有窗口实例与交互回调；不复制业务状态，仅按原逻辑通过公开接口读取窗口配置。

    spark_window_factory 由 bootstrap 注入，调用形式为
    spark_window_factory(cfg_provider=...)，工厂内部延迟导入 SparkWindow 并注入
    runtime/zone_music，以保持既有 SparkWindow monkeypatch 语义。
    """

    def __init__(
        self,
        window: Any = None,
        *,
        cfg_path: Any,
        spark_window_factory: Callable[..., Any],
    ) -> None:
        self._window = window
        self._cfg_path = cfg_path
        self._spark_window_factory = spark_window_factory
        self._dialogs: dict[str, Any] = {}
        self._spark_holder: dict[str, Any] = {}
        self._request_close_callback: Callable[[], None] | None = None
        self._show_from_tray_callback: Callable[[], None] | None = None

    @property
    def window(self) -> Any:
        """当前绑定的主窗口；未绑定时为 None。"""
        return self._window

    def bind_window(self, window: Any) -> None:
        """绑定主窗口，供 bootstrap 在 MainWindow 构造完成后接入。"""
        self._window = window

    def bind_close_handlers(
        self,
        *,
        request_close: Callable[[], None] | None = None,
        show_from_tray: Callable[[], None] | None = None,
    ) -> None:
        """绑定 CloseCoordinator 的关闭/托盘唤起回调，替代原 coordinator_holder。"""
        self._request_close_callback = request_close
        self._show_from_tray_callback = show_from_tray

    def close_settings_panel(self) -> None:
        """关闭设置面板（含子设置窗，关闭时按既有逻辑自动保存）；预设窗等互斥场景使用。"""
        old = self._dialogs.pop("settings", None)
        if old is not None:
            try:
                old.close()
            except Exception:
                pass

    def close_spark_panel(self) -> None:
        """关闭监测面板（保留实例以便下次复用，避免世界树重建卡顿）。"""
        win = self._spark_holder.get("spark")
        if win is not None:
            try:
                if win.isVisible():
                    win.close()
            except RuntimeError:
                self._spark_holder.pop("spark", None)

    def open_settings(self) -> None:
        # 设置页与监测面板互斥：打开设置先关闭监测面板（连同其中已开任务窗），预设窗同样互斥
        window = self._window
        self.close_spark_panel()
        old_presets = self._dialogs.pop("presets", None)
        if old_presets is not None:
            try:
                old_presets.close()
            except Exception:
                pass
        from ..ui.dialogs.settings_dialog import SettingsDialog
        dlg = self._dialogs.get("settings")
        if dlg is not None:
            try:
                if dlg.isVisible():
                    child = dlg.active_child() if hasattr(dlg, "active_child") else None
                    if child is not None:
                        # 子设置窗优先：主窗口再次点设置只抬起最子页面
                        child.raise_()
                        child.activateWindow()
                    else:
                        dlg.raise_()
                        dlg.activateWindow()
                    return
            except RuntimeError:
                self._dialogs.pop("settings", None)
        base_cfg = window.committed_cfg
        dlg = SettingsDialog(window, base_cfg, window, self._cfg_path)
        self._dialogs["settings"] = dlg
        dlg.show()
        # 设置页独占主界面右侧（与监测面板互斥）：主界面 → 设置页
        from ..ui.dialogs.placement import layout_right_chain
        layout_right_chain(window, [dlg], gap=10)
        dlg.raise_()
        dlg.activateWindow()

    def open_music_logic(self) -> Any:
        window = self._window
        from ..ui.dialogs.music_logic_dialog import MusicLogicDialog
        from ..ui.dialogs.placement import place_beside, rightmost_visible
        dlg = self._dialogs.get("music")
        if dlg is not None:
            try:
                if dlg.isVisible():
                    dlg.raise_()
                    dlg.activateWindow()
                    return dlg
            except RuntimeError:
                self._dialogs.pop("music", None)
        dlg = MusicLogicDialog(window, window)
        self._dialogs["music"] = dlg
        # 放到当前最右侧可见窗口（通常是右侧设置页）的右边，而不是主悬浮窗下方/重叠
        sdlg = self._dialogs.get("settings")
        candidates = [sdlg, window]
        secondary = getattr(sdlg, "secondary_windows", None)
        if callable(secondary):
            try:
                candidates.extend(secondary())
            except RuntimeError:
                pass
        anchor = rightmost_visible(candidates, fallback=window)
        place_beside(anchor, dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        return dlg

    def close_music_logic(self) -> None:
        dlg = self._dialogs.pop("music", None)
        if dlg is not None:
            try:
                dlg.close()
            except Exception:
                pass

    def open_presets(self) -> None:
        # 设置窗与预设窗互斥：先关闭设置窗（按既有逻辑自动保存草稿），再打开预设窗
        self.close_settings_panel()
        window = self._window
        from ..ui.dialogs.presets_dialog import PresetsDialog
        from ..ui.dialogs.placement import place_beside
        dlg = self._dialogs.get("presets")
        if dlg is not None:
            try:
                if dlg.isVisible():
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._dialogs.pop("presets", None)
        dlg = PresetsDialog(window, window, self._cfg_path)
        self._dialogs["presets"] = dlg
        place_beside(window, dlg)
        dlg.show()
        dlg.raise_()

    def open_spark(self) -> None:
        # 打开监测面板 → 先关闭设置面板（设置页与监测面板互斥）
        self.close_settings_panel()
        window = self._window
        win = self._spark_holder.get("spark")
        if win is not None:
            try:
                if win.isVisible():
                    win.raise_()
                    win.activateWindow()
                    return
                # 关闭后再从左→右滑动重新打开：复用已有监测面板实例，
                # 避免重建窗口与重复初始化世界树渲染器，展开动画直接复用已缓存的静态底图。
                win.show_below(window)
                return
            except RuntimeError:
                self._spark_holder.pop("spark", None)
        win = self._spark_window_factory(cfg_provider=lambda: window.cfg)
        add_listener = getattr(window, "add_preview_listener", None)
        if callable(add_listener):
            add_listener(win.refresh_frame_views)
        self._spark_holder["spark"] = win
        win.show_below(window)

    def close_secondary_windows(self) -> None:
        """关闭所有子弹窗（设置/音乐逻辑/预设/监测面板）；设置弹窗会顺带结束预览。"""
        for dlg in list(self._dialogs.values()):
            try:
                dlg.close()
            except Exception:
                pass
        self._dialogs.clear()
        sp = self._spark_holder.pop("spark", None)
        if sp is not None:
            try:
                sp.close()
            except Exception:
                pass

    def request_close_window(self) -> None:
        callback = self._request_close_callback
        if callback is not None:
            callback()
        else:
            self._window.quit_now()

    def activate_existing(self) -> None:
        """第二实例请求唤起：恢复主窗口（含托盘隐藏 / 最小化）并抬到最前。

        窗口尚未绑定时由 bootstrap 记录 pending_activate，待 window.show() 后再调用本方法。
        """
        window = self._window
        if window is None:
            return
        show_from_tray = self._show_from_tray_callback
        if show_from_tray is not None:
            try:
                show_from_tray()
                return
            except Exception:
                pass
        try:
            is_min = getattr(window, "isMinimized", None)
            if callable(is_min) and is_min():
                window.showNormal()
            elif hasattr(window, "isVisible") and not window.isVisible():
                window.show()
            window.raise_()
            window.activateWindow()
        except Exception:
            pass