/**
 * Minimal toast store: call `toast.error(...)` / `toast.warning(...)` / `toast.info(...)` /
 * `toast.success(...)` from anywhere; <Toaster /> renders once in App.
 *
 * - Auto-dismiss, with the timer paused while the pointer is over a toast.
 * - An identical toast already on screen is refreshed instead of stacked (auto-planning can hit
 *   the same error several times in a row).
 * - Dismissal is two-step (`leaving`, then removed) so the exit can animate.
 */
export type ToastKind = 'error' | 'warning' | 'info' | 'success'

export interface Toast {
  id: number
  kind: ToastKind
  title: string
  lines: string[]
  duration: number
  /** Bumped when an identical toast is shown again, so the countdown bar restarts. */
  version: number
  leaving: boolean
}

const DURATION_MS: Record<ToastKind, number> = {
  error: 8000,
  warning: 7000,
  info: 6000,
  success: 4000,
}
const EXIT_MS = 200
const MAX_TOASTS = 4

let toasts: Toast[] = []
let nextId = 1
const timers = new Map<number, { handle: number; endsAt: number; remaining: number }>()
const listeners = new Set<() => void>()

const emit = () => listeners.forEach((l) => l())
const update = (id: number, patch: Partial<Toast>) => {
  toasts = toasts.map((t) => (t.id === id ? { ...t, ...patch } : t))
}

function startTimer(id: number, ms: number) {
  window.clearTimeout(timers.get(id)?.handle)
  timers.set(id, { handle: window.setTimeout(() => dismiss(id), ms), endsAt: Date.now() + ms, remaining: ms })
}

export function dismiss(id: number) {
  window.clearTimeout(timers.get(id)?.handle)
  timers.delete(id)
  if (!toasts.some((t) => t.id === id && !t.leaving)) return
  update(id, { leaving: true })
  emit()
  window.setTimeout(() => {
    toasts = toasts.filter((t) => t.id !== id)
    emit()
  }, EXIT_MS)
}

export function pause(id: number) {
  const t = timers.get(id)
  if (!t) return
  window.clearTimeout(t.handle)
  timers.set(id, { ...t, handle: 0, remaining: Math.max(0, t.endsAt - Date.now()) })
}

export function resume(id: number) {
  const t = timers.get(id)
  if (t && !t.handle) startTimer(id, Math.max(1200, t.remaining))
}

function show(kind: ToastKind, title: string, message: string | string[]) {
  const lines = Array.isArray(message) ? message : [message]
  const key = JSON.stringify([kind, title, lines])
  const existing = toasts.find((t) => !t.leaving && JSON.stringify([t.kind, t.title, t.lines]) === key)
  const duration = DURATION_MS[kind]
  if (existing) {
    update(existing.id, { version: existing.version + 1 })
    startTimer(existing.id, duration)
  } else {
    const id = nextId++
    toasts = [...toasts, { id, kind, title, lines, duration, version: 0, leaving: false }]
    startTimer(id, duration)
    const visible = toasts.filter((t) => !t.leaving)
    if (visible.length > MAX_TOASTS) dismiss(visible[0].id)
  }
  emit()
}

export const toast = {
  error: (title: string, message: string | string[]) => show('error', title, message),
  warning: (title: string, message: string | string[]) => show('warning', title, message),
  info: (title: string, message: string | string[]) => show('info', title, message),
  success: (title: string, message: string | string[]) => show('success', title, message),
}

export const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => {
    listeners.delete(l)
  }
}

export const getToasts = () => toasts
