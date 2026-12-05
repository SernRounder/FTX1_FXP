# Local Firmware Build Baselines

Obtain the update package dated 2026-08-28 from the [Yaesu FTX-1 official update notice](https://connect.yaesu.com/indivisual/news/detail/?id=2061), then extract DISPLAY V01-10 and MAIN V01-13 into this directory. The build reads these inputs without modifying them. Original firmware SFL files and the optional local wide-band base are ignored by Git.

| Input | SFL file SHA-256 |
|---|---|
| `FTX-1_DISPLAY_V0110.SFL` (used for this rebuild) | `962fda27ae2f0a0deedb039b868a545ef0f6736b686c266e19f231dbe3973bba` |
| `FTX-1_MAIN_V0113.SFL` (JP/CHN baseline, matching the local prebuilt MAIN) | `de02ce415b37ca6621ed0bac2f8e7bd63d45f3022a62868598950502ed033f5c` |
| `FTX-1_MAIN_V0113.SFL` (USA, another baseline accepted by the builder) | `d42f7d8614fb346906972ce95d9fc882102867f3ea5a551ea0c37d687d322410` |
| `FTX-1_MAIN_V0113-uv-wide-usa-mars-base.SFL` (optional independent base) | `b4b5ac4b1dca2e7ab5d78de1f3dc2d793e329730bc5635a8b6d2c298fe769417` |

The DISPLAY builder checks the unpacked image SHA-256, original hook bytes, and the seven ranges in the local [protected-range table](DISPLAY_V0110_protected.json). The MAIN builder first checks the full SFL SHA-256, then verifies preimage bytes covered by patches and image bounds. For the standard MAIN build, run `python -B build_fxp_release.py --no-mars`.

Inputs may also remain in another directory. Run this from the repository root:

```sh
python -B build_fxp_release.py --display-stock "/path/to/FTX-1_DISPLAY_V0110.SFL" --main-base "/path/to/FTX-1_MAIN_V0113.SFL" --no-mars
```

An extended MAIN base is used for the optional USA/MARS build and is selected with `--mars-base`. This project's build script applies FXP on top of a base that already contains the corresponding changes.
