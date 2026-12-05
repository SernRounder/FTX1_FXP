# aprs-path-select-1-4

The stock firmware retains the PATH1..PATH4/FULL1/FULL2 value labels and packet branches, but clamps the upper limit at 2. This recipe raises the PATH SELECT descriptor and step limits to 6, making values 3..6 (PATH1..PATH4) selectable, and raises the MY PACKET preview length limit from 7 to 15.

| Address | Old → new | Purpose |
|---|---|---|
| `0xFFF241F8` | `3d 85 02` → `3d 85 06` | Descriptor +42 upper limit 2→6 (also enables CAT `EX060401`) |
| `0xFFF135CD` | `66 22` → `66 62` | Shared step limit 2→6 |
| `0xFFF60E6E` | `61 4e` → `61 7e` | Preview length limit 7→15 |

- The value labels are unchanged: 3..6 appear with the stock `PATH1`..`PATH4` labels. Custom labels would require additional MAIN value slots, which this release does not add.
- Raising the limit does not create routes automatically. Digi addresses for values 3..6 come from 14-byte EEPROM blocks at `0x3837/0x3845/0x3853/0x3861`; use CAT `A0W` or a Menu file to write them. An empty block adds no digi address.
- Known mismatch: for values 4..6, MY PACKET preview still selects the FULL1/FULL2 blocks because its preview switch was not changed. This affects display only.
- Evidence and risk: `modules/MAIN/V0113/topics/aprs-digi-path/REPORT.md`. Values 7/8 (eight hops) are not included.
- Build and verification: offline byte comparison; not tested on a device. See the final section for device checks.

## HIL acceptance checklist

1. Check DIGI PATH menu up/down through 0..6; CAT `EX060401` reads/writes 0..6 and rejects a write of 7.
2. After writing path blocks for values 3..6 with `A0W` or a Menu file, capture packets and check AX.25 digi addresses (E bit and SSID).
3. Check that the known preview block selection for values 4..6 does not affect transmission.
4. Record the contents of blocks `0x3828`/`0x3829` after Menu backup/restore and ALL RESET.
5. After restoring the official firmware, record how values 3..6 are displayed and stepped, and how packets are sent.
