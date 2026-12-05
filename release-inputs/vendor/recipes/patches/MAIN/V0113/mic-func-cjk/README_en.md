# mic-func-cjk (MAIN V0113)

**Function:** Expands MIC P1..P4 values from 0..21 to 0..24, adding 22 (short press: previous), 23 (short press: menu), and 24 (long press: menu). The value strings move to C2, and the microphone P-key dispatch entry is redirected to a C2 hook.

**Method and write locations:** See sections 5–10 of `modules/MAIN/V0113/topics/mic-func/REPORT.md`. There are 11 entry sites (four upper-bound descriptors, four step limits, one clamp, one text-table base, and one dispatch entry), plus 618 B in C2 (25 × 21 B of value strings, a 3 B gap, and a 90 B hook).

Microphone P1..P4 use key codes 859..862. The single dispatch call at `0xFFEED0DA` enters `0xFFF02E41` with `bsr.a`; that function passes 859..862 to `0xFFF02918`, which reads the selected value at `0xFFF03F88` and converts it to a key code at `0xFFF040A2`. The upper bound at `0xFFF040A2` is 21. Values 22..24 therefore return `0xFFFF`, causing `0xFFF02918` to return immediately. This explains why the P keys did nothing on hardware in the previous version, which routed the new values into five high-value tables. This version hooks the entry: for codes 859..862, the hook reads `0x4B1B + (code - 859)`. Values 22/23/24 call the panel FUNC handler at `0xFFEFDF89` with `r1=0` (short press), `r1=1` (short press), and `r1=1` (long press), respectively; other keys are passed through to `0xFFF02E41` unchanged.

**Build:** Decode the official SFL, edit data bytes in place in the S-Record text, recalculate each line checksum, then call `pack_sfl`. No records are added; record addresses and lengths and total payload length remain unchanged.

```bash
python -I patches/MAIN/V0113/mic-func-cjk/src/mic_cjk.py build \
  --sfl <official MAIN SFL> \
  --out tmp/mic-cjk
```

**Risks:**

- Values 22..24 bypass `0xFFEA65FD(1/2)`, so they do not play the original key sound; page gating no longer blocks them (the panel FUNC handler applies the page semantics itself).
- Chinese labels for values 22..24 depend on the DISPLAY alias font, which includes these glyphs from v14 onward; without them, the value column is blank.
- The upstream producer at `0x83B1D8` has not been traced beyond the finding that P keys enter through `0xFFF02E41` (#75).
- The CAT EX lookup key differs from the manual's candidate triple; see section 12.2 of the report.

**Verification:** `patches/MAIN/V0113/mic-func-cjk/tests/test_mic_cjk.py` (build, round trip, original bytes, hook disassembly and decision table, value-to-key table, instruction boundaries, and mutations). Status: `offline-verified`; not tested on a device in this release.

**Flash and recovery:** Put only the modified `FTX-1_MAIN_V0113.SFL` in the SD-card `FTX-1\` directory and keep a separate copy of the official file. Power on while holding [QMB]+[V/M]+[M►V]. When “FIRMWARE UPDATE” appears, do not turn [FUNC]; touch the screen directly and select MAIN. If it fails, use the same entry to restore the official `FTX-1_MAIN_V0113.SFL`. The three-key update flow is run by DISPLAY; the MAIN receive side is not in the SFL (see update-receiver §4), so this entry remains available if MAIN cannot start. If the whole radio will not boot, first restore the official DISPLAY as described in SAFETY §5.
