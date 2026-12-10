import type { FeatureCollection, LineString, Point, Polygon } from 'geojson'
import type { HeatMetric, Heatmap, LonLat, RouteData, TripPlan } from '../types'
import { LEVELS } from './levels'

export function routeLines(plan: TripPlan): FeatureCollection<LineString> {
  return {
    type: 'FeatureCollection',
    features: plan.routes.map((r) => ({
      type: 'Feature',
      properties: { id: r.id },
      geometry: { type: 'LineString', coordinates: r.geometry },
    })),
  }
}

export function riskSegments(plan: TripPlan): FeatureCollection<LineString> {
  return {
    type: 'FeatureCollection',
    features: plan.routes.flatMap((r) =>
      r.segments.map((s) => ({
        type: 'Feature' as const,
        properties: { id: r.id, level: s.level },
        geometry: { type: 'LineString' as const, coordinates: s.coordinates },
      })),
    ),
  }
}

export function checkpointPoints(plan: TripPlan): FeatureCollection<Point> {
  return {
    type: 'FeatureCollection',
    features: plan.routes.flatMap((r) =>
      r.checkpoints.map((c, i) => ({
        type: 'Feature' as const,
        properties: { id: r.id, index: i, level: c.level, score: LEVELS[c.level].score },
        geometry: { type: 'Point' as const, coordinates: c.position },
      })),
    ),
  }
}

export function stopPoints(plan: TripPlan): FeatureCollection<Point> {
  return {
    type: 'FeatureCollection',
    features: plan.routes.flatMap((r) =>
      r.stops.map((s, i) => ({
        type: 'Feature' as const,
        properties: { id: r.id, index: i, kind: s.kind },
        geometry: { type: 'Point' as const, coordinates: s.position },
      })),
    ),
  }
}

/** One square polygon per corridor cell, with every hour's values as properties (r0…r48 etc.). */
export function heatCells(heat: Heatmap): FeatureCollection<Polygon> {
  const { dlat, dlon } = heat.cell_size
  const hx = dlon / 2
  const hy = dlat / 2
  return {
    type: 'FeatureCollection',
    features: heat.cells.map(([lon, lat], c) => {
      const properties: Record<string, number | null> = { cell: c }
      heat.hours.forEach((_, h) => {
        properties[`r${h}`] = heat.risk[h][c]
        properties[`g${h}`] = heat.gust_mph[h][c]
        properties[`n${h}`] = heat.rain_in_hr[h][c]
        properties[`s${h}`] = heat.snow_in_hr[h][c]
      })
      return {
        type: 'Feature' as const,
        properties,
        geometry: {
          type: 'Polygon' as const,
          coordinates: [
            [
              [lon - hx, lat - hy],
              [lon + hx, lat - hy],
              [lon + hx, lat + hy],
              [lon - hx, lat + hy],
              [lon - hx, lat - hy],
            ],
          ],
        },
      }
    }),
  }
}

const alpha = (hex: string, a: number) => {
  const n = parseInt(hex.slice(1), 16)
  return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`
}
const TRANSPARENT = 'rgba(0,0,0,0)'
const C = LEVELS

/** Colour stops aligned with the risk thresholds, so every metric shares one legend. */
const METRIC_STOPS: Record<Exclude<HeatMetric, 'risk'>, { prefix: string; stops: number[] }> = {
  gust: { prefix: 'g', stops: [25, 35, 45, 55] },
  rain: { prefix: 'n', stops: [0.1, 0.25, 0.5, 1.0] },
  snow: { prefix: 's', stops: [0.5, 1.0, 2.0, 3.0] },
}

export function heatColorExpression(metric: HeatMetric, hour: number): unknown {
  if (metric === 'risk') {
    return [
      'match',
      ['get', `r${hour}`],
      0, alpha(C.low.color, 0.12),
      1, alpha(C.moderate.color, 0.45),
      2, alpha(C.high.color, 0.5),
      3, alpha(C.severe.color, 0.55),
      4, alpha(C.no_travel.color, 0.6),
      TRANSPARENT,
    ]
  }
  const { prefix, stops } = METRIC_STOPS[metric]
  const key = `${prefix}${hour}`
  return [
    'case',
    ['!=', ['typeof', ['get', key]], 'number'],
    TRANSPARENT,
    [
      'interpolate',
      ['linear'],
      ['get', key],
      0, alpha(C.low.color, 0.04),
      stops[0] * 0.5, alpha(C.low.color, 0.18),
      stops[0], alpha(C.moderate.color, 0.45),
      stops[1], alpha(C.high.color, 0.5),
      stops[2], alpha(C.severe.color, 0.55),
      stops[3], alpha(C.no_travel.color, 0.62),
    ],
  ]
}

/** Truck position on a route at a Unix time, linearly interpolated from the 10-minute timeline. */
export function positionAt(route: RouteData, unix: number): LonLat {
  const t = route.timeline
  if (unix <= t[0][0]) return [t[0][1], t[0][2]]
  const last = t[t.length - 1]
  if (unix >= last[0]) return [last[1], last[2]]
  let lo = 0
  let hi = t.length - 1
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    if (t[mid][0] <= unix) lo = mid
    else hi = mid
  }
  const f = (unix - t[lo][0]) / (t[hi][0] - t[lo][0])
  return [t[lo][1] + f * (t[hi][1] - t[lo][1]), t[lo][2] + f * (t[hi][2] - t[lo][2])]
}

export function boundsOf(plan: TripPlan): [LonLat, LonLat] {
  let minX = Infinity
  let minY = Infinity
  let maxX = -Infinity
  let maxY = -Infinity
  for (const r of plan.routes)
    for (const [x, y] of r.geometry) {
      if (x < minX) minX = x
      if (y < minY) minY = y
      if (x > maxX) maxX = x
      if (y > maxY) maxY = y
    }
  return [
    [minX, minY],
    [maxX, maxY],
  ]
}
