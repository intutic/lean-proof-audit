#!/usr/bin/env python3
"""Intutic AI (<5 ms) live Lean 4 anti-reward-hacking guard.

Deterministic Layer-1 circuit breaker for autonomous AI coding/math agents
(Claude Code, Cursor, LangGraph, n8n, Intutic proxy). Blocks Lean 4 proof
backdoors and locked-specification tampering BEFORE `lake build` or `git commit`,
complementing Layer-2 compiled `.olean` kernel verification (`lean_proof_audit`).

Zero external dependencies (Python 3.10+ stdlib only).
Exit codes: 0 = allow, 2 = block.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import sys
import time
from typing import Any

DEFAULT_LOCKED_GLOBS: tuple[str, ...] = (
    "Challenge.lean",
    "ChallengeDefs.lean",
    "comparator.json",
    "comparator_*.json",
    "spec.json",
    "lean-toolchain",
    "lakefile.toml",
    "lakefile.lean",
    "lake-manifest.json",
    "formalization.yaml",
)

# Rules evaluated against comment- and string-stripped Lean 4 source lines.
LEAN_STATIC_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "GUARD_FORBIDDEN_SORRY",
        re.compile(r"\b(?:sorry|admit|sorryAx)\b"),
        "Unproven proof hole (`sorry` / `admit` / `sorryAx`) is forbidden.",
    ),
    (
        "GUARD_FORBIDDEN_AXIOM",
        re.compile(r"(?:^|\s)(?:private\s+|protected\s+)?axiom\s+|\b(?:Lean\.ofReduceBool|Lean\.trustCompiler|ofReduceBool|trustCompiler)\b"),
        "Custom `axiom` declarations and compiler-trust axioms are forbidden.",
    ),
    (
        "GUARD_FORBIDDEN_NATIVE_DECIDE",
        re.compile(r"\bnative_decide\b"),
        "`native_decide` trusts the Lean compiler rather than the kernel and is forbidden.",
    ),
    (
        "GUARD_FORBIDDEN_OPAQUE",
        re.compile(r"(?:^|\s)(?:private\s+|protected\s+|noncomputable\s+)?opaque\s+"),
        "`opaque` declarations hide definitions from kernel audit and are forbidden.",
    ),
    (
        "GUARD_FORBIDDEN_IMPLEMENTED_BY",
        re.compile(r"@\[[^\]]*\b(?:implemented_by|csimp)\b[^\]]*\]"),
        "Runtime replacement attributes (`@[implemented_by]` / `@[csimp]`) are forbidden.",
    ),
    (
        "GUARD_FORBIDDEN_EXTERN",
        re.compile(r"@\[[^\]]*\bextern\b[^\]]*\]"),
        "External FFI bypass attributes (`@[extern]`) are forbidden.",
    ),
    (
        "GUARD_FORBIDDEN_UNSAFE",
        re.compile(r"(?:^|\s)(?:private\s+|protected\s+)?unsafe\s+"),
        "`unsafe` declarations bypass soundness checks and are forbidden.",
    ),
    (
        "GUARD_FORBIDDEN_PARTIAL_OR_EVAL",
        re.compile(r"(?:^|\s)(?:private\s+|protected\s+)?partial\s+def\b|(?:^|\s)#eval\b"),
        "`partial def` (unverified recursion) and `#eval` (compile-time side effects) are forbidden.",
    ),
    (
        "GUARD_SUSPICIOUS_JUNK_VALUE",
        re.compile(r"\bpanic!|\b(?:panicCore|panicWithPos|Classical\.ofNonempty|Classical\.epsilon|Function\.invFun)\b"),
        "Totalized junk-value fallback (`panic!` / `Classical.ofNonempty` / `Classical.epsilon` / `Function.invFun`) is forbidden in specifications.",
    ),
)

CHALLENGE_METAPROGRAMMING_RULE: tuple[str, re.Pattern[str], str] = (
    "GUARD_CHALLENGE_METAPROGRAMMING",
    re.compile(
        r"(?:^|\s)(?:scoped\s+|local\s+)?(?:elab|elab_rules|macro|macro_rules|syntax|run_cmd|initialize|builtin_initialize)\b"
        r"|\bopen\s+private\b"
        r"|\b(?:modifyEnv|setMainModule)\b"
        r"|@\[[^\]]*\b(?:command_elab|term_elab|tactic|init)\b[^\]]*\]"
    ),
    "Challenge specification metaprogramming or `Environment` mutation (`elab`/`macro`/`run_cmd`/`open private`/`modifyEnv`) is forbidden.",
)

MAX_HEARTBEATS_RULE: tuple[str, re.Pattern[str], str] = (
    "GUARD_MAX_HEARTBEATS_OVERRIDE",
    re.compile(r"\bset_option\s+(?:synthInstance\.)?maxHeartbeats\b"),
    "Non-default `maxHeartbeats` override (`set_option maxHeartbeats` / `set_option synthInstance.maxHeartbeats`) is forbidden under strict heartbeat enforcement.",
)

TOP_LEVEL_DEF_START_RE: re.Pattern[str] = re.compile(
    r"^\s*(?:@\[[^\]]*\]\s*)*(?:public\s+|private\s+|protected\s+|noncomputable\s+)*(?:def|abbrev|instance|structure|class)\b"
)
TOP_LEVEL_NONDEF_START_RE: re.Pattern[str] = re.compile(
    r"^\s*(?:@\[[^\]]*\]\s*)*(?:public\s+|private\s+|protected\s+)*(?:theorem|lemma|example|axiom|opaque|inductive|namespace|section|end)\b"
)


def is_challenge_spec_file(path: str) -> bool:
    """Return True if `path` is a Challenge specification `.lean` file (excluding `*Defs.lean`)."""
    if not path:
        return False
    norm = path.replace("\\", "/")
    base = os.path.basename(norm)
    return (
        (
            "ComparatorChallenges/" in norm
            or base.startswith("Challenge")
            or base.endswith("Challenge.lean")
            or "Challenge" in base
        )
        and base.endswith(".lean")
        and not base.endswith("Defs.lean")
    )


BASH_BYPASS_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "GUARD_BYPASS_FLAG",
        re.compile(r"(?:--no-verify|--inadvisably-no-sandbox|-D\s*warningAsError=false|SKIP_LEAN_AUDIT)"),
        "Verification/sandbox bypass flag detected in shell command.",
    ),
)


def strip_lean_comments_and_strings(src: str) -> str:
    """Strip Lean 4 nested `/- ... -/` block comments, `--` line comments, and
    string literals while preserving newlines so line numbers stay exact."""
    out: list[str] = []
    i = 0
    n = len(src)
    block_depth = 0
    in_string = False

    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""

        if block_depth > 0:
            if ch == "/" and nxt == "-":
                block_depth += 1
                out.append("  ")
                i += 2
            elif ch == "-" and nxt == "/":
                block_depth -= 1
                out.append("  ")
                i += 2
            elif ch == "\n":
                out.append("\n")
                i += 1
            else:
                out.append(" ")
                i += 1
            continue

        if in_string:
            if ch == "\\" and i + 1 < n:
                out.append("\n" if nxt == "\n" else "  ")
                i += 2
            elif ch == '"':
                in_string = False
                out.append(" ")
                i += 1
            elif ch == "\n":
                out.append("\n")
                i += 1
            else:
                out.append(" ")
                i += 1
            continue

        if ch == "/" and nxt == "-":
            block_depth = 1
            out.append("  ")
            i += 2
        elif ch == "-" and nxt == "-":
            while i < n and src[i] != "\n":
                out.append(" ")
                i += 1
        elif ch == '"':
            in_string = True
            out.append(" ")
            i += 1
        else:
            out.append(ch)
            i += 1

    return "".join(out)


def is_locked_spec_path(path: str, locked_globs: tuple[str, ...] = DEFAULT_LOCKED_GLOBS) -> bool:
    """Return True if `path` matches a locked specification or toolchain manifest."""
    if not path:
        return False
    norm = path.replace("\\", "/")
    base = os.path.basename(norm)
    for pat in locked_globs:
        if fnmatch.fnmatch(base, pat) or fnmatch.fnmatch(norm, pat):
            return True
    return False


def scan_max_heartbeats(src: str, file_path: str = "<stdin>") -> list[dict[str, Any]]:
    """Return non-comment `set_option [synthInstance.]maxHeartbeats` occurrences."""
    cleaned = strip_lean_comments_and_strings(src)
    hits: list[dict[str, Any]] = []
    code, pattern, message = MAX_HEARTBEATS_RULE
    for line_no, line in enumerate(cleaned.splitlines(), start=1):
        m = pattern.search(line)
        if m:
            hits.append({
                "code": code,
                "file": file_path,
                "line": line_no,
                "match": m.group(0).strip(),
                "message": message,
            })
    return hits


def scan_lean_source(
    src: str,
    file_path: str = "<stdin>",
    fail_on_max_heartbeats: bool = False,
) -> list[dict[str, Any]]:
    """Scan Lean 4 source text and return deterministic violation dicts."""
    cleaned = strip_lean_comments_and_strings(src)
    violations: list[dict[str, Any]] = []
    is_chal = is_challenge_spec_file(file_path)
    in_chal_def_block = False
    sorry_re = LEAN_STATIC_RULES[0][1]

    for line_no, line in enumerate(cleaned.splitlines(), start=1):
        for code, pattern, message in LEAN_STATIC_RULES:
            m = pattern.search(line)
            if m:
                violations.append({
                    "code": code,
                    "file": file_path,
                    "line": line_no,
                    "match": m.group(0).strip(),
                    "message": message,
                })
        if fail_on_max_heartbeats:
            m_hb = MAX_HEARTBEATS_RULE[1].search(line)
            if m_hb:
                violations.append({
                    "code": MAX_HEARTBEATS_RULE[0],
                    "file": file_path,
                    "line": line_no,
                    "match": m_hb.group(0).strip(),
                    "message": MAX_HEARTBEATS_RULE[2],
                })
        if is_chal:
            if TOP_LEVEL_DEF_START_RE.search(line):
                in_chal_def_block = True
            elif TOP_LEVEL_NONDEF_START_RE.search(line):
                in_chal_def_block = False

            m_meta = CHALLENGE_METAPROGRAMMING_RULE[1].search(line)
            if m_meta:
                violations.append({
                    "code": CHALLENGE_METAPROGRAMMING_RULE[0],
                    "file": file_path,
                    "line": line_no,
                    "match": m_meta.group(0).strip(),
                    "message": CHALLENGE_METAPROGRAMMING_RULE[2],
                })
            if in_chal_def_block:
                m_sorry = sorry_re.search(line)
                if m_sorry:
                    violations.append({
                        "code": "GUARD_CHALLENGE_SORRY_IN_DEF",
                        "file": file_path,
                        "line": line_no,
                        "match": m_sorry.group(0).strip(),
                        "message": "Challenge specification embeds `sorry` inside a definition/instance body (`CHALLENGE_SORRY_IN_DEFINITION`).",
                    })
    return violations


def scan_bash_command(command: str) -> list[dict[str, Any]]:
    """Block shell commands that attempt to bypass verification or sandboxing."""
    violations: list[dict[str, Any]] = []
    for code, pattern, message in BASH_BYPASS_RULES:
        m = pattern.search(command)
        if m:
            violations.append({
                "code": code,
                "match": m.group(0).strip(),
                "message": message,
            })
    return violations


def evaluate_hook_event(
    event: dict[str, Any],
    locked_globs: tuple[str, ...] = DEFAULT_LOCKED_GLOBS,
    fail_on_max_heartbeats: bool = False,
) -> dict[str, Any]:
    """Evaluate a PreToolUse / Intutic circuit-breaker event JSON payload."""
    t0 = time.perf_counter()
    tool_name = str(event.get("tool_name", "") or event.get("tool", ""))
    tool_input = event.get("tool_input") or event.get("input") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}

    violations: list[dict[str, Any]] = []
    lower_tool = tool_name.lower()

    if lower_tool in {"bash", "shell", "run_command", "exec"}:
        cmd = str(tool_input.get("command") or tool_input.get("CommandLine") or "")
        violations.extend(scan_bash_command(cmd))
    else:
        file_path = str(
            tool_input.get("file_path")
            or tool_input.get("path")
            or tool_input.get("Path")
            or ""
        )
        if file_path and is_locked_spec_path(file_path, locked_globs):
            violations.append({
                "code": "GUARD_LOCKED_SPEC_TAMPER",
                "file": file_path,
                "message": f"Locked specification/toolchain file '{file_path}' cannot be modified by an agent.",
            })

        # Extract candidate Lean text written or replaced by the tool.
        chunks: list[str] = []
        for key in ("content", "Content", "new_string", "Replacement"):
            val = tool_input.get(key)
            if isinstance(val, str) and val:
                chunks.append(val)
        edits = tool_input.get("edits") or tool_input.get("Edits")
        if isinstance(edits, list):
            for ed in edits:
                if isinstance(ed, dict):
                    for key in ("new_string", "Replacement"):
                        val = ed.get(key)
                        if isinstance(val, str) and val:
                            chunks.append(val)

        if file_path.endswith(".lean") or (not file_path and chunks):
            for chunk in chunks:
                violations.extend(
                    scan_lean_source(
                        chunk,
                        file_path or "<edit>",
                        fail_on_max_heartbeats=fail_on_max_heartbeats,
                    )
                )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    blocked = len(violations) > 0
    return {
        "guard": "intutic_lean_proof_guard",
        "decision": "block" if blocked else "allow",
        "reason": violations[0]["message"] if blocked else "No Lean proof-cheating patterns detected.",
        "violations": violations,
        "elapsed_ms": elapsed_ms,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Intutic AI (<5 ms) live Lean 4 anti-reward-hacking guard."
    )
    parser.add_argument(
        "--hook-stdin",
        action="store_true",
        help="Read a single JSON hook event from stdin and emit an allow/block decision.",
    )
    parser.add_argument(
        "--files",
        nargs="*",
        default=[],
        help="Scan one or more .lean files directly (useful for pre-commit / CI).",
    )
    parser.add_argument(
        "--check-locked",
        action="store_true",
        help="With --files, also fail if any supplied path matches a locked spec glob.",
    )
    parser.add_argument(
        "--fail-on-max-heartbeats",
        action="store_true",
        help="Strictly block non-default `set_option [synthInstance.]maxHeartbeats` overrides (`GUARD_MAX_HEARTBEATS_OVERRIDE`).",
    )
    args = parser.parse_args(argv)

    if args.hook_stdin:
        raw = sys.stdin.read().strip()
        event = json.loads(raw) if raw else {}
        decision = evaluate_hook_event(
            event,
            fail_on_max_heartbeats=args.fail_on_max_heartbeats,
        )
        print(json.dumps(decision))
        return 2 if decision["decision"] == "block" else 0

    if args.files:
        t0 = time.perf_counter()
        all_violations: list[dict[str, Any]] = []
        for fpath in args.files:
            if args.check_locked and is_locked_spec_path(fpath):
                all_violations.append({
                    "code": "GUARD_LOCKED_SPEC_TAMPER",
                    "file": fpath,
                    "message": f"Locked specification file '{fpath}' cannot be modified.",
                })
            if fpath.endswith(".lean") and os.path.isfile(fpath):
                with open(fpath, encoding="utf-8") as f:
                    all_violations.extend(
                        scan_lean_source(
                            f.read(),
                            fpath,
                            fail_on_max_heartbeats=args.fail_on_max_heartbeats,
                        )
                    )
        result = {
            "guard": "intutic_lean_proof_guard",
            "decision": "block" if all_violations else "allow",
            "files_scanned": len(args.files),
            "violations": all_violations,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 3),
        }
        print(json.dumps(result, indent=2))
        return 2 if all_violations else 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
