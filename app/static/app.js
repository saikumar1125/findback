"use strict";
// FindBack front end. All user text is inserted with textContent (no innerHTML) to prevent XSS.

const $ = (sel) => document.querySelector(sel);
const STORE_KEY = "findback.reports";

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

// ---- local "my reports" (private access keys) ------------------------------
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

// ---- API helper -------------------------------------------------------------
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

// ---- views & routing ----------------------------------------------------------
function show(view) {
  document.querySelectorAll(".view").forEach((v) => { v.hidden = v.id !== `view-${view}`; });
  $("#main").focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

async function route() {
  const [, page, arg] = (location.hash || "#/").split("/");
  try {
    if (page === "report") return showReport(arg === "found" ? "found" : "lost");
    if (page === "item" && arg) return await showItem(arg);
    return await showHome();
  } catch (err) {
    busy("");
    alert(err.message);
  }
}

// ---- home -------------------------------------------------------------------
const ICONS = {
  phone: "📱", wallet: "👛", keys: "🔑", bag: "🎒", id_card: "🪪", earphones: "🎧",
  laptop: "💻", bottle: "🧴", umbrella: "☂️", jewellery: "💍", clothing: "🧥",
  book: "📘", watch: "⌚", other: "📦",
};
function placeholder(item) {
  return el("div", { class: "ph", role: "img", "aria-label": item.profile.alt_text },
    ICONS[item.profile.category] || ICONS.other);
}
function photo(item, cls) {
  return item.image_url
    ? el("img", { src: item.image_url, alt: item.profile.alt_text, class: cls || "ph", loading: "lazy" })
    : placeholder(item);
}
function when(iso) {
  return new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

async function showHome() {
  show("home");
  document.title = "FindBack · AI Lost & Found";
  const mine = loadReports();
  $("#mine-section").hidden = mine.length === 0;
  $("#mine-list").replaceChildren(
    ...mine.map((r) => el("li", {}, el("a", { href: `#/item/${r.id}` }, `${r.kind === "lost" ? "Lost" : "Found"}: ${r.title}`)))
  );
  const items = await api("/api/items/recent?kind=found");
  $("#recent-list").replaceChildren(
    ...(items.length
      ? items.map((it) => el("li", { class: "tile" },
          photo(it),
          el("h3", {}, it.profile.title),
          el("p", {}, `${it.location_name} · ${when(it.occurred_at)}`)))
      : [el("li", { class: "empty" }, "Nothing reported yet.")])
  );
}

// ---- report form --------------------------------------------------------------
let coords = null;

function toLocalInput(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function showReport(kind) {
  show("report");
  const lost = kind === "lost";
  document.title = `Report a ${kind} item · FindBack`;
  $("#report-title").textContent = lost ? "Report a lost item" : "Report a found item";
  $("#report-lead").textContent = lost
    ? "Tell us what you lost. We'll check it against everything people have found."
    : "Thanks for helping! Add a private detail so we can check who the real owner is.";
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
  busy("Gemini is describing your item and searching for matches…");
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

// ---- item view & matches ----------------------------------------------------------
async function showItem(id) {
  const token = tokenFor(id);
  if (!token) throw new Error("This report's access key isn't saved in this browser.");
  busy("Loading matches…");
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
  $("#item-meta").textContent = `${item.location_name} · ${when(item.occurred_at)} · status: ${item.status}`;
  const img = $("#item-photo");
  img.hidden = !item.image_url;
  if (item.image_url) { img.src = item.image_url; img.alt = item.profile.alt_text; }
  const p = item.profile;
  $("#item-tags").replaceChildren(
    ...[p.category.replace("_", " "), p.brand, ...p.colors, ...p.features].filter(Boolean).map((t) => el("li", {}, t))
  );

  $("#alerts").replaceChildren(
    ...(alerts.length
      ? alerts.map((a) => el("li", {}, a.message, " ",
          a.link ? el("a", { href: a.link, target: "_blank", rel: "noopener noreferrer", class: "btn small wa" }, "Open WhatsApp") : null))
      : [el("li", { class: "empty" }, "No notifications yet. We'll alert you here when something matches.")])
  );

  $("#matches").replaceChildren(
    ...(data.matches.length
      ? data.matches.map((m) => el("li", { class: "card match" },
          photo(m.item),
          el("div", {},
            el("h3", {}, m.item.profile.title),
            el("p", { class: "help" }, `${m.item.location_name} · ${when(m.item.occurred_at)}`),
            el("ul", { "aria-label": "Why it matched" }, m.reasons.map((r) => el("li", {}, r)))),
          el("div", { class: "side" },
            el("p", { class: "score", "aria-label": `Match score ${m.score} percent` }, `${m.score}%`, el("small", {}, "match")),
            item.kind === "lost" && item.status === "open"
              ? el("button", { class: "btn small primary", type: "button", onclick: () => startClaim(item.id, m.item.id) }, "This is mine")
              : null)))
      : [el("li", { class: "empty" }, "No strong matches yet. We'll keep looking and notify you here.")])
  );
}

// ---- verification ------------------------------------------------------------------
let activeClaim = null;

async function startClaim(lostId, foundId) {
  busy("The Verifier agent is writing your questions…");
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
      ...claim.questions.map((q, i) => el("div", { class: "field" },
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

async function submitAnswers(event) {
  event.preventDefault();
  const answers = [...document.querySelectorAll("#questions input")].map((i) => i.value.trim());
  if (answers.some((a) => !a)) { $("#verify-error").textContent = "Please answer every question."; return; }
  busy("Checking your answers…");
  try {
    const result = await api(`/api/claims/${encodeURIComponent(activeClaim.id)}/answers`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: tokenFor(activeClaim.lostId), answers }),
    });
    const box = $("#verify-result");
    box.className = `card result ${result.verified ? "ok" : "bad"}`;
    box.replaceChildren(
      el("h2", {}, result.verified ? "Ownership verified" : "Not verified"),
      el("p", {}, result.message),
      result.whatsapp_link
        ? el("a", { class: "btn wa", href: result.whatsapp_link, target: "_blank", rel: "noopener noreferrer" }, `Chat with ${result.finder_name} on WhatsApp`)
        : result.verified ? el("p", { class: "help" }, "The finder will contact you through the app.") : null,
      el("p", {}, el("a", { href: `#/item/${activeClaim.lostId}` }, "Back to my report"))
    );
    $("#verify-form").hidden = true;
    box.hidden = false;
    box.focus();
  } catch (err) {
    $("#verify-error").textContent = err.message;
  } finally {
    busy("");
  }
}

// ---- wiring -------------------------------------------------------------------------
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
  window.addEventListener("hashchange", route);
  route();
});
