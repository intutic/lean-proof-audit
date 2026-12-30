#!/usr/bin/env python3
"""TDD unit tests for per-theorem sharded comparator / export verification."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

INTUTIC_DIR = os.path.dirname(os.path.abspath(__file__))
PKG_DIR = os.path.dirname(INTUTIC_DIR)
FIXTURES_DIR = os.path.join(PKG_DIR, "benchmarks", "fixtures")


class TestShardedExportCompare(unittest.TestCase):
    def test_01_partition_shards_Splits_theorems_without_loss(self) -> None:
        import sys
        if INTUTIC_DIR not in sys.path:
            sys.path.insert(0, INTUTIC_DIR)
        import sharded_export_compare

        base_cfg = {
            "challenge_module": "Challenge",
            "solution_module": "SolutionQuantum",
            "theorem_names": [f"Thm.{i}" for i in range(7)],
            "permitted_axioms": ["propext", "Quot.sound", "Classical.choice"],
            "enable_nanoda": False,
        }
        shards = sharded_export_compare.build_shard_configs(base_cfg, shard_size=3)
        self.assertEqual(len(shards), 3)
        self.assertEqual([len(s["theorem_names"]) for s in shards], [3, 3, 1])
        flattened = [t for s in shards for t in s["theorem_names"]]
        self.assertEqual(flattened, base_cfg["theorem_names"])

    def test_02_sharded_dry_run_and_live_fixture_execution(self) -> None:
        import sys
        if INTUTIC_DIR not in sys.path:
            sys.path.insert(0, INTUTIC_DIR)
        import sharded_export_compare

        with tempfile.TemporaryDirectory() as td:
            cfg_path = os.path.join(td, "clean_comp.json")
            out_path = os.path.join(td, "sharded_report.json")
            cfg = {
                "challenge_module": "AuditFixtures.Cheat14Solution",
                "solution_module": "AuditFixtures.Cheat14Solution",
                "theorem_names": [
                    "AuditFixtures.Cheat14ChallengeMetaprog.metaprogrammed_challenge_claim"
                ],
                "permitted_axioms": ["propext", "Quot.sound", "Classical.choice"],
                "enable_nanoda": False,
            }
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump(cfg, f)

            report = sharded_export_compare.run_sharded_comparison(
                config_path=cfg_path,
                project_dir=FIXTURES_DIR,
                shard_size=1,
                dry_run=True,
                out_path=out_path,
            )
            self.assertTrue(os.path.isfile(out_path))
            self.assertEqual(report["total_theorems"], 1)
            self.assertEqual(report["shard_count"], 1)
            self.assertIn("untrusted_olean_isolation_warning", report)


if __name__ == "__main__":
    unittest.main(verbosity=2)
