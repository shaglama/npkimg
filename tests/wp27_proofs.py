#!/usr/bin/env python3
"""WP-27: what is proven about the whole library, without running it (AT-IMG-22).

Three programs of the tests together contain every function of src/ but those of the command line. In their IR this looks for
floating point and recursion, and in the source for `=>! wild` outside of src/session/byte_cursor.npk.

Z3 decides every row of `npkc --obligations`. npkc states them function by function, for any argument, so many are not theorems, such
as `the index is inside the slice` in a helper whose callers check it. For each row that Z3 does not discharge, the compiled code keeps its
check at run time. tests/open_obligations.json has their number per function and kind, which may not grow. Division by zero and of the
smallest number have none. --record writes the file anew.

NIKOS has to prove every access behind each harness, those of tests/proofs.npk and of the work packages. An access that it finds
unreachable from all of them is not proven, whatever the verdicts say: tests/nikos_unreached.json has the number of those per function,
which may not grow either. A function with vectors is analyzed as a part of its callers and has no count of its own.

How this is done is npkcompress's tests/wp25_proofs.py, from the checkout next to this one."""

import argparse
import collections
from concurrent.futures import ThreadPoolExecutor
import functools
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT.parent / "npkcompress/tests"))
import wp25_proofs as shared        # noqa: E402

shared.ROOT, shared.RECORD = ROOT, ROOT / "tests/open_obligations.json"
UNREACHED = ROOT / "tests/nikos_unreached.json"
WHOLE = "images", "wp24_blit", "wp25_atlas"
ADAPTERS = {"npk.compress_port.deflate_open", "npk.compress_port.deflate_step", "npk.compress_port.deflate_bound"}      # npkcompress proves what they call
OTHERS = "npkimg_cli", "npkimg_seed", "files"         # modules of src/ that are no part of the library


def settings() -> tuple[dict[str, tuple[str, ...]], tuple[str, ...]]:
    """MODELS and RELATIONS of tests/proofs.py, which runs everything when it is imported"""
    text = (ROOT / "tests/proofs.py").read_text()
    found = {}
    exec(text[text.index("SINK ="):text.index("source = Path")], found)
    return found["MODELS"], found["RELATIONS"]


def check_source() -> int:
    """`=>! wild` is in the helpers only. Returns how often."""
    found = collections.Counter()
    for path in (ROOT / "src").rglob("*.npk"):
        for line in path.read_text().split("\n"):
            found[str(path.relative_to(ROOT / "src"))] += len(re.findall(r"=>!\s*wild\b", line.split("//")[0]))
    found = +found
    assert found.keys() == {"session/byte_cursor.npk"}, found
    return found["session/byte_cursor.npk"]


def decided(program: Path, options: list[str], name: str, head: str, query: str) -> str:
    """Z3's verdict, which ~/.cache/npkimg/z3 keeps: the solver answers the same to the same question."""
    key = hashlib.sha256("\n".join((name, *options, head, query)).encode()).hexdigest()
    path = Path.home() / ".cache/npkimg/z3" / key[:2] / key
    if path.is_file() and (known := path.read_text()) in ("sat", "unsat", "unknown"):
        return known
    answer = shared.verdict(program, options, head, query)
    path.parent.mkdir(parents=True, exist_ok=True)
    half = path.with_name(f"{key}.{os.getpid()}")
    half.write_text(answer)
    half.replace(path)
    return answer


def prove(keep: Path, job: tuple[Path, str, str, tuple[str, ...]]) -> str:
    ll, entry, domains, stand_ins = job
    options = (["--domains", domains] if domains else []) + [x for m in stand_ins for x in ("--model", "npk." + m.replace("=", "=npk."))]
    done = subprocess.run([ROOT / "scripts/verify_nikos.sh", *options, ll, entry], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          env={**os.environ, "NIKOS_KEEP": str(keep)})
    return "" if done.returncode == 0 and "The program is SAFE" in done.stdout else f"{entry}: {done.stdout.strip()[-600:]}"


def unreached(keep: Path, library: set[str]) -> tuple[int, dict[str, int], set[str]]:
    """How many accesses the library has, per function those that no harness reaches, and the functions that are only in others."""
    places, seen = collections.defaultdict(set), collections.defaultdict(set)
    for ll in keep.glob("*.ll"):
        text = ll.read_text()
        lines = {m[1]: int(m[2]) for m in re.finditer(r"^!(\d+) = !DILocation\(line: (\d+)", text, re.M)}
        code = {name: shared.accesses(m[3], lines) for m in shared.FUNCTION.finditer(text) if (name := m[1] or m[2]) in library}
        for name, (form, found) in code.items():
            places[name, form] |= set(found.values())
        for path in keep.glob(f"{ll.stem}.*.db"):
            for name, line in sqlite3.connect(path).execute(
                    "SELECT DISTINCT f.name, s.line FROM checks c JOIN statements s ON s.id = c.statement_id"
                    " JOIN functions f ON f.id = s.function_id WHERE c.status != ?", (shared.DEAD,)):
                if name in code and line in code[name][1]:
                    seen[name, code[name][0]].add(code[name][1][line])
    # Another program may contain the function in a slightly different form. One form that is reached is enough.
    best = {}
    for (name, form), found in places.items():
        left = len(found - seen[name, form])
        best[name] = min(best.get(name, (left, len(found))), (left, len(found)))
    return sum(n for _, n in best.values()), {name: left for name, (left, _) in sorted(best.items()) if left}, library - best.keys()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 1) // 2))
    parser.add_argument("--record", action="store_true", help="write tests/open_obligations.json and tests/nikos_unreached.json")
    parser.add_argument("--only", choices=("code", "z3", "nikos"))
    args = parser.parse_args()
    wanted = lambda part: args.only in (None, part)     # noqa: E731
    pinned = tomllib.loads((ROOT / "nitpick.toml").read_text())["verify"]
    # Each program with harnesses, and the domains for them
    harnesses = {m[0]: m[1] for m in (re.search(r'program\.prove\((.*)\)', p.read_text()) and (p.stem, "interval" if 'domains="interval"' in p.read_text() else "")
                                      for p in sorted((ROOT / "tests").glob("wp*.py"))) if m and m[0] != "wp27_proofs"} | {"proofs": "interval"}
    with tempfile.TemporaryDirectory(prefix="npkimg-wp27-") as tmp, ThreadPoolExecutor(args.jobs) as pool:
        names = list(dict.fromkeys([*WHOLE, *(harnesses if args.only != "z3" else ())]))
        built = dict(zip(names, pool.map(lambda name: shared.build(Path(tmp), ROOT / f"tests/{name}.npk"), names)))
        code = {name: shared.functions(Path(f"{path}.ll")) for name, path in built.items()}
        modules = {m[1] for p in (ROOT / "src").rglob("*.npk") if (m := re.search(r"^mod:(\w+);", p.read_text(), re.M))} - set(OTHERS)
        library = {name for part in WHOLE for name in code[part] if name.startswith("npk.") and name.split(".")[1] in modules and ".vt." not in name}
        for path in sorted((ROOT / "src").rglob("*.npk")):
            text = path.read_text()
            module = re.search(r"^mod:(\w+);", text, re.M)[1]
            for name in re.findall(r"^(?:pub )?func:(\w+)", text, re.M) if module in modules else ():
                assert any(f.split("<")[0] == f"npk.{module}.{name}" for f in library), f"no program contains {module}.{name}"

        said, entries = [], []
        models, relations = settings()
        for name in harnesses if args.only != "z3" else ():
            roots = [f for f in code[name] if re.fullmatch(rf"npk\.{name}\.\w+_harness", f)]
            assert roots, f"{name}.npk has no harness"
            for f in roots:
                short = f.split(".")[-1].removesuffix("_harness") if name == "proofs" else ""
                entries.append((Path(f"{built[name]}.ll"), f, "" if short in relations else harnesses[name], models.get(short or name, ())))
        entries.sort(key=lambda e: e[2] != "")          # the slow ones first
        if wanted("code"):
            for name in WHOLE:
                shared.check_code(code[name])
            casts = check_source()
            seen = set()
            for ll, entry, *_ in entries:
                seen |= shared.reached(shared.calls(code[ll.stem]), [entry])
            whole = lambda names: {f.split("<")[0] for f in names}      # noqa: E731    one instance of a generic function will do
            alone = {f for f in whole(library) - whole(seen) - ADAPTERS if ":ToString." not in f}
            assert not alone, f"no harness calls {sorted(alone)}"
            assert not any(entry["unproven"] for entry in json.loads((ROOT / "tests/nikos_unproven.json").read_text()).values()), "tests/nikos_unproven.json has open places"
            said.append(f"{len(library)} functions without floating point or recursion, and {casts} wide accesses, all in byte_cursor.npk")
        if wanted("z3"):
            program, name = shared.solver(pinned)
            ask = functools.partial(decided, program, pinned["z3-options"], name)
            result = shared.decide([Path(f"{built[p]}.obligations") for p in WHOLE], library, pool, ask)
            said.append(f"{shared.judge(result, args.record)} ({name})")
        if wanted("nikos"):
            keep = Path(tmp) / "nikos"
            keep.mkdir()
            wrong = [w for w in pool.map(functools.partial(prove, keep), entries) if w]
            assert not wrong, "\n".join(wrong)
            total, left, inside = unreached(keep, library)
            if args.record:
                UNREACHED.write_text(json.dumps(left, indent=2) + "\n")
            known = json.loads(UNREACHED.read_text())
            more = [f"{name}: {n}, {known.get(name, 0)} recorded" for name, n in left.items() if n > known.get(name, 0)]
            assert not more, "accesses that no harness reaches, more than tests/nikos_unreached.json has:\n  " + "\n  ".join(more)
            if known != left:
                print("  tests/nikos_unreached.json has more than there are now: write it anew with --record")
            said.append(f"NIKOS finds nothing behind {len(entries)} harnesses and reaches {total - sum(left.values()):,} of {total:,} accesses and divisions from them, "
                        f"besides those of {len(inside)} functions that it saw inside of their callers")
    print(f"AT-IMG-22 {'PASS' if args.only is None else 'part'}: " + "; ".join(said))


if __name__ == "__main__":
    main()
