#!/usr/bin/env python3
"""WP-11: ICO and CUR (AT-IMG-08). Files written here have entries of every depth as bitmaps and as PNG files, with and
without alpha and masks, at every size up to 256. The entry that is asked for is found, and hotspots are kept."""

import io
import struct

from images import WARN, decode, probe
from pngfile import png
import numpy as np
import PIL.Image

rng = np.random.default_rng(11)


def packed(values: np.ndarray, bits: int) -> bytes:
    """Rows of a bitmap: the bottom one first, each filled up to 32 bits."""
    rows = b""
    for row in values[::-1]:
        data = np.packbits((row[:, None] >> np.arange(bits - 1, -1, -1) & 1).astype(np.uint8).ravel()).tobytes() if bits < 24 else row.astype(np.uint8).tobytes()
        rows += data + bytes(-len(data) % 4)
    return rows


def bitmap(w: int, h: int, bits: int, alpha: str = "", mask: bool = True) -> tuple[bytes, np.ndarray]:
    """An entry and what it should look like. `alpha` of 32 bits is "used", "zero" or, for the rest, nothing."""
    hidden = rng.integers(0, 2, (h, w))
    palette = b""
    if bits <= 8:
        colors = rng.integers(0, 256, (1 << bits, 3))
        index = rng.integers(0, 1 << bits, (h, w))
        palette = np.concatenate([colors[:, ::-1], np.zeros((1 << bits, 1), int)], 1).astype(np.uint8).tobytes()
        body, rgb = packed(index, bits), colors[index]
    else:
        px = rng.integers(0, 256, (h, w, bits // 8))
        if bits == 32 and alpha == "zero":
            px[..., 3] = 0
        body, rgb = packed(px, bits), px[..., 2::-1]
    a = px[..., 3] if alpha == "used" else np.where(hidden, 0, 255) if mask else np.full((h, w), 255)
    head = struct.pack("<IiiHHIIiiII", 40, w, 2 * h, 1, bits, 0, 0, 0, 0, 0, 0)
    return head + palette + body + (packed(hidden, 1) if mask else b""), np.concatenate([rgb, a[..., None]], -1).astype(np.uint8)


def icon(entries: list[tuple], cursor: bool = False, gap: int = 0) -> bytes:
    """An entry is (data, w, h, bits or x_hot, y_hot)."""
    at = 6 + 16 * len(entries) + gap
    out, body = struct.pack("<HHH", 0, 2 if cursor else 1, len(entries)), b""
    for data, w, h, a, b in entries:
        out += struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0, a if cursor else 1, b if cursor else a, len(data), at + len(body))
        body += data
    return out + bytes(gap) + body


files, wants, used = [], [], []
for size in 1, 7, 16, 24, 31, 32, 33, 48, 256:
    for bits, alpha, mask in (1, "", True), (4, "", True), (8, "", True), (24, "", True), (32, "used", True), (32, "zero", True), (32, "used", False), (24, "", False), (8, "", False):
        w, h = size, size if size != 24 else 17
        data, px = bitmap(w, h, bits, alpha, mask)
        used += [len(files)] * (alpha == "used" and mask)
        files.append(icon([(data, w, h, bits, 0)]))
        wants.append(px)
for size, kind, depth in (16, 6, 8), (256, 6, 8), (40, 2, 8), (300, 6, 8), (20, 6, 16):
    stored = rng.integers(0, 1 << depth, (size, size, 4 if kind == 6 else 3))
    files.append(icon([(png(stored, kind, depth, False), size, size, 32, 0)]))
    eight = (stored + 128) // 257 if depth == 16 else stored
    wants.append(eight if kind == 6 else np.concatenate([eight, np.full((size, size, 1), 255)], -1))
for name in "Ico", "Unknown":
    for i, (got, want) in enumerate(zip(decode(name, files), wants)):
        assert got.status == "Ok" and not got.warnings and got.pixels.shape == want.shape and (got.pixels == want).all(), (i, got[:4])
for i in used:                  # Pillow agrees, but shows nothing where all alpha is 0 and the mask counts
    assert (np.asarray(PIL.Image.open(io.BytesIO(files[i])).convert("RGBA")) == wants[i]).all()

# --- The choice of an entry
entries = {}
for size, bits in (16, 4), (16, 32), (16, 8), (32, 8), (48, 24), (48, 32), (64, 1):
    data, px = bitmap(size, size, bits, "used" if bits == 32 else "")
    entries[size, bits] = (data, size, size, bits, 0), px
order = [entries[k] for k in ((48, 24), (16, 4), (64, 1), (16, 32), (32, 8), (16, 8), (48, 32))]
many = icon([e for e, _ in order], gap=5)
for target, best in (0, (64, 1)), (1, (16, 32)), (16, (16, 32)), (17, (32, 8)), (32, (32, 8)), (33, (48, 32)), (48, (48, 32)), (64, (64, 1)), (65, (64, 1)), (9999, (64, 1)):
    [got] = decode("Ico", [many], icon=target)
    assert got.width == best[0] and (got.pixels == entries[best][1]).all(), (target, got[:4])

# --- Cursors
data, px = bitmap(32, 20, 32, "used")
picture = png(rng.integers(0, 256, (24, 24, 4)), 6, 8, False)
for (body, w, h), (x, y), want in ((data, 32, 20), (31, 19), (31, 19)), ((data, 32, 20), (0, 0), (0, 0)), ((data, 32, 20), (5, 9), (5, 9)), ((data, 32, 20), (32, 0), None), \
        ((data, 32, 20), (0, 20), None), ((data, 32, 20), (65535, 65535), None), ((picture, 24, 24), (12, 3), (12, 3)):
    for name in "Cur", "Unknown":
        [got] = decode(name, [icon([(body, w, h, x, y)], cursor=True)])
        assert got.status == "Ok" and got.hotspot == (want or (0, 0)) and got.warnings == (0 if want else WARN["hotspot"]), (x, y, got[:4], got.hotspot)
[half] = decode("Cur", [icon([(data, 32, 20, 11, 8)], cursor=True)], reduce=1)
assert half.hotspot == (5, 4) and (half.width, half.height) == (16, 10)

# --- Damage
one = icon([(data, 32, 20, 32, 0)])
head = one[:6]
bad = {"no entries": (struct.pack("<HHH", 0, 1, 0) + bytes(40), "ErrInvalidHeader"), "65535 entries": (struct.pack("<HHH", 0, 1, 65535) + one[6:] * 9, "ErrInvalidHeader"),
       "kind 3": (struct.pack("<HHH", 0, 3, 1) + one[6:], "ErrInvalidHeader"), "beyond the end": (one[:14] + struct.pack("<II", len(data), 10**9) + one[22:], "ErrTruncatedData"),
       "longer than the file": (one[:14] + struct.pack("<II", 2**32 - 1, 22) + one[22:], "ErrTruncatedData"), "in the directory": (one[:14] + struct.pack("<II", len(data), 2) + one[22:], "ErrInvalidHeader"),
       "too short": (one[:14] + struct.pack("<II", 8, 22) + one[22:], "ErrInvalidHeader"), "nonsense": (one[:22] + bytes(len(data)), "ErrUnsupportedFormat")}
for (name, (_, want)), got in zip(bad.items(), decode("Ico", [f for f, _ in bad.values()])):
    assert got.status == want, (name, got.status, want)
good, picture = bitmap(16, 16, 8)
mixed = icon([(bytes(50), 200, 200, 32, 0), (good, 16, 16, 8, 0)])
assert (decode("Ico", [mixed])[0].pixels == picture).all(), "an entry that can't be used doesn't spoil the others"
overlapping = head[:4] + struct.pack("<H", 256) + one[6:14] * 0 + b"".join(struct.pack("<BBBBHHII", 32, 20, 0, 0, 1, 32, len(data), 6 + 16 * 256) for _ in range(256)) + data
assert (decode("Ico", [overlapping])[0].pixels == px).all()
cut = decode("Ico", [one[:n] for n in range(len(one))])
assert {g.status for g in cut[:22]} == {"ErrTruncatedHeader"} and {g.status for g in cut[22:]} == {"ErrTruncatedData"}, {g.status for g in cut[22:]}
assert probe([one])[0] == ("Ok", "Ico", 32, 20, 8, 4, True, False) and probe([one[:22]])[0][:4] == ("Ok", "Ico", 32, 20)
assert probe([bad["no entries"][0]])[0][:2] == ("ErrUnknownFormat", "Unknown")
print(f"WP-11 PASS: {len(files)} icons of every depth and size, the choice among entries, hotspots and damage")
