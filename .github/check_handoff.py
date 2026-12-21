"""Validate a PR or push against its base without executing project code."""
import re
import subprocess
import sys

FIELDS = ("Checkpoint", "Changes", "Verification", "Blockers", "Next")


def read(revision):
    entry = subprocess.check_output(["git", "ls-tree", revision, "--", "HANDOFF.md"])
    if not entry:
        return ""
    if not entry.startswith(b"100644 blob "):
        raise ValueError("HANDOFF.md must be an ordinary Markdown file")
    return subprocess.check_output(["git", "show", revision + ":HANDOFF.md"]).decode()


def sections(document):
    parts = re.split(r"^## (.+)$", document, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))


def validate(old, new):
    fields = sections(new)
    if tuple(re.findall(r"^## (.+)$", new, flags=re.M)) != FIELDS:
        raise ValueError("HANDOFF.md requires these headings in order: " + ", ".join(FIELDS))
    before = sections(old)
    for name, body in fields.items():
        body = " ".join(body.split())
        if body.lower().strip(".- ") in {"", "todo", "tbd", "pending", "n/a"}:
            raise ValueError("Complete HANDOFF.md section: " + name)
        if name in ("Changes", "Verification", "Next"):
            if body == " ".join(before.get(name, "").split()):
                raise ValueError("Update HANDOFF.md section: " + name)


if __name__ == "__main__":
    try:
        validate(read(sys.argv[1]), read(sys.argv[2]))
    except ValueError as error:
        sys.exit(str(error))
    print("Development handoff updated.")
