#!/usr/bin/env python3
"""WP-07: what a file is, from its first bytes (AT-IMG-06). One and more files of every format, whole and cut at every length:
a header that isn't complete is said to be cut, and from its last byte on the answer is that of the whole file."""

import io
import struct

from corpora import corpus
from images import FORMATS, probe
import numpy as np
import PIL.Image

rng = np.random.default_rng(7)
W, H = 37, 23


def written(mode: str, kind: str, frames: int = 1, **how) -> bytes:
    depth = len(PIL.Image.new(mode, (1, 1)).getbands())
    pictures = [PIL.Image.fromarray(rng.integers(0, 256, (H, W, depth), np.uint8).squeeze(), None if mode != "P" else "P") for _ in range(frames)]
    if mode == "P":
        for p in pictures:
            p.putpalette(rng.integers(0, 256, 768, np.uint8).tobytes())
    out = io.BytesIO()
    more = dict(save_all=True, append_images=pictures[1:], duration=50) if frames > 1 else {}
    pictures[0].save(out, kind, **more, **how)
    return out.getvalue()


exif = PIL.Image.Exif()
exif[274], exif[270] = 6, "words " * 40
icon = written("RGBA", "ICO", sizes=[(16, 10)])
rows = bytes(W * H * 4)
FILES = {
    "png": (written("RGB", "PNG"), "Png", W, H, 8, 3, False, False),
    "png with alpha": (written("RGBA", "PNG", exif=exif), "Png", W, H, 8, 4, True, False),
    "png of colours": (written("P", "PNG", transparency=3), "Png", W, H, 8, 4, True, False),
    "png that moves": (written("RGB", "PNG", 3), "Png", W, H, 8, 3, False, True),
    "gif": (written("P", "GIF"), "Gif", W, H, 8, 3, False, False),
    "gif that moves": (written("P", "GIF", 3), "Gif", W, H, 8, 3, False, True),
    "jpeg": (written("RGB", "JPEG"), "Jpeg", W, H, 8, 3, False, False),
    "jpeg of greys": (written("L", "JPEG"), "Jpeg", W, H, 8, 1, False, False),
    "progressive jpeg": (written("RGB", "JPEG", progressive=True, exif=exif, comment=b"\xff" * 99), "Jpeg", W, H, 8, 3, False, False),
    "webp": (written("RGB", "WEBP"), "Webp", W, H, 8, 3, False, False),
    "webp with alpha": (written("RGBA", "WEBP", exif=exif.tobytes()), "Webp", W, H, 8, 4, True, False),
    "lossless webp": (written("RGBA", "WEBP", lossless=True), "Webp", W, H, 8, 4, True, False),
    "webp that moves": (written("RGB", "WEBP", 3), "Webp", W, H, 8, 3, False, True),
    "bmp": (written("RGB", "BMP"), "Bmp", W, H, 8, 3, False, False),
    "bmp of colours": (written("P", "BMP"), "Bmp", W, H, 8, 3, False, False),
    "ico": (icon, "Ico", 16, 10, 8, 4, True, False),
    "cur": (icon[:2] + b"\2" + icon[3:], "Cur", 16, 10, 8, 4, True, False),
    "qoi": (b"qoif" + struct.pack(">IIBB", W, H, 4, 0) + rows, "Qoi", W, H, 8, 4, True, False),
    **{f"netpbm P{k}": (f"P{k}\n# words\n{W} {H}\n{'' if k in (1, 4) else '255 '}".encode() + rows, "Netpbm", W, H, 1 if k in (1, 4) else 8, 3 if k in (3, 6) else 1, False, False) for k in range(1, 7)},
    "netpbm P7": (f"P7\nWIDTH {W}\nHEIGHT {H}\nDEPTH 4\nMAXVAL 65535\nTUPLTYPE RGB_ALPHA\nENDHDR\n".encode() + rows, "Netpbm", W, H, 16, 4, True, False),
}
files = [file for file, *_ in FILES.values()]
assert {f[1] for f in FILES.values()} == set(FORMATS) - {"Unknown", "Tga"}
for name, got in zip(FILES, probe(files)):
    assert got == ("Ok", *FILES[name][1:]), (name, got)


def header_size(file: bytes, form: str, channels: int) -> int:
    """The bytes that tell the size. Alpha of a palette and animation may stand in chunks behind them."""
    if form == "Netpbm":
        return file.index(rows)
    if form == "Jpeg":
        return min(file.find(b"\xff\xc0") % len(file), file.find(b"\xff\xc2") % len(file)) + 10 + 3 * channels
    if form == "Bmp":
        return int.from_bytes(file[10:14], "little")       # with the palette
    if form == "Webp" and file[12:16] == b"VP8L":
        return 25
    return {"Png": 33, "Gif": 13, "Webp": 30, "Ico": 22, "Cur": 22, "Qoi": 14}[form]


for name, (file, form, *want) in FILES.items():
    need = header_size(file, form, want[3])
    early = set(probe([file[:n] for n in range(need)]))
    assert {a[0] for a in early} == {"ErrTruncatedHeader"} and {a[1] for a in early} == {"Unknown", form}, (name, need, early)
    for got in probe([file[:n] for n in range(need, min(len(file), need + 900))]):
        assert got[:5] == ("Ok", form, *want[:3]) and got[5] in (want[3], 3) and got[6] <= want[4] and got[7] <= want[5], (name, got)

# TGA has no mark, and other bytes have none either
tga = [bytes(2) + b"\2" + bytes(9) + struct.pack("<HHBB", W, H, 32, 8) + rows, written("RGB", "TGA"), written("L", "TGA", compression="tga_rle")]
noise = [rng.integers(0, 256, int(n), np.uint8).tobytes() for n in rng.integers(1, 64, 3000)]
weak = [bytes([0, 0, k, 0]) + bytes(rest) for k in (1, 2) for rest in (18, 40)] + [b"P8 1 1 1\n", b"P", b"\x89PNH", b"RIFF\0\0\0\0WAVE", b"\xff\xd8\0\0", b"GIF7", b"\0\0\3"]
for file, got in zip(tga + noise + weak, probe(tga + noise + weak)):
    assert got[1] != "Tga" and (got[1] != "Unknown" or got[0] in ("ErrUnknownFormat", "ErrTruncatedHeader")), (file[:20], got)
assert {a[0] for a in probe(tga + [w for w in weak if w != b"P"])} == {"ErrUnknownFormat"}

# Pictures from elsewhere, by the ends of their names. Some of PngSuite have a damaged mark, and a bitmap array of OS/2 has its own.
kinds = {".png": "Png", ".gif": "Gif", ".jpg": "Jpeg", ".webp": "Webp", ".bmp": "Bmp", ".qoi": "Qoi", ".ppm": "Netpbm"}
paths = [p for c in ("pngsuite", "bmpsuite", "qoi", "jpeg", "webp") for p in sorted(corpus(c).rglob("*")) if p.suffix in kinds]
found = probe([p.read_bytes() for p in paths])
for path, got in zip(paths, found):
    assert got[1] == ("Unknown" if path.name.startswith(("xs", "xcr", "xlf", "ba-")) else kinds[path.suffix]), (path, got)
print(f"WP-07 PASS: {len(FILES)} headers cut at every byte, {len(noise)} files of noise, {len(paths)} files from elsewhere")
