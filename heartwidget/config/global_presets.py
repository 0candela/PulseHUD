"""整体预设（独立存储）：0 档自动保存 + 1~5 档手动整体预设。

独立保存在 用户数据\\global_presets.json，不改动 background.ini 的模块预设字段
（bgp* / lnkp* / fntp*），也不会被模块预设操作覆盖。
每个档位保存的是 BgCfg 的完整参数快照（to_full_lines 文本），应用时恢复全部设置。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .settings import BgCfg

AUTO_SLOT = 0
MANUAL_SLOT_COUNT = 5
GLOBAL_SLOT_MAX = MANUAL_SLOT_COUNT
GLOBAL_PRESET_VERSION = 1


def _now_text() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())


def describe_cfg(cfg: BgCfg) -> str:
    """生成一行整体预设摘要，便于在档位卡片上快速辨认。"""
    from .digit_fx import DIGIT_FX_NAMES

    if cfg.mode == "image":
        bg = "自定义图片"
    elif cfg.mode == "gradient":
        bg = "渐变"
    else:
        bg = ("背景色", "玻璃", "金属", "碳纤维", "珠光")[max(0, min(4, int(cfg.bgstyle)))]
    if cfg.heart == "preset:3d":
        heart = "3D心脏"
    elif cfg.heart:
        heart = "心脏预设"
    else:
        heart = "默认心脏"
    try:
        fx_name = DIGIT_FX_NAMES[max(0, min(len(DIGIT_FX_NAMES) - 1, int(cfg.digit_fx_style)))]
    except Exception:
        fx_name = "特效"
    fx = fx_name if cfg.digit_fx_on else "数字特效关"
    decor_on = sum(1 for x in cfg.decor_on if x) if cfg.decor else 0
    music_on = sum(1 for x in cfg.zone_on if x)
    return (
        f"背景 {bg} · 字体 {int(cfg.fontstyle) + 1}档 · 数字 {fx} · 心脏 {heart} · "
        f"声波 {int(cfg.soundwave_style) + 1}档 · 底色 {int(cfg.base_style) + 1}档 · "
        f"装饰 {decor_on}/10 · 音乐 {music_on}/5"
    )


class GlobalPresetStore:
    """global_presets.json 读写；槽位 0=自动保存，1..5=手动整体预设。"""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        # 读缓存：文件（或 .bak 回退）的 (路径, mtime_ns, size) 未变时不再重复读盘/解析
        self._cache_key: tuple | None = None
        self._cache_slots: dict[str, dict] | None = None
        self._cache_infos_key: tuple | None = None
        self._cache_infos: dict[int, dict] | None = None

    @classmethod
    def for_cfg_path(cls, cfg_path: str | Path) -> "GlobalPresetStore":
        # 与 background.ini 同目录，测试用临时目录也能自然隔离
        return cls(Path(cfg_path).with_name("global_presets.json"))

    def _backup_path(self) -> Path:
        return self.path.with_name(self.path.name + ".bak")

    def _read_raw(self) -> dict:
        for candidate in (self.path, self._backup_path()):
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError):
                continue
            if isinstance(data, dict) and isinstance(data.get("slots"), dict):
                return data
        return {"version": GLOBAL_PRESET_VERSION, "slots": {}}

    @staticmethod
    def _valid_idx(idx: int, *, allow_auto: bool = True) -> int:
        try:
            v = int(idx)
        except (TypeError, ValueError):
            raise ValueError("invalid slot")
        if v < 0 or v > GLOBAL_SLOT_MAX or (v == AUTO_SLOT and not allow_auto):
            raise ValueError("invalid slot")
        return v

    def _file_signature(self) -> tuple | None:
        for candidate in (self.path, self._backup_path()):
            try:
                st = candidate.stat()
                return (str(candidate), int(st.st_mtime_ns), int(st.st_size))
            except OSError:
                continue
        return None

    def _slots(self) -> dict[str, dict]:
        sig = self._file_signature()
        if sig is not None and sig == self._cache_key and self._cache_slots is not None:
            return {k: dict(v) for k, v in self._cache_slots.items()}
        raw = self._read_raw()
        out: dict[str, dict] = {}
        for key, entry in raw.get("slots", {}).items():
            try:
                idx = self._valid_idx(int(key))
            except (TypeError, ValueError):
                continue
            if not isinstance(entry, dict):
                continue
            data = str(entry.get("data") or "")
            if not BgCfg._looks_like_config(data):
                continue
            out[str(idx)] = {
                "saved_at": str(entry.get("saved_at") or ""),
                "data": data,
            }
        self._cache_key = sig
        self._cache_slots = {k: dict(v) for k, v in out.items()}
        return out

    def _write(self, slots: dict[str, dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": GLOBAL_PRESET_VERSION,
            "slots": {str(k): slots[str(k)] for k in sorted(int(x) for x in slots)},
        }
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        tmp = self.path.with_name(self.path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp, self.path)
        try:
            # 备份始终保留最近一次成功写入的完整内容
            bak = self._backup_path()
            with open(self.path, "rb") as src, open(bak, "wb") as dst:
                dst.write(src.read())
        except OSError:
            pass
        # 写入后让缓存失效，下次读取拿到最新内容
        self._cache_key = None
        self._cache_slots = None
        self._cache_infos_key = None
        self._cache_infos = None

    # ------------------------------------------------------------------
    def _put(self, idx: int, cfg: BgCfg) -> None:
        slots = self._slots()
        slots[str(idx)] = {
            "saved_at": _now_text(),
            "data": "\n".join(cfg.to_full_lines()) + "\n",
        }
        self._write(slots)

    def save_auto(self, cfg: BgCfg) -> None:
        """更新 0 档自动保存（每次保存并应用 / 关闭自动保存设置时调用）。"""
        self._put(AUTO_SLOT, cfg)

    def save_slot(self, idx: int, cfg: BgCfg) -> int:
        v = self._valid_idx(idx, allow_auto=False)
        self._put(v, cfg)
        return v

    def clear_slot(self, idx: int) -> bool:
        v = self._valid_idx(idx, allow_auto=False)
        slots = self._slots()
        existed = slots.pop(str(v), None) is not None
        if existed:
            self._write(slots)
        return existed

    def has_slot(self, idx: int) -> bool:
        try:
            v = self._valid_idx(idx)
        except ValueError:
            return False
        return str(v) in self._slots()

    def slot_cfg(self, idx: int) -> BgCfg | None:
        try:
            v = self._valid_idx(idx)
        except ValueError:
            return None
        entry = self._slots().get(str(v))
        if not entry:
            return None
        return BgCfg.from_lines(entry["data"])

    def slot_info(self, idx: int) -> dict:
        """返回档位展示信息：空槽返回 exists=False；有内容时含摘要/时间/配置。"""
        try:
            v = self._valid_idx(idx)
        except ValueError:
            return {"exists": False, "saved_at": "", "summary": "", "cfg": None}
        entry = self._slots().get(str(v))
        if not entry:
            return {"exists": False, "saved_at": "", "summary": "", "cfg": None}
        cfg = BgCfg.from_lines(entry["data"])
        return {
            "exists": True,
            "saved_at": entry["saved_at"],
            "summary": describe_cfg(cfg),
            "cfg": cfg,
        }

    def slot_infos(self, count: int = MANUAL_SLOT_COUNT) -> dict[int, dict]:
        """一次读盘/解析返回 0..count 全部档位信息（预设窗口刷新用，避免每档重复读盘）。"""
        sig = self._file_signature()
        if sig is not None and sig == self._cache_infos_key and self._cache_infos is not None:
            return {k: dict(v) for k, v in self._cache_infos.items()}
        slots = self._slots()  # 单次读盘（命中 _slots 缓存时直接复用）
        infos: dict[int, dict] = {}
        for i in range(0, int(count) + 1):
            entry = slots.get(str(i))
            if not entry:
                infos[i] = {"exists": False, "saved_at": "", "summary": "", "cfg": None}
                continue
            cfg = BgCfg.from_lines(entry["data"])
            infos[i] = {
                "exists": True,
                "saved_at": entry["saved_at"],
                "summary": describe_cfg(cfg),
                "cfg": cfg,
            }
        self._cache_infos_key = sig
        self._cache_infos = {k: dict(v) for k, v in infos.items()}
        return infos

    def ensure_auto(self, fallback_cfg: BgCfg) -> bool:
        """若尚无 0 档，用当前已保存配置初始化；返回是否执行了初始化。"""
        if self.has_slot(AUTO_SLOT):
            return False
        self.save_auto(fallback_cfg)
        return True