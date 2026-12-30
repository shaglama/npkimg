#!/usr/bin/env python3
"""WP-02: the formats and limits, and the helpers that read headers and move bytes, at -O0 and -O2. NIKOS proves the
reading of any header, and `=>! wild` stands nowhere but in the helpers."""

from pathlib import Path
import re

from suite import ROOT, Program

program = Program(Path(__file__).with_suffix(".npk"))
program.both()
program.prove()
wild = {str(path.relative_to(ROOT)) for path in (ROOT / "src").rglob("*.npk") if "=>! wild" in re.sub("//.*", "", path.read_text())}
assert wild <= {"src/session/byte_cursor.npk"}, f"`=>! wild` outside byte_cursor.npk: {wild}"
print("WP-02 PASS: headers are read to their end and no further, and sizes and strides agree")
