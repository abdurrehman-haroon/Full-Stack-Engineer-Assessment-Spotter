# Report: Weather-Aware Truck Routing

This report explains how the app works, the decisions behind it, and its limits.
Live app: https://truck-routing-lf1k.onrender.com

![Overview: Cheyenne → Salt Lake City with a 44,000 lb load](screenshots/01-overview.png)

## 1. The problem

A driver enters an origin, a destination, a departure time and a load weight. The app compares three
routes, checks the forecast **at the time the truck will actually be at each point**, scores the
weather risk for that load, and recommends one route with a one-line reason.

## 2. How a trip is planned

1. **Routes.** The public OSRM server returns the fastest route and its alternatives. If it returns
   fewer than three, the app asks for detours through points on either side of the fastest route's
   midpoint and keeps only routes that share at most 75% of their length with one already chosen.
2. **Truck speed.** OSRM uses a car profile, so every road segment is capped at 65 mph.
3. **Checkpoints.** A checkpoint every N miles (5–100, default 25). Each one stands for the stretch of
   road around it.
4. **Arrival times.** Each checkpoint's ETA comes from the router's drive times plus Hours-of-Service
   stops when enabled: a 30-minute break after 8 hours of driving and a 10-hour rest after 11 hours.
   The 14-hour window and the weekly limits are not modelled.
5. **Weather.** The hourly forecast (Open-Meteo) at each checkpoint for its ETA. When the ETA falls
   between two forecast hours, the app uses the worse of the two for each value, to stay on the
   safe side.
6. **Risk and recommendation**, below.

Departure time is local time at the origin. Every time in the app is shown in the driver's time
(origin time zone) and, where it differs, in local time at that place.

![Checkpoint popup: ETA in driver and local time, forecast, and why it is Severe](screenshots/02-checkpoint-popup.png)

## 3. Risk rules

The assessment's table, applied to each checkpoint:

| Level | Wind (mph) | Rain (in/hr) | Snow (in/hr) |
|---|---|---|---|
| Low | < 25 | < 0.10 | < 0.5 |
| Moderate | 25–34 | 0.10–0.24 | 0.5–0.9 |
| High | 35–44 | 0.25–0.49 | 1.0–1.9 |
| Severe | 45–54 | 0.50–1.00 | 2.0–3.0 |
| No Travel | ≥ 55 | > 1.00 | > 3.0 |

Load rules: wind 45–54 mph with more than 30,000 lb is **No Travel**; wind 35–44 mph with more than
40,000 lb is **Severe**.

Decisions:

- **Wind means gusts.** A truck is blown over by gusts, not the average wind, so the app uses the gust
  speed (never less than the sustained speed).
- **The worst factor wins.** A checkpoint's level is the highest of wind, rain, snow and the load rule.
- **Values on a boundary go to the higher level**, for example exactly 35 mph is High. The one
  exception is the No Travel column for rain and snow, which the spec writes as "> 1.00" and "> 3.0",
  so exactly 1.00 in/hr of rain stays Severe.
- **Missing data is Unknown, never Low.** If there is no forecast for a place and time, the checkpoint
  is marked Unknown and left out of the averages.

Each popup lists the reasons, for example "Load 44,000 lb > 40,000 lb with 35–44 mph wind → Severe".

## 4. Choosing the route

Each checkpoint's level applies to the miles it covers, which gives every route its miles per level.
Routes are then ranked in this order:

1. Fewest **No Travel** miles
2. Fewest **Severe** miles
3. Fewest **High** miles
4. Lowest **average risk**
5. Shortest **driving time**

No Travel comes first because the spec's list starts at Severe, but a route with No Travel miles
should never beat one without them.

**Average risk** is mile-weighted and shown as a percentage: Low = 0%, Moderate = 25%, High = 50%,
Severe = 75%, No Travel = 100%.

**Balancing risk and time.** The spec also asks to balance weather risk against travel time. Routes
whose average risk is within **5 percentage points** of the safest one count as "similar risk" and
are ordered by driving time, so a tiny risk difference never sends a truck on a much longer detour.
Driving time excludes breaks and rests, because those depend on the driver, not the road.

The recommendation names the deciding reason for every other route:

![Route cards: miles per level, average risk and the recommendation](screenshots/03-route-cards.png)

In a stormier example, every route has Severe miles, so the one with the fewest wins:

![Seattle → Spokane: all routes cross Severe wind; Route A has the fewest Severe miles](screenshots/05-seattle-spokane.png)

## 5. Forecast heatmap

The map shows a 0–48 hour forecast over the corridor around all three routes (about 40 miles either
side). A slider and a Play button step through the hours; a truck marker shows where the selected
route's truck is at that hour. Layers: Risk (for this load), Wind, Rain and Snow, all on the same
colour scale. Clicking a square shows its forecast.

To keep one request fast and within the weather API's free limits, the corridor is split into at most
200 squares, and the squares get larger on long trips.

![Heatmap on the Wind layer at +20 h, with the truck marker partway along the route](screenshots/04-heatmap-wind-20h.png)

## 6. Behaviour and speed

- **No submit button.** The trip is planned as soon as the form is complete. Changing the checkpoint
  spacing, load or breaks re-plans in place and keeps the map and slider where they were.
- **Errors and notes appear as toasts**, never as raw API messages.
- **Caching.** Routes and forecasts are cached for 15 minutes, so changing a setting is quick. A
  trip usually takes 2–6 seconds, most of it the public routing server.
- **Detours start in parallel** and the response is sent as soon as three routes are found.

## 7. Hosting

Both parts run on Render's free tier from one Blueprint (`render.yaml`): the Django API and the
React static site. The API only accepts requests from the site (CORS).

**Weather quota.** Open-Meteo's free tier is limited per IP address, and Render's shared outbound IP
runs out of it. When that happens the API answers `428 weather_needed` with the points it needs; the
browser fetches those forecasts itself from its own IP and sends the same request again with them
attached. All scoring and ranking still happen on the server; the browser's forecasts are checked,
used for that one request only, and never cached. Locally, nothing changes.

A GitHub Actions job pings the API every 10 minutes so the free service rarely sleeps.

## 8. Testing

123 backend tests cover the thresholds and boundaries, load rules, Hours-of-Service, ETAs, the
ranking and its explanation, caching, the full pipeline with fake routes and weather, the API's
validation and the weather fallback. The frontend is type-checked and linted.

## 9. Limitations and next steps

- **Car routing.** OSRM has no truck profile, so height, weight and hazmat restrictions are not
  considered. A truck routing API would fix this.
- **Forecast detail.** Forecasts are hourly on a model grid of a few kilometres; very local events
  (a single gusty gap) can be missed.
- **Hours of Service** are simplified (no 14-hour window or weekly limits).
- **Heatmap resolution** drops on long trips because of the 200-square limit.
- **Free hosting.** The API sleeps after 15 idle minutes (about a minute to wake), and the weather
  quota relies on the browser fallback above.
- **Next:** a truck routing provider, departure-time suggestions ("leave 3 hours later to avoid the
  storm"), and road-closure data.
