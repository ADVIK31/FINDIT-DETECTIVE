import { useEffect, useState, type CSSProperties } from 'react';
import type {
  CaseState,
  OverviewResponse,
  ReportOwnerView,
  Role,
} from '../types/api';
import type { AppView } from './NavHeader';

interface OverviewViewProps {
  userRole: Role;
  overview: OverviewResponse | null;
  reports: ReportOwnerView[];
  selectedReport: ReportOwnerView | null;
  bestScore: number;
  onSelectReport: (reportId: string) => void;
  onNavigate: (view: AppView) => void;
  onMarkNotificationRead: (id: string) => void;
}

const JOURNEY_STEPS: Array<{ key: CaseState; label: string }> = [
  { key: 'reported', label: 'Reported' },
  { key: 'possible_match', label: 'Possible match' },
  { key: 'claim_review', label: 'Claim review' },
  { key: 'pickup_arranged', label: 'Pickup arranged' },
  { key: 'returned', label: 'Returned' },
];

const STORY_STEPS: Array<{ title: string; summary: string }> = [
  { title: 'Report', summary: 'Tell us what you lost or found, with coarse location and optional photo.' },
  { title: 'Possible match', summary: 'Bounded indexed search explains each lead — never proof of ownership.' },
  { title: 'Claim review', summary: 'Answer private ownership questions. Staff make the final call.' },
  { title: 'Pickup arranged', summary: 'Show a single-use scannable code at the campus desk before it expires.' },
  { title: 'Returned', summary: 'Both sides confirm handoff and the pickup token retires atomically.' },
];

const TERMINAL_STATES = new Set<CaseState>(['rejected', 'disputed', 'expired', 'cancelled']);

function stepIndexFor(state: CaseState | undefined): number {
  if (!state) return -1;
  const idx = JOURNEY_STEPS.findIndex((s) => s.key === state);
  if (idx >= 0) return idx;
  if (state === 'disputed' || state === 'rejected') return 2;
  if (state === 'expired' || state === 'cancelled') return 3;
  return 0;
}

function nextActionCopy(
  state: CaseState | undefined,
  role: Role,
): { text: string; target?: AppView; cta?: string } {
  const isStaff = role === 'staff' || role === 'admin';
  if (!state) {
    return {
      text: 'Submit a Lost or Found report to begin.',
      target: 'report',
      cta: 'Create report',
    };
  }
  switch (state) {
    case 'reported':
      return {
        text: 'Report stored privately. Review attributes or check bounded match leads.',
        target: 'matches',
        cta: 'Check matches',
      };
    case 'possible_match':
      return {
        text: 'Review your possible matches. A match is a lead, never proof of ownership.',
        target: 'matches',
        cta: 'Review leads',
      };
    case 'claim_review':
      return isStaff
        ? {
            text: 'A claim is waiting. Review it in the Staff queue.',
            target: 'staff',
            cta: 'Open Staff queue',
          }
        : {
            text: 'Staff are reviewing your claim. Nothing is released until they approve it.',
          };
    case 'pickup_arranged':
      return {
        text: 'Show your pickup code at the campus desk before it expires.',
        target: 'pickup',
        cta: 'Open Pickup pass',
      };
    case 'returned':
      return {
        text: 'Item returned. Thanks for closing the loop.',
      };
    default:
      return {
        text: `This item is ${state}. Start a new report if you still need help.`,
        target: 'report',
        cta: 'New report',
      };
  }
}

function useCountUp(target: number): number {
  const [val, setVal] = useState(target);
  useEffect(() => {
    const reduced =
      typeof window !== 'undefined' &&
      (import.meta.env.MODE === 'test' ||
        window.matchMedia?.('(prefers-reduced-motion: reduce)').matches);
    if (reduced) {
      setVal(target);
      return;
    }
    const start = performance.now();
    let raf = 0;
    const step = (now: number) => {
      const p = Math.min(1, (now - start) / 900);
      setVal(Math.round(target * (1 - Math.pow(1 - p, 3))));
      if (p < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target]);
  return val;
}

export function OverviewView({
  userRole,
  overview,
  reports,
  selectedReport,
  bestScore,
  onSelectReport,
  onNavigate,
  onMarkNotificationRead,
}: OverviewViewProps) {
  const [storyIdx, setStoryIdx] = useState(0);
  const currentState = selectedReport?.state;
  const activeIndex = stepIndexFor(currentState);
  const isTerminal = currentState ? TERMINAL_STATES.has(currentState) : false;
  const nextInfo = nextActionCopy(currentState, userRole);
  const services = overview ? Object.entries(overview.services) : [];

  const foundStat = useCountUp(overview?.found_count ?? 0);
  const scoreStat = useCountUp(bestScore);
  const attemptsStat = useCountUp(overview?.claim_attempts_remaining ?? 3);

  useEffect(() => {
    document.getElementById('h-overview')?.focus({ preventScroll: true });
  }, []);

  useEffect(() => {
    const idx = Math.max(0, activeIndex);
    setStoryIdx(idx);
  }, [activeIndex]);

  const activeStory = STORY_STEPS[storyIdx] ?? STORY_STEPS[0];
  const storyProgress = (storyIdx + 1) / STORY_STEPS.length;

  return (
    <section aria-labelledby="h-overview">
      <div className="head-row">
        <div>
          <p className="mono">Status</p>
          <h1 className="page-h" id="h-overview" tabIndex={-1}>
            Where your item stands
          </h1>
        </div>
        {reports.length > 0 && (
          <div className="case-picker">
            <label htmlFor="active-case-select">Active case</label>
            <select
              id="active-case-select"
              value={selectedReport?.id ?? ''}
              onChange={(e) => onSelectReport(e.target.value)}
            >
              {reports.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.id} — {r.report_type} {r.category} ({r.area}) [{r.state}]
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      <ol className="steps" aria-label="Item status">
        {JOURNEY_STEPS.map((step, i) => {
          const done = activeIndex > i || (currentState === 'returned' && i === 4);
          const cur = activeIndex === i && !isTerminal && currentState !== 'returned';
          const cls = done ? 'done' : cur ? 'cur' : '';
          const srStatus = done ? 'done' : cur ? 'current' : 'upcoming';
          return (
            <li key={step.key} className={cls} aria-current={cur ? 'step' : undefined}>
              <span className="ic" aria-hidden="true">
                {done ? '✓' : cur ? '●' : '○'}
              </span>
              <b>{step.label}</b>
              <span className="sr">{srStatus}</span>
            </li>
          );
        })}
        {isTerminal && currentState && (
          <li className="end" aria-current="step">
            <span className="ic" aria-hidden="true">
              !
            </span>
            <b>{currentState.replace('_', ' ').toUpperCase()}</b>
            <span className="sr">terminal state</span>
          </li>
        )}
      </ol>

      <div className="next glass">
        <span>{nextInfo.text}</span>
        {nextInfo.target && nextInfo.cta && (
          <button
            type="button"
            className="pill solid sm"
            onClick={() => onNavigate(nextInfo.target!)}
          >
            {nextInfo.cta}
          </button>
        )}
      </div>

      <div className="grid3">
        <div className="glass card tilt stat">
          <b>{foundStat}</b>
          <p className="mono">Found items on file</p>
        </div>
        <div className="glass card tilt stat">
          <b>{scoreStat}</b>
          <p className="mono">Best match score</p>
        </div>
        <div className="glass card tilt stat">
          <b>{attemptsStat}</b>
          <p className="mono">Claim attempts left</p>
        </div>
      </div>

      <div className="two">
        <div className="glass card tilt">
          <h2>Activity timeline</h2>
          <ol className="tl">
            {overview?.events.length ? (
              overview.events.map((ev) => (
                <li key={ev.id}>
                  <time dateTime={ev.created_at}>
                    {new Date(ev.created_at).toLocaleTimeString([], {
                      hour: '2-digit',
                      minute: '2-digit',
                    })}
                  </time>
                  [{ev.case_id}] {ev.message}
                </li>
              ))
            ) : (
              <li>Nothing yet. Events appear here as your report moves along.</li>
            )}
          </ol>
        </div>

        <div className="glass card tilt">
          <h2>Service status</h2>
          <p className="note">
            Every service below reflects its real backend connection state. Demo adapters are never
            presented as live Google Cloud results.
          </p>
          <div className="chips">
            {services.map(([key, svc]) => {
              const cls = svc.mode === 'live' || svc.mode === 'emulator' ? 'ok' : 'no';
              const modeLabel =
                svc.mode === 'live'
                  ? 'Live'
                  : svc.mode === 'emulator'
                    ? 'Emulator'
                    : svc.mode === 'unavailable'
                      ? 'Unavailable'
                      : 'Demo adapter';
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
      </div>

      <div className="glass card tilt" style={{ marginBottom: 16 }}>
        <h2>In-app notifications</h2>
        <ol className="tl">
          {overview?.notifications.length ? (
            overview.notifications.map((n) => (
              <li key={n.id}>
                <strong>{n.title}:</strong> {n.body}{' '}
                {!n.read && (
                  <button
                    type="button"
                    className="pill ghost sm"
                    style={{ marginLeft: 8 }}
                    onClick={() => onMarkNotificationRead(n.id)}
                  >
                    Mark read
                  </button>
                )}
              </li>
            ))
          ) : (
            <li>No notifications yet. Push notifications remain disabled unless FCM is configured.</li>
          )}
        </ol>
      </div>

      <section className="glass card tilt story" aria-label="How FindIt works">
        <p className="mono">How FindIt works</p>
        <h2 className="big">{activeStory.title}</h2>
        <p className="sp">{activeStory.summary}</p>
        <div className="sl" aria-hidden="true">
          <i style={{ '--p': storyProgress } as CSSProperties} />
        </div>
        <ol className="dots" aria-label="Workflow steps preview">
          {STORY_STEPS.map((st, idx) => (
            <li key={st.title}>
              <button
                type="button"
                className="dot-btn"
                aria-label={`Workflow step ${idx + 1}: ${st.title}`}
                aria-current={idx === storyIdx ? 'step' : undefined}
                onClick={() => setStoryIdx(idx)}
              >
                <i className={idx <= storyIdx ? 'on' : ''} aria-hidden="true" />
                {st.title}
              </button>
            </li>
          ))}
        </ol>
      </section>
    </section>
  );
}
