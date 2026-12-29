// The panel <-> worker contract, declared once: src/panel.tsx and src/worker.ts both read it.
export type BridgeMode = 'allowlist' | 'confirm' | 'deny' | 'full'

export interface PendingApproval {
  id: string
  command: string
  ts: string
}

export interface TabInfo {
  id: string
  title: string
  url: string
  active: boolean
}

export interface TerminalInfo {
  handle: string
  title: string
}

export interface AuditEntry {
  ts: string
  source?: string
  tool?: string
  ok?: boolean
  error?: string | null
  event?: string
}

export interface BridgeStatus {
  running: boolean
  loopRunning: boolean
  loopPid: number | null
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
    /** Current status of the local Agent Bridge server and Gemini loop. */
    'bridge.status': { output: BridgeStatus }
    /** Recent audit log entries from `.agent-bridge/audit.jsonl`. */
    'bridge.audit': { input?: { limit?: number }; output: { entries: AuditEntry[] } }
    /** Return the pasteable tool_call system prompt. */
    'bridge.prompt': { output: { prompt: string } }
    /** Start the local Agent Bridge server. */
    'bridge.start': {
      input: { workspace?: string; port?: number; mode?: BridgeMode; profile?: 'gemini' | 'chatgpt' | 'claude' }
      output: BridgeStatus
    }
    /** Stop the local Agent Bridge server. */
    'bridge.stop': { output: BridgeStatus }
    /** Start the Gemini browser loop (`agent_bridge.cli orca-loop`). */
    'bridge.loop.start': {
      input?: {
        workspace?: string
        mode?: BridgeMode
        page?: string
        terminal?: string
        maxSteps?: number
        resume?: boolean
        profile?: 'gemini' | 'chatgpt' | 'claude'
      }
      output: BridgeStatus
    }
    /** Stop the Gemini browser loop. */
    'bridge.loop.stop': { output: BridgeStatus }
    /** List open Orca browser tabs and terminals. */
    'bridge.targets.list': { output: { tabs: TabInfo[]; terminals: TerminalInfo[] } }
    /** Immediately stop loop and server processes. */
    'bridge.emergencyStop': { output: BridgeStatus }
    /** List pending interactive command approvals. */
    'bridge.approvals.list': { output: { approvals: PendingApproval[] } }
    /** Approve or deny a pending command approval. */
    'bridge.approvals.decide': {
      input: { id: string; decision: 'allow' | 'deny' | 'session' }
      output: { ok: boolean }
    }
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
    /** Posted to every open panel when pending approvals change. */
    'bridge.approvals': PendingApproval[]
  }
}
