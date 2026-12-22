"""Duplicate short terminal sequences in assembly from the pinned sBPF compiler."""
import re

LABEL = re.compile(r"\.LBB\d+_\d+")
COPYABLE = re.compile(r"(?:mov64 r\d+, (?:-?\d+|r\d+)|st(?:x)?dw \[r\d+ \+ -?\d+\], (?:-?\d+|r\d+))")
FUNCTION_END = re.compile(r"\.Lfunc_end\d+:")


def local_returns(assembly, limit):
    """Replace only unconditional jumps, leaving the original targets intact."""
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
    for line in lines:
        op = line.strip().split()
        if len(op) == 2 and op[0] == "ja" and op[1] in tails:
            out.extend(tails[op[1]])
        else:
            out.append(line)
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
