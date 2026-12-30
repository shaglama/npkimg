#!/usr/bin/env python3
"""WP-24: parts, blends, borders, frames and turns (AT-IMG-18). The models draw pixel by pixel with Python's indices. Buffers have
gaps between their rows, and what lies in them, like everything outside of the drawn area, has to stay as it was."""

from pathlib import Path
import struct

from suite import PIXELS, STATUS, Program
import numpy as np

rng = np.random.default_rng(24)
DEPTH = dict(zip(PIXELS, (1, 2, 3, 4, 4, 4, 4, 8, 16)))
program = Program(Path(__file__).with_suffix(".npk"))
program.no_floats()
BLIT, BORDER, NINE, TURN, CROP, FACADE_TURN = range(6)
COPY = CLEAR = 0
OVER = EXTRUDE = 1


def picture(w: int, h: int, f: str) -> np.ndarray:
    px = rng.integers(0, 256, (h, w, DEPTH[f]), np.uint8)
    if f.endswith("Premul"):
        px[..., 3] = np.where(rng.random((h, w)) < 0.3, rng.choice([0, 255], (h, w)), px[..., 3])
        px[..., :3] = np.minimum(px[..., :3], px[..., 3:])
    return px


def packed(px: np.ndarray, stride: int) -> np.ndarray:
    buffer = rng.integers(0, 256, (px.shape[0], stride), np.uint8)
    buffer[:, :px.shape[1] * px.shape[2]] = px.reshape(px.shape[0], -1)
    return buffer


def draw(what: int, jobs: list[tuple], both: bool = True) -> list[tuple[bool, np.ndarray]]:
    """(canvas, picture, its format, numbers, mode) -> whether it was drawn, and the canvas then"""
    cases, befores = [], []
    for canvas, px, f, numbers, mode in jobs:
        d, s = (packed(p, p.shape[1] * p.shape[2] + int(rng.integers(0, 9))) for p in (canvas, px))
        head = [what, canvas.shape[1], canvas.shape[0], d.shape[1], PIXELS.index(f), px.shape[1], px.shape[0], s.shape[1], PIXELS.index(f), *numbers]
        head += [0] * (23 - len(head)) + [mode]
        cases.append((d.size, struct.pack("<24q", *head) + d.tobytes() + s.tobytes()))
        befores.append(d)
    out = []
    for (drawn, *_, data), before, (canvas, *_) in zip(program.batch([], cases, both), befores, jobs):
        after = np.frombuffer(data, np.uint8).reshape(before.shape)
        used = canvas.shape[1] * canvas.shape[2]
        assert (after[:, used:] == before[:, used:]).all(), "the gap between two rows has changed"
        out.append((bool(drawn), after[:, :used].reshape(canvas.shape)))
    return out


def over(s: np.ndarray, d: np.ndarray) -> np.ndarray:
    t = d.astype(int) * (255 - s[..., 3:].astype(int)) + 128
    return (s + ((t + (t >> 8)) >> 8)).astype(np.uint8)


def put(canvas: np.ndarray, x: int, y: int, px, mode: int) -> None:
    if 0 <= x < canvas.shape[1] and 0 <= y < canvas.shape[0]:
        canvas[y, x] = 0 if px is None else over(px[None], canvas[y, x][None])[0] if mode == OVER else px


# --- Every colour and alpha over every colour
a, c = np.meshgrid(np.arange(256), np.arange(256))
sources = np.stack([c[c <= a], a[c <= a]], 1)
for d in np.array_split(np.arange(256), 4):
    src = np.repeat(sources[:, None], len(d), 1)
    px = np.stack([src[..., 0], src[..., 0] // 2, src[..., 1] - src[..., 0], src[..., 1]], 2).astype(np.uint8)
    canvas = np.stack([np.broadcast_to(d, px.shape[:2])] * 4, 2).astype(np.uint8)
    canvas[..., 1] = 255 - canvas[..., 1]
    [(drawn, got)] = draw(BLIT, [(canvas, px, "Bgra8Premul", [0, 0, 0, 0, px.shape[1], px.shape[0]], OVER)], both=False)
    assert drawn and (got == over(px, canvas)).all()

# --- Parts of images, inside and outside of both
jobs, wants = [], []
for f in PIXELS:
    for mode in ((COPY, OVER) if f.endswith("Premul") else (COPY,)):
        for _ in range(60):
            canvas, px = (picture(*rng.integers(1, 14, 2), f) for _ in range(2))
            x, y, sx, sy = map(int, rng.integers(-9, 15, 4))
            w, h = map(int, rng.integers(-1, 20, 2))
            want = canvas.copy()
            for j in range(h):
                for i in range(w):
                    if 0 <= sx + i < px.shape[1] and 0 <= sy + j < px.shape[0]:
                        put(want, x + i, y + j, px[sy + j, sx + i], mode)
            jobs.append((canvas, px, f, [x, y, sx, sy, w, h], mode))
            wants.append(want)
for job, want, (drawn, got) in zip(jobs, wants, draw(BLIT, jobs)):
    assert drawn and (got == want).all(), job[2:]

# --- Borders
jobs, wants = [], []
for f in PIXELS:
    for fill in CLEAR, EXTRUDE:
        for border in 0, 1, 2, 5:
            canvas, px = picture(12, 11, f), picture(*rng.integers(1, 9, 2), f)
            x, y = map(int, rng.integers(-3, 12, 2))
            h, w = px.shape[:2]
            want = canvas.copy()
            for j in range(-border, h + border):
                for i in range(-border, w + border):
                    put(want, x + i, y + j, px[min(max(j, 0), h - 1), min(max(i, 0), w - 1)] if fill == EXTRUDE or (0 <= i < w and 0 <= j < h) else None, COPY)
            jobs.append((canvas, px, f, [x, y, border], fill))
            wants.append(want)
for job, want, (drawn, got) in zip(jobs, wants, draw(BORDER, jobs)):
    assert drawn and (got == want).all(), job[2:]


# --- Frames
def line(n: int, to: int, first: int, last: int) -> list[int]:
    """Which of n pixels each of `to` shows"""
    left, right = (first, last) if first + last <= to else (round(first * to / (first + last) + 1e-9), None)
    right = to - left if right is None else right
    parts = [(left, first, 0), (to - left - right, n - first - last, first), (right, last, n - last)]
    return [min(at + (2 * i + 1) * m // (2 * k) if k != m else at + i, n - 1) for k, m, at in parts for i in range(k)]


jobs, wants = [], []
for trial in range(400):
    f = PIXELS[trial % len(PIXELS)]
    mode = OVER if f.endswith("Premul") and trial % 2 else COPY
    canvas, px = picture(40, 30, f), picture(*rng.integers(3, 16, 2), f)
    h, w = px.shape[:2]
    fw, fh = int(rng.integers(1, w + 1)), int(rng.integers(1, h + 1))
    fx, fy = int(rng.integers(0, w - fw + 1)), int(rng.integers(0, h - fh + 1))
    left, top = int(rng.integers(0, fw + 1)), int(rng.integers(0, fh + 1))
    right, bottom = int(rng.integers(0, fw - left + 1)), int(rng.integers(0, fh - top + 1))
    x, y, to_w, to_h = *map(int, rng.integers(-4, 30, 2)), *map(int, rng.integers(1, 40, 2))
    if trial % 5 == 0:
        to_w, to_h = fw, fh
    want = canvas.copy()
    for j, from_y in enumerate(line(fh, to_h, top, bottom)):
        for i, from_x in enumerate(line(fw, to_w, left, right)):
            put(want, x + i, y + j, px[fy + from_y, fx + from_x], mode)
    jobs.append((canvas, px, f, [fx, fy, fw, fh, x, y, to_w, to_h, left, top, right, bottom], mode))
    wants.append(want)
for job, want, (drawn, got) in zip(jobs, wants, draw(NINE, jobs)):
    assert drawn and (got == want).all(), job[2:]

# --- Turns, and back again
TURNS = {1: lambda p: p, 2: lambda p: p[:, ::-1], 3: lambda p: p[::-1, ::-1], 4: lambda p: p[::-1], 5: lambda p: p.swapaxes(0, 1),
         6: lambda p: np.rot90(p, -1), 7: lambda p: np.rot90(p, 2).swapaxes(0, 1), 8: lambda p: np.rot90(p)}
for w, h in (1, 1), (3, 5), (64, 48), (131, 70):
    jobs = []
    for f in PIXELS:
        px = picture(w, h, f)
        jobs += [(picture(*(h, w) if turn >= 5 else (w, h), f), px, f, [turn], 0) for turn in TURNS]
    turned = draw(TURN, jobs)
    for (_, px, f, [turn], _), (drawn, got) in zip(jobs, turned):
        assert drawn and (got == TURNS[turn](px)).all(), (f, turn)
    back = [(px, got, f, [{6: 8, 8: 6}.get(turn, turn)], 0) for (_, px, f, [turn], _), (_, got) in zip(jobs, turned)]
    for (px, *_), (drawn, got) in zip(back, draw(TURN, back)):
        assert drawn and (got == px).all()

# --- What can't be drawn changes nothing
canvas, px = picture(8, 8, "Bgra8Premul"), picture(4, 4, "Bgra8Premul")
far = 1 << 40
for what, numbers, mode, f, answer in [
        (BLIT, [0, 0, 0, 0, 4, 4], OVER, "Bgra8Srgb", False), (BLIT, [far, 0, 0, 0, 4, 4], COPY, "Bgra8Premul", True), (BLIT, [0, 0, -far, 0, far, 4], COPY, "Bgra8Premul", True),
        (BLIT, [-2**63, 2**63 - 1, -2**63, 2**63 - 1, 2**63 - 1, -2**63], COPY, "Bgra8Premul", True), (BORDER, [0, 0, -1], CLEAR, "Bgra8Premul", False),
        (BORDER, [0, 0, far], CLEAR, "Bgra8Premul", False), (BORDER, [far, -far, 1], CLEAR, "Bgra8Premul", True), (NINE, [0, 0, 5, 4, 0, 0, 8, 8], COPY, "Bgra8Premul", False),
        (NINE, [0, 0, 4, 4, 0, 0, 8, 8, 3, 0, 2, 0], COPY, "Bgra8Premul", False), (NINE, [0, 0, 4, 4, 0, 0, far, 8], COPY, "Bgra8Premul", False),
        (NINE, [0, 0, 4, 4, 0, 0, 0, -far], COPY, "Bgra8Premul", True), (NINE, [0, 0, 4, 4, 0, 0, 8, 8, -1, 0, 1], COPY, "Bgra8Premul", False),
        (TURN, [1], COPY, "Bgra8Premul", False), (TURN, [0], COPY, "Bgra8Premul", False), (TURN, [9], COPY, "Bgra8Premul", False)]:
    [(drawn, got)] = draw(what, [(canvas, px, f, numbers, mode)])
    assert drawn == answer and (got == canvas).all(), (what, numbers)
# A buffer that ends before its raster does
for cut, len_d, stride in (0, 8 * 32 - 1, 32), (1, 8 * 32, 32), (0, 8 * 32, 31), (0, 8 * 32, 2**62):
    head = struct.pack("<24q", BLIT, 8, 8, stride, 6, 4, 4, 16, 6, 0, 0, 0, 0, 4, 4, *[0] * 9)
    [(drawn, *_, data)] = program.batch([], [(len_d, head + canvas.tobytes()[:len_d] + px.tobytes()[cut:])], True)
    assert not drawn and data == canvas.tobytes()[:len_d]


# --- The same as images of a session
def facade(what: int, px: np.ndarray, f: str, numbers: list[int]) -> tuple[str, np.ndarray]:
    head = [what, 0, 0, 0, 0, px.shape[1], px.shape[0], px.shape[1] * px.shape[2], PIXELS.index(f), *numbers]
    [(status, w, stride, _, data)] = program.batch([], [(0, struct.pack("<24q", *head, *[0] * (24 - len(head))) + px.tobytes())], True)
    return STATUS[status], np.frombuffer(data, np.uint8).reshape(-1, stride)[:, :w * px.shape[2]].reshape(-1, w, px.shape[2]) if w else None


for f in PIXELS:
    px = picture(9, 7, f)
    status, got = facade(CROP, px, f, [2, 3, 5, 4])
    assert status == "Ok" and (got == px[3:7, 2:7]).all()
    for turn in TURNS:
        status, got = facade(FACADE_TURN, px, f, [turn])
        assert status == "Ok" and (got == TURNS[turn](px)).all()
for what, numbers in (CROP, [2, 3, 8, 4]), (CROP, [-1, 0, 2, 2]), (CROP, [0, 0, 0, 2]), (CROP, [2**63 - 1, 0, 1, 1]), (FACADE_TURN, [0]), (FACADE_TURN, [9]):
    assert facade(what, px, f, numbers) == ("ErrInvalidArgument", None)
print("WP-24 PASS: parts, blends, borders, frames and turns")
