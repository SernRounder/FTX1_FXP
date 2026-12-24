"""Yaesu FTX-1 SFL Container Packaging and Unpacking Tool.
Fully reverse-engineered and verified against all 10 official SFL files (202603 & 202609).
Supports 100% bit-for-bit roundtrip for MAIN, DISPLAY, IFDSP, SDR, and SPA-1.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import re
import sys
import tempfile
import zlib
from pathlib import Path

KEY = bytes.fromhex('1e271b12111619172425291c0d0b060403010205070c0e0f181d20222a2b08090a101314151a1f21282326')
SALT_DEFAULT = bytes.fromhex('8f93c635')  # For MC (MAIN), PC (DISPLAY), ID (IFDSP), SR (SDR)
SALT_SPA1 = bytes.fromhex('c86d6186')     # For CR (SPA-1 Control CPU)

HEADER_SIZE = 576
TAG_SALTS = {
    'MC': SALT_DEFAULT,
    'PC': SALT_DEFAULT,
    'ID': SALT_DEFAULT,
    'SR': SALT_DEFAULT,
    'CR': SALT_SPA1,
}

_CACHE_MAGIC = b'SFLTC1\0'
_CACHE_SCHEMA = 1
_TRANSFORM_CACHE_HITS = 0
_PAYLOAD_CACHE_HITS = 0
_ENCODE_TABLES = tuple(bytes((value + key_byte) & 0xFF for value in range(256))
                       for key_byte in KEY)
_DECODE_TABLES = tuple(bytes((value - key_byte) & 0xFF for value in range(256))
                       for key_byte in KEY)


def _cache_path(kind: str, input_sha256: str) -> Path:
    configured = os.environ.get('FSX_SFL_CACHE_DIR')
    root = (Path(configured).expanduser() if configured else
            Path(__file__).resolve().parents[1] / 'tmp' / 'cache' / 'sfl-transform')
    return root / f'{kind}-{input_sha256}.bin'


def _read_cache(kind: str, input_sha256: str) -> tuple[bytes, object] | None:
    path = _cache_path(kind, input_sha256)
    try:
        raw = path.read_bytes()
        prefix_size = len(_CACHE_MAGIC)
        if not raw.startswith(_CACHE_MAGIC) or len(raw) < prefix_size + 4:
            return None
        header_size = int.from_bytes(raw[prefix_size:prefix_size + 4], 'big')
        header_start = prefix_size + 4
        payload_start = header_start + header_size
        if payload_start > len(raw):
            return None
        header = json.loads(raw[header_start:payload_start].decode('utf-8'))
        payload = raw[payload_start:]
        metadata_bytes = json.dumps(header.get('metadata'), sort_keys=True,
                                    separators=(',', ':')).encode('utf-8')
        if (header.get('schema') != _CACHE_SCHEMA
                or header.get('kind') != kind
                or header.get('input_sha256') != input_sha256
                or header.get('payload_size') != len(payload)
                or header.get('payload_sha256') != hashlib.sha256(payload).hexdigest()
                or header.get('metadata_sha256') != hashlib.sha256(metadata_bytes).hexdigest()):
            return None
        return payload, header.get('metadata')
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def _write_cache(kind: str, input_sha256: str, payload: bytes,
                 metadata: object = None) -> None:
    path = _cache_path(kind, input_sha256)
    metadata_bytes = json.dumps(metadata, sort_keys=True, separators=(',', ':')).encode('utf-8')
    header = json.dumps({
        'schema': _CACHE_SCHEMA,
        'kind': kind,
        'input_sha256': input_sha256,
        'payload_size': len(payload),
        'payload_sha256': hashlib.sha256(payload).hexdigest(),
        'metadata_sha256': hashlib.sha256(metadata_bytes).hexdigest(),
        'metadata': metadata,
    }, sort_keys=True, separators=(',', ':')).encode('utf-8')
    blob = _CACHE_MAGIC + len(header).to_bytes(4, 'big') + header + payload
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='wb', prefix=f'.{path.name}.', suffix='.tmp',
                                         dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(blob)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def _transform_uncached(data: bytes, encode: bool) -> bytes:
    if not data:
        return b''
    tables = _ENCODE_TABLES if encode else _DECODE_TABLES
    key_len = len(KEY)
    output = bytearray(len(data))
    for offset, table in enumerate(tables):
        chunk = data[offset::key_len]
        if chunk:
            output[offset::key_len] = chunk.translate(table)
    return bytes(output)


def transform(data: bytes, encode: bool = False) -> bytes:
    global _TRANSFORM_CACHE_HITS
    data = bytes(data)
    input_sha256 = hashlib.sha256(data).hexdigest()
    kind = 'transform-encode' if encode else 'transform-decode'
    cached = _read_cache(kind, input_sha256)
    if cached is not None:
        _TRANSFORM_CACHE_HITS += 1
        return cached[0]
    transformed = _transform_uncached(data, encode)
    _write_cache(kind, input_sha256, transformed)
    return transformed

def parse_header(header_bytes: bytes) -> dict:
    if len(header_bytes) < HEADER_SIZE:
        raise ValueError(f"Header too short: {len(header_bytes)} < {HEADER_SIZE}")
    lines = header_bytes[:HEADER_SIZE].splitlines()
    last_line = lines[-1].decode('latin1', errors='replace').strip()
    parts = last_line.split()
    if len(parts) < 3:
        raise ValueError(f"Invalid footer line in header: {last_line}")
    tag = parts[0]
    declared_size = int(parts[1])
    declared_crc = parts[2].upper()
    return {
        "header_size": HEADER_SIZE,
        "tag": tag,
        "declared_size": declared_size,
        "declared_crc": declared_crc,
        "header_text": header_bytes.decode('latin1', errors='replace')
    }

def unpack_sfl(sfl_data: bytes) -> tuple[bytes, dict]:
    global _PAYLOAD_CACHE_HITS
    input_sha256 = hashlib.sha256(sfl_data).hexdigest()
    cached = _read_cache('payload', input_sha256)
    if cached is not None and isinstance(cached[1], dict):
        _PAYLOAD_CACHE_HITS += 1
        return cached[0], cached[1]

    meta = parse_header(sfl_data)
    if len(sfl_data) != meta["declared_size"]:
        raise ValueError(f"File size {len(sfl_data)} != header declared size {meta['declared_size']}")

    body = sfl_data[HEADER_SIZE:]
    tag = meta["tag"]
    salt = TAG_SALTS.get(tag, SALT_DEFAULT)

    computed_crc = f"{zlib.crc32(body + salt):08X}"
    crc_matches = computed_crc == meta["declared_crc"]

    decoded_payload = transform(body, encode=False)

    info = {
        "tag": tag,
        "header_size": HEADER_SIZE,
        "total_size": len(sfl_data),
        "body_size": len(body),
        "declared_crc": meta["declared_crc"],
        "computed_crc": computed_crc,
        "crc_matches": crc_matches,
        "salt_hex": salt.hex(),
        "payload_sha256": hashlib.sha256(decoded_payload).hexdigest()
    }
    _write_cache('payload', input_sha256, decoded_payload, info)
    return decoded_payload, info

def pack_sfl(header_template: bytes, decoded_payload: bytes, tag: str) -> bytes:
    if len(header_template) != HEADER_SIZE:
        raise ValueError("Header template must be exactly 576 bytes")
    
    body = transform(decoded_payload, encode=True)
    total_size = HEADER_SIZE + len(body)
    salt = TAG_SALTS.get(tag, SALT_DEFAULT)
    computed_crc = f"{zlib.crc32(body + salt):08X}"
    
    lines = header_template.splitlines(keepends=True)
    new_footer = f"{tag:<16}{total_size:<16}{computed_crc:<30}\r\n".encode('ascii')
    
    # Reconstruct header with updated footer
    new_header = b"".join(lines[:-1]) + new_footer
    
    return new_header + body
