import type { LevelKey, RiskKey } from '../types'

export const RISK_ORDER: RiskKey[] = ['low', 'moderate', 'high', 'severe', 'no_travel']

export const LEVELS: Record<LevelKey, { label: string; color: string; score: number }> = {
  low: { label: 'Low', color: '#2e9e5b', score: 0 },
  moderate: { label: 'Moderate', color: '#e3b505', score: 1 },
  high: { label: 'High', color: '#f07c1b', score: 2 },
  severe: { label: 'Severe', color: '#d62728', score: 3 },
  no_travel: { label: 'No Travel', color: '#5b1a8b', score: 4 },
  unknown: { label: 'Unknown', color: '#9aa5b1', score: -1 },
}

/** MapLibre `match` expression mapping a level key property to its colour. */
export function levelColorExpression(property = 'level') {
  return [
    'match',
    ['get', property],
    ...Object.entries(LEVELS).flatMap(([k, v]) => [k, v.color]),
    LEVELS.unknown.color,
  ]
}
