# math-paper-revision

An agent skill and deterministic LaTeX QA toolkit for auditing, restructuring, tightening proofs, and polishing proof-based mathematics manuscripts toward journal or arXiv submission.

> **Language note**: [SKILL.md](./SKILL.md) and [`scripts/check_tex.py`](./scripts/check_tex.py) are written in English; the detailed reference manuals under [`references/`](./references/) are currently written in Chinese (with English mathematical examples and LaTeX templates).

## Key Features

- **6-Stage Macro-to-Micro Workflow**: Structures revisions from architecture and DAG pruning (Stage 1), 3-tier notation hygiene and concise theorem statements (Stage 2), proof simplification and readability (Stage 3A/3B), post-body front-matter alignment (Stage 4), linear English prose & primary-source citation auditing (Stage 5), to isolated blind review and pre-submission QA (Stage 6).
- **Progressive Disclosure**: Keeps [`SKILL.md`](./SKILL.md) compact (~120 lines) and routes agents to load only the needed reference manual sections on demand.
- **Proof Readability Standards**: Enforces front-loaded goals/obstructions before long constructions, explicit fixed-vs-free choice order (induction, error budgets, limits), just-in-time hypothesis and citation interfaces, closing technical blocks back to the theorem, and shortening routine algebra without padding short proofs.
- **Isolated Blind Review & Red-Pen Arbitration**: Includes anti-anchoring blind-review prompts (separating mathematical rigor from prose editing) and a Human-Author Red-Pen arbitration table to prevent AI over-polishing.
- **Deterministic LaTeX QA (`check_tex.py`)**: Checks `.aux`/`.log` staleness, compile errors, undefined/multiply-defined references, uncited bib keys, overfull `\hbox`, missing characters, brace balance, repeated words, `a`/`an` mismatches, bare `\cite` subjects, grammar splices, bibliography formatting, UK/US spelling drift, and optional `complex-operators` domain checks.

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
│   └── test_check_tex.py
└── evals/
    └── trigger_evals.json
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

# Output machine-readable JSON
python3 scripts/check_tex.py path/to/main.tex --json

# Export all \cite call sites with locators for primary-source PDF auditing
python3 scripts/check_tex.py path/to/main.tex --list-cites
```

Run the unit tests:

```bash
python3 scripts/test_check_tex.py
```

---

## 简介（中文说明）

`math-paper-revision` 是一套面向证明型数学期刊与 arXiv 论文的 Agent Skill 及确定性 LaTeX 质检脚本，按「骨架与逻辑依赖图 → 三层符号作用域与定理陈述 → 证明简化与可读性打磨（3A/3B）→ 门面三件套反向对齐 → 英文线性阅读与文献原文对账 → 防锚定隔离盲审、红笔仲裁与编译零警告门禁」六阶段流水线工作。根目录下即完整 Skill 结构，克隆至 `.agents/skills/math-paper-revision`、`~/.gemini/config/skills/math-paper-revision` 或 `~/.claude/skills/math-paper-revision` 即可开箱使用。

## License

Released under the [MIT License](./LICENSE).
