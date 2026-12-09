import { lazy, Suspense, useEffect, useState } from 'react';
import { api } from './api/client';
import { useWorkspaceSession } from './api/useWorkspaceSession';
import { Backdrop3D } from './components/Backdrop3D';
import { ClaimDialog } from './components/ClaimDialog';
import { LoginScreen } from './components/LoginScreen';
import { NavHeader, type AppView } from './components/NavHeader';
import { OverviewView } from './components/OverviewView';
import type { SessionResponse } from './types/api';

const ReportView = lazy(() =>
  import('./components/ReportView').then((m) => ({ default: m.ReportView })),
);
const MatchesView = lazy(() =>
  import('./components/MatchesView').then((m) => ({ default: m.MatchesView })),
);
const PickupView = lazy(() =>
  import('./components/PickupView').then((m) => ({ default: m.PickupView })),
);
const StaffView = lazy(() =>
  import('./components/StaffView').then((m) => ({ default: m.StaffView })),
);

const STATE_PROGRESS: Record<string, number> = {
  reported: 0.2,
  possible_match: 0.4,
  claim_review: 0.6,
  pickup_arranged: 0.8,
  returned: 1.0,
};

function triggerDive() {
  (window as unknown as { __finditDive?: () => void }).__finditDive?.();
}

function WorkspaceViewRouter({
  activeView,
  ws,
  onNavigate,
  onAfterConfirm,
}: {
  activeView: AppView;
  ws: ReturnType<typeof useWorkspaceSession>;
  onNavigate: (v: AppView) => void;
  onAfterConfirm: () => void;
}) {
  const user = ws.user!;
  const token = ws.token!;
  const isStaff = user.role === 'staff' || user.role === 'admin';
  const bestScore = ws.matchData?.candidates[0]?.score ?? 0;

  if (activeView === 'overview') {
    return (
      <OverviewView
        userRole={user.role}
        overview={ws.overview}
        reports={ws.reports}
        selectedReport={ws.selectedReport}
        bestScore={bestScore}
        onSelectReport={ws.selectReport}
        onNavigate={onNavigate}
        onMarkNotificationRead={(id) => {
          api.markNotificationRead(token, id).then(() => ws.refreshAll(token, user));
        }}
      />
    );
  }
  if (activeView === 'report') {
    return (
      <Suspense fallback={<div className="glass card empty">Loading report form…</div>}>
        <ReportView
          token={token}
          onReportCreated={(rep) => {
            ws.setSelectedReportId(rep.id);
            ws.refreshAll(token, user, rep.id).catch(() => undefined);
          }}
          onAttributesConfirmed={(rep) => {
            ws.setSelectedReportId(rep.id);
            ws.refreshAll(token, user, rep.id).then(onAfterConfirm).catch(onAfterConfirm);
          }}
          onToast={ws.showToast}
        />
      </Suspense>
    );
  }
  if (activeView === 'matches') {
    return (
      <Suspense fallback={<div className="glass card empty">Loading match leads…</div>}>
        <MatchesView
          token={token}
          lostReport={ws.selectedReport?.report_type === 'Lost' ? ws.selectedReport : null}
          matchData={ws.matchData}
          onStartClaim={(cand) => ws.setClaimTarget(cand)}
          onRefreshMatches={() => ws.refreshAll(token, user)}
          onToast={ws.showToast}
        />
      </Suspense>
    );
  }
  if (activeView === 'pickup') {
    return (
      <Suspense fallback={<div className="glass card empty">Loading pickup pass…</div>}>
        <PickupView
          token={token}
          userRole={user.role}
          pickups={ws.pickups}
          onUpdated={() => ws.refreshAll(token, user)}
          onToast={ws.showToast}
        />
      </Suspense>
    );
  }
  if (activeView === 'staff' && isStaff) {
    return (
      <Suspense fallback={<div className="glass card empty">Loading staff queue…</div>}>
        <StaffView
          token={token}
          userRole={user.role}
          claims={ws.staffClaims}
          abuseQueue={ws.abuseQueue}
          onRefresh={() => ws.refreshAll(token, user)}
          onToast={ws.showToast}
        />
      </Suspense>
    );
  }
  return null;
}

export function App() {
  const ws = useWorkspaceSession();
  const [activeView, setActiveView] = useState<AppView>('overview');

  function handleSignedIn(session: SessionResponse) {
    ws.applySession(session);
    setActiveView('overview');
    window.scrollTo?.({ top: 0, left: 0, behavior: 'auto' });
    triggerDive();
  }

  async function handleSignOut() {
    await ws.clearSession();
    setActiveView('overview');
  }

  function handleNavigate(view: AppView) {
    if (view === 'staff' && ws.user?.role !== 'staff' && ws.user?.role !== 'admin') {
      setActiveView('overview');
      return;
    }
    setActiveView(view);
    window.scrollTo?.({ top: 0, left: 0, behavior: 'auto' });
    triggerDive();
    if (ws.token && ws.user) {
      ws.refreshAll(ws.token, ws.user).catch(() => undefined);
    }
  }

  useEffect(() => {
    if (!ws.user) return;
    window.scrollTo?.({ top: 0, left: 0, behavior: 'auto' });
    document.getElementById(`h-${activeView}`)?.focus({ preventScroll: true });
  }, [activeView, ws.user]);

  const unreadCount = ws.overview?.notifications.filter((n) => !n.read).length ?? 0;
  const progressFraction = ws.selectedReport ? (STATE_PROGRESS[ws.selectedReport.state] ?? 0.2) : 0.1;

  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <Backdrop3D dimmed={Boolean(ws.user)} />

      <div className="sr" role="status" aria-live="polite">
        {ws.liveMessage}
      </div>

      {!ws.user || !ws.token ? (
        <main id="main" className="login-main" tabIndex={-1}>
          <LoginScreen onSignedIn={handleSignedIn} />
        </main>
      ) : (
        <div className="app-shell">
          <div className="rail" aria-hidden="true">
            <i />
          </div>
          <NavHeader
            user={ws.user}
            activeView={activeView}
            progressFraction={progressFraction}
            unreadNotifications={unreadCount}
            onNavigate={handleNavigate}
            onSignOut={handleSignOut}
          />

          <main id="main" tabIndex={-1}>
            <div key={activeView} className="view on">
              <WorkspaceViewRouter
                activeView={activeView}
                ws={ws}
                onNavigate={handleNavigate}
                onAfterConfirm={() => setActiveView('matches')}
              />
            </div>
          </main>

          <ClaimDialog
            token={ws.token}
            appEnv={ws.appEnv}
            candidate={ws.claimTarget}
            attemptsRemaining={ws.overview?.claim_attempts_remaining ?? 3}
            onClose={() => ws.setClaimTarget(null)}
            onClaimSubmitted={() => {
              ws.setClaimTarget(null);
              ws.showToast('Claim sent to staff review. Staff make the final call.');
              ws.refreshAll(ws.token!, ws.user!).then(() => setActiveView('overview'));
            }}
          />
        </div>
      )}

      {ws.toast && (
        <div className="toast" role="status">
          {ws.toast}
        </div>
      )}
    </>
  );
}

export default App;
