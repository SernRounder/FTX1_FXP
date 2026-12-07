"""Minimal v3 applications that probe individual platform contract clauses."""
from __future__ import annotations

import unittest
import struct
from pathlib import Path

from test_fsx_r9 import FAT_MOUNT_FLAGS, R9Machine
from test_v3_desktop_apps import _build_inline_v3_pkg
from v3_test_support import run_r9_desktop_lifecycle
from elf32 import Elf32

ROOT = Path(__file__).resolve().parents[1]


class ContractProbeTests(unittest.TestCase):
    def test_contract_R2_four_task_capacity_and_reuse_after_exit(self) -> None:
        """contract_R2: the task signature fixture enables four slots and exit reclaims them."""
        package = _build_inline_v3_pkg(
            ROOT / "tmp" / "contract-R2", "task_capacity",
            '#include "fsx_v3_api.h"\n'
            'static void worker(void *arg) { (void)arg; }\n'
            'int app_main(const fsx_v3_ctx *k) {\n'
            '  if (!k || !k->rtos.task_create || !k->mem.regions || !k->mem.lease ||\n'
            '      !k->fs.open || !k->fs.write || !k->fs.close) return -1;\n'
            '  fsx_v3_mem_region_t regs[8]; fsx_v3_mem_lease_t lease;\n'
            '  uint32_t n = k->mem.regions(regs, 8); int32_t lrc = FSX_V3_E_UNSUPPORTED;\n'
            '  for (uint32_t i = 0; i < n && i < 8; ++i)\n'
            '    if ((regs[i].flags & FSX_V3_MEM_WRITE) && !(regs[i].flags & FSX_V3_MEM_FRAMEBUFFER)) {\n'
            '      lrc = k->mem.lease(i, 5u * 4096u, 8, &lease);\n'
            '      if (lrc == FSX_V3_OK) break;\n'
            '    }\n'
            '  if (lrc != FSX_V3_OK) return -2;\n'
            '  fsx_v3_task_t tasks[5]; int32_t rc[5];\n'
            '  for (uint32_t i = 0; i < 5; ++i)\n'
            '    rc[i] = k->rtos.task_create(worker, 0, (uint8_t *)lease.base + i * 4096u,\n'
            '                                 4096u, 8u, "r2-probe", &tasks[i]);\n'
            '  uint32_t out[6] = {(uint32_t)rc[0], (uint32_t)rc[1], (uint32_t)rc[2],\n'
            '                     (uint32_t)rc[3], (uint32_t)rc[4], tasks[0] != 0u};\n'
            '  k->mem.release(lease.token);\n'
            '  fsx_v3_file_t f = k->fs.open("I:\\\\FTX-1\\\\APP\\\\R2RES.BIN", "wb");\n'
            '  if (!f) return -3; uint32_t written = 0;\n'
            '  int32_t wr = k->fs.write(f, out, sizeof(out), &written); k->fs.close(f);\n'
            '  if (wr != FSX_V3_OK || written != sizeof(out)) return -4;\n'
            '  return 0;\n'
            '}\n',
            name_zh="R2任务容量探针", name_en="R2 task capacity probe",
            summary_zh="检查四个任务槽及退出回收", summary_en="Check task slots and exit reclaim",
        )
        class TaskCompletionMachine(R9Machine):
            simulate_task_completion = True

        machine = TaskCompletionMachine(skip_splash=True)
        state = run_r9_desktop_lifecycle(machine, package, "R2PROBE.FXA", back_after_ticks=4)
        self.assertTrue(state["started"], "probe did not start")
        self.assertTrue(state["returned"], "platform did not return")
        results = machine.vfs.get("R2RES.BIN", b"")
        self.assertEqual(len(results), 24, f"missing task result {results!r}")
        *task_rcs, first_handle_nonzero = struct.unpack("<6I", results)
        self.assertEqual(task_rcs[:4], [0, 0, 0, 0], "all four tasks must be created")
        self.assertEqual(task_rcs[4], -3 & 0xFFFFFFFF,
                         "the fifth concurrent task must return FSX_V3_E_FULL")
        self.assertEqual(first_handle_nonzero, 1)
        module_elf = ROOT / "tmp" / "build-zh" / "fsx_v3_module.elf"
        task_slots = Elf32(module_elf).symbols()["g_tasks"]
        for slot in range(4):
            self.assertEqual(machine.read_u32(task_slots + slot * 568 + 4), 0,
                             f"task slot {slot} must be reclaimed after app exit")

    def _unsafe_pointer_probe(self, clause: str, call_expression: str) -> None:
        task_helper = ('static void probe_task(void *arg) { (void)arg; }\n'
                       if "probe_task" in call_expression else "")
        package = _build_inline_v3_pkg(
            ROOT / "tmp" / f"contract-{clause}", f"unsafe_{clause.lower()}",
            '#include "fsx_v3_api.h"\n'
            + task_helper
            + 'int app_main(const fsx_v3_ctx *k) {\n'
            f'  {call_expression}\n'
            '  fsx_v3_file_t f = k->fs.open("I:\\\\FTX-1\\\\APP\\\\UNSAFE.TXT", "wb");\n'
            '  if (!f) return -1; unsigned written = 0; const char s[] = "REACHED";\n'
            '  int32_t rc = k->fs.write(f, s, sizeof(s) - 1, &written); k->fs.close(f);\n'
            '  if (rc != FSX_V3_OK || written != sizeof(s) - 1) return -2;\n'
            '  while (!k->sys.exit_requested()) k->time.delay_ticks(1); return 0;\n'
            '}\n',
            name_zh=f"{clause} 指针探针", name_en=f"{clause} pointer probe",
            summary_zh="隔离测试非法系统指针", summary_en="Isolate invalid system pointer",
        )
        machine = R9Machine(skip_splash=True)
        try:
            state = run_r9_desktop_lifecycle(machine, package, f"{clause}.FXA", back_after_ticks=6)
        except Exception as exc:
            self.fail(f"contract_{clause}: emulator trapped unsafe pointer as expected: {exc!r}")
        self.assertTrue(state["started"], f"contract_{clause}: probe app did not start")
        self.assertNotIn("UNSAFE.TXT", machine.vfs,
                         f"contract_{clause}: unsafe pointer call returned instead of being rejected")

    def test_contract_F1_sd_removed_during_app_returns_to_desktop(self) -> None:
        """contract_F1: card removal while running must not strand FSX in the app."""
        package = _build_inline_v3_pkg(
            ROOT / "tmp" / "contract-F1", "sd_removed",
            '#include "fsx_v3_api.h"\n'
            'int app_main(const fsx_v3_ctx *k) {\n'
            '  if (!k || !k->fs.mounted || !k->sys.request_exit || !k->time.delay_ticks) return -1;\n'
            '  for (unsigned i = 0; i < 32; ++i) {\n'
            '    if (!k->fs.mounted()) { k->sys.request_exit(); return 0; }\n'
            '    k->time.delay_ticks(1);\n'
            '  }\n'
            '  return -2;\n'
            '}\n',
            name_zh="拔卡探针", name_en="SD removal probe",
            summary_zh="运行中检测 SD 卡移除", summary_en="Detect card removal while running",
        )
        machine = R9Machine(skip_splash=True)
        machine.write_u32(FAT_MOUNT_FLAGS, 0xC0)
        removed = {"value": False}

        def remove_card(mach, count):
            if (mach.read_u32(mach.syms["fsx"] + 0x124) and not removed["value"]
                    and count >= 3):
                mach.write_u32(FAT_MOUNT_FLAGS, 0)
                removed["value"] = True

        state = run_r9_desktop_lifecycle(machine, package, "SDREMOVE.FXA", back_after_ticks=8,
                                         on_delay_extra=remove_card)
        self.assertTrue(removed["value"], "the SD card must be removed while the app is active")
        self.assertTrue(state["started"])
        self.assertTrue(state["returned"], "platform must return to desktop after app detects removal")
        self.assertEqual(machine.read_u32(FAT_MOUNT_FLAGS) & 0xC0, 0)
        self.assertEqual(machine.open_files_without_system_font(), {})

    def test_contract_R4_lease_release_invalidates_token(self) -> None:
        """contract_R4: a memory lease can be released and its token cannot be reused."""
        package = _build_inline_v3_pkg(
            ROOT / "tmp" / "contract-R4", "lease_release",
            '#include "fsx_v3_api.h"\n'
            'int app_main(const fsx_v3_ctx *k) {\n'
            '  if (!k || !k->mem.regions || !k->mem.lease || !k->mem.release || !k->fs.open || !k->fs.write || !k->fs.close) return -1;\n'
            '  fsx_v3_mem_region_t r[16]; fsx_v3_mem_lease_t l; unsigned n = k->mem.regions(r, 16);\n'
            '  int32_t rc = FSX_V3_E_UNSUPPORTED;\n'
            '  for (unsigned i = 0; i < n && i < 16; ++i) {\n'
            '    if ((r[i].flags & FSX_V3_MEM_WRITE) && !(r[i].flags & FSX_V3_MEM_FRAMEBUFFER)) {\n'
            '      rc = k->mem.lease(i, 64, 8, &l); if (rc == FSX_V3_OK) break;\n'
            '    }\n'
            '  }\n'
            '  if (rc != FSX_V3_OK || !l.token || !l.base || l.size < 64) return -2;\n'
            '  uint32_t token = l.token; if (k->mem.release(token) != FSX_V3_OK) return -3;\n'
            '  if (k->mem.release(token) == FSX_V3_OK) return -4;\n'
            '  fsx_v3_file_t f = k->fs.open("I:\\\\FTX-1\\\\APP\\\\LEASE.TXT", "wb"); if (!f) return -5;\n'
            '  const char ok[] = "LEASE_RELEASED"; unsigned written = 0;\n'
            '  int32_t wr = k->fs.write(f, ok, sizeof(ok) - 1, &written); k->fs.close(f);\n'
            '  if (wr != FSX_V3_OK || written != sizeof(ok) - 1) return -6;\n'
            '  while (!k->sys.exit_requested()) k->time.delay_ticks(1);\n'
            '  return 0;\n'
            '}\n',
            name_zh="租约探针", name_en="Lease probe",
            summary_zh="检查内存租约释放", summary_en="Check memory lease release",
        )
        machine = R9Machine(skip_splash=True)
        state = run_r9_desktop_lifecycle(machine, package, "LEASETEST.FXA", back_after_ticks=6)
        self.assertEqual(machine.vfs.get("LEASE.TXT"), b"LEASE_RELEASED")
        self.assertTrue(state["started"])
        self.assertTrue(state["returned"])
        self.assertEqual(machine.open_files_without_system_font(), {})

    def test_contract_R5_pool_exhaustion_returns_null_and_recovers_on_exit(self) -> None:
        """contract_R5: exhaust the pool with large blocks and verify reset on a fresh app."""
        package = _build_inline_v3_pkg(
            ROOT / "tmp" / "contract-R5", "pool_exhaustion",
            '#include "fsx_v3_api.h"\n'
            'int app_main(const fsx_v3_ctx *k) {\n'
            '  if (!k || !k->mem.pool_alloc || !k->mem.pool_avail || !k->fs.open || !k->fs.write || !k->fs.close) return -1;\n'
            '  uint32_t initial = k->mem.pool_avail(), total = 0; unsigned n = 0;\n'
            '  while (initial && n < 128) { void *p = k->mem.pool_alloc(65536, 8); if (!p) break; total += 65536; ++n; }\n'
            '  void *again = k->mem.pool_alloc(65536, 8);\n'
            '  if (!initial) return -2;\n'
            '  uint32_t values[3] = { initial, total, again != 0 }; unsigned written = 0;\n'
            '  fsx_v3_file_t f = k->fs.open("I:\\\\FTX-1\\\\APP\\\\POOL.TXT", "wb"); if (!f) return -3;\n'
            '  int32_t rc = k->fs.write(f, values, sizeof(values), &written); k->fs.close(f);\n'
            '  if (rc != FSX_V3_OK || written != sizeof(values)) return -4;\n'
            '  while (!k->sys.exit_requested()) k->time.delay_ticks(1); return 0;\n'
            '}\n',
            name_zh="内存池探针", name_en="Pool probe",
            summary_zh="检查内存池耗尽行为", summary_en="Check pool exhaustion",
        )
        machine = R9Machine(skip_splash=True)
        state = run_r9_desktop_lifecycle(machine, package, "POOLTEST.FXA", back_after_ticks=6)
        encoded = machine.vfs.get("POOL.TXT", b"")
        self.assertEqual(len(encoded), 12)
        initial, consumed, extra_succeeded = struct.unpack("<3I", encoded)
        self.assertGreater(initial, 0)
        self.assertGreater(consumed, 0)
        self.assertLessEqual(consumed, initial)
        self.assertEqual(extra_succeeded, 0,
                         "one more 64 KiB allocation after exhaustion must return NULL")
        self.assertTrue(state["started"])
        self.assertTrue(state["returned"])

        recovery = _build_inline_v3_pkg(
            ROOT / "tmp" / "contract-R5", "pool_recovery",
            '#include "fsx_v3_api.h"\n'
            'int app_main(const fsx_v3_ctx *k) {\n'
            '  if (!k || !k->mem.pool_avail || !k->fs.open || !k->fs.write || !k->fs.close) return -1;\n'
            '  uint32_t avail = k->mem.pool_avail(); unsigned written = 0;\n'
            '  fsx_v3_file_t f = k->fs.open("I:\\\\FTX-1\\\\APP\\\\POOL2.TXT", "wb"); if (!f) return -2;\n'
            '  int32_t rc = k->fs.write(f, &avail, sizeof(avail), &written); k->fs.close(f);\n'
            '  if (rc != FSX_V3_OK || written != sizeof(avail)) return -3;\n'
            '  while (!k->sys.exit_requested()) k->time.delay_ticks(1); return 0;\n'
            '}\n',
            name_zh="内存池恢复探针", name_en="Pool recovery probe",
            summary_zh="检查退出后内存池恢复", summary_en="Check pool recovery after exit",
        )
        machine2 = R9Machine(skip_splash=True)
        state2 = run_r9_desktop_lifecycle(machine2, recovery, "POOL2.FXA", back_after_ticks=6)
        self.assertTrue(state2["started"])
        self.assertTrue(state2["returned"])
        self.assertIn("POOL2.TXT", machine2.vfs, "recovery probe must report its pool availability")
        recovered = struct.unpack("<I", machine2.vfs["POOL2.TXT"])[0]
        self.assertEqual(recovered, initial, "a fresh app must see the original pool availability")
        self.assertEqual(machine.open_files_without_system_font(), {})
        self.assertEqual(machine2.open_files_without_system_font(), {})

    @unittest.expectedFailure
    def test_contract_A1_rejects_system_pointer(self) -> None:
        """contract_A1: reject an MMIO framebuffer destination (Batch 3 gap)."""
        self._unsafe_pointer_probe("A1", "k->gfx.fill_rect(0xFCFF7000u, 0, 0, 1, 1, 0);")

    @unittest.expectedFailure
    def test_contract_A2_rejects_system_pointer(self) -> None:
        """contract_A2: reject an MMIO directory output buffer (Batch 3 gap)."""
        self._unsafe_pointer_probe("A2", "fsx_v3_dir_t d = k->fs.opendir(\"I:\\\\FTX-1\\\\APP\\\\\"); if (d) k->fs.readdir(d, (char *)0xFCFF7000u, 16, (uint8_t *)0xFCFF7000u);")

    @unittest.expectedFailure
    def test_contract_A3_rejects_system_pointer(self) -> None:
        """contract_A3: reject an MMIO key output buffer (Batch 3 gap)."""
        self._unsafe_pointer_probe("A3", "k->input.poll_keys((uint16_t *)0xFCFF7000u);")

    @unittest.expectedFailure
    def test_contract_A5_rejects_system_pointer(self) -> None:
        """contract_A5: reject an MMIO regions output buffer (Batch 3 gap)."""
        self._unsafe_pointer_probe("A5", "k->mem.regions((fsx_v3_mem_region_t *)0xFCFF7000u, 1);")

    @unittest.expectedFailure
    def test_contract_A6_rejects_system_pointer(self) -> None:
        """contract_A6: reject an MMIO task handle output buffer (Batch 3 gap)."""
        self._unsafe_pointer_probe("A6", "fsx_v3_mem_region_t r[16]; fsx_v3_mem_lease_t l; uint32_t n = k->mem.regions(r, 16); for (uint32_t i = 0; i < n && i < 16; ++i) if ((r[i].flags & FSX_V3_MEM_WRITE) && !(r[i].flags & FSX_V3_MEM_FRAMEBUFFER) && k->mem.lease(i, 4096, 8, &l) == FSX_V3_OK) break; k->rtos.task_create(probe_task, 0, l.base, 4096, 8, \"bad\", (fsx_v3_task_t *)0xFCFF7000u);")

    @unittest.expectedFailure
    def test_contract_A8_rejects_system_pointer(self) -> None:
        """contract_A8: reject an MMIO audio destination and overflowing sample count."""
        self._unsafe_pointer_probe("A8", "k->audio.arm_rx((int16_t *)0xFCFF7000u, 0x80000001u); k->audio.disarm_rx();")

    @unittest.expectedFailure
    def test_contract_A9_rejects_system_pointer(self) -> None:
        """contract_A9: reject an MMIO radio snapshot output buffer (Batch 3 gap)."""
        self._unsafe_pointer_probe("A9", "k->radio.snapshot((fsx_v3_radio_state_t *)0xFCFF7000u);")

    @unittest.expectedFailure
    def test_contract_A10_rejects_system_pointer(self) -> None:
        """contract_A10: reject an MMIO memory-info output buffer (Batch 3 gap)."""
        self._unsafe_pointer_probe("A10", "k->sys.memory_info((uint32_t *)0xFCFF7000u, 0, 0, 0, 0, 0);")

if __name__ == "__main__":
    unittest.main(verbosity=2)
