/**
 * Browser fallback for weather.
 *
 * Open-Meteo's free tier is limited per IP address. On shared hosting (Render's free tier) the
 * server's IP can run out, so the API answers 428 "weather_needed" with the points and the exact
 * Open-Meteo query it would have made. The browser fetches them from its own IP (its own quota)
 * and the request is repeated with the forecasts attached. All risk logic stays on the server.
 */

export interface WeatherNeeded {
  code: 'weather_needed'
  url: string
  params: Record<string, string | number>
  points: [number, number][]
  batch_size: number
}

export interface WeatherItem {
  point: [number, number]
  hourly: Record<string, (number | null)[]>
}

const CACHE_MS = 15 * 60 * 1000 // same lifetime as the server's weather cache
const MAX_PARALLEL = 4

const cache = new Map<string, { item: WeatherItem; at: number }>()

export const isWeatherNeeded = (body: unknown): body is WeatherNeeded =>
  !!body && typeof body === 'object' && (body as { code?: unknown }).code === 'weather_needed'

async function fetchBatch(need: WeatherNeeded, points: [number, number][]): Promise<WeatherItem[]> {
  const query = new URLSearchParams({
    ...Object.fromEntries(Object.entries(need.params).map(([k, v]) => [k, String(v)])),
    latitude: points.map((p) => p[0]).join(','),
    longitude: points.map((p) => p[1]).join(','),
  })
  const response = await fetch(`${need.url}?${query}`)
  if (!response.ok) throw new Error(`Open-Meteo ${response.status}`)
  const data = await response.json()
  const items: { hourly: WeatherItem['hourly'] }[] = Array.isArray(data) ? data : [data]
  if (items.length !== points.length) throw new Error('Open-Meteo returned the wrong number of points')
  return items.map((item, i) => ({ point: points[i], hourly: item.hourly }))
}

/**
 * Forecasts for every requested point, fetched from this browser (cached for 15 minutes).
 * Points that can't be fetched are simply left out; the server then marks them Unknown.
 */
export async function fetchWeatherInBrowser(need: WeatherNeeded): Promise<WeatherItem[]> {
  const key = (p: [number, number]) => `${need.params.forecast_days}:${p[0]},${p[1]}`
  const now = Date.now()
  const missing = need.points.filter((p) => {
    const hit = cache.get(key(p))
    return !hit || now - hit.at > CACHE_MS
  })

  const batches: [number, number][][] = []
  for (let i = 0; i < missing.length; i += need.batch_size)
    batches.push(missing.slice(i, i + need.batch_size))

  let next = 0
  const worker = async () => {
    while (next < batches.length) {
      const batch = batches[next++]
      try {
        for (const item of await fetchBatch(need, batch)) cache.set(key(item.point), { item, at: Date.now() })
      } catch {
        // Leave these points out; they show as Unknown rather than failing the whole plan.
      }
    }
  }
  await Promise.all(Array.from({ length: Math.min(MAX_PARALLEL, batches.length) }, worker))

  return need.points.flatMap((p) => {
    const hit = cache.get(key(p))
    return hit ? [hit.item] : []
  })
}
