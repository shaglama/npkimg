"""Writes PNG files for the tests, of every kind and with a random filter in each row."""

import struct
import zlib

import suite  # noqa: F401  (finds numpy)
import numpy as np

rng = np.random.default_rng(13)
MARK = b"\x89PNG\r\n\x1a\n"


def chunk(kind: bytes, data: bytes, damage: int = 0) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) ^ damage)


def chunks(file: bytes) -> list[tuple[bytes, bytes]]:
    out, at = [], 8
    while at < len(file):
        n = int.from_bytes(file[at:at + 4])
        out.append((file[at + 4:at + 8], file[at + 8:at + 8 + n]))
        at += 12 + n
    return out


def build(parts: list[tuple[bytes, bytes]]) -> bytes:
    return MARK + b"".join(chunk(*p) for p in parts)


def filtered(rows: list[bytes], step: int) -> bytes:
    """Rows with a random filter each."""
    out, above = b"", bytes(len(rows[0]) if rows else 0)
    for row in rows:
        f = int(rng.integers(0, 5))
        line = np.frombuffer(row, np.uint8).astype(int)
        a = np.concatenate([np.zeros(step, int), line[:-step]])[:len(line)]
        b = np.frombuffer(above, np.uint8).astype(int)
        c = np.concatenate([np.zeros(step, int), b[:-step]])[:len(line)]
        p = a + b - c
        paeth = np.where((abs(p - a) <= abs(p - b)) & (abs(p - a) <= abs(p - c)), a, np.where(abs(p - b) <= abs(p - c), b, c))
        out += bytes([f]) + ((line - (0, a, b, (a + b) // 2, paeth)[f]) % 256).astype(np.uint8).tobytes()
        above = row
    return out


def rows_of(px: np.ndarray, depth: int, laced: bool) -> bytes:
    """The filtered data of the stored samples, height x width x samples, before it is deflated."""
    n = px.shape[2]

    def packed(part: np.ndarray) -> list[bytes]:
        if depth == 16:
            return [row.astype(">u2").tobytes() for row in part]
        if depth == 8:
            return [row.astype(np.uint8).tobytes() for row in part]
        bits = (part[..., None] >> np.arange(depth - 1, -1, -1) & 1).reshape(part.shape[0], -1).astype(np.uint8)
        return [row.tobytes() for row in np.packbits(bits, axis=1)]

    step = max(1, n * depth // 8)
    if laced:
        passes = [(0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)]
        return b"".join(filtered(packed(px[y::dy, x::dx]), step) for x, y, dx, dy in passes if px[y::dy, x::dx].size)
    return filtered(packed(px), step)


def png(px: np.ndarray, kind: int, depth: int, laced: bool, extra: list[tuple[bytes, bytes]] = [], pieces: int = 1) -> bytes:
    """A whole file with the stored samples `px`."""
    h, w, _ = px.shape
    z = zlib.compress(rows_of(px, depth, laced), int(rng.integers(0, 10)))
    cuts = sorted(rng.integers(0, len(z) + 1, pieces - 1).tolist())
    idat = [(b"IDAT", z[a:b]) for a, b in zip([0, *cuts], [*cuts, len(z)])]
    return build([(b"IHDR", struct.pack(">IIBBBBB", w, h, depth, kind, 0, 0, laced)), *extra, *idat, (b"IEND", b"")])
