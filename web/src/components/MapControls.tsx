/** Layer switches, the rainfall readout and the map's notes about layers. */

import { Check, CloudRain } from 'lucide-react'
import { formatTime } from '../format'
import {
  FACILITY,
  HAZARD,
  HAZARD_CAVEAT,
  type FacilityKind,
  type LayerName,
  type LayerToggles,
  type Rain,
  type Resource,
} from '../layers'

const LAYERS: { name: LayerName; label: string }[] = [
  { name: 'hazard', label: 'Flood hazard' },
  { name: 'hospital', label: 'Hospitals' },
  { name: 'school', label: 'Schools' },
  { name: 'hall', label: 'Barangay or town halls' },
  { name: 'rain', label: 'Rainfall' },
]

export function FacilityShape({ kind }: { kind: FacilityKind }) {
  const color = FACILITY[kind].color
  return (
    <svg width="12" height="12" viewBox="0 0 16 16" aria-hidden="true" className="shrink-0">
      {kind === 'hospital' ? (
        <>
          <rect x="1" y="1" width="14" height="14" rx="3" fill={color} />
          <path d="M6.5 3.5h3v3h3v3h-3v3h-3v-3h-3v-3h3z" fill="#fff" />
        </>
      ) : kind === 'school' ? (
        <circle cx="8" cy="8" r="6.5" fill={color} />
      ) : (
        <path d="M8 0.5 15.5 8 8 15.5 0.5 8z" fill={color} />
      )}
    </svg>
  )
}

export function LayerSwitches({
  toggles,
  onToggle,
}: {
  toggles: LayerToggles
  onToggle: (name: LayerName) => void
}) {
  return (
    <div role="group" aria-label="Map layers" className="flex flex-wrap gap-1.5">
      {LAYERS.map(({ name, label }) => (
        <button
          key={name}
          type="button"
          aria-pressed={toggles[name]}
          onClick={() => onToggle(name)}
          className={`pointer-events-auto flex h-8 items-center gap-1.5 rounded-full border px-2.5 text-xs font-semibold whitespace-nowrap shadow-sm ${
            toggles[name]
              ? 'border-accent bg-accent-soft text-accent-strong'
              : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
          }`}
        >
          {toggles[name] && <Check size={12} aria-hidden="true" />}
          {name === 'hospital' || name === 'school' || name === 'hall' ? (
            <FacilityShape kind={name} />
          ) : null}
          {label}
        </button>
      ))}
    </div>
  )
}

export function RainCard({ rain }: { rain: Resource<Rain> }) {
  const { data, failed } = rain
  const available = data?.available === true && data.fetched_at !== null
  const stale = available && (data.stale || failed)
  return (
    <section
      aria-label="Rainfall"
      className="pointer-events-auto rounded-lg border border-slate-200 bg-white/95 px-3 py-2 text-xs shadow-sm"
    >
      <p className="section-label flex items-center gap-1.5">
        <CloudRain size={13} aria-hidden="true" />
        Rainfall · real weather now
      </p>
      {available ? (
        <>
          <table className="mt-1 w-full text-slate-800">
            <thead>
              <tr className="text-[10px] text-slate-500">
                <th className="text-left font-medium">
                  <span className="sr-only">Place</span>
                </th>
                <th className="text-right font-medium">Past 24 h</th>
                <th className="text-right font-medium">Next 6 h</th>
              </tr>
            </thead>
            <tbody>
              {data.points.map((point) => (
                <tr key={point.name}>
                  <th className="text-left font-medium">{point.name}</th>
                  <td className="text-right">{point.past_24h_mm} mm</td>
                  <td className="text-right">{point.next_6h_mm} mm</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className={`mt-1 text-[10px] ${stale ? 'font-semibold text-amber-800' : 'text-slate-500'}`}>
            {stale ? 'Out of date. ' : ''}Fetched {formatTime(data.fetched_at!)}. Next 6 h is a
            forecast.
          </p>
        </>
      ) : (
        <p className="mt-1 text-slate-600">
          {data || failed ? 'Rainfall is unavailable right now.' : 'Loading rainfall'}
        </p>
      )}
      <p className="text-[10px] text-slate-500">The weather is real. The reports are fictional.</p>
    </section>
  )
}

export function HazardLegend() {
  return (
    <div className="w-48 rounded-lg border border-slate-200 bg-white/95 px-3 py-2 shadow-sm">
      <p className="section-label">Flood hazard depth</p>
      <ul className="mt-1.5 space-y-1 text-xs text-slate-700">
        {Object.values(HAZARD).map(({ color, label }) => (
          <li key={label} className="flex items-center gap-2">
            <span aria-hidden="true" className="h-3 w-3 rounded-sm" style={{ background: color }} />
            {label}
          </li>
        ))}
      </ul>
      <p className="mt-1.5 text-[10px] leading-snug text-slate-600">{HAZARD_CAVEAT}</p>
    </div>
  )
}
