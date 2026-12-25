/** Shapes returned by the API (src/floodline/api/items.py). */

export type Urgency = 'critical' | 'high' | 'medium' | 'low'
/** 'none' stands for a report that has no urgency. */
export type Level = Urgency | 'none'

export interface Place {
  code: string
  name: string
  city: string
}

interface Decision {
  action: 'approve' | 'edit' | 'reject'
  decided_at: string
  urgency: Urgency | null
  barangay_code: string | null
  duplicate_of: string | null
  clear_duplicate: boolean
  reason: string | null
}

export interface Report {
  id: string
  received_at: string
  text: string
  state: 'open' | 'approved' | 'edited' | 'rejected'
  processing: 'ok' | 'manual_review' | 'unprocessed'
  urgency: Urgency | null
  urgency_edited: boolean
  original_urgency: Urgency | null
  place_text: string | null
  barangay: (Place & { lat: number | null; lon: number | null }) | null
  place_status: 'matched' | 'ambiguous' | 'unknown' | null
  candidates: Place[]
  need: string | null
  hazard: string | null
  people: number | null
  vulnerable: string[]
  reasons: string[]
  intake_attempts: number | null
  manual_reason: string | null
  duplicate_of: string | null
  duplicate_edited: boolean
  duplicate_rejected: boolean
  duplicate_checked: boolean | null
  duplicate_note: string | null
  decision: Decision | null
}

export interface Simulation {
  running: boolean
  sent: number
  total: number
}

export interface Snapshot {
  reports: Report[]
  /** Names the database the list came from. Every change sends it back. */
  dataset: string
  /** null when the live demo is off */
  simulation: Simulation | null
}

/** What every POST answers with. */
export interface Reply {
  ok: boolean
  level: 'success' | 'warning' | 'error'
  message: string
  report: Report | null
}

export type BarangayShapes = GeoJSON.FeatureCollection<
  GeoJSON.Polygon | GeoJSON.MultiPolygon,
  { code: string; barangay: string; city: string }
>

export type Segment = 'open' | 'attention' | 'decided'

export type PlaceFilter = { kind: 'barangay'; code: string } | { kind: 'unplaced' } | null

/** The reports mapped in one barangay: all but the rejected ones. */
export interface Area {
  code: string
  name: string
  city: string
  lat: number | null
  lon: number | null
  total: number
  open: number
  counts: Record<Level, number>
  highest: Level
}
