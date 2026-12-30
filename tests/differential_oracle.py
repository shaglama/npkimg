#!/usr/bin/env python3
"""WP-27: thousands of files with random pictures, sizes and settings, written by Pillow, are decoded here and by Pillow, which uses
libpng, libjpeg-turbo and libwebp. Every sample has to be equal, in every format. What this library encodes has to come back from the
references unchanged. The drivers of the work packages have the test suites, the rare kinds of files and the damaged ones."""

import argparse
import collections
import io
import sys
import time

import images
from corpora import corpus
from pngfile import png
import numpy as np
import PIL.Image
import PIL.features
import qoi

parser = argparse.ArgumentParser()
parser.add_argument("--count", type=int, default=4000)
parser.add_argument("--seed", type=int, default=27)
args = parser.parse_args()
rng = np.random.default_rng(args.seed)
print("  Python {}, Pillow {}, libpng and zlib {}, libjpeg-turbo {}, libwebp {}".format(
    sys.version.split()[0], PIL.__version__, *(PIL.features.version(name) for name in ("zlib", "libjpeg_turbo", "webp"))))
photos = [np.asarray(PIL.Image.open(p).convert("RGBA")) for p in sorted((corpus("qoi") / "qoi_test_images").glob("*.png"))]


def one_of(*values):
    return values[int(rng.integers(len(values)))]


def picture() -> np.ndarray:
    """A piece of a photograph or an icon, a gradient, noise, or flat areas, with some kind of alpha"""
    w, h = (int(v) for v in rng.integers(1, one_of(9, 40, 200), 2))
    kind = int(rng.integers(5))
    if kind < 2:
        photo = one_of(*photos)
        y, x = (int(rng.integers(max(1, n - m))) for n, m in zip(photo.shape, (h, w)))
        step = int(rng.integers(1, 4))
        return photo[y:y + h * step:step, x:x + w * step:step].copy()
    y, x = np.mgrid[:h, :w]
    if kind == 2:
        px = np.stack([x * a + y * b + c for a, b, c in rng.integers(0, 7, (4, 3))], 2) % 256
    elif kind == 3:
        px = rng.integers(0, 256, (h, w, 4))
    else:
        px = rng.integers(0, 256, (6, 4))[(x // 7 + y // 5) % 6]
    px = px.astype(np.uint8)
    alpha = int(rng.integers(3))
    px[..., 3] = 255 if alpha == 0 else px[..., 3] if alpha == 1 else px[..., 3] // 128 * 255
    return px


def write(kind: str, px: np.ndarray) -> bytes:
    """A file with settings that Pillow offers for the format"""
    im = PIL.Image.fromarray(px)
    mode, how = "RGBA", {}
    if kind == "Png":
        mode = one_of("RGBA", "RGB", "L", "LA", "P", "1", "I;16")
        if mode == "I;16":
            wide = rng.integers(0, 65536, (*px.shape[:2], 1)) if rng.random() < 0.5 else px[..., :1].astype(int) * 257
            return png(wide, 0, 16, bool(rng.integers(2)), pieces=int(rng.integers(1, 4)))
        if rng.random() < 0.3:
            return png(px, 6, 8, True, pieces=int(rng.integers(1, 4)))
        how = dict(compress_level=int(rng.integers(10)), optimize=bool(rng.integers(2)))
    elif kind == "Jpeg":
        mode = one_of("RGB", "RGB", "L")
        how = dict(quality=int(rng.integers(1, 101)), subsampling=int(rng.integers(3)), progressive=bool(rng.integers(2)), optimize=bool(rng.integers(2)),
                   restart_marker_blocks=int(one_of(0, 0, 1, 5)))
    elif kind == "Webp":
        mode = one_of("RGBA", "RGB")
        how = dict(lossless=bool(rng.integers(2)), quality=int(rng.integers(101)), method=int(rng.integers(5)), exact=True, alpha_quality=int(one_of(0, 60, 100)))
    elif kind == "Gif":
        mode = one_of("RGB", "L", "P")
        how = dict(interlace=int(rng.integers(2)))
    elif kind == "Bmp":
        mode = one_of("RGB", "L", "P", "1")
    elif kind == "Ico":
        px = px[:min(256, len(px)), :256]
        return images_of_icon(PIL.Image.fromarray(px))
    elif kind == "Tga":
        mode, how = one_of("RGBA", "RGB", "L", "P"), dict(compression=one_of(None, "tga_rle"))
    elif kind == "Netpbm":
        mode = one_of("RGB", "L", "1", "RGBA")
    if mode == "P":
        im = im.convert("RGB").quantize(int(rng.integers(2, 257)))
        if kind == "Png" and rng.random() < 0.5:
            how["transparency"] = 0
    else:
        im = im.convert(mode)
    out = io.BytesIO()
    try:
        im.save(out, {"Netpbm": "PPM"}.get(kind, kind.upper()), **{k: v for k, v in how.items() if v is not None})
    except OSError:             # Pillow's buffer is too small for some JPEG files that are written in several passes
        assert kind == "Jpeg" and (how["optimize"] or how["progressive"])
        out = io.BytesIO()
        im.save(out, "JPEG", quality=how["quality"], subsampling=how["subsampling"])
    return out.getvalue()


def images_of_icon(im: PIL.Image.Image) -> bytes:
    out = io.BytesIO()
    im.save(out, "ICO", sizes=[im.size])
    return out.getvalue()


start = time.monotonic()
KINDS = "Png", "Jpeg", "Webp", "Gif", "Bmp", "Ico", "Tga", "Netpbm"
files = collections.defaultdict(list)
for i in range(args.count):
    kind = KINDS[i % len(KINDS)]
    files[kind].append(write(kind, picture()))
for kind, found in files.items():
    for n, (file, got) in enumerate(zip(found, images.decode(kind, found, both=False))):
        reference = PIL.Image.open(io.BytesIO(file))
        want = np.asarray(reference)
        if want.dtype != np.uint8 and want.dtype != bool:          # 16 bits, which Pillow would cut off and not round
            want = ((want.astype(np.int64) * 255 + 32895) >> 16)[..., None].repeat(4, 2)
            want[..., 3] = 255
        else:
            want = np.asarray(reference.convert("RGBA"))
        assert got.status == "Ok" and not got.warnings, (kind, n, got[:4])
        assert got.pixels.shape == want.shape and (got.pixels == want).all(), (kind, n, np.abs(got.pixels.astype(int) - want).max(), file[:60])

# --- And the encoders
pictures = [picture() for _ in range(args.count // 10)]
for kind in "Png", "Qoi", "Tga", "Netpbm":
    for px, file in zip(pictures, images.encode(kind, pictures, option=int(rng.integers(1, 10)) if kind == "Png" else 1, both=False)):
        back = np.frombuffer(file, np.uint8)[-px.size:].reshape(px.shape) if kind == "Netpbm" else qoi.decode(file) if kind == "Qoi" else np.asarray(PIL.Image.open(io.BytesIO(file)).convert("RGBA"))
        assert (back[..., :px.shape[2]] == px[..., :back.shape[2]]).all() and (back.shape[2] == 4 or (px[..., 3] == 255).all()), (kind, px.shape)
print(f"oracle PASS: {args.count:,} files of {len(KINDS)} formats have the pixels that Pillow finds in them, and {4 * len(pictures):,} encoded files give theirs back, "
      f"in {time.monotonic() - start:.0f} s")
