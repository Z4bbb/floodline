import { LoaderCircle, MapPinOff } from 'lucide-react'
import {
  LngLatBounds,
  Map as MapLibreMap,
  Marker,
  NavigationControl,
  type StyleSpecification,
} from 'maplibre-gl'
import { useCallback, useEffect, useRef, useState } from 'react'
import { countsText, LEVEL_COLOR, LEVEL_LABEL, LEVELS, statesText } from '../format'
import {
  FACILITY,
  type Facilities,
  type HazardShapes,
  type LayerName,
  type LayerToggles,
  type Rain,
  type Resource,
} from '../layers'
import type { Area, BarangayShapes, Level } from '../types'
import { HazardLegend, LayerSwitches, RainCard } from './MapControls'
import {
  FACILITY_SOURCE,
  facilityLayer,
  HAZARD_SOURCE,
  MIN_ZOOM,
  useOverlays,
} from './mapOverlays'
import { LevelBars } from './ui'

const BASEMAP = 'https://tiles.openfreemap.org/styles/positron'
const SOURCE = 'barangays'
const FILL = 'barangay-fill'
const FALLBACK_STYLE: StyleSpecification = {
  version: 8,
  sources: {},
  layers: [{ id: 'background', type: 'background', paint: { 'background-color': '#eef2f6' } }],
}
const SHORT: Record<Level, string> = {
  critical: 'CRIT',
  high: 'HIGH',
  medium: 'MED',
  low: 'LOW',
  none: 'UNRATED',
}

type Shape = BarangayShapes['features'][number]

function boundsOf(features: Shape[]): LngLatBounds | null {
  const bounds = new LngLatBounds()
  for (const { geometry } of features) {
    const polygons = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates
    for (const rings of polygons) {
      for (const [lon, lat] of rings[0]) bounds.extend([lon, lat])
    }
  }
  return bounds.isEmpty() ? null : bounds
}

export function MapView({
  shapes,
  shapesFailed,
  areas,
  reportsLoaded,
  unplaced,
  unplacedActive,
  onUnplaced,
  selectedId,
  selectedCode,
  filterCode,
  onPick,
  session,
  pulse,
  layers,
  onToggleLayer,
  hazard,
  facilities,
  rain,
}: {
  layers: LayerToggles
  onToggleLayer: (name: LayerName) => void
  hazard: Resource<HazardShapes>
  facilities: Resource<Facilities>
  rain: Resource<Rain>
  /** Changes when the server changes database */
  session: number
  /** Barangays with a report that has just arrived */
  pulse: ReadonlySet<string>
  shapes: BarangayShapes | null
  shapesFailed: boolean
  areas: Map<string, Area>
  reportsLoaded: boolean
  /** Open reports with no confirmed place */
  unplaced: number
  unplacedActive: boolean
  onUnplaced: () => void
  selectedId: string | null
  selectedCode: string | null
  filterCode: string | null
  onPick: (code: string) => void
}) {
  const container = useRef<HTMLDivElement>(null)
  const [map, setMap] = useState<MapLibreMap | null>(null)
  const [basemapFailed, setBasemapFailed] = useState(false)
  const [layersReady, setLayersReady] = useState(false)
  const [hover, setHover] = useState<{ code: string; x: number; y: number } | null>(null)
  const markers = useRef(new Map<string, { marker: Marker; el: HTMLButtonElement }>())
  // How many barangays the last automatic fit covered
  const fit = useRef({ session, count: 0 })
  // Once the user pans or zooms, the map is theirs
  const userMoved = useRef(false)
  const [failed, setFailed] = useState(false)
  const [drawn, setDrawn] = useState(false)
  // Every map call from React goes through this: a broken map must only fail itself
  const guard = useCallback((run: () => void) => {
    try {
      run()
    } catch {
      setFailed(true)
    }
  }, [])
  const pick = useRef(onPick)
  useEffect(() => {
    pick.current = onPick
  }, [onPick])

  // Create the map once. The basemap style is fetched first, so that without it
  // the barangays and markers still draw on a plain background.
  useEffect(() => {
    const controller = new AbortController()
    let instance: MapLibreMap | null = null
    const created = markers.current
    let watchdog: number | undefined
    let rendered = false

    // A shader or context error is thrown from the map's own animation frame
    const onWindowError = (event: ErrorEvent) => {
      if (/shader|webgl/i.test(event.message)) setFailed(true)
    }
    window.addEventListener('error', onWindowError)

    async function start() {
      let style: StyleSpecification = FALLBACK_STYLE
      try {
        const response = await fetch(BASEMAP, {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]),
        })
        if (!response.ok) throw new Error('style not available')
        style = (await response.json()) as StyleSpecification
      } catch {
        if (controller.signal.aborted) return
        setBasemapFailed(true)
      }
      if (controller.signal.aborted || !container.current) return
      let next: MapLibreMap
      try {
        next = new MapLibreMap({
          container: container.current,
          style,
          center: [123.9, 10.32],
          zoom: 11,
          attributionControl: false,
          dragRotate: false,
          pitchWithRotate: false,
        })
      } catch {
        setFailed(true)
        return
      }
      instance = next
      next.on('webglcontextlost', () => setFailed(true))
      next.once('render', () => {
        rendered = true
      })
      next.once('load', () => setDrawn(true))
      watchdog = window.setTimeout(() => {
        // Slow tiles only end the loading message; nothing drawn at all is a failure
        if (!rendered && !document.hidden) setFailed(true)
        else setDrawn(true)
      }, 20000)
      next.touchZoomRotate.disableRotation()
      next.addControl(new NavigationControl({ showCompass: false }), 'top-left')
      next.on('error', (event) => {
        const source = (event as { sourceId?: string }).sourceId
        const ours = [SOURCE, HAZARD_SOURCE, FACILITY_SOURCE]
        if (source !== undefined && !ours.includes(source)) setBasemapFailed(true)
      })
      next.on('movestart', (event) => {
        // Only moves made by the user carry the browser event
        if ((event as { originalEvent?: Event }).originalEvent) userMoved.current = true
      })
      next.once('styledata', () => setMap(next))
    }

    void start()
    return () => {
      controller.abort()
      window.clearTimeout(watchdog)
      window.removeEventListener('error', onWindowError)
      try {
        created.forEach(({ marker }) => marker.remove())
        instance?.remove()
      } catch {
        // A map that has lost its graphics context may not close cleanly
      }
      created.clear()
      fit.current.count = 0
      userMoved.current = false
      setMap(null)
      setLayersReady(false)
      setDrawn(false)
    }
  }, [])

  // Barangay layers and their pointer events
  useEffect(() => {
    if (!map?.style || !shapes) return
    guard(() => {
    if (map.getSource(SOURCE)) return
    map.addSource(SOURCE, { type: 'geojson', data: shapes, promoteId: 'code' })
    const labels = map.getStyle().layers.find((layer) => layer.type === 'symbol')?.id
    map.addLayer(
      {
        id: FILL,
        type: 'fill',
        source: SOURCE,
        paint: {
          'fill-color': [
            'match',
            ['coalesce', ['feature-state', 'level'], ''],
            'critical',
            LEVEL_COLOR.critical.solid,
            'high',
            LEVEL_COLOR.high.solid,
            'medium',
            LEVEL_COLOR.medium.solid,
            'low',
            LEVEL_COLOR.low.solid,
            'none',
            LEVEL_COLOR.none.solid,
            'rgba(0,0,0,0)',
          ],
          'fill-opacity': ['case', ['boolean', ['feature-state', 'hover'], false], 0.5, 0.32],
        },
      },
      labels,
    )
    map.addLayer(
      {
        id: 'barangay-line',
        type: 'line',
        source: SOURCE,
        paint: { 'line-color': '#64748b', 'line-width': 0.6, 'line-opacity': 0.45 },
      },
      labels,
    )
    map.addLayer({
      id: 'barangay-emphasis',
      type: 'line',
      source: SOURCE,
      paint: {
        'line-color': [
          'case',
          ['boolean', ['feature-state', 'selected'], false],
          '#1e3a8a',
          '#334155',
        ],
        'line-width': [
          'case',
          ['boolean', ['feature-state', 'selected'], false],
          3,
          ['boolean', ['feature-state', 'hover'], false],
          1.8,
          0,
        ],
      },
    })

    let hovered: string | null = null
    const setHovered = (code: string | null) => {
      if (!map.style) return
      if (hovered !== null) map.setFeatureState({ source: SOURCE, id: hovered }, { hover: false })
      hovered = code
      if (code !== null) map.setFeatureState({ source: SOURCE, id: code }, { hover: true })
    }
    map.on('mousemove', FILL, (event) => {
      const code = event.features?.[0]?.properties.code as string | undefined
      if (code === undefined) return
      if (code !== hovered) setHovered(code)
      map.getCanvas().style.cursor = 'pointer'
      setHover({ code, x: event.point.x, y: event.point.y })
    })
    map.on('mouseleave', FILL, () => {
      setHovered(null)
      map.getCanvas().style.cursor = ''
      setHover(null)
    })
    map.on('click', FILL, (event) => {
      // A marker handles its own click; it may overlap a neighbouring barangay
      if ((event.originalEvent.target as Element).closest('.maplibregl-marker')) return
      // Nor does a click on a place icon pick the barangay under it
      const icons = (['hospital', 'school', 'hall'] as const)
        .map(facilityLayer)
        .filter((id) => map.getLayer(id))
      if (icons.length && map.queryRenderedFeatures(event.point, { layers: icons }).length) return
      const code = event.features?.[0]?.properties.code as string | undefined
      if (code !== undefined) pick.current(code)
    })
    setLayersReady(true)
    })
  }, [map, shapes, guard])

  const activeCode = selectedCode ?? filterCode

  // Colour by the highest urgency mapped there, and outline the selected barangay
  useEffect(() => {
    if (!map?.style || !layersReady) return
    guard(() => {
      map.removeFeatureState({ source: SOURCE })
      areas.forEach((area) => {
        map.setFeatureState({ source: SOURCE, id: area.code }, { level: area.highest })
      })
      if (activeCode !== null) {
        map.setFeatureState({ source: SOURCE, id: activeCode }, { selected: true })
      }
    })
  }, [map, layersReady, areas, activeCode, guard])

  // Count markers, updated in place so that keyboard focus is kept
  useEffect(() => {
    if (!map?.style) return
    guard(() => {
    for (const [code, { marker }] of markers.current) {
      if (!areas.has(code)) {
        marker.remove()
        markers.current.delete(code)
      }
    }
    areas.forEach((area) => {
      if (area.lat === null || area.lon === null) return
      let entry = markers.current.get(area.code)
      if (!entry) {
        const el = document.createElement('button')
        el.type = 'button'
        el.className = 'marker'
        el.append(document.createElement('span'), document.createElement('span'))
        el.children[1].className = 'marker-count'
        el.addEventListener('click', () => pick.current(area.code))
        const marker = new Marker({ element: el }).setLngLat([area.lon, area.lat])
        marker.addTo(map)
        entry = { marker, el }
        markers.current.set(area.code, entry)
      }
      const { el } = entry
      el.style.background = LEVEL_COLOR[area.highest].solid
      el.style.color = LEVEL_COLOR[area.highest].text
      el.children[0].textContent = SHORT[area.highest]
      el.children[1].textContent = String(area.total)
      el.dataset.active = String(area.code === activeCode)
      el.dataset.pulse = String(pulse.has(area.code))
      const label = `${area.name}, ${area.city}: ${statesText(area)}. By urgency: ${countsText(area.counts)}`
      el.setAttribute('aria-label', label)
      el.title = label
    })
    })
  }, [map, areas, activeCode, pulse, guard])

  // Fit to the mapped reports on load, and again as the first few barangays appear
  useEffect(() => {
    if (fit.current.session !== session) {
      fit.current = { session, count: 0 }
      userMoved.current = false
    }
    if (!map?.style || !shapes || !reportsLoaded || userMoved.current || selectedId !== null) return
    const first = fit.current.count === 0
    if (areas.size <= fit.current.count || (!first && areas.size > 5)) return
    fit.current.count = areas.size
    guard(() => {
      const busy = shapes.features.filter((f) => areas.has(f.properties.code))
      const bounds = boundsOf(busy)
      if (bounds) {
        map.fitBounds(bounds, { padding: 72, maxZoom: 13.5, duration: first ? 0 : 700 })
      }
    })
  }, [map, shapes, areas, reportsLoaded, session, selectedId, guard])

  // Fly to the barangay of the opened report. Polling does not move the map.
  useEffect(() => {
    if (!map?.style || !shapes || selectedId === null || selectedCode === null) return
    guard(() => {
      const shape = shapes.features.find((f) => f.properties.code === selectedCode)
      const bounds = shape ? boundsOf([shape]) : null
      if (!bounds) return
      const width = map.getContainer().clientWidth
      map.fitBounds(bounds, {
        padding: { top: 80, bottom: 80, left: 48, right: Math.min(450, width * 0.62) },
        maxZoom: 14,
        duration: 800,
      })
    })
  }, [map, shapes, selectedId, selectedCode, guard])

  const tip = useOverlays({
    map,
    ready: layersReady,
    baseFill: FILL,
    toggles: layers,
    hazard: hazard.data,
    facilities: facilities.data,
    rain: rain.data,
    guard,
  })

  // Keeps the controls clear of the report panel
  const clearOfPanel = selectedId !== null ? 'right-[410px] xl:right-[430px]' : 'right-2.5'
  const failedLayers = [
    layers.hazard && !hazard.data && hazard.failed && 'Flood hazard',
    (layers.hospital || layers.school || layers.hall) &&
      !facilities.data &&
      facilities.failed &&
      'Places',
  ].filter(Boolean)
  const zoomHint = layers.school || layers.hall

  // Handled by MapBoundary; unmounting closes the map
  if (failed) throw new Error('map unavailable')

  const hoverArea = hover ? areas.get(hover.code) : undefined
  const hoverShape = hover
    ? shapes?.features.find((f) => f.properties.code === hover.code)
    : undefined

  return (
    <div className="h-full w-full">
      <div
        ref={container}
        // isolate keeps the markers' z-index inside the map, under the overlays
        className="isolate h-full w-full bg-slate-100"
        role="region"
        aria-label="Map of barangays"
      />

      {!drawn && (
        <div
          role="status"
          className="pointer-events-none absolute inset-0 flex items-center justify-center"
        >
          <p className="flex items-center gap-2 rounded-full border border-slate-200 bg-white/95 px-4 py-2 text-xs font-medium text-slate-600 shadow-sm">
            <LoaderCircle size={14} aria-hidden="true" className="animate-spin" />
            Loading map
          </p>
        </div>
      )}

      <div className={`pointer-events-none absolute top-2.5 left-14 ${clearOfPanel}`}>
        <LayerSwitches toggles={layers} onToggle={onToggleLayer} />
      <div className="mt-2 flex w-64 flex-col gap-2">
        <div className="rounded-lg border border-slate-200 bg-white/95 px-3 py-2 text-xs text-slate-600 shadow-sm">
          Locations are <strong className="text-slate-900">barangay-level</strong>, not exact
          addresses. A marker sits at the barangay centre.
          {zoomHint && (
            <span className="mt-1 block">
              Zoom in to see barangay or town halls (level {MIN_ZOOM.hall}) and schools (level {MIN_ZOOM.school}).
              They are places on the map, not confirmed evacuation centres.
            </span>
          )}
        </div>
        {reportsLoaded && unplaced > 0 && (
          <button
            type="button"
            aria-pressed={unplacedActive}
            onClick={onUnplaced}
            className={`pointer-events-auto flex items-center gap-2 rounded-lg border px-3 py-2 text-left shadow-sm ${
              unplacedActive
                ? 'border-accent bg-accent-soft'
                : 'border-amber-300 bg-amber-50 hover:bg-amber-100'
            }`}
          >
            <MapPinOff size={18} aria-hidden="true" className="shrink-0 text-amber-800" />
            <span className="text-xs text-slate-700">
              <strong className="text-sm text-slate-900">{unplaced}</strong> open{' '}
              {unplaced === 1 ? 'report has' : 'reports have'} no confirmed place
              <span className="block font-semibold text-accent">Show in queue</span>
            </span>
          </button>
        )}
        <div role="status" className="flex flex-col gap-2">
          {basemapFailed && (
            <p className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
              The street map could not be fully loaded. Barangays and report counts still apply.
            </p>
          )}
          {shapesFailed && (
            <p className="rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-xs text-red-800">
              Barangay boundaries could not be loaded. Trying again.
            </p>
          )}
          {failedLayers.length > 0 && (
            <p className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
              Could not load: {failedLayers.join(', ')}. Trying again.
            </p>
          )}
        </div>
        <RainCard rain={rain} />
      </div>
      </div>

      <div className="absolute bottom-10 left-2.5 flex items-end gap-2">
      <div className="rounded-lg border border-slate-200 bg-white/95 px-3 py-2 shadow-sm">
        <p className="section-label">Highest urgency</p>
        <p className="text-[10px] text-slate-500">Open, approved and edited reports</p>
        <ul className="mt-1.5 space-y-1 text-xs text-slate-700">
          {LEVELS.map((level) => (
            <li key={level} className="flex items-center gap-2">
              <span
                aria-hidden="true"
                className="h-3 w-3 rounded-sm"
                style={{ background: LEVEL_COLOR[level].solid }}
              />
              <LevelBars level={level} />
              {LEVEL_LABEL[level]}
            </li>
          ))}
        </ul>
      </div>
      {layers.hazard && hazard.data && <HazardLegend />}
      </div>

      <p
        className={`absolute bottom-0 left-0 bg-white/85 px-2 py-0.5 text-[10px] leading-snug text-slate-600 ${clearOfPanel}`}
      >
        © OpenStreetMap contributors (map and places, ODbL) · OpenFreeMap · © OpenMapTiles ·
        Boundaries: OCHA/HDX (PSA, NAMRIA), CC BY 3.0 IGO, simplified · Flood hazard: Project NOAH
        (ODbL) · Weather: Open-Meteo.com (CC BY 4.0)
      </p>

      {tip && (
        <div
          className="pointer-events-none absolute z-10 max-w-64 rounded-lg bg-slate-900 px-3 py-2 text-xs text-white shadow-lg"
          style={{ left: tip.x + 14, top: tip.y + 14 }}
        >
          <p className="font-semibold break-words">{tip.name}</p>
          <p className="text-slate-300">
            {FACILITY[tip.kind].one}. Not a confirmed evacuation centre.
          </p>
        </div>
      )}

      {!tip && hover && hoverShape && (
        <div
          className="pointer-events-none absolute z-10 max-w-64 rounded-lg bg-slate-900 px-3 py-2 text-xs text-white shadow-lg"
          style={{ left: hover.x + 14, top: hover.y + 14 }}
        >
          <p className="font-semibold">{hoverArea?.name ?? hoverShape.properties.barangay}</p>
          <p className="text-slate-300">{hoverArea?.city ?? hoverShape.properties.city}</p>
          {hoverArea ? (
            <>
              <p className="mt-1">{statesText(hoverArea)}</p>
              <p>By urgency: {countsText(hoverArea.counts)}</p>
            </>
          ) : (
            <p className="mt-1">No open, approved or edited reports</p>
          )}
        </div>
      )}
    </div>
  )
}
