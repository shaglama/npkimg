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

## Tests

```sh
python3 tests/corpora.py                # fetches the images of the test suites into ~/.cache/npkimg
python3 tests/suite.py --references     # and the reference decoders
scripts/ci.sh                           # every gate
```

Each work package has its driver `tests/wpNN_*.py`. All run at `-O0` and `-O2`, which have to answer the same.
[NIKOS](https://github.com/alternative-intelligence-cp/nikos) proves that no codec reads or writes outside of a buffer for a
file of any bytes (`tests/proofs.py`); `NPKIMG_ALLOW_NO_NIKOS=1` leaves that out where it isn't installed, and says so.

The [blueprint](research/NPKIMG-MASTER-BLUEPRINT.md) has the design, the rules that every codec keeps and the frozen
signatures. Apache-2.0, see [LICENSE](LICENSE).
