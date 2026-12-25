/** A shared clock, so waiting times stay current. */

import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { formatTime } from './format'

const Now = createContext(Date.now())

export function NowProvider({ children }: { children: ReactNode }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 10000)
    return () => window.clearInterval(timer)
  }, [])
  return <Now.Provider value={now}>{children}</Now.Provider>
}

/** "waiting 3 min" while recent, the date and time after an hour. */
export function ReceivedTime({ iso, open }: { iso: string; open: boolean }) {
  const now = useContext(Now)
  const minutes = Math.floor((now - Date.parse(iso)) / 60000)
  const label =
    !open || !(minutes < 60)
      ? formatTime(iso)
      : minutes < 1
        ? 'waiting under 1 min'
        : `waiting ${minutes} min`
  return (
    <time dateTime={iso} title={`Received ${formatTime(iso)} (Philippine time)`}>
      {label}
    </time>
  )
}
