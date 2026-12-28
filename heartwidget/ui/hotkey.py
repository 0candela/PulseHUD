"""全局热键：字符串解析（'Ctrl+Alt+P' → Win32 修饰符 + 虚拟键码）与 Qt 键盘事件格式化。"""

from __future__ import annotations

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312

# C# HotkeyKeyName 对齐的虚拟键码表
_SYMBOL_VK = {
    "`": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD, "\\": 0xDC,
    ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF,
}
_NAMED_VK = {
    "space": 0x20, "tab": 0x09, "insert": 0x2D, "delete": 0x2E,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
}


def parse_hotkey(spec: str) -> tuple[int, int | None]:
    """解析 'Ctrl+Alt+P'、'Shift+F5'、'Ctrl+Num1' 等组合键；解析失败返回 (0, None)。"""
    mods = 0
    vk: int | None = None
    for token in (spec or "").replace(" ", "").split("+"):
        t = token.lower()
        if t in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif t == "alt":
            mods |= MOD_ALT
        elif t == "shift":
            mods |= MOD_SHIFT
        elif t in ("win", "meta"):
            mods |= MOD_WIN
        elif len(t) == 1 and (t.isalpha() or t.isdigit()):
            vk = ord(t.upper())
        elif t.startswith("f") and t[1:].isdigit() and 1 <= int(t[1:]) <= 24:
            vk = 0x70 + int(t[1:]) - 1
        elif t.startswith("num") and t[3:].isdigit() and len(t[3:]) == 1:
            vk = 0x60 + int(t[3:])
        elif token in _SYMBOL_VK:
            vk = _SYMBOL_VK[token]
        elif t in _NAMED_VK:
            vk = _NAMED_VK[t]
    return mods, vk


def _qt():
    from PySide6.QtCore import Qt
    return Qt


def hotkey_from_event(event) -> str | None:
    """把 Qt 按键事件转成 C# 风格热键文本；仅修饰键/无修饰普通键/未知键返回 None。"""
    Qt = _qt()
    mods = event.modifiers()
    key = event.key()
    if key in (
        Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr,
        Qt.Key_Super_L, Qt.Key_Super_R, Qt.Key_Hyper_L, Qt.Key_Hyper_R,
        Qt.Key_CapsLock, Qt.Key_NumLock, Qt.Key_ScrollLock,
    ):
        return None
    if Qt.Key_A <= key <= Qt.Key_Z:
        name = chr(ord("A") + (key - Qt.Key_A))
    elif Qt.Key_0 <= key <= Qt.Key_9:
        digit = str(key - Qt.Key_0)
        name = ("Num" + digit) if (mods & Qt.KeypadModifier) else digit
    elif Qt.Key_F1 <= key <= Qt.Key_F24:
        name = f"F{int(key - Qt.Key_F1 + 1)}"
    else:
        name = {
            Qt.Key_Space: "Space", Qt.Key_Tab: "Tab", Qt.Key_Insert: "Insert",
            Qt.Key_Delete: "Delete", Qt.Key_Home: "Home", Qt.Key_End: "End",
            Qt.Key_PageUp: "PageUp", Qt.Key_PageDown: "PageDown",
            Qt.Key_Up: "Up", Qt.Key_Down: "Down", Qt.Key_Left: "Left", Qt.Key_Right: "Right",
            Qt.Key_QuoteLeft: "`", Qt.Key_Minus: "-", Qt.Key_Equal: "=",
            Qt.Key_BracketLeft: "[", Qt.Key_BracketRight: "]", Qt.Key_Backslash: "\\",
            Qt.Key_Semicolon: ";", Qt.Key_Apostrophe: "'", Qt.Key_Comma: ",",
            Qt.Key_Period: ".", Qt.Key_Slash: "/",
        }.get(key, "")
    if not name:
        return None
    ctrl = bool(mods & Qt.ControlModifier)
    alt = bool(mods & Qt.AltModifier)
    shift = bool(mods & Qt.ShiftModifier)
    is_func = Qt.Key_F1 <= key <= Qt.Key_F12
    if not (ctrl or alt or shift) and not is_func:
        return None
    combo = ""
    if ctrl:
        combo += "Ctrl+"
    if alt:
        combo += "Alt+"
    if shift:
        combo += "Shift+"
    return combo + name