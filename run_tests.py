"""Run the offline verification suite: host simulator, decoder engine, Unicorn TX/DMA checks, MAIN build.

    python -B run_tests.py [--skip-main] [--only NAME] [--wav-dir DIR]

Each entry is a standalone script in tests/; output is streamed, failures are summarised.

  test_fxp_platform.py     sim harness + SPECTRUM reference plugin (Windows host; zig, Pillow)
  test_cw_skimmer_host.py  CW decoder engine on synthetic audio (zig, numpy)
  test_fxp_tx.py           DISPLAY TX lease / DMA fault paths under Unicorn (unicorn, pyelftools);
                           compiles build/display/fxp_display.elf first -- needs no stock firmware
  test_fxp_main.py         MAIN hook layout + released SFL integrity (stock MAIN SFL + GNU-RX);
                           skipped when stock/FTX-1_MAIN_V0113.SFL is absent
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from fxp_common import BUILD_DIR, STOCK_MAIN_SFL, find_zig  # noqa: E402

TESTS_DIR = ROOT / "tests"
TEST_NAMES = (
    "test_fxp_platform.py",
    "test_cw_skimmer_host.py",
    "test_fxp_tx.py",
    "test_fxp_main.py",
)


def run_script(name: str, *args: str) -> bool:
    print(f"\n===== {name} {' '.join(args)}", flush=True)
    start = time.monotonic()
    result = subprocess.run([sys.executable, "-B", str(TESTS_DIR / name), *args], cwd=ROOT)
    print(f"===== {name}: {'PASS' if result.returncode == 0 else 'FAIL'} ({time.monotonic() - start:.1f} s)", flush=True)
    return result.returncode == 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", action="append", choices=TEST_NAMES, help="run just this test (repeatable)")
    ap.add_argument("--skip-main", action="store_true", help="do not run test_fxp_main.py")
    ap.add_argument("--wav-dir", type=Path, help="16 kHz mono CW recordings for test_cw_skimmer_host.py")
    args = ap.parse_args()
    only = set(args.only or [])
    if "test_fxp_main.py" in only and args.skip_main:
        ap.error("test_fxp_main.py was selected with --skip-main")
    if "test_fxp_main.py" in only and not STOCK_MAIN_SFL.is_file():
        ap.error(f"test_fxp_main.py requires {STOCK_MAIN_SFL.relative_to(ROOT)}")

    results: list[tuple[str, bool]] = []

    if not only or "test_fxp_platform.py" in only:
        if sys.platform == "win32":
            results.append(("test_fxp_platform.py", run_script("test_fxp_platform.py")))
        elif only:
            ap.error("test_fxp_platform.py requires a Windows host")
        else:
            print("[i] test_fxp_platform.py skipped: requires a Windows host")

    if not only or "test_cw_skimmer_host.py" in only:
        wav_args = ("--wav-dir", str(args.wav_dir.resolve())) if args.wav_dir else ()
        results.append(("test_cw_skimmer_host.py", run_script("test_cw_skimmer_host.py", *wav_args)))

    if not only or "test_fxp_tx.py" in only:
        print("[i] compiling build/display/fxp_display.elf for the Unicorn TX test", flush=True)
        from build_fxp_display import compile_display
        compile_display(BUILD_DIR / "display", find_zig())
        results.append(("test_fxp_tx.py", run_script("test_fxp_tx.py")))

    if not only or "test_fxp_main.py" in only:
        if args.skip_main:
            print("\n[i] test_fxp_main.py skipped (--skip-main)")
        elif not STOCK_MAIN_SFL.is_file():
            print(f"\n[i] test_fxp_main.py skipped: {STOCK_MAIN_SFL.relative_to(ROOT)} not present")
        else:
            results.append(("test_fxp_main.py", run_script("test_fxp_main.py")))

    print("\n===== summary")
    for name, ok in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
