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
MODELS = {name: PNG for name in ("png_palette", "png_indexed", "png_grey", "png_rgb", "png_rgba", "png_wide", "png_grey_alpha")}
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
MODELS |= {name: ("compress_port.deflate_step=proofs.deflate_model", "png_filters.filter_row=proofs.filter_model") for name in ("png_encode", "png_encode_wide")}
FACADE = ("probe.probe_image=proofs.probe_model", "probe.codec_head=proofs.head_model", "npkimg_api.codec_decode=proofs.decode_model",
          "npkimg_api.codec_icc=proofs.profile_of_model", "resample.resample_rows=proofs.rows_model", "transform_blit.blit=proofs.blit_model",
          "transform_blit.blit_turned=proofs.turned_model", "premul_swizzle.row_convert=proofs.convert_model",
          "img_session.image_pixels=proofs.pixels_of_model", "png_apng.png_encode=proofs.encoded_png_model", "qoi.qoi_encode=proofs.encoded_or_model",
          "netpbm_tga.tga_encode=proofs.encoded_or_model", "netpbm_tga.netpbm_encode=proofs.encoded_model")
MODELS |= {name: FACADE for name in ("facade", "facade_sizes", "facade_parts")}
MODELS["facade_film"] = ("probe.probe_image=proofs.good_probe_model", "probe.codec_head=proofs.good_head_model", "gif.gif_parse=proofs.gif_info_model",
                         "npkimg_api.codec_frame=proofs.frame_model", "npkimg_api.codec_frame_decode=proofs.frame_pixels_model",
                         "anim_canvas.clear_area=proofs.clear_model", "anim_canvas.copy_area=proofs.copy_model", "anim_canvas.draw_area=proofs.draw_area_model",
                         "anim_canvas.publish_area=proofs.publish_model", "npkimg_api.codec_decode=proofs.decode_model")
for name in "facade", "facade_sizes", "facade_parts", "facade_film":        # NIKOS can't follow the bytes of a buffer to another place
    MODELS[name] += ("byte_cursor.trade_buffers=proofs.trade_model",)
MODELS["wp01_session"] = ("byte_cursor.trade_buffers=wp01_session.trade_model",)       # of the harness in tests/wp01_session.npk, for wp27_proofs.py
RELATIONS = "facade_sizes", "facade_parts", "facade_film"          # these need the manifest's domain too, which takes long
MODELS["icc"] = "png_apng.inflate_profile=proofs.inflated_model", "webp_vp8_riff.webp_parse=proofs.webp_info_model"
MODELS["icc_jpeg"] = ("jpeg_exif.icc_parts=proofs.parts_model",)
MODELS["images"] = ("gif.draw_image=proofs.gif_image_model", "jpeg_exif.jpeg_pixels=proofs.jpeg_image_model", "png_apng.decode_image=proofs.png_image_model",
                    "webp_vp8_riff.decode_coded=proofs.webp_image_model")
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
        program.prove(f"{name}_harness", domains="" if name in RELATIONS else "interval", models=MODELS.get(name, ()))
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
