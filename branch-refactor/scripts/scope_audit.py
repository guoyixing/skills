#!/usr/bin/env python3
"""
Branch-scoped refactoring boundary & hygiene auditor.

Standard-library only, cross-platform (Windows / macOS / Linux).
Snapshots land in the OS temp directory by default so the target repo stays clean.

Usage:
  python scope_audit.py snapshot [--repo <dir>] [--base <ref>] [--out <json>]
  python scope_audit.py verify --snapshot <json> [--repo <dir>] [--allow-extra <path> ...]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SOURCE_EXTENSIONS = {".java", ".kt", ".ts", ".tsx", ".js", ".jsx", ".py", ".go", ".cs"}
VALUE_TYPE_RE = re.compile(
    r"\b(record|enum|interface|@dataclass)\b|class\s+\w*(Key|Endpoint|Criteria|Command|Query|Param|Params|Dto|DTO|Vo|VO)\b"
)
PROCESS_COMMENT_RE = re.compile(
    r"(?://|#|/\*|\*)\s*.*(?:\bQ\d{1,3}\b|\bA\d{1,3}\b|讨论结论|评审意见|需求点\s*\d|会议纪要)",
    re.IGNORECASE,
)
FIELD_DI_RE = re.compile(r"^\s*@(?:Autowired|Resource|Inject)\b")
PROTECTED_METHOD_RE = re.compile(
    r"^\s*protected\s+(?!class\b|interface\b|enum\b|record\b|static\s+final\b)[\w<>\[\],\s?]+\s+\w+\s*\("
)
MANUAL_KEY_CONCAT_RE = re.compile(r'\+\s*"(?:#|\\0|\||::)"\s*\+')


def run_git(repo: Path, args: Sequence[str], check: bool = True) -> str:
    cmd = ["git", "-C", str(repo), "-c", "core.quotepath=false", *args]
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def normalize_rel(path_str: str) -> str:
    return path_str.strip().replace("\\", "/").lstrip("./")


def git_lines(repo: Path, args: Sequence[str]) -> List[str]:
    out = run_git(repo, args)
    return sorted({normalize_rel(line) for line in out.splitlines() if line.strip()})


def ref_exists(repo: Path, ref: str) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc.returncode == 0


def detect_base_ref(repo: Path, explicit_base: Optional[str]) -> str:
    if explicit_base:
        if not ref_exists(repo, explicit_base):
            raise RuntimeError(f"Specified base ref '{explicit_base}' does not exist.")
        return explicit_base

    # Try upstream tracking branch first if different from current HEAD branch
    candidates: List[str] = []
    origin_head = run_git(repo, ["symbolic-ref", "--quiet", "refs/remotes/origin/HEAD"], check=False).strip()
    if origin_head.startswith("refs/remotes/"):
        candidates.append(origin_head[len("refs/remotes/") :])
    candidates.extend(["origin/main", "origin/master", "origin/develop", "main", "master", "develop"])

    current_branch = run_git(repo, ["rev-parse", "--abbrev-ref", "HEAD"]).strip()
    for cand in candidates:
        if cand == current_branch:
            continue
        if ref_exists(repo, cand):
            return cand

    raise RuntimeError(
        "Unable to auto-detect a base branch (checked origin/HEAD, main, master, develop). "
        "Re-run with --base <ref>."
    )


def collect_branch_files(repo: Path, merge_base: str) -> Dict[str, List[str]]:
    committed = git_lines(repo, ["diff", "--name-only", f"{merge_base}..HEAD"])
    staged = git_lines(repo, ["diff", "--cached", "--name-only"])
    unstaged = git_lines(repo, ["diff", "--name-only"])
    untracked = git_lines(repo, ["ls-files", "--others", "--exclude-standard"])
    in_scope = sorted(set(committed) | set(staged) | set(unstaged) | set(untracked))
    return {
        "committed": committed,
        "staged": staged,
        "unstaged": unstaged,
        "untracked": untracked,
        "in_scope": in_scope,
    }


def existed_at_commit(repo: Path, commit: str, rel_path: str) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "-e", f"{commit}:{rel_path}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc.returncode == 0


def default_snapshot_path(repo_root: Path, branch: str) -> Path:
    safe_branch = re.sub(r"[^A-Za-z0-9._-]+", "_", branch).strip("_") or "detached"
    repo_hash = hashlib.sha1(str(repo_root).encode("utf-8")).hexdigest()[:8]
    return Path(tempfile.gettempdir()) / f"branch-refactor-scope-{safe_branch}-{repo_hash}.json"


def cmd_snapshot(args: argparse.Namespace) -> int:
    repo = Path(run_git(Path(args.repo).resolve(), ["rev-parse", "--show-toplevel"]).strip())
    branch = run_git(repo, ["rev-parse", "--abbrev-ref", "HEAD"]).strip()
    base_ref = detect_base_ref(repo, args.base)
    merge_base = run_git(repo, ["merge-base", base_ref, "HEAD"]).strip()
    head_commit = run_git(repo, ["rev-parse", "HEAD"]).strip()

    files = collect_branch_files(repo, merge_base)
    snapshot = {
        "repo_root": str(repo),
        "branch": branch,
        "base_ref": base_ref,
        "merge_base": merge_base,
        "head_commit": head_commit,
        **files,
    }

    out_path = Path(args.out).resolve() if args.out else default_snapshot_path(repo, branch)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"Branch:     {branch}")
    print(f"Base ref:   {base_ref}")
    print(f"Merge base: {merge_base[:12]}")
    print(f"In-scope files ({len(files['in_scope'])}):")
    for f in files["in_scope"]:
        tags: List[str] = []
        if f in files["committed"]:
            tags.append("committed")
        if f in files["staged"]:
            tags.append("staged")
        if f in files["unstaged"]:
            tags.append("unstaged")
        if f in files["untracked"]:
            tags.append("untracked")
        print(f"  - {f} [{', '.join(tags)}]")
    print(f"\nSnapshot saved to: {out_path}")
    return 0


def parse_added_lines_from_diff(diff_text: str) -> Dict[str, List[Tuple[int, str]]]:
    """Return {rel_path: [(line_no, line_text), ...]} for added lines in a unified diff."""
    result: Dict[str, List[Tuple[int, str]]] = {}
    current_file: Optional[str] = None
    new_line = 0
    hunk_re = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")

    for raw in diff_text.splitlines():
        if raw.startswith("+++ b/"):
            current_file = normalize_rel(raw[6:])
            result.setdefault(current_file, [])
        elif raw.startswith("+++ /dev/null"):
            current_file = None
        elif current_file and raw.startswith("@@ "):
            m = hunk_re.match(raw)
            if m:
                new_line = int(m.group(1))
        elif current_file:
            if raw.startswith("+") and not raw.startswith("+++"):
                result[current_file].append((new_line, raw[1:]))
                new_line += 1
            elif raw.startswith("-") and not raw.startswith("---"):
                continue
            elif raw.startswith(" "):
                new_line += 1
    return result


def scan_file_lines(
    repo: Path,
    rel_path: str,
    target_lines: Optional[Set[int]],
    is_new_file: bool,
) -> List[str]:
    findings: List[str] = []
    full_path = repo / rel_path
    if full_path.suffix.lower() not in SOURCE_EXTENSIONS or not full_path.is_file():
        return findings

    lines = full_path.read_text(encoding="utf-8", errors="replace").splitlines()
    joined = "\n".join(lines)
    is_abstract_class = bool(re.search(r"\babstract\s+class\b", joined))
    is_value_like = bool(VALUE_TYPE_RE.search(joined))

    for idx, text in enumerate(lines, start=1):
        if target_lines is not None and idx not in target_lines:
            continue

        if PROCESS_COMMENT_RE.search(text):
            findings.append(f"[HYGIENE:PROCESS_COMMENT] {rel_path}:{idx} -> {text.strip()}")

        if FIELD_DI_RE.match(text):
            # Look ahead to see if this annotates a constructor rather than a field
            next_non_empty = ""
            for look in lines[idx : min(len(lines), idx + 3)]:
                stripped = look.strip()
                if stripped and not stripped.startswith("@"):
                    next_non_empty = stripped
                    break
            if "(" not in next_non_empty:
                findings.append(f"[HYGIENE:FIELD_DI] {rel_path}:{idx} -> {text.strip()} {next_non_empty}")

        if not is_abstract_class and PROTECTED_METHOD_RE.match(text):
            prev_window = "\n".join(lines[max(0, idx - 4) : idx - 1])
            if "@Override" not in prev_window:
                findings.append(f"[HYGIENE:PROTECTED_METHOD] {rel_path}:{idx} -> {text.strip()}")

        if MANUAL_KEY_CONCAT_RE.search(text):
            findings.append(f"[HYGIENE:MANUAL_KEY_CONCAT] {rel_path}:{idx} -> {text.strip()}")

    if is_new_file and not is_value_like:
        code_lines = [
            l.strip()
            for l in lines
            if l.strip()
            and not l.strip().startswith(("package ", "import ", "//", "/*", "*", "*/", "#"))
            and l.strip() not in {"{", "}"}
        ]
        if 0 < len(code_lines) < 15:
            findings.append(
                f"[HYGIENE:SHALLOW_CLASS] {rel_path} has only {len(code_lines)} effective code lines — verify via Deletion Test"
            )

    return findings


def cmd_verify(args: argparse.Namespace) -> int:
    snap_path = Path(args.snapshot).resolve()
    if not snap_path.is_file():
        raise RuntimeError(f"Snapshot file not found: {snap_path}")

    snapshot = json.loads(snap_path.read_text(encoding="utf-8"))
    repo = Path(args.repo).resolve() if args.repo else Path(snapshot["repo_root"])
    merge_base = snapshot["merge_base"]
    original_scope: Set[str] = set(snapshot["in_scope"])
    allowed_extra: Set[str] = {normalize_rel(p) for p in (args.allow_extra or [])}

    current = collect_branch_files(repo, merge_base)
    current_scope: Set[str] = set(current["in_scope"])

    # Ignore the snapshot file itself if the caller placed it inside the repository
    try:
        snap_rel = normalize_rel(str(snap_path.relative_to(repo.resolve())))
        current_scope.discard(snap_rel)
    except ValueError:
        pass

    in_scope_existing: List[str] = []
    new_extracted: List[str] = []
    out_of_scope: List[str] = []

    for rel in sorted(current_scope):
        if rel in original_scope or rel in allowed_extra:
            in_scope_existing.append(rel)
        elif not existed_at_commit(repo, merge_base, rel):
            new_extracted.append(rel)
        else:
            out_of_scope.append(rel)

    removed_from_scope = sorted(original_scope - current_scope)

    print("=== Diff Boundary Audit ===")
    print(f"Branch:     {snapshot['branch']} (merge-base {merge_base[:12]})")
    print(f"Original in-scope files: {len(original_scope)}")
    print(f"Current  in-scope files: {len(in_scope_existing)}")
    print(f"Newly extracted files:   {len(new_extracted)}")
    for f in new_extracted:
        print(f"  + [NEW] {f}")
    if removed_from_scope:
        print(f"Removed/reverted from original scope: {len(removed_from_scope)}")
        for f in removed_from_scope:
            print(f"  - [REMOVED] {f}")

    if out_of_scope:
        print(f"\n[FAIL] OUT_OF_SCOPE_VIOLATION ({len(out_of_scope)} legacy file(s) outside Phase 1 snapshot):")
        for f in out_of_scope:
            print(f"  ! [OUT-OF-SCOPE] {f}")
    else:
        print("\n[PASS] Zero out-of-scope legacy files modified.")

    # Hygiene scan on branch diff (merge_base -> working tree) + untracked files
    diff_text = run_git(repo, ["diff", "-U0", merge_base], check=False)
    added_by_file = parse_added_lines_from_diff(diff_text)
    untracked_set = set(current["untracked"])
    new_set = set(new_extracted)

    hygiene_findings: List[str] = []
    for rel in sorted(current_scope):
        is_new = rel in new_set or rel in untracked_set
        if rel in untracked_set:
            hygiene_findings.extend(scan_file_lines(repo, rel, None, is_new_file=True))
        elif rel in added_by_file:
            line_nums = {ln for ln, _ in added_by_file[rel]}
            hygiene_findings.extend(scan_file_lines(repo, rel, line_nums, is_new_file=is_new))

    print("\n=== Structural Hygiene Scan (Advisory) ===")
    if hygiene_findings:
        print(f"Found {len(hygiene_findings)} signal(s) to inspect:")
        for item in hygiene_findings:
            print(f"  - {item}")
    else:
        print("Zero hygiene warnings on added/modified branch lines.")

    return 1 if out_of_scope else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Audit branch-scoped refactoring boundaries and code hygiene.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_snap = sub.add_parser("snapshot", help="Capture Phase 1 branch scope snapshot before refactoring.")
    p_snap.add_argument("--repo", default=".", help="Path inside git repository (default: current directory).")
    p_snap.add_argument("--base", default=None, help="Base branch or commit ref (auto-detected if omitted).")
    p_snap.add_argument("--out", default=None, help="Output JSON path (default: OS temp directory).")
    p_snap.set_defaults(func=cmd_snapshot)

    p_ver = sub.add_parser("verify", help="Verify Phase 4 diff boundary and hygiene against Phase 1 snapshot.")
    p_ver.add_argument("--snapshot", required=True, help="Snapshot JSON path created by 'snapshot'.")
    p_ver.add_argument("--repo", default=None, help="Override repository path (default: from snapshot).")
    p_ver.add_argument(
        "--allow-extra",
        action="append",
        default=[],
        help="Explicitly approved extra file path (may be repeated).",
    )
    p_ver.set_defaults(func=cmd_verify)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
