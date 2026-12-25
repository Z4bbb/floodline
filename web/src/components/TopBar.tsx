import { LoaderCircle, Play, Plus, Square, TriangleAlert, WifiOff } from 'lucide-react'
import { formatClock, LEVEL_LABEL, LEVELS } from '../format'
import type { Level, Simulation } from '../types'
import { LevelBars } from './ui'

const ICON_TONE: Record<Level, string> = {
  critical: 'text-red-700',
  high: 'text-orange-700',
  medium: 'text-amber-700',
  low: 'text-slate-500',
  none: 'text-slate-700',
}

function Logo() {
  return (
    <svg width="32" height="32" viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="8" fill="#1e3a8a" />
      <path
        d="M6 13c3.3 0 3.3-3 6.7-3s3.3 3 6.6 3 3.4-3 6.7-3"
        fill="none"
        stroke="#fff"
        strokeWidth="2.6"
        strokeLinecap="round"
      />
      <path
        d="M6 21c3.3 0 3.3-3 6.7-3s3.3 3 6.6 3 3.4-3 6.7-3"
        fill="none"
        stroke="#93c5fd"
        strokeWidth="2.6"
        strokeLinecap="round"
      />
    </svg>
  )
}

export function SimulationBanner({ simulation }: { simulation: Simulation }) {
  return (
    <div className="flex shrink-0 items-center justify-center gap-3 bg-accent px-4 py-1.5 text-[13px] text-white">
      <span aria-hidden="true" className="relative flex h-2.5 w-2.5">
        {simulation.running && (
          <span className="absolute inset-0 animate-ping rounded-full bg-sky-300" />
        )}
        <span className="relative h-2.5 w-2.5 rounded-full bg-sky-300" />
      </span>
      <p className="font-semibold">
        Simulation: replayed fictional reports · {simulation.sent} of {simulation.total}
        {!simulation.running && ' · finished'}
      </p>
      <p className="text-indigo-200">Practice database. Your reports are not touched.</p>
    </div>
  )
}

export function TopBar({
  counts,
  active,
  onToggle,
  updatedAt,
  stale,
  simulation,
  demoBusy,
  onStartDemo,
  onStopDemo,
  onNewReport,
}: {
  simulation: Simulation | null
  demoBusy: boolean
  onStartDemo: () => void
  onStopDemo: () => void
  onNewReport: () => void
  /** null until the first load */
  counts: Record<Level, number> | null
  active: Level | null
  onToggle: (level: Level) => void
  updatedAt: Date | null
  stale: boolean
}) {
  return (
    <header className="flex h-16 shrink-0 items-center gap-3 border-b border-slate-200 bg-white px-4 xl:gap-5">
      <div className="flex items-center gap-2.5">
        <Logo />
        <div className="leading-tight">
          <h1 className="text-[17px] font-bold tracking-tight">Floodline</h1>
          <p className="text-[11px] font-medium whitespace-nowrap text-slate-500">
            Metro Cebu · Prototype
          </p>
        </div>
      </div>

      <div className="flex items-center gap-1.5 xl:gap-2" role="group" aria-label="Open reports by urgency">
        <span className="section-label hidden 2xl:inline">Open</span>
        {counts &&
          LEVELS.filter((level) => level !== 'none' || counts.none > 0 || active === 'none').map(
            (level) => (
              <button
                key={level}
                type="button"
                aria-pressed={active === level}
                onClick={() => onToggle(level)}
                title={`Show open reports: ${LEVEL_LABEL[level]}`}
                className={`flex h-9 items-center gap-1.5 rounded-lg border px-2.5 text-[13px] font-medium whitespace-nowrap ${
                  active === level
                    ? 'border-accent bg-accent-soft text-accent-strong ring-1 ring-accent'
                    : 'border-slate-200 bg-white text-slate-700 hover:border-slate-300 hover:bg-slate-50'
                }`}
              >
                <span className={ICON_TONE[level]}>
                  <LevelBars level={level} />
                </span>
                {LEVEL_LABEL[level]}
                <span className="text-sm font-bold text-slate-900">{counts[level]}</span>
              </button>
            ),
          )}
      </div>

      <div className="ml-auto flex items-center gap-2 xl:gap-3">
        {/* The time alone needs a wide screen; the warning always shows */}
        <p
          title={stale && updatedAt ? `Last update ${formatClock(updatedAt)}` : undefined}
          className={`items-center gap-1.5 text-xs whitespace-nowrap ${
            stale ? 'flex font-semibold text-red-700' : 'hidden text-slate-500 min-[1500px]:flex'
          }`}
        >
          {stale && <WifiOff size={14} aria-hidden="true" />}
          {stale && <span className="min-[1500px]:hidden">Offline</span>}
          {updatedAt && (
            <span className={stale ? 'hidden min-[1500px]:inline' : undefined}>
              {stale ? 'Last update' : 'Updated'} {formatClock(updatedAt)}
            </span>
          )}
        </p>
        <span role="status" className="sr-only">
          {stale ? 'Connection lost. The list may be out of date.' : ''}
        </span>
        <button
          type="button"
          onClick={simulation ? onStopDemo : onStartDemo}
          disabled={demoBusy}
          title={
            simulation
              ? 'Stop the demo and go back to your reports'
              : 'Replays fictional reports into a separate practice database'
          }
          className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 text-[13px] font-semibold whitespace-nowrap text-slate-800 hover:bg-slate-50 disabled:opacity-60"
        >
          {demoBusy ? (
            <LoaderCircle size={14} aria-hidden="true" className="animate-spin" />
          ) : simulation ? (
            <Square size={13} aria-hidden="true" />
          ) : (
            <Play size={14} aria-hidden="true" />
          )}
          {simulation ? 'Stop demo' : 'Start live demo'}
        </button>
        <button
          type="button"
          onClick={onNewReport}
          className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-accent px-3 text-[13px] font-semibold whitespace-nowrap text-white hover:bg-accent-strong"
        >
          <Plus size={15} aria-hidden="true" />
          New report
        </button>
        <p className="flex max-w-44 items-center gap-1.5 rounded-2xl border border-amber-300 bg-amber-50 px-3 py-1 text-[11px] leading-tight font-semibold text-amber-900 2xl:max-w-none 2xl:text-xs">
          <TriangleAlert size={14} aria-hidden="true" className="shrink-0" />
          <span>Demo data · not for live emergencies</span>
        </p>
      </div>
    </header>
  )
}
