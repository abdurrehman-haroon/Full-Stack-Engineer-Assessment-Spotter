import { useEffect, useId, useState } from 'react'
import { searchPlaces } from '../api/client'
import type { Place } from '../types'
import { toast } from '../lib/toast'

interface Props {
  label: string
  value: Place | null
  onChange: (place: Place | null) => void
  placeholder?: string
}

interface SearchState {
  query: string
  results: Place[]
  error: string | null
}

export function PlaceInput({ label, value, onChange, placeholder }: Props) {
  const id = useId()
  // `query` is what the user is typing; null means "show the selected place".
  const [query, setQuery] = useState<string | null>(null)
  const [search, setSearch] = useState<SearchState>({ query: '', results: [], error: null })
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)

  const searching = query !== null && query.trim().length >= 2
  const settled = searching && search.query === query
  const results = settled ? search.results : []

  useEffect(() => {
    if (query === null || query.trim().length < 2) return
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      searchPlaces(query, controller.signal)
        .then((r) => setSearch({ query, results: r, error: null }))
        .catch((e: Error) => {
          if (e.name === 'AbortError') return
          setSearch({ query, results: [], error: e.message })
          toast.error('Place search failed', e.message)
        })
    }, 250)
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [query])

  const choose = (place: Place) => {
    onChange(place)
    setQuery(null)
    setOpen(false)
  }

  return (
    <div className="field place-input">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        value={query ?? value?.label ?? ''}
        placeholder={placeholder}
        autoComplete="off"
        role="combobox"
        aria-expanded={open && results.length > 0}
        aria-controls={`${id}-list`}
        onChange={(e) => {
          setQuery(e.target.value)
          setActive(0)
          setOpen(true)
          if (value) onChange(null)
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => window.setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => {
          if (!open || !results.length) return
          if (e.key === 'ArrowDown') {
            e.preventDefault()
            setActive((a) => (a + 1) % results.length)
          } else if (e.key === 'ArrowUp') {
            e.preventDefault()
            setActive((a) => (a - 1 + results.length) % results.length)
          } else if (e.key === 'Enter') {
            e.preventDefault()
            choose(results[Math.min(active, results.length - 1)])
          } else if (e.key === 'Escape') setOpen(false)
        }}
      />
      {searching && !settled && <span className="input-spinner" aria-hidden />}
      {open && settled && (
        <ul id={`${id}-list`} className="suggestions" role="listbox">
          {results.length === 0 && !search.error && <li className="empty">No US places found</li>}
          {results.map((r, i) => (
            <li
              key={`${r.label}-${r.lat}-${r.lon}`}
              role="option"
              aria-selected={i === active}
              className={i === active ? 'active' : ''}
              onMouseDown={(e) => {
                e.preventDefault()
                choose(r)
              }}
            >
              {r.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
