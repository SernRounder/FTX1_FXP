#!/usr/bin/env python3
"""FTX-1 FSX v3.1.6l USB/HRI file service client over the MAIN transparent bridge."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import struct
import time
from typing import Optional

from protocol import (
    BRIDGE_STATUS_NAMES,
    FXV3_MAGIC,
    HRI_PID,
    HRI_VID,
    BridgeStatus,
    Frame,
    FrameError,
    Kind,
    MAX_DATA,
    StreamDecoder,
    encode_wire,
    format_fsu_status,
    normalize_remote_path,
)

ACK_TIMEOUT_S = 0.75
CONFIRM_TIMEOUT_S = 65.0
MAX_RETRIES = 5
MAX_APP_BYTES = 1_048_576
MAX_DATA_BYTES = 4_194_304


def discover_hri_ports() -> list[str]:
    """Return device paths matching YAESU HRI USB I/F (VID 0x26AA, PID 0x0030)."""
    try:
        from serial.tools import list_ports  # type: ignore[import-not-found]
    except ImportError:
        return []
    matches: list[str] = []
    for info in list_ports.comports():
        if getattr(info, "vid", None) == HRI_VID and getattr(info, "pid", None) == HRI_PID:
            matches.append(info.device)
    return sorted(matches)


class RadioClient:
    def __init__(self, port: Optional[str] = None, baudrate: int = 115200,
                 transport=None, trusted_key_id: int = 0) -> None:
        self.port = transport
        self.serial_mode = transport is None
        if self.serial_mode:
            if not port:
                raise ValueError("serial port path is required when transport is omitted")
            import serial  # type: ignore[import-not-found]
            self.port = serial.Serial(port, baudrate=baudrate, timeout=0.05)
        self.trusted_key_id = trusted_key_id
        self.decoder = StreamDecoder()
        self.rx_queue: list[Frame] = []
        self.session_id = 0
        self.seq = 0
        self.confirmation_required = True
        self.hello_frame: Optional[Frame] = None

    def _transmit(self, data: bytes) -> None:
        if self.serial_mode:
            self.port.write(data)
            self.port.flush()
        else:
            self.port.write_from_host(data)

    def _poll_rx(self) -> None:
        if not self.serial_mode:
            chunk = self.port.read_to_host()
            if chunk:
                self.rx_queue.extend(self.decoder.feed(chunk))

    def _read_until(self, deadline: float, seq: int, kind: int) -> Optional[Frame]:
        while time.monotonic() < deadline:
            self._poll_rx()
            match_index = None
            for index, frame in enumerate(self.rx_queue):
                if frame.kind == Kind.BRIDGE_ERROR:
                    self.rx_queue.pop(index)
                    reason = BRIDGE_STATUS_NAMES.get(frame.status, f"status {frame.status}")
                    raise FrameError(f"MAIN bridge error: {reason}")
                if frame.seq == seq:
                    if frame.kind == Kind.ENTRY and kind != Kind.LIST:
                        continue
                    match_index = index
                    break
            if match_index is not None:
                return self.rx_queue.pop(match_index)
            if self.serial_mode:
                incoming = self.port.read(256)
                if incoming:
                    self.rx_queue.extend(self.decoder.feed(incoming))
            else:
                return None
        return None

    def request(self, kind: int, payload: bytes = b"", *, offset: int = 0,
                timeout: float = ACK_TIMEOUT_S, retries: int = MAX_RETRIES) -> Frame:
        self.seq = (self.seq + 1) & 0xFFFFFFFF
        request = Frame(kind, session_id=self.session_id, seq=self.seq,
                        offset=offset, payload=payload)
        wire = encode_wire(request)
        attempts = max(1, retries)
        for attempt in range(attempts):
            self._transmit(wire)
            deadline = time.monotonic() + timeout
            response = self._read_until(deadline, request.seq, kind)
            if response is None:
                if attempt + 1 < attempts:
                    continue
                raise TimeoutError(f"timed out waiting for response to seq {request.seq}")
            if response.kind == Kind.ENTRY and kind == Kind.LIST:
                try:
                    response.payload.decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise FrameError("directory entry is not UTF-8") from exc
                return response
            if response.kind == Kind.NAK or response.status:
                raise FrameError(f"service rejected operation: {format_fsu_status(response.status)}")
            return response
        raise TimeoutError("retry limit reached")

    def connect(self) -> Frame:
        hello = self.request(Kind.HELLO, timeout=ACK_TIMEOUT_S)
        if hello.session_id:
            raise FrameError("HELLO must not create a session")
        if len(hello.payload) != 12:
            raise FrameError("HELLO capability payload must be 12 bytes")
        confirmation_flags = struct.unpack_from("<H", hello.payload, 10)[0]
        if confirmation_flags not in (0, 1):
            raise FrameError("HELLO confirmation flags must be 0 or 1")
        self.confirmation_required = confirmation_flags == 1
        self.hello_frame = hello
        opened = self.request(Kind.OPEN, payload=b"W21-WEB-SERIAL", timeout=ACK_TIMEOUT_S)
        if opened.session_id == 0:
            raise FrameError("service did not establish a session")
        self.session_id = opened.session_id
        return opened

    def list_directory(self, path: str = "FTX-1/APP") -> list[str]:
        normalized = normalize_remote_path(path, operation="list")
        raw_path = normalized.encode("utf-8")
        entries: list[str] = []
        cursor = 0
        while True:
            payload = bytes((len(raw_path),)) + raw_path
            response = self.request(Kind.LIST, payload, offset=cursor)
            text = response.payload.decode("utf-8")
            entries.extend(line for line in text.splitlines() if line)
            if response.flags & 1:
                break
            if response.offset <= cursor:
                raise FrameError("directory cursor did not advance")
            cursor = response.offset
        return entries

    def download_file(self, remote_path: str, destination: Optional[Path] = None) -> bytes:
        normalized = normalize_remote_path(remote_path, operation="read")
        raw_path = normalized.encode("utf-8")
        stat_payload = bytes((len(raw_path),)) + raw_path
        stat = self.request(Kind.STAT, stat_payload)
        if len(stat.payload) != 5 or stat.payload[4] != 0:
            raise FrameError("remote target is not a regular file")
        expected_size = struct.unpack("<I", stat.payload[:4])[0]
        out = bytearray()
        offset = 0
        while offset < expected_size or expected_size == 0:
            response = self.request(Kind.READ, stat_payload, offset=offset)
            if response.kind != Kind.DATA:
                raise FrameError("unexpected response kind during READ")
            if response.offset != offset + len(response.payload):
                raise FrameError("READ response offset mismatch")
            out.extend(response.payload)
            offset = response.offset
            if response.flags & 1:
                break
            if not response.payload:
                raise FrameError("empty non-final READ response")
        if len(out) != expected_size:
            raise FrameError("download length does not match STAT")
        result = bytes(out)
        if destination is not None:
            destination.write_bytes(result)
        return result

    def upload_file(self, source: Path, target: str, signature_file: Optional[Path] = None) -> Frame:
        normalized = normalize_remote_path(target, operation="write")
        content = source.read_bytes()
        is_app = normalized.lower().endswith(".ftx1app")
        limit = MAX_APP_BYTES if is_app else MAX_DATA_BYTES
        if not content or len(content) > limit:
            raise ValueError(f"file must be 1..{limit} bytes")
        digest = hashlib.sha256(content).digest()
        signature = b""
        if is_app:
            if len(content) < 4 or content[:4] != FXV3_MAGIC:
                raise ValueError("App package must begin with FXV3 header")
            if signature_file is not None:
                signature = signature_file.read_bytes()
                if len(signature) != 64:
                    raise ValueError("detached signature must be 64 bytes")
            else:
                if self.trusted_key_id != 0:
                    raise ValueError("non-zero --key-id requires a 64-byte detached --signature file")
                # v3.1.6a first edition uses SHA-256 + FXV3 header check (Ed25519 is deferred).
                signature = digest + (b"\x00" * 32)
        path = normalized.encode("utf-8")
        begin = bytes((len(path),)) + path + struct.pack("<I", len(content)) + digest + bytes((1 if is_app else 0,))
        operation_timeout = CONFIRM_TIMEOUT_S if self.confirmation_required else ACK_TIMEOUT_S
        operation_retries = 1 if self.confirmation_required else MAX_RETRIES
        self.request(Kind.WRITE_BEGIN, begin, timeout=operation_timeout, retries=operation_retries)
        for offset in range(0, len(content), MAX_DATA):
            self.request(Kind.WRITE_DATA, content[offset:offset + MAX_DATA], offset=offset)
        self.request(Kind.WRITE_END, digest, offset=len(content))
        if is_app:
            install = struct.pack("<I", self.trusted_key_id) + signature
            return self.request(Kind.INSTALL, install, offset=len(content),
                                timeout=operation_timeout, retries=operation_retries)
        return Frame(Kind.ACK, session_id=self.session_id, seq=self.seq, offset=len(content))

    def delete_file(self, remote_path: str) -> Frame:
        normalized = normalize_remote_path(remote_path, operation="delete")
        raw_path = normalized.encode("utf-8")
        timeout = CONFIRM_TIMEOUT_S if self.confirmation_required else ACK_TIMEOUT_S
        retries = 1 if self.confirmation_required else MAX_RETRIES
        return self.request(Kind.DELETE, bytes((len(raw_path),)) + raw_path,
                            timeout=timeout, retries=retries)

    def close(self) -> None:
        if self.session_id:
            try:
                self.request(Kind.CLOSE, retries=1)
            except (FrameError, TimeoutError):
                pass
            self.session_id = 0
        if self.serial_mode and self.port is not None:
            self.port.close()
            self.port = None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="HRI CDC serial port, such as COM7 or /dev/ttyACM0")
    parser.add_argument("--auto-port", action="store_true",
                        help=f"auto-select single USB CDC port VID={HRI_VID:#06x} PID={HRI_PID:#06x}")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--list", nargs="?", const="FTX-1/APP", metavar="REMOTE_DIR",
                        help="list FTX-1/APP or subdirectory")
    parser.add_argument("--download", metavar="REMOTE_PATH", help="download one allowlisted file")
    parser.add_argument("--output", type=Path, help="local destination for --download")
    parser.add_argument("--upload", type=Path, help="upload a data file or .ftx1app")
    parser.add_argument("--target", help="allowlisted radio path for --upload")
    parser.add_argument("--signature", type=Path, help="optional 64-byte detached signature for .ftx1app")
    parser.add_argument("--key-id", type=lambda v: int(v, 0), default=0)
    args = parser.parse_args()
    port = args.port
    if args.auto_port and not port:
        ports = discover_hri_ports()
        if len(ports) != 1:
            parser.error(f"expected 1 YAESU HRI USB CDC port (0x26AA:0x0030), found: {ports}")
        port = ports[0]
    if not port:
        parser.error("--port or --auto-port is required")
    if args.upload and not args.target:
        parser.error("--upload requires --target")
    if args.signature and not args.upload:
        parser.error("--signature requires --upload")
    if args.download and args.upload:
        parser.error("--download and --upload cannot run in one session")

    client = RadioClient(port, args.baud, trusted_key_id=args.key_id)
    try:
        client.connect()
        if args.list is not None:
            for entry in client.list_directory(args.list):
                print(entry)
        if args.download:
            destination = args.output or Path(Path(args.download).name)
            data = client.download_file(args.download, destination)
            print(f"downloaded {len(data)} bytes to {destination}")
        if args.upload:
            response = client.upload_file(args.upload, args.target, args.signature)
            print(f"upload complete: status={format_fsu_status(response.status)}")
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
