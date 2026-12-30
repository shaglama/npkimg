#!/usr/bin/env python3
"""WP-27: how fast the codecs are next to Pillow (libpng, libjpeg-turbo, libwebp) and the C code of qoi, on this machine and in this
run (AT-IMG-24). Both sides decode from memory to straight 8-bit RGBA in one thread, and the best of five times counts. A row that is too
slow is measured again, up to six times: on a busy machine the shortest time is what needs patience.

A row fails below its floor, half of the ratio that it had when it was recorded (README.md has them) and never less than 0.15.
The floor is there to notice a codec that has lost its fast path. Nothing else should run at the same time."""

import io
from pathlib import Path
import sys
import time

from corpora import corpus
from suite import FORMATS, Program
import numpy as np
import PIL.Image
import PIL.features
import qoi

RUNS = 5
FLOORS = {"PNG": 0.25, "lossless WebP": 0.16, "QOI": 0.2, "PNG encode, level 1": 0.28, "QOI encode": 0.25, "30 PNG files of 32 x 32": 0.24}      # the others have 0.15
program = Program(Path(__file__).with_name("wp27_bench.npk"))


def ours(what: int, form: str, data: bytes, times: int = 1, size: tuple[int, int] = (0, 0)) -> int:
    [(ns, bytes_out, *_)] = program.batch([], [(what, FORMATS.index(form), RUNS, times, *size, data)])
    assert bytes_out > 0, form
    return ns


def theirs(call, times: int = 1) -> int:
    best = 1 << 62
    for _ in range(RUNS):
        start = time.perf_counter_ns()
        for _ in range(times):
            call()
        best = min(best, time.perf_counter_ns() - start)
    return best


def pillow(file: bytes) -> np.ndarray:
    return PIL.Image.open(io.BytesIO(file)).convert("RGBA")


rows = []


def row(name: str, pixels: int, measure, compare=None) -> None:
    mine, other = measure(), compare and compare()
    for _ in range(6):
        if not other or other / mine >= FLOORS.get(name, 0.15):
            break
        mine, other = min(mine, measure()), min(other, compare())
    ratio = other / mine if other else 0
    rows.append((name, ratio))
    print(f"  {name:32} {pixels * 1000 / mine:8.1f} MP/s" + (f"  {pixels * 1000 / other:8.1f} MP/s  {ratio:5.2f}x" if other else ""), flush=True)


print("  Pillow {}, zlib {}, libjpeg-turbo {}, libwebp {}, qoi {}".format(PIL.__version__, *(PIL.features.version(n) for n in ("zlib", "libjpeg_turbo", "webp")), qoi.__version__ if hasattr(qoi, "__version__") else "0.8"))
for name in "kodim23", "wikipedia_008":
    file = (corpus("qoi") / f"qoi_test_images/{name}.png").read_bytes()
    im = PIL.Image.open(io.BytesIO(file))
    im = im.convert("RGB") if np.asarray(im.convert("RGBA"))[..., 3].min() == 255 else im.convert("RGBA")
    rgba, rgb, pixels = np.asarray(im.convert("RGBA")), im.convert("RGB"), im.width * im.height

    def saved(picture: PIL.Image.Image, kind: str, **how) -> bytes:
        out = io.BytesIO()
        picture.save(out, kind, **how)
        return out.getvalue()

    kinds = {"PNG": ("Png", file), "baseline JPEG": ("Jpeg", saved(rgb, "JPEG", quality=90, subsampling=2)),
             "progressive JPEG": ("Jpeg", saved(rgb, "JPEG", quality=90, subsampling=2, progressive=True)), "lossless WebP": ("Webp", saved(im, "WEBP", lossless=True)),
             "lossy WebP": ("Webp", saved(im, "WEBP", quality=80)), "GIF": ("Gif", saved(rgb, "GIF"))}
    print(f"  {name}, {im.width} x {im.height}")
    for kind, (form, data) in kinds.items():
        row(kind, pixels, lambda: ours(0, form, data), lambda: theirs(lambda: pillow(data).load()))
    packed = qoi.encode(rgba.copy())
    row("QOI", pixels, lambda: ours(0, "Qoi", packed), lambda: theirs(lambda: qoi.decode(packed)))
    raw = rgba.tobytes()
    row("PNG encode, level 1", pixels, lambda: ours(2, "Png", raw, size=im.size), lambda: theirs(lambda: saved(im, "PNG", compress_level=1)))
    row("QOI encode", pixels, lambda: ours(3, "Qoi", raw, size=im.size), lambda: theirs(lambda: qoi.encode(rgba.copy())))
    row("PNG to Bgra8Premul", pixels, lambda: ours(1, "Png", file))
    row("half the size, Mitchell", pixels, lambda: ours(4, "Png", raw, size=im.size))
small = [p.read_bytes() for p in sorted(corpus("pngsuite").glob("bas*.png"))]
row(f"{len(small)} PNG files of 32 x 32", 1000 * 1024 * len(small), lambda: sum(ours(0, "Png", f, times=1000) for f in small),
    lambda: sum(theirs(lambda: pillow(f).load(), times=1000) for f in small))
worst = {}
for name, ratio in rows:
    if ratio:
        worst[name] = min(ratio, worst.get(name, ratio))
slow = {name: f"{ratio:.2f}, and the floor is {FLOORS.get(name, 0.15)}" for name, ratio in worst.items() if ratio < FLOORS.get(name, 0.15)}
if slow:
    sys.exit(f"AT-IMG-24 FAIL: {slow}")
print("AT-IMG-24 PASS: the slowest of each against the reference: " + ", ".join(f"{name} {ratio:.2f}x" for name, ratio in worst.items()))
