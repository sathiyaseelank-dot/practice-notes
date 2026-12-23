// The panel <-> worker contract, declared once: src/panel.tsx and src/worker.ts both read it.
export type BridgeMode = 'allowlist' | 'confirm' | 'deny'

export interface BridgeStatus {
  running: boolean
  host: string
  port: number
  mode: BridgeMode
  workspace: string
  pid: number | null
  lastError: string | null
  lastOutput: string | null
}

declare module 'orca' {
  interface PluginRequests {
    /** Current status of the local Agent Bridge server. */
    'bridge.status': { output: BridgeStatus }
    /** Start the local Agent Bridge server. */
    'bridge.start': {
      input: { workspace?: string; port?: number; mode?: BridgeMode }
      output: BridgeStatus
    }
    /** Stop the local Agent Bridge server. */
    'bridge.stop': { output: BridgeStatus }
    /** Run a single tool call via `python3 -m agent_bridge.cli run`. */
    'bridge.run': {
      input: {
        workspace?: string
        mode?: BridgeMode
        tool: string
        args?: Record<string, unknown>
      }
      output: { ok: boolean; output: string; error?: string }
    }
  }
  interface PluginPanelEvents {
    /** Posted to every open panel when bridge status changes. */
    'bridge.changed': BridgeStatus
  }
}
