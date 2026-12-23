// Plugin worker that manages the local Python Agent Bridge (`agent_bridge.cli`).
import { execFile, spawn, type ChildProcess } from 'node:child_process'
import { mkdirSync, readFileSync, unlinkSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import type { OrcaWorkerApi } from 'orca/worker'
import type { BridgeMode, BridgeStatus } from './protocol'

const CONFIG_KEY = 'bridge.config'
const DEFAULT_WORKSPACE = '/home/inkyank-01/practice-notes'
const DEFAULT_HOST = '127.0.0.1'
const DEFAULT_PORT = 8765
const DEFAULT_MODE: BridgeMode = 'allowlist'
const STATE_DIR_NAME = '.agent-bridge'
const SERVER_PID_FILE = 'server.pid'
const LOOP_PID_FILE = 'loop.pid'
const AUDIT_LOG_FILE = 'audit.jsonl'

export type SiteProfile = 'gemini' | 'chatgpt' | 'claude'

const SITE_PROFILES: Record<SiteProfile, { urlMatch: string; messageSelector: string; submitSelector: string }> = {
  gemini: {
    urlMatch: 'gemini.google.com',
    messageSelector: 'model-response',
    submitSelector: 'button[aria-label="Send message"]'
  },
  chatgpt: {
    urlMatch: 'chatgpt.com',
    messageSelector: "[data-message-author-role='assistant']",
    submitSelector: 'button[data-testid="send-button"]'
  },
  claude: {
    urlMatch: 'claude.ai',
    messageSelector: '.font-claude-message, [data-testid="chat-message-assistant"]',
    submitSelector: 'button[aria-label="Send message"], button[aria-label="Send Message"]'
  }
}

const SYSTEM_PROMPT = `You have access to a local tool runner connected to this chat.
When you need to inspect files, edit files, or run a command, output ONLY a fenced \`tool_call\` block containing valid JSON:

\`\`\`tool_call
{"tool": "<name>", "args": { ... }}
\`\`\`

Available tools:
- shell_exec: {"command": "string", "cwd": "optional relative path", "timeout_s": 15}
- file_read: {"path": "relative path"}
- file_write: {"path": "relative path", "content": "string"}
- file_patch: {"path": "relative path", "target": "exact string", "replacement": "string"}
- file_delete: {"path": "relative path"}
- file_list: {"path": "relative path (default '.')"}

Wait for the \`tool_result\` block before continuing. Do not include multiple \`tool_call\` blocks in one message.`

function readRecentAudit(workspace: string, limit = 12): Array<{
  ts: string
  source?: string
  tool?: string
  ok?: boolean
  error?: string | null
  event?: string
}> {
  try {
    const raw = readFileSync(join(workspace, STATE_DIR_NAME, AUDIT_LOG_FILE), 'utf8')
    const lines = raw.trim().split('\n').filter(Boolean)
    return lines
      .slice(-limit)
      .reverse()
      .map((line) => {
        try {
          const obj = JSON.parse(line) as Record<string, unknown>
          return {
            ts: typeof obj.ts === 'string' ? obj.ts : '',
            source: typeof obj.source === 'string' ? obj.source : undefined,
            tool: typeof obj.tool === 'string' ? obj.tool : undefined,
            ok: typeof obj.ok === 'boolean' ? obj.ok : undefined,
            error: typeof obj.error === 'string' ? obj.error : null,
            event: typeof obj.event === 'string' ? obj.event : undefined
          }
        } catch {
          return { ts: '', event: 'unparseable' }
        }
      })
  } catch {
    return []
  }
}

function pidPath(workspace: string, filename: string): string {
  return join(workspace, STATE_DIR_NAME, filename)
}

function writePid(workspace: string, filename: string, pid: number | undefined): void {
  if (!pid) return
  try {
    mkdirSync(join(workspace, STATE_DIR_NAME), { recursive: true })
    writeFileSync(pidPath(workspace, filename), String(pid), 'utf8')
  } catch {
    // Non-fatal: in-memory tracking still works.
  }
}

function removePid(workspace: string, filename: string): void {
  try {
    unlinkSync(pidPath(workspace, filename))
  } catch {
    // Ignore missing file.
  }
}

function killTrackedPid(workspace: string, filename: string): void {
  try {
    const raw = readFileSync(pidPath(workspace, filename), 'utf8').trim()
    const pid = Number.parseInt(raw, 10)
    if (Number.isFinite(pid) && pid > 0) {
      try {
        process.kill(pid, 'SIGTERM')
      } catch {
        // Process already exited.
      }
    }
  } catch {
    // No PID file.
  }
  removePid(workspace, filename)
}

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
  return value === 'allowlist' || value === 'confirm' || value === 'deny'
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
  if (serverProc && serverProc.exitCode === null) {
    serverProc.kill('SIGTERM')
  }
  serverProc = null
  if (workspace) {
    killTrackedPid(workspace, SERVER_PID_FILE)
  }
}

function stopLoopProcess(workspace?: string): void {
  if (loopProc && loopProc.exitCode === null) {
    loopProc.kill('SIGTERM')
  }
  loopProc = null
  if (workspace) {
    killTrackedPid(workspace, LOOP_PID_FILE)
  }
}

function findGeminiPageId(): Promise<string | null> {
  return new Promise((resolve) => {
    execFile('orca', ['tab', 'list', '--json'], { timeout: 10_000 }, (err, stdout) => {
      if (err) {
        resolve(null)
        return
      }
      try {
        const parsed = JSON.parse(stdout) as {
          result?: { tabs?: Array<{ browserPageId?: string; url?: string; active?: boolean }> }
        }
        const tabs = parsed.result?.tabs ?? []
        const gemini = tabs.find((t) => typeof t.url === 'string' && t.url.includes('gemini.google.com'))
        const fallback = tabs.find((t) => t.active) ?? tabs[0]
        resolve(gemini?.browserPageId ?? fallback?.browserPageId ?? null)
      } catch {
        resolve(null)
      }
    })
  })
}

function runToolCli(
  workspace: string,
  mode: BridgeMode,
  tool: string,
  args: Record<string, unknown>
): Promise<{ ok: boolean; output: string; error?: string }> {
  const payload = JSON.stringify({ tool, args })
  return new Promise((resolve) => {
    execFile(
      'python3',
      ['-m', 'agent_bridge.cli', 'run', '--workspace', workspace, '--mode', mode, payload],
      { cwd: workspace, timeout: 20_000, maxBuffer: 512 * 1024 },
      (err, stdout, stderr) => {
        if (err) {
          resolve({
            ok: false,
            output: stdout.trim(),
            error: (stderr || err.message).trim()
          })
          return
        }
        resolve({ ok: true, output: stdout.trim() })
      }
    )
  })
}

export default function activate(orca: OrcaWorkerApi): void {
  orca.panels.handle('bridge.status', async () => {
    const config = await loadConfig(orca)
    return buildStatus(config)
  })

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
      [
        '-m',
        'agent_bridge.cli',
        'serve',
        '--workspace',
        next.workspace,
        '--host',
        DEFAULT_HOST,
        '--port',
        String(next.port),
        '--mode',
        next.mode
      ],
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
      if (text) {
        lastError = text
        emitStatus(orca, next)
      }
    })
    child.on('exit', () => {
      if (serverProc === child) {
        serverProc = null
        removePid(next.workspace, SERVER_PID_FILE)
      }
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

    const pageId = input?.page?.trim() || (await findGeminiPageId())
    if (!pageId) {
      lastError = 'No open browser tab found. Open gemini.google.com in an Orca tab first.'
      return emitStatus(orca, next)
    }

    const child = spawn(
      'python3',
      [
        '-m',
        'agent_bridge.cli',
        'orca-loop',
        '--workspace',
        next.workspace,
        '--mode',
        next.mode,
        '--page',
        pageId,
        '--message-selector',
        profile.messageSelector,
        '--submit-selector',
        profile.submitSelector,
        '--transport',
        'local',
        '--max-steps',
        '50'
      ],
      { cwd: next.workspace, stdio: ['ignore', 'pipe', 'pipe'] }
    )
    loopProc = child
    writePid(next.workspace, LOOP_PID_FILE, child.pid)
    lastOutput = `Gemini loop attached to tab ${pageId}`

    child.stdout?.on('data', (chunk: Buffer) => {
      const text = chunk.toString().trim()
      if (text) {
        lastOutput = text
        emitStatus(orca, next)
      }
    })
    child.stderr?.on('data', (chunk: Buffer) => {
      const text = chunk.toString().trim()
      if (text) {
        lastError = text
        emitStatus(orca, next)
      }
    })
    child.on('exit', () => {
      if (loopProc === child) {
        loopProc = null
        removePid(next.workspace, LOOP_PID_FILE)
      }
      emitStatus(orca, next)
    })

    return emitStatus(orca, next)
  })

  orca.panels.handle('bridge.loop.stop', async () => {
    const config = await loadConfig(orca)
    stopLoopProcess(config.workspace)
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
