"""Run the extracted kit's tests. A skipped check blocks packaging."""
import json
from pathlib import Path
import sys
import unittest

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
suite = unittest.defaultTestLoader.discover(str(root / "tests"))
result = unittest.TextTestRunner(verbosity=1).run(suite)
print(json.dumps({"run": result.testsRun, "skipped": len(result.skipped),
                  "failures": len(result.failures), "errors": len(result.errors)}))
sys.exit(0 if result.testsRun and result.wasSuccessful() and not result.skipped else 1)
