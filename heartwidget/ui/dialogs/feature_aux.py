"""功能主窗口的右侧辅助窗控制器：独立设置窗与说明书窗。

统一行为：
  · 齿轮按钮 → 在当前功能窗口右侧弹出独立的 FeatureSettingsDialog；
  · 书本按钮 → 在右侧弹出 FeatureInfoDialog；
  · 设置窗与说明书窗互斥（同一时间只保留一个）；
  · 主窗口关闭时一并关闭辅助窗，主窗口坐标变化后可重新贴靠。
"""

from __future__ import annotations

from .feature_info_dialog import FeatureInfoDialog
from .feature_settings_dialog import FeatureSettingsDialog
from .placement import place_beside


class FeatureAuxWindows:
    def __init__(self, owner) -> None:
        self.owner = owner
        self._settings = None
        self._info = None

    # ------------------------------------------------------------------
    @property
    def settings_window(self):
        return self._settings

    @property
    def info_window(self):
        return self._info

    @property
    def settings_open(self) -> bool:
        return self._visible(self._settings)

    @property
    def info_open(self) -> bool:
        return self._visible(self._info)

    def _visible(self, dlg) -> bool:
        if dlg is None:
            return False
        try:
            return bool(dlg.isVisible())
        except RuntimeError:
            return False

    def _anchor(self, anchor):
        if anchor is not None and self._visible(anchor):
            return anchor
        return self.owner

    def _place(self, dlg, anchor) -> None:
        anchor = self._anchor(anchor)
        try:
            if anchor is not None and anchor.isVisible():
                place_beside(anchor, dlg, gap=10, align_top=True)
        except Exception:
            pass

    def _forget_settings(self, dlg) -> None:
        if self._settings is dlg:
            self._settings = None
        self._refresh_owner()

    def _forget_info(self, dlg) -> None:
        if self._info is dlg:
            self._info = None
        self._refresh_owner()

    def _refresh_owner(self) -> None:
        try:
            self.owner.update()
        except Exception:
            pass

    # ------------------------------------------------------------------
    def open_settings(self, fid: int, store, runtime=None, on_saved=None, *,
                      show_action: bool = True, anchor=None):
        fid = int(fid)
        dlg = self._settings
        if self._visible(dlg):
            self._place(dlg, anchor)
            dlg.raise_()
            dlg.activateWindow()
            return dlg
        # 设置窗与说明书窗互斥
        self.close_info()
        from ...features.catalog import feature_spec
        dlg = FeatureSettingsDialog(
            self.owner, feature_spec(fid), store, runtime=runtime,
            on_saved=on_saved, show_action=show_action,
        )
        self._settings = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_settings(d))
        self._place(dlg, anchor)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        self._refresh_owner()
        return dlg

    def open_info(self, fid: int, anchor=None):
        fid = int(fid)
        dlg = self._info
        if self._visible(dlg):
            self._place(dlg, anchor)
            dlg.raise_()
            dlg.activateWindow()
            return dlg
        # 说明书窗与设置窗互斥
        self.close_settings()
        from ...features.catalog import feature_spec
        dlg = FeatureInfoDialog(self.owner, feature_spec(fid))
        self._info = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_info(d))
        self._place(dlg, anchor)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        self._refresh_owner()
        return dlg

    # ------------------------------------------------------------------
    def close_settings(self) -> None:
        dlg = self._settings
        self._settings = None
        if dlg is not None:
            try:
                dlg.close()
            except Exception:
                pass

    def close_info(self) -> None:
        dlg = self._info
        self._info = None
        if dlg is not None:
            try:
                dlg.close()
            except Exception:
                pass

    def close_all(self) -> None:
        self.close_settings()
        self.close_info()