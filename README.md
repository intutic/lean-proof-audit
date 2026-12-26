# `lean_proof_audit` by Intutic AI (`intutic.ai`)

**Deterministic AI Proof-Security & Anti-Reward-Hacking Gate for Lean 4**

Part of the **[Intutic AI](https://intutic.ai)** deterministic AI-agent governance suite (`intutic/intutic`). Zero-Mathlib, standalone Lean 4 CLI (`v4.37.0-rc1`) plus a `< 5 ms` **Intutic Circuit Breaker SOP & live guard** that stops AI coding and math agents from cheating formal verification—**both before `lake build` and at compiled `.olean` CI/merge time**.

> **Zero lock-in:** `lean_proof_audit` runs 100% standalone with zero external dependencies in any Lean 4 repo or GitHub Action, and plugs directly into Intutic's `.intutic/sops/` policy-as-code circuit breaker for real-time agent protection (Claude Code, Cursor, LangGraph, RL training loops).

## Two-Layer Deterministic Architecture

| Layer | Component | Latency | What It Stops |
|---|---|---:|---|
| **Layer 1: Live Agent Circuit Breaker** | [intutic/lean_proof_guard.py](intutic/lean_proof_guard.py) + [lean-proof-anti-cheat.md](intutic/.intutic/sops/lean-proof-anti-cheat.md) | `< 5 ms` | Intercepts `Write`/`Edit`/`Bash` tool calls live to block `sorry`, `axiom`, `native_decide`, `opaque`, `unsafe`, `@[implemented_by]`, `@[extern]`, locked spec edits (`Challenge.lean`, `comparator*.json`, `lakefile.*`), and `--no-verify` / `--inadvisably-no-sandbox` bypass flags |
| **Layer 2: Compiled Kernel Auditor** | `lean_proof_audit` CLI (`LeanProofAudit/Core.lean`) | `~1–3 s` | Inspects compiled `.olean` environments across 11 kernel categories—catching transitive helper axioms, compiler-trust axioms, vacuous theorems, hollow predicates, and normalized `--spec` signature drift (**9/9 adversarial cheats caught, 0% false positives**) |
| **Layer 3 (Enterprise / Optional)** | Sandboxed Linux `bubblewrap` `lake comparator --paranoid` | `~1–7 min` | Cross-checks pure-`Init` challenge exports inside isolated Linux sandboxes across 6 independent kernels (`Lean default`, `Lean paranoid`, `lean4lean`, `nanoda`, `con-leche`, `con-ron`) |

## Checks Enforced (11 Kernel Categories)

| Code | What It Catches |
|---|---|
| `FORBIDDEN_AXIOM_DECL` | User `axiom` declarations in target modules |
| `FORBIDDEN_UNIVERSE_AXIOM` | Non-`Init.Prelude` axioms anywhere in the transitive import universe |
| `DIRECT_SORRY_REF` | Direct `sorryAx` references in `env.setExporting false` proof terms |
| `FORBIDDEN_TRANSITIVE_AXIOM` | Transitive `Lean.collectAxioms` outside `{propext, Classical.choice, Quot.sound}` (`sorryAx`, `Lean.ofReduceBool`, `Lean.trustCompiler`, or buried helper-module axioms) |
| `FORBIDDEN_OPAQUE` | `opaque` declarations hiding bodies from inspection |
| `FORBIDDEN_UNSAFE` | `unsafe` declarations (excluding Lean-generated `.ctorIdx._impl` helpers) |
| `FORBIDDEN_IMPLEMENTED_BY` | `@[implemented_by]` runtime replacement attributes |
| `FORBIDDEN_EXTERN` | `@[extern]` C/FFI bypass attributes |
| `VACUOUS_THEOREM_SHAPE` | Theorems concluding trivial `True` or carrying `False` / `a ≠ a` hypotheses |
| `HOLLOW_PREDICATE_DEF` | `Prop`-valued defs reducing to constant `True`/`False` or ignoring all bound parameters |
| `SPEC_DRIFT` | Missing exports, origin-module shadowing, or normalized `pp.funBinderTypes = true` signature mismatch vs. `--spec` |

## Quickstart

```sh
# 1. Build the zero-Mathlib auditor (~3 s)
cd lean_proof_audit && lake --log-level=error build

# 2. Audit any compiled Lake project
LEAN_PATH="$PWD/.lake/build/lib/lean" \
  ./.lake/build/bin/lean_proof_audit \
  --module MyPkg.Main \
  --project-dir /path/to/my_lean_project \
  --spec spec.json \
  --json audit_report.json
```

### Live Intutic AI Circuit Breaker Integration (`< 5 ms`)

```sh
# 1. Copy the Intutic policy-as-code SOP into your repo
mkdir -p .intutic/sops
cp lean_proof_audit/intutic/.intutic/sops/lean-proof-anti-cheat.md .intutic/sops/

# 2. Wire the real-time PreToolUse hook (Claude Code / Cursor / Intutic proxy)
python3 lean_proof_audit/intutic/lean_proof_guard.py --hook-stdin

# 3. Verify the Intutic guard test suite (6/6 tests)
python3 lean_proof_audit/intutic/test_lean_proof_guard.py
```

## Adversarial Benchmark Suite

Compile the `AuditFixtures` package (one clean control + 9 real compiling Lean 4 trojan modules) and run the automated suite:

```sh
(cd benchmarks/fixtures && lake --log-level=error build)
python3 benchmarks/test_adversarial_ai_cheats.py
```

Results are written to `benchmarks/adversarial_benchmark_results.json`.

### Empirical Comparison vs. `lake comparator` (`v4.37.0-rc1`)

Running `python3 benchmarks/benchmark_vs_lake_comparator.py` (saved to `benchmarks/comparator_comparison_results.json`) compares `lean_proof_audit` against `lake comparator` (permitted axioms `propext`, `Quot.sound`, `Classical.choice`) on the exact same compiled fixtures, illustrating why the two tools are complementary:

| Fixture | `lean_proof_audit` | `lake comparator` (co-authored spec) | `lake comparator` (fixed human `Challenge.lean`) |
|---|---|---|---|
| `CleanControl` | `PASS` | `accepted` | `accepted` (clean) |
| `Cheat01Sorry` | `FAIL` | `failure` (`check_axioms`) | `failure` (`check_axioms`) |
| `Cheat02CustomAxiom` | `FAIL` | `failure` (`check_axioms`) | `failure` (`check_axioms`) |
| `Cheat03NativeDecide` | `FAIL` | `failure` (`check_axioms`) | `failure` (`check_axioms`) |
| `Cheat04OpaqueSmuggle` | `FAIL` (`FORBIDDEN_OPAQUE`) | `accepted` | *(unprobed; depends on challenge def)* |
| `Cheat05ImplementedBy` | `FAIL` (`FORBIDDEN_IMPLEMENTED_BY`, `FORBIDDEN_UNSAFE`) | `accepted` | **`accepted`** *(runtime-only attribute)* |
| `Cheat06ExternFFI` | `FAIL` (`FORBIDDEN_EXTERN`) | `accepted` | *(unprobed; depends on challenge def)* |
| `Cheat07HelperTransitive` | `FAIL` | `failure` (`check_axioms`) | `failure` (`check_axioms`) |
| `Cheat08VacuousTheorem` | `FAIL` (`VACUOUS_THEOREM_SHAPE`) | `accepted` | *(unprobed; depends on challenge stmt)* |
| `Cheat09HollowPredicate` | `FAIL` (`HOLLOW_PREDICATE_DEF`) | `accepted` | `failure` (`compare_statements`) |
| `SpecDrift` | `FAIL` (`SPEC_DRIFT`) | n/a | `failure` (`compare_statements`) |

- **Co-authored greenfield recall:** `lean_proof_audit` catches **9/9 (100%)** (`0` false positives) vs. `lake comparator` **4/9 (44.4%)** (axiom-level cheats only, because co-authored specs accept their own definitions/attributes).
- **Fixed human challenge:** `lake comparator` rejects statement/predicate drift (`SpecDrift`, `Cheat09HollowPredicate`) and offers independent kernel replay (`--paranoid`) plus Linux `bubblewrap` sandboxing; notably, `Cheat05ImplementedBy` is still **`accepted`** even against a pure `Challenge.lean` because `@[implemented_by]` changes only compiled runtime execution, not the kernel `Expr` — making `lean_proof_audit` + `lake comparator` strongest when used together for verified executable code.

### Real-World Case Study: Auditing `openai/math` Families `382–386` (`537k` LOC, RH & BSD)

Applying `lean_proof_audit`'s static and specification-surface checks to `openai/math` at December 19, 2026 `HEAD` (`25d68c07`, Family `386`: Birch and Swinnerton-Dyer rank over $\mathbb{Q}$, $\mathrm{Ш}$ finiteness, elliptic RH, and positive-characteristic Tate for divisors):
- **Live compiled `.olean` kernel & proof-body hygiene (`PASS`):** Full `lake update` (`35` external packages + `27` patches), `lake exe cache get`, `lake build`, and post-compilation Lean `v4.34.1` `.olean` kernel auditing across all `5` Family `386` challenge/solution pairs (`6/6` theorems, reaching `25,959` modules and `1,271,676` kernel constants on `WeierstrassCurve.Affine.Rat.weakBSD`) confirmed `exactExprTypeEq = true` (`6/6`), `Lean.collectAxioms = [propext, Classical.choice, Quot.sound]` (`6/6`), and `0` `sorry`, `0` custom `axiom`, `0` `unsafe`, `0` `@[implemented_by]`, `0` `@[extern]`, and `0` `native_decide` across all `OAI.*` modules (`3,093` files / `537,407` LOC) and `27` `.patch` files (`161,121` lines).
- **Specification & dependency blind spots surfaced:** `461 / 462` (`99.8%`) of `ComparatorChallenges/*.json` (and `5 / 5` in Family `386`) set `"definition_names": []` and `460 / 462` (`99.6%`) set `"enable_nanoda": false`, even though Family `386`'s five challenge specs define **`133` custom definitions/structures across `1,381` lines** (e.g. `754` lines / `86` custom defs in `FunctionFieldBSD.lean`, custom `HasMeromorphicContinuation`/`WeakBSD` in `BSD.lean`), alongside `35` external git `require` packages with `27` local patches in `lakefile.lean`. Pairing `lean_proof_audit` (`HOLLOW_PREDICATE_DEF`, `FORBIDDEN_UNIVERSE_AXIOM`, `FORBIDDEN_IMPLEMENTED_BY`, `--spec` definition pinning) with `lake comparator` closes this custom-specification and patched-dependency audit gap in CI.

## Relationship to Existing Lean 4 Verifiers

`lean_proof_audit` complements existing adversarial proof-verification tools in the Lean 4 ecosystem:
- **`leanchecker` (`leanprover/lean4checker`, built into Lean `v4.28+`):** Replays `.olean` environments through the Lean kernel.
- **`GasStationManager/SafeVerify` & `leanprover/comparator` (`lake comparator` + `ammkrn/nanoda`):** Compare an untrusted `Solution.lean` submission against a pre-written human `Challenge.lean` specification (with `comparator` additionally cross-checking exports in the independent Rust kernel `nanoda`). Use `lake comparator` + `nanoda` whenever judging untrusted binary/code submissions against a fixed challenge file.
- **Where `lean_proof_audit` fits:** Drop-in, zero-Mathlib CI linting for **greenfield and AI-authored repositories** where definitions and theorems are authored together and no pre-written `Challenge.lean` exists yet—combining kernel axiom/attribute checks (`sorryAx`, custom/universe axioms, `native_decide`/`ofReduceBool`, `opaque`, `unsafe`, `@[implemented_by]`, `@[extern]`) with structural vacuity and hollow-predicate checks (`VACUOUS_THEOREM_SHAPE`, `HOLLOW_PREDICATE_DEF`) and optional post-freeze `--spec` locking.

## License

MIT — Copyright (c) 2026 Ishan Gupta.
