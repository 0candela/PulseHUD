"""监测功能的启用开关与参数持久化（用户数据/monitor_features.json）。"""

from __future__ import annotations

import json
import shutil
import threading
from pathlib import Path

from .catalog import FEATURES, FEATURES_BY_ID, FEATURE_BUNDLES, FeatureSpec, ParamSpec

# 整合模块的内部子功能（如 8~11 属于 7、13~16 与 18~22 属于 12「任务模式」）：
# 未单独保存开关时跟随所属整合入口的启用状态，避免入口已手动开启但子功能仍默认关闭。
_PARENT_BY_MEMBER: dict[int, int] = {
    member: parent
    for parent, members in FEATURE_BUNDLES.items()
    for member in members
    if member != parent
}
# 29~31（每日看板 / 长期趋势 / 时段分布）已并入 7「实时 HRV 计算」展示窗的左侧页面，
# 不再是独立卡片，开关跟随展示窗入口。
_PARENT_BY_MEMBER.update({29: 7, 30: 7, 31: 7})

# 目录参数索引（fid, key）-> ParamSpec：目录在导入后只读，预先建表可避免
# 每次 param() 读取都线性遍历参数列表，同时让默认值/归一化逻辑保持一致。
_PARAM_SPECS: dict[tuple[int, str], ParamSpec] = {
    (int(feature.fid), param.key): param
    for feature in FEATURES
    for param in feature.params
}

_UNSET = object()


class FeatureStore:
    """每项功能独立 enabled + params；未保存过设置的功能默认关闭，文件损坏时安全回退为关闭。

    整合入口（7 实时 HRV / 12 任务模式）的内部子功能若未单独保存开关，
    默认跟随所属入口的启停状态；单独保存过则以自身设置为准。

    同一份配置会被 UI 线程（设置窗保存）与采集/计算线程（runtime 读取开关
    与参数）同时访问，因此所有公共读写入口都用可重入锁保护，写盘也串行执行。

    ``version`` 每次内存状态变化都会自增，供 runtime 的快照缓存判断是否需要重算。
    """

    def __init__(self, path: str | Path | None) -> None:
        self.path = Path(path) if path is not None else None
        self._lock = threading.RLock()
        self._data: dict[str, dict] = {}
        self._version = 0
        self.load()

    @property
    def version(self) -> int:
        return self._version

    # ------------------------------------------------------------------
    def load(self) -> None:
        with self._lock:
            self._data = {}
            if self.path is None:
                return
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError):
                self._backup_corrupt_file()
                return
            feats = raw.get("features") if isinstance(raw, dict) else None
            if isinstance(feats, dict):
                for k, v in feats.items():
                    if not isinstance(v, dict):
                        continue
                    entry: dict = {}
                    # 只保留实际保存过的字段：没有 enabled 键的条目仍可继承整合入口开关，
                    # 不会被坏配置/半截配置强行改成关闭。
                    if "enabled" in v:
                        entry["enabled"] = bool(v.get("enabled"))
                    params = v.get("params")
                    if isinstance(params, dict):
                        entry["params"] = dict(params)
                    if entry:
                        self._data[str(k)] = entry
            else:
                self._backup_corrupt_file()
            self._version += 1

    def _backup_corrupt_file(self) -> None:
        """结构/JSON 损坏时保留原始文件副本，方便排查，不静默丢掉用户数据。"""
        if self.path is None:
            return
        try:
            if not self.path.is_file():
                return
            bak = self.path.with_suffix(self.path.suffix + ".corrupt")
            if not bak.exists():
                shutil.copyfile(self.path, bak)
        except OSError:
            pass

    def save(self) -> None:
        with self._lock:
            if self.path is None:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {"features": self._data}
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.path)

    # ------------------------------------------------------------------
    def _entry(self, fid: int) -> dict:
        """返回可写条目；不消费 save()，也不隐式写入 enabled 键（保留入口继承语义）。"""
        return self._data.setdefault(str(int(fid)), {})

    def enabled(self, fid: int, default: bool = False) -> bool:
        """功能是否已启用；未保存过设置的功能一律默认关闭，需要时手动开启。"""
        fid_i = int(fid)
        spec: FeatureSpec | None = FEATURES_BY_ID.get(fid_i)
        if spec is not None and spec.status == "暂未实现":
            return False
        with self._lock:
            e = self._data.get(str(fid_i))
            if e is not None and "enabled" in e:
                return bool(e["enabled"])
            parent = _PARENT_BY_MEMBER.get(fid_i)
            if parent is not None and not default:
                return self.enabled(parent)
            return default

    def set_enabled(self, fid: int, value: bool) -> None:
        with self._lock:
            e = self._entry(fid)
            e["enabled"] = bool(value)
            self._version += 1
            self.save()

    def param(self, fid: int, key: str, default=None):
        fid_i = int(fid)
        spec: FeatureSpec | None = FEATURES_BY_ID.get(fid_i)
        p: ParamSpec | None = _PARAM_SPECS.get((fid_i, key))
        fallback = p.default if p is not None else default
        with self._lock:
            e = self._data.get(str(fid_i)) or {}
            params = e.get("params")
            if not isinstance(params, dict):
                params = {}
            value = params[key] if key in params else fallback
        # 以目录类型做一次轻量归一化，防止坏配置影响运行
        if spec is not None and p is not None:
            if p.kind == "int":
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    value = int(p.default)
                if p.minimum is not None:
                    value = max(int(p.minimum), value)
                if p.maximum is not None:
                    value = min(int(p.maximum), value)
            elif p.kind == "choice":
                valid = {opt[0] for opt in p.options}
                if str(value) not in valid:
                    value = p.default
                value = str(value)
            elif p.kind == "bool":
                value = bool(value)
            elif p.kind == "path":
                value = str(value or "")
        return value

    def set_param(self, fid: int, key: str, value) -> None:
        """只修改参数，不隐式写入 enabled：未单独设置开关的子功能继续跟随整合入口。"""
        with self._lock:
            e = self._entry(fid)
            params = e.get("params")
            if not isinstance(params, dict):
                params = {}
                e["params"] = params
            params[key] = value
            self._version += 1
            self.save()

    def update_feature(self, fid: int, *, enabled=_UNSET, params: dict | None = None) -> None:
        """一次写入同一功能的开关与多个参数（只加一次锁、只落盘一次）。

        有效条目：``enabled`` 缺省表示本次不修改开关；只有一个参数变化时不会顺带
        生成 enabled=False 把继承来的开关状态顶掉。
        """
        with self._lock:
            entry = self._entry(fid)
            changed = False
            if enabled is not _UNSET:
                entry["enabled"] = bool(enabled)
                changed = True
            if params:
                cur = entry.get("params")
                if not isinstance(cur, dict):
                    cur = {}
                    entry["params"] = cur
                for key, value in params.items():
                    cur[str(key)] = value
                changed = True
            if changed:
                self._version += 1
                self.save()

    def reset_feature(self, fid: int) -> None:
        with self._lock:
            self._data.pop(str(int(fid)), None)
            self._version += 1
            self.save()

    def reset_all(self) -> None:
        with self._lock:
            self._data = {}
            self._version += 1
            self.save()

    def enabled_map(self) -> dict[int, bool]:
        with self._lock:
            return {f.fid: self.enabled(f.fid) for f in FEATURES}