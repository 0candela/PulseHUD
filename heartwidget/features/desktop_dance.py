"""「教主降世」桌面图标舞蹈核心（纯 Python，不依赖 Qt，便于单测）。

功能移植自开源项目 DesktopDance（https://github.com/jiafufang63-cpu/DesktopDance）：
Required Notice: Copyright (c) 2026 Jennifer Fang
Licensed under the PolyForm Noncommercial License 1.0.0（仅限非商业用途）。
本文件为 Python 重写版本，并改造成 PulseHUD 项目的全息赛博控制界面与节拍调度。

坐标约定：输出的 Pose 使用屏幕逻辑坐标（原点左上、x 向右、y 向下、旋转角度为度），
与 Qt 舞台绘制保持一致；队形公式沿用原作「原点左下、y 向上」的数学表达后再翻转。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

MODES: tuple[str, ...] = ("basketball", "snake", "groove", "free")
MODE_LABELS = {
    "basketball": "打篮球",
    "snake": "列队",
    "groove": "律动",
    "free": "自由",
}
AUTO_BEATS = {
    "basketball": 32.0,
    "snake": 44.0,
    "groove": 16.0,
    "free": 16.0,
}
DEFAULT_BPM = 120.0


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smooth(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


@dataclass(frozen=True)
class Vec:
    x: float = 0.0
    y: float = 0.0


@dataclass(frozen=True)
class Pose:
    """一个图标在当前帧的姿态（屏幕坐标）。"""

    x: float
    y: float
    rot: float = 0.0          # 角度制，顺时针为正
    sx: float = 1.0
    sy: float = 1.0
    alpha: float = 1.0
    z: float = 0.0


@dataclass(frozen=True)
class Tempo:
    beat: float = 0.0
    dbeat: float = 0.0
    dt: float = 0.0
    energy: float = 0.6
    pulse: float = 0.0


class BeatClock:
    """离线节拍时钟：默认内置 120 BPM，可用速度倍率缩放；不采集系统音频。"""

    def __init__(self, bpm: float = DEFAULT_BPM) -> None:
        self.base_bpm = float(bpm)
        self.beat = 0.0
        self.pulse = 0.0
        self.energy = 0.55
        self.last_dbeat = 0.0

    def update(self, dt: float, *, speed: float = 1.0, follow_beat: bool = True) -> Tempo:
        dt = clamp(float(dt), 0.0, 0.1)
        bpm = max(30.0, self.base_bpm * clamp(float(speed), 0.25, 3.0))
        old_beat = self.beat
        dbeat = dt * bpm / 60.0
        self.beat += dbeat
        self.last_dbeat = dbeat
        if follow_beat and int(self.beat) != int(old_beat):
            self.pulse = 1.0
        self.pulse = max(0.0, self.pulse - dt * 3.8)
        if follow_beat:
            self.energy = 0.55 + 0.20 * (0.5 + 0.5 * math.sin(self.beat * math.pi * 0.5))
        else:
            self.energy = 0.48
        return Tempo(
            beat=self.beat, dbeat=dbeat, dt=dt,
            energy=self.energy, pulse=self.pulse,
        )


def _sample_polyline(points: list[Vec], t: float) -> Vec:
    """沿折线按弧长比例取点，t ∈ [0,1]。"""
    if not points:
        return Vec()
    if len(points) == 1:
        return points[0]
    lengths = [
        math.hypot(points[i].x - points[i - 1].x, points[i].y - points[i - 1].y)
        for i in range(1, len(points))
    ]
    total = sum(lengths)
    if total <= 1e-9:
        return points[0]
    want = clamp(t, 0.0, 1.0) * total
    for i, seg in enumerate(lengths):
        if want <= seg or i == len(lengths) - 1:
            f = (want / seg) if seg > 1e-9 else 0.0
            a, b = points[i], points[i + 1]
            return Vec(lerp(a.x, b.x, f), lerp(a.y, b.y, f))
        want -= seg
    return points[-1]


def _allocate(total: int, weights: list[float]) -> list[int]:
    """把 total 个图标按权重分给各部位，尽量每个部位至少 1 个。"""
    if total <= 0:
        return [0] * len(weights)
    wsum = sum(max(0.0, w) for w in weights) or 1.0
    counts = [max(1 if total >= len(weights) else 0,
                  int(round(total * max(0.0, w) / wsum))) for w in weights]
    while sum(counts) > total:
        best = max(
            (i for i in range(len(counts)) if counts[i] > (1 if total >= len(weights) else 0)),
            key=lambda i: counts[i] / max(1e-6, weights[i]),
            default=-1,
        )
        if best < 0:
            break
        counts[best] -= 1
    guard = 0
    while sum(counts) < total and guard < 1000:
        best = max(range(len(counts)), key=lambda i: weights[i] / max(1, counts[i]))
        counts[best] += 1
        guard += 1
    return counts


def grid_homes(n: int, w: float, h: float, icon_size: float) -> list[Vec]:
    """给「律动」模式生成均匀的初始站位（屏幕坐标）。"""
    if n <= 0:
        return []
    ratio = max(0.4, float(w) / max(1.0, float(h)))
    cols = max(1, int(round(math.sqrt(n * ratio * 1.15))))
    cols = min(cols, n)
    rows = max(1, math.ceil(n / cols))
    sx = min(w * 0.86 / max(1, cols - 1), icon_size * 3.2) if cols > 1 else 0.0
    sy = min(h * 0.68 / max(1, rows - 1), icon_size * 2.6) if rows > 1 else 0.0
    grid_w = sx * (cols - 1)
    grid_h = sy * (rows - 1)
    x0 = (w - grid_w) / 2.0
    y0 = h * 0.16 + (h * 0.68 - grid_h) / 2.0
    homes: list[Vec] = []
    for i in range(n):
        r, c = divmod(i, cols)
        in_row = min(cols, n - r * cols)
        row_offset = (cols - in_row) * sx * 0.5
        homes.append(Vec(x0 + row_offset + c * sx, y0 + r * sy))
    return homes


class Choreographer:
    """四种模式编舞器：打篮球 / 列队 / 律动 / 自由。"""

    def __init__(self, stage_w: float, stage_h: float, icon_size: float,
                 homes: list[Vec] | None = None, *, ball_index: int = 0,
                 mode: str = "basketball") -> None:
        self.w = max(1.0, float(stage_w))
        self.h = max(1.0, float(stage_h))
        self.icon_size = max(12.0, float(icon_size))
        self.homes = list(homes or [])
        self.ball_index = int(ball_index)
        self.amp = 1.0
        self.mode = mode if mode in MODES else "basketball"
        self.mode_start_beat = 0.0
        self._last_poses: list[Pose] = []
        self._prev_poses: list[Pose] = []
        self._transition = 1.0

    @property
    def base_scale(self) -> float:
        return 0.78 if self.h > self.w else 1.0

    def set_mode(self, mode: str, beat: float, *, reset_start: bool = True) -> None:
        if mode not in MODES:
            mode = "basketball"
        if mode == self.mode and not reset_start:
            return
        self._prev_poses = list(self._last_poses)
        self._transition = 0.0 if self._prev_poses else 1.0
        self.mode = mode
        if reset_start:
            self.mode_start_beat = float(beat)

    def next_mode(self) -> str:
        idx = MODES.index(self.mode) if self.mode in MODES else 0
        return MODES[(idx + 1) % len(MODES)]

    def poses(self, n: int, tempo: Tempo) -> list[Pose]:
        n = max(0, int(n))
        if n <= 0:
            self._last_poses = []
            return []
        if self.mode == "basketball":
            target = self._basketball(n, tempo)
        elif self.mode == "snake":
            target = self._snake(n, tempo)
        elif self.mode == "groove":
            target = self._groove(n, tempo)
        else:
            target = self._free(n, tempo)

        prev = self._prev_poses
        if self._transition < 1.0 and len(prev) == n:
            self._transition = min(1.0, self._transition + tempo.dt / 0.55)
            a = smooth(self._transition)
            blended = []
            for p0, p1 in zip(prev, target):
                blended.append(Pose(
                    x=lerp(p0.x, p1.x, a), y=lerp(p0.y, p1.y, a),
                    rot=lerp(p0.rot, p1.rot, a),
                    sx=lerp(p0.sx, p1.sx, a), sy=lerp(p0.sy, p1.sy, a),
                    alpha=lerp(p0.alpha, p1.alpha, a), z=p1.z,
                ))
            result = blended
        else:
            result = target
        self._last_poses = list(result)
        return result

    # ------------------------------------------------------------------
    # 打篮球：图标拼成小人运球，篮球图标由用户指定
    # ------------------------------------------------------------------
    def _ring(self, n: int, tempo: Tempo) -> list[Pose]:
        cx, cy = self.w / 2.0, self.h / 2.0
        r = min(self.w, self.h) * 0.30
        k = self.base_scale
        out: list[Pose] = []
        for i in range(n):
            a = 2.0 * math.pi * i / max(1, n) - tempo.beat * 0.4
            sc = k * (1.0 + 0.15 * tempo.pulse)
            out.append(Pose(cx + r * math.cos(a), cy + r * math.sin(a), 0.0, sc, sc, 1.0, float(i)))
        return out

    def _basketball(self, n: int, tempo: Tempo) -> list[Pose]:
        if n < 8:
            return self._ring(n, tempo)
        ball_idx = self.ball_index % n
        body_indices = [i for i in range(n) if i != ball_idx]
        w, h = self.w, self.h
        k = self.base_scale
        scale = min(h * 0.80, w * 0.64) * k
        cx = w * 0.5
        floor_y = h * 0.90
        beat = tempo.beat
        phase = beat * math.pi
        pulse = tempo.pulse
        bob = 0.010 * abs(math.sin(phase)) + 0.006 * pulse
        sway = 0.022 * math.sin(beat * math.pi * 0.5)
        dribble = abs(math.cos(phase))

        def P(nx: float, ny: float) -> Vec:
            return Vec(cx + nx * scale, floor_y - ny * scale)

        hip = P(sway, 0.43 + bob)
        neck = P(sway + 0.025, 0.73 + bob)
        sh_l = P(sway - 0.15, 0.70 + bob)
        sh_r = P(sway + 0.18, 0.70 + bob)
        head_c = P(sway + 0.035, 0.875 + bob)
        head_r = 0.060 * scale
        elb_l = P(sway - 0.27, 0.63 + 0.02 * math.sin(phase * 0.5))
        hand_l = P(sway - 0.35, 0.69 + 0.05 * math.sin(phase))
        elb_r = P(sway + 0.25, 0.60 + 0.03 * dribble)
        hand_r = P(sway + 0.29, 0.46 + 0.08 * dribble)
        hip_l = P(sway - 0.075, 0.43 + bob)
        knee_l = P(sway - 0.14, 0.24 + bob * 0.7)
        foot_l = P(sway - 0.17, 0.035)
        hip_r = P(sway + 0.08, 0.43 + bob)
        knee_r = P(sway + 0.17, 0.24 + bob * 0.7)
        foot_r = P(sway + 0.21, 0.035)

        head_ring: list[Vec] = []
        for j in range(8):
            a = 2.0 * math.pi * j / 8.0 + beat * 0.35
            head_ring.append(Vec(head_c.x + math.cos(a) * head_r, head_c.y + math.sin(a) * head_r))

        parts: list[tuple[list[Vec], float]] = [
            ([hip, neck], 0.16),
            (head_ring + [head_ring[0]], 0.12),
            ([sh_l, elb_l, hand_l], 0.16),
            ([sh_r, elb_r, hand_r], 0.16),
            ([hip_l, knee_l, foot_l], 0.20),
            ([hip_r, knee_r, foot_r], 0.20),
        ]
        counts = _allocate(len(body_indices), [wt for _, wt in parts])
        out: list[Pose] = [Pose(0, 0) for _ in range(n)]
        body_pos = 0
        for (poly, _), cnt in zip(parts, counts):
            for j in range(cnt):
                t = (j + 0.5) / max(1, cnt)
                p = _sample_polyline(poly, t)
                idx = body_indices[body_pos]
                body_pos += 1
                sc = k * (1.0 + 0.035 * pulse)
                out[idx] = Pose(p.x, p.y, 0.0, sc, sc, 1.0, 10.0 + idx * 0.01)
        while body_pos < len(body_indices):
            idx = body_indices[body_pos]
            body_pos += 1
            p = P(sway, 0.58)
            out[idx] = Pose(p.x, p.y, 0.0, k, k, 1.0, 10.0 + idx * 0.01)

        ball_x = P(sway + 0.31 + 0.03 * math.sin(phase * 0.5), 0.0).x
        ball_y = floor_y - (0.075 + 0.42 * dribble) * scale
        ball_s = k * (1.08 + 0.08 * pulse)
        out[ball_idx] = Pose(ball_x, ball_y, -beat * 300.0, ball_s, ball_s, 1.0, 40.0)
        return out

    # ------------------------------------------------------------------
    # 列队：小列 → 拉长 → S 形 ⇄ Y 形，波浪沿队伍传递（移植自 DesktopDance）
    # ------------------------------------------------------------------
    def _snake(self, n: int, tempo: Tempo) -> list[Pose]:
        w, h = self.w, self.h
        b = tempo.beat - self.mode_start_beat
        e, pulse = tempo.energy, tempo.pulse
        cx, cy = w / 2.0, h / 2.0
        portrait = h > w
        k = self.base_scale
        margin = self.icon_size * 0.55 * k
        amp = self.amp
        A = amp * self.icon_size * k * (0.45 + 0.9 * e)
        Lshort = min(h * 0.28, n * self.icon_size * 0.15)
        Llong = h - margin * 2.0
        grow = smooth((b - 4.0) / 4.0)
        toS = smooth((b - 8.0) / 3.0)
        wY = 0.0
        mirror = 1.0
        c = b - 11.0
        if c > 0:
            m = c % 48.0

            def bump(a0: float, b1: float, c1: float, d1: float) -> float:
                return smooth((m - a0) / (b1 - a0)) * (1.0 - smooth((m - c1) / (d1 - c1)))

            wY = bump(14, 16, 22, 24) + bump(38, 40, 46, 48)
            if 19 <= m < 43:
                mirror = -1.0
        L = lerp(Lshort, Llong, grow)
        stem_count = max(1, int(n * 0.42))
        arm_total = n - stem_count
        per_arm = max(1, (arm_total + 1) // 2)
        junction = Vec(cx, cy - h * 0.06)
        arm_dx = min(w * 0.40, h * 0.46) * (1.0 + 0.06 * math.sin(math.pi * b))
        drift = b * 0.10
        out: list[Pose] = []
        for i in range(n):
            u0 = (i / (n - 1)) if n > 1 else 0.5
            u = u0 + 0.010 * amp * math.sin(2.0 * math.pi * (b / 4.0 - u0 * 2.0))
            ph = math.pi * b - 2.0 * math.pi * 1.6 * u
            d = A * (0.45 * math.sin(math.pi * b) + 0.75 * math.sin(ph))
            p_line = Vec(cx + d * lerp(0.55, 1.0, grow), cy + (0.5 - u) * L)
            if portrait:
                p_s = Vec(cx + mirror * w * 0.30 * math.sin(2.0 * math.pi * 1.5 * u + drift) + d * 0.8,
                          h - margin - u * (h - margin * 2.0))
            else:
                p_s = Vec(margin + u * (w - margin * 2.0),
                          cy + mirror * h * 0.30 * math.sin(2.0 * math.pi * 1.25 * u + drift) + d * 0.8)
            if i >= arm_total:
                v = (i - arm_total + 1) / max(1, stem_count)
                p_y = Vec(lerp(junction.x, cx, v) + d * 0.6,
                          lerp(junction.y, margin, v))
            else:
                side = -1.0 if i % 2 == 0 else 1.0
                v = 1.0 - (i // 2) / max(1, per_arm)
                p_y = Vec(lerp(junction.x, cx + side * arm_dx, v) + d * 0.6,
                          lerp(junction.y, h - margin, v) + d * 0.25 * side)
            p = Vec(
                lerp(lerp(p_line.x, p_s.x, toS), p_y.x, wY),
                lerp(lerp(p_line.y, p_s.y, toS), p_y.y, wY),
            )
            y_up = p.y + 5.0 * pulse * amp
            tilt_rad = -0.20 * amp * math.cos(ph) * (0.6 + 0.6 * e)
            sc = k * (1.0 + 0.10 * pulse + 0.04 * math.sin(ph))
            out.append(Pose(
                p.x, h - y_up, -tilt_rad * 180.0 / math.pi, sc, sc, 1.0, float(n - i),
            ))
        return out

    # ------------------------------------------------------------------
    # 律动：按站位上下弹跳 + 压缩拉伸
    # ------------------------------------------------------------------
    def _groove(self, n: int, tempo: Tempo) -> list[Pose]:
        homes = self.homes
        if len(homes) < n:
            homes = grid_homes(n, self.w, self.h, self.icon_size)
        beat = tempo.beat
        pulse = tempo.pulse
        amp = self.amp
        k = self.base_scale
        out: list[Pose] = []
        for i in range(n):
            hpos = homes[i % len(homes)]
            row = int(hpos.y // max(1.0, self.icon_size * 1.35))
            ph = math.pi * beat + (math.pi if row % 2 else 0.0)
            hop = max(0.0, math.sin(ph)) * amp * self.icon_size * 0.52
            squash = math.sin(ph * 2.0) * 0.11 * amp
            sy = k * (1.0 + squash + 0.06 * pulse)
            sx = k * (1.0 - squash * 0.75)
            x = hpos.x + math.sin(math.pi * beat * 0.5 + i * 0.7) * amp * self.icon_size * 0.11
            y = hpos.y - hop
            rot = math.sin(ph) * 9.0 * amp
            out.append(Pose(x, y, rot, sx, sy, 1.0, float(i)))
        return out

    # ------------------------------------------------------------------
    # 自由：围绕中心四散跳动、旋转
    # ------------------------------------------------------------------
    def _free(self, n: int, tempo: Tempo) -> list[Pose]:
        w, h = self.w, self.h
        cx, cy = w / 2.0, h / 2.0
        beat = tempo.beat
        amp = self.amp
        k = self.base_scale
        rmax = min(w, h) * 0.36
        out: list[Pose] = []
        for i in range(n):
            a = 2.0 * math.pi * i / max(1, n) + beat * (0.42 if i % 2 == 0 else -0.34)
            rr = rmax * (0.68 + 0.28 * math.sin(beat * math.pi * 0.25 + i * 1.7))
            x = cx + math.cos(a) * rr * (w / max(1.0, min(w, h))) * 0.78
            y = cy + math.sin(a) * rr * 0.66 - abs(math.sin(math.pi * beat + i * 0.6)) * amp * self.icon_size * 0.35
            rot = 24.0 * amp * math.sin(math.pi * beat + i * 0.9)
            sc = k * (0.94 + 0.08 * tempo.pulse)
            out.append(Pose(x, y, rot, sc, sc, 1.0, float(i)))
        return out


@dataclass
class DanceConfig:
    mode: str = "basketball"
    auto_switch: bool = False
    ball_index: int = 0
    follow_beat: bool = True
    show_names: bool = True
    speed_pct: int = 100
    size_pct: int = 100
    count: int = 28
    extra: dict = field(default_factory=dict)


def normalize_config(raw: dict | None) -> DanceConfig:
    d = dict(raw or {})
    mode = str(d.get("mode") or "basketball")
    if mode not in MODES:
        mode = "basketball"
    return DanceConfig(
        mode=mode,
        auto_switch=bool(d.get("auto_switch", False)),
        ball_index=max(0, int(d.get("ball_index", 0) or 0)),
        follow_beat=bool(d.get("follow_beat", True)),
        show_names=bool(d.get("show_names", True)),
        speed_pct=max(60, min(160, int(d.get("speed_pct", 100) or 100))),
        size_pct=max(60, min(160, int(d.get("size_pct", 100) or 100))),
        count=max(12, min(60, int(d.get("count", 28) or 28))),
    )