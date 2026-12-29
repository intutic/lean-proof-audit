#!/usr/bin/env python3
"""TDD unit test for the 3-Lab 2026 Math War empirical audit benchmark."""

from __future__ import annotations

import json
import os
import unittest

BENCH_DIR = os.path.dirname(os.path.abspath(__file__))


class TestAudit2026MathWar(unittest.TestCase):
    def test_live_three_lab_audit_report(self) -> None:
        from audit_2026_math_war import run_2026_math_war_audit

        out_path = os.path.join(BENCH_DIR, "math_war_2026_audit_results.json")
        rep = run_2026_math_war_audit(out_path=out_path)
        self.assertTrue(os.path.isfile(out_path))
        with open(out_path, encoding="utf-8") as f:
            loaded = json.load(f)

        # 1. OpenAI openai/math (Dec 25, 2026 Family 387 ComparatorChallenges)
        oai = loaded["openai_math_family387"]
        self.assertGreaterEqual(oai["comparator_configs_scanned"], 10)
        self.assertGreaterEqual(oai["nanoda_disabled_count"], 1)
        self.assertGreaterEqual(oai["challenge_oai_import_coupling_count"], 1)
        coupled_names = {c["challenge"] for c in oai["coupled_challenges"]}
        self.assertTrue(
            "StrongBSD" in coupled_names or "NumberFieldBSD" in coupled_names,
            f"Expected StrongBSD/NumberFieldBSD in coupled challenges, got {coupled_names}",
        )

        # 2. Anthropic & Jordan formal-math-library/quantum-topology (Golden Library, 77M LOC)
        gl = loaded["anthropic_jordan_golden_library"]
        self.assertTrue(gl["standard_md_fetched"])
        self.assertGreaterEqual(gl["known_faults_rows_parsed"], 1)
        self.assertIn("lean_proof_audit_v0_2_0_coverage_map", gl)

        # 3. Anthropic anthropics/fermats-last-theorem (13M LOC Prove2Me)
        flt = loaded["anthropic_fermats_last_theorem"]
        self.assertTrue(flt["readme_fetched"])
        self.assertGreaterEqual(flt["custom_nanoda_patch_count"], 1)

        # 4. Our CryptProofs baseline (0 coupling, 0 verifier patches, 13/13 recall)
        ours = loaded["cryptproofs_v0_2_0_baseline"]
        self.assertEqual(ours["challenge_solution_import_coupling_count"], 0)
        self.assertEqual(ours["custom_kernel_patches"], 0)
        self.assertEqual(ours["adversarial_cheats_caught"], 13)
        self.assertEqual(ours["adversarial_cheats_total"], 13)


if __name__ == "__main__":
    unittest.main(verbosity=2)
