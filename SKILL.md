---
name: math-paper-revision
description: >-
  Reviews, restructures, tightens proofs, polishes mathematical English, and runs
  deterministic LaTeX QA on proof-based mathematics manuscripts toward journal or
  arXiv submission. Use when asked to audit, revise, polish prose, check notation
  consistency, run blind-review arbitration, or check submission readiness on a
  math draft. Do NOT use for inventing proofs from scratch, non-mathematical
  essays, homework or exam solutions, or software and code documentation.
license: MIT
---

# Mathematics Paper Revision Router

Modular 6-stage workflow for proof-based mathematics drafts. **Progressive
disclosure**: read only the reference sections needed for the active mode, one hop
deep from this file.

## 1. Mode Router (Load On Demand)

- **Mode A — Quick Pre-Submission / LaTeX QA**: Run `check_tex.py <main.tex>`, check
  `.aux`/`.log` plus PDF last-page orphan lines, and read only
  `references/盲审隔离提示词与红笔仲裁手册.md` §四. Keep prose and structure intact.
- **Mode B — Prose Polish, Anti-AI & Red-Pen**: Run `check_tex.py <main.tex>`, and read
  only `references/数学论文高频句式与防雷手册.md` §四 +
  `references/盲审隔离提示词与红笔仲裁手册.md` §三.
- **Mode C — Structure, Notation & Symbol-Recall Audit**: Read only
  `references/数学论文修改与审校总规范.md` §二 & §四 (plus
  `references/数学论文写作实证参考手册.md` for global structure selection).
- **Mode D — Full 6-Stage Revision Sprint**: Run Stages 1 → 6 strictly in macro-to-micro
  order; load each reference module only upon entering its stage.
- **Optional Domain Pack (`complex-operators`)**: Read
  `references/数学论文高频句式与防雷手册.md` §一–§三 and pass
  `--profile complex-operators` to `check_tex.py` *only* for complex analysis, analytic
  function spaces, operator theory, resolvents, or semigroups.

## 2. Step 0: Scope, Posture & Authorization Gate

1. **Target & Baseline**: Confirm the main `.tex`/`.pdf`, edit-in-place vs dated copy,
   and record a clean baseline (`git status` / `diff`).
2. **Strict Non-Sycophantic Posture**: Never pander to drafts or external reviews; verify
   claims, citations, and compressions against primary sources and reader scratch-work.
3. **Authorization Modes**:
   - `audit_only`: Prioritized report only; no edits to `.tex`.
   - `meaning_preserving_polish`: Execute Stage 1/2/3B/4/5/6 edits directly; isolate
     mathematical changes (new lemma, swapped proof, dropped hypothesis, stronger
     claim) for explicit user approval.
   - `methodological_and_math_revision`: Also execute Stage 3A simplifications with full
     downstream re-verification.
4. **Deterministic QA First**: Run `python3 <skill>/scripts/check_tex.py <main.tex>`
   (`--profile complex-operators` if applicable; `--list-cites` for citation inventory).
5. **Reporting**: Group by `数学错误/缺口`, `数学变更候选`, `解释不足`, and
   `保义润色/可选风格` with exact file/line references and check scope.

## 3. 6-Stage Execution Map

- **Stage 1 — Architecture & Grading**: Grade results `A`–`E`, prune orphan lemmas,
  proof-fossils, zero-citation examples, and off-axis tangents via the DAG; flatten
  single-theorem sections and choppy `\subsection`s; demote pure-tool `Theorem`s to
  `Lemma`s; convert summary `Remark`s to prose (keep counterexamples); run the **4-way
  deletion cascade** (orphan `\eqref`, `\bibitem`, local defs, singular/plural refs);
  state Main Theorems early (`Sec. 1–2`), place proof engines mid-paper (**30%–65%**),
  and close cleanly (never on a blunt limitation disclaimer).
- **Stage 2 — Notation & Concise Statements**: Lock a 3-tier scope table (global,
  section, proof-local), apply **Symbol Diet & Scope Sinking** (cut 1–2-use aliases,
  sink proof-only symbols into `\begin{proof}`, push section-only symbols out of Sec. 1–2,
  and prefer `Unless stated otherwise,` over rigid `Throughout,` when later sections
  relax standing hypotheses), and fix signs/quotients/normalizations once. Run the
  3-trigger **Symbol-Recall Audit** (anchor ≥ 1–2 sentences before formal
  statements/proofs when symbols return after ≥ 3 silent sections, were hidden inside an
  earlier *proof*, or switch function spaces). Apply **3-tier Symbol-Collision
  Arbitration** (disambiguate collisions with global letters, same-domain nearby
  subscripts, or parenthetical hijacks; preserve canonical terms and disjoint local
  scratch). Keep theorem boxes to core invariants without `\cite` or one-off `[Title]`,
  while keeping scope hypotheses and quantifiers inside.
- **Stage 3 — Proofs (`3A` Method → `3B` Exposition)**: `3A` (opt-in): check canonical
  conjugations, transfer, scope limits, and sharpness without adding assumptions. `3B`:
  before long constructions or space switches, state targets and obstructions (start short
  proofs directly from the decisive identity, signposting only at structural pivots with
  no lecture-note bloat); specify fixed-vs-free choice order (induction, error budgets,
  limits), just-in-time hypothesis/citation interfaces (especially at endpoints or
  quotients), and upfront dependency order for shared or out-of-order claims; close each
  technical block back to the theorem; pre-chunk and cite *or* derive, shortening
  routine substitution/algebra while keeping non-inferable steps (test functions,
  parameter choices, cross-space identities, domains, limit interchanges, branch cuts,
  quotient steps, non-reflexive endpoints).
- **Stage 4 — Front Matter (Post-Body Lock)**: Title ~8–12 words; Abstract ~60–115 words
  (zero internal theorem numbers or `[n]` cites; split multi-level right-branching
  openers, retain lightweight causal connectors so de-AI passes avoid flat shopping-list
  prose, and never join distinct objects with `In contrast,`); 4-block Intro (state the
  central problem before auxiliary operators, sink lemma-specific history to its tool
  section, keep secondary later-section formulas out of intro `Theorem A`); 5-point
  reverse alignment (ranges, hypotheses, strength, endpoints, numbers) + anti-inflation.
- **Stage 5 — Linear Reading, Citations & QA**: Split overloaded sentences; ban bare
  `\cite` subjects, `the Theorem X`, and bundled chapter cites covering distinct claims;
  replace contested external signs/constants with a short self-contained proof + neutral
  note, and check primary PDFs before accepting review "missing gap" claims; catch comma
  splices (`, then`, `, hence`), `In particular,` on strengthened claims, and post-rewrite
  double modifiers; unify spelling. Tighten non-formal prose (incl. 4+ same-opener survey
  chains, 3+ `give` runs, template example closers) under the **4 math exemptions** (`--`
  ranges/names, standard passive, precision qualifiers, LaTeX compounds/meaning). Audit
  `--list-cites` via pure-text PDF extraction.
- **Stage 6 — Blind Review, Red-Pen & Gate**: `6A`: Fresh isolated math & prose blind
  reviews. `6B`: Arbitrate via Human-Author Red-Pen Table (fix slips/collisions; reject
  over-polishing shorthand, canonical terms, and $h\downarrow 0$ *when* $h$ is not a
  global symbol). `6C`: Recompile and require zero tolerance on `check_tex.py`
  (`errors=0`, `ref/bib_warnings=0`, `overfull_hbox=0`, `missing_chars=0`,
  `brace_final_depth=0`, `repeated_words=0`, `article_mismatches=0`,
  `bare_cite_subjects=0`, `grammar_splices=0`, bib hygiene, UK/US parity). Inspect changed
  pages + final PDF page for 1–3 line orphan overflows, dropped equation numbers on their
  own line, and cross-page split inline arrows/relations; run `latexmk -c`, verify metadata
  (`\email`/MSC 2020/keywords), and keep submission filenames/sources pure 7-bit ASCII.

## 4. Reference Index (Single-Level On-Demand)

| File (`./references/`) | Scope | Load When |
|---|---|---|
| [数学论文修改与审校总规范.md](./references/数学论文修改与审校总规范.md) | `[General]` | Step 0, Stages 1–5 rigor, recall triggers, 12-item gate |
| [数学论文写作实证参考手册.md](./references/数学论文写作实证参考手册.md) | `[General*]` | Stage 1 & 4 structural/abstract benchmarks |
| [数学论文段落级改稿实战范例.md](./references/数学论文段落级改稿实战范例.md) | `[Domain Ex.]` | Worked `Before → After` Stage 2, 3B, 4, 5 samples |
| [数学论文高频句式与防雷手册.md](./references/数学论文高频句式与防雷手册.md) | `[Mixed]` | **§四 `[General]`** anti-AI; **§一–§三 `[Complex Pack]`** |
| [盲审隔离提示词与红笔仲裁手册.md](./references/盲审隔离提示词与红笔仲裁手册.md) | `[General]` | Stage 6 SOP, blind-review prompts, Red-Pen, 5-item gate |
