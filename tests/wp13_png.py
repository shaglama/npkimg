#!/usr/bin/env python3
"""WP-13: PNG (AT-IMG-09, AT-IMG-10). Every file of PngSuite against Pillow and pypng, 16-bit and interlaced images of all
small sizes, the encoder read back by others, colour spaces against exact arithmetic, and files with every kind of damage."""

import io
import struct
import sys
import zlib

from corpora import corpus
from images import WARN, decode, encode
from suite import ROOT
import numpy as np
import PIL.Image
import png as pypng

sys.path.insert(0, str(ROOT / "tools"))
import gen_srgb_lut as lut

rng = np.random.default_rng(13)
MARK = b"\x89PNG\r\n\x1a\n"


def chunk(kind: bytes, data: bytes, damage: int = 0) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) ^ damage)


def chunks(file: bytes) -> list[tuple[bytes, bytes]]:
    out, at = [], 8
    while at < len(file):
        n = int.from_bytes(file[at:at + 4])
        out.append((file[at + 4:at + 8], file[at + 8:at + 8 + n]))
        at += 12 + n
    return out


def build(parts: list[tuple[bytes, bytes]]) -> bytes:
    return MARK + b"".join(chunk(*p) for p in parts)


def pillow(file: bytes) -> np.ndarray:
    return np.asarray(PIL.Image.open(io.BytesIO(file)).convert("RGBA"))


def samples16(file: bytes) -> np.ndarray:
    """RGBA of 16 bits as pypng reads the samples of the file."""
    w, h, rows, info = pypng.Reader(bytes=file).read()
    top = 2 ** info["bitdepth"] - 1
    px = np.array([list(r) for r in rows], np.int64).reshape(h, w, info["planes"])
    grey = info["planes"] < 3
    alpha = px[..., -1:] if info["alpha"] else np.full((h, w, 1), top)
    rgb = px[..., [0, 0, 0]] if grey else px[..., :3]
    if "transparent" in info and not info["alpha"]:
        key = np.atleast_1d(info["transparent"])
        alpha = np.where((px == key).all(-1, keepdims=True), 0, alpha)
    return np.concatenate([rgb, alpha], -1) * 65535 // top


# --- PngSuite
files = {path.stem: path.read_bytes() for path in sorted(corpus("pngsuite").glob("*.png")) if path.stem != "PngSuite"}
valid = {name: file for name, file in files.items() if name[0] != "x"}
broken = {name: file for name, file in files.items() if name[0] == "x"}
assert len(valid) == 161 and len(broken) == 14, (len(valid), len(broken))
eight = decode("Png", list(valid.values()))
sixteen = decode("Png", list(valid.values()), "Rgba16Unorm")
for (name, file), got, wide in zip(valid.items(), eight, sixteen):
    assert got.status == wide.status == "Ok", (name, got.status)
    if file[24] == 16:
        want = samples16(file)
        assert (wide.pixels == want).all(), name
        want = (want * 255 + 32895) >> 16
    else:
        # Pillow compares the key colour of grey files of fewer than 8 bits with samples that it has widened before.
        want = pillow(file) if name != "tbbn0g04" else samples16(file) // 257
        assert (wide.pixels == want.astype(int) * 257).all(), name
    assert (got.pixels == want).all(), name
    parts = dict(chunks(file))
    other = not 45000 <= int.from_bytes(parts.get(b"gAMA", b"\0\0\xb1\x8f")) <= 46000 or b"cHRM" in parts and name.startswith("cc")
    assert got.warnings == (WARN["color"] if other else 0), (name, got.warnings)
wrong = {name: got.status for name, got in zip(broken, decode("Png", list(broken.values())))}
assert wrong == {"xc1n0g08": "ErrInvalidPngColorBitDepth", "xc9n2c08": "ErrInvalidPngColorBitDepth", "xcrn0g04": "ErrUnknownFormat", "xcsn0g01": "ErrPngChecksum",
                 "xd0n2c08": "ErrInvalidPngColorBitDepth", "xd3n2c08": "ErrInvalidPngColorBitDepth", "xd9n2c08": "ErrInvalidPngColorBitDepth",
                 "xdtn0g01": "ErrTruncatedData", "xhdn0g08": "ErrPngChecksum", "xlfn0g04": "ErrUnknownFormat", "xs1n0g01": "ErrUnknownFormat",
                 "xs2n0g01": "ErrUnknownFormat", "xs4n0g01": "ErrUnknownFormat", "xs7n0g01": "ErrUnknownFormat"}, wrong


# --- Files written here: every kind and depth, interlaced and not, at every width up to 40, with split data and a key colour
def filtered(rows: list[bytes], step: int) -> bytes:
    """Rows with a random filter each."""
    out, above = b"", bytes(len(rows[0]) if rows else 0)
    for row in rows:
        f = int(rng.integers(0, 5))
        line = np.frombuffer(row, np.uint8).astype(int)
        a = np.concatenate([np.zeros(step, int), line[:-step]])[:len(line)]
        b = np.frombuffer(above, np.uint8).astype(int)
        c = np.concatenate([np.zeros(step, int), b[:-step]])[:len(line)]
        p = a + b - c
        paeth = np.where((abs(p - a) <= abs(p - b)) & (abs(p - a) <= abs(p - c)), a, np.where(abs(p - b) <= abs(p - c), b, c))
        out += bytes([f]) + ((line - (0, a, b, (a + b) // 2, paeth)[f]) % 256).astype(np.uint8).tobytes()
        above = row
    return out


def png(px: np.ndarray, kind: int, depth: int, laced: bool, extra: list[tuple[bytes, bytes]] = [], pieces: int = 1) -> bytes:
    """`px` has the stored samples, height x width x samples."""
    h, w, n = px.shape

    def packed(part: np.ndarray) -> list[bytes]:
        if depth == 16:
            return [row.astype(">u2").tobytes() for row in part]
        if depth == 8:
            return [row.astype(np.uint8).tobytes() for row in part]
        bits = (part[..., None] >> np.arange(depth - 1, -1, -1) & 1).reshape(part.shape[0], -1).astype(np.uint8)
        return [row.tobytes() for row in np.packbits(bits, axis=1)]

    step = max(1, n * depth // 8)
    if laced:
        passes = [(0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)]
        data = b"".join(filtered(packed(px[y::dy, x::dx]), step) for x, y, dx, dy in passes if px[y::dy, x::dx].size)
    else:
        data = filtered(packed(px), step)
    z = zlib.compress(data, int(rng.integers(0, 10)))
    cuts = sorted(rng.integers(0, len(z) + 1, pieces - 1).tolist())
    idat = [(b"IDAT", z[a:b]) for a, b in zip([0, *cuts], [*cuts, len(z)])]
    return build([(b"IHDR", struct.pack(">IIBBBBB", w, h, depth, kind, 0, 0, laced)), *extra, *idat, (b"IEND", b"")])


KINDS = {0: (1, (1, 2, 4, 8, 16)), 2: (3, (8, 16)), 3: (1, (1, 2, 4, 8)), 4: (2, (8, 16)), 6: (4, (8, 16))}
files, wants = [], []
for w in range(1, 41):
    for kind, (n, depths) in KINDS.items():
        for depth in depths:
            for laced in False, True:
                h = int(rng.integers(1, 20))
                px = rng.integers(0, 1 << depth, (h, w, n))
                extra, top = [], (1 << depth) - 1
                full = np.full((h, w, 1), top)
                rgba = np.concatenate([px[..., [0, 0, 0]] if n < 3 else px[..., :3], px[..., n - 1:] if n in (2, 4) else full], -1)
                if kind == 3:
                    colors = int(rng.integers(1, top + 2))
                    px = px % colors
                    table = rng.integers(0, 256, (colors, 4))
                    clear = int(rng.integers(0, colors + 1))
                    table[clear:, 3] = 255
                    extra = [(b"PLTE", table[:, :3].astype(np.uint8).tobytes())] + [(b"tRNS", table[:clear, 3].astype(np.uint8).tobytes())] * bool(clear)
                    rgba, top = table[px[..., 0]], 255
                elif kind in (0, 2) and w % 2:
                    key = px[h // 2, w // 2]                    # a colour that occurs, and at 16 bits one beside it that differs in the last bit
                    px[0, 0] = key ^ 1 if depth > 1 else px[0, 0]
                    rgba[0, 0, :3] = px[0, 0]
                    extra = [(b"tRNS", key.astype(">u2").tobytes())]
                    rgba[..., 3] = np.where((px == key).all(-1), 0, rgba[..., 3])
                files.append(png(px, kind, depth, laced, extra, w % 5 + 1))
                wants.append((rgba, top))
for out, full in ("Rgba8Srgb", 255), ("Rgba16Unorm", 65535):
    for file, got, (want, top) in zip(files, decode("Png", files, out), wants):
        assert got.status == "Ok" and not got.warnings, (file[16:29], got[:4])
        if top != full:
            want = (want * 255 + 32895) >> 16 if top == 65535 else want * full // top if full == 255 else want * 255 // top * 257
        assert (got.pixels == want).all(), (out, file[16:29].hex())
print(f"{len(files)} files of every kind, depth and width up to 40 decode to their samples")

# --- The encoder
names = [name for name in valid if name[0] in "bcfgostz"]
for source in "Rgba8Srgb", "Rgba16Unorm":
    pictures = [got.pixels for name, got in zip(valid, eight if source == "Rgba8Srgb" else sixteen) if name in names]
    pictures += [rng.integers(0, 256, (300, 500, 4)).astype(pictures[0].dtype), np.zeros((1, 1, 4), pictures[0].dtype)]       # several IDAT chunks
    for level in 1, 6:
        mine = encode("Png", pictures, source, level)           # -O0 and -O2 write the same bytes
        for p, file in zip(pictures, mine):
            opaque = (p[..., 3] == np.iinfo(p.dtype).max).all()
            assert file[25] == (2 if opaque else 6) and all(len(d) <= 65536 for _, d in chunks(file))
            assert [k for k, _ in chunks(file)][:2] == [b"IHDR", b"sRGB"] and file.endswith(chunk(b"IEND", b""))
            assert ((pillow(file) if p.dtype == np.uint8 else samples16(file)) == p).all()
        assert mine == encode("Png", pictures, source, level, both=False)
        for p, got in zip(pictures, decode("Png", mine, source)):
            assert got.status == "Ok" and not got.warnings and (got.pixels == p).all()
for source, n, kind in ("R8Unorm", 1, 0), ("Rg8Unorm", 2, 4), ("Rgb8Srgb", 3, 2):
    p = rng.integers(0, 256, (33, 77, n), np.uint8)
    [file] = encode("Png", [p], source, 6)
    assert file[25] == kind and (np.array([list(r) for r in pypng.Reader(bytes=file).read()[2]]).reshape(p.shape) == p).all(), source
half = rng.integers(0, 256, (20, 30, 4), np.uint8)
half[..., :3] = np.minimum(half[..., :3], half[..., 3:])
[file] = encode("Png", [half], "Bgra8Premul", 6)
[back] = decode("Png", [file], "Bgra8Premul")
assert (back.pixels == half).all(), "a premultiplied surface survives a PNG file"

# --- Colour spaces
base = valid["basn2c08"]
parts = [p for p in chunks(base) if p[0] != b"gAMA"]


def with_chunk(kind: bytes, data: bytes, more: list = []) -> bytes:
    return build([parts[0], (kind, data), *more, *parts[1:]])


plain = pillow(base)
profile = bytes(rng.integers(0, 256, 3000, np.uint8))
profile = struct.pack(">I", 3000) + profile[4:]
iccp = (b"iCCP", b"a name\0\0" + zlib.compress(profile))
kept = {"PQ": with_chunk(b"cICP", bytes([9, 16, 0, 1])), "HLG": with_chunk(b"cICP", bytes([9, 18, 0, 1])), "narrow": with_chunk(b"cICP", bytes([1, 13, 0, 0])),
        "icc": with_chunk(*iccp), "gamma": with_chunk(b"gAMA", struct.pack(">I", 60000)), "icc over srgb": with_chunk(b"sRGB", b"\0", [iccp])}
for name, got in zip(kept, decode("Png", list(kept.values()))):
    assert got.status == "Ok" and got.warnings == WARN["color"] and (got.pixels == plain).all(), (name, got[:4])
same = {"srgb": with_chunk(b"sRGB", b"\0", [(b"gAMA", struct.pack(">I", 60000))]), "cicp srgb": with_chunk(b"cICP", bytes([1, 13, 0, 1]), [iccp]),
        "gamma": with_chunk(b"gAMA", struct.pack(">I", 45455))}
for name, got in zip(same, decode("Png", list(same.values()))):
    assert got.status == "Ok" and not got.warnings and (got.pixels == plain).all(), (name, got[:4])
for primaries, space in (9, "BT2020"), (12, "P3"), (1, "BT709"):
    for transfer in 13, 1, 8:
        if (primaries, transfer) in ((1, 13), (1, 1)):
            continue
        [got] = decode("Png", [with_chunk(b"cICP", bytes([primaries, transfer, 0, 1]))])
        exact = np.array(lut.times(lut.inverse(lut.to_xyz("BT709")), lut.to_xyz(space)), float)
        v = plain[..., :3] / 255
        light = v if transfer == 8 else np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
        l = np.clip(light @ exact.T, 0, 1)
        want = np.where(l <= 0.0031308, l * 12.92, 1.055 * l ** (1 / 2.4) - 0.055) * 255
        assert got.status == "Ok" and not got.warnings and np.abs(got.pixels[..., :3] - want).max() <= 1, (space, transfer)

# --- Damage. Each has its own status, and metadata that is damaged costs only itself.
ihdr, data = parts[0], b"".join(d for k, d in parts if k == b"IDAT")
raw = zlib.decompress(data)
idat, iend = (b"IDAT", data), (b"IEND", b"")
indexed = (b"IHDR", struct.pack(">IIBBBBB", 32, 32, 1, 3, 0, 0, 0))
flat = (b"IDAT", zlib.compress(bytes(32 * 5)))
bad = {"second IHDR": ([ihdr, ihdr, idat, iend], "ErrPngChunkOrder"), "IHDR late": ([(b"gAMA", bytes(4)), ihdr, idat, iend], "ErrPngChunkOrder"),
       "split IDAT": ([ihdr, (b"IDAT", data[:50]), (b"tEXt", b"x\0y"), (b"IDAT", data[50:]), iend], "ErrPngChunkOrder"),
       "late PLTE": ([ihdr, idat, (b"PLTE", bytes(3)), iend], "ErrPngChunkOrder"), "two PLTE": ([ihdr, (b"PLTE", bytes(3)), (b"PLTE", bytes(3)), idat, iend], "ErrPngChunkOrder"),
       "one byte short": ([ihdr, (b"IDAT", zlib.compress(raw[:-1])), iend], "ErrCompressedSizeMismatch"), "one byte long": ([ihdr, (b"IDAT", zlib.compress(raw + b"x")), iend], "ErrCompressedSizeMismatch"),
       "bomb": ([ihdr, (b"IDAT", zlib.compress(raw + bytes(10**7))), iend], "ErrCompressedSizeMismatch"), "cut stream": ([ihdr, (b"IDAT", data[:-60]), iend], "ErrTruncatedData"),
       "bad Adler": ([ihdr, (b"IDAT", data[:-1] + bytes([data[-1] ^ 1])), iend], "ErrCorruptData"), "bad deflate": ([ihdr, (b"IDAT", data[:9] + b"\xff" * 99), iend], "ErrCorruptData"),
       "no palette": ([indexed, flat, iend], "ErrInvalidPalette"), "long palette": ([indexed, (b"PLTE", bytes(9)), flat, iend], "ErrInvalidPalette"),
       "odd palette": ([indexed, (b"PLTE", bytes(4)), flat, iend], "ErrInvalidPalette"), "empty palette": ([indexed, (b"PLTE", b""), flat, iend], "ErrInvalidPalette"),
       "filter 5": ([ihdr, (b"IDAT", zlib.compress(b"\5" + raw[1:])), iend], "ErrInvalidPngFilter"), "unknown critical": ([ihdr, (b"ABCD", b""), idat, iend], "ErrUnsupportedFormat"),
       "no data": ([ihdr, iend], "ErrTruncatedData"), "huge": ([(b"IHDR", struct.pack(">IIBBBBB", 2**31 - 1, 2**31 - 1, 16, 6, 0, 0, 0)), idat, iend], "ErrInvalidDimensions"),
       "large": ([(b"IHDR", struct.pack(">IIBBBBB", 16384, 4096, 16, 6, 0, 0, 0)), idat, iend], "ErrQuotaExceeded"),
       "interlace 2": ([(b"IHDR", ihdr[1][:12] + b"\2"), idat, iend], "ErrInvalidHeader")}
for (name, (_, want)), got in zip(bad.items(), decode("Png", [build(p) for p, _ in bad.values()])):
    assert got.status == want, (name, got.status, want)
mild = {"trailing data": ([ihdr, (b"IDAT", data + b"more"), iend], WARN["trailing"]), "another IDAT": ([ihdr, idat, (b"IDAT", b"x"), iend], WARN["trailing"]),
        "empty IDATs": ([ihdr, (b"IDAT", b""), idat, (b"IDAT", b""), iend], 0), "no IEND": ([ihdr, idat], 0), "no Adler": ([ihdr, (b"IDAT", data[:-4]), iend], WARN["missing"]),
        "tRNS late": ([ihdr, idat, (b"tRNS", bytes(6)), iend], WARN["chunk"]), "cICP of YCbCr": ([ihdr, (b"cICP", bytes([1, 13, 1, 1])), idat, iend], WARN["chunk"]),
        "icc too large": ([ihdr, (b"iCCP", b"n\0\0" + zlib.compress(struct.pack(">I", 2**23) + bytes(2**23 - 4))), idat, iend], WARN["chunk"] | WARN["color"])}
for (name, (_, want)), got in zip(mild.items(), decode("Png", [build(p) for p, _ in mild.values()])):
    assert got.status == "Ok" and got.warnings == want and (got.pixels == plain).all(), (name, got[:4])
crooked = MARK + chunk(*ihdr) + chunk(b"tRNS", bytes(6), 1) + chunk(*idat) + chunk(*iend)
assert decode("Png", [crooked])[0].warnings == WARN["chunk"]
cut = decode("Png", [base[:n] for n in range(len(base))])
assert {g.status for g in cut[:33]} == {"ErrTruncatedHeader"} and {g.status for g in cut[33:-30]} == {"ErrTruncatedData"} and cut[-1].status == "Ok"
for got in cut[-30:]:           # from some place on, no pixel is missing any more
    assert got.status == "ErrTruncatedData" or (got.pixels == plain).all() and got.warnings in (WARN["color"], WARN["color"] | WARN["missing"]), got[:4]
index = build([indexed, (b"PLTE", b"\1\2\3"), (b"IDAT", zlib.compress(b"\0\x80\0\0\0" * 32)), iend])
[got] = decode("Png", [index])
assert got.warnings == WARN["index"] and got.pixels[0, 0].tolist() == [0, 0, 0, 255] and got.pixels[0, 1].tolist() == [1, 2, 3, 255]
print("WP-13 PASS: PngSuite, files of every kind, the encoder, colour spaces and damage")
