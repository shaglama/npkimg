#!/usr/bin/env python3
"""WP-15 and WP-16: GIF (AT-IMG-12). Single images against Pillow; streams of an LZW encoder of this script, which fills the
whole table, clears late or never, and uses unusual code sizes; and animations against a compositor that follows the rules of
browsers, and against Pillow where it has the same rules."""

import io
import struct

from images import WARN, decode, play, probe
import numpy as np
import PIL.Image

rng = np.random.default_rng(15)


def lzw(pixels: list[int], size: int, clears: str = "full", end: bool = True) -> bytes:
    """`clears`: "full" clears when the table is full, "never" goes on with the full table, "late" clears some time after.
    The format has no code size of 1, and readers disagree on what its first new code does. Pillow's never get wider."""
    clear, bits, held, out = 1 << size, 0, 0, bytearray()

    def put(code: int, width: int) -> None:
        nonlocal bits, held
        held |= code << bits
        bits += width
        while bits >= 8:
            out.append(held & 255)
            held >>= 8
            bits -= 8

    table, following, width, since = {(i,): i for i in range(clear)}, clear + 2, size + 1, 0
    put(clear, width)
    string: tuple = ()
    for p in pixels:
        if (*string, p) in table and size > 1:
            string = (*string, p)
            continue
        if string:
            put(table[string], width)
        if size > 1 and string and following < 4096:
            table[(*string, p)] = following
            if following == 1 << width and width < 12:
                width += 1
            following += 1
        elif size > 1 and string:
            since += 1
            if clears == "full" or clears == "late" and since == 700:
                put(clear, width)
                table, following, width, since = {(i,): i for i in range(clear)}, clear + 2, size + 1, 0
        string = (p,)
    if string:
        put(table[string], width)
    if end:
        put(clear + 1, width)
    if bits:
        out.append(held)
    return bytes([size]) + bytes(out)


def blocks(data: bytes) -> bytes:
    return data[:1] + b"".join(bytes([len(data[i:i + 255])]) + data[i:i + 255] for i in range(1, len(data), 255)) + b"\0"


def laced(px: np.ndarray) -> np.ndarray:
    return np.concatenate([px[0::8], px[4::8], px[2::4], px[1::2]])


def image(px: np.ndarray, x: int = 0, y: int = 0, colors: np.ndarray | None = None, clear: int | None = None, disposal: int = 0, delay: int = 0,
          lace: bool = False, size: int = 8, control: bool = True, data: bytes | None = None, **how) -> bytes:
    h, w = px.shape
    out = struct.pack("<BBBBHBB", 33, 249, 4, disposal << 2 | (clear is not None), delay, clear or 0, 0) if control else b""
    out += struct.pack("<BHHHHB", 44, x, y, w, h, (128 | int(np.log2(len(colors))) - 1 if colors is not None else 0) | lace << 6)
    out += colors.astype(np.uint8).tobytes() if colors is not None else b""
    return out + (data if data is not None else blocks(lzw((laced(px) if lace else px).ravel().tolist(), size, **how)))


def gif(w: int, h: int, images: list[bytes], colors: np.ndarray | None = None, loops: int | None = None, end: bytes = b";", name: bytes = b"NETSCAPE2.0") -> bytes:
    out = b"GIF89a" + struct.pack("<HHBBB", w, h, 128 | int(np.log2(len(colors))) - 1 if colors is not None else 0, 0, 0)
    out += colors.astype(np.uint8).tobytes() if colors is not None else b""
    out += b"" if loops is None else b"\x21\xff\x0b" + name + struct.pack("<BBHB", 3, 1, loops, 0)
    return out + b"".join(images) + end


def shown(px: np.ndarray, colors: np.ndarray, clear: int | None = None) -> np.ndarray:
    """RGBA, all 0 where nothing is drawn."""
    out = np.zeros((*px.shape, 4), np.uint8)
    good = (px < len(colors)) & (px != (-1 if clear is None else clear))
    out[good] = np.concatenate([colors[px[good]], np.full((good.sum(), 1), 255)], 1)
    return out


# --- Single images from Pillow
files, wants = [], []
for w, h, n in (1, 1, 2), (7, 5, 4), (33, 9, 16), (64, 64, 256), (300, 200, 256), (17, 1, 3), (1, 40, 200):
    for interlace in 0, 1:
        for clear in None, 1:
            im = PIL.Image.fromarray(rng.integers(0, n, (h, w)).astype(np.uint8), "P")
            im.putpalette(rng.integers(0, 256, n * 3).astype(np.uint8).tobytes())
            file = io.BytesIO()
            im.save(file, "GIF", interlace=interlace, **({} if clear is None else {"transparency": clear}))
            files.append(file.getvalue())
            wants.append(np.asarray(PIL.Image.open(file).convert("RGBA")))
for got, want in zip(decode("Unknown", files), wants):
    seen = want[..., 3] > 0
    assert got.status == "Ok" and not got.warnings and (got.pixels[seen] == want[seen]).all() and not got.pixels[~seen].any()

# --- Streams of this script
colors = rng.integers(0, 256, (256, 3))
noise = rng.integers(0, 256, (150, 160))                        # fills the table several times over
soft = (np.indices((150, 160)).sum(0) // 5 + rng.integers(0, 3, (150, 160))) % 256
special = {}
for clears in "full", "never", "late":
    special[f"noise {clears}"] = gif(160, 150, [image(noise, clears=clears)], colors), shown(noise, colors), 0
    special[f"soft {clears}"] = gif(160, 150, [image(soft, clears=clears, lace=True)], colors), shown(soft, colors), 0
for size in range(1, 12):
    px = rng.integers(0, min(1 << size, 256), (40, 50))
    special[f"code size {size}"] = gif(50, 40, [image(px, size=size)], colors), shown(px, colors), 0
small, few = rng.integers(0, 16, (20, 30)), colors[:8]
special["an index beyond the palette"] = gif(30, 20, [image(small, size=4)], few), shown(small, few), WARN["index"]
special["no palette at all"] = gif(30, 20, [image(small, size=4)]), np.zeros((20, 30, 4)), WARN["index"]
special["its own palette"] = gif(30, 20, [image(small, size=4, colors=colors[100:116])], few), shown(small, colors[100:116]), 0
special["no end code"] = gif(160, 150, [image(noise, end=False)], colors), shown(noise, colors), 0
special["no trailer"] = gif(160, 150, [image(noise)], colors, end=b""), shown(noise, colors), 0
special["more pixels than fit"] = gif(160, 100, [image(noise[:100], data=blocks(lzw(noise.ravel().tolist(), 8)))], colors), shown(noise[:100], colors), WARN["trailing"]
half = noise.copy().ravel()
half[9000:] = 999
special["fewer pixels"] = gif(160, 150, [image(noise, data=blocks(lzw(noise.ravel()[:9000].tolist(), 8)))], colors), shown(half.reshape(noise.shape), colors), WARN["missing"]
special["no canvas size"] = gif(0, 0, [image(noise)], colors), shown(noise, colors), 0
special["a canvas too small"] = gif(5, 200, [image(noise)], colors), shown(noise, colors), 0
wide = np.zeros((60, 70, 4), np.uint8)
wide[25:, 40:] = shown(small, colors)[:35, :30] if small.shape[0] >= 35 else np.concatenate([shown(small, colors), np.zeros((15, 30, 4), np.uint8)])
special["an image in a corner"] = gif(70, 60, [image(small, 40, 25, size=4)], colors), wide, 0
edge = np.zeros((60, 70, 4), np.uint8)
edge[50:, 60:] = shown(small, colors)[:10, :10]
special["an image over the edge"] = gif(70, 60, [image(small, 60, 50, size=4)], colors), edge, 0
special["other extensions"] = gif(30, 20, [b"\x21\xfe\x05hello\x00", b"\x21\x01\x0c" + bytes(12) + b"\3abc\0", b"\0", image(small, size=4)], colors), shown(small, colors), 0
for (name, (file, want, warning)), got in zip(special.items(), decode("Gif", [v[0] for v in special.values()])):
    assert got.status == "Ok" and got.warnings == warning and got.pixels.shape == want.shape and (got.pixels == want).all(), (name, got[:4])
    if name.startswith("code size") or name.startswith("noise"):
        assert (np.asarray(PIL.Image.open(io.BytesIO(file)).convert("RGBA")) == want).all(), name
cut = gif(160, 150, [image(noise)], colors)
for got in decode("Gif", [cut[:n] for n in range(900, len(cut) - 3, 997)]):
    good = got.pixels[..., 3] > 0
    assert got.status == "Ok" and got.warnings == WARN["missing"] and (got.pixels[good] == shown(noise, colors)[good]).all() and 0 < good.sum() < good.size, (got[:4], good.sum())
bad = {b"GIF88a" + cut[6:]: "ErrUnknownFormat", gif(0, 0, [], colors): "ErrTruncatedHeader", gif(9, 9, [], colors): "ErrTruncatedData", gif(9, 9, [image(np.zeros((0, 5), int), data=b"\2\0")], colors): "Ok",
       gif(9, 9, [image(np.zeros((9, 9), int), data=b"\0\1\0\0")], colors): "ErrCorruptData", gif(9, 9, [image(np.zeros((9, 9), int), data=b"\x0c\2\0\0\0")], colors): "ErrCorruptData",
       gif(65535, 65535, [image(small, size=4)], colors): "ErrInvalidDimensions", gif(9, 9, [image(np.zeros((1, 1), int))[:8] + struct.pack("<BHHHHB", 44, 0, 0, 5, 65535, 0) + b"\2\1\0\0"], colors): "ErrInvalidDimensions"}
for (file, want), got in zip(bad.items(), decode("Gif", list(bad))):
    assert got.status == want, (file[:13], got.status, want)
print(f"{len(files)} images of Pillow and {len(special)} special streams decode")


# --- Animations
def composed(w: int, h: int, frames: list[dict], palette: np.ndarray) -> list[np.ndarray]:
    canvas, out = np.zeros((h, w, 4), np.uint8), []
    for i, f in enumerate(frames):
        px = shown(f["px"], palette if f["colors"] is None else f["colors"], f["clear"])
        part = px[:max(0, h - f["y"]), :max(0, w - f["x"])]
        spot, before = np.s_[f["y"]:f["y"] + part.shape[0], f["x"]:f["x"] + part.shape[1]], canvas.copy()
        canvas[spot] = np.where(part[..., 3:] > 0, part, canvas[spot])
        out.append(canvas.copy())
        if f["disposal"] == 2 or f["disposal"] == 3 and i == 0:
            canvas[spot] = 0
        elif f["disposal"] == 3:
            canvas = before
    return out


def some_frames(w: int, h: int, count: int, disposals: list[int], beyond: bool) -> list[dict]:
    out = []
    for i in range(count):
        fw, fh = (w, h) if i == 0 else rng.integers(1, (w + 1, h + 1)).tolist()
        x, y = (0, 0) if i == 0 else rng.integers(0, (w + 5, h + 5) if beyond else (w - fw + 1, h - fh + 1)).tolist()
        out.append({"px": rng.integers(0, 16, (fh, fw)), "x": x, "y": y, "colors": colors[32:48] if i % 4 == 3 else None, "clear": int(rng.integers(0, 16)) if i % 3 else None,
                    "disposal": int(rng.choice(disposals)), "delay": int(rng.integers(0, 70)), "lace": i % 5 == 2, "size": 4})
    return out


for trial in range(40):
    w, h = rng.integers(1, 40, 2).tolist()
    frames = some_frames(w, h, 15, [0, 1, 2, 3, 4, 7], True)
    file = gif(w, h, [image(**f) for f in frames], colors[:16], loops=trial, name=b"NETSCAPE2.0" if trial % 2 else b"ANIMEXTS1.0")
    want = composed(w, h, frames, colors[:16])
    [got] = play([file], rounds=2)
    assert (got.status, got.width, got.height, got.count, got.loops, len(got.frames)) == ("Ok", w, h, 15, trial, 30), got[:5]
    for i, f in enumerate(got.frames):
        assert (f.status, f.delay, f.last) == ("Ok", frames[i % 15]["delay"] * 10, i % 15 == 14) and (f.pixels == want[i % 15]).all(), (trial, i)
    assert (decode("Gif", [file])[0].pixels == want[0]).all() and probe([file])[0][-1]
for trial in range(10):
    w, h = rng.integers(5, 40, 2).tolist()
    file = gif(w, h, [image(**f) for f in some_frames(w, h, 8, [0, 1], False)], colors[:16])
    [got] = play([file])
    with PIL.Image.open(io.BytesIO(file)) as im:
        for i, f in enumerate(got.frames):
            im.seek(i)
            assert (np.asarray(im.convert("RGBA")) == f.pixels).all(), (trial, i)
assert got.loops == 1
frames = some_frames(40, 40, 400, [0, 1, 2, 3], True)
file = gif(40, 40, [image(**f) for f in frames], colors[:16])
[got] = play([file], "Bgra8Premul", quota=100_000)
assert len(got.frames) == 400 and got.frames[-1].last and play([file], most=399)[0].status == "ErrTooManyFrames"
[one] = play([files[0]])
assert (one.count, one.loops, len(one.frames)) == (1, 1, 1)
print("WP-15, WP-16 PASS: GIF images and animations")
