# Weather-Aware Truck Routing — Spotter Full Stack Assessment

Compares three truck routes using the forecast **at the time the truck reaches each checkpoint**,
scores the weather risk for the load, and recommends one route with a one-line reason.

**Live app:** https://truck-routing-lf1k.onrender.com (free hosting: if it has been idle, the first trip
can take about a minute).

**Report:** [`docs/REPORT.md`](docs/REPORT.md) covers how trips are planned, the risk rules, how the
route is chosen, the heatmap, hosting, testing and limitations, with screenshots.

![App overview](docs/screenshots/01-overview.png)

## Stack

- **Backend:** Django 6 + Django REST Framework (Python 3.14), stateless with a 15-minute in-memory cache
- **Frontend:** React 19 + TypeScript + Vite, MapLibre GL with a CARTO basemap
- **Data:** OSRM (routes), Open-Meteo (forecasts and city search). No API keys needed.

## Project layout

```
backend/routing/services/   risk rules, ranking, checkpoints and ETAs, Hours of Service,
                            routing, weather, heatmap, trip pipeline
backend/routing/tests/      123 tests
frontend/src/               App, components (form, route cards, map, time slider), API client
docs/                       REPORT.md and screenshots
render.yaml                 Render deployment (API + static site)
```

## Run locally

Requires Python 3.10+ and Node 20+.

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
.venv/bin/python manage.py runserver 8000
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 and pick one of the example trips.

## Tests

```bash
cd backend && .venv/bin/pytest
cd frontend && npm run build && npm run lint
```

## Deploy

Render → New → Blueprint → this repo. `render.yaml` creates the API and the static site and connects
them. Details in the report, section 7.

## AI assistance

I used Claude Code (an AI coding assistant) to build this project. The product and logic decisions
were mine: routing and weather sources, how routes are ranked, what counts as travel time, checkpoint
and heatmap behaviour, and what the map shows. I reviewed the code and checked the results in the
running app.
