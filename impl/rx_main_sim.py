#!/usr/bin/env python3
"""Reusable RX instruction harness for Yaesu FTX-1 MAIN V0113 images."""
from __future__ import annotations

import collections
import dataclasses
import hashlib
import os
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Mapping, Sequence

sys.dont_write_bytecode = True

MAIN_BASE = 0xFFE00000
MAIN_LIMIT = 0xFFF88000
MAIN_SIZE = MAIN_LIMIT - MAIN_BASE
ABI_PROBE_ADDR = 0x00010100
ABI_BSR_ADDR = 0x00010200
WORK = Path(__file__).resolve().parents[1]
RX_TOOLS = ("rx-elf-as", "rx-elf-ld", "rx-elf-objcopy", "rx-elf-gcc")


def _resolve_executable(env_name: str, command: str, relative_path: str) -> Path | None:
    configured = os.environ.get(env_name)
    if configured:
        candidate = Path(configured).expanduser()
        if candidate.is_file():
            return candidate.resolve()
    found = shutil.which(command)
    if found:
        return Path(found).resolve()
    candidate = WORK / relative_path
    return candidate.resolve() if candidate.is_file() else None


def _resolve_toolchain() -> Path | None:
    candidates = [Path(value).expanduser()
                  for value in (os.environ.get("FSX_RX_TOOLCHAIN"), os.environ.get("FXP_RX_TOOLCHAIN"))
                  if value]
    path_tools = [shutil.which(name) for name in RX_TOOLS]
    if all(path_tools):
        parents = {Path(tool).resolve().parent for tool in path_tools if tool}
        if len(parents) == 1:
            candidates.append(parents.pop())
    candidates.append(WORK / "tools" / "rx-toolchain" / "bin")
    for candidate in candidates:
        if all((candidate / name).is_file() for name in RX_TOOLS):
            return candidate.resolve()
    return None


SIMULATOR = _resolve_executable(
    "FSX_RX_SIMULATOR", "rx-elf-run-main-adapted-ext",
    "tools/rx-sim/bin/rx-elf-run-main-adapted-ext",
)
ORIGINAL_SIMULATOR = _resolve_executable(
    "FSX_RX_ORIGINAL_SIMULATOR", "rx-elf-run", "tools/rx-sim/bin/rx-elf-run",
)
TOOLCHAIN = _resolve_toolchain()
# Full verification runs set FSX_REQUIRE_RX_SIM=1 so a missing simulator fails loudly
# instead of letting MAIN RX regressions skip silently.
if os.environ.get("FSX_REQUIRE_RX_SIM") == "1" and (SIMULATOR is None or TOOLCHAIN is None):
    raise RuntimeError(
        "FSX_REQUIRE_RX_SIM=1 but the RX simulator or RX toolchain was not found; "
        "set FSX_RX_SIMULATOR and FSX_RX_TOOLCHAIN (or FXP_RX_TOOLCHAIN)"
    )
SFL_TOOLS = WORK / "release-inputs" / "vendor" / "fxp" / "tools"
DEFAULT_TMPDIR = Path(os.environ.get(
    "FSX_SCI1_RX_TMPDIR", str(WORK / "tmp" / "sci1-e9-rx"),
))


@dataclasses.dataclass(frozen=True)
class Stub:
    """Assembly replacement for one non-target callee in the MAIN image."""

    address: int
    assembly: str
    behavior: str
    reason: str


@dataclasses.dataclass(frozen=True)
class CallRequest:
    address: int
    args: tuple[int, ...]


@dataclasses.dataclass(frozen=True)
class ReadRequest:
    name: str
    address: int
    size: int


@dataclasses.dataclass(frozen=True)
class RunResult:
    calls: tuple[int, ...]
    memory: Mapping[str, bytes]
    pc_hits: Mapping[int, int]
    mnemonics: Mapping[str, int]
    instructions: int | None
    elapsed_seconds: float
    image_sha256: str
    simulator_sha256: str
    stub_overlays: Mapping[int, bytes]

    def pc_hit_count(self, address: int) -> int:
        return self.pc_hits.get(address & 0xFFFFFFFF, 0)

    def read_memory(self, name: str) -> bytes:
        try:
            return self.memory[name]
        except KeyError as exc:
            raise KeyError(f"未捕获内存快照 {name!r}") from exc


class RXMainSim:
    """Queue memory operations and ABI calls, then run one isolated simulation session.

    `write_memory()` adds initial RAM bytes as ELF load segments and must precede
    calls. `regs` accepts ABI argument registers r1-r4 plus optional `stack`
    arguments. The RX compiler manages R0 frames and call/return instructions.
    `capture_memory()` records RAM at its position in the queued operation list.
    """

    def __init__(
        self,
        image: str | Path,
        *,
        stubs: Sequence[Stub] = (),
        image_format: str = "auto",
        tmpdir: str | Path = DEFAULT_TMPDIR,
        simulator: str | Path | None = SIMULATOR,
        toolchain: str | Path | None = TOOLCHAIN,
        trace: bool = True,
        timeout: float = 60.0,
    ) -> None:
        self.image_path = Path(image).resolve()
        self.image_format = image_format
        self.stubs = tuple(stubs)
        if len({stub.address for stub in self.stubs}) != len(self.stubs):
            raise ValueError("stub 地址不能重复")
        self.tmpdir = Path(tmpdir).resolve()
        self.trace = trace
        self.timeout = timeout
        self._ops: list[tuple[str, object]] = []
        self._call_count = 0
        self._read_names: set[str] = set()
        self.result: RunResult | None = None
        if not self.image_path.is_file():
            raise FileNotFoundError(self.image_path)
        if simulator is None:
            raise FileNotFoundError(
                "RX simulator not found; set FSX_RX_SIMULATOR, install it on PATH, "
                "or place it under tools/rx-sim/bin"
            )
        if toolchain is None:
            raise FileNotFoundError(
                "RX toolchain not found; set FSX_RX_TOOLCHAIN, put all RX tools on PATH, "
                "or place them under tools/rx-toolchain/bin"
            )
        self.simulator = Path(simulator).resolve()
        self.toolchain = Path(toolchain).resolve()
        if not self.simulator.is_file():
            raise FileNotFoundError(self.simulator)
        for tool in ("rx-elf-as", "rx-elf-ld", "rx-elf-objcopy", "rx-elf-gcc"):
            if not (self.toolchain / tool).is_file():
                raise FileNotFoundError(self.toolchain / tool)
        self.tmpdir.mkdir(parents=True, exist_ok=True)

    def write_memory(self, address: int, data: bytes | bytearray | Sequence[int]) -> None:
        self._ensure_mutable()
        if any(kind != "write" for kind, _payload in self._ops):
            raise RuntimeError("内存初始化必须在 call() 和 capture_memory() 之前排队")
        blob = bytes(data)
        if not blob:
            raise ValueError("写入数据不能为空")
        self._check_address(address, len(blob))
        self._ops.append(("write", (address, blob)))

    def call(self, address: int, regs: Mapping[str, object] | None = None) -> int:
        """Queue a function call using RX ABI argument registers and stack slots."""
        self._ensure_mutable()
        if address < 0 or address > 0xFFFFFFFF:
            raise ValueError(f"函式地址越界：{address!r}")
        regs = regs or {}
        values: dict[int, int] = {}
        stack: Sequence[int] = ()
        for name, value in regs.items():
            if name == "stack":
                if not isinstance(value, (list, tuple)):
                    raise TypeError("regs['stack'] 必须是参数序列")
                stack = value
                continue
            match = re.fullmatch(r"r([0-9]+)", name.lower())
            if not match:
                raise ValueError(f"不支持的寄存器键：{name}")
            index = int(match.group(1))
            if index == 0:
                raise ValueError("R0 是 RX 栈指针，由 ABI 包装器管理")
            if index > 4:
                raise ValueError("请将第 5 个及后续 ABI 参数放入 regs['stack']")
            values[index] = int(value) & 0xFFFFFFFF
        if values and sorted(values) != list(range(1, max(values) + 1)):
            raise ValueError("R1–R4 参数必须连续，不能跳过参数位置")
        args = tuple(values.get(i, 0) for i in range(1, max(values, default=0) + 1))
        args += tuple(int(value) & 0xFFFFFFFF for value in stack)
        call_id = self._call_count
        self._call_count += 1
        self._ops.append(("call", CallRequest(address & 0xFFFFFFFF, args)))
        return call_id

    def capture_memory(self, name: str, address: int, size: int) -> None:
        """Queue a RAM snapshot at the current point in the operation sequence."""
        self._ensure_mutable()
        if not name or not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
            raise ValueError(f"快照名称格式无效：{name!r}")
        if name in self._read_names:
            raise ValueError(f"快照名称重复：{name}")
        self._check_address(address, size)
        if size <= 0:
            raise ValueError("快照长度必须大于 0")
        self._read_names.add(name)
        self._ops.append(("read", ReadRequest(name, address, size)))

    def read_memory(self, name: str) -> bytes:
        """Read a snapshot captured with `capture_memory()` after `run()`."""
        if self.result is None:
            raise RuntimeError("请先调用 run()，再读取内存快照")
        return self.result.read_memory(name)

    def run(self) -> RunResult:
        self._ensure_mutable()
        started = time.monotonic()
        image_sha = hashlib.sha256(self.image_path.read_bytes()).hexdigest()
        simulator_sha = hashlib.sha256(self.simulator.read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory(prefix="rx-main-sim-", dir=self.tmpdir) as raw_work:
            work = Path(raw_work)
            flat_image, stub_overlays = self._prepare_flash_image(work)
            self._build_runner(work, flat_image)
            env = os.environ.copy()
            env["TMPDIR"] = str(self.tmpdir)
            env["FSX_TASK_TMPDIR"] = str(self.tmpdir)
            env["LC_ALL"] = "C"
            run_started = time.monotonic()
            try:
                plain_output = _run_simulator(
                    [str(self.simulator), "-e", str(work / "runner.elf")],
                    cwd=work,
                    env=env,
                    timeout=self.timeout,
                )
            except RuntimeError as exc:
                if self.trace:
                    trace_output = _run_simulator(
                        [str(self.simulator), "-t", "-d", "-e", str(work / "runner.elf")],
                        cwd=work,
                        env=env,
                        timeout=self.timeout,
                        allow_nonzero=True,
                    )
                    raise RuntimeError(
                        f"{exc}\n失败调用 trace 尾部：\n{_last_lines(trace_output, 80)}"
                    ) from exc
                raise
            if "RX_SCRIPT_DONE" not in plain_output:
                raise RuntimeError(
                    f"harness 未到达结束标记；最近输出：\n{_last_lines(plain_output, 40)}"
                )
            calls, memory = _parse_results(plain_output)
            if len(calls) != self._call_count:
                raise RuntimeError(f"调用结果缺失：期望 {self._call_count} 项，实际 {len(calls)} 项")
            missing = self._read_names - memory.keys()
            if missing:
                raise RuntimeError(f"内存快照缺失：{', '.join(sorted(missing))}")
            if self.trace:
                remaining = self.timeout - (time.monotonic() - run_started)
                if remaining <= 0:
                    raise TimeoutError(f"rx-elf-run 输出采集已用尽 {self.timeout:.1f}s 限时")
                trace_output = _run_simulator(
                    [str(self.simulator), "-d", "-e", str(work / "runner.elf")],
                    cwd=work,
                    env=env,
                    timeout=remaining,
                )
                pc_hits, mnemonics = _parse_trace(trace_output)
                if pc_hits.get(0, 0):
                    raise RuntimeError(
                        f"检测到异常 PC=0 跳转 {pc_hits[0]} 次；最近输出：\n"
                        f"{_last_lines(trace_output, 30)}"
                    )
                instructions_match = re.search(r"\binsns:\s*([0-9,]+)", trace_output)
            else:
                pc_hits, mnemonics = {}, {}
                instructions_match = re.search(r"\binsns:\s*([0-9,]+)", plain_output)
            elapsed = time.monotonic() - run_started
            instructions = (
                int(instructions_match.group(1).replace(",", ""))
                if instructions_match
                else sum(pc_hits.values()) if self.trace else None
            )
            self.result = RunResult(
                calls=tuple(calls),
                memory=memory,
                pc_hits=pc_hits,
                mnemonics=mnemonics,
                instructions=instructions,
                elapsed_seconds=elapsed,
                image_sha256=image_sha,
                simulator_sha256=simulator_sha,
                stub_overlays=stub_overlays,
            )
            return self.result

    def _prepare_flash_image(self, work: Path) -> tuple[Path, dict[int, bytes]]:
        kind = self.image_format
        if kind == "auto":
            kind = "sfl" if self.image_path.suffix.lower() == ".sfl" else "bin"
        if kind == "sfl":
            sys_path_insert(SFL_TOOLS)
            import sfl_image  # type: ignore[import-not-found]

            _header, records = sfl_image.read_main(self.image_path.read_bytes())
            image = bytearray(b"\xff") * MAIN_SIZE
            for record_type, address, data, valid in records:
                if not valid:
                    raise ValueError(f"MAIN SFL 含错误的 S-record 校验：{address:#010x}")
                if record_type not in ("1", "2", "3"):
                    continue
                for offset, value in enumerate(data):
                    location = address + offset
                    if MAIN_BASE <= location < MAIN_LIMIT:
                        image[location - MAIN_BASE] = value
        elif kind == "bin":
            image = bytearray(self.image_path.read_bytes())
            if len(image) != MAIN_SIZE:
                raise ValueError(
                    f"解码镜像必须覆盖 {MAIN_BASE:#010x}..{MAIN_LIMIT:#010x}，"
                    f"长度应为 {MAIN_SIZE:#x}，实际为 {len(image):#x}"
                )
        else:
            raise ValueError("image_format 只能是 auto、sfl 或 bin")

        overlays: dict[int, bytes] = {}
        if self.stubs:
            stub_source = work / "stubs.S"
            stub_source.write_text(_render_stubs(self.stubs), encoding="ascii")
            stub_elf = work / "stubs.elf"
            stub_srec = work / "stubs.srec"
            stub_ld = work / "stubs.ld"
            stub_ld.write_text(_render_stub_linker(self.stubs), encoding="ascii")
            self._command([self.toolchain / "rx-elf-as", str(stub_source), "-o", str(work / "stubs.o")], work)
            self._command(
                [self.toolchain / "rx-elf-ld", "-T", str(stub_ld), str(work / "stubs.o"), "-o", str(stub_elf)],
                work,
            )
            self._command(
                [self.toolchain / "rx-elf-objcopy", "-O", "srec", str(stub_elf), str(stub_srec)], work
            )
            sys_path_insert(SFL_TOOLS)
            import sfl_image  # type: ignore[import-not-found]

            previous: dict[int, int] = {}
            for line in stub_srec.read_text(encoding="ascii").splitlines():
                record = sfl_image.sfl.parse_srecord(line)
                if not record:
                    continue
                record_type, address, data, valid = record
                if not valid:
                    raise ValueError(f"stub S-record 校验错误：{address:#010x}")
                if record_type not in ("1", "2", "3"):
                    continue
                for offset, value in enumerate(data):
                    location = address + offset
                    if not MAIN_BASE <= location < MAIN_LIMIT:
                        raise ValueError(f"stub 地址不在 MAIN 镜像范围：{location:#010x}")
                    previous[location] = image[location - MAIN_BASE]
                    image[location - MAIN_BASE] = value
            stub_addresses = sorted(stub.address for stub in self.stubs)
            for stub in self.stubs:
                next_address = min((addr for addr in stub_addresses if addr > stub.address), default=MAIN_LIMIT)
                addresses = sorted(a for a in previous if stub.address <= a < next_address)
                if addresses:
                    overlays[stub.address] = bytes(previous[address] for address in addresses)
        flat_image = work / "main_image.bin"
        flat_image.write_bytes(image)
        return flat_image, overlays

    def _build_runner(self, work: Path, flat_image: Path) -> None:
        runner_source = work / "runner.c"
        runner_source.write_text(_render_runner(self._ops), encoding="ascii")
        start_source = work / "start.S"
        start_source.write_text(_START_ASSEMBLY, encoding="ascii")
        memory_source = work / "memory_init.S"
        memory_source.write_text(_render_memory_init(self._ops), encoding="ascii")
        linker = work / "runner.ld"
        linker.write_text(_render_runner_linker(self._ops), encoding="ascii")
        image_object = work / "main_image.o"
        self._command(
            [
                self.toolchain / "rx-elf-objcopy",
                "-I", "binary", "-O", "elf32-rx-le", "-B", "rx",
                "--rename-section", ".data=.main_image,alloc,load,readonly,code,contents",
                "--change-section-vma", ".main_image=0xffe00000",
                str(flat_image), str(image_object),
            ],
            work,
        )
        self._command(
            [self.toolchain / "rx-elf-as", str(start_source), "-o", str(work / "start.o")], work
        )
        self._command(
            [self.toolchain / "rx-elf-as", str(memory_source), "-o", str(work / "memory_init.o")], work
        )
        self._command(
            [
                self.toolchain / "rx-elf-gcc", "-c", "-O0", "-ffreestanding", "-fno-builtin",
                "-fno-stack-protector", "-fno-common", "-fno-function-sections",
                str(runner_source), "-o", str(work / "runner.o"),
            ],
            work,
        )
        self._command(
            [
                self.toolchain / "rx-elf-ld", "--relax", "-T", str(linker),
                str(work / "start.o"), str(work / "memory_init.o"),
                str(work / "runner.o"), str(image_object),
                "-Map", str(work / "runner.map"), "-o", str(work / "runner.elf"),
            ],
            work,
        )

    def _command(self, command: Sequence[str | Path], cwd: Path) -> None:
        env = os.environ.copy()
        env["TMPDIR"] = str(self.tmpdir)
        env["FSX_TASK_TMPDIR"] = str(self.tmpdir)
        env["LC_ALL"] = "C"
        completed = subprocess.run(
            [str(item) for item in command],
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=self.timeout,
            check=False,
            preexec_fn=_limit_virtual_memory,
        )
        if completed.returncode:
            raise RuntimeError(
                f"构建命令失败 ({completed.returncode}): {' '.join(map(str, command))}\n"
                f"{_last_lines(completed.stdout, 50)}"
            )

    def _ensure_mutable(self) -> None:
        if self.result is not None:
            raise RuntimeError("一次 RXMainSim 实例只能执行一次 run()")

    @staticmethod
    def _check_address(address: int, size: int) -> None:
        if address < 0 or size < 0 or address + size > 0x1_0000_0000:
            raise ValueError(f"内存区间越界：{address:#x}+{size:#x}")


def _render_runner(ops: Sequence[tuple[str, object]]) -> str:
    lines = [
        "#include <stdint.h>",
        "uint32_t rx_abi_fold(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);",
        "typedef uint32_t (*rx_fn_0)(void);",
        "typedef uint32_t (*rx_fn_1)(uint32_t);",
        "typedef uint32_t (*rx_fn_2)(uint32_t, uint32_t);",
        "typedef uint32_t (*rx_fn_3)(uint32_t, uint32_t, uint32_t);",
        "typedef uint32_t (*rx_fn_4)(uint32_t, uint32_t, uint32_t, uint32_t);",
        "typedef uint32_t (*rx_fn_5)(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);",
        "typedef uint32_t (*rx_fn_6)(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);",
        "typedef uint32_t (*rx_fn_7)(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);",
        "typedef uint32_t (*rx_fn_8)(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);",
        "static volatile uint8_t *const tdr = (volatile uint8_t *)(uintptr_t)0x00088263u;",
        "static void emit(uint8_t value) { *tdr = value; }",
        "static void emit_text(const char *text) { while (*text) emit((uint8_t)*text++); }",
        "static void emit_hex8(uint8_t value) {",
        '  static const char digits[] = "0123456789ABCDEF";',
        "  emit((uint8_t)digits[value >> 4]); emit((uint8_t)digits[value & 15u]);",
        "}",
        "static void emit_hex32(uint32_t value) {",
        "  emit_hex8((uint8_t)(value >> 24)); emit_hex8((uint8_t)(value >> 16));",
        "  emit_hex8((uint8_t)(value >> 8)); emit_hex8((uint8_t)value);",
        "}",
        "__attribute__((section(\".abi_probe\"), noinline, used))",
        "uint32_t rx_abi_probe(uint32_t a, uint32_t b, uint32_t c, uint32_t d, uint32_t e)",
        "{",
        "  volatile uint32_t frame = 0x13579BDFu;",
        "  return rx_abi_fold(a, b, c, d, e) + frame;",
        "}",
        "__attribute__((section(\".abi_probe\"), noinline, used))",
        "uint32_t rx_abi_fold(uint32_t a, uint32_t b, uint32_t c, uint32_t d, uint32_t e)",
        "{",
        "  volatile uint32_t local = e;",
        "  return a + b + c + d + local;",
        "}",
    ]
    lines += ["uint32_t run_ops(void) {", "  uint32_t call_result = 0u;"]
    call_index = 0
    for op_index, (kind, payload) in enumerate(ops):
        if kind == "write":
            continue
        elif kind == "call":
            request: CallRequest = payload  # type: ignore[assignment]
            argc = len(request.args)
            if argc > 8:
                raise ValueError("rx_main_sim.call 最多支持 8 个 ABI 参数")
            if argc == 0:
                lines.append(
                    f"  call_result = ((rx_fn_0)(uintptr_t)0x{request.address:08x}u)();"
                )
            else:
                args = ", ".join(f"0x{value:08x}u" for value in request.args)
                lines.append(
                    f"  call_result = ((rx_fn_{argc})(uintptr_t)0x{request.address:08x}u)({args});"
                )
            lines += [
                '  emit_text("RXCALL ");',
                f"  emit_hex8({call_index}u); emit((uint8_t)' ');",
                "  emit_hex32(call_result); emit((uint8_t)'\\n');",
            ]
            call_index += 1
        elif kind == "read":
            request: ReadRequest = payload  # type: ignore[assignment]
            name_bytes = request.name.encode("ascii")
            lines.append('  emit_text("RXMEM ");')
            for value in name_bytes:
                lines.append(f"  emit((uint8_t)'{chr(value)}');")
            lines += [
                "  emit((uint8_t)' ');",
                f"  for (uint32_t i = 0u; i < {request.size}u; ++i) {{",
                f"    emit_hex8(*((volatile uint8_t *)(uintptr_t)0x{request.address:08x}u + i));",
                "  }",
                "  emit((uint8_t)'\\n');",
            ]
    lines += ['  emit_text("RX_SCRIPT_DONE\\n");', "  return 0u;", "}", ""]
    return "\n".join(lines)


def _render_stubs(stubs: Sequence[Stub]) -> str:
    lines: list[str] = []
    for index, stub in enumerate(stubs):
        if not stub.assembly.strip():
            raise ValueError(f"stub {stub.address:#010x} 内容为空")
        lines += [f'.section .stub_{index},"ax"', stub.assembly.strip(), ""]
    return "\n".join(lines)


def _render_stub_linker(stubs: Sequence[Stub]) -> str:
    sections = "\n".join(
        f"  .stub_{index} 0x{stub.address:08x} : {{ *(.stub_{index}) }}"
        for index, stub in enumerate(stubs)
    )
    return "SECTIONS\n{\n" + sections + "\n}\n"


def _render_memory_init(ops: Sequence[tuple[str, object]]) -> str:
    lines: list[str] = []
    for index, (kind, payload) in enumerate(ops):
        if kind != "write":
            continue
        _address, blob = payload  # type: ignore[misc]
        values = ", ".join(f"0x{value:02x}" for value in blob)
        lines += [f'.section .meminit_{index},"aw"', f".byte {values}", ""]
    return "\n".join(lines)


def _render_runner_linker(ops: Sequence[tuple[str, object]]) -> str:
    memory_phdrs = []
    memory_sections = []
    for index, (kind, payload) in enumerate(ops):
        if kind != "write":
            continue
        address, _blob = payload  # type: ignore[misc]
        memory_phdrs.append(f"  mem_{index} PT_LOAD FLAGS(6);")
        memory_sections.append(
            f"  .meminit_{index} 0x{address:08x} : {{ *(.meminit_{index}) }} :mem_{index}"
        )
    phdrs = "\n".join(
        [
            "  startup PT_LOAD FLAGS(5);",
            "  data PT_LOAD FLAGS(6);",
            "  code PT_LOAD FLAGS(5);",
            "  flash PT_LOAD FLAGS(5);",
            *memory_phdrs,
        ]
    )
    sections = "\n".join(
        [
            "  .text.start 0x00010000 : { *(.text.start) } :startup",
            "  .abi_probe 0x00010100 : { *(.abi_probe) } :startup",
            "  .abi_bsr 0x00010200 : { *(.abi_bsr) } :startup",
            "  .C 0x00012000 : { *(C C.*) *(.rodata*) } :data",
            "  .data : { *(.data*) } :data",
            "  .bss : { *(.bss*) *(COMMON) } :data",
            *memory_sections,
            "  .P 0x00019000 : { *(P P.*) *(.text*) } :code",
            "  .main_image 0xffe00000 : { *(.main_image) } :flash",
            "  /DISCARD/ : { *(.comment) *(.note*) }",
        ]
    )
    return f"ENTRY(_start)\nPHDRS\n{{\n{phdrs}\n}}\nSECTIONS\n{{\n{sections}\n}}\n"

_START_ASSEMBLY = """.section .text.start,"ax"
.global _start
.extern _run_ops
_start:
    mov.l #0x0001f000, r0
    mov.l #_run_ops, r14
    jsr r14
    mov.l #0x00088263, r14
    mov.b #3, [r14]
    mov.b #3, [r14]
    mov.b r1, [r14]
1:
    nop
    bra.a 1b
.section .abi_bsr,"ax"
.global _rx_abi_bsr
_rx_abi_bsr:
    bsr _rx_abi_bsr_target
    rts
_rx_abi_bsr_target:
    mov.l #0x5a, r1
    rts
"""


def _run_simulator(
    command: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str],
    timeout: float,
    allow_nonzero: bool = False,
) -> str:
    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            env=dict(env),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
            preexec_fn=_limit_virtual_memory,
        )
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", "replace")
        raise TimeoutError(
            f"rx-elf-run 超过 {timeout:.1f}s；最近输出：\n{_last_lines(output, 30)}"
        ) from exc
    output = _strip_ansi(completed.stdout)
    if completed.returncode != 0 and not allow_nonzero:
        raise RuntimeError(
            f"rx-elf-run 退出码 {completed.returncode}；最近输出：\n{_last_lines(output, 40)}"
        )
    return output


def _parse_results(output: str) -> tuple[list[int], dict[str, bytes]]:
    calls: dict[int, int] = {}
    memory: dict[str, bytes] = {}
    for line in output.splitlines():
        match = re.search(r"\bRXCALL\s+([0-9A-Fa-f]{2})\s+([0-9A-Fa-f]{8})\b", line)
        if match:
            calls[int(match.group(1), 16)] = int(match.group(2), 16)
        match = re.search(r"\bRXMEM\s+([A-Za-z0-9_.-]+)\s+([0-9A-Fa-f]*)\b", line)
        if match:
            memory[match.group(1)] = bytes.fromhex(match.group(2))
    return [calls[index] for index in sorted(calls)], memory


def _parse_trace(output: str) -> tuple[dict[int, int], dict[str, int]]:
    pc_hits: collections.Counter[int] = collections.Counter()
    mnemonics: collections.Counter[str] = collections.Counter()
    pc_line = re.compile(
        r"^\s*(?:\S\s+)?\d+\s+([0-9A-Fa-f]{6,8}):\s+([0-9A-Fa-f]+)\s+([a-z][a-z0-9.]*)\b"
    )
    for line in output.splitlines():
        match = pc_line.match(line)
        if match:
            pc_hits[int(match.group(1), 16)] += 1
            mnemonic = match.group(3).lower()
            mnemonics[mnemonic] += 1
            if "." in mnemonic:
                mnemonics[mnemonic.split(".", 1)[0]] += 1
    return dict(pc_hits), dict(mnemonics)


def _strip_ansi(text: str) -> str:
    return re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)


def _last_lines(text: str, count: int) -> str:
    return "\n".join(text.splitlines()[-count:])


def _limit_virtual_memory() -> None:
    limit = 16_000_000 * 1024
    _soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    if hard != resource.RLIM_INFINITY:
        limit = min(limit, hard)
    resource.setrlimit(resource.RLIMIT_AS, (limit, hard))


def sys_path_insert(path: Path) -> None:
    import sys

    resolved = str(path.resolve())
    if resolved not in sys.path:
        sys.path.insert(0, resolved)
