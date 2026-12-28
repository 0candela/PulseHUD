"""轻量 3D 图标预览：标准 GLB（glTF 2.0 静态网格）解析 + 独立预览弹窗。

不引入额外第三方依赖、不常驻 OpenGL 上下文：预览窗打开时以 30fps 做 CPU 投影，
关闭即停止计时器，显存/CPU 占用可控；未提供 GLB 时使用内置默认 3D 图标。
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QDialog

from .aux_theme import current_tokens, draw_aux_panel
from .dialogs.cyber_frame import build_cyber_backdrop, clip_cyber_surface, paint_cyber_frame, paint_neon_button
from .dialogs.placement import place_beside
from .dialogs.holo_paint import draw_holo_title
from .painters.glb_heart import GlbModel, _builtin_model, load_glb_model  # noqa: F401  兼容旧导出
from .painters.primitives import chamfer_path, draw_text, rgb

_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]


class GlbPreviewWidget(QDialog):
    """独立 3D 预览窗：心跳缩放 + 状态着色 + 心率驱动粒子，关闭即释放。"""

    W, H = 500.0, 520.0
    _VIEW = QRectF(24.0, 64.0, 452.0, 380.0)
    _CLOSE = QRectF(500.0 - 86.0, 520.0 - 50.0, 62.0, 30.0)

    def __init__(self, parent=None, *, runtime=None, store=None, model_path: str = "", quality: str = "medium") -> None:
        super().__init__(parent)
        self._runtime = runtime
        self._store = store
        self._quality = quality
        self._error = ""
        try:
            self._model = load_glb_model(model_path or None)
        except Exception as exc:
            self._error = str(exc)
            self._model = _builtin_model()
        self._bg = build_cyber_backdrop(self.W, self.H)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(self.W), int(self.H))
        self.setWindowTitle("3D 图标预览")
        self._angle = 0.0
        self._pulse_phase = 0.0
        self._last_ts = None
        self._drag = False
        self._drag_off = QPointF()
        self._timer = QTimer(self)
        self._timer.setInterval(33 if quality != "low" else 50)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ------------------------------------------------------------------
    def _tick(self) -> None:
        import time as _time
        now = _time.monotonic()
        dt = 0.033 if self._last_ts is None else max(0.001, min(0.1, now - self._last_ts))
        self._last_ts = now
        snap = None
        if self._runtime is not None:
            try:
                snap = self._runtime.snapshot()
            except Exception:
                snap = None
        bpm = int(snap.hr) if snap is not None and snap.hr > 0 else 72
        self._angle += dt * 36.0
        self._pulse_phase = (self._pulse_phase + dt * bpm / 60.0) % 1.0
        self.update()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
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
        if self._CLOSE.contains(pos) or (pos.x() >= self.width() - 40 and pos.y() <= 44):
            self.close()
            return
        if pos.y() < 46:
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False

    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        clip_cyber_surface(p, self.W, self.H)
        p.drawPixmap(0, 0, self._bg)
        paint_cyber_frame(p, self.W, self.H)
        draw_holo_title(p, "3D 图标预览", 24.0, 14.0, 17.0, 80)
        draw_text(p, QRectF(190, 20, 240, 16), "GLB // 轻量 3D 预览", 9.0,
                  rgb(134, 156, 192), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)

        snap = None
        if self._runtime is not None:
            try:
                snap = self._runtime.snapshot()
            except Exception:
                snap = None
        bpm = int(snap.hr) if snap is not None and snap.hr > 0 else 0
        zcolor = snap.zone_color if snap is not None else "normal"
        tint = {"rest": QColor(56, 232, 160), "normal": QColor(255, 214, 64),
                "high": QColor(255, 96, 118)}.get(zcolor, QColor(56, 232, 255))
        if snap is not None and self._store is not None:
            try:
                theme = str(self._store.param(25, "theme"))
                if theme == "cyan":
                    tint = QColor(56, 232, 255)
                elif theme == "violet":
                    tint = QColor(168, 120, 248)
            except Exception:
                pass

        # 预览视口背景
        vr = self._VIEW
        vp = chamfer_path(vr, 10.0)
        vg = QLinearGradient(vr.left(), vr.top(), vr.right(), vr.bottom())
        vg.setColorAt(0.0, QColor(6, 12, 28, 220))
        vg.setColorAt(1.0, QColor(14, 10, 32, 220))
        p.fillPath(vp, vg)
        p.setPen(QPen(QColor(96, 170, 244, 90), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(vp)
        p.save()
        p.setClipPath(vp, Qt.IntersectClip)
        self._paint_particles(p, vr, bpm)
        self._paint_model(p, vr, tint, bpm)
        p.restore()

        # 视口外的次级信息区域：统一 muted 容器承载模型信息与心率状态，不触碰 3D 视口
        tk = current_tokens()
        draw_aux_panel(p, QRectF(20.0, 446.0, 460.0, 60.0), role="muted", tokens=tk)

        # 状态信息
        if self._error:
            info = f"模型读取失败：{self._error}（已回退内置模型）"
        else:
            info = f"模型：{self._model.source} · {self._model.triangles} 三角面"
        draw_text(p, QRectF(24, 454, 452, 18), info, 9.5, rgb(150, 176, 212), families=_FAM, elide=True)
        live = f"当前心率：{bpm} BPM" if bpm else "当前心率：未连接（演示 72 BPM）"
        draw_text(p, QRectF(24, 474, 280, 18), live, 9.5, rgb(162, 244, 255), families=_FAM)
        paint_neon_button(p, self._CLOSE, "关闭", primary=False, hot=False, px=11.0)
        p.end()

    def _paint_particles(self, p: QPainter, vr: QRectF, bpm: int) -> None:
        # 心率越高粒子越多、越快；粒子数上限受参数控制，保持低占用
        raw_bpm = bpm or 60
        try:
            cap = int(self._store.param(26, "max_particles")) if (self._runtime is not None and self._store is not None) else 120
        except Exception:
            cap = 120
        count = max(12, min(cap, int(24 + (raw_bpm - 50) * 0.9)))
        t = self._angle / 36.0
        for i in range(count):
            gx = ((i * 73 + int(t * (12 + raw_bpm * 0.12 + (i % 5) * 3))) % 100) / 100.0
            gy = ((i * 37 + (i * i) % 19) % 100) / 100.0
            x = vr.left() + 8 + gx * (vr.width() - 16)
            y = vr.top() + 8 + gy * (vr.height() - 16)
            alpha = int(60 + 90 * (0.5 + 0.5 * math.sin(t * 2.0 + i)))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(120, 220, 255, alpha))
            p.drawEllipse(QPointF(x, y), 1.2, 1.2)

    def _paint_model(self, p: QPainter, vr: QRectF, tint: QColor, bpm: int) -> None:
        env = math.exp(-5.0 * self._pulse_phase)
        try:
            pct = int(self._store.param(24, "scale_pct")) if (self._runtime is not None and self._store is not None) else 12
        except Exception:
            pct = 12
        scale_pulse = 1.0 + (pct / 100.0) * env * 0.75
        ay = math.radians(self._angle)
        ax = math.radians(-18.0)
        cy, sy = math.cos(ay), math.sin(ay)
        cx, sx = math.cos(ax), math.sin(ax)
        ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float64)
        rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float64)
        rot = rx @ ry
        pos = self._model.positions @ rot.T
        center = vr.center()
        base = min(vr.width(), vr.height()) * 0.31 * scale_pulse
        cam_z = 4.2
        persp = cam_z / (cam_z - pos[:, 2])
        sx_pts = center.x() + pos[:, 0] * persp * base
        sy_pts = center.y() - pos[:, 1] * persp * base
        tri = self._model.indices
        faces = []
        light = np.array([0.35, 0.55, 0.76])
        light = light / np.linalg.norm(light)
        for a, b, c in tri:
            pa, pb, pc = pos[a], pos[b], pos[c]
            normal = np.cross(pb - pa, pc - pa)
            nlen = float(np.linalg.norm(normal))
            if nlen < 1e-9:
                continue
            normal = normal / nlen
            # 双面法线：朝相机方向
            center_tri = (pa + pb + pc) / 3.0
            if np.dot(normal, center_tri) < 0:
                normal = -normal
            shade = 0.35 + 0.65 * max(0.0, float(np.dot(normal, light)))
            z = float(center_tri[2])
            faces.append((z, a, b, c, shade))
        faces.sort(key=lambda x: x[0])
        for _, a, b, c, shade in faces:
            col = QColor(min(255, int(tint.red() * shade + 30)),
                         min(255, int(tint.green() * shade + 30)),
                         min(255, int(tint.blue() * shade + 30)), 228)
            poly = QPolygonF([QPointF(sx_pts[a], sy_pts[a]),
                              QPointF(sx_pts[b], sy_pts[b]),
                              QPointF(sx_pts[c], sy_pts[c])])
            p.setBrush(col)
            p.setPen(QPen(QColor(220, 248, 255, 70), 0.8))
            p.drawPolygon(poly)
        # 光晕
        if bpm >= 118:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tint.red(), tint.green(), tint.blue(), 22))
            p.drawEllipse(center, base * 1.45, base * 1.45)

    def show_beside(self, anchor) -> None:
        if anchor is not None and anchor.isVisible():
            place_beside(anchor, self, gap=10, align_top=True)


GlbPreviewDialog = GlbPreviewWidget


def open_glb_preview(parent, runtime=None, model_path: str = "", quality: str = "medium", *, store=None):
    dlg = GlbPreviewWidget(parent, runtime=runtime, store=store, model_path=model_path, quality=quality)
    dlg.show_beside(parent)
    dlg.show()
    dlg.raise_()
    return dlg