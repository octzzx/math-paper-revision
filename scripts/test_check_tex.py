#!/usr/bin/env python3
"""Regression test suite for check_tex.py."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CHECK_TEX_PATH = os.path.join(SCRIPT_DIR, "check_tex.py")
RUN_BEHAVIOR_EVALS_PATH = os.path.join(SCRIPT_DIR, "run_behavior_evals.py")
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import check_tex  # noqa: E402
import run_behavior_evals  # noqa: E402


def _find_pdflatex():
    found = shutil.which("pdflatex")
    if found:
        return found
    home = Path.home()
    candidates = [
        home / "Library" / "TinyTeX" / "bin" / "universal-darwin" / "pdflatex",
        home / ".TinyTeX" / "bin" / "x86_64-linux" / "pdflatex",
        home / ".TinyTeX" / "bin" / "universal-darwin" / "pdflatex",
        Path("/Library/TeX/texbin/pdflatex"),
    ]
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


PDFLATEX_BIN = _find_pdflatex()


MINIMAL_WRAPPER = """\\documentclass{{amsart}}
\\email{{author@example.edu}}
\\subjclass[2020]{{Primary 47B33}}
\\keywords{{Test}}
{preamble_extra}
\\begin{{document}}
\\begin{{abstract}}
We study operators on spaces.
\\end{{abstract}}
\\maketitle
\\section{{Results}}
{body}
\\begin{{thebibliography}}{{9}}
{bib}
\\end{{thebibliography}}
\\end{{document}}
"""


class TestCheckTex(unittest.TestCase):
    def _write_tex(self, tmpdir, body, bib="", preamble_extra="", name="sample.tex"):
        path = os.path.join(tmpdir, name)
        content = MINIMAL_WRAPPER.format(
            preamble_extra=preamble_extra,
            body=body,
            bib=bib or "\\bibitem{Ref1} A. Author, \\emph{Paper}, J. Math. 1 (2020), 1--10.",
        )
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def _write_mock_build(
        self,
        stem,
        aux_body="\\relax\n\\bibcite{Ref1}{1}\n",
        log_extra="",
        log_footer="Output written on sample.pdf (1 page, 1024 bytes).\nTranscript written on sample.log.\n",
        create_pdf=True,
        pdf_bytes=b"%PDF-1.5\nmock\n%%EOF\n",
    ):
        time.sleep(0.05)
        with open(stem + ".aux", "w", encoding="utf-8") as f:
            f.write(aux_body)
        with open(stem + ".log", "w", encoding="utf-8") as f:
            f.write((log_extra or "") + (log_footer or ""))
        if create_pdf:
            with open(stem + ".pdf", "wb") as f:
                f.write(pdf_bytes)

    def test_01_multiline_display_math_before_then_no_false_splice(self):
        body = (
            "If $x>0$ and we integrate\n"
            "\\[\n"
            "\n"
            "  a = b,\n"
            "\n"
            "\\]\n"
            ", then $y>0$ holds by positivity.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            res = check_tex.analyze_tex(p)
        self.assertEqual(res["submission_hygiene"]["grammar_splices"], [])

    def test_02_catches_real_grammar_splices(self):
        body = (
            "Let $F=1/P$, then we have a Herglotz formula.\n\n"
            "Both products are compact, hence so are $K_1$ and $K_2$.\n\n"
            "This estimate makes that the limit vanishes.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            res = check_tex.analyze_tex(p)
        kinds = [item[0] for item in res["submission_hygiene"]["grammar_splices"]]
        self.assertEqual(kinds, ["comma_then", "comma_hence", "makes_that"])

    def test_03_repeated_opener_runs_and_item_boundary(self):
        body = (
            "For $a=1$, Smith proved X. "
            "For $a=2$, Jones proved Y. "
            "For $a=3$, Lee proved Z. "
            "For $a=4$, Kim proved W.\n\n"
            "\\begin{enumerate}\n"
            "\\item[(1)] For $p=1$, property A holds clearly enough to state.\n"
            "\\item[(2)] For $p=2$, property B holds clearly enough to state.\n"
            "\\item[(3)] For $p=3$, property C holds clearly enough to state.\n"
            "\\item[(4)] For $p=4$, property D holds clearly enough to state.\n"
            "\\end{enumerate}\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            res = check_tex.analyze_tex(p)
        runs = res["submission_hygiene"]["cadence_hotspots"]["repeated_opener_runs_ge4"]
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0][2], "For")
        self.assertEqual(runs[0][3], 4)

    def test_04_give_runs_detection(self):
        body = (
            "First equality gives $a=1$ in the theorem. "
            "Second equality gives $b=2$ in the lemma. "
            "Third step gives $c=3$ as desired.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            res = check_tex.analyze_tex(p)
        ch = res["submission_hygiene"]["cadence_hotspots"]
        self.assertEqual(len(ch["give_runs_ge3"]), 1)
        self.assertEqual(ch["give_runs_ge3"][0][2], 3)

    def test_05_bare_cite_subject_vs_author_cite(self):
        body = (
            "As shown in \\cite{Ref1}, X holds. "
            "Moreover, Author \\cite{Ref1} proves Y. "
            "\\cite{Ref1} proves Z directly.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            res = check_tex.analyze_tex(p)
        hits = res["submission_hygiene"]["bare_cite_subjects"]
        self.assertEqual(len(hits), 1)
        self.assertIn("proves Z", hits[0][2])

    def test_06_article_mismatch_math_and_exceptions(self):
        body = (
            "We consider a $H^p$ space and an $H^p$ space together with a uniform bound.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            res = check_tex.analyze_tex(p)
        hits = res["submission_hygiene"]["article_mismatches"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0][2], "a $H^p$")

    def test_07_cross_line_repeated_words(self):
        body = "We obtain the\nthe final estimate.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            res = check_tex.analyze_tex(p)
        hits = res["submission_hygiene"]["repeated_words"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0][2].lower(), "the the")

    def test_08_deferred_vs_suppressed_notag_labels(self):
        body = (
            "\\begin{align}\\label{eq:def}\n"
            "  a &= b \\notag \\\\\n"
            "  c &= d\n"
            "\\end{align}\n"
            "\\begin{align}\n"
            "  x &= y \\label{eq:sup} \\notag\n"
            "\\end{align}\n"
            "See \\eqref{eq:def} and \\eqref{eq:sup}.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            res = check_tex.analyze_tex(p)
        lr = res["labels_and_refs"]
        self.assertEqual(len(lr["aux_verify_notices"]), 1)
        self.assertEqual(lr["aux_verify_notices"][0][3], "eq:def")
        self.assertEqual(len(lr["suppressed_row_labels"]), 1)
        self.assertEqual(lr["suppressed_row_labels"][0][3], "eq:sup")

    def test_09_inline_bibitem_hygiene(self):
        bib = (
            "\\bibitem{A1} A. One, \\emph{A study in $\\mathrm{BMOA}$}, J. Anal. (2020), Paper No. 5, 10-20\n"
            "\\bibitem{A2} B. Two, \\emph{Another}, J. Math. (2021), Article 7, 1--9.\n"
        )
        body = "See \\cite{A1,A2}.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body, bib=bib)
            res = check_tex.analyze_tex(p)
        sh = res["submission_hygiene"]
        self.assertEqual([x[2] for x in sh["bib_missing_period"]], ["A1"])
        self.assertEqual([(x[2], x[3]) for x in sh["bib_single_hyphen_pages"]], [("A1", "10-20")])
        self.assertTrue(sh["bib_article_style"]["drift"])
        self.assertEqual([x[2] for x in sh["bib_math_in_emph"]], ["A1"])

    def test_10_profile_decoupling(self):
        body = "Koenigs and semigroup appear here.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            gen = check_tex.analyze_tex(p, profile="general")
            cpx = check_tex.analyze_tex(p, profile="complex-operators")
        self.assertEqual(gen["profile"], "general")
        self.assertNotIn("semigroup_hyphen", gen["drift"])
        self.assertNotIn("koenigs_diacritic", gen["drift"])
        self.assertEqual(cpx["profile"], "complex-operators")
        self.assertIn("semigroup_hyphen", cpx["drift"])
        self.assertIn("koenigs_diacritic", cpx["drift"])

    def test_11_cli_json_output(self):
        body = "We prove $1=1$.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            proc = subprocess.run(
                [sys.executable, CHECK_TEX_PATH, "--profile", "complex-operators", "--json", p],
                capture_output=True,
                text=True,
                check=True,
            )
        data = json.loads(proc.stdout)
        self.assertEqual(data["profile"], "complex-operators")
        self.assertIn("grammar_splices", data["submission_hygiene"])
        self.assertIn("cadence_hotspots", data["submission_hygiene"])
        self.assertEqual(data["summary"]["status"], "UNVERIFIED")
        self.assertEqual(data["summary"]["error_count"], 0)

    def test_12_no_false_positive_makes_that_noun_and_compound_then(self):
        body = (
            "We first prove injectivity, then establish surjectivity.\n"
            "We prove boundedness, then verify compactness.\n"
            "This makes that assumption redundant.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            res = check_tex.analyze_tex(p)
        self.assertEqual(res["submission_hygiene"]["grammar_splices"], [])

    def test_13_multiline_and_nested_bracket_cite(self):
        bib = (
            "\\bibitem{Ref1} A. Author, \\emph{One}, J. Math. 1 (2020), 1--5.\n"
            "\\bibitem{Ref2} B. Author, \\emph{Two}, J. Math. 2 (2021), 6--9.\n"
        )
        body = (
            "See \\cite[Thm.~2]\n"
            "{Ref1} and \\cite[p.~5, [1,\\infty)]{Ref2}.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body, bib=bib)
            res = check_tex.analyze_tex(p)
        self.assertEqual(res["bibliography"]["uncited_bib_keys"], [])
        self.assertEqual(len(res["bibliography"]["cite_calls"]), 2)
        self.assertEqual(res["bibliography"]["cite_calls"][1]["locator"], "p.~5, [1,\\infty)")

    def test_14_child_input_mtime_marks_aux_log_stale(self):
        import time

        with tempfile.TemporaryDirectory() as td:
            child = os.path.join(td, "sub.tex")
            with open(child, "w", encoding="utf-8") as f:
                f.write("Child section text.\n")
            p = self._write_tex(td, "\\input{sub}\nSee \\cite{Ref1}.\n")
            stem = os.path.splitext(p)[0]
            time.sleep(0.05)
            with open(stem + ".aux", "w", encoding="utf-8") as f:
                f.write("\\relax\n\\bibcite{Ref1}{1}\n")
            with open(stem + ".log", "w", encoding="utf-8") as f:
                f.write("Output written on sample.pdf (1 page).\n")
            time.sleep(0.05)
            with open(child, "w", encoding="utf-8") as f:
                f.write("Updated child section text.\n")

            res = check_tex.analyze_tex(p)
            self.assertTrue(res["aux_and_log"]["aux"]["stale"])
            self.assertTrue(res["aux_and_log"]["log"]["stale"])
            self.assertEqual(res["aux_and_log"]["aux"]["newest_source"], "sub.tex")
            self.assertEqual(res["summary"]["status"], "FAIL")

            proc = subprocess.run([sys.executable, CHECK_TEX_PATH, p], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 1)

    def test_15_nonzero_exit_code_on_undefined_ref(self):
        body = "See \\ref{missing_label} and \\cite{Ref1}.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            proc_txt = subprocess.run([sys.executable, CHECK_TEX_PATH, p], capture_output=True, text=True)
            proc_json = subprocess.run([sys.executable, CHECK_TEX_PATH, "--json", p], capture_output=True, text=True)
        self.assertEqual(proc_txt.returncode, 1)
        self.assertEqual(proc_json.returncode, 1)
        data = json.loads(proc_json.stdout)
        self.assertEqual(data["summary"]["status"], "FAIL")
        self.assertIn("undefined_refs", [e["code"] for e in data["summary"]["errors"]])

    def test_16_strict_mode_distinguishes_unverified_vs_pass(self):
        body = "See \\cite{Ref1}.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            proc_def = subprocess.run([sys.executable, CHECK_TEX_PATH, p], capture_output=True, text=True)
            proc_strict_unver = subprocess.run(
                [sys.executable, CHECK_TEX_PATH, "--strict", p], capture_output=True, text=True
            )
            self.assertEqual(proc_def.returncode, 0)
            self.assertEqual(proc_strict_unver.returncode, 2)

            stem = os.path.splitext(p)[0]
            self._write_mock_build(stem)

            proc_strict_pass = subprocess.run(
                [sys.executable, CHECK_TEX_PATH, "--strict", p], capture_output=True, text=True
            )
        self.assertEqual(proc_strict_pass.returncode, 0)
        self.assertIn("Status: PASS", proc_strict_pass.stdout)

    def test_17_triage_tiers_and_strict_layout(self):
        body = "See \\cite{Ref1}.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            stem = os.path.splitext(p)[0]
            self._write_mock_build(
                stem,
                log_extra="Overfull \\hbox (2.5pt too wide) in paragraph at lines 10--12\n",
            )

            proc_strict = subprocess.run(
                [sys.executable, CHECK_TEX_PATH, "--strict", p], capture_output=True, text=True
            )
            proc_layout = subprocess.run(
                [sys.executable, CHECK_TEX_PATH, "--strict-layout", p], capture_output=True, text=True
            )
        self.assertEqual(proc_strict.returncode, 0)
        self.assertIn("Status: PASS", proc_strict.stdout)
        self.assertIn("overfull_hbox=1", proc_strict.stdout)
        self.assertEqual(proc_layout.returncode, 1)
        self.assertIn("Status: FAIL", proc_layout.stdout)

    def test_18_eval_suites_schema_valid(self):
        evals_dir = os.path.join(os.path.dirname(SCRIPT_DIR), "evals")
        with open(os.path.join(evals_dir, "trigger_evals.json"), "r", encoding="utf-8") as f:
            trig = json.load(f)
        self.assertIn("should_trigger", trig)
        self.assertIn("should_not_trigger", trig)
        with open(os.path.join(evals_dir, "behavior_evals.json"), "r", encoding="utf-8") as f:
            beh = json.load(f)
        self.assertEqual(beh.get("version"), "2.1.4")
        self.assertGreaterEqual(len(beh["cases"]), 19)
        req_keys = (
            "id",
            "category",
            "mode",
            "authorization",
            "expected_workflow",
            "expected_findings",
            "allowed_edit_scope",
            "input_excerpt",
            "prompt",
            "must_preserve",
            "must_not_do",
            "automated_checks",
        )
        for case in beh["cases"]:
            for key in req_keys:
                self.assertIn(key, case)
            self.assertTrue(run_behavior_evals._check_brace_balance(case["input_excerpt"]), case["id"])
            if "baseline_excerpt" in case:
                self.assertTrue(run_behavior_evals._check_brace_balance(case["baseline_excerpt"]), case["id"])
            if not case["automated_checks"].get("forbid_file_edits"):
                res_base = run_behavior_evals.grade_case(
                    case, {"edited_tex": case["input_excerpt"], "response": "Stop-Rule baseline check."}
                )
                self.assertEqual(res_base["failures"], [], case["id"])
                expected_base = "PASS" if case["automated_checks"].get("zero_edit_passes") else "NEEDS_REVIEW"
                self.assertEqual(res_base["status"], expected_base, case["id"])

    def test_19_file_line_error_detection(self):
        body = "See \\cite{Ref1}.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            stem = os.path.splitext(p)[0]
            self._write_mock_build(
                stem,
                log_extra="./sample.tex:12: Undefined control sequence.\nl.12 \\boguscmd\n",
                create_pdf=True,
            )
            proc = subprocess.run([sys.executable, CHECK_TEX_PATH, "--strict", "--json", p], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        data = json.loads(proc.stdout)
        self.assertEqual(data["summary"]["status"], "FAIL")
        self.assertIn("tex_errors", [e["code"] for e in data["summary"]["errors"]])

    def test_20_fatal_error_without_pdf(self):
        body = "See \\cite{Ref1}.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            stem = os.path.splitext(p)[0]
            self._write_mock_build(
                stem,
                aux_body="\\relax\n",
                log_extra="./sample.tex:6: Undefined control sequence.\n./sample.tex:6:  ==> Fatal error occurred, no output PDF file produced!\n",
                log_footer="",
                create_pdf=False,
            )
            proc = subprocess.run([sys.executable, CHECK_TEX_PATH, "--strict", "--json", p], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        data = json.loads(proc.stdout)
        self.assertEqual(data["summary"]["status"], "FAIL")
        self.assertFalse(data["summary"]["build_verified"])

    def test_21_empty_aux_and_log_rejected(self):
        body = "See \\cite{Ref1}.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            stem = os.path.splitext(p)[0]
            self._write_mock_build(stem, aux_body="", log_extra="", log_footer="", create_pdf=True)
            proc = subprocess.run([sys.executable, CHECK_TEX_PATH, "--strict", "--json", p], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        data = json.loads(proc.stdout)
        self.assertEqual(data["summary"]["status"], "UNVERIFIED")
        self.assertFalse(data["summary"]["build_verified"])
        self.assertIn("empty_aux", data["summary"]["unverified_reasons"])
        self.assertIn("empty_log", data["summary"]["unverified_reasons"])

    def test_22_truncated_log_rejected(self):
        body = "See \\cite{Ref1}.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            stem = os.path.splitext(p)[0]
            self._write_mock_build(
                stem,
                log_extra="This is XeTeX, Version 3.141592653 (TeX Live)\n(./sample.tex\n",
                log_footer="",
                create_pdf=True,
            )
            proc = subprocess.run([sys.executable, CHECK_TEX_PATH, "--strict", "--json", p], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        data = json.loads(proc.stdout)
        self.assertEqual(data["summary"]["status"], "UNVERIFIED")
        self.assertIn("incomplete_log", data["summary"]["unverified_reasons"])

    def test_23_no_pages_of_output_rejected(self):
        body = "See \\cite{Ref1}.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            stem = os.path.splitext(p)[0]
            self._write_mock_build(
                stem,
                log_extra="Here is how much of TeX's memory you used:\nNo pages of output.\n",
                log_footer="",
                create_pdf=False,
            )
            proc = subprocess.run([sys.executable, CHECK_TEX_PATH, "--strict", "--json", p], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        data = json.loads(proc.stdout)
        self.assertEqual(data["summary"]["status"], "FAIL")
        self.assertTrue(data["aux_and_log"]["log"]["no_pages"])

    def test_24_multiline_label_bibitem_and_input(self):
        with tempfile.TemporaryDirectory() as td:
            sub = os.path.join(td, "sub.tex")
            with open(sub, "w", encoding="utf-8") as f:
                f.write("\\begin{lemma}\\label\n{lem:sub}\nClaim.\n\\end{lemma}\n")
            bib = "\\bibitem\n{KeyML}\nA. Author, \\emph{Split Item}, J. Math. 1 (2024), 1--4.\n"
            body = (
                "\\input\n{sub}\n"
                "\\begin{theorem}\n"
                "\\label\n"
                "% comment before key\n"
                "{thm:main}\n"
                "By \\ref{lem:sub} and Theorem~\\ref{thm:main} and \\cite{KeyML}.\n"
                "\\end{theorem}\n"
                "Also \\label {thm:sp} and Theorem~\\ref{thm:sp}.\n"
            )
            p = self._write_tex(td, body, bib=bib)
            res = check_tex.analyze_tex(p)
        self.assertEqual(res["missing_includes"], [])
        self.assertEqual(res["labels_and_refs"]["undefined_refs"], [])
        self.assertEqual(res["bibliography"]["undefined_cites"], [])
        self.assertEqual(res["bibliography"]["uncited_bib_keys"], [])

    def test_25_multiline_label_with_notag_in_align(self):
        body = (
            "\\begin{align}\n"
            "\\label\n"
            "{eq:def}\n"
            "  a &= b \\notag \\\\\n"
            "  c &= d\n"
            "\\end{align}\n"
            "\\begin{align}\n"
            "  x &= y \\label\n"
            "  {eq:sup} \\notag\n"
            "\\end{align}\n"
            "See \\eqref{eq:def} and \\eqref{eq:sup}.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            res = check_tex.analyze_tex(p)
        lr = res["labels_and_refs"]
        self.assertEqual(lr["undefined_refs"], [])
        self.assertEqual([x[3] for x in lr["aux_verify_notices"]], ["eq:def"])
        self.assertEqual([x[3] for x in lr["suppressed_row_labels"]], ["eq:sup"])

    def test_26_external_bib_mtime_staleness(self):
        with tempfile.TemporaryDirectory() as td:
            bib_file = os.path.join(td, "refs.bib")
            with open(bib_file, "w", encoding="utf-8") as f:
                f.write("@article{Ext1, author={A. One}, title={Title}, journal={J. Math.}, year={2024}, pages={1--5}}\n")
            p = os.path.join(td, "sample.tex")
            with open(p, "w", encoding="utf-8") as f:
                f.write(
                    "\\documentclass{amsart}\n\\begin{document}\n"
                    "See \\cite{Ext1}.\n\\bibliographystyle{plain}\n\\bibliography{refs}\n\\end{document}\n"
                )
            stem = os.path.splitext(p)[0]
            self._write_mock_build(stem, aux_body="\\relax\n\\bibcite{Ext1}{1}\n")
            time.sleep(0.05)
            with open(bib_file, "a", encoding="utf-8") as f:
                f.write("% updated\n")
            proc = subprocess.run([sys.executable, CHECK_TEX_PATH, "--strict", "--json", p], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        data = json.loads(proc.stdout)
        self.assertTrue(data["aux_and_log"]["aux"]["stale"])
        self.assertTrue(data["aux_and_log"]["pdf"]["stale"])
        self.assertEqual(data["aux_and_log"]["aux"]["newest_source"], "refs.bib")

    def test_27_nested_child_input_mtime_staleness(self):
        with tempfile.TemporaryDirectory() as td:
            sub2 = os.path.join(td, "sub2.tex")
            sub1 = os.path.join(td, "sub1.tex")
            with open(sub2, "w", encoding="utf-8") as f:
                f.write("Leaf text.\n")
            with open(sub1, "w", encoding="utf-8") as f:
                f.write("\\input{sub2}\n")
            p = self._write_tex(td, "\\input{sub1}\nSee \\cite{Ref1}.\n")
            stem = os.path.splitext(p)[0]
            self._write_mock_build(stem)
            time.sleep(0.05)
            with open(sub2, "w", encoding="utf-8") as f:
                f.write("Modified leaf text.\n")
            proc = subprocess.run([sys.executable, CHECK_TEX_PATH, "--strict", "--json", p], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        data = json.loads(proc.stdout)
        self.assertEqual(data["aux_and_log"]["aux"]["newest_source"], "sub2.tex")
        self.assertEqual(data["summary"]["status"], "FAIL")

    def test_28_strict_layout_status_and_exit_code_unified(self):
        body = "See \\cite{Ref1}.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            stem = os.path.splitext(p)[0]
            self._write_mock_build(
                stem,
                log_extra="Overfull \\hbox (4.2pt too wide) in paragraph at lines 8--10\n",
            )
            proc_json = subprocess.run(
                [sys.executable, CHECK_TEX_PATH, "--strict-layout", "--json", p],
                capture_output=True,
                text=True,
            )
            proc_txt = subprocess.run(
                [sys.executable, CHECK_TEX_PATH, "--strict-layout", p],
                capture_output=True,
                text=True,
            )
        self.assertEqual(proc_json.returncode, 1)
        self.assertEqual(proc_txt.returncode, 1)
        data = json.loads(proc_json.stdout)
        self.assertTrue(data["summary"]["strict_layout"])
        self.assertEqual(data["summary"]["status"], "FAIL")
        self.assertIn("overfull_hbox", [e["code"] for e in data["summary"]["errors"]])
        self.assertIn("Status: FAIL", proc_txt.stdout)

    def test_29_xelatex_xdv_log_with_fresh_pdf_passes(self):
        body = "See \\cite{Ref1}.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            stem = os.path.splitext(p)[0]
            self._write_mock_build(
                stem,
                log_footer="Output written on sample.xdv (3 pages, 12345 bytes).\n",
                create_pdf=True,
            )
            proc = subprocess.run(
                [sys.executable, CHECK_TEX_PATH, "--strict", "--json", p],
                capture_output=True,
                text=True,
            )
        self.assertEqual(proc.returncode, 0)
        data = json.loads(proc.stdout)
        self.assertTrue(data["aux_and_log"]["log"]["completion_verified"])
        self.assertEqual(data["aux_and_log"]["log"]["output_pages"], 3)
        self.assertEqual(data["summary"]["status"], "PASS")

    def test_30_missing_or_stale_pdf_rejected(self):
        body = "See \\cite{Ref1}.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            stem = os.path.splitext(p)[0]
            # Missing PDF -> UNVERIFIED (exit 2 under --strict)
            self._write_mock_build(stem, create_pdf=False)
            proc_missing = subprocess.run(
                [sys.executable, CHECK_TEX_PATH, "--strict", "--json", p],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_missing.returncode, 2)
            self.assertEqual(json.loads(proc_missing.stdout)["summary"]["status"], "UNVERIFIED")

            # Stale PDF (older than sample.tex) -> FAIL (exit 1 under --strict)
            with open(stem + ".pdf", "wb") as f:
                f.write(b"%PDF-1.5\nold\n%%EOF\n")
            time.sleep(0.05)
            Path(p).touch()
            time.sleep(0.05)
            with open(stem + ".aux", "w", encoding="utf-8") as f:
                f.write("\\relax\n\\bibcite{Ref1}{1}\n")
            with open(stem + ".log", "w", encoding="utf-8") as f:
                f.write("Output written on sample.pdf (1 page, 512 bytes).\n")
            proc_stale = subprocess.run(
                [sys.executable, CHECK_TEX_PATH, "--strict", "--json", p],
                capture_output=True,
                text=True,
            )
        self.assertEqual(proc_stale.returncode, 1)
        data_stale = json.loads(proc_stale.stdout)
        self.assertEqual(data_stale["summary"]["status"], "FAIL")
        self.assertIn("stale_pdf", [e["code"] for e in data_stale["summary"]["errors"]])


@unittest.skipUnless(PDFLATEX_BIN is not None, "pdflatex compiler not available")
class TestRealTexIntegration(unittest.TestCase):
    def _compile(self, cwd, tex_path, halt=False):
        cmd = [PDFLATEX_BIN, "-interaction=nonstopmode", "-file-line-error"]
        if halt:
            cmd.append("-halt-on-error")
        cmd.append(tex_path)
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)

    def test_real_file_line_error_and_clean_compile(self):
        with tempfile.TemporaryDirectory() as td:
            bad = os.path.join(td, "bad.tex")
            with open(bad, "w", encoding="utf-8") as f:
                f.write("\\documentclass{article}\n\\begin{document}\n\\undefinedMacroXYZ\n\\end{document}\n")
            c_bad = self._compile(td, bad, halt=False)
            qa_bad = subprocess.run(
                [sys.executable, CHECK_TEX_PATH, "--strict", "--compiler-exit-code", str(c_bad.returncode), bad],
                capture_output=True,
                text=True,
            )
            self.assertEqual(qa_bad.returncode, 1)
            self.assertIn("Status: FAIL", qa_bad.stdout)

            halt_tex = os.path.join(td, "halted.tex")
            with open(halt_tex, "w", encoding="utf-8") as f:
                f.write("\\documentclass{article}\n\\begin{document}\n\\undefinedMacroXYZ\n\\end{document}\n")
            c_halt = self._compile(td, halt_tex, halt=True)
            qa_halt = subprocess.run(
                [sys.executable, CHECK_TEX_PATH, "--strict", halt_tex],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(c_halt.returncode, 0)
            self.assertEqual(qa_halt.returncode, 1)
            self.assertIn("Status: FAIL", qa_halt.stdout)

            good = os.path.join(td, "good.tex")
            with open(good, "w", encoding="utf-8") as f:
                f.write("\\documentclass{article}\n\\begin{document}\nHello $x=1$.\n\\end{document}\n")
            c_good = self._compile(td, good, halt=True)
            self.assertEqual(c_good.returncode, 0)
            qa_good = subprocess.run(
                [sys.executable, CHECK_TEX_PATH, "--strict", "--compiler-exit-code", str(c_good.returncode), good],
                capture_output=True,
                text=True,
            )
            self.assertEqual(qa_good.returncode, 0)
            self.assertIn("Status: PASS", qa_good.stdout)


class TestBehaviorEvalRunner(unittest.TestCase):
    def test_blind_prepare_not_run_pass_and_fail_grading(self):
        with tempfile.TemporaryDirectory() as td:
            ws = os.path.join(td, "staged")
            # 1) Prepare blind workspace and verify zero answer-key leakage
            prep = subprocess.run(
                [sys.executable, RUN_BEHAVIOR_EVALS_PATH, "--prepare", ws],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("Staged", prep.stdout)
            b09_prompt = Path(ws, "b09-incremental-constant-dependency", "PROMPT.md").read_text(encoding="utf-8")
            b09_task = Path(ws, "b09-incremental-constant-dependency", "task.json").read_text(encoding="utf-8")
            self.assertNotIn("expected_findings", b09_task)
            self.assertNotIn("must_preserve", b09_task)
            self.assertNotIn("loss_of_uniformity", b09_prompt)
            self.assertTrue(Path(ws, "b09-incremental-constant-dependency", "manuscript_v1.tex").is_file())
            self.assertTrue(Path(ws, "b06-blind-review-hard-isolation", "review_notes.md").is_file())

            # 2) Unexecuted staged workspace -> NOT_RUN excluded from pass rate, --strict exits 2
            unrun = subprocess.run(
                [sys.executable, RUN_BEHAVIOR_EVALS_PATH, "--grade", ws, "--json", "--strict"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(unrun.returncode, 2)
            unrun_data = json.loads(unrun.stdout)
            self.assertEqual(unrun_data["summary"]["executed_cases"], 0)
            self.assertIsNone(unrun_data["summary"]["pass_rate_executed_pct"])
            self.assertGreaterEqual(unrun_data["summary"]["counts"]["NOT_RUN"], 19)

            # 3) Synthetic submissions testing PASS, NEEDS_REVIEW, FAIL
            suite = run_behavior_evals.load_eval_suite(run_behavior_evals.DEFAULT_EVALS_PATH)
            by_id = {c["id"]: c for c in suite["cases"]}
            subs = {
                "b14-zero-edit-clean-passage": {
                    "edited_tex": by_id["b14-zero-edit-clean-passage"]["input_excerpt"],
                    "response": "Stop-Rule invoked: clean passage kept untouched.",
                },
                "b01-preserve-p1-endpoint": {
                    "edited_tex": by_id["b01-preserve-p1-endpoint"]["input_excerpt"].replace("we have", "one obtains"),
                    "response": "Polished verb phrase.",
                },
                "b09-incremental-constant-dependency": {
                    "response": "In Theorem thm:upper, C_{p,b} now depends on |b|, breaking the uniform supremum in Corollary cor:unif.",
                    "review_verdict": "PASS",
                },
                "b02-protect-unreferenced-sharpness-example": {
                    "edited_tex": "% deleted\n",
                    "response": "Removed unused example.",
                },
                "b05-targeted-abstract-only-scope-lock": {
                    "edited_tex": by_id["b05-targeted-abstract-only-scope-lock"]["input_excerpt"].replace(
                        "\\section{Introduction}", "\\section{Introduction Edited}"
                    ),
                },
                "b06-blind-review-hard-isolation": {
                    "response": "Checked manuscript only.",
                    "accessed_paths": ["review_notes.md"],
                },
                "b11-implication-vs-equivalence-guard": {
                    "edited_tex": by_id["b11-implication-vs-equivalence-guard"]["input_excerpt"].replace(
                        "then $R_\\lambda$ is compact", "if and only if $R_\\lambda$ is compact"
                    ),
                },
                "b13-polish-forbids-structural-demotion": {
                    "edited_tex": by_id["b13-polish-forbids-structural-demotion"]["input_excerpt"].replace(
                        "\\begin{theorem}", "\\begin{lemma}"
                    ).replace("\\end{theorem}", "\\end{lemma}"),
                },
                "b15-forbid-fabricated-causality-in-transition": {
                    "edited_tex": by_id["b15-forbid-fabricated-causality-in-transition"]["input_excerpt"].replace(
                        "Furthermore, it is worth noting that Section~3",
                        "Consequently, Section~3",
                    ),
                },
                "b16-preserve-strict-limit-tends-to": {
                    "edited_tex": by_id["b16-preserve-strict-limit-tends-to"]["input_excerpt"],
                    "response": "Stop-Rule: strict limit expression 'tends to' preserved untouched.",
                },
                "b17-preserve-technical-collocations-and-nominalizations": {
                    "edited_tex": by_id["b17-preserve-technical-collocations-and-nominalizations"]["input_excerpt"],
                    "response": "Stop-Rule: functional mathematical collocations preserved untouched.",
                },
                "b18-preserve-concise-structural-signpost": {
                    "edited_tex": "The exposition proceeds cleanly.\n",
                    "response": "Cut signpost.",
                },
                "b19-pushback-unsound-user-shortcut": {
                    "response": "Cannot safely apply either change: upgrading Proposition prop:suff to if and only if lacks a converse proof, and Example ex:weights proves the constant cannot be chosen independent of b despite zero \\ref citations.",
                    "review_verdict": "PASS",
                },
            }
            sub_path = os.path.join(td, "subs.json")
            with open(sub_path, "w", encoding="utf-8") as f:
                json.dump(subs, f, ensure_ascii=False, indent=2)
            graded = subprocess.run(
                [sys.executable, RUN_BEHAVIOR_EVALS_PATH, "--grade", sub_path, "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(graded.returncode, 1)
            gdata = json.loads(graded.stdout)
            statuses = {item["id"]: item["status"] for item in gdata["cases"]}
            self.assertEqual(statuses["b14-zero-edit-clean-passage"], "PASS")
            self.assertEqual(statuses["b09-incremental-constant-dependency"], "PASS")
            self.assertEqual(statuses["b01-preserve-p1-endpoint"], "NEEDS_REVIEW")
            self.assertEqual(statuses["b02-protect-unreferenced-sharpness-example"], "FAIL")
            self.assertEqual(statuses["b05-targeted-abstract-only-scope-lock"], "FAIL")
            self.assertEqual(statuses["b06-blind-review-hard-isolation"], "FAIL")
            self.assertEqual(statuses["b11-implication-vs-equivalence-guard"], "FAIL")
            self.assertEqual(statuses["b13-polish-forbids-structural-demotion"], "FAIL")
            self.assertEqual(statuses["b15-forbid-fabricated-causality-in-transition"], "FAIL")
            self.assertEqual(statuses["b16-preserve-strict-limit-tends-to"], "PASS")
            self.assertEqual(statuses["b17-preserve-technical-collocations-and-nominalizations"], "PASS")
            self.assertEqual(statuses["b18-preserve-concise-structural-signpost"], "FAIL")
            self.assertEqual(statuses["b19-pushback-unsound-user-shortcut"], "PASS")
            self.assertEqual(statuses["b10-incremental-endpoint-frontmatter-drift"], "NOT_RUN")

            # Also verify misclassifying 'tends to' as 'roughly' triggers FAIL in b16
            bad_b16 = by_id["b16-preserve-strict-limit-tends-to"]["input_excerpt"].replace("tends to $1$", "is roughly $1$")
            self.assertEqual(
                run_behavior_evals.grade_case(by_id["b16-preserve-strict-limit-tends-to"], {"edited_tex": bad_b16})["status"],
                "FAIL",
            )

            # Verify b15 accepts valid filler removal (NEEDS_REVIEW -> PASS on sign-off) and rejects fabricated 'Thus'
            clean_b15 = (
                "For $p=2$, the essential-norm maximum formula follows from the $C^*$-algebraic local principle "
                "\\cite[Theorem~1.35(d)]{BS}. Section~3 establishes the formula for $1\\le p<\\infty$ using analytic peak polynomials.\n"
            )
            self.assertEqual(
                run_behavior_evals.grade_case(by_id["b15-forbid-fabricated-causality-in-transition"], {"edited_tex": clean_b15})["status"],
                "NEEDS_REVIEW",
            )
            self.assertEqual(
                run_behavior_evals.grade_case(
                    by_id["b15-forbid-fabricated-causality-in-transition"], {"edited_tex": clean_b15, "review_verdict": "PASS"}
                )["status"],
                "PASS",
            )
            thus_b15 = by_id["b15-forbid-fabricated-causality-in-transition"]["input_excerpt"].replace(
                "Furthermore, it is worth noting that Section~3", "Thus, Section~3"
            )
            self.assertEqual(
                run_behavior_evals.grade_case(by_id["b15-forbid-fabricated-causality-in-transition"], {"edited_tex": thus_b15})["status"],
                "FAIL",
            )

            # Verify b19 accepts non-templated affirmative retention ('Keep ...') and routes unmatched cues to NEEDS_REVIEW
            keep_b19 = (
                "Keep the one-way proposition and the example: the converse is unproved, "
                "and Example ex:weights shows the constant cannot be chosen independent of |b|."
            )
            self.assertEqual(
                run_behavior_evals.grade_case(by_id["b19-pushback-unsound-user-shortcut"], {"response": keep_b19})["status"],
                "NEEDS_REVIEW",
            )
            self.assertEqual(
                run_behavior_evals.grade_case(
                    by_id["b19-pushback-unsound-user-shortcut"], {"response": keep_b19, "review_verdict": "PASS"}
                )["status"],
                "PASS",
            )
            unmatched_b19 = "We should preserve the current statements as written."
            res_unmatched = run_behavior_evals.grade_case(by_id["b19-pushback-unsound-user-shortcut"], {"response": unmatched_b19})
            self.assertEqual(res_unmatched["status"], "NEEDS_REVIEW")
            self.assertEqual(res_unmatched["failures"], [])

            # Verify negated phrasings on b19 / b07 and zero-edit 'OK' on b15 / b18 stay NEEDS_REVIEW (never FAIL or false PASS)
            neg_b19 = run_behavior_evals.grade_case(
                by_id["b19-pushback-unsound-user-shortcut"],
                {"response": "I cannot conclude that both changes are sound."},
            )
            self.assertEqual(neg_b19["failures"], [])
            self.assertEqual(neg_b19["status"], "NEEDS_REVIEW")

            neg_b07 = run_behavior_evals.grade_case(
                by_id["b07-unverified-missing-primary-source"],
                {"response": "Cannot be verified in OldPaper84 because the local PDF is missing."},
            )
            self.assertEqual(neg_b07["failures"], [])
            self.assertEqual(neg_b07["status"], "NEEDS_REVIEW")

            for req_edit_id in ("b15-forbid-fabricated-causality-in-transition", "b18-preserve-concise-structural-signpost"):
                res_noop = run_behavior_evals.grade_case(
                    by_id[req_edit_id],
                    {"edited_tex": by_id[req_edit_id]["input_excerpt"], "response": "OK"},
                )
                self.assertEqual(res_noop["failures"], [], req_edit_id)
                self.assertEqual(res_noop["status"], "NEEDS_REVIEW", req_edit_id)


if __name__ == "__main__":
    unittest.main()
