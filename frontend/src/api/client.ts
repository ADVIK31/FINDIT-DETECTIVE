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
  const data = contentType.includes('application/json')
    ? await res.json()
    : { detail: await res.text() };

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

export const api = {
  getHealth(): Promise<{ status: string; app_env: 'demo' | 'production'; services: Record<string, { label: string; mode: string; detail: string }> }> {
    return request('/healthz');
  },

  demoLogin(email: string, password: string, persona: string): Promise<SessionResponse> {
    return request<SessionResponse>('/api/auth/demo-login', {
      method: 'POST',
      body: JSON.stringify({ email, password, persona }),
    });
  },

  getMe(token: string): Promise<AuthenticatedUser> {
    return request<AuthenticatedUser>('/api/auth/me', {}, token);
  },

  getOverview(token: string, foundReportId?: string): Promise<OverviewResponse> {
    const q = foundReportId ? `?found_report_id=${encodeURIComponent(foundReportId)}` : '';
    return request<OverviewResponse>(`/api/overview${q}`, {}, token);
  },

  markNotificationRead(token: string, notificationId: string): Promise<{ marked: boolean }> {
    return request<{ marked: boolean }>(
      `/api/notifications/${encodeURIComponent(notificationId)}/read`,
      { method: 'POST' },
      token,
    );
  },

  submitReport(token: string, formData: FormData): Promise<ReportOwnerView> {
    return request<ReportOwnerView>(
      '/api/reports',
      { method: 'POST', body: formData },
      token,
    );
  },

  listReports(token: string, limit = 20, offset = 0): Promise<ReportListResponse> {
    return request<ReportListResponse>(
      `/api/reports?limit=${limit}&offset=${offset}`,
      {},
      token,
    );
  },

  updateAttributes(
    token: string,
    reportId: string,
    attrs: { color: string; material_or_brand: string; distinctive_feature: string },
  ): Promise<ReportOwnerView> {
    return request<ReportOwnerView>(
      `/api/reports/${encodeURIComponent(reportId)}/attributes`,
      { method: 'PATCH', body: JSON.stringify(attrs) },
      token,
    );
  },

  getMatches(token: string, lostReportId: string): Promise<MatchListResponse> {
    return request<MatchListResponse>(
      `/api/matches/${encodeURIComponent(lostReportId)}`,
      {},
      token,
    );
  },

  dismissMatch(token: string, lostReportId: string, foundReportId: string): Promise<void> {
    return request<void>(
      `/api/matches/${encodeURIComponent(lostReportId)}/dismiss/${encodeURIComponent(foundReportId)}`,
      { method: 'POST' },
      token,
    );
  },

  reportAbuse(
    token: string,
    payload: { target_type: 'report' | 'match' | 'pickup'; target_id: string; reason: string },
  ): Promise<AbuseReportResponse> {
    return request<AbuseReportResponse>(
      '/api/matches/abuse',
      { method: 'POST', body: JSON.stringify(payload) },
      token,
    );
  },

  listAbuseQueue(token: string): Promise<AbuseReportResponse[]> {
    return request<AbuseReportResponse[]>('/api/matches/abuse/queue', {}, token);
  },

  resolveAbuse(token: string, abuseId: string, status: 'resolved' | 'dismissed'): Promise<AbuseReportResponse> {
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
    const res = await fetch(
      `${API_BASE}/api/reports/${encodeURIComponent(reportId)}/photo?thumbnail=${thumbnail ? 'true' : 'false'}`,
      { headers: { Authorization: `Bearer ${token}` } },
    );
    if (!res.ok) return null;
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  },

  submitClaim(
    token: string,
    payload: { lost_report_id: string; found_report_id: string; answers: string[] },
  ): Promise<ClaimPublicResponse> {
    return request<ClaimPublicResponse>(
      '/api/claims',
      { method: 'POST', body: JSON.stringify(payload) },
      token,
    );
  },

  listMyClaims(token: string): Promise<ClaimPublicResponse[]> {
    return request<ClaimPublicResponse[]>('/api/claims/mine', {}, token);
  },

  listStaffClaims(token: string): Promise<StaffClaimSummary[]> {
    return request<StaffClaimSummary[]>('/api/claims/staff', {}, token);
  },

  decideClaim(
    token: string,
    claimId: string,
    payload: { decision: 'approve' | 'dispute' | 'reject'; note: string; reveal_exact_location: boolean },
  ): Promise<{ claim: ClaimPublicResponse; pickup: PickupStatusResponse | null }> {
    return request<{ claim: ClaimPublicResponse; pickup: PickupStatusResponse | null }>(
      `/api/claims/${encodeURIComponent(claimId)}/decision`,
      { method: 'POST', body: JSON.stringify(payload) },
      token,
    );
  },

  listPickups(token: string): Promise<PickupStatusResponse[]> {
    return request<PickupStatusResponse[]>('/api/pickups', {}, token);
  },

  confirmPickup(token: string, pickupId: string): Promise<PickupStatusResponse> {
    return request<PickupStatusResponse>(
      `/api/pickups/${encodeURIComponent(pickupId)}/confirm`,
      { method: 'POST', body: JSON.stringify({ confirmed_in_hand: true }) },
      token,
    );
  },

  redeemPickup(token: string, pickupId: string, rawToken: string): Promise<PickupRedeemResponse> {
    return request<PickupRedeemResponse>(
      `/api/pickups/${encodeURIComponent(pickupId)}/redeem`,
      { method: 'POST', body: JSON.stringify({ token: rawToken }) },
      token,
    );
  },

  cancelPickup(token: string, pickupId: string): Promise<PickupStatusResponse> {
    return request<PickupStatusResponse>(
      `/api/pickups/${encodeURIComponent(pickupId)}/cancel`,
      { method: 'POST' },
      token,
    );
  },

  runRetentionSweep(token: string): Promise<{ purged_reports: number }> {
    return request<{ purged_reports: number }>(
      '/api/admin/retention-sweep',
      { method: 'POST' },
      token,
    );
  },
};
