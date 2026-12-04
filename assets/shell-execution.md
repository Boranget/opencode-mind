---
name: shell-execution
description: shell_executor 的前置硬约束与慢命令执行规范（Windows PowerShell 5.1 / PowerShell 7+）。凡要通过 shell_executor 跑任何命令，必须先加载本技能。覆盖：环境检测与 A/B 路线选择、语法坑（if/foreach 塞参数位整段不执行、禁 && || 与 2>&1 管道、Get-Content 必带 -Encoding UTF8 否则中文吞行且行数变少）、**交互式命令去交互化（本宿主无 TTY、stdin 是空管道会阻塞）**、文本优先走 opencode-tools MCP、后台启动+轮询+两级终止、日志截断、归因三分离。
---

# Shell Execution (Windows / PowerShell)

## 0. 门禁：先加载，再动 shell

调用 `shell_executor` 之前加载本技能。`always_on: true` 是无效字段（Marvis 只读 name / description），不加载等于不存在。**加载失败即停止并报告，禁止静默退回原生文本工具或 shell 文本操作。**

**第一问永远是：这条命令必须走 shell 吗？**

| 目标 | 走哪条路 | 不许用 |
| --- | --- | --- |
| 读文件内容 | MCP `read` | `Get-Content`、`type`、`cat` |
| 搜内容 / 找文件 | MCP `grep` / `glob` | `Select-String`、`findstr`、`dir /s` |
| 改文件 | MCP `edit` / `write` | `>`、`Set-Content`、`Tee-Object`、`-replace` 回写 |
| 跑构建测试、装依赖、起进程、删文件、查进程端口 | shell | — |

文本类工作没有一条需要 shell。跑到 shell 上读文件，已经错了。

### 0.5 宿主能力边界与环境检测

本机可能同时存在 PowerShell 5.1（宿主）与 PowerShell 7+（pwsh），**不要假设 pwsh 可用**。每次会话开始时按以下流程判断路线：

```powershell
$hasPwsh = Get-Command pwsh -ErrorAction SilentlyContinue
if ($hasPwsh) { 'A路线可用' } else { 'B路线' }
```

- **A 路线（pwsh 可用）**：编写 `.ps1` 脚本 → 以 `pwsh -NoProfile -NonInteractive -File <绝对路径>` 运行。此路线下规则放宽：`&&` `/||` `/? :` 均为合法语法糖，可直接使用；输出编码默认 utf-8，不再需要手动指定编码参数。
- **B 路线（pwsh 不可用）**：沿用 cmd /c 包装层，遵守下方全部禁令条款。

#### 为什么不能直接写 `cmd /c "cd ... & pwsh.exe -File ..." `
外层仍由 PS 5.1 解析，引号嵌套反复出错；唯一可用姿势是把脚本落盘到会话 temp 目录的绝对路径后由 pwsh 直接读取。

### 0.6 pwsh 缺失：先确认，再安装

检测到 `$hasPwsh` 为空且任务强依赖 pwsh（需要 `&&`、utf-8 默认编码、`$LASTEXITCODE` 精确回传）时，**默认不自动安装**。先报告缺失并给出两条路：① 用户明确同意安装，或任务书给了 `--allow-install`，才进入下面的安装流程；② 否则直接走 B 路线，不擅自改机器配置。

安装只允许从**官方 GitHub Releases** 下载 MSI；直连超时可用镜像，但下载后必须同时通过哈希与 Authenticode 签名两道校验。任一失败立即回退 B 路线，不重试。

**硬约束（实测总结，踩过即错）：**

| 事项 | 结论 |
| --- | --- |
| 安装包类型 | **必须 MSI**。`winget install --id Microsoft.PowerShell` 走 MSIX，实测卡在「正在启动程序包安装」不动，CPU 1.3% 空转，无 UAC、无 alias、无落地文件 |
| 版本选择 | `releases/latest` 取到 v7.7.0 **已不含 .msi**（全 MSIX/zip），必须回退到 **v7.6.6** |
| 下载通道 | 官方 GitHub Releases 直连优先；直连失败才用镜像，镜像只负责传输，哈希与签名仍按官方值校验 |
| 提权方式 | `Start-Process msiexec -Verb RunAs`，UAC 只能由用户点确认，无法绕过 |
| 下载时长 | 约 112 MB，属慢命令，按 §3 后台化 + 轮询 |

**标准流程（五步，逐关校验，任一步失败即回退 B 路线）：**

```powershell
$t    = '<会话 temp 绝对路径>'
$msi  = Join-Path $t 'ps7.msi'
$base = 'https://github.com/PowerShell/PowerShell/releases/download/v7.6.6'
$url  = "$base/PowerShell-7.6.6-win-x64.msi"

# 1. 后台下载（慢命令，见 §3 S1）。/v:on 让 !ERRORLEVEL! 在命令后展开
cmd /v:on /c "curl.exe -L -s -S --retry 3 --connect-timeout 20 -o ""$msi"" ""$url"" > ""$t\ps7msi.log"" 2>&1 & echo !ERRORLEVEL! > ""$t\ps7msi.code"""

# 2. 哈希校验：取官方 hashes.sha256，比对 win-x64.msi 那一行
cmd /c "curl.exe -L -s -S --max-time 30 -o ""$t\hashes.sha256"" ""$base/hashes.sha256"" 2>&1"
$line = Select-String -Path "$t\hashes.sha256" -Pattern 'PowerShell-7\.6\.6-win-x64\.msi'
$want = if ($line) { $line.Line.Split()[0] } else { $null }
$got  = (Get-FileHash -Algorithm SHA256 -Path $msi).Hash
if (-not $want -or $got -ne $want) { throw '哈希校验失败，回退 B 路线' }

# 3. 签名校验：必须是 Microsoft 签发的有效签名
$sig = Get-AuthenticodeSignature -FilePath $msi
if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Microsoft Corporation') {
  throw 'Authenticode 签名校验失败，回退 B 路线'
}

# 4. 静默安装：单个参数字符串避免嵌套引号，-Wait 等安装结束再验证
$arg = '/i "{0}" /qn /norestart ADD_PATH=1' -f $msi
Start-Process -FilePath 'msiexec.exe' -ArgumentList $arg -Verb RunAs -Wait

# 5. 验证
& 'C:\Program Files\PowerShell\7\pwsh.exe' -NoProfile -NonInteractive -Command '$PSVersionTable.PSVersion.ToString()'
```

**校验通过的判据（四项全中才算装好，缺一项不许报成功）：**

1. `C:\Program Files\PowerShell\7\pwsh.exe` 存在
2. 该 exe 自报版本等于目标版本，`PSEdition` 为 `Core`
3. 卸载注册项出现 `PowerShell 7-x64`
4. `[Environment]::GetEnvironmentVariable('PATH','Machine')` 含 `C:\Program Files\PowerShell\7\`

**已知残留问题（装完必须交代）：**

- 机器级 PATH 已更新，但**当前进程看不到**（环境块是启动快照），`where pwsh` 在本会话仍可能失败；新开终端才生效。判断可用性一律直调绝对路径，别信 `where`。
- `shell_executor` 宿主**不会自动切换**到 pwsh，仍是 powershell.exe 5.1。装 pwsh 的意义只是「可以 `pwsh -File` 跑脚本」，不是「宿主变强了」。
- 安装失败（下载 404、哈希不符、签名不符、UAC 被拒、用户拒绝）一律**回退 B 路线**继续原任务，不许反复重试安装。

### 0.7 交互式命令：没有 TTY，只有阻塞

**实测结论（先看这条，决定一切）：**

| 项 | 实测结果 | 含义 |
| --- | --- | --- |
| stdin 状态 | `cmd /c "set /p x="` 阻塞 5 秒不返回，只能强杀 | stdin 是**打开的空管道**，Agent **无法注入任何输入** |
| 唯一结局 | 要么立刻出结果，要么挂到宿主超时（约 20 秒）后失败 | 本环境不存在「交互」，只有「去交互化」或「白等 20 秒」 |
| pager 风险 | `git log` 不加 `--no-pager` 重定向到文件，退出码 0、输出完整 | stdout 非 TTY 时 git 自动禁用 pager，**主风险不在 pager** |
| 真实风险 | 读 stdin 的命令、拉起编辑器的命令 | 这两类才必挂 |

**本机危险默认值（实测，未改过）：** `git var GIT_EDITOR` = `vim`，`git var GIT_PAGER` = `less`，`git config --global` 的 `core.pager` / `core.editor` 均为空。裸跑 `git commit` 会直接拉 vim 等输入。

**命令族对照表（左边一律禁裸跑）：**

| 命令族 | 挂起原因 | 去交互写法 |
| --- | --- | --- |
| git 阅读类 `log` / `diff` / `show` | pager 等翻页（强制分页时） | `git --no-pager diff`，或 `-c core.pager=cat` |
| git 提交类 `commit` / `merge` / `tag -a` | 拉 vim 要 message | `git commit -m "..."` 或 `-F <文件>`；`git merge --no-edit`；`git tag -a v1 -m "..."` |
| `rebase -i` / `commit --amend` | 拉编辑器 | 先置 `GIT_SEQUENCE_EDITOR=true`、`GIT_EDITOR=true` |
| `add -p` / `checkout -p` / `stash -p` | 逐块问 y/n | 改 `git add <路径>`、`git checkout -- <路径>`，不用 `-p` |
| `ssh` / `git push` 认证 | 等密码 / 首次指纹 | `$env:GIT_TERMINAL_PROMPT='0'`；`ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new` |
| `less` / `more` / `man` | 自带分页 | `$env:PAGER='cat'`、`$env:LESS='-FRX'` |
| `npm init` / `apt` / 各类安装器 | 等 y/N | `-y` / `--yes` / `--non-interactive`；PS cmdlet 加 `-Confirm:$false` |
| `python` / `node` 裸进 REPL | 等输入 | `python -c "..."`、`node -e "..."`，或脚本落盘再执行 |
| `Read-Host` / `set /p` / `pause` | 读 stdin | 删掉。需要参数就由调用方直接给 |

**兜底三板斧（拿不准就先上，成本极低）：**

1. **stdin 显式接 NUL**：`cmd /c "... < NUL"`。读不到立刻得 EOF 快速失败，好过挂满宿主超时。
2. **一次性环境变量预置**（写在同一次调用的最前面）：

```powershell
$env:PAGER='cat'; $env:GIT_PAGER='cat'; $env:LESS='-FRX'; $env:GIT_TERMINAL_PROMPT='0'
$env:GIT_EDITOR='true'; $env:GIT_SEQUENCE_EDITOR='true'; $env:EDITOR='true'
```

   环境变量**只在本次 shell 调用内有效**（每次调用都是新进程），跨调用必须重设，或写进 `.ps1` 脚本头部。
3. **外层超时守护**：可能交互的命令一律按 §3 S1 后台启动 + S2 轮询 + 到点 S3 强杀，禁止同步裸跑吃满 20 秒宿主超时。

**必须真交互时（UAC、ssh 密码、二次验证）：** 不要在 shell 里「喂」输入。改为弹独立可见窗口交给用户：`Start-Process powershell -ArgumentList '-NoExit','-Command','<命令>'`，Agent 侧立即返回，用户在该窗口操作完毕后，用产物文件 / 退出码验证结果。

**判据一句话**：命令里出现 `-p`、`Read-Host`、`set /p`、`pause`、`vim`、`less`、`more`、不带 `-m` 的 `commit`、`rebase -i`、无 `BatchMode` 的 `ssh` → **先改造，再执行**。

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
