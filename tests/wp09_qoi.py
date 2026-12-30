#!/usr/bin/env python3
"""WP-09: QOI (AT-IMG-07). The official test images decode to the pixels of their PNG twins, and encoding those gives the
same files again, byte for byte. Pictures that use every kind of chunk are compared with a port of the reference encoder.
(The Python module qoi, which decodes them here, has an encoder of its own since version 0.8.)"""

import struct

from corpora import corpus
from images import decode, encode
import numpy as np
import PIL.Image
import qoi

END = bytes(7) + b"\1"
rng = np.random.default_rng(9)

names = sorted((corpus("qoi") / "qoi_test_images").glob("*.qoi"))
assert len(names) == 8, names
files = [name.read_bytes() for name in names]
for name, file, got in zip(names, files, decode("Qoi", files)):
    want = np.asarray(PIL.Image.open(name.with_suffix(".png")).convert("RGBA"))
    assert got.status == "Ok" and (got.pixels == want).all(), name.name

twins, wants = {"Rgba8Srgb": [], "Rgb8Srgb": []}, {"Rgba8Srgb": [], "Rgb8Srgb": []}
for name, file in zip(names, files):
    if name.stem != "edgecase":         # made by hand: its alpha is not in the PNG file
        kind = "Rgba8Srgb" if file[12] == 4 else "Rgb8Srgb"
        twins[kind].append(np.asarray(PIL.Image.open(name.with_suffix(".png")).convert(kind[:-5].upper())))
        wants[kind].append(file)
for kind in twins:
    assert encode("Qoi", twins[kind], kind) == wants[kind], kind


def reference(px: np.ndarray) -> bytes:
    """qoi_encode of qoi.h, version 1.0."""
    h, w, channels = px.shape
    out = bytearray(b"qoif" + struct.pack(">IIBB", w, h, channels, 0))
    seen, last, run = [(0, 0, 0, 0)] * 64, (0, 0, 0, 255), 0
    for p in map(tuple, px.reshape(-1, channels).tolist()):
        p = p if channels == 4 else (*p, 255)
        if p == last:
            run += 1
            if run == 62:
                out.append(0xC0 | run - 1)
                run = 0
            continue
        if run:
            out.append(0xC0 | run - 1)
            run = 0
        slot = (p[0] * 3 + p[1] * 5 + p[2] * 7 + p[3] * 11) % 64
        if seen[slot] == p:
            out.append(slot)
        else:
            seen[slot] = p
            r, g, b = ((p[i] - last[i] + 128) % 256 - 128 for i in range(3))
            if p[3] != last[3]:
                out += bytes([0xFF, *p])
            elif all(-3 < d < 2 for d in (r, g, b)):
                out.append(0x40 | r + 2 << 4 | g + 2 << 2 | b + 2)
            elif -33 < g < 32 and -9 < (r - g + 128) % 256 - 128 < 8 and -9 < (b - g + 128) % 256 - 128 < 8:
                out += bytes([0x80 | g + 32, (r - g + 8) % 256 << 4 | (b - g + 8) % 256])
            else:
                out += bytes([0xFE, *p[:3]])
        last = p
    if run:
        out.append(0xC0 | run - 1)
    return bytes(out) + END


pictures = []
walk = rng.integers(-3, 4, (60, 400, 4)).cumsum(1).astype(np.uint8)                 # small differences, which wrap
wild = rng.integers(0, 256, (40, 90, 4)).astype(np.uint8)
few = wild[0, :5][rng.integers(0, 5, (70, 130))]                                   # indices and runs
flat = np.zeros((9, 777, 4), np.uint8) + np.array([0, 0, 0, 255], np.uint8)          # a run from the first pixel on
for p in (walk, wild, few, flat, flat[:1, :62], flat[:1, :63], flat[:1, :1], np.zeros((3, 5, 4), np.uint8)):
    pictures += [p, np.concatenate([p[..., :3], np.full_like(p[..., :1], 255)], -1)]
mine = encode("Qoi", pictures)
for p, file in zip(pictures, mine):
    assert file == reference(p), p.shape
rgb = [p[..., :3] for p in pictures]
three = encode("Qoi", rgb, "Rgb8Srgb")
for p, file in zip(rgb, three):
    assert file == reference(p), p.shape
for p, got, again in zip(pictures * 2, decode("Qoi", mine + three), mine + three):
    assert (got.pixels[..., :3] == p[..., :3]).all() and (got.pixels[..., 3] == (p[..., 3] if again[12] == 4 else 255)).all()
    assert (qoi.decode(again) == got.pixels[..., :again[12]]).all()

# Damaged files. Without its end marker, or with pixels missing, a file fails, wherever it is cut.
small = mine[2]
cut = decode("Qoi", [small[:n] for n in (*range(40), *range(len(small) - 40, len(small)))])
assert {g.status for g in cut[:14]} == {"ErrTruncatedHeader"} and {g.status for g in cut[14:]} <= {"ErrTruncatedData", "ErrCorruptData"}
head = b"qoif" + struct.pack(">IIBB", 3, 2, 4, 0)
bad = {head + b"\xc5" + END: "Ok", head + b"\xc5" + END[:-1] + b"\2": "ErrCorruptData", head + b"\xc6" + END: "ErrCorruptData", head + b"\xc4" + END: "ErrTruncatedData",
       head + b"\xc5\xc0" + END: "ErrCorruptData", head[:12] + b"\2\0\xc5" + END: "ErrInvalidHeader", head[:12] + b"\4\2\xc5" + END: "ErrInvalidHeader",
       b"qoif" + bytes(4) + head[8:] + b"\xc5" + END: "ErrInvalidDimensions", b"qoif" + b"\xff" * 8 + b"\4\0\xc5" + END: "ErrInvalidDimensions",
       b"qoif" + struct.pack(">IIBB", 16384, 4096, 4, 0) + END: "ErrQuotaExceeded"}
for (file, want), got in zip(bad.items(), decode("Qoi", list(bad))):
    assert got.status == want, (file[4:20], got.status, want)


def chunks(n: int) -> bytes:
    """Random chunks for exactly n pixels."""
    out = b""
    while n:
        tag = int(rng.integers(0, 256))
        run = (tag & 63) + 1 if 192 <= tag < 254 else 1
        if run <= n:
            out += bytes([tag]) + rng.integers(0, 256, {254: 3, 255: 4}.get(tag, int(128 <= tag < 192)), np.uint8).tobytes()
            n -= run
    return out


noise = [b"qoif" + struct.pack(">IIBB", 9, 7, 3 + i % 2, 0) + chunks(63) + END for i in range(3000)]


def unpack(file: bytes) -> np.ndarray:
    """qoi_decode of qoi.h, version 1.0, for a file with four channels."""
    w, h, channels = struct.unpack_from(">IIB", file, 4)
    seen, p, at, run, out = [(0, 0, 0, 0)] * 64, (0, 0, 0, 255), 14, 0, []
    for _ in range(w * h):
        if run:
            run -= 1
        else:
            tag, at = file[at], at + 1
            r, g, b, a = p
            if tag >= 0xFE:
                n = 3 if tag == 0xFE else 4
                p, at = (*file[at:at + n], *p[n:]), at + n
            elif tag < 0x40:
                p = seen[tag]
            elif tag < 0x80:
                p = ((r + (tag >> 4 & 3) - 2) % 256, (g + (tag >> 2 & 3) - 2) % 256, (b + (tag & 3) - 2) % 256, a)
            elif tag < 0xC0:
                more, at, dg = file[at], at + 1, (tag & 63) - 32
                p = ((r + dg + (more >> 4) - 8) % 256, (g + dg) % 256, (b + dg + (more & 15) - 8) % 256, a)
            else:
                run = tag & 63
            seen[(p[0] * 3 + p[1] * 5 + p[2] * 7 + p[3] * 11) % 64] = p
        out.append(p if channels == 4 else (*p[:3], 255))
    return np.array(out, np.uint8).reshape(h, w, 4)


for file, got in zip(noise, decode("Qoi", noise)):
    want = unpack(file)
    assert got.status == "Ok" and (got.pixels == want).all()
print(f"WP-09 PASS: {len(names)} official images decode, and encoding gives them back; {2 * len(pictures)} more pictures\n  and {len(noise)} files of random chunks agree with the reference")
