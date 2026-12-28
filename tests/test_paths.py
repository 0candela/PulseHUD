from heartwidget import paths


def test_find_app_root_walks_up_to_own_data_dir(tmp_path):
    """Python 版自带 用户数据，根目录应是 测试环境 本身而不是外层目录。"""
    outer = tmp_path / "心率监测显示"
    pyver = outer / "测试环境"
    (pyver / "用户数据").mkdir(parents=True)
    (outer / "C#版").mkdir(parents=True)
    pkg = pyver / "heartwidget"
    pkg.mkdir(parents=True)
    fake_paths_py = pkg / "paths.py"
    fake_paths_py.write_text("", encoding="utf-8")

    assert paths.find_app_root(fake_paths_py) == pyver.resolve()
    assert paths.find_app_root(pkg) == pyver.resolve()


def test_frozen_exe_resolves_from_executable_dir(tmp_path, monkeypatch):
    """PyInstaller 打包后从 exe 所在目录向上找 用户数据。"""
    pyver = tmp_path / "测试环境"
    dist = pyver / "发布" / "PulseHUD"
    (pyver / "用户数据").mkdir(parents=True)
    dist.mkdir(parents=True)
    exe = dist / "PulseHUD.exe"
    exe.write_bytes(b"")
    monkeypatch.delenv(paths.ENV_ROOT, raising=False)
    monkeypatch.setattr(paths.sys, "frozen", True, raising=False)
    monkeypatch.setattr(paths.sys, "executable", str(exe))
    assert paths.find_app_root() == pyver.resolve()


def test_frozen_exe_in_program_folder_resolves_root_and_fonts(tmp_path, monkeypatch):
    """现行目录规范：核心 exe 在 程序\\，向上找到 测试环境 根目录；字体仍在 程序\\字体。"""
    pyver = tmp_path / "测试环境"
    program = pyver / "程序"
    (program / "字体").mkdir(parents=True)
    (pyver / "用户数据").mkdir(parents=True)
    (program / "字体" / "ChakraPetch-Bold.ttf").write_bytes(b"")
    exe = program / "PulseHUD.exe"
    exe.write_bytes(b"")
    monkeypatch.delenv(paths.ENV_ROOT, raising=False)
    monkeypatch.setattr(paths.sys, "frozen", True, raising=False)
    monkeypatch.setattr(paths.sys, "executable", str(exe))
    assert paths.find_app_root() == pyver.resolve()
    assert paths.fonts_dir() == (program / "字体").resolve()
    assert paths.data_dir() == (pyver / "用户数据").resolve()


def test_real_project_layout_puts_global_presets_in_user_data(tmp_path, monkeypatch):
    """整体预设是 用户数据 下的独立文件，不随 程序\\ 更新变化。"""
    monkeypatch.delenv(paths.ENV_ROOT, raising=False)
    root = paths.find_app_root()
    assert paths.global_presets_file() == root.resolve() / "用户数据" / "global_presets.json"
    assert (root / "程序").is_dir() and (root / "用户数据").is_dir()


def test_env_var_overrides_root(tmp_path, monkeypatch):
    target = tmp_path / "custom_root"
    target.mkdir()
    monkeypatch.setenv(paths.ENV_ROOT, str(target))
    assert paths.find_app_root() == target.resolve()
    assert paths.position_file() == target.resolve() / "用户数据" / "position.ini"


def test_real_project_layout_is_detected():
    root = paths.find_app_root()
    assert (root / "用户数据").is_dir()
    assert paths.position_file().name == "position.ini"
    assert paths.background_file().name == "background.ini"
    assert paths.fonts_dir().name == "字体"