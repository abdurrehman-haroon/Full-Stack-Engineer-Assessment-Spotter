const cache = new Map<string, Intl.DateTimeFormat>()

function formatter(timeZone: string, withDate: boolean) {
  const key = `${timeZone}|${withDate}`
  let f = cache.get(key)
  if (!f) {
    f = new Intl.DateTimeFormat('en-US', {
      timeZone,
      hour: 'numeric',
      minute: '2-digit',
      ...(withDate ? { weekday: 'short', month: 'short', day: 'numeric' } : {}),
      timeZoneName: 'short',
    })
    cache.set(key, f)
  }
  return f
}

export function formatTime(iso: string | number, timeZone: string, withDate = true) {
  const date = typeof iso === 'number' ? new Date(iso * 1000) : new Date(iso)
  return formatter(timeZone, withDate).format(date)
}

export function sameOffset(iso: string, tzA: string, tzB: string) {
  return formatTime(iso, tzA, false).split(' ').pop() === formatTime(iso, tzB, false).split(' ').pop()
}

export function formatHours(hours: number) {
  const total = Math.round(hours * 60)
  return `${Math.floor(total / 60)}h ${String(total % 60).padStart(2, '0')}m`
}

export function formatMiles(miles: number) {
  return `${Math.round(miles).toLocaleString()} mi`
}

/** "YYYY-MM-DDTHH:00" for the next full hour, as wall-clock time in ``timeZone``. */
export function nextHourLocal(timeZone: string) {
  const d = new Date(Date.now() + 60 * 60 * 1000)
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('en-CA', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      hourCycle: 'h23',
    })
      .formatToParts(d)
      .map((p) => [p.type, p.value]),
  )
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:00`
}

export function escapeHtml(s: string) {
  return s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)
}
