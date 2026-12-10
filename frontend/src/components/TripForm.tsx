import { DEMO_TRIPS, type DemoTrip } from '../lib/demoTrips'
import { nextHourLocal } from '../lib/format'
import type { TripInput } from '../types'
import { PlaceInput } from './PlaceInput'

interface Props {
  value: TripInput
  onChange: (value: TripInput) => void
  /** Plan right away (demo buttons), instead of waiting for the auto-update delay. */
  onRunNow: (value: TripInput) => void
  loading: boolean
}

const INTERVAL_MIN = 5
const INTERVAL_MAX = 100
const INTERVAL_PRESETS = [10, 25, 50]

export function TripForm({ value, onChange, onRunNow, loading }: Props) {
  const set = <K extends keyof TripInput>(key: K, v: TripInput[K]) => onChange({ ...value, [key]: v })
  const originTz = value.origin?.timezone
  const missing = [
    !value.origin && 'origin',
    !value.destination && 'destination',
    !value.departureLocal && 'departure time',
  ].filter(Boolean)

  const runDemo = (demo: DemoTrip) => {
    const next: TripInput = {
      ...value,
      origin: demo.origin,
      destination: demo.destination,
      loadWeightLb: demo.loadWeightLb,
      departureLocal: nextHourLocal(demo.origin.timezone),
    }
    onChange(next)
    onRunNow(next)
  }

  return (
    <form className="trip-form" onSubmit={(e) => e.preventDefault()}>
      <div className="demo-trips">
        <span className="eyebrow">Try an example</span>
        <div className="demo-buttons">
          {DEMO_TRIPS.map((d) => (
            <button
              type="button"
              key={d.name}
              className="chip"
              title={d.hint}
              onClick={() => runDemo(d)}
            >
              {d.name}
            </button>
          ))}
        </div>
      </div>

      <PlaceInput
        label="Origin"
        placeholder="US city, e.g. Dallas"
        value={value.origin}
        onChange={(origin) =>
          onChange({
            ...value,
            origin,
            departureLocal:
              origin && (!value.departureLocal || !value.origin)
                ? nextHourLocal(origin.timezone)
                : value.departureLocal,
          })
        }
      />
      <PlaceInput
        label="Destination"
        placeholder="US city, e.g. Dallas"
        value={value.destination}
        onChange={(d) => set('destination', d)}
      />

      <div className="field-row">
        <div className="field">
          <label htmlFor="departure">Departure</label>
          <input
            id="departure"
            type="datetime-local"
            step={900}
            value={value.departureLocal}
            onChange={(e) => set('departureLocal', e.target.value)}
          />
          <small className="hint">
            {originTz ? `Local time at origin (${originTz.replace('_', ' ')})` : 'Pick an origin first'}
          </small>
        </div>
        <div className="field">
          <label htmlFor="load">Load weight (lb)</label>
          <input
            id="load"
            type="number"
            min={0}
            max={80000}
            step={1000}
            value={value.loadWeightLb}
            onChange={(e) => set('loadWeightLb', Number(e.target.value))}
          />
          <small className="hint">Cargo only, 0–80,000</small>
        </div>
      </div>

      <div className="field">
        <label htmlFor="interval" className="interval-label">
          Weather checkpoint every <strong>{value.intervalMiles} mi</strong>
        </label>
        <input
          id="interval"
          type="range"
          className="interval-slider"
          min={INTERVAL_MIN}
          max={INTERVAL_MAX}
          step={1}
          list="interval-presets"
          value={value.intervalMiles}
          onChange={(e) => set('intervalMiles', Number(e.target.value))}
        />
        <datalist id="interval-presets">
          {INTERVAL_PRESETS.map((m) => (
            <option key={m} value={m} />
          ))}
        </datalist>
        <div className="interval-presets">
          {INTERVAL_PRESETS.map((m) => (
            <button
              type="button"
              key={m}
              className={`chip small${value.intervalMiles === m ? ' selected' : ''}`}
              onClick={() => set('intervalMiles', m)}
            >
              {m} mi
            </button>
          ))}
          <small className="hint">Smaller = more detail, slower</small>
        </div>
      </div>

      <label className="checkbox">
        <input type="checkbox" checked={value.useHos} onChange={(e) => set('useHos', e.target.checked)} />
        Include mandatory driver breaks (HOS)
      </label>

      <p className={`plan-status${loading ? ' busy' : ''}`} role="status">
        {loading
          ? 'Finding the safest route…'
          : missing.length
            ? `Enter ${missing.join(', ').replace(/, ([^,]*)$/, ' and $1')} to see routes.`
            : 'Routes update automatically when you change anything.'}
      </p>
    </form>
  )
}
