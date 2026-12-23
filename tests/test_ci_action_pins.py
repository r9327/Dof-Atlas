"""Every workflow checks out code with the reviewed actions/checkout SHA."""
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1] / ".github" / "workflows"
PIN = "3d3c42e5aac5ba805825da76410c181273ba90b1"  # v7.0.1


class CheckoutActionPinTests(unittest.TestCase):
    def test_every_checkout_uses_the_reviewed_sha(self):
        checked = 0
        for path in sorted(ROOT.glob("*.yml")):
            refs = re.findall(r"actions/checkout@(\S+)", path.read_text(encoding="utf-8"))
            checked += len(refs)
            with self.subTest(workflow=path.name):
                self.assertEqual(set(refs) - {PIN}, set())
        self.assertGreater(checked, 0)


if __name__ == "__main__":
    unittest.main()
