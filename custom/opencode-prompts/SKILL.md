---
name: opencode-prompts
description: OpenCode 代码库内部提示词与命令模板原文索引。用于查阅或复用 OpenCode 的模型系统提示词（anthropic/gpt/gpt-astra/kimi/meta/trinity、session runner 基座）、goal 自主循环四段提示词（kickoff/judge/continuation/reminder）、内置工具提示词（patch、patch-grammar、todowrite、tool AGENTS.md）、内置命令模板（automation/initialize/review）、项目斜杠命令（commit/issues/learn/rmslop/spellcheck/translate/ai-deps）、translator agent 与 18 种语言术语表。当需要设计 agent 提示词、复刻 OpenCode 的提示词工程做法、移植其命令模板或翻译规范时使用。
---

# OpenCode Prompts & Command Templates

本 skill 收录从 `D:\boraget\opencode\opencode-dev` 抽取的 OpenCode 提示词与命令模板原文，保持英文原貌以便直接复用；说明文字为中文。

## 何时使用

- 设计或调优 agent 系统提示词、行为约束、工具使用规范时，参考 `references/system-prompts/`。
- 实现"目标驱动自主循环"（kickoff → 执行 → judge → continuation/reminder）时，参考 `references/goal/`。
- 需要复刻 OpenCode 的补丁式编辑格式（patch / patch-grammar）或 todo 工具语义时，参考 `references/tools/`。
- 需要现成的代码审查、仓库初始化、自动化命令模板时，参考 `references/commands/` 与 `references/slash-commands/`。
- 需要多语言翻译 agent 及其术语一致性方案时，参考 `references/translator/`。

## 索引

| 目录 | 内容 | 关键文件 |
| --- | --- | --- |
| `references/system-prompts/` | 按模型分化的系统提示词，含沟通风格、真实性、工具使用、编码规范等段落 | `meta.txt`（Meta MSL）、`anthropic.txt`（Claude 精简版）、`gpt.txt`、`gpt-astra.txt`、`kimi.txt`、`trinity.txt`、`system.txt`（runner 基座） |
| `references/goal/` | 自主循环提示词 | `kickoff.txt` 起跑、`judge.txt` 判定、`continuation.txt` 续跑、`reminder.txt` 提醒 |
| `references/tools/` | 工具描述与格式语法 | `patch.txt`、`patch-grammar.txt`、`todowrite.txt`、`AGENTS.md`（工具插件开发规范） |
| `references/commands/` | 内置命令模板 | `automation.txt`、`initialize.txt`（生成 AGENTS.md）、`review.txt`（代码审查） |
| `references/slash-commands/` | 项目斜杠命令 | `commit.md`、`issues.md`、`learn.md`、`rmslop.md`、`spellcheck.md`、`translate.md`、`ai-deps.md` |
| `references/translator/` | 翻译 agent 与术语表 | `translator.md`、`glossary/`（18 个语言文件，`README.md` 为使用说明） |

## 使用方式

1. 先按上表定位目录，再读取具体文件；提示词文件多为纯文本（`.txt`），可直接照搬结构改写为当前 harness 的版本。
2. 系统提示词中形如 `{{MODEL_NAME}}` 的占位符为模板变量，复用时替换为目标模型标识。
3. 命令模板中 `$ARGUMENTS` 为用户参数占位符；`!` 前缀的行为为内置 shell 注入语法。
4. 术语表（`glossary/*.md`）以英文术语为锚点强制统一译名，翻译类任务应优先据此对齐，再处理行文。

## 边界

- 本 skill 只提供原文与索引，不替代 opencode 官方文档；API/配置类问题应先查 `opencode-guide` skill 指向的官方文档页。
- 修改本仓库代码时的工程约定，见 `opencode-dev` skill，不在本 skill 范围内。
