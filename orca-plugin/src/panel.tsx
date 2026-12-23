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
import type { BridgeMode, BridgeStatus } from './protocol'

const status = atom<BridgeStatus | null>(null)
const busy = atom(false)
const toolResult = atom<string | null>(null)

function applyStatus(next: BridgeStatus): void {
  set(status, next)
}

async function startServer(): Promise<void> {
  set(busy, true)
  try {
    const current = read(status)
    const next = await plugin.request('bridge.start', {
      workspace: current?.workspace,
      port: current?.port,
      mode: current?.mode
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
      mode: current?.mode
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
  } finally {
    set(busy, false)
  }
}

async function cycleMode(): Promise<void> {
  const current = read(status)
  if (!current) return
  const order: BridgeMode[] = ['allowlist', 'confirm', 'deny']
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

export function setup(ctx: PanelContext): void {
  ctx.subscriptions.push(plugin.on('bridge.changed', applyStatus))
  void plugin.request('bridge.status').then(applyStatus)
}

export default function Panel() {
  const s = read(status)
  const isBusy = read(busy)
  const output = read(toolResult)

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
          Mode: {s?.mode ?? '-'}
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
            Stop Gemini Loop
          </Button>
        ) : (
          <Button disabled={isBusy || s === null} onPress={startLoop}>
            Start Gemini Loop
          </Button>
        )}
      </Row>
      <Row gap="xs">
        <Button variant="ghost" disabled={isBusy || s === null} onPress={cycleMode}>
          Mode: {s?.mode ?? '-'}
        </Button>
        <Button variant="ghost" disabled={isBusy} onPress={listFiles}>
          List Files
        </Button>
      </Row>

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
    </Stack>
  )
}
