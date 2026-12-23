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

## 1. Workflow Router (Load On Demand)

- **Targeted Local Mode**: Single theorem/proof audit, citation-only PDF check,
  referee-report arbitration, or abstract/intro sync. Strictly lock read/write scope
  and never modify unrequested sections.
- **Incremental Diff Mode**: Version-to-version revision (`v1 → v2`): inspect `diff`
  first, run the **7-Point Proposition Check** on changed results, and propagate along
  the DAG to downstream corollaries and front matter while preserving previously
  settled terminology and authorial style choices.
- **Quick Submission / LaTeX Gate**: Run `check_tex.py --strict <main.tex>`, check
  PDF layout/last-page orphan lines, and read `references/盲审隔离提示词与红笔仲裁手册.md` §四.
  Keep prose and structure intact.
- **Meaning-Preserving Polish & Red-Pen**: Run `check_tex.py <main.tex>`, and read
  only `references/数学论文高频句式与防雷手册.md` §四 +
  `references/盲审隔离提示词与红笔仲裁手册.md` §三. Zero structural/result deletions.
- **Full 6-Stage Revision Sprint**: Run Stages 1 → 6 strictly in macro-to-micro
  order; load each reference module only upon entering its stage.
- **Optional Domain Pack (`complex-operators`)**: Read
  `references/数学论文高频句式与防雷手册.md` §一–§三 and pass
  `--profile complex-operators` to `check_tex.py` *only* for complex analysis, analytic
  function spaces, operator theory, resolvents, or semigroups.

## 2. Step 0: Scope, Stop-Rule, Authorization & QA Triage

1. **Target & Baseline**: Confirm the main `.tex`/`.pdf`, edit-in-place vs dated copy,
   and record a clean baseline (`git status` / `diff`). **Blind-review exception:**
   Baseline inspection applies only to the coordinating editor. Isolated reviewers must
   not inspect Git status, diffs, history, prior drafts, revision notes, or earlier
   review reports; they receive only the authorized manuscript, primary references, and
   review instructions.
2. **Stop-Rule & Non-Sycophantic Posture**: Never pander to drafts, external reviews, or
   user-proposed mathematical shortcuts; verify claims, citations, and compressions
   against primary sources. If a user-requested cut, merge, or stronger phrasing risks
   weakening a theorem, dropping an endpoint, or breaking downstream results, state the
   mathematical basis and downstream risk before editing (while respecting safe authorial
   style preferences). When a statement, proof step, or passage is already accurate,
   concise, and natural, **stop and preserve the author's text**—never edit just to leave
   a trace, vary sentence length, or appease heuristic `REVIEW` hints.
3. **Authorization Modes**:
   - `audit_only`: Prioritized report only; no edits to `.tex`.
   - `meaning_preserving_polish`: Execute local exposition, notation hygiene, and prose
     edits (Stages 2/3B/4/5/6). **Forbids** deleting any standalone result or numbered
     environment (`Theorem/Proposition/Lemma/Corollary/Example/Remark`), merging or
     reordering sections, demoting theorems, changing any hypothesis, endpoint,
     quantifier, or constant dependency, or turning parallel/independent statements into
     causal or corollary claims for transition fluency; Stage 1 structural
     pruning/reorganization is **proposal-only** until explicitly approved.
   - `structural_or_math_revision`: Also executes approved Stage 1 structural changes
     and Stage 3A simplifications/scope upgrades, gated by the **7-Point Proposition
     Check** (*hypotheses, parameter/endpoint ranges, quantifiers, conclusion strength,
     constant dependencies, implication vs. equivalence direction, downstream corollaries
     & front-matter sync* — run only on substantively modified claims).
4. **Deterministic QA Triage First**: Run `python3 <skill>/scripts/check_tex.py <main.tex>`
   (`--strict` / `--strict-layout` for submission gates; `--profile complex-operators` if
   applicable; `--list-cites` for citation inventory). Separate `ERROR` (hard compile,
   ref/bib, brace, staleness defects — must be `0`), `REVIEW` (heuristic grammar, article,
   cadence, drift, or layout prompts — judge in context, never distort math or good
   prose to force `0`), and `INFO` (descriptive stats); distinguishes `PASS` / `FAIL` /
   `UNVERIFIED`.
5. **Reporting**: Group by `数学错误/缺口`, `数学变更候选`, `解释不足`, and
   `保义润色/可选风格` with exact file/line references and verified vs. unverified scope.

## 3. 6-Stage Execution Map

- **Stage 1 — Architecture & Grading**: Grade results `A`–`E` via the DAG, flatten
  single-theorem sections and choppy `\subsection`s, demote pure-tool `Theorem`s to
  `Lemma`s, and convert summary `Remark`s to prose. **Zero `\ref` citations only trigger
  a mathematical-role check, never automatic deletion**: prioritize retaining sharpness,
  parameter-dependence, counterexample, hypothesis-necessity, and scope-boundary
  environments. Run the **4-way deletion cascade** (orphan `\eqref`, `\bibitem`, local
  defs, singular/plural refs) whenever approved cuts occur. State Main Theorems early
  (`Sec. 1–2`); mid-paper proof engines (~30%–70%) serve as an empirical heuristic.
- **Stage 2 — Notation & Concise Statements**: Lock a 3-tier scope table (global,
  section, proof-local), apply **Symbol Diet & Scope Sinking** (cut 1–2-use aliases
  *only* when inline expressions are clearer without repeating bulky formulas, sink
  proof-only symbols into `\begin{proof}`, push section-only symbols out of Sec. 1–2,
  and prefer `Unless stated otherwise,` when later sections relax standing hypotheses),
  and fix signs/quotients/normalizations once. Run the 3-trigger **Symbol-Recall Audit**
  and **3-tier Symbol-Collision Arbitration** (preserve canonical terms and disjoint local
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
- **Stage 4 — Front Matter (Post-Body Lock)**: Empirical benchmarks, not hard caps—Title
  ~8–12 words; Abstract sized to result density (~60–160+ words; zero internal theorem
  numbers or `[n]` cites; split multi-level right-branching openers, retain lightweight
  causal connectors so de-AI passes avoid flat shopping lists, and never join distinct
  objects with `In contrast,`); 4-block Intro pattern (state the central problem before
  auxiliary operators, sink lemma-specific history to its tool section, keep secondary
  later-section formulas out of intro `Theorem A`); 5-point reverse alignment +
  anti-inflation sweep.
- **Stage 5 — Linear Reading, Citations & QA**: Split overloaded sentences; ban bare
  `\cite` subjects, `the Theorem X`, and bundled chapter cites covering distinct claims;
  replace contested external signs/constants with a short self-contained proof + neutral
  note, and check primary PDFs before accepting review "missing gap" claims; catch genuine
  comma splices (`, then` with new subject, `, hence`) and `In particular,` on
  strengthened claims; unify spelling. In non-formal prose, check **sentence function &
  inter-sentence logic** (each sentence must carry a real claim, explanation, scope
  condition, attribution, method note, or needed signpost; verify
  `Thus/In particular/Moreover/By contrast/This...` match the true mathematical relation
  without fabricated causality, using Theme–Rheme chaining, de-nominalization, cutting
  hollow `It is worth noting that` openers, and natural cadence only as semantic
  heuristics) under the **4 math exemptions** (`--` ranges/names, standard passive &
  technical collocations like `associated with` / `admits a representation`, strict
  limits like `tends to` & precision qualifiers, LaTeX compounds/meaning). Audit
  `--list-cites` via pure-text PDF extraction.
- **Stage 6 — Blind Review, Red-Pen & Gate**: `6A`: Fresh isolated math & prose blind
  reviews. `6B`: Arbitrate via Human-Author Red-Pen Table (enforce **Stop-Rule**; reject
  over-polishing shorthand, canonical terms, and $h\downarrow 0$ *when* $h$ is not a
  global symbol). `6C`: Recompile and run `check_tex.py --strict` requiring `status=PASS`
  (`ERROR=0` with fresh, non-empty `.aux`/`.log`/`.pdf` and verified log completion),
  while reviewing `REVIEW` items in context (apply `--strict-layout` and platform
  encoding/ASCII filename rules according to the target journal or arXiv guidelines).
  Inspect changed + final PDF pages for orphan overflows, dropped equation numbers, and
  split inline arrows/relations; run `latexmk -c` and check metadata.

## 4. Reference Index (Single-Level On-Demand)

| File (`./references/`) | Scope | Load When |
|---|---|---|
| [数学论文修改与审校总规范.md](./references/数学论文修改与审校总规范.md) | `[General]` | Step 0, Stages 1–5 rigor, recall triggers, 12-item gate |
| [数学论文写作实证参考手册.md](./references/数学论文写作实证参考手册.md) | `[General*]` | Stage 1 & 4 structural/abstract benchmarks |
| [数学论文段落级改稿实战范例.md](./references/数学论文段落级改稿实战范例.md) | `[Domain Ex.]` | Worked `Before → After` Stage 2, 3B, 4, 5 samples |
| [数学论文高频句式与防雷手册.md](./references/数学论文高频句式与防雷手册.md) | `[Mixed]` | **§四 `[General]`** anti-AI; **§一–§三 `[Complex Pack]`** |
| [盲审隔离提示词与红笔仲裁手册.md](./references/盲审隔离提示词与红笔仲裁手册.md) | `[General]` | Stage 6 SOP, blind-review prompts, Red-Pen, 5-item gate |
