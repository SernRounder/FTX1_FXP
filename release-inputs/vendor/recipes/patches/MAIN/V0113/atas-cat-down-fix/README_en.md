# atas-cat-down-fix

For CAT `AC`, the ATAS up/down step at `0xFFF377A8` used `cmp #1,r14` to detect downward movement, unlike the upward step at `0xFFF376CF`, which uses `cmp #0,r14`. As a result, downward movement followed the wrong branch in both TUNER SELECT configurations. The fix changes it to `cmp #0,r14`: byte `0xFFF377A9` changes from `0x1E` to `0x0E` (two-byte instruction, unchanged length, no relocation).

- Rationale and evidence: `modules/MAIN/V0113/topics/cat-atas-direction/REPORT.md`.
- Scope: affects only the CAT `AC` setting path (three call sites at `0xFFEAD5D9`). Manual tuning from the front panel or microphone uses `0xFFF38210` / `0xFFF3824B` and is unaffected.
- Risk: the pin-level mapping from `175` (`0x8013BB`) to ATAS hardware is rated C and is not fully established. This patch does not change transmit power or frequency.
- Build and verification: offline byte comparison and decision table; not tested on a device. See the final section of the README for device checks.

## HIL acceptance checklist

1. With TUNER SELECT set to OPTION and ATAS, issue CAT `AC` P3=1 (up) and P3=2 (down) three times each; compare external frames and `175` state with the repaired table in `cat-atas-direction/REPORT.md`.
2. Confirm manual tuning up/down from the front panel and microphone is unchanged.
3. After restoring the official firmware, confirm the same commands reproduce the original behavior.
