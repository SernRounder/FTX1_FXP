#!/usr/bin/env python3
"""Verify Batch 1 #2: FB2 pool narrowed to 626,560 B and [0x60217000, 0x60232800) never allocated."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "impl"))

from test_fsx_r9 import R9Machine  # noqa: E402

FB2_POOL_ADDR = 0x6017E080
DMA_GUARD_START = 0x60217000
DMA_GUARD_END = 0x60232800
EXPECTED_FB2_POOL_BYTES = 626560


def main() -> None:
    m = R9Machine(skip_splash=True)
    m.run_from_root_hook(max_ticks=8)
    # Mark swap_ready=1 so framebuffer pool (FB1/FB4/FB2) is active in pool_reset()
    m.write_u32(m.syms["fsx"] + 0x10C, 1)  # fsx.swap_ready = 1
    m.write_u32(m.syms["fsx"] + 0x124, 1)  # fsx.in_plugin = 1
    m.call_thumb(m.syms["pool_reset"])

    # 1. Inspect pool_segs[4] (FB2 segment)
    # struct pool_seg_t: base(u32), size(u32), used(u32), active(u32) = 16 B each
    seg4 = m.syms["pool_segs"] + 4 * 16
    base, size, used, active = struct.unpack("<4I", m.mu.mem_read(seg4, 16))
    assert (base, size, active) == (FB2_POOL_ADDR, EXPECTED_FB2_POOL_BYTES, 1), (
        f"pool_segs[4] mismatch: base={base:#x}, size={size}, active={active}"
    )
    assert base + size == DMA_GUARD_START

    # 2. Check api_mem_regions
    out = 0x607E2000
    m.mu.mem_write(out, b"\x00" * (8 * 12))
    cnt = m.call_thumb(m.syms["api_mem_regions"], out, 8)
    regions = [struct.unpack("<3I", m.mu.mem_read(out + i * 12, 12)) for i in range(cnt)]
    for r_base, r_size, _flags in regions:
        r_end = r_base + r_size
        assert not (r_base < DMA_GUARD_END and r_end > DMA_GUARD_START), (
            f"api_mem_regions exposed forbidden DMA region [{r_base:#x}, {r_end:#x})"
        )
    assert any(b == FB2_POOL_ADDR and s == EXPECTED_FB2_POOL_BYTES for b, s, _ in regions), (
        f"Expected FB2 safe region ({FB2_POOL_ADDR:#x}, {EXPECTED_FB2_POOL_BYTES}) missing: {regions}"
    )

    # 3. Exhaustively allocate 4 KiB blocks and ensure none overlap [0x60217000, 0x60232800)
    allocs = []
    while True:
        p = m.call_thumb(m.syms["api_pool_alloc"], 4096, 4)
        if p == 0:
            break
        allocs.append(p)
        assert not (p < DMA_GUARD_END and (p + 4096) > DMA_GUARD_START), (
            f"api_pool_alloc returned forbidden DMA address {p:#x}"
        )
    fb2_allocs = [p for p in allocs if FB2_POOL_ADDR <= p < DMA_GUARD_START]
    assert len(fb2_allocs) == EXPECTED_FB2_POOL_BYTES // 4096, (
        f"Unexpected FB2 4 KiB block count: {len(fb2_allocs)}"
    )
    print(f"PASS verify_02_fb2_bounds: FB2 pool={base:#x}+{size} B (ends {base+size:#x}), "
          f"4KiB blocks in FB2={len(fb2_allocs)}, DMA guard untouched")


if __name__ == "__main__":
    main()
