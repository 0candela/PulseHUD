"""3D 心脏：GLB 静态网格解析、内置 3D 心脏模型与低占用帧缓存绘制。

从原 `ui/glb_preview.py` 抽出通用 GLB 解析，供预览窗口、灵魂同步率设置窗与主悬浮窗共用。
主悬浮窗使用 15° 步进的离屏帧缓存 + 小尺寸 QPixmap，不启用 OpenGL、不常驻显存。
"""

from __future__ import annotations

import math
from collections import OrderedDict
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF

from ... import paths
from ...glb_model import (
    _COMP,
    _NCOMP,
    GlbModel,
    _builtin_model,
    _normalize_positions,
    _read_accessor,
    _node_matrix,
    load_glb_model,
)
from .primitives import glow, rgb

# 兼容旧导出：上述八个 GLB 解析符号均从 heartwidget.glb_model 重导出，
# 旧代码继续从本模块导入 GlbModel / _builtin_model / load_glb_model 等名称。

def builtin_heart_model() -> GlbModel:
    """内置 3D 心脏：由 2D 心脏轮廓前后拉伸 + 前后中心凸起组成的低面数立体心形。"""
    from .heart import ordered_heart_points
    raw = ordered_heart_points()
    ring2d = list(raw[:-1]) if len(raw) > 1 and raw[-1] == raw[0] else list(raw)
    n = len(ring2d)
    cx = sum(x for x, _ in ring2d) / n
    cy = sum(y for _, y in ring2d) / n
    front, back = [], []
    for x, y in ring2d:
        dx, dy = (x - cx) / 12.0, (y - cy) / 12.0
        front.append([dx, -dy, 0.28])
        back.append([dx * 0.80, -dy * 0.80, -0.42])
    front_c = [0.0, -0.06, 0.92]
    back_c = [0.0, -0.02, -0.68]
    verts = front + back + [front_c, back_c]
    fi, bi, fc, bc = 0, n, 2 * n, 2 * n + 1
    faces: list[list[int]] = []
    for i in range(n):
        j = (i + 1) % n
        faces.append([fc, fi + i, fi + j])
        faces.append([bc, bi + j, bi + i])
        faces.append([fi + i, bi + i, bi + j])
        faces.append([fi + i, bi + j, fi + j])
    pos = np.asarray(verts, dtype=np.float64)
    idx = np.asarray(faces, dtype=np.int64)
    pos = _normalize_positions(pos)
    return GlbModel(positions=pos, indices=idx, source="内置 3D 心脏", triangles=len(idx))


def resolve_heart_model_path(path: str, root=None) -> Path | None:
    if not path:
        return None
    p = Path(path.replace("\\", "/"))
    candidates = [p] if p.is_absolute() else [
        paths.data_dir(root) / p,
        paths.data_dir(root) / "心脏" / p,
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def load_heart_model(path: str, root=None, *, max_tris: int = 900) -> tuple[GlbModel, str]:
    """加载 3D 心脏模型；空路径或失败回退内置 3D 心脏。返回 (模型, 错误说明)。"""
    resolved = resolve_heart_model_path(path, root)
    if resolved is None:
        if path:
            return builtin_heart_model(), "模型文件不存在，已回退内置 3D 心脏"
        return builtin_heart_model(), ""
    try:
        return load_glb_model(resolved, max_tris=max_tris), ""
    except Exception as exc:
        return builtin_heart_model(), f"模型读取失败：{exc}（已回退内置 3D 心脏）"


HEART3D_COLOR_PRESETS: tuple[tuple[str, str, tuple[int, int, int] | None], ...] = (
    ("zone", "自动", None),
    ("cyan", "赛博青", (56, 232, 255)),
    ("violet", "星云紫", (168, 120, 248)),
    ("rose", "霓虹粉", (244, 114, 182)),
    ("crimson", "绯红", (255, 96, 118)),
    ("ember", "熔岩橙", (255, 138, 61)),
    ("gold", "鎏金", (255, 214, 64)),
    ("emerald", "翡翠绿", (56, 232, 160)),
    ("ice", "冰晶白", (220, 235, 255)),
    ("rainbow", "幻彩", None),
)
_HEART3D_NAMED = {k: v for k, _label, v in HEART3D_COLOR_PRESETS if v is not None}


def color_from_argb(text: str, fallback: QColor | None = None) -> QColor:
    fb = QColor(fallback) if fallback is not None else QColor(56, 232, 255)
    raw = str(text or "").strip().lstrip("#")
    try:
        if len(raw) == 6:
            raw = "FF" + raw
        if len(raw) != 8:
            return fb
        v = int(raw, 16)
        c = QColor((v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF, 255)
        return c if c.isValid() else fb
    except Exception:
        return fb


def argb_hex(color: QColor) -> str:
    return f"FF{int(color.red()):02X}{int(color.green()):02X}{int(color.blue()):02X}"


def tint_for_bpm(bpm: int, theme: str = "zone", green_max: int = 86, red_min: int = 118,
                 *, custom_color: str = "FF38E8FF", t: float = 0.0) -> QColor:
    theme = str(theme or "zone").lower()
    if theme in _HEART3D_NAMED:
        r, g, b = _HEART3D_NAMED[theme]
        return QColor(r, g, b)
    if theme == "custom":
        return color_from_argb(custom_color, QColor(56, 232, 255))
    if theme == "rainbow":
        # 量化色相（45° 一档，共 8 档）：彩虹周期 5 秒，配色只在这 8 个色相间切换，
        # 帧缓存 8 色相 × 24 经角 = 192 帧即可全部命中，不再每秒产生几十个新键把缓存冲掉。
        hue = int((int((float(t) * 70.0 + 205.0) % 360.0) // 45) * 45) % 360
        return QColor.fromHsv(hue, 205, 255)
    if theme.startswith("#") or (len(theme) in (6, 8) and all(ch in "0123456789abcdef" for ch in theme)):
        return color_from_argb(theme, QColor(56, 232, 255))
    b = int(bpm or 0)
    if b <= 0:
        return QColor(56, 232, 255)
    if b < int(green_max):
        return QColor(56, 232, 160)
    if b < int(red_min):
        return QColor(255, 214, 64)
    return QColor(255, 96, 118)


def _gradient_face_tints(sx_pts: np.ndarray, sy_pts: np.ndarray, tri: np.ndarray,
                         center: QPointF, base: float,
                         gradient: tuple[QColor, QColor, QColor] | tuple[tuple[int, int, int], ...],
                         grad_angle: float) -> np.ndarray:
    """按屏幕投影位置计算每个三角面的渐变基色（起始→中间→结束）。"""
    cols = []
    for c in gradient:
        if isinstance(c, QColor):
            cols.append((c.red(), c.green(), c.blue()))
        else:
            cols.append((int(c[0]), int(c[1]), int(c[2])))
    c1, c2, c3 = (np.asarray(c, dtype=np.float64) for c in cols)
    cx = (sx_pts[tri[:, 0]] + sx_pts[tri[:, 1]] + sx_pts[tri[:, 2]]) / 3.0
    cy = (sy_pts[tri[:, 0]] + sy_pts[tri[:, 1]] + sy_pts[tri[:, 2]]) / 3.0
    denom = max(1e-6, float(base) * 1.25)
    gx = (cx - center.x()) / denom
    gy = (cy - center.y()) / denom
    rad = math.radians(float(grad_angle))
    tt = np.clip(0.5 + 0.5 * (gx * math.cos(rad) + gy * math.sin(rad)), 0.0, 1.0)
    out = np.empty((len(tri), 3), dtype=np.float64)
    lo = tt <= 0.5
    t_lo = (tt[lo] / 0.5)[:, None]
    out[lo] = c1[None, :] * (1.0 - t_lo) + c2[None, :] * t_lo
    hi = ~lo
    t_hi = ((tt[hi] - 0.5) / 0.5)[:, None]
    out[hi] = c2[None, :] * (1.0 - t_hi) + c3[None, :] * t_hi
    return out


def heart3d_gradient(cfg) -> tuple[QColor, QColor, QColor] | None:
    """3D 心脏渐变配色：仅 color_mode == "gradient" 时返回三色。"""
    if str(getattr(cfg, "heart3d_color_mode", "solid") or "solid").lower() != "gradient":
        return None
    return (
        color_from_argb(getattr(cfg, "heart3d_g1", "FF38E8FF"), QColor(56, 232, 255)),
        color_from_argb(getattr(cfg, "heart3d_g2", "FFA878F8"), QColor(168, 120, 248)),
        color_from_argb(getattr(cfg, "heart3d_g3", "FFF472B6"), QColor(244, 114, 182)),
    )


def heart3d_tint(cfg, bpm: int, t: float = 0.0) -> QColor:
    """3D 心脏当前主色（渐变模式用中间色做光晕/粒子主色）。"""
    grad = heart3d_gradient(cfg)
    if grad is not None:
        return QColor(grad[1])
    return tint_for_bpm(
        bpm, getattr(cfg, "heart3d_theme", "zone"),
        custom_color=getattr(cfg, "heart3d_color", "FF38E8FF"), t=t,
    )


def draw_glb_model(p: QPainter, center: QPointF, base: float, model: GlbModel,
                   tint: QColor, angle_deg: float = 0.0, *,
                   alpha: int = 228, edge_alpha: int = 70,
                   pitch_deg: float = -18.0,
                   gradient: tuple[QColor, QColor, QColor] | None = None,
                   grad_angle: float = 35.0) -> None:
    """CPU 投影 + 画家算法绘制模型（无 OpenGL、无显存占用）。"""
    if base <= 0 or model is None or len(model.indices) == 0:
        return
    ay = math.radians(float(angle_deg))
    ax = math.radians(float(pitch_deg))
    cy, sy = math.cos(ay), math.sin(ay)
    cx, sx = math.cos(ax), math.sin(ax)
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float64)
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float64)
    pos = model.positions @ (rx @ ry).T
    cam_z = 4.2
    persp = cam_z / np.maximum(0.35, cam_z - pos[:, 2])
    sx_pts = center.x() + pos[:, 0] * persp * base
    sy_pts = center.y() - pos[:, 1] * persp * base
    tri = model.indices
    pa, pb, pc = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    normals = np.cross(pb - pa, pc - pa)
    lens = np.linalg.norm(normals, axis=1)
    valid = lens > 1e-9
    if not bool(valid.any()):
        return
    normals = normals / np.where(valid, lens, 1.0)[:, None]
    centers = (pa + pb + pc) / 3.0
    flip = np.einsum("ij,ij->i", normals, centers) < 0
    normals[flip] *= -1.0
    light = np.array([0.35, 0.55, 0.76], dtype=np.float64)
    light = light / np.linalg.norm(light)
    shades = 0.36 + 0.64 * np.clip(normals @ light, 0.0, 1.0)
    order = np.argsort(centers[:, 2])
    if gradient is not None:
        face_tints = _gradient_face_tints(sx_pts, sy_pts, tri, center, base, gradient, grad_angle)
    else:
        face_tints = None
    tr, tg, tb = tint.red(), tint.green(), tint.blue()
    pen = QPen(QColor(220, 248, 255, edge_alpha), 0.8)
    for ii in order:
        if not valid[ii]:
            continue
        a, b, c = tri[ii]
        shade = float(shades[ii])
        if face_tints is not None:
            fr, fg, fb = face_tints[ii]
        else:
            fr, fg, fb = tr, tg, tb
        col = QColor(min(255, int(fr * shade + 30)),
                     min(255, int(fg * shade + 30)),
                     min(255, int(fb * shade + 30)), alpha)
        poly = QPolygonF([QPointF(sx_pts[a], sy_pts[a]),
                          QPointF(sx_pts[b], sy_pts[b]),
                          QPointF(sx_pts[c], sy_pts[c])])
        p.setBrush(col)
        p.setPen(pen)
        p.drawPolygon(poly)


HEART3D_MOTIONS = (
    ("spin", "旋转"), ("sway", "摇摆"), ("float", "悬浮"), ("breathe", "呼吸"), ("beat", "双跳"),
    ("orbit", "环绕"), ("bounce", "弹跳"), ("wave", "波浪"), ("tilt", "俯仰"), ("spiral", "螺旋"),
)
HEART3D_SPEEDS = (("0.5", "0.5×"), ("1.0", "1.0×"), ("1.5", "1.5×"), ("2.0", "2.0×"))
HEART3D_FX = (
    ("none", "无特效"), ("glow", "能量辉光"), ("neon", "霓虹描边"),
    ("holo", "全息投影"), ("glitch", "故障色散"),
)


class GlbHeartRenderer:
    """主悬浮窗用：按 15° 经角 / 12° 俯仰帧缓存极小 QPixmap，心跳缩放 / 动态 / 发光由画笔完成。"""

    FRAME = 72
    ANGLE_STEP = 15.0
    PITCH_STEP = 12.0
    MAX_FRAMES = 240  # LRU 上限；彩虹 8 色相 × 24 经角 = 192 帧可全部驻留

    def __init__(self, model: GlbModel, *, source_key: str = "") -> None:
        self.model = model
        self.source_key = source_key
        self._frames: "OrderedDict[tuple, QPixmap]" = OrderedDict()

    def _frame(self, tint: QColor, angle_deg: float, pitch_deg: float = -18.0,
               gradient: tuple[QColor, QColor, QColor] | None = None,
               grad_angle: float = 35.0) -> QPixmap:
        bucket = int(round((float(angle_deg) % 360.0) / self.ANGLE_STEP)) % int(360.0 / self.ANGLE_STEP)
        actual = bucket * self.ANGLE_STEP
        pb = int(round((float(pitch_deg) + 90.0) / self.PITCH_STEP))
        pb = max(0, min(15, pb))
        actual_pitch = pb * self.PITCH_STEP - 90.0
        gkey = None
        if gradient is not None:
            gkey = (tuple((c.red(), c.green(), c.blue()) for c in gradient),
                    int(round(float(grad_angle) % 360.0 / 5.0) * 5) % 360)
        key = (tint.red(), tint.green(), tint.blue(), bucket, pb, gkey)
        pix = self._frames.get(key)
        if pix is not None:
            self._frames.move_to_end(key)
            return pix
        # LRU 淘汰最久未用的帧，而不是一满就 clear() 全部重画
        while len(self._frames) >= self.MAX_FRAMES:
            self._frames.popitem(last=False)
        pix = QPixmap(self.FRAME, self.FRAME)
        pix.fill(Qt.transparent)
        qp = QPainter(pix)
        qp.setRenderHints(QPainter.Antialiasing, True)
        draw_glb_model(qp, QPointF(self.FRAME / 2.0, self.FRAME / 2.0 + 1.0),
                       self.FRAME * 0.34, self.model, tint, actual, alpha=236, edge_alpha=76,
                       pitch_deg=actual_pitch, gradient=gradient, grad_angle=grad_angle)
        qp.end()
        self._frames[key] = pix
        return pix

    @staticmethod
    def _motion_state(motion: str, speed: float, t: float, angle_deg: float,
                      pulse_scale: float, size0: float) -> tuple[float, float, float, float, float]:
        """返回 (经角, 横向偏移, 纵向偏移, 缩放倍率, 俯仰角)。"""
        motion = motion if motion in dict(HEART3D_MOTIONS) else "spin"
        speed = max(0.25, min(3.0, float(speed or 1.0)))
        w = t * speed
        ang, ox, oy, sc, pitch = angle_deg * speed, 0.0, 0.0, float(pulse_scale), -18.0
        if motion == "sway":
            ang = math.sin(w * 2.4) * 27.0
            pitch = -18.0 + math.sin(w * 2.4) * 8.0
        elif motion == "float":
            ang = math.sin(w * 1.15) * 13.0
            oy = math.sin(w * 2.2) * size0 * 0.055
            sc *= 1.0 + 0.025 * math.sin(w * 1.8)
        elif motion == "breathe":
            ang = angle_deg * 0.3 * speed
            sc *= 1.0 + 0.075 * math.sin(w * 2.0)
        elif motion == "beat":
            ang = math.sin(w * 0.9) * 10.0
            ph = (w * 1.15) % 1.0
            bump = math.exp(-((ph - 0.12) / 0.07) ** 2) + 0.62 * math.exp(-((ph - 0.32) / 0.08) ** 2)
            sc *= 1.0 + 0.13 * bump
        elif motion == "orbit":
            a = w * 1.8
            ang = math.sin(a) * 22.0
            ox = math.cos(a) * size0 * 0.14
            oy = math.sin(a) * size0 * 0.06
            sc *= 1.0 + 0.07 * math.sin(a)
        elif motion == "bounce":
            a = w * 2.4
            h = abs(math.sin(a))
            ang = math.sin(a * 0.5) * 14.0
            oy = -h * size0 * 0.16
            sc *= 1.0 - 0.055 * math.exp(-((h / 0.10) ** 2))
        elif motion == "wave":
            a = w * 2.2
            ang = math.cos(a) * 18.0
            ox = math.sin(a) * size0 * 0.14
            oy = math.sin(a * 2.0) * size0 * 0.04
            pitch = -18.0 + math.sin(a) * 6.0
        elif motion == "tilt":
            ang = angle_deg * 0.25 * speed
            pitch = -18.0 + math.sin(w * 2.2) * 34.0
        elif motion == "spiral":
            a = w * 1.6
            rad = 0.55 + 0.45 * math.sin(a * 0.55)
            ang = angle_deg * 0.55 * speed
            ox = math.cos(a) * size0 * 0.13 * rad
            oy = math.sin(a) * size0 * 0.075 * rad
            sc *= 1.0 + 0.08 * math.sin(a * 0.55)
        return ang, ox, oy, sc, pitch

    def _draw_frame(self, p: QPainter, tint: QColor, angle_deg: float,
                    cx: float, cy: float, size: float, opacity: float = 1.0,
                    pitch_deg: float = -18.0,
                    gradient: tuple[QColor, QColor, QColor] | None = None,
                    grad_angle: float = 35.0) -> None:
        pix = self._frame(tint, angle_deg, pitch_deg, gradient, grad_angle)
        p.save()
        p.setOpacity(max(0.0, min(1.0, opacity)))
        target = QRectF(cx - size / 2.0, cy - size / 2.0, size, size)
        p.drawPixmap(target, pix, QRectF(pix.rect()))
        p.restore()

    def _paint_holo_decor(self, p: QPainter, cx: float, cy: float, size: float,
                          tint: QColor, t: float) -> None:
        base_y = cy + size * 0.60
        top_y = cy - size * 0.56
        p.save()
        # 自下而上的全息光柱
        beam = QPolygonF([
            QPointF(cx - size * 0.34, base_y), QPointF(cx + size * 0.34, base_y),
            QPointF(cx + size * 0.25, top_y), QPointF(cx - size * 0.25, top_y),
        ])
        g = QLinearGradient(0, base_y, 0, top_y)
        c0 = QColor(tint.red(), tint.green(), tint.blue(), 78)
        c1 = QColor(120, 230, 255, 30)
        c2 = QColor(120, 230, 255, 0)
        g.setColorAt(0.0, c0)
        g.setColorAt(0.55, c1)
        g.setColorAt(1.0, c2)
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawPolygon(beam)
        # 底座椭圆光环（两圈 + 呼吸扩散圈）
        p.setBrush(Qt.NoBrush)
        for k, (sc, alpha) in enumerate(((0.52, 170), (0.40, 105))):
            p.setPen(QPen(QColor(170, 244, 255, alpha), max(0.7, size * 0.018)))
            p.drawEllipse(QPointF(cx, base_y), size * sc, size * sc * 0.24)
        ph = (t * 0.55) % 1.0
        p.setPen(QPen(QColor(120, 232, 255, int(130 * (1.0 - ph))), max(0.6, size * 0.014)))
        p.drawEllipse(QPointF(cx, base_y), size * (0.30 + 0.32 * ph), size * (0.30 + 0.32 * ph) * 0.24)
        # 向上流动的扫描条
        for i in range(2):
            frac = (t * 0.38 + i * 0.5) % 1.0
            y = base_y - (base_y - top_y) * frac
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(170, 244, 255, int(70 * (1.0 - frac) + 18)))
            p.drawRect(QRectF(cx - size * 0.30 * (1.0 - frac * 0.35), y, size * 0.60 * (1.0 - frac * 0.35), 1.1))
        p.restore()

    def _paint_scanlines(self, p: QPainter, cx: float, cy: float, size: float, t: float) -> None:
        p.save()
        p.setPen(Qt.NoPen)
        top = cy - size * 0.42
        bottom = cy + size * 0.44
        y = top
        i = 0
        while y < bottom:
            alpha = 58 if (i % 3) else 86
            p.setBrush(QColor(190, 250, 255, alpha))
            p.drawRect(QRectF(cx - size * 0.40, y, size * 0.80, max(0.7, size * 0.016)))
            y += max(1.8, size * 0.085)
            i += 1
        # 横向刷新亮带
        frac = (t * 0.7) % 1.0
        yy = top + (bottom - top) * frac
        p.setBrush(QColor(220, 252, 255, 95))
        p.drawRect(QRectF(cx - size * 0.42, yy, size * 0.84, max(1.0, size * 0.03)))
        p.restore()

    def paint(self, p: QPainter, rect: QRectF, tint: QColor, angle_deg: float, *,
              pulse_scale: float = 1.0, particles: int = 0, t: float = 0.0,
              motion: str = "spin", speed: float = 1.0, fx: str = "glow",
              gradient: tuple[QColor, QColor, QColor] | None = None,
              grad_angle: float = 35.0) -> None:
        cx, cy = rect.center().x(), rect.center().y()
        size0 = min(rect.width(), rect.height())
        motion = motion if motion in dict(HEART3D_MOTIONS) else "spin"
        fx = fx if fx in dict(HEART3D_FX) else "glow"
        ang, ox, oy, sc, pitch = self._motion_state(motion, speed, t, angle_deg, pulse_scale, size0)
        cx += ox
        cy += oy
        size = max(2.0, size0 * max(0.2, sc))
        main_tint = QColor(gradient[1]) if gradient is not None else tint

        if fx == "holo":
            self._paint_holo_decor(p, cx, cy, size, main_tint, t)
            glow(p, cx, cy, size * 0.86, QColor(main_tint.red(), main_tint.green(), main_tint.blue(), 96), 68)
        elif fx == "glow":
            pulse_a = 56 + int(18 * (0.5 + 0.5 * math.sin(t * 2.1)))
            glow(p, cx, cy, size * 0.86, QColor(main_tint.red(), main_tint.green(), main_tint.blue(), 96), pulse_a)
        elif fx == "neon":
            glow(p, cx, cy, size * 1.0, QColor(main_tint.red(), main_tint.green(), main_tint.blue(), 120), 86)
            glow(p, cx, cy, size * 0.62, QColor(235, 252, 255, 190), 64)
            self._draw_frame(p, tint, ang, cx, cy, size * 1.12, opacity=0.32, pitch_deg=pitch,
                             gradient=gradient, grad_angle=grad_angle)
        elif fx == "glitch":
            glow(p, cx, cy, size * 0.82, QColor(main_tint.red(), main_tint.green(), main_tint.blue(), 90), 42)

        if fx == "glitch":
            self._draw_frame(p, QColor(56, 232, 255), ang, cx - size * 0.055, cy, size, opacity=0.58,
                             pitch_deg=pitch)
            self._draw_frame(p, QColor(244, 114, 182), ang, cx + size * 0.055, cy, size, opacity=0.58,
                             pitch_deg=pitch)

        self._draw_frame(p, tint, ang, cx, cy, size, opacity=1.0, pitch_deg=pitch,
                         gradient=gradient, grad_angle=grad_angle)

        if fx == "holo":
            self._paint_scanlines(p, cx, cy, size, t)
        elif fx == "glitch":
            # 每 3 个节拍触发一次横向切片错位，增强故障感
            tick = int(t * 5.0)
            if tick % 3 == 0:
                pix = self._frame(tint, ang, pitch, gradient, grad_angle)
                slice_h = max(2.0, size * 0.12)
                sy = cy - size * 0.22 + ((tick * 0.37) % 1.0) * size * 0.42
                shift = size * (0.10 if (tick % 2 == 0) else -0.09)
                p.save()
                p.setClipRect(QRectF(cx - size, sy, size * 2.0, slice_h))
                p.drawPixmap(QRectF(cx + shift - size / 2.0, cy - size / 2.0, size, size),
                             pix, QRectF(pix.rect()))
                p.restore()

        count = max(0, min(18, int(particles) // 10))
        if count > 0:
            p.setPen(Qt.NoPen)
            for i in range(count):
                ang_p = t * (0.9 + (i % 3) * 0.25) + i * 2.399
                rad = size * (0.32 + 0.16 * ((i * 37) % 7) / 6.0)
                px = cx + math.cos(ang_p) * rad
                py = cy + math.sin(ang_p * 1.13) * rad * 0.85
                alpha = int(70 + 80 * (0.5 + 0.5 * math.sin(t * 2.4 + i * 1.3)))
                p.setBrush(QColor(150, 232, 255, alpha))
                p.drawEllipse(QPointF(px, py), 0.85, 0.85)


_RENDERER_CACHE: "OrderedDict[tuple[str, str], GlbHeartRenderer]" = OrderedDict()


def get_heart_renderer(model_path: str = "", root=None) -> GlbHeartRenderer:
    ck = (str(root or ""), str(model_path or ""))
    cached = _RENDERER_CACHE.get(ck)
    if cached is not None:
        _RENDERER_CACHE.move_to_end(ck)
        return cached
    # 最多保留 4 个最近使用的渲染器（每个渲染器自带帧缓存，6 个全留内存偏高）
    while len(_RENDERER_CACHE) >= 4:
        _RENDERER_CACHE.popitem(last=False)
    model, _err = load_heart_model(model_path, root)
    rend = GlbHeartRenderer(model, source_key=str(model_path or ""))
    _RENDERER_CACHE[ck] = rend
    return rend