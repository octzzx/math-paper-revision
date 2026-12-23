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

这是一套专门用来**辅助修改英文数学论文**（投期刊或传 arXiv）的 AI 改稿流程 + LaTeX 自动检查脚本。安装命令和检查脚本的参数说明可以直接看上面的 [Installation](#installation) 和 [Standalone LaTeX QA CLI](#standalone-latex-qa-cli)。

### 这是什么？适合什么时候用？

- **适合用来做什么**：当你论文里的核心证明已经差不多写完了，想把文章结构理顺、把符号和定理陈述写干净、让证明更容易读懂、把摘要/引言和正文对齐、把英文改得更地道、对一遍参考文献和 LaTeX 编译错漏，或者让 AI 当审稿人帮你挑刺时，都可以用这套工具。
- **不适合做什么**：**不能用来从零编出缺失的证明**，也不适合非数学散文、科普文章、课程作业或代码文档。

### 为什么不直接用普通 AI 改论文？（防踩坑设计）

平时直接让普通 AI 润色或改数学论文，最容易出现四个问题，这套工具专门用来拦住它们：

1. **不会偷偷把数学改错**：只要求润色文字时，AI 不会擅自删掉定理前提、收窄参数范围（比如把 `1 ≤ p < ∞` 缩成 `1 < p < ∞`）、把“充分条件”误改成“充要条件”，也不会看到某个 `Example` 后面没再被 `\ref` 引用过就把它删掉（哪怕它其实是用来说明常数依赖或边界反例的关键例子）。
2. **写得好就不硬改，说得不对也会拦着**：本来就准确、简练、顺畅的句子会直接保留，不为了显得“干了活”而凑修改量；哪怕是你自己在对话里提了个想图省事的删减或合并建议，只要会影响后面的推论或结论成立，AI 也会先摆出依据和风险，不会盲目顺从。
3. **去掉“假大空”的 AI 腔，但不误伤正常数学表达**：重点删掉毫无意义的客套开场（比如 `It is worth noting that...`）、绕弯子的抽象名词堆砌，以及为了读起来顺口硬凑出来的“假因果关系”（把并列结论硬写成“因此……”）；同时会刻意保护严格的极限表述（如 `tends to`）、地道数学搭配（如 `associated with`、`admits a representation`、`provides a characterization`）、人名区间短横线（`--`）以及能帮读者带路的小节导语。
4. **支持独立盲审 + 自带脚本自动体检**：支持另开一个干净窗口做“不看之前修改记录”的数学与英文双盲审，避免先入为主，并按“必须改 / 可选改 / 不该乱改”把建议分类；自带纯 Python 检查脚本（不需要额外装任何依赖库），一键检查编译是否真成功、是不是只改了子文件或 `.bib` 却忘了重新编译、跨行写的 `\label` / `\cite` 有没有漏掉、以及有没有未定义引用或括号不配对等硬伤。

### 平时常见的 5 种用法

- **只改一小块**：比如只让它核查某一条定理的证明、按参考文献原文核对某几处引文、裁决审稿人的一条质疑，或者只润色摘要而不准碰正文。
- **对比新旧两版查遗漏**：把新版和上一版对比着看，一旦你改了某个主定理的条件或常数，它会自动顺着依赖关系检查后面的推论、摘要和引言有没有忘了跟着改，同时尊重前几轮已经定下来的术语习惯。
- **只润色英文、不改数学和结构**：只改语病、指代、句子衔接和去 AI 腔，保证不动定理框、不删段落、不重排章节。
- **投稿前做一次全面体检**：跑一遍自动检查脚本确认 `.aux`/`.log`/`.pdf` 都是最新的且零硬错误，再配合检查排版溢出和平台编码要求。
- **从头到尾大修一遍**：按「先理清文章骨架和依赖关系 → 统一全篇符号、精简定理陈述 → 打磨证明可读性 → 对齐标题/摘要/引言 → 检查英文与引文 → 独立盲审与投稿终检」六步一步步推进。

### 里面的 5 份中文手册各自管什么？

> 平常用的时候不需要自己全读——工具会自动根据你在做的事情，只挑最相关的那一节来用（前两份里的写作建议主要参考自公开数学论文语料，适用范围见各手册开头说明）。

| 手册文件 | 大概内容与什么时候用到 |
| --- | --- |
| [数学论文修改与审校总规范.md](./references/数学论文修改与审校总规范.md) | 改稿的总规矩：哪些能改哪些不能改、改定理时查哪几项、句间逻辑怎么对、证明怎么写更清楚、交稿前自查清单 |
| [数学论文写作实证参考手册.md](./references/数学论文写作实证参考手册.md) | 从公开数学论文里统计出来的常见结构、摘要篇幅与证明安排参考（只作启发，不是死规定） |
| [数学论文段落级改稿实战范例.md](./references/数学论文段落级改稿实战范例.md) | 具体的改稿前后对照示例（比如长证明怎么先交代目标和次序、符号怎么缩、引言怎么和正文对齐） |
| [数学论文高频句式与防雷手册.md](./references/数学论文高频句式与防雷手册.md) | 常见科研英文踩坑清单和去 AI 腔改法示例（前几节偏复分析/算子方向，第四节通用全部数学方向） |
| [盲审隔离提示词与红笔仲裁手册.md](./references/盲审隔离提示词与红笔仲裁手册.md) | 开新窗口做数学/英文隔离盲审的现成提示词、如何筛掉 AI 的过度润色，以及投稿前 5 步检查 |

### 装好后怎么向 AI 发指令？（可以直接复制参考）

按上方说明把仓库克隆到工作区 `.agents/skills/math-paper-revision` 或全局 `~/.gemini/config/skills/math-paper-revision` 后，直接用自然语言提要求即可，例如：

- **只润色、保住数学和例子**：`用 math-paper-revision 只帮我润色 Section 3 的证明和过渡句，让逻辑更顺、去掉 AI 味，但不要改动定理条件，也不要删掉里面的 Example。`
- **改了新版之后查连锁反应**：`帮我对照 v1.tex 和 v2.tex 的改动，重点检查改过的定理有没有影响到后面的推论，以及摘要和引言需不需要跟着更新。`
- **只看某一条或核对审稿意见**：`只检查 Theorem 4.1 及其引用的 [AP2009] 是否对齐，不要修改文章其他部分。`
- **投稿前体检与盲审**：`先帮我跑一下 check_tex.py --strict 检查编译日志和引用有没有硬伤，再帮我按盲审流程从头挑一遍数学和英文漏洞。`

## License

Released under the [MIT License](./LICENSE).
