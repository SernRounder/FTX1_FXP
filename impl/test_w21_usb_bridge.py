#!/usr/bin/env python3
"""v3.1.10 USB-HRI <-> E9 bridge recovery, FSU1 service, and Web Serial tests."""
from __future__ import annotations

import ctypes
import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_MODE_ARM, UC_PROT_ALL, Uc
from unicorn.arm_const import (
    UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC,
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_SP,
    UC_CPU_ARM_CORTEX_A9,
)

HERE = Path(__file__).resolve().parent
WORK = HERE.parent
TOOLS_WEBSERIAL = WORK / "tools" / "webserial"
FXP_DIR = Path(os.environ.get("FSX_FXP_ROOT", WORK / "release-inputs" / "vendor" / "fxp"))


def _fxp_python() -> Path | None:
    for name in ("FSX_FXP_PYTHON", "FXP_PYTHON"):
        configured = os.environ.get(name)
        if configured and Path(configured).is_file():
            return Path(configured).resolve()
    for command in ("python3", "python"):
        found = shutil.which(command)
        if found:
            return Path(found).resolve()
    for candidate in (
        WORK / "tools" / "fxp-venv" / "bin" / "python",
        WORK / "tools" / "fxp-venv" / "Scripts" / "python.exe",
    ):
        if candidate.is_file():
            return candidate.resolve()
    return None


for p in (str(HERE), str(WORK / "apps"), str(WORK / "tools"), str(TOOLS_WEBSERIAL)):
    if p not in sys.path:
        sys.path.insert(0, p)

import protocol as fsu_proto  # noqa: E402
from client import RadioClient  # noqa: E402
import validate_webserial  # noqa: E402
from test_fsx_r9 import (  # noqa: E402
    R9Machine, SENTINEL_RET,
)
from v3_test_support import build_inline_v3_pkg, run_r9_desktop_lifecycle  # noqa: E402
from fsx_v3_pack import CAPS_STAGE1  # noqa: E402
from sfl_tool import unpack_sfl  # noqa: E402

R9Machine._ALLOW_DESKTOP_SNAPSHOT = True

UART_RX_TABLE_ENTRY = 0x604C9858
UART_RX_TASK = 0x604C9904
STOCK_UART_SIO_READ = 0x6041C834
UART_TX_PROTO_ENTRY = 0x6041464C
STOCK_UART_TX_QUEUE = 0x604C1A1C
STOCK_UART_RX_TARGET = 0x604C965C
STOCK_TOUCH_SEND = 0x60414A1C
CAP_USB_TRANSPORT = 1 << 20
PKT_SCRATCH = 0x609F8400
CTX_SCRATCH = 0x609F8800
LOG_SCRATCH = 0x609FA900
STOCK_PROTO_SEND = 0x60414A1C
STOCK_RAW_CHECKSUM = 0x60414720
STOCK_UART_POOL_ALLOC = 0x604C1934
STOCK_ACK_TIMER = 0x6047A748
STOCK_ACK_RETRY_TASK = 0x604154CC
STOCK_ACK_CLAIM_TX = 0x60414770
PROTO_TEST_STOP = 0x60FF0000
PROTO_TEST_STACK = 0x60FFF000
PROTO_TEST_INPUT = 0x60730000
PROTO_TEST_OBJECT = 0x60740000
RETRY_ACTIVE = 0x607C02BD
RETRY_COUNT = 0x607C02BF
STOCK_TX_TASK = 0x604C19AC
STOCK_TX_INIT = 0x6041C910
STOCK_QUEUE_RECEIVE = 0x6047B710
STOCK_EVENT_SIGNAL = 0x604797C8
STOCK_IRQ_SAVE = 0x604BFA8C
STOCK_IRQ_RESTORE = 0x604BFAAC
STOCK_TX_ISR = 0x6041CD58
STOCK_SIO_STATE = 0x608C0AC4
STOCK_TX_RING = 0x608C0B3C
STOCK_TX_END = 0x608C1B3C
STOCK_UART_BASE = 0xE8009800
STOCK_UART_TDR = STOCK_UART_BASE + 0x0C
STOCK_UART_SCR = STOCK_UART_BASE + 0x08
STOCK_UART_FDR = STOCK_UART_BASE + 0x1C
STOCK_TASK_CONTEXT = 0x60700000


def _task_tmp() -> Path:
    root = Path(os.environ.get("FSX_TASK_TMPDIR", os.environ.get("TMPDIR", WORK / "tmp"))).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _host_cc() -> list[str]:
    zig = shutil.which("zig") or os.environ.get("FXP_ZIG", "")
    if zig and Path(zig).exists():
        return [str(zig), "cc"]
    for cand in ("/usr/bin/clang", "/usr/bin/gcc", shutil.which("cc") or ""):
        if cand and Path(cand).exists():
            return [cand]
    raise RuntimeError("No host C compiler found")


def _make_e9_wire(raw_payload: bytes) -> bytearray:
    assert len(raw_payload) <= 266
    pkt = bytearray(270)
    pkt[0] = 0xE9
    struct.pack_into("<H", pkt, 1, len(raw_payload))
    pkt[3:3 + len(raw_payload)] = raw_payload
    pkt[269] = sum(pkt[:269]) & 0xFF
    return pkt


def _main_hri_z_to_e9(hri_wire: bytes) -> bytes:
    """Model MAIN Z handling, stock_disp_send checksum, queue copy, and SCI1 TX."""
    command, opaque = fsu_proto.decode_hri(hri_wire)
    assert command == "Z" and len(opaque) <= 266

    packet = bytearray(270)
    packet[0] = 0xE9
    packet[1] = len(opaque) & 0xFF
    packet[2] = (len(opaque) >> 8) & 0xFF
    packet[3:3 + len(opaque)] = opaque
    # stock_disp_send @ 0xFFEE44E8 writes the checksum at len - 1.
    packet[269] = sum(packet[:269]) & 0xFF
    # The enqueue and SCI1 ISR copy exactly 270 bytes without shifting fields.
    return bytes(packet)


def _main_d2m_e9_gate(frame: bytes, *, e9_hook_enabled: bool = True) -> bytes | None:
    """Model MAIN D2M length hooks and stock whole-frame checksum gate from RX disassembly."""
    if not e9_hook_enabled or len(frame) != 270 or frame[0] != 0xE9:
        return None
    if (sum(frame[:-1]) & 0xFF) != frame[-1]:
        return None
    return frame


def _make_e8_pkt(op: int, b3: int = 0, w4_7: int = 0, b8: int = 0) -> bytes:
    return struct.pack("<BBBBIB", 0xE8, op, 0xF8, b3, w4_7 & 0xFFFFFFFF, b8)


def _bridge_credit_events(events: list[tuple[bytes, int]]) -> list[tuple[bytes, int]]:
    # FSU requests restore the whole window (2); drops and plugin transports return 1.
    packets = [_make_e8_pkt(0x16, b3=3, w4_7=value) for value in (1, 2)]
    return [event for event in events if event[0] in packets and event[1] == 9]


class _FakeBridgePort:
    """In-memory bidirectional byte transport bridging RadioClient to host fsu_service_core SO."""

    def __init__(self, lib: ctypes.CDLL, svc_buf: ctypes.Array, now_ms_box: list[int]) -> None:
        self.lib = lib
        self.svc_buf = svc_buf
        self.now_ms_box = now_ms_box
        self.to_host = bytearray()
        self.decoder = fsu_proto.StreamDecoder()

    def write_from_host(self, data: bytes) -> None:
        for frame in self.decoder.feed(data):
            if frame.kind == fsu_proto.Kind.BRIDGE_ERROR:
                continue
            inner = fsu_proto.encode_inner(frame)
            req = (ctypes.c_uint8 * len(inner)).from_buffer_copy(inner)
            resp = (ctypes.c_uint8 * 512)()
            resp_len = ctypes.c_uint16(0)
            self.now_ms_box[0] += 5
            rc = self.lib.fsu_service_handle(
                self.svc_buf, req, len(inner), resp, 512,
                ctypes.byref(resp_len), self.now_ms_box[0],
            )
            if rc == 0 and resp_len.value > 0:
                raw_resp = bytes(resp[:resp_len.value])
                decoded = fsu_proto.decode_inner(raw_resp)
                self.to_host.extend(fsu_proto.encode_wire(decoded))

    def read_to_host(self) -> bytes:
        out = bytes(self.to_host)
        self.to_host.clear()
        return out


class _HelloFlagPort:
    """Minimal FSU peer for verifying legacy and current HELLO confirmation flags."""

    def __init__(self, confirmation_flags: int) -> None:
        self.confirmation_flags = confirmation_flags
        self.decoder = fsu_proto.StreamDecoder()
        self.to_host = bytearray()

    def write_from_host(self, data: bytes) -> None:
        for request in self.decoder.feed(data):
            if request.kind == fsu_proto.Kind.HELLO:
                payload = struct.pack("<IHHHH", 0x0003010A, 0x0301, 238, 2,
                                      self.confirmation_flags)
                reply = fsu_proto.Frame(fsu_proto.Kind.ACK, seq=request.seq, payload=payload)
            elif request.kind == fsu_proto.Kind.OPEN:
                reply = fsu_proto.Frame(fsu_proto.Kind.ACK, session_id=0x12345678,
                                        seq=request.seq, payload=b"\x01")
            else:
                reply = fsu_proto.Frame(fsu_proto.Kind.ACK, seq=request.seq)
            self.to_host.extend(fsu_proto.encode_wire(reply))

    def read_to_host(self) -> bytes:
        out = bytes(self.to_host)
        self.to_host.clear()
        return out


class W21UsbBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp_ctx = tempfile.TemporaryDirectory(dir=_task_tmp(), prefix="w21-test-")
        self.tmp = Path(self._tmp_ctx.name)

    def tearDown(self) -> None:
        self._tmp_ctx.cleanup()

    def _compile_fsu_host_so(self) -> Path:
        harness_c = self.tmp / "fsu_host_harness.c"
        so_path = self.tmp / "libfsu_test.so"
        harness_c.write_text(r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "fsu_service_core.h"

static char g_root[1024];
static int g_busy = 0;
static uint32_t g_rng = 0x10203040u;
static FILE *g_wfp = NULL;
static char g_wpath[256];

void host_harness_reset(const char *root, int busy) {
    snprintf(g_root, sizeof(g_root), "%s", root);
    g_busy = busy;
    g_rng = 0x10203040u;
    if (g_wfp) { fclose(g_wfp); g_wfp = NULL; }
    g_wpath[0] = '\0';
}
void host_harness_set_busy(int busy) { g_busy = busy; }

static void full_path(char *out, size_t cap, const char *rel) {
    snprintf(out, cap, "%s/%s", g_root, rel);
}

static uint32_t h_random(void *ctx) {
    (void)ctx;
    g_rng = g_rng * 1664525u + 1013904223u;
    return g_rng ? g_rng : 1u;
}
static int h_is_busy(void *ctx) { (void)ctx; return g_busy; }
static int h_stat(void *ctx, const char *path, uint32_t *size, int *is_dir) {
    (void)ctx;
    char p[1200]; full_path(p, sizeof(p), path);
    FILE *f = fopen(p, "rb");
    if (!f) {
        if (strcmp(path, "FTX-1/APP") == 0 || strcmp(path, "FTX-1/APP/DATA") == 0) {
            if (size) *size = 0;
            if (is_dir) *is_dir = 1;
            return 0;
        }
        return -1;
    }
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fclose(f);
    if (size) *size = (uint32_t)sz;
    if (is_dir) *is_dir = 0;
    return 0;
}
static int h_list_page(void *ctx, const char *path, uint32_t cursor,
                       uint8_t *out, uint16_t cap, uint16_t *out_len,
                       uint32_t *next_cursor, int *done) {
    (void)ctx; (void)path; (void)cursor;
    const char *items = "DATA/\nDEMO3.ftx1app\n";
    uint16_t n = (uint16_t)strlen(items);
    if (n > cap) n = cap;
    memcpy(out, items, n);
    *out_len = n;
    *next_cursor = 2u;
    *done = 1;
    return 0;
}
static int h_read_at(void *ctx, const char *path, uint32_t off,
                     uint8_t *out, uint16_t cap, uint16_t *out_len) {
    (void)ctx;
    char p[1200]; full_path(p, sizeof(p), path);
    FILE *f = fopen(p, "rb");
    if (!f) return -1;
    if (fseek(f, (long)off, SEEK_SET) != 0) { fclose(f); return -1; }
    size_t nr = fread(out, 1u, cap, f);
    fclose(f);
    *out_len = (uint16_t)nr;
    return 0;
}
static int h_create_temp(void *ctx, const char *path) {
    (void)ctx;
    if (g_wfp) { fclose(g_wfp); g_wfp = NULL; }
    char p[1200]; full_path(p, sizeof(p), path);
    g_wfp = fopen(p, "wb");
    if (!g_wfp) return -1;
    snprintf(g_wpath, sizeof(g_wpath), "%s", path);
    return 0;
}
static int h_write_at(void *ctx, const char *path, uint32_t off,
                      const uint8_t *data, uint16_t len, uint16_t *written) {
    (void)ctx; (void)path;
    if (!g_wfp) return -1;
    if (fseek(g_wfp, (long)off, SEEK_SET) != 0) return -1;
    size_t nw = fwrite(data, 1u, len, g_wfp);
    if (written) *written = (uint16_t)nw;
    return (nw == len) ? 0 : -1;
}
static int h_flush(void *ctx, const char *path) {
    (void)ctx; (void)path;
    if (g_wfp) fflush(g_wfp);
    return 0;
}
static int h_close(void *ctx, const char *path) {
    (void)ctx; (void)path;
    if (g_wfp) { fclose(g_wfp); g_wfp = NULL; }
    return 0;
}
static int h_rename_new(void *ctx, const char *from, const char *to) {
    (void)ctx;
    if (g_wfp) { fclose(g_wfp); g_wfp = NULL; }
    char fpath[1200], tpath[1200];
    full_path(fpath, sizeof(fpath), from);
    full_path(tpath, sizeof(tpath), to);
    FILE *chk = fopen(tpath, "rb");
    if (chk) { fclose(chk); return -1; }
    return rename(fpath, tpath) == 0 ? 0 : -1;
}
static int h_remove(void *ctx, const char *path) {
    (void)ctx;
    char p[1200]; full_path(p, sizeof(p), path);
    return remove(p) == 0 ? 0 : -1;
}
static int h_verify_sig(void *ctx, const char *path, uint32_t size,
                        const uint8_t digest[32], uint32_t key_id,
                        const uint8_t sig[64]) {
    (void)ctx; (void)path; (void)size;
    if (key_id != 0u) return 0;
    return memcmp(sig, digest, 32u) == 0;
}

uint32_t host_harness_service_bytes(void) { return (uint32_t)sizeof(fsu_service_t); }
void host_harness_init_service(void *svc_buf) {
    fsu_io_t io;
    memset(&io, 0, sizeof(io));
    io.random_id = h_random;
    io.is_busy = h_is_busy;
    io.supported_capabilities = 0xFFFFFFFFFFFFFFFFULL;
    io.list_page = h_list_page;
    io.stat = h_stat;
    io.read_at = h_read_at;
    io.create_temp = h_create_temp;
    io.write_at = h_write_at;
    io.flush = h_flush;
    io.close_file = h_close;
    io.rename_new = h_rename_new;
    io.remove = h_remove;
    io.verify_signature = h_verify_sig;
    fsu_service_init((fsu_service_t *)svc_buf, &io);
}
''', encoding="utf-8")
        cmd = _host_cc() + [
            "-shared", "-fPIC", "-O2", "-Wall", "-Wextra",
            f"-I{HERE}",
            str(harness_c),
            str(HERE / "fsu_service_core.c"),
            str(HERE / "fsu_sha256.c"),
            "-o", str(so_path),
        ]
        subprocess.run(cmd, check=True)
        return so_path

    def test_00_client_accepts_legacy_and_no_confirm_flags(self) -> None:
        for flags, expected in ((0, False), (1, True)):
            client = RadioClient(transport=_HelloFlagPort(flags))
            opened = client.connect()
            self.assertNotEqual(opened.session_id, 0)
            self.assertEqual(client.confirmation_required, expected)
            client.close()

    def test_01_fsu1_service_core_loopback_and_webserial(self) -> None:
        """Exercise real fsu_service_core.c + Web Serial client, protocol, and HTML validator."""
        extracted_js = self.tmp / "webserial_extracted.js"
        html = (TOOLS_WEBSERIAL / "webserial.html").read_text(encoding="utf-8")
        ok, msg, _ = validate_webserial.validate_html(html)
        self.assertIn("BUSY_BACKOFF_MS = [250, 500, 1000, 2000, 4000]", html)
        self.assertIn("class BridgeBusyError", html)
        self.assertIn("error instanceof BridgeBusyError", html)
        self.assertIn("frame.kind === Kind.NAK && frame.status === FSU_BUSY", html)
        self.assertIn("confirmationFlags !== 0 && confirmationFlags !== 1", html)
        self.assertIn("await sendRequest(Kind.DELETE, payload, 0, timeout, retries)", html)
        self.assertIn("window.confirm(question)", html)
        client_source = (TOOLS_WEBSERIAL / "client.py").read_text(encoding="utf-8")
        self.assertIn("confirmation_flags not in (0, 1)", client_source)
        self.assertLess(html.index("sendRequest(Kind.HELLO"), html.index("sendRequest(Kind.OPEN"))
        self.assertLess(html.index("sendRequest(Kind.OPEN"), html.index("sendRequest(Kind.CAPS"))
        self.assertTrue(ok, msg)
        self.assertEqual(
            validate_webserial.main_result if hasattr(validate_webserial, "main_result") else 0, 0
        )
        proc_val = subprocess.run(
            [sys.executable, str(TOOLS_WEBSERIAL / "validate_webserial.py"),
             str(TOOLS_WEBSERIAL / "webserial.html"), str(extracted_js)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=True,
        )
        self.assertIn("PASS", proc_val.stdout)
        ram_error = fsu_proto.decode_wire(fsu_proto.encode_hri("Z", b"\x05"))
        self.assertEqual(ram_error.kind, fsu_proto.Kind.BRIDGE_ERROR)
        self.assertEqual(ram_error.status, fsu_proto.BridgeStatus.RAM_CORRUPT)
        self.assertIn("BRIDGE_RAM_CORRUPT", fsu_proto.BRIDGE_STATUS_NAMES[ram_error.status])

        sd_root = self.tmp / "sd"
        (sd_root / "FTX-1" / "APP" / "DATA").mkdir(parents=True, exist_ok=True)
        (sd_root / "FTX-1" / "APP" / "UI").mkdir(parents=True, exist_ok=True)
        (sd_root / "FTX-1" / "APP" / "DATA" / "REC.LOG").write_bytes(b"LOG-LINE-1\n" * 40)

        so_path = self._compile_fsu_host_so()
        lib = ctypes.CDLL(str(so_path))
        lib.host_harness_service_bytes.restype = ctypes.c_uint32
        lib.fsu_service_handle.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint16,
            ctypes.c_void_p, ctypes.c_uint16, ctypes.POINTER(ctypes.c_uint16), ctypes.c_uint32,
        ]
        lib.fsu_service_handle.restype = ctypes.c_int
        svc_buf = (ctypes.c_uint8 * lib.host_harness_service_bytes())()
        lib.host_harness_reset(str(sd_root).encode("utf-8"), 0)
        lib.host_harness_init_service(svc_buf)

        now_ms = [1000]
        transport = _FakeBridgePort(lib, svc_buf, now_ms)
        client = RadioClient(transport=transport)
        client.connect()
        self.assertFalse(client.confirmation_required,
                         "HELLO must advertise that screen confirmation is not required")
        self.assertEqual(client.list_directory("FTX-1/APP"), ["DATA/", "DEMO3.ftx1app"])
        self.assertEqual(struct.unpack_from("<H", client.hello_frame.payload, 10)[0], 0,
                         "HELLO must advertise that screen confirmation is not required")
        downloaded = client.download_file("FTX-1/APP/DATA/REC.LOG")
        self.assertEqual(downloaded, b"LOG-LINE-1\n" * 40)

        # Write DATA directly without screen confirmation; existing names remain non-overwritable.
        src_data = self.tmp / "upload.bin"
        src_data.write_bytes(b"DATA-PAYLOAD-0123456789" * 20)
        client.upload_file(src_data, "FTX-1/APP/DATA/NEW.BIN")
        self.assertEqual((sd_root / "FTX-1/APP/DATA/NEW.BIN").read_bytes(), src_data.read_bytes())
        with self.assertRaisesRegex(fsu_proto.FrameError, "BUSY"):
            client.request(
                fsu_proto.Kind.WRITE_BEGIN,
                bytes((len(b"FTX-1/APP/DATA/NEW.BIN"),)) + b"FTX-1/APP/DATA/NEW.BIN" +
                struct.pack("<I", 4) + hashlib.sha256(b"1234").digest() + b"\x00",
                retries=1,
            )

        # Install FXV3 .ftx1app without explicit .sig and without screen confirmation.
        fxv3_src = WORK / "out" / "SD" / "FTX-1" / "APP" / "DEMO3.ftx1app"
        fxv3_pkg = self.tmp / "SAMPLE.ftx1app"
        shutil.copy2(fxv3_src, fxv3_pkg)
        res = client.upload_file(fxv3_pkg, "FTX-1/APP/SAMPLE.ftx1app")
        self.assertEqual(res.status, 0)
        self.assertEqual((sd_root / "FTX-1/APP/SAMPLE.ftx1app").read_bytes(), fxv3_pkg.read_bytes())

        # Delete an ordinary App package and reject platform-owned paths.
        self.assertEqual(client.delete_file("FTX-1/APP/SAMPLE.ftx1app").status, 0)
        self.assertFalse((sd_root / "FTX-1/APP/SAMPLE.ftx1app").exists())
        for protected in (b"FTX-1/APP/UI/FSX.ftx1sys", b"FTX-1/APP/BUILD.ID",
                          b"FTX-1/APP/UI/FONT.FXF", b"FTX-1/APP/SWAP.BIN"):
            with self.assertRaisesRegex(
                    fsu_proto.FrameError, "BAD_PATH",
                    msg=f"{protected!r}: protected path must be rejected; "
                        "UI subtree must remain outside the path allowlist"):
                client.request(
                    fsu_proto.Kind.DELETE,
                    bytes((len(protected),)) + protected,
                    retries=1,
                )
            with self.assertRaisesRegex(fsu_proto.FrameError, "BAD_PATH"):
                client.request(
                    fsu_proto.Kind.WRITE_BEGIN,
                    bytes((len(protected),)) + protected + struct.pack("<I", 4) +
                    hashlib.sha256(b"test").digest() + b"\x00",
                    retries=1,
                )
        bad_ui = b"FTX-1/APP/UI/EVIL.ftx1app"
        with self.assertRaisesRegex(fsu_proto.FrameError, "BAD_PATH"):
            client.request(
                fsu_proto.Kind.WRITE_BEGIN,
                bytes((len(bad_ui),)) + bad_ui + struct.pack("<I", 4) + hashlib.sha256(b"test").digest() + b"\x01",
                retries=1,
            )

        # The platform remains busy while an App is active, including INSTALL and DELETE.
        lib.host_harness_set_busy(1)
        with self.assertRaisesRegex(fsu_proto.FrameError, "BUSY"):
            client.request(fsu_proto.Kind.LIST, b"\x09FTX-1/APP", retries=1)
        app_path = b"FTX-1/APP/RUNNING.ftx1app"
        with self.assertRaisesRegex(fsu_proto.FrameError, "BUSY"):
            client.request(fsu_proto.Kind.DELETE,
                           bytes((len(app_path),)) + app_path, retries=1)
        with self.assertRaisesRegex(fsu_proto.FrameError, "BUSY"):
            client.request(fsu_proto.Kind.INSTALL, b"\x00" * (4 + 64), retries=1)
        client.session_id = 0
        with self.assertRaisesRegex(fsu_proto.FrameError, "BUSY"):
            client.request(fsu_proto.Kind.OPEN, b"BUSY", retries=1)

        # A 60-second idle timeout returns BAD_SESSION; HELLO + OPEN restores service.
        lib.host_harness_set_busy(0)
        now_ms[0] += 60001
        with self.assertRaisesRegex(fsu_proto.FrameError, "BAD_SESSION"):
            client.request(fsu_proto.Kind.LIST, b"\x09FTX-1/APP", retries=1)
        client.session_id = 0
        reopened = client.connect()
        self.assertNotEqual(reopened.session_id, 0)
        self.assertEqual(client.list_directory("FTX-1/APP"), ["DATA/", "DEMO3.ftx1app"])
        client.close()

    def _compile_main_sim_so(self) -> ctypes.CDLL:
        # 1) Compile real fxp_main.c on host with mapped MMIO/SRAM structs
        raw_main = (FXP_DIR / "firmware" / "fxp_main.c").read_text(encoding="utf-8")
        # Redirect fixed RX651 pointer/MMIO expressions cleanly onto simulated SRAM buffers
        patched_c = raw_main
        replacements = {
            "(void *)0x3f870u": "(&g_sim_tx)",
            "(void *)FXP_BRIDGE_STATE_ADDR": "(&g_sim_br)",
            "(volatile u8 *)FXP_BRIDGE_RAM_START": "sim_ptr8(FXP_BRIDGE_RAM_START)",
            "(volatile u8 *)FXP_BRIDGE_STATE_END": "sim_ptr8(FXP_BRIDGE_STATE_END)",
            "(volatile u8 *)DISP_TX_BUF": "sim_ptr8(DISP_TX_BUF)",
            "B8(": "SIM_B8(",
            "B16(": "SIM_B16(",
            "B32(": "SIM_B32(",
        }
        patched_c = re.sub(r"^#define\s+(?:B8|B16|B32|C2FN|C4FN|C4TAIL)\b.*$", "", raw_main, flags=re.M)
        for old, new in replacements.items():
            patched_c = patched_c.replace(old, new)
        patched_c = re.sub(r"\n_Static_assert\s*\([^\;]+;\n", "\n", patched_c)

        sim_c = self.tmp / "sim_fxp_main.c"
        sim_so = self.tmp / "libsim_fxp_main.so"
        sim_c.write_text('''
#include <stdint.h>
#include <string.h>
#define C4FN
#define C2FN
#define C4TAIL

typedef uint8_t u8_t;
static uint8_t g_mmio_disp_tx_busy = 0;
static uint8_t g_mmio_hri_usb_busy = 0;
static uint16_t g_mmio_disp_tx_len = 0;
static uint8_t g_mmio_disp_tx_buf[512];
static uint32_t g_mmio_dummy32 = 0;
static uint8_t g_mmio_dummy_arr[64];
static uint8_t g_sim_ram[4096];

static volatile uint8_t *sim_ptr8(uintptr_t a) {
    if (a >= 0x85F000u && a < 0x860000u) return &g_sim_ram[a - 0x85F000u];
    if (a == 0x0003C8EFu) return &g_mmio_disp_tx_busy;
    if (a == 0x00031E9Fu) return &g_mmio_hri_usb_busy;
    if (a >= 0x0001B15Fu && a < 0x0001B15Fu + sizeof(g_mmio_disp_tx_buf))
        return &g_mmio_disp_tx_buf[a - 0x0001B15Fu];
    return &g_mmio_dummy_arr[a & 63u];
}
static volatile uint16_t *sim_ptr16(uintptr_t a) {
    if (a == 0x0003DF2Eu) return &g_mmio_disp_tx_len;
    return (volatile uint16_t *)&g_mmio_dummy32;
}
static volatile uint32_t *sim_ptr32(uintptr_t a) {
    (void)a;
    return &g_mmio_dummy32;
}
#define SIM_B8(a)  (*sim_ptr8((uintptr_t)(a)))
#define SIM_B16(a) (*sim_ptr16((uintptr_t)(a)))
#define SIM_B32(a) (*sim_ptr32((uintptr_t)(a)))

struct sim_tx_predecl { uint8_t raw[256]; };
static struct sim_tx_predecl g_sim_tx_buf;
#define g_sim_tx (*(struct fxp_main_session *)&g_sim_tx_buf)
#define g_sim_br (*(struct fxp_bridge_state *)(g_sim_ram + 16u))

static uint8_t g_usb_pkts[8][300];
static uint16_t g_usb_lens[8];
static uint32_t g_usb_cnt = 0;
static uint8_t g_disp_pkts[8][300];
static uint16_t g_disp_lens[8];
static uint32_t g_disp_cnt = 0;

void stock_disp_send(uint16_t len) {
    uint16_t expected = g_mmio_disp_tx_buf[0] == 0xE9u ? 270u :
                        g_mmio_disp_tx_buf[0] == 0x45u ? 263u : 0u;
    if (len != expected || len != g_mmio_disp_tx_len || len == 0u)
        return;
    uint8_t sum = 0u;
    for (uint16_t i = 0u; i + 1u < len; ++i)
        sum = (uint8_t)(sum + g_mmio_disp_tx_buf[i]);
    g_mmio_disp_tx_buf[len - 1u] = sum;
    if (g_disp_cnt < 8u && len <= 300u) {
        memcpy(g_disp_pkts[g_disp_cnt], g_mmio_disp_tx_buf, len);
        g_disp_lens[g_disp_cnt] = len;
        g_disp_cnt++;
    }
}
uint8_t stock_hri_usb_send(const uint8_t *buf, uint16_t len) {
    if (g_mmio_hri_usb_busy) return 0u;
    if (g_usb_cnt < 8u && len <= 300u) {
        memcpy(g_usb_pkts[g_usb_cnt], buf, len);
        g_usb_lens[g_usb_cnt] = len;
        g_usb_cnt++;
    }
    return 1u;
}
void stock_timer_tick(void) {}
void stock_beep(uint32_t v) { (void)v; }
void stock_playback_jobs(void) {}
void stock_playback_other_jobs(void) {}
void stock_e8(const uint8_t *p) { (void)p; }
void stock_swr_prepare(void) {}
uint8_t stock_tx_allowed(uint32_t v) { (void)v; return 1u; }
uint8_t stock_select_vfo(unsigned v) { (void)v; return 0u; }
uint8_t stock_vfo_mode(unsigned v) { (void)v; return 0u; }
uint8_t sq9pd_swr_can_open(void) { return 0u; }
void sq9pd_swr_open_tail(void) {}
void sq9pd_swr_start(void) {}
void sq9pd_swr_stop(void) {}
void sq9pd_swr_exit(void) {}
unsigned fxp_main_rf_state(void) { return 0u; }
void stock_cat_dispatch(const uint8_t *f, uint8_t t, uint16_t l) { (void)f; (void)t; (void)l; }
uint8_t stock_disp_enqueue(const uint8_t *b, uint16_t l) { (void)b; (void)l; return 1u; }
uint8_t stock_e9_checksum(uint8_t *frame, uint16_t len) {
    if (len == 0u) return 0u;
    uint8_t sum = 0u;
    for (uint16_t i = 0u; i + 1u < len; ++i) sum = (uint8_t)(sum + frame[i]);
    return sum == frame[len - 1u] ? 1u : 0u;
}
uint8_t stock_sci1_tend_ready(void) { return 1u; }
''' + patched_c + '''

void sim_reset(void) {
    memset(&g_sim_tx_buf, 0, sizeof(g_sim_tx_buf));
    memset(g_sim_ram, 0, sizeof(g_sim_ram));
    g_mmio_disp_tx_busy = 0; g_mmio_hri_usb_busy = 0;
    g_usb_cnt = 0; g_disp_cnt = 0;
}
void sim_set_ticks(uint32_t t) { g_sim_tx.ticks = t; }
void sim_call_ctl(uint8_t a, uint8_t v) { fxp_bridge_ctl(a, v); }
uint32_t sim_usb_count(void) { return g_usb_cnt; }
uint16_t sim_usb_pop(uint32_t idx, uint8_t *out) {
    memcpy(out, g_usb_pkts[idx], g_usb_lens[idx]);
    return g_usb_lens[idx];
}
uint32_t sim_disp_count(void) { return g_disp_cnt; }
uint16_t sim_disp_pop(uint32_t idx, uint8_t *out) {
    memcpy(out, g_disp_pkts[idx], g_disp_lens[idx]);
    return g_disp_lens[idx];
}
uint8_t sim_gate_state(void) { return g_sim_br.gate; }
uint8_t sim_bridge_credit(void) { return g_sim_br.credit; }
uint32_t sim_bridge_pending(void) {
    return (g_sim_br.rx_wr != g_sim_br.rx_rd ? 1u : 0u) |
           (g_sim_br.tx_wr != g_sim_br.tx_rd ? 2u : 0u) |
           (g_sim_br.tx_inflight ? 4u : 0u);
}
void sim_ram_xor(uint32_t i, uint8_t mask) { g_sim_ram[i] ^= mask; }
uint8_t sim_ui_state(void) { return g_sim_tx.ui_state; }
''', encoding="utf-8")

        subprocess.run(
            _host_cc() + ["-shared", "-fPIC", "-O2", "-I", str(FXP_DIR / "firmware"),
                          str(sim_c), "-o", str(sim_so)],
            check=True,
        )
        return ctypes.CDLL(str(sim_so))

    def test_02_main_bridge_c_behavior_and_rx_elf_hooks(self) -> None:
        """Test real fxp_main.c bridge gates/timeouts/BUSY/passthrough & RX ELF build/hooks."""
        raw_main = (FXP_DIR / "firmware" / "fxp_main.c").read_text(encoding="utf-8")
        mlib = self._compile_main_sim_so()
        mlib.sim_reset()
        out_buf = (ctypes.c_uint8 * 320)()

        # Bridge gate closed by default: HRI 'Z' must return ERR_CLOSED (1), never enqueue E9!
        sample = b"FSU1-TEST-PAYLOAD"
        hri_wire = fsu_proto.encode_hri("Z", sample)
        hri_command, opaque = fsu_proto.decode_hri(hri_wire)
        self.assertEqual((hri_command, opaque), ("Z", sample))
        mlib.fxp_bridge_hri_z((ctypes.c_uint8 * len(opaque)).from_buffer_copy(opaque), len(opaque))
        mlib.fxp_bridge_service()
        self.assertEqual(mlib.sim_disp_count(), 0, "Gate closed must block E9 TX to DISPLAY")
        self.assertEqual(mlib.sim_usb_count(), 1, "Gate closed must reply ERR_CLOSED on HRI Z")
        n = mlib.sim_usb_pop(0, out_buf)
        err_frame = fsu_proto.decode_wire(bytes(out_buf[:n]))
        self.assertEqual(err_frame.kind, fsu_proto.Kind.BRIDGE_ERROR)
        self.assertEqual(err_frame.status, fsu_proto.BridgeStatus.CLOSED,
                         "closed bridge must return CLOSED before queue-credit checks")

        # BRIDGE_CTL_ON opens two slots; two PC requests forward and the third gets BUSY.
        mlib.sim_reset()
        mlib.sim_set_ticks(1000)
        mlib.sim_call_ctl(1, 2)  # FXP_BRIDGE_CTL_ON, credit=2
        self.assertEqual((mlib.sim_gate_state(), mlib.sim_bridge_credit()), (1, 2))
        mlib.fxp_bridge_hri_z((ctypes.c_uint8 * len(opaque)).from_buffer_copy(opaque), len(opaque))
        mlib.fxp_bridge_hri_z((ctypes.c_uint8 * len(opaque)).from_buffer_copy(opaque), len(opaque))
        mlib.fxp_bridge_hri_z((ctypes.c_uint8 * len(opaque)).from_buffer_copy(opaque), len(opaque))
        mlib.fxp_bridge_service()
        mlib.fxp_bridge_service()
        self.assertEqual(mlib.sim_disp_count(), 2)
        expected_e9 = _main_hri_z_to_e9(hri_wire)
        for i in range(2):
            dn = mlib.sim_disp_pop(i, out_buf)
            self.assertEqual(dn, 270)
            self.assertEqual(bytes(out_buf[:dn]), expected_e9)
        self.assertEqual(mlib.sim_usb_count(), 1)
        n = mlib.sim_usb_pop(0, out_buf)
        self.assertEqual(fsu_proto.decode_wire(bytes(out_buf[:n])).status,
                         fsu_proto.BridgeStatus.BUSY)
        self.assertEqual(mlib.sim_bridge_credit(), 0)
        mlib.sim_call_ctl(3, 1)  # DISPLAY returns one credit as soon as one RX slot is freed.
        self.assertEqual(mlib.sim_bridge_credit(), 1)
        mlib.fxp_bridge_hri_z((ctypes.c_uint8 * len(opaque)).from_buffer_copy(opaque), len(opaque))
        mlib.fxp_bridge_service()
        self.assertEqual(mlib.sim_disp_count(), 3, "returned credit must recover MAIN from BUSY")
        dn = mlib.sim_disp_pop(2, out_buf)
        self.assertEqual(bytes(out_buf[:dn]), expected_e9)
        self.assertEqual(mlib.sim_bridge_credit(), 0)

        # Oversize payload (>266 B) -> ERR_TOO_LARGE
        mlib.sim_reset()
        mlib.sim_call_ctl(1, 1)
        big = (ctypes.c_uint8 * 267)()
        mlib.fxp_bridge_hri_z(big, 267)
        mlib.fxp_bridge_service()
        n = mlib.sim_usb_pop(0, out_buf)
        self.assertEqual(fsu_proto.decode_wire(bytes(out_buf[:n])).status, fsu_proto.BridgeStatus.TOO_LARGE)

        # Three seconds between bridge heartbeats is allowed; timeout clears both credits at four seconds.
        mlib.sim_call_ctl(0, 0)
        mlib.sim_call_ctl(1, 2)
        self.assertEqual(mlib.sim_bridge_credit(), 2)
        mlib.sim_set_ticks(10000)
        mlib.sim_call_ctl(2, 0)  # HEARTBEAT
        mlib.sim_set_ticks(40000)
        mlib.fxp_bridge_service()
        self.assertEqual((mlib.sim_gate_state(), mlib.sim_bridge_credit()), (1, 2))
        mlib.sim_set_ticks(50001)
        mlib.fxp_bridge_service()
        self.assertEqual((mlib.sim_gate_state(), mlib.sim_bridge_credit()), (0, 0))

        # D2M 0xE9 -> HRI 'Z' framing
        mlib.sim_reset()
        mlib.sim_call_ctl(1, 1)
        fsu_bytes = fsu_proto.encode_inner(fsu_proto.Frame(fsu_proto.Kind.HELLO, seq=7))
        e9_in = _make_e9_wire(fsu_bytes)
        mlib.fxp_bridge_disp_e9((ctypes.c_uint8 * len(e9_in)).from_buffer_copy(e9_in))
        mlib.fxp_bridge_service()
        self.assertEqual(mlib.sim_usb_count(), 1)
        n = mlib.sim_usb_pop(0, out_buf)
        self.assertEqual(fsu_proto.decode_wire(bytes(out_buf[:n])).kind, fsu_proto.Kind.HELLO)

        # Canary corruption must latch the bridge closed and report error 5.
        mlib.sim_reset()
        mlib.sim_call_ctl(1, 1)
        self.assertEqual(mlib.sim_gate_state(), 1)
        mlib.sim_ram_xor(0, 1)
        mlib.fxp_bridge_service()
        self.assertEqual(mlib.sim_gate_state(), 0)
        self.assertEqual(mlib.sim_usb_count(), 1)
        n = mlib.sim_usb_pop(0, out_buf)
        self.assertEqual(fsu_proto.decode_wire(bytes(out_buf[:n])).status,
                         fsu_proto.BridgeStatus.RAM_CORRUPT)
        mlib.sim_call_ctl(1, 1)
        self.assertEqual(mlib.sim_gate_state(), 0, "RAM fault must remain latched until reset")
        self.assertEqual(mlib.fxp_main_ram_telem_byte(0), 127)
        self.assertEqual(mlib.sim_ui_state() & 1, 1)

        # 2) Structural check of MAIN hooks & non-'Z' passthrough instruction sequence
        hooks_asm = (FXP_DIR / "firmware" / "fxp_main_hooks.S").read_text(encoding="utf-8")
        self.assertIn("cmp #0x5a,r14", hooks_asm)
        self.assertIn("bne.b 1f", hooks_asm)
        self.assertIn("bra.a stock_hri_nz", hooks_asm)
        self.assertIn("bra.a stock_hri_copy", hooks_asm)
        for hook in ("fxp_d2m_rxlen_e9_hook", "fxp_d2m_opset_e9_hook",
                     "fxp_d2m_disp_e9_hook", "fxp_d2m_e9_special_hook"):
            self.assertIn(hook + ":", hooks_asm)
        self.assertIn("cmp #0xe9,r14", hooks_asm)
        self.assertIn("mov.l 12[r0],r1", hooks_asm)
        self.assertIn("movu.w 6[r0],r2", hooks_asm)
        self.assertIn("bra.a stock_d2m_e9_cleanup", hooks_asm)
        self.assertIn("bra.a stock_d2m_e9_non_e9", hooks_asm)
        self.assertIn('.section .c4_tail,"ax"', hooks_asm)
        main_linker = (FXP_DIR / "firmware" / "fxp_main.ld").read_text(encoding="utf-8")
        self.assertIn("*(.c4_tail*)", main_linker)
        fxp_builder = (FXP_DIR / "build_fxp_main.py").read_text(encoding="utf-8")
        self.assertIn('(0xFFED5528, "619e", "61ae")', fxp_builder)
        self.assertIn('(0xFFED57F2, "7551f0215e", False, "fxp_d2m_rxlen_e9_hook")', fxp_builder)
        self.assertIn('(0xFFED5FDF, "7551f02159", False, "fxp_d2m_opset_e9_hook")', fxp_builder)
        self.assertIn('(0xFFED6089, "755ef02164", False, "fxp_d2m_disp_e9_hook")', fxp_builder)
        self.assertIn('(0xFFF0E4D5, "755ee92120044e96fa", False, "fxp_d2m_e9_special_hook")', fxp_builder)
        self.assertIn('(0xFFED7904, "05d2c600", True, "fxp_main_20_periodic_hook")', fxp_builder)
        self.assertIn('(0xFFED60CB, "399b082e22", False, "fxp_main_command_v316i_hook")', fxp_builder)
        self.assertNotIn("fxp_bridge_diag", raw_main)
        self.assertIn("FXP_HB_TIMEOUT_TICKS", raw_main)
        self.assertIn("= 1500u * FXP_TICKS_PER_MS", raw_main)
        self.assertIn("FXP_BRIDGE_HB_TIMEOUT_TICKS", raw_main)
        self.assertIn("= 4000u * FXP_TICKS_PER_MS", raw_main)
        self.assertIn("fxp_main_desktop_idle_dispatch", raw_main)
        self.assertIn("*(.c2_tail*)", main_linker)
        self.assertNotIn('(0xFFF0E4DA, "044e96fa", False, "fxp_d2m_e9_special_hook")', fxp_builder)
        self.assertIn("stock_e9_checksum((u8 *)frame, FXP_BRIDGE_LINK_BYTES) != 1u", raw_main)
        rx_tc = os.environ.get("FXP_RX_TOOLCHAIN", "")
        if rx_tc and (Path(rx_tc) / "rx-elf-gcc").exists():
            fxp_py = _fxp_python()
            if fxp_py is None:
                print(
                    "SKIP optional FXP build check: set FSX_FXP_PYTHON or FXP_PYTHON, "
                    "install Python on PATH, or place it under tools/fxp-venv."
                )
            else:
                fxp_tmp = self.tmp / "fxp-build"
                subprocess.run(
                    [str(fxp_py), "-c",
                     f"import sys; from pathlib import Path; sys.path.insert(0, {str(FXP_DIR)!r}); "
                     f"import build_fxp_main; build_fxp_main.compile_fxp_main(Path({rx_tc!r}), Path({str(fxp_tmp)!r}))"],
                    check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                )
                objdump = subprocess.run(
                    [str(Path(rx_tc) / "rx-elf-objdump"), "-d", str(fxp_tmp / "fxp_main.elf")],
                    check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                ).stdout
                self.assertIn("fxp_bridge_hri_hook", objdump)
                self.assertIn("fxp_sci1_rx_e9_hook", objdump)
                self.assertIn("fxp_d2m_disp_e9_hook", objdump)
        else:
            print(
                "SKIP optional FXP build check: set FXP_RX_TOOLCHAIN to a GNU-RX bin directory."
            )

        # End-to-end: real fxp_main.c framing and modeled stock MAIN sender into the stock DISPLAY UART task.
        mlib.sim_reset()
        mlib.sim_call_ctl(1, 1)
        max_payload = bytes(i & 0xFF for i in range(266))
        max_hri = fsu_proto.encode_hri("Z", max_payload)
        max_command, max_opaque = fsu_proto.decode_hri(max_hri)
        self.assertEqual((max_command, len(max_opaque)), ("Z", 266))
        mlib.fxp_bridge_hri_z(
            (ctypes.c_uint8 * len(max_opaque)).from_buffer_copy(max_opaque), len(max_opaque))
        mlib.fxp_bridge_service()
        dn = mlib.sim_disp_pop(0, out_buf)
        main_wire = bytes(out_buf[:dn])
        self.assertEqual(dn, 270)
        self.assertEqual(main_wire, _main_hri_z_to_e9(max_hri))
        self.assertEqual(main_wire[1:3], b"\x0A\x01")

        display, _display_tx = self._boot_machine_with_e9_capture()
        rx_state = self._feed_stock_uart_rx(display, main_wire)
        self.assertEqual(rx_state["packets"], [(270, main_wire)])
        display_tops = display.syms["g_fsx_tx_host_ops"]
        display_bridge = display.read_u32(display_tops + 104)
        self.assertEqual((display.read_u32(display_bridge), display.read_u32(display_bridge + 4)),
                         (1, 0))
        slot = display_bridge + 16
        self.assertEqual(struct.unpack_from("<H", display.mu.mem_read(slot, 2))[0], 266)
        self.assertEqual(bytes(display.mu.mem_read(slot + 2, 266)), max_payload)

        # Window 2 forwards two requests; freeing each DISPLAY RX slot returns credit before FSU work.
        mlib.sim_reset()
        mlib.sim_call_ctl(1, 2)
        display, e9_tx_pkts = self._boot_machine_with_e9_capture()
        display_tops = display.syms["g_fsx_tx_host_ops"]
        display_bridge = display.read_u32(display_tops + 104)
        credit_event = _make_e8_pkt(0x16, b3=3, w4_7=2)
        service_credits: list[int] = []
        service_addr = display.mod_syms["fsu_service_handle"] & ~1

        def main_send_hello(seq: int, display_index: int) -> bytes:
            inner = fsu_proto.encode_inner(fsu_proto.Frame(fsu_proto.Kind.HELLO, seq=seq))
            payload = (ctypes.c_uint8 * len(inner)).from_buffer_copy(inner)
            mlib.fxp_bridge_hri_z(payload, len(inner))
            mlib.fxp_bridge_service()
            sent = mlib.sim_disp_pop(display_index, out_buf)
            packet = bytes(out_buf[:sent])
            self.assertEqual(sent, 270)
            self.assertEqual(packet, _main_hri_z_to_e9(fsu_proto.encode_hri("Z", inner)))
            return packet

        def process_requests(expected_seqs: tuple[int, ...], expected_credits: list[int]) -> None:
            before = len(e9_tx_pkts)
            event_start = len(display.sender_events)
            service_start = len(service_credits)
            diag_addr = display.syms["g_bridge_diag"]
            tx_ok_before = struct.unpack_from("<I", display.mu.mem_read(diag_addr + 68, 4))[0]
            hook = display.mu.hook_add(
                UC_HOOK_CODE,
                lambda _uc, _address, _size, _user_data: service_credits.append(
                    len(_bridge_credit_events(display.sender_events))),
                begin=service_addr, end=service_addr,
            )
            try:
                display.call_thumb(display.mod_syms["fsu_host_poll"] | 1, 0, 1,
                                   count=50_000_000)
            finally:
                display.mu.hook_del(hook)
            tx_ok_after = struct.unpack_from("<I", display.mu.mem_read(diag_addr + 68, 4))[0]
            count = len(expected_seqs)
            self.assertEqual(tx_ok_after, tx_ok_before + count)
            self.assertEqual(len(e9_tx_pkts), before + count)
            for response, expected_seq in zip(e9_tx_pkts[before:], expected_seqs):
                response_len = struct.unpack_from("<H", response, 1)[0]
                decoded = fsu_proto.decode_inner(response[3:3 + response_len])
                self.assertEqual((decoded.kind, decoded.status, decoded.seq),
                                 (fsu_proto.Kind.ACK, fsu_proto.FsuStatus.OK, expected_seq))
            returned = _bridge_credit_events(display.sender_events[event_start:])
            self.assertEqual(len(returned), count,
                             "one dequeued FSU request must return exactly one credit")
            self.assertEqual(service_credits[service_start:], expected_credits,
                             "credit must be emitted before fsu_service_handle starts")
            self.assertTrue(all(event == (credit_event, 9) for event in returned))
            self.assertFalse(any(length == 5 and data == bytes((0x06, 0, 0, 0, 0))
                                 for data, length in display.sender_events[event_start:]),
                             "A′ must not emit the optional 0x06 ACK")
            for data, _length in returned:
                mlib.sim_call_ctl(data[3], data[4])

        packet1 = main_send_hello(0x51, 0)
        state1 = self._feed_stock_uart_rx(display, packet1)
        self._assert_rx_prefix_phase_pure(state1)
        self.assertEqual(state1["packets"], [(270, packet1)])
        packet2 = main_send_hello(0x52, 1)
        state2 = self._feed_stock_uart_rx(display, packet2, prime_host=False, map_sio=False)
        self._assert_rx_prefix_phase_pure(state2)
        self.assertEqual(state2["packets"], [(270, packet2)])
        self.assertEqual((mlib.sim_bridge_credit(), display.read_u32(display_bridge),
                          display.read_u32(display_bridge + 4)), (0, 2, 0))
        self.assertEqual(len(_bridge_credit_events(display.sender_events)), 0,
                         "receiving two frames must not return credit before either slot is dequeued")

        busy_inner = fsu_proto.encode_inner(fsu_proto.Frame(fsu_proto.Kind.HELLO, seq=0x53))
        busy_payload = (ctypes.c_uint8 * len(busy_inner)).from_buffer_copy(busy_inner)
        mlib.fxp_bridge_hri_z(busy_payload, len(busy_inner))
        mlib.fxp_bridge_service()
        self.assertEqual(mlib.sim_disp_count(), 2)
        self.assertEqual(mlib.sim_usb_count(), 1)
        busy_len = mlib.sim_usb_pop(0, out_buf)
        self.assertEqual(fsu_proto.decode_wire(bytes(out_buf[:busy_len])).status,
                         fsu_proto.BridgeStatus.BUSY)

        process_requests((0x51, 0x52), [1, 2])
        self.assertEqual(mlib.sim_bridge_credit(), 2)
        packet3 = main_send_hello(0x54, 2)
        state3 = self._feed_stock_uart_rx(display, packet3, prime_host=False, map_sio=False)
        self._assert_rx_prefix_phase_pure(state3)
        self.assertEqual(state3["packets"], [(270, packet3)])
        self.assertEqual((display.read_u32(display_bridge), display.read_u32(display_bridge + 4)),
                         (3, 2), "the returned credits must refill the freed ring entries")
        self.assertEqual(mlib.sim_bridge_credit(), 1)
        process_requests((0x54,), [3])
        self.assertEqual(mlib.sim_bridge_credit(), 2)
        self.assertEqual((display.read_u32(display_bridge), display.read_u32(display_bridge + 4)),
                         (3, 3))
        self.assertEqual(len(_bridge_credit_events(display.sender_events)), 3,
                         "reply submission must not return a second credit")

        # Restore the previous hook and replay its excess credits through MAIN's real logic.
        mlib.sim_reset()
        mlib.sim_call_ctl(1, 2)  # legacy mutation requires the former two-credit window
        legacy_display, legacy_e9_tx = self._boot_machine_with_e9_capture()
        hook_address = legacy_display.syms["fsx_uart_rx_e9_hook"] & ~1
        arm = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        instructions = list(arm.disasm(bytes(legacy_display.mu.mem_read(hook_address, 32)),
                                       hook_address))
        length_gate = next(ins for ins in instructions if ins.mnemonic in ("blo", "bcc"))
        legacy_display.mu.mem_write(length_gate.address, struct.pack("<I", 0xE1A00000))
        for index, seq in enumerate((0x61, 0x62, 0x63)):
            packet = main_send_hello(seq, index)
            state = self._feed_stock_uart_rx(
                legacy_display, packet, prime_host=(index == 0), map_sio=(index == 0))
            with self.assertRaises(AssertionError):
                self._assert_rx_prefix_phase_pure(state)
            returned = _bridge_credit_events(
                legacy_display.sender_events[state["event_start"]:])
            expected_credits = 270 if index == 2 else 269
            self.assertEqual(len(returned), expected_credits)
            for credit_packet, _credit_len in returned:
                mlib.sim_call_ctl(credit_packet[3], credit_packet[4])
            if index < 2:
                self.assertEqual(mlib.sim_bridge_credit(), 2)
            else:
                self.assertEqual(mlib.sim_bridge_credit(), 2)
                self.assertEqual(len(legacy_e9_tx), 1)
                response = legacy_e9_tx[-1]
                response_len = struct.unpack_from("<H", response, 1)[0]
                decoded = fsu_proto.decode_inner(response[3:3 + response_len])
                self.assertEqual((decoded.kind, decoded.status, decoded.seq),
                                 (fsu_proto.Kind.NAK, fsu_proto.FsuStatus.BUSY, seq))
        legacy_tops = legacy_display.syms["g_fsx_tx_host_ops"]
        legacy_bridge = legacy_display.read_u32(legacy_tops + 104)
        self.assertEqual((legacy_display.read_u32(legacy_bridge),
                          legacy_display.read_u32(legacy_bridge + 4)), (2, 0),
                         "repeated 269-credit refunds let MAIN overfill the two-slot DISPLAY queue")

        # Two accepted sends exhaust MAIN credits; OFF/ON restores the link state.
        main_send_hello(0x66, 3)
        main_send_hello(0x67, 4)
        self.assertEqual((mlib.sim_bridge_credit(), mlib.sim_bridge_pending()), (0, 0))
        reply_e9 = _make_e9_wire(fsu_proto.encode_inner(
            fsu_proto.Frame(fsu_proto.Kind.HELLO, seq=0x68)))
        mlib.fxp_bridge_disp_e9((ctypes.c_uint8 * len(reply_e9)).from_buffer_copy(reply_e9))
        mlib.fxp_bridge_service()
        self.assertEqual(mlib.sim_bridge_pending(), 6,
                         "before OFF, MAIN has one TX response queued and in flight")
        mlib.sim_call_ctl(0, 0)  # FXP_BRIDGE_CTL_OFF
        self.assertEqual((mlib.sim_gate_state(), mlib.sim_bridge_credit(), mlib.sim_bridge_pending()),
                         (0, 0, 0), "OFF must clear credit, queue indices, and tx_inflight")
        mlib.sim_call_ctl(1, 2)  # FXP_BRIDGE_CTL_ON, initial credit=2
        self.assertEqual((mlib.sim_gate_state(), mlib.sim_bridge_credit(), mlib.sim_bridge_pending()),
                         (1, 2, 0), "re-entry must reopen the gate with two credits and empty queues")

        # A repeated ON also resets RX and TX queues when both directions are pending.
        recover_inner = fsu_proto.encode_inner(fsu_proto.Frame(fsu_proto.Kind.HELLO, seq=0x69))
        recover_payload = (ctypes.c_uint8 * len(recover_inner)).from_buffer_copy(recover_inner)
        mlib.fxp_bridge_hri_z(recover_payload, len(recover_inner))
        reply_e9 = _make_e9_wire(fsu_proto.encode_inner(
            fsu_proto.Frame(fsu_proto.Kind.HELLO, seq=0x6A)))
        mlib.fxp_bridge_disp_e9((ctypes.c_uint8 * len(reply_e9)).from_buffer_copy(reply_e9))
        self.assertEqual(mlib.sim_bridge_pending(), 3,
                         "repeated ON setup must contain pending RX and TX queue entries")
        mlib.sim_call_ctl(1, 1)
        self.assertEqual((mlib.sim_gate_state(), mlib.sim_bridge_credit(), mlib.sim_bridge_pending()),
                         (1, 1, 0), "a repeated ON must clear both queues and restore one credit")

        # W28 end-to-end return path: real DISPLAY RX/FSU code, MAIN C bridge, and
        # the receive length/checksum gates modeled from the MAIN RX disassembly.
        mlib.sim_reset()
        mlib.sim_call_ctl(1, 1)
        return_display, return_e9_tx = self._boot_machine_with_e9_capture()
        hello_request = fsu_proto.Frame(fsu_proto.Kind.HELLO, seq=0x71)
        hello_inner = fsu_proto.encode_inner(hello_request)
        hello_hri = fsu_proto.encode_hri("Z", hello_inner)
        _command, opaque = fsu_proto.decode_hri(hello_hri)
        opaque_buf = (ctypes.c_uint8 * len(opaque)).from_buffer_copy(opaque)
        mlib.fxp_bridge_hri_z(opaque_buf, len(opaque))
        mlib.fxp_bridge_service()
        main_len = mlib.sim_disp_pop(0, out_buf)
        main_wire = bytes(out_buf[:main_len])
        self.assertEqual(main_len, 270)
        self.assertEqual(main_wire, _main_hri_z_to_e9(hello_hri))
        rx_state = self._feed_stock_uart_rx(return_display, main_wire)
        self._assert_rx_prefix_phase_pure(rx_state)
        self.assertEqual(rx_state["packets"], [(270, main_wire)])
        return_display.delay_count = 0
        return_display.max_delays = 500
        return_display.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
        return_display.call_thumb(
            return_display.mod_syms["fsu_host_poll"] | 1, 0, count=50_000_000)
        diag_addr = return_display.syms["g_bridge_diag"]
        diag = bytes(return_display.mu.mem_read(diag_addr, 88))
        self.assertEqual(struct.unpack_from("<I", diag, 60)[0], 1,
                         "one full E9 frame must increment rx_valid once")
        tx_attempts = struct.unpack_from("<I", diag, 64)[0]
        tx_results = sum(struct.unpack_from("<I", diag, offset)[0] for offset in (68, 72, 76))
        self.assertEqual(tx_attempts, tx_results,
                         "every E9 send attempt must record submit, busy, or failure")
        return_tops = return_display.syms["g_fsx_tx_host_ops"]
        return_bridge = return_display.read_u32(return_tops + 104)
        self.assertEqual(return_display.read_u32(return_bridge + 4), 1,
                         "FSU host dequeue must advance DISPLAY rx_rd")

        main_status = bytearray(316)
        main_status[0] = 0x20
        return_display.mu.mem_write(PKT_SCRATCH, bytes(main_status))
        return_display.call_thumb(
            return_display.syms["fsx_on_uart_packet"] | 1, PKT_SCRATCH, len(main_status),
            count=2_000_000)
        f8_cat_reply = bytearray(35)
        f8_cat_reply[0:3] = bytes((0x43, 0xF8, 0xCA))
        return_display.mu.mem_write(PKT_SCRATCH, bytes(f8_cat_reply))
        return_display.call_thumb(
            return_display.syms["fsx_on_uart_packet"] | 1, PKT_SCRATCH, len(f8_cat_reply),
            count=2_000_000)
        f8_link_reply = _make_e8_pkt(0x16, b3=2)
        return_display.mu.mem_write(PKT_SCRATCH, f8_link_reply)
        return_display.call_thumb(
            return_display.syms["fsx_on_uart_packet"] | 1, PKT_SCRATCH, len(f8_link_reply),
            count=2_000_000)
        diag = bytes(return_display.mu.mem_read(diag_addr, 88))
        self.assertEqual(struct.unpack_from("<I", diag, 80)[0], 1,
                         "MAIN heartbeat status frames must be counted")
        self.assertEqual(struct.unpack_from("<I", diag, 84)[0], 2,
                         "both MAIN F8 response shapes must be counted")
        self.assertEqual(len(return_e9_tx), 1)
        display_reply = return_e9_tx[-1]
        self.assertEqual(len(display_reply), 269)

        # Execute the actual DISPLAY raw checksum path and capture the stock TX queue object.
        msg_raw = bytearray(288)
        msg_raw[0] = 0xAA
        struct.pack_into("<H", msg_raw, 6, 270)
        msg_raw[8:8 + 269] = display_reply
        ctx_raw = bytearray(64)
        struct.pack_into("<I", ctx_raw, 0x30, CTX_SCRATCH)
        return_display.mu.mem_write(PKT_SCRATCH, bytes(msg_raw))
        return_display.mu.mem_write(CTX_SCRATCH, bytes(ctx_raw))
        return_display.mu.mem_write(
            0x60FF0000 - 32,
            struct.pack("<8I", 0, 0, 0, 0, 0, 0, 0, SENTINEL_RET))
        stock_tx_queue: list[bytes] = []
        raw_path_taken = {"hit": False}

        def on_stock_tx_queue(uc, _address, _size, _user_data) -> None:
            message = uc.reg_read(UC_ARM_REG_R1)
            stock_tx_queue.append(bytes(uc.mem_read(message, 280)))
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, SENTINEL_RET)

        def on_raw_path(_uc, _address, _size, _user_data) -> None:
            raw_path_taken["hit"] = True

        hq = return_display.mu.hook_add(
            UC_HOOK_CODE, on_stock_tx_queue,
            begin=STOCK_UART_TX_QUEUE, end=STOCK_UART_TX_QUEUE)
        hr = return_display.mu.hook_add(
            UC_HOOK_CODE, on_raw_path, begin=0x60414720, end=0x60414720)
        try:
            return_display.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
            return_display.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000 - 32)
            return_display.mu.reg_write(UC_ARM_REG_R0, 0xE9)
            return_display.mu.reg_write(UC_ARM_REG_R4, PKT_SCRATCH)
            return_display.mu.reg_write(UC_ARM_REG_R5, CTX_SCRATCH)
            return_display.mu.reg_write(UC_ARM_REG_R6, 0)
            return_display.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
            return_display.mu.emu_start(0x60414694, SENTINEL_RET, count=200_000)
        finally:
            return_display.mu.hook_del(hr)
            return_display.mu.hook_del(hq)
        self.assertTrue(raw_path_taken["hit"])
        self.assertEqual(len(stock_tx_queue), 1)
        stock_message = stock_tx_queue[0]
        self.assertEqual(struct.unpack_from("<H", stock_message, 6)[0], 270)
        main_reply_wire = stock_message[8:8 + 270]
        self.assertEqual(main_reply_wire[:269], display_reply)
        self.assertEqual(main_reply_wire[269], sum(main_reply_wire[:269]) & 0xFF)
        accepted = _main_d2m_e9_gate(main_reply_wire)
        self.assertEqual(accepted, main_reply_wire)
        # HELLO carries the platform version, so evidence from another release must not be compared.
        platform_version = struct.unpack_from("<I", main_reply_wire, 3 + 24)[0]
        wire_path = _task_tmp() / f"display-e9-reply-wire-{platform_version:08x}.bin"
        if wire_path.exists():
            self.assertEqual(wire_path.read_bytes(), main_reply_wire)
        else:
            wire_path.write_bytes(main_reply_wire)

        mlib.fxp_bridge_disp_e9(
            (ctypes.c_uint8 * len(accepted)).from_buffer_copy(accepted))
        mlib.fxp_bridge_service()
        self.assertEqual(mlib.sim_usb_count(), 1)
        usb_len = mlib.sim_usb_pop(0, out_buf)
        hri_command, hri_payload = fsu_proto.decode_hri(bytes(out_buf[:usb_len]))
        self.assertEqual(hri_command, "Z")
        response = fsu_proto.decode_inner(hri_payload)
        self.assertEqual((response.kind, response.status, response.seq),
                         (fsu_proto.Kind.ACK, fsu_proto.FsuStatus.OK, hello_request.seq))
        self.assertEqual(usb_len, 49)
        diag_addr = return_display.syms["g_bridge_diag"]
        diag = bytes(return_display.mu.mem_read(diag_addr, 88))
        self.assertEqual(struct.unpack_from("<I", diag, 60)[0], 1,
                         "one complete E9 request must count as rx_valid")
        tx_attempts, tx_ok, tx_fail, tx_busy = (
            struct.unpack_from("<I", diag, offset)[0] for offset in (64, 68, 72, 76))
        self.assertEqual((tx_attempts, tx_ok, tx_fail, tx_busy), (1, 1, 0, 0),
                         "the modeled E9 reply must reach stock submit without busy/failure")
        return_tops = return_display.syms["g_fsx_tx_host_ops"]
        return_bridge = return_display.read_u32(return_tops + 104)
        self.assertEqual(return_display.read_u32(return_bridge + 4), 1,
                         "FSU host dequeue is reflected in the RX read index")
        main_hb_before = struct.unpack_from("<I", diag, 80)[0]
        main_f8_before = struct.unpack_from("<I", diag, 84)[0]

        main_status = bytearray(316)
        main_status[0] = 0x20
        return_display.mu.mem_write(PKT_SCRATCH, bytes(main_status))
        return_display.call_thumb(
            return_display.syms["fsx_on_uart_packet"] | 1, PKT_SCRATCH, len(main_status),
            count=2_000_000)
        f8_cat_reply = bytearray(35)
        f8_cat_reply[0:3] = bytes((0x43, 0xF8, 0xCA))
        f8_cat_reply[34] = sum(f8_cat_reply[:34]) & 0xFF
        return_display.mu.mem_write(PKT_SCRATCH, bytes(f8_cat_reply))
        return_display.call_thumb(
            return_display.syms["fsx_on_uart_packet"] | 1, PKT_SCRATCH, len(f8_cat_reply),
            count=2_000_000)
        f8_link_reply = _make_e8_pkt(0x16, b3=2)
        return_display.mu.mem_write(PKT_SCRATCH, f8_link_reply)
        return_display.call_thumb(
            return_display.syms["fsx_on_uart_packet"] | 1, PKT_SCRATCH, len(f8_link_reply),
            count=2_000_000)
        diag = bytes(return_display.mu.mem_read(diag_addr, 88))
        self.assertEqual(struct.unpack_from("<I", diag, 80)[0] - main_hb_before, 1,
                         "one injected MAIN status heartbeat must be counted")
        self.assertEqual(struct.unpack_from("<I", diag, 84)[0] - main_f8_before, 2,
                         "injected MAIN E8/F8 and CAT F8 replies must be counted")

        # Without the MAIN E9 hook, the stock unknown-opcode path drops the reply;
        # no HRI Z bytes reach PC, reproducing the timeout condition for that mutation.
        mlib.sim_reset()
        mlib.sim_call_ctl(1, 1)
        self.assertIsNone(_main_d2m_e9_gate(bytes(main_reply_wire), e9_hook_enabled=False))
        mlib.fxp_bridge_service()
        self.assertEqual(mlib.sim_usb_count(), 0)

    def _boot_machine_with_e9_capture(self) -> tuple[R9Machine, list[bytes]]:
        m = R9Machine(skip_splash=True)
        m.time_us = 10_000_000
        e9_tx_pkts: list[bytes] = []

        def on_e9_send_raw(uc, _addr, _sz, _ud) -> None:
            buf_p = uc.reg_read(UC_ARM_REG_R0)
            if buf_p and uc.mem_read(buf_p, 1)[0] == 0xE9:
                e9_tx_pkts.append(bytes(uc.mem_read(buf_p, 269)))

        send_raw_addr = m.syms["tx_e9_send_raw"] & ~1
        m.mu.hook_add(UC_HOOK_CODE, on_e9_send_raw, begin=send_raw_addr, end=send_raw_addr)
        reached = {"ok": False}

        def on_delay(mach: R9Machine, cnt: int) -> None:
            if cnt >= 2 and mach.read_u32(mach.syms["fsx_active"]) == 1:
                reached["ok"] = True

        m.on_delay_cb = on_delay
        m.run_from_root_hook(max_ticks=8)
        m.on_delay_cb = None
        self.assertTrue(reached["ok"] or m.read_u32(m.syms["fsx_active"]) == 1)
        return m, e9_tx_pkts

    def _inject_e9_rx_via_rom_hook(self, m: R9Machine, e9_pkt: bytearray) -> None:
        """Feed 270 B 0xE9 frame through real patched 0x604C9D00 -> fsx_uart_readback -> fsx_on_uart_packet."""
        m.mu.mem_write(PKT_SCRATCH, bytes(e9_pkt))
        m.mu.mem_write(CTX_SCRATCH, b"\x00" * 64)
        seen_stock = {"hit": False}
        seen_ret = {"hit": False}

        def on_stock(uc, _a, _s, _ud) -> None:
            seen_stock["hit"] = True
            uc.reg_write(UC_ARM_REG_PC, SENTINEL_RET)

        def on_ret(uc, _a, _s, _ud) -> None:
            seen_ret["hit"] = True
            uc.reg_write(UC_ARM_REG_PC, SENTINEL_RET)

        h = m.mu.hook_add(UC_HOOK_CODE, on_stock, begin=STOCK_UART_RX_TARGET, end=STOCK_UART_RX_TARGET)
        hr = m.mu.hook_add(UC_HOOK_CODE, on_ret, begin=0x604C9D04, end=0x604C9D04)
        # A block translated before hook_add would run past 0x604C9D04 without calling on_ret.
        m.mu.ctl_flush_tb()
        try:
            m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
            m.mu.reg_write(UC_ARM_REG_R1, PKT_SCRATCH)
            m.mu.reg_write(UC_ARM_REG_R2, len(e9_pkt))
            m.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
            m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
            m.mu.emu_start(0x604C9D00, SENTINEL_RET, count=200_000)
        finally:
            m.mu.hook_del(hr)
            m.mu.hook_del(h)
        self.assertFalse(seen_stock["hit"], "0xE9 must be consumed by fsx_on_uart_packet before stock handler")
        self.assertTrue(seen_ret["hit"], "fsx_uart_readback must return cleanly to 0x604C9D04 when consuming 0xE9")

        # RX adds one registered hook; TX reuses the existing PROTO_CLAIM site.
        arm = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        rx_ins = list(arm.disasm(bytes(m.mu.mem_read(0x604C98F4, 4)), 0x604C98F4))
        tx_dispatch = list(arm.disasm(bytes(m.mu.mem_read(0x60414694, 4)), 0x60414694))
        tx_claim = list(arm.disasm(bytes(m.mu.mem_read(0x604146B4, 4)), 0x604146B4))
        self.assertEqual(rx_ins[0].mnemonic, "b")
        self.assertEqual(int(rx_ins[0].op_str.lstrip("#"), 16), m.syms["fsx_uart_rx_e9_hook"])
        self.assertEqual((tx_dispatch[0].mnemonic, tx_dispatch[0].op_str), ("cmp", "r0, #0xf0"))
        self.assertEqual(tx_claim[0].mnemonic, "b")
        self.assertEqual(int(tx_claim[0].op_str.lstrip("#"), 16), m.syms["fsx_proto_claim_hook"])

    def _feed_stock_uart_rx(
        self, m: R9Machine, wire: bytes, *, prime_host: bool = True, map_sio: bool = True,
    ) -> dict[str, object]:
        if map_sio:
            m.mu.mem_map(0xE8201000, 0x1000, UC_PROT_ALL)
        if prime_host:
            m.call_thumb(m.mod_syms["fsu_host_poll"] | 1, 0)
        event_start = len(m.sender_events)
        diag_addr = m.syms["g_bridge_diag"]
        tops = m.syms["g_fsx_tx_host_ops"]
        bridge_active_ptr = m.read_u32(tops + 108)
        prefix_baseline = {
            "diag": bytes(m.mu.mem_read(diag_addr, 60)),
            "bridge_active": m.mu.mem_read(bridge_active_ptr, 1)[0],
            "credit_events": len(_bridge_credit_events(m.sender_events)),
        }
        m.mu.mem_write(CTX_SCRATCH, b"\x00" * 0x80)
        # Stub only the hardware SIO read boundary; the stock receive task remains real.
        m.mu.mem_write(STOCK_UART_SIO_READ, bytes.fromhex("1eff2fe1"))
        state: dict[str, object] = {
            "offset": 0, "packets": [], "dispatches": 0, "event_start": event_start,
            "hook_lengths": [], "prefix_baseline": prefix_baseline, "prefix_snapshot": None,
        }
        fsu_addr = m.syms["fsx_on_uart_packet"] & ~1
        dispatch_addr = m.syms["fsx_uart_rx_e9_dispatch"] & ~1
        hook_addr = m.syms["fsx_uart_rx_e9_hook"] & ~1

        def on_dispatch(_uc, _address, _size, _user_data) -> None:
            state["dispatches"] += 1

        def on_hook_entry(uc, _address, _size, _user_data) -> None:
            if uc.reg_read(UC_ARM_REG_R2) != 0xE9:
                return
            length = uc.reg_read(UC_ARM_REG_R5)
            state["hook_lengths"].append(length)
            if length == 270:
                state["prefix_snapshot"] = {
                    "diag": bytes(uc.mem_read(diag_addr, 60)),
                    "bridge_active": uc.mem_read(bridge_active_ptr, 1)[0],
                    "credit_events": len(_bridge_credit_events(m.sender_events)),
                }

        def on_sio_read(uc, _address, _size, _user_data) -> None:
            offset = state["offset"]
            if offset >= len(wire):
                uc.reg_write(UC_ARM_REG_R0, 0xFFFFFFCE)
                uc.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
                return
            uc.mem_write(uc.reg_read(UC_ARM_REG_R1), bytes((wire[offset],)))
            state["offset"] = offset + 1
            uc.reg_write(UC_ARM_REG_R0, 0)

        def on_fsu(uc, _address, _size, _user_data) -> None:
            packet = uc.reg_read(UC_ARM_REG_R0)
            length = uc.reg_read(UC_ARM_REG_R1)
            state["packets"].append((length, bytes(uc.mem_read(packet, length))))

        hr = m.mu.hook_add(UC_HOOK_CODE, on_sio_read,
                           begin=STOCK_UART_SIO_READ, end=STOCK_UART_SIO_READ)
        hf = m.mu.hook_add(UC_HOOK_CODE, on_fsu, begin=fsu_addr, end=fsu_addr)
        hd = m.mu.hook_add(UC_HOOK_CODE, on_dispatch,
                           begin=dispatch_addr, end=dispatch_addr)
        hh = m.mu.hook_add(UC_HOOK_CODE, on_hook_entry, begin=hook_addr, end=hook_addr)
        try:
            m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
            m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
            m.mu.reg_write(UC_ARM_REG_R0, CTX_SCRATCH)
            m.mu.reg_write(UC_ARM_REG_R1, 0)
            m.mu.reg_write(UC_ARM_REG_R2, 0)
            m.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
            m.mu.emu_start(UART_RX_TASK, SENTINEL_RET, count=10_000_000)
        finally:
            m.mu.hook_del(hh)
            m.mu.hook_del(hd)
            m.mu.hook_del(hf)
            m.mu.hook_del(hr)
        self.assertEqual(state["offset"], len(wire), "stock UART task must read the complete frame")
        return state

    def _assert_rx_prefix_phase_pure(self, state: dict[str, object]) -> None:
        self.assertEqual(state["hook_lengths"], list(range(1, 271)),
                         "stock UART must call the E9 hook once for each received byte")
        self.assertEqual(state["prefix_snapshot"], state["prefix_baseline"],
                         "all E9 prefixes must leave diagnostics, bridge error, and credits unchanged")

    def _fsu_rpc(self, m: R9Machine, e9_tx_pkts: list[bytes], frame: fsu_proto.Frame) -> fsu_proto.Frame:
        before = len(e9_tx_pkts)
        self._inject_e9_rx_via_rom_hook(m, _make_e9_wire(fsu_proto.encode_inner(frame)))
        m.delay_count = 0
        m.max_delays = 500
        m.call_thumb(m.mod_syms["fsu_host_poll"] | 1, 0, count=50_000_000)
        self.assertEqual(len(e9_tx_pkts), before + 1, "Expected exactly one 0xE9 reply frame")
        pkt = e9_tx_pkts[-1]
        self.assertEqual(len(pkt), 269)
        self.assertEqual(pkt[0], 0xE9)
        blen = struct.unpack_from("<H", pkt, 1)[0]
        return fsu_proto.decode_inner(pkt[3:3 + blen])

    def test_07_unicorn_display_uart_rx_bytewise_e9_end_to_end(self) -> None:
        """Feed an E9 frame bytewise through the stock UART task and return FSU1 HELLO."""
        m, e9_tx_pkts = self._boot_machine_with_e9_capture()
        request = fsu_proto.Frame(fsu_proto.Kind.HELLO, seq=0x21)
        wire = _main_hri_z_to_e9(
            fsu_proto.encode_hri("Z", fsu_proto.encode_inner(request)))
        state = self._feed_stock_uart_rx(m, wire)
        self._assert_rx_prefix_phase_pure(state)

        self.assertEqual(state["offset"], 270, "stock UART task must read the full 270 B frame")
        self.assertEqual(state["dispatches"], 1,
                         "E9 prefixes must accumulate without entering the frame validator")
        self.assertEqual(len(state["packets"]), 1)
        self.assertEqual(state["packets"][0], (270, bytes(wire)))
        event_start = state["event_start"]
        credit_event = (_make_e8_pkt(0x16, b3=3, w4_7=1), 9)
        self.assertNotIn(credit_event, m.sender_events[event_start:],
                         "partial E9 prefixes must not return per-byte MAIN credit")
        tops = m.syms["g_fsx_tx_host_ops"]
        bridge_arena = m.read_u32(tops + 104)
        self.assertEqual((m.read_u32(bridge_arena), m.read_u32(bridge_arena + 4)), (1, 0),
                         "a complete stock UART E9 frame must reach the DISPLAY RX queue")
        before = len(e9_tx_pkts)
        credit_event_start = len(m.sender_events)
        stock_messages: list[bytes] = []

        def on_stock_tx_queue(uc, _address, _size, _user_data) -> None:
            msg_p = uc.reg_read(UC_ARM_REG_R1)
            stock_messages.append(bytes(uc.mem_read(msg_p, 288)))

        ack_hook = m.mu.hook_add(
            UC_HOOK_CODE, on_stock_tx_queue,
            begin=STOCK_UART_TX_QUEUE, end=STOCK_UART_TX_QUEUE)
        m.delay_count = 0
        m.max_delays = 500
        m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
        try:
            m.call_thumb(m.mod_syms["fsu_host_poll"] | 1, 0, 1, count=50_000_000)
        finally:
            m.mu.hook_del(ack_hook)
        self.assertEqual(m.read_u32(bridge_arena + 4), 1,
                         "the desktop FSU poll must consume the queued request")
        credit_events = _bridge_credit_events(m.sender_events[credit_event_start:])
        self.assertEqual(len(credit_events), 1,
                         "processing one queued request must return exactly one MAIN credit")
        for message in stock_messages:
            stock_len = struct.unpack_from("<H", message, 6)[0]
            self.assertNotEqual(message[8:8 + stock_len], bytes((0x06, 0, 0, 0, 0)),
                                "A′ must not enqueue the optional stock 0x06 ACK")
        self.assertEqual(len(e9_tx_pkts), before + 1)
        response = fsu_proto.decode_inner(e9_tx_pkts[-1][3:3 + struct.unpack_from("<H", e9_tx_pkts[-1], 1)[0]])
        self.assertEqual((response.kind, response.status, response.seq),
                         (fsu_proto.Kind.ACK, fsu_proto.FsuStatus.OK, request.seq))
        self.assertEqual(len(response.payload), 12)
        self.assertEqual(struct.unpack_from("<H", response.payload, 10)[0], 0,
                         "HELLO must report no screen-confirmation requirement")


    def test_12_unicorn_display_e9_swapped_length_mutation_fails(self) -> None:
        """A big-endian length mutation must fail the real DISPLAY E9 receive path."""
        m, _e9_tx_pkts = self._boot_machine_with_e9_capture()
        payload = bytes((i * 7) & 0xFF for i in range(266))
        wire = bytearray(_main_hri_z_to_e9(fsu_proto.encode_hri("Z", payload)))
        self.assertEqual(wire[1:3], b"\x0A\x01")
        wire[1], wire[2] = wire[2], wire[1]
        wire[269] = sum(wire[:269]) & 0xFF

        event_start = len(m.sender_events)
        state = self._feed_stock_uart_rx(m, bytes(wire))
        self._assert_rx_prefix_phase_pure(state)
        self.assertEqual(state["dispatches"], 1,
                         "only the complete E9 frame should reach the length validator")
        self.assertEqual(state["packets"], [],
                         "oversize E9 must be rejected before fsx_on_uart_packet")
        tops = m.syms["g_fsx_tx_host_ops"]
        bridge_arena = m.read_u32(tops + 104)
        self.assertEqual((m.read_u32(bridge_arena), m.read_u32(bridge_arena + 4)), (0, 0),
                         "blen=0x0A01 must not advance the DISPLAY RX queue")
        self.assertEqual(len(_bridge_credit_events(m.sender_events[event_start:])), 1,
                         "one rejected full frame must return exactly one MAIN bridge credit")

    def test_13_unicorn_e9_drop_reasons_and_first_header_are_separate(self) -> None:
        """The E9 dispatcher must distinguish wire-short, wire-long, and blen failures."""
        m, _e9_tx_pkts = self._boot_machine_with_e9_capture()
        diag = m.syms["g_bridge_diag"]
        dispatcher = m.syms["fsx_uart_rx_e9_dispatch"] | 1
        cases = []

        short = bytearray(269)
        short[0] = 0xE9
        cases.append(("short", short, 20, 0))

        long = bytearray(271)
        long[0] = 0xE9
        cases.append(("long", long, 24, 271))

        oversized = bytearray(270)
        oversized[0] = 0xE9
        struct.pack_into("<H", oversized, 1, 267)
        oversized[269] = sum(oversized[:269]) & 0xFF
        cases.append(("blen", oversized, 28, 270))

        for name, packet, counter_offset, expected_result in cases:
            m.mu.mem_write(diag, b"\x00" * 60)
            m.mu.mem_write(PKT_SCRATCH, bytes(packet))
            result = m.call_thumb(dispatcher, PKT_SCRATCH, len(packet), count=2_000_000)
            self.assertEqual(result, expected_result, name)
            snapshot = bytes(m.mu.mem_read(diag, 60))
            self.assertEqual(struct.unpack_from("<I", snapshot, counter_offset)[0], 1, name)
            for other_offset in (20, 24, 28):
                if other_offset != counter_offset:
                    self.assertEqual(struct.unpack_from("<I", snapshot, other_offset)[0], 0, name)
            self.assertEqual(struct.unpack_from("<I", snapshot, 40)[0], 2, name)
            self.assertEqual(struct.unpack_from("<I", snapshot, 44)[0], len(packet), name)
            self.assertEqual(snapshot[48:56], bytes(packet[:8]), name)

        # The hook's >270 path must stop at one total-length error, without parsing fields.
        m.mu.mem_write(diag, b"\x00" * 60)
        m.mu.mem_write(PKT_SCRATCH, bytes(long))
        hook_addr = m.syms["fsx_uart_rx_e9_hook"] & ~1
        stack = 0x60FEF000
        m.mu.mem_write(stack, struct.pack("<4I", 0, 0, 0, SENTINEL_RET))
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        m.mu.reg_write(UC_ARM_REG_SP, stack)
        m.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
        m.mu.reg_write(UC_ARM_REG_R1, PKT_SCRATCH)
        m.mu.reg_write(UC_ARM_REG_R2, 0xE9)
        m.mu.reg_write(UC_ARM_REG_R5, 271)
        event_start = len(m.sender_events)
        m.mu.emu_start(hook_addr, SENTINEL_RET, count=2_000_000)
        snapshot = bytes(m.mu.mem_read(diag, 60))
        self.assertEqual(struct.unpack_from("<I", snapshot, 24)[0], 1)
        for offset in (20, 28, 32, 36):
            self.assertEqual(struct.unpack_from("<I", snapshot, offset)[0], 0)
        self.assertEqual(len(_bridge_credit_events(m.sender_events[event_start:])), 1)
        self.assertEqual(struct.unpack_from("<I", snapshot, 44)[0], 271)

    def test_14_unicorn_previous_e9_hook_reproduces_per_byte_drops(self) -> None:
        """Removing the prefix gate recreates 269 short drops and credit returns for one frame."""
        m, _e9_tx_pkts = self._boot_machine_with_e9_capture()
        hook_address = m.syms["fsx_uart_rx_e9_hook"] & ~1
        arm = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        instructions = list(arm.disasm(bytes(m.mu.mem_read(hook_address, 32)), hook_address))
        length_gate = next(ins for ins in instructions if ins.mnemonic in ("blo", "bcc"))
        m.mu.mem_write(length_gate.address, struct.pack("<I", 0xE1A00000))

        payload = fsu_proto.encode_inner(fsu_proto.Frame(fsu_proto.Kind.HELLO, seq=0x44))
        wire = _main_hri_z_to_e9(fsu_proto.encode_hri("Z", payload))
        diag = m.syms["g_bridge_diag"]
        m.mu.mem_write(diag, b"\x00" * 60)
        state = self._feed_stock_uart_rx(m, wire)
        with self.assertRaises(AssertionError):
            self._assert_rx_prefix_phase_pure(state)
        prefix_snapshot = state["prefix_snapshot"]
        self.assertIsInstance(prefix_snapshot, dict)
        self.assertEqual(prefix_snapshot["diag"][8:12], struct.pack("<I", 269))
        self.assertEqual(prefix_snapshot["diag"][20:24], struct.pack("<I", 269))
        self.assertEqual(prefix_snapshot["bridge_active"] & 0xF0, fsu_proto.FsuStatus.BAD_FRAME << 4)
        self.assertEqual(prefix_snapshot["credit_events"], 269)
        self.assertEqual(_e9_tx_pkts, [], "FSU_BAD_FRAME is not sent as an FSU response for a prefix")

        self.assertEqual(state["dispatches"], 270)
        self.assertEqual(len(state["packets"]), 1, "only the completed frame reaches the app packet path")
        snapshot = bytes(m.mu.mem_read(diag, 60))
        self.assertEqual(struct.unpack_from("<I", snapshot, 0)[0], 1)
        self.assertEqual(struct.unpack_from("<I", snapshot, 8)[0], 269)
        self.assertEqual(struct.unpack_from("<I", snapshot, 20)[0], 269)
        self.assertEqual(struct.unpack_from("<I", snapshot, 44)[0], 1)
        self.assertEqual(snapshot[48], 0xE9)
        tops = m.syms["g_fsx_tx_host_ops"]
        bridge = m.read_u32(tops + 104)
        self.assertEqual((m.read_u32(bridge), m.read_u32(bridge + 4)), (1, 0))
        bridge_active_ptr = m.read_u32(tops + 108)
        self.assertEqual(m.mu.mem_read(bridge_active_ptr, 1)[0] & 0xF0, 0,
                         "successful full-frame enqueue clears the transient local BAD_FRAME state")

    def test_08_unicorn_display_queue_drop_returns_credit_and_busy(self) -> None:
        """A full DISPLAY RX queue must return one credit and a matching FSU BUSY NAK."""
        m, e9_tx_pkts = self._boot_machine_with_e9_capture()
        m.call_thumb(m.mod_syms["fsu_host_poll"] | 1, 0)
        tops = m.syms["g_fsx_tx_host_ops"]
        bridge_arena = m.read_u32(tops + 104)
        self.assertNotEqual(bridge_arena, 0)
        m.mu.mem_write(bridge_arena, struct.pack("<IIII", 2, 0, 0, 0))

        request = fsu_proto.Frame(fsu_proto.Kind.HELLO, seq=0x32)
        wire = _make_e9_wire(fsu_proto.encode_inner(request))
        event_start = len(m.sender_events)
        response_start = len(e9_tx_pkts)
        state = self._feed_stock_uart_rx(m, wire, prime_host=False)
        self._assert_rx_prefix_phase_pure(state)
        self.assertEqual(state["dispatches"], 1)
        self.assertEqual(state["packets"], [(270, bytes(wire))])

        self.assertEqual(len(_bridge_credit_events(m.sender_events[event_start:])), 1,
                         "DISPLAY must return one bridge credit when dropping E9: one full frame dropped on queue full must return exactly one credit")
        diag = m.syms["g_bridge_diag"]
        snapshot = bytes(m.mu.mem_read(diag, 60))
        self.assertEqual(struct.unpack_from("<I", snapshot, 36)[0], 1,
                         "full receive queue must be counted once")
        for offset in (20, 24, 28):
            self.assertEqual(struct.unpack_from("<I", snapshot, offset)[0], 0)
        self.assertEqual(m.read_u32(bridge_arena), 2, "dropped request must not advance RX queue")
        self.assertEqual(m.read_u32(bridge_arena + 4), 0)
        self.assertEqual(len(e9_tx_pkts), response_start + 1)
        reply_bytes = e9_tx_pkts[-1]
        reply_len = struct.unpack_from("<H", reply_bytes, 1)[0]
        reply = fsu_proto.decode_inner(reply_bytes[3:3 + reply_len])
        self.assertEqual((reply.kind, reply.status, reply.seq),
                         (fsu_proto.Kind.NAK, fsu_proto.FsuStatus.BUSY, request.seq))

    def test_09_unicorn_display_short_e9_drop_returns_credit(self) -> None:
        """A truncated E9 frame must return the credit charged by MAIN."""
        m, _e9_tx_pkts = self._boot_machine_with_e9_capture()
        m.call_thumb(m.mod_syms["fsu_host_poll"] | 1, 0)
        packet = _make_e9_wire(fsu_proto.encode_inner(
            fsu_proto.Frame(fsu_proto.Kind.HELLO, seq=0x33)))[:269]
        m.mu.mem_write(PKT_SCRATCH, bytes(packet))
        event_start = len(m.sender_events)
        result = m.call_thumb(m.syms["fsx_uart_rx_e9_dispatch"] | 1,
                              PKT_SCRATCH, len(packet), count=2_000_000)
        self.assertEqual(result, 0, "truncated E9 must not enter the stock command dispatcher")
        self.assertIn((_make_e8_pkt(0x16, b3=3, w4_7=1), 9), m.sender_events[event_start:],
                      "truncated E9 must return one bridge credit")

    def test_03_unicorn_display_enter_heartbeat_leave_and_e9_tx_path(self) -> None:
        """Verify BRIDGE_CTL_ON on entry, 400ms HEARTBEAT, E9 TX/RX hooks, and BRIDGE_CTL_OFF on exit."""
        m, e9_tx_pkts = self._boot_machine_with_e9_capture()
        bridge_on = _make_e8_pkt(0x16, b3=1, w4_7=2)
        self.assertIn((bridge_on, 9), m.sender_events, "fsx_tx_enter_mode must emit BRIDGE_CTL_ON")

        tops = m.syms["g_fsx_tx_host_ops"]
        bridge_active_ptr = m.read_u32(tops + 108)
        self.assertEqual(m.mu.mem_read(bridge_active_ptr, 1)[0], 1)
        self.assertEqual(m.call_thumb(m.syms["fsx_is_ad_safe"]), 1,
                         "desktop entry must leave the AD bridge path safe for receive")

        # Advance 420ms -> periodic BRIDGE_CTL_HEARTBEAT fires
        ev_before = len(m.sender_events)
        m.time_us = 10_420_000
        m.call_thumb(m.syms["fsx_tx_poll"])
        self.assertIn((_make_e8_pkt(0x16, b3=2), 9), m.sender_events[ev_before:])

        # E9 traverses the existing PROTO_CLAIM hook, then enters the raw checksum path.
        msg_raw = bytearray(288)
        msg_raw[0] = 0xAA
        struct.pack_into("<H", msg_raw, 6, 270)
        msg_raw[8:15] = b"\xE9\x04\x00TEST"
        m.mu.mem_write(PKT_SCRATCH, bytes(msg_raw))
        ctx_raw = bytearray(64)
        struct.pack_into("<I", ctx_raw, 0x30, CTX_SCRATCH)
        m.mu.mem_write(CTX_SCRATCH, bytes(ctx_raw))
        m.mu.mem_write(0x60FF0000 - 32, struct.pack("<8I", 0, 0, 0, 0, 0, 0, 0, SENTINEL_RET))
        tx_queued: list[bytes] = []
        raw_path_taken = {"hit": False}

        def on_queue(uc, _a, _s, _ud) -> None:
            msg_p = uc.reg_read(UC_ARM_REG_R1)
            tx_queued.append(bytes(uc.mem_read(msg_p, 280)))
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, SENTINEL_RET)

        def on_raw_path(_uc, _a, _s, _ud) -> None:
            raw_path_taken["hit"] = True

        hq = m.mu.hook_add(UC_HOOK_CODE, on_queue, begin=STOCK_UART_TX_QUEUE, end=STOCK_UART_TX_QUEUE)
        hr = m.mu.hook_add(UC_HOOK_CODE, on_raw_path, begin=0x60414720, end=0x60414720)
        try:
            m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
            m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000 - 32)
            m.mu.reg_write(UC_ARM_REG_R0, 0xE9)
            m.mu.reg_write(UC_ARM_REG_R4, PKT_SCRATCH)
            m.mu.reg_write(UC_ARM_REG_R5, CTX_SCRATCH)
            m.mu.reg_write(UC_ARM_REG_R6, 0)
            m.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
            m.mu.emu_start(0x60414694, SENTINEL_RET, count=200_000)
        finally:
            m.mu.hook_del(hr)
            m.mu.hook_del(hq)
        self.assertTrue(raw_path_taken["hit"], "PROTO_CLAIM must route E9 to 0x60414720")
        self.assertEqual(len(tx_queued), 1, "reused PROTO_CLAIM path did not reach 0x604C1A1C")
        msg = tx_queued[0]
        self.assertEqual(struct.unpack_from("<H", msg, 6)[0], 270)
        self.assertEqual(msg[8], 0xE9)
        self.assertEqual(msg[277], sum(msg[8:277]) & 0xFF)

        # HELLO + OPEN + LIST over 0xE9
        hello = self._fsu_rpc(m, e9_tx_pkts, fsu_proto.Frame(fsu_proto.Kind.HELLO, seq=1))
        self.assertEqual(hello.kind, fsu_proto.Kind.ACK)
        self.assertEqual(struct.unpack_from("<IHH", hello.payload, 0), (0x0003010A, 0x0301, 238))
        self.assertEqual(hello.payload[8], 2)

        opened = self._fsu_rpc(m, e9_tx_pkts, fsu_proto.Frame(fsu_proto.Kind.OPEN, seq=2, payload=b"U"))
        self.assertNotEqual(opened.session_id, 0)

        listed = self._fsu_rpc(m, e9_tx_pkts, fsu_proto.Frame(
            fsu_proto.Kind.LIST, session_id=opened.session_id, seq=3,
            payload=bytes((len(b"FTX-1/APP"),)) + b"FTX-1/APP",
        ))
        self.assertEqual(listed.kind, fsu_proto.Kind.ENTRY)

        # Leave mode: MUST send BRIDGE_CTL_OFF, clear bridge_active, and stop sending HEARTBEAT
        ev_leave = len(m.sender_events)
        m.call_thumb(m.syms["fsx_tx_leave_mode"])
        self.assertIn((_make_e8_pkt(0x16, b3=0), 9), m.sender_events[ev_leave:],
                      "fsx_tx_leave_mode must emit BRIDGE_CTL_OFF")
        ev_after = len(m.sender_events)
        m.time_us = 11_000_000
        m.call_thumb(m.syms["fsx_tx_poll"])
        self.assertNotIn((_make_e8_pkt(0x16, b3=2), 9), m.sender_events[ev_after:],
                         "fsx_tx_poll must not emit bridge heartbeat after leaving mode")
        self.assertEqual(m.mu.mem_read(bridge_active_ptr, 1)[0] & 1, 0,
                         "fsx_tx_leave_mode must disable bridge_active")

    def test_04_unicorn_display_direct_upload_delete_and_path_allowlist(self) -> None:
        """Verify direct upload, App deletion/rescan, non-overwrite, and protected paths."""
        m, e9_tx_pkts = self._boot_machine_with_e9_capture()
        m.call_thumb(m.mod_syms["fsu_host_poll"] | 1, 0)
        opened = self._fsu_rpc(m, e9_tx_pkts, fsu_proto.Frame(fsu_proto.Kind.OPEN, seq=1, payload=b"U"))
        sid = opened.session_id

        # UI files remain outside the allowlist, independently of screen-confirm policy.
        ui_path = b"FTX-1/APP/UI/FSX.ftx1sys"
        ui_resp = self._fsu_rpc(m, e9_tx_pkts, fsu_proto.Frame(
            fsu_proto.Kind.DELETE, session_id=sid, seq=2,
            payload=bytes((len(ui_path),)) + ui_path,
        ))
        self.assertEqual(ui_resp.kind, fsu_proto.Kind.NAK)
        self.assertEqual(ui_resp.status, fsu_proto.FsuStatus.BAD_PATH)

        # WRITE_BEGIN, DATA, and END commit without any touch events.
        new_path = b"FTX-1/APP/DATA/TEST.TXT"
        data = b"HELLO-W21-USB"
        digest = hashlib.sha256(data).digest()
        ok_begin = self._fsu_rpc(m, e9_tx_pkts, fsu_proto.Frame(
            fsu_proto.Kind.WRITE_BEGIN, session_id=sid, seq=3,
            payload=bytes((len(new_path),)) + new_path + struct.pack("<I", len(data)) + digest + b"\x00",
        ))
        self.assertEqual(ok_begin.kind, fsu_proto.Kind.ACK)
        ok_data = self._fsu_rpc(m, e9_tx_pkts, fsu_proto.Frame(
            fsu_proto.Kind.WRITE_DATA, session_id=sid, seq=4, offset=0, payload=data,
        ))
        self.assertEqual(ok_data.kind, fsu_proto.Kind.ACK)
        ok_end = self._fsu_rpc(m, e9_tx_pkts, fsu_proto.Frame(
            fsu_proto.Kind.WRITE_END, session_id=sid, seq=5, offset=len(data), payload=digest,
        ))
        self.assertEqual(ok_end.kind, fsu_proto.Kind.ACK)
        self.assertEqual(m.vfs["DATA/TEST.TXT"], data)

        rd = self._fsu_rpc(m, e9_tx_pkts, fsu_proto.Frame(
            fsu_proto.Kind.READ, session_id=sid, seq=6, offset=0,
            payload=bytes((len(new_path),)) + new_path,
        ))
        self.assertEqual(rd.kind, fsu_proto.Kind.DATA)
        self.assertEqual(rd.payload, data)

        dup = self._fsu_rpc(m, e9_tx_pkts, fsu_proto.Frame(
            fsu_proto.Kind.WRITE_BEGIN, session_id=sid, seq=7,
            payload=bytes((len(new_path),)) + new_path + struct.pack("<I", len(data)) + digest + b"\x00",
        ))
        self.assertEqual(dup.status, fsu_proto.FsuStatus.BUSY)

        # Deleting a regular App package updates the in-memory desktop scan request.
        m.vfs["DELETE.ftx1app"] = b"FXV3 test package"
        m.write_u32(m.syms["fsx"] + 0x54, 0)
        app_path = b"FTX-1/APP/DELETE.ftx1app"
        deleted = self._fsu_rpc(m, e9_tx_pkts, fsu_proto.Frame(
            fsu_proto.Kind.DELETE, session_id=sid, seq=8,
            payload=bytes((len(app_path),)) + app_path,
        ))
        self.assertEqual(deleted.kind, fsu_proto.Kind.ACK)
        self.assertEqual(deleted.status, fsu_proto.FsuStatus.OK)
        self.assertNotIn("DELETE.ftx1app", m.vfs)
        self.assertEqual(m.read_u32(m.syms["fsx"] + 0x54), 1,
                         "App deletion must request a desktop registration/icon rescan")

        for seq, protected in ((9, b"FTX-1/APP/BUILD.ID"),
                               (10, b"FTX-1/APP/UI/FONT.FXF"),
                               (11, b"FTX-1/APP/SWAP.BIN")):
            denied = self._fsu_rpc(m, e9_tx_pkts, fsu_proto.Frame(
                fsu_proto.Kind.DELETE, session_id=sid, seq=seq,
                payload=bytes((len(protected),)) + protected,
            ))
            self.assertEqual(denied.kind, fsu_proto.Kind.NAK)
            self.assertEqual(denied.status, fsu_proto.FsuStatus.BAD_PATH)

    def test_05_unicorn_app_busy_and_abi_0x0301_transport_claim(self) -> None:
        """Verify FSU returns BUSY during app run, and ABI 0x0301 fs.reserved[0] transport works."""
        package = build_inline_v3_pkg(
            self.tmp / "w21-transport-probe",
            "w21_transport_probe",
            r'''#include <stdint.h>
#include "fsx_v3_api.h"
static volatile uint32_t *logp = (volatile uint32_t *)0x609FA900u;
int app_main(const fsx_v3_ctx *k) {
  logp[0] = k->platform_version;
  logp[1] = k->capabilities;
  const fsx_v3_fs_ext_v1_t *ext = fsx_v3_get_fs_ext(k);
  logp[2] = (ext != 0) ? ext->version : 0u;
  /* Phase 1: wait for host to probe FSU_BUSY before app claims channel */
  while (logp[10] == 0u && !k->sys.exit_requested()) {
    k->time.delay_ticks(1u);
  }
  if (!ext || ext->transport_claim() != FSX_V3_OK) { logp[3] = 0xE1u; return -1; }
  logp[3] = 1u;
  (void)ext->transport_write("APP2HOST", 8u);
  uint8_t buf[266];
  uint32_t n = 0u;
  for (uint32_t i = 0u; i < 40u; ++i) {
    int32_t rc = ext->transport_read(buf, sizeof(buf), &n);
    if (rc == 1 && n == 8u) {
      logp[4] = n;
      logp[5] = (uint32_t)buf[0] | ((uint32_t)buf[1] << 8) | ((uint32_t)buf[2] << 16) | ((uint32_t)buf[3] << 24);
      logp[6] = (uint32_t)buf[4] | ((uint32_t)buf[5] << 8) | ((uint32_t)buf[6] << 16) | ((uint32_t)buf[7] << 24);
      break;
    }
    k->time.delay_ticks(1u);
  }
  (void)ext->transport_release();
  logp[7] = 0x99u;
  k->sys.request_exit();
  return 0;
}
''',
            name_zh="传输探针", name_en="Transport Probe",
            summary_zh="ABI 0x0301 USB 认领测试", summary_en="ABI 0x0301 USB claim test",
            capabilities=CAPS_STAGE1 | CAP_USB_TRANSPORT,
        )
        m = R9Machine(skip_splash=True)
        m.time_us = 10_000_000
        e9_tx_pkts: list[bytes] = []

        def on_e9_send_raw(uc, _addr, _sz, _ud) -> None:
            buf_p = uc.reg_read(UC_ARM_REG_R0)
            if buf_p and uc.mem_read(buf_p, 1)[0] == 0xE9:
                e9_tx_pkts.append(bytes(uc.mem_read(buf_p, 269)))

        send_raw_addr = m.syms["tx_e9_send_raw"] & ~1
        m.mu.hook_add(UC_HOOK_CODE, on_e9_send_raw, begin=send_raw_addr, end=send_raw_addr)
        probe_state = {"step": 0, "busy_status": None, "tx_app_frame": None}

        def on_delay_extra(mach: R9Machine, _cnt: int) -> None:
            if probe_state["step"] == 0 and mach.read_u32(LOG_SCRATCH) == 0x0003010A:
                def phase1(mm: R9Machine) -> None:
                    # While app runs and hasn't claimed USB transport, OPEN must get FSU_BUSY (4)!
                    before = len(e9_tx_pkts)
                    self._inject_e9_rx_via_rom_hook(
                        mm, _make_e9_wire(fsu_proto.encode_inner(fsu_proto.Frame(fsu_proto.Kind.OPEN, seq=77)))
                    )
                    probe_state["step"] = 1
                    mm.call_thumb(mm.mod_syms["fsu_host_poll"] | 1, 0,
                                  stack_top=0x60FE0000)
                    if len(e9_tx_pkts) == before + 1:
                        blen = struct.unpack_from("<H", e9_tx_pkts[-1], 1)[0]
                        reply = fsu_proto.decode_inner(e9_tx_pkts[-1][3:3 + blen])
                        probe_state["busy_status"] = reply.status
                    mm.write_u32(LOG_SCRATCH + 40, 1)  # advance probe to transport_claim

                mach._pending_actions.append(phase1)
                mach.mu.emu_stop()
            elif probe_state["step"] == 1 and mach.read_u32(LOG_SCRATCH + 12) == 1:
                def phase2(mm: R9Machine) -> None:
                    probe_state["step"] = 2
                    for pkt in e9_tx_pkts:
                        blen = struct.unpack_from("<H", pkt, 1)[0]
                        if pkt[3:3 + blen] == b"APP2HOST":
                            probe_state["tx_app_frame"] = b"APP2HOST"
                    self._inject_e9_rx_via_rom_hook(mm, _make_e9_wire(b"HOST2APP"))

                mach._pending_actions.append(phase2)
                mach.mu.emu_stop()

        state = run_r9_desktop_lifecycle(
            m, package, "W21TRNS.FXA", back_after_ticks=20, on_delay_extra=on_delay_extra,
        )
        self.assertTrue(state["started"], "Transport probe app did not start")
        # This probe verifies BUSY and transport ownership; its release marker is
        # checked below, while desktop root re-entry is exercised by other tests.
        self.assertEqual(m.read_u32(LOG_SCRATCH), 0x0003010A)
        self.assertTrue((m.read_u32(LOG_SCRATCH + 4) & CAP_USB_TRANSPORT) != 0)
        self.assertEqual(probe_state["busy_status"], fsu_proto.FsuStatus.BUSY,
                         "FSU must return BUSY while third-party App runs")
        self.assertEqual(probe_state["tx_app_frame"], b"APP2HOST")
        self.assertEqual(m.read_u32(LOG_SCRATCH + 16), 8)
        self.assertEqual(m.read_u32(LOG_SCRATCH + 20), struct.unpack("<I", b"HOST")[0])
        self.assertEqual(m.read_u32(LOG_SCRATCH + 24), struct.unpack("<I", b"2APP")[0])
        self.assertEqual(m.read_u32(LOG_SCRATCH + 28), 0x99)

    def test_06_display_gate_precedes_service_and_detects_gate_mutation(self) -> None:
        source = (HERE / "fsu_host.c").read_text(encoding="utf-8")
        gate_start = source.index("static uint16_t host_gate_status")
        gate_end = source.index("static int host_list_page", gate_start)
        gate = source[gate_start:gate_end]
        for condition in (
            "desktop_visible == 0u", "exit_requested != 0u", "return_radio_requested != 0u",
            "in_poweroff != 0u", "swap_busy != 0u", "in_anim != 0u", "in_plugin != 0u",
            "transport_claimed != 0u", "v3_app_active",
        ):
            self.assertIn(condition, gate)
        self.assertLess(gate.index("transport_claimed != 0u"), gate.index("desktop_visible == 0u"))
        self.assertLess(gate.index("transport_claimed != 0u"), gate.index("in_plugin != 0u"))

        poll_start = source.index("void fsu_host_poll")
        poll = source[poll_start:]

        def gate_dominates_service(text: str) -> bool:
            gate_at = text.find("gate_status = host_gate_status(sh, 0u);")
            service_at = text.find("fsu_host_poll_service(sh);")
            app_busy_at = text.find("if (sh->v3_app_active && *sh->v3_app_active != 0u)")
            return gate_at >= 0 and service_at > gate_at and app_busy_at >= 0 and app_busy_at < service_at

        self.assertTrue(gate_dominates_service(poll),
                        "DISPLAY gate must run before file service and app-active requests must stay busy")
        mutant = poll.replace("gate_status = host_gate_status(sh, 0u);", "", 1)
        self.assertFalse(gate_dominates_service(mutant), "Removing the DISPLAY gate must fail this check")

        recv_start = source.index("static int32_t fsu_bridge_recv_internal")
        recv_end = source.index("int32_t fsu_bridge_recv(", recv_start)
        recv = source[recv_start:recv_end]
        self.assertLess(recv.index("bridge_active_ptr"), recv.index("br->rx_rd"))
        self.assertLess(recv.index("__atomic_store_n(&br->rx_rd"),
                        recv.index("fsu_bridge_credit_return(tops)"))
        service_start = source.index("static void fsu_host_poll_service")
        service = source[service_start:]
        self.assertLess(service.index("fsu_bridge_tx_has_room"),
                        service.index("fsu_bridge_recv_for_fsu"))

        module = (HERE / "fsx_v3_module.c").read_text(encoding="utf-8")
        release_start = module.index("static int32_t api_fs_transport_release")
        release_end = module.index("static const fsx_v3_fs_ext_v1_t", release_start)
        self.assertIn("fsu_bridge_drop_pending(tops)", module[release_start:release_end],
                      "transport release must finalize a reply that cannot reach tx_ok")

    def test_10_bridge_diagnostics_and_desktop_status_contract(self) -> None:
        tx = (HERE / "fsx_tx.c").read_text(encoding="utf-8")
        fsx = (HERE / "fsx.c").read_text(encoding="utf-8")
        host = (HERE / "fsu_host.c").read_text(encoding="utf-8")
        shell = (HERE / "fsx_shell.c").read_text(encoding="utf-8")
        for event in ("I_BRIDGE_ON", "I_BRIDGE_OFF", "I_BRIDGE_ACTIVITY", "W_BRIDGE_DROP"):
            self.assertIn(event, tx)
        self.assertIn('"v=3110 credit=2"', tx)
        self.assertIn("TX_BRIDGE_DIAG_INTERVAL_MS = 60000u", tx)
        for marker in ("drop_unsafe=", "drop_inactive=", "drop_short=", "drop_long=",
                       "drop_blen=", "drop_checksum=", "drop_queue="):
            self.assertIn(marker, tx)
        for reason in ("SHORT", "LONG", "BLEN"):
            self.assertIn(f"tx_bridge_note_drop_frame(TX_BRIDGE_DROP_{reason}, packet, length)", tx)
        rx_hooks = (HERE / "hooks.S").read_text(encoding="utf-8")
        self.assertIn("cmp r5, r12", rx_hooks)
        self.assertIn("blo 2f", rx_hooks)
        self.assertIn("mov r0, #0", rx_hooks)
        self.assertIn('" len=0x"', tx)
        self.assertIn('" head="', tx)
        self.assertIn("first_drop_head[8]", tx)
        self.assertIn("I_BRIDGE_CREDIT", host)
        self.assertIn("I_FSU_OPEN", host)
        self.assertIn("E_FSU_BAD_FRAME", host)
        self.assertIn(">= 60000u", host)
        self.assertIn("host_queue_bridge_log", host)
        tick_start = host.index("static void host_bridge_diag_tick")
        tick_end = host.index("static void host_note_fsu_error", tick_start)
        safe_tick = host[tick_start:tick_end]
        for guard in ("desktop_visible == 0u", "exit_requested != 0u",
                      "return_radio_requested != 0u", "in_poweroff != 0u",
                      "swap_busy != 0u", "in_anim != 0u", "in_plugin != 0u",
                      "v3_app_active && *sh->v3_app_active != 0u",
                      "has_active_write_fd &&", "anim_io_mode &&", "fsu_host_bridge_busy()"):
            self.assertIn(guard, safe_tick)
        self.assertIn("FSX_BRIDGE_LOG_STABLE_IDLE_MS = 2000u", fsx)
        self.assertIn("host_bridge_diag_reset_idle()", host)
        self.assertIn("fsu_host_poll(0u, 0u);", shell)
        poll_start = host.index("void fsu_host_poll")
        poll = host[poll_start:]
        self.assertIn("desktop_idle", poll)
        self.assertLess(poll.index("host_bridge_diag_tick(host_now_ms(), idle_safe);"),
                        poll.index("if (idle_safe == 0u)"))
        shutdown_start = host.index("void fsu_host_shutdown")
        shutdown_end = host.index("int fsu_bridge_ready", shutdown_start)
        self.assertIn("host_bridge_diag_queue_pending", host[shutdown_start:shutdown_end])
        self.assertNotIn("host_bridge_diag_tick", host[shutdown_start:shutdown_end])
        self.assertIn("FSX_BRIDGE_LOG_INTERVAL_MS = 10000u", fsx)
        self.assertIn("g_bridge_log_activity_seen", fsx)
        self.assertIn("bridge_log_is_session_marker", fsx)
        event_start = fsx.index("uint32_t FSX_AUX fsx_bridge_log_event")
        flush_start = fsx.index("void FSX_AUX fsx_bridge_log_flush_one", event_start)
        self.assertNotIn("append_fsx_log", fsx[event_start:flush_start],
                         "bridge event production must only enqueue in-memory records")
        self.assertIn("append_fsx_log(entry->level", fsx[flush_start:])
        self.assertIn("fsx_bridge_log_flush_one(tx_time_now_ms(), idle_safe)", tx)
        desktop_start = shell.index("static void fsx_desktop_loop")
        desktop_end = shell.index("static void fsx_shell_desktop_main", desktop_start)
        self.assertIn("fsu_host_poll(0u, host_idle);", shell[desktop_start:desktop_end])
        self.assertIn("icon_prefetch_io_this_step == 0u", shell[desktop_start:desktop_end])
        status = shell[shell.index("static uint32_t bridge_ui_status"):shell.index("static int sync_main_ram_status")]
        for marker in ("BRIDGE_UI_CLOSED", "BRIDGE_UI_READY", "BRIDGE_UI_BUSY", "BRIDGE_UI_ERROR"):
            self.assertIn(marker, status)
        top_start = shell.index("static void render_top_strip")
        top_end = shell.index("\n}", top_start)
        self.assertIn("render_bridge_status(target, x);", shell[top_start:top_end])
        for marker in ("FSX_UI_BRIDGE_CLOSED", "FSX_UI_BRIDGE_READY",
                       "FSX_UI_BRIDGE_BUSY", "FSX_UI_BRIDGE_ERROR_CODE"):
            self.assertIn(marker, shell)

        main_hooks = (FXP_DIR / "firmware" / "fxp_main_hooks.S").read_text(encoding="utf-8")
        main_builder = (FXP_DIR / "build_fxp_main.py").read_text(encoding="utf-8")
        for hook in ("fxp_d2m_rxlen_e9_hook", "fxp_d2m_opset_e9_hook", "fxp_d2m_disp_e9_hook"):
            self.assertIn(hook + ":", main_hooks)
        self.assertIn('(0xFFED5528, "619e", "61ae")', main_builder)
        self.assertIn('(0xFFED6089, "755ef02164", False, "fxp_d2m_disp_e9_hook")', main_builder)

    def test_11_bridge_log_queue_defers_and_throttles_sd_writes(self) -> None:
        m = R9Machine(skip_splash=True)
        level = PKT_SCRATCH
        session_code = level + len(b"INFO\0")
        session_detail = session_code + len(b"I_BRIDGE_ON\0")
        m.mu.mem_write(level, b"INFO\0I_BRIDGE_ON\0desktop entry\0")
        flushes_before = len(m.fflush_calls)
        self.assertEqual(m.call_thumb(m.syms["fsx_bridge_log_event"] | 1,
                                      level, session_code, session_detail), 1)
        self.assertNotIn("FSX.LOG", m.vfs, "queueing a bridge event must not access SD")
        flush = m.syms["fsx_bridge_log_flush_one"] | 1
        m.call_thumb(flush, 0, 1)
        m.call_thumb(flush, 100, 1)

        code = level + len(b"INFO\0")
        detail = code + len(b"I_BRIDGE_TEST\0")
        m.mu.mem_write(level, b"INFO\0I_BRIDGE_TEST\0first FSU activity\0")
        self.assertEqual(m.call_thumb(m.syms["fsx_bridge_log_event"] | 1,
                                      level, code, detail), 1)

        # A pending event must not write or flush during the SWAP enter/exit window.
        m.call_thumb(flush, 2_000, 0)
        m.call_thumb(flush, 10_000, 0)
        self.assertNotIn("FSX.LOG", m.vfs, "SWAP must suppress pending bridge log output")
        self.assertEqual(len(m.fflush_calls), flushes_before)

        # After SWAP, require N=2 s of continuous safe idle before the writer may run.
        for now_ms in range(11_000, 13_001, 100):
            m.call_thumb(flush, now_ms, 1)
            if now_ms < 13_000:
                self.assertNotIn("FSX.LOG", m.vfs, "stable idle shorter than N must not write")
                self.assertEqual(len(m.fflush_calls), flushes_before)
        log = m.vfs["FSX.LOG"].decode("utf-8")
        self.assertIn("I_BRIDGE_ON", log)
        self.assertNotIn("I_BRIDGE_TEST", log,
                         "the first real activity releases queued session markers in order")
        self.assertEqual(len(m.fflush_calls), flushes_before + 1,
                         "one queued record must use only the existing single append/flush path")

        for now_ms in range(13_100, 23_001, 100):
            m.call_thumb(flush, now_ms, 1)
            if now_ms < 23_000:
                self.assertEqual(len(m.fflush_calls), flushes_before + 1,
                                 "no second record may flush before the interval expires")
        log = m.vfs["FSX.LOG"].decode("utf-8")
        self.assertIn("I_BRIDGE_TEST", log)
        self.assertIn("first FSU activity", log)
        self.assertEqual(len(m.fflush_calls), flushes_before + 2)

    def _boot_retry_machine(self) -> tuple[R9Machine, list[bytes]]:
        allow_snapshot = R9Machine._ALLOW_DESKTOP_SNAPSHOT
        R9Machine._ALLOW_DESKTOP_SNAPSHOT = False
        try:
            return self._boot_machine_with_e9_capture()
        finally:
            R9Machine._ALLOW_DESKTOP_SNAPSHOT = allow_snapshot

    def _inject_retry_hello(self, machine: R9Machine, seq: int) -> None:
        request = fsu_proto.Frame(fsu_proto.Kind.HELLO, seq=seq)
        wire = _make_e9_wire(fsu_proto.encode_inner(request))
        self._inject_e9_rx_via_rom_hook(machine, wire)

    @staticmethod
    def _poll_retry_host(machine: R9Machine, now_us: int) -> None:
        machine.time_us = now_us
        machine.call_thumb(machine.mod_syms["fsu_host_poll"] | 1, 0, 1, count=50_000_000)

    @staticmethod
    def _capture_reply_events(machine: R9Machine) -> list[tuple[str, str, str]]:
        events: list[tuple[str, str, str]] = []
        addr = machine.syms["fsx_bridge_log_event"] & ~1

        def read_text(pointer: int) -> str:
            data = bytearray()
            for offset in range(160):
                value = machine.mu.mem_read(pointer + offset, 1)[0]
                if value == 0:
                    break
                data.append(value)
            return data.decode("ascii", errors="replace")

        def on_event(uc, _address, _size, _user_data) -> None:
            events.append((read_text(uc.reg_read(UC_ARM_REG_R0)),
                           read_text(uc.reg_read(UC_ARM_REG_R1)),
                           read_text(uc.reg_read(UC_ARM_REG_R2))))

        machine.mu.hook_add(UC_HOOK_CODE, on_event, begin=addr, end=addr)
        return events

    @staticmethod
    def _capture_bridge_credit_calls(machine: R9Machine) -> tuple[list[tuple[int, int, int]], int]:
        calls: list[tuple[int, int, int]] = []
        addr = machine.syms["send_link_pkt"] & ~1

        def on_send_link_packet(uc, _address, _size, _user_data) -> None:
            op = uc.reg_read(UC_ARM_REG_R0)
            action = uc.reg_read(UC_ARM_REG_R1)
            value = uc.reg_read(UC_ARM_REG_R2)
            if op == 0x16 and action == 3 and value in (1, 2):
                calls.append((op, action, value))

        hook = machine.mu.hook_add(UC_HOOK_CODE, on_send_link_packet, begin=addr, end=addr)
        return calls, hook

    @staticmethod
    def _stock_e9_events(machine: R9Machine) -> list[tuple[bytes, int]]:
        return [(data, length) for data, length in machine.sender_events
                if length == 269 and data[:1] == b"\xE9"]

    @staticmethod
    def _flush_retry_bridge_logs(machine: R9Machine) -> None:
        flush = machine.syms["fsx_bridge_log_flush_one"] | 1
        for now_ms in range(10_000, 70_001, 250):
            machine.call_thumb(flush, now_ms, 1, count=2_000_000)

    def test_15_unicorn_fsu_reply_retries_busy_and_logs_submission(self) -> None:
        machine, attempts = self._boot_retry_machine()
        events = self._capture_reply_events(machine)
        credit_calls, credit_hook = self._capture_bridge_credit_calls(machine)
        self._inject_retry_hello(machine, 2)
        machine.mu.mem_write(0x607C02BD, b"\x01")
        for now_us in (10_000_000, 10_750_000, 11_500_000):
            self._poll_retry_host(machine, now_us)
        self.assertEqual(len(attempts), 3, "busy polls must retry the same queued reply")
        self.assertEqual(len(self._stock_e9_events(machine)), 0)
        self.assertEqual(credit_calls, [(0x16, 3, 2)],
                         "credit must be queued once even while E9 reply transport is busy")
        self.assertEqual(len(_bridge_credit_events(machine.sender_events)), 0,
                         "the busy UART cannot transmit the queued credit yet")

        machine.mu.mem_write(0x607C02BD, b"\x00")
        self._poll_retry_host(machine, 11_500_100)
        self.assertEqual(len(self._stock_e9_events(machine)), 1,
                         "clearing UART busy after 1.5 s must submit the queued reply")
        self.assertEqual(credit_calls, [(0x16, 3, 2)],
                         "reply submission must not queue a duplicate credit")
        machine.mu.hook_del(credit_hook)
        self._poll_retry_host(machine, 11_501_000)
        replies = [event for event in events if event[1] == "I_FSU_E9_REPLY"]
        self.assertTrue(replies, f"missing per-reply submit log: {events}")
        self.assertIn("seq=2", replies[-1][2])
        self.assertIn("kind=128", replies[-1][2])
        self.assertIn("queued_ms=", replies[-1][2])
        self.assertIn("busy=3", replies[-1][2])
        self.assertIn("result=submit", replies[-1][2])
        self.assertIn("submit_ms=", replies[-1][2])
        self._flush_retry_bridge_logs(machine)
        log = machine.vfs.get("FSX.LOG", b"").decode("utf-8", errors="replace")
        self.assertIn("I_FSU_E9_REPLY", log)
        self.assertIn("seq=2", log)

    def test_16_unicorn_bridge_hb_stats_and_fsx_log_output(self) -> None:
        machine, _attempts = self._boot_retry_machine()
        poll = machine.syms["fsx_tx_poll"] | 1
        busy_addrs = (0x607C02BD, 0x608AE2A1, 0x607C02BE)
        machine.mu.mem_write(busy_addrs[0], b"\x01")
        machine.time_us = 10_400_000
        machine.call_thumb(poll, count=50_000_000)
        for address in busy_addrs:
            machine.mu.mem_write(address, b"\x00")
        machine.mu.mem_write(0x607C02D4, b"\x00\x00\x00\x00")
        machine.time_us = 10_500_000
        machine.call_thumb(poll, count=50_000_000)
        machine.time_us = 10_800_000
        machine.call_thumb(poll, count=50_000_000)

        diag = machine.syms["g_bridge_diag"]
        hb_attempt, hb_ok, hb_busy, max_gap = (
            int.from_bytes(machine.mu.mem_read(diag + offset, 4), "little")
            for offset in (88, 92, 96, 108)
        )
        self.assertEqual(hb_attempt, 2)
        self.assertEqual(hb_busy, 1)
        self.assertGreaterEqual(hb_ok, 2)
        self.assertGreater(max_gap, 0, "successful heartbeat spacing must be tracked")

        # HB statistics alone must not open an I_BRIDGE_PATH window (FSX.LOG
        # write cadence stays as in v3.1.6i); they carry over to the next window.
        machine.call_thumb(machine.syms["tx_bridge_diag_flush_internal"] | 1, 1,
                           count=5_000_000)
        self._flush_retry_bridge_logs(machine)
        log = machine.vfs.get("FSX.LOG", b"").decode("utf-8", errors="replace")
        self.assertNotIn("I_BRIDGE_PATH", log)
        carried = int.from_bytes(machine.mu.mem_read(diag + 88, 4), "little")
        self.assertEqual(carried, 2, "HB attempts must carry over to the next bridge window")

        # On hardware MAIN status frames always arrive; one counted frame opens the window.
        self.assertEqual(int.from_bytes(machine.mu.mem_read(diag + 80, 4), "little"), 0)
        machine.mu.mem_write(diag + 80, (1).to_bytes(4, "little"))
        machine.call_thumb(machine.syms["tx_bridge_diag_flush_internal"] | 1, 1,
                           count=5_000_000)
        self._flush_retry_bridge_logs(machine)
        log = machine.vfs.get("FSX.LOG", b"").decode("utf-8", errors="replace")
        self.assertIn("I_BRIDGE_PATH", log)
        self.assertIn("main_hb=1", log)
        self.assertIn("hb_try=2", log)
        self.assertIn("hb_ok=", log)
        self.assertIn("hb_busy=1", log)
        self.assertIn("hb_gap_max_ms=", log)

    def test_17_unicorn_fsu_reply_timeout_has_distinct_drop_event(self) -> None:
        machine, attempts = self._boot_retry_machine()
        events = self._capture_reply_events(machine)
        credit_calls, credit_hook = self._capture_bridge_credit_calls(machine)
        self._inject_retry_hello(machine, 3)
        machine.mu.mem_write(0x607C02BD, b"\x01")
        for now_us in (20_000_000, 21_000_000, 22_000_000):
            self._poll_retry_host(machine, now_us)
        self.assertEqual(len(attempts), 3)
        self.assertEqual(len(self._stock_e9_events(machine)), 0)
        self.assertEqual(credit_calls, [(0x16, 3, 2)],
                         "the request credit must be queued once before reply timeout expiry")

        machine.mu.mem_write(0x607C02BD, b"\x00")
        self._poll_retry_host(machine, 22_100_000)
        self.assertEqual(len(attempts), 3, "expired replies must not submit after UART clears")
        self.assertEqual(credit_calls, [(0x16, 3, 2), (0x16, 3, 2)],
                         "only the idle window refill may follow an expired reply")
        machine.mu.hook_del(credit_hook)
        drops = [event for event in events if event[1] == "W_FSU_E9_DROP"]
        self.assertTrue(drops, f"missing distinct reply-drop event: {events}")
        self.assertIn("seq=3", drops[-1][2])
        self.assertIn("kind=128", drops[-1][2])
        self.assertIn("queued_ms=", drops[-1][2])
        self.assertIn("busy=3", drops[-1][2])
        self.assertIn("result=drop", drops[-1][2])
        self.assertIn("reason=timeout", drops[-1][2])
        self._flush_retry_bridge_logs(machine)
        log = machine.vfs.get("FSX.LOG", b"").decode("utf-8", errors="replace")
        self.assertIn("W_FSU_E9_DROP", log)
        self.assertIn("seq=3", log)

    def test_18_unicorn_host_gate_busy_nak_is_not_reply_drop(self) -> None:
        machine, attempts = self._boot_retry_machine()
        events = self._capture_reply_events(machine)
        machine.write_u32(machine.syms["fsx_v3_app_active"], 1)
        self._inject_retry_hello(machine, 4)
        self._poll_retry_host(machine, 30_000_000)
        machine.write_u32(machine.syms["fsx_v3_app_active"], 0)
        self._poll_retry_host(machine, 30_001_000)
        self.assertEqual(len(self._stock_e9_events(machine)), 1)
        response = fsu_proto.decode_inner(
            attempts[0][3:3 + struct.unpack_from("<H", attempts[0], 1)[0]])
        self.assertEqual((response.kind, response.status, response.seq),
                         (fsu_proto.Kind.NAK, fsu_proto.FsuStatus.BUSY, 4))
        self.assertTrue(any(event[1] == "I_FSU_E9_REPLY" and "seq=4" in event[2]
                            for event in events))
        self.assertFalse(any(event[1] == "W_FSU_E9_DROP" and "seq=4" in event[2]
                             for event in events),
                         "a host-gate BUSY NAK must not be labeled as an E9 TX drop")

    def test_19_unicorn_fsx_e8_opcodes_raw_and_stock_e8_ack(self) -> None:
        out = Path(os.environ.get("FSX_TEST_OUT", str(WORK / "out"))).resolve()
        payload, _info = unpack_sfl((out / "FTX-1_DISPLAY_V0110.SFL").read_bytes())
        mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A9)
        mu.mem_map(0x60000000, 0x00A00000, UC_PROT_ALL)
        mu.mem_map(0x60F00000, 0x00100000, UC_PROT_ALL)
        mu.mem_map(0xE8201000, 0x1000, UC_PROT_ALL)
        mu.mem_map(0xE8009000, 0x1000, UC_PROT_ALL)
        mu.mem_write(0x60400000, payload[:0x2E0000])

        queued: list[bytes] = []
        raw_hits: list[tuple[int, int]] = []
        timer_hits: list[int] = []
        retry_task_hits: list[int] = []
        ack_claim_hits: list[int] = []
        track_ack_claim = [False]

        def on_pool_alloc(uc, _address, _size, _user_data) -> None:
            uc.reg_write(UC_ARM_REG_R0, PROTO_TEST_OBJECT)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

        def on_queue_send(uc, _address, _size, _user_data) -> None:
            obj = uc.reg_read(UC_ARM_REG_R1)
            frame_len = struct.unpack("<H", uc.mem_read(obj + 6, 2))[0]
            queued.append(bytes(uc.mem_read(obj, min(8 + frame_len, 0x408))))
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

        def on_raw_checksum(uc, _address, _size, _user_data) -> None:
            raw_hits.append((uc.reg_read(UC_ARM_REG_R4), uc.reg_read(UC_ARM_REG_R5)))

        def on_ack_timer(uc, _address, _size, _user_data) -> None:
            timer_hits.append(uc.reg_read(UC_ARM_REG_R0))
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

        def on_retry_task(uc, _address, _size, _user_data) -> None:
            retry_task_hits.append(uc.reg_read(UC_ARM_REG_R0))
            uc.emu_stop()

        def on_ack_claim(uc, _address, _size, _user_data) -> None:
            if track_ack_claim[0]:
                ack_claim_hits.append(uc.reg_read(UC_ARM_REG_R0))
                uc.emu_stop()

        hooks = [
            mu.hook_add(UC_HOOK_CODE, on_pool_alloc,
                        begin=STOCK_UART_POOL_ALLOC, end=STOCK_UART_POOL_ALLOC),
            mu.hook_add(UC_HOOK_CODE, on_queue_send,
                        begin=STOCK_UART_TX_QUEUE, end=STOCK_UART_TX_QUEUE),
            mu.hook_add(UC_HOOK_CODE, on_raw_checksum,
                        begin=STOCK_RAW_CHECKSUM, end=STOCK_RAW_CHECKSUM),
            mu.hook_add(UC_HOOK_CODE, on_ack_timer,
                        begin=STOCK_ACK_TIMER, end=STOCK_ACK_TIMER),
            mu.hook_add(UC_HOOK_CODE, on_retry_task,
                        begin=STOCK_ACK_RETRY_TASK, end=STOCK_ACK_RETRY_TASK),
            mu.hook_add(UC_HOOK_CODE, on_ack_claim,
                        begin=STOCK_ACK_CLAIM_TX, end=STOCK_ACK_CLAIM_TX),
        ]

        def send(packet: bytes) -> bytes:
            mu.mem_write(PROTO_TEST_INPUT, packet)
            mu.mem_write(PROTO_TEST_OBJECT, b"\x00" * 0x408)
            mu.mem_write(0x607C02B8, b"\x00" * 0x40)
            mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
            mu.reg_write(UC_ARM_REG_SP, PROTO_TEST_STACK)
            mu.reg_write(UC_ARM_REG_LR, PROTO_TEST_STOP)
            mu.reg_write(UC_ARM_REG_R0, PROTO_TEST_INPUT)
            mu.reg_write(UC_ARM_REG_R1, len(packet))
            mu.emu_start(STOCK_PROTO_SEND, PROTO_TEST_STOP, count=1_000_000)
            if track_ack_claim[0] and ack_claim_hits:
                self.fail(f"FSX custom E8 opcode 0x{packet[1]:02x} must reach raw checksum")
            self.assertEqual(mu.reg_read(UC_ARM_REG_PC), PROTO_TEST_STOP,
                             f"stock sender stopped at {mu.reg_read(UC_ARM_REG_PC):#x}")
            self.assertTrue(queued, "stock sender did not submit a frame")
            return queued[-1]

        try:
            fsx_ops = (0x02, 0x16)
            for op in fsx_ops:
                packet = bytearray(_make_e8_pkt(op, b3=1, w4_7=0x11223344))
                packet[8] = sum(packet[:8]) & 0xFF
                raw_before = len(raw_hits)
                timer_before = len(timer_hits)
                retry_before = len(retry_task_hits)
                queued_before = len(queued)
                track_ack_claim[0] = True
                try:
                    frame_object = send(bytes(packet))
                finally:
                    track_ack_claim[0] = False
                frame_len = struct.unpack_from("<H", frame_object, 6)[0]
                frame = frame_object[8:8 + frame_len]
                self.assertEqual(len(raw_hits), raw_before + 1,
                                 f"FSX custom E8 opcode 0x{op:02x} must reach raw checksum")
                self.assertEqual(len(queued), queued_before + 1)
                self.assertEqual(frame_len, 10)
                self.assertEqual(frame[:9], bytes(packet))
                self.assertEqual(frame[9], sum(frame[:9]) & 0xFF)
                self.assertEqual(mu.mem_read(RETRY_ACTIVE, 1)[0], 0,
                                 f"FSX E8 opcode 0x{op:02x} set ACK-active")
                self.assertEqual(mu.mem_read(RETRY_COUNT, 1)[0], 0)
                self.assertEqual(len(timer_hits), timer_before,
                                 f"FSX E8 opcode 0x{op:02x} armed ACK timeout")
                self.assertEqual(len(retry_task_hits), retry_before,
                                 f"FSX E8 opcode 0x{op:02x} entered retry task")

            # TX/CW/CAT/setter FSX opcodes, unknown F8 opcodes and non-FSX E8 keep the
            # stock ACK transaction (and its retransmissions).
            for op, magic in ((0x00, 0xF8), (0x01, 0xF8), (0x07, 0xF8), (0x0B, 0xF8),
                              (0x0C, 0xF8), (0x15, 0xF8), (0x04, 0xF8), (0x16, 0x00)):
                packet = bytearray(_make_e8_pkt(op, b3=1, w4_7=0x11223344))
                packet[2] = magic
                packet[8] = sum(packet[:8]) & 0xFF
                raw_before = len(raw_hits)
                timer_before = len(timer_hits)
                frame_object = send(bytes(packet))
                frame_len = struct.unpack_from("<H", frame_object, 6)[0]
                frame = frame_object[8:8 + frame_len]
                self.assertEqual(len(raw_hits), raw_before)
                self.assertEqual(frame_len, 10)
                self.assertEqual(frame[9], sum(frame[:9]) & 0xFF)
                self.assertEqual(mu.mem_read(RETRY_ACTIVE, 1)[0], 1)
                self.assertEqual(len(timer_hits), timer_before + 1)

            packet = bytearray((0xE9, 0x0A, 0x01))
            packet.extend((index * 37 + 11) & 0xFF for index in range(266))
            raw_before = len(raw_hits)
            timer_before = len(timer_hits)
            frame_object = send(bytes(packet))
            frame_len = struct.unpack_from("<H", frame_object, 6)[0]
            frame = frame_object[8:8 + frame_len]
            self.assertEqual(len(raw_hits), raw_before + 1)
            self.assertEqual(frame_len, 270)
            self.assertEqual(frame[:269], bytes(packet))
            self.assertEqual(frame[269], sum(frame[:269]) & 0xFF)
            self.assertEqual(len(timer_hits), timer_before)
            self.assertEqual(len(retry_task_hits), 0)

            # Exercise the original TX task and ISR on the exact captured 270 B queue object.
            mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
            mu.reg_write(UC_ARM_REG_SP, PROTO_TEST_STACK)
            mu.reg_write(UC_ARM_REG_LR, PROTO_TEST_STOP)
            mu.reg_write(UC_ARM_REG_R0, 0)
            mu.emu_start(STOCK_TX_INIT, PROTO_TEST_STOP, count=1_000_000)
            self.assertEqual(mu.reg_read(UC_ARM_REG_PC), PROTO_TEST_STOP)
            self.assertEqual(struct.unpack("<I", mu.mem_read(STOCK_SIO_STATE + 0x2C, 4))[0],
                             STOCK_TX_RING)
            self.assertEqual(struct.unpack("<I", mu.mem_read(STOCK_SIO_STATE + 0x34, 4))[0],
                             STOCK_TX_END)
            mu.mem_write(STOCK_TASK_CONTEXT + 0x81A0, struct.pack("<I", 1))
            receive_calls = 0

            def on_kernel_call(uc, address, _size, _user_data) -> None:
                nonlocal receive_calls
                if address == STOCK_QUEUE_RECEIVE:
                    receive_calls += 1
                    if receive_calls == 1:
                        out_ptr = uc.reg_read(UC_ARM_REG_R1)
                        uc.mem_write(out_ptr, struct.pack("<I", PROTO_TEST_OBJECT))
                        uc.reg_write(UC_ARM_REG_R0, 0)
                        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                    else:
                        uc.emu_stop()
                elif address in (STOCK_EVENT_SIGNAL, STOCK_IRQ_SAVE):
                    uc.reg_write(UC_ARM_REG_R0, 0)
                    uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                elif address == STOCK_IRQ_RESTORE:
                    uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

            tx_task_hooks = [
                mu.hook_add(UC_HOOK_CODE, on_kernel_call, begin=address, end=address)
                for address in (STOCK_QUEUE_RECEIVE, STOCK_EVENT_SIGNAL,
                                STOCK_IRQ_SAVE, STOCK_IRQ_RESTORE)
            ]
            try:
                mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
                mu.reg_write(UC_ARM_REG_SP, PROTO_TEST_STACK)
                mu.reg_write(UC_ARM_REG_LR, PROTO_TEST_STOP)
                mu.reg_write(UC_ARM_REG_R0, STOCK_TASK_CONTEXT)
                mu.reg_write(UC_ARM_REG_R1, 0)
                mu.reg_write(UC_ARM_REG_R2, 0)
                mu.reg_write(UC_ARM_REG_R3, 0)
                mu.emu_start(STOCK_TX_TASK, PROTO_TEST_STOP, count=2_000_000)
            finally:
                for hook in tx_task_hooks:
                    mu.hook_del(hook)
            self.assertEqual(receive_calls, 2)
            self.assertEqual(struct.unpack("<H", mu.mem_read(STOCK_SIO_STATE + 0x20, 2))[0], 270)
            self.assertEqual(bytes(mu.mem_read(STOCK_TX_RING, 270)), frame)

            line = bytearray()
            fifo_count = 0

            def on_tdr_write(uc, _access, address, size, value, _user_data) -> None:
                nonlocal fifo_count
                if address == STOCK_UART_TDR:
                    self.assertEqual(size, 1)
                    line.append(value & 0xFF)
                    fifo_count += 1
                    uc.mem_write(STOCK_UART_FDR, struct.pack("<H", fifo_count << 8))

            tdr_hook = mu.hook_add(UC_HOOK_MEM_WRITE, on_tdr_write,
                                   begin=STOCK_UART_TDR, end=STOCK_UART_TDR)
            bursts = 0
            try:
                while struct.unpack("<H", mu.mem_read(STOCK_SIO_STATE + 0x20, 2))[0]:
                    bursts += 1
                    fifo_count = 0
                    mu.mem_write(STOCK_UART_SCR, struct.pack("<H", 0xA0))
                    mu.mem_write(STOCK_UART_FDR, b"\x00\x00")
                    mu.mem_write(STOCK_UART_BASE + 0x10, struct.pack("<H", 0x60))
                    mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
                    mu.reg_write(UC_ARM_REG_SP, PROTO_TEST_STACK)
                    mu.reg_write(UC_ARM_REG_LR, PROTO_TEST_STOP)
                    mu.emu_start(STOCK_TX_ISR, PROTO_TEST_STOP, count=100_000)
                    self.assertEqual(mu.reg_read(UC_ARM_REG_PC), PROTO_TEST_STOP)
                    self.assertLessEqual(bursts, 32, "stock TX ISR did not drain the bounded ring")
            finally:
                mu.hook_del(tdr_hook)
            self.assertEqual(bytes(line), frame)
            self.assertEqual(len(line), 270)
            self.assertEqual(sum(line[:-1]) & 0xFF, line[-1])
        finally:
            for hook in hooks:
                mu.hook_del(hook)

    def test_20_unicorn_bridge_busy_source_counts_keep_log_cadence(self) -> None:
        machine, _attempts = self._boot_retry_machine()
        poll = machine.syms["fsx_tx_poll"] | 1
        diag = machine.syms["g_bridge_diag"]
        sources = (
            (0x607C02BD, b"\x01", b"\x00"),
            (0x608AE2A1, b"\x01", b"\x00"),
            (0x607C02BE, b"\x01", b"\x00"),
            (0x607C02D4, b"\x01\x00\x00\x00", b"\x00\x00\x00\x00"),
        )
        for index, (address, busy, clear) in enumerate(sources):
            for other, _busy, zero in sources:
                machine.mu.mem_write(other, zero)
            machine.mu.mem_write(address, busy)
            machine.time_us = 10_400_000 + index * 400_000
            machine.call_thumb(poll, count=50_000_000)
            machine.mu.mem_write(address, clear)

        self.assertEqual(int.from_bytes(machine.mu.mem_read(diag + 88, 4), "little"), 4)
        self.assertEqual(int.from_bytes(machine.mu.mem_read(diag + 96, 4), "little"), 4)
        source_counts = tuple(
            int.from_bytes(machine.mu.mem_read(diag + offset, 4), "little")
            for offset in (112, 116, 120, 124)
        )
        self.assertEqual(source_counts, (1, 1, 1, 1))

        flush = machine.syms["tx_bridge_diag_path_flush_internal"] | 1
        machine.call_thumb(flush, 1, count=5_000_000)
        self._flush_retry_bridge_logs(machine)
        log = machine.vfs.get("FSX.LOG", b"").decode("utf-8", errors="replace")
        self.assertNotIn("I_BRIDGE_PATH", log,
                         "heartbeat-only counts must not open a new FSX.LOG window")
        carried = tuple(
            int.from_bytes(machine.mu.mem_read(diag + offset, 4), "little")
            for offset in (112, 116, 120, 124)
        )
        self.assertEqual(carried, (1, 1, 1, 1))

        machine.mu.mem_write(diag + 80, (1).to_bytes(4, "little"))
        machine.call_thumb(flush, 1, count=5_000_000)
        self._flush_retry_bridge_logs(machine)
        log = machine.vfs.get("FSX.LOG", b"").decode("utf-8", errors="replace")
        self.assertIn("I_BRIDGE_PATH", log)
        self.assertIn("I_BRIDGE_BUSY", log)
        self.assertIn("src=bd:1,a1:1,be:1,d4:1", log)
        self.assertIn("mask=0xF", log)
        path_lines = [line for line in log.splitlines() if "I_BRIDGE_PATH" in line]
        self.assertTrue(path_lines and all("hb_gap_max_ms=" in line for line in path_lines),
                        "I_BRIDGE_PATH must keep its last field (no detail truncation)")
        self.assertTrue(all("src=" not in line for line in path_lines),
                        "busy-source counters belong to I_BRIDGE_BUSY, not I_BRIDGE_PATH")


    def test_21_unicorn_window_two_credit_and_reply_backpressure(self) -> None:
        """Window 2 must hold two requests while the two-slot reply queue is blocked."""
        machine, _attempts = self._boot_retry_machine()
        send_raw_addr = machine.syms["tx_e9_send_raw"] & ~1

        def hold_e9_reply(uc, _address, _size, _user_data) -> None:
            uc.reg_write(UC_ARM_REG_R0, 1)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

        busy_hook = machine.mu.hook_add(
            UC_HOOK_CODE, hold_e9_reply, begin=send_raw_addr, end=send_raw_addr)
        for index, seq in enumerate((0x71, 0x72)):
            self._inject_retry_hello(machine, seq)
            self._poll_retry_host(machine, 40_000_000 + index * 100)

        tops = machine.syms["g_fsx_tx_host_ops"]
        bridge = machine.read_u32(tops + 104)
        self.assertEqual(tuple(machine.read_u32(bridge + offset) for offset in (0, 4, 8, 12)),
                         (2, 2, 2, 0), "two replies may wait in the bounded TX ring")
        credits = _bridge_credit_events(machine.sender_events)
        self.assertEqual(len(credits), 2, "each released RX slot must return one credit")
        self.assertTrue(all((packet, length) == (_make_e8_pkt(0x16, b3=3, w4_7=2), 9)
                            for packet, length in credits))

        self._inject_retry_hello(machine, 0x73)
        self._inject_retry_hello(machine, 0x74)
        self.assertEqual((machine.read_u32(bridge), machine.read_u32(bridge + 4)), (4, 2),
                         "the two freed credits may refill, but not exceed, the RX ring")
        self._poll_retry_host(machine, 40_000_300)
        self.assertEqual((machine.read_u32(bridge), machine.read_u32(bridge + 4)), (4, 2),
                         "a full reply queue must leave requests queued instead of dropping them")
        self.assertEqual(tuple(machine.read_u32(bridge + offset) for offset in (8, 12)), (2, 0))
        self.assertEqual(len(_bridge_credit_events(machine.sender_events)), 2,
                         "a blocked reply queue must not duplicate or prematurely return credits")

        machine.mu.hook_del(busy_hook)
        self._poll_retry_host(machine, 40_000_500)
        self._poll_retry_host(machine, 40_000_600)
        sent = self._stock_e9_events(machine)
        self.assertEqual(len(sent), 4, "both queued replies and both backpressured requests must finish")
        reply_seqs = []
        for data, _length in sent:
            payload_len = struct.unpack_from("<H", data, 1)[0]
            reply_seqs.append(fsu_proto.decode_inner(data[3:3 + payload_len]).seq)
        self.assertEqual(reply_seqs, [0x71, 0x72, 0x73, 0x74],
                         "reply order must match request order across queue backpressure")
        self.assertEqual(len(_bridge_credit_events(machine.sender_events)), 4,
                         "success after backpressure must not return a second credit")
        self.assertEqual(tuple(machine.read_u32(bridge + offset) for offset in (0, 4, 8, 12)),
                         (4, 4, 4, 4))

    @staticmethod
    def _model_stock_tx_gap(machine: R9Machine, clears: bool = True) -> None:
        """Model stock [0x607C02D4]: set to 3 per enqueue, counted down once per millisecond."""
        state = {"until": 0}

        def on_send(uc, _address, _size, _user_data) -> None:
            uc.mem_write(0x607C02D4, struct.pack("<I", 3))
            state["until"] = machine.time_us + 3_000

        def on_time(uc, _address, _size, _user_data) -> None:
            machine.time_us += 50
            if clears and machine.time_us >= state["until"]:
                uc.mem_write(0x607C02D4, struct.pack("<I", 0))

        machine.mu.hook_add(UC_HOOK_CODE, on_send, begin=0x60414A1C, end=0x60414A1C)
        machine.mu.hook_add(UC_HOOK_CODE, on_time, begin=0x6041669C, end=0x6041669C)

    def test_22_unicorn_reply_waits_out_stock_tx_gap_in_same_poll(self) -> None:
        """Credit then reply must leave in one poll although each enqueue arms a ~3 ms gap."""
        machine, _attempts = self._boot_retry_machine()
        machine.time_us = 50_000_000
        self._model_stock_tx_gap(machine)
        sent_before = len(machine.sender_events)
        for seq in (0x81, 0x82):
            self._inject_retry_hello(machine, seq)
        start = machine.time_us
        machine.call_thumb(machine.mod_syms["fsu_host_poll"] | 1, 0, 1, count=80_000_000)
        credit = _make_e8_pkt(0x16, b3=3, w4_7=2)
        kinds = ["credit" if data == credit else "reply" if data[:1] == b"\xE9" else "other"
                 for data, _length in machine.sender_events[sent_before:]]
        self.assertEqual(kinds, ["credit", "reply", "credit", "reply"],
                         "both window requests must finish in one poll, credit before reply")
        self.assertLess(machine.time_us - start, 20_000,
                        "gap waits must stay near 3 ms per frame")

    def test_23_unicorn_stuck_tx_gap_is_bounded_and_keeps_reply(self) -> None:
        machine, _attempts = self._boot_retry_machine()
        machine.time_us = 60_000_000
        self._inject_retry_hello(machine, 0x83)
        self._model_stock_tx_gap(machine, clears=False)
        sent_before = len(machine.sender_events)
        machine.mu.mem_write(0x607C02D4, struct.pack("<I", 3))
        machine.call_thumb(machine.mod_syms["fsu_host_poll"] | 1, 0, 1, count=80_000_000)
        self.assertEqual(machine.sender_events[sent_before:], [], "a gap that never clears must not be bypassed")
        self.assertLess(machine.time_us - 60_000_000, 40_000, "the gap wait must be bounded")
        machine.mu.mem_write(0x607C02D4, struct.pack("<I", 0))
        machine.call_thumb(machine.mod_syms["fsu_host_poll"] | 1, 0, 1, count=80_000_000)
        machine.mu.mem_write(0x607C02D4, struct.pack("<I", 0))
        machine.call_thumb(machine.mod_syms["fsu_host_poll"] | 1, 0, 1, count=80_000_000)
        self.assertEqual(len(self._stock_e9_events(machine)), 1,
                         "the queued reply must survive and be sent exactly once")

    def test_24_unicorn_idle_refills_credit_once_and_tracks_transfer(self) -> None:
        machine, _attempts = self._boot_retry_machine()
        active = machine.mod_syms["fsu_host_transfer_active"] | 1
        refill = _make_e8_pkt(0x16, b3=3, w4_7=2)
        self.assertEqual(machine.call_thumb(active) & 0xFFFFFFFF, 0)
        self._inject_retry_hello(machine, 0x84)
        self._poll_retry_host(machine, 70_000_000)
        self.assertEqual(machine.call_thumb(active) & 0xFFFFFFFF, 1)
        self._poll_retry_host(machine, 70_040_000)
        self.assertEqual(sum(data == refill for data, _ in machine.sender_events), 1,
                         "only the dequeue credit may be sent while requests keep arriving")
        for now_us in (70_070_000, 70_200_000, 70_600_000, 75_000_000):
            self._poll_retry_host(machine, now_us)
        self.assertEqual(machine.call_thumb(active) & 0xFFFFFFFF, 0)
        self.assertEqual(sum(data == refill for data, _ in machine.sender_events), 2,
                         "idle must refill MAIN credit exactly once per burst")
        shell = (HERE / "fsx_shell.c").read_text(encoding="utf-8")
        self.assertIn("fsu_host_transfer_active() != 0u ? 1 : 2", shell)

    def test_25_lost_credit_heals_on_next_request(self) -> None:
        """Dropping one CREDIT frame must not shrink the window past the next dequeue."""
        machine, _attempts = self._boot_retry_machine()
        mlib = self._compile_main_sim_so()
        mlib.sim_reset()
        mlib.sim_call_ctl(1, 2)
        inner = fsu_proto.encode_inner(fsu_proto.Frame(fsu_proto.Kind.HELLO, seq=1))
        payload = (ctypes.c_uint8 * len(inner)).from_buffer_copy(inner)
        for index in range(12):
            for _ in range(2):
                mlib.fxp_bridge_hri_z(payload, len(inner))
                mlib.fxp_bridge_service()
            self.assertEqual(mlib.sim_bridge_credit(), 0)
            start = len(machine.sender_events)
            for offset in range(2):
                self._inject_retry_hello(machine, 0x100 + index * 2 + offset)
            self._poll_retry_host(machine, 80_000_000 + index * 20_000)
            credits = _bridge_credit_events(machine.sender_events[start:])
            self.assertEqual(len(credits), 2)
            data, _length = credits[1]  # credits[0] is lost in MAIN's two-frame command ring
            mlib.sim_call_ctl(data[3], data[4])
            self.assertEqual(mlib.sim_bridge_credit(), 2,
                             "one surviving credit must restore the full window")

    def test_26_unicorn_heartbeats_are_spread_and_keep_their_period(self) -> None:
        machine, _attempts = self._boot_retry_machine()
        poll = machine.syms["fsx_tx_poll"] | 1
        kinds = {_make_e8_pkt(0x02, b3=2): "mode", _make_e8_pkt(0x02, b3=3, w4_7=1): "idle",
                 _make_e8_pkt(0x02, b3=3): "idle", _make_e8_pkt(0x16, b3=2): "bridge"}

        def run(start_us: int, step_us: int, steps: int) -> list[tuple[int, list[str]]]:
            sent = []
            for index in range(steps):
                machine.time_us = start_us + index * step_us
                before = len(machine.sender_events)
                machine.call_thumb(poll, count=5_000_000)
                names = [kinds[data] for data, _ in machine.sender_events[before:] if data in kinds]
                if names:
                    sent.append((machine.time_us, names))
            return sent

        run(90_000_000, 20_000, 30)
        spread = run(90_600_000, 20_000, 150)
        self.assertTrue(all(len(names) == 1 for _at, names in spread),
                        "periodic control packets must not leave in one burst")
        for kind in ("mode", "idle", "bridge"):
            times = [at for at, names in spread if kind in names]
            self.assertGreaterEqual(len(times), 6)
            self.assertLessEqual(max(b - a for a, b in zip(times, times[1:])), 500_000,
                                 f"{kind} heartbeat period must stay near 400 ms")
        slow = run(94_000_000, 450_000, 4)
        self.assertTrue(all(sorted(names) == ["bridge", "idle", "mode"] for _at, names in slow),
                        "rare polls must still refresh every MAIN timeout")


if __name__ == "__main__":
    unittest.main(verbosity=2)
