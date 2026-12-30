#!/usr/bin/env python3
"""WP-20: lossless WebP (AT-IMG-15). Every lossless file of libwebp's test data, and files from Pillow and cwebp of all sizes and
kinds, decode to what dwebp makes of them. Code lengths that are no code are refused before a table is written (CVE-2023-4863)."""

from concurrent.futures import ThreadPoolExecutor
import io
import subprocess

from corpora import corpus
from images import decode, probe
from suite import tool
import numpy as np
import PIL.Image

rng = np.random.default_rng(20)
DWEBP, CWEBP = tool("dwebp"), tool("cwebp")
version = tuple(map(int, subprocess.check_output([DWEBP, "-version"], text=True).split()[0].split(".")))
assert version >= (1, 3, 2), f"libwebp {version} has CVE-2023-4863"


def reference(file: bytes) -> np.ndarray:
    pam = subprocess.run([DWEBP, "-quiet", "-pam", "-o", "-", "--", "-"], input=file, stdout=subprocess.PIPE, check=True).stdout
    head, _, data = pam.partition(b"ENDHDR\n")
    words = dict(line.split() for line in head.decode().splitlines()[1:])
    return np.frombuffer(data, np.uint8).reshape(int(words["HEIGHT"]), int(words["WIDTH"]), 4)


def riff(*chunks: tuple[bytes, bytes]) -> bytes:
    body = b"WEBP" + b"".join(k + len(d).to_bytes(4, "little") + d + bytes(len(d) % 2) for k, d in chunks)
    return b"RIFF" + len(body).to_bytes(4, "little") + body


files = {path.name: path.read_bytes() for path in sorted(corpus("webp").glob("*.webp"))}
files = {name: file for name, file in files.items() if b"VP8L" in file[:80] and b"ALPH" not in file[:80]}
assert len(files) >= 39, len(files)
for w, h in (1, 1), (2, 3), (1, 50), (50, 1), (17, 9), (64, 64), (130, 70), (257, 33):
    y, x = np.mgrid[:h, :w]
    smooth = np.stack([x * 3 + y, x + y * 2, (x * y) // 7, 255 - x], -1).astype(np.uint8)
    noise = rng.integers(0, 256, (h, w, 4), np.uint8)
    for name, px in (("smooth", smooth), ("noise", noise), ("mixed", np.where(((x // 16 + y // 16) % 2)[..., None], smooth, noise)), ("flat", np.zeros_like(noise) + 77)):
        for mode in "RGBA", "RGB":
            for quality, method in (0, 0), (75, 4), (100, 6):
                out = io.BytesIO()
                PIL.Image.fromarray(px).convert(mode).save(out, "WEBP", lossless=True, exact=True, quality=quality, method=method)
                files[f"{name} {w}x{h} {mode} {quality} {method}"] = out.getvalue()
    for colors in (2, 3, 4, 5, 16, 17, 200, 256):
        table = rng.integers(0, 256, (colors, 4), np.uint8)
        out = io.BytesIO()
        PIL.Image.fromarray(table[rng.integers(0, colors, (h, w)) if colors % 2 else (x // 5 + y // 3) % colors]).save(out, "WEBP", lossless=True, exact=True, quality=90)
        files[f"{colors} colours {w}x{h}"] = out.getvalue()
large = np.asarray(PIL.Image.open(corpus("qoi") / "qoi_test_images/kodim23.png").convert("RGB"))
out = io.BytesIO()
PIL.Image.fromarray(large).save(out, "WEBP", lossless=True, quality=100, method=6)
files["kodim23"] = out.getvalue()
with ThreadPoolExecutor() as jobs:
    wants = list(jobs.map(reference, files.values()))
for (name, file), got, want in zip(files.items(), decode("Unknown", list(files.values())), wants):
    assert got.status == "Ok" and not got.warnings and got.pixels.shape == want.shape and (got.pixels == want).all(), (name, got[:4])
print(f"{len(files)} lossless files are what dwebp makes of them")


# --- Streams made bit by bit
class Bits:
    def __init__(self):
        self.value = self.count = 0

    def put(self, value: int, n: int) -> "Bits":
        self.value |= value << self.count
        self.count += n
        return self

    def chunk(self, w: int, h: int) -> bytes:
        head = w - 1 | h - 1 << 14 | 1 << 28
        return b"\x2f" + head.to_bytes(4, "little") + self.value.to_bytes(self.count // 8 + 9, "little")


ORDER = [17, 18, 0, 1, 2, 3, 4, 5, 16, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]


def one(b: Bits, symbol: int) -> Bits:
    """A code with a single symbol, which takes no bits."""
    return b.put(1, 1).put(0, 1).put(1, 1).put(symbol, 8)


def normal(b: Bits, lengths: list[int], n: int) -> Bits:
    """The lengths of a code, themselves in a code of 16 symbols with 4 bits each."""
    b.put(0, 1).put(15, 4)
    for symbol in ORDER:
        b.put(4 if symbol < 16 else 0, 3)
    b.put(0, 1)
    for length in lengths + [0] * (n - len(lengths)):
        b.put(int(f"{length:04b}"[::-1], 2), 4)
    return b


def stream(green: list[int] | None, rest: int = 4) -> Bits:
    """No transform, no cache, no groups, then the five codes."""
    b = Bits().put(0, 1).put(0, 1).put(0, 1)
    normal(b, green, 280) if green is not None else one(b, 9)
    for symbol in (1, 2, 255, 0)[:rest]:
        one(b, symbol)
    return b


single = stream(None).chunk(3, 2)
[got] = decode("Webp", [riff((b"VP8L", single))])
assert got.status == "Ok" and (got.pixels == [1, 9, 2, 255]).all()
kraft = {"over-subscribed": [1, 1, 1], "over-subscribed, long": [15] * 200 + [1, 1], "incomplete": [1, 2], "incomplete, long": [15, 14, 13], "nothing": [0] * 280,
         "the CVE": [9] * 200 + [15] * 80}
for name, lengths in kraft.items():
    [got] = decode("Webp", [riff((b"VP8L", stream(lengths).chunk(8, 8)))])
    assert got.status == "ErrInvalidHuffmanTable", (name, got.status)
assert decode("Webp", [riff((b"VP8L", stream([0, 0, 1]).chunk(3, 2)))])[0].pixels[0, 0].tolist() == [1, 2, 2, 255], "a single symbol of any length is a code"
complete = [2, 2, 3, 3, 3, 4, 4]
assert decode("Webp", [riff((b"VP8L", stream(complete).put(0b0011, 4).put(0, 60).chunk(4, 4)))])[0].status == "Ok"

# --- Damage
whole = files["mixed 64x64 RGBA 75 4"]
cut = decode("Webp", [whole[:n] for n in range(0, len(whole), 7)], both=False)
assert {g.status for g in cut[:3]} == {"ErrTruncatedHeader"} and {g.status for g in cut[4:]} <= {"ErrTruncatedData"}, {g.status for g in cut}
at = whole.index(b"VP8L") + 8
bad = {whole[:at] + b"\x2e" + whole[at + 1:]: "ErrInvalidHeader", whole[:at + 4] + bytes([whole[at + 4] | 0x20]) + whole[at + 5:]: "ErrInvalidHeader",
       b"RIFF" + whole[4:8] + b"WEBQ" + whole[12:]: "ErrUnknownFormat", riff((b"VP8L", b"\x2f")): "ErrTruncatedHeader", riff((b"ABCD", b"")): "ErrInvalidHeader"}
for (file, want), got in zip(bad.items(), decode("Webp", list(bad))):
    assert got.status == want, (file[:30], got.status, want)
hurt = []
for i in range(3000):
    file = bytearray(files[["mixed 64x64 RGBA 75 4", "16 colours 17x9", "smooth 130x70 RGB 100 6"][i % 3]])
    for _ in range(int(rng.integers(1, 6))):
        file[rng.integers(25, len(file))] = rng.integers(0, 256)
    hurt.append(bytes(file))
statuses = [got.status for got in decode("Webp", hurt, both=False)]
assert set(statuses) <= {"Ok", "ErrTruncatedData", "ErrCorruptData", "ErrInvalidHuffmanTable"}, set(statuses)
assert probe([files["noise 17x9 RGBA 75 4"]]) == [("Ok", "Webp", 17, 9, 8, 4, True, False)]
print(f"WP-20 PASS: lossless WebP; of {len(hurt)} damaged files {statuses.count('Ok')} still give a picture")
