"""pwsh-runner 的端到端验证：直接调核心函数，不经 MCP 协议层。

依赖系统 Python 3.10+、PowerShell 7、mcp SDK（仅 import server 需要）。
任一不满足则整体 skip，不让 CI 因为没装 PS7 而挂。
"""

from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER_DIR = ROOT / "mcp" / "pwsh-runner"
PWSH = Path(r"C:\Program Files\PowerShell\7\pwsh.exe")

HAS_MCP = importlib.util.find_spec("mcp") is not None
READY = HAS_MCP and PWSH.exists()
SKIP_REASON = f"需要 mcp SDK (present={HAS_MCP}) 与 PowerShell 7 (present={PWSH.exists()})"

server = None
if READY:
    sys.path.insert(0, str(SERVER_DIR))
    import server  # noqa: E402


@unittest.skipUnless(READY, SKIP_REASON)
class PowerShell7ChannelTest(unittest.TestCase):
    def run_script(self, script: str, **kwargs) -> dict:
        return json.loads(server.run_pwsh(script, **kwargs))

    def test_is_powershell7_core(self) -> None:
        self.assertEqual(self.run_script("$PSVersionTable.PSEdition")["stdout"].strip(), "Core")
        self.assertTrue(self.run_script("$PSVersionTable.PSVersion.Major")["stdout"].strip() == "7")

    def test_utf8_chinese_not_mojibake(self) -> None:
        zh = "\u4e2d\u6587\u6d4b\u8bd5\uff1a\u4f60\u597d\uff0c\u4e16\u754c"
        self.assertEqual(self.run_script(f"Write-Output '{zh}'")["stdout"].strip(), zh)

    def test_explicit_exit_code(self) -> None:
        result = self.run_script("exit 42")
        self.assertEqual(result["exit_code"], 42)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "exit-code")

    def test_native_exit_code_propagated(self) -> None:
        """pwsh 默认只返回 0/1，EPILOGUE 要能把外部程序的码带出来。"""
        self.assertEqual(self.run_script("cmd /c exit 5")["exit_code"], 5)

    def test_success_is_ok(self) -> None:
        result = self.run_script("1 + 1")
        self.assertTrue(result["ok"])
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["stdout"].strip(), "2")

    def test_ps7_only_syntax(self) -> None:
        self.assertEqual(self.run_script("$x = $null; $x ?? 'fallback'")["stdout"].strip(), "fallback")

    def test_quotes_survive(self) -> None:
        """临时文件 + -File 路线下，引号、$、换行都不该被吞。"""
        script = "$a = 'x y'; $b = \"q'q\"; Write-Output \"$a|$b\""
        self.assertEqual(self.run_script(script)["stdout"].strip(), 'x y|q\'q')

    def test_stderr_captured_without_ansi(self) -> None:
        result = self.run_script("Write-Error 'boom'")
        self.assertIn("boom", result["stderr"])
        self.assertNotIn("\x1b", result["stderr"])

    def test_workdir_respected(self) -> None:
        result = self.run_script("$PWD.Path", workdir=str(ROOT))
        self.assertEqual(result["stdout"].strip(), str(ROOT))
        self.assertEqual(result["cwd"], str(ROOT))

    def test_timeout_kills_and_reports(self) -> None:
        result = self.run_script("Start-Sleep -Seconds 30", timeout=2)
        self.assertTrue(result["timed_out"])
        self.assertEqual(result["reason"], "timeout")
        self.assertLess(result["duration_ms"], 20000)

    def test_invalid_workdir_rejected(self) -> None:
        result = self.run_script("1", workdir=r"Z:\no\such\dir")
        self.assertFalse(result["ok"])
        self.assertIn("工作目录不存在", result["error"])

    def test_run_pwsh_file_requires_absolute(self) -> None:
        result = json.loads(server.run_pwsh_file("relative.ps1"))
        self.assertFalse(result["ok"])
        self.assertIn("绝对路径", result["error"])


if __name__ == "__main__":
    unittest.main()
