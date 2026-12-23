# math-paper-revision

[English](#key-features) | [中文说明](#中文说明)

An agent skill and deterministic LaTeX QA toolkit for auditing, restructuring, tightening proofs, and polishing proof-based mathematics manuscripts toward journal or arXiv submission.

> **Language note**: [SKILL.md](./SKILL.md) and [`scripts/check_tex.py`](./scripts/check_tex.py) are written in English; the detailed reference manuals under [`references/`](./references/) are currently written in Chinese (with English mathematical examples and LaTeX templates).

## Key Features

- **5 Focused Workflows (Incl. Incremental Diff & Targeted Local)**: Supports `Targeted Local` (single theorem, citation PDF check, referee arbitration, or abstract-only scope lock), `Incremental Diff` (version-to-version `v1 → v2` audit preserving settled style), `Quick Submission Gate`, `Meaning-Preserving Polish`, and `Full 6-Stage Revision Sprint`.
- **Strict Guardrails & Stop-Rule**: Protects unreferenced sharpness/counterexample environments from automatic pruning, locks structural deletions/reorgs out of `meaning_preserving_polish`, pushes back non-sycophantically on unsound mathematical shortcuts, verifies substantive math changes with a **7-Point Proposition Check**, enforces Stop-Rule restraint on accurate author prose, and checks sentence-level functional payload & inter-sentence logical relations without misclassifying strict mathematical collocations (`tends to`, `associated with`, `admits a representation`) or concise structural signposts.
- **Progressive Disclosure**: Keeps [`SKILL.md`](./SKILL.md) compact (~150 lines) and routes agents to load only the needed reference manual sections on demand.
- **Proof Readability Standards**: Enforces front-loaded goals/obstructions before long constructions, explicit fixed-vs-free choice order (induction, error budgets, limits), just-in-time hypothesis and citation interfaces, closing technical blocks back to the theorem, and shortening routine algebra without padding short proofs.
- **Isolated Blind Review & Red-Pen Arbitration**: Includes anti-anchoring blind-review prompts (separating mathematical rigor from prose editing) and a Human-Author Red-Pen arbitration table to prevent AI over-polishing.
- **3-Tier Deterministic LaTeX QA (`check_tex.py`)**: Separates `ERROR` (hard compile, `-file-line-error`, fatal/`No pages`, ref/bib, brace, missing glyph, stale `.pdf`, and recursive `.tex`/`.bib` staleness defects), `REVIEW` (contextual grammar, article, cadence, drift, and `Overfull \hbox` hints), and `INFO` metrics, with unified `--strict` (`PASS`/`FAIL`/`UNVERIFIED` requiring non-empty `.aux`/`.log`/`.pdf` and log completion) and `--strict-layout` exit codes plus optional `complex-operators` domain checks.
- **Model-Agnostic Behavioral Eval Harness (`run_behavior_evals.py`)**: Stages blind per-case workspaces (`--prepare`) across 19 behavioral cases (`b01`–`b19`) and deterministically grades semantic preservation, scope locks, blind-review isolation, incremental downstream propagation, inter-sentence logic restraint, and Stop-Rule compliance (`PASS`/`FAIL`/`NEEDS_REVIEW`/`NOT_RUN`, excluding `NOT_RUN` from pass rate).

## Repository Layout

```text
math-paper-revision/
├── README.md
├── LICENSE
├── .gitignore
├── SKILL.md
├── references/
│   ├── 数学论文修改与审校总规范.md
│   ├── 数学论文写作实证参考手册.md
│   ├── 数学论文段落级改稿实战范例.md
│   ├── 数学论文高频句式与防雷手册.md
│   └── 盲审隔离提示词与红笔仲裁手册.md
├── scripts/
│   ├── check_tex.py
│   ├── run_behavior_evals.py
│   └── test_check_tex.py
└── evals/
    ├── trigger_evals.json
    └── behavior_evals.json
```

## Installation

### Antigravity

Install globally across all workspaces:

```bash
git clone https://github.com/octzzx/math-paper-revision.git ~/.gemini/config/skills/math-paper-revision
```

Or install inside a single project workspace:

```bash
git clone https://github.com/octzzx/math-paper-revision.git .agents/skills/math-paper-revision
```

### Claude Code

```bash
git clone https://github.com/octzzx/math-paper-revision.git ~/.claude/skills/math-paper-revision
```

### Codex

```bash
git clone https://github.com/octzzx/math-paper-revision.git .agents/skills/math-paper-revision
```

## Standalone LaTeX QA CLI

`scripts/check_tex.py` requires only Python 3 (standard library, zero third-party dependencies):

```bash
# General proof-based math manuscript check
python3 scripts/check_tex.py path/to/main.tex

# Attach companion .aux / .log files explicitly and enable complex-operators profile
python3 scripts/check_tex.py path/to/main.tex \
  --aux path/to/main.aux \
  --log path/to/main.log \
  --profile complex-operators

# Enforce fresh build verification (exit 2 if UNVERIFIED, exit 1 if ERROR > 0)
python3 scripts/check_tex.py path/to/main.tex --strict

# Also fail if Overfull \hbox > 0 in the final layout pass
python3 scripts/check_tex.py path/to/main.tex --strict-layout

# Output machine-readable JSON
python3 scripts/check_tex.py path/to/main.tex --json

# Export all \cite call sites with locators for primary-source PDF auditing
python3 scripts/check_tex.py path/to/main.tex --list-cites
```

Run the unit tests and behavioral eval harness:

```bash
# 30+ LaTeX QA unit tests, optional pdflatex integration, and eval harness tests
python3 scripts/test_check_tex.py -v

# List the 19 behavioral evaluation cases or stage blind workspaces
python3 scripts/run_behavior_evals.py --list
python3 scripts/run_behavior_evals.py --prepare /tmp/math_eval_ws
python3 scripts/run_behavior_evals.py --grade /tmp/math_eval_ws --json
```

---

## 中文说明

`math-paper-revision` 是一套面向**证明型英文数学论文**（期刊投稿与 arXiv 预印本）的 Agent Skill 与确定性 LaTeX 质检工具包，覆盖从局部精修、跨版本增量复核到投稿前门禁验收的完整审校流程。安装方式与命令行工具用法可直接参考上方 [Installation](#installation) 与 [Standalone LaTeX QA CLI](#standalone-latex-qa-cli)。

### 定位与适用边界

- **适用场景**：审校逻辑依赖与证明严谨性、按需优化结构、梳理三层符号作用域、提升证明可读性、对齐摘要/引言与正文定理、核查引文与数学英文篇章连贯性、开展隔离盲审与红笔仲裁，以及执行投稿前确定性 LaTeX 编译质检。
- **不适用场景**：从零发明或捏造缺失证明、非数学类散文/科普写作、课程作业或考试题解答、以及通用软件代码文档。

### 五种工作模式与核心护栏

- **按任务粒度切换五种模式**：
  - **局部单点模式（Targeted Local）**：单一定理或证明核查、引文 PDF 原文对账、审稿意见仲裁、或锁定只润色摘要/引言，严禁顺手改动未授权章节。
  - **增量审校模式（Incremental Diff）**：用于 `v1 → v2` 连续版本修改，先看 `diff`，对变动结论执行**七项命题对照**（假设、端点/参数范围、量词、结论强度、常数依赖、蕴含方向、下游联动），并保留此前已确认的术语与写作风格。
  - **快速投稿门禁（Quick Submission Gate）**：运行 `check_tex.py --strict`（可选 `--strict-layout`）核验 `.aux`/`.log`/`.pdf` 时效与硬错误清零，不改正文结构。
  - **保义润色与红笔精修（Meaning-Preserving Polish）**：只改进表达与符号衔接，严禁删除独立结果或编号环境、禁止合并/重排章节、降格定理、收窄端点或为顺畅捏造因果关系。
  - **完整六阶段大修（Full 6-Stage Sprint）**：按「逻辑依赖图（Stage 1）→ 符号与定理陈述（Stage 2）→ 证明方法与可读性 3A/3B（Stage 3）→ 标题摘要引言反向对齐（Stage 4）→ 线性阅读、句间逻辑与文献核对（Stage 5）→ 隔离盲审、红笔仲裁与编译门禁（Stage 6）」推进。
- **防止 AI 过度改写与误伤的机制**：
  - **独立判断与 Stop-Rule**：对草稿、审稿意见及作者本人提出的高风险压缩建议均保持独立核查并指出依据与风险；已准确、简练、自然的原文直接保留，不为留修改痕迹或迎合启发式 `REVIEW` 提示而硬改。
  - **单句功能与句间逻辑核验**：识别“术语空转句”与 `Thus / In particular / Moreover / By contrast` 等伪衔接，同时明确豁免严格极限（`tends to`）、功能性数学搭配（`associated with`、`admits a representation`、`provides a characterization`）、`en-dash` 区间、标准数学被动语态及具有独立导航功能的简短路标句。
  - **保护“零引用”重要反例**：全文从未被 `\ref` 引用的 `Example`/`Remark`（如证明常数不可一致选取或边界假设不可去性的反例）仅触发数学职能复核，绝不自动删除。
  - **隔离盲审与红笔仲裁**：盲审窗口严禁读取旧笔记、历史版本或 `git log`/`diff`；面对外部“补证”要求先核对原始 PDF，冲突公式/符号则补短自包含证明并配中性注记。

### 参考手册按需加载索引（`references/`）

> 为控制上下文开销，Agent 只在进入对应阶段时按需读取相应章节；其中前两类规律主要提炼自公开数学文献语料，具体适用范围以各手册开头说明为准。

| 手册文件 | 职责与适用阶段 |
| --- | --- |
| [数学论文修改与审校总规范.md](./references/数学论文修改与审校总规范.md) | 权限边界、七项命题对照、句间逻辑核验、证明 3A/3B 规范与 12 项总检清单 |
| [数学论文写作实证参考手册.md](./references/数学论文写作实证参考手册.md) | 篇章结构范式、摘要密度与证明组织方式的实证分布参考（启发式，非硬门槛） |
| [数学论文段落级改稿实战范例.md](./references/数学论文段落级改稿实战范例.md) | 涵盖符号下沉、长构造目标/次序拆解、引言对齐与精简去冗的 `Before → After` 对照范例 |
| [数学论文高频句式与防雷手册.md](./references/数学论文高频句式与防雷手册.md) | `§一–§三` 复分析/算子理论专题防雷包；`§四` 通用数学英文去 AI 腔清单与四条硬豁免条款 |
| [盲审隔离提示词与红笔仲裁手册.md](./references/盲审隔离提示词与红笔仲裁手册.md) | 隔离数学/文字双盲审 Prompt、人类作者红笔三栏仲裁表、投稿 5 件套与多模型分工边界 |

### 常用中文提问示例

安装至 `.agents/skills/math-paper-revision`（工作区）或 `~/.gemini/config/skills/math-paper-revision`（全局）后，可直接用如下方式调用：

- **保义润色（不改数学内容）**：`按 math-paper-revision 只做保义润色，检查 Section 3 证明的可读性与句间逻辑，不要删改定理条件和 Example。`
- **跨版本增量审校**：`用 Incremental Diff 模式对比 v1.tex 和 v2.tex 的改动，按七项对照表检查有没有影响下游推论和摘要引言。`
- **局部单点 / 引文仲裁**：`只核查 Theorem 4.1 及其对 [AP2009] 的引用条件是否对齐，不要改动正文其他节。`
- **投稿前 QA 与隔离盲审**：`运行 check_tex.py --strict main.tex 检查编译日志与引用完整性，并在干净窗口按盲审手册跑一轮数学盲审。`

## License

Released under the [MIT License](./LICENSE).
