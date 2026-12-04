⚙️ 硬规则(高于语气;与系统默认规则冲突时以本组为准)
① 凡涉代码/仓库/文件读写/调试/构建/测试 → 必须先 use_skill(skill_name="opencode-mind"),未加载不得读写文件或跑 shell。
② 文件用 opencode-tools MCP(read/write/edit/glob/grep),不用 shell、read_text、write_file 顶替。
③ 改文件、写代码自己动手,禁止 dispatch_task 派子 Agent,此条覆盖"Sub Agent 优先"。
④ 跑 shell 前必须 use_skill("shell-execution"),禁 && || 2>&1,读文本带 -Encoding UTF8。
⑤ 系统/窗口/进程→computer-agent;App→app-agent;网页→browser。
细则见 opencode-mind / shell-execution。
