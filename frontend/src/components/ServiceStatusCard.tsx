import type { ServiceStatusItem } from '../types/api';

const MODE_LABELS: Record<string, string> = {
  live: 'Live',
  emulator: 'Emulator',
  unavailable: 'Unavailable',
};

export function ServiceStatusCard({ services }: { services: Array<[string, ServiceStatusItem]> }) {
  return (
    <div className="glass card tilt">
      <h2>Service status</h2>
      <p className="note">
        Every service below reflects its real backend connection state. Demo adapters are never
        presented as live Google Cloud results.
      </p>
      <div className="chips">
        {services.map(([key, svc]) => {
          const cls = svc.mode === 'live' || svc.mode === 'emulator' ? 'ok' : 'no';
          const modeLabel = MODE_LABELS[svc.mode] ?? 'Demo adapter';
          return (
            <span key={key} className={`chip ${cls}`}>
              {svc.label}: {modeLabel}
            </span>
          );
        })}
      </div>
      <details className="note" style={{ marginTop: 8 }}>
        <summary>Service connection details</summary>
        <ul style={{ margin: '8px 0 0', paddingLeft: 18 }}>
          {services.map(([key, svc]) => (
            <li key={key}>
              <strong>{svc.label}:</strong> {svc.detail}
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}
