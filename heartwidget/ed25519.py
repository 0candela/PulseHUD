"""纯标准库 Ed25519 签名/验签实现（RFC 8032），用于离线授权文件校验。

不依赖 cryptography / pynacl：程序本体与离线授权工具可使用同一套算法，
打包体积也不会因为加密库增加。私钥由项目作者离线保管，不随程序分发；
程序内只保存 32 字节公钥，用于离线验证 license.key 是否由对应私钥签发。

实现参考 RFC 8032 §5.1 的扩展坐标公式；仅用于本项目的软件授权场景。
"""

from __future__ import annotations

import hashlib

P = 2**255 - 19
L = 2**252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, P - 2, P)) % P
_I = pow(2, (P - 1) // 4, P)


def _sha512(data: bytes) -> bytes:
    return hashlib.sha512(data).digest()


def _sha512_mod_l(data: bytes) -> int:
    return int.from_bytes(_sha512(data), "little") % L


def _recover_x(y: int, sign: int) -> int | None:
    if y >= P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, P - 2, P) % P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (P + 3) // 8, P)
    if (x * x - x2) % P != 0:
        x = x * _I % P
    if (x * x - x2) % P != 0:
        return None
    if (x & 1) != sign:
        x = P - x
    return x


def _point_add(p: tuple[int, int, int, int], q: tuple[int, int, int, int]):
    a = (p[1] - p[0]) * (q[1] - q[0]) % P
    b = (p[1] + p[0]) * (q[1] + q[0]) % P
    c = 2 * p[3] * q[3] * _D % P
    d = 2 * p[2] * q[2] % P
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % P, g * h % P, f * g % P, e * h % P)


def _point_mul(scalar: int, point: tuple[int, int, int, int]):
    scalar %= L
    q = (0, 1, 1, 0)
    base: tuple[int, int, int, int] = point
    while scalar > 0:
        if scalar & 1:
            q = _point_add(q, base)
        base = _point_add(base, base)
        scalar >>= 1
    return q


def _point_compress(point: tuple[int, int, int, int]) -> bytes:
    zinv = pow(point[2], P - 2, P)
    x = point[0] * zinv % P
    y = point[1] * zinv % P
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _point_decompress(data: bytes) -> tuple[int, int, int, int] | None:
    if len(data) != 32:
        return None
    y = int.from_bytes(data, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, x * y % P)


def _point_equal(p, q) -> bool:
    return ((p[0] * q[2] - q[0] * p[2]) % P == 0
            and (p[1] * q[2] - q[1] * p[2]) % P == 0)


_BY = 4 * pow(5, P - 2, P) % P
_BX = _recover_x(_BY, 0)
BASE = (_BX, _BY, 1, _BX * _BY % P)


def public_key_from_seed(seed: bytes) -> bytes:
    """由 32 字节私钥种子派生 32 字节公钥。"""
    if len(seed) != 32:
        raise ValueError("Ed25519 seed must be 32 bytes")
    h = _sha512(seed)
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return _point_compress(_point_mul(a, BASE))


def sign(seed: bytes, message: bytes) -> bytes:
    """用 32 字节私钥种子对消息签名，返回 64 字节签名。"""
    if len(seed) != 32:
        raise ValueError("Ed25519 seed must be 32 bytes")
    h = _sha512(seed)
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    prefix = h[32:]
    public = _point_compress(_point_mul(a, BASE))
    r = _sha512_mod_l(prefix + message)
    r_bytes = _point_compress(_point_mul(r, BASE))
    k = _sha512_mod_l(r_bytes + public + message)
    s = (r + k * a) % L
    return r_bytes + int.to_bytes(s, 32, "little")


def verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
    """校验 64 字节签名是否匹配 32 字节公钥与消息；任何异常返回 False。"""
    try:
        if len(public_key) != 32 or len(signature) != 64:
            return False
        a_point = _point_decompress(public_key)
        r_point = _point_decompress(signature[:32])
        if a_point is None or r_point is None:
            return False
        s = int.from_bytes(signature[32:], "little")
        if s >= L:
            return False
        k = _sha512_mod_l(signature[:32] + public_key + message)
        left = _point_mul(s, BASE)
        right = _point_add(r_point, _point_mul(k, a_point))
        return _point_equal(left, right)
    except Exception:
        return False


__all__ = ["public_key_from_seed", "sign", "verify"]