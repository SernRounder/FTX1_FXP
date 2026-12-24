#!/usr/bin/env python3
"""Shared host and cgroup resource planning for the FSX test tools."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
import os
from pathlib import Path
import statistics
import time
from typing import Any, Iterable

GIB = 1024 ** 3
KIB = 1024
DEFAULT_UNKNOWN_RSS_KIB = 1024 * 1024  # 1 GiB: conservative for an unmeasured task.
CPU_SAMPLE_SECONDS = 1.0


@dataclass(frozen=True)
class ResourcePlan:
    affinity_cpus: int
    cgroup_cpu_quota: float | None
    effective_cpus: float
    other_busy_cores: float
    idle_cpus: int
    mem_total_kib: int
    mem_available_kib: int
    cgroup_memory_limit_kib: int | None
    cgroup_memory_current_kib: int | None
    reserve_kib: int
    estimated_worker_rss_kib: int
    rss_history_samples: int
    rss_p95_kib: int
    memory_jobs: int
    detected_jobs: int
    jobs: int
    jobs_source: str
    assumed_cpus: int | None
    assumed_mem_gb: float | None
    warnings: tuple[str, ...]

    def summary(self) -> str:
        mem_gib = self.mem_available_kib / (1024 * 1024)
        reserve_gib = self.reserve_kib / (1024 * 1024)
        est_gib = self.estimated_worker_rss_kib / (1024 * 1024)
        quota = "unlimited" if self.cgroup_cpu_quota is None else f"{self.cgroup_cpu_quota:.2f}"
        return (
            "RESOURCE_PLAN "
            f"affinity={self.affinity_cpus} cgroup_cpu={quota} effective_cpu={self.effective_cpus:.2f} "
            f"other_busy={self.other_busy_cores:.2f} idle_cpu={self.idle_cpus} "
            f"MemAvailable={mem_gib:.1f}GiB reserve={reserve_gib:.1f}GiB "
            f"worker_rss_est={est_gib:.2f}GiB rss_p95={self.rss_p95_kib / (1024 * 1024):.2f}GiB "
            f"rss_samples={self.rss_history_samples} memory_jobs={self.memory_jobs} "
            f"detected_jobs={self.detected_jobs} jobs={self.jobs} source={self.jobs_source}"
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _read_meminfo() -> tuple[int, int]:
    total = available = 0
    for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
        if line.startswith("MemTotal:"):
            total = int(line.split()[1])
        elif line.startswith("MemAvailable:"):
            available = int(line.split()[1])
    if total <= 0 or available <= 0:
        raise RuntimeError("MemTotal/MemAvailable are unavailable; refusing to start work")
    return total, available


def _cgroup_paths() -> list[Path]:
    paths = [Path("/sys/fs/cgroup")]
    try:
        cgroups = Path("/proc/self/cgroup").read_text(encoding="ascii").splitlines()
        mounts = Path("/proc/self/mountinfo").read_text(encoding="ascii").splitlines()
    except OSError:
        return paths
    for row in cgroups:
        fields = row.split(":", 2)
        if len(fields) != 3:
            continue
        controllers, rel = fields[1], fields[2].lstrip("/")
        for mount in mounts:
            if " - cgroup2 " in mount and not controllers:
                tail = mount.split(" - cgroup2 ", 1)[1].split()
                mountpoint = Path(mount.split()[4].replace("\\040", " "))
                paths.append(mountpoint / rel)
            elif " - cgroup " in mount and controllers:
                tail = mount.split(" - cgroup ", 1)[1].split()
                mounted_controllers = set(tail[2].split(",")) if len(tail) > 2 else set()
                if set(controllers.split(",")) & mounted_controllers:
                    mountpoint = Path(mount.split()[4].replace("\\040", " "))
                    paths.append(mountpoint / rel)
    unique: list[Path] = []
    for path in paths:
        if path not in unique:
            unique.append(path)
    return unique


def _first_int(paths: Iterable[Path], names: tuple[str, ...], *, unlimited: int = 2**60) -> int | None:
    for directory in paths:
        for name in names:
            try:
                raw = (directory / name).read_text(encoding="ascii").strip()
            except OSError:
                continue
            if raw == "max":
                continue
            try:
                value = int(raw)
            except ValueError:
                continue
            if value > 0 and value < unlimited:
                return value
    return None


def _cgroup_memory() -> tuple[int | None, int | None]:
    paths = _cgroup_paths()
    limit_bytes = _first_int(paths, ("memory.max", "memory.limit_in_bytes"))
    current_bytes = _first_int(paths, ("memory.current", "memory.usage_in_bytes"))
    return (None if limit_bytes is None else limit_bytes // KIB,
            None if current_bytes is None else current_bytes // KIB)


def available_memory_kib() -> int:
    _total, available = _read_meminfo()
    limit, current = _cgroup_memory()
    if limit is not None and current is not None:
        available = min(available, max(0, limit - current))
    return available


def _cgroup_cpu_quota() -> float | None:
    for directory in _cgroup_paths():
        try:
            quota, period = (directory / "cpu.max").read_text(encoding="ascii").split()[:2]
            if quota != "max" and int(period) > 0:
                value = int(quota) / int(period)
                if value > 0:
                    return value
        except (OSError, ValueError):
            pass
        try:
            quota = int((directory / "cpu.cfs_quota_us").read_text(encoding="ascii"))
            period = int((directory / "cpu.cfs_period_us").read_text(encoding="ascii"))
            if quota > 0 and period > 0:
                return quota / period
        except (OSError, ValueError):
            pass
    return None


def _cpu_ticks() -> tuple[int, int] | None:
    try:
        row = Path("/proc/stat").read_text(encoding="ascii").splitlines()[0].split()
        values = [int(value) for value in row[1:]]
    except (OSError, ValueError, IndexError):
        return None
    if len(values) < 4:
        return None
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    return sum(values), idle


def _other_busy_cores(effective_cpus: float, sample_seconds: float = CPU_SAMPLE_SECONDS) -> float:
    before = _cpu_ticks()
    if before is None:
        return 0.0
    time.sleep(max(0.0, sample_seconds))
    after = _cpu_ticks()
    if after is None:
        return 0.0
    total_delta, idle_delta = after[0] - before[0], after[1] - before[1]
    if total_delta <= 0:
        return 0.0
    busy_fraction = min(1.0, max(0.0, (total_delta - idle_delta) / total_delta))
    return min(effective_cpus, busy_fraction * effective_cpus)


def read_test_stats(path: Path) -> dict[str, dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data.get("cases", data)
        return {str(case): row for case, row in rows.items() if isinstance(row, dict)}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def _positive_rss_kib(value: Any) -> int:
    try:
        peak = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return peak if peak > 0 else 0


def _p95_kib(values: Iterable[int]) -> int:
    ordered = sorted(value for value in values if value > 0)
    if not ordered:
        return 0
    return ordered[max(0, math.ceil(len(ordered) * 0.95) - 1)]


def _with_rss_margin_kib(peak_kib: int) -> int:
    return math.ceil(peak_kib * 1.50)


def case_rss_estimate_kib(stats: dict[str, dict[str, Any]], case: str,
                          default_kib: int = DEFAULT_UNKNOWN_RSS_KIB) -> int:
    peak = _positive_rss_kib(stats.get(case, {}).get("peak_rss_kb"))
    return _with_rss_margin_kib(peak) if peak else default_kib


def read_state_rss_kib(paths: Iterable[Path]) -> list[int]:
    values: list[int] = []
    for path in paths:
        try:
            state = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        steps = state.get("steps", {})
        measured_steps: set[str] = set()
        if isinstance(steps, dict):
            for name, row in steps.items():
                if isinstance(row, dict):
                    peak = _positive_rss_kib(
                        row.get("peak_rss_kb") or row.get("observed_peak_rss_kb"))
                    if peak:
                        values.append(peak)
                        measured_steps.add(str(name))
        cases = state.get("case_results", {})
        if isinstance(cases, dict):
            for name, row in cases.items():
                if str(name) in measured_steps or not isinstance(row, dict):
                    continue
                peak = _positive_rss_kib(row.get("peak_rss_kb"))
                if peak:
                    values.append(peak)
    return values


def workload_rss_estimate_kib(stats: dict[str, dict[str, Any]], cases: Iterable[str] = (),
                              default_kib: int = DEFAULT_UNKNOWN_RSS_KIB) -> int:
    peaks = (_positive_rss_kib(stats.get(case, {}).get("peak_rss_kb")) for case in cases)
    p95 = _p95_kib(peaks)
    return _with_rss_margin_kib(p95) if p95 else default_kib


def step_rss_estimate_kib(spec: dict[str, Any], stats: dict[str, dict[str, Any]],
                          default_kib: int = DEFAULT_UNKNOWN_RSS_KIB) -> int:
    peak = _positive_rss_kib(spec.get("historical_rss_kb"))
    if peak:
        return _with_rss_margin_kib(peak)
    case = spec.get("case")
    if case:
        return case_rss_estimate_kib(stats, str(case), default_kib)
    return default_kib


def detect_resource_plan(*, stats_path: Path, workload_cases: Iterable[str] = (),
                         history_state_paths: Iterable[Path] = (),
                         jobs_override: int | None = None, mem_reserve_gb: float | None = None,
                         assume_cpus: int | None = None, assume_mem_gb: float | None = None,
                         sample_seconds: float = CPU_SAMPLE_SECONDS,
                         default_worker_rss_kib: int = DEFAULT_UNKNOWN_RSS_KIB) -> ResourcePlan:
    if assume_cpus is not None and assume_cpus < 1:
        raise ValueError("--assume-cpus must be positive")
    if assume_mem_gb is not None and assume_mem_gb <= 0:
        raise ValueError("--assume-mem-gb must be positive")
    affinity = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
    quota = _cgroup_cpu_quota()
    effective = min(float(affinity), quota) if quota is not None else float(affinity)
    if assume_cpus is not None:
        effective = min(effective, float(assume_cpus))
    busy = _other_busy_cores(effective, sample_seconds)
    idle_cpus = max(1, min(int(math.floor(effective)), int(math.floor(effective - busy))))

    mem_total, mem_available = _read_meminfo()
    cgroup_limit, cgroup_current = _cgroup_memory()
    if cgroup_limit is not None:
        mem_total = min(mem_total, cgroup_limit)
        if cgroup_current is not None:
            mem_available = min(mem_available, max(0, cgroup_limit - cgroup_current))
    if assume_mem_gb is not None:
        assumed_kib = int(assume_mem_gb * 1024 * 1024)
        original_total = max(1, mem_total)
        available_ratio = min(1.0, max(0.0, mem_available / original_total))
        mem_total = assumed_kib
        mem_available = int(assumed_kib * available_ratio)

    if mem_reserve_gb is None:
        configured = os.environ.get("FSX_TEST_MEM_RESERVE_GB")
        reserve_gb = float(configured) if configured is not None else max(4.0, (mem_total / 1024 / 1024) * 0.15)
    else:
        reserve_gb = float(mem_reserve_gb)
    if reserve_gb < 0:
        raise ValueError("memory reserve must be non-negative")
    reserve_kib = int(reserve_gb * 1024 * 1024)

    stats = read_test_stats(stats_path)
    cases = tuple(str(case) for case in workload_cases)
    case_peaks = (
        _positive_rss_kib(stats.get(case, {}).get("peak_rss_kb"))
        for case in cases
    )
    rss_history = [value for value in case_peaks if value]
    rss_history.extend(read_state_rss_kib(history_state_paths))
    rss_p95 = _p95_kib(rss_history)
    estimate = (_with_rss_margin_kib(rss_p95)
                if rss_p95 else default_worker_rss_kib)
    memory_jobs = max(1, (mem_available - reserve_kib) // max(1, estimate))
    detected_jobs = max(1, min(idle_cpus, int(memory_jobs)))

    env_jobs = os.environ.get("FSX_TEST_JOBS")
    chosen_override = jobs_override
    source = "auto"
    if chosen_override is not None:
        source = "--jobs"
    elif env_jobs is not None:
        try:
            chosen_override = int(env_jobs)
        except ValueError as exc:
            raise ValueError("FSX_TEST_JOBS must be a positive integer") from exc
        source = "FSX_TEST_JOBS"
    if chosen_override is not None and chosen_override < 1:
        raise ValueError("jobs must be a positive integer")
    jobs = detected_jobs if chosen_override is None else chosen_override
    warnings = ()
    if jobs > detected_jobs:
        warnings = (f"manual jobs={jobs} exceeds detected safe plan={detected_jobs}; honoring override",)
    return ResourcePlan(
        affinity_cpus=affinity,
        cgroup_cpu_quota=quota,
        effective_cpus=effective,
        other_busy_cores=busy,
        idle_cpus=idle_cpus,
        mem_total_kib=mem_total,
        mem_available_kib=mem_available,
        cgroup_memory_limit_kib=cgroup_limit,
        cgroup_memory_current_kib=cgroup_current,
        reserve_kib=reserve_kib,
        estimated_worker_rss_kib=estimate,
        rss_history_samples=len(rss_history),
        rss_p95_kib=rss_p95,
        memory_jobs=int(memory_jobs),
        detected_jobs=detected_jobs,
        jobs=jobs,
        jobs_source=source,
        assumed_cpus=assume_cpus,
        assumed_mem_gb=assume_mem_gb,
        warnings=warnings,
    )


def print_plan(plan: ResourcePlan) -> None:
    print(plan.summary(), flush=True)
    for warning in plan.warnings:
        print(f"WARNING {warning}", flush=True)

