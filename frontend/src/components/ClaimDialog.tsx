import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api, ApiError } from '../api/client';
import type { ClaimPublicResponse, MatchCandidate } from '../types/api';

interface ClaimDialogProps {
  token: string;
  appEnv: 'demo' | 'production';
  candidate: MatchCandidate | null;
  attemptsRemaining: number;
  onClose: () => void;
  onClaimSubmitted: (claim: ClaimPublicResponse) => void;
}

export function ClaimDialog({
  token,
  appEnv,
  candidate,
  attemptsRemaining,
  onClose,
  onClaimSubmitted,
}: ClaimDialogProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const triggerRef = useRef<HTMLElement | null>(null);
  const questions =
    candidate && candidate.verification_questions.length > 0
      ? candidate.verification_questions
      : ['Describe a non-public detail that proves this item belongs to you.'];

  const [answers, setAnswers] = useState<string[]>(questions.map(() => ''));
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    setAnswers(questions.map(() => ''));
    setError('');
    const el = dialogRef.current;
    if (candidate) {
      triggerRef.current = document.activeElement as HTMLElement | null;
      if (el) {
        if (typeof el.showModal === 'function' && !el.open) {
          el.showModal();
        } else {
          el.setAttribute('open', 'true');
        }
      }
    } else {
      if (el?.open) el.close();
      triggerRef.current?.focus();
    }
  }, [candidate]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!candidate) return null;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!candidate) return;
    setError('');
    if (answers.every((a) => !a.trim())) {
      setError('Enter at least one verification answer from memory.');
      return;
    }

    setSubmitting(true);
    try {
      const claim = await api.submitClaim(token, {
        lost_report_id: candidate.lost_report_id,
        found_report_id: candidate.found_report_id,
        answers,
      });
      onClaimSubmitted(claim);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Claim verification failed.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <dialog ref={dialogRef} aria-labelledby="claim-dlg-title" onCancel={onClose}>
      <form onSubmit={handleSubmit} noValidate>
        <h2 id="claim-dlg-title" style={{ margin: 0, font: '400 28px/1.15 var(--hd)' }}>
          Prove it’s yours ({candidate.found_report_id})
        </h2>
        <p className="note">
          Answer from memory. Expected answers are stored on the server only and never sent to your
          browser or AI model. Attempts remaining: <strong>{attemptsRemaining}</strong>.
        </p>

        {questions.map((q, idx) => (
          <div key={q}>
            <label htmlFor={`claim-q-${idx}`}>{q}</label>
            <input
              id={`claim-q-${idx}`}
              type="text"
              autoComplete="off"
              value={answers[idx] ?? ''}
              onChange={(e) => {
                const next = [...answers];
                next[idx] = e.target.value;
                setAnswers(next);
              }}
            />
          </div>
        ))}

        {error && (
          <p className="err on" role="alert">
            Error: {error}
          </p>
        )}

        {appEnv === 'demo' && (
          <details className="note">
            <summary>Demo judge walkthrough guide (omitted in production)</summary>
            <p style={{ margin: '6px 0 0' }}>
              For seeded demo cases, check the README demo script (e.g. F-102 wallet: <code>ticket</code>{' '}
              and <code>left</code>; F-117 backpack: <code>laptop</code> and <code>red</code>). These
              expected values are never returned by the API.
            </p>
          </details>
        )}

        <div className="acts2">
          <button type="submit" className="pill solid sm" disabled={submitting}>
            {submitting ? 'Checking…' : 'Send claim'}
          </button>
          <button type="button" className="pill ghost sm" onClick={onClose}>
            Cancel
          </button>
        </div>
      </form>
    </dialog>
  );
}
