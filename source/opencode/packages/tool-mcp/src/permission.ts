import { Permission } from "@opencode/core/permission"
import { Effect, Layer } from "effect"

/**
 * The MCP bridge runs headless: there is no UI to answer an interactive
 * permission prompt, so every request the wrapped tools make is approved
 * automatically. Callers are expected to point the bridge at a directory they
 * are willing to expose and to gate access at the MCP client side.
 */
export const allowAll = Layer.mock(Permission.Service, {
  close: Effect.void,
  nested: () => Effect.void,
  assert: () => Effect.void,
  hook: () => Effect.die("permission hooks are not available in the MCP bridge"),
  list: () => Effect.succeed([] as any),
  get: () => Effect.succeed(undefined as any),
  reply: () => Effect.void,
} as any)
