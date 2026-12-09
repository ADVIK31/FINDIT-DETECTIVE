import { useEffect, useState, type FormEvent } from 'react';
import { api, ApiError } from '../api/client';
import type { AbuseReportResponse, Role, StaffClaimSummary } from '../types/api';
import { StaffClaimCard } from './StaffClaimCard';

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
    if (url) setPhotoUrls((prev) => ({ ...prev, [reportId]: url }));
    else onToast('No private photo stored on this report.');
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
          <StaffClaimCard
            key={c.id}
            claim={c}
            noteValue={notes[c.id] ?? ''}
            revealExact={Boolean(revealExact[c.id])}
            photoUrls={photoUrls}
            onLoadPhoto={handleLoadPhoto}
            onChangeNote={(val) => setNotes((prev) => ({ ...prev, [c.id]: val }))}
            onToggleRevealExact={(val) => setRevealExact((prev) => ({ ...prev, [c.id]: val }))}
            onDecision={(d) => handleDecision(c.id, d)}
          />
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
