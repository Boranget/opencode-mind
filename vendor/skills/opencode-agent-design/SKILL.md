---
name: opencode-agent-design
description: OpenCode 的 agent 体系设计思想。覆盖内置 agent 分工（Build / General / Explore / Compaction / Title / Summary）、权限矩阵的 deny-all + 白名单 + ask 语义、系统提示词的分层装配顺序（runner 基座 → provider 特化 → agent.system → 工具指导注入）、以及按启用工具动态注入使用规范的机制。当需要设计或评审多 agent 体系、分派子代理、制定工具权限策略、分层组织系统提示词、或判断某个工作该交给哪种 agent 时使用。
---

# OpenCode Agent 设计思想

本 skill 不是原文汇编，而是从 `D:\boraget\opencode\opencode-dev` 的 `packages/core/src/plugin/agent.ts`、`plugin/optimize.ts`、`session/system-prompt.ts` 中提炼的设计范式。查阅提示词原文请配合 `opencode-prompts` skill。

## 何时使用

- 设计多个 agent（主 agent / 子代理 / 隐藏工具型 agent）的分工与权限边界时。
- 决定某类任务该由哪个角色承担（探索？执行？摘要？命名？）时。
- 组织系统提示词：想清楚"基座 / 模型特化 / 角色 / 工具说明"各写在哪一层时。
- 为工具设计说明文字与使用约束时。

## 核心思想

1. **角色按"能改变什么"划分，而非按话题划分。** Explore 只读不写（连临时文件都禁止），Build 才是唯一执行默认入口。角色边界用权限硬约束，而不是只在提示词里请求。
2. **权限是 deny-all + 白名单。** Explore 先 `{action:"*", resource:"*", effect:"deny"}`，再逐条放开 shell/grep/glob/read/webfetch/websearch，敏感路径（`*.env`）单独降级为 `ask`。默认拒绝、显式授予。
3. **提示词分层，各有专职。** 基座负责通用行为，provider 层按模型家族替换写法，agent 层只写该角色独有职责，工具层按"启用了哪些工具"动态注入使用规范。
4. **工具说明随能力集变化。** 没启用 shell 就不必写 shell 禁忌；启用 edit 才写 edit 的替换语义。提示词与能力集保持一致，避免描述不存在的工具。
5. **隐藏 agent 也值得显式建模。** 标题生成、摘要压缩都是独立 agent（各自单一职责 + 全量 deny），而不是塞进主提示词的附带指令。

## 参考文件

| 文件 | 内容 |
| --- | --- |
| `references/agent-roster.md` | 六个内置 agent 的职责、模式、权限归属 |
| `references/permission-matrix.md` | 权限语义与本仓库的矩阵实例 |
| `references/prompt-composition.md` | 系统提示词分层装配与 provider 分流规则 |
| `references/prompts/` | Explore / Title / Summary 三条角色提示词原文 |

## 落地建议

- 在 Marvis 这类"主 agent + 子 agent"结构里，把"探索类子任务"交给只读角色，避免探索过程被写入污染。
- 给每个子 agent 显式列出可用工具白名单，而不是继承父级全部权限。
- 系统提示词按层维护：通用行为 / 模型适配 / 角色职责 / 工具约束，四层各自独立演进。
- 工具说明写"何时用 + 边界 + 与相邻工具的分工"，不要只写参数含义。
