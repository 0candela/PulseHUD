"""阶段 2：application 依赖方向守卫（只读 AST 扫描）。

约束：
  - 下层模块（除薄入口 heartwidget.app 外）不得直接或延迟导入 application；
  - application 内部只允许 bootstrap 向三个功能子模块单向依赖；
  - application 对 app.py 的唯一反向导入只能是 --self-check 对 _self_check 的延迟导入；
  - 薄入口 app.py 只在 main() 内延迟导入 application，保持模块导入无副作用。
"""

from __future__ import annotations

import ast
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG_ROOT = ROOT / "heartwidget"
APPLICATION = "heartwidget.application"


@dataclass(frozen=True)
class ImportEdge:
    src: str
    dst: str
    lineno: int
    lazy: bool
    imported: tuple[str, ...]


def _module_name(path: Path) -> str:
    rel = path.relative_to(PKG_ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return "heartwidget" + ("." + ".".join(parts) if parts else "")


def _module_index() -> dict[str, Path]:
    return {_module_name(path): path for path in sorted(PKG_ROOT.rglob("*.py"))}


def _resolve_from(current: str, is_pkg: bool, node: ast.ImportFrom) -> str:
    base = node.module or ""
    if node.level:
        pkg_parts = current.split(".") if is_pkg else current.split(".")[:-1]
        keep = pkg_parts[: len(pkg_parts) - (node.level - 1)]
        return ".".join(keep + ([base] if base else []))
    return base


def _is_lazy(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    parent = parents.get(node)
    while parent is not None:
        if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return True
        parent = parents.get(parent)
    return False


class _OwnScopeVisitor(ast.NodeVisitor):
    """只收集目标函数自身词法作用域内的导入与 If，不进入嵌套函数/类。"""

    def __init__(self) -> None:
        self.imports: list[ast.AST] = []
        self.ifs: list[ast.If] = []

    def visit_Import(self, node: ast.Import) -> None:
        self.imports.append(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self.imports.append(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        return

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        return

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        return

    def visit_If(self, node: ast.If) -> None:
        self.ifs.append(node)
        for stmt in node.body:
            self.visit(stmt)
        for stmt in node.orelse:
            self.visit(stmt)


def _scan_function_own_scope(node: ast.FunctionDef | ast.AsyncFunctionDef) -> _OwnScopeVisitor:
    visitor = _OwnScopeVisitor()
    for stmt in node.body:
        visitor.visit(stmt)
    return visitor


def _scan_statements_own_scope(statements: list[ast.stmt]) -> _OwnScopeVisitor:
    visitor = _OwnScopeVisitor()
    for stmt in statements:
        visitor.visit(stmt)
    return visitor


def _is_self_check_if(node: ast.If) -> bool:
    test = node.test
    return (
        isinstance(test, ast.Compare)
        and len(test.ops) == 1
        and isinstance(test.ops[0], ast.In)
        and isinstance(test.left, ast.Constant)
        and test.left.value == "--self-check"
        and len(test.comparators) == 1
        and isinstance(test.comparators[0], ast.Name)
        and test.comparators[0].id == "args"
    )


def _scan_imports() -> list[ImportEdge]:
    modules = _module_index()
    edges: list[ImportEdge] = []
    for current, path in modules.items():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        parents: dict[ast.AST, ast.AST] = {}
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                parents[child] = parent
        is_pkg = path.name == "__init__.py"
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                lazy = _is_lazy(node, parents)
                for alias in node.names:
                    if alias.name == "heartwidget" or alias.name.startswith("heartwidget."):
                        edges.append(ImportEdge(current, alias.name, node.lineno, lazy, (alias.name,)))
                continue
            if not isinstance(node, ast.ImportFrom):
                continue
            base = _resolve_from(current, is_pkg, node)
            if not (base == "heartwidget" or base.startswith("heartwidget.")):
                continue
            lazy = _is_lazy(node, parents)
            for alias in node.names:
                candidate = f"{base}.{alias.name}" if alias.name != "*" else base
                target = candidate if candidate in modules else base
                edges.append(ImportEdge(current, target, node.lineno, lazy, (alias.name,)))
    return sorted(edges, key=lambda e: (e.src, e.lineno, e.dst))


def _is_application(module: str) -> bool:
    return module == APPLICATION or module.startswith(APPLICATION + ".")


def test_no_lower_module_imports_application():
    modules = _module_index()
    assert len(modules) >= 100
    edges = _scan_imports()
    assert len(edges) >= 300

    violations = [
        (e.src, e.dst, e.lineno, e.lazy)
        for e in edges
        if _is_application(e.dst)
        and not _is_application(e.src)
        and e.src != "heartwidget.app"
    ]
    assert not violations, f"下层模块不得反向依赖 application：{violations}"


def test_application_internal_dependencies_only_bootstrap_to_submodules():
    modules = _module_index()
    app_modules = {m for m in modules if _is_application(m)}
    assert app_modules == {
        "heartwidget.application",
        "heartwidget.application.bootstrap",
        "heartwidget.application.ble_bridge",
        "heartwidget.application.notices",
        "heartwidget.application.window_coordinator",
    }

    internal_edges = {
        (e.src, e.dst)
        for e in _scan_imports()
        if e.src in app_modules and e.dst in app_modules
    }
    assert internal_edges == {
        ("heartwidget.application", "heartwidget.application.bootstrap"),
        ("heartwidget.application.bootstrap", "heartwidget.application.ble_bridge"),
        ("heartwidget.application.bootstrap", "heartwidget.application.notices"),
        ("heartwidget.application.bootstrap", "heartwidget.application.window_coordinator"),
    }

    # 依赖图必须是单向下行，不能出现子模块反向导入 bootstrap 或互相引用。
    def reachable(start: str) -> set[str]:
        adjacency: dict[str, set[str]] = {}
        for src, dst in internal_edges:
            adjacency.setdefault(src, set()).add(dst)
        seen: set[str] = set()
        stack = list(adjacency.get(start, ()))
        while stack:
            node = stack.pop()
            if node in seen:
                continue
            seen.add(node)
            stack.extend(adjacency.get(node, ()))
        return seen

    for module in app_modules:
        assert module not in reachable(module), f"application 内部依赖成环：{module}"


def test_application_back_imports_app_only_for_lazy_self_check():
    back_edges = [
        e for e in _scan_imports()
        if _is_application(e.src) and e.dst == "heartwidget.app"
    ]
    assert len(back_edges) == 1
    edge = back_edges[0]
    assert edge.src == "heartwidget.application.bootstrap"
    assert edge.lazy is True
    assert edge.imported == ("_self_check",)

    # 唯一反向导入必须位于 run() 自身作用域内 "--self-check" 分支的 body 中。
    path = _module_index()["heartwidget.application.bootstrap"]
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    run_fn = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "run"
    )
    run_scope = _scan_function_own_scope(run_fn)
    branch_imports: list[str] = []
    for node in run_scope.ifs:
        if not _is_self_check_if(node):
            continue
        body_scope = _scan_statements_own_scope(node.body)
        for child in body_scope.imports:
            if isinstance(child, ast.ImportFrom) and _resolve_from(
                "heartwidget.application.bootstrap", False, child
            ) == "heartwidget.app":
                branch_imports.extend(alias.name for alias in child.names)
    assert branch_imports == ["_self_check"]


def test_app_entry_imports_application_lazily_inside_main():
    edges = [
        e for e in _scan_imports()
        if e.src == "heartwidget.app" and _is_application(e.dst)
    ]
    assert len(edges) == 1
    edge = edges[0]
    assert edge.lazy is True
    assert edge.dst in {APPLICATION, f"{APPLICATION}.bootstrap"}

    path = _module_index()["heartwidget.app"]
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    top_level_app_imports = [
        node for node in tree.body
        if isinstance(node, (ast.Import, ast.ImportFrom))
        and (
            (isinstance(node, ast.Import) and any(a.name.startswith(APPLICATION) for a in node.names))
            or (isinstance(node, ast.ImportFrom) and _resolve_from("heartwidget.app", False, node).startswith(APPLICATION))
        )
    ]
    assert top_level_app_imports == []
    main_fn = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main"
    )
    main_scope = _scan_function_own_scope(main_fn)
    main_app_imports = [
        node for node in main_scope.imports
        if isinstance(node, ast.ImportFrom)
        and _resolve_from("heartwidget.app", False, node).startswith(APPLICATION)
    ]
    assert len(main_app_imports) == 1


_VALID_BOOTSTRAP_SOURCE = (
    "def run(args):\n"
    '    if "--self-check" in args:\n'
    "        from ..app import _self_check\n"
    "        return _self_check()\n"
    "    from .ble_bridge import BleBridge\n"
    "    from .notices import NoticeBus\n"
    "    from .window_coordinator import WindowCoordinator\n"
    "    return 0\n"
)

_VALID_APP_SOURCE = (
    "def main(argv=None):\n"
    "    from .application import run\n"
    "    return run(argv)\n"
)


def _write_python(path: Path, source: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")


def _write_valid_guard_tree(
    tmp_path: Path,
    *,
    bootstrap_source: str | None = None,
    app_source: str | None = None,
    dummy_modules: bool = False,
) -> Path:
    pkg = tmp_path / "heartwidget"
    _write_python(pkg / "__init__.py", "")
    _write_python(pkg / "app.py", app_source if app_source is not None else _VALID_APP_SOURCE)
    app_dir = pkg / "application"
    _write_python(app_dir / "__init__.py", "from .bootstrap import run\n")
    _write_python(
        app_dir / "bootstrap.py",
        bootstrap_source if bootstrap_source is not None else _VALID_BOOTSTRAP_SOURCE,
    )
    for name in ("ble_bridge", "notices", "window_coordinator"):
        _write_python(app_dir / f"{name}.py", "")
    if dummy_modules:
        dummy = pkg / "dummy"
        _write_python(dummy / "__init__.py", "")
        for i in range(100):
            _write_python(
                dummy / f"m_{i:03d}.py",
                f"from . import m_{(i + 1) % 100:03d}, m_{(i + 2) % 100:03d}, m_{(i + 3) % 100:03d}\n",
            )
    return pkg


def _bind_guard_root(monkeypatch, pkg: Path) -> None:
    monkeypatch.setattr(sys.modules[__name__], "PKG_ROOT", pkg)


def test_self_check_own_body_import_is_allowed(tmp_path, monkeypatch):
    pkg = _write_valid_guard_tree(tmp_path)
    _bind_guard_root(monkeypatch, pkg)
    test_application_back_imports_app_only_for_lazy_self_check()


def test_self_check_own_scope_control_flow_import_is_allowed(tmp_path, monkeypatch):
    bootstrap_source = (
        "def run(args):\n"
        '    if "--self-check" in args:\n'
        "        try:\n"
        "            for _ in ():\n"
        "                from ..app import _self_check\n"
        "                return _self_check()\n"
        "        except Exception:\n"
        "            pass\n"
        "    return 0\n"
    )
    pkg = _write_valid_guard_tree(tmp_path, bootstrap_source=bootstrap_source)
    _bind_guard_root(monkeypatch, pkg)
    test_application_back_imports_app_only_for_lazy_self_check()


@pytest.mark.parametrize(
    "bootstrap_source",
    [
        pytest.param(
            "def run(args):\n"
            '    if "--self-check" in args:\n'
            "        pass\n"
            "    else:\n"
            "        from ..app import _self_check\n"
            "    return 0\n",
            id="self_check_else_branch",
        ),
        pytest.param(
            "def run(args):\n"
            '    if "--self-check" in args:\n'
            "        def helper():\n"
            "            from ..app import _self_check\n"
            "    return 0\n",
            id="self_check_nested_sync_function",
        ),
        pytest.param(
            "def run(args):\n"
            '    if "--self-check" in args:\n'
            "        async def helper():\n"
            "            from ..app import _self_check\n"
            "    return 0\n",
            id="self_check_nested_async_function",
        ),
        pytest.param(
            "def run(args):\n"
            '    if "--self-check" in args:\n'
            "        class Helper:\n"
            "            def method(self):\n"
            "                from ..app import _self_check\n"
            "    return 0\n",
            id="self_check_nested_class_method",
        ),
    ],
)
def test_self_check_imports_outside_own_body_are_rejected(tmp_path, monkeypatch, bootstrap_source):
    pkg = _write_valid_guard_tree(tmp_path, bootstrap_source=bootstrap_source)
    _bind_guard_root(monkeypatch, pkg)
    with pytest.raises(AssertionError):
        test_application_back_imports_app_only_for_lazy_self_check()


def test_app_main_own_direct_import_is_allowed(tmp_path, monkeypatch):
    pkg = _write_valid_guard_tree(tmp_path)
    _bind_guard_root(monkeypatch, pkg)
    test_app_entry_imports_application_lazily_inside_main()


def test_app_main_own_scope_control_flow_import_is_allowed(tmp_path, monkeypatch):
    app_source = (
        "def main(argv=None):\n"
        "    if argv:\n"
        "        try:\n"
        "            for _ in ():\n"
        "                from .application import run\n"
        "                return run(argv)\n"
        "        except Exception:\n"
        "            pass\n"
        "    return 0\n"
    )
    pkg = _write_valid_guard_tree(tmp_path, app_source=app_source)
    _bind_guard_root(monkeypatch, pkg)
    test_app_entry_imports_application_lazily_inside_main()


@pytest.mark.parametrize(
    "app_source",
    [
        pytest.param(
            "def main(argv=None):\n"
            "    def helper():\n"
            "        from .application import run\n"
            "    return 0\n",
            id="app_main_nested_sync_function",
        ),
        pytest.param(
            "def main(argv=None):\n"
            "    async def helper():\n"
            "        from .application import run\n"
            "    return 0\n",
            id="app_main_nested_async_function",
        ),
        pytest.param(
            "def main(argv=None):\n"
            "    class Helper:\n"
            "        def method(self):\n"
            "            from .application import run\n"
            "    return 0\n",
            id="app_main_nested_class_method",
        ),
    ],
)
def test_app_main_imports_in_nested_scope_are_rejected(tmp_path, monkeypatch, app_source):
    pkg = _write_valid_guard_tree(tmp_path, app_source=app_source)
    _bind_guard_root(monkeypatch, pkg)
    with pytest.raises(AssertionError):
        test_app_entry_imports_application_lazily_inside_main()


@pytest.mark.parametrize(
    ("target_path", "source", "dummy_modules", "guard_test_name", "bootstrap_source"),
    [
        pytest.param(
            "dummy/m_000.py",
            "from . import m_001, m_002, m_003\n"
            "def trigger():\n"
            "    from ..application.notices import NoticeBus\n",
            True,
            "test_no_lower_module_imports_application",
            None,
            id="lower_sync_lazy_import",
        ),
        pytest.param(
            "dummy/m_000.py",
            "from . import m_001, m_002, m_003\n"
            "async def trigger():\n"
            "    from ..application import run\n",
            True,
            "test_no_lower_module_imports_application",
            None,
            id="lower_async_lazy_import",
        ),
        pytest.param(
            "application/notices.py",
            "from . import bootstrap\n",
            False,
            "test_application_internal_dependencies_only_bootstrap_to_submodules",
            None,
            id="internal_extra_edge",
        ),
        pytest.param(
            "application/window_coordinator.py",
            "def trigger():\n"
            "    from .. import app\n",
            False,
            "test_application_back_imports_app_only_for_lazy_self_check",
            "def run(args):\n"
            "    return 0\n",
            id="back_import_from_non_bootstrap",
        ),
        pytest.param(
            "app.py",
            "from .application import run\n"
            "def main(argv=None):\n"
            "    return run(argv)\n",
            False,
            "test_app_entry_imports_application_lazily_inside_main",
            None,
            id="app_top_level_import",
        ),
    ],
)
def test_original_illegal_dependency_cases_are_rejected(
    tmp_path,
    monkeypatch,
    target_path,
    source,
    dummy_modules,
    guard_test_name,
    bootstrap_source,
):
    pkg = _write_valid_guard_tree(
        tmp_path,
        bootstrap_source=bootstrap_source,
        dummy_modules=dummy_modules,
    )
    (pkg / target_path).write_text(source, encoding="utf-8")
    _bind_guard_root(monkeypatch, pkg)
    with pytest.raises(AssertionError):
        globals()[guard_test_name]()