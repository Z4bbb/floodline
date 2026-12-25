/** Public data about a report's barangay. Context only, not part of the priority. */

import {
  distanceKm,
  HAZARD,
  HAZARD_CAVEAT,
  type AreaHazard,
  type Facilities,
  type FacilityKind,
  type HazardLevel,
  type Resource,
} from '../layers'
import type { Report } from '../types'
import { FacilityShape } from './MapControls'

function Nearest({
  title,
  kind,
  from,
  facilities,
}: {
  title: string
  kind: FacilityKind
  from: { lat: number; lon: number }
  facilities: Facilities
}) {
  const nearest = facilities.features
    .filter((feature) => feature.properties.kind === kind)
    .map((feature) => {
      const [lon, lat] = feature.geometry.coordinates
      return { name: feature.properties.name, km: distanceKm(from.lat, from.lon, lat, lon) }
    })
    .sort((a, b) => a.km - b.km)
    .slice(0, 3)
  return (
    <div className="mt-3">
      <p className="flex items-center gap-1.5 text-xs font-semibold">
        <FacilityShape kind={kind} />
        {title}
      </p>
      {nearest.length === 0 ? (
        <p className="text-[13px] text-slate-600">None in the data.</p>
      ) : (
        <ul className="mt-1 text-[13px]">
          {nearest.map((place, i) => (
            <li key={i} className="flex justify-between gap-3">
              <span className="min-w-0 break-words">{place.name}</span>
              <span className="whitespace-nowrap text-slate-500">{place.km.toFixed(1)} km</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export function AreaSection({
  place,
  hazard,
  facilities,
}: {
  place: NonNullable<Report['barangay']>
  hazard: Resource<AreaHazard>
  facilities: Resource<Facilities>
}) {
  const shares = hazard.data?.[place.code]
  const from = place.lat !== null && place.lon !== null ? { lat: place.lat, lon: place.lon } : null
  return (
    <section>
      <h3 className="section-label">Area: {place.name}</h3>

      <p className="mt-2 text-xs font-semibold">Share of the barangay in each flood hazard level</p>
      {shares ? (
        <dl className="mt-1 grid grid-cols-3 gap-2">
          {(Object.keys(HAZARD) as HazardLevel[]).map((level) => (
            <div key={level} className="rounded-md border border-slate-200 px-2 py-1.5">
              <dt className="flex items-center gap-1.5 text-[11px] text-slate-600">
                <span
                  aria-hidden="true"
                  className="h-2.5 w-2.5 rounded-sm"
                  style={{ background: HAZARD[level].color }}
                />
                {HAZARD[level].label}
              </dt>
              <dd className="text-sm font-semibold">{shares[level]}%</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="mt-1 text-[13px] text-slate-600">
          {hazard.data
            ? 'No figures for this barangay.'
            : hazard.failed
              ? 'Hazard figures are unavailable.'
              : 'Loading hazard figures'}
        </p>
      )}
      <p className="mt-1.5 text-[11px] text-slate-500">{HAZARD_CAVEAT} Project NOAH (ODbL).</p>

      {facilities.data && from ? (
        <>
          <Nearest title="Nearest hospitals" kind="hospital" from={from} facilities={facilities.data} />
          <Nearest title="Nearest barangay or town halls" kind="hall" from={from} facilities={facilities.data} />
          <p className="mt-1.5 text-[11px] text-slate-500">
            Straight-line distance from the barangay centre, not travel distance. Places on the map,
            not confirmed evacuation centres. © OpenStreetMap contributors.
          </p>
        </>
      ) : (
        <p className="mt-2 text-[13px] text-slate-600">
          {!from
            ? 'No barangay centre, so nearby places cannot be listed.'
            : facilities.failed
              ? 'Nearby places are unavailable.'
              : 'Loading nearby places'}
        </p>
      )}
    </section>
  )
}
