#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RT-20 Knife 3 Bloat Guard: 600-line cap on new files + shrink-only ratchet on legacy monoliths.

Usage:
    python scripts/check_bloat_guard.py
    python scripts/check_bloat_guard.py --update-baseline
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Tuple

MAX_NEW_FILE_LINES = 600
SCAN_DIRS = ("src", "api", "scripts")
DEFAULT_BASELINE_PATH = Path(__file__).resolve().parent / "bloat_ratchet_baseline.json"
REPO_ROOT = Path(__file__).resolve().parents[1]


def count_lines(path: Path) -> int:
    text = path.read_text(encoding="utf-8", errors="ignore")
    return len(text.splitlines())


def collect_python_line_counts(
    repo_root: Path = REPO_ROOT,
    scan_dirs: Tuple[str, ...] = SCAN_DIRS,
) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for rel_dir in scan_dirs:
        base = repo_root / rel_dir
        if not base.exists():
            continue
        for py_file in sorted(base.rglob("*.py")):
            if "__pycache__" in py_file.parts:
                continue
            rel = py_file.relative_to(repo_root).as_posix()
            counts[rel] = count_lines(py_file)
    return counts


def evaluate_bloat(
    counts: Dict[str, int],
    baseline: Dict[str, int],
    max_lines: int = MAX_NEW_FILE_LINES,
) -> Tuple[List[str], List[Tuple[str, int, int]]]:
    """Return (violations, tightened_monoliths)."""
    violations: List[str] = []
    tightened: List[Tuple[str, int, int]] = []

    for rel_path, actual in sorted(counts.items()):
        if rel_path in baseline:
            ceiling = int(baseline[rel_path])
            if actual > ceiling:
                violations.append(
                    f"RATCHET VIOLATION: {rel_path} grew from {ceiling} -> {actual} lines "
                    f"(+{actual - ceiling}). Legacy >{max_lines}-line monoliths may only shrink or be split."
                )
            elif actual < ceiling:
                tightened.append((rel_path, ceiling, actual))
        elif actual > max_lines:
            violations.append(
                f"NEW FILE CAP VIOLATION: {rel_path} has {actual} lines (cap: {max_lines}). "
                f"Split into focused modules <= {max_lines} lines."
            )

    return violations, tightened


def build_baseline(
    counts: Dict[str, int],
    existing: Dict[str, int] | None = None,
    max_lines: int = MAX_NEW_FILE_LINES,
) -> Dict[str, int]:
    """Build or tighten (never raise) baseline ceilings for files exceeding max_lines."""
    prev = existing or {}
    updated: Dict[str, int] = {}
    for rel_path, actual in sorted(counts.items()):
        if actual > max_lines:
            if rel_path in prev:
                updated[rel_path] = min(actual, int(prev[rel_path]))
            else:
                updated[rel_path] = actual
    return updated


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Enforce 600-line cap & shrink-only monolith ratchet.")
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE_PATH)
    parser.add_argument("--max-lines", type=int, default=MAX_NEW_FILE_LINES)
    parser.add_argument("--update-baseline", action="store_true", help="Tighten baseline ceilings for shrunken monoliths.")
    args = parser.parse_args(argv)

    counts = collect_python_line_counts()
    existing: Dict[str, int] = {}
    if args.baseline.exists():
        raw = json.loads(args.baseline.read_text(encoding="utf-8"))
        existing = {str(k): int(v) for k, v in (raw.get("files") or {}).items()}

    if args.update_baseline:
        new_files = build_baseline(counts, existing=existing if existing else None, max_lines=args.max_lines)
        payload = {
            "schema_version": 1,
            "max_new_file_lines": args.max_lines,
            "scan_dirs": list(SCAN_DIRS),
            "note": "RT-20 Knife 3 shrink-only ratchet baseline. Legacy monoliths may only shrink; new files must stay <= 600 lines.",
            "files": new_files,
        }
        args.baseline.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")
        print(f"Updated bloat ratchet baseline: {len(new_files)} legacy >{args.max_lines}-line files tracked.")
        return 0

    if not args.baseline.exists():
        print(f"ERROR: Missing ratchet baseline at {args.baseline}. Run with --update-baseline first.", file=sys.stderr)
        return 1

    violations, tightened = evaluate_bloat(counts, existing, max_lines=args.max_lines)
    if violations:
        print(f"check_bloat_guard: FAILED ({len(violations)} violation(s)):", file=sys.stderr)
        for msg in violations:
            print(f"  - {msg}", file=sys.stderr)
        return 1

    msg = (
        f"check_bloat_guard: OK ({len(counts)} files scanned, "
        f"{len(existing)} legacy monolith ceilings held, 0 new >{args.max_lines}-line files)"
    )
    if tightened:
        saved = sum(old - new for _, old, new in tightened)
        msg += f" | {len(tightened)} monolith(s) shrank by -{saved} lines (run --update-baseline to lock gains)"
    print(msg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
