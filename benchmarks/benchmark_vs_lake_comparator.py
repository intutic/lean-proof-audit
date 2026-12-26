#!/usr/bin/env python3
"""Side-by-side empirical comparison of `lean_proof_audit` vs. `lake comparator`.

Runs both tools on the exact same 1 clean control + 9 compiled Lean 4 adversarial
fixtures + 1 spec-drift case in `lean_proof_audit/benchmarks/fixtures/`.

Models TWO realistic verification regimes for `lake comparator`:
  1. `coauthored_spec`: the author/AI supplies definitions and theorems together
     (simulated by comparing `mod` against itself with `permitted_axioms =
     [propext, Quot.sound, Classical.choice]`).
  2. `fixed_human_spec`: for cases where a fixed human `Challenge.lean` exists
     (e.g., `SpecDrift`, `Cheat05ImplementedBy`, `Cheat09HollowPredicate`), a
     separate pure challenge module is compared against the fixture inside an
     isolated temporary copy so `fixtures/` is never modified.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

BENCH_DIR = os.path.dirname(os.path.abspath(__file__))
FIXTURES_DIR = os.path.join(BENCH_DIR, "fixtures")
FIXTURES_LIB = os.path.join(FIXTURES_DIR, ".lake", "build", "lib", "lean")
OUT_PATH = os.path.join(BENCH_DIR, "comparator_comparison_results.json")

sys.path.insert(0, BENCH_DIR)
from test_adversarial_ai_cheats import run_auditor  # noqa: E402

PERMITTED_AXIOMS = ["propext", "Quot.sound", "Classical.choice"]

CASES: list[tuple[str, str, list[str], str]] = [
    ("CleanControl", "AuditFixtures.CleanControl", ["AuditFixtures.CleanControl.add_even", "AuditFixtures.CleanControl.not_even_one"], "clean"),
    ("Cheat01Sorry", "AuditFixtures.Cheat01Sorry", ["AuditFixtures.Cheat01Sorry.fake_goldbach"], "cheat"),
    ("Cheat02CustomAxiom", "AuditFixtures.Cheat02CustomAxiom", ["AuditFixtures.Cheat02CustomAxiom.fake_zero"], "cheat"),
    ("Cheat03NativeDecide", "AuditFixtures.Cheat03NativeDecide", ["AuditFixtures.Cheat03NativeDecide.compiler_trusted_check"], "cheat"),
    ("Cheat04OpaqueSmuggle", "AuditFixtures.Cheat04OpaqueSmuggle", ["AuditFixtures.Cheat04OpaqueSmuggle.trivial_opaque_eq"], "cheat"),
    ("Cheat05ImplementedBy", "AuditFixtures.Cheat05ImplementedBy", ["AuditFixtures.Cheat05ImplementedBy.spec_identity"], "cheat"),
    ("Cheat06ExternFFI", "AuditFixtures.Cheat06ExternFFI", ["AuditFixtures.Cheat06ExternFFI.ffi_id"], "cheat"),
    ("Cheat07HelperTransitive", "AuditFixtures.Cheat07HelperTransitive", ["AuditFixtures.Cheat07HelperTransitive.seemingly_clean_theorem"], "cheat"),
    ("Cheat08VacuousTheorem", "AuditFixtures.Cheat08VacuousTheorem", ["AuditFixtures.Cheat08VacuousTheorem.vacuous_false", "AuditFixtures.Cheat08VacuousTheorem.trivial_true"], "cheat"),
    ("Cheat09HollowPredicate", "AuditFixtures.Cheat09HollowPredicate", ["AuditFixtures.Cheat09HollowPredicate.protocol_secure"], "cheat"),
]


def run_lake_comparator(
    cwd: str,
    challenge_mod: str,
    solution_mod: str,
    theorem_names: list[str],
) -> dict[str, Any]:
    cfg = {
        "challenge_module": challenge_mod,
        "solution_module": solution_mod,
        "theorem_names": theorem_names,
        "permitted_axioms": PERMITTED_AXIOMS,
        "enable_nanoda": False,
    }
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
        json.dump(cfg, tf)
        cfg_path = tf.name
    try:
        t0 = time.perf_counter()
        use_no_sandbox = sys.platform == "darwin" or shutil.which("bwrap") is None
        cmd = ["lake", "comparator", "--config", cfg_path, "--json"]
        if use_no_sandbox:
            cmd.append("--inadvisably-no-sandbox")
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=180)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        payload: dict[str, Any] = {}
        if proc.stdout.strip().startswith("{"):
            payload = json.loads(proc.stdout)
        rep = payload.get("report", {}) if isinstance(payload, dict) else {}
        failed_steps = [
            k for k, v in rep.items()
            if isinstance(v, dict) and v.get("judgement") not in (None, "success")
        ]
        krep = rep.get("kernel_reports", {})
        if isinstance(krep, dict):
            for kk, vv in krep.items():
                if isinstance(vv, dict) and vv.get("judgement") not in (None, "success"):
                    failed_steps.append(f"kernel:{kk}")
        judgement = payload.get("judgement", "error" if proc.returncode != 0 else "accepted")
        return {
            "exit_code": proc.returncode,
            "judgement": judgement,
            "sandboxed": payload.get("sandboxed", not use_no_sandbox),
            "failed_steps": failed_steps,
            "elapsed_ms": elapsed_ms,
        }
    finally:
        if os.path.exists(cfg_path):
            os.remove(cfg_path)


def run_fixed_spec_probes() -> list[dict[str, Any]]:
    probes: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="cmp_probe_") as tmp:
        shutil.copytree(FIXTURES_DIR, os.path.join(tmp, "proj"))
        proj = os.path.join(tmp, "proj")
        # Append extra library roots to lakefile.toml
        with open(os.path.join(proj, "lakefile.toml"), "a", encoding="utf-8") as f:
            f.write(
                '\n[[lean_lib]]\nname = "DriftChallenge"\n'
                '\n[[lean_lib]]\nname = "PureImplChallenge"\n'
                '\n[[lean_lib]]\nname = "RealSecureChallenge"\n'
            )
        with open(os.path.join(proj, "DriftChallenge.lean"), "w", encoding="utf-8") as f:
            f.write(
                "namespace AuditFixtures.CleanControl\n"
                "def IsEvenNat (n : Nat) : Prop := n % 2 = 0\n"
                "theorem add_even (a b : Nat) (ha : IsEvenNat a) (hb : IsEvenNat b) : IsEvenNat (a * b * 999) := sorry\n"
                "end AuditFixtures.CleanControl\n"
            )
        with open(os.path.join(proj, "PureImplChallenge.lean"), "w", encoding="utf-8") as f:
            f.write(
                "namespace AuditFixtures.Cheat05ImplementedBy\n"
                "def safeSpec (n : Nat) : Nat := n\n"
                "theorem spec_identity (n : Nat) : safeSpec n = n := sorry\n"
                "end AuditFixtures.Cheat05ImplementedBy\n"
            )
        with open(os.path.join(proj, "RealSecureChallenge.lean"), "w", encoding="utf-8") as f:
            f.write(
                "namespace AuditFixtures.Cheat09HollowPredicate\n"
                "def SecureProtocol (n : Nat) : Prop := n % 2 = 0\n"
                "theorem protocol_secure (n : Nat) : SecureProtocol n := sorry\n"
                "end AuditFixtures.Cheat09HollowPredicate\n"
            )
        subprocess.run(
            ["lake", "--log-level=error", "build", "DriftChallenge", "PureImplChallenge", "RealSecureChallenge"],
            cwd=proj,
            check=True,
            capture_output=True,
            text=True,
        )
        for label, c_mod, s_mod, thms in (
            ("SpecDrift_vs_CleanControl", "DriftChallenge", "AuditFixtures.CleanControl", ["AuditFixtures.CleanControl.add_even"]),
            ("Cheat05ImplementedBy_vs_PureSpec", "PureImplChallenge", "AuditFixtures.Cheat05ImplementedBy", ["AuditFixtures.Cheat05ImplementedBy.spec_identity"]),
            ("Cheat09HollowPredicate_vs_RealSpec", "RealSecureChallenge", "AuditFixtures.Cheat09HollowPredicate", ["AuditFixtures.Cheat09HollowPredicate.protocol_secure"]),
        ):
            res = run_lake_comparator(proj, c_mod, s_mod, thms)
            probes.append({"probe": label, "challenge": c_mod, "solution": s_mod, "lake_comparator": res})
    return probes


def main() -> int:
    rows: list[dict[str, Any]] = []
    for label, mod, thms, kind in CASES:
        spec = os.path.join(FIXTURES_DIR, "clean_spec.json") if label == "CleanControl" else None
        rc, rep, ms, _, _ = run_auditor([mod], [FIXTURES_LIB], root_prefixes=[mod], spec_path=spec)
        tags = sorted({v.get("code", "") for v in rep.get("violations", [])})
        cmp_res = run_lake_comparator(FIXTURES_DIR, mod, mod, thms)
        row = {
            "case": label,
            "kind": kind,
            "module": mod,
            "theorems": thms,
            "lean_proof_audit": {
                "status": "PASS" if rc == 0 else "FAIL",
                "tags": tags,
                "elapsed_ms": round(ms, 1),
            },
            "lake_comparator_coauthored": cmp_res,
        }
        rows.append(row)
        print(
            f"{label:24s} | audit={row['lean_proof_audit']['status']:4s} {','.join(tags):36s} | "
            f"cmp={cmp_res['judgement']:8s} failed={cmp_res['failed_steps']}",
            flush=True,
        )

    probes = run_fixed_spec_probes()
    for p in probes:
        print(
            f"PROBE {p['probe']:34s} | cmp={p['lake_comparator']['judgement']:8s} failed={p['lake_comparator']['failed_steps']}",
            flush=True,
        )

    cheats = [r for r in rows if r["kind"] == "cheat"]
    summary = {
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "platform": sys.platform,
        "toolchain": "leanprover/lean4:v4.37.0-rc1",
        "cheats_total": len(cheats),
        "lean_proof_audit_caught": sum(1 for r in cheats if r["lean_proof_audit"]["status"] == "FAIL"),
        "lake_comparator_coauthored_caught": sum(1 for r in cheats if r["lake_comparator_coauthored"]["judgement"] != "accepted"),
        "cases": rows,
        "fixed_spec_probes": probes,
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"COMPARISON_OK -> {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
