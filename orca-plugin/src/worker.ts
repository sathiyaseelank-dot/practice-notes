// Plugin worker that manages the local Python Agent Bridge (`agent_bridge.cli`).
import { execFile, spawn, type ChildProcess } from 'node:child_process'
import type { OrcaWorkerApi } from 'orca/worker'
import type { BridgeMode, BridgeStatus } from './protocol'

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

function stopProcess(): void {
  if (serverProc && serverProc.exitCode === null) {
    serverProc.kill('SIGTERM')
  }
  serverProc = null
}

function stopLoopProcess(): void {
  if (loopProc && loopProc.exitCode === null) {
    loopProc.kill('SIGTERM')
  }
  loopProc = null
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

  orca.panels.handle('bridge.start', async (input) => {
    const current = await loadConfig(orca)
    const next: StoredConfig = {
      workspace: input?.workspace?.trim() || current.workspace,
      port: typeof input?.port === 'number' && input.port > 0 ? input.port : current.port,
      mode: isBridgeMode(input?.mode) ? input.mode : current.mode
    }
    await saveConfig(orca, next)

    stopProcess()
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
      }
      emitStatus(orca, next)
    })

    return emitStatus(orca, next)
  })

  orca.panels.handle('bridge.stop', async () => {
    const config = await loadConfig(orca)
    stopProcess()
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

    stopLoopProcess()
    lastError = null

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
        '--submit-selector',
        'button[aria-label="Send message"]',
        '--transport',
        'local',
        '--max-steps',
        '50'
      ],
      { cwd: next.workspace, stdio: ['ignore', 'pipe', 'pipe'] }
    )
    loopProc = child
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
      }
      emitStatus(orca, next)
    })

    return emitStatus(orca, next)
  })

  orca.panels.handle('bridge.loop.stop', async () => {
    const config = await loadConfig(orca)
    stopLoopProcess()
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
