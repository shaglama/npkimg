#!/usr/bin/env python3
"""Writes src/color/srgb_lut.npk: the sRGB curve of IEC 61966-2-1 in 16.16 fixed point, and the matrices from other
primaries to those of sRGB. Rational and 60-digit decimal arithmetic, so the tables don't depend on the machine.
With --check it only compares."""

from decimal import ROUND_CEILING, ROUND_HALF_EVEN, Decimal, getcontext
from fractions import Fraction
from pathlib import Path
import sys

TARGET = Path(__file__).resolve().parents[1] / "src/color/srgb_lut.npk"
ONE = 65536
getcontext().prec = 60


def linear(code: Fraction) -> Decimal:
    """The light of an encoded value from 0 to 1, times 65536."""
    if code <= Fraction(4045, 100000):
        part = code / Fraction(1292, 100)
        return Decimal(part.numerator) / Decimal(part.denominator) * ONE
    base = (code + Fraction(55, 1000)) / Fraction(1055, 1000)
    return (Decimal(base.numerator) / Decimal(base.denominator)) ** Decimal("2.4") * ONE


# x and y of red, green and blue. All three have the white of D65.
PRIMARIES = {
    "BT709": ("0.640 0.330", "0.300 0.600", "0.150 0.060"),
    "BT2020": ("0.708 0.292", "0.170 0.797", "0.131 0.046"),
    "P3": ("0.680 0.320", "0.265 0.690", "0.150 0.060"),
}
WHITE = Fraction("0.3127"), Fraction("0.3290")


def times(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(len(b[0]))] for i in range(3)]


def inverse(m):
    rows = [row[:] + [Fraction(i == j) for j in range(3)] for i, row in enumerate(m)]
    for i in range(3):
        pivot = next(r for r in range(i, 3) if rows[r][i])
        rows[i], rows[pivot] = rows[pivot], rows[i]
        rows[i] = [v / rows[i][i] for v in rows[i]]
        for r in range(3):
            if r != i:
                rows[r] = [v - rows[r][i] * w for v, w in zip(rows[r], rows[i])]
    return [row[3:] for row in rows]


def to_xyz(name: str):
    xy = [tuple(map(Fraction, p.split())) for p in PRIMARIES[name]]
    corners = [[x / y for x, y in xy], [Fraction(1)] * 3, [(1 - x - y) / y for x, y in xy]]
    white = [[WHITE[0] / WHITE[1]], [Fraction(1)], [(1 - WHITE[0] - WHITE[1]) / WHITE[1]]]
    gain = times(inverse(corners), white)
    return [[corners[i][j] * gain[j][0] for j in range(3)] for i in range(3)]


def matrix(name: str) -> list[int]:
    """From these primaries to those of sRGB, row by row. Each row adds up to one, so white stays white."""
    exact = times(inverse(to_xyz("BT709")), to_xyz(name))
    cells = []
    for i, row in enumerate(exact):
        whole = [round(v * ONE) for v in row]
        whole[i] += ONE - sum(whole)
        cells += whole
    return cells


def table(name: str, kind: str, values: list[int], says: str) -> str:
    digits = len(str(max(values)))
    lines, line = [], "   "
    for v in values:
        cell = f" {v:>{digits}}{kind},"
        if len(line) + len(cell) > 150:
            lines.append(line)
            line = "   "
        line += cell
    lines.append(line.rstrip(","))
    return f"// {says}\npub fixed {'uint' if kind[0] == 'u' else 'int'}{kind[1:]}[{len(values)}]:{name} = [\n" + "\n".join(lines) + "\n];\n"


def text() -> str:
    light = [int(linear(Fraction(v, 255)).to_integral_value(ROUND_HALF_EVEN)) for v in range(256)]
    borders = [int(linear(Fraction(2 * v + 1, 510)).to_integral_value(ROUND_CEILING)) for v in range(255)]
    guess, v = [], 0
    for step in range(4097):
        while v < 255 and borders[v] <= step * 16:
            v += 1
        guess.append(v)
    assert min(b - a for a, b in zip(borders, borders[1:])) > 16 and light[0] == 0 and light[255] == ONE
    parts = ["// Written by tools/gen_srgb_lut.py. Don't edit.\nmod:srgb_lut;\n",
             table("SRGB8_TO_LINEAR_Q16", "u32", light, "The light of each sRGB code value. 65536 is white."),
             table("LINEAR_TO_SRGB8_THRESHOLDS", "u32", borders, "The least light that is nearer to code value i + 1 than to i."),
             table("LINEAR_TO_SRGB8_GUESS", "u8", guess, "How many of the thresholds are at or below 16 * i.")]
    for name in "BT2020", "P3":
        parts.append(table(f"{name}_TO_SRGB_Q16", "i64", matrix(name), f"Linear light from the primaries of {name} to those of sRGB, row by row."))
    parts.append("""// The code value whose light is nearest. More than white is white. Between two entries of the first guess
// at most one threshold lies, as they are more than 16 apart.
pub func:linear_q16_to_srgb8 = uint8(uint32:light) never fails {
    if (light >= 65536u32) { pass 255u8; }
    uint8:v = LINEAR_TO_SRGB8_GUESS[(light >> 4u32) => int64];
    if (v == 255u8) { pass v; }
    pass (is (LINEAR_TO_SRGB8_THRESHOLDS[v => int64] <= light) : (v +% 1u8) : v);
};
""")
    return "\n".join(parts)


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        assert TARGET.read_text() == text(), f"{TARGET} is not what this script writes"
    else:
        TARGET.write_text(text())
