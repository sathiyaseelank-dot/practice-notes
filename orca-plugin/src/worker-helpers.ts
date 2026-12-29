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
    messageSelector: "[data-message-author-role='assistant'], [data-chatgpt-assistant-response]",
    submitSelector: 'button[data-testid="send-button"], button[aria-label="Send"], form button[type="submit"]'
  },
  claude: {
    urlMatch: 'claude.ai',
    messageSelector: '.font-claude-message, [data-testid="chat-message-assistant"]',
    submitSelector: 'button[aria-label="Send message"], button[aria-label="Send Message"]'
  }
}

export const START_PROMPT = `You are collaborating with a user whose local client intercepts a single JSON block in your reply when you want to run a tool on their machine, executes it locally, and returns a \`tool_result\` block in the next message.

When you want to call a tool, output a JSON block using this schema:
\`\`\`json
{
  "tool": "<tool_name>",
  "args": { ... }
}
\`\`\`

Available tools:
- shell_exec: {"command": "string", "cwd": ".", "timeout_s": 15}
- file_read: {"path": "relative/path", "start_line": 1, "end_line": 120}
- file_write / file_patch / file_delete / file_list / file_mkdir / file_move
- file_search: {"pattern": "regex", "path": ".", "glob": "*.py"} | file_find: {"pattern": "**/*.py"}
- git_info: {"action": "status|diff|log"} | run_tests: {"runner": "unittest|pytest|cargo|npm"}
- http_fetch: {"url": "http://127.0.0.1:..."} | batch_exec: {"calls": [{"tool": "...", "args": {}}]}

Important rules for this loop:
- Do not emit tool_call fences or tool_result blocks yourself—use a standard json block with "tool" and "args".
- After emitting a tool call JSON block, wait for the user's next turn containing the tool_result before acting on the result.
- If a tool_result comes back with "error_type": "permission_denied" ("Denied by user"), do not keep retrying the same command blindly—check paths, list files, or ask/explain how to proceed.

Start by listing the workspace root with file_list on ".".`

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
        const matches = (t: { url?: string }) => typeof t.url === 'string' && t.url.includes(urlMatch)
        const activeMatch = tabs.find((t) => t.active && matches(t))
        const preferred = activeMatch ?? tabs.find(matches)
        const fallback = tabs.find((t) => t.active) ?? tabs[0]
        resolve(preferred?.browserPageId ?? fallback?.browserPageId ?? null)
      } catch {
        resolve(null)
      }
    })
  })
}

export function sendPromptToTab(
  pageId: string,
  prompt: string,
  submitSelector?: string
): Promise<{ ok: boolean; error?: string }> {
  const inputSelector = "[data-agent-bridge-input='1']"
  const evalQuiet = (expr: string): Promise<void> =>
    new Promise((resolve) => {
      execFile('orca', ['eval', '--expression', expr, '--page', pageId, '--json'], { timeout: 10_000 }, () => resolve())
    })
  const tagVisibleInput = () =>
    evalQuiet(
      "(() => { document.querySelectorAll('[data-agent-bridge-input]').forEach(e => e.removeAttribute('data-agent-bridge-input')); const c = Array.from(document.querySelectorAll(\"div[role='textbox'][contenteditable='true'], textarea\")).filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; }); const t = c[c.length - 1]; if (t) t.setAttribute('data-agent-bridge-input', '1'); return Boolean(t); })()"
    )
  const dismissNotNow = () =>
    evalQuiet(
      "(() => { const b = Array.from(document.querySelectorAll('button')).find(x => !x.disabled && /^not\\s+now$/i.test((x.innerText || x.textContent || '').trim())); if (b) { b.click(); return true; } return false; })()"
    )

  return dismissNotNow().then(tagVisibleInput).then(
    () =>
      new Promise((resolve) => {
        const fillProc = execFile(
          'orca',
          ['fill', '--selector', inputSelector, '--value-stdin', '--page', pageId],
          { timeout: 15_000 },
          (err, _stdout, stderr) => {
            if (err) {
              resolve({ ok: false, error: (stderr || err.message).trim() })
              return
            }
            const pressEnter = () => {
              execFile('orca', ['focus', '--selector', inputSelector, '--page', pageId], { timeout: 10_000 }, () => {
                execFile('orca', ['keypress', '--key', 'Enter', '--page', pageId], { timeout: 10_000 }, (kErr, _s, kStderr) => {
                  void dismissNotNow().finally(() => {
                    if (kErr) resolve({ ok: false, error: (kStderr || kErr.message).trim() })
                    else resolve({ ok: true })
                  })
                })
              })
            }
            if (!submitSelector) {
              pressEnter()
              return
            }
            execFile('orca', ['click', '--selector', submitSelector, '--page', pageId], { timeout: 10_000 }, (cErr) => {
              if (cErr) {
                pressEnter()
                return
              }
              void dismissNotNow().finally(() => resolve({ ok: true }))
            })
          }
        )
        fillProc.stdin?.end(prompt)
      })
  )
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
