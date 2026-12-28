"""打包脚本：用 PyInstaller 把 Python 版打成独立单文件可执行程序（自带 Python + 依赖）。

用法（在项目根目录下）：
    .venv\\Scripts\\python.exe tools\\build_exe.py

产物（程序\\ = 程序资源区，发更新包只替换这一个文件夹）：
    程序\\PulseHUD.exe     核心程序（PyInstaller 单文件）
    程序\\字体\\           程序自带字体（已存在，不随打包删除）
    PulseHUD.exe           根目录固定启动器（只负责拉起 程序\\ 里的核心程序，平时不重编）
临时文件：构建\\pyinstaller（可随时删除）

用户数据（绝不随打包/更新改动）：
    用户数据\\   background.ini / global_presets.json / position.ini / 音乐\\ / 报告\\ ...

打包后的核心程序位于 程序\\ 时，运行时会从 exe 所在目录向上查找「用户数据」目录（见 heartwidget/paths.py），
因此直接复用 用户数据 与 程序\\字体，不需要额外复制数据。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "PulseHUD"
PROGRAM_DIR = ROOT / "程序"
USER_DATA_DIR = ROOT / "用户数据"
LAUNCHER_SRC = ROOT / "tools" / "launcher.cs"
LAUNCHER_EXE = ROOT / f"{APP_NAME}.exe"
ICON_FILE = ROOT / "tools" / "app.ico"


def _find_csc() -> Path | None:
    """查找 .NET Framework 4 自带的 C# 编译器（只用于编译根目录固定启动器）。"""
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    candidates = [
        windir / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe",
        windir / "Microsoft.NET" / "Framework" / "v4.0.30319" / "csc.exe",
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def build_launcher(*, force: bool = False) -> Path:
    """编译根目录固定启动器；源文件没变且已是小启动器时直接跳过（日常更新不用换它）。"""
    if not LAUNCHER_SRC.is_file():
        raise SystemExit(f"打包失败：缺少启动器源码 {LAUNCHER_SRC}")
    if not ICON_FILE.is_file():
        raise SystemExit(
            f"打包失败：缺少应用图标 {ICON_FILE}；请先运行 tools\\make_app_icon.py 生成"
        )
    if not force and LAUNCHER_EXE.is_file():
        try:
            is_tiny_launcher = LAUNCHER_EXE.stat().st_size < 2_000_000
            newer_than_src = LAUNCHER_EXE.stat().st_mtime >= max(
                LAUNCHER_SRC.stat().st_mtime, ICON_FILE.stat().st_mtime
            )
            if is_tiny_launcher and newer_than_src:
                return LAUNCHER_EXE
        except OSError:
            pass
    csc = _find_csc()
    if csc is None:
        raise SystemExit("打包失败：找不到 csc.exe，无法编译根目录固定启动器（核心程序仍可单独运行）")
    tmp_exe = ROOT / f"__launcher_tmp_{os.getpid()}.exe"
    args = [
        str(csc), "/nologo", "/target:winexe", "/codepage:65001", "/optimize+",
        f"/out:{tmp_exe}", f"/win32icon:{ICON_FILE}", str(LAUNCHER_SRC),
        "/r:System.Windows.Forms.dll",
    ]
    try:
        subprocess.run(args, cwd=str(ROOT), check=True)
        if not tmp_exe.is_file():
            raise SystemExit("打包失败：未生成固定启动器")
        os.replace(tmp_exe, LAUNCHER_EXE)
    finally:
        if tmp_exe.exists():
            try:
                tmp_exe.unlink()
            except OSError:
                pass
    return LAUNCHER_EXE


def _license_switch_state() -> bool | None:
    """读取 licensing.py 里的授权总开关，打包时显式提示发布包是否带授权门。"""
    try:
        text = (ROOT / "heartwidget" / "licensing.py").read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("LICENSE_ENFORCEMENT_ENABLED"):
            return stripped.split("=", 1)[1].split("#", 1)[0].strip() == "True"
    return None


def build() -> Path:
    # 发布前强制检查授权总开关：关闭时明确告警（当前产品策略为解压即用，不阻断打包）
    lic_on = _license_switch_state()
    if lic_on is not True:
        print(
            "警告：licensing.LICENSE_ENFORCEMENT_ENABLED = False —— 本次发布包不启用授权拦截；"
            "如需启用请先在 heartwidget/licensing.py 打开总开关再打包。",
            file=sys.stderr,
        )
    # 作者更新区与用户数据区严格分离：本脚本只写 程序\（核心程序）、构建\（临时）、根目录启动器
    if PROGRAM_DIR == USER_DATA_DIR or USER_DATA_DIR in PROGRAM_DIR.parents:
        raise SystemExit("打包失败：程序目录不能与用户数据目录重叠")
    if not ICON_FILE.is_file():
        raise SystemExit(
            f"打包失败：缺少应用图标 {ICON_FILE}；请先运行 tools\\make_app_icon.py 生成"
        )
    PROGRAM_DIR.mkdir(parents=True, exist_ok=True)
    build_dir = ROOT / "构建"
    work_dir = build_dir / "pyinstaller"
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)
    # 清理旧版 onedir 发布目录（启动器不再放在子文件夹里）
    old_dist = ROOT / "发布"
    if old_dist.exists():
        shutil.rmtree(old_dist, ignore_errors=True)

    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--windowed", "--noupx", "--onefile",
        "--name", APP_NAME,
        "--icon", str(ICON_FILE),
        "--distpath", str(PROGRAM_DIR),
        "--workpath", str(work_dir),
        "--specpath", str(build_dir),
        "--paths", str(ROOT),
        # bleak 的 WinRT 后端依赖 winrt 系列扩展模块，需整体收集
        "--collect-all", "bleak",
        "--collect-all", "winrt",
        "--hidden-import", "bleak.backends.winrt.client",
        "--hidden-import", "bleak.backends.winrt.scanner",
        "--hidden-import", "bleak.backends.winrt.adapter",
        str(ROOT / "run.py"),
    ]
    print("PyInstaller 打包中：", " ".join(args[:6]), "...")
    subprocess.run(args, cwd=str(ROOT), check=True)
    exe = PROGRAM_DIR / f"{APP_NAME}.exe"
    if not exe.is_file():
        raise SystemExit(f"打包失败：未生成 {exe}")
    launcher = build_launcher()
    print(f"核心程序：{exe}")
    print(f"固定启动器：{launcher}")
    return exe


def main() -> int:
    exe = build()
    print(f"打包完成：{exe}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())