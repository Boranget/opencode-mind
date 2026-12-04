# 内置 Agent 花名册

来源：`packages/core/src/plugin/agent.ts`（120 行）

| Agent | 角色定位 | 模式 | system 提示词 | 权限特征 |
| --- | --- | --- | --- | --- |
| `Build` | 默认 agent，按配置权限执行工具 | primary | 继承基座（无专属 system） | 唯一显式 `question: allow` 的角色，即唯一能直接追问用户的 agent |
| `General` | 通用子代理：研究复杂问题、执行多步任务，可并行承担多个工作单元 | subagent | 无专属 | `question`、`subagent` 均 deny（子代理不得向用户提问、不得再嵌套派发） |
| `Explore` | 代码库探索专员，快速按模式找文件、按关键词搜代码、回答代码库问题 | subagent | `PROMPT_EXPLORE` | deny-all + 白名单（见 permission-matrix.md），无 write/edit/patch，无 question |
| `Compaction` | 上下文压缩，把长会话折叠为摘要 | primary，hidden | 无专属 | 隐藏，不由用户直接选择 |
| `Title` | 会话命名，让用户在历史列表里能找回会话 | primary，hidden | `PROMPT_TITLE` | 全部 deny |
| `Summary` | 会话结束摘要，按 PR 描述的口吻写 | primary，hidden | `PROMPT_SUMMARY` | 全部 deny |

## 设计要点

1. **primary vs subagent vs hidden(primary)**：primary 是用户可选的入口；subagent 只能由父会话通过 subagent 工具派发；hidden 的 primary 用于系统内部任务，不暴露给用户选择。
2. **question 权限是"谁能打扰用户"的闸门。** 只有 Build 放开；General 与 Explore 被 deny，Compaction/Title/Summary 因基线 deny 也没有。含义是：所有需要用户拍板的问题必须冒泡回主会话，子代理不得打断用户。
3. **General 的自我约束**：除了 question，还 deny 掉 `subagent`——子代理不能再派发下级，派发树只有一层，避免失控。
4. **Explore 把"彻底程度"交给调用方**：其 description 明确要求派发时声明 `quick` / `medium` / `very thorough` 三档，提示词里也写明"根据调用方指定的彻底程度调整检索策略"。这是把"花多少成本探索"的决策权留在主会话手里，而不是让探索 agent 自行决定。
5. **Title / Summary 的极简主义**：两个工具型 agent 只做一件小事，提示词短、权限全 deny、输出格式被明确规定（一行标题 / 2–3 句 PR 式摘要），因此不需要任何工具。
6. **Explore 提示词同时约束行为与副作用**：不仅说明"你擅长检索"，还明确"必须并行化独立调用""最终返回绝对路径""禁止创建/修改/删除/移动/复制文件，包括临时文件与报告""shell 命令必须只读"。角色边界写进提示词，与权限矩阵双重保障。

## 与提示词原文的对应

- `references/prompts/explore.txt` ← `PROMPT_EXPLORE`
- `references/prompts/title.txt` ← `PROMPT_TITLE`
- `references/prompts/summary.txt` ← `PROMPT_SUMMARY`
- 全模型通用基座 → `opencode-prompts/references/system-prompts/system.txt`（即 `session/runner/prompt/system.txt`）
- 各模型家族特化 → `opencode-prompts/references/system-prompts/{gpt,gpt-astra,anthropic,kimi,meta,trinity}.txt`
