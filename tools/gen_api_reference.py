#!/usr/bin/env python3
"""Generate bilingual per-function FSX v3.1.2 API reference docs from apps/fsx_v3_api.h."""
from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HEADER = ROOT / "apps" / "fsx_v3_api.h"

V301_METHODS = {
    ("fsx_v3_fs_api_t", "mkdir"),
    ("fsx_v3_fs_api_t", "remove"),
    ("fsx_v3_fs_api_t", "rename"),
    ("fsx_v3_fs_api_t", "stat"),
    ("fsx_v3_fs_api_t", "tell"),
    ("fsx_v3_input_api_t", "set_back_mode"),
    ("fsx_v3_input_api_t", "set_key_passthrough"),
    ("fsx_v3_input_api_t", "beep"),
    ("fsx_v3_rtos_api_t", "sem_create"),
    ("fsx_v3_rtos_api_t", "sem_delete"),
    ("fsx_v3_rtos_api_t", "sem_wait"),
    ("fsx_v3_rtos_api_t", "sem_signal"),
    ("fsx_v3_rtos_api_t", "flg_create"),
    ("fsx_v3_rtos_api_t", "flg_delete"),
    ("fsx_v3_rtos_api_t", "flg_set"),
    ("fsx_v3_rtos_api_t", "flg_clear"),
    ("fsx_v3_rtos_api_t", "flg_wait"),
    ("fsx_v3_radio_api_t", "cat_rpc"),
    ("fsx_v3_radio_api_t", "get_live_state"),
}

GROUPS = {
    "fsx_v3_gfx_api_t": ("GFX", "v3.0 base", "`impl/fsx_v3_module.c:fsx_v3_module_entry`"),
    "fsx_v3_fs_api_t": ("FS", "v3.0 base / v3.0.1 additions", "`impl/fsx_v3_module.c:fsx_v3_module_entry`"),
    "fsx_v3_input_api_t": ("INPUT", "v3.0 base / v3.0.1 additions", "`impl/fsx_v3_module.c:fsx_v3_module_entry`"),
    "fsx_v3_time_api_t": ("TIME", "v3.0 base", "`impl/fsx_v3_module.c:fsx_v3_module_entry`"),
    "fsx_v3_mem_api_t": ("MEM", "v3.0 base", "`impl/fsx_v3_module.c:fsx_v3_module_entry`"),
    "fsx_v3_rtos_api_t": ("RTOS_TASKS or RTOS_SYNC (per method)", "v3.0 base / v3.0.1 sync additions", "`impl/fsx_v3_module.c:fsx_v3_module_entry`"),
    "fsx_v3_dsp_api_t": ("DSP (reserved; not implemented)", "v3.0 base", "`apps/fsx_v3_api.h:fsx_v3_dsp_api_t`"),
    "fsx_v3_audio_api_t": ("AUDIO or AUDIO_RING (per method)", "v3.0 base", "`impl/fsx_v3_module.c:fsx_v3_module_entry`"),
    "fsx_v3_radio_api_t": ("RADIO_READ / RADIO_CONTROL / CAT_RPC", "v3.0 base / v3.0.1 additions", "`impl/fsx_v3_module.c:fsx_v3_module_entry`"),
    "fsx_v3_sys_api_t": ("SYS", "v3.0 base", "`impl/fsx_v3_module.c:fsx_v3_module_entry`"),
    "fsx_v3_tx_api_t": ("TX / CW / SWR_SCAN (per method)", "TX API version 4 (ABI 0x0301)", "`impl/fsx_v3_module.c:fsx_v3_module_entry`"),
    "fsx_v3_utc_api_t": ("TIME", "v3.0 base (UTC tz fix in v3.0.1)", "`impl/fsx_v3_module.c:fsx_v3_module_entry`"),
    "fsx_v3_scope_api_t": ("SCOPE", "v3.0.1 (ABI 0x0301, min_platform 0x00030001)", "`impl/fsx_v3_module.c:fsx_v3_module_entry`"),
}

CAP_OVERRIDE = {
    ("fsx_v3_gfx_api_t", "screenshot_request"): "SCREENSHOT",
    ("fsx_v3_input_api_t", "encoder_claim"): "ENCODER_EXCLUSIVE",
    ("fsx_v3_input_api_t", "beep"): "NO_CAP_GATE",
    ("fsx_v3_audio_api_t", "rx_ring_enable"): "AUDIO_RING",
    ("fsx_v3_audio_api_t", "rx_read"): "AUDIO_RING",
    ("fsx_v3_audio_api_t", "set_sample_rate"): "AUDIO_RING",
    ("fsx_v3_audio_api_t", "stream_info"): "AUDIO_RING",
    ("fsx_v3_radio_api_t", "snapshot"): "RADIO_READ",
    ("fsx_v3_radio_api_t", "get_state_ex"): "RADIO_READ",
    ("fsx_v3_radio_api_t", "get_live_state"): "RADIO_READ",
    ("fsx_v3_radio_api_t", "set_freq_hz"): "RADIO_CONTROL",
    ("fsx_v3_radio_api_t", "set_mode"): "RADIO_CONTROL",
    ("fsx_v3_radio_api_t", "set_filter_hz"): "RADIO_CONTROL",
    ("fsx_v3_radio_api_t", "set_tx_power_dw"): "RADIO_CONTROL",
    ("fsx_v3_radio_api_t", "set_split_hz"): "RADIO_CONTROL",
    ("fsx_v3_radio_api_t", "cat_rpc"): "CAT_RPC",
}

METHOD_CAP_OVERRIDE = {
    "fsx_v3_tx_api_t": {
        "available": "TX", "start": "TX", "space": "TX", "write": "TX",
        "end": "TX", "clear_fault": "TX",
        "abort": "NO_CAP_GATE",
        "state": "NO_CAP_GATE",
        "fault_reason": "NO_CAP_GATE",
        "cw_key": "CW", "cw_send_text": "CW", "cw_abort": "CW",
        "swr_open": "SWR_SCAN", "swr_start": "SWR_SCAN", "swr_stop": "SWR_SCAN",
        "swr_close": "SWR_SCAN", "swr_poll": "SWR_SCAN",
    },
    "fsx_v3_rtos_api_t": {
        "task_create": "RTOS_TASKS", "task_wait": "RTOS_TASKS",
        "task_request_stop": "RTOS_TASKS", "task_should_stop": "RTOS_TASKS",
        "sem_create": "RTOS_SYNC", "sem_delete": "RTOS_SYNC",
        "sem_wait": "RTOS_SYNC", "sem_signal": "RTOS_SYNC",
        "flg_create": "RTOS_SYNC", "flg_delete": "RTOS_SYNC",
        "flg_set": "RTOS_SYNC", "flg_clear": "RTOS_SYNC", "flg_wait": "RTOS_SYNC",
    },
}

LOCAL = {
    "zh": {
        "title": "FSX v3.1.2 API 参考（由 `apps/fsx_v3_api.h` 生成）",
        "intro": "本页逐项解析 `apps/fsx_v3_api.h`（ABI `0x0301`，当前平台 `0x00030102`，兼容 `min_platform >= 0x00030001`）中的函数指针。函数签名与参数来自头文件；返回语义、能力和实现提示依据 `impl/fsx_v3_module.c` 归纳。未由源码确定的线程安全或时间上限明确标为未保证/待实测。",
        "group": "接口组", "signature": "C 签名", "params": "参数", "ret": "返回值 / 错误",
        "caller": "调用上下文", "blocking": "阻塞性", "cap": "所需能力", "since": "版本边界", "evidence": "证据",
        "generic_params": "参数名称与类型见 C 签名；单位、范围和结构语义见对应类型定义。",
        "generic_ret": "返回 C 类型如上。对 `int32_t` 状态函数，成功/错误值按 `FSX_V3_OK` 与下方全局错误表解释；对句柄/计数/布尔函数，0 也可能表示空或失败，按函数具体语义处理。",
        "ctx": "由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。",
        "block_sync": "同步返回；源码未规定 WCET/实时延迟上限。",
        "block_fs": "同步文件/介质调用；会获取内部资源锁或等待底层存储，延迟上限未规定。",
        "block_wait": "可能阻塞，最长等待由 `timeout_ms` 参数决定；`FSX_V3_WAIT_FOREVER` 表示无限期等待（退出清理时会主动唤醒阻塞任务）。",
        "block_delay": "主动延时/让出；按 ticks 等待，1 tick = 10 ms。",
        "block_poll": "轮询/读取当前缓存或环形缓冲；不等待新事件，延迟上限未规定。",
        "block_async": "同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。",
        "reserved": "保留项，不可调用；当前表版本为 0。",
        "cap_note": "能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。",
        "cap_unchecked": "当前 wrapper 未显式门控能力位（例如 `beep` 需 MAIN 链路就绪，`tx.abort`/`state`/`fault_reason` 可在无 TX 位时安全调用）。",
        "global_errors": "全局格式错误码（具体函数返回其实现使用的子集）",
        "global_error_evidence": "证据：`impl/fsx_v3_format.h:enum fsx_v3_status`；[A]。",
        "errors": [
            "`0 FSX_V3_OK` 成功。",
            "`-1 INVALID` 参数、空指针、路径格式或长度无效。",
            "`-2 UNSUPPORTED` 能力、版本、链路状态或底层服务不可用。",
            "`-3 FULL` 资源池/队列无空位。",
            "`-4 STALE` 过期或已释放句柄。",
            "`-5 RANGE` 范围/数量无效。",
            "`-6 TIMEOUT` 等待超时。",
            "`-7 IO` 文件或底层 I/O 错误。",
            "`-8 BUSY` 资源忙/冲突。",
            "`-9 TOO_MANY_OPEN` 并发打开文件句柄数达到上限（2 个）。",
        ],
        "group_notes": {
            "fsx_v3_dsp_api_t": "DSP 表仅作 ABI 占位（version = 0），不提供可调用函数。",
            "fsx_v3_fs_api_t": "应用最多同时打开 2 个文件；打开第 2 个时运行时自动让出 `UI/FONT.FXF` 句柄并保留 RAM 索引与字形缓存，应用退出时也会双重挂起并在回桌面时校验恢复。`stat()` 对打开中的文件直接读取原厂 `FILE* + 0x2C` 的 RAM 长度，对已关闭文件或目录经 `opendir`/`readdir` 读取且不消耗文件句柄；`rename()` 同目录调用 `FAT_RENAME`（单级文件名）、跨目录调用 `FAT_MOVE`（`0x60473914`）；`remove()` 拒绝删除打开中的文件并支持删除空目录（通过受 `fsx_allow_rmdir` 门控的 `0x6046BF0C` 钩子）；`mkdir()` 对已存在的目录直接返回 `FSX_V3_OK`。路径仅做 `I:\\...` 归一和格式/长度检查，不做平台系统文件路径写保护。",
            "fsx_v3_input_api_t": "`set_back_mode()` 切换短按 BACK 行为（`0`=退出、`1`=送入按键环）；长按 BACK 和 `KEY_POWER` 始终由平台保留。`set_key_passthrough()` 在退出时自动清零。",
            "fsx_v3_rtos_api_t": "最多 4 个后台任务，栈至少 2,048 B 且 8 字节对齐，可使用 B0 静态栈或应用管理的可写内存；平台不要求栈来自 `mem.lease()`，但调用方须保证其生命周期与任务一致。v3.0.1 提供 4 槽代数句柄信号量与事件标志（`RTOS_SYNC`，需校验 8 个 NORTi ROM 序言）；退出时先唤醒阻塞等待者，再 join 后台任务，最后释放同步对象。",
            "fsx_v3_radio_api_t": "`get_state_ex()` 对无可靠实读来源的字段（`filter_hz`、`cw_pitch_hz`、`af_vol`、`sql_level`、`gps_*`、`my_grid`）保持 0/空串，`get_live_state()` 返回带 `valid_mask` 的实时真值结构。`cat_rpc()` 将 ASCII CAT 命令直接转发至 MAIN C4 网关（无平台级指令拦截，可能修改电台设置与 EEPROM，后果由应用自负）。",
            "fsx_v3_audio_api_t": "`set_sample_rate`、`rx_ring_enable`、`rx_read` 与 `stream_info` 属 RX ring 组（`AUDIO_RING`）；legacy `arm_rx`/`disarm_rx`/`rx_status` 属 `AUDIO`。",
            "fsx_v3_tx_api_t": "单次 TX 租约 `max_lease_ms` 在 API 层与 `fsx_tx` 底层均强制钳位至 30,000 ms（传 0 默认 30,000 ms）。BACK 键只停止受控发射/CW/SWR，不关闭 RX 音频环。",
            "fsx_v3_scope_api_t": "v3.0.1 新增 RSPI2 800-bin 频谱采集环（4 槽，位于 AD 保留区），应用退出或急停时自动关闭。",
        },
    },
    "en": {
        "title": "FSX v3.1.2 API Reference (generated from `apps/fsx_v3_api.h`)",
        "intro": "This page documents each function pointer in `apps/fsx_v3_api.h` (ABI `0x0301`, platform `0x00030102`, compatible with `min_platform >= 0x00030001`). Signatures and parameter names come from the header; return semantics, capability gates, and implementation notes are derived from `impl/fsx_v3_module.c`. Thread safety and timing bounds not established by source are marked unspecified/unmeasured.",
        "group": "API group", "signature": "C signature", "params": "Parameters", "ret": "Return / errors",
        "caller": "Caller context", "blocking": "Blocking", "cap": "Required capability", "since": "Version boundary", "evidence": "Evidence",
        "generic_params": "Names and types are shown in the C signature; units, ranges, and struct semantics are defined by the referenced types.",
        "generic_ret": "The C return type is shown above. For `int32_t` status functions, success/error values use `FSX_V3_OK` and the global error table below. For handles/counts/booleans, zero may mean empty or failure per method semantics.",
        "ctx": "Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.",
        "block_sync": "Synchronous return; source gives no WCET/real-time latency bound.",
        "block_fs": "Synchronous file/media operation; acquires internal resource lock or waits on storage. No latency bound is specified.",
        "block_wait": "May block up to `timeout_ms`; `FSX_V3_WAIT_FOREVER` waits until signaled (exit teardown unblocks waiting threads before task join).",
        "block_delay": "Explicit delay/yield; waits by ticks (1 tick = 10 ms).",
        "block_poll": "Polls/reads current cache or ring buffer; does not wait for a new event. No latency bound is specified.",
        "block_async": "Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.",
        "reserved": "Reserved; do not call. Table version is 0.",
        "cap_note": "Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).",
        "cap_unchecked": "No explicit capability-bit gate in the wrapper (`beep` still requires an active MAIN link; `tx.abort`/`state`/`fault_reason` are safe to query even without TX capability).",
        "global_errors": "Global format error codes (individual functions return a subset)",
        "global_error_evidence": "Evidence: `impl/fsx_v3_format.h:enum fsx_v3_status`; [A].",
        "errors": [
            "`0 FSX_V3_OK` success.",
            "`-1 INVALID` invalid argument, null pointer, path format, or path-length failure.",
            "`-2 UNSUPPORTED` unavailable capability, version, link state, or ROM signature mismatch.",
            "`-3 FULL` no free slot in a resource pool/queue.",
            "`-4 STALE` expired or released handle.",
            "`-5 RANGE` invalid range/count.",
            "`-6 TIMEOUT` wait timed out.",
            "`-7 IO` file or lower-level I/O error.",
            "`-8 BUSY` resource busy/conflict.",
            "`-9 TOO_MANY_OPEN` concurrent open file limit reached (2 handles).",
        ],
        "group_notes": {
            "fsx_v3_dsp_api_t": "The DSP table is an ABI placeholder (`version = 0`) with no callable functions.",
            "fsx_v3_fs_api_t": "Apps may hold up to 2 concurrent open files; opening a 2nd file lazily suspends `UI/FONT.FXF` while retaining its RAM index and glyph LRU cache, and app exit suspends it and verifies/recovers the font service on desktop return. `stat()` reads the RAM size (`FILE* + 0x2C`) for currently open files and uses `opendir`/`readdir` without consuming a file handle for closed files or directories; `rename()` uses `FAT_RENAME` (leaf filename) within a directory and `FAT_MOVE` (`0x60473914`) across directories; `remove()` rejects open files (`FSX_V3_E_BUSY`) and removes empty directories (via the `fsx_allow_rmdir`-gated hook at `0x6046BF0C`); `mkdir()` returns `FSX_V3_OK` when the target already exists as a directory. Paths are normalized and checked for format/length, without protected-system-path write checks.",
            "fsx_v3_input_api_t": "`set_back_mode()` switches short-press BACK between exit (`0`) and key-ring delivery (`1`); long-press BACK and `KEY_POWER` always remain platform-owned. `set_key_passthrough()` resets on app exit.",
            "fsx_v3_rtos_api_t": "Up to 4 background tasks may use caller-managed writable stacks that are at least 2,048 B and 8-byte aligned; B0 static stacks are supported and the platform does not require `mem.lease()`. The caller must keep each stack alive until its task exits. v3.0.1 adds 4-slot generational semaphores and event flags (`RTOS_SYNC`, gated by 8 verified NORTi ROM prologues). Exit teardown wakes blocked waiters before the task join barrier and releases all app sync objects.",
            "fsx_v3_radio_api_t": "`get_state_ex()` keeps unverified fields (`filter_hz`, `cw_pitch_hz`, `af_vol`, `sql_level`, `gps_*`, `my_grid`) at 0/empty; `get_live_state()` exposes `valid_mask` and `last_update_ms`. `cat_rpc()` forwards ASCII CAT commands to the MAIN C4 gateway (`0x0C`/`0x43`) without platform filtering (may alter settings/EEPROM; caller is responsible).",
            "fsx_v3_audio_api_t": "`set_sample_rate`, `rx_ring_enable`, `rx_read`, and `stream_info` belong to the RX-ring group (`AUDIO_RING`); legacy `arm_rx`/`disarm_rx`/`rx_status` use `AUDIO`.",
            "fsx_v3_tx_api_t": "Single TX lease `max_lease_ms` is clamped to 30,000 ms at both the API layer and `fsx_tx` (0 defaults to 30,000 ms). BACK stops controlled TX/CW/SWR without disabling the RX audio ring.",
            "fsx_v3_scope_api_t": "v3.0.1 adds a 4-slot 800-bin RSPI2 spectrum capture ring (`FSX_V3_CAP_SCOPE`) in the reserved AD arena; automatically disabled on app exit or emergency stop.",
        },
    },
}


def parse_functions(header: str) -> list[dict[str, str]]:
    clean = re.sub(r"/\*.*?\*/|//[^\n]*", "", header, flags=re.S)
    found: list[dict[str, str]] = []
    for match in re.finditer(r"typedef\s+struct\s*\{([^{}]*)\}\s*(\w+_api_t)\s*;", clean, re.S):
        body, group = match.group(1), match.group(2)
        if group not in GROUPS:
            continue
        for statement in body.split(";"):
            if "(*" not in statement:
                continue
            fn = re.search(r"\(\s*\*\s*(\w+)\s*\)\s*\((.*)\)\s*$", statement, re.S)
            if not fn:
                continue
            ret = " ".join(statement[:fn.start()].split())
            params = " ".join(fn.group(2).split()) or "void"
            found.append({"group": group, "name": fn.group(1), "ret": ret, "params": params})
    return found


def capability(group: str, name: str, default: str) -> str:
    return METHOD_CAP_OVERRIDE.get(group, {}).get(name, CAP_OVERRIDE.get((group, name), default))


def blocking_for(group: str, name: str, local: dict[str, object]) -> str:
    if group == "fsx_v3_dsp_api_t":
        return str(local["reserved"])
    if name in {"delay_ticks", "task_wait", "flg_wait", "sem_wait"}:
        return str(local["block_wait"] if name != "delay_ticks" else local["block_delay"])
    if group == "fsx_v3_fs_api_t":
        return str(local["block_fs"])
    if group == "fsx_v3_input_api_t":
        return str(local["block_poll"] if name.startswith("poll_") or name in {"pop_key_event", "back_pending", "get_touch_diag"} else local["block_sync"])
    if group == "fsx_v3_audio_api_t":
        return str(local["block_poll"] if name in {"rx_read", "rx_status", "stream_info"} else local["block_async"])
    if group == "fsx_v3_scope_api_t":
        return str(local["block_poll"] if name in {"rx_read", "stream_info"} else local["block_async"])
    if group in {"fsx_v3_radio_api_t", "fsx_v3_tx_api_t", "fsx_v3_utc_api_t"}:
        return str(local["block_async"])
    return str(local["block_sync"])


def params_for(params: str, lang: str) -> str:
    if params == "void":
        return "无。" if lang == "zh" else "None."
    values = []
    for raw in params.split(","):
        decl = raw.strip()
        match = re.search(r"([A-Za-z_]\w*)(\s*\[[^]]*\])?$", decl)
        if match:
            name = (match.group(1) + (match.group(2) or "")).strip()
            typ = decl[:match.start()].strip()
        else:
            name, typ = decl, ""
        values.append(f"`{name}` (`{typ}`)")
    joined = "、".join(values) if lang == "zh" else ", ".join(values)
    prefix = "参数名与 C 类型：" if lang == "zh" else "Parameter names and C types: "
    has_pointer = any("*" in item for item in params.split(","))
    suffix = ("。指针指向的内存由调用方提供，须保证访问方向与长度有效。" if lang == "zh" else
              ". Caller-supplied pointers must be valid for the requested access and length.") if has_pointer else "。" if lang == "zh" else "."
    return prefix + joined + suffix


def return_for(ret: str, lang: str) -> str:
    if ret == "void":
        return "无返回值；结果通过输出参数或后续状态查询取得。" if lang == "zh" else "No return value; results are provided through output parameters or later status queries."
    if ret == "int32_t":
        return ("返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。" if lang == "zh" else
                "Returns `FSX_V3_OK` or a negative error code used by this method.")
    if ret == "uint32_t":
        return ("返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。" if lang == "zh" else
                "Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.")
    return f"返回 `{ret}`；按函数声明语义解释。" if lang == "zh" else f"Returns `{ret}`; interpret according to the function declaration."


def version_for(group: str, name: str, since: str, lang: str) -> str:
    if group == "fsx_v3_scope_api_t" or (group, name) in V301_METHODS:
        return "v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）" if lang == "zh" else "Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`)"
    if name == "po_meter_raw" or group == "fsx_v3_tx_api_t":
        return "v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）" if lang == "zh" else "v3.0 base group; ABI `0x0301` in-place layout (TX API v4)"
    return "v3.0 基线接口（ABI `0x0301` 重编译兼容）" if lang == "zh" else "v3.0 base interface (recompiled for ABI `0x0301`)"


def render(header_path: Path, lang: str) -> str:
    local = LOCAL[lang]
    header = header_path.read_text(encoding="utf-8")
    funcs = parse_functions(header)
    if not funcs:
        raise SystemExit(f"No API functions parsed from {header_path}")
    out = [
        f"# {local['title']}", "",
        str(local["intro"]), "",
        "## 全局错误码" if lang == "zh" else "## Global error codes", "",
        str(local["global_errors"]), "", str(local["global_error_evidence"]), "",
    ]
    out.extend(f"- {item}" for item in local["errors"])
    out += ["", "## 函数表" if lang == "zh" else "## Function entries", ""]

    prev_group = None
    for item in funcs:
        group, name = item["group"], item["name"]
        default_cap, since, impl = GROUPS[group]
        cap = capability(group, name, default_cap)
        cap_note = str(local["cap_unchecked"]) if cap == "NO_CAP_GATE" else str(local["cap_note"])
        cap_label = ("无显式能力位门控" if lang == "zh" else "No explicit capability-bit gate") if cap == "NO_CAP_GATE" else cap
        if prev_group != group:
            out += [f"### `{group}`", ""]
            note = local["group_notes"].get(group)
            if note:
                evidence_label = "证据" if lang == "zh" else "Evidence"
                out += [f"{note} [{evidence_label}: `apps/fsx_v3_api.h:{group}`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]", ""]
            prev_group = group
        signature = f"{item['ret']} (*{name})({item['params']})"
        out += [
            f"#### `{name}`", "",
            f"- **{local['signature']}:** `{signature}`",
            f"- **{local['params']}:** {params_for(item['params'], lang)}",
            f"- **{local['ret']}:** {return_for(item['ret'], lang)}",
            f"- **{local['caller']}:** {local['ctx']}",
            f"- **{local['blocking']}:** {blocking_for(group, name, local)}",
            f"- **{local['cap']}:** `{cap_label}`. {cap_note}",
            f"- **{local['since']}:** {version_for(group, name, since, lang)}.",
            f"- **{local['evidence']}:** `apps/fsx_v3_api.h:{group}.{name}`; {impl}; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]",
            "",
        ]
    out += [
        "## ABI 说明" if lang == "zh" else "## ABI notes", "",
        ("头文件声明 ABI `0x0301`、平台版本 `0x00030102`（v3.1.2，兼容 `min_platform` 不高于 `0x00030102` 且 ABI 为 `0x0301` 的包），采用原地修订的子表布局并全部末尾保留 `reserved[]` 槽位（`offsetof(fsx_v3_ctx, sys) == 556`、`offsetof(fsx_v3_ctx, scope) == 784`）。旧 `0x0300` 应用须使用 `0x0301` 头文件重新编译。应用入口应核验 `abi_version`、`struct_size`、`platform_version` 与所需能力后再调用。"
         if lang == "zh" else
         "The header declares ABI `0x0301` and platform version `0x00030102` (v3.1.2, compatible with ABI `0x0301` packages whose `min_platform` is at most `0x00030102`), using in-place table slots with trailing `reserved[]` arrays (`offsetof(fsx_v3_ctx, sys) == 556`, `offsetof(fsx_v3_ctx, scope) == 784`). Legacy `0x0300` apps must be recompiled against the `0x0301` header. Check `abi_version`, `struct_size`, `platform_version`, and `capabilities` before calling."),
        "",
        "**Evidence:** `apps/fsx_v3_api.h:FSX_V3_ABI_VERSION/FSX_V3_API_VERSION/FSX_V3_TX_API_VERSION/FSX_V3_PLATFORM_VERSION`, `fsx_v3_ctx`, static ABI assertions; [A].",
        "",
    ]
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--header", type=Path, default=DEFAULT_HEADER)
    parser.add_argument("--lang", choices=("zh", "en"), default="zh")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    default_output = ROOT / "docs" / ("API-REFERENCE.md" if args.lang == "zh" else "API-REFERENCE_en.md")
    output = args.output or default_output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render(args.header, args.lang), encoding="utf-8")
    print(f"generated={output} functions={len(parse_functions(args.header.read_text(encoding='utf-8')))}")


if __name__ == "__main__":
    main()
