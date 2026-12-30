Model: Neon
Date: 2026-12-27
Project: `npkimg` — Zero-Float, Memory-Safe Multi-Format Image Codec, Color-Space & Atlas Pipeline in Nitpick
Target Repository: `https://github.com/shaglama/npkimg` (initial commit `91ed846d5d1c4a087cf807c65f21792a52e68d6f`, `Apache-2.0`)
Companion Repositories: `npkcompress` (`e934f11`), `npktext-shape` (`c7bd6c3`), `npkgui` (`80aed38`)
Mandate: `safety > correctness > performance > all else` (`100% --extra-picky=no-wildx`, zero-libc, zero-float deterministic core, Z3/`npkprove` + NIKOS `SAFE`)

# `npkimg` Master Engineering Blueprint & Agent Execution Plan

## 1. Executive Architectural Mandate & Live Repository Ground Truth

`npkimg` is Nitpick's native, zero-libc, formally verified image decoding, encoding, color-management, resampling, and texture-atlas engine. It sits directly above `npkcompress` (`https://github.com/shaglama/npkcompress`, initial commit `e934f11183b3607cf9dbd0e9a4787675e396b600`) and supplies decoded pixel surfaces, HiDPI-resampled icons, window/cursor assets (`ICO`/`CUR`), color-emoji bitmap strikes (`CBDT`/`CBLC` and `sbix` for `npktext-shape`), and packed GPU/software glyph-and-icon texture atlases to `npkgui` (`https://github.com/shaglama/npkgui`, initial commit `80aed381ba3041943b40c06ec264bff1e59d4cfc`).

Historically, C and C++ image codecs (`libwebp`, `libpng`, `libjpeg-turbo`, `giflib`, `stb_image`) have constituted one of the highest-severity Remote Code Execution (RCE) surfaces in modern software—exemplified by the zero-click `libwebp` **CVE-2023-4863** Huffman heap overflow, `libpng`'s **CVE-2025-65018** 16-bit interlaced row-buffer overflow and 2026 stride-truncation and Neon palette-expansion advisories (**CVE-2026-22801**, **CVE-2026-33636**), `stb_image`'s 16-bit PGM read as 8-bit (**CVE-2021-42716**) and multi-frame GIF heap overflow (**CVE-2026-5185**), and decompression/EXIF/APNG frame-accumulation bombs. Even memory-safe Rust crates (`zune-jpeg` v0.4.11 panics on truncated scans, platform-dependent floating-point SIMD IDCT/resampling drift) leave reliability and determinism gaps unsuitable for AILP-grade safety-critical systems.

`npkimg` eliminates every one of these failure classes structurally:

1. **100% `--extra-picky=no-wildx` Nitpick, Zero-Libc, Zero Panics on Untrusted Bytes**: Every malformed header, truncated stream, oversubscribed prefix tree, cyclic EXIF IFD, or quota violation returns a typed domain diagnostic (`ImgStatus` / `ImgResult<T>`) without triggering `failsafe` traps or leaking `wild` memory.
2. **Zero-Float Bit-Exact Determinism (`-O0 == -O2` Across All ISAs)**: All color-space conversions (`sRGB <-> Q16.16 Linear Light`, `YCbCr -> RGB BT.601`), JPEG 8x8 Inverse DCT (12-multiply integer Loeffler `jidctint` kernel), premultiplied-alpha compositing, and Mitchell-Netravali / Lanczos-3 / Box mipmap resampling operate purely in overflow-checked `int64` / `int128` fixed-point arithmetic and `fixed` static LUTs. Zero `float` or `double` instructions execute in any codec or pixel-pipeline core path.
3. **Unified `ImageLimits` + `TickBudget` Resource Firewall**: Every decode, encode, animation-frame step, and ancillary chunk (`iCCP`, `eXIf`, `zTXt`, `iTXt`) passes through a single mandatory pre-allocation budget gate checking `max_width`, `max_height`, `max_pixels`, `max_alloc_bytes` (accounting for *all* live session arenas, Adam7 scratch rows, Huffman tables, LZW stacks, and animation compose/previous canvases), `max_anim_frames`, and monotonic `TickBudget` operations.
4. **Linear-Light Filtering, Encoded-sRGB Compositing**: `npkgui` never filters (scales, mipmaps) images or blends text coverage in gamma-encoded sRGB (averaging a black/white checkerboard in sRGB code values gives `0.214` linear luminance instead of `0.5`, which darkens mipmaps and distorts text strokes). Finished `Bgra8Premul` images, icons and color glyphs are then composited on the encoded bytes with `premul_u8` alpha, the one convention both render backends share (`NPKRENDER-INTEGRATION-BLUEPRINT.md`, "Color & Alpha Space"). `npkimg` provides exact LUT-backed `Rgba8Srgb <-> Q16.16 Linear <-> Rgba8Premul` / `Bgra8Premul` pipelines plus zero-copy `Bgra8Srgb` swizzling for X11/Wayland/Win32/Metal surfaces and deterministic Guillotine + Shelf atlas packing.

---

## 2. Mandatory Nitpick Language, Build & Verification Rules for Agents

Agents implementing Work Packages in `shaglama/npkimg` MUST obey these compiler-verified Nitpick (`npkc` commit `3f8b455` / `2ab8d2c`) rules without exception. Any deviation causes hard compiler errors (`NITPICK-PARSE-*`, `NITPICK-TYPE-*`, `NITPICK-REACH-002`) or NIKOS warnings:

1. **Module, Type & Function Syntax**:
   - Every `.npk` file begins with `mod:<module_name>;` and imports siblings via `use "./path/to/file.npk".*;`.
   - Every `struct`, `enum`, `trait`, and `impl` uses `=` and a trailing `;`:
     `#[derive(Copy)] pub struct:ImageId = { int64:i; };`
     `#[derive(Copy)] pub enum:ImgFormat = { Raw; Netpbm; Tga; Qoi; Bmp; Ico; Cur; Png; Apng; Gif; Jpeg; Webp; };` (Notice: **every enum variant inside `{ ... }` ends with `;`**, and any `enum` stored inside a `#[derive(Copy)]` struct MUST itself carry `#[derive(Copy)]`, per `D-327` / `NITPICK-TYPE-087`).
   - Native functions returning no value declare `NIL(...)` and terminate with `pass NIL;` (`void` is strictly illegal outside `extern` blocks). Native functions are implicitly wrapped in `Result<T>` unless annotated `never fails` (or `pure never fails`); **never** write `Result<Foo>` as a function return type!
   - When calling a `never fails` helper, unwrap at the callsite with `raw fn(args)`. When propagating a fallible function's error, use `relay fn(args)`.
2. **Coding Conventions & Control Flow**:
   - **Single variable per line**, pointer asterisks/arrows adjacent to type (`wild uint8->:buf`), **zero implicit type conversions** (widen via `x => int64`; explicit modular narrow via `x =>! uint8` per `D-210.3`). Plain `+ - *` trap on overflow; modular math uses `+% -% *%`.
   - **Hex literals** are digit-first with a `hex` suffix (`0FFFFhexu32`); `0x...` is `NITPICK-LEX-003`. The `0x` constants in this document are prose notation, not source.
   - **Conditional expressions**: `is (cond) : then_expr : else_expr` (parenthesize nested `is` branches).
   - **Pattern matching (`pick`)**: Arms use qualified enum dot syntax `(ImgFormat.Png) { ... },` and the wildcard arm is **`(*) { ... }`** (**never** `_` or `(_)`, which triggers `NITPICK-PARSE-001` / `NITPICK-RESOLVE-002`).
   - **Exhaustive `failsafe` (`D-179` / `NITPICK-REACH-002`)**: Every test/CLI binary's `func:failsafe = int32(Error:e)` MUST explicitly name all 14 reachable runtime `Error` arms (`OutOfBounds`, `IntOverflow`, `DivByZero`, `DivOverflow`, `ShiftRange`, `LimitViolated`, `DecreasesViolated`, `HeapOom`, `HeapBadRequest`, `StackExhausted`, `MachineFault`, `Unreachable`, `WildLeak`, `DriverLeak`) before `(*)`, because `(*)` deliberately counts for nothing in `REACH-002`. `exit` is legal **only** in `main` and `failsafe`.
   - **Zero Recursion & Mandatory `decreases`**: Every `while` loop MUST carry an explicit `decreases <non_negative_int64_expr>` termination measure. Recursive functions (e.g., EXIF IFD traversal, tree decoding, Guillotine split) are **strictly forbidden**—use explicit bounded arrays/worklists in the `ImgSession` arena.
   - **Memory Lifetimes**: A `T[]` is a non-owning view that lives for one call (TYPE_REFERENCE §9.2.1); it is never a field that owns memory, and it can be returned only when it is rooted at a parameter. `ImgSession` owns the finished images, each in its own `buffer` (`buffer_new(n)` returns `n` zeroed bytes; `b[lo...hi]` is a checked `uint8[]` view), so growing the session never moves an existing surface. Callers hold `int64`-backed handles (`0 = NO_IMAGE`) and ask the session for a view when they need pixels. A codec does not see the session: it gets a `Budget` (what one call may still allocate and compute), holds its working memory in local `buffer`s that it charges first, and hands the finished surface over at the end, so none of the aliasing rules below applies to its inner loops. A view of session-owned memory that is stored in a local freezes the whole session until the local's block ends (`NITPICK-BORROW-015`, D-325): while it is live the compiler refuses a write to any other session field, a second view of another field, and a pointer into the session passed to a call. Views written inline in a call's argument list are accepted next to a pointer to a plain state struct (one that owns no `buffer` or `List`, as a field or as a list element), and next to the session pointer itself, which is the shape of the section 4.2 functions. Refused, even inline: a pointer to a sub-struct whose `buffer` the callee writes, next to a view of another session field. So a codec's inner loop is a function that receives a pointer to its plain state and its input and output views as parameters, and the session-level function builds those views in the call itself (`raw unfilter_strip(@s.png[k], s.scratch[lo...hi], s.surf[j][a...b])`); it does not hold them in locals. Each of these shapes was compiled and run with the pinned `npkc` on 2026-12-27; they are what its alias analysis accepts today, not a rule of the specification, so each track's first work package compiles a model of its call shape before it fixes internal signatures. (`alist` and `ahash`, which an earlier draft named, were removed from the language by D-041.) Never place `defer { dalloc(ptr); }` inside a factory function returning `ptr`.
   - **Wide Access** (each form was compiled and run with the pinned `npkc` and LLVM 20 on 2026-12-27): a word or a `simd<uint8, 16>` is loaded from a view with a ranged view plus `mcpy` into a local (`fixed uint8[]:w = s[pos...(pos + 16i64)]; simd<uint8, 16>:v = simd(0u8); discard(mcpy((@v) =>! wild uint8->, w.ptr, w.len));`), which `opt -O2` turns into one unaligned load; a store is the mirror image. Never load through a cast pointer (`(w.ptr =>! wild uint64->)[0i64]`): that load is emitted with the type's alignment and is undefined at an odd address. `simd` has elementwise operators (`+%` wraps on byte lanes) and no shuffles (D-194), so byte reordering is written with masks and shifts on `simd<uint32, 4>`. A run of bytes is copied with one `mcpy` between two ranged views. These helpers live in `src/session/byte_cursor.npk` and are the only places that write `=>! wild`.
   - **Reserved Keywords**: Never name variables or struct fields `limit`, `pass`, `fail`, `relay`, `raw`, `is`, `pick`, `fixed`, `wild`, `wildx`, `pure`, or `mod` (use `max_ticks` or `limits` instead of `limit`).
3. **NIKOS Two-Stage Bitcode Pipeline (`SROA` -> `ikos-pp` -> `ikos-analyzer`)**:
   - Because Nitpick's `is (c) : a : b` lowers to LLVM `select` and Nitpick's local variables use `alloca` slots, running `ikos-analyzer` on raw `.ll` fails on `select` or loses relational precision across `sdiv` guards. `scripts/verify_nikos.sh` MUST run:
     1. `opt --passes="function(sroa,instcombine<no-verify-fixpoint>,early-cse,instcombine<no-verify-fixpoint>,simplifycfg,lower-switch),dce" in.ll -o sroa.bc`
     2. `ikos-pp -opt=basic --entry-points="npk.<mod>.nikos_proof_harness" sroa.bc -o pp.bc`
     3. `ikos-analyzer -d=var-pack-dbm-congruence -a=boa -a=dbz -a=nullity -a=prover --entry-points="npk.<mod>.nikos_proof_harness" pp.bc`
     asserting **`0` definite unsafe checks, `0` warnings, and `The program is SAFE`**.

---

## 3. Repository Architecture & Frozen 12-Port Interface Contract (`PORT-IMG-01..12`)

### 3.1 Repository Directory Tree (`shaglama/npkimg`)

```text
npkimg/
├── LICENSE                              # Existing Apache-2.0 (commit 91ed846)
├── README.md                            # Architecture, format matrix & quickstart
├── nitpick.toml                         # Pinned LLVM 20.1.8, Z3 4.16.0 / npkprove
├── tools/
│   ├── gen_lanczos_lut.py               # Run by hand, output committed: the Lanczos filter of the resampler, in decimal arithmetic
│   ├── gen_vp8_tables.py                # Run by hand, output committed: takes the tables of src/codecs/vp8_tables.npk out of the text of RFC 6386
│   └── gen_srgb_lut.py                  # Run by hand, output committed: computes the tables of src/color/srgb_lut.npk with exact rational arithmetic (Python `fractions` / `decimal`, no binary floats)
├── scripts/
│   ├── build.sh                         # Out-of-tree --extra-picky=no-wildx static builder
│   ├── ci.sh                            # Every gate; --part K/N for one machine of several
│   ├── nikos_gate.py                    # Prepares the IR for NIKOS, and judges its verdicts (used by verify_nikos.sh)
│   ├── verify_seed.sh                   # Phase-0 seed + -O0/-O2 parity + NIKOS SAFE gate
│   └── verify_nikos.sh                  # Full library NIKOS + obligation verifier
├── src/
│   ├── contracts/
│   │   ├── handles.npk                  # PORT-IMG-01: ImageId, AnimId
│   │   ├── pixel_types.npk              # PORT-IMG-02: PixelFormat, ColorSpace, CicpTag, ImageSurface, ImageLimits, TickBudget, DecodeOptions, StrikeKind, ResampleFilter, DitherMode, ImgHeaderInfo, DecodeResult, EncodeResult, AnimInfo, AnimFrame
│   │   ├── errors.npk                   # PORT-IMG-02: ImgStatus and the WARN_ bits
│   │   └── compress_port.npk            # PORT-IMG-03: zlib inflate and deflate, CRC-32 and GIF LZW: a thin adapter over npkcompress (section 4.2)
│   ├── session/
│   │   ├── img_session.npk              # Single ImgSession arena container + quota accounting
│   │   ├── row_sink.npk                 # Where codecs put their rows: colours, reduction, orientation and output format in one pass
│   │   ├── anim_canvas.npk              # What APNG, GIF and WebP animations share: disposal, blending, converting what has changed
│   │   └── byte_cursor.npk              # Cursor for headers, and wide loads, stores and copies. The only file with `=>! wild`
│   ├── color/
│   │   ├── srgb_lut.npk                 # PORT-IMG-04: Exact 256-entry sRGB8->Q16.16 LUT & Q16.16->sRGB8 first-guess table + thresholds (generated)
│   │   ├── premul_swizzle.npk           # PORT-IMG-04: Exact premul/unpremul, RGBA<->BGRA swizzle (mask-and-shift on simd<uint32, 4>), exact 16->8 rounding, optional ordered dither
│   │   └── cicp_ycbcr.npk               # PORT-IMG-04: ITU-T H.273 cICP tags, Q16 primaries matrices (BT.2020, Display P3 -> sRGB), JPEG BT.601 full-range YCbCr/CMYK/YCCK -> RGB
│   ├── codecs/
│   │   ├── probe.npk                    # PORT-IMG-12 (`probe_image`): magic-byte format sniffer & non-allocating header inspector; `npkterm` calls it before any allocation
│   │   ├── netpbm_tga.npk               # PORT-IMG-05: PBM/PGM(8 & 16-bit)/PPM/PAM & TGA (raw + bounded RLE) baseline codecs
│   │   ├── qoi.npk                      # PORT-IMG-05: QOI v1.0 lossless decoder & encoder (exact end-marker & run-62 rules)
│   │   ├── bmp_ico_cur.npk              # PORT-IMG-06: BMP (CORE/INFO/V4/V5, BITFIELDS, bounded RLE4/8) + ICO/CUR + cursor hotspot
│   │   ├── png_filters.npk              # PORT-IMG-07: Sub/Up/Avg/Paeth unfiltering & heuristic encoding filters + Adam7 geometry
│   │   ├── png_apng.npk                 # PORT-IMG-07: W3C PNG 3rd Ed (2025-06-24) decoder/encoder + cICP/tRNS/eXIf + APNG acTL/fcTL/fdAT
│   │   ├── exif.npk                     # The orientation in Exif data, for PNG, JPEG and WebP
│   │   ├── gif.npk                      # PORT-IMG-08: GIF87a/89a streaming LZW (4096-entry deferred-clear safe) + GCE frame compositor
│   │   ├── jpeg_huff_idct.npk           # PORT-IMG-09: DHT canonical validator, integer 12-mul Loeffler IDCT, restart markers
│   │   ├── jpeg_exif.npk                # PORT-IMG-09: Baseline SOF0 + Progressive SOF2 decoder + cycle-safe Exif orientation (1..8)
│   │   ├── webp_vp8l.npk                # PORT-IMG-10: RFC 9649 VP8L lossless (CVE-2023-4863-proof 2-level prefix tables, 4 transforms, 120-dist LZ77)
│   │   ├── webp_vp8.npk                 # PORT-IMG-10: RFC 6386 VP8 key frames: boolean decoder, prediction, transforms, loop filter, YUV to RGB; and the ALPH plane
│   │   ├── vp8_tables.npk               # The tables of RFC 6386 (generated)
│   │   └── webp_vp8_riff.npk            # PORT-IMG-10: RFC 9649 RIFF container: stills, VP8X, metadata, ANIM/ANMF
│   ├── ops/
│   │   ├── resample.npk                 # PORT-IMG-11: Separable Q16.16 linear-light Box/Bilinear/Mitchell-Netravali/Lanczos-3 + mipmaps
│   │   ├── lanczos_lut.npk              # The filter's table (generated)
│   │   ├── transform_blit.npk           # PORT-IMG-11: Exif 1..8 lossless dihedral flips/rotations, sub-rect crop, Porter-Duff OVER compositor
│   │   └── atlas_packer.npk             # PORT-IMG-12: Deterministic Shelf + Guillotine rectangle packer with 1-px extrusion border
│   ├── api/
│   │   └── npkimg_api.npk               # PORT-IMG-12: Unified public facade for npkgui & npktext-shape (CBDT/CBLC/sbix strike helper)
│   ├── seed/
│   │   └── npkimg_seed.npk                 # Phase-0 executable contract & NIKOS proof harness
│   └── bin/
│       ├── files.npk                    # Files and arguments for the command line and the test programs
│       └── npkimg_cli.npk               # Standalone inspect / transcode / hash / benchmark CLI for differential testing
└── tests/
    ├── check_npkimg_plan.py             # Plan/contract parity checker
    ├── differential_oracle.py           # Exact (lossless) and bounded (lossy) comparison with the CI image's Pillow, libwebp `dwebp` and libjpeg-turbo `djpeg`; prints their versions
    ├── cve_bomb_regression.py           # Builds one reproducer per class of section 4 (CVE-2023-4863, CVE-2025-65018, CVE-2021-42716, CVE-2026-5185, ...) and the bombs
    ├── bench_decode.py                  # AT-IMG-24: decode and encode throughput against Pillow on the same host
    ├── wp27_proofs.py                   # AT-IMG-22: floats, recursion, Z3 on the compiler's obligations, NIKOS on every harness, and what no harness reaches
    ├── proofs.npk, proofs.py            # The NIKOS harnesses of the codecs, the operations and the facade, and what stands for functions with proofs of their own
    ├── corpora.lock                     # URL + SHA-256 of every external corpus a gate names (section 6, Inputs); corpora.py fetches them
    ├── suite.py, batch.npk, veil.npk    # What the drivers and test programs share: building, running many cases in one process, the proof gate, the reference decoders
    └── wpNN_*.npk / wpNN_*.py           # Each work package's own test programs and drivers (section 5.2, Test files)
```

### 3.2 Frozen 12-Port Contract Table (`PORT-IMG-01..12`)

| Port ID | Subsystem Boundary | Owner WP | Contract Surface (`src/` Path) | Downstream Consumers |
| :--- | :--- | :--- | :--- | :--- |
| `PORT-IMG-01` | Core `int64` Handles (`0i64 = NO_*`) & `ImgSession` Arena Quotas | `WP-01` | `src/contracts/handles.npk`, `src/session/img_session.npk` | All `npkimg` tracks, `npkgui` |
| `PORT-IMG-02` | `PixelFormat`, `ColorSpace`, `CicpTag`, `ImageLimits`, `TickBudget`, `ImgStatus`, `ByteCursor` | `WP-02` | `src/contracts/pixel_types.npk`, `src/contracts/errors.npk`, `src/session/byte_cursor.npk` | All `npkimg` tracks, `npkgui`, `npktext-shape` |
| `PORT-IMG-03` | Compression boundary (`inflate_step`, `deflate_step`, `crc32_update`, `lzw_all`; section 4.2). Consumes `npkcompress` `PORT-CMP-03`, `-06`, `-07`, `-11` | `WP-03` | `src/contracts/compress_port.npk` | PNG/APNG (`WP-13..14`), PNG entries of `ICO`/`CUR` (`WP-11`), GIF (`WP-15`) |
| `PORT-IMG-04` | Zero-Float `sRGB <-> Q16.16 Linear` LUTs, Premul/Unpremul, `RGBA<->BGRA` SIMD, `cICP`/YCbCr | `WP-06` | `src/color/{srgb_lut,premul_swizzle,cicp_ycbcr}.npk` | All codecs, Resampler, `npkgui` |
| `PORT-IMG-05` | Baseline Uncompressed/Fast Codecs (`Netpbm` 8/16-bit, `TGA`, `QOI` v1.0 Dec/Enc) | `WP-09` | `src/codecs/{netpbm_tga,qoi}.npk` | Differential oracle, `npkgui` fast asset cache |
| `PORT-IMG-06` | Windows/Desktop Icons & Cursors (`BMP` CORE..V5, `ICO`, `CUR` + hotspot `(x_hot, y_hot)`) | `WP-11` | `src/codecs/bmp_ico_cur.npk` | `npkgui` window icons & mouse cursors |
| `PORT-IMG-07` | **W3C PNG Third Edition** (`IHDR`..`cICP`/`eXIf` + Adam7 + SIMD Unfilter + APNG + PNG Encoder) | `WP-14` | `src/codecs/{png_filters,png_apng}.npk` | `npkgui`, `npktext-shape` (`CBDT`/`CBLC`, `sbix`) |
| `PORT-IMG-08` | `GIF87a`/`89a` Streaming 12-Bit LZW & Multi-Frame Disposal Compositor | `WP-16` | `src/codecs/gif.npk` | `npkgui` animated media |
| `PORT-IMG-09` | `JPEG` (`ITU-T T.81` Baseline `SOF0` + Progressive `SOF2` + Integer Loeffler IDCT + Cycle-Safe Exif). The one-frame decode entry point accepts a baseline frame that carries no `DHT` segment, using the Annex K tables, and writes its pixels into a buffer the caller supplies | `WP-19` | `src/codecs/{jpeg_huff_idct,jpeg_exif}.npk` | `npkgui`, `npktext-shape` (`sbix` JPEG strikes), `npkvideo` (Motion-JPEG frames, `WP-VID-15`) |
| `PORT-IMG-10` | **RFC 9649 `WebP`** (`RIFF`/`VP8X`/`ALPH`/`ANIM` + `VP8L` Lossless + `VP8` Lossy Intra-Frame) | `WP-22` | `src/codecs/{webp_vp8l,webp_vp8,webp_vp8_riff}.npk` | `npkgui` modern web/UI assets |
| `PORT-IMG-11` | Linear-Light Fixed-Point Resampler (`Box`/`Bilinear`/`Mitchell`/`Lanczos3`), Exif Orient, Porter-Duff Blit | `WP-24` | `src/ops/{resample,transform_blit}.npk` | `npkgui` HiDPI scaling (`1.25x`/`1.5x`/`2.0x`) |
| `PORT-IMG-12` | Deterministic Shelf + Guillotine Texture Atlas Packer (`AtlasPacker`, frozen at `WP-25`) & Unified Public Facade (section 3.3: `probe_image`, `decode_auto`, `decode_font_bitmap_strike`, `import_raw`, `anim_*`, `encode_*`) | `WP-26` | `src/ops/atlas_packer.npk`, `src/api/npkimg_api.npk`, `src/codecs/probe.npk` | `npkgui`, `npkrender-scene` (glyph cache, `AssetLedger`), `npkrender-fb`, `npkterm` (Kitty graphics), `npkdocview`, `npktest-ui`, `npksvg` and `npktext-shape` (through their hook contracts; neither imports `npkimg`) |

### 3.3 Frozen Signatures a Consumer Codes Against

Consumers import `src/api/npkimg_api.npk` by relative path from a sibling checkout (`use "../../../npkimg/src/api/npkimg_api.npk".*;`): the manifest's `[dependencies]` table resolves nothing yet (BUILD_REFERENCE §3, DEF-100). No function here traps on untrusted bytes: a failure is an `ImgStatus` in the returned struct.

```nitpick
#[derive(Copy)]
pub struct:ImgHeaderInfo = {          // PORT-IMG-02; filled by probe_image without allocating
    ImgStatus:status;                 // Ok, ErrUnknownFormat, ErrTruncatedHeader, ErrInvalidDimensions
    ImgFormat:format;
    int32:width;                      // as stored, before any orientation is applied
    int32:height;
    uint8:bit_depth;                  // per channel, as stored
    uint8:channels;                   // 1, 2, 3 or 4, as stored
    bool:has_alpha;
    bool:is_animated;                 // APNG acTL, GIF with more than one image, WebP ANIM
};

#[derive(Copy)]
pub struct:DecodeOptions = {
    PixelFormat:out_format;           // default Bgra8Premul
    bool:apply_orientation;           // default true: the result is upright and its exif_orientation is 1
    int32:reduce_log2;                // 0..3: deliver the image at 1/1, 1/2, 1/4 or 1/8 size (section 4.5)
    int32:icon_target_px;             // ICO/CUR only: which directory entry to pick; 0 = largest
};

#[derive(Copy)]
pub struct:DecodeResult = { ImgStatus:status; ImageId:image; uint32:warnings; };   // warnings: bit set of the WARN_ constants (ancillary chunk dropped, colour not converted, ...)

pub func:probe_image     = ImgHeaderInfo(fixed uint8[]:bytes) never fails;
pub func:decode_auto     = DecodeResult(ImgSession->:s, fixed uint8[]:bytes, ImageLimits:lim, DecodeOptions:opt) never fails;      // first frame of an animation
pub func:decode_as       = DecodeResult(ImgSession->:s, ImgFormat:fmt, fixed uint8[]:bytes, ImageLimits:lim, DecodeOptions:opt) never fails; // no sniffing; required for TGA
pub func:decode_into     = DecodeResult(ImgSession->:s, ImageId:into, ImgFormat:fmt, fixed uint8[]:bytes, ImageLimits:lim, DecodeOptions:opt) never fails; // into the memory of an image of the same size and format: Motion JPEG
pub func:probe_as        = ImgHeaderInfo(ImgFormat:fmt, fixed uint8[]:bytes) never fails;
pub func:import_raw      = DecodeResult(ImgSession->:s, PixelFormat:src_format, int32:w, int32:h, int32:stride_bytes, fixed uint8[]:px, ImageLimits:lim, PixelFormat:out_format) never fails;
pub func:decode_font_bitmap_strike = DecodeResult(ImgSession->:s, StrikeKind:kind, fixed uint8[]:payload, ImageLimits:lim) never fails;
pub func:image_surface   = ImageSurface(ImgSession->:s, ImageId:id) never fails;        // a copy of the descriptor
pub func:image_pixels    = uint8[](ImgSession->:s, ImageId:id) never fails;             // a view rooted at `s`; empty for a stale id
pub func:image_release   = NIL(ImgSession->:s, ImageId:id) never fails;                 // returns its bytes to the session quota

pub func:anim_open       = AnimInfo(ImgSession->:s, fixed uint8[]:bytes, ImageLimits:lim, PixelFormat:out_format) never fails;
pub func:anim_next_frame = AnimFrame(ImgSession->:s, AnimId:a, fixed uint8[]:bytes) never fails;   // the same bytes that were given to anim_open
pub func:anim_rewind     = NIL(ImgSession->:s, AnimId:a) never fails;
pub func:anim_close      = NIL(ImgSession->:s, AnimId:a) never fails;

pub func:encode_png_bound = int64(int32:w, int32:h, PixelFormat:fmt) never fails;
pub func:encode_png      = EncodeResult(ImgSession->:s, ImageId:id, int32:deflate_level, uint8[]:dst) never fails;  // status + bytes_written
pub func:encode_qoi_bound = int64(int32:w, int32:h, PixelFormat:fmt) never fails;
pub func:encode_qoi      = EncodeResult(ImgSession->:s, ImageId:id, uint8[]:dst) never fails;

// PORT-IMG-11
pub func:resample        = DecodeResult(ImgSession->:s, ImageId:src, int32:w, int32:h, ResampleFilter:f, ImageLimits:lim, PixelFormat:out_format) never fails;
pub func:mip_levels      = int64(int32:w, int32:h) never fails;                         // down to a single pixel
pub func:mip_level       = DecodeResult(ImgSession->:s, ImageId:src, int64:level, ImageLimits:lim, PixelFormat:out_format) never fails;   // areas of the image itself, not of the level before
pub func:image_crop      = DecodeResult(ImgSession->:s, ImageId:src, Area:a, ImageLimits:lim) never fails;
pub func:image_turn      = DecodeResult(ImgSession->:s, ImageId:src, int64:turn, ImageLimits:lim) never fails;    // undoes an Exif orientation

// PORT-IMG-11, src/ops/transform_blit.npk: between buffers of the caller. A Raster says how an image lies in one: w, h, stride, format.
// What lies outside of either image is not drawn; false means that formats or lengths don't fit, and that nothing was drawn.
pub func:raster_of       = Raster(ImageSurface:info) never fails;
pub func:blit            = bool(uint8[]:dst, Raster:d, int64:x, int64:y, fixed uint8[]:src, Raster:s, Area:from, BlitMode:mode) never fails;        // Copy or Over
pub func:blit_with_border = bool(uint8[]:dst, Raster:d, int64:x, int64:y, fixed uint8[]:src, Raster:s, int64:border, BorderFill:fill) never fails; // Clear or Extrude
pub func:blit_nine       = bool(uint8[]:dst, Raster:d, Area:to, fixed uint8[]:src, Raster:s, Area:from, Insets:e, BlitMode:mode) never fails;
pub func:blit_turned     = bool(uint8[]:dst, Raster:d, fixed uint8[]:src, Raster:s, int64:turn) never fails;

// PORT-IMG-12, src/ops/atlas_packer.npk: geometry only; the caller owns the page pixels.
// The packer is a value that the caller owns; it needs no session.
pub func:atlas_new       = AtlasPacker(int32:page_w, int32:page_h, AtlasMode:mode, int32:border_px) never fails;
pub func:atlas_insert    = AtlasSlot(AtlasPacker->:a, int32:w, int32:h) never fails;      // slot.ok == false: no room; the caller evicts or opens another page
pub func:atlas_release   = NIL(AtlasPacker->:a, AtlasSlot:slot) never fails;              // Shelf mode: the place is free again. A slot that was released before is ignored
pub func:atlas_reset     = NIL(AtlasPacker->:a) never fails;
```

- `StrikeKind` is `Png`, `Jpeg` or `Tiff` (the `sbix` graphic types and `CBDT` formats 17 to 19). The payload is the image bytes only. Finding them in the font (`CBLC` index subtables, the `sbix` strike and glyph headers, `dupe` references) is `npktext-shape`'s work; `npkimg` does not parse fonts. `Tiff` returns `ErrUnsupportedFormat` in the first release.
- `AnimInfo` holds `status`, the `AnimId`, the canvas size, `frame_count`, `loop_count` (`0` = forever) and the canvas `ImageId`. `AnimFrame` holds `status`, `delay_ms` and `is_last`. `anim_next_frame` composes the next frame onto an internal straight-alpha canvas, re-converts the rectangles that changed into the output surface (`out_format`), and returns; the session never holds more than those two surfaces, at most one saved copy of the canvas (for a dispose-to-previous frame) and one frame's scratch, whatever the frame count. Looping is the caller's: after `is_last`, call `anim_rewind`.
- A view returned by `image_pixels` and stored in a local freezes the session until that local's block ends (section 2, Memory Lifetimes): upload or copy the pixels inside the block, then make the next call that takes the session. A consumer cannot keep a pixel view across `decode_auto`, `anim_next_frame` or `atlas_insert`.
- `decode_auto` applies, in this order: the pre-allocation limit check on the probed header, the codec, the colour policy (section 4.3 item 4), `reduce_log2`, orientation, and conversion to `out_format`. Encoders accept `Rgba8Srgb`, `Rgb8Srgb`, `R8Unorm`, `Rgba16Unorm`, `Bgra8Srgb` and the two premultiplied formats (unpremultiplied first, section 4.3 item 2). Encoders exist for PNG, QOI, Netpbm and TGA only.

---

## 4. Deep Technical Specifications & CVE-Eliminating Algorithms

### 4.1 Exact Core Data Structures (`PORT-IMG-01` & `PORT-IMG-02`)

```nitpick
#[derive(Copy)]
pub enum:PixelFormat = {
    R8Unorm;         // 1 B/px: linear alpha/glyph coverage mask (NEVER gamma-encoded!)
    Rg8Unorm;        // 2 B/px: grayscale + linear alpha
    Rgb8Srgb;        // 3 B/px: packed 24-bit sRGB (codec-internal / export)
    Rgba8Srgb;       // 4 B/px: straight (unpremultiplied) sRGB + linear alpha
    Bgra8Srgb;       // 4 B/px: straight BGRA for X11/Wayland/Win32/Metal zero-copy upload
    Rgba8Premul;     // 4 B/px: sRGB-encoded RGB times alpha on the encoded bytes (`premul_u8`)
    Bgra8Premul;     // 4 B/px: same rule, BGRA order: primary `npkgui` CPU/GPU compositing target!
    Rgba16Unorm;     // 8 B/px: 16-bit PNG / PGM / HDR intermediate
    RgbaQ16Linear;   // 16 B/px: 4 x int32 Q16.16 [0..65536], linear light, RGB premultiplied by alpha: the working format of the resampler. The only format that holds linear-premultiplied values.
};

#[derive(Copy)]
pub struct:CicpTag = {
    uint8:color_primaries;          // ITU-T H.273: 1=BT.709/sRGB, 9=BT.2020, 12=Display-P3
    uint8:transfer_characteristics; // 1=BT.709, 13=sRGB, 16=PQ (SMPTE ST 2084), 18=HLG (ARIB STD-B67)
    uint8:matrix_coefficients;      // 0=RGB identity (mandatory 0 in PNG 3rd Ed!), 1=BT.709, 5/6=BT.601
    uint8:video_full_range_flag;    // 0=narrow [16..235], 1=full [0..255]
};

#[derive(Copy)]
pub struct:ImageSurface = {
    ImageId:id;
    int32:width;
    int32:height;
    int32:stride_bytes;     // Validated `>= width * bytes_per_pixel`, rounded up to a multiple of 16
    PixelFormat:format;
    CicpTag:cicp;
    uint8:exif_orientation; // 1..8 (1 = top-left canonical)
    int16:hotspot_x;        // Populated for CUR cursors (0 otherwise); always inside the image (section 4.4 B)
    int16:hotspot_y;
    uint8:color_flags;      // bit 0: the source declared a colour space that was not converted (section 4.3 item 4); bit 1: an ICC profile is attached
    int64:byte_len;         // stride_bytes * height: the length of the surface's own buffer in the session; the pixels are reached with `image_pixels` (section 3.3)
};
```

- **Overflow-Proof Allocation Firewall (`check_dims`)**: before *any* buffer is made, `w` and `h` are checked in `int64` against the caller's limits and against `MAX_SIDE = 2^26`, so that a stride of up to `16` bytes a pixel fits the `int32` of `ImageSurface` and `stride * h` **provably cannot overflow signed `int64`**. The memory itself is asked for with `charge`, which knows the quota.
- **Default `ImageLimits` Profile (`DEFAULT_GUI_IMAGE_LIMITS`)**:
  - `max_width = 16384i64`, `max_height = 16384i64`, `max_pixels = 67108864i64` (64 MP), `max_alloc_bytes = 268435456i64` (256 MiB total session ceiling), `max_anim_frames = 65536i64` (memory does not grow with the number of frames), `max_ticks = 1000000000i64` (about one per byte read and per pixel written).
  - Thumbnail/Icon fast-reject profile (`ICON_IMAGE_LIMITS` for `CBDT`/`sbix`/`ICO`): `max_width = 1024i64`, `max_height = 1024i64`, `max_pixels = 1048576i64`, `max_alloc_bytes = 16777216i64` (16 MiB).
  - `max_alloc_bytes` bounds everything the session holds at once, so the largest image the default profile decodes is smaller than `max_pixels` suggests: a 4-byte surface of `64 MP` is the whole `256 MiB` and leaves nothing for scratch. Callers that open large photographs pass `reduce_log2` (section 4.5) or raise the limit. Limits are the caller's on every call (`npkterm` passes `8192 x 8192` and `64 MiB` for Kitty graphics); the library has no global default that a caller cannot lower.
- **Rows, not images**: a codec has two functions. `X_head` reads the header without allocating (`probe_image` and the facade use it), and `X_decode` hands straight RGBA rows of `8` or `16` bits to a `RowSink`. The sink converts colours (section 4.3 item 4), averages blocks for `reduce_log2`, undoes the orientation and writes `out_format`, so no codec knows of these and no path needs a second full-size surface for them. `sink_cost` is charged before `sink_open` allocates.
- **Order of checks, the same in every codec**: parse the header from the input bytes without allocating; run `check_image_dims` on the stored size, on the size after orientation, and on every animation frame rectangle; compute the scratch the codec needs (Adam7 rows, coefficient blocks, prefix tables, the saved canvas) and charge it to the quota; only then allocate. A file that fails a check costs no allocation. `probe_image` is the first step alone, which is what lets a consumer refuse a `4 GiB` PNG from its `IHDR`.

### 4.2 `npkcompress` Boundary Contract (`PORT-IMG-03`)

`npkcompress` was finished before `npkimg` was started, so the stand-in inflater, deflater and LZW decoder of the first plan were never written: `src/contracts/compress_port.npk` is the adapter from the beginning, and the only file that imports `npkcompress` (by relative path from the sibling checkout; the compiler does not resolve the manifest's `[dependencies]` table yet, BUILD_REFERENCE §3, DEF-100).

```nitpick
#[derive(Copy)]
pub struct:ZStep = { ImgStatus:status; int64:bytes_read; int64:bytes_written; bool:done; };

pub func:inflate_open = Inflater(int64:most_out) never fails;      // the whole stream may produce at most this many bytes
pub func:inflate_step = ZStep(Inflater->:f, fixed uint8[]:src, uint8[]:dst, bool:is_last) never fails;
pub func:deflate_open = Deflater(int32:level) never fails;
pub func:deflate_step = ZStep(Deflater->:f, fixed uint8[]:src, uint8[]:dst, bool:is_last) never fails;
pub func:crc32_update = uint32(uint32:crc, fixed uint8[]:data) never fails;     // start with CRC32_INIT
pub func:lzw_all      = ZStep(fixed uint8[]:src, uint8[]:dst) never fails;      // the data of one GIF image
```

- An `Inflater` or `Deflater` is a value that the codec holds in a local for the length of one call. The codec charges `INFLATER_BYTES` or `DEFLATER_BYTES` first.
- **Anti-bomb contract**: `inflate_step` writes only into the caller's `dst`. For `IDAT`/`fdAT` the cap given at open is the exact filtered size computed from `IHDR` (or `fcTL`); for ancillary chunks it is `4 MiB` (`iCCP`). A stream that would produce one byte more than the cap, or that ends (`done`) short of what `IHDR` declares, fails with `ImgStatus.ErrCompressedSizeMismatch`. Data left in the `IDAT` chunks after the `zlib` stream has ended is a warning, not an error. A `zlib` header that asks for a preset dictionary is an error (PNG forbids it). The expansion-ratio guard of `npkcompress` is off for image data: a flat image legitimately compresses beyond `1000:1`, and the exact size is the bound.

### 4.3 Zero-Float Color Management & Premultiplication (`PORT-IMG-04`)

1. **Exact `sRGB8 <-> Q16.16 Linear` tables (`src/color/srgb_lut.npk`, generated by `tools/gen_srgb_lut.py`)**:
   - `SRGB8_TO_LINEAR_Q16: fixed uint32[256]`: IEC 61966-2-1 (`c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055)^2.4`), scaled to `[0, 65536]`, rounded to nearest (ties to even); `0 -> 0`, `255 -> 65536`. Lookup is one checked array read.
   - `linear_q16_to_srgb8(uint32:lin_q16) -> uint8` has one definition, so that every implementation and every backend produce the same byte: the result is the number of entries of `LINEAR_TO_SRGB8_THRESHOLDS: fixed uint32[255]` that are `<= lin_q16`, where `THRESHOLDS[i]` is the linear value of the encoded midpoint `(i + 0.5) / 255`, scaled and rounded up. Inputs above `65536` clamp. It is implemented as a first guess from a `4097`-entry table indexed by `lin_q16 >> 4` followed by at most one step against the thresholds (every sRGB step is wider than `16` linear units, so one step is enough); a binary search over the thresholds is the reference it is tested against for all `65537` inputs. **Round trip**: `linear_q16_to_srgb8(SRGB8_TO_LINEAR_Q16[v]) == v` for all `v in 0..255`.
   - The generator uses exact arithmetic (rationals for the linear segment, `decimal` at 60 digits for the power), never binary floating point, so the committed tables do not depend on the machine that ran it. The gate recomputes them and compares.
2. **Alpha and premultiplication: one meaning per format**:
   - Alpha is always linear coverage. In `Q16`: `a_q16 = ((a => uint32) * 65793u32 + 128u32) >> 8u32` (`0 -> 0`, `255 -> 65536`).
   - `Rgba8Premul` and `Bgra8Premul` mean exactly this, here and in every other repository of the stack: each colour byte is the sRGB-encoded value multiplied by alpha on the encoded byte, `premul_u8(c, a) = ((c*a + 128) + ((c*a + 128) >> 8)) >> 8`, which is `round(c * a / 255)`. No 8-bit surface ever stores `encode(linear * alpha)`; an earlier draft offered that as a second 8-bit mode (`AlphaMode.LinearPremulSrgb8`) and it is removed, because two 8-bit premultiplied conventions under one `PixelFormat` cannot be told apart by a consumer.
   - `unpremul_u8(c, a) = (a == 0) ? 0 : min(255, (c * 255 + a / 2) / a)`. For every `a` and every `c <= a`, `premul_u8(unpremul_u8(c, a), a) == c`, so a valid premultiplied surface survives encode to PNG (which stores straight alpha) and decode back unchanged. A byte with `c > a` is not a valid premultiplied value; `unpremul_u8` clamps it and the round trip is not promised for it.
   - Linear-light premultiplied values exist only in `RgbaQ16Linear`: `r_lin_premul = (SRGB8_TO_LINEAR_Q16[r_srgb] * a_q16 + 32768) >> 16`. Going from an 8-bit premultiplied surface to `RgbaQ16Linear` is therefore three steps (`unpremul_u8`, table lookup, multiply by `a_q16`), and the way back is the three inverse steps (divide by `a_q16`, `linear_q16_to_srgb8`, `premul_u8`). The resampler (section 4.5) does exactly this.
3. **16-bit to 8-bit**: the default is the exact rounding `(v * 255 + 32895) >> 16` (libpng's `png_set_scale_16`), with no dither, so that decoded 16-bit files compare equal to the reference decoders and flat colours stay flat. An ordered `4x4` Bayer dither (a function of pixel position only, so deterministic) is available as `DitherMode.Bayer4` for callers that convert gradients; it is never applied by default, neither here nor in the resampler.
4. **Colour policy: one rule, applied in one place** (the facade, after the codec and before any resampling; codecs only record what the file declares):
   - Every surface the library returns holds sRGB code values (sRGB primaries, sRGB transfer, full range), tagged `CicpTag{1, 13, 0, 1}`.
   - The source colour space is what the container declares, by precedence. PNG: `cICP`, then `iCCP`, then `sRGB`, then `gAMA` with `cHRM`. JPEG: an `APP2` ICC profile, else sRGB. WebP: the `ICCP` chunk of `VP8X`, else sRGB. BMP V4/V5 colour-space fields are ignored. GIF, QOI, Netpbm, TGA, ICO and CUR are sRGB.
   - Converted exactly, in linear light with a `Q16` `3x3` matrix and clamping: a `cICP` whose primaries are BT.709 (`1`), BT.2020 (`9`) or Display P3 (`12`) and whose transfer is sRGB (`13`), BT.709/BT.601/BT.2020 SDR (`1`, `6`, `14`, `15`, all treated as the sRGB curve, as browsers do) or linear (`8`).
   - Not converted in the first release: ICC profiles, `gAMA`/`cHRM`, and the HDR transfers PQ (`16`) and HLG (`18`). The pixels are returned as stored, `color_flags` bit 0 is set, the `WARN_COLOR_NOT_CONVERTED` warning is returned, and the declaration is kept on the surface (`cicp`, and the profile bytes, which `image_icc` returns, capped at `4 MiB`) so that a later release or the caller can act on it. This is what a decoder without colour management does (libpng and Pillow by default), so the differential gates compare like with like.
   - JPEG `YCbCr` is always BT.601 full range (JFIF); lossy WebP is BT.601 limited range (section 4.4 F). These are part of the codec, not of the colour policy.
   - Consequence for consumers: `npkrender-scene`'s `AssetLedger` and both backends can treat every `Bgra8Premul` surface from this library as sRGB without looking at a tag.

### 4.4 Format-by-Format Granular Codec Specifications & CVE Hardening

#### A. Netpbm (`PBM`/`PGM`/`PPM`/`PAM`), `TGA` & `QOI` v1.0 (`PORT-IMG-05`, `WP-07..09`)
- **Netpbm (`P1..P7`)**: Skip `#` comments safely (bounded line/comment bytes charged to `TickBudget`). **CVE-2021-42716 Fix**: When `maxval > 255` (`256..65535`), allocate `Rgba16Unorm` (`2` bytes/channel big-endian, rejecting `sample > maxval`, scaled cleanly via `(sample * 65535 + (maxval >> 1)) / maxval`), never stuffing 16-bit samples into an 8-bit buffer!
- **TGA**: Support uncompressed and RLE true-color/grayscale/colormapped images (`image_type` `1, 2, 3, 9, 10, 11`), origin bits `(descriptor >> 4) & 3` (bottom-left vs top-left). **RLE Bomb Fix**: Every RLE packet (`1 + (hdr & 0x7F)` pixels) validates `pixels_written + run_len <= total_pixels` before writing (clamping/failing on scanline or frame overrun).
- **QOI v1.0 (Exact Spec v1.0, 2022-01-05)**:
  - Validate 14-byte header: `"qoif"`, `width > 0`, `height > 0`, `channels in {3, 4}`, `colorspace in {0, 1}`.
  - Running state: `prev = {0, 0, 0, 255}`, `index: Rgba8[64]` zero-initialized (`{0,0,0,0}`, note slot `(0*3 + 0*5 + 0*7 + 0*11) % 64 = 0` holds `{0,0,0,0}` initially while `prev` is `{0,0,0,255}`!).
  - Tag precedence: check full 8-bit `0xFE` (`QOI_OP_RGB`) and `0xFF` (`QOI_OP_RGBA`) **before** masking `b1 >> 6` (`00`=`INDEX`, `01`=`DIFF` bias `-2`, `10`=`LUMA` `dg` bias `-32` & `dr_dg`/`db_dg` bias `-8`, `11`=`RUN` length `(b1 & 0x3F) + 1` in `1..62`). All channel deltas use modular `uint8` wrapping (`(((prev.r => uint32) +% field_u32) -% bias_u32) =>! uint8`; plain `-` would trap whenever `prev + field < bias`).
  - Require exact pixel completion (`px_pos == total_pixels`) followed by the exact 8-byte end marker `0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x01`. Encoder enforces the QOI spec rule: never emit two consecutive `QOI_OP_INDEX` chunks to the same index (emit `QOI_OP_RUN` instead).

#### B. `BMP`, `ICO` & `CUR` (`PORT-IMG-06`, `WP-10..11`)
- **BMP**: Parse 14-byte `BITMAPFILEHEADER` (`"BM"`) + DIB headers: `12`-byte `CORE`, `40`-byte `INFOHEADER`, `52`/`56`-byte `V2`/`V3`, `108`-byte `V4`, `124`-byte `V5`.
  - **Negative-Height Overflow Fix**: `height_i32` in `INFOHEADER..V5` can be negative (top-down DIB). Check `height_i32 == -2147483648i32` (`INT32_MIN`) explicitly and reject (`ErrInvalidDimensions`) before negating!
  - **Row Stride**: `row_stride = ((width * bpp + 31) >> 5) << 2` (exact 4-byte alignment).
  - **`BI_BITFIELDS` (`compression == 3` or `6`)**: Restricted to `16`-bpp and `32`-bpp. Compute each mask's `(tzcnt, bit_width)` safely; scale a field to `0..255` by `(v * 255 + max / 2) / max`, the nearest level (bit replication, the first plan, is off by one for some); if alpha mask is `0x00000000` in 32-bpp `INFOHEADER`, set `alpha = 255`.
  - **`BI_RLE8` / `BI_RLE4`**: Strictly bound `(x, y)` cursor against `(width, height)` on every encoded run, absolute run (with 16-bit word pad!), end-of-line (`00 00`), end-of-bitmap (`00 01`), and delta escape (`00 02 dx dy`), charging `1` tick per output pixel so crafted delta jumps cannot exceed `width * height`.
- **`ICO` (`type == 1`) & `CUR` (`type == 2`)**:
  - Parse 6-byte `ICONDIR` + `count` 16-byte `ICONDIRENTRY` records (`width == 0 -> 256`, `height == 0 -> 256`; for `CUR`, `planes` and `bit_count` fields hold **`x_hot: uint16` and `y_hot: uint16`**!).
  - Reject `count == 0` and `count > 256`. Only the entry that is picked is decoded, so overlapping payloads cost nothing, and an entry that is damaged or lies outside the file is passed over as long as another can be used. The size and depth of an entry come from its own header; the directory has one byte for a size and may be wrong.
  - Auto-dispatch each entry payload: if payload starts with `\x89PNG\r\n\x1a\n`, delegate directly to `PORT-IMG-07` (`png_apng.npk`); otherwise decode headerless DIB (noting DIB `height` in `ICO`/`CUR` is `2 * actual_height` covering XOR color bitmap + 1-bpp AND transparency mask). `select_best_icon(entries, target_px)` picks the smallest entry whose width is at least `target_px` (the largest entry when none is, or when `target_px` is `0`) and, among entries of equal size, the one with the most bits per pixel; the facade reaches it through `DecodeOptions.icon_target_px`.
  - Transparency of a DIB entry: for `32`-bpp, if any pixel has a non-zero alpha byte the alpha channel is used and the AND mask is ignored; if every alpha byte is zero (a common writer habit) the AND mask decides (`1` = transparent). For `1`/`4`/`8`/`24`-bpp the AND mask always decides. A missing or short AND mask means fully opaque, not an error.
  - `CUR` hotspot: `(x_hot, y_hot)` are read as `uint16` and must satisfy `x_hot < width` and `y_hot < height`; otherwise the hotspot is set to `(0, 0)` and `WARN_HOTSPOT_CLAMPED` is returned. A PNG-in-`CUR` entry takes its hotspot from the directory entry, as the PNG carries none.

#### C. W3C PNG Third Edition (`2025-06-24`) & APNG (`PORT-IMG-07`, `WP-12..14`)
- **Specification Baseline**: Conform to **W3C PNG Third Edition** (W3C Recommendation, 24 June 2025), which natively integrates **APNG** (`acTL`, `fcTL`, `fdAT`), **HDR CICP** (`cICP`, `mDCV`, `cLLI`), and **`eXIf`**.
- **Chunk Framing & Checksums**: Validate 8-byte signature `89 50 4E 47 0D 0A 1A 0A`. Every chunk `{ len: uint32, tag: uint32, data: uint8[len], crc: uint32 }` validates `len <= 2147483647u32` and `pos + 12 + len <= buf.len` in `int64`, checking IEEE CRC-32 over `tag || data`. Per PNG 3rd Ed, unknown or malformed *ancillary* chunks (`(tag_byte0 & 0x20) != 0`) log a non-fatal warning flag without aborting decode, whereas malformed *critical* chunks abort immediately. Order is checked: `IHDR` first and once, `PLTE` before the first `IDAT` and at most once, `IDAT` chunks consecutive, `IEND` last; a zero-length `IDAT` is legal.
- **Valid `(color_type, bit_depth)` Matrix**:
  - `0` (Grayscale): `1, 2, 4, 8, 16`
  - `2` (Truecolor RGB): `8, 16`
  - `3` (Indexed-color): `1, 2, 4, 8` (requires `PLTE` with `1 <= entries <= min(256, 1 << bit_depth)` and `len % 3 == 0` — **eliminates CVE-2015-8126**!)
  - `4` (Grayscale + Alpha): `8, 16`
  - `6` (Truecolor + Alpha): `8, 16`
  - Reject all other pairs (`ErrInvalidPngColorBitDepth`).
- **CVE-2025-65018 Fix (16-bit Adam7 Interlaced Row Sizing)**:
  - Size Adam7 pass row scratch buffers (`pass_w = (width + ADAM7_DX[p] - 1 - ADAM7_X0[p]) / ADAM7_DX[p]`) strictly from **`IHDR` raw `bit_depth` and `channels`** (`raw_bpp_bits = channels * bit_depth`), **never** from the caller's requested 8-bit target `PixelFormat`! Unfilter all 7 Adam7 passes at native `IHDR` bit depth first, scatter into the native-depth image surface, and only down-convert `16 -> 8` after Adam7 assembly completes.
- **Exact Paeth Unfiltering & `simd<uint8, 16>` Acceleration (`src/codecs/png_filters.npk`)**:
  - Filter types: `0`=`None`, `1`=`Sub`, `2`=`Up`, `3`=`Average` (`(a + b) >> 1`), `4`=`Paeth`. Any filter byte `> 4` returns `ErrInvalidPngFilter`.
  - For `Up` (`filter == 2`), add 16 bytes per step with `simd<uint8, 16>` and `+%`, loading and storing through the `mcpy` form of section 2. `Sub`, `Average` and `Paeth` depend on the previous pixel of the same row, so they cannot be vectorised across pixels: process one pixel per step, with the `bpp` channels of that pixel as independent scalar (or `simd<int16, 4>`) lanes, using the exact tie-breaking Paeth predictor verified in our Phase-0 seed (`pa <= pb && pa <= pc -> a`, else `pb <= pc -> b`, else `c`). The scalar loop is the reference; a vector path must give identical bytes on the whole corpus.
- **Inflate in strips, not rows**: the decoder never asks the inflater for one row at a time. A row of a `32`-pixel icon is `129` bytes, shorter than the `258` bytes of output room an inflater's fast loop needs, so row-sized calls would run every small image on the slow path. When the whole filtered image is at most `1 MiB` it is inflated in one call into one scratch buffer and unfiltered in place; larger images are inflated in strips of as many whole rows as fit in `256 KiB` (at least one), with the last row of the previous strip kept for the `Up`, `Average` and `Paeth` filters. Scratch is charged to the quota before it is allocated. Rows are converted to the output format and written to the surface as each strip completes, which is also what bounds memory for `reduce_log2` (section 4.5). An interlaced image needs the whole native-depth image before the passes are combined, as above.
- **PNG encoder**: writes colour types `0`, `2`, `4` and `6` at `8` bits and `0`, `2`, `6` at `16` bits (chosen from the surface's format; an opaque `Rgba8` surface is written as type `2`), non-interlaced, with one filter chosen per row by minimum sum of absolute differences and the deflate level the caller gives (`1` for golden frames and replays, `6` for assets). Premultiplied input is unpremultiplied first (section 4.3 item 2). It writes `IHDR`, `sRGB`, `IDAT` chunks of at most `64 KiB` and `IEND`, and nothing that varies between runs (no `tIME`, no text), so equal pixels give equal files.
- **Color & Metadata Chunks**:
  - `cICP` (4 bytes): record the `CicpTag` (validating `matrix_coefficients == 0` per PNG 3rd Ed). Precedence per PNG 3rd Ed: `cICP` > `iCCP` > `sRGB` > `gAMA`+`cHRM` > default sRGB. A `gAMA` within `0.45..0.46` and a `cHRM` within `0.001` of BT.709 say sRGB and are not a declaration of anything else. The codec records which of these the file carries; what is done with them is the colour policy of section 4.3 item 4, applied by the facade.
  - `tRNS`: For color type `3`, populate alpha values `0..tRNS.len-1` in `palette[256]` (rejecting `tRNS.len > plte_count`). For color types `0` and `2`, match the exact 16-bit transparent key *before* bit-depth scaling!
  - `eXIf`: Expose the payload as raw bytes under a hard `1 MiB` cap, so Track C does not wait for Track D; the facade (`WP-26`) reads the orientation from it with the cycle-guarded TIFF IFD parser (`PORT-IMG-09`).
- **APNG Multi-Frame State Machine**:
  - Validate `acTL` (`num_frames >= 1 && num_frames <= lim.max_anim_frames`).
  - Maintain `canvas` and (only when at least one `fcTL` uses `APNG_DISPOSE_OP_PREVIOUS = 2`) `prev_canvas`, charging both to `lim.max_alloc_bytes`.
  - Every `fcTL` validates `x_offset + sub_w <= ihdr_width`, `y_offset + sub_h <= ihdr_height`, `sub_w > 0`, `sub_h > 0`, `dispose_op in {0,1,2}`, `blend_op in {0,1}`, and monotonic `sequence_number` across `fcTL` and `fdAT` chunks (starting at `0`, no gaps; a gap or repeat is an error for the animation and the file then decodes as its static image).
  - Which image is frame 0: if an `fcTL` precedes the first `IDAT`, the `IDAT` image is the first frame; if not, the `IDAT` image is the static fallback and is not part of the animation. `decode_auto` returns the `IDAT` image in both cases. An `acTL` that appears after `IDAT` is ignored.
  - Timing: the delay is `delay_num / delay_den` seconds, with `delay_den == 0` read as `100`; `anim_next_frame` reports it in milliseconds, rounded, and reports a delay of `0` as `0` (the consumer chooses its own minimum; browsers use `100 ms` for delays of `10 ms` or less). `num_plays == 0` is forever.
  - Composition: the canvas starts fully transparent. Before a frame is drawn the previous frame's `dispose_op` is applied to that frame's rectangle (`NONE`: leave; `BACKGROUND`: clear to transparent; `PREVIOUS`: restore the saved copy). On the first frame `PREVIOUS` is treated as `BACKGROUND`. `blend_op` `SOURCE` replaces all four channels in the rectangle; `OVER` composites with straight alpha as the specification's formula gives, done on the 8-bit or 16-bit encoded samples. The canvas is converted to the caller's `out_format` when a frame is handed out, not stored premultiplied between frames, so `OVER` stays exact.

#### D. `GIF87a` / `GIF89a` (`PORT-IMG-08`, `WP-15..16`)
- **LZW Hardening**:
  - Validate `lzw_min_code_size in 1..11` (`2..8` is what the specification allows; `1` and `9..11` occur in files and decode with the same table; `0` and `> 11` are rejected). The format has no code size of `1`, and readers disagree on it: here, as in Pillow, such codes never get wider than `2` bits.
  - The table and the stack are `npkcompress`'s (`PORT-CMP-07`): fixed at `4096` entries, no recursion, no resizing.
  - **Deferred Clear Code Support**: When `next_code == 4096`, freeze dictionary insertions while keeping `code_size = 12` until the encoder emits `clear_code` (matching GIF89a encoders that defer `CLEAR` to maximize compression without overflowing slot `4096`).
  - **CVE-2026-5185 & CVE-2025-31344 Fixes**: every Image Descriptor is clipped to the logical screen before anything is written: pixels of a frame that fall outside `screen_w x screen_h` are decoded and dropped, as browsers do (many real files have such frames, so rejecting them is not an option). One exception sets the canvas size: when the logical screen is `0 x 0`, or the first frame at offset `(0, 0)` is larger than it, the canvas takes the first frame's size, after the limit check. Verify `color_idx < active_palette_len` on every output pixel (an index beyond a short palette is drawn as transparent black and warned, not an error). Support 4-pass GIF interlacing (`(start, step) = (0,8), (4,8), (2,4), (1,2)`). A frame whose LZW data ends early keeps the rows it has and leaves the rest untouched; a file with no trailer byte is accepted.
- **Animation rules (`anim_*`)**:
  - The canvas starts transparent. The Logical Screen background colour is ignored (browsers ignore it), so disposal method `2` (restore to background) clears the frame's rectangle to transparent.
  - Disposal `0` and `1` leave the frame in place, `2` clears its rectangle, `3` restores the saved copy of the canvas taken before the frame was drawn; values `4..7` are treated as `1`. A frame without a Graphic Control Extension has disposal `0`, no transparency and delay `0`.
  - A pixel whose index equals the GCE transparent index is not written (the canvas shows through).
  - Delay is the GCE value in hundredths of a second, reported in milliseconds as stored; a consumer that wants the browser convention raises delays of `10 ms` or less to `100 ms` itself.
  - Loop count comes from the `NETSCAPE2.0` (or `ANIMEXTS1.0`) application extension: absent means play once, `0` means forever. `AnimInfo.loop_count` is the stored value. A GIF does not state its number of frames, but opening it goes through all blocks once anyway (a saved canvas is needed only if a frame has disposal `3`), so `frame_count` is what was counted, and `max_anim_frames` is checked there.

#### E. `JPEG` (`ITU-T T.81` Baseline `SOF0` + Progressive `SOF2` + Exif, `PORT-IMG-09`, `WP-17..19`)
- **Markers & Framing**: Parse `SOI` (`FF D8`), `APP0` (`JFIF`), `APP1` (`Exif\0\0`), `APP14` (`Adobe` color transform `0`/`1`=YCbCr/`2`=YCCK), `DQT` (8-bit & 12/16-bit tables, validating `table_id <= 3` and **rejecting any zero quantizer entry `q[k] == 0`**), `DHT` (`class in {0,1}`, `id <= 3`, canonical Kraft-inequality prefix validation `sum 2^(16-L) <= 65536`), `DRI` (restart interval), `SOF0` (Baseline DCT), `SOF2` (Progressive DCT, `1..4` components, sampling factors `H_i, V_i in 1..4`, and `sum(H_i * V_i) <= 10` over the components of each interleaved scan, T.81 §B.2.3), `SOS`, `RST0..RST7`, `EOI` (`FF D9`). `SOF1` (extended sequential, Huffman) with `8`-bit precision is decoded on the baseline path, which already allows four tables per class; `12`-bit precision is `ErrUnsupportedJpegPrecision`. Explicitly return `ImgStatus.ErrUnsupportedJpegArithmeticOrLossless` on every other `SOFn` (`SOF3`, `SOF5..SOF7`, `SOF9..SOF11`, `SOF13..SOF15`).
- **Tables and entropy decoding**: a scan that refers to a Huffman table no `DHT` has defined uses the typical tables of T.81 Annex K.3 (Motion-JPEG frames, which `npkvideo` decodes through this port, omit `DHT`). Each table is decoded through a `9`-bit lookahead table that gives the symbol and code length in one read, with a canonical walk only for longer codes; the bit buffer is a `uint64` refilled several bytes at a time, with `FF 00` unstuffing and marker detection in the refill. A bit-at-a-time decoder is several times slower and is not acceptable for the photographs `npkdocview` shows. After a restart marker the DC predictors and the end-of-band run are reset; a missing or out-of-order `RSTn` resynchronises at the next marker and the affected MCUs keep their last values.
- **Component layouts**: `1` component is grayscale. `3` components are `YCbCr` unless an Adobe `APP14` segment has transform `0`, or the component ids are the ASCII letters `R`, `G`, `B`, in which case they are RGB. `4` components are `YCCK` when Adobe transform is `2` and CMYK otherwise; Adobe writers store CMYK inverted, so with an Adobe segment present the conversion is `R = C * K / 255`, `G = M * K / 255`, `B = Y * K / 255` on the stored values (rounded with `premul_u8`'s formula), and without one the values are inverted first. No profile is applied (section 4.3 item 4).
- **Progressive `SOF2` Bomb & OOB Hardening**:
  - A sequential file whose first scan has all components goes through a window of two rows of MCUs, so that its memory does not grow with its height. All other files collect their coefficients first, in one buffer of `128` bytes for each `8 x 8` block (charged to `lim.max_alloc_bytes`), and are transformed at the end.
  - Data that ends early or makes no sense changes nothing until the next restart marker: in a sequential scan the last DC value goes on, in a progressive one the coefficients stay as they are. The image comes with `WARN_MISSING_DATA`.
  - Cap total `SOS` scans to `max_jpeg_scans = 64` (defeating 10,000-scan progressive CPU DoS bombs!).
  - Validate every scan header: `0 <= Ss <= Se <= 63`; if `Ss == 0` (DC scan), require `Se == 0`; if `Ss > 0` (AC scan), require `num_scan_components == 1`; require `Ah <= 13 && Al <= 13` and `(Ah == 0 || Ah - Al == 1)`.
  - Inside AC spectral/refinement loops, check `k <= Se` (`<= 63`) before indexing `UNZIGZAG[k]` (eliminating `stb_image` progressive `ac_coeff` OOB writes).
- **Bit-Exact Integer Loeffler 8x8 IDCT (`src/codecs/jpeg_huff_idct.npk`)**:
  - Implement IJG / `libjpeg-turbo` `jidctint.c` 12-multiply, 32-add 2-pass integer Loeffler IDCT (`CONST_BITS = 13`, `PASS1_BITS = 2`, exact constants `FIX_0_298631336 = 2446`, `FIX_0_390180644 = 3196`, `FIX_0_541196100 = 4433`, `FIX_0_765366865 = 6270`, `FIX_0_899976223 = 7373`, `FIX_1_175875602 = 9633`, `FIX_1_501321110 = 12299`, `FIX_1_847759065 = 15137`, `FIX_1_961570560 = 16069`, `FIX_2_053119869 = 16819`, `FIX_2_562915447 = 20995`, `FIX_3_072711026 = 25172`) using wrapping-free `int64` intermediates. Produces **identical bit-for-bit pixels** at `-O0` and `-O2` on every CPU!
- **Chroma Upsampling & BT.601 Full-Range Integer Conversion**:
  - Separable triangle (`[3, 1] / 4`) chroma upsampling for `4:2:0` (`2x2`), `4:2:2` (`2x1`), and `4:4:0` (`1x2`), with the rounding of libjpeg-turbo's fancy upsampling so that the output equals `djpeg`'s. Horizontal (`2x1`): `out[2i] = (3 * s[i] + s[i-1] + 1) >> 2`, `out[2i+1] = (3 * s[i] + s[i+1] + 2) >> 2`, with the first and last samples copied at the edges. `2x2`: first `v[i] = 3 * near_row[i] + far_row[i]` (no rounding, the nearer row weighted `3`), then `out[2i] = (3 * v[i] + v[i-1] + 8) >> 4` and `out[2i+1] = (3 * v[i] + v[i+1] + 7) >> 4`, with `(4 * v[i] + 8) >> 4` and `(4 * v[i] + 7) >> 4` at the two edges. `1x2` is the horizontal rule applied vertically. Other sampling ratios (for example `4:1:1`, or a luma component that is itself subsampled) use sample replication.
  - Exact integer BT.601 full-range `YCbCr -> RGB`, in libjpeg's form (`Q16` fixed-point, `>>` is the arithmetic shift, which floors): `R = clamp8(Y + ((91881 * (Cr - 128) + 32768) >> 16))`, `G = clamp8(Y + ((-22554 * (Cb - 128) - 46802 * (Cr - 128) + 32768) >> 16))`, `B = clamp8(Y + ((116130 * (Cb - 128) + 32768) >> 16))`. The earlier form of the `G` line negated after rounding, which differs from libjpeg by one on exact ties.
  - The IDCT output is `clamp8(value + 128)`, a saturating clamp. libjpeg's range-limit table wraps for values far outside `[-512, 511]`, which only corrupt data produces; the gate compares on valid files and on a model with the same clamp.
- **Cycle-Safe Exif TIFF IFD Orientation Reader (`1..8`)**:
  - `src/codecs/exif.npk`, written with `WP-13` because PNG needs it too. Supports both `"II"` (`0x4949`, little-endian) and `"MM"` (`0x4D4D`, big-endian) TIFF headers (`magic == 42`). Only the first directory describes the image itself (the second one is its thumbnail), so no chain of directories is followed and none can be cyclic.
  - Orientation policy, the same for JPEG `APP1`, PNG `eXIf` and the WebP `EXIF` chunk: the codec records the tag (`1` when absent or outside `1..8`) and never rotates. The facade applies it when `DecodeOptions.apply_orientation` is set (the default) and then reports orientation `1`; orientations `5..8` swap width and height, and the limit check is run on the swapped size before the transform allocates. `probe_image` reports the stored size.

#### F. IETF RFC 9649 `WebP` (`VP8L` Lossless, `VP8` Lossy & `VP8X`/`ANIM`, `PORT-IMG-10`, `WP-20..22`)
- **Specification Baseline**: **IETF RFC 9649** (*WebP Image Format*, published November 2024).
- **CVE-2023-4863 Structural Elimination in `VP8L` Canonical Prefix Tables**:
  - RFC 9649 §3.7.2 restricts `VP8L` Huffman code lengths to `MAX_ALLOWED_CODE_LENGTH = 15`. `CVE-2023-4863` occurred because `libwebp` pre-allocated a fixed buffer (`FIXED_TABLE_SIZE = 630 * 3 + 410` for red/blue/alpha/distance, plus `654..2704` for green by color-cache size) for a group of 5 Huffman trees assuming worst-case valid Kraft trees, then failed to reject oversubscribed/incomplete code-length histograms or check the remaining room before `ReplicateValue()`.
  - In `npkimg`:
    1. **Strict Kraft Inequality Pre-Check**: For every non-trivial alphabet, compute `kraft_sum = sum_{sym: len[sym] > 0} (1 << (15 - len[sym]))`. Require **`kraft_sum == 32768`** (exact complete binary tree). The one exception is a single-leaf tree (RFC 9649 §3.7.2.1): exactly one non-zero length, coded by either the simple or the normal code-length code, is complete and consumes `0` bits per symbol. Any other incomplete (`< 32768`) or oversubscribed (`> 32768`) histogram is rejected *before* building lookup slots!
    2. **Room that is enough for every complete code**: the tables of a group lie in fixed room, `630` entries for red, blue and alpha, `410` for distances and `654..2704` for green by the bits of the colour cache. These are the largest numbers of entries that complete codes of up to `15` bits need with a root of `8` bits (zlib's program `enough` finds them), so a code that has passed the check fits. Each table is a slice of exactly its room, so an entry outside of it would trap. NIKOS proves that none is written there, for code lengths of any values.
- **`VP8L` Pipeline (RFC 9649 §3)**:
  - Signature `0x2F`, 14-bit `width - 1` & `height - 1` (`1..16384`), `alpha_is_used`, `version == 0` (reject `version != 0`).
  - Decode up to 4 optional transforms (predictor `0..13` modes, cross-color `3.5` signed fixed-point `(t * c) >> 5`, subtract-green, color-indexing `<= 256` palette with `1/2/4/8`-bit pixel bundling), optional `1..11`-bit color cache (`hash = (argb *% 506832829u32) >> (32 - bits)`, multiplier `0x1E35A7BD`; plain `*` would trap), meta-prefix image, and LZ77 stream including the **exact 120-entry 2D spatial distance lut** (`dist = max(1, xi + yi * width)`), then invert transforms in reverse order.
- **`VP8` Lossy Intra-Frame & `RIFF`/`VP8X` Container**:
  - Parse `RIFF`/`WEBP` with 1-byte even-padding alignment, `VP8X` canvas (`(w) * (h) <= 2^32 - 1`), `ALPH` plane (uncompressed or `VP8L` green-channel compressed + None/Horizontal/Vertical/Gradient unfiltering), and `ANIM`/`ANMF` multi-frame composition (`FrameX * 2`, `FrameY * 2`).
  - The planes of a lossy frame are kept as a whole while it is decoded, with a border for the prediction, and are charged to the budget: the loop filter works on samples that the prediction of the next row has already used. Rows then go to the row sink one by one.
  - Implement RFC 6386 intra-frame (`keyframe`) boolean arithmetic decoder (`bd_read`), 16x16 / 4x4 luma & 8x8 chroma intra prediction modes, Walsh-Hadamard (`WHT`) + exact 4x4 integer IDCT (`20091` / `35468` fixed-point), and normal/simple loop filter. A frame that is not a keyframe, and a frame size that disagrees with the `VP8X` canvas or its `ANMF` header, are errors.
  - **From `YUV 4:2:0` to RGB**: RFC 6386 fixes the decoded planes bit for bit but not the conversion, and `VP8` is BT.601 limited range (`Y` `16..235`), not the full range JPEG uses. To be comparable with `dwebp` the decoder uses libwebp's integer conversion. With `mh(v, c) = (v * c) >> 8`: `R = clip((mh(Y, 19077) + mh(V, 26149) - 14234) >> 6)`, `G = clip((mh(Y, 19077) - mh(U, 6419) - mh(V, 13320) + 8708) >> 6)`, `B = clip((mh(Y, 19077) + mh(U, 33050) - 17685) >> 6)`, each clipped to `0..255`; this is `1.164 * (Y - 16)` plus the BT.601 chroma terms, and gives `0` for `(16, 128, 128)` and `255` for `(235, 128, 128)`. Chroma is upsampled with libwebp's "fancy" filter: each output chroma sample is `(9 * a + 3 * b + 3 * c + d + 8) >> 4` over the four nearest chroma samples, `a` the nearest. The gate (`AT-IMG-16`) compares the RGB with that of `dwebp -nodither`, and every sample is equal; `dwebp` dithers unless it is told not to.
  - **Animation rules (`anim_*`)**: the canvas is the `VP8X` size and starts transparent; the `ANIM` background colour is ignored, as browsers and libwebp's animation decoder do. Each `ANMF` gives `FrameX * 2`, `FrameY * 2`, a size, a duration in milliseconds (reported as stored), a blend bit (`0`: alpha-blend over the canvas, rounded exactly as everywhere in this library; `1`: replace the rectangle) and a dispose bit (`0`: leave, `1`: clear the frame's rectangle to transparent after it has been shown). A frame must lie inside the canvas, else the file is rejected. `ANIM` loop count `0` is forever. A frame may be lossy with `ALPH` or lossless.
  - `ALPH` with compression `1` is a headerless `VP8L` stream whose green channel is the alpha plane, with the frame's own size; it is checked against the same prefix-table rules as any `VP8L` image. An `EXIF` chunk feeds the orientation policy above and an `ICCP` chunk the colour policy of section 4.3 item 4.

### 4.5 Resampling, Exif Dihedral Transforms & Texture Atlas Packing (`PORT-IMG-11..12`)

- **Linear-Light Separable Fixed-Point Resampler (`src/ops/resample.npk`)**:
  - Converts the source to premultiplied `RgbaQ16Linear` (`4 x int32` per pixel), runs horizontal pass -> vertical pass using precomputed `int32` `Q14` (`16384 = 1.0`) normalized kernel tap tables (every output pixel's tap weights are explicitly normalized so `sum_k w[k] == 16384`, preventing **Lanczos-3** DC ripple), clamps each channel to `[0..65536]` and colour to at most alpha (negative lobes can overshoot), and converts to the requested format. No dither is applied unless the caller asks (section 4.3 item 3).
  - Input and output conversions follow section 4.3 item 2 exactly. From `Rgba8Srgb`: table lookup, multiply by `a_q16`. From `Bgra8Premul` / `Rgba8Premul` (what the `AssetLedger` and `CBDT` strikes hold): `unpremul_u8`, table lookup, multiply by `a_q16`; the encoded-premultiplied bytes are never fed to the linear table directly. To `Bgra8Premul`: divide by alpha, `linear_q16_to_srgb8`, then `premul_u8`; never `linear_q16_to_srgb8` of the premultiplied linear value. `R8Unorm` coverage masks are filtered as they are (already linear). An axis whose length does not change is not filtered (Mitchell is not an interpolating kernel and would blur), so a resample to the source size returns the source bytes unchanged; the gate checks it.
  - Downscaling widens the kernel: when `dst_len < src_len` the filter's support is multiplied by `src_len / dst_len` (so a `4x` reduction with Mitchell reads `16` source samples per output sample, not `4`). Without this a reduction aliases.
  - **`Box` is the mean of an area**: each source sample counts by how much of it lies under the new one, exactly, in `int64` sums. A reduction by a whole number is the plain mean, one by any other number has no uneven steps, and an enlargement keeps the pixels crisp (what pixel art needs). Mip levels are `Box` reductions of the image itself.
  - An axis that gets more than `8` times shorter goes through `Box` to `4 * dst_len` samples first, and the filter takes it from there. So no filter has more than `48` taps, each weight has enough of its `14` bits, and there is one code path for every factor.
  - The tap table of an axis has `dst_len * (taps + 1)` entries of `int32` and is charged to the quota. A weight is a function of the exact distance, a fraction with the denominator `2 * max(src_len, dst_len)`, so nothing drifts at any size (`src_pos = (dst_i + 0.5) * src_len / dst_len - 0.5` needs no rounding), and both ends of an axis get mirrored weights to the last bit. Taps that fall outside the image use the edge sample (clamp), and their weights stay in the normalisation. The Lanczos kernel is a table (`tools/gen_lanczos_lut.py`), the others are polynomials.
  - Intermediate memory is one strip of `dst_w x (vertical taps)` pixels of `RgbaQ16Linear` kept as a ring, and a few single rows; never a `16 B/px` copy of the image.
  - **Reduced-size decoding (`DecodeOptions.reduce_log2`)**: for `reduce_log2 = k > 0` the facade asks the codec for rows in strips (PNG non-interlaced and baseline JPEG produce them as they decode; other paths produce the full image first) and averages `2^k x 2^k` blocks in linear light into a surface of `ceil(w / 2^k) x ceil(h / 2^k)`. The full-size 4-byte surface is never allocated on the strip paths, which is what lets a `48 MP` photograph open under the default quota at `1/2` or `1/4` size. Progressive JPEG still needs its coefficient blocks (`2` bytes per sample). The limit check runs on the stored size against `max_width`, `max_height` and `max_pixels`, and on the reduced size against `max_alloc_bytes`. This is the thumbnail path for `npkdocview` and the IDE's image preview; a DCT-domain scaled IDCT would be faster and is a later optimisation behind the same option.
- **Drawing without a change of size (`src/ops/transform_blit.npk`)**:
  - `Over` is `out = src + premul_u8(dst, 255 - src_a)` on each encoded channel of a premultiplied format, four pixels at a time: the rule of the whole stack.
  - A 9-slice frame keeps the size of its corners, stretches its edges along one axis and the middle along both, with the nearest pixel, so that lines stay sharp. A target smaller than the corners shrinks these in proportion, as CSS does. Borders of atlas slots and frames share one loop, which draws by a table of columns and one of rows.
  - Turned images are written in tiles of `64` columns, because each row of the source is a column of the result.
- **Deterministic Guillotine + Shelf Atlas Packer (`src/ops/atlas_packer.npk`)**:
  - Packs `npkgui` icons and `npktext-shape` color/rasterized glyph bitmaps into `AtlasPage` surfaces (e.g., `1024x1024` or `2048x2048` `Bgra8Premul` or `R8Unorm`).
  - The packer is geometry only: it hands out rectangles on a page of a given size and never touches pixels, so the same code serves the CPU atlas of `npkrender-fb` and the GPU atlas of `npkrender-scene`. Signatures are in section 3.3.
  - `AtlasMode.Shelf` (dynamic glyph caches): the page is a line of shelves and a shelf a line of cells. Heights are rounded up to a class (multiples of `4` up to `64`, of `16` above). A request takes the smallest free cell with room for it on the shelves of its class and cuts off the rest; without one, it opens a shelf in the smallest free band that is high enough. `atlas_release` frees the cell, and a shelf on which nothing is left becomes a free band again, for any height: a glyph cache lives through changes of the text size without a reset of the page. Free neighbours are joined only when a request fits into none of them, so what was released has room again for the same sizes in any order. Each slot has a serial number: a second release, or one of a slot from before a reset, is ignored. `atlas_insert` returns `ok == false` when nothing fits; opening another page or evicting is the caller's decision.
  - `AtlasMode.Guillotine` (static icon sheets packed once): best-area-fit with the shorter-leftover split and merging of adjacent free rectangles; no release.
  - `border_px` (normally `1`) is added on every side of each rectangle inside the packer, and the returned slot is the inner rectangle. Filling the border (transparent for glyphs, edge-extruded for icons) is the caller's blit, done with `transform_blit.npk`'s `blit_with_border` helper.
  - Placement is a pure function of the sequence of calls: the same calls give the same slots at `-O0` and `-O2` and on every run.

---

## 5. Master Granular Execution Plan (`28` WPs, `12` Ports, `24` Acceptance Gates)

### 5.1 Execution Topologies: 6-Way Parallel Swarm OR Single-Writer Linear Duet

- **Stage 0 (`WP-00..WP-03`, Sequential)**: Build scripts, `ImgSession` arena, frozen `PORT-IMG-01..03` contracts, `npkcompress` adapter seed, and NIKOS-verified Phase-0 seed.
- **Stages 1–3 (`WP-04..WP-25`, 6 Zero-Collision Parallel Worker Tracks `A..F`)**:
  - **Track A (`src/color/*`)**: `WP-04..WP-06` (`PORT-IMG-04` sRGB/Linear LUTs, premul/SIMD swizzle, `cICP`/YCbCr).
  - **Track B (`src/codecs/{probe,netpbm_tga,qoi,bmp_ico_cur}.npk`)**: `WP-07..WP-11` (`PORT-IMG-05` & `PORT-IMG-06`). `WP-11` embeds PNG icons, so it starts only once Track C has delivered `PORT-IMG-07` (`WP-14`).
  - **Track C (`src/codecs/{png_filters,png_apng}.npk`)**: `WP-12..WP-14` (`PORT-IMG-07` W3C PNG 3rd Ed + APNG + PNG Encoder).
  - **Track D (`src/codecs/{gif,jpeg_huff_idct,jpeg_exif}.npk`)**: `WP-15..WP-19` (`PORT-IMG-08` GIF + `PORT-IMG-09` JPEG/Exif).
  - **Track E (`src/codecs/{webp_vp8l,webp_vp8,webp_vp8_riff}.npk`)**: `WP-20..WP-22` (`PORT-IMG-10` RFC 9649 WebP).
  - **Track F (`src/ops/*`)**: `WP-23..WP-25` (`PORT-IMG-11` Resampler/Compositor + the Atlas Packer half of `PORT-IMG-12`).
- **Stage 4 (`WP-26..WP-27`, Convergence)**: Unified `npkimg_api.npk` (completes `PORT-IMG-12`) + `npkimg_cli.npk`, multi-oracle differential verification (`PngSuite`, QOI suite, WebP/JPEG corpora, CVE/bomb regression suite), the throughput gate, and self-obligations + NIKOS `SAFE` signoff.
- **First-release scope**: every work package below is in scope. What is left out is listed where it would otherwise be assumed: colour conversion of ICC, `gAMA` and HDR sources (section 4.3 item 4), `TIFF` strikes, 12-bit, arithmetic and lossless JPEG, encoders other than PNG, QOI, Netpbm and TGA, and Xcursor theme files (the toolkit's primary cursor path is the compositor's `wp_cursor_shape_manager_v1`; `.cur` is its fallback).

### 5.2 Master Work-Package Table (`WP-00..WP-27`)

| WP ID | Stage / Track | Model Tier | Owned Paths (Zero Collision) | Ports (`Consumes -> Provides`) | Granular Deliverable & Verification Gate |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `WP-00` | `Stage 0` | `TIER-S` | `nitpick.toml`, `scripts/build.sh`, `scripts/verify_seed.sh`, `scripts/verify_nikos.sh` | `NONE -> NONE` | Out-of-tree `npkc --extra-picky=no-wildx` static builder + SROA->`ikos-pp`->`ikos-analyzer` NIKOS script (`AT-IMG-01`). |
| `WP-01` | `Stage 0` | `TIER-M` | `src/contracts/handles.npk`, `src/session/img_session.npk` | `NONE -> PORT-IMG-01` | Frozen `int64` handles (`ImageId`, `AnimId`) + single `ImgSession` arena with `max_alloc_bytes` quota tracking (`AT-IMG-01`, `AT-IMG-02`). |
| `WP-02` | `Stage 0` | `TIER-M` | `src/contracts/pixel_types.npk`, `src/contracts/errors.npk`, `src/session/byte_cursor.npk`, `src/seed/npkimg_seed.npk` | `PORT-IMG-01 -> PORT-IMG-02` | `PixelFormat`, `CicpTag`, `ImageSurface`, `ImageLimits`, `ImgStatus` and its warnings, the option and result structs and enums of section 3.3 (so that Stage 1 to 3 packages can return them), BE/LE `ByteCursor` & `BitReader` with the wide-access helpers of section 2, and NIKOS-verified Phase-0 seed (`AT-IMG-01..03`). |
| `WP-03` | `Stage 0` | `TIER-H` | `src/contracts/compress_port.npk` | `PORT-IMG-01, PORT-IMG-02 -> PORT-IMG-03` | The signatures of section 4.2 over `npkcompress` (`AT-IMG-04`, `AT-IMG-23`). |
| `WP-04` | `Stage 1 / Track A` | `TIER-M` | `src/color/srgb_lut.npk`, `tools/gen_srgb_lut.py` | `PORT-IMG-02 -> NONE` | Exact-arithmetic table generator, 256-entry `sRGB8 -> Q16.16 Linear` LUT + the one-definition `Q16.16 -> sRGB8` converter (first-guess table and thresholds) with 256/256 round-trip proof (`AT-IMG-05`). |
| `WP-05` | `Stage 1 / Track A` | `TIER-M` | `src/color/premul_swizzle.npk` | `PORT-IMG-01, PORT-IMG-02 -> NONE` | `premul_u8` / `unpremul_u8` and the `RgbaQ16Linear` conversions of section 4.3 item 2, `RGBA<->BGRA` swizzle by mask and shift on `simd<uint32, 4>` (no shuffle exists), exact 16->8-bit rounding and the optional Bayer dither (`AT-IMG-05`). |
| `WP-06` | `Stage 1 / Track A` | `TIER-M` | `src/color/cicp_ycbcr.npk` | `PORT-IMG-01, PORT-IMG-02 -> PORT-IMG-04` | ITU-T H.273 `cICP` primaries/transfer metadata, the `Q16` `3x3` conversions to sRGB primaries that the colour policy converts (BT.2020 and Display P3), and the integer BT.601 full-range (JPEG) YCbCr, CMYK & YCCK -> RGB converters (`AT-IMG-05`). The limited-range conversion of lossy WebP lives in `WP-21`'s file, which is where it is checked against `dwebp`. |
| `WP-07` | `Stage 1 / Track B` | `TIER-S` | `src/codecs/probe.npk` | `PORT-IMG-02 -> NONE` | `probe_image` of section 3.3: zero-allocation magic-byte sniffer & header inspector for PNG/APNG, JPEG, GIF, WebP, BMP, QOI, Netpbm, ICO and CUR. TGA has no magic number and is never guessed from bytes (`decode_as` takes it from the caller); ICO and CUR, whose magic is four weak bytes, are accepted only when the directory also validates. The function is frozen here and re-exported by the facade (`AT-IMG-06`). |
| `WP-08` | `Stage 1 / Track B` | `TIER-M` | `src/codecs/netpbm_tga.npk` | `PORT-IMG-01, PORT-IMG-02 -> NONE` | `PBM`/`PGM`/`PPM`/`PAM` (8-bit & CVE-2021-42716-safe 16-bit `maxval`) + `TGA` raw & bounded-RLE decoder/encoder (`AT-IMG-06`). |
| `WP-09` | `Stage 1 / Track B` | `TIER-M` | `src/codecs/qoi.npk` | `PORT-IMG-01, PORT-IMG-02 -> PORT-IMG-05` | Bit-exact QOI v1.0 lossless decoder & encoder (`0x00*7 0x01` tail verification, no duplicate `QOI_OP_INDEX` rule) (`AT-IMG-07`). |
| `WP-10` | `Stage 1 / Track B` | `TIER-M` | `src/codecs/bmp_ico_cur.npk` (Part 1: BMP) | `PORT-IMG-01, PORT-IMG-02 -> NONE` | `BMP` (`CORE`/`INFO`/`V4`/`V5`), `INT32_MIN`-safe top-down height, 4B row padding, `BI_BITFIELDS` bit-replication, bounded `RLE4`/`RLE8` (`AT-IMG-08`). |
| `WP-11` | `Stage 2 / Track B` | `TIER-M` | `src/codecs/bmp_ico_cur.npk` (Part 2: ICO/CUR) | `PORT-IMG-01, PORT-IMG-02, PORT-IMG-07 -> PORT-IMG-06` | `ICO` & `CUR` multi-entry directory parser, `CUR` `(x_hot, y_hot)` hotspot extraction, DIB XOR+AND mask & PNG-in-ICO dispatch (`AT-IMG-08`). |
| `WP-12` | `Stage 1 / Track C` | `TIER-H` | `src/codecs/png_filters.npk` | `PORT-IMG-01, PORT-IMG-02 -> NONE` | PNG `None`/`Sub`/`Up`/`Avg`/`Paeth` SIMD/scalar unfiltering, min-sum-of-abs-diff encoder filter selector, and native-bit-depth Adam7 scatter (`AT-IMG-09`). |
| `WP-13` | `Stage 2 / Track C` | `TIER-H` | `src/codecs/png_apng.npk` (Part 1: PNG 3rd Ed) | `PORT-IMG-01..04 -> NONE` | W3C PNG 3rd Ed (`2025-06-24`) critical/ancillary parser (`IHDR`, `PLTE`, `tRNS`, `cICP`, `sRGB`, `gAMA`, `cHRM`, `iCCP`, `eXIf`, `pHYs`, `IDAT`, `IEND`) + strip-wise inflate + the PNG encoder of section 4.4 C (`AT-IMG-09`, `AT-IMG-10`). |
| `WP-14` | `Stage 2 / Track C` | `TIER-H` | `src/codecs/png_apng.npk` (Part 2: APNG) | `PORT-IMG-01..04 -> PORT-IMG-07` | APNG `acTL`/`fcTL`/`fdAT` sequence-checked frame streamer & `NONE`/`BACKGROUND`/`PREVIOUS` + `SOURCE`/`OVER` compositor (`AT-IMG-11`). |
| `WP-15` | `Stage 1 / Track D` | `TIER-M` | `src/codecs/gif.npk` (Part 1: image data) | `PORT-IMG-01..03 -> NONE` | One GIF image into colour indices: finding the end of its sub-blocks, LZW through `lzw_all` of section 4.2 (`npkcompress` `PORT-CMP-07`), data that ends early or goes on too long, 4-pass interlace (`AT-IMG-12`). |
| `WP-16` | `Stage 2 / Track D` | `TIER-M` | `src/codecs/gif.npk` (Part 2: GIF87a/89a) | `PORT-IMG-01, PORT-IMG-02 -> PORT-IMG-08` | GIF87a/89a logical screen, global/local palettes, 4-pass interlace, GCE transparency & 4-mode frame disposal compositor (`AT-IMG-12`). |
| `WP-17` | `Stage 1 / Track D` | `TIER-H` | `src/codecs/jpeg_huff_idct.npk` | `PORT-IMG-01, PORT-IMG-02 -> NONE` | Canonical `DHT` Kraft validator with `9`-bit lookahead tables and the Annex K default tables, `uint64` bit buffer with `FF 00` unstuffing, `RST0..RST7` resync, and exact 12-mul integer Loeffler 8x8 IDCT. The IDCT and one-frame decode entry points are what `npkvideo`'s Motion-JPEG fallback calls (`AT-IMG-13`). The one-frame entry point takes a frame with no `DHT` segment, for which it uses the Annex K tables, and decodes into a buffer the caller supplies, so that a video frame costs no image allocation in the session. |
| `WP-18` | `Stage 2 / Track D` | `TIER-H` | `src/codecs/jpeg_exif.npk` (Part 1: SOF0 + Exif) | `PORT-IMG-01, PORT-IMG-02, PORT-IMG-04 -> NONE` | Baseline `SOF0` and 8-bit `SOF1` (`4:4:4`, `4:2:2`, `4:2:0`, `4:4:0`, grayscale, RGB, CMYK/YCCK `APP14`) + `[3,1]/4` upsampler with libjpeg-turbo's rounding + row-strip output + cycle-guarded `II`/`MM` Exif orientation (`1..8`) (`AT-IMG-13`, `AT-IMG-14`). |
| `WP-19` | `Stage 2 / Track D` | `TIER-H` | `src/codecs/jpeg_exif.npk` (Part 2: SOF2 Progressive) | `PORT-IMG-01, PORT-IMG-02, PORT-IMG-04 -> PORT-IMG-09` | Progressive `SOF2` spectral selection (`Ss..Se`) & successive approximation (`Ah`, `Al`) with 64-scan DoS cap (`AT-IMG-14`). |
| `WP-20` | `Stage 2 / Track E` | `TIER-H` | `src/codecs/webp_vp8l.npk` | `PORT-IMG-01, PORT-IMG-02 -> NONE` | RFC 9649 `VP8L` lossless decoder: Kraft-checked 2-level prefix tables (**CVE-2023-4863** proof), 120-offset 2D LZ77, color cache, 4 inverse transforms (`AT-IMG-15`). |
| `WP-21` | `Stage 3 / Track E` | `TIER-H` | `src/codecs/webp_vp8.npk`, `src/codecs/vp8_tables.npk`, `tools/gen_vp8_tables.py` | `PORT-IMG-01, PORT-IMG-02, PORT-IMG-04 -> NONE` | RFC 6386 `VP8` keyframe boolean arithmetic decoder, 16x16/4x4/8x8 intra predictors, WHT + 4x4 integer IDCT, loop filter, and the limited-range `YUV -> RGB` conversion and chroma upsampler of section 4.4 F (`AT-IMG-16`). |
| `WP-22` | `Stage 3 / Track E` | `TIER-H` | `src/codecs/webp_vp8_riff.npk`, `src/codecs/webp_vp8.npk` (ALPH) | `PORT-IMG-01, PORT-IMG-02, PORT-IMG-04 -> PORT-IMG-10` | RFC 9649 `RIFF`/`VP8X` extended container, `ALPH` plane unfiltering, `ANIM`/`ANMF` animated WebP compositor (`AT-IMG-15`, `AT-IMG-16`). |
| `WP-23` | `Stage 2 / Track F` | `TIER-H` | `src/ops/resample.npk` | `PORT-IMG-01, PORT-IMG-02, PORT-IMG-04 -> NONE` | Linear-light `RgbaQ16Linear` separable fixed-point (`Q14` normalized taps) resampler (`Box`, `Bilinear`, `Mitchell`, `Lanczos3`) with kernel widening on reduction and the premultiplied conversions of section 4.3 item 2, + mipmap generator + the strip-wise `2^k` box reducer behind `reduce_log2` (`AT-IMG-17`). |
| `WP-24` | `Stage 2 / Track F` | `TIER-M` | `src/ops/transform_blit.npk` | `PORT-IMG-01, PORT-IMG-02, PORT-IMG-04 -> PORT-IMG-11` | Lossless Exif `1..8` dihedral orientation transforms, sub-rect crop, 9-slice GUI border blit, `blit_with_border` for atlas slots, Porter-Duff `OVER` on encoded-premultiplied bytes (the stack's convention) (`AT-IMG-18`). |
| `WP-25` | `Stage 2 / Track F` | `TIER-M` | `src/ops/atlas_packer.npk` | `PORT-IMG-01, PORT-IMG-02 -> NONE` | Deterministic geometry-only atlas packer of section 4.5: `Shelf` mode with height classes and `atlas_release`, `Guillotine` mode for static sheets, a border reserved around every slot. Freezes the `atlas_*` signatures of section 3.3, so the glyph caches can code against them from Stage 2 (`AT-IMG-19`). |
| `WP-26` | `Stage 4` | `TIER-M` | `src/api/npkimg_api.npk`, `src/bin/npkimg_cli.npk`, `README.md` | `PORT-IMG-01..11 -> PORT-IMG-12` | Unified facade of section 3.3 (`probe_image`, `decode_auto`, `decode_as`, `import_raw`, `decode_font_bitmap_strike`, `anim_*`, `encode_png`, `encode_qoi`, the colour policy, orientation and `reduce_log2`) + standalone CLI (`AT-IMG-20`). |
| `WP-27` | `Stage 4` | `TIER-H` | `tests/check_npkimg_plan.py`, `tests/differential_oracle.py`, `tests/cve_bomb_regression.py`, `tests/bench_decode.py`, `tests/corpora.lock` | `PORT-IMG-01..12 -> NONE` | Full differential oracle sweep (`PngSuite`, QOI test images, WebP, JPEG), CVE/bomb suite, throughput comparison, `npkc --obligations` + NIKOS `SAFE` signoff (`AT-IMG-21`, `AT-IMG-22`, `AT-IMG-24`). |

**Test files.** Every work package also owns the files `tests/wpNN_*` (its own number as the prefix): the `.npk` test programs that call its code and the `.py` drivers that compare their output with the reference tools. A gate is run by the files of the work packages that list it, from the stage in which they land. `WP-27`'s scripts call these and do not replace them.

**Sequencing inside a shared file.** `bmp_ico_cur.npk`, `png_apng.npk`, `gif.npk` and `jpeg_exif.npk` are each shared by two work packages of one track; the second starts after the first has landed. 

---

## 6. Machine-Checkable Acceptance Gates (`AT-IMG-01..24`)

**Inputs.** Every external corpus a gate names (`PngSuite`, `bmpsuite`, the `qoi_test_images` set, libjpeg-turbo's `testimages/`, `libwebp-test-data`, the Noto Color Emoji font) is listed in `tests/corpora.lock` with its URL and SHA-256 and is fetched into the CI cache by a separate, explicit step; no gate uses the network. Files a gate says the test script writes are built by that script from a fixed seed. A gate whose corpus is missing prints that it was skipped and why, and the Stage 4 signoff does not accept a skipped gate. "Reference" means the tools of the CI image: Pillow (with the libpng, libjpeg-turbo and libwebp it bundles), `pypng` for PNG samples at their stored depth, the Python `qoi` module (a wrapper of the reference `qoi.h`), and the `djpeg`, `cjpeg`, `jpegtran` and `dwebp` programs; each script prints the versions it ran against, and refuses a reference older than the release that fixed the class a gate reproduces (`libwebp >= 1.3.2` for `AT-IMG-15`). Comparisons are on decoded samples: "exact" means every sample is equal, "within `n`" means no sample differs by more than `n`. The references apply no colour management by default, which is what the colour policy returns for the sources it does not convert.

| Gate ID | Stage | Concrete Pass / Fail Verification Criterion |
| :--- | :--- | :--- |
| `AT-IMG-01` | `Stage 0` | `scripts/verify_seed.sh` compiles `src/seed/npkimg_seed.npk` under `npkc --extra-picky=no-wildx` to zero-libc static ELFs with `-O0 == -O2` exit `0`. |
| `AT-IMG-02` | `Stage 0` | `ImgSession` quota enforces `max_alloc_bytes` across simultaneous surfaces and scratch buffers, rejects `65535 x 65535 x 4` with the session's charged-byte counter unchanged, and returns to its starting count after every surface is released. |
| `AT-IMG-03` | `Stage 0` | NIKOS (`SROA -> ikos-pp -> ikos-analyzer`) proves `npk.npkimg_seed.nikos_proof_harness` `SAFE` (`0` unsafe checks, `0` warnings). |
| `AT-IMG-04` | `Stage 0` | `PORT-IMG-03` `crc32_update` and bounded `inflate` match Python `zlib` 100% across RFC 1951 fixed/dynamic/stored vectors, fed whole and in `1`-byte pieces; a stream one byte longer than the cap given at open fails with `ErrCompressedSizeMismatch`; the `deflate` output inflates with Python `zlib` to the input. |
| `AT-IMG-05` | `Stage 1` | The committed tables equal the output of `tools/gen_srgb_lut.py`; `sRGB8 -> LinearQ16 -> sRGB8` is the identity for `256/256` values; `linear_q16_to_srgb8` equals the binary search over the thresholds for all `65,537` inputs; `premul_u8(unpremul_u8(c, a), a) == c` for every `a` and every `c <= a`; `(v * 255 + 32895) >> 16` equals `v / 257` rounded for all `65,536` values; the vector swizzle equals the scalar one for lengths `0..67` at every offset `0..15`; every pixel format converts to and from straight RGBA as a numpy model has it; the primaries of BT.2020 and Display P3 convert within `1` of exact matrices; the JPEG `YCbCr`, CMYK and YCCK converters equal the test script's integer model of section 4.4 E on all `2^24` inputs (`YCbCr`) and `1,000,000` sampled inputs (four-component); the test program's IR has no floating-point instruction. |
| `AT-IMG-06` | `Stage 1` | `Netpbm` (`P1..P7`, 8-bit and 16-bit `maxval` up to `65535`) and `TGA` (raw and RLE, both origins) files written by the test script decode to the script's own samples exactly and re-encode to files the script's reader accepts; a 16-bit sample is never stored in an 8-bit buffer (the CVE-2021-42716 class) and an RLE packet that passes the end of the image fails. `probe_image` returns the format and stored size for one file of every format it sniffs, `ErrTruncatedHeader` for each of them cut at every length below its header size, never reports `TGA`, and leaves the session's charged-byte counter unchanged. |
| `AT-IMG-07` | `Stage 1` | `QOI`: every `.qoi` of `qoi_test_images` decodes to exactly the pixels Pillow decodes from the paired `.png`; the encoder follows the reference encoder's order of preference (run, index, diff, luma, RGB, RGBA), and its output for the pixels of the test images is byte-identical to the images themselves (`edgecase.qoi` aside, whose alpha its `.png` lacks), and for random pictures to a port of `qoi_encode` in the test (the Python `qoi` module wraps another encoder since version 0.8); a file without the 8-byte end marker, or with pixels missing, fails. |
| `AT-IMG-08` | `Stage 2` | `BMP`: every file of `bmpsuite` `g/` decodes to exactly the pixels Pillow decodes from it (within `1` for `16` bits a pixel, which Pillow rounds down); every file of `b/` and `q/` returns an error or an image and never traps; script-written files cover `INT32_MIN` height, `RLE4`/`RLE8` delta escapes that leave the image, and `BI_BITFIELDS` masks of every width `1..8`. `ICO` and `CUR` files written by the test script (PNG and DIB entries at `1/4/8/24/32` bpp, with and without a used alpha channel, sizes `16..256`) decode to the script's pixels exactly, `icon_target_px` picks the documented entry, each `(x_hot, y_hot)` is returned as written, and a hotspot outside the image comes back as `(0, 0)` with `WARN_HOTSPOT_CLAMPED`. |
| `AT-IMG-09` | `Stage 2` | PngSuite conformance: every valid `PngSuite` file (`1/2/4/8/16`-bit, Adam7 `1x1..32x32`, filters `0..4`, split `IDAT`, `tRNS`) decodes exactly: files of `8` bits or fewer equal Pillow's `convert("RGBA")` (`tbbn0g04` equals `pypng`: Pillow compares the key colour of grey files of fewer than `8` bits with widened samples); for 16-bit files the `Rgba16Unorm` output equals the stored samples as `pypng` reads them (grey replicated, the `tRNS` key applied by the script) and the 8-bit output equals `(v * 255 + 32895) >> 16` of those. Every `x*` corrupt file returns a typed `Err*` with no trap and the quota back at its starting count. Every valid file, decoded and written by `encode_png` at levels `1` and `6`, decodes in Pillow to the same pixels, and the encoder's bytes are identical on two runs and between the `-O0` and `-O2` builds. |
| `AT-IMG-10` | `Stage 2` | Colour policy and bit depth. `cICP` files the test script makes by inserting the chunk into `PngSuite` images: the surface reports the tag; BT.2020 and Display P3 with an SDR or linear transfer are converted and equal the script's rational-arithmetic model within `1`; PQ and HLG, `iCCP` and `gAMA` files return the stored samples with `color_flags` bit 0 and `WARN_COLOR_NOT_CONVERTED`. Script-written 16-bit Adam7 images of every width `1..40`, decoded to an 8-bit target, equal the `AT-IMG-09` rule, with pass scratch sized from `IHDR` (the CVE-2025-65018 class). A chunk-order violation, a second `IHDR`, an `IDAT` one byte short and a `PLTE` longer than `2^bit_depth` entries each fail with their own status. |
| `AT-IMG-11` | `Stage 2` | APNG: for files the test script writes (all six `dispose` x `blend` combinations, sub-rectangle frames, `PREVIOUS` on the first frame, a default image that is not part of the animation, every colour type, interlaced and not), every frame from `anim_next_frame` equals the test script's compositor, which follows the specification, exactly, and delays and loop count equal the written values. Where Pillow follows the specification too, its composed frames are the same (it begins on top of a default image that is not a frame, does not undo a blended frame with `PREVIOUS`, and cannot play interlaced files). A gap in the sequence numbers decodes as the static image; a frame outside the canvas fails; on a `1,000`-frame file the session's charged bytes after frame `1,000` equal those after frame `2`. |
| `AT-IMG-12` | `Stage 2` | GIF87a/89a: single frames the test script writes with Pillow (interlaced and not, global and local palettes, transparency) decode to Pillow's pixels exactly; hand-built streams cover a full `4096`-entry table with a deferred `CLEAR`, `min_code_size` `1` and `9..11`, an index beyond a short palette, LZW data that ends early, and a missing trailer, each with the result section 4.4 D states. Multi-frame files (disposal `0..3`, per-frame transparency, frames that reach outside the logical screen, the class of CVE-2026-5185 and CVE-2025-31344, and a `0 x 0` screen) equal the test script's compositor, which implements the animation rules of section 4.4 D, and equal Pillow where only disposal `0` and `1` are used; nothing is written outside the canvas. |
| `AT-IMG-13` | `Stage 2` | The integer IDCT equals the test script's Python port of `jpeg_idct_islow` (`jidctint.c`, with the saturating clamp of section 4.4 E) on `10,000` blocks of random dequantised coefficients in `[-2048, 2047]` and on the extreme blocks (all maximum, all minimum, each single coefficient), with `0` difference between `-O0` and `-O2`. The port is itself checked by `AT-IMG-14`, where whole files must equal `djpeg`. |
| `AT-IMG-14` | `Stage 2` | JPEG against `djpeg -dct int` (fancy upsampling on): the baseline and progressive files of libjpeg-turbo's `testimages/` and files the test script writes with Pillow, `cjpeg` and `jpegtran` (quality `1`, `50`, `95`, `100`; `4:4:4`, `4:2:2`, `4:2:0`, `4:4:0`; grayscale; restart intervals; sizes `1x1`, `7x9`, `17x33`, `1024x768`) are exact, with every combination of sampling factors that libjpeg reads. CMYK and YCCK files equal the script's model of section 4.4 E. A baseline file with its `DHT` segments removed decodes like the original. The arithmetic-coded and 12-bit test images return their `ErrUnsupported*` status. Eight files with Exif orientation `1..8` decode upright and equal the transformed reference. A cyclic Exif IFD does no harm, a 65-scan progressive file is rejected, and every prefix of one baseline and one progressive file returns an error or a partial image without a trap. |
| `AT-IMG-15` | `Stage 3` | RFC 9649 `VP8L`: the lossless files of `libwebp-test-data` and files the test script writes with Pillow (with and without alpha, palette images of `2..256` colours, sizes from `1x1`) equal `dwebp -pam` exactly. A script-built stream with an over-subscribed code-length set, and one with an incomplete set, are rejected at the Kraft check before a table slot is written (the CVE-2023-4863 class); every single-leaf tree form is accepted. |
| `AT-IMG-16` | `Stage 3` | RFC 6386 `VP8` and the extended container: for the lossy files of `libwebp-test-data`, the test vectors of VP8 and files the test script writes with Pillow, every RGB sample equals `dwebp -nodither`; `ALPH` planes (raw and `VP8L`-coded, all four filters) are exact; animated files equal the frames that the script composes with exact rounding, and Pillow's up to the rounding of libwebp's animation decoder, which loses up to a unit in each blend, even for opaque pixels; durations and loop count are those stored. A frame outside the canvas and a non-keyframe fail. `wild_live_count() == 0` at exit. |
| `AT-IMG-17` | `Stage 3` | Resampler. A `256 x 256` black and white 1-pixel checkerboard reduced by `2` with `Box` is sRGB `188` in every pixel (the linear mean; averaging code values would give `128`), and reduced by `2` or `4` with any filter is within `1` of `188` (pixels at the edges aside, where the filter sees the edge sample several times), which fails if the kernel is not widened. A constant colour stays exactly constant for every filter at scales `0.25`, `0.5`, `0.75`, `1.25`, `1.5` and `2.0`, including a premultiplied colour at every alpha. A left-right symmetric image gives an exactly symmetric result at each of those scales (no half-pixel drift). Noise resampled by every filter to larger, smaller and much smaller sizes is within `1` of a floating-point model. A resample to the source size returns the source bytes. Reducing `4096 x 4096` to `1024 x 1024` charges less than `4 MiB` beyond the destination surface. A `4096 x 4096` non-interlaced PNG and a baseline JPEG decode with `reduce_log2 = 2` under a `16 MiB` quota and are within `1` of a `Box` reduction of the full decode. |
| `AT-IMG-18` | `Stage 3` | Each Exif orientation `1..8` followed by its inverse is the identity on images of `1x1`, `3x5` and `64x48`. `OVER` equals `out = src + premul_u8(dst, 255 - src_a)` per channel for every `(src, src_a, dst)` with `src <= src_a`, the rule both render backends use. A 9-slice blit and `blit_with_border` equal the test script's model for target sizes smaller than, equal to and larger than the source. |
| `AT-IMG-19` | `Stage 3` | Atlas packer: `2,000` rectangles of `8x8..128x128` from a fixed seed, in both modes: no two slots overlap once the border is included, every slot lies inside its page, placements are identical on two runs and between the `-O0` and `-O2` builds, and `atlas_insert` returns `ok == false`, with no trap, when nothing fits. `Shelf` mode: after every second slot is released and the same sizes are inserted again in another order, no more of the page is in use; after all are released, a slot as large as the page fits. Occupancy is printed for both modes and has no floor. |
| `AT-IMG-20` | `Stage 4` | Facade. The test script cuts `200` `CBDT` PNG payloads out of Noto Color Emoji with `fontTools` (the library does not parse fonts); `decode_font_bitmap_strike` returns `Bgra8Premul` surfaces equal to Pillow's decode of each payload, premultiplied by the script with `premul_u8`; script-made PNG and JPEG payloads cover the `sbix` kinds; `StrikeKind.Tiff` returns `ErrUnsupportedFormat`; a `2048 x 2048` payload is refused under `ICON_IMAGE_LIMITS` with the charged-byte counter unchanged. For one file of every format, `decode_auto` equals `decode_as`; `import_raw` round-trips every `PixelFormat`; `npkimg_cli hash` prints the same digest from the `-O0` and `-O2` builds. |
| `AT-IMG-21` | `Stage 4` | `cve_bomb_regression.py` runs the reproducers of section 4, bombs it generates (a PNG whose `IDAT` inflates past the `IHDR` size, `iCCP` and `zTXt` chunks above their caps, an APNG and a GIF declaring `1,000,000` frames, a `10,000`-scan progressive JPEG, a cyclic Exif IFD, a WebP animation with frames outside the canvas, an `ICO` with `65,535` overlapping entries, every format with its largest declarable size and a few bytes of data), and `100,000` mutated files per format from a fixed seed: no run exits through `failsafe`, `wild_live_count() == 0` at exit, the charged bytes never pass `max_alloc_bytes`, and every run returns within its `max_ticks`. |
| `AT-IMG-22` | `Stage 4` | `wp27_proofs.py`: the library compiles with `--extra-picky=no-wildx`, has no floating-point instruction and no recursion, and `=>! wild` only in `src/session/byte_cursor.npk`. Every function is called by some NIKOS harness, and NIKOS proves every access behind each of them. Z3 discharges every obligation of `npkc --obligations` about division; the others that it can't discharge, which hold only for the arguments that callers give, keep their check at run time. How many those are, per function, and how many accesses no harness reaches, is recorded in `tests/open_obligations.json` and `tests/nikos_unreached.json` and may not grow. |
| `AT-IMG-23` | `Stage 0` | `npkcompress`: `compress_port.npk` is the only file under `src/` that imports from `../npkcompress` (`tests/wp03_compress.py` looks). The first plan had a stand-in here and a cutover in Stage 4; `npkcompress` was finished first. |
| `AT-IMG-24` | `Stage 4` | Throughput, relative to Pillow on the same host in the same run (`bench_decode.py`; each side decodes bytes already in memory to straight 8-bit RGBA, best of `5`, `-O2` build, single thread; the script prints megapixels per second for both and the reference versions). Inputs: the `kodim23` and `wikipedia_008` images of `qoi_test_images` as PNG, and the same pixels written by the script as baseline and progressive JPEG (quality `90`, `4:2:0`), lossless and lossy WebP (quality `80`), GIF and QOI; and, for the small-image path, the `32 x 32` basic files of `PngSuite` decoded `1,000` times each. Floor: every decode row, PNG encode at level `1` against Pillow's `compress_level=1`, and QOI encode against the `qoi` module, reaches at least `0.15x` the reference. Premultiply-and-swizzle to `Bgra8Premul` and a `Mitchell` reduction by `2` are timed and reported without a floor. The floor is set to catch a decoder that has lost its fast path (a bit-at-a-time Huffman or inflate loop runs near `0.03x` of these SIMD references), not to rank against tuned C; the measured ratios are recorded in `README.md`, and the floor for a row is raised to half its measured ratio once that is known. |

---

## 7. Live-Verified Phase-0 Seed (`src/seed/npkimg_seed.npk`)

The following Phase-0 seed was compiled and verified live against `npkc` (`--extra-picky=no-wildx`, `37` obligation rows emitted, static zero-libc ELFs at `-O0` and `-O2` both exiting `0`) and NIKOS-clean (`ikos-analyzer` with `var-pack-dbm-congruence`: **`70` checks: `50` ok, `20` unreachable, `0` errors, `0` warnings**). This covers the calls the harness makes with fixed arguments, not every input, and NIKOS does not model Nitpick traps such as `IntOverflow`; discharge `npkc --obligations` for those.

```nitpick
// Phase-0 Executable Seed & NIKOS Formal Soundness Harness for npkimg (shaglama/npkimg).
mod:npkimg_seed;

#[derive(Copy)] pub struct:ImageId   = { int64:i; };
#[derive(Copy)] pub struct:AtlasId   = { int64:i; };
#[derive(Copy)] pub struct:PaletteId = { int64:i; };

pub fixed ImageId:NO_IMAGE     = ImageId{ i: 0i64 };
pub fixed AtlasId:NO_ATLAS     = AtlasId{ i: 0i64 };
pub fixed PaletteId:NO_PALETTE = PaletteId{ i: 0i64 };

#[derive(Copy)]
pub struct:ImageLimits = {
    int64:max_width;
    int64:max_height;
    int64:max_pixels;
    int64:max_alloc_bytes;
    int64:max_anim_frames;
    int64:max_ticks;
};

pub func:check_image_dims = bool(int64:w, int64:h, int64:bpp, ImageLimits:lim) pure never fails {
    if ((w <= 0i64) || (h <= 0i64) || (bpp <= 0i64) || (bpp > 16i64)) { pass false; }
    if ((lim.max_width <= 0i64) || (lim.max_height <= 0i64)) { pass false; }
    if ((w > lim.max_width) || (h > lim.max_height)) { pass false; }
    if ((w > 268435456i64) || (h > 268435456i64)) { pass false; }
    int64:pixels = w * h;
    if ((lim.max_pixels <= 0i64) || (pixels > lim.max_pixels)) { pass false; }
    int64:bytes = pixels * bpp;
    if ((lim.max_alloc_bytes <= 0i64) || (bytes > lim.max_alloc_bytes)) { pass false; }
    pass true;
};

// Exact W3C PNG Third Edition Paeth predictor (`p = a + b - c`, tie-break `pa <= pb && pa <= pc -> a`, else `pb <= pc -> b`, else `c`).
pub func:paeth_predict = uint8(uint8:a_u8, uint8:b_u8, uint8:c_u8) pure never fails {
    int64:a = a_u8 => int64;
    int64:b = b_u8 => int64;
    int64:c = c_u8 => int64;
    int64:p = (a + b) - c;
    int64:da = p - a;
    int64:db = p - b;
    int64:dc = p - c;
    int64:pa = is (da < 0i64) : (0i64 - da) : da;
    int64:pb = is (db < 0i64) : (0i64 - db) : db;
    int64:pc = is (dc < 0i64) : (0i64 - dc) : dc;
    if ((pa <= pb) && (pa <= pc)) { pass a_u8; }
    if (pb <= pc) { pass b_u8; }
    pass c_u8;
};

// QOI v1.0 running 64-slot index hash: `(r*3 + g*5 + b*7 + a*11) % 64`.
pub func:qoi_color_hash = int64(uint8:r, uint8:g, uint8:b, uint8:a) pure never fails {
    int64:ri = r => int64;
    int64:gi = g => int64;
    int64:bi = b => int64;
    int64:ai = a => int64;
    int64:sum = (ri * 3i64) + (gi * 5i64) + (bi * 7i64) + (ai * 11i64);
    pass (sum & 63i64);
};

// Exact rounding premultiplication `round(c * a / 255)` via `t = c*a + 128; (t + (t >> 8)) >> 8`, exact for every c*a in [0, 65025].
pub func:premul_u8 = uint8(uint8:c, uint8:a) pure never fails {
    uint64:prod = ((c => uint64) * (a => uint64)) + 128u64;
    uint64:res = (prod + (prod >> 8u64)) >> 8u64;
    pass (res =>! uint8);
};

pub func:nikos_proof_harness = int32() never fails {
    ImageLimits:lim = ImageLimits{
        max_width: 16384i64,
        max_height: 16384i64,
        max_pixels: 67108864i64,
        max_alloc_bytes: 536870912i64,
        max_anim_frames: 4096i64,
        max_ticks: 50000000i64
    };
    if (!(raw check_image_dims(1920i64, 1080i64, 4i64, lim))) { pass 1i32; }
    if (raw check_image_dims(65535i64, 65535i64, 4i64, lim)) { pass 2i32; }
    if ((raw paeth_predict(10u8, 20u8, 15u8)) != 15u8) { pass 3i32; }
    int64:qh = raw qoi_color_hash(255u8, 128u8, 64u8, 255u8);
    if ((qh < 0i64) || (qh >= 64i64)) { pass 4i32; }
    if ((raw premul_u8(200u8, 255u8)) != 200u8) { pass 5i32; }
    if ((raw premul_u8(200u8, 0u8)) != 0u8) { pass 6i32; }
    pass 0i32;
};

func:main = int32(cstring[]:argv) {
    if (argv.len < 0i64) { exit 2i32; }
    exit (raw nikos_proof_harness());
};

// Exit codes: nitpick-libs/PLAYBOOK.md section 3 (DriverLeak = 103 is this stack's own; the PLAYBOOK assigns none).
func:failsafe = int32(Error:e) {
    pick (e) {
        (OutOfBounds)       { exit 94i32; },
        (IntOverflow)       { exit 93i32; },
        (DivByZero)         { exit 97i32; },
        (DivOverflow)       { exit 98i32; },
        (ShiftRange)        { exit 115i32; },
        (LimitViolated)     { exit 109i32; },
        (DecreasesViolated) { exit 108i32; },
        (HeapOom)           { exit 92i32; },
        (HeapBadRequest)    { exit 91i32; },
        (StackExhausted)    { exit 106i32; },
        (MachineFault)      { exit 107i32; },
        (Unreachable)       { exit 95i32; },
        (WildLeak)          { exit 96i32; },
        (DriverLeak)        { exit 103i32; },
        (*)                 { exit 99i32; }
    }
    exit 9i32;
};
```

---

## 8. Primary Standards & Reference Citations

- **W3C PNG Third Edition (Recommendation, 24 June 2025)**: [https://www.w3.org/TR/png-3/](https://www.w3.org/TR/png-3/) & [PngSuite](http://www.schaik.com/pngsuite/)
- **IETF RFC 9649 — WebP Image Format (November 2024)**: [https://www.rfc-editor.org/info/rfc9649/](https://www.rfc-editor.org/info/rfc9649/)
- **QOI — The Quite OK Image Format Specification v1.0**: [https://qoiformat.org/qoi-specification.pdf](https://qoiformat.org/qoi-specification.pdf) & [QOI Benchmark](https://qoiformat.org/benchmark/)
- **ITU-T T.81 | ISO/IEC 10918-1 (JPEG) & `libjpeg-turbo` `jidctint.c`**: [https://www.w3.org/Graphics/JPEG/itu-t81.pdf](https://www.w3.org/Graphics/JPEG/itu-t81.pdf) & [https://github.com/libjpeg-turbo/libjpeg-turbo/blob/main/src/jidctint.c](https://github.com/libjpeg-turbo/libjpeg-turbo/blob/main/src/jidctint.c)
- **CVE Advisories Mitigated by Design**: [CVE-2023-4863 (`libwebp`)](https://www.veracode.com/blog/resolving-webp-zero-day-vulnerability-cve-2023-4863/), [GHSA-7wv6-48j4-hj3g / CVE-2025-65018 (`libpng`)](https://github.com/pnggroup/libpng/security/advisories/GHSA-7wv6-48j4-hj3g), [CVE-2021-42716 (`stb_image`)](https://bugzilla.redhat.com/show_bug.cgi?id=CVE-2021-42716), [CVE-2026-5185 (`stb_image` GIF)](https://www.sentinelone.com/vulnerability-database/cve-2026-5185/), [CVE-2025-31344 (`giflib`)](https://nvd.nist.gov/vuln/detail/CVE-2025-31344)
