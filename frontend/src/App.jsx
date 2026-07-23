import { startTransition, useDeferredValue, useEffect, useMemo, useState } from "react";

import ScoreDashboard from "./components/ScoreDashboard";
import VersionTimeline from "./components/VersionTimeline";
import {
  API_BASE,
  analyzeCompression,
  applyWatermark,
  deletePages,
  downloadBlankRemovedPdf,
  downloadCompression,
  downloadDeletedPagesPdf,
  downloadRearrangedPdf,
  downloadRotatedPdf,
  downloadSplit,
  downloadWatermarkedPdf,
  getDocumentScore,
  getSplitPlan,
  getVersions,
  mergeDocuments,
  previewBlankPages,
  rearrangePages,
  removeBlankPages,
  restoreVersion,
  rotatePages,
  runCompressionOperation,
  updateVersionNote,
  uploadDocument,
} from "./lib/api";

const toolItems = [
  ["merge", "Merge", "PDF TOOLS", "\u{1F517}"],
  ["split", "Split", "PDF TOOLS", "\u2702\uFE0F"],
  ["compress", "Compress", "PDF TOOLS", "\u{1F5DC}\uFE0F"],
  ["rotate", "Rotate", "PDF TOOLS", "\u21BB"],
  ["watermark", "Watermark", "PDF TOOLS", "\u{1F58B}\uFE0F"],
  ["blank", "Remove Blank", "PDF TOOLS", "\u25A1"],
  ["delete", "Delete Pages", "PDF TOOLS", "\u{1F5D1}\uFE0F"],
  ["rearrange", "Rearrange", "PDF TOOLS", "\u21C4"],
];

const splitModes = [
  ["all_pages", "Every page", "Turn the whole PDF into single-page files."],
  ["selected_pages", "Specific page numbers", "Extract only the pages you name, one file per page."],
  ["remove_pages", "Remove pages", "Delete specific pages and keep the rest as one PDF."],
  ["custom_ranges", "Custom ranges", "Create files from grouped ranges like chapters or sections."],
];

const rotationAngles = [90, 180, 270];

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

function App() {
  const [tab, setTab] = useState("merge");
  const [error, setError] = useState("");
  const [activities, setActivities] = useState({});

  const [mergeFiles, setMergeFiles] = useState([]);

  const [activeDocument, setActiveDocument] = useState(null);
  const [versions, setVersions] = useState([]);
  const [selectedVersion, setSelectedVersion] = useState(null);
  const [score, setScore] = useState(null);

  const [splitMode, setSplitMode] = useState("selected_pages");
  const [pageNumbers, setPageNumbers] = useState("");
  const [removePagesInput, setRemovePagesInput] = useState("");
  const [customRanges, setCustomRanges] = useState("");
  const [splitPlan, setSplitPlan] = useState(null);
  const [selectedOutputIds, setSelectedOutputIds] = useState([]);

  const [compressPreset, setCompressPreset] = useState("balanced");
  const [targetSizeMb, setTargetSizeMb] = useState("");
  const [optimizationResult, setOptimizationResult] = useState(null);
  const [compressNote, setCompressNote] = useState("");

  const [rotatePagesInput, setRotatePagesInput] = useState("");
  const [rotateAngle, setRotateAngle] = useState(90);
  const [rotateNote, setRotateNote] = useState("");

  const [watermarkText, setWatermarkText] = useState("");
  const [watermarkOpacity, setWatermarkOpacity] = useState(0.3);
  const [watermarkPosition, setWatermarkPosition] = useState("diagonal");
  const [watermarkNote, setWatermarkNote] = useState("");

  const [blankThreshold, setBlankThreshold] = useState(0.95);
  const [blankPreview, setBlankPreview] = useState(null);
  const [blankSelections, setBlankSelections] = useState([]);
  const [blankNote, setBlankNote] = useState("");

  const [deletePagesInput, setDeletePagesInput] = useState("");
  const [deleteNote, setDeleteNote] = useState("");

  const [rearrangeOrder, setRearrangeOrder] = useState([]);
  const [draggedPage, setDraggedPage] = useState(null);
  const [rearrangeNote, setRearrangeNote] = useState("");

  const deferredMergeFiles = useDeferredValue(mergeFiles);
  const deferredSplitOutputs = useDeferredValue(splitPlan?.outputs || []);
  const mergeTotalSize = deferredMergeFiles.reduce((total, file) => total + file.size, 0);

  const activeActivities = useMemo(
    () => Object.values(activities).filter(Boolean),
    [activities],
  );
  const topbarTitle = activeActivities.length
    ? `${activeActivities[0]}${activeActivities.length > 1 ? ` (+${activeActivities.length - 1} more)` : ""}`
    : "PDF Workbench";

  const activeSplitInput = useMemo(() => {
    if (splitMode === "selected_pages") {
      return ["Page numbers", pageNumbers, setPageNumbers, "1, 3, 5-7"];
    }
    if (splitMode === "remove_pages") {
      return ["Pages to remove", removePagesInput, setRemovePagesInput, "2, 8, 10-12"];
    }
    if (splitMode === "custom_ranges") {
      return ["Custom ranges", customRanges, setCustomRanges, "1-3, 4-8, 9-12"];
    }
    return null;
  }, [customRanges, pageNumbers, removePagesInput, splitMode]);

  useEffect(() => {
    if (!activeDocument?.pageCount) {
      setRearrangeOrder([]);
      return;
    }
    setRearrangeOrder(Array.from({ length: activeDocument.pageCount }, (_, index) => index + 1));
  }, [activeDocument?.documentId, activeDocument?.pageCount]);

  useEffect(() => {
    if (!activeDocument?.documentId) return;
    void refreshVersionData(activeDocument.documentId, activeDocument.currentVersionNumber);
  }, [activeDocument?.documentId]);

  function setActivity(key, message) {
    setActivities((current) => {
      if (!message) {
        if (!(key in current)) return current;
        const next = { ...current };
        delete next[key];
        return next;
      }
      return { ...current, [key]: message };
    });
  }

  function isWorking(key) {
    return Boolean(activities[key]);
  }

  function switchTab(nextTab) {
    startTransition(() => setTab(nextTab));
  }

  function mergeVersionIntoState(nextVersion) {
    setVersions((current) => {
      const existing = current.filter((item) => item.versionNumber !== nextVersion.versionNumber);
      const normalized = existing.map((item) => ({ ...item, isCurrent: false }));
      return [...normalized, { ...nextVersion, isCurrent: true }].sort(
        (left, right) => left.versionNumber - right.versionNumber,
      );
    });
  }

  async function ensureVersionScore(documentId, versionNumber, knownVersions = versions) {
    const version = knownVersions.find((item) => item.versionNumber === versionNumber);
    if (version?.score !== undefined && version?.score !== null) {
      setScore(version.score);
      return version.score;
    }

    setActivity("score", "Loading score");
    try {
      const scoreData = await getDocumentScore(documentId, versionNumber);
      const nextScore = scoreData.score || null;
      setScore(nextScore);
      setVersions((current) =>
        current.map((item) =>
          item.versionNumber === versionNumber ? { ...item, score: nextScore } : item,
        ),
      );
      return nextScore;
    } catch (err) {
      setError(err.message);
      return null;
    } finally {
      setActivity("score", "");
    }
  }

  async function refreshVersionData(documentId, versionNumber) {
    setActivity("versions", "Refreshing version history");
    try {
      const versionData = await getVersions(documentId);
      const nextVersions = versionData.versions || [];
      setVersions(nextVersions);
      const activeVersion = versionNumber || nextVersions.at(-1)?.versionNumber || null;
      setSelectedVersion(activeVersion);
      const activeVersionEntry = nextVersions.find((item) => item.versionNumber === activeVersion);
      setScore(activeVersionEntry?.score || null);
      if (activeVersion && (activeVersionEntry?.score === null || activeVersionEntry?.score === undefined)) {
        await ensureVersionScore(documentId, activeVersion, nextVersions);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setActivity("versions", "");
    }
  }

  async function handleUpload(file) {
    if (!file) return;
    setError("");
    setActivity("upload", "Reading your PDF");
    try {
      const data = await uploadDocument(file);
      setActiveDocument(data.document);
      setSelectedVersion(data.document.currentVersionNumber || 1);
      setScore(data.document.currentScore || null);
      setSplitPlan(null);
      setSelectedOutputIds([]);
      setBlankPreview(null);
      setBlankSelections([]);
      setOptimizationResult(null);
      setVersions([]);
    } catch (err) {
      setError(err.message);
    } finally {
      setActivity("upload", "");
    }
  }

  function appendUniqueFiles(currentFiles, incomingFiles) {
    const seen = new Set(currentFiles.map((file) => `${file.name}:${file.size}:${file.lastModified}`));
    const nextFiles = [...currentFiles];
    incomingFiles.forEach((file) => {
      const key = `${file.name}:${file.size}:${file.lastModified}`;
      if (!seen.has(key)) {
        seen.add(key);
        nextFiles.push(file);
      }
    });
    return nextFiles;
  }

  function handleMergeSelection(event) {
    const incomingFiles = Array.from(event.target.files || []);
    setMergeFiles((currentFiles) => appendUniqueFiles(currentFiles, incomingFiles));
    event.target.value = "";
  }

  function moveMergeFile(indexToMove, direction) {
    setMergeFiles((currentFiles) => {
      const nextIndex = indexToMove + direction;
      if (nextIndex < 0 || nextIndex >= currentFiles.length) return currentFiles;
      const nextFiles = [...currentFiles];
      const [moved] = nextFiles.splice(indexToMove, 1);
      nextFiles.splice(nextIndex, 0, moved);
      return nextFiles;
    });
  }

  function removeMergeFile(indexToRemove) {
    setMergeFiles((currentFiles) => currentFiles.filter((_, index) => index !== indexToRemove));
  }

  function clearMergeFiles() {
    setMergeFiles([]);
  }

  async function handleMerge() {
    if (mergeFiles.length < 2) {
      setError("Choose at least two PDF files to merge.");
      return;
    }
    setError("");
    setActivity("merge", "Merging your files");
    try {
      const blob = await mergeDocuments(mergeFiles);
      const url = URL.createObjectURL(blob);
      const link = window.document.createElement("a");
      link.href = url;
      link.download = "merged-document.pdf";
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.message);
    } finally {
      setActivity("merge", "");
    }
  }

  async function handleSplitPreview() {
    if (!activeDocument) {
      setError("Upload a PDF before previewing split outputs.");
      return;
    }
    setError("");
    setActivity("splitPreview", "Preparing split preview");
    try {
      const data = await getSplitPlan({
        documentId: activeDocument.documentId,
        mode: splitMode,
        pageNumbers,
        removePages: removePagesInput,
        customRanges,
      });
      setSplitPlan(data.plan);
      setSelectedOutputIds(data.plan.outputs.map((item) => item.id));
    } catch (err) {
      setError(err.message);
    } finally {
      setActivity("splitPreview", "");
    }
  }

  async function handleSplitDownload(onlySelected) {
    if (!activeDocument || !splitPlan) {
      setError("Preview the split plan first.");
      return;
    }
    setError("");
    setActivity("splitDownload", "Generating split files");
    try {
      const { blob, filename } = await downloadSplit({
        documentId: activeDocument.documentId,
        mode: splitMode,
        pageNumbers,
        removePages: removePagesInput,
        customRanges,
        selectedIds: onlySelected ? selectedOutputIds : [],
      });
      const url = URL.createObjectURL(blob);
      const link = window.document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.message);
    } finally {
      setActivity("splitDownload", "");
    }
  }

  async function handleCompressionEstimate() {
    if (!activeDocument) {
      setError("Upload a PDF before estimating compression.");
      return;
    }
    setError("");
    setActivity("compressAnalyze", "Estimating compressed sizes");
    try {
      const data = await analyzeCompression({
        documentId: activeDocument.documentId,
        targetSizeMb,
      });
      setOptimizationResult(data);
      setCompressPreset(data.recommendedPreset);
    } catch (err) {
      setError(err.message);
    } finally {
      setActivity("compressAnalyze", "");
    }
  }

  async function downloadGeneratedPdf(action, activityKey, message) {
    if (!activeDocument) {
      setError("Upload a PDF first.");
      return;
    }
    setError("");
    setActivity(activityKey, message);
    try {
      const { blob, filename } = await action();
      const url = URL.createObjectURL(blob);
      const link = window.document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.message);
    } finally {
      setActivity(activityKey, "");
    }
  }

  async function applyDocumentUpdate(action, message) {
    if (!activeDocument) {
      setError("Upload a PDF first.");
      return;
    }
    setError("");
    setActivity("operation", message);
    try {
      const data = await action();
      setActiveDocument(data.document);
      setSelectedVersion(data.version.versionNumber);
      setScore(data.version.score || data.document.currentScore || null);
      mergeVersionIntoState(data.version);
      void refreshVersionData(data.document.documentId, data.version.versionNumber);
    } catch (err) {
      setError(err.message);
    } finally {
      setActivity("operation", "");
    }
  }

  async function handleCompressionApply() {
    await applyDocumentUpdate(
      () =>
        runCompressionOperation({
          documentId: activeDocument.documentId,
          preset: compressPreset,
          targetSizeMb,
          note: compressNote,
        }),
      "Creating compressed version",
    );
  }

  async function handleCompressionDownload() {
    await downloadGeneratedPdf(
      () =>
        downloadCompression({
          documentId: activeDocument.documentId,
          preset: compressPreset,
          targetSizeMb,
        }),
      "compressDownload",
      "Preparing compressed download",
    );
  }

  async function handleRotateApply() {
    await applyDocumentUpdate(
      () =>
        rotatePages({
          documentId: activeDocument.documentId,
          pageSpec: rotatePagesInput,
          angle: rotateAngle,
          note: rotateNote,
        }),
      "Rotating selected pages",
    );
  }

  async function handleRotateDownload() {
    await downloadGeneratedPdf(
      () =>
        downloadRotatedPdf({
          documentId: activeDocument.documentId,
          pageSpec: rotatePagesInput,
          angle: rotateAngle,
        }),
      "rotateDownload",
      "Preparing rotated PDF",
    );
  }

  async function handleWatermarkApply() {
    await applyDocumentUpdate(
      () =>
        applyWatermark({
          documentId: activeDocument.documentId,
          text: watermarkText,
          opacity: watermarkOpacity,
          position: watermarkPosition,
          note: watermarkNote,
        }),
      "Applying watermark",
    );
  }

  async function handleWatermarkDownload() {
    await downloadGeneratedPdf(
      () =>
        downloadWatermarkedPdf({
          documentId: activeDocument.documentId,
          text: watermarkText,
          opacity: watermarkOpacity,
          position: watermarkPosition,
        }),
      "watermarkDownload",
      "Preparing watermarked PDF",
    );
  }

  async function handleBlankPreview() {
    if (!activeDocument) {
      setError("Upload a PDF first.");
      return;
    }
    setError("");
    setActivity("blankPreview", "Scanning for blank pages");
    try {
      const data = await previewBlankPages({
        documentId: activeDocument.documentId,
        threshold: blankThreshold,
      });
      setBlankPreview(data);
      setBlankSelections(data.blank_pages || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setActivity("blankPreview", "");
    }
  }

  async function handleBlankRemove() {
    await applyDocumentUpdate(
      () =>
        removeBlankPages({
          documentId: activeDocument.documentId,
          pagesToRemove: blankSelections,
          note: blankNote,
        }),
      "Removing blank pages",
    );
  }

  async function handleBlankDownload() {
    await downloadGeneratedPdf(
      () =>
        downloadBlankRemovedPdf({
          documentId: activeDocument.documentId,
          pagesToRemove: blankSelections,
        }),
      "blankDownload",
      "Preparing cleaned PDF",
    );
  }

  async function handleDeletePages() {
    await applyDocumentUpdate(
      () =>
        deletePages({
          documentId: activeDocument.documentId,
          pages: deletePagesInput,
          note: deleteNote,
        }),
      "Deleting selected pages",
    );
  }

  async function handleDeleteDownload() {
    await downloadGeneratedPdf(
      () =>
        downloadDeletedPagesPdf({
          documentId: activeDocument.documentId,
          pages: deletePagesInput,
        }),
      "deleteDownload",
      "Preparing updated PDF",
    );
  }

  async function handleRearrangeApply() {
    await applyDocumentUpdate(
      () =>
        rearrangePages({
          documentId: activeDocument.documentId,
          pageOrder: rearrangeOrder,
          note: rearrangeNote,
        }),
      "Rearranging pages",
    );
  }

  async function handleRearrangeDownload() {
    await downloadGeneratedPdf(
      () =>
        downloadRearrangedPdf({
          documentId: activeDocument.documentId,
          pageOrder: rearrangeOrder,
        }),
      "rearrangeDownload",
      "Preparing rearranged PDF",
    );
  }

  async function handleRestoreVersion(versionNumber) {
    if (!activeDocument) return;
    setError("");
    setActivity("restore", `Restoring version ${versionNumber}`);
    try {
      const data = await restoreVersion(activeDocument.documentId, versionNumber);
      setActiveDocument(data.document);
      setSelectedVersion(data.version.versionNumber);
      setScore(data.version.score || data.document.currentScore || null);
      mergeVersionIntoState(data.version);
      void refreshVersionData(data.document.documentId, data.version.versionNumber);
    } catch (err) {
      setError(err.message);
    } finally {
      setActivity("restore", "");
    }
  }

  async function handleSaveNote(versionNumber, note) {
    if (!activeDocument) return;
    setError("");
    setActivity("note", "Saving note");
    try {
      const data = await updateVersionNote(activeDocument.documentId, versionNumber, note);
      setVersions((current) =>
        current.map((item) =>
          item.versionNumber === versionNumber ? { ...item, ...data.version } : item,
        ),
      );
    } catch (err) {
      setError(err.message);
      throw err;
    } finally {
      setActivity("note", "");
    }
  }

  function renderUploadStrip() {
    return (
      <div className="upload-strip">
        <label className="dropzone">
          <input type="file" accept=".pdf" onChange={(event) => handleUpload(event.target.files?.[0])} />
          <div className="dropzone-icon">{"\u{1F4C4}"}</div>
          <div>
            <strong>Upload a PDF to work on</strong>
            <p>One document stays active across split, compress, rotate, watermark, delete, and version history.</p>
          </div>
        </label>
        {activeDocument ? (
          <div className="doc-chip-row">
            <span className="doc-chip strong">{activeDocument.fileName}</span>
            <span className="doc-chip">{activeDocument.pageCount} pages</span>
            <span className="doc-chip">{formatBytes(activeDocument.sizeBytes)}</span>
            <span className="doc-chip">v{activeDocument.currentVersionNumber || 1}</span>
            {activeDocument.currentScore?.overall !== undefined ? (
              <span className="doc-chip">Score {activeDocument.currentScore.overall}</span>
            ) : null}
          </div>
        ) : null}
      </div>
    );
  }

  function renderSidebarGroup(label, items) {
    return (
      <div className="sidebar-group" key={label}>
        <div className="sidebar-label">{label}</div>
        {items.map(([key, labelText, , icon]) => (
          <button key={key} className={`sidebar-item ${tab === key ? "active" : ""}`} onClick={() => switchTab(key)}>
            <span className="sidebar-dot" />
            <span className="sidebar-icon">{icon}</span>
            <span>{labelText}</span>
          </button>
        ))}
      </div>
    );
  }

  function renderWorkspaceAside() {
    if (!activeDocument) {
      return null;
    }

    const viewerVersion = selectedVersion || activeDocument.currentVersionNumber || 1;
    return (
      <div className="workspace-shell">
        <div className="preview-card">
          <div className="card-title-row">
            <h3>Document preview</h3>
            <span className="doc-chip">Viewing v{viewerVersion}</span>
          </div>
          <iframe
            key={`${activeDocument.documentId}-${viewerVersion}`}
            className="pdf-frame"
            title="PDF preview"
            src={`${API_BASE}/versions/${activeDocument.documentId}/${viewerVersion}/file#toolbar=0`}
          />
        </div>
        <div className="workspace-side">
          <ScoreDashboard score={score} />
          <VersionTimeline
            versions={versions}
            currentVersion={selectedVersion}
            onLoad={async (versionNumber) => {
              setSelectedVersion(versionNumber);
              await ensureVersionScore(activeDocument.documentId, versionNumber);
            }}
            onRestore={handleRestoreVersion}
            onSaveNote={handleSaveNote}
            loading={isWorking("versions")}
          />
        </div>
      </div>
    );
  }

  function renderOperationNote(value, setValue, placeholder = "Describe what you changed and why...") {
    return (
      <label className="field">
        <span>Version note</span>
        <textarea rows="2" value={value} onChange={(event) => setValue(event.target.value)} placeholder={placeholder} />
      </label>
    );
  }

  function renderMainPanel() {
    if (tab === "merge") {
      return (
        <>
          <div className="section-head">
            <h2>Merge PDFs</h2>
            <p>Combine multiple PDFs into one file. You can add files from different folders in multiple attempts.</p>
          </div>
          <div className="feature-card">
            <label className="dropzone large">
              <input type="file" accept=".pdf" multiple onChange={handleMergeSelection} />
              <div className="dropzone-icon">{"\u{1F4C4}"}</div>
              <div>
                <strong>Drop PDFs here</strong>
                <p>or click to browse</p>
              </div>
            </label>
            <div className="stats-row">
              <span className="doc-chip">{deferredMergeFiles.length} files ready</span>
              <span className="doc-chip">{formatBytes(mergeTotalSize)} total</span>
              <button className="text-link" onClick={clearMergeFiles} disabled={!deferredMergeFiles.length}>
                Clear all
              </button>
            </div>
            <div className="file-queue">
              {deferredMergeFiles.map((file, index) => (
                <div className="queue-item" key={`${file.name}-${file.size}-${file.lastModified}`}>
                  <div>
                    <strong>
                      {index + 1}. {file.name}
                    </strong>
                    <p>{formatBytes(file.size)}</p>
                  </div>
                  <div className="queue-actions">
                    <button className="text-link" onClick={() => moveMergeFile(index, -1)} disabled={index === 0}>
                      Up
                    </button>
                    <button className="text-link" onClick={() => moveMergeFile(index, 1)} disabled={index === deferredMergeFiles.length - 1}>
                      Down
                    </button>
                    <button className="text-link" onClick={() => removeMergeFile(index)}>
                      Remove
                    </button>
                  </div>
                </div>
              ))}
            </div>
            <button className="action-button" onClick={handleMerge} disabled={isWorking("merge")}>
              {isWorking("merge") ? "Merging..." : "Merge PDFs"}
            </button>
          </div>
        </>
      );
    }

    const workspace = renderWorkspaceAside();

    if (tab === "split") {
      return (
        <>
          <div className="section-head">
            <h2>Split PDF</h2>
            <p>Select pages, ranges, or removals before generating the output files.</p>
          </div>
          {renderUploadStrip()}
          <div className="feature-grid">
            <div className="feature-card">
              <div className="mode-list">
                {splitModes.map(([key, title, hint]) => (
                  <button
                    key={key}
                    className={`mode-card ${splitMode === key ? "active" : ""}`}
                    onClick={() => {
                      setSplitMode(key);
                      setSplitPlan(null);
                      setSelectedOutputIds([]);
                    }}
                  >
                    <strong>{title}</strong>
                    <p>{hint}</p>
                  </button>
                ))}
              </div>
              {activeSplitInput ? (
                <label className="field">
                  <span>{activeSplitInput[0]}</span>
                  <input
                    value={activeSplitInput[1]}
                    placeholder={activeSplitInput[3]}
                    onChange={(event) => {
                      activeSplitInput[2](event.target.value);
                      setSplitPlan(null);
                      setSelectedOutputIds([]);
                    }}
                  />
                </label>
              ) : null}
              <button className="action-button" onClick={handleSplitPreview} disabled={isWorking("splitPreview")}>
                {isWorking("splitPreview") ? "Preparing preview..." : "Preview split outputs"}
              </button>
            </div>
            <div className="feature-card">
              <div className="card-title-row">
                <h3>Split preview</h3>
                {splitPlan ? <span className="doc-chip">{splitPlan.totalOutputs} outputs</span> : null}
              </div>
              {splitPlan ? (
                <>
                  <div className="stats-row">
                    <button className="text-link" onClick={() => setSelectedOutputIds(splitPlan.outputs.map((item) => item.id))}>
                      Select all
                    </button>
                    <button className="text-link" onClick={() => setSelectedOutputIds([])}>
                      Clear
                    </button>
                  </div>
                  <div className="preview-list">
                    {deferredSplitOutputs.map((item) => {
                      const checked = selectedOutputIds.includes(item.id);
                      return (
                        <label key={item.id} className={`preview-item ${checked ? "checked" : ""}`}>
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={(event) =>
                              setSelectedOutputIds((current) =>
                                event.target.checked
                                  ? Array.from(new Set([...current, item.id]))
                                  : current.filter((id) => id !== item.id),
                              )
                            }
                          />
                          <div>
                            <strong>{item.label}</strong>
                            <p>
                              {item.pageCount} page{item.pageCount > 1 ? "s" : ""} - {item.pageSummary}
                            </p>
                          </div>
                        </label>
                      );
                    })}
                  </div>
                  <div className="button-pair">
                    <button className="secondary-button" onClick={() => handleSplitDownload(true)} disabled={isWorking("splitDownload")}>
                      Download selected
                    </button>
                    <button className="action-button" onClick={() => handleSplitDownload(false)} disabled={isWorking("splitDownload")}>
                      {isWorking("splitDownload") ? "Generating..." : "Download all"}
                    </button>
                  </div>
                </>
              ) : (
                <div className="empty-state">Your split preview will appear here after you choose a mode and click preview.</div>
              )}
            </div>
          </div>
          {workspace}
        </>
      );
    }

    if (tab === "compress") {
      return (
        <>
          <div className="section-head">
            <h2>Compress PDF</h2>
            <p>Estimate the output first, then either download it directly or save it as a new tracked version.</p>
          </div>
          {renderUploadStrip()}
          <div className="feature-grid">
            <div className="feature-card">
              <label className="field">
                <span>Target size in MB</span>
                <input
                  type="number"
                  min="0"
                  step="0.1"
                  placeholder="Example: 1"
                  value={targetSizeMb}
                  onChange={(event) => {
                    setTargetSizeMb(event.target.value);
                    setOptimizationResult(null);
                  }}
                />
              </label>
              {renderOperationNote(compressNote, setCompressNote)}
              <button className="action-button" onClick={handleCompressionEstimate} disabled={isWorking("compressAnalyze")}>
                {isWorking("compressAnalyze") ? "Estimating..." : "Estimate compressed sizes"}
              </button>
            </div>
            <div className="feature-card">
              <div className="card-title-row">
                <h3>Compression options</h3>
                {optimizationResult ? <span className="doc-chip">{formatBytes(optimizationResult.originalSizeBytes)}</span> : null}
              </div>
              {optimizationResult ? (
                <>
                  <div className="hint-box">
                    <strong>Recommended: {optimizationResult.recommendedPreset}</strong>
                    <p>{optimizationResult.recommendationReason}</p>
                  </div>
                  {optimizationResult.targetMessage ? (
                    <div className={`hint-box ${optimizationResult.targetStatus === "unreachable" ? "warning" : "subtle"}`}>
                      <p>{optimizationResult.targetMessage}</p>
                    </div>
                  ) : null}
                  <div className="mode-list">
                    {optimizationResult.presets.map((preset) => (
                      <button
                        key={preset.key}
                        className={`mode-card ${compressPreset === preset.key ? "active" : ""}`}
                        onClick={() => setCompressPreset(preset.key)}
                      >
                        <strong>{preset.label}</strong>
                        <p>{preset.description}</p>
                        <span>
                          {formatBytes(preset.estimatedSizeBytes)} - {preset.reductionPercent}% smaller
                        </span>
                      </button>
                    ))}
                  </div>
                  <div className="button-row">
                    <button className="secondary-button" onClick={handleCompressionDownload} disabled={isWorking("compressDownload")}>
                      {isWorking("compressDownload") ? "Preparing download..." : "Download compressed PDF"}
                    </button>
                    <button className="action-button" onClick={handleCompressionApply} disabled={isWorking("operation")}>
                      {isWorking("operation") ? "Saving version..." : "Apply compression as new version"}
                    </button>
                  </div>
                </>
              ) : (
                <div className="empty-state">Upload a PDF and estimate the output first so the compression choice stays visible.</div>
              )}
            </div>
          </div>
          {workspace}
        </>
      );
    }

    if (tab === "rotate") {
      return (
        <>
          <div className="section-head">
            <h2>Rotate pages</h2>
            <p>Choose the page numbers and the rotation angle, then either download the result or save it as a new version.</p>
          </div>
          {renderUploadStrip()}
          <div className="feature-card">
            <label className="field">
              <span>Page numbers</span>
              <input value={rotatePagesInput} onChange={(event) => setRotatePagesInput(event.target.value)} placeholder="1, 3, 5-7" />
            </label>
            <label className="field">
              <span>Angle</span>
              <select value={rotateAngle} onChange={(event) => setRotateAngle(Number(event.target.value))}>
                {rotationAngles.map((angle) => (
                  <option key={angle} value={angle}>
                    {angle}°
                  </option>
                ))}
              </select>
            </label>
            {renderOperationNote(rotateNote, setRotateNote)}
            <div className="button-row">
              <button className="secondary-button" onClick={handleRotateDownload} disabled={isWorking("rotateDownload")}>
                {isWorking("rotateDownload") ? "Preparing download..." : "Download rotated PDF"}
              </button>
              <button className="action-button" onClick={handleRotateApply} disabled={isWorking("operation")}>
                {isWorking("operation") ? "Saving version..." : "Save as new version"}
              </button>
            </div>
          </div>
          {workspace}
        </>
      );
    }

    if (tab === "watermark") {
      return (
        <>
          <div className="section-head">
            <h2>Watermark</h2>
            <p>Add a centered or diagonal text watermark, then either download the result or save it as a new version.</p>
          </div>
          {renderUploadStrip()}
          <div className="feature-card">
            <label className="field">
              <span>Watermark text</span>
              <input value={watermarkText} onChange={(event) => setWatermarkText(event.target.value)} placeholder="Confidential" />
            </label>
            <label className="field">
              <span>Opacity: {watermarkOpacity.toFixed(1)}</span>
              <input
                type="range"
                min="0.1"
                max="1"
                step="0.1"
                value={watermarkOpacity}
                onChange={(event) => setWatermarkOpacity(Number(event.target.value))}
              />
            </label>
            <div className="pill-row">
              {["diagonal", "center"].map((position) => (
                <button
                  key={position}
                  className={`pill ${watermarkPosition === position ? "active" : ""}`}
                  onClick={() => setWatermarkPosition(position)}
                >
                  {position}
                </button>
              ))}
            </div>
            {renderOperationNote(watermarkNote, setWatermarkNote)}
            <div className="button-row">
              <button className="secondary-button" onClick={handleWatermarkDownload} disabled={isWorking("watermarkDownload")}>
                {isWorking("watermarkDownload") ? "Preparing download..." : "Download watermarked PDF"}
              </button>
              <button className="action-button" onClick={handleWatermarkApply} disabled={isWorking("operation")}>
                {isWorking("operation") ? "Saving version..." : "Save as new version"}
              </button>
            </div>
          </div>
          {workspace}
        </>
      );
    }

    if (tab === "blank") {
      return (
        <>
          <div className="section-head">
            <h2>Remove blank pages</h2>
            <p>Scan for near-empty pages first, then remove only the pages you confirm and either download or save the result.</p>
          </div>
          {renderUploadStrip()}
          <div className="feature-grid">
            <div className="feature-card">
              <label className="field">
                <span>Blank page threshold</span>
                <input
                  type="number"
                  min="0.5"
                  max="1"
                  step="0.01"
                  value={blankThreshold}
                  onChange={(event) => setBlankThreshold(Number(event.target.value))}
                />
              </label>
              {renderOperationNote(blankNote, setBlankNote)}
              <button className="action-button" onClick={handleBlankPreview} disabled={isWorking("blankPreview")}>
                {isWorking("blankPreview") ? "Scanning..." : "Scan for blank pages"}
              </button>
            </div>
            <div className="feature-card">
              <div className="card-title-row">
                <h3>Detected blank pages</h3>
              </div>
              {blankPreview ? (
                <>
                  <div className="preview-list">
                    {(blankPreview.blank_pages || []).map((page) => {
                      const checked = blankSelections.includes(page);
                      return (
                        <label key={page} className={`preview-item ${checked ? "checked" : ""}`}>
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={(event) =>
                              setBlankSelections((current) =>
                                event.target.checked ? [...current, page] : current.filter((item) => item !== page),
                              )
                            }
                          />
                          <div>
                            <strong>Page {page}</strong>
                            <p>{blankPreview.whitespace_percentages?.[String(page)] ?? "--"}% whitespace</p>
                          </div>
                        </label>
                      );
                    })}
                  </div>
                  <div className="button-row">
                    <button className="secondary-button" onClick={handleBlankDownload} disabled={isWorking("blankDownload")}>
                      {isWorking("blankDownload") ? "Preparing download..." : "Download cleaned PDF"}
                    </button>
                    <button className="action-button" onClick={handleBlankRemove} disabled={isWorking("operation")}>
                      {isWorking("operation") ? "Saving version..." : "Save as new version"}
                    </button>
                  </div>
                </>
              ) : (
                <div className="empty-state">Run the scan first to review blank page candidates.</div>
              )}
            </div>
          </div>
          {workspace}
        </>
      );
    }

    if (tab === "delete") {
      return (
        <>
          <div className="section-head">
            <h2>Delete selected pages</h2>
            <p>Enter the page numbers you want removed, then either download the cleaned file or save it as a new version.</p>
          </div>
          {renderUploadStrip()}
          <div className="feature-card">
            <label className="field">
              <span>Pages to delete</span>
              <input value={deletePagesInput} onChange={(event) => setDeletePagesInput(event.target.value)} placeholder="2, 5, 9" />
            </label>
            {activeDocument ? <div className="doc-chip">Total pages available: {activeDocument.pageCount}</div> : null}
            {renderOperationNote(deleteNote, setDeleteNote)}
            <div className="button-row">
              <button className="secondary-button" onClick={handleDeleteDownload} disabled={isWorking("deleteDownload")}>
                {isWorking("deleteDownload") ? "Preparing download..." : "Download updated PDF"}
              </button>
              <button className="action-button" onClick={handleDeletePages} disabled={isWorking("operation")}>
                {isWorking("operation") ? "Saving version..." : "Save as new version"}
              </button>
            </div>
          </div>
          {workspace}
        </>
      );
    }

    return (
      <>
        <div className="section-head">
          <h2>Rearrange pages</h2>
          <p>Drag pages into a new order, then either download the reordered PDF or save it as a new version.</p>
        </div>
        {renderUploadStrip()}
        <div className="feature-card">
          <div className="reorder-grid">
            {rearrangeOrder.map((pageNumber) => (
              <button
                key={pageNumber}
                className="reorder-card"
                draggable
                onDragStart={() => setDraggedPage(pageNumber)}
                onDragOver={(event) => event.preventDefault()}
                onDrop={() => {
                  if (!draggedPage || draggedPage === pageNumber) return;
                  setRearrangeOrder((current) => {
                    const next = [...current];
                    const draggedIndex = next.indexOf(draggedPage);
                    const targetIndex = next.indexOf(pageNumber);
                    next.splice(draggedIndex, 1);
                    next.splice(targetIndex, 0, draggedPage);
                    return next;
                  });
                }}
              >
                Page {pageNumber}
              </button>
            ))}
          </div>
          {renderOperationNote(rearrangeNote, setRearrangeNote)}
          <div className="button-row">
            <button className="secondary-button" onClick={handleRearrangeDownload} disabled={isWorking("rearrangeDownload")}>
              {isWorking("rearrangeDownload") ? "Preparing download..." : "Download rearranged PDF"}
            </button>
            <button className="action-button" onClick={handleRearrangeApply} disabled={isWorking("operation")}>
              {isWorking("operation") ? "Saving version..." : "Save as new version"}
            </button>
          </div>
        </div>
        {workspace}
      </>
    );
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">PDF Workbench</div>
        {renderSidebarGroup("PDF TOOLS", toolItems)}
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="topbar-copy">
            <div className="topbar-title">{topbarTitle}</div>
          </div>
          <div className="model-badge">Flask + React local app</div>
        </header>
        {error ? <div className="error-banner">{error}</div> : null}
        <section className="content-area">{renderMainPanel()}</section>
      </main>
    </div>
  );
}

export default App;
