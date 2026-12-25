import {
  Check,
  CircleDashed,
  Clock,
  Copy,
  Eye,
  LoaderCircle,
  MapPinOff,
  TriangleAlert,
  Users,
} from 'lucide-react'
import { duplicateIncomplete, duplicateLabel, levelOf, words } from '../format'
import { ReceivedTime } from '../time'
import type { Level, Report } from '../types'
import { Flag, Need, UrgencyBadge } from './ui'

const EDGE: Record<Level, string> = {
  critical: 'border-l-red-700',
  high: 'border-l-orange-600',
  medium: 'border-l-amber-400',
  low: 'border-l-slate-400',
  none: 'border-l-slate-800',
}

export function ReportCard({
  report,
  selected,
  tabbable,
  processing,
  isNew,
  onOpen,
  onFocus,
}: {
  processing: boolean
  isNew: boolean
  report: Report
  selected: boolean
  tabbable: boolean
  onOpen: (id: string, viaKeyboard: boolean) => void
  onFocus: (id: string) => void
}) {
  const level = levelOf(report)
  const duplicate = duplicateLabel(report)
  return (
    <button
      type="button"
      data-report-id={report.id}
      tabIndex={tabbable ? 0 : -1}
      aria-current={selected ? 'true' : undefined}
      // detail is 0 when the click came from the keyboard
      onClick={(event) => onOpen(report.id, event.detail === 0)}
      onFocus={() => onFocus(report.id)}
      className={`block w-full border-b border-l-4 border-b-slate-200 px-4 py-3 text-left -outline-offset-2 ${EDGE[level]} ${
        selected ? 'bg-accent-soft' : isNew ? 'bg-sky-50' : 'bg-white hover:bg-slate-50'
      }`}
    >
      <span className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2">
          {processing ? (
            <span className="inline-flex items-center gap-1.5 rounded-md bg-sky-50 px-2 py-0.5 text-[11px] font-bold tracking-wide text-sky-900 uppercase ring-1 ring-sky-300 ring-inset">
              <LoaderCircle size={11} aria-hidden="true" className="animate-spin" />
              Processing
            </span>
          ) : (
            <UrgencyBadge level={level} />
          )}
          <span className="text-xs font-semibold text-slate-500">{report.id}</span>
          {isNew && (
            <span className="rounded bg-accent px-1.5 text-[10px] font-bold text-white uppercase">
              New
            </span>
          )}
        </span>
        <span className="flex items-center gap-1 text-xs whitespace-nowrap text-slate-500">
          <Clock size={12} aria-hidden="true" />
          <ReceivedTime iso={report.received_at} open={report.state === 'open'} />
        </span>
      </span>

      <span className="mt-2 block text-sm font-semibold">
        {report.barangay ? (
          <>
            {report.barangay.name}
            <span className="font-normal text-slate-500"> · {report.barangay.city}</span>
          </>
        ) : processing ? (
          <span className="text-slate-500">Reading the message</span>
        ) : (
          <span className="inline-flex items-center gap-1 text-amber-900">
            <MapPinOff size={14} aria-hidden="true" />
            Place not confirmed
          </span>
        )}
      </span>

      <span dir="auto" className="mt-1 line-clamp-2 text-[13px] leading-5 break-words text-slate-600">
        {report.text}
      </span>

      <span className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs font-medium text-slate-700">
        <Need need={report.need} />
        {report.people !== null && (
          <span className="inline-flex items-center gap-1">
            <Users size={14} aria-hidden="true" />
            {report.people} {report.people === 1 ? 'person' : 'people'}
          </span>
        )}
        {report.vulnerable.map((group) => (
          <span key={group} className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px]">
            {words(group)}
          </span>
        ))}
      </span>

      <span className="mt-2 flex flex-wrap gap-1 empty:hidden">
        {report.state !== 'open' && (
          <Flag icon={Check} tone="info">
            {words(report.state)}
          </Flag>
        )}
        {report.processing === 'unprocessed' && !processing && (
          <Flag icon={TriangleAlert} tone="alert">
            Not processed
          </Flag>
        )}
        {report.processing === 'manual_review' && (
          <Flag icon={Eye} tone="alert">
            Manual review
          </Flag>
        )}
        {duplicate && <Flag icon={Copy}>{duplicate}</Flag>}
        {duplicateIncomplete(report) && (
          <Flag icon={CircleDashed}>Duplicate check incomplete</Flag>
        )}
      </span>
    </button>
  )
}
