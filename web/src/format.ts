/** Wording, filtering and counting of what the API returns. No business rules. */

import type { Area, Level, Report } from './types'

export const LEVELS: Level[] = ['critical', 'high', 'medium', 'low', 'none']

export const LEVEL_LABEL: Record<Level, string> = {
  critical: 'Critical',
  high: 'High',
  medium: 'Medium',
  low: 'Low',
  none: 'No urgency',
}

/** Map colours. `text` is readable (AA) on `solid`. */
export const LEVEL_COLOR: Record<Level, { solid: string; text: string }> = {
  critical: { solid: '#b91c1c', text: '#ffffff' },
  high: { solid: '#c2410c', text: '#ffffff' },
  medium: { solid: '#fbbf24', text: '#451a03' },
  low: { solid: '#526581', text: '#ffffff' },
  none: { solid: '#1e293b', text: '#ffffff' },
}

export const levelOf = (report: Report): Level => report.urgency ?? 'none'

export function words(value: string): string {
  const spaced = value.replaceAll('_', ' ')
  return spaced.charAt(0).toUpperCase() + spaced.slice(1)
}

const received = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Manila',
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
})

const clock = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Manila',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
})

/** Philippine time. */
export function formatTime(iso: string): string {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? iso : received.format(date)
}

export const formatClock = (date: Date): string => clock.format(date)

export function duplicateLabel(report: Report): string | null {
  if (report.duplicate_of !== null) {
    const prefix = report.duplicate_edited ? 'Duplicate of' : 'Possible duplicate of'
    const rejected = report.duplicate_rejected ? ' (rejected report)' : ''
    return `${prefix} ${report.duplicate_of}${rejected}`
  }
  return null
}

export const duplicateIncomplete = (report: Report): boolean =>
  report.duplicate_of === null && !report.duplicate_edited && report.duplicate_checked === false

export const needsAttention = (report: Report): boolean =>
  report.state === 'open' &&
  (report.processing !== 'ok' ||
    report.barangay === null ||
    report.duplicate_of !== null ||
    duplicateIncomplete(report))

export function matchesSearch(report: Report, query: string): boolean {
  const needle = query.trim().toLowerCase()
  if (needle === '') return true
  return [report.id, report.barangay?.name, report.barangay?.city, report.text].some((value) =>
    value?.toLowerCase().includes(needle),
  )
}

export function emptyCounts(): Record<Level, number> {
  return { critical: 0, high: 0, medium: 0, low: 0, none: 0 }
}

/**
 * What the map shows: open, approved and edited reports with a confirmed place,
 * grouped by barangay. Rejected reports are left out.
 */
export function areasOf(reports: Report[]): Map<string, Area> {
  const areas = new Map<string, Area>()
  for (const report of reports) {
    const place = report.barangay
    if (report.state === 'rejected' || place === null) continue
    let area = areas.get(place.code)
    if (!area) {
      area = { ...place, total: 0, open: 0, counts: emptyCounts(), highest: 'none' }
      areas.set(place.code, area)
    }
    area.total += 1
    if (report.state === 'open') area.open += 1
    area.counts[levelOf(report)] += 1
    area.highest = LEVELS.find((level) => area.counts[level] > 0) ?? 'none'
  }
  return areas
}

/** How many of a barangay's mapped reports still wait for a decision. */
export const statesText = ({ open, total }: Area): string =>
  `${open} open, ${total - open} approved or edited`

export function countsText(counts: Record<Level, number>): string {
  return LEVELS.filter((level) => counts[level] > 0)
    .map((level) => `${counts[level]} ${LEVEL_LABEL[level].toLowerCase()}`)
    .join(', ')
}
