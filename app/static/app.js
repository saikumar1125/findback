"use strict";
// FindBack front end. User text is only ever inserted with textContent (no innerHTML) to prevent XSS.
// Inline styles are blocked by our CSP, so dynamic values go through CSS custom properties (CSSOM).

const $ = (sel) => document.querySelector(sel);
const SVG_NS = "http://www.w3.org/2000/svg";
const STORE_KEY = "findback.reports";
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value !== undefined && value !== null) node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child !== null && child !== undefined) node.append(child instanceof Node ? child : String(child));
  }
  return node;
}
function svgEl(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  return node;
}
const setVar = (node, name, value) => node.style.setProperty(name, value);

// ---- tick rings (logo, loader, hero art) -----------------------------------------
function buildRing(svg, count, r1, r2) {
  if (!svg || svg.childElementCount) return;
  for (let i = 0; i < count; i++) {
    const a = (i / count) * Math.PI * 2;
    const line = svgEl("line", {
      x1: (Math.cos(a) * r1).toFixed(2), y1: (Math.sin(a) * r1).toFixed(2),
      x2: (Math.cos(a) * r2).toFixed(2), y2: (Math.sin(a) * r2).toFixed(2),
    });
    setVar(line, "--i", i);
    svg.append(line);
  }
}

// ---- storage of private report keys --------------------------------------------------
function loadReports() {
  try { return JSON.parse(localStorage.getItem(STORE_KEY) || "[]"); } catch { return []; }
}
function saveReport(report) {
  try {
    const list = loadReports().filter((r) => r.id !== report.id);
    list.unshift(report);
    localStorage.setItem(STORE_KEY, JSON.stringify(list.slice(0, 20)));
  } catch { /* storage unavailable: the report still works this session */ }
}
const memory = new Map();
function tokenFor(id) {
  return memory.get(id) || (loadReports().find((r) => r.id === id) || {}).token;
}

// ---- API helper ------------------------------------------------------------------------
async function api(path, options = {}) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d) => (typeof d === "string" ? d : d.msg)).join(". ")
      : data.detail;
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return data;
}
function busy(text) {
  $("#busy-text").textContent = text || "";
  $("#busy").hidden = !text;
}

// ---- motion helpers ----------------------------------------------------------------------
let observer;
function observeReveals(root = document) {
  const nodes = root.querySelectorAll("[data-reveal]:not(.in)");
  if (reduceMotion || !("IntersectionObserver" in window)) { nodes.forEach((n) => n.classList.add("in")); return; }
  observer = observer || new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add("in");
      observer.unobserve(entry.target);
      const counter = entry.target.querySelector("[data-count]");
      if (counter) countUp(counter);
    }
  }, { threshold: 0.15 });
  nodes.forEach((n) => observer.observe(n));
}

function countUp(node, ms = 1200) {
  const target = Number(node.dataset.count);
  if (reduceMotion || !Number.isFinite(target)) { node.textContent = String(target); return; }
  const start = performance.now();
  const tick = (now) => {
    const t = Math.min(1, (now - start) / ms);
    node.textContent = String(Math.round(target * (1 - Math.pow(1 - t, 3))));
    if (t < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

function confetti() {
  if (reduceMotion) return;
  const canvas = $("#confetti");
  const ctx = canvas.getContext("2d");
  canvas.width = innerWidth; canvas.height = innerHeight;
  const colors = ["#ffffff", "#bdbdbd", "#6b6b6b"];
  const bits = Array.from({ length: 160 }, () => ({
    x: innerWidth / 2, y: innerHeight * 0.55,
    vx: (Math.random() - 0.5) * 16, vy: -Math.random() * 15 - 4,
    w: 6 + Math.random() * 7, h: 4 + Math.random() * 5,
    r: Math.random() * 6, vr: (Math.random() - 0.5) * 0.4,
    c: colors[Math.floor(Math.random() * colors.length)],
  }));
  const start = performance.now();
  (function frame(now) {
    const t = now - start;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    for (const b of bits) {
      b.vy += 0.35; b.vx *= 0.992; b.x += b.vx; b.y += b.vy; b.r += b.vr;
      ctx.save(); ctx.translate(b.x, b.y); ctx.rotate(b.r);
      ctx.globalAlpha = Math.max(0, 1 - t / 3200);
      ctx.fillStyle = b.c; ctx.fillRect(-b.w / 2, -b.h / 2, b.w, b.h); ctx.restore();
    }
    if (t < 3200) requestAnimationFrame(frame); else ctx.clearRect(0, 0, canvas.width, canvas.height);
  })(start);
}

// ---- intro: zoom into the question mark -------------------------------------------------
function ready() {
  document.documentElement.classList.remove("is-intro");
  document.documentElement.classList.add("ready");
  observeReveals();
}

function runIntro() {
  const root = document.documentElement;
  if (!root.classList.contains("is-intro")) { ready(); return; }
  const ring = $("#intro-ring");
  buildRing(ring, 48, 34, 48);
  const ticks = [...ring.querySelectorAll("line")];
  const pct = $("#intro-pct");
  let finished = false;
  const timers = [];

  const finish = () => {
    if (finished) return;
    finished = true;
    timers.forEach(clearTimeout);
    try { sessionStorage.setItem("findback.intro", "1"); } catch { /* ignore */ }
    ready();
  };
  const at = (ms, fn) => timers.push(setTimeout(fn, ms));

  const start = performance.now();
  (function load(now) {
    if (finished || root.classList.contains("intro-q")) return;
    const t = Math.min(1, (now - start) / 1500);
    pct.textContent = String(Math.round(t * 100));
    const on = Math.floor(t * ticks.length);
    ticks.forEach((tick, i) => tick.classList.toggle("on", i < on));
    if (t < 1) requestAnimationFrame(load);
  })(start);

  at(1550, () => root.classList.add("intro-q"));
  at(2700, () => root.classList.add("intro-zoom"));
  at(2700 + 900, () => document.body.classList.add("reveal-under"));
  at(4350, finish);
  $("#intro-skip").addEventListener("click", finish);
  addEventListener("keydown", (e) => { if (e.key === "Escape" || e.key === "Enter") finish(); }, { once: true });
}

// ---- views & routing --------------------------------------------------------------------
function show(view) {
  document.querySelectorAll(".view").forEach((v) => { v.hidden = v.id !== `view-${view}`; });
  $("#main").focus({ preventScroll: true });
  window.scrollTo(0, 0);
  observeReveals($(`#view-${view}`));
}

async function route() {
  const [, page, arg] = (location.hash || "#/").split("/");
  try {
    if (page === "report") return showReport(arg === "found" ? "found" : "lost");
    if (page === "item" && arg) return await showItem(arg);
    if (page === "history") return await showHistory();
    return await showHome();
  } catch (err) {
    busy("");
    alert(err.message);
  }
}

// ---- shared bits ----------------------------------------------------------------------------
const ICONS = {
  phone: "📱", wallet: "👛", keys: "🔑", bag: "🎒", id_card: "🪪", earphones: "🎧",
  laptop: "💻", bottle: "🧴", umbrella: "☂️", jewellery: "💍", clothing: "🧥",
  book: "📘", watch: "⌚", other: "📦",
};
function photo(item) {
  return item.image_url
    ? el("img", { src: item.image_url, alt: item.profile.alt_text, class: "ph", loading: "lazy" })
    : el("div", { class: "ph", role: "img", "aria-label": item.profile.alt_text }, ICONS[item.profile.category] || ICONS.other);
}
function when(iso) {
  return new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

// ---- home ---------------------------------------------------------------------------------------
async function showHome() {
  show("home");
  document.title = "FindBack · Lost it on campus? Get it back.";
  const mine = loadReports();
  $("#mine-section").hidden = mine.length === 0;
  $("#mine-list").replaceChildren(
    ...mine.map((r) => el("li", {}, el("a", { href: `#/item/${r.id}` }, `${r.kind === "lost" ? "Lost" : "Found"} · ${r.title}`)))
  );
  const items = await api("/api/items/recent?kind=found");
  const tiles = items.length
    ? items.map((it, i) => {
        const li = el("li", { class: "tile", "data-reveal": "" },
          photo(it),
          el("h3", {}, it.profile.title),
          el("p", {}, `${it.location_name} · ${when(it.occurred_at)}`));
        setVar(li, "--d", i % 4);
        return li;
      })
    : [el("li", { class: "empty" }, "Nothing reported yet.")];
  $("#recent-list").replaceChildren(...tiles);
  observeReveals($("#view-home"));
}

// ---- history -------------------------------------------------------------------------------------
const HIST_LABEL = { lost: "Reported lost", found: "Handed in", returned: "Back with owner" };
let historyEvents = [];

function ago(iso) {
  const mins = Math.max(1, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 60) return `${mins} min ago`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return `${hrs} ${hrs === 1 ? "hour" : "hours"} ago`;
  const days = Math.round(hrs / 24);
  return `${days} ${days === 1 ? "day" : "days"} ago`;
}

function renderHistory(filter) {
  document.querySelectorAll(".hist-filter .chipbtn").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.filter === filter)));
  const rows = historyEvents.filter((e) => filter === "all" || e.type === filter);
  $("#history-list").replaceChildren(
    ...(rows.length
      ? rows.map((e, i) => {
          const li = el("li", { class: `ev ev-${e.type}`, "data-reveal": "" },
            el("span", { class: "ev-dot", "aria-hidden": "true" }),
            el("div", { class: "ev-body" },
              el("p", { class: "ev-tag" }, HIST_LABEL[e.type] || e.type),
              el("h3", {}, `${ICONS[e.category] || ICONS.other} ${e.title}`),
              el("p", { class: "ev-meta" }, `${e.location_name} · `, el("time", { datetime: e.at, title: when(e.at) }, ago(e.at)))));
          setVar(li, "--d", i % 6);
          return li;
        })
      : [el("li", { class: "empty" }, "Nothing here yet.")])
  );
  observeReveals($("#view-history"));
}

async function showHistory() {
  show("history");
  document.title = "History · FindBack";
  const data = await api("/api/history");
  historyEvents = data.events;
  for (const key of ["lost", "found", "returned"]) {
    const node = $(`#h-${key}`);
    node.dataset.count = data.stats[key];
    node.textContent = "0";
    node.closest("li").classList.remove("in");
  }
  renderHistory("all");
}

// ---- report form ---------------------------------------------------------------------------------
let coords = null;

function toLocalInput(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function showReport(kind) {
  show("report");
  const lost = kind === "lost";
  document.title = `Report a ${kind} item · FindBack`;
  $("#report-kicker").textContent = lost ? "Lost something?" : "Found something?";
  $("#report-title").textContent = lost ? "Tell us what you lost." : "Thanks for helping.";
  $("#report-lead").textContent = lost
    ? "We'll check it against everything people have found, then prove it's really yours."
    : "Add a private detail so we can check who the real owner is.";
  $("#secret-field").hidden = lost;
  $("#demo-btn").hidden = !lost;
  $("#kind").value = kind;
  $("#form-error").textContent = "";
  if (!$("#occurred_at").value) $("#occurred_at").value = toLocalInput(new Date());
}

async function shrinkImage(file) {
  // Resize on the device before upload: faster upload, cheaper AI call.
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, 1280 / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
    return blob || file;
  } catch {
    return file;
  }
}

async function submitReport(event) {
  event.preventDefault();
  const form = event.target;
  const error = $("#form-error");
  error.textContent = "";
  if (!form.checkValidity()) {
    const bad = form.querySelector(":invalid");
    error.textContent = `${bad.labels[0].textContent.replace("*", "").trim()}: ${bad.validationMessage}`;
    bad.focus();
    return;
  }
  const data = new FormData(form);
  data.delete("photo");
  const file = $("#photo").files[0];
  if (file) data.append("photo", await shrinkImage(file), "photo.jpg");
  data.set("occurred_at", new Date($("#occurred_at").value).toISOString());
  if (coords) { data.set("lat", coords.lat); data.set("lng", coords.lng); }

  $("#submit-btn").disabled = true;
  busy("Gemini is describing your item and hunting for matches");
  try {
    const result = await api("/api/items", { method: "POST", body: data });
    memory.set(result.item.id, result.token);
    saveReport({ id: result.item.id, token: result.token, kind: result.item.kind, title: result.item.profile.title });
    form.reset();
    coords = null;
    $("#photo-preview").hidden = true;
    location.hash = `#/item/${result.item.id}`;
  } catch (err) {
    error.textContent = err.message;
  } finally {
    $("#submit-btn").disabled = false;
    busy("");
  }
}

// ---- item view & matches ------------------------------------------------------------------------
function scoreRing(score) {
  const wrap = el("div", { class: "score", role: "img", "aria-label": `Match score ${score} percent` });
  const svg = svgEl("svg", { viewBox: "0 0 80 80", "aria-hidden": "true" });
  svg.append(svgEl("circle", { class: "track", cx: 40, cy: 40, r: 34 }));
  const bar = svgEl("circle", { class: "bar2", cx: 40, cy: 40, r: 34 });
  svg.append(bar);
  const number = el("span", { class: "score-n", "aria-hidden": "true" }, "0");
  wrap.append(svg, number);
  requestAnimationFrame(() => requestAnimationFrame(() => {
    bar.style.strokeDashoffset = String(213.6 * (1 - score / 100));
    number.dataset.count = String(score);
    setTimeout(() => countUp(number, 1300), 400);
  }));
  return wrap;
}

async function showItem(id) {
  const token = tokenFor(id);
  if (!token) throw new Error("This report's access key isn't saved in this browser.");
  busy("Loading your case file");
  const headers = { "X-Item-Token": token };
  const [data, alerts] = await Promise.all([
    api(`/api/items/${encodeURIComponent(id)}/matches`, { headers }),
    api(`/api/items/${encodeURIComponent(id)}/notifications`, { headers }),
  ]);
  busy("");
  show("item");
  const item = data.item;
  document.title = `${item.profile.title} · FindBack`;
  $("#item-kind").textContent = item.kind === "lost" ? "You lost" : "You found";
  $("#item-title").textContent = item.profile.title;
  $("#item-desc").textContent = item.description;
  $("#item-meta").textContent = `${item.location_name} · ${when(item.occurred_at)}`;
  const stamp = $("#item-stamp");
  stamp.textContent = item.status === "returned" ? "Returned" : "Open case";
  stamp.classList.toggle("returned", item.status === "returned");
  const img = $("#item-photo");
  img.hidden = !item.image_url;
  if (item.image_url) { img.src = item.image_url; img.alt = item.profile.alt_text; }
  const p = item.profile;
  $("#item-tags").replaceChildren(
    ...[p.category.replace("_", " "), p.brand, ...p.colors, ...p.features].filter(Boolean).map((t, i) => {
      const li = el("li", {}, t);
      setVar(li, "--i", i);
      return li;
    })
  );

  $("#alerts").replaceChildren(
    ...(alerts.length
      ? alerts.map((a) => el("li", {}, el("span", {}, a.message),
          a.link ? el("a", { href: a.link, target: "_blank", rel: "noopener noreferrer", class: "btn small wa" }, "Open WhatsApp") : null))
      : [el("li", { class: "empty" }, "No notifications yet. We'll alert you here when something matches.")])
  );

  $("#matches").replaceChildren(
    ...(data.matches.length
      ? data.matches.map((m, i) => {
          const reasons = el("ul", { class: "reasons", "aria-label": "Why it matched" },
            m.reasons.map((r, n) => { const li = el("li", {}, r); setVar(li, "--i", n); return li; }));
          const card = el("li", { class: "match" },
            photo(m.item),
            el("div", {}, el("h3", {}, m.item.profile.title),
              el("p", { class: "help" }, `${m.item.location_name} · ${when(m.item.occurred_at)}`), reasons),
            el("div", { class: "side" }, scoreRing(m.score),
              item.kind === "lost" && item.status === "open"
                ? el("button", { class: "btn small solid", type: "button", onclick: () => startClaim(item.id, m.item.id) }, "This is mine")
                : null));
          setVar(card, "--i", i);
          return card;
        })
      : [el("li", { class: "empty" }, "No strong matches yet. We'll keep looking and notify you here.")])
  );
}

// ---- verification -----------------------------------------------------------------------------------
let activeClaim = null;

async function startClaim(lostId, foundId) {
  busy("The Verifier agent is writing your questions");
  try {
    const claim = await api("/api/claims", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lost_item_id: lostId, found_item_id: foundId, token: tokenFor(lostId) }),
    });
    activeClaim = { id: claim.claim_id, lostId };
    show("verify");
    $("#verify-result").hidden = true;
    $("#verify-form").hidden = false;
    $("#verify-error").textContent = "";
    $("#questions").replaceChildren(
      ...claim.questions.map((q, i) => el("div", { class: "question" },
        el("label", { for: `answer-${i}` }, `${i + 1}. ${q}`),
        el("input", { id: `answer-${i}`, name: "answer", required: "", maxlength: "300", autocomplete: "off" })))
    );
    $("#answer-0").focus();
  } catch (err) {
    alert(err.message);
  } finally {
    busy("");
  }
}

function checkmark() {
  const svg = svgEl("svg", { class: "check", viewBox: "0 0 84 84", "aria-hidden": "true" });
  svg.append(svgEl("circle", { cx: 42, cy: 42, r: 40 }), svgEl("path", { d: "M24 43l12 12 25-27" }));
  return svg;
}

async function submitAnswers(event) {
  event.preventDefault();
  const answers = [...document.querySelectorAll("#questions input")].map((i) => i.value.trim());
  if (answers.some((a) => !a)) { $("#verify-error").textContent = "Please answer every question."; return; }
  busy("Checking your answers");
  try {
    const result = await api(`/api/claims/${encodeURIComponent(activeClaim.id)}/answers`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: tokenFor(activeClaim.lostId), answers }),
    });
    const box = $("#verify-result");
    box.className = `result ${result.verified ? "ok" : "bad"}`;
    box.replaceChildren(
      result.verified ? checkmark() : null,
      el("h2", {}, result.verified ? "Ownership verified." : "Not verified."),
      el("p", {}, result.message),
      result.whatsapp_link
        ? el("a", { class: "btn lg wa", href: result.whatsapp_link, target: "_blank", rel: "noopener noreferrer" }, `Chat with ${result.finder_name} on WhatsApp`)
        : result.verified ? el("p", { class: "help" }, "The finder will contact you through the app.") : null,
      el("a", { href: `#/item/${activeClaim.lostId}` }, "Back to my case file")
    );
    $("#verify-form").hidden = true;
    box.hidden = false;
    box.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
    if (result.verified) confetti();
  } catch (err) {
    $("#verify-error").textContent = err.message;
  } finally {
    busy("");
  }
}

// ---- wiring ---------------------------------------------------------------------------------------------
function fillDemo() {
  $("#description").value = "I lost my blue Milton steel water bottle. It has a dent near the cap.";
  $("#location_name").value = "Library";
  $("#occurred_at").value = toLocalInput(new Date(Date.now() - 4 * 3600 * 1000));
  $("#contact_name").value = "Demo User";
  $("#contact_phone").value = "";
  coords = { lat: 17.4400, lng: 78.3488 };
  $("#location-status").textContent = "Demo location set near the library.";
}

function useLocation() {
  const status = $("#location-status");
  if (!navigator.geolocation) { status.textContent = "Location isn't available in this browser."; return; }
  status.textContent = "Getting your location…";
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      coords = { lat: pos.coords.latitude.toFixed(5), lng: pos.coords.longitude.toFixed(5) };
      status.textContent = "Location added. Matching will use real distance.";
    },
    () => { status.textContent = "Couldn't get your location. The place name will be used instead."; },
    { timeout: 8000 }
  );
}

document.addEventListener("DOMContentLoaded", () => {
  buildRing($("#brand-ring"), 24, 30, 48);
  buildRing($("#busy-ring"), 36, 30, 48);
  buildRing($("#art-ticks"), 120, 222, 234);
  $("#report-form").addEventListener("submit", submitReport);
  $("#verify-form").addEventListener("submit", submitAnswers);
  $("#demo-btn").addEventListener("click", fillDemo);
  $("#use-location").addEventListener("click", useLocation);
  $("#verify-result").setAttribute("tabindex", "-1");
  $("#photo").addEventListener("change", () => {
    const file = $("#photo").files[0];
    const preview = $("#photo-preview");
    preview.hidden = !file;
    if (file) { preview.src = URL.createObjectURL(file); preview.alt = "Preview of the selected photo"; }
  });

  // ambient motion: cursor glow + scroll progress
  const glow = $("#glow");
  addEventListener("pointermove", (e) => {
    setVar(glow, "--mx", `${e.clientX}px`);
    setVar(glow, "--my", `${e.clientY}px`);
  }, { passive: true });
  const bar = $("#progress");
  addEventListener("scroll", () => {
    const max = document.documentElement.scrollHeight - innerHeight;
    setVar(bar, "--p", max > 0 ? String(Math.min(1, scrollY / max)) : "0");
  }, { passive: true });

  document.querySelectorAll(".hist-filter .chipbtn").forEach((b) => b.addEventListener("click", () => renderHistory(b.dataset.filter)));
  addEventListener("hashchange", route);
  route();
  runIntro();
});
