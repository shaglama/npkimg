#!/usr/bin/env python3
"""WP-25: the atlas packer (AT-IMG-19). What it answers is drawn onto a page here: no two slots overlap, borders included, and
none leaves the page, in long sequences of requests and releases of all kinds. Both builds answer the same."""

from pathlib import Path
import struct

from suite import Program
import numpy as np

rng = np.random.default_rng(25)
program = Program(Path(__file__).with_suffix(".npk"))
program.no_floats()
program.prove(domains="interval")
SHELF, SHEET = 0, 1


def run(w: int, h: int, mode: int, border: int, steps: list[tuple[int, int, int]]) -> np.ndarray:
    """(0, w, h) asks for a slot, (1, n, 0) releases that of step n, (2, 0, 0) empties the page -> for each step ok, x, y, live"""
    data = b"".join(struct.pack("<3i", *s) for s in steps)
    [(*_, out)] = program.batch([], [(w, h, mode, border, data)], True)
    return np.frombuffer(out, "<i4").reshape(-1, 4)


def check(w: int, h: int, mode: int, border: int, steps: list) -> tuple[np.ndarray, np.ndarray]:
    """The answers, and the page at the end with the number of the step that took each pixel, or 0"""
    page = np.zeros((h, w), np.int32)
    answers = run(w, h, mode, border, steps)
    live = {}
    for n, ((what, a, b), (ok, x, y, count)) in enumerate(zip(steps, answers.tolist())):
        if what == 0 and ok:
            x, y, a, b = x - border, y - border, a + 2 * border, b + 2 * border
            assert x >= 0 and y >= 0 and x + a <= w and y + b <= h, (n, x, y, a, b)
            area = page[y:y + b, x:x + a]
            assert not area.any(), (n, "overlaps", set(area.ravel()) - {0})
            area[:] = n + 1
            live[n] = area
        elif what == 1 and a in live and mode == SHELF:
            live.pop(a)[:] = 0
        elif what == 2:
            page[:] = 0
            live.clear()
        assert count == len(live), (n, count, len(live))
    return answers, page


# --- 2,000 images of 8 x 8 to 128 x 128 on as many pages as it takes
sizes = rng.integers(8, 129, (2000, 2))
for mode, name in (SHELF, "shelves"), (SHEET, "guillotine"):
    left, shares = [(0, int(w), int(h)) for w, h in sizes], []
    while left:
        answers, page = check(1024, 1024, mode, 1, left)
        assert (answers == check(1024, 1024, mode, 1, left)[0]).all()
        shares.append((page > 0).mean())
        left = [s for s, a in zip(left, answers) if not a[0]]
    print(f"  {name}: {len(shares)} pages of 1024 x 1024, all but the last {min(shares[:-1]):.0%} to {max(shares[:-1]):.0%} full")

# --- Every second slot is released, and the same sizes in another order have room without a larger part of the page
for low, high, side in (8, 129, 4096), (10, 40, 1024), (16, 17, 640):
    steps = [(0, int(w), int(h)) for w, h in rng.integers(low, high, (900, 2))]
    before, page = check(side, side, SHELF, 1, steps)
    assert before[:, 0].all()
    gone = list(range(0, 900, 2))
    again = [steps[i] for i in rng.permutation(gone)]
    after, page_after = check(side, side, SHELF, 1, steps + [(1, i, 0) for i in gone] + again)
    assert after[-len(again):, 0].all() and page.any(1).sum() >= page_after.any(1).sum(), side
    # and when all are gone, the page is one piece again
    whole, _ = check(side, side, SHELF, 1, steps + [(1, int(i), 0) for i in rng.permutation(900)] + [(0, side - 2, side - 2), (0, 1, 1)])
    assert whole[-2:, 0].tolist() == [1, 0]

# --- A long life: glyphs come and go, some releases come twice or for a slot of an earlier page
for trial in range(6):
    w, h = (int(v) for v in rng.integers(30, 400, 2))
    steps, most = [], int(rng.integers(4, 90))
    for n in range(4000):
        kind = rng.random()
        if kind < 0.6:
            steps.append((0, int(rng.integers(-1, most)), int(rng.integers(-1, most))))
        elif kind < 0.9995 and n:
            steps.append((1, int(rng.integers(max(0, n - 300), n)), 0))
        else:
            steps.append((2, 0, 0))
    border = trial % 3
    for mode in SHELF, SHEET:
        answers, page = check(w, h, mode, border, steps)
        refused = [s for s, a in zip(steps, answers) if s[0] == 0 and not a[0]]
        assert refused and all(not a[0] for s, a in zip(steps, answers) if s[0] == 0 and min(s[1:]) < 1)

# --- Pages of odd kinds
assert run(100, 98, SHELF, 0, [(0, 100, 98), (0, 1, 1)])[:, 0].tolist() == [1, 0]
assert run(100, 98, SHELF, 1, [(0, 99, 5), (0, 98, 97), (0, 98, 96)])[:, 0].tolist() == [0, 0, 1]
assert run(1 << 26, 1 << 26, SHELF, 4096, [(0, 1 << 20, 1 << 20), (0, 2**31 - 1, 5), (0, 5, 2**31 - 1)])[:, :3].tolist() == [[1, 4096, 4096], [0, 0, 0], [0, 0, 0]]
for w, h, border in (0, 5, 0), (5, 0, 0), (-1, 5, 0), (2**31 - 1, 5, 0), (5, 5, -1), (5, 5, 4097):
    for mode in SHELF, SHEET:
        assert not run(w, h, mode, border, [(0, 1, 1), (1, 0, 0), (2, 0, 0), (0, 1, 1)]).any(), (w, h, border)
print("WP-25 PASS: slots of an atlas neither overlap nor leave the page, and what is released has room again")
