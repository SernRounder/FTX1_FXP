#!/usr/bin/env python3
"""Verify gate-aware MAIN SCI1 E9 reception on bilingual MAIN SFLs."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "impl"))
from test_main_sci1_e9_rx import run_regression  # noqa: E402

release_dir = Path(os.environ.get(
    "FSX_MAIN_RX_RELEASE_DIR",
    str(ROOT / "out" / "release-v316k"),
)).resolve()
run_regression(release_dir)
