#!/usr/bin/env python3
"""Unit tests for the public large-scale Lean 4 corpus audit script."""

from __future__ import annotations

import json
import os
import sys
import unittest

BENCH_DIR = os.path.dirname(os.path.abspath(__file__))
if BENCH_DIR not in sys.path:
    sys.path.insert(0, BENCH_DIR)


class TestAuditPublicCorpora(unittest.TestCase):
    def test_public_corpus_audit_report(self) -> None:
        from audit_public_corpora import run_public_corpus_audit

        out_path = os.path.join(BENCH_DIR, "public_corpus_audit_results.json")
        run_public_corpus_audit(out_path=out_path)
        self.assertTrue(os.path.isfile(out_path))
        with open(out_path, encoding="utf-8") as f:
            loaded = json.load(f)

        # 1. openai/math ComparatorChallenges (Families 386-391: 15 Dec 19-25 + 31 Dec 31 = 46 total)
        oai = loaded["openai_math"]
        self.assertEqual(oai["comparator_configs_scanned"], 46)
        self.assertEqual(oai["empty_definition_names_count"], 46)
        self.assertEqual(oai["external_oai_import_coupling_count"], 0)
        self.assertEqual(oai["nanoda_disabled_count"], 21)
        self.assertEqual(oai["challenge_metaprogramming_hits"], 35)
        self.assertEqual(oai["challenge_metaprogramming_files_count"], 7)
        self.assertEqual(oai["suspicious_junk_value_hits"], 25)
        self.assertEqual(oai["suspicious_junk_value_files_count"], 7)
        self.assertEqual(oai["max_heartbeats_override_hits"], 1)
        waves = oai["by_release_wave"]
        self.assertEqual(waves["dec19_25_families_386_387"]["scanned"], 15)
        self.assertEqual(waves["dec19_25_families_386_387"]["nanoda_disabled"], 15)
        self.assertEqual(waves["dec31_families_388_391"]["scanned"], 31)
        self.assertEqual(waves["dec31_families_388_391"]["nanoda_disabled"], 6)
        self.assertEqual(waves["dec31_families_388_391"]["challenge_metaprogramming_hits"], 35)
        self.assertEqual(waves["dec31_families_388_391"]["suspicious_junk_value_hits"], 24)

        # 2. formal-math-library/quantum-topology (Golden Library)
        gl = loaded["quantum_topology_golden_library"]
        self.assertTrue(gl["standard_md_fetched"])
        self.assertGreaterEqual(gl["known_faults_rows_parsed"], 1)
        self.assertIn("lean_proof_audit_coverage_map", gl)

        # 3. anthropics/fermats-last-theorem
        flt = loaded["fermats_last_theorem"]
        self.assertTrue(flt["readme_fetched"])
        self.assertGreaterEqual(flt["custom_nanoda_patch_count"], 1)

        # 4. constantterm/gln (18M LOC) & MIT ~drew/gln Dec 31 verification report (6/8 checks passed)
        gln = loaded["constantterm_gln"]
        self.assertGreaterEqual(gln["challenge_lines"], 30000)
        self.assertGreaterEqual(gln["new_file_modify_env_count"], 600)
        self.assertGreaterEqual(gln["classical_epsilon_count"], 50)
        self.assertGreaterEqual(gln["proof_aux_theorem_count"], 3000)
        self.assertGreaterEqual(gln["sorry_in_definitions_lower_bound"], 150)
        self.assertTrue(gln["mit_sutherland_page_fetched"])
        self.assertGreaterEqual(gln["mit_checks_passed"], 6)
        self.assertEqual(gln["mit_checks_total"], 8)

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
