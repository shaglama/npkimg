#!/usr/bin/env python3
"""NIKOS on every harness of tests/proofs.npk: each codec with a file of any bytes, and the sink with any rows. With names
as arguments only those: `proofs.py qoi png`."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import re
import sys
import time

from suite import Program

source = Path(__file__).with_suffix(".npk")
names = re.findall(r"pub func:(\w+)_harness", source.read_text())
wanted = sys.argv[1:] or names
assert set(wanted) <= set(names), f"no such harness: {set(wanted) - set(names)}"
program = Program(source)
program.both()
program.no_floats()


def prove(name: str) -> None:
    begin = time.monotonic()
    program.prove(f"{name}_harness", domains="interval")
    print(f"  {name}: {time.monotonic() - begin:.0f} s", flush=True)


with ThreadPoolExecutor(min(6, os.cpu_count() or 1)) as jobs:
    list(jobs.map(prove, wanted))
print(f"proofs PASS: {len(wanted)} of {len(names)} harnesses are SAFE")
