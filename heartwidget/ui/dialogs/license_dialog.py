"""离线授权验证窗口：展示本机机器码、导入作者签发的 license.key。

启动时主程序先调用 licensing.check_license()；未授权/授权无效/过期/机器码不符时
弹出本窗口。导入成功后授权保存到 用户数据\\license.key，主程序继续正常启动。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QVBoxLayout,
)

from ...licensing import LicenseResult, install_license_file

_QSS = """
QDialog { background: #07101f; }
QLabel#titleLabel { color: #8ff7ff; font-size: 19px; font-weight: 700; }
QLabel#subTitle { color: #7f97ba; font-size: 11px; }
QLabel#sectionLabel { color: #c7d8ee; font-size: 12px; font-weight: 600; }
QLabel#hintLabel { color: #93a8c8; font-size: 11px; }
QLabel#statusLabel { color: #ff8f8f; font-size: 12px; font-weight: 600; }
QLabel#tipLabel { color: #7f97ba; font-size: 10px; }
QLineEdit#machineCode {
    background: #0c1b33; color: #7df9ff; border: 1px solid #28608e;
    border-radius: 8px; padding: 11px 6px; font-size: 18px; font-weight: 700;
    letter-spacing: 1px;
}
QFrame#card { background: #0a162b; border: 1px solid #1d4167; border-radius: 10px; }
QPushButton#primaryBtn {
    background: #1a6ea8; color: #ffffff; border: 1px solid #6bd8ff;
    border-radius: 7px; padding: 9px 18px; font-size: 13px; font-weight: 700;
}
QPushButton#primaryBtn:hover { background: #2485c6; }
QPushButton#ghostBtn {
    background: #0d1d36; color: #b9d2ef; border: 1px solid #2a4d73;
    border-radius: 7px; padding: 9px 16px; font-size: 12px;
}
QPushButton#ghostBtn:hover { background: #153158; border-color: #5bc8f2; }
"""


class LicenseDialog(QDialog):
    """未授权时的拦截窗口；导入有效授权后 accept()。"""

    def __init__(self, root, result: LicenseResult, *, icon=None, parent=None) -> None:
        super().__init__(parent)
        self.root = Path(root)
        self.license_result = result
        self.installed_result: LicenseResult | None = None
        self.setWindowTitle("PulseHUD · 授权验证")
        if icon is not None:
            try:
                self.setWindowIcon(icon)
            except Exception:
                pass
        self.setFixedSize(580, 450)
        self.setStyleSheet(_QSS)
        self.setAcceptDrops(True)
        self._build_ui()

    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 20, 26, 20)
        lay.setSpacing(10)

        title = QLabel("PulseHUD · 离线授权验证")
        title.setObjectName("titleLabel")
        lay.addWidget(title)
        sub = QLabel("一机一码 · 仅限已授权设备使用 · 离线校验，不需要联网")
        sub.setObjectName("subTitle")
        lay.addWidget(sub)

        self._status_label = QLabel(f"当前状态：{self.license_result.reason}")
        self._status_label.setObjectName("statusLabel")
        self._status_label.setWordWrap(True)
        lay.addWidget(self._status_label)

        card = QFrame()
        card.setObjectName("card")
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(16, 12, 16, 14)
        card_lay.setSpacing(8)

        sec = QLabel("本机机器码（把这串代码发给作者获取专属 license.key）")
        sec.setObjectName("sectionLabel")
        card_lay.addWidget(sec)

        row = QHBoxLayout()
        row.setSpacing(8)
        self._code_edit = QLineEdit(self.license_result.machine_code)
        self._code_edit.setObjectName("machineCode")
        self._code_edit.setReadOnly(True)
        self._code_edit.setAlignment(Qt.AlignCenter)
        self._code_edit.setCursorPosition(0)
        row.addWidget(self._code_edit, 1)
        self._copy_button = QPushButton("复制机器码")
        self._copy_button.setObjectName("ghostBtn")
        self._copy_button.setCursor(Qt.PointingHandCursor)
        self._copy_button.clicked.connect(self.copy_machine_code)
        row.addWidget(self._copy_button)
        card_lay.addLayout(row)

        note = QLabel("授权文件只对这台电脑有效；转发给其他电脑会提示机器码不一致。")
        note.setObjectName("tipLabel")
        note.setWordWrap(True)
        card_lay.addWidget(note)
        lay.addWidget(card)

        hint = QLabel(
            "获取方式：把上方机器码发给作者 → 作者签发 license.key → "
            "点击下方「导入授权文件」（也可以直接把 license.key 拖进本窗口）。"
            "导入成功后程序会立即继续启动，下次打开无需再次操作。"
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        self._tip_label = QLabel("")
        self._tip_label.setObjectName("tipLabel")
        self._tip_label.setWordWrap(True)
        lay.addWidget(self._tip_label)
        lay.addStretch(1)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        self._import_button = QPushButton("导入授权文件")
        self._import_button.setObjectName("primaryBtn")
        self._import_button.setCursor(Qt.PointingHandCursor)
        self._import_button.clicked.connect(self._choose_license_file)
        btns.addWidget(self._import_button, 1)
        self._exit_button = QPushButton("退出")
        self._exit_button.setObjectName("ghostBtn")
        self._exit_button.setCursor(Qt.PointingHandCursor)
        self._exit_button.clicked.connect(self.reject)
        btns.addWidget(self._exit_button)
        lay.addLayout(btns)

    # ------------------------------------------------------------------
    def copy_machine_code(self) -> None:
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(self.license_result.machine_code)
        self._tip_label.setText("机器码已复制到剪贴板，直接发给作者即可。")

    def _choose_license_file(self) -> None:
        start_dir = str(Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self, "选择作者签发的 license.key", start_dir,
            "授权文件 (*.key *.lic *.txt);;所有文件 (*.*)",
        )
        if path:
            self.install_from_path(path)

    def install_from_path(self, path) -> bool:
        """校验并导入授权文件；成功则 accept()，失败留在窗口显示原因。"""
        res = install_license_file(path, self.root, code=self.license_result.machine_code)
        if res.valid:
            self.installed_result = res
            self._status_label.setStyleSheet("color: #66f2c2;")
            self._status_label.setText("授权导入成功，正在进入程序…")
            self._tip_label.setText(f"授权编号：{res.license_id} · 使用人：{res.holder} · "
                                    f"到期：{res.expires_at or '长期'}")
            self.accept()
            return True
        self._status_label.setStyleSheet("color: #ff8f8f;")
        self._status_label.setText(f"导入失败：{res.reason}")
        self._tip_label.setText("请确认发来的 license.key 对应的机器码与本机一致，且未过期。")
        return False

    # 拖入授权文件直接校验
    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        urls = event.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            if path:
                self.install_from_path(path)
            event.acceptProposedAction()
        else:
            super().dropEvent(event)