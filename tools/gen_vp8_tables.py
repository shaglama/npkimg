#!/usr/bin/env python3
"""Writes src/codecs/vp8_tables.npk from the text of RFC 6386: gen_vp8_tables.py rfc6386.txt
(https://www.rfc-editor.org/rfc/rfc6386.txt). With --check it only compares."""

from pathlib import Path
import re
import sys

TARGET = Path(__file__).resolve().parents[1] / "src/codecs/vp8_tables.npk"
TABLES = (("const Prob coeff_update_probs [4] [8] [3]", 1056, "COEF_UPDATE", "uint8", "Section 13.4: how probable a new probability is, by kind of block, band, context and node."),
          ("const Prob default_coeff_probs [4] [8] [3]", 1056, "COEF_DEFAULT", "uint8", "Section 13.5: the probabilities of a frame that sends none."),
          ("const Prob kf_bmode_prob [num_intra_bmodes] [num_intra_bmodes]\n     [num_intra_bmodes-1] =", 900, "SUBMODE", "uint8",
           "Section 11.5: how to read the mode of a subblock, by the modes above and to the left of it."),
          ("static const int dc_qlookup[QINDEX_RANGE] =", 128, "DC_STEP", "int64", "Section 14.1: the quantizer steps of DC and AC."),
          ("static const int ac_qlookup[QINDEX_RANGE] =", 128, "AC_STEP", "int64", ""))


def numbers(text: str, start: str) -> list[int]:
    """All numbers in the braces that follow `start`."""
    at = text.index("{", text.index(start))
    depth = 0
    for end in range(at, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            break
    return [int(n) for n in re.findall(r"\b\d+\b", re.sub(r"/\*.*?\*/", "", text[at:end], flags=re.S))]


def module(rfc: str) -> str:
    rfc = re.sub(r"\n+Bankoski, et al\.[^\n]*\n\x0c?\n?RFC 6386[^\n]*\n+", "\n", rfc)          # the edges of the pages
    out = ["// Written by tools/gen_vp8_tables.py from RFC 6386. Don't edit.\nmod:vp8_tables;\n"]
    for start, count, name, kind, says in TABLES:
        values = numbers(rfc, start)
        assert len(values) == count, f"{name}: {len(values)} numbers"
        lines, line = [], "   "
        for v in values:
            cell = f" {v}{'u8' if kind == 'uint8' else 'i64'},"
            if len(line) + len(cell) > 150:
                lines.append(line)
                line = "   "
            line += cell
        body = "\n".join([*lines, line.rstrip(",")])
        out.append((f"// {says}\n" if says else "") + f"pub fixed {kind}[{count}]:{name} = [\n{body}\n];\n")
    return "\n".join(out)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--check"]
    if len(args) != 1:
        sys.exit(__doc__)
    text = module(Path(args[0]).read_text())
    if "--check" in sys.argv:
        assert TARGET.read_text() == text, f"{TARGET} is not what this script writes"
    else:
        TARGET.write_text(text)
