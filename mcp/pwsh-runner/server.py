#!/usr/bin/env python3
r"""pwsh-runner: 一条永远走 PowerShell 7 的 MCP 执行通道。

Marvis 的 shell_executor 固定使用系统 PowerShell 5.1，无法切换。本 server 直接
调用 pwsh.exe 的绝对路径，保证每条命令都在 PowerShell 7 (Core) 下执行。

传输：stdio。工具：run_pwsh / run_pwsh_file / pwsh_info，
以及后台作业族：run_pwsh(background=true) 派生，job_status / job_log / job_wait / job_kill 监控。

后台作业（background）：run_pwsh / run_pwsh_file 传 background=true 即转为后台执行，立刻
返回 job_id / pid / 日志路径，不阻塞调用方；日志与元数据落盘到 %LOCALAPPDATA%\pwsh-runner\jobs\<job_id>\，
即使 MCP server 重启，job_status / job_log 仍可查（重启后无法取 exit_code，pid 存活靠 tasklist 判定）。

设计约束：
  - 直调绝对路径，不依赖 PATH（系统级 PATH 恒排在用户级之前，pwsh 会命中 5.1）
  - 固定 -NoProfile -NonInteractive -NoLogo，避免 profile 污染与交互挂起
  - 脚本写成 UTF-8 BOM 的临时 .ps1 再 -File 执行。不走 -Command -
    （stdin 模式按系统 ANSI 代码页解码，中文脚本会乱码），也不走内联 -Command
    （引号转义不可控）
  - stdout / stderr 分别捕获，按 UTF-8 解码（errors=replace，不因编码崩溃）
  - 超时后杀进程树，不留残留子进程
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any

PWSH = Path(r"C:\Program Files\PowerShell\7\pwsh.exe")
DEFAULT_TIMEOUT = 120
MAX_TIMEOUT = 3600
BASE_ARGS = ["-NoProfile", "-NonInteractive", "-NoLogo"]

# 后台作业落盘根目录。不用 %TEMP%：各次调用不保证同一临时目录，且作业需跨 server
# 重启存活。元数据 meta.json、脚本 script.ps1、合并日志 output.log 同放一级。
JOBS_ROOT = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "pwsh-runner" / "jobs"
MAX_BG_JOBS = 32
DEFAULT_LOG_CHUNK = 64 * 1024
MAX_OUTPUT_BYTES = 64 * 1024

# 每个脚本前置：静默进度流、统一 UTF-8 输出、去掉 ANSI 颜色码（便于程序解析）。
PROLOGUE = (
    "$ProgressPreference = 'SilentlyContinue'\n"
    "try { [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false) } catch { }\n"
    "try { $PSStyle.OutputRendering = 'PlainText' } catch { }\n"
)

# 每个脚本后置：把外部程序的退出码回传，否则 pwsh 只返回 0/1。
# 脚本内显式 exit N 时会立即终止，本段不会执行，语义符合直觉。
EPILOGUE = (
    "\nif ($null -ne $LASTEXITCODE -and $LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
    "exit 0\n"
)


def _fail_reason(code: int | None, timed_out: bool) -> str:
    if timed_out:
        return "timeout"
    if code is None:
        return "no-exit-code"
    return "exit-code" if code != 0 else "ok"


def _kill_tree(proc: subprocess.Popen[bytes]) -> None:
    """杀进程树：Windows 上 proc.kill() 只结束父进程，外部命令会残留。"""
    if proc.poll() is not None:
        return
    try:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _decode_capped(data: bytes, limit: int) -> tuple[str, bool]:
    """按 UTF-8 解码并限制字节数；截断时尽量不切断多字节字符。"""
    if len(data) <= limit:
        return data.decode("utf-8", errors="replace"), False
    chunk = data[:limit]
    for back in range(4):
        try:
            return chunk[: len(chunk) - back].decode("utf-8"), True
        except UnicodeDecodeError:
            continue
    return chunk.decode("utf-8", errors="replace"), True


def _resolve_workdir(workdir: str | None) -> str:
    """workdir 优先；其次 PWSH_RUNNER_WORKDIR；最后才是 server 进程 cwd。"""
    return workdir or os.environ.get("PWSH_RUNNER_WORKDIR") or os.getcwd()


def _execute(argv: list[str], timeout: int, workdir: str | None) -> dict[str, Any]:
    """跑一次 pwsh，返回结构化结果。"""
    if not PWSH.exists():
        return {
            "ok": False,
            "error": f"pwsh.exe 不存在: {PWSH}",
            "hint": "安装 PowerShell 7 后重试：winget install --id Microsoft.PowerShell",
        }

    cwd = _resolve_workdir(workdir)
    if not Path(cwd).is_dir():
        return {"ok": False, "error": f"工作目录不存在: {cwd}"}

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    started = time.monotonic()
    timed_out = False
    out_b = b""
    err_b = b""

    proc = subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=cwd,
        env=os.environ.copy(),
        creationflags=creationflags,
    )

    try:
        out_b, err_b = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_tree(proc)
        try:
            out_b, err_b = proc.communicate(timeout=15)
        except Exception:
            pass

    duration_ms = round((time.monotonic() - started) * 1000)
    code = proc.returncode
    out_text, out_truncated = _decode_capped(out_b, MAX_OUTPUT_BYTES)
    err_text, err_truncated = _decode_capped(err_b, MAX_OUTPUT_BYTES)

    return {
        "ok": (code == 0) and not timed_out,
        "exit_code": code,
        "reason": _fail_reason(code, timed_out),
        "timed_out": timed_out,
        "timeout_seconds": timeout,
        "duration_ms": duration_ms,
        "cwd": cwd,
        "stdout": out_text + ("\n...[truncated]" if out_truncated else ""),
        "stderr": err_text + ("\n...[truncated]" if err_truncated else ""),
        "stdout_bytes": len(out_b),
        "stderr_bytes": len(err_b),
        "stdout_truncated": out_truncated,
        "stderr_truncated": err_truncated,
        "ps_version": "7+",
        "pwsh_path": str(PWSH),
    }


def _run_script(script: str, timeout: int, workdir: str | None) -> dict[str, Any]:
    """把脚本写成 UTF-8 BOM 临时 .ps1，再用 -File 执行。"""
    if not PWSH.exists():
        return _execute([], timeout, workdir)  # 复用守卫，直接返回 pwsh 缺失错误

    fd, tmp_path = tempfile.mkstemp(prefix="pwsh-runner-", suffix=".ps1")
    try:
        # utf-8-sig 写入 BOM：PowerShell 才不管代码页都能正确识别中文
        with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as f:
            f.write(script)
        return _execute([str(PWSH), *BASE_ARGS, "-File", tmp_path], timeout, workdir)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def _dump(result: dict[str, Any]) -> str:
    return json.dumps(result, ensure_ascii=False, indent=2)


def _ps_quote(value: str) -> str:
    """PowerShell 单引号字符串，内部单引号翻倍。"""
    return "'" + value.replace("'", "''") + "'"


def _clamp_timeout(timeout: int) -> int:
    if timeout is None:
        return DEFAULT_TIMEOUT
    try:
        value = int(timeout)
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT
    if value <= 0:
        return DEFAULT_TIMEOUT
    return min(value, MAX_TIMEOUT)


# ---------------------------------------------------------------------------
# 后台作业层
#
# 设计要点：
#   - 用 Python 的 Popen 直接拉起 pwsh（不用 Start-Process）：父进程持有句柄，
#     poll() 能拿到真实退出码，PID 就是 pwsh 自己的 PID，不存在中间进程
#   - stdout 与 stderr 合并重定向到同一个 output.log（共用一个句柄），保留两者
#     的写入顺序；父进程在 Popen 返回后立即关闭自己的副本，子进程继续写
#   - 元数据、脚本、日志全部落盘到 JOBS_ROOT/<job_id>/，server 重启后仍可读
#   - timeout_seconds > 0 时按“软超时”处理：在 job_status/job_log/job_wait 的
#     检查点上发现超时则杀进程树并置 state=timeout
# ---------------------------------------------------------------------------

_JOBS: dict[str, dict[str, Any]] = {}


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _new_job_id() -> str:
    return "job-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + os.urandom(2).hex()


def _preview(text: str, limit: int = 200) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[:limit] + "..."


def _job_dir(job_id: str) -> Path:
    return JOBS_ROOT / job_id


def _meta_path(job_id: str) -> Path:
    return _job_dir(job_id) / "meta.json"


def _load_meta(job_id: str) -> dict[str, Any] | None:
    path = _meta_path(job_id)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_meta(meta: dict[str, Any]) -> None:
    path = _meta_path(meta["job_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    # 同目录唯一临时名：job_status / job_log / job_wait 可能并发刷新同一作业
    tmp = path.with_name(f"meta.{os.getpid()}.{os.urandom(3).hex()}.tmp")
    try:
        tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def _pid_alive(pid: int) -> bool:
    """server 重启后没有 Popen 句柄，用 tasklist 的 CSV 行确认 PID 仍属于 pwsh.exe。

    只比 PID 会被系统复用骗过；CSV 第一列是映像名，可以挡住大多数复用。
    """
    if not pid or pid <= 0:
        return False
    try:
        proc = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        text = proc.stdout.decode("utf-8", errors="replace")
    except Exception:
        return False
    for line in text.splitlines():
        if line.lower().startswith('"pwsh.exe"') and f'"{pid}"' in line:
            return True
    return False


def _kill_pid_tree(pid: int) -> bool:
    try:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True
    except Exception:
        return False


def _elapsed_ms(meta: dict[str, Any]) -> int | None:
    try:
        started = datetime.fromisoformat(meta["started_at"])
    except Exception:
        return None
    ended_raw = meta.get("ended_at")
    try:
        ended = datetime.fromisoformat(ended_raw) if ended_raw else datetime.now().astimezone()
    except Exception:
        ended = datetime.now().astimezone()
    return round((ended - started).total_seconds() * 1000)


def _refresh(meta: dict[str, Any]) -> dict[str, Any]:
    """更新 state / exit_code / duration_ms，并执行软超时。"""
    if meta.get("state") not in ("running", "unknown"):
        return meta

    job_id = meta["job_id"]
    live = _JOBS.get(job_id)
    proc = live.get("proc") if live else None

    if proc is not None:
        code = proc.poll()
        running = code is None
    else:
        code = None
        running = _pid_alive(int(meta.get("pid") or 0))

    if running:
        limit = int(meta.get("timeout_seconds") or 0)
        elapsed = _elapsed_ms(meta)
        if limit > 0 and elapsed is not None and elapsed > limit * 1000:
            _kill_pid_tree(int(meta.get("pid") or 0))
            meta.update(
                state="timeout",
                timed_out=True,
                ok=False,
                ended_at=_now_iso(),
                duration_ms=round(elapsed),
            )
            _save_meta(meta)
        return meta

    meta["ended_at"] = _now_iso()
    meta["duration_ms"] = _elapsed_ms(meta)
    if code is not None:
        meta["exit_code"] = code
        meta["state"] = "exited"
        meta["ok"] = code == 0
    else:
        # 走到这里说明 server 重启过，退出码已不可回收
        meta["state"] = "exited"
        meta["exit_code"] = None
        meta["ok"] = None
        meta["note"] = "作业已结束；MCP server 重启过，退出码不可回收，只能看日志"
    _save_meta(meta)
    return meta


def _start_background(
    preview: str,
    timeout: int,
    workdir: str | None,
    script: str | None = None,
    argv: list[str] | None = None,
) -> dict[str, Any]:
    if not PWSH.exists():
        return {
            "ok": False,
            "error": f"pwsh.exe 不存在: {PWSH}",
            "hint": "安装 PowerShell 7 后重试：winget install --id Microsoft.PowerShell",
        }

    active = [j for j in _JOBS.values() if j.get("proc") is not None and j["proc"].poll() is None]
    if len(active) >= MAX_BG_JOBS:
        return {
            "ok": False,
            "error": f"并发后台作业已达上限 {MAX_BG_JOBS}",
            "hint": "先 job_kill 掉不再需要的作业，或 job_status() 看全部作业",
        }

    cwd = _resolve_workdir(workdir)
    if not Path(cwd).is_dir():
        return {"ok": False, "error": f"工作目录不存在: {cwd}"}

    job_id = _new_job_id()
    job_dir = _job_dir(job_id)
    try:
        job_dir.mkdir(parents=True, exist_ok=True)
        log_path = job_dir / "output.log"
        if argv is None:
            script_path = job_dir / "script.ps1"
            # utf-8-sig：带 BOM 的 .ps1，PowerShell 才不管当前代码页都能认中文
            with open(script_path, "w", encoding="utf-8-sig", newline="") as f:
                f.write(script or "")
            argv = [str(PWSH), *BASE_ARGS, "-File", str(script_path)]
        else:
            script_path = Path(argv[-1]) if argv[-1].lower().endswith(".ps1") else None
        log_path.touch()
    except OSError as exc:
        return {"ok": False, "error": f"作业目录创建失败: {exc}", "job_dir": str(job_dir)}

    log_fp = open(log_path, "ab", buffering=0)
    try:
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=log_fp,
            stderr=subprocess.STDOUT,
            cwd=cwd,
            env=os.environ.copy(),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:
        log_fp.close()
        return {"ok": False, "error": f"后台启动失败: {exc}"}
    finally:
        try:
            log_fp.close()
        except Exception:
            pass

    meta: dict[str, Any] = {
        "job_id": job_id,
        "pid": proc.pid,
        "state": "running",
        "ok": None,
        "exit_code": None,
        "timed_out": False,
        "timeout_seconds": timeout if timeout and timeout > 0 else 0,
        "started_at": _now_iso(),
        "ended_at": None,
        "duration_ms": None,
        "cwd": cwd,
        "command": _preview(preview),
        "script_path": str(script_path) if script_path else "",
        "log_path": str(log_path),
    }
    _JOBS[job_id] = {"proc": proc}
    _save_meta(meta)

    return {
        "ok": True,
        "background": True,
        "job_id": job_id,
        "pid": proc.pid,
        "state": "running",
        "started_at": meta["started_at"],
        "cwd": cwd,
        "timeout_seconds": meta["timeout_seconds"],
        "log_path": str(log_path),
        "script_path": str(script_path) if script_path else "",
        "monitor": "job_status(job_id) / job_log(job_id, offset) / job_wait(job_id) / job_kill(job_id)",
    }


def _align_utf8_start(fh: Any, offset: int) -> int:
    """offset 落在多字节字符中间时，向前回退到字符首字节；已对齐则原样返回。"""
    if offset <= 0:
        return 0
    fh.seek(offset)
    head = fh.read(1)
    if not head or (head[0] & 0xC0) != 0x80:
        return offset
    for _ in range(4):
        offset -= 1
        if offset <= 0:
            return 0
        fh.seek(offset)
        byte = fh.read(1)
        if byte and (byte[0] & 0xC0) != 0x80:
            return offset
    return max(offset, 0)


def _read_log(log_path: Path, offset: int = 0, max_bytes: int = DEFAULT_LOG_CHUNK) -> dict[str, Any]:
    if not log_path.is_file():
        return {"ok": False, "error": f"日志文件不存在: {log_path}"}

    size = log_path.stat().st_size
    if offset < 0:
        offset = max(0, size + offset)
    offset = min(offset, size)
    if not max_bytes or max_bytes <= 0:
        max_bytes = DEFAULT_LOG_CHUNK

    with open(log_path, "rb") as fh:
        if 0 < offset < size:
            offset = _align_utf8_start(fh, offset)
        fh.seek(offset)
        data = fh.read(max_bytes)

    text: str | None = None
    cut = len(data)
    for back in range(4):
        chunk = data[: len(data) - back] if back else data
        try:
            text = chunk.decode("utf-8")
            cut = len(chunk)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = data.decode("utf-8", errors="replace")
        cut = len(data)

    next_offset = offset + cut
    return {
        "ok": True,
        "offset": offset,
        "next_offset": next_offset,
        "size": size,
        "eof": next_offset >= size,
        "truncated": next_offset < size,
        "text": text,
        "log_path": str(log_path),
    }


def _load_or_fail(job_id: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if not job_id:
        return None, {"ok": False, "error": "job_id 不能为空，job_status() 不带参数可列出全部作业"}
    meta = _load_meta(job_id)
    if meta is None:
        return None, {"ok": False, "error": f"作业不存在: {job_id}", "hint": "job_status() 列出全部作业"}
    return meta, None


def _public(meta: dict[str, Any], log_tail: int = 0) -> dict[str, Any]:
    view = dict(meta)
    if log_tail:
        chunk = _read_log(Path(meta["log_path"]), -abs(log_tail))
        if chunk.get("ok"):
            view["log_tail"] = chunk["text"]
            view["log_size"] = chunk["size"]
    return view


# ---------------------------------------------------------------------------
# MCP 层
# ---------------------------------------------------------------------------

try:
    from mcp.server.fastmcp import FastMCP
except ImportError:  # pragma: no cover
    sys.stderr.write(
        "缺少 mcp SDK。安装：python -m pip install \"mcp>=1.2,<2\" "
        "-i https://pypi.tuna.tsinghua.edu.cn/simple\n"
    )
    raise

# log_level=WARNING：默认 INFO 会把每次请求的处理日志打到 stderr，污染调用方日志。
mcp = FastMCP("pwsh-runner", log_level="WARNING")


@mcp.tool()
def run_pwsh(
    command: str,
    timeout: int = DEFAULT_TIMEOUT,
    workdir: str = "",
    background: bool = False,
    max_runtime_sec: int = 0,
) -> str:
    """在 PowerShell 7 (pwsh.exe) 中执行一段脚本，返回结构化 JSON 结果。

    用于需要 PowerShell 7 语义的场合（三元运算、?? 、ForEach-Object -Parallel、
    UTF-8 默认编码、Test-Json 等），或需要精确拿到原生退出码的命令。

    Args:
        command: 要执行的 PowerShell 脚本正文，可多行，无需转义引号。
        timeout: 同步模式的超时秒数，默认 120，上限 3600。超时后杀进程树并返回
            timed_out=true。background=true 时本参数完全被忽略，运行上限只由
            max_runtime_sec 控制（不阻塞等待）。
        workdir: 工作目录绝对路径，留空则用 PWSH_RUNNER_WORKDIR，再退回 server
            进程当前目录。
        background: 后台开关。true 则命令转后台执行，立即返回 job_id / pid /
            日志路径，不阻塞调用方；适合长任务（构建、下载、持续监控）。
        max_runtime_sec: 仅 background=true 时有效，后台作业最长运行秒数，0 表示
            不限。超过此秒数后，在 job_status / job_log / job_wait 的下一个检查点
            杀掉进程树并置 state=timeout；如果不轮询，就不会触发。

    Returns:
        同步模式：JSON 字符串，字段 ok / exit_code / reason / timed_out /
        duration_ms / cwd / stdout / stderr / stdout_bytes / stderr_bytes /
        stdout_truncated / stderr_truncated / ps_version / pwsh_path。
        stdout / stderr 各自最多保留头部 64KB。
        后台模式：JSON 字符串，字段 ok / background / job_id / pid / state /
        started_at / cwd / timeout_seconds / log_path / script_path。
        非零退出不算异常：ok=false，但 stdout/stderr 照常返回。
    """
    script = PROLOGUE + command + EPILOGUE
    if background:
        runtime = 0
        if max_runtime_sec and max_runtime_sec > 0:
            runtime = min(int(max_runtime_sec), MAX_TIMEOUT)
        return _dump(_start_background(command, runtime, workdir or None, script=script))
    return _dump(_run_script(script, _clamp_timeout(timeout), workdir or None))


@mcp.tool()
def run_pwsh_file(
    path: str,
    args: list[str] | None = None,
    timeout: int = DEFAULT_TIMEOUT,
    workdir: str = "",
    background: bool = False,
    max_runtime_sec: int = 0,
) -> str:
    """用 PowerShell 7 (pwsh.exe) 执行一个 .ps1 脚本文件，返回结构化 JSON 结果。

    Args:
        path: .ps1 文件绝对路径。
        args: 传给脚本的参数列表，按位置透传（全部按字符串处理）；需要开关型
            参数时请写进脚本，或用 run_pwsh 显式拼命令。
        timeout: 同步模式的超时秒数，默认 120，上限 3600。background=true 时忽略。
        workdir: 工作目录绝对路径，留空则用 PWSH_RUNNER_WORKDIR，再退回 server
            进程当前目录。
        background: 后台开关。true 则脚本转后台执行，立即返回 job_id / pid /
            日志路径。
        max_runtime_sec: 仅 background=true 时有效，后台作业最长运行秒数，0=不限，
            需在 job_status / job_log / job_wait 轮询时才会触发软超时。

    Returns:
        同步模式同 run_pwsh 的 JSON 结构；后台模式返回 job 信息，同
        run_pwsh(background=true)。脚本内显式 exit N 优先；正常结束时会把最后
        一条外部命令的退出码带回（不再固定为 0）。
    """
    target = Path(path)
    if not target.is_absolute():
        return _dump({"ok": False, "error": f"path 必须是绝对路径: {path}"})
    if not target.exists():
        return _dump({"ok": False, "error": f"脚本不存在: {target}"})

    # 用包装脚本调用目标 .ps1：`&` 保持子作用域，脚本内显式 exit N 仍会结束进程；
    # 正常结束时由 EPILOGUE 把最后一条外部命令的退出码带回，否则 -File 只返回 0/1。
    call = "& " + _ps_quote(str(target))
    for item in args or []:
        call += " " + _ps_quote(str(item))
    script = PROLOGUE + call + "\n" + EPILOGUE

    if background:
        runtime = 0
        if max_runtime_sec and max_runtime_sec > 0:
            runtime = min(int(max_runtime_sec), MAX_TIMEOUT)
        preview = " ".join([str(target), *(args or [])])
        return _dump(_start_background(preview, runtime, workdir or None, script=script))
    return _dump(_run_script(script, _clamp_timeout(timeout), workdir or None))


@mcp.tool()
def pwsh_info() -> str:
    """自检：返回 pwsh 路径与版本，以及本 server 的 Python 运行环境。"""
    result = _run_script(
        "$PSVersionTable | Out-String; (Get-Command pwsh).Source",
        _clamp_timeout(30),
        None,
    )
    result["python"] = sys.executable
    result["python_version"] = sys.version.split()[0]
    return _dump(result)


@mcp.tool()
def job_status(job_id: str = "", log_tail: int = 2000) -> str:
    """查后台作业状态。job_id 留空列出全部作业概览。

    Args:
        job_id: 作业 ID（run_pwsh(background=true) 返回）。留空则汇总所有作业，
            包括历史作业，按启动时间倒序。
        log_tail: 附带日志尾部字符数，默认 2000；0 表示不附日志。

    Returns:
        单个作业：state(running/exited/killed/timeout) / pid / exit_code / ok /
        duration_ms / started_at / ended_at / cwd / command / log_path / log_tail。
        全部作业：{ok, jobs:[...], running, total}。
    """
    if not job_id:
        items: list[dict[str, Any]] = []
        if JOBS_ROOT.is_dir():
            for child in JOBS_ROOT.iterdir():
                if not child.is_dir() or not (child / "meta.json").is_file():
                    continue
                meta = _load_meta(child.name)
                if meta:
                    items.append(_refresh(meta))
        items.sort(key=lambda m: m.get("started_at") or "", reverse=True)
        running = [m["job_id"] for m in items if m.get("state") == "running"]
        return _dump(
            {
                "ok": True,
                "total": len(items),
                "running": len(running),
                "running_jobs": running,
                "jobs": [{k: v for k, v in m.items() if k != "log_tail"} for m in items],
                "jobs_root": str(JOBS_ROOT),
            }
        )

    meta, err = _load_or_fail(job_id)
    if err:
        return _dump(err)
    meta = _refresh(meta)
    return _dump(_public(meta, log_tail))


@mcp.tool()
def job_log(job_id: str, offset: int = 0, max_bytes: int = DEFAULT_LOG_CHUNK) -> str:
    """增量读取后台作业日志（stdout 与 stderr 已合并到同一个日志文件）。

    Args:
        job_id: 作业 ID。
        offset: 字节偏移，从 0 开始；传 -1 或负数表示从文件末尾往前读 max_bytes 字节。
        max_bytes: 本次最多读取字节数，默认 65536。

    Returns:
        {ok, offset, next_offset, size, eof, truncated, text, log_path}。
        轮询日志时把上次的 next_offset 作为下次的 offset，避免重复输出。
    """
    meta, err = _load_or_fail(job_id)
    if err:
        return _dump(err)
    _refresh(meta)
    chunk = _read_log(Path(meta["log_path"]), offset, max_bytes)
    chunk["job_id"] = job_id
    chunk["state"] = meta.get("state")
    return _dump(chunk)


@mcp.tool()
def job_wait(job_id: str, timeout_sec: int = 60, poll_interval: float = 1.0, log_tail: int = 4000) -> str:
    """阻塞等待后台作业结束（或在 timeout_sec 内返回），结束时带回退出码与日志尾部。

    Args:
        job_id: 作业 ID。
        timeout_sec: 最长等待秒数，默认 60。到期未结束则返回 state=running，不杀作业。
        poll_interval: 轮询间隔秒数，默认 1.0，内部限制在 0.2~5 之间。
        log_tail: 返回时附带日志尾部字符数，默认 4000。

    Returns:
        同 job_status 的单作业结构，额外字段 waited_ms / finished（是否已结束）。
    """
    meta, err = _load_or_fail(job_id)
    if err:
        return _dump(err)

    interval = max(0.2, min(float(poll_interval or 1.0), 5.0))
    started = time.monotonic()
    deadline = started + max(1, int(timeout_sec or 60))

    while True:
        fresh = _load_meta(job_id) or meta
        meta = _refresh(fresh)
        if meta.get("state") not in ("running", "unknown"):
            break
        if time.monotonic() >= deadline:
            break
        time.sleep(interval)

    view = _public(meta, log_tail)
    view["waited_ms"] = round((time.monotonic() - started) * 1000)
    view["finished"] = meta.get("state") not in ("running", "unknown")
    return _dump(view)


@mcp.tool()
def job_kill(job_id: str, force: bool = True, log_tail: int = 2000) -> str:
    """终止后台作业（同时杀整棵进程树，避免子进程变孤儿）。

    Args:
        job_id: 作业 ID。
        force: true（默认）强杀 taskkill /F /T；false 只发温和终止 taskkill /T。
        log_tail: 带回终止前的日志尾部字符数，默认 2000。

    Returns:
        {ok, job_id, pid, state, mode, kill_tree, log_path, log_tail}。
    """
    meta, err = _load_or_fail(job_id)
    if err:
        return _dump(err)

    meta = _refresh(meta)
    if meta.get("state") not in ("running", "unknown"):
        view = _public(meta, log_tail)
        view["note"] = "作业已不在运行，无需终止"
        view["process_alive"] = False
        view["kill_tree"] = False
        return _dump(view)

    pid = int(meta.get("pid") or 0)
    tail_before = _read_log(Path(meta["log_path"]), -abs(log_tail)) if log_tail else {"text": ""}

    args = ["taskkill", "/T", "/PID", str(pid)] if not force else ["taskkill", "/F", "/T", "/PID", str(pid)]
    killed = False
    try:
        subprocess.run(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        killed = True
    except Exception:
        killed = False

    live = _JOBS.get(job_id)
    if live and live.get("proc") is not None:
        try:
            live["proc"].poll()
        except Exception:
            pass

    time.sleep(0.3)
    still = _pid_alive(pid)
    meta.update(
        state="killed" if not still else "running",
        ok=False,
        ended_at=_now_iso(),
        duration_ms=_elapsed_ms(meta),
    )
    _save_meta(meta)

    return _dump(
        {
            "ok": not still,
            "job_id": job_id,
            "pid": pid,
            "state": meta.get("state"),
            "mode": "force" if force else "graceful",
            "kill_tree": killed,
            "process_alive": still,
            "log_path": meta.get("log_path"),
            "log_tail": tail_before.get("text", ""),
        }
    )


if __name__ == "__main__":
    mcp.run()
