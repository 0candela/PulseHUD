"""阶段 0C：AST 架构依赖守卫。

只读扫描 heartwidget/ 全部 .py 的 import（含函数内延迟导入），不执行被扫描模块。
区分：
  - 目标架构禁止项：新增即失败；
  - 阶段 0A/0B 已确认的现状基线：登记在 KNOWN_BASELINE，由后续阶段按计划消除。
"""

from __future__ import annotations

import ast
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG_ROOT = ROOT / "heartwidget"

# 0B §7.4：features 仅允许 runtime（阶段 3 后改为 monitor.writer / monitor.derived）读 data.health_store
FEATURES_DATA_ALLOWED = {
    "heartwidget.features.runtime",
    "heartwidget.features.monitor.writer",
    "heartwidget.features.monitor.derived",
}

# 阶段 0A/0B 已确认的现有反向依赖基线（仅登记这些；新增同类问题会直接失败）
KNOWN_BASELINE: dict[str, dict[tuple[str, str], str]] = {
    "ui_to_audio": {
        ("heartwidget.ui.main_window", "heartwidget.audio.zone_music"): (
            "已知现状：main_window:21 区间音乐，阶段 5B 迁 music_service"
        ),
        ("heartwidget.ui.dialogs.settings_dialog", "heartwidget.audio.zone_music"): (
            "已知现状：settings_dialog:22 音乐导入/试听，阶段 5B 消除"
        ),
        ("heartwidget.ui.dialogs.counter_attack_dialog", "heartwidget.audio.mci"): (
            "已知现状：counter_attack_dialog:18 MciPlayer，阶段 5B 消除"
        ),
    },
}


@dataclass(frozen=True)
class ImportEdge:
    src: str
    dst: str
    lineno: int
    lazy: bool


def _module_name(path: Path) -> str:
    rel = path.relative_to(PKG_ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return "heartwidget" + ("." + ".".join(parts) if parts else "")


def _module_index() -> dict[str, Path]:
    index: dict[str, Path] = {}
    for path in sorted(PKG_ROOT.rglob("*.py")):
        index[_module_name(path)] = path
    return index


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


def scan_imports() -> list[ImportEdge]:
    """返回所有指向 heartwidget.* 的 import 边（含函数内延迟导入）。"""
    modules = _module_index()
    edges: set[ImportEdge] = set()
    for current, path in modules.items():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        parents: dict[ast.AST, ast.AST] = {}
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                parents[child] = parent
        is_pkg = path.name == "__init__.py"
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            lazy = _is_lazy(node, parents)
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("heartwidget"):
                        edges.add(ImportEdge(current, alias.name, node.lineno, lazy))
                continue
            base = _resolve_from(current, is_pkg, node)
            if not base.startswith("heartwidget"):
                continue
            for alias in node.names:
                candidate = f"{base}.{alias.name}" if alias.name != "*" else base
                target = candidate if candidate in modules else base
                edges.add(ImportEdge(current, target, node.lineno, lazy))
    return sorted(edges, key=lambda e: (e.src, e.lineno, e.dst))


def _pkg(module: str) -> str:
    parts = module.split(".")
    return parts[1] if len(parts) > 1 else ""


def classify_pair(src: str, dst: str) -> list[str]:
    """返回单条边触发的禁止项类别（不看基线）。"""
    categories: list[str] = []
    sp, tp = _pkg(src), _pkg(dst)

    # 1) 任何下层不得依赖 application（application 自身与顶层 app.py 除外）
    if tp == "application" and sp not in ("application",) and src != "heartwidget.app":
        categories.append("non_application_to_application")

    # 2) features 边界
    if sp == "features":
        if tp == "ui":
            categories.append("features_to_ui")
        if tp == "audio":
            categories.append("features_to_audio")
        if tp == "config":
            categories.append("features_to_config")
        if tp == "application":
            categories.append("features_to_application")
        if tp == "licensing":
            categories.append("features_to_licensing")
        if tp == "data":
            allowed = dst == "heartwidget.data.health_store" and src in FEATURES_DATA_ALLOWED
            if not allowed:
                categories.append("features_to_data_unapproved")

    # 3) storage 不得依赖任何其他 heartwidget 包（仅允许包内相对导入）
    if sp == "storage" and tp != "storage":
        categories.append("storage_to_heartwidget")

    # 4) compute 不得依赖任何其他 heartwidget 包（含 features/ui/application/paths/config/data）
    if sp == "compute" and (dst == "heartwidget" or tp not in ("compute", "")):
        categories.append("compute_to_other_heartwidget")

    # 5) config / data / audio 的目标边界（0B §7.3）
    if sp == "config" and tp in (
        "application", "ui", "features", "audio", "data", "compute", "licensing",
    ):
        categories.append("config_to_forbidden")
    if sp == "data" and tp in (
        "application", "ui", "features", "audio", "config", "compute", "licensing",
    ):
        categories.append("data_to_forbidden")
    if sp == "audio":
        if tp in ("application", "ui", "features", "data", "storage", "licensing"):
            categories.append("audio_to_forbidden")
        if tp == "compute" and dst != "heartwidget.compute.zones":
            categories.append("audio_to_compute_non_zones")

    # 6) ui 边界（现状 ui→audio 与 ui→features（只读模型）保留，由基线与阶段计划处理）
    if sp == "ui":
        if tp in ("application", "data", "storage"):
            categories.append("ui_to_forbidden")
        if tp == "audio":
            categories.append("ui_to_audio")
        if tp == "compute" and dst != "heartwidget.compute.zones":
            categories.append("ui_to_compute_non_zones")
        if dst.startswith("heartwidget.features.monitor"):
            categories.append("ui_to_features_monitor")

    # 7) paths 保持叶子
    if src == "heartwidget.paths" and dst.startswith("heartwidget."):
        categories.append("paths_to_other_heartwidget")
    return categories


def collect_violations(edges: list[ImportEdge]) -> dict[str, set[tuple[str, str]]]:
    found: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for edge in edges:
        for category in classify_pair(edge.src, edge.dst):
            found[category].add((edge.src, edge.dst))
    return dict(found)


# ---------------------------------------------------------------------------
# 测试
# ---------------------------------------------------------------------------
def test_guard_scans_all_sources_including_lazy_imports():
    edges = scan_imports()
    assert len(_module_index()) >= 100
    assert len(edges) >= 300
    # 阶段 1 C2 已完成：features -> ui 的静态导入与函数内延迟导入都必须不存在
    features_ui = [
        e for e in edges
        if e.src.startswith("heartwidget.features")
        and e.dst.startswith("heartwidget.ui")
    ]
    assert not features_ui, (
        f"AST 守卫发现禁止的 features -> ui 依赖："
        f"{[(e.src, e.dst, e.lazy) for e in features_ui]}"
    )


def test_no_new_forbidden_architecture_dependencies():
    edges = scan_imports()
    found = collect_violations(edges)
    unexpected: dict[str, list[tuple[str, str]]] = {}
    for category, pairs in found.items():
        baseline = set(KNOWN_BASELINE.get(category, {}))
        extra = sorted(pairs - baseline)
        if extra:
            unexpected[category] = extra
    assert not unexpected, f"发现基线之外的新增禁止依赖：{unexpected}"


def test_known_baseline_is_explicit_and_only_covers_stage0a_0b_issues():
    assert set(KNOWN_BASELINE) == {"ui_to_audio"}
    edges = scan_imports()
    found = collect_violations(edges)
    for category, entries in KNOWN_BASELINE.items():
        assert entries, category
        for pair, reason in entries.items():
            assert isinstance(reason, str) and reason.strip(), pair
            assert category in classify_pair(*pair), (category, pair)
            # 基线只允许覆盖确实存在的历史边；若阶段 1/5 已消除，会自然从 found 消失
            if pair in found.get(category, set()):
                continue
    # 当前 actual found 里不能出现未登记类别（防止把新类别静默忽略）
    assert set(found) <= set(KNOWN_BASELINE), f"未登记类别：{set(found) - set(KNOWN_BASELINE)}"


def test_known_legitimate_dependencies_remain_allowed():
    """阶段 0A/0B 已确认的合理依赖不得被守卫误伤。"""
    allowed_pairs = [
        ("heartwidget.audio.zone_music", "heartwidget.config.settings"),
        ("heartwidget.audio.zone_music", "heartwidget.compute.zones"),
        ("heartwidget.audio.zone_music", "heartwidget.paths"),
        ("heartwidget.features.runtime", "heartwidget.compute.zones"),
        ("heartwidget.features.runtime", "heartwidget.data.health_store"),
        ("heartwidget.features.monitor.writer", "heartwidget.data.health_store"),
        ("heartwidget.features.monitor.derived", "heartwidget.data.health_store"),
        ("heartwidget.features.monitor.runtime", "heartwidget.compute"),
        ("heartwidget.ui.main_window", "heartwidget.config.settings"),
        ("heartwidget.ui.main_window", "heartwidget.compute.zones"),
        ("heartwidget.ui.world_tree", "heartwidget.features.catalog"),
        ("heartwidget.ui.spark_window", "heartwidget.features.runtime"),
        ("heartwidget.config.settings", "heartwidget.paths"),
        ("heartwidget.data.health_store", "heartwidget.paths"),
        ("heartwidget.application.bootstrap", "heartwidget.ui.main_window"),
        ("heartwidget.application.bootstrap", "heartwidget.features.monitor.runtime"),
    ]
    for src, dst in allowed_pairs:
        assert classify_pair(src, dst) == [], f"合理依赖被误判为禁止：{src} -> {dst}"


def test_forbidden_rule_examples_are_all_detected():
    cases = {
        ("heartwidget.features.runtime", "heartwidget.audio.mci"): "features_to_audio",
        ("heartwidget.features.runtime", "heartwidget.ui.main_window"): "features_to_ui",
        ("heartwidget.features.store", "heartwidget.config.settings"): "features_to_config",
        ("heartwidget.compute.worker", "heartwidget.features.runtime"): "compute_to_other_heartwidget",
        ("heartwidget.compute.hrv", "heartwidget.ui.dialogs.base"): "compute_to_other_heartwidget",
        ("heartwidget.compute.hrv", "heartwidget.application.bootstrap"): "compute_to_other_heartwidget",
        ("heartwidget.compute.hrv", "heartwidget.paths"): "compute_to_other_heartwidget",
        ("heartwidget.storage.json_io", "heartwidget.paths"): "storage_to_heartwidget",
        ("heartwidget.storage.ini_io", "heartwidget.config.settings"): "storage_to_heartwidget",
        ("heartwidget.config.settings", "heartwidget.ui.dialogs.base"): "config_to_forbidden",
        ("heartwidget.data.health_store", "heartwidget.features.runtime"): "data_to_forbidden",
        ("heartwidget.audio.mci", "heartwidget.ui.main_window"): "audio_to_forbidden",
        ("heartwidget.audio.zone_music", "heartwidget.compute.hrv"): "audio_to_compute_non_zones",
        ("heartwidget.ui.dialogs.settings_dialog", "heartwidget.application.settings_service"): "non_application_to_application",
        ("heartwidget.ui.dialogs.settings_dialog", "heartwidget.data.health_store"): "ui_to_forbidden",
        ("heartwidget.ui.dialogs.settings_dialog", "heartwidget.storage.json_io"): "ui_to_forbidden",
        ("heartwidget.ui.dialogs.settings_dialog", "heartwidget.features.monitor.runtime"): "ui_to_features_monitor",
        ("heartwidget.ui.dialogs.settings_dialog", "heartwidget.compute.hrv"): "ui_to_compute_non_zones",
        ("heartwidget.features.store", "heartwidget.data.other_store"): "features_to_data_unapproved",
        ("heartwidget.paths", "heartwidget.ui.world_tree"): "paths_to_other_heartwidget",
    }
    for pair, expected in cases.items():
        found = classify_pair(*pair)
        assert expected in found, f"{pair} 应命中 {expected}，实际 {found}"