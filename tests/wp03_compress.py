#!/usr/bin/env python3
"""WP-03: the one file that uses npkcompress (AT-IMG-04). Inflating, deflating and CRC-32 against Python's zlib, whole and
in small pieces, the exact size that a PNG file gives, and the pixels of a GIF image. NIKOS proves the
call for GIF; npkcompress does that for its inflater."""

from pathlib import Path
import random
import zlib

from suite import ROOT, STATUS, Program

rng = random.Random(3)
program = Program(Path(__file__).with_suffix(".npk"))
BIG = 1 << 20

texts = [b"", b"a", bytes(1000), rng.randbytes(5000), b"".join(rng.choice([b"row ", b"of ", b"pixels ", b"\0\0\0"]) for _ in range(9000))]
streams = []
for text in texts:
    for level, strategy in ((0, 0), (1, 0), (6, 0), (9, 0), (6, zlib.Z_FIXED), (6, zlib.Z_RLE), (6, zlib.Z_HUFFMAN_ONLY)):
        z = zlib.compressobj(level, zlib.DEFLATED, 15, 8, strategy)
        streams.append((text, z.compress(text) + z.flush()))

cases, wants = [], []
for text, stream in streams:
    n = len(text)
    for piece, room in (BIG, BIG), (1, BIG), (BIG, 1), (7, 300):
        cases.append((n, piece, room, stream))
        wants.append(("Ok", 1, text))
    cases += [(n, BIG, BIG, stream[:-5]), (n, BIG, BIG, stream + b"more"), (n, BIG, BIG, stream[:-1] + bytes([stream[-1] ^ 1]))]
    wants += [("ErrTruncatedData", 0, text), ("Ok", 1, text), ("ErrCorruptData", 0, text)]
    if n:
        cases += [(n - 1, BIG, BIG, stream), (n - 1, 1, 1, stream)]     # one byte more than the header of the image says
        wants += [("ErrCompressedSizeMismatch", 0, None)] * 2
for (_, stream), (n, *_), (status, done, used, wrote, got), (want, finished, text) in zip(
        ((None, c[3]) for c in cases), cases, program.batch("inflate", cases, both=True), wants):
    assert STATUS[status] == want and done == finished, (STATUS[status], want, done, n)
    assert wrote == len(got) and (text is None or got == text[:wrote]) and wrote <= n, (want, n, wrote)
    assert want != "Ok" or (wrote == n and stream[used:] in (b"", b"more")), (n, used)
preset = zlib.compressobj(zdict=b"a dictionary")
[(status, *_)] = program.batch("inflate", [(100, BIG, BIG, preset.compress(b"a dictionary") + preset.flush())])
assert STATUS[status] == "ErrCorruptData", "PNG forbids a preset dictionary"

cases = [(level, piece, room, text) for text in texts for level in (0, 1, 6, 9) for piece, room in ((BIG, BIG), (1000, 65536), (BIG, 700))]
for case, (status, done, used, wrote, got) in zip(cases, program.batch("deflate", cases, both=True)):
    assert STATUS[status] == "Ok" and done and used == len(case[3]) and zlib.decompress(got) == case[3], case[:3]

cases = [(piece, text) for text in texts for piece in (BIG, 1, 13)]
for case, (crc, *_) in zip(cases, program.batch("crc", cases, both=True)):
    assert crc == zlib.crc32(case[1])


def lzw(pixels: bytes, size: int) -> bytes:
    """GIF's LZW with a clear code before every pixel that would widen the codes: the simplest encoder there is."""
    clear, bits, held, out = 1 << size, 0, 0, bytearray()
    for i, code in enumerate([c for i, p in enumerate(pixels) for c in ((clear, p) if i % (clear - 2) == 0 else (p,))] + [clear + 1]):
        held |= code << bits
        bits += size + 1
        while bits >= 8:
            out.append(held & 255)
            held >>= 8
            bits -= 8
    out.append(held)
    return bytes([size]) + b"".join(bytes([len(out[i:i + 255])]) + out[i:i + 255] for i in range(0, len(out), 255)) + b"\0"


pixels = bytes(rng.randrange(16) for _ in range(3000))
data = lzw(pixels, 4)
good, short, long, cut = program.batch("lzw", [(3000, data + b";"), (3001, data), (2999, data), (3000, data[:700])], both=True)
assert STATUS[good[0]] == "Ok" and good[1:] == (1, len(data), 3000, pixels), good[:4]
assert STATUS[short[0]] == "Ok" and short[3] == 3000 and short[4] == pixels + b"\0"
assert STATUS[long[0]] == "ErrCompressedSizeMismatch" and long[4] == pixels[:2999], (STATUS[long[0]], long[1:4])
assert STATUS[cut[0]] == "ErrTruncatedData" and 0 < cut[3] < 3000 and cut[4][:cut[3]] == pixels[:cut[3]]

inside = [path for path in (ROOT / "src").rglob("*.npk") if "/npkcompress/" in path.read_text()]
assert [path.name for path in inside] == ["compress_port.npk"], inside
program.prove(domains="interval")
print(f"WP-03 PASS: {len(streams)} zlib streams inflate as zlib has them, whole and in pieces, and zlib reads what is deflated here")
