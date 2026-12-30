"""The facade of npkimg for the drivers: decode and encode many files in one run of tests/images.npk, at -O0 and -O2."""

from pathlib import Path
from typing import NamedTuple

from suite import PIXELS, STATUS, Program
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


def image(answer: tuple, out: str) -> Image:
    status, w, h, warnings, px = answer
    return Image(STATUS[status], w, h, warnings, np.frombuffer(px, KIND.get(out, np.uint8)).reshape(h, w, DEPTH[out]))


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


def run(what: list[str], cases: list[tuple], both: bool) -> list[tuple]:
    return program.batch(what, cases, both)
