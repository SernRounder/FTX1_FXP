"""Shared NORTi service stubs for v3 applications running in R9Machine."""
from __future__ import annotations

import hashlib
import json
import os
import pickle
import shutil
import subprocess
import struct
import sys as _sys
import tempfile
from pathlib import Path

from unicorn import UC_HOOK_CODE, Uc as _Uc
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_SP)

_ROOT_APPS = Path(__file__).resolve().parents[1] / "apps"
if str(_ROOT_APPS) not in _sys.path:
    _sys.path.insert(0, str(_ROOT_APPS))
from fsx_v3_pack import CAPS_STAGE1, Elf32  # noqa: E402

SQ9PD_DISPLAY_SHA256 = "82bee0eb41937819ec03be5a7528c595365850dad9cdf0582c9df7473849be7c"


def resolve_repo_root(start: Path | None = None) -> Path:
    return (start or Path(__file__)).resolve().parents[1]


_DESKTOP_SNAPSHOT_MAGIC = b"FSXDSNP1"


def desktop_snapshot_path(key: bytes, repo_root: Path | None = None) -> Path:
    configured = os.environ.get("FSX_DESKTOP_SNAPSHOT_CACHE_DIR")
    task_tmp = os.environ.get("FSX_TASK_TMPDIR")
    if configured:
        cache_root = Path(configured).expanduser()
    elif task_tmp:
        cache_root = Path(task_tmp).expanduser() / "fsx-desktop-snapshots"
    else:
        cache_root = (repo_root or resolve_repo_root()) / "tmp" / "cache" / "fsx-desktop"
    return cache_root / f"{key.hex()}.snapshot"


def load_desktop_snapshot(key: bytes, repo_root: Path | None = None) -> object | None:
    if len(key) != 32:
        return None
    try:
        raw = desktop_snapshot_path(key, repo_root).read_bytes()
    except OSError:
        return None
    header_size = len(_DESKTOP_SNAPSHOT_MAGIC) + 64
    if len(raw) < header_size or raw[:len(_DESKTOP_SNAPSHOT_MAGIC)] != _DESKTOP_SNAPSHOT_MAGIC:
        return None
    key_start = len(_DESKTOP_SNAPSHOT_MAGIC)
    if raw[key_start:key_start + 32] != key:
        return None
    digest = raw[key_start + 32:header_size]
    payload = raw[header_size:]
    if hashlib.sha256(payload).digest() != digest:
        return None
    try:
        return pickle.loads(payload)
    except (pickle.PickleError, EOFError, AttributeError, ImportError, ValueError, TypeError):
        return None


def store_desktop_snapshot(key: bytes, snapshot: object,
                           repo_root: Path | None = None) -> Path:
    if len(key) != 32:
        raise ValueError("Desktop snapshot keys must be SHA-256 digests")
    path = desktop_snapshot_path(key, repo_root)
    payload = pickle.dumps(snapshot, protocol=5)
    data = (_DESKTOP_SNAPSHOT_MAGIC + key + hashlib.sha256(payload).digest() + payload)
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="wb", prefix=f".{path.name}.", suffix=".tmp",
                                         dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    return path


def resolve_stock_display_sfl(repo_root: Path | None = None) -> Path | None:
    root = repo_root or resolve_repo_root()
    candidates: list[Path] = []
    if os.environ.get("FSX_STOCK_BASELINE_SFL"):
        candidates.append(Path(os.environ["FSX_STOCK_BASELINE_SFL"]).expanduser())
    candidates.extend([
        root / "release-inputs" / "official" / "FTX-1_DISPLAY_V0110.SFL",
        root / "inputs" / "FTX-1_DISPLAY_V0110.SFL",
    ])
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def resolve_zh_baseline_sfl(repo_root: Path | None = None) -> Path | None:
    root = repo_root or resolve_repo_root()
    candidates: list[Path] = []
    if os.environ.get("FSX_ZH_BASELINE_SFL"):
        candidates.append(Path(os.environ["FSX_ZH_BASELINE_SFL"]).expanduser())
    candidates.append(root / "release-inputs" / "baselines" / "zh" / "FTX-1_DISPLAY_V0110.SFL")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def resolve_fonts_dir(repo_root: Path | None = None) -> Path | None:
    root = repo_root or resolve_repo_root()
    if os.environ.get("FSX_FONTS_DIR"):
        p = Path(os.environ["FSX_FONTS_DIR"]).expanduser()
        if p.is_dir():
            return p
    if (root / "fonts").is_dir():
        return root / "fonts"
    return None


def resolve_zig(repo_root: Path | None = None) -> Path | None:
    root = repo_root or resolve_repo_root()
    for env_key in ("FSX_ZIG", "FXP_ZIG", "ZIG"):
        raw = os.environ.get(env_key)
        if raw:
            p = Path(raw).expanduser().resolve()
            if p.is_file():
                return p
    for rel in (root / "tools" / "zig" / "zig", root / "tools" / "zig" / "zig.exe"):
        if rel.is_file():
            return rel
    found = shutil.which("zig")
    return Path(found).resolve() if found else None


def ensure_sq9pd_display_sfl(repo_root: Path | None = None,
                             target_path: Path | None = None) -> Path | None:
    root = repo_root or resolve_repo_root()
    env_val = os.environ.get("FSX_EN_BASELINE_SFL")
    if env_val:
        p = Path(env_val).expanduser()
        if p.is_file():
            return p
    for existing in (
        root / "apps" / "tmp" / "sq9pd-v35" / "FTX-1_DISPLAY_V0110.SFL",
        root / "tmp" / "sq9pd-v35" / "FTX-1_DISPLAY_V0110.SFL",
    ):
        if existing.is_file():
            return existing
    stock = resolve_stock_display_sfl(root)
    if stock is None:
        return None
    out = target_path or (root / "tmp" / "sq9pd-v35" / "FTX-1_DISPLAY_V0110.SFL")
    if out.is_file():
        return out
    tools_dir = str(root / "tools")
    fxp_tools_dir = str(root / "release-inputs" / "vendor" / "fxp" / "tools")
    for d in (tools_dir, fxp_tools_dir):
        if d not in _sys.path:
            _sys.path.insert(0, d)
    import sq9pd_apply  # noqa: E402
    from sfl_tool import pack_sfl, unpack_sfl  # noqa: E402

    official = stock.read_bytes()
    payload, info = unpack_sfl(official)
    if not info.get("crc_matches"):
        raise ValueError(f"Official DISPLAY SFL CRC mismatch: {stock}")
    image = bytearray(payload)
    sq9pd_apply.apply_sq9pd_display(image)
    result = pack_sfl(official[:576], bytes(image), info["tag"])
    digest = hashlib.sha256(result).hexdigest()
    if digest != SQ9PD_DISPLAY_SHA256:
        raise ValueError(f"SQ9PD V35 DISPLAY hash mismatch: {digest} != {SQ9PD_DISPLAY_SHA256}")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out.with_name(f"{out.name}.{os.getpid()}.tmp")
    tmp_out.write_bytes(result)
    os.replace(tmp_out, out)
    return out


def build_inline_v3_pkg(build_dir: Path, slug: str, c_src: str, *,
                        name_zh: str, name_en: str,
                        summary_zh: str, summary_en: str,
                        capabilities: int = CAPS_STAGE1,
                        font_package: Path | None = None,
                        icon_path: Path | None = None,
                        handles_back: bool = False) -> bytes:
    """Compile a C source fragment into a minimal v3 package for one contract probe."""
    root = Path(__file__).resolve().parents[1]
    build_dir.mkdir(parents=True, exist_ok=True)
    src, obj = build_dir / f"{slug}.c", build_dir / f"{slug}.o"
    elf, pkg = build_dir / f"{slug}.elf", build_dir / f"{slug}.ftx1app"
    src.write_text(c_src, encoding="ascii")
    subprocess.run([
        "clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
        "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-Os", "-Wall", "-Wextra",
        "-Werror", "-ffreestanding", "-fno-builtin", "-fno-unwind-tables",
        "-fno-asynchronous-unwind-tables", "-I", str(root / "apps"),
        "-c", str(src), "-o", str(obj),
    ], check=True)
    subprocess.run([
        "ld.lld", "-T", str(root / "impl" / "demo_v3.ld"), "--gc-sections",
        "--no-undefined", str(obj), "-o", str(elf),
    ], check=True)
    import inspect
    from fsx_v3_pack import pack_app
    pack_kwargs = dict(name_zh=name_zh, name_en=name_en,
                       summary_zh=summary_zh, summary_en=summary_en, capabilities=capabilities,
                       icon_path=icon_path, font_package=font_package)
    if "handles_back" in inspect.signature(pack_app).parameters:
        pack_kwargs["handles_back"] = handles_back
    pack_app(elf, pkg, **pack_kwargs)
    return pkg.read_bytes()

ROM_RETURNS = {
    "cre_tsk": 17, "sta_tsk": 0, "dly_tsk": 0, "chg_pri": 0,
    "ext_tsk": 0,
}

# R9's Unicorn model does not schedule a second CPU context. Treat a started
# task as having returned immediately: its slot stays active until task_wait,
# which preserves capacity and teardown semantics without pretending to run
# worker code concurrently.
V3_TASK_SLOT_BYTES = 568
V3_TASK_RUNNING_OFFSET = 8

SEM_SERVICES = frozenset({"cre_sem", "del_sem", "twai_sem", "sig_sem"})
FLAG_SERVICES = frozenset({"cre_flg", "set_flg", "clr_flg", "twai_flg"})

# NORTi/uITRON error codes
E_OK = 0
E_PAR = -17
E_NOEXS = -18
E_NOID = -34
E_TMOUT = -50
E_QOVR = -51


class SemaphoreDeadlockError(AssertionError):
    """Raised when single-task simulation hits an infinite wait on a 0-count semaphore."""


def _read_cstr(uc, addr: int, max_len: int = 48) -> str:
    if not addr:
        return ""
    out = bytearray()
    for i in range(max_len):
        try:
            b = uc.mem_read(addr + i, 1)[0]
        except Exception:
            break
        if b == 0:
            break
        out.append(b)
    return out.decode("utf-8", errors="replace")


def _format_site(addr: int, syms: dict[str, int] | None = None) -> str:
    raw = addr & ~1
    if not syms:
        return f"0x{addr:08X}"
    best_name = None
    best_off = None
    for name, sym_addr in syms.items():
        base = sym_addr & ~1
        if base <= raw:
            off = raw - base
            if best_off is None or off < best_off:
                best_name = name
                best_off = off
    if best_name is not None and best_off is not None and best_off < 0x10000:
        return f"0x{addr:08X} ({best_name}+0x{best_off:x})"
    return f"0x{addr:08X}"


class NortiSemaphoreTracker:
    """Real counting-semaphore model with single-task infinite-wait deadlock detection."""

    def __init__(self, syms: dict[str, int] | None = None, max_sems: int = 16) -> None:
        self.syms = syms or {}
        self.max_sems = max_sems
        self.sems: dict[int, dict[str, object]] = {}
        self.next_id: int = 1
        self.created_count: int = 0
        self.deadlock_error: SemaphoreDeadlockError | None = None

    def reset(self) -> None:
        self.sems.clear()
        self.next_id = 1
        self.created_count = 0
        self.deadlock_error = None

    def handle(self, uc, name: str) -> None:
        r0 = uc.reg_read(UC_ARM_REG_R0)
        r1 = uc.reg_read(UC_ARM_REG_R1)
        lr = uc.reg_read(UC_ARM_REG_LR)

        if name == "cre_sem":
            if r1 == 0:
                ret = E_PAR
            else:
                _attr, init_cnt, max_cnt, name_ptr = struct.unpack("<IiiI", uc.mem_read(r1, 16))
                if max_cnt < 1 or init_cnt < 0 or init_cnt > max_cnt:
                    ret = E_PAR
                elif len(self.sems) >= self.max_sems:
                    ret = E_NOID
                else:
                    semid = self.next_id
                    self.next_id += 1
                    self.created_count += 1
                    self.sems[semid] = {
                        "count": init_cnt,
                        "max_count": max_cnt,
                        "name": _read_cstr(uc, name_ptr) or f"sem-{semid}",
                        "last_acquire_lr": 0,
                    }
                    ret = semid
        elif name == "del_sem":
            if r0 not in self.sems:
                ret = E_NOEXS
            else:
                del self.sems[r0]
                ret = E_OK
        elif name == "twai_sem":
            tmout = struct.unpack("<i", struct.pack("<I", r1))[0]
            sem = self.sems.get(r0)
            if sem is None:
                ret = E_NOEXS
            else:
                count = int(sem["count"])
                if count > 0:
                    sem["count"] = count - 1
                    sem["last_acquire_lr"] = lr
                    ret = E_OK
                elif tmout == -1:
                    holder_site = _format_site(int(sem["last_acquire_lr"]), self.syms)
                    wait_site = _format_site(lr, self.syms)
                    err = SemaphoreDeadlockError(
                        f"Deadlock: twai_sem(semid={r0} '{sem['name']}', tmout=-1) on count=0 "
                        f"at {wait_site}; held from {holder_site}"
                    )
                    self.deadlock_error = err
                    uc.emu_stop()
                    raise err
                else:
                    ret = E_TMOUT
        elif name == "sig_sem":
            sem = self.sems.get(r0)
            if sem is None:
                ret = E_NOEXS
            else:
                count = int(sem["count"])
                max_cnt = int(sem["max_count"])
                if count >= max_cnt:
                    ret = E_QOVR
                else:
                    sem["count"] = count + 1
                    ret = E_OK
        else:
            raise ValueError(f"Unknown semaphore service: {name}")

        uc.reg_write(UC_ARM_REG_R0, ret & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_PC, lr)


class NortiFlagTracker:
    """Small NORTi event-flag model for inline v3.1 API probes."""

    def __init__(self, max_flags: int = 8) -> None:
        self.max_flags = max_flags
        self.flags: dict[int, dict[str, object]] = {}
        self.next_id = 1
        self.created_count = 0

    def reset(self) -> None:
        self.flags.clear()
        self.next_id = 1
        self.created_count = 0

    def handle(self, uc, name: str) -> None:
        r0 = uc.reg_read(UC_ARM_REG_R0)
        r1 = uc.reg_read(UC_ARM_REG_R1)
        r2 = uc.reg_read(UC_ARM_REG_R2)
        r3 = uc.reg_read(UC_ARM_REG_R3)
        lr = uc.reg_read(UC_ARM_REG_LR)
        if name == "cre_flg":
            if not r1:
                ret = E_PAR
            elif len(self.flags) >= self.max_flags:
                ret = E_NOID
            else:
                _attr, pattern, name_ptr = struct.unpack("<III", uc.mem_read(r1, 12))
                flag_id = self.next_id
                self.next_id += 1
                self.created_count += 1
                self.flags[flag_id] = {"pattern": pattern, "name": _read_cstr(uc, name_ptr)}
                ret = flag_id
        elif name == "set_flg":
            flag = self.flags.get(r0)
            if flag is None:
                ret = E_NOEXS
            else:
                flag["pattern"] = int(flag["pattern"]) | r1
                ret = E_OK
        elif name == "clr_flg":
            flag = self.flags.get(r0)
            if flag is None:
                ret = E_NOEXS
            else:
                flag["pattern"] = int(flag["pattern"]) & r1
                ret = E_OK
        elif name == "twai_flg":
            flag = self.flags.get(r0)
            wait_ptr = r3
            sp = uc.reg_read(UC_ARM_REG_SP)
            timeout = struct.unpack("<i", uc.mem_read(sp, 4))[0]
            if flag is None:
                ret = E_NOEXS
            else:
                pattern = int(flag["pattern"])
                matched = (pattern & r1) == r1 if (r2 & 2) else (pattern & r1) != 0
                if matched:
                    if wait_ptr:
                        uc.mem_write(wait_ptr, struct.pack("<I", pattern))
                    if r2 & 4:
                        flag["pattern"] = pattern & ~r1
                    ret = E_OK
                elif timeout == 0:
                    ret = E_TMOUT
                else:
                    ret = E_TMOUT
        else:
            raise ValueError(f"Unknown flag service: {name}")
        uc.reg_write(UC_ARM_REG_R0, ret & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_PC, lr)


def _load_module_syms(root: Path, fallback: dict[str, int] | None = None) -> dict[str, int]:
    merged = dict(fallback or {})
    for lang in ("zh", "en"):
        elf_path = root / "tmp" / f"build-{lang}" / "fsx_v3_module.elf"
        if elf_path.is_file():
            for k, v in Elf32(elf_path).symbols().items():
                merged.setdefault(k, v)
            break
    return merged


def install_norti_stubs(machine) -> None:
    """Install checked signature stubs, returning at NORTi service entries.

    R9Machine already provides this integration boundary. Keeping installation
    in one helper also lets new per-app scenarios opt in explicitly and makes
    the test's ROM service contract traceable to fsx_v3_rom_signatures.json.
    """
    root = Path(__file__).resolve().parents[1]
    syms = _load_module_syms(root, getattr(machine, "syms", None))
    tracker = getattr(machine.mu, "_norti_sem_tracker", None) or getattr(machine, "_norti_sem_tracker", None)
    if tracker is not None:
        tracker.syms.update(syms)
        tracker.reset()
        machine._norti_sem_tracker = tracker
        machine.mu._norti_sem_tracker = tracker
    else:
        tracker = NortiSemaphoreTracker(syms=syms)
        machine._norti_sem_tracker = tracker
        machine.mu._norti_sem_tracker = tracker

    flag_tracker = getattr(machine.mu, "_norti_flag_tracker", None)
    if flag_tracker is None:
        flag_tracker = NortiFlagTracker()
        machine.mu._norti_flag_tracker = flag_tracker
        flag_tracker.reset()
        machine.mu._norti_flag_hooks = set()
    else:
        flag_tracker.reset()
    machine._norti_flag_tracker = flag_tracker

    registry_path = Path(__file__).with_name("fsx_v3_rom_signatures.json")
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    complete_tasks_on_start = bool(getattr(machine, "simulate_task_completion", False))
    for row in registry["signatures"]:
        name = row["name"]
        if name not in ROM_RETURNS and name not in SEM_SERVICES and name not in FLAG_SERVICES:
            continue
        address = int(row["address"], 0)
        machine.mu.mem_write(address, bytes.fromhex(row["bytes"]))

        if name in SEM_SERVICES:
            if tracker is not machine.mu._norti_sem_tracker or getattr(machine.mu, "_norti_sem_hooks_installed", False):
                continue
            def sem_stub(uc, _pc, _size, _ud, svc=name, trk=tracker):
                trk.handle(uc, svc)

            machine.mu.hook_add(UC_HOOK_CODE, sem_stub, begin=address, end=address)
        elif name in FLAG_SERVICES:
            installed = machine.mu._norti_flag_hooks
            if address in installed:
                continue
            def flag_stub(uc, _pc, _size, _ud, svc=name, trk=flag_tracker):
                trk.handle(uc, svc)
            machine.mu.hook_add(UC_HOOK_CODE, flag_stub, begin=address, end=address)
            installed.add(address)
        else:
            task_start_model = row.get("simulator", {}).get("task_start")
            def return_from_rom(uc, _pc, _size, _user_data, value=ROM_RETURNS[name],
                                svc=name, start_model=task_start_model):
                if (complete_tasks_on_start and svc == "sta_tsk"
                        and start_model == "complete"):
                    slot_index = uc.reg_read(UC_ARM_REG_R1)
                    if 0 <= slot_index < 4:
                        task_addr = syms.get("g_tasks", 0) + slot_index * V3_TASK_SLOT_BYTES
                        if task_addr:
                            uc.mem_write(task_addr + V3_TASK_RUNNING_OFFSET, b"\0\0\0\0")
                uc.reg_write(UC_ARM_REG_R0, value & 0xFFFFFFFF)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

            machine.mu.hook_add(UC_HOOK_CODE, return_from_rom,
                                begin=address, end=address)
    machine.mu._norti_sem_hooks_installed = True


def package_bytes(path: Path) -> tuple[bytes, bytes, int, int, int, int]:
    """Read an FXV3 app and return (file, code, bss, entry, flags, caps)."""
    data = path.read_bytes()
    if data[:4] != b"FXV3":
        raise ValueError(f"{path} is not an FXV3 package")
    code_offset, code_size, bss_size = struct.unpack_from("<III", data, 36)
    entry = struct.unpack_from("<I", data, 32)[0]
    flags = struct.unpack_from("<I", data, 12)[0]
    caps = struct.unpack_from("<I", data, 16)[0]
    code = data[code_offset:code_offset + code_size]
    if len(code) != code_size:
        raise ValueError(f"{path} code segment is truncated")
    return data, code, bss_size, entry, flags, caps


def run_r9_desktop_lifecycle(machine, package: bytes, filename: str,
                             *, back_after_ticks: int = 12,
                             extra_touches: tuple[tuple[int, int], ...] = (),
                             on_flip_extra=None, on_delay_extra=None) -> dict[str, int | bool]:
    """Launch one FXV3 test alias from the real FSX desktop and return via BACK.

    The package bytes still carry FXV3 magic; the .FXA filename is a test-only
    desktop alias produced by build_r9.py. NORTi entry stubs are installed by
    R9Machine from the same checked signature registry.
    """
    if package[:4] != b"FXV3":
        raise ValueError("desktop lifecycle fixture must contain an FXV3 package")
    from test_fsx_r9 import ROOT_SITE

    machine.vfs[filename] = package
    machine.touch_queue.clear()
    handles_back = bool(struct.unpack_from("<I", package, 12)[0] & (1 << 3))
    state: dict[str, int | bool] = {"started": False, "seen_active": False,
                                   "ticks": 0, "present_flips": 0, "returned": False}
    splash_budget = 36 if "ENTER.ftx1on" in machine.vfs_ui else 24
    prefix_ready = False
    snapshot_prefix = (os.environ.get("FSX_NO_SNAPSHOT") != "1"
                       and on_flip_extra is None and on_delay_extra is None
                       and machine.on_flip_cb is None and machine.on_delay_cb is None)
    if snapshot_prefix:
        machine_type = type(machine)
        old_snapshot_mode = machine_type._ALLOW_DESKTOP_SNAPSHOT
        machine_type._ALLOW_DESKTOP_SNAPSHOT = True
        try:
            machine.run_from_root_hook(max_ticks=1)
            prefix_ready = machine.delay_count >= splash_budget + 1
        finally:
            machine_type._ALLOW_DESKTOP_SNAPSHOT = old_snapshot_mode

    def stop_after_root_return(uc, _addr, _size, _ud):
        if state["seen_active"] and not machine.read_u32(machine.syms["fsx"] + 0x124):
            state["returned"] = True
            uc.emu_stop()

    return_hook = machine.mu.hook_add(
        UC_HOOK_CODE, stop_after_root_return,
        begin=ROOT_SITE + 4, end=ROOT_SITE + 4,
    )

    def on_flip(mach, count, ptr):
        if mach.read_u32(mach.syms["fsx"] + 0x124):
            state["started"] = True
            state["seen_active"] = True
            state["present_flips"] = int(state["present_flips"]) + 1
        if on_flip_extra is not None:
            on_flip_extra(mach, count, ptr)

    def on_delay(mach, count):
        if on_delay_extra is not None:
            on_delay_extra(mach, count)
        if count == 1:
            mach.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
        if not mach.read_u32(mach.syms["fsx"] + 0x124):
            if state["started"]:
                state["returned"] = True
            return
        state["started"] = True
        state["ticks"] = int(state["ticks"]) + 1
        if state["ticks"] == 2 and extra_touches:
            for x, y in extra_touches:
                mach.touch_queue.extend([(2, x, y), (1, 0, 0)])
        if state["ticks"] == back_after_ticks:
            # CUBE3D's explicit Back control is at the right of its app bar.
            # Other migrated screens consume the common platform BACK state.
            if filename.upper().startswith("CUBE3D"):
                mach.touch_queue.extend([(2, 730, 24), (1, 0, 0), (0, 0, 0)])
            elif filename.upper().startswith("DEMO3"):
                mach.touch_queue.extend([(2, 60, 400), (1, 0, 0), (0, 0, 0)])
                mach.write_u32(mach.syms["fsx_back_pending"], 1)
            elif handles_back or mach.read_u32(mach.syms["fsx_back_mode"]) == 1:
                def send_back(mm):
                    from test_fsx_r9 import KEY_SLOTS
                    mm.mu.mem_write(KEY_SLOTS, struct.pack("<H", 0x030A))
                    mm.invoke_sender(0x030A, 1)
                    mm.invoke_sender(0x030A, 0)
                    mm.mu.mem_write(KEY_SLOTS, b"\0\0")
                mach._pending_actions.append(send_back)
                mach.mu.emu_stop()
            else:
                mach.write_u32(mach.syms["fsx_back_pending"], 1)

    machine.on_flip_cb = on_flip
    machine.on_delay_cb = on_delay
    machine._pending_actions = []
    try:
        if prefix_ready:
            # The original first-delay callback only seeds this initial tap before
            # the app is active. Apply it after the reusable desktop prefix instead.
            machine.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
            machine.max_delays = splash_budget + back_after_ticks + 24
            machine._ret(0)
            pc = machine.mu.reg_read(UC_ARM_REG_PC) | (
                1 if (machine.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
            machine.mu.emu_start(pc, 0, count=3_000_000_000)
            machine._cache_model_raise_if_unsafe()
        else:
            machine.run_from_root_hook(max_ticks=back_after_ticks + 24)
        while machine._pending_actions:
            actions = list(machine._pending_actions)
            machine._pending_actions.clear()
            ctx = machine.mu.context_save()
            for action in actions:
                action(machine)
            machine.mu.context_restore(ctx)
            pc = machine.mu.reg_read(UC_ARM_REG_PC) | (
                1 if (machine.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
            machine.mu.emu_start(pc, 0, count=3_000_000_000)
    finally:
        machine.mu.hook_del(return_hook)
    tracker = getattr(machine, "_norti_sem_tracker", None)
    if tracker is not None and tracker.deadlock_error is not None:
        raise tracker.deadlock_error
    state["returned"] = not bool(machine.read_u32(machine.syms["fsx"] + 0x124))
    return state


# --- Merged from R15 lane E (team-lead): signature-preserving stubs on a raw Uc ---
def install_v3_rom_stubs(mu: _Uc, *, root: Path,
                         complete_task_on_delay: bool = False,
                         complete_task_on_start: bool = False) -> list:
    """Install signature-preserving return hooks for the NORTi calls v3 uses."""
    registry_path = root / "impl" / "fsx_v3_rom_signatures.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    module_elf_path = root / "tmp" / "build-zh" / "fsx_v3_module.elf"
    if not module_elf_path.is_file():
        module_elf_path = root / "tmp" / "build-en" / "fsx_v3_module.elf"
    syms = Elf32(module_elf_path).symbols()
    task_slots_addr = syms["g_tasks"]
    existing_tracker = getattr(mu, "_norti_sem_tracker", None)
    if existing_tracker is not None:
        existing_tracker.syms.update(syms)
        existing_tracker.reset()
        tracker = existing_tracker
    else:
        tracker = NortiSemaphoreTracker(syms=syms)
        mu._norti_sem_tracker = tracker
    hooks = []

    for row in registry["signatures"]:
        name = row["name"]
        if name not in ROM_RETURNS and name not in SEM_SERVICES:
            continue
        address = int(row["address"], 0)
        mu.mem_write(address, bytes.fromhex(row["bytes"]))

        if name in SEM_SERVICES:
            if existing_tracker is not None:
                continue

            def sem_ret(uc, _pc, _size, _ud, svc=name, trk=tracker):
                trk.handle(uc, svc)

            hooks.append(mu.hook_add(UC_HOOK_CODE, sem_ret, begin=address, end=address))
        else:
            task_start_model = row.get("simulator", {}).get("task_start")
            def rom_ret(uc, _pc, _size, _ud, state=name, start_model=task_start_model):
                value = ROM_RETURNS[state]
                if (complete_task_on_start and state == "sta_tsk"
                        and start_model == "complete"):
                    slot_index = uc.reg_read(UC_ARM_REG_R1)
                    if 0 <= slot_index < 4:
                        task_addr = task_slots_addr + slot_index * V3_TASK_SLOT_BYTES
                        uc.mem_write(task_addr + V3_TASK_RUNNING_OFFSET, b"\0\0\0\0")
                if state == "dly_tsk" and complete_task_on_delay:
                    uc.mem_write(task_slots_addr + 8, b"\0\0\0\0")
                uc.reg_write(UC_ARM_REG_R0, value)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

            hooks.append(mu.hook_add(UC_HOOK_CODE, rom_ret, begin=address, end=address))
    return hooks
