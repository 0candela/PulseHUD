"""弹窗定位：统一把弹窗放进当前所有可见应用窗口之外的空位，避免互相覆盖。

优先继续排在当前最右侧窗口的右边；右侧放不下时在屏幕可用区域内寻找能容纳弹窗的
空档（优先更大的空档，包含最左侧的空白区域）；仍放不下时再退到整排窗口的下方或
上方，最后才按锚点夹紧到屏幕内。
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication


_SKIP_WINDOW_TYPES = {
    int(Qt.WindowType.Popup),
    int(Qt.WindowType.ToolTip),
    int(Qt.WindowType.SplashScreen),
}


def _is_popup_like(flags) -> bool:
    """仅过滤弹出菜单/提示浮层；普通 Window、Dialog、Tool 窗口都算占位窗口。"""
    try:
        window_type = int(flags) & int(Qt.WindowType.WindowType_Mask)
    except Exception:
        return False
    return window_type in _SKIP_WINDOW_TYPES


def _clamp(value: int, low: int, high: int) -> int:
    if high < low:
        return int(low)
    return int(max(low, min(value, high)))


def _dialog_size(dialog) -> tuple[int, int]:
    try:
        dw, dh = int(dialog.width()), int(dialog.height())
    except Exception:
        dw = dh = 0
    if dw <= 0 or dh <= 0:
        try:
            hint = dialog.sizeHint()
            dw = dw if dw > 0 else int(hint.width())
            dh = dh if dh > 0 else int(hint.height())
        except Exception:
            pass
    return max(1, dw), max(1, dh)


def _screen_for(anchor, dialog):
    screen = None
    if anchor is not None:
        try:
            if anchor.isVisible():
                screen = anchor.screen()
        except Exception:
            screen = None
    if screen is None:
        try:
            screen = dialog.screen()
        except Exception:
            screen = None
    if screen is None:
        try:
            screen = QGuiApplication.primaryScreen()
        except Exception:
            screen = None
    return screen


def _visible_obstacles(dialog, avail: QRect | None) -> list[QRect]:
    """当前所有可见应用顶层窗口占用的屏幕区域（排除正在定位的 dialog 与弹出菜单）。"""
    app = QApplication.instance()
    if app is None:
        return []
    rects: list[QRect] = []
    for w in app.topLevelWidgets():
        if w is dialog:
            continue
        try:
            if not w.isVisible() or w.isMinimized():
                continue
            if _is_popup_like(w.windowFlags()):
                continue
            geo = w.frameGeometry()
        except (RuntimeError, AttributeError):
            continue
        if geo.width() <= 0 or geo.height() <= 0:
            continue
        if avail is not None:
            geo = geo.intersected(avail)
            if geo.width() <= 0 or geo.height() <= 0:
                continue
        rects.append(geo)
    rects.sort(key=lambda r: (r.x(), r.y()))
    return rects


def _collides(x: int, y: int, dw: int, dh: int, obstacles: list[QRect]) -> bool:
    rect = QRect(int(x), int(y), int(dw), int(dh))
    return any(rect.intersects(o) for o in obstacles)


def _free_x_intervals(avail: QRect, obstacles: list[QRect], gap: int) -> list[tuple[int, int]]:
    """屏幕内未被窗口横向占用的空档（窗口左右预留 gap），按从左到右返回。"""
    start, end = avail.left(), avail.left() + avail.width()
    spans: list[tuple[int, int]] = []
    for o in obstacles:
        s = max(start, o.x() - gap)
        e = min(end, o.x() + o.width() + gap)
        if e > s:
            spans.append((s, e))
    spans.sort()
    merged: list[list[int]] = []
    for s, e in spans:
        if merged and s <= merged[-1][1]:
            if e > merged[-1][1]:
                merged[-1][1] = e
        else:
            merged.append([s, e])
    free: list[tuple[int, int]] = []
    cursor = start
    for s, e in merged:
        if s > cursor:
            free.append((cursor, s))
        if e > cursor:
            cursor = e
    if cursor < end:
        free.append((cursor, end))
    return free


def _free_y_intervals(avail: QRect, obstacles: list[QRect], gap: int) -> list[tuple[int, int]]:
    start, end = avail.top(), avail.top() + avail.height()
    spans: list[tuple[int, int]] = []
    for o in obstacles:
        s = max(start, o.y() - gap)
        e = min(end, o.y() + o.height() + gap)
        if e > s:
            spans.append((s, e))
    spans.sort()
    merged: list[list[int]] = []
    for s, e in spans:
        if merged and s <= merged[-1][1]:
            if e > merged[-1][1]:
                merged[-1][1] = e
        else:
            merged.append([s, e])
    free: list[tuple[int, int]] = []
    cursor = start
    for s, e in merged:
        if s > cursor:
            free.append((cursor, s))
        if e > cursor:
            cursor = e
    if cursor < end:
        free.append((cursor, end))
    return free


def beside_point(anchor, dialog, gap: int = 8, align_top: bool = True) -> QPoint:
    """计算 `dialog` 应落在的空位（不移动窗口）。

    规则：
    1. 优先放在当前最右侧可见窗口的右边，顶部与这一排窗口对齐；
    2. 右侧空间不足时，在屏幕可用区域内寻找能完整容纳弹窗的横向空档（优先最大的
       空档；最左侧空白可靠齐左边界/紧贴已有窗口左侧）；
    3. 横向都放不下时放到整排窗口下方或上方的空白横带；
    4. 实在没有足够空间时才退回旧的锚点右侧/左侧夹紧逻辑。
    """
    gap = max(0, int(gap))
    dw, dh = _dialog_size(dialog)
    screen = _screen_for(anchor, dialog)
    if screen is not None:
        avail = screen.availableGeometry()
        left, top = avail.left(), avail.top()
        right, bottom = left + avail.width(), top + avail.height()
        screen_rect = QRect(left, top, avail.width(), avail.height())
    else:
        left = top = -1_000_000
        right = bottom = 1_000_000
        screen_rect = None

    anchor_geo = None
    if anchor is not None:
        try:
            if anchor.isVisible():
                anchor_geo = anchor.frameGeometry()
        except Exception:
            anchor_geo = None

    obstacles = _visible_obstacles(dialog, screen_rect)
    if not obstacles:
        # 没有其它可见窗口时保持原有锚点定位行为，兼容单窗口/测试场景。
        if anchor_geo is not None:
            ax, ay, aw = anchor_geo.left(), anchor_geo.top(), anchor_geo.width()
            x = ax + aw + gap
            if screen is not None and x + dw > right:
                alt = ax - gap - dw
                if alt >= left:
                    x = alt
                else:
                    x = right - dw
            y = ay if align_top else ay + (anchor_geo.height() - dh) // 2
        else:
            x = left if screen is not None else 0
            y = top if screen is not None else 0
        if screen is not None:
            x = _clamp(x, left, right - dw)
            y = _clamp(y, top, bottom - dh)
        return QPoint(int(x), int(y))

    rightmost = max(obstacles, key=lambda r: r.x() + r.width())
    if align_top:
        row_y = rightmost.y()
    else:
        row_y = rightmost.y() + (rightmost.height() - dh) // 2
    row_y = _clamp(row_y, top, bottom - dh)

    # 1) 继续往最右边窗口的右侧排。
    x = rightmost.x() + rightmost.width() + gap
    if x + dw <= right and not _collides(x, row_y, dw, dh, obstacles):
        return QPoint(int(x), int(row_y))

    # 2) 右侧不够：找屏幕内可完整容纳的最大横向空档（左右都可，含窗口之间的空档）。
    if screen_rect is not None:
        free = _free_x_intervals(screen_rect, obstacles, gap)
        fits = [(a, b) for a, b in free if b - a >= dw]
        if fits:
            a, b = max(fits, key=lambda iv: (iv[1] - iv[0], iv[0]))
            left_edge = min(o.x() for o in obstacles)
            if b <= left_edge - gap:
                # 屏幕左侧空白：贴着最左窗口的左侧放，给后续窗口留出更靠左的位置。
                x = b - dw
            else:
                x = a
            x = _clamp(x, left, right - dw)
            if not _collides(x, row_y, dw, dh, obstacles):
                return QPoint(int(x), int(row_y))

        # 3) 横向没有完整空位：放到整排窗口下方 / 上方的空白横带。
        y_free = _free_y_intervals(screen_rect, obstacles, gap)
        y_fits = [(a, b) for a, b in y_free if b - a >= dh]
        if y_fits:
            if y_fits[-1][1] >= bottom:
                y = y_fits[-1][0]
            elif y_fits[0][0] <= top:
                y = y_fits[0][1] - dh
            else:
                a, b = max(y_fits, key=lambda iv: (iv[1] - iv[0], iv[0]))
                y = a
            y = _clamp(y, top, bottom - dh)
            leftmost = min(o.x() for o in obstacles)
            base_x = anchor_geo.x() if anchor_geo is not None else leftmost
            x = _clamp(base_x, left, right - dw)
            if not _collides(x, y, dw, dh, obstacles):
                return QPoint(int(x), int(y))

        # 4) 空间不够放整窗时，仍优先落进最大的空档，最后才退回旧的锚点策略。
        if free:
            a, b = max(free, key=lambda iv: (iv[1] - iv[0], iv[0]))
            if b - a < dw and a == left:
                x = a
            else:
                x = a
            x = _clamp(x, left, right - dw)
            if not _collides(x, row_y, dw, dh, obstacles):
                return QPoint(int(x), int(row_y))

    # 5) 极端情况兜底：旧锚点右侧 → 左侧 → 屏幕右缘夹紧。
    if anchor_geo is not None:
        ax, ay, aw = anchor_geo.left(), anchor_geo.top(), anchor_geo.width()
        x = ax + aw + gap
        if screen is not None and x + dw > right:
            alt = ax - gap - dw
            if alt >= left:
                x = alt
            else:
                x = right - dw
        y = ay if align_top else ay + (anchor_geo.height() - dh) // 2
    else:
        x = left if screen is not None else 0
        y = top if screen is not None else 0
    if screen is not None:
        x = _clamp(x, left, right - dw)
        y = _clamp(y, top, bottom - dh)
    return QPoint(int(x), int(y))


def place_beside(anchor, dialog, gap: int = 8, align_top: bool = True) -> QPoint:
    """把 `dialog` 放到当前窗口群之外的空位并返回落点。"""
    pt = beside_point(anchor, dialog, gap=gap, align_top=align_top)
    dialog.move(pt)
    return pt


def layout_right_chain(main_window, panels, gap: int = 10) -> None:
    """把主界面与弹窗按「主界面 → 第一个弹窗 → 第二个弹窗…」从左到右排成一行。

    所有弹窗都位于主界面右侧（先开设置再开监测 = 主界面/设置/监测；先开监测再开设置 =
    主界面/监测/设置）。右侧空间不足时把主界面左移到刚好能容纳整条链，保证顺序不变。
    若链中某个窗口仍与链外已打开窗口重叠，再把它挪到窗口群之外的空位。
    """
    panels = [p for p in (panels or []) if p is not None]
    if main_window is None or not panels:
        return
    try:
        main_geo = main_window.frameGeometry()
        screen = main_window.screen()
    except Exception:
        return
    if screen is None:
        screen = QGuiApplication.primaryScreen()
    avail = screen.availableGeometry() if screen is not None else None
    widths = [int(main_geo.width())] + [int(p.width()) for p in panels]
    total = sum(widths) + int(gap) * len(panels)
    left, top, right, bottom = -1_000_000, -1_000_000, 1_000_000, 1_000_000
    if avail is not None:
        left, top, right, bottom = avail.left(), avail.top(), avail.right() + 1, avail.bottom() + 1
    main_x, main_y = int(main_geo.left()), int(main_geo.top())
    if avail is not None and main_x + total > right:
        main_x = max(left, right - total)
        try:
            main_window.move(main_x, main_y)
        except Exception:
            pass
    prev_right = main_x + int(main_geo.width())
    prev_y = main_y
    for p in panels:
        try:
            pw, ph = int(p.width()), int(p.height())
        except Exception:
            continue
        x = prev_right + int(gap)
        y = prev_y
        if avail is not None:
            x = max(left, min(x, right - pw))
            y = max(top, min(y, bottom - ph))
        try:
            p.move(int(x), int(y))
        except Exception:
            pass
        prev_right = int(x) + pw
        prev_y = int(y)

    # 链外已有窗口（例如监测面板打开着的任务窗）：把发生重叠的链内窗口移到真正空位。
    try:
        from PySide6.QtWidgets import QWidget
        if isinstance(main_window, QWidget) and avail is not None:
            chain = [main_window, *panels]
            chain_ids = {id(w) for w in chain}
            extras: list[QRect] = []
            for w in QApplication.topLevelWidgets():
                if id(w) in chain_ids:
                    continue
                try:
                    if not w.isVisible() or w.isMinimized():
                        continue
                    if _is_popup_like(w.windowFlags()):
                        continue
                    geo = w.frameGeometry().intersected(avail)
                except (RuntimeError, AttributeError):
                    continue
                if geo.width() > 0 and geo.height() > 0:
                    extras.append(geo)
            if extras:
                anchor = main_window
                for p in panels:
                    try:
                        geo = p.frameGeometry()
                    except Exception:
                        anchor = p
                        continue
                    if any(geo.intersects(e) for e in extras):
                        try:
                            place_beside(anchor, p, gap=gap, align_top=True)
                        except Exception:
                            pass
                    anchor = p
    except Exception:
        pass


def layout_task_beside_panel(main_window, panel, dialog, gap: int = 10) -> None:
    """把从监测面板打开的任务窗紧贴面板右侧，排成「主界面 → 监测面板 → 任务窗」。

    设置页与监测面板互斥后，屏幕只需容纳这条三窗链；若主界面原本靠右，
    会先把主界面、监测面板整体左移，保证任务窗仍紧挨在监测面板右边且完整落在屏内。
    只有整条链确实宽过屏幕时，才退回 `place_beside()` 在屏幕空档里找位置。
    """
    if panel is None or dialog is None:
        return
    try:
        pw = int(panel.width())
        dw, _dh = _dialog_size(dialog)
        mw = 0
        if main_window is not None:
            mw = int(main_window.frameGeometry().width())
    except Exception:
        place_beside(panel, dialog, gap=gap, align_top=True)
        return
    gap = max(0, int(gap))
    screen = _screen_for(panel, dialog)
    avail_w = int(screen.availableGeometry().width()) if screen is not None else 10**9
    if main_window is not None and mw + pw + dw + 2 * gap <= avail_w:
        layout_right_chain(main_window, [panel, dialog], gap=gap)
        return
    if main_window is not None:
        try:
            layout_right_chain(main_window, [panel], gap=gap)
        except Exception:
            pass
    place_beside(panel, dialog, gap=gap, align_top=True)


def rightmost_visible(candidates, fallback=None):
    """从候选窗口中取当前可见且最靠右的一个（已销毁/隐藏的忽略），全部不可见回退 fallback。"""
    best = None
    best_right = None
    for cand in candidates:
        if cand is None:
            continue
        try:
            if not cand.isVisible():
                continue
            right = cand.frameGeometry().right()
        except (RuntimeError, AttributeError):
            continue
        if best is None or right > best_right:
            best, best_right = cand, right
    return best if best is not None else fallback