import type { StaffClaimSummary } from '../types/api';

interface StaffClaimCardProps {
  claim: StaffClaimSummary;
  noteValue: string;
  revealExact: boolean;
  photoUrls: Record<string, string>;
  onLoadPhoto: (reportId: string) => void;
  onChangeNote: (val: string) => void;
  onToggleRevealExact: (checked: boolean) => void;
  onDecision: (decision: 'approve' | 'dispute' | 'reject') => void;
}

export function StaffClaimCard({
  claim: c,
  noteValue,
  revealExact,
  photoUrls,
  onLoadPhoto,
  onChangeNote,
  onToggleRevealExact,
  onDecision,
}: StaffClaimCardProps) {
  return (
    <article className="glass card tilt" style={{ marginBottom: 16 }}>
      <h2 style={{ margin: '0 0 8px' }}>
        Claim {c.id} on {c.found_report_id}: {c.found_category} ({c.found_area})
      </h2>
      <div className="chips">
        <span className={`chip ${c.verification_band === 'consistent' ? 'ok' : 'no'}`}>
          {c.matched_answer_count} of {c.total_questions} private answers matched (
          {c.verification_band})
        </span>
        <span className="chip ok">Similarity lead: {c.similarity_score}/100</span>
        <span className="chip ok">Attempts used: {c.attempts_used}</span>
        <span className="chip no">State: {c.state}</span>
      </div>

      {(c.lost_description || c.found_description) && (
        <div className="two" style={{ marginTop: 10 }}>
          <div>
            <p className="mono">Lost report ({c.lost_report_id})</p>
            <p className="note">{c.lost_description || '—'}</p>
            {c.lost_color && <p className="note">Colour: {c.lost_color}</p>}
            {c.lost_has_photo && (
              <div style={{ marginTop: 8 }}>
                {photoUrls[c.lost_report_id] ? (
                  <img
                    src={photoUrls[c.lost_report_id]}
                    alt={`Lost item ${c.lost_report_id}`}
                    style={{ maxWidth: 180, borderRadius: 12, border: '1px solid var(--ls)' }}
                  />
                ) : (
                  <button
                    type="button"
                    className="pill ghost sm"
                    onClick={() => onLoadPhoto(c.lost_report_id)}
                  >
                    View lost photo
                  </button>
                )}
              </div>
            )}
          </div>
          <div>
            <p className="mono">Found report ({c.found_report_id})</p>
            <p className="note">{c.found_description || '—'}</p>
            {c.found_color && <p className="note">Colour: {c.found_color}</p>}
            {c.found_has_photo && (
              <div style={{ marginTop: 8 }}>
                {photoUrls[c.found_report_id] ? (
                  <img
                    src={photoUrls[c.found_report_id]}
                    alt={`Found item ${c.found_report_id}`}
                    style={{ maxWidth: 180, borderRadius: 12, border: '1px solid var(--ls)' }}
                  />
                ) : (
                  <button
                    type="button"
                    className="pill ghost sm"
                    onClick={() => onLoadPhoto(c.found_report_id)}
                  >
                    View found photo
                  </button>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {c.state === 'claim_review' || c.state === 'disputed' ? (
        <>
          <div style={{ marginTop: 10 }}>
            <label htmlFor={`note-${c.id}`}>Staff review note</label>
            <input
              id={`note-${c.id}`}
              type="text"
              value={noteValue}
              onChange={(e) => onChangeNote(e.target.value)}
              placeholder="Optional audit note (visible to staff)"
            />
          </div>

          <label className="lbl">
            <input
              type="checkbox"
              checked={revealExact}
              onChange={(e) => onToggleRevealExact(e.target.checked)}
            />
            <span>Reveal exact handoff location note to claimant upon approval</span>
          </label>

          <div className="acts2">
            <button type="button" className="pill solid sm" onClick={() => onDecision('approve')}>
              Approve handoff
            </button>
            <button type="button" className="pill ghost sm" onClick={() => onDecision('dispute')}>
              Mark disputed
            </button>
            <button type="button" className="pill danger sm" onClick={() => onDecision('reject')}>
              Reject claim
            </button>
          </div>
        </>
      ) : (
        <p className="note" style={{ marginTop: 8 }}>
          Decision recorded ({c.state}).
        </p>
      )}
    </article>
  );
}
