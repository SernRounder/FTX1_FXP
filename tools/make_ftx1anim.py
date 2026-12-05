#!/usr/bin/env python3
"""Build, validate, and preview FTX-1 RGB565 animation data files."""
from __future__ import annotations

import argparse
import re
import struct
import sys
import zlib
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageSequence

MAGIC = b"FTX1ANIM"
VERSION = 1
HEADER = struct.Struct("<8sHHHHhhHHHBBHHIII20s")
FRAME_HEADER = struct.Struct("<IHBBI")
HEADER_SIZE = HEADER.size
FRAME_HEADER_SIZE = FRAME_HEADER.size
MAX_WIDTH = 800
MAX_HEIGHT = 480
MAX_FRAMES = 512
MAX_FILE_BYTES = 0x000C0000  # B0 capacity: 768 KiB.
COMP_RLE565 = 1
COMP_LZ4 = 2
FRAME_KEY = 0
FRAME_XOR = 1


class AnimError(ValueError):
    pass


def parse_size(value: str) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(\d+)[xX](\d+)\s*", value)
    if not m:
        raise argparse.ArgumentTypeError("expected WIDTHxHEIGHT")
    return int(m.group(1)), int(m.group(2))


def parse_position(value: str) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(-?\d+)\s*,\s*(-?\d+)\s*", value)
    if not m:
        raise argparse.ArgumentTypeError("expected X,Y")
    return int(m.group(1)), int(m.group(2))


def parse_rgb565(value: str) -> int:
    raw = value.strip().lower().removeprefix("#")
    try:
        result = int(raw, 0 if raw.startswith("0x") else 16)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a 16-bit RGB565 value, e.g. 0843") from exc
    if not 0 <= result <= 0xFFFF:
        raise argparse.ArgumentTypeError("RGB565 value must fit in 16 bits")
    return result


def natural_key(path: Path) -> tuple[object, ...]:
    return tuple(int(part) if part.isdigit() else part.lower()
                 for part in re.split(r"(\d+)", path.name))


def load_images(source: Path) -> list[Image.Image]:
    if source.is_dir():
        files = sorted((p for p in source.iterdir()
                        if p.is_file() and p.suffix.lower() in (".png", ".bmp", ".webp")),
                       key=natural_key)
        if not files:
            raise AnimError(f"no PNG/BMP/WebP frames in {source}")
        images = [Image.open(p).convert("RGBA") for p in files]
    else:
        if not source.is_file():
            raise AnimError(f"input not found: {source}")
        with Image.open(source) as image:
            if getattr(image, "n_frames", 1) > 1:
                images = [frame.convert("RGBA").copy() for frame in ImageSequence.Iterator(image)]
            else:
                images = [image.convert("RGBA").copy()]
    if not images:
        raise AnimError("input contains no frames")
    if len(images) > MAX_FRAMES:
        raise AnimError(f"frame count {len(images)} exceeds limit {MAX_FRAMES}")
    return images


def rgb888_to_565(r: int, g: int, b: int) -> int:
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


def image_to_pixels(image: Image.Image, width: int, height: int,
                    scale: float, bg565: int) -> list[int]:
    scaled_w = max(1, round(image.width * scale))
    scaled_h = max(1, round(image.height * scale))
    resampling = getattr(Image, "Resampling", Image).LANCZOS
    resized = image.resize((scaled_w, scaled_h), resampling)
    bg = Image.new("RGBA", (width, height), (
        ((bg565 >> 11) & 0x1F) * 255 // 31,
        ((bg565 >> 5) & 0x3F) * 255 // 63,
        (bg565 & 0x1F) * 255 // 31,
        255,
    ))
    x = (width - scaled_w) // 2
    y = (height - scaled_h) // 2
    bg.alpha_composite(resized, (x, y))
    rgba = bg.tobytes()
    pixels = []
    for pos in range(0, len(rgba), 4):
        pixels.append(rgb888_to_565(rgba[pos], rgba[pos + 1], rgba[pos + 2]))
    return pixels


def encode_pixels(values: list[int], is_xor: bool) -> bytes:
    out = bytearray()
    n = len(values)
    i = 0
    while i < n:
        if is_xor and values[i] == 0:
            j = i + 1
            while j < n and values[j] == 0 and j - i < 16384:
                j += 1
            out += struct.pack("<H", 0xC000 | (j - i - 1))
            i = j
            continue

        run_end = i + 1
        while run_end < n and values[run_end] == values[i] and run_end - i < 16384:
            run_end += 1
        if run_end - i >= 3:
            out += struct.pack("<HH", 0x8000 | (run_end - i - 1), values[i])
            i = run_end
            continue

        lit_start = i
        i += run_end - lit_start
        while i < n and i - lit_start < 32768:
            if is_xor and values[i] == 0:
                break
            next_end = i + 1
            while next_end < n and values[next_end] == values[i] and next_end - i < 16384:
                next_end += 1
            if next_end - i >= 3:
                break
            i += min(next_end - i, 32768 - (i - lit_start))
        count = i - lit_start
        out += struct.pack("<H", count - 1)
        out += struct.pack(f"<{count}H", *values[lit_start:i])
    return bytes(out)


def lz4_compress(data: bytes) -> bytes:
    """Encode one raw LZ4 block with a 4 KiB maximum match distance."""
    out = bytearray()
    latest: dict[int, int] = {}
    anchor = 0
    pos = 0
    n = len(data)
    match_limit = max(0, n - 5)

    def emit_length(value: int) -> None:
        while value >= 255:
            out.append(255)
            value -= 255
        out.append(value)

    while pos + 4 <= n and pos < match_limit:
        key = int.from_bytes(data[pos:pos + 4], "little")
        candidate = latest.get(key)
        latest[key] = pos
        if candidate is None or pos - candidate > 4096:
            pos += 1
            continue
        match = 4
        while pos + match < match_limit and data[candidate + match] == data[pos + match]:
            match += 1
        literal_len = pos - anchor
        match_code = match - 4
        token_pos = len(out)
        out.append(0)
        out[token_pos] = (min(literal_len, 15) << 4) | min(match_code, 15)
        if literal_len >= 15:
            emit_length(literal_len - 15)
        out.extend(data[anchor:pos])
        out.extend(struct.pack("<H", pos - candidate))
        if match_code >= 15:
            emit_length(match_code - 15)
        end = pos + match
        for update in range(pos + 1, min(end, n - 3)):
            latest[int.from_bytes(data[update:update + 4], "little")] = update
        pos = end
        anchor = pos

    literal_len = n - anchor
    token_pos = len(out)
    out.append(min(literal_len, 15) << 4)
    if literal_len >= 15:
        emit_length(literal_len - 15)
    out.extend(data[anchor:])
    if token_pos == len(out) - 1 and literal_len == 0:
        # A final literal-only sequence is required, even if it contains no bytes.
        out[token_pos] = 0
    return bytes(out)


def lz4_decompress(data: bytes, expected_size: int, window: int = 4096) -> bytes:
    out = bytearray()
    pos = 0
    while pos < len(data):
        token = data[pos]
        pos += 1
        literal_len = token >> 4
        if literal_len == 15:
            while True:
                if pos >= len(data):
                    raise AnimError("truncated LZ4 literal length")
                more = data[pos]
                pos += 1
                literal_len += more
                if more != 255:
                    break
        if pos + literal_len > len(data) or len(out) + literal_len > expected_size:
            raise AnimError("LZ4 literal run exceeds frame")
        out.extend(data[pos:pos + literal_len])
        pos += literal_len
        if pos == len(data):
            break
        if pos + 2 > len(data):
            raise AnimError("truncated LZ4 offset")
        offset = data[pos] | (data[pos + 1] << 8)
        pos += 2
        if offset == 0 or offset > min(len(out), window):
            raise AnimError("invalid LZ4 back-reference")
        match_len = (token & 0x0F) + 4
        if token & 0x0F == 15:
            while True:
                if pos >= len(data):
                    raise AnimError("truncated LZ4 match length")
                more = data[pos]
                pos += 1
                match_len += more
                if more != 255:
                    break
        if len(out) + match_len > expected_size:
            raise AnimError("LZ4 match run exceeds frame")
        for _ in range(match_len):
            out.append(out[-offset])
    if pos != len(data) or len(out) != expected_size:
        raise AnimError(f"LZ4 frame expands to {len(out)} bytes, expected {expected_size}")
    return bytes(out)


def encode_file(images: list[Image.Image], output: Path, *, scale: float,
                position: tuple[int, int], fps: float, key_interval: int,
                background: int, canvas: tuple[int, int] | None,
                compression: str) -> dict[str, int]:
    if output.suffix.lower() not in (".ftx1on", ".ftx1off"):
        raise AnimError("output suffix must be .ftx1on or .ftx1off")
    if not 0.05 <= scale <= 8.0:
        raise AnimError("scale must be between 0.05 and 8.0")
    if not 0.1 <= fps <= 100.0:
        raise AnimError("fps must be between 0.1 and 100")
    if key_interval < 1 or key_interval > MAX_FRAMES:
        raise AnimError(f"keyframe interval must be 1..{MAX_FRAMES}")
    if not -32768 <= position[0] <= 32767 or not -32768 <= position[1] <= 32767:
        raise AnimError("display position must fit signed 16-bit values")

    width, height = canvas or (max(1, round(images[0].width * scale)),
                               max(1, round(images[0].height * scale)))
    if not (1 <= width <= MAX_WIDTH and 1 <= height <= MAX_HEIGHT):
        raise AnimError(f"canvas must be within {MAX_WIDTH}x{MAX_HEIGHT}")
    if any(max(1, round(im.width * scale)) > width or max(1, round(im.height * scale)) > height
           for im in images):
        raise AnimError("scaled input frames must fit inside the selected canvas")
    delay_ms = round(1000.0 / fps)
    if not 1 <= delay_ms <= 0xFFFF:
        raise AnimError("frame delay does not fit the file format")

    frames = bytearray()
    previous: list[int] | None = None
    for index, image in enumerate(images):
        current = image_to_pixels(image, width, height, scale, background)
        is_xor = previous is not None and index % key_interval != 0
        source = ([a ^ b for a, b in zip(current, previous)] if is_xor else current)
        if compression == "lz4":
            raw = struct.pack(f"<{len(source)}H", *source)
            encoded = lz4_compress(raw)
        else:
            encoded = encode_pixels(source, is_xor)
        kind = FRAME_XOR if is_xor else FRAME_KEY
        frames += FRAME_HEADER.pack(len(encoded), delay_ms, kind, 0, 0)
        frames += encoded
        previous = current

    if len(frames) + HEADER_SIZE > MAX_FILE_BYTES:
        raise AnimError(f"output is {len(frames) + HEADER_SIZE} bytes; limit is {MAX_FILE_BYTES} bytes")

    header_prefix = HEADER.pack(
        MAGIC, VERSION, HEADER_SIZE, width, height, position[0], position[1],
        len(images), delay_ms, background, COMP_RLE565, 0, FRAME_HEADER_SIZE, 0,
        len(frames), zlib.crc32(frames) & 0xFFFFFFFF, 0, b"\x00" * 20,
    )
    header_crc = zlib.crc32(header_prefix[:40]) & 0xFFFFFFFF
    header = HEADER.pack(
        MAGIC, VERSION, HEADER_SIZE, width, height, position[0], position[1],
        len(images), delay_ms, background, COMP_RLE565, 0, FRAME_HEADER_SIZE, 0,
        len(frames), zlib.crc32(frames) & 0xFFFFFFFF, header_crc, b"\x00" * 20,
    )
    header = bytearray(header)
    header[26] = COMP_LZ4 if compression == "lz4" else COMP_RLE565
    header_crc = zlib.crc32(header[:40]) & 0xFFFFFFFF
    struct.pack_into("<I", header, 40, header_crc)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(header + frames)
    return {"width": width, "height": height, "frames": len(images),
            "delay_ms": delay_ms, "bytes": HEADER_SIZE + len(frames)}


def _read_u16(data: bytes, pos: int) -> tuple[int, int]:
    if pos + 2 > len(data):
        raise AnimError("truncated command stream")
    return struct.unpack_from("<H", data, pos)[0], pos + 2


def inspect_file(path: Path, preview_dir: Path | None = None,
                 preview_count: int = 5) -> dict[str, int]:
    blob = path.read_bytes()
    if len(blob) > MAX_FILE_BYTES:
        raise AnimError(f"file size {len(blob)} exceeds platform limit {MAX_FILE_BYTES}")
    if len(blob) < HEADER_SIZE:
        raise AnimError("file is shorter than the 64-byte header")
    fields = HEADER.unpack_from(blob)
    (magic, version, hsize, width, height, x, y, frame_count, default_delay,
     background, compression, flags, fhs, reserved, payload_size, payload_crc,
     header_crc, tail) = fields
    if magic != MAGIC or version != VERSION or hsize != HEADER_SIZE:
        raise AnimError("bad magic, version, or header size")
    if not (1 <= width <= MAX_WIDTH and 1 <= height <= MAX_HEIGHT):
        raise AnimError("canvas dimensions are out of range")
    if not (1 <= frame_count <= MAX_FRAMES):
        raise AnimError("frame count is zero or exceeds platform limit")
    if not (1 <= default_delay <= 0xFFFF):
        raise AnimError("default frame delay is invalid")
    if compression not in (COMP_RLE565, COMP_LZ4) or flags != 0 or fhs != FRAME_HEADER_SIZE or reserved != 0:
        raise AnimError("unsupported compression or reserved header fields are nonzero")
    if tail != b"\x00" * 20:
        raise AnimError("reserved header bytes are nonzero")
    if payload_size != len(blob) - HEADER_SIZE:
        raise AnimError("payload size does not match file length")
    if zlib.crc32(blob[:40]) & 0xFFFFFFFF != header_crc:
        raise AnimError("header CRC mismatch")
    payload = blob[HEADER_SIZE:]
    if zlib.crc32(payload) & 0xFFFFFFFF != payload_crc:
        raise AnimError("payload CRC mismatch")

    pixel_count = width * height
    prev: list[int] | None = None
    frames: list[list[int]] = []
    pos = 0
    for frame_no in range(frame_count):
        if pos + FRAME_HEADER_SIZE > len(payload):
            raise AnimError(f"frame {frame_no}: truncated frame header")
        data_size, delay, kind, frame_flags, frame_reserved = FRAME_HEADER.unpack_from(payload, pos)
        pos += FRAME_HEADER_SIZE
        end = pos + data_size
        if data_size == 0 or end > len(payload):
            raise AnimError(f"frame {frame_no}: invalid encoded size")
        if kind not in (FRAME_KEY, FRAME_XOR) or frame_flags != 0 or frame_reserved != 0:
            raise AnimError(f"frame {frame_no}: invalid type or reserved fields")
        if delay == 0:
            delay = default_delay
        if delay > 60000:
            raise AnimError(f"frame {frame_no}: delay exceeds platform limit")
        if frame_no == 0 and kind != FRAME_KEY:
            raise AnimError("first frame must be a keyframe")
        if kind == FRAME_XOR and prev is None:
            raise AnimError("delta frame has no previous canvas")

        if compression == COMP_LZ4:
            raw = lz4_decompress(payload[pos:end], pixel_count * 2)
            values = struct.unpack(f"<{pixel_count}H", raw)
            if kind == FRAME_XOR:
                current = [a ^ b for a, b in zip(prev or [], values)]
            else:
                current = list(values)
        else:
            current = list(prev) if kind == FRAME_XOR and prev is not None else [background] * pixel_count
            p = pos
            dst = 0
            while p < end:
                command, p = _read_u16(payload, p)
                if command < 0x8000:
                    count = (command & 0x7FFF) + 1
                    size = count * 2
                    if p + size > end:
                        raise AnimError(f"frame {frame_no}: truncated literal pixels")
                    if dst + count > pixel_count:
                        raise AnimError(f"frame {frame_no}: pixel count overflow")
                    for j in range(count):
                        value = struct.unpack_from("<H", payload, p + j * 2)[0]
                        current[dst + j] = (current[dst + j] ^ value) if kind == FRAME_XOR else value
                    p += size
                    dst += count
                elif command < 0xC000:
                    count = (command & 0x3FFF) + 1
                    if p + 2 > end or dst + count > pixel_count:
                        raise AnimError(f"frame {frame_no}: invalid repeated run")
                    value = struct.unpack_from("<H", payload, p)[0]
                    p += 2
                    for j in range(count):
                        current[dst + j] = (current[dst + j] ^ value) if kind == FRAME_XOR else value
                    dst += count
                else:
                    count = (command & 0x3FFF) + 1
                    if kind != FRAME_XOR or dst + count > pixel_count:
                        raise AnimError(f"frame {frame_no}: invalid skip run")
                    dst += count
            if p != end or dst != pixel_count:
                raise AnimError(f"frame {frame_no}: frame covers {dst} of {pixel_count} pixels")
        frames.append(current)
        prev = current
        pos = end
    if pos != len(payload):
        raise AnimError("trailing bytes after final frame")

    if preview_dir is not None:
        if preview_count <= 0:
            raise AnimError("preview frame count must be positive")
        preview_dir.mkdir(parents=True, exist_ok=True)
        ids = sorted(set(round(i * (len(frames) - 1) / max(preview_count - 1, 1))
                         for i in range(min(preview_count, len(frames)))))
        for index in ids:
            pix = frames[index]
            im = Image.new("RGB", (width, height))
            rgb = []
            for value in pix:
                r5, g6, b5 = (value >> 11) & 31, (value >> 5) & 63, value & 31
                rgb.append((r5 * 255 // 31, g6 * 255 // 63, b5 * 255 // 31))
            im.putdata(rgb)
            im.save(preview_dir / f"frame_{index:04d}.png")

    return {"width": width, "height": height, "x": x, "y": y,
            "frames": frame_count, "delay_ms": default_delay,
            "background": background, "bytes": len(blob)}


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_encode = sub.add_parser("encode", help="encode a PNG sequence directory or animated GIF")
    p_encode.add_argument("input", type=Path)
    p_encode.add_argument("output", type=Path)
    p_encode.add_argument("--scale", type=float, default=1.0,
                           help="uniform image scale (default: 1.0)")
    p_encode.add_argument("--canvas", type=parse_size,
                           help="output canvas WIDTHxHEIGHT; defaults to scaled input size")
    p_encode.add_argument("--position", type=parse_position, default=(0, 0), metavar="X,Y")
    p_encode.add_argument("--fps", type=float, default=25.0,
                           help="constant frame rate (default: 25)")
    p_encode.add_argument("--keyframe-interval", type=int, default=120)
    p_encode.add_argument("--background", type=parse_rgb565, default=0x0843, metavar="RGB565")
    p_encode.add_argument("--compression", choices=("lz4", "rle"), default="lz4")

    for command in ("check", "preview"):
        p = sub.add_parser(command, help="validate an animation; optionally export preview PNG frames")
        p.add_argument("file", type=Path)
        p.add_argument("--preview-dir", type=Path,
                       help="export evenly spaced frame PNGs into this directory")
        p.add_argument("--preview-count", type=int, default=5)
        if command == "preview":
            p.add_argument("output_dir", type=Path, nargs="?",
                           help="shortcut for --preview-dir")
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    try:
        if args.command == "encode":
            info = encode_file(load_images(args.input), args.output,
                               scale=args.scale, position=args.position, fps=args.fps,
                               key_interval=args.keyframe_interval,
                               background=args.background, canvas=args.canvas,
                               compression=args.compression)
            print(f"Wrote {args.output}: {info['width']}x{info['height']}, "
                  f"{info['frames']} frames, {info['delay_ms']} ms/frame, {info['bytes']} bytes")
            return 0
        preview_dir = args.preview_dir
        if args.command == "preview" and args.output_dir is not None:
            if preview_dir is not None:
                raise AnimError("use either output_dir or --preview-dir, not both")
            preview_dir = args.output_dir
        info = inspect_file(args.file, preview_dir, args.preview_count)
        print(f"OK {args.file}: {info['width']}x{info['height']} at ({info['x']},{info['y']}), "
              f"{info['frames']} frames, {info['delay_ms']} ms/frame, {info['bytes']} bytes")
        if preview_dir is not None:
            print(f"Preview PNGs: {preview_dir}")
        return 0
    except (AnimError, OSError, struct.error) as exc:
        print(f"make_ftx1anim: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
