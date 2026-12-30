#!/usr/bin/env python3
"""Writes src/ops/lanczos_lut.npk: one side of the Lanczos filter with three lobes, 256 steps for each. 60-digit decimal
arithmetic, so the table doesn't depend on the machine. With --check it only compares."""

from decimal import ROUND_HALF_EVEN, Decimal, getcontext
from pathlib import Path
import sys

TARGET = Path(__file__).resolve().parents[1] / "src/ops/lanczos_lut.npk"
STEPS, ONE = 256, 1 << 24
getcontext().prec = 60


def arctan(inverse: int) -> Decimal:
    """Of 1 / inverse."""
    total, power, n = Decimal(0), Decimal(1) / inverse, 1
    while power > Decimal("1e-58"):
        total += power / n if n % 4 == 1 else -power / n
        power /= inverse * inverse
        n += 2
    return total


PI = 4 * (4 * arctan(5) - arctan(239))


def sine(x: Decimal) -> Decimal:
    total, term, n = Decimal(0), x, 1
    while abs(term) > Decimal("1e-58"):
        total += term
        term *= -x * x / ((n + 1) * (n + 2))
        n += 2
    return total


def lanczos(k: int) -> int:
    if k % STEPS == 0:
        return ONE if k == 0 else 0
    x = PI * k / STEPS
    return int((ONE * 3 * sine(x) * sine(x / 3) / (x * x)).to_integral_value(ROUND_HALF_EVEN))


values = [f"{lanczos(k)}i32" for k in range(3 * STEPS + 1)]
rows = [", ".join(values[i:i + 12]) for i in range(0, len(values), 12)]
text = f"""// Written by tools/gen_lanczos_lut.py. Don't edit.
mod:lanczos_lut;

// sinc(x) * sinc(x / 3), times 2^24, for x from 0 to 3 in steps of 1 / {STEPS}
pub fixed int32[{len(values)}]:LANCZOS3 = [
    {(","+chr(10)+"    ").join(rows)}
];
"""
if "--check" in sys.argv:
    sys.exit(0 if TARGET.read_text() == text else f"{TARGET} is not what this script writes")
TARGET.write_text(text)
