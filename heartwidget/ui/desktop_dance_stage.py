"""「教主降世」桌面舞蹈舞台窗口（Qt 全屏遮罩层）。

实现思路移植自 DesktopDance（© 2026 Jennifer Fang，PolyForm Noncommercial 1.0.0）：
  · 舞台是独立的全屏无边框窗口，只在自己的窗口里绘制壁纸遮罩与桌面图标副本；
  · 从不移动、隐藏、改名或删除任何真实桌面图标，窗口关闭后桌面立刻恢复；
  · 尽量贴在桌面图标之上、其他窗口之下，不抢焦点；按 Esc 或点击舞台即恢复；
  · 四套编舞（打篮球 / 列队 / 律动 / 自由）与自动切换由纯 Python 编舞器计算。
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import logging
import math
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QFileInfo, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QGuiApplication, QIcon, QLinearGradient, QPainter,
    QPen, QPixmap, QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QFileIconProvider, QStyle, QWidget

from ..features.desktop_dance import (
    AUTO_BEATS, MODE_LABELS, BeatClock, Choreographer, DanceConfig, Pose,
    grid_homes, normalize_config,
)

logger = logging.getLogger(__name__)


@dataclass
class DancerItem:
    name: str
    pixmap: QPixmap
    source: str = "desktop"


# ----------------------------------------------------------------------
# 桌面图标 / 已安装应用图标收集（只读取图标与名称，不读取文件内容）
# ----------------------------------------------------------------------
def _placeholder_pixmap(text: str, seed: int = 0) -> QPixmap:
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
    palette = [
        (QColor(28, 74, 128), QColor(86, 214, 255)),
        (QColor(66, 38, 120), QColor(190, 140, 255)),
        (QColor(20, 92, 82), QColor(90, 255, 198)),
        (QColor(112, 72, 24), QColor(255, 202, 118)),
    ]
    bg, fg = palette[seed % len(palette)]
    grad = QLinearGradient(0, 0, 64, 64)
    grad.setColorAt(0.0, bg.lighter(125))
    grad.setColorAt(1.0, bg.darker(135))
    p.setPen(QPen(fg, 1.6))
    p.setBrush(grad)
    p.drawRoundedRect(QRectF(4, 4, 56, 56), 12, 12)
    p.setPen(fg)
    f = QFont("Microsoft YaHei UI", 22)
    f.setBold(True)
    p.setFont(f)
    p.drawText(QRectF(4, 4, 56, 56), Qt.AlignCenter, (text or "图")[:1])
    p.end()
    return pm


def _pixmap_from_icon(icon: QIcon) -> QPixmap:
    if icon is None or icon.isNull():
        return QPixmap()
    for size in (64, 48, 32):
        pm = icon.pixmap(QSize(size, size))
        if not pm.isNull():
            return pm.scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation) if pm.size() != QSize(64, 64) else pm
    return QPixmap()


def _iter_shortcut_paths(root: Path, max_depth: int = 2, limit: int = 120) -> list[Path]:
    out: list[Path] = []
    if not root.exists():
        return out
    base_depth = len(root.parts)
    try:
        for cur, dirs, files in os.walk(root):
            cur_p = Path(cur)
            depth = len(cur_p.parts) - base_depth
            if depth >= max_depth:
                dirs[:] = []
            dirs.sort()
            for fn in sorted(files):
                low = fn.lower()
                if low.endswith(".lnk") or low.endswith(".url"):
                    out.append(cur_p / fn)
                    if len(out) >= limit:
                        return out
    except OSError:
        pass
    return out


def collect_dancer_items(count: int) -> list[DancerItem]:
    """收集桌面图标；不足时借用开始菜单应用图标，最后用占位图标补齐。"""
    try:
        count = max(1, min(80, int(count)))
    except (TypeError, ValueError):
        count = 28
    provider = QFileIconProvider()
    items: list[DancerItem] = []
    seen: set[str] = set()

    def add_item(name: str, icon: QIcon, source: str) -> None:
        key = name.strip().lower()
        if not key or key in seen:
            return
        pm = _pixmap_from_icon(icon)
        if pm.isNull():
            pm = _placeholder_pixmap(name, len(items))
        seen.add(key)
        clean = (name or "图标").strip()
        if len(clean) > 16:
            clean = clean[:15] + "…"
        items.append(DancerItem(clean, pm, source))

    desktop_candidates: list[Path] = []
    try:
        from PySide6.QtCore import QStandardPaths
        dloc = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation)
        if dloc:
            desktop_candidates.append(Path(dloc))
    except Exception:
        pass
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    for p in (home / "Desktop", home / "桌面"):
        if p not in desktop_candidates:
            desktop_candidates.append(p)

    desktop_dir: Path | None = None
    for cand in desktop_candidates:
        if cand.exists() and cand.is_dir():
            desktop_dir = cand
            break
    if desktop_dir is not None:
        try:
            entries = sorted(os.scandir(desktop_dir), key=lambda e: e.name.lower())
        except OSError:
            entries = []
        for ent in entries:
            if len(items) >= count:
                break
            nm = ent.name
            low = nm.lower()
            if low == "desktop.ini" or nm.startswith("."):
                continue
            try:
                if not ent.is_file() and not ent.is_dir():
                    continue
            except OSError:
                continue
            p = Path(ent.path)
            label = p.stem if low.endswith((".lnk", ".url")) else nm
            if low.endswith((".lnk", ".url")):
                # 快捷方式名称本身就是可读应用名，保留
                label = p.stem
            try:
                icon = provider.icon(QFileInfo(str(p)))
            except Exception:
                icon = QIcon()
            add_item(label, icon, "desktop")

    if len(items) < count:
        menu_roots = []
        pd = os.environ.get("ProgramData")
        ad = os.environ.get("APPDATA")
        if pd:
            menu_roots.append(Path(pd) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
        if ad:
            menu_roots.append(Path(ad) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
        for root in menu_roots:
            if len(items) >= count:
                break
            for sp in _iter_shortcut_paths(root, limit=160):
                if len(items) >= count:
                    break
                try:
                    icon = provider.icon(QFileInfo(str(sp)))
                except Exception:
                    icon = QIcon()
                add_item(sp.stem, icon, "app")

    if len(items) < count:
        style = QApplication.style() if QApplication.instance() is not None else None
        std_icons: list[QIcon] = []
        if style is not None:
            for sp in (QStyle.SP_DesktopIcon, QStyle.SP_DirIcon, QStyle.SP_FileIcon,
                       QStyle.SP_DriveHDIcon, QStyle.SP_ComputerIcon, QStyle.SP_BrowserReload,
                       QStyle.SP_MediaPlay, QStyle.SP_FileDialogDetailedView):
                try:
                    std_icons.append(style.standardIcon(sp))
                except Exception:
                    pass
        std_names = ["桌面", "文件夹", "文档", "硬盘", "此电脑", "浏览器", "音乐", "图库",
                     "应用 A", "应用 B", "应用 C", "应用 D"]
        idx = 0
        while len(items) < count:
            label = std_names[idx % len(std_names)]
            if idx >= len(std_names):
                label = f"{label}{idx // len(std_names) + 1}"
            icon = std_icons[idx % len(std_icons)] if std_icons else QIcon()
            add_item(label, icon, "builtin")
            idx += 1

    return items[:count]


# ----------------------------------------------------------------------
# 壁纸遮罩
# ----------------------------------------------------------------------
def load_wallpaper_pixmap(w: int, h: int) -> QPixmap | None:
    """读取当前 Windows 桌面壁纸并铺满舞台；失败返回 None 由舞台画深色底。"""
    w, h = max(1, int(w)), max(1, int(h))
    path = ""
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as key:
                val, _ = winreg.QueryValueEx(key, "Wallpaper")
                cand = os.path.expandvars(str(val or "").strip())
                if cand and os.path.isfile(cand):
                    path = cand
        except Exception:
            path = ""
    if not path:
        return None
    pm = QPixmap(path)
    if pm.isNull():
        return None
    scaled = pm.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    out = QPixmap(w, h)
    out.fill(QColor(5, 10, 22))
    p = QPainter(out)
    p.drawPixmap((w - scaled.width()) // 2, (h - scaled.height()) // 2, scaled)
    p.end()
    return out


# ----------------------------------------------------------------------
# Windows 原生层级辅助
# ----------------------------------------------------------------------
def _win32_signatures(user32) -> None:
    user32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
    user32.FindWindowW.restype = wt.HWND
    user32.FindWindowExW.argtypes = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR]
    user32.FindWindowExW.restype = wt.HWND
    user32.GetWindow.argtypes = [wt.HWND, ctypes.c_uint]
    user32.GetWindow.restype = wt.HWND
    user32.SetWindowPos.argtypes = [
        wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, ctypes.c_uint,
    ]
    user32.SetWindowPos.restype = wt.BOOL


def _find_desktop_host() -> int:
    if sys.platform != "win32":
        return 0
    user32 = ctypes.windll.user32
    _win32_signatures(user32)
    progman = user32.FindWindowW("Progman", None)
    if progman and user32.FindWindowExW(wt.HWND(progman), wt.HWND(0), "SHELLDLL_DefView", None):
        return int(progman or 0)
    w = wt.HWND(0)
    for _ in range(200):
        w = user32.FindWindowExW(wt.HWND(0), w, "WorkerW", None)
        if not w:
            break
        if user32.FindWindowExW(w, wt.HWND(0), "SHELLDLL_DefView", None):
            return int(w)
    return 0


def _is_above(a: int, b: int) -> bool:
    if sys.platform != "win32" or not a or not b:
        return False
    user32 = ctypes.windll.user32
    _win32_signatures(user32)
    w = wt.HWND(a)
    for _ in range(5000):
        w = user32.GetWindow(w, 2)  # GW_HWNDNEXT
        if not w:
            return False
        if int(w) == int(b):
            return True
    return False


def _bring_above_desktop_only(hwnd: int) -> None:
    """把舞台放到最底层；若被桌面窗口压住，则挪到桌面窗口正上方一层。"""
    if sys.platform != "win32" or not hwnd:
        return
    user32 = ctypes.windll.user32
    _win32_signatures(user32)
    try:
        get_long = user32.GetWindowLongPtrW
        set_long = user32.SetWindowLongPtrW
        get_long.restype = ctypes.c_ssize_t
        get_long.argtypes = [wt.HWND, ctypes.c_int]
        set_long.restype = ctypes.c_ssize_t
        set_long.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
    except AttributeError:
        get_long = user32.GetWindowLongW
        set_long = user32.SetWindowLongW
        get_long.restype = ctypes.c_long
        get_long.argtypes = [wt.HWND, ctypes.c_int]
        set_long.restype = ctypes.c_long
        set_long.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_long]

    GWL_EXSTYLE = -20
    WS_EX_NOACTIVATE = 0x08000000
    WS_EX_TOOLWINDOW = 0x00000080
    SWP_NOSIZE = 0x0001
    SWP_NOMOVE = 0x0002
    SWP_NOACTIVATE = 0x0010
    flags = SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
    h = wt.HWND(int(hwnd))
    try:
        ex = int(get_long(h, GWL_EXSTYLE))
        set_long(h, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        user32.SetWindowPos(h, wt.HWND(1), 0, 0, 0, 0, flags)  # HWND_BOTTOM
        host = _find_desktop_host()
        if host and _is_above(host, int(hwnd)):
            prev = user32.GetWindow(wt.HWND(host), 3)  # GW_HWNDPREV
            if prev and int(prev) != int(hwnd):
                user32.SetWindowPos(h, prev, 0, 0, 0, 0, flags)
    except Exception:
        logger.exception("设置舞台窗口层级失败")


class DesktopDanceStage(QWidget):
    """全屏桌面舞蹈舞台。"""

    modeChanged = Signal(str)

    def __init__(self, items: list[DancerItem], config: dict | DanceConfig, *,
                 on_stop=None, parent=None) -> None:
        super().__init__(parent)
        self._on_stop = on_stop
        self._config = config if isinstance(config, DanceConfig) else normalize_config(config)
        self._items = list(items)
        if not self._items:
            self._items = [DancerItem("图标", _placeholder_pixmap("图"), "builtin")]
        app = QGuiApplication.instance()
        screen = QGuiApplication.primaryScreen()
        self._screen_geo = screen.geometry() if screen is not None else QRectF(0, 0, 1280, 720).toRect()
        self._w = max(320, int(self._screen_geo.width()))
        self._h = max(240, int(self._screen_geo.height()))
        self._configure_window_flags()

        n = len(self._items)
        base = max(34.0, min(62.0, min(self._w, self._h) * 0.058))
        if n > 32:
            base *= max(0.62, 1.0 - (n - 32) * 0.012)
        self._icon_size = float(base)
        self._homes = grid_homes(n, float(self._w), float(self._h), self._icon_size)
        self._chor = Choreographer(
            self._w, self._h, self._icon_size, self._homes,
            ball_index=self._config.ball_index % max(1, n), mode=self._config.mode,
        )
        self._chor.amp = self._config.size_pct / 100.0
        self._clock = BeatClock()
        self._wallpaper = load_wallpaper_pixmap(self._w, self._h)
        self._poses: list[Pose] = []
        self._last_tick = time.monotonic()
        self._stopping = False
        self._started = False
        self._esc_down = self._raw_esc_down()
        self._title_font = QFont("Microsoft YaHei UI", 9)
        self._name_metrics = QFontMetrics(self._title_font)
        self._last_mode_emit = self._config.mode

        self.setWindowTitle("教主降世 · 舞台")
        self.setGeometry(self._screen_geo)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TranslucentBackground, False)
        self.setFocusPolicy(Qt.NoFocus)
        self.setMouseTracking(False)
        self.setCursor(Qt.ArrowCursor)

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._on_tick)
        self._esc_timer = QTimer(self)
        self._esc_timer.setInterval(50)
        self._esc_timer.timeout.connect(self._poll_escape)

    def _configure_window_flags(self) -> None:
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnBottomHint)

    # ------------------------------------------------------------------
    def start(self) -> None:
        self._started = True
        self._last_tick = time.monotonic()
        self.show()
        hwnd = int(self.winId())
        QTimer.singleShot(0, lambda h=hwnd: _bring_above_desktop_only(h))
        QTimer.singleShot(120, lambda h=hwnd: _bring_above_desktop_only(h))
        self._timer.start()
        self._esc_timer.start()

    def stop_silent(self) -> None:
        """由控制窗口主动关闭：不回调 on_stop，直接撤掉舞台恢复桌面。"""
        self._on_stop = None
        self.request_stop("控制窗口关闭", silent=True)

    def apply_config(self, config: dict | DanceConfig) -> None:
        cfg = config if isinstance(config, DanceConfig) else normalize_config(config)
        if cfg.mode != self._chor.mode:
            self._chor.set_mode(cfg.mode, self._clock.beat)
            self._last_mode_emit = cfg.mode
        self._chor.amp = cfg.size_pct / 100.0
        self._chor.ball_index = cfg.ball_index % max(1, len(self._items))
        self._config = cfg

    # ------------------------------------------------------------------
    def _raw_esc_down(self) -> bool:
        if sys.platform != "win32":
            return False
        try:
            return bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000)
        except Exception:
            return False

    def _poll_escape(self) -> None:
        down = self._raw_esc_down()
        if down and not self._esc_down:
            self.request_stop("Esc")
            return
        self._esc_down = down

    def _on_tick(self) -> None:
        if self._stopping:
            return
        now = time.monotonic()
        dt = max(0.0, min(0.12, now - self._last_tick))
        self._last_tick = now
        cfg = self._config
        tempo = self._clock.update(
            dt, speed=cfg.speed_pct / 100.0, follow_beat=cfg.follow_beat,
        )
        if cfg.auto_switch:
            elapsed = self._clock.beat - self._chor.mode_start_beat
            if elapsed >= AUTO_BEATS.get(self._chor.mode, 16.0):
                nxt = self._chor.next_mode()
                self._chor.set_mode(nxt, self._clock.beat)
                # 同步本地配置对象的 mode，供控制窗读取
                if isinstance(cfg, DanceConfig):
                    cfg.mode = nxt
                self.modeChanged.emit(nxt)
        self._chor.amp = cfg.size_pct / 100.0
        self._chor.ball_index = cfg.ball_index % max(1, len(self._items))
        self._poses = self._chor.poses(len(self._items), tempo)
        self.update()

    # ------------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.request_stop("点击桌面")
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.request_stop("Esc")
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._stopping:
            self._stopping = True
            self._timer.stop()
            self._esc_timer.stop()
            cb, self._on_stop = self._on_stop, None
            if cb is not None:
                try:
                    cb("窗口关闭")
                except Exception:
                    logger.exception("教主降世舞台关闭回调异常")
        super().closeEvent(event)

    def request_stop(self, reason: str = "", *, silent: bool = False) -> None:
        if self._stopping:
            return
        self._stopping = True
        self._timer.stop()
        self._esc_timer.stop()
        cb, self._on_stop = self._on_stop, None
        self.close()
        if not silent and cb is not None:
            try:
                cb(reason)
            except Exception:
                logger.exception("教主降世舞台停止回调异常")
        self.deleteLater()

    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(
            QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True
        )
        if self._wallpaper is not None and not self._wallpaper.isNull():
            p.drawPixmap(0, 0, self._wallpaper)
        else:
            self._paint_fallback_bg(p)
        self._paint_poses(p)
        p.end()

    def _paint_fallback_bg(self, p: QPainter) -> None:
        w, h = self._w, self._h
        grad = QLinearGradient(0, 0, w, h)
        grad.setColorAt(0.0, QColor(5, 10, 24))
        grad.setColorAt(0.55, QColor(10, 20, 46))
        grad.setColorAt(1.0, QColor(16, 8, 38))
        p.fillRect(0, 0, w, h, grad)
        glow = QRadialGradient(QPointF(w * 0.5, h * 0.45), max(w, h) * 0.48)
        glow.setColorAt(0.0, QColor(56, 180, 255, 52))
        glow.setColorAt(0.55, QColor(120, 80, 255, 22))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(0, 0, w, h, glow)
        p.setPen(QPen(QColor(86, 180, 255, 20), 1.0))
        step = max(48, int(min(w, h) / 18))
        for x in range(0, w, step):
            p.drawLine(x, 0, x, h)
        for y in range(0, h, step):
            p.drawLine(0, y, w, y)

    def _paint_poses(self, p: QPainter) -> None:
        n = len(self._items)
        poses = self._poses
        if len(poses) != n:
            return
        show_names = bool(self._config.show_names)
        ball_idx = self._config.ball_index % max(1, n)
        order = sorted(range(n), key=lambda i: (poses[i].z, i))
        size = self._icon_size
        for i in order:
            pose = poses[i]
            if pose.alpha <= 0.01:
                continue
            item = self._items[i]
            p.save()
            p.setOpacity(max(0.0, min(1.0, pose.alpha)))
            p.translate(pose.x, pose.y)
            p.rotate(pose.rot)
            p.scale(pose.sx, pose.sy)
            half = size / 2.0
            p.drawPixmap(QRectF(-half, -half, size, size), item.pixmap,
                         QRectF(item.pixmap.rect()))
            p.restore()
            if show_names and i != ball_idx and pose.alpha > 0.5:
                scaled_half = half * max(pose.sx, pose.sy)
                label_w = max(74.0, size * 2.2)
                rect = QRectF(pose.x - label_w / 2.0, pose.y + scaled_half + 2.0, label_w, 26.0)
                text = self._name_metrics.elidedText(item.name, Qt.ElideRight, int(label_w))
                p.save()
                p.setFont(self._title_font)
                p.setPen(QColor(0, 0, 0, 170))
                for dx, dy in ((0, 1), (1, 1), (-1, 1), (1, 0), (-1, 0)):
                    p.drawText(rect.translated(dx, dy), Qt.AlignHCenter | Qt.AlignTop, text)
                p.setPen(QColor(244, 248, 255, 236))
                p.drawText(rect, Qt.AlignHCenter | Qt.AlignTop, text)
                p.restore()


__all__ = [
    "DancerItem", "DesktopDanceStage", "collect_dancer_items", "load_wallpaper_pixmap",
]