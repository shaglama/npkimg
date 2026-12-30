#!/usr/bin/env bash
# scripts/ci.sh [--part K/N]
#
# Every gate of npkimg: the Phase-0 seed, the proof gate, and one suite for each work package. What a suite checks is
# written at its top. --part 2/4 runs every fourth step, beginning with the second: four machines share the work.
#
# npkcompress has to be checked out next to this repository. NIKOS is needed too: where it is not installed, as on hosted
# runners, NPKIMG_ALLOW_NO_NIKOS=1 leaves the proofs out and says so; everything else runs.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

part=1 parts=1
if (( $# > 0 )); then
    [[ $# == 2 && "$1" == --part && "$2" =~ ^([1-9])/([1-9])$ ]] && (( BASH_REMATCH[1] <= BASH_REMATCH[2] )) || {
        echo "usage: scripts/ci.sh [--part K/N]" >&2
        exit 2
    }
    part="${BASH_REMATCH[1]}" parts="${BASH_REMATCH[2]}"
fi

[[ -f ../npkcompress/src/api/npkcompress_api.npk ]] || {
    echo "[ci] FAIL: ../npkcompress is missing: git clone https://github.com/shaglama/npkcompress next to this repository" >&2
    exit 1
}

has_nikos=0
if command -v "${IKOS_PP:-ikos-pp}" >/dev/null 2>&1 && command -v "${IKOS_ANALYZER:-ikos-analyzer}" >/dev/null 2>&1; then
    has_nikos=1
elif [[ "${NPKIMG_ALLOW_NO_NIKOS:-0}" != "1" ]]; then
    echo "[ci] FAIL: ikos-pp / ikos-analyzer not found (set NPKIMG_ALLOW_NO_NIKOS=1 to do without the proofs)" >&2
    exit 1
fi

count=0 ran=0
step() { # label, command...
    count=$((count + 1))
    (( (count - 1) % parts == part - 1 )) || return 0
    echo "=== [$count] $1 ==="
    shift
    "$@"
    ran=$((ran + 1))
}

if (( has_nikos )); then
    step "Phase-0 seed (AT-IMG-01, AT-IMG-03)" bash scripts/verify_seed.sh --require-nikos
    step "the proof gate finds planted faults" python3 -B tests/nikos_gate.py
else
    step "Phase-0 seed (AT-IMG-01), without NIKOS" bash scripts/verify_seed.sh
fi
step "the blueprint, the code and this script agree" python3 -B tests/check_npkimg_plan.py
step "WP-01 session, handles and quota (AT-IMG-02)" python3 -B tests/wp01_session.py
step "WP-02 formats, limits and byte helpers" python3 -B tests/wp02_contracts.py
step "WP-03 npkcompress through one file (AT-IMG-04, AT-IMG-23)" python3 -B tests/wp03_compress.py
step "WP-04 to WP-06 sRGB tables, pixel rows, primaries, JPEG colours (AT-IMG-05)" python3 -B tests/wp04_color.py
step "WP-07 what a file is, from its first bytes (AT-IMG-06)" python3 -B tests/wp07_probe.py
step "WP-08 Netpbm and TGA (AT-IMG-06)" python3 -B tests/wp08_netpbm_tga.py
step "WP-09 QOI (AT-IMG-07)" python3 -B tests/wp09_qoi.py
step "WP-10 BMP (AT-IMG-08)" python3 -B tests/wp10_bmp.py
step "WP-11 ICO and CUR (AT-IMG-08)" python3 -B tests/wp11_icons.py
step "WP-12 PNG filters and Adam7" python3 -B tests/wp12_png_filters.py
step "WP-13 PNG, both ways (AT-IMG-09, AT-IMG-10)" python3 -B tests/wp13_png.py
step "WP-14 animated PNG (AT-IMG-11)" python3 -B tests/wp14_apng.py
step "WP-15, WP-16 GIF (AT-IMG-12)" python3 -B tests/wp15_gif.py
step "WP-17 blocks of JPEG: transform, tables, bits (AT-IMG-13)" python3 -B tests/wp17_jpeg_block.py
step "WP-18, WP-19 JPEG (AT-IMG-14)" python3 -B tests/wp18_jpeg.py
step "WP-20 lossless WebP (AT-IMG-15)" python3 -B tests/wp20_webp_lossless.py
step "WP-21 lossy WebP (AT-IMG-16)" python3 -B tests/wp21_webp_lossy.py
step "WP-22 extended and animated WebP (AT-IMG-16)" python3 -B tests/wp22_webp_container.py
step "row sink: orientation, reduction and formats" python3 -B tests/wp23_sink.py
step "WP-23 images in other sizes (AT-IMG-17)" python3 -B tests/wp23_resample.py
step "WP-24 parts, blends, borders, frames and turns (AT-IMG-18)" python3 -B tests/wp24_blit.py
step "WP-25 atlas packer (AT-IMG-19)" python3 -B tests/wp25_atlas.py
step "WP-26 facade and command line (AT-IMG-20)" python3 -B tests/wp26_facade.py
step "random files against the references" python3 -B tests/differential_oracle.py
step "CVE reproducers, bombs and damaged files (AT-IMG-21)" python3 -B tests/cve_bomb_regression.py
step "no floating point, no recursion, a harness for every function (AT-IMG-22)" python3 -B tests/wp27_proofs.py --only code
step "Z3 on the obligations of the compiler (AT-IMG-22)" python3 -B tests/wp27_proofs.py --only z3
step "speed next to Pillow and qoi (AT-IMG-24)" python3 -B tests/bench_decode.py
if (( has_nikos )); then
    step "NIKOS on the whole library, with files of any bytes (AT-IMG-22)" python3 -B tests/wp27_proofs.py --only nikos
fi

echo "[ci] $ran of $count steps passed (part $part/$parts)$( (( has_nikos )) || echo ', without the proofs')"
