import type {
  AbuseReportResponse,
  CaseEvent,
  NotificationItem,
  PickupStatusResponse,
  ReportOwnerView,
  Role,
  ServiceStatusItem,
  StaffClaimSummary,
} from '../types/api';

export interface StaticDemoAccount {
  uid: string;
  email: string;
  display_name: string;
  role: Role;
}

export const STATIC_DEMO_ACCOUNTS: Record<string, StaticDemoAccount> = {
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

export interface StaticDemoState {
  seq: number;
  reports: Record<string, ReportOwnerView>;
  secrets: Record<string, string[]>;
  photos: Record<string, string>;
  dismissed: Record<string, string[]>;
  claims: Record<string, StaffClaimSummary>;
  attemptsByLost: Record<string, number>;
  pickups: Record<string, PickupStatusResponse>;
  events: CaseEvent[];
  notifications: NotificationItem[];
  abuse: AbuseReportResponse[];
}

export function nowIso(offsetHours = 0): string {
  return new Date(Date.now() - offsetHours * 3600_000).toISOString();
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

export function createInitialStaticDemoState(): StaticDemoState {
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
