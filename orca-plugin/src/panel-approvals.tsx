// Sidebar permission approval controls for `confirm` mode.
import { Button, plugin, Row, Stack, Text } from 'orca'
import type { PendingApproval } from './protocol'

async function decide(id: string, decision: 'allow' | 'deny' | 'session'): Promise<void> {
  await plugin.request('bridge.approvals.decide', { id, decision })
}

export function ApprovalList({ items }: { items: PendingApproval[] }) {
  if (items.length === 0) return null
  return (
    <Stack gap="xs">
      <Text size="xs" tone="danger">
        Pending approval ({items.length}):
      </Text>
      {items.map((item) => (
        <Stack key={item.id} gap="xs">
          <Text size="xs" mono>
            {item.command}
          </Text>
          <Row gap="xs">
            <Button disabled={false} onPress={() => void decide(item.id, 'allow')}>
              Allow
            </Button>
            <Button variant="ghost" onPress={() => void decide(item.id, 'session')}>
              Allow Session
            </Button>
            <Button variant="ghost" onPress={() => void decide(item.id, 'deny')}>
              Deny
            </Button>
          </Row>
        </Stack>
      ))}
    </Stack>
  )
}
