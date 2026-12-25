import { ArrowRight, Copy, LoaderCircle, X } from 'lucide-react'
import { useEffect, useRef, type ReactNode, type Ref } from 'react'
import type { DecisionRequest } from '../api'
import {
  duplicateIncomplete,
  duplicateLabel,
  formatTime,
  LEVEL_LABEL,
  levelOf,
  words,
} from '../format'
import type { AreaHazard, Facilities, Resource } from '../layers'
import type { BarangayShapes, Report } from '../types'
import { AreaSection } from './AreaSection'
import { DecisionBar } from './DecisionBar'
import { UrgencyBadge } from './ui'

type Tone = 'done' | 'warn' | 'alert' | 'wait'

const DOT: Record<Tone, string> = {
  done: 'border-accent bg-accent',
  warn: 'border-amber-600 bg-amber-300',
  alert: 'border-red-700 bg-red-700',
  wait: 'border-slate-400 bg-white',
}

function Step({ title, tone, children }: { title: string; tone: Tone; children: ReactNode }) {
  return (
    <li className="relative pb-4 pl-6 before:absolute before:top-3 before:bottom-0 before:left-[5px] before:w-px before:bg-slate-200 last:pb-0 last:before:hidden">
      <span
        aria-hidden="true"
        className={`absolute top-1 left-0 h-[11px] w-[11px] rounded-full border-2 ${DOT[tone]}`}
      />
      <p className="text-[13px] font-semibold">{title}</p>
      <div className="mt-0.5 space-y-0.5 text-[13px] break-words text-slate-600">{children}</div>
    </li>
  )
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0 bg-white px-3 py-2">
      <dt className="text-[11px] font-medium text-slate-500">{label}</dt>
      <dd className="mt-0.5 text-sm font-medium break-words">{children}</dd>
    </div>
  )
}

const attempts = (n: number | null) => (n === null ? '' : `${n} ${n === 1 ? 'attempt' : 'attempts'}`)

function Steps({ report, processing }: { report: Report; processing: boolean }) {
  const decision = report.decision
  const placeName = report.barangay ? `${report.barangay.name}, ${report.barangay.city}` : null
  const matched = report.candidates[0]

  return (
    <ol>
      <Step title="Received" tone="done">
        <p>{formatTime(report.received_at)} (Philippine time)</p>
      </Step>

      {processing ? (
        <Step title="Read by AI" tone="wait">
          <p className="flex items-center gap-1.5">
            <LoaderCircle size={13} aria-hidden="true" className="animate-spin" />
            Processing
          </p>
        </Step>
      ) : report.processing === 'unprocessed' ? (
        <Step title="Read by AI" tone="alert">
          <p>Not finished. No result, attempt count or failure reason was recorded.</p>
          <p>A report that is still being processed also shows like this.</p>
        </Step>
      ) : report.processing === 'manual_review' ? (
        <Step title="Read by AI: failed, manual review" tone="alert">
          <p>Failed after {attempts(report.intake_attempts) || 'processing'}.</p>
          {report.manual_reason && <p>Reason: {report.manual_reason}</p>}
          <p>A person needs to read the message.</p>
        </Step>
      ) : (
        <Step title="Read by AI" tone="done">
          <p>
            Read in {attempts(report.intake_attempts)}. Check the extracted details against the
            message.
          </p>
        </Step>
      )}

      <Step
        title="Located"
        tone={
          report.place_status === 'matched' || decision?.barangay_code
            ? 'done'
            : report.place_status === null
              ? 'wait'
              : 'warn'
        }
      >
        {report.place_status === null && <p>Not checked.</p>}
        {report.place_status === 'matched' && matched && (
          <p>
            Matched to {matched.name}, {matched.city}.
          </p>
        )}
        {report.place_status === 'ambiguous' && <p>Uncertain: several barangays could match.</p>}
        {report.place_status === 'unknown' && <p>Uncertain: no barangay matched.</p>}
        {report.place_text !== null && (
          <p>
            Place words in message: <q dir="auto">{report.place_text}</q>
          </p>
        )}
        {report.place_status !== 'matched' && report.candidates.length > 0 && (
          <ul className="list-disc pl-4">
            {report.candidates.map((candidate) => (
              <li key={candidate.code}>
                {candidate.name}, {candidate.city}
              </li>
            ))}
          </ul>
        )}
        {decision?.barangay_code && (
          <p className="font-medium text-slate-900">
            Coordinator set: {placeName ?? decision.barangay_code}
          </p>
        )}
      </Step>

      <Step
        title="Duplicate check"
        tone={
          report.duplicate_checked === null
            ? 'wait'
            : report.duplicate_of !== null || !report.duplicate_checked
              ? 'warn'
              : 'done'
        }
      >
        {report.duplicate_checked === null ? (
          <p>Not checked.</p>
        ) : (
          <p>
            {report.duplicate_checked ? 'Check complete.' : 'Check incomplete.'}{' '}
            {duplicateLabel(report) ??
              (report.duplicate_edited ? 'Link cleared by coordinator' : 'No duplicate found')}
            .{report.duplicate_edited && report.duplicate_of !== null && ' Set by coordinator.'}
          </p>
        )}
        {report.duplicate_note && <p>Why incomplete: {report.duplicate_note}</p>}
      </Step>

      <Step title="Priority from rules" tone={report.original_urgency ? 'done' : 'warn'}>
        <p>
          {report.original_urgency
            ? LEVEL_LABEL[report.original_urgency]
            : 'No urgency: the report could not be rated.'}
        </p>
      </Step>

      {decision === null ? (
        <Step title="Coordinator decision" tone="wait">
          <p>Waiting for a coordinator.</p>
        </Step>
      ) : (
        <Step title={`Coordinator decision: ${words(report.state)}`} tone="done">
          <p>{formatTime(decision.decided_at)}</p>
          {decision.urgency && <p>Urgency set to {LEVEL_LABEL[decision.urgency]}.</p>}
          {decision.reason && <p dir="auto">Reason: {decision.reason}</p>}
        </Step>
      )}
    </ol>
  )
}

export function DetailPanel({
  report,
  linked,
  headingRef,
  onClose,
  onSelect,
  processing,
  pending,
  others,
  shapes,
  onDecide,
  onRetry,
  dataset,
  areaHazard,
  facilities,
}: {
  areaHazard: Resource<AreaHazard>
  facilities: Resource<Facilities>
  dataset: string
  processing: boolean
  pending: boolean
  others: Report[]
  shapes: BarangayShapes | null
  onDecide: (body: DecisionRequest) => void
  onRetry: () => void
  report: Report
  /** The report this one is linked to as a duplicate, if it is in the list */
  linked: boolean
  headingRef: Ref<HTMLHeadingElement>
  onClose: () => void
  onSelect: (id: string) => void
}) {
  const duplicate = duplicateLabel(report)
  const body = useRef<HTMLDivElement>(null)
  // A different report starts at the top. Polling leaves the scroll alone.
  useEffect(() => {
    body.current?.scrollTo(0, 0)
  }, [report.id])
  return (
    <aside
      aria-labelledby="detail-heading"
      className="absolute inset-y-0 right-0 z-20 flex w-[400px] animate-slide-in flex-col border-l border-slate-200 bg-white shadow-[-8px_0_24px_rgb(15_23_42/0.08)] xl:w-[420px]"
    >
      <header className="flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-4">
        <div>
          <h2
            id="detail-heading"
            ref={headingRef}
            tabIndex={-1}
            className="text-lg font-bold tracking-tight"
          >
            Report {report.id}
          </h2>
          <div className="mt-1.5 flex flex-wrap items-center gap-2">
            <UrgencyBadge level={levelOf(report)} />
            <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-semibold tracking-wide text-slate-700 uppercase">
              {report.state === 'open' ? 'Open' : words(report.state)}
            </span>
          </div>
          {report.urgency_edited && (
            <p className="mt-1.5 text-xs text-slate-600">
              Set by coordinator. From the rules:{' '}
              {report.original_urgency ? LEVEL_LABEL[report.original_urgency] : 'no urgency'}.
            </p>
          )}
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close report details"
          className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
        >
          <X size={18} aria-hidden="true" />
        </button>
      </header>

      {/* Focusable so that it can be scrolled with the keyboard */}
      <div
        ref={body}
        role="region"
        tabIndex={0}
        aria-label="Report details"
        className="min-h-0 flex-1 space-y-6 overflow-y-auto px-5 py-4 -outline-offset-2"
      >
        <section>
          <h3 className="section-label">Message as received</h3>
          <blockquote
            dir="auto"
            className="mt-2 rounded-r-lg border-l-4 border-slate-300 bg-slate-50 px-4 py-3 text-[15px] leading-6 break-words whitespace-pre-wrap"
          >
            {report.text}
          </blockquote>
        </section>

        {(duplicate || duplicateIncomplete(report)) && (
          <section className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-[13px] text-amber-900">
            <p className="flex items-center gap-2 font-semibold">
              <Copy size={14} aria-hidden="true" />
              {duplicate ?? 'Duplicate check incomplete'}
            </p>
            <p className="mt-1">Nothing is merged or removed.</p>
            {report.duplicate_of !== null && linked && (
              <button
                type="button"
                onClick={() => onSelect(report.duplicate_of!)}
                className="mt-2 inline-flex items-center gap-1 rounded-md border border-amber-400 bg-white px-2.5 py-1 font-semibold text-slate-900 hover:bg-amber-100"
              >
                Open {report.duplicate_of}
                <ArrowRight size={14} aria-hidden="true" />
              </button>
            )}
          </section>
        )}

        <section>
          <h3 className="section-label">Key facts</h3>
          <dl className="mt-2 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-slate-200 bg-slate-200">
            <Fact label="Barangay">
              {report.barangay?.name ?? <span className="text-amber-900">Not confirmed</span>}
            </Fact>
            <Fact label="City">{report.barangay?.city ?? 'Not confirmed'}</Fact>
            <Fact label="Need">{report.need ? words(report.need) : 'Not read'}</Fact>
            <Fact label="Hazard">{report.hazard ? words(report.hazard) : 'Not read'}</Fact>
            <Fact label="People">{report.people ?? 'Not stated'}</Fact>
            <Fact label="Vulnerable">
              {report.vulnerable.length > 0
                ? report.vulnerable.map(words).join(', ')
                : report.need === null
                  ? 'Not read'
                  : 'None mentioned'}
            </Fact>
          </dl>
          <p className="mt-1.5 text-[11px] text-slate-500">
            Extracted by AI from the message. Place is barangay-level.
          </p>
        </section>

        <section>
          <h3 className="section-label">Why this priority</h3>
          {report.reasons.length > 0 ? (
            <ul className="mt-2 list-disc space-y-1 pl-4 text-sm">
              {report.reasons.map((reason) => (
                <li key={reason}>{words(reason)}.</li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-sm text-slate-600">
              No urgency was set, so there are no reasons. Read the message.
            </p>
          )}
        </section>

        {report.barangay && (
          <AreaSection place={report.barangay} hazard={areaHazard} facilities={facilities} />
        )}

        <section>
          <h3 className="section-label mb-3">Processing steps</h3>
          <Steps report={report} processing={processing} />
        </section>
      </div>

      {/* Keyed by report, so entries never carry over to another one */}
      <DecisionBar
        key={`${dataset}|${report.id}|${report.received_at}`}
        report={report}
        processing={processing}
        pending={pending}
        others={others}
        shapes={shapes}
        onDecide={onDecide}
        onRetry={onRetry}
      />
    </aside>
  )
}
