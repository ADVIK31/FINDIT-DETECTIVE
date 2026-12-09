import type { CSSProperties } from 'react';
import type { MatchCandidate } from '../types/api';

interface MatchCardProps {
  candidate: MatchCandidate;
  claimDisabled: boolean;
  onStartClaim: () => void;
  onDismiss: () => void;
  onReportAbuse: () => void;
}

export function MatchCard({
  candidate: cand,
  claimDisabled,
  onStartClaim,
  onDismiss,
  onReportAbuse,
}: MatchCardProps) {
  return (
    <article className="glass card tilt match">
      <div>
        <div
          className="ring"
          role="img"
          aria-label={`Match score ${cand.score} out of 100`}
          style={{ '--v': cand.score } as CSSProperties}
        >
          <b>{cand.score}</b>
        </div>
      </div>

      <div>
        <h2 style={{ margin: '0 0 8px' }}>
          {cand.found_category} found at {cand.found_area}
        </h2>
        <p className="mono" style={{ marginBottom: 10 }}>
          Lead ID: {cand.found_report_id} • Reported ~{Math.round(cand.found_hours_ago)} h ago
        </p>

        <div className="chips">
          {cand.reasons.map((reason) => (
            <span key={reason} className={`chip ${/missing/i.test(reason) ? 'no' : 'ok'}`}>
              {reason}
            </span>
          ))}
        </div>

        <p className="lock">{cand.privacy_lock_notice}</p>

        <details className="note" style={{ marginTop: 10 }}>
          <summary>Signal &amp; weight breakdown</summary>
          <p style={{ margin: '8px 0 0' }}>
            Category: {Math.round(cand.signals.category * 100)}% (weight{' '}
            {cand.weights_used.category ?? 0}) • Description:{' '}
            {Math.round(cand.signals.description * 100)}% (weight{' '}
            {cand.weights_used.description ?? 0}) • Time:{' '}
            {Math.round(cand.signals.time * 100)}% (weight {cand.weights_used.time ?? 0}) •
            Location: {Math.round(cand.signals.location * 100)}% (weight{' '}
            {cand.weights_used.location ?? 0}) • Visual:{' '}
            {cand.signals.visual === null
              ? 'missing (re-weighted)'
              : `${Math.round(cand.signals.visual * 100)}% (weight ${
                  cand.weights_used.visual ?? 0
                })`}
          </p>
        </details>

        <div className="acts2">
          <button
            type="button"
            className="pill solid sm"
            disabled={claimDisabled}
            onClick={onStartClaim}
          >
            Claim this item
          </button>
          <button type="button" className="pill ghost sm" onClick={onDismiss}>
            Not mine
          </button>
          <button type="button" className="pill ghost sm" onClick={onReportAbuse}>
            Report suspicious content
          </button>
        </div>
      </div>
    </article>
  );
}
