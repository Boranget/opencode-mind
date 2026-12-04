import { Config } from "@opencode/core/config"
import { AppNodeBuilder } from "@opencode/core/effect/app-node-builder"
import { Environment } from "@opencode/core/environment/index"
import { FileAccess } from "@opencode/core/file-access"
import { FileMutation } from "@opencode/core/file-mutation"
import { FileWrite } from "@opencode/core/file-write"
import { Flag } from "@opencode/core/flag"
import { InstructionDiscovery } from "@opencode/core/instruction-discovery"
import { Location } from "@opencode/core/location"
import { Permission } from "@opencode/core/permission"
import { Ripgrep } from "@opencode/core/ripgrep"
import { AbsolutePath } from "@opencode/core/schema"
import { SessionInstructions } from "@opencode/core/session/instructions"
import { Skill } from "@opencode/core/skill"
import { Tool } from "@opencode/core/tool"
import { EditTool } from "@opencode/core/tool/plugin/edit"
import { GlobTool } from "@opencode/core/tool/plugin/glob"
import { GrepTool } from "@opencode/core/tool/plugin/grep"
import { ReadTool } from "@opencode/core/tool/plugin/read"
import { WriteTool } from "@opencode/core/tool/plugin/write"
import { ReadToolFileSystem } from "@opencode/core/tool/read-filesystem"
import { FSUtil } from "@opencode/util/fs-util"
import { LayerNode } from "@opencode/util/effect/layer-node"
import { Effect } from "effect"
import { host } from "./host"
import { allowAll } from "./permission"

export * as Toolkit from "./toolkit.js"

export type Definitions = Tool.Snapshot["definitions"]
export type Execute = Tool.Snapshot["execute"]

export interface Options {
  /** Absolute directory every relative tool path resolves against. */
  readonly directory: string
  /** Tool names exposed to MCP clients. Defaults to the read/write pair. */
  readonly tools?: ReadonlyArray<string>
}

interface Plugin {
  readonly id: string
  readonly effect: (context: any) => Effect.Effect<void, any, any>
}

const plugins: ReadonlyArray<Plugin> = [ReadTool.Plugin, WriteTool.Plugin, EditTool.Plugin, GlobTool.Plugin, GrepTool.Plugin]

export const defaultTools = ["read", "write", "edit", "glob", "grep"] as const

/**
 * Builds the Effect layer that hosts opencode's location-scoped tool services
 * against a single fixed working directory.
 */
export const layer = (directory: string) => {
  const ref = Location.Ref.make({ directory: AbsolutePath.make(directory) })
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
  return AppNodeBuilder.build(root, [Location.node.replace(bound), Permission.node.replace(allowAll)])
}

const register = (tools: Tool.Interface, plugin: Plugin) =>
  Effect.gen(function* () {
    const context = host({
      session: { hook: () => Effect.succeed({ dispose: Effect.void }) } as any,
      tool: {
        transform: tools.transform,
        reload: tools.reload,
        list: tools.list,
        hook: () => Effect.die("tool hooks are not available in the MCP bridge"),
      },
    })
    yield* plugin.effect(context)
  })

export interface Bundle {
  readonly definitions: Definitions
  readonly execute: Execute
}

/** Acquires the tool registry and returns the definitions plus the local execution entry point. */
export const build = (options: Options) =>
  Effect.gen(function* () {
    const tools = yield* Tool.Service
    yield* Effect.forEach(plugins, (plugin) => register(tools, plugin))
    const snapshot = yield* tools.snapshot()
    const names = options.tools ?? defaultTools
    return {
      definitions: snapshot.definitions.filter((definition) => names.includes(definition.name)),
      execute: snapshot.execute,
    } satisfies Bundle
  })
