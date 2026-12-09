import { useEffect, useRef } from 'react';
import QRCode from 'qrcode';
import type { PickupStatusResponse } from '../types/api';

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

interface PickupPassCardProps {
  pickup: PickupStatusResponse;
  isStaff: boolean;
  nowMs: number;
  checked: boolean;
  errMsg?: string;
  canTestReplay: boolean;
  replayMsg?: string;
  onToggleChecked: (checked: boolean) => void;
  onConfirm: () => void;
  onCancel: () => void;
  onAbuse: () => void;
  onReplayTest: () => void;
}

function ActivePickupDetails({
  pickup: p,
  isStaff,
  mins,
  secs,
  checked,
  errMsg,
  onToggleChecked,
  onConfirm,
  onCancel,
  onAbuse,
}: {
  pickup: PickupStatusResponse;
  isStaff: boolean;
  mins: number;
  secs: string;
  checked: boolean;
  errMsg?: string;
  onToggleChecked: (checked: boolean) => void;
  onConfirm: () => void;
  onCancel: () => void;
  onAbuse: () => void;
}) {
  const sideAlreadyConfirmed = isStaff ? p.staff_confirmed : p.claimant_confirmed;
  const confirmLabel = sideAlreadyConfirmed
    ? 'Your side confirmed'
    : isStaff
      ? 'Confirm handoff (staff)'
      : 'I received it (claimant)';

  return (
    <>
      <div className="pk" style={{ marginTop: 14 }}>
        {p.qr_payload ? (
          <QrCanvas payload={p.qr_payload} label={`Scannable QR pickup token for ${p.id}`} />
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
            Expires in{' '}
            <strong>
              {mins}:{secs}
            </strong>
            . Encodes real single-use token (hashed with HMAC-SHA256 on server).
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
          checked={checked}
          onChange={(e) => onToggleChecked(e.target.checked)}
          disabled={sideAlreadyConfirmed}
        />
        <span>
          {isStaff ? 'I verified the claimant and handed over the item' : 'I have the item in hand'}
        </span>
      </label>

      {errMsg && (
        <p className="err on" role="alert">
          Error: {errMsg}
        </p>
      )}

      <div className="acts2">
        <button
          type="button"
          className="pill solid sm"
          disabled={sideAlreadyConfirmed}
          onClick={onConfirm}
        >
          {confirmLabel}
        </button>
        <button type="button" className="pill ghost sm" onClick={onCancel}>
          Cancel pickup
        </button>
        <button type="button" className="pill danger sm" onClick={onAbuse}>
          Report abuse
        </button>
      </div>

      <p className="note" style={{ marginTop: 12 }}>
        Claimant confirmed: <strong>{p.claimant_confirmed ? 'yes' : 'not yet'}</strong> • Staff
        confirmed: <strong>{p.staff_confirmed ? 'yes' : 'not yet'}</strong>.
      </p>
    </>
  );
}

export function PickupPassCard({
  pickup: p,
  isStaff,
  nowMs,
  checked,
  errMsg,
  canTestReplay,
  replayMsg,
  onToggleChecked,
  onConfirm,
  onCancel,
  onAbuse,
  onReplayTest,
}: PickupPassCardProps) {
  const remainingMs = Math.max(0, new Date(p.expires_at).getTime() - nowMs);
  const mins = Math.floor(remainingMs / 60000);
  const secs = String(Math.floor((remainingMs / 1000) % 60)).padStart(2, '0');

  return (
    <article className="glass card tilt" style={{ marginBottom: 16 }}>
      <p className="mono">
        Pickup {p.id} • Claim {p.claim_id} • {p.found_category} ({p.found_area})
      </p>

      {p.state === 'returned' ? (
        <div style={{ marginTop: 12 }}>
          <h2>Returned</h2>
          <p>
            Both claimant and staff confirmed handoff. The single-use token is retired and cannot
            be replayed.
          </p>
          {isStaff && canTestReplay && (
            <div className="acts2">
              <button type="button" className="pill ghost sm" onClick={onReplayTest}>
                Test token replay rejection
              </button>
            </div>
          )}
          {replayMsg && (
            <p className="note" style={{ marginTop: 8 }} role="status">
              Server response: {replayMsg}
            </p>
          )}
        </div>
      ) : p.state !== 'pickup_arranged' ? (
        <div style={{ marginTop: 12 }}>
          <h2>Pickup {p.state}</h2>
          <p className="note">This pickup token is no longer valid.</p>
        </div>
      ) : (
        <ActivePickupDetails
          pickup={p}
          isStaff={isStaff}
          mins={mins}
          secs={secs}
          checked={checked}
          errMsg={errMsg}
          onToggleChecked={onToggleChecked}
          onConfirm={onConfirm}
          onCancel={onCancel}
          onAbuse={onAbuse}
        />
      )}
    </article>
  );
}
