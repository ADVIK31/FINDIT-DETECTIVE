import { useEffect, useRef, useState } from 'react';
import QRCode from 'qrcode';
import { api, ApiError } from '../api/client';
import type { PickupStatusResponse, Role } from '../types/api';

interface PickupViewProps {
  token: string;
  userRole: Role;
  pickups: PickupStatusResponse[];
  onUpdated: () => void;
  onToast: (msg: string) => void;
}

function QrCanvas({ payload, label }: { payload: string; label: string }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !payload) return;
    QRCode.toCanvas(canvas, payload, {
      width: 180,
      margin: 2,
      color: { dark: '#141010', light: '#fbf0c8' },
    }).catch(() => {
      // Canvas 2D unavailable in headless test DOMs
    });
  }, [payload]);

  return (
    <canvas
      ref={canvasRef}
      className="qr-canvas"
      width={180}
      height={180}
      role="img"
      aria-label={label}
    />
  );
}

export function PickupView({ token, userRole, pickups, onUpdated, onToast }: PickupViewProps) {
  const [checkedMap, setCheckedMap] = useState<Record<string, boolean>>({});
  const [errMap, setErrMap] = useState<Record<string, string>>({});
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [lastRetiredToken, setLastRetiredToken] = useState<Record<string, string>>({});
  const [replayStatus, setReplayStatus] = useState<Record<string, string>>({});

  const isStaff = userRole === 'staff' || userRole === 'admin';

  useEffect(() => {
    document.getElementById('h-pickup')?.focus({ preventScroll: true });
  }, []);

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  async function handleConfirm(p: PickupStatusResponse) {
    if (!checkedMap[p.id]) {
      setErrMap((prev) => ({ ...prev, [p.id]: 'Tick the confirmation box first.' }));
      return;
    }
    setErrMap((prev) => ({ ...prev, [p.id]: '' }));
    if (p.pickup_token) {
      setLastRetiredToken((prev) => ({ ...prev, [p.id]: p.pickup_token! }));
    }
    try {
      const updated = await api.confirmPickup(token, p.id);
      onToast(
        updated.state === 'returned'
          ? 'Both sides confirmed. Item marked Returned and token retired.'
          : 'Confirmation saved. Waiting for the other party.',
      );
      onUpdated();
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Unable to confirm pickup.');
    }
  }

  async function handleCancel(pickupId: string) {
    try {
      await api.cancelPickup(token, pickupId);
      onToast('Pickup cancelled and token invalidated.');
      onUpdated();
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Unable to cancel pickup.');
    }
  }

  async function handleAbuse(pickupId: string) {
    try {
      await api.reportAbuse(token, {
        target_type: 'pickup',
        target_id: pickupId,
        reason: 'Pickup handoff flagged by participant for staff review.',
      });
      onToast('Abuse report logged for staff review.');
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Unable to file abuse report.');
    }
  }

  async function handleReplayTest(pickupId: string) {
    const tok = lastRetiredToken[pickupId];
    if (!tok) return;
    try {
      await api.redeemPickup(token, pickupId, tok);
      setReplayStatus((prev) => ({ ...prev, [pickupId]: 'Unexpectedly accepted' }));
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status}: ${err.message}` : 'Rejected';
      setReplayStatus((prev) => ({ ...prev, [pickupId]: msg }));
      onToast(msg);
    }
  }

  return (
    <section aria-labelledby="h-pickup">
      <p className="mono">Handoff</p>
      <h1 className="page-h" id="h-pickup" tabIndex={-1}>
        Collect it at the desk
      </h1>

      {pickups.length === 0 ? (
        <div className="glass card empty">
          No active pickups yet. A single-use scannable QR code appears here once staff approve your
          claim.
        </div>
      ) : (
        pickups.map((p) => {
          const remainingMs = Math.max(0, new Date(p.expires_at).getTime() - nowMs);
          const mins = Math.floor(remainingMs / 60000);
          const secs = String(Math.floor((remainingMs / 1000) % 60)).padStart(2, '0');
          const sideAlreadyConfirmed = isStaff ? p.staff_confirmed : p.claimant_confirmed;

          return (
            <article key={p.id} className="glass card tilt" style={{ marginBottom: 16 }}>
              <p className="mono">
                Pickup {p.id} • Claim {p.claim_id} • {p.found_category} ({p.found_area})
              </p>

              {p.state === 'returned' ? (
                <div style={{ marginTop: 12 }}>
                  <h2>Returned</h2>
                  <p>
                    Both claimant and staff confirmed handoff. The single-use token is retired and
                    cannot be replayed.
                  </p>
                  {isStaff && lastRetiredToken[p.id] && (
                    <div className="acts2">
                      <button
                        type="button"
                        className="pill ghost sm"
                        onClick={() => handleReplayTest(p.id)}
                      >
                        Test token replay rejection
                      </button>
                    </div>
                  )}
                  {replayStatus[p.id] && (
                    <p className="note" style={{ marginTop: 8 }} role="status">
                      Server response: {replayStatus[p.id]}
                    </p>
                  )}
                </div>
              ) : p.state !== 'pickup_arranged' ? (
                <div style={{ marginTop: 12 }}>
                  <h2>Pickup {p.state}</h2>
                  <p className="note">This pickup token is no longer valid.</p>
                </div>
              ) : (
                <>
                  <div className="pk" style={{ marginTop: 14 }}>
                    {p.qr_payload ? (
                      <QrCanvas
                        payload={p.qr_payload}
                        label={`Scannable QR pickup token for ${p.id}`}
                      />
                    ) : (
                      <div
                        className="glass card"
                        style={{ width: 180, height: 180, display: 'grid', placeItems: 'center' }}
                      >
                        <p className="note" style={{ textAlign: 'center' }}>
                          Claimant holds the sealed QR code. Scan or enter token in Staff queue.
                        </p>
                      </div>
                    )}

                    <div style={{ flex: 1, minWidth: 220 }}>
                      <p className="mono">Single-use pickup token</p>
                      <p className="code">{p.pickup_token ?? 'Sealed to claimant only'}</p>
                      <p>
                        Expires in <strong>{mins}:{secs}</strong>. Encodes real single-use token
                        (hashed with HMAC-SHA256 on server).
                      </p>
                      {p.exact_location_note && (
                        <p className="note">
                          <strong>Approved handoff spot:</strong> {p.exact_location_note}
                        </p>
                      )}
                    </div>
                  </div>

                  <label className="lbl">
                    <input
                      type="checkbox"
                      checked={Boolean(checkedMap[p.id])}
                      onChange={(e) =>
                        setCheckedMap((prev) => ({ ...prev, [p.id]: e.target.checked }))
                      }
                      disabled={sideAlreadyConfirmed}
                    />
                    <span>
                      {isStaff
                        ? 'I verified the claimant and handed over the item'
                        : 'I have the item in hand'}
                    </span>
                  </label>

                  {errMap[p.id] && (
                    <p className="err on" role="alert">
                      Error: {errMap[p.id]}
                    </p>
                  )}

                  <div className="acts2">
                    <button
                      type="button"
                      className="pill solid sm"
                      disabled={sideAlreadyConfirmed}
                      onClick={() => handleConfirm(p)}
                    >
                      {sideAlreadyConfirmed
                        ? 'Your side confirmed'
                        : isStaff
                          ? 'Confirm handoff (staff)'
                          : 'I received it (claimant)'}
                    </button>
                    <button
                      type="button"
                      className="pill ghost sm"
                      onClick={() => handleCancel(p.id)}
                    >
                      Cancel pickup
                    </button>
                    <button
                      type="button"
                      className="pill danger sm"
                      onClick={() => handleAbuse(p.id)}
                    >
                      Report abuse
                    </button>
                  </div>

                  <p className="note" style={{ marginTop: 12 }}>
                    Claimant confirmed: <strong>{p.claimant_confirmed ? 'yes' : 'not yet'}</strong>{' '}
                    • Staff confirmed: <strong>{p.staff_confirmed ? 'yes' : 'not yet'}</strong>.
                  </p>
                </>
              )}
            </article>
          );
        })
      )}
    </section>
  );
}
