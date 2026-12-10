import type { Heatmap, LonLat, Place, TripInput, TripPlan } from '../types'
import { fetchWeatherInBrowser, isWeatherNeeded } from './browserWeather'

/**
 * Backend origin. Empty in development (Vite proxies /api). On Render the Blueprint passes the
 * API service's name (e.g. `truck-routing-api-gdhj`), which is its private hostname; the public
 * address is that name + `.onrender.com`, over https.
 */
function apiBase(raw: string): string {
  if (!raw) return ''
  if (/^https?:\/\//.test(raw)) return raw.replace(/\/$/, '')
  return `https://${raw.includes('.') ? raw : `${raw}.onrender.com`}`
}
const API_BASE = apiBase(import.meta.env.VITE_API_BASE_URL ?? '')

export class ApiError extends Error {
  readonly status: number
  readonly body: unknown

  constructor(message: string, status = 0, body: unknown = null) {
    super(message)
    this.status = status
    this.body = body
  }
}

/** API field names as the user sees them in the form. */
const FIELD_LABELS: Record<string, string> = {
  origin: 'Origin',
  destination: 'Destination',
  departure_local: 'Departure',
  load_weight_lb: 'Load weight',
  interval_miles: 'Checkpoint spacing',
  use_hos: 'Driver breaks',
  routes: 'Routes',
  start: 'Start time',
}

/** DRF error body → readable sentence(s), labelled by the form field they belong to. */
function flattenErrors(body: unknown): string {
  if (!body || typeof body !== 'object') return 'Request failed'
  const parts = new Set<string>()
  const walk = (value: unknown, label: string) => {
    if (typeof value === 'string') {
      const redundant = !label || value.toLowerCase().startsWith(label.toLowerCase())
      parts.add(redundant ? value : `${label}: ${value}`)
    } else if (Array.isArray(value)) value.forEach((v) => walk(v, label))
    else if (value && typeof value === 'object')
      Object.entries(value).forEach(([k, v]) =>
        // Only the top-level field names the label (origin.lat → "Origin").
        walk(
          v,
          label ||
            (k === 'detail' || k === 'non_field_errors' ? '' : (FIELD_LABELS[k] ?? k.replace(/_/g, ' '))),
        ),
      )
  }
  walk(body, '')
  return [...parts].join(' ') || 'Request failed'
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, init)
  } catch {
    throw new ApiError('Cannot reach the server. Is the backend running?')
  }
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(flattenErrors(body), response.status, body)
  return body as T
}

export const searchPlaces = (q: string, signal?: AbortSignal) =>
  request<{ results: Place[] }>(`/api/geocode/?q=${encodeURIComponent(q)}`, {
    signal,
  }).then((r) => r.results)

const post = <T>(path: string, body: unknown) =>
  request<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })

/**
 * POST that handles the weather fallback: if the server's weather quota is used up it answers 428
 * with the points it needs; fetch them in the browser and send the request once more with them.
 */
async function postWithWeather<T>(path: string, body: Record<string, unknown>): Promise<T> {
  try {
    return await post<T>(path, body)
  } catch (e) {
    if (!(e instanceof ApiError && e.status === 428 && isWeatherNeeded(e.body))) throw e
    const weather = await fetchWeatherInBrowser(e.body)
    return post<T>(path, { ...body, weather })
  }
}

export function planTrip(input: TripInput): Promise<TripPlan> {
  const strip = (p: Place) => ({ label: p.label, lat: p.lat, lon: p.lon })
  return postWithWeather<TripPlan>('/api/trips/plan/', {
    origin: strip(input.origin!),
    destination: strip(input.destination!),
    departure_local: input.departureLocal,
    load_weight_lb: input.loadWeightLb,
    interval_miles: input.intervalMiles,
    use_hos: input.useHos,
  })
}

export function fetchHeatmap(routes: LonLat[][], start: string, loadWeightLb: number) {
  // Thin the polylines: the corridor only needs a point every few miles.
  const thin = routes.map((line) => {
    const step = Math.max(1, Math.ceil(line.length / 300))
    const out = line.filter((_, i) => i % step === 0)
    if (out[out.length - 1] !== line[line.length - 1]) out.push(line[line.length - 1])
    return out
  })
  return postWithWeather<Heatmap>('/api/trips/heatmap/', {
    routes: thin,
    start,
    load_weight_lb: loadWeightLb,
  })
}
