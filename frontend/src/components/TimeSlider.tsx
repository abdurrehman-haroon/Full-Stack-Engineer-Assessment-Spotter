import { useEffect, useState } from 'react'
import { formatTime } from '../lib/format'
import { LEVELS, RISK_ORDER } from '../lib/levels'
import type { HeatMetric, Heatmap } from '../types'

interface Props {
  heatmap: Heatmap | null
  loading: boolean
  failed: boolean
  hour: number
  onHour: (h: number) => void
  metric: HeatMetric
  onMetric: (m: HeatMetric) => void
  timeZone: string
}

const METRICS: { key: HeatMetric; label: string; scale: string[] }[] = [
  { key: 'risk', label: 'Risk', scale: ['Low', 'Moderate', 'High', 'Severe', 'No Travel'] },
  { key: 'gust', label: 'Wind', scale: ['<25', '25', '35', '45', '55+ mph'] },
  { key: 'rain', label: 'Rain', scale: ['<0.10', '0.10', '0.25', '0.50', '>1.0 in/hr'] },
  { key: 'snow', label: 'Snow', scale: ['<0.5', '0.5', '1.0', '2.0', '>3.0 in/hr'] },
]

export function TimeSlider({ heatmap, loading, failed, hour, onHour, metric, onMetric, timeZone }: Props) {
  const [playing, setPlaying] = useState(false)
  const maxHour = heatmap ? heatmap.hours.length - 1 : 48

  useEffect(() => {
    if (!playing) return
    const timer = window.setInterval(() => {
      onHour(hour >= maxHour ? 0 : hour + 1)
    }, 350)
    return () => window.clearInterval(timer)
  }, [playing, hour, maxHour, onHour])

  const current = METRICS.find((m) => m.key === metric)!

  return (
    <div className="time-panel">
      <div className="time-panel-top">
        <div className="segmented small" role="radiogroup" aria-label="Heatmap layer">
          {METRICS.map((m) => (
            <button
              type="button"
              key={m.key}
              role="radio"
              aria-checked={metric === m.key}
              className={metric === m.key ? 'selected' : ''}
              onClick={() => onMetric(m.key)}
            >
              {m.label}
            </button>
          ))}
        </div>
        <div className="time-label">
          {heatmap ? (
            <>
              <strong>+{hour}h</strong> · {formatTime(heatmap.hours[hour], timeZone)}
            </>
          ) : loading ? (
            'Loading corridor forecast…'
          ) : (
            failed ? 'Heatmap unavailable' : 'Forecast heatmap'
          )}
        </div>
      </div>
      <div className="time-panel-row">
        <button
          type="button"
          className="play"
          disabled={!heatmap}
          onClick={() => setPlaying((p) => !p)}
          aria-label={playing ? 'Pause' : 'Play forecast'}
        >
          {playing ? '❚❚' : '▶'}
        </button>
        <input
          type="range"
          min={0}
          max={maxHour}
          step={1}
          value={hour}
          disabled={!heatmap}
          onChange={(e) => {
            setPlaying(false)
            onHour(Number(e.target.value))
          }}
          aria-label="Forecast hour from departure"
        />
      </div>
      <div className="legend">
        {RISK_ORDER.map((k, i) => (
          <span key={k}>
            <i style={{ background: LEVELS[k].color }} />
            {current.scale[i]}
          </span>
        ))}
      </div>
    </div>
  )
}
