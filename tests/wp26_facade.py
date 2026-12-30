#!/usr/bin/env python3
"""WP-26: the facade as a whole and the command line (AT-IMG-20). Pictures of glyphs out of Noto Color Emoji, one film picture after the
other in the same memory, and npkimg's commands on files of every kind."""

import io
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib

import images
from images import decode, image, probe, run
from corpora import corpus
from suite import FORMATS, PIXELS, ROOT, STATUS, Program
from fontTools.ttLib import TTFont
import numpy as np
import PIL.Image

rng = np.random.default_rng(26)
images.program.no_floats()


def premul(px: np.ndarray) -> np.ndarray:
    """Straight RGBA as Bgra8Premul"""
    t = px[..., :3].astype(int) * px[..., 3:] + 128
    return np.concatenate([((t + (t >> 8)) >> 8)[..., ::-1], px[..., 3:]], 2).astype(np.uint8)


def saved(px: np.ndarray, kind: str, **how) -> bytes:
    out = io.BytesIO()
    PIL.Image.fromarray(px).save(out, kind, **how)
    return out.getvalue()


def rgba(file: bytes) -> np.ndarray:
    return np.array(PIL.Image.open(io.BytesIO(file)).convert("RGBA"))


# --- Strikes
def strikes(kind: int, files: list[bytes], icon: bool = False) -> list:
    return [image(a, "Bgra8Premul") for a in run(["strike", "-"], [(kind, int(icon), f) for f in files], True)]


[font] = corpus("emoji").rglob("*.ttf")
tables = TTFont(font, lazy=True)["CBDT"].strikeData
glyphs = [g.imageData for strike in tables for g in strike.values()]
glyphs = [bytes(glyphs[i]) for i in rng.choice(len(glyphs), 200, replace=False)]
for file, got in zip(glyphs, strikes(0, glyphs, icon=True)):
    assert got.status == "Ok" and (got.pixels == premul(rgba(file))).all()
px = rng.integers(0, 256, (40, 48, 4), np.uint8)
[one] = strikes(0, [saved(px, "PNG")])
assert (one.pixels == premul(px)).all()
photo = saved(px[..., :3], "JPEG", quality=95, exif=b"Exif\0\0MM\0*\0\0\0\x08\0\1\1\x12\0\3\0\0\0\1\0\6\0\0\0\0\0\0")
[one] = strikes(1, [photo])
assert (one.pixels == decode("Jpeg", [photo], "Bgra8Premul", upright=False)[0].pixels).all() and one.width == 48
assert strikes(2, [b"II*\0"])[0].status == "ErrUnsupportedFormat"
assert strikes(0, [photo])[0].status == strikes(1, [saved(px, "PNG")])[0].status == "ErrUnknownFormat"
large = saved(np.zeros((2048, 2048), np.uint8), "PNG")
assert strikes(0, [large], icon=True)[0].status == "ErrInvalidDimensions" and strikes(0, [large])[0].status == "Ok"

# --- The profile that a file has, byte for byte. That of a JPEG file is in three pieces
profile = struct.pack(">I", 150_000) + rng.bytes(149_996)
bearing = {"Png": saved(px, "PNG", icc_profile=profile), "Jpeg": saved(px[..., :3], "JPEG", icc_profile=profile), "Webp": saved(px, "WEBP", icc_profile=profile)}
bearing["Ico"] = struct.pack("<HHHBBBBHHII", 0, 1, 1, 48, 40, 0, 0, 1, 32, len(bearing["Png"]), 22) + bearing["Png"]
assert bearing["Jpeg"].count(b"ICC_PROFILE") == 3
for name, file in bearing.items():
    [(status, flags, _, warnings, found)] = run(["icc", name], [(file,)], True)
    assert STATUS[status] == "Ok" and flags == 3 and warnings == images.WARN["color"] and found == profile, (name, flags, warnings, len(found))
second = bearing["Jpeg"].index(b"ICC_PROFILE", bearing["Jpeg"].index(b"ICC_PROFILE") + 1)
for at, value in (second + 12, 3), (second + 13, 9), (second, 0):          # a piece out of order, one that is missing, and one that isn't there
    file = bytearray(bearing["Jpeg"])
    file[at] = value
    [(status, flags, _, warnings, found)] = run(["icc", "Jpeg"], [(bytes(file),)], True)
    assert STATUS[status] == "Ok" and not found and warnings & images.WARN["chunk"], (at, warnings)
[(status, *_, found)] = run(["icc", "Unknown"], [(saved(px, "PNG"),)], True)
assert STATUS[status] == "Ok" and not found

# --- One file of every format, with and without its name
shown = {"Png": saved(px, "PNG"), "Gif": saved(px[..., :3], "GIF"), "Jpeg": photo, "Webp": saved(px, "WEBP"), "Bmp": saved(px[..., :3], "BMP"),
         "Ico": saved(px, "ICO", sizes=[(48, 40)]), "Netpbm": saved(px[..., :3], "PPM"), "Qoi": images.encode("Qoi", [px])[0]}
shown["Cur"] = shown["Ico"][:2] + b"\2" + shown["Ico"][3:]
assert set(shown) == set(FORMATS) - {"Unknown", "Tga"}
for name, file in shown.items():
    for out in "Bgra8Premul", "Rgba16Unorm":
        [known], [found] = decode(name, [file], out), decode("Unknown", [file], out)
        assert known.status == found.status == "Ok" and (known.pixels == found.pixels).all() and probe([file])[0][1] == name


# --- A film: the second picture takes the memory of the first
def film(name: str, first: bytes, second: bytes, out: str = "Bgra8Premul", other: str | None = None) -> images.Image:
    [answer] = run(["into", name], [(PIXELS.index(out), len(first), PIXELS.index(other) if other else 0, first + second)], True)
    return image(answer, out)


pictures = [saved(rng.integers(0, 256, (90, 160, 3), np.uint8), "JPEG", quality=q) for q in (20, 60, 90)]
for a, b in (0, 1), (1, 2), (2, 0):
    got = film("Jpeg", pictures[a], pictures[b])
    assert got.status == "Ok" and (got.pixels == decode("Jpeg", [pictures[b]], "Bgra8Premul")[0].pixels).all()
other = rng.integers(0, 256, px.shape, np.uint8)
assert (film("Png", shown["Png"], saved(other, "PNG"), "Rgba8Srgb").pixels == other).all()
first = decode("Jpeg", [pictures[0]], "Bgra8Premul")[0].pixels
for wrong, status in (photo, "ErrInvalidArgument"), (pictures[1][:900], "Ok"), (b"\xff\xd8\xff", "ErrTruncatedHeader"), (b"", "ErrTruncatedHeader"):
    got = film("Jpeg", pictures[0], wrong)
    assert got.status == status and got.pixels.shape == first.shape and (status == "Ok" or (got.pixels == first).all()), (got.status, status)
assert film("Jpeg", pictures[0], pictures[1], other="Rgba8Srgb").status == "ErrInvalidArgument"
damaged = film("Png", saved(px, "PNG"), saved(px, "PNG")[:300] + bytes(900))
assert damaged.status not in ("Ok", "ErrInvalidArgument") and damaged.pixels.shape == px.shape

# --- The command line
cli = Program(ROOT / "src/bin/npkimg_cli.npk")
cli.no_floats()


def command(*args, good: bool = True) -> str:
    """What both builds print. Files that the first one has written are out of the way for the second."""
    said = []
    for level in "O0", "O2":
        for path in made.iterdir():
            path.unlink()
        result = subprocess.run([f"{cli.prefix}.{level}", *map(str, args)], capture_output=True, text=True)
        assert (result.returncode == 0) == good and result.returncode < 90, (args, result.returncode, result.stderr)
        said.append((result.stdout, result.stderr, {p.name: p.read_bytes() for p in made.iterdir()}))
    assert said[0] == said[1], args
    return said[1][0] if good else said[1][1]


with tempfile.TemporaryDirectory() as folder:
    given, made = Path(folder, "given"), Path(folder, "made")
    given.mkdir(), made.mkdir()
    for name, file in shown.items():
        (given / name).write_bytes(file)
    (given / "x.TGA").write_bytes(saved(px, "TGA"))
    lines = command("info", *sorted(given.iterdir())).splitlines()
    assert len(lines) == 10 and all(" 48x40, 8 bits x " in line for line in lines), lines
    lines = command("hash", *[given / name for name in shown], given / "x.TGA").splitlines()
    for line, name in zip(lines, [*shown, "Tga"]):
        [got] = decode(name, [shown.get(name) or (given / "x.TGA").read_bytes()], "Rgba16Unorm")
        assert line.startswith(f"{zlib.crc32(got.pixels.tobytes()):08x} {got.width}x{got.height} "), line
    for ending in "png", "qoi", "tga", "pam":
        command("convert", given / "Png", made / f"a.{ending}")
        file = (made / f"a.{ending}").read_bytes()
        assert (decode({"pam": "Netpbm"}.get(ending, ending.title()), [file])[0].pixels == px).all(), ending
    wide = rng.integers(0, 65536, (9, 11), np.uint16)
    (given / "wide").write_bytes(saved(wide, "PNG"))
    command("convert", "--level", "9", given / "wide", made / "b.png")
    assert (decode("Png", [(made / "b.png").read_bytes()], "Rgba16Unorm")[0].pixels[..., 0] == wide).all()
    command("convert", "--size", "24x", "--filter", "box", given / "Png", made / "c.png")
    [half] = [image(a, "Rgba8Srgb") for a in run(["resample", "Box"], [(PIXELS.index("Rgba8Srgb"), PIXELS.index("Rgba8Srgb"), 48, 40, 24, 20, px.tobytes())], True)]
    assert (rgba((made / "c.png").read_bytes()) == half.pixels).all()
    command("convert", "--size", "x7", "--filter", "lanczos", given / "Bmp", made / "d.pgm")
    assert PIL.Image.open(made / "d.pgm").size == (8, 7)
    command("convert", "--reduce", "2", given / "Jpeg", made / "e.ppm")
    assert PIL.Image.open(made / "e.ppm").size == (10, 12)
    moving = [PIL.Image.fromarray(rng.integers(0, 256, (6, 5, 4), np.uint8)) for _ in range(3)]
    moving[0].save(given / "moving", "PNG", save_all=True, append_images=moving[1:], duration=[10, 20, 30], loop=2)
    assert "frames: 3, loops: 2" in command("info", given / "moving")
    assert [line.split()[-2:] for line in command("frames", given / "moving", made / "f").splitlines()] == [["10", "ms"], ["20", "ms"], ["30", "ms"]]
    assert sorted(p.name for p in made.iterdir()) == ["f0000.png", "f0001.png", "f0002.png"]
    ran = subprocess.run([f"{cli.prefix}.O2", "bench", "2", given / "Png"], capture_output=True, text=True, check=True).stdout.split()
    assert int(ran[0]) > 0 and ran[2] == str(48 * 40)
    # What can't be done is said, and nothing is left behind
    (given / "bad").write_bytes(saved(px, "PNG")[:200] + bytes(5000))
    for args in (["info", given / "none"], ["info", given], ["hash", given / "bad"], ["convert", given / "bad", made / "a.png"], ["convert", given / "Png", made / "a.jpg"],
                 ["convert", "--size", "0x0", given / "Png", made / "a.png"], ["convert", "--size", "axb", given / "Png", made / "a.png"], ["convert", "--level", "10", given / "Png", made / "a.png"],
                 ["convert", given / "Png", made / "no/such.png"], ["convert", given / "Png"], ["frames", given / "bad", made / "f"], ["bench", "0", given / "Png"], [], ["paint"]):
        assert command(*args, good=False).startswith("npkimg: ") and not list(made.iterdir()), args
    before = (given / "Png").read_bytes()
    (given / "twice.png").write_bytes(before)
    assert "it exists" in command("convert", given / "Gif", given / "twice.png", good=False) and (given / "twice.png").read_bytes() == before
print("WP-26 PASS: 200 glyphs of an emoji font, every format by its name and without, film pictures in one memory, and the command line")
