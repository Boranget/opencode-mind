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
5. **探索与写入分离**。只做调研时保持只读，不生成临时文件、报告、备份；确需落盘时写入会话的 temp 目录，不污染仓库与用户目录。落盘路径一律给**绝对路径**：需要自己组织内容的临时文件用 MCP `write`，不要用 shell 重定向（`>` / `Set-Content` / `Tee-Object`）；更不要写 `$env:TEMP`——它在 shell_executor 各次调用间不保证同一个目录，实测出现过写完再读报“路径不存在”，一次成功的写入换来一次必然失败的读取。
6. **输出卫生与命令执行**（宿主可能是 PowerShell 5.1 或 7+；先按 `shell-execution` 的宿主检测确定 A/B 路线，以下各条是 B 路线实测踩过的坑）：
   - 不要用 `echo "===="`、`printf '---'` 之类分隔符拼接命令输出，噪声会污染对话。
   - **B 路线禁用 `&&` / `||`**：PS 5.1 不支持，且是**解析期语法错误**——整段脚本一句都不执行，不是只跳过那一行。串联用 `;`，条件分支用 `if`，或整条交给 `cmd /c`；A 路线（pwsh）可直接使用。
   - **禁用 `2>&1 | Out-String`、`2>&1 | Select-Object`**：把原生程序 stderr 接进 PowerShell 管道，会把进度记录序列化成 `#< CLIXML <Objs Version="1.1.0.1" ...>` 大段垃圾，真实输出被淹没。
   - **不要在 PowerShell 里直调原生程序**（`bun`、`node` 这类）。本机 `bun` 装了 `bun.ps1` 包装脚本，而 PS 的解析优先级是 ExternalScript 高于 Application，直调会先经一层子 pwsh 转发：实测 `bun test` 直调后**连紧随其后的 `echo` 标记都被吞掉**，失败场景还会叠 CLIXML。走 `cmd /c` 才落到 `bun.cmd`，不经过包装层。
   - **跑命令的标准动作**：`cmd /c "cd /d <工作目录> & prog args > <temp 绝对路径>\x.log 2>&1"` → 紧接着记 `$LASTEXITCODE` → 用 MCP `read` 读该日志。重定向目标用会话 temp 的绝对路径，不用 `$env:TEMP`。
   - **该模式实测有效**：故意失败的 `bun test` 得 `EXIT=1` 且日志里有完整失败堆栈；改通过后得 `EXIT=0` 与 `1 pass 0 fail`。两次日志都没有一行 CLIXML。
   - **不看退出码不算跑过**。`bun test` 必须先断言 `$LASTEXITCODE` 为 0 再读日志下“全绿”结论；退出码非 0 而日志里没有失败用例，说明命令根本没真正执行（路径错、程序缺失、解析失败），此时不许报成功。
   - **慢命令不许同步阻塞**。预期超过约 30 秒或规模不可估的命令（安装依赖、跑全量测试、构建、网络请求、大目录扫描）改为后台启动 + 轮询 + 超时强杀，规范见 `shell-execution`。同步调用在宿主没有 timeout 参数，一旦卡住无法自愈。
   - **`if` / `foreach` / `try` 是语句、不是表达式**，不能塞进参数位。`-f ($_.Name, (if($l){$l.Count}else{0}))` 这种写法在 PS 5.1 报“无法将 if 项识别为 cmdlet”，而且整段不执行，前面已经跑通的部分也一起白费。条件先算进变量（`$n = 0; if($null -ne $l){$n = $l.Count}`），再拿去做格式化。
   - **shell 读文本必带 `-Encoding UTF8`**。`Get-Content` 不给编码会按系统 ANSI（GBK）解码，UTF-8 中文 txt 当场乱码且**行数变少**——实测一份 5 行的 UTF-8 文件读出来只剩 3 行乱码，据此报出的统计全错。文本优先用 MCP `read`；确实要走 shell 就写 `Get-Content <绝对路径> -Encoding UTF8`。
7. **改完即止**。不追加"再确认一遍"的重复读取；不为展示过程而跑无意义的验证。
8. **如实汇报**。工具报错、空结果、路径不存在，直接说，不推测、不补全不存在的文件名或接口。
9. **编码任务不派发子 Agent**。仓库读改、代码搜索、调试、跑测试，一律由本会话自己用 MCP 完成，绝不 `dispatch_task` 给 file-agent 等子 Agent。原因：子 Agent 的 MCP 名册里没有 `opencode-tools`（实测只有 `image`），派过去必然退回 `read_text` / `write_file` / `shell_executor`，上面第 1–8 条当场失效。与编码无关的通用文件整理、格式转换、浏览器与系统操作，仍按正常路由外派。

## 二、能力路由表

| 任务 | 加载 |
| --- | --- |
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
| **慢命令、构建/安装/测试超时、需后台执行与轮询** | `shell-execution` |

## 三、工具层

本地文件读写走 `opencode-tools` MCP（read / write / edit / glob / grep），参数名用 `path`（不是 `filePath`）；edit 需同时给 `oldString` 与 `newString`。该 MCP 与 OpenCode 源码同源的实现，行为一致。

这套 MCP 只挂在主 Agent 身上，子 Agent 看不到。实测证据：file-agent 调 `list_mcp_tools` 只返回 `image`；调 `invoke_mcp_tool(server="opencode-tools")` 直接报 “Server 'opencode-tools' 对当前 Agent 不可见”。因此在任务描述里写“必须走 MCP”无法约束子 Agent，只能靠不外派来保证。

Windows 上还有第二条失效通路，与上面那条**互相独立**：宿主 shell 是 PowerShell 5.1，`&&` 与 `2>&1 | Out-String` 会让命令执行本身垮掉（详见准则 6）。复盘一次性记录：某次外派的会话里 file-agent 一共 6 次 shell 调用，第 1 次因 `&&` 整段不执行，第 2、4 次输出被 CLIXML 淹没，第 5 次去读一个因第 4 次失败而从未生成的日志——4 次空转。值得注意的是，它第一次写文件（`write_file`）发生在任何 shell 调用之前，所以“退回原生工具”是 MCP 不可见造成的，与 CLIXML 无关；CLIXML 只负责毁掉兜底路径。**MCP 不可见 + shell 输出不可读 = 两条通路同时失效**，这才是这类任务崩塌的完整链条。

同一批探针还暴露一个问题：让 file-agent「一次拿到退出码与 stderr 原文」时，它没有采用准则 6 的动作，而是自行发明了 `Start-Process -RedirectStandardError` 加 `bun.exe` 绝对路径，并把根因判成“bun 是 ps1 包装脚本”。方案能用，但归因是错的——实测表明 CLIXML 的触发条件是命令向 stderr 写内容（`bun --version` 这类成功命令即使在 PS 里直调也无一行 CLIXML），与包装脚本无必然关系。不写死唯一既定动作，执行者就会现场发明并误判根因，这正是准则 6 必须具体到命令原文的原因。

## 四、边界

- 本 skill 只管"怎么做"，具体领域规范以路由到的子 skill 为准；两者冲突时以子 skill 的领域约定优先。
- 不把子 skill 正文预加载进上下文，按需 use_skill 加载即可。
