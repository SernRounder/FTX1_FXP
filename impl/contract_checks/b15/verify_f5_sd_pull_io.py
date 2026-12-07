#!/usr/bin/env python3
"""Verify Batch 1.5 F5: fs.read/write return FSX_V3_E_IO after SD card removal, while normal EOF returns OK+0."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "impl"))

from test_fsx_r9 import FAT_MOUNT_FLAGS, R9Machine  # noqa: E402
from test_v3_desktop_apps import _build_inline_v3_pkg  # noqa: E402
from v3_test_support import run_r9_desktop_lifecycle  # noqa: E402


def main() -> None:
    read_pkg = _build_inline_v3_pkg(
        ROOT / "tmp" / "verify-b15" / "f5_read_app",
        "f5_read_probe",
        '#include "fsx_v3_api.h"\n'
        'int app_main(const fsx_v3_ctx *k) {\n'
        '  if (!k || !k->fs.open || !k->fs.read || !k->fs.close ||\n'
        '      !k->fs.mounted || !k->time.delay_ticks || !k->sys.fs_last_error)\n'
        '    return -1;\n'
        '  fsx_v3_file_t rf = k->fs.open("I:\\\\FTX-1\\\\APP\\\\F5IN.BIN", "rb");\n'
        '  if (!rf) return -2;\n'
        '  uint8_t buf[8]; uint32_t got1 = 99, got_eof = 99;\n'
        '  int32_t rc_read_ok = k->fs.read(rf, buf, 4, &got1);\n'
        '  int32_t rc_eof_ok = k->fs.read(rf, buf, 4, &got_eof);\n'
        '  for (uint32_t i = 0; i < 16 && k->fs.mounted(); ++i)\n'
        '    k->time.delay_ticks(1);\n'
        '  uint32_t got_pull = 99;\n'
        '  int32_t rc_read_pull = k->fs.read(rf, buf, 4, &got_pull);\n'
        '  int32_t err_after_read = k->sys.fs_last_error();\n'
        '  volatile int32_t *out = (volatile int32_t *)0x609F8000u;\n'
        '  out[0] = rc_read_ok; out[1] = (int32_t)got1;\n'
        '  out[2] = rc_eof_ok; out[3] = (int32_t)got_eof;\n'
        '  out[4] = rc_read_pull; out[5] = (int32_t)got_pull; out[6] = err_after_read;\n'
        '  k->fs.close(rf);\n'
        '  return 0;\n'
        '}\n',
        name_zh="F5读探针", name_en="F5 read probe",
        summary_zh="F5拔卡读E_IO校验", summary_en="F5 read E_IO on SD pull",
    )

    write_pkg = _build_inline_v3_pkg(
        ROOT / "tmp" / "verify-b15" / "f5_write_app",
        "f5_write_probe",
        '#include "fsx_v3_api.h"\n'
        'int app_main(const fsx_v3_ctx *k) {\n'
        '  if (!k || !k->fs.open || !k->fs.write || !k->fs.close ||\n'
        '      !k->fs.mounted || !k->time.delay_ticks || !k->sys.fs_last_error)\n'
        '    return -1;\n'
        '  fsx_v3_file_t wf = k->fs.open("I:\\\\FTX-1\\\\APP\\\\F5OUT.BIN", "wb");\n'
        '  if (!wf) return -2;\n'
        '  uint32_t wr1 = 99;\n'
        '  int32_t rc_wr_ok = k->fs.write(wf, "ABCD", 4, &wr1);\n'
        '  for (uint32_t i = 0; i < 16 && k->fs.mounted(); ++i)\n'
        '    k->time.delay_ticks(1);\n'
        '  uint32_t wr_pull = 99;\n'
        '  int32_t rc_wr_pull = k->fs.write(wf, "EFGH", 4, &wr_pull);\n'
        '  int32_t err_after_wr = k->sys.fs_last_error();\n'
        '  volatile int32_t *out = (volatile int32_t *)0x609F8000u;\n'
        '  out[0] = rc_wr_ok; out[1] = (int32_t)wr1;\n'
        '  out[2] = rc_wr_pull; out[3] = (int32_t)wr_pull; out[4] = err_after_wr;\n'
        '  k->fs.close(wf);\n'
        '  return 0;\n'
        '}\n',
        name_zh="F5写探针", name_en="F5 write probe",
        summary_zh="F5拔卡写E_IO校验", summary_en="F5 write E_IO on SD pull",
    )

    def make_pull_cb():
        pulled = {"v": False}
        def _cb(mach, cnt):
            if mach.read_u32(mach.syms["fsx"] + 0x124) and not pulled["v"] and cnt >= 2:
                mach.write_u32(FAT_MOUNT_FLAGS, 0)
                pulled["v"] = True
        return pulled, _cb

    # 1. Read + EOF + SD pull read
    m1 = R9Machine(skip_splash=True)
    m1.vfs["F5IN.BIN"] = b"1234"
    pulled1, cb1 = make_pull_cb()
    st1 = run_r9_desktop_lifecycle(m1, read_pkg, "F5RD.FXA", back_after_ticks=12, on_delay_extra=cb1)
    assert pulled1["v"] and st1["started"]
    r1 = struct.unpack("<7i", m1.mu.mem_read(0x609F8000, 28))
    assert r1[0] == 0 and r1[1] == 4, f"Initial read failed: {r1}"
    assert r1[2] == 0 and r1[3] == 0, f"Mounted EOF must return (FSX_V3_OK, 0): {r1}"
    assert r1[4] == -7 and r1[5] == 0 and r1[6] == -7, f"Pull read must return (E_IO, 0): {r1}"

    # 2. Write + SD pull write
    m2 = R9Machine(skip_splash=True)
    pulled2, cb2 = make_pull_cb()
    st2 = run_r9_desktop_lifecycle(m2, write_pkg, "F5WR.FXA", back_after_ticks=12, on_delay_extra=cb2)
    assert pulled2["v"] and st2["started"]
    r2 = struct.unpack("<5i", m2.mu.mem_read(0x609F8000, 20))
    assert r2[0] == 0 and r2[1] == 4, f"Initial write failed: {r2}"
    assert r2[2] == -7 and r2[3] == 0 and r2[4] == -7, f"Pull write must return (E_IO, 0): {r2}"
    assert m2.vfs.get("F5OUT.BIN") == b"ABCD", f"Unexpected F5OUT.BIN after pull: {m2.vfs.get('F5OUT.BIN')!r}"

    print(f"PASS verify_f5_sd_pull_io: read={r1}, write={r2}")


if __name__ == "__main__":
    main()
