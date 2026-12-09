import { useEffect, useState, type CSSProperties, type FormEvent } from 'react';
import { api, ApiError } from '../api/client';
import {
  isFirebaseWebConfigured,
  isFrontendProductionRequested,
  signInWithFirebaseEmail,
} from '../api/firebaseAuth';
import { DEMO_PRESETS } from '../types/constants';
import type { SessionResponse } from '../types/api';

interface LoginScreenProps {
  onSignedIn: (session: SessionResponse) => void;
}

const TITLE_WORDS: Array<{ cls: string; letters: string[] }> = [
  { cls: 'w w0', letters: ['F', 'i', 'n', 'd'] },
  { cls: 'w w1', letters: ['I', 't'] },
  { cls: 'w w2', letters: ['D', 'e', 't', 'e', 'c', 't', 'i', 'v', 'e'] },
];

function DemoPresetFooter({
  onSelectPreset,
}: {
  onSelectPreset: (email: string, persona: 'student' | 'staff' | 'admin') => void;
}) {
  return (
    <div className="demo-foot">
      <p className="note" role="note">
        <strong>DEMO MODE:</strong> Synthetic accounts only (no Google Cloud services connected). Roles
        are verified server-side.
      </p>
      <div className="demo-pills" aria-label="Quick-fill demo account">
        {DEMO_PRESETS.map((preset) => (
          <button
            key={preset.email}
            type="button"
            className="pill ghost mini"
            onClick={() => onSelectPreset(preset.email, preset.persona)}
          >
            {preset.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function formatLoginError(err: unknown): string {
  if (err instanceof ApiError || err instanceof Error) return err.message;
  return 'Sign-in failed. Verify the backend API is running.';
}

async function authenticateUser(
  email: string,
  password: string,
  persona: 'student' | 'staff' | 'admin',
  isProdConfigured: boolean,
): Promise<SessionResponse> {
  if (!isProdConfigured) {
    return api.demoLogin(email, password, persona);
  }
  const idToken = await signInWithFirebaseEmail(email, password);
  const user = await api.getMe(idToken);
  return { access_token: idToken, token_type: 'bearer', user, app_env: 'production' };
}

function LoginTitle() {
  let letterIdx = 0;
  return (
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
  );
}

const PERSONA_OPTIONS: Array<['student' | 'staff' | 'admin', string]> = [
  ['student', 'Student'],
  ['staff', 'Campus staff'],
  ['admin', 'Admin'],
];

function PersonaFieldset({
  persona,
  onChange,
}: {
  persona: 'student' | 'staff' | 'admin';
  onChange: (next: 'student' | 'staff' | 'admin') => void;
}) {
  return (
    <fieldset>
      <legend>Sign in as</legend>
      <div className="seg">
        {PERSONA_OPTIONS.map(([val, label]) => (
          <label key={val}>
            <input
              type="radio"
              name="persona"
              value={val}
              checked={persona === val}
              onChange={() => onChange(val)}
            />
            <span>{label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function validateLoginInputs(email: string, password: string, envMismatch: boolean): string {
  if (!/^\S+@\S+\.\S+$/.test(email.trim())) return 'Enter a valid email address like student@demo.campus.';
  if (password.length < 4) return 'Password must be at least 4 characters.';
  if (envMismatch) return 'Production configuration is incomplete. Demo fallback is disabled.';
  return '';
}

function useBackendEnv(): 'demo' | 'production' | null {
  const [backendEnv, setBackendEnv] = useState<'demo' | 'production' | null>(null);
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
  return backendEnv;
}

function LoginModeFooter({
  showDemoControls,
  onSelectPreset,
}: {
  showDemoControls: boolean;
  onSelectPreset: (email: string, persona: 'student' | 'staff' | 'admin') => void;
}) {
  if (!showDemoControls) {
    return (
      <p className="note" role="note">
        <strong>PRODUCTION MODE:</strong> Protected by Firebase Authentication. Role authority is
        verified server-side.
      </p>
    );
  }
  return <DemoPresetFooter onSelectPreset={onSelectPreset} />;
}

function EnvMismatchBanner({
  visible,
  backendEnv,
}: {
  visible: boolean;
  backendEnv: 'demo' | 'production' | null;
}) {
  if (!visible) return null;
  return (
    <div className="alert-banner compact" role="alert">
      <strong>Production Mode Misconfigured:</strong> Backend is{' '}
      <code>{backendEnv ?? 'unreachable'}</code>, but Firebase web config is missing. Demo fallback
      is disabled.
    </div>
  );
}

export function LoginScreen({ onSignedIn }: LoginScreenProps) {
  const isProdRequested = isFrontendProductionRequested();
  const isProdConfigured = isFirebaseWebConfigured();
  const backendEnv = useBackendEnv();
  const [email, setEmail] = useState(isProdRequested ? '' : 'student@demo.campus');
  const [password, setPassword] = useState(isProdRequested ? '' : 'demo-only');
  const [persona, setPersona] = useState<'student' | 'staff' | 'admin'>('student');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const envMismatch =
    (backendEnv === 'production' && !isProdConfigured) || (isProdRequested && !isProdConfigured);
  const showDemoControls = !isProdRequested && !envMismatch;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const validationErr = validateLoginInputs(email, password, envMismatch);
    setError(validationErr);
    if (validationErr) return;

    setSubmitting(true);
    try {
      onSignedIn(await authenticateUser(email.trim(), password, persona, isProdConfigured));
    } catch (err) {
      setError(formatLoginError(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="login-shell" aria-labelledby="login-title">
      <div className="lg">
        <p className="mono">PS 01 — The Lost &amp; Found Detective</p>
        <LoginTitle />
        <p className="lede">
          Report what you lost or found. We search for matches, you prove it’s yours, and campus
          staff hand it back.
        </p>

        <form className="glass card login-form" id="lf" onSubmit={handleSubmit} noValidate>
          <EnvMismatchBanner visible={envMismatch} backendEnv={backendEnv} />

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

          {showDemoControls && <PersonaFieldset persona={persona} onChange={setPersona} />}

          {error && (
            <p className="err on" id="login-err" role="alert">
              Error: {error}
            </p>
          )}

          <button className="pill solid" type="submit" disabled={submitting || envMismatch}>
            {submitting ? 'Signing in…' : 'Sign in'}
          </button>

          <LoginModeFooter
            showDemoControls={showDemoControls}
            onSelectPreset={(presetEmail, presetPersona) => {
              setEmail(presetEmail);
              setPassword('demo-only');
              setPersona(presetPersona);
              setError('');
            }}
          />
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
