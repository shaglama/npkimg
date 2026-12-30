#!/usr/bin/env python3
"""WP-14: animated PNG (AT-IMG-11). Files written here use every disposal and blending, frames of any size and place, every
kind of pixel, and a still image that is not a frame. Each frame is compared with a compositor that follows the
specification, and with Pillow where a pixel is either there or not. Damaged animations are shown as still images."""

import io
import struct
import zlib

from images import WARN, convert, decode, play, probe
from pngfile import build, chunks, png, rows_of
import numpy as np
import PIL.Image

rng = np.random.default_rng(14)
KEEP, CLEAR, RESTORE = 0, 1, 2


def animation(size: tuple[int, int], frames: list[tuple], kind: int, depth: int, still: np.ndarray | None = None, extra: list = [],
              laced: bool = False, plays: int = 0) -> list[tuple[bytes, bytes]]:
    """Chunks of a file. A frame is (samples, x, y, disposal, blend, delay as two numbers)."""
    w, h = size
    parts = [(b"IHDR", struct.pack(">IIBBBBB", w, h, depth, kind, 0, 0, laced)), *extra, (b"acTL", struct.pack(">II", len(frames), plays))]
    number = 0
    if still is not None:
        parts.append((b"IDAT", zlib.compress(rows_of(still, depth, laced))))
    for i, (px, x, y, disposal, blend, delay) in enumerate(frames):
        parts.append((b"fcTL", struct.pack(">IIIIIHHBB", number, px.shape[1], px.shape[0], x, y, *delay, disposal, blend)))
        number += 1
        data = zlib.compress(rows_of(px, depth, laced))
        if i == 0 and still is None:
            parts.append((b"IDAT", data))
            continue
        cut = int(rng.integers(0, len(data) + 1))
        for piece in (data[:cut], data[cut:]) if i % 2 else (data,):
            parts.append((b"fdAT", struct.pack(">I", number) + piece))
            number += 1
    return parts + [(b"IEND", b"")]


def composed(size: tuple[int, int], frames: list[tuple], rgba: list[np.ndarray], top: int) -> list[np.ndarray]:
    """The canvas after each frame, as section "APNG" of the specification has it."""
    w, h = size
    canvas, shown = np.zeros((h, w, 4), np.int64), []
    for i, ((_, x, y, disposal, blend, _), px) in enumerate(zip(frames, rgba)):
        spot = np.s_[y:y + px.shape[0], x:x + px.shape[1]]
        before, below, px = canvas.copy(), canvas[spot], px.astype(np.int64)
        if blend:
            fa, ba = px[..., 3:], below[..., 3:]
            u, v = fa * top, (top - fa) * ba
            s = np.maximum(u + v, 1)
            mixed = np.concatenate([(px[..., :3] * u + below[..., :3] * v + s // 2) // s, (u + v + top // 2) // top], -1)
            px = np.where(fa == 0, below, np.where(fa == top, px, mixed))
        canvas[spot] = px
        shown.append(canvas.copy())
        if disposal == CLEAR or disposal == RESTORE and i == 0:
            canvas[spot] = 0
        elif disposal == RESTORE:
            canvas = before
    return shown


def some_frames(size: tuple[int, int], count: int, n: int, top: int, solid: bool, still: bool) -> list[tuple]:
    w, h = size
    out = []
    for i in range(count):
        fw, fh = (w, h) if i == 0 and not still else (int(rng.integers(1, w + 1)), int(rng.integers(1, h + 1)))
        x, y = int(rng.integers(0, w - fw + 1)), int(rng.integers(0, h - fh + 1))
        px = rng.integers(0, top + 1, (fh, fw, n))
        if n in (2, 4):
            px[..., -1] = rng.choice([0, top], (fh, fw)) if solid else np.where(rng.random((fh, fw)) < 0.3, rng.choice([0, top], (fh, fw)), px[..., -1])
        out.append((px, x, y, i % 3 if count > 5 else int(rng.integers(0, 3)), i // 3 % 2, (int(rng.integers(0, 500)), int(rng.choice([0, 1, 7, 100, 1000])))))
    return out


def rgba_of(px: np.ndarray, top: int) -> np.ndarray:
    n = px.shape[2]
    return np.concatenate([px[..., [0, 0, 0]] if n < 3 else px[..., :3], px[..., n - 1:] if n in (2, 4) else np.full((*px.shape[:2], 1), top)], -1)


files, wants = [], []
for i in range(60):
    size = int(rng.integers(1, 25)), int(rng.integers(1, 25))
    kind, depth = [(6, 8), (6, 8), (6, 16), (4, 8), (4, 16), (2, 8), (0, 8), (3, 4)][i % 8]
    n, top, solid = {6: 4, 4: 2, 2: 3, 0: 1, 3: 1}[kind], (1 << depth) - 1, i % 2 == 0
    still = rng.integers(0, top + 1, (size[1], size[0], n)) if i % 5 == 0 else None
    frames = some_frames(size, 12, n, top, solid, still is not None)
    extra, rgba, full = [], [rgba_of(f[0], top) for f in frames], top
    if kind == 3:
        table = np.concatenate([rng.integers(0, 256, (16, 3)), rng.choice([0, 255], (16, 1)) if solid else rng.integers(0, 256, (16, 1))], 1).astype(np.uint8)
        extra, rgba, full = [(b"PLTE", table[:, :3].tobytes()), (b"tRNS", table[:, 3].tobytes())], [table[f[0][..., 0]] for f in frames], 255
    file = build(animation(size, frames, kind, depth, still, extra, i % 7 == 0, i))
    files.append(file)
    wants.append((size, frames, composed(size, frames, rgba, full), full, still, i))
for out in "Rgba8Srgb", "Rgba16Unorm", "Bgra8Premul":
    for got, (size, frames, want, top, still, plays) in zip(play(files, out, rounds=2), wants):
        assert (got.status, got.width, got.height, got.count, got.loops) == ("Ok", *size, 12, plays) and len(got.frames) == 24, (got[:5], [f[:3] for f in got.frames])
        for j, f in enumerate(got.frames):
            part, whole = frames[j % 12][5]
            assert f.status == "Ok" and f.last == (j % 12 == 11) and f.delay == int(part * 1000 / (whole or 100) + 0.5)
            px = want[j % 12]
            if out == "Rgba16Unorm":
                px = px if top == 65535 else px * 257
            else:
                px = (px + 128) // 257 if top == 65535 else px
                px = convert(px.astype(np.uint8), "Rgba8Srgb", out).pixels if out == "Bgra8Premul" and j < 3 else px
            if out != "Bgra8Premul" or j < 3:
                assert (f.pixels == px).all(), (out, plays, j)
print(f"{len(files)} animations are composed as the specification has it")

# Pillow blends with its own arithmetic, which agrees when nothing is half transparent. It plays no interlaced files, begins on top of
# a still image that is not a frame, and does not undo a frame that is blended over others, so there are none of these here.
for i in range(12):
    size = int(rng.integers(5, 25)), int(rng.integers(5, 25))
    frames = [(*f[:3], CLEAR if f[3:5] == (RESTORE, 1) else f[3], *f[4:]) for f in some_frames(size, 12, 4, 255, True, False)]
    file = build(animation(size, frames, 6, 8))
    [got] = play([file])
    with PIL.Image.open(io.BytesIO(file)) as im:
        for j, f in enumerate(got.frames):
            im.seek(j)
            px = np.asarray(im.convert("RGBA"))
            seen = px[..., 3] > 0
            assert (seen == (f.pixels[..., 3] > 0)).all() and (px[seen] == f.pixels[seen]).all(), (i, j)

# The image for a viewer without animation is that of IDAT.
for (size, frames, _, _, still, i), got, p in zip(wants, decode("Unknown", files), probe(files)):
    kind = files[i][25]
    if kind == 6 and files[i][24] == 8:
        assert (got.pixels == rgba_of(still if still is not None else frames[0][0], 255)).all()
    assert p[0] == "Ok" and p[1] == "Png" and p[2:4] == size and p[7]

# --- Damage
size = 9, 7
frames = some_frames(size, 5, 4, 255, True, False)
parts = animation(size, frames, 6, 8, plays=3)
at = [i for i, (k, _) in enumerate(parts) if k in (b"fcTL", b"fdAT")]


def changed(i: int, data: bytes | None, kind: bytes | None = None) -> bytes:
    new = [*parts]
    new[i:i + 1] = [] if data is None else [(kind or parts[i][0], data)]
    return build(new)


def number(i: int, n: int) -> bytes:
    return changed(i, struct.pack(">I", n) + parts[i][1][4:])


stills = {"gap": number(at[3], 9), "repeat": number(at[2], 1), "not from 0": number(at[0], 1), "a frame less": changed(at[-1], None),
          "acTL says more": build([(k, struct.pack(">II", 6, 0)) if k == b"acTL" else (k, d) for k, d in parts]),
          "acTL late": build([p for p in parts if p[0] != b"acTL"][:-1] + [p for p in parts if p[0] == b"acTL"] + parts[-1:]),
          "disposal 3": changed(at[1], parts[at[1]][1][:24] + b"\3\0"), "short fcTL": changed(at[1], parts[at[1]][1][:-1]), "cut": build(parts)[:-40]}
[still] = decode("Png", [build(parts)])
for (name, file), got in zip(stills.items(), play(list(stills.values()))):
    assert got.status == "Ok" and got.count == 1 and got.loops == 1 and len(got.frames) == 1 and got.frames[0].last, (name, got[:5])
    assert (got.frames[0].pixels == still.pixels).all(), name
off = changed(at[1], parts[at[1]][1][:4] + struct.pack(">IIII", 5, 5, 5, 0) + parts[at[1]][1][20:])
huge = changed(at[1], parts[at[1]][1][:4] + struct.pack(">IIII", 1, 1, 2**32 - 1, 0) + parts[at[1]][1][20:])
bomb = build([(k, struct.pack(">II", 1_000_000, 0)) if k == b"acTL" else (k, d) for k, d in parts])
assert [a.status for a in play([off, huge])] == ["ErrFrameOutsideCanvas"] * 2 and play([bomb])[0].count == 1
assert play([build(parts)], most=4)[0].status == "ErrTooManyFrames"
broken = changed(at[2], parts[at[2]][1][:4] + b"not deflated")
[got] = play([broken])
assert got.status == "Ok" and [f.status for f in got.frames] == ["Ok", "ErrCorruptData"]
plain = png(rng.integers(0, 256, (4, 6, 4)), 6, 8, False)
[one] = play([plain], rounds=3)
assert (one.count, one.loops, len(one.frames)) == (1, 1, 3) and (one.frames[2].pixels == decode("Png", [plain])[0].pixels).all()

# --- A thousand frames take the memory of two (tests/images.npk looks after each), and a small quota is enough for them.
frames = some_frames((64, 64), 1000, 4, 255, False, False)
long = build(animation((64, 64), frames, 6, 8))
want = composed((64, 64), frames, [f[0] for f in frames], 255)
[got] = play([long], quota=300_000)
assert len(got.frames) == 1000 and all((f.pixels == w).all() for f, w in zip(got.frames, want))
assert play([long], quota=40_000)[0].status == "ErrQuotaExceeded"
print("WP-14 PASS: animated PNG")
