import { Check, X } from 'lucide-react'
import { useId, useState, type KeyboardEvent } from 'react'
import type { BarangayShapes, Place } from '../types'

const LIMIT = 40

/** A searchable list of barangays. Suggested ones come first; none is preselected. */
export function BarangayPicker({
  shapes,
  candidates,
  value,
  onChange,
}: {
  shapes: BarangayShapes | null
  candidates: Place[]
  value: string
  onChange: (code: string) => void
}) {
  const id = useId()
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)

  const all: Place[] = (shapes?.features ?? []).map(({ properties }) => ({
    code: properties.code,
    name: properties.barangay,
    city: properties.city,
  }))
  const needle = query.trim().toLowerCase()
  const matches = (place: Place) => `${place.name}, ${place.city}`.toLowerCase().includes(needle)
  const suggested = candidates.filter(matches)
  const others = all
    .filter((place) => matches(place) && !candidates.some((c) => c.code === place.code))
    .sort((a, b) => a.name.localeCompare(b.name) || a.city.localeCompare(b.city))
  const options = [...suggested, ...others].slice(0, LIMIT)
  const chosen = [...candidates, ...all].find((place) => place.code === value)

  function choose(place: Place) {
    onChange(place.code)
    setQuery('')
    setOpen(false)
    setActive(-1)
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      setOpen(true)
      const step = event.key === 'ArrowDown' ? 1 : -1
      const next = Math.min(Math.max(active + step, 0), options.length - 1)
      setActive(next)
      document.getElementById(`${id}-${next}`)?.scrollIntoView({ block: 'nearest' })
    } else if (event.key === 'Enter') {
      // Never submits the edit form, whether the list is open or not
      event.preventDefault()
      if (open && options[active]) choose(options[active])
    } else if (event.key === 'Escape' && open) {
      event.preventDefault()
      event.stopPropagation()
      setOpen(false)
    }
  }

  return (
    <div>
      <label htmlFor={id} className="text-xs font-semibold text-slate-700">
        Barangay
      </label>
      {chosen && (
        <p className="mt-1 flex items-center justify-between gap-2 rounded-md bg-accent-soft px-2 py-1 text-[13px] font-medium">
          <span>
            {chosen.name}, {chosen.city}
          </span>
          <button type="button" onClick={() => onChange('')} aria-label="Remove chosen barangay">
            <X size={14} aria-hidden="true" />
          </button>
        </p>
      )}
      <input
        id={id}
        role="combobox"
        aria-expanded={open}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        aria-activedescendant={open && active >= 0 ? `${id}-${active}` : undefined}
        autoComplete="off"
        value={query}
        onChange={(event) => {
          setQuery(event.target.value)
          setOpen(true)
          setActive(-1)
        }}
        onClick={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={onKeyDown}
        placeholder={chosen ? 'Search to change' : 'No change. Type to search'}
        className="mt-1 h-9 w-full rounded-md border border-slate-300 bg-white px-2 text-sm placeholder:text-slate-500"
      />
      {open && (
        <ul
          id={`${id}-list`}
          role="listbox"
          aria-label="Barangays"
          // Keeps the focus in the box while the list is clicked or scrolled
          onMouseDown={(event) => event.preventDefault()}
          className="mt-1 max-h-40 overflow-y-auto rounded-md border border-slate-200 bg-white py-1"
        >
          {options.map((place, i) => (
            <li
              key={place.code}
              id={`${id}-${i}`}
              role="option"
              aria-selected={place.code === value}
              onClick={() => choose(place)}
              className={`flex cursor-pointer items-center gap-2 px-2 py-1 text-[13px] ${
                i === active ? 'bg-accent text-white' : 'hover:bg-slate-100'
              }`}
            >
              <span className="min-w-0 flex-1">
                {place.name}, {place.city}
              </span>
              {i < suggested.length && <span className="text-[11px] opacity-80">Suggested</span>}
              {place.code === value && <Check size={14} aria-hidden="true" />}
            </li>
          ))}
          {options.length === 0 && (
            <li className="px-2 py-1 text-[13px] text-slate-500">
              {shapes ? 'No barangay matches' : 'The barangay list has not loaded'}
            </li>
          )}
        </ul>
      )}
    </div>
  )
}
