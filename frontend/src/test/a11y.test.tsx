import { render } from '@testing-library/react';
import axe from 'axe-core';
import { describe, expect, it, vi } from 'vitest';
import { LoginScreen } from '../components/LoginScreen';
import { MatchesView } from '../components/MatchesView';
import { OverviewView } from '../components/OverviewView';
import { PickupView } from '../components/PickupView';
import { ReportView } from '../components/ReportView';
import { StaffView } from '../components/StaffView';
import type { MatchListResponse, PickupStatusResponse, ReportOwnerView } from '../types/api';

const SAMPLE_REPORT: ReportOwnerView = {
  id: 'L-100',
  owner_uid: 'demo-student-1',
  report_type: 'Lost',
  category: 'Wallet',
  area: 'Library',
  hours_ago: 5,
  has_photo: false,
  state: 'possible_match',
  created_at: '2026-12-09T06:00:00Z',
  updated_at: '2026-12-09T06:05:00Z',
  sanitized_description: 'Black leather wallet with worn corner',
  location_precision: 'area_only',
  extracted_attributes: {
    category: 'Wallet',
    color: 'black',
    color_confidence: 0.9,
    material_or_brand: 'leather',
    distinctive_feature: 'worn corner',
    source: 'demo_adapter',
    model_latency_ms: 1.2,
    low_confidence: false,
  },
  photo_redacted_available: false,
  verification_questions: [],
};

const SAMPLE_MATCHES: MatchListResponse = {
  lost_report_id: 'L-100',
  searched_pool_size: 4,
  bounded_candidate_count: 2,
  search_latency_ms: 0.4,
  candidates: [
    {
      id: 'L-100__F-102',
      lost_report_id: 'L-100',
      found_report_id: 'F-102',
      found_category: 'Wallet',
      found_area: 'Library',
      found_hours_ago: 5,
      found_has_photo: true,
      score: 88,
      reasons: ['Same category: Wallet', 'Same campus area: Library'],
      signals: { category: 1, description: 0.8, time: 1, location: 1, visual: null },
      weights_used: { category: 0.17, description: 0.39, time: 0.22, location: 0.22 },
      verification_questions: ['Which small item is kept inside?'],
      dismissed: false,
      is_lead_only: true,
      privacy_lock_notice: 'Private until approved.',
    },
  ],
};

const SAMPLE_PICKUP: PickupStatusResponse = {
  id: 'PK-1',
  claim_id: 'CL-1',
  lost_report_id: 'L-100',
  found_report_id: 'F-102',
  found_category: 'Wallet',
  found_area: 'Library',
  state: 'pickup_arranged',
  pickup_token: 'FD-TEST-TOKEN-1234',
  qr_payload: 'findit://pickup?pickup_id=PK-1&token=FD-TEST-TOKEN-1234',
  expires_at: '2026-12-09T09:00:00Z',
  claimant_confirmed: false,
  staff_confirmed: false,
  redeemed: false,
  created_at: '2026-12-09T06:10:00Z',
};

async function runAxe(container: HTMLElement) {
  const results = await axe.run(container, {
    rules: {
      // Landmark check applies at full document shell; component-level tests wrap in main
      region: { enabled: false },
    },
  });
  expect(results.violations).toEqual([]);
}

describe('Automated WCAG 2.2 AA accessibility checks (axe-core)', () => {
  it('LoginScreen has zero axe violations', async () => {
    const { container } = render(
      <main>
        <LoginScreen onSignedIn={vi.fn()} />
      </main>,
    );
    await runAxe(container);
  });

  it('OverviewView has zero axe violations', async () => {
    const { container } = render(
      <main>
        <OverviewView
          userRole="student"
          overview={{
            found_count: 4,
            my_reports_total: 1,
            claim_attempts_remaining: 3,
            services: {
              firebase_auth: { label: 'Firebase Authentication', mode: 'demo_adapter', detail: 'Demo' },
            },
            events: [],
            notifications: [],
            claims_count: 0,
            pickups_count: 0,
          }}
          reports={[SAMPLE_REPORT]}
          selectedReport={SAMPLE_REPORT}
          bestScore={88}
          onSelectReport={vi.fn()}
          onNavigate={vi.fn()}
          onMarkNotificationRead={vi.fn()}
        />
      </main>,
    );
    await runAxe(container);
  });

  it('ReportView has zero axe violations', async () => {
    const { container } = render(
      <main>
        <ReportView
          token="tok"
          onReportCreated={vi.fn()}
          onAttributesConfirmed={vi.fn()}
          onToast={vi.fn()}
        />
      </main>,
    );
    await runAxe(container);
  });

  it('MatchesView has zero axe violations', async () => {
    const { container } = render(
      <main>
        <MatchesView
          token="tok"
          lostReport={SAMPLE_REPORT}
          matchData={SAMPLE_MATCHES}
          onStartClaim={vi.fn()}
          onRefreshMatches={vi.fn()}
          onToast={vi.fn()}
        />
      </main>,
    );
    await runAxe(container);
  });

  it('PickupView has zero axe violations', async () => {
    const { container } = render(
      <main>
        <PickupView
          token="tok"
          userRole="student"
          pickups={[SAMPLE_PICKUP]}
          onUpdated={vi.fn()}
          onToast={vi.fn()}
        />
      </main>,
    );
    await runAxe(container);
  });

  it('StaffView has zero axe violations', async () => {
    const { container } = render(
      <main>
        <StaffView
          token="tok"
          userRole="admin"
          claims={[]}
          abuseQueue={[]}
          onRefresh={vi.fn()}
          onToast={vi.fn()}
        />
      </main>,
    );
    await runAxe(container);
  });
});
