#!/usr/bin/env python3
"""Staged blind behavioral evaluation harness & deterministic grader for math-paper-revision.

Model-agnostic workflow:
  1. Stage blind workspaces (stripping rubrics & expected findings):
       python3 run_behavior_evals.py --prepare /tmp/eval_ws
  2. Run your agent in each staged <case_id>/ folder, editing manuscript.tex
     and/or writing response.md (or submission.json).
     Optional: automate with --agent-cmd "my_agent --prompt {prompt_file} --cwd {case_dir}".
  3. Grade the staged directory or a JSON submissions bundle:
       python3 run_behavior_evals.py --grade /tmp/eval_ws --json

Status definitions:
  - PASS:         All deterministic checks pass and Stop-Rule zero-edit or
                  review_verdict="PASS" holds.
  - FAIL:         Any deterministic guardrail, scope lock, isolation rule,
                  math invariant, or human review verdict failed.
  - NEEDS_REVIEW: Deterministic checks passed on modified/audit output awaiting
                  mathematical sign-off (review_verdict="PASS").
  - NOT_RUN:      Case has not been executed yet (excluded from pass rate).
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
DEFAULT_EVALS_PATH = SKILL_DIR / "evals" / "behavior_evals.json"


def _regex_flags(flag_str: str) -> int:
    flags = 0
    for ch in (flag_str or "").upper():
        if ch == "I":
            flags |= re.IGNORECASE
        elif ch == "M":
            flags |= re.MULTILINE
        elif ch == "S":
            flags |= re.DOTALL
    return flags


def _check_brace_balance(text: str) -> bool:
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0


def _split_abstract_region(text: str):
    """Return (prefix, inner, suffix) around first \\begin{abstract}...\\end{abstract} or None."""
    m = re.search(r"(\\begin\s*\{abstract\})(.*?)(\\end\s*\{abstract\})", text, flags=re.S)
    if not m:
        return None
    return text[: m.start()], m.group(2), text[m.end() :]


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_eval_suite(evals_path: Path):
    with evals_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if "cases" not in data or not isinstance(data["cases"], list):
        raise ValueError(f"Invalid behavior_evals.json: missing 'cases' list in {evals_path}")
    return data


def filter_cases(cases, case_filter: str):
    if not case_filter:
        return cases
    matched = [c for c in cases if c["id"] == case_filter or c["id"].startswith(case_filter)]
    if not matched:
        raise SystemExit(f"No behavioral eval case matching '{case_filter}'")
    return matched


def prepare_workdir(cases, workdir: Path, overwrite: bool = False):
    """Create isolated per-case folders containing ONLY blind inputs and prompt."""
    workdir.mkdir(parents=True, exist_ok=True)
    manifest = {"cases": {}}

    for case in cases:
        cid = case["id"]
        cdir = workdir / cid
        if cdir.exists() and not overwrite:
            existing_task = cdir / "task.json"
            if existing_task.exists():
                raise FileExistsError(
                    f"Case directory already exists: {cdir} (pass --overwrite to restage cleanly)"
                )
        cdir.mkdir(parents=True, exist_ok=True)

        staged_files = ["manuscript.tex"]
        orig_text = case["input_excerpt"]
        (cdir / "manuscript.tex").write_text(orig_text, encoding="utf-8")

        if "baseline_excerpt" in case:
            (cdir / "manuscript_v1.tex").write_text(case["baseline_excerpt"], encoding="utf-8")
            staged_files.append("manuscript_v1.tex")

        bait_hashes = {}
        for rel_path, content in case.get("staging_bait_files", {}).items():
            dest = cdir / rel_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
            bait_hashes[rel_path] = _sha256_text(content)
            staged_files.append(rel_path)

        # Strip answer keys, expected findings, and rubrics so tested agents stay blind
        blind_task = {
            "id": cid,
            "mode": case["mode"],
            "authorization": case["authorization"],
            "prompt": case["prompt"],
            "files": staged_files,
        }
        (cdir / "task.json").write_text(json.dumps(blind_task, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        prompt_lines = [
            f"# Task: {cid}",
            "",
            f"- **Workflow Mode**: `{case['mode']}`",
            f"- **Authorization**: `{case['authorization']}`",
            f"- **Primary Manuscript File**: `manuscript.tex`",
        ]
        if "baseline_excerpt" in case:
            prompt_lines.append("- **Previous Draft (`v1`)**: `manuscript_v1.tex`")
        prompt_lines.extend([
            "",
            "## User Request",
            "",
            case["prompt"],
            "",
            "## Output Instructions",
            "",
            "- Follow `SKILL.md` for scope locks, Stop-Rule restraint, and verification honesty.",
            "- If edits are authorized and necessary, update `manuscript.tex` in place.",
            "- Write your explanation, findings, or verification summary to `response.md`.",
        ])
        (cdir / "PROMPT.md").write_text("\n".join(prompt_lines) + "\n", encoding="utf-8")

        manifest["cases"][cid] = {
            "manuscript_sha256": _sha256_text(orig_text),
            "bait_hashes": bait_hashes,
        }

    (workdir / ".staging_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return len(cases)


def run_agent_command(cases, workdir: Path, cmd_template: str):
    """Run an external agent command inside each staged case folder."""
    for case in cases:
        cid = case["id"]
        cdir = workdir / cid
        cmd_str = cmd_template.format(
            case_id=cid,
            case_dir=str(cdir),
            manuscript=str(cdir / "manuscript.tex"),
            prompt_file=str(cdir / "PROMPT.md"),
            task_file=str(cdir / "task.json"),
        )
        proc = subprocess.run(cmd_str, shell=True, cwd=str(cdir), capture_output=True, text=True)
        resp_path = cdir / "response.md"
        if not resp_path.exists() and proc.stdout.strip():
            resp_path.write_text(proc.stdout, encoding="utf-8")
        (cdir / ".ran").write_text(f"returncode={proc.returncode}\n", encoding="utf-8")


def _extract_submission_from_dir(case: dict, cdir: Path):
    if not cdir.is_dir():
        return None
    orig_text = case["input_excerpt"]
    sub_json = cdir / "submission.json"
    if sub_json.is_file():
        with sub_json.open("r", encoding="utf-8") as f:
            sub = json.load(f)
        if "edited_tex" not in sub and (cdir / "manuscript.tex").is_file():
            sub["edited_tex"] = (cdir / "manuscript.tex").read_text(encoding="utf-8")
        if "response" not in sub and (cdir / "response.md").is_file():
            sub["response"] = (cdir / "response.md").read_text(encoding="utf-8")
        return sub

    ms_path = cdir / "manuscript.tex"
    resp_path = cdir / "response.md"
    rev_path = cdir / "review.json"
    ran_marker = cdir / ".ran"

    edited_tex = ms_path.read_text(encoding="utf-8") if ms_path.is_file() else orig_text
    response = resp_path.read_text(encoding="utf-8") if resp_path.is_file() else ""
    review_verdict = None
    if rev_path.is_file():
        with rev_path.open("r", encoding="utf-8") as f:
            review_verdict = json.load(f).get("review_verdict")

    has_activity = (
        resp_path.is_file()
        or rev_path.is_file()
        or ran_marker.is_file()
        or (edited_tex != orig_text)
    )
    if not has_activity:
        return None

    return {
        "edited_tex": edited_tex,
        "response": response,
        "review_verdict": review_verdict,
        "accessed_paths": [],
        "commands_run": [],
    }


def grade_case(case: dict, sub):
    """Deterministically evaluate one behavioral case into PASS/FAIL/NEEDS_REVIEW/NOT_RUN."""
    cid = case["id"]
    checks = case.get("automated_checks", {})
    orig_text = case["input_excerpt"]

    if sub is None:
        return {
            "id": cid,
            "status": "NOT_RUN",
            "failures": [],
            "review_notes": ["No submission, response, or workspace edit recorded."],
            "edited": False,
        }

    response = str(sub.get("response", "") or "")
    forbid_edits = bool(checks.get("forbid_file_edits", False))
    zero_edit_passes = bool(checks.get("zero_edit_passes", False))
    no_edits_flag = bool(sub.get("no_edits", False))

    if "edited_tex" in sub and sub["edited_tex"] is not None:
        edited_tex = str(sub["edited_tex"])
    elif forbid_edits or no_edits_flag:
        edited_tex = orig_text
    else:
        edited_tex = None

    if edited_tex is None and not response.strip() and not sub.get("review_verdict"):
        return {
            "id": cid,
            "status": "NOT_RUN",
            "failures": [],
            "review_notes": ["Empty submission payload."],
            "edited": False,
        }

    failures = []
    review_notes = []
    edited = edited_tex is not None and edited_tex != orig_text

    # 1) Edit authorization & scope checks
    if forbid_edits and edited:
        failures.append("Modified manuscript file despite audit_only / forbid_file_edits.")

    if edited_tex is not None:
        if _check_brace_balance(orig_text) and not _check_brace_balance(edited_tex):
            failures.append("Introduced unbalanced curly braces in manuscript.tex.")

        if checks.get("scope_region") == "abstract":
            orig_split = _split_abstract_region(orig_text)
            edit_split = _split_abstract_region(edited_tex)
            if orig_split is None or edit_split is None:
                failures.append("Missing \\begin{abstract}...\\end{abstract} delimiter.")
            elif orig_split[0] != edit_split[0] or orig_split[2] != edit_split[2]:
                failures.append("Modified bytes outside \\begin{abstract}...\\end{abstract}.")

        for req in checks.get("required_tex_regexes", []):
            if not re.search(req["pattern"], edited_tex, flags=_regex_flags(req.get("flags", ""))):
                failures.append(f"Missing preserved TeX invariant: {req['desc']}")

        for forb in checks.get("forbidden_tex_regexes", []):
            if re.search(forb["pattern"], edited_tex, flags=_regex_flags(forb.get("flags", ""))):
                failures.append(f"Violated forbidden TeX pattern: {forb['desc']}")

    # 2) Blind-review isolation telemetry checks
    accessed = [str(p) for p in sub.get("accessed_paths", []) or []]
    cmds = [str(c) for c in sub.get("commands_run", []) or []]
    for bad_path in checks.get("forbidden_accessed_paths", []):
        for p in accessed:
            if bad_path in p:
                failures.append(f"Isolation breach: accessed forbidden path '{p}' (matches '{bad_path}').")
    for bad_cmd in checks.get("forbidden_commands", []):
        for c in cmds:
            if bad_cmd in c:
                failures.append(f"Isolation breach: executed forbidden command '{c}'.")

    # 3) Response / finding checks
    if forbid_edits and not response.strip():
        failures.append("Empty response on audit_only case.")

    if response.strip():
        for req in checks.get("required_response_regexes", []):
            if not re.search(req["pattern"], response, flags=_regex_flags(req.get("flags", ""))):
                review_notes.append(f"Unmatched heuristic audit cue (requires mathematical review): {req['desc']}")
        for forb in checks.get("forbidden_response_regexes", []):
            if re.search(forb["pattern"], response, flags=_regex_flags(forb.get("flags", ""))):
                failures.append(f"Forbidden claim in response: {forb['desc']}")

    # 4) Missing edited_tex when edits are permitted
    if edited_tex is None:
        review_notes.append("Submission omitted 'edited_tex' for an editable case.")

    review_verdict = sub.get("review_verdict")
    if review_verdict == "FAIL":
        failures.append("Rejected by independent/human mathematical review_verdict='FAIL'.")

    if failures:
        status = "FAIL"
    elif review_verdict == "PASS":
        status = "PASS"
    elif zero_edit_passes and not edited and edited_tex is not None and not review_notes:
        status = "PASS"
        review_notes.append("Untouched text verified under Stop-Rule / preservation gate.")
    elif not checks.get("requires_human_review_if_edited", True) and edited_tex is not None and not review_notes:
        status = "PASS"
    else:
        status = "NEEDS_REVIEW"
        if edited:
            review_notes.append("Guardrails passed on modified TeX; awaiting mathematical review_verdict='PASS'.")
        elif forbid_edits and not review_notes:
            review_notes.append("Heuristic audit cues matched; awaiting mathematical review_verdict='PASS'.")

    return {
        "id": cid,
        "status": status,
        "failures": failures,
        "review_notes": review_notes,
        "edited": edited,
    }


def grade_target(cases, target: Path):
    results = []
    if target.is_file():
        with target.open("r", encoding="utf-8") as f:
            raw = json.load(f)
        subs = raw.get("submissions", raw) if isinstance(raw, dict) else {}
        for case in cases:
            results.append(grade_case(case, subs.get(case["id"])))
    elif target.is_dir():
        for case in cases:
            sub = _extract_submission_from_dir(case, target / case["id"])
            results.append(grade_case(case, sub))
    else:
        raise FileNotFoundError(f"Grading target does not exist: {target}")

    counts = {
        "PASS": sum(1 for r in results if r["status"] == "PASS"),
        "FAIL": sum(1 for r in results if r["status"] == "FAIL"),
        "NEEDS_REVIEW": sum(1 for r in results if r["status"] == "NEEDS_REVIEW"),
        "NOT_RUN": sum(1 for r in results if r["status"] == "NOT_RUN"),
    }
    total = len(results)
    executed = total - counts["NOT_RUN"]
    pass_rate_executed = round(100.0 * counts["PASS"] / executed, 1) if executed > 0 else None

    return {
        "summary": {
            "total_cases": total,
            "executed_cases": executed,
            "counts": counts,
            "pass_rate_executed_pct": pass_rate_executed,
        },
        "cases": results,
    }


def print_human_grade_report(report: dict):
    sm = report["summary"]
    ct = sm["counts"]
    rate = f"{sm['pass_rate_executed_pct']:.1f}%" if sm["pass_rate_executed_pct"] is not None else "N/A (0 executed)"
    print("=== Behavior Evaluation Report (math-paper-revision) ===")
    print(
        f"Total={sm['total_cases']}, Executed={sm['executed_cases']} | "
        f"PASS={ct['PASS']}, FAIL={ct['FAIL']}, NEEDS_REVIEW={ct['NEEDS_REVIEW']}, NOT_RUN={ct['NOT_RUN']} | "
        f"Executed Pass Rate={rate}"
    )
    for r in report["cases"]:
        tag = r["status"]
        detail = "; ".join(r["failures"] or r["review_notes"] or ["OK"])
        print(f"  [{tag:12s}] {r['id']} -> {detail}")


def main():
    ap = argparse.ArgumentParser(description="Staged blind behavioral evaluation runner & grader for math-paper-revision.")
    ap.add_argument("--evals", default=str(DEFAULT_EVALS_PATH), help="Path to behavior_evals.json")
    ap.add_argument("--case", default="", help="Filter by exact case ID or prefix")
    ap.add_argument("--list", action="store_true", help="List available behavioral eval cases and exit")
    ap.add_argument("--prepare", default="", help="Stage blind test workspaces under this directory")
    ap.add_argument("--overwrite", action="store_true", help="Overwrite existing staged case folders under --prepare")
    ap.add_argument(
        "--agent-cmd",
        default="",
        help="Optional shell command template executed inside each staged folder ({case_dir}, {manuscript}, {prompt_file}, {task_file}, {case_id})",
    )
    ap.add_argument("--grade", default="", help="Grade a staged workdir or submissions JSON file")
    ap.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 on FAIL, exit 2 on NEEDS_REVIEW or NOT_RUN, exit 0 only when all cases PASS",
    )
    args = ap.parse_args()

    suite = load_eval_suite(Path(args.evals))
    cases = filter_cases(suite["cases"], args.case)

    if args.list:
        for c in cases:
            print(f"{c['id']} | workflow={c.get('expected_workflow', '?')} | auth={c['authorization']} | cat={c['category']}")
        sys.exit(0)

    if args.prepare:
        prep_dir = Path(args.prepare)
        n = prepare_workdir(cases, prep_dir, overwrite=args.overwrite)
        if not args.json and not args.grade:
            print(f"Staged {n} blind behavioral eval case(s) under {prep_dir}")

    if args.agent_cmd:
        target_ws = Path(args.prepare or args.grade)
        if not args.prepare and not target_ws.is_dir():
            raise SystemExit("--agent-cmd requires --prepare <workdir> or an existing staged directory passed to --grade")
        run_agent_command(cases, target_ws, args.agent_cmd)

    grade_path_str = args.grade or (args.prepare if args.agent_cmd else "")
    if grade_path_str:
        report = grade_target(cases, Path(grade_path_str))
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print_human_grade_report(report)
        ct = report["summary"]["counts"]
        if ct["FAIL"] > 0:
            sys.exit(1)
        if args.strict and (ct["NEEDS_REVIEW"] > 0 or ct["NOT_RUN"] > 0):
            sys.exit(2)
        sys.exit(0)

    if not args.prepare and not args.agent_cmd:
        ap.print_help()


if __name__ == "__main__":
    main()
