import { execFile } from 'node:child_process'
import { mkdirSync, readFileSync, unlinkSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import type { AuditEntry, BridgeMode } from './protocol'

export const STATE_DIR_NAME = '.agent-bridge'
export const SERVER_PID_FILE = 'server.pid'
export const LOOP_PID_FILE = 'loop.pid'
export const AUDIT_LOG_FILE = 'audit.jsonl'

export type SiteProfile = 'gemini' | 'chatgpt' | 'claude'

export const SITE_PROFILES: Record<
  SiteProfile,
  { urlMatch: string; messageSelector: string; submitSelector: string }
> = {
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

export const SYSTEM_PROMPT = `You have access to a local tool runner connected to this chat.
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

function pidPath(workspace: string, filename: string): string {
  return join(workspace, STATE_DIR_NAME, filename)
}

export function writePid(workspace: string, filename: string, pid: number | undefined): void {
  if (!pid) return
  try {
    mkdirSync(join(workspace, STATE_DIR_NAME), { recursive: true })
    writeFileSync(pidPath(workspace, filename), String(pid), 'utf8')
  } catch {
    // Non-fatal: in-memory tracking still works.
  }
}

export function removePid(workspace: string, filename: string): void {
  try {
    unlinkSync(pidPath(workspace, filename))
  } catch {
    // Ignore missing file.
  }
}

export function killTrackedPid(workspace: string, filename: string): void {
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

export function readRecentAudit(workspace: string, limit = 12): AuditEntry[] {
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

export function findBrowserPageId(urlMatch: string): Promise<string | null> {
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
        const preferred = tabs.find((t) => typeof t.url === 'string' && t.url.includes(urlMatch))
        const fallback = tabs.find((t) => t.active) ?? tabs[0]
        resolve(preferred?.browserPageId ?? fallback?.browserPageId ?? null)
      } catch {
        resolve(null)
      }
    })
  })
}

export function runToolCli(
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
