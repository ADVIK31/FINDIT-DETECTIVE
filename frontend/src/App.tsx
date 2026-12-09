import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import { api } from './api/client';
import { signOutFirebase } from './api/firebaseAuth';
import { Backdrop3D } from './components/Backdrop3D';
import { ClaimDialog } from './components/ClaimDialog';
import { LoginScreen } from './components/LoginScreen';
import { NavHeader, type AppView } from './components/NavHeader';
import { OverviewView } from './components/OverviewView';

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
import type {
  AbuseReportResponse,
  AuthenticatedUser,
  MatchCandidate,
  MatchListResponse,
  OverviewResponse,
  PickupStatusResponse,
  ReportOwnerView,
  SessionResponse,
  StaffClaimSummary,
} from './types/api';

const STATE_PROGRESS: Record<string, number> = {
  reported: 0.2,
  possible_match: 0.4,
  claim_review: 0.6,
  pickup_arranged: 0.8,
  returned: 1.0,
};

export function App() {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<AuthenticatedUser | null>(null);
  const [appEnv, setAppEnv] = useState<'demo' | 'production'>('demo');
  const [activeView, setActiveView] = useState<AppView>('overview');

  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [reports, setReports] = useState<ReportOwnerView[]>([]);
  const [selectedReportId, setSelectedReportId] = useState<string | null>(null);
  const [matchData, setMatchData] = useState<MatchListResponse | null>(null);
  const [pickups, setPickups] = useState<PickupStatusResponse[]>([]);
  const [staffClaims, setStaffClaims] = useState<StaffClaimSummary[]>([]);
  const [abuseQueue, setAbuseQueue] = useState<AbuseReportResponse[]>([]);
  const [claimTarget, setClaimTarget] = useState<MatchCandidate | null>(null);

  const [toast, setToast] = useState('');
  const [liveMessage, setLiveMessage] = useState('');

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    setLiveMessage(msg);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(''), 3800);
    return () => window.clearTimeout(t);
  }, [toast]);

  const selectedReport = useMemo(
    () => reports.find((r) => r.id === selectedReportId) ?? reports.find((r) => r.report_type === 'Lost') ?? reports[0] ?? null,
    [reports, selectedReportId],
  );

  const refreshAll = useCallback(
    async (authToken: string, currentUser: AuthenticatedUser, preferredReportId?: string) => {
      const [repList, pk] = await Promise.all([
        api.listReports(authToken),
        api.listPickups(authToken),
      ]);
      setReports(repList.items);
      setPickups(pk);

      const targetLost =
        repList.items.find((r) => r.id === (preferredReportId ?? selectedReportId) && r.report_type === 'Lost') ??
        repList.items.find((r) => r.report_type === 'Lost') ??
        null;

      const ov = await api.getOverview(authToken);
      setOverview(ov);

      if (targetLost) {
        setSelectedReportId(targetLost.id);
        try {
          const m = await api.getMatches(authToken, targetLost.id);
          setMatchData(m);
        } catch {
          setMatchData(null);
        }
      } else {
        setMatchData(null);
      }

      if (currentUser.role === 'staff' || currentUser.role === 'admin') {
        const [stClaims, abq] = await Promise.all([
          api.listStaffClaims(authToken),
          api.listAbuseQueue(authToken),
        ]);
        setStaffClaims(stClaims);
        setAbuseQueue(abq);
      }
    },
    [selectedReportId],
  );

  useEffect(() => {
    if (token && user) {
      refreshAll(token, user).catch(() => {
        showToast('Unable to refresh workspace data.');
      });
    }
  }, [token, user]); // eslint-disable-line react-hooks/exhaustive-deps

  function triggerDive() {
    (window as unknown as { __finditDive?: () => void }).__finditDive?.();
  }

  function handleSignedIn(session: SessionResponse) {
    setToken(session.access_token);
    setUser(session.user);
    setAppEnv(session.app_env);
    setActiveView('overview');
    window.scrollTo?.({ top: 0, left: 0, behavior: 'auto' });
    triggerDive();
    showToast(`Signed in as ${session.user.display_name}`);
  }

  async function handleSignOut() {
    await signOutFirebase();
    setToken(null);
    setUser(null);
    setOverview(null);
    setReports([]);
    setMatchData(null);
    setPickups([]);
    setStaffClaims([]);
    setAbuseQueue([]);
    setSelectedReportId(null);
    setClaimTarget(null);
    setActiveView('overview');
  }

  function handleNavigate(view: AppView) {
    if (view === 'staff' && user?.role !== 'staff' && user?.role !== 'admin') {
      setActiveView('overview');
      return;
    }
    setActiveView(view);
    window.scrollTo?.({ top: 0, left: 0, behavior: 'auto' });
    triggerDive();
    if (token && user) {
      refreshAll(token, user).catch(() => undefined);
    }
  }

  useEffect(() => {
    if (!user) return;
    window.scrollTo?.({ top: 0, left: 0, behavior: 'auto' });
    const heading = document.getElementById(`h-${activeView}`);
    if (heading) {
      heading.focus({ preventScroll: true });
    }
  }, [activeView, user]);

  const unreadCount = overview?.notifications.filter((n) => !n.read).length ?? 0;
  const bestScore = matchData?.candidates[0]?.score ?? 0;
  const progressFraction = selectedReport ? (STATE_PROGRESS[selectedReport.state] ?? 0.2) : 0.1;

  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <Backdrop3D dimmed={Boolean(user)} />

      <div className="sr" role="status" aria-live="polite">
        {liveMessage}
      </div>

      {!user || !token ? (
        <main id="main" className="login-main" tabIndex={-1}>
          <LoginScreen onSignedIn={handleSignedIn} />
        </main>
      ) : (
        <div className="app-shell">
          <div className="rail" aria-hidden="true">
            <i />
          </div>
          <NavHeader
            user={user}
            activeView={activeView}
            progressFraction={progressFraction}
            unreadNotifications={unreadCount}
            onNavigate={handleNavigate}
            onSignOut={handleSignOut}
          />

          <main id="main" tabIndex={-1}>
            <div key={activeView} className="view on">
              {activeView === 'overview' && (
              <OverviewView
                userRole={user.role}
                overview={overview}
                reports={reports}
                selectedReport={selectedReport}
                bestScore={bestScore}
                onSelectReport={(id) => {
                  setSelectedReportId(id);
                  const chosen = reports.find((r) => r.id === id);
                  if (token && chosen?.report_type === 'Lost') {
                    api
                      .getMatches(token, id)
                      .then(setMatchData)
                      .catch(() => setMatchData(null));
                  } else {
                    setMatchData(null);
                  }
                }}
                onNavigate={handleNavigate}
                onMarkNotificationRead={(id) => {
                  api.markNotificationRead(token, id).then(() => refreshAll(token, user));
                }}
              />
            )}

            {activeView === 'report' && (
              <Suspense fallback={<div className="glass card empty">Loading report form…</div>}>
                <ReportView
                  token={token}
                  onReportCreated={(rep) => {
                    setSelectedReportId(rep.id);
                    refreshAll(token, user, rep.id).catch(() => undefined);
                  }}
                  onAttributesConfirmed={(rep) => {
                    setSelectedReportId(rep.id);
                    refreshAll(token, user, rep.id)
                      .then(() => setActiveView('matches'))
                      .catch(() => setActiveView('matches'));
                  }}
                  onToast={showToast}
                />
              </Suspense>
            )}

            {activeView === 'matches' && (
              <Suspense fallback={<div className="glass card empty">Loading match leads…</div>}>
                <MatchesView
                  token={token}
                  lostReport={selectedReport?.report_type === 'Lost' ? selectedReport : null}
                  matchData={matchData}
                  onStartClaim={(cand) => setClaimTarget(cand)}
                  onRefreshMatches={() => refreshAll(token, user)}
                  onToast={showToast}
                />
              </Suspense>
            )}

            {activeView === 'pickup' && (
              <Suspense fallback={<div className="glass card empty">Loading pickup pass…</div>}>
                <PickupView
                  token={token}
                  userRole={user.role}
                  pickups={pickups}
                  onUpdated={() => refreshAll(token, user)}
                  onToast={showToast}
                />
              </Suspense>
            )}

              {activeView === 'staff' && (user.role === 'staff' || user.role === 'admin') && (
                <Suspense fallback={<div className="glass card empty">Loading staff queue…</div>}>
                  <StaffView
                    token={token}
                    userRole={user.role}
                    claims={staffClaims}
                    abuseQueue={abuseQueue}
                    onRefresh={() => refreshAll(token, user)}
                    onToast={showToast}
                  />
                </Suspense>
              )}
            </div>
          </main>

          <ClaimDialog
            token={token}
            appEnv={appEnv}
            candidate={claimTarget}
            attemptsRemaining={overview?.claim_attempts_remaining ?? 3}
            onClose={() => setClaimTarget(null)}
            onClaimSubmitted={() => {
              setClaimTarget(null);
              showToast('Claim sent to staff review. Staff make the final call.');
              refreshAll(token, user).then(() => setActiveView('overview'));
            }}
          />
        </div>
      )}

      {toast && (
        <div className="toast" role="status">
          {toast}
        </div>
      )}
    </>
  );
}

export default App;
