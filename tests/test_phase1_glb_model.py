"""阶段 1 第一步：heartwidget/glb_model.py 纯解析模块的独立回归测试。

仅使用临时目录构造的合成 GLB 数据；不读取用户数据、真实设备地址、音乐、授权或备份文件。
"""

from __future__ import annotations

import ast
import base64
import json
import struct
from pathlib import Path

import numpy as np
import pytest

from heartwidget import glb_model
from heartwidget.ui.painters import glb_heart as legacy


def _write_glb(path: Path, doc: dict, bin_data: bytes | None = None) -> Path:
    j = json.dumps(doc).encode("utf-8")
    j += b" " * ((4 - len(j) % 4) % 4)
    raw = b"glTF" + struct.pack("<II", 2, 0)
    raw += struct.pack("<II", len(j), 0x4E4F534A) + j
    if bin_data is not None:
        raw += struct.pack("<II", len(bin_data), 0x004E4942) + bin_data
    raw = b"glTF" + struct.pack("<II", 2, len(raw)) + raw[12:]
    path.write_bytes(raw)
    return path


def _triangle_doc() -> tuple[dict, bytes]:
    pos = struct.pack("<9f", 0.0, 0.0, 0.0, 2.0, 0.0, 0.0, 0.0, 4.0, 0.0)
    idx = struct.pack("<3H", 0, 1, 2) + b"\x00\x00"
    bin_data = pos + idx
    doc = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_data)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
            {"buffer": 0, "byteOffset": len(pos), "byteLength": 6},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "nodes": [{"mesh": 0}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    return doc, bin_data


def _quad_doc() -> tuple[dict, bytes]:
    pos = struct.pack(
        "<12f",
        0.0, 0.0, 0.0,
        2.0, 0.0, 0.0,
        0.0, 4.0, 0.0,
        2.0, 4.0, 0.0,
    )
    idx = struct.pack("<6H", 0, 1, 2, 1, 3, 2) + b"\x00\x00"
    bin_data = pos + idx
    doc = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_data)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
            {"buffer": 0, "byteOffset": len(pos), "byteLength": 12},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3"},
            {"bufferView": 1, "componentType": 5123, "count": 6, "type": "SCALAR"},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "nodes": [{"mesh": 0}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    return doc, bin_data


def _rotated_triangle_doc() -> tuple[dict, bytes]:
    doc, bin_data = _triangle_doc()
    # 绕 Z 轴 90°，并带平移 [10, 0, 0, 1]（列主序 matrix）
    doc["nodes"] = [{
        "mesh": 0,
        "matrix": [
            0.0, 1.0, 0.0, 0.0,
            -1.0, 0.0, 0.0, 0.0,
            0.0, 0.0, 1.0, 0.0,
            10.0, 0.0, 0.0, 1.0,
        ],
    }]
    return doc, bin_data


def _zero_size_doc() -> tuple[dict, bytes]:
    pos = struct.pack("<9f", 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    idx = struct.pack("<3H", 0, 1, 2) + b"\x00\x00"
    bin_data = pos + idx
    doc = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_data)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
            {"buffer": 0, "byteOffset": len(pos), "byteLength": 6},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "nodes": [{"mesh": 0}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    return doc, bin_data


def _assert_same_error(tmp_path: Path, payload: bytes | None, filename: str, message: str | None = None):
    p = tmp_path / filename
    if payload is not None:
        p.write_bytes(payload)
    with pytest.raises(Exception) as new_exc:
        glb_model.load_glb_model(p)
    with pytest.raises(Exception) as old_exc:
        legacy.load_glb_model(p)
    assert type(new_exc.value) is type(old_exc.value)
    assert str(new_exc.value) == str(old_exc.value)
    if message is not None:
        assert str(new_exc.value) == message


def _assert_same_model(a, b):
    assert a.source == b.source
    assert a.triangles == b.triangles
    assert np.array_equal(a.positions, b.positions)
    assert np.array_equal(a.indices, b.indices)
    assert a.positions.dtype == b.positions.dtype
    assert a.indices.dtype == b.indices.dtype


def test_module_has_all_eight_symbols_and_no_ui_dependency():
    required = (
        "_COMP", "_NCOMP", "GlbModel", "_builtin_model",
        "_normalize_positions", "_read_accessor", "_node_matrix", "load_glb_model",
    )
    for name in required:
        assert hasattr(glb_model, name), f"glb_model 缺少符号：{name}"
    assert isinstance(glb_model._COMP, dict)
    assert isinstance(glb_model._NCOMP, dict)

    tree = ast.parse(Path(glb_model.__file__).read_text(encoding="utf-8"))
    allowed_roots = {"__future__", "base64", "json", "struct", "dataclasses", "pathlib", "numpy"}
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "glb_model.py 不允许相对导入"
            imports.append(node.module or "")
    assert imports
    for name in imports:
        assert name.split(".", 1)[0] in allowed_roots, f"glb_model.py 不允许导入：{name}"


def test_constants_and_builtin_model_match_original():
    assert glb_model._COMP == legacy._COMP
    assert glb_model._NCOMP == legacy._NCOMP

    new = glb_model.load_glb_model()
    old = legacy.load_glb_model()
    _assert_same_model(new, old)
    assert new.source == "内置默认模型"
    assert new.triangles == 16
    assert new.positions.shape == (10, 3)
    assert new.indices.shape == (16, 3)

    # 空字符串与 None 均返回内置模型
    _assert_same_model(glb_model.load_glb_model(""), legacy.load_glb_model(""))


def test_triangle_glb_parse_and_normalization_match_original(tmp_path: Path):
    doc, bin_data = _triangle_doc()
    path = _write_glb(tmp_path / "tri.glb", doc, bin_data)

    new = glb_model.load_glb_model(path)
    old = legacy.load_glb_model(path)
    _assert_same_model(new, old)
    assert new.source == "tri.glb"
    assert new.triangles == 1
    assert new.positions.shape == (3, 3)
    assert new.indices.shape == (1, 3)
    expected_pos = np.array([
        [-0.5, -1.0, 0.0],
        [0.5, -1.0, 0.0],
        [-0.5, 1.0, 0.0],
    ], dtype=np.float64)
    assert np.allclose(new.positions, expected_pos, atol=1e-7)
    assert np.array_equal(new.indices, np.array([[0, 1, 2]], dtype=np.int64))


def test_quad_max_tris_and_scene_matrix_match_original(tmp_path: Path):
    doc, bin_data = _quad_doc()
    path = _write_glb(tmp_path / "quad.glb", doc, bin_data)

    full_new = glb_model.load_glb_model(path)
    full_old = legacy.load_glb_model(path)
    _assert_same_model(full_new, full_old)
    assert full_new.triangles == 2

    limited_new = glb_model.load_glb_model(path, max_tris=1)
    limited_old = legacy.load_glb_model(path, max_tris=1)
    _assert_same_model(limited_new, limited_old)
    assert limited_new.triangles == 1
    assert limited_new.indices.shape == (1, 3)

    rdoc, rbin = _rotated_triangle_doc()
    rpath = _write_glb(tmp_path / "rot.glb", rdoc, rbin)
    rot_new = glb_model.load_glb_model(rpath)
    rot_old = legacy.load_glb_model(rpath)
    _assert_same_model(rot_new, rot_old)
    assert rot_new.triangles == 1
    # 原始三角形旋转后 x 范围 [6, 10]（跨度 4），y 范围 [0, 2]（跨度 2），z 跨度 0
    # 按最大边长 4 归一化到 [-1, 1] 后，三个轴的跨度分别为 2.0、1.0、0.0
    assert np.allclose(np.ptp(rot_new.positions, axis=0), np.array([2.0, 1.0, 0.0]), atol=1e-6)


def test_base64_data_uri_glb_matches_original(tmp_path: Path):
    doc, bin_data = _triangle_doc()
    doc["buffers"] = [{
        "byteLength": len(bin_data),
        "uri": "data:application/octet-stream;base64," + base64.b64encode(bin_data).decode("ascii"),
    }]
    path = _write_glb(tmp_path / "uri.glb", doc, bin_data=None)

    new = glb_model.load_glb_model(path)
    old = legacy.load_glb_model(path)
    _assert_same_model(new, old)
    assert new.triangles == 1 and new.source == "uri.glb"


def test_error_behavior_and_messages_match_original(tmp_path: Path):
    _assert_same_error(tmp_path, b"not a glb", "bad.glb", "不是合法的 GLB 文件")
    _assert_same_error(tmp_path, b"glTF" + b"\x00" * 8, "short.glb", "不是合法的 GLB 文件")
    # 合法头 + 只有空 BIN 块、没有 JSON 块
    no_json = b"glTF" + struct.pack("<II", 2, 20) + struct.pack("<II", 0, 0x004E4942)
    _assert_same_error(tmp_path, no_json, "no_json.glb", "GLB 缺少 JSON 数据块")

    doc, bin_data = _triangle_doc()
    doc_no_mesh = {"asset": {"version": "2.0"}, "buffers": [{"byteLength": len(bin_data)}]}
    p_no_mesh = _write_glb(tmp_path / "no_mesh.glb", doc_no_mesh, bin_data)
    _assert_same_error(tmp_path, p_no_mesh.read_bytes(), "copy_no_mesh.glb", "GLB 中没有可显示的三角网格")

    zdoc, zbin = _zero_size_doc()
    p_zero = _write_glb(tmp_path / "zero.glb", zdoc, zbin)
    _assert_same_error(tmp_path, p_zero.read_bytes(), "copy_zero.glb", "GLB 模型尺寸为零")

    # 文件不存在：FileNotFoundError 原样传播
    missing = tmp_path / "missing.glb"
    with pytest.raises(FileNotFoundError):
        glb_model.load_glb_model(missing)
    with pytest.raises(FileNotFoundError):
        legacy.load_glb_model(missing)


def test_normalize_positions_matches_original():
    arr = np.array([
        [0.0, 0.0, 0.0],
        [2.0, 0.0, 0.0],
        [0.0, 4.0, 0.0],
        [0.0, 0.0, 1.0],
    ], dtype=np.float64)
    assert np.array_equal(glb_model._normalize_positions(arr), legacy._normalize_positions(arr))
    # 中心为 (1, 2, 0.5)，最大边长为 4（y 轴），缩放系数 2/4 = 0.5
    assert np.array_equal(glb_model._normalize_positions(arr), np.array([
        [-0.5, -1.0, -0.25],
        [0.5, -1.0, -0.25],
        [-0.5, 1.0, -0.25],
        [-0.5, -1.0, 0.25],
    ], dtype=np.float64))

    zero = np.zeros((3, 3), dtype=np.float64)
    out = glb_model._normalize_positions(zero)
    assert out is zero


def test_read_accessor_matches_original():
    bin_data = struct.pack("<6f", 1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
    gltf = {
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 2, "type": "VEC3"}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(bin_data)}],
    }
    new = glb_model._read_accessor(gltf, bin_data, 0)
    old = legacy._read_accessor(gltf, bin_data, 0)
    assert new is not None and np.array_equal(new, old)
    assert np.array_equal(new, np.array([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]], dtype=np.float64))

    # buffer != 0、非法索引均返回 None
    bad_buf = {
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 2, "type": "VEC3"}],
        "bufferViews": [{"buffer": 1, "byteOffset": 0, "byteLength": len(bin_data)}],
    }
    assert glb_model._read_accessor(bad_buf, bin_data, 0) is None
    assert glb_model._read_accessor(gltf, bin_data, 99) is None
    assert legacy._read_accessor(gltf, bin_data, 99) is None

    # 带 byteStride 的交错数据
    raw = struct.pack("<3f", 1.0, 2.0, 3.0) + b"\x00" * 4 + struct.pack("<3f", 4.0, 5.0, 6.0) + b"\x00" * 4
    strided = {
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 2, "type": "VEC3"}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(raw), "byteStride": 16}],
    }
    assert np.array_equal(
        glb_model._read_accessor(strided, raw, 0),
        legacy._read_accessor(strided, raw, 0),
    )
    assert np.array_equal(
        glb_model._read_accessor(strided, raw, 0),
        np.array([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]], dtype=np.float64),
    )

    # normalized UNSIGNED_BYTE
    nb = bytes([0, 128, 255, 64])
    ngltf = {
        "accessors": [{
            "bufferView": 0, "componentType": 5121, "count": 1, "type": "VEC4", "normalized": True,
        }],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 4}],
    }
    assert np.allclose(
        glb_model._read_accessor(ngltf, nb, 0),
        legacy._read_accessor(ngltf, nb, 0),
    )


def test_node_matrix_matches_original():
    matrix_node = {
        "matrix": [
            1.0, 0.0, 0.0, 0.0,
            0.0, 2.0, 0.0, 0.0,
            0.0, 0.0, 3.0, 0.0,
            4.0, 5.0, 6.0, 1.0,
        ],
    }
    new_m = glb_model._node_matrix(matrix_node)
    old_m = legacy._node_matrix(matrix_node)
    assert np.array_equal(new_m, old_m)
    assert np.array_equal(new_m, np.array([
        [1.0, 0.0, 0.0, 4.0],
        [0.0, 2.0, 0.0, 5.0],
        [0.0, 0.0, 3.0, 6.0],
        [0.0, 0.0, 0.0, 1.0],
    ], dtype=np.float64))

    s = float(np.sqrt(0.5))
    trs_node = {
        "translation": [1.0, 2.0, 3.0],
        "rotation": [0.0, 0.0, s, s],
        "scale": [2.0, 3.0, 4.0],
    }
    new_t = glb_model._node_matrix(trs_node)
    old_t = legacy._node_matrix(trs_node)
    assert np.allclose(new_t, old_t)
    pt = np.array([1.0, 0.0, 0.0, 1.0])
    assert np.allclose((new_t @ pt)[:3], np.array([1.0, 4.0, 3.0]))