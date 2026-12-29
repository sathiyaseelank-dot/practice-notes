// Plugin worker that manages the local Python Agent Bridge (`agent_bridge.cli`).
import { spawn, type ChildProcess } from 'node:child_process'
import type { OrcaWorkerApi } from 'orca/worker'
import { clearApprovalsForProcess, handleApprovalStdout, registerApprovalHandlers } from './approvals'
import { registerDiscoveryHandlers } from './discovery'
import type { BridgeMode, BridgeStatus } from './protocol'
import {
  findBrowserPageId,
  killTrackedPid,
  LOOP_PID_FILE,
  readRecentAudit,
  removePid,
  runToolCli,
  sendPromptToTab,
  SERVER_PID_FILE,
  SITE_PROFILES,
  START_PROMPT,
  SYSTEM_PROMPT,
  writePid,
  type SiteProfile
} from './worker-helpers'

const CONFIG_KEY = 'bridge.config'
const DEFAULT_WORKSPACE = '/home/inkyank-01/practice-notes'
const DEFAULT_HOST = '127.0.0.1'
const DEFAULT_PORT = 8765
const DEFAULT_MODE: BridgeMode = 'allowlist'

interface StoredConfig {
  workspace: string
  port: number
  mode: BridgeMode
}

let serverProc: ChildProcess | null = null
let loopProc: ChildProcess | null = null
let lastError: string | null = null
let lastOutput: string | null = null

function isBridgeMode(value: unknown): value is BridgeMode {
  return value === 'allowlist' || value === 'confirm' || value === 'deny' || value === 'full'
}

async function loadConfig(orca: OrcaWorkerApi): Promise<StoredConfig> {
  const raw = await orca.storage.get(CONFIG_KEY)
  if (raw && typeof raw === 'object') {
    const obj = raw as Record<string, unknown>
    return {
      workspace: typeof obj.workspace === 'string' && obj.workspace.trim() ? obj.workspace : DEFAULT_WORKSPACE,
      port: typeof obj.port === 'number' && Number.isFinite(obj.port) && obj.port > 0 ? obj.port : DEFAULT_PORT,
      mode: isBridgeMode(obj.mode) ? obj.mode : DEFAULT_MODE
    }
  }
  return { workspace: DEFAULT_WORKSPACE, port: DEFAULT_PORT, mode: DEFAULT_MODE }
}

async function saveConfig(orca: OrcaWorkerApi, config: StoredConfig): Promise<void> {
  await orca.storage.set(CONFIG_KEY, config)
}

function buildStatus(config: StoredConfig): BridgeStatus {
  return {
    running: serverProc !== null && serverProc.exitCode === null,
    loopRunning: loopProc !== null && loopProc.exitCode === null,
    loopPid: loopProc?.pid ?? null,
    host: DEFAULT_HOST,
    port: config.port,
    mode: config.mode,
    workspace: config.workspace,
    pid: serverProc?.pid ?? null,
    lastError,
    lastOutput
  }
}

function emitStatus(orca: OrcaWorkerApi, config: StoredConfig): BridgeStatus {
  const status = buildStatus(config)
  orca.panels.post('bridge.changed', status)
  return status
}

function stopProcess(workspace?: string): void {
  if (serverProc && serverProc.exitCode === null) serverProc.kill('SIGTERM')
  serverProc = null
  if (workspace) killTrackedPid(workspace, SERVER_PID_FILE)
}

function stopLoopProcess(workspace?: string): void {
  if (loopProc && loopProc.exitCode === null) loopProc.kill('SIGTERM')
  loopProc = null
  if (workspace) killTrackedPid(workspace, LOOP_PID_FILE)
}

export default function activate(orca: OrcaWorkerApi): void {
  registerApprovalHandlers(orca)
  registerDiscoveryHandlers(orca)
  orca.panels.handle('bridge.status', async () => buildStatus(await loadConfig(orca)))

  orca.panels.handle('bridge.audit', async (input) => {
    const config = await loadConfig(orca)
    const limit = typeof input?.limit === 'number' && input.limit > 0 ? Math.min(input.limit, 50) : 12
    return { entries: readRecentAudit(config.workspace, limit) }
  })

  orca.panels.handle('bridge.prompt', async () => ({ prompt: SYSTEM_PROMPT }))

  orca.panels.handle('bridge.start', async (input) => {
    const current = await loadConfig(orca)
    const next: StoredConfig = {
      workspace: input?.workspace?.trim() || current.workspace,
      port: typeof input?.port === 'number' && input.port > 0 ? input.port : current.port,
      mode: isBridgeMode(input?.mode) ? input.mode : current.mode
    }
    await saveConfig(orca, next)
    stopProcess(next.workspace)
    lastError = null
    lastOutput = null

    const child = spawn(
      'python3',
      ['-m', 'agent_bridge.cli', 'serve', '--workspace', next.workspace, '--host', DEFAULT_HOST, '--port', String(next.port), '--mode', next.mode],
      { cwd: next.workspace, stdio: ['ignore', 'pipe', 'pipe'] }
    )
    serverProc = child
    writePid(next.workspace, SERVER_PID_FILE, child.pid)

    child.stdout?.on('data', (chunk: Buffer) => {
      const text = chunk.toString().trim()
      if (text) {
        lastOutput = text
        emitStatus(orca, next)
      }
    })
    child.stderr?.on('data', (chunk: Buffer) => {
      const text = chunk.toString().trim()
      if (text) { lastError = text; emitStatus(orca, next) }
    })
    child.on('exit', () => {
      if (serverProc === child) { serverProc = null; removePid(next.workspace, SERVER_PID_FILE) }
      emitStatus(orca, next)
    })

    const profileKey: SiteProfile =
      input?.profile && input.profile in SITE_PROFILES ? input.profile : 'gemini'
    const profile = SITE_PROFILES[profileKey]
    // Fire-and-forget: send the short tool_call JSON intro prompt to the selected site tab.
    void findBrowserPageId(profile.urlMatch).then(async (pageId) => {
      if (!pageId) return
      const res = await sendPromptToTab(pageId, START_PROMPT, profile.submitSelector)
      lastOutput = res.ok ? `Sent tool prompt to ${profileKey} tab ${pageId}` : lastOutput
      lastError = res.ok ? lastError : `Failed to send prompt to ${profileKey}: ${res.error ?? 'unknown error'}`
      emitStatus(orca, next)
    })

    return emitStatus(orca, next)
  })

  orca.panels.handle('bridge.stop', async () => {
    const config = await loadConfig(orca)
    stopProcess(config.workspace)
    return emitStatus(orca, config)
  })

  orca.panels.handle('bridge.loop.start', async (input) => {
    const current = await loadConfig(orca)
    const next: StoredConfig = {
      workspace: input?.workspace?.trim() || current.workspace,
      port: current.port,
      mode: isBridgeMode(input?.mode) ? input.mode : current.mode
    }
    await saveConfig(orca, next)
    stopLoopProcess(next.workspace)
    lastError = null

    const profileKey: SiteProfile =
      input?.profile && input.profile in SITE_PROFILES ? input.profile : 'gemini'
    const profile = SITE_PROFILES[profileKey]
    const pageId = input?.page?.trim() || (await findBrowserPageId(profile.urlMatch))
    if (!pageId) {
      lastError = `No open browser tab found. Open ${profile.urlMatch} in an Orca tab first.`
      return emitStatus(orca, next)
    }

    const maxSteps = typeof input?.maxSteps === 'number' && input.maxSteps > 0 ? Math.floor(input.maxSteps) : 50
    const args = [
      '-m', 'agent_bridge.cli', 'orca-loop',
      '--workspace', next.workspace, '--mode', next.mode, '--page', pageId,
      '--message-selector', profile.messageSelector, '--submit-selector', profile.submitSelector,
      '--transport', 'auto', '--max-steps', String(maxSteps)
    ]
    if (input?.terminal?.trim()) args.push('--terminal', input.terminal.trim())
    if (input?.resume) args.push('--resume')
    const child = spawn('python3', args, { cwd: next.workspace, stdio: ['pipe', 'pipe', 'pipe'] })
    loopProc = child
    writePid(next.workspace, LOOP_PID_FILE, child.pid)
    lastOutput = `${profileKey} loop attached to tab ${pageId}`

    child.stdout?.on('data', (chunk: Buffer) => {
      const text = chunk.toString().trim()
      if (!text) return
      handleApprovalStdout(orca, child, text)
      lastOutput = text
      emitStatus(orca, next)
    })
    child.stderr?.on('data', (chunk: Buffer) => {
      const text = chunk.toString().trim()
      if (text) { lastError = text; emitStatus(orca, next) }
    })
    child.on('exit', () => {
      clearApprovalsForProcess(orca, child)
      if (loopProc === child) { loopProc = null; removePid(next.workspace, LOOP_PID_FILE) }
      emitStatus(orca, next)
    })

    return emitStatus(orca, next)
  })

  orca.panels.handle('bridge.loop.stop', async () => {
    const config = await loadConfig(orca)
    stopLoopProcess(config.workspace)
    return emitStatus(orca, config)
  })
  orca.panels.handle('bridge.emergencyStop', async () => {
    const config = await loadConfig(orca)
    stopLoopProcess(config.workspace)
    stopProcess(config.workspace)
    lastOutput = 'Emergency stop triggered'
    return emitStatus(orca, config)
  })

  orca.panels.handle('bridge.run', async (input) => {
    const config = await loadConfig(orca)
    const workspace = input?.workspace?.trim() || config.workspace
    const mode = isBridgeMode(input?.mode) ? input.mode : config.mode
    const result = await runToolCli(workspace, mode, input.tool, input.args ?? {})
    if (result.ok) {
      lastOutput = result.output
      lastError = null
    } else {
      lastError = result.error ?? 'Tool execution failed'
    }
    emitStatus(orca, config)
    return result
  })
}
