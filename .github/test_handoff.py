import unittest

from check_handoff import FIELDS, validate


def snapshot(label):
    return "".join(f"## {name}\n{label} {name}\n" for name in FIELDS)


class HandoffTests(unittest.TestCase):
    def test_initial_and_updated(self):
        validate("", snapshot("first"))
        validate(snapshot("first"), snapshot("second"))

    def test_missing_duplicate_or_placeholder(self):
        good = snapshot("first")
        for bad in ("", good + "## Next\nAgain", good.replace("first Next", "TBD"),
                    good.replace("first Blockers", ""), good.replace("## Changes", "# Changes")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate("", bad)

    def test_stale_sections(self):
        for name in ("Changes", "Verification", "Next"):
            stale = snapshot("new").replace("new " + name, "old    " + name)
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate(snapshot("old"), stale)


if __name__ == "__main__":
    unittest.main()
