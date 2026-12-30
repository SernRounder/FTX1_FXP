#!/usr/bin/env python3
"""Run the build, full-test, English-copy, mutation, and manifest checks."""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import threading
import time
import re
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from test_resources import (available_memory_kib, detect_resource_plan, print_plan,
                            read_test_stats, step_rss_estimate_kib)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PYTHON = Path(sys.executable)
GIB = 1024 ** 3
DEFAULT_MEM_RESERVE_GB = 4.0
MIN_START_EXTRA_GB = 2.0
MAX_CONCURRENT_HEAVY_TASKS = 20
HEAVY_TASK_KINDS = frozenset(("build", "test-case", "audit", "mutation", "snapshot"))


def _mutation_names() -> tuple[str, ...]:
    """Read mutation names from mutation_checks.TARGETS so new mutations are never skipped."""
    import ast
    tree = ast.parse((HERE / "mutation_checks.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and getattr(node.targets[0], "id", "") == "TARGETS"):
            return tuple(ast.literal_eval(node.value))
    raise RuntimeError("mutation_checks.py has no TARGETS table")


MUTATIONS = _mutation_names()


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _heartbeat(completed: str, status: str, steps: dict[str, dict[str, Any]]) -> None:
    pending = [name for name, item in steps.items() if item["status"] in ("pending", "running")]
    next_step = pending[0] if pending else "汇总并交付报告"
    blocker = "无" if status == "success" else ("步骤失败" if status == "failed" else "依赖失败")
    stamp = subprocess.check_output(["date", "+%Y-%m-%d %H:%M:%S"], text=True).strip()
    with (ROOT.parent / "HEARTBEAT.md").open("a", encoding="utf-8") as stream:
        stream.write(f"{stamp} | {completed} {status} | {next_step} | {blocker}\n")


def _mem_available_kib() -> int:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1])
    raise RuntimeError("MemAvailable is unavailable; refusing to start work")


def _process_tree_rss_kib(pid: int) -> int:
    pending = [pid]
    seen: set[int] = set()
    total = 0
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        proc_dir = Path("/proc") / str(current)
        try:
            status = (proc_dir / "status").read_text(encoding="ascii")
            children = (proc_dir / "task" / str(current) / "children").read_text(
                encoding="ascii")
        except OSError:
            continue
        for line in status.splitlines():
            if line.startswith("VmRSS:"):
                try:
                    total += int(line.split()[1])
                except (IndexError, ValueError):
                    pass
                break
        for child in children.split():
            try:
                pending.append(int(child))
            except ValueError:
                continue
    return total


def _address(value: Any) -> int:
    return int(value, 0) if isinstance(value, str) else int(value)


def validate_manifest(path: Path) -> dict[str, Any]:
    """Check one builder manifest's declared write, protected-range, and ID invariants."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != "fsx-r13-display-v1":
        raise ValueError(f"{path}: unsupported manifest schema")
    writes = data.get("writes")
    diffs = data.get("exact_diff_vs_v2_dev")
    protections = data.get("protected_regions")
    if not isinstance(writes, list) or not writes or not isinstance(diffs, list) or not diffs:
        raise ValueError(f"{path}: missing writes or exact_diff_vs_v2_dev")
    write_ranges = [(_address(w["addr"]), _address(w["addr"]) + int(w["size"])) for w in writes]
    diff_ranges = []
    for row in diffs:
        start = _address(row.get("start", row.get("addr")))
        end = _address(row.get("end_exclusive", row.get("end")))
        if end <= start:
            raise ValueError(f"{path}: invalid diff range {row}")
        if not any(start >= w0 and end <= w1 for w0, w1 in write_ranges):
            raise ValueError(f"{path}: diff range {row} is outside registered writes")
        diff_ranges.append((start, end))
    lowest = min(start for start, _ in diff_ranges)
    # Factory image range must remain byte-identical in all declared differences.
    factory_start, factory_end = 0x6052C66A, 0x6052F14A
    if any(start < factory_end and end > factory_start for start, end in diff_ranges):
        raise ValueError(f"{path}: a declared diff intersects the original image range")
    if (not isinstance(protections, list) or len(protections) != 6
            or any(not row.get("unchanged", row.get("matches", False)) for row in protections)):
        raise ValueError(f"{path}: six protected regions were not all verified unchanged")
    output = data.get("output", {})
    sfl_hash = output.get("sfl_sha256")
    if not output.get("crc_matches") or not sfl_hash:
        raise ValueError(f"{path}: output SFL CRC/hash missing or invalid")
    build_id = data.get("sd_payloads", {}).get("APP/UI/BUILD.ID", {})
    if build_id.get("contains_sfl_sha256") != sfl_hash:
        raise ValueError(f"{path}: BUILD.ID does not contain the output SFL SHA-256")
    return {"path": str(path), "language": data.get("language"), "variant": data.get("variant"),
            "lowest_diff_address": f"0x{lowest:08X}", "diff_range_count": len(diff_ranges),
            "write_count": len(writes), "protected_region_count": len(protections),
            "sfl_sha256": sfl_hash, "build_id_matches_sfl": True,
            "crc_matches": output["crc_matches"]}


def validate_release_sha256sums(release_dir: Path) -> dict[str, Any]:
    """Require SHA256SUMS to cover every release file except the sums file itself."""
    release_dir = Path(release_dir)
    sums_path = release_dir / "SHA256SUMS.txt"
    if release_dir.is_symlink() or not release_dir.is_dir():
        raise ValueError(f"{release_dir}: release directory is missing or is a symlink")
    if sums_path.is_symlink() or not sums_path.is_file():
        raise ValueError(f"{sums_path}: SHA256SUMS.txt is missing or is a symlink")

    records: dict[str, str] = {}
    for number, line in enumerate(sums_path.read_text(encoding="utf-8").splitlines(), 1):
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if match is None:
            raise ValueError(f"{sums_path}:{number}: malformed SHA256SUMS entry")
        digest, name = match.groups()
        relative = PurePosixPath(name)
        if (relative.is_absolute() or relative.as_posix() != name
                or not relative.parts or relative.parts[0] != release_dir.name
                or any(part in ("", ".", "..") for part in relative.parts)):
            raise ValueError(f"{sums_path}:{number}: invalid release path {name!r}")
        if name in records:
            raise ValueError(f"{sums_path}:{number}: duplicate release path {name!r}")
        records[name] = digest

    expected: set[str] = set()
    for directory, subdirectories, filenames in os.walk(release_dir, followlinks=False):
        current = Path(directory)
        for name in subdirectories:
            child = current / name
            if child.is_symlink():
                raise ValueError(f"{child}: symlinks are not allowed in release")
        for name in filenames:
            child = current / name
            if child.is_symlink():
                raise ValueError(f"{child}: symlinks are not allowed in release")
            if child == sums_path:
                continue
            if not child.is_file():
                raise ValueError(f"{child}: release entry is not a regular file")
            expected.add(child.relative_to(release_dir.parent).as_posix())

    if not expected:
        raise ValueError(f"{release_dir}: release contains no payload files")
    if set(records) != expected:
        missing = sorted(expected - set(records))
        extra = sorted(set(records) - expected)
        raise ValueError(f"{sums_path}: file list mismatch; missing={missing}, extra={extra}")

    for name, expected_hash in records.items():
        path = release_dir.parent / Path(*PurePosixPath(name).parts)
        actual_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual_hash != expected_hash:
            raise ValueError(f"{sums_path}: SHA-256 mismatch for {name}")
    return {"path": str(sums_path), "file_count": len(records),
            "sha256sums_sha256": hashlib.sha256(sums_path.read_bytes()).hexdigest()}


def validate_build_release_sha256_locks(release_dir: Path,
                                        build_release_path: Path) -> dict[str, Any]:
    """Require the four strict build_release.py locks to match the published SFLs."""
    import ast

    release_dir = Path(release_dir)
    build_release_path = Path(build_release_path)
    mapping = {
        "ZH_MAIN_RELEASE_SHA256": "zh/FTX-1/FTX-1_MAIN_V0113.SFL",
        "ZH_DISPLAY_RELEASE_SHA256": "zh/FTX-1/FTX-1_DISPLAY_V0110.SFL",
        "EN_MAIN_RELEASE_SHA256": "en/FTX-1/FTX-1_MAIN_V0113.SFL",
        "EN_DISPLAY_RELEASE_SHA256": "en/FTX-1/FTX-1_DISPLAY_V0110.SFL",
    }
    if build_release_path.is_symlink() or not build_release_path.is_file():
        raise ValueError(f"{build_release_path}: build_release.py is missing or is a symlink")
    tree = ast.parse(build_release_path.read_text(encoding="utf-8"),
                     filename=str(build_release_path))
    locks: dict[str, str] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name) or target.id not in mapping:
            continue
        try:
            value = ast.literal_eval(node.value)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"{build_release_path}: invalid SHA-256 lock {target.id}") from exc
        if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
            raise ValueError(f"{build_release_path}: invalid SHA-256 lock {target.id}")
        locks[target.id] = value

    missing = sorted(set(mapping) - set(locks))
    if missing:
        raise ValueError(f"{build_release_path}: missing release SHA-256 locks {missing}")
    checked: dict[str, str] = {}
    for name, relative in mapping.items():
        path = release_dir / relative
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"{path}: release SFL is missing or is a symlink")
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if locks[name] != actual:
            raise ValueError(
                f"{build_release_path}: SHA-256 lock mismatch for {relative}: "
                f"{locks[name]} != {actual}")
        checked[relative] = actual
    return {"path": str(build_release_path), "release_dir": str(release_dir),
            "checked_file_count": len(checked), "files": checked}


def _prepare_copy(copy_root: Path) -> None:
    if copy_root.exists():
        for directory, names, filenames in os.walk(copy_root):
            os.chmod(directory, stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)
            for name in filenames:
                os.chmod(Path(directory) / name, stat.S_IRUSR | stat.S_IWUSR)
        shutil.rmtree(copy_root)
    shutil.copytree(ROOT, copy_root, ignore=shutil.ignore_patterns("tmp", "out", "__pycache__", ".git", "release-root"))
    (copy_root / "apps/tmp").mkdir(parents=True, exist_ok=True)
    if (ROOT / "apps/tmp/sq9pd-v35").is_dir():
        shutil.copytree(ROOT / "apps/tmp/sq9pd-v35", copy_root / "apps/tmp/sq9pd-v35")
    else:
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        from v3_test_support import ensure_sq9pd_display_sfl
        en_sfl = ensure_sq9pd_display_sfl(ROOT)
        if en_sfl is not None and en_sfl.is_file():
            dst_sq = copy_root / "apps/tmp/sq9pd-v35/FTX-1_DISPLAY_V0110.SFL"
            dst_sq.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(en_sfl, dst_sq)
    (copy_root / "tmp").mkdir(exist_ok=True)
    (copy_root / "out").mkdir(exist_ok=True)


def _stage_english_output(copy_root: Path) -> dict[str, str]:
    source = ROOT / "out/en"
    target = copy_root / "out/en"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)
    independent = copy_root / "out/FTX-1_DISPLAY_V0110.SFL"
    shared = source / "FTX-1_DISPLAY_V0110.SFL"
    copied = target / "FTX-1_DISPLAY_V0110.SFL"
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    hashes = {"independent_en": digest(independent), "workspace_en": digest(shared), "staged_en": digest(copied)}
    if len(set(hashes.values())) != 1:
        raise ValueError(f"English SFL differs between independent and workspace builds: {hashes}")
    return hashes


def _warm_snapshot_fixture(fixture_root: Path) -> int:
    if os.environ.get("FSX_NO_SNAPSHOT") == "1":
        return 0
    impl_dir = fixture_root / "impl"
    if not impl_dir.is_dir():
        raise RuntimeError(f"snapshot fixture has no impl directory: {impl_dir}")
    if str(impl_dir) in sys.path:
        sys.path.remove(str(impl_dir))
    sys.path.insert(0, str(impl_dir))
    import test_fsx_r9

    captures, restores = test_fsx_r9.warm_desktop_snapshot()
    print(f"desktop snapshot warmup: captures={captures} restores={restores}", flush=True)
    return 0


def _internal(action: str, copy_root: Path) -> int:
    if action == "prepare-copy":
        _prepare_copy(copy_root)
        return 0
    if action == "snapshot-warmup":
        return _warm_snapshot_fixture(copy_root)
    if action == "stage-english":
        print(json.dumps(_stage_english_output(copy_root), sort_keys=True))
        return 0
    if action == "manifest-check":
        result = [validate_manifest(ROOT / "out/FSX-R9-manifest.json"),
                  validate_manifest(ROOT / "out/en/FSX-R9-manifest.json")]
        _atomic_json(ROOT / "tmp/pipeline/manifest-check.json", {"manifests": result})
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if action == "release-sums-check":
        tools_dir = str(ROOT / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        from check_release_file_list import validate_release_file_list

        result = {
            "merge_release": validate_release_sha256sums(ROOT / "release"),
            "release_root": validate_release_sha256sums(ROOT / "release-root" / "release"),
            "release_file_list": validate_release_file_list(ROOT),
            "merge_release_build_locks": validate_build_release_sha256_locks(
                ROOT / "release", ROOT / "tools" / "build_release.py"),
            "release_root_build_locks": validate_build_release_sha256_locks(
                ROOT / "release-root" / "release",
                ROOT / "release-root" / "tools" / "build_release.py"),
        }
        _atomic_json(ROOT / "tmp/pipeline/release-sums-check.json", result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    raise ValueError(f"unknown internal action {action}")


def _step_defs(copy_root: Path, state_dir: Path,
               affected_cases: set[str] | None = None,
               include_audits: bool = True) -> dict[str, dict[str, Any]]:
    py = str(PYTHON)
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import run_tests
    from mutation_checks import TARGETS

    full_cases = run_tests._collect_full_cases(HERE)
    platform_cases = run_tests._tier_cases(HERE, full_cases, "platform")
    app_cases = run_tests._tier_cases(HERE, full_cases, "apps")
    if affected_cases is not None:
        platform_cases = [case for case in platform_cases if case in affected_cases]
        app_cases = [case for case in app_cases if case in affected_cases]
    full_copy_root = state_dir / "w10-full-copy-w8d"

    def command(*args: str, cwd: Path = ROOT, kind: str = "command",
                workspace: str | None = None, case: str | None = None,
                category: str | None = None) -> dict[str, Any]:
        return {"argv": [py, "-u", *args], "cwd": str(cwd), "slots": 1,
                "kind": kind, "workspace": workspace, "case": case, "category": category}

    def helper(action: str, target_root: Path = copy_root) -> dict[str, Any]:
        return command(str(HERE / "verify_pipeline.py"), "_internal", action,
                       "--copy-root", str(target_root))

    w10_full_swap_cases = {
        "test_fsx_r9.FSXR9FullTests.test_100_w10_full_swap_pending_page_flip_presents_one_complete_frame",
        "test_fsx_r9.FSXR9FullTests.test_101_w10_cold_page_flip_presents_complete_frame_after_swap",
        "test_fsx_r9.FSXR9FullTests.test_102_w10_full_swap_pending_back_and_forth_pages_are_atomic",
        "test_fsx_r9.FSXR9FullTests.test_103_w10_fb1_not_borrowed_when_swap_is_not_ready",
        "test_fsx_r9.FSXR9FullTests.test_104_w10_fb1_not_borrowed_during_async_restore",
    }
    smoke_cases = [case for case in run_tests.SMOKE_CASES if case != "audit_r9.py"]
    unknown = sorted(set(smoke_cases) - set(full_cases))
    if unknown:
        raise RuntimeError("Unknown smoke cases: " + ", ".join(unknown))
    if affected_cases is not None:
        smoke_cases = [case for case in smoke_cases if case in affected_cases]

    need_smoke = affected_cases is None or bool(smoke_cases)
    need_w10 = affected_cases is None or bool(set(platform_cases) & w10_full_swap_cases)
    snapshot_enabled = os.environ.get("FSX_NO_SNAPSHOT") != "1"
    main_snapshot_cases = set(platform_cases) | set(app_cases)
    main_snapshot_cases &= run_tests.SNAPSHOT_SAFE_CASES
    english_snapshot_cases = set(smoke_cases) & run_tests.SNAPSHOT_SAFE_CASES
    need_main_snapshot = snapshot_enabled and bool(main_snapshot_cases)
    need_english_snapshot = snapshot_enabled and bool(english_snapshot_cases)

    steps: dict[str, dict[str, Any]] = {
        "build-zh": {"deps": [], **command("impl/build_r9.py", kind="build"),
                     "env": {"FSX_SWAP_LEAN": "1"}},
        # Both language builds share apps/tmp and tmp/probe-build scratch files.
        "build-en": {"deps": ["build-zh"],
                     **command("impl/build_r9.py", "--lang", "en", "--output-dir", "out/en", kind="build"),
                     "env": {"FSX_SWAP_LEAN": "1"}},
        "manifest-check": {"deps": ["build-zh", "build-en"],
                           **{**helper("manifest-check"), "kind": "internal"}},
        "release-sums-check": {"deps": ["build-zh", "build-en"],
                               **{**helper("release-sums-check"), "kind": "internal"}},
    }
    if need_smoke:
        steps.update({
            "prepare-en-copy": {"deps": [], **{**helper("prepare-copy"), "kind": "internal"}},
            "english-copy-build": {"deps": ["prepare-en-copy", "build-en"],
                                   **command("impl/build_r9.py", "--lang", "en", "--output-dir", "out",
                                             cwd=copy_root, kind="build"),
                                   "env": {"FSX_SWAP_LEAN": "1"}},
            "stage-english": {"deps": ["english-copy-build"],
                              **{**helper("stage-english"), "kind": "internal"}},
        })
    if need_w10:
        steps["prepare-w10-full-copy"] = {
            "deps": [], **{**helper("prepare-copy", full_copy_root), "kind": "internal"}}
        steps["build-w10-full-zh"] = {
            "deps": ["prepare-w10-full-copy"],
            **command("impl/build_r9.py", cwd=full_copy_root, kind="build"),
            "env": {"FSX_SWAP_LEAN": "0"},
        }
    if need_main_snapshot:
        warmup = helper("snapshot-warmup", ROOT)
        warmup.update(kind="snapshot", deps=["build-zh", "build-en"], priority=100,
                      estimate_case=sorted(main_snapshot_cases)[0],
                      env={"FSX_SWAP_LEAN": "1"})
        steps["snapshot-warmup"] = warmup
    if need_english_snapshot:
        warmup = command(str(HERE / "verify_pipeline.py"), "_internal", "snapshot-warmup",
                         "--copy-root", str(copy_root), cwd=ROOT,
                         kind="snapshot", workspace="english", category="snapshot")
        warmup.update(deps=["stage-english"], priority=100,
                      estimate_case=sorted(english_snapshot_cases)[0],
                      env={"FSX_SWAP_LEAN": "1"})
        steps["snapshot-warmup-english"] = warmup

    for case in platform_cases:
        key = f"test-platform::{case}"
        if case in w10_full_swap_cases:
            steps[key] = {"deps": ["build-w10-full-zh"],
                          **command(kind="test-case", workspace="w10-full", case=case,
                                    category="platform", cwd=full_copy_root),
                          "env": {"FSX_SWAP_LEAN": "0"}}
        else:
            deps = ["build-zh", "build-en"]
            if need_main_snapshot and case in run_tests.SNAPSHOT_SAFE_CASES:
                deps.append("snapshot-warmup")
            steps[key] = {"deps": deps,
                          **command(kind="test-case", workspace="main", case=case, category="platform"),
                          "env": {"FSX_SWAP_LEAN": "1"}}
    for case in app_cases:
        deps = ["build-zh", "build-en"]
        if need_main_snapshot and case in run_tests.SNAPSHOT_SAFE_CASES:
            deps.append("snapshot-warmup")
        steps[f"test-apps::{case}"] = {
            "deps": deps,
            **command(kind="test-case", workspace="main", case=case, category="apps"),
            "env": {"FSX_SWAP_LEAN": "1"},
        }
    if include_audits:
        # Keep the independent audit in the same queue as tests and mutations.
        for suite_name in ("platform", "apps"):
            key = f"audit-{suite_name}"
            steps[key] = {"deps": ["build-zh", "build-en"],
                          **command(kind="audit", workspace="main", case="audit_r9.py", category=suite_name),
                          "env": {"FSX_SWAP_LEAN": "1"}}
    if need_smoke:
        for case in smoke_cases:
            deps = ["stage-english"]
            if need_english_snapshot and case in run_tests.SNAPSHOT_SAFE_CASES:
                deps.append("snapshot-warmup-english")
            steps[f"test-smoke::{case}"] = {
                "deps": deps,
                **command(kind="test-case", workspace="english", case=case, category="smoke"),
                "env": {"FSX_SWAP_LEAN": "1"},
            }
        if include_audits:
            steps["audit-smoke"] = {
                "deps": ["stage-english"],
                **command(kind="audit", workspace="english", case="audit_r9.py", category="smoke"),
                "env": {"FSX_SWAP_LEAN": "1"},
            }
    for name in MUTATIONS:
        mutation_case = TARGETS[name][0]
        if affected_cases is not None and mutation_case not in affected_cases:
            continue
        result_file = state_dir / f"mutation-{name}.json"
        steps[f"mutation-{name}"] = {"deps": ["build-zh", "build-en"], **command(
            "impl/mutation_checks.py", name,
            "--result-file", str(result_file), kind="mutation"),
            "env": {"FSX_BUILD_CCACHE": "1"}}
        steps[f"mutation-{name}"]["estimate_case"] = mutation_case
        steps[f"mutation-{name}"]["mutation_result_file"] = str(result_file)
    return steps


def _block_failed_dependencies(steps: dict[str, dict[str, Any]],
                              status: dict[str, dict[str, Any]]) -> bool:
    changed = False
    for name, spec in steps.items():
        item = status[name]
        if item["status"] != "pending":
            continue
        dep_states = [status[dep]["status"] for dep in spec.get("deps", [])]
        if any(dep in ("failed", "blocked") for dep in dep_states):
            item.update(status="blocked", ended_at=_now(), returncode=None)
            changed = True
    return changed


def _ready_tasks(steps: dict[str, dict[str, Any]],
                 status: dict[str, dict[str, Any]]) -> list[str]:
    ready = [name for name, spec in steps.items()
             if status[name]["status"] == "pending"
             and all(status[dep]["status"] == "success" for dep in spec.get("deps", []))]
    ready.sort(key=lambda name: (
        -float(steps[name].get("priority", 0)),
        -float(status[name]["estimated_duration_seconds"]),
        name,
    ))
    return ready


def _next_ready_task(steps: dict[str, dict[str, Any]],
                     status: dict[str, dict[str, Any]],
                     active: dict[str, dict[str, Any]], free_slots: list[int],
                     active_slots: int, jobs: int, reserve_kib: int,
                     get_available_memory: Callable[[], int],
                     estimated_rss: Callable[[dict[str, Any]], int],
                     min_start_extra_kib: int,
                     on_memory_sample: Callable[[int], None] | None = None
                     ) -> tuple[str, int, int] | None:
    heavy_active = sum(
        1 for active_name in active
        if steps[active_name].get("kind") in HEAVY_TASK_KINDS
    )
    for name in _ready_tasks(steps, status):
        spec = steps[name]
        if spec.get("workspace") == "english":
            english_active = sum(
                1 for active_name in active
                if steps[active_name].get("workspace") == "english"
            )
            if english_active >= min(2, jobs):
                continue
        if (spec.get("kind") in HEAVY_TASK_KINDS
                and heavy_active >= MAX_CONCURRENT_HEAVY_TASKS):
            continue
        slots = int(spec["slots"])
        # Keep the highest-priority task at the head when it cannot fit. This
        # prevents a stream of smaller tasks from starving a multi-slot task.
        if active_slots + slots > jobs or not free_slots:
            break
        available = get_available_memory()
        if on_memory_sample is not None:
            on_memory_sample(available)
        expected = estimated_rss(spec)
        if available < reserve_kib + max(min_start_extra_kib, expected):
            continue
        return name, available, expected
    return None


def _worker_result_or_crash(record: dict[str, Any] | None,
                            case: str) -> dict[str, Any]:
    if record is not None:
        return record
    return {"case": case, "status": "crash", "test_s": None, "peak_rss_kb": None}


def _resolve_external_inputs() -> tuple[bool, dict[str, str]]:
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    from v3_test_support import (
        ensure_sq9pd_display_sfl,
        resolve_fonts_dir,
        resolve_stock_display_sfl,
        resolve_zh_baseline_sfl,
        resolve_zig,
    )

    resolved: dict[str, str] = {}
    stock_sfl = resolve_stock_display_sfl(ROOT)
    en_sfl = ensure_sq9pd_display_sfl(ROOT)
    if stock_sfl is None or en_sfl is None:
        print("ERROR: missing official DISPLAY V0110 SFL; set FSX_STOCK_BASELINE_SFL to the official baseline",
              flush=True)
        return False, resolved
    resolved["FSX_STOCK_BASELINE_SFL"] = str(stock_sfl.resolve())
    resolved["FSX_EN_BASELINE_SFL"] = str(en_sfl.resolve())

    zh_sfl = resolve_zh_baseline_sfl(ROOT)
    if zh_sfl is None:
        print("ERROR: missing Chinese baseline SFL; set FSX_ZH_BASELINE_SFL to the release Chinese baseline",
              flush=True)
        return False, resolved
    resolved["FSX_ZH_BASELINE_SFL"] = str(zh_sfl.resolve())

    fonts_dir = resolve_fonts_dir(ROOT)
    if fonts_dir is not None:
        resolved["FSX_FONTS_DIR"] = str(fonts_dir.resolve())
        if not (fonts_dir / "NotoSansCJK-Regular.ttc").is_file():
            print(f"ERROR: NotoSansCJK-Regular.ttc missing in FSX_FONTS_DIR ({fonts_dir})", flush=True)
            return False, resolved
    else:
        cjk_candidates = (
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        )
        if not any(Path(p).is_file() for p in cjk_candidates):
            print("ERROR: missing NotoSansCJK-Regular.ttc; set FSX_FONTS_DIR to the locked font directory", flush=True)
            return False, resolved

    zig = resolve_zig(ROOT)
    if zig is not None:
        resolved["FXP_ZIG"] = str(zig.resolve())
    if shutil.which("clang") is None and zig is None:
        print("ERROR: missing clang/ld.lld or zig; set FXP_ZIG to the locked Zig toolchain", flush=True)
        return False, resolved
    return True, resolved


def run_pipeline(state_file: Path, jobs: int | None, retry_state: Path | None = None,
                 mem_reserve_gb: float | None = None, assume_cpus: int | None = None,
                 assume_mem_gb: float | None = None, plan_only: bool = False,
                 affected_files: list[str] | None = None) -> int:
    if jobs is not None and jobs < 1:
        raise ValueError("--jobs must be at least 1")
    if mem_reserve_gb is not None and mem_reserve_gb < 0:
        raise ValueError("--mem-reserve-gb must be non-negative")

    # The user-requested scratch variables are kept at the W7 workspace tmp root;
    # builders may use FSX_TMP_BUILD_ROOT below for their private subdirectories.
    task_tmp = (ROOT.parent / "tmp").resolve()
    task_tmp.mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(task_tmp)
    os.environ["FSX_TASK_TMPDIR"] = str(task_tmp)
    os.environ.setdefault("FSX_SFL_CACHE_DIR", str(task_tmp / "sfl-cache"))
    os.environ.setdefault("FSX_DESKTOP_SNAPSHOT_CACHE_DIR",
                          str(task_tmp / "desktop-snapshots"))
    os.environ["FSX_TEST_TIER"] = "full"
    # Worker sandboxes do not carry release/; MAIN RX contracts read the published SFLs.
    os.environ.setdefault("FSX_MAIN_RX_RELEASE_DIR", str((ROOT / "release").resolve()))

    scratch = ROOT / "tmp" / "pipeline" / f"{state_file.stem}-{os.getpid()}"
    copy_root = scratch / "english-copy-w8d"
    full_copy_root = scratch / "w10-full-copy-w8d"
    affected_plan = None
    selected_cases = None
    include_audits = True
    if affected_files is not None:
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        import run_tests
        affected_plan = run_tests._plan_affected_files(
            HERE, affected_files, run_tests._load_impact(HERE),
            run_tests._collect_full_cases(HERE))
        selected_cases = set(affected_plan["selected_cases"])
        include_audits = bool(
            affected_plan["fallback_full"]
            or "impl/audit_r9.py" in affected_plan["changed_files"])
    steps = _step_defs(copy_root, scratch, selected_cases, include_audits)
    old_state: dict[str, Any] = {}
    if state_file.is_file():
        try:
            old_state = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            old_state = {}
    retry: dict[str, Any] = {}
    if retry_state is not None:
        try:
            retry = json.loads(retry_state.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            retry = {}
    retry_steps = retry.get("steps", {})
    history_steps = old_state.get("steps", {})
    for name, spec in steps.items():
        prior_rows = (retry_steps.get(name, {}), history_steps.get(name, {}))
        peaks = []
        for row in prior_rows:
            if not isinstance(row, dict):
                continue
            try:
                peak = int(row.get("peak_rss_kb") or row.get("observed_peak_rss_kb") or 0)
            except (TypeError, ValueError):
                continue
            if peak > 0:
                peaks.append(peak)
        if peaks:
            spec["historical_rss_kb"] = max(peaks)
    workload = [str(spec.get("case")) for spec in steps.values()
                if spec.get("kind") in ("test-case", "audit") and spec.get("case")]
    # Build, copy, and firmware mutation steps use their own history or the 1 GiB fallback.
    resource_plan = detect_resource_plan(
        stats_path=HERE / "test_stats.json",
        workload_cases=workload,
        history_state_paths=(state_file, retry_state) if retry_state is not None else (state_file,),
        jobs_override=jobs,
        mem_reserve_gb=mem_reserve_gb,
        assume_cpus=assume_cpus,
        assume_mem_gb=assume_mem_gb,
    )
    print_plan(resource_plan)
    if plan_only:
        print(f"PIPELINE_PLAN tasks={len(steps)} cases={sum(s.get('kind') == 'test-case' for s in steps.values())} "
              f"mutations={sum(s.get('kind') == 'mutation' for s in steps.values())} jobs={resource_plan.jobs}")
        if affected_plan is not None:
            print(json.dumps(affected_plan, ensure_ascii=False, indent=2))
        return 0

    ready, external_env = _resolve_external_inputs()
    if not ready:
        print("ERROR: verify_pipeline requires every official DISPLAY baseline, language baseline, "
              "font, and firmware toolchain input; pipeline was not started.", flush=True)
        return 1
    jobs = resource_plan.jobs
    mem_reserve_gb = resource_plan.reserve_kib / (1024 * 1024)
    reserve_kib = resource_plan.reserve_kib
    scratch.mkdir(parents=True, exist_ok=True)
    (scratch / "logs").mkdir(parents=True, exist_ok=True)

    test_stats = read_test_stats(HERE / "test_stats.json")
    status: dict[str, dict[str, Any]] = {}
    for name, spec in steps.items():
        old = retry_steps.get(name, {})
        duration = old.get("duration_seconds") if old else None
        if duration is None:
            duration = history_steps.get(name, {}).get("duration_seconds")
        estimate = float(duration or 60.0)
        if spec.get("kind") in ("test-case", "audit"):
            estimate = float(test_stats.get(str(spec.get("case")), {}).get("test_s") or estimate)
        elif spec.get("estimate_case"):
            estimate = float(test_stats.get(str(spec["estimate_case"]), {}).get("test_s") or estimate)
        status[name] = {
            "status": "success" if old.get("status") == "success" else "pending",
            "started_at": old.get("started_at"), "ended_at": old.get("ended_at"),
            "duration_seconds": old.get("duration_seconds") if old.get("status") == "success" else None,
            "returncode": old.get("returncode") if old.get("status") == "success" else None,
            "log": old.get("log") if old.get("status") == "success" else None,
            "slots": spec["slots"], "kind": spec["kind"], "category": spec.get("category"),
            "case": spec.get("case"), "estimated_duration_seconds": round(estimate, 2),
        }

    started = time.monotonic()
    state: dict[str, Any] = {
        "suite": "verify-pipeline", "started_at": _now(), "jobs": jobs,
        "resource_plan": resource_plan.to_dict(),
        "memavailable_start_kib": available_memory_kib(), "steps": status,
        "mem_reserve_gb": mem_reserve_gb,
        "mem_start_threshold_gb": mem_reserve_gb + MIN_START_EXTRA_GB,
        "heavy_task_kinds": sorted(HEAVY_TASK_KINDS),
        "heavy_task_limit": MAX_CONCURRENT_HEAVY_TASKS,
        "heavy_task_concurrency_peak": 0,
        "actual_concurrency_peak": 0,
        "case_results": {},
        "note": "统一单任务池：构建、逐用例测试、独立英文构建、审计和变异均共享自适应槽位；smoke 已拆为单用例任务。",
    }
    active: dict[str, dict[str, Any]] = {}
    free_slots = list(range(jobs))
    slot_busy_seconds = [0.0] * jobs
    active_slots = 0
    lowest_mem = state["memavailable_start_kib"]
    def record_memory_sample(available: int) -> None:
        nonlocal lowest_mem
        lowest_mem = min(lowest_mem, available)

    last_state_write = time.monotonic()
    cpu_sampler = PipelineCpuSampler(resource_plan.effective_cpus)

    def save() -> None:
        state["updated_at"] = _now()
        state["elapsed_seconds"] = round(time.monotonic() - started, 2)
        state["memavailable_min_kib"] = lowest_mem
        now = time.monotonic()
        for item in status.values():
            if item["status"] == "running" and "_start_mono" in item:
                item["elapsed_seconds_live"] = round(now - item["_start_mono"], 1)
        _atomic_json(state_file, state)

    def estimated_rss_kib(spec: dict[str, Any]) -> int:
        return step_rss_estimate_kib(spec, test_stats, 1024 * 1024)

    def worker_impl(workspace: str, slot: int) -> Path:
        workspace_roots = {
            "main": ROOT,
            "english": copy_root,
            "w10-full": full_copy_root,
        }
        source_impl = workspace_roots[workspace] / "impl"
        target = scratch / "worker-sandboxes" / f"{state_file.stem}-{os.getpid()}" / workspace / f"worker-{slot}"
        impl_path = target / "impl"
        if not impl_path.is_dir():
            if target.exists():
                shutil.rmtree(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            if str(HERE) not in sys.path:
                sys.path.insert(0, str(HERE))
            import run_tests
            run_tests._copy_sandbox(source_impl, target)
        return impl_path

    def launch_argv(spec: dict[str, Any], slot: int) -> tuple[list[str], Path]:
        cwd = Path(spec["cwd"])
        kind = spec["kind"]
        if kind == "test-case":
            impl_path = worker_impl(str(spec["workspace"]), slot)
            command = [str(PYTHON), "-u", str(HERE / "run_tests.py"),
                       "--worker-case", str(spec["case"]), "--impl-dir", str(impl_path)]
            cwd = impl_path
        elif kind == "audit":
            impl_path = worker_impl(str(spec["workspace"]), slot)
            command = [str(PYTHON), "-u", str(HERE / "run_tests.py"),
                       "--worker-audit", "--impl-dir", str(impl_path)]
            cwd = impl_path
        else:
            command = list(spec["argv"])
        ulimit_kb = int(os.environ.get("FSX_TEST_ULIMIT_KB", "16000000"))
        return ["bash", "-c", f"ulimit -v {ulimit_kb}; exec \"$@\"", "pipeline-ulimit", *command], cwd

    def task_environment(spec: dict[str, Any]) -> dict[str, str]:
        env = os.environ.copy()
        env["TMPDIR"] = str(task_tmp)
        env["FSX_TASK_TMPDIR"] = str(task_tmp)
        env["FSX_TMP_BUILD_ROOT"] = str(Path(spec["cwd"]) / "tmp")
        env.setdefault("FSX_PATCH_DATA_ROOT", str(ROOT / "release-inputs/vendor/recipes"))
        env.setdefault("FSX_FXP_ROOT", str(ROOT / "release-inputs/vendor/fxp"))
        env.update(external_env)
        env["FSX_TEST_MEM_RESERVE_GB"] = str(mem_reserve_gb)
        env["FSX_TEST_TIER"] = "full"
        env["FSX_TEST_JOBS"] = str(jobs)
        env["FSX_RESOURCE_PLAN_PRINTED"] = "1"
        workspace_root = Path(spec["cwd"])
        if workspace_root in (copy_root, full_copy_root):
            copy_en_sfl = workspace_root / "apps/tmp/sq9pd-v35/FTX-1_DISPLAY_V0110.SFL"
            if copy_en_sfl.is_file():
                env["FSX_EN_BASELINE_SFL"] = str(copy_en_sfl)
        env.update({str(key): str(value) for key, value in spec.get("env", {}).items()})
        return env

    def worker_record(log_path: Path, expected_case: str) -> dict[str, Any] | None:
        for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("@@TESTOPT_CASE@@"):
                try:
                    row = json.loads(line[len("@@TESTOPT_CASE@@"):])
                except json.JSONDecodeError:
                    continue
                if row.get("case") == expected_case:
                    return row
        return None

    save()
    cpu_sampler.start()
    try:
        while True:
            available = available_memory_kib()
            lowest_mem = min(lowest_mem, available)

            for name, running in list(active.items()):
                proc = running["proc"]
                running["observed_peak_rss_kb"] = max(
                    int(running.get("observed_peak_rss_kb", 0)),
                    _process_tree_rss_kib(proc.pid),
                )
                code = proc.poll()
                if code is None:
                    continue
                spec = steps[name]
                item = status[name]
                elapsed = round(time.monotonic() - item["_start_mono"], 2)
                log_handle = running["log_handle"]
                log_handle.close()
                test_row = None
                task_ok = code == 0
                if spec["kind"] in ("test-case", "audit"):
                    raw_test_row = worker_record(Path(item["log"]), str(spec["case"]))
                    if raw_test_row is None:
                        task_ok = False
                    test_row = _worker_result_or_crash(raw_test_row, str(spec["case"]))
                    if test_row.get("status") != "pass":
                        task_ok = False
                    item["test_s"] = test_row.get("test_s")
                    item["test_peak_rss_kb"] = test_row.get("peak_rss_kb")
                    item["test_status"] = test_row.get("status")
                    if test_row is not None and spec["kind"] == "test-case":
                        test_stats[str(spec["case"])] = {
                            "test_s": float(test_row.get("test_s") or elapsed),
                            "peak_rss_kb": int(test_row.get("peak_rss_kb") or 0),
                        }
                        _atomic_json(HERE / "test_stats.json", {"version": 1, "cases": test_stats})
                if spec["kind"] == "mutation":
                    result_path = Path(spec["mutation_result_file"])
                    caught = False
                    if result_path.is_file():
                        try:
                            records = json.loads(result_path.read_text(encoding="utf-8"))
                            caught = bool(records) and all(row.get("caught") is True for row in records)
                        except (OSError, json.JSONDecodeError, AttributeError):
                            caught = False
                    item["mutation_caught"] = caught
                    task_ok = task_ok and caught

                observed_peak = int(running.get("observed_peak_rss_kb", 0))
                item["observed_peak_rss_kb"] = observed_peak
                if test_row is not None:
                    observed_peak = max(
                        observed_peak,
                        int(test_row.get("peak_rss_kb") or 0),
                    )
                item["peak_rss_kb"] = observed_peak or None
                slot = int(running["slot"])
                slot_busy_seconds[slot] += elapsed
                active_slots -= int(spec["slots"])
                free_slots.append(slot)
                del active[name]
                item.update(status="success" if task_ok else "failed", ended_at=_now(),
                            duration_seconds=elapsed, returncode=code,
                            ended_elapsed_seconds=round(time.monotonic() - started, 2))
                item.pop("_start_mono", None)
                item.pop("elapsed_seconds_live", None)
                if test_row is not None:
                    item["actual_concurrency"] = int(item.get("actual_concurrency", 1))
                    state["case_results"][name] = {
                        "case": spec["case"], "status": test_row.get("status"),
                        "test_s": test_row.get("test_s"), "peak_rss_kb": test_row.get("peak_rss_kb"),
                        "desktop_snapshot_captures": test_row.get("desktop_snapshot_captures", 0),
                        "desktop_snapshot_restores": test_row.get("desktop_snapshot_restores", 0),
                        "sfl_transform_cache_hits": test_row.get("sfl_transform_cache_hits", 0),
                        "sfl_payload_cache_hits": test_row.get("sfl_payload_cache_hits", 0),
                        "actual_concurrency": item["actual_concurrency"],
                        "task": name, "category": spec.get("category"),
                    }
                print(f"[{_now()}] END {name} result={'ok' if task_ok else 'failed'} "
                      f"duration={elapsed:.1f}s active={active_slots}", flush=True)
                _heartbeat(name, item["status"], status)
                save()

            terminal = ("success", "failed", "blocked")
            if all(item["status"] in terminal for item in status.values()):
                break

            changed = _block_failed_dependencies(steps, status)
            launched = False
            while True:
                candidate = _next_ready_task(
                    steps, status, active, free_slots, active_slots, jobs, reserve_kib,
                    available_memory_kib, estimated_rss_kib,
                    int(MIN_START_EXTRA_GB * 1024 * 1024), record_memory_sample,
                )
                if candidate is None:
                    break
                name, available, expected = candidate
                spec = steps[name]
                lowest_mem = min(lowest_mem, available)
                slots = int(spec["slots"])
                slot = free_slots.pop(0)
                argv, cwd = launch_argv(spec, slot)
                log_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", name)[:180]
                log_path = scratch / "logs" / f"{log_name}.log"
                log_path.parent.mkdir(parents=True, exist_ok=True)
                env = task_environment(spec)
                log_handle = log_path.open("w", encoding="utf-8")
                concurrency = active_slots + slots
                print(f"[{_now()}] START {name} slot={slot} concurrency={concurrency}/{jobs} "
                      f"rss_est={expected / 1024 / 1024:.2f}GiB "
                      f"MemAvailable={available / 1024 / 1024:.1f}GiB", flush=True)
                try:
                    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdout=log_handle,
                                            stderr=subprocess.STDOUT, text=True)
                except BaseException:
                    log_handle.close()
                    free_slots.append(slot)
                    raise
                now = time.monotonic()
                status[name].update(status="running", started_at=_now(), _start_mono=now,
                                    started_elapsed_seconds=round(now - started, 2),
                                    log=str(log_path), returncode=None,
                                    actual_concurrency=concurrency, worker_slot=slot,
                                    estimated_rss_kb=expected)
                active[name] = {"proc": proc, "slot": slot, "log_handle": log_handle}
                active_slots += slots
                heavy_active = sum(
                    1 for active_name in active
                    if steps[active_name].get("kind") in HEAVY_TASK_KINDS
                )
                state["heavy_task_concurrency_peak"] = max(
                    state["heavy_task_concurrency_peak"], heavy_active
                )
                state["actual_concurrency_peak"] = max(state["actual_concurrency_peak"], active_slots)
                launched = True
                changed = True
                save()

            if not active and not launched and not changed:
                available = available_memory_kib()
                pending = [name for name, item in status.items() if item["status"] == "pending"]
                if pending and available < reserve_kib + int(MIN_START_EXTRA_GB * 1024 * 1024):
                    print(f"WAIT memory gate: MemAvailable={available / 1024 / 1024:.1f}GiB "
                          f"reserve={mem_reserve_gb:.1f}GiB", flush=True)
                    time.sleep(5)
                    continue
                if pending:
                    raise RuntimeError("pipeline has pending tasks with no runnable dependency")
            if time.monotonic() - last_state_write >= 5:
                save()
                last_state_write = time.monotonic()
            if active and not launched and not changed:
                time.sleep(0.25)
            elif not launched:
                time.sleep(0.05)
    finally:
        cpu_sampler.stop()

    for item in status.values():
        item.pop("_start_mono", None)
    state["ended_at"] = _now()
    state["elapsed_seconds"] = round(time.monotonic() - started, 2)
    state["serial_reference_seconds"] = round(sum(
        float(item.get("duration_seconds") or 0) for item in status.values()), 2)
    state["system_cpu_avg_pct"] = cpu_sampler.cpu_avg_pct
    state["system_cpu_peak_pct"] = cpu_sampler.cpu_peak_pct
    state["system_cpu_avg_busy_cores"] = round(resource_plan.effective_cpus * cpu_sampler.cpu_avg_pct / 100.0, 2)
    state["worker_slots"] = [
        {"slot": slot, "busy_s": round(busy, 2),
         "utilization_pct": round(100.0 * busy / max(0.001, state["elapsed_seconds"]), 1)}
        for slot, busy in enumerate(slot_busy_seconds)
    ]
    state["dependency_critical_path_seconds"] = round(_dependency_critical_path(steps, status), 2)
    state["result"] = "success" if all(item["status"] == "success" for item in status.values()) else "failed"
    state["failed_steps"] = [name for name, item in status.items() if item["status"] == "failed"]
    state["blocked_steps"] = [name for name, item in status.items() if item["status"] == "blocked"]
    _write_suite_results(state, steps, status, scratch, state_file, copy_root)
    save()
    _print_summary(state)
    return 0 if state["result"] == "success" else 1


def _system_cpu_ticks() -> tuple[int, int] | None:
    try:
        fields = Path("/proc/stat").read_text(encoding="ascii").splitlines()[0].split()[1:]
        values = [int(value) for value in fields]
        return sum(values), values[3] + (values[4] if len(values) > 4 else 0)
    except (OSError, ValueError, IndexError):
        return None


class PipelineCpuSampler:
    """Sample aggregate system CPU load every five seconds during a full run."""
    def __init__(self, effective_cpus: float) -> None:
        self.effective_cpus = effective_cpus
        self.cpu_pct_sum = 0.0
        self.cpu_peak_pct = 0.0
        self.samples = 0
        self._last = _system_cpu_ticks()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _sample_once(self) -> None:
        current = _system_cpu_ticks()
        if self._last and current:
            total = current[0] - self._last[0]
            idle = current[1] - self._last[1]
            if total > 0:
                pct = min(100.0, max(0.0, 100.0 * (total - idle) / total))
                self.cpu_pct_sum += pct
                self.cpu_peak_pct = max(self.cpu_peak_pct, pct)
                self.samples += 1
        self._last = current

    def _sample(self) -> None:
        while not self._stop.wait(5.0):
            self._sample_once()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join()
        self._sample_once()

    @property
    def cpu_avg_pct(self) -> float:
        return self.cpu_pct_sum / self.samples if self.samples else 0.0


def _dependency_critical_path(steps: dict[str, dict[str, Any]],
                              status: dict[str, dict[str, Any]]) -> float:
    memo: dict[str, float] = {}

    def visit(name: str) -> float:
        if name in memo:
            return memo[name]
        item = status[name]
        duration = float(item.get("duration_seconds") or 0.0)
        previous = max((visit(dep) for dep in steps[name].get("deps", [])), default=0.0)
        memo[name] = previous + duration
        return memo[name]

    return max((visit(name) for name in steps), default=0.0)


def _write_suite_results(state: dict[str, Any], steps: dict[str, dict[str, Any]],
                         status: dict[str, dict[str, Any]], scratch: Path,
                         state_file: Path, copy_root: Path) -> None:
    case_rows = state.get("case_results", {})
    table_lines = ["category\tcase\tstatus\ttest_s\tpeak_rss_kb\tactual_concurrency\ttask"]
    for category in ("platform", "apps", "smoke"):
        task_names = [name for name, spec in steps.items() if spec.get("category") == category]
        cases = []
        for name in task_names:
            row = case_rows.get(name)
            if row is None:
                continue
            cases.append(row)
            table_lines.append(
                f"{category}\t{row.get('case')}\t{row.get('status')}\t"
                f"{float(row.get('test_s') or 0):.3f}\t{row.get('peak_rss_kb') or ''}\t"
                f"{row.get('actual_concurrency') or 1}\t{name}"
            )
        item_statuses = [status[name] for name in task_names]
        starts = [float(row.get("started_elapsed_seconds", 0)) for row in item_statuses
                  if row.get("started_elapsed_seconds") is not None]
        ends = [float(row.get("ended_elapsed_seconds", 0)) for row in item_statuses
                if row.get("ended_elapsed_seconds") is not None]
        workspace = copy_root if category == "smoke" else ROOT
        sfl_path = workspace / "out/FTX-1_DISPLAY_V0110.SFL"
        if category == "smoke":
            sfl_path = copy_root / "out/FTX-1_DISPLAY_V0110.SFL"
        digest = hashlib.sha256(sfl_path.read_bytes()).hexdigest() if sfl_path.is_file() else None
        suite_result = {
            "suite": category, "impl_dir": str((copy_root if category == "smoke" else ROOT) / "impl"),
            "sfl_sha256": digest, "jobs": state["jobs"],
            "actual_concurrency_max": max((int(row.get("actual_concurrency") or 1) for row in cases), default=0),
            "wall_elapsed_s": max(ends, default=0.0) - min(starts, default=0.0),
            "sum_test_s": sum(float(row.get("test_s") or 0.0) for row in cases),
            "cases": cases,
            "passed": sum(row.get("status") == "pass" for row in cases),
            "failed": sum(row.get("status") != "pass" for row in cases),
            "system_cpu_avg_pct": state.get("system_cpu_avg_pct", 0.0),
            "system_cpu_peak_pct": state.get("system_cpu_peak_pct", 0.0),
            "peak_pipeline_concurrency": state.get("actual_concurrency_peak", 0),
            "worker_slots": state.get("worker_slots", []),
            "status_file": str(state_file),
        }
        _atomic_json(scratch / f"{category}.json", suite_result)
    (scratch / "case-summary.tsv").write_text("\n".join(table_lines) + "\n", encoding="utf-8")
    _write_run_tests_cache(state, steps, task_tmp=ROOT.parent / "tmp")


def _write_run_tests_cache(state: dict[str, Any], steps: dict[str, dict[str, Any]],
                           task_tmp: Path) -> None:
    """Seed quick/dev's cache with independently completed main-tree cases."""
    main_rows = {name: row for name, row in state.get("case_results", {}).items()
                 if steps.get(name, {}).get("workspace") == "main"
                 and steps.get(name, {}).get("kind") == "test-case"
                 and row.get("status") == "pass"}
    if not main_rows:
        return
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import run_tests
    cases = list(main_rows)
    case_ids = [str(steps[name]["case"]) for name in cases]
    fingerprints = run_tests._fingerprints(HERE, case_ids)
    cache_path = task_tmp / "test_cache.json"
    cache = run_tests._load_cache(cache_path)
    for name, case in zip(cases, case_ids):
        row = main_rows[name]
        cache[case] = {
            "fingerprint": fingerprints[case], "status": "pass",
            "test_s": row.get("test_s"), "peak_rss_kb": row.get("peak_rss_kb"), "tier": "full",
        }
    _atomic_json(cache_path, {"version": 1, "cases": cache})


def _print_summary(state: dict[str, Any]) -> None:
    print("\n任务汇总")
    print(f"{'任务':62} {'状态':9} {'任务(s)':>10} {'用例(s)':>10} {'并发':>6}  日志")
    for name, item in state["steps"].items():
        task_s = float(item.get("duration_seconds") or 0.0)
        test_s = float(item.get("test_s") or 0.0)
        concurrency = int(item.get("actual_concurrency") or 0)
        print(f"{name[:62]:62} {item['status']:9} {task_s:10.1f} {test_s:10.1f} "
              f"{concurrency:6d}  {item.get('log', '')}")
    print("\n用例耗时与启动时实际并发")
    print(f"{'类别':10} {'用例':100} {'状态':8} {'耗时(s)':>10} {'RSS(KiB)':>12} {'并发':>6}")
    for row in state.get("case_results", {}).values():
        print(f"{str(row.get('category', '')):10} {str(row.get('case', ''))[:100]:100} "
              f"{str(row.get('status', '')):8} {float(row.get('test_s') or 0):10.1f} "
              f"{int(row.get('peak_rss_kb') or 0):12d} {int(row.get('actual_concurrency') or 0):6d}")
    elapsed = float(state.get("elapsed_seconds", 0))
    serial = float(state.get("serial_reference_seconds", 0))
    print(f"流水线耗时: {elapsed:.1f}s; 依赖关键路径: {state.get('dependency_critical_path_seconds', 0):.1f}s")
    print(f"串行任务耗时合计: {serial:.1f}s; 实际并发峰值: {state.get('actual_concurrency_peak', 0)}")
    print(f"CPU 平均/峰值: {state.get('system_cpu_avg_pct', 0):.1f}%/"
          f"{state.get('system_cpu_peak_pct', 0):.1f}% ({state.get('system_cpu_avg_busy_cores', 0):.2f} 核均值)")
    print(f"最低 MemAvailable: {state.get('memavailable_min_kib', 0) / 1024 / 1024:.1f}GiB")


def show_status(path: Path) -> None:
    state = json.loads(path.read_text(encoding="utf-8"))
    print(f"Pipeline {state.get('result', 'running')} | elapsed {state.get('elapsed_seconds', 0):.1f}s | jobs {state['jobs']}")
    print(f"Memory available min: {state.get('memavailable_min_kib', state.get('memavailable_start_kib', 0)) / 1024 / 1024:.1f} GiB")
    for name, item in state["steps"].items():
        elapsed = item.get("duration_seconds") or item.get("elapsed_seconds_live") or 0
        print(f"{item['status']:8} {name:34} {elapsed:8.1f}s {item.get('log') or ''}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run the complete verification pipeline")
    run.add_argument("--jobs", type=int, help="manual worker count; default uses the shared adaptive plan")
    run.add_argument("--mem-reserve-gb", type=float,
                     help="system memory reserve in GiB; default uses FSX_TEST_MEM_RESERVE_GB or max(4 GiB, 15%%)")
    run.add_argument("--state-file", type=Path, default=ROOT / "tmp/pipeline/state.json")
    run.add_argument("--retry-failed", type=Path, help="retry failed/blocked steps from a prior state file")
    run.add_argument("--assume-cpus", type=int, help="simulate a host with at most this many CPUs")
    run.add_argument("--assume-mem-gb", type=float, help="simulate this MemTotal and available-memory ratio")
    run.add_argument("--affected", nargs="+", metavar="PATH",
                     help="git-style changed project paths; unknown or dangerous paths run full")
    run.add_argument("--plan-only", action="store_true", help="print the resource plan and task count only")
    status = sub.add_parser("status", help="show one pipeline state file")
    status.add_argument("state_file", type=Path)
    internal = sub.add_parser("_internal", help=argparse.SUPPRESS)
    internal.add_argument("action", choices=("prepare-copy", "snapshot-warmup", "stage-english",
                                               "manifest-check", "release-sums-check"))
    internal.add_argument("--copy-root", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "status":
        show_status(args.state_file)
        return 0
    if args.command == "_internal":
        return _internal(args.action, args.copy_root)
    return run_pipeline(args.state_file, args.jobs, args.retry_failed, args.mem_reserve_gb,
                        args.assume_cpus, args.assume_mem_gb, args.plan_only, args.affected)


if __name__ == "__main__":
    raise SystemExit(main())
