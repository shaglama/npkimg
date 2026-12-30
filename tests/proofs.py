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


def prove(name: str) -> None:
    begin = time.monotonic()
    program.prove(f"{name}_harness", domains="interval", models=MODELS.get(name, ()))
    print(f"  {name}: {time.monotonic() - begin:.0f} s", flush=True)


with ThreadPoolExecutor(min(6, os.cpu_count() or 1)) as jobs:
    list(jobs.map(prove, wanted))
print(f"proofs PASS: {len(wanted)} of {len(names)} harnesses are SAFE")
