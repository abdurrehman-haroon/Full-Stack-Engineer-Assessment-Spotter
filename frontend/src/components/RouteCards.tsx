import { formatHours, formatMiles, formatTime } from '../lib/format'
import { LEVELS, RISK_ORDER } from '../lib/levels'
import type { RouteData, TripPlan } from '../types'

interface Props {
  plan: TripPlan
  selectedId: string
  onSelect: (id: string) => void
}

function RiskBar({ route }: { route: RouteData }) {
  const total = route.distance_miles || 1
  const parts = [
    ...RISK_ORDER.map((k) => ({ key: k, miles: route.summary.miles_by_level[k] })),
    { key: 'unknown' as const, miles: route.summary.unknown_miles },
  ].filter((p) => p.miles > 0)
  return (
    <div className="risk-bar" role="img" aria-label="Miles by risk level">
      {parts.map((p) => (
        <span
          key={p.key}
          style={{ width: `${(p.miles / total) * 100}%`, background: LEVELS[p.key].color }}
          title={`${LEVELS[p.key].label}: ${formatMiles(p.miles)}`}
        />
      ))}
    </div>
  )
}

export function RouteCards({ plan, selectedId, onSelect }: Props) {
  const tz = plan.trip.origin_timezone
  const byId = Object.fromEntries(plan.routes.map((r) => [r.id, r]))
  return (
    <section className="results">
      <div className="recommendation">
        <span className="eyebrow">Recommended</span>
        <p>{plan.recommendation_reason}</p>
      </div>

      <ol className="route-cards">
        {plan.ranking.map((id, rank) => {
          const r = byId[id]
          const m = r.summary.miles_by_level
          const recommended = id === plan.recommended_route_id
          const rests = r.stops.filter((s) => s.kind === 'rest').length
          const breaks = r.stops.length - rests
          return (
            <li key={id}>
              <button
                type="button"
                className={`route-card${id === selectedId ? ' selected' : ''}`}
                onClick={() => onSelect(id)}
                aria-pressed={id === selectedId}
              >
                <div className="route-card-head">
                  <span className="route-id">{id}</span>
                  <span className="route-label">{r.label}</span>
                  {recommended ? (
                    <span className="badge recommended">Best</span>
                  ) : (
                    <span className="badge">#{rank + 1}</span>
                  )}
                </div>
                <div className="route-stats">
                  <span>{formatMiles(r.distance_miles)}</span>
                  <span>{formatHours(r.duration_hours)}</span>
                  <span>
                    Arrive {formatTime(r.arrival, tz)}
                    {r.checkpoints.at(-1)!.timezone !== tz &&
                      ` (${formatTime(r.arrival, r.checkpoints.at(-1)!.timezone, false)} local)`}
                  </span>
                </div>
                <RiskBar route={r} />
                <dl className="route-metrics">
                  <div>
                    <dt>No Travel</dt>
                    <dd className={m.no_travel ? 'bad' : ''}>{formatMiles(m.no_travel)}</dd>
                  </div>
                  <div>
                    <dt>Severe</dt>
                    <dd className={m.severe ? 'bad' : ''}>{formatMiles(m.severe)}</dd>
                  </div>
                  <div>
                    <dt>High</dt>
                    <dd>{formatMiles(m.high)}</dd>
                  </div>
                  <div>
                    <dt>Avg risk</dt>
                    <dd>{r.summary.average_risk == null ? '—' : `${r.summary.average_risk.toFixed(0)}%`}</dd>
                  </div>
                </dl>
                {(r.stops.length > 0 || r.summary.unknown_miles > 0) && (
                  <p className="route-foot">
                    {r.stops.length > 0 &&
                      `Driving ${formatHours(r.drive_hours)} + ${breaks} break${breaks === 1 ? '' : 's'}${rests ? `, ${rests} 10h rest` : ''}`}
                    {r.summary.unknown_miles > 0 && ` · ${formatMiles(r.summary.unknown_miles)} without forecast`}
                  </p>
                )}
              </button>
            </li>
          )
        })}
      </ol>
    </section>
  )
}
