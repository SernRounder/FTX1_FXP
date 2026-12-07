"""Formal platform tests for the V3-1 controlled-transmit contract (X1)."""
from __future__ import annotations

import unittest

from contract_checks import verify_v31


class V31ControlledTransmitTests(unittest.TestCase):
    """Promote the offline V3-1 verifier into the platform test tier."""

    def test_v31_e8_f8_protocol_uart_and_heartbeat(self) -> None:
        verify_v31.check_1_e8_f8_protocol_uart_and_heartbeat()

    def test_v31_fsm_all_states_faults_and_clear(self) -> None:
        verify_v31.check_2_fsm_all_states_faults_and_clear()

    def test_v31_dma_preconditions_and_ring_resampling(self) -> None:
        verify_v31.check_3_dma_preconditions_and_ring_resampling()

    def test_v31_app_return_stops_tx_after_keyed_probe(self) -> None:
        # Keep the shell's post-module-return barrier independently observable;
        # the E2E part below also proves the probe reaches KEYED before return.
        shell = (verify_v31.IMPL / "fsx_shell.c").read_text(encoding="utf-8")
        begin = shell.index("static void launch_v3_plugin_with_anim")
        end = shell.index("static void fsx_desktop_loop", begin)
        app_return = shell[begin:end]
        self.assertIn("if (g_shost->tx_ops && g_shost->tx_ops->force_stop_all)\n"
                      "        g_shost->tx_ops->force_stop_all();", app_return,
                      "application return handler must force-stop TX")
        verify_v31.check_4_v3_app_e2e_resampling_ptr_guard_and_single_ended()

    def test_v31_sd_back_hang_and_poweroff_stops(self) -> None:
        tx_source = (verify_v31.IMPL / "fsx_tx.c").read_text(encoding="utf-8")
        begin = tx_source.index("void fsx_tx_poll(void)")
        end = tx_source.index("void fsx_rx_ring_tap", begin)
        poll_body = tx_source[begin:end]
        self.assertIn("if (!fsx_host_sd_is_mounted())", poll_body)
        self.assertIn("fsx_tx_force_stop_all();", poll_body,
                      "SD card removal path must force-stop active TX")
        verify_v31.check_5_safety_stops_sd_back_hang_poweroff()

    def test_v31_back_soft_hang_has_stop_barrier(self) -> None:
        source = (verify_v31.IMPL / "fsx_shell.c").read_text(encoding="utf-8")
        begin = source.index("static void desktop_reenter_on_b1_stack(void *unused)\n{")
        end = source.index("static fsx_shell_service_t g_shell_service", begin)
        body = source[begin:end]
        self.assertIn("g_shost->tx_ops->force_stop_all()", body,
                      "desktop soft-hang reentry must stop TX")

    def test_v31_shutdown_stops_keyed_tx(self) -> None:
        verify_v31.check_tx_leave_mode_stops_keyed_tx("shutdown")

    def test_v31_return_radio_stops_keyed_tx(self) -> None:
        verify_v31.check_tx_leave_mode_stops_keyed_tx("return-radio")

    def test_v31_module_missing_stops_keyed_tx(self) -> None:
        verify_v31.check_tx_leave_mode_stops_keyed_tx("module-missing")

    def test_v31_explicit_fault_mutations(self) -> None:
        verify_v31.check_6_explicit_mutations()


if __name__ == "__main__":
    unittest.main()
