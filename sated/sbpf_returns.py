"""Duplicate short terminal sequences in assembly from the pinned sBPF compiler."""
import re

LABEL = re.compile(r"\.LBB\d+_\d+")
COPYABLE = re.compile(r"(?:mov64 r\d+, (?:-?\d+|r\d+)|st(?:x)?dw \[r\d+ \+ -?\d+\], (?:-?\d+|r\d+))")
FUNCTION_END = re.compile(r"\.Lfunc_end\d+:")
TERMINAL_INSTRUCTION = re.compile(
    r"(?:st(?:x)?dw \[r\d+ \+ -?\d+\], (?:-?\d+|r\d+)|"
    r"mov64 r\d+, (?:-?\d+|r\d+)|exit)")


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
