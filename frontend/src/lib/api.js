const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:5000/api";
export { API_BASE };

async function parseJson(response) {
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || "Request failed.");
  }
  return data;
}

function inferDownloadFilename(response, fallbackBase) {
  const disposition = response.headers.get("Content-Disposition") || "";
  const encodedMatch = disposition.match(/filename\*=UTF-8''([^;]+)/i);
  if (encodedMatch?.[1]) {
    return decodeURIComponent(encodedMatch[1]).replaceAll('"', "");
  }

  const filenameMatch = disposition.match(/filename="?([^"]+)"?/i);
  if (filenameMatch?.[1]) {
    return filenameMatch[1];
  }

  const contentType = response.headers.get("Content-Type") || "";
  if (contentType.includes("application/pdf")) {
    return `${fallbackBase}.pdf`;
  }
  if (contentType.includes("application/zip")) {
    return `${fallbackBase}.zip`;
  }
  return fallbackBase;
}

export async function uploadDocument(file) {
  const body = new FormData();
  body.append("pdf", file);
  const response = await fetch(`${API_BASE}/documents`, { method: "POST", body });
  return parseJson(response);
}

export async function mergeDocuments(files) {
  const body = new FormData();
  files.forEach((file) => body.append("pdfs", file));
  const response = await fetch(`${API_BASE}/merge`, { method: "POST", body });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.error || "Merge failed.");
  }
  return response.blob();
}

export async function getSplitPlan(payload) {
  const response = await fetch(`${API_BASE}/split/plan`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson(response);
}

export async function downloadSplit(payload) {
  const response = await fetch(`${API_BASE}/split/download`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.error || "Split download failed.");
  }
  const blob = await response.blob();
  return {
    blob,
    filename: inferDownloadFilename(response, "split-output"),
  };
}

export async function analyzeCompression(payload) {
  const response = await fetch(`${API_BASE}/compress/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson(response);
}

export async function downloadCompression(payload) {
  const response = await fetch(`${API_BASE}/compress/download`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.error || "Compression download failed.");
  }
  const blob = await response.blob();
  return {
    blob,
    filename: inferDownloadFilename(response, "compressed"),
  };
}

async function downloadPdfOperation(path, payload, fallbackBase) {
  const response = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.error || "Download failed.");
  }
  const blob = await response.blob();
  return {
    blob,
    filename: inferDownloadFilename(response, fallbackBase),
  };
}

export async function downloadRotatedPdf(payload) {
  return downloadPdfOperation("/operations/rotate/download", payload, "rotated-document");
}

export async function downloadWatermarkedPdf(payload) {
  return downloadPdfOperation("/operations/watermark/download", payload, "watermarked-document");
}

export async function downloadBlankRemovedPdf(payload) {
  return downloadPdfOperation("/operations/remove-blank/download", payload, "blank-pages-removed");
}

export async function downloadDeletedPagesPdf(payload) {
  return downloadPdfOperation("/operations/delete-pages/download", payload, "pages-deleted");
}

export async function downloadRearrangedPdf(payload) {
  return downloadPdfOperation("/operations/rearrange/download", payload, "rearranged-document");
}

export async function runCompressionOperation(payload) {
  const response = await fetch(`${API_BASE}/operations/compress`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson(response);
}

export async function rotatePages(payload) {
  const response = await fetch(`${API_BASE}/operations/rotate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson(response);
}

export async function applyWatermark(payload) {
  const response = await fetch(`${API_BASE}/operations/watermark`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson(response);
}

export async function previewBlankPages(payload) {
  const response = await fetch(`${API_BASE}/operations/remove-blank/preview`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson(response);
}

export async function removeBlankPages(payload) {
  const response = await fetch(`${API_BASE}/operations/remove-blank`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson(response);
}

export async function deletePages(payload) {
  const response = await fetch(`${API_BASE}/operations/delete-pages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson(response);
}

export async function rearrangePages(payload) {
  const response = await fetch(`${API_BASE}/operations/rearrange`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson(response);
}

export async function getVersions(documentId) {
  const response = await fetch(`${API_BASE}/versions/${documentId}`);
  return parseJson(response);
}

export async function restoreVersion(documentId, versionNumber) {
  const response = await fetch(`${API_BASE}/versions/${documentId}/${versionNumber}/restore`, {
    method: "POST",
  });
  return parseJson(response);
}

export async function updateVersionNote(documentId, versionNumber, note) {
  const response = await fetch(`${API_BASE}/versions/${documentId}/${versionNumber}/note`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ note }),
  });
  return parseJson(response);
}

export async function getDocumentScore(documentId, versionNumber) {
  const query = versionNumber ? `?version=${versionNumber}` : "";
  const response = await fetch(`${API_BASE}/documents/${documentId}/score${query}`);
  return parseJson(response);
}
