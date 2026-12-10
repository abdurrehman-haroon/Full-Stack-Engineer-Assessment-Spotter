import type { Place } from '../types'

export interface DemoTrip {
  name: string
  hint: string
  origin: Place
  destination: Place
  loadWeightLb: number
}

const place = (label: string, lat: number, lon: number, timezone: string): Place => ({
  label,
  lat,
  lon,
  timezone,
})

const PORTLAND = place('Portland, OR', 45.5152, -122.6784, 'America/Los_Angeles')
const MEDFORD = place('Medford, OR', 42.3265, -122.8756, 'America/Los_Angeles')
const CHEYENNE = place('Cheyenne, WY', 41.14, -104.8202, 'America/Denver')
const SALT_LAKE = place('Salt Lake City, UT', 40.7608, -111.891, 'America/Denver')
const DENVER = place('Denver, CO', 39.7392, -104.9903, 'America/Denver')
const SEATTLE = place('Seattle, WA', 47.6062, -122.3321, 'America/Los_Angeles')
const SPOKANE = place('Spokane, WA', 47.6588, -117.426, 'America/Los_Angeles')

/**
 * Winter corridors that are often windy, wet or snowy, picked so the demo shows High, Severe and
 * No Travel miles and the load rules. Weather is live, so on a calm day they may show less risk.
 * Loads are chosen on purpose: over 40,000 lb turns 35–44 mph gusts into Severe (spec load rule);
 * 30,000 lb leaves them as High.
 */
export const DEMO_TRIPS: DemoTrip[] = [
  {
    name: 'Portland → Medford',
    hint: 'Pacific storm: wind + rain, often No Travel miles on every route',
    origin: PORTLAND,
    destination: MEDFORD,
    loadWeightLb: 44000,
  },
  {
    name: 'Cheyenne → Salt Lake City',
    hint: 'I-80 Wyoming: famous for high-wind truck closures; heavy load escalates to Severe',
    origin: CHEYENNE,
    destination: SALT_LAKE,
    loadWeightLb: 44000,
  },
  {
    name: 'Denver → Salt Lake City',
    hint: 'Mountain gusts at a lighter load: High miles decide the route',
    origin: DENVER,
    destination: SALT_LAKE,
    loadWeightLb: 30000,
  },
  {
    name: 'Seattle → Spokane',
    hint: 'Cascade passes: snow and gusts over Snoqualmie',
    origin: SEATTLE,
    destination: SPOKANE,
    loadWeightLb: 44000,
  },
]
