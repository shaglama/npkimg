#!/usr/bin/env python3
"""The blueprint against itself and against the code: each port has one owner that provides it, no file has writers in two
tracks, the file tree is the repository's, the frozen signatures are those of the source, and scripts/ci.sh runs every gate."""

from pathlib import Path, PurePosixPath
import re

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / "research/NPKIMG-MASTER-BLUEPRINT.md").read_text()


def rows(prefix: str, numbers: range) -> dict[str, list[str]]:
    """The leading columns of a table. Later cells may contain pipes."""
    found = {}
    for line in TEXT.splitlines():
        if line.startswith(f"| `{prefix}"):
            cells = [cell.strip() for cell in line.split("|", 6)[1:]]
            key = cells[0].strip("`")
            assert key not in found and len(cells) == 6, f"{key} is there twice, or its row is malformed"
            found[key] = cells
    want = [f"{prefix}{n:02}" for n in numbers]
    assert list(found) == want, f"rows of {prefix}: {sorted(set(want) ^ set(found)) or 'out of order'}"
    return found


def section(title: str) -> str:
    start = TEXT.index(title)
    return TEXT[start:TEXT.index("\n### ", start + 5)]


def tight(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


# --- Ports and work packages
owners = {port: re.match(r"`(WP-\d\d)`", cells[2])[1] for port, cells in rows("PORT-IMG-", range(1, 13)).items()}
providers, writers, tracks = {}, {}, set()
for wp, cells in rows("WP-", range(28)).items():
    port = re.fullmatch(r"`.+ -> (NONE|PORT-IMG-\d\d)`", cells[4])[1]
    if port != "NONE":
        assert port not in providers, f"{port} is provided by {providers[port]} and {wp}"
        providers[port] = wp
    track = re.fullmatch(r"`(Stage [04]|Stage [123] / Track ([A-F]))`", cells[1])
    tracks.add(track[2] or track[1])
    for name in re.findall(r"`([^`]+)`", re.sub(r"\(Part[^)]*\)", "", cells[3])):
        path = PurePosixPath(name)
        assert (ROOT / path).is_file(), f"{wp} owns {path}, which isn't there"
        for other, (its_track, its_wp) in writers.items():
            assert path != other or its_track == track[1][-7:], f"{wp} and {its_wp} both write {path}"
        writers[path] = track[1][-7:], wp
assert owners == providers, {p: (owners[p], providers.get(p)) for p in owners if owners[p] != providers.get(p)}
assert tracks == {"Stage 0", "Stage 4", *"ABCDEF"}

# --- The file tree
tree, folders = set(), []
for line in section("### 3.1").splitlines():
    if m := re.match(r"((?:│   |    )*)[├└]── ([\w./*,{} -]+?)(?:\s+#.*)?$", line):
        depth = len(m[1]) // 4
        for name in re.split(r", | / ", m[2].strip()):
            folders[depth:] = [name.strip("/")]
            if not name.endswith("/"):
                tree.add("/".join(folders))
drawn = {p for p in tree if p.startswith(("src/", "tools/", "scripts/"))}
there = {str(p.relative_to(ROOT)) for folder in ("src", "tools", "scripts") for p in (ROOT / folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts}
assert drawn == there, f"in the tree or in the repository only: {sorted(drawn ^ there)}"
missing = [p for p in tree if p.startswith("tests/") and "NN" not in p and not (ROOT / p).is_file()]
assert not missing, f"tests that aren't there: {missing}"

# --- The frozen signatures
source = {}
for path in [*(ROOT / "src").rglob("*.npk"), ROOT.parent / "npkcompress/src/checksum/adler_crc32.npk"]:        # which compress_port.npk hands on
    for m in re.finditer(r"^pub func:(\w+) = (.*?)(?: pure)? never fails \{", path.read_text(), re.M | re.S):
        source.setdefault(m[1], set()).add(tight(m[2]))
types = lambda signature: re.sub(r"(?<=:)\w+(?=[,)])", "", signature)       # noqa: E731    parameters may have other names
frozen = re.findall(r"^pub func:(\w+)\s*= (.*?) never fails", section("### 3.3") + section("### 4.2"), re.M | re.S)
for name, signature in frozen:
    signature = re.sub(r" pure$", "", tight(signature))
    assert any(types(signature) == types(s) for s in source.get(name, ())), f"{name} is {source.get(name, 'not there')}, and not {signature}"

# --- The gates
ran = (ROOT / "scripts/ci.sh").read_text()
gates = re.findall(r"^\| `(AT-IMG-\d\d)`", TEXT, re.M)
assert gates == [f"AT-IMG-{n:02}" for n in range(1, 25)], gates
left = [gate for gate in gates if gate not in ran]
assert not left, f"scripts/ci.sh doesn't name {left}"
print(f"plan PASS: 28 work packages, 12 ports, {len(drawn)} files, {len(frozen)} frozen signatures and {len(gates)} gates are as the blueprint has them")
