import { useCallback, useEffect, useRef, useState } from 'react'
import type { BarangayShapes, Level, Reply, Snapshot } from './types'

const POLL_MS = 5000
const LIVE_POLL_MS = 1500
const TIMEOUT_MS = 10000
// Processing calls a model, and a write waits for the one before it
const POST_TIMEOUT_MS = 120000

async function getText(url: string, signal: AbortSignal): Promise<string> {
  const response = await fetch(url, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(TIMEOUT_MS)]),
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  return response.text()
}

/** Every change goes through here. It never throws. */
export async function post(url: string, body: object = {}): Promise<Reply> {
  const failure = (message: string): Reply => ({
    ok: false,
    level: 'error',
    message,
    report: null,
  })
  try {
    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(POST_TIMEOUT_MS),
    })
    const data = (await response.json()) as Partial<Reply> & { detail?: unknown }
    if (typeof data.message === 'string' && data.level) return data as Reply
    const detail = typeof data.detail === 'string' ? ` (${data.detail})` : ''
    return failure(`The server refused the request${detail}.`)
  } catch {
    return failure('No reply from the server. Check the queue before trying again.')
  }
}

export type DecisionRequest =
  | { action: 'approve' }
  | { action: 'reject'; reason: string }
  | {
      action: 'edit'
      urgency?: Exclude<Level, 'none'>
      barangay_code?: string
      duplicate_of?: string
      clear_duplicate?: boolean
    }

/** Polls the reports and the demo state. They keep their identity while unchanged. */
export function useSnapshot() {
  const [data, setData] = useState<Snapshot | null>(null)
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const last = useRef('')
  // The wait between polls, shorter while the demo is running
  const running = useRef(POLL_MS)

  useEffect(() => {
    const controller = new AbortController()
    let timer: number | undefined
    let delay = running.current

    async function poll() {
      try {
        const body = await getText('/api/reports', controller.signal)
        if (controller.signal.aborted) return
        if (body !== last.current) {
          const next = JSON.parse(body) as Snapshot
          if (!Array.isArray(next.reports) || typeof next.dataset !== 'string') {
            throw new Error('unexpected reply')
          }
          last.current = body
          delay = next.simulation?.running ? LIVE_POLL_MS : POLL_MS
          running.current = delay
          setData(next)
        }
        delay = running.current
        setUpdatedAt(new Date())
        setFailed(false)
      } catch {
        if (controller.signal.aborted) return
        setFailed(true)
      }
      timer = window.setTimeout(poll, delay)
    }

    void poll()
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [attempt])

  /** Ask again now, dropping any reply still on its way. */
  const refresh = useCallback(() => {
    setFailed(false)
    setAttempt((n) => n + 1)
  }, [])

  /** Forget the list, for when the server has changed database. */
  const reset = useCallback(() => {
    last.current = ''
    setData(null)
    refresh()
  }, [refresh])

  return { data, updatedAt, failed, refresh, reset }
}

/** Loads the boundaries once, trying again until it succeeds. */
export function useBarangays() {
  const [shapes, setShapes] = useState<BarangayShapes | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    let timer: number | undefined

    async function load() {
      try {
        const body = await getText('/api/barangays', controller.signal)
        if (controller.signal.aborted) return
        setShapes(JSON.parse(body) as BarangayShapes)
        setFailed(false)
      } catch {
        if (controller.signal.aborted) return
        setFailed(true)
        timer = window.setTimeout(load, POLL_MS)
      }
    }

    void load()
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [])

  return { shapes, failed }
}
