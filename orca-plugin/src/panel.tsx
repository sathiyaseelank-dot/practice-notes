// No build step: Orca strips the types and compiles the JSX when the panel loads.
import {
  atom,
  Badge,
  Button,
  Heading,
  plugin,
  read,
  Row,
  set,
  Stack,
  Text,
  type PanelContext
} from 'orca'
import { ApprovalList } from './panel-approvals'
import type { AuditEntry, BridgeMode, BridgeStatus, PendingApproval } from './protocol'

type SiteProfile = 'gemini' | 'chatgpt' | 'claude'

const status = atom<BridgeStatus | null>(null)
const busy = atom(false)
const toolResult = atom<string | null>(null)
const auditEntries = atom<AuditEntry[]>([])
const approvals = atom<PendingApproval[]>([])
const siteProfile = atom<SiteProfile>('siteProfile', 'gemini', { persist: 'plugin' })

function applyStatus(next: BridgeStatus): void {
  set(status, next)
}

async function refreshAudit(): Promise<void> {
  const res = await plugin.request('bridge.audit', { limit: 8 })
  set(auditEntries, res.entries)
}

async function startServer(): Promise<void> {
  set(busy, true)
  try {
    const current = read(status)
    const next = await plugin.request('bridge.start', {
      workspace: current?.workspace,
      port: current?.port,
      mode: current?.mode,
      profile: read(siteProfile)
    })
    applyStatus(next)
  } finally {
    set(busy, false)
  }
}

async function stopServer(): Promise<void> {
  set(busy, true)
  try {
    const next = await plugin.request('bridge.stop')
    applyStatus(next)
  } finally {
    set(busy, false)
  }
}

async function startLoop(): Promise<void> {
  set(busy, true)
  try {
    const current = read(status)
    const next = await plugin.request('bridge.loop.start', {
      workspace: current?.workspace,
      mode: current?.mode,
      profile: read(siteProfile)
    })
    applyStatus(next)
  } finally {
    set(busy, false)
  }
}

async function stopLoop(): Promise<void> {
  set(busy, true)
  try {
    const next = await plugin.request('bridge.loop.stop')
    applyStatus(next)
  } finally {
    set(busy, false)
  }
}

async function listFiles(): Promise<void> {
  set(busy, true)
  try {
    const res = await plugin.request('bridge.run', {
      tool: 'file_list',
      args: { path: '.' }
    })
    set(toolResult, res.ok ? res.output : `Error: ${res.error ?? 'unknown error'}`)
    await refreshAudit()
  } finally {
    set(busy, false)
  }
}

async function showPrompt(): Promise<void> {
  const res = await plugin.request('bridge.prompt')
  set(toolResult, res.prompt)
}

async function cycleMode(): Promise<void> {
  const current = read(status)
  if (!current) return
  const order: BridgeMode[] = ['allowlist', 'confirm', 'deny', 'full']
  const nextMode = order[(order.indexOf(current.mode) + 1) % order.length]
  if (current.running) {
    const next = await plugin.request('bridge.start', {
      workspace: current.workspace,
      port: current.port,
      mode: nextMode
    })
    applyStatus(next)
  } else {
    set(status, { ...current, mode: nextMode })
  }
}

function cycleProfile(): void {
  const order: SiteProfile[] = ['gemini', 'chatgpt', 'claude']
  const current = read(siteProfile)
  set(siteProfile, order[(order.indexOf(current) + 1) % order.length])
}

export function setup(ctx: PanelContext): void {
  ctx.subscriptions.push(
    plugin.on('bridge.changed', (next) => {
      applyStatus(next)
      void refreshAudit()
    }),
    plugin.on('bridge.approvals', (next) => set(approvals, next))
  )
  void plugin.request('bridge.status').then(applyStatus)
  void plugin.request('bridge.approvals.list').then((res) => set(approvals, res.approvals))
  void refreshAudit()
}

export default function Panel() {
  const s = read(status)
  const isBusy = read(busy)
  const output = read(toolResult)
  const entries = read(auditEntries)
  const profile = read(siteProfile)

  return (
    <Stack gap="md">
      <Row justify="between">
        <Heading>Agent Bridge</Heading>
        <Badge tone={s?.running ? 'success' : 'neutral'}>
          {s === null ? '…' : s.running ? 'Running' : 'Stopped'}
        </Badge>
      </Row>

      <Stack gap="xs">
        <Text size="xs" muted>
          Endpoint: {s ? `http://${s.host}:${s.port}` : '-'}
        </Text>
        <Text size="xs" muted>
          Mode: {s?.mode ?? '-'} · Site: {profile}
        </Text>
        <Text size="xs" muted>
          Workspace: {s?.workspace ?? '-'}
        </Text>
      </Stack>

      <Row gap="xs">
        {s?.running ? (
          <Button variant="ghost" disabled={isBusy} onPress={stopServer}>
            Stop Server
          </Button>
        ) : (
          <Button disabled={isBusy || s === null} onPress={startServer}>
            Start Server
          </Button>
        )}
        {s?.loopRunning ? (
          <Button variant="ghost" disabled={isBusy} onPress={stopLoop}>
            Stop Loop
          </Button>
        ) : (
          <Button disabled={isBusy || s === null} onPress={startLoop}>
            Start Loop
          </Button>
        )}
      </Row>

      <Row gap="xs">
        <Button variant="ghost" disabled={isBusy || s === null} onPress={cycleMode}>
          Mode: {s?.mode ?? '-'}
        </Button>
        <Button variant="ghost" disabled={isBusy} onPress={cycleProfile}>
          Site: {profile}
        </Button>
      </Row>

      <Row gap="xs">
        <Button variant="ghost" disabled={isBusy} onPress={listFiles}>
          List Files
        </Button>
        <Button variant="ghost" disabled={isBusy} onPress={showPrompt}>
          System Prompt
        </Button>
        <Button variant="ghost" disabled={isBusy} onPress={() => void refreshAudit()}>
          Refresh Log
        </Button>
      </Row>

      <ApprovalList items={read(approvals)} />

      {s?.lastError ? (
        <Text size="xs" tone="danger">
          {s.lastError}
        </Text>
      ) : null}

      {output ? (
        <Text size="xs" mono>
          {output}
        </Text>
      ) : s?.lastOutput ? (
        <Text size="xs" muted mono>
          {s.lastOutput}
        </Text>
      ) : null}

      {entries.length > 0 ? (
        <Stack gap="xs">
          <Text size="xs" muted>
            Recent audit log ({entries.length}):
          </Text>
          {entries.map((entry, idx) => (
            <Text key={`${entry.ts}-${idx}`} size="xs" mono muted>
              {entry.tool ?? entry.event ?? 'event'} · {entry.ok === false ? 'ERR' : 'OK'} · {entry.source ?? '-'}
            </Text>
          ))}
        </Stack>
      ) : null}
    </Stack>
  )
}
