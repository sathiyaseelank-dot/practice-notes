// Compact selector and lifecycle controls for Sprint B.
import { Button, Row, Stack, Text } from 'orca'
import type { TabInfo, TerminalInfo } from './protocol'

interface ControlsProps {
  tabs: TabInfo[]
  terminals: TerminalInfo[]
  selectedPage: string | null
  selectedTerminal: string | null
  maxSteps: number
  loopRunning: boolean
  busy: boolean
  onCycleTab: () => void
  onCycleTerminal: () => void
  onCycleMaxSteps: () => void
  onRefreshTargets: () => void
  onPauseLoop: () => void
  onResumeLoop: () => void
  onEmergencyStop: () => void
}

export function LoopControls(props: ControlsProps) {
  const activeTab = props.tabs.find((t) => t.id === props.selectedPage)
  const activeTerm = props.terminals.find((t) => t.handle === props.selectedTerminal)
  const tabLabel = activeTab ? (activeTab.title || activeTab.url).slice(0, 22) : 'auto'
  const termLabel = activeTerm ? activeTerm.title.slice(0, 18) : 'auto'

  return (
    <Stack gap="xs">
      <Row gap="xs">
        <Button variant="ghost" disabled={props.busy} onPress={props.onCycleTab}>
          Tab: {tabLabel}
        </Button>
        <Button variant="ghost" disabled={props.busy} onPress={props.onCycleTerminal}>
          Term: {termLabel}
        </Button>
        <Button variant="ghost" disabled={props.busy} onPress={props.onCycleMaxSteps}>
          Max: {props.maxSteps}
        </Button>
      </Row>
      <Row gap="xs">
        <Button variant="ghost" disabled={props.busy} onPress={props.onRefreshTargets}>
          Refresh Tabs
        </Button>
        {props.loopRunning ? (
          <Button variant="ghost" disabled={props.busy} onPress={props.onPauseLoop}>
            Pause
          </Button>
        ) : (
          <Button variant="ghost" disabled={props.busy} onPress={props.onResumeLoop}>
            Resume
          </Button>
        )}
        <Button variant="ghost" disabled={props.busy} onPress={props.onEmergencyStop}>
          Emergency Stop
        </Button>
      </Row>
      {props.tabs.length === 0 ? (
        <Text size="xs" muted>
          No open tabs detected (click Refresh Tabs).
        </Text>
      ) : null}
    </Stack>
  )
}
