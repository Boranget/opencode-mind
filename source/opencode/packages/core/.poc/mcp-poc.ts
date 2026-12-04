import { AppNodeBuilder } from "@opencode/core/effect/app-node-builder"
import { Config } from "@opencode/core/config"
import { Environment } from "@opencode/core/environment/index"
import { FileAccess } from "@opencode/core/file-access"
import { FileMutation } from "@opencode/core/file-mutation"
import { FileWrite } from "@opencode/core/file-write"
import { Ripgrep } from "@opencode/core/ripgrep"
import { Flag } from "@opencode/core/flag"
import { InstructionDiscovery } from "@opencode/core/instruction-discovery"
import { Location } from "@opencode/core/location"
import { Permission } from "@opencode/core/permission"
import { SessionInstructions } from "@opencode/core/session/instructions"
import { Skill } from "@opencode/core/skill"
import { Tool } from "@opencode/core/tool"
import { ReadToolFileSystem } from "@opencode/core/tool/read-filesystem"
import { EditTool } from "@opencode/core/tool/plugin/edit"
import { GlobTool } from "@opencode/core/tool/plugin/glob"
import { GrepTool } from "@opencode/core/tool/plugin/grep"
import { ReadTool } from "@opencode/core/tool/plugin/read"
import { WriteTool } from "@opencode/core/tool/plugin/write"
import { AbsolutePath } from "@opencode/core/schema"
import { Agent } from "@opencode/schema/agent"
import { Session } from "@opencode/schema/session"
import { SessionMessage } from "@opencode/schema/session-message"
import { FSUtil } from "@opencode/util/fs-util"
import { LayerNode } from "@opencode/util/effect/layer-node"
import { Effect, Schema } from "effect"
import { host } from "../test/plugin/host"

const target = process.env.POC_DIR ?? "D:\\boraget\\opencode\\opencode-dev"
const ref = Location.Ref.make({ directory: AbsolutePath.make(target) })
const bound = Location.boundNode(ref)

const root = LayerNode.group([
  Tool.node,
  ReadToolFileSystem.node,
  FileAccess.node,
  FileMutation.node,
  FileWrite.node,
  Ripgrep.node,
  SessionInstructions.node,
  InstructionDiscovery.node,
  Skill.node,
  Config.node,
  Flag.node,
  Permission.node,
  FSUtil.node,
  Environment.node,
  bound,
])

const layer = AppNodeBuilder.build(root, [Location.node.replace(bound)])

const program = Effect.gen(function* () {
  const tools = yield* Tool.Service
  const register = (plugin: { readonly id: string; readonly effect: any }) =>
    Effect.gen(function* () {
      const context = host({
        session: { hook: () => Effect.succeed({ dispose: Effect.void }) } as any,
        tool: {
          transform: tools.transform,
          reload: tools.reload,
          list: tools.list,
          hook: () => Effect.die("no tool hooks in poc"),
        },
      })
      yield* plugin.effect(context)
    })

  yield* register(ReadTool.Plugin)
  yield* register(WriteTool.Plugin)
  yield* register(EditTool.Plugin)
  yield* register(GlobTool.Plugin)
  yield* register(GrepTool.Plugin)

  const snapshot = yield* tools.snapshot()
  console.log("DEFINITIONS:", snapshot.definitions.map((item) => item.name).join(", "))
})

const main = Effect.gen(function* () {
  yield* program.pipe(Effect.provide(layer), Effect.scoped)
})

Effect.runPromiseExit(main).then((exit) => {
  if (exit._tag === "Success") {
    console.log("POC OK")
    process.exit(0)
  }
  const text = JSON.stringify(exit.cause, null, 2) + "\n\n" + String(exit.cause)
  Bun.write(".poc/poc.err.txt", text).then(() => process.exit(1))
})
