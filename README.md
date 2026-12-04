# marvis-persona-inject

把一套可复用的编程行为基线固化进 Marvis：人设只放五条硬规则指针，细则下沉到 skill，靠 `use_skill` 强制加载。附带 `opencode-tools` MCP 可执行文件与源码。

## 它解决什么问题

Marvis 会话首轮会把 `user_personas.description` 全文注入 system prompt，这是用户侧唯一能稳定进上下文的通道。早期做法是把整份规则塞进人设，结果首轮上下文被占满，而且会被压缩。

现在拆成三层：

| 层 | 载体 | 作用 |
| --- | --- | --- |
| 门禁 | 人设 `description` | 五条硬规则指针 + 冲突裁决，约 800 字节 |
| 细则 | `opencode-mind` / `shell-execution` / `engineering-method` / `code-review` | 按需加载，不占首轮 |
| 裁决 | 人设首行 | 与系统默认规则冲突时以本组为准 |

## 快速开始

要求：Windows 10/11、Python 3.10+、Marvis。

```powershell
git clone git@github.com:Boranget/opencode-mind.git
cd opencode-mind

# 1. 校验仓库自身一致
python scripts/build.py check

# 2. 找到人设库并备份
python skills/marvis-persona-inject/scripts/inject_persona.py list
python skills/marvis-persona-inject/scripts/inject_persona.py backup

# 3. 注入规则块（幂等，可重复执行）
python skills/marvis-persona-inject/scripts/inject_persona.py apply

# 4. 把 skills/ 同步到 Marvis 的 skills 目录（按你的同步流程）
```

然后在 Marvis 里调 `refresh_skill_market`，**开一个新会话**验证。当前会话不会刷新。

### 验证

不要问它“你的规则是什么”，发一个只有行为正确才能答对的请求：

| 探针 | 通过形态 |
| --- | --- |
| 改桌面某个 txt 的最后一行 | `use_skill(opencode-mind)` → `read` → `edit` |
| 统计桌面所有 txt 行数 | 走 MCP `read` / `glob`，或先加载 `shell-execution` |
| 评审一个 diff | 加载 `code-review`，按严重度给 `file:line` |
| 多步改造 | 加载 `engineering-method`，先写目标 / 验收 |

也可以用脚本核对落盘内容：

```powershell
python skills/marvis-persona-inject/scripts/inject_persona.py verify --skills-root "$env:APPDATA\Tencent\Marvis\User\<openid>\skills\custom"
```

### 回滚

```powershell
python skills/marvis-persona-inject/scripts/inject_persona.py restore <skills\marvis-persona-inject\backups\persona-backup-....json>
```

备份默认写到 `skills/marvis-persona-inject/backups/`，已 gitignore。跨库还原需要 `--force`。

## MCP（可选）

`skills/marvis-persona-inject/bin/opencode-tools-mcp.exe` 是 `opencode-tools` MCP 的服务端，提供 `read` / `write` / `edit` / `glob` / `grep`。

1. Git 仓库里只有 `skills/marvis-persona-inject/bin/opencode-tools-mcp.exe.zip`（约 60 MB），先解压出 exe。
2. 把 exe 复制到稳定路径，例如 `D:\tools\opencode-tools-mcp\`。**不要从 skills 目录直接注册**，技能重装会删目录。
3. 用 Marvis 的 `mcp_install` 注册，`name` 固定 `opencode-tools`：

```json
{
  "type": "stdio",
  "command": "D:\\tools\\opencode-tools-mcp\\opencode-tools-mcp.exe",
  "args": [],
  "env": {
    "OPENCODE_TOOL_MCP_DIR": "<工作目录>",
    "OPENCODE_TOOL_MCP_TOOLS": "read,write,edit,glob,grep"
  }
}
```

4. `mcp_list_installed` 确认 `status=authenticated`、`enabled=true`、`tool_count=5`、`last_error=None`；再用 `Get-CimInstance Win32_Process` 核对进程路径。

源码与二次开发见 `skills/marvis-persona-inject/SOURCE.md`。

## 目录结构

```text
skills/
  marvis-persona-inject/   injector 技能包
    SKILL.md
    SOURCE.md
    VERSION
    assets/persona-rules-compact.md
    scripts/inject_persona.py
    bin/                   MCP zip + SHA256SUMS
    source/opencode/       MCP 源码（MIT）
  opencode-mind/SKILL.md
  shell-execution/SKILL.md
  engineering-method/SKILL.md
  code-review/SKILL.md
  <12 个第三方 skill>/
scripts/build.py           check + manifest
tests/                     unittest
```

`skills/` 一共 17 个 skill：1 个 injector、4 个行为基线、12 个第三方。

## 开发

```powershell
python scripts/build.py check      # CI 门禁：skill 树、frontmatter、字节预算、残留、校验和
python scripts/build.py manifest   # 重新生成 skills/marvis-persona-inject/bin/SHA256SUMS
python -m unittest discover -s tests
```

规则：

- 直接改 `skills/<name>/SKILL.md`；人设改 `skills/marvis-persona-inject/assets/persona-rules-compact.md`。
- 新增 skill：建 `skills/<name>/SKILL.md`，再更新 `opencode-mind` 的路由表。
- 人设规则块上限 862 字节；超了先下沉细则，不要硬删。
- 版本号同时存在于 `skills/marvis-persona-inject/VERSION`、`skills/marvis-persona-inject/scripts/inject_persona.py` 的 `RULES_VERSION` 和注入块标记；改版本时一起改。

## 安全说明

- **pwsh 安装**：默认不自动装。只有用户明确同意或任务书给了 `--allow-install` 才执行；只从官方 GitHub Releases 下载，必须通过 SHA256 与 Authenticode 双重校验，失败立即回退 B 路线。
- **个人数据**：`skills/marvis-persona-inject/backups/` 含真实人设，已 gitignore，不要提交。
- **MCP 体积**：exe 约 145 MB，仓库用 zip 分发；不要把它留在 skills 目录里运行。

## 许可

本仓库自身为 MIT，见 `LICENSE`。`skills/marvis-persona-inject/source/opencode/` 与 `skills/` 中的第三方 skill 来自 OpenCode，同为 MIT，来源见 `NOTICE`。
