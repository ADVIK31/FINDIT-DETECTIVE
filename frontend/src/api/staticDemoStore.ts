import type {
  AbuseReportResponse,
  AuthenticatedUser,
  CampusArea,
  CaseEvent,
  CaseState,
  ClaimPublicResponse,
  ItemCategory,
  LocationPrecision,
  MatchCandidate,
  MatchListResponse,
  NotificationItem,
  OverviewResponse,
  PickupRedeemResponse,
  PickupStatusResponse,
  ReportListResponse,
  ReportOwnerView,
  ReportType,
  Role,
  ServiceStatusItem,
  SessionResponse,
  StaffClaimSummary,
} from '../types/api';

const STORAGE_KEY = 'findit_static_demo_state_v1';

interface StaticDemoAccount {
  uid: string;
  email: string;
  display_name: string;
  role: Role;
}

const DEMO_ACCOUNTS: Record<string, StaticDemoAccount> = {
  'student@demo.campus': {
    uid: 'demo-student-1',
    email: 'student@demo.campus',
    display_name: 'Maya Chen (Demo Student)',
    role: 'student',
  },
  'student2@demo.campus': {
    uid: 'demo-student-2',
    email: 'student2@demo.campus',
    display_name: 'Rohan Patel (Demo Student 2)',
    role: 'student',
  },
  'staff@demo.campus': {
    uid: 'demo-staff-1',
    email: 'staff@demo.campus',
    display_name: 'Inspector Rao (Demo Staff)',
    role: 'staff',
  },
  'admin@demo.campus': {
    uid: 'demo-admin-1',
    email: 'admin@demo.campus',
    display_name: 'Campus Admin (Demo Admin)',
    role: 'admin',
  },
};

interface StaticDemoState {
  seq: number;
  reports: Record<string, ReportOwnerView>;
  secrets: Record<string, string[]>;
  photos: Record<string, string>;
  dismissed: Record<string, string[]>;
  claims: Record<string, StaffClaimSummary>;
  attemptsByLost: Record<string, number>;
  pickups: Record<string, PickupStatusResponse & { redeemed_once?: boolean; canceled?: boolean }>;
  events: CaseEvent[];
  notifications: NotificationItem[];
  abuse: AbuseReportResponse[];
}

function nowIso(offsetHours = 0): string {
  return new Date(Date.now() - offsetHours * 3600_000).toISOString();
}

function createInitialState(): StaticDemoState {
  const reports: Record<string, ReportOwnerView> = {
    'F-102': {
      id: 'F-102',
      owner_uid: 'demo-staff-1',
      report_type: 'Found',
      category: 'Wallet',
      area: 'Library',
      hours_ago: 5,
      has_photo: true,
      state: 'reported',
      created_at: nowIso(5),
      updated_at: nowIso(5),
      sanitized_description: 'Black leather wallet with a worn left corner',
      location_precision: 'area_only',
      extracted_attributes: {
        category: 'Wallet',
        color: 'black',
        color_confidence: 0.92,
        material_or_brand: 'leather',
        distinctive_feature: 'worn left corner',
        source: 'static_demo_seed',
        model_latency_ms: 0,
        low_confidence: false,
        warning: null,
      },
      photo_redacted_available: false,
      exact_location_note: '2nd floor quiet reading desk near window 4',
      verification_questions: [
        'Which small item is kept inside the wallet?',
        'Which side has the worn corner or distinctive mark?',
      ],
    },
    'F-117': {
      id: 'F-117',
      owner_uid: 'demo-staff-1',
      report_type: 'Found',
      category: 'Backpack',
      area: 'Main block',
      hours_ago: 20,
      has_photo: true,
      state: 'reported',
      created_at: nowIso(20),
      updated_at: nowIso(20),
      sanitized_description: 'Navy backpack with a red zip pull',
      location_precision: 'building',
      extracted_attributes: {
        category: 'Backpack',
        color: 'navy',
        color_confidence: 0.89,
        material_or_brand: 'nylon',
        distinctive_feature: 'red zip pull',
        source: 'static_demo_seed',
        model_latency_ms: 0,
        low_confidence: false,
        warning: null,
      },
      photo_redacted_available: false,
      exact_location_note: 'Lecture hall B-204 back row',
      verification_questions: [
        'Which device or accessory is inside the main sleeve?',
        'What colour is the zip pull?',
      ],
    },
    'F-131': {
      id: 'F-131',
      owner_uid: 'demo-staff-1',
      report_type: 'Found',
      category: 'Keys',
      area: 'Canteen',
      hours_ago: 30,
      has_photo: false,
      state: 'reported',
      created_at: nowIso(30),
      updated_at: nowIso(30),
      sanitized_description: 'Silver keys on a blue lanyard',
      location_precision: 'area_only',
      extracted_attributes: {
        category: 'Keys',
        color: 'silver',
        color_confidence: 0.84,
        material_or_brand: 'metal',
        distinctive_feature: 'blue lanyard',
        source: 'static_demo_seed',
        model_latency_ms: 0,
        low_confidence: false,
        warning: null,
      },
      photo_redacted_available: false,
      exact_location_note: 'North counter tray return',
      verification_questions: [
        'What kind of lock or vehicle is the main key for?',
        'What colour is the lanyard?',
      ],
    },
    'F-140': {
      id: 'F-140',
      owner_uid: 'demo-staff-1',
      report_type: 'Found',
      category: 'Wallet',
      area: 'Sports ground',
      hours_ago: 44,
      has_photo: false,
      state: 'reported',
      created_at: nowIso(44),
      updated_at: nowIso(44),
      sanitized_description: 'Brown slim card holder',
      location_precision: 'area_only',
      extracted_attributes: {
        category: 'Wallet',
        color: 'brown',
        color_confidence: 0.85,
        material_or_brand: 'leather',
        distinctive_feature: 'slim card holder',
        source: 'static_demo_seed',
        model_latency_ms: 0,
        low_confidence: false,
        warning: null,
      },
      photo_redacted_available: false,
      exact_location_note: 'East bleachers bench 2',
      verification_questions: [
        'Which paper slip or voucher is tucked inside?',
        'What colour is the card holder?',
      ],
    },
  };

  return {
    seq: 200,
    reports,
    secrets: {
      'F-102': ['ticket', 'left'],
      'F-117': ['laptop', 'red'],
      'F-131': ['bike', 'blue'],
      'F-140': ['coupon', 'brown'],
    },
    photos: {},
    dismissed: {},
    claims: {},
    attemptsByLost: {},
    pickups: {},
    events: [
      {
        id: 'ev-seed-1',
        case_id: 'F-102',
        event_type: 'report_seeded',
        message: 'Static browser demo loaded with 4 campus Found reports (no backend connected).',
        actor_role: 'system',
        created_at: nowIso(1),
      },
    ],
    notifications: [],
    abuse: [],
  };
}

function loadState(): StaticDemoState {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (raw) {
      return JSON.parse(raw) as StaticDemoState;
    }
  } catch {
    // ignore storage errors
  }
  const fresh = createInitialState();
  saveState(fresh);
  return fresh;
}

function saveState(state: StaticDemoState): void {
  try {
    window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    // ignore quota errors
  }
}

export function isStaticDemoToken(token: string | null | undefined): boolean {
  return Boolean(token && token.startsWith('static-demo:'));
}

function parseToken(token: string): AuthenticatedUser {
  const parts = token.split(':');
  const email = parts[1] || 'student@demo.campus';
  const account = DEMO_ACCOUNTS[email];
  if (!account) {
    throw new Error('Invalid static demo session.');
  }
  return {
    uid: account.uid,
    email: account.email,
    display_name: account.display_name,
    role: account.role,
    auth_provider: 'static_browser_demo',
  };
}

function redactPii(text: string): string {
  return text
    .replace(/\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g, '[redacted-email]')
    .replace(/\+?\d[\d\s()-]{6,}\d/g, '[redacted-phone]');
}

function extractAttributes(category: ItemCategory, description: string) {
  const lower = description.toLowerCase();
  const colors = ['black', 'navy', 'blue', 'brown', 'silver', 'red', 'green', 'white', 'grey', 'tan'];
  const materials = ['leather', 'nylon', 'metal', 'canvas', 'plastic', 'steel', 'cotton'];
  const color = colors.find((c) => lower.includes(c)) ?? 'unspecified';
  const material = materials.find((m) => lower.includes(m)) ?? 'standard';
  const words = description
    .replace(/\[redacted-[a-z]+\]/g, '')
    .trim()
    .split(/\s+/)
    .slice(0, 5)
    .join(' ');
  return {
    category,
    color,
    color_confidence: color === 'unspecified' ? 0.52 : 0.86,
    material_or_brand: material,
    distinctive_feature: words || `${category.toLowerCase()} markings`,
    source: 'static_demo_extractor',
    model_latency_ms: 1.2,
    low_confidence: color === 'unspecified',
    warning:
      color === 'unspecified'
        ? 'Low confidence in color — verify attributes below. (Static demo extractor; no Vertex AI connected.)'
        : null,
  };
}

export function staticDemoServiceMap(): Record<string, ServiceStatusItem> {
  return {
    mode: {
      label: 'Runtime mode',
      mode: 'demo_adapter',
      detail: 'Static browser demo (no FastAPI backend server connected on this host)',
    },
    firebase_auth: {
      label: 'Firebase Authentication',
      mode: 'demo_adapter',
      detail: 'Demo account preset only — production requires Firebase Auth + backend',
    },
    firestore: {
      label: 'Cloud Firestore',
      mode: 'demo_adapter',
      detail: 'Browser sessionStorage demo store (not persisted to cloud)',
    },
    cloud_storage: {
      label: 'Cloud Storage',
      mode: 'demo_adapter',
      detail: 'In-browser image preview only (no GCS signed URLs)',
    },
    vertex_ai: {
      label: 'Vertex AI Gemini',
      mode: 'demo_adapter',
      detail: 'Deterministic browser heuristic (no live Vertex AI)',
    },
    fcm: {
      label: 'Push notifications (FCM)',
      mode: 'unavailable',
      detail: 'Unavailable without backend + Firebase credentials',
    },
  };
}

function tokenSet(s: string): Set<string> {
  return new Set(
    s
      .toLowerCase()
      .replace(/[^a-z0-9\s]/g, ' ')
      .split(/\s+/)
      .filter((t) => t.length > 2),
  );
}

function scoreCandidate(lost: ReportOwnerView, found: ReportOwnerView): MatchCandidate {
  const lostTokens = tokenSet(
    `${lost.sanitized_description} ${lost.extracted_attributes.color} ${lost.extracted_attributes.material_or_brand} ${lost.extracted_attributes.distinctive_feature}`,
  );
  const foundTokens = tokenSet(
    `${found.sanitized_description} ${found.extracted_attributes.color} ${found.extracted_attributes.material_or_brand} ${found.extracted_attributes.distinctive_feature}`,
  );
  let overlap = 0;
  lostTokens.forEach((t) => {
    if (foundTokens.has(t)) overlap += 1;
  });
  const union = Math.max(1, new Set([...lostTokens, ...foundTokens]).size);
  const descScore = Math.min(1, overlap / Math.max(2, Math.min(union, 5)));
  const timeDelta = Math.abs(lost.hours_ago - found.hours_ago);
  const timeScore = Math.max(0, 1 - timeDelta / 72);
  const areaScore = lost.area === found.area ? 1 : 0.35;
  const colorMatch =
    lost.extracted_attributes.color !== 'unspecified' &&
    lost.extracted_attributes.color === found.extracted_attributes.color;
  const visualScore = lost.has_photo && found.has_photo ? (colorMatch ? 0.9 : 0.65) : null;

  const weights: Record<string, number> =
    visualScore === null
      ? { category: 0.25, description: 0.4, time: 0.2, location: 0.15 }
      : { category: 0.2, description: 0.35, time: 0.15, location: 0.15, visual: 0.15 };

  const raw =
    weights.category * 1 +
    weights.description * descScore +
    weights.time * timeScore +
    weights.location * areaScore +
    (visualScore !== null ? weights.visual * visualScore : 0);

  const reasons: string[] = [`Same item category (${found.category}).`];
  if (lost.area === found.area) {
    reasons.push(`Reported in the same campus area (${found.area}).`);
  } else {
    reasons.push(`Located in ${found.area} within the 96-hour search window.`);
  }
  if (colorMatch) {
    reasons.push(`Matching color attribute (${found.extracted_attributes.color}).`);
  }
  if (overlap > 0) {
    reasons.push(`${overlap} shared description keyword(s).`);
  }

  return {
    id: `m-${lost.id}-${found.id}`,
    lost_report_id: lost.id,
    found_report_id: found.id,
    found_category: found.category,
    found_area: found.area,
    found_hours_ago: found.hours_ago,
    found_has_photo: found.has_photo,
    score: Math.round(raw * 100) / 100,
    reasons,
    signals: {
      category: 1,
      description: Math.round(descScore * 100) / 100,
      time: Math.round(timeScore * 100) / 100,
      location: areaScore,
      visual: visualScore,
    },
    weights_used: weights,
    verification_questions: found.verification_questions,
    dismissed: false,
    is_lead_only: true,
    privacy_lock_notice:
      'Finder contact details, exact spot notes, full-resolution photo, and expected claim answers stay locked until staff verify ownership.',
  };
}

function ownerViewSanitized(r: ReportOwnerView, viewer: AuthenticatedUser): ReportOwnerView {
  const isStaff = viewer.role === 'staff' || viewer.role === 'admin';
  const copy = { ...r };
  if (!isStaff && r.owner_uid !== viewer.uid) {
    copy.exact_location_note = null;
  }
  return copy;
}

export const staticDemoApi = {
  demoLogin(email: string, password: string, persona: string): SessionResponse {
    const account = DEMO_ACCOUNTS[email.trim().toLowerCase()];
    if (!account || password !== 'demo-only') {
      throw new Error('Invalid demo credentials. Use a preset account with password demo-only.');
    }
    if (account.role === 'student' && (persona === 'staff' || persona === 'admin')) {
      throw new Error('Role escalation blocked: student accounts cannot assume staff/admin authority.');
    }
    if (persona !== account.role) {
      throw new Error(`Selected persona (${persona}) does not match account role (${account.role}).`);
    }
    return {
      access_token: `static-demo:${account.email}`,
      token_type: 'bearer',
      user: {
        uid: account.uid,
        email: account.email,
        display_name: account.display_name,
        role: account.role,
        auth_provider: 'static_browser_demo',
      },
      app_env: 'demo',
    };
  },

  getMe(token: string): AuthenticatedUser {
    return parseToken(token);
  },

  getOverview(token: string): OverviewResponse {
    const user = parseToken(token);
    const st = loadState();
    const allReports = Object.values(st.reports);
    const foundCount = allReports.filter((r) => r.report_type === 'Found').length;
    const myReports = allReports.filter((r) => r.owner_uid === user.uid);
    const myClaims = Object.values(st.claims).filter((c) => c.claimant_uid === user.uid);
    const firstLost = myReports.find((r) => r.report_type === 'Lost');
    const usedAttempts = firstLost ? st.attemptsByLost[firstLost.id] ?? 0 : 0;
    const isStaff = user.role === 'staff' || user.role === 'admin';
    return {
      found_count: foundCount,
      my_reports_total: myReports.length,
      claim_attempts_remaining: Math.max(0, 3 - usedAttempts),
      services: staticDemoServiceMap(),
      events: st.events.slice(-20).reverse(),
      notifications: st.notifications.filter((n) => isStaff || n.user_id === user.uid).slice(-20).reverse(),
      claims_count: isStaff ? Object.keys(st.claims).length : myClaims.length,
      pickups_count: Object.values(st.pickups).length,
    };
  },

  markNotificationRead(token: string, id: string): { marked: boolean } {
    parseToken(token);
    const st = loadState();
    const item = st.notifications.find((n) => n.id === id);
    if (item) {
      item.read = true;
      saveState(st);
    }
    return { marked: Boolean(item) };
  },

  async submitReport(token: string, formData: FormData): Promise<ReportOwnerView> {
    const user = parseToken(token);
    const st = loadState();
    st.seq += 1;
    const reportType = (String(formData.get('report_type') || 'Lost') as ReportType);
    const prefix = reportType === 'Found' ? 'F' : 'L';
    const id = `${prefix}-${st.seq}`;
    const category = String(formData.get('category') || 'Wallet') as ItemCategory;
    const description = String(formData.get('description') || '').trim();
    if (description.length < 12) {
      throw new Error('Description must be at least 12 characters.');
    }
    const sanitized = redactPii(description);
    const area = String(formData.get('area') || 'Library') as CampusArea;
    const hoursAgo = Number(formData.get('hours_ago') || 2);
    const precision = String(formData.get('location_precision') || 'area_only') as LocationPrecision;
    const exactNote = String(formData.get('exact_location_note') || '').trim() || null;
    const privateDetail = String(formData.get('private_detail') || '').trim();
    const photo = formData.get('photo');
    let hasPhoto = false;
    if (photo instanceof File && photo.size > 0) {
      if (!['image/jpeg', 'image/png', 'image/webp'].includes(photo.type)) {
        throw new Error('Unsupported image type. Upload JPEG, PNG, or WebP only.');
      }
      if (photo.size > 5 * 1024 * 1024) {
        throw new Error('Image exceeds 5 MB limit.');
      }
      hasPhoto = true;
      try {
        const buf = await photo.arrayBuffer();
        const bytes = new Uint8Array(buf);
        let bin = '';
        for (let i = 0; i < bytes.length; i += 1) bin += String.fromCharCode(bytes[i]);
        st.photos[id] = `data:${photo.type};base64,${btoa(bin)}`;
      } catch {
        // ignore binary encode error
      }
    }

    const foundPool = Object.values(st.reports).filter(
      (r) => r.report_type === 'Found' && r.category === category,
    );
    const initialState: CaseState =
      reportType === 'Lost' && foundPool.length > 0 ? 'possible_match' : 'reported';

    const rep: ReportOwnerView = {
      id,
      owner_uid: user.uid,
      report_type: reportType,
      category,
      area,
      hours_ago: hoursAgo,
      has_photo: hasPhoto,
      state: initialState,
      created_at: nowIso(0),
      updated_at: nowIso(0),
      sanitized_description: sanitized,
      location_precision: precision,
      extracted_attributes: extractAttributes(category, sanitized),
      photo_redacted_available: hasPhoto,
      exact_location_note: precision === 'area_only' ? null : exactNote,
      verification_questions:
        reportType === 'Found'
          ? ['Describe a non-public detail inside or underneath this item.']
          : [],
    };
    st.reports[id] = rep;
    if (reportType === 'Found' && privateDetail) {
      st.secrets[id] = [privateDetail.toLowerCase()];
    }
    st.events.push({
      id: `ev-${Date.now()}`,
      case_id: id,
      event_type: 'report_submitted',
      message: `${reportType} report ${id} recorded in static browser demo.`,
      actor_role: user.role,
      created_at: nowIso(0),
    });
    saveState(st);
    return rep;
  },

  listReports(token: string, limit = 20, offset = 0): ReportListResponse {
    const user = parseToken(token);
    const st = loadState();
    const isStaff = user.role === 'staff' || user.role === 'admin';
    const items = Object.values(st.reports)
      .filter((r) => isStaff || r.owner_uid === user.uid)
      .sort((a, b) => (a.created_at < b.created_at ? 1 : -1))
      .map((r) => ownerViewSanitized(r, user));
    return {
      items: items.slice(offset, offset + limit),
      total: items.length,
      limit,
      offset,
    };
  },

  updateAttributes(
    token: string,
    reportId: string,
    attrs: { color: string; material_or_brand: string; distinctive_feature: string },
  ): ReportOwnerView {
    const user = parseToken(token);
    const st = loadState();
    const rep = st.reports[reportId];
    if (!rep) throw new Error('Report not found.');
    if (rep.owner_uid !== user.uid && user.role === 'student') {
      throw new Error('Not authorized to modify this report.');
    }
    rep.extracted_attributes = {
      ...rep.extracted_attributes,
      color: attrs.color.trim() || rep.extracted_attributes.color,
      material_or_brand: attrs.material_or_brand.trim() || rep.extracted_attributes.material_or_brand,
      distinctive_feature: attrs.distinctive_feature.trim() || rep.extracted_attributes.distinctive_feature,
      low_confidence: false,
      warning: null,
    };
    rep.updated_at = nowIso(0);
    saveState(st);
    return rep;
  },

  getMatches(token: string, lostReportId: string): MatchListResponse {
    const user = parseToken(token);
    const st = loadState();
    const lost = st.reports[lostReportId];
    if (!lost) throw new Error('Lost report not found.');
    if (lost.owner_uid !== user.uid && user.role === 'student') {
      throw new Error('Not authorized to view matches for this report.');
    }
    const allFound = Object.values(st.reports).filter((r) => r.report_type === 'Found');
    const dismissedIds = new Set(st.dismissed[lostReportId] ?? []);
    const bounded = allFound.filter(
      (f) => f.category === lost.category && Math.abs(f.hours_ago - lost.hours_ago) <= 96,
    );
    const candidates = bounded
      .map((f) => ({
        ...scoreCandidate(lost, f),
        dismissed: dismissedIds.has(f.id),
      }))
      .sort((a, b) => b.score - a.score);

    return {
      lost_report_id: lostReportId,
      searched_pool_size: allFound.length,
      bounded_candidate_count: bounded.length,
      search_latency_ms: 0.8,
      candidates,
    };
  },

  dismissMatch(token: string, lostReportId: string, foundReportId: string): void {
    parseToken(token);
    const st = loadState();
    const arr = st.dismissed[lostReportId] ?? [];
    if (!arr.includes(foundReportId)) arr.push(foundReportId);
    st.dismissed[lostReportId] = arr;
    saveState(st);
  },

  reportAbuse(
    token: string,
    payload: { target_type: 'report' | 'match' | 'pickup'; target_id: string; reason: string },
  ): AbuseReportResponse {
    const user = parseToken(token);
    const st = loadState();
    const item: AbuseReportResponse = {
      id: `AB-${st.abuse.length + 1}`,
      target_type: payload.target_type,
      target_id: payload.target_id,
      reason: payload.reason,
      reporter_uid: user.uid,
      status: 'open',
      created_at: nowIso(0),
    };
    st.abuse.push(item);
    saveState(st);
    return item;
  },

  listAbuseQueue(token: string): AbuseReportResponse[] {
    const user = parseToken(token);
    if (user.role === 'student') throw new Error('Staff access required.');
    return loadState().abuse;
  },

  resolveAbuse(token: string, abuseId: string, status: 'resolved' | 'dismissed'): AbuseReportResponse {
    const user = parseToken(token);
    if (user.role === 'student') throw new Error('Staff access required.');
    const st = loadState();
    const target = st.abuse.find((a) => a.id === abuseId);
    if (!target) throw new Error('Abuse report not found.');
    target.status = status;
    saveState(st);
    return target;
  },

  fetchAuthorizedPhotoBlobUrl(token: string, reportId: string): string | null {
    parseToken(token);
    return loadState().photos[reportId] ?? null;
  },

  submitClaim(
    token: string,
    payload: { lost_report_id: string; found_report_id: string; answers: string[] },
  ): ClaimPublicResponse {
    const user = parseToken(token);
    const st = loadState();
    const lost = st.reports[payload.lost_report_id];
    const found = st.reports[payload.found_report_id];
    if (!lost || !found) throw new Error('Report not found.');
    const used = (st.attemptsByLost[lost.id] ?? 0) + 1;
    if (used > 3) {
      throw new Error('Claim attempt limit (3) reached for this lost report.');
    }
    st.attemptsByLost[lost.id] = used;
    const expected = st.secrets[found.id] ?? [];
    let matched = 0;
    expected.forEach((exp, idx) => {
      const ans = (payload.answers[idx] || '').trim().toLowerCase();
      if (ans && (ans.includes(exp) || exp.includes(ans))) matched += 1;
    });
    const band =
      expected.length > 0 && matched === expected.length
        ? 'consistent'
        : matched > 0
          ? 'partial'
          : 'uncertain';
    const claimId = `C-${Object.keys(st.claims).length + 301}`;
    const candidate = scoreCandidate(lost, found);
    const claim: StaffClaimSummary = {
      id: claimId,
      lost_report_id: lost.id,
      found_report_id: found.id,
      claimant_uid: user.uid,
      found_category: found.category,
      found_area: found.area,
      state: 'claim_review',
      attempts_used: used,
      attempts_remaining: Math.max(0, 3 - used),
      verification_band: band,
      created_at: nowIso(0),
      updated_at: nowIso(0),
      matched_answer_count: matched,
      total_questions: expected.length,
      similarity_score: candidate.score,
      lost_description: lost.sanitized_description,
      found_description: found.sanitized_description,
      lost_has_photo: lost.has_photo,
      found_has_photo: found.has_photo,
      lost_color: lost.extracted_attributes.color,
      found_color: found.extracted_attributes.color,
      staff_note: null,
      reviewed_by_uid: null,
    };
    st.claims[claimId] = claim;
    lost.state = 'claim_review';
    st.events.push({
      id: `ev-${Date.now()}`,
      case_id: lost.id,
      event_type: 'claim_submitted',
      message: `Claim ${claimId} submitted for ${found.id} (${band}); awaiting staff decision.`,
      actor_role: user.role,
      created_at: nowIso(0),
    });
    saveState(st);
    return claim;
  },

  listMyClaims(token: string): ClaimPublicResponse[] {
    const user = parseToken(token);
    return Object.values(loadState().claims).filter((c) => c.claimant_uid === user.uid);
  },

  listStaffClaims(token: string): StaffClaimSummary[] {
    const user = parseToken(token);
    if (user.role === 'student') throw new Error('Staff role required.');
    return Object.values(loadState().claims).sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
  },

  decideClaim(
    token: string,
    claimId: string,
    payload: { decision: 'approve' | 'dispute' | 'reject'; note: string; reveal_exact_location: boolean },
  ): { claim: ClaimPublicResponse; pickup: PickupStatusResponse | null } {
    const user = parseToken(token);
    if (user.role === 'student') throw new Error('Staff role required.');
    const st = loadState();
    const claim = st.claims[claimId];
    if (!claim) throw new Error('Claim not found.');
    const lost = st.reports[claim.lost_report_id];
    const found = st.reports[claim.found_report_id];
    const nextState: CaseState =
      payload.decision === 'approve'
        ? 'pickup_arranged'
        : payload.decision === 'dispute'
          ? 'disputed'
          : 'rejected';
    claim.state = nextState;
    claim.staff_note = payload.note;
    claim.reviewed_by_uid = user.uid;
    claim.updated_at = nowIso(0);
    if (lost) lost.state = nextState;

    let pickup: PickupStatusResponse | null = null;
    if (payload.decision === 'approve') {
      const pickupId = `PK-${Object.keys(st.pickups).length + 501}`;
      const randomToken = `FD-${Math.random().toString(36).slice(2, 8).toUpperCase()}-${Math.random().toString(36).slice(2, 6).toUpperCase()}`;
      pickup = {
        id: pickupId,
        claim_id: claimId,
        lost_report_id: claim.lost_report_id,
        found_report_id: claim.found_report_id,
        found_category: claim.found_category,
        found_area: claim.found_area,
        exact_location_note: payload.reveal_exact_location ? found?.exact_location_note ?? 'Campus Lost & Found Desk' : null,
        state: 'pickup_arranged',
        pickup_token: randomToken,
        qr_payload: `FINDIT|${pickupId}|${randomToken}`,
        expires_at: new Date(Date.now() + 30 * 60_000).toISOString(),
        claimant_confirmed: false,
        staff_confirmed: false,
        redeemed: false,
        created_at: nowIso(0),
      };
      st.pickups[pickupId] = pickup;
      st.notifications.push({
        id: `N-${Date.now()}`,
        user_id: claim.claimant_uid,
        title: 'Pickup pass ready',
        body: `Staff approved claim ${claimId}. Show pass ${pickupId} at the desk.`,
        case_id: claim.lost_report_id,
        read: false,
        created_at: nowIso(0),
      });
    }
    st.events.push({
      id: `ev-${Date.now()}`,
      case_id: claim.lost_report_id,
      event_type: `claim_${payload.decision}`,
      message: `Staff ${payload.decision}d claim ${claimId}.`,
      actor_role: user.role,
      created_at: nowIso(0),
    });
    saveState(st);
    return { claim, pickup: pickup ? { ...pickup, pickup_token: null, qr_payload: null } : null };
  },

  listPickups(token: string): PickupStatusResponse[] {
    const user = parseToken(token);
    const st = loadState();
    const isStaff = user.role === 'staff' || user.role === 'admin';
    return Object.values(st.pickups)
      .filter((p) => {
        const claim = st.claims[p.claim_id];
        return isStaff || claim?.claimant_uid === user.uid;
      })
      .map((p) => {
        const claim = st.claims[p.claim_id];
        const isClaimant = claim?.claimant_uid === user.uid;
        return {
          ...p,
          pickup_token: isClaimant && !p.redeemed && p.state === 'pickup_arranged' ? p.pickup_token : null,
          qr_payload: isClaimant && !p.redeemed && p.state === 'pickup_arranged' ? p.qr_payload : null,
        };
      });
  },

  confirmPickup(token: string, pickupId: string): PickupStatusResponse {
    parseToken(token);
    const st = loadState();
    const p = st.pickups[pickupId];
    if (!p) throw new Error('Pickup not found.');
    p.claimant_confirmed = true;
    saveState(st);
    return p;
  },

  redeemPickup(token: string, pickupId: string, rawToken: string): PickupRedeemResponse {
    const user = parseToken(token);
    if (user.role === 'student') throw new Error('Staff role required to redeem pickup tokens.');
    const st = loadState();
    const p = st.pickups[pickupId];
    if (!p) throw new Error('Pickup ID not found.');
    if (p.redeemed) {
      throw new Error('409 Conflict: Pickup token has already been used (replay rejected).');
    }
    if (p.state === 'cancelled') {
      throw new Error('Pickup was cancelled.');
    }
    if (Date.now() > Date.parse(p.expires_at)) {
      p.state = 'expired';
      saveState(st);
      throw new Error('410 Gone: Pickup token has expired.');
    }
    if (p.pickup_token !== rawToken.trim()) {
      throw new Error('Pickup token does not match.');
    }
    p.redeemed = true;
    p.staff_confirmed = true;
    p.state = 'returned';
    if (st.reports[p.lost_report_id]) st.reports[p.lost_report_id].state = 'returned';
    if (st.claims[p.claim_id]) st.claims[p.claim_id].state = 'returned';
    st.events.push({
      id: `ev-${Date.now()}`,
      case_id: p.lost_report_id,
      event_type: 'pickup_redeemed',
      message: `Pickup ${pickupId} redeemed and item marked Returned.`,
      actor_role: user.role,
      created_at: nowIso(0),
    });
    saveState(st);
    return {
      pickup_id: pickupId,
      redeemed: true,
      state: 'returned',
      message: 'Token verified atomically and case closed as Returned.',
    };
  },

  cancelPickup(token: string, pickupId: string): PickupStatusResponse {
    parseToken(token);
    const st = loadState();
    const p = st.pickups[pickupId];
    if (!p) throw new Error('Pickup not found.');
    p.state = 'cancelled';
    p.pickup_token = null;
    p.qr_payload = null;
    saveState(st);
    return p;
  },

  runRetentionSweep(token: string): { purged_reports: number } {
    const user = parseToken(token);
    if (user.role !== 'admin') throw new Error('Admin access required.');
    return { purged_reports: 0 };
  },
};
