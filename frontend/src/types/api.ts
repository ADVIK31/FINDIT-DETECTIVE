export type Role = 'student' | 'staff' | 'admin';

export type ReportType = 'Lost' | 'Found';

export type ItemCategory =
  | 'Wallet'
  | 'Backpack'
  | 'Keys'
  | 'Phone'
  | 'ID card'
  | 'Laptop'
  | 'Water bottle'
  | 'Umbrella'
  | 'Other';

export type CampusArea =
  | 'Library'
  | 'Main block'
  | 'Canteen'
  | 'Hostel court'
  | 'Sports ground'
  | 'Science block'
  | 'Admin building';

export type LocationPrecision = 'area_only' | 'building' | 'exact_spot';

export type CaseState =
  | 'reported'
  | 'possible_match'
  | 'claim_review'
  | 'pickup_arranged'
  | 'returned'
  | 'rejected'
  | 'disputed'
  | 'expired'
  | 'cancelled';

export interface AuthenticatedUser {
  uid: string;
  email: string;
  display_name: string;
  role: Role;
  auth_provider: string;
}

export interface SessionResponse {
  access_token: string;
  token_type: string;
  user: AuthenticatedUser;
  app_env: 'demo' | 'production';
}

export interface ExtractedAttributes {
  category: string;
  color: string;
  color_confidence: number;
  material_or_brand: string;
  distinctive_feature: string;
  source: string;
  model_latency_ms: number;
  low_confidence: boolean;
  warning?: string | null;
}

export interface ReportOwnerView {
  id: string;
  owner_uid: string;
  report_type: ReportType;
  category: ItemCategory;
  area: CampusArea;
  hours_ago: number;
  has_photo: boolean;
  state: CaseState;
  created_at: string;
  updated_at: string;
  sanitized_description: string;
  location_precision: LocationPrecision;
  extracted_attributes: ExtractedAttributes;
  photo_redacted_available: boolean;
  exact_location_note?: string | null;
  verification_questions: string[];
}

export interface ReportListResponse {
  items: ReportOwnerView[];
  total: number;
  limit: number;
  offset: number;
}

export interface MatchSignalBreakdown {
  category: number;
  description: number;
  time: number;
  location: number;
  visual: number | null;
}

export interface MatchCandidate {
  id: string;
  lost_report_id: string;
  found_report_id: string;
  found_category: ItemCategory;
  found_area: CampusArea;
  found_hours_ago: number;
  found_has_photo: boolean;
  score: number;
  reasons: string[];
  signals: MatchSignalBreakdown;
  weights_used: Record<string, number>;
  verification_questions: string[];
  dismissed: boolean;
  is_lead_only: boolean;
  privacy_lock_notice: string;
}

export interface MatchListResponse {
  lost_report_id: string;
  searched_pool_size: number;
  bounded_candidate_count: number;
  search_latency_ms: number;
  candidates: MatchCandidate[];
}

export interface ClaimPublicResponse {
  id: string;
  lost_report_id: string;
  found_report_id: string;
  claimant_uid: string;
  found_category: ItemCategory;
  found_area: CampusArea;
  state: CaseState;
  attempts_used: number;
  attempts_remaining: number;
  verification_band: string;
  created_at: string;
  updated_at: string;
}

export interface StaffClaimSummary extends ClaimPublicResponse {
  matched_answer_count: number;
  total_questions: number;
  similarity_score: number;
  lost_description?: string;
  found_description?: string;
  lost_has_photo?: boolean;
  found_has_photo?: boolean;
  lost_color?: string;
  found_color?: string;
  staff_note?: string | null;
  reviewed_by_uid?: string | null;
}

export interface PickupStatusResponse {
  id: string;
  claim_id: string;
  lost_report_id: string;
  found_report_id: string;
  found_category: ItemCategory;
  found_area: CampusArea;
  exact_location_note?: string | null;
  state: CaseState;
  pickup_token?: string | null;
  qr_payload?: string | null;
  expires_at: string;
  claimant_confirmed: boolean;
  staff_confirmed: boolean;
  redeemed: boolean;
  created_at: string;
}

export interface PickupRedeemResponse {
  pickup_id: string;
  redeemed: boolean;
  state: CaseState;
  message: string;
}

export interface CaseEvent {
  id: string;
  case_id: string;
  event_type: string;
  message: string;
  actor_role: string;
  created_at: string;
}

export interface NotificationItem {
  id: string;
  user_id: string;
  title: string;
  body: string;
  case_id?: string | null;
  read: boolean;
  created_at: string;
}

export interface ServiceStatusItem {
  label: string;
  mode: string;
  detail: string;
}

export interface OverviewResponse {
  found_count: number;
  my_reports_total: number;
  claim_attempts_remaining: number;
  services: Record<string, ServiceStatusItem>;
  events: CaseEvent[];
  notifications: NotificationItem[];
  claims_count: number;
  pickups_count: number;
}

export interface AbuseReportResponse {
  id: string;
  target_type: string;
  target_id: string;
  reason: string;
  reporter_uid: string;
  status: string;
  created_at: string;
}
