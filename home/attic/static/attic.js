"use strict";

const main = document.querySelector("main");
const route = window.location.pathname.replace(/\/+$/, "") || "/";
const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, character => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
const list = value => Array.isArray(value) ? value : [];
const entries = value => value && typeof value === "object" ? Object.entries(value) : [];
const slug = value => String(value ?? "").toLowerCase().replace(/[^a-z0-9_-]/g, "-");
const humanize = value => String(value ?? "").replaceAll("_", " ").replaceAll("-", " ").replace(/^./, character => character.toUpperCase());
const finalStates = new Set(["rescued", "partial", "could_not_rescue", "could-not-rescue", "kept_as_is", "expanded", "failed", "error"]);
const familyNames = {
  "office-legacy": "Letters & documents",
  "image-legacy": "Pictures & graphics",
  "av-legacy": "Sound & video",
  "archive-legacy": "Archives & disk images",
  "db-legacy": "Databases & spreadsheets",
  "mac-classic": "Classic Macintosh",
  "unknown-lab": "Unknown formats",
  "general": "General workbench",
  "dos": "DOS software",
  "flash": "Flash media"
};
const dateTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const themeButton = document.querySelector("#theme-button");

function selectedTheme() {
  return document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
}

function updateThemeButton() {
  const label = selectedTheme() === "dark" ? "Switch to light mode" : "Switch to dark mode";
  themeButton.setAttribute("aria-label", label);
  themeButton.title = label;
}

themeButton.addEventListener("click", () => {
  const next = selectedTheme() === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem("attic-theme", next); } catch { /* Theme remains active until navigation. */ }
  updateThemeButton();
});
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", updateThemeButton);
updateThemeButton();
document.querySelectorAll(".site-header a").forEach(link => {
  if (link.pathname === route) link.setAttribute("aria-current", "page");
});

function status(value) {
  return `<span class="status status-${slug(value)}">${escapeHtml(humanize(value || "unknown"))}</span>`;
}

function dateMarkup(value) {
  const date = new Date(value || "invalid");
  if (!Number.isFinite(date.valueOf())) return "";
  return `<time datetime="${escapeHtml(date.toISOString())}">${escapeHtml(dateTime.format(date))}</time>`;
}

function localHref(value) {
  try {
    const url = new URL(value || "about:blank", location.origin);
    if (url.origin === location.origin && /^https?:$/.test(url.protocol)) return escapeHtml(url.href);
  } catch { /* Missing and invalid links stay hidden. */ }
  return "";
}

function liveHref(value) {
  const local = localHref(value);
  if (local) return local;
  try {
    const url = new URL(value);
    if (url.protocol === "https:") return escapeHtml(url.href);
  } catch { /* Missing and invalid links stay hidden. */ }
  return "";
}

function itemHref(id) {
  return `/item/${encodeURIComponent(String(id ?? ""))}`;
}

function actionLink(url, label, primary = false) {
  if (!url) return "";
  return `<a class="button ${primary ? "" : "button-outline"}" href="${url}">${escapeHtml(label)} <span aria-hidden="true">→</span></a>`;
}

function page(eyebrow, heading, description, content) {
  document.title = `${heading} — ATTIC`;
  main.innerHTML = `<div class="layout page">
    <div class="page-intro"><p class="eyebrow">${escapeHtml(eyebrow)}</p><h1>${escapeHtml(heading)}</h1>${description ? `<p>${escapeHtml(description)}</p>` : ""}</div>
    ${content}
  </div>`;
}

function sectionHeading(title, action = "") {
  return `<div class="section-heading"><h2>${escapeHtml(title)}</h2>${action}</div>`;
}

function notice(message, error = false) {
  return `<div class="notice${error ? " error" : ""}" role="${error ? "alert" : "status"}">${escapeHtml(message)}</div>`;
}

async function request(path, body, retries = 1) {
  const options = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const response = await fetch(path, { ...options, headers: { Accept: "application/json", ...options.headers }, cache: "no-store" });
  if ([502, 503, 504].includes(response.status) && retries > 0) {
    // Sprites wake on request; an edge 502 while a Sprite wakes is retried once.
    await new Promise(resolve => setTimeout(resolve, 2500));
    return request(path, body, retries - 1);
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = typeof data.detail === "string" ? data.detail : typeof data.message === "string" ? data.message : `The server returned HTTP ${response.status}.`;
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  return data;
}

function landing() {
  main.innerHTML = `<div class="layout">
    <section class="hero" aria-labelledby="intro-title">
      <div class="hero-copy">
        <p class="eyebrow"><span class="eyebrow-icon" aria-hidden="true">✦</span>A personal digital archivist</p>
        <h1 id="intro-title">Give old files a <em>working computer.</em></h1>
        <p>Old letters, photos, and recordings deserve to be opened again. ATTIC finds a computer that can read them, makes a copy you can open today, and shows you what survived.</p>
        <div class="hero-actions">${actionLink("/demo", "Try the demo attic", true)} ${actionLink("/shelf", "Explore the shelf")}</div>
      </div>
      <figure class="hero-media">
        <img src="/static/attic-hero.webp" alt="A beige desktop computer, keyboard and floppy disks bask in afternoon light on an attic desk." width="1370" height="913" fetchpriority="high">
        <figcaption><span>The computers we keep</span><span>Editorial illustration</span></figcaption>
      </figure>
    </section>
    <section class="process" aria-labelledby="process-title">
      <div class="process-intro"><div><p class="eyebrow">How ATTIC works</p><h2 id="process-title">From found to readable.</h2></div></div>
      <div class="process-grid">
        <article class="process-card"><span class="artifact" aria-hidden="true">⌕</span><h3>Identify the file</h3><p>Look at the file’s signature to find the tools that can read it.</p></article>
        <article class="process-card"><span class="artifact artifact-image" aria-hidden="true">→</span><h3>Rescue a copy</h3><p>Run the converter in an isolated workbench and leave the original untouched.</p></article>
        <article class="process-card"><span class="artifact artifact-av" aria-hidden="true">✓</span><h3>Check what survived</h3><p>See the measurements on a fidelity card and revisit the workbench on the shelf.</p></article>
      </div>
    </section>
    <section class="home-next"><div class="cta-strip"><div><h3>Follow the evidence.</h3><p>Inspect the live check results, checkpoints, and rescue counts behind ATTIC.</p></div>${actionLink("/proof", "View the proof")}</div></section>
  </div>`;
}

function artifact(file) {
  const family = file.family || "";
  const extension = file.name?.includes(".") ? file.name.split(".").at(-1).slice(0, 7) : null;
  const variant = family.includes("image") ? "artifact-image" : family.includes("av") ? "artifact-av" : "";
  return `<span class="artifact ${variant}" aria-hidden="true">${escapeHtml(extension || "FILE")}</span>`;
}

function fileCard(file, demo = false) {
  const title = escapeHtml(file.name || file.id);
  return `<article class="card">
    <div class="artifact-shell">${artifact(file)}${file.state ? status(file.state) : ""}</div>
    <p class="label">${escapeHtml(file.format || familyNames[file.family] || file.family || "File")}</p>
    <h3>${title}</h3>
    ${file.description ? `<p>${escapeHtml(file.description)}</p>` : ""}
    ${file.snippet ? `<p>${escapeHtml(file.snippet)}</p>` : ""}
    ${file.risk ? `<p>${escapeHtml(file.risk)}</p>` : ""}
    <div class="actions">${demo
      ? `<button class="button button-small" type="button" data-sample="${escapeHtml(file.id)}" aria-label="Rescue ${title}">Rescue this file <span aria-hidden="true">→</span></button>`
      : actionLink(itemHref(file.id), "View file")}</div>
  </article>`;
}

async function demo() {
  page("Public collection", "The demo attic", "Choose a sample to watch a real rescue. These public files are separate from your private attic.", `
    <section aria-label="Sample files"><div id="samples" aria-live="polite">${notice("Loading the collection…")}</div></section>
    <section class="content-section" aria-label="Recent demo rescues">
      ${sectionHeading("Recent rescues", '<a class="text-link" href="/search">Search rescued files →</a>')}
      <div id="recent" aria-live="polite">${notice("Looking for recent rescues…")}</div>
    </section>`);
  const samples = document.querySelector("#samples");
  const recent = document.querySelector("#recent");
  const sampleLoad = request("/api/demo/samples").then(data => {
    samples.innerHTML = list(data.samples).length
      ? `<div class="gallery-grid">${data.samples.map(file => fileCard(file, true)).join("")}</div><div id="demo-status" aria-live="polite"></div>`
      : notice("No sample files are available yet.");
  }).catch(error => { samples.innerHTML = notice(error.message, true); });
  const recentLoad = request("/api/items?scope=demo").then(data => {
    const items = [...list(data.items)].sort((a, b) => String(b.updated_at || b.created_at || "").localeCompare(String(a.updated_at || a.created_at || ""))).slice(0, 6);
    recent.innerHTML = items.length ? `<div class="gallery-grid">${items.map(file => fileCard(file)).join("")}</div>` : notice("Start a rescue to add the first file to this collection.");
  }).catch(error => { recent.innerHTML = notice(error.message, true); });
  samples.addEventListener("click", async event => {
    const button = event.target.closest("[data-sample]");
    if (!button || button.disabled) return;
    const buttons = [...samples.querySelectorAll("button")];
    buttons.forEach(element => { element.disabled = true; });
    const message = document.querySelector("#demo-status");
    message.innerHTML = notice("Starting the rescue…");
    try {
      const data = await request("/api/demo/rescue", { sample_id: button.dataset.sample });
      const id = data.id || data.item_id || data.item?.id;
      if (!id) throw new Error("The rescue started without a file link.");
      location.assign(itemHref(id));
    } catch (error) {
      buttons.forEach(element => { element.disabled = false; });
      message.innerHTML = notice(error.message, true);
      message.scrollIntoView({ block: "nearest" });
    }
  });
  await Promise.all([sampleLoad, recentLoad]);
}

const metricLabels = {
  cer: "Character error rate", wer: "Word error rate", ssim: "Structural similarity",
  ssim_p1: "Page-one structural similarity", psnr: "Peak signal-to-noise ratio",
  sample_rate: "Sample rate", sample_rate_hz: "Sample rate", channels: "Audio channels",
  duration: "Duration", duration_s: "Duration", original_sha256: "Original SHA-256",
  input_sha256: "Input SHA-256", output_sha256: "Output SHA-256", sha256: "SHA-256",
  checkpoint_id: "Checkpoint ID", jev: "Jev verdict"
};

function formatValue(value) {
  if (value === null || value === undefined) return "Unavailable";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) return value.map(formatValue).join(", ") || "None reported";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function metricsMarkup(data, className = "metrics") {
  const values = entries(data);
  if (!values.length) return "";
  return `<dl class="${className}">${values.map(([key, value]) => `<div><dt>${escapeHtml(metricLabels[key] || humanize(key))}</dt><dd>${escapeHtml(formatValue(value))}</dd></div>`).join("")}</dl>`;
}

function timelineMarkup(events) {
  if (!events.length) return notice("Waiting for the first event…");
  return `<ol class="timeline">${events.map(event => `<li><span class="label">${escapeHtml(humanize(event.state || event.level || "Progress"))}</span>
    <div>${escapeHtml(event.message)}</div>${dateMarkup(event.ts || event.created_at)}</li>`).join("")}</ol>`;
}

function previewMarkup(rendition) {
  const url = localHref(rendition?.url);
  if (!url) return "";
  const mime = rendition.mime || "";
  const name = escapeHtml(rendition.name || "Rescued file");
  if (mime.startsWith("image/") && mime !== "image/svg+xml") return `<div class="preview"><img src="${url}" alt="Rescued image, ${name}"></div>`;
  if (mime.startsWith("audio/")) return `<div class="preview"><audio src="${url}" aria-label="${name}" controls preload="metadata"></audio></div>`;
  if (mime.startsWith("video/")) return `<div class="preview"><video src="${url}" aria-label="${name}" controls preload="metadata"></video></div>`;
  if (mime === "application/pdf") return `<div class="preview"><iframe src="${url}" title="${name}" loading="lazy"></iframe></div>`;
  if (mime.startsWith("text/plain")) return `<div class="preview"><pre data-preview-url="${url}" aria-label="${name}">Loading preview…</pre></div>`;
  return "";
}

function attachTextPreviews() {
  document.querySelectorAll("[data-preview-url]").forEach(preview => {
    fetch(preview.dataset.previewUrl, { headers: { Range: "bytes=0-16383" } })
      .then(response => { if (!response.ok) throw new Error(); return response.text(); })
      .then(text => { preview.textContent = text.length > 16000 ? `${text.slice(0, 16000)}\n\n[Preview shortened]` : text; })
      .catch(() => { preview.textContent = "Preview unavailable. Download the copy to read it."; });
  });
}

function downloads(renditions) {
  const offered = renditions.filter(file => localHref(file.url));
  if (!offered.length) return "";
  return `<ul class="download-list">${offered.map(file => `<li><span>${escapeHtml(file.name || humanize(file.kind))}</span>
    <a href="${localHref(file.url)}" class="text-link" download>Download<span class="hidden"> ${escapeHtml(file.name)}</span></a></li>`).join("")}</ul>`;
}

function itemContent(item) {
  const renditions = list(item.renditions);
  const reference = renditions.find(file => file.kind === "reference");
  const preview = renditions.find(file => file.kind !== "reference" && previewMarkup(file));
  const running = !finalStates.has(item.state);
  const originalUrl = localHref(item.original_url);
  const sidecarUrl = localHref(item.sidecar_url);
  const originalPreview = previewMarkup(reference);
  const rescuedPreview = previewMarkup(preview);
  return `<div class="item-grid">
    <section class="card">
      <p class="label">Source file</p><h2>Original</h2>
      ${originalPreview ? `<p>Reference render</p>${originalPreview}` : `<div class="file-preview">${artifact(item)}<span>${escapeHtml(item.format || "Original file")}</span></div>`}
      ${item.sha256 ? `<p class="label">Original SHA-256</p><code class="hash">${escapeHtml(item.sha256)}</code>` : ""}
      <div class="actions">
        ${originalUrl ? `<a class="button button-outline" href="${originalUrl}" download>Download original <span aria-hidden="true">↓</span></a>` : ""}
        ${item.live_available ? '<button class="button button-outline" type="button" data-live>Open live ↗</button>' : ""}
        ${item.lab_available ? '<button class="button button-outline" type="button" data-lab>Send to the Unknown Lab ⚗</button>' : ""}
        ${list(item.lab_runs).map(run => `<a class="button button-outline" href="${localHref(run.url)}">Lab run · ${escapeHtml(humanize(run.status))} →</a>`).join("")}
      </div>
    </section>
    <section class="card">
      <p class="label">Open-format copies</p><h2>Rescued</h2>
      ${rescuedPreview || (renditions.length ? "" : `<div class="file-preview">${running ? "Waiting for the workbench to return a copy…" : "No rescued copy is available."}</div>`)}
      ${downloads(renditions)}
    </section>
  </div>
  <section class="card fidelity content-section">
    <div class="fidelity-head"><p class="eyebrow">Preservation evidence</p><h2>Fidelity card</h2></div>
    <div class="fidelity-body stack">
      ${item.explanation ? `<p>${escapeHtml(item.explanation)}</p>` : ""}
      ${metricsMarkup(item.metrics) || notice(running ? "Measurements will appear as the rescue progresses." : "This rescue has no recorded measurements.")}
      ${item.decision ? `<p class="label">Decision</p><p>Workbench measured: ${escapeHtml(humanize(item.decision.workbench_outcome))} · Jev: ${escapeHtml(humanize(item.decision.jev_status))}${item.decision.jev ? ` · faithful p=${escapeHtml(formatValue(item.decision.jev.faithful?.p))}` : ""}</p>` : ""}
      ${entries(item.tools).length ? `<details><summary>Tools and versions</summary>${metricsMarkup(item.tools)}</details>` : ""}
      ${sidecarUrl ? `<a class="text-link" href="${sidecarUrl}" download>Download the provenance sidecar ↓</a>` : ""}
    </div>
  </section>`;
}

async function itemPage(id) {
  page("Archive record", "Loading file…", "", notice("Reading the rescue record…"));
  let item;
  try {
    item = await request(`/api/items/${encodeURIComponent(id)}`);
  } catch (error) {
    page("Archive record", "File unavailable", "", notice(error.message, true));
    return;
  }
  const collection = item.source === "demo" ? "/demo" : "/attic";
  page(item.source === "demo" ? "Demo collection" : "Archive record", item.name || "Archive file", item.format || familyNames[item.family] || "", `
    <div class="breadcrumb"><a href="${collection}">← Return to the attic</a></div>
    <div id="item-status" aria-live="polite">${status(item.state)}</div>
    <section class="content-section card" id="item-progress">
      <p class="label">Workbench activity</p><h2>Rescue timeline</h2>
      <div id="rescue-timeline" aria-live="polite" aria-relevant="additions text"></div>
    </section>
    <div id="item-body"></div>
    <div id="item-message" aria-live="polite"></div>`);
  const body = document.querySelector("#item-body");
  const timeline = document.querySelector("#rescue-timeline");
  const itemStatus = document.querySelector("#item-status");
  const progress = document.querySelector("#item-progress");
  let events = list(item.events);
  let activity = "";
  let stream;
  let timer;
  let terminal = finalStates.has(item.state);
  const handlers = {
    live: async () => {
      const data = await request(`/api/items/${encodeURIComponent(id)}/open-live`, {});
      const url = liveHref(data.url);
      if (!url) throw new Error("The workbench did not return a live session.");
      return `<a class="button" href="${url}" target="_blank" rel="noopener">Enter the live workbench ↗</a>`;
    }
  };

  function updateTimeline() {
    const markup = timelineMarkup(events);
    if (markup !== activity) {
      activity = markup;
      timeline.innerHTML = activity;
    }
  }

  function updateDetails() {
    body.innerHTML = itemContent(item);
    if (finalStates.has(item.state)) main.querySelector(".page").insertBefore(progress, document.querySelector("#item-message"));
    attachTextPreviews();
  }

  function cleanup() {
    stream?.close();
    clearInterval(timer);
  }

  async function refresh() {
    try {
      const updated = await request(`/api/items/${encodeURIComponent(id)}`);
      if (terminal) return;
      const changed = item.state !== updated.state || item.updated_at !== updated.updated_at;
      item = updated;
      events = list(item.events);
      updateTimeline();
      itemStatus.innerHTML = status(item.state);
      if (changed || finalStates.has(item.state)) updateDetails();
      if (finalStates.has(item.state)) {
        terminal = true;
        cleanup();
      }
    } catch {
      // A transient disconnect is retried by the polling interval.
    }
  }

  updateTimeline();
  updateDetails();
  body.addEventListener("click", async event => {
    const labButton = event.target.closest("[data-lab]");
    if (labButton) {
      labButton.disabled = true;
      try { const data = await request("/api/lab", { item_id: id }); location.assign(localHref(data.url) || "/"); }
      catch (error) { document.querySelector("#item-message").innerHTML = notice(error.message, true); labButton.disabled = false; }
      return;
    }
    const button = event.target.closest("[data-live]");
    if (!button) return;
    button.disabled = true;
    const message = document.querySelector("#item-message");
    message.innerHTML = notice("Waking the DOS workbench and starting DOSBox-X (about 5–15 seconds)…");
    try { message.innerHTML = await handlers.live(); }
    catch (error) { message.innerHTML = notice(error.message, true); }
    finally { button.disabled = false; message.scrollIntoView({ block: "nearest" }); }
  });
  if (terminal) return;
  if ("EventSource" in window) {
    stream = new EventSource(`/api/stream?item_id=${encodeURIComponent(id)}`);
    stream.addEventListener("progress", event => {
      let next;
      try { next = JSON.parse(event.data); } catch { return; }
      if (next.item_id && next.item_id !== id) return;
      if (!events.some(previous => previous.ts === next.ts && previous.message === next.message)) {
        events = [...events, next];
        updateTimeline();
        if (next.state) itemStatus.innerHTML = status(next.state);
      }
      if (finalStates.has(next.state)) void refresh();
    });
  }
  timer = setInterval(refresh, 2000);
  window.addEventListener("pagehide", cleanup, { once: true });
}

function workbenchCard(shelf) {
  const tools = shelf.tools;
  const toolsMarkup = Array.isArray(tools)
    ? `<p>${escapeHtml(tools.map(formatValue).join(", "))}</p>` : metricsMarkup(tools);
  const checkpoints = list(shelf.checkpoints);
  return `<article class="card">
    <div class="artifact-shell"><span class="artifact" aria-hidden="true">▣</span>${shelf.mode ? status(shelf.mode) : ""}</div>
    <p class="label">${escapeHtml(shelf.sprite_name || shelf.family)}</p>
    <h3>${escapeHtml(familyNames[shelf.family] || humanize(shelf.family || "Workbench"))}</h3>
    ${shelf.comment ? `<p>${escapeHtml(shelf.comment)}</p>` : ""}
    ${shelf.checkpoint_id ? `<p class="label">Checkpoint</p><code class="hash">${escapeHtml(shelf.checkpoint_id)}</code>` : ""}
    ${checkpoints.length ? `<details><summary>Checkpoint history</summary><ul>${checkpoints.map(checkpoint => `<li>${escapeHtml(checkpoint.id || checkpoint.checkpoint_id)} ${escapeHtml(checkpoint.comment || "")} ${dateMarkup(checkpoint.created_at)}</li>`).join("")}</ul></details>` : ""}
    ${typeof shelf.files_rescued === "number" ? `<p>${shelf.files_rescued} ${shelf.files_rescued === 1 ? "file" : "files"} processed</p>` : ""}
    ${shelf.last_woken ? `<p>Last woken ${dateMarkup(shelf.last_woken)}</p>` : ""}
    ${toolsMarkup ? `<details><summary>Toolchain</summary>${toolsMarkup}</details>` : ""}
    ${shelf.wake_available ? `<div class="actions"><button class="button button-small" type="button" data-wake="${escapeHtml(shelf.family)}">Wake it <span aria-hidden="true">↗</span></button></div>` : ""}
  </article>`;
}

async function shelfPage() {
  page("Checkpoint ledger", "The shelf", "A museum of working computers. Each bench keeps the tools needed to read a family of obsolete formats.", `<div id="shelves" aria-live="polite">${notice("Reading the checkpoint ledger…")}</div>`);
  const shelfArea = document.querySelector("#shelves");
  try {
    const data = await request("/api/shelf");
    shelfArea.innerHTML = list(data.shelves).length
      ? `<div class="gallery-grid">${data.shelves.map(workbenchCard).join("")}</div><div id="shelf-message" aria-live="polite"></div>`
      : notice("No workbenches have entered the shelf yet. Try a sample rescue, then check the ledger again.");
  } catch (error) {
    shelfArea.innerHTML = notice(error.message, true);
  }
  shelfArea.addEventListener("click", async event => {
    const button = event.target.closest("[data-wake]");
    if (!button) return;
    button.disabled = true;
    const message = document.querySelector("#shelf-message");
    message.innerHTML = notice("Waking the workbench…");
    try {
      const data = await request(`/api/shelf/${encodeURIComponent(button.dataset.wake)}/wake`, {});
      const url = liveHref(data.url);
      if (!url) throw new Error("The workbench did not return a live session.");
      message.innerHTML = `<a class="button" href="${url}" target="_blank" rel="noopener">Enter the live workbench ↗</a>`;
    } catch (error) {
      message.innerHTML = notice(error.message, true);
    } finally {
      button.disabled = false;
      message.scrollIntoView({ block: "nearest" });
    }
  });
}

function proofChecks(checks) {
  return `<ul class="check-list">${checks.map(check => `<li>${status(check.status)} <strong>${escapeHtml(check.label || humanize(check.id))}</strong>
    ${check.detail ? `<p>${escapeHtml(formatValue(check.detail))}</p>` : ""}</li>`).join("")}</ul>`;
}

async function proofPage() {
  page("Evidence ledger", "The proof", "Inspect the checks ATTIC recorded, the workbenches it used, and the evidence available for review.",
    `<div id="proof-content" aria-live="polite">${notice("Loading live proof…")}</div>`);
  const proof = document.querySelector("#proof-content");
  try {
    const data = await request("/api/proof");
    const checks = list(data.checks);
    const connectors = list(data.connectors);
    const shelves = list(data.shelves);
    const statMarkup = metricsMarkup(data.stats, "stat-grid");
    proof.innerHTML = `<div class="stack">
      ${data.mode ? `<p>Runtime ${status(data.mode)}</p>` : ""}
      ${statMarkup}
      <section class="card" aria-label="Recorded checks">${sectionHeading("Recorded checks")}
        ${checks.length ? proofChecks(checks) : notice("No checks have been reported.")}</section>
      <section class="card" aria-label="Gateway connectors">${sectionHeading("Gateway connectors")}
        ${connectors.length ? `<ul class="check-list">${connectors.map(connector => `<li><strong>${escapeHtml(typeof connector === "string" ? connector : connector.provider || connector.name || "Connector")}</strong>
          ${connector.scopes ? `<p>${escapeHtml(formatValue(connector.scopes))}</p>` : ""}</li>`).join("")}</ul>` : notice("No connector access has been reported by this instance.")}</section>
      <section class="card" aria-label="Checkpoint ledger">${sectionHeading("Checkpoint ledger", '<a class="text-link" href="/shelf">View the shelf →</a>')}
        ${shelves.length ? `<ul class="check-list">${shelves.map(shelf => `<li><strong>${escapeHtml(shelf.sprite_name || shelf.family)}</strong>
          ${shelf.checkpoint_id ? `<code class="hash">${escapeHtml(shelf.checkpoint_id)}</code>` : ""}
          ${shelf.recipe_sha256 ? `<code class="hash">Recipe SHA-256 ${escapeHtml(shelf.recipe_sha256)}</code>` : ""}
          ${shelf.comment ? `<p>${escapeHtml(shelf.comment)}</p>` : ""} ${dateMarkup(shelf.created_at)}</li>`).join("")}</ul>` : notice("No checkpoint records are available yet.")}</section>
      <details class="card"><summary>Machine-readable proof</summary><p><a class="text-link" href="/api/proof">Open proof JSON →</a></p><pre>${escapeHtml(JSON.stringify(data, null, 2))}</pre></details>
    </div>`;
  } catch (error) {
    proof.innerHTML = notice(error.message, true);
  }
}

function itemList(items, emptyMessage) {
  return items.length ? `<div class="gallery-grid">${items.map(file => fileCard(file)).join("")}</div>` : notice(emptyMessage);
}

async function searchPage() {
  const query = new URLSearchParams(location.search).get("q") || "";
  page("Archive index", "Search the attic", "Find rescued letters, images, and recordings.",
    `<form id="search-form" class="form-row"><label for="search-query">Search archive<input id="search-query" name="q" type="search" value="${escapeHtml(query)}" placeholder="Letters about the farm" required></label><button class="button" type="submit">Search</button></form>
     <section class="content-section" aria-label="Search results"><div id="search-results" aria-live="polite"></div></section>`);
  const form = document.querySelector("#search-form");
  const results = document.querySelector("#search-results");
  let requestSequence = 0;
  async function runSearch(term) {
    const sequence = ++requestSequence;
    results.innerHTML = notice("Searching the archive…");
    try {
      const data = await request(`/api/search?q=${encodeURIComponent(term)}`);
      if (sequence !== requestSequence) return;
      results.innerHTML = `${data.mode ? `<p class="label">${escapeHtml(humanize(data.mode))} search</p>` : ""}${itemList(list(data.items), "No rescued files matched your search.")}`;
    } catch (error) {
      if (sequence === requestSequence) results.innerHTML = notice(error.message, true);
    }
  }
  form.addEventListener("submit", event => {
    event.preventDefault();
    const term = form.elements.q.value.trim();
    if (!term) return;
    history.replaceState(null, "", `/search?q=${encodeURIComponent(term)}`);
    void runSearch(term);
  });
  if (query) await runSearch(query);
}

function loginMarkup() {
  return `<section class="card stack"><h2>Sign in</h2><p>Use this instance’s owner token to open your private collection.</p>
    <form id="login-form" class="form-row"><label for="owner-token">Owner token<input id="owner-token" name="token" type="password" autocomplete="current-password" required></label><button class="button" type="submit">Sign in</button></form>
    <div id="owner-message" aria-live="polite"></div></section>`;
}

async function atticPage() {
  page("Private collection", "Your attic", "Browse your archive and follow the progress of each file.",
    `<div id="owner-content" aria-live="polite">${notice("Opening your collection…")}</div>`);
  const owner = document.querySelector("#owner-content");
  let loadSequence = 0;
  const states = ["found", "identified", "queued", "rescuing", "rescued", "partial", "could_not_rescue", "kept_as_is", "expanded"];
  async function load() {
    try {
      const data = await request("/api/items?scope=owner");
      owner.innerHTML = `<div class="stack">
        <section class="card stack"><h2>Bring in files from Box</h2>
          <form id="box-form" class="form-row"><label for="folder-id">Box folder ID<input id="folder-id" name="folder_id" placeholder="Folder ID" autocomplete="off" required></label><button class="button" type="submit">Start intake</button></form>
          <div id="owner-message" aria-live="polite"></div></section>
        <section class="content-section stack">${sectionHeading("Your files", '<a class="text-link" href="/search">Search the archive →</a>')}
          <form id="filter-form" class="form-row"><label for="file-query">Filename<input id="file-query" name="q" type="search"></label>
            <label for="file-state">State<select id="file-state" name="state"><option value="">All states</option>${states.map(state => `<option value="${state}">${humanize(state)}</option>`).join("")}</select></label>
            <label for="file-family">Format family<select id="file-family" name="family"><option value="">All families</option>${entries(familyNames).map(([key, value]) => `<option value="${key}">${escapeHtml(value)}</option>`).join("")}</select></label>
            <button class="button button-outline" type="submit">Filter</button></form>
          <div id="owner-results" aria-live="polite">${itemList(list(data.items), "Your collection is empty.")}</div></section>
      </div>`;
    } catch (error) {
      owner.innerHTML = [401, 403].includes(error.status) ? loginMarkup() : notice(error.message, true);
    }
  }
  owner.addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.target;
    if (form.id === "filter-form") {
      const sequence = ++loadSequence;
      const results = document.querySelector("#owner-results");
      const query = new URLSearchParams(new FormData(form));
      query.set("scope", "owner");
      results.innerHTML = notice("Loading matching files…");
      try {
        const data = await request(`/api/items?${query}`);
        if (sequence === loadSequence) results.innerHTML = itemList(list(data.items), "No files match these filters.");
      } catch (error) {
        if (sequence === loadSequence) results.innerHTML = notice(error.message, true);
      }
      return;
    }
    if (!["login-form", "box-form"].includes(form.id)) return;
    const button = form.querySelector("button");
    const message = document.querySelector("#owner-message");
    button.disabled = true;
    try {
      if (form.id === "login-form") {
        await request("/api/login", { token: form.elements.token.value });
        form.reset();
        await load();
      } else {
        await request("/api/sources/box", { folder_id: form.elements.folder_id.value.trim() });
        form.reset();
        message.innerHTML = notice("Intake started. Use the filters to refresh the file list.");
      }
    } catch (error) {
      message.innerHTML = notice(error.message, true);
    } finally {
      button.disabled = false;
    }
  });
  await load();
}

async function labPage(id) {
  page("Unknown Lab", "Lab record", "An agent studies a format nothing can read, writes a decoder in a sandbox, and code checks the result. A human decides whether the shelf learns it.", `<div id="lab-results" aria-live="polite">${notice("Loading the lab transcript…")}</div>`);
  const results = document.querySelector("#lab-results");
  let timer;
  async function load() {
    try {
      const data = await request(`/api/lab/${encodeURIComponent(id)}`);
      results.innerHTML = `<section class="card stack">${status(data.status)}
        ${list(data.items).length ? `<p class="label">Samples</p><p>${data.items.map(item => `<a class="text-link" href="${itemHref(item.id)}">${escapeHtml(item.name)}</a>`).join(", ")}</p>` : ""}
        ${data.transcript ? `<div><h3>Transcript</h3><pre class="lab-text">${escapeHtml(formatValue(data.transcript))}</pre></div>` : ""}
        ${data.decoder ? `<details><summary>Decoder (agent-written)</summary><pre class="lab-text">${escapeHtml(formatValue(data.decoder))}</pre></details>` : ""}
        ${data.test_results ? `<div><h3>Deterministic checks</h3>${metricsMarkup(data.test_results)}</div>` : ""}
        ${list(data.samples).map(sample => `<details><summary>${escapeHtml(sample.sample)} — ${sample.ok ? "passed" : "failed"}</summary>${metricsMarkup(sample)}</details>`).join("")}
        ${data.jev ? `<div><h3>Jev verdict</h3>${metricsMarkup(data.jev)}</div>` : ""}
        ${data.human_decision ? `<p class="label">Human decision</p><p>${escapeHtml(data.human_decision)}</p>` : ""}
        ${data.can_promote ? '<div class="actions"><button class="button" type="button" data-promote>Promote this decoder to the shelf ✓</button></div>' : ""}
        <div id="lab-message" aria-live="polite"></div></section>`;
      if (["promoted", "failed", "agent_unavailable", "awaiting_human"].includes(data.status)) clearInterval(timer);
    } catch (error) {
      results.innerHTML = notice(error.message, true);
      clearInterval(timer);
    }
  }
  results.addEventListener("click", async event => {
    const button = event.target.closest("[data-promote]");
    if (!button) return;
    button.disabled = true;
    try {
      const data = await request(`/api/lab/${encodeURIComponent(id)}/promote`, {});
      await load();
      document.querySelector("#lab-message").innerHTML = notice(`Learned ${data.key} v${data.version}. ${list(data.requeued).length} file(s) are being rescued again.`);
    } catch (error) {
      document.querySelector("#lab-message").innerHTML = notice(error.message, true);
      button.disabled = false;
    }
  });
  await load();
  timer = setInterval(load, 2500);
}

if (route === "/") landing();
else if (route === "/demo") void demo();
else if (route === "/shelf") void shelfPage();
else if (route === "/proof") void proofPage();
else if (route === "/search") void searchPage();
else if (route === "/attic" || route === "/login") void atticPage();
else if (/^\/item\/[^/]+$/.test(route)) void itemPage(decodeURIComponent(route.split("/").at(-1)));
else if (/^\/lab\/[^/]+$/.test(route)) void labPage(decodeURIComponent(route.split("/").at(-1)));
else page("ATTIC", "Page unavailable", "", actionLink("/", "Return home", true));
