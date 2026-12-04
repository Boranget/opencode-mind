#!/usr/bin/env bun
import { Agent } from "@opencode/schema/agent"
import { Session } from "@opencode/schema/session"
import { SessionMessage } from "@opencode/schema/session-message"
import { Effect, Exit } from "effect"
import { serve } from "./server"
import { build, layer, type Bundle } from "./toolkit"

// stdout is the JSON-RPC channel. Anything that is not a JSON-RPC frame must be
// diverted to stderr, otherwise log noise corrupts the MCP protocol stream.
const stdoutWrite = process.stdout.write.bind(process.stdout)
process.stdout.write = ((chunk: any, encoding?: any, callback?: any) => {
  const text = typeof chunk === "string" ? chunk : Buffer.from(chunk).toString("utf8")
  if (!text.includes('"jsonrpc"')) {
    process.stderr.write(text)
    const done = typeof encoding === "function" ? encoding : callback
    if (typeof done === "function") done()
    return true
  }
  return stdoutWrite(chunk, encoding, callback)
}) as typeof process.stdout.write
const stderrWrite = process.stderr.write.bind(process.stderr)
for (const method of ["log", "info", "debug", "trace", "warn"] as const) {
  console[method] = (...args: any[]) => {
    stderrWrite(
      args
        .map((item) => (typeof item === "string" ? item : item instanceof Error ? item.stack ?? item.message : JSON.stringify(item)))
        .join(" ") + "\n",
    )
  }
}

const directory = process.env.OPENCODE_TOOL_MCP_DIR ?? process.argv[2] ?? process.cwd()
const names = (process.env.OPENCODE_TOOL_MCP_TOOLS ?? "read,write")
  .split(",")
  .map((item) => item.trim())
  .filter((item) => item.length > 0)

const sessionID = Session.ID.make("ses_mcp_bridge")
const agent = Agent.ID.make("build")
const messageID = SessionMessage.ID.make("msg_mcp_bridge")

// The layer holds scoped resources (config watcher, database pool), so the
// program never completes: it resolves the bundle once and then parks.
const bundle = await new Promise<Bundle>((resolve, reject) => {
  Effect.runPromise(
    Effect.gen(function* () {
      const value = yield* build({ directory, tools: names })
      resolve(value)
      yield* Effect.never
    }).pipe(Effect.provide(layer(directory)), Effect.scoped),
  ).catch(reject)
})

console.error(
  `[opencode-tool-mcp] directory=${directory} tools=${bundle.definitions.map((item) => item.name).join(",")}`,
)

await serve({
  definitions: bundle.definitions,
  call: async ({ id, name, arguments: input }) => {
    const exit = await Effect.runPromiseExit(
      bundle.execute({
        sessionID,
        agent,
        messageID,
        call: { id, name, input: (input ?? {}) as any } as any,
      }),
    )
    if (Exit.isSuccess(exit)) {
      const content = exit.value.content.map((block: any) =>
        block.type === "text"
          ? { type: "text" as const, text: typeof block.text === "string" ? block.text : String(block.text) }
          : {
              type: "text" as const,
              text: `[${block.mime ?? "application/octet-stream"}] ${block.name ?? block.uri ?? ""}`,
            },
      )
      return { content: content.length > 0 ? content : [{ type: "text" as const, text: "" }] }
    }
    const reason = (exit.cause as any)?.reasons?.[0]
    const message = reason?.error?.message ?? reason?.defect?.message ?? String(exit.cause)
    return {
      content: [{ type: "text" as const, text: `Tool ${name} failed: ${message}` }],
      isError: true,
    }
  },
})
