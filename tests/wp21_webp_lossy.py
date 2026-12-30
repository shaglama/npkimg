#!/usr/bin/env python3
"""WP-21 and part of WP-22: lossy WebP and its alpha (AT-IMG-16). All lossy files of libwebp's test data, among them the
conformance vectors of VP8, and files of cwebp with every filter, segment, partition and alpha setting decode to exactly the
pixels of `dwebp -nodither`."""

from concurrent.futures import ThreadPoolExecutor
import io
from pathlib import Path
import subprocess
import tempfile

from corpora import corpus
from images import WARN, decode, probe
from suite import tool
import numpy as np
import PIL.Image

rng = np.random.default_rng(21)
DWEBP, CWEBP = tool("dwebp"), tool("cwebp")


def reference(file: bytes) -> np.ndarray:
    pam = subprocess.run([DWEBP, "-quiet", "-nodither", "-pam", "-o", "-", "--", "-"], input=file, stdout=subprocess.PIPE, check=True).stdout
    head, _, data = pam.partition(b"ENDHDR\n")
    words = dict(line.split() for line in head.decode().splitlines()[1:])
    return np.frombuffer(data, np.uint8).reshape(int(words["HEIGHT"]), int(words["WIDTH"]), 4)


def riff(*chunks: tuple[bytes, bytes]) -> bytes:
    body = b"WEBP" + b"".join(k + len(d).to_bytes(4, "little") + d + bytes(len(d) % 2) for k, d in chunks)
    return b"RIFF" + len(body).to_bytes(4, "little") + body


def chunks(file: bytes) -> list[tuple[bytes, bytes]]:
    out, at = [], 12
    while at + 8 <= len(file):
        n = int.from_bytes(file[at + 4:at + 8], "little")
        out.append((file[at:at + 4], file[at + 8:at + 8 + n]))
        at += 8 + n + n % 2
    return out


def picture(w: int, h: int, alpha: bool) -> np.ndarray:
    y, x = np.mgrid[:h, :w]
    px = np.stack([127 + 120 * np.sin(x / 9 + c) * np.cos(y / (7 + c)) for c in range(4)], -1) + rng.normal(0, 9, (h, w, 4))
    px[h // 3:h // 2, w // 4:w // 2] = rng.integers(0, 256, 4)
    px = np.clip(px, 0, 255).astype(np.uint8)
    return px if alpha else px[..., :3]


files = {path.name: path.read_bytes() for path in sorted(corpus("webp").glob("*.webp"))}
files = {name: file for name, file in files.items() if dict(chunks(file)).get(b"VP8 ")}
assert len(files) >= 80, len(files)
options = [[], ["-q", "5"], ["-q", "100"], ["-segments", "1"], ["-segments", "4", "-sns", "100"], ["-f", "0"], ["-f", "100", "-sharpness", "0"], ["-f", "60", "-sharpness", "7"],
           ["-nostrong", "-f", "40"], ["-partition_limit", "80"], ["-m", "0"], ["-m", "6"], ["-pre", "2"], ["-low_memory"], ["-alpha_q", "30"], ["-alpha_method", "0"],
           ["-alpha_filter", "none"], ["-alpha_filter", "best"], ["-exact"]]
with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor() as jobs:
    def make(job: tuple) -> tuple[str, bytes]:
        i, w, h, alpha, more = job
        source = Path(tmp) / f"{i}.png"
        PIL.Image.fromarray(picture(w, h, alpha)).save(source, compress_level=1)
        return f"{w}x{h} {'alpha ' * alpha}{' '.join(more)}", subprocess.run([CWEBP, "-quiet", *more, source, "-o", "-"], stdout=subprocess.PIPE, check=True).stdout
    sizes = [(1, 1), (2, 2), (16, 16), (17, 15), (33, 50), (100, 3), (130, 97)]
    files |= dict(jobs.map(make, [(f"{w}-{i}-{alpha}", w, h, alpha, more) for w, h in sizes for i, more in enumerate(options) for alpha in (False, True)]))
    wants = list(jobs.map(reference, files.values()))
kinds = set()
for (name, file), got, want in zip(files.items(), decode("Unknown", list(files.values())), wants):
    assert got.status == "Ok" and got.pixels.shape == want.shape, (name, got[:4], want.shape)
    off = np.abs(got.pixels.astype(int) - want)
    assert off.max() == 0, (name, off.max(), (off.max(-1) > 0).mean())
    alpha = dict(chunks(file)).get(b"ALPH")
    kinds.add(alpha and alpha[0] & 15)
assert kinds >= {None, 0, 1, 4, 5}, kinds
print(f"WP-21 PASS: {len(files)} lossy WebP files are what dwebp makes of them, to the last bit; alpha of the kinds {sorted(k for k in kinds if k is not None)}")
