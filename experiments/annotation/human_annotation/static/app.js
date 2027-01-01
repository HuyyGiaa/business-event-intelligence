/* SE363 human annotation tool: plain JavaScript, no external requests, no label suggestions.
   Offsets are Unicode code points (as Python str indexing), never UTF-16 units. */
"use strict";

const LABELS = ["COMPANY", "PERSON", "LOCATION", "MONEY"];
const EVENT_TYPES = ["earnings", "business_deal", "legal_regulatory", "product_operations", "corporate_change", "other"];
const EVENT_TYPE_VI = {
  earnings: "Kết quả tài chính", business_deal: "Giao dịch/hợp tác", legal_regulatory: "Pháp lý/quản lý",
  product_operations: "Sản phẩm/vận hành", corporate_change: "Thay đổi doanh nghiệp", other: "Khác",
};
const LABEL_HELP = {
  COMPANY: "Doanh nghiệp được nêu tên (kể cả mã cổ phiếu chỉ doanh nghiệp). Không: cơ quan nhà nước, NHNN, hiệp hội, sản phẩm, chỉ số.",
  PERSON: "Cá nhân được nêu tên. Bỏ xưng hô/chức danh (ông, bà, Chủ tịch…).",
  LOCATION: "Địa danh có tên: quốc gia, tỉnh, thành phố, vùng, đường… Bỏ từ hành chính viết thường (tỉnh, đường).",
  MONEY: "Số + đơn vị tiền (hoặc tiền ngầm định rõ ràng). Không: %, lãi suất, số lượng, điểm chỉ số.",
};
const ROLES = ["", "actor", "counterparty", "affected", "other"];
const STATUS_ICON = { not_started: "○", in_progress: "◐", completed: "●" };
const STATUS_VI = { not_started: "chưa làm", in_progress: "đang làm", completed: "đã hoàn thành" };
const EDITABLE = ["entities", "events", "arguments", "flags", "needs_review", "note", "no_entities_confirmed",
  "no_events_confirmed", "read_to_end", "warnings_acknowledged"];

const S = {
  config: null, annotator: null, dataset: null, list: [], article: null, work: null, validation: null,
  cps: {}, selectedEvent: null, lastSel: null, history: [], future: [], dirty: false, inflight: false,
  saveTimer: null, guideMd: "",
};
const $ = (sel, root = document) => root.querySelector(sel);
const el = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v === true) node.setAttribute(k, "");
    else if (v !== false && v != null) node.setAttribute(k, v);
  }
  for (const c of children.flat()) if (c != null) node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return node;
};
const uid = () => (crypto.randomUUID ? crypto.randomUUID().replace(/-/g, "") : Math.random().toString(16).slice(2) + Date.now().toString(16));
const cpLen = (s) => Array.from(s).length;

function toast(msg, isErr = false, ms = 3500) {
  const t = $("#toast");
  t.textContent = msg; t.className = "toast" + (isErr ? " err" : "");
  clearTimeout(toast.timer); toast.timer = setTimeout(() => t.classList.add("hidden"), ms);
}

async function api(method, route, params = {}, body) {
  const q = new URLSearchParams(params).toString();
  const res = await fetch(`/api/${route}${q ? "?" + q : ""}`, {
    method, headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({ error: "Phản hồi không hợp lệ" }));
  if (!res.ok) throw Object.assign(new Error(data.error || res.statusText), { status: res.status });
  return data;
}
const base = () => ({ annotator: S.annotator, dataset: S.dataset });
const storeKey = (k) => `se363:${S.annotator}:${S.dataset}:${k}`;

/* ---------------- startup ---------------- */
async function init() {
  S.config = await api("GET", "config");
  $("#gl-version").textContent = `· guideline ${S.config.guideline_version} · tool ${S.config.tool_version}`;
  const sel = $("#dataset-select");
  sel.innerHTML = "";
  for (const d of S.config.datasets) sel.append(el("option", { value: d.name }, `${d.label} · ${d.articles} bài`));
  bindStatic();
  const g = await api("GET", "guideline");
  S.guideMd = g.markdown; renderGuide();
  renderLabelHelp();
  if (S.config.annotator) await chooseAnnotator(S.config.annotator, true);
  else askAnnotator();
}

function askAnnotator(errorMsg) {
  const card = $("#modal-card");
  card.innerHTML = "";
  const input = el("input", { id: "ann-input", placeholder: "annotator_a hoặc annotator_b", autocomplete: "off" });
  card.append(
    el("h3", {}, "Chọn mã annotator"),
    el("p", {}, "Mỗi thành viên dùng ", el("b", {}, "một bản công cụ riêng"), " trên máy của mình với một mã khác nhau ",
      "(ví dụ ", el("code", {}, "annotator_a"), ", ", el("code", {}, "annotator_b"), "). Sau khi chọn, bản cài đặt này ",
      "gắn với mã đó để tránh xem hoặc ghi đè nhãn của người khác."),
    input,
    el("div", {}, errorMsg ? el("p", { class: "msg err" }, errorMsg) : ""),
    el("div", {}, el("button", { class: "primary", onclick: () => chooseAnnotator(input.value.trim()) }, "Bắt đầu")),
  );
  $("#modal").classList.remove("hidden");
  input.focus();
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") chooseAnnotator(input.value.trim()); });
}

async function chooseAnnotator(id, silent = false) {
  try {
    const r = await api("POST", "annotator", {}, { annotator_id: id });
    S.annotator = r.annotator;
  } catch (e) { if (silent) throw e; askAnnotator(e.message); return; }
  $("#modal").classList.add("hidden");
  $("#who-annotator").textContent = `Annotator: ${S.annotator}`;
  const last = localStorage.getItem(`se363:${S.annotator}:dataset`);
  const names = S.config.datasets.map((d) => d.name);
  S.dataset = names.includes(last) ? last : (names.includes("pilot") ? "pilot" : names[0]);
  $("#dataset-select").value = S.dataset;
  await loadDataset();
}

async function loadDataset() {
  await flushSave();
  localStorage.setItem(`se363:${S.annotator}:dataset`, S.dataset);
  await refreshList();
  const last = localStorage.getItem(storeKey("last"));
  const ids = S.list.map((a) => a.article_id);
  await openArticle(ids.includes(last) ? last : ids[0]);
}

async function refreshList() {
  S.list = (await api("GET", "articles", base())).articles;
  renderList();
}

/* ---------------- list / navigation ---------------- */
function renderList() {
  const filter = $("#filter-select").value;
  const q = $("#search-id").value.trim().toLowerCase();
  const ol = $("#article-list");
  ol.innerHTML = "";
  const counts = { not_started: 0, in_progress: 0, completed: 0 };
  S.list.forEach((a, i) => {
    counts[a.status]++;
    if (filter === "needs_review" ? !a.needs_review : (filter !== "all" && a.status !== filter)) return;
    if (q && !a.article_id.startsWith(q)) return;
    const li = el("li", { class: S.article && a.article_id === S.article.article_id ? "current" : "", title: a.article_id,
      onclick: () => openArticle(a.article_id) },
      el("span", { class: "st", title: STATUS_VI[a.status] }, STATUS_ICON[a.status] + (a.needs_review ? "⚑" : "")),
      el("span", {}, el("div", { class: "t" }, `${i + 1}. ${a.title || ""}`),
        el("div", { class: "muted" }, `${a.source} · ${a.article_id.slice(0, 10)}`)));
    ol.append(li);
  });
  const n = S.list.length || 1;
  $(".bar-done").style.width = `${(100 * counts.completed) / n}%`;
  $(".bar-wip").style.width = `${(100 * counts.in_progress) / n}%`;
  $("#progress-text").textContent =
    `Hoàn thành ${counts.completed}/${S.list.length} · đang làm ${counts.in_progress} · chưa làm ${counts.not_started}`;
}

async function openArticle(id) {
  if (!id) return;
  await flushSave();
  const r = await api("GET", "article", { ...base(), id });
  S.article = r.article; S.work = r.work; S.validation = r.validation;
  S.cps = { title: Array.from(S.article.title || ""), clean_content: Array.from(S.article.clean_content || "") };
  S.history = []; S.future = []; S.lastSel = null;
  S.selectedEvent = S.work.events.length ? S.work.events[0].uid : null;
  localStorage.setItem(storeKey("last"), id);
  $("#viewer").scrollTop = 0;
  renderAll();
  setSaveState(S.work.updated_at ? `Đã lưu ${fmtTime(S.work.updated_at)}` : "Chưa có thay đổi");
  renderList();
  setTimeout(checkReadToEnd, 50);
}

function step(delta) {
  const ids = S.list.map((a) => a.article_id);
  const i = ids.indexOf(S.article?.article_id);
  const j = i + delta;
  if (j >= 0 && j < ids.length) openArticle(ids[j]);
}

/* ---------------- article rendering ---------------- */
function currentEvent() { return S.work?.events.find((e) => e.uid === S.selectedEvent) || null; }

function renderArticle() {
  const a = S.article;
  $("#article-meta").textContent =
    `${a.source} · đăng ${a.published_at || a.published_date || "?"} · ID ${a.article_id} · phiên bản ${a.article_version} · ${S.cps.clean_content.length} ký tự`;
  for (const field of ["title", "clean_content"]) {
    const container = field === "title" ? $("#f-title") : $("#f-content");
    const cps = S.cps[field];
    const ents = S.work.entities.filter((e) => e.field === field);
    const ev = currentEvent();
    const evid = ev ? ev.evidence.filter((s) => s.field === field) : [];
    const points = new Set([0, cps.length]);
    for (const s of ents.concat(evid)) { points.add(s.start); points.add(s.end); }
    const sorted = [...points].filter((p) => p >= 0 && p <= cps.length).sort((x, y) => x - y);
    const frag = document.createDocumentFragment();
    for (let i = 0; i < sorted.length - 1; i++) {
      const s = sorted[i], e = sorted[i + 1];
      const ent = ents.find((x) => x.start <= s && e <= x.end);
      const inEvid = evid.some((x) => x.start <= s && e <= x.end);
      const span = el("span", { class: "seg" + (ent ? ` ent ${ent.label}` : "") + (inEvid ? " evid" : ""), "data-s": s });
      if (ent) { span.dataset.uid = ent.uid; span.title = `${ent.label}: ${ent.text}`; }
      span.textContent = cps.slice(s, e).join("");
      frag.append(span);
    }
    container.replaceChildren(frag);
  }
}

function pointToCp(node, offset) {
  if (node.nodeType === Node.TEXT_NODE) {
    const seg = node.parentElement.closest(".seg");
    if (!seg) return null;
    let head = node.data.slice(0, offset);
    if (/[\uD800-\uDBFF]$/.test(head)) head = head.slice(0, -1);
    return Number(seg.dataset.s) + cpLen(head);
  }
  if (node.classList?.contains("seg")) return Number(node.dataset.s) + (offset > 0 ? cpLen(node.textContent) : 0);
  if (node.classList?.contains("field")) {
    const kids = node.children;
    if (offset < kids.length) return Number(kids[offset].dataset.s);
    return S.cps[node.dataset.field].length;
  }
  return null;
}

function readSelection() {
  const sel = window.getSelection();
  if (!sel.rangeCount || sel.isCollapsed) return null;
  const r = sel.getRangeAt(0);
  const f1 = (r.startContainer.nodeType === 1 ? r.startContainer : r.startContainer.parentElement).closest(".field");
  const f2 = (r.endContainer.nodeType === 1 ? r.endContainer : r.endContainer.parentElement).closest(".field");
  if (!f1 || f1 !== f2) return f1 || f2 ? { error: "Vùng chọn phải nằm trọn trong tiêu đề hoặc trong nội dung." } : null;
  const field = f1.dataset.field;
  let start = pointToCp(r.startContainer, r.startOffset), end = pointToCp(r.endContainer, r.endOffset);
  if (start == null || end == null) return null;
  const cps = S.cps[field];
  while (start < end && /\s/u.test(cps[start])) start++;
  while (end > start && /\s/u.test(cps[end - 1])) end--;
  if (start >= end) return null;
  return { field, start, end, text: cps.slice(start, end).join("") };
}

function currentSel() {
  const fresh = readSelection();
  if (fresh && !fresh.error) S.lastSel = fresh;
  return fresh || S.lastSel;
}

/* ---------------- mutations ---------------- */
function snapshot() { return JSON.stringify(EDITABLE.reduce((o, k) => ((o[k] = S.work[k]), o), {})); }
function mutate(fn) {
  S.history.push(snapshot());
  if (S.history.length > 200) S.history.shift();
  S.future = [];
  fn();
  afterChange();
}
function restore(snap) { Object.assign(S.work, JSON.parse(snap)); afterChange(); }
function undo() { if (!S.history.length) return; S.future.push(snapshot()); restore(S.history.pop()); }
function redo() { if (!S.future.length) return; S.history.push(snapshot()); restore(S.future.pop()); }
function afterChange() {
  if (S.selectedEvent && !S.work.events.some((e) => e.uid === S.selectedEvent)) S.selectedEvent = S.work.events[0]?.uid || null;
  renderAll(); scheduleSave();
}

function overlaps(span, exceptUid) {
  return S.work.entities.find((e) => e.uid !== exceptUid && e.field === span.field && e.start < span.end && span.start < e.end);
}

function addEntity(label) {
  const sel = currentSel();
  if (!sel || sel.error) { toast(sel?.error || "Hãy bôi đen một đoạn văn bản trước.", true); return; }
  const clash = overlaps(sel);
  if (clash) {
    if (clash.start === sel.start && clash.end === sel.end) {
      if (clash.label === label) { toast("Thực thể này đã được gán.", true); return; }
      mutate(() => { clash.label = label; });
      hideToolbar(); toast(`Đã đổi nhãn thành ${label}.`); return;
    }
    toast(`Không được chồng lấn với thực thể "${clash.text}" (${clash.label}). Hãy xoá hoặc sửa thực thể đó trước.`, true, 5000);
    return;
  }
  mutate(() => { S.work.entities.push({ uid: uid(), ...sel, label }); S.work.no_entities_confirmed = false; });
  hideToolbar(); window.getSelection().removeAllRanges();
}

function addEvidence() {
  const sel = currentSel();
  const ev = currentEvent();
  if (!ev) { toast("Chưa có sự kiện được chọn. Hãy tạo hoặc chọn một sự kiện ở tab Sự kiện.", true); return; }
  if (!sel || sel.error) { toast(sel?.error || "Hãy bôi đen đoạn evidence trước.", true); return; }
  if (ev.evidence.some((s) => s.field === sel.field && s.start === sel.start && s.end === sel.end)) {
    toast("Đoạn evidence này đã có.", true); return;
  }
  mutate(() => { ev.evidence.push({ ...sel }); });
  hideToolbar(); window.getSelection().removeAllRanges(); switchTab("events");
}

/* ---------------- toolbar & entity menu ---------------- */
function showToolbar(rect) {
  const tb = $("#toolbar");
  $("#toolbar-text").textContent = `“${S.lastSel.text}”`;
  $("#tb-evidence").disabled = !currentEvent();
  $("#tb-evidence").title = currentEvent() ? "Thêm làm evidence cho sự kiện đang chọn" : "Chưa chọn sự kiện";
  tb.classList.remove("hidden");
  const x = Math.min(window.innerWidth - tb.offsetWidth - 8, Math.max(8, rect.left));
  const y = rect.bottom + 8 + tb.offsetHeight > window.innerHeight ? rect.top - tb.offsetHeight - 8 : rect.bottom + 8;
  tb.style.left = `${x}px`; tb.style.top = `${y}px`;
}
function hideToolbar() { $("#toolbar").classList.add("hidden"); }

function showEntityMenu(ent, x, y) {
  const m = $("#entity-menu");
  m.innerHTML = "";
  m.append(el("span", { class: "sel-preview" }, `“${ent.text}”`));
  for (const l of LABELS) {
    m.append(el("button", { class: `lab ${l}`, disabled: l === ent.label,
      onclick: () => { mutate(() => { ent.label = l; }); hideEntityMenu(); } }, l));
  }
  m.append(el("button", { class: "danger", onclick: () => { deleteEntity(ent.uid); hideEntityMenu(); } }, "Xoá"));
  m.classList.remove("hidden");
  m.style.left = `${Math.min(window.innerWidth - m.offsetWidth - 8, x)}px`;
  m.style.top = `${y + 14}px`;
}
function hideEntityMenu() { $("#entity-menu").classList.add("hidden"); }

function deleteEntity(entUid) {
  const ent = S.work.entities.find((e) => e.uid === entUid);
  if (!ent) return;
  mutate(() => {
    S.work.entities = S.work.entities.filter((e) => e.uid !== entUid);
    if (ent.label === "COMPANY" && !S.work.entities.some((e) => e.label === "COMPANY" && e.text === ent.text)) {
      const used = S.work.events.filter((ev) => ev.participants.includes(ent.text));
      if (used.length) toast(`"${ent.text}" vẫn đang là participant của ${used.length} sự kiện: hãy kiểm tra tab Sự kiện.`, true, 5000);
    }
  });
}

/* ---------------- NER tab ---------------- */
function renderLabelHelp() {
  const box = $("#label-help");
  box.innerHTML = "";
  for (const l of LABELS) box.append(el("div", { style: `border-left-color: var(--${l}-b)` }, el("b", {}, l), " – ", LABEL_HELP[l]));
}

function renderEntities() {
  const tbody = $("#entity-table tbody");
  tbody.innerHTML = "";
  const ents = [...S.work.entities].sort((a, b) => (a.field === b.field ? a.start - b.start : a.field === "title" ? -1 : 1));
  $("#entity-count").textContent = `(${ents.length})`;
  ents.forEach((e, i) => {
    const sel = el("select", { onchange: (ev) => mutate(() => { e.label = ev.target.value; }) },
      LABELS.map((l) => el("option", { value: l, selected: l === e.label }, l)));
    tbody.append(el("tr", {},
      el("td", {}, i + 1),
      el("td", { style: "cursor:pointer", title: "Cuộn tới vị trí trong bài", onclick: () => flashSpan(e) }, e.text),
      el("td", {}, sel),
      el("td", { class: "muted" }, `${e.field === "title" ? "tiêu đề" : "nội dung"} ${e.start}–${e.end}`),
      el("td", {}, el("button", { class: "danger", title: "Xoá", onclick: () => deleteEntity(e.uid) }, "✕"))));
  });
}

function flashSpan(span) {
  const container = span.field === "title" ? $("#f-title") : $("#f-content");
  const seg = [...container.children].find((c) => Number(c.dataset.s) === span.start);
  if (!seg) return;
  seg.scrollIntoView({ block: "center", behavior: "smooth" });
  seg.classList.add("flash"); setTimeout(() => seg.classList.remove("flash"), 1200);
}

/* ---------------- events tab ---------------- */
function companyTexts() { return [...new Set(S.work.entities.filter((e) => e.label === "COMPANY").map((e) => e.text))]; }

function renderEvents() {
  const list = $("#event-list");
  list.innerHTML = "";
  const companies = companyTexts();
  $("#no-events-wrap").classList.toggle("hidden", S.work.events.length > 0);
  $("#no-events").checked = !!S.work.no_events_confirmed;
  S.work.events.forEach((ev, i) => {
    const card = el("div", { class: "event-card" + (ev.uid === S.selectedEvent ? " selected" : "") });
    const radio = el("input", { type: "radio", name: "selev", checked: ev.uid === S.selectedEvent,
      title: "Chọn sự kiện này để thêm evidence", onchange: () => { S.selectedEvent = ev.uid; renderAll(); } });
    const typeSel = el("select", { onchange: (e) => mutate(() => {
      const before = ev.event_type;
      ev.event_type = e.target.value || null;
      if (S.work.arguments?.[ev.uid] && before !== ev.event_type) delete S.work.arguments[ev.uid];
    }) },
      el("option", { value: "" }, "— chọn loại sự kiện —"),
      EVENT_TYPES.map((t) => el("option", { value: t, selected: t === ev.event_type }, `${t} · ${EVENT_TYPE_VI[t]}`)));
    card.append(el("h4", {}, radio, `Sự kiện ${i + 1}`, typeSel,
      el("button", { class: "danger", title: "Xoá sự kiện", onclick: () => {
        if (confirm(`Xoá sự kiện ${i + 1}?`)) mutate(() => {
          S.work.events = S.work.events.filter((x) => x.uid !== ev.uid);
          if (S.work.arguments) delete S.work.arguments[ev.uid];
        });
      } }, "✕")));
    const chips = el("div", { class: "chips" });
    if (!companies.length) chips.append(el("span", { class: "muted small" }, "Chưa có COMPANY nào được gán (participant có thể để trống)."));
    for (const name of companies) {
      chips.append(el("label", {}, el("input", { type: "checkbox", checked: ev.participants.includes(name),
        onchange: (e) => mutate(() => {
          ev.participants = e.target.checked ? [...ev.participants, name] : ev.participants.filter((p) => p !== name);
        }) }), name));
    }
    for (const stale of ev.participants.filter((p) => !companies.includes(p))) {
      chips.append(el("label", { class: "bad", title: "Không còn là COMPANY đã gán" }, `⚠ ${stale}`,
        el("button", { onclick: () => mutate(() => { ev.participants = ev.participants.filter((p) => p !== stale); }) }, "bỏ")));
    }
    card.append(el("div", { class: "row" }, el("b", { class: "small" }, "Participants "),
      el("span", { class: "muted small" }, ev.participants.length ? "" : "(rỗng – hợp lệ nếu không có doanh nghiệp trực tiếp tham gia)"), chips));
    const evBox = el("div", { class: "row" }, el("b", { class: "small" }, `Evidence (${ev.evidence.length})`));
    if (!ev.evidence.length) evBox.append(el("div", { class: "msg warn" }, "Cần ít nhất một đoạn evidence nguyên văn."));
    ev.evidence.forEach((s, k) => evBox.append(el("div", { class: "evid-item" },
      el("span", { style: "cursor:pointer", onclick: () => { S.selectedEvent = ev.uid; renderAll(); flashSpan(s); } }, s.text),
      el("button", { class: "danger", title: "Xoá evidence", onclick: () => mutate(() => { ev.evidence.splice(k, 1); }) }, "✕"))));
    card.append(evBox);
    if (ARG_TYPES.includes(ev.event_type)) card.append(renderArgCard(ev));
    list.append(card);
  });
}

function addEvent() {
  mutate(() => {
    const ev = { uid: "ev_" + uid().slice(0, 12), event_type: null, participants: [], evidence: [] };
    S.work.events.push(ev); S.selectedEvent = ev.uid; S.work.no_events_confirmed = false;
  });
}

/* ---------------- arguments (inside each earnings / business_deal event card) ---------------- */
const ARG_TYPES = ["earnings", "business_deal"];
const SLOT_VI = { unreviewed: "chưa xem xét", filled: "có giá trị", not_stated: "đã xem, không có thông tin" };
const newSlot = () => ({ status: "unreviewed", value: null, evidence: [] });
function emptyArgs(type) {
  return type === "earnings"
    ? { company: newSlot(), reporting_period: newSlot(), metrics: { status: "unreviewed", items: [] } }
    : { parties: { status: "unreviewed", items: [] }, deal_object: newSlot(), deal_value: newSlot(),
        time_expression: newSlot(), event_date: { status: "unreviewed", value: null, basis: null } };
}
function argEntry(ev) {
  /* The stored entry, or a detached draft that is attached on the first edit (rendering never saves). */
  const stored = (S.work.arguments || {})[ev.uid];
  if (stored && stored.event_type === ev.event_type) return stored;
  return { event_type: ev.event_type, values: emptyArgs(ev.event_type), flags: [] };
}
function argMutator(ev, entry) {
  return (fn) => mutate(() => { S.work.arguments = S.work.arguments || {}; S.work.arguments[ev.uid] = entry; fn(); });
}
function unreviewedCount(values) {
  let total = 0, open = 0;
  const visit = (slot) => { total += 1; if (slot.status === "unreviewed") open += 1; };
  for (const slot of Object.values(values)) {
    visit(slot);
    for (const item of slot.items || []) {
      for (const [k, sub] of Object.entries(item)) {
        if (k === "role") { total += 1; if (sub === "unreviewed") open += 1; } else visit(sub);
      }
    }
  }
  return { total, open };
}
function statusBadge(status) { return el("span", { class: `slot-badge ${status}` }, SLOT_VI[status]); }

function slotRow(m, slot, label, { required = false } = {}) {
  /* An extractive field: its value is always the text of a span selected in the article. */
  const val = slot.status === "filled"
    ? el("span", { class: "slot-val" }, slot.evidence.map((sp, k) => el("span", { class: "slot-span",
        title: `${sp.field} ${sp.start}–${sp.end} · bấm để xem trong bài`, onclick: () => flashSpan(sp) },
        k === 0 ? sp.text : `+${sp.field === "title" ? "tiêu đề" : "nội dung"}`)))
    : el("span", { class: "slot-val muted" }, slot.status === "not_stated" ? "null" : "—");
  const take = el("button", { title: "Lấy đoạn đang bôi đen trong bài làm giá trị (lưu vị trí nguồn)",
    onmousedown: (e) => e.preventDefault(), onclick: () => {
      const sel = currentSel();
      if (!sel || sel.error) { toast(sel?.error || "Hãy bôi đen đoạn nguồn trong bài trước.", true); return; }
      const span = { field: sel.field, start: sel.start, end: sel.end, text: sel.text };
      m(() => {
        if (slot.status === "filled" && slot.value === sel.text) {
          if (!slot.evidence.some((x) => x.field === span.field && x.start === span.start)) slot.evidence.push(span);
        } else { slot.status = "filled"; slot.value = sel.text; slot.evidence = [span]; }
      });
    } }, "⤓ vùng chọn");
  const none = required ? null : el("button", { title: "Đã đọc toàn bài, không có thông tin cho sự kiện này",
    onclick: () => m(() => { slot.status = "not_stated"; slot.value = null; slot.evidence = []; }) }, "∅ không có");
  const reset = el("button", { class: "ghost", title: "Đưa về trạng thái chưa xem xét",
    onclick: () => m(() => { slot.status = "unreviewed"; slot.value = null; slot.evidence = []; }) }, "↺");
  return el("div", { class: `argf ${slot.status}` }, el("label", { class: "small" }, label), val,
    el("span", { class: "argf-actions" }, take, none, reset, statusBadge(slot.status)));
}

function listHeader(m, list, label, addBtn) {
  const none = el("button", { disabled: list.items.length > 0, title: "Bài không nêu mục nào cho sự kiện này",
    onclick: () => m(() => { list.status = "not_stated"; }) }, "∅ không có");
  return el("div", { class: `list-head argl ${list.status}` }, el("b", { class: "small" }, `${label} (${list.items.length})`),
    addBtn, none, statusBadge(list.status));
}
function afterRemove(list) { if (!list.items.length) list.status = "unreviewed"; }

function renderArgCard(ev) {
  const entry = argEntry(ev);
  const m = argMutator(ev, entry);
  const v = entry.values;
  const { total, open } = unreviewedCount(v);
  const box = el("div", { class: "arg-box" + (open ? " open" : "") });
  box.append(el("div", { class: "arg-title" }, el("b", {}, "Argument"),
    el("span", { class: open ? "bad small" : "ok small" }, open ? ` ${open}/${total} trường chưa xem xét` : " ✔ đã xem xét đủ"),
    el("span", { class: "muted small" }, " · đọc toàn bài; chỉ lấy thông tin của đúng sự kiện này")));
  if (ev.event_type === "earnings") {
    box.append(slotRow(m, v.company, "Công ty"), slotRow(m, v.reporting_period, "Kỳ báo cáo"));
    const add = el("button", { onclick: () => m(() => {
      v.metrics.items.push({ metric: newSlot(), value: newSlot(), period: newSlot() }); v.metrics.status = "filled";
    }) }, "＋ Thêm cặp chỉ tiêu – giá trị – kỳ");
    box.append(listHeader(m, v.metrics, "Chỉ tiêu", add));
    v.metrics.items.forEach((item, k) => box.append(el("div", { class: "sub" },
      el("div", { class: "small muted" }, `Cặp ${k + 1}`),
      slotRow(m, item.metric, "Chỉ tiêu", { required: true }), slotRow(m, item.value, "Giá trị"),
      slotRow(m, item.period, "Kỳ riêng"),
      el("button", { class: "danger", onclick: () => m(() => { v.metrics.items.splice(k, 1); afterRemove(v.metrics); }) },
        "Xoá cặp này"))));
  } else {
    const add = el("button", { onmousedown: (e) => e.preventDefault(), onclick: () => {
      const picked = currentSel();
      const sel = picked && !picked.error ? picked : null;
      m(() => {
        const name = sel ? { status: "filled", value: sel.text,
          evidence: [{ field: sel.field, start: sel.start, end: sel.end, text: sel.text }] } : newSlot();
        v.parties.items.push({ name, role: "unreviewed" }); v.parties.status = "filled";
      });
    } }, "＋ Thêm bên (lấy vùng chọn nếu có)");
    box.append(listHeader(m, v.parties, "Các bên", add));
    v.parties.items.forEach((party, k) => {
      const role = el("select", { class: party.role === "unreviewed" ? "unreviewed" : "",
        onchange: (e) => m(() => { party.role = e.target.value === "__null" ? null : e.target.value; }) },
        el("option", { value: "unreviewed", selected: party.role === "unreviewed" }, "— chưa xem xét —"),
        ROLES.filter(Boolean).map((r) => el("option", { value: r, selected: party.role === r }, r)),
        el("option", { value: "__null", selected: party.role === null }, "null (không đủ căn cứ)"));
      box.append(el("div", { class: "sub" }, el("div", { class: "small muted" }, `Bên ${k + 1}`),
        slotRow(m, party.name, "Tên", { required: true }),
        el("div", { class: `argf ${party.role === "unreviewed" ? "unreviewed" : "filled"}` },
          el("label", { class: "small" }, "Vai trò"), role,
          el("span", { class: "argf-actions" }, statusBadge(party.role === "unreviewed" ? "unreviewed" : "filled"))),
        el("button", { class: "danger", onclick: () => m(() => { v.parties.items.splice(k, 1); afterRemove(v.parties); }) },
          "Xoá bên này")));
    });
    box.append(slotRow(m, v.deal_object, "Đối tượng"), slotRow(m, v.deal_value, "Giá trị giao dịch"),
      slotRow(m, v.time_expression, "Thời gian"));
    const d = v.event_date;
    const dateInput = el("input", { value: d.value || "", placeholder: "YYYY-MM-DD", size: 11,
      disabled: v.time_expression.status !== "filled",
      onchange: (e) => m(() => {
        const val = e.target.value.trim();
        if (!/^\d{4}-\d{2}-\d{2}$/.test(val) || Number.isNaN(Date.parse(val))) { toast("Ngày phải theo dạng YYYY-MM-DD.", true); return; }
        d.status = "filled"; d.value = val; d.basis = d.basis || "explicit";
      }) });
    const basis = el("select", { disabled: d.status !== "filled", onchange: (e) => m(() => { d.basis = e.target.value; }) },
      el("option", { value: "explicit", selected: d.basis === "explicit" }, "ngày ghi rõ trong bài"),
      el("option", { value: "relative_to_published_at", selected: d.basis === "relative_to_published_at" }, "tính từ ngày đăng"));
    box.append(el("div", { class: `argf ${d.status}` }, el("label", { class: "small" }, "Ngày (ISO)"),
      el("span", {}, dateInput, " ", basis),
      el("span", { class: "argf-actions" },
        el("button", { onclick: () => m(() => { d.status = "not_stated"; d.value = null; d.basis = null; }) }, "∅ không có"),
        el("button", { class: "ghost", onclick: () => m(() => { d.status = "unreviewed"; d.value = null; d.basis = null; }) }, "↺"),
        statusBadge(d.status))));
    if (v.time_expression.status !== "filled") box.append(el("div", { class: "small muted" }, "Ngày chỉ điền được khi đã có Thời gian."));
  }
  const flags = el("div", { class: "chips" });
  for (const f of S.config.argument_flags) {
    flags.append(el("label", {}, el("input", { type: "checkbox", checked: entry.flags.includes(f),
      onchange: (e) => m(() => { entry.flags = e.target.checked ? [...entry.flags, f] : entry.flags.filter((x) => x !== f); }) }), f));
  }
  box.append(el("div", { class: "row" }, el("b", { class: "small" }, "Cờ argument "), flags));
  return box;
}

/* ---------------- check & complete tab ---------------- */
function renderCheck() {
  const v = S.validation || { errors: [], warnings: [], completion_blockers: [] };
  const body = $("#check-body");
  body.innerHTML = "";
  body.append(el("p", {}, "Trạng thái: ", el("span", { class: `status-badge ${S.work.status}` }, STATUS_VI[S.work.status]),
    S.work.completed_at ? ` (lúc ${fmtTime(S.work.completed_at)})` : ""));
  body.append(el("p", { class: "small" }, S.work.read_to_end ? "✔ Đã cuộn tới cuối bài." : "✘ Chưa cuộn tới cuối bài (cần đọc hết bài)."));
  body.append(el("label", { class: "confirm" + (S.work.entities.length ? " hidden" : "") },
    el("input", { type: "checkbox", checked: !!S.work.no_entities_confirmed,
      onchange: (e) => mutate(() => { S.work.no_entities_confirmed = e.target.checked; }) }),
    " Tôi xác nhận bài ", el("b", {}, "không có thực thể"), " nào thuộc 4 nhãn."));
  body.append(el("label", { class: "confirm" + (S.work.events.length ? " hidden" : "") },
    el("input", { type: "checkbox", checked: !!S.work.no_events_confirmed,
      onchange: (e) => mutate(() => { S.work.no_events_confirmed = e.target.checked; }) }),
    " Tôi xác nhận bài ", el("b", {}, "không có sự kiện"), "."));
  body.append(el("h4", {}, `Lỗi (${v.errors.length})`));
  if (!v.errors.length) body.append(el("div", { class: "msg muted" }, "Không có lỗi cấu trúc."));
  v.errors.forEach((m) => body.append(el("div", { class: "msg err" }, "✘ " + m)));
  body.append(el("h4", {}, `Cảnh báo (${v.warnings.length})`));
  v.warnings.forEach((m) => body.append(el("div", { class: "msg warn" }, "⚠ " + m)));
  if (v.warnings.length) {
    body.append(el("label", { class: "confirm" }, el("input", { type: "checkbox",
      checked: S.work.warnings_acknowledged === v.warnings_sha256,
      onchange: (e) => mutate(() => { S.work.warnings_acknowledged = e.target.checked ? v.warnings_sha256 : null; }) }),
    " Tôi đã xem các cảnh báo; những chỗ giữ nguyên là có chủ đích."));
  } else body.append(el("div", { class: "msg muted" }, "Không có cảnh báo."));
  body.append(el("h4", {}, "Cờ rà soát và ghi chú"));
  const flags = el("div", { class: "chips" });
  for (const f of S.config.article_flags) {
    flags.append(el("label", {}, el("input", { type: "checkbox", checked: S.work.flags.includes(f),
      onchange: (e) => mutate(() => {
        S.work.flags = e.target.checked ? [...S.work.flags, f] : S.work.flags.filter((x) => x !== f);
      }) }), f));
  }
  body.append(flags);
  body.append(el("label", { class: "confirm" }, el("input", { type: "checkbox", checked: !!S.work.needs_review,
    onchange: (e) => mutate(() => { S.work.needs_review = e.target.checked; }) }), " ⚑ Cần review (needs_review)"));
  const note = el("textarea", { rows: 3, style: "width:100%", placeholder: "Ghi chú, câu hỏi về guideline…" });
  note.value = S.work.note || "";
  note.addEventListener("change", (e) => mutate(() => { S.work.note = e.target.value; }));
  body.append(note);
  body.append(el("h4", {}, "Hoàn thành"));
  v.completion_blockers.forEach((m) => body.append(el("div", { class: "msg err" }, "• " + m)));
  if (S.work.status === "completed") {
    body.append(el("button", { onclick: () => setStatus("in_progress") }, "Mở lại để sửa"));
  } else {
    body.append(el("button", { class: "primary", disabled: v.completion_blockers.length > 0,
      onclick: () => setStatus("completed") }, "✔ Đánh dấu hoàn thành"));
  }
}

async function setStatus(status) {
  await flushSave();
  try {
    const r = await api("POST", "status", { ...base(), id: S.article.article_id }, { status });
    S.work = r.work; S.validation = r.validation;
    renderAll(); await refreshList();
    toast(status === "completed" ? "Đã đánh dấu hoàn thành." : "Đã mở lại bài.");
  } catch (e) { toast(e.message, true, 6000); }
}

/* ---------------- guideline ---------------- */
function inlineMd(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
    .replace(/\[([^\]]+)\]\((https?:[^)]+)\)/g, "$1");
}
function renderGuide() {
  const lines = S.guideMd.split("\n");
  let html = "", i = 0, n = 0;
  const toc = [];
  while (i < lines.length) {
    const line = lines[i];
    if (line.startsWith("```")) {
      const buf = []; i++;
      while (i < lines.length && !lines[i].startsWith("```")) buf.push(lines[i++]);
      html += `<pre>${inlineMd(buf.join("\n")).replace(/<\/?(code|b)>/g, "")}</pre>`; i++; continue;
    }
    const h = line.match(/^(#{1,4})\s+(.*)$/);
    if (h) { const id = `g${n++}`; toc.push([h[1].length, h[2], id]); html += `<h${h[1].length} id="${id}">${inlineMd(h[2])}</h${h[1].length}>`; i++; continue; }
    if (line.startsWith("|")) {
      const rows = [];
      while (i < lines.length && lines[i].startsWith("|")) rows.push(lines[i++]);
      html += "<table>" + rows.filter((r) => !/^\|\s*-/.test(r)).map((r, k) =>
        "<tr>" + r.replace(/^\||\|$/g, "").split("|").map((c) => (k === 0 ? `<th>${inlineMd(c.trim())}</th>` : `<td>${inlineMd(c.trim())}</td>`)).join("") + "</tr>").join("") + "</table>";
      continue;
    }
    if (/^\s*([-*]|\d+\.)\s/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*([-*]|\d+\.)\s/.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*]|\d+\.)\s/, ""));
      html += "<ul>" + items.map((t) => `<li>${inlineMd(t)}</li>`).join("") + "</ul>"; continue;
    }
    if (line.trim()) html += `<p>${inlineMd(line)}</p>`;
    i++;
  }
  $("#guide-body").innerHTML = html;
  $("#guide-toc").innerHTML = "";
  for (const [lvl, text, id] of toc.filter((t) => t[0] <= 3)) {
    $("#guide-toc").append(el("a", { href: "#", style: `padding-left:${(lvl - 1) * 10}px`,
      onclick: (e) => { e.preventDefault(); document.getElementById(id).scrollIntoView(); } }, text));
  }
}
function searchGuide(q) {
  const body = $("#guide-body");
  body.querySelectorAll("mark").forEach((m) => m.replaceWith(m.textContent));
  body.normalize();
  if (!q || q.length < 2) return;
  const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
  const hits = [];
  while (walker.nextNode()) if (walker.currentNode.data.toLowerCase().includes(q.toLowerCase())) hits.push(walker.currentNode);
  for (const node of hits) {
    const idx = node.data.toLowerCase().indexOf(q.toLowerCase());
    const mid = node.splitText(idx); mid.splitText(q.length);
    const mark = document.createElement("mark"); mark.textContent = mid.data; mid.replaceWith(mark);
  }
  body.querySelector("mark")?.scrollIntoView({ block: "center" });
}

/* ---------------- saving ---------------- */
function fmtTime(iso) { try { return new Date(iso).toLocaleTimeString("vi-VN"); } catch { return iso; } }
function setSaveState(text, err = false) { const s = $("#save-state"); s.textContent = text; s.classList.toggle("err", err); }
function scheduleSave() {
  S.dirty = true; setSaveState("Đang chờ lưu…");
  clearTimeout(S.saveTimer); S.saveTimer = setTimeout(doSave, 400);
}
async function doSave() {
  if (S.inflight || !S.dirty) return;
  S.inflight = true; S.dirty = false;
  const payload = JSON.parse(snapshot());
  payload.revision = S.work.revision;
  const articleId = S.article.article_id;
  try {
    const r = await api("PUT", "work", { ...base(), id: articleId }, payload);
    if (S.article.article_id === articleId) {
      S.work.revision = r.work.revision; S.work.status = r.work.status; S.work.updated_at = r.work.updated_at;
      S.work.completed_at = r.work.completed_at; S.work.created_at = r.work.created_at;
      for (const e of S.work.entities) e.uid = e.uid || uid();
      S.validation = r.validation;
      renderCheck(); renderStatusOnly();
    }
    setSaveState(`Đã lưu ${fmtTime(r.work.updated_at)}`);
  } catch (e) {
    S.dirty = true; setSaveState("LỖI LƯU – " + e.message, true);
    toast("Không lưu được: " + e.message, true, 8000);
  } finally {
    S.inflight = false;
    if (S.dirty) setTimeout(doSave, 300);
  }
}
async function flushSave() {
  clearTimeout(S.saveTimer);
  for (let k = 0; k < 50 && (S.dirty || S.inflight); k++) {
    if (!S.inflight) await doSave(); else await new Promise((r) => setTimeout(r, 100));
  }
}
function renderStatusOnly() {
  const item = S.list.find((a) => a.article_id === S.article.article_id);
  if (item) { item.status = S.work.status; item.needs_review = S.work.needs_review; }
  renderList();
}

function checkReadToEnd() {
  const v = $("#viewer");
  if (!S.work || S.work.read_to_end) return;
  if (v.scrollTop + v.clientHeight >= v.scrollHeight - 30) {
    S.work.read_to_end = true; scheduleSave(); renderCheck();
  }
}

/* ---------------- misc ---------------- */
function switchTab(name) {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.id === `tab-${name}`));
}
function renderAll() { renderArticle(); renderEntities(); renderEvents(); renderCheck(); }

async function doExport() {
  await flushSave();
  try {
    const r = await api("POST", "export", base());
    const p = r.progress.by_status;
    const card = $("#modal-card");
    card.innerHTML = "";
    card.append(el("h3", {}, "Đã xuất kết quả"),
      el("p", {}, `Dataset ${S.dataset}: hoàn thành ${p.completed}, đang làm ${p.in_progress}, chưa làm ${p.not_started}.`),
      el("p", {}, "Thư mục: ", el("code", {}, r.path)),
      el("p", { class: "small" }, "Các tệp: ", r.files.join(", ")),
      el("button", { class: "primary", onclick: () => $("#modal").classList.add("hidden") }, "Đóng"));
    $("#modal").classList.remove("hidden");
  } catch (e) { toast(e.message, true, 6000); }
}

function bindStatic() {
  $("#dataset-select").addEventListener("change", async (e) => { S.dataset = e.target.value; await loadDataset(); });
  $("#filter-select").addEventListener("change", renderList);
  $("#search-id").addEventListener("input", renderList);
  $("#btn-prev").onclick = () => step(-1);
  $("#btn-next").onclick = () => step(1);
  $("#btn-undo").onclick = undo;
  $("#btn-redo").onclick = redo;
  $("#btn-export").onclick = doExport;
  $("#btn-backup").onclick = async () => {
    await flushSave();
    try { const r = await api("POST", "backup", base()); toast("Đã sao lưu: " + r.path); } catch (e) { toast(e.message, true); }
  };
  $("#btn-add-event").onclick = addEvent;
  $("#no-events").onchange = (e) => mutate(() => { S.work.no_events_confirmed = e.target.checked; });
  $("#guide-search").addEventListener("input", (e) => searchGuide(e.target.value.trim()));
  document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  document.querySelectorAll("#toolbar button.lab").forEach((b) => {
    b.addEventListener("mousedown", (e) => e.preventDefault());
    b.addEventListener("click", () => addEntity(b.dataset.label));
  });
  $("#tb-evidence").addEventListener("mousedown", (e) => e.preventDefault());
  $("#tb-evidence").addEventListener("click", addEvidence);
  $("#viewer").addEventListener("scroll", checkReadToEnd);
  $("#viewer").addEventListener("mouseup", (e) => {
    setTimeout(() => {
      const sel = readSelection();
      if (sel && !sel.error) {
        S.lastSel = sel; hideEntityMenu();
        showToolbar(window.getSelection().getRangeAt(0).getBoundingClientRect());
        return;
      }
      if (sel?.error) { toast(sel.error, true); return; }
      hideToolbar();
      const seg = e.target.closest?.(".seg.ent");
      if (seg) {
        const ent = S.work.entities.find((x) => x.uid === seg.dataset.uid);
        if (ent) showEntityMenu(ent, e.clientX, e.clientY);
      } else hideEntityMenu();
    }, 0);
  });
  document.addEventListener("mousedown", (e) => {
    if (!e.target.closest("#entity-menu") && !e.target.closest(".seg.ent")) hideEntityMenu();
    if (!e.target.closest("#toolbar") && !e.target.closest("#viewer")) hideToolbar();
  });
  document.addEventListener("keydown", (e) => {
    const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName);
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !typing) { e.preventDefault(); e.shiftKey ? redo() : undo(); return; }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y" && !typing) { e.preventDefault(); redo(); return; }
    if (e.altKey && e.key === "ArrowLeft") { e.preventDefault(); step(-1); return; }
    if (e.altKey && e.key === "ArrowRight") { e.preventDefault(); step(1); return; }
    if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "Escape") { hideToolbar(); hideEntityMenu(); return; }
    if (["1", "2", "3", "4"].includes(e.key) && S.lastSel && !$("#toolbar").classList.contains("hidden")) addEntity(LABELS[Number(e.key) - 1]);
    if (e.key.toLowerCase() === "e" && S.lastSel && !$("#toolbar").classList.contains("hidden")) addEvidence();
  });
  window.addEventListener("beforeunload", (e) => { if (S.dirty || S.inflight) { e.preventDefault(); e.returnValue = ""; } });
}

init().catch((e) => { document.body.prepend(el("div", { class: "msg err", style: "padding:8px" }, "Không khởi động được: " + e.message)); });
