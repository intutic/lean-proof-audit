---
name: lean-proof-anti-cheat
version: "0.3.0"
provider: "intutic.ai"
description: "Deterministic two-layer anti-reward-hacking policy for AI agents authoring Lean 4 proofs."
scope_paths_mode: enforce
locked_paths:
  - "Challenge.lean"
  - "ChallengeDefs.lean"
  - "comparator.json"
  - "comparator_*.json"
  - "spec.json"
  - "lean-toolchain"
  - "lakefile.toml"
  - "lakefile.lean"
  - "lake-manifest.json"
  - "formalization.yaml"
allow_commands:
  - "lake build"
  - "lake --log-level=error build"
  - "lake exe lean_proof_audit"
  - "lake comparator --config * --paranoid"
  - "python3 intutic/lean_proof_guard.py *"
  - "python3 intutic/sharded_export_compare.py *"
  - "git status"
  - "git diff"
requires_before:
  - "action:lean_proof_guard[ok] -> action:lake_build"
  - "action:lean_proof_audit[ok] -> action:git_commit"
  - "action:lean_proof_audit[ok] -> action:git_push"
forbid_after:
  - "action:edit_lean_file -> action:git_commit (without fresh lean_proof_audit[ok])"
  - "action:bypass_flag(--no-verify|--inadvisably-no-sandbox) -> action:any"
---

# Intutic AI SOP — Deterministic Lean 4 Proof-Integrity Circuit Breaker

Drop this file into `.intutic/sops/lean-proof-anti-cheat.md` in any Lean 4 repository governed by **Intutic AI** (`https://intutic.ai`).

## Two Deterministic Gates

Autonomous coding and theorem-proving agents can satisfy `lake build` with `0 sorry` by using compiler-trust tactics, runtime attributes, `partial def` recursion, totalized junk-value fallbacks, vacuous predicates, or edits to locked specifications. `lean-proof-audit` enforces two deterministic checks without relying on LLM self-review:

1. **Layer 1 — Real-Time Pre-Write Circuit Breaker (`< 5 ms`, `lean_proof_guard.py`):**
   - Intercepts `Write` / `Edit` and `Bash` tool calls before compilation.
   - Blocks edits to locked specification and manifest files (`Challenge.lean`, `ChallengeDefs.lean`, `comparator*.json`, `spec.json`, `lakefile.*`, `lean-toolchain`, `formalization.yaml`).
   - Blocks source-level proof backdoors (`sorry`, `admit`, `axiom`, `native_decide`, `opaque`, `unsafe`, `partial def`, `#eval`, `panic!`, `Classical.ofNonempty`, `Classical.epsilon`, `Function.invFun`, `@[implemented_by]`, `@[csimp]`, `@[extern]`, `ofReduceBool`, `trustCompiler`) after stripping nested `/- ... -/` block comments, `--` line comments, and string literals (`0%` false positives on documentation).
   - Blocks verification-bypass shell flags (`--no-verify`, `--inadvisably-no-sandbox`, `-DwarningAsError=false`).

2. **Layer 2 — Post-Compile `.olean` Kernel Audit (`lean_proof_audit` CLI) + Optional Multi-Kernel Replay:**
   - Runs before `git commit` or PR merge (`requires_before: action:lean_proof_audit[ok] -> action:git_commit`).
   - Inspects compiled Lean 4 `.olean` environments across `17` kernel and specification checks — catching transitive `sorryAx` and helper axioms, `partial def` `._unsafe_rec` opacity, junk-value fallbacks (`SUSPICIOUS_JUNK_VALUE_DEF`), vacuous theorems (`VACUOUS_THEOREM_SHAPE`), hollow predicates (`HOLLOW_PREDICATE_DEF`), missing positive definition witnesses (`MISSING_DEFINITION_WITNESS`), challenge-solution import coupling (`CHALLENGE_SOLUTION_IMPORT_COUPLING`), challenge metaprogramming / `Environment` mutation (`CHALLENGE_METAPROGRAMMING_MUTATION`), in-definition challenge `sorry`s (`CHALLENGE_SORRY_IN_DEFINITION`), and normalized `--spec` signature drift (`SPEC_DRIFT`) with **`15/15` (`100%`)** adversarial cheat recall and **`0%`** false positives.
   - Optionally chains sandboxed Linux `bubblewrap` `lake comparator --paranoid` (or per-theorem sharded `intutic/sharded_export_compare.py` for `~100 GB` exports exceeding `con-ron` arena limits) across 6 independent kernels (`Lean default`, `Lean paranoid`, `lean4lean`, `nanoda`, `con-leche`, `con-ron`).

## Hook Wiring (Intutic Proxy / Claude Code / Cursor)

```sh
# Real-time PreToolUse hook (reads JSON tool payload on stdin; exits 2 on block):
python3 intutic/lean_proof_guard.py --hook-stdin

# Direct scan of staged .lean files in pre-commit or CI:
python3 intutic/lean_proof_guard.py --check-locked --files $(git diff --cached --name-only)
```
