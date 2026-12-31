#!/usr/bin/env python3
"""WP-01: the session's images, handles and quota (AT-IMG-02), run at -O0 and -O2 and proven with NIKOS."""

from pathlib import Path

from suite import Program

program = Program(Path(__file__).with_suffix(".npk"))
program.both()
program.prove(models=("byte_cursor.trade_buffers=wp01_session.trade_model",))
print("WP-01 PASS: images come and go, a released handle finds nothing, and the account of their bytes returns to zero")
