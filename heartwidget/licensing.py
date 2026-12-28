"""离线一机一码授权校验（方案 A）。

程序只内置 Ed25519 公钥，不包含任何私钥或签名生成逻辑：
  · 机器码由本机 Windows MachineGuid + 系统盘卷序列号哈希得到；
  · 授权文件由作者使用离线保管的私钥签发；
  · 程序启动时校验签名、机器码与到期日，任一不符则进入授权验证窗口；
  · 授权文件可放 用户数据\\license.key，或放在程序根目录 / 程序目录由界面导入。

当前状态：LICENSE_ENFORCEMENT_ENABLED = False（暂停启用授权拦截，解压即用）；
改回 True 即可重新启用一机一码授权。
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from . import ed25519, paths

LICENSE_FORMAT = "heartwidget-license-v1"

# ----------------------------------------------------------------------
# 授权总开关（唯一开关，其余授权代码保持不动）
#   False = 暂不启用授权：启动时直接放行，不需要 license.key，解压即可用；
#   True  = 启用离线一机一码授权：启动时校验 license.key，未授权弹授权验证窗口。
# 以后要启用时把这里改成 True 并重新打包（tools\build_exe.py）即可。
# ----------------------------------------------------------------------
LICENSE_ENFORCEMENT_ENABLED = False

# 内置 Ed25519 公钥（32 字节 Base64），用于离线验证 license.key。
# 对应的私钥与签发工具不随程序、源码或测试文件分发。
PUBLIC_KEY_B64 = "VrFwqpnXexNxGWxj1DckSpIgxUPLcQPVbIAgk9a7WxU="
PUBLIC_KEY = base64.b64decode(PUBLIC_KEY_B64)
if len(PUBLIC_KEY) != 32:
    raise RuntimeError("内嵌授权公钥长度错误")


@dataclass(frozen=True)
class LicenseResult:
    valid: bool
    reason: str
    machine_code: str
    payload: dict = field(default_factory=dict)
    source: str = ""

    @property
    def holder(self) -> str:
        return str(self.payload.get("holder", "")) if self.payload else ""

    @property
    def license_id(self) -> str:
        return str(self.payload.get("license_id", "")) if self.payload else ""

    @property
    def expires_at(self) -> str:
        return str(self.payload.get("expires_at", "")) if self.payload else ""


# ----------------------------------------------------------------------
# 机器码
# ----------------------------------------------------------------------
def _windows_machine_guid() -> str:
    if sys.platform != "win32":
        return ""
    try:
        import winreg
        access = winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0)
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Cryptography", 0, access) as key:
            value, _ = winreg.QueryValueEx(key, "MachineGuid")
            return str(value or "").strip()
    except Exception:
        return ""


def _windows_volume_serial() -> str:
    if sys.platform != "win32":
        return ""
    try:
        import ctypes
        drive = (os.environ.get("SystemDrive") or "C:").strip().rstrip("\\/")
        root = (drive or "C:") + "\\"
        serial = ctypes.c_uint32(0)
        ok = ctypes.windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(root), None, 0, ctypes.byref(serial), None, None, None, 0,
        )
        if ok:
            return f"{int(serial.value) & 0xFFFFFFFF:08X}"
    except Exception:
        pass
    return ""


def _fallback_fingerprint() -> str:
    import platform
    import uuid
    return f"{platform.node()}|{uuid.getnode():012X}"


def _raw_machine_fingerprint() -> str:
    if sys.platform == "win32":
        guid = _windows_machine_guid()
        serial = _windows_volume_serial()
        if guid:
            parts = [guid.lower()]
            if serial:
                parts.append(serial.upper())
            return "HWLIC1|" + "|".join(parts)
    return "HWLIC1-FALLBACK|" + _fallback_fingerprint()


@lru_cache(maxsize=1)
def machine_code() -> str:
    """本机机器码，格式 XXXX-XXXX-XXXX-XXXX（16 位十六进制）。"""
    digest = hashlib.sha256(_raw_machine_fingerprint().encode("utf-8")).hexdigest().upper()
    compact = digest[:16]
    return "-".join(compact[i:i + 4] for i in range(0, 16, 4))


def normalize_machine_code(text: str) -> str:
    compact = "".join(ch for ch in str(text or "").upper() if ch in "0123456789ABCDEF")
    if len(compact) != 16:
        return ""
    return "-".join(compact[i:i + 4] for i in range(0, 16, 4))


def canonical_payload(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


# ----------------------------------------------------------------------
# 授权校验
# ----------------------------------------------------------------------
def _invalid(reason: str, code: str, payload: dict | None = None, source: str = "") -> LicenseResult:
    return LicenseResult(False, reason, code, dict(payload or {}), source)


def verify_license_text(text: str, *, code: str | None = None) -> LicenseResult:
    """校验一份 license.key 文本（离线：签名 + 机器码 + 有效期）。"""
    local_code = normalize_machine_code(code) if code else machine_code()
    try:
        doc = json.loads(text)
    except Exception:
        return _invalid("授权文件不是有效的 JSON 格式", local_code)
    if not isinstance(doc, dict) or str(doc.get("format", "")) != LICENSE_FORMAT:
        return _invalid("授权文件格式不正确", local_code)
    payload = doc.get("payload")
    signature_b64 = doc.get("signature")
    if not isinstance(payload, dict) or not isinstance(signature_b64, str):
        return _invalid("授权文件缺少必要字段", local_code)
    try:
        signature = base64.b64decode(signature_b64, validate=True)
    except Exception:
        return _invalid("授权文件签名格式损坏", local_code, payload)
    if not ed25519.verify(PUBLIC_KEY, canonical_payload(payload), signature):
        return _invalid("授权文件签名无效（不是作者签发的授权）", local_code, payload)
    if payload.get("v") != 1:
        return _invalid("授权版本不受支持", local_code, payload)
    required = ("license_id", "holder", "machine_code", "issued_at")
    if any(not str(payload.get(k, "")).strip() for k in required):
        return _invalid("授权内容不完整", local_code, payload)
    bound = normalize_machine_code(str(payload.get("machine_code", "")))
    if not bound:
        return _invalid("授权绑定的机器码无效", local_code, payload)
    if bound != local_code:
        return _invalid("授权绑定的机器码与本机不一致", local_code, payload)
    expires = str(payload.get("expires_at", "") or "").strip()
    if expires:
        try:
            exp_date = dt.date.fromisoformat(expires)
        except ValueError:
            return _invalid("授权到期日期格式错误", local_code, payload)
        if dt.date.today() > exp_date:
            return _invalid(f"授权已过期（到期日 {expires}）", local_code, payload)
    return LicenseResult(True, "授权有效", local_code, dict(payload))


def license_candidate_paths(root: Path | str | None = None) -> list[Path]:
    root_p = Path(root) if root is not None else paths.find_app_root()
    out: list[Path] = []
    env_file = os.environ.get("HEARTWIDGET_LICENSE_FILE")
    if env_file:
        out.append(Path(env_file))
    out.extend([
        paths.license_file(root_p),
        root_p / "license.key",
        root_p / "程序" / "license.key",
    ])
    if getattr(sys, "frozen", False):
        out.append(Path(sys.executable).resolve().parent / "license.key")
    seen: set[str] = set()
    unique: list[Path] = []
    for p in out:
        key = str(p).lower()
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def check_license(root: Path | str | None = None, *, code: str | None = None) -> LicenseResult:
    """查找并校验本机授权；优先返回任意一份有效授权。"""
    local_code = normalize_machine_code(code) if code else machine_code()
    first_invalid: LicenseResult | None = None
    for path in license_candidate_paths(root):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8-sig")
        except Exception:
            res = _invalid("授权文件无法读取", local_code, source=str(path))
        else:
            res = verify_license_text(text, code=local_code)
            res = LicenseResult(res.valid, res.reason, res.machine_code, res.payload, str(path))
        if res.valid:
            return res
        if first_invalid is None:
            first_invalid = res
    if first_invalid is not None:
        return first_invalid
    return _invalid("尚未导入授权文件", local_code)


def install_license_file(src_path: Path | str, root: Path | str | None = None, *,
                         code: str | None = None) -> LicenseResult:
    """校验后把授权文件保存到 用户数据\\license.key；无效时不覆盖旧文件。"""
    local_code = normalize_machine_code(code) if code else machine_code()
    src = Path(src_path)
    try:
        text = src.read_text(encoding="utf-8-sig")
    except Exception:
        return _invalid("无法读取所选授权文件", local_code, source=str(src))
    res = verify_license_text(text, code=local_code)
    if not res.valid:
        return LicenseResult(False, res.reason, res.machine_code, res.payload, str(src))
    root_p = Path(root) if root is not None else paths.find_app_root()
    target = paths.license_file(root_p)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".key.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, target)
    return LicenseResult(True, "授权导入成功", res.machine_code, res.payload, str(target))


__all__ = [
    "LICENSE_ENFORCEMENT_ENABLED", "LicenseResult", "PUBLIC_KEY_B64", "canonical_payload",
    "check_license", "install_license_file", "license_candidate_paths", "machine_code",
    "normalize_machine_code", "verify_license_text",
]


if __name__ == "__main__":
    r = check_license()
    print(f"机器码：{r.machine_code}")
    print(f"授权状态：{'有效' if r.valid else '无效'} · {r.reason}")
    if r.payload:
        print(f"使用人：{r.holder} · 授权编号：{r.license_id} · 到期：{r.expires_at or '长期'}")
    print(f"来源：{r.source or '无'}")