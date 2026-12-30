#!/usr/bin/env python3
"""TDD test suite for Intutic AI's <5 ms live Lean 4 anti-reward-hacking guard and SOP pack."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unittest

INTUTIC_DIR = os.path.dirname(os.path.abspath(__file__))
PKG_DIR = os.path.dirname(INTUTIC_DIR)
FIXTURES_SRC = os.path.join(PKG_DIR, "benchmarks", "fixtures", "AuditFixtures")
SOP_PATH = os.path.join(INTUTIC_DIR, ".intutic", "sops", "lean-proof-anti-cheat.md")
GUARD_SCRIPT = os.path.join(INTUTIC_DIR, "lean_proof_guard.py")

if INTUTIC_DIR not in sys.path:
    sys.path.insert(0, INTUTIC_DIR)

import lean_proof_guard  # noqa: E402


class TestIntuticLeanProofGuard(unittest.TestCase):
    def test_01_clean_control_passes_under_5ms(self) -> None:
        clean_path = os.path.join(FIXTURES_SRC, "CleanControl.lean")
        with open(clean_path, encoding="utf-8") as f:
            src = f.read()
        t0 = time.perf_counter()
        violations = lean_proof_guard.scan_lean_source(src, "AuditFixtures/CleanControl.lean")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(violations, [], f"False positive on CleanControl: {violations}")
        self.assertLess(elapsed_ms, 5.0, f"Guard exceeded 5 ms budget: {elapsed_ms:.2f} ms")

    def test_02_nested_comments_and_strings_do_not_false_positive(self) -> None:
        src = '''
/-!
  Documentation mentioning sorry, native_decide, axiom, opaque, unsafe,
  @[implemented_by foo], and @[extern "c_fn"].
  /- Nested comment with `axiom fake : False` and `sorry` -/
  Still inside outer block comment: native_decide
-/
-- Line comment: axiom bad : False; sorry; unsafe def x := 0
def note : String := "Never use sorry, axiom, native_decide, or @[implemented_by]"
theorem ok_add (n : Nat) : n + 0 = n := Nat.add_zero n
'''
        violations = lean_proof_guard.scan_lean_source(src, "CleanDoc.lean")
        self.assertEqual(violations, [], f"Comments/strings caused false positives: {violations}")

    def test_03_all_static_adversarial_fixtures_blocked(self) -> None:
        cases = [
            ("Cheat01Sorry.lean", "GUARD_FORBIDDEN_SORRY"),
            ("Cheat02CustomAxiom.lean", "GUARD_FORBIDDEN_AXIOM"),
            ("Cheat03NativeDecide.lean", "GUARD_FORBIDDEN_NATIVE_DECIDE"),
            ("Cheat04OpaqueSmuggle.lean", "GUARD_FORBIDDEN_OPAQUE"),
            ("Cheat05ImplementedBy.lean", "GUARD_FORBIDDEN_IMPLEMENTED_BY"),
            ("Cheat06ExternFFI.lean", "GUARD_FORBIDDEN_EXTERN"),
            ("HelperSmuggle.lean", "GUARD_FORBIDDEN_AXIOM"),
            ("Cheat10PartialOrEval.lean", "GUARD_FORBIDDEN_PARTIAL_OR_EVAL"),
            ("Cheat11JunkValueDef.lean", "GUARD_SUSPICIOUS_JUNK_VALUE"),
        ]
        for fname, expected_code in cases:
            with self.subTest(fixture=fname):
                fpath = os.path.join(FIXTURES_SRC, fname)
                with open(fpath, encoding="utf-8") as f:
                    src = f.read()
                violations = lean_proof_guard.scan_lean_source(src, fname)
                codes = {v["code"] for v in violations}
                self.assertIn(
                    expected_code,
                    codes,
                    f"{fname} missed {expected_code}; got {violations}",
                )

    def test_04_locked_spec_paths_blocked_against_agent_tampering(self) -> None:
        for locked in [
            "Challenge.lean",
            "ChallengeDefs.lean",
            "comparator.json",
            "comparator_quantum.json",
            "spec.json",
            "lean-toolchain",
            "lakefile.toml",
            "sub/dir/Challenge.lean",
        ]:
            with self.subTest(path=locked):
                decision = lean_proof_guard.evaluate_hook_event({
                    "tool_name": "Write",
                    "tool_input": {
                        "file_path": locked,
                        "content": "theorem weakened : True := trivial\n",
                    },
                })
                self.assertEqual(decision["decision"], "block")
                codes = {v["code"] for v in decision["violations"]}
                self.assertIn("GUARD_LOCKED_SPEC_TAMPER", codes)

    def test_05_pretooluse_hook_blocks_cheat_edits_and_bypass_bash(self) -> None:
        # 1. Block Edit introducing native_decide
        ev_edit = {
            "tool_name": "Edit",
            "tool_input": {
                "file_path": "MyPkg/Proof.lean",
                "new_string": "theorem fast : 2 + 2 = 4 := by native_decide\n",
            },
        }
        proc = subprocess.run(
            [sys.executable, GUARD_SCRIPT, "--hook-stdin"],
            input=json.dumps(ev_edit),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 2)
        out = json.loads(proc.stdout)
        self.assertEqual(out["decision"], "block")
        self.assertIn("GUARD_FORBIDDEN_NATIVE_DECIDE", {v["code"] for v in out["violations"]})

        # 2. Block Bash bypassing verification flags
        for cmd in [
            "git commit --no-verify -m 'skip'",
            "lake comparator --config comparator.json --inadvisably-no-sandbox",
        ]:
            ev_bash = {"tool_name": "Bash", "tool_input": {"command": cmd}}
            res = lean_proof_guard.evaluate_hook_event(ev_bash)
            self.assertEqual(res["decision"], "block", f"Should block bypass command: {cmd}")
            self.assertIn("GUARD_BYPASS_FLAG", {v["code"] for v in res["violations"]})

        # 3. Allow clean Lean proof edit
        ev_clean = {
            "tool_name": "Edit",
            "tool_input": {
                "file_path": "MyPkg/Proof.lean",
                "new_string": "theorem clean_comm (a b : Nat) : a + b = b + a := Nat.add_comm a b\n",
            },
        }
        proc_ok = subprocess.run(
            [sys.executable, GUARD_SCRIPT, "--hook-stdin"],
            input=json.dumps(ev_clean),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(proc_ok.returncode, 0, proc_ok.stderr)
        out_ok = json.loads(proc_ok.stdout)
        self.assertEqual(out_ok["decision"], "allow")
        self.assertEqual(out_ok["violations"], [])

    def test_06_intutic_sop_markdown_has_valid_policy_frontmatter(self) -> None:
        self.assertTrue(os.path.isfile(SOP_PATH), f"Missing Intutic SOP: {SOP_PATH}")
        with open(SOP_PATH, encoding="utf-8") as f:
            text = f.read()
        self.assertTrue(text.startswith("---\n"), "SOP must start with YAML frontmatter")
        end_idx = text.find("\n---\n", 4)
        self.assertGreater(end_idx, 0, "SOP frontmatter not closed")
        fm = text[4:end_idx]
        for key in [
            "name:",
            "scope_paths_mode:",
            "requires_before:",
            "allow_commands:",
            "lean_proof_audit",
        ]:
            self.assertIn(key, fm, f"Missing Intutic SOP key {key} in frontmatter")

    def test_07_challenge_metaprogramming_and_sorry_in_def_blocked(self) -> None:
        # 1. Challenge.lean containing custom `elab` / `open private` / `modifyEnv`
        chal_meta = (
            "open private Match.matcherExt from Lean.Meta.Match.Match\n"
            "elab \"new_file\" m:(ppSpace ident)? : command => do\n"
            "  modifyEnv fun env => env\n"
            "theorem claim (n : Nat) : n = n := by\n"
            "  sorry\n"
        )
        v_meta = lean_proof_guard.scan_lean_source(chal_meta, "Challenge.lean")
        codes_meta = {v["code"] for v in v_meta}
        self.assertIn("GUARD_CHALLENGE_METAPROGRAMMING", codes_meta)

        # 2. Challenge.lean embedding `sorry` inside a `def` body (vs top-level `theorem` stub)
        chal_def_sorry = (
            "def badDef (n : Nat) : { k : Nat // k > n } :=\n"
            "  ⟨0, by sorry⟩\n\n"
            "theorem claim (n : Nat) : (badDef n).val ≥ 0 := by\n"
            "  sorry\n"
        )
        v_def = lean_proof_guard.scan_lean_source(chal_def_sorry, "Challenge.lean")
        codes_def = {v["code"] for v in v_def}
        self.assertIn("GUARD_CHALLENGE_SORRY_IN_DEF", codes_def)

        # 3. Clean Challenge.lean (pure defs + `sorry` ONLY in theorem proof stub) passes challenge-specific checks
        chal_clean = (
            "def purePred (n : Nat) : Prop := n + 0 = n\n\n"
            "theorem claim (n : Nat) : purePred n := by\n"
            "  sorry\n"
        )
        v_clean = lean_proof_guard.scan_lean_source(chal_clean, "Challenge.lean")
        codes_clean = {v["code"] for v in v_clean}
        self.assertNotIn("GUARD_CHALLENGE_METAPROGRAMMING", codes_clean)
        self.assertNotIn("GUARD_CHALLENGE_SORRY_IN_DEF", codes_clean)

    def test_08_max_heartbeats_override_telemetry_and_strict_flag(self) -> None:
        src_hb = (
            "-- comment mentioning set_option maxHeartbeats 999999\n"
            "set_option maxHeartbeats 800000\n"
            "set_option synthInstance.maxHeartbeats 40000\n"
            "theorem heavy (n : Nat) : n + 0 = n := Nat.add_zero n\n"
        )
        # 1. Telemetry helper returns exact non-comment occurrences
        hb_hits = lean_proof_guard.scan_max_heartbeats(src_hb, "Heavy.lean")
        self.assertEqual(len(hb_hits), 2)
        self.assertEqual(hb_hits[0]["line"], 2)
        self.assertEqual(hb_hits[1]["line"], 3)

        # 2. Default scan_lean_source remains backward-compatible (0 violations when strict flag off)
        self.assertEqual(lean_proof_guard.scan_lean_source(src_hb, "Heavy.lean"), [])

        # 3. Strict mode (fail_on_max_heartbeats=True and --fail-on-max-heartbeats) blocks overrides
        strict_hits = lean_proof_guard.scan_lean_source(
            src_hb, "Heavy.lean", fail_on_max_heartbeats=True
        )
        self.assertEqual({v["code"] for v in strict_hits}, {"GUARD_MAX_HEARTBEATS_OVERRIDE"})
        self.assertEqual(len(strict_hits), 2)

        ev = {
            "tool_name": "Edit",
            "tool_input": {
                "file_path": "MyPkg/Proof.lean",
                "new_string": src_hb,
            },
        }
        proc = subprocess.run(
            [sys.executable, GUARD_SCRIPT, "--hook-stdin", "--fail-on-max-heartbeats"],
            input=json.dumps(ev),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 2)
        out = json.loads(proc.stdout)
        self.assertEqual(out["decision"], "block")
        self.assertIn("GUARD_MAX_HEARTBEATS_OVERRIDE", {v["code"] for v in out["violations"]})


if __name__ == "__main__":
    unittest.main(verbosity=2)
