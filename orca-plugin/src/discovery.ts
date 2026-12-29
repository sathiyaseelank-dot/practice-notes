// Helpers to discover open Orca browser tabs and terminals.
import { execFile } from 'node:child_process'
import type { OrcaWorkerApi } from 'orca/worker'
import type { TabInfo, TerminalInfo } from './protocol'

function listTabs(): Promise<TabInfo[]> {
  return new Promise((resolve) => {
    execFile('orca', ['tab', 'list', '--json'], { timeout: 10_000 }, (err, stdout) => {
      if (err) return resolve([])
      try {
        const data = JSON.parse(stdout) as {
          result?: { tabs?: Array<{ browserPageId?: string; title?: string; url?: string; active?: boolean }> }
        }
        const tabs = (data.result?.tabs ?? [])
          .filter((t) => typeof t.browserPageId === 'string')
          .map((t) => ({
            id: String(t.browserPageId),
            title: String(t.title ?? ''),
            url: String(t.url ?? ''),
            active: Boolean(t.active)
          }))
        resolve(tabs)
      } catch {
        resolve([])
      }
    })
  })
}

function listTerminals(): Promise<TerminalInfo[]> {
  return new Promise((resolve) => {
    execFile('orca', ['terminal', 'list', '--json'], { timeout: 10_000 }, (err, stdout) => {
      if (err) return resolve([])
      try {
        const data = JSON.parse(stdout) as {
          result?: { terminals?: Array<{ handle?: string; title?: string }> }
        }
        const terminals = (data.result?.terminals ?? [])
          .filter((t) => typeof t.handle === 'string')
          .map((t) => ({ handle: String(t.handle), title: String(t.title ?? t.handle) }))
        resolve(terminals)
      } catch {
        resolve([])
      }
    })
  })
}

export function registerDiscoveryHandlers(orca: OrcaWorkerApi): void {
  orca.panels.handle('bridge.targets.list', async () => {
    const [tabs, terminals] = await Promise.all([listTabs(), listTerminals()])
    return { tabs, terminals }
  })
}
