/** Real public map layers and live rainfall. Each loads alone and may fail alone. */

import { useEffect, useRef, useState } from 'react'

export type FacilityKind = 'hospital' | 'school' | 'hall'
export type HazardLevel = 'low' | 'medium' | 'high'
export type LayerName = 'hazard' | FacilityKind | 'rain'
export type LayerToggles = Record<LayerName, boolean>

export const DEFAULT_LAYERS: LayerToggles = {
  hazard: false,
  hospital: true,
  school: false,
  hall: false,
  rain: false,
}

export const FACILITY: Record<FacilityKind, { one: string; color: string }> = {
  hospital: { one: 'Hospital', color: '#0f766e' },
  school: { one: 'School', color: '#6d28d9' },
  hall: { one: 'Barangay or town hall', color: '#334155' },
}

/** A blue ramp, so that it cannot be read as report urgency. */
export const HAZARD: Record<HazardLevel, { color: string; label: string }> = {
  low: { color: '#a5d8f3', label: 'Low: under 0.5 m' },
  medium: { color: '#4a9fd8', label: 'Medium: 0.5 to 1.5 m' },
  high: { color: '#1c4f9c', label: 'High: over 1.5 m' },
}

export const HAZARD_CAVEAT =
  'Modelled 25-year rainfall, not current flooding. No colour does not mean safe.'

export type HazardShapes = GeoJSON.FeatureCollection<
  GeoJSON.Polygon | GeoJSON.MultiPolygon,
  { level: HazardLevel }
>
export type Facilities = GeoJSON.FeatureCollection<
  GeoJSON.Point,
  { kind: FacilityKind; name: string }
>
/** Percent of each barangay's area at each level. */
export type AreaHazard = Record<string, Record<HazardLevel, number>>

export interface Rain {
  available: boolean
  stale: boolean
  fetched_at: string | null
  attribution: string
  points: {
    name: string
    latitude: number
    longitude: number
    last_hour_mm: number
    past_24h_mm: number
    next_6h_mm: number
  }[]
}

export interface Resource<T> {
  data: T | null
  failed: boolean
}

async function getJson<T>(url: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(30000)]),
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  return (await response.json()) as T
}

/** Loads a layer the first time it is wanted, and keeps it. */
export function useLayer<T>(url: string, wanted: boolean): Resource<T> {
  const [data, setData] = useState<T | null>(null)
  const [failed, setFailed] = useState(false)
  const loaded = data !== null

  useEffect(() => {
    if (!wanted || loaded) return
    const controller = new AbortController()
    let timer: number | undefined

    async function load() {
      try {
        const next = await getJson<T>(url, controller.signal)
        if (controller.signal.aborted) return
        setData(() => next)
        setFailed(false)
      } catch {
        if (controller.signal.aborted) return
        setFailed(true)
        timer = window.setTimeout(load, 30000)
      }
    }

    void load()
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [url, wanted, loaded])

  return { data, failed }
}

/** Refreshed every 10 minutes. A failed refresh keeps the last figures. */
export function useRainfall(): Resource<Rain> {
  const [state, setState] = useState<Resource<Rain>>({ data: null, failed: false })
  const good = useRef(false)

  useEffect(() => {
    const controller = new AbortController()
    let timer: number | undefined

    async function load() {
      let wait = 60000
      try {
        const next = await getJson<Rain>('/api/rainfall', controller.signal)
        if (controller.signal.aborted) return
        if (!Array.isArray(next.points)) throw new Error('unexpected reply')
        good.current = next.available
        if (next.available && !next.stale) wait = 600000
        setState({ data: next, failed: false })
      } catch {
        if (controller.signal.aborted) return
        setState((old) => ({ data: good.current ? old.data : null, failed: true }))
      }
      timer = window.setTimeout(load, wait)
    }

    void load()
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [])

  return state
}

/** Straight-line distance in kilometres. */
export function distanceKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const rad = Math.PI / 180
  const a =
    Math.sin(((lat2 - lat1) * rad) / 2) ** 2 +
    Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(((lon2 - lon1) * rad) / 2) ** 2
  return 2 * 6371 * Math.asin(Math.sqrt(a))
}
