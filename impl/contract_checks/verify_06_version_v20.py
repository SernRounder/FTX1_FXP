#!/usr/bin/env python3
"""Verify V3.1 platform version while retaining the v3.0 ABI floor."""
from __future__ import annotations

import gc
import json
import re
import os
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ.get("FSX_TEST_OUT", str(ROOT / "out"))).resolve()
sys.path.insert(0, str(ROOT / "impl"))
sys.path.insert(0, str(ROOT / "apps"))

from test_fsx_r9 import R9Machine, unpack_sfl  # noqa: E402
from test_v3_runtime import HEADER_ADDR, V3RuntimeTests  # noqa: E402


def main() -> None:
    fmt = (ROOT / "impl" / "fsx_v3_format.h").read_text(encoding="utf-8")
    api = (ROOT / "apps" / "fsx_v3_api.h").read_text(encoding="utf-8")
    assert "0x0003010Au" in fmt and "0x00140000u" not in fmt and "0x000E0001u" not in fmt
    assert "0x0003010Au" in api and "0x00140000u" not in api and "0x000E0001u" not in api

    # App developers build with the SDK copies; a stale one rejects the current platform.
    for path, needle in (("sdk/include/fsx_v3_api.h", "0x0003010Au"),
                         ("sdk/impl/fsx_v3_format.h", "0x0003010Au"),
                         ("sdk/tools/fsx_v3_pack.py", "PLATFORM_VERSION = 0x0003010A")):
        assert needle in (ROOT / path).read_text(encoding="utf-8"), f"{path} has a stale platform version"

    import fsx_v3_pack as pack
    assert pack.PLATFORM_VERSION == 0x0003010A, f"Unexpected pack.PLATFORM_VERSION: {pack.PLATFORM_VERSION:#x}"

    for lang_file in ("about_zh.txt", "about_en.txt"):
        txt = (ROOT / "apps" / "about" / lang_file).read_text(encoding="utf-8")
        assert txt.splitlines()[0] == "FSX v3", f"{lang_file} header is not FSX v3: {txt.splitlines()[0]!r}"
        assert "v2.0" not in txt, f"{lang_file} still contains v2.0"
        # The first line shows the version at run time; a literal one here goes stale.
        assert not re.search(r"v3\.\d", txt), f"{lang_file} must not hard-code a platform version"

    manifest = json.loads((OUT / "FSX-R9-manifest.json").read_text(encoding="utf-8"))
    assert manifest["variant"] == "FSX-v3.1.10a-ZH", f"Unexpected variant: {manifest['variant']}"
    assert "v2.0" not in manifest["variant"] and "R13c" not in manifest["variant"]
    build_id = (OUT / "SD" / "FTX-1" / "APP" / "UI" / "BUILD.ID").read_text(encoding="ascii")
    assert build_id.splitlines()[0] == manifest["output"]["sfl_sha256"]
    assert "FSX-v3.1.10a-ZH" in build_id and "v2.0" not in build_id

    en_manifest_path = OUT / "en" / "FSX-R9-manifest.json"
    assert en_manifest_path.is_file(), f"Missing EN manifest: {en_manifest_path}"
    en_manifest = json.loads(en_manifest_path.read_text(encoding="utf-8"))
    assert en_manifest["variant"] == "FSX-v3.1.10a-EN", f"Unexpected EN variant: {en_manifest['variant']}"
    en_build_id = (OUT / "en" / "SD" / "FTX-1" / "APP" / "UI" / "BUILD.ID").read_text(encoding="ascii")
    assert en_build_id.splitlines()[0] == en_manifest["output"]["sfl_sha256"]
    assert "FSX-v3.1.10a-EN" in en_build_id and "v2.0" not in en_build_id

    # The Chinese boot screen draws its version from a bitmap, so compare pixels, not text.
    import startup_caption
    version = startup_caption.firmware_version(ROOT / "impl" / "fsx_shell.c")
    assert manifest["variant"] == f"FSX-{version}-ZH", "About and BUILD.ID versions differ"
    payload, info = unpack_sfl((OUT / "FTX-1_DISPLAY_V0110.SFL").read_bytes())
    assert info["crc_matches"]
    shown = startup_caption.decode_caption(payload)
    assert shown == startup_caption.render_runs(payload, version), "Boot screen shows another version"
    assert shown != startup_caption.render_runs(payload, "v2.0-dev"), "Caption comparison is not selective"
    en_payload, en_info = unpack_sfl((OUT / "en" / "FTX-1_DISPLAY_V0110.SFL").read_bytes())
    assert en_info["crc_matches"]
    english = startup_caption.english_bitmap(payload, version)[2]
    assert en_payload.count(english) == 1 and english not in payload, "English boot caption is missing"
    assert startup_caption.english_bitmap(payload, "v2.0-dev")[2] not in en_payload

    # Check compiled About screen & ELF/module strings
    elf_bytes = (OUT / "fsx-r9.elf").read_bytes()
    mod_bytes = (OUT / "SD" / "FTX-1" / "APP" / "UI" / "FSX.ftx1sys").read_bytes()
    assert b"FSX v3.1.10a" in mod_bytes
    for stale in (b"FSX v2.0", b"v2.0\x00", b"FSX R13c", b"R13c\x00"):
        assert stale not in elf_bytes and stale not in mod_bytes, f"Stale version bytes {stale!r} present"

    # Check v3 runtime sys.platform_version() & ctx.platform_version == 0x0003010A
    t = V3RuntimeTests()
    t.setUpClass()
    import subprocess
    tmp = Path(os.environ.get("FSX_TASK_TMPDIR", str(ROOT / "tmp"))) / "verify-b1" / "ver_app"
    tmp.mkdir(parents=True, exist_ok=True)
    src = tmp / "ver.c"
    obj = tmp / "ver.o"
    elf = tmp / "ver.elf"
    src.write_text(
        '#include "fsx_v3_api.h"\n'
        'int app_main(const fsx_v3_ctx *k) {\n'
        '  if (k->platform_version != 0x0003010Au) return -1;\n'
        '  if (k->sys.platform_version() != 0x0003010Au) return -2;\n'
        '  return 30;\n'
        '}\n',
        encoding="ascii",
    )
    subprocess.run([
        "clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
        "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-Os", "-ffreestanding",
        "-fno-builtin", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
        "-I", str(ROOT / "apps"), "-c", str(src), "-o", str(obj),
    ], check=True)
    subprocess.run([
        "ld.lld", "-T", str(ROOT / "impl" / "demo_v3.ld"), "--gc-sections",
        "--no-undefined", str(obj), "-o", str(elf),
    ], check=True)
    code, _load, entry, bss, thumb = pack.extract_flat_elf(
        elf, "__v3_app_start", "__v3_app_load_end", "__v3_bss_start",
        "__v3_bss_end", "app_main", (".text", ".rodata", ".data"),
    )
    mu, _st = t._machine(code, bss, entry | int(thumb), with_rom=True)
    rc = t._run_module(mu)
    assert rc == 30, f"Platform version check in v3 app returned {rc}"

    # 3.0.x apps (including v3.0.1 min_platform 0x00030001) remain loadable; future versions reject.
    for min_ver, expected_rc in ((0x00020000, 30), (0x00030000, 30), (0x00030001, 30),
                                 (0x00030103, 30), (0x00030104, 30),
                                 (0x00030106, 30), (0x00030107, 30), (0x00030108, 30), (0x00030109, 30), (0x0003010A, 30), (0x0003010B, 0xFFFFFFFF),
                                 (0x000E0001, 0xFFFFFFFF), (0x00140000, 0xFFFFFFFF)):
        mu_v, _ = t._machine(code, bss, entry | int(thumb), with_rom=True)
        hdr = bytearray(mu_v.mem_read(HEADER_ADDR, pack.APP_HEADER_BYTES))
        struct.pack_into("<I", hdr, 24, min_ver)
        struct.pack_into("<I", hdr, 64, 0)
        struct.pack_into("<I", hdr, 64, zlib.crc32(hdr) & 0xFFFFFFFF)
        mu_v.mem_write(HEADER_ADDR, bytes(hdr))
        rc_v = t._run_module(mu_v)
        assert rc_v == expected_rc, f"min_platform_version={min_ver:#x} returned {rc_v:#x}, expected {expected_rc:#x}"
        # Each emulator reserves about 1 GiB of address space, and its hooks form cycles.
        del mu_v
        gc.collect()

    print("PASS verify_06_version_v20: FSX v3.1.10a / 0x0003010A verified; v3.0 through v3.1.9 minimums remain accepted")


if __name__ == "__main__":
    main()
