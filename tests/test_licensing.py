"""离线一机一码授权测试：Ed25519 向量、机器码、签名/机器绑定/过期校验、导入窗口。"""

from __future__ import annotations

import base64
import datetime as dt
import json
from pathlib import Path

import pytest


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def test_key(monkeypatch):
    """测试用 Ed25519 密钥对：替换程序内嵌公钥，避免测试碰真实私钥。"""
    from heartwidget import ed25519, licensing

    seed = bytes(range(32))
    pub = ed25519.public_key_from_seed(seed)
    monkeypatch.setattr(licensing, "PUBLIC_KEY", pub)
    return seed, pub


def _make_license(seed: bytes, payload: dict, *, fmt: str = "heartwidget-license-v1") -> str:
    from heartwidget import ed25519, licensing

    sig = ed25519.sign(seed, licensing.canonical_payload(payload))
    return json.dumps({
        "format": fmt,
        "payload": payload,
        "signature": base64.b64encode(sig).decode("ascii"),
    }, ensure_ascii=False)


def _payload(code: str = "AAAA-BBBB-CCCC-DDDD", expires: str = "") -> dict:
    return {
        "v": 1,
        "license_id": "HW-TEST-001",
        "holder": "测试用户",
        "machine_code": code,
        "issued_at": "2026-12-20",
        "expires_at": expires,
        "note": "pytest",
    }


# ======================================================================
# Ed25519
# ======================================================================
def test_ed25519_rfc8032_vectors():
    from heartwidget import ed25519

    seed = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
    pub = ed25519.public_key_from_seed(seed)
    assert pub.hex() == "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
    sig = ed25519.sign(seed, b"")
    assert sig.hex() == ("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
                         "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
    assert ed25519.verify(pub, b"", sig) is True
    assert ed25519.verify(pub, b"x", sig) is False
    assert ed25519.verify(pub, b"", sig[:-1] + bytes([sig[-1] ^ 1])) is False

    seed2 = bytes.fromhex("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb")
    pub2 = ed25519.public_key_from_seed(seed2)
    sig2 = ed25519.sign(seed2, bytes.fromhex("72"))
    assert pub2.hex() == "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c"
    assert ed25519.verify(pub2, bytes.fromhex("72"), sig2) is True
    # 畸形输入不抛异常
    assert ed25519.verify(b"", b"", b"") is False
    assert ed25519.verify(b"\x00" * 32, b"a", b"\x00" * 64) is False


def test_public_key_constant_is_valid_32_bytes():
    from heartwidget import licensing

    assert len(licensing.PUBLIC_KEY) == 32


# ======================================================================
# 机器码
# ======================================================================
def test_machine_code_format_and_stability(monkeypatch):
    from heartwidget import licensing

    monkeypatch.setattr(licensing.sys, "platform", "win32")
    monkeypatch.setattr(licensing, "_windows_machine_guid", lambda: "11111111-2222-3333-4444-555555555555")
    monkeypatch.setattr(licensing, "_windows_volume_serial", lambda: "ABCD1234")
    licensing.machine_code.cache_clear()
    try:
        code1 = licensing.machine_code()
        assert len(code1) == 19 and code1.count("-") == 3
        assert licensing.normalize_machine_code(code1) == code1
        licensing.machine_code.cache_clear()
        assert licensing.machine_code() == code1
        monkeypatch.setattr(licensing, "_windows_machine_guid", lambda: "99999999-2222-3333-4444-555555555555")
        licensing.machine_code.cache_clear()
        assert licensing.machine_code() != code1
    finally:
        licensing.machine_code.cache_clear()
    assert licensing.normalize_machine_code("abc") == ""
    assert licensing.normalize_machine_code("aaaa1111bbbb2222") == "AAAA-1111-BBBB-2222"


# ======================================================================
# 授权校验
# ======================================================================
def test_verify_license_valid_and_bindings(test_key):
    from heartwidget import licensing

    seed, _pub = test_key
    code = "AAAA-BBBB-CCCC-DDDD"
    text = _make_license(seed, _payload(code))
    res = licensing.verify_license_text(text, code=code)
    assert res.valid is True
    assert res.holder == "测试用户" and res.license_id == "HW-TEST-001"

    # 机器码不一致
    wrong = licensing.verify_license_text(text, code="1111-2222-3333-4444")
    assert wrong.valid is False and "机器码" in wrong.reason

    # 篡改载荷（使用人改名）后签名失效
    doc = json.loads(text)
    doc["payload"]["holder"] = "篡改者"
    tampered = licensing.verify_license_text(json.dumps(doc, ensure_ascii=False), code=code)
    assert tampered.valid is False and "签名" in tampered.reason

    # 用别的私钥签发 → 签名无效
    other = licensing.verify_license_text(_make_license(bytes([7]) * 32, _payload(code)), code=code)
    assert other.valid is False and "签名" in other.reason

    # 过期与未过期
    future = (dt.date.today() + dt.timedelta(days=30)).isoformat()
    past = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    assert licensing.verify_license_text(_make_license(seed, _payload(code, future)), code=code).valid is True
    expired = licensing.verify_license_text(_make_license(seed, _payload(code, past)), code=code)
    assert expired.valid is False and "过期" in expired.reason
    # 中文日期错误
    assert licensing.verify_license_text(_make_license(seed, _payload(code, "2026/12/31")), code=code).valid is False

    # 格式错误 / 非 JSON
    assert licensing.verify_license_text("not json", code=code).valid is False
    assert licensing.verify_license_text(_make_license(seed, _payload(code), fmt="other"), code=code).valid is False
    doc_missing = json.loads(text)
    doc_missing["payload"].pop("holder")
    assert licensing.verify_license_text(json.dumps(doc_missing, ensure_ascii=False), code=code).valid is False


def test_check_license_search_and_install(tmp_path, test_key, monkeypatch):
    from heartwidget import licensing, paths

    seed, _pub = test_key
    code = "AAAA-BBBB-CCCC-DDDD"
    (tmp_path / "用户数据").mkdir()
    assert licensing.check_license(tmp_path, code=code).valid is False

    # 根目录放 license.key 也能识别
    root_lic = tmp_path / "license.key"
    root_lic.write_text(_make_license(seed, _payload(code)), encoding="utf-8")
    res = licensing.check_license(tmp_path, code=code)
    assert res.valid is True and Path(res.source) == root_lic

    # 导入：复制到 用户数据\license.key
    src = tmp_path / "from_friend.key"
    src.write_text(_make_license(seed, _payload(code)), encoding="utf-8")
    installed = licensing.install_license_file(src, tmp_path, code=code)
    assert installed.valid is True
    assert paths.license_file(tmp_path).is_file()
    assert licensing.check_license(tmp_path, code=code).valid is True

    # 导入无效授权：不覆盖已有的有效文件
    before = paths.license_file(tmp_path).read_text(encoding="utf-8")
    bad = tmp_path / "bad.key"
    bad.write_text(_make_license(seed, _payload("1111-2222-3333-4444")), encoding="utf-8")
    bad_res = licensing.install_license_file(bad, tmp_path, code=code)
    assert bad_res.valid is False
    assert paths.license_file(tmp_path).read_text(encoding="utf-8") == before
    # 未找到文件
    assert licensing.install_license_file(tmp_path / "nope.key", tmp_path, code=code).valid is False

    # 环境变量优先：支持指定授权文件位置
    env_lic = tmp_path / "env.key"
    env_lic.write_text(_make_license(seed, _payload(code)), encoding="utf-8")
    monkeypatch.setenv("HEARTWIDGET_LICENSE_FILE", str(env_lic))
    assert licensing.check_license(tmp_path, code=code).valid is True


# ======================================================================
# 授权窗口与启动门
# ======================================================================
def test_license_dialog_copy_and_import(qapp, tmp_path, test_key):
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QDialog
    from heartwidget import licensing
    from heartwidget.licensing import LicenseResult
    from heartwidget.ui.dialogs.license_dialog import LicenseDialog

    seed, _pub = test_key
    code = "AAAA-BBBB-CCCC-DDDD"
    (tmp_path / "用户数据").mkdir()
    initial = LicenseResult(False, "尚未导入授权文件", code, {}, "")
    dlg = LicenseDialog(tmp_path, initial)
    dlg.show()
    qapp.processEvents()
    assert dlg.windowTitle() == "PulseHUD · 授权验证"
    assert dlg._code_edit.text() == code
    assert "尚未导入" in dlg._status_label.text()

    dlg.copy_machine_code()
    assert QGuiApplication.clipboard().text() == code
    assert "已复制" in dlg._tip_label.text()

    # 错误授权（机器码不符）→ 留在窗口且不关闭
    bad_file = tmp_path / "bad.key"
    bad_file.write_text(_make_license(seed, _payload("9999-8888-7777-6666")), encoding="utf-8")
    assert dlg.install_from_path(bad_file) is False
    assert dlg.isVisible() and dlg.installed_result is None
    assert "机器码" in dlg._status_label.text()

    # 正确授权 → 导入到 用户数据\license.key 并 accept
    good_file = tmp_path / "good.key"
    good_file.write_text(_make_license(seed, _payload(code)), encoding="utf-8")
    assert dlg.install_from_path(good_file) is True
    assert dlg.result() == QDialog.DialogCode.Accepted
    assert dlg.installed_result is not None and dlg.installed_result.valid
    assert licensing.check_license(tmp_path, code=code).valid is True
    dlg.close()


def test_app_ensure_license_gate(qapp, tmp_path, monkeypatch):
    import heartwidget.application.bootstrap as bootstrap_mod
    from heartwidget import licensing
    from heartwidget.licensing import LicenseResult
    from heartwidget.ui.dialogs.license_dialog import LicenseDialog
    from PySide6.QtWidgets import QDialog

    invalid = LicenseResult(False, "尚未导入授权文件", "AAAA-BBBB-CCCC-DDDD")
    valid = LicenseResult(True, "授权有效", "AAAA-BBBB-CCCC-DDDD")
    monkeypatch.setattr(licensing, "check_license", lambda root: invalid)

    # 总开关关闭（当前默认）：无论有没有授权都直接放行，不弹授权窗口
    assert licensing.LICENSE_ENFORCEMENT_ENABLED is False
    monkeypatch.setattr(LicenseDialog, "exec", lambda self: QDialog.Rejected)
    assert bootstrap_mod._ensure_license(tmp_path) is True

    # 总开关打开：未授权时弹授权验证窗口，导入成功才放行
    monkeypatch.setattr(licensing, "LICENSE_ENFORCEMENT_ENABLED", True)
    monkeypatch.setattr(LicenseDialog, "exec", lambda self: QDialog.Rejected)
    assert bootstrap_mod._ensure_license(tmp_path) is False
    monkeypatch.setattr(LicenseDialog, "exec", lambda self: QDialog.Accepted)
    assert bootstrap_mod._ensure_license(tmp_path) is True
    monkeypatch.setattr(licensing, "check_license", lambda root: valid)
    assert bootstrap_mod._ensure_license(tmp_path) is True