import { CircleAlert, CircleCheck, Siren, TriangleAlert, X } from 'lucide-react'
import { useCallback, useRef, useState } from 'react'

export interface Toast {
  key: number
  level: 'success' | 'warning' | 'error' | 'critical'
  message: string
  /** Offers to open this report */
  reportId?: string
}

const STYLE = {
  success: { icon: CircleCheck, tone: 'border-emerald-300 text-emerald-800' },
  warning: { icon: TriangleAlert, tone: 'border-amber-400 text-amber-800' },
  error: { icon: CircleAlert, tone: 'border-red-400 text-red-800' },
  critical: { icon: Siren, tone: 'border-red-700 text-red-800' },
}

export function useToasts() {
  const [toasts, setToasts] = useState<Toast[]>([])
  const next = useRef(0)

  const dismiss = useCallback((key: number) => {
    setToasts((old) => old.filter((toast) => toast.key !== key))
  }, [])

  const show = useCallback(
    (toast: Omit<Toast, 'key'>) => {
      const key = ++next.current
      // Only the passing toasts are trimmed. Errors stay until they are closed.
      setToasts((old) => {
        const next = [...old, { ...toast, key }]
        const passing = next.filter((t) => t.level !== 'error').slice(-4)
        return next.filter((t) => t.level === 'error' || passing.includes(t))
      })
      // Errors stay until closed
      if (toast.level !== 'error') window.setTimeout(() => dismiss(key), 8000)
    },
    [dismiss],
  )

  /** Drop offers to open reports that belong to another database. */
  const dropReportToasts = useCallback(() => {
    setToasts((old) => old.filter((toast) => toast.reportId === undefined))
  }, [])

  return { toasts, show, dismiss, dropReportToasts }
}

export function Toasts({
  toasts,
  onDismiss,
  onOpen,
}: {
  toasts: Toast[]
  onDismiss: (key: number) => void
  onOpen: (id: string) => void
}) {
  return (
    <div
      aria-live="polite"
      className="pointer-events-none fixed top-20 left-1/2 z-40 flex max-h-[70vh] w-96 overflow-y-auto -translate-x-1/2 flex-col gap-2"
    >
      {toasts.map((toast) => {
        const { icon: Icon, tone } = STYLE[toast.level]
        return (
          <div
            key={toast.key}
            className={`pointer-events-auto flex animate-slide-in items-start gap-2.5 rounded-lg border-l-4 bg-white px-3 py-2.5 text-[13px] shadow-lg ring-1 ring-slate-200 ${tone}`}
          >
            <Icon size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
            <div className="min-w-0 flex-1 text-slate-800">
              <p className="break-words">{toast.message}</p>
              {toast.reportId !== undefined && (
                <button
                  type="button"
                  onClick={() => {
                    onOpen(toast.reportId!)
                    onDismiss(toast.key)
                  }}
                  className="mt-1 font-semibold text-accent underline underline-offset-2"
                >
                  Open {toast.reportId}
                </button>
              )}
            </div>
            <button
              type="button"
              onClick={() => onDismiss(toast.key)}
              aria-label="Dismiss message"
              className="rounded p-0.5 text-slate-500 hover:bg-slate-100"
            >
              <X size={14} aria-hidden="true" />
            </button>
          </div>
        )
      })}
    </div>
  )
}
