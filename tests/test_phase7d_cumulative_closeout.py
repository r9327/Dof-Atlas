from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class Phase7DCumulativeCloseoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.contract = (ROOT / "PHASE_CERTIFICATION.md").read_text(encoding="utf-8")

    def test_post_7e_cumulative_replay_is_required_before_phase8(self) -> None:
        # Phase 8 has started: the same lock now applies to every phase closeout.
        for token in (
            "Une PR verte ne suffit jamais à déclarer une phase terminée",
            "validation complète `PASS` sur le SHA exact",
            "« 100 % terminée »",
            "Un nouveau commit rend l'ancien résultat obsolète",
            "`Phase Certification / Full Validation` lance `tools.atlas_integrity full`",
            "`FULL_SUITE` est toujours `PASS` pour certifier",
            "Ne jamais transformer `NOT RUN` ou `BLOCKED` en validation",
            "Sans FULL `PASS` sur le\nSHA exact, la phase reste ouverte",
        ):
            with self.subTest(token=token):
                self.assertIn(token, self.contract)


if __name__ == "__main__":
    unittest.main()
