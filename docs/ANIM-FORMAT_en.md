# FTX-1 Animation Data Format

`.ftx1on` and `.ftx1off` are data-only files. The platform decodes RGB565 pixels and does not load or call code from an animation file. The entry animation is `FTX-1/APP/UI/ENTER.ftx1on`; the return animation is `FTX-1/APP/UI/EXIT.ftx1off`. If a file is missing, malformed, oversized, or has an invalid CRC, the animation is skipped without affecting the SWAP restore path.

All integers are little-endian. The current format version is 1. The file may be at most **786,432 bytes (768 KiB)**, matching the platform's 768 KiB B0 staging region. The player uses the existing 750 KiB B0 canvas for one decoded frame, a 4 KiB LZ4 history window, and a 512-byte input staging buffer on the FSX stack; it does not allocate a buffer equal to the full file size. The canvas is at most 800×480, the file may contain at most 512 frames, and the first frame must be a keyframe.

## File header: 64 bytes

| Offset | Size | Field | Meaning |
|---:|---:|---|---|
| 0 | 8 | magic | ASCII `FTX1ANIM` |
| 8 | 2 | version | `1` |
| 10 | 2 | header size | `64` |
| 12 | 2 | canvas width | 1–800 pixels |
| 14 | 2 | canvas height | 1–480 pixels |
| 16 | 2 | display X | Signed X coordinate on the 800×480 screen |
| 18 | 2 | display Y | Signed Y coordinate on the 800×480 screen |
| 20 | 2 | frame count | 1–512 |
| 22 | 2 | default frame delay | Default frame interval in ms; 1–60,000 |
| 24 | 2 | background RGB565 | Used to initialize the first-frame canvas |
| 26 | 1 | compression | `1` = RLE565, `2` = raw LZ4 block |
| 27 | 1 | flags | Must be zero in version 1 |
| 28 | 2 | frame-header size | `12` |
| 30 | 2 | reserved | Zero |
| 32 | 4 | payload size | Number of data bytes after this header |
| 36 | 4 | payload CRC32 | IEEE CRC-32 of all frame headers and frame data |
| 40 | 4 | header CRC32 | IEEE CRC-32 of bytes 0–39 |
| 44 | 20 | reserved | All zero |

The file length must equal `64 + payload_size` and must not exceed 768 KiB. Before drawing the first frame, the player validates the file header, the full payload CRC, and each frame data stream.

## Frame records: 12-byte header followed by encoded pixels

| Offset | Size | Field | Meaning |
|---:|---:|---|---|
| 0 | 4 | encoded size | Number of bytes in the following RLE stream |
| 4 | 2 | delay override | Frame interval in ms; zero uses the file default |
| 6 | 1 | frame kind | `0` = keyframe, `1` = XOR delta against the previous canvas |
| 7 | 1 | flags | Zero |
| 8 | 4 | reserved | Zero |

Each decoded frame must be exactly `canvas_width × canvas_height × 2` bytes. RGB565 words are little-endian. A keyframe replaces all canvas pixels; a delta frame XORs against the previous canvas, leaving skipped pixels unchanged. Delta frames can encode contiguous unchanged regions without allocating another canvas.

## RLE565 commands

Each command begins with a 16-bit little-endian control word.

| Control word | Following bytes | Operation |
|---|---|---|
| `0x0000`–`0x7FFF` | `2 × ((control & 0x7FFF) + 1)` | Write RGB565 pixels literally |
| `0x8000`–`0xBFFF` | One RGB565 word | Repeat that pixel `(control & 0x3FFF) + 1` times |
| `0xC000`–`0xFFFF` | None | Skip `(control & 0x3FFF) + 1` unchanged pixels; allowed only in XOR delta frames |

The decoder rejects runs beyond the canvas, truncated pixel words, skip commands in keyframes, unknown frame types, trailing bytes, zero frames, and CRC mismatches. A signed display position may place part of the canvas outside the screen; that portion is clipped at the screen edge.

## LZ4 block data stream

When the file header selects compression `2`, each frame is a raw LZ4 block that expands to `canvas_width × canvas_height × 2` bytes of RGB565 (or XOR delta) data. It uses the LZ4 block layout of tokens, literal lengths, 16-bit little-endian match offsets, and match lengths. Match offsets must be 1–4096 bytes; the player keeps a 4 KiB circular history window. The final sequence may contain literals only. Keyframe and XOR delta rules remain unchanged.

## Generate, check, and preview

`tools/make_ftx1anim.py` accepts a directory of PNG/BMP/WebP images in natural order or an animated GIF. It composites transparent pixels against the selected RGB565 background, scales while preserving aspect ratio, centers the image, and periodically emits a keyframe followed by XOR delta frames. LZ4 is the default; use `--compression rle` to select RLE565.

```sh
python3 tools/make_ftx1anim.py encode frames ENTER.ftx1on \
  --canvas 800x480 --scale 1 --position 0,0 --fps 25 --keyframe-interval 120
python3 tools/make_ftx1anim.py check ENTER.ftx1on \
  --preview-dir preview --preview-count 8
python3 tools/make_ftx1anim.py preview EXIT.ftx1off preview-exit --preview-count 6
```

Use `.ftx1on` for entry animations and `.ftx1off` for return animations. If a file exceeds 768 KiB, reduce the scale or frame count; FPS determines the frame interval. `samples/RADAR.ftx1on` is an optional sample and is not copied into the default SD package.
