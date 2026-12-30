#!/usr/bin/env python3
"""WP-23: images in another size (AT-IMG-17). The model works with 64-bit floating point on whole images: matrices of taps, applied to
premultiplied light. The library, in integers and row by row, is within one of it. What has to be exact is tested as such: constant
colours, symmetry, whole areas and the size that an image has already."""

import io
import subprocess
import sys

import images
from images import image, run
from suite import PIXELS, ROOT
import numpy as np
import PIL.Image

rng = np.random.default_rng(23)
FILTERS = {"Box": 0, "Bilinear": 1, "Mitchell": 2, "Lanczos3": 3}
assert subprocess.run([sys.executable, ROOT / "tools/gen_lanczos_lut.py", "--check"]).returncode == 0


def resample(jobs: list[tuple], both: bool = False) -> list:
    """(filter, picture, its format, format of the result, new width, new height), one filter for all"""
    cases = [(PIXELS.index(source), PIXELS.index(out), px.shape[1], px.shape[0], w, h, px.tobytes()) for _, px, source, out, w, h in jobs]
    found = [image(a, job[3]) for a, job in zip(run(["resample", jobs[0][0]], cases, both), jobs)]
    assert all(i.status == "Ok" for i in found), {i.status for i in found}
    return found


def kernel(name: str, x: np.ndarray) -> np.ndarray:
    x = np.abs(x)
    if name == "Bilinear":
        return np.maximum(0, 1 - x)
    if name == "Mitchell":
        return np.where(x < 1, 21 * x**3 - 36 * x**2 + 16, np.where(x < 2, -7 * x**3 + 36 * x**2 - 60 * x + 32, 0)) / 18
    return np.where(x < 3, np.sinc(x) * np.sinc(x / 3), 0)


def areas(n: int, to: int) -> np.ndarray:
    """to x n: how much of each sample lies under each new one"""
    a, b = np.arange(to)[:, None] * n / to, np.arange(n)[None]
    part = np.minimum(a + n / to, b + 1) - np.maximum(a, b)
    return np.maximum(0, part) / (n / to)


def taps(name: str, n: int, to: int) -> np.ndarray:
    if n == to:
        return np.eye(n)
    if name == "Box":
        return areas(n, to)
    if n > 8 * to:
        return taps(name, 4 * to, to) @ areas(n, 4 * to)
    wide = max(1, n / to)
    around = np.arange(-60, n + 60)
    w = kernel(name, (around + 0.5 - (np.arange(to)[:, None] + 0.5) * n / to) / wide)
    out = np.zeros((to, n))
    for k, j in enumerate(around):
        out[:, min(max(j, 0), n - 1)] += w[:, k]
    return out / out.sum(1, keepdims=True)


def decode(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def encode(v: np.ndarray) -> np.ndarray:
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * np.maximum(v, 1e-9) ** (1 / 2.4) - 0.055)


def model(name: str, px: np.ndarray, w: int, h: int, top: int = 255) -> np.ndarray:
    """Of straight RGBA"""
    a = px[..., 3:] / top
    light = np.concatenate([decode(px[..., :3] / top) * a, a], 2)
    out = np.einsum("yj,jic,xi->yxc", taps(name, px.shape[0], h), light, taps(name, px.shape[1], w), optimize=True)
    a = np.clip(out[..., 3:], 0, 1)
    color = np.clip(out[..., :3], 0, a) / np.maximum(a, 1e-9)
    return np.concatenate([encode(color), a], 2) * top


# --- Against the model: noise is the hardest picture that there is
SIZES = [(1, 1, 5, 7), (5, 7, 1, 1), (16, 9, 16, 5), (40, 30, 20, 15), (40, 30, 10, 60), (33, 21, 41, 26), (64, 48, 24, 18), (21, 34, 63, 51),
         (300, 200, 13, 11), (700, 3, 9, 3), (17, 500, 40, 30), (100, 100, 99, 101), (2, 2, 200, 3)]
for name in FILTERS:
    jobs = []
    for w, h, to_w, to_h in SIZES:
        px = rng.integers(0, 256, (h, w, 4), np.uint8)
        px[..., 3] |= rng.integers(0, 2, (h, w), np.uint8) * 255
        jobs.append((name, px, "Rgba8Srgb", "Rgba8Srgb", to_w, to_h))
    for job, got in zip(jobs, resample(jobs, both=True)):
        want = model(name, job[1], *job[4:])
        off = np.abs(got.pixels - want)
        solid = want[..., 3] > 24              # below, a colour has fewer steps than its 8 bits
        assert off[..., 3].max() <= 0.6 and off[..., :3][solid].max(initial=0) <= 1.05, (name, job[1].shape, job[4:], off[..., 3].max(), off[..., :3][solid].max())
    wide = rng.integers(0, 65536, (30, 40, 4), np.uint16)
    wide[..., 3] |= 32768
    got = resample([(name, wide, "Rgba16Unorm", "Rgba16Unorm", 25, 47)])[0].pixels
    want = model(name, wide, 25, 47, 65535)
    off = decode(got[..., :3] / 65535) * got[..., 3:] - decode(want[..., :3] / 65535) * want[..., 3:]
    assert np.abs(off).max() < 8 and np.abs(got - want)[..., 3].max() < 8, (name, np.abs(off).max())

# --- The mean of black and white is 188, not 128, and a filter has to be wide enough to see both
checker = np.zeros((256, 256, 4), np.uint8)
checker[..., :3] = ((np.indices((256, 256)).sum(0) % 2) * 255)[..., None]
checker[..., 3] = 255
for name in FILTERS:
    for got, side in zip(resample([(name, checker, "Rgba8Srgb", "Rgba8Srgb", s, s) for s in (128, 64, 100, 9)]), (128, 64, 100, 9)):
        inner = got.pixels[2:-2, 2:-2] if name != "Box" else got.pixels
        if name != "Box" or 256 % side == 0:
            assert np.abs(inner[..., :3].astype(int) - 188).max() <= (0 if name == "Box" else 1 if side < 100 else 30), (name, side, inner.min(), inner.max())

# --- A large one, for which the test program allows four megabytes besides the two images; and the smaller sizes that decoding gives
large = np.zeros((4096, 4096, 4), np.uint8)
large[..., 0], large[..., 1], large[..., 3] = np.arange(4096) // 16, np.arange(4096)[:, None] // 16, 255
[got] = resample([("Lanczos3", large, "Bgra8Premul", "Bgra8Premul", 1024, 1024)])
assert np.abs(got.pixels.astype(int) - large[2::4, 2::4]).max() <= 1
noise = rng.integers(0, 256, (48, 80, 4), np.uint8)
noise[..., 3] = 255
jpeg = io.BytesIO()
PIL.Image.fromarray(noise[..., :3]).save(jpeg, "JPEG", quality=95)
for kind, file in ("Png", images.encode("Png", [noise])[0]), ("Jpeg", jpeg.getvalue()):
    [full] = images.decode(kind, [file])
    for shift in 1, 2, 3:
        [small] = images.decode(kind, [file], reduce=shift)
        [got] = resample([("Box", full.pixels, "Rgba8Srgb", "Rgba8Srgb", 80 >> shift, 48 >> shift)])
        assert np.abs(small.pixels.astype(int) - got.pixels).max() <= 1, (kind, shift)

# --- One colour stays that colour, with every alpha
SCALES = 0.25, 0.5, 0.75, 1.25, 1.5, 2.0
for name in FILTERS:
    colors = [np.full((20, 24, 4), c, np.uint8) for c in ((255, 255, 255, 255), (0, 0, 0, 255), (1, 77, 254, 255), (9, 10, 11, 255), (200, 3, 128, 255))]
    for a in range(0, 255, 3 if name == "Lanczos3" else 17):
        colors.append(np.full((20, 24, 4), (*rng.integers(0, a + 1, 3), a), np.uint8))
    jobs = [(name, c, "Bgra8Premul", "Bgra8Premul", int(24 * s), int(20 * s)) for c in colors for s in SCALES]
    for job, got in zip(jobs, resample(jobs)):
        assert (got.pixels == job[1][0, 0]).all(), (name, job[1][0, 0], job[4:], got.pixels[0, 0])

# --- A picture that is its own mirror image stays that, and a mirrored one gives the mirrored result
for name in FILTERS:
    px = rng.integers(0, 256, (24, 40, 4), np.uint8)
    same = np.concatenate([px, px[:, ::-1]], 1)
    tall = np.concatenate([px, px[::-1]], 0)
    sizes = [(int(80 * s), 24) for s in SCALES] + [(79, 24), (33, 7), (81, 31)]
    for got in resample([(name, same, "Rgba8Srgb", "Rgba8Srgb", *s) for s in sizes]):
        assert (got.pixels == got.pixels[:, ::-1]).all(), name
    for got in resample([(name, tall, "Rgba8Srgb", "Rgba8Srgb", 40, h) for h in (12, 24, 36, 47, 60, 72, 96, 5)]):
        assert (got.pixels == got.pixels[::-1]).all(), name
    odd = rng.integers(0, 256, (23, 37, 4), np.uint8)
    one, two = resample([(name, p, "Rgba8Srgb", "Rgba8Srgb", 50, 31) for p in (odd, odd[::-1, ::-1])])
    assert (one.pixels == two.pixels[::-1, ::-1]).all(), name

# --- The size that it has, in every format; and formats of one kind of pixel in the sizes that they get
for f in PIXELS:
    kind, depth = (np.dtype("<u2"), 4) if f == "Rgba16Unorm" else (np.dtype("<i4"), 4) if f == "RgbaQ16Linear" else (np.dtype("u1"), {"R8Unorm": 1, "Rg8Unorm": 2, "Rgb8Srgb": 3}.get(f, 4))
    px = np.frombuffer(rng.bytes(13 * 9 * depth * kind.itemsize), kind).reshape(9, 13, depth)
    for name in FILTERS:
        assert (resample([(name, px, f, f, 13, 9)])[0].pixels == px).all(), (f, name)

mask = rng.integers(0, 256, (31, 45, 1), np.uint8)
grey = np.concatenate([np.full((31, 45, 3), 255, np.uint8), mask], 2)
for name in FILTERS:
    got = resample([(name, mask, "R8Unorm", "R8Unorm", 20, 44)])[0].pixels
    assert np.abs(got.astype(int) - resample([(name, grey, "Rgba8Srgb", "Rgba8Srgb", 20, 44)])[0].pixels[..., 3:]).max() == 0, "a mask is coverage and has no curve"
    shown = resample([(name, mask, "R8Unorm", "Rgba8Srgb", 20, 44)])[0].pixels
    assert (shown[..., :3] == got).all() and (shown[..., 3] == 255).all()

# --- Nothing of the colour of transparent pixels gets out
ghost = np.zeros((16, 16, 4), np.uint8)
ghost[:, :8], ghost[:, 8:] = (255, 0, 0, 0), (0, 0, 255, 255)
for name in FILTERS:
    for got in resample([(name, ghost, "Rgba8Srgb", "Rgba8Srgb", *s) for s in ((7, 7), (40, 40), (15, 16))]):
        assert (got.pixels[..., 0] == 0).all() and (got.pixels[..., 2][got.pixels[..., 3] > 0] >= 250).all(), name

# --- Mip levels are areas of the image itself
px = rng.integers(0, 256, (37, 90, 4), np.uint8)
px[..., 3] = 255
for level in range(8):
    w, h = max(1, 90 >> level), max(1, 37 >> level)
    got = image(run(["resample", "Mip"], [(PIXELS.index("Rgba8Srgb"), PIXELS.index("Rgba8Srgb"), 90, 37, level, 0, px.tobytes())], True)[0], "Rgba8Srgb")
    assert got.pixels.shape == (h, w, 4) and np.abs(got.pixels - model("Box", px, w, h)).max() <= 0.6, level
print("WP-23 PASS: images in other sizes, by four filters in linear light")
