---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: 4bd2e6f62040b49357c1193068d8e749_2303f98af09f11f1b78a525400de85a5
    ReservedCode1: zAx8FXYNg10VJd17NC+zM35JhApOScSq/10jv1q5EID1LTBtAAP11KID5sJmMONWcENvY3v060YNxSz/lLPhLZPMz9wRKbcZ6284TLiNSaT+R7DLTpGXgLGnCMcrDr5f7Z4FRP66X6jEE5NqfonRTydQCFJKc7NumWiHCikNCkMpX17M5o/LuAMDNTo=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: 4bd2e6f62040b49357c1193068d8e749_2303f98af09f11f1b78a525400de85a5
    ReservedCode2: zAx8FXYNg10VJd17NC+zM35JhApOScSq/10jv1q5EID1LTBtAAP11KID5sJmMONWcENvY3v060YNxSz/lLPhLZPMz9wRKbcZ6284TLiNSaT+R7DLTpGXgLGnCMcrDr5f7Z4FRP66X6jEE5NqfonRTydQCFJKc7NumWiHCikNCkMpX17M5o/LuAMDNTo=
---

# pwsh-runner

一条**永远走 PowerShell 7** 的 MCP 执行通道。stdio 传输，七个工具：`run_pwsh` / `run_pwsh_file` / `pwsh_info`，以及后台作业族 `job_status` / `job_log` / `job_wait` / `job_kill`。

## 它解决什么问题

Marvis 内置的 `shell_executor` 固定使用系统 PowerShell 5.1（`C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe`），无法切换。临时把用户级 PATH 置顶也没用——系统级 PATH 恒排在用户级之前。

本 server 绕开 PATH，直接调用 `C:\Program Files\PowerShell\7\pwsh.exe` 的绝对路径，于是：

- 三元运算、`??`、`ForEach-Object -Parallel`、`Test-Json` 等 PS7 语法可用
- 默认 UTF-8，中文不再乱码
- 能拿到外部程序的原生退出码（不是被归一化成 0/1）

## 工具

| 工具 | 入参 | 说明 |
| --- | --- | --- |
| `run_pwsh` | `command` / `timeout` / `workdir` / `background` / `max_runtime_sec` | 执行一段脚本正文，多行、无需转义引号 |
| `run_pwsh_file` | `path` / `args` / `timeout` / `workdir` / `background` / `max_runtime_sec` | 执行已有 `.ps1` 文件，参数逐个透传 |
| `pwsh_info` | 无 | 自检：pwsh 路径、版本、server 的 Python 环境 |
| `job_status` | `job_id`（留空列全部）/ `log_tail` | 查作业状态，running / exited / killed / timeout |
| `job_log` | `job_id` / `offset` / `max_bytes` | 增量读日志，用 `next_offset` 接下次，不重复输出 |
| `job_wait` | `job_id` / `timeout_sec` / `poll_interval` / `log_tail` | 等作业结束并带回退出码与日志尾，到期不杀作业 |
| `job_kill` | `job_id` / `force` / `log_tail` | 杀整棵进程树，`force=false` 走温和终止 |

返回统一是 JSON 字符串：

```json
{
  "ok": true,
  "exit_code": 0,
  "reason": "ok",
  "timed_out": false,
  "timeout_seconds": 120,
  "duration_ms": 1281,
  "cwd": "D:\\boraget\\marvis-persona-inject",
  "stdout": "7.6.6\n",
  "stderr": "",
  "ps_version": "7+",
  "pwsh_path": "C:\\Program Files\\PowerShell\\7\\pwsh.exe"
}
```

`reason` 取值：`ok` / `exit-code` / `timeout` / `no-exit-code`。
**非零退出不算异常**：`ok=false`，但 `stdout` / `stderr` 照常返回。

`stdout` / `stderr` 各自最多保留头部 64KB，并附带 `stdout_bytes` / `stderr_bytes` / `stdout_truncated` / `stderr_truncated`。需要完整输出时走后台 + `job_log`。

`run_pwsh_file` 同样会带回最后一条外部命令的退出码（包装脚本追加 EPILOGUE）；脚本内显式 `exit N` 优先。

## 后台作业（background）

默认同步阻塞：调用方拿到结果才能走下一步，中途拿不到 PID、看不到中途日志。长任务（构建、全量测试、下载、扫目录）会被 120s 超时一刀切。

传 `background=true` 就把命令交给一个**跨调用存活**的 pwsh 进程，工具立即（实测 172ms）返回监控句柄：

```json
{
  "ok": true,
  "background": true,
  "job_id": "job-20261205-194120-b77e",
  "pid": 131424,
  "state": "running",
  "started_at": "2026-12-05T19:41:21+08:00",
  "timeout_seconds": 0,
  "log_path": "C:\\Users\\<你>\\AppData\\Local\\pwsh-runner\\jobs\\job-...\\output.log",
  "script_path": "...\\script.ps1",
  "monitor": "job_status(job_id) / job_log(job_id, offset) / job_wait(job_id) / job_kill(job_id)"
}
```

典型用法：

```text
run_pwsh("bun test", background=true, max_runtime_sec=600)   -> job_id
job_status(job_id)                  -> state=running, log_tail
job_log(job_id, offset=0)           -> 拿 text + next_offset
job_log(job_id, offset=next_offset) -> 只拿新增部分
job_wait(job_id, timeout_sec=120)   -> finished / exit_code / log_tail
job_kill(job_id)                    -> taskkill /T /F，process_alive=false
```

设计约定：

- **落盘位置**：`%LOCALAPPDATA%\pwsh-runner\jobs\<job_id>\`，内含 `meta.json`（状态、PID、时间戳、超时）、`script.ps1`、`output.log`（stdout + stderr 合并）。server 重启不丢作业，`meta.json` 里的 PID 用 `tasklist` 的 CSV 行复核，并要求映像名是 `pwsh.exe`，降低 PID 复用误判。
- **`max_runtime_sec` 是软超时**：0 表示不限；非 0 时，在 `job_status` / `job_log` / `job_wait` 的检查点发现超时会杀掉进程树，置 `state=timeout`、`timed_out=true`。**不轮询就不会触发**，长任务必须安排轮询。
- **日志按字节偏移增量读**，默认单次 64 KB；`next_offset >= size` 时 `eof=true`。起点落在多字节字符中间会向前对齐到字符首字节，已对齐的偏移原样使用，不会重复上一字符。
- **`job_wait` 到期不杀作业**，只返回 `finished=false`，让调用方决定继续等还是 kill。
- **杀进程用 `taskkill /T`**，只 `Stop-Process` 会留下孙进程占端口和文件锁。
- 作业数上限 `MAX_BG_JOBS=32`（按当前 server 进程计数；重启后旧作业不计入），超出时启动会被拒。
- `workdir` 留空时依次取 `PWSH_RUNNER_WORKDIR`、server 进程 cwd；脚本类调用建议始终显式传绝对路径。

## 安装

要求：Windows 10/11、Python 3.10+、PowerShell 7。

```powershell
python -m pip install -r mcp/pwsh-runner/requirements.txt `
  -i https://pypi.tuna.tsinghua.edu.cn/simple
```

## 注册

用 Marvis 的 `mcp_install` 注册，`name` 固定 `pwsh-runner`，`config` 走显式私有 server：

```json
{
  "type": "stdio",
  "command": "C:\\Users\\<你>\\AppData\\Local\\Programs\\Python\\Python312\\python.exe",
  "args": ["D:\\boraget\\marvis-persona-inject\\mcp\\pwsh-runner\\server.py"],
  "env": {}
}
```

两点注意：

1. **`command` 必须是稳定路径的解释器**，不要用 Marvis 自带 runtime 的 python（`...\MarvisAgent\<版本号>\runtime\python311\python.exe`），版本号一变就断。
2. **不要在 `skills/` 目录里运行**。技能重装会删目录，上面已经从结构上分离到 `mcp/`。

注册后校验：`mcp_list_installed` 应看到 `status=authenticated`、`enabled=true`、`tool_count=7`；再 `invoke_mcp_tool(server="pwsh-runner", tool_name="pwsh_info")` 确认版本是 7.x。

**改了 `server.py` 必须重连才生效**：stdio server 进程在启动时已固定代码，`mcp_disable` → `mcp_enable` 重建进程后新工具才会出现在工具表里。

## 验证

```powershell
# 依赖与核心逻辑（12 项）
python -m unittest discover -s tests

# 或手工看版本
```

关键探针：

| 探针 | 预期 |
| --- | --- |
| `$PSVersionTable.PSEdition` | `Core`（5.1 会返回 `Desktop`） |
| `Write-Output '中文'` | 不乱码 |
| `cmd /c exit 5` | `exit_code=5`（不是 1） |
| `exit 42` | `exit_code=42` |
| `Start-Sleep 30` + `timeout=2` | `timed_out=true`，且不残留进程 |
| `run_pwsh("Start-Sleep 120", background=true)` | 瞬时返回 `job_id` / `pid`，`job_kill` 后 `process_alive=false` |
| `run_pwsh("'x'; exit 3", background=true)` + `job_wait` | `exit_code=3`，`log_tail` 含 `x` |
| `max_runtime_sec=2` 的 30 秒任务 | `job_status` 变 `state=timeout`，`timed_out=true` |

## 设计取舍

**为什么用临时 `.ps1` 文件 + `-File`，而不是 `-Command`？**

两条路都试过，都有坑：

- `-Command -`（脚本走 stdin）：pwsh 按**系统 ANSI 代码页**解码 stdin，UTF-8 脚本里的中文会被误读成 GBK，输出变成 `涓枃`。实测确认。
- `-Command <内联脚本>`：靠 `subprocess` 拼接命令行，脚本里的引号、`$`、换行会被 Windows 命令行规则吃掉，不可控。

所以写成 **UTF-8 BOM 的临时 `.ps1`** 再 `-File`：BOM 让 PowerShell 无论如何都能识别编码，`-File` 完全避开命令行拼接。副作用是每次调用多一次临时文件读写（实测开销可忽略）。

**为什么要补 `EPILOGUE`？**

`pwsh -File` 的退出码取自脚本最后一条语句是否成功（0/1），外部程序（如 `git`、`npm`、`cmd`）的返回码会被吞。所以脚本末尾追加：

```powershell
if ($null -ne $LASTEXITCODE -and $LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
exit 0
```

脚本内显式 `exit N` 会立即终止，追加段不执行，语义符合直觉。

**其他**

- `-NoProfile -NonInteractive -NoLogo`：不加载 profile、不因提示卡住、不输出 banner
- `$ProgressPreference = 'SilentlyContinue'`：不把进度条当输出返回
- `$PSStyle.OutputRendering = 'PlainText'`：去掉错误输出的 ANSI 颜色码，便于程序解析
- 超时后先 `taskkill /F /T /PID` 杀进程树——只 `proc.kill()` 会留下孙进程
- `stdout` / `stderr` 分别缓存后按 UTF-8 解码（`errors=replace`），不会因为一个坏字节抛异常；每个流最多保留头部 64KB。
- 超时或被观测到软超时后，先 `taskkill /F /T /PID` 杀进程树——只 `proc.kill()` 会留下孙进程。

## 已知限制

- 不发 stdin 给脚本（`-File` 模式下 stdin 是 `DEVNULL`）。需要交互输入的命令会直接失败，这是有意的（本通道定位就是非交互执行）。
- 单次脚本受 Windows 命令行长度限制的约束已不存在（走文件）；同步输出每个流只保留头部 64KB，长输出用后台 + `job_log`。
- `shell-execution` skill 已固定走本通道，不再使用宿主 `shell_executor`（5.1）。
*（内容由AI生成，仅供参考）*
