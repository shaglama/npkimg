#!/usr/bin/env python3
"""WP-08: Netpbm and TGA (AT-IMG-06). The files are written here, so the samples are known: every kind, depth and origin,
raw and run-length coded. What is encoded is read by the readers of this script and by Pillow."""

import io
import itertools
import struct

import images
from images import decode, encode
import numpy as np
import PIL.Image

rng = np.random.default_rng(8)
FULL = 255


def rgba(px: np.ndarray, top: int) -> np.ndarray:
    """Samples of 1 to 4 channels as RGBA of the same width."""
    n = px.shape[2]
    grey = px[..., [0, 0, 0]] if n < 3 else px[..., :3]
    alpha = px[..., n - 1:] if n in (2, 4) else np.full_like(px[..., :1], top)
    return np.concatenate([grey, alpha], 2)


def scaled(px: np.ndarray, maxval: int, top: int) -> np.ndarray:
    return (px.astype(np.int64) * top + maxval // 2) // maxval


# --- Netpbm: each kind at many sizes and maxvals, with comments and odd white space in the header
files, wants, tops = [], [], []
for kind, depth in (1, 1), (2, 1), (3, 3), (4, 1), (5, 1), (6, 3), (7, 1), (7, 2), (7, 3), (7, 4):
    for w, h, maxval in (1, 1, 1), (7, 3, 1), (8, 2, 255), (13, 5, 100), (9, 4, 256), (5, 6, 65535), (3, 3, 1000):
        if kind in (1, 4):
            maxval = 1
        px = rng.integers(0, maxval + 1, (h, w, depth))
        px.flat[0], px.flat[-1] = 0, maxval
        stored = 1 - px if kind in (1, 4) else px
        if kind == 7:
            head = f"P7\n# a comment\nWIDTH {w}\nHEIGHT {h}\nDEPTH {depth}\nMAXVAL {maxval}\nTUPLTYPE ANY THING\nENDHDR\n"
        else:
            head = f"P{kind}\n#one comment\n{w} \t{h}\n" + {1: "# another\n", 4: ""}.get(kind, f"# another\n{maxval}\n")
        if kind == 4:
            data = np.packbits(stored[..., 0].astype(np.uint8), axis=1).tobytes()
        elif kind == 1:
            data = "".join(map(str, stored.flat)).encode() if w % 2 else b"\n".join(b" ".join(b"%d" % v for v in row) for row in stored[..., 0])
        elif kind < 4:
            data = b"\n".join(b"%d" % v for v in stored.flat) + b"\n"
        else:
            data = stored.astype(">u2" if maxval > 255 else np.uint8).tobytes()
        files.append(head.encode() + data)
        tops.append(65535 if maxval > 255 else 255)
        wants.append(rgba(scaled(px, maxval, tops[-1]), tops[-1]))
for out in "Rgba8Srgb", "Rgba16Unorm":
    for file, got, want, top in zip(files, decode("Netpbm", files, out), wants, tops):
        if out == "Rgba16Unorm":
            want = want if top == 65535 else want * 257
        elif top == 65535:
            want = (want + 128) // 257
        assert got.status == "Ok" and not got.warnings and (got.pixels == want).all(), (out, got[:4], file[:60])
# A 16-bit file whose samples would run over a buffer of bytes (CVE-2021-42716), cut short at every length.
wide = b"P5 6 4 65535\n" + rng.integers(0, 65536, 24).astype(">u2").tobytes()
cut = decode("Netpbm", [wide[:n] for n in range(len(wide))])
assert {g.status for g in cut[:13]} <= {"ErrTruncatedHeader", "ErrUnknownFormat", "ErrInvalidHeader"} and {g.status for g in cut[13:]} == {"ErrTruncatedData"}
bad = {b"P5 2 1 100\n\x05\x65": "ErrCorruptData", b"P2 2 1 100\n5 101": "ErrCorruptData", b"P2 2 1 100\n5 x": "ErrCorruptData", b"P2 2 1 9\n5": "ErrTruncatedData",
       b"P1 2 1\n2 0": "ErrCorruptData", b"P5 0 1 9\n": "ErrInvalidDimensions", b"P5 1 1 0\n\0": "ErrInvalidHeader", b"P5 1 1 65536\n\0\0": "ErrInvalidHeader",
       b"P8 1 1 1\n\0": "ErrUnknownFormat", b"P51 1 1 \0": "ErrUnknownFormat", b"P5 -1 1 1\n\0": "ErrInvalidHeader", b"P6 99999999999 1 1\n": "ErrInvalidHeader",
       b"P7\nWIDTH 1\nHEIGHT 1\nMAXVAL 1\nENDHDR\n\0": "ErrInvalidHeader", b"P7\nWIDTH 1\nHEIGHT 1\nDEPTH 5\nMAXVAL 1\nENDHDR\n\0": "ErrUnsupportedFormat",
       b"P7\nWIDTH 1\nHIGHT 1\n": "ErrInvalidHeader", b"P7\nWIDTH 1\nHEIGHT 1": "ErrTruncatedHeader", b"P6 20000 20000 255\n": "ErrInvalidDimensions"}
for (file, want), got in zip(bad.items(), decode("Netpbm", list(bad))):
    assert got.status == want, (file, got.status, want)


# --- TGA
def rle(pixels: list[bytes]) -> bytes:
    """Packets of random lengths that also run on into the next row."""
    out, i = b"", 0
    while i < len(pixels):
        n = min(int(rng.integers(1, 129)), len(pixels) - i)
        run = next((j for j in range(1, n) if pixels[i + j] != pixels[i]), n)
        if run > 1:
            out, i = out + bytes([127 + run]) + pixels[i], i + run
        else:
            out, i = out + bytes([n - 1]) + b"".join(pixels[i:i + n]), i + n
    return out


def tga(kind: int, bits: int, attributes: int, flags: int, w: int, h: int, stored: np.ndarray, palette=b"", first=0, count=0, entry=0, name=b"id") -> bytes:
    """`stored` has the rows of the finished image, a pixel's bytes in the last axis."""
    view = stored if flags & 32 else stored[::-1]
    view = view[:, ::-1] if flags & 16 else view
    pixels = [p.tobytes() for p in view.reshape(w * h, -1)]
    head = struct.pack("<BBBHHBHHHHBB", len(name), bool(count), kind, first, count, entry, 0, 0, w, h, bits, attributes | flags)
    return head + name + palette + (rle(pixels) if kind & 8 else b"".join(pixels))


def five(v: np.ndarray, attribute: bool) -> np.ndarray:
    c = np.stack([v >> 10 & 31, v >> 5 & 31, v & 31], -1)
    alpha = np.where(v >> 15, 255, 0) if attribute else np.full(v.shape, 255)
    return np.concatenate([(c * 255 + 15) // 31, alpha[..., None]], -1)


files, wants = [], []
for packed, flags, (w, h) in itertools.product((0, 8), (0, 16, 32, 48), ((1, 1), (5, 4), (150, 3))):
    few = rng.integers(0, 256, (6, 4), np.uint8)[rng.integers(0, 6, (h, w))]        # few colours, so there are runs
    for bits, attributes in (24, 0), (32, 8), (32, 0):
        files.append(tga(2 + packed, bits, attributes, flags, w, h, few[..., [2, 1, 0, 3][:bits // 8]]))
        wants.append(few if attributes else np.concatenate([few[..., :3], np.full((h, w, 1), 255)], -1))
    words = rng.integers(0, 65536, 5)[rng.integers(0, 5, (h, w))]
    for bits, attributes in (15, 0), (16, 0), (16, 1):
        files.append(tga(2 + packed, bits, attributes, flags, w, h, words.astype("<u2")[..., None].view(np.uint8).reshape(h, w, 2)))
        wants.append(five(words, bool(attributes)))
    files.append(tga(3 + packed, 8, 0, flags, w, h, few[..., :1]))
    wants.append(rgba(few[..., :1], 255))
    files.append(tga(3 + packed, 16, 8, flags, w, h, few[..., :2]))
    wants.append(rgba(few[..., :2], 255))
    index = rng.integers(3, 13, (h, w, 1), np.uint8)
    colors = rng.integers(0, 256, (10, 4), np.uint8)
    for entry in 24, 32:
        files.append(tga(1 + packed, 8, 0, flags, w, h, index, colors[:, [2, 1, 0, 3][:entry // 8]].tobytes(), 3, 10, entry))
        want = colors[index[..., 0] - 3].copy()
        want[..., 3] = want[..., 3] if entry == 32 else 255
        wants.append(want)
for file, got, want in zip(files, decode("Tga", files), wants):
    assert got.status == "Ok" and not got.warnings and (got.pixels == want).all(), (file[:18], got[:4])
    if file[2] & 7 == 2 and file[16] == 24:         # Pillow agrees, where it reads the file as this library does
        assert (np.asarray(PIL.Image.open(io.BytesIO(file)).convert("RGBA")) == want).all() or file[17] & 16

raw = tga(2, 24, 0, 32, 5, 4, rng.integers(0, 256, (4, 5, 3), np.uint8))
packed = tga(10, 24, 0, 32, 5, 4, np.zeros((4, 5, 3), np.uint8))
for file in raw, packed:
    got = decode("Tga", [file[:n] for n in range(len(file))])
    assert {g.status for g in got[:20]} == {"ErrTruncatedHeader"} and {g.status for g in got[20:]} == {"ErrTruncatedData"}
beyond = packed[:20] + bytes([255]) + b"abc"        # 128 pixels for an image of 20
short = tga(1, 8, 0, 32, 2, 1, np.array([[[0], [5]]], np.uint8), b"abcdef", 0, 2, 24)
got = decode("Tga", [beyond, short, raw[:16] + b"\x07" + raw[17:], raw[:2] + b"\x04" + raw[3:], raw[:12] + bytes(2) + raw[14:], raw[:17] + b"\xc0" + raw[18:]])
assert [g.status for g in got] == ["ErrCorruptData", "Ok", "ErrInvalidHeader", "ErrInvalidHeader", "ErrInvalidDimensions", "ErrUnsupportedFormat"]
assert got[1].warnings == images.WARN["index"] and got[1].pixels[0, 1].tolist() == [0, 0, 0, 255]


# --- Encoding: every format back through the decoder, and through Pillow
def pam(file: bytes) -> np.ndarray:
    """The reader of this script for P5, P6 and P7."""
    head, words = b"", {}
    if file[:2] == b"P7":
        head, _, data = file.partition(b"ENDHDR\n")
        words = {line.split()[0]: line.split()[1] for line in head.decode().splitlines()[1:]}
        w, h, depth, top = (int(words[k]) for k in ("WIDTH", "HEIGHT", "DEPTH", "MAXVAL"))
        assert words["TUPLTYPE"] == {2: "GRAYSCALE_ALPHA", 4: "RGB_ALPHA"}[depth]
    else:
        magic, size, top, data = file.split(b"\n", 3)
        (w, h), depth, top = map(int, size.split()), 1 if magic == b"P5" else 3, int(top)
    kind = ">u2" if top > 255 else np.uint8
    assert len(data) == w * h * depth * np.dtype(kind).itemsize
    return np.frombuffer(data, kind).reshape(h, w, depth)


for source in images.PIXELS[:8]:
    kind, depth = images.KIND.get(source, np.uint8), images.DEPTH[source]
    pictures = [rng.integers(0, np.iinfo(kind).max + 1, (h, w, depth)).astype(kind) for w, h in ((1, 1), (6, 4), (131, 3))]
    pictures += [np.repeat(p, 5, axis=1) for p in pictures]
    if source.endswith("Premul"):
        pictures = [np.concatenate([np.minimum(p[..., :3], p[..., 3:]), p[..., 3:]], -1) for p in pictures]
    straight = [images.convert(p, source, "Rgba8Srgb").pixels for p in pictures]
    files = encode("Netpbm", pictures, source)
    for file, p, want in zip(files, pictures, straight):
        assert (pam(file) == (p if depth < 4 or source == "Rgba16Unorm" else want)).all(), source
    for got, want in zip(decode("Netpbm", files), straight):
        assert (got.pixels == want).all(), source
    for option in 0, 1:
        files = encode("Tga", pictures, source, option)
        for file, got, want in zip(files, decode("Tga", files), straight):
            want = want if source != "Rg8Unorm" else want
            assert (got.pixels == want).all(), (source, option)
            assert (np.asarray(PIL.Image.open(io.BytesIO(file)).convert("RGBA")) == want).all(), (source, option)
assert len(encode("Tga", [np.zeros((10, 1000, 4))], option=1)[0]) == 18 + 10 * 8 * 5
print("WP-08 PASS: Netpbm and TGA files give their samples back, and what is encoded here is read by others")
