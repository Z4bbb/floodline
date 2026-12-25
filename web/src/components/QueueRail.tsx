import { Inbox, Search, SearchX, X } from 'lucide-react'
import { useState, type KeyboardEvent } from 'react'
import type { Report, Segment } from '../types'
import { ReportCard } from './ReportCard'
import { EmptyState } from './ui'

const SEGMENTS: { id: Segment; label: string }[] = [
  { id: 'open', label: 'Open' },
  { id: 'attention', label: 'Needs attention' },
  { id: 'decided', label: 'Decided' },
]

export function focusCard(id: string): boolean {
  const card = document.querySelector<HTMLElement>(`[data-report-id="${CSS.escape(id)}"]`)
  card?.focus()
  return card !== null
}

export interface Chip {
  label: string
  onRemove: () => void
}

export function QueueRail({
  reports,
  loading,
  totals,
  segment,
  onSegment,
  query,
  onQuery,
  chips,
  selectedId,
  processing,
  fresh,
  onOpen,
  onMove,
}: {
  processing: ReadonlySet<string>
  /** Reports that have just arrived */
  fresh: ReadonlySet<string>
  /** Already filtered, in the API's order */
  reports: Report[]
  loading: boolean
  totals: Record<Segment, number>
  segment: Segment
  onSegment: (segment: Segment) => void
  query: string
  onQuery: (query: string) => void
  chips: Chip[]
  selectedId: string | null
  onOpen: (id: string, viaKeyboard: boolean) => void
  onMove: (id: string) => void
}) {
  const [cursor, setCursor] = useState<string | null>(null)
  const tabbable =
    [cursor, selectedId].find((id) => reports.some((r) => r.id === id)) ?? reports[0]?.id

  function onKeyDown(event: KeyboardEvent) {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
    if (event.altKey || event.ctrlKey || event.metaKey || reports.length === 0) return
    const target = event.target as HTMLElement
    const current = target.dataset.reportId
    // Arrows move between cards, or from the search box into the list
    if (current === undefined && target.tagName !== 'INPUT') return
    event.preventDefault()
    const at = reports.findIndex((r) => r.id === current)
    const step = event.key === 'ArrowDown' ? 1 : -1
    const next = reports[at < 0 ? 0 : Math.min(Math.max(at + step, 0), reports.length - 1)]
    focusCard(next.id)
    onMove(next.id)
  }

  return (
    <nav
      aria-label="Report queue"
      onKeyDown={onKeyDown}
      className="flex w-[340px] shrink-0 flex-col border-r border-slate-200 bg-white xl:w-[380px]"
    >
      <div className="space-y-3 border-b border-slate-200 p-4 pb-3">
        <div className="relative">
          <Search
            size={16}
            aria-hidden="true"
            className="pointer-events-none absolute top-2.5 left-3 text-slate-400"
          />
          <input
            type="search"
            value={query}
            onChange={(event) => onQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Escape' && query !== '') {
                event.preventDefault()
                event.stopPropagation()
                onQuery('')
              }
            }}
            aria-label="Search by id, barangay or message"
            placeholder="Search id, barangay or message"
            className="h-9 w-full rounded-lg border border-slate-300 bg-white pr-3 pl-9 text-sm placeholder:text-slate-500"
          />
        </div>

        <div role="group" aria-label="Filter" className="flex rounded-lg bg-slate-100 p-1">
          {SEGMENTS.map(({ id, label }) => (
            <button
              key={id}
              type="button"
              aria-pressed={segment === id}
              onClick={() => onSegment(id)}
              className={`flex flex-auto items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-[13px] font-medium whitespace-nowrap ${
                segment === id
                  ? 'bg-white text-slate-900 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {label}
              <span className="text-xs text-slate-500">{loading ? '' : totals[id]}</span>
            </button>
          ))}
        </div>

        {chips.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {chips.map((chip) => (
              <button
                key={chip.label}
                type="button"
                onClick={chip.onRemove}
                aria-label={`Remove filter: ${chip.label}`}
                className="inline-flex items-center gap-1 rounded-full bg-accent px-2.5 py-1 text-xs font-medium text-white hover:bg-accent-strong"
              >
                {chip.label}
                <X size={12} aria-hidden="true" />
              </button>
            ))}
          </div>
        )}

        {segment === 'attention' && (
          <p className="text-xs text-slate-500">
            Open reports with a processing problem, unconfirmed place or duplicate flag.
          </p>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {loading ? (
          <div aria-busy="true" aria-label="Loading reports">
            {[0, 1, 2, 3, 4].map((i) => (
              <div key={i} className="animate-pulse space-y-2 border-b border-slate-200 p-4">
                <div className="h-4 w-24 rounded bg-slate-200" />
                <div className="h-4 w-48 rounded bg-slate-200" />
                <div className="h-3 w-full rounded bg-slate-100" />
                <div className="h-3 w-2/3 rounded bg-slate-100" />
              </div>
            ))}
          </div>
        ) : reports.length === 0 ? (
          query !== '' || chips.length > 0 ? (
            <EmptyState icon={SearchX} title="No matching reports">
              Change the search or remove a filter.
            </EmptyState>
          ) : (
            <EmptyState
              icon={Inbox}
              title={
                segment === 'decided'
                  ? 'No decisions yet'
                  : segment === 'attention'
                    ? 'Nothing is flagged'
                    : 'No reports are waiting'
              }
            />
          )
        ) : (
          <ul>
            {reports.map((report) => (
              <li key={report.id} className={fresh.has(report.id) ? 'arrive' : undefined}>
                <ReportCard
                  report={report}
                  processing={processing.has(report.id)}
                  isNew={fresh.has(report.id)}
                  selected={report.id === selectedId}
                  tabbable={report.id === tabbable}
                  onOpen={onOpen}
                  onFocus={setCursor}
                />
              </li>
            ))}
          </ul>
        )}
      </div>
      <p className="border-t border-slate-200 px-4 py-2 text-[11px] text-slate-500">
        Up and Down to move, Enter to open, Esc to close. Times are Philippine time.
      </p>
    </nav>
  )
}
