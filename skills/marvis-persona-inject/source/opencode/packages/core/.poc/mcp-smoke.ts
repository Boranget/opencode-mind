import { Client } from "@modelcontextprotocol/client"
import { StdioClientTransport } from "@modelcontextprotocol/client/stdio"

const workspace = process.env.OPENCODE_TOOL_MCP_DIR ?? "D:\\boraget\\opencode\\opencode-dev\\packages\\core\\.poc\\work"
const entry = "D:\\boraget\\opencode\\opencode-dev\\packages\\tool-mcp\\src\\bin.ts"

const transport = new StdioClientTransport({
  command: "bun",
  args: ["run", entry],
  env: { ...process.env, OPENCODE_TOOL_MCP_DIR: workspace } as Record<string, string>,
  stderr: "inherit",
})

const client = new Client({ name: "smoke", version: "0.0.1" })
await client.connect(transport)
console.log("CONNECTED")

const list = await client.listTools()
console.log("TOOLS:", list.tools.map((tool) => `${tool.name}(${Object.keys((tool.inputSchema as any)?.properties ?? {}).join("|")})`).join(", "))

const write = await client.callTool({
  name: "write",
  arguments: { path: "mcp-smoke.txt", content: "written through mcp\nsecond line\n" },
})
console.log("WRITE:", JSON.stringify(write.content).slice(0, 300))

const read = await client.callTool({ name: "read", arguments: { path: "mcp-smoke.txt" } })
console.log("READ:", JSON.stringify(read.content).slice(0, 300))

await client.close()
console.log("SMOKE OK")
process.exit(0)
