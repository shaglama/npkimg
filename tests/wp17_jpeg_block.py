#!/usr/bin/env python3
"""WP-17: what JPEG does with a block (AT-IMG-13). The inverse DCT equals a port of jpeg_idct_islow of jidctint.c; tables equal
their definition for every 16-bit string; and the bits of a scan come out as they went in, without the stuffed zeros."""

from pathlib import Path

from suite import STATUS, Program
import numpy as np

rng = np.random.default_rng(17)
program = Program(Path(__file__).with_suffix(".npk"))
ZIGZAG = sorted(range(64), key=lambda i: (i // 8 + i % 8, i // 8 if (i // 8 + i % 8) % 2 else i % 8))


def islow(blocks: np.ndarray) -> np.ndarray:
    """jpeg_idct_islow for many dequantized blocks, but with a clamp that saturates."""
    def one(v: np.ndarray, shift: int) -> np.ndarray:
        z1 = (v[2] + v[6]) * 4433
        t2, t3 = z1 - v[6] * 15137, z1 + v[2] * 6270
        t0, t1 = (v[0] + v[4]) << 13, (v[0] - v[4]) << 13
        t10, t13, t11, t12 = t0 + t3, t0 - t3, t1 + t2, t1 - t2
        t0, t1, t2, t3 = v[7], v[5], v[3], v[1]
        z1, z2, z3, z4 = t0 + t3, t1 + t2, t0 + t2, t1 + t3
        z5 = (z3 + z4) * 9633
        t0, t1, t2, t3 = t0 * 2446, t1 * 16819, t2 * 25172, t3 * 12299
        z1, z2, z3, z4 = z1 * -7373, z2 * -20995, z3 * -16069 + z5, z4 * -3196 + z5
        t0, t1, t2, t3 = t0 + z1 + z3, t1 + z2 + z4, t2 + z2 + z3, t3 + z1 + z4
        r = np.stack([t10 + t3, t11 + t2, t12 + t1, t13 + t0, t13 - t0, t12 - t1, t11 - t2, t10 - t3])
        return (r + (1 << shift - 1)) >> shift
    v = blocks.astype(np.int64).reshape(-1, 8, 8)
    v = one(v.transpose(1, 0, 2), 11)                       # row, block, column
    v = one(v.transpose(2, 1, 0), 18)                       # column, block, row
    return np.clip(v.transpose(1, 2, 0) + 128, 0, 255).astype(np.uint8)


blocks = [rng.integers(-2048, 2048, 64) for _ in range(10000)]
blocks += [np.full(64, 2047), np.full(64, -2048), np.zeros(64, int), np.where(np.arange(64) % 2, 2047, -2048), np.full(64, 32767 * 60), np.full(64, -32768 * 60)]
for i in range(64):
    for v in 1, -1, 3, 2047, -2048, 16000, -16000:
        blocks.append(np.where(np.arange(64) == i, v, 0))
for _ in range(3000):                                       # as in photographs: a few coefficients at the beginning of the zigzag
    b = np.zeros(64, int)
    n = int(rng.integers(1, 64))
    b[ZIGZAG[:n]] = (rng.laplace(0, 60, n) / (1 + np.arange(n) / 4)).astype(int)
    blocks.append(b)
cases = [(max([k for k in range(64) if b[ZIGZAG[k]]], default=0), b.astype("<i4").tobytes()) for b in blocks]
wants = islow(np.array(blocks))
for b, want, (left, *_, got) in zip(blocks, wants, program.batch("idct", cases, both=True)):
    assert left == 0 and got == want.tobytes(), (b, np.frombuffer(got, np.uint8).reshape(8, 8), want)


def some_table(full: bool) -> tuple[list[int], list[int]]:
    """Counts of a complete or incomplete code, and its symbols."""
    counts, free = [], 1
    for length in range(1, 17):
        free *= 2
        most = min(free if full and length == 16 else max(free - 1, 0), 256 - sum(counts))
        n = int(rng.integers(0, most + 1)) if length > 2 and rng.random() < 0.7 else int(rng.integers(0, min(most, 2) + 1))
        counts.append(n)
        free -= n
    return counts, rng.integers(0, 256, sum(counts)).tolist()


tables = [some_table(i % 2 == 0) for i in range(300)]
for (counts, symbols), (status, *_, got) in zip(tables, program.batch("table", [(bytes(c + s),) for c, s in tables])):
    want, code, place = np.zeros((65536, 2), np.uint8), 0, 0
    for length, n in enumerate(counts, 1):
        for symbol in symbols[place:place + n]:
            want[code << 16 - length:code + 1 << 16 - length] = length, symbol
            code += 1
        place += n
        code <<= 1
    assert STATUS[status] == "Ok" and got == want.tobytes(), counts
bad = {bytes([3] + [0] * 15) + b"abc": "ErrInvalidHuffmanTable", bytes([1, 3] + [0] * 14) + b"abcd": "ErrInvalidHuffmanTable", bytes([2, 1] + [0] * 14) + b"abc": "ErrInvalidHuffmanTable",
       bytes([0] * 7 + [200, 200] + [0] * 7) + bytes(400): "ErrInvalidHuffmanTable", bytes([0, 2] + [0] * 14) + b"a": "ErrInvalidHuffmanTable", bytes(15): "ErrTruncatedData", bytes([0, 4] + [0] * 14) + b"abcd": "Ok"}
for (data, want), (status, *_) in zip(bad.items(), program.batch("table", [(d,) for d in bad])):
    assert STATUS[status] == want, (data[:16], STATUS[status], want)

cases, wants = [], []
for i in range(400):
    data = rng.integers(0, 256, rng.integers(0, 90), np.uint8).tobytes() if i % 2 else rng.choice([0, 255, 17], rng.integers(0, 90), p=[0.2, 0.5, 0.3]).astype(np.uint8).tobytes()
    n = i % 16 + 1
    end = [b"", b"\xff\xd9more", b"\xff", b"\xff\xd0"][i % 4]
    cases.append((n, data.replace(b"\xff", b"\xff\0") + end))
    bits = np.unpackbits(np.frombuffer(data, np.uint8))
    wants.append(bits[:len(bits) // n * n].tobytes())
for case, want, (at, *_, got) in zip(cases, wants, program.batch("bits", cases, both=True)):
    assert got == want, case
program.prove(domains="interval")
print(f"WP-17 PASS: {len(blocks)} blocks, {len(tables)} tables and {len(cases)} scans")
