export type RiskKey = 'low' | 'moderate' | 'high' | 'severe' | 'no_travel'
export type LevelKey = RiskKey | 'unknown'
export type LonLat = [number, number]

export interface Place {
  label: string
  lat: number
  lon: number
  timezone: string
}

export interface Weather {
  wind_mph: number
  gust_mph: number
  rain_in_hr: number
  snow_in_hr: number
}

export interface CheckpointData {
  mile: number
  position: LonLat
  eta: string
  timezone: string
  segment_miles: number
  level: LevelKey
  reasons: string[]
  weather: Weather | null
}

export interface StopData {
  kind: 'break' | 'rest'
  mile: number
  position: LonLat
  timezone: string
  start: string
  end: string
}

export interface RouteSummary {
  miles_by_level: Record<RiskKey, number>
  unknown_miles: number
  average_risk: number | null
  worst_level: RiskKey | null
}

export interface RouteData {
  id: string
  label: string
  distance_miles: number
  drive_hours: number
  duration_hours: number
  departure: string
  arrival: string
  geometry: LonLat[]
  segments: { level: LevelKey; coordinates: LonLat[] }[]
  checkpoints: CheckpointData[]
  stops: StopData[]
  timeline: [number, number, number][]
  summary: RouteSummary
}

export interface TripPlan {
  trip: {
    origin: { label: string; lat: number; lon: number }
    destination: { label: string; lat: number; lon: number }
    departure: string
    origin_timezone: string
    load_weight_lb: number
    interval_miles: number
    use_hos: boolean
  }
  recommended_route_id: string
  recommendation_reason: string
  ranking: string[]
  notes: string[]
  routes: RouteData[]
}

export interface Heatmap {
  cell_size: { dlat: number; dlon: number }
  cells: LonLat[]
  hours: number[]
  risk: number[][]
  gust_mph: (number | null)[][]
  rain_in_hr: (number | null)[][]
  snow_in_hr: (number | null)[][]
}

export type HeatMetric = 'risk' | 'gust' | 'rain' | 'snow'

export interface TripInput {
  origin: Place | null
  destination: Place | null
  departureLocal: string
  loadWeightLb: number
  intervalMiles: number
  useHos: boolean
}
