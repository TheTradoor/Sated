from pathlib import Path
import re
import unittest

from sated.checker import load
from sated.runtime import Machine, verify

ROOT = Path(__file__).resolve().parents[1]


class Guide(unittest.TestCase):
    def test_first_program_in_readme_matches_shipped_vault(self):
        snippets = re.findall(r"```sated\n(.*?)\n```", (ROOT / "README.md").read_text(), re.S)
        self.assertEqual(len(snippets), 2)
        vault = (ROOT / "examples/vault.sated").read_text()
        self.assertIn(snippets[0], vault)
        defs = load(snippets[1])
        visit = defs["visit"]
        self.assertEqual(Machine(defs).invoke(visit, (3, True)), 4)
        self.assertEqual(verify(defs, visit), "PASS visit: 511 admitted, 1 excluded, 512 total")

    def test_guide_links_resolve_inside_kit(self):
        for path in (ROOT / "README.md", *(ROOT / "docs").glob("*.md")):
            for uri in re.findall(r"\]\(([^)]+)\)", path.read_text()):
                if uri.startswith(("https://", "#")):
                    continue
                target = (path.parent / uri.partition("#")[0]).resolve()
                self.assertTrue(target.is_relative_to(ROOT) and target.exists(), (path.name, uri))
