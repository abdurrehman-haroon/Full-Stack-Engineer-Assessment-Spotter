import * as maplibregl from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
// MapLibre finds its web worker next to its own module file. A production build bundles that
// module away and never emits the worker, so ship the worker as an asset and point MapLibre at it.
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { useEffect, useRef, useState } from 'react'
import {
  boundsOf,
  checkpointPoints,
  heatCells,
  heatColorExpression,
  positionAt,
  riskSegments,
  routeLines,
  stopPoints,
} from '../lib/geojson'
import { escapeHtml, formatHours, formatTime } from '../lib/format'
import { LEVELS, levelColorExpression } from '../lib/levels'
import type { HeatMetric, Heatmap, TripPlan } from '../types'

maplibregl.setWorkerUrl(workerUrl)

const BASEMAP_STYLE = 'https://basemaps.cartocdn.com/gl/positron-gl-style/style.json'
const EMPTY: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] }

interface Props {
  plan: TripPlan | null
  selectedId: string | null
  onSelectRoute: (id: string) => void
  heatmap: Heatmap | null
  hour: number
  metric: HeatMetric
}

type GeoSource = maplibregl.GeoJSONSource

/** Two rows: the driver's clock (origin timezone) and the wall clock at that place. */
function timeRows(label: string, iso: string, driverTz: string, localTz: string, endIso?: string) {
  const fmt = (tz: string) =>
    escapeHtml(formatTime(iso, tz)) + (endIso ? ` → ${escapeHtml(formatTime(endIso, tz, false))}` : '')
  return `<table class="pp-times">
      <tr><td>${label}</td><td><strong>${fmt(driverTz)}</strong></td></tr>
      <tr><td>Local</td><td>${fmt(localTz)}</td></tr>
    </table>`
}

function checkpointPopup(plan: TripPlan, routeId: string, index: number) {
  const route = plan.routes.find((r) => r.id === routeId)!
  const cp = route.checkpoints[index]
  const driverTz = plan.trip.origin_timezone
  const lvl = LEVELS[cp.level]
  const w = cp.weather
  return `
    <div class="pp">
      <div class="pp-title">Route ${routeId} · mile ${Math.round(cp.mile)}</div>
      <div class="pp-level" style="--c:${lvl.color}">${lvl.label}</div>
      ${timeRows('ETA (driver)', cp.eta, driverTz, cp.timezone)}
      ${
        w
          ? `<table class="pp-wx">
              <tr><td>Wind</td><td>${w.wind_mph.toFixed(0)} mph (gusts ${w.gust_mph.toFixed(0)})</td></tr>
              <tr><td>Rain</td><td>${w.rain_in_hr.toFixed(2)} in/hr</td></tr>
              <tr><td>Snow</td><td>${w.snow_in_hr.toFixed(2)} in/hr</td></tr>
            </table>`
          : ''
      }
      <ul class="pp-reasons">${cp.reasons.map((r) => `<li>${escapeHtml(r)}</li>`).join('')}</ul>
      <div class="pp-sub">Covers ${cp.segment_miles.toFixed(0)} mi of road</div>
    </div>`
}

function stopPopup(plan: TripPlan, routeId: string, index: number) {
  const s = plan.routes.find((r) => r.id === routeId)!.stops[index]
  const tz = plan.trip.origin_timezone
  const hours = (new Date(s.end).getTime() - new Date(s.start).getTime()) / 3_600_000
  return `
    <div class="pp">
      <div class="pp-title">Route ${routeId} · mile ${Math.round(s.mile)}</div>
      <div class="pp-level" style="--c:#14202b">${s.kind === 'rest' ? '10-hour rest' : '30-min break'}</div>
      ${timeRows('Driver', s.start, tz, s.timezone, s.end)}
      <div class="pp-sub">Hours-of-Service stop · ${formatHours(hours)}</div>
    </div>`
}

function heatPopup(heat: Heatmap, cell: number, hour: number, tz: string) {
  const r = heat.risk[hour][cell]
  const lvl = r < 0 ? LEVELS.unknown : Object.values(LEVELS).find((l) => l.score === r)!
  const g = heat.gust_mph[hour][cell]
  const n = heat.rain_in_hr[hour][cell]
  const s = heat.snow_in_hr[hour][cell]
  return `
    <div class="pp">
      <div class="pp-title">Forecast ${escapeHtml(formatTime(heat.hours[hour], tz))}</div>
      <div class="pp-level" style="--c:${lvl.color}">${lvl.label} for this load</div>
      <table class="pp-wx">
        <tr><td>Gusts</td><td>${g ?? '—'} mph</td></tr>
        <tr><td>Rain</td><td>${n?.toFixed(2) ?? '—'} in/hr</td></tr>
        <tr><td>Snow</td><td>${s?.toFixed(2) ?? '—'} in/hr</td></tr>
      </table>
    </div>`
}

export function MapView({ plan, selectedId, onSelectRoute, heatmap, hour, metric }: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const mapRef = useRef<maplibregl.Map | null>(null)
  const markersRef = useRef<maplibregl.Marker[]>([])
  const truckRef = useRef<maplibregl.Marker | null>(null)
  const popupRef = useRef<maplibregl.Popup | null>(null)
  const [ready, setReady] = useState(false)

  // Latest props for event handlers registered once.
  const latest = useRef({ plan, heatmap, hour, onSelectRoute })
  useEffect(() => {
    latest.current = { plan, heatmap, hour, onSelectRoute }
  })

  useEffect(() => {
    if (!containerRef.current) return
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: BASEMAP_STYLE,
      center: [-98.5, 39.5],
      zoom: 3.6,
      attributionControl: { compact: true },
    })
    mapRef.current = map
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
    popupRef.current = new maplibregl.Popup({ closeButton: true, maxWidth: '300px' })

    map.on('load', () => {
      // Insert our layers below the basemap's labels so place names stay readable.
      const firstSymbol = map.getStyle().layers.find((l) => l.type === 'symbol')?.id

      for (const id of ['heat', 'routes', 'segments', 'checkpoints', 'stops'])
        map.addSource(id, { type: 'geojson', data: EMPTY })

      map.addLayer(
        {
          id: 'heat-fill',
          type: 'fill',
          source: 'heat',
          paint: { 'fill-color': 'rgba(0,0,0,0)', 'fill-antialias': false },
        },
        firstSymbol,
      )
      map.addLayer({
        id: 'routes-other',
        type: 'line',
        source: 'routes',
        layout: { 'line-join': 'round', 'line-cap': 'round' },
        paint: { 'line-color': '#6b7c8f', 'line-width': 4, 'line-opacity': 0.55 },
      })
      map.addLayer({
        id: 'routes-hit',
        type: 'line',
        source: 'routes',
        paint: { 'line-color': '#000', 'line-width': 16, 'line-opacity': 0 },
      })
      map.addLayer({
        id: 'selected-casing',
        type: 'line',
        source: 'routes',
        layout: { 'line-join': 'round', 'line-cap': 'round' },
        paint: { 'line-color': '#14202b', 'line-width': 9 },
        filter: ['==', ['get', 'id'], ''],
      })
      map.addLayer({
        id: 'segments',
        type: 'line',
        source: 'segments',
        layout: { 'line-join': 'round', 'line-cap': 'round' },
        paint: { 'line-color': levelColorExpression() as never, 'line-width': 5.5 },
        filter: ['==', ['get', 'id'], ''],
      })
      map.addLayer({
        id: 'checkpoints',
        type: 'circle',
        source: 'checkpoints',
        paint: {
          'circle-color': levelColorExpression() as never,
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 4, 3.5, 8, 6],
          'circle-stroke-color': '#fff',
          'circle-stroke-width': 1.5,
        },
        filter: ['==', ['get', 'id'], ''],
      })
      map.addLayer({
        id: 'stops',
        type: 'circle',
        source: 'stops',
        paint: {
          'circle-color': '#fff',
          'circle-radius': ['match', ['get', 'kind'], 'rest', 7, 5],
          'circle-stroke-color': '#14202b',
          'circle-stroke-width': ['match', ['get', 'kind'], 'rest', 3, 2],
        },
        filter: ['==', ['get', 'id'], ''],
      })

      const clickable = ['checkpoints', 'stops', 'routes-hit']
      map.on('mousemove', (e) => {
        const hit = map.queryRenderedFeatures(e.point, { layers: clickable }).length > 0
        map.getCanvas().style.cursor = hit ? 'pointer' : ''
      })
      map.on('click', (e) => {
        const { plan: p, heatmap: h, hour: hr, onSelectRoute: select } = latest.current
        if (!p) return
        const [f] = map.queryRenderedFeatures(e.point, { layers: ['checkpoints', 'stops'] })
        const popup = popupRef.current!
        if (f) {
          const { id, index } = f.properties as { id: string; index: number }
          const html = f.layer.id === 'checkpoints' ? checkpointPopup(p, id, index) : stopPopup(p, id, index)
          popup.setLngLat((f.geometry as GeoJSON.Point).coordinates as [number, number]).setHTML(html).addTo(map)
          return
        }
        const [route] = map.queryRenderedFeatures(e.point, { layers: ['routes-hit'] })
        if (route) {
          select(route.properties.id as string)
          return
        }
        const [cell] = map.queryRenderedFeatures(e.point, { layers: ['heat-fill'] })
        if (cell && h) {
          popup
            .setLngLat(e.lngLat)
            .setHTML(heatPopup(h, cell.properties.cell as number, hr, p.trip.origin_timezone))
            .addTo(map)
        }
      })
      setReady(true)
    })

    return () => {
      map.remove()
      mapRef.current = null
    }
  }, [])

  // New plan → load route data, endpoints, fit the view.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    popupRef.current?.remove()
    markersRef.current.forEach((m) => m.remove())
    markersRef.current = []
    const src = (id: string) => map.getSource(id) as GeoSource
    if (!plan) {
      for (const id of ['routes', 'segments', 'checkpoints', 'stops']) src(id).setData(EMPTY)
      return
    }
    src('routes').setData(routeLines(plan))
    src('segments').setData(riskSegments(plan))
    src('checkpoints').setData(checkpointPoints(plan))
    src('stops').setData(stopPoints(plan))

    const endpoint = (cls: string, lngLat: [number, number], title: string) => {
      const el = document.createElement('div')
      el.className = `endpoint ${cls}`
      el.title = title
      return new maplibregl.Marker({ element: el }).setLngLat(lngLat).addTo(map)
    }
    const { origin, destination } = plan.trip
    markersRef.current = [
      endpoint('origin', [origin.lon, origin.lat], origin.label),
      endpoint('destination', [destination.lon, destination.lat], destination.label),
    ]
    map.fitBounds(boundsOf(plan), {
      padding: { top: 60, bottom: 170, left: 60, right: 60 },
      duration: 800,
    })
  }, [plan, ready])

  // Selected route → highlight it and show its checkpoints and stops.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    const sel = selectedId ?? ''
    const isSel = ['==', ['get', 'id'], sel] as maplibregl.FilterSpecification
    map.setFilter('routes-other', ['!=', ['get', 'id'], sel])
    for (const layer of ['selected-casing', 'segments', 'checkpoints', 'stops']) map.setFilter(layer, isSel)
    popupRef.current?.remove()
  }, [selectedId, ready])

  // Heatmap data.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    ;(map.getSource('heat') as GeoSource).setData(heatmap ? heatCells(heatmap) : EMPTY)
  }, [heatmap, ready])

  // Slider hour / metric → recolour cells (paint change only, no data upload).
  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    map.setPaintProperty('heat-fill', 'fill-color', heatColorExpression(metric, hour) as never)
  }, [hour, metric, ready])

  // Truck marker follows the slider along the selected route.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    const route = plan?.routes.find((r) => r.id === selectedId)
    if (!route || !heatmap) {
      truckRef.current?.remove()
      truckRef.current = null
      return
    }
    const unix = Math.max(heatmap.hours[hour], route.timeline[0][0])
    const pos = positionAt(route, unix)
    if (!truckRef.current) {
      const el = document.createElement('div')
      el.className = 'truck-marker'
      el.innerHTML =
        '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M3 6h11v9H3zM14 9h4l3 3v3h-7zM6.5 18.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zm11 0a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3z"/></svg>'
      truckRef.current = new maplibregl.Marker({ element: el }).setLngLat(pos).addTo(map)
    } else {
      truckRef.current.setLngLat(pos)
    }
  }, [plan, selectedId, heatmap, hour, ready])

  return <div ref={containerRef} className="map" />
}
