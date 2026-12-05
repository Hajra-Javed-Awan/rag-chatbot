const $ = (sel) => document.querySelector(sel);

/* ---------- Session (each browser gets its own files) ---------- */
let memorySid = null;

function makeId() {
  const raw = window.crypto && crypto.randomUUID
    ? crypto.randomUUID()
    : Date.now().toString(16) + Math.random().toString(16).slice(2);
  return raw.replace(/[^a-zA-Z0-9]/g, "").slice(0, 32);
}

function getSessionId() {
  try {
    let id = localStorage.getItem("rag_sid");
    if (!id) {
      id = makeId();
      localStorage.setItem("rag_sid", id);
    }
    return id;
  } catch (e) {
    // If localStorage is blocked, the ID lasts only until the page is reloaded
    if (!memorySid) memorySid = makeId();
    return memorySid;
  }
}

const SID = getSessionId();
const authHeaders = () => ({ "X-Session-Id": SID });
let transcript = []; // every message of the chat on screen (used by Download PDF)

/* ---------- Tabs ---------- */
document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
    btn.classList.add("active");
    $("#tab-" + btn.dataset.tab).classList.add("active");
    if (btn.dataset.tab === "metrics") loadMetrics();
  });
});

/* ---------- Sidebar: documents ---------- */
let docNames = [];
let selectedDoc = null; // file used for summary / key points / questions

function setSelectedDoc(name) {
  selectedDoc = name || null;
}

function renderDocList() {
  const list = $("#doc-list");
  list.innerHTML = "";
  docNames.forEach((name) => {
    const li = document.createElement("li");
    li.classList.toggle("selected", name === selectedDoc);
    const b = document.createElement("button");
    b.type = "button";
    b.className = "doc-pick";
    b.textContent = name; // textContent avoids HTML injection
    b.title = "Click to choose this file";
    b.addEventListener("click", () => {
      setSelectedDoc(name);
      renderDocList();
    });
    li.appendChild(b);
    list.appendChild(li);
  });
  updateSuggestions();
}

async function loadStats() {
  try {
    const res = await fetch("/api/stats", { headers: authHeaders() });
    const data = await res.json();
    $("#doc-count").textContent = data.documents;
    $("#docs-title").textContent = data.mode === "uploads" ? "My files" : "Default library";
    $("#clear-btn").hidden = data.mode !== "uploads";
    docNames = data.names;
    // A file counts as "selected" only after the user uploads one or clicks it in the list
    if (!docNames.includes(selectedDoc)) selectedDoc = null;
    renderDocList();
  } catch (e) {
    console.error(e);
  }
}

/* ---------- Upload ---------- */
const dropZone = $("#drop-zone");
const fileInput = $("#file-input");
const statusEl = $("#upload-status");

function setStatus(text, cls) {
  statusEl.textContent = text;
  statusEl.className = "upload-status" + (cls ? " " + cls : "");
}

async function uploadFiles(fileList) {
  const files = Array.from(fileList);
  if (!files.length) return;

  dropZone.classList.add("busy");
  const lines = [];
  let okCount = 0;
  let lastUploaded = null;

  for (let i = 0; i < files.length; i++) {
    const f = files[i];
    setStatus(`(${i + 1}/${files.length}) Processing "${f.name}"... large files can take a while.`);
    const form = new FormData();
    form.append("file", f);
    try {
      const res = await fetch("/api/upload", { method: "POST", headers: authHeaders(), body: form });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Upload failed");
      lines.push(`Done: ${data.filename} (${data.chunks} chunks)`);
      okCount++;
      lastUploaded = data.filename;
    } catch (err) {
      lines.push(`Failed: ${f.name} - ${err.message}`);
    }
  }

  dropZone.classList.remove("busy");
  fileInput.value = "";
  setStatus(lines.join("\n"), okCount === files.length ? "ok" : okCount ? "" : "err");
  if (lastUploaded) setSelectedDoc(lastUploaded);
  await loadStats();
  if (okCount) addMessage(`${okCount} file(s) ready. You can now ask questions about them.`, "bot");
}

fileInput.addEventListener("change", () => uploadFiles(fileInput.files));

["dragenter", "dragover"].forEach((ev) =>
  dropZone.addEventListener(ev, (e) => {
    e.preventDefault();
    dropZone.classList.add("drag");
  })
);
["dragleave", "drop"].forEach((ev) =>
  dropZone.addEventListener(ev, (e) => {
    e.preventDefault();
    dropZone.classList.remove("drag");
  })
);
dropZone.addEventListener("drop", (e) => uploadFiles(e.dataTransfer.files));

$("#clear-btn").addEventListener("click", async () => {
  if (!confirm("All the files you uploaded will be removed. Continue?")) return;
  try {
    await fetch("/api/clear", { method: "POST", headers: authHeaders() });
    setStatus("Your files were removed.", "ok");
  } catch (e) {
    setStatus("Could not remove your files.", "err");
  }
  loadStats();
});

/* ---------- Chat ---------- */
const chat = $("#chat");

function addMessage(text, cls) {
  const div = document.createElement("div");
  div.className = "msg " + cls;
  div.textContent = text;
  chat.appendChild(div);
  chat.scrollTop = chat.scrollHeight;
  return div;
}

const STOP_WORDS = new Set(["what", "which", "when", "where", "whom", "whose", "this", "that", "these", "those",
  "with", "from", "about", "does", "have", "been", "into", "your", "their", "there", "give", "tell", "explain",
  "define", "write", "list", "show", "please", "document", "file"]);

function keywords(question) {
  const found = new Set();
  ((question || "").toLowerCase().match(/[a-z0-9]{4,}/g) || []).forEach((w) => { if (!STOP_WORDS.has(w)) found.add(w); });
  return [...found].slice(0, 12);
}

// Puts the passage text into `el`, with the question's keywords wrapped in <mark>
function appendHighlighted(el, text, words) {
  if (!words.length) { el.textContent = text; return; }
  const re = new RegExp("(" + words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")", "gi");
  let last = 0;
  let m;
  while ((m = re.exec(text))) {
    if (m.index > last) el.appendChild(document.createTextNode(text.slice(last, m.index)));
    const mark = document.createElement("mark");
    mark.textContent = m[0];
    el.appendChild(mark);
    last = m.index + m[0].length;
  }
  if (last < text.length) el.appendChild(document.createTextNode(text.slice(last)));
}

// "a.pdf (page 3)" for PDFs, "13A.docx - Part 2" for other files (they have no real pages).
// Chats saved before this change have no label: PDFs keep their page, other files show just the name.
function sourceTitle(s) {
  let label = s.label;
  if (label === undefined) label = /\.pdf$/i.test(s.source) && s.page ? "page " + s.page : "";
  if (!label) return s.source;
  return label.startsWith("page") ? `${s.source} (${label})` : `${s.source} - ${label}`;
}

function addSources(msgEl, sources, question) {
  if (!sources || !sources.length) return;
  const words = keywords(question);
  const box = document.createElement("div");
  box.className = "sources";
  box.textContent = "Sources:";
  sources.forEach((s) => {
    const d = document.createElement("details");
    d.className = "source-item";
    const sum = document.createElement("summary");
    sum.textContent = sourceTitle(s);
    const p = document.createElement("p");
    appendHighlighted(p, s.text || "", words); // the part of the passage that matches your question is highlighted
    d.append(sum, p);
    box.appendChild(d);
  });
  msgEl.appendChild(box);
}

// Reads the answer word by word from /api/ask/stream and shows it in `el` while it arrives.
async function askStreaming(question, compare, el) {
  const headers = { "Content-Type": "application/json", ...authHeaders() };
  const body = JSON.stringify({ question, chat_id: currentChatId, doc: selectedDoc, compare });
  const res = await fetch("/api/ask/stream", { method: "POST", headers, body });

  // Old server without streaming, or a browser that cannot stream: use the normal endpoint
  if (res.status === 404 || res.status === 405 || !res.body || !res.body.getReader) {
    const plain = await fetch("/api/ask", { method: "POST", headers, body });
    const data = await plain.json();
    if (!plain.ok) throw new Error(data.detail || "Server error");
    return data;
  }
  if (!res.ok) {
    let detail = "Server error";
    try { detail = (await res.json()).detail || detail; } catch (e) { /* ignore */ }
    throw new Error(detail);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  let acc = "";
  let result = null;
  const handle = (line) => {
    if (!line.trim()) return;
    const ev = JSON.parse(line);
    if (ev.type === "token") {
      acc += ev.text;
      el.textContent = acc;
      chat.scrollTop = chat.scrollHeight;
    } else if (ev.type === "replace") {
      acc = ev.text;
      el.textContent = acc;
    } else if (ev.type === "done") {
      result = ev.result;
    } else if (ev.type === "error") {
      throw new Error(ev.detail);
    }
  };
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let nl;
    while ((nl = buf.indexOf("\n")) >= 0) {
      handle(buf.slice(0, nl));
      buf = buf.slice(nl + 1);
    }
  }
  buf += decoder.decode();
  handle(buf);
  if (!result) throw new Error("The answer was cut off. Please try again.");
  return result;
}

async function sendQuestion(question, compare = null) {
  const input = $("#question");
  const btn = $("#send-btn");
  const token = viewToken; // lets us notice if the user opened another chat while waiting

  const userEl = addMessage(question, "user");
  addUserActions(userEl, question);
  btn.disabled = true;
  suggestionsEl.hidden = true;
  closeCompare();
  const pending = addMessage("Thinking...", "bot");

  try {
    const data = await askStreaming(question, compare, pending);
    if (token === viewToken && data.chat_id) currentChatId = data.chat_id;
    if (token === viewToken) {
      const now = new Date().toISOString();
      transcript.push({ role: "user", content: question, created_at: now });
      transcript.push({ role: "bot", content: data.answer, sources: data.sources, created_at: now });
    }
    updateDownloadBtn();
    loadChats(); // the new chat (or its new position) appears in the sidebar
    pending.textContent = data.answer;
    addSources(pending, data.sources, data.search_query || question);
    addBotActions(pending, { text: data.answer, question, messageId: data.message_id, feedback: null });
  } catch (err) {
    pending.textContent = "Error: " + err.message;
    pending.classList.add("error");
  } finally {
    btn.disabled = false;
    updateSuggestions();
    chat.scrollTop = chat.scrollHeight;
    input.focus();
  }
}

$("#ask-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const input = $("#question");
  const question = input.value.trim();
  if (!question) return;
  input.value = "";
  sendQuestion(question);
});

/* ---------- Suggestion chips ---------- */
const suggestionsEl = $("#suggestions");

const compareBox = $("#compare-box");
const cmpA = $("#cmp-a");
const cmpB = $("#cmp-b");
const cmpNote = $("#cmp-note");

function updateSuggestions() {
  suggestionsEl.hidden = !selectedDoc;
  const cmpChip = suggestionsEl.querySelector(".chip-compare");
  if (cmpChip) cmpChip.hidden = docNames.length < 2; // comparing needs at least two files
  if (!selectedDoc || docNames.length < 2) closeCompare();
}

function closeCompare() {
  compareBox.hidden = true;
  cmpNote.textContent = "";
}

function openCompare() {
  [cmpA, cmpB].forEach((sel) => {
    sel.innerHTML = "";
    docNames.forEach((name) => {
      const o = document.createElement("option");
      o.value = name;
      o.textContent = name;
      sel.appendChild(o);
    });
  });
  const a = docNames.includes(selectedDoc) ? selectedDoc : docNames[0];
  cmpA.value = a;
  cmpB.value = docNames.find((n) => n !== a) || a;
  cmpNote.textContent = "";
  compareBox.hidden = false;
}

$("#cmp-cancel").addEventListener("click", closeCompare);
$("#cmp-go").addEventListener("click", () => {
  if ($("#send-btn").disabled) return;
  if (cmpA.value === cmpB.value) {
    cmpNote.textContent = "Please choose two different files.";
    return;
  }
  sendQuestion(`Compare ${cmpA.value} and ${cmpB.value}`, [cmpA.value, cmpB.value]);
});

suggestionsEl.addEventListener("click", (e) => {
  const chip = e.target.closest(".chip");
  if (!chip || $("#send-btn").disabled || testBusy) return;
  if (!selectedDoc) {
    addMessage("Please upload a PDF first", "bot");
    chat.scrollTop = chat.scrollHeight;
    return;
  }
  if (chip.dataset.test) { startTest(); return; }
  if (chip.dataset.compare) { compareBox.hidden ? openCompare() : closeCompare(); return; }
  $("#question").value = chip.dataset.prompt;
  $("#ask-form").requestSubmit();
});

/* ---------- Evaluation dashboard ---------- */
const NON_METRIC_COLS = ["experiment", "name", "chunk_size", "top_k", "overlap", "embedding", "model"];

function isMetricCol(col) {
  return !NON_METRIC_COLS.includes(col.toLowerCase());
}

async function loadMetrics() {
  const hint = $("#metrics-hint");
  const res = await fetch("/api/metrics");
  const { rows } = await res.json();

  if (!rows.length) {
    hint.textContent = "No results yet. In the terminal run: python -m eval.make_dataset   then:   python -m eval.evaluate_retrieval --top-k 1 3 5";
    $("#metric-cards").innerHTML = "";
    $("#metric-bars").innerHTML = "";
    $("#metrics-table").innerHTML = "";
    return;
  }
  hint.textContent = `${rows.length} experiment(s). The cards show the best value of each metric (1.00 = perfect).`;

  const cols = Object.keys(rows[0]);
  const metricCols = cols.filter((c) => isMetricCol(c) && !isNaN(parseFloat(rows[0][c])));

  // Cards: best value of each metric
  const cards = $("#metric-cards");
  cards.innerHTML = "";
  metricCols.forEach((c) => {
    const best = Math.max(...rows.map((r) => parseFloat(r[c]) || 0));
    const card = document.createElement("div");
    card.className = "card";
    const label = document.createElement("div");
    label.className = "label";
    label.textContent = c.replace(/_/g, " ");
    const value = document.createElement("div");
    value.className = "value";
    value.textContent = best.toFixed(2);
    card.append(label, value);
    cards.appendChild(card);
  });

  // Bars: first column is the label, bar shows the row's average metric
  const bars = $("#metric-bars");
  bars.innerHTML = "";
  const labelCol = cols[0];
  rows.forEach((r) => {
    const vals = metricCols.map((c) => parseFloat(r[c]) || 0);
    const avg = vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : 0;
    const row = document.createElement("div");
    row.className = "bar-row";
    const name = document.createElement("span");
    name.textContent = r[labelCol];
    const track = document.createElement("div");
    track.className = "bar-track";
    const fill = document.createElement("div");
    fill.className = "bar-fill";
    fill.style.width = Math.min(avg, 1) * 100 + "%";
    track.appendChild(fill);
    const num = document.createElement("span");
    num.textContent = avg.toFixed(2);
    row.append(name, track, num);
    bars.appendChild(row);
  });

  // Table
  const table = $("#metrics-table");
  table.innerHTML = "";
  const thead = document.createElement("thead");
  const hr = document.createElement("tr");
  cols.forEach((c) => {
    const th = document.createElement("th");
    th.textContent = c.replace(/_/g, " ");
    hr.appendChild(th);
  });
  thead.appendChild(hr);
  const tbody = document.createElement("tbody");
  rows.forEach((r) => {
    const tr = document.createElement("tr");
    cols.forEach((c) => {
      const td = document.createElement("td");
      td.textContent = r[c];
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });
  table.append(thead, tbody);
}

loadStats();

/* ---------- Voice input (Web Speech API) ----------
   Speech goes IN only. The bot answers in text; speechSynthesis is never used.
   English -> recognised as en-US, Urdu -> recognised as ur-PK.
   The answer language is NOT taken from this dropdown: the server detects it
   from the question text (English / Urdu script). */
const AUTO_SEND = true; // false = only fill the box, press Send yourself

const VOICE_MODES = {
  english: { recog: "en-US" },
  urdu:    { recog: "ur-PK" },
};
const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const micBtn = $("#mic-btn");
const voiceLangSel = $("#voice-lang");
const voiceNote = $("#voice-note");
const questionInput = $("#question");
let recognition = null;
let listening = false;

function setVoiceNote(text, isErr) {
  voiceNote.textContent = text || "";
  voiceNote.className = "voice-note" + (isErr ? " err" : "");
}

function setListening(on) {
  listening = on;
  micBtn.classList.toggle("listening", on);
  micBtn.setAttribute("aria-pressed", String(on));
  micBtn.title = on ? "Stop listening" : "Ask by voice";
}

const VOICE_ERRORS = {
  "not-allowed": "Microphone access was blocked. Allow the microphone for this site in the browser's address bar.",
  "service-not-allowed": "Microphone access was blocked. Allow the microphone for this site in the browser's address bar.",
  "no-speech": "I did not hear anything. Click the mic and try again.",
  "audio-capture": "No microphone was found.",
  "network": "Speech recognition needs an internet connection (Chrome sends the audio to Google).",
  "language-not-supported": "This browser does not support that speech language.",
};

function startListening() {
  const mode = VOICE_MODES[voiceLangSel.value] || VOICE_MODES.english;
  const rec = new SpeechRecognition();
  rec.lang = mode.recog;
  rec.interimResults = true; // show words while speaking
  rec.continuous = false;    // stops by itself after a pause
  rec.maxAlternatives = 1;

  let finalText = "";
  let failed = false;

  rec.onstart = () => {
    setListening(true);
    setVoiceNote("Listening... speak now.");
  };
  rec.onresult = (e) => {
    let interim = "";
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const r = e.results[i];
      if (r.isFinal) finalText += r[0].transcript;
      else interim += r[0].transcript;
    }
    questionInput.value = (finalText + interim).trim();
  };
  rec.onerror = (e) => {
    failed = true;
    if (e.error !== "aborted") setVoiceNote(VOICE_ERRORS[e.error] || "Voice input error: " + e.error, true);
  };
  rec.onend = () => {
    setListening(false);
    recognition = null;
    const text = questionInput.value.trim();
    if (failed || !finalText.trim() || !text) return;
    setVoiceNote("");
    if (AUTO_SEND) $("#ask-form").requestSubmit();
  };

  recognition = rec;
  try {
    rec.start();
  } catch (err) {
    setListening(false);
    setVoiceNote("Could not start the microphone: " + err.message, true);
  }
}

if (!SpeechRecognition) {
  // Firefox and some browsers do not have the Web Speech API
  micBtn.hidden = true;
  voiceLangSel.hidden = true;
  setVoiceNote("Voice input is not supported in this browser. Use Chrome or Edge.");
} else {
  micBtn.addEventListener("click", () => {
    if (listening && recognition) recognition.stop();
    else startListening();
  });
}

/* ---------- Chat history ---------- */
let currentChatId = null; // null = a new chat that is not saved yet
let viewToken = 0;        // changes whenever another chat is opened
const chatListEl = $("#chat-list");
const WELCOME = "Hello! Upload your PDF on the left, then ask any question about it.";

function showChatTab() {
  exitTestMode();
  document.querySelector('.nav-btn[data-tab="chat"]').click();
}

function highlightActiveChat() {
  updateDownloadBtn();
  chatListEl.querySelectorAll(".chat-item").forEach((li) =>
    li.classList.toggle("active", li.dataset.id === currentChatId)
  );
}

function newChat() {
  viewToken++;
  currentChatId = null;
  transcript = [];
  setSelectedDoc(null); // New chat: no PDF selected, so the chips hide again
  renderDocList();
  chat.innerHTML = "";
  addMessage(WELCOME, "bot");
  highlightActiveChat();
  showChatTab();
  $("#question").focus();
}

function renderChat(messages) {
  transcript = messages.map((m) => ({ role: m.role, content: m.content, sources: m.sources, created_at: m.created_at }));
  chat.innerHTML = "";
  let lastQuestion = "";
  messages.forEach((m) => {
    const isUser = m.role === "user";
    const el = addMessage(m.content, isUser ? "user" : "bot");
    if (isUser) {
      lastQuestion = m.content;
      addUserActions(el, m.content);
    } else {
      addSources(el, m.sources, lastQuestion);
      addBotActions(el, { text: m.content, question: lastQuestion, messageId: m.id, feedback: m.feedback || null });
    }
  });
}

function renderChatList(chats) {
  chatListEl.innerHTML = "";
  $("#chat-list-empty").hidden = chats.length > 0;
  chats.forEach((c) => {
    const li = document.createElement("li");
    li.className = "chat-item";
    li.dataset.id = c.id;
    if (c.id === currentChatId) li.classList.add("active");

    const open = document.createElement("button");
    open.type = "button";
    open.className = "chat-open";
    open.textContent = c.title; // textContent avoids HTML injection
    open.title = c.title;
    open.addEventListener("click", () => openChat(c.id));

    const del = document.createElement("button");
    del.type = "button";
    del.className = "chat-del";
    del.textContent = "\u00d7";
    del.title = "Delete this chat";
    del.setAttribute("aria-label", "Delete this chat");
    del.addEventListener("click", () => deleteChat(c.id));

    li.append(open, del);
    chatListEl.appendChild(li);
  });
}

async function loadChats() {
  try {
    const res = await fetch("/api/chats", { headers: authHeaders() });
    const data = await res.json();
    if (res.ok) renderChatList(data.chats || []);
  } catch (e) {
    console.error(e);
  }
}

async function openChat(id) {
  const token = ++viewToken;
  try {
    const res = await fetch("/api/chats/" + id, { headers: authHeaders() });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Could not open this chat");
    if (token !== viewToken) return; // user clicked something else meanwhile
    currentChatId = id;
    renderChat(data.messages);
    highlightActiveChat();
    showChatTab();
  } catch (e) {
    alert("Error: " + e.message);
    loadChats();
  }
}

async function deleteChat(id) {
  if (!confirm("Delete this chat? This cannot be undone.")) return;
  try {
    await fetch("/api/chats/" + id, { method: "DELETE", headers: authHeaders() });
  } catch (e) {
    console.error(e);
  }
  if (id === currentChatId) newChat();
  loadChats();
}

$("#new-chat-btn").addEventListener("click", newChat);
loadChats();

/* ---------- Download chat as PDF ----------
   Builds the PDF in the browser from the chat on screen (all questions and answers),
   so Urdu text is drawn correctly and no library or internet is needed.
   If that fails, it falls back to the browser's print dialog (Save as PDF). */
const downloadBtn = $("#download-btn");
const downloadLabel = $("#download-label");
const printArea = $("#print-area");
let pdfBusy = false;

function updateDownloadBtn() {
  const empty = transcript.length === 0;
  downloadBtn.disabled = empty || pdfBusy;
  downloadBtn.title = empty ? "Ask a question first, then you can download this chat as a PDF" : "Download this chat as a PDF";
}

function chatTitle() {
  const first = transcript.find((m) => m.role === "user");
  const t = first ? first.content.replace(/\s+/g, " ").trim() : "Chat";
  return t.length > 60 ? t.slice(0, 60) + "..." : t;
}

function fileSafeTitle(title) {
  const clean = title.replace(/[\\/:*?"<>|.]+/g, "-").replace(/\s+/g, " ").trim().slice(0, 50);
  return "RAG chat - " + (clean || "chat");
}

const isRtlText = (t) => /[֐-ࣿﭐ-﻿]/.test(t);

function wrapLines(ctx, text, maxW) {
  const out = [];
  text.split(/\r?\n/).forEach((para) => {
    if (!para.trim()) { out.push(""); return; }
    let line = "";
    para.split(/\s+/).filter(Boolean).forEach((word) => {
      const test = line ? line + " " + word : word;
      if (ctx.measureText(test).width <= maxW) { line = test; return; }
      if (line) out.push(line);
      line = "";
      // a single very long word: split by characters
      while (ctx.measureText(word).width > maxW) {
        let k = word.length;
        while (k > 1 && ctx.measureText(word.slice(0, k)).width > maxW) k--;
        out.push(word.slice(0, k));
        word = word.slice(k);
      }
      line = word;
    });
    if (line) out.push(line);
  });
  return out;
}

const PG = { w: 1190, h: 1684, margin: 90, fs: 27, lh: 42 }; // A4 at about 144 dpi
const PG_FONT = '"Segoe UI", "Noto Naskh Arabic", "Noto Sans Arabic", Tahoma, Arial, sans-serif';

function layoutChatPages(ctx) {
  const maxW = PG.w - PG.margin * 2;
  const items = []; // {text, rtl, font, color, gap}
  const add = (text, o) => items.push({ text, rtl: isRtlText(text), font: `${PG.fs}px ${PG_FONT}`, color: "#111", gap: 0, ...o });

  ctx.font = `bold 40px ${PG_FONT}`;
  wrapLines(ctx, chatTitle(), maxW).forEach((l) => add(l, { font: `bold 40px ${PG_FONT}`, h: 56 }));
  add("RAG Chatbot  -  " + new Date().toLocaleString(), { font: `22px ${PG_FONT}`, color: "#666", rtl: false, h: 40, gap: 20 });

  transcript.forEach((m) => {
    const isUser = m.role === "user";
    const when = m.created_at ? "  -  " + new Date(m.created_at).toLocaleString() : "";
    add((isUser ? "You" : "Chatbot") + when, { font: `bold 22px ${PG_FONT}`, color: isUser ? "#1d4ed8" : "#047857", rtl: false, h: 36 });
    ctx.font = `${PG.fs}px ${PG_FONT}`;
    wrapLines(ctx, m.content, maxW).forEach((l) => add(l, { h: PG.lh }));
    if (!isUser && m.sources && m.sources.length) {
      const seen = new Set();
      m.sources.forEach((s) => seen.add(sourceTitle(s)));
      ctx.font = `20px ${PG_FONT}`;
      wrapLines(ctx, "Sources: " + [...seen].join(", "), maxW).forEach((l) => add(l, { font: `20px ${PG_FONT}`, color: "#666", h: 32 }));
    }
    items[items.length - 1].gap = 30;
  });

  return paginate(items);
}

function paginate(items) {
  const pages = [[]];
  let y = PG.margin;
  items.forEach((it) => {
    if (y + it.h > PG.h - PG.margin) { pages.push([]); y = PG.margin; }
    pages[pages.length - 1].push({ ...it, y: y + it.h * 0.75 });
    y += it.h + it.gap;
  });
  return pages;
}

function renderPageJpeg(ctx, canvas, page) {
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, PG.w, PG.h);
  ctx.textBaseline = "alphabetic";
  page.forEach((it) => {
    ctx.font = it.font;
    ctx.fillStyle = it.color;
    ctx.direction = it.rtl ? "rtl" : "ltr";
    ctx.textAlign = it.rtl ? "right" : "left";
    ctx.fillText(it.text, it.rtl ? PG.w - PG.margin : PG.margin, it.y);
  });
  const b64 = canvas.toDataURL("image/jpeg", 0.92).split(",")[1];
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes;
}

function buildPdf(jpegs) {
  const enc = new TextEncoder();
  const parts = [];
  const offsets = [];
  let len = 0;
  const push = (d) => { const b = typeof d === "string" ? enc.encode(d) : d; parts.push(b); len += b.length; };
  const obj = (id, fn) => { offsets[id] = len; push(`${id} 0 obj\n`); fn(); push("\nendobj\n"); };

  push("%PDF-1.4\n");
  obj(1, () => push("<< /Type /Catalog /Pages 2 0 R >>"));
  obj(2, () => push(`<< /Type /Pages /Kids [${jpegs.map((_, i) => `${5 + i * 3} 0 R`).join(" ")}] /Count ${jpegs.length} >>`));
  jpegs.forEach((jpg, i) => {
    const img = 3 + i * 3, cont = 4 + i * 3, page = 5 + i * 3;
    obj(img, () => {
      push(`<< /Type /XObject /Subtype /Image /Width ${PG.w} /Height ${PG.h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpg.length} >>\nstream\n`);
      push(jpg);
      push("\nendstream");
    });
    const content = "q 595 0 0 842 0 0 cm /Im0 Do Q";
    obj(cont, () => push(`<< /Length ${content.length} >>\nstream\n${content}\nendstream`));
    obj(page, () => push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /XObject << /Im0 ${img} 0 R >> >> /Contents ${cont} 0 R >>`));
  });
  const total = 3 + jpegs.length * 3;
  const xref = len;
  push(`xref\n0 ${total}\n0000000000 65535 f \n`);
  for (let id = 1; id < total; id++) push(String(offsets[id]).padStart(10, "0") + " 00000 n \n");
  push(`trailer\n<< /Size ${total} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`);
  return new Blob(parts, { type: "application/pdf" });
}

function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

function makeEl(tag, text, cls) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text; // textContent avoids HTML injection
  if (cls) el.className = cls;
  return el;
}

function buildPrintArea(title, messages) {
  printArea.innerHTML = "";
  const h = makeEl("h1", title, "print-title");
  h.dir = "auto";
  printArea.append(h, makeEl("p", "RAG Chatbot  -  " + new Date().toLocaleString(), "print-meta"));
  messages.forEach((m) => {
    const isUser = m.role === "user";
    const box = makeEl("div", undefined, "print-msg " + (isUser ? "print-user" : "print-bot"));
    const when = m.created_at ? "  -  " + new Date(m.created_at).toLocaleString() : "";
    box.appendChild(makeEl("div", (isUser ? "You" : "Chatbot") + when, "print-label"));
    const text = makeEl("div", m.content, "print-text");
    text.dir = "auto";
    box.appendChild(text);
    if (!isUser && m.sources && m.sources.length) {
      const seen = new Set();
      m.sources.forEach((s) => seen.add(sourceTitle(s)));
      const src = makeEl("div", "Sources: " + [...seen].join(", "), "print-sources");
      src.dir = "auto";
      box.appendChild(src);
    }
    printArea.appendChild(box);
  });
}

function printChat() {
  buildPrintArea(chatTitle(), transcript);
  const oldTitle = document.title;
  document.title = fileSafeTitle(chatTitle());
  const restore = () => {
    document.title = oldTitle;
    printArea.innerHTML = "";
    window.removeEventListener("afterprint", restore);
  };
  window.addEventListener("afterprint", restore);
  window.print(); // in the dialog choose: Destination -> Save as PDF
}

async function downloadChatPdf() {
  if (!transcript.length || pdfBusy) return;
  pdfBusy = true;
  downloadLabel.textContent = "Preparing...";
  updateDownloadBtn();
  try {
    if (document.fonts && document.fonts.ready) await document.fonts.ready;
    const canvas = document.createElement("canvas");
    canvas.width = PG.w;
    canvas.height = PG.h;
    const ctx = canvas.getContext("2d");
    const pages = layoutChatPages(ctx);
    const jpegs = pages.map((p) => renderPageJpeg(ctx, canvas, p));
    saveBlob(buildPdf(jpegs), fileSafeTitle(chatTitle()) + ".pdf");
  } catch (e) {
    console.error(e);
    printChat();
  } finally {
    pdfBusy = false;
    downloadLabel.textContent = "Download PDF";
    updateDownloadBtn();
  }
}

downloadBtn.addEventListener("click", downloadChatPdf);
updateDownloadBtn();

/* ---------- MCQ Test Mode ---------- */
const testPanel = $("#test-panel");
const tabChat = $("#tab-chat");
const LETTERS = ["A", "B", "C", "D"];
let testBusy = false;
let test = null; // { doc, questions: [{question, options, answer}], picks: [], submitted }

function exitTestMode() {
  tabChat.classList.remove("test-mode");
  testPanel.innerHTML = "";
  test = null;
}

function testHeader(title) {
  const head = makeEl("div", undefined, "test-head");
  head.appendChild(makeEl("h2", title, "test-title"));
  const back = makeEl("button", "Back to chat", "test-btn secondary");
  back.type = "button";
  back.addEventListener("click", exitTestMode);
  head.appendChild(back);
  return head;
}

async function startTest() {
  const doc = selectedDoc;
  testBusy = true;
  tabChat.classList.add("test-mode");
  testPanel.innerHTML = "";
  testPanel.appendChild(testHeader("MCQ Test"));
  testPanel.appendChild(makeEl("p", `Making 10 questions from "${doc}"... this can take a minute or two.`, "test-note"));
  try {
    const res = await fetch("/api/mcq", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({ doc }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Could not make the test");
    if (!tabChat.classList.contains("test-mode")) return; // user went back to chat meanwhile
    test = { doc: data.doc, questions: data.questions, picks: data.questions.map(() => null), submitted: false };
    renderTest();
  } catch (e) {
    if (!tabChat.classList.contains("test-mode")) return;
    testPanel.innerHTML = "";
    testPanel.appendChild(testHeader("MCQ Test"));
    testPanel.appendChild(makeEl("p", "Error: " + e.message, "test-note test-error"));
  } finally {
    testBusy = false;
  }
}

async function fillHistory(box) {
  const seq = (box._seq = (box._seq || 0) + 1); // ignore an older, slower request
  try {
    const res = await fetch("/api/tests", { headers: authHeaders() });
    if (!res.ok) throw new Error("history");
    const { tests } = await res.json();
    if (!box.isConnected || box._seq !== seq) return;
    box.innerHTML = "";
    box.appendChild(makeEl("div", "Your last tests", "test-hist-title"));
    if (!tests.length) {
      box.appendChild(makeEl("p", "No tests saved yet.", "test-note"));
      return;
    }
    tests.forEach((t) => {
      const row = makeEl("div", undefined, "test-hist-row");
      row.appendChild(makeEl("span", `${t.score}/${t.total}`, "test-hist-score"));
      row.appendChild(makeEl("span", t.doc, "test-hist-doc"));
      row.appendChild(makeEl("span", new Date(t.created_at).toLocaleString(undefined,
        { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }), "test-hist-date"));
      box.appendChild(row);
    });
    const avg = tests.reduce((a, t) => a + t.score / t.total, 0) / tests.length;
    box.appendChild(makeEl("p", `Average: ${Math.round(avg * 100)}% over the last ${tests.length} test(s)`, "test-note"));
  } catch (e) {
    if (box._seq === seq) box.innerHTML = ""; // history is optional: show nothing if it fails
  }
}

async function saveTestResult(t) {
  try {
    await fetch("/api/tests", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({ doc: t.doc, score: scoreOf(t), total: t.questions.length }),
    });
  } catch (e) {
    console.error(e);
  }
  const box = testPanel.querySelector(".test-history");
  if (box) fillHistory(box);
}

function scoreOf(t) {
  return t.questions.reduce((n, q, i) => n + (t.picks[i] === LETTERS.indexOf(q.answer) ? 1 : 0), 0);
}

function renderTest() {
  const t = test;
  testPanel.innerHTML = "";
  testPanel.appendChild(testHeader("MCQ Test - " + t.doc));
  const hist = makeEl("div", undefined, "test-history");
  fillHistory(hist);

  if (t.submitted) {
    const score = scoreOf(t);
    testPanel.appendChild(makeEl("div", `${score}/${t.questions.length} Correct`, "test-score"));
    testPanel.appendChild(hist); // right under the score, so it is visible after submitting
  } else {
    testPanel.appendChild(makeEl("p", "Choose one option for each question, then press Submit Test.", "test-note"));
  }

  t.questions.forEach((q, qi) => {
    const card = makeEl("div", undefined, "test-q");
    const title = makeEl("div", `${qi + 1}. ${q.question}`, "test-q-text");
    title.dir = "auto";
    card.appendChild(title);
    const correctIdx = LETTERS.indexOf(q.answer);
    q.options.forEach((opt, oi) => {
      const b = makeEl("button", undefined, "test-opt");
      b.type = "button";
      b.dir = "auto";
      b.appendChild(makeEl("span", LETTERS[oi], "test-letter"));
      b.appendChild(makeEl("span", opt, "test-opt-text"));
      if (t.picks[qi] === oi) b.classList.add("picked");
      if (t.submitted) {
        b.disabled = true;
        if (oi === correctIdx) b.classList.add("right");
        else if (t.picks[qi] === oi) b.classList.add("wrong");
      } else {
        b.addEventListener("click", () => {
          t.picks[qi] = oi;
          card.querySelectorAll(".test-opt").forEach((el, k) => el.classList.toggle("picked", k === oi));
        });
      }
      card.appendChild(b);
    });
    if (t.submitted && t.picks[qi] !== correctIdx) {
      const msg = t.picks[qi] === null ? "Not answered. " : "";
      card.appendChild(makeEl("div", `${msg}Correct answer: ${q.answer}) ${q.options[correctIdx]}`, "test-correct-note"));
    }
    testPanel.appendChild(card);
  });

  const bar = makeEl("div", undefined, "test-bar");
  if (!t.submitted) {
    const submit = makeEl("button", "Submit Test", "test-btn");
    submit.type = "button";
    submit.addEventListener("click", () => {
      const left = t.picks.filter((p) => p === null).length;
      if (left && !confirm(`${left} question(s) are not answered. Submit anyway?`)) return;
      t.submitted = true;
      renderTest();
      testPanel.scrollTop = 0;
      saveTestResult(t); // saves the score, then refreshes "Your last tests"
    });
    bar.appendChild(submit);
  } else {
    const dl = makeEl("button", "Download Test as PDF", "test-btn");
    dl.type = "button";
    dl.addEventListener("click", downloadTestPdf);
    bar.appendChild(dl);
  }
  testPanel.appendChild(bar);
  if (!t.submitted) testPanel.appendChild(hist); // before submitting it sits at the bottom
}

function layoutTestPages(ctx) {
  const t = test;
  const maxW = PG.w - PG.margin * 2;
  const items = [];
  const add = (text, o) => items.push({ text, rtl: isRtlText(text), font: `${PG.fs}px ${PG_FONT}`, color: "#111", gap: 0, ...o });
  const wrapped = (text, font, o) => {
    ctx.font = font;
    wrapLines(ctx, text, maxW).forEach((l) => add(l, { font, ...o }));
  };

  wrapped("MCQ Test - " + t.doc, `bold 40px ${PG_FONT}`, { h: 56 });
  add("RAG Chatbot  -  " + new Date().toLocaleString(), { font: `22px ${PG_FONT}`, color: "#666", rtl: false, h: 40, gap: 12 });
  add(`Score: ${scoreOf(t)}/${t.questions.length} Correct`, { font: `bold 34px ${PG_FONT}`, color: "#047857", rtl: false, h: 52, gap: 24 });

  t.questions.forEach((q, qi) => {
    const correctIdx = LETTERS.indexOf(q.answer);
    const pick = t.picks[qi];
    wrapped(`${qi + 1}. ${q.question}`, `bold ${PG.fs}px ${PG_FONT}`, { h: PG.lh });
    q.options.forEach((opt, oi) => {
      let tag = "", color = "#111";
      if (oi === correctIdx) { tag = pick === oi ? "   (Your answer - Correct)" : "   (Correct answer)"; color = "#047857"; }
      else if (pick === oi) { tag = "   (Your answer - Wrong)"; color = "#b91c1c"; }
      wrapped(`${LETTERS[oi]}) ${opt}${tag}`, `${PG.fs}px ${PG_FONT}`, { h: PG.lh, color });
    });
    if (pick === null) add("Not answered", { font: `italic 22px ${PG_FONT}`, color: "#b91c1c", rtl: false, h: 34 });
    items[items.length - 1].gap = 30;
  });
  return paginate(items);
}

function downloadTestPdf() {
  if (!test || !test.submitted) return;
  try {
    const canvas = document.createElement("canvas");
    canvas.width = PG.w;
    canvas.height = PG.h;
    const ctx = canvas.getContext("2d");
    const pages = layoutTestPages(ctx);
    const jpegs = pages.map((p) => renderPageJpeg(ctx, canvas, p));
    const name = test.doc.replace(/\.[^.]+$/, "").replace(/[\\/:*?"<>|.]+/g, "-").trim().slice(0, 50) || "test";
    saveBlob(buildPdf(jpegs), "MCQ test - " + name + ".pdf");
  } catch (e) {
    console.error(e);
    alert("Could not create the PDF: " + e.message);
  }
}

/* ---------- Message actions: Copy / Like / Dislike / Forward ---------- */
const ICONS = {
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>',
  check: '<polyline points="20 6 9 17 4 12"></polyline>',
  up: '<path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3"></path>',
  down: '<path d="M10 15v4a3 3 0 0 0 3 3l4-9V2H5.72a2 2 0 0 0-2 1.7l-1.38 9a2 2 0 0 0 2 2.3zm7-13h2.67A2.31 2.31 0 0 1 22 4v7a2.31 2.31 0 0 1-2.33 2H17"></path>',
  forward: '<polyline points="15 14 20 9 15 4"></polyline><path d="M4 20v-7a4 4 0 0 1 4-4h12"></path>',
};
const MAX_FORWARD_CHARS = 1800; // WhatsApp / email links get unreliable when the text is very long

function makeActionBtn(icon, label, extraClass) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "act-btn" + (extraClass ? " " + extraClass : "");
  btn.title = label;
  btn.setAttribute("aria-label", label);
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", "16");
  svg.setAttribute("height", "16");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "2");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  svg.innerHTML = ICONS[icon]; // fixed strings from this file, never user text
  btn.appendChild(svg);
  return btn;
}

async function copyToClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (e) {
    // Older browsers, or a page that is not https / localhost
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.cssText = "position:fixed;opacity:0;top:0;left:0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      ta.remove();
      return ok;
    } catch (e2) {
      return false;
    }
  }
}

function makeCopyBtn(getText) {
  const btn = makeActionBtn("copy", "Copy");
  const svg = btn.querySelector("svg");
  btn.addEventListener("click", async () => {
    const ok = await copyToClipboard(getText());
    if (!ok) {
      alert("Could not copy. Select the text and press Ctrl + C.");
      return;
    }
    svg.innerHTML = ICONS.check;
    btn.title = "Copied!";
    setTimeout(() => {
      svg.innerHTML = ICONS.copy;
      btn.title = "Copy";
    }, 1500);
  });
  return btn;
}

function addUserActions(msgEl, text) {
  const row = document.createElement("div");
  row.className = "msg-actions";
  row.appendChild(makeCopyBtn(() => text));
  msgEl.appendChild(row);
}

async function sendFeedback(messageId, value) {
  const res = await fetch("/api/messages/" + messageId + "/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify({ value }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || "Server error");
  }
}

function addBotActions(msgEl, { text, question, messageId, feedback }) {
  const row = document.createElement("div");
  row.className = "msg-actions";

  const likeBtn = makeActionBtn("up", "Good answer");
  const dislikeBtn = makeActionBtn("down", "Bad answer");
  const fwdBtn = makeActionBtn("forward", "Forward / share", "act-fwd");
  fwdBtn.setAttribute("aria-haspopup", "menu");
  fwdBtn.setAttribute("aria-expanded", "false");

  let current = feedback || null;
  const paint = () => {
    likeBtn.setAttribute("aria-pressed", String(current === "like"));
    dislikeBtn.setAttribute("aria-pressed", String(current === "dislike"));
  };
  paint();

  async function choose(value) {
    if (!messageId) return;
    const previous = current;
    current = current === value ? null : value; // clicking the same icon again removes it
    paint();
    likeBtn.disabled = dislikeBtn.disabled = true;
    try {
      await sendFeedback(messageId, current);
    } catch (e) {
      current = previous;
      paint();
      alert("Could not save your feedback: " + e.message);
    } finally {
      likeBtn.disabled = dislikeBtn.disabled = false;
    }
  }
  likeBtn.addEventListener("click", () => choose("like"));
  dislikeBtn.addEventListener("click", () => choose("dislike"));
  fwdBtn.addEventListener("click", () => openFwdMenu(fwdBtn, buildForwardText(question, text)));

  row.append(makeCopyBtn(() => text), likeBtn, dislikeBtn, fwdBtn);
  msgEl.appendChild(row);
}

/* ---- Forward menu ---- */
const fwdMenu = $("#fwd-menu");
let fwdText = "";
let fwdAnchor = null;

function buildForwardText(question, answer) {
  let t = question ? "Q: " + question + "\n\nA: " + answer : answer;
  if (t.length > MAX_FORWARD_CHARS) t = t.slice(0, MAX_FORWARD_CHARS - 1).trimEnd() + "\u2026";
  return t;
}

function closeFwdMenu() {
  fwdMenu.hidden = true;
  if (fwdAnchor) fwdAnchor.setAttribute("aria-expanded", "false");
  fwdAnchor = null;
}

function openFwdMenu(btn, text) {
  if (!fwdMenu.hidden && fwdAnchor === btn) {
    closeFwdMenu(); // second click on the same icon closes it
    return;
  }
  closeFwdMenu();
  fwdText = text;
  fwdAnchor = btn;
  btn.setAttribute("aria-expanded", "true");
  $("#fwd-share").hidden = typeof navigator.share !== "function"; // "Share..." only where the browser supports it
  fwdMenu.hidden = false;

  // Place the menu under the icon, but keep it fully on screen
  const r = btn.getBoundingClientRect();
  const w = fwdMenu.offsetWidth;
  const h = fwdMenu.offsetHeight;
  const left = Math.max(8, Math.min(r.left, window.innerWidth - w - 8));
  let top = r.bottom + 6;
  if (top + h > window.innerHeight - 8) top = r.top - h - 6;
  fwdMenu.style.left = left + "px";
  fwdMenu.style.top = Math.max(8, top) + "px";
  fwdMenu.querySelector("button:not([hidden])").focus();
}

fwdMenu.addEventListener("click", async (e) => {
  const item = e.target.closest("button[data-act]");
  if (!item) return;
  const text = fwdText;
  const act = item.dataset.act;
  closeFwdMenu();
  if (act === "share") {
    try {
      await navigator.share({ title: "RAG Chatbot", text });
    } catch (err) {
      /* the user closed the share sheet */
    }
  } else if (act === "whatsapp") {
    window.open("https://wa.me/?text=" + encodeURIComponent(text), "_blank", "noopener");
  } else if (act === "email") {
    const a = document.createElement("a");
    a.href = "mailto:?subject=" + encodeURIComponent("From RAG Chatbot") + "&body=" + encodeURIComponent(text);
    a.click();
  }
});

document.addEventListener("click", (e) => {
  if (!fwdMenu.hidden && !fwdMenu.contains(e.target) && !(fwdAnchor && fwdAnchor.contains(e.target))) closeFwdMenu();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !fwdMenu.hidden) {
    const anchor = fwdAnchor;
    closeFwdMenu();
    if (anchor) anchor.focus();
  }
});
chat.addEventListener("scroll", closeFwdMenu);
window.addEventListener("resize", closeFwdMenu);