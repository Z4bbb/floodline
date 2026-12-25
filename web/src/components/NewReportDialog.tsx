import { LoaderCircle, TriangleAlert, X } from 'lucide-react'
import { useLayoutEffect, useRef } from 'react'

const MAX = 2000

/** A modal dialog: the browser keeps focus inside it and returns it on closing. */
export function NewReportDialog({
  text,
  onText,
  pending,
  error,
  demo,
  stale,
  onSubmit,
  onClose,
}: {
  /** The database changed since the dialog was opened */
  stale: boolean
  text: string
  onText: (text: string) => void
  pending: boolean
  error: string | null
  demo: boolean
  onSubmit: () => void
  onClose: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  useLayoutEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => element?.close()
  }, [])

  return (
    <dialog
      ref={dialog}
      aria-labelledby="new-report-title"
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      onKeyDown={(event) => {
        // Stops the same key press from also closing the report panel
        if (event.key === 'Escape') {
          event.preventDefault()
          onClose()
        }
      }}
      className="m-auto w-[560px] max-w-[92vw] rounded-xl bg-white p-0 text-slate-900 shadow-2xl backdrop:bg-slate-900/40"
    >
      <form
        onSubmit={(event) => {
          event.preventDefault()
          onSubmit()
        }}
      >
        <header className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <h2 id="new-report-title" className="text-lg font-bold tracking-tight">
            New report
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </header>
        <div className="space-y-3 px-5 py-4">
          <p className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-[13px] text-amber-900">
            <TriangleAlert size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
            <span>
              <strong>Fictional data only.</strong> No real names, numbers or addresses. Submitting
              sends the text to DeepSeek.
              {demo && ' While the demo is on, it goes into the practice database.'}
            </span>
          </p>
          <label className="block text-xs font-semibold text-slate-700">
            Message
            <textarea
              autoFocus
              rows={7}
              maxLength={MAX}
              readOnly={pending}
              value={text}
              onChange={(event) => onText(event.target.value)}
              className="mt-1 w-full resize-y rounded-lg border border-slate-300 px-3 py-2 text-sm leading-6 font-normal read-only:bg-slate-50"
            />
          </label>
          <p className="text-right text-[11px] text-slate-500">
            {text.length} / {MAX}
          </p>
          {stale && (
            <p role="alert" className="text-[13px] font-semibold text-amber-900">
              The database changed. Your text is kept: close and reopen this dialog to send it.
            </p>
          )}
          {error && (
            <p
              role="alert"
              className="rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-[13px] text-red-800"
            >
              {error}
            </p>
          )}
        </div>
        <footer className="flex items-center justify-end gap-2 border-t border-slate-200 bg-slate-50 px-5 py-3">
          <p role="status" className="mr-auto text-xs text-slate-600">
            {pending ? 'Processing. This can take a while.' : ''}
          </p>
          <button
            type="button"
            onClick={onClose}
            className="h-9 rounded-md border border-slate-300 bg-white px-3 text-[13px] font-semibold hover:bg-slate-100"
          >
            Close
          </button>
          <button
            type="submit"
            disabled={pending || stale || text.trim() === ''}
            className="inline-flex h-9 items-center gap-2 rounded-md bg-accent px-4 text-[13px] font-semibold text-white hover:bg-accent-strong disabled:cursor-not-allowed disabled:opacity-50"
          >
            {pending && <LoaderCircle size={14} aria-hidden="true" className="animate-spin" />}
            Submit report
          </button>
        </footer>
      </form>
    </dialog>
  )
}
