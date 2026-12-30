#!/usr/bin/env python3
"""Run a one-command USB/HRI self-test against the FTX-1 FSX file service."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime
import hashlib
import json
from pathlib import Path
import struct
import sys
import time
import zlib
from typing import Any, Callable, Optional

HRI_VID = 0x26AA
HRI_PID = 0x0030
HRI_STX = 0x01
HRI_ETX = 0x04
HRI_COMMAND = "Z"
FSU_MAGIC = b"FSU1"
FSU_VERSION = 1
FXV3_MAGIC = b"FXV3"
MAX_DATA = 238
MAX_INNER = 24 + MAX_DATA + 4
MAX_APP_BYTES = 1_048_576
MAX_DATA_FILE_BYTES = 4_194_304
SEQUENCE_EPOCH_S = 1_796_083_200  # 2026-12-01T00:00:00Z，与网页客户端一致
READBACK_TEST_PATH = "FTX-1/APP/DATA/FSXTEST.TXT"
READBACK_TEST_DATA = b"FTX-1 FSX READBACK TEST 3.1.6l".ljust(64, b"\x00")
HEADER = struct.Struct("<4sBBHIIIHH")

KINDS = {
    "HELLO": 1, "OPEN": 2, "LIST": 3, "STAT": 4, "READ": 5,
    "WRITE_BEGIN": 6, "WRITE_DATA": 7, "WRITE_END": 8, "INSTALL": 9,
    "DELETE": 10, "SPACE": 12, "CAPS": 14, "CLOSE": 15, "ABORT": 16,
    "ACK": 0x80, "NAK": 0x81,
    "DATA": 0x82, "ENTRY": 0x83, "RESULT": 0x84, "BRIDGE_ERROR": 0xFE,
}
KIND_NAMES = {value: key for key, value in KINDS.items()}
INNER_KINDS = frozenset(value for name, value in KINDS.items() if name != "BRIDGE_ERROR")
KNOWN_STATUSES = frozenset(range(13))
EXPECTED_RESPONSES = {
    KINDS["LIST"]: KINDS["ENTRY"], KINDS["READ"]: KINDS["DATA"],
    KINDS["INSTALL"]: KINDS["RESULT"], KINDS["DELETE"]: KINDS["ACK"],
    KINDS["SPACE"]: KINDS["ACK"],
}
RESPONSE_KINDS = frozenset({KINDS["ACK"], KINDS["NAK"], KINDS["DATA"],
                            KINDS["ENTRY"], KINDS["RESULT"]})

BRIDGE_REASONS = {
    1: "桥已关闭。请先让电台进入 DISPLAY 的 FSX 桌面。",
    2: "MAIN 桥接收队列忙。请稍后重试，并确认电台停在 FSX 桌面。",
    3: "HRI Z 负载超过 266 字节上限。",
    4: "MAIN 与 DISPLAY 之间的 SCI1 内部链路报错。",
    5: "MAIN 桥 RAM 金丝雀异常，通道已关闭。",
}
FSU_REASONS = {
    0: "OK",
    1: "FSU1 帧格式错误。",
    2: "FSU1 CRC32 校验失败。",
    3: "会话无效或已过期。",
    4: "平台忙、目标文件已存在，或 SD 卡正忙；可能有 App 正在运行。",
    5: "电台屏幕确认被取消或等待确认超时。",
    6: "路径不在允许范围内，或同名文件已存在。",
    7: "会话流量或存储空间不足。",
    8: "SD 卡读写错误。",
    9: ".ftx1app 的 FXV3 包头无效或 SHA-256 不匹配。",
    10: "签名或校验和无效。",
    11: "不支持此操作或版本。",
    12: "写入偏移或请求序列无效。",
}
BUSY_BACKOFF_S = (0.2, 0.4, 0.8, 1.6, 2.0)
@dataclass(frozen=True)
class Frame:
    kind: int
    flags: int = 0
    session_id: int = 0
    seq: int = 0
    offset: int = 0
    payload: bytes = b""
    status: int = 0


class SelfTestError(Exception):
    pass


class NoSmallReadableFile(SelfTestError):
    pass


class StepSkipped(SelfTestError):
    pass


class ProtocolError(SelfTestError):
    pass


class TransportTimeout(SelfTestError):
    pass


class BridgeError(SelfTestError):
    def __init__(self, code: int) -> None:
        self.code = code
        self.reason = BRIDGE_REASONS.get(code, f"未识别的 BRIDGE 状态码 {code}。")
        super().__init__(f"BRIDGE {code}: {self.reason}")


class FsuError(SelfTestError):
    def __init__(self, code: int) -> None:
        self.code = code
        self.reason = FSU_REASONS.get(code, f"未识别的 FSU 状态码 {code}。")
        super().__init__(f"FSU {code}: {self.reason}")


class WindowDowngrade(Exception):
    """A concurrent bridge BUSY requires restarting the write serially."""


def encode_inner(frame: Frame) -> bytes:
    if frame.kind not in INNER_KINDS or frame.status not in KNOWN_STATUSES:
        raise ProtocolError("FSU1 kind 或 status 无效")
    if not isinstance(frame.flags, int) or frame.flags < 0 or frame.flags & ~1:
        raise ProtocolError("FSU1 flags 超出支持范围")
    if any(not isinstance(value, int) or not 0 <= value <= 0xFFFFFFFF
           for value in (frame.session_id, frame.seq, frame.offset)):
        raise ProtocolError("FSU1 32 位字段无效")
    if not isinstance(frame.payload, bytes) or len(frame.payload) > MAX_DATA:
        raise ProtocolError(f"FSU1 payload 超过 {MAX_DATA} 字节或类型无效")
    body = HEADER.pack(
        FSU_MAGIC, FSU_VERSION, frame.kind, frame.flags,
        frame.session_id, frame.seq, frame.offset, len(frame.payload), frame.status,
    ) + frame.payload
    return body + struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF)


def decode_inner(data: bytes) -> Frame:
    if len(data) < HEADER.size + 4:
        raise ProtocolError("FSU1 帧过短")
    magic, version, kind, flags, sid, seq, offset, payload_len, status = HEADER.unpack_from(data)
    if magic != FSU_MAGIC or version != FSU_VERSION:
        raise ProtocolError("FSU1 magic 或版本错误")
    if (kind not in INNER_KINDS or status not in KNOWN_STATUSES or flags & ~1
            or payload_len > MAX_DATA or len(data) != HEADER.size + payload_len + 4):
        raise ProtocolError("FSU1 版本、kind、flags、status 或 payload 长度无效")
    if struct.unpack_from("<I", data, len(data) - 4)[0] != (zlib.crc32(data[:-4]) & 0xFFFFFFFF):
        raise ProtocolError("FSU1 CRC32 校验失败")
    return Frame(kind, flags, sid, seq, offset, data[HEADER.size:-4], status)


def encode_hri(payload: bytes) -> bytes:
    if len(payload) > MAX_INNER:
        raise ProtocolError("HRI Z 负载超过限制")
    prefix = bytes((HRI_STX, ord(HRI_COMMAND))) + f"{len(payload):04X}".encode("ascii")
    prefix += payload + bytes((HRI_ETX,))
    return prefix + f"{sum(prefix) & 0xFF:02X}".encode("ascii")


def decode_hri(data: bytes) -> tuple[str, bytes]:
    if len(data) < 9 or data[0] != HRI_STX:
        raise ProtocolError("HRI 起始符错误或帧过短")
    try:
        command = chr(data[1])
        length_text = data[2:6].decode("ascii")
        checksum_text = data[-2:].decode("ascii")
        if any(ch not in "0123456789ABCDEF" for ch in length_text + checksum_text):
            raise ValueError
        payload_len = int(length_text, 16)
        checksum = int(checksum_text, 16)
        if payload_len > MAX_INNER:
            raise ValueError
    except (UnicodeDecodeError, ValueError) as exc:
        raise ProtocolError("HRI 长度或校验字段格式错误") from exc
    if len(data) != payload_len + 9 or data[6 + payload_len] != HRI_ETX:
        raise ProtocolError("HRI 长度或结束符错误")
    if sum(data[:7 + payload_len]) & 0xFF != checksum:
        raise ProtocolError("HRI checksum 校验失败")
    if command != HRI_COMMAND:
        raise ProtocolError(f"HRI 命令不是 Z，而是 {command!r}")
    return command, data[6:6 + payload_len]


def decode_wire(data: bytes) -> Frame:
    _, payload = decode_hri(data)
    if len(payload) == 1 and payload[0] in BRIDGE_REASONS:
        return Frame(KINDS["BRIDGE_ERROR"], status=payload[0])
    return decode_inner(payload)


def normalize_remote_path(path: str, operation: str) -> str:
    if not path or "\x00" in path:
        raise ProtocolError("远端路径为空或无效")
    encoded = path.encode("utf-8")
    if len(encoded) > 128 or path.startswith(("/", "\\")) or ":" in path:
        raise ProtocolError("远端路径是绝对路径、盘符路径或过长")
    parts = path.replace("\\", "/").split("/")
    if len(parts) > 8 or any(part in ("", ".", "..") for part in parts):
        raise ProtocolError("远端路径包含空段、越界段或目录回退")
    if any(len(part.encode("utf-8")) > 64 for part in parts):
        raise ProtocolError("远端路径段过长")
    if any(any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in part) for part in parts):
        raise ProtocolError("远端路径包含控制字符")
    folded = [part.upper() for part in parts]
    if folded[:2] != ["FTX-1", "APP"]:
        raise ProtocolError("远端路径不在 FTX-1/APP 允许范围内")
    if any(part.startswith(".OTA-") or part.endswith((".PART", ".TMP")) for part in folded[2:]):
        raise ProtocolError("远端路径指向服务临时文件")
    if len(parts) == 2:
        if operation not in ("list", "stat"):
            raise ProtocolError("APP 根目录不能作为文件操作")
        return "FTX-1/APP"
    if len(parts) == 3 and folded[2].endswith(".FTX1APP"):
        if operation not in ("read", "write", "stat", "list", "delete"):
            raise ProtocolError("应用包不支持此操作")
        return "/".join(("FTX-1", "APP", parts[2]))
    if len(parts) >= 3 and folded[2] == "DATA":
        if operation not in ("read", "write", "stat", "list", "delete"):
            raise ProtocolError("DATA 路径不支持此操作")
        if len(parts) == 3 and operation not in ("list", "stat"):
            raise ProtocolError("DATA 根目录不是文件")
        if any(part in ("UI", "SWAP.BIN", "FSX.LOG", "BUILD.ID") for part in folded[2:]):
            raise ProtocolError("路径由平台保留，不对 USB 文件通道开放")
        return "/".join(("FTX-1", "APP", *parts[2:]))
    raise ProtocolError("远端路径不在应用包或 DATA 白名单内")


def stalls_usb_transfer(payload_len: int) -> bool:
    """整帧为 64 B 整倍数时没有短包结尾，MAIN 不会完成接收，还会吞掉下一帧。"""
    return (payload_len + 37) % 64 == 0


def split_chunks(content: bytes) -> list[tuple[bytes, int]]:
    chunks: list[tuple[bytes, int]] = []
    offset = 0
    while offset < len(content):
        part = content[offset:offset + MAX_DATA]
        if stalls_usb_transfer(len(part)):
            part = part[:-1]
        chunks.append((part, offset))
        offset += len(part)
    return chunks


def path_payload(path: str) -> bytes:
    raw = path.encode("utf-8")
    if len(raw) > 128:
        raise ProtocolError("远端路径过长")
    payload = bytes((len(raw),)) + raw
    # 平台按长度前缀解析路径并忽略尾随字节，补 1 字节即可避开 64 B 整倍数。
    return payload + b"\x00" if stalls_usb_transfer(len(payload)) else payload


class SerialLink:
    """Small framed reader that retains the exact HRI wire bytes for the log."""

    def __init__(self, serial_port: Any) -> None:
        self.port = serial_port
        self.rx_buffer = bytearray()
        self.raw_rx_events: list[dict[str, str]] = []
        self.raw_rx_cursor = 0

    def take_raw_received(self) -> list[dict[str, str]]:
        received = self.raw_rx_events[self.raw_rx_cursor:]
        self.raw_rx_cursor = len(self.raw_rx_events)
        return received

    def _record_received(self, data: bytes) -> None:
        if data:
            self.raw_rx_events.append({
                "received_at": datetime.now().astimezone().isoformat(timespec="milliseconds"),
                "bytes_hex": data.hex().upper(),
            })

    def capture_available(self) -> None:
        try:
            waiting = int(getattr(self.port, "in_waiting", 0))
            while waiting > 0:
                data = self.port.read(waiting)
                if not data:
                    break
                self._record_received(data)
                waiting = int(getattr(self.port, "in_waiting", 0))
        except Exception:
            pass

    def write(self, data: bytes) -> None:
        self.port.write(data)
        if hasattr(self.port, "flush"):
            self.port.flush()

    def _extract_wire(self) -> Optional[bytes]:
        while self.rx_buffer:
            start = self.rx_buffer.find(bytes((HRI_STX,)))
            if start < 0:
                self.rx_buffer.clear()
                return None
            if start:
                del self.rx_buffer[:start]
            if len(self.rx_buffer) < 6:
                return None
            length_text = bytes(self.rx_buffer[2:6])
            if any(ch not in b"0123456789ABCDEF" for ch in length_text):
                del self.rx_buffer[0]
                continue
            payload_len = int(length_text, 16)
            if payload_len > MAX_INNER:
                del self.rx_buffer[0]
                continue
            total = payload_len + 9
            if len(self.rx_buffer) < total:
                return None
            raw = bytes(self.rx_buffer[:total])
            del self.rx_buffer[:total]
            return raw
        return None

    def read_wire(self, deadline: float) -> bytes:
        while time.monotonic() < deadline:
            raw = self._extract_wire()
            if raw is not None:
                return raw
            chunk = self.port.read(1)
            if chunk:
                self._record_received(chunk)
                self.rx_buffer.extend(chunk)
                if len(self.rx_buffer) > 4096:
                    start = self.rx_buffer.rfind(bytes((HRI_STX,)))
                    self.rx_buffer[:] = self.rx_buffer[start:] if start >= 0 else b""
            else:
                time.sleep(min(0.002, max(0.0, deadline - time.monotonic())))
        raw = self._extract_wire()
        if raw is not None:
            return raw
        raise TransportTimeout("等待响应超时")


class RpcClient:
    def __init__(self, link: SerialLink, timeout_s: float, retries: int,
                 busy_retries: int, backoff: tuple[float, ...] = BUSY_BACKOFF_S) -> None:
        self.link = link
        self.timeout_s = timeout_s
        self.retries = retries
        self.busy_retries = busy_retries
        self.backoff = backoff
        # 电台在旧会话未关闭时会拒绝不大于上一帧的序号，因此从时钟起始。
        self.seq = int(max(0.0, time.time() - SEQUENCE_EPOCH_S) * 100) & 0xFFFFFFFF
        self.session_id = 0
        self.ack_times: list[tuple[float, int]] = []
        self.step_name = "setup"
        self.events: list[dict[str, Any]] = []
        self.reopen_session: Optional[Callable[[], None]] = None
        self.ignored_response_seqs: set[int] = set()

    def _read_wire(self, deadline: float) -> bytes:
        while True:
            response_wire = self.link.read_wire(deadline)
            try:
                frame = decode_wire(response_wire)
            except ProtocolError:
                return response_wire
            if frame.kind != KINDS["BRIDGE_ERROR"] and frame.seq in self.ignored_response_seqs:
                self.ignored_response_seqs.remove(frame.seq)
                received = self.link.take_raw_received()
                event = next((item for item in reversed(self.events)
                              if item.get("seq") == frame.seq
                              and item.get("outcome") == "ACK_INFERRED"), None)
                if event is not None:
                    event["late_response_ignored"] = True
                    event["late_response_frame_hex"] = response_wire.hex().upper()
                    event["raw_received"].extend(received)
                else:
                    self.events.append({
                        "index": len(self.events) + 1, "step": self.step_name,
                        "operation": "WRITE_DATA_LATE", "seq": frame.seq,
                        "request_frame_hex": None,
                        "response_frame_hex": response_wire.hex().upper(),
                        "response_received_at": received[-1]["received_at"] if received else None,
                        "elapsed_ms": 0, "bridge_status_code": None,
                        "bridge_status_reason": None, "fsu_status_code": frame.status,
                        "fsu_status_reason": FSU_REASONS.get(frame.status),
                        "response_kind": KIND_NAMES.get(frame.kind),
                        "response_seq": frame.seq, "outcome": "LATE_RESPONSE_IGNORED",
                        "reason": "该序号已由累计偏移确认，迟到响应不重复记为请求结果",
                        "raw_received": received,
                    })
                continue
            return response_wire

    def _record(self, operation: str, seq: int, request_wire: bytes,
                response_wire: Optional[bytes], elapsed_s: float, outcome: str,
                reason: Optional[str] = None, frame: Optional[Frame] = None,
                bridge_code: Optional[int] = None) -> None:
        raw_received = self.link.take_raw_received()
        response_received_at = None
        if response_wire is not None:
            response_received_at = (
                raw_received[-1]["received_at"] if raw_received
                else datetime.now().astimezone().isoformat(timespec="milliseconds")
            )
        self.events.append({
            "index": len(self.events) + 1,
            "step": self.step_name,
            "operation": operation,
            "seq": seq,
            "request_frame_hex": request_wire.hex().upper(),
            "response_frame_hex": response_wire.hex().upper() if response_wire is not None else None,
            "response_received_at": response_received_at,
            "elapsed_ms": round(elapsed_s * 1000, 3),
            "bridge_status_code": bridge_code,
            "bridge_status_reason": BRIDGE_REASONS.get(bridge_code) if bridge_code is not None else None,
            "fsu_status_code": frame.status if frame is not None and frame.kind != KINDS["BRIDGE_ERROR"] else None,
            "fsu_status_reason": FSU_REASONS.get(frame.status) if frame is not None and frame.kind != KINDS["BRIDGE_ERROR"] else None,
            "response_kind": KIND_NAMES.get(frame.kind, f"0x{frame.kind:02X}") if frame is not None else None,
            "response_seq": frame.seq if frame is not None and frame.kind != KINDS["BRIDGE_ERROR"] else None,
            "outcome": outcome,
            "reason": reason,
            "raw_received": raw_received,
        })

    def request(self, kind: int, payload: bytes = b"", offset: int = 0,
                timeout_s: Optional[float] = None, retries: Optional[int] = None) -> Frame:
        timeout = self.timeout_s if timeout_s is None else timeout_s
        retry_count = self.retries if retries is None else retries
        if stalls_usb_transfer(len(payload)):
            raise ProtocolError("请求整帧长度是 64 字节的整倍数，MAIN 无法接收；请将文件名增减 1 个字符")
        busy_round = 0
        session_retry = 0
        stale_released = False
        while True:
            self.seq = (self.seq + 1) & 0xFFFFFFFF
            request = Frame(kind, session_id=self.session_id, seq=self.seq, offset=offset, payload=payload)
            wire = encode_hri(encode_inner(request))
            timeout_attempt = 0
            bridge_busy_count = 0
            while True:
                started = time.monotonic()
                try:
                    self.link.write(wire)
                    response_wire = self._read_wire(started + timeout)
                except TransportTimeout as exc:
                    elapsed = time.monotonic() - started
                    self._record(KIND_NAMES.get(kind, f"0x{kind:02X}"), request.seq,
                                 wire, None, elapsed, "TIMEOUT", str(exc))
                    if timeout_attempt < retry_count:
                        delay = self.backoff[min(timeout_attempt, len(self.backoff) - 1)] if self.backoff else 0
                        timeout_attempt += 1
                        if delay:
                            time.sleep(delay)
                        continue
                    raise TransportTimeout(
                        f"请求 {request.seq} 等待响应超时（已尝试 {timeout_attempt + 1} 次）。"
                    ) from exc
                except Exception as exc:
                    elapsed = time.monotonic() - started
                    self._record(KIND_NAMES.get(kind, f"0x{kind:02X}"), request.seq,
                                 wire, None, elapsed, "TRANSPORT_ERROR", str(exc))
                    raise SelfTestError(f"串口传输失败：{exc}") from exc

                try:
                    frame = decode_wire(response_wire)
                except ProtocolError as exc:
                    self._record(KIND_NAMES.get(kind, f"0x{kind:02X}"), request.seq,
                                 wire, response_wire, time.monotonic() - started,
                                 "PROTOCOL_ERROR", str(exc))
                    raise
                elapsed = time.monotonic() - started
                if frame.kind == KINDS["BRIDGE_ERROR"]:
                    code = frame.status
                    self._record(KIND_NAMES.get(kind, f"0x{kind:02X}"), request.seq,
                                 wire, response_wire, elapsed, "BRIDGE_ERROR",
                                 BRIDGE_REASONS.get(code, f"BRIDGE 状态码 {code}"), frame, code)
                    if code == 2 and bridge_busy_count < self.busy_retries:
                        delay = self.backoff[min(bridge_busy_count, len(self.backoff) - 1)] if self.backoff else 0
                        bridge_busy_count += 1
                        if delay:
                            time.sleep(delay)
                        continue
                    raise BridgeError(code)
                if frame.seq != request.seq:
                    reason = f"响应序号 {frame.seq} 与请求序号 {request.seq} 不匹配"
                    self._record(KIND_NAMES.get(kind, f"0x{kind:02X}"), request.seq,
                                 wire, response_wire, elapsed, "PROTOCOL_ERROR", reason, frame)
                    raise ProtocolError(reason)
                invalid_reason = None
                if frame.kind not in RESPONSE_KINDS:
                    invalid_reason = "收到未定义的 FSU1 响应 kind"
                elif frame.kind == KINDS["NAK"]:
                    if frame.status == 0 or frame.flags != 0 or frame.payload:
                        invalid_reason = "NAK 的 status、flags 或 payload 无效"
                elif frame.kind != EXPECTED_RESPONSES.get(kind, KINDS["ACK"]):
                    invalid_reason = f"收到意外的 FSU1 响应 kind {frame.kind}"
                elif frame.status != 0:
                    invalid_reason = "非 NAK 响应的 FSU1 status 不为 OK"
                elif frame.kind == KINDS["ACK"] and frame.flags != 0:
                    invalid_reason = "ACK 不应设置 FINAL 标志"
                if invalid_reason is None:
                    if kind == KINDS["OPEN"] and frame.kind != KINDS["NAK"]:
                        if frame.session_id == 0:
                            invalid_reason = "OPEN 响应缺少会话 ID"
                    elif kind == KINDS["CLOSE"] and frame.kind != KINDS["NAK"]:
                        if frame.session_id != 0:
                            invalid_reason = "CLOSE 响应没有销毁会话"
                    elif kind == KINDS["OPEN"] and frame.status == 4:
                        pass  # BUSY 会带上占用中的旧会话号，供下面释放。
                    elif frame.session_id not in (0, request.session_id):
                        invalid_reason = "FSU1 响应会话 ID 与当前会话不匹配"
                if invalid_reason:
                    self._record(KIND_NAMES.get(kind, f"0x{kind:02X}"), request.seq,
                                 wire, response_wire, elapsed, "PROTOCOL_ERROR", invalid_reason, frame)
                    raise ProtocolError(invalid_reason)
                is_busy = frame.kind == KINDS["NAK"] and frame.status == 4
                if is_busy:
                    self._record(KIND_NAMES.get(kind, f"0x{kind:02X}"), request.seq,
                                 wire, response_wire, elapsed, "FSU_BUSY", FSU_REASONS[4], frame)
                    if kind == KINDS["OPEN"] and frame.session_id != 0 and not stale_released:
                        stale_released = True
                        self.session_id = frame.session_id
                        try:
                            self.request(KINDS["ABORT"], retries=0)
                        finally:
                            self.session_id = 0
                        break
                    if busy_round < self.busy_retries:
                        delay = self.backoff[min(busy_round, len(self.backoff) - 1)] if self.backoff else 0
                        busy_round += 1
                        if delay:
                            time.sleep(delay)
                        break
                    raise FsuError(frame.status)
                if frame.kind == KINDS["NAK"]:
                    self._record(KIND_NAMES.get(kind, f"0x{kind:02X}"), request.seq,
                                 wire, response_wire, elapsed, "FSU_ERROR",
                                 FSU_REASONS.get(frame.status, f"FSU 状态码 {frame.status}"), frame)
                    if (frame.status == 3 and session_retry == 0 and self.reopen_session
                            and kind not in (KINDS["HELLO"], KINDS["OPEN"])):
                        session_retry += 1
                        self.reopen_session()
                        break
                    raise FsuError(frame.status)
                self._record(KIND_NAMES.get(kind, f"0x{kind:02X}"), request.seq,
                             wire, response_wire, elapsed, "PASS", None, frame)
                return frame
            # A FSU_BUSY response consumed its sequence; retry with a fresh one.

    def request_window(self, chunks: list[tuple[bytes, int]], window: int,
                       gap_s: float = 0.0) -> list[float]:
        if not 1 <= window <= 2:
            raise ValueError("WRITE_DATA 窗口必须在 1..2 范围内")
        if not chunks:
            return []

        pending: dict[int, dict[str, Any]] = {}
        durations: list[Optional[float]] = [None] * len(chunks)
        next_index = 0
        acked_offset = 0
        ack_source_seq = 0
        acked_at = 0.0

        def send_available() -> None:
            nonlocal next_index
            while next_index < len(chunks) and len(pending) < window:
                # MAIN 原厂 HRI 收帧要求一次 USB 传输恰好一帧，连续写入会被合并后整体丢弃。
                if pending and gap_s > 0:
                    time.sleep(gap_s)
                payload, offset = chunks[next_index]
                self.seq = (self.seq + 1) & 0xFFFFFFFF
                request = Frame(KINDS["WRITE_DATA"], session_id=self.session_id,
                                seq=self.seq, offset=offset, payload=payload)
                wire = encode_hri(encode_inner(request))
                started = time.monotonic()
                try:
                    self.link.write(wire)
                except Exception as exc:
                    self._record("WRITE_DATA", request.seq, wire, None,
                                 time.monotonic() - started, "TRANSPORT_ERROR", str(exc))
                    raise SelfTestError(f"串口传输失败：{exc}") from exc
                pending[request.seq] = {
                    "request": request, "wire": wire, "index": next_index,
                    "started": started, "deadline": started + self.timeout_s,
                    "retries": 0, "bridge_retries": 0, "fsu_busy_retries": 0,
                    "total_elapsed": 0.0,
                }
                next_index += 1

        def drain_after_bridge_busy(busy_seq: int, busy: dict[str, Any],
                                    response_wire: bytes, frame: Frame) -> None:
            code = frame.status
            self._record("WRITE_DATA", busy_seq, busy["wire"], response_wire,
                         time.monotonic() - busy["started"], "BRIDGE_ERROR",
                         BRIDGE_REASONS.get(code, f"BRIDGE 状态码 {code}"), frame, code)
            deadline = time.monotonic() + self.timeout_s
            while pending:
                try:
                    drained_wire = self._read_wire(deadline)
                except TransportTimeout:
                    break
                drained = decode_wire(drained_wire)
                if drained.kind == KINDS["BRIDGE_ERROR"]:
                    drained_seq = min(pending)
                    task = pending.pop(drained_seq)
                    self._record("WRITE_DATA", drained_seq, task["wire"], drained_wire,
                                 time.monotonic() - task["started"], "BRIDGE_ERROR",
                                 BRIDGE_REASONS.get(drained.status, f"BRIDGE 状态码 {drained.status}"),
                                 drained, drained.status)
                    continue
                task = pending.pop(drained.seq, None)
                if task is None:
                    continue
                if drained.kind == KINDS["NAK"]:
                    outcome = "FSU_BUSY" if drained.status == 4 else "FSU_ERROR"
                    reason = FSU_REASONS.get(drained.status, f"FSU 状态码 {drained.status}")
                else:
                    outcome, reason = "WINDOW_DRAINED", "并发 BUSY 后排空在途回复，随后重启为串行上传"
                self._record("WRITE_DATA", drained.seq, task["wire"], drained_wire,
                             time.monotonic() - task["started"], outcome, reason, drained)
            self.ignored_response_seqs.update(pending)
            pending.clear()

        send_available()
        while pending:
            deadline = max(task["deadline"] for task in pending.values())
            try:
                response_wire = self._read_wire(deadline)
            except TransportTimeout:
                now = time.monotonic()
                inferable = [
                    seq for seq, task in pending.items()
                    if seq < ack_source_seq
                    and task["request"].offset + len(task["request"].payload) <= acked_offset
                ]
                for seq in inferable:
                    task = pending.pop(seq)
                    elapsed = task["total_elapsed"] + max(0.0, acked_at - task["started"])
                    self._record("WRITE_DATA", seq, task["wire"], None, elapsed,
                                 "ACK_INFERRED", "后续 WRITE_DATA ACK 的累计偏移已确认此块写入")
                    durations[task["index"]] = elapsed
                    self.ignored_response_seqs.add(seq)
                if not pending:
                    send_available()
                    continue
                expired = [seq for seq, task in pending.items() if task["deadline"] <= now]
                if not expired:
                    continue
                seq = max(pending)
                task = pending[seq]
                elapsed = max(0.0, now - task["started"])
                if task["retries"] >= self.retries:
                    self._record("WRITE_DATA", seq, task["wire"], None,
                                 task["total_elapsed"] + elapsed,
                                 "TIMEOUT", "WRITE_DATA 窗口末端请求等待响应超时")
                    self.ignored_response_seqs.add(seq)
                    raise TransportTimeout(f"WRITE_DATA 请求 {seq} 等待响应超时。")
                self._record("WRITE_DATA", seq, task["wire"], None, elapsed, "TIMEOUT",
                             "WRITE_DATA 超时，使用相同序号和偏移重试")
                task["total_elapsed"] += elapsed
                delay = self.backoff[min(task["retries"], len(self.backoff) - 1)] if self.backoff else 0
                task["retries"] += 1
                if delay:
                    time.sleep(delay)
                    task["total_elapsed"] += delay
                task["started"] = time.monotonic()
                task["deadline"] = task["started"] + self.timeout_s
                try:
                    self.link.write(task["wire"])
                except Exception as exc:
                    self._record("WRITE_DATA", seq, task["wire"], None,
                                 time.monotonic() - task["started"], "TRANSPORT_ERROR", str(exc))
                    raise SelfTestError(f"串口传输失败：{exc}") from exc
                continue

            try:
                frame = decode_wire(response_wire)
            except ProtocolError as exc:
                seq = min(pending)
                task = pending.pop(seq)
                self._record("WRITE_DATA", seq, task["wire"], response_wire,
                             time.monotonic() - task["started"], "PROTOCOL_ERROR", str(exc))
                self.ignored_response_seqs.update(pending)
                raise
            if frame.kind == KINDS["BRIDGE_ERROR"]:
                if not pending:
                    raise ProtocolError("收到没有对应 WRITE_DATA 请求的 BRIDGE 响应")
                seq = min(pending)
                task = pending.pop(seq)
                if frame.status == 2 and window > 1:
                    drain_after_bridge_busy(seq, task, response_wire, frame)
                    raise WindowDowngrade()
                if frame.status == 2 and task["bridge_retries"] < self.busy_retries:
                    delay_index = task["bridge_retries"]
                    task["bridge_retries"] += 1
                    elapsed = time.monotonic() - task["started"]
                    task["total_elapsed"] += elapsed
                    self._record("WRITE_DATA", seq, task["wire"], response_wire,
                                 elapsed, "BRIDGE_ERROR",
                                 BRIDGE_REASONS.get(frame.status), frame, frame.status)
                    delay = self.backoff[min(delay_index, len(self.backoff) - 1)] if self.backoff else 0
                    if delay:
                        time.sleep(delay)
                        task["total_elapsed"] += delay
                    task["started"] = time.monotonic()
                    task["deadline"] = task["started"] + self.timeout_s
                    pending[seq] = task
                    try:
                        self.link.write(task["wire"])
                    except Exception as exc:
                        self._record("WRITE_DATA", seq, task["wire"], None,
                                     time.monotonic() - task["started"], "TRANSPORT_ERROR", str(exc))
                        raise SelfTestError(f"串口传输失败：{exc}") from exc
                    continue
                self._record("WRITE_DATA", seq, task["wire"], response_wire,
                             time.monotonic() - task["started"], "BRIDGE_ERROR",
                             BRIDGE_REASONS.get(frame.status, f"BRIDGE 状态码 {frame.status}"),
                             frame, frame.status)
                self.ignored_response_seqs.update(pending)
                raise BridgeError(frame.status)

            task = pending.pop(frame.seq, None)
            if task is None:
                raise ProtocolError(f"WRITE_DATA 收到未知响应序号 {frame.seq}")
            request = task["request"]
            elapsed = time.monotonic() - task["started"]
            if frame.session_id not in (0, request.session_id):
                reason = "WRITE_DATA 响应会话 ID 与当前会话不匹配"
                self._record("WRITE_DATA", request.seq, task["wire"], response_wire,
                             elapsed, "PROTOCOL_ERROR", reason, frame)
                raise ProtocolError(reason)
            if frame.kind == KINDS["NAK"]:
                if frame.status == 0 or frame.flags != 0 or frame.payload:
                    reason = "WRITE_DATA NAK 的 status、flags 或 payload 无效"
                    self._record("WRITE_DATA", request.seq, task["wire"], response_wire,
                                 elapsed, "PROTOCOL_ERROR", reason, frame)
                    raise ProtocolError(reason)
                outcome = "FSU_BUSY" if frame.status == 4 else "FSU_ERROR"
                reason = FSU_REASONS.get(frame.status, f"FSU 状态码 {frame.status}")
                self._record("WRITE_DATA", request.seq, task["wire"], response_wire,
                             elapsed, outcome, reason, frame)
                if (frame.status == 4 and window == 1
                        and task["fsu_busy_retries"] < self.busy_retries):
                    delay_index = task["fsu_busy_retries"]
                    task["fsu_busy_retries"] += 1
                    task["total_elapsed"] += elapsed
                    delay = self.backoff[min(delay_index, len(self.backoff) - 1)] if self.backoff else 0
                    if delay:
                        time.sleep(delay)
                        task["total_elapsed"] += delay
                    self.seq = (self.seq + 1) & 0xFFFFFFFF
                    retry = Frame(KINDS["WRITE_DATA"], session_id=self.session_id,
                                  seq=self.seq, offset=request.offset, payload=request.payload)
                    task.update({
                        "request": retry, "wire": encode_hri(encode_inner(retry)),
                        "started": time.monotonic(),
                        "deadline": time.monotonic() + self.timeout_s,
                    })
                    pending[retry.seq] = task
                    try:
                        self.link.write(task["wire"])
                    except Exception as exc:
                        self._record("WRITE_DATA", retry.seq, task["wire"], None,
                                     time.monotonic() - task["started"], "TRANSPORT_ERROR", str(exc))
                        raise SelfTestError(f"串口传输失败：{exc}") from exc
                    continue
                self.ignored_response_seqs.update(pending)
                raise FsuError(frame.status)
            expected_offset = request.offset + len(request.payload)
            if (frame.kind != KINDS["ACK"] or frame.status != 0 or frame.flags != 0
                    or frame.payload or frame.offset != expected_offset):
                reason = "WRITE_DATA 响应 kind、状态、flags 或确认偏移无效"
                self._record("WRITE_DATA", request.seq, task["wire"], response_wire,
                             elapsed, "PROTOCOL_ERROR", reason, frame)
                raise ProtocolError(reason)
            self._record("WRITE_DATA", request.seq, task["wire"], response_wire,
                         elapsed, "PASS", None, frame)
            durations[task["index"]] = task["total_elapsed"] + elapsed
            self.ack_times.append((time.monotonic(), expected_offset))
            if frame.offset >= acked_offset:
                acked_offset = frame.offset
                ack_source_seq = frame.seq
                acked_at = time.monotonic()
            send_available()

        if any(duration is None for duration in durations):
            raise ProtocolError("WRITE_DATA 窗口没有完成全部数据块")
        return [float(duration) for duration in durations]


def summarize_bridge_status(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[int, list[dict[str, Any]]] = {}
    for event in events:
        code = event.get("bridge_status_code")
        if code is None:
            continue
        grouped.setdefault(code, []).append({
            "received_at": event.get("response_received_at"),
            "step": event.get("step"),
            "operation": event.get("operation"),
        })
    return [
        {
            "status_code": code,
            "reason": BRIDGE_REASONS.get(code, f"BRIDGE 状态码 {code}"),
            "count": len(occurrences),
            "occurrences": occurrences,
        }
        for code, occurrences in sorted(grouped.items())
    ]


class SelfTestRunner:
    def __init__(self, serial_port: Any, *, timeout_s: float = 0.75,
                 retries: int = 4, busy_retries: int = 5,
                 confirm_timeout_s: float = 65.0, max_read_bytes: int = 4096,
                 read_path: Optional[str] = None, upload_path: Optional[Path] = None,
                 target_path: Optional[str] = None, key_id: int = 0,
                 signature_path: Optional[Path] = None, delete_path: Optional[str] = None,
                 replace: bool = False, bench: bool = False, bench_size: int = 65_536,
                 max_window: int = 1, gap_s: float = 0.02,
                 backoff: tuple[float, ...] = BUSY_BACKOFF_S) -> None:
        self.rpc = RpcClient(SerialLink(serial_port), timeout_s, retries, busy_retries, backoff)
        self.rpc.reopen_session = self._reopen_session
        self.confirm_timeout_s = confirm_timeout_s
        self.max_read_bytes = max_read_bytes
        self.read_path = read_path
        self.upload_path = upload_path
        self.target_path = target_path
        self.key_id = key_id
        self.signature_path = signature_path
        self.delete_path = delete_path
        self.replace = replace
        self.bench = bench
        self.bench_size = bench_size
        self.max_window = max_window
        self.gap_s = gap_s
        self.bench_info: dict[str, Any] = {}
        self.has_data_dir = True
        self.write_info: dict[str, Any] = {}
        self.steps: list[dict[str, Any]] = []
        self.hello_info: dict[str, Any] = {}
        self.hello_values: dict[str, Any] = {}
        self.platform_info: dict[str, Any] = {}
        self.read_info: dict[str, Any] = {}
        self.upload_info: dict[str, Any] = {}
        self.started_at = datetime.now().astimezone().isoformat(timespec="seconds")
        self.finished_at: Optional[str] = None

    def _step(self, name: str, action: Callable[[], Any]) -> bool:
        self.rpc.step_name = name
        started = time.monotonic()
        try:
            detail = action()
        except StepSkipped as exc:
            self._skip(name, str(exc))
            return False
        except Exception as exc:
            self.steps.append({
                "name": name, "status": "FAIL",
                "elapsed_ms": round((time.monotonic() - started) * 1000, 3),
                "reason": str(exc), "error_type": type(exc).__name__,
            })
            return False
        self.steps.append({
            "name": name, "status": "PASS",
            "elapsed_ms": round((time.monotonic() - started) * 1000, 3),
            "detail": detail,
        })
        return True

    def _skip(self, name: str, reason: str) -> None:
        self.steps.append({"name": name, "status": "SKIP", "elapsed_ms": 0, "reason": reason})

    def _hello(self) -> dict[str, Any]:
        frame = self.rpc.request(KINDS["HELLO"])
        if frame.kind != KINDS["ACK"] or frame.session_id != 0 or len(frame.payload) != 12:
            raise ProtocolError("HELLO 响应类型、会话号或 12 字节平台信息不正确")
        version, abi, max_data, window, confirm = struct.unpack("<IHHHH", frame.payload)
        if (abi == 0 or max_data == 0 or max_data > MAX_DATA or not 1 <= window <= 4
                or confirm not in (0, 1)):
            raise ProtocolError("HELLO 平台能力字段无效")
        self.hello_values = {
            "platform_version": version, "abi_version": abi,
            "max_data": max_data, "window": window,
            "screen_confirmation": confirm == 1,
        }
        self.hello_info.update({
            "platform_version": f"v{(version >> 16) & 0xFF}.{(version >> 8) & 0xFF}.{version & 0xFF}",
            "platform_version_hex": f"0x{version:08X}", "abi_version": f"0x{abi:04X}",
            "max_data": max_data, "window": window, "screen_confirmation": confirm == 1,
        })
        if abi != 0x0301 or version < 0x00030106:
            raise ProtocolError(
                f"FSX 平台版本或 ABI 不兼容：{self.hello_info['platform_version']} / "
                f"ABI 0x{abi:04X}，最低要求 v3.1.6a / ABI 0x0301"
            )
        return self.hello_info.copy()

    def _open(self) -> dict[str, Any]:
        frame = self.rpc.request(KINDS["OPEN"], b"W21-WEB-SERIAL")
        if frame.kind != KINDS["ACK"] or frame.session_id == 0 or frame.payload != b"\x01":
            raise ProtocolError("OPEN 未建立有效 FSU1 会话")
        self.rpc.session_id = frame.session_id
        return {"session_id": f"0x{frame.session_id:08X}"}

    def _reopen_session(self) -> None:
        self.rpc.session_id = 0
        self._hello()
        self._open()

    def _caps(self) -> dict[str, Any]:
        frame = self.rpc.request(KINDS["CAPS"])
        if frame.kind != KINDS["ACK"] or len(frame.payload) != 10:
            raise ProtocolError("CAPS 响应类型或长度不正确")
        version, abi, max_data, firmware_write = struct.unpack("<IHHH", frame.payload)
        if (version != self.hello_values.get("platform_version")
                or abi != self.hello_values.get("abi_version")
                or max_data != self.hello_values.get("max_data")
                or firmware_write != 0):
            raise ProtocolError("CAPS 与 HELLO 不一致，或平台声明了固件写入操作")
        self.platform_info.update({
            "platform_version": self.hello_info["platform_version"],
            "platform_version_hex": f"0x{version:08X}", "abi_version": f"0x{abi:04X}",
            "max_data": max_data, "window": self.hello_values["window"],
            "screen_confirmation": self.hello_values["screen_confirmation"],
            "firmware_write_operations": firmware_write,
        })
        return self.platform_info.copy()

    def _list_directory(self, path: str) -> list[str]:
        normalized = normalize_remote_path(path, "list")
        payload = path_payload(normalized)
        entries: list[str] = []
        cursor = 0
        pages = 0
        while True:
            pages += 1
            if pages > 1024:
                raise ProtocolError("LIST 页数超过安全上限")
            frame = self.rpc.request(KINDS["LIST"], payload, offset=cursor)
            if frame.kind != KINDS["ENTRY"]:
                raise ProtocolError(f"LIST 返回 {KIND_NAMES.get(frame.kind, frame.kind)}，预期 ENTRY")
            try:
                page = frame.payload.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ProtocolError("目录项不是有效 UTF-8") from exc
            for raw in page.splitlines():
                if not raw:
                    continue
                is_dir = raw.lower().startswith("[dir]") or raw.endswith("/")
                name = raw[5:].lstrip() if raw[:5].lower() == "[dir]" else raw
                if name.endswith("/"):
                    name = name[:-1]
                if (not name or name in (".", "..") or "/" in name or "\\" in name
                        or "\x00" in name):
                    raise ProtocolError("目录项名称无效")
                entries.append(name + "/" if is_dir else name)
            if frame.flags & 1:
                break
            if frame.offset <= cursor:
                raise ProtocolError("LIST 游标没有前进")
            cursor = frame.offset
        return entries

    def _stat(self, path: str) -> tuple[int, bool]:
        normalized = normalize_remote_path(path, "stat")
        frame = self.rpc.request(KINDS["STAT"], path_payload(normalized))
        if frame.kind != KINDS["ACK"] or len(frame.payload) != 5 or frame.payload[4] > 1:
            raise ProtocolError("STAT 响应字段无效")
        return struct.unpack_from("<I", frame.payload)[0], frame.payload[4] == 1

    def _read_file(self, path: str, size: int) -> bytes:
        normalized = normalize_remote_path(path, "read")
        payload = path_payload(normalized)
        data = bytearray()
        offset = 0
        final_seen = False
        while offset < size or size == 0:
            frame = self.rpc.request(KINDS["READ"], payload, offset=offset)
            if frame.kind != KINDS["DATA"]:
                raise ProtocolError(f"READ 返回 {KIND_NAMES.get(frame.kind, frame.kind)}，预期 DATA")
            next_offset = offset + len(frame.payload)
            if (frame.offset != next_offset or frame.offset > size
                    or (not frame.payload and not frame.flags & 1)
                    or (frame.flags & 1 and frame.offset != size)):
                raise ProtocolError("READ 响应偏移、长度或 FINAL 标志无效")
            data.extend(frame.payload)
            offset = frame.offset
            final_seen = bool(frame.flags & 1)
            if final_seen:
                break
            if not frame.payload:
                raise ProtocolError("READ 返回空的非末帧")
        if len(data) != size or not final_seen:
            raise ProtocolError(f"读取长度 {len(data)} 或 FINAL 标志与 STAT 大小 {size} 不一致")
        return bytes(data)

    def _read_small_file(self, root_entries: list[str]) -> dict[str, Any]:
        candidates: list[str] = []
        directories: list[tuple[str, int]] = []
        for entry in root_entries:
            clean = entry.rstrip("/")
            candidate = f"FTX-1/APP/{clean}"
            if entry.endswith("/"):
                if clean.upper() == "DATA":
                    directories.append((candidate, 0))
            else:
                candidates.append(candidate)

        listed_dirs = 0
        while directories and listed_dirs < 8:
            directory, depth = directories.pop(0)
            try:
                entries = self._list_directory(directory)
            except ProtocolError:
                raise
            listed_dirs += 1
            for entry in entries:
                child = f"{directory}/{entry.rstrip('/')}"
                if entry.endswith("/"):
                    if depth < 2 and listed_dirs + len(directories) < 8:
                        directories.append((child, depth + 1))
                else:
                    candidates.append(child)

        oversized: list[tuple[str, int]] = []
        checked = 0
        for path in candidates[:64]:
            try:
                normalized = normalize_remote_path(path, "stat")
            except ProtocolError:
                continue
            size, is_dir = self._stat(normalized)
            checked += 1
            if is_dir:
                continue
            if size > self.max_read_bytes:
                oversized.append((normalized, size))
                continue
            content = self._read_file(normalized, size)
            self.read_info.update({
                "path": normalized, "size_bytes": size,
                "sha256": hashlib.sha256(content).hexdigest(),
                "stat_candidates_checked": checked,
            })
            return self.read_info.copy()
        message = f"未找到不超过 {self.max_read_bytes} 字节的普通文件（已检查 {checked} 项）。"
        if oversized:
            message += " 可通过 --read-path 指定已知小文件，或提高 --max-read-bytes。"
        else:
            message += " 请准备一个 FTX-1/APP/DATA 下的小文件，或用 --read-path 指定文件。"
        raise NoSmallReadableFile(message)

    def _read_step(self, root_entries: list[str]) -> dict[str, Any]:
        if self.read_path:
            normalized = normalize_remote_path(self.read_path, "stat")
            size, is_dir = self._stat(normalized)
            if is_dir:
                raise SelfTestError(f"--read-path 指向目录：{normalized}")
            if size > self.max_read_bytes:
                raise SelfTestError(
                    f"文件 {normalized} 为 {size} 字节，超过 --max-read-bytes={self.max_read_bytes}。"
                )
            content = self._read_file(normalized, size)
            self.read_info.update({
                "path": normalized, "size_bytes": size,
                "sha256": hashlib.sha256(content).hexdigest(),
                "method": "read-existing-file",
            })
            return self.read_info.copy()

        try:
            selected = self._read_small_file(root_entries)
        except NoSmallReadableFile:
            if not self.has_data_dir:
                raise StepSkipped("卡上没有 FTX-1/APP/DATA 目录；如需读写回环测试，请先在卡上新建该目录")
            if self.hello_values.get("screen_confirmation", True):
                raise StepSkipped(
                    "没有可读小文件；此版本要求屏幕确认，跳过写读删回环。"
                )
            return self._read_write_delete_roundtrip()

        if not self.hello_values.get("screen_confirmation", True):
            selected["roundtrip"] = self._read_write_delete_roundtrip()
            self.read_info.update(selected)
        return self.read_info.copy()

    def _roundtrip_file_exists(self) -> bool:
        name = READBACK_TEST_PATH.rsplit("/", 1)[1].upper()
        entries = self._list_directory("FTX-1/APP/DATA")
        matches = [entry for entry in entries if entry.rstrip("/").upper() == name]
        if any(entry.endswith("/") for entry in matches):
            raise ProtocolError(f"回环测试路径已被目录占用：{READBACK_TEST_PATH}")
        return bool(matches)

    def _remove_roundtrip_file(self) -> None:
        if self._roundtrip_file_exists():
            self._delete(READBACK_TEST_PATH)
        if self._roundtrip_file_exists():
            raise ProtocolError(f"回环测试文件删除后仍出现在 LIST：{READBACK_TEST_PATH}")

    def _write_data_chunks(self, content: bytes, begin: bytes,
                           timeout_s: Optional[float] = None,
                           retries: Optional[int] = None) -> tuple[list[float], int]:
        chunks = split_chunks(content)
        version = self.hello_values.get("platform_version", 0)
        window = (min(self.hello_values.get("window", 1), 2, self.max_window)
                  if version >= 0x00030107 else 1)
        self.write_info = {"initial_window": window, "final_window": window}
        try:
            return self.rpc.request_window(chunks, window, self.gap_s), window
        except (WindowDowngrade, FsuError) as exc:
            if (window == 1 or isinstance(exc, FsuError) and exc.code not in (4, 12)):
                raise
            reason = "BRIDGE BUSY" if isinstance(exc, WindowDowngrade) else f"FSU 状态 {exc.code}"
            self.rpc.request(KINDS["ABORT"], retries=0)
            frame = self.rpc.request(KINDS["WRITE_BEGIN"], begin,
                                     timeout_s=timeout_s, retries=retries)
            if frame.kind != KINDS["ACK"]:
                raise ProtocolError("WRITE_BEGIN 串行回退重启未返回 ACK")
            durations = self.rpc.request_window(chunks, 1)
            self.write_info.update({
                "final_window": 1,
                "window_downgrade": {"from": window, "to": 1, "reason": reason},
            })
            print(f"并发上传收到 {reason}，已重启写入并降为窗口 1。", file=sys.stderr)
            return durations, 1

    def _write_data_file(self, path: str, content: bytes) -> None:
        normalized = normalize_remote_path(path, "write")
        if not normalized.upper().startswith("FTX-1/APP/DATA/"):
            raise ProtocolError("读写回环目标不在 DATA 目录")
        digest = hashlib.sha256(content).digest()
        encoded_path = normalized.encode("utf-8")
        begin = (bytes((len(encoded_path),)) + encoded_path + struct.pack("<I", len(content))
                 + digest + b"\x00")
        started = False
        try:
            frame = self.rpc.request(KINDS["WRITE_BEGIN"], begin)
            if frame.kind != KINDS["ACK"]:
                raise ProtocolError("DATA WRITE_BEGIN 未返回 ACK")
            started = True
            for part, offset in split_chunks(content):
                frame = self.rpc.request(KINDS["WRITE_DATA"], part, offset=offset)
                if frame.kind != KINDS["ACK"] or frame.offset != offset + len(part):
                    raise ProtocolError("DATA WRITE_DATA 响应 kind 或确认偏移无效")
            frame = self.rpc.request(KINDS["WRITE_END"], digest, offset=len(content))
            if frame.kind != KINDS["ACK"]:
                raise ProtocolError("DATA WRITE_END 未返回 ACK")
            started = False
        except Exception:
            if started:
                try:
                    self.rpc.request(KINDS["ABORT"], retries=0)
                except Exception:
                    pass
            raise

    def _bench_data(self) -> dict[str, Any]:
        if not 1 <= self.bench_size <= MAX_DATA_FILE_BYTES:
            raise SelfTestError(f"基准数据大小必须在 1..{MAX_DATA_FILE_BYTES} 字节")
        if not self.has_data_dir:
            return self._bench_without_data_dir()
        path = f"FTX-1/APP/DATA/FSXBENCH_{time.time_ns():X}.BIN"
        existing = {entry.rstrip("/").upper() for entry in self._list_directory("FTX-1/APP/DATA")}
        if path.rsplit("/", 1)[1].upper() in existing:
            raise SelfTestError(f"基准测试文件已存在：{path}")
        seed = hashlib.sha256(f"FSX bench {path}".encode("ascii")).digest()
        content = (seed * ((self.bench_size + len(seed) - 1) // len(seed)))[:self.bench_size]
        digest = hashlib.sha256(content).digest()
        encoded_path = path.encode("utf-8")
        begin = (bytes((len(encoded_path),)) + encoded_path + struct.pack("<I", len(content))
                 + digest + b"\x00")
        timeout_s, retries = self._request_confirmation_options()
        started = False
        committed = False
        transfer_started = time.perf_counter()
        try:
            frame = self.rpc.request(KINDS["WRITE_BEGIN"], begin,
                                     timeout_s=timeout_s, retries=retries)
            if frame.kind != KINDS["ACK"]:
                raise ProtocolError("基准 WRITE_BEGIN 未返回 ACK")
            started = True
            chunk_rtts, final_window = self._write_data_chunks(content, begin,
                                                               timeout_s=timeout_s,
                                                               retries=retries)
            frame = self.rpc.request(KINDS["WRITE_END"], digest, offset=len(content))
            if frame.kind != KINDS["ACK"]:
                raise ProtocolError("基准 WRITE_END 未返回 ACK")
            transfer_elapsed = time.perf_counter() - transfer_started
            started = False
            committed = True
        except Exception:
            if started:
                try:
                    self.rpc.request(KINDS["ABORT"], retries=0)
                except Exception:
                    pass
            raise
        finally:
            if committed:
                self._delete(path)
                entries = {entry.rstrip("/").upper()
                           for entry in self._list_directory("FTX-1/APP/DATA")}
                if path.rsplit("/", 1)[1].upper() in entries:
                    raise ProtocolError(f"基准测试文件删除后仍存在：{path}")

        average_rtt_ms = sum(chunk_rtts) * 1000 / len(chunk_rtts) if chunk_rtts else 0.0
        throughput_kib_s = self.bench_size / 1024 / transfer_elapsed if transfer_elapsed else 0.0
        result = {
            "path": path, "size_bytes": self.bench_size,
            "sha256": digest.hex(), "transfer_elapsed_s": round(transfer_elapsed, 6),
            "average_chunk_rtt_ms": round(average_rtt_ms, 3),
            "throughput_kib_s": round(throughput_kib_s, 3),
            "write_data_chunks": len(chunk_rtts),
            "write_window": self.write_info.copy(), "final_window": final_window,
            "cleanup_verified": True,
            "pacing": self._pacing_summary(),
        }
        self.bench_info.update(result)
        return result

    def _bench_without_data_dir(self) -> dict[str, Any]:
        """卡上没有 DATA 目录时，按 App 暂存写入测速，最后 ABORT 丢弃，不留下文件。"""
        size = min(self.bench_size, 1_048_576)
        path = f"FTX-1/APP/FSXBENCH_{time.time_ns() & 0xFFFFFFFF:X}.ftx1app"
        seed = hashlib.sha256(path.encode("ascii")).digest()
        content = (seed * (size // len(seed) + 1))[:size]
        digest = hashlib.sha256(content).digest()
        encoded = path.encode("ascii")
        begin = bytes((len(encoded),)) + encoded + struct.pack("<I", size) + digest + b"\x01"
        timeout_s, retries = self._request_confirmation_options()
        started = time.perf_counter()
        try:
            self.rpc.request(KINDS["WRITE_BEGIN"], begin, timeout_s=timeout_s, retries=retries)
            chunk_rtts, final_window = self._write_data_chunks(content, begin, timeout_s=timeout_s,
                                                               retries=retries)
            elapsed = time.perf_counter() - started
        finally:
            self.rpc.request(KINDS["ABORT"], retries=0)
            self._reopen_session()
        names = {entry.rstrip("/").upper() for entry in self._list_directory("FTX-1/APP")}
        if path.rsplit("/", 1)[1].upper() in names:
            raise ProtocolError(f"基准暂存文件没有被丢弃：{path}")
        result = {
            "path": path, "size_bytes": size, "sha256": digest.hex(),
            "transfer_elapsed_s": round(elapsed, 6),
            "average_chunk_rtt_ms": round(sum(chunk_rtts) * 1000 / len(chunk_rtts), 3),
            "throughput_kib_s": round(size / 1024 / elapsed, 3),
            "write_data_chunks": len(chunk_rtts),
            "write_window": self.write_info.copy(), "final_window": final_window,
            "cleanup_verified": True, "pacing": self._pacing_summary(),
        }
        self.bench_info.update(result)
        return result

    def _pacing_summary(self) -> dict[str, Any]:
        """统计相邻确认的间隔，定位周期性停顿。"""
        acks = self.rpc.ack_times
        gaps = [(b[0] - a[0], b[0], b[1]) for a, b in zip(acks, acks[1:]) if b[1] > a[1]]
        if not gaps:
            return {}
        ordered = sorted(gap for gap, _at, _offset in gaps)
        limit = max(0.08, 2.5 * ordered[len(ordered) // 2])
        stalls = [(gap, at, offset) for gap, at, offset in gaps if gap >= limit]
        spacing = [(b[1] - a[1], b[2] - a[2]) for a, b in zip(stalls, stalls[1:])]
        return {
            "median_gap_ms": round(ordered[len(ordered) // 2] * 1000, 1),
            "max_gap_ms": round(ordered[-1] * 1000, 1),
            "stall_threshold_ms": round(limit * 1000, 1), "stall_count": len(stalls),
            "stall_total_s": round(sum(gap for gap, _at, _offset in stalls), 3),
            "mean_stall_interval_ms": round(sum(x for x, _ in spacing) * 1000 / len(spacing), 1) if spacing else None,
            "mean_stall_interval_bytes": round(sum(y for _, y in spacing) / len(spacing)) if spacing else None,
            "bridge_busy_count": sum(event["bridge_status_code"] == 2 for event in self.rpc.events),
        }

    def _read_write_delete_roundtrip(self) -> dict[str, Any]:
        content = READBACK_TEST_DATA
        if len(content) != 64:
            raise ProtocolError("读写回环固定内容必须为 64 字节")
        failure: Optional[Exception] = None
        try:
            self._remove_roundtrip_file()
            self._write_data_file(READBACK_TEST_PATH, content)
            received = self._read_file(READBACK_TEST_PATH, len(content))
            if received != content:
                raise ProtocolError("读写回环逐字节比对失败")
        except Exception as exc:
            failure = exc
            received = b""
        try:
            self._remove_roundtrip_file()
        except Exception as exc:
            if failure is None:
                failure = exc
            else:
                failure = SelfTestError(f"{failure}；回环文件清理也失败：{exc}")
        if failure is not None:
            raise failure
        result = {
            "path": READBACK_TEST_PATH,
            "size_bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
            "method": "write-read-delete",
            "bytewise_match": received == content,
            "cleanup_verified": True,
        }
        self.read_info.update(result)
        return result

    def _request_confirmation_options(self) -> tuple[Optional[float], Optional[int]]:
        if self.hello_values.get("screen_confirmation", True):
            return self.confirm_timeout_s, 0
        return None, None

    def _delete(self, path: str) -> dict[str, Any]:
        normalized = normalize_remote_path(path, "delete")
        timeout_s, retries = self._request_confirmation_options()
        frame = self.rpc.request(KINDS["DELETE"], path_payload(normalized),
                                 timeout_s=timeout_s, retries=retries)
        if frame.kind != KINDS["ACK"]:
            raise ProtocolError("DELETE 未返回 ACK")
        return {"path": normalized, "deleted": True}

    def _upload(self) -> dict[str, Any]:
        if self.upload_path is None:
            raise SelfTestError("未指定上传文件")
        source = self.upload_path
        content = source.read_bytes()
        if source.suffix.lower() != ".ftx1app":
            raise SelfTestError("上传源文件扩展名必须是 .ftx1app")
        if not content or len(content) > MAX_APP_BYTES:
            raise SelfTestError(f".ftx1app 必须为 1..{MAX_APP_BYTES} 字节")
        if len(content) < 4 or content[:4] != FXV3_MAGIC:
            raise SelfTestError("上传文件没有 FXV3 包头")
        target = self.target_path or f"FTX-1/APP/{source.name}"
        target = normalize_remote_path(target, "write")
        if not target.upper().endswith(".FTX1APP") or target.upper().count("/") != 2:
            raise SelfTestError("测试应用目标必须是 FTX-1/APP/<name>.ftx1app")
        target_name = target.rsplit("/", 1)[1].upper()
        current_entries = self._list_directory("FTX-1/APP")
        target_exists = any(
            not entry.endswith("/") and entry.upper() == target_name for entry in current_entries
        )
        if target_exists and not self.replace:
            raise SelfTestError(f"电台中已存在 {target}；请使用 --replace 后再替换")
        digest = hashlib.sha256(content).digest()
        if self.signature_path:
            signature = self.signature_path.read_bytes()
            if len(signature) != 64:
                raise SelfTestError("分离签名文件必须正好 64 字节")
        elif self.key_id == 0:
            signature = digest + bytes(32)
        else:
            raise SelfTestError("非零 --key-id 必须提供 64 字节 --signature")

        encoded_path = target.encode("utf-8")
        begin = (bytes((len(encoded_path),)) + encoded_path + struct.pack("<I", len(content))
                 + digest + b"\x01")
        started = False
        try:
            if target_exists:
                self._delete(target)
            timeout_s, retries = self._request_confirmation_options()
            frame = self.rpc.request(KINDS["WRITE_BEGIN"], begin,
                                     timeout_s=timeout_s, retries=retries)
            if frame.kind != KINDS["ACK"]:
                raise ProtocolError("WRITE_BEGIN 未返回 ACK")
            started = True
            chunk_rtts, final_window = self._write_data_chunks(content, begin,
                                                               timeout_s=timeout_s,
                                                               retries=retries)
            frame = self.rpc.request(KINDS["WRITE_END"], digest, offset=len(content))
            if frame.kind != KINDS["ACK"]:
                raise ProtocolError("WRITE_END 未返回 ACK")
            started = False
            frame = self.rpc.request(KINDS["INSTALL"], struct.pack("<I", self.key_id) + signature,
                                     offset=len(content), timeout_s=timeout_s, retries=retries)
            if frame.kind != KINDS["RESULT"] or frame.payload != b"\x01":
                raise ProtocolError("INSTALL 未返回有效 RESULT")
        except Exception:
            if started:
                try:
                    self.rpc.request(KINDS["ABORT"], retries=0)
                except Exception:
                    pass
            raise
        self.upload_info.update({
            "source_name": source.name, "target": target, "size_bytes": len(content),
            "sha256": digest.hex(),
            "screen_confirmation": self.hello_values["screen_confirmation"],
            "replaced_existing": target_exists,
            "write_window": self.write_info.copy(),
            "write_data_chunks": len(chunk_rtts),
            "average_chunk_rtt_ms": round(sum(chunk_rtts) * 1000 / len(chunk_rtts), 3),
            "installed": bool(frame.payload and frame.payload[0] == 1),
        })
        if not self.upload_info["installed"]:
            raise ProtocolError("INSTALL RESULT 未确认已安装")
        return self.upload_info.copy()

    def _run_fsx(self) -> None:
        required = [
            ("HELLO", self._hello),
            ("OPEN", self._open),
            ("CAPS", self._caps),
        ]
        root_entries: list[str] = []
        required_passed = True
        for name, action in required:
            if not self._step(name, action):
                required_passed = False
                break
        if required_passed:
            def list_root() -> dict[str, Any]:
                nonlocal root_entries
                root_entries = self._list_directory("FTX-1/APP")
                self.has_data_dir = any(entry.upper() == "DATA/" for entry in root_entries)
                return {"path": "FTX-1/APP", "entries": root_entries}
            if self._step("LIST_APP", list_root):
                self._step("READ_SMALL_FILE", lambda: self._read_step(root_entries))
            else:
                self._skip("READ_SMALL_FILE", "APP 目录列举步骤失败")
        else:
            for name in ("LIST_APP", "READ_SMALL_FILE"):
                self._skip(name, "握手或平台信息步骤失败")

        read_passed = any(step["name"] == "READ_SMALL_FILE" and step["status"] == "PASS"
                          for step in self.steps)
        platform_ready = any(step["name"] == "LIST_APP" and step["status"] == "PASS"
                             for step in self.steps)
        operation_requested = (self.delete_path is not None or self.upload_path is not None or self.bench)
        if platform_ready and operation_requested and self.hello_values.get("screen_confirmation"):
            print("提示：此电台要求在写入、安装或删除时通过屏幕确认。", file=sys.stderr)
        if platform_ready and self.bench:
            self._step("BENCH_DATA", self._bench_data)
        elif self.bench:
            self._skip("BENCH_DATA", "握手或 APP 目录检查未通过")
        else:
            self._skip("BENCH_DATA", "未指定 --bench，按要求跳过基准上传")
        if read_passed and self.delete_path is not None:
            self._step("DELETE", lambda: self._delete(self.delete_path or ""))
        elif self.delete_path is not None:
            self._skip("DELETE", "前置 USB 读取测试未通过")
        else:
            self._skip("DELETE", "未指定 --delete，按要求跳过可选删除")
        if read_passed and self.upload_path is not None:
            self._step("UPLOAD_FTX1APP", self._upload)
        elif self.upload_path is not None:
            self._skip("UPLOAD_FTX1APP", "前置 USB 读取测试未通过")
        else:
            self._skip("UPLOAD_FTX1APP", "未指定 --upload，按要求跳过可选上传")

        if self.rpc.session_id:
            def close_session() -> dict[str, str]:
                frame = self.rpc.request(KINDS["CLOSE"], retries=0)
                if frame.kind != KINDS["ACK"]:
                    raise ProtocolError("CLOSE 未返回 ACK")
                sid = self.rpc.session_id
                self.rpc.session_id = 0
                return {"closed_session_id": f"0x{sid:08X}"}
            self._step("CLOSE", close_session)
        else:
            self._skip("CLOSE", "没有建立会话")

    def run(self) -> dict[str, Any]:
        self._run_fsx()
        self.finished_at = datetime.now().astimezone().isoformat(timespec="seconds")
        overall = "PASS" if all(step["status"] in ("PASS", "SKIP") for step in self.steps) else "FAIL"
        return {
            "tool": "FTX-1 FSX USB self-test", "mode": "selftest",
            "started_at": self.started_at, "finished_at": self.finished_at, "status": overall,
            "steps": self.steps, "transactions": self.rpc.events,
            "raw_receive": list(self.rpc.link.raw_rx_events),
            "bridge_status_summary": summarize_bridge_status(self.rpc.events),
            "hello": self.hello_info, "platform": self.platform_info,
            "read": self.read_info, "upload": self.upload_info,
            "bench": self.bench_info or None,
        }


def discover_hri_ports() -> list[str]:
    try:
        from serial.tools import list_ports  # type: ignore[import-not-found]
    except ImportError as exc:
        raise SelfTestError("缺少 pyserial。请先运行：python -m pip install pyserial") from exc
    return sorted(info.device for info in list_ports.comports()
                  if getattr(info, "vid", None) == HRI_VID and getattr(info, "pid", None) == HRI_PID)


def make_log_path(value: Optional[str]) -> Path:
    if value:
        return Path(value).expanduser().resolve()
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f")
    return Path.cwd() / f"fsx-selftest-{stamp}.log"


def write_log(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="HRI 串口名，例如 COM7；不提供时按 VID/PID 自动查找")
    parser.add_argument("--baud", type=int, default=115200, help="串口速率，默认 115200")
    parser.add_argument("--timeout", type=float, default=0.75, help="普通请求超时秒数，默认 0.75")
    parser.add_argument("--retries", type=int, default=4, help="超时重试次数，默认 4")
    parser.add_argument("--busy-retries", type=int, default=5, help="BUSY 重试次数，默认 5")
    parser.add_argument("--confirm-timeout", type=float, default=65.0, help="需要屏幕确认时的等待秒数")
    parser.add_argument("--read-path", help="指定读取的小文件；默认在 APP/DATA 中寻找")
    parser.add_argument("--max-read-bytes", type=int, default=4096, help="自动读取文件大小上限，默认 4096")
    parser.add_argument("--delete", help="可选：删除允许范围内的电台文件或 App")
    parser.add_argument("--upload", type=Path, help="可选：上传并安装一个 .ftx1app 测试包")
    parser.add_argument("--bench", nargs="?", const=65_536, type=int, metavar="SIZE",
                        help="可选：上传并删除 DATA 基准文件，大小默认 65536 字节")
    parser.add_argument("--window", type=int, choices=(1, 2), default=1,
                        help="上传窗口，默认 1（逐帧）；2 为实验，需平台 v3.1.7 及以上")
    parser.add_argument("--gap-ms", type=float, default=20.0,
                        help="窗口 2 时相邻两帧的最小发送间隔，默认 20 毫秒")
    parser.add_argument("--replace", action="store_true", help="上传前删除电台中同名 App")
    parser.add_argument("--target", help="上传目标，默认 FTX-1/APP/<本地文件名>.ftx1app")
    parser.add_argument("--key-id", type=lambda text: int(text, 0), default=0)
    parser.add_argument("--signature", type=Path, help="可选的 64 字节分离签名文件")
    parser.add_argument("--log", help="日志路径；默认当前目录下 fsx-selftest-<时间>.log")
    args = parser.parse_args(argv)
    if args.baud <= 0 or args.timeout <= 0 or args.confirm_timeout <= 0:
        parser.error("--baud、--timeout 和 --confirm-timeout 必须为正数")
    if not 0 <= args.retries <= 10 or not 0 <= args.busy_retries <= 10:
        parser.error("--retries 和 --busy-retries 必须在 0..10 范围内")
    if not 1 <= args.max_read_bytes <= 65_536:
        parser.error("--max-read-bytes 必须在 1..65536 范围内")
    if args.bench is not None and not 1 <= args.bench <= MAX_DATA_FILE_BYTES:
        parser.error(f"--bench 大小必须在 1..{MAX_DATA_FILE_BYTES} 字节")
    if not 0 <= args.gap_ms <= 500:
        parser.error("--gap-ms 必须在 0..500 范围内")
    if not 0 <= args.key_id <= 0xFFFFFFFF:
        parser.error("--key-id 必须在 0..0xFFFFFFFF 范围内")
    if (args.target or args.signature or args.key_id or args.replace) and not args.upload:
        parser.error("--target、--signature、--key-id、--replace 只能与 --upload 一起使用")
    if args.signature and not args.upload:
        parser.error("--signature 需要 --upload")
    if args.delete and args.upload:
        parser.error("--delete 与 --upload 不能同时使用；替换同名 App 请使用 --upload --replace")
    return args


def run_cli(args: argparse.Namespace) -> tuple[dict[str, Any], Path]:
    log_path = make_log_path(args.log)
    report: dict[str, Any] = {
        "tool": "FTX-1 FSX USB self-test", "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "FAIL", "port": args.port, "steps": [], "transactions": [],
        "raw_receive": [], "bridge_status_summary": [], "bench": None,
    }
    serial_port = None
    runner = None
    try:
        port_name = args.port
        if not port_name:
            matches = discover_hri_ports()
            if len(matches) != 1:
                raise SelfTestError(
                    f"需要唯一一个 HRI 端口（VID 0x26AA PID 0x0030），检测到 {len(matches)} 个：{matches}。"
                    "可用 --port 手动指定。"
                )
            port_name = matches[0]
        report["port"] = port_name
        try:
            import serial  # type: ignore[import-not-found]
        except ImportError as exc:
            raise SelfTestError("缺少 pyserial。请先运行：python -m pip install pyserial") from exc
        serial_port = serial.Serial(port_name, baudrate=args.baud,
                                    timeout=min(0.05, args.timeout), write_timeout=args.timeout)
        runner = SelfTestRunner(
            serial_port, timeout_s=args.timeout, retries=args.retries,
            busy_retries=args.busy_retries, confirm_timeout_s=args.confirm_timeout,
            max_read_bytes=args.max_read_bytes, read_path=args.read_path,
            upload_path=args.upload, target_path=args.target, key_id=args.key_id,
            signature_path=args.signature, delete_path=args.delete, replace=args.replace,
            bench=args.bench is not None,
            bench_size=args.bench if args.bench is not None else 65_536,
            max_window=args.window, gap_s=args.gap_ms / 1000.0,
        )
        report = runner.run()
        report["port"] = port_name
    except Exception as exc:
        report["setup_error"] = {"type": type(exc).__name__, "reason": str(exc)}
        report["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        report["status"] = "FAIL"
    finally:
        if runner is not None:
            runner.rpc.link.capture_available()
            report["raw_receive"] = list(runner.rpc.link.raw_rx_events)
        if serial_port is not None:
            try:
                serial_port.close()
            except Exception as exc:
                report.setdefault("cleanup_error", str(exc))
                report["status"] = "FAIL"
    report["log_path"] = str(log_path)
    write_log(log_path, report)
    return report, log_path


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    report, log_path = run_cli(args)
    bench = report.get("bench")
    if bench:
        print(
            f"基准上传完成：{bench['size_bytes']} 字节，耗时 {bench['transfer_elapsed_s']:.3f} 秒，"
            f"平均每块往返 {bench['average_chunk_rtt_ms']:.3f} 毫秒，"
            f"吞吐 {bench['throughput_kib_s']:.3f} KiB/s；测试文件已删除。"
        )
        pacing = bench.get("pacing") or {}
        if pacing:
            print("节奏：" + json.dumps(pacing, ensure_ascii=False))
    summary = {
        "status": report.get("status", "FAIL"),
        "port": report.get("port"),
        "steps": [{"name": step["name"], "status": step["status"],
                   **({"reason": step["reason"]} if "reason" in step else {})}
                  for step in report.get("steps", [])],
        "transaction_count": len(report.get("transactions", [])),
        "bridge_status_summary": report.get("bridge_status_summary", []),
        "setup_error": report.get("setup_error"),
        "log": str(log_path),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if report.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
