#!/usr/bin/env python3
"""WP-04 to WP-06: the sRGB tables, premultiplied and linear pixels, other primaries, and the colours of JPEG (AT-IMG-05).
Where a function has few enough inputs it gets every one, against a model of its own in numpy. No function has a
floating-point instruction."""

from fractions import Fraction
from pathlib import Path
import subprocess
import sys

from suite import PIXELS, ROOT, Program
import numpy as np

sys.path.insert(0, str(ROOT / "tools"))
import gen_srgb_lut as lut

subprocess.run([sys.executable, "-B", ROOT / "tools/gen_srgb_lut.py", "--check"], check=True)
program = Program(Path(__file__).with_suffix(".npk"))
for what in "to_srgb8", "premul", "narrow", "alpha":
    program.both(what)

rng = np.random.default_rng(5)
SIZE = dict(zip(PIXELS, (1, 2, 3, 4, 4, 4, 4, 8, 16)))
CURVE = np.array([float(lut.linear(Fraction(v, 255))) / 65536 for v in range(256)])         # the light of a code value


def light(v, top):
    v = np.asarray(v, float) / top
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def code(l):
    return np.where(l <= 0.0031308, l * 12.92, 1.055 * np.clip(l, 0, None) ** (1 / 2.4) - 0.055)


def premul(c, a):
    return ((2 * c.astype(int) * a + 255) // 510).astype(np.uint8)


def unpremul(c, a):
    return np.where(a == 0, 0, np.minimum(255, (c.astype(int) * 255 + a // 2) // np.maximum(a, 1))).astype(np.uint8)


def luma(px):
    return ((px[:, 0].astype(int) * 19595 + px[:, 1].astype(int) * 38470 + px[:, 2].astype(int) * 7471 + 32768) >> 16).astype(np.uint8)


def to8(raw: bytes, f: str) -> np.ndarray:
    """The model of row_to_rgba8 for the formats that have exact rules."""
    px = np.frombuffer(raw, np.uint8).reshape(-1, SIZE[f])
    full = np.full((len(px), 1), 255, np.uint8)
    if f == "R8Unorm":
        return np.hstack([px, px, px, full])
    if f == "Rg8Unorm":
        return px[:, [0, 0, 0, 1]]
    if f == "Rgb8Srgb":
        return np.hstack([px, full])
    if f == "Rgba16Unorm":
        return ((np.frombuffer(raw, "<u2").reshape(-1, 4).astype(int) + 128) // 257).astype(np.uint8)
    if f.startswith("Bgra8"):
        px = px[:, [2, 1, 0, 3]]
    if f.endswith("Premul"):
        a = px[:, 3:].astype(int)
        px = np.hstack([unpremul(px[:, :3], a), px[:, 3:]])
    return px


def from8(px: np.ndarray, f: str) -> bytes:
    a = px[:, 3:]
    if f == "R8Unorm":
        return luma(px).tobytes()
    if f == "Rg8Unorm":
        return np.stack([luma(px), px[:, 3]], 1).tobytes()
    if f == "Rgb8Srgb":
        return px[:, :3].tobytes()
    if f == "Rgba16Unorm":
        return (px.astype("<u2") * 257).tobytes()
    if f == "RgbaQ16Linear":
        k = np.rint(a / 255 * 65536).astype(np.int64)
        table = np.rint(CURVE * 65536).astype(np.int64)
        return np.hstack([(table[px[:, :3]] * k + 32768) >> 16, k]).astype("<i4").tobytes()
    if f.endswith("Premul"):
        px = np.hstack([premul(px[:, :3], a), a])
    if f.startswith("Bgra8"):
        px = px[:, [2, 1, 0, 3]]
    return px.tobytes()


# Every length up to 67 at every offset up to 15, which takes the vectors and what is left over apart, then many pixels.
cases8, wants8, cases_from, wants_from = [], [], [], []
for f, name in enumerate(PIXELS[:8]):
    for n, at in [(n, (n * 7 + f) % 16) for n in range(68)] + [(5, at) for at in range(16)] + [(70000, 3)]:
        raw = rng.integers(0, 256, at + n * SIZE[name], np.uint8).tobytes()
        cases8.append((n, f, at, (at * 5) % 16, raw))
        wants8.append(to8(raw[at:], name).tobytes())
for f, name in enumerate(PIXELS):
    for n, at in [(n, (n * 7 + f) % 16) for n in range(68)] + [(70000, 3)]:
        raw = rng.integers(0, 256, at + n * 4, np.uint8).tobytes()
        cases_from.append((n, f, at, (at * 5) % 16, raw))
        wants_from.append(from8(np.frombuffer(raw[at:], np.uint8).reshape(-1, 4), name))
for what, cases, wants in ("to8", cases8, wants8), ("from8", cases_from, wants_from):
    for case, (*_, got), want in zip(cases, program.batch(what, cases, both=True), wants):
        assert got == want, (what, PIXELS[case[1]], case[0], case[2])
print(f"rows: {len(cases8) + len(cases_from)} conversions equal the model")

# What goes through linear light comes back: exactly for 8 bits where coverage leaves the detail, closely for 16.
px = rng.integers(0, 256, (65536, 4), np.uint8)
px[:, 3] = rng.integers(128, 256, len(px))
[(*_, q)] = program.batch("from8", [(len(px), 8, px.tobytes())])
[(*_, back)] = program.batch("to8", [(len(px), 8, q)])
assert (np.abs(np.frombuffer(back, np.uint8).reshape(-1, 4).astype(int) - px) <= [[1, 1, 1, 0]]).all()
opaque = np.hstack([px[:, :3], np.full((len(px), 1), 255, np.uint8)])
[(*_, q)] = program.batch("from8", [(len(px), 8, opaque.tobytes())])
[(*_, back)] = program.batch("to8", [(len(px), 8, q)])
assert back == opaque.tobytes(), "an opaque pixel survives linear light"
wide = np.stack([np.arange(65536)] * 3 + [np.full(65536, 65535)], 1).astype("<u2")
[(*_, q)] = program.batch("linear16", [(65536, wide.tobytes())], both=True)
q = np.frombuffer(q, "<i4").reshape(-1, 4)
assert np.abs(q[:, 0] - light(np.arange(65536), 65535) * 65536).max() < 1.5 and (q[:, 3] == 65536).all()
[(*_, back)] = program.batch("back16", [(65536, q.tobytes())], both=True)
assert np.abs(np.frombuffer(back, "<u2").reshape(-1, 4).astype(int) - wide).max() <= 7
row = rng.integers(0, 65536, (99, 4)).astype("<u2")
for y in range(4):
    [(*_, got)] = program.batch("dither", [(99, y, row.tobytes())])
    bayer = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]])[y][np.arange(99) % 4]
    want = np.hstack([(row[:, :3].astype(int) * 255 + (bayer * 4096 + 2048)[:, None]) // 65535, (row[:, 3:].astype(int) + 128) // 257])
    assert got == want.astype(np.uint8).tobytes()

# Other primaries, against exact matrices and the curve itself.
tags = [(1, 13, 0, 1, 0), (1, 1, 0, 1, 0), (1, 6, 0, 1, 0), (1, 8, 0, 1, 1), (9, 13, 0, 1, 1), (9, 14, 0, 1, 1), (9, 8, 0, 1, 1), (12, 13, 0, 1, 1),
        (12, 15, 0, 1, 1), (9, 16, 0, 1, 2), (9, 18, 0, 1, 2), (1, 13, 1, 1, 2), (1, 13, 0, 0, 2), (5, 13, 0, 1, 2), (2, 2, 0, 1, 2)]
cube = np.stack(np.meshgrid(*[np.linspace(0, 255, 33).round()] * 3, indexing="ij"), -1).reshape(-1, 3).astype(np.uint8)
eight = np.hstack([cube, rng.integers(0, 256, (len(cube), 1), np.uint8)])
sixteen = rng.integers(0, 65536, (len(cube), 4)).astype("<u2")
for primaries, transfer, matrix, full, plan in tags:
    for what, px, top in ("move8", eight, 255), ("move16", sixteen, 65535):
        [(said, *_, got)] = program.batch(what, [(len(px), primaries, transfer, matrix, full, px.tobytes())], both=True)
        got = np.frombuffer(got, px.dtype).reshape(-1, 4)
        assert said == plan and (got[:, 3] == px[:, 3]).all()
        if plan != 1:
            assert (got == px).all()
            continue
        exact = lut.times(lut.inverse(lut.to_xyz("BT709")), lut.to_xyz({1: "BT709", 9: "BT2020", 12: "P3"}[primaries]))
        rgb = px[:, :3] / top if transfer == 8 else light(px[:, :3], top)
        want = code(np.clip(rgb @ np.array(exact, float).T, 0, 1)) * top
        # In the dark one unit of light is 13 of a 16-bit sample. Three such errors are a sixth of an 8-bit step.
        off = np.abs(got[:, :3] - want).max()
        assert off <= (1 if top == 255 else 40), (what, primaries, transfer, off)

# JPEG's colours: every triple there is, and a million with four components.
y, cb, cr = (a.ravel() for a in np.meshgrid(*[np.arange(256, dtype=np.uint8)] * 3, indexing="ij"))


def rgb_of(y, cb, cr):
    y, u, v = y.astype(int), cb.astype(int) - 128, cr.astype(int) - 128
    return np.clip(np.stack([y + ((91881 * v + 32768) >> 16), y + ((-22554 * u - 46802 * v + 32768) >> 16), y + ((116130 * u + 32768) >> 16)], 1), 0, 255)


[(*_, got)] = program.batch("ycbcr", [(len(y), y.tobytes() + cb.tobytes() + cr.tobytes())], both=True)
got = np.frombuffer(got, np.uint8).reshape(-1, 4)
assert (got[:, :3] == rgb_of(y, cb, cr)).all() and (got[:, 3] == 255).all()
four = rng.integers(0, 256, (4, 1_000_000), np.uint8)
for ycck in 0, 1:
    for inverted in 0, 1:
        [(*_, got)] = program.batch("cmyk", [(four.shape[1], ycck, inverted, four.tobytes())], both=True)
        ink = 255 - rgb_of(*four[:3]) if ycck else four[:3].T.astype(int)
        k = four[3].astype(int)
        if not inverted:
            ink, k = 255 - ink, 255 - k
        want = (2 * ink * k[:, None] + 255) // 510
        got = np.frombuffer(got, np.uint8).reshape(-1, 4)
        assert (got[:, :3] == want).all() and (got[:, 3] == 255).all(), (ycck, inverted)

program.no_floats()
program.prove("rows_harness", "wide_harness", "color_harness", domains="interval")
print("WP-04, WP-05, WP-06 PASS: tables, rows, primaries and JPEG colours equal their models, without floating point")
