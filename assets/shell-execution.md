---
name: shell-execution
description: shell_executor 的前置硬约束与慢命令执行规范（Windows PowerShell 5.1）。凡要通过 shell_executor 跑任何命令，必须先加载本技能。覆盖：语法坑（if/foreach 塞参数位整段不执行、禁 && || 与 2>&1 管道、Get-Content 必带 -Encoding UTF8 否则中文吞行且行数变少）、文本优先走 opencode-tools MCP、后台启动+轮询+两级终止、日志截断、归因三分离。
always_on: true
---

# Shell Execution (Windows / PowerShell 5.1)

## 0. 门禁：先加载，再动 shell

调用 `shell_executor` 之前加载本技能。`always_on: true` 是无效字段（Marvis 只读 name / description），不加载等于不存在。

**第一问永远是：这条命令必须走 shell 吗？**

| 目标 | 走哪条路 | 不许用 |
| --- | --- | --- |
| 读文件内容 | MCP `read` | `Get-Content`、`type`、`cat` |
| 搜内容 / 找文件 | MCP `grep` / `glob` | `Select-String`、`findstr`、`dir /s` |
| 改文件 | MCP `edit` / `write` | `>`、`Set-Content`、`Tee-Object`、`-replace` 回写 |
| 跑构建测试、装依赖、起进程、删文件、查进程端口 | shell | — |

文本类工作没有一条需要 shell。跑到 shell 上读文件，已经错了。

## 1. 语法硬坑（实测，违反即整段作废）

| 坑 | 后果 | 正确写法 |
| --- | --- | --- |
| `if` / `foreach` / `while` / `try` 塞进参数位 | 报 `无法将 if 项识别为 cmdlet`，**整段命令一句都不执行**，前面看似已跑通的部分同样白费 | 控制流必须是独立语句块，用 `;` 或换行与其它命令隔开，绝不写成某个参数的值 |
| `&&` `||` | PS 5.1 解析期语法错误，整段不执行 | 用 `;`、`if ($LASTEXITCODE -eq 0) { }`，或整体交给 `cmd /c` |
| `Get-Content` 不带 `-Encoding UTF8` | 按系统 ANSI（GBK）解码，UTF-8 中文乱码且**行数变少**（实测 5 行文件读成 3 行） | `Get-Content <绝对路径> -Encoding UTF8`；更该直接用 MCP `read` |
| `2>&1 \| Out-String`、`2>&1 \| Select-Object` | stderr 进 PS 管道输出 CLIXML 垃圾，淹没真实结果 | 重定向进日志文件，再用 MCP `read` 读日志 |
| 路径含空格或中文不加引号 | 参数被截断，命令指向错误对象 | 一律用双引号包裹的绝对路径 |
| PS 内直调 `bun` / `node` | 先经 `bun.ps1` / `npm.ps1` 包装层转发，连后续 echo 都被吞 | 走 `cmd /c bun ...` |
| 写临时文件到 `$env:TEMP` | 各次 shell 调用之间不保证同一目录，写完再读报路径不存在 | 写会话 temp 目录的绝对路径，用 MCP `write` |

**退出码是唯一成功证据**：不看 `$LASTEXITCODE` 不算跑过。退码非 0 而日志里找不到失败信息，说明命令根本没真正执行，不许报成功。

## 2. 快命令就同步跑

只读、轻量、确定毫秒级完成的命令直接同步执行，别上后台框架。

统一动作：

```powershell
cmd /c "cd /d <工作目录> & <命令> > <temp绝对路径>\x.log 2>&1"
"EXIT=$LASTEXITCODE"
```

然后用 MCP `read` 读 `x.log`。一次调用同时拿到输出与退出码。

**日志名只许有一个**。脚本内部的 `Out-File` 目标与 shell 的 `>` 重定向目标必须指向同一个文件。实测踩过：脚本里写 `txtcount.log`、重定向却写 `txtcount_run.log`，两处各生一个，结果多读一次空文件——动作全对，纯属白跑一步。

## 3. 慢命令必须后台化

触发条件：构建、全量测试（`bun test` / `npm run lint`）、装依赖（`bun install` / `pip install`）、网络请求、扫描规模不可估的目录。判据是**时长不可估**，不是命令长什么样。

### S1 后台启动 + 跨调用存活

```powershell
$tag = "<unique-tag>"
$log = Join-Path $temp "$tag.log"
$st  = Join-Path $temp "$tag.code"
$p   = Start-Process -FilePath "cmd.exe" -WindowStyle Hidden -PassThru `
     -ArgumentList "/v:on","/c","cd /d <working-directory> & <command> > `"$log`" 2>&1 & echo !ERRORLEVEL! > `"$st`""
"PID=$($p.Id)"
```

- 必须带 `/v:on`。缺了它 `%ERRORLEVEL%` 在解析期就展开，恒为 0——这是最隐蔽的静默错误。
- stdout + stderr 合并进同一个 log，退出码写独立 code 文件。
- 子进程跨 `shell_executor` 调用存活，所以下一轮还能查它。

### S2 轮询不阻塞

```powershell
if (Get-Process -Id <PID> -ErrorAction SilentlyContinue) { "RUNNING" }
else { "DONE EXIT=" + (Get-Content <st> -Encoding UTF8) }
```

- 间隔约 5 秒，默认超时 120 秒即最多 24 次。到上限立刻转 S3，禁止无限轮询。

### S3 两级终止

1. `Stop-Process -Id <PID>`（不带 `-Force`）
2. 等约 3 秒
3. 仍存活再 `Stop-Process -Id <PID> -Force`

杀整棵进程树用 `taskkill /PID <PID> /T /F`。裸 `Stop-Process` 只杀顶层，子进程变孤儿，继续占着文件锁和端口。

### S4 日志不许整读

超过约 1MB 或 20000 行，只读头 300 行加尾 300 行：

```powershell
$total = (Get-Content $log -Encoding UTF8 | Measure-Object).Count
if ($total -gt 20000) { Get-Content $log -Encoding UTF8 -TotalCount 300 }
Get-Content $log -Encoding UTF8 -Tail 300
```

结论里注明是 `full` 还是 `head/tail shown`。

### S5 归因三分离

| 情形 | 信号 | 结论口径 |
| --- | --- | --- |
| 超时 | 到达轮询上限时仍存活 | 命令在 N 秒后超时 |
| 非零退出 | DONE 但 EXIT ≠ 0 | 退出码 N + 日志里的失败证据 |
| 已取消 | 我们自己按 S3 停的 | 命令已取消 / 已终止 |

状态文件整个不存在，判为**命令没有真正执行**，绝不当成功。

## 4. 汇报口径

- 失败就是失败。超时、非零退出、被杀、命令没执行，四种状态分开说，不含糊成"好像没成功"。
- 引用输出给关键行，不整段粘贴日志。
- 没看退出码不许说"已完成"。
