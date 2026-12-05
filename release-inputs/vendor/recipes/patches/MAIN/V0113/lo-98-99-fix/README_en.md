# lo-98-99-fix

In the MAIN V0113 98–99 MHz local-oscillator table (table A), profile N in entry 26 was `21`; it should be `20`. This recipe changes one byte: `0xFFE952F2`, `0x15` → `0x14`. The resulting SFL CRC is `D272B5C0`.

- Rationale and evidence: MAIN-V0113-0010 (A+D) in `modules/MAIN/V0113/OUTLINE.md`. This recipe includes the item in the baseline after the 2026-11-22 decision to fix it.
- Scope: the byte is read only by the local-oscillator table; thresholds and transmit range do not change. The risk is limited to the direction of the frequency error; S8/S9 is not involved.
- Build: `src/main_bytes.py --sfl {SFL} --out {OUT}`; write locations are listed in `src/writes.json`.
- Verification: offline comparison of original bytes, S-Record, and SFL CRC on readback; not tested on a device.

## HIL acceptance checklist

1. Check at least five frequencies from 98.000–99.995 MHz at 5 kHz spacing against the local-oscillator error-table direction; confirm reception works.
2. Confirm adjacent frequencies (97.995/100.005 MHz) are unaffected.
3. After power cycling and band changes, confirm frequency readings and local-oscillator behavior remain unchanged.
