// Pending approval queue and session-allowlist for `confirm` mode.
import type { ChildProcess } from 'node:child_process'
import type { OrcaWorkerApi } from 'orca/worker'
import type { PendingApproval } from './protocol'

const APPROVAL_PREFIX = '[agent-bridge] APPROVAL_REQUIRED: '

interface QueuedApproval extends PendingApproval {
  proc: ChildProcess
}

const pending = new Map<string, QueuedApproval>()
const sessionPrefixes = new Set<string>()
let seq = 0

function commandPrefix(command: string): string {
  const parts = command.trim().split(/\s+/).filter(Boolean)
  return parts.slice(0, Math.min(2, parts.length)).join(' ')
}

function publicList(): PendingApproval[] {
  return Array.from(pending.values()).map(({ id, command, ts }) => ({ id, command, ts }))
}

function broadcast(orca: OrcaWorkerApi): void {
  orca.panels.post('bridge.approvals', publicList())
}

export function clearApprovalsForProcess(orca: OrcaWorkerApi, proc: ChildProcess): void {
  let changed = false
  for (const [id, item] of pending.entries()) {
    if (item.proc === proc) {
      pending.delete(id)
      changed = true
    }
  }
  if (changed) broadcast(orca)
}

export function handleApprovalStdout(orca: OrcaWorkerApi, proc: ChildProcess, text: string): boolean {
  const idx = text.indexOf(APPROVAL_PREFIX)
  if (idx === -1) return false
  const line = text.slice(idx + APPROVAL_PREFIX.length).split('\n', 1)[0].trim()
  let command = line
  try {
    const parsed = JSON.parse(line) as { command?: unknown }
    if (typeof parsed.command === 'string') command = parsed.command
  } catch {
    // Keep raw text fallback.
  }

  const prefix = commandPrefix(command)
  if (prefix && sessionPrefixes.has(prefix)) {
    proc.stdin?.write('y\n')
    return true
  }

  seq += 1
  const id = `appr-${seq}`
  pending.set(id, { id, command, ts: new Date().toISOString(), proc })
  broadcast(orca)
  return true
}

export function registerApprovalHandlers(orca: OrcaWorkerApi): void {
  orca.panels.handle('bridge.approvals.list', async () => ({ approvals: publicList() }))
  orca.panels.handle('bridge.approvals.decide', async (input) => {
    const item = pending.get(input.id)
    if (!item) return { ok: false }
    pending.delete(input.id)
    if (input.decision === 'session') {
      const prefix = commandPrefix(item.command)
      if (prefix) sessionPrefixes.add(prefix)
      item.proc.stdin?.write('y\n')
    } else if (input.decision === 'allow') {
      item.proc.stdin?.write('y\n')
    } else {
      item.proc.stdin?.write('n\n')
    }
    broadcast(orca)
    return { ok: true }
  })
}
