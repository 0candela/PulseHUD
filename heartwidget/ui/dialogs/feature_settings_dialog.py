"""监测功能独立设置窗：启停 + 参数 + 快捷操作。

「功能说明 / 使用方法」已移出设置窗本体，改由顶栏关闭键左侧的书本按钮打开独立说明窗（见 feature_info_dialog.py）。
所有功能共用同一个可复用窗口（单实例切换内容），避免为 33 项各复制一套弹窗。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QDialog, QFileDialog

from ...features.catalog import FeatureSpec
from ...features.store import FeatureStore
from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.primitives import chamfer_path, draw_text, rgb, rounded_path
from .cyber_frame import paint_neon_button, paint_toggle_switch
from .hud_paint import (
    draw_book_button, draw_holo_title, draw_round_close_button, draw_section_title,
    draw_settings_button,
)
from .hud_shell import begin_hud_dialog, end_hud_dialog

FW, FH = 600.0, 330.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_CLOSE_RECT = QRectF(FW - 50.0, 16.0, 28.0, 28.0)
# 关闭键左侧的「书本」说明按钮：点击在右侧打开独立的功能说明窗
_BOOK_RECT = QRectF(FW - 50.0 - 8.0 - 28.0, 16.0, 28.0, 28.0)
# 书本按钮左侧的「设置」齿轮按钮（当前窗口即设置页，保持点亮状态）
_SETTINGS_RECT = QRectF(FW - 50.0 - 8.0 - 28.0 - 8.0 - 28.0, 16.0, 28.0, 28.0)
_ENABLE_RECT = QRectF(FW - 72.0, 61.0, 42.0, 22.0)
_WAIT_SHAPE = {"int", "choice", "bool", "path"}
_PARAM_TOP = 142.0
_PARAM_H = 27.0
_ACTION_RECT = QRectF(FW - 26.0 - 102.0 - 10.0 - 128.0, FH - 52.0, 128.0, 32.0)
_SAVE_RECT = QRectF(FW - 26.0 - 102.0, FH - 52.0, 102.0, 32.0)
# 底部不再保留「关闭」按钮：关闭入口统一为右上角四段式空心 ×（保留空矩形兼容旧引用）
_CLOSE_BTN = QRectF()
_SNOOZE_RECT = QRectF(26.0, FH - 50.0, 94.0, 28.0)
_IGNORE_RECT = QRectF(128.0, FH - 50.0, 94.0, 28.0)
SAVE_LABEL = "保存并关闭"


def book_rect() -> QRectF:
    return QRectF(_BOOK_RECT)


def settings_rect() -> QRectF:
    return QRectF(_SETTINGS_RECT)


class FeatureSettingsDialog(QDialog):
    def __init__(self, parent, spec: FeatureSpec, store: FeatureStore,
                 runtime=None, on_saved=None, *, show_action: bool = True) -> None:
        super().__init__(parent)
        self.spec = spec
        self.store = store
        self.runtime = runtime
        self._on_saved = on_saved
        self._show_action = bool(show_action and bool(spec.action))
        self._available = spec.status != "暂未实现"
        self._enabled = bool(store.enabled(spec.fid)) if self._available else False
        self._params: dict[str, object] = {p.key: store.param(spec.fid, p.key) for p in spec.params}
        self._status_msg = ""
        self._hot_key = ""
        self._drag = False
        self._drag_off = QPointF()
        self._live_text = ""
        self._preview = None
        self._activity_window = None
        self._sedentary_window = None
        self._horror_window = None
        self._human_window = None
        self._counter_attack_window = None
        self._jiao_zhu_window = None
        self._info_window = None

        self.setWindowTitle(spec.title)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(FW), int(FH))
        self.setMouseTracking(True)

        self._timer = QTimer(self)
        self._timer.setInterval(600)
        self._timer.timeout.connect(self._refresh_live)
        self._refresh_live()

    # ------------------------------------------------------------------
    # 几何 / 命中
    # ------------------------------------------------------------------
    def _param_row_rect(self, i: int) -> QRectF:
        return QRectF(26.0, _PARAM_TOP + i * _PARAM_H, FW - 52.0, _PARAM_H - 3.0)

    def _param_control_rect(self, i: int) -> QRectF:
        r = self._param_row_rect(i)
        return QRectF(r.right() - 214.0, r.y() + 1.0, 202.0, r.height() - 2.0)

    def _hit_at(self, pos: QPointF) -> str:
        if _CLOSE_RECT.contains(pos):
            return "close"
        if _BOOK_RECT.contains(pos):
            return "book"
        if _SETTINGS_RECT.contains(pos):
            return "settings"
        if self._available and _ENABLE_RECT.adjusted(-2, -4, 2, 4).contains(pos):
            return "toggle_enable"
        if self._show_action and _ACTION_RECT.contains(pos):
            return "action"
        if _SAVE_RECT.contains(pos):
            return "save"
        if self.spec.fid == 32:
            if _SNOOZE_RECT.contains(pos):
                return "snooze"
            if _IGNORE_RECT.contains(pos):
                return "ignore"
        for i, p in enumerate(self.spec.params):
            cr = self._param_control_rect(i)
            if not cr.contains(pos):
                continue
            if p.kind == "int":
                if QRectF(cr.x(), cr.y(), 26, cr.height()).contains(pos):
                    return f"param:{p.key}:-"
                if QRectF(cr.right() - 28, cr.y(), 28, cr.height()).contains(pos):
                    return f"param:{p.key}:+"
            elif p.kind == "choice":
                if QRectF(cr.x(), cr.y(), 26, cr.height()).contains(pos):
                    return f"param:{p.key}:-"
                if QRectF(cr.right() - 26, cr.y(), 26, cr.height()).contains(pos):
                    return f"param:{p.key}:+"
            elif p.kind == "path":
                if QRectF(cr.right() - 88, cr.y(), 88, cr.height()).contains(pos):
                    return f"param:{p.key}:pick"
            elif p.kind == "bool":
                if QRectF(cr.right() - 46, cr.y(), 44, cr.height()).contains(pos):
                    return f"param:{p.key}:toggle"
        return ""

    def _is_draggable(self, pos: QPointF) -> bool:
        return (pos.y() < 46.0 and not _CLOSE_RECT.contains(pos)
                and not _BOOK_RECT.contains(pos) and not _SETTINGS_RECT.contains(pos))

    # ------------------------------------------------------------------
    # 数据 / 动作
    # ------------------------------------------------------------------
    def _refresh_live(self) -> None:
        if self.runtime is None:
            self._live_text = ""
        else:
            try:
                self._live_text = str(self.runtime.snapshot().values.get(self.spec.fid, ""))
            except Exception:
                self._live_text = ""
        self.update()

    def save_changes(self, *, silent: bool = False) -> None:
        if not self._available:
            self._status_msg = "功能暂未开放"
            self.update()
            return
        # 一次调用合并写入开关 + 全部参数：只加一次锁、只落盘一次；
        # 未显式保存开关的子功能不再被 set_param 隐式写成 enabled=False。
        params = {p.key: self._params[p.key] for p in self.spec.params}
        if hasattr(self.store, "update_feature"):
            self.store.update_feature(self.spec.fid, enabled=self._enabled, params=params)
        else:  # 兼容旧 FeatureStore 实现
            self.store.set_enabled(self.spec.fid, self._enabled)
            for p in self.spec.params:
                self.store.set_param(self.spec.fid, p.key, self._params[p.key])
        # 恐怖片 / 动态识别的启停与运行时状态即时同步
        rt = self.runtime
        if rt is not None:
            try:
                if self.spec.fid == 34 and hasattr(rt, "set_horror_enabled"):
                    rt.set_horror_enabled(self._enabled)
                elif self.spec.fid == 32 and hasattr(rt, "set_sedentary_enabled"):
                    rt.set_sedentary_enabled(self._enabled)
                elif self.spec.fid == 36 and hasattr(rt, "set_activity_enabled"):
                    rt.set_activity_enabled(self._enabled)
                elif self.spec.fid == 37 and hasattr(rt, "set_human_enabled"):
                    rt.set_human_enabled(self._enabled)
                elif self.spec.fid == 35 and hasattr(rt, "set_counter_attack_enabled"):
                    rt.set_counter_attack_enabled(self._enabled)
                elif self.spec.fid == 38 and hasattr(rt, "set_jiao_zhu_enabled"):
                    rt.set_jiao_zhu_enabled(self._enabled)
            except Exception:
                pass
        self._status_msg = "已保存"
        if callable(self._on_saved):
            try:
                self._on_saved(self.spec.fid)
            except Exception:
                pass
        self.update()
        # 「保存并关闭」：按钮保存成功后直接关闭；快捷动作内部静默保存不关闭
        if not silent:
            self.close()

    def _action_label(self) -> str:
        act = self.spec.action
        if act == "work_mode":
            return "退出工作模式" if self._runtime_mode() == "work" else "切换到工作模式"
        if act == "game_mode":
            return "退出游戏模式" if self._runtime_mode() == "game" else "切换到游戏模式"
        if act == "game_session":
            active = bool(self.runtime and getattr(self.runtime, "session_active", False))
            return "结束本局" if active else "开始本局"
        if act == "daily_report":
            return "生成今日报表"
        if act == "glb_preview":
            return "3D 预览"
        if act == "activity_window":
            return "打开动态识别窗"
        if act == "sedentary_window":
            return "打开久坐提醒窗"
        if act == "horror_window":
            return "打开恐怖片模式窗"
        if act == "human_window":
            return "打开人类测试窗"
        if act == "counter_attack_window":
            return "打开反击窗"
        if act == "jiao_zhu_window":
            return "打开教主降世窗"
        return ""

    def _runtime_mode(self) -> str:
        return str(getattr(self.runtime, "mode", "normal")) if self.runtime is not None else "normal"

    def _run_action(self) -> None:
        rt = self.runtime
        if rt is None:
            self._status_msg = "运行时未接入"
            self.update()
            return
        # 快捷动作不能调用会关窗的保存；静默保存后保留设置窗并执行动作
        self.save_changes(silent=True)
        act = self.spec.action
        try:
            if act == "work_mode":
                mode = rt.toggle_work_mode()
                self._status_msg = "已进入工作模式" if mode == "work" else "已退出工作模式"
            elif act == "game_mode":
                mode = rt.toggle_game_mode()
                self._status_msg = "已进入游戏模式" if mode == "game" else "已退出游戏模式"
            elif act == "game_session":
                if rt.session_active:
                    result = rt.end_game_session()
                    verdict = (result or {}).get("verdict", "")
                    self._status_msg = f"本局结束：{verdict}"
                else:
                    rt.start_game_session()
                    self._status_msg = "本局已开始"
            elif act == "daily_report":
                path = rt.generate_daily_report()
                self._status_msg = "报表已生成：" + Path(path).name
            elif act == "glb_preview":
                self._open_glb_preview()
                return
            elif act == "activity_window":
                self._open_activity_window()
                return
            elif act == "sedentary_window":
                self._open_sedentary_window()
                return
            elif act == "horror_window":
                self._open_horror_window()
                return
            elif act == "human_window":
                self._open_human_window()
                return
            elif act == "counter_attack_window":
                self._open_counter_attack_window()
                return
            elif act == "jiao_zhu_window":
                self._open_jiao_zhu_window()
                return
        except Exception as exc:
            self._status_msg = f"操作失败：{exc}"
        self._refresh_live()
        self.update()
        if callable(self._on_saved):
            try:
                self._on_saved(self.spec.fid)
            except Exception:
                pass

    def _open_activity_window(self) -> None:
        from .activity_detect_dialog import ActivityDetectDialog
        from .placement import place_beside
        dlg = self._activity_window
        if dlg is not None:
            try:
                if dlg.isVisible():
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._activity_window = None
        dlg = ActivityDetectDialog(self, runtime=self.runtime, store=self.store)
        self._activity_window = dlg
        dlg.finished.connect(lambda _r, d=dlg: setattr(self, "_activity_window", None) if self._activity_window is d else None)
        if self.isVisible():
            place_beside(self, dlg, gap=10, align_top=True)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _open_sedentary_window(self) -> None:
        from .sedentary_dialog import SedentaryDialog
        from .placement import place_beside
        dlg = self._sedentary_window
        if dlg is not None:
            try:
                if dlg.isVisible():
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._sedentary_window = None
        dlg = SedentaryDialog(self, runtime=self.runtime, store=self.store)
        self._sedentary_window = dlg
        dlg.finished.connect(lambda _r, d=dlg: setattr(self, "_sedentary_window", None) if self._sedentary_window is d else None)
        if self.isVisible():
            place_beside(self, dlg, gap=10, align_top=True)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _open_horror_window(self) -> None:
        from .horror_mode_dialog import HorrorModeDialog
        from .placement import place_beside
        dlg = self._horror_window
        if dlg is not None:
            try:
                if dlg.isVisible():
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._horror_window = None
        dlg = HorrorModeDialog(self, runtime=self.runtime,
                               store=self.store)
        self._horror_window = dlg
        dlg.finished.connect(lambda _r, d=dlg: setattr(self, "_horror_window", None) if self._horror_window is d else None)
        if self.isVisible():
            place_beside(self, dlg, gap=10, align_top=True)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _open_human_window(self) -> None:
        from .human_test_dialog import HumanTestDialog
        from .placement import place_beside
        dlg = self._human_window
        if dlg is not None:
            try:
                if dlg.isVisible():
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._human_window = None
        dlg = HumanTestDialog(self, runtime=self.runtime,
                              store=self.store)
        self._human_window = dlg
        dlg.finished.connect(lambda _r, d=dlg: setattr(self, "_human_window", None) if self._human_window is d else None)
        if self.isVisible():
            place_beside(self, dlg, gap=10, align_top=True)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _open_counter_attack_window(self) -> None:
        from .counter_attack_dialog import CounterAttackDialog
        from .placement import place_beside
        dlg = self._counter_attack_window
        if dlg is not None:
            try:
                if dlg.isVisible():
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._counter_attack_window = None
        dlg = CounterAttackDialog(self, runtime=self.runtime,
                                  store=self.store)
        self._counter_attack_window = dlg
        dlg.finished.connect(lambda _r, d=dlg: setattr(self, "_counter_attack_window", None) if self._counter_attack_window is d else None)
        if self.isVisible():
            place_beside(self, dlg, gap=10, align_top=True)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _open_jiao_zhu_window(self) -> None:
        from .jiao_zhu_dialog import JiaoZhuDialog
        from .placement import place_beside
        dlg = self._jiao_zhu_window
        if dlg is not None:
            try:
                if dlg.isVisible():
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._jiao_zhu_window = None
        dlg = JiaoZhuDialog(self, runtime=self.runtime,
                            store=self.store)
        self._jiao_zhu_window = dlg
        dlg.finished.connect(lambda _r, d=dlg: setattr(self, "_jiao_zhu_window", None) if self._jiao_zhu_window is d else None)
        if self.isVisible():
            place_beside(self, dlg, gap=10, align_top=True)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _open_info_window(self) -> None:
        """点击顶栏书本按钮：在设置窗右侧打开独立的「功能说明 / 使用方法」窗口。"""
        from .feature_info_dialog import FeatureInfoDialog
        from .placement import place_beside
        dlg = self._info_window
        if dlg is not None:
            try:
                if dlg.isVisible():
                    dlg.set_spec(self.spec)
                    if self.isVisible():
                        place_beside(self, dlg, gap=10, align_top=True)
                    dlg.raise_()
                    dlg.activateWindow()
                    return
            except RuntimeError:
                self._info_window = None
        dlg = FeatureInfoDialog(self, self.spec)
        self._info_window = dlg
        dlg.finished.connect(lambda _r, d=dlg: self._forget_info_dialog(d))
        if self.isVisible():
            place_beside(self, dlg, gap=10, align_top=True)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        self.update()

    def _forget_info_dialog(self, dlg) -> None:
        if self._info_window is dlg:
            self._info_window = None
        self.update()

    def _open_glb_preview(self) -> None:
        if self._preview is not None:
            try:
                self._preview.close()
            except Exception:
                pass
        try:
            from ..glb_preview import GlbPreviewDialog
        except Exception as exc:
            self._status_msg = f"3D 预览不可用：{exc}"
            return
        params = {p.key: self.store.param(self.spec.fid, p.key) for p in self.spec.params}
        self._preview = GlbPreviewDialog(self, runtime=self.runtime, store=self.store,
                                         model_path=str(params.get("model_path") or ""),
                                         quality=str(params.get("quality") or "medium"))
        if self.isVisible():
            self._preview.show_beside(self)
        self._preview.show()

    def _adjust_param(self, key: str, direction: int) -> None:
        spec = next((p for p in self.spec.params if p.key == key), None)
        if spec is None:
            return
        if spec.kind == "int":
            try:
                val = int(self._params.get(key, spec.default))
            except (TypeError, ValueError):
                val = int(spec.default)
            val += direction * int(spec.step)
            if spec.minimum is not None:
                val = max(int(spec.minimum), val)
            if spec.maximum is not None:
                val = min(int(spec.maximum), val)
            self._params[key] = val
        elif spec.kind == "choice":
            opts = [o[0] for o in spec.options]
            try:
                idx = opts.index(str(self._params.get(key)))
            except ValueError:
                idx = 0
            self._params[key] = opts[(idx + direction) % len(opts)]
        elif spec.kind == "bool":
            self._params[key] = not bool(self._params.get(key))
        self._status_msg = "参数已修改，点击「保存并关闭」生效"
        self.update()

    def _toggle_param(self, key: str) -> None:
        self._adjust_param(key, 1)

    def _pick_path(self, key: str) -> None:
        start = str(self._params.get(key) or "")
        path, _ = QFileDialog.getOpenFileName(self, "选择 GLB 3D 模型", start, "GLB 模型 (*.glb);;所有文件 (*.*)")
        if path:
            self._params[key] = path
            self._status_msg = "已选择模型，点击「保存并关闭」生效"
            self.update()

    # ------------------------------------------------------------------
    # 事件
    # ------------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._timer.isActive():
            self._timer.start()
        self._refresh_live()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        if self._info_window is not None:
            try:
                self._info_window.close()
            except Exception:
                pass
            self._info_window = None
        if self._activity_window is not None:
            try:
                self._activity_window.close()
            except Exception:
                pass
            self._activity_window = None
        if self._sedentary_window is not None:
            try:
                self._sedentary_window.close()
            except Exception:
                pass
            self._sedentary_window = None
        if self._horror_window is not None:
            try:
                self._horror_window.close()
            except Exception:
                pass
            self._horror_window = None
        if self._human_window is not None:
            try:
                self._human_window.close()
            except Exception:
                pass
            self._human_window = None
        if self._counter_attack_window is not None:
            try:
                self._counter_attack_window.close()
            except Exception:
                pass
            self._counter_attack_window = None
        if self._jiao_zhu_window is not None:
            try:
                self._jiao_zhu_window.close()
            except Exception:
                pass
            self._jiao_zhu_window = None
        if self._preview is not None:
            try:
                self._preview.close()
            except Exception:
                pass
            self._preview = None
        super().closeEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        if self._is_draggable(pos):
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
            return
        hit = self._hit_at(pos)
        if not hit:
            return
        if hit == "close":
            self.close()
        elif hit == "book":
            self._open_info_window()
        elif hit == "settings":
            self._status_msg = "当前已在设置页，顶部齿轮为设置入口"
            self.update()
        elif hit == "toggle_enable":
            self._enabled = not self._enabled
            self._status_msg = "已修改启用状态，点击「保存并关闭」生效"
            self.update()
        elif hit == "save":
            self.save_changes()
        elif hit == "action":
            self._run_action()
        elif hit == "snooze":
            if self.runtime is not None:
                self.runtime.snooze_sedentary()
                self._status_msg = "已延迟 10 分钟提醒"
            self.update()
        elif hit == "ignore":
            if self.runtime is not None:
                self.runtime.ignore_sedentary_today()
                self._status_msg = "今日不再提醒久坐"
            self.update()
        elif hit.startswith("param:"):
            _, key, op = hit.split(":", 2)
            if op == "+":
                self._adjust_param(key, 1)
            elif op == "-":
                self._adjust_param(key, -1)
            elif op == "toggle":
                self._toggle_param(key)
            elif op == "pick":
                self._pick_path(key)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        pos = event.position()
        key = "head" if self._is_draggable(pos) else self._hit_at(pos)
        if key != self._hot_key:
            self._hot_key = key
            self.update()
        self.setCursor(Qt.PointingHandCursor if key not in ("", "head") else
                       (Qt.SizeAllCursor if key == "head" else Qt.ArrowCursor))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hot_key:
            self._hot_key = ""
            self.update()
        super().leaveEvent(event)

    # ------------------------------------------------------------------
    # 绘制
    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        cfg, synced, _radius = begin_hud_dialog(p, self, FW, FH, scope="panel")
        self._paint_header(p)
        self._paint_params(p)
        self._paint_footer(p)
        end_hud_dialog(p, cfg, synced, FW, FH, scope="panel", dpr=self.devicePixelRatioF())
        p.end()

    def _paint_header(self, p: QPainter) -> None:
        draw_holo_title(p, self.spec.title, 24.0, 14.0, 17.5, 90)
        draw_text(p, QRectF(280, 19, 190, 16), "FEATURE // CONTROL", 9.5,
                  rgb(134, 156, 192), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        # 齿轮「设置」按钮 + 书本「说明」按钮（关闭键左侧横向排列）
        draw_settings_button(p, _SETTINGS_RECT, hot=self._hot_key == "settings", active=True)
        self._paint_book_button(p)
        # 关闭 ×
        draw_round_close_button(p, _CLOSE_RECT, hot=self._hot_key == "close")
        # 分类 / 状态标签：次级底用 muted Token，分类蓝青描边语义保留
        pill = QRectF(26, 55, 84, 22)
        tk = current_tokens()
        draw_aux_panel(p, pill, role="muted", radius=11.0, border=False, tokens=tk)
        p.save()
        p.setPen(QPen(rgb(120, 220, 255, tk.alpha_for(46)), 0.9))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(pill, 11, 11)
        p.restore()
        draw_text(p, pill, self.spec.category, 9.5, rgb(170, 232, 246), families=_FAM, align=Qt.AlignCenter)
        draw_text(p, QRectF(118, 56, 170, 20), f"状态：{self.spec.status}", 9.5,
                  rgb(150, 176, 212), families=_FAM)
        if self._status_msg:
            draw_text(p, QRectF(300, 95, FW - 326, 16), self._status_msg, 9.5,
                      rgb(162, 244, 255), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        # 启用开关
        if self._available:
            draw_text(p, QRectF(FW - 160, 61, 82, 22), "启用此功能", 10.0, rgb(205, 226, 252),
                      families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
            paint_toggle_switch(p, _ENABLE_RECT, self._enabled, hot=self._hot_key == "toggle_enable")
        else:
            draw_text(p, QRectF(FW - 220, 61, 142, 22), "开发中 · 暂不可启用", 10.0, rgb(150, 168, 196),
                      families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
            paint_toggle_switch(p, _ENABLE_RECT, False, hot=False)

    def _paint_book_button(self, p: QPainter) -> None:
        """关闭键左侧的书本图标按钮（悬停高亮；打开说明窗时保持点亮）。"""
        opened = False
        dlg = self._info_window
        if dlg is not None:
            try:
                opened = bool(dlg.isVisible())
            except RuntimeError:
                self._info_window = None
        draw_book_button(p, _BOOK_RECT, hot=self._hot_key == "book", active=opened)

    def _paint_params(self, p: QPainter) -> None:
        live = f"当前：{self._live_text}" if self._live_text else ""
        draw_section_title(p, "参数与当前状态", 26.0, 114.0, 0.0, 0)
        if live:
            draw_text(p, QRectF(FW - 330, 115, 304, 16), live, 9.5, rgb(162, 244, 255),
                      families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter, elide=True)
        if not self.spec.params:
            tip = ("功能暂未开放，当前仅展示入口。" if not self._available
                   else "此功能没有额外可调参数，启用后自动运行。")
            draw_text(p, QRectF(26, _PARAM_TOP + 4, FW - 52, 22),
                      tip, 10.0, rgb(146, 172, 204), families=_FAM)
            return
        tk = current_tokens()
        for i, ps in enumerate(self.spec.params):
            r = self._param_row_rect(i)
            # 参数行外围容器：统一 muted 底板；不可用功能使用 disabled Token
            draw_aux_panel(p, r, role="muted", disabled=not self._available, tokens=tk)
            draw_text(p, QRectF(r.x() + 12, r.y(), 240, r.height()), ps.label, 10.0,
                      rgb(196, 216, 242), families=_FAM)
            cr = self._param_control_rect(i)
            hot_base = f"param:{ps.key}:"
            if ps.kind == "int":
                val = int(self._params.get(ps.key, ps.default))
                for op, rect, label in (("-", QRectF(cr.x(), cr.y(), 26, cr.height()), "−"),
                                        ("+", QRectF(cr.right() - 28, cr.y(), 28, cr.height()), "＋")):
                    paint_neon_button(p, rect, label, hot=self._hot_key == hot_base + op, px=13.0)
                center = QRectF(cr.x() + 28, cr.y(), cr.width() - 58, cr.height())
                draw_text(p, center, f"{val} {ps.unit}".strip(), 10.5, rgb(235, 246, 255),
                          bold=True, families=_FAM, align=Qt.AlignCenter)
            elif ps.kind == "choice":
                opts = ps.options
                cur = str(self._params.get(ps.key, ps.default))
                label = next((lab for val, lab in opts if val == cur), cur)
                for op, rect, text in (("-", QRectF(cr.x(), cr.y(), 26, cr.height()), "◀"),
                                       ("+", QRectF(cr.right() - 26, cr.y(), 26, cr.height()), "▶")):
                    paint_neon_button(p, rect, text, hot=self._hot_key == hot_base + op, px=9.0)
                draw_text(p, QRectF(cr.x() + 28, cr.y(), cr.width() - 58, cr.height()), label,
                          10.5, rgb(235, 246, 255), bold=True, families=_FAM, align=Qt.AlignCenter)
            elif ps.kind == "bool":
                sw = QRectF(cr.right() - 46, cr.y() + (cr.height() - 20) / 2, 42, 20)
                paint_toggle_switch(p, sw, bool(self._params.get(ps.key, ps.default)),
                                    hot=self._hot_key == hot_base + "toggle")
            elif ps.kind == "path":
                val = str(self._params.get(ps.key) or "")
                draw_text(p, QRectF(cr.x(), cr.y(), cr.width() - 94, cr.height()),
                          Path(val).name if val else "使用内置 3D 模型", 9.5,
                          rgb(180, 206, 236) if val else rgb(130, 152, 184), families=_FAM,
                          align=Qt.AlignRight | Qt.AlignVCenter, elide=True)
                paint_neon_button(p, QRectF(cr.right() - 88, cr.y(), 88, cr.height()), "选择 GLB…",
                                  hot=self._hot_key == hot_base + "pick", px=9.5)

    def _paint_footer(self, p: QPainter) -> None:
        if self.spec.fid == 32:
            paint_neon_button(p, _SNOOZE_RECT, "延迟10分钟", hot=self._hot_key == "snooze", px=9.5)
            paint_neon_button(p, _IGNORE_RECT, "今日忽略", hot=self._hot_key == "ignore", px=9.5)
        label = self._action_label() if self._show_action else ""
        if label:
            paint_neon_button(p, _ACTION_RECT, label, primary=True,
                              hot=self._hot_key == "action", px=10.5)
        paint_neon_button(p, _SAVE_RECT, SAVE_LABEL, hot=self._hot_key == "save", px=10.2)