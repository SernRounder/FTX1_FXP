#!/usr/bin/env python3
"""Generate contract-compliant DMR sample test packages (v0.3 DMRREQ.BIN + DMRPK/<RUN>/*.PAK).

Generates SD layout under output dir (default ../out/apps/dmr_samples):
  FTX-1/DMRREQ.BIN
  FTX-1/DMRPK/<RUN>/<NAME>.PAK
  FTX-1/SUMS.TXT

Contains at least:
  - Positive 1: MSV2.PAK (2 records: MSV, MSV -> expected 2/2 PASS)
  - Positive 2: MSD2.PAK (2 records: MSD, BSV -> expected 2/2 PASS)
  - UNK case:   UNK3.PAK (3 records: MSV, MSD, UNK -> expected 3/3 PASS)
  - Neg ctrl 1: BADEXP.PAK (valid PAK with expected_pass=2/3, so one record-level FAIL is planned)
  - Neg ctrl 2: BADCRC.PAK (planned DMRREQ.BIN FNV32 mismatch; expected code 5 rejection)
"""
from __future__ import annotations

import argparse
import hashlib
import struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_OUT = HERE.parent / "out" / "apps" / "dmr_samples"
DEFAULT_RUN = "9A0D001"

MSV = 0x7F7D5DD57DFD
BSV = 0x755FD7DF75F7
MSD = 0xD5D7F77FD757
UNK = 0x0123456789AB
CLS = {"MSV": 0, "BSV": 1, "MSD": 2, "UNK": 3}
EXPECTED_ERROR_MAX = 5


def fnv1a32(data: bytes) -> int:
    h = 0x811C9DC5
    for b in data:
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def burst_for(center: int) -> bytes:
    """Embed 48-bit sync word into bits 108..155 of a 33-byte DMR normal burst."""
    if not 0 <= center < (1 << 48):
        raise ValueError(center)
    out = bytearray(33)
    for i in range(48):
        if (center >> (47 - i)) & 1:
            bit = 108 + i
            out[bit // 8] |= 1 << (7 - (bit % 8))
    return bytes(out)


def build_pak(records: list[tuple[int, str]], *, magic: bytes = b"DMRT",
              version: int = 1, count: int | None = None) -> bytes:
    if count is None:
        count = len(records)
    out = bytearray(magic + bytes((version, count)) + b"\x00\x00")
    for center, exp_name in records:
        out += burst_for(center) + bytes((CLS[exp_name], 0, 0))
    return bytes(out)


def validate_dmrreq(data: bytes) -> tuple[int, ...]:
    if len(data) < 20 or len(data) > 290 or data[:4] != b"DMRQ" or data[4] != 1:
        raise ValueError("Invalid DMRREQ header or length")
    count = data[5]
    if not 1 <= count <= 15 or len(data) != 20 + 18 * count:
        raise ValueError("Invalid DMRREQ entry count or length")
    if fnv1a32(data[20:]) != struct.unpack_from("<I", data, 16)[0]:
        raise ValueError("DMRREQ entry FNV32 mismatch")

    expected_errors = []
    for i in range(count):
        code = data[20 + i * 18 + 9]
        if code > EXPECTED_ERROR_MAX:
            raise ValueError(f"Invalid expected_error {code}; R10 accepts 0..{EXPECTED_ERROR_MAX}")
        expected_errors.append(code)
    return tuple(expected_errors)


def build_dmrreq(run_id: str, entries: list[dict]) -> bytes:
    if len(run_id) != 7 or any(c not in "0123456789ABCDEF" for c in run_id):
        raise ValueError(f"Invalid RUN ID (must be 7 uppercase hex): {run_id!r}")
    if not 1 <= len(entries) <= 15:
        raise ValueError(f"Entry count must be 1..15, got {len(entries)}")

    body = bytearray()
    for e in entries:
        expected_error = e["expected_error"]
        records = e["records"]
        expected_pass = e["expected_pass"]
        if type(expected_error) is not int or not 0 <= expected_error <= EXPECTED_ERROR_MAX:
            raise ValueError(f"expected_error must be 0..{EXPECTED_ERROR_MAX}: {expected_error!r}")
        if type(records) is not int or not 1 <= records <= 5:
            raise ValueError(f"records must be 1..5: {records!r}")
        if type(expected_pass) is not int or not 0 <= expected_pass <= records:
            raise ValueError(f"expected_pass must be 0..records: {expected_pass!r}")
        name_b = e["name"].encode("ascii")
        if not 1 <= len(name_b) <= 6:
            raise ValueError(f"Invalid name: {e['name']!r}")
        rec = bytearray(18)
        rec[0:6] = name_b.ljust(6, b"\x00")
        rec[6] = 0x20
        rec[7] = 0
        rec[8] = records
        rec[9] = expected_error
        rec[10] = expected_pass
        struct.pack_into("<H", rec, 11, e["size"])
        struct.pack_into("<I", rec, 13, e["fnv32"])
        rec[17] = 0
        body += rec

    hdr = bytearray(20)
    hdr[0:4] = b"DMRQ"
    hdr[4] = 1
    hdr[5] = len(entries)
    hdr[6] = 0
    hdr[7:14] = run_id.encode("ascii")
    hdr[14] = 0
    hdr[15] = 0
    struct.pack_into("<I", hdr, 16, fnv1a32(bytes(body)))
    result = bytes(hdr) + bytes(body)
    validate_dmrreq(result)
    return result


def generate_samples(out_dir: Path, run_id: str = DEFAULT_RUN,
                     positive_only: bool = False) -> dict[str, object]:
    ftx_dir = out_dir / "FTX-1"
    run_dir = ftx_dir / "DMRPK" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    specs = [
        {
            "name": "MSV2",
            "kind": "positive",
            "data": build_pak([(MSV, "MSV"), (MSV, "MSV")]),
            "records": 2,
            "expected_error": 0,
            "expected_pass": 2,
            "corrupt_req_fnv": False,
            "note": "Positive 1: 2x MSV -> 2/2 PASS",
        },
        {
            "name": "MSD2",
            "kind": "positive",
            "data": build_pak([(MSD, "MSD"), (BSV, "BSV")]),
            "records": 2,
            "expected_error": 0,
            "expected_pass": 2,
            "corrupt_req_fnv": False,
            "note": "Positive 2: MSD + BSV -> 2/2 PASS",
        },
        {
            "name": "UNK3",
            "kind": "unk",
            "data": build_pak([(MSV, "MSV"), (MSD, "MSD"), (UNK, "UNK")]),
            "records": 3,
            "expected_error": 0,
            "expected_pass": 3,
            "corrupt_req_fnv": False,
            "note": "UNK case: MSV + MSD + UNK -> 3/3 PASS",
        },
    ]
    if not positive_only:
        specs.extend([
            {
                "name": "BADEXP",
                "kind": "negative_expect",
                "data": build_pak([(MSV, "MSV"), (MSD, "MSV"), (UNK, "UNK")]),
                "records": 3,
                "expected_error": 0,
                "expected_pass": 2,
                "corrupt_req_fnv": False,
                "note": "Planned row-level FAIL: expected_pass=2 and derived expected_fail=1; expected_error=0 because the PAK structure is valid.",
            },
            {
                "name": "BADCRC",
                "kind": "negative_crc",
                "data": build_pak([(MSV, "MSV"), (MSD, "MSD")]),
                "records": 2,
                "expected_error": 5,
                "expected_pass": 0,
                "corrupt_req_fnv": True,
                "note": "Negative control 2: planned FNV32 mismatch -> code 5 expected rejection",
            },
        ])

    entries = []
    sums = []
    manifest_pkgs = []
    for sp in specs:
        pak_path = run_dir / f"{sp['name']}.PAK"
        pak_bytes = sp["data"]
        pak_path.write_bytes(pak_bytes)
        actual_fnv = fnv1a32(pak_bytes)
        req_fnv = (actual_fnv ^ 0xFFFFFFFF) if sp["corrupt_req_fnv"] else actual_fnv
        entries.append({
            "name": sp["name"],
            "records": sp["records"],
            "expected_error": sp["expected_error"],
            "expected_pass": sp["expected_pass"],
            "size": len(pak_bytes),
            "fnv32": req_fnv,
        })
        sha = hashlib.sha256(pak_bytes).hexdigest()
        sums.append(f"{sha}  FTX-1/DMRPK/{run_id}/{sp['name']}.PAK")
        manifest_pkgs.append({
            "name": sp["name"],
            "kind": sp["kind"],
            "records": sp["records"],
            "expected_error": sp["expected_error"],
            "expected_pass": sp["expected_pass"],
            "expected_fail": sp["records"] - sp["expected_pass"],
            "bytes": len(pak_bytes),
            "sha256": sha,
            "actual_fnv32": f"{actual_fnv:08X}",
            "request_fnv32": f"{req_fnv:08X}",
            "note": sp["note"],
        })

    req_bytes = build_dmrreq(run_id, entries)
    req_path = ftx_dir / "DMRREQ.BIN"
    req_path.write_bytes(req_bytes)
    req_sha = hashlib.sha256(req_bytes).hexdigest()
    sums.insert(0, f"{req_sha}  FTX-1/DMRREQ.BIN")
    (ftx_dir / "SUMS.TXT").write_text("\n".join(sums) + "\n", encoding="ascii")

    return {
        "out_dir": str(out_dir),
        "run_id": run_id,
        "req_bytes": len(req_bytes),
        "req_sha256": req_sha,
        "packages": manifest_pkgs,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate DMRDIAG sample SD packages")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--run", default=DEFAULT_RUN)
    args = ap.parse_args(argv)
    meta = generate_samples(args.out, args.run, positive_only=False)
    print(f"Generated DMR samples RUN={meta['run_id']} DMRREQ.BIN={meta['req_bytes']} B sha256={meta['req_sha256'][:16]}...")
    for p in meta["packages"]:
        print(f"  {p['name']:6s} ({p['kind']:15s}) {p['bytes']:3d} B  fnv={p['actual_fnv32']} req_fnv={p['request_fnv32']}  {p['note']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
