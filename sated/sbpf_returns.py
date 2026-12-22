"""Duplicate short terminal sequences in assembly from the pinned sBPF compiler."""
import re

LABEL = re.compile(r"\.LBB\d+_\d+")
COPYABLE = re.compile(r"(?:mov64 r\d+, (?:-?\d+|r\d+)|st(?:x)?dw \[r\d+ \+ -?\d+\], (?:-?\d+|r\d+))")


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
