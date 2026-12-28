"""可复用样式工厂：所有控件 QSS 统一从这里产出，避免各个弹窗/控件到处复制样式字符串。

  DIALOG_QSS  深色玻璃风弹窗 / 表单控件样式（QDialog 及其子控件）
  MENU_QSS    右键菜单样式
  color_button_qss(...)  颜色选择按钮（背景=当前颜色，自动黑/白文字）
  swatch_qss(...)        调色器里的色块按钮
  icon_button_qss(...)   小图标按钮（可选扩展）
"""

from __future__ import annotations

TEXT_COLOR = "#DCEBFF"
ACCENT_COLOR = "#8FEBFF"
DIM_COLOR = "#7E8DB3"
CYAN = "#38E8FF"
PINK = "#F472B6"

DIALOG_QSS = f"""
QDialog, QWidget#panelRoot {{ background-color: #090D1F; color: {TEXT_COLOR}; }}
QLabel {{ color: {TEXT_COLOR}; font-size: 13px; background: transparent; }}
QLabel#titleLabel {{ font-size: 18px; font-weight: bold; color: {ACCENT_COLOR}; }}
QLabel#sectionTitle {{ font-size: 14px; font-weight: bold; color: {ACCENT_COLOR}; }}
QLabel#dimLabel {{ color: {DIM_COLOR}; font-size: 12px; }}
QPushButton {{
    background-color: rgba(40, 70, 130, 120); color: {TEXT_COLOR};
    border: 1px solid rgba(120, 190, 255, 90); border-radius: 8px;
    padding: 6px 12px; font-size: 13px;
}}
QPushButton:hover {{ background-color: rgba(60, 110, 200, 160); border-color: rgba(143, 235, 255, 200); }}
QPushButton:pressed {{ background-color: rgba(30, 50, 100, 200); }}
QPushButton:checked {{ background-color: rgba(56, 232, 255, 70); border: 1px solid {CYAN}; color: {ACCENT_COLOR}; }}
QPushButton:disabled {{ color: #566080; border-color: rgba(90, 110, 150, 60); background-color: rgba(30, 40, 70, 80); }}
QPushButton#primaryButton {{ background-color: rgba(244, 114, 182, 120); border: 1px solid {PINK}; color: #FFE6F2; font-weight: bold; }}
QPushButton#primaryButton:hover {{ background-color: rgba(244, 114, 182, 180); }}
QPushButton#sectionHeader {{ text-align: left; font-size: 14px; font-weight: bold; color: #9FE8FF;
    background-color: rgba(30, 52, 96, 150); border: 1px solid rgba(90, 150, 220, 90); border-radius: 8px; padding: 8px 12px; }}
QLineEdit, QSpinBox, QComboBox {{
    background-color: rgba(15, 25, 50, 220); color: {TEXT_COLOR}; border: 1px solid rgba(90, 150, 220, 110);
    border-radius: 6px; padding: 4px 8px; font-size: 13px; selection-background-color: #2A6AB0;
}}
QComboBox QAbstractItemView {{ background-color: #0D1530; color: {TEXT_COLOR}; selection-background-color: #24457A; }}
QCheckBox {{ color: {TEXT_COLOR}; font-size: 13px; spacing: 6px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid #5C8FCF; background: rgba(15, 25, 50, 220); }}
QCheckBox::indicator:checked {{ background-color: #38C8FF; border-color: {ACCENT_COLOR}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: rgba(10, 18, 40, 120); width: 10px; border-radius: 5px; margin: 0; }}
QScrollBar::handle:vertical {{ background: rgba(90, 150, 220, 160); border-radius: 5px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: rgba(143, 235, 255, 210); }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QSlider::groove:horizontal {{ height: 4px; background: rgba(80, 110, 170, 110); border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; background: {CYAN}; }}
QSlider::sub-page:horizontal {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {CYAN}, stop:1 {PINK}); border-radius: 2px; }}
QToolTip {{ background-color: #0D1530; color: {TEXT_COLOR}; border: 1px solid {CYAN}; }}
"""

MENU_QSS = f"""
QMenu {{ background-color: #0D1530; color: {TEXT_COLOR}; border: 1px solid rgba(120, 190, 255, 120); padding: 4px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 4px; }}
QMenu::item:selected {{ background-color: rgba(56, 200, 255, 70); }}
QMenu::separator {{ height: 1px; background: rgba(120, 190, 255, 70); margin: 4px 8px; }}
"""


def color_button_qss(r: int, g: int, b: int, a: int, text_color: str) -> str:
    """颜色按钮：背景色即当前颜色（带不透明度），悬停加白边。"""
    return (
        f"QPushButton {{ background-color: rgba({r},{g},{b},{max(70, a)});"
        " border: 1px solid rgba(255,255,255,130);"
        f" color: {text_color}; font-weight: bold; border-radius: 8px; padding: 6px 10px; }}"
        "QPushButton:hover { border: 2px solid #FFFFFF; }"
    )


def swatch_qss(r: int, g: int, b: int) -> str:
    return (
        f"QPushButton {{ background-color: rgb({r},{g},{b});"
        " border: 1px solid rgba(255,255,255,50); border-radius: 3px; padding: 0; }"
        "QPushButton:hover { border: 2px solid #FFFFFF; }"
    )