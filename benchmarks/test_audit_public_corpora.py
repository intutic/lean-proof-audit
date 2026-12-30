#!/usr/bin/env python3
"""Unit tests for the public large-scale Lean 4 corpus audit script."""

from __future__ import annotations

import json
import os
import unittest

BENCH_DIR = os.path.dirname(os.path.abspath(__file__))


class TestAuditPublicCorpora(unittest.TestCase):
    def test_public_corpus_audit_report(self) -> None:
        from audit_public_corpora import run_public_corpus_audit

        out_path = os.path.join(BENCH_DIR, "public_corpus_audit_results.json")
        run_public_corpus_audit(out_path=out_path)
        self.assertTrue(os.path.isfile(out_path))
        with open(out_path, encoding="utf-8") as f:
            loaded = json.load(f)

        # 1. openai/math ComparatorChallenges
        oai = loaded["openai_math"]
        self.assertGreaterEqual(oai["comparator_configs_scanned"], 10)
        self.assertGreaterEqual(oai["nanoda_disabled_count"], 1)
        self.assertGreaterEqual(oai["challenge_oai_import_coupling_count"], 1)
        coupled_names = {c["challenge"] for c in oai["coupled_challenges"]}
        self.assertTrue(
            "StrongBSD" in coupled_names or "NumberFieldBSD" in coupled_names,
            f"Expected StrongBSD/NumberFieldBSD in coupled challenges, got {coupled_names}",
        )

        # 2. formal-math-library/quantum-topology (Golden Library)
        gl = loaded["quantum_topology_golden_library"]
        self.assertTrue(gl["standard_md_fetched"])
        self.assertGreaterEqual(gl["known_faults_rows_parsed"], 1)
        self.assertIn("lean_proof_audit_coverage_map", gl)

        # 3. anthropics/fermats-last-theorem
        flt = loaded["fermats_last_theorem"]
        self.assertTrue(flt["readme_fetched"])
        self.assertGreaterEqual(flt["custom_nanoda_patch_count"], 1)

        # 4. constantterm/gln (18M LOC) & MIT ~drew/gln verification report
        gln = loaded["constantterm_gln"]
        self.assertGreaterEqual(gln["challenge_lines"], 30000)
        self.assertGreaterEqual(gln["new_file_modify_env_count"], 600)
        self.assertGreaterEqual(gln["classical_epsilon_count"], 50)
        self.assertGreaterEqual(gln["proof_aux_theorem_count"], 3000)
        self.assertGreaterEqual(gln["sorry_in_definitions_lower_bound"], 150)
        self.assertTrue(gln["mit_sutherland_page_fetched"])

        # 5. Zero-Mathlib pure-Init external clean controls (Barish Palomar + Geblomi p-equals-bqp v2.3.0)
        barish = loaded["barish_palomar_wang_tiling"]
        self.assertTrue(barish["challenge_fetched"])
        self.assertEqual(barish["non_sorry_guard_violations"], [])
        self.assertEqual(barish["max_heartbeats_override_count"], 0)
        self.assertTrue(barish["enable_nanoda"])

        bqp = loaded["geblomi_p_equals_bqp"]
        self.assertTrue(bqp["hth_barrier_fetched"])
        self.assertTrue(bqp["tableau_core_fetched"])
        self.assertEqual(bqp["sampled_guard_violations"], [])
        self.assertEqual(bqp["sampled_max_heartbeats_overrides"], 0)

        # 6. Reference baseline (0 coupling, 0 verifier patches, 15/15 recall)
        ours = loaded["cryptproofs_reference_baseline"]
        self.assertEqual(ours["challenge_solution_import_coupling_count"], 0)
        self.assertEqual(ours["custom_kernel_patches"], 0)
        self.assertEqual(ours["adversarial_cheats_caught"], 15)
        self.assertEqual(ours["adversarial_cheats_total"], 15)


if __name__ == "__main__":
    unittest.main(verbosity=2)
