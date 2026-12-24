"""Platform behavior probes for the v3.1a SDK extension tail."""
from __future__ import annotations

import struct
import unittest

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0
from contract_checks import verify_v31
from fsx_v3_pack import CAPS_STAGE1, CAPS_SUPPORTED, CAP_RTOS_SYNC
from test_fsx_r9 import R9Machine, SNAPSHOT
from test_r12 import _schedule_in_delay
from v3_test_support import build_inline_v3_pkg, run_r9_desktop_lifecycle


class V31AContractTests(unittest.TestCase):
    def test_back_stops_tx_without_disabling_handled_back_receive(self) -> None:
        package = build_inline_v3_pkg(
            self.ROOT_TMP / "v31a-back-scope",
            "v31a_back_scope",
            r'''#include <stdint.h>
#include "fsx_v3_api.h"
static volatile uint32_t *logp = (volatile uint32_t *)0x609FA900u;
static int16_t samples[8];
int app_main(const fsx_v3_ctx *k) {
  (void)k->input.set_back_mode(FSX_V3_BACK_MODE_KEY);
  if (k->audio.rx_ring_enable(1u) != FSX_V3_OK) return -1;
  fsx_v3_tx_params_t p;
  p.target_utc_us = 0u; p.ptt_lead_ms = 0u; p.hang_ms = 0u;
  p.max_lease_ms = 5000u; p.max_swr_x100 = 0u; p.reserved = 0u;
  if (k->tx.start(&p, 0) != FSX_V3_OK) return -2;
  logp[0] = 0xB1u;
  while (!k->sys.exit_requested()) {
    uint16_t key = 0u; uint8_t action = 0u;
    if (k->input.pop_key_event(&key, &action) && key == 0x030Au &&
        action == FSX_V3_KEY_RELEASE) {
      fsx_v3_audio_info_t info;
      uint32_t n = k->audio.rx_read(samples, 8u, 0, 0);
      k->audio.stream_info(&info);
      logp[1] = n; logp[2] = info.rx_total_samples;
      logp[3] = (uint16_t)samples[0]; logp[4] = (uint16_t)samples[1];
      logp[5] = (uint16_t)samples[2];
      k->sys.request_exit();
    }
    k->time.delay_ticks(1u);
  }
  return 0;
}
''',
            name_zh="BACK 停发范围", name_en="BACK Stop Scope",
            summary_zh="验证收音不受打断", summary_en="Preserve receive ring",
            capabilities=CAPS_SUPPORTED,
            handles_back=True,
        )
        machine = R9Machine(skip_splash=True)
        machine.time_us = 40_000_000
        fxp = verify_v31.parse_fxp_link_enums()
        link_flags = fxp["FXP_LINK_MODE_TAG"] | fxp["FXP_LINK_MODE_FXP"]
        verify_v31.feed_uart_pkt(
            machine, verify_v31.make_status_frame(0x60, status_b9=0x80, flags_b33=link_flags))
        injected = {"done": False, "tx_state_before": 0, "tx_state_after": 0,
                    "rx_after_back": 0, "rx_samples_after_back": 0}

        def on_delay_extra(mach: R9Machine, _count: int) -> None:
            if injected["done"] or not mach.read_u32(mach.syms["fsx"] + 0x124):
                return

            def action(mm: R9Machine) -> None:
                self.assertEqual(mm.read_u32(0x609FA900), 0xB1,
                                 "app must enable receive and enter controlled TX before BACK")
                tx_state_fn = mm.read_u32(mm.syms["g_fsx_tx_host_ops"] + 56)
                injected["tx_state_before"] = verify_v31.call_cdecl_thumb(mm, tx_state_fn)
                self.assertIn(injected["tx_state_before"], (2, 3, 4),
                              "BACK test must inject while TX is REQUESTING, KEYED, or HANG")
                mm.mu.mem_write(0x60FE0000, struct.pack("<HHhhh", 3, 0, 111, -222, 333))
                mm.mu.mem_write(0x60FE0100, struct.pack("<H", 0x030A))
                mm.invoke_sender(0x030A, 1)
                injected["tx_state_after"] = verify_v31.call_cdecl_thumb(mm, tx_state_fn)
                injected["rx_after_back"] = mm.read_u32(mm.syms["fsx_rx_ring_enabled"])
                mm.invoke_sender(0x030A, 0)
                mm.call_thumb(mm.syms["fsx_rx_ring_tap"], 0x60FE0000)
                injected["rx_samples_after_back"] = mm.read_u32(mm.syms["g_tx_rt"] + 16)

            injected["done"] = True
            mach._pending_actions.append(action)
            mach.mu.emu_stop()

        state = run_r9_desktop_lifecycle(
            machine, package, "V31ABACK.FXA", back_after_ticks=40,
            on_delay_extra=on_delay_extra,
        )
        self.assertTrue(state["started"], "BACK scope app did not start")
        self.assertTrue(state["returned"], "BACK scope app did not return after reading handled BACK")
        self.assertTrue(injected["done"], "BACK scope event was not injected")
        self.assertEqual(injected["tx_state_after"], 5,
                         "BACK during controlled TX must enter DRAINING immediately")
        self.assertEqual(injected["rx_after_back"], 1,
                         "handled BACK must leave the receive ring enabled")
        self.assertEqual(injected["rx_samples_after_back"], 3,
                         "receive ring must accept audio after BACK")
        self.assertEqual(machine.read_u32(0x609FA904), 3,
                         "handled BACK app must still read receive samples after BACK")
        self.assertEqual(machine.read_u32(0x609FA908), 3,
                         "receive sample counter must advance after BACK")
        self.assertEqual(machine.read_u32(0x609FA90C), 111)
        self.assertEqual(machine.read_u32(0x609FA910), (-222) & 0xFFFF)
        self.assertEqual(machine.read_u32(0x609FA914), 333)
        self.assertEqual(machine.read_u32(machine.syms["fsx_rx_ring_enabled"]), 0,
                         "normal app exit must perform full receive-ring cleanup")

    def test_handles_back_long_press_not_delivered_after_exit(self) -> None:
        package = build_inline_v3_pkg(
            self.ROOT_TMP / "v31a-back-long-queue",
            "v31a_back_long_queue",
            r'''#include <stdint.h>
#include "fsx_v3_api.h"
static volatile uint32_t *logp = (volatile uint32_t *)0x609FA900u;
static void drain_events(const fsx_v3_ctx *k) {
  uint16_t key = 0u; uint8_t action = 0u;
  while (k->input.pop_key_event(&key, &action)) {
    if (key != 0x030Au) continue;
    if (action == FSX_V3_KEY_LONG_PRESS) logp[0]++;
    else if (action == FSX_V3_KEY_PRESS) logp[1]++;
    else if (action == FSX_V3_KEY_RELEASE) logp[2]++;
  }
}
int app_main(const fsx_v3_ctx *k) {
  (void)k->input.set_back_mode(FSX_V3_BACK_MODE_KEY);
  while (!k->sys.exit_requested()) {
    drain_events(k);
    k->time.delay_ticks(1u);
  }
  drain_events(k);
  return 0;
}
''',
            name_zh="长按不透传", name_en="Long Press Not Delivered",
            summary_zh="退出前排空按键队列", summary_en="Drain keys before return",
            handles_back=True,
        )
        machine = R9Machine(skip_splash=True)
        state = {"ticks": 0, "press_sent": 0, "release_sent": 0, "long_sent": False}

        def inject_back_sequence(mach: R9Machine, _count: int) -> None:
            if not mach.read_u32(mach.syms["fsx"] + 0x124):
                return
            state["ticks"] += 1
            tick = state["ticks"]
            if tick == 2:
                state["press_sent"] += 1
                _schedule_in_delay(mach, lambda mm: mm.invoke_sender(0x030A, 1))
            elif tick == 4:
                state["release_sent"] += 1
                _schedule_in_delay(mach, lambda mm: mm.invoke_sender(0x030A, 0))
            elif tick == 6:
                state["press_sent"] += 1
                _schedule_in_delay(mach, lambda mm: mm.invoke_sender(0x030A, 1))
            elif tick == 12:
                state["long_sent"] = True
                _schedule_in_delay(mach, lambda mm: mm.invoke_sender(0x030A, 2))

        lifecycle = run_r9_desktop_lifecycle(
            machine, package, "BACKLONG.FXA", back_after_ticks=40,
            on_delay_extra=inject_back_sequence,
        )
        self.assertTrue(lifecycle["started"], "HANDLES_BACK app did not start")
        self.assertTrue(lifecycle["returned"], "healthy HANDLES_BACK app did not return")
        self.assertFalse(machine.shutdown_called, "healthy HANDLES_BACK long press must not reboot")
        self.assertEqual(state["press_sent"], 2, "test must inject two BACK PRESS events")
        self.assertEqual(state["release_sent"], 1, "test must inject one BACK RELEASE event")
        self.assertTrue(state["long_sent"], "test did not inject BACK LONG_PRESS")
        self.assertEqual(machine.read_u32(0x609FA904), 2,
                         "HANDLES_BACK app must receive PRESS events before exit")
        self.assertEqual(machine.read_u32(0x609FA908), 1,
                         "HANDLES_BACK app must receive RELEASE before exit")
        self.assertEqual(machine.read_u32(0x609FA900), 0,
                         "HANDLES_BACK app must not receive LONG_PRESS after exit")

    def test_v31a_input_rtos_radio_back_and_lease(self) -> None:
        package = build_inline_v3_pkg(
            self.ROOT_TMP / "v31a-contract",
            "v31a_contract",
            r'''#include <stdint.h>
#include "fsx_v3_api.h"
#define LOG ((volatile uint32_t *)0x609FA800u)
static int fail(uint32_t code) { LOG[0] = code; return -(int)code; }
static volatile uint32_t *back_log = (volatile uint32_t *)0x609FA900u;
int app_main(const fsx_v3_ctx *k) {
  if (!k || k->abi_version != FSX_V3_ABI_VERSION ||
      k->input.version != FSX_V3_API_VERSION ||
      k->rtos.version != FSX_V3_API_VERSION ||
      k->radio.version != FSX_V3_API_VERSION ||
      !k->radio.get_live_state) return fail(1u);

  (void)k->input.set_back_mode(FSX_V3_BACK_MODE_KEY);
  fsx_v31_radio_state_t live;
  fsx_v3_radio_state_ex_t ex;
  int32_t initial_live_rc = k->radio.get_live_state(&live);
  LOG[1] = (uint32_t)initial_live_rc; LOG[2] = live.valid_mask;
  LOG[3] = live.state.valid; LOG[4] = live.state.main_freq_hz; LOG[5] = live.last_update_ms;
  if (initial_live_rc != FSX_V3_OK || live.valid_mask != 0u ||
      live.state.valid || live.state.active_vfo || live.state.tx_active ||
      live.state.main_freq_hz || live.state.sub_freq_hz || live.state.main_mode ||
      live.state.sub_mode || live.state.main_s_raw || live.state.main_s_cal ||
      live.state.sub_s_raw || live.state.sub_s_cal || live.state.sub_meter_raw ||
      live.state.last_opcode || live.last_update_ms)
    return fail(2u);
  if (k->radio.get_state_ex(&ex) != FSX_V3_OK || ex.filter_hz || ex.af_vol ||
      ex.sql_level || ex.gps_valid || ex.gps_lat_e6 || ex.gps_lon_e6 ||
      ex.cw_pitch_hz || ex.my_call[0] || ex.my_grid[0]) return fail(3u);

  /* Bitmask passthrough: enable 0x0302 AND attempt reserved BACK (0x030A); BACK must stay platform-owned. */
  (void)k->input.set_key_passthrough((1u << (0x0302u - 0x0300u)) | (1u << (0x030Au - 0x0300u)));

  fsx_v3_flg_t flag = 0u;
  uint32_t pattern = 0u;
  if (k->rtos.flg_create(0u, &flag) != FSX_V3_OK ||
      k->rtos.flg_set(flag, 3u) != FSX_V3_OK ||
      k->rtos.flg_wait(flag, 1u, 4u, &pattern, 0u) != FSX_V3_OK ||
      pattern != 3u ||
      k->rtos.flg_wait(flag, 1u, 0u, &pattern, 0u) != FSX_V3_E_TIMEOUT ||
      k->rtos.flg_delete(flag) != FSX_V3_OK ||
      k->rtos.flg_set(flag, 1u) != FSX_V3_E_STALE)
    return fail(5u);
  fsx_v3_flg_t flag2 = 0u;
  if (k->rtos.flg_create(0u, &flag2) != FSX_V3_OK ||
      k->rtos.flg_wait(flag2, 2u, 0u, &pattern, 0u) != FSX_V3_E_TIMEOUT ||
      k->rtos.flg_delete(flag2) != FSX_V3_OK)
    return fail(6u);

  fsx_v3_sem_t sem = 0u;
  if (k->rtos.sem_create(1u, 2u, &sem) != FSX_V3_OK ||
      k->rtos.sem_wait(sem, 0u) != FSX_V3_OK ||
      k->rtos.sem_wait(sem, 0u) != FSX_V3_E_TIMEOUT ||
      k->rtos.sem_signal(sem) != FSX_V3_OK ||
      k->rtos.sem_wait(sem, 0u) != FSX_V3_OK ||
      k->rtos.sem_signal(sem) != FSX_V3_OK ||
      k->rtos.sem_signal(sem) != FSX_V3_OK ||
      k->rtos.sem_signal(sem) != FSX_V3_E_FULL ||
      k->rtos.sem_delete(sem) != FSX_V3_OK ||
      k->rtos.sem_signal(sem) != FSX_V3_E_STALE)
    return fail(7u);
  fsx_v3_sem_t sem2 = 0u;
  if (k->rtos.sem_create(0u, 1u, &sem2) != FSX_V3_OK ||
      k->rtos.sem_wait(sem2, 0u) != FSX_V3_E_TIMEOUT ||
      k->rtos.sem_delete(sem2) != FSX_V3_OK)
    return fail(8u);

  k->time.delay_ticks(1);
  if (k->input.beep(2u) != FSX_V3_OK) return fail(9u);
  if (k->radio.get_live_state(&live) != FSX_V3_OK) return fail(10u);
  uint32_t needed = FSX_V31_RADIO_VALID_CACHE | FSX_V31_RADIO_VALID_ACTIVE_VFO |
                    FSX_V31_RADIO_VALID_FREQUENCIES | FSX_V31_RADIO_VALID_MODES |
                    FSX_V31_RADIO_VALID_S_METERS | FSX_V31_RADIO_VALID_TX_STATE |
                    FSX_V31_RADIO_VALID_SWR | FSX_V31_RADIO_VALID_SPA |
                    FSX_V31_RADIO_VALID_MY_CALL | FSX_V31_RADIO_VALID_TX_FREQ;
  if ((live.valid_mask & needed) != needed) return fail(0x10000u | live.valid_mask);
  if (live.state.main_freq_hz != 14074000u || !live.last_update_ms) return fail(112u);
  if (live.extended.filter_hz || live.extended.af_vol || live.extended.sql_level ||
      live.extended.cw_pitch_hz || live.extended.gps_valid || live.extended.my_grid[0] ||
      live.extended.my_call[0] != 'B')
    return fail(113u);
  if (k->radio.get_state_ex(&ex) != FSX_V3_OK || ex.filter_hz || ex.af_vol ||
      ex.sql_level || ex.cw_pitch_hz || ex.gps_valid || ex.gps_lat_e6 ||
      ex.gps_lon_e6 || ex.my_grid[0])
    return fail(12u);

  uint32_t file = k->fs.open("I:\\FTX-1\\DMRREQ.BIN", "rb");
  uint8_t file_bytes[3] = {0u, 0u, 0u}; uint32_t file_read = 0u;
  if (!file || k->fs.read(file, file_bytes, sizeof(file_bytes), &file_read) != FSX_V3_OK ||
      file_read != sizeof(file_bytes) || file_bytes[0] != 'D' || file_bytes[1] != 'M' ||
      file_bytes[2] != 'R' || k->fs.close(file) != FSX_V3_OK)
    return fail(13u);
  file = k->fs.open("I:\\FTX-1\\DMRPK\\V31A.LOG", "wb");
  uint32_t file_written = 0u;
  if (!file || k->fs.write(file, "OK", 2u, &file_written) != FSX_V3_OK ||
      file_written != 2u || k->fs.close(file) != FSX_V3_OK)
    return fail(14u);
  if (k->fs.open("J:\\FTX-1\\DMRREQ.BIN", "rb") != 0u ||
      k->fs.open("I:\\FTX-1\\..\\OUTSIDE.BIN", "rb") != 0u ||
      k->fs.open("I:\\FTX-1\\APP\\..\\..\\OUTSIDE.BIN", "rb") != 0u)
    return fail(15u);

  fsx_v3_tx_params_t tx;
  tx.target_utc_us = 0u; tx.ptt_lead_ms = 0u; tx.hang_ms = 0u;
  tx.max_lease_ms = 180000u;
  tx.max_swr_x100 = 0u; tx.reserved = 0u;
  int32_t tx_rc = k->tx.start(&tx, 0);
  if (tx_rc != FSX_V3_OK) return fail(0x20000u | ((uint32_t)tx_rc & 0xFFFFu));
  LOG[0] = 0xA5u;
  while (!k->sys.exit_requested()) {
    uint16_t key = 0u; uint8_t action = 0u;
    if (k->input.pop_key_event(&key, &action) && key == 0x030Au) {
      if (action == FSX_V3_KEY_PRESS) back_log[0]++;
      if (action == FSX_V3_KEY_RELEASE) {
        back_log[1]++;
        k->sys.request_exit();
      }
    }
    k->time.delay_ticks(1);
  }
  return FSX_V3_OK;
}
''',
            name_zh="0x0301 合约", name_en="0x0301 Contract",
            summary_zh="输入 RTOS 状态和 BACK", summary_en="Input RTOS radio and BACK",
            capabilities=CAPS_SUPPORTED,
            handles_back=True,
        )
        machine = R9Machine(skip_splash=True)
        machine.time_us = 40_000_000
        machine.mu.mem_write(SNAPSHOT, b"\x00")
        machine.write_u32(machine.syms["fsx_radio_live_valid"], 0)
        machine.vfs["DMRREQ.BIN"] = b"DMR"
        fxp = verify_v31.parse_fxp_link_enums()
        link_flags = fxp["FXP_LINK_MODE_TAG"] | fxp["FXP_LINK_MODE_FXP"]
        verify_v31.feed_uart_pkt(
            machine, verify_v31.make_status_frame(0x60, status_b9=0x80, flags_b33=link_flags))
        inject: dict[str, int | bool] = {"done": False}
        observed_back_mode = {"value": None}

        def on_delay_extra(mach: R9Machine, _count: int) -> None:
            if (observed_back_mode["value"] is None and
                    mach.read_u32(mach.syms["fsx"] + 0x124)):
                observed_back_mode["value"] = mach.read_u32(
                    mach.syms["fsx_back_mode"])
            if inject["done"] or not mach.read_u32(mach.syms["fsx"] + 0x124):
                return
            inject["done"] = True

            def action(mm: R9Machine) -> None:
                fxp = verify_v31.parse_fxp_link_enums()
                telem = fxp["FXP_TELEM_EXT_BIT"] | (fxp["FXP_TELEM_CH_SWR"] << 5) | 4
                flags = (fxp["FXP_LINK_MODE_TAG"] | fxp["FXP_LINK_MODE_FXP"] |
                         fxp["FXP_LINK_SPA"])
                status = verify_v31.make_status_frame(0x60, status_b9=0x80,
                                                      telem_b32=telem, flags_b33=flags)
                verify_v31.feed_uart_pkt(mm, status)
                inject["telem_byte"] = status[32]
                inject["flags_byte"] = status[33]
                inject["valid_mask_after_feed"] = mm.read_u32(mm.syms["g_tx_rt"] + 0x80)
                inject["link_active_after_feed"] = mm.read_u32(mm.syms["g_tx_rt"] + 0x88) & 0xFF
                radio_snapshot = bytearray(status)
                radio_snapshot[0] = 0x20
                mm.mu.mem_write(SNAPSHOT, bytes(radio_snapshot))
                mm.invoke_sender(0x0302, 1)
                mm.invoke_sender(0x0302, 0)

            mach._pending_actions.append(action)
            mach.mu.emu_stop()

        state = run_r9_desktop_lifecycle(
            machine, package, "V31ACT.FXA", back_after_ticks=6,
            on_delay_extra=on_delay_extra,
        )
        self.assertTrue(state["started"],
                        f"app did not reach delay: state={state}, marker={machine.read_u32(0x609FA800):#x}, "
                        f"radio_probe={[machine.read_u32(0x609FA800 + 4*i) for i in range(1, 6)]}, "
                        f"status={bytes(machine.mu.mem_read(machine.syms['fsx'] + 0x130, 48)).split(bytes([0]), 1)[0]!r}")
        self.assertIn((bytes((0xE0, 1, 3, 2, 0)), 5), machine.sender_events,
                      "key pass-through must send a stock E0 event")
        self.assertNotIn((bytes((0xE0, 1, 3, 10, 0)), 5), machine.sender_events,
                         "reserved BACK key must never be bypassed to stock E0")
        self.assertTrue(state["returned"], "long-flag app did not return after receiving short BACK")
        self.assertEqual(observed_back_mode["value"], 1,
                         "app-declared short BACK mode must be active while the app runs")
        self.assertTrue(inject["done"], "MAIN status and key injections did not run")
        self.assertEqual(machine.read_u32(0x609FA800), 0xA5,
                         f"0x0301 behavior probe failed at check {machine.read_u32(0x609FA800)}; "
                         f"inject={inject}, live_valid={machine.read_u32(machine.syms['fsx_radio_live_valid'])}, "
                         f"tx_valid={machine.read_u32(machine.syms['g_tx_rt'] + 0x80):#x}, "
                         f"link_active={machine.read_u32(machine.syms['g_tx_rt'] + 0x88) & 0xFF}, "
                         f"mode_report={machine.read_u32(machine.syms['g_tx_rt'] + 0x89) & 0xFF}, "
                         f"snapshot={bytes(machine.mu.mem_read(SNAPSHOT, 34)).hex()}")
        self.assertEqual(machine.read_u32(0x609FA900), 1,
                         "app must receive the short BACK PRESS event")
        self.assertEqual(machine.read_u32(0x609FA904), 1,
                         "app must receive the short BACK RELEASE event")
        self.assertEqual(machine.vfs.get("DMRPK/V31A.LOG"), b"OK",
                         "absolute user data under I:\\FTX-1 must support application writes")
        self.assertEqual(machine.read_u32(machine.syms["fsx_back_pending"]), 0,
                         "handled short BACK must not start fallback grace")
        self.assertEqual(machine.read_u32(machine.syms["fsx_key_passthrough_mask"]), 0,
                         "key pass-through mask must be cleared on app return")
        fxp = verify_v31.parse_fxp_link_enums()
        self.assertIn((verify_v31.make_e8_pkt(fxp["FXP_OP_BEEP"], b3=2), 9), machine.sender_events,
                      "beep must use the FXP E8/F8 command path")
        self.assertEqual(machine.read_u32(machine.syms["g_tx_rt"] + 172), 30000,
                         "a requested 180 s lease must be capped at 30 s")
        self.assertEqual(machine._norti_flag_tracker.created_count, 1)
        self.assertEqual(machine._norti_sem_tracker.created_count, 3)
        self.assertEqual(len(machine._norti_flag_tracker.flags), 1,
                         "lazy NORTi flag slot must be reused across delete/recreate")
        self.assertEqual(len(machine._norti_sem_tracker.sems), 1,
                         "deleted app semaphores must not leak past exit; only host resource sem remains")
        flags = machine.mod_syms["g_flgs"]
        sems = machine.mod_syms["g_sems"]
        for slot in range(4):
            self.assertEqual(machine.read_u32(flags + slot * 16 + 8), 0,
                             f"flag slot {slot} remained owned after app exit")
            self.assertEqual(machine.read_u32(flags + slot * 16 + 12), 0,
                             f"flag slot {slot} retained waiters after app exit")
            self.assertEqual(machine.read_u32(sems + slot * 16 + 8), 0,
                             f"semaphore slot {slot} remained owned after app exit")
            self.assertEqual(machine.read_u32(sems + slot * 16 + 12), 0,
                             f"semaphore slot {slot} retained waiters after app exit")

    def test_v31b_sync_exit_wakes_blocked_waiters_without_reboot(self) -> None:
        package = build_inline_v3_pkg(
            self.ROOT_TMP / "v31b-sync-wakeup",
            "v31b_sync_wakeup",
            r'''#include <stdint.h>
#include "fsx_v3_api.h"
static volatile uint32_t *logp = (volatile uint32_t *)0x609FA840u;
static void dummy_worker(void *arg) {
  (void)arg;
}
int app_main(const fsx_v3_ctx *k) {
  fsx_v3_sem_t sem = 0u;
  fsx_v3_flg_t flg = 0u;
  fsx_v3_mem_lease_t lease;
  fsx_v3_task_t task = 0u;
  if (k->rtos.sem_create(0u, 1u, &sem) != FSX_V3_OK) return -1;
  if (k->rtos.flg_create(0u, &flg) != FSX_V3_OK) return -2;
  fsx_v3_mem_region_t regs[8];
  uint32_t reg_count = k->mem.regions(regs, 8u);
  int32_t lease_rc = FSX_V3_E_UNSUPPORTED;
  for (uint32_t r = 0u; r < reg_count && lease_rc != FSX_V3_OK; ++r)
    lease_rc = k->mem.lease(r, 2048u, 8u, &lease);
  if (lease_rc != FSX_V3_OK) return -3;
  if (k->rtos.task_create(dummy_worker, 0, lease.base, 2048u, 7u, "waiter", &task) != FSX_V3_OK)
    return -4;
  logp[0] = sem;
  logp[1] = flg;
  for (uint32_t i = 0u; i < 4u && !k->sys.exit_requested(); ++i)
    k->time.delay_ticks(1u);
  k->sys.request_exit();
  return 0;
}
''',
            name_zh="同步唤醒", name_en="Sync Wakeup",
            summary_zh="退出前唤醒等待对象", summary_en="Wake sync waiters before join",
            capabilities=CAPS_STAGE1 | CAP_RTOS_SYNC,
        )
        machine = R9Machine(skip_splash=True)
        machine.mu.mem_write(0x609FA840, b"\x00" * 32)
        seen = {"checked": False, "sem_active_at_wait": -1, "flg_active_at_wait": -1,
                "sem_count_at_wait": -1, "flg_ptn_at_wait": -1}

        def install_pre_wait_probe(mach: R9Machine, _count: int) -> None:
            if seen["checked"] or not mach.read_u32(mach.syms["fsx"] + 0x124):
                return
            sems_base = mach.mod_syms["g_sems"]
            flgs_base = mach.mod_syms["g_flgs"]
            task_wait_addr = mach.mod_syms["api_task_wait"] & ~1
            sem_slot = 0
            for idx in range(4):
                if mach.read_u32(sems_base + idx * 16 + 8) != 0:
                    sem_slot = idx
                    break
            flg_slot = 0
            for idx in range(4):
                if mach.read_u32(flgs_base + idx * 16 + 8) != 0:
                    flg_slot = idx
                    break
            if mach.read_u32(sems_base + sem_slot * 16 + 8) == 0:
                return
            seen["checked"] = True
            # Simulate a worker currently blocked inside rom_wait_sem & rom_twai_flg.
            mach.write_u32(sems_base + sem_slot * 16 + 12, 1)
            mach.write_u32(flgs_base + flg_slot * 16 + 12, 1)
            sem_id = mach.read_u32(sems_base + sem_slot * 16)
            flg_id = mach.read_u32(flgs_base + flg_slot * 16)

            def on_task_wait(_uc, _addr, _size, _ud) -> None:
                seen["sem_active_at_wait"] = mach.read_u32(sems_base + sem_slot * 16 + 8)
                seen["flg_active_at_wait"] = mach.read_u32(flgs_base + flg_slot * 16 + 8)
                sem_obj = mach._norti_sem_tracker.sems.get(sem_id)
                flg_obj = mach._norti_flag_tracker.flags.get(flg_id)
                seen["sem_count_at_wait"] = int(sem_obj["count"]) if sem_obj else -1
                seen["flg_ptn_at_wait"] = int(flg_obj["pattern"]) if flg_obj else -1
                mach.write_u32(sems_base + sem_slot * 16 + 12, 0)
                mach.write_u32(flgs_base + flg_slot * 16 + 12, 0)
                # Once woken by release_all_sync_waiters, the worker exits cleanly.
                mach.write_u32(mach.mod_syms["g_tasks"] + 8, 0)

            mach.mu.hook_add(UC_HOOK_CODE, on_task_wait, begin=task_wait_addr, end=task_wait_addr)

        state = run_r9_desktop_lifecycle(
            machine, package, "V31BSYNC.FXA", back_after_ticks=10,
            on_delay_extra=install_pre_wait_probe,
        )
        self.assertTrue(seen["checked"], "sync wakeup probe did not arm")
        self.assertTrue(state["returned"], "app exit with sync waiters did not return to desktop")
        self.assertFalse(machine.shutdown_called, "sync exit wakeup must unblock waiters and return cleanly")
        self.assertEqual(seen["sem_active_at_wait"], 0,
                         "sync exit wakeup must unblock waiters and return cleanly: sem active before task_wait")
        self.assertEqual(seen["flg_active_at_wait"], 0,
                         "sync exit wakeup must unblock waiters and return cleanly: flg active before task_wait")
        self.assertGreaterEqual(seen["sem_count_at_wait"], 1,
                                "sync exit wakeup must unblock waiters and return cleanly: sem signal before task_wait")
        self.assertNotEqual(seen["flg_ptn_at_wait"], 0,
                            "sync exit wakeup must unblock waiters and return cleanly: flg set before task_wait")

    def test_rom_sig_mismatch_degrades_safely(self) -> None:
        machine = R9Machine(skip_splash=True)
        machine.run_from_root_hook(max_ticks=4)
        machine.call_thumb(machine.syms["fsx_tx_enter_mode"])
        fxp = verify_v31.parse_fxp_link_enums()
        link_flags = fxp["FXP_LINK_MODE_TAG"] | fxp["FXP_LINK_MODE_FXP"]
        verify_v31.feed_uart_pkt(
            machine, verify_v31.make_status_frame(0x60, status_b9=0x80, flags_b33=link_flags))
        self.assertEqual(verify_v31.call_cdecl_thumb(machine, machine.syms["fsx_tx_link_ready"]), 1)

        # Corrupt 1 byte of STOCK_UART_TX_RESET (0x60415470): leave_mode must skip reset without crashing.
        called_reset = {"count": 0}
        def _on_bad_reset(uc, _a, _s, _u) -> None:
            called_reset["count"] += 1
            # The deliberately bypassed-guard mutation reaches the ROM reset.
            # Model its hardware side effect so leave_mode can finish draining.
            uc.mem_write(0x607C02BD, b"\x00")
            uc.mem_write(0x607C02BF, b"\x00")
            uc.mem_write(0x607C02C4, b"\x00")
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

        machine.mu.hook_add(UC_HOOK_CODE, _on_bad_reset,
                            begin=0x60415470, end=0x60415470)
        machine.mu.mem_write(0x607C02BD, b"\x01\x00\x03")
        machine.mu.mem_write(0x607C02C4, b"\x00")
        machine.mu.mem_write(0x60415470, b"\x00")
        machine.call_thumb(machine.syms["fsx_tx_leave_mode"])
        self.assertEqual(called_reset["count"], 0,
                         "mismatched ROM signature must skip STOCK_UART_TX_RESET")

        # Corrupt 1 byte of 0x604C1A1C or 0x6047A748: fsx_tx_link_ready must degrade safely to 0.
        machine.call_thumb(machine.syms["fsx_tx_enter_mode"])
        verify_v31.feed_uart_pkt(
            machine, verify_v31.make_status_frame(0x60, status_b9=0x80, flags_b33=link_flags))
        machine.mu.mem_write(0x604C1A1C, b"\x00")
        self.assertEqual(verify_v31.call_cdecl_thumb(machine, machine.syms["fsx_tx_link_ready"]), 0,
                         "mismatched uart_tx_604c1a1c signature must degrade link_ready to 0")

        # Corrupt 1 byte of FAT_MKDIR (0x60474C24): api_sd_mkdir must return -1 without calling ROM.
        called_mkdir = {"count": 0}
        machine.mu.hook_add(UC_HOOK_CODE,
                            lambda uc, a, s, u: called_mkdir.__setitem__("count", called_mkdir["count"] + 1),
                            begin=0x60474C24, end=0x60474C24)
        machine.mu.mem_write(0x60474C24, b"\x00")
        machine.mu.mem_write(0x609FA880, b"I:\\FTX-1\\APP\\SIGBAD\x00")
        rc_mkdir = verify_v31.call_cdecl_thumb(machine, machine.syms["api_sd_mkdir"], 0x609FA880)
        self.assertEqual(rc_mkdir, 0xFFFFFFFF, "mismatched FAT_MKDIR signature must return -1")
        self.assertEqual(called_mkdir["count"], 0, "mismatched FAT_MKDIR must never jump to ROM")

    @property
    def ROOT_TMP(self):
        from pathlib import Path
        return Path(__file__).resolve().parents[1] / "tmp"


if __name__ == "__main__":
    unittest.main()
