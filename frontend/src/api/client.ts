import { isFirebaseWebConfigured, isFrontendProductionRequested } from './firebaseAuth';
import type {
  AbuseReportResponse,
  AuthenticatedUser,
  ClaimPublicResponse,
  MatchListResponse,
  OverviewResponse,
  PickupRedeemResponse,
  PickupStatusResponse,
  ReportListResponse,
  ReportOwnerView,
  ServiceStatusItem,
  SessionResponse,
  StaffClaimSummary,
} from '../types/api';

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '';

function canUseStaticDemoFallback(): boolean {
  return !API_BASE && !isFrontendProductionRequested() && !isFirebaseWebConfigured();
}

function isStaticToken(token?: string | null): boolean {
  return Boolean(token && token.startsWith('static-demo:'));
}

async function loadStaticDemo() {
  return import('./staticDemoStore');
}

function formatJsonError(data: unknown, status: number): string {
  const detail = (data as { detail?: unknown })?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    const firstMsg = (detail[0] as { msg?: string } | undefined)?.msg;
    return firstMsg || 'Validation error';
  }
  return `Request failed (${status})`;
}

async function parseErrorAndThrow(res: Response): Promise<never> {
  const contentType = res.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    throw new ApiError(res.status, formatJsonError(await res.json(), res.status));
  }
  const rawText = await res.text();
  const detail = rawText.trimStart().startsWith('<')
    ? `API endpoint unreachable on this host (HTTP ${res.status}).`
    : rawText.slice(0, 200) || `Request failed (${res.status})`;
  throw new ApiError(res.status, detail);
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (token) headers.set('Authorization', `Bearer ${token}`);
  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (res.status === 204) return undefined as T;
  if (!res.ok) return parseErrorAndThrow(res);

  const contentType = res.headers.get('content-type') || '';
  if (contentType.includes('application/json')) return (await res.json()) as T;
  return undefined as T;
}

async function dispatchWithToken<T>(
  token: string,
  staticCall: (demoApi: Awaited<ReturnType<typeof loadStaticDemo>>['staticDemoApi']) => T | Promise<T>,
  httpPath: string,
  options: RequestInit = {},
): Promise<T> {
  if (isStaticToken(token)) {
    const { staticDemoApi } = await loadStaticDemo();
    return await staticCall(staticDemoApi);
  }
  return request<T>(httpPath, options, token);
}

function jsonPost(body: unknown): RequestInit {
  return { method: 'POST', body: JSON.stringify(body) };
}

export const api = {
  async getHealth(): Promise<{
    status: string;
    app_env: 'demo' | 'production';
    services: Record<string, ServiceStatusItem>;
  }> {
    try {
      const res = await fetch(`${API_BASE}/healthz`);
      const contentType = res.headers.get('content-type') || '';
      if (res.ok && contentType.includes('application/json')) {
        return (await res.json()) as {
          status: string;
          app_env: 'demo' | 'production';
          services: Record<string, ServiceStatusItem>;
        };
      }
      if (!canUseStaticDemoFallback()) {
        throw new ApiError(res.status, `Backend health check failed (${res.status}).`);
      }
    } catch (err) {
      if (err instanceof ApiError || !canUseStaticDemoFallback()) throw err;
    }
    const { staticDemoServiceMap } = await loadStaticDemo();
    return { status: 'ok', app_env: 'demo', services: staticDemoServiceMap() };
  },

  async demoLogin(email: string, password: string, persona: string): Promise<SessionResponse> {
    try {
      const res = await fetch(`${API_BASE}/api/auth/demo-login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password, persona }),
      });
      if ((res.headers.get('content-type') || '').includes('application/json')) {
        const data = await res.json();
        if (!res.ok) throw new ApiError(res.status, formatJsonError(data, res.status));
        return data as SessionResponse;
      }
      if (!canUseStaticDemoFallback() || (res.status !== 404 && res.status < 500)) {
        throw new ApiError(res.status, `Backend API unreachable on this host (HTTP ${res.status}).`);
      }
    } catch (err) {
      if (err instanceof ApiError || !canUseStaticDemoFallback()) throw err;
    }
    const { staticDemoApi } = await loadStaticDemo();
    return staticDemoApi.demoLogin(email, password, persona);
  },

  getMe: (token: string) =>
    dispatchWithToken<AuthenticatedUser>(token, (s) => s.getMe(token), '/api/auth/me'),

  getOverview: (token: string, foundReportId?: string) => {
    const q = foundReportId ? `?found_report_id=${encodeURIComponent(foundReportId)}` : '';
    return dispatchWithToken<OverviewResponse>(token, (s) => s.getOverview(token), `/api/overview${q}`);
  },

  markNotificationRead: (token: string, notificationId: string) =>
    dispatchWithToken<{ marked: boolean }>(
      token,
      (s) => s.markNotificationRead(token, notificationId),
      `/api/notifications/${encodeURIComponent(notificationId)}/read`,
      { method: 'POST' },
    ),

  submitReport: (token: string, formData: FormData) =>
    dispatchWithToken<ReportOwnerView>(
      token,
      (s) => s.submitReport(token, formData),
      '/api/reports',
      { method: 'POST', body: formData },
    ),

  listReports: (token: string, limit = 20, offset = 0) =>
    dispatchWithToken<ReportListResponse>(
      token,
      (s) => s.listReports(token, limit, offset),
      `/api/reports?limit=${limit}&offset=${offset}`,
    ),

  updateAttributes: (
    token: string,
    reportId: string,
    attrs: { color: string; material_or_brand: string; distinctive_feature: string },
  ) =>
    dispatchWithToken<ReportOwnerView>(
      token,
      (s) => s.updateAttributes(token, reportId, attrs),
      `/api/reports/${encodeURIComponent(reportId)}/attributes`,
      { method: 'PATCH', body: JSON.stringify(attrs) },
    ),

  getMatches: (token: string, lostReportId: string) =>
    dispatchWithToken<MatchListResponse>(
      token,
      (s) => s.getMatches(token, lostReportId),
      `/api/matches/${encodeURIComponent(lostReportId)}`,
    ),

  dismissMatch: (token: string, lostReportId: string, foundReportId: string) =>
    dispatchWithToken<void>(
      token,
      (s) => s.dismissMatch(token, lostReportId, foundReportId),
      `/api/matches/${encodeURIComponent(lostReportId)}/dismiss/${encodeURIComponent(foundReportId)}`,
      { method: 'POST' },
    ),

  reportAbuse: (
    token: string,
    payload: { target_type: 'report' | 'match' | 'pickup'; target_id: string; reason: string },
  ) =>
    dispatchWithToken<AbuseReportResponse>(
      token,
      (s) => s.reportAbuse(token, payload),
      '/api/matches/abuse',
      jsonPost(payload),
    ),

  listAbuseQueue: (token: string) =>
    dispatchWithToken<AbuseReportResponse[]>(
      token,
      (s) => s.listAbuseQueue(token),
      '/api/matches/abuse/queue',
    ),

  resolveAbuse: (token: string, abuseId: string, status: 'resolved' | 'dismissed') =>
    dispatchWithToken<AbuseReportResponse>(
      token,
      (s) => s.resolveAbuse(token, abuseId, status),
      `/api/matches/abuse/${encodeURIComponent(abuseId)}/resolve`,
      jsonPost({ status }),
    ),

  async fetchAuthorizedPhotoBlobUrl(
    token: string,
    reportId: string,
    thumbnail = false,
  ): Promise<string | null> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.fetchAuthorizedPhotoBlobUrl(token, reportId);
    }
    const res = await fetch(
      `${API_BASE}/api/reports/${encodeURIComponent(reportId)}/photo?thumbnail=${thumbnail ? 'true' : 'false'}`,
      { headers: { Authorization: `Bearer ${token}` } },
    );
    if (!res.ok) return null;
    return URL.createObjectURL(await res.blob());
  },

  submitClaim: (
    token: string,
    payload: { lost_report_id: string; found_report_id: string; answers: string[] },
  ) =>
    dispatchWithToken<ClaimPublicResponse>(
      token,
      (s) => s.submitClaim(token, payload),
      '/api/claims',
      jsonPost(payload),
    ),

  listMyClaims: (token: string) =>
    dispatchWithToken<ClaimPublicResponse[]>(token, (s) => s.listMyClaims(token), '/api/claims/mine'),

  listStaffClaims: (token: string) =>
    dispatchWithToken<StaffClaimSummary[]>(token, (s) => s.listStaffClaims(token), '/api/claims/staff'),

  decideClaim: (
    token: string,
    claimId: string,
    payload: { decision: 'approve' | 'dispute' | 'reject'; note: string; reveal_exact_location: boolean },
  ) =>
    dispatchWithToken<{ claim: ClaimPublicResponse; pickup: PickupStatusResponse | null }>(
      token,
      (s) => s.decideClaim(token, claimId, payload),
      `/api/claims/${encodeURIComponent(claimId)}/decision`,
      jsonPost(payload),
    ),

  listPickups: (token: string) =>
    dispatchWithToken<PickupStatusResponse[]>(token, (s) => s.listPickups(token), '/api/pickups'),

  confirmPickup: (token: string, pickupId: string) =>
    dispatchWithToken<PickupStatusResponse>(
      token,
      (s) => s.confirmPickup(token, pickupId),
      `/api/pickups/${encodeURIComponent(pickupId)}/confirm`,
      jsonPost({ confirmed_in_hand: true }),
    ),

  redeemPickup: (token: string, pickupId: string, rawToken: string) =>
    dispatchWithToken<PickupRedeemResponse>(
      token,
      (s) => s.redeemPickup(token, pickupId, rawToken),
      `/api/pickups/${encodeURIComponent(pickupId)}/redeem`,
      jsonPost({ token: rawToken }),
    ),

  cancelPickup: (token: string, pickupId: string) =>
    dispatchWithToken<PickupStatusResponse>(
      token,
      (s) => s.cancelPickup(token, pickupId),
      `/api/pickups/${encodeURIComponent(pickupId)}/cancel`,
      { method: 'POST' },
    ),

  runRetentionSweep: (token: string) =>
    dispatchWithToken<{ purged_reports: number }>(
      token,
      (s) => s.runRetentionSweep(token),
      '/api/admin/retention-sweep',
      { method: 'POST' },
    ),
};
