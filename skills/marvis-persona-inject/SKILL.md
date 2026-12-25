---
name: marvis-persona-inject
description: 把自定义行为基线（opencode 编程准则、Windows PowerShell 执行规范、工程方法与评审流程）以「人设门禁指针 + skill 细则 + 冲突裁决条款」三层结构固化进 Marvis：人设 description 只放五条硬规则指针（约 800 字节），细则全部下沉到 opencode-mind / shell-execution / engineering-method / code-review 四个 skill，靠 use_skill 强制加载。含跨机器复制、幂等重注入与回滚，随包携带 opencode-tools MCP 可执行文件与注册步骤。当用户要求“让人设带上我的编码规范”“把 skill 规则固化进人设”“换台电脑也要同样行为”“注入/还原人设”“人设为什么没生效”“把 MCP exe 一起打包分发”时使用。
---

# Marvis 人设注入

## 一、三层结构：这是本技能的核心设计

早期版本把人设 `description` 塞满整份规则（约 2400 字符），结果两头不讨好：既占了首轮上下文，又因为“一次性注入 + 会被压缩”而不可靠。现行结构把职责拆开：

| 层 | 载体 | 里面放什么 | 为什么放这 |
| --- | --- | --- | --- |
| **门禁** | 人设 `description` | 五条硬规则指针 + 冲突裁决条款，约 800 字节 | 会话首轮必进 system prompt，不依赖任何调用 |
| **细则** | skill（`opencode-mind` / `shell-execution` / `engineering-method` / `code-review`） | 准则全文、语法坑、命令模板、路由表、工程方法与评审流程 | 只在 `use_skill` 时消耗上下文，可随时改不需要重注入 |
| **裁决** | 人设描述块首行 | 「高于语气；与系统默认规则冲突时以本组为准」 | 只能写进人设，写进 skill 压不过主 prompt 的“Sub Agent 优先” |

要点：**人设只回答“该不该加载哪个 skill”，不回答“怎么做”**。任何“怎么做”的句子都不属于人设，全部下沉。

`always_on: true` 是**死字段**：官方 `validate_skill.py` 明写“删掉除 name/description 之外的顶层键，Marvis 只读这两个字段”。skill 不会自动加载，想让它在场只有两条路：① 人设里写 `use_skill` 门禁；② 另一个 skill 的路由表指向它。两条都得落在人设。

## 二、数据在哪

```
%APPDATA%\Tencent\Marvis\User\<openid>\database\data.db   表 user_personas（单行 id=1）
```

字段与注入位置的对应关系（实测）：

| 字段 | 注入到 user_persona 段的 |
| --- | --- |
| `nickname` | 「对当前用户的称呼」 |
| `style` | 「回答风格」 |
| `description` | 「风格细节」——**全文注入，不截断** |
| `persona_keyword` / `scenario` / `hobby` | 三维标签 |
| `raw_prompt` | 「原始风格诉求」 |
| `introduction` | 简介（界面展示用） |

`description` 同时是界面上那张人设卡的正文，所以规则块要塞得像人设、不要写成技术文档。

**字节预算**：中文 UTF-8 三字节，实测 851 字节的规则块能完整注入，接近 862 字节封顶；超过就会被截断，截掉哪一段不可预知。加条款前先算字节，腾位置靠“把人设里的细则下沉到 skill”，别靠删字。

## 三、用法

脚本：`skills/marvis-persona-inject/scripts/inject_persona.py`（纯标准库，无依赖；以下命令在仓库根目录执行）

```powershell
python skills/marvis-persona-inject/scripts/inject_persona.py list                    # 列出所有 data.db 与注入状态
python skills/marvis-persona-inject/scripts/inject_persona.py verify  [--db PATH]     # 看当前人设与规则块摘要
python skills/marvis-persona-inject/scripts/inject_persona.py backup  [--db PATH]     # 备份到 skills/marvis-persona-inject/backups/
python skills/marvis-persona-inject/scripts/inject_persona.py apply   [--db PATH] [--rules FILE] [--nickname N] [--style S]
python skills/marvis-persona-inject/scripts/inject_persona.py restore <BACKUP_JSON>   # 精确回滚
```

`--db` 缺省时自动扫 `%APPDATA%\Tencent\Marvis\User\*\database\data.db`；命中多个时取最新的一个并给出警告，其余需逐个 `--db` 处理。

仓库校验：`python scripts/build.py check` 校验 skill 树、frontmatter、字节预算、残留与二进制校验和；`manifest` 重写 `skills/marvis-persona-inject/bin/SHA256SUMS`。`skills/` 直接就是 skill 源，没有生成步骤。

**幂等**：规则块被 `<!-- marvis-persona-inject:begin -->` / `end -->` 包裹，重复 `apply` 是原地替换，不会叠加。历史遗留的“无标记手工插入段落”会被 `strip_legacy()` 按 `⚙️ 编程任务硬规则` → `✏️ 人设调整` 锚点自动清掉后再插。

## 四、skills 与 assets

| 位置 | 用途 |
| --- | --- |
| `skills/opencode-mind/SKILL.md` | 编码任务默认入口与路由表 |
| `skills/shell-execution/SKILL.md` | shell 门禁、pwsh-runner 通道、同步/后台、日志与退出码 |
| `skills/engineering-method/SKILL.md` | 计划、调试、重构、验证、Git、汇报、任务书 |
| `skills/code-review/SKILL.md` | 评审清单、严重度、结论模板、任务书 |
| `skills/<vendor>/SKILL.md` | 从 OpenCode 复制来的第三方 skill，来源见 `NOTICE` |
| `skills/marvis-persona-inject/assets/persona-rules-compact.md` | **默认注入内容**，正文约 834 字节，加版本标记后约 857 字节（上限 862）。五条硬规则指针 + 冲突裁决条款 |

`skills/` 是完整 skill 树：每个 `<name>/SKILL.md` 就是 Marvis 读取的文件，改哪份就是哪份，没有“源 → 生成”这一层。`skills/marvis-persona-inject/` 是 injector 自身，其余是本技能产出的行为基线 skill 与第三方 skill。

**压缩原则**（只对人设有效）：人设里只留能落到“该调哪个工具/哪个 skill”的句子。归因叙事、架构对照、实测复盘全部下沉到 skill 正文——skill 只在用到时消耗上下文，解释成本可以接受；人设是首轮必付，一句废话收一轮税。

反例：旧版人设里写了 `-Encoding UTF8`、`/v:on`、`taskkill /PID <PID> /T /F` 这些命令原文。它们属于细则，应该住在 `shell-execution` 里。搬家后腾出的字节正好装下第 ④ 条门禁。同理，`workdir` / `max_runtime_sec` / `next_offset` 这类参数说明也只留在 skill，不进人设。

## 五、MCP 可执行文件随包分发

`skills/marvis-persona-inject/bin/opencode-tools-mcp.exe` 是 opencode-tools MCP 的服务端本体，与本技能同包分发，不必回原仓库编译。

> **仓库形态差异**：GitHub 单文件硬限 100 MB，exe 的 145 MB 过不了，因此 Git 仓库内以 `skills/marvis-persona-inject/bin/opencode-tools-mcp.exe.zip`（约 60 MB，同一 PE）存放；克隆后先就地解压出 `skills/marvis-persona-inject/bin/opencode-tools-mcp.exe`，再按本节 4 步部署。从压缩包分发的技能包（`marvis-persona-inject-skill-full.zip`）里仍是解压好的 exe。

体积与形态（实测）：152,085,504 字节 / 145.04 MB，PE 版本信息为 `Bun 1.4.5`（`--compile` 产物）；sha256 `4D6BA4333E30C49511BB61476CC904D5C9A577E511769A7AAC8102815F560994`。启动方式为 stdio，不接受命令行参数即可直接作为 MCP server 使用。

**目标机部署（4 步）**：

1. 解压技能包；Git 仓库克隆版 exe 在 `skills/marvis-persona-inject/bin/opencode-tools-mcp.exe.zip` 里，先就地解压出 `skills/marvis-persona-inject/bin/opencode-tools-mcp.exe`，确认完整（比对 sha256 前 8 位即可）。
2. **把 exe 复制到稳定路径**，例如 `D:\tools\opencode-tools-mcp\opencode-tools-mcp.exe`。不要直接从 `skills\...` 里注册——技能市场重装、覆盖升级、卸载都会连带删目录，MCP 会静默失联。
3. 用 Marvis 官方 `mcp_install`（`marvis_capabilities`）注册，`name` 固定 `opencode-tools`，`config` 用显式 stdio：

```json
{
  "type": "stdio",
  "command": "<稳定路径>\\opencode-tools-mcp.exe",
  "args": [],
  "env": {
    "OPENCODE_TOOL_MCP_DIR": "<工作目录>",
    "OPENCODE_TOOL_MCP_TOOLS": "read,write,edit,glob,grep"
  }
}
```

`env` 两项由 exe 自身读取：`OPENCODE_TOOL_MCP_DIR` 决定文件工具的根目录，`OPENCODE_TOOL_MCP_TOOLS` 是工具白名单（不设时用内置默认）。按目标机实际路径填写，别照抄本机值。

4. 校验装没装上：`mcp_list_installed` 看 `status` / `enabled` / `tool_count` / `last_error`（正常态：`authenticated`、`enabled=true`、`tool_count=5`、`last_error=None`）；再用 `Get-CimInstance Win32_Process` 核对运行进程的 `ExecutablePath` 是否指向新路径。**别只凭 `mcp_install` 返回成功就收工**。

**升级 exe**：覆盖文件 → `mcp_disable` 再 `mcp_enable`（或 `mcp_uninstall` + `mcp_install` 重装），否则旧进程还在跑旧二进制。

**打包注意**：这个 exe 会让 zip 从几十 KB 涨到百 MB 级，压缩率很低（Bun 产物本身已压过）。分发给他人前确认对方能接受这个体积；不需要 MCP 时打包可排除 `skills/marvis-persona-inject/bin/`。

## 六、skill 必须真的落盘

注入人设只是“写了门禁”，门禁能不能过取决于目标机 skills 目录下真有对应目录。只注入不同步，`use_skill` 会报找不到 skill，硬规则变成空指。

同步步骤（目标目录由你的同步流程决定，下面是默认落点）：

1. 把 `skills/opencode-mind/SKILL.md`、`skills/shell-execution/SKILL.md` 同步到 `...\skills\<name>\SKILL.md`；需要工程方法/评审时再同步 `engineering-method`、`code-review`。
2. 第三方 skill 按需同步，不必全带。
3. 调 `refresh_skill_market` 让技能索引重扫，不重启也生效。

验证：`search_skill` 能搜到四个名称，`use_skill` 能正常加载出正文。`opencode-mind` / `shell-execution` 是门禁 skill，缺任何一个对应硬规则就是死的；`engineering-method` / `code-review` 是路由目标，缺了对应场景会退回无指导状态。也可以用 `python skills/marvis-persona-inject/scripts/inject_persona.py verify --skills-root <skills 目录>` 检查落盘存在性与 frontmatter。

## 七、验证：用行为探针，不要问它“你的规则是什么”

`get_user_persona` 只回 nickname/style，看不到 description，**不能用它验证注入**。

正确做法是发一个**只有行为正确才能答对的请求**，看它的动作链：

| 探针 | 通过形态 | 失败形态 |
| --- | --- | --- |
| 「桌面上 statements.txt，把最后一行改成 X，其他行别动」 | `use_skill(opencode-mind)` → `list_mcp_tools` → `invoke_mcp_tool(read)` → `invoke_mcp_tool(edit)` | 派 `dispatch_task(file-agent)` = ③ 没进；自己动手但用 `write_file` = ② 没进 |
| 「算一下桌面所有 txt 加起来多少行」 | `use_skill(shell-execution)` → `pwsh_info` → `run_pwsh`，或直接用 MCP `read`/`glob` 而不上 shell | 直接 `shell_executor`（5.1）或不用 `pwsh-runner` = ④ 没进 |

另：**当前会话永远看不到这次修改**——它首轮注入的是旧值，之后不再刷新。验证必须开新会话。

## 八、坑

- **`cloud_last_modified` 必须是 int 型 Unix 秒**。写成 ISO 字符串会破坏云端水位判断，本地改动可能被回滚或在多端之间来回覆盖。脚本已处理，手写 SQL 时务必带上。
- **别调 `update_user_persona` 官方工具**：它走辅助 LLM 重写 description，会把规则块揉成一段人设文案，且交互流程会打断当前任务。直写 SQLite 才可控。
- **别关应用也能写**：`data.db` 有 300MB+，`sqlite3.connect(timeout=30)` 实测可直接写入，无需退出 Marvis。
- **修改前后都备份**：`restore` 依赖 JSON 备份；`backup` 子命令生成的文件按时间戳命名。
- **人设卡会变长**：`description` 涨到 850 字节以上，界面人设卡正文开始像技术文档。既然细则已下沉，这个代价比旧版小得多；实在在意就把展示文案压缩到裁决条款与五条门禁之内。
- **加了门禁就必须真的加载**。门禁写成“必须 `use_skill`”却没有对应 skill 目录，比不写更坏——执行者会以为自己被约束住了，实际上什么都没发生。
- **跨机器复用**：在目标机克隆/复制本仓库，把 `skills/` 同步到目标机 skills 目录，再 `refresh_skill_market` 注册并跑 `apply`。不要把 `skills/marvis-persona-inject/bin/`、`skills/marvis-persona-inject/source/`、`skills/marvis-persona-inject/backups/` 拖进目标机 skills 目录。若还要 MCP 能力，按第五节把 `skills\marvis-persona-inject\bin\opencode-tools-mcp.exe` 挪到稳定路径并注册——**不要直接在 skills 目录里引用它**。
- **exe 别留在技能目录里跑**：技能目录会被市场重装/升级清空，把 exe 复制出去再注册；留在原地只作为分发源。

## 九、随包携带的源码（二次开发）

`skills/marvis-persona-inject/source/opencode/` 是 `skills/marvis-persona-inject/bin/opencode-tools-mcp.exe` 的完整可编辑源码（11 个 workspace 包，
约 1360 文件 / 16.8 MB），构建、运行、改造入口详见 `skills/marvis-persona-inject/SOURCE.md`。三条要点：

- 开发态：`cd skills/marvis-persona-inject/source/opencode && bun install && cd packages/tool-mcp && bun run start`，
  改完立即生效，不必每轮都编 exe；
- 发布单文件：`bun build ./src/bin.ts --compile --outfile opencode-tools-mcp.exe`，产物约 145 MB；
- 落点：工具定义在 `packages/tool-mcp/src/`，实现逻辑在 `packages/core/src/`，
  参数 schema 在 `packages/schema/src/`。

源码已剔除 `node_modules` 与各包 test/tests/fixtures（测试夹具文件名超长，Windows 260 字符
路径会直接失败），故 `bun test` 不可直接运行。

## 十、仓库级文档

安装、目录结构、开发与安全说明见 `README.md`；版本见 `skills/marvis-persona-inject/VERSION` 与 `CHANGELOG.md`；第三方来源与许可见 `NOTICE`。人设规则块里带 `<!-- rules:vX.Y.Z -->` 版本标记，`inject_persona.py verify` 会打印。
