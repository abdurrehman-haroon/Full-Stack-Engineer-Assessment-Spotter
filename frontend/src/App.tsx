import { useCallback, useEffect, useRef, useState } from 'react'
import { fetchHeatmap, planTrip } from './api/client'
import { MapView } from './components/MapView'
import { RouteCards } from './components/RouteCards'
import { TimeSlider } from './components/TimeSlider'
import { Toaster } from './components/Toaster'
import { toast } from './lib/toast'
import { TripForm } from './components/TripForm'
import type { HeatMetric, Heatmap, TripInput, TripPlan } from './types'

const INITIAL_INPUT: TripInput = {
  origin: null,
  destination: null,
  departureLocal: '',
  loadWeightLb: 40000,
  intervalMiles: 25,
  useHos: true,
}

/** Delay after the last edit before planning, so typing or dragging sends one request. */
const AUTO_UPDATE_DELAY_MS = 450
const sameTrip = (a: TripInput, b: TripInput) =>
  a.origin === b.origin && a.destination === b.destination && a.departureLocal === b.departureLocal
const validLoad = (lb: number) => Number.isFinite(lb) && lb >= 0 && lb <= 80_000
const sameSettings = (a: TripInput, b: TripInput) =>
  a.intervalMiles === b.intervalMiles && a.loadWeightLb === b.loadWeightLb && a.useHos === b.useHos
const isComplete = (v: TripInput) =>
  !!v.origin && !!v.destination && !!v.departureLocal && validLoad(v.loadWeightLb)

function App() {
  const [input, setInput] = useState<TripInput>(INITIAL_INPUT)
  const [plan, setPlan] = useState<TripPlan | null>(null)
  const [planning, setPlanning] = useState(false)
  const [updating, setUpdating] = useState(false)
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const [heatmap, setHeatmap] = useState<Heatmap | null>(null)
  const [heatLoading, setHeatLoading] = useState(false)
  const [heatFailed, setHeatFailed] = useState(false)
  const [hour, setHour] = useState(0)
  const [metric, setMetric] = useState<HeatMetric>('risk')
  const requestId = useRef(0)
  /** The input the plan on screen was made from. */
  const planned = useRef<TripInput | null>(null)

  /**
   * Full run: clears the screen and starts over. Quick update (spacing / load / HOS changed):
   * keeps the current plan, heatmap and slider on screen until the new answer arrives, and
   * only refetches the heatmap if the load changed (spacing and HOS don't affect it).
   */
  const run = useCallback(async (value: TripInput, quick = false) => {
    const id = ++requestId.current
    const loadChanged = !quick || planned.current?.loadWeightLb !== value.loadWeightLb
    planned.current = value
    if (quick) {
      setUpdating(true)
    } else {
      setPlanning(true)
      setHeatmap(null)
      setHeatFailed(false)
      setHour(0)
    }
    try {
      const result = await planTrip(value)
      if (id !== requestId.current) return
      setPlan(result)
      setSelectedId((prev) =>
        quick && prev && result.routes.some((r) => r.id === prev) ? prev : result.recommended_route_id,
      )
      setPlanning(false)
      setUpdating(false)
      // Notes (generated detours, relaxed filters) only on a fresh plan, not on every quick update.
      if (!quick && result.notes.length) toast.info('About these routes', result.notes)
      if (!loadChanged) return

      setHeatLoading(true)
      try {
        const heat = await fetchHeatmap(
          result.routes.map((r) => r.geometry),
          result.trip.departure,
          result.trip.load_weight_lb,
        )
        if (id === requestId.current) setHeatmap(heat)
      } catch (e) {
        if (id === requestId.current) {
          setHeatFailed(true)
          toast.error('Heatmap unavailable', (e as Error).message)
        }
      } finally {
        if (id === requestId.current) setHeatLoading(false)
      }
    } catch (e) {
      if (id !== requestId.current) return
      toast.error("Couldn't plan this trip", (e as Error).message)
      setPlanning(false)
      setUpdating(false)
    }
  }, [])

  const runNow = useCallback((value: TripInput) => run(value), [run])

  // No submit button: once every field is filled, any edit plans automatically (debounced).
  // New places or departure → full run. Only spacing / load / HOS changed → quick update that
  // keeps the current result on screen. Routes and most weather are cached, so that takes ~0.2 s.
  useEffect(() => {
    const prev = planned.current
    if (!isComplete(input)) return
    if (prev && sameTrip(prev, input) && sameSettings(prev, input)) return
    // Quick only if the plan on screen is for this same trip (not mid-way through a new one).
    const quick = !!plan && !planning && !!prev && sameTrip(prev, input)
    const t = window.setTimeout(() => run(input, quick), AUTO_UPDATE_DELAY_MS)
    return () => window.clearTimeout(t)
  }, [input, plan, planning, run])

  const timeZone = plan?.trip.origin_timezone ?? input.origin?.timezone ?? 'UTC'

  return (
    <div className="layout">
      <aside className="panel">
        <header className="panel-header">
          <h1>Weather-Aware Truck Routing</h1>
          <p className="muted">
            Picks the safest of three routes using the forecast at the truck&rsquo;s arrival time at
            every checkpoint.
          </p>
        </header>

        <TripForm value={input} onChange={setInput} onRunNow={runNow} loading={planning || updating} />

        {plan && selectedId && (
          <div className={updating ? 'results-updating' : undefined}>
            <RouteCards plan={plan} selectedId={selectedId} onSelect={setSelectedId} />
          </div>
        )}

        <footer className="panel-footer muted">
          Routing: OSRM · Weather &amp; places: Open-Meteo
        </footer>
      </aside>

      <main className="map-wrap">
        <MapView
          plan={plan}
          selectedId={selectedId}
          onSelectRoute={setSelectedId}
          heatmap={heatmap}
          hour={hour}
          metric={metric}
        />
        {plan && (
          <TimeSlider
            heatmap={heatmap}
            loading={heatLoading}
            failed={heatFailed}
            hour={hour}
            onHour={setHour}
            metric={metric}
            onMetric={setMetric}
            timeZone={timeZone}
          />
        )}
        {planning && <div className="map-overlay">Fetching routes and forecasts…</div>}
        {updating && <div className="map-overlay">Updating for new settings…</div>}
      </main>
      <Toaster />
    </div>
  )
}

export default App
