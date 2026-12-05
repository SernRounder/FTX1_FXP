"""Shared NORTi service stubs for v3 applications running in R9Machine."""
from __future__ import annotations

import json
import subprocess
import struct
import sys as _sys
from pathlib import Path

from unicorn import UC_HOOK_CODE, Uc as _Uc
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1

_ROOT_APPS = Path(__file__).resolve().parents[1] / "apps"
if str(_ROOT_APPS) not in _sys.path:
    _sys.path.insert(0, str(_ROOT_APPS))
from fsx_v3_pack import Elf32  # noqa: E402


def build_inline_v3_pkg(build_dir: Path, slug: str, c_src: str, *,
                        name_zh: str, name_en: str,
                        summary_zh: str, summary_en: str,
                        font_package: Path | None = None,
                        icon_path: Path | None = None) -> bytes:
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
    from fsx_v3_pack import pack_app
    pack_app(elf, pkg, name_zh=name_zh, name_en=name_en,
             summary_zh=summary_zh, summary_en=summary_en, icon_path=icon_path,
             font_package=font_package)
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

    def __init__(self, syms: dict[str, int] | None = None, max_sems: int = 8) -> None:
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
        return

    tracker = NortiSemaphoreTracker(syms=syms)
    machine._norti_sem_tracker = tracker
    machine.mu._norti_sem_tracker = tracker

    registry_path = Path(__file__).with_name("fsx_v3_rom_signatures.json")
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    complete_tasks_on_start = bool(getattr(machine, "simulate_task_completion", False))
    for row in registry["signatures"]:
        name = row["name"]
        if name not in ROM_RETURNS and name not in SEM_SERVICES:
            continue
        address = int(row["address"], 0)
        machine.mu.mem_write(address, bytes.fromhex(row["bytes"]))

        if name in SEM_SERVICES:
            def sem_stub(uc, _pc, _size, _ud, svc=name, trk=tracker):
                trk.handle(uc, svc)

            machine.mu.hook_add(UC_HOOK_CODE, sem_stub, begin=address, end=address)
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
    machine.vfs[filename] = package
    machine.touch_queue.clear()
    state: dict[str, int | bool] = {"started": False, "ticks": 0, "present_flips": 0,
                                   "returned": False}

    def on_flip(mach, count, ptr):
        if mach.read_u32(mach.syms["fsx"] + 0x124):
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
            else:
                mach.write_u32(mach.syms["fsx_back_pending"], 1)

    machine.on_flip_cb = on_flip
    machine.on_delay_cb = on_delay
    machine.run_from_root_hook(max_ticks=back_after_ticks + 24)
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
