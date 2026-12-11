"""Shamir secret sharing over GF(2^8), applied byte by byte.

Each byte of the secret is the constant term of its own random polynomial of
degree k-1. A share is the value of every polynomial at one non-zero x. Any k
shares recover the secret; k-1 shares are uniformly random and reveal nothing
except its length.
"""

import secrets

_EXP = [0] * 510
_LOG = [0] * 256


def _build_tables() -> None:
    x = 1
    for i in range(255):
        _EXP[i] = x
        _LOG[x] = i
        x ^= (x << 1) ^ (0x11B if x & 0x80 else 0)  # multiply by the generator, 3
        x &= 0xFF
    for i in range(255, 510):
        _EXP[i] = _EXP[i - 255]


_build_tables()


def _mul(a: int, b: int) -> int:
    return _EXP[_LOG[a] + _LOG[b]] if a and b else 0


def _div(a: int, b: int) -> int:
    if b == 0:
        raise ZeroDivisionError
    return _EXP[_LOG[a] - _LOG[b] + 255] if a else 0


def split(secret: bytes, k: int, n: int) -> list[tuple[int, bytes]]:
    """Split `secret` into n shares, any k of which recover it."""
    if not 2 <= k <= n <= 255:
        raise ValueError("need 2 <= k <= n <= 255")
    if not secret:
        raise ValueError("cannot split an empty secret")

    out = [bytearray() for _ in range(n)]
    for byte in secret:
        coefficients = secrets.token_bytes(k - 1)
        for x in range(1, n + 1):
            y = 0
            for c in reversed(coefficients):
                y = _mul(y, x) ^ c
            out[x - 1].append(_mul(y, x) ^ byte)
    return [(x, bytes(share)) for x, share in enumerate(out, start=1)]


def combine(shares: list[tuple[int, bytes]]) -> bytes:
    """Recover the secret from at least k shares (Lagrange interpolation at 0).

    Too few shares produce random bytes, not an error, so callers must
    authenticate the result. Mercury does that when it opens the NaCl box.
    """
    xs = [x for x, _ in shares]
    if not shares or len(set(xs)) != len(xs) or any(not 1 <= x <= 255 for x in xs):
        raise ValueError("shares must have distinct x values from 1 to 255")
    if len({len(data) for _, data in shares}) != 1:
        raise ValueError("shares differ in length")

    weights = []
    for i, xi in enumerate(xs):
        w = 1
        for j, xj in enumerate(xs):
            if i != j:
                w = _mul(w, _div(xj, xi ^ xj))
        weights.append(w)

    secret = bytearray(len(shares[0][1]))
    for (_, data), w in zip(shares, weights):
        for pos, y in enumerate(data):
            secret[pos] ^= _mul(y, w)
    return bytes(secret)
