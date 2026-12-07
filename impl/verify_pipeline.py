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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PYTHON = Path(sys.executable)
GIB = 1024 ** 3
DEFAULT_MEM_RESERVE_GB = 4.0
MIN_START_EXTRA_GB = 2.0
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
    with (ROOT / "HEARTBEAT.md").open("a", encoding="utf-8") as stream:
        stream.write(f"{stamp} | {completed} {status} | {next_step} | {blocker}\n")


def _mem_available_kib() -> int:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1])
    raise RuntimeError("MemAvailable is unavailable; refusing to start work")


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


def _internal(action: str, copy_root: Path) -> int:
    if action == "prepare-copy":
        _prepare_copy(copy_root)
        return 0
    if action == "stage-english":
        print(json.dumps(_stage_english_output(copy_root), sort_keys=True))
        return 0
    if action == "manifest-check":
        result = [validate_manifest(ROOT / "out/FSX-R9-manifest.json"),
                  validate_manifest(ROOT / "out/en/FSX-R9-manifest.json")]
        _atomic_json(ROOT / "tmp/pipeline/manifest-check.json", {"manifests": result})
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    raise ValueError(f"unknown internal action {action}")


def _step_defs(copy_root: Path, state_dir: Path, jobs: int = 10) -> dict[str, dict[str, Any]]:
    py = str(PYTHON)
    # Platform is the release gate; apps is an optional layer using spare slots.
    full_slots = max(1, jobs - 2)
    smoke_slots = min(2, jobs)
    def command(*args: str, cwd: Path = ROOT, slots: int = 1) -> dict[str, Any]:
        return {"argv": [py, "-u", *args], "cwd": str(cwd), "slots": slots}
    def helper(action: str) -> dict[str, Any]:
        return command(str(HERE / "verify_pipeline.py"), "_internal", action,
                       "--copy-root", str(copy_root))
    steps: dict[str, dict[str, Any]] = {
        "build-zh": {"deps": [], **command("impl/build_r9.py")},
        # Both language builds share apps/tmp and tmp/probe-build scratch files.
        "build-en": {"deps": ["build-zh"], **command("impl/build_r9.py", "--lang", "en", "--output-dir", "out/en")},
        "prepare-en-copy": {"deps": [], **helper("prepare-copy")},
        "platform": {"deps": ["build-zh", "build-en"], "slots": full_slots,
                 "argv": [py, "-u", "impl/run_tests.py", "platform", "--jobs", str(full_slots), "--no-cache",
                          "--scratch-root", "tmp/pipeline/platform", "--result-file", "tmp/pipeline/platform.json"],
                 "cwd": str(ROOT)},
        "apps": {"deps": ["build-zh", "build-en"], "slots": full_slots,
                 "optional": True,
                 "argv": [py, "-u", "impl/run_tests.py", "apps", "--jobs", str(full_slots), "--no-cache",
                          "--scratch-root", "tmp/pipeline/apps", "--result-file", "tmp/pipeline/apps.json"],
                 "cwd": str(ROOT)},
        "english-copy-build": {"deps": ["prepare-en-copy", "build-en"],
                               **command("impl/build_r9.py", "--lang", "en", "--output-dir", "out",
                                         cwd=copy_root)},
        "stage-english": {"deps": ["english-copy-build"], **helper("stage-english")},
        "english-smoke": {"deps": ["stage-english"],
                          "argv": [py, "-u", "impl/run_tests.py", "smoke", "--jobs", str(smoke_slots), "--no-cache",
                                   "--scratch-root", "tmp/pipeline/smoke", "--result-file", "tmp/pipeline/smoke.json"],
                          "cwd": str(copy_root), "slots": smoke_slots},
        "manifest-check": {"deps": ["build-zh", "build-en"], **helper("manifest-check")},
    }
    for name in MUTATIONS:
        steps[f"mutation-{name}"] = {"deps": ["build-zh", "build-en"], **command(
            "impl/mutation_checks.py", name,
            "--result-file", f"tmp/pipeline/mutation-{name}.json")}
    return steps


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
        print("SKIP: missing official DISPLAY V0110 SFL; set FSX_STOCK_BASELINE_SFL=/path/to/FTX-1_DISPLAY_V0110.SFL",
              flush=True)
        return False, resolved
    resolved["FSX_STOCK_BASELINE_SFL"] = str(stock_sfl.resolve())
    resolved["FSX_EN_BASELINE_SFL"] = str(en_sfl.resolve())

    zh_sfl = resolve_zh_baseline_sfl(ROOT)
    if zh_sfl is None:
        print("SKIP: missing Chinese baseline SFL; set FSX_ZH_BASELINE_SFL=/path/to/FTX-1_DISPLAY_V0110.SFL",
              flush=True)
        return False, resolved
    resolved["FSX_ZH_BASELINE_SFL"] = str(zh_sfl.resolve())

    fonts_dir = resolve_fonts_dir(ROOT)
    if fonts_dir is not None:
        resolved["FSX_FONTS_DIR"] = str(fonts_dir.resolve())
        if not (fonts_dir / "NotoSansCJK-Regular.ttc").is_file():
            print(f"SKIP: NotoSansCJK-Regular.ttc missing in FSX_FONTS_DIR ({fonts_dir})", flush=True)
            return False, resolved
    else:
        cjk_candidates = (
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        )
        if not any(Path(p).is_file() for p in cjk_candidates):
            print("SKIP: missing NotoSansCJK-Regular.ttc; set FSX_FONTS_DIR=/path/to/fonts", flush=True)
            return False, resolved

    zig = resolve_zig(ROOT)
    if zig is not None:
        resolved["FXP_ZIG"] = str(zig.resolve())
    if shutil.which("clang") is None and zig is None:
        print("SKIP: missing clang/ld.lld or zig; set FXP_ZIG=/path/to/zig", flush=True)
        return False, resolved
    return True, resolved


def run_pipeline(state_file: Path, jobs: int, retry_state: Path | None = None,
                 mem_reserve_gb: float = DEFAULT_MEM_RESERVE_GB) -> int:
    if jobs < 1:
        raise ValueError("--jobs must be at least 1")
    if mem_reserve_gb < 0:
        raise ValueError("--mem-reserve-gb must be non-negative")
    ready, external_env = _resolve_external_inputs()
    if not ready:
        return 0
    reserve_kib = int(mem_reserve_gb * 1024 * 1024)
    min_start_kib = int((mem_reserve_gb + MIN_START_EXTRA_GB) * 1024 * 1024)
    scratch = ROOT / "tmp/pipeline"
    scratch.mkdir(parents=True, exist_ok=True)
    copy_root = scratch / "english-copy"
    steps = _step_defs(copy_root, scratch, jobs)
    previous = json.loads(retry_state.read_text(encoding="utf-8")) if retry_state else {}
    prev_steps = previous.get("steps", {})
    status: dict[str, dict[str, Any]] = {}
    for name, spec in steps.items():
        old = prev_steps.get(name, {})
        # Keep successful outputs; retry failures and steps skipped after a failure.
        status[name] = {"status": "success" if old.get("status") == "success" else "pending",
                        "started_at": old.get("started_at"), "ended_at": old.get("ended_at"),
                        "duration_seconds": old.get("duration_seconds"), "returncode": old.get("returncode"),
                        "log": old.get("log"), "slots": spec["slots"]}
    started = time.monotonic()
    state: dict[str, Any] = {"suite": "verify-pipeline", "started_at": _now(), "jobs": jobs,
                             "memavailable_start_kib": _mem_available_kib(), "steps": status,
                             "mem_reserve_gb": mem_reserve_gb,
                             "mem_start_threshold_gb": mem_reserve_gb + MIN_START_EXTRA_GB,
                             "serial_reference_seconds": 0,
                             "note": "full 使用 8 个 worker 槽位，最多 2 个槽位并行执行构建/变异等步骤；全局上限可设为 10"}
    lock = threading.Lock()
    running: dict[str, subprocess.Popen[str]] = {}
    active_slots = 0
    lowest_mem = state["memavailable_start_kib"]
    last_state_write = time.monotonic()

    def save() -> None:
        with lock:
            state["updated_at"] = _now()
            state["elapsed_seconds"] = round(time.monotonic() - started, 2)
            state["memavailable_min_kib"] = lowest_mem
            now = time.monotonic()
            for item in status.values():
                if item["status"] == "running" and "_start_mono" in item:
                    item["elapsed_seconds_live"] = round(now - item["_start_mono"], 1)
            _atomic_json(state_file, state)

    save()
    while True:
        available = _mem_available_kib()
        lowest_mem = min(lowest_mem, available)
        # Reap finished steps and record their logs before scheduling dependents.
        for name, proc in list(running.items()):
            code = proc.poll()
            if code is None:
                continue
            spec = steps[name]
            elapsed = round(time.monotonic() - status[name]["_start_mono"], 2)
            optional_failure = code != 0 and bool(spec.get("optional"))
            status[name].update(status=("optional-failed" if optional_failure else
                                       ("success" if code == 0 else "failed")), ended_at=_now(),
                                duration_seconds=elapsed, returncode=code)
            del status[name]["_start_mono"]
            status[name].pop("elapsed_seconds_live", None)
            active_slots -= spec["slots"]
            del running[name]
            print(f"[{_now()}] END {name} result={'ok' if code == 0 else 'failed'} duration={elapsed:.1f}s",
                  flush=True)
            _heartbeat(name, status[name]["status"], status)
            save()
        if all(v["status"] in ("success", "failed", "blocked", "optional-failed") for v in status.values()):
            break
        changed = False
        for name, spec in steps.items():
            item = status[name]
            if item["status"] != "pending":
                continue
            deps = [status[d]["status"] for d in spec["deps"]]
            if any(d in ("failed", "blocked") for d in deps):
                item.update(status="blocked", ended_at=_now(), returncode=None)
                save(); changed = True
                continue
            if not all(d == "success" for d in deps):
                continue
            if available < min_start_kib or available < reserve_kib:
                continue
            slots = spec["slots"]
            if active_slots + slots > jobs:
                continue
            log_path = scratch / "logs" / f"{name}.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            env = os.environ.copy()
            env["TMPDIR"] = os.environ.get("FSX_TASK_TMPDIR", str(Path(spec["cwd"]) / "tmp"))
            env["FSX_TMP_BUILD_ROOT"] = str(Path(spec["cwd"]) / "tmp")
            env.setdefault("FSX_PATCH_DATA_ROOT", str(ROOT / "release-inputs/vendor/recipes"))
            env.setdefault("FSX_FXP_ROOT", str(ROOT / "release-inputs/vendor/fxp"))
            for key, value in external_env.items():
                env.setdefault(key, value)
            if Path(spec["cwd"]) == copy_root:
                copy_en_sfl = copy_root / "apps/tmp/sq9pd-v35/FTX-1_DISPLAY_V0110.SFL"
                if copy_en_sfl.is_file():
                    env["FSX_EN_BASELINE_SFL"] = str(copy_en_sfl)
            env["FSX_TEST_MEM_RESERVE_GB"] = str(mem_reserve_gb)
            Path(env["TMPDIR"]).mkdir(parents=True, exist_ok=True)
            argv = ["bash", "-c", 'ulimit -v 16000000; exec "$@"', "pipeline-ulimit", *spec["argv"]]
            log = log_path.open("w", encoding="utf-8")
            print(f"[{_now()}] START {name} slots={slots} MemAvailable={available / 1024 / 1024:.1f}GiB",
                  flush=True)
            proc = subprocess.Popen(argv, cwd=spec["cwd"], env=env, stdout=log,
                                    stderr=subprocess.STDOUT, text=True)
            # Parent owns the descriptor until the process exits.
            running[name] = proc
            status[name].update(status="running", started_at=_now(), _start_mono=time.monotonic(),
                                log=str(log_path), returncode=None)
            active_slots += slots
            save(); changed = True
            available = _mem_available_kib()
        if not running and not changed:
            # No runnable step means a memory gate or malformed dependency graph.
            if _mem_available_kib() < MIN_START_KIB:
                print(f"WAIT memory gate: MemAvailable {_mem_available_kib() / 1024 / 1024:.1f}GiB < {mem_reserve_gb + MIN_START_EXTRA_GB:.1f}GiB",
                      flush=True)
                time.sleep(5)
                continue
            raise RuntimeError("pipeline has pending steps with no runnable dependency")
        if time.monotonic() - last_state_write >= 5:
            save()
            last_state_write = time.monotonic()
        time.sleep(0.25)
    for item in status.values():
        item.pop("_start_mono", None)
    state["ended_at"] = _now()
    state["elapsed_seconds"] = round(time.monotonic() - started, 2)
    # Serial equivalent is the sum of measured step durations from this same run.
    state["serial_reference_seconds"] = round(sum(
        float(item.get("duration_seconds") or 0) for item in status.values()), 2)
    state["result"] = "success" if all(x["status"] in ("success", "optional-failed") for x in status.values()) else "failed"
    state["failed_steps"] = [name for name, item in status.items() if item["status"] == "failed"]
    state["optional_failed_steps"] = [name for name, item in status.items() if item["status"] == "optional-failed"]
    save()
    _print_summary(state)
    return 0 if state["result"] == "success" else 1


def _print_summary(state: dict[str, Any]) -> None:
    print("\n步骤汇总")
    print(f"{'步骤':34} {'状态':10} {'耗时(s)':>10}  日志")
    for name, item in state["steps"].items():
        print(f"{name:34} {item['status']:10} {item.get('duration_seconds', 0) or 0:10.1f}  {item.get('log', '')}")
    elapsed = float(state.get("elapsed_seconds", 0))
    serial = float(state.get("serial_reference_seconds", 0))
    print(f"流水线耗时: {elapsed:.1f}s")
    if serial:
        print(f"串行流程耗时: {serial:.1f}s; 节省 {serial - elapsed:.1f}s ({(serial - elapsed) / serial * 100:.1f}%)")
    else:
        print("串行流程耗时: 缺少本目录的同口径实测值；仅报告各阶段和总耗时。")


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
    run.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 1) - 2))
    run.add_argument("--mem-reserve-gb", type=float,
                     default=float(os.environ.get("FSX_TEST_MEM_RESERVE_GB", DEFAULT_MEM_RESERVE_GB)))
    run.add_argument("--state-file", type=Path, default=ROOT / "tmp/pipeline/state.json")
    run.add_argument("--retry-failed", type=Path, help="retry failed/blocked steps from a prior state file")
    status = sub.add_parser("status", help="show one pipeline state file")
    status.add_argument("state_file", type=Path)
    internal = sub.add_parser("_internal", help=argparse.SUPPRESS)
    internal.add_argument("action", choices=("prepare-copy", "stage-english", "manifest-check"))
    internal.add_argument("--copy-root", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "status":
        show_status(args.state_file)
        return 0
    if args.command == "_internal":
        return _internal(args.action, args.copy_root)
    return run_pipeline(args.state_file, args.jobs, args.retry_failed, args.mem_reserve_gb)


if __name__ == "__main__":
    raise SystemExit(main())
