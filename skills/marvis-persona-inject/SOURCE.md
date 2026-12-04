# opencode-tools MCP 源码与二次开发说明

`skills/marvis-persona-inject/source/opencode/` 是
`skills/marvis-persona-inject/bin/opencode-tools-mcp.exe` 对应的完整可编辑源码，
即 opencode 仓库 `packages/tool-mcp` 及其 10 个 workspace 传递依赖包。

## 一、源码范围

`skills/marvis-persona-inject/source/opencode/` 根目录保留构建所需工程文件：package.json、bun.lock、bunfig.toml、
tsconfig.json、turbo.json、LICENSE。

包含 11 个包（约 1360 文件 / 16.8 MB）：

| 包 | 路径 | 作用 |
|---|---|---|
| @opencode/tool-mcp | packages/tool-mcp | MCP 服务入口（bin: src/bin.ts），5 个工具的注册与派发 |
| @opencode/core | packages/core | 核心运行时（工具实现、会话、文件读写执行） |
| @opencode/ai | packages/ai | 模型接入层 |
| @opencode/codemode | packages/codemode | 代码模式执行 |
| @opencode/plugin | packages/plugin | 插件机制 |
| @opencode/plugin-browser | packages/plugin-browser | 浏览器插件 |
| @opencode/protocol | packages/protocol | 协议定义 |
| @opencode/schema | packages/schema | 数据结构 schema |
| @opencode/util | packages/util | 通用工具函数 |
| @opencode/client | packages/client | 客户端封装 |
| @opencode/theme | packages/theme | 主题资源 |

依赖顺序：tool-mcp -> core / schema / util；core -> ai / codemode / plugin /
plugin-browser / schema / util；plugin -> ai / client / protocol / schema / util / theme；
protocol、client -> schema。

已剔除：node_modules、dist、build、.turbo、coverage，以及各包 test / tests / fixtures /
docs / examples（测试录制夹具文件名超长，Windows 上触发 260 字符路径上限，且与二次开发无关）。
故源码不含单元测试，`bun test` 不可直接运行。

## 二、环境要求

- Windows 10/11 x64
- Bun >= 1.4.4（图内 packageManager 为 bun@1.4.4；编译产物版本信息为 Bun 1.4.5）
- 可访问 npm 源（首次 bun install 需联网拉取 @modelcontextprotocol/server 2.4.0、effect 等）

## 三、本地运行（开发态，不编译）

    cd skills/marvis-persona-inject/source/opencode
    bun install
    cd packages/tool-mcp
    bun run start

`bun run start` 即 `bun run src/bin.ts`，以 stdio 提供 MCP 服务，改完代码直接生效，
调试最快，不必每次重新编译 exe。

## 四、重新编译为单文件 exe

    cd skills/marvis-persona-inject/source/opencode
    bun install
    cd packages/tool-mcp
    bun build ./src/bin.ts --compile --outfile opencode-tools-mcp.exe

产物约 145 MB（Bun 单文件打包自带 runtime）。替换步骤：

1. 复制到稳定路径（不要放在 skills/ 下，技能重装或升级会删目录导致 MCP 静默失联），
   例如 %APPDATA%\Tencent\Marvis\User\<openid>\mcp\opencode-tools\opencode-tools-mcp.exe
2. 覆盖后 mcp_disable -> mcp_enable（只覆盖文件不重启，旧进程仍在跑旧二进制）
3. 自检：tool_count=5 为正常态

## 五、修改工具的落点

- 工具定义与派发：packages/tool-mcp/src/（入口 src/bin.ts）
- 工具实现逻辑：packages/core/src/
- 参数与数据结构 schema：packages/schema/src/
- 环境变量：OPENCODE_TOOL_MCP_DIR（工具根目录）、OPENCODE_TOOL_MCP_TOOLS（工具清单）

## 六、注意

- 原始仓库 .git 为空，本包不含提交历史，无法 git pull 跟随上游。
- 上游版本：opencode v2.3.0。
- 授权：MIT（见 skills/marvis-persona-inject/source/opencode/LICENSE）。
