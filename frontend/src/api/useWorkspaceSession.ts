import { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from './client';
import { signOutFirebase } from './firebaseAuth';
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
} from '../types/api';

export function useWorkspaceSession() {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<AuthenticatedUser | null>(null);
  const [appEnv, setAppEnv] = useState<'demo' | 'production'>('demo');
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
    () =>
      reports.find((r) => r.id === selectedReportId) ??
      reports.find((r) => r.report_type === 'Lost') ??
      reports[0] ??
      null,
    [reports, selectedReportId],
  );

  const refreshAll = useCallback(
    async (authToken: string, currentUser: AuthenticatedUser, preferredReportId?: string) => {
      const [repList, pk, ov] = await Promise.all([
        api.listReports(authToken),
        api.listPickups(authToken),
        api.getOverview(authToken),
      ]);
      setReports(repList.items);
      setPickups(pk);
      setOverview(ov);

      const targetId = preferredReportId ?? selectedReportId;
      const targetLost =
        repList.items.find((r) => r.id === targetId && r.report_type === 'Lost') ??
        repList.items.find((r) => r.report_type === 'Lost') ??
        null;

      if (targetLost) {
        setSelectedReportId(targetLost.id);
        setMatchData(await api.getMatches(authToken, targetLost.id).catch(() => null));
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
      refreshAll(token, user).catch(() => showToast('Unable to refresh workspace data.'));
    }
  }, [token, user]); // eslint-disable-line react-hooks/exhaustive-deps

  const applySession = useCallback(
    (session: SessionResponse) => {
      setToken(session.access_token);
      setUser(session.user);
      setAppEnv(session.app_env);
      showToast(`Signed in as ${session.user.display_name}`);
    },
    [showToast],
  );

  const selectReport = useCallback(
    (id: string) => {
      setSelectedReportId(id);
      const chosen = reports.find((r) => r.id === id);
      if (token && chosen?.report_type === 'Lost') {
        api.getMatches(token, id).then(setMatchData).catch(() => setMatchData(null));
      } else {
        setMatchData(null);
      }
    },
    [reports, token],
  );

  const clearSession = useCallback(async () => {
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
  }, []);

  return {
    token,
    user,
    appEnv,
    overview,
    reports,
    selectedReport,
    matchData,
    pickups,
    staffClaims,
    abuseQueue,
    claimTarget,
    toast,
    liveMessage,
    setClaimTarget,
    setSelectedReportId,
    showToast,
    refreshAll,
    applySession,
    selectReport,
    clearSession,
  };
}
