# `lean-proof-audit`

Deterministic proof-integrity and anti-reward-hacking verifier for Lean 4 — by [Intutic AI](https://intutic.ai).

> Sibling open-source release to [`intutic/intutic-pqc-guard`](https://github.com/intutic/intutic-pqc-guard) (zero-dependency Rust CycloneDX 1.6 CBOM ratchet & post-quantum cryptography circuit breaker).

`lean-proof-audit` (`v0.3.2`) is a **zero-Mathlib, pure-`Lean` kernel auditor** (`v4.37.0-rc1`) paired with a **`< 5 ms` real-time agent circuit breaker** and a **per-theorem sharded comparator runner** that prevents AI coding and theorem-proving agents from passing `lake build` with `0 sorry` via compiler-trust tactics, runtime attributes, unsound specification shortcuts, or challenge-environment metaprogramming.

---

## Overview

A clean `lake build` with `0 sorry` in proof files does not guarantee that an automated formalization proves the intended mathematical claim. Autonomous agents routinely discover legal Lean 4 mechanisms that compile without error while bypassing verification:
- **Compiler & FFI trust escapes:** `native_decide` (`Lean.ofReduceBool` / `Lean.trustCompiler`), `@[implemented_by]`, `@[csimp]`, `@[extern]`, `unsafe`, and `partial def` (`._unsafe_rec`).
- **Hidden assumptions & opacity:** Custom `axiom` declarations buried in transitive helper modules or `opaque` bindings hiding definitions.
- **Specification & challenge-file gaming:** Theorems with contradictory hypotheses or `True` conclusions, predicates that ignore bound parameters, definitions returning totalized junk fallbacks (`panic!`, `Classical.ofNonempty`, `Classical.epsilon`, `Function.invFun`), custom predicates lacking positive inhabitance witnesses, challenge files importing unpinned solution namespaces, `sorry` embedded inside `Challenge.lean` definitions (spawning thousands of fragile `._proof_N` compiler obligations), or custom `elab` / `run_cmd` / `open private` / `modifyEnv` metaprogramming mutating the challenge `Environment` before export.

`lean-proof-audit` closes these gaps across three complementary layers:

| Layer | Component | Typical Latency | What It Enforces |
|---|---|---:|---|
| **1. Live Pre-Write Guard** | [intutic/lean_proof_guard.py](intutic/lean_proof_guard.py) + [lean-proof-anti-cheat.md](intutic/.intutic/sops/lean-proof-anti-cheat.md) | `< 5 ms` | Intercepts agent `Write` / `Edit` / `Bash` tool calls before compilation to block forbidden keywords/attributes, junk-value fallbacks, challenge metaprogramming & in-definition `sorry`, optional strict `maxHeartbeats` overrides (`--fail-on-max-heartbeats`), locked-spec edits (`Challenge.lean`, `comparator*.json`, `lakefile.*`), and `--no-verify` / `--inadvisably-no-sandbox` bypass flags |
| **2. Compiled `.olean` Kernel Auditor** | `lean_proof_audit` CLI ([LeanProofAudit/Core.lean](LeanProofAudit/Core.lean)) | `~1–3 s` | Inspects compiled Lean 4 `.olean` environments across `17` kernel & specification checks (**`15/15 = 100%`** recall across compiling adversarial trojan fixtures, **`0%`** false positives) |
| **3. Sandboxed & Sharded Multi-Kernel Replay** | `lake comparator --paranoid` + [intutic/sharded_export_compare.py](intutic/sharded_export_compare.py) | `~1–15 min` | Replays pure-`Init` or per-theorem sharded exports inside Linux `bubblewrap` / isolated check machines across 6 independent kernels (`Lean default`, `Lean paranoid`, `lean4lean`, `nanoda`, `con-leche`, `con-ron`), preventing `~100 GB` `con-ron` expression-arena overflows |

---

## Checks Enforced (`17` Kernel & Specification Categories)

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
| `CHALLENGE_METAPROGRAMMING_MUTATION` | `--audit-comparator-config` (plus Layer-1 `GUARD_CHALLENGE_METAPROGRAMMING`): `challenge_module` importing `Lean` compiler APIs or invoking `Lean.Elab` / `Lean.Macro` / `open private` / `modifyEnv` / `setMainModule` metaprogramming |
| `CHALLENGE_SORRY_IN_DEFINITION` | `--audit-comparator-config` (plus Layer-1 `GUARD_CHALLENGE_SORRY_IN_DEF`): `challenge_module` embedding `sorryAx` inside `def`/instance bodies or pinning compiler-generated `._proof_N` obligations in `comparator.json` |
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

### 2. Audit Any Compiled Lake Project & `comparator.json`
```sh
LEAN_PATH="$PWD/.lake/build/lib/lean" \
  ./.lake/build/bin/lean_proof_audit \
  --module SolutionQuantum \
  --project-dir /path/to/my_lean_project \
  --audit-comparator-config /path/to/my_lean_project/comparator.json \
  --require-def-witnesses \
  --json audit_report.json
```

### 3. Per-Theorem Sharded Multi-Kernel Replay & Untrusted-`.olean` Isolation
> **Security rule for untrusted submissions:** Loading untrusted third-party `.olean` files directly on a host can execute `[init]` / elaborator code during module import. Only run `.olean` inspection directly on trusted local/CI builds; for untrusted external submissions, run `lake comparator --paranoid` inside Linux `bubblewrap` or export `.ndjson` on an air-gapped build VM and run `con-leche --compare` / `con-ron --compare` on a clean check machine.

For massive multi-million-LOC repositories whose monolithic `.ndjson` export exceeds `con-ron`'s `~61.3 GB` expression-arena limit, shard `comparator.json` per theorem:
```sh
python3 intutic/sharded_export_compare.py \
  --config /path/to/comparator.json \
  --project-dir /path/to/my_lean_project \
  --shard-size 1 \
  --paranoid \
  --json sharded_comparator_report.json
```

---

## Agent Hook & GitHub Actions Integration

### Real-Time Agent Hook (`< 5 ms`, Zero Dependencies)
```sh
mkdir -p .intutic/sops
cp intutic/.intutic/sops/lean-proof-anti-cheat.md .intutic/sops/
python3 intutic/lean_proof_guard.py --hook-stdin < tool_payload.json
python3 intutic/test_lean_proof_guard.py
```

### Reusable GitHub Actions Gate
```yaml
jobs:
  proof-audit:
    uses: intutic/lean-proof-audit/.github/workflows/lean-proof-audit.yml@v0.3.2
    with:
      module: MyProject.Main
      project_dir: "."
      comparator_config: comparator.json
      require_def_witnesses: true
```

---

## Benchmarks & Empirical Evaluation

### 1. 15-Vector Adversarial Trojan Benchmark ([benchmarks/test_adversarial_ai_cheats.py](benchmarks/test_adversarial_ai_cheats.py))
```sh
(cd benchmarks/fixtures && LEAN_NUM_THREADS=2 lake --log-level=error build)
python3 benchmarks/test_adversarial_ai_cheats.py
```
Saved in [benchmarks/adversarial_benchmark_results.json](benchmarks/adversarial_benchmark_results.json): **`15/15` (`100.0%`)** compiling Lean 4 trojan fixtures (`Cheat01Sorry` through `Cheat15ChallengeSorryInDef`) rejected with exact violation tags and **`0/1` (`0.0%`)** false positives on `CleanControl`.

### 2. Public Large-Scale Lean 4 Corpus Evaluation ([benchmarks/audit_public_corpora.py](benchmarks/audit_public_corpora.py))
Run `python3 benchmarks/test_audit_public_corpora.py` (saved to [benchmarks/public_corpus_audit_results.json](benchmarks/public_corpus_audit_results.json)) to reproduce specification-hygiene and clean-control checks across **six** public Lean 4 repositories alongside [`intutic/quantum-qldpc-lean4`](https://github.com/intutic/quantum-qldpc-lean4):
- **`constantterm/gln` (`~18M` LOC across `129,496` files) & MIT `math.mit.edu/~drew/gln/` (Dec 31, 2026 update: `6/8` checks passed, `2/8` `con-ron` arena-capacity no-verdict):** `Challenge.lean` spans `37,779` lines (`4,458` custom definitions vs. `327` theorems, `13.63x` spec ratio), invokes a custom `elab "new_file"` (`open private Match.matcherExt` + `modifyEnv`) **`643` times**, uses **`55` `Classical.epsilon`** + `2` `Function.invFun` totalized definitions, embeds **`189+` `sorry`s inside definitions** (`516` `sorry`s total, forcing `comparator.json` to pin `3,337` internal `._proof_N` obligations out of `3,858` theorems with `"enable_nanoda": false` and `0` `definition_names`), and produces a `99.7 GB` export that saturates `con-ron`'s expression arena after `72%` (`67.6 GB`) while requiring `18 h 30 m` with `MIMALLOC_GENERIC_COLLECT=1000000` for monolithic `comparator` — directly motivating `CHALLENGE_METAPROGRAMMING_MUTATION`, `CHALLENGE_SORRY_IN_DEFINITION`, and [intutic/sharded_export_compare.py](intutic/sharded_export_compare.py).
- **`openai/math` (`46` `ComparatorChallenges` across `Families 386–391`, Dec 19–31, 2026):** All `46/46` challenge files import `Mathlib` only (`0/46` external `import OAI.*` dependencies) while duplicating `namespace OAI.*` blocks in-file with `"definition_names": []` (`46/46`). Comparing the Dec 19–25 wave (`Families 386–387`, `15` BSD/Sato–Tate/Artin challenges) against the Dec 31 wave (`Families 388–391`, `31` Navier–Stokes, $\mathrm{GL}_n$ Langlands/GRH, Cosmic Censorship, and Newtonian challenges): `"enable_nanoda": false` improved from `15/15` (`100%`) to `6/31` (`21/46` total, remaining disabled on `6/7` Navier–Stokes `388` challenges), while `Family 390` (Cosmic Censorship) introduced **`35` `run_cmd Lean.modifyEnv` mutations across `7/7` challenge files** (`GUARD_CHALLENGE_METAPROGRAMMING`) and **`24` `Classical.epsilon` / `Function.invFun` totalizations across `6/7` files** (`25` total including `InterpolatedFactors.lean`; `1` `maxHeartbeats` override in `FunctionFieldBSD.lean`).
- **`formal-math-library/quantum-topology` (*Golden Library*, `77M` LOC):** Parses `STANDARD.md` and `audit/known-faults.csv` (`132` cataloged specification faults, including `62` declarations missing a positive `theorem_of_agreement` witness), motivating `SUSPICIOUS_JUNK_VALUE_DEF`, `MISSING_DEFINITION_WITNESS`, and `definition_ballooning`.
- **`anthropics/fermats-last-theorem` (`13M` LOC):** Documents the `14 h 46 m` / `230 GB` single-core full-export replay profile and `4` custom `nanoda` patches, motivating `< 5 ms` pre-build and `~1–8 s` `.olean` pre-gating.
- **External Zero-Mathlib Pure-`Init` Clean Controls (`0.0%` False Positives, `0` `maxHeartbeats` Overrides):** Verifies clean zero-violation passes on Robert D. Barish's 6-kernel Palomar entry (`RBarish-UTokyo/Wang-Rectangle-Simply-Connected-Region-Tiling-Complexity`, `PALOMAR-2026-12-25-000244 v1`) and Heywood Geblomi's `303,394`-LOC uniform Shor factoring & 7-pillar `P vs. BQP` formalization (`HeywoodGeblomi/p-equals-bqp` `v2.3.0`, `doi:10.5281/zenodo.25728510`).

---

## License

MIT — Copyright (c) 2026 Ishan Gupta & Intutic AI.
