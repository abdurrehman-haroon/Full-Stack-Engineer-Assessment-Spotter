import { useSyncExternalStore } from 'react'
import { dismiss, getToasts, pause, resume, subscribe, type ToastKind } from '../lib/toast'

const ICONS: Record<ToastKind, string> = {
  // Lucide-style 24px outline icons.
  error: 'M12 8v4m0 4h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z',
  warning: 'M12 9v4m0 4h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z',
  info: 'M12 16v-4m0-4h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z',
  success: 'm9 12 2 2 4-4m7 2a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z',
}

export function Toaster() {
  const items = useSyncExternalStore(subscribe, getToasts)
  return (
    <section className="toaster" aria-label="Notifications">
      {items.map((t) => (
        <div
          key={t.id}
          className={`toast toast-${t.kind}${t.leaving ? ' leaving' : ''}`}
          role={t.kind === 'error' ? 'alert' : 'status'}
          onMouseEnter={() => pause(t.id)}
          onMouseLeave={() => resume(t.id)}
        >
          <span className="toast-icon" aria-hidden>
            <svg viewBox="0 0 24 24" width="18" height="18">
              <path d={ICONS[t.kind]} />
            </svg>
          </span>
          <div className="toast-body">
            <strong>{t.title}</strong>
            {t.lines.length === 1 ? (
              <p>{t.lines[0]}</p>
            ) : (
              <ul>
                {t.lines.map((l) => (
                  <li key={l}>{l}</li>
                ))}
              </ul>
            )}
          </div>
          <button type="button" className="toast-close" aria-label="Dismiss" onClick={() => dismiss(t.id)}>
            <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden>
              <path d="M18 6 6 18M6 6l12 12" />
            </svg>
          </button>
          <span
            key={t.version}
            className="toast-progress"
            style={{ animationDuration: `${t.duration}ms` }}
            aria-hidden
          />
        </div>
      ))}
    </section>
  )
}
