#!/usr/bin/env python3
"""WP-10: BMP (AT-IMG-08). bmpsuite's good files decode to what Pillow decodes, its questionable ones to the picture that
all of them show or to an error, and its bad ones to anything but a trap. Files written here cover every mask width, the
escapes of run lengths, and headers with extreme numbers."""

import io
import struct

from corpora import corpus
from images import WARN, decode
import numpy as np
import PIL.Image

rng = np.random.default_rng(10)
suite = corpus("bmpsuite") / "bmpsuite-2.8"


def pillow(file: bytes) -> np.ndarray:
    return np.asarray(PIL.Image.open(io.BytesIO(file)).convert("RGBA"))


def files_of(folder: str) -> dict[str, bytes]:
    return {path.stem: path.read_bytes() for path in sorted((suite / folder).glob("*.bmp"))}


good = files_of("g")
assert len(good) == 27
true = pillow(good["rgb24"])                    # what all files of the suite show
for (name, file), got in zip(good.items(), decode("Bmp", list(good.values()))):
    assert got.status == "Ok" and not got.warnings, (name, got[:4])
    want = pillow(file) if name != "rgb32bf" else true          # a layout of masks that Pillow doesn't know
    # Five and six bits: here to the nearest of 255 levels, in Pillow rounded down.
    assert np.abs(got.pixels.astype(int) - want).max() <= (1 if name.startswith("rgb16") else 0), name

questionable = files_of("q")
unsupported = {"pal1huffmsb", "rgb24jpeg", "rgb24png", "rgb24rle24", "rgba64"}
shown = dict(zip(questionable, decode("Bmp", list(questionable.values()))))
assert {name for name, got in shown.items() if got.status == "ErrUnsupportedFormat"} == unsupported
pal8, pal4 = pillow(good["pal8"]), pillow(good["pal4"])
for name, got in shown.items():
    if name in unsupported:
        continue
    assert got.status == "Ok", (name, got.status)
    px = got.pixels.astype(int)
    if "rle" in name:                           # pixels that the file leaves out have colour 0
        assert got.warnings == WARN["missing"], name
        whole = pal8 if name.startswith("pal8") else pal4
        same = (px == whole).all(-1)
        assert 0.5 < same.mean() < 1 and (px[~same] == px[~same][0]).all(), name
    elif name.startswith("pal8"):
        assert (px == pal8).all() and not got.warnings, name
    elif name.startswith("rgba"):               # the picture where it is opaque, as exactly as its bits allow
        solid = px[..., 3] == 255
        off = np.abs(px - true)[solid].max(-1)
        levels = {"rgba16-4444": 8, "rgba16-5551": 4, "rgba16-1924": 255, "rgba32-61754": 4}.get(name, 1)
        assert 0.94 < solid.mean() < 0.96 and (off <= levels).mean() > 0.998, name      # two bits of alpha round some pixels up
    elif name not in ("pal1p1", "pal2", "pal2color", "rgb24prof2"):         # few colours, or another picture
        levels = {"rgb16-231": 255, "rgb16-3103": 37, "rgb16faketrns": 4}.get(name, 1)
        assert np.abs(px - true).max() <= levels and (px[..., 3] == 255).all(), name
assert (shown["pal1p1"].pixels == pillow(questionable["pal1p1"])).all()

bad = files_of("b")
fails = {"badbitcount": "ErrUnsupportedFormat", "badwidth": "ErrInvalidDimensions", "reallybig": "ErrInvalidDimensions", "rletopdown": "ErrInvalidHeader",
         "shortfile": "ErrTruncatedData", **dict.fromkeys(("badrle", "badrle4", "badrle4bis", "badrle4ter", "badrlebis", "badrleter"), "ErrCorruptData")}
for name, got in zip(bad, decode("Bmp", list(bad.values()))):
    assert got.status == fails.get(name, "Ok"), (name, got.status)
    assert name != "pal8badindex" or got.warnings == WARN["index"]


def bmp(w: int, h: int, bits: int, packing: int, data: bytes, palette: bytes = b"", masks: tuple = (), used: int = 0) -> bytes:
    extra = struct.pack(f"<{len(masks)}I", *masks) + palette
    return (b"BM" + struct.pack("<IHHI", 54 + len(extra) + len(data), 0, 0, 54 + len(extra))
            + struct.pack("<IiiHHIIiiII", 40, w, h, 1, bits, packing, len(data), 0, 0, used, 0) + extra + data)


# Masks of every width, anywhere in the word, in any order.
files, wants = [], []
for width in (*range(1, 9), 10):
    for bits in 16, 32:
        if width * 3 > bits:
            continue
        shifts = np.sort(rng.choice(bits - 3 * width + 1, 3, replace=False) if bits - 3 * width >= 2 else [0, 0, 0]) + width * np.arange(3)
        shifts = rng.permutation(shifts)
        words = rng.integers(0, 1 << bits, (6, 8), np.uint64)
        top = (1 << width) - 1
        files.append(bmp(8, -6, bits, 3, words.astype(f"<u{bits // 8}").tobytes(), masks=[int(top << s) for s in shifts]))
        channels = [((words >> np.uint64(s) & np.uint64(top)).astype(int) * 255 + top // 2) // top for s in shifts]
        wants.append(np.stack([*channels, np.full((6, 8), 255)], -1))
assert len(files) == 14
for file, got, want in zip(files, decode("Bmp", files), wants):
    assert got.status == "Ok" and (got.pixels == want).all(), file[14:70]

gap = decode("Bmp", [bmp(1, 1, 16, 3, bytes(4), masks=(0b101, 2, 8))])[0]
assert gap.status == "ErrInvalidHeader"


# Run lengths, against an unpacker of this script. A program ends within the picture or leaves it.
def unpack(data: bytes, w: int, h: int, four: bool) -> np.ndarray | None:
    out, x, y, at = np.zeros((h, w), int), 0, 0, 0
    while True:
        n, v = data[at], data[at + 1]
        at += 2
        if n:
            run = [v >> 4, v & 15] * n if four else [v] * n
        elif v == 0:
            x, y = 0, y + 1
            continue
        elif v == 1:
            return out[::-1]
        elif v == 2:
            x, y, at = x + data[at], y + data[at + 1], at + 2
            if x > w or y >= h:
                return None
            continue
        else:
            size = (v + 1) // 2 if four else v
            raw, at, n = data[at:at + size], at + size + size % 2, v
            run = [c for b in raw for c in (b >> 4, b & 15)] if four else raw
        if y >= h or x + n > w:
            return None
        out[y, x:x + n] = list(run[:n])
        x += n


palette = rng.integers(0, 256, (256, 4), np.uint8)
files, wants = [], []
for i in range(4000):
    four, (w, h) = bool(i % 2), rng.integers(1, 30, 2).tolist()
    data, x, y = b"", 0, 0
    for _ in range(rng.integers(1, 40)):
        kind = rng.integers(0, 10)
        room = w - x + int(rng.random() < 0.02)         # now and then one too many
        if kind < 5 and room > 0:
            n = int(rng.integers(1, room + 1))
            data, x = data + bytes([n, rng.integers(0, 256)]), x + n
        elif kind < 7 and room > 2:
            n = int(rng.integers(3, room + 1))
            size = (n + 1) // 2 if four else n
            data, x = data + bytes([0, n]) + rng.integers(0, 256, size + size % 2, np.uint8).tobytes(), x + n
        elif kind == 7:
            dx, dy = int(rng.integers(0, max(1, w - x + 1))), int(rng.integers(0, 3))
            data, x, y = data + bytes([0, 2, dx, dy]), x + dx, y + dy
        else:
            data, x, y = data + b"\0\0", 0, y + 1
    data += b"\0\1"
    files.append(bmp(w, h, 4 if four else 8, 2 if four else 1, data, palette[:16 if four else 256].tobytes()))
    wants.append(unpack(data, w, h, four))
answers = decode("Bmp", files)
for file, got, want in zip(files, answers, wants):
    if want is None:
        assert got.status == "ErrCorruptData", got[:4]
    else:
        assert got.status == "Ok" and (got.pixels[..., :3] == palette[want][..., [2, 1, 0]]).all()
kinds = [got.status for got in answers]
assert min(kinds.count("Ok"), kinds.count("ErrCorruptData")) > 500

# Headers with extreme numbers, and a file cut at every length.
odd = {bmp(4, -2**31, 24, 0, bytes(99)): "ErrInvalidDimensions", bmp(4, 0, 24, 0, bytes(99)): "ErrInvalidDimensions", bmp(-4, 4, 24, 0, bytes(99)): "ErrInvalidDimensions",
       bmp(2**31 - 1, 2**31 - 1, 32, 0, b""): "ErrInvalidDimensions", bmp(4, 4, 8, 1, b"\0\2\xff\xff\4\4\0\1", bytes(1024)): "ErrCorruptData",
       bmp(4, 4, 4, 2, b"\0\2\5\0\0\1", bytes(64)): "ErrCorruptData", bmp(4, 4, 8, 1, b"\4\1\0\0", bytes(1024)): "ErrTruncatedData", bmp(4, 4, 8, 7, bytes(99)): "ErrUnsupportedFormat",
       bmp(4, 1, 8, 1, b"\4\1\0\0", bytes(1024)): "Ok", bmp(4, 1, 8, 0, bytes(4), b"", used=2**32 - 1): "Ok", bmp(16384, 4096, 1, 0, bytes(2048 * 4096), bytes(8)): "ErrQuotaExceeded"}
for (file, want), got in zip(odd.items(), decode("Bmp", list(odd))):
    assert got.status == want, (file[:54], got.status, want)
whole = bmp(3, 5, 8, 0, bytes(20), bytes(1024))
cut = [got.status for got in decode("Bmp", [whole[:n] for n in range(len(whole))])]
assert set(cut[:1078]) == {"ErrTruncatedHeader"} and set(cut[1078:]) == {"ErrTruncatedData"}
print(f"WP-10 PASS: {len(good)} good, {len(questionable)} questionable and {len(bad)} bad files of bmpsuite, {len(files)} run-length programs, masks of every width")
