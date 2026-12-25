/** Small shared pieces. */

import {
  CircleDashed,
  CircleMinus,
  HeartPulse,
  Info,
  LifeBuoy,
  LogOut,
  Package,
  type LucideIcon,
} from 'lucide-react'
import type { ReactNode } from 'react'
import { LEVEL_LABEL, words } from '../format'
import type { Level } from '../types'

const BADGE: Record<Level, string> = {
  critical: 'bg-red-700 text-white ring-red-700',
  high: 'bg-orange-50 text-orange-800 ring-orange-300',
  medium: 'bg-amber-50 text-amber-900 ring-amber-300',
  low: 'bg-slate-100 text-slate-700 ring-slate-300',
  none: 'bg-white text-slate-800 ring-slate-500',
}

const BARS: Record<Level, number> = { critical: 4, high: 3, medium: 2, low: 1, none: 0 }

/** Signal bars, so the level shows by shape as well as by word and colour. */
export function LevelBars({ level }: { level: Level }) {
  return (
    <svg width="12" height="10" viewBox="0 0 12 10" aria-hidden="true" className="shrink-0">
      {[0, 1, 2, 3].map((i) => (
        <rect
          key={i}
          x={i * 3.2}
          y={7 - i * 2.3}
          width="2.2"
          height={3 + i * 2.3}
          rx="0.6"
          fill="currentColor"
          opacity={i < BARS[level] ? 1 : 0.25}
        />
      ))}
    </svg>
  )
}

export function UrgencyBadge({ level }: { level: Level }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-[11px] font-bold tracking-wide uppercase ring-1 ring-inset ${BADGE[level]}`}
    >
      <LevelBars level={level} />
      {LEVEL_LABEL[level]}
    </span>
  )
}

const NEEDS: Record<string, LucideIcon> = {
  rescue: LifeBuoy,
  medical: HeartPulse,
  evacuation: LogOut,
  supplies: Package,
  information: Info,
  none: CircleMinus,
}

export function Need({ need }: { need: string | null }) {
  const Icon = (need !== null && NEEDS[need]) || CircleDashed
  return (
    <span className="inline-flex items-center gap-1">
      <Icon size={14} aria-hidden="true" />
      {need === null ? 'Need not read' : need === 'none' ? 'No need stated' : words(need)}
    </span>
  )
}

export function Flag({
  icon: Icon,
  tone = 'warn',
  children,
}: {
  icon: LucideIcon
  tone?: 'warn' | 'alert' | 'info'
  children: ReactNode
}) {
  const tones = {
    warn: 'border-amber-300 bg-amber-50 text-amber-900',
    alert: 'border-red-300 bg-red-50 text-red-800',
    info: 'border-indigo-200 bg-indigo-50 text-indigo-900',
  }
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-medium ${tones[tone]}`}
    >
      <Icon size={12} aria-hidden="true" />
      {children}
    </span>
  )
}

export function EmptyState({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon
  title: string
  children?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center px-8 py-12 text-center">
      <span className="rounded-full bg-slate-100 p-3 text-slate-500">
        <Icon size={20} aria-hidden="true" />
      </span>
      <p className="mt-3 text-sm font-semibold text-slate-800">{title}</p>
      {children && <div className="mt-1 text-sm text-slate-600">{children}</div>}
    </div>
  )
}
