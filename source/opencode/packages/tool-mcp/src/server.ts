import type { Definitions } from "./toolkit.js"
import { Server } from "@modelcontextprotocol/server"
import { StdioServerTransport } from "@modelcontextprotocol/server/stdio"

type Content = { readonly type: "text"; readonly text: string } | { readonly type: "image"; readonly data: string; readonly mimeType: string }

export interface CallResult {
  readonly content: ReadonlyArray<Content>
  readonly isError?: boolean
}

export interface Bridge {
  readonly name?: string
  readonly version?: string
  readonly definitions: Definitions
  readonly call: (input: { readonly id: string; readonly name: string; readonly arguments: unknown }) => Promise<CallResult>
}

/** Maps one opencode tool content block onto an MCP content block. */
const toContent = (block: { readonly type: string; readonly text?: string; readonly uri?: string; readonly mime?: string; readonly name?: string }): Content => {
  if (block.type === "text") return { type: "text", text: block.text ?? "" }
  return { type: "text", text: `[${block.mime ?? "application/octet-stream"}] ${block.name ?? block.uri ?? ""}` }
}

/** Creates the MCP server instance with tools/list and tools/call wired to the opencode registry. */
export const create = (bridge: Bridge) => {
  const server = new Server(
    { name: bridge.name ?? "opencode-tools", version: bridge.version ?? "0.1.0" },
    { capabilities: { tools: {} } },
  )

  server.setRequestHandler("tools/list", async () => ({
    tools: bridge.definitions.map((definition) => ({
      name: definition.name,
      description: definition.description ?? definition.name,
      inputSchema: (definition as { inputSchema?: unknown }).inputSchema ?? { type: "object", properties: {} },
    })),
  }))

  server.setRequestHandler("tools/call", async (request: any) => {
    const name = request?.params?.name
    const args = request?.params?.arguments ?? {}
    const result = await bridge.call({ id: `mcp_${name}_${Date.now().toString(36)}`, name, arguments: args })
    return result
  })

  return server
}

/** Serves the bridge over stdio, blocking until the transport closes. */
export const serve = async (bridge: Bridge) => {
  const server = create(bridge)
  const transport = new StdioServerTransport()
  await server.connect(transport)
  return server
}

export { toContent }
