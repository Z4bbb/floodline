import { useCallback, useEffect, useRef, useState } from 'react'
import type { Report, Snapshot } from './types'

const HIGHLIGHT_MS = 8000

/**
 * Notices reports that appear while the console is open.
 * onSwitch: the server changed database without this tab asking.
 * onCritical: a new report turned out to be critical (once per report).
 */
export function useArrivals(
  data: Snapshot | null,
  onSwitch: () => void,
  onCritical: (report: Report) => void,
) {
  const [fresh, setFresh] = useState<ReadonlySet<string>>(new Set())
  const seen = useRef<Set<string> | null>(null)
  const arrived = useRef(new Set<string>())
  const announced = useRef(new Set<string>())
  const dataset = useRef<string | null>(null)
  const startEmpty = useRef(false)
  const timers = useRef(new Set<number>())
  const handlers = useRef({ onSwitch, onCritical })
  useEffect(() => {
    handlers.current = { onSwitch, onCritical }
  })

  const forget = useCallback(() => {
    seen.current = null
    arrived.current.clear()
    announced.current.clear()
    timers.current.forEach((timer) => window.clearTimeout(timer))
    timers.current.clear()
    setFresh(new Set())
  }, [])

  /** Call on start and stop. After a start, everything that appears is new. */
  const restart = useCallback(
    (expectNew: boolean) => {
      forget()
      dataset.current = null
      startEmpty.current = expectNew
    },
    [forget],
  )

  useEffect(() => {
    if (!data) return
    const before = dataset.current
    dataset.current = data.dataset
    if (before !== null && before !== data.dataset) {
      forget()
      handlers.current.onSwitch()
    }

    if (seen.current === null) {
      seen.current = new Set(startEmpty.current ? [] : data.reports.map((r) => r.id))
      startEmpty.current = false
    }
    const added = data.reports.filter((r) => !seen.current!.has(r.id)).map((r) => r.id)
    if (added.length > 0) {
      added.forEach((id) => {
        seen.current!.add(id)
        arrived.current.add(id)
      })
      setFresh((old) => new Set([...old, ...added]))
      const timer = window.setTimeout(() => {
        timers.current.delete(timer)
        setFresh((old) => new Set([...old].filter((id) => !added.includes(id))))
      }, HIGHLIGHT_MS)
      timers.current.add(timer)
    }

    for (const report of data.reports) {
      if (
        report.urgency === 'critical' &&
        report.state === 'open' &&
        arrived.current.has(report.id) &&
        !announced.current.has(report.id)
      ) {
        announced.current.add(report.id)
        handlers.current.onCritical(report)
      }
    }
  }, [data, forget])

  return { fresh, restart }
}
