---
name: shell-execution
description: 所有 shell 命令的统一入口（Windows / PowerShell 7）。凡要跑构建、测试、装依赖、起进程、查端口、删文件或执行任意命令，必须先加载本技能。统一走 pwsh-runner MCP 的 run_pwsh / run_pwsh_file，用 background + job_status / job_wait / job_log / job_kill 管理长任务；不使用 Marvis 原生 shell_executor（固定 PowerShell 5.1）。覆盖通道选择、workdir/timeout 参数、后台轮询、日志增量读取、无 TTY 去交互化、退出码与归因。
---

# Shell Execution (pwsh-runner)

## 0. 门禁：先自检，再执行

调用任何 shell 前加载本技能。第一件事不是写命令，是自检：

```text
pwsh_info()
```

- `ok=true`、`ps_version` 为 7.x、`PSEdition` 为 Core → 正常，继续。
- `ok=false` 或 pwsh 不存在 → 停止并报告，给用户两条路（装 PowerShell 7 / 换方案），**不要自动装，也不要退回 `shell_executor`**。

**唯一执行通道是 `pwsh-runner` MCP。** 不用宿主 `shell_executor`：它固定 PowerShell 5.1，`&&`、UTF-8、退出码都不可靠，本 skill 的 A/B 路线与安装流程已随之删除。

## 1. 先问：这条命令必须走 shell 吗

| 目标 | 走哪条路 | 不许用 |
| --- | --- | --- |
| 读文件内容 | opencode-tools `read` | `Get-Content`、`type`、`cat` |
| 搜内容 / 找文件 | `grep` / `glob` | `Select-String`、`findstr`、`dir /s` |
| 改文件 | `edit` / `write` | `>`、`Set-Content`、`Tee-Object` |
| 构建、测试、装依赖、起进程、查端口、删文件 | pwsh-runner | — |
| GUI / 系统交互 | `computer-agent` | shell |

文本类工作没有一条需要 shell。跑到 shell 上读文件，已经错了。

## 2. 参数

- `workdir`：**一律传绝对路径**。不传会依次用 `PWSH_RUNNER_WORKDIR`、server 进程 cwd，通常不是你的仓库。
- `timeout`：仅同步模式生效，默认 120s，上限 3600s；超时杀进程树并返回 `timed_out=true`。
- `background=true`：立即返回 `job_id`；此时 `timeout` 完全忽略，运行上限只看 `max_runtime_sec`（0=不限）。
- `run_pwsh_file`：`path` 必须绝对；`args` 是字符串数组，逐个透传；同步/后台语义同上。
- 命令正文直接写多行 PowerShell，不需要转义引号：server 会落成 UTF-8 BOM 的 `.ps1`，再用 `-File` 执行。

## 3. 同步执行

判据：只读、轻量、确定秒级完成。

```text
run_pwsh("git status --short", workdir="D:\\repo")
```

返回 JSON。先看 `ok` / `exit_code` / `reason`，再看 `stdout` / `stderr`。

- `ok=true` 且 `exit_code=0` 才算过。
- 非零退出不算工具异常：`ok=false`，但 `stdout` / `stderr` 照常返回。
- `stdout_truncated=true` 表示输出超过 64KB、只保留了头部；要看全量改后台 + `job_log`。
- `run_pwsh_file` 会带回最后一条外部命令的退出码；脚本内显式 `exit N` 优先。

## 4. 后台执行

判据：构建、全量测试、装依赖、下载、扫描、任何**时长不可估**的命令。

```text
r = run_pwsh("bun test", workdir="D:\\repo", background=true, max_runtime_sec=600)
# 记下 r.job_id

job_status(job_id)                   # running / exited / killed / timeout
job_wait(job_id, timeout_sec=30)     # 最多等 30s，不杀作业
job_log(job_id, offset=next_offset)  # 增量日志
job_kill(job_id)                     # taskkill /T /F
```

规则：

- `max_runtime_sec` 是**软超时**：在 `job_status` / `job_log` / `job_wait` 的检查点发现超时会杀掉进程树并置 `state=timeout`。不轮询就不会触发，所以必须安排轮询。
- 轮询间隔约 5 秒；单次 `job_wait` 别超过 30–60 秒，避免撞 MCP 调用超时。
- 到上限仍未结束：`job_kill(force=true)`，汇报“超时后终止”。
- `job_kill` 默认 `/F /T` 杀整棵进程树；`force=false` 只发温和终止。
- 作业在 `%LOCALAPPDATA%\pwsh-runner\jobs\<job_id>\`，server 重启后仍可查；重启过的作业可能拿不到 `exit_code`，只能看日志。

## 5. 日志

- 后台日志用 `job_log` 的字节偏移增量读：把上次 `next_offset` 作为下次 `offset`；`eof=true` 表示读完。
- `job_log(offset=-2000)` 读末尾 2000 字节，适合只看最后报错。
- 同步输出每个流最多保留头部 64KB，`stdout_truncated` / `stderr_truncated` 标记截断。
- 结论里注明是 `full`、`head shown` 还是 `tail shown`。

## 6. 无 TTY、去交互化

`pwsh-runner` 固定 `-NoProfile -NonInteractive`，stdin 是 `DEVNULL`：任何读输入的命令都会立刻失败或挂到超时。

| 禁裸跑 | 改成 |
| --- | --- |
| `git commit` / `merge` / `tag -a` | `-m "..."` / `--no-edit` / `-m "..."` |
| `rebase -i` / `commit --amend` | 置 `GIT_SEQUENCE_EDITOR=true`、`GIT_EDITOR=true` |
| `add -p` / `checkout -p` / `stash -p` | 直接给路径，不用 `-p` |
| `ssh` / `git push` 认证 | `GIT_TERMINAL_PROMPT=0`、`BatchMode=yes` |
| `less` / `more` / `man` | 不需要，输出已被捕获 |
| `npm init` / 安装器 | `-y` / `--non-interactive` / `-Confirm:$false` |
| `python` / `node` 裸 REPL | `-c` / `-e`，或脚本落盘再执行 |
| `Read-Host` / `pause` / `set /p` | 删除；参数由调用方直接给 |

需要真交互（UAC、ssh 密码、二次验证）：不要向 stdin 喂输入，弹独立可见窗口交给用户，再用产物文件 / 退出码验证。

## 7. 归因与汇报

| 情形 | 信号 | 口径 |
| --- | --- | --- |
| 成功 | `ok=true`、`exit_code=0` | 已完成 |
| 非零退出 | `ok=false`、`reason=exit-code` | 退出码 N + 日志证据 |
| 超时 | `timed_out=true` / `state=timeout` | N 秒超时；后台需确认是否已 kill |
| 被杀 | `state=killed` / `ok=false` | 已终止 |
| 没执行 | 工具报错 / 作业不存在 | 命令未执行，不算失败也不算成功 |
| 退出码不可得 | `note` 提到 server 重启 | 只能看日志，不能断言成功 |

底线：没看到 `exit_code` 或 `state` 不许说“完成”。失败就是失败，不合并成“好像没成功”。

## 8. 已知坑

- `workdir` 不传 = server 进程 cwd，可能不是你的仓库。
- 同步输出只保留头部 64KB；大输出用后台。
- 后台不轮询就不会触发软超时。
- `taskkill` 的本地化提示可能乱码；判据是 `kill_tree` / `process_alive`，不是提示文本。
- 需要 PowerShell 7；`pwsh_info` 失败时先报告，不要自动安装。
