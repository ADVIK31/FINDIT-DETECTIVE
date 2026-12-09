import type { ReportOwnerView } from '../types/api';

interface ReportAttributesPanelProps {
  report: ReportOwnerView;
  scanActive: boolean;
  editColor: string;
  editMaterial: string;
  editFeature: string;
  confirming: boolean;
  onChangeColor: (val: string) => void;
  onChangeMaterial: (val: string) => void;
  onChangeFeature: (val: string) => void;
  onConfirm: () => void;
}

export function ReportAttributesPanel({
  report,
  scanActive,
  editColor,
  editMaterial,
  editFeature,
  confirming,
  onChangeColor,
  onChangeMaterial,
  onChangeFeature,
  onConfirm,
}: ReportAttributesPanelProps) {
  return (
    <div
      className={scanActive ? 'glass card scan on' : 'glass card scan'}
      style={{ marginTop: 16 }}
      aria-live="polite"
    >
      <h2>What we picked up</h2>
      <p className="note">
        Source: <strong>{report.extracted_attributes.source}</strong> (model latency:{' '}
        {report.extracted_attributes.model_latency_ms} ms). Suggestions only — edit any inaccurate
        detail before searching.
      </p>
      {report.extracted_attributes.warning && (
        <div className="alert-banner" role="status" style={{ marginTop: 10 }}>
          {report.extracted_attributes.warning}
        </div>
      )}

      <div className="chips">
        <span className="chip ok">Category: {report.category}</span>
        <span
          className={`chip ${
            report.extracted_attributes.color_confidence >= 0.5 ? 'ok' : 'no'
          }`}
        >
          Colour confidence: {Math.round(report.extracted_attributes.color_confidence * 100)}%
        </span>
        <span className="chip ok">Photo: {report.has_photo ? 'sanitized & private' : 'none'}</span>
      </div>

      <div className="form" style={{ marginTop: 12 }}>
        <div>
          <label htmlFor="edit-col">Colour</label>
          <input
            id="edit-col"
            type="text"
            maxLength={30}
            value={editColor}
            onChange={(e) => onChangeColor(e.target.value)}
          />
        </div>
        <div>
          <label htmlFor="edit-mat">Material or brand</label>
          <input
            id="edit-mat"
            type="text"
            maxLength={40}
            value={editMaterial}
            onChange={(e) => onChangeMaterial(e.target.value)}
          />
        </div>
        <div>
          <label htmlFor="edit-feat">Distinctive feature</label>
          <input
            id="edit-feat"
            type="text"
            maxLength={80}
            value={editFeature}
            onChange={(e) => onChangeFeature(e.target.value)}
          />
        </div>
      </div>

      <div className="acts2">
        <button type="button" className="pill solid" onClick={onConfirm} disabled={confirming}>
          {confirming ? 'Searching matches…' : 'Confirm and find matches'}
        </button>
      </div>
    </div>
  );
}
