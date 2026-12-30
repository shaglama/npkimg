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

# What stands for functions that are proven elsewhere: in npkcompress, or by another harness here.
SINK = "row_sink.sink_row8=proofs.sink_row8_model", "row_sink.sink_row16=proofs.sink_row16_model"
PNG = "compress_port.inflate_step=proofs.inflate_model", "png_filters.unfilter_row=proofs.unfilter_model", *SINK
MODELS = {name: PNG for name in ("png_palette", "png_grey", "png_rgb", "png_rgba", "png_wide", "png_grey_alpha")}
MODELS |= {name: SINK[:1] for name in ("netpbm", "tga", "qoi", "bmp", "jpeg_rows", "jpeg_rows_more")}
JPEG = ("jpeg_exif.block_whole=proofs.block_whole_model", "jpeg_exif.block_part=proofs.block_part_model", "jpeg_huff_idct.idct_block=proofs.idct_model",
        "jpeg_exif.emit_rows=proofs.emit_model", "jpeg_exif.read_quant=proofs.quant_model", "jpeg_exif.read_huffman=proofs.huffman_model",
        "jpeg_huff_idct.huff_defaults=proofs.defaults_model")
MODELS |= {name: JPEG for name in ("jpeg", "jpeg_grey", "jpeg_pro", "jpeg_cmyk")}
MODELS["vp8l"] = ("webp_vp8l.read_groups=proofs.groups_model", "webp_vp8l.coded_pixels=proofs.pixels_model", "webp_vp8l.small_image=proofs.small_model",
                  "webp_vp8l.group_words=proofs.words_model", "webp_vp8l.count_groups=proofs.count_model")
MODELS["vp8"] = ("webp_vp8.read_setup=proofs.setup_model", "webp_vp8.read_block=proofs.block_model", "webp_vp8.read_residuals=proofs.residuals_model",
                 "webp_vp8.draw_block=proofs.draw_model", "webp_vp8.smooth_block=proofs.smooth_model")
MODELS["webp_alpha"] = ("webp_vp8l.vp8l_pixels=proofs.vp8l_model",)
MODELS["webp"] = ("webp_vp8l.vp8l_pixels=proofs.vp8l_model", "webp_vp8.vp8_planes=proofs.planes_model", SINK[0])
MODELS["netpbm"] = SINK
MODELS["icon"] = "png_apng.png_head=proofs.png_head_model", "png_apng.png_decode=proofs.png_decode_model", SINK[0]
MODELS["gif"] = "compress_port.lzw_all=proofs.lzw_model", SINK[0]
MODELS["png_icc"] = ("compress_port.inflate_step=proofs.profile_model",)

source = Path(__file__).with_suffix(".npk")
names = re.findall(r"pub func:(\w+)_harness", source.read_text())
wanted = sys.argv[1:] or names
assert set(wanted) <= set(names), f"no such harness: {set(wanted) - set(names)}"
program = Program(source)
program.both()
program.no_floats()


def prove(name: str) -> bool:
    begin = time.monotonic()
    try:
        program.prove(f"{name}_harness", domains="interval", models=MODELS.get(name, ()))
    except AssertionError as error:
        print(f"  {name}: {error}", flush=True)
        return False
    print(f"  {name}: {time.monotonic() - begin:.0f} s", flush=True)
    return True


with ThreadPoolExecutor(min(6, os.cpu_count() or 1)) as jobs:
    proven = sum(jobs.map(prove, wanted))
if proven < len(wanted):
    sys.exit(f"proofs FAIL: {len(wanted) - proven} harnesses are not proven")
print(f"proofs PASS: {proven} of {len(names)} harnesses are SAFE")
