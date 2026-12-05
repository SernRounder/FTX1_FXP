"""Yaesu .SFL container handling for the DISPLAY V01-10 and MAIN V01-13 images.

Thin, checked layer over the vendored public-domain codec (tools/decode_sfl.py):
stock-hash pinning, CRC verification, the DISPLAY merge pipeline (sq9pd base
patches -> payload into the 0xFF hole -> appended tail -> byte-verified hooks ->
repack with a round-trip guard) and the MAIN S-record rebuild.
"""

from __future__ import annotations

import re
import struct
import sys
import zlib
from pathlib import Path
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decode_sfl as sfl  # noqa: E402
import sq9pd_apply  # noqa: E402

# The stock updater validates crc32(encrypted_payload + this magic), stored as 8 uppercase hex digits.
SFL_CRC_MAGIC = bytes.fromhex("8f93c635")

# DISPLAY V01-10 flat image layout (stock boot copies the image up to 0x606D0000).
DISPLAY_HOLE = (0x12C66C, 0x12F14A)  # FUNC-menu white pixels; reusable once the stock draw call is redirected
DISPLAY_FUNC_TILE_CALL = 0x38868
DISPLAY_COPY_LIMIT = 0x2D0000
DISPLAY_CRC_FIELD = 0x220  # offset of the 8-digit CRC inside the 576-byte header
DISPLAY_TAG_LINE = re.compile(rb"PC +(\d+)( +)([0-9A-F]{8})( +\r\n)$")

MAIN_HEADER_LINE = re.compile(rb"(?m)^(MC +)(\d+)( +)([0-9A-F]{8})( +\r\n)$")


def crc_ascii(payload: bytes) -> bytes:
    return f"{zlib.crc32(payload + SFL_CRC_MAGIC) & 0xFFFFFFFF:08X}".encode("ascii")


# ---------------------------------------------------------------- DISPLAY

def split_display(sfl_bytes: bytes) -> tuple[bytes, bytes]:
    """(header, flat plaintext image) of a DISPLAY .SFL."""
    kind, _, data_start, header = sfl.detect_format(sfl_bytes)
    if kind != "display":
        raise ValueError(f"Expected a DISPLAY SFL, got {kind}")
    # Same rstrip as the stock updater / the codec's extract: CR/LF never survives at the tail.
    raw = sfl_bytes[data_start:].rstrip(b"\r\n")
    return header, bytes(sfl.decode_bytes(raw, 0))


def read_display(path: Path) -> bytes:
    return split_display(path.read_bytes())[1]


def apply_byte_patch(img: bytearray, offset: int, orig: bytes, new: bytes, label: str) -> None:
    """Overwrite `orig` with `new` at `offset`, refusing to touch anything else."""
    if len(orig) != len(new):
        raise ValueError(f"{label}: patch length mismatch")
    current = bytes(img[offset:offset + len(orig)])
    if current != orig:
        raise ValueError(f"{label} {offset:#x}: expected {orig.hex()}, found {current.hex()}")
    img[offset:offset + len(orig)] = new


def merge_display(
    stock: bytes,
    payload: bytes,
    payload_offset: int,
    tail_image: bytes,
    hooks: Sequence[tuple[int, bytes, bytes]],
    tail_vector: int,
) -> bytes:
    """Return a flashable DISPLAY .SFL: stock image + sq9pd base + FXP payload + verified hook edits.

    `payload` must fit the 0xFF hole at `payload_offset`; `tail_image` starts at the end of the
    stock image (zero padding up to the tail base, then the stage-2 payload); `hooks` are
    (image offset, expected original bytes, replacement bytes) and every original byte is
    verified before anything is written.  `tail_vector` is the tail's `func_menu_tile` slot,
    the only place the stock draw call may land once its pixels are reused.
    """
    header, stock_img = split_display(stock)
    img = bytearray(stock_img)

    sq9pd_apply.apply_sq9pd_display_payload(img)

    lo, hi = DISPLAY_HOLE
    if not lo <= payload_offset or payload_offset + len(payload) > hi:
        raise ValueError(f"Payload [{payload_offset:#x}, {payload_offset + len(payload):#x}) leaves the hole [{lo:#x}, {hi:#x})")
    if any(b != 0xFF for b in img[payload_offset:payload_offset + len(payload)]):
        raise ValueError("Payload target is not all 0xFF; refusing to inject (hole location may be stale)")
    payload_start, payload_end = payload_offset, payload_offset + len(payload)
    img[payload_start:payload_end] = payload

    img += tail_image
    if len(img) > DISPLAY_COPY_LIMIT:
        raise ValueError(f"Merged image ({len(img):#x} B) exceeds the stock DISPLAY boot copy limit {DISPLAY_COPY_LIMIT:#x}")

    for offset, orig, new in hooks:
        apply_byte_patch(img, offset, orig, new, "hook")

    # The FUNC-menu tile pixels we reuse are only safe while the stock draw call is redirected
    # into the payload, either directly or through the tail's vector slot.
    call, = struct.unpack_from("<I", img, DISPLAY_FUNC_TILE_CALL)
    displacement = ((call & 0xFFFFFF) ^ 0x800000) - 0x800000
    target = DISPLAY_FUNC_TILE_CALL + 8 + 4 * displacement
    in_tail = False
    if target == tail_vector and target + 4 <= len(img):
        branch, = struct.unpack_from("<I", img, target)
        delta = ((branch & 0xFFFFFF) ^ 0x800000) - 0x800000
        in_tail = branch >> 24 == 0xEA and tail_vector < target + 8 + 4 * delta < len(img)
    if call >> 24 != 0xEB or not (payload_start <= target < payload_end or in_tail):
        raise ValueError("FUNC tile pixels can only be reused with the stock draw call redirected to a payload entry")

    encrypted = _encode_round_trip(img)

    tag = DISPLAY_TAG_LINE.search(header)
    if not tag or tag.end() != len(header) or tag.start(3) != DISPLAY_CRC_FIELD:
        raise ValueError("Unexpected DISPLAY SFL header layout")
    size = str(len(header) + len(encrypted)).encode("ascii")
    if len(size) != len(tag[1]):
        raise ValueError("DISPLAY SFL size field changed length")
    blob = bytearray(header[:tag.start(1)] + size + header[tag.end(1):] + encrypted)
    # The codec's own header CRC uses a different magic; store the value the updater checks.
    blob[DISPLAY_CRC_FIELD:DISPLAY_CRC_FIELD + 8] = crc_ascii(encrypted)
    return bytes(blob)


def _encode_round_trip(img: bytearray) -> bytes:
    """Encrypt the image, zero-padding the tail until the stock extractor's rstrip round-trips exactly."""
    for _ in range(4):
        if len(img) > DISPLAY_COPY_LIMIT:
            raise ValueError("SFL round-trip padding would exceed the stock DISPLAY boot copy limit")
        encrypted = bytes(sfl.encode_bytes(bytes(img), 0))
        back = bytes(sfl.decode_bytes(encrypted.rstrip(b"\r\n"), 0))
        if back == bytes(img):
            return encrypted
        if len(back) < len(img) and len(img) - len(back) <= 2:
            img += bytes(len(img) - len(back))
            continue
        raise ValueError("DISPLAY SFL round-trip mismatch")
    raise ValueError("DISPLAY SFL round-trip failed repeatedly")


# ---------------------------------------------------------------- MAIN

def read_main(image: bytes) -> tuple[bytes, list]:
    """(header, S-records) of a MAIN .SFL, after verifying its header size and CRC."""
    kind, _, offset, header = sfl.detect_format(image)
    tag = MAIN_HEADER_LINE.search(header) if kind == "main" else None
    if not tag or tag.end() != offset or int(tag[2]) != len(image):
        raise ValueError("Invalid MAIN SFL header")
    encrypted = image[offset:]
    if int(tag[4], 16) != zlib.crc32(encrypted + SFL_CRC_MAGIC):
        raise ValueError("Invalid MAIN SFL CRC")
    # The stock updater carries the cipher position across the entire stream: a literal CR can
    # appear inside the encrypted data. It does not reset the cipher or mark a record boundary.
    lines = sfl.decode_bytes(encrypted, 0).decode("ascii").split("\r\n")
    if lines.pop() != "":
        raise ValueError("Unterminated MAIN S-record stream")
    records = []
    for line in lines:
        record = sfl.parse_srecord(line)
        if not record or not record[3] or sfl.format_srecord(*record[:3]) != line:
            raise ValueError("Invalid MAIN S-record")
        records.append(record)
    if not records or records[0][0] != "0" or records[-1][0] != "7":
        raise ValueError("Missing MAIN S-record header or entry")
    return header, records


def write_main(header: bytes, records: list) -> bytes:
    """Re-encrypt S-records with the stock header, updating its size and CRC fields."""
    plaintext = "".join(sfl.format_srecord(*record[:3]) + "\r\n" for record in records).encode("ascii")
    encrypted = bytes(sfl.encode_bytes(plaintext, 0))
    crc = zlib.crc32(encrypted + SFL_CRC_MAGIC)
    size = str(len(header) + len(encrypted)).encode("ascii")
    new_header = MAIN_HEADER_LINE.sub(
        lambda m: m[1] + size + m[3] + f"{crc:08X}".encode("ascii") + m[5], header, count=1
    )
    if len(new_header) != len(header):
        raise ValueError("MAIN SFL header size changed")
    final = new_header + encrypted
    if read_main(final)[1] != records:
        raise ValueError("MAIN S-records did not round-trip")
    return final
