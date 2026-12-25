/**
 * The coordinator's controls. Nothing is preselected, and every decision takes a
 * deliberate second step. The parent keys this by report, so nothing carries over.
 */

import { Check, LoaderCircle, Pencil, RotateCw, X } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import type { DecisionRequest } from '../api'
import { formatTime, LEVEL_LABEL, words } from '../format'
import type { BarangayShapes, Report, Urgency } from '../types'
import { BarangayPicker } from './BarangayPicker'

const URGENCIES: Urgency[] = ['critical', 'high', 'medium', 'low']
const CLEAR = 'clear'
const NO_EDIT = { urgency: '' as Urgency | '', barangay: '', duplicate: '' }

const primary =
  'inline-flex h-9 items-center justify-center gap-1.5 rounded-md bg-accent px-3 text-[13px] font-semibold text-white hover:bg-accent-strong disabled:cursor-not-allowed disabled:opacity-50'
const secondary =
  'inline-flex h-9 items-center justify-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 text-[13px] font-semibold text-slate-800 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50'
const field = 'mt-1 h-9 w-full rounded-md border border-slate-300 bg-white px-2 text-sm'

function approveBlocker(report: Report): string | null {
  if (report.processing === 'unprocessed') {
    return 'Approve is unavailable: this report was not processed. Retry it, edit it with an urgency, or reject it.'
  }
  if (report.processing === 'manual_review') {
    return 'Approve is unavailable: this report needs manual review. Edit it with an urgency, or reject it.'
  }
  if (report.urgency === null) {
    return 'Approve is unavailable: there is no urgency. Edit it with an urgency, or reject it.'
  }
  return null
}

export function DecisionBar({
  report,
  processing,
  pending,
  others,
  shapes,
  onDecide,
  onRetry,
}: {
  report: Report
  /** Still being read, so it cannot be decided yet */
  processing: boolean
  pending: boolean
  others: Report[]
  shapes: BarangayShapes | null
  onDecide: (body: DecisionRequest) => void
  onRetry: () => void
}) {
  const [mode, setMode] = useState<'approve' | 'edit' | 'reject' | null>(null)
  const [edit, setEdit] = useState(NO_EDIT)
  const [reason, setReason] = useState('')

  const dirty = Boolean(edit.urgency || edit.barangay || edit.duplicate)
  const blocker = approveBlocker(report)
  const needsUrgency = report.original_urgency === null

  function saveEdit() {
    onDecide({
      action: 'edit',
      // Fields left unset are not sent
      urgency: edit.urgency || undefined,
      barangay_code: edit.barangay || undefined,
      duplicate_of: edit.duplicate === CLEAR ? undefined : edit.duplicate || undefined,
      clear_duplicate: edit.duplicate === CLEAR ? true : undefined,
    })
  }

  let content: ReactNode
  if (report.decision !== null) {
    content = (
      <p className="mt-1 text-[13px] text-slate-700">
        {words(report.state)} on {formatTime(report.decision.decided_at)}. Decisions cannot be
        changed.
      </p>
    )
  } else if (processing) {
    content = (
      <p className="mt-1 flex items-center gap-2 text-[13px] text-slate-700">
        <LoaderCircle size={14} aria-hidden="true" className="animate-spin" />
        Still processing. You can decide when it finishes.
      </p>
    )
  } else if (mode === 'approve') {
    content = dirty ? (
      <div className="mt-2 space-y-2">
        <p className="text-[13px] text-amber-900">
          Not approved: you have unsaved edit fields. Save them as an edit, or clear them first.
        </p>
        <div className="flex gap-2">
          <button type="button" autoFocus className={primary} onClick={() => setMode('edit')}>
            Back to edit
          </button>
          <button type="button" className={secondary} onClick={() => setEdit(NO_EDIT)}>
            Clear edit fields
          </button>
        </div>
      </div>
    ) : (
      <div className="mt-2 space-y-2">
        <p className="text-[13px] text-slate-800">
          Approve {report.id} as{' '}
          <strong>{report.urgency ? LEVEL_LABEL[report.urgency] : 'no urgency'}</strong>? Decisions
          cannot be changed.
        </p>
        <div className="flex gap-2">
          <button
            type="button"
            className={primary}
            disabled={pending}
            onClick={() => onDecide({ action: 'approve' })}
          >
            <Check size={14} aria-hidden="true" />
            Confirm approval
          </button>
          {/* Focused first, so pressing Enter twice does not approve */}
          <button type="button" autoFocus className={secondary} onClick={() => setMode(null)}>
            Cancel
          </button>
        </div>
      </div>
    )
  } else if (mode === 'edit') {
    content = (
      <form
        className="mt-2 space-y-3"
        onSubmit={(event) => {
          event.preventDefault()
          saveEdit()
        }}
      >
        <label className="block text-xs font-semibold text-slate-700">
          Urgency{needsUrgency && ' (required)'}
          <select
            autoFocus
            className={field}
            value={edit.urgency}
            onChange={(e) => setEdit({ ...edit, urgency: e.target.value as Urgency | '' })}
          >
            <option value="">No change</option>
            {URGENCIES.map((level) => (
              <option key={level} value={level}>
                {LEVEL_LABEL[level]}
              </option>
            ))}
          </select>
        </label>
        <BarangayPicker
          shapes={shapes}
          candidates={report.candidates}
          value={edit.barangay}
          onChange={(barangay) => setEdit((old) => ({ ...old, barangay }))}
        />
        <label className="block text-xs font-semibold text-slate-700">
          Duplicate link
          <select
            className={field}
            value={edit.duplicate}
            onChange={(e) => setEdit({ ...edit, duplicate: e.target.value })}
          >
            <option value="">No change</option>
            <option value={CLEAR}>Clear the duplicate link</option>
            {others.map((other) => (
              <option key={other.id} value={other.id}>
                Duplicate of {other.id}
                {other.barangay ? ` (${other.barangay.name})` : ''}
              </option>
            ))}
          </select>
        </label>
        <p className="text-[11px] text-slate-500">
          Change at least one field. Saving is final: decisions cannot be changed.
        </p>
        <div className="flex gap-2">
          <button
            type="submit"
            className={primary}
            disabled={pending || !dirty || (needsUrgency && !edit.urgency)}
          >
            Save edit
          </button>
          <button
            type="button"
            className={secondary}
            onClick={() => {
              setEdit(NO_EDIT)
              setMode(null)
            }}
          >
            Cancel
          </button>
        </div>
      </form>
    )
  } else if (mode === 'reject') {
    content = (
      <form
        className="mt-2 space-y-2"
        onSubmit={(event) => {
          event.preventDefault()
          onDecide({ action: 'reject', reason: reason.trim() })
        }}
      >
        <label className="block text-xs font-semibold text-slate-700">
          Reason for rejecting (required)
          <textarea
            autoFocus
            rows={3}
            maxLength={500}
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm font-normal"
          />
        </label>
        <p className="text-[11px] text-slate-500">
          {reason.length} of 500. Decisions cannot be changed.
        </p>
        <div className="flex gap-2">
          <button
            type="submit"
            disabled={pending || reason.trim() === ''}
            className="inline-flex h-9 items-center rounded-md bg-red-700 px-3 text-[13px] font-semibold text-white hover:bg-red-800 disabled:cursor-not-allowed disabled:opacity-50"
          >
            Reject report
          </button>
          <button type="button" className={secondary} onClick={() => setMode(null)}>
            Cancel
          </button>
        </div>
      </form>
    )
  } else {
    content = (
      <div className="mt-2 space-y-2">
        {blocker && <p className="text-[13px] text-amber-900">{blocker}</p>}
        {report.processing === 'unprocessed' && (
          <button type="button" className={`${secondary} w-full`} disabled={pending} onClick={onRetry}>
            <RotateCw size={14} aria-hidden="true" />
            Retry processing
          </button>
        )}
        <div className="grid grid-cols-3 gap-2">
          <button
            type="button"
            className={primary}
            disabled={pending || blocker !== null}
            onClick={() => setMode('approve')}
          >
            <Check size={14} aria-hidden="true" />
            Approve
          </button>
          <button type="button" className={secondary} disabled={pending} onClick={() => setMode('edit')}>
            <Pencil size={14} aria-hidden="true" />
            Edit
          </button>
          <button
            type="button"
            className={secondary}
            disabled={pending}
            onClick={() => setMode('reject')}
          >
            <X size={14} aria-hidden="true" />
            Reject
          </button>
        </div>
        {dirty && <p className="text-[11px] text-amber-900">You have unsaved edit fields.</p>}
      </div>
    )
  }

  return (
    <footer
      aria-busy={pending}
      onKeyDown={(event) => {
        // Esc leaves the form before it closes the panel. The entries are kept.
        if (event.key === 'Escape' && mode !== null && !event.defaultPrevented) {
          event.preventDefault()
          setMode(null)
        }
      }}
      className="max-h-[65%] shrink-0 overflow-y-auto border-t border-slate-300 bg-slate-50 px-5 py-3 shadow-[0_-4px_12px_rgb(15_23_42/0.05)]"
    >
      <p className="section-label flex items-center gap-2">
        Your decision
        {pending && (
          <span role="status" className="flex items-center gap-1 tracking-normal normal-case">
            <LoaderCircle size={12} aria-hidden="true" className="animate-spin" />
            Working
          </span>
        )}
      </p>
      {content}
    </footer>
  )
}
