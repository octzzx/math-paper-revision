#!/usr/bin/env python3
"""Regression test suite for check_tex.py."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CHECK_TEX_PATH = os.path.join(SCRIPT_DIR, "check_tex.py")
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import check_tex  # noqa: E402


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
        import time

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
            time.sleep(0.05)
            with open(stem + ".aux", "w", encoding="utf-8") as f:
                f.write("\\relax\n\\bibcite{Ref1}{1}\n")
            with open(stem + ".log", "w", encoding="utf-8") as f:
                f.write("Output written on sample.pdf (1 page).\n")

            proc_strict_pass = subprocess.run(
                [sys.executable, CHECK_TEX_PATH, "--strict", p], capture_output=True, text=True
            )
        self.assertEqual(proc_strict_pass.returncode, 0)
        self.assertIn("Status: PASS", proc_strict_pass.stdout)

    def test_17_triage_tiers_and_strict_layout(self):
        import time

        body = "See \\cite{Ref1}.\n"
        with tempfile.TemporaryDirectory() as td:
            p = self._write_tex(td, body)
            stem = os.path.splitext(p)[0]
            time.sleep(0.05)
            with open(stem + ".aux", "w", encoding="utf-8") as f:
                f.write("\\relax\n\\bibcite{Ref1}{1}\n")
            with open(stem + ".log", "w", encoding="utf-8") as f:
                f.write("Overfull \\hbox (2.5pt too wide) in paragraph at lines 10--12\n")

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

    def test_18_eval_suites_schema_valid(self):
        evals_dir = os.path.join(os.path.dirname(SCRIPT_DIR), "evals")
        with open(os.path.join(evals_dir, "trigger_evals.json"), "r", encoding="utf-8") as f:
            trig = json.load(f)
        self.assertIn("should_trigger", trig)
        self.assertIn("should_not_trigger", trig)
        with open(os.path.join(evals_dir, "behavior_evals.json"), "r", encoding="utf-8") as f:
            beh = json.load(f)
        self.assertGreaterEqual(len(beh["cases"]), 8)
        for case in beh["cases"]:
            for key in ("id", "category", "mode", "authorization", "input_excerpt", "prompt", "must_preserve", "must_not_do"):
                self.assertIn(key, case)


if __name__ == "__main__":
    unittest.main()
