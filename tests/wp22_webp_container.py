#!/usr/bin/env python3
"""WP-22: the container of WebP (AT-IMG-15, AT-IMG-16). Animations that Pillow writes, lossless and lossy, with alpha, frames of any size,
blending and disposal, are composed as libwebp's own animation decoder does. Metadata, wrong sizes and damage."""

import io
import struct

from images import WARN, convert, decode, play, probe
import numpy as np
import PIL.Image

rng = np.random.default_rng(22)


def riff(*parts: tuple[bytes, bytes]) -> bytes:
    body = b"WEBP" + b"".join(k + len(d).to_bytes(4, "little") + d + bytes(len(d) % 2) for k, d in parts)
    return b"RIFF" + len(body).to_bytes(4, "little") + body


def chunks(file: bytes, at: int = 12) -> list[tuple[bytes, bytes]]:
    out = []
    while at + 8 <= len(file):
        n = int.from_bytes(file[at + 4:at + 8], "little")
        out.append((file[at:at + 4], file[at + 8:at + 8 + n]))
        at += 8 + n + n % 2
    return out


def still(px: np.ndarray, **how) -> list[tuple[bytes, bytes]]:
    """The chunks of one coded image."""
    out = io.BytesIO()
    PIL.Image.fromarray(px).save(out, "WEBP", exact=True, **how)
    return [c for c in chunks(out.getvalue()) if c[0] in (b"VP8 ", b"VP8L", b"ALPH")]


def le24(*values: int) -> bytes:
    return b"".join(v.to_bytes(3, "little") for v in values)


def animation(w: int, h: int, frames: list[tuple], loops: int = 0, extra: list = []) -> bytes:
    """A frame is (chunks, x, y, w, h, delay, blend, clear)."""
    parts = [(b"VP8X", bytes([0x12, 0, 0, 0]) + le24(w - 1, h - 1)), *extra, (b"ANIM", bytes([9, 9, 9, 9]) + loops.to_bytes(2, "little"))]
    for coded, x, y, fw, fh, delay, blend, clear in frames:
        parts.append((b"ANMF", le24(x // 2, y // 2, fw - 1, fh - 1, delay) + bytes([(not blend) << 1 | clear]) + riff(*coded)[12:]))
    return riff(*parts)


def seek_all(file: bytes) -> list[np.ndarray]:
    with PIL.Image.open(io.BytesIO(file)) as im:
        out = []
        for i in range(getattr(im, "n_frames", 1)):
            im.seek(i)
            out.append(np.asarray(im.convert("RGBA")))
    return out


def some_frames(w: int, h: int, count: int, lossless: bool, alpha: str) -> tuple[list[tuple], list[np.ndarray]]:
    out, pixels = [], []
    for i in range(count):
        fw, fh = (w, h) if i == 0 and rng.random() < 0.7 else rng.integers(1, (w + 1, h + 1)).tolist()
        x, y = (int(rng.integers(0, (n - f) // 2 + 1)) * 2 for n, f in ((w, fw), (h, fh)))
        y0, x0 = np.mgrid[:fh, :fw]
        px = np.stack([(x0 * 5 + 40 * i) % 256, (y0 * 7) % 256, (x0 + y0 + 90 * i) % 256, rng.integers(0, 256, (fh, fw))], -1).astype(np.uint8)
        if alpha != "any":
            px[..., 3] = rng.choice([0, 255], (fh, fw)) if alpha == "all or nothing" else 255
        coded = still(px if alpha != "none" else px[..., :3], lossless=lossless, quality=80)
        pixels.append(px if lossless else decode("Webp", [riff((b"VP8X", b"\x10\0\0\0" + le24(fw - 1, fh - 1)), *coded)])[0].pixels)
        out.append((coded, x, y, fw, fh, int(rng.integers(0, 900)), bool(rng.integers(0, 2)), bool(rng.integers(0, 2))))
    return out, pixels


def composed(w: int, h: int, frames: list[tuple], pixels: list[np.ndarray]) -> list[np.ndarray]:
    """The canvas after each frame, by section 2.7.1.1 of the RFC, rounded."""
    canvas, out = np.zeros((h, w, 4), np.int64), []
    for (_, x, y, fw, fh, _, blend, clear), px in zip(frames, pixels):
        spot, px = np.s_[y:y + fh, x:x + fw], px.astype(np.int64)
        if blend:
            fa, ba = px[..., 3:], canvas[spot][..., 3:]
            u, v = fa * 255, (255 - fa) * ba
            s = np.maximum(u + v, 1)
            px = np.where(fa == 0, canvas[spot], np.concatenate([(px[..., :3] * u + canvas[spot][..., :3] * v + s // 2) // s, (u + v + 127) // 255], -1))
        canvas[spot] = px
        out.append(canvas.copy())
        if clear:
            canvas[spot] = 0
    return out


for trial in range(48):
    w, h = rng.integers(2, 50, 2).tolist()
    lossless, alpha = trial % 2 == 0, ["any", "all or nothing", "none"][trial % 3]
    frames, pixels = some_frames(w, h, 10, lossless, alpha)
    file = animation(w, h, frames, trial)
    [got] = play([file], rounds=2)
    model, pillow = composed(w, h, frames, pixels), seek_all(file)
    assert (got.status, got.width, got.height, got.count, got.loops, len(got.frames)) == ("Ok", w, h, 10, trial, 20), got[:5]
    for i, f in enumerate(got.frames):
        assert (f.status, f.delay, f.last) == ("Ok", frames[i % 10][5], i % 10 == 9), (trial, i, f[:3])
        assert (f.pixels == model[i % 10]).all(), (trial, i)
        # libwebp's shortcut for the division loses a unit with each blending, even for an opaque pixel. Colours without coverage mean nothing.
        px, ref = f.pixels.astype(int), pillow[i % 10].astype(int)
        shown = (px[..., 3] > 8) & (ref[..., 3] > 8)
        assert np.abs(px - ref)[..., 3].max() <= 2 and np.abs(px - ref)[shown].max(initial=0) <= (2 if alpha != "any" else 40), (trial, i, alpha, np.abs(px - ref)[shown].max(initial=0))
    [first] = decode("Webp", [file])
    seen = first.pixels[..., 3] > 0             # colours without coverage may differ
    assert (first.pixels[seen] == got.frames[0].pixels[seen]).all() and probe([file])[0][-1]

# What Pillow itself writes, which makes frames smaller where it can
pictures = [PIL.Image.fromarray(np.roll(np.dstack([np.indices((40, 60)).sum(0) * 3 % 256] * 4).astype(np.uint8), 5 * i, 1)) for i in range(12)]
for how in {"lossless": True}, {"quality": 70}, {"lossless": True, "minimize_size": True}, {"allow_mixed": True}:
    out = io.BytesIO()
    pictures[0].save(out, "WEBP", save_all=True, append_images=pictures[1:], duration=70, loop=3, **how)
    [got] = play([out.getvalue()], "Bgra8Premul")
    want = seek_all(out.getvalue())
    assert got.loops == 3 and len(got.frames) == len(want)
    for f, px in zip(got.frames, want):
        assert np.abs(f.pixels.astype(int) - convert(px, "Rgba8Srgb", "Bgra8Premul").pixels).max() <= 1, how
many = animation(40, 40, some_frames(40, 40, 300, True, "any")[0])
[got] = play([many], quota=120_000)
assert len(got.frames) == 300 and got.frames[-1].last and play([many], most=299)[0].status == "ErrTooManyFrames"

# --- Metadata
px = rng.integers(0, 256, (20, 30, 4), np.uint8)
coded = still(px, lossless=True)
canvas = le24(29, 19)
tiff = b"II*\0" + struct.pack("<IHHHIHH", 8, 1, 274, 3, 1, 6, 0) + bytes(4)
profile = struct.pack(">I", 3000) + rng.integers(0, 256, 2996, np.uint8).tobytes()
full = riff((b"VP8X", b"\x3c\0\0\0" + canvas), (b"ICCP", profile), *coded, (b"EXIF", tiff), (b"XMP ", b"<x/>"))
[turned, plain] = decode("Unknown", [full, riff((b"VP8X", b"\x10\0\0\0" + canvas), (b"WHAT", b"odd"), *coded)])
assert turned.warnings == WARN["color"] and (turned.pixels == np.rot90(px, -1)).all() and not plain.warnings and (plain.pixels == px).all()
[ragged] = decode("Webp", [riff((b"VP8X", b"\x20\0\0\0" + canvas), (b"ICCP", b"short"), *coded)])
assert ragged.warnings == WARN["color"] | WARN["chunk"]

# --- What doesn't fit
lossy = still(px[..., :3], quality=80)
faint = still(px, quality=80)
data = lossy[0][1]
frame = (coded, 0, 0, 30, 20, 100, True, False)
bad = {"canvas of another size": (riff((b"VP8X", b"\x10\0\0\0" + le24(30, 19)), *coded), "ErrInvalidDimensions"), "frame over the edge": (animation(30, 21, [frame, (coded, 0, 2, 30, 20, 1, True, False)]), "Ok"),
       "frame of another size": (animation(40, 40, [(coded, 0, 0, 31, 20, 100, True, False)] * 2), "Ok"), "no key frame": (riff((b"VP8 ", bytes([data[0] | 1]) + data[1:])), "ErrNotAKeyframe"),
       "start code": (riff((b"VP8 ", data[:3] + b"\x9d\x01\x2b" + data[6:])), "ErrInvalidHeader"), "no image": (riff((b"VP8X", b"\0\0\0\0" + canvas)), "ErrTruncatedData"),
       "cut": (riff((b"VP8 ", data[:len(data) // 2])), "ErrTruncatedData"), "partition": (riff((b"VP8 ", data[:1] + b"\xff\xff" + data[3:])), "ErrTruncatedData"),
       "alpha cut": (riff((b"VP8X", b"\x10\0\0\0" + canvas), (b"ALPH", faint[0][1][:9]), faint[1]), "ErrCorruptData"), "alpha of no kind": (riff((b"VP8X", b"\x10\0\0\0" + canvas), (b"ALPH", b"\3" + faint[0][1][1:]), faint[1]), "ErrCorruptData"),
       "alpha as it is": (riff((b"VP8X", b"\x10\0\0\0" + canvas), (b"ALPH", b"\0" + px[..., 3].tobytes()), faint[1]), "Ok"), "alpha one short": (riff((b"VP8X", b"\x10\0\0\0" + canvas), (b"ALPH", b"\0" + px[..., 3].tobytes()[1:]), faint[1]), "ErrCorruptData"),
       "large": (riff((b"VP8X", b"\x02\0\0\0" + b"\xff" * 6)), "ErrInvalidDimensions")}
answers = dict(zip(bad, decode("Webp", [f for f, _ in bad.values()])))
for name, (_, want) in bad.items():
    if name not in ("frame over the edge", "frame of another size"):
        assert answers[name].status == want, (name, answers[name].status, want)
assert (answers["alpha as it is"].pixels[..., 3] == px[..., 3]).all()
[over] = play([bad["frame over the edge"][0]])
assert over.status == "Ok" and [f.status for f in over.frames] == ["Ok", "ErrFrameOutsideCanvas"]
assert play([bad["frame of another size"][0]])[0].frames[0].status == "ErrFrameOutsideCanvas" and answers["frame of another size"].status == "ErrFrameOutsideCanvas"
sources = [riff(*lossy), riff((b"VP8X", b"\x10\0\0\0" + canvas), *faint), animation(30, 20, [frame, (faint, 0, 0, 30, 20, 9, True, True)])]
hurt = []
for i in range(3000):
    file = bytearray(sources[i % 3])
    for _ in range(int(rng.integers(1, 6))):
        file[rng.integers(20, len(file))] = rng.integers(0, 256)
    hurt.append(bytes(file))
statuses = {got.status for got in decode("Webp", hurt, both=False)} | {f.status for a in play(hurt[2::3], both=False) for f in a.frames}
assert statuses <= {"Ok", "ErrTruncatedHeader", "ErrInvalidHeader", "ErrInvalidDimensions", "ErrTruncatedData", "ErrCorruptData", "ErrInvalidHuffmanTable", "ErrNotAKeyframe",
                    "ErrFrameOutsideCanvas", "ErrQuotaExceeded"}, statuses
for file in sources[:2]:
    assert {g.status for g in decode("Webp", [file[:n] for n in range(0, len(file) - 2, 9)], both=False)} <= {"ErrTruncatedHeader", "ErrTruncatedData", "ErrCorruptData"}
print("WP-22 PASS: animated and extended WebP")
