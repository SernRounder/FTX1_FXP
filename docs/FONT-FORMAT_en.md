# FTX1 Paged Font Format

`FONT.FXF` is an FTX1 bitmap-font file. The name is retained for compatibility with SD-card filenames; the contents are no longer the legacy FXF1 atlas. All integers are little-endian, and offsets are relative to the start of the FTX1 file.

## File layout

The file contains a 64-byte header, a shared code-point range table, size records for each raster size, a page directory for each size, and the page data.

| Header offset | Type | Meaning |
|---:|---|---|
| 0 | `char[4]` | `FTX1` |
| 4 | `u16` | Format version; currently 1 |
| 6 | `u16` | Header size, 64 |
| 8 | `u32` | Flags; currently zero |
| 12 | `u32` | Maximum supported code point, `0x10FFFF` |
| 16 | `u32` | Complete file size |
| 20 | `u32` | Glyph count |
| 24 | `u32` | Number of range records |
| 28 | `u16` | Number of size records (1–4) |
| 30 | `u16` | Glyphs per page; 32 in the generated system font |
| 32 | `u32` | Range-table offset (64) |
| 36 | `u32` | Size-table offset |
| 40 | `u32` | Index byte count, excluding the file header |
| 44 | `u32` | IEEE CRC32 of all index data |
| 48 | `u32` | First page-data offset (`64 + index_bytes`) |
| 52–59 | `u32[2]` | Reserved; must be zero |
| 60 | `u32` | Header IEEE CRC32, calculated with this field zeroed |

Each packed range record is 10 bytes (`<IHI`): starting code point (`u32`), contiguous length (`u16`), and first glyph index (`u32`). Ranges are ordered and non-overlapping, and glyph indices are contiguous. Lookup binary-searches the range starts, then adds the code-point delta to the first index. A range can contain at most 65,535 code points; code points may be in the BMP or supplementary planes through U+10FFFF.

Each 16-byte size record is `<HHIII`: nominal pixel size, line height, glyph count, page count, and page-directory offset. The system font uses nominal sizes 14 and 18, rasterized at 13 and 16 pixels, respectively. The page count for both system and supplemental fonts must equal `ceil(glyph_count / 32)`.

Each 8-byte page record is `<IHH`: page-data file offset, encoded length, and decoded length. If bit 15 of the encoded length is 1, data is stored raw and the remaining 15 bits give the payload length; otherwise it uses FTX1 PackBits-style RLE. Each page begins with the IEEE CRC32 of its decoded contents. A decoded page starts with `u16 glyph_count, u16 zero`, followed by one 8-byte `<BBbbBBH` record per glyph: bitmap width/height, signed x/y bearing, advance, flags (zero), and bitmap offset into this page's decoded data. Bitmap rows use 4-bit alpha with the high nibble first; row stride is `ceil(width / 2)` bytes.

The decoder rejects unsupported flags, invalid header or index CRCs, truncated or overlapping index/data ranges, out-of-bounds offsets, inconsistent sequence counts, oversized pages, malformed RLE, bad page CRCs, and invalid glyph offsets. The app container also computes an outer CRC32 over supplemental FTX1 data.

## System font and plugin fonts

The default system character set includes 6,763 GB2312 level-1/level-2 Chinese characters, full-width punctuation, ASCII, Latin-1, Greek, Cyrillic, and common technical symbols (including `≥ ≤ ± ° µ Ω → ←`). During build, the generator also collects visible characters from `apps/**/*.c`, `apps/**/*.h`, `impl/fsx.c`, `impl/fsx_strings.h`, About text, and plugin manifests. Before rasterization, it uses `fontTools` to read each font's Unicode cmap and selects the first font that actually contains each glyph, in this order: Noto Sans CJK SC, Noto Sans Regular, then DejaVu Sans (if installed). If a character in a source file has no glyph, the build reports the code point and source file and fails. A character that belongs only to the default character set but is missing from all fonts is omitted and counted in the build log; `.notdef` is not considered coverage. `fontTools` is therefore required to build the font.

`tools/make_ftx1font.py` generates this format and supports `--charset gbk`, `--charset gb18030-bmp`, `--charset-file FILE`, and `--subset` (a source-character subset for debugging only). Larger character sets may be stored on the SD card without changing the runtime format. The file uses a shared code-point index and permits up to four independent page sizes.

An FXV3 format-2 app may append an optional FTX1 font. Header offsets 232, 236, 240, and 244 hold its file offset, length, CRC32, and reserved flags. At runtime, the module mounts the data segment and releases its index/cache references when the app returns. V1 FXA plugins cannot carry supplemental fonts; only V3 format-2 apps support them.

Glyph lookup order is: app supplemental font, system FTX1, built-in ASCII, then a box showing the missing Unicode code point in hexadecimal. If the font file is missing or invalid, the desktop still has built-in ASCII and missing-code-point boxes.

## Memory and I/O behavior

The B1 font workspace is fixed at 64 KiB: system/supplemental font indices (40,220 B for the default font), 2,752 B of metadata for up to 160 cached glyphs, 256 hash buckets, and 22,564 B of glyph bitmap storage. A 256-byte RLE stream buffer lives on the module stack. Mounting loads the indices and keeps the font file open. On a cache miss, the runtime streams an entire page, verifies its CRC, and decodes it, but retains only the requested glyph. Glyphs are evicted individually using least-recently-used ordering. As a result, about 150 distinct glyphs can stay resident on screen, and redraw does not require further SD reads.

Font reads from the SD card pause only while SWAP background I/O is active (`anim_io_mode != 0`) or the card is unmounted. Desktop redraw, app entry animation, and running apps can read glyphs. If a glyph exists but cannot be read at that moment, it is skipped for that frame; a box labeled with the code point is shown only when the font truly lacks that code point. On first entry to the desktop, the platform preloads glyphs needed for app names, the status bar, and the About page.

`FSX.ftx1sys` stays resident for the desktop session, so the platform API, V1 plugins using that API, and V3 apps share one font service and cache.

The runtime registers the bitmap renderer as backend 1 and reserves a registration interface for a future TrueType backend. This release does not implement TrueType parsing or rasterization.
