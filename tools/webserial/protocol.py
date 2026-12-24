"""FSU1 host framing and local HRI transparent-bridge helpers (FTX-1 FSX v3.1.6a)."""
from __future__ import annotations

from dataclasses import dataclass
import struct
import zlib

HRI_VID = 0x26AA
HRI_PID = 0x0030
HRI_STX = 0x01
HRI_ETX = 0x04
HRI_COMMAND = "Z"
FSU_MAGIC = b"FSU1"
FSU_VERSION = 1
FXV3_MAGIC = b"FXV3"
MAX_DATA = 238
MAX_INNER_BYTES = 24 + MAX_DATA + 4
MAX_HRI_PAYLOAD = MAX_INNER_BYTES
_HEADER = struct.Struct("<4sBBHIIIHH")
_U32 = struct.Struct("<I")


class FrameError(ValueError):
    """Raised when an HRI or FSU frame or status is malformed or rejected."""


class Kind:
    HELLO = 1
    OPEN = 2
    LIST = 3
    STAT = 4
    READ = 5
    WRITE_BEGIN = 6
    WRITE_DATA = 7
    WRITE_END = 8
    INSTALL = 9
    DELETE = 10
    MKDIR = 11
    SPACE = 12
    PLATFORM = 13
    CAPS = 14
    CLOSE = 15
    ABORT = 16
    ACK = 0x80
    NAK = 0x81
    DATA = 0x82
    ENTRY = 0x83
    RESULT = 0x84
    BRIDGE_ERROR = 0xFE


class BridgeStatus:
    CLOSED = 1
    BUSY = 2
    TOO_LARGE = 3
    LINK = 4
    RAM_CORRUPT = 5


BRIDGE_STATUS_NAMES = {
    BridgeStatus.CLOSED: "CLOSED (DISPLAY FSX platform not active / gate timeout)",
    BridgeStatus.BUSY: "BUSY (MAIN bridge RX queue full)",
    BridgeStatus.TOO_LARGE: "TOO_LARGE (payload exceeds 266 B)",
    BridgeStatus.LINK: "LINK (MAIN->DISPLAY SCI1 UART error)",
    BridgeStatus.RAM_CORRUPT: "BRIDGE_RAM_CORRUPT (MAIN bridge RAM canary modified)",
}


class FsuStatus:
    OK = 0
    BAD_FRAME = 1
    BAD_CRC = 2
    BAD_SESSION = 3
    BUSY = 4
    DENIED = 5
    BAD_PATH = 6
    NO_SPACE = 7
    IO = 8
    BAD_PACKAGE = 9
    BAD_SIGNATURE = 10
    UNSUPPORTED = 11
    BAD_SEQUENCE = 12


FSU_STATUS_NAMES = {
    FsuStatus.OK: "OK",
    FsuStatus.BAD_FRAME: "BAD_FRAME",
    FsuStatus.BAD_CRC: "BAD_CRC",
    FsuStatus.BAD_SESSION: "BAD_SESSION",
    FsuStatus.BUSY: "BUSY",
    FsuStatus.DENIED: "DENIED",
    FsuStatus.BAD_PATH: "BAD_PATH",
    FsuStatus.NO_SPACE: "NO_SPACE",
    FsuStatus.IO: "IO",
    FsuStatus.BAD_PACKAGE: "BAD_PACKAGE",
    FsuStatus.BAD_SIGNATURE: "BAD_SIGNATURE",
    FsuStatus.UNSUPPORTED: "UNSUPPORTED",
    FsuStatus.BAD_SEQUENCE: "BAD_SEQUENCE",
}


def format_fsu_status(status: int) -> str:
    name = FSU_STATUS_NAMES.get(status)
    return f"{name} ({status})" if name else f"UNKNOWN ({status})"


@dataclass(frozen=True)
class Frame:
    kind: int
    flags: int = 0
    session_id: int = 0
    seq: int = 0
    offset: int = 0
    payload: bytes = b""
    status: int = 0


def crc32(data: bytes) -> int:
    return zlib.crc32(data) & 0xFFFFFFFF


def encode_inner(frame: Frame) -> bytes:
    payload = bytes(frame.payload)
    if len(payload) > MAX_DATA:
        raise FrameError("payload exceeds the 238-byte frame limit")
    if not 0 <= frame.kind <= 0xFF or not 0 <= frame.flags <= 0x0001:
        raise FrameError("kind or flags out of range")
    for value in (frame.session_id, frame.seq, frame.offset):
        if not 0 <= value <= 0xFFFFFFFF:
            raise FrameError("32-bit field out of range")
    if not 0 <= frame.status <= 0xFFFF:
        raise FrameError("status out of range")
    header = _HEADER.pack(
        FSU_MAGIC,
        FSU_VERSION,
        frame.kind,
        frame.flags,
        frame.session_id,
        frame.seq,
        frame.offset,
        len(payload),
        frame.status,
    )
    body = header + payload
    return body + _U32.pack(crc32(body))


def decode_inner(data: bytes) -> Frame:
    if len(data) < _HEADER.size + 4:
        raise FrameError("short FSU frame")
    magic, version, kind, flags, session_id, seq, offset, payload_len, status = _HEADER.unpack_from(data)
    if magic != FSU_MAGIC or version != FSU_VERSION:
        raise FrameError("bad FSU magic or version")
    if flags & ~0x0001:
        raise FrameError("unsupported FSU flags")
    if payload_len > MAX_DATA or len(data) != _HEADER.size + payload_len + 4:
        raise FrameError("bad FSU payload length")
    expected_crc = _U32.unpack_from(data, len(data) - 4)[0]
    if crc32(data[:-4]) != expected_crc:
        raise FrameError("bad FSU CRC32")
    return Frame(kind, flags, session_id, seq, offset, data[_HEADER.size:-4], status)


def encode_hri(command: str, payload: bytes) -> bytes:
    if len(command) != 1 or not (0x20 <= ord(command) <= 0x7E):
        raise FrameError("HRI command must be one printable ASCII byte")
    if len(payload) > 0xFFFF:
        raise FrameError("HRI payload exceeds its 4-digit length field")
    prefix = bytes((HRI_STX, ord(command))) + f"{len(payload):04X}".encode("ascii") + payload + bytes((HRI_ETX,))
    checksum = sum(prefix) & 0xFF
    return prefix + f"{checksum:02X}".encode("ascii")


def decode_hri(data: bytes) -> tuple[str, bytes]:
    if len(data) < 9 or data[0] != HRI_STX:
        raise FrameError("bad HRI start or short frame")
    command = chr(data[1])
    length_text = data[2:6]
    if any(ch not in b"0123456789ABCDEF" for ch in length_text):
        raise FrameError("HRI length is not uppercase hexadecimal")
    payload_len = int(length_text, 16)
    if len(data) != payload_len + 9 or data[6 + payload_len] != HRI_ETX:
        raise FrameError("bad HRI length or terminator")
    checksum_text = data[7 + payload_len:9 + payload_len]
    if any(ch not in b"0123456789ABCDEF" for ch in checksum_text):
        raise FrameError("HRI checksum is not uppercase hexadecimal")
    if (sum(data[:7 + payload_len]) & 0xFF) != int(checksum_text, 16):
        raise FrameError("bad HRI checksum")
    return command, data[6:6 + payload_len]


def encode_wire(frame: Frame) -> bytes:
    return encode_hri(HRI_COMMAND, encode_inner(frame))


def decode_wire(data: bytes) -> Frame:
    command, payload = decode_hri(data)
    if command != HRI_COMMAND:
        raise FrameError("not an FSU HRI command")
    if len(payload) == 1 and payload[0] in (
        BridgeStatus.CLOSED, BridgeStatus.BUSY,
        BridgeStatus.TOO_LARGE, BridgeStatus.LINK, BridgeStatus.RAM_CORRUPT,
    ):
        return Frame(Kind.BRIDGE_ERROR, status=payload[0])
    return decode_inner(payload)


class StreamDecoder:
    """Incremental decoder with a fixed maximum frame buffer."""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self.errors = 0

    def feed(self, data: bytes) -> list[Frame]:
        self._buffer.extend(data)
        if len(self._buffer) > 4096:
            start = self._buffer.rfind(bytes((HRI_STX,)))
            self._buffer[:] = self._buffer[start:] if start >= 0 else b""
            self.errors += 1
        frames: list[Frame] = []
        while self._buffer:
            start = self._buffer.find(bytes((HRI_STX,)))
            if start < 0:
                self._buffer.clear()
                break
            if start:
                del self._buffer[:start]
                self.errors += 1
            if len(self._buffer) < 6:
                break
            length_text = self._buffer[2:6]
            if any(ch not in b"0123456789ABCDEF" for ch in length_text):
                del self._buffer[0]
                self.errors += 1
                continue
            payload_len = int(length_text, 16)
            if payload_len > MAX_HRI_PAYLOAD:
                del self._buffer[0]
                self.errors += 1
                continue
            total = payload_len + 9
            if len(self._buffer) < total:
                break
            raw = bytes(self._buffer[:total])
            del self._buffer[:total]
            try:
                frames.append(decode_wire(raw))
            except FrameError:
                self.errors += 1
        return frames


def normalize_remote_path(path: str, *, operation: str = "read") -> str:
    """Restrict client-visible paths to App packages and App/DATA."""
    if not isinstance(path, str) or not path or "\x00" in path:
        raise FrameError("empty or invalid path")
    encoded = path.encode("utf-8")
    if len(encoded) > 128 or path.startswith(("/", "\\")) or ":" in path:
        raise FrameError("absolute, drive-qualified, or overlong path")
    parts = path.replace("\\", "/").split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise FrameError("empty or traversal path component")
    if any(len(part.encode("utf-8")) > 64 for part in parts):
        raise FrameError("path component is too long")
    if any(any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in part) for part in parts):
        raise FrameError("control character in path")
    folded = [part.upper() for part in parts]
    if folded[:2] != ["FTX-1", "APP"]:
        raise FrameError("path is outside FTX-1/APP")
    if any(part.startswith(".OTA-") or part.endswith((".PART", ".TMP")) for part in folded[2:]):
        raise FrameError("service temporary names are not client-visible")
    if len(parts) == 2:
        if operation not in ("list", "stat"):
            raise FrameError("APP root is not a file")
        return "FTX-1/APP"
    if len(parts) == 3 and folded[2].endswith(".FTX1APP"):
        if operation not in ("read", "write", "stat", "delete", "list"):
            raise FrameError("invalid operation on App package")
        return "/".join(("FTX-1", "APP", parts[2]))
    if len(parts) >= 3 and folded[2] == "DATA":
        if operation not in ("read", "write", "stat", "delete", "list", "mkdir"):
            raise FrameError("invalid operation in DATA")
        if len(parts) == 3 and operation not in ("list", "stat"):
            raise FrameError("DATA root is not a file or new directory")
        if any(part in ("UI", "SWAP.BIN", "FSX.LOG", "BUILD.ID") for part in folded[2:]):
            raise FrameError("platform-owned path is not exposed")
        return "/".join(("FTX-1", "APP", "DATA", *parts[3:]))
    raise FrameError("path is outside the App package and DATA allowlist")
