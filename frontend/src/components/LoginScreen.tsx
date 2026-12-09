import { useEffect, useState, type CSSProperties, type FormEvent } from 'react';
import { api, ApiError } from '../api/client';
import {
  isFirebaseWebConfigured,
  isFrontendProductionRequested,
  signInWithFirebaseEmail,
} from '../api/firebaseAuth';
import type { SessionResponse } from '../types/api';

interface LoginScreenProps {
  onSignedIn: (session: SessionResponse) => void;
}

const DEMO_PRESETS = [
  { label: 'Student 1', email: 'student@demo.campus', persona: 'student' },
  { label: 'Student 2', email: 'student2@demo.campus', persona: 'student' },
  { label: 'Campus Staff', email: 'staff@demo.campus', persona: 'staff' },
  { label: 'Admin', email: 'admin@demo.campus', persona: 'admin' },
] as const;

const TITLE_WORDS: Array<{ cls: string; letters: string[] }> = [
  { cls: 'w w0', letters: ['F', 'i', 'n', 'd'] },
  { cls: 'w w1', letters: ['I', 't'] },
  { cls: 'w w2', letters: ['D', 'e', 't', 'e', 'c', 't', 'i', 'v', 'e'] },
];

export function LoginScreen({ onSignedIn }: LoginScreenProps) {
  const isProdRequested = isFrontendProductionRequested();
  const isProdConfigured = isFirebaseWebConfigured();
  const [backendEnv, setBackendEnv] = useState<'demo' | 'production' | null>(null);
  const [email, setEmail] = useState(isProdRequested ? '' : 'student@demo.campus');
  const [password, setPassword] = useState(isProdRequested ? '' : 'demo-only');
  const [persona, setPersona] = useState<'student' | 'staff' | 'admin'>('student');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let active = true;
    api
      .getHealth()
      .then((h) => {
        if (active && (h.app_env === 'demo' || h.app_env === 'production')) {
          setBackendEnv(h.app_env);
        }
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  const envMismatch =
    (backendEnv === 'production' && !isProdConfigured) || (isProdRequested && !isProdConfigured);
  const showDemoControls = !isProdRequested && !envMismatch;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError('');
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) {
      setError('Enter a valid email address like student@demo.campus.');
      return;
    }
    if (password.length < 4) {
      setError('Password must be at least 4 characters.');
      return;
    }

    setSubmitting(true);
    try {
      if (envMismatch) {
        setError('Production configuration is incomplete. Demo fallback is disabled.');
        return;
      }
      if (isProdConfigured) {
        const idToken = await signInWithFirebaseEmail(email.trim(), password);
        const user = await api.getMe(idToken);
        onSignedIn({
          access_token: idToken,
          token_type: 'bearer',
          user,
          app_env: 'production',
        });
      } else {
        const session = await api.demoLogin(email.trim(), password, persona);
        onSignedIn(session);
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError('Sign-in failed. Verify the backend API is running.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  let letterIdx = 0;

  return (
    <section className="login-shell" aria-labelledby="login-title">
      <div className="lg">
        <p className="mono">PS 01 — The Lost &amp; Found Detective</p>
        <h1 className="name" id="login-title" aria-label="Find It Detective">
          {TITLE_WORDS.map((word) => (
            <span key={word.cls} className={word.cls}>
              {word.letters.map((ch) => {
                const i = letterIdx++;
                return (
                  <span
                    key={`${word.cls}-${i}`}
                    className="l"
                    style={{ '--i': i } as CSSProperties}
                    aria-hidden="true"
                  >
                    {ch}
                  </span>
                );
              })}
            </span>
          ))}
        </h1>
        <p className="lede">
          Report what you lost or found. We search for matches, you prove it’s yours, and campus
          staff hand it back.
        </p>

        <form className="glass card login-form" id="lf" onSubmit={handleSubmit} noValidate>
          {envMismatch && (
            <div className="alert-banner compact" role="alert">
              <strong>Production Mode Misconfigured:</strong> Backend is{' '}
              <code>{backendEnv ?? 'unreachable'}</code>, but Firebase web config is missing. Demo
              fallback is disabled.
            </div>
          )}

          <div>
            <label htmlFor="login-email">Email</label>
            <input
              id="login-email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="username"
              aria-invalid={Boolean(error)}
              aria-describedby={error ? 'login-err' : undefined}
            />
          </div>

          <div>
            <label htmlFor="login-pw">Password</label>
            <input
              id="login-pw"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
            />
          </div>

          {showDemoControls && (
            <fieldset>
              <legend>Sign in as</legend>
              <div className="seg">
                <label>
                  <input
                    type="radio"
                    name="persona"
                    value="student"
                    checked={persona === 'student'}
                    onChange={() => setPersona('student')}
                  />
                  <span>Student</span>
                </label>
                <label>
                  <input
                    type="radio"
                    name="persona"
                    value="staff"
                    checked={persona === 'staff'}
                    onChange={() => setPersona('staff')}
                  />
                  <span>Campus staff</span>
                </label>
                <label>
                  <input
                    type="radio"
                    name="persona"
                    value="admin"
                    checked={persona === 'admin'}
                    onChange={() => setPersona('admin')}
                  />
                  <span>Admin</span>
                </label>
              </div>
            </fieldset>
          )}

          {error && (
            <p className="err on" id="login-err" role="alert">
              Error: {error}
            </p>
          )}

          <button className="pill solid" type="submit" disabled={submitting || envMismatch}>
            {submitting ? 'Signing in…' : 'Sign in'}
          </button>

          {showDemoControls ? (
            <div className="demo-foot">
              <p className="note" role="note">
                <strong>DEMO MODE:</strong> Synthetic accounts only (no Google Cloud services
                connected). Roles are verified server-side.
              </p>
              <div className="demo-pills" aria-label="Quick-fill demo account">
                {DEMO_PRESETS.map((preset) => (
                  <button
                    key={preset.email}
                    type="button"
                    className="pill ghost mini"
                    onClick={() => {
                      setEmail(preset.email);
                      setPassword('demo-only');
                      setPersona(preset.persona);
                      setError('');
                    }}
                  >
                    {preset.label}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <p className="note" role="note">
              <strong>PRODUCTION MODE:</strong> Protected by Firebase Authentication. Role authority
              is verified server-side.
            </p>
          )}
        </form>
      </div>

      <div className="band" aria-hidden="true">
        <div className="track">
          {[0, 1, 2, 3].map((k) => (
            <span key={k}>
              Lost wallet <i /> Found keys <i /> Claim review <i /> Pickup code <i /> Returned <i />
            </span>
          ))}
        </div>
      </div>
    </section>
  );
}
