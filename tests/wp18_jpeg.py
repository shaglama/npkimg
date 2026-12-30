#!/usr/bin/env python3
"""WP-18 and WP-19: JPEG (AT-IMG-14). Baseline and progressive files from Pillow, cjpeg, jpegtran and libjpeg-turbo's own test
images decode to exactly what `djpeg -dct int` makes of them, with every sampling that libjpeg reads. CMYK follows the model of the
blueprint. Files without tables, with an orientation or a profile, cut and damaged ones do what they should."""

from concurrent.futures import ThreadPoolExecutor
import io
from pathlib import Path
import struct
import subprocess
import tempfile

from corpora import corpus
from images import WARN, decode, probe
from suite import tool
import numpy as np
import PIL.Image

rng = np.random.default_rng(18)
DJPEG, CJPEG, JPEGTRAN = tool("djpeg"), tool("cjpeg"), tool("jpegtran")


def run(*command: str, data: bytes) -> bytes:
    return subprocess.run(command, input=data, stdout=subprocess.PIPE, check=True).stdout


def pnm(file: bytes) -> np.ndarray:
    magic, size, _, data = file.split(b"\n", 3)
    w, h = map(int, size.split())
    px = np.frombuffer(data, np.uint8).reshape(h, w, -1)
    return px[..., [0, 0, 0]] if magic == b"P5" else px


def reference(file: bytes) -> np.ndarray:
    return pnm(run(DJPEG, "-dct", "int", "-pnm", data=file))


def picture(w: int, h: int) -> np.ndarray:
    """Something with edges, colours and noise."""
    y, x = np.mgrid[:h, :w]
    px = np.stack([127 + 120 * np.sin(x / 9 + c) * np.cos(y / (7 + c)) for c in range(3)], -1) + rng.normal(0, 12, (h, w, 3))
    px[h // 3:h // 2, w // 4:w // 2] = rng.integers(0, 256, 3)
    return np.clip(px, 0, 255).astype(np.uint8)


def ppm(px: np.ndarray) -> bytes:
    return b"P6\n%d %d\n255\n" % (px.shape[1], px.shape[0]) + px.tobytes() if px.ndim == 3 else b"P5\n%d %d\n255\n" % px.shape[::-1] + px.tobytes()


files: dict[str, bytes] = {}
for w, h in (1, 1), (7, 9), (17, 33), (8, 8), (16, 16), (3, 40), (50, 2), (5, 5), (129, 65):
    px = picture(w, h)
    for quality in 1, 50, 95, 100:
        for sampling in 0, 1, 2:
            out = io.BytesIO()
            PIL.Image.fromarray(px).save(out, "JPEG", quality=quality, subsampling=sampling, progressive=bool(quality % 2), optimize=quality == 95)
            files[f"pillow {w}x{h} q{quality} s{sampling}"] = out.getvalue()
        files[f"grey {w}x{h} q{quality}"] = run(CJPEG, "-quality", str(quality), *["-progressive"] * (quality < 60), data=ppm(px[..., 1]))
for name in "1x1", "2x1", "2x2", "1x2", "4x1", "1x4", "4x2", "2x4", "4x4", "3x1", "1x3", "3x3", "2x3", "2x2,1x2,2x1", "2x1,1x1,1x2", "1x1,2x2,2x2", "2x2,2x1,1x1":
    for w, h in (45, 37), (64, 48), (3, 3), (6, 70):
        for more in [], ["-progressive"], ["-restart", "1"], ["-restart", "3B", "-progressive"], ["-optimize"]:
            for quality in "75", "92":
                try:
                    files[f"cjpeg {name} {w}x{h} {' '.join(more)} q{quality}"] = run(CJPEG, "-quality", quality, "-sample", name, *more, data=ppm(picture(w, h)))
                except subprocess.CalledProcessError:
                    assert "3" in name or name == "4x4", name           # more than ten blocks in an MCU
large = {"baseline": [], "progressive": ["-progressive"], "restart": ["-restart", "2"]}
for name, more in large.items():
    files[f"1024x768 {name}"] = run(CJPEG, "-quality", "90", *more, data=ppm(picture(1024, 768)))
source = files["cjpeg 2x2 64x48  q92"]
with tempfile.TemporaryDirectory() as tmp:
    scans = Path(tmp) / "scans"                                # a sequential file with a scan for each component, in another order
    for name, script in ("apart", "2;\n0;\n1;\n"), ("two scans", "0;\n1 2;\n"):
        scans.write_text(script)
        files[f"baseline, {name}"] = run(JPEGTRAN, "-scans", str(scans), data=source)
files["jpegtran progressive"] = run(JPEGTRAN, "-progressive", "-copy", "all", data=source)
files["jpegtran grey"] = run(JPEGTRAN, "-grayscale", data=source)
for path in sorted(corpus("jpeg").glob("*.jpg")):
    files[path.name] = path.read_bytes()
arithmetic, deep = files.pop("testimgari.jpg"), files.pop("monkey12.jpg")
with ThreadPoolExecutor() as jobs:
    wants = dict(zip(files, jobs.map(reference, files.values())))
for name, got in zip(files, decode("Unknown", list(files.values()))):
    want = wants[name]
    assert got.status == "Ok" and not got.warnings and got.pixels.shape[:2] == want.shape[:2], (name, got[:4])
    off = np.abs(got.pixels[..., :3].astype(int) - want).max()
    assert off == 0 and (got.pixels[..., 3] == 255).all(), (name, off)
print(f"{len(files)} files are what djpeg makes of them, to the last bit")


# --- Segments: taking a file apart and putting it together again
def segments(file: bytes) -> list[tuple[int, bytes]]:
    """Kind and data. A scan has its coded data behind its header, up to the next marker that isn't a restart."""
    out, at = [], 2
    while file[at + 1] != 0xD9:
        kind, n = file[at + 1], int.from_bytes(file[at + 2:at + 4])
        end = at + 2 + n
        if kind == 0xDA:
            while not (file[end] == 0xFF and file[end + 1] not in (0, *range(0xD0, 0xD8))):
                end += 1
        out.append((kind, file[at + 4:end]))
        at = end
    return out


def join(parts: list[tuple[int, bytes]], end: bytes = b"\xff\xd9") -> bytes:
    out = b"\xff\xd8"
    for kind, data in parts:
        n = 1 + 2 * data[0] + 3 if kind == 0xDA else len(data)
        out += bytes([0xFF, kind]) + (n + 2).to_bytes(2) + data
    return out + end


photo = picture(61, 45)
plain = run(CJPEG, "-quality", "85", data=ppm(photo))
assert join(segments(plain)) == plain
want = reference(plain)

# Without DHT the tables of Annex K count, as in Motion JPEG. cjpeg writes just those.
bare = join([s for s in segments(plain) if s[0] != 0xC4])
assert (decode("Jpeg", [bare])[0].pixels[..., :3] == want).all()

# --- CMYK and YCCK, by the model of the blueprint on what djpeg gives for the four components
ink = np.concatenate([picture(40, 30), rng.integers(0, 256, (30, 40, 1), np.uint8)], -1)
out = io.BytesIO()
PIL.Image.fromarray(ink, "CMYK").save(out, "JPEG", quality=95, subsampling=0)
cmyk = out.getvalue()                                   # Pillow writes an Adobe segment with transform 0 and inverted inks
stored = 255 - np.asarray(PIL.Image.open(io.BytesIO(cmyk))).astype(int)      # and inverts them again when it reads them


def with_adobe(file: bytes, transform: int | None) -> bytes:
    parts = [s for s in segments(file) if s[0] != 0xEE]
    return join(([] if transform is None else [(0xEE, b"Adobe\0\x64\0\0\0\0" + bytes([transform]))]) + parts)


def multiplied(c: np.ndarray, k: np.ndarray) -> np.ndarray:
    return (2 * c * k + 255) // 510


full = multiplied(stored[..., :3], stored[..., 3:])
y, u, v = stored[..., 0], stored[..., 1] - 128, stored[..., 2] - 128
rgb = np.clip(np.stack([y + ((91881 * v + 32768) >> 16), y + ((-22554 * u - 46802 * v + 32768) >> 16), y + ((116130 * u + 32768) >> 16)], -1), 0, 255)
for file, model in ((with_adobe(cmyk, 0), full), (with_adobe(cmyk, None), multiplied(255 - stored[..., :3], 255 - stored[..., 3:])),
                    (with_adobe(cmyk, 2), multiplied(255 - rgb, stored[..., 3:]))):
    [got] = decode("Jpeg", [file])
    assert got.status == "Ok" and (got.pixels[..., :3] == model).all() and (got.pixels[..., 3] == 255).all()
assert (decode("Jpeg", [cmyk])[0].pixels[..., :3] == np.asarray(PIL.Image.open(io.BytesIO(cmyk)).convert("RGB"))).mean() > 0.9

# Three components are RGB when Adobe's segment says so, or their names do.
rgb_file = run(CJPEG, "-rgb", "-quality", "90", data=ppm(photo))
named = segments(rgb_file)
assert (decode("Jpeg", [rgb_file])[0].pixels[..., :3] == reference(rgb_file)).all()
no_marks = join([s for s in named if s[0] not in (0xE0, 0xEE)])
assert (decode("Jpeg", [no_marks])[0].pixels[..., :3] == reference(no_marks)).all()
for transform in 0, 1:
    file = with_adobe(join([s for s in segments(plain) if s[0] != 0xE0]), transform)
    assert (decode("Jpeg", [file])[0].pixels[..., :3] == reference(file)).all()

# --- Exif and ICC
TURNS = [None, lambda p: p, lambda p: p[:, ::-1], lambda p: p[::-1, ::-1], lambda p: p[::-1], lambda p: p.swapaxes(0, 1),
         lambda p: np.rot90(p, -1), lambda p: np.rot90(p, 2).swapaxes(0, 1), lambda p: np.rot90(p)]
parts = segments(plain)
for o in range(1, 9):
    for order in "<>":
        tiff = {"<": b"II*\0", ">": b"MM\0*"}[order] + struct.pack(order + "IHHHIHH", 8, 1, 274, 3, 1, o, 0) + bytes(4)
        [got] = decode("Jpeg", [join([(0xE1, b"Exif\0\0" + tiff), *parts])])
        assert (got.pixels[..., :3] == TURNS[o](want)).all(), (o, order)
ring = b"Exif\0\0II*\0" + struct.pack("<IHHHIHHI", 8, 1, 271, 3, 1, 5, 0, 8)            # a directory that names itself as the next
assert (decode("Jpeg", [join([(0xE1, ring), *parts])])[0].pixels[..., :3] == want).all()
profile = struct.pack(">I", 150_000) + rng.integers(0, 256, 149_996, np.uint8).tobytes()
pieces = [profile[i:i + 65519] for i in range(0, len(profile), 65519)]
marked = [(0xE2, b"ICC_PROFILE\0" + bytes([i + 1, len(pieces)]) + p) for i, p in enumerate(pieces)]
[got, wrong] = decode("Jpeg", [join(marked + parts), join(marked[1:] + parts)])
assert got.warnings == WARN["color"] and wrong.warnings == WARN["color"] | WARN["chunk"] and (got.pixels == wrong.pixels).all()

# --- What can't be read
assert [g.status for g in decode("Jpeg", [arithmetic, deep])] == ["ErrUnsupportedJpegArithmeticOrLossless", "ErrUnsupportedJpegPrecision"]
progressive = run(CJPEG, "-quality", "85", "-progressive", data=ppm(photo))
pro = segments(progressive)
last = [s for s in pro if s[0] == 0xDA][-1]
many = join([s for s in pro if s[0] != 0xDA] + [s for s in pro if s[0] == 0xDA][:1] * 65)
frame = next(d for k, d in parts if k == 0xC0)
quant = next(d for k, d in parts if k == 0xDB)


def swap(kind: int, data: bytes, source: list = parts) -> bytes:
    done = False
    new = []
    for k, d in source:
        new.append((k, data) if k == kind and not done else (k, d))
        done |= k == kind
    return join(new)


bad = {many: "ErrTooManyScans", swap(0xDB, quant[:5] + b"\0" + quant[6:]): "ErrInvalidQuantTable", swap(0xDB, b"\7" + quant[1:]): "ErrInvalidQuantTable",
       join([s for s in parts if s[0] != 0xDB]): "ErrInvalidQuantTable", swap(0xC4, b"\0" + bytes([3] + [0] * 15) + b"abc"): "ErrInvalidHuffmanTable",
       swap(0xC4, b"\0" + bytes([0, 2] + [0] * 14) + b"a"): "ErrInvalidHuffmanTable", swap(0xC0, frame[:1] + bytes(4) + frame[5:]): "ErrInvalidDimensions",
       swap(0xC0, frame[:7] + b"\x51" + frame[8:]): "ErrInvalidHeader", swap(0xC0, frame[:7] + b"\0" + frame[8:]): "ErrInvalidHeader",
       swap(0xC0, frame[:1] + b"\xff\xff\xff\xff" + frame[5:]): "ErrInvalidDimensions", join([s for s in parts if s[0] != 0xDA]): "ErrTruncatedData",
       join([s for s in parts if s[0] != 0xC0]): "ErrTruncatedHeader", join(parts + [(0xC0, frame)]): "Ok", join([(0xC0, frame), *parts]): "ErrInvalidHeader",
       swap(0xDA, b"\3\1\0\2\x11\2\x11\0\x3f\0", parts): "ErrInvalidHeader", swap(0xDA, b"\1\7\0\0\x3f\0", parts): "ErrInvalidHeader"}
for header in (0, 5, 0), (5, 3, 0), (1, 64, 0), (0, 0, 0x31), (0, 0, 0xEE):        # Ss, Se, Ah and Al
    scan = next(d for k, d in pro if k == 0xDA)
    bad[swap(0xDA, scan[:1 + 2 * scan[0]] + bytes(header) + scan[4 + 2 * scan[0]:], pro)] = "ErrInvalidHeader"
for (file, status), got in zip(bad.items(), decode("Jpeg", list(bad))):
    assert got.status == status, (file[:30], got.status, status)

# --- Cut anywhere, a file is an error or a picture whose beginning is right.
for file in plain, progressive, files["cjpeg 2x2 45x37 -restart 1 q75"]:
    cuts = [file[:n] for n in range(len(file) - 2)]
    whole = decode("Jpeg", [file])[0].pixels
    statuses = []
    for n, got in enumerate(decode("Jpeg", cuts, both=False)):
        statuses.append(got.status)
        assert got.status in ("ErrTruncatedHeader", "ErrTruncatedData", "ErrInvalidQuantTable") or got.status == "Ok" and got.warnings in (0, WARN["missing"]), (n, got[:4])
    assert statuses[0] == "ErrTruncatedHeader" and statuses[-1] == "Ok" and statuses.count("Ok") > len(file) // 3
    late = decode("Jpeg", [file[:-len(file) // 5]])[0]
    assert late.warnings == WARN["missing"], late[:4]
    assert file == progressive or (late.pixels[:15] == whole[:15]).all(), np.argwhere((late.pixels != whole).any(-1))[:3]
# Garbage between two restart markers spoils only what is between them.
marks = run(CJPEG, "-quality", "85", "-restart", "1", data=ppm(photo))                 # one row of MCUs each
at = [i for i in range(len(marks) - 1) if marks[i] == 0xFF and 0xD0 <= marks[i + 1] <= 0xD7]
hurt = marks[:at[0] + 2] + b"\x12" * (at[1] - at[0] - 2) + marks[at[1]:]
[whole, got] = decode("Jpeg", [marks, hurt])
assert got.status == "Ok" and (got.pixels[:15] == whole.pixels[:15]).all() and (got.pixels[33:] == whole.pixels[33:]).all() and not (got.pixels == whole.pixels).all()

# --- Memory: a large baseline file in strips
big = run(CJPEG, "-quality", "80", data=ppm(np.tile(picture(512, 512), (8, 8, 1))))
[small] = decode("Jpeg", [big], "Bgra8Premul", 2, quota=16 << 20, both=False)
[whole] = decode("Jpeg", [big], quota=80 << 20, both=False)
assert small.status == "Ok" and small.pixels.shape == (1024, 1024, 4) and whole.status == "Ok"
light = np.where(whole.pixels <= 10, whole.pixels / 255 / 12.92, ((whole.pixels / 255 + 0.055) / 1.055) ** 2.4)[..., :3].reshape(1024, 4, 1024, 4, 3).mean((1, 3))
mean = np.where(light <= 0.0031308, light * 12.92, 1.055 * light ** (1 / 2.4) - 0.055) * 255
assert np.abs(small.pixels[..., [2, 1, 0]] - mean).max() <= 1
assert decode("Jpeg", [run(JPEGTRAN, "-progressive", data=big)], reduce=2, quota=16 << 20, both=False)[0].status == "ErrQuotaExceeded"
assert probe([plain, cmyk, files["jpegtran grey"]]) == [("Ok", "Jpeg", 61, 45, 8, 3, False, False), ("Ok", "Jpeg", 40, 30, 8, 4, False, False), ("Ok", "Jpeg", 64, 48, 8, 1, False, False)]
print("WP-18, WP-19 PASS: JPEG")
