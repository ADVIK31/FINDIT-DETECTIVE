import { useEffect, useState } from 'react';
import { api, ApiError } from '../api/client';
import type { MatchCandidate, MatchListResponse, ReportOwnerView } from '../types/api';
import { MatchCard } from './MatchCard';

interface MatchesViewProps {
  token: string;
  lostReport: ReportOwnerView | null;
  matchData: MatchListResponse | null;
  onStartClaim: (candidate: MatchCandidate) => void;
  onRefreshMatches: () => void;
  onToast: (msg: string) => void;
}

export function MatchesView({
  token,
  lostReport,
  matchData,
  onStartClaim,
  onRefreshMatches,
  onToast,
}: MatchesViewProps) {
  const [abuseTarget, setAbuseTarget] = useState<string | null>(null);
  const [abuseReason, setAbuseReason] = useState('');
  const [abuseErr, setAbuseErr] = useState('');

  useEffect(() => {
    document.getElementById('h-matches')?.focus({ preventScroll: true });
  }, []);

  async function handleDismiss(foundId: string) {
    if (!lostReport) return;
    try {
      await api.dismissMatch(token, lostReport.id, foundId);
      onToast('Match dismissed as not yours.');
      onRefreshMatches();
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Unable to dismiss match.');
    }
  }

  async function handleAbuseSubmit(e: React.FormEvent) {
    e.preventDefault();
    setAbuseErr('');
    if (!abuseTarget || abuseReason.trim().length < 8) {
      setAbuseErr('Describe the suspicious issue in at least 8 characters.');
      return;
    }
    try {
      await api.reportAbuse(token, {
        target_type: 'match',
        target_id: abuseTarget,
        reason: abuseReason.trim(),
      });
      setAbuseTarget(null);
      setAbuseReason('');
      onToast('Abuse report filed for staff review.');
    } catch (err) {
      setAbuseErr(err instanceof ApiError ? err.message : 'Failed to file abuse report.');
    }
  }

  const claimDisabled =
    !lostReport || (lostReport.state !== 'reported' && lostReport.state !== 'possible_match');

  return (
    <section aria-labelledby="h-matches">
      <p className="mono">Possible matches</p>
      <h1 className="page-h" id="h-matches" tabIndex={-1}>
        Leads worth checking
      </h1>

      {!lostReport ? (
        <div className="glass card empty">
          No active Lost report selected. Submit a Lost report first to view bounded match leads.
        </div>
      ) : !matchData || matchData.candidates.length === 0 ? (
        <div className="glass card empty">
          No candidates matched in your category ({lostReport.category}) and time window.
        </div>
      ) : (
        <>
          <p className="note" style={{ marginBottom: 14 }}>
            Searched <strong>{matchData.searched_pool_size}</strong> found reports, bounded to{' '}
            <strong>{matchData.bounded_candidate_count}</strong> indexed candidates in{' '}
            <strong>{matchData.search_latency_ms} ms</strong>. A similarity score is only a lead
            for human verification — never proof of ownership.
          </p>

          {matchData.candidates.map((cand) => (
            <MatchCard
              key={cand.id}
              candidate={cand}
              claimDisabled={claimDisabled}
              onStartClaim={() => onStartClaim(cand)}
              onDismiss={() => handleDismiss(cand.found_report_id)}
              onReportAbuse={() => {
                setAbuseTarget(cand.found_report_id);
                setAbuseErr('');
              }}
            />
          ))}
        </>
      )}

      {abuseTarget && (
        <div className="glass card" style={{ marginTop: 16 }} role="region" aria-label="Abuse report">
          <h3>Report suspicious content ({abuseTarget})</h3>
          <form onSubmit={handleAbuseSubmit} style={{ display: 'grid', gap: 12 }}>
            <div>
              <label htmlFor="abuse-reason">Why are you flagging this?</label>
              <textarea
                id="abuse-reason"
                value={abuseReason}
                onChange={(e) => setAbuseReason(e.target.value)}
                placeholder="Describe spam, harassment, or suspicious details..."
              />
            </div>
            {abuseErr && (
              <p className="err on" role="alert">
                Error: {abuseErr}
              </p>
            )}
            <div className="acts2">
              <button type="submit" className="pill solid sm">
                Submit flag
              </button>
              <button
                type="button"
                className="pill ghost sm"
                onClick={() => setAbuseTarget(null)}
              >
                Cancel
              </button>
            </div>
          </form>
        </div>
      )}
    </section>
  );
}
