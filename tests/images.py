"""The facade of npkimg for the drivers: decode and encode many files in one run of tests/images.npk, at -O0 and -O2."""

from pathlib import Path
from typing import NamedTuple

from suite import FORMATS, PIXELS, STATUS, Program
import numpy as np

DEPTH = dict(zip(PIXELS, (1, 2, 3, 4, 4, 4, 4, 4, 4)))
KIND = {"Rgba16Unorm": "<u2", "RgbaQ16Linear": "<i4"}
WARN = {"color": 1, "chunk": 2, "missing": 4, "trailing": 8, "index": 16, "hotspot": 32, "animation": 64}
program = Program(Path(__file__).with_suffix(".npk"))


class Image(NamedTuple):
    status: str
    width: int
    height: int
    warnings: int
    pixels: np.ndarray      # height x width x samples
    hotspot: tuple[int, int]


def image(answer: tuple, out: str) -> Image:
    status, w, h, warnings, px = answer
    hot = warnings >> 32
    return Image(STATUS[status], w, h, warnings & 0xFFFFFFFF, np.frombuffer(px, KIND.get(out, np.uint8)).reshape(h, w, DEPTH[out]), (hot & 0xFFFF, hot >> 16))


def decode(name: str, files: list[bytes], out: str = "Rgba8Srgb", reduce: int = 0, upright: bool = True, quota: int = 0,
           icon: int = 0, both: bool = True) -> list[Image]:
    cases = [(PIXELS.index(out), reduce, int(upright), quota, icon, file) for file in files]
    return [image(a, out) for a in run(["decode", name], cases, both)]


def convert(px: np.ndarray, source: str, out: str, gap: int = 0) -> Image:
    rows = b"".join(row.tobytes() + bytes(gap) for row in px)
    return image(run(["import", "-"], [(PIXELS.index(source), PIXELS.index(out), px.shape[1], px.shape[0], gap, rows)], True)[0], out)


def encode(name: str, pictures: list[np.ndarray], source: str = "Rgba8Srgb", option: int = 0, both: bool = True) -> list[bytes]:
    cases = [(PIXELS.index(source), px.shape[1], px.shape[0], option, px.astype(KIND.get(source, np.uint8)).tobytes()) for px in pictures]
    files = []
    for status, *_, data in run(["encode", name], cases, both):
        assert STATUS[status] == "Ok", STATUS[status]
        files.append(data)
    return files


class Frame(NamedTuple):
    status: str
    delay: int
    last: bool
    pixels: np.ndarray


class Animation(NamedTuple):
    status: str
    width: int
    height: int
    count: int
    loops: int
    frames: list[Frame]


def play(files: list[bytes], out: str = "Rgba8Srgb", quota: int = 0, rounds: int = 1, most: int = 0, both: bool = True) -> list[Animation]:
    """Every frame of each file, from anim_open to anim_close, and with `rounds` more often."""
    cases = [(PIXELS.index(out), quota, rounds, most, file) for file in files]
    answers = iter(program.batch(["anim", "-"], cases, both, many=True))
    found = []
    for _ in files:
        status, w, h, count, loops = next(answers)
        a = Animation(STATUS[status], w, h, count, int.from_bytes(loops, "little"), [])
        while a.status == "Ok" and sum(f.last for f in a.frames) < rounds and (not a.frames or a.frames[-1].status == "Ok"):
            status, delay, last, _, px = next(answers)
            shape = (h, w, DEPTH[out]) if STATUS[status] == "Ok" else (0, 0, DEPTH[out])
            a.frames.append(Frame(STATUS[status], delay, bool(last), np.frombuffer(px, KIND.get(out, np.uint8)).reshape(shape)))
        found.append(a)
    return found


def probe(files: list[bytes]) -> list[tuple]:
    """Status, format, width, height, bits, channels, alpha, animated."""
    return [(STATUS[status], FORMATS[f], w, h, *more[:2], bool(more[2]), bool(more[3])) for status, f, w, h, more in run(["probe", "-"], [(f,) for f in files], True)]


def run(what: list[str], cases: list[tuple], both: bool) -> list[tuple]:
    return program.batch(what, cases, both)
