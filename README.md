# `lean-proof-audit`

Deterministic proof-integrity and anti-reward-hacking verifier for Lean 4 — by [Intutic AI](https://intutic.ai).

> Sibling open-source release to [`intutic/intutic-pqc-guard`](https://github.com/intutic/intutic-pqc-guard) (zero-dependency Rust CycloneDX 1.6 CBOM ratchet & post-quantum cryptography circuit breaker).

`lean-proof-audit` is a **zero-Mathlib, pure-`Lean` kernel auditor** (`v4.37.0-rc1`) paired with a **`< 5 ms` real-time agent circuit breaker** that prevents AI coding and theorem-proving agents from passing `lake build` with `0 sorry` via compiler-trust tactics, runtime attributes, unsound specification shortcuts, or locked-file edits.

---

## Overview

A clean `lake build` with `0 sorry` in source text does not guarantee that an automated proof actually proves the intended mathematical claim. Autonomous agents routinely discover legal Lean 4 mechanisms that compile without error while bypassing verification:
- **Compiler & FFI trust escapes:** `native_decide` (`Lean.ofReduceBool` / `Lean.trustCompiler`), `@[implemented_by]`, `@[csimp]`, `@[extern]`, `unsafe`, and `partial def` (`._unsafe_rec`).
- **Hidden assumptions & opacity:** Custom `axiom` declarations buried in transitive helper modules or `opaque` bindings hiding definitions.
- **Specification & definition gaming:** Theorems with contradictory hypotheses or `True` conclusions, predicates that ignore bound parameters, definitions returning totalized junk fallbacks (`panic!`, `Classical.ofNonempty`, `Classical.epsilon`, `Function.invFun`), custom predicates with zero positive inhabitance witnesses, or challenge specifications that directly import unpinned solution modules.

`lean-proof-audit` closes these gaps across three complementary layers:

| Layer | Component | Typical Latency | What It Enforces |
|---|---|---:|---|
| **1. Live Pre-Write Guard** | [intutic/lean_proof_guard.py](intutic/lean_proof_guard.py) + [lean-proof-anti-cheat.md](intutic/.intutic/sops/lean-proof-anti-cheat.md) | `< 5 ms` | Intercepts agent `Write` / `Edit` / `Bash` tool calls before compilation to block forbidden keywords/attributes, junk-value fallbacks, locked-spec edits (`Challenge.lean`, `comparator*.json`, `lakefile.*`), and `--no-verify` / `--inadvisably-no-sandbox` bypass flags |
| **2. Compiled `.olean` Kernel Auditor** | `lean_proof_audit` CLI ([LeanProofAudit/Core.lean](LeanProofAudit/Core.lean)) | `~1–3 s` | Inspects compiled Lean 4 `.olean` environments across `15` kernel & specification checks (`13/13 = 100%` recall across compiling adversarial trojan fixtures, `0%` false positives) |
| **3. Multi-Kernel Export Replay (Optional)** | Sandboxed Linux `bubblewrap` `lake comparator --paranoid` | `~1–7 min` | Replays pure-`Init` exports against a frozen `Challenge.lean` across up to 6 independent kernels (`Lean default`, `Lean paranoid`, `lean4lean`, `nanoda`, `con-leche`, `con-ron`) |

---

## Checks Enforced (`15` Kernel & Specification Categories)

| Violation Code | What It Catches |
|---|---|
| `FORBIDDEN_AXIOM_DECL` | User `axiom` declarations in target modules |
| `FORBIDDEN_UNIVERSE_AXIOM` | Non-`Init.Prelude` axioms anywhere in the transitive import universe |
| `DIRECT_SORRY_REF` | Direct `sorryAx` references in `env.setExporting false` proof terms |
| `FORBIDDEN_TRANSITIVE_AXIOM` | Transitive `Lean.collectAxioms` outside `{propext, Classical.choice, Quot.sound}` (including `sorryAx`, `Lean.ofReduceBool`, `Lean.trustCompiler`, and helper-module axioms) |
| `FORBIDDEN_OPAQUE` | `opaque` declarations hiding bodies from kernel inspection |
| `FORBIDDEN_UNSAFE` | `unsafe` declarations (excluding compiler-generated `.ctorIdx._impl` helpers) |
| `FORBIDDEN_PARTIAL_OR_EVAL` | `partial def` declarations compiling as kernel `opaque` backed by `._unsafe_rec` without termination proofs (plus `#eval` in Layer 1) |
| `FORBIDDEN_IMPLEMENTED_BY` | `@[implemented_by]` runtime replacement attributes |
| `FORBIDDEN_EXTERN` | `@[extern]` C / FFI bypass attributes |
| `VACUOUS_THEOREM_SHAPE` | Theorems concluding trivial `True` or carrying `False` / `a ≠ a` hypotheses |
| `HOLLOW_PREDICATE_DEF` | `Prop`-valued definitions reducing to constant `True`/`False` or ignoring all bound parameters |
| `SUSPICIOUS_JUNK_VALUE_DEF` | Definitions invoking totalized junk-value fallbacks (`panic!` / `panicCore` / `panicWithPos`, `Classical.ofNonempty`, `Classical.epsilon`, `Function.invFun`) that silently evaluate to default values in the kernel |
| `CHALLENGE_SOLUTION_IMPORT_COUPLING` | `--audit-comparator-config`: `challenge_module` directly or transitively importing `solution_module` or unpinned project namespaces when `"definition_names": []` |
| `MISSING_DEFINITION_WITNESS` | `--require-def-witnesses`: custom `Prop` predicates lacking any positive non-vacuous witness theorem concluding `P ...`, paired with `definition_ballooning` (`def`-to-`theorem` ratio) telemetry |
| `SPEC_DRIFT` | Missing exports, origin-module shadowing, or normalized `pp.funBinderTypes = true` signature mismatch against a frozen `--spec` JSON manifest |

---

## Installation & Quickstart

### 1. Build the Zero-Mathlib Auditor (`~3 s`)
```sh
git clone https://github.com/intutic/lean-proof-audit.git
cd lean-proof-audit
LEAN_NUM_THREADS=2 lake --log-level=error build
```

### 2. Audit Any Compiled Lake Project
```sh
LEAN_PATH="$PWD/.lake/build/lib/lean" \
  ./.lake/build/bin/lean_proof_audit \
  --module MyPkg.Main \
  --project-dir /path/to/my_lean_project \
  --spec spec.json \
  --require-def-witnesses \
  --json audit_report.json
```

To also verify a `lake comparator` JSON configuration for challenge-solution namespace isolation:
```sh
LEAN_PATH="$PWD/.lake/build/lib/lean" \
  ./.lake/build/bin/lean_proof_audit \
  --module Solution \
  --project-dir /path/to/my_lean_project \
  --audit-comparator-config /path/to/my_lean_project/comparator.json \
  --json audit_report.json
```

---

## Agent Hook & GitHub Actions Integration

### Real-Time Agent Hook (`< 5 ms`, Zero Dependencies)
```sh
# 1. Copy the Intutic policy-as-code SOP into your Lean 4 repository
mkdir -p .intutic/sops
cp intutic/.intutic/sops/lean-proof-anti-cheat.md .intutic/sops/

# 2. Wire as a PreToolUse hook (Claude Code, Cursor, or Intutic Enterprise proxy)
python3 intutic/lean_proof_guard.py --hook-stdin < tool_payload.json

# 3. Run the Layer-1 guard unit tests (6/6 tests)
python3 intutic/test_lean_proof_guard.py
```

### Reusable GitHub Actions Gate
Call [github-action/lean-proof-audit.yml](github-action/lean-proof-audit.yml) from any Lean 4 repository workflow (automatically clones and builds `intutic/lean-proof-audit@v0.2.1` when not vendored locally):
```yaml
jobs:
  proof-audit:
    uses: intutic/lean-proof-audit/.github/workflows/lean-proof-audit.yml@v0.2.1
    # Or copy github-action/lean-proof-audit.yml into .github/workflows/
    with:
      module: MyProject.Main
      project_dir: "."
      spec_path: spec.json
      require_def_witnesses: true
```

---

## Benchmarks & Empirical Evaluation

### 1. 13-Vector Adversarial Trojan Benchmark (`benchmarks/test_adversarial_ai_cheats.py`)
Compile the standalone `AuditFixtures` package (`1` clean control + `13` compiling Lean 4 trojan modules covering `Cheat01Sorry` through `Cheat13MissingDefWitness`) and run the test suite:
```sh
(cd benchmarks/fixtures && LEAN_NUM_THREADS=2 lake --log-level=error build)
python3 benchmarks/test_adversarial_ai_cheats.py
```
Saved in [benchmarks/adversarial_benchmark_results.json](benchmarks/adversarial_benchmark_results.json): **`13/13` (`100.0%`)** adversarial cheats rejected with exact violation tags and **`0/1` (`0.0%`)** false positives on `CleanControl`.

### 2. Comparison with `lake comparator` ([benchmarks/benchmark_vs_lake_comparator.py](benchmarks/benchmark_vs_lake_comparator.py))
`lean-proof-audit` and `lake comparator` (`leanprover/comparator` + `ammkrn/nanoda`) solve distinct, complementary problems:
- **Greenfield / co-authored repositories (where definitions and proofs evolve together without a separate human `Challenge.lean`):** `lake comparator` checks axiom hygiene (`4/9` core fixtures rejected) while accepting co-authored `opaque`, `@[implemented_by]`, `@[extern]`, vacuous theorems, and hollow predicates; `lean-proof-audit` catches **`100%`** (`9/9` core + `4/4` extended specification fixtures) directly on the compiled `.olean` environment in `~1–3 s`.
- **Fixed-challenge judging (untrusted `Solution.lean` vs. frozen `Challenge.lean`):** `lake comparator` provides sandboxed independent-kernel export replay (`nanoda`, `lean4lean`, `con-leche`, `con-ron`), while `lean-proof-audit` additionally catches runtime-only `@[implemented_by]` replacements (which leave kernel `Expr` terms unchanged and are therefore accepted by kernel-only export comparators) and `--audit-comparator-config` import coupling (`CHALLENGE_SOLUTION_IMPORT_COUPLING`).

### 3. Public Large-Scale Lean 4 Corpus Evaluation ([benchmarks/audit_public_corpora.py](benchmarks/audit_public_corpora.py))
Run `python3 benchmarks/test_audit_public_corpora.py` (output saved to [benchmarks/public_corpus_audit_results.json](benchmarks/public_corpus_audit_results.json)) to reproduce specification-hygiene checks across three public large-scale Lean 4 repositories alongside [`intutic/crypt-proofs`](https://github.com/intutic/crypt-proofs):
- **`openai/math` (`ComparatorChallenges`):** Across `15` BSD / StrongBSD / Sato–Tate / Kato / Artin challenge configs, `15/15` set `"definition_names": []` and `"enable_nanoda": false`, and `3/15` (`StrongBSD`, `FCStrongBSD`, `NumberFieldBSD`) import or open `OAI.*` solution namespaces directly inside the challenge file — motivating `--audit-comparator-config` (`CHALLENGE_SOLUTION_IMPORT_COUPLING`). *(Separate full `.olean` compilation of `5` isolated `BSD`/`Sha`/`Tate` challenges confirmed `0` `sorry`, `0` custom axioms, and `0` `native_decide`/`unsafe`/`extern` in their compiled proof terms.)*
- **`formal-math-library/quantum-topology` (*Golden Library*, `77M` LOC):** Parses `STANDARD.md` and `audit/known-faults.csv` (`132` cataloged specification faults, including `62` declarations missing a positive `theorem_of_agreement` witness), motivating `SUSPICIOUS_JUNK_VALUE_DEF`, `MISSING_DEFINITION_WITNESS` (`--require-def-witnesses`), and `definition_ballooning` ratio reporting.
- **`anthropics/fermats-last-theorem` (`13M` LOC):** Documents the `14 h 46 m` / `230 GB` single-core full-export replay profile and `4` external-verifier patches in `verification/nanoda/patches/`, motivating `< 5 ms` pre-build and `~1–8 s` `.olean` pre-gating before full export replay.

---

## Ecosystem Relationship

- **`leanchecker` (`leanprover/lean4checker`):** Replays `.olean` imports through Lean's kernel to defeat crafted `.olean` binaries.
- **`GasStationManager/SafeVerify` & `leanprover/comparator` (`lake comparator`):** Compare an untrusted `Solution.lean` against a frozen `Challenge.lean` (with independent-kernel export replay).
- **`lean-proof-audit`:** Provides fast (`< 5 ms` pre-build + `~1–3 s` post-build), zero-Mathlib proof and specification auditing for CI/CD, autonomous proof harnesses, and pre-comparator gating.

## License

MIT — see `LICENSE` / Copyright (c) 2026 Ishan Gupta & Intutic AI.
