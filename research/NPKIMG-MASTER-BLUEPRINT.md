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
   - **Memory Lifetimes**: Never store scope-bound `alist` or `ahash` handles inside persistent structs (they auto-free on function return!). All persistent buffers live inside `ImgSession`'s flat geometric `uint8[]` / `uint32[]` / `int64[]` arenas referenced by `int64`-backed handles (`slot 0 = NO_*`). Never place `defer { dalloc(ptr); }` inside a factory function returning `ptr`.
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
├── scripts/
│   ├── build.sh                         # Out-of-tree --extra-picky=no-wildx static builder
│   ├── verify_seed.sh                   # Phase-0 seed + -O0/-O2 parity + NIKOS SAFE gate
│   └── verify_nikos.sh                  # Full library NIKOS + obligation verifier
├── src/
│   ├── contracts/
│   │   ├── handles.npk                  # PORT-IMG-01: ImageId, FrameId, AtlasId, PaletteId, IccId
│   │   ├── pixel_types.npk              # PORT-IMG-02: PixelFormat, ColorSpace, CicpTag, AlphaMode, ImageLimits, TickBudget
│   │   ├── errors.npk                   # PORT-IMG-02: ImgStatus, ImgDiag, ImgHeaderInfo
│   │   └── compress_port.npk            # PORT-IMG-03: Streaming Deflate/Zlib, CRC-32, Adler-32 adapter to npkcompress
│   ├── session/
│   │   ├── img_session.npk              # Single ImgSession arena container + quota accounting
│   │   └── byte_cursor.npk              # Bounds-checked BE/LE Cursor & MSB/LSB BitReader
│   ├── color/
│   │   ├── srgb_lut.npk                 # PORT-IMG-04: Exact 256-entry sRGB8->Q16.16 LUT & Q16.16->sRGB8 binary/piecewise table
│   │   ├── premul_swizzle.npk           # PORT-IMG-04: Exact premul/unpremul, RGBA<->BGRA SIMD swizzle, 16->8 triangular dither
│   │   └── cicp_ycbcr.npk               # PORT-IMG-04: ITU-T H.273 cICP tags, BT.601/BT.709/BT.2020 integer YCbCr/CMYK/YCCK -> RGB
│   ├── codecs/
│   │   ├── probe.npk                    # Magic-byte format sniffer & non-allocating header inspector
│   │   ├── netpbm_tga.npk               # PORT-IMG-05: PBM/PGM(8 & 16-bit)/PPM/PAM & TGA (raw + bounded RLE) baseline codecs
│   │   ├── qoi.npk                      # PORT-IMG-05: QOI v1.0 lossless decoder & encoder (exact end-marker & run-62 rules)
│   │   ├── bmp_ico_cur.npk              # PORT-IMG-06: BMP (CORE/INFO/V4/V5, BITFIELDS, bounded RLE4/8) + ICO/CUR + cursor hotspot
│   │   ├── png_filters.npk              # PORT-IMG-07: Sub/Up/Avg/Paeth unfiltering & heuristic encoding filters + Adam7 geometry
│   │   ├── png_apng.npk                 # PORT-IMG-07: W3C PNG 3rd Ed (2025-06-24) decoder/encoder + cICP/tRNS/eXIf + APNG acTL/fcTL/fdAT
│   │   ├── gif.npk                      # PORT-IMG-08: GIF87a/89a streaming LZW (4096-entry deferred-clear safe) + GCE frame compositor
│   │   ├── jpeg_huff_idct.npk           # PORT-IMG-09: DHT canonical validator, integer 12-mul Loeffler IDCT, restart markers
│   │   ├── jpeg_exif.npk                # PORT-IMG-09: Baseline SOF0 + Progressive SOF2 decoder + cycle-safe Exif orientation (1..8)
│   │   ├── webp_vp8l.npk                # PORT-IMG-10: RFC 9649 VP8L lossless (CVE-2023-4863-proof 2-level prefix tables, 4 transforms, 120-dist LZ77)
│   │   └── webp_vp8_riff.npk            # PORT-IMG-10: RFC 9649 RIFF/VP8X/ALPH/ANIM/ANMF container + VP8 lossy intra-frame boolean/loop-filter decoder
│   ├── ops/
│   │   ├── resample.npk                 # PORT-IMG-11: Separable Q16.16 linear-light Box/Bilinear/Mitchell-Netravali/Lanczos-3 + mipmaps
│   │   ├── transform_blit.npk           # PORT-IMG-11: Exif 1..8 lossless dihedral flips/rotations, sub-rect crop, Porter-Duff OVER compositor
│   │   └── atlas_packer.npk             # PORT-IMG-12: Deterministic Shelf + Guillotine rectangle packer with 1-px extrusion border
│   ├── api/
│   │   └── npkimg_api.npk               # PORT-IMG-12: Unified public facade for npkgui & npktext-shape (CBDT/CBLC/sbix strike helper)
│   ├── seed/
│   │   └── npkimg_seed.npk                 # Phase-0 executable contract & NIKOS proof harness
│   └── bin/
│       └── npkimg_cli.npk               # Standalone inspect / transcode / hash / benchmark CLI for differential testing
└── tests/
    ├── check_npkimg_plan.py             # Plan/contract parity checker
    ├── differential_oracle.py           # 0-ULP lossless & <=1..3 lossy oracle vs Pillow 13+, libpng 1.6.59+, libwebp 1.3.2+, djpeg
    └── cve_bomb_regression.py           # Regression generator for CVE-2023-4863, CVE-2025-65018, CVE-2021-42716, CVE-2026-5185 & bombs
```

### 3.2 Frozen 12-Port Contract Table (`PORT-IMG-01..12`)

| Port ID | Subsystem Boundary | Owner WP | Contract Surface (`src/` Path) | Downstream Consumers |
| :--- | :--- | :--- | :--- | :--- |
| `PORT-IMG-01` | Core `int64` Handles (`0i64 = NO_*`) & `ImgSession` Arena Quotas | `WP-01` | `src/contracts/handles.npk`, `src/session/img_session.npk` | All `npkimg` tracks, `npkgui` |
| `PORT-IMG-02` | `PixelFormat`, `ColorSpace`, `CicpTag`, `ImageLimits`, `TickBudget`, `ImgStatus`, `ByteCursor` | `WP-02` | `src/contracts/pixel_types.npk`, `src/contracts/errors.npk`, `src/session/byte_cursor.npk` | All `npkimg` tracks, `npkgui`, `npktext-shape` |
| `PORT-IMG-03` | `npkcompress` Streaming Adapter (`ZlibDecoder`, `DeflateEncoder`, `crc32_ieee`, `adler32`) | `WP-03` | `src/contracts/compress_port.npk` | PNG/APNG (`WP-12..14`), `npkcompress` integration |
| `PORT-IMG-04` | Zero-Float `sRGB <-> Q16.16 Linear` LUTs, Premul/Unpremul, `RGBA<->BGRA` SIMD, `cICP`/YCbCr | `WP-06` | `src/color/{srgb_lut,premul_swizzle,cicp_ycbcr}.npk` | All codecs, Resampler, `npkgui` |
| `PORT-IMG-05` | Baseline Uncompressed/Fast Codecs (`Netpbm` 8/16-bit, `TGA`, `QOI` v1.0 Dec/Enc) | `WP-09` | `src/codecs/{netpbm_tga,qoi}.npk` | Differential oracle, `npkgui` fast asset cache |
| `PORT-IMG-06` | Windows/Desktop Icons & Cursors (`BMP` CORE..V5, `ICO`, `CUR` + hotspot `(x_hot, y_hot)`) | `WP-11` | `src/codecs/bmp_ico_cur.npk` | `npkgui` window icons & mouse cursors |
| `PORT-IMG-07` | **W3C PNG Third Edition** (`IHDR`..`cICP`/`eXIf` + Adam7 + SIMD Unfilter + APNG + PNG Encoder) | `WP-14` | `src/codecs/{png_filters,png_apng}.npk` | `npkgui`, `npktext-shape` (`CBDT`/`CBLC`, `sbix`) |
| `PORT-IMG-08` | `GIF87a`/`89a` Streaming 12-Bit LZW & Multi-Frame Disposal Compositor | `WP-16` | `src/codecs/gif.npk` | `npkgui` animated media |
| `PORT-IMG-09` | `JPEG` (`ITU-T T.81` Baseline `SOF0` + Progressive `SOF2` + Integer Loeffler IDCT + Cycle-Safe Exif) | `WP-19` | `src/codecs/{jpeg_huff_idct,jpeg_exif}.npk` | `npkgui`, `npktext-shape` (`sbix` JPEG strikes) |
| `PORT-IMG-10` | **RFC 9649 `WebP`** (`RIFF`/`VP8X`/`ALPH`/`ANIM` + `VP8L` Lossless + `VP8` Lossy Intra-Frame) | `WP-22` | `src/codecs/{webp_vp8l,webp_vp8_riff}.npk` | `npkgui` modern web/UI assets |
| `PORT-IMG-11` | Linear-Light Fixed-Point Resampler (`Box`/`Bilinear`/`Mitchell`/`Lanczos3`), Exif Orient, Porter-Duff Blit | `WP-24` | `src/ops/{resample,transform_blit}.npk` | `npkgui` HiDPI scaling (`1.25x`/`1.5x`/`2.0x`) |
| `PORT-IMG-12` | Deterministic Shelf + Guillotine Texture Atlas Packer (`AtlasPacker`) & Unified Public Facade | `WP-26` | `src/ops/atlas_packer.npk`, `src/api/npkimg_api.npk` | `npkgui` renderer, `npktext-shape` glyph cache |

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
    RgbaQ16Linear;   // 16 B/px: 4 x int32 Q16.16 [0..65536] deterministic linear-light working format!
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
    int32:stride_bytes;     // Validated `>= width * bytes_per_pixel`, 16-byte SIMD aligned in arena
    PixelFormat:format;
    CicpTag:cicp;
    uint8:exif_orientation; // 1..8 (1 = top-left canonical)
    int16:hotspot_x;        // Populated for CUR cursors (0 otherwise)
    int16:hotspot_y;
    int64:arena_byte_off;   // Offset into ImgSession.pixel_arena
    int64:arena_byte_len;
};
```

- **Overflow-Proof Allocation Firewall (`check_image_dims`)**: Before *any* buffer reservation, `w`, `h`, and `bpp` are validated in `int64` with explicit `w <= 268435456i64` (`2^28`) and `h <= 268435456i64` upper caps so `pixels = w * h` (`<= 2^56`) and `bytes = aligned_stride * h` **provably cannot overflow signed `int64`** (discharged automatically by Z3/`npkprove` and proven `SAFE` by NIKOS in our Phase-0 seed).
- **Default `ImageLimits` Profile (`DEFAULT_GUI_IMAGE_LIMITS`)**:
  - `max_width = 16384i64`, `max_height = 16384i64`, `max_pixels = 67108864i64` (64 MP), `max_alloc_bytes = 268435456i64` (256 MiB total session ceiling), `max_anim_frames = 1024i64`, `max_ticks = 50000000i64`.
  - Thumbnail/Icon fast-reject profile (`ICON_IMAGE_LIMITS` for `CBDT`/`sbix`/`ICO`): `max_width = 1024i64`, `max_height = 1024i64`, `max_pixels = 1048576i64`, `max_alloc_bytes = 16777216i64` (16 MiB).

### 4.2 `npkcompress` Boundary Contract (`PORT-IMG-03`)

To avoid circular repository dependencies or blocking parallel development while `shaglama/npkcompress` (`e934f11`) is built:
- `src/contracts/compress_port.npk` defines a minimal, streaming bounded-output `ZlibStreamState` / `DeflateSink` contract plus `crc32_ieee(uint8[]:data, uint32:seed)` and `adler32_step(uint8[]:data, uint32:seed)`:
  - **Crucial Anti-Bomb Contract**: `zlib_decompress_bounded(ZlibStreamState:st, uint8[]:src, uint8[]:dst, int64:max_out_bytes, TickBudget:tb)` **never** allocates an unbounded output vector. The caller (`npkimg`) passes a pre-allocated scanline ring buffer (for PNG `IDAT`/`fdAT`, exactly `prev_row + curr_row = 2 * (row_bytes + 1)`) or capped ancillary buffer (`<= 4 MiB` for `iCCP`, `<= 1 MiB` for `eXIf`/`zTXt`/`iTXt`). If the stream produces `1` byte more than `IHDR` declares—or ends `1` byte short—decoding fails cleanly with `ImgStatus.ErrCompressedSizeMismatch`.
  - During `Stage 0..2`, `compress_port.npk` ships a self-contained `< 450`-LOC RFC 1950/1951 stored + fixed/dynamic Huffman `inflate` seed (and stored/fixed `deflate` for PNG export) so `npkimg` compiles and passes `PngSuite` standalone; when `npkcompress` tags `v0.1.0`, `nitpick.toml` swaps the backend behind `PORT-IMG-03` with zero changes to `src/codecs/*`.

### 4.3 Zero-Float Color Management & Linear-Light Premultiplication (`PORT-IMG-04`)

1. **Exact `sRGB8 <-> Q16.16 Linear` LUTs (`src/color/srgb_lut.npk`)**:
   - `SRGB8_TO_LINEAR_Q16: fixed uint32[256]`: Precomputed offline from IEC 61966-2-1 (`c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055)^2.4`, scaled to `[0, 65536]` with round-to-nearest-even; `0 -> 0`, `255 -> 65536`). Lookup is `1` bounds-proved array read (`0` branches, `0` floats).
   - `linear_q16_to_srgb8(uint32:lin_q16) -> uint8`: Uses a 1025-entry coarse table `(lin_q16 >> 6)` + linear interpolation or 8-step branchless binary search over the 255 exact midpoint thresholds `LINEAR_TO_SRGB8_THRESHOLDS: fixed uint32[255]`, guaranteeing **100% round-trip identity** (`linear_q16_to_srgb8(SRGB8_TO_LINEAR_Q16[v]) == v` for all `v in 0..255`!).
2. **Physically Correct Linear-Light Premultiplication**:
   - Alpha `a` is **always linear** (`a_q16 = ((a => uint32) * 65793u32 + 128u32) >> 8u32`, mapping `0 -> 0`, `255 -> 65536` exact).
   - To premultiply `(r_srgb, g_srgb, b_srgb, a)` for `npkgui` linear blending:
     `r_lin_premul = (SRGB8_TO_LINEAR_Q16[r_srgb] * (a => uint32) + 127u32) / 255u32`.
   - For fast 8-bit `Rgba8Premul` / `Bgra8Premul` surfaces, the stack-wide form is the encoded-byte `premul_u8` below; also provide `AlphaMode.LinearPremulSrgb8` for callers outside the GUI path (convert `sRGB8 -> LinearQ16`, multiply by `a/255`, re-encode `LinearQ16 -> sRGB8` or keep linear per surface descriptor). Exact encoded-space `premul_u8(c, a) = ((c*a + 128) + ((c*a + 128) >> 8)) >> 8` (required for Porter-Duff parity with APNG/WebP `ANMF` canvas blending specs!).
3. **16-Bit -> 8-Bit Deterministic Triangular Dither**:
   - When down-converting `Rgba16Unorm` or `RgbaQ16Linear` to 8-bit `Rgba8Srgb`, apply a deterministic spatial 4x4 Bayer / 2-sample IGN triangular dither *after* applying the sRGB OETF to eliminate banding in subtle UI gradients.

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
  - **`BI_BITFIELDS` (`compression == 3` or `6`)**: Restricted to `16`-bpp and `32`-bpp. Compute each mask's `(tzcnt, bit_width)` safely; scale `bit_width`-bit field to `0..255` via exact bit-replication; if alpha mask is `0x00000000` in 32-bpp `INFOHEADER`, set `alpha = 255`.
  - **`BI_RLE8` / `BI_RLE4`**: Strictly bound `(x, y)` cursor against `(width, height)` on every encoded run, absolute run (with 16-bit word pad!), end-of-line (`00 00`), end-of-bitmap (`00 01`), and delta escape (`00 02 dx dy`), charging `1` tick per output pixel so crafted delta jumps cannot exceed `width * height`.
- **`ICO` (`type == 1`) & `CUR` (`type == 2`)**:
  - Parse 6-byte `ICONDIR` + `count` 16-byte `ICONDIRENTRY` records (`width == 0 -> 256`, `height == 0 -> 256`; for `CUR`, `planes` and `bit_count` fields hold **`x_hot: uint16` and `y_hot: uint16`**!).
  - Validate `offset + size <= file.len` for every entry; reject overlapping payload attacks or `count > 256`.
  - Auto-dispatch each entry payload: if payload starts with `\x89PNG\r\n\x1a\n`, delegate directly to `PORT-IMG-07` (`png_apng.npk`); otherwise decode headerless DIB (noting DIB `height` in `ICO`/`CUR` is `2 * actual_height` covering XOR color bitmap + 1-bpp AND transparency mask!). Expose `select_best_icon(entries, target_px)` for `npkgui` HiDPI window icons.

#### C. W3C PNG Third Edition (`2025-06-24`) & APNG (`PORT-IMG-07`, `WP-12..14`)
- **Specification Baseline**: Conform to **W3C PNG Third Edition** (W3C Recommendation, 24 June 2025), which natively integrates **APNG** (`acTL`, `fcTL`, `fdAT`), **HDR CICP** (`cICP`, `mDCV`, `cLLI`), and **`eXIf`**.
- **Chunk Framing & Checksums**: Validate 8-byte signature `89 50 4E 47 0D 0A 1A 0A`. Every chunk `{ len: uint32, tag: uint32, data: uint8[len], crc: uint32 }` validates `len <= 2147483647u32` and `pos + 12 + len <= buf.len` in `int64`, checking IEEE CRC-32 over `tag || data`. Per PNG 3rd Ed, unknown or malformed *ancillary* chunks (`(tag_byte0 & 0x20) != 0`) log a non-fatal warning flag without aborting decode, whereas malformed *critical* chunks abort immediately.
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
  - For `Up` (`filter == 2`), vectorize 16 bytes/iter via `simd<uint8, 16>` wrapping byte addition. For `Sub`, `Average`, and `Paeth` with `bpp in {3, 4, 6, 8}`, process pixel-by-pixel (`bpp` stride) using integer SIMD/SWAR channel lanes with the exact tie-breaking Paeth predictor verified in our Phase-0 seed (`pa <= pb && pa <= pc -> a`, else `pb <= pc -> b`, else `c`).
- **Color & Metadata Chunks**:
  - `cICP` (4 bytes): Store `CicpTag` directly on `ImageSurface` (validating `matrix_coefficients == 0` per PNG 3rd Ed). Precedence hierarchy per PNG 3rd Ed: `cICP` > `iCCP` > `sRGB` > `gAMA`+`cHRM` > default sRGB.
  - `tRNS`: For color type `3`, populate alpha values `0..tRNS.len-1` in `palette[256]` (rejecting `tRNS.len > plte_count`). For color types `0` and `2`, match the exact 16-bit transparent key *before* bit-depth scaling!
  - `eXIf`: Expose the payload as raw bytes under a hard `1 MiB` cap, so Track C does not wait for Track D; the facade (`WP-26`) reads the orientation from it with the cycle-guarded TIFF IFD parser (`PORT-IMG-09`).
- **APNG Multi-Frame State Machine**:
  - Validate `acTL` (`num_frames >= 1 && num_frames <= lim.max_anim_frames`).
  - Maintain `canvas` and (only when at least one `fcTL` uses `APNG_DISPOSE_OP_PREVIOUS = 2`) `prev_canvas`, charging both to `lim.max_alloc_bytes`.
  - Every `fcTL` validates `x_offset + sub_w <= ihdr_width`, `y_offset + sub_h <= ihdr_height`, `sub_w > 0`, `sub_h > 0`, `dispose_op in {0,1,2}`, `blend_op in {0,1}`, and monotonic `sequence_number` across `fcTL` and `fdAT` chunks.

#### D. `GIF87a` / `GIF89a` (`PORT-IMG-08`, `WP-15..16`)
- **LZW Hardening**:
  - Validate `lzw_min_code_size in 2..8` (reject `0`, `1`, or `> 8` immediately!).
  - Fixed-size flat arena/struct dictionary of `4096` entries `{ uint16:prefix; uint8:suffix; uint16:len; }` + `4096`-byte decode stack (`0` recursion, `0` dynamic resizing).
  - **Deferred Clear Code Support**: When `next_code == 4096`, freeze dictionary insertions while keeping `code_size = 12` until the encoder emits `clear_code` (matching GIF89a encoders that defer `CLEAR` to maximize compression without overflowing slot `4096`).
  - **CVE-2026-5185 & CVE-2025-31344 Fixes**: Validate every Image Descriptor (`left + sub_w <= screen_w && top + sub_h <= screen_h`, or expand/clamp strictly per `ImageLimits` policy before allocating) and verify `color_idx < active_palette_len` on every output pixel. Support 4-pass GIF interlacing (`(start, step) = (0,8), (4,8), (2,4), (1,2)`).

#### E. `JPEG` (`ITU-T T.81` Baseline `SOF0` + Progressive `SOF2` + Exif, `PORT-IMG-09`, `WP-17..19`)
- **Markers & Framing**: Parse `SOI` (`FF D8`), `APP0` (`JFIF`), `APP1` (`Exif\0\0`), `APP14` (`Adobe` color transform `0`/`1`=YCbCr/`2`=YCCK), `DQT` (8-bit & 12/16-bit tables, validating `table_id <= 3` and **rejecting any zero quantizer entry `q[k] == 0`**), `DHT` (`class in {0,1}`, `id <= 3`, canonical Kraft-inequality prefix validation `sum 2^(16-L) <= 65536`), `DRI` (restart interval), `SOF0` (Baseline DCT), `SOF2` (Progressive DCT, `1..4` components, sampling factors `H_i, V_i in 1..4`, and `sum(H_i * V_i) <= 10` over the components of each interleaved scan, T.81 §B.2.3), `SOS`, `RST0..RST7`, `EOI` (`FF D9`). Explicitly return `ImgStatus.ErrUnsupportedJpegArithmeticOrLossless` on every other `SOFn` (`SOF1`, `SOF3`, `SOF5..SOF7`, `SOF9..SOF11`, `SOF13..SOF15`).
- **Progressive `SOF2` Bomb & OOB Hardening**:
  - Allocate MCU `int16[64]` coefficient blocks once in `ImgSession` (charged to `lim.max_alloc_bytes`).
  - Cap total `SOS` scans to `max_jpeg_scans = 64` (defeating 10,000-scan progressive CPU DoS bombs!).
  - Validate every scan header: `0 <= Ss <= Se <= 63`; if `Ss == 0` (DC scan), require `Se == 0`; if `Ss > 0` (AC scan), require `num_scan_components == 1`; require `Ah <= 13 && Al <= 13` and `(Ah == 0 || Ah - Al == 1)`.
  - Inside AC spectral/refinement loops, check `k <= Se` (`<= 63`) before indexing `UNZIGZAG[k]` (eliminating `stb_image` progressive `ac_coeff` OOB writes).
- **Bit-Exact Integer Loeffler 8x8 IDCT (`src/codecs/jpeg_huff_idct.npk`)**:
  - Implement IJG / `libjpeg-turbo` `jidctint.c` 12-multiply, 32-add 2-pass integer Loeffler IDCT (`CONST_BITS = 13`, `PASS1_BITS = 2`, exact constants `FIX_0_298631336 = 2446`, `FIX_0_390180644 = 3196`, `FIX_0_541196100 = 4433`, `FIX_0_765366865 = 6270`, `FIX_0_899976223 = 7373`, `FIX_1_175875602 = 9633`, `FIX_1_501321110 = 12299`, `FIX_1_847759065 = 15137`, `FIX_1_961570560 = 16069`, `FIX_2_053119869 = 16819`, `FIX_2_562915447 = 20995`, `FIX_3_072711026 = 25172`) using wrapping-free `int64` intermediates. Produces **identical bit-for-bit pixels** at `-O0` and `-O2` on every CPU!
- **Chroma Upsampling & BT.601 Full-Range Integer Conversion**:
  - Separable triangle (`[3, 1] / 4`) chroma upsampling for `4:2:0` (`2x2`), `4:2:2` (`2x1`), and `4:4:0` (`1x2`).
  - Exact integer BT.601 full-range `YCbCr -> RGB` (`Q16` fixed-point: `R = clamp8(Y + ((91881 * (Cr - 128) + 32768) >> 16))`, `G = clamp8(Y - ((22554 * (Cb - 128) + 46802 * (Cr - 128) + 32768) >> 16))`, `B = clamp8(Y + ((116130 * (Cb - 128) + 32768) >> 16))`).
- **Cycle-Safe Exif TIFF IFD Orientation Reader (`1..8`)**:
  - Supports both `"II"` (`0x4949`, little-endian) and `"MM"` (`0x4D4D`, big-endian) TIFF headers (`magic == 42`). Maintains an explicit `visited_ifds: int64[16]` array and caps total IFD entries inspected at `256`—making cyclic IFD pointer bombs terminate in `< 1` microsecond.

#### F. IETF RFC 9649 `WebP` (`VP8L` Lossless, `VP8` Lossy & `VP8X`/`ANIM`, `PORT-IMG-10`, `WP-20..22`)
- **Specification Baseline**: **IETF RFC 9649** (*WebP Image Format*, published November 2024).
- **CVE-2023-4863 Structural Elimination in `VP8L` Canonical Prefix Tables**:
  - RFC 9649 §3.7.2 restricts `VP8L` Huffman code lengths to `MAX_ALLOWED_CODE_LENGTH = 15`. `CVE-2023-4863` occurred because `libwebp` pre-allocated a fixed buffer (`FIXED_TABLE_SIZE = 630 * 3 + 410` for red/blue/alpha/distance, plus `654..2704` for green by color-cache size) for a group of 5 Huffman trees assuming worst-case valid Kraft trees, then failed to reject oversubscribed/incomplete code-length histograms or check remaining table capacity before `ReplicateValue()`.
  - In `npkimg`:
    1. **Strict Kraft Inequality Pre-Check**: For every non-trivial alphabet, compute `kraft_sum = sum_{sym: len[sym] > 0} (1 << (15 - len[sym]))`. Require **`kraft_sum == 32768`** (exact complete binary tree). The one exception is a single-leaf tree (RFC 9649 §3.7.2.1): exactly one non-zero length, coded by either the simple or the normal code-length code, is complete and consumes `0` bits per symbol. Any other incomplete (`< 32768`) or oversubscribed (`> 32768`) histogram is rejected *before* building lookup slots!
    2. **Exact Two-Pass Subtable Sizing + Slice Bounds**: Pass 1 computes the exact 2-level table slot count (`root_bits = 8` + sum of `1 << sub_bits` across `>8`-bit prefixes) and checks it against `VP8L_MAX_SINGLE_TREE_TABLE = 2704` (the worst case for the `2328`-symbol green alphabet with an 11-bit color cache) and `ImgSession` arena bounds; Pass 2 populates `uint32[]` entries through Nitpick's bounds-checked slice indexing (`0` raw unchecked pointer arithmetic!).
- **`VP8L` Pipeline (RFC 9649 §3)**:
  - Signature `0x2F`, 14-bit `width - 1` & `height - 1` (`1..16384`), `alpha_is_used`, `version == 0` (reject `version != 0`).
  - Decode up to 4 optional transforms (predictor `0..13` modes, cross-color `3.5` signed fixed-point `(t * c) >> 5`, subtract-green, color-indexing `<= 256` palette with `1/2/4/8`-bit pixel bundling), optional `1..11`-bit color cache (`hash = (argb *% 506832829u32) >> (32 - bits)`, multiplier `0x1E35A7BD`; plain `*` would trap), meta-prefix image, and LZ77 stream including the **exact 120-entry 2D spatial distance lut** (`dist = max(1, xi + yi * width)`), then invert transforms in reverse order.
- **`VP8` Lossy Intra-Frame & `RIFF`/`VP8X` Container**:
  - Parse `RIFF`/`WEBP` with 1-byte even-padding alignment, `VP8X` canvas (`(w) * (h) <= 2^32 - 1`), `ALPH` plane (uncompressed or `VP8L` green-channel compressed + None/Horizontal/Vertical/Gradient unfiltering), and `ANIM`/`ANMF` multi-frame composition (`FrameX * 2`, `FrameY * 2`).
  - Implement RFC 6386 intra-frame (`keyframe`) boolean arithmetic decoder (`bd_read`), 16x16 / 4x4 luma & 8x8 chroma intra prediction modes, Walsh-Hadamard (`WHT`) + exact 4x4 integer IDCT (`20091` / `35468` fixed-point), and normal/simple loop filter.

### 4.5 Resampling, Exif Dihedral Transforms & Texture Atlas Packing (`PORT-IMG-11..12`)

- **Linear-Light Separable Fixed-Point Resampler (`src/ops/resample.npk`)**:
  - Converts `Rgba8Srgb` -> premultiplied `RgbaQ16Linear` (`4 x int32` per pixel), runs horizontal pass -> vertical pass using precomputed `int32` `Q14` (`16384 = 1.0`) normalized kernel tap tables (every output pixel's tap weights are explicitly normalized so `sum_k w[k] == 16384`, preventing **Lanczos-3** DC ripple!), clamps `[0..65536]`, unpremultiplies or emits `Bgra8Premul` directly, and applies triangular dither back to 8-bit.
  - Pixel-center mapping: `src_pos = ((dst_i + 0.5) * src_len / dst_len) - 0.5` computed in `Q16.16` (`((2 * dst_i + 1) * src_len << 15) / dst_len - 32768`), preventing half-pixel top-left drift at `1.25x` / `1.5x` / `2.0x` GUI scale factors!
- **Deterministic Guillotine + Shelf Atlas Packer (`src/ops/atlas_packer.npk`)**:
  - Packs `npkgui` icons and `npktext-shape` color/rasterized glyph bitmaps into `AtlasPage` surfaces (e.g., `1024x1024` or `2048x2048` `Bgra8Premul` or `R8Unorm`).
  - Supports **Shelf Best-Height-Fit** for fast dynamic glyph streaming (`O(num_shelves)` per insert, `< 64` shelves) and **Guillotine Best-Area-Fit + Maximal-Rectangles** merge for static icon sheets.
  - Automatically reserves a **1-pixel border** around every packed sprite/glyph (either transparent `0` for glyphs or edge-extruded pixels for clamped icons) so GPU/SIMD bilinear sampling never bleeds neighbor texels!

---

## 5. Master Granular Execution Plan (`28` WPs, `12` Ports, `22` Acceptance Gates)

### 5.1 Execution Topologies: 6-Way Parallel Swarm OR Single-Writer Linear Duet

- **Stage 0 (`WP-00..WP-03`, Sequential)**: Build scripts, `ImgSession` arena, frozen `PORT-IMG-01..03` contracts, `npkcompress` adapter seed, and NIKOS-verified Phase-0 seed.
- **Stages 1–3 (`WP-04..WP-25`, 6 Zero-Collision Parallel Worker Tracks `A..F`)**:
  - **Track A (`src/color/*`)**: `WP-04..WP-06` (`PORT-IMG-04` sRGB/Linear LUTs, premul/SIMD swizzle, `cICP`/YCbCr).
  - **Track B (`src/codecs/{probe,netpbm_tga,qoi,bmp_ico_cur}.npk`)**: `WP-07..WP-11` (`PORT-IMG-05` & `PORT-IMG-06`). `WP-11` embeds PNG icons, so it starts only once Track C has delivered `PORT-IMG-07` (`WP-14`).
  - **Track C (`src/codecs/{png_filters,png_apng}.npk`)**: `WP-12..WP-14` (`PORT-IMG-07` W3C PNG 3rd Ed + APNG + PNG Encoder).
  - **Track D (`src/codecs/{gif,jpeg_huff_idct,jpeg_exif}.npk`)**: `WP-15..WP-19` (`PORT-IMG-08` GIF + `PORT-IMG-09` JPEG/Exif).
  - **Track E (`src/codecs/{webp_vp8l,webp_vp8_riff}.npk`)**: `WP-20..WP-22` (`PORT-IMG-10` RFC 9649 WebP).
  - **Track F (`src/ops/*`)**: `WP-23..WP-25` (`PORT-IMG-11` Resampler/Compositor + the Atlas Packer half of `PORT-IMG-12`).
- **Stage 4 (`WP-26..WP-27`, Convergence)**: Unified `npkimg_api.npk` (completes `PORT-IMG-12`) + `npkimg_cli.npk`, multi-oracle differential verification (`PngSuite`, QOI suite, WebP/JPEG corpora, CVE/bomb regression suite), and self-obligations + NIKOS `SAFE` signoff.

### 5.2 Master Work-Package Table (`WP-00..WP-27`)

| WP ID | Stage / Track | Model Tier | Owned Paths (Zero Collision) | Ports (`Consumes -> Provides`) | Granular Deliverable & Verification Gate |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `WP-00` | `Stage 0` | `TIER-S` | `nitpick.toml`, `scripts/build.sh`, `scripts/verify_seed.sh`, `scripts/verify_nikos.sh` | `NONE -> NONE` | Out-of-tree `npkc --extra-picky=no-wildx` static builder + SROA->`ikos-pp`->`ikos-analyzer` NIKOS script (`AT-IMG-01`). |
| `WP-01` | `Stage 0` | `TIER-M` | `src/contracts/handles.npk`, `src/session/img_session.npk` | `NONE -> PORT-IMG-01` | Frozen `int64` handles (`ImageId`, `FrameId`, `AtlasId`, `PaletteId`, `IccId`) + single `ImgSession` arena with `max_alloc_bytes` quota tracking (`AT-IMG-01`, `AT-IMG-02`). |
| `WP-02` | `Stage 0` | `TIER-M` | `src/contracts/pixel_types.npk`, `src/contracts/errors.npk`, `src/session/byte_cursor.npk`, `src/seed/npkimg_seed.npk` | `PORT-IMG-01 -> PORT-IMG-02` | `PixelFormat`, `CicpTag`, `ImageLimits`, `TickBudget`, `ImgStatus`, BE/LE `ByteCursor` & `BitReader`, and NIKOS-verified Phase-0 seed (`AT-IMG-01..03`). |
| `WP-03` | `Stage 0` | `TIER-H` | `src/contracts/compress_port.npk` | `PORT-IMG-01, PORT-IMG-02 -> PORT-IMG-03` | Bounded-output `ZlibStreamState` / RFC 1950+1951 `inflate` & fixed/stored `deflate` seed + IEEE `crc32` & `adler32` adapter ready for `npkcompress` cutover (`AT-IMG-04`). |
| `WP-04` | `Stage 1 / Track A` | `TIER-M` | `src/color/srgb_lut.npk` | `PORT-IMG-02 -> NONE` | Exact 256-entry `sRGB8 -> Q16.16 Linear` LUT + `Q16.16 -> sRGB8` threshold converter with 256/256 round-trip proof (`AT-IMG-05`). |
| `WP-05` | `Stage 1 / Track A` | `TIER-M` | `src/color/premul_swizzle.npk` | `PORT-IMG-01, PORT-IMG-02 -> NONE` | Linear & straight premul/unpremul, `simd<uint8, 16>` `RGBA<->BGRA` swizzle, and 16->8-bit deterministic triangular dither (`AT-IMG-05`). |
| `WP-06` | `Stage 1 / Track A` | `TIER-M` | `src/color/cicp_ycbcr.npk` | `PORT-IMG-01, PORT-IMG-02 -> PORT-IMG-04` | ITU-T H.273 `cICP` primaries/transfer metadata + integer `Q16` BT.601/BT.709/BT.2020 YCbCr, CMYK & YCCK -> RGB converters (`AT-IMG-05`). |
| `WP-07` | `Stage 1 / Track B` | `TIER-S` | `src/codecs/probe.npk` | `PORT-IMG-02 -> NONE` | Zero-allocation magic-byte format sniffer & fast header dimension inspector across all 11 supported formats (`AT-IMG-06`). |
| `WP-08` | `Stage 1 / Track B` | `TIER-M` | `src/codecs/netpbm_tga.npk` | `PORT-IMG-01, PORT-IMG-02 -> NONE` | `PBM`/`PGM`/`PPM`/`PAM` (8-bit & CVE-2021-42716-safe 16-bit `maxval`) + `TGA` raw & bounded-RLE decoder/encoder (`AT-IMG-06`). |
| `WP-09` | `Stage 1 / Track B` | `TIER-M` | `src/codecs/qoi.npk` | `PORT-IMG-01, PORT-IMG-02 -> PORT-IMG-05` | Bit-exact QOI v1.0 lossless decoder & encoder (`0x00*7 0x01` tail verification, no duplicate `QOI_OP_INDEX` rule) (`AT-IMG-07`). |
| `WP-10` | `Stage 1 / Track B` | `TIER-M` | `src/codecs/bmp_ico_cur.npk` (Part 1: BMP) | `PORT-IMG-01, PORT-IMG-02 -> NONE` | `BMP` (`CORE`/`INFO`/`V4`/`V5`), `INT32_MIN`-safe top-down height, 4B row padding, `BI_BITFIELDS` bit-replication, bounded `RLE4`/`RLE8` (`AT-IMG-08`). |
| `WP-11` | `Stage 2 / Track B` | `TIER-M` | `src/codecs/bmp_ico_cur.npk` (Part 2: ICO/CUR) | `PORT-IMG-01, PORT-IMG-02, PORT-IMG-07 -> PORT-IMG-06` | `ICO` & `CUR` multi-entry directory parser, `CUR` `(x_hot, y_hot)` hotspot extraction, DIB XOR+AND mask & PNG-in-ICO dispatch (`AT-IMG-08`). |
| `WP-12` | `Stage 1 / Track C` | `TIER-H` | `src/codecs/png_filters.npk` | `PORT-IMG-01, PORT-IMG-02 -> NONE` | PNG `None`/`Sub`/`Up`/`Avg`/`Paeth` SIMD/scalar unfiltering, min-sum-of-abs-diff encoder filter selector, and native-bit-depth Adam7 scatter (`AT-IMG-09`). |
| `WP-13` | `Stage 2 / Track C` | `TIER-H` | `src/codecs/png_apng.npk` (Part 1: PNG 3rd Ed) | `PORT-IMG-01..04 -> NONE` | W3C PNG 3rd Ed (`2025-06-24`) critical/ancillary parser (`IHDR`, `PLTE`, `tRNS`, `cICP`, `sRGB`, `gAMA`, `cHRM`, `iCCP`, `eXIf`, `pHYs`, `IDAT`, `IEND`) + lossless PNG encoder (`AT-IMG-09`, `AT-IMG-10`). |
| `WP-14` | `Stage 2 / Track C` | `TIER-H` | `src/codecs/png_apng.npk` (Part 2: APNG) | `PORT-IMG-01..04 -> PORT-IMG-07` | APNG `acTL`/`fcTL`/`fdAT` sequence-checked frame streamer & `NONE`/`BACKGROUND`/`PREVIOUS` + `SOURCE`/`OVER` compositor (`AT-IMG-11`). |
| `WP-15` | `Stage 1 / Track D` | `TIER-M` | `src/codecs/gif.npk` (Part 1: LZW) | `PORT-IMG-01, PORT-IMG-02 -> NONE` | Iterative 4096-entry variable-width (`2..12`-bit) GIF LZW decoder with sub-block framing & deferred-`CLEAR` safety (`AT-IMG-12`). A stand-in under the section 4.2 rule: once `npkcompress` delivers `PORT-CMP-07`, `gif.npk` calls that codec and this decoder is deleted. |
| `WP-16` | `Stage 2 / Track D` | `TIER-M` | `src/codecs/gif.npk` (Part 2: GIF87a/89a) | `PORT-IMG-01, PORT-IMG-02 -> PORT-IMG-08` | GIF87a/89a logical screen, global/local palettes, 4-pass interlace, GCE transparency & 4-mode frame disposal compositor (`AT-IMG-12`). |
| `WP-17` | `Stage 1 / Track D` | `TIER-H` | `src/codecs/jpeg_huff_idct.npk` | `PORT-IMG-01, PORT-IMG-02 -> NONE` | Canonical `DHT` Kraft validator, `FF 00` byte-stuffed entropy reader, `RST0..RST7` resync, and exact 12-mul integer Loeffler 8x8 IDCT (`AT-IMG-13`). |
| `WP-18` | `Stage 2 / Track D` | `TIER-H` | `src/codecs/jpeg_exif.npk` (Part 1: SOF0 + Exif) | `PORT-IMG-01, PORT-IMG-02, PORT-IMG-04 -> NONE` | Baseline `SOF0` (`4:4:4`, `4:2:2`, `4:2:0`, grayscale, CMYK/YCCK `APP14`) + `[3,1]/4` upsampler + cycle-guarded `II`/`MM` Exif orientation (`1..8`) (`AT-IMG-13`, `AT-IMG-14`). |
| `WP-19` | `Stage 2 / Track D` | `TIER-H` | `src/codecs/jpeg_exif.npk` (Part 2: SOF2 Progressive) | `PORT-IMG-01, PORT-IMG-02, PORT-IMG-04 -> PORT-IMG-09` | Progressive `SOF2` spectral selection (`Ss..Se`) & successive approximation (`Ah`, `Al`) with 64-scan DoS cap (`AT-IMG-14`). |
| `WP-20` | `Stage 2 / Track E` | `TIER-H` | `src/codecs/webp_vp8l.npk` | `PORT-IMG-01, PORT-IMG-02 -> NONE` | RFC 9649 `VP8L` lossless decoder: Kraft-checked 2-level prefix tables (**CVE-2023-4863** proof), 120-offset 2D LZ77, color cache, 4 inverse transforms (`AT-IMG-15`). |
| `WP-21` | `Stage 3 / Track E` | `TIER-H` | `src/codecs/webp_vp8_riff.npk` (Part 1: VP8 Intra) | `PORT-IMG-01, PORT-IMG-02, PORT-IMG-04 -> NONE` | RFC 6386 `VP8` keyframe boolean arithmetic decoder, 16x16/4x4/8x8 intra predictors, WHT + 4x4 integer IDCT, loop filter (`AT-IMG-16`). |
| `WP-22` | `Stage 3 / Track E` | `TIER-H` | `src/codecs/webp_vp8_riff.npk` (Part 2: VP8X/ALPH/ANIM) | `PORT-IMG-01, PORT-IMG-02, PORT-IMG-04 -> PORT-IMG-10` | RFC 9649 `RIFF`/`VP8X` extended container, `ALPH` plane unfiltering, `ANIM`/`ANMF` animated WebP compositor (`AT-IMG-15`, `AT-IMG-16`). |
| `WP-23` | `Stage 2 / Track F` | `TIER-H` | `src/ops/resample.npk` | `PORT-IMG-01, PORT-IMG-02, PORT-IMG-04 -> NONE` | Linear-light `RgbaQ16Linear` separable fixed-point (`Q14` normalized taps) resampler (`Box`, `Bilinear`, `Mitchell`, `Lanczos3`) + mipmap generator (`AT-IMG-17`). |
| `WP-24` | `Stage 2 / Track F` | `TIER-M` | `src/ops/transform_blit.npk` | `PORT-IMG-01, PORT-IMG-02, PORT-IMG-04 -> PORT-IMG-11` | Lossless Exif `1..8` dihedral orientation transforms, sub-rect crop, 9-slice GUI border blit, Porter-Duff `OVER` linear/premul compositor (`AT-IMG-18`). |
| `WP-25` | `Stage 2 / Track F` | `TIER-M` | `src/ops/atlas_packer.npk` | `PORT-IMG-01, PORT-IMG-02 -> NONE` | Deterministic Shelf Best-Height-Fit & Guillotine Maximal-Rectangles texture atlas packer (`AtlasPacker`) with 1-px bleed-guard extrusion (`AT-IMG-19`). |
| `WP-26` | `Stage 4` | `TIER-M` | `src/api/npkimg_api.npk`, `src/bin/npkimg_cli.npk` | `PORT-IMG-01..11 -> PORT-IMG-12` | Unified facade (`decode_auto`, `decode_into`, `decode_font_bitmap_strike` for `CBDT`/`sbix`, `encode_png`, `encode_qoi`) + standalone CLI (`AT-IMG-20`). |
| `WP-27` | `Stage 4` | `TIER-H` | `tests/check_npkimg_plan.py`, `tests/differential_oracle.py`, `tests/cve_bomb_regression.py` | `PORT-IMG-01..12 -> NONE` | Full differential oracle sweep (`PngSuite`, QOI benchmark, WebP, JPEG), CVE/bomb suite, `npkc --obligations` + NIKOS `SAFE` signoff (`AT-IMG-21`, `AT-IMG-22`). |

---

## 6. Machine-Checkable Acceptance Gates (`AT-IMG-01..22`)

| Gate ID | Stage | Concrete Pass / Fail Verification Criterion |
| :--- | :--- | :--- |
| `AT-IMG-01` | `Stage 0` | `scripts/verify_seed.sh` compiles `src/seed/npkimg_seed.npk` under `npkc --extra-picky=no-wildx` to zero-libc static ELFs with `-O0 == -O2` exit `0`. |
| `AT-IMG-02` | `Stage 0` | `ImgSession` arena quota enforces `max_alloc_bytes` across simultaneous surfaces/scratch buffers and rejects `65535 x 65535 x 4` with `0` heap allocations. |
| `AT-IMG-03` | `Stage 0` | NIKOS (`SROA -> ikos-pp -> ikos-analyzer`) proves `npk.npkimg_seed.nikos_proof_harness` `SAFE` (`0` unsafe checks, `0` warnings). |
| `AT-IMG-04` | `Stage 0` | `PORT-IMG-03` `crc32_ieee`, `adler32`, and bounded `inflate` match Python `zlib` 100% across RFC 1951 fixed/dynamic/stored vectors and reject 1-byte overruns. |
| `AT-IMG-05` | `Stage 1` | `sRGB8 -> LinearQ16 -> sRGB8` achieves `256/256` exact identity; `grep -E "float\|double"` on `src/color/*.ll` returns `0` floating-point instructions. |
| `AT-IMG-06` | `Stage 1` | `Netpbm` (8-bit & 16-bit `maxval=65535`) and `TGA` (raw & RLE) round-trip 0-ULP exact and safely reject CVE-2021-42716 16-bit truncation & RLE overruns. |
| `AT-IMG-07` | `Stage 1` | `QOI` decoder and encoder achieve 100% 0-ULP pixel parity and valid QOI wire output across the official QOI Benchmark Suite. |
| `AT-IMG-08` | `Stage 2` | `BMP` (`CORE`/`INFO`/`V4`/`V5`, `INT32_MIN` height test, `BI_BITFIELDS`, `RLE4`/`RLE8`), `ICO`, and `CUR` match Pillow 0-ULP and preserve exact `(x_hot, y_hot)`. |
| `AT-IMG-09` | `Stage 2` | **PngSuite Conformance**: `100%` of valid `PngSuite` files (`1/2/4/8/16`-bit, Adam7 `1x1..32x32`, filters `0..4`, split `IDAT`, `tRNS`) match `libpng` 1.6.59 **0-ULP exact**; `100%` of `x*` corrupted files return typed `Err*` with `0` traps/leaks. |
| `AT-IMG-10` | `Stage 2` | W3C PNG 3rd Ed `cICP` (BT.2020, Display-P3, PQ, HLG) tags parse accurately, and 16-bit interlaced PNG->8-bit decode passes CVE-2025-65018 regression cleanly. |
| `AT-IMG-11` | `Stage 2` | APNG multi-frame tests (`NONE`, `BACKGROUND`, `PREVIOUS` × `SOURCE`, `OVER`) match reference frame snapshots 0-ULP exact. |
| `AT-IMG-12` | `Stage 2` | GIF87a/89a corpus (including 4096-entry deferred-`CLEAR` streams, 4-pass interlace, and CVE-2026-5185 / CVE-2025-31344 OOB frames) passes 0-ULP on valid files and clean `Err*` on malformed inputs. |
| `AT-IMG-13` | `Stage 2` | Integer Loeffler IDCT matches IJG `jidctint.c` bit-for-bit (`0` difference between `-O0` and `-O2`) across 10,000 random quantized 8x8 blocks. |
| `AT-IMG-14` | `Stage 2` | Baseline (`SOF0`) & Progressive (`SOF2`) JPEG corpora match `djpeg -dct int` within `<= 1` chroma upsampling LSB; cyclic Exif IFD pointers terminate in `<= 16` hops. |
| `AT-IMG-15` | `Stage 3` | RFC 9649 `VP8L` lossless corpus matches `libwebp` 1.3.2+ **0-ULP exact**; **CVE-2023-4863** PoC malformed Huffman payload is rejected cleanly at Kraft pre-check. |
| `AT-IMG-16` | `Stage 3` | RFC 9649 `VP8` lossy + `VP8X` + `ALPH` + `ANIM`/`ANMF` corpus decodes within `<= 1` LSB of `libwebp` with `0` memory leaks. |
| `AT-IMG-17` | `Stage 3` | Linear-light resampler preserves mean luminance on 1-px checkerboard mipmaps within `<= 1%` of `0.5` linear (vs sRGB gamma darkening failure) and exhibits `0` half-pixel shift at `1.25x`/`1.5x`/`2.0x`. |
| `AT-IMG-18` | `Stage 3` | Exif orientations `1..8` compose with inverse transforms to exact identity; Porter-Duff `OVER` obeys associative premultiplied-alpha invariants. |
| `AT-IMG-19` | `Stage 3` | Shelf & Guillotine atlas packers pack `2,000` mixed icon/glyph rects (`8x8..128x128`) deterministically with `0` overlapping rects (including 1-px border) and `>= 82%` page occupancy. |
| `AT-IMG-20` | `Stage 4` | `decode_font_bitmap_strike` extracts and decodes real Noto Color Emoji (`CBDT`/`CBLC`) and Apple-format (`sbix`) PNG strikes directly into `AtlasPage` slots. |
| `AT-IMG-21` | `Stage 4` | `cve_bomb_regression.py` feeds 100+ crafted CVE/decompression/APNG/progressive-scan/IFD-cycle inputs + 100,000 mutated fuzz inputs: `0` crashes, `0` OOMs, `0` `TickBudget` hangs. |
| `AT-IMG-22` | `Stage 4` | Full `npkimg` codebase compiles `--extra-picky=no-wildx` with `0` floating-point instructions in core `.ll`, `0` NIKOS definite unsafe checks/warnings across public entry harnesses, and discharged `npkc --obligations`. |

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
