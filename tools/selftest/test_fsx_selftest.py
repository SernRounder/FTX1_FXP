#!/usr/bin/env python3
"""Offline replay tests with a minimal MAIN bridge and DISPLAY FSU1 responder."""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

SCRIPT = Path(__file__).with_name("fsx_selftest.py")
SPEC = importlib.util.spec_from_file_location("fsx_selftest_under_test", SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("cannot load fsx_selftest.py")
fsx = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = fsx
SPEC.loader.exec_module(fsx)


class DisplayFsuSimulator:
    """Small in-memory model of DISPLAY FSU1 operations and confirmation UI."""

    def __init__(self, confirmation_required: int = 1, platform_version: int = 0x00030106,
                 window: int = 2) -> None:
        self.session_id = 0x34A10001
        self.confirmation_required = confirmation_required
        self.platform_version = platform_version
        self.window = window
        self.last_request_wire: bytes | None = None
        self.last_response: fsx.Frame | None = None
        self.hello_count = 0
        self.open_count = 0
        self.active = False
        self.files = {
            "FTX-1/APP/DEMO.FTX1APP": b"FXV3" + b"offline-app-fixture",
            "FTX-1/APP/DATA/SMALL.TXT": b"FTX-1 offline read fixture\n",
        }
        self.directories = {
            "FTX-1/APP": ["DATA/", "PRIVATE.BIN", "DEMO.FTX1APP"],
            "FTX-1/APP/DATA": ["SMALL.TXT"],
        }
        self.pending_path = ""
        self.pending_size = 0
        self.pending_digest = b""
        self.pending_category = 0
        self.pending_data = bytearray()
        self.committed_app = False
        self.screen_prompts: list[str] = []
        self.installed: list[str] = []
        self.deleted: list[str] = []

    @staticmethod
    def _ack(request: fsx.Frame, payload: bytes = b"", sid: int | None = None,
             kind: int | None = None, offset: int = 0, flags: int = 0) -> fsx.Frame:
        return fsx.Frame(kind or fsx.KINDS["ACK"], flags=flags,
                         session_id=request.session_id if sid is None else sid,
                         seq=request.seq, offset=offset, payload=payload)

    @staticmethod
    def _nak(request: fsx.Frame, code: int, sid: int | None = None) -> fsx.Frame:
        return fsx.Frame(fsx.KINDS["NAK"], session_id=request.session_id if sid is None else sid,
                         seq=request.seq, status=code)

    @staticmethod
    def _decode_path(payload: bytes) -> str:
        if not payload or payload[0] > len(payload) - 1:
            raise ValueError("invalid path payload")
        return payload[1:1 + payload[0]].decode("utf-8")

    def handle(self, request: fsx.Frame) -> fsx.Frame:
        wire = fsx.encode_inner(request)
        if wire == self.last_request_wire and self.last_response is not None:
            return self.last_response
        reply = self._handle(request)
        self.last_request_wire = wire
        self.last_response = reply
        return reply

    def _handle(self, request: fsx.Frame) -> fsx.Frame:
        kind = request.kind
        if kind == fsx.KINDS["HELLO"]:
            self.hello_count += 1
            return self._ack(request, struct.pack(
                "<IHHHH", self.platform_version, 0x0301, 238, self.window,
                self.confirmation_required,
            ), sid=0)
        if kind == fsx.KINDS["OPEN"]:
            self.open_count += 1
            self.active = True
            if request.payload != b"W21-WEB-SERIAL":
                return self._nak(request, 1, sid=0)
            return self._ack(request, b"\x01", sid=self.session_id)
        if not self.active or request.session_id != self.session_id:
            return self._nak(request, 3, sid=0)
        if kind == fsx.KINDS["CAPS"]:
            return self._ack(request, struct.pack(
                "<IHHH", self.platform_version, 0x0301, 238, 0,
            ))
        if kind == fsx.KINDS["LIST"]:
            path = self._decode_path(request.payload)
            entries = self.directories.get(path)
            if entries is None:
                return self._nak(request, 8)
            start = request.offset
            page = entries[start:start + 20]
            next_cursor = start + len(page)
            payload = "".join(f"{entry}\n" for entry in page).encode("utf-8")
            final = next_cursor >= len(entries)
            return self._ack(request, payload, kind=fsx.KINDS["ENTRY"],
                             offset=next_cursor, flags=1 if final else 0)
        if kind == fsx.KINDS["STAT"]:
            path = self._decode_path(request.payload)
            if path in self.directories:
                return self._ack(request, struct.pack("<IB", 0, 1))
            if path not in self.files:
                return self._nak(request, 8)
            return self._ack(request, struct.pack("<IB", len(self.files[path]), 0))
        if kind == fsx.KINDS["READ"]:
            path = self._decode_path(request.payload)
            if path not in self.files:
                return self._nak(request, 8)
            data = self.files[path]
            part = data[request.offset:request.offset + fsx.MAX_DATA]
            end = request.offset + len(part)
            return self._ack(request, part, kind=fsx.KINDS["DATA"], offset=end,
                             flags=1 if end >= len(data) else 0)
        if kind == fsx.KINDS["DELETE"]:
            path = self._decode_path(request.payload)
            if path not in self.files:
                return self._nak(request, 8)
            del self.files[path]
            parent = path.rsplit("/", 1)[0]
            name = path.rsplit("/", 1)[1]
            self.directories[parent] = [item for item in self.directories[parent] if item.rstrip("/") != name]
            self.deleted.append(path)
            if self.confirmation_required:
                self.screen_prompts.append(f"DELETE:{path}")
            return self._ack(request)
        if kind == fsx.KINDS["WRITE_BEGIN"]:
            if not request.payload:
                return self._nak(request, 1)
            path_len = request.payload[0]
            path = request.payload[1:1 + path_len].decode("utf-8")
            meta = 1 + path_len
            self.pending_size = struct.unpack_from("<I", request.payload, meta)[0]
            self.pending_digest = request.payload[meta + 4:meta + 36]
            self.pending_category = request.payload[meta + 36]
            if (self.pending_category not in (0, 1)
                    or (self.pending_category == 0 and not path.upper().startswith("FTX-1/APP/DATA/"))
                    or (self.pending_category == 1 and not path.upper().endswith(".FTX1APP"))):
                return self._nak(request, 6)
            if path in self.files:
                return self._nak(request, 4)
            self.pending_path = path
            self.pending_data.clear()
            if self.confirmation_required:
                self.screen_prompts.append(f"WRITE_BEGIN:{path}")
            return self._ack(request)
        if kind == fsx.KINDS["WRITE_DATA"]:
            if request.offset != len(self.pending_data):
                return self._nak(request, 12)
            self.pending_data.extend(request.payload)
            return self._ack(request, offset=len(self.pending_data))
        if kind == fsx.KINDS["WRITE_END"]:
            if (len(self.pending_data) != self.pending_size
                    or hashlib.sha256(self.pending_data).digest() != self.pending_digest
                    or request.payload != self.pending_digest):
                return self._nak(request, 9)
            self.files[self.pending_path] = bytes(self.pending_data)
            parent, name = self.pending_path.rsplit("/", 1)
            entries = self.directories.setdefault(parent, [])
            if name not in entries:
                entries.append(name)
            self.committed_app = self.pending_category == 1
            return self._ack(request, offset=self.pending_size)
        if kind == fsx.KINDS["INSTALL"]:
            if not self.committed_app or len(request.payload) != 68:
                return self._nak(request, 5)
            if self.confirmation_required:
                self.screen_prompts.append(f"INSTALL:{self.pending_path}")
            self.installed.append(self.pending_path)
            self.committed_app = False
            return self._ack(request, b"\x01", kind=fsx.KINDS["RESULT"])
        if kind == fsx.KINDS["ABORT"]:
            self.pending_data.clear()
            self.pending_path = ""
            return self._ack(request)
        if kind == fsx.KINDS["CLOSE"]:
            self.active = False
            return self._ack(request, sid=0)
        return self._nak(request, 11)


class MainBridgeSimulator:
    """Pass HRI Z payloads through a MAIN-bridge layer to DISPLAY FSU1."""

    def __init__(self, *, drop_kind: int | None = None, drop_count: int = 0,
                 bridge_busy_kind: int | None = None, bridge_busy_count: int = 0,
                 fsu_busy_kind: int | None = None, fsu_busy_count: int = 0,
                 bad_hri_kind: int | None = None, bad_crc_kind: int | None = None,
                 partial_hri_kind: int | None = None, partial_hri_bytes: int = 5,
                 bridge_open: bool = True, confirmation_required: int = 1,
                 platform_version: int = 0x00030106, window: int = 2,
                 drop_reply_kind: int | None = None, drop_reply_count: int = 0,
                 expire_session_kind: int | None = None, expire_session_count: int = 0) -> None:
        self.display = DisplayFsuSimulator(confirmation_required, platform_version, window)
        self.drop_kind, self.drop_count = drop_kind, drop_count
        self.drop_reply_kind, self.drop_reply_count = drop_reply_kind, drop_reply_count
        self.bridge_busy_kind, self.bridge_busy_count = bridge_busy_kind, bridge_busy_count
        self.fsu_busy_kind, self.fsu_busy_count = fsu_busy_kind, fsu_busy_count
        self.bad_hri_kind, self.bad_crc_kind = bad_hri_kind, bad_crc_kind
        self.partial_hri_kind, self.partial_hri_bytes = partial_hri_kind, partial_hri_bytes
        self.bridge_open = bridge_open
        self.expire_session_kind = expire_session_kind
        self.expire_session_count = expire_session_count

    def handle_wire(self, wire: bytes) -> bytes | None:
        _, opaque = fsx.decode_hri(wire)
        if not self.bridge_open:
            return fsx.encode_hri(b"\x01")
        request = fsx.decode_inner(opaque)
        if request.kind == self.drop_kind and self.drop_count > 0:
            self.drop_count -= 1
            return None
        if request.kind == self.bridge_busy_kind and self.bridge_busy_count > 0:
            self.bridge_busy_count -= 1
            return fsx.encode_hri(b"\x02")
        if request.kind == self.expire_session_kind and self.expire_session_count > 0:
            self.expire_session_count -= 1
            self.display.active = False
            reply = self.display._nak(request, 3, sid=0)
        elif request.kind == self.fsu_busy_kind and self.fsu_busy_count > 0:
            self.fsu_busy_count -= 1
            reply = self.display._nak(request, 4)
        else:
            reply = self.display.handle(request)
        inner = bytearray(fsx.encode_inner(reply))
        if request.kind == self.bad_crc_kind:
            inner[-1] ^= 0x80
            self.bad_crc_kind = None
        response = fsx.encode_hri(bytes(inner))
        if request.kind == self.bad_hri_kind:
            last = ord("0") if response[-1] != ord("0") else ord("1")
            response = response[:-1] + bytes((last,))
            self.bad_hri_kind = None
        if request.kind == self.partial_hri_kind:
            response = response[:self.partial_hri_bytes]
            self.partial_hri_kind = None
        if request.kind == self.drop_reply_kind and self.drop_reply_count > 0:
            self.drop_reply_count -= 1
            return None
        return response


class FakeSerial:
    def __init__(self, bridge: MainBridgeSimulator, *, reorder_write_data: bool = False) -> None:
        self.bridge = bridge
        self.rx = bytearray()
        self.closed = False
        self.reorder_write_data = reorder_write_data
        self.held_write_data_reply: bytes | None = None
        self.data_write_burst = 0
        self.max_data_write_burst = 0

    def write(self, data: bytes) -> int:
        if len(data) % 64 == 0:
            raise AssertionError("MAIN never completes a USB transfer without a short packet")
        request = fsx.decode_wire(bytes(data))
        response = self.bridge.handle_wire(bytes(data))
        if request.kind == fsx.KINDS["WRITE_DATA"]:
            self.data_write_burst += 1
            self.max_data_write_burst = max(self.max_data_write_burst, self.data_write_burst)
            if self.reorder_write_data and self.held_write_data_reply is None:
                self.held_write_data_reply = response
                return len(data)
            if self.reorder_write_data and self.held_write_data_reply is not None:
                if response is not None:
                    self.rx.extend(response)
                if self.held_write_data_reply is not None:
                    self.rx.extend(self.held_write_data_reply)
                self.held_write_data_reply = None
                return len(data)
        if response is not None:
            self.rx.extend(response)
        return len(data)

    def read(self, size: int = 1) -> bytes:
        if not self.rx:
            return b""
        result = bytes(self.rx[:size])
        del self.rx[:size]
        if self.data_write_burst:
            self.data_write_burst = 0
        return result

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


def run_offline(bridge: MainBridgeSimulator, **kwargs):
    reorder_write_data = kwargs.pop("reorder_write_data", False)
    timeout_s = kwargs.pop("timeout_s", 0.01)
    retries = kwargs.pop("retries", 0)
    busy_retries = kwargs.pop("busy_retries", 1)
    fake = FakeSerial(bridge, reorder_write_data=reorder_write_data)
    bridge.serial = fake
    runner = fsx.SelfTestRunner(
        fake, timeout_s=timeout_s, retries=retries, busy_retries=busy_retries,
        confirm_timeout_s=0.01, backoff=(0.0,), **kwargs,
    )
    return runner.run(), bridge


class SelfTestOfflineTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(os.environ.get("FSX_TASK_TMPDIR", os.environ.get("TMPDIR", SCRIPT.parent.parent / "tmp")))
        root.mkdir(parents=True, exist_ok=True)
        self._tmp = tempfile.TemporaryDirectory(dir=str(root), prefix="fsx-selftest-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_website_protocol_golden_frames_match_python(self) -> None:
        golden_path = SCRIPT.with_name("fsx_protocol_golden.json")
        golden = json.loads(golden_path.read_text(encoding="utf-8"))
        self.assertEqual(golden["generator"], "apps/device-web/src/fsx/protocol.ts")
        for item in golden["requests"]:
            frame = fsx.Frame(
                item["kind"], item["flags"], item["sessionId"], item["seq"],
                item["offset"], bytes.fromhex(item["payloadHex"]), item["status"],
            )
            actual = fsx.encode_hri(fsx.encode_inner(frame)).hex().upper()
            self.assertEqual(actual, item["wireHex"], item["name"])
        for item in golden["responses"]:
            frame = fsx.decode_wire(bytes.fromhex(item["wireHex"]))
            if frame.kind == fsx.KINDS["BRIDGE_ERROR"]:
                actual = {"type": "bridge-error", "status": frame.status}
            else:
                actual = {"type": "frame", "frame": {
                    "kind": frame.kind, "flags": frame.flags,
                    "sessionId": frame.session_id, "seq": frame.seq,
                    "offset": frame.offset, "status": frame.status,
                    "payloadHex": frame.payload.hex().upper(),
                }}
                if item["name"] == "space_ack":
                    self.assertEqual(struct.unpack("<Q", frame.payload)[0], 0x1122334455667788)
            self.assertEqual(actual, item["websiteDecoded"], item["name"])
        self.assertEqual(len(golden["requests"]), 18)
        self.assertEqual(len(golden["responses"]), 22)

    def test_launcher_is_utf8_crlf_and_forwards_arguments(self) -> None:
        launcher = SCRIPT.with_name("run-selftest.bat").read_bytes()
        text = launcher.decode("utf-8")
        self.assertNotIn(b"\n", launcher.replace(b"\r\n", b""))
        self.assertNotIn(b"\r", launcher.replace(b"\r\n", b""))
        self.assertIn("%PY% .\\fsx_selftest.py %*", text)
        self.assertIn("--port COM5", text)

    def test_full_flow_and_two_screen_confirmations(self) -> None:
        package = self.tmp / "FSX_TEST.ftx1app"
        package.write_bytes(b"FXV3" + b"W34 offline test app")
        report, bridge = run_offline(MainBridgeSimulator(), upload_path=package)
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(all(step["status"] in ("PASS", "SKIP") for step in report["steps"]))
        self.assertEqual(report["read"]["path"], "FTX-1/APP/DEMO.FTX1APP")
        self.assertEqual(len(bridge.display.screen_prompts), 2)
        self.assertEqual(len(bridge.display.installed), 1)
        self.assertTrue(all(event["request_frame_hex"] for event in report["transactions"]))
        self.assertTrue(all("elapsed_ms" in event and "raw_received" in event
                            for event in report["transactions"]))
        self.assertEqual(report["steps"][0]["name"], "HELLO")
        self.assertEqual(report["transactions"][0]["operation"], "HELLO")
        for event in report["transactions"]:
            request_opaque = fsx.decode_hri(bytes.fromhex(event["request_frame_hex"]))[1]
            self.assertFalse(request_opaque.startswith(b"FXD1"))
        self.assertEqual(report["steps"][-1]["name"], "CLOSE")
        self.assertEqual(report["bridge_status_summary"], [])
        for event in report["transactions"]:
            self.assertEqual(
                "".join(item["bytes_hex"] for item in event["raw_received"]),
                event["response_frame_hex"],
            )
        self.assertEqual(
            report["raw_receive"],
            [item for event in report["transactions"] for item in event["raw_received"]],
        )

    def test_hello_accepts_confirmation_flags_zero_and_one(self) -> None:
        for required in (0, 1):
            with self.subTest(confirmation_required=required):
                report, _ = run_offline(MainBridgeSimulator(confirmation_required=required))
                self.assertEqual(report["status"], "PASS")
                self.assertEqual(report["hello"]["screen_confirmation"], bool(required))
                self.assertEqual(report["platform"]["screen_confirmation"], bool(required))

    def test_missing_small_file_uses_64_byte_write_read_delete_roundtrip(self) -> None:
        bridge = MainBridgeSimulator(confirmation_required=0)
        bridge.display.files.pop("FTX-1/APP/DATA/SMALL.TXT")
        bridge.display.directories["FTX-1/APP/DATA"] = []
        bridge.display.files["FTX-1/APP/DEMO.FTX1APP"] = b"FXV3" + bytes(5000)
        report, bridge = run_offline(bridge)
        read = report["read"]
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(read["path"], "FTX-1/APP/DATA/FSXTEST.TXT")
        self.assertEqual(read["size_bytes"], 64)
        self.assertEqual(read["method"], "write-read-delete")
        self.assertTrue(read["bytewise_match"])
        self.assertTrue(read["cleanup_verified"])
        self.assertNotIn("FTX-1/APP/DATA/FSXTEST.TXT", bridge.display.files)
        self.assertNotIn("FSXTEST.TXT", bridge.display.directories["FTX-1/APP/DATA"])
        write_begin = next(event for event in report["transactions"]
                           if event["step"] == "READ_SMALL_FILE"
                           and event["operation"] == "WRITE_BEGIN")
        write_frame = fsx.decode_wire(bytes.fromhex(write_begin["request_frame_hex"]))
        path_length = write_frame.payload[0]
        size_offset = 1 + path_length
        self.assertEqual(struct.unpack_from("<I", write_frame.payload, size_offset)[0], 64)
        self.assertEqual(write_frame.payload[-1], 0)
        write_data = next(event for event in report["transactions"]
                          if event["step"] == "READ_SMALL_FILE"
                          and event["operation"] == "WRITE_DATA")
        data_frame = fsx.decode_wire(bytes.fromhex(write_data["request_frame_hex"]))
        self.assertEqual(data_frame.payload, fsx.READBACK_TEST_DATA)

    def test_confirmation_required_skips_fallback_roundtrip(self) -> None:
        bridge = MainBridgeSimulator(confirmation_required=1)
        bridge.display.files.pop("FTX-1/APP/DATA/SMALL.TXT")
        bridge.display.directories["FTX-1/APP/DATA"] = []
        bridge.display.files["FTX-1/APP/DEMO.FTX1APP"] = b"FXV3" + bytes(5000)
        report, bridge = run_offline(bridge)
        read_step = next(step for step in report["steps"] if step["name"] == "READ_SMALL_FILE")
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(read_step["status"], "SKIP")
        self.assertIn("屏幕确认", read_step["reason"])
        self.assertFalse(any(event["operation"] in ("WRITE_BEGIN", "DELETE")
                             for event in report["transactions"]))
        self.assertEqual(bridge.display.screen_prompts, [])

    def test_roundtrip_removes_existing_test_file_first(self) -> None:
        bridge = MainBridgeSimulator(confirmation_required=0)
        bridge.display.files["FTX-1/APP/DATA/FSXTEST.TXT"] = b"old test file"
        bridge.display.directories["FTX-1/APP/DATA"].append("FSXTEST.TXT")
        report, bridge = run_offline(bridge)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["read"]["roundtrip"]["method"], "write-read-delete")
        self.assertEqual(
            bridge.display.deleted,
            ["FTX-1/APP/DATA/FSXTEST.TXT", "FTX-1/APP/DATA/FSXTEST.TXT"],
        )
        self.assertNotIn("FTX-1/APP/DATA/FSXTEST.TXT", bridge.display.files)

    def test_upload_window_is_capped_at_two_and_matches_out_of_order_replies(self) -> None:
        package = self.tmp / "WINDOW2.FTX1APP"
        package.write_bytes(b"FXV3" + bytes(range(256)) * 3)
        report, bridge = run_offline(
            MainBridgeSimulator(platform_version=0x00030107, window=4),
            upload_path=package, reorder_write_data=True, max_window=2, gap_s=0.0,
        )
        self.assertEqual(report["status"], "PASS", report["steps"])
        self.assertEqual(report["hello"]["window"], 4)
        self.assertEqual(report["upload"]["write_window"]["initial_window"], 2)
        self.assertEqual(bridge.serial.max_data_write_burst, 2)
        data_events = [event for event in report["transactions"]
                       if event["operation"] == "WRITE_DATA"]
        self.assertGreater(data_events[0]["response_seq"], data_events[1]["response_seq"])
        for event in data_events:
            if event["outcome"] == "PASS":
                request = fsx.decode_wire(bytes.fromhex(event["request_frame_hex"]))
                response = fsx.decode_wire(bytes.fromhex(event["response_frame_hex"]))
                self.assertEqual(response.seq, request.seq)
                self.assertEqual(response.offset, request.offset + len(request.payload))

    def test_write_data_timeout_retries_same_sequence_and_offset(self) -> None:
        package = self.tmp / "RETRY.FTX1APP"
        package.write_bytes(b"FXV3" + b"timeout retry fixture")
        report, _ = run_offline(
            MainBridgeSimulator(platform_version=0x00030107,
                                drop_reply_kind=fsx.KINDS["WRITE_DATA"], drop_reply_count=1),
            upload_path=package, retries=1,
        )
        self.assertEqual(report["status"], "PASS")
        data_events = [event for event in report["transactions"]
                       if event["operation"] == "WRITE_DATA"]
        self.assertEqual([event["outcome"] for event in data_events], ["TIMEOUT", "PASS"])
        first = fsx.decode_wire(bytes.fromhex(data_events[0]["request_frame_hex"]))
        retry = fsx.decode_wire(bytes.fromhex(data_events[1]["request_frame_hex"]))
        self.assertEqual((retry.seq, retry.offset, retry.payload),
                         (first.seq, first.offset, first.payload))

    def test_lost_earlier_ack_is_inferred_from_cumulative_offset(self) -> None:
        package = self.tmp / "INFER.FTX1APP"
        package.write_bytes(b"FXV3" + bytes(range(256)) * 3)
        report, _ = run_offline(
            MainBridgeSimulator(platform_version=0x00030107,
                                drop_reply_kind=fsx.KINDS["WRITE_DATA"], drop_reply_count=1),
            upload_path=package, max_window=2, gap_s=0.0,
        )
        self.assertEqual(report["status"], "PASS")
        data_events = [event for event in report["transactions"]
                       if event["operation"] == "WRITE_DATA"]
        self.assertTrue(any(event["outcome"] == "ACK_INFERRED" for event in data_events))
        self.assertFalse(any(event["fsu_status_code"] == 12 for event in data_events))

    def test_concurrent_bridge_busy_restarts_and_downgrades_to_serial(self) -> None:
        package = self.tmp / "BUSY.FTX1APP"
        package.write_bytes(b"FXV3" + bytes(range(256)) * 3)
        report, bridge = run_offline(
            MainBridgeSimulator(platform_version=0x00030107, window=2,
                                bridge_busy_kind=fsx.KINDS["WRITE_DATA"], bridge_busy_count=2),
            upload_path=package, max_window=2, gap_s=0.0,
        )
        self.assertEqual(report["status"], "PASS")
        downgrade = report["upload"]["write_window"]["window_downgrade"]
        self.assertEqual((downgrade["from"], downgrade["to"]), (2, 1))
        self.assertEqual(downgrade["reason"], "BRIDGE BUSY")
        self.assertEqual(bridge.display.installed, ["FTX-1/APP/BUSY.FTX1APP"])
        self.assertEqual(sum(event.get("bridge_status_code") == 2
                             for event in report["transactions"]), 2)

    def test_old_platform_or_single_hello_window_remains_serial(self) -> None:
        package = self.tmp / "SERIAL.FTX1APP"
        package.write_bytes(b"FXV3" + bytes(range(256)) * 2)
        cases = ((0x00030106, 2), (0x00030107, 1))
        for version, advertised_window in cases:
            with self.subTest(platform_version=version, hello_window=advertised_window):
                report, bridge = run_offline(
                    MainBridgeSimulator(platform_version=version, window=advertised_window),
                    upload_path=package, max_window=2, gap_s=0.0,
                )
                self.assertEqual(report["status"], "PASS")
                self.assertEqual(report["upload"]["write_window"]["initial_window"], 1)
                self.assertEqual(bridge.serial.max_data_write_burst, 1)

    def test_window_two_platform_uploads_serially_by_default(self) -> None:
        package = self.tmp / "DEFAULT.FTX1APP"
        package.write_bytes(b"FXV3" + bytes(range(256)) * 3)
        report, bridge = run_offline(
            MainBridgeSimulator(platform_version=0x00030107, window=2), upload_path=package)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["upload"]["write_window"]["initial_window"], 1)
        self.assertEqual(bridge.serial.max_data_write_burst, 1)
        self.assertEqual(fsx.parse_args([]).window, 1)

    def test_window_two_spaces_overlapping_writes(self) -> None:
        package = self.tmp / "PACED.FTX1APP"
        package.write_bytes(b"FXV3" + bytes(range(256)) * 3)
        sleeps: list[float] = []
        original = fsx.time.sleep
        fsx.time.sleep = sleeps.append
        try:
            report, _ = run_offline(
                MainBridgeSimulator(platform_version=0x00030107, window=2),
                upload_path=package, max_window=2, gap_s=0.02)
        finally:
            fsx.time.sleep = original
        self.assertEqual(report["status"], "PASS")
        self.assertGreaterEqual(sleeps.count(0.02), 1)

    def test_no_request_uses_a_64_byte_aligned_wire_frame(self) -> None:
        payload = fsx.path_payload("FTX-1/APP/DATA/FSXTEST.TXT")
        self.assertEqual((payload[0], len(payload)), (26, 28))
        for tail in (27, 91, 155, 219):
            chunks = fsx.split_chunks(bytes(238 + tail))
            self.assertEqual([(len(part), offset) for part, offset in chunks],
                             [(238, 0), (tail - 1, 238), (1, 238 + tail - 1)])
        package = self.tmp / "TAIL.FTX1APP"
        package.write_bytes(b"FXV3" + bytes(238 + 27 - 4))
        report, bridge = run_offline(
            MainBridgeSimulator(platform_version=0x00030107), upload_path=package)
        self.assertEqual(report["status"], "PASS", report["steps"])
        self.assertEqual(bridge.display.installed, ["FTX-1/APP/TAIL.FTX1APP"])

    def test_missing_data_directory_skips_roundtrip_and_still_benches(self) -> None:
        bridge = MainBridgeSimulator(confirmation_required=0, platform_version=0x00030108)
        bridge.display.directories = {"FTX-1/APP": ["SYSINFO.ftx1app"]}
        bridge.display.files = {"FTX-1/APP/SYSINFO.ftx1app": bytes(60_456)}
        report, _ = run_offline(bridge, bench=True, bench_size=4096, max_window=2, gap_s=0.0)
        self.assertEqual(report["status"], "PASS", report["steps"])
        steps = {step["name"]: step for step in report["steps"]}
        self.assertEqual(steps["READ_SMALL_FILE"]["status"], "SKIP")
        self.assertIn("DATA", steps["READ_SMALL_FILE"]["reason"])
        self.assertEqual(report["bench"]["size_bytes"], 4096)
        self.assertIn("median_gap_ms", report["bench"]["pacing"])
        self.assertEqual(list(bridge.display.files), ["FTX-1/APP/SYSINFO.ftx1app"])
        self.assertEqual(bridge.display.installed, [])

    def test_unclosed_previous_session_is_released(self) -> None:
        bridge = MainBridgeSimulator(platform_version=0x00030108)
        original = bridge.display._handle
        stale = {"active": True, "aborted": 0}

        def handle(request: fsx.Frame) -> fsx.Frame:
            if stale["active"] and request.kind == fsx.KINDS["OPEN"]:
                return bridge.display._nak(request, 4, sid=0x7777)
            if stale["active"] and request.kind == fsx.KINDS["ABORT"]:
                self.assertEqual(request.session_id, 0x7777)
                stale.update(active=False, aborted=1)
                return bridge.display._ack(request, sid=0)
            return original(request)

        bridge.display._handle = handle
        report, _ = run_offline(bridge)
        self.assertEqual(report["status"], "PASS", report["steps"])
        self.assertEqual(stale["aborted"], 1)
        self.assertGreater(report["transactions"][0]["seq"], 1000)

    def test_bench_writes_reports_metrics_and_deletes_file(self) -> None:
        report, bridge = run_offline(
            MainBridgeSimulator(confirmation_required=0, platform_version=0x00030107),
            bench=True, bench_size=1024,
        )
        bench = report["bench"]
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(bench["size_bytes"], 1024)
        self.assertGreater(bench["transfer_elapsed_s"], 0)
        self.assertGreater(bench["average_chunk_rtt_ms"], 0)
        self.assertGreater(bench["throughput_kib_s"], 0)
        self.assertTrue(bench["cleanup_verified"])
        self.assertNotIn(bench["path"], bridge.display.files)
        self.assertEqual(bench["path"].rsplit("/", 1)[0], "FTX-1/APP/DATA")
        log_path = self.tmp / "bench.log"
        fsx.write_log(log_path, report)
        logged = json.loads(log_path.read_text(encoding="utf-8"))
        self.assertEqual(logged["bench"]["size_bytes"], 1024)
        stdout = io.StringIO()
        with mock.patch.object(fsx, "run_cli", return_value=(report, log_path)):
            with contextlib.redirect_stdout(stdout):
                self.assertEqual(fsx.main(["--port", "COM5", "--bench"]), 0)
        self.assertIn("基准上传完成", stdout.getvalue())

    def test_bench_runs_when_small_file_read_is_skipped(self) -> None:
        bridge = MainBridgeSimulator(confirmation_required=1, platform_version=0x00030107)
        bridge.display.files.pop("FTX-1/APP/DATA/SMALL.TXT")
        bridge.display.directories["FTX-1/APP/DATA"] = []
        bridge.display.files["FTX-1/APP/DEMO.FTX1APP"] = b"FXV3" + bytes(5000)
        report, bridge = run_offline(bridge, bench=True, bench_size=64)
        read_step = next(step for step in report["steps"] if step["name"] == "READ_SMALL_FILE")
        self.assertEqual(read_step["status"], "SKIP")
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(report["bench"]["cleanup_verified"])
        self.assertEqual(bridge.display.directories["FTX-1/APP/DATA"], [])

    def test_bench_cli_size_and_default(self) -> None:
        self.assertEqual(fsx.parse_args(["--bench"]).bench, 65_536)
        self.assertEqual(fsx.parse_args(["--bench", "131072"]).bench, 131_072)
        self.assertEqual(fsx.parse_args(["--bench", "4194304"]).bench, 4_194_304)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            fsx.parse_args(["--bench", "4194305"])

    def test_upload_does_not_prompt_when_confirmation_flag_is_zero(self) -> None:
        package = self.tmp / "NO_CONFIRM.ftx1app"
        package.write_bytes(b"FXV3" + b"offline no-confirm app")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            report, bridge = run_offline(
                MainBridgeSimulator(confirmation_required=0), upload_path=package,
            )
        self.assertEqual(report["status"], "PASS")
        self.assertFalse(report["upload"]["screen_confirmation"])
        self.assertEqual(bridge.display.screen_prompts, [])
        self.assertNotIn("确认", stderr.getvalue())

    def test_delete_does_not_prompt_when_confirmation_flag_is_zero(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            report, bridge = run_offline(
                MainBridgeSimulator(confirmation_required=0),
                delete_path="FTX-1/APP/DATA/SMALL.TXT",
            )
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(bridge.display.screen_prompts, [])
        self.assertNotIn("确认", stderr.getvalue())

    def test_delete_file_and_app(self) -> None:
        for path in ("FTX-1/APP/DATA/SMALL.TXT", "FTX-1/APP/DEMO.FTX1APP"):
            with self.subTest(path=path):
                report, bridge = run_offline(MainBridgeSimulator(), delete_path=path)
                self.assertEqual(report["status"], "PASS")
                self.assertTrue(any(step["name"] == "DELETE" and step["status"] == "PASS"
                                    for step in report["steps"]))
                self.assertEqual(bridge.display.deleted, [path])

    def test_same_name_upload_never_overwrites_without_replace(self) -> None:
        package = self.tmp / "DEMO.FTX1APP"
        package.write_bytes(b"FXV3" + b"must not replace existing app")
        bridge = MainBridgeSimulator()
        original = bridge.display.files["FTX-1/APP/DEMO.FTX1APP"]
        report, bridge = run_offline(bridge, upload_path=package)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(bridge.display.files["FTX-1/APP/DEMO.FTX1APP"], original)
        self.assertEqual(bridge.display.deleted, [])
        self.assertFalse(any(event["operation"] == "WRITE_BEGIN"
                             for event in report["transactions"]))

    def test_running_app_busy_rejects_delete_and_install_without_changes(self) -> None:
        delete_bridge = MainBridgeSimulator(
            fsu_busy_kind=fsx.KINDS["DELETE"], fsu_busy_count=2,
        )
        original = delete_bridge.display.files["FTX-1/APP/DATA/SMALL.TXT"]
        delete_report, delete_bridge = run_offline(
            delete_bridge, delete_path="FTX-1/APP/DATA/SMALL.TXT",
        )
        self.assertEqual(delete_report["status"], "FAIL")
        self.assertEqual(delete_bridge.display.files["FTX-1/APP/DATA/SMALL.TXT"], original)
        self.assertEqual(delete_bridge.display.deleted, [])

        install_bridge = MainBridgeSimulator(
            fsu_busy_kind=fsx.KINDS["INSTALL"], fsu_busy_count=2,
        )
        before = dict(install_bridge.display.files)
        runner = fsx.SelfTestRunner(
            FakeSerial(install_bridge), timeout_s=0.01, retries=0, busy_retries=1,
            confirm_timeout_s=0.01, backoff=(0.0,),
        )
        runner.rpc.step_name = "INSTALL"
        runner._hello()
        runner._open()
        runner._caps()
        with self.assertRaises(fsx.FsuError) as raised:
            runner.rpc.request(fsx.KINDS["INSTALL"], bytes(68))
        self.assertEqual(raised.exception.code, 4)
        self.assertEqual(install_bridge.display.files, before)
        self.assertEqual(install_bridge.display.installed, [])

    def test_replace_deletes_same_named_app_before_upload(self) -> None:
        package = self.tmp / "DEMO.FTX1APP"
        package.write_bytes(b"FXV3" + b"replacement app package")
        report, bridge = run_offline(MainBridgeSimulator(), upload_path=package, replace=True)
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(report["upload"]["replaced_existing"])
        self.assertEqual(bridge.display.deleted, ["FTX-1/APP/DEMO.FTX1APP"])
        self.assertEqual(bridge.display.installed, ["FTX-1/APP/DEMO.FTX1APP"])

    def test_session_expiry_reopens_and_retries_once(self) -> None:
        report, bridge = run_offline(MainBridgeSimulator(
            expire_session_kind=fsx.KINDS["CAPS"], expire_session_count=1,
        ))
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(bridge.display.hello_count, 2)
        self.assertEqual(bridge.display.open_count, 2)
        self.assertEqual(next(step for step in report["steps"] if step["name"] == "CAPS")["status"],
                         "PASS")
        self.assertTrue(any(event["fsu_status_code"] == 3 for event in report["transactions"]))

    def test_session_expiry_is_not_retried_more_than_once(self) -> None:
        report, _ = run_offline(MainBridgeSimulator(
            expire_session_kind=fsx.KINDS["CAPS"], expire_session_count=2,
        ))
        caps = next(step for step in report["steps"] if step["name"] == "CAPS")
        expired_caps = [event for event in report["transactions"]
                        if event["step"] == "CAPS" and event["fsu_status_code"] == 3]
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(caps["status"], "FAIL")
        self.assertEqual(len(expired_caps), 2)

    def test_delete_path_allowlist_excludes_platform_ui_and_roots(self) -> None:
        self.assertEqual(
            fsx.normalize_remote_path("FTX-1/APP/DATA/SMALL.TXT", "delete"),
            "FTX-1/APP/DATA/SMALL.TXT",
        )
        self.assertEqual(
            fsx.normalize_remote_path("FTX-1/APP/DEMO.FTX1APP", "delete"),
            "FTX-1/APP/DEMO.FTX1APP",
        )
        denied = (
            ("FTX-1/APP", "delete"),
            ("FTX-1/APP/DATA", "delete"),
            ("FTX-1/APP/UI/BUILD.ID", "read"),
            ("FTX-1/APP/UI/BUILD.ID", "delete"),
        )
        for path, operation in denied:
            with self.subTest(path=path, operation=operation), self.assertRaises(fsx.ProtocolError):
                fsx.normalize_remote_path(path, operation)

    def test_cli_delete_and_replace_options(self) -> None:
        delete_args = fsx.parse_args(["--port", "COM5", "--delete", "FTX-1/APP/DATA/SMALL.TXT"])
        self.assertEqual(delete_args.delete, "FTX-1/APP/DATA/SMALL.TXT")
        package = self.tmp / "FSX_TEST.ftx1app"
        replace_args = fsx.parse_args([
            "--port", "COM5", "--upload", str(package), "--replace",
        ])
        self.assertTrue(replace_args.replace)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            fsx.parse_args(["--replace"])

    def test_no_response_is_reported_as_timeout(self) -> None:
        report, _ = run_offline(MainBridgeSimulator(drop_kind=fsx.KINDS["HELLO"], drop_count=1))
        hello = next(step for step in report["steps"] if step["name"] == "HELLO")
        event = next(event for event in report["transactions"] if event["step"] == "HELLO")
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(event["outcome"], "TIMEOUT")
        self.assertIsNone(event["response_frame_hex"])
        self.assertEqual(event["raw_received"], [])
        self.assertIn("超时", hello["reason"])

    def test_partial_response_bytes_are_logged_with_receive_time(self) -> None:
        report, _ = run_offline(MainBridgeSimulator(
            partial_hri_kind=fsx.KINDS["HELLO"], partial_hri_bytes=5,
        ))
        event = next(event for event in report["transactions"] if event["step"] == "HELLO")
        self.assertEqual(event["outcome"], "TIMEOUT")
        self.assertIsNone(event["response_frame_hex"])
        self.assertEqual(len(event["raw_received"]), 5)
        self.assertEqual("".join(item["bytes_hex"] for item in event["raw_received"]),
                         "015A303032")
        self.assertTrue(all(item["received_at"] for item in event["raw_received"]))
        self.assertTrue(all(item in report["raw_receive"] for item in event["raw_received"]))

    def test_bridge_closed_status_summary_records_time(self) -> None:
        report, _ = run_offline(MainBridgeSimulator(bridge_open=False))
        self.assertEqual(report["status"], "FAIL")
        event = next(event for event in report["transactions"]
                     if event["bridge_status_code"] == 1)
        summary = next(item for item in report["bridge_status_summary"]
                       if item["status_code"] == 1)
        self.assertEqual(summary["reason"], "桥已关闭。请先让电台进入 DISPLAY 的 FSX 桌面。")
        self.assertEqual(summary["count"], 1)
        self.assertEqual(summary["occurrences"][0]["received_at"],
                         event["response_received_at"])
        self.assertTrue(event["response_received_at"])

    def test_bridge_status_summary_counts_repeated_codes(self) -> None:
        report, _ = run_offline(MainBridgeSimulator(
            bridge_busy_kind=fsx.KINDS["CAPS"], bridge_busy_count=2,
        ))
        summary = next(item for item in report["bridge_status_summary"]
                       if item["status_code"] == 2)
        events = [event for event in report["transactions"]
                  if event["bridge_status_code"] == 2]
        self.assertEqual(summary["count"], 2)
        self.assertEqual(len(summary["occurrences"]), 2)
        self.assertEqual([item["received_at"] for item in summary["occurrences"]],
                         [event["response_received_at"] for event in events])
    def test_bridge_busy_is_distinct_and_recovers(self) -> None:
        report, _ = run_offline(MainBridgeSimulator(
            bridge_busy_kind=fsx.KINDS["CAPS"], bridge_busy_count=1,
        ))
        busy = next(event for event in report["transactions"] if event["outcome"] == "BRIDGE_ERROR")
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(busy["bridge_status_code"], 2)
        self.assertIn("MAIN 桥接收队列忙", busy["reason"])

    def test_first_hello_bridge_busy_is_logged_without_failing(self) -> None:
        report, _ = run_offline(MainBridgeSimulator(
            bridge_busy_kind=fsx.KINDS["HELLO"], bridge_busy_count=1,
        ))
        hello = next(step for step in report["steps"] if step["name"] == "HELLO")
        busy = next(event for event in report["transactions"] if event["bridge_status_code"] == 2)
        summary = next(item for item in report["bridge_status_summary"] if item["status_code"] == 2)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(hello["status"], "PASS")
        self.assertEqual(busy["outcome"], "BRIDGE_ERROR")
        self.assertEqual(summary["count"], 1)

    def test_fsu_busy_is_distinct_and_recovers(self) -> None:
        report, _ = run_offline(MainBridgeSimulator(
            fsu_busy_kind=fsx.KINDS["CAPS"], fsu_busy_count=1,
        ))
        busy = next(event for event in report["transactions"] if event["outcome"] == "FSU_BUSY")
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(busy["fsu_status_code"], 4)
        self.assertIn("平台忙", busy["reason"])

    def test_bad_hri_checksum_is_reported_as_protocol_error(self) -> None:
        report, _ = run_offline(MainBridgeSimulator(bad_hri_kind=fsx.KINDS["CAPS"]))
        platform = next(step for step in report["steps"] if step["name"] == "CAPS")
        event = next(event for event in report["transactions"] if event["step"] == "CAPS")
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(event["outcome"], "PROTOCOL_ERROR")
        self.assertIsNotNone(event["response_frame_hex"])
        self.assertIn("checksum", platform["reason"])

    def test_bad_fsu_crc_is_reported_as_protocol_error(self) -> None:
        report, _ = run_offline(MainBridgeSimulator(bad_crc_kind=fsx.KINDS["CAPS"]))
        platform = next(step for step in report["steps"] if step["name"] == "CAPS")
        event = next(event for event in report["transactions"] if event["step"] == "CAPS")
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(event["outcome"], "PROTOCOL_ERROR")
        self.assertIsNotNone(event["response_frame_hex"])
        self.assertIn("CRC32", platform["reason"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
