import { useEffect, useState } from 'react';
import { api, ApiError } from '../api/client';
import type { PickupStatusResponse, Role } from '../types/api';
import { PickupPassCard } from './PickupPassCard';

interface PickupViewProps {
  token: string;
  userRole: Role;
  pickups: PickupStatusResponse[];
  onUpdated: () => void;
  onToast: (msg: string) => void;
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
        pickups.map((p) => (
          <PickupPassCard
            key={p.id}
            pickup={p}
            isStaff={isStaff}
            nowMs={nowMs}
            checked={Boolean(checkedMap[p.id])}
            errMsg={errMap[p.id]}
            canTestReplay={Boolean(lastRetiredToken[p.id])}
            replayMsg={replayStatus[p.id]}
            onToggleChecked={(val) => setCheckedMap((prev) => ({ ...prev, [p.id]: val }))}
            onConfirm={() => handleConfirm(p)}
            onCancel={() => handleCancel(p.id)}
            onAbuse={() => handleAbuse(p.id)}
            onReplayTest={() => handleReplayTest(p.id)}
          />
        ))
      )}
    </section>
  );
}
