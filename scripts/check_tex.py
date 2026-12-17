#!/usr/bin/env python3
"""Deterministic heuristic LaTeX QA linter for proof-based mathematics papers.

Note on scope: This is a fast, read-only syntactic checker (not a full TeX
macro expander). Report findings as automated static diagnostics alongside
manual mathematical verification and compiled .aux/.log files.

Checks (read-only):
  1. Recursively expands all \\input / \\include commands inline at their exact
     character position on each line, supporting legitimate repeated includes
     while breaking true include cycles and reporting missing files.
  2. Protects \\verb*?|<content>| before odd-backslash comment stripping, and
     skips verbatim-like environments including starred forms (e.g. verbatim*,
     lstlisting*) detected only from uncommented text.
  3. Stops body/bib parsing at top-level \\end{document} (brace-depth 0) and
     excludes \\begin{thebibliography}...\\end{thebibliography} and single
     \\bibliography{...}/\\printbibliography commands at the token level without
     dropping text or \\section{\\appendix...} on the same or later lines.
  4. Audits Abstract with formula-aware word counting (each inline/display math
     span counts as 1 effective unit alongside pure prose words), \\cite,
     internal \\ref, Theorem/Lemma mentions with space or ~, and display math.
  5. Tokenizes display math (\\[...\\], $$, equation/align/alignat/gather/
     multline/flalign/eqnarray and starred variants), inner math blocks
     (aligned/gathered/cases/split/...), \\label, \\tag, \\nonumber/\\notag,
     and row breaks (\\\\[len] without false \\[ detection) in exact source
     order, distinguishing deferred block-start labels before \\notag rows from
     truly suppressed labels when no downstream resolution is possible.
  6. Cross-checks \\cite keys against inline \\bibitem and external .bib files
     (undefined citations, uncited bib entries, duplicates, preprint-only vs.
     intentional dual-version entries), and exports all \\cite locators with
     --list-cites for primary-source PDF verification.
  7. Audits preamble custom macro consistency (detecting raw bypasses of defined
     0-arg space/symbol macros, 1-arg norm macros, and \\DeclareMathOperator
     commands) plus symbol, domain-operator, and UK/US spelling drift.
  8. Inspects companion .aux and .log files (auto-detected or via --aux/--log)
     when present to resolve deferred \\notag block labels, flag stale .aux/.log,
     and summarize TeX errors, undefined/duplicate warnings, Overfull \\hbox,
     and missing characters.
  9. Checks submission readiness and text hygiene: ASCII filename & 7-bit ASCII
     source safety (categorized by body vs. Latin diacritics), balanced curly
     braces, cross-line repeated words outside math, a/an article mismatches,
     bare \\cite as grammatical subject, comma-splice/grammar slips
     (grammar_splices), prose cadence hotspots (give-clusters & repeated
     openers), UK/US spelling drift in main body, inline \\bibitem trailing
     periods / single-hyphen page ranges / Paper No. vs. Article drift /
     upright macros inside \\emph{$...$}, and key frontmatter metadata
     (\\email, \\subjclass, \\keywords, \\thanks).
"""

import argparse
import bisect
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict

SINGLE_EQ_ENVS = {"equation", "multline"}
MULTI_EQ_ENVS = {"align", "flalign", "gather", "eqnarray", "alignat", "xalignat", "xxalignat"}
STARRED_SINGLE_ENVS = {"equation*", "multline*"}
STARRED_MULTI_ENVS = {"align*", "flalign*", "gather*", "eqnarray*", "alignat*", "xalignat*", "xxalignat*"}
ALL_OUTER_EQ_ENVS = SINGLE_EQ_ENVS | MULTI_EQ_ENVS | STARRED_SINGLE_ENVS | STARRED_MULTI_ENVS
INNER_MATH_ENVS = {
    "aligned", "alignedat", "split", "cases", "dcases", "rcases",
    "matrix", "pmatrix", "bmatrix", "vmatrix", "Vmatrix", "smallmatrix",
    "array", "subarray", "gathered",
}
EQREF_ALLOWED_ENVS = SINGLE_EQ_ENVS | MULTI_EQ_ENVS | {"subequations"}

TOKEN_RE = re.compile(
    r"\\(?P<beginend>begin|end)\s*\{\s*(?P<env>[a-zA-Z*]+)\s*\}"
    r"|\\label\s*\{(?P<label>[^}]+)\}"
    r"|(?P<nonum>\\(?:nonumber|notag)\b)"
    r"|(?P<tag>\\tag\*?\s*(?:\{[^}]*\}|\([^)]*\)))"
    r"|(?P<rowbreak>\\\\(?:\s*\[[^\]]*\])?)"
    r"|(?P<dopen>\\\[)"
    r"|(?P<dclose>\\\])"
    r"|(?P<ddollar>(?<!\\)\$\$)"
)

BIB_CMD_RE = re.compile(
    r"(?P<beginthebib>\\begin\s*\{thebibliography\}(?:\s*\{[^}]*\})?)"
    r"|(?P<endthebib>\\end\s*\{thebibliography\})"
    r"|(?P<bibcmd>\\(?:bibliography\s*\{[^}]*\}|printbibliography(?:\s*\[[^\]]*\])?))"
)

VERBATIM_BEGIN_RE = re.compile(r"\\begin\s*\{((?:verbatim|lstlisting|minted|comment)\*?)\}")

FILE_LINE_ERROR_RE = re.compile(
    r"^(?P<file>(?:[A-Za-z]:[/\\])?[^:\n]+):(?P<line>\d+):\s*(?P<msg>"
    r"==>\s*Fatal error occurred.*"
    r"|Undefined control sequence.*"
    r"|(?:LaTeX|Package\s+[^:\n]+?|Class\s+[^:\n]+?|pdfTeX|XeTeX|LuaTeX)\s+Error:.*"
    r"|Missing\s+.+?\s+inserted.*"
    r"|Missing number,\s*treated as zero.*"
    r"|Illegal unit of measure.*"
    r"|Dimension too large.*"
    r"|Extra\s+.+"
    r"|Too many\s+.+"
    r"|Emergency stop.*"
    r"|Runaway argument.*"
    r"|Misplaced\s+.+"
    r"|Double\s+(?:sub|super)script.*"
    r"|Display math should end with.*"
    r"|Bad math environment delimiter.*"
    r"|Argument of\s+.+?\s+has an extra.*"
    r"|Paragraph ended before\s+.+?\s+was complete.*"
    r"|File ended while scanning.*"
    r"|Text line contains an invalid character.*"
    r"|Use of\s+.+?\s+doesn't match its definition.*"
    r"|Undefined color.*"
    r"|Cannot determine size of graphic.*"
    r"|Unable to load picture or PDF file.*"
    r"|I can't find file.*"
    r"|File\s+.+?\s+not found.*"
    r"|Command\s+.+?\s+already defined.*"
    r"|Environment\s+.+?\s+undefined.*"
    r"|Something's wrong--perhaps a missing \\item.*"
    r"|There's no line here to end.*"
    r"|Math formula deleted:.*"
    r")$",
    re.I,
)

FATAL_LOG_RE = re.compile(
    r"(?:\bFatal error occurred\b|!\s*Emergency stop\b|\bno output PDF file produced\b|^No\s+pages\s+of\s+output\.)",
    re.I,
)

NO_PAGES_RE = re.compile(r"^No\s+pages\s+of\s+output\.", re.I)

GENERIC_FILE_LINE_DIAG_RE = re.compile(
    r"^(?P<file>(?:[A-Za-z]:[/\\]|\.{0,2}/)?[^\s:()]+\.(?:tex|sty|cls|bbl|bib|def|clo|cfg|ltx|fd|aux|toc|out)):(?P<line>\d+):\s*(?P<msg>\S.*)$"
)

OUTPUT_WRITTEN_RE = re.compile(
    r"Output\s+written\s+on\s+.+?\.(?:pdf|xdv|dvi)\s*\(\s*([1-9]\d*)\s+pages?\b",
    re.I | re.S,
)

CITE_CMD_PREFIX_RE = re.compile(
    r"\\(?P<cmd>(?:no|text|paren|auto)?cite(?:t|p|author|year|alp)?)\*?(?![A-Za-z])"
)

CITE_RE = re.compile(
    r"\\(?P<cmd>(?:no|text|paren|auto)?cite(?:t|p|author|year|alp)?)\*?(?:\s*\[[^\]]*\]){0,2}\s*\{(?P<keys>[^}]+)\}"
)

CITE_DETAIL_RE = re.compile(
    r"\\(?P<cmd>(?:no|text|paren|auto)?cite(?:t|p|author|year|alp)?)\*?"
    r"(?P<opts>(?:\s*\[[^\]]*\]){0,2})\s*\{(?P<keys>[^}]+)\}"
)


def _make_row_locator(rows, default_file: str = "main.tex"):
    """Join row clean text and return (joined_text, offset_to_location_fn)."""
    if not rows:
        return "", (lambda _pos: (default_file, 0, ""))
    row_meta = [(fn, ln, clean) for fn, ln, clean, _ in rows]
    joined = "\n".join(clean for _, _, clean in row_meta)
    starts = [0]
    for nm in re.finditer(r"\n", joined):
        starts.append(nm.end())

    def _loc(pos: int):
        line_idx = max(0, bisect.bisect_right(starts, pos) - 1)
        if line_idx >= len(row_meta):
            line_idx = len(row_meta) - 1
        return row_meta[line_idx]

    return joined, _loc


def _iter_cite_calls(text: str):
    """Yield cite calls across multiline/nested optional brackets and multiline braces."""
    last_end = 0
    for m in CITE_CMD_PREFIX_RE.finditer(text):
        if m.start() < last_end:
            continue
        cur = m.end()
        locators = []
        for _ in range(2):
            opt, next_cur = _parse_optional_bracket(text, cur)
            if opt is None:
                break
            cleaned_opt = re.sub(r"\s+", " ", opt).strip()
            if cleaned_opt:
                locators.append(cleaned_opt)
            cur = next_cur
        keys_raw, end_pos = _parse_braced_group(text, cur)
        if keys_raw is None:
            continue
        last_end = end_pos
        yield {
            "start": m.start(),
            "end": end_pos,
            "cmd": m.group("cmd"),
            "locators": locators,
            "keys_raw": keys_raw,
        }


def _mask_cite_spans_preserving_newlines(text: str, token: str = "__REF__") -> str:
    """Replace full cite calls (including multiline/nested args) while preserving line numbers."""
    calls = list(_iter_cite_calls(text))
    if not calls:
        return text
    parts = []
    pos = 0
    for c in calls:
        parts.append(text[pos : c["start"]])
        span = text[c["start"] : c["end"]]
        parts.append(f" {token} " + ("\n" * span.count("\n")))
        pos = c["end"]
    parts.append(text[pos:])
    return "".join(parts)


def mask_verb_inline(line: str) -> str:
    """Mask \\verb*?|<content>| inline verbatim spans so tokens inside are ignored."""
    out = []
    i = 0
    n = len(line)
    while i < n:
        if line.startswith("\\verb", i) and (i + 5 < n):
            j = i + 5
            if j < n and line[j] == "*":
                j += 1
            if j < n and not line[j].isalpha():
                delim = line[j]
                end = line.find(delim, j + 1)
                if end != -1:
                    out.append(" " * (end + 1 - i))
                    i = end + 1
                    continue
        out.append(line[i])
        i += 1
    return "".join(out)


def strip_comments(line: str) -> str:
    """Remove unescaped LaTeX % comments (odd preceding backslashes preserve %)."""
    i = 0
    n = len(line)
    while i < n:
        if line[i] == "%":
            bs = 0
            j = i - 1
            while j >= 0 and line[j] == "\\":
                bs += 1
                j -= 1
            if bs % 2 == 0:
                return line[:i]
        i += 1
    return line


def _find_top_level_end_document(clean: str, brace_depth: int):
    """Return (idx_of_top_level_end_doc_or_None, updated_brace_depth)."""
    i = 0
    n = len(clean)
    end_tok = "\\end{document}"
    while i < n:
        ch = clean[i]
        if ch == "\\":
            if brace_depth == 0 and clean.startswith(end_tok, i):
                after = i + len(end_tok)
                if after >= n or not clean[after].isalpha():
                    return i, brace_depth
            i += 2
            continue
        if ch == "{":
            brace_depth += 1
        elif ch == "}":
            brace_depth = max(0, brace_depth - 1)
        i += 1
    return None, brace_depth


def _coalesce_split_commands(rows, cmd_specs, is_verbatim_flags=None):
    """Coalesce LaTeX commands whose [opt]/{arg} split across adjacent non-blank lines.

    Preserves exact 1-based line numbers by keeping the normalized single-line command
    on the starting row, clearing fully consumed continuation lines to "", and leaving
    any trailing text on the closing row.
    """
    if not rows or not cmd_specs:
        return list(rows)
    work = [list(r) for r in rows]
    alts = "|".join(re.escape(c) for c in sorted(cmd_specs, key=len, reverse=True))
    cmd_re = re.compile(r"\\(?P<cmd>" + alts + r")(?![A-Za-z])")
    n_rows = len(work)

    for i in range(n_rows):
        if is_verbatim_flags and is_verbatim_flags[i]:
            continue
        clean_i = work[i][2]
        if not clean_i or "\\" not in clean_i:
            continue
        fname_i = work[i][0]

        for m in cmd_re.finditer(clean_i):
            cmd = m.group("cmd")
            spec = cmd_specs[cmd]

            # 1) Check if this command call already finishes on line i
            cur_local = m.end()
            if spec.get("star") and cur_local < len(clean_i) and clean_i[cur_local] == "*":
                cur_local += 1
            local_ok = True
            for _ in range(spec.get("max_opts", 0)):
                opt_val, next_local = _parse_optional_bracket(clean_i, cur_local)
                if opt_val is None:
                    break
                cur_local = next_local
            arg_local, _ = _parse_braced_group(clean_i, cur_local)
            if arg_local is not None:
                continue
            if spec.get("paren_fallback"):
                j_p = cur_local
                while j_p < len(clean_i) and clean_i[j_p].isspace():
                    j_p += 1
                if j_p < len(clean_i) and clean_i[j_p] == "(" and ")" in clean_i[j_p + 1 :]:
                    continue
            # Do not cross unrelated complete non-brace tokens on the same line
            rem_i = clean_i[cur_local:]
            if rem_i.strip() and not rem_i.lstrip().startswith(("{", "[", "*")):
                continue

            # 2) Look ahead up to 6 adjacent lines in the same file (stop at blank line or verbatim)
            segs = [(i, m.start(), len(clean_i) - m.start())]
            parts = [clean_i[m.start() :]]
            for j in range(i + 1, min(i + 7, n_rows)):
                if is_verbatim_flags and is_verbatim_flags[j]:
                    break
                if work[j][0] != fname_i:
                    break
                if work[j][3].strip() == "":
                    break
                seg_clean = work[j][2]
                segs.append((j, 0, len(seg_clean)))
                parts.append(seg_clean)

            if len(segs) <= 1:
                continue

            combined = "\n".join(parts)
            first_end = len(parts[0])
            cur = len(m.group(0))
            star = ""
            if spec.get("star") and cur < len(combined) and combined[cur] == "*":
                star = "*"
                cur += 1
            opts = []
            for _ in range(spec.get("max_opts", 0)):
                opt_val, next_cur = _parse_optional_bracket(combined, cur)
                if opt_val is None:
                    break
                opts.append(re.sub(r"\s+", " ", opt_val).strip())
                cur = next_cur
            arg_val, end_pos = _parse_braced_group(combined, cur)
            if arg_val is None or end_pos <= first_end:
                continue

            arg_norm = re.sub(r"\s+", " ", arg_val).strip()
            opt_str = "".join(f"[{o}]" for o in opts)
            rebuilt = f"\\{cmd}{star}{opt_str}{{{arg_norm}}}"

            # Map end_pos back to (row_index, col_in_row)
            offset = 0
            end_row = i
            end_col = len(clean_i)
            for idx_seg, (r_idx, r_off, r_len) in enumerate(segs):
                seg_start = offset
                seg_end = seg_start + r_len
                if end_pos <= seg_end:
                    end_row = r_idx
                    end_col = r_off + (end_pos - seg_start)
                    break
                offset = seg_end + 1  # +1 for '\n'

            if end_row <= i:
                continue

            work[i][2] = clean_i[: m.start()] + rebuilt
            for k in range(i + 1, end_row):
                work[k][2] = ""
            work[end_row][2] = work[end_row][2][end_col:]
            break

    return [tuple(r) for r in work]


def load_tex_recursive(path: str, active_stack=None, missing_includes=None, cyclic_includes=None, state=None):
    """Expand \\input/\\include inline at exact character position with cycle guard.

    Tracks brace_depth and stops expansion immediately upon top-level
    \\end{document} (excluding macro definitions such as \\newcommand{...}{\\end{document}}),
    so post-\\end{document} lines are never expanded or reported as missing/cyclic.
    """
    if active_stack is None:
        active_stack = set()
    if missing_includes is None:
        missing_includes = []
    if cyclic_includes is None:
        cyclic_includes = []
    if state is None:
        state = {"brace_depth": 0, "ended_doc": False, "visited_files": []}
    visited = state.setdefault("visited_files", [])

    abs_path = os.path.realpath(path)
    if not os.path.isfile(abs_path) or abs_path in active_stack or state["ended_doc"]:
        return [], missing_includes, cyclic_includes

    if abs_path not in visited:
        visited.append(abs_path)
    active_stack = active_stack | {abs_path}
    base_dir = os.path.dirname(abs_path)
    rel_name = os.path.basename(abs_path)
    rows = []
    in_verbatim = None
    inc_re = re.compile(r"\\(?:input|include)\s*\{([^}]+)\}")

    file_rows = []
    verb_flags = []
    with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
        for idx, raw in enumerate(f, 1):
            raw_line = raw.rstrip("\n")
            if in_verbatim is not None:
                if re.search(rf"\\end\s*\{{{re.escape(in_verbatim)}\}}", raw_line):
                    in_verbatim = None
                file_rows.append((rel_name, idx, "", raw_line))
                verb_flags.append(True)
                continue

            clean = strip_comments(mask_verb_inline(raw_line))
            m_vb = VERBATIM_BEGIN_RE.search(clean)
            if m_vb:
                venv = m_vb.group(1)
                if not re.search(rf"\\end\s*\{{{re.escape(venv)}\}}", clean[m_vb.end() :]):
                    in_verbatim = venv
                file_rows.append((rel_name, idx, clean[: m_vb.start()], raw_line))
                verb_flags.append(True)
                continue

            file_rows.append((rel_name, idx, clean, raw_line))
            verb_flags.append(False)

    file_rows = _coalesce_split_commands(
        file_rows,
        {
            "input": {"star": False, "max_opts": 0, "paren_fallback": False},
            "include": {"star": False, "max_opts": 0, "paren_fallback": False},
        },
        is_verbatim_flags=verb_flags,
    )

    for (rel_name, idx, clean, raw_line), is_v in zip(file_rows, verb_flags):
        if state["ended_doc"]:
            break
        if is_v:
            if clean:
                ed_idx, state["brace_depth"] = _find_top_level_end_document(clean, state["brace_depth"])
                if ed_idx is not None:
                    if ed_idx > 0:
                        rows.append((rel_name, idx, clean[:ed_idx], raw_line))
                    rows.append((rel_name, idx, "\\end{document}", raw_line))
                    state["ended_doc"] = True
                    break
            rows.append((rel_name, idx, clean, raw_line))
            continue

        ed_idx, new_depth = _find_top_level_end_document(clean, state["brace_depth"])
        if ed_idx is not None:
            effective = clean[:ed_idx]
            ended_here = True
        else:
            effective = clean
            state["brace_depth"] = new_depth
            ended_here = False

        matches = list(inc_re.finditer(effective))
        if not matches:
            if effective or not ended_here:
                rows.append((rel_name, idx, effective, raw_line))
        else:
            pos = 0
            for m_inc in matches:
                if state["ended_doc"]:
                    break
                prefix = effective[pos : m_inc.start()]
                if prefix:
                    rows.append((rel_name, idx, prefix, raw_line))
                target = m_inc.group(1).strip()
                target_tex = target if target.endswith(".tex") else target + ".tex"
                cand = os.path.join(base_dir, target_tex)
                if not os.path.isfile(cand):
                    cand_raw = os.path.join(base_dir, target)
                    if os.path.isfile(cand_raw):
                        cand = cand_raw
                    else:
                        missing_includes.append((rel_name, idx, target))
                        pos = m_inc.end()
                        continue
                real_cand = os.path.realpath(cand)
                if real_cand in active_stack:
                    cyclic_includes.append((rel_name, idx, target))
                else:
                    sub_rows, _, _ = load_tex_recursive(real_cand, active_stack, missing_includes, cyclic_includes, state)
                    rows.extend(sub_rows)
                pos = m_inc.end()
            suffix = effective[pos:]
            if suffix and not state["ended_doc"]:
                rows.append((rel_name, idx, suffix, raw_line))

        if ended_here and not state["ended_doc"]:
            rows.append((rel_name, idx, "\\end{document}", raw_line))
            state["ended_doc"] = True
            break
    return rows, missing_includes, cyclic_includes


def split_sections(rows):
    """Split rows into preamble, main_body, and bibliography at the token level."""
    preamble = []
    after_doc = []
    seen_doc = False
    ended_doc = False
    doc_re = re.compile(r"\\begin\s*\{document\}")
    end_doc_re = re.compile(r"\\end\s*\{document\}")

    for fn, ln, clean, raw in rows:
        if ended_doc:
            break
        if not seen_doc:
            m = doc_re.search(clean)
            if m:
                pre_part = clean[: m.start()]
                post_part = clean[m.end() :]
                if pre_part:
                    preamble.append((fn, ln, pre_part, raw))
                preamble.append((fn, ln, m.group(0), raw))
                seen_doc = True
                if post_part:
                    m_ed = end_doc_re.search(post_part)
                    if m_ed:
                        before_ed = post_part[: m_ed.start()]
                        if before_ed:
                            after_doc.append((fn, ln, before_ed, raw))
                        ended_doc = True
                    else:
                        after_doc.append((fn, ln, post_part, raw))
            else:
                preamble.append((fn, ln, clean, raw))
        else:
            m_ed = end_doc_re.search(clean)
            if m_ed:
                before_ed = clean[: m_ed.start()]
                if before_ed:
                    after_doc.append((fn, ln, before_ed, raw))
                ended_doc = True
            else:
                after_doc.append((fn, ln, clean, raw))

    if not seen_doc:
        after_doc = preamble
        preamble = []

    body = []
    bib = []
    in_thebib = False
    for fn, ln, clean, raw in after_doc:
        matches = list(BIB_CMD_RE.finditer(clean))
        if not matches:
            (bib if in_thebib else body).append((fn, ln, clean, raw))
            continue
        pos = 0
        for m in matches:
            seg = clean[pos : m.start()]
            if seg:
                (bib if in_thebib else body).append((fn, ln, seg, raw))
            if m.group("beginthebib"):
                in_thebib = True
                bib.append((fn, ln, m.group(0), raw))
            elif m.group("endthebib"):
                bib.append((fn, ln, m.group(0), raw))
                in_thebib = False
            elif m.group("bibcmd"):
                bib.append((fn, ln, m.group(0), raw))
            pos = m.end()
        tail = clean[pos:]
        if tail:
            (bib if in_thebib else body).append((fn, ln, tail, raw))
    return preamble, body, bib


def extract_abstract(body_rows):
    """Extract abstract metrics including formula-aware effective word count."""
    text = "\n".join(r[2] for r in body_rows)
    m = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", text, re.S)
    if not m:
        return None
    ab = m.group(1).strip()
    has_cite = [c["keys_raw"] for c in _iter_cite_calls(ab)]
    has_ref = [k.strip() for k in re.findall(r"\\(?:eq|c|C|auto|page)?ref\*?\s*\{([^}]+)\}", ab)]
    has_thm_word = re.findall(r"\b(?:Theorem|Proposition|Lemma|Corollary)(?:\s|~)+[A-Z0-9]+(?:\.[0-9]+)*\b", ab)
    has_display = bool(re.search(r"(\\\[|\$\$|\\begin\{(?:equation|align|gather|multline|alignat))", ab))

    math_span_re = re.compile(
        r"\\begin\{(?:equation|align|gather|multline|alignat)\*?\}[\s\S]*?\\end\{(?:equation|align|gather|multline|alignat)\*?\}"
        r"|\\\[[\s\S]*?\\\]"
        r"|(?<!\\)\$\$[\s\S]*?(?<!\\)\$\$"
        r"|\\\([\s\S]*?\\\)"
        r"|(?<!\\)\$(?:\\.|[^$\\])+(?<!\\)\$"
    )
    math_spans = 0

    def _repl_math(_match):
        nonlocal math_spans
        math_spans += 1
        return " MATHSPAN "

    ab_masked = math_span_re.sub(_repl_math, ab)
    plain = re.sub(r"\\(?:cite|label|(?:eq|c|C|auto|page)?ref)\*?(?:\[[^\]]*\]){0,2}\{[^}]*\}", " ", ab_masked)
    plain = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", plain)
    plain = re.sub(r"[{}$\\~]", " ", plain)
    tokens = plain.split()
    prose_words = sum(1 for tok in tokens if tok != "MATHSPAN" and re.search(r"[A-Za-z0-9]", tok))
    effective_words = prose_words + math_spans

    return {
        "present": True,
        "prose_words": prose_words,
        "math_spans": math_spans,
        "effective_words": effective_words,
        "approx_words": effective_words,
        "cites": has_cite,
        "refs": has_ref,
        "explicit_theorem_mentions": has_thm_word,
        "has_display_math": has_display,
    }


def _parse_braced_group(text: str, pos: int):
    """Parse next {...} group starting at or after whitespace from pos.

    Returns (inner_content, next_pos) or (None, pos) if no opening brace found.
    Respects backslash-escaped braces '\\{' and '\\}'.
    """
    n = len(text)
    i = pos
    while i < n and text[i].isspace():
        i += 1
    if i >= n or text[i] != "{":
        return None, pos
    depth = 0
    i_start = i + 1
    i += 1
    depth = 1
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[i_start:i], i + 1
        i += 1
    return None, pos


def _parse_optional_bracket(text: str, pos: int):
    """Parse optional [...] argument starting at or after whitespace from pos (TeX brace-aware)."""
    n = len(text)
    i = pos
    while i < n and text[i].isspace():
        i += 1
    if i >= n or text[i] != "[":
        return None, pos
    brace_depth = 0
    i_start = i + 1
    i += 1
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            brace_depth += 1
        elif ch == "}":
            if brace_depth > 0:
                brace_depth -= 1
        elif ch == "]" and brace_depth == 0:
            return text[i_start:i], i + 1
        i += 1
    return None, pos


def parse_bib_file(bib_path: str, bib_entries: dict):
    """Parse entries from a .bib file into bib_entries[key] list."""
    bib_name = os.path.basename(bib_path)
    with open(bib_path, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    text = "".join(lines)
    # Precompute cumulative char offsets to get 1-based line numbers
    line_starts = [0]
    for ln_str in lines[:-1]:
        line_starts.append(line_starts[-1] + len(ln_str))

    import bisect
    at_re = re.compile(r"@([A-Za-z]+)\s*([\{\(])")
    pos = 0
    n = len(text)
    while pos < n:
        m = at_re.search(text, pos)
        if not m:
            break
        etype = m.group(1).lower()
        open_ch = m.group(2)
        close_ch = "}" if open_ch == "{" else ")"
        # Walk balanced delimiters to find end of entry
        i = m.end()
        depth = 1
        in_quote = False
        while i < n and depth > 0:
            ch = text[i]
            if ch == "\\":
                i += 2
                continue
            if ch == '"' and open_ch == "{":
                in_quote = not in_quote
            elif not in_quote:
                if ch == open_ch:
                    depth += 1
                elif ch == close_ch:
                    depth -= 1
                    if depth == 0:
                        break
            i += 1
        body_raw = text[m.end() : i]
        line_no = bisect.bisect_right(line_starts, m.start())
        pos = i + 1
        if etype in {"comment", "preamble", "string"}:
            continue
        m_key = re.match(r"\s*([^,\s\{\}\(\)]+)\s*,", body_raw)
        if m_key:
            key = m_key.group(1).strip()
            bib_entries[key].append((bib_name, line_no, body_raw))


def audit_bibliography_and_citations(main_tex: str, preamble_rows, body_rows, bib_rows):
    """Cross-check \\cite usage against inline \\bibitem and external .bib definitions."""
    base_dir = os.path.dirname(os.path.realpath(main_tex))
    cited_refs = []
    cited_keys = set()
    cite_calls = []
    has_nocite_star = False

    body_joined, loc_body = _make_row_locator(body_rows, os.path.basename(main_tex))
    for c in _iter_cite_calls(body_joined):
        fname, lno, _ = loc_body(c["start"])
        cmd = c["cmd"]
        keys = [k.strip() for k in c["keys_raw"].split(",") if k.strip()]
        non_star_keys = []
        for k in keys:
            if k == "*" and cmd == "nocite":
                has_nocite_star = True
            else:
                cited_refs.append((fname, lno, k))
                cited_keys.add(k)
                non_star_keys.append(k)
        if non_star_keys and cmd != "nocite":
            locator = "; ".join(c["locators"])
            ctx = re.sub(
                r"\s+",
                " ",
                body_joined[max(0, c["start"] - 20) : min(len(body_joined), c["end"] + 40)],
            ).strip()[:100]
            cite_calls.append({
                "file": fname,
                "line": lno,
                "cmd": cmd,
                "locator": locator,
                "keys": non_star_keys,
                "context": ctx,
            })

    bib_entries = defaultdict(list)  # key -> [(source_file, line, entry_text)]
    missing_bib_files = []
    external_bib_paths = []

    # 1) External .bib sources in preamble + bib rows
    bib_cmd_ext_re = re.compile(r"\\(?:bibliography|addbibresource(?:\[[^\]]*\])?)\s*\{([^}]+)\}")
    for _, _, clean, _ in preamble_rows + bib_rows:
        for m in bib_cmd_ext_re.finditer(clean):
            for raw_item in m.group(1).split(","):
                item = raw_item.strip()
                if not item:
                    continue
                cand = os.path.join(base_dir, item)
                if not os.path.isfile(cand) and not item.endswith(".bib"):
                    cand_bib = os.path.join(base_dir, item + ".bib")
                    if os.path.isfile(cand_bib):
                        cand = cand_bib
                if os.path.isfile(cand):
                    real_bib = os.path.realpath(cand)
                    if real_bib not in external_bib_paths:
                        external_bib_paths.append(real_bib)
                else:
                    if item not in missing_bib_files:
                        missing_bib_files.append(item)

    for bpath in external_bib_paths:
        parse_bib_file(bpath, bib_entries)

    # 2) Inline \bibitem entries inside bib rows
    bibitem_re = re.compile(r"\\bibitem(?:\s*\[[^\]]*\])?\s*\{([^}]+)\}")
    cur_key = None
    cur_loc = None
    cur_chunks = []

    def _flush_inline_bibitem():
        nonlocal cur_key, cur_loc, cur_chunks
        if cur_key is not None and cur_loc is not None:
            bib_entries[cur_key].append((cur_loc[0], cur_loc[1], "\n".join(cur_chunks)))
        cur_key = None
        cur_loc = None
        cur_chunks = []

    for fname, lno, clean, _ in bib_rows:
        m_endbib = re.search(r"\\end\s*\{thebibliography\}", clean)
        if m_endbib:
            before_end = clean[: m_endbib.start()]
            if cur_key is not None and before_end.strip():
                cur_chunks.append(before_end)
            _flush_inline_bibitem()
            continue
        matches = list(bibitem_re.finditer(clean))
        if not matches:
            if cur_key is not None:
                cur_chunks.append(clean)
            continue
        pos = 0
        for m in matches:
            pre = clean[pos : m.start()]
            if cur_key is not None and pre.strip():
                cur_chunks.append(pre)
            _flush_inline_bibitem()
            cur_key = m.group(1).strip()
            cur_loc = (fname, lno)
            cur_chunks = []
            pos = m.end()
        tail = clean[pos:]
        if cur_key is not None and tail.strip():
            cur_chunks.append(tail)
    _flush_inline_bibitem()

    bib_entries_total = sum(len(v) for v in bib_entries.values())
    duplicate_bib_keys = {
        k: [(fn, ln) for fn, ln, _ in v]
        for k, v in bib_entries.items() if len(v) > 1
    }
    if bib_entries_total > 0 and not missing_bib_files:
        undefined_cites = [(fn, ln, k) for fn, ln, k in cited_refs if k not in bib_entries]
    else:
        undefined_cites = []

    uncited_bib_keys = [] if has_nocite_star else sorted(k for k in bib_entries if k not in cited_keys)

    preprint_only_bib_keys = []
    dual_version_bib_keys = []
    preprint_re = re.compile(r"\b(?:arXiv|preprint|to\s+appear|submitted|unpublished)\b", re.I)
    published_re = re.compile(
        r"(?:doi\.org/|\bdoi\b\s*[:=]|\bDOI\b|\bPaper\s+No\.|\b\d+\s*--\s*\d+|\bpp\.\s*~?\d+|\bvol\.\s*~?\d+)"
    )
    for k in sorted(bib_entries):
        combined = " ".join(txt for _, _, txt in bib_entries[k])
        if preprint_re.search(combined):
            if published_re.search(combined):
                dual_version_bib_keys.append(k)
            else:
                preprint_only_bib_keys.append(k)

    located_cite_calls_count = sum(1 for c in cite_calls if c["locator"])
    bare_cite_calls_count = len(cite_calls) - located_cite_calls_count

    return {
        "bib_keys_unique": len(bib_entries),
        "bib_entries_total": bib_entries_total,
        "external_bib_files": [os.path.basename(p) for p in external_bib_paths],
        "_external_bib_paths": external_bib_paths,
        "missing_bib_files": missing_bib_files,
        "cited_keys_unique": len(cited_keys),
        "cite_calls": cite_calls,
        "located_cite_calls_count": located_cite_calls_count,
        "bare_cite_calls_count": bare_cite_calls_count,
        "has_nocite_star": has_nocite_star,
        "duplicate_bib_keys": duplicate_bib_keys,
        "undefined_cites": undefined_cites,
        "uncited_bib_keys": uncited_bib_keys,
        "preprint_only_bib_keys": preprint_only_bib_keys,
        "dual_version_bib_keys": dual_version_bib_keys,
    }


def _parse_preamble_macros(preamble_rows):
    """Extract simple 0-arg, 1-arg norm, and DeclareMathOperator macros from preamble."""
    text = "\n".join(r[2] for r in preamble_rows)
    cmd_macros = []  # (name, nargs, body)
    op_macros = []   # (name, optext)

    newcmd_re = re.compile(r"\\(?:new|provide)command\*?")
    pos = 0
    while True:
        m = newcmd_re.search(text, pos)
        if not m:
            break
        cur = m.end()
        while cur < len(text) and text[cur].isspace():
            cur += 1
        name = None
        if cur < len(text) and text[cur] == "{":
            grp, cur_after = _parse_braced_group(text, cur)
            if grp is not None and re.fullmatch(r"\\[A-Za-z]+", grp.strip()):
                name = grp.strip()[1:]
                cur = cur_after
        elif cur < len(text) and text[cur] == "\\":
            m_nm = re.match(r"\\([A-Za-z]+)", text[cur:])
            if m_nm:
                name = m_nm.group(1)
                cur += m_nm.end()
        if not name:
            pos = m.end()
            continue
        nargs = 0
        opt_n, cur_after_opt = _parse_optional_bracket(text, cur)
        if opt_n is not None and opt_n.strip().isdigit():
            nargs = int(opt_n.strip())
            cur = cur_after_opt
            _, cur = _parse_optional_bracket(text, cur)
        body_grp, cur_end = _parse_braced_group(text, cur)
        if body_grp is not None:
            cmd_macros.append((name, nargs, body_grp.strip()))
            pos = cur_end
        else:
            pos = m.end()

    op_re = re.compile(r"\\DeclareMathOperator\*?")
    pos = 0
    while True:
        m = op_re.search(text, pos)
        if not m:
            break
        cur = m.end()
        while cur < len(text) and text[cur].isspace():
            cur += 1
        name = None
        if cur < len(text) and text[cur] == "{":
            grp, cur_after = _parse_braced_group(text, cur)
            if grp is not None and re.fullmatch(r"\\[A-Za-z]+", grp.strip()):
                name = grp.strip()[1:]
                cur = cur_after
        elif cur < len(text) and text[cur] == "\\":
            m_nm = re.match(r"\\([A-Za-z]+)", text[cur:])
            if m_nm:
                name = m_nm.group(1)
                cur += m_nm.end()
        if not name:
            pos = m.end()
            continue
        op_grp, cur_end = _parse_braced_group(text, cur)
        if op_grp is not None:
            op_macros.append((name, op_grp.strip()))
            pos = cur_end
        else:
            pos = m.end()

    return cmd_macros, op_macros


def audit_preamble_macros(preamble_rows, body_rows):
    """Detect raw bypasses/mixing in body for custom macros declared in preamble."""
    cmd_macros, op_macros = _parse_preamble_macros(preamble_rows)
    body_text = "\n".join(r[2] for r in body_rows)

    zero_arg_checks = []
    norm_arg_checks = []
    operator_checks = []

    font_0arg_re = re.compile(r"^\\(mathbb|mathcal|mathfrak|mathscr|mathsf|mathbf)(?:\s*\{\s*([A-Za-z0-9]+)\s*\}|\s+([A-Za-z0-9]+))$")
    op_0arg_re = re.compile(r"^\\(mathrm|operatorname)\s*\{\s*([A-Za-z][A-Za-z0-9]*)\s*\}$")
    norm_1arg_re = re.compile(
        r"^(?:\\left\s*)?(?:\\lVert|\\lvert|\\\|)\s*#1\s*(?:\\right\s*)?(?:\\rVert|\\rvert|\\\|)$"
    )

    checked_0arg = set()
    for name, nargs, exp in cmd_macros:
        exp_clean = re.sub(r"\s+", " ", exp)
        if nargs == 0 and name not in checked_0arg:
            m_f = font_0arg_re.match(exp_clean)
            m_o = op_0arg_re.match(exp_clean)
            raw_pat = None
            raw_desc = exp_clean
            if m_f:
                cmd = m_f.group(1)
                arg = m_f.group(2) or m_f.group(3)
                if len(arg) == 1:
                    raw_pat = re.compile(rf"\\{cmd}(?:\s*\{{\s*{re.escape(arg)}\s*\}}|\s+{re.escape(arg)})(?![A-Za-z0-9])")
                else:
                    raw_pat = re.compile(rf"\\{cmd}\s*\{{\s*{re.escape(arg)}\s*\}}")
            elif m_o:
                cmd = m_o.group(1)
                arg = m_o.group(2)
                raw_pat = re.compile(rf"\\{cmd}\s*\{{\s*{re.escape(arg)}\s*\}}")

            if raw_pat is not None:
                checked_0arg.add(name)
                macro_uses = len(re.findall(rf"\\{re.escape(name)}(?![A-Za-z])", body_text))
                if macro_uses > 0:
                    raw_hits = []
                    for fn, ln, clean, _ in body_rows:
                        for rm in raw_pat.finditer(clean):
                            raw_hits.append((fn, ln, rm.group(0)))
                    if raw_hits:
                        zero_arg_checks.append({
                            "macro": f"\\{name}",
                            "expansion": raw_desc,
                            "macro_uses": macro_uses,
                            "raw_uses": len(raw_hits),
                            "sample_hits": raw_hits[:8],
                        })

        elif nargs == 1 and norm_1arg_re.match(exp_clean):
            macro_uses = len(re.findall(rf"\\{re.escape(name)}(?![A-Za-z])", body_text))
            if macro_uses > 0:
                raw_delim_re = re.compile(r"(?:\\lVert|\\\|)")
                sizing_pre_re = re.compile(r"(?:\\(?:[Bb]igg?[lr]?)|\\left|\\right)\s*$")
                unsized_hits = []
                sized_hits = []
                for fn, ln, clean, _ in body_rows:
                    for rm in raw_delim_re.finditer(clean):
                        pre = clean[max(0, rm.start() - 12) : rm.start()]
                        if sizing_pre_re.search(pre):
                            sized_hits.append((fn, ln, clean.strip()[:90]))
                        else:
                            unsized_hits.append((fn, ln, clean.strip()[:90]))
                if unsized_hits or sized_hits:
                    norm_arg_checks.append({
                        "macro": f"\\{name}",
                        "expansion": exp_clean,
                        "macro_uses": macro_uses,
                        "unsized_raw_hits": len(unsized_hits),
                        "sized_raw_hits": len(sized_hits),
                        "unsized_sample": unsized_hits[:8],
                        "sized_sample": sized_hits[:5],
                    })

    checked_ops = set()
    for name, optext in op_macros:
        if name in checked_ops or not re.fullmatch(r"[A-Za-z]+", optext):
            continue
        checked_ops.add(name)
        macro_uses = len(re.findall(rf"\\{re.escape(name)}(?![A-Za-z])", body_text))
        if macro_uses == 0:
            continue
        if optext in {"Re", "Im"}:
            raw_pat = re.compile(rf"(?:\\(?:operatorname|mathrm)\s*\{{\s*{optext}\s*\}}|\\{optext}(?![A-Za-z]))")
        else:
            raw_pat = re.compile(rf"\\(?:operatorname|mathrm)\s*\{{\s*{re.escape(optext)}\s*\}}")
        raw_hits = []
        for fn, ln, clean, _ in body_rows:
            for rm in raw_pat.finditer(clean):
                raw_hits.append((fn, ln, rm.group(0)))
        if raw_hits:
            operator_checks.append({
                "macro": f"\\{name}",
                "op_text": optext,
                "macro_uses": macro_uses,
                "raw_uses": len(raw_hits),
                "sample_hits": raw_hits[:8],
            })

    return {
        "zero_arg_bypass": zero_arg_checks,
        "norm_macro_bypass": norm_arg_checks,
        "operator_macro_bypass": operator_checks,
    }


def _read_aux_recursive(aux_path: str, seen=None):
    """Read .aux lines recursively across \\@input{...} child files with cycle guard."""
    if seen is None:
        seen = set()
    real_p = os.path.realpath(aux_path)
    if not os.path.isfile(real_p) or real_p in seen:
        return []
    seen.add(real_p)
    base_dir = os.path.dirname(real_p)
    out = []
    inc_re = re.compile(r"\\@input\{([^}]+)\}")
    with open(real_p, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.rstrip("\n")
            m = inc_re.search(s)
            if m:
                child = os.path.join(base_dir, m.group(1).strip())
                out.extend(_read_aux_recursive(child, seen))
            else:
                out.append(s)
    return out


def audit_aux_and_log(
    main_tex: str,
    aux_override: str,
    log_override: str,
    aux_verify_notices,
    suppressed_row_labels,
    source_paths=None,
    pdf_override: str = "",
    compiler_exit_code=None,
):
    """Inspect companion .aux, .log, and .pdf files when present to verify build state & diagnostics."""
    real_main = os.path.realpath(main_tex)
    stem = os.path.splitext(real_main)[0]
    candidate_sources = [os.path.realpath(p) for p in (source_paths or [real_main]) if os.path.isfile(p)]
    if not candidate_sources and os.path.isfile(real_main):
        candidate_sources = [real_main]
    if candidate_sources:
        newest_src_path = max(candidate_sources, key=os.path.getmtime)
        max_src_mtime = os.path.getmtime(newest_src_path)
        newest_src_name = os.path.basename(newest_src_path)
    else:
        max_src_mtime = 0.0
        newest_src_name = os.path.basename(real_main)

    aux_path = os.path.realpath(aux_override) if aux_override else stem + ".aux"
    log_path = os.path.realpath(log_override) if log_override else stem + ".log"
    pdf_path = os.path.realpath(pdf_override) if pdf_override else stem + ".pdf"

    aux_info = {"present": False, "path": aux_path}
    if os.path.isfile(aux_path):
        aux_size = os.path.getsize(aux_path)
        aux_seen = set()
        aux_lines = _read_aux_recursive(aux_path, seen=aux_seen)
        aux_non_empty = bool(aux_size > 0 and any(ln.strip() for ln in aux_lines))
        aux_mtimes = [os.path.getmtime(p) for p in aux_seen if os.path.isfile(p)]
        aux_min_mtime = min(aux_mtimes) if aux_mtimes else os.path.getmtime(aux_path)
        aux_labels = {}
        aux_bibcites = {}
        for line in aux_lines:
            if "\\newlabel{" in line:
                idx = line.find("\\newlabel{")
                key, pos = _parse_braced_group(line, idx + len("\\newlabel"))
                val, _ = _parse_braced_group(line, pos)
                if key is not None and val is not None:
                    val_s = val.strip()
                    if val_s.startswith("{"):
                        num, p2 = _parse_braced_group(val_s, 0)
                        pg, _ = _parse_braced_group(val_s, p2)
                        aux_labels[key] = {"num": (num or "").strip(), "page": (pg or "").strip()}
                    else:
                        aux_labels[key] = {"num": val_s, "page": ""}
            elif "\\bibcite{" in line:
                idx = line.find("\\bibcite{")
                key, pos = _parse_braced_group(line, idx + len("\\bibcite"))
                val, _ = _parse_braced_group(line, pos)
                if key is not None and val is not None:
                    aux_bibcites[key] = val.strip()

        resolved_deferred = []
        unresolved_deferred = []
        for fn, ln, env, key, _msg in aux_verify_notices + suppressed_row_labels:
            if key in aux_labels:
                entry = aux_labels[key]
                if entry["num"]:
                    resolved_deferred.append((fn, ln, env, key, entry["num"], entry["page"]))
                else:
                    unresolved_deferred.append((fn, ln, env, key, "empty_binding_in_aux"))
            else:
                unresolved_deferred.append((fn, ln, env, key, "missing_in_aux"))

        aux_info = {
            "present": True,
            "path": aux_path,
            "size": aux_size,
            "non_empty": aux_non_empty,
            "stale": aux_min_mtime < max_src_mtime,
            "newest_source": newest_src_name,
            "labels_count": len(aux_labels),
            "bibcites_count": len(aux_bibcites),
            "resolved_deferred_labels": resolved_deferred,
            "unresolved_deferred_labels": unresolved_deferred,
        }

    log_info = {"present": False, "path": log_path}
    if os.path.isfile(log_path):
        log_size = os.path.getsize(log_path)
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            log_lines = [ln.rstrip("\n") for ln in f]
        log_non_empty = bool(log_size > 0 and any(ln.strip() for ln in log_lines))
        tex_errors = []
        seen_err_msgs = set()
        unclassified_diagnostics = []
        ref_bib_warnings = []
        overfull_hbox = []
        missing_chars = []
        no_pages = False

        def _add_tex_err(msg_text: str, loc_ref: str):
            norm = re.sub(r"\s+", " ", msg_text.strip())
            if norm not in seen_err_msgs:
                seen_err_msgs.add(norm)
                tex_errors.append((msg_text, loc_ref))

        overfull_re = re.compile(r"^Overfull \\hbox \(([0-9.]+)pt too wide\).*?(?:lines? (\d+(?:--\d+)?))?$")
        for idx, line in enumerate(log_lines):
            stripped_ln = line.strip()
            if NO_PAGES_RE.match(stripped_ln):
                no_pages = True
            if line.startswith("! "):
                line_ref = ""
                for j in range(idx + 1, min(idx + 6, len(log_lines))):
                    m_ln = re.match(r"^l\.(\d+)", log_lines[j])
                    if m_ln:
                        line_ref = f"l.{m_ln.group(1)}"
                        break
                _add_tex_err(line, line_ref)
                continue
            m_fle = FILE_LINE_ERROR_RE.match(line)
            if m_fle:
                loc_ref = f"{os.path.basename(m_fle.group('file'))}:{m_fle.group('line')}"
                _add_tex_err(line, loc_ref)
                continue
            if FATAL_LOG_RE.search(stripped_ln):
                _add_tex_err(stripped_ln, "")
                continue
            m_gfl = GENERIC_FILE_LINE_DIAG_RE.match(line)
            if m_gfl:
                loc_ref = f"{os.path.basename(m_gfl.group('file'))}:{m_gfl.group('line')}"
                if compiler_exit_code not in (None, 0):
                    _add_tex_err(line, loc_ref)
                else:
                    unclassified_diagnostics.append((loc_ref, m_gfl.group("msg")[:140]))
                continue
            if line.startswith("LaTeX Warning: ") and re.search(
                r"(?:Reference|Citation|Label|There were undefined|There were multiply-defined)", line
            ):
                ref_bib_warnings.append(line)
            else:
                m_ov = overfull_re.match(line)
                if m_ov:
                    overfull_hbox.append({
                        "pt": float(m_ov.group(1)),
                        "lines": m_ov.group(2) or "?",
                        "text": line[:100],
                    })
                elif line.startswith("Missing character:"):
                    missing_chars.append(line)

        tail_text = "\n".join(log_lines[-120:])
        m_out = OUTPUT_WRITTEN_RE.search(tail_text)
        output_pages = int(m_out.group(1)) if m_out else 0
        completion_verified = bool(log_non_empty and m_out is not None and not no_pages)

        overfull_hbox.sort(key=lambda x: x["pt"], reverse=True)
        log_info = {
            "present": True,
            "path": log_path,
            "size": log_size,
            "non_empty": log_non_empty,
            "stale": os.path.getmtime(log_path) < max_src_mtime,
            "newest_source": newest_src_name,
            "completion_verified": completion_verified,
            "output_pages": output_pages,
            "no_pages": no_pages,
            "tex_errors": tex_errors[:15],
            "unclassified_diagnostics": unclassified_diagnostics[:15],
            "ref_bib_warnings": ref_bib_warnings[:20],
            "overfull_hbox_count": len(overfull_hbox),
            "overfull_hbox_top": overfull_hbox[:12],
            "missing_characters": missing_chars[:12],
        }

    pdf_info = {"present": False, "path": pdf_path, "explicit": bool(pdf_override)}
    if os.path.isfile(pdf_path):
        pdf_size = os.path.getsize(pdf_path)
        pdf_info = {
            "present": True,
            "path": pdf_path,
            "explicit": bool(pdf_override),
            "size": pdf_size,
            "non_empty": pdf_size > 0,
            "stale": os.path.getmtime(pdf_path) < max_src_mtime,
            "newest_source": newest_src_name,
        }

    return {
        "aux": aux_info,
        "log": log_info,
        "pdf": pdf_info,
        "compiler_exit_code": compiler_exit_code,
    }


def audit_submission_hygiene(main_tex: str, preamble_rows, body_rows, bib_rows):
    """Run pre-submission encoding, syntax-balance, prose-hygiene, and bib-style checks."""
    all_rows = preamble_rows + body_rows + bib_rows
    base_name = os.path.basename(main_tex)
    filename_non_ascii = any(ord(ch) > 127 for ch in base_name)

    cmd_macros, op_macros = _parse_preamble_macros(preamble_rows)
    upright_macros = {name for name, _op in op_macros}
    for name, nargs, body_exp in cmd_macros:
        if nargs == 0 and re.search(r"\\(?:mathrm|operatorname|text|textrm|textup)\b", body_exp):
            upright_macros.add(name)

    non_ascii_hits = []
    non_ascii_breakdown = {
        "body_other": 0,
        "body_latin_diacritics": 0,
        "bib_latin_diacritics": 0,
        "other": 0,
    }

    def _is_latin_letter_only(chars: str) -> bool:
        return bool(chars) and all(
            unicodedata.category(ch).startswith("L") and "LATIN" in unicodedata.name(ch, "")
            for ch in chars
        )

    for zone, zone_rows in (("preamble", preamble_rows), ("body", body_rows), ("bib", bib_rows)):
        for fn, ln, clean, _ in zone_rows:
            bad = "".join(sorted({ch for ch in clean if ord(ch) > 127}))
            if bad:
                latin_only = _is_latin_letter_only(bad)
                non_ascii_hits.append((zone, fn, ln, bad, latin_only))
                if zone == "body":
                    if latin_only:
                        non_ascii_breakdown["body_latin_diacritics"] += 1
                    else:
                        non_ascii_breakdown["body_other"] += 1
                elif zone == "bib" and latin_only:
                    non_ascii_breakdown["bib_latin_diacritics"] += 1
                else:
                    non_ascii_breakdown["other"] += 1

    # Brace balance walk skipping backslash-escaped characters
    depth = 0
    brace_negative_lines = []
    for fn, ln, clean, _ in all_rows:
        i = 0
        n = len(clean)
        while i < n:
            ch = clean[i]
            if ch == "\\":
                i += 2
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth < 0:
                    brace_negative_lines.append((fn, ln))
                    depth = 0
            i += 1

    # Exclude bibliography from body prose checks
    body_chunks = []
    body_marked_chunks = []
    row_meta = []
    for fn, ln, clean, _ in body_rows:
        row_meta.append((fn, ln, clean))
        body_chunks.append(clean)
        body_marked_chunks.append("__PARA__" if not clean.strip() else clean)
    body_joined = "\n".join(body_chunks)
    body_marked = "\n".join(body_marked_chunks)

    def _make_line_locator(text: str):
        if not row_meta:
            return lambda _pos: (base_name, 0, "")
        starts = [0]
        for nm in re.finditer(r"\n", text):
            starts.append(nm.end())

        def _loc(pos: int):
            line_idx = max(0, bisect.bisect_right(starts, pos) - 1)
            if line_idx >= len(row_meta):
                line_idx = len(row_meta) - 1
            return row_meta[line_idx]

        return _loc

    # Mask outer display math and inline math while preserving line count & leading inline token
    math_span_re = re.compile(
        r"\\begin\{(?:equation|align|alignat|xalignat|xxalignat|gather|multline|flalign|eqnarray)\*?\}[\s\S]*?"
        r"\\end\{(?:equation|align|alignat|xalignat|xxalignat|gather|multline|flalign|eqnarray)\*?\}"
        r"|\\\[[\s\S]*?\\\]"
        r"|(?<!\\)\$\$[\s\S]*?(?<!\\)\$\$"
        r"|\\\([\s\S]*?\\\)"
        r"|(?<!\\)\$(?:\\.|[^$\\])+(?<!\\)\$"
    )

    def _mask_preserving_newlines(m):
        txt = m.group(0)
        nl = "\n" * txt.count("\n")
        return f" __MATH_BLOCK__ {nl}"

    def _mask_cmd_preserving_newlines(m):
        nl = "\n" * m.group(0).count("\n")
        return f" __CMD__ {nl}"

    def _mask_env_preserving_newlines(m):
        nl = "\n" * m.group(0).count("\n")
        return f" __ENV__ {nl}"

    def _mask_ref_preserving_newlines(m):
        nl = "\n" * m.group(0).count("\n")
        return f" __REF__ {nl}"

    body_no_math = math_span_re.sub(_mask_preserving_newlines, body_joined)
    _loc_no_math = _make_line_locator(body_no_math)

    # Paragraph- and env-aware masked text for grammar-splice & cadence checks
    body_marked_no_math = math_span_re.sub(_mask_preserving_newlines, body_marked)
    body_env = re.sub(r"\\(?:begin|end)\s*\{[^}]*\}", _mask_env_preserving_newlines, body_marked_no_math)
    body_cites_masked = _mask_cite_spans_preserving_newlines(body_env, token="__REF__")
    body_s = re.sub(
        r"\\(?:label|(?:eq|c|C|auto|page)?ref\*?)\s*\{[^}]*\}",
        _mask_ref_preserving_newlines,
        body_cites_masked,
    )
    _loc_s = _make_line_locator(body_s)

    comma_then_subj_re = re.compile(
        r"^(?:we|it|this|these|that|those|there|they|he|she|one|each|every|all|any|"
        r"some|no|both|neither|either|the|a|an|__MATH_BLOCK__|__REF__|[A-Z][A-Za-z0-9'-]*)\b"
    )
    makes_that_clause_re = re.compile(
        r"^(?:the|a|an|this|these|those|every|each|all|any|some|no|it|we|they|there|one|such)\b",
        re.I,
    )
    makes_that_math_verb_re = re.compile(
        r"^__MATH_BLOCK__\s+(?:is|are|was|were|has|have|becomes?|remains?|vanishes|holds|"
        r"converges|diverges|tends|belongs|satisfies|equals|lies|fails)\b",
        re.I,
    )

    grammar_splices = []
    for m_g in re.finditer(r",\s+then\b", body_s):
        left_g = body_s[max(0, m_g.start() - 600) : m_g.start()]
        left_g = re.split(r"(?:[.!?;]\s+|__PARA__|__ENV__)", left_g)[-1]
        if re.search(r"\b(?:if|when|whenever|assuming|provided|once|unless|supposing|first)\b", left_g, re.I):
            continue
        right_g = body_s[m_g.end() : m_g.end() + 80].lstrip()
        if comma_then_subj_re.match(right_g):
            fn, ln, src = _loc_s(m_g.start())
            snip = re.sub(r"\s+", " ", body_s[max(0, m_g.start() - 25) : m_g.end() + 25]).strip()
            grammar_splices.append(("comma_then", fn, ln, snip[:80], src.strip()[:90]))
    for m_g in re.finditer(
        r",\s+hence\s+(?:so\s+(?:does|do|is|are|was|were)\b|"
        r"(?:we|it|this|these|there)\s+(?:have|get|obtain|see|is|are|follows?|gives?|yields?|implies?)\b)",
        body_s,
        re.I,
    ):
        fn, ln, src = _loc_s(m_g.start())
        snip = re.sub(r"\s+", " ", body_s[max(0, m_g.start() - 20) : m_g.end() + 25]).strip()
        grammar_splices.append(("comma_hence", fn, ln, snip[:80], src.strip()[:90]))
    for m_g in re.finditer(r"\bmakes?\s+that\b", body_s, re.I):
        right_m = body_s[m_g.end() : m_g.end() + 80].lstrip()
        if makes_that_clause_re.match(right_m) or makes_that_math_verb_re.match(right_m):
            fn, ln, src = _loc_s(m_g.start())
            snip = re.sub(r"\s+", " ", body_s[max(0, m_g.start() - 20) : m_g.end() + 25]).strip()
            grammar_splices.append(("makes_that", fn, ln, snip[:80], src.strip()[:90]))

    # Cadence hotspots: give/gives/giving density & runs, and repeated sentence-opener runs
    sep_re = re.compile(r"__PARA__|__ENV__|\\item(?:\s*\[[^\]]*\])?|\\par\b")
    hdr_re = re.compile(
        r"\\(?:(?:sub)*section|(?:sub)?paragraph)\*?(?:\[[^\]]*\])?\{[^}]*\}"
        r"|\\(?:maketitle|tableofcontents|noindent|smallskip|medskip|bigskip|clearpage|newpage|raggedbottom|appendix)\b"
        r"|\\vspace\*?\{[^}]*\}"
    )
    abbr_re = re.compile(
        r"\b(?:al|e\.g|i\.e|cf|etc|resp|no|nos|pp|p|vol|ch|sec|thm|prop|lem|cor|ex|rem)\.",
        re.I,
    )
    sent_split_re = re.compile(r"(?<=[.!?])\s+(?=[A-Z_\\])")
    give_word_re = re.compile(r"\bgiv(?:e|es|ing)\b", re.I)

    def _blank_preserving_newlines(m):
        return "".join("\n" if ch == "\n" else " " for ch in m.group(0))

    sep_ends = [0] + [m_sp.end() for m_sp in sep_re.finditer(body_s)]
    sep_starts = [m_sp.start() for m_sp in sep_re.finditer(body_s)] + [len(body_s)]

    prose_sents_count = 0
    give_sents_count = 0
    give_runs_ge3 = []
    repeated_opener_runs_ge4 = []

    for c_start, c_end in zip(sep_ends, sep_starts):
        if c_end <= c_start:
            continue
        chunk = body_s[c_start:c_end]
        p_clean = hdr_re.sub(_blank_preserving_newlines, chunk)
        p_prot = abbr_re.sub(lambda m_ab: m_ab.group(0)[:-1] + "_", p_clean)
        bounds = [0] + [m_ss.end() for m_ss in sent_split_re.finditer(p_prot)] + [len(p_prot)]

        run_g = 0
        run_g_off = None
        prev_open = None
        run_o = 0
        run_o_off = None

        for b_s, b_e in zip(bounds, bounds[1:]):
            raw_s = p_prot[b_s:b_e]
            s = raw_s.strip()
            if len(re.findall(r"[A-Za-z]{2,}", s)) < 3:
                continue
            lead = len(raw_s) - len(raw_s.lstrip())
            s_off = c_start + b_s + lead
            prose_sents_count += 1

            if give_word_re.search(s):
                give_sents_count += 1
                if run_g == 0:
                    run_g_off = s_off
                run_g += 1
            else:
                if run_g >= 3 and run_g_off is not None:
                    fn, ln, _ = _loc_s(run_g_off)
                    give_runs_ge3.append((fn, ln, run_g))
                run_g = 0
                run_g_off = None

            m_op = re.match(r"^([A-Za-z]{2,})\b", s)
            op_w = m_op.group(1) if m_op else None
            if op_w and op_w == prev_open:
                run_o += 1
            else:
                if prev_open and run_o >= 4 and run_o_off is not None:
                    fn, ln, _ = _loc_s(run_o_off)
                    repeated_opener_runs_ge4.append((fn, ln, prev_open, run_o))
                prev_open = op_w
                run_o = 1 if op_w else 0
                run_o_off = s_off if op_w else None

        if run_g >= 3 and run_g_off is not None:
            fn, ln, _ = _loc_s(run_g_off)
            give_runs_ge3.append((fn, ln, run_g))
        if prev_open and run_o >= 4 and run_o_off is not None:
            fn, ln, _ = _loc_s(run_o_off)
            repeated_opener_runs_ge4.append((fn, ln, prev_open, run_o))

    cadence_hotspots = {
        "prose_sents_count": prose_sents_count,
        "give_sents_count": give_sents_count,
        "give_ratio_pct": (100.0 * give_sents_count / prose_sents_count) if prose_sents_count else 0.0,
        "give_runs_ge3": give_runs_ge3,
        "repeated_opener_runs_ge4": repeated_opener_runs_ge4,
    }

    # Detect bare bracketed \cite used directly as a grammatical English subject
    bare_cite_subjects = []
    strong_cite_verb_re = re.compile(
        r"^\s+(?:shows?|showed|proves?|proved|establishes?|established|obtains?|obtained|"
        r"gives?|gave|contains?|contained|stud(?:y|ies|ied)|considers?|considered|"
        r"introduces?|introduced|characteri[sz]es?|characteri[sz]ed|constructs?|constructed|"
        r"provides?|provided|investigates?|investigated|extends?|extended|"
        r"generali[sz]es?|generali[sz]ed|demonstrates?|demonstrated|treats?|treated|"
        r"deals?|dealt|discusses?|discussed|develops?|developed|verif(?:y|ies|ied)|"
        r"yields?|yielded|impl(?:y|ies|ied)|states?|stated|derives?|derived)\b"
    )
    copula_verb_re = re.compile(r"^\s+(?:is|are|was|were|has|have|had)\b")
    abbrev_end_re = re.compile(
        r"(?:^|[\s,(])(?:et\s+al\.\\?|cf\.|e\.g\.|i\.e\.|viz\.|resp\.|etc\.|pp\.|p\.|no\.|nos\.|vol\.|"
        r"ch\.|sec\.|thm\.|prop\.|lem\.|cor\.|fig\.|eq\.|rem\.|ex\.|def\.|ref\.)\\?$",
        re.I,
    )
    clause_adv_re = re.compile(
        r"(?:^|[\s,(])\b(?:and|but|while|whereas|although|though|since|that|"
        r"however|moreover|furthermore|recently|also|here|there|then)$",
        re.I,
    )
    prep_coord_re = re.compile(
        r"\b(?:in|of|from|by|via|see|cf\.|compare)\s+(?:[A-Za-z]+\s+){0,3}"
        r"\\(?:no|text|paren|auto)?cite(?:t|p|author|year|alp)?\*?(?:\s*\[[^\]]*\]){0,2}\s*\{[^}]+\}\s+(?:and|or)$",
        re.I,
    )
    author_coord_re = re.compile(
        r"\b(?!(?:in|of|from|by|via|for|to|at|on|with|see|cf|compare|recently|moreover|"
        r"however|furthermore|indeed|also|here|there|then|and|or|but|while|whereas|"
        r"although|though|since|that)\b)[A-Za-z][A-Za-z'-]*\s+"
        r"(?:\\(?:no|text|paren|auto)?cite(?:t|p|author|year|alp)?\*?(?:\s*\[[^\]]*\]){0,2}\s*\{[^}]+\}\s*,\s*)+"
        r"(?:(?:and|or)\s+)?$"
    )
    for c_cs in _iter_cite_calls(body_no_math):
        cmd_cs = c_cs["cmd"]
        if cmd_cs not in {"cite", "citep", "parencite", "autocite"}:
            continue
        right = body_no_math[c_cs["end"] : c_cs["end"] + 45]
        has_strong = bool(strong_cite_verb_re.match(right))
        has_copula = bool(copula_verb_re.match(right))
        if not (has_strong or has_copula):
            continue
        left_raw = body_no_math[max(0, c_cs["start"] - 120) : c_cs["start"]]
        has_blank_line = bool(re.search(r"\n\s*\n\s*$", left_raw))
        left = left_raw.rstrip(" \t\r\n~")
        if abbrev_end_re.search(left) or author_coord_re.search(left):
            continue
        sent_init = (not left) or has_blank_line or left.endswith((".", "!", "?", ";", ":", "\\item"))
        clause_init = left.endswith(",") or (bool(clause_adv_re.search(left)) and not prep_coord_re.search(left))
        if (sent_init and (has_strong or has_copula)) or (clause_init and has_strong):
            fn, ln, src = _loc_no_math(c_cs["start"])
            cite_span = body_no_math[c_cs["start"] : c_cs["end"]]
            snippet = re.sub(r"\s+", " ", (left_raw[-18:] + cite_span + right[:20])).strip()
            bare_cite_subjects.append((fn, ln, snippet[:80], src.strip()[:90]))

    # Also strip structural commands/args so keys/labels never trigger repeated words
    body_prose_cites = _mask_cite_spans_preserving_newlines(body_no_math, token="__CMD__")
    body_prose = re.sub(
        r"\\(?:begin|end|label|(?:eq|c|C|auto|page)?ref\*?)\s*\{[^}]*\}",
        _mask_cmd_preserving_newlines,
        body_prose_cites,
    )
    _loc_prose = _make_line_locator(body_prose)
    repeated_words = []
    for m in re.finditer(r"\b([A-Za-z]{2,})\s+\1\b", body_prose, flags=re.I):
        fn, ln, src = _loc_prose(m.start())
        phrase = re.sub(r"\s+", " ", m.group(0))
        repeated_words.append((fn, ln, phrase, src.strip()[:90]))

    # Obvious a/an mismatches (preserve inline math head token; ignore uppercase mid-sentence constants like 'Theorem A is')
    def _mask_with_inline_head(m):
        txt = m.group(0)
        nl = "\n" * txt.count("\n")
        if txt.startswith("$") and not txt.startswith("$$"):
            inner = re.sub(r"\s+", " ", txt[1:-1]).strip()
            return f"__IMATH_{inner}__ {nl}"
        if txt.startswith("\\("):
            inner = re.sub(r"\s+", " ", txt[2:-2]).strip()
            return f"__IMATH_{inner}__ {nl}"
        return f" __DMATH__ {nl}"

    # Unwrap common emphasis commands so 'a \emph{analytic}' is visible
    body_art = math_span_re.sub(_mask_with_inline_head, body_joined)
    body_art = re.sub(r"\\(?:emph|textit|textbf|textrm|text|underline)\s*\{([^{}]*)\}", r"\1", body_art)
    body_art = _mask_cite_spans_preserving_newlines(body_art, token="__CMD__")
    body_art = re.sub(
        r"\\(?:begin|end|label|(?:eq|c|C|auto|page)?ref\*?)\s*\{[^}]*\}",
        _mask_cmd_preserving_newlines,
        body_art,
    )
    _loc_art = _make_line_locator(body_art)

    article_mismatches = []
    u_long_exc = re.compile(
        r"^(?:unif|uniq|unit|univa|unive|union|unary|use|usu|ut(?:il|opia)|ubiq|uk|euclid|one|once)",
        re.I,
    )
    h_silent_exc = re.compile(r"^(?:hon(?:est|or|our)|hour|heir)", re.I)
    math_vowel_re = re.compile(
        r"^__IMATH_(?:(?:A|E|F|H|I|L|M|N|O|R|S|X|a|e|f|i|l|m|n|o|r|s|x)(?![A-Za-z])|\\(?:ell|alpha|varepsilon|epsilon|eta|omega)\b)"
    )

    # 1) lowercase 'a' or sentence-initial 'A'
    for m in re.finditer(r"(?:(?<=^)|(?<=[.!?\n{])\s*|(?<=\\item)\s+|(?<=\s))(a)\s+([A-Za-z][A-Za-z-]*|__IMATH_[^\s]+)", body_art):
        art, nxt = m.group(1), m.group(2)
        is_vowel_word = bool(re.match(r"^[aeiouAEIOU]", nxt)) and not u_long_exc.match(nxt)
        is_vowel_math = bool(math_vowel_re.match(nxt))
        if is_vowel_word or is_vowel_math:
            fn, ln, src = _loc_art(m.start(1))
            clean_nxt = nxt.replace("__IMATH_", "$").replace("__", "$")
            article_mismatches.append((fn, ln, f"{art} {clean_nxt}", src.strip()[:90]))
    for m in re.finditer(r"(?:^|[.!?]\s+)(A)\s+([A-Za-z][A-Za-z-]*|__IMATH_[^\s]+)", body_art, flags=re.M):
        art, nxt = m.group(1), m.group(2)
        is_vowel_word = bool(re.match(r"^[aeiouAEIOU]", nxt)) and not u_long_exc.match(nxt)
        is_vowel_math = bool(math_vowel_re.match(nxt))
        if is_vowel_word or is_vowel_math:
            fn, ln, src = _loc_art(m.start(1))
            clean_nxt = nxt.replace("__IMATH_", "$").replace("__", "$")
            article_mismatches.append((fn, ln, f"{art} {clean_nxt}", src.strip()[:90]))

    # 2) 'an' / 'An' before consonant-initial or long-u words (ignore macros/math/initialisms)
    for m in re.finditer(r"\b(an)\s+([A-Za-z][A-Za-z-]*)", body_art, flags=re.I):
        art, nxt = m.group(1), m.group(2)
        if nxt.startswith("__"):
            continue
        if h_silent_exc.match(nxt):
            continue
        if re.match(r"^[aeiouAEIOU]", nxt) and not u_long_exc.match(nxt):
            continue
        if re.match(r"^(?:[FHLMNRSX](?:[A-Z0-9-]+|$)|nth\b)", nxt):
            continue
        fn, ln, src = _loc_art(m.start(1))
        article_mismatches.append((fn, ln, f"{art} {nxt}", src.strip()[:90]))

    # Inline \bibitem hygiene
    bib_missing_period = []
    bib_single_hyphen_pages = []
    bib_math_in_emph = []
    paper_no_keys = []
    article_keys = []
    bare_article_num_keys = []
    emph_cmd_re = re.compile(r"\\(?:emph|textit)\b")
    bibitem_re = re.compile(r"\\bibitem(?:\s*\[[^\]]*\])?\s*\{([^}]+)\}")
    cur_key = None
    cur_loc = None
    cur_chunks = []

    def _check_inline_entry():
        nonlocal cur_key, cur_loc, cur_chunks
        if cur_key is None or cur_loc is None:
            cur_key = None
            cur_loc = None
            cur_chunks = []
            return
        txt = " ".join(c.strip() for c in cur_chunks if c.strip()).strip()
        if txt and not txt.endswith("."):
            bib_missing_period.append((cur_loc[0], cur_loc[1], cur_key, txt[-35:]))
        stripped = re.sub(r"\\href\s*\{[^}]*\}\s*\{[^}]*\}", " ", txt)
        stripped = re.sub(r"\\url\s*\{[^}]*\}", " ", stripped)
        stripped = re.sub(r"\b(?:ISBN|ISSN|arXiv|UMI\s+No\.?)\s*[:.]?\s*[A-Za-z0-9.-]+", " ", stripped, flags=re.I)
        for hm in re.finditer(r"(?<!-)(?<!\.)\b(\d+)-(\d+)\b(?!-)(?!\.)", stripped):
            bib_single_hyphen_pages.append((cur_loc[0], cur_loc[1], cur_key, hm.group(0)))

        # Paper No. vs. Article vs. bare electronic article-ID style consistency
        has_paper_no = bool(re.search(r"\bPaper\s+No\.?", stripped))
        has_article_word = bool(re.search(r"\b(?:Article(?:\s+No\.?)?|Art\.)\s*~?\d+", stripped))
        has_pages_or_range = bool(re.search(r"(?:\b\d+\s*--\s*\d+|\bpp?\.\s*~?\d)", stripped))
        if has_paper_no:
            paper_no_keys.append(cur_key)
        elif has_article_word:
            article_keys.append(cur_key)
        elif not has_pages_or_range and re.search(
            r"\((?:19|20)\d\d\)\s*,\s*(?:no\.\s*~?\d+\s*,\s*)?\d{5,7}\s*\.?\s*$",
            stripped,
        ):
            bare_article_num_keys.append(cur_key)

        # Upright math macros inside \emph{...$...$} causing roman/italic jumps
        pos_e = 0
        while pos_e < len(txt):
            me = emph_cmd_re.search(txt, pos_e)
            if not me:
                break
            span_txt, next_pos = _parse_braced_group(txt, me.end())
            if span_txt is None:
                pos_e = me.end()
                continue
            pos_e = next_pos
            for mm in re.finditer(r"(?<!\\)\$([^$]+)(?<!\\)\$|\\\((.+?)\\\)", span_txt):
                inner_m = mm.group(1) if mm.group(1) is not None else mm.group(2)
                bad_tok = re.search(r"\\(?:mathrm|operatorname|text|textrm|textup)\b", inner_m)
                if not bad_tok and upright_macros:
                    for um in re.finditer(r"\\([A-Za-z]+)", inner_m):
                        if um.group(1) in upright_macros:
                            bad_tok = um
                            break
                if bad_tok:
                    bib_math_in_emph.append((cur_loc[0], cur_loc[1], cur_key, mm.group(0)[:60]))

        cur_key = None
        cur_loc = None
        cur_chunks = []

    for fn, ln, clean, _ in bib_rows:
        m_endbib = re.search(r"\\end\s*\{thebibliography\}", clean)
        if m_endbib:
            before_end = clean[: m_endbib.start()]
            if cur_key is not None and before_end.strip():
                cur_chunks.append(before_end)
            _check_inline_entry()
            continue
        matches = list(bibitem_re.finditer(clean))
        if not matches:
            if cur_key is not None:
                cur_chunks.append(clean)
            continue
        pos = 0
        for m in matches:
            pre = clean[pos : m.start()]
            if cur_key is not None and pre.strip():
                cur_chunks.append(pre)
            _check_inline_entry()
            cur_key = m.group(1).strip()
            cur_loc = (fn, ln)
            cur_chunks = []
            pos = m.end()
        tail = clean[pos:]
        if cur_key is not None and tail.strip():
            cur_chunks.append(tail)
    _check_inline_entry()

    pre_body_text = "\n".join(r[2] for r in preamble_rows + body_rows)
    metadata = {
        "has_email": bool(re.search(r"\\email(?:\s*\[[^\]]*\])?\s*\{", pre_body_text)),
        "has_subjclass": bool(re.search(r"\\subjclass(?:\s*\[[^\]]*\])?\s*\{", pre_body_text)),
        "has_keywords": bool(re.search(r"\\keywords\s*\{", pre_body_text)),
        "has_thanks": bool(re.search(r"\\thanks\s*\{", pre_body_text)),
    }

    bib_article_style_drift = (bool(paper_no_keys) and bool(article_keys)) or (
        (bool(paper_no_keys) or bool(article_keys)) and bool(bare_article_num_keys)
    )

    return {
        "filename": base_name,
        "filename_non_ascii": filename_non_ascii,
        "non_ascii_hits": non_ascii_hits,
        "non_ascii_breakdown": non_ascii_breakdown,
        "brace_final_depth": depth,
        "brace_negative_lines": brace_negative_lines,
        "repeated_words": repeated_words,
        "article_mismatches": article_mismatches,
        "bare_cite_subjects": bare_cite_subjects,
        "grammar_splices": grammar_splices,
        "cadence_hotspots": cadence_hotspots,
        "bib_missing_period": bib_missing_period,
        "bib_single_hyphen_pages": bib_single_hyphen_pages,
        "bib_math_in_emph": bib_math_in_emph,
        "bib_article_style": {
            "drift": bib_article_style_drift,
            "paper_no_keys": paper_no_keys,
            "article_keys": article_keys,
            "bare_article_num_keys": bare_article_num_keys,
        },
        "metadata": metadata,
    }


def _strip_optional_alignat_arg(text: str, start_idx: int, env: str) -> int:
    """If env is alignat/xalignat/xxalignat[*], skip mandatory {cols} group."""
    if env.rstrip("*") in {"alignat", "xalignat", "xxalignat"}:
        j = start_idx
        n = len(text)
        while j < n and text[j].isspace():
            j += 1
        if j < n and text[j] == "{":
            end = text.find("}", j + 1)
            if end != -1:
                return end + 1
    return start_idx


def _finalize_block(block, numbered_eqs, labels, suppressed_row_labels, aux_verify_notices):
    """Resolve candidate row labels across an entire finished display block."""
    rows_info = block["rows"]
    env = block["env"]
    block_numbered_indices = [
        idx for idx, r in enumerate(rows_info)
        if r["has_content"] and ((not block["starred"] and not r["nonum"]) or r["tagged"])
    ]
    deferred_bound_indices = set()
    for idx, r in enumerate(rows_info):
        is_num = r["has_content"] and ((not block["starred"] and not r["nonum"]) or r["tagged"])
        for k in r["labels"]:
            if is_num:
                if labels[k]:
                    fn_k, ln_k, env_k, _, _ = labels[k][-1]
                    labels[k][-1] = (fn_k, ln_k, env_k, True, "confirmed")
            elif r["nonum"]:
                later_all = [j for j in block_numbered_indices if j > idx]
                later_unlabeled = [
                    j for j in later_all
                    if not rows_info[j]["labels"] and j not in deferred_bound_indices
                ]
                loc = r["start"] or block["start"]
                if later_unlabeled and idx == 0 and not r["has_content_before_label"]:
                    j_target = later_unlabeled[0]
                    deferred_bound_indices.add(j_target)
                    tgt_loc = rows_info[j_target]["start"] or block["start"]
                    if labels[k]:
                        fn_k, ln_k, env_k, _, _ = labels[k][-1]
                        labels[k][-1] = (fn_k, ln_k, env_k, True, "aux_verify")
                    aux_verify_notices.append((
                        loc[0], loc[1], env, k,
                        f"Block-start label '{k}' precedes \\notag row before numbered row at L{tgt_loc[1]}; verify exact binding in .aux"
                    ))
                elif later_all:
                    suppressed_row_labels.append((
                        loc[0], loc[1], env, k,
                        f"Label '{k}' is on a \\notag/\\nonumber row while downstream numbered row(s) exist (next at L{(rows_info[later_all[0]]['start'] or block['start'])[1]}); verify in .aux"
                    ))
                else:
                    suppressed_row_labels.append((
                        loc[0], loc[1], env, k,
                        f"Label '{k}' on \\notag/\\nonumber row with no subsequent numbered row in {env} block"
                    ))

    for idx in block_numbered_indices:
        r = rows_info[idx]
        loc = r["start"] or block["start"]
        lbls = r["labels"][:] if r["labels"] else ([] if idx not in deferred_bound_indices else ["<deferred>"])
        numbered_eqs.append((loc[0], loc[1], env, lbls))


def analyze_tex(
    main_tex: str,
    aux_override: str = "",
    log_override: str = "",
    profile: str = "general",
    pdf_override: str = "",
    strict: bool = False,
    strict_layout: bool = False,
    compiler_exit_code=None,
):
    load_state = {"brace_depth": 0, "ended_doc": False, "visited_files": []}
    rows, missing_includes, cyclic_includes = load_tex_recursive(main_tex, state=load_state)
    if not rows:
        raise FileNotFoundError(f"Could not read TeX file: {main_tex}")
    rows = _coalesce_split_commands(
        rows,
        {
            "label": {"star": False, "max_opts": 0, "paren_fallback": False},
            "begin": {"star": False, "max_opts": 0, "paren_fallback": False},
            "end": {"star": False, "max_opts": 0, "paren_fallback": False},
            "bibitem": {"star": False, "max_opts": 1, "paren_fallback": False},
            "bibliography": {"star": False, "max_opts": 0, "paren_fallback": False},
            "addbibresource": {"star": False, "max_opts": 1, "paren_fallback": False},
            "tag": {"star": True, "max_opts": 0, "paren_fallback": True},
        },
    )
    preamble, body, bib = split_sections(rows)
    body_text = "\n".join(r[2] for r in body)

    abstract_info = extract_abstract(body)
    bib_audit = audit_bibliography_and_citations(main_tex, preamble, body, bib)
    external_bib_paths = bib_audit.pop("_external_bib_paths", [])
    macro_audit = audit_preamble_macros(preamble, body)

    labels = defaultdict(list)  # key -> list of (file, line, env_hint, row_is_num_or_deferred, status)
    env_stack = []
    numbered_eqs = []  # (file, line, env, [labels])
    suppressed_row_labels = []  # (file, line, env, key, msg)
    aux_verify_notices = []     # (file, line, env, key, msg)
    left_right_mismatches = []

    active_block = None

    def new_row():
        return {"start": None, "has_content": False, "has_math_content": False, "has_content_before_label": False, "nonum": False, "tagged": False, "labels": []}

    for fname, lno, clean, _ in body:
        pos = 0
        line_touched_display = active_block is not None

        for m in TOKEN_RE.finditer(clean):
            seg = clean[pos : m.start()]
            if active_block is not None and seg.strip():
                cur_row = active_block["rows"][-1]
                if cur_row["start"] is None:
                    cur_row["start"] = (fname, lno)
                cur_row["has_content"] = True
                cur_row["has_math_content"] = True

            if m.group("beginend"):
                kind = m.group("beginend")
                env = m.group("env")
                if kind == "begin":
                    env_stack.append(env)
                    if env in ALL_OUTER_EQ_ENVS and active_block is None:
                        active_block = {
                            "env": env,
                            "starred": env.endswith("*"),
                            "multi": (env in MULTI_EQ_ENVS or env in STARRED_MULTI_ENVS),
                            "start": (fname, lno),
                            "inner_depth": 0,
                            "rows": [new_row()],
                        }
                        line_touched_display = True
                        pos = _strip_optional_alignat_arg(clean, m.end(), env)
                        continue
                    elif active_block is not None and env in INNER_MATH_ENVS:
                        active_block["inner_depth"] += 1
                        cur_row = active_block["rows"][-1]
                        if cur_row["start"] is None:
                            cur_row["start"] = (fname, lno)
                        cur_row["has_content"] = True
                        cur_row["has_math_content"] = True
                else:
                    if active_block is not None and env in INNER_MATH_ENVS and active_block["inner_depth"] > 0:
                        active_block["inner_depth"] -= 1
                    elif active_block is not None and env == active_block["env"]:
                        _finalize_block(active_block, numbered_eqs, labels, suppressed_row_labels, aux_verify_notices)
                        active_block = None
                    if env_stack and env_stack[-1] == env:
                        env_stack.pop()
                    elif env in env_stack:
                        idx = len(env_stack) - 1 - env_stack[::-1].index(env)
                        env_stack = env_stack[:idx]

            elif m.group("dopen"):
                if active_block is None:
                    active_block = {
                        "env": "\\[",
                        "starred": True,
                        "multi": False,
                        "start": (fname, lno),
                        "inner_depth": 0,
                        "rows": [new_row()],
                    }
                    line_touched_display = True

            elif m.group("dclose"):
                if active_block is not None and active_block["env"] == "\\[":
                    _finalize_block(active_block, numbered_eqs, labels, suppressed_row_labels, aux_verify_notices)
                    active_block = None
                    line_touched_display = True

            elif m.group("ddollar"):
                if active_block is None:
                    active_block = {
                        "env": "$$",
                        "starred": True,
                        "multi": False,
                        "start": (fname, lno),
                        "inner_depth": 0,
                        "rows": [new_row()],
                    }
                    line_touched_display = True
                elif active_block["env"] == "$$":
                    _finalize_block(active_block, numbered_eqs, labels, suppressed_row_labels, aux_verify_notices)
                    active_block = None
                    line_touched_display = True

            elif m.group("label"):
                key = m.group("label").strip()
                cur = env_stack[-1] if env_stack else "text"
                if active_block is not None and (
                    active_block["env"] in {"\\[", "$$"}
                    or cur in INNER_MATH_ENVS
                    or cur == active_block["env"]
                ):
                    cur = active_block["env"]
                    cur_row = active_block["rows"][-1]
                    if cur_row["start"] is None:
                        cur_row["start"] = (fname, lno)
                    if cur_row["has_math_content"]:
                        cur_row["has_content_before_label"] = True
                    cur_row["labels"].append(key)
                    cur_row["has_content"] = True
                    labels[key].append((fname, lno, cur, False, "pending"))
                else:
                    is_ok = cur in EQREF_ALLOWED_ENVS
                    labels[key].append((fname, lno, cur, is_ok, "confirmed" if is_ok else "non_eq"))

            elif m.group("nonum"):
                if active_block is not None:
                    cur_row = active_block["rows"][-1]
                    if cur_row["start"] is None:
                        cur_row["start"] = (fname, lno)
                    cur_row["nonum"] = True

            elif m.group("tag"):
                if active_block is not None:
                    cur_row = active_block["rows"][-1]
                    if cur_row["start"] is None:
                        cur_row["start"] = (fname, lno)
                    cur_row["tagged"] = True
                    cur_row["has_content"] = True
                    cur_row["has_math_content"] = True

            elif m.group("rowbreak"):
                if active_block is not None and active_block["multi"] and active_block["inner_depth"] == 0:
                    active_block["rows"].append(new_row())

            pos = m.end()

        tail = clean[pos:]
        if active_block is not None and tail.strip():
            cur_row = active_block["rows"][-1]
            if cur_row["start"] is None:
                cur_row["start"] = (fname, lno)
            cur_row["has_content"] = True
            cur_row["has_math_content"] = True

        n_left = len(re.findall(r"\\left\b", clean))
        n_right = len(re.findall(r"\\right\b", clean))
        if n_left != n_right and not line_touched_display and active_block is None:
            left_right_mismatches.append((fname, lno, n_left, n_right, clean.strip()[:100]))

    total_left = len(re.findall(r"\\left\b", body_text))
    total_right = len(re.findall(r"\\right\b", body_text))

    all_refs = []
    body_joined_refs, loc_body_refs = _make_row_locator(body, os.path.basename(main_tex))
    for m_r in re.finditer(r"([A-Za-z~\s]{0,20})(\\(?:(eq|c|C|auto|page)?ref)\*?\s*\{([^}]+)\})", body_joined_refs):
        prefix = m_r.group(1)
        cmd = (m_r.group(3) or "") + "ref"
        fname, lno, _ = loc_body_refs(m_r.start(2))
        keys = [k.strip() for k in m_r.group(4).split(",") if k.strip()]
        for k in keys:
            all_refs.append((fname, lno, cmd, k, prefix + "\\" + cmd + "{" + k + "}"))

    ref_key_counts = Counter(k for _, _, _, k, _ in all_refs)
    duplicate_labels = {k: [(fn, ln, env) for fn, ln, env, _, _ in v] for k, v in labels.items() if len(v) > 1}
    undefined_refs = [(fn, ln, cmd, k) for fn, ln, cmd, k, _ in all_refs if k not in labels]

    eq_label_keys = {
        k for k, locs in labels.items()
        if any(is_num for _, _, _, is_num, _ in locs)
    }
    unreferenced_eq_labels = sorted(k for k in eq_label_keys if ref_key_counts[k] == 0)
    unlabeled_numbered_eqs = [(fn, ln, env) for fn, ln, env, lbls in numbered_eqs if not lbls]

    ref_mismatches = []
    for fn, ln, cmd, k, ctx in all_refs:
        if cmd == "eqref" and k in labels:
            if not any(is_num and (env in ALL_OUTER_EQ_ENVS | {"subequations", "\\[", "$$"}) for _, _, env, is_num, _ in labels[k]):
                ref_mismatches.append((fn, ln, f"\\eqref used on non-numbered/suppressed label '{k}'"))
        m_pre = re.search(r"\b(Theorem|Lemma|Proposition|Corollary|Definition|Remark|Example|Section)\s*[~\s]*$", ctx.split("\\")[0], re.I)
        if m_pre and k in labels:
            word = m_pre.group(1).lower()
            envs = {env.lower() for _, _, env, _, _ in labels[k]}
            conflict_map = {
                "theorem": {"lemma", "lem", "proposition", "prop", "corollary", "cor"},
                "lemma": {"theorem", "thm", "proposition", "prop", "corollary", "cor"},
                "proposition": {"theorem", "thm", "lemma", "lem", "corollary", "cor"},
                "corollary": {"theorem", "thm", "lemma", "lem", "proposition", "prop"},
            }
            if word in conflict_map and (envs & conflict_map[word]):
                ref_mismatches.append((fn, ln, f"Prefix '{m_pre.group(1)}' mismatches label env {sorted(envs)} for '{k}'"))

    drift = {
        "phi_vs_varphi": {"\\phi": len(re.findall(r"\\phi(?![a-zA-Z])", body_text)), "\\varphi": len(re.findall(r"\\varphi(?![a-zA-Z])", body_text))},
        "epsilon_vs_varepsilon": {"\\epsilon": len(re.findall(r"\\epsilon(?![a-zA-Z])", body_text)), "\\varepsilon": len(re.findall(r"\\varepsilon(?![a-zA-Z])", body_text))},
        "emptyset_vs_varnothing": {"\\emptyset": len(re.findall(r"\\emptyset(?![a-zA-Z])", body_text)), "\\varnothing": len(re.findall(r"\\varnothing(?![a-zA-Z])", body_text))},
        "domain_notation": {
            "\\mathrm{Dom}": len(re.findall(r"\\mathrm\s*\{\s*Dom\s*\}", body_text)),
            "\\operatorname{Dom}": len(re.findall(r"\\operatorname\s*\{\s*Dom\s*\}", body_text)),
            "\\mathrm/\\operatorname{dom}": len(re.findall(r"\\(?:mathrm|operatorname)\s*\{\s*dom\s*\}", body_text)),
        },
        "disc_vs_disk": {"disc": len(re.findall(r"\bdiscs?\b", body_text, re.I)), "disk": len(re.findall(r"\bdisks?\b", body_text, re.I))},
        "center_vs_centre": {"center": len(re.findall(r"\bcenters?\b", body_text, re.I)), "centre": len(re.findall(r"\bcentres?\b", body_text, re.I))},
        "neighbor_vs_neighbour": {"neighbor*": len(re.findall(r"\bneighbor(?:s|ing|hood|hoods)?\b", body_text, re.I)), "neighbour*": len(re.findall(r"\bneighbour(?:s|ing|hood|hoods)?\b", body_text, re.I))},
        "ize_vs_ise": {
            "-ize": len(re.findall(r"\b(?:character|normal|factor|general|local|regular|linear|diagonal|stabil|real|minim|maxim|symmetr)iz(?:e|es|ed|ing|ation)\b", body_text, re.I)),
            "-ise": len(re.findall(r"\b(?:character|normal|factor|general|local|regular|linear|diagonal|stabil|real|minim|maxim|symmetr)is(?:e|es|ed|ing|ation)\b", body_text, re.I)),
        },
    }
    if profile == "complex-operators":
        drift["semigroup_hyphen"] = {"semigroup": len(re.findall(r"\bsemigroups?\b", body_text, re.I)), "semi-group": len(re.findall(r"\bsemi-groups?\b", body_text, re.I))}
        drift["koenigs_diacritic"] = {"Koenigs": len(re.findall(r"\bKoenigs\b", body_text)), "Königs": len(re.findall(r"K(?:ö|\\\"o|\\\"\{o\})nigs", body_text))}

    by_the_thm = []
    bare_math_after_period = []
    adjacent_inline_math = []
    handwave_hits = []
    handwave_re = re.compile(r"\b(obviously|clearly|trivially|evidently|analogously|similarly|mild conditions?|suitable (?:assumptions?|conditions?))\b", re.I)

    stmt_env_re = re.compile(r"^(?:theorem[A-Za-z0-9]*|thm|proposition|prop|lemma|lem|corollary|cor)\*?$", re.I)
    cites_in_statements = []
    statement_optional_titles = []
    remarks_list = []
    active_stmt = None  # (env, fname, start_lno)
    active_stmt_rows = []
    active_remark = None  # (fname, start_lno, first_text)
    coset_bracket_hits = []
    has_pmod = bool(re.search(r"\\pmod\b", body_text))

    def _flush_stmt_cites():
        nonlocal active_stmt, active_stmt_rows
        if active_stmt is not None and active_stmt_rows:
            s_joined, s_loc = _make_row_locator(active_stmt_rows, active_stmt[1])
            for c_st in _iter_cite_calls(s_joined):
                c_fn, c_ln, _ = s_loc(c_st["start"])
                cites_in_statements.append((c_fn, c_ln, active_stmt[0], c_st["keys_raw"].strip()))
        active_stmt = None
        active_stmt_rows = []

    for fname, lno, clean, raw_line in body:
        # Track formal statement environments and remarks across expanded body rows
        for m_env in re.finditer(r"\\(begin|end)\s*\{([^}]+)\}(?:\s*\[([^\]]+)\])?", clean):
            kind_e, env_e, opt_e = m_env.group(1), m_env.group(2).strip(), m_env.group(3)
            if kind_e == "begin":
                if stmt_env_re.match(env_e):
                    if active_stmt is not None:
                        _flush_stmt_cites()
                    active_stmt = (env_e, fname, lno)
                    active_stmt_rows = []
                    if opt_e and opt_e.strip():
                        statement_optional_titles.append((fname, lno, env_e, opt_e.strip()))
                elif env_e.lower().rstrip("*") == "remark":
                    active_remark = [fname, lno, clean[m_env.end():].strip()]
            else:
                if active_stmt is not None and env_e == active_stmt[0]:
                    active_stmt_rows.append((fname, lno, clean[: m_env.start()], raw_line))
                    _flush_stmt_cites()
                elif active_remark is not None and env_e.lower().rstrip("*") == "remark":
                    st_fn, st_ln, preview = active_remark
                    n_lines = lno - st_ln + 1
                    remarks_list.append((st_fn, st_ln, lno, n_lines, preview[:75]))
                    active_remark = None

        if active_remark is not None and not active_remark[2]:
            stripped_rem = re.sub(r"\\label\s*\{[^}]+\}", "", clean).strip()
            if stripped_rem and not re.match(r"\\begin\s*\{remark", stripped_rem):
                active_remark[2] = stripped_rem[:75]

        if active_stmt is not None:
            active_stmt_rows.append((fname, lno, clean, raw_line))

        for m_cb in re.finditer(r"\[[^\]\n]+\]\s*=\s*\[[^\]\n]+\]", clean):
            # Ignore array/tabular/matrix optional args like \begin{...}[t] or simple index expressions; look for quotient wording on same/nearby line
            coset_bracket_hits.append((fname, lno, m_cb.group(0)[:70]))

        if re.search(r"\bby\s+the\s+(Theorem|Lemma|Proposition|Corollary|Remark|Section|Example)\s+(?:[A-Z0-9]+|\\(?:c|C|auto)?ref)", clean):
            by_the_thm.append((fname, lno, clean.strip()[:110]))
        for m_bm in re.finditer(r"(?<!i\.e)(?<!e\.g)(?<!etc)(?<!resp)\.\s+\$[^$]", clean):
            bare_math_after_period.append((fname, lno, clean[max(0, m_bm.start()-15):m_bm.end()+20].strip()))
        for m_adj in re.finditer(r"(?<!\$)\$[^$\n]+\$[ \t]+\$[^$\n]+\$(?!\$)", clean):
            adjacent_inline_math.append((fname, lno, m_adj.group(0)[:80]))
        for m_hw in handwave_re.finditer(clean):
            handwave_hits.append((fname, lno, m_hw.group(1), clean.strip()[:100]))

    if active_stmt is not None:
        _flush_stmt_cites()

    oversized_remarks = [r for r in remarks_list if r[3] >= 25]
    remarks_summary = {
        "count": len(remarks_list),
        "max_lines": max((r[3] for r in remarks_list), default=0),
        "oversized": oversized_remarks,
    }
    quotient_style_drift = has_pmod and bool(coset_bracket_hits)

    n_sections = len(re.findall(r"\\section\*?\s*\{", body_text))
    n_theorems = len(re.findall(r"\\begin\s*\{(?:theorem[A-Z0-9]*|thm)\*?\}", body_text, re.I))
    n_lemmas = len(re.findall(r"\\begin\s*\{(?:lemma[A-Z0-9]*|lem)\*?\}", body_text, re.I))
    n_props = len(re.findall(r"\\begin\s*\{(?:proposition[A-Z0-9]*|prop)\*?\}", body_text, re.I))
    n_cors = len(re.findall(r"\\begin\s*\{(?:corollary[A-Z0-9]*|cor)\*?\}", body_text, re.I))

    all_source_paths = load_state["visited_files"] + external_bib_paths
    aux_log_audit = audit_aux_and_log(
        main_tex,
        aux_override,
        log_override,
        aux_verify_notices,
        suppressed_row_labels,
        source_paths=all_source_paths,
        pdf_override=pdf_override,
        compiler_exit_code=compiler_exit_code,
    )
    hygiene_audit = audit_submission_hygiene(main_tex, preamble, body, bib)

    res = {
        "file": main_tex,
        "profile": profile,
        "counts": {
            "preamble_lines": len(preamble),
            "body_lines": len(body),
            "bib_lines": len(bib),
            "missing_includes": len(missing_includes),
            "cyclic_includes": len(cyclic_includes),
            "sections": n_sections,
            "theorems": n_theorems,
            "propositions": n_props,
            "lemmas": n_lemmas,
            "corollaries": n_cors,
            "labels_total": len(labels),
            "numbered_eq_rows": len(numbered_eqs),
            "left_vs_right": [total_left, total_right],
        },
        "missing_includes": missing_includes,
        "cyclic_includes": cyclic_includes,
        "abstract": abstract_info,
        "labels_and_refs": {
            "duplicate_labels": duplicate_labels,
            "undefined_refs": undefined_refs,
            "unreferenced_eq_labels": unreferenced_eq_labels,
            "unlabeled_numbered_eqs_count": len(unlabeled_numbered_eqs),
            "unlabeled_numbered_eqs_sample": unlabeled_numbered_eqs[:15],
            "suppressed_row_labels": suppressed_row_labels,
            "aux_verify_notices": aux_verify_notices,
            "ref_mismatches": ref_mismatches,
        },
        "bibliography": bib_audit,
        "macro_consistency": macro_audit,
        "drift": drift,
        "linear_reading_and_rigor": {
            "cites_in_statements": cites_in_statements,
            "statement_optional_titles": statement_optional_titles,
            "remarks_summary": remarks_summary,
            "quotient_style_drift": quotient_style_drift,
            "has_pmod": has_pmod,
            "coset_bracket_hits": coset_bracket_hits,
            "by_the_theorem_hits": by_the_thm,
            "bare_math_after_period_count": len(bare_math_after_period),
            "bare_math_after_period_sample": bare_math_after_period[:12],
            "adjacent_inline_math_count": len(adjacent_inline_math),
            "adjacent_inline_math_sample": adjacent_inline_math[:12],
            "line_left_right_unbalanced_count": len(left_right_mismatches),
            "line_left_right_unbalanced_sample": left_right_mismatches[:12],
            "handwave_words_count": len(handwave_hits),
            "handwave_words_sample": handwave_hits[:25],
        },
        "aux_and_log": aux_log_audit,
        "submission_hygiene": hygiene_audit,
    }
    res["summary"] = build_triage_summary(res, strict=strict, strict_layout=strict_layout)
    return res


def build_triage_summary(res, strict: bool = False, strict_layout: bool = False):
    """Classify findings into ERROR, REVIEW, and INFO with PASS/FAIL/UNVERIFIED status."""
    c = res["counts"]
    ab = res["abstract"]
    lr = res["labels_and_refs"]
    bib = res["bibliography"]
    mc = res["macro_consistency"]
    rr = res["linear_reading_and_rigor"]
    aux = res["aux_and_log"]["aux"]
    log = res["aux_and_log"]["log"]
    pdf = res["aux_and_log"].get("pdf", {})
    compiler_rc = res["aux_and_log"].get("compiler_exit_code")
    sh = res["submission_hygiene"]

    strict_effective = bool(strict or strict_layout)
    errors = []
    reviews = []

    def _add(bucket, code, count, detail):
        if count:
            bucket.append({"code": code, "count": count, "detail": detail})

    # ERROR: deterministic hard defects
    _add(errors, "missing_includes", c["missing_includes"], "Missing \\input/\\include files")
    _add(errors, "cyclic_includes", c["cyclic_includes"], "Cyclic \\input/\\include detected")
    _add(errors, "missing_bib_files", len(bib["missing_bib_files"]), "Missing external .bib files")
    _add(errors, "duplicate_labels", len(lr["duplicate_labels"]), "Duplicate \\label keys")
    _add(errors, "undefined_refs", len(lr["undefined_refs"]), "Undefined cross-references")
    _add(errors, "suppressed_row_labels", len(lr["suppressed_row_labels"]), "Label on \\notag/\\nonumber row")
    _add(errors, "duplicate_bib_keys", len(bib["duplicate_bib_keys"]), "Duplicate bibliography keys")
    _add(errors, "undefined_cites", len(bib["undefined_cites"]), "Undefined \\cite keys")
    brace_err_count = (1 if sh["brace_final_depth"] != 0 else 0) + len(sh["brace_negative_lines"])
    _add(errors, "unbalanced_braces", brace_err_count, "Unbalanced curly braces")
    if compiler_rc not in (None, 0):
        _add(errors, "compiler_exit_nonzero", 1, f"Compiler exited with non-zero code {compiler_rc}")
    if aux.get("present"):
        _add(errors, "stale_aux", 1 if aux.get("stale") else 0, f"Companion .aux is older than {aux.get('newest_source', 'source')}")
        _add(errors, "unresolved_deferred_labels", len(aux.get("unresolved_deferred_labels", [])), "Deferred equation labels missing/empty in .aux")
    if log.get("present"):
        _add(errors, "stale_log", 1 if log.get("stale") else 0, f"Companion .log is older than {log.get('newest_source', 'source')}")
        _add(errors, "tex_errors", len(log.get("tex_errors", [])), "TeX compilation errors in .log")
        _add(errors, "ref_bib_warnings", len(log.get("ref_bib_warnings", [])), "Reference/citation warnings in .log")
        _add(errors, "missing_characters", len(log.get("missing_characters", [])), "Missing glyph warnings in .log")
        _add(reviews, "unclassified_log_diagnostics", len(log.get("unclassified_diagnostics", [])), "Unclassified file:line diagnostics in .log")

    active_build = bool(aux.get("present") or log.get("present") or strict_effective or pdf.get("explicit"))
    if pdf.get("present") and active_build:
        _add(errors, "stale_pdf", 1 if pdf.get("stale") else 0, f"Companion .pdf is older than {pdf.get('newest_source', 'source')}")
        _add(errors, "empty_pdf", 0 if pdf.get("non_empty") else 1, "Companion .pdf is empty (0 bytes)")
    elif pdf.get("present") and pdf.get("stale"):
        _add(reviews, "stale_pdf", 1, f"Existing .pdf is older than {pdf.get('newest_source', 'source')} (recompile before submission)")

    # REVIEW: heuristic/contextual items requiring human judgment (or ERROR under --strict-layout)
    if log.get("present"):
        if strict_layout:
            _add(errors, "overfull_hbox", log.get("overfull_hbox_count", 0), "Overfull \\hbox under --strict-layout mode")
        else:
            _add(reviews, "overfull_hbox", log.get("overfull_hbox_count", 0), "Overfull \\hbox layout warnings in .log")
    _add(reviews, "ref_mismatches", len(lr["ref_mismatches"]), "Potential \\eqref / Theorem-prefix mismatches")
    _add(reviews, "unreferenced_eq_labels", len(lr["unreferenced_eq_labels"]), "Unreferenced equation labels")
    if not aux.get("present"):
        _add(reviews, "deferred_aux_notices", len(lr["aux_verify_notices"]), "Deferred \\notag-block labels need .aux verification")
    _add(reviews, "uncited_bib_keys", len(bib["uncited_bib_keys"]), "Uncited bibliography entries")
    _add(reviews, "preprint_only_bib_keys", len(bib["preprint_only_bib_keys"]), "Preprint-only citations (verify published status)")
    if ab is not None:
        ab_issues = len(ab["cites"]) + len(ab["refs"]) + len(ab["explicit_theorem_mentions"]) + (1 if ab["has_display_math"] else 0)
        _add(reviews, "abstract_cites_or_refs", ab_issues, "Abstract contains cites, internal refs, theorem numbers, or display math")
    macro_bp = len(mc["zero_arg_bypass"]) + len(mc["norm_macro_bypass"]) + len(mc["operator_macro_bypass"])
    _add(reviews, "macro_bypasses", macro_bp, "Raw bypasses of preamble custom macros")
    drift_count = sum(1 for v in res["drift"].values() if sum(1 for cnt in v.values() if cnt > 0) > 1)
    _add(reviews, "notation_or_spelling_drift", drift_count, "Mixed notation or UK/US spelling variants")
    _add(reviews, "cites_in_statements", len(rr["cites_in_statements"]), "\\cite inside formal theorem/lemma/prop/cor boxes")
    _add(reviews, "statement_optional_titles", len(rr["statement_optional_titles"]), "Optional [Title] brackets on statement boxes")
    _add(reviews, "oversized_remarks", len(rr["remarks_summary"]["oversized"]), "Remarks >= 25 lines")
    _add(reviews, "quotient_style_drift", 1 if rr["quotient_style_drift"] else 0, "Mixed \\pmod and [coset] bracket notation")
    _add(reviews, "by_the_theorem", len(rr["by_the_theorem_hits"]), "'by the Theorem/Lemma ...' phrasing")
    _add(reviews, "bare_math_sentence_start", rr["bare_math_after_period_count"], "Sentence starting with bare inline math")
    _add(reviews, "adjacent_inline_math", rr["adjacent_inline_math_count"], "Adjacent inline math spans '$...$ $...$'")
    _add(reviews, "line_left_right_unbalanced", rr["line_left_right_unbalanced_count"], "Single-line \\left/\\right imbalance outside display blocks")
    _add(reviews, "handwave_words", rr["handwave_words_count"], "Hand-wave phrases (obviously/clearly/mild...)")
    _add(reviews, "repeated_words", len(sh["repeated_words"]), "Repeated consecutive words outside math")
    _add(reviews, "article_mismatches", len(sh["article_mismatches"]), "Suspicious a/an article choices")
    _add(reviews, "bare_cite_subjects", len(sh["bare_cite_subjects"]), "Bare \\cite used as English subject")
    _add(reviews, "grammar_splices", len(sh["grammar_splices"]), "Potential comma-splice or grammar slips")
    ch = sh["cadence_hotspots"]
    _add(reviews, "cadence_runs", len(ch["give_runs_ge3"]) + len(ch["repeated_opener_runs_ge4"]), "Repetitive give-runs (>=3) or opener-runs (>=4)")
    bib_hyg = (
        len(sh["bib_missing_period"])
        + len(sh["bib_single_hyphen_pages"])
        + len(sh["bib_math_in_emph"])
        + (1 if sh["bib_article_style"]["drift"] else 0)
    )
    _add(reviews, "bib_hygiene", bib_hyg, "Inline bibliography punctuation/hyphen/style notices")
    _add(reviews, "non_ascii_filename", 1 if sh["filename_non_ascii"] else 0, "Non-ASCII characters in main .tex filename (check target journal/arXiv policy)")
    _add(reviews, "non_ascii_source", len(sh["non_ascii_hits"]), "Non-ASCII characters in source (check target journal/arXiv vs XeLaTeX policy)")

    unverified_reasons = []
    if not aux.get("present"):
        unverified_reasons.append("missing_aux")
    elif not aux.get("non_empty"):
        unverified_reasons.append("empty_aux")
    if aux.get("present") and aux.get("stale"):
        unverified_reasons.append("stale_aux")

    if not log.get("present"):
        unverified_reasons.append("missing_log")
    else:
        if not log.get("non_empty"):
            unverified_reasons.append("empty_log")
        elif not log.get("completion_verified"):
            unverified_reasons.append("incomplete_log")
        if log.get("stale"):
            unverified_reasons.append("stale_log")
        if log.get("no_pages"):
            unverified_reasons.append("no_pages_of_output")
        if log.get("tex_errors"):
            unverified_reasons.append("tex_errors")

    if not pdf.get("present"):
        unverified_reasons.append("missing_pdf")
    else:
        if not pdf.get("non_empty"):
            unverified_reasons.append("empty_pdf")
        if pdf.get("stale"):
            unverified_reasons.append("stale_pdf")
    if compiler_rc not in (None, 0):
        unverified_reasons.append("compiler_exit_nonzero")

    build_verified = len(unverified_reasons) == 0
    if errors:
        status = "FAIL"
    elif not build_verified:
        status = "UNVERIFIED"
    else:
        status = "PASS"

    total_cites = len(bib["cite_calls"])
    info = {
        "abstract_effective_words": ab["effective_words"] if ab is not None else 0,
        "sections": c["sections"],
        "theorems": c["theorems"],
        "propositions": c["propositions"],
        "lemmas": c["lemmas"],
        "corollaries": c["corollaries"],
        "numbered_eq_rows": c["numbered_eq_rows"],
        "bib_entries": bib["bib_keys_unique"],
        "located_cites_ratio": f"{bib['located_cite_calls_count']}/{total_cites}" if total_cites else "0/0",
        "give_ratio_pct": round(ch["give_ratio_pct"], 1),
        "frontmatter_metadata": sh["metadata"],
    }

    return {
        "status": status,
        "strict_layout": bool(strict_layout),
        "build_verified": build_verified,
        "unverified_reasons": unverified_reasons,
        "error_count": sum(item["count"] for item in errors),
        "review_count": sum(item["count"] for item in reviews),
        "errors": errors,
        "reviews": reviews,
        "info": info,
    }


def print_human_report(res):
    c = res["counts"]
    sm = res["summary"]
    print(f"=== Heuristic LaTeX QA Report: {res['file']} [profile={res.get('profile', 'general')}] ===")
    print("(Static heuristic linter; inspects .aux/.log/.pdf automatically when present.)")
    print("\n[0. Triage Summary]")
    print(f"  - Status: {sm['status']} (build_verified={sm['build_verified']}, ERROR_items={sm['error_count']}, REVIEW_items={sm['review_count']})")
    if sm.get("unverified_reasons"):
        print(f"  - Build unverified reasons: {', '.join(sm['unverified_reasons'])}")
    if sm["errors"]:
        print("  - ERROR (must fix):")
        for e in sm["errors"]:
            print(f"      * {e['code']}={e['count']} ({e['detail']})")
    else:
        print("  - ERROR: 0")
    if sm["reviews"]:
        rev_str = ", ".join(f"{r['code']}={r['count']}" for r in sm["reviews"][:12])
        if len(sm["reviews"]) > 12:
            rev_str += f", ... (+{len(sm['reviews']) - 12} more)"
        print(f"  - REVIEW (context judgment): {rev_str}")
    else:
        print("  - REVIEW: 0")
    print("  - Rule: ERROR must be 0; REVIEW items require context judgment—never distort math or natural prose to force REVIEW=0.")
    print(f"\nLines: preamble={c['preamble_lines']}, body={c['body_lines']}, bib={c['bib_lines']}, missing_includes={c['missing_includes']}, cyclic_includes={c['cyclic_includes']}")
    for fn, ln, tgt in res["missing_includes"][:10]:
        print(f"  MISSING INCLUDE {fn}:L{ln} -> '{tgt}'")
    for fn, ln, tgt in res["cyclic_includes"][:10]:
        print(f"  CYCLIC INCLUDE SKIPPED {fn}:L{ln} -> '{tgt}'")
    print(f"Structure: sections={c['sections']}, theorems={c['theorems']}, props={c['propositions']}, lemmas={c['lemmas']}, cors={c['corollaries']}")
    print(f"Labels={c['labels_total']}, Numbered eq rows={c['numbered_eq_rows']}, \\left/\\right={c['left_vs_right'][0]}/{c['left_vs_right'][1]}")

    ab = res["abstract"]
    print("\n[1. Abstract]")
    if ab is None:
        print("  - Not found (no \\begin{abstract}...\\end{abstract})")
    else:
        print(f"  - Effective words: {ab['effective_words']} (prose={ab['prose_words']}, math_spans={ab['math_spans']})")
        print(f"  - Citations in abstract: {ab['cites'] or 'none'}")
        print(f"  - Internal \\ref in abstract: {ab['refs'] or 'none'}")
        print(f"  - Explicit Theorem/Lemma mentions: {ab['explicit_theorem_mentions'] or 'none'}")
        print(f"  - Display math in abstract: {ab['has_display_math']}")

    lr = res["labels_and_refs"]
    print("\n[2. Labels & Cross-References]")
    print(f"  - Duplicate labels: {len(lr['duplicate_labels'])}")
    for k, locs in lr["duplicate_labels"].items():
        print(f"      DUP '{k}': {locs}")
    print(f"  - Undefined refs: {len(lr['undefined_refs'])}")
    for u in lr["undefined_refs"][:15]:
        print(f"      UNDEF {u}")
    print(f"  - Suppressed-row labels (\\notag/\\nonumber): {len(lr['suppressed_row_labels'])}")
    for sr in lr["suppressed_row_labels"][:10]:
        print(f"      SUPPRESSED-ROW LABEL {sr[:4]}: {sr[4]}")
    print(f"  - Deferred \\notag-block label notices (verify in .aux): {len(lr['aux_verify_notices'])}")
    for av in lr["aux_verify_notices"][:10]:
        print(f"      AUX-CHECK {av[:4]}: {av[4]}")
    print(f"  - Ref-type mismatches: {len(lr['ref_mismatches'])}")
    for rm in lr["ref_mismatches"][:15]:
        print(f"      MISMATCH {rm}")
    print(f"  - Unreferenced equation labels ({len(lr['unreferenced_eq_labels'])}): {lr['unreferenced_eq_labels'][:20]}")
    print(f"  - Unlabeled numbered equation rows: {lr['unlabeled_numbered_eqs_count']}")
    for ueq in lr["unlabeled_numbered_eqs_sample"][:10]:
        print(f"      UNLABELED {ueq}")

    bib = res["bibliography"]
    print("\n[3. Citations & Bibliography]")
    print(f"  - Bib entries: {bib['bib_entries_total']} ({bib['bib_keys_unique']} unique keys), cited keys={bib['cited_keys_unique']}, nocite*={bib['has_nocite_star']}")
    print(f"  - Cite call sites: total={len(bib['cite_calls'])}, with_locator={bib['located_cite_calls_count']}, bare={bib['bare_cite_calls_count']} (use --list-cites to inspect)")
    if bib["external_bib_files"]:
        print(f"  - External .bib files: {bib['external_bib_files']}")
    if bib["missing_bib_files"]:
        print(f"  - MISSING .bib files: {bib['missing_bib_files']}")
    print(f"  - Duplicate bib keys: {len(bib['duplicate_bib_keys'])}")
    for k, locs in list(bib["duplicate_bib_keys"].items())[:10]:
        print(f"      DUP BIB '{k}': {locs}")
    print(f"  - Undefined \\cite keys: {len(bib['undefined_cites'])}")
    for fn, ln, k in bib["undefined_cites"][:15]:
        print(f"      UNDEF CITE {fn}:L{ln} -> '{k}'")
    print(f"  - Uncited bib keys ({len(bib['uncited_bib_keys'])}): {bib['uncited_bib_keys'][:15]}")
    print(f"  - Preprint-only bib keys ({len(bib['preprint_only_bib_keys'])}): {bib['preprint_only_bib_keys'][:15]}")
    if bib["dual_version_bib_keys"]:
        print(f"  - Dual-version (journal + preprint note) bib keys ({len(bib['dual_version_bib_keys'])}): {bib['dual_version_bib_keys'][:15]}")

    mc = res["macro_consistency"]
    print("\n[4. Preamble Macro Consistency & Drift (Main Body Only)]")
    print(f"  - 0-arg space/symbol macro bypasses: {len(mc['zero_arg_bypass'])}")
    for z in mc["zero_arg_bypass"][:10]:
        print(f"      {z['macro']} ({z['expansion']}): macro={z['macro_uses']}, raw={z['raw_uses']} e.g. {z['sample_hits'][:3]}")
    print(f"  - Norm macro bypasses (raw \\lVert/\\|): {len(mc['norm_macro_bypass'])}")
    for nm in mc["norm_macro_bypass"][:10]:
        print(f"      {nm['macro']} ({nm['expansion']}): macro={nm['macro_uses']}, unsized_raw={nm['unsized_raw_hits']}, sized_raw={nm['sized_raw_hits']} e.g. {nm['unsized_sample'][:2]}")
    print(f"  - DeclareMathOperator bypasses: {len(mc['operator_macro_bypass'])}")
    for om in mc["operator_macro_bypass"][:10]:
        print(f"      {om['macro']} ({om['op_text']}): macro={om['macro_uses']}, raw={om['raw_uses']} e.g. {om['sample_hits'][:3]}")
    for k, v in res["drift"].items():
        vals = list(v.items())
        nonzero_styles = sum(1 for _, cnt in vals if cnt > 0)
        flag = "  <-- DRIFT!" if nonzero_styles > 1 else ""
        summary = ", ".join(f"{name}={cnt}" for name, cnt in vals)
        print(f"  - {k}: {summary}{flag}")

    rr = res["linear_reading_and_rigor"]
    print("\n[5. Linear-Reading & Rigor Hotspots]")
    print(f"  - Cites inside formal statements: {len(rr['cites_in_statements'])}")
    for c_hit in rr["cites_in_statements"][:10]:
        print(f"      {c_hit[0]}:L{c_hit[1]} [{c_hit[2]}]: \\cite{{{c_hit[3]}}}")
    print(f"  - Statement optional [Title] brackets: {len(rr['statement_optional_titles'])}")
    for st_hit in rr["statement_optional_titles"][:10]:
        print(f"      {st_hit[0]}:L{st_hit[1]} [{st_hit[2]}]: [{st_hit[3]}]")
    rs = rr["remarks_summary"]
    print(f"  - Remarks: count={rs['count']}, max_lines={rs['max_lines']}, oversized(>=25 lines)={len(rs['oversized'])}")
    for ovr in rs["oversized"][:10]:
        print(f"      {ovr[0]}:L{ovr[1]}-L{ovr[2]} ({ovr[3]} lines): {ovr[4]}")
    q_flag = "  <-- DRIFT!" if rr["quotient_style_drift"] else ""
    print(f"  - Quotient notation: pmod={rr['has_pmod']}, coset_brackets={len(rr['coset_bracket_hits'])}{q_flag}")
    for cb in rr["coset_bracket_hits"][:6]:
        print(f"      {cb[0]}:L{cb[1]}: {cb[2]}")
    print(f"  - 'by the Theorem/...' phrasing: {len(rr['by_the_theorem_hits'])}")
    for h in rr["by_the_theorem_hits"][:10]:
        print(f"      {h[0]}:L{h[1]}: {h[2]}")
    print(f"  - Bare math starting sentence ('. $...'): {rr['bare_math_after_period_count']}")
    for h in rr["bare_math_after_period_sample"][:6]:
        print(f"      {h[0]}:L{h[1]}: ...{h[2]}...")
    print(f"  - Adjacent inline math ('$...$ $...$'): {rr['adjacent_inline_math_count']}")
    for h in rr["adjacent_inline_math_sample"][:6]:
        print(f"      {h[0]}:L{h[1]}: {h[2]}")
    print(f"  - Single-line \\left/\\right imbalance (outside display blocks): {rr['line_left_right_unbalanced_count']}")
    for h in rr["line_left_right_unbalanced_sample"][:6]:
        print(f"      {h[0]}:L{h[1]} (left={h[2]}, right={h[3]}): {h[4]}")
    print(f"  - Hand-wave words (obviously/clearly/similarly/mild...): {rr['handwave_words_count']}")
    for h in rr["handwave_words_sample"][:15]:
        print(f"      {h[0]}:L{h[1]} [{h[2]}]: {h[3]}")

    al = res["aux_and_log"]
    print("\n[6. Companion .aux, .log & .pdf Inspection]")
    aux_i = al["aux"]
    log_i = al["log"]
    pdf_i = al.get("pdf", {"present": False})
    if not aux_i["present"] and not log_i["present"] and not pdf_i.get("present"):
        print("  - .aux=not found, .log=not found, .pdf=not found (static source check only)")
    else:
        if not aux_i["present"]:
            print("  - .aux: not found")
        else:
            flags = []
            if not aux_i.get("non_empty", True):
                flags.append("EMPTY!")
            if aux_i["stale"]:
                flags.append(f"STALE vs {aux_i.get('newest_source', '.tex')}!")
            stale_tag = f" [{' '.join(flags)}]" if flags else ""
            print(f"  - .aux ({os.path.basename(aux_i['path'])}{stale_tag}): labels={aux_i['labels_count']}, bibcites={aux_i['bibcites_count']}")
            for item in aux_i["resolved_deferred_labels"]:
                print(f"      RESOLVED IN AUX {item[0]}:L{item[1]} '{item[3]}' -> ({item[4]}) p.{item[5] or '?'}")
            for item in aux_i["unresolved_deferred_labels"]:
                print(f"      UNRESOLVED IN AUX {item[0]}:L{item[1]} '{item[3]}': {item[4]}")
        if not log_i["present"]:
            print("  - .log: not found")
        else:
            flags = []
            if not log_i.get("non_empty", True):
                flags.append("EMPTY!")
            if log_i["stale"]:
                flags.append(f"STALE vs {log_i.get('newest_source', '.tex')}!")
            if log_i.get("no_pages"):
                flags.append("NO PAGES!")
            elif log_i.get("non_empty", True) and not log_i.get("completion_verified"):
                flags.append("INCOMPLETE LOG!")
            stale_tag = f" [{' '.join(flags)}]" if flags else ""
            print(
                f"  - .log ({os.path.basename(log_i['path'])}{stale_tag}): errors={len(log_i['tex_errors'])}, "
                f"ref/bib_warnings={len(log_i['ref_bib_warnings'])}, overfull_hbox={log_i['overfull_hbox_count']}, "
                f"missing_chars={len(log_i['missing_characters'])}, completion_verified={log_i.get('completion_verified')}"
            )
            for err, lnref in log_i["tex_errors"][:5]:
                print(f"      ERROR ({lnref or '?'}): {err}")
            for loc_r, diag_msg in log_i.get("unclassified_diagnostics", [])[:5]:
                print(f"      DIAG ({loc_r}): {diag_msg}")
            for w in log_i["ref_bib_warnings"][:8]:
                print(f"      WARN: {w}")
            for ov in log_i["overfull_hbox_top"][:5]:
                print(f"      OVERFULL {ov['pt']}pt (lines {ov['lines']})")
            for mc_line in log_i["missing_characters"][:5]:
                print(f"      {mc_line}")
        if not pdf_i.get("present"):
            print("  - .pdf: not found")
        else:
            flags = []
            if not pdf_i.get("non_empty", True):
                flags.append("EMPTY!")
            if pdf_i.get("stale"):
                flags.append(f"STALE vs {pdf_i.get('newest_source', '.tex')}!")
            pdf_tag = f" [{' '.join(flags)}]" if flags else ""
            print(f"  - .pdf ({os.path.basename(pdf_i['path'])}{pdf_tag}): size={pdf_i.get('size', 0)} bytes")

    sh = res["submission_hygiene"]
    nb = sh["non_ascii_breakdown"]
    bas = sh["bib_article_style"]
    print("\n[7. Submission Readiness & Text Hygiene]")
    fn_status = f"False ({sh['filename']} -> Non-ASCII filename detected; check the target submission platform's requirements)" if sh["filename_non_ascii"] else "True"
    print(f"  - Filename ASCII-safe: {fn_status}")
    print(
        f"  - Non-ASCII chars in source: {len(sh['non_ascii_hits'])} "
        f"(body_other={nb['body_other']}, body_latin_diacritics={nb['body_latin_diacritics']}, "
        f"bib_latin_diacritics={nb['bib_latin_diacritics']}, other={nb['other']})"
    )
    for zone, fn, ln, chars, latin_only in sh["non_ascii_hits"][:8]:
        kind = "latin-diacritic" if latin_only else "non-latin/punct"
        print(f"      NON-ASCII [{zone}/{kind}] {fn}:L{ln}: {chars!r}")
    print(f"  - Brace balance: final_depth={sh['brace_final_depth']}, negative_lines={len(sh['brace_negative_lines'])}")
    for fn, ln in sh["brace_negative_lines"][:5]:
        print(f"      UNBALANCED_BRACE {fn}:L{ln}")
    print(f"  - Repeated words (incl. cross-line): {len(sh['repeated_words'])}")
    for fn, ln, phrase, src in sh["repeated_words"][:8]:
        print(f"      REPEAT {fn}:L{ln}: {phrase!r} in {src}")
    print(f"  - Suspicious a/an articles: {len(sh['article_mismatches'])}")
    for fn, ln, phrase, src in sh["article_mismatches"][:8]:
        print(f"      ARTICLE {fn}:L{ln}: {phrase!r} in {src}")
    print(f"  - Bare \\cite as English subject: {len(sh['bare_cite_subjects'])}")
    for fn, ln, snip, src in sh["bare_cite_subjects"][:8]:
        print(f"      BARE_CITE_SUBJ {fn}:L{ln}: {snip!r} in {src}")
    print(f"  - Grammar splices (, then / , hence / makes that): {len(sh['grammar_splices'])}")
    for kind, fn, ln, snip, src in sh["grammar_splices"][:8]:
        print(f"      SPLICE [{kind}] {fn}:L{ln}: {snip!r} in {src}")
    ch = sh["cadence_hotspots"]
    print(
        f"  - Cadence hotspots: give_sents={ch['give_sents_count']}/{ch['prose_sents_count']} "
        f"({ch['give_ratio_pct']:.1f}%), give_runs(>=3)={len(ch['give_runs_ge3'])}, "
        f"repeated_opener_runs(>=4)={len(ch['repeated_opener_runs_ge4'])}"
    )
    for fn, ln, rlen in ch["give_runs_ge3"][:6]:
        print(f"      GIVE_RUN {fn}:L{ln}: {rlen} consecutive sentences with give/gives/giving")
    for fn, ln, word, rlen in ch["repeated_opener_runs_ge4"][:6]:
        print(f"      OPENER_RUN {fn}:L{ln}: {rlen} consecutive sentences starting with '{word}'")
    print(
        f"  - Inline bib hygiene: missing_period={len(sh['bib_missing_period'])}, "
        f"single_hyphen_pages={len(sh['bib_single_hyphen_pages'])}, "
        f"math_in_emph={len(sh['bib_math_in_emph'])}, "
        f"article_style_drift={bas['drift']}"
    )
    for fn, ln, k, tail in sh["bib_missing_period"][:8]:
        print(f"      BIB_NO_PERIOD {fn}:L{ln} '{k}': ...{tail}")
    for fn, ln, k, rng in sh["bib_single_hyphen_pages"][:8]:
        print(f"      BIB_SINGLE_HYPHEN {fn}:L{ln} '{k}': {rng}")
    for fn, ln, k, snip in sh["bib_math_in_emph"][:8]:
        print(f"      BIB_MATH_IN_EMPH {fn}:L{ln} '{k}': {snip}")
    if bas["drift"]:
        print(
            f"      BIB_ARTICLE_DRIFT: paper_no={bas['paper_no_keys']}, "
            f"article={bas['article_keys']}, bare_num={bas['bare_article_num_keys']}"
        )
    md = sh["metadata"]
    print(f"  - Frontmatter metadata: email={md['has_email']}, subjclass={md['has_subjclass']}, keywords={md['has_keywords']}, thanks={md['has_thanks']}")


def print_cite_inventory(res):
    """Print every \\cite call site with locator status for primary-source PDF audit."""
    bib = res["bibliography"]
    calls = bib["cite_calls"]
    print(f"=== Citation Call-Site Inventory: {res['file']} ===")
    for idx, c in enumerate(calls, 1):
        loc = c["locator"] or "(BARE)"
        keys = ",".join(c["keys"])
        print(f"[{idx:03d}] {c['file']}:L{c['line']} | keys={keys} | locator={loc} | {c['context']}")
    print(
        f"Total cite calls={len(calls)}, "
        f"with_locator={bib['located_cite_calls_count']}, "
        f"bare={bib['bare_cite_calls_count']}"
    )


def main():
    ap = argparse.ArgumentParser(description="Deterministic heuristic LaTeX QA linter for math papers.")
    ap.add_argument("tex_file", help="Path to main .tex file")
    ap.add_argument("--aux", default="", help="Optional path to companion .aux file")
    ap.add_argument("--log", default="", help="Optional path to companion .log file")
    ap.add_argument("--pdf", default="", help="Optional path to companion .pdf file")
    ap.add_argument(
        "--compiler-exit-code",
        type=int,
        default=None,
        help="Optional TeX compiler exit code to include in build verification",
    )
    ap.add_argument(
        "--profile",
        choices=["general", "complex-operators"],
        default="general",
        help="Optional domain check profile (default: general)",
    )
    ap.add_argument("--json", action="store_true", help="Output JSON instead of text report")
    ap.add_argument("--list-cites", action="store_true", help="List all \\cite call sites with locators and exit")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="Require fresh, non-empty .aux/.log/.pdf build verification (exit 2 if UNVERIFIED, exit 1 if FAIL)",
    )
    ap.add_argument(
        "--strict-layout",
        action="store_true",
        help="Implies --strict and promotes Overfull \\hbox to ERROR/FAIL (exit 1)",
    )
    args = ap.parse_args()
    res = analyze_tex(
        args.tex_file,
        aux_override=args.aux,
        log_override=args.log,
        profile=args.profile,
        pdf_override=args.pdf,
        strict=args.strict,
        strict_layout=args.strict_layout,
        compiler_exit_code=args.compiler_exit_code,
    )
    if args.list_cites:
        print_cite_inventory(res)
        sys.exit(0)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print_human_report(res)

    sm = res["summary"]
    if sm["status"] == "FAIL":
        sys.exit(1)
    if (args.strict or args.strict_layout) and sm["status"] == "UNVERIFIED":
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()
