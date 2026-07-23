import { useState } from "react";

function formatBytes(bytes) {
  if (!bytes && bytes !== 0) return "--";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let unitIndex = 0;
  while (value >= 1024 && unitIndex < units.length - 1) {
    value /= 1024;
    unitIndex += 1;
  }
  return `${value.toFixed(value >= 10 || unitIndex === 0 ? 0 : 1)} ${units[unitIndex]}`;
}

function formatTimestamp(value) {
  try {
    return new Intl.DateTimeFormat("en-IN", {
      dateStyle: "medium",
      timeStyle: "short",
    }).format(new Date(value));
  } catch {
    return value;
  }
}

function scoreTone(score) {
  if ((score ?? 0) > 70) return "good";
  if ((score ?? 0) >= 40) return "warn";
  return "bad";
}

export default function VersionTimeline({
  versions,
  currentVersion,
  onLoad,
  onRestore,
  onSaveNote,
  loading,
}) {
  const [editingVersion, setEditingVersion] = useState(null);
  const [noteDraft, setNoteDraft] = useState("");

  const startEditing = (version) => {
    setEditingVersion(version.versionNumber);
    setNoteDraft(version.note || "");
  };

  const submitNote = async (versionNumber) => {
    await onSaveNote(versionNumber, noteDraft);
    setEditingVersion(null);
    setNoteDraft("");
  };

  return (
    <div className="feature-card">
      <div className="card-title-row">
        <h3>Version history</h3>
        {loading ? <span className="doc-chip">Refreshing...</span> : null}
      </div>
      {versions.length ? (
        <div className="timeline-list">
          {versions.map((version) => (
            <div
              key={version.id}
              className={`timeline-item ${currentVersion === version.versionNumber ? "current" : ""}`}
            >
              <div className="timeline-head">
                <span className="version-pill">v{version.versionNumber}</span>
                <span className={`operation-pill ${version.operationColor || "gray"}`}>{version.operation}</span>
                {version.isCurrent ? <span className="current-pill">Current</span> : null}
              </div>
              <div className="timeline-meta">{formatTimestamp(version.createdAt)}</div>
              <div className="timeline-meta">{formatBytes(version.fileSize)}</div>
              {editingVersion === version.versionNumber ? (
                <div className="note-editor">
                  <textarea
                    rows="2"
                    value={noteDraft}
                    onChange={(event) => setNoteDraft(event.target.value)}
                    placeholder="Add a note for this version"
                  />
                  <div className="queue-actions">
                    <button className="text-link" onClick={() => submitNote(version.versionNumber)}>
                      Save note
                    </button>
                    <button className="text-link" onClick={() => setEditingVersion(null)}>
                      Cancel
                    </button>
                  </div>
                </div>
              ) : version.note ? (
                <div className="timeline-note">{version.note}</div>
              ) : null}
              <div className="timeline-actions">
                <span className={`score-chip ${scoreTone(version.score?.overall)}`}>
                  {version.score?.overall ?? "--"}
                </span>
                <button className="text-link" onClick={() => onLoad(version.versionNumber)}>
                  Load this version
                </button>
                <button className="text-link" onClick={() => onRestore(version.versionNumber)}>
                  Restore
                </button>
                <button className="text-link" onClick={() => startEditing(version)}>
                  Add note
                </button>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="empty-state">Version entries will appear here after upload and edits.</div>
      )}
    </div>
  );
}
