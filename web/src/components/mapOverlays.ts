/** Flood hazard, places and rainfall drawn over the barangay map. */

import { Marker, type Map as MapLibreMap, type MapMouseEvent } from 'maplibre-gl'
import { useEffect, useState } from 'react'
import {
  FACILITY,
  HAZARD,
  type Facilities,
  type FacilityKind,
  type HazardShapes,
  type LayerToggles,
  type Rain,
} from '../layers'

export const HAZARD_SOURCE = 'hazard'
export const FACILITY_SOURCE = 'facilities'
const KINDS: FacilityKind[] = ['school', 'hall', 'hospital']
/** Below these zoom levels there are too many to read. */
export const MIN_ZOOM: Record<FacilityKind, number> = { hospital: 0, hall: 12.5, school: 13 }

export const facilityLayer = (kind: FacilityKind) => `facility-${kind}`

interface Tip {
  x: number
  y: number
  name: string
  kind: FacilityKind
}

/** A small icon whose shape, not only colour, tells the kind. */
function icon(kind: FacilityKind): ImageData {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 32
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = FACILITY[kind].color
  ctx.strokeStyle = '#ffffff'
  ctx.lineWidth = 3
  ctx.beginPath()
  if (kind === 'hospital') ctx.roundRect(3, 3, 26, 26, 6)
  else if (kind === 'school') ctx.arc(16, 16, 11, 0, 2 * Math.PI)
  else {
    ctx.moveTo(16, 3)
    ctx.lineTo(29, 16)
    ctx.lineTo(16, 29)
    ctx.lineTo(3, 16)
    ctx.closePath()
  }
  ctx.fill()
  ctx.stroke()
  if (kind === 'hospital') {
    ctx.fillStyle = '#ffffff'
    ctx.fillRect(13.5, 8, 5, 16)
    ctx.fillRect(8, 13.5, 16, 5)
  }
  return ctx.getImageData(0, 0, 32, 32)
}

export function useOverlays({
  map,
  ready,
  baseFill,
  toggles,
  hazard,
  facilities,
  rain,
  guard,
}: {
  map: MapLibreMap | null
  /** The barangay layers exist */
  ready: boolean
  baseFill: string
  toggles: LayerToggles
  hazard: HazardShapes | null
  facilities: Facilities | null
  rain: Rain | null
  guard: (run: () => void) => void
}): Tip | null {
  const [tip, setTip] = useState<Tip | null>(null)

  // Under the urgency fill, which is softened while hazard is shown
  useEffect(() => {
    if (!map?.style || !ready) return
    guard(() => {
      if (hazard && toggles.hazard && !map.getSource(HAZARD_SOURCE)) {
        map.addSource(HAZARD_SOURCE, { type: 'geojson', data: hazard })
        map.addLayer(
          {
            id: HAZARD_SOURCE,
            type: 'fill',
            source: HAZARD_SOURCE,
            paint: {
              'fill-color': [
                'match',
                ['get', 'level'],
                'high',
                HAZARD.high.color,
                'medium',
                HAZARD.medium.color,
                HAZARD.low.color,
              ],
              'fill-opacity': 0.65,
            },
          },
          baseFill,
        )
      }
      const shown = toggles.hazard && map.getLayer(HAZARD_SOURCE) !== undefined
      if (map.getLayer(HAZARD_SOURCE)) {
        map.setLayoutProperty(HAZARD_SOURCE, 'visibility', shown ? 'visible' : 'none')
      }
      map.setPaintProperty(baseFill, 'fill-opacity', [
        'case',
        ['boolean', ['feature-state', 'hover'], false],
        shown ? 0.2 : 0.5,
        shown ? 0.07 : 0.32,
      ])
    })
  }, [map, ready, baseFill, hazard, toggles.hazard, guard])

  useEffect(() => {
    if (!map?.style || !ready || !facilities) return
    guard(() => {
      if (!map.getSource(FACILITY_SOURCE)) {
        map.addSource(FACILITY_SOURCE, { type: 'geojson', data: facilities })
        for (const kind of KINDS) {
          const id = facilityLayer(kind)
          if (!map.hasImage(id)) map.addImage(id, icon(kind), { pixelRatio: 2 })
          map.addLayer({
            id,
            type: 'symbol',
            source: FACILITY_SOURCE,
            minzoom: MIN_ZOOM[kind],
            filter: ['==', ['get', 'kind'], kind],
            // Icons that would overlap are left out, except hospitals
            layout: { 'icon-image': id, 'icon-allow-overlap': kind === 'hospital' },
          })
          const show = (event: MapMouseEvent) => {
            const [feature] = map.queryRenderedFeatures(event.point, { layers: [id] })
            if (!feature) return
            const name = String(feature.properties.name)
            setTip({ x: event.point.x, y: event.point.y, name, kind })
          }
          map.on('mousemove', id, show)
          map.on('click', id, show)
          map.on('mouseleave', id, () => setTip(null))
        }
      }
      for (const kind of KINDS) {
        const visibility = toggles[kind] ? 'visible' : 'none'
        map.setLayoutProperty(facilityLayer(kind), 'visibility', visibility)
      }
      setTip(null)
    })
  }, [map, ready, facilities, toggles, guard])

  useEffect(() => {
    if (!map?.style || !toggles.rain || !rain) return
    const markers: Marker[] = []
    guard(() => {
      for (const point of rain.points) {
        const el = document.createElement('div')
        el.className = 'rain-marker'
        el.textContent = `${point.name}: ${point.past_24h_mm} mm past 24 h`
        markers.push(
          new Marker({ element: el, offset: [0, 26] })
            .setLngLat([point.longitude, point.latitude])
            .addTo(map),
        )
      }
    })
    return () => markers.forEach((marker) => marker.remove())
  }, [map, rain, toggles.rain, guard])

  return tip
}
