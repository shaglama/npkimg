"""What the drivers tests/wpNN_*.py share: building and running a test program, the proof gate, and the reference
decoders. `python3 tests/suite.py --references` puts those into ~/.cache/npkimg without touching the system (Ubuntu)."""

from concurrent.futures import ThreadPoolExecutor
import atexit
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
CACHE = Path.home() / ".cache/npkimg"
LEVELS = "O0", "O2"
PACKAGES = "libjpeg-turbo-progs", "webp"



def enum(name: str, source: str) -> list[str]:
    """The variants of an enum of the library, in the order of their numbers."""
    body = re.search(rf"enum:{name} = {{(.*?)}};", (ROOT / "src" / source).read_text(), re.S)[1]
    return re.findall(r"(\w+);", re.sub("//.*", "", body))


STATUS = enum("ImgStatus", "contracts/errors.npk")
FORMATS = enum("ImgFormat", "contracts/pixel_types.npk")
PIXELS = enum("PixelFormat", "contracts/pixel_types.npk")

for modules in CACHE.glob(f"venv/lib/python3.{sys.version_info.minor}/site-packages"):
    sys.path.insert(0, str(modules))


class Program:
    """A Nitpick program, built at -O0 and -O2 into a folder of its own that is removed at exit."""

    def __init__(self, source: Path):
        self.folder = Path(tempfile.mkdtemp(prefix=f"npkimg-{source.stem}-"))
        atexit.register(shutil.rmtree, self.folder, ignore_errors=True)
        command = [SCRIPTS / "build.sh", "-o", self.folder / "program", source]
        self.prefix = Path(subprocess.check_output(command, text=True).strip())
        self.ir = Path(f"{self.prefix}.ll")

    def run(self, *args, level: str = "O2", status: int | None = 0, timeout: float = 600) -> bytes:
        """What the program prints. An exit code other than `status` fails; None takes any below 90, failsafe's first."""
        result = subprocess.run([f"{self.prefix}.{level}", *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        good = 0 <= result.returncode < 90 if status is None else result.returncode == status
        said = result.stderr.decode(errors="replace")[-500:]
        assert good, f"{self.prefix.name}.{level} {' '.join(map(str, args))}: exit code {result.returncode} {said}"
        return result.stdout

    def both(self, *args, status: int | None = 0) -> bytes:
        """The same at -O0 and -O2, which have to print the same."""
        with ThreadPoolExecutor(2) as jobs:
            plain, fast = jobs.map(lambda level: self.run(*args, level=level, status=status), LEVELS)
        assert plain == fast, f"{self.prefix.name} {args}: -O0 and -O2 differ"
        return fast

    def batch(self, what: str, cases: list[tuple], both: bool = False) -> list[tuple]:
        """Runs many cases in one process (tests/batch.npk). A case is up to six integers and then bytes, an answer is
        four integers and then bytes."""
        with tempfile.NamedTemporaryFile(dir=self.folder) as file:
            for *numbers, data in cases:
                file.write(struct.pack("<7q", len(data), *numbers, *[0] * (6 - len(numbers))) + data)
            file.flush()
            out = self.both(what, file.name) if both else self.run(what, file.name)
        answers, at = [], 0
        while at < len(out):
            size, *numbers = struct.unpack_from("<5q", out, at)
            answers.append((*numbers, out[at + 40:at + 40 + size]))
            at += 40 + size
        assert at == len(out) and len(answers) == len(cases), f"{what}: {len(answers)} answers to {len(cases)} cases"
        return answers

    def no_floats(self) -> None:
        """No instruction of the program works with floating point."""
        body = [line for line in self.ir.read_text().splitlines() if line.startswith("  ")]
        found = [line for line in body if re.search(r"\b(half|bfloat|float|double|fp128|x86_fp80)\b", line)]
        assert body and not found, found[:3]

    def prove(self, *entries: str, traps: str | None = None, domains: str = "") -> None:
        """Every check that NIKOS makes on what these functions reach is proven. Without names: nikos_proof_harness.
        `domains="interval"` leaves out the manifest's domain, which takes long on large functions."""
        extra = (["--traps", traps] if traps is not None else []) + (["--domains", domains] if domains else [])
        def one(entry: str) -> str:
            command = [SCRIPTS / "verify_nikos.sh", *extra, self.ir]
            if entry:
                command.append(f"npk.{self.prefix.name}.{entry}")
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            assert result.returncode == 0, result.stdout
            return result.stdout.strip()
        with ThreadPoolExecutor(4) as jobs:
            for line in jobs.map(one, entries or ("",)):
                print(line)


def tool(name: str) -> str:
    """A reference program: the system's, or the one in the cache."""
    found = shutil.which(name) or shutil.which(name, path=CACHE / "tools/usr/bin")
    if not found:
        sys.exit(f"SKIPPED: {name} is missing: install {' and '.join(PACKAGES)}, or run python3 tests/suite.py --references")
    return found


def get_references() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-m", "venv", CACHE / "venv"], check=True)
    subprocess.run([CACHE / "venv/bin/pip", "install", "--quiet", "--no-deps", "--only-binary=:all:", "--require-hashes",
                    "-r", ROOT / ".github/ci/requirements.txt"], check=True)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["apt-get", "download", *PACKAGES], cwd=tmp, check=True)
        for package in Path(tmp).glob("*.deb"):
            subprocess.run(["dpkg", "-x", package, CACHE / "tools"], check=True)
    print(f"reference decoders are in {CACHE}")


if __name__ == "__main__":
    if sys.argv[1:] != ["--references"]:
        sys.exit("usage: python3 tests/suite.py --references")
    get_references()
