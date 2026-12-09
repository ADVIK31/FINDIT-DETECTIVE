import { useEffect, useState, type FormEvent } from 'react';
import { api, ApiError } from '../api/client';
import type {
  CampusArea,
  ItemCategory,
  LocationPrecision,
  ReportOwnerView,
  ReportType,
} from '../types/api';

interface ReportViewProps {
  token: string;
  onReportCreated: (report: ReportOwnerView) => void;
  onAttributesConfirmed: (report: ReportOwnerView) => void;
  onToast: (msg: string) => void;
}

const CATEGORIES: ItemCategory[] = [
  'Wallet',
  'Backpack',
  'Keys',
  'Phone',
  'ID card',
  'Laptop',
  'Water bottle',
  'Umbrella',
  'Other',
];

const AREAS: CampusArea[] = [
  'Library',
  'Main block',
  'Canteen',
  'Hostel court',
  'Sports ground',
  'Science block',
  'Admin building',
];

export function ReportView({
  token,
  onReportCreated,
  onAttributesConfirmed,
  onToast,
}: ReportViewProps) {
  const [reportType, setReportType] = useState<ReportType>('Lost');
  const [category, setCategory] = useState<ItemCategory>('Wallet');
  const [description, setDescription] = useState('');
  const [hoursAgo, setHoursAgo] = useState('24');
  const [area, setArea] = useState<CampusArea>('Library');
  const [precision, setPrecision] = useState<LocationPrecision>('area_only');
  const [exactNote, setExactNote] = useState('');
  const [q1, setQ1] = useState('Which small item is kept inside?');
  const [a1, setA1] = useState('');
  const [q2, setQ2] = useState('What distinctive mark or colour stands out?');
  const [a2, setA2] = useState('');
  const [photoFile, setPhotoFile] = useState<File | null>(null);

  const [descErr, setDescErr] = useState('');
  const [photoErr, setPhotoErr] = useState('');
  const [serverErr, setServerErr] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const [pendingReview, setPendingReview] = useState<ReportOwnerView | null>(null);
  const [scanActive, setScanActive] = useState(false);
  const [editColor, setEditColor] = useState('');
  const [editMaterial, setEditMaterial] = useState('');
  const [editFeature, setEditFeature] = useState('');
  const [confirming, setConfirming] = useState(false);

  useEffect(() => {
    document.getElementById('h-report')?.focus({ preventScroll: true });
  }, []);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setDescErr('');
    setPhotoErr('');
    setServerErr('');

    let hasError = false;
    if (description.trim().length < 12) {
      setDescErr('Describe the item in at least 12 characters.');
      hasError = true;
    }
    if (photoFile) {
      if (!/^image\/(jpeg|png|webp)$/.test(photoFile.type)) {
        setPhotoErr('Use a JPG, PNG, or WebP image.');
        hasError = true;
      } else if (photoFile.size > 5 * 1024 * 1024) {
        setPhotoErr('Image exceeds 5 MB. Choose a smaller file.');
        hasError = true;
      }
    }
    if (hasError) return;

    const fd = new FormData();
    fd.append('report_type', reportType);
    fd.append('category', category);
    fd.append('description', description.trim());
    fd.append('hours_ago', hoursAgo);
    fd.append('area', area);
    fd.append('location_precision', precision);
    fd.append('exact_location_note', exactNote.trim());
    if (reportType === 'Found') {
      fd.append('verification_question_1', q1.trim());
      fd.append('verification_answer_1', a1.trim());
      fd.append('verification_question_2', q2.trim());
      fd.append('verification_answer_2', a2.trim());
    }
    if (photoFile) {
      fd.append('photo', photoFile);
    }

    setSubmitting(true);
    try {
      const created = await api.submitReport(token, fd);
      onReportCreated(created);
      if (created.report_type === 'Found') {
        onToast('Found item recorded privately for matching.');
        setDescription('');
        setExactNote('');
        setA1('');
        setA2('');
        setPhotoFile(null);
      } else {
        setPendingReview(created);
        setScanActive(true);
        window.setTimeout(() => setScanActive(false), 1500);
        setEditColor(created.extracted_attributes.color);
        setEditMaterial(created.extracted_attributes.material_or_brand);
        setEditFeature(created.extracted_attributes.distinctive_feature);
        onToast('Report validated. Review extracted attributes before matching.');
      }
    } catch (err) {
      setServerErr(err instanceof ApiError ? err.message : 'Unable to submit report.');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleConfirmAttributes() {
    if (!pendingReview) return;
    setConfirming(true);
    try {
      const updated = await api.updateAttributes(token, pendingReview.id, {
        color: editColor,
        material_or_brand: editMaterial,
        distinctive_feature: editFeature,
      });
      setPendingReview(null);
      setDescription('');
      setExactNote('');
      setPhotoFile(null);
      onAttributesConfirmed(updated);
    } catch (err) {
      setServerErr(err instanceof ApiError ? err.message : 'Failed to update attributes.');
    } finally {
      setConfirming(false);
    }
  }

  return (
    <section aria-labelledby="h-report">
      <p className="mono">New report</p>
      <h1 className="page-h" id="h-report" tabIndex={-1}>
        Tell us what happened
      </h1>

      <form className="glass card form" onSubmit={handleSubmit} noValidate>
        <fieldset>
          <legend>Report type</legend>
          <div className="seg">
            <label>
              <input
                type="radio"
                name="reportType"
                value="Lost"
                checked={reportType === 'Lost'}
                onChange={() => setReportType('Lost')}
              />
              <span>I lost something</span>
            </label>
            <label>
              <input
                type="radio"
                name="reportType"
                value="Found"
                checked={reportType === 'Found'}
                onChange={() => setReportType('Found')}
              />
              <span>I found something</span>
            </label>
          </div>
        </fieldset>

        <div>
          <label htmlFor="rep-cat">Item category</label>
          <select
            id="rep-cat"
            value={category}
            onChange={(e) => setCategory(e.target.value as ItemCategory)}
          >
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </div>

        <div className="full">
          <label htmlFor="rep-desc">Describe it in your own words</label>
          <textarea
            id="rep-desc"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Black leather wallet, worn corner. Keep private details (like ID numbers or what is inside) out of the public description."
            aria-invalid={Boolean(descErr)}
            aria-describedby={descErr ? 'err-desc' : 'note-desc'}
          />
          <p className="note" id="note-desc">
            Long numbers and email addresses are automatically redacted before storage and model calls.
          </p>
          {descErr && (
            <p className="err on" id="err-desc" role="alert">
              Error: {descErr}
            </p>
          )}
        </div>

        <div>
          <label htmlFor="rep-when">Time window</label>
          <select id="rep-when" value={hoursAgo} onChange={(e) => setHoursAgo(e.target.value)}>
            <option value="4">Within the last 6 hours</option>
            <option value="24">Within the last 24 hours</option>
            <option value="48">Within the last 2 days</option>
            <option value="72">Within the last 3 days</option>
          </select>
        </div>

        <div>
          <label htmlFor="rep-area">Campus area</label>
          <select
            id="rep-area"
            value={area}
            onChange={(e) => setArea(e.target.value as CampusArea)}
          >
            {AREAS.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>
        </div>

        <div className="full">
          <label htmlFor="rep-prec">Location precision</label>
          <select
            id="rep-prec"
            value={precision}
            onChange={(e) => setPrecision(e.target.value as LocationPrecision)}
            aria-describedby="note-prec"
          >
            <option value="area_only">Area only (recommended)</option>
            <option value="building">Building</option>
            <option value="exact_spot">Exact spot (kept private until approved handoff)</option>
          </select>
          <p className="note" id="note-prec">
            We ask for location only to narrow the search. Match cards only display the coarse campus
            area.
          </p>
        </div>

        {precision !== 'area_only' && (
          <div className="full">
            <label htmlFor="rep-exact">Private exact spot note (staff &amp; approved handoff only)</label>
            <input
              id="rep-exact"
              type="text"
              maxLength={160}
              value={exactNote}
              onChange={(e) => setExactNote(e.target.value)}
              placeholder="e.g. Second floor reading table near north window"
            />
          </div>
        )}

        {reportType === 'Found' && (
          <fieldset className="full">
            <legend>Private ownership verification (stored server-side only)</legend>
            <p className="note" style={{ marginBottom: 10 }}>
              Expected answers stay in protected server storage and are never exposed to the browser or
              AI model.
            </p>
            <div className="two">
              <div>
                <label htmlFor="rep-q1">Private question 1</label>
                <input
                  id="rep-q1"
                  type="text"
                  value={q1}
                  onChange={(e) => setQ1(e.target.value)}
                />
                <label htmlFor="rep-a1" style={{ marginTop: 8 }}>
                  Expected keyword 1
                </label>
                <input
                  id="rep-a1"
                  type="text"
                  value={a1}
                  onChange={(e) => setA1(e.target.value)}
                  placeholder="e.g. bus pass"
                />
              </div>
              <div>
                <label htmlFor="rep-q2">Private question 2</label>
                <input
                  id="rep-q2"
                  type="text"
                  value={q2}
                  onChange={(e) => setQ2(e.target.value)}
                />
                <label htmlFor="rep-a2" style={{ marginTop: 8 }}>
                  Expected keyword 2
                </label>
                <input
                  id="rep-a2"
                  type="text"
                  value={a2}
                  onChange={(e) => setA2(e.target.value)}
                  placeholder="e.g. sticker"
                />
              </div>
            </div>
          </fieldset>
        )}

        <div className="full">
          <label htmlFor="rep-photo">Photo (optional: JPG, PNG, or WebP under 5 MB; EXIF stripped)</label>
          <input
            id="rep-photo"
            type="file"
            accept="image/jpeg,image/png,image/webp"
            aria-invalid={Boolean(photoErr)}
            aria-describedby={photoErr ? 'err-photo' : undefined}
            onChange={(e) => setPhotoFile(e.target.files?.[0] ?? null)}
          />
          {photoErr && (
            <p className="err on" id="err-photo" role="alert">
              Error: {photoErr}
            </p>
          )}
        </div>

        {serverErr && (
          <p className="err on full" role="alert">
            Error: {serverErr}
          </p>
        )}

        <div className="full">
          <button className="pill solid" type="submit" disabled={submitting}>
            {submitting ? 'Validating & analysing…' : 'Submit report'}
          </button>
        </div>
      </form>

      {pendingReview && (
        <div
          className={scanActive ? 'glass card scan on' : 'glass card scan'}
          style={{ marginTop: 16 }}
          aria-live="polite"
        >
          <h2>What we picked up</h2>
          <p className="note">
            Source: <strong>{pendingReview.extracted_attributes.source}</strong> (model latency:{' '}
            {pendingReview.extracted_attributes.model_latency_ms} ms). Suggestions only — edit any
            inaccurate detail before searching.
          </p>
          {pendingReview.extracted_attributes.warning && (
            <div className="alert-banner" role="status" style={{ marginTop: 10 }}>
              {pendingReview.extracted_attributes.warning}
            </div>
          )}

          <div className="chips">
            <span className="chip ok">Category: {pendingReview.category}</span>
            <span
              className={`chip ${
                pendingReview.extracted_attributes.color_confidence >= 0.5 ? 'ok' : 'no'
              }`}
            >
              Colour confidence:{' '}
              {Math.round(pendingReview.extracted_attributes.color_confidence * 100)}%
            </span>
            <span className="chip ok">
              Photo: {pendingReview.has_photo ? 'sanitized & private' : 'none'}
            </span>
          </div>

          <div className="form" style={{ marginTop: 12 }}>
            <div>
              <label htmlFor="edit-col">Colour</label>
              <input
                id="edit-col"
                type="text"
                maxLength={30}
                value={editColor}
                onChange={(e) => setEditColor(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="edit-mat">Material or brand</label>
              <input
                id="edit-mat"
                type="text"
                maxLength={40}
                value={editMaterial}
                onChange={(e) => setEditMaterial(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="edit-feat">Distinctive feature</label>
              <input
                id="edit-feat"
                type="text"
                maxLength={80}
                value={editFeature}
                onChange={(e) => setEditFeature(e.target.value)}
              />
            </div>
          </div>

          <div className="acts2">
            <button
              type="button"
              className="pill solid"
              onClick={handleConfirmAttributes}
              disabled={confirming}
            >
              {confirming ? 'Searching matches…' : 'Confirm and find matches'}
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
