# Weather-Aware Truck Routing

A React + Django app that helps a truck driver choose the safest route. It compares three route
options using the **forecast at the time the truck will actually reach each checkpoint**, the load
weight, and travel time, then recommends one and explains why.

**Live app:** https://truck-routing-lf1k.onrender.com (free tier: if the API has been idle, the first
trip can take ~1 minute while it wakes up).

## What it does

1. **Input** — origin and destination (US city search), departure time (local time at the origin),
   load weight, checkpoint spacing (5–100 mi slider), optional Hours-of-Service breaks.
   Four one-click demo trips on often-stormy winter corridors. No submit button: the app plans as soon as
   the form is complete and re-plans automatically when anything changes.
2. **Routes** — up to three options from the routing API; extra detours are generated when the API
   returns fewer.
3. **Checkpoints & ETAs** — a checkpoint every N miles; ETA from the router's per-segment drive times,
   plus mandatory driver breaks (30 min after 8 h, 10 h rest after 11 h).
4. **Weather** — hourly forecast at each checkpoint for its ETA (worst of the two surrounding hours).
5. **Risk** — the assessment's wind / rain / snow thresholds and load rules; missing data is
   *Unknown*, never *Low*.
6. **Recommendation** — fewest No Travel → Severe → High miles → lowest average risk → shortest time,
   with a sentence explaining why each other route lost.
7. **Map** — all routes; the selected route coloured by risk with clickable checkpoints (ETA in driver
   and local time, weather, reasons) and rest stops; a 0–48 h forecast heatmap over the corridor
   (Risk / Wind / Rain / Snow) with a slider, Play button and a truck marker showing where the truck is
   at that hour.

## Stack

| Layer | Choice |
|---|---|
| Backend | Django 6 + Django REST Framework, Python 3.14 |
| Frontend | React 19 + TypeScript + Vite, MapLibre GL, CARTO Positron basemap |
| Routing | Public OSRM server (car profile, capped at 65 mph for trucks) |
| Place search | Open-Meteo Geocoding (US cities) |
| Weather | Open-Meteo hourly forecast (HRRR-based in the US), no key |
| Timezones | `timezonefinder` (offline) |

No database — the API is stateless with a short in-memory cache.

## Run locally

Prerequisites: Python 3.10+ (3.14 used), Node 20+.

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
.venv/bin/python manage.py runserver 8000
```

```bash
cd frontend
npm install
npm run dev                       # http://localhost:5173 (proxies /api to :8000)
```

No API keys are needed: routing (OSRM), weather and place search (Open-Meteo) are all free public services.

## Tests & checks

```bash
cd backend && .venv/bin/pytest            # 123 tests: thresholds, load rules, HOS, ETAs, ranking, caching, pipeline, API
cd frontend && npm run build && npm run lint
```

## Deploy

Everything runs on Render's free tier from one Blueprint, `render.yaml` (Dashboard → New →
Blueprint → this repo). It creates two services that are wired together automatically:

| Service | What | Notes |
|---|---|---|
| `truck-routing-api` | Django API, gunicorn 1 worker × 8 threads | One worker keeps the in-memory cache shared. Sleeps after 15 min idle; the first request after that takes ~30–60 s. |
| `truck-routing` | React static site on Render's CDN | Never sleeps. Gets the API address from the other service at build time. |

CORS on the API only allows the `truck-routing` site.

A GitHub Actions workflow (`.github/workflows/keep-alive.yml`) pings `/api/health/` every 10 minutes
so the free API rarely sleeps.

**Weather quota on shared hosting.** Open-Meteo's free tier is limited per IP address, and Render's
shared outbound IP can run out. When it does, the API answers `428 weather_needed` with the points
and the exact Open-Meteo query; the browser fetches those forecasts from its own IP and repeats the
request with them attached. All scoring and ranking still happen on the server; browser-supplied
forecasts are validated, used for that one request and never cached.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health/` | Status check |
| GET | `/api/geocode/?q=` | US place search |
| POST | `/api/trips/plan/` | Routes, checkpoints, risk, recommendation (`428` → weather fallback, see Deploy) |
| POST | `/api/trips/heatmap/` | Corridor forecast grid, every hour 0–48 h |

`POST /api/trips/plan/` body:

```json
{
  "origin": { "label": "Dallas, TX", "lat": 32.7767, "lon": -96.797 },
  "destination": { "label": "Denver, CO", "lat": 39.7392, "lon": -104.9903 },
  "departure_local": "2026-12-11T06:00",
  "load_weight_lb": 42000,
  "interval_miles": 25,
  "use_hos": true
}
```

## Project layout

```
backend/
  config/                 settings (env-driven), urls
  routing/
    services/
      risk.py             threshold table + load rules
      recommend.py        summaries, ranking, explanation
      sampling.py         checkpoints, ETAs, stops
      hos.py              Hours-of-Service model
      osrm.py             OSRM routing client (cached)
      alternatives.py     guarantees up to three distinct routes
      weather.py          Open-Meteo client (batched, cached)
      heatmap.py          corridor grid × 49 hours
      planner.py          pipeline + response shaping
      geocoding.py, geo.py, tz.py, http.py, types.py
    serializers.py, views.py, urls.py
    tests/
frontend/
  src/
    App.tsx               state and data flow
    components/           TripForm, PlaceInput, RouteCards, MapView, TimeSlider
    lib/                  geojson builders, colours, formatting, demo trips
    api/client.ts         typed API client
```
