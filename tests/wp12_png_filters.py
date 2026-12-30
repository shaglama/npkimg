#!/usr/bin/env python3
"""WP-12: PNG's filters and Adam7 (part of AT-IMG-09), against the formulas of the specification written out here."""

from pathlib import Path
import random

from suite import Program

rng = random.Random(12)
program = Program(Path(__file__).with_suffix(".npk"))


def predict(f: int, a: int, b: int, c: int) -> int:
    if f == 4:
        p = a + b - c
        return min((a, b, c), key=lambda v: abs(p - v))         # the first of equals
    return (0, a, b, (a + b) // 2)[f]


def unfilter(above: bytes, row: bytes, step: int, f: int) -> bytes:
    out = bytearray()
    for i, x in enumerate(row):
        left, corner = (out[i - step], above[i - step]) if i >= step else (0, 0)
        out.append((x + predict(f, left, above[i], corner)) % 256)
    return bytes(out)


def filtered(above: bytes, row: bytes, step: int, f: int) -> bytes:
    return bytes((x - predict(f, row[i - step] if i >= step else 0, above[i], above[i - step] if i >= step else 0)) % 256 for i, x in enumerate(row))


def some_row(n: int) -> bytes:
    kind = rng.randrange(3)
    return rng.randbytes(n) if kind == 0 else bytes(rng.choice((0, 1, 127, 128, 255)) for _ in range(n)) if kind == 1 else bytes((i * 3 + rng.randrange(4)) % 256 for i in range(n))


cases = [(n, step, f, some_row(n) + some_row(n)) for step in (1, 2, 3, 4, 6, 8) for f in range(5) for n in (*range(0, 60 // step * step, step), 600) for _ in range(3)]
for (n, step, f, rows), (ok, *_, got) in zip(cases, program.batch("unfilter", cases, both=True)):
    assert ok and got == unfilter(rows[:n], rows[n:], step, f), (n, step, f)
assert [a[0] for a in program.batch("unfilter", [(3, 3, f, bytes(6)) for f in range(256)])] == [1] * 5 + [0] * 251

cases = [(n, step, some_row(n) + some_row(n)) for step in (1, 2, 3, 4, 6, 8) for n in (step, 5 * step, 40 * step, 200 * step) for _ in range(12)]
used = set()
for (n, step, rows), (*_, got) in zip(cases, program.batch("filter", cases, both=True)):
    tries = [filtered(rows[:n], rows[n:], step, f) for f in range(5)]
    costs = [sum(min(v, 256 - v) for v in row) for row in tries]
    best = costs.index(min(costs))
    used.add(best)
    assert got == bytes([best]) + tries[best], (n, step, costs, got[0])
assert used == set(range(5))

matrix = ["16462646", "77777777", "56565656", "77777777", "36463646", "77777777", "56565656", "77777777"]      # section 8.1
cases = [(w, h, bits, p, b"") for w in (*range(1, 18), 1000) for h in (1, 2, 3, 4, 5, 7, 8, 9, 100) for bits in (1, 4, 24, 64) for p in range(7)]
passes = {}
for (w, h, bits, p, _), (plain, laced, size, most, _) in zip(cases, program.batch("sizes", cases)):
    pw, ph = divmod(size, 65536)
    cells = [(x, y) for y in range(h) for x in range(w) if matrix[y % 8][x % 8] == str(p + 1)]
    assert pw * ph == len(cells) and (not cells or (pw, ph) == (len({x for x, _ in cells}), len({y for _, y in cells})))
    assert laced <= most
    assert plain == h * (1 + (w * bits + 7) // 8)
    passes[w, h, bits] = passes.get((w, h, bits), 0) + (ph * (1 + (pw * bits + 7) // 8) if cells else 0)
    assert p < 6 or laced == passes[w, h, bits], (w, h, bits)
program.prove(domains="interval")
print("WP-12 PASS: filters and passes as the specification has them")
