"""Duplicate short terminal sequences in assembly from the pinned sBPF compiler."""
import re

LABEL = re.compile(r"\.LBB\d+_\d+")
COPYABLE = re.compile(r"(?:mov64 r\d+, (?:-?\d+|r\d+)|st(?:x)?dw \[r\d+ \+ -?\d+\], (?:-?\d+|r\d+))")
FUNCTION_END = re.compile(r"\.Lfunc_end\d+:")
TERMINAL_INSTRUCTION = re.compile(
    r"(?:st(?:x)?dw \[r\d+ \+ -?\d+\], (?:-?\d+|r\d+)|"
    r"mov64 r\d+, (?:-?\d+|r\d+)|exit)")


def inclusive_clamps(assembly):
    """Skip an identity assignment when an unsigned min/max input equals its bound."""
    pattern = (r"^([ \t]*)j(gt|lt) (r\d+), (-?\d+), (\.LBB\d+_\d+)\n"
               r"((?:[ \t]*#[^\n]*\n)*[ \t]*mov64 \3, \4\n\5:)$")

    def inclusive(match):
        indent, comparison, register, bound, label, tail = match.groups()
        branch = "jge" if comparison == "gt" else "jle"
        return f"{indent}{branch} {register}, {bound}, {label}\n{tail}"

    return re.sub(pattern, inclusive, assembly, flags=re.MULTILINE)


def preferred_selector_fallbacks(assembly):
    """Skip a two-test fallback when its adjacent preferred tag is known."""
    lines = assembly.splitlines(keepends=True)
    labels = {line.strip().removesuffix(":"): i for i, line in enumerate(lines)
              if LABEL.fullmatch(line.strip().removesuffix(":"))}
    references = {label: len(re.findall(
        rf"(?<![A-Za-z0-9_]){re.escape(label)}(?![A-Za-z0-9_])", assembly)) - 1
        for label in labels}
    for line in lines:
        preferred = re.fullmatch(
            r"\s*jne (r\d+), (\d+), (\.LBB\d+_\d+)\s*", line)
        if not preferred or references.get(preferred.group(3)) != 1:
            continue
        target = labels[preferred.group(3)]
        following = []
        for index in range(target + 1, len(lines)):
            stripped = lines[index].strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.endswith(":"):
                break
            following.append(index)
            if len(following) == 2:
                break
        if len(following) != 2:
            continue
        high = re.fullmatch(r"(\s*)jgt (r\d+), (\d+), (\.LBB\d+_\d+)\s*",
                            lines[following[0]])
        reject = re.fullmatch(r"\s*jne (r\d+), (\d+), (\.LBB\d+_\d+)\s*",
                              lines[following[1]])
        second = int(preferred.group(2)) + 1
        if (not high or not reject or high.group(2) != preferred.group(1)
                or reject.group(1) != preferred.group(1)
                or int(high.group(3)) != second or int(reject.group(2)) != second):
            continue
        indent = high.group(1)
        lines[target] += f"{indent}jeq {preferred.group(1)}, {second}, +2\n"
    return "".join(lines)


def direct_boolean_stores(assembly):
    """Store terminal Boolean results on their branches without a value register."""
    while True:
        lines = assembly.splitlines(keepends=True)
        labels = {line.strip().removesuffix(":"): i for i, line in enumerate(lines)
                  if LABEL.fullmatch(line.strip().removesuffix(":"))}
        references = {label: len(re.findall(
            rf"(?<![A-Za-z0-9_]){re.escape(label)}(?![A-Za-z0-9_])", assembly)) - 1
            for label in labels}
        instructions = [i for i, line in enumerate(lines)
                        if line.strip() and not line.lstrip().startswith("#")
                        and not line.strip().endswith(":")]
        changed = False
        for offset in range(len(instructions) - 2):
            first, branch, second = instructions[offset:offset + 3]
            assigned = re.fullmatch(r"(\s*)mov32 [wr](\d+), ([01])\s*", lines[first])
            jump = re.fullmatch(
                r"(\s*j(?:eq|ne|gt|ge|lt|le) [wr]\d+, (?:-?\d+|[wr]\d+), )"
                r"(\.LBB\d+_\d+)\s*", lines[branch])
            other = re.fullmatch(r"\s*mov32 [wr](\d+), ([01])\s*", lines[second])
            if (assigned is None or jump is None or other is None
                    or assigned.group(2) != other.group(1)
                    or assigned.group(3) == other.group(2)):
                continue
            target = labels.get(jump.group(2))
            if (target is None or target <= second or references[jump.group(2)] != 1
                    or any(line.strip() and not line.lstrip().startswith("#")
                           for line in lines[second + 1:target])):
                continue
            register = f"r{assigned.group(2)}"
            tail = []
            for index in range(target + 1, len(lines)):
                stripped = lines[index].strip()
                if not stripped or stripped.startswith("#"):
                    continue
                if stripped.endswith(":") or not TERMINAL_INSTRUCTION.fullmatch(stripped):
                    tail = []
                    break
                tail.append(index)
                if stripped == "exit":
                    break
            if not tail or lines[tail[-1]].strip() != "exit":
                continue
            store = re.compile(rf"(\s*)stxdw (\[r\d+ \+ -?\d+\]), {register}\s*")
            stores = [index for index in tail if store.fullmatch(lines[index])]
            uses = sum(len(re.findall(rf"\b{register}\b", lines[index])) for index in tail)
            if len(stores) != 1 or uses != 1:
                continue
            matched = store.fullmatch(lines[stores[0]])
            fresh = f".Lsated_bool_{first}"
            endings = ["\n" if lines[index].endswith("\n") else ""
                       for index in (branch, second)]
            lines[first] = ""
            lines[branch] = f"{jump.group(1)}{fresh}{endings[0]}"
            lines[second] = (f"{matched.group(1)}stdw {matched.group(2)}, {other.group(2)}\n"
                             f"{matched.group(1)}ja {jump.group(2)}{endings[1]}")
            lines[target] = (f"{fresh}:\n{matched.group(1)}stdw {matched.group(2)}, "
                             f"{assigned.group(3)}\n{lines[target]}")
            lines[stores[0]] = ""
            assembly = "".join(lines)
            changed = True
            break
        if not changed:
            return assembly


def branched_boolean_stores(assembly):
    """Write Boolean branch results directly into their sole terminal output slot."""
    lines = assembly.splitlines(keepends=True)
    labels = {line.strip().removesuffix(":"): i for i, line in enumerate(lines)
              if LABEL.fullmatch(line.strip().removesuffix(":"))}
    references = {label: len(re.findall(
        rf"(?<![A-Za-z0-9_]){re.escape(label)}(?![A-Za-z0-9_])", assembly)) - 1
        for label in labels}
    instructions = [i for i, line in enumerate(lines)
                    if line.strip() and not line.lstrip().startswith("#")
                    and not line.strip().endswith(":")]
    for offset in range(len(instructions) - 2):
        one_index, jump_index = instructions[offset:offset + 2]
        one = re.fullmatch(r"(\s*)mov64 (r\d+), 1\s*", lines[one_index])
        jump = re.fullmatch(r"\s*ja (\.LBB\d+_\d+)\s*", lines[jump_index])
        if one is None or jump is None:
            continue
        target = labels.get(jump.group(1))
        if target is None or references[jump.group(1)] != 1:
            continue
        zeros = []
        for index in instructions[offset + 2:]:
            if index >= target:
                break
            zero = re.fullmatch(rf"\s*mov64 {re.escape(one.group(2))}, 0\s*", lines[index])
            if zero is not None:
                zeros.append(index)
        if len(zeros) != 1:
            continue
        zero_index = zeros[0]
        if any(line.strip() and not line.lstrip().startswith("#")
               for line in lines[zero_index + 1:target]):
            continue
        tail = []
        for index in range(target + 1, len(lines)):
            stripped = lines[index].strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.endswith(":") or not TERMINAL_INSTRUCTION.fullmatch(stripped):
                tail = []
                break
            tail.append(index)
            if stripped == "exit":
                break
        if not tail or lines[tail[-1]].strip() != "exit":
            continue
        register = one.group(2)
        store = re.compile(rf"(\s*)stxdw (\[r\d+ \+ -?\d+\]), {register}\s*")
        stores = [(index, store.fullmatch(lines[index])) for index in tail]
        stores = [(index, match) for index, match in stores if match is not None]
        uses = sum(len(re.findall(rf"\b{register}\b", lines[index])) for index in tail)
        if len(stores) != 1 or uses != 1:
            continue
        store_index, matched = stores[0]
        ending = "\n" if lines[one_index].endswith("\n") else ""
        lines[one_index] = f"{one.group(1)}stdw {matched.group(2)}, 1{ending}"
        ending = "\n" if lines[zero_index].endswith("\n") else ""
        lines[zero_index] = f"{matched.group(1)}stdw {matched.group(2)}, 0{ending}"
        lines[store_index] = ""
        return "".join(lines)
    return assembly


def reuse_dead_add_operand(assembly):
    """Reuse a dead addend register instead of copying a shared addend."""
    lines = assembly.splitlines(keepends=True)
    label_lines = {line.strip().removesuffix(":"): i for i, line in enumerate(lines)
              if LABEL.fullmatch(line.strip().removesuffix(":"))}
    instructions = [i for i, line in enumerate(lines)
                    if line.strip() and not line.lstrip().startswith("#")
                    and not line.strip().endswith(":")]
    label_positions = {}
    for label, line_index in label_lines.items():
        label_positions[label] = next(
            (position for position, instruction in enumerate(instructions)
             if instruction > line_index), None
        )

    unsupported_jumps = set()

    def successors(position):
        text = lines[instructions[position]].strip()
        if text == "exit":
            return ()
        branch = re.fullmatch(r"j(?:a|eq|ne|gt|ge|lt|le).*?(\.LBB\d+_\d+)", text)
        following = (position + 1,) if position + 1 < len(instructions) else ()
        if branch is None:
            if re.match(r"j(?:a|eq|ne|gt|ge|lt|le)\b", text):
                unsupported_jumps.add(position)
            return following
        target = label_positions.get(branch.group(1))
        if target is None:
            unsupported_jumps.add(position)
            return following
        return (target,) if text.startswith("ja ") else (*following, target)

    edges = [successors(position) for position in range(len(instructions))]
    predecessors = [set() for _ in instructions]
    for position, targets in enumerate(edges):
        for target in targets:
            predecessors[target].add(position)

    for offset in range(len(instructions) - 2):
        move_index, add_index = instructions[offset:offset + 2]
        move = re.fullmatch(r"(\s*)mov64 (r\d+), (r\d+)\s*", lines[move_index])
        add = re.fullmatch(r"\s*add64 (r\d+), (r\d+)\s*", lines[add_index])
        if move is None or add is None or move.group(2) != add.group(1):
            continue
        result, shared, dead = move.group(2), move.group(3), add.group(2)
        if len({result, shared, dead}) != 3:
            continue
        start = offset + 2
        reachable = set()
        pending = [start]
        while pending:
            position = pending.pop()
            if position in reachable:
                continue
            reachable.add(position)
            pending.extend(edges[position])
        if reachable & unsupported_jumps:
            continue
        if predecessors[start] - {offset + 1}:
            continue
        if any(predecessors[position] - reachable for position in reachable if position != start):
            continue
        stores = [position for position in reachable if re.fullmatch(
            rf"\s*stxdw \[r\d+ \+ -?\d+\], {result}\s*",
            lines[instructions[position]])]
        if len(stores) != 1:
            continue
        store_position = stores[0]
        invalid = False
        result_positions = []
        for position in reachable:
            text = lines[instructions[position]].strip()
            if re.search(rf"\b{result}\b", text):
                if not (re.fullmatch(
                        rf"j(?:eq|ne|gt|ge|lt|le) {result}, (?:-?\d+|r\d+), .+", text)
                        or re.fullmatch(rf"stxdw \[r\d+ \+ -?\d+\], {result}", text)):
                    invalid = True
                    break
                result_positions.append(position)
        if invalid or store_position not in result_positions:
            continue
        needed = set(result_positions)
        pending = list(result_positions)
        while pending:
            position = pending.pop()
            for predecessor in predecessors[position] & reachable:
                if predecessor not in needed:
                    needed.add(predecessor)
                    pending.append(predecessor)
        if any(re.search(rf"\b{dead}\b", lines[instructions[position]])
               for position in needed):
            continue
        ending = "\n" if lines[move_index].endswith("\n") else ""
        lines[move_index] = f"{move.group(1)}add64 {dead}, {shared}{ending}"
        lines[add_index] = ""
        for position in result_positions:
            index = instructions[position]
            lines[index] = re.sub(rf"\b{result}\b", dead, lines[index])
        return "".join(lines)
    return assembly


def saturating_boolean_stores(assembly, tail_limit=5):
    """Split a terminal saturating subtraction and its Boolean result stores."""
    lines = assembly.splitlines(keepends=True)
    labels = {line.strip().removesuffix(":"): i for i, line in enumerate(lines)
              if LABEL.fullmatch(line.strip().removesuffix(":"))}
    references = {label: len(re.findall(
        rf"(?<![A-Za-z0-9_]){re.escape(label)}(?![A-Za-z0-9_])", assembly)) - 1
        for label in labels}
    instructions = [i for i, line in enumerate(lines)
                    if line.strip() and not line.lstrip().startswith("#")
                    and not line.strip().endswith(":")]
    for offset in range(len(instructions) - 7):
        slots = instructions[offset:offset + 8]
        move = re.fullmatch(r"(\s*)mov64 (r\d+), (r\d+)\s*", lines[slots[0]])
        saturated = re.fullmatch(r"\s*jge (r\d+), (r\d+), \+1\s*", lines[slots[1]])
        zero = re.fullmatch(r"\s*mov64 (r\d+), (r\d+)\s*", lines[slots[2]])
        subtract = re.fullmatch(r"\s*sub64 (r\d+), (r\d+)\s*", lines[slots[3]])
        requested = re.fullmatch(
            r"(\s*)ldxdw (r\d+), (\[r\d+ \+ -?\d+\])\s*", lines[slots[4]])
        one = re.fullmatch(r"\s*mov32 [wr](\d+), 1\s*", lines[slots[5]])
        eligible = re.fullmatch(
            r"\s*jle (r\d+), (r\d+), (\.LBB\d+_\d+)\s*", lines[slots[6]])
        no = re.fullmatch(r"\s*mov32 [wr](\d+), 0\s*", lines[slots[7]])
        if not all((move, saturated, zero, subtract, requested, one, eligible, no)):
            continue
        value, source, decrement = move.group(2), move.group(3), saturated.group(2)
        request, flag, target_name = requested.group(2), f"r{one.group(1)}", eligible.group(3)
        if (len({value, source, decrement, request}) != 4
                or saturated.group(1) != value
                or zero.groups() != (value, decrement)
                or subtract.groups() != (value, decrement)
                or eligible.group(1) != request or eligible.group(2) != value
                or no.group(1) != one.group(1) or references.get(target_name) != 1):
            continue
        target = labels.get(target_name)
        if (target is None or target <= slots[7] or any(
                line.strip() and not line.lstrip().startswith("#")
                for line in lines[slots[7] + 1:target])):
            continue
        tail = []
        for index in range(target + 1, len(lines)):
            stripped = lines[index].strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.endswith(":") or not TERMINAL_INSTRUCTION.fullmatch(stripped):
                tail = []
                break
            tail.append(index)
            if stripped == "exit":
                break
        if not tail or lines[tail[-1]].strip() != "exit":
            continue
        stores = {}
        for register in (source, value, flag):
            pattern = re.compile(rf"(\s*)stxdw (\[r\d+ \+ -?\d+\]), {register}\s*")
            found = [(index, pattern.fullmatch(lines[index])) for index in tail]
            found = [(index, match) for index, match in found if match is not None]
            if len(found) != 1:
                break
            stores[register] = found[0]
        if len(stores) != 3:
            continue
        removed = {stores[register][0] for register in stores}
        common = [lines[index] for index in tail if index not in removed]
        if len(common) > tail_limit or any(re.search(
                rf"\b(?:{source}|{value}|{flag}|{request}|{decrement})\b", line)
                for line in common):
            continue
        p_store, q_store, flag_store = (stores[register][1]
                                        for register in (source, value, flag))
        indent = move.group(1)
        zero_label = f".Lsated_sat_zero_{slots[0]}"
        false_label = f".Lsated_sat_false_{slots[0]}"
        zero_false_label = f".Lsated_sat_zero_false_{slots[0]}"
        common_text = "".join(common)
        block = [
            f"{requested.group(1)}ldxdw {request}, {requested.group(3)}\n",
            f"{p_store.group(1)}stxdw {p_store.group(2)}, {source}\n",
            f"{indent}jle {source}, {decrement}, {zero_label}\n",
            f"{indent}sub64 {source}, {decrement}\n",
            f"{q_store.group(1)}stxdw {q_store.group(2)}, {source}\n",
            f"{indent}jgt {request}, {source}, {false_label}\n",
            f"{flag_store.group(1)}stdw {flag_store.group(2)}, 1\n",
            common_text,
            f"{false_label}:\n",
            f"{flag_store.group(1)}stdw {flag_store.group(2)}, 0\n",
            common_text,
            f"{zero_label}:\n",
            f"{q_store.group(1)}stdw {q_store.group(2)}, 0\n",
            f"{indent}jne {request}, 0, {zero_false_label}\n",
            f"{flag_store.group(1)}stdw {flag_store.group(2)}, 1\n",
            common_text,
            f"{zero_false_label}:\n",
            f"{flag_store.group(1)}stdw {flag_store.group(2)}, 0\n",
            common_text,
        ]
        lines[slots[0]] = "".join(block)
        for index in range(slots[0] + 1, tail[-1] + 1):
            lines[index] = ""
        return saturating_boolean_stores("".join(lines), tail_limit)
    return assembly


def bounded_word_ranges(assembly):
    """Use direct unsigned bounds and remove a now-redundant pointer save."""
    lines = assembly.splitlines(keepends=True)
    labels = {line.strip().removesuffix(":"): i for i, line in enumerate(lines)
              if line.strip().endswith(":")}

    def dead_after(index, register):
        for line in lines[index + 1:]:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if re.search(rf"\b{register}\b", stripped):
                return bool(re.match(
                    rf"(?:mov64|mov32|ldxdw|ldxw|ldxh|ldxb) {register},", stripped))
            if stripped.endswith(":") or FUNCTION_END.fullmatch(stripped):
                return False
        return True

    def rejected_without(label, register):
        target = labels.get(label)
        if target is None:
            return False
        for line in lines[target + 1:]:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if re.search(rf"\b{register}\b", stripped):
                return False
            if stripped == "exit":
                return True
            if stripped.endswith(":") or FUNCTION_END.fullmatch(stripped):
                return False
        return False

    rewritten = []
    index = 0
    while index < len(lines):
        if index + 2 < len(lines):
            move = re.fullmatch(r"(\s*)mov64 (r\d+), (r\d+)\s*", lines[index])
            add = re.fullmatch(r"\s*add64 (r\d+), (-\d+)\s*", lines[index + 1])
            jump = re.fullmatch(r"\s*jlt (r\d+), (-\d+), (\.LBB\d+_\d+)\s*", lines[index + 2])
            if move and add and jump and move.group(2) == add.group(1) == jump.group(1):
                upper = -int(jump.group(2))
                scratch = move.group(2)
                if (int(add.group(2)) == -(upper + 1) and 0 < upper < (1 << 31)
                        and dead_after(index + 2, scratch)
                        and rejected_without(jump.group(3), scratch)):
                    ending = "\n" if lines[index + 2].endswith("\n") else ""
                    rewritten.append(f"{move.group(1)}jlt {move.group(3)}, 1, {jump.group(3)}\n")
                    rewritten.append(f"{move.group(1)}jgt {move.group(3)}, {upper}, {jump.group(3)}{ending}")
                    index += 3
                    continue
        rewritten.append(lines[index])
        index += 1

    # Clang can save the account pointer solely because it used that register
    # as the range scratch above. Once the direct guard removes that clobber,
    # discard the round trip when the saved register is immediately reloaded.
    instructions = [i for i, line in enumerate(rewritten)
                    if line.strip() and not line.lstrip().startswith("#")
                    and not line.strip().endswith(":")]
    remove = set()
    for offset in range(len(instructions) - 5):
        slots = instructions[offset:offset + 6]
        if any(rewritten[i].strip().endswith(":")
               and not rewritten[i].lstrip().startswith("#")
               for i in range(slots[0] + 1, slots[-1])):
            continue
        save = re.fullmatch(r"\s*mov64 (r\d+), (r\d+)\s*", rewritten[slots[0]])
        load_range = re.fullmatch(r"\s*ldxdw (r\d+), \[(r\d+) \+ -?\d+\]\s*", rewritten[slots[1]])
        low = re.fullmatch(r"\s*jlt (r\d+), 1, (\.LBB\d+_\d+)\s*", rewritten[slots[2]])
        high = re.fullmatch(r"\s*jgt (r\d+), \d+, (\.LBB\d+_\d+)\s*", rewritten[slots[3]])
        restore = re.fullmatch(r"\s*mov64 (r\d+), (r\d+)\s*", rewritten[slots[4]])
        reload = re.fullmatch(r"\s*ldxdw (r\d+), \[(r\d+) \+ -?\d+\]\s*", rewritten[slots[5]])
        if not all((save, load_range, low, high, restore, reload)):
            continue
        saved, pointer = save.group(1), save.group(2)
        ranged = load_range.group(1)
        if (saved != pointer and load_range.group(2) == pointer
                and low.group(1) == high.group(1) == ranged
                and low.group(2) == high.group(2)
                and restore.group(1) == pointer and restore.group(2) == saved
                and reload.group(1) == saved and reload.group(2) == pointer):
            remove.update((slots[0], slots[4]))
    return "".join(line for i, line in enumerate(rewritten) if i not in remove)


def local_returns(assembly, limit):
    """Replace unconditional jumps, including tails exposed by an earlier copy."""
    while True:
        lines = assembly.splitlines(keepends=True)
        tails = {}
        tail = []
        for line in reversed(lines):
            instruction = line.strip()
            if instruction == "exit":
                tail = [line]
            elif instruction.endswith(":") and LABEL.fullmatch(instruction[:-1]):
                if tail:
                    tails[instruction[:-1]] = tail
            elif not instruction or instruction.startswith("#"):
                continue
            elif tail and len(tail) < limit and COPYABLE.fullmatch(instruction):
                tail = [line, *tail]
            else:
                tail = []
        out = []
        changed = False
        for line in lines:
            op = line.strip().split()
            if len(op) == 2 and op[0] == "ja" and op[1] in tails:
                out.extend(tails[op[1]])
                changed = True
            else:
                out.append(line)
        updated = "".join(out)
        if not changed:
            return updated
        assembly = updated


def record_result_returns(assembly):
    """Copy a complete six-word result tail after its final dynamic store."""
    lines = assembly.splitlines(keepends=True)
    labels = {line.strip().removesuffix(":"): i for i, line in enumerate(lines)
              if LABEL.fullmatch(line.strip().removesuffix(":"))}
    replacements = {}
    for index in range(1, len(lines)):
        jump = re.fullmatch(r"\s*ja (\.LBB\d+_\d+)\s*", lines[index])
        prior = re.fullmatch(r"\s*stxdw \[(r\d+) \+ -?\d+\], r\d+\s*", lines[index - 1])
        if not jump or not prior:
            continue
        target = labels.get(jump.group(1))
        if target is None or target <= index:
            continue
        tail = []
        for line in lines[target + 1:]:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.endswith(":") or not TERMINAL_INSTRUCTION.fullmatch(stripped):
                tail = []
                break
            tail.append(line)
            if stripped == "exit" or len(tail) > 7:
                break
        if len(tail) != 7 or tail[-2].strip() != "mov64 r0, 0" or tail[-1].strip() != "exit":
            continue
        stores = [re.fullmatch(r"\s*st(?:x)?dw \[(r\d+) \+ -?\d+\], (?:-?\d+|r\d+)\s*", line)
                  for line in tail[:-2]]
        if (not all(stores) or stores[0].group(1) != prior.group(1)
                or len({store.group(1) for store in stores}) != 1
                or sum("stdw" in line and "stxdw" not in line for line in tail[:-2]) != 4):
            continue
        replacements[index] = tail
    if not replacements:
        return assembly
    out = []
    for index, line in enumerate(lines):
        out.extend(replacements.get(index, [line]))
    return "".join(out)


def direct_stack_offsets(assembly):
    """Use the entry frame pointer directly when every local offset is static."""
    lines = assembly.splitlines(keepends=True)
    try:
        start = next(i for i, line in enumerate(lines) if line.startswith("entrypoint:"))
        end = next(i for i in range(start + 1, len(lines)) if FUNCTION_END.fullmatch(lines[i].strip()))
    except StopIteration:
        return assembly
    prologues = [i for i in range(start, end)
                 if re.fullmatch(r"\s*add64 r10, -(\d+)\s*", lines[i])]
    if len(prologues) != 1:
        return assembly
    prologue = prologues[0]
    frame = int(re.fullmatch(r"\s*add64 r10, -(\d+)\s*", lines[prologue]).group(1))
    if not 0 < frame <= 512:
        return assembly
    rewritten = list(lines)
    uses = 0
    for index in range(start, end):
        if index == prologue:
            continue
        line = rewritten[index]
        if "r10" not in line:
            continue
        pointer = re.fullmatch(r"(\s*)mov64 (r\d+), r10\s*", line)
        if pointer is not None and index + 1 < end:
            register = pointer.group(2)
            adjustment = re.fullmatch(
                rf"(\s*)add64 {register}, (-?\d+)\s*", rewritten[index + 1])
            if adjustment is None:
                return assembly
            offset = int(adjustment.group(2)) - frame
            if not -512 <= offset < 0:
                return assembly
            ending = "\n" if rewritten[index + 1].endswith("\n") else ""
            rewritten[index + 1] = f"{adjustment.group(1)}add64 {register}, {offset}{ending}"
            uses += 1
            continue
        ending = "\n" if line.endswith("\n") else ""
        match = re.fullmatch(r"(.*\[r10 \+ )(\d+)(\].*)", line.removesuffix("\n"))
        if match is None:
            return assembly
        offset = int(match.group(2)) - frame
        if not -512 <= offset < 0:
            return assembly
        rewritten[index] = f"{match.group(1)[:-2]}- {abs(offset)}{match.group(3)}{ending}"
        uses += 1
    if not uses:
        return assembly
    del rewritten[prologue]
    return "".join(rewritten)


def constant_terminal_tails(assembly, limit=8):
    """Duplicate a small terminal store tail after a constant register assignment."""
    lines = assembly.splitlines(keepends=True)
    labels = {line.strip()[:-1]: i for i, line in enumerate(lines)
              if LABEL.fullmatch(line.strip().removesuffix(":"))}
    replacements = {}
    for index in range(len(lines) - 1):
        assigned = re.fullmatch(r"(\s*)mov64 (r\d+), (\d+)\s*", lines[index])
        jump = re.fullmatch(r"\s*ja (\.LBB\d+_\d+)\s*", lines[index + 1])
        if assigned is None or jump is None or int(assigned.group(3)) > (1 << 31) - 1:
            continue
        target = labels.get(jump.group(1))
        if target is None or target <= index + 1:
            continue
        instructions = []
        for line in lines[target + 1:]:
            stripped = line.strip()
            if FUNCTION_END.fullmatch(stripped) or (stripped.endswith(":") and
                    not LABEL.fullmatch(stripped.removesuffix(":"))):
                instructions = []
                break
            if not stripped or stripped.startswith("#") or stripped.endswith(":"):
                continue
            if not TERMINAL_INSTRUCTION.fullmatch(stripped):
                instructions = []
                break
            instructions.append(line)
            if stripped == "exit" or len(instructions) > limit:
                break
        if not instructions or instructions[-1].strip() != "exit" or len(instructions) > limit:
            continue
        register, immediate = assigned.group(2), assigned.group(3)
        uses = sum(len(re.findall(rf"\b{register}\b", line)) for line in instructions)
        store = re.compile(rf"(\s*)stxdw (\[r\d+ \+ -?\d+\]), {register}\s*")
        stores = [i for i, line in enumerate(instructions) if store.fullmatch(line)]
        if uses != 1 or len(stores) != 1:
            continue
        copied = list(instructions)
        store_index = stores[0]
        matched = store.fullmatch(copied[store_index])
        ending = "\n" if copied[store_index].endswith("\n") else ""
        copied[store_index] = (f"{matched.group(1)}stdw {matched.group(2)}, {immediate}"
                               f"{ending}")
        replacements[index] = copied
    if not replacements:
        return assembly
    out = []
    index = 0
    while index < len(lines):
        if index in replacements:
            out.extend(replacements[index])
            index += 2
        else:
            out.append(lines[index])
            index += 1
    return "".join(out)
