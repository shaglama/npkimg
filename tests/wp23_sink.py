#!/usr/bin/env python3
"""What the row sink does with an image on its way into a surface (parts of AT-IMG-14, AT-IMG-17 and AT-IMG-18): all eight
Exif orientations in every pixel format, and the reduced sizes, next to a model in linear light."""

from fractions import Fraction
import struct
import sys

import images
from images import convert, decode, encode
from suite import PIXELS, ROOT
import numpy as np

sys.path.insert(0, str(ROOT / "tools"))
import gen_srgb_lut as lut

rng = np.random.default_rng(23)
TURNS = {1: lambda p: p, 2: lambda p: p[:, ::-1], 3: lambda p: p[::-1, ::-1], 4: lambda p: p[::-1], 5: lambda p: p.swapaxes(0, 1),
         6: lambda p: np.rot90(p, -1), 7: lambda p: np.rot90(p, 2).swapaxes(0, 1), 8: lambda p: np.rot90(p)}


def exif(orientation: int, order: str = "<", kind: int = 3, tag: int = 274, count: int = 1) -> bytes:
    value = struct.pack(order + ("HH" if kind == 3 else "I"), *([orientation, 0] if kind == 3 else [orientation]))
    entry = struct.pack(order + "HHI", tag, kind, 1) + value
    other = struct.pack(order + "HHI", 271, 2, 4) + b"npk\0"
    return {"<": b"II*\0", ">": b"MM\0*"}[order] + struct.pack(order + "IH", 8, 1 + count) + other + entry * count + bytes(4)


def with_exif(png: bytes, data: bytes) -> bytes:
    import zlib
    chunk = b"eXIf" + data
    return png[:33] + struct.pack(">I", len(data)) + chunk + struct.pack(">I", zlib.crc32(chunk)) + png[33:]


def png_of(px: np.ndarray) -> bytes:
    return encode("Png", [px], "Rgba16Unorm" if px.dtype == np.uint16 else "Rgba8Srgb", 1)[0]


# --- Orientation. A picture that is not square, of 8 and of 16 bits
for px in rng.integers(0, 256, (5, 7, 4), np.uint8), rng.integers(0, 65536, (6, 3, 4)).astype(np.uint16):
    file = png_of(px)
    for out in PIXELS:
        [straight] = decode("Png", [file], out)
        turned = decode("Png", [with_exif(file, exif(o, order)) for o in TURNS for order in "<>"], out)
        for i, got in enumerate(turned):
            assert got.status == "Ok" and (got.pixels == TURNS[i // 2 + 1](straight.pixels)).all(), (out, i // 2 + 1)
    left = decode("Png", [with_exif(file, exif(6))], upright=False)[0]
    assert (left.pixels == decode("Png", [file])[0].pixels).all()
file = png_of(rng.integers(0, 256, (5, 7, 4), np.uint8))
[plain] = decode("Png", [file])
harmless = [exif(0), exif(9), exif(65535), exif(6)[:21], exif(6)[:9], b"", b"II*\0\xff\xff\xff\xff", b"II*\0\xff\xff\xff\x7f", exif(6, tag=275), exif(6, count=0),
            b"XX" + exif(6)[2:], b"II+\0" + exif(6)[4:], exif(6, kind=2), b"II*\0\x08\0\0\0\xff\xff" + bytes(50)]
for data, got in zip(harmless, decode("Png", [with_exif(file, d) for d in harmless])):
    assert got.status == "Ok" and (got.pixels == plain.pixels).all(), data
for data in exif(6, kind=4), exif(6, ">", 4), b"Exif\0\0" + exif(6, ">"):
    assert (decode("Png", [with_exif(file, data)])[0].pixels == np.rot90(plain.pixels, -1)).all()

# --- Reduction, in linear light and with coverage taken into account
CURVE = np.array([round(lut.linear(Fraction(v, 255))) for v in range(256)])
checker = np.zeros((64, 64, 4), np.uint8)
checker[..., :3] = ((np.indices((64, 64)).sum(0) % 2) * 255)[..., None]
checker[..., 3] = 255
[half] = decode("Png", [png_of(checker)], reduce=1)
assert half.pixels.shape == (32, 32, 4) and (half.pixels == [188, 188, 188, 255]).all(), "the mean of black and white is 188, not 128"


def reduced(px: np.ndarray, shift: int) -> np.ndarray:
    """The means of the blocks as premultiplied light, 65536 being one."""
    a = px[..., 3:].astype(float) / 255
    light = np.concatenate([CURVE[px[..., :3]] * a, a * 65536], -1)
    cell = 1 << shift
    return np.array([[light[y:y + cell, x:x + cell].mean((0, 1)) for x in range(0, px.shape[1], cell)] for y in range(0, px.shape[0], cell)])


for w, h in (1, 1), (8, 8), (13, 9), (3, 30), (41, 17):
    px = rng.integers(0, 256, (h, w, 4), np.uint8)
    file = png_of(px)
    for shift in 1, 2, 3:
        want = reduced(px, shift)
        [got] = decode("Png", [file], "RgbaQ16Linear", shift)
        assert got.pixels.shape == want.shape and np.abs(got.pixels - want).max() <= 1.5, (w, h, shift, np.abs(got.pixels - want).max())
        light = convert(got.pixels, "RgbaQ16Linear", "Rgba8Srgb").pixels
        assert (decode("Png", [file], "Rgba8Srgb", shift)[0].pixels == light).all()
        for o in 6, 3:
            [turned] = decode("Png", [with_exif(file, exif(o))], "Bgra8Premul", shift)
            assert (turned.pixels == TURNS[o](convert(light, "Rgba8Srgb", "Bgra8Premul").pixels)).all()
wide = rng.integers(0, 65536, (9, 13, 4)).astype(np.uint16)
[got] = decode("Png", [png_of(wide)], "Rgba16Unorm", 1)
[eight] = decode("Png", [png_of(wide)], "Rgba8Srgb", 1)
assert np.abs(got.pixels.astype(int) / 257 - eight.pixels).max() <= 1

# A constant colour stays what it is, and the full size is never allocated: 4096 x 4096 pixels under a quota of 16 MiB.
flat = np.full((40, 40, 4), [200, 30, 90, 255], np.uint8)
for shift in 1, 2, 3:
    assert (decode("Png", [png_of(flat)], reduce=shift)[0].pixels == flat[0, 0]).all()
large = np.zeros((4096, 4096, 4), np.uint8)
large[..., 0] = np.arange(4096) // 16
large[..., 1] = np.arange(4096)[:, None] // 16
large[..., 3] = 255
file = png_of(large)
[got] = decode("Png", [file], "Bgra8Premul", 2, quota=16 << 20)
assert got.status == "Ok" and got.pixels.shape == (1024, 1024, 4) and (got.pixels[..., [2, 1, 0, 3]] == large[::4, ::4]).all()
assert decode("Png", [file], "Bgra8Premul", 0, quota=16 << 20)[0].status == "ErrQuotaExceeded"

# --- import_raw between all formats, with a gap between the rows
for source in PIXELS:
    kind = images.KIND.get(source, np.uint8)
    top = 65537 if source == "RgbaQ16Linear" else np.iinfo(kind).max + 1
    px = rng.integers(0, top, (6, 9, images.DEPTH[source])).astype(kind)
    px[..., :3] = np.minimum(px[..., :3], px[..., -1:]) if source.endswith(("Premul", "Linear")) else px[..., :3]
    for out in PIXELS:
        got = convert(px, source, out, gap=5)
        assert got.status == "Ok" and got.pixels.shape == (6, 9, images.DEPTH[out])
        if source == out:
            assert (got.pixels == px).all(), source
        elif {source, out} != {"Rgba16Unorm", "RgbaQ16Linear"}:
            assert (got.pixels == convert(convert(px, source, "Rgba8Srgb").pixels, "Rgba8Srgb", out).pixels).all(), (source, out)
print("sink PASS: eight orientations and three reductions in all formats")
