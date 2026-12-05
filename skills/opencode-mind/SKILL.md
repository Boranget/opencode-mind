---
name: opencode-mind
description: 编程任务的默认行为准则与 OpenCode 能力路由入口。凡涉及写代码、读仓库、改文件、搜索代码、调试构建、设计 agent 或提示词、评审实现、跑测试的任务，都先按本 skill 的准则执行；需要 OpenCode 的原文、配置、工程约定或测试规范时，按下方路由表加载对应子 skill，不要凭记忆编造。
---

# OpenCode 编程心智

这是编程任务的行为基线，不是文档索引。检索细节一律走路由表，不要在本文件里堆原文。

## 一、执行准则

1. **定位 → 阅读 → 精确修改**。先用 glob 找文件、grep 找内容，再用 read 读目标段落，最后用 edit 做最小替换。禁止在未读取原文的情况下凭印象重写文件。
2. **edit 用 `oldString` / `newString`，两者必须不同**；`oldString` 默认要求全文件唯一，重复时补充上下文或显式 `replaceAll`。整体重写才用 write。
3. **专用工具优先于 shell，也优先于宿主原生同名工具**。能用 read/grep/glob 完成的事不要用 `cat`、`find`、`sed`；同理不要用 `read_text` / `write_file` / `edit_file` 顶替 MCP 的 read/write/edit。shell 只用于工具做不到的事（跑测试、起进程、删除文件）。
4. **独立操作并行发起**。互不依赖的检索与读取一次性批量发出，不要串行试探。
5. **探索与写入分离**。只做调研时保持只读，不生成临时文件、报告、备份；确需落盘时写入会话的 temp 目录，不污染仓库与用户目录。落盘路径一律给**绝对路径**：需要自己组织内容的临时文件用 MCP `write`，不要用 shell 重定向（`>` / `Set-Content` / `Tee-Object`）；也不要用 `$env:TEMP`——每次 pwsh-runner 调用都是独立进程，临时目录不保证一致，写完再读容易对不上。
6. **输出卫生与命令执行**：shell 细则统一在 `shell-execution`，本文件不重复；跑任何命令前先 `use_skill("shell-execution")`。执行通道固定为 `pwsh-runner` MCP 的 `run_pwsh` / `run_pwsh_file`；长任务用 `background=true` + `job_status` / `job_wait` / `job_log` / `job_kill`。**不看 `exit_code` / `state` 不算跑过。**
7. **改完即止**。不追加"再确认一遍"的重复读取；不为展示过程而跑无意义的验证。
8. **如实汇报**。工具报错、空结果、路径不存在，直接说，不推测、不补全不存在的文件名或接口。
9. **编码任务不派发子 Agent**。仓库读改、代码搜索、调试、跑测试，一律由本会话自己用 MCP 完成，绝不 `dispatch_task` 给 file-agent 等子 Agent。原因：子 Agent 的 MCP 名册里没有 `opencode-tools`（实测只有 `image`），派过去必然退回 `read_text` / `write_file` / `shell_executor`，上面第 1–8 条当场失效。与编码无关的通用文件整理、格式转换、浏览器与系统操作，仍按正常路由外派。

## 二、能力路由表

| 任务 | 加载 |
| --- | --- |
| 多步改造、调试、重构、验证策略、Git 提交、汇报 | `engineering-method` |
| 评审 diff、验收交付、给他人写任务书 | `code-review` |
| 查 OpenCode 提示词原文、命令模板、translator 术语表 | `opencode-prompts` |
| 设计或评审 agent 分工、权限矩阵、提示词分层装配 | `opencode-agent-design` |
| OpenCode 的用法、配置、迁移、插件、SDK、CLI/TUI | `opencode-guide` |
| 开发调试 OpenCode 自身 CLI/TUI/server、读日志、挂调试器 | `opencode-dev` |
| 写/改/修 bun 单元测试、Windows 专有失败、超时 | `unit-tests` |
| OpenTUI 渲染测试、帧等待、30s 预算 | `tui-tests` |
| 组件测试（挂载 stories 的 Playwright 用例） | `component-tests` |
| e2e 测试（packages/app/e2e 用户故事） | `app-e2e-tests` |
| RTL / LTR、双向文本、菜单与滚动方向 | `rtl-aware-development` |
| 提交 OpenCode issue、采集诊断信息 | `opencode-report-issue` |
| **慢命令、构建/安装/测试超时、需后台执行与轮询** | `shell-execution`（固定走 `pwsh-runner`） |

## 三、工具层

本地文件读写走 `opencode-tools` MCP（read / write / edit / glob / grep），参数名用 `path`（不是 `filePath`）；edit 需同时给 `oldString` 与 `newString`。该 MCP 与 OpenCode 源码同源的实现，行为一致。

这套 MCP 只挂在主 Agent 身上，子 Agent 看不到。实测证据：file-agent 调 `list_mcp_tools` 只返回 `image`；调 `invoke_mcp_tool(server="opencode-tools")` 直接报 “Server 'opencode-tools' 对当前 Agent 不可见”。因此在任务描述里写“必须走 MCP”无法约束子 Agent，只能靠不外派来保证。

历史上 B 路线（宿主 PowerShell 5.1）踩过两次坑：`&&` 会让整段命令不执行，`2>&1 | Out-String` 会把 stderr 变成 CLIXML 垃圾；再加上子 Agent 看不到 `opencode-tools`，就出现“MCP 不可见 + shell 输出不可读”的双通路失效。现在这两条都已从根上移除：文件操作固定走 `opencode-tools`，shell 固定走 `pwsh-runner`（PowerShell 7），不再有 B 路线，也不再需要靠 `Start-Process` 手搓退出码。

## 四、边界

- 本 skill 只管"怎么做"，具体领域规范以路由到的子 skill 为准；两者冲突时以子 skill 的领域约定优先。
- 不把子 skill 正文预加载进上下文，按需 use_skill 加载即可。
- `use_skill` 加载失败时停止并报告，不要静默退回 `read_text` / `write_file` / `shell_executor`；那会把唯一可靠的约束层绕掉。
- 编码任务里的进程、端口、构建、测试一律走 `pwsh-runner`（细则见 `shell-execution`）；`computer-agent` 只负责 GUI / 系统交互，不接管编码任务的 shell。
