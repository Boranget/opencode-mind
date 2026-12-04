# 权限矩阵与语义

来源：`packages/core/src/plugin/agent.ts`

## 权限条目的形状

```
{ action: "允许的动作模式", resource: "资源模式", effect: "allow" | "deny" | "ask" }
```

- 支持通配：`action: "*"`、`resource: "*"`。
- 匹配顺序按列表先后生效，因此**先写全局 deny，再逐条 allow**是最稳的写法。
- `ask` 是介于两者之间的第三态：允许调用，但需要人工确认。适合"合法但敏感"的资源。

## Explore 的完整矩阵（deny-all + 白名单示例）

按 `agent.ts` 中的声明顺序：

| 顺序 | action | resource | effect | 含义 |
| --- | --- | --- | --- | --- |
| 1 | `*` | `*` | deny | 基线：一切禁止 |
| 2 | `shell` | `*` | allow | 允许执行命令（提示词另行约束为只读） |
| 3 | `grep` | `*` | allow | 内容检索 |
| 4 | `glob` | `*` | allow | 文件定位 |
| 5 | `webfetch` | `*` | allow | 抓取网页 |
| 6 | `websearch` | `*` | allow | 联网检索 |
| 7 | `read` | `*` | allow | 读文件 |
| 8 | `read` | `*.env` | ask | 环境变量文件：需确认 |
| 9 | `read` | `*.env.*` | ask | 其他 env 变体（`.env.local` 等）：需确认 |
| 10 | `read` | `*.env.example` | allow | 样板文件视同普通文件 |
| 11 | `subagent` | `*` | deny | 探索角色不得再嵌套派发 |
| 12 | `external_directory` | `*` | allow | 允许读工作目录之外的路径 |

注意第 8–10 条的顺序：`*.env` 与 `*.env.*` 都先 ask，`*.env.example` 最后 allow 才能覆盖前者；`subagent` 的 deny 放在末尾也不会被前面的 `*` allow 冲掉，因为它命中的是更具体的行为项。**更具体的规则要排在更宽泛的规则之后，越权项要放在授权项之后。**

同时注意：Explore **没有** `question` 权限——基线的 deny 没有被放开，因此它不能向用户提问；而 Build 显式 `{action:"question", resource:"*", effect:"allow"}`，是唯一能直接追问用户的角色。

## 语义要点

1. **没有 write / edit / patch。** 只读角色的"只读"是通过权限缺失实现的，不是靠提示词自觉；提示词里那句"禁止创建临时文件与报告"是对模型意图的补充约束，两者互补。
2. **`external_directory` 是独立权限项。** 允许读工作目录外文件需要显式授予，避免越界读取。
3. **子代理的自我约束项。** General 显式 deny `question` 与 `subagent`：子代理不能追问用户，也不能再派发下级。任何"需要用户拍板"的事必须冒泡回父会话。
4. **隐藏 agent 全 deny。** Title / Summary 不需要任何工具，权限列表直接清空，从根上排除它们顺手改代码的可能。
5. **权限与提示词的一致性检查。** 若提示词提到某工具而权限未开，模型会持续尝试并失败；若权限开了但提示词未提，模型容易滥用。两层应同步维护。

## 迁移到其他框架时的等价写法

- deny-all 基线 + 逐项授予 → 子 agent 的工具白名单（只列出可用工具，而不是继承后减掉）。
- `ask` → 需要用户确认的高危操作（写入系统路径、删除、覆盖）。
- `external_directory` → 目录越界检查（跳转 `../` 需确认）。
- 子代理 deny `subagent` → 限制嵌套深度，避免派发树爆炸。
