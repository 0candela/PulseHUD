"""中性 GLB 模型解析：仅依赖标准库与 numpy，不包含任何 UI/渲染代码。

从 ``heartwidget/ui/painters/glb_heart.py`` 原样迁出纯解析实现，
供 ``features.load_glb_model`` 兼容入口与 UI 层共同复用。
"""

from __future__ import annotations

import base64
import json
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

_COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
_NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


@dataclass
class GlbModel:
    positions: np.ndarray      # (N, 3) 归一化到 [-1, 1]
    indices: np.ndarray        # (M, 3)
    source: str = "内置默认模型"
    triangles: int = 0


def _builtin_model() -> GlbModel:
    """通用内置 3D 图标（菱形八面体，供 3D 预览窗口回退使用）。"""
    v = np.array([
        [0.0, 1.35, 0.0], [0.0, -1.35, 0.0],
        [0.95, 0.15, 0.0], [0.0, 0.15, 0.95], [-0.95, 0.15, 0.0], [0.0, 0.15, -0.95],
        [0.55, 0.72, 0.55], [-0.55, 0.72, 0.55], [-0.55, 0.72, -0.55], [0.55, 0.72, -0.55],
    ], dtype=np.float64)
    faces = []
    ring_upper = [6, 7, 8, 9]
    ring_mid = [2, 3, 4, 5]
    for i in range(4):
        faces.append([0, ring_upper[i], ring_upper[(i + 1) % 4]])
        faces.append([ring_upper[i], ring_mid[i], ring_upper[(i + 1) % 4]])
        faces.append([ring_upper[(i + 1) % 4], ring_mid[i], ring_mid[(i + 1) % 4]])
        faces.append([1, ring_mid[(i + 1) % 4], ring_mid[i]])
    idx = np.asarray([f for f in faces if f], dtype=np.int64)
    return GlbModel(positions=v, indices=idx, source="内置默认模型", triangles=len(idx))


def _normalize_positions(positions: np.ndarray) -> np.ndarray:
    center = (positions.min(axis=0) + positions.max(axis=0)) / 2.0
    extent = float(np.max(positions.max(axis=0) - positions.min(axis=0)))
    if extent <= 1e-9:
        return positions
    return (positions - center) * (2.0 / extent)


def _read_accessor(gltf: dict, bin_chunk: bytes, index: int) -> np.ndarray | None:
    try:
        acc = gltf["accessors"][index]
        bv = gltf["bufferViews"][acc["bufferView"]]
        if int(bv.get("buffer", 0)) != 0:
            return None
        fmt, size = _COMP[int(acc["componentType"])]
        ncomp = _NCOMP[str(acc["type"])]
        count = int(acc["count"])
        offset = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
        stride = int(bv.get("byteStride") or (size * ncomp))
        if offset < 0 or count <= 0:
            return None
        dtype = np.dtype("<" + fmt)
        if stride == size * ncomp:
            arr = np.frombuffer(bin_chunk, dtype=dtype, count=count * ncomp, offset=offset)
            arr = arr.reshape(count, ncomp).astype(np.float64)
        else:
            out = np.empty((count, ncomp), dtype=np.float64)
            for i in range(count):
                out[i] = np.frombuffer(bin_chunk, dtype=dtype, count=ncomp, offset=offset + i * stride)
            arr = out
        if acc.get("normalized") and fmt in ("B", "H"):
            denom = 255.0 if fmt == "B" else 65535.0
            arr = arr / denom
        return arr
    except Exception:
        return None


def _node_matrix(node: dict) -> np.ndarray:
    if "matrix" in node and len(node["matrix"]) == 16:
        return np.asarray(node["matrix"], dtype=np.float64).reshape((4, 4), order="F")
    t = np.asarray(node.get("translation", [0, 0, 0]), dtype=np.float64)
    r = np.asarray(node.get("rotation", [0, 0, 0, 1]), dtype=np.float64)
    s = np.asarray(node.get("scale", [1, 1, 1]), dtype=np.float64)
    x, y, z, w = r
    rot = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ], dtype=np.float64)
    m = np.eye(4)
    m[:3, :3] = rot * s[None, :]
    m[:3, 3] = t
    return m


def load_glb_model(path: str | Path | None = None, *, max_tris: int | None = None) -> GlbModel:
    """解析 GLB 文件；失败时抛出 ValueError，由调用方回退内置模型。"""
    if not path:
        return _builtin_model()
    raw = Path(path).read_bytes()
    if len(raw) < 20 or raw[:4] != b"glTF":
        raise ValueError("不是合法的 GLB 文件")
    total = struct.unpack_from("<I", raw, 8)[0]
    off = 12
    gltf = None
    bin_chunk = b""
    while off + 8 <= min(len(raw), total):
        clen, ctype = struct.unpack_from("<II", raw, off)
        off += 8
        data = raw[off:off + clen]
        off += clen
        if ctype == 0x4E4F534A:          # JSON
            gltf = json.loads(data.decode("utf-8", errors="ignore"))
        elif ctype == 0x004E4942:        # BIN
            bin_chunk = data
    if gltf is None:
        raise ValueError("GLB 缺少 JSON 数据块")
    if not bin_chunk:
        for buf in gltf.get("buffers", []):
            uri = str(buf.get("uri") or "")
            if uri.startswith("data:") and ";base64," in uri:
                bin_chunk = base64.b64decode(uri.split(";base64,", 1)[1])
                break

    meshes = gltf.get("meshes") or []
    pos_parts: list[np.ndarray] = []
    idx_parts: list[np.ndarray] = []
    vertex_offset = 0

    def add_mesh(mesh_idx: int, mat: np.ndarray) -> None:
        nonlocal vertex_offset
        if not (0 <= mesh_idx < len(meshes)):
            return
        for prim in meshes[mesh_idx].get("primitives") or []:
            if int(prim.get("mode", 4)) != 4:
                continue
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            pos = _read_accessor(gltf, bin_chunk, int(attrs["POSITION"]))
            if pos is None or pos.ndim != 2 or pos.shape[1] != 3 or len(pos) < 3:
                continue
            pos_h = np.concatenate([pos, np.ones((len(pos), 1))], axis=1)
            pos = (pos_h @ mat.T)[:, :3]
            if "indices" in prim:
                ind = _read_accessor(gltf, bin_chunk, int(prim["indices"]))
                if ind is None:
                    continue
                ind = ind.reshape(-1).astype(np.int64)
            else:
                ind = np.arange(len(pos), dtype=np.int64)
            tri = ind[: (len(ind) // 3) * 3].reshape(-1, 3)
            if len(tri) == 0:
                continue
            pos_parts.append(pos)
            idx_parts.append(tri + vertex_offset)
            vertex_offset += len(pos)

    nodes = gltf.get("nodes") or []
    scenes = gltf.get("scenes") or []
    scene_idx = int(gltf.get("scene", 0) or 0)
    root_nodes = []
    if scenes and 0 <= scene_idx < len(scenes):
        root_nodes = list(scenes[scene_idx].get("nodes") or [])

    def visit(node_idx: int, parent: np.ndarray) -> None:
        if not (0 <= node_idx < len(nodes)):
            return
        node = nodes[node_idx]
        world = parent @ _node_matrix(node)
        if "mesh" in node:
            add_mesh(int(node["mesh"]), world)
        for child in node.get("children") or []:
            visit(int(child), world)

    if root_nodes:
        for ni in root_nodes:
            visit(int(ni), np.eye(4))
    if not pos_parts:
        for mi in range(len(meshes)):
            add_mesh(mi, np.eye(4))
    if not pos_parts:
        raise ValueError("GLB 中没有可显示的三角网格")

    positions = np.concatenate(pos_parts, axis=0)
    indices = np.concatenate(idx_parts, axis=0)
    center = (positions.min(axis=0) + positions.max(axis=0)) / 2.0
    extent = float(np.max(positions.max(axis=0) - positions.min(axis=0)))
    if extent <= 1e-9:
        raise ValueError("GLB 模型尺寸为零")
    positions = (positions - center) * (2.0 / extent)
    if max_tris is not None and len(indices) > max_tris:
        # 小图标只需要轮廓：均匀抽样三角面，避免超大模型拖慢 CPU
        pick = np.linspace(0, len(indices) - 1, int(max_tris)).astype(np.int64)
        indices = indices[pick]
    return GlbModel(positions=positions, indices=indices, source=Path(path).name,
                    triangles=len(indices))