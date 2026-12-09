import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';

describe('FindIt Detective UI flows & validation', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('validates sign-in email and signs in via demo API', async () => {
    const fetchMock = vi.fn(async (url: RequestInfo | URL) => {
      const s = String(url);
      if (s.includes('/healthz')) {
        return new Response(
          JSON.stringify({ status: 'ok', app_env: 'demo', services: {} }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (s.includes('/api/auth/demo-login')) {
        return new Response(
          JSON.stringify({
            access_token: 'tok-123',
            token_type: 'bearer',
            app_env: 'demo',
            user: {
              uid: 'demo-student-1',
              email: 'student@demo.campus',
              display_name: 'Maya Chen (Demo Student)',
              role: 'student',
              auth_provider: 'demo',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (s.includes('/api/overview')) {
        return new Response(
          JSON.stringify({
            found_count: 4,
            my_reports_total: 0,
            claim_attempts_remaining: 3,
            services: {
              firebase_auth: { label: 'Firebase Authentication', mode: 'demo_adapter', detail: 'Demo' },
            },
            events: [],
            notifications: [],
            claims_count: 0,
            pickups_count: 0,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (s.includes('/api/reports')) {
        return new Response(
          JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (s.includes('/api/pickups')) {
        return new Response(JSON.stringify([]), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 404 });
    });
    vi.stubGlobal('fetch', fetchMock);

    const user = userEvent.setup();
    render(<App />);

    const emailInput = screen.getByLabelText(/email/i);
    await user.clear(emailInput);
    await user.type(emailInput, 'not-an-email');
    await user.click(screen.getByRole('button', { name: /sign in/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/valid email/i);

    await user.click(screen.getByRole('button', { name: /student 1/i }));
    await user.click(screen.getByRole('button', { name: /sign in/i }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /where your item stands/i })).toBeInTheDocument();
    });
    expect(screen.queryByRole('button', { name: /staff queue/i })).not.toBeInTheDocument();
    expect(screen.getByText(/Firebase Authentication: Demo adapter/i)).toBeInTheDocument();
  });

  it('validates report description length before API submission', async () => {
    const fetchMock = vi.fn(async (url: RequestInfo | URL) => {
      const s = String(url);
      if (s.includes('/healthz')) {
        return new Response(
          JSON.stringify({ status: 'ok', app_env: 'demo', services: {} }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (s.includes('/api/auth/demo-login')) {
        return new Response(
          JSON.stringify({
            access_token: 'tok-123',
            token_type: 'bearer',
            app_env: 'demo',
            user: {
              uid: 'demo-student-1',
              email: 'student@demo.campus',
              display_name: 'Maya Chen',
              role: 'student',
              auth_provider: 'demo',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (s.includes('/api/overview')) {
        return new Response(
          JSON.stringify({
            found_count: 4,
            my_reports_total: 0,
            claim_attempts_remaining: 3,
            services: {},
            events: [],
            notifications: [],
            claims_count: 0,
            pickups_count: 0,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (s.includes('/api/reports')) {
        return new Response(
          JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response(JSON.stringify([]), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    });
    vi.stubGlobal('fetch', fetchMock);

    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole('button', { name: /sign in/i }));
    await user.click(await screen.findByRole('button', { name: /^report$/i }));

    await user.type(await screen.findByLabelText(/describe it/i), 'too short');
    await user.click(screen.getByRole('button', { name: /submit report/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/at least 12 characters/i);
  });

  it('disables demo login when VITE_APP_ENV=production is incomplete', async () => {
    vi.stubEnv('VITE_APP_ENV', 'production');
    vi.stubEnv('VITE_FIREBASE_API_KEY', '');
    vi.stubEnv('VITE_FIREBASE_PROJECT_ID', '');
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ status: 'ok', app_env: 'production', services: {} }), { status: 200 })),
    );

    render(<App />);
    expect(await screen.findByRole('alert')).toHaveTextContent(/Production Mode Misconfigured/i);
    expect(screen.queryByRole('button', { name: 'Student 1' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /sign in/i })).toBeDisabled();
    vi.unstubAllEnvs();
  });

  it('activates clearly labeled static demo mode when static host returns 404 HTML', async () => {
    window.sessionStorage.clear();
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('<!DOCTYPE html><title>Page not found</title>', { status: 404, headers: { 'Content-Type': 'text/html' } })),
    );

    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole('button', { name: /sign in/i }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /where your item stands/i })).toBeInTheDocument();
    });
    expect(screen.getAllByText(/Static browser demo/i).length).toBeGreaterThan(0);
  });
});
