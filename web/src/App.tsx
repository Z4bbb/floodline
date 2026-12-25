import { CloudOff, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { post, useBarangays, useSnapshot, type DecisionRequest } from './api'
import { DetailPanel } from './components/DetailPanel'
import { MapBoundary } from './components/MapBoundary'
import { MapView } from './components/MapView'
import { NewReportDialog } from './components/NewReportDialog'
import { focusCard, QueueRail, type Chip } from './components/QueueRail'
import { Toasts, useToasts } from './components/Toasts'
import { SimulationBanner, TopBar } from './components/TopBar'
import { EmptyState } from './components/ui'
import {
  areasOf,
  emptyCounts,
  LEVEL_LABEL,
  levelOf,
  matchesSearch,
  needsAttention,
} from './format'
import {
  DEFAULT_LAYERS,
  useLayer,
  useRainfall,
  type AreaHazard,
  type Facilities,
  type HazardShapes,
  type LayerToggles,
} from './layers'
import type { Level, PlaceFilter, Report, Segment } from './types'
import { useArrivals } from './useArrivals'

const NO_REPORTS: Report[] = []
// How long an unprocessed report may still just be in progress
const PROCESSING_MS = 60000

export function App() {
  const { data, updatedAt, failed, refresh, reset } = useSnapshot()
  const { shapes, failed: shapesFailed } = useBarangays()
  const [layers, setLayers] = useState<LayerToggles>(DEFAULT_LAYERS)
  const rain = useRainfall()
  const { toasts, show, dismiss, dropReportToasts } = useToasts()
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [segment, setSegment] = useState<Segment>('open')
  const [query, setQuery] = useState('')
  const [level, setLevel] = useState<Level | null>(null)
  const [place, setPlace] = useState<PlaceFilter>(null)
  const [session, setSession] = useState(0)
  const [demoBusy, setDemoBusy] = useState(false)
  const [pending, setPending] = useState<ReadonlySet<string>>(new Set())
  // The database the open dialog was started on, or null when it is closed
  const [composedOn, setComposedOn] = useState<string | null>(null)
  const composing = composedOn !== null
  const [draft, setDraft] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const focusDetail = useRef(false)
  // Read after a request returns, when the state it was sent from may be gone
  const composingNow = useRef(composing)
  const datasetNow = useRef(data?.dataset)
  useEffect(() => {
    composingNow.current = composing
    datasetNow.current = data?.dataset
  }, [composing, data])

  const all = data?.reports ?? NO_REPORTS
  const simulation = data?.simulation ?? null
  const selected = all.find((report) => report.id === selectedId) ?? null
  const areas = useMemo(() => areasOf(all), [all])
  // Layers are fetched the first time the map or the open report needs them
  const placed = Boolean(selected?.barangay)
  const hazard = useLayer<HazardShapes>('/api/layers/hazard', layers.hazard)
  const facilities = useLayer<Facilities>(
    '/api/layers/facilities',
    layers.hospital || layers.school || layers.hall || placed,
  )
  const areaHazard = useLayer<AreaHazard>('/api/layers/barangay-hazard', placed)

  const busy = submitting || simulation?.running === true
  const processing = new Set(
    all
      .filter(
        (report) =>
          busy &&
          report.state === 'open' &&
          report.processing === 'unprocessed' &&
          Date.now() - Date.parse(report.received_at) < PROCESSING_MS,
      )
      .map((report) => report.id),
  )

  const inSegment: Record<Segment, (report: Report) => boolean> = {
    open: (report) => report.state === 'open',
    attention: (report) => !processing.has(report.id) && needsAttention(report),
    decided: (report) => report.state !== 'open',
  }
  const totals: Record<Segment, number> = {
    open: all.filter(inSegment.open).length,
    attention: all.filter(inSegment.attention).length,
    decided: all.filter(inSegment.decided).length,
  }
  const counts = emptyCounts()
  let unplaced = 0
  for (const report of all) {
    if (report.state !== 'open' || processing.has(report.id)) continue
    counts[levelOf(report)] += 1
    if (report.barangay === null) unplaced += 1
  }

  const visible = all.filter(
    (report) =>
      inSegment[segment](report) &&
      (level === null || levelOf(report) === level) &&
      (place === null ||
        (place.kind === 'unplaced'
          ? report.barangay === null
          : report.barangay?.code === place.code)) &&
      matchesSearch(report, query),
  )

  const chips: Chip[] = []
  if (level !== null) {
    chips.push({ label: LEVEL_LABEL[level], onRemove: () => setLevel(null) })
  }
  if (place !== null) {
    let label = 'No confirmed place'
    if (place.kind === 'barangay') {
      const area = areas.get(place.code)
      const shape = shapes?.features.find((f) => f.properties.code === place.code)?.properties
      label = `${area?.name ?? shape?.barangay ?? place.code}, ${area?.city ?? shape?.city ?? ''}`
    }
    chips.push({ label, onRemove: () => setPlace(null) })
  }

  /** Ids mean something else in another database, so nothing may carry over. */
  const clearView = useCallback(() => {
    setSelectedId(null)
    setSegment('open')
    setQuery('')
    setLevel(null)
    setPlace(null)
    setPending(new Set())
    setSession((n) => n + 1)
    dropReportToasts()
  }, [dropReportToasts])

  const { fresh, restart } = useArrivals(data, clearView, (report) =>
    show({
      level: 'critical',
      message: `New critical report ${report.id}${
        report.barangay ? ` in ${report.barangay.name}` : ', place not confirmed'
      }.`,
      reportId: report.id,
    }),
  )

  const pulse = useMemo(
    () => new Set(all.flatMap((r) => (fresh.has(r.id) && r.barangay ? [r.barangay.code] : []))),
    [all, fresh],
  )

  const open = useCallback((id: string, viaKeyboard: boolean) => {
    // Focus now if the panel is showing, otherwise once it has been rendered
    focusDetail.current = viaKeyboard && heading.current === null
    if (viaKeyboard) heading.current?.focus()
    setSelectedId(id)
  }, [])

  // The panel may not exist yet when a report is first opened
  useEffect(() => {
    if (focusDetail.current && selectedId !== null) {
      heading.current?.focus()
      focusDetail.current = false
    }
  }, [selectedId])

  const close = useCallback(() => {
    if (selectedId === null) return
    setSelectedId(null)
    focusCard(selectedId)
  }, [selectedId])

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape' && !event.defaultPrevented) close()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [close])

  /** dataset is the one on screen when the user clicked, never a later one. */
  async function act(
    dataset: string,
    id: string,
    action: 'decision' | 'retry',
    body?: DecisionRequest,
  ) {
    const key = `${dataset}|${id}`
    setPending((old) => new Set(old).add(key))
    // The focused button is about to be disabled or replaced
    heading.current?.focus()
    const url = `/api/reports/${encodeURIComponent(id)}/${action}`
    const reply = await post(url, { ...body, dataset })
    show({ level: reply.level, message: reply.message })
    refresh()
    setPending((old) => new Set([...old].filter((other) => other !== key)))
  }

  async function submitReport(dataset: string) {
    setSubmitting(true)
    setSubmitError(null)
    // So that the report shows in the queue while it is processed
    const early = window.setTimeout(refresh, 700)
    const reply = await post('/api/reports', { text: draft, dataset })
    window.clearTimeout(early)
    setSubmitting(false)
    refresh()
    if (!reply.ok) {
      // The text is kept
      setSubmitError(reply.message)
      if (!composingNow.current) show({ level: 'error', message: reply.message })
      return
    }
    setDraft('')
    const id = dataset === datasetNow.current ? reply.report?.id : undefined
    if (composingNow.current && id !== undefined) {
      setComposedOn(null)
      setSegment('open')
      setQuery('')
      setLevel(null)
      setPlace(null)
      open(id, true)
      show({ level: reply.level, message: reply.message })
    } else {
      setComposedOn(null)
      show({ level: reply.level, message: reply.message, reportId: id })
    }
  }

  async function changeDemo(action: 'start' | 'stop') {
    setDemoBusy(true)
    const reply = await post(`/api/simulation/${action}`)
    setDemoBusy(false)
    if (!reply.ok) {
      show({ level: reply.level, message: reply.message })
      refresh()
      return
    }
    restart(action === 'start')
    clearView()
    reset()
    show({
      level: reply.level,
      message:
        action === 'start'
          ? 'Live demo started. It uses a separate practice database.'
          : 'Demo stopped. Showing your own reports again.',
    })
  }

  function pickBarangay(code: string) {
    setPlace({ kind: 'barangay', code })
    setLevel(null)
    setQuery('')
    // The map also counts decided reports, so show the list that has them
    const here = all.filter((report) => report.barangay?.code === code)
    if (here.length > 0 && !here.some(inSegment[segment])) {
      setSegment(here.some(inSegment.open) ? 'open' : 'decided')
    }
    if (selected !== null && selected.barangay?.code !== code) setSelectedId(null)
  }

  function showUnplaced() {
    // So that the list matches the number on the notice
    setSegment('open')
    setLevel(null)
    setQuery('')
    setPlace(place?.kind === 'unplaced' ? null : { kind: 'unplaced' })
  }

  function toggleLevel(next: Level) {
    if (segment === 'decided') setSegment('open')
    setLevel(level === next ? null : next)
  }

  const blocked = data === null && failed

  return (
    <div className="flex h-full min-w-[1024px] flex-col">
      <TopBar
        counts={data === null ? null : counts}
        active={level}
        onToggle={toggleLevel}
        updatedAt={updatedAt}
        stale={failed}
        simulation={simulation}
        demoBusy={demoBusy}
        onStartDemo={() => void changeDemo('start')}
        onStopDemo={() => void changeDemo('stop')}
        onNewReport={() => {
          if (!data) return
          setSubmitError(null)
          setComposedOn(data.dataset)
        }}
      />
      {simulation && <SimulationBanner simulation={simulation} />}
      {blocked ? (
        <main className="flex flex-1 items-center justify-center">
          <div role="alert" className="rounded-xl border border-slate-200 bg-white shadow-sm">
            <EmptyState icon={CloudOff} title="The reports could not be loaded">
              <p>Check that the Floodline API is running on this computer.</p>
              <button
                type="button"
                onClick={refresh}
                className="mt-4 inline-flex items-center gap-2 rounded-lg bg-accent px-4 py-2 font-semibold text-white hover:bg-accent-strong"
              >
                <RefreshCw size={16} aria-hidden="true" />
                Retry
              </button>
            </EmptyState>
          </div>
        </main>
      ) : (
        <main className="flex min-h-0 flex-1">
          <QueueRail
            reports={visible}
            loading={data === null}
            totals={totals}
            segment={segment}
            onSegment={setSegment}
            query={query}
            onQuery={setQuery}
            chips={chips}
            selectedId={selectedId}
            processing={processing}
            fresh={fresh}
            onOpen={open}
            onMove={(id) => {
              if (selectedId !== null) setSelectedId(id)
            }}
          />
          <div className="relative min-w-0 flex-1 overflow-hidden">
            <MapBoundary>
              <MapView
                shapes={shapes}
                shapesFailed={shapesFailed}
                areas={areas}
                reportsLoaded={data !== null}
                unplaced={unplaced}
                unplacedActive={place?.kind === 'unplaced'}
                onUnplaced={showUnplaced}
                selectedId={selectedId}
                selectedCode={selected?.barangay?.code ?? null}
                filterCode={place?.kind === 'barangay' ? place.code : null}
                onPick={pickBarangay}
                session={session}
                pulse={pulse}
                layers={layers}
                onToggleLayer={(name) => setLayers((old) => ({ ...old, [name]: !old[name] }))}
                hazard={hazard}
                facilities={facilities}
                rain={rain}
              />
            </MapBoundary>
            {data && selected && (
              <DetailPanel
                dataset={data.dataset}
                areaHazard={areaHazard}
                facilities={facilities}
                report={selected}
                linked={all.some((report) => report.id === selected.duplicate_of)}
                headingRef={heading}
                onClose={close}
                onSelect={(id) => open(id, true)}
                processing={processing.has(selected.id)}
                pending={pending.has(`${data.dataset}|${selected.id}`)}
                others={all
                  .filter((report) => report.id !== selected.id)
                  .sort((a, b) => a.id.localeCompare(b.id))}
                shapes={shapes}
                onDecide={(body) => void act(data.dataset, selected.id, 'decision', body)}
                onRetry={() => void act(data.dataset, selected.id, 'retry')}
              />
            )}
          </div>
        </main>
      )}
      {composedOn !== null && (
        <NewReportDialog
          stale={data !== null && data.dataset !== composedOn}
          text={draft}
          onText={setDraft}
          pending={submitting}
          error={submitError}
          demo={simulation !== null}
          onSubmit={() => void submitReport(composedOn)}
          onClose={() => setComposedOn(null)}
        />
      )}
      <Toasts toasts={toasts} onDismiss={dismiss} onOpen={(id) => open(id, true)} />
    </div>
  )
}
