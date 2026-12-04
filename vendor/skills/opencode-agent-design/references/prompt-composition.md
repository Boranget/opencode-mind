# 系统提示词分层装配

来源：`packages/core/src/plugin/optimize.ts`、`packages/core/src/session/system-prompt.ts`、`packages/core/src/session/runner/prompt/system.txt`

## 四层结构

```
第 1 层  runner 基座      session/runner/prompt/system.txt
                          ↓ 由 SessionSystemPrompt.make(tools) 渲染
第 2 层  工具指导注入      ${OPENCODE_TOOL_GUIDANCE} 占位符按启用工具替换
                          ↓ provider 插件按模型家族替换 / 追加
第 3 层  模型特化          system-prompt/{gpt,gpt-astra,anthropic,kimi,meta,trinity}.txt
                          ↓ agent 定义里的 system 字段
第 4 层  角色专属          PROMPT_EXPLORE / PROMPT_TITLE / PROMPT_SUMMARY
```

## 第 1 层：基座 + 工具指导（动态渲染）

`session/system-prompt.ts` 只有 28 行，做一件事：

```ts
export function make(tools: string[]) { return render(PROMPT, tools) }
export function render(prompt: string, tools: string[]) {
  const instructions: string[] = []
  if (tools.includes("shell")) { /* 两条 shell 规则 */ }
  if (tools.includes("write")) { /* 一条 write 规则 */ }
  if (tools.includes("edit"))  { /* 一条 edit 规则 */ }
  return prompt.replace("${OPENCODE_TOOL_GUIDANCE}", instructions.join("\n"))
}
```

注入的三类规则原文：

- `shell` 启用时：
  - `Prefer dedicated tools over shell commands; fall back to the shell when a tool cannot do what you need.`
  - `Do not chain shell commands with separators like echo "===="; or printf '---'; the output becomes noisy in a way that makes the user's side of the conversation worse.`
- `write` 启用时：用它创建文件或整体替换内容，**局部修改优先用 edit**。
- `edit` 启用时：用 `oldString` → `newString` 精确替换，二者必须不同；默认要求唯一匹配，重复出现时补充上下文或用 `replaceAll`。

设计要点：**规则是能力条件的函数**。能力集变了，提示词自动跟着变，避免"提示词描述了不存在的工具"。同时把工具选择偏好（专用工具 > shell）和输出卫生（不要拼接分隔符污染输出）写在注入层，而不是散落在各工具说明里。

## 第 2 层：模型特化（provider 插件）

`optimize.ts` 用 `make(pluginId, resolver, mode?)` 注册提示词插件，`resolver` 依据 model id 返回该家族的提示词：

| 插件 | 命中条件（model.id 小写包含） | 选用文件 | 模式 |
| --- | --- | --- | --- |
| `opencode.prompt.openai` | `gpt` | 含 `astra` → `gpt-astra.txt`，否则 `gpt.txt` | 替换基座 |
| `opencode.prompt.anthropic` | `claude` | `anthropic.txt` | **append**（追加而非替换） |
| `opencode.prompt.kimi` | `kimi` | `kimi.txt` | 替换 |
| `opencode.prompt.arcee` | `trinity` | `trinity.txt` | 替换 |
| `opencode.prompt.meta` | `muse` | `meta.txt`，`{{MODEL_NAME}}` 替换为 model.name | 替换 |

补充事实：

- resolver 返回 `undefined` 表示该模型不适用，跳过该插件。
- `AnthropicPlugin` 显式使用 `"append"`：Claude 走"基座 + 追加"，其余家族走"换成家族版基座"。这是对"基座是否可复用"的不同判断，不是随意选择。
- 同文件里 `OpenAIToolsPlugin` / `AnthropicToolsPlugin` 会删掉 `grep`/`glob` 工具，但两个插件被**故意禁用**，原因写在注释里：还没想好如何展示模型通过 shell 做重度 grep/glob 的体验。设计取舍被显式记录，而不是留白。
- `resolveModel` 用 `WeakMap` 按会话上下文缓存 model，避免每轮重复解析。

## 第 3、4 层：角色专属

agent 定义中的 `item.system = PROMPT_X` 覆盖或补充上层内容。Explore / Title / Summary 三条提示词见 `references/prompts/`。

## 分层原则总结

1. **通用行为下沉到基座**，一次维护、全局生效。
2. **模型差异上浮到 provider 层**，用 id 匹配而非硬编码分支。
3. **角色差异限制在 agent 层**，且只写该角色独有的部分。
4. **工具约束由能力集驱动**，用占位符注入而非静态罗列。
5. **替换 vs 追加要显式声明**（`"append"`），不同模型的适配策略不同。
