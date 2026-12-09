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

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (res.status === 204) {
    return undefined as T;
  }

  const contentType = res.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    const data = await res.json();
    if (!res.ok) {
      const detail =
        typeof data?.detail === 'string'
          ? data.detail
          : Array.isArray(data?.detail)
            ? data.detail[0]?.msg || 'Validation error'
            : `Request failed (${res.status})`;
      throw new ApiError(res.status, detail);
    }
    return data as T;
  }

  const rawText = await res.text();
  if (!res.ok) {
    const looksHtml = rawText.trimStart().startsWith('<');
    const detail = looksHtml
      ? `API endpoint unreachable on this host (HTTP ${res.status}).`
      : rawText.slice(0, 200) || `Request failed (${res.status})`;
    throw new ApiError(res.status, detail);
  }
  return undefined as T;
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
      if (canUseStaticDemoFallback()) {
        const mod = await loadStaticDemo();
        return {
          status: 'ok',
          app_env: 'demo',
          services: mod.staticDemoServiceMap(),
        };
      }
      throw new ApiError(res.status, `Backend health check failed (${res.status}).`);
    } catch (err) {
      if (canUseStaticDemoFallback()) {
        const mod = await loadStaticDemo();
        return {
          status: 'ok',
          app_env: 'demo',
          services: mod.staticDemoServiceMap(),
        };
      }
      throw err;
    }
  },

  async demoLogin(email: string, password: string, persona: string): Promise<SessionResponse> {
    try {
      const res = await fetch(`${API_BASE}/api/auth/demo-login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password, persona }),
      });
      const contentType = res.headers.get('content-type') || '';
      if (contentType.includes('application/json')) {
        const data = await res.json();
        if (!res.ok) {
          throw new ApiError(res.status, typeof data?.detail === 'string' ? data.detail : `Sign-in failed (${res.status})`);
        }
        return data as SessionResponse;
      }
      if (canUseStaticDemoFallback() && (res.status === 404 || res.status >= 500)) {
        const mod = await loadStaticDemo();
        return mod.staticDemoApi.demoLogin(email, password, persona);
      }
      throw new ApiError(res.status, `Backend API unreachable on this host (HTTP ${res.status}).`);
    } catch (err) {
      if (err instanceof ApiError) throw err;
      if (canUseStaticDemoFallback()) {
        const mod = await loadStaticDemo();
        return mod.staticDemoApi.demoLogin(email, password, persona);
      }
      throw err;
    }
  },

  async getMe(token: string): Promise<AuthenticatedUser> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.getMe(token);
    }
    return request<AuthenticatedUser>('/api/auth/me', {}, token);
  },

  async getOverview(token: string, foundReportId?: string): Promise<OverviewResponse> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.getOverview(token);
    }
    const q = foundReportId ? `?found_report_id=${encodeURIComponent(foundReportId)}` : '';
    return request<OverviewResponse>(`/api/overview${q}`, {}, token);
  },

  async markNotificationRead(token: string, notificationId: string): Promise<{ marked: boolean }> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.markNotificationRead(token, notificationId);
    }
    return request<{ marked: boolean }>(
      `/api/notifications/${encodeURIComponent(notificationId)}/read`,
      { method: 'POST' },
      token,
    );
  },

  async submitReport(token: string, formData: FormData): Promise<ReportOwnerView> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.submitReport(token, formData);
    }
    return request<ReportOwnerView>(
      '/api/reports',
      { method: 'POST', body: formData },
      token,
    );
  },

  async listReports(token: string, limit = 20, offset = 0): Promise<ReportListResponse> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.listReports(token, limit, offset);
    }
    return request<ReportListResponse>(
      `/api/reports?limit=${limit}&offset=${offset}`,
      {},
      token,
    );
  },

  async updateAttributes(
    token: string,
    reportId: string,
    attrs: { color: string; material_or_brand: string; distinctive_feature: string },
  ): Promise<ReportOwnerView> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.updateAttributes(token, reportId, attrs);
    }
    return request<ReportOwnerView>(
      `/api/reports/${encodeURIComponent(reportId)}/attributes`,
      { method: 'PATCH', body: JSON.stringify(attrs) },
      token,
    );
  },

  async getMatches(token: string, lostReportId: string): Promise<MatchListResponse> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.getMatches(token, lostReportId);
    }
    return request<MatchListResponse>(
      `/api/matches/${encodeURIComponent(lostReportId)}`,
      {},
      token,
    );
  },

  async dismissMatch(token: string, lostReportId: string, foundReportId: string): Promise<void> {
    if (isStaticToken(token)) {
      (await loadStaticDemo()).staticDemoApi.dismissMatch(token, lostReportId, foundReportId);
      return;
    }
    return request<void>(
      `/api/matches/${encodeURIComponent(lostReportId)}/dismiss/${encodeURIComponent(foundReportId)}`,
      { method: 'POST' },
      token,
    );
  },

  async reportAbuse(
    token: string,
    payload: { target_type: 'report' | 'match' | 'pickup'; target_id: string; reason: string },
  ): Promise<AbuseReportResponse> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.reportAbuse(token, payload);
    }
    return request<AbuseReportResponse>(
      '/api/matches/abuse',
      { method: 'POST', body: JSON.stringify(payload) },
      token,
    );
  },

  async listAbuseQueue(token: string): Promise<AbuseReportResponse[]> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.listAbuseQueue(token);
    }
    return request<AbuseReportResponse[]>('/api/matches/abuse/queue', {}, token);
  },

  async resolveAbuse(token: string, abuseId: string, status: 'resolved' | 'dismissed'): Promise<AbuseReportResponse> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.resolveAbuse(token, abuseId, status);
    }
    return request<AbuseReportResponse>(
      `/api/matches/abuse/${encodeURIComponent(abuseId)}/resolve`,
      { method: 'POST', body: JSON.stringify({ status }) },
      token,
    );
  },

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
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  },

  async submitClaim(
    token: string,
    payload: { lost_report_id: string; found_report_id: string; answers: string[] },
  ): Promise<ClaimPublicResponse> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.submitClaim(token, payload);
    }
    return request<ClaimPublicResponse>(
      '/api/claims',
      { method: 'POST', body: JSON.stringify(payload) },
      token,
    );
  },

  async listMyClaims(token: string): Promise<ClaimPublicResponse[]> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.listMyClaims(token);
    }
    return request<ClaimPublicResponse[]>('/api/claims/mine', {}, token);
  },

  async listStaffClaims(token: string): Promise<StaffClaimSummary[]> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.listStaffClaims(token);
    }
    return request<StaffClaimSummary[]>('/api/claims/staff', {}, token);
  },

  async decideClaim(
    token: string,
    claimId: string,
    payload: { decision: 'approve' | 'dispute' | 'reject'; note: string; reveal_exact_location: boolean },
  ): Promise<{ claim: ClaimPublicResponse; pickup: PickupStatusResponse | null }> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.decideClaim(token, claimId, payload);
    }
    return request<{ claim: ClaimPublicResponse; pickup: PickupStatusResponse | null }>(
      `/api/claims/${encodeURIComponent(claimId)}/decision`,
      { method: 'POST', body: JSON.stringify(payload) },
      token,
    );
  },

  async listPickups(token: string): Promise<PickupStatusResponse[]> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.listPickups(token);
    }
    return request<PickupStatusResponse[]>('/api/pickups', {}, token);
  },

  async confirmPickup(token: string, pickupId: string): Promise<PickupStatusResponse> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.confirmPickup(token, pickupId);
    }
    return request<PickupStatusResponse>(
      `/api/pickups/${encodeURIComponent(pickupId)}/confirm`,
      { method: 'POST', body: JSON.stringify({ confirmed_in_hand: true }) },
      token,
    );
  },

  async redeemPickup(token: string, pickupId: string, rawToken: string): Promise<PickupRedeemResponse> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.redeemPickup(token, pickupId, rawToken);
    }
    return request<PickupRedeemResponse>(
      `/api/pickups/${encodeURIComponent(pickupId)}/redeem`,
      { method: 'POST', body: JSON.stringify({ token: rawToken }) },
      token,
    );
  },

  async cancelPickup(token: string, pickupId: string): Promise<PickupStatusResponse> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.cancelPickup(token, pickupId);
    }
    return request<PickupStatusResponse>(
      `/api/pickups/${encodeURIComponent(pickupId)}/cancel`,
      { method: 'POST' },
      token,
    );
  },

  async runRetentionSweep(token: string): Promise<{ purged_reports: number }> {
    if (isStaticToken(token)) {
      return (await loadStaticDemo()).staticDemoApi.runRetentionSweep(token);
    }
    return request<{ purged_reports: number }>(
      '/api/admin/retention-sweep',
      { method: 'POST' },
      token,
    );
  },
};
