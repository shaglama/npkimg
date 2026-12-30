#!/usr/bin/env python3
"""WP-27: files that broke other decoders, bombs, and 100,000 damaged files of every format (AT-IMG-21). Nothing traps, no call holds
more than its quota or works longer than its limit, and nothing is left when all images are released.

The damage is done by tests/wp27_fuzz.npk itself, from a fixed seed. `--count N` makes N files of each format instead."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import io
import os
from pathlib import Path
import struct
import time
import zlib

import images
from images import WARN, decode, play
from pngfile import build, png
from suite import FORMATS, STATUS, Program
import numpy as np
import PIL.Image

parser = argparse.ArgumentParser()
parser.add_argument("--count", type=int, default=100_000)
COUNT = parser.parse_args().count
MIB = 1 << 20
rng = np.random.default_rng(27)


def saved(px: np.ndarray, kind: str, frames: list[np.ndarray] = [], **how) -> bytes:
    out = io.BytesIO()
    more = dict(save_all=True, append_images=[PIL.Image.fromarray(f) for f in frames]) if frames else {}
    PIL.Image.fromarray(px).save(out, kind, **more, **how)
    return out.getvalue()


def riff(*parts: tuple[bytes, bytes]) -> bytes:
    body = b"WEBP" + b"".join(k + struct.pack("<I", len(d)) + d + bytes(len(d) % 2) for k, d in parts)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def ihdr(w: int, h: int, depth: int = 8, kind: int = 6, laced: int = 0) -> tuple[bytes, bytes]:
    return b"IHDR", struct.pack(">IIBBBBB", w, h, depth, kind, 0, 0, laced)


def check(name: str, form: str, file: bytes, want: set[str], quota: int = 4 * MIB, warned: str | None = None, **how) -> images.Image:
    """Both builds agree, and the program itself fails when a session holds something at the end."""
    start = time.monotonic()
    [got] = decode(form, [file], quota=quota, **how)
    took = time.monotonic() - start
    assert got.status in want and (warned is None or got.warnings & WARN[warned]), (name, got.status, got.warnings)
    assert took < 5, f"{name} took {took:.1f} s"
    return got


noise = rng.integers(0, 256, (24, 24, 4), np.uint8)
photo = saved(noise[..., :3], "JPEG", quality=80)
end = (b"IEND", b"")

# --- What other decoders fell for
# CVE-2023-4863 (libwebp): code lengths of a prefix code that ask for a larger table than there is room for
bits = "10010" + "".join(f"{v:03b}"[::-1] for v in (1, 1, 1, 1, 1))      # five one-bit lengths, where two are all that fits
lossless = b"\x2f" + struct.pack("<I", 23 | 23 << 14) + int(("000" + "0" + bits + "0" * 400)[::-1], 2).to_bytes(52, "little")
check("CVE-2023-4863", "Webp", riff((b"VP8L", lossless)), {"ErrInvalidHuffmanTable"})
# CVE-2025-65018 (libpng): rows of an interlaced 16-bit image in a buffer for 8 bits. Every small width has other passes
for w in range(1, 34):
    deep = rng.integers(0, 65536, (9, w, 4))
    got = check("CVE-2025-65018", "Png", png(deep, 6, 16, True), {"Ok"}, out="Rgba16Unorm")
    assert (got.pixels == deep).all() and check("CVE-2025-65018", "Png", png(deep, 6, 16, True), {"Ok"}).pixels.shape == (9, w, 4)
# CVE-2015-8126 (libpng): a palette longer than the depth allows
stored = zlib.compress(bytes(24 * 13))
for entries in 17, 256, 257, 1000:
    check("CVE-2015-8126", "Png", build([ihdr(24, 24, 4, 3), (b"PLTE", bytes(3 * entries)), (b"IDAT", stored), end]), {"ErrInvalidPalette"})
# CVE-2021-42716 (stb_image): 16-bit samples in a buffer for 8 bits
got = check("CVE-2021-42716", "Netpbm", b"P5 24 24 65535\n" + noise.tobytes()[:1152], {"Ok"})
assert (got.pixels[..., 0] == np.rint(np.frombuffer(noise.tobytes()[:1152], ">u2").reshape(24, 24) / 257)).all()
check("CVE-2021-42716", "Netpbm", b"P5 24 24 65535\n" + bytes(1151), {"ErrTruncatedData", "Ok"})


# CVE-2026-5185, CVE-2025-31344 (stb_image, giflib): images of a GIF beyond its screen
def gif(w: int, h: int, *pictures: tuple[int, int, int, int]) -> bytes:
    out = b"GIF89a" + struct.pack("<HHBBB", w, h, 0x80, 0, 0) + bytes(6)
    for x, y, iw, ih in pictures:
        out += b"\x21\xf9\4\4\1\0\0\0" + b"," + struct.pack("<HHHHB", x, y, iw, ih, 0) + b"\2" + b"\x02\x44\x01" + b"\0"
    return out + b";"


for place in (8, 0, 5, 5), (0, 8, 5, 5), (65535, 65535, 65535, 65535), (7, 7, 9, 9), (0, 0, 65535, 1):
    for frames in ((0, 0, 8, 8), place), (place, (0, 0, 8, 8)):
        [moved] = play([gif(8, 8, *frames)], quota=4 * MIB, most=8)
        assert moved.status in ("Ok", "ErrInvalidDimensions", "ErrQuotaExceeded") and all(f.status in ("Ok", "ErrQuotaExceeded", "ErrTruncatedData") for f in moved.frames), (place, moved)

# --- Bombs
flood = zlib.compress(bytes(200 * MIB), 9)
check("IDAT that goes on", "Png", build([ihdr(24, 24), (b"IDAT", flood), end]), {"Ok", "ErrCompressedSizeMismatch"})
check("IDAT of nothing", "Png", build([ihdr(24, 24), *[(b"IDAT", b"")] * 100_000, end]), {"ErrTruncatedData", "ErrCompressedSizeMismatch", "Ok"})
good = zlib.compress(b"".join(b"\0" + row.tobytes() for row in noise))
for kind, head in (b"iCCP", b"profile\0\0"), (b"zTXt", b"Comment\0\0"), (b"iTXt", b"Comment\0\1\0\0\0"):
    got = check(kind.decode(), "Png", build([ihdr(24, 24), (kind, head + flood), (b"IDAT", good), end]), {"Ok"})
    assert (got.pixels == noise).all() and (kind != b"iCCP" or got.warnings & WARN["chunk"])
many = [(b"tEXt", b"a\0b")] * 100_000
assert (check("100,000 chunks", "Png", build([ihdr(24, 24), *many, (b"IDAT", good), end]), {"Ok"}).pixels == noise).all()

control = (b"acTL", struct.pack(">II", 1_000_000, 0)), (b"fcTL", struct.pack(">IIIIIHHBB", 0, 24, 24, 0, 0, 1, 10, 0, 0))
[claimed] = play([build([ihdr(24, 24), *control, (b"IDAT", good), end])], quota=4 * MIB)
assert (claimed.status, claimed.count) == ("Ok", 1), "a file with one frame of a million is its still image"
start = time.monotonic()
tiny = gif(1, 1, *[(0, 0, 1, 1)] * 70_000)
assert play([tiny], quota=4 * MIB)[0].status == "ErrTooManyFrames"
[long] = play([gif(1, 1, *[(0, 0, 1, 1)] * 5_000)], quota=MIB)
assert long.count == 5_000 and time.monotonic() - start < 20

progressive = saved(noise[..., 0], "JPEG", progressive=True, quality=30)
scan = progressive[progressive.rindex(b"\xff\xda"):-2]
check("10,000 scans", "Jpeg", progressive[:-2] + scan * 10_000 + b"\xff\xd9", {"ErrTooManyScans"})
check("fill bytes", "Jpeg", photo[:2] + b"\xff" * 4 * MIB + photo[2:], {"Ok"})
check("restart markers", "Jpeg", photo[:-2] + b"\xff\xd0" * MIB + b"\xff\xd9", {"Ok"})
circle = b"MM\0*\0\0\0\x08\0\1\x87\x69\0\4\0\0\0\1\0\0\0\x08\0\0\0\x08"
wide = b"MM\0*\0\0\0\x08\xff\xff" + b"\1\x0f\0\2\xff\xff\xff\xff\0\0\0\0" * 5_000
for exif in circle, wide, wide[:30]:
    block = b"Exif\0\0" + exif
    assert (check("Exif", "Jpeg", photo[:2] + b"\xff\xe1" + struct.pack(">H", len(block) + 2) + block + photo[2:], {"Ok"}).pixels == decode("Jpeg", [photo])[0].pixels).all()
    assert (check("Exif", "Png", build([ihdr(24, 24), (b"eXIf", exif), (b"IDAT", good), end]), {"Ok"}).pixels == noise).all()

inner = saved(noise, "WEBP", lossless=True)[12:]
for x, y, w, h in (0, 0, 24, 24), (5, 0, 24, 24), (0xFFFFFF, 0, 24, 24), (0, 0, 1 << 24, 1 << 24):
    frame = b"".join(struct.pack("<I", v)[:3] for v in (x, y, w - 1, h - 1, 10)) + b"\0" + inner
    head = b"\2\0\0\0" + struct.pack("<I", 23)[:3] * 2
    moved = play([riff((b"VP8X", head), (b"ANIM", bytes(6)), (b"ANMF", frame), (b"ANMF", frame))], quota=4 * MIB)[0]
    assert [f.status for f in moved.frames][:1] == (["Ok"] if (x, w) == (0, 24) else ["ErrFrameOutsideCanvas"]) or moved.status == "ErrFrameOutsideCanvas", (x, y, w, h, moved)

entry = struct.pack("<BBBBHHII", 24, 24, 0, 0, 1, 32, len(good), 6 + 16)
picture = saved(noise, "PNG")
check("65,535 icons in one place", "Ico", struct.pack("<HHH", 0, 1, 65535) + struct.pack("<BBBBHHII", 24, 24, 0, 0, 1, 32, len(picture), 6 + 16 * 65535) * 65535 + picture,
      {"Ok", "ErrInvalidHeader"})
check("one icon for 65,535", "Ico", struct.pack("<HHH", 0, 1, 65535) + entry + picture, {"ErrTruncatedHeader", "ErrInvalidHeader"})

# The largest size that a format can name, with a few bytes behind it
tail = bytes(64)
LARGEST = {
    "Png": build([ihdr(2**31 - 1, 2**31 - 1, 16), (b"IDAT", tail), end]),
    "Jpeg": photo[:photo.index(b"\xff\xc0") + 5] + b"\xff\xff\xff\xff" + photo[photo.index(b"\xff\xc0") + 9:],
    "Gif": gif(65535, 65535, (0, 0, 65535, 65535)),
    "Webp": riff((b"VP8X", b"\0" * 4 + b"\xff" * 6), (b"VP8L", lossless)),
    "Bmp": b"BM" + struct.pack("<IHHI", 54, 0, 0, 54) + struct.pack("<IiiHHIIiiII", 40, 2**31 - 1, 2**31 - 1, 1, 32, 0, 0, 0, 0, 0, 0) + tail,
    "Ico": struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, 104, 22) + struct.pack("<IiiHHIIiiII", 40, 2**31 - 1, 2**31 - 1, 1, 32, 0, 0, 0, 0, 0, 0) + tail,
    "Qoi": b"qoif" + struct.pack(">IIBB", 2**32 - 1, 2**32 - 1, 4, 0) + tail,
    "Tga": bytes([0, 0, 2]) + bytes(9) + struct.pack("<HHBB", 65535, 65535, 32, 8) + tail,
    "Netpbm": b"P6 99999999999 99999999999 65535\n" + tail,
}
LARGEST["Cur"] = LARGEST["Ico"][:2] + b"\2" + LARGEST["Ico"][3:]
assert set(LARGEST) == set(FORMATS) - {"Unknown"}
for form, file in LARGEST.items():
    got = check(f"the largest {form}", form, file, {"ErrInvalidDimensions", "ErrInvalidHeader", "ErrQuotaExceeded"}, quota=0)
    check(f"the largest {form}", form, file, {"ErrInvalidDimensions", "ErrInvalidHeader", "ErrQuotaExceeded"}, quota=1)

# --- Damaged files
fuzz = Program(Path(__file__).with_name("wp27_fuzz.npk"))
fuzz.no_floats()
small, soft = rng.integers(0, 256, (17, 23, 4), np.uint8), np.zeros((20, 31, 4), np.uint8)
soft[..., 0], soft[..., 1], soft[..., 3] = np.arange(31) * 8, np.arange(20)[:, None] * 12, 200
flat = soft // 64 * 64
rgb = small[..., :3], soft[..., :3], flat[..., :3]
deep = rng.integers(0, 65536, (11, 13, 4))
moving = [np.roll(soft, k, 1) for k in range(1, 4)]
colors = PIL.Image.fromarray(flat[..., :3]).quantize(16)


def palette(kind: str, **how) -> bytes:
    out = io.BytesIO()
    colors.save(out, kind, **how)
    return out.getvalue()


header = struct.pack("<IiiHHIIiiII", 40, 8, 4, 1, 8, 1, 0, 0, 0, 4, 0)
rle = b"BM" + struct.pack("<IHHI", 0, 0, 0, 70) + header + bytes(range(16)) + b"\3\1\0\0\0\5\1\2\3\1\2\0\0\0\0\2\1\1\4\2\0\0\0\1"
icons = [saved(small, "ICO", sizes=[(16, 12)]), saved(small, "ICO", sizes=[(16, 12), (8, 8)], bitmap_format="bmp")]
SEEDS = {
    "Png": [saved(soft, "PNG"), saved(rgb[1], "PNG"), saved(small, "PNG"), palette("PNG", transparency=2), png(deep, 6, 16, True), png(deep[..., :1] & 3, 0, 2, True),
            build([ihdr(24, 24), (b"cICP", b"\x09\1\0\1"), (b"iCCP", b"p\0\0" + zlib.compress(bytes(200))), (b"eXIf", circle), (b"IDAT", good[:200]), (b"IDAT", good[200:]), end])],
    "Jpeg": [saved(rgb[1], "JPEG", quality=70), saved(rgb[0], "JPEG", quality=30, subsampling=0), saved(rgb[1], "JPEG", progressive=True), saved(soft[..., 0], "JPEG", progressive=True),
             saved(rgb[1], "JPEG", restart_marker_blocks=1, exif=b"Exif\0\0" + circle), saved(rgb[2], "JPEG", optimize=True)],
    "Webp": [saved(soft, "WEBP", lossless=True), saved(small, "WEBP", lossless=True, exact=True), saved(flat, "WEBP", lossless=True), saved(rgb[1], "WEBP", quality=60),
             saved(soft, "WEBP", quality=20, alpha_quality=50), saved(rgb[0], "WEBP", quality=90, method=6)],
    "Gif": [palette("GIF"), saved(rgb[1], "GIF"), saved(small[..., 0], "GIF", interlace=1)],
    "Bmp": [saved(rgb[1], "BMP"), palette("BMP"), saved(small, "BMP"), rle],
    "Ico": icons, "Cur": [f[:2] + b"\2" + f[3:] for f in icons],
    "Qoi": images.encode("Qoi", [soft, small, flat]),
    "Tga": [saved(soft, "TGA"), saved(rgb[2], "TGA", compression="tga_rle"), saved(soft[..., 0], "TGA"), palette("TGA", compression="tga_rle")],
    "Netpbm": [saved(rgb[1], "PPM"), b"P2 # words\n9 7 300\n" + b"12 299 " * 32, b"P1 9 7\n" + b"0 1 1" * 21, b"P4 9 7\n" + bytes(range(14)), images.encode("Netpbm", [deep.astype(np.uint16)], "Rgba16Unorm")[0]],
}
MOVING = {"Png": [saved(soft, "PNG", moving, disposal=[0, 2, 1, 0], duration=20), saved(small, "PNG", [small[::-1], small], blend=[0, 1, 0])],
          "Gif": [saved(soft, "GIF", moving, disposal=[1, 2, 3, 0], loop=3), saved(rgb[1], "GIF", [m[..., :3] for m in moving])],
          "Webp": [saved(soft, "WEBP", moving, lossless=True), saved(soft, "WEBP", moving, quality=40)]}
assert set(SEEDS) == set(FORMATS) - {"Unknown"}


def harm(job: tuple[str, int, int, int, bytes], level: str = "O2", count: int = 0) -> tuple:
    """(format, seed, files, whether they move, file) -> the answer of tests/wp27_fuzz.npk"""
    form, seed, files, moves, file = job
    path = fuzz.folder / f"{level}-{seed}-{count}"
    path.write_bytes(struct.pack("<7q", len(file), FORMATS.index(form) if form in ("Tga", "Ico", "Cur") else 0, seed, count or files, MIB, moves,
                                 {"Png": 8, "Webp": 12, "Gif": 6, "Jpeg": 2, "Tga": 0}.get(form, 4)) + file)
    out = fuzz.run(path, level=level)
    path.unlink()
    good, total, slow = struct.unpack_from("<3q", out, 8)
    return good, total, slow, struct.unpack_from("<64q", out, 40)


jobs = []
for form, seeds in SEEDS.items():
    pool = [(f, 0) for f in seeds] + [(f, 1) for f in MOVING.get(form, [])]
    parts = [pool[k % len(pool)] for k in range(max(len(pool), 16))]
    jobs += [(form, 1000 * FORMATS.index(form) + k, -(-COUNT // len(parts)), moves, file) for k, (file, moves) in enumerate(parts)]
start = time.monotonic()
with ThreadPoolExecutor(os.cpu_count()) as pool:
    found = list(pool.map(harm, jobs))
    slow_build = list(pool.map(lambda j: (harm(j, "O0", 60), harm(j, "O2", 60)), jobs))
assert all(a == b for a, b in slow_build), "-O0 and -O2 differ"
for form in SEEDS:
    mine = [f for f, job in zip(found, jobs) if job[0] == form]
    counts = np.sum([f[3] for f in mine], 0)
    assert counts.sum() >= COUNT and not any(f[2] for f in mine), (form, "files that take more than a second")
    top = ", ".join(f"{STATUS[i]} {counts[i]:,}" for i in np.argsort(-counts)[:4] if counts[i])
    print(f"  {form}: {counts.sum():,} answers: {top}")
print(f"AT-IMG-21 PASS: the CVE reproducers, the bombs, and {sum(j[2] for j in jobs):,} damaged files in {time.monotonic() - start:.0f} s")
