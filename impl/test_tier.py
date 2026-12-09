"""Small helpers for cycle-count tiers used by expensive simulator regressions."""
from __future__ import annotations

import os


def test_repeat_count(full_count: int, dev_count: int) -> int:
    tier = os.environ.get("FSX_TEST_TIER", "full").strip().lower()
    if tier not in {"dev", "full"}:
        raise ValueError(f"FSX_TEST_TIER must be 'dev' or 'full', got {tier!r}")
    return dev_count if tier == "dev" else full_count

