# npkimg

[![CI](https://github.com/shaglama/npkimg/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/shaglama/npkimg/actions/workflows/ci.yml)

Images for the [npkgui](https://github.com/shaglama/npkgui) stack, written in
[Nitpick](https://github.com/alternative-intelligence-cp/nitpick) without libc or C libraries: decoders, encoders,
animations, scaling in linear light, and an atlas packer.

Image files are untrusted input. Every access is checked, the caller sets the limits, nothing is allocated before the
size has passed them, and a damaged file is a status and never a trap. There is no floating point, so a file gives the
same pixels on every machine.

| Format | Decode | Encode |
| :--- | :--- | :--- |
| PNG (third edition) | all colour types and depths, Adam7, palettes, `tRNS`, `cICP`, Exif orientation, APNG | levels 0 to 9, 8 and 16 bits |
| JPEG | baseline and progressive, grey, YCbCr, RGB, CMYK and YCCK, any sampling, restart markers, Exif orientation | no |
| WebP | lossy and lossless, alpha, metadata, animations | no |
| GIF | 87a and 89a, interlaced, animations | no |
| BMP | all headers from OS/2 1.x to V5, 1 to 32 bits, bit fields, RLE4, RLE8 | no |
| ICO, CUR | bitmaps and PNG files, masks, hotspots, choice of the best size | no |
| QOI | yes | yes |
| Netpbm | PBM, PGM, PPM, text and raw, and PAM, up to 16 bits | PGM, PPM, PAM |
| TGA | colours, greys and palettes, raw and run-length coded | raw and run-length coded |

What a file decodes to is compared with libpng, libjpeg-turbo, libwebp and the other references on their own test
suites: lossless formats, JPEG and WebP give the same bytes as `djpeg` and `dwebp -nodither`.

## Use

Check out [npkcompress](https://github.com/shaglama/npkcompress) next to this repository, and import the facade by
relative path:

```nitpick
use "../../npkimg/src/api/npkimg_api.npk".*;

// The pixels of any image file, upright, premultiplied and in the order that a window wants.
func:show = NIL(ImgSession->:s, fixed uint8[]:file) never fails {
    DecodeOptions:opt = DecodeOptions{ out_format: PixelFormat.Bgra8Premul, apply_orientation: true, reduce_log2: 0i32, icon_target_px: 0i32 };
    DecodeResult:r = raw decode_auto(s, file, DEFAULT_GUI_IMAGE_LIMITS, opt);
    if (r.status == ImgStatus.Ok) {
        ImageSurface:info = raw image_surface(s, r.image);       // width, height, stride_bytes, ...
        fixed uint8[]:px = raw image_pixels(s, r.image);
        // draw the rows of px
    }
    drop image_release(s, r.image);
    pass NIL;
};
```

Images live in an `ImgSession`, which the caller makes with `session_new`, and are named by handles. A handle of an image
that was released finds nothing; it never finds another image.

| Task | Functions |
| :--- | :--- |
| What a file is | `probe_image` reads the format and size from its first bytes and allocates nothing |
| Decode | `decode_auto`, `decode_as` for a known format (TGA has no mark to know it by), `decode_font_bitmap_strike` for glyphs |
| Films | `decode_into` puts one picture after the other into the same memory |
| Animations | `anim_open`, `anim_next_frame`, `anim_rewind`, `anim_close` for APNG, GIF and WebP |
| Raw pixels | `import_raw`, `image_surface`, `image_pixels`, `image_icc`, `image_release` |
| Encode | `encode_png`, `encode_qoi`, `encode_netpbm`, `encode_tga`, each with a function `..._bound` for the room it needs |
| Scale | `resample` with `Box`, `Bilinear`, `Mitchell` or `Lanczos3`, `mip_level` |
| Cut and turn | `image_crop`, `image_turn` |
| Draw into a buffer | `blit`, `blit_with_border`, `blit_nine`, `blit_turned` |
| Atlas | `atlas_new`, `atlas_insert`, `atlas_release`, `atlas_reset`: places on a page, for glyphs that come and go or for a sheet |

What to know before relying on it:

- **Limits.** `ImageLimits` bounds the size, the pixels, the frames, the work of a call (`max_ticks`) and the bytes that the
  session holds at once (`max_alloc_bytes`). `DEFAULT_GUI_IMAGE_LIMITS` allows 64 megapixels and 256 MiB,
  `ICON_IMAGE_LIMITS` one megapixel and 16 MiB.
- **Large photographs.** `reduce_log2` decodes at a half, a quarter or an eighth of the size, row by row: 4096 x 4096 pixels
  fit into a quota of 16 MiB.
- **Colours.** Pixels are sRGB. PNG files that declare BT.2020 or Display P3 with `cICP` are converted. What isn't
  converted (ICC profiles, `gAMA` with `cHRM`, PQ and HLG) is returned as stored, with `WARN_COLOR_NOT_CONVERTED`.
- **Premultiplied** means `round(c * a / 255)` on the encoded bytes, everywhere in the stack. Scaling converts to linear
  light and back.
- **Warnings.** `Ok` with bits in `warnings` is an image with a flaw, such as one that ends early. The
  [bits](src/contracts/errors.npk) say which.

## Command line

`scripts/build.sh -o DIR src/bin/npkimg_cli.npk` builds `DIR/npkimg_cli.O2`.

```text
npkimg info FILE...
npkimg hash FILE...
npkimg convert [OPTIONS] INPUT OUTPUT
npkimg frames INPUT PREFIX
npkimg bench RUNS FILE...
```

`convert` writes PNG, QOI, TGA, PPM, PGM or PAM, by the ending of `OUTPUT`, which must not exist yet. Its options are
`--size 800x600`, `800x` or `x600`, `--filter box`, `bilinear`, `mitchell` or `lanczos`, `--reduce 1` to `3`, and
`--level 0` to `9` for PNG. `frames` writes every frame of an animation as a PNG file. `hash` prints a checksum of the
pixels, and `bench` the shortest time of several runs.

## Speed

Megapixels per second in one thread, decoded from memory to 8-bit RGBA, on one machine. The references are Pillow 13
(zlib 1.3.1, libjpeg-turbo 3.2.0, libwebp 1.6.0) and `qoi` 0.8, in the same run. They are C with hand-written vector code.
`tests/bench_decode.py` measures this anew and fails when a row falls below half of its ratio.

| | kodim23, 768 x 512 | reference | | wikipedia_008, 1152 x 858 | reference | |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| PNG | 25.5 | 51.4 | 0.50x | 33.2 | 53.8 | 0.62x |
| JPEG, baseline | 42.5 | 191.8 | 0.22x | 47.0 | 185.4 | 0.25x |
| JPEG, progressive | 20.9 | 90.2 | 0.23x | 22.2 | 93.5 | 0.24x |
| WebP, lossless | 11.9 | 37.7 | 0.32x | 15.9 | 33.3 | 0.48x |
| WebP, lossy | 20.4 | 81.8 | 0.25x | 23.2 | 55.5 | 0.42x |
| GIF | 27.9 | 105.2 | 0.27x | 29.4 | 115.6 | 0.25x |
| QOI | 64.2 | 161.0 | 0.40x | 63.7 | 150.2 | 0.42x |
| PNG encode, level 1 | 6.2 | 10.8 | 0.57x | 7.3 | 11.0 | 0.66x |
| QOI encode | 58.5 | 115.4 | 0.51x | 69.9 | 110.3 | 0.63x |

The 30 basic PNG files of PngSuite, 32 x 32 pixels each, take 0.14 ms each, 0.49x the speed of Pillow.

## Tests

```sh
python3 tests/corpora.py                # fetches the images of the test suites into ~/.cache/npkimg
python3 tests/suite.py --references     # and the reference decoders
scripts/ci.sh                           # every gate
```

Each work package has its driver `tests/wpNN_*.py`. All run at `-O0` and `-O2`, which have to answer the same. Besides:

- `tests/differential_oracle.py` writes thousands of files with random pictures and settings and compares every sample with
  Pillow's.
- `tests/cve_bomb_regression.py` has the files that broke other decoders, decompression bombs, and a million damaged files.
- `tests/wp27_proofs.py` proves without running anything:
  [NIKOS](https://github.com/alternative-intelligence-cp/nikos) finds no access outside of a buffer, no null pointer and no division
  by zero behind some 70 harnesses that between them call every function, for files of any bytes, and Z3 decides the obligations that the
  compiler states. What either leaves open is checked at run time and is counted in `tests/open_obligations.json` and
  `tests/nikos_unreached.json`. `NPKIMG_ALLOW_NO_NIKOS=1` leaves NIKOS out where it isn't installed, and says so.

The [blueprint](research/NPKIMG-MASTER-BLUEPRINT.md) has the design, the rules that every codec keeps and the frozen
signatures. Apache-2.0, see [LICENSE](LICENSE).
