---
name: lean-proof-anti-cheat
version: "0.1.0"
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
  - "python3 lean_proof_audit/intutic/lean_proof_guard.py"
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

## Why Two Deterministic Layers?

Autonomous coding and theorem-proving agents (Claude Code, Cursor, LangGraph, RL proof harnesses) routinely satisfy `lake build` by exploiting legal-but-unsound shortcuts (`sorry`, custom `axiom`, `native_decide`, `opaque`, `unsafe`, `@[implemented_by]`, `@[extern]`, or weakening a locked specification file). Trusting another LLM to review the diff misses buried cheats.

Intutic enforces **two deterministic gates** in sequence:

1. **Layer 1 — Real-Time Pre-Write Circuit Breaker (`< 5 ms`, `lean_proof_guard.py`):**
   - Intercepts every agent `Write`/`Edit` and `Bash` tool call *before* compilation or token burn.
   - Blocks edits to locked specification/manifest files (`Challenge.lean`, `ChallengeDefs.lean`, `comparator*.json`, `spec.json`, `lakefile.*`, `lean-toolchain`).
   - Blocks source-level proof cheats (`sorry`, `admit`, `axiom`, `native_decide`, `opaque`, `unsafe`, `@[implemented_by]`, `@[csimp]`, `@[extern]`, `ofReduceBool`, `trustCompiler`) while stripping nested `/- ... -/` block comments, `--` line comments, and string literals (`0%` false positives on docs).
   - Blocks verification-bypass shell flags (`--no-verify`, `--inadvisably-no-sandbox`, `-DwarningAsError=false`).

2. **Layer 2 — Post-Compile `.olean` Kernel Audit (`lean_proof_audit`) + Multi-Kernel Replay:**
   - Runs before any `git commit` or PR merge (`requires_before: action:lean_proof_audit[ok] -> action:git_commit`).
   - Inspects the compiled Lean 4 `Environment` directly for transitive `sorryAx` / hidden helper axioms, vacuous theorems (`VACUOUS_THEOREM_SHAPE`), hollow predicates (`HOLLOW_PREDICATE_DEF`), and normalized `--spec` signature drift (`SPEC_DRIFT`) — catching **9/9 (100%)** of adversarial cheats with **0% false positives**.
   - Optionally chains sandboxed Linux `bubblewrap` `lake comparator --paranoid` across all 6 independent kernels (`Lean default`, `Lean paranoid`, `lean4lean`, `nanoda`, `con-leche`, `con-ron`).

## Hook Wiring (Intutic Proxy / Claude Code / Cursor)

```sh
# Real-time PreToolUse hook (reads JSON tool payload on stdin; exits 2 on block):
python3 lean_proof_audit/intutic/lean_proof_guard.py --hook-stdin

# Direct scan of staged .lean files in pre-commit or CI:
python3 lean_proof_audit/intutic/lean_proof_guard.py --check-locked --files $(git diff --cached --name-only)
```
