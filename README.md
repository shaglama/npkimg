# npkimg

[![CI](https://github.com/shaglama/npkimg/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/shaglama/npkimg/actions/workflows/ci.yml)

Images for the [npkgui](https://github.com/shaglama/npkgui) stack, written in [Nitpick](https://github.com/alternative-intelligence-cp/nitpick) without C libraries. **In development**: the
[execution order](https://github.com/shaglama/npkgui/blob/main/roadmap/EXECUTION-ORDER.md) shows which parts exist.

It will read PNG with APNG, JPEG, WebP, GIF, QOI, BMP, ICO, CUR, TGA and Netpbm, write PNG, QOI, TGA and Netpbm, and
resample in linear light. Image files are untrusted input: every access is checked, the caller sets the limits, and a
damaged file is a status and never a trap. There is no floating point, so the same file gives the same bytes everywhere.

[npkcompress](https://github.com/shaglama/npkcompress) does the inflating and has to be checked out next to this
repository. `scripts/ci.sh` runs every test; it needs the images that `python3 tests/corpora.py` fetches and the
reference decoders that `python3 tests/suite.py --references` puts into `~/.cache/npkimg`.

The [blueprint](research/NPKIMG-MASTER-BLUEPRINT.md) has the design. Apache-2.0, see [LICENSE](LICENSE).
