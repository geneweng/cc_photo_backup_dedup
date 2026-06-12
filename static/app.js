/* Darkroom — photo backup frontend */

const $ = (id) => document.getElementById(id);

const els = {
  source: $("source"),
  dest: $("dest"),
  scanBtn: $("scan-btn"),
  scanError: $("scan-error"),
  panelScan: $("panel-scan"),
  panelCopy: $("panel-copy"),
  statPhotos: $("stat-photos"),
  statNew: $("stat-new"),
  statDup: $("stat-dup"),
  statConflict: $("stat-conflict"),
  statBytes: $("stat-bytes"),
  fileList: $("file-list"),
  truncatedNote: $("truncated-note"),
  copyBtn: $("copy-btn"),
  rescanBtn: $("rescan-btn"),
  progressFill: $("progress-fill"),
  progressCount: $("progress-count"),
  progressPct: $("progress-pct"),
  currentFile: $("current-file"),
  doneCard: $("done-card"),
  doneSummary: $("done-summary"),
  errorList: $("error-list"),
  againBtn: $("again-btn"),
  modal: $("modal"),
  modalTitle: $("modal-title"),
  modalPath: $("modal-path"),
  dirList: $("dir-list"),
  modalUp: $("modal-up"),
  modalSelect: $("modal-select"),
  modalClose: $("modal-close"),
};

function fmtBytes(n) {
  if (n < 1024) return `${n} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let i = -1;
  do { n /= 1024; i++; } while (n >= 1024 && i < units.length - 1);
  return `${n.toFixed(n >= 100 ? 0 : 1)} ${units[i]}`;
}

async function api(path, opts) {
  const res = await fetch(path, opts);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function postJSON(path, body) {
  return api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/* ---------- scan ---------- */

let lastScan = null;

async function scan() {
  els.scanError.hidden = true;
  els.scanBtn.disabled = true;
  els.scanBtn.textContent = "Scanning…";
  try {
    lastScan = await postJSON("/api/scan", {
      source: els.source.value.trim(),
      dest: els.dest.value.trim(),
    });
    renderScan(lastScan);
  } catch (err) {
    els.scanError.textContent = err.message;
    els.scanError.hidden = false;
    els.panelScan.hidden = true;
  } finally {
    els.scanBtn.disabled = false;
    els.scanBtn.textContent = "Scan for photos";
  }
}

function renderScan(data) {
  const s = data.stats;
  els.statPhotos.textContent = s.photos.toLocaleString();
  els.statNew.textContent = s.new.toLocaleString();
  els.statDup.textContent = s.duplicate.toLocaleString();
  els.statConflict.textContent = s.conflict.toLocaleString();
  els.statBytes.textContent = fmtBytes(s.new_bytes);

  els.fileList.innerHTML = "";
  const frag = document.createDocumentFragment();
  for (const f of data.files) {
    const row = document.createElement("div");
    row.className = "file-row";
    const rel = document.createElement("span");
    rel.className = "file-rel";
    rel.textContent = f.rel;
    const tag = document.createElement("span");
    tag.className = `tag ${f.status}`;
    tag.textContent = f.status === "duplicate" ? "skip" : f.status;
    row.append(rel, tag);
    frag.appendChild(row);
  }
  if (!data.files.length) {
    const row = document.createElement("div");
    row.className = "file-row";
    row.textContent = "No photos found in the source folder.";
    frag.appendChild(row);
  }
  els.fileList.appendChild(frag);
  els.truncatedNote.hidden = !data.truncated;

  const toCopy = s.new + s.conflict;
  els.copyBtn.disabled = toCopy === 0;
  els.copyBtn.textContent = toCopy === 0
    ? "Nothing new to copy"
    : `Develop the backup — copy ${toCopy.toLocaleString()} photo${toCopy === 1 ? "" : "s"}`;

  els.panelCopy.hidden = true;
  els.doneCard.hidden = true;
  els.panelScan.hidden = false;
  els.panelScan.scrollIntoView({ behavior: "smooth", block: "start" });
}

/* ---------- copy + progress ---------- */

async function startCopy() {
  els.copyBtn.disabled = true;
  try {
    await postJSON("/api/copy", {
      source: lastScan.source,
      dest: lastScan.dest,
    });
  } catch (err) {
    els.copyBtn.disabled = false;
    alert(err.message);
    return;
  }
  els.panelCopy.hidden = false;
  els.doneCard.hidden = true;
  els.progressFill.style.width = "0%";
  els.panelCopy.scrollIntoView({ behavior: "smooth", block: "start" });
  pollProgress();
}

async function pollProgress() {
  let p;
  try {
    p = await api("/api/progress");
  } catch {
    setTimeout(pollProgress, 800);
    return;
  }
  const pct = p.total_files ? Math.round((p.done_files / p.total_files) * 100) : 100;
  els.progressFill.style.width = `${pct}%`;
  els.progressCount.textContent =
    `${p.done_files.toLocaleString()} / ${p.total_files.toLocaleString()} photos · ${fmtBytes(p.done_bytes)}`;
  els.progressPct.textContent = `${pct}%`;
  els.currentFile.textContent = p.current || " ";

  if (p.state === "running") {
    setTimeout(pollProgress, 300);
    return;
  }
  if (p.state === "done") finish(p);
}

function finish(p) {
  const parts = [`Copied ${p.done_files.toLocaleString()} photo${p.done_files === 1 ? "" : "s"} (${fmtBytes(p.done_bytes)}).`];
  if (p.skipped) parts.push(`${p.skipped.toLocaleString()} already backed up — skipped.`);
  if (p.conflicts) parts.push(`${p.conflicts.toLocaleString()} name clash${p.conflicts === 1 ? "" : "es"} saved under a numbered name.`);
  if (p.error_count) parts.push(`${p.error_count} file${p.error_count === 1 ? "" : "s"} failed.`);
  els.doneSummary.textContent = parts.join(" ");

  if (p.error_count) {
    els.errorList.innerHTML = "";
    for (const e of p.errors) {
      const div = document.createElement("div");
      div.textContent = `${e.rel} — ${e.error}`;
      els.errorList.appendChild(div);
    }
    els.errorList.hidden = false;
  } else {
    els.errorList.hidden = true;
  }
  els.doneCard.hidden = false;
  els.copyBtn.disabled = false;
}

/* ---------- folder browser modal ---------- */

let browseTarget = null;
let browsePath = null;

async function openBrowser(target) {
  browseTarget = target;
  els.modalTitle.textContent = target === "source" ? "Choose source folder" : "Choose destination folder";
  const start = els[target].value.trim() || "";
  els.modal.hidden = false;
  await loadDir(start);
}

async function loadDir(path) {
  try {
    const data = await api(`/api/browse?path=${encodeURIComponent(path)}`);
    browsePath = data.path;
    els.modalPath.textContent = data.path;
    els.modalUp.disabled = !data.parent;
    els.dirList.innerHTML = "";
    if (!data.dirs.length) {
      const li = document.createElement("li");
      li.className = "empty";
      li.textContent = "(no subfolders)";
      els.dirList.appendChild(li);
    }
    for (const d of data.dirs) {
      const li = document.createElement("li");
      li.textContent = `▸ ${d}`;
      li.addEventListener("click", () => loadDir(`${data.path}/${d}`));
      els.dirList.appendChild(li);
    }
  } catch {
    if (path) await loadDir("");  // fall back to home
  }
}

function closeBrowser() {
  els.modal.hidden = true;
  browseTarget = null;
}

/* ---------- wiring ---------- */

els.scanBtn.addEventListener("click", scan);
els.rescanBtn.addEventListener("click", scan);
els.copyBtn.addEventListener("click", startCopy);
els.againBtn.addEventListener("click", () => {
  els.panelScan.hidden = true;
  els.panelCopy.hidden = true;
  window.scrollTo({ top: 0, behavior: "smooth" });
});

for (const btn of document.querySelectorAll("[data-browse]")) {
  btn.addEventListener("click", () => openBrowser(btn.dataset.browse));
}

els.modalUp.addEventListener("click", () => {
  const parent = browsePath.split("/").slice(0, -1).join("/") || "/";
  loadDir(parent);
});
els.modalSelect.addEventListener("click", () => {
  if (browseTarget && browsePath) els[browseTarget].value = browsePath;
  closeBrowser();
});
els.modalClose.addEventListener("click", closeBrowser);
els.modal.addEventListener("click", (e) => {
  if (e.target === els.modal) closeBrowser();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !els.modal.hidden) closeBrowser();
});

for (const input of [els.source, els.dest]) {
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") scan();
  });
}
