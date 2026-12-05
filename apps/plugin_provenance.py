from __future__ import annotations

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, CS_OP_IMM, CS_OP_MEM, CS_OP_REG
from capstone.arm_const import ARM_REG_PC


def analyze_plugin_provenance(payload, base, elf, code_ranges, functions, api_parameter_positions,
                              data_parameter_positions,
                              entry_names=("fxa_entry", "fxs_entry")):
    """Trace plugin API pointers and literal-pool function targets conservatively."""
    text_start, text_bytes = elf.section(".text")
    text_end = text_start + len(text_bytes)
    entries = {start: (end, mode, name) for start, end, mode, name in functions}
    entries_by_name = {name: start for start, _end, _mode, name in functions if name != "<anonymous>"}
    entry_seeds = {}
    for name in entry_names:
        start = entries_by_name.get(name)
        if start is not None and 0 in api_parameter_positions.get(name, set()):
            entry_seeds[start] = {"r0": ("api_ptr", 0)}

    def pc_value(address, mode):
        return address + 8 if mode == "ARM" else ((address + 4) & ~3)

    def reg_name(insn, operand):
        return insn.reg_name(operand.reg).lower()

    def read_word(address):
        offset = address - base
        if 0 <= offset <= len(payload) - 4:
            return int.from_bytes(payload[offset:offset + 4], "little")
        return None

    def join(left, right):
        regs = {key: value for key, value in left[0].items() if right[0].get(key) == value}
        memory = {key: value for key, value in left[1].items() if right[1].get(key) == value}
        sp = left[2] if left[2] == right[2] else None
        return regs, memory, sp

    def run(seeds):
        api_calls, unresolved, const_targets = [], [], []
        observations = {}
        for start, end, mode, label in code_ranges:
            decoder = Cs(CS_ARCH_ARM, CS_MODE_ARM if mode == "ARM" else CS_MODE_THUMB)
            decoder.detail = True
            instructions = list(decoder.disasm(payload[start - base:end - base], start))
            if not instructions:
                continue
            by_address = {insn.address: insn for insn in instructions}
            reachable = _reachable(instructions)
            initial_regs = dict(seeds.get(start, {}))
            for position in data_parameter_positions.get(label, set()):
                if position < 4:
                    initial_regs.setdefault(f"r{position}", ("data_ptr", position))
            initial = (initial_regs, {}, 0)
            incoming = {instructions[0].address: initial}
            pending = [instructions[0].address]

            local_observed_args = {}

            def record_args(callee, regs, callsite):
                if callee not in entries:
                    return
                local_observed_args[(callsite, callee)] = [regs.get(f"r{i}") for i in range(4)]

            while pending:
                address = pending.pop()
                if address not in reachable:
                    continue
                insn = by_address.get(address)
                if insn is None:
                    continue
                regs, memory, sp = incoming[address]
                regs, memory = dict(regs), dict(memory)
                mnemonic = insn.mnemonic.lower().split(".")[0]
                operands = insn.operands
                next_address = insn.address + insn.size
                destination = reg_name(insn, operands[0]) if operands and operands[0].type == CS_OP_REG else None

                def set_reg(name, value):
                    if value is None:
                        regs.pop(name, None)
                    else:
                        regs[name] = value

                def slot(base_reg, displacement):
                    if base_reg in ("sp", "r13") and sp is not None:
                        return ("stack", sp + displacement)
                    value = regs.get(base_reg)
                    if value and value[0] == "stack_ptr":
                        return ("stack", value[1] + displacement)
                    if value and value[0] == "const":
                        return ("global", (value[1] + displacement) & 0xFFFFFFFF)
                    return None

                if mnemonic == "push":
                    pushed = [reg_name(insn, op) for op in operands if op.type == CS_OP_REG]
                    if sp is not None:
                        sp -= 4 * len(pushed)
                        for i, name in enumerate(pushed):
                            key = ("stack", sp + 4 * i)
                            if name in regs:
                                memory[key] = regs[name]
                            else:
                                memory.pop(key, None)
                    else:
                        memory = {key: value for key, value in memory.items() if key[0] != "stack"}
                elif mnemonic == "pop":
                    popped = [reg_name(insn, op) for op in operands if op.type == CS_OP_REG]
                    for i, name in enumerate(popped):
                        value = memory.get(("stack", sp + 4 * i)) if sp is not None else None
                        set_reg(name, value)
                    if sp is not None:
                        sp += 4 * len(popped)
                    else:
                        memory = {key: value for key, value in memory.items() if key[0] != "stack"}
                elif mnemonic in ("mla", "mls") and destination and len(operands) >= 4:
                    source_regs = [reg_name(insn, op) for op in operands[1:]
                                   if op.type == CS_OP_REG]
                    source_values = [regs.get(name) for name in source_regs]
                    if any(value and value[0] == "data_ptr" for value in source_values):
                        set_reg(destination, next(value for value in source_values
                                                   if value and value[0] == "data_ptr"))
                    elif any(value and value[0] == "const" for value in source_values):
                        set_reg(destination, ("data_ptr", 0))
                    else:
                        set_reg(destination, None)
                elif mnemonic.startswith(("stm", "ldm")) and operands and operands[0].type == CS_OP_REG:
                    base_reg = reg_name(insn, operands[0])
                    transfer_regs = [reg_name(insn, op) for op in operands[1:] if op.type == CS_OP_REG]
                    transfer_mode = mnemonic[3:]
                    count = len(transfer_regs)
                    if transfer_mode.endswith("db"):
                        first_offset = -4 * count
                    elif transfer_mode.endswith("da"):
                        first_offset = 4 - 4 * count
                    elif transfer_mode.endswith("ib"):
                        first_offset = 4
                    else:
                        first_offset = 0
                    first_slot = slot(base_reg, first_offset)
                    for index, name in enumerate(transfer_regs):
                        key = ((first_slot[0], first_slot[1] + 4 * index)
                               if first_slot is not None else None)
                        if mnemonic.startswith("stm"):
                            if key is None:
                                base_value = regs.get(base_reg)
                                if not (base_value and base_value[0] == "data_ptr"):
                                    memory.clear()
                                else:
                                    memory = {slot_key: value for slot_key, value in memory.items()
                                              if slot_key[0] == "stack"}
                            elif name in regs:
                                memory[key] = regs[name]
                            else:
                                memory.pop(key, None)
                        else:
                            value = memory.get(key) if key is not None else None
                            if value is None and key is not None and key[0] == "global" and \
                                    text_start <= key[1] and key[1] + 4 <= text_end:
                                literal = read_word(key[1])
                                if literal is not None and (literal & ~1) in entries:
                                    value = ("const_fn", literal & 0xFFFFFFFF, key[1])
                            set_reg(name, value)
                    if insn.writeback:
                        base_value = regs.get(base_reg)
                        delta = (4 * count if transfer_mode.endswith(("ia", "ib")) or transfer_mode == "" else -4 * count)
                        if base_reg in ("sp", "r13") and sp is not None:
                            sp += delta
                        elif base_value and base_value[0] == "stack_ptr":
                            set_reg(base_reg, ("stack_ptr", base_value[1] + delta))
                        elif base_value and base_value[0] == "const":
                            set_reg(base_reg, ("const", (base_value[1] + delta) & 0xFFFFFFFF))
                        else:
                            set_reg(base_reg, None)
                elif mnemonic in ("vpush", "vpop"):
                    size = 8 * sum(op.type == CS_OP_REG for op in operands)
                    if sp is not None:
                        if mnemonic == "vpush":
                            old_sp = sp
                            sp -= size
                            memory = {key: value for key, value in memory.items()
                                      if key[0] != "stack" or not sp <= key[1] < old_sp}
                        else:
                            sp += size
                    else:
                        memory = {key: value for key, value in memory.items() if key[0] != "stack"}
                elif mnemonic in ("add", "adds", "addw", "sub", "subs", "subw") and destination in ("sp", "r13") and len(operands) == 2 and operands[1].type == CS_OP_IMM:
                    amount = int(operands[1].imm)
                    if sp is not None:
                        sp += amount if mnemonic.startswith("add") else -amount
                elif mnemonic in ("add", "adds", "addw", "sub", "subs", "subw") and destination and len(operands) == 2:
                    value = regs.get(destination)
                    if operands[1].type == CS_OP_IMM:
                        amount = int(operands[1].imm)
                        if value and value[0] == "data_ptr":
                            set_reg(destination, value)
                        elif value and value[0] == "const":
                            delta = amount if mnemonic.startswith("add") else -amount
                            set_reg(destination, ("const", (value[1] + delta) & 0xFFFFFFFF))
                        elif value and value[0] == "stack_ptr":
                            delta = amount if mnemonic.startswith("add") else -amount
                            set_reg(destination, ("stack_ptr", value[1] + delta))
                        elif value and value[0] == "api_ptr":
                            delta = amount if mnemonic.startswith("add") else -amount
                            set_reg(destination, ("api_ptr", value[1] + delta))
                        else:
                            set_reg(destination, None)
                    elif operands[1].type == CS_OP_REG:
                        right = regs.get(reg_name(insn, operands[1]))
                        if mnemonic.startswith("add") and any(
                                item and item[0] == "data_ptr" for item in (value, right)):
                            set_reg(destination, next(item for item in (value, right)
                                                      if item and item[0] == "data_ptr"))
                        elif value and value[0] == "data_ptr":
                            set_reg(destination, value if mnemonic.startswith("sub") else None)
                        elif value and right and value[0] == right[0] == "const":
                            result = value[1] + right[1] if mnemonic.startswith("add") else value[1] - right[1]
                            set_reg(destination, ("const", result & 0xFFFFFFFF))
                        elif value and value[0] == "const" and right and right[0] == "data_ptr" and mnemonic.startswith("add"):
                            set_reg(destination, right)
                        elif value and value[0] == "api_ptr" and right and right[0] == "const" and right[1] <= 196:
                            delta = right[1] if mnemonic.startswith("add") else -right[1]
                            set_reg(destination, ("api_ptr", value[1] + delta))
                        elif value and value[0] == "stack_ptr" and right and right[0] == "const":
                            delta = right[1] if mnemonic.startswith("add") else -right[1]
                            set_reg(destination, ("stack_ptr", value[1] + delta))
                        elif mnemonic.startswith("add") and any(
                                item and item[0] == "const" for item in (value, right)):
                            set_reg(destination, ("data_ptr", 0))
                        else:
                            set_reg(destination, None)
                    else:
                        set_reg(destination, None)
                elif mnemonic in ("add", "adds", "addw", "sub", "subs", "subw") and destination and len(operands) >= 3:
                    source = reg_name(insn, operands[1]) if operands[1].type == CS_OP_REG else None
                    amount = int(operands[2].imm) if operands[2].type == CS_OP_IMM else None
                    if destination in ("sp", "r13") and source in ("sp", "r13") and amount is not None and sp is not None:
                        sp += amount if mnemonic.startswith("add") else -amount
                    elif destination in ("sp", "r13") and source and amount is not None:
                        value = regs.get(source)
                        if value and value[0] == "stack_ptr":
                            sp = value[1] + (amount if mnemonic.startswith("add") else -amount)
                        else:
                            sp = None
                    elif source in ("sp", "r13") and amount is not None and sp is not None:
                        delta = amount if mnemonic.startswith("add") else -amount
                        set_reg(destination, ("stack_ptr", sp + delta))
                    elif source and regs.get(source) and regs[source][0] == "data_ptr":
                        set_reg(destination, regs[source])
                    elif source and regs.get(source) and regs[source][0] == "const" and amount is None:
                        set_reg(destination, ("data_ptr", 0))
                    elif source and amount is not None:
                        value = regs.get(source)
                        if value and value[0] == "api_ptr":
                            delta = amount if mnemonic.startswith("add") else -amount
                            set_reg(destination, ("api_ptr", value[1] + delta))
                        elif value and value[0] == "const":
                            delta = amount if mnemonic.startswith("add") else -amount
                            set_reg(destination, ("const", (value[1] + delta) & 0xFFFFFFFF))
                        elif value and value[0] == "stack_ptr":
                            delta = amount if mnemonic.startswith("add") else -amount
                            set_reg(destination, ("stack_ptr", value[1] + delta))
                        elif value and value[0] == "data_ptr":
                            set_reg(destination, value)
                        else:
                            set_reg(destination, None)
                    else:
                        set_reg(destination, None)
                elif mnemonic.startswith("ldrd") and len(operands) >= 3:
                    memop = next((op.mem for op in operands if op.type == CS_OP_MEM), None)
                    if memop is not None:
                        base_reg = insn.reg_name(memop.base).lower() if memop.base else None
                        base_value = regs.get(base_reg) if base_reg else None
                        key = slot(base_reg, int(memop.disp)) if base_reg else None
                        for index, operand in enumerate(operands[:2]):
                            if operand.type != CS_OP_REG:
                                continue
                            name = reg_name(insn, operand)
                            value = None
                            if base_value and base_value[0] == "api_ptr" and memop.index == 0:
                                member = base_value[1] + int(memop.disp) + 4 * index
                                if member in _API_MEMBERS:
                                    value = ("api_fn", member)
                            elif key is not None:
                                value = memory.get((key[0], key[1] + 4 * index))
                            set_reg(name, value)
                elif mnemonic.startswith("ldr") and destination:
                    memop = next((op.mem for op in operands if op.type == CS_OP_MEM), None)
                    value = None
                    if memop is not None and memop.base == ARM_REG_PC:
                        cell = pc_value(insn.address, mode) + int(memop.disp)
                        literal = read_word(cell)
                        if literal is not None:
                            if text_start <= cell and cell + 4 <= text_end and (literal & ~1) in entries:
                                value = ("const_fn", literal & 0xFFFFFFFF, cell)
                            else:
                                value = ("const", literal & 0xFFFFFFFF)
                    elif memop is not None:
                        base_reg = insn.reg_name(memop.base).lower() if memop.base else None
                        base_value = regs.get(base_reg) if base_reg else None
                        if base_value and base_value[0] == "api_ptr" and memop.index == 0:
                            member = base_value[1] + int(memop.disp)
                            if member in _API_MEMBERS:
                                value = ("api_fn", member)
                        else:
                            key = slot(base_reg, int(memop.disp)) if base_reg else None
                            if key is not None:
                                value = memory.get(key)
                                if value is None and key[0] == "global" and text_start <= key[1] and key[1] + 4 <= text_end:
                                    literal = read_word(key[1])
                                    if literal is not None and (literal & ~1) in entries:
                                        value = ("const_fn", literal & 0xFFFFFFFF, key[1])
                            if value is None and base_value and base_value[0] == "data_ptr" and \
                                    memop.index == 0:
                                # A pointer loaded from plugin-owned state remains data-only. This
                                # preserves stack provenance across writes through heap buffers
                                # without treating the loaded word as a callable target.
                                value = ("data_ptr", base_value[1])
                    set_reg(destination, value)
                elif mnemonic.startswith("str"):
                    memop = next((op.mem for op in operands if op.type == CS_OP_MEM), None)
                    base_reg = insn.reg_name(memop.base).lower() if memop is not None and memop.base else None
                    base_value = regs.get(base_reg) if base_reg else None
                    key = slot(base_reg, int(memop.disp)) if base_reg else None
                    sources = operands[:2] if mnemonic.startswith("strd") else operands[:1]
                    if key is None:
                        if base_value and base_value[0] == "data_ptr":
                            memory = {slot_key: value for slot_key, value in memory.items()
                                      if slot_key[0] == "stack"}
                        else:
                            memory.clear()
                    else:
                        for index, operand in enumerate(sources):
                            if operand.type != CS_OP_REG:
                                continue
                            source = reg_name(insn, operand)
                            slot_key = (key[0], key[1] + 4 * index)
                            if source in regs:
                                memory[slot_key] = regs[source]
                            else:
                                memory.pop(slot_key, None)
                elif mnemonic in ("mov", "movs") and destination and len(operands) >= 2:
                    source = operands[1]
                    if source.type == CS_OP_REG:
                        source_reg = reg_name(insn, source)
                        if destination in ("sp", "r13"):
                            value = regs.get(source_reg)
                            sp = value[1] if value and value[0] == "stack_ptr" else None
                        elif source_reg in ("sp", "r13") and sp is not None:
                            set_reg(destination, ("stack_ptr", sp))
                        else:
                            set_reg(destination, regs.get(source_reg))
                    elif source.type == CS_OP_IMM:
                        set_reg(destination, ("const", int(source.imm) & 0xFFFFFFFF))
                    else:
                        set_reg(destination, None)
                elif mnemonic == "adr" and destination and len(operands) >= 2 and operands[1].type == CS_OP_IMM:
                    set_reg(destination, ("const", int(operands[1].imm) & 0xFFFFFFFF))
                elif mnemonic == "movw" and destination and len(operands) >= 2 and operands[1].type == CS_OP_IMM:
                    # MOVW establishes a low-half constant, which is sufficient
                    # to track addresses completed by a following MOVT.
                    set_reg(destination, ("const", int(operands[1].imm) & 0xFFFF))
                elif mnemonic == "movt" and destination and len(operands) >= 2 and operands[1].type == CS_OP_IMM:
                    previous = regs.get(destination)
                    if previous and previous[0] == "const":
                        value = (previous[1] & 0xFFFF) | ((int(operands[1].imm) & 0xFFFF) << 16)
                        set_reg(destination, ("const", value & 0xFFFFFFFF))
                    else:
                        set_reg(destination, None)
                elif mnemonic in ("bx", "blx") and operands and operands[0].type == CS_OP_REG:
                    if mnemonic == "blx":
                        target = regs.get(reg_name(insn, operands[0]))
                        returns_data = bool(target and target[0] == "api_fn" and
                                            target[1] in API_POINTER_RETURN_OFFSETS)
                        for reg in ("r0", "r1", "r2", "r3", "r12"):
                            regs.pop(reg, None)
                        if returns_data:
                            regs["r0"] = ("data_ptr", 0)
                        memory = {key: value for key, value in memory.items() if key[0] == "stack"}
                elif mnemonic in ("bl", "b") and operands and operands[0].type == CS_OP_IMM:
                    if mnemonic == "bl":
                        for reg in ("r0", "r1", "r2", "r3", "r12"):
                            regs.pop(reg, None)
                        memory = {key: value for key, value in memory.items() if key[0] == "stack"}
                else:
                    try:
                        _, written = insn.regs_access()
                    except Exception:
                        written = []
                    for reg_id in written:
                        set_reg(insn.reg_name(reg_id).lower(), None)

                successors = []
                conditional = {"beq", "bne", "bcs", "bhs", "bcc", "blo", "bmi", "bpl", "bvs", "bvc",
                               "bhi", "bls", "bge", "blt", "bgt", "ble", "bal", "cbz", "cbnz"}
                if mnemonic in ({"b"} | conditional) and operands and operands[0].type == CS_OP_IMM:
                    target = int(operands[0].imm) & ~1
                    if target in by_address:
                        successors.append(target)
                    if mnemonic != "b" and next_address in by_address:
                        successors.append(next_address)
                elif mnemonic not in ("bx",) and not (mnemonic == "pop" and any(
                        op.type == CS_OP_REG and reg_name(insn, op) in ("pc", "r15") for op in operands)):
                    if next_address in by_address:
                        successors.append(next_address)

                state = (regs, memory, sp)
                for successor in successors:
                    if successor not in reachable:
                        continue
                    old = incoming.get(successor)
                    merged = state if old is None else join(old, state)
                    if old != merged:
                        incoming[successor] = merged
                        pending.append(successor)

            # Classify transfers and arguments from the converged state once per
            # instruction so transient worklist states cannot duplicate results.
            for callsite in sorted(reachable):
                insn = by_address.get(callsite)
                if insn is None or callsite not in incoming:
                    continue
                regs = incoming[callsite][0]
                call_mnemonic = insn.mnemonic.lower().split(".")[0]
                call_operands = insn.operands
                if call_mnemonic in ("bx", "blx") and call_operands and call_operands[0].type == CS_OP_REG:
                    branch_reg = reg_name(insn, call_operands[0])
                    target = regs.get(branch_reg)
                    if target and target[0] == "api_fn":
                        api_calls.append({"source": f"0x{callsite:08X}", "state": mode,
                                          "mnemonic": insn.mnemonic, "register": branch_reg,
                                          "api_member": _API_MEMBERS[target[1]],
                                          "api_offset": f"0x{target[1]:02X}", "range": label})
                    elif target and target[0] == "const_fn":
                        callee = target[1] & ~1
                        if callee in entries and text_start <= target[2] and target[2] + 4 <= text_end:
                            const_targets.append({"source": f"0x{callsite:08X}", "state": mode,
                                                  "mnemonic": insn.mnemonic, "register": branch_reg,
                                                  "literal_cell": f"0x{target[2]:08X}",
                                                  "target": f"0x{target[1]:08X}",
                                                  "target_function": entries[callee][2], "range": label})
                            record_args(callee, regs, callsite)
                        else:
                            target = None
                    if not target or target[0] not in ("api_fn", "const_fn"):
                        if not (call_mnemonic == "bx" and branch_reg in ("lr", "r14")):
                            unresolved.append({"source": f"0x{callsite:08X}", "state": mode,
                                               "mnemonic": insn.mnemonic, "register": branch_reg,
                                               "target_provenance": target,
                                               "range": label, "reason": "unknown indirect target"})
                elif call_mnemonic in ("bl", "b") and call_operands and call_operands[0].type == CS_OP_IMM:
                    callee = int(call_operands[0].imm) & ~1
                    record_args(callee, regs, callsite)

            for (_callsite, callee), values in local_observed_args.items():
                merged = observations.setdefault(callee, [[] for _ in range(4)])
                for index, value in enumerate(values):
                    merged[index].append(value)
        return api_calls, unresolved, const_targets, observations

    seeds = {start: dict(state) for start, state in entry_seeds.items()}
    # Trust the source-level fsx_api_t pointer contract only when no known
    # non-API argument contradicts it, and record every callsite-path fallback.
    signature_seeds = []
    for _ in range(max(2, len(entries) + 1)):
        api_calls, unresolved, const_targets, observations = run(seeds)
        changed = False
        iteration_signature_seeds = []
        for callee, positions in api_parameter_positions.items():
            start = entries_by_name.get(callee)
            if start is None or start in entry_seeds:
                continue
            args = observations.get(start, [])
            new_state = {}
            for pos in positions:
                values = args[pos] if pos < len(args) else []
                known_values = [value for value in values if value is not None]
                if not known_values:
                    new_state[f"r{pos}"] = ("api_ptr", 0)
                    iteration_signature_seeds.append({
                        "function": callee, "argument_index": pos,
                        "reason": "typed_api_parameter_without_resolved_callsite",
                    })
                elif all(value[0] == "api_ptr" for value in known_values):
                    unique = set(known_values)
                    if len(unique) == 1:
                        new_state[f"r{pos}"] = known_values[0]
                        if any(value is None for value in values):
                            iteration_signature_seeds.append({
                                "function": callee, "argument_index": pos,
                                "reason": "typed_api_parameter_with_unresolved_callsite_path",
                            })
            if seeds.get(start, {}) != new_state:
                seeds[start] = new_state
                changed = True
        signature_seeds = iteration_signature_seeds
        if not changed:
            break
    return api_calls, unresolved, const_targets, signature_seeds


def _reachable(instructions):
    by_address = {insn.address: insn for insn in instructions}
    conditional = {"beq", "bne", "bcs", "bhs", "bcc", "blo", "bmi", "bpl", "bvs", "bvc",
                   "bhi", "bls", "bge", "blt", "bgt", "ble", "bal", "cbz", "cbnz"}
    pending = [instructions[0].address] if instructions else []
    reachable = set()
    while pending:
        address = pending.pop()
        if address in reachable or address not in by_address:
            continue
        reachable.add(address)
        insn = by_address[address]
        mnemonic = insn.mnemonic.lower().split(".")[0]
        next_address = insn.address + insn.size
        if mnemonic in ({"b"} | conditional) and insn.operands and insn.operands[0].type == CS_OP_IMM:
            target = int(insn.operands[0].imm) & ~1
            if target in by_address:
                pending.append(target)
            if mnemonic != "b" and next_address in by_address:
                pending.append(next_address)
        elif mnemonic == "bx" or (mnemonic == "pop" and any(
                op.type == CS_OP_REG and insn.reg_name(op.reg).lower() in ("pc", "r15") for op in insn.operands)):
            continue
        elif next_address in by_address:
            pending.append(next_address)
    return reachable


_API_MEMBERS = {
    12: "get_back_fb", 16: "flip", 20: "fill_rect", 24: "draw_utf8",
    28: "poll_touch", 32: "poll_keys", 36: "pmccntr_read", 40: "delay_ticks",
    44: "pool_alloc", 48: "pool_avail", 52: "get_radio_state", 56: "exit_reboot",
    60: "get_offscreen_fb", 64: "blit_rect", 68: "fill_grad_v", 72: "fill_rrect_aa",
    76: "fill_circle_aa", 80: "draw_utf8_scale", 84: "frosted_rrect",
    88: "draw_text_aa", 92: "measure_text_aa", 96: "poll_encoder", 100: "pop_key_event",
    104: "get_touch_diag", 108: "get_uptime_ticks", 112: "get_main_msg_count",
    116: "check_canary", 120: "get_rtc_bcd", 124: "get_tz_index", 128: "sd_is_mounted",
    132: "sd_fopen", 136: "sd_fread", 140: "sd_fwrite", 144: "sd_fseek",
    148: "sd_fclose", 152: "sd_opendir", 156: "sd_readdir", 160: "sd_closedir",
    164: "get_gr2_back_fb", 168: "audiocap_arm", 172: "audiocap_disarm",
    176: "audiocap_status", 180: "get_fsx_mem_info",
    184: "enc_claim", 188: "back_pending", 192: "lang", 196: "mem_regions",
}

# API functions returning buffer, framebuffer, or opaque handle pointers.
API_POINTER_RETURN_OFFSETS = frozenset({12, 44, 60, 132, 152, 156, 164})
