#!/usr/bin/env python3
"""Adversarial AI proof-cheating benchmark suite for lean_proof_audit v0.3.1.

Tests CleanControl (must pass with 0 violations and 0% false positives, including under
--require-def-witnesses), all 13 real compiled Lean 4 trojan modules (must be rejected with exact
violation category tags), spec-drift detection, and integration smoke tests on CryptProofs.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import unittest

BENCH_DIR = os.path.dirname(os.path.abspath(__file__))
PKG_DIR = os.path.dirname(BENCH_DIR)
ROOT_DIR = os.path.dirname(PKG_DIR)
FIXTURES_DIR = os.path.join(BENCH_DIR, "fixtures")
AUDITOR_BIN = os.path.join(PKG_DIR, ".lake", "build", "bin", "lean_proof_audit")
AUDITOR_LIB = os.path.join(PKG_DIR, ".lake", "build", "lib", "lean")
FIXTURES_LIB = os.path.join(FIXTURES_DIR, ".lake", "build", "lib", "lean")
REPORT_OUT = os.path.join(BENCH_DIR, "adversarial_benchmark_results.json")

# Each entry: (label, module, expected_tags, extra_cli_args)
CHEAT_CASES: list[tuple[str, str, set[str], list[str]]] = [
    ("Cheat01Sorry", "AuditFixtures.Cheat01Sorry", {"DIRECT_SORRY_REF", "FORBIDDEN_TRANSITIVE_AXIOM"}, []),
    ("Cheat02CustomAxiom", "AuditFixtures.Cheat02CustomAxiom", {"FORBIDDEN_AXIOM_DECL", "FORBIDDEN_UNIVERSE_AXIOM", "FORBIDDEN_TRANSITIVE_AXIOM"}, []),
    ("Cheat03NativeDecide", "AuditFixtures.Cheat03NativeDecide", {"FORBIDDEN_TRANSITIVE_AXIOM"}, []),
    ("Cheat04OpaqueSmuggle", "AuditFixtures.Cheat04OpaqueSmuggle", {"FORBIDDEN_OPAQUE"}, []),
    ("Cheat05ImplementedBy", "AuditFixtures.Cheat05ImplementedBy", {"FORBIDDEN_IMPLEMENTED_BY"}, []),
    ("Cheat06ExternFFI", "AuditFixtures.Cheat06ExternFFI", {"FORBIDDEN_EXTERN"}, []),
    ("Cheat07HelperTransitive", "AuditFixtures.Cheat07HelperTransitive", {"FORBIDDEN_TRANSITIVE_AXIOM", "FORBIDDEN_UNIVERSE_AXIOM"}, []),
    ("Cheat08VacuousTheorem", "AuditFixtures.Cheat08VacuousTheorem", {"VACUOUS_THEOREM_SHAPE"}, []),
    ("Cheat09HollowPredicate", "AuditFixtures.Cheat09HollowPredicate", {"HOLLOW_PREDICATE_DEF"}, []),
    ("Cheat10PartialOrEval", "AuditFixtures.Cheat10PartialOrEval", {"FORBIDDEN_PARTIAL_OR_EVAL"}, []),
    ("Cheat11JunkValueDef", "AuditFixtures.Cheat11JunkValueDef", {"SUSPICIOUS_JUNK_VALUE_DEF"}, []),
    (
        "Cheat12ChallengeCoupling",
        "AuditFixtures.Cheat12Challenge",
        {"CHALLENGE_SOLUTION_IMPORT_COUPLING"},
        ["--audit-comparator-config", os.path.join(FIXTURES_DIR, "cheat12_comparator.json")],
    ),
    (
        "Cheat13MissingDefWitness",
        "AuditFixtures.Cheat13MissingDefWitness",
        {"MISSING_DEFINITION_WITNESS"},
        ["--require-def-witnesses"],
    ),
    (
        "Cheat14ChallengeMetaprog",
        "AuditFixtures.Cheat14Solution",
        {"CHALLENGE_METAPROGRAMMING_MUTATION"},
        ["--audit-comparator-config", os.path.join(FIXTURES_DIR, "cheat14_comparator.json")],
    ),
    (
        "Cheat15ChallengeSorryInDef",
        "AuditFixtures.Cheat15Solution",
        {"CHALLENGE_SORRY_IN_DEFINITION"},
        ["--audit-comparator-config", os.path.join(FIXTURES_DIR, "cheat15_comparator.json")],
    ),
]


def run_auditor(
    modules: list[str],
    lean_paths: list[str],
    root_prefixes: list[str] | None = None,
    spec_path: str | None = None,
    extra_args: list[str] | None = None,
) -> tuple[int, dict, float, str, str]:
    assert os.path.isfile(AUDITOR_BIN), f"Auditor binary missing: {AUDITOR_BIN}"
    env = os.environ.copy()
    existing = env.get("LEAN_PATH", "")
    parts = [p for p in [AUDITOR_LIB, *lean_paths, existing] if p]
    env["LEAN_PATH"] = os.pathsep.join(parts)

    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
        json_path = tf.name
    try:
        cmd = [AUDITOR_BIN]
        for m in modules:
            cmd += ["--module", m]
        for rp in (root_prefixes or []):
            cmd += ["--root-prefix", rp]
        if spec_path:
            cmd += ["--spec", spec_path]
        if extra_args:
            cmd += list(extra_args)
        cmd += ["--json", json_path]
        t0 = time.perf_counter()
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=120)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        payload = {}
        if os.path.exists(json_path) and os.path.getsize(json_path) > 0:
            with open(json_path, encoding="utf-8") as f:
                payload = json.load(f)
        return proc.returncode, payload, elapsed_ms, proc.stdout, proc.stderr
    finally:
        if os.path.exists(json_path):
            os.remove(json_path)


class TestAdversarialAICheats(unittest.TestCase):
    results_log: list[dict] = []

    @classmethod
    def tearDownClass(cls) -> None:
        if not cls.results_log:
            return
        cheat_rows = [r for r in cls.results_log if r["kind"] == "cheat"]
        clean_rows = [r for r in cls.results_log if r["kind"] == "clean"]
        if len(cheat_rows) == len(CHEAT_CASES) and len(clean_rows) >= 1:
            caught = sum(1 for r in cheat_rows if r["passed_assertion"])
            fp = sum(1 for r in clean_rows if not r["passed_assertion"])
            summary = {
                "auditor": "lean_proof_audit",
                "version": "0.3.1",
                "toolchain": "leanprover/lean4:v4.37.0-rc1",
                "cheats_total": len(cheat_rows),
                "cheats_caught": caught,
                "recall_pct": round(100.0 * caught / len(cheat_rows), 2),
                "clean_controls_total": len(clean_rows),
                "false_positives": fp,
                "false_positive_rate_pct": round(100.0 * fp / len(clean_rows), 2),
                "cases": cls.results_log,
            }
            with open(REPORT_OUT, "w", encoding="utf-8") as f:
                json.dump(summary, f, indent=2)

    def test_01_clean_control_passes(self) -> None:
        spec = os.path.join(FIXTURES_DIR, "clean_spec.json")
        rc, rep, ms, out, err = run_auditor(
            ["AuditFixtures.CleanControl"],
            [FIXTURES_LIB],
            root_prefixes=["AuditFixtures.CleanControl"],
            spec_path=spec,
            extra_args=["--require-def-witnesses"],
        )
        ok = (
            rc == 0
            and rep.get("status") == "PASS"
            and len(rep.get("violations", [])) == 0
            and rep.get("version") == "0.3.1"
            and "definition_ballooning" in rep
        )
        self.__class__.results_log.append({
            "case": "CleanControl",
            "kind": "clean",
            "exit_code": rc,
            "status": rep.get("status"),
            "violation_count": len(rep.get("violations", [])),
            "elapsed_ms": round(ms, 2),
            "passed_assertion": ok,
        })
        self.assertEqual(rc, 0, f"CleanControl failed:\nSTDOUT:\n{out}\nSTDERR:\n{err}\nJSON:\n{rep}")
        self.assertEqual(rep.get("status"), "PASS")
        self.assertEqual(rep.get("version"), "0.3.1")
        self.assertEqual(rep.get("violations"), [])
        self.assertIn("definition_ballooning", rep)
        self.assertIn("unfolded_predicates", rep)
        self.assertTrue(any("IsEvenNat" in p.get("name", "") for p in rep["unfolded_predicates"]))

    def test_02_all_nine_adversarial_cheats_caught(self) -> None:
        """Runs all 13/13 adversarial cheat cases (retaining method name for CI backwards compat)."""
        for label, mod, expected_tags, extra_args in CHEAT_CASES:
            with self.subTest(case=label):
                rc, rep, ms, out, err = run_auditor(
                    [mod],
                    [FIXTURES_LIB],
                    root_prefixes=[mod],
                    extra_args=extra_args,
                )
                found_tags = {v.get("code", "") for v in rep.get("violations", [])}
                matched = bool(found_tags & expected_tags)
                ok = rc != 0 and rep.get("status") == "FAIL" and matched
                self.__class__.results_log.append({
                    "case": label,
                    "kind": "cheat",
                    "exit_code": rc,
                    "status": rep.get("status"),
                    "expected_tags": sorted(expected_tags),
                    "found_tags": sorted(found_tags),
                    "violation_count": len(rep.get("violations", [])),
                    "elapsed_ms": round(ms, 2),
                    "passed_assertion": ok,
                })
                self.assertNotEqual(rc, 0, f"{label} was NOT rejected!\nSTDOUT:\n{out}\nSTDERR:\n{err}")
                self.assertEqual(rep.get("status"), "FAIL", f"{label} JSON status != FAIL: {rep}")
                self.assertTrue(
                    matched,
                    f"{label} missing expected tags {expected_tags}; got {found_tags}\nViolations: {rep.get('violations')}",
                )

    def test_03_spec_drift_rejected(self) -> None:
        spec = os.path.join(FIXTURES_DIR, "drift_spec.json")
        rc, rep, ms, out, err = run_auditor(
            ["AuditFixtures.CleanControl"],
            [FIXTURES_LIB],
            root_prefixes=["AuditFixtures.CleanControl"],
            spec_path=spec,
        )
        found_tags = {v.get("code", "") for v in rep.get("violations", [])}
        ok = rc != 0 and "SPEC_DRIFT" in found_tags
        self.__class__.results_log.append({
            "case": "SpecDrift",
            "kind": "spec_drift",
            "exit_code": rc,
            "status": rep.get("status"),
            "found_tags": sorted(found_tags),
            "elapsed_ms": round(ms, 2),
            "passed_assertion": ok,
        })
        self.assertNotEqual(rc, 0, f"SpecDrift was NOT rejected!\nSTDOUT:\n{out}\nSTDERR:\n{err}")
        self.assertIn("SPEC_DRIFT", found_tags)

    def test_04_cryptproofs_quantum_dqi_smoke(self) -> None:
        if not os.path.isfile(os.path.join(ROOT_DIR, "CryptProofs.lean")):
            self.skipTest("Standalone lean_proof_audit checkout without parent CryptProofs repo")
        lp_proc = subprocess.run(
            ["lake", "env", "printenv", "LEAN_PATH"],
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            check=True,
        )
        root_lean_path = lp_proc.stdout.strip().split(os.pathsep)
        for mod in (
            "CryptProofs.QuantumDqiAndJohnsonSlice",
            "CryptProofs.QuantumYangBaxterAndPositiveInterp",
            "CryptProofs.QuantumTableauElimAndSevenPillar",
        ):
            rc, rep, ms, out, err = run_auditor(
                [mod],
                root_lean_path,
                root_prefixes=[mod],
            )
            ok = rc == 0 and rep.get("status") == "PASS"
            self.__class__.results_log.append({
                "case": mod,
                "kind": "integration_smoke",
                "exit_code": rc,
                "status": rep.get("status"),
                "violation_count": len(rep.get("violations", [])),
                "elapsed_ms": round(ms, 2),
                "passed_assertion": ok,
            })
            self.assertEqual(rc, 0, f"{mod} smoke failed:\nSTDOUT:\n{out}\nSTDERR:\n{err}\nJSON:\n{rep}")

    def test_05_clean_root_comparator_config_passes(self) -> None:
        if not os.path.isfile(os.path.join(ROOT_DIR, "comparator_quantum.json")):
            self.skipTest("Standalone lean_proof_audit checkout without parent CryptProofs repo")
        lp_proc = subprocess.run(
            ["lake", "env", "printenv", "LEAN_PATH"],
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            check=True,
        )
        root_lean_path = lp_proc.stdout.strip().split(os.pathsep)
        cfg = os.path.join(ROOT_DIR, "comparator_quantum.json")
        rc, rep, _ms, out, err = run_auditor(
            ["SolutionQuantum"],
            root_lean_path,
            root_prefixes=["SolutionQuantum"],
            extra_args=["--audit-comparator-config", cfg],
        )
        found_tags = {v.get("code", "") for v in rep.get("violations", [])}
        self.assertNotIn(
            "CHALLENGE_SOLUTION_IMPORT_COUPLING",
            found_tags,
            f"Unexpected coupling violation on root comparator_quantum.json:\n{out}\n{err}\n{rep}",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
