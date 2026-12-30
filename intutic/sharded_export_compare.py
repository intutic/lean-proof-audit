#!/usr/bin/env python3
"""Per-theorem sharded `lake comparator` & export-comparison runner.

Addresses two multi-million-LOC verification constraints surfaced by large Lean 4 corpora
(e.g., `constantterm/gln`'s 99.7 GB / 2.31M-declaration export):
  1. External checker arena limits: `con-ron` declines monolithic ~100 GB exports once its
     expression constructor arena saturates (~61.3 GB / 1.59M declarations). Partitioning
     `theorem_names` into smaller shards bounds peak memory and expression-arena occupancy per run.
  2. Untrusted `.olean` isolation: Loading untrusted third-party `.olean` files directly on a host
     can execute arbitrary `[init]` / elaborator code. Untrusted submissions must be built and
     exported inside an isolated sandbox/VM (`bubblewrap` or air-gapped build VM), with the judge
     comparing plain-text `.ndjson` exports (`lake comparator --challenge-from-export ...` or
     `con-leche --compare` / `con-ron --compare`).
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import subprocess
import tempfile
import time
from typing import Any

UNTRUSTED_OLEAN_WARNING = (
    "Never import untrusted third-party `.olean` files outside an isolated sandbox or air-gapped "
    "build VM: `.olean` loading can run `[init]` / elaborator code. Run `lake comparator --paranoid` "
    "under Linux `bubblewrap` or compare `.ndjson` exports on an isolated check machine."
)


def build_shard_configs(base_cfg: dict[str, Any], shard_size: int = 1) -> list[dict[str, Any]]:
    """Split `base_cfg['theorem_names']` into independent comparator config dicts of size <= shard_size."""
    if shard_size < 1:
        raise ValueError("shard_size must be >= 1")
    theorems = list(base_cfg.get("theorem_names", []))
    if not theorems:
        return [copy.deepcopy(base_cfg)]
    shards: list[dict[str, Any]] = []
    for idx in range(0, len(theorems), shard_size):
        cfg = copy.deepcopy(base_cfg)
        cfg["theorem_names"] = theorems[idx : idx + shard_size]
        shards.append(cfg)
    return shards


def run_sharded_comparison(
    config_path: str,
    project_dir: str = ".",
    shard_size: int = 1,
    paranoid: bool = False,
    no_sandbox: bool = False,
    dry_run: bool = False,
    out_path: str | None = None,
) -> dict[str, Any]:
    with open(config_path, encoding="utf-8") as f:
        base_cfg = json.load(f)

    shards = build_shard_configs(base_cfg, shard_size=shard_size)
    con_leche_path = shutil.which("con-leche")
    con_ron_path = shutil.which("con-ron")

    t0 = time.perf_counter()
    shard_results: list[dict[str, Any]] = []
    all_passed = True

    with tempfile.TemporaryDirectory(prefix="lpa_shards_") as tmp_dir:
        for i, scfg in enumerate(shards):
            shard_cfg_path = os.path.join(tmp_dir, f"comparator_shard_{i:04d}.json")
            with open(shard_cfg_path, "w", encoding="utf-8") as sf:
                json.dump(scfg, sf, indent=2)

            cmd = ["lake", "comparator", "--config", shard_cfg_path]
            if paranoid:
                cmd.append("--paranoid")
            if no_sandbox:
                cmd.append("--inadvisably-no-sandbox")

            if dry_run:
                shard_results.append(
                    {
                        "shard_index": i,
                        "theorem_count": len(scfg.get("theorem_names", [])),
                        "theorem_names": scfg.get("theorem_names", []),
                        "command": cmd,
                        "status": "DRY_RUN",
                        "exit_code": 0,
                        "wall_seconds": 0.0,
                    }
                )
                continue

            st0 = time.perf_counter()
            proc = subprocess.run(
                cmd,
                cwd=project_dir,
                capture_output=True,
                text=True,
                check=False,
            )
            wall_s = round(time.perf_counter() - st0, 3)
            ok = proc.returncode == 0
            if not ok:
                all_passed = False
            shard_results.append(
                {
                    "shard_index": i,
                    "theorem_count": len(scfg.get("theorem_names", [])),
                    "theorem_names": scfg.get("theorem_names", []),
                    "command": cmd,
                    "status": "PASS" if ok else "FAIL",
                    "exit_code": proc.returncode,
                    "wall_seconds": wall_s,
                    "stdout_tail": "\n".join(proc.stdout.splitlines()[-10:]),
                    "stderr_tail": "\n".join(proc.stderr.splitlines()[-10:]),
                }
            )

    report = {
        "tool": "lean_proof_audit.sharded_export_compare",
        "version": "0.3.0",
        "config_path": os.path.abspath(config_path),
        "project_dir": os.path.abspath(project_dir),
        "total_theorems": len(base_cfg.get("theorem_names", [])),
        "shard_size": shard_size,
        "shard_count": len(shards),
        "dry_run": dry_run,
        "status": "DRY_RUN" if dry_run else ("PASS" if all_passed else "FAIL"),
        "external_compare_binaries_detected": {
            "con_leche": con_leche_path is not None,
            "con_ron": con_ron_path is not None,
        },
        "untrusted_olean_isolation_warning": UNTRUSTED_OLEAN_WARNING,
        "wall_time_seconds": round(time.perf_counter() - t0, 3),
        "shards": shard_results,
    }
    if out_path:
        with open(out_path, "w", encoding="utf-8") as out_f:
            json.dump(report, out_f, indent=2)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run `lake comparator` across per-theorem shards to avoid monolithic export arena limits."
    )
    parser.add_argument("--config", required=True, help="Path to base comparator.json")
    parser.add_argument("--project-dir", default=".", help="Target Lake project directory")
    parser.add_argument("--shard-size", type=int, default=1, help="Max theorems per shard (default: 1)")
    parser.add_argument("--paranoid", action="store_true", help="Pass --paranoid to lake comparator")
    parser.add_argument(
        "--inadvisably-no-sandbox",
        dest="no_sandbox",
        action="store_true",
        help="Disable Linux bubblewrap sandbox (for local macOS testing of trusted builds only)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Emit shard plan without executing Lake")
    parser.add_argument("--json", dest="out_path", default=None, help="Optional JSON report path")
    args = parser.parse_args(argv)

    rep = run_sharded_comparison(
        config_path=args.config,
        project_dir=args.project_dir,
        shard_size=args.shard_size,
        paranoid=args.paranoid,
        no_sandbox=args.no_sandbox,
        dry_run=args.dry_run,
        out_path=args.out_path,
    )
    print(json.dumps({k: v for k, v in rep.items() if k != "shards"}, indent=2))
    return 0 if rep["status"] in {"PASS", "DRY_RUN"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
