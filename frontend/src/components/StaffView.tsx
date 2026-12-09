import { useEffect, useState, type FormEvent } from 'react';
import { api, ApiError } from '../api/client';
import type { AbuseReportResponse, Role, StaffClaimSummary } from '../types/api';

interface StaffViewProps {
  token: string;
  userRole: Role;
  claims: StaffClaimSummary[];
  abuseQueue: AbuseReportResponse[];
  onRefresh: () => void;
  onToast: (msg: string) => void;
}

export function StaffView({
  token,
  userRole,
  claims,
  abuseQueue,
  onRefresh,
  onToast,
}: StaffViewProps) {
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [revealExact, setRevealExact] = useState<Record<string, boolean>>({});
  const [photoUrls, setPhotoUrls] = useState<Record<string, string>>({});
  const [pickupIdInput, setPickupIdInput] = useState('');
  const [pickupTokenInput, setPickupTokenInput] = useState('');
  const [redeemMsg, setRedeemMsg] = useState('');
  const [redeemErr, setRedeemErr] = useState('');

  useEffect(() => {
    document.getElementById('h-staff')?.focus({ preventScroll: true });
  }, []);

  async function handleLoadPhoto(reportId: string) {
    if (photoUrls[reportId]) return;
    const url = await api.fetchAuthorizedPhotoBlobUrl(token, reportId, false);
    if (url) {
      setPhotoUrls((prev) => ({ ...prev, [reportId]: url }));
    } else {
      onToast('No private photo stored on this report.');
    }
  }

  async function handleDecision(claimId: string, decision: 'approve' | 'dispute' | 'reject') {
    try {
      await api.decideClaim(token, claimId, {
        decision,
        note: notes[claimId] || '',
        reveal_exact_location: Boolean(revealExact[claimId]),
      });
      onToast(
        decision === 'approve'
          ? 'Claim approved. Single-use pickup token issued to claimant.'
          : `Claim marked ${decision}. Item remains secured.`,
      );
      onRefresh();
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Unable to save decision.');
    }
  }

  async function handleResolveAbuse(abuseId: string, status: 'resolved' | 'dismissed') {
    try {
      await api.resolveAbuse(token, abuseId, status);
      onToast(`Abuse report ${abuseId} marked ${status}.`);
      onRefresh();
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Unable to update abuse report.');
    }
  }

  async function handleDeskRedeem(e: FormEvent) {
    e.preventDefault();
    setRedeemErr('');
    setRedeemMsg('');
    if (!pickupIdInput.trim() || !pickupTokenInput.trim()) {
      setRedeemErr('Enter both Pickup ID and presented single-use token.');
      return;
    }
    try {
      const res = await api.redeemPickup(token, pickupIdInput.trim(), pickupTokenInput.trim());
      setRedeemMsg(res.message);
      setPickupTokenInput('');
      onToast(res.message);
      onRefresh();
    } catch (err) {
      setRedeemErr(err instanceof ApiError ? err.message : 'Token verification failed.');
    }
  }

  async function handleRetentionSweep() {
    try {
      const res = await api.runRetentionSweep(token);
      onToast(`Retention sweep completed: ${res.purged_reports} old closed report(s) purged.`);
      onRefresh();
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Retention sweep failed.');
    }
  }

  return (
    <section aria-labelledby="h-staff">
      <p className="mono">Staff only</p>
      <h1 className="page-h" id="h-staff" tabIndex={-1}>
        Claims waiting for review
      </h1>

      <p className="note" style={{ marginBottom: 14 }}>
        AI never judges ownership or authorizes release. Approve only after reviewing server-side
        verification consistency, item descriptions, and campus records.
      </p>

      {claims.length === 0 ? (
        <div className="glass card empty" style={{ marginBottom: 16 }}>
          No claims in the staff queue yet.
        </div>
      ) : (
        claims.map((c) => (
          <article key={c.id} className="glass card tilt" style={{ marginBottom: 16 }}>
            <h2 style={{ margin: '0 0 8px' }}>
              Claim {c.id} on {c.found_report_id}: {c.found_category} ({c.found_area})
            </h2>
            <div className="chips">
              <span className={`chip ${c.verification_band === 'consistent' ? 'ok' : 'no'}`}>
                {c.matched_answer_count} of {c.total_questions} private answers matched (
                {c.verification_band})
              </span>
              <span className="chip ok">Similarity lead: {c.similarity_score}/100</span>
              <span className="chip ok">Attempts used: {c.attempts_used}</span>
              <span className="chip no">State: {c.state}</span>
            </div>

            {(c.lost_description || c.found_description) && (
              <div className="two" style={{ marginTop: 10 }}>
                <div>
                  <p className="mono">Lost report ({c.lost_report_id})</p>
                  <p className="note">{c.lost_description || '—'}</p>
                  {c.lost_color && <p className="note">Colour: {c.lost_color}</p>}
                  {c.lost_has_photo && (
                    <div style={{ marginTop: 8 }}>
                      {photoUrls[c.lost_report_id] ? (
                        <img
                          src={photoUrls[c.lost_report_id]}
                          alt={`Lost item ${c.lost_report_id}`}
                          style={{ maxWidth: 180, borderRadius: 12, border: '1px solid var(--ls)' }}
                        />
                      ) : (
                        <button
                          type="button"
                          className="pill ghost sm"
                          onClick={() => handleLoadPhoto(c.lost_report_id)}
                        >
                          View lost photo
                        </button>
                      )}
                    </div>
                  )}
                </div>
                <div>
                  <p className="mono">Found report ({c.found_report_id})</p>
                  <p className="note">{c.found_description || '—'}</p>
                  {c.found_color && <p className="note">Colour: {c.found_color}</p>}
                  {c.found_has_photo && (
                    <div style={{ marginTop: 8 }}>
                      {photoUrls[c.found_report_id] ? (
                        <img
                          src={photoUrls[c.found_report_id]}
                          alt={`Found item ${c.found_report_id}`}
                          style={{ maxWidth: 180, borderRadius: 12, border: '1px solid var(--ls)' }}
                        />
                      ) : (
                        <button
                          type="button"
                          className="pill ghost sm"
                          onClick={() => handleLoadPhoto(c.found_report_id)}
                        >
                          View found photo
                        </button>
                      )}
                    </div>
                  )}
                </div>
              </div>
            )}

            {c.state === 'claim_review' || c.state === 'disputed' ? (
              <>
                <div style={{ marginTop: 10 }}>
                  <label htmlFor={`note-${c.id}`}>Staff review note</label>
                  <input
                    id={`note-${c.id}`}
                    type="text"
                    value={notes[c.id] ?? ''}
                    onChange={(e) => setNotes((prev) => ({ ...prev, [c.id]: e.target.value }))}
                    placeholder="Optional audit note (visible to staff)"
                  />
                </div>

                <label className="lbl">
                  <input
                    type="checkbox"
                    checked={Boolean(revealExact[c.id])}
                    onChange={(e) =>
                      setRevealExact((prev) => ({ ...prev, [c.id]: e.target.checked }))
                    }
                  />
                  <span>Reveal exact handoff location note to claimant upon approval</span>
                </label>

                <div className="acts2">
                  <button
                    type="button"
                    className="pill solid sm"
                    onClick={() => handleDecision(c.id, 'approve')}
                  >
                    Approve handoff
                  </button>
                  <button
                    type="button"
                    className="pill ghost sm"
                    onClick={() => handleDecision(c.id, 'dispute')}
                  >
                    Mark disputed
                  </button>
                  <button
                    type="button"
                    className="pill danger sm"
                    onClick={() => handleDecision(c.id, 'reject')}
                  >
                    Reject claim
                  </button>
                </div>
              </>
            ) : (
              <p className="note" style={{ marginTop: 8 }}>
                Decision recorded ({c.state}).
              </p>
            )}
          </article>
        ))
      )}

      <div className="two">
        <div className="glass card tilt">
          <h2>Desk token verification</h2>
          <p className="note">
            Verify and atomically retire the claimant’s single-use pickup token at handoff.
          </p>
          <form onSubmit={handleDeskRedeem} style={{ display: 'grid', gap: 12, marginTop: 12 }}>
            <div>
              <label htmlFor="desk-pk-id">Pickup ID</label>
              <input
                id="desk-pk-id"
                type="text"
                placeholder="PK-..."
                value={pickupIdInput}
                onChange={(e) => setPickupIdInput(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="desk-pk-tok">Presented token</label>
              <input
                id="desk-pk-tok"
                type="text"
                placeholder="FD-..."
                value={pickupTokenInput}
                onChange={(e) => setPickupTokenInput(e.target.value)}
              />
            </div>
            {redeemErr && (
              <p className="err on" role="alert">
                Error: {redeemErr}
              </p>
            )}
            {redeemMsg && (
              <p className="note" style={{ color: 'var(--ok)' }} role="status">
                {redeemMsg}
              </p>
            )}
            <button type="submit" className="pill solid sm">
              Verify &amp; redeem token
            </button>
          </form>
        </div>

        <div className="glass card tilt">
          <h2>Abuse &amp; retention queue</h2>
          <ol className="tl" style={{ marginBottom: 14 }}>
            {abuseQueue.length ? (
              abuseQueue.map((a) => (
                <li key={a.id}>
                  <div>
                    [{a.target_type} {a.target_id}] {a.reason} (<strong>{a.status}</strong>)
                  </div>
                  {a.status === 'open' && (
                    <div className="acts2" style={{ marginTop: 6 }}>
                      <button
                        type="button"
                        className="pill solid sm"
                        onClick={() => handleResolveAbuse(a.id, 'resolved')}
                      >
                        Resolve
                      </button>
                      <button
                        type="button"
                        className="pill ghost sm"
                        onClick={() => handleResolveAbuse(a.id, 'dismissed')}
                      >
                        Dismiss
                      </button>
                    </div>
                  )}
                </li>
              ))
            ) : (
              <li>No abuse reports filed.</li>
            )}
          </ol>

          {userRole === 'admin' && (
            <button type="button" className="pill ghost sm" onClick={handleRetentionSweep}>
              Run retention sweep (Admin)
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
