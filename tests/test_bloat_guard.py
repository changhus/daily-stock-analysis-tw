# -*- coding: utf-8 -*-
"""Unit tests for RT-20 Knife 3 bloat guard and shared synthetic index helper."""

from __future__ import annotations

import unittest

from scripts.check_bloat_guard import build_baseline, evaluate_bloat
from tests._helpers.synthetic_index import (
    patch_synthetic_index_registry,
    synthetic_active_index_rows,
    synthetic_index_registry,
    synthetic_offshore_code_candidates,
)


class BloatGuardAndSharedHelperTestCase(unittest.TestCase):
    def test_new_file_over_cap_is_rejected(self) -> None:
        violations, tightened = evaluate_bloat(
            counts={"src/new_module.py": 601, "src/small.py": 120},
            baseline={},
            max_lines=600,
        )
        self.assertEqual(len(violations), 1)
        self.assertIn("NEW FILE CAP VIOLATION", violations[0])
        self.assertEqual(tightened, [])

    def test_legacy_monolith_ratchet_forbids_growth_and_rewards_shrink(self) -> None:
        baseline = {"src/legacy_big.py": 1200, "src/legacy_shrunk.py": 900}
        violations, tightened = evaluate_bloat(
            counts={"src/legacy_big.py": 1201, "src/legacy_shrunk.py": 850},
            baseline=baseline,
            max_lines=600,
        )
        self.assertEqual(len(violations), 1)
        self.assertIn("RATCHET VIOLATION", violations[0])
        self.assertEqual(tightened, [("src/legacy_shrunk.py", 900, 850)])

    def test_build_baseline_never_raises_existing_ceiling(self) -> None:
        updated = build_baseline(
            counts={"src/legacy.py": 1300, "src/shrunk.py": 700, "src/small.py": 200},
            existing={"src/legacy.py": 1200, "src/shrunk.py": 900},
            max_lines=600,
        )
        self.assertEqual(updated, {"src/legacy.py": 1200, "src/shrunk.py": 700})

    def test_shared_synthetic_index_helper_exports_expected_entries(self) -> None:
        reg = synthetic_index_registry()
        rows = synthetic_active_index_rows()
        offshore = synthetic_offshore_code_candidates()
        self.assertEqual(len(rows), 6)
        self.assertTrue(all(len(row) == 10 for row in rows))
        self.assertIn("005930", offshore)
        with patch_synthetic_index_registry() as active:
            self.assertIsNotNone(active.find_by_explicit_key("sh000016"))
            self.assertIsNotNone(active.find_by_explicit_key("930955.CSI"))
            self.assertEqual(
                active.find_by_explicit_key("000300.CSI").canonical_id,
                reg.find_by_explicit_key("000300.CSI").canonical_id,
            )


if __name__ == "__main__":
    unittest.main()
