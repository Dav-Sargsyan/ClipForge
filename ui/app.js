"use strict";
const $ = (id) => document.getElementById(id);
const api = (name, ...args) => window.pywebview.api[name](...args);
let INIT = null, S = null;
let chatFile = "";
let polling = null;
let curProject = null;     // folder open in «Мои клипы»
let liveProject = null;    // folder of the running job
let liveKey = "";

const KIND_ICON = { twitch: "ti-brand-twitch", kick: "ti-brand-kick", youtube: "ti-brand-youtube", vk: "ti-brand-vk", local: "ti-file", web: "ti-link" };
const KIND_NAME = { twitch: "Twitch", kick: "Kick", youtube: "YouTube", vk: "VK Видео", local: "файл", web: "ссылка" };
const SIGNAL = { loud: "громко", laugh: "смех", scream: "крик", gun: "стрельба", hype: "толпа", chat: "чат" };
const PAGE_TITLE = { new: "Нарезать", library: "Мои клипы", settings: "Настройки" };

// ---------- helpers ----------
function fmt(t) {
  t = Math.max(0, t || 0);
  const h = Math.floor(t / 3600), m = Math.floor(t / 60) % 60, s = Math.floor(t % 60);
  return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(s).padStart(2, "0");
}
function fmtDur(t) {
  t = Math.round(t || 0);
  if (t < 60) return t + " с";
  const m = Math.floor(t / 60), s = t % 60;
  return m + " мин" + (s ? " " + s + " с" : "");
}
function parseTime(v) {
  v = (v || "").trim();
  if (!v) return null;
  let t = 0;
  for (const p of v.split(":")) { const n = parseFloat(p.replace(",", ".")); if (isNaN(n)) return null; t = t * 60 + n; }
  return t;
}
function plural(n, one, few, many) {
  const a = n % 10, b = n % 100;
  return n + " " + (a === 1 && b !== 11 ? one : a >= 2 && a <= 4 && (b < 12 || b > 14) ? few : many);
}
function kindOf(text) {
  const t = (text || "").toLowerCase().trim();
  if (!t) return "";
  if (t.includes("twitch.tv")) return "twitch";
  if (t.includes("kick.com")) return "kick";
  if (t.includes("youtube.com") || t.includes("youtu.be")) return "youtube";
  if (t.includes("vk.com") || t.includes("vkvideo.ru")) return "vk";
  if (/^"?[a-z]:\\|^\\\\|\.(mp4|mkv|mov|flv|ts|webm|avi|m4v)"?$/.test(t)) return "local";
  return "web";
}
function el(tag, cls, html) { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; }
function esc(s) { return String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }
// action: {label, fn} — a button in the toast (e.g. «Отменить»)
function toast(text, icon = "ti-circle-check", ms = 2800, action = null) {
  const t = $("toast"), b = $("toastAct");
  t.querySelector("span").textContent = text;
  b.classList.toggle("hidden", !action);
  if (action) { b.textContent = action.label; b.onclick = () => { t.classList.add("hidden"); action.fn(); }; ms = Math.max(ms, 6000); }
  t.querySelector(".ti").className = "ti " + icon;
  t.classList.remove("hidden"); t.style.animation = "none"; void t.offsetWidth; t.style.animation = "";
  clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.add("hidden"), ms);
}
// input: a starting text → the dialog asks for a line of text and resolves with it (or false)
function ask(title, text, okLabel = "OK", danger = false, input = null) {
  return new Promise((resolve) => {
    $("dlgTitle").textContent = title; $("dlgText").textContent = text;
    const ok = $("dlgOk"), cancel = $("dlgCancel"), d = $("dialog"), inp = $("dlgInput");
    ok.textContent = okLabel; ok.classList.toggle("danger", danger);
    inp.classList.toggle("hidden", input === null);
    d.classList.remove("hidden");
    if (input !== null) { inp.value = input; inp.focus(); inp.select(); } else ok.focus();
    const done = (v) => {
      d.classList.add("hidden"); ok.onclick = cancel.onclick = d.onclick = null; document.removeEventListener("keydown", key, true);
      resolve(v && input !== null ? (inp.value.trim() || false) : v);
    };
    const key = (e) => { if (e.key === "Escape") { e.stopPropagation(); done(false); } if (e.key === "Enter") { e.stopPropagation(); done(true); } };
    ok.onclick = () => done(true); cancel.onclick = () => done(false);
    d.onclick = (e) => { if (e.target === d) done(false); };
    document.addEventListener("keydown", key, true);
  });
}

// sliders: gold fill up to the thumb + the value next to it
function paintRange(r) {
  const min = +r.min, max = +r.max, v = +r.value;
  r.style.setProperty("--p", ((v - min) / (max - min) * 100) + "%");
  const out = r.parentElement.querySelector("output");
  if (out) out.textContent = rangeText(r, v);
}
function rangeText(r, v) {
  switch (r.dataset.fmt) {
    case "pct": return Math.round(v * 100) + "%";
    case "x": return "×" + v.toFixed(2).replace(/0$/, "");
    case "pos": return v ? Math.round(v * 100) + "%" : "авто";
    case "px": return v ? v + " px" : "нет";
    case "dedupe": return v ? "похожесть " + Math.round(v * 100) + "%" : "можно";
    case "shift": {
      const d = Math.round((v - 0.5) * 200);
      return d === 0 ? "центр" : (d < 0 ? "← " : "→ ") + Math.abs(d) + "%";
    }
  }
  return r.step && +r.step < 1 ? v.toFixed(+r.step < 0.05 ? 2 : 1) : v;
}
document.addEventListener("input", (e) => { if (e.target.type === "range") paintRange(e.target); });
// steppers
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-step]");
  if (!b) return;
  const inp = b.parentElement.querySelector("input");
  inp.value = Math.min(+inp.max || 999, Math.max(+inp.min || 0, (parseInt(inp.value) || 0) + +b.dataset.step));
  inp.dispatchEvent(new Event("change", { bubbles: true }));
});

// ---------- window frame ----------
async function setupWindow() {
  const w = await api("win_info");
  if (!w.framed) return;
  $("winCtl").classList.remove("hidden");
  document.body.classList.add("framed");
  let maxed = false;
  const setMaxIcon = (m) => { maxed = !!m; $("wMax").innerHTML = `<i class="ti ${m ? "ti-copy" : "ti-square"}"></i>`; $("wMax").title = m ? "Восстановить" : "Развернуть"; };
  setMaxIcon(w.maximized);
  window.onMaxChanged = setMaxIcon;   // called by the window when Windows itself maximizes or restores it
  let busy = false;
  const toggleMax = async () => { if (busy) return; busy = true; try { setMaxIcon(await api("win_max")); } finally { busy = false; } };
  // pywebview drags the window from any mousedown inside a drag region. Buttons and fields there must
  // only be clicked, and a maximized window is not dragged around.
  document.querySelectorAll(".pywebview-drag-region").forEach((r) => {
    r.addEventListener("mousedown", (e) => {
      if (e.button !== 0 || maxed || e.target.closest("button, input, select, textarea, a, .no-drag")) e.stopPropagation();
    });
    r.addEventListener("dblclick", (e) => { if (!e.target.closest("button, input, select, textarea, a, .no-drag")) toggleMax(); });
  });
  $("wMin").onclick = () => api("win_min");
  $("wMax").onclick = toggleMax;
  $("wClose").onclick = async () => {
    const st = await api("state");
    if (st && st.running && !(await ask("Закрыть ClipForge?", "Нарезка ещё идёт. Если закрыть программу, она остановится.", "Закрыть", true))) return;
    api("win_close");
  };
}

// ---------- pages ----------
function showPage(name) {
  document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("on", b.dataset.page === name));
  document.querySelectorAll(".page").forEach((p) => p.classList.toggle("on", p.id === "page-" + name));
  $("pageTitle").textContent = PAGE_TITLE[name];
  $("scroll").scrollTop = 0;
  if (name === "library") loadLibrary();
  if (name === "new") loadRecent();
  if (name === "settings") { openSubStudio(); fillSmart(); buildRetGallery(); markRetGallery(); }
  else for (const c of GAL.cards) c.stop();
}
document.querySelectorAll(".nav-item").forEach((b) => b.onclick = async () => {
  if (!$("editor").classList.contains("hidden")) { if (!(await closeEditor())) return; }
  showPage(b.dataset.page);
});
document.addEventListener("click", (e) => { const g = e.target.closest("[data-goto]"); if (g) showPage(g.dataset.goto); });

// ---------- start ----------
window.addEventListener("pywebviewready", async () => {
  INIT = await api("init");
  S = INIT.settings;
  loadSubFonts(INIT.fonts);
  RetentionPreview.load("retention/scenes.json").then(() => fillRetSelect($("lkRetScene"), false)).catch((e) => console.warn("scenes", e));
  $("optClips").value = S.clips;
  setupWindow();
  fillSettings();
  loadPresets();
  showOutput();
  loadRecent();
  refreshCount();
  (async function hw() {
    const h = await api("hw");
    if (h.nvenc === null) { setTimeout(hw, 700); return; }
    const box = $("hw");
    box.classList.toggle("gpu", !!h.gpu);
    box.innerHTML = h.gpu ? `<i class="ti ti-bolt"></i><span title="${esc(h.gpu)}">${esc(h.gpu.replace("NVIDIA GeForce ", ""))}${h.nvenc ? ", монтаж на GPU" : ""}</span>`
                          : `<i class="ti ti-cpu"></i><span>Без видеокарты NVIDIA</span>`;
  })();
  $("appVer").textContent = INIT.version;
  pollUpdate(); setTimeout(pollUpdate, 7000);   // the window checks GitHub 4 s after start
  const st = await api("state");
  if (st && st.running) startPolling(); else renderQueue(await api("queue"));
});
function showOutput() {
  const out = INIT.output;
  $("outName").textContent = out.split("\\").slice(-2).join("\\");
  $("openOut").title = out;
  $("outPath").textContent = out;
}
async function refreshCount() {
  const list = await api("projects");
  $("libCount").textContent = list.length || "";
  return list;
}

// ---------- new: source ----------
const drop = $("drop");
window.onFileDropped = (path) => { $("src").value = path; onSrc(); showPage("new"); toast("Файл добавлен: " + path.split("\\").pop(), "ti-file"); };
document.addEventListener("dragover", (ev) => { ev.preventDefault(); drop.classList.add("drag"); });
document.addEventListener("dragleave", (ev) => { if (!ev.relatedTarget) drop.classList.remove("drag"); });
document.addEventListener("drop", (ev) => { ev.preventDefault(); drop.classList.remove("drag"); });
function onSrc() {
  const k = kindOf($("src").value);
  $("srcIcon").className = "src-icon" + (k ? " k-" + k : "");
  $("srcIcon").innerHTML = `<i class="ti ${KIND_ICON[k] || "ti-link"}"></i>`;
  document.querySelectorAll(".platforms span").forEach((s) => s.classList.toggle("on", s.dataset.k === k));
}
$("src").addEventListener("input", onSrc);
$("src").addEventListener("keydown", (e) => { if (e.key === "Enter") $("go").click(); });
$("pickVideo").onclick = async () => { const p = await api("pick_video"); if (p) { $("src").value = p; onSrc(); } };
$("pickChat").onclick = async () => {
  const p = await api("pick_chat");
  if (!p) return;
  chatFile = p; $("chatName").textContent = p.split("\\").pop();
  $("pickChat").classList.add("has"); $("clearChat").classList.remove("hidden");
};
$("clearChat").onclick = () => { chatFile = ""; $("chatName").textContent = "Добавить файл чата"; $("pickChat").classList.remove("has"); $("clearChat").classList.add("hidden"); };

$("go").onclick = async () => {
  const text = $("src").value.trim();
  if (!text) { $("src").focus(); toast("Вставь ссылку на запись или выбери файл", "ti-info-circle"); return; }
  const from = parseTime($("optFrom").value), to = parseTime($("optTo").value);
  if (($("optFrom").value && from === null) || ($("optTo").value && to === null)) { toast("Время пиши так: 1:20:00", "ti-alert-triangle"); return; }
  const r = await api("start", text, { clips: parseInt($("optClips").value) || S.clips, chat: chatFile, from: from || 0, to: to || null,
                                       preset: $("optPreset").value });
  if (r && r.error) { toast(r.error, "ti-alert-triangle"); return; }
  $("src").value = ""; onSrc();
  if (r.queued) { toast("Добавлено в очередь", "ti-list-check"); renderQueue(await api("queue")); return; }
  startPolling();
};
let stopping = false;
$("stop").onclick = () => {
  if (stopping) return;
  stopping = true; api("stop");
  $("stop").disabled = true; $("stop").innerHTML = '<i class="ti ti-loader-2 spin"></i>Останавливаю…';
  $("jobStage").textContent = "Останавливаю…";
};
$("openLive").onclick = () => { if (liveProject) { showPage("library"); openProject(liveProject); } };
$("railJob").onclick = () => showPage("new");

// ---------- new: progress ----------
function startPolling() {
  $("how").classList.add("hidden");
  clearInterval(polling);
  polling = setInterval(poll, 600);
  poll();
}
// a new run in the card (the first one, or the next of the queue)
let curQid = null, endedQid = null;
function resetJobCard(st) {
  curQid = st.qid;
  liveKey = ""; $("liveGrid").innerHTML = ""; $("liveBlock").classList.add("hidden");
  $("job").classList.remove("hidden", "done");
  $("jobErr").classList.add("hidden");
  stopping = false;
  $("stop").classList.remove("hidden"); $("stop").disabled = false;
  $("stop").innerHTML = '<i class="ti ti-player-stop"></i>Остановить';
  const item = ((st.queue || {}).items || []).find((i) => i.id === st.qid), text = item ? item.text : "";
  const k = kindOf(text);
  $("jobKind").innerHTML = `<i class="ti ${KIND_ICON[k] || "ti-link"}"></i>`;
  $("jobTitle").textContent = k === "local" ? text.split("\\").pop() : "Открываю видео…";
  $("jobSub").textContent = "";
}
const Q_ICON = { waiting: "ti-clock", interrupted: "ti-player-pause", running: "ti-loader-2 spin", done: "ti-circle-check", error: "ti-alert-triangle", stopped: "ti-player-stop" };
function renderQueue(q) {
  if (!q) return;
  const items = q.items || [];
  const waiting = items.filter((i) => i.state === "waiting" || i.state === "interrupted");
  const running = items.some((i) => i.state === "running");
  const finished = items.filter((i) => ["done", "error", "stopped"].includes(i.state));
  // the block shows when there is more than the one run in the card
  const show = waiting.length > 0 || (finished.length > 0 && items.length > 1);
  $("queueBlock").classList.toggle("hidden", !show);
  $("qResume").classList.toggle("hidden", !(q.paused && waiting.length && !running));
  $("qPause").classList.toggle("hidden", !(running && waiting.length && !q.paused));
  $("qClear").classList.toggle("hidden", !finished.length);
  const interrupted = waiting.some((i) => i.state === "interrupted");
  $("qNote").classList.toggle("hidden", !(q.paused && waiting.length && !running));
  $("qNote").textContent = interrupted ? "Программа закрылась во время нарезки. Она продолжится с того места, где остановилась."
                                       : "Очередь на паузе.";
  $("go").innerHTML = running ? '<i class="ti ti-playlist-add"></i>В очередь' : '<i class="ti ti-scissors"></i>Нарезать';
  const presetName = (id) => (PR.list.find((p) => p.id === id) || {}).name;
  const sub = (i) => ({
    waiting: "ждёт", interrupted: "прервана, продолжит с места остановки", running: "идёт сейчас",
    done: "готово: " + plural(i.clips || 0, "клип", "клипа", "клипов"), stopped: "остановлена", error: i.error || "ошибка",
  }[i.state] || "") + (i.preset && presetName(i.preset) ? " · " + presetName(i.preset) : "");
  const wIdx = (i) => waiting.indexOf(i);
  $("qList").innerHTML = items.map((i) => {
    const k = kindOf(i.text), title = i.title || (k === "local" ? i.text.split("\\").pop() : i.text);
    const btn = (act, icon, tip) => `<button class="icon-btn" data-act="${act}" title="${tip}"><i class="ti ${icon}"></i></button>`;
    const btns = [];
    if (wIdx(i) > 0) btns.push(btn("up", "ti-arrow-up", "Раньше"));
    if (wIdx(i) >= 0 && wIdx(i) < waiting.length - 1) btns.push(btn("down", "ti-arrow-down", "Позже"));
    if (i.state === "done" && i.project) btns.push(btn("open", "ti-movie", "Открыть клипы"));
    if (i.state === "error" || i.state === "stopped") btns.push(btn("retry", "ti-refresh", "Ещё раз (продолжит с места остановки)"));
    if (i.state !== "running") btns.push(btn("remove", "ti-x", "Убрать из очереди"));
    return `<div class="q-item ${i.state}" data-id="${i.id}"><span class="q-ico"><i class="ti ${Q_ICON[i.state] || "ti-clock"}"></i></span>
      <div class="q-main"><div class="q-title">${esc(title)}</div><div class="q-sub">${esc(sub(i))}</div></div>
      <div class="q-btns">${btns.join("")}</div></div>`;
  }).join("");
  $("qList").querySelectorAll("[data-act]").forEach((b) => b.onclick = async () => {
    const id = b.closest(".q-item").dataset.id, act = b.dataset.act;
    if (act === "open") { const it = items.find((x) => x.id === id); showPage("library"); openProject(it.project); return; }
    const call = { up: ["queue_move", id, -1], down: ["queue_move", id, 1], retry: ["queue_retry", id], remove: ["queue_remove", id] }[act];
    renderQueue(await api(...call));
    if (act === "retry") startPolling();
  });
}
$("qResume").onclick = async () => { renderQueue(await api("queue_resume")); startPolling(); };
$("qPause").onclick = async () => { renderQueue(await api("queue_pause")); toast("Следующая нарезка не начнётся сама", "ti-player-pause"); };
$("qClear").onclick = async () => renderQueue(await api("queue_clear"));
function buildTrack(stages) {
  const tr = $("track");
  if (tr.childElementCount === stages.length) return;
  tr.innerHTML = "";
  for (const [, label, share] of stages) {
    const s = el("div", "seg-t", "<i></i>"); s.style.flex = share; s.title = label; tr.appendChild(s);
  }
}
async function poll() {
  const st = await api("state");
  if (!st) { clearInterval(polling); polling = null; return; }
  renderQueue(st.queue);
  if (st.qid !== curQid) resetJobCard(st);
  buildTrack(st.stages);
  const segs = $("track").children;
  const cur = st.stages.findIndex(([k]) => k === st.stage);
  let base = 0;
  st.stages.forEach(([, , share], i) => {
    let f = 0;
    if (!st.running && !st.error) f = 1;
    else if (i < cur) f = 1;
    else if (i === cur) f = Math.min(1, Math.max(0, (st.progress - base) / share));
    segs[i].firstChild.style.width = (f * 100) + "%";
    segs[i].classList.toggle("cur", i === cur && st.running);
    base += share;
  });
  const pct = Math.round(st.progress * 100);
  $("jobPct").textContent = pct + "%";
  if (st.title) $("jobTitle").textContent = st.title;
  if (st.kind) $("jobKind").innerHTML = `<i class="ti ${KIND_ICON[st.kind] || "ti-link"}"></i>`;
  const sub = [];
  if (st.channel) sub.push(st.channel);
  if (st.duration) sub.push("запись " + fmt(st.duration));
  $("jobSub").textContent = sub.join(", ");
  if (st.running) $("jobStage").textContent = stopping ? "Останавливаю…" : (st.label || "Запускаю…") + (st.detail ? ": " + st.detail : "");
  let time = "прошло " + fmt(st.elapsed);
  if (st.running && st.progress > 0.06) time += ", осталось около " + fmtDur(st.elapsed / st.progress * (1 - st.progress));
  $("jobTime").textContent = time;
  // the small card in the sidebar
  $("railJob").classList.toggle("hidden", !st.running);
  $("rjBar").style.width = pct + "%";
  $("rjLabel").textContent = "Нарезка " + pct + "%";
  $("rjSub").textContent = st.label || "";

  if (st.project) liveProject = st.project;
  const clips = st.clips || [];
  const key = clips.map((c) => c.id + c.rendered).join();
  if (key !== liveKey) {
    liveKey = key;
    $("liveBlock").classList.toggle("hidden", !clips.length);
    const g = $("liveGrid"); g.innerHTML = "";
    clips.forEach((c) => g.appendChild(clipCard(c, st.project)));
  }
  if (!st.running) {
    // more in the queue: keep watching, the next run takes the card in a few seconds
    const q = st.queue || {}, more = !q.paused && (q.items || []).some((i) => i.state === "waiting" || i.state === "interrupted");
    if (!more) {
      clearInterval(polling); polling = null;
      setTimeout(async () => renderQueue(await api("queue")), 1600);   // the queue notes the end within a second
    }
    $("stop").classList.add("hidden");
    $("railJob").classList.add("hidden");
    if (endedQid === st.qid) return;   // already shown
    endedQid = st.qid;
    if (st.error) {
      const stopped = st.error === "Остановлено";
      $("jobErr").className = "job-err" + (stopped ? " stopped" : "");
      $("jobErr").innerHTML = stopped ? '<i class="ti ti-player-stop"></i><span>Нарезка остановлена.</span>'
        : `<i class="ti ti-alert-triangle"></i><span>${esc(st.error)}</span>`;
      $("jobStage").textContent = stopped ? "Остановлено" : "Не получилось";
    } else {
      $("job").classList.add("done");
      $("jobStage").textContent = "Готово: " + plural(clips.length, "клип", "клипа", "клипов");
      toast(plural(clips.length, "клип готов", "клипа готово", "клипов готово"));
    }
    refreshCount(); loadRecent();
  }
}

// ---------- clip cards ----------
function clipCard(c, folder) {
  const card = el("div", "clip");
  card.dataset.id = c.id;
  const tags = c.signals ? Object.entries(c.signals).filter(([k, v]) => v >= 1 && SIGNAL[k]).sort((a, b) => b[1] - a[1]).slice(0, 2).map(([k]) => SIGNAL[k]) : [];
  card.innerHTML = `
    <div class="media">
      <img src="${c.thumb}" alt="" loading="lazy">
      <span class="rank${c.n === 1 ? " top" : ""}">${c.n}</span>
      <div class="hover-acts">
        <button class="a-open" title="Открыть в плеере"><i class="ti ti-external-link"></i></button>
        <button class="a-dir" title="Показать в папке"><i class="ti ti-folder"></i></button>
      </div>
      <span class="edit-hint"><i class="ti ti-adjustments-horizontal"></i>Править</span>
      <span class="dur">${fmt(c.end - c.start)}</span>
    </div>
    <div class="t" title="${esc(c.title)}">${esc(c.title || "Клип " + c.n)}</div>
    <div class="tags">${tags.map((s) => `<span>${s}</span>`).join("")}<span>${fmt(c.start)}</span>
      <div class="rate"><button data-r="like" class="${c.rating === "like" ? "on" : ""}" title="Хороший клип"><i class="ti ti-thumb-up"></i></button><button data-r="dislike" class="${c.rating === "dislike" ? "on" : ""}" title="Не то"><i class="ti ti-thumb-down"></i></button></div></div>`;
  if (c.reasons && c.reasons.length) card.querySelector(".t").title = c.title + "\n\nПочему выбран:\n" + c.reasons.join("\n");
  card.querySelectorAll(".rate button").forEach((b) => b.onclick = async () => {
    const v = c.rating === b.dataset.r ? "" : b.dataset.r;
    c.rating = (await api("rate_clip", folder, c.id, v)).rating;
    card.querySelectorAll(".rate button").forEach((x) => x.classList.toggle("on", x.dataset.r === c.rating));
    if (c.rating) toast(c.rating === "like" ? "Учту: такие моменты нравятся" : "Учту: такие моменты не нужны", "ti-sparkles", 1800);
  });
  const media = card.querySelector(".media");
  let timer = null;
  media.onmouseenter = () => {
    timer = setTimeout(() => {
      if (media.querySelector("video")) return;
      const v = el("video"); v.src = c.url; v.muted = true; v.loop = true; v.autoplay = true; v.playsInline = true;
      media.insertBefore(v, media.querySelector(".rank"));
    }, 250);
  };
  media.onmouseleave = () => { clearTimeout(timer); const v = media.querySelector("video"); if (v) { v.pause(); v.removeAttribute("src"); v.remove(); } };
  media.onclick = (e) => { if (!e.target.closest(".hover-acts")) openEditor(folder, c.id); };
  card.querySelector(".a-open").onclick = () => api("open_path", c.file);
  card.querySelector(".a-dir").onclick = () => api("reveal", c.file);
  card.querySelector(".t").onclick = () => openEditor(folder, c.id);
  return card;
}

// ---------- recent (on the new page) ----------
async function loadRecent() {
  const list = (await api("projects")).slice(0, 3);
  const box = $("recent"); box.innerHTML = "";
  $("recentBlock").classList.toggle("hidden", !list.length);
  const running = !$("job").classList.contains("hidden");
  $("how").classList.toggle("hidden", running || list.length > 0);
  for (const p of list) {
    const r = el("button", "rec");
    r.innerHTML = `<div class="stack">${(p.thumbs || []).slice(0, 3).map((t) => `<img src="${t}" alt="">`).join("")}</div>
      <div><div class="rt">${esc(p.title)}</div>
      <div class="rm"><i class="ti ${KIND_ICON[p.kind] || "ti-link"}"></i>${esc(p.channel || KIND_NAME[p.kind] || "")}</div>
      <div class="rm">${plural(p.clips, "клип", "клипа", "клипов")}, ${new Date(p.created * 1000).toLocaleDateString("ru", { day: "numeric", month: "long" })}</div></div>`;
    r.onclick = () => { showPage("library"); openProject(p.dir); };
    box.appendChild(r);
  }
}

// ---------- library ----------
async function loadLibrary() {
  const list = await refreshCount();
  const box = $("projList"); box.innerHTML = "";
  if (!list.length) box.innerHTML = '<div class="list-empty">Пока ни одной нарезки</div>';
  if (curProject && !list.some((p) => p.dir === curProject)) curProject = null;
  if (!curProject && list.length) curProject = list[0].dir;
  for (const p of list) {
    const d = new Date(p.created * 1000);
    const item = el("button", "pj" + (p.dir === curProject ? " on" : ""));
    item.dataset.dir = p.dir;
    item.innerHTML = `${p.thumbs && p.thumbs[0] ? `<img src="${p.thumbs[0]}" alt="">` : '<span class="noimg"></span>'}
      <div><div class="pt">${esc(p.title)}</div>
      <div class="pm"><i class="ti ${KIND_ICON[p.kind] || "ti-link"}"></i>${d.toLocaleDateString("ru", { day: "numeric", month: "short" })}, ${plural(p.clips, "клип", "клипа", "клипов")}</div></div>`;
    item.onclick = () => openProject(p.dir);
    box.appendChild(item);
  }
  if (curProject) openProject(curProject);
  else { $("projView").classList.add("hidden"); $("projEmpty").classList.remove("hidden"); }
}
async function openProject(folder) {
  curProject = folder;
  document.querySelectorAll(".pj").forEach((x) => x.classList.toggle("on", x.dataset.dir === folder));
  let p;
  try { p = await api("open_project", folder); } catch (e) { curProject = null; $("projView").classList.add("hidden"); $("projEmpty").classList.remove("hidden"); return; }
  $("projEmpty").classList.add("hidden"); $("projView").classList.remove("hidden");
  $("projTitle").textContent = p.source.title;
  const look = p.look ? { facecam: "вебка + игра", blur: "размытый фон", crop: "обрезка", full: "чёрные поля" }[p.look.layout] : "";
  const done = p.clips.filter((c) => c.file);
  $("projMeta").innerHTML = [
    `<span><i class="ti ${KIND_ICON[p.source.kind] || "ti-link"}"></i>${esc(p.source.channel || KIND_NAME[p.source.kind])}</span>`,
    `<span><i class="ti ti-clock"></i>запись ${fmt(p.source.duration)}</span>`,
    `<span><i class="ti ti-movie"></i>${plural(done.length, "клип", "клипа", "клипов")}</span>`,
    look ? `<span><i class="ti ti-layout-rows"></i>${look}</span>` : "",
  ].join("");
  const g = $("projGrid"); g.innerHTML = "";
  done.forEach((c) => g.appendChild(clipCard(c, folder)));
  $("projFolder").onclick = () => api("open_path", folder);
  $("projDelete").onclick = async () => {
    if (!(await ask("Удалить нарезку?", `«${p.source.title}» и все её клипы будут удалены с диска.`, "Удалить", true))) return;
    await api("delete_project", folder); curProject = null;
    loadLibrary(); toast("Нарезка удалена", "ti-trash");
  };
}
$("openOut").onclick = () => api("open_output");

// ---------- settings ----------
function fillSettings() {
  if (setDesigner) { setDesigner.sync(); setPv.setLook(lookOf(S), setCtx); }
  showSplitSetting();
  document.querySelectorAll("#settingsForm [data-k]").forEach((inp) => {
    const k = inp.dataset.k, v = S[k];
    if (inp.type === "checkbox") inp.checked = !!v; else inp.value = v ?? "";
    if (inp.type === "range") paintRange(inp);
    if (inp.dataset.bound) return;
    inp.dataset.bound = 1;
    inp.addEventListener("change", async () => {
      let val = inp.type === "checkbox" ? inp.checked : inp.value;
      if (inp.type === "number" || inp.type === "range") {
        val = parseFloat(val);
        if (isNaN(val)) { inp.value = S[k]; return; }
        val = Math.min(inp.max !== "" ? +inp.max : val, Math.max(+inp.min, val)); inp.value = val;
      }
      if (k === "max_height") val = parseInt(val);
      S[k] = val;
      await api("save_settings", { [k]: val });
      if (k === "clips") $("optClips").value = val;
      toast("Сохранено", "ti-check", 1200);
    });
  });
}
// ---------- «О клипе»: why it was picked, texts for publishing, the rating ----------
const PLATFORM = { tiktok: "TikTok", youtube: "YouTube", instagram: "Instagram", vk: "VK" };
function fillInfo(c) {
  const why = c.reasons || [];
  $("edWhy").innerHTML = why.length ? why.map((r) => `<li>${esc(r)}</li>`).join("") : "<li>Клип из нарезки старой версии: подробностей нет</li>";
  const p = c.publish || {}, rows = [];
  if (p.hook) rows.push(["Зацепка", p.hook]);
  if (p.title || c.title) rows.push(["Название", p.title || c.title]);
  if (p.description) rows.push(["Описание", p.description]);
  for (const [k, n] of Object.entries(PLATFORM)) {
    const tags = (p.hashtags || {})[k];
    if (tags && tags.length) rows.push(["Хештеги " + n, (Array.isArray(tags) ? tags : [tags]).join(" ")]);
  }
  $("edPubNote").textContent = S.llm_provider && S.llm_provider !== "off" ? "" : "написано своими правилами; с нейросетью по ключу тексты лучше";
  $("edPub").innerHTML = rows.map(([n, v], i) => `<div class="pub-row"><span>${esc(n)}</span><div>${esc(v)}</div><button class="icon-btn" data-i="${i}" title="Скопировать"><i class="ti ti-clipboard"></i></button></div>`).join("");
  $("edPub").querySelectorAll("button").forEach((b) => b.onclick = () => { navigator.clipboard.writeText(rows[+b.dataset.i][1]).then(() => toast("Скопировано", "ti-clipboard-check", 1200)); });
  showRating(c.rating || "");
}
function showRating(r) { $("edLike").classList.toggle("on", r === "like"); $("edDislike").classList.toggle("on", r === "dislike"); }
for (const [id, v] of [["edLike", "like"], ["edDislike", "dislike"]]) $(id).onclick = async () => {
  if (!ED) return;
  const nv = ED.c.rating === v ? "" : v;
  ED.c.rating = (await api("rate_clip", ED.folder, ED.c.id, nv)).rating;
  showRating(ED.c.rating);
};

// ---------- smart picking settings: the language model by key, what was learned ----------
async function fillSmart() {
  const on = S.llm_provider && S.llm_provider !== "off";
  $("llmOpts").classList.toggle("off", !on);
  const info = await api("llm_info"), prov = info.providers[S.llm_provider] || {};
  if (on) {
    $("llmKeyNote").textContent = prov.key ? "Хранится только на этом компьютере" : "Для Ollama и LM Studio не нужен; для OpenAI и шлюзов — нужен";
    $("llmKey").value = "";
    $("llmKey").placeholder = info.keys[S.llm_provider] ? "ключ сохранён (" + info.keys[S.llm_provider] + ")" : "вставь ключ";
    document.querySelector('[data-k="llm_model"]').placeholder = prov.model || "";
    document.querySelector('[data-k="llm_base_url"]').placeholder = prov.base || "";
    $("llmModelNote").textContent = "Пусто — " + (prov.model || "по умолчанию");
  }
  const L = await api("learn_info");
  $("learnList").innerHTML = Object.entries(L).map(([k, x]) => `<div class="learn-item"><i class="ti ${KIND_ICON[x.kind] || "ti-link"}"></i><b>${esc(x.name)}</b>
    <span>${esc(x.trained ? "подстроено: " + x.summary : x.summary || "оценок пока мало")} · оценок ${x.labelled}</span>
    <button class="link" data-k="${esc(k)}">Забыть</button></div>`).join("");
  $("learnList").querySelectorAll("button").forEach((b) => b.onclick = async () => {
    if (!(await ask("Забыть оценки канала?", "Веса для этого канала вернутся к обычным.", "Забыть", true))) return;
    await api("learn_forget", b.dataset.k); fillSmart();
  });
}
document.querySelector('[data-k="llm_provider"]').addEventListener("change", () => setTimeout(fillSmart, 50));
$("llmKeySave").onclick = async () => {
  const k = $("llmKey").value.trim();
  await api("llm_set_key", S.llm_provider, k);
  toast(k ? "Ключ сохранён" : "Ключ удалён", "ti-key"); fillSmart();
};
$("llmCheck").onclick = async () => {
  const st = $("llmStatus"), b = $("llmCheck");
  st.className = ""; st.textContent = "Проверяю…"; b.disabled = true;
  const typed = $("llmKey").value.trim();
  if (typed) await api("llm_set_key", S.llm_provider, typed);
  const r = await api("llm_check");
  b.disabled = false;
  st.className = r.ok ? "ok" : "bad";
  let msg = r.message || "Не получилось";
  if (/ConnectionError|10061|refused/i.test(msg)) msg = "Сервер не отвечает" + (S.llm_provider === "openai" ? ": запущен ли Ollama / LM Studio и верный ли адрес?" : ": проверь интернет и прокси");
  else if (msg.length > 180) msg = msg.slice(0, 180) + "…";
  st.textContent = r.ok ? `Работает: ${r.model || ""}${r.seconds ? ", ответ за " + (+r.seconds).toFixed(1) + " с" : ""}` : msg;
  if (typed) fillSmart();
};

// ---------- presets (core/presets.py): the whole look in one named set ----------
let PR = { list: [], current: "", channels: {} };
const LAY_ICON = { facecam: "lay-fc", split: "lay-sp", crop: "lay-cr", full: "lay-fu", blur: "lay-bl", auto: "lay-bl" };
async function loadPresets(r) {
  PR = r || await api("presets");
  drawPresets(); fillPresetSelect();
}
function presetWord(v) {
  const look = lookOf(v), w = look.upper ? "ВОТ ЭТО" : "Вот это";
  const k = 15 / (+look.size * ((FONT_INFO[look.font] || {}).scale || 0.8));
  return `<div class="sp-line static">${lineHTML(look, w.split(" "), 1, 0.6, k, { noScale: true })}</div>`;
}
function drawPresets() {
  const g = $("prGrid");
  g.innerHTML = PR.list.map((p) => {
    const v = { ...S, ...p.values }, lay = LAY_ICON[v.layout] || "lay-bl";
    return `<div class="pr-card ${p.id === S.preset ? "on" : ""}" data-id="${esc(p.id)}" title="Применить">
      <div class="pr-top"><span class="lay ${lay}"><i></i><i></i></span><div class="pr-name">${esc(p.name)}</div></div>
      <div class="pr-word">${v.subtitles === false ? '<span class="note">без субтитров</span>' : presetWord(v)}</div>
      <div class="pr-note">${esc(p.note || [v.format, plural(v.clips, "клип", "клипа", "клипов"), `${v.min_len}–${v.max_len} с`].join(", "))}</div>
      <div class="pr-tools">
        <span class="pr-tag">${p.builtin ? "встроенный" : "свой"}</span>
        <button data-act="copy" title="Копия"><i class="ti ti-copy"></i></button>
        ${p.builtin ? "" : '<button data-act="save" title="Записать в него текущие настройки"><i class="ti ti-device-floppy"></i></button><button data-act="rename" title="Переименовать"><i class="ti ti-pencil"></i></button>'}
        <button data-act="export" title="Сохранить в файл"><i class="ti ti-file-export"></i></button>
        ${p.builtin ? "" : '<button data-act="delete" title="Удалить"><i class="ti ti-trash"></i></button>'}
      </div></div>`;
  }).join("");
  g.querySelectorAll(".pr-card").forEach((c) => c.onclick = (e) => {
    const b = e.target.closest("[data-act]"), id = c.dataset.id;
    if (b) { e.stopPropagation(); presetAct(b.dataset.act, id); } else applyPreset(id);
  });
  // channels
  const chans = Object.entries(PR.channels || {});
  $("prChans").classList.toggle("hidden", !chans.length);
  const opts = (sel) => `<option value="">Как в настройках</option>` + PR.list.map((p) => `<option value="${esc(p.id)}" ${p.id === sel ? "selected" : ""}>${esc(p.name)}</option>`).join("");
  $("prChanList").innerHTML = chans.map(([key, c]) => `<div class="pr-chan"><span><i class="ti ${KIND_ICON[c.kind] || "ti-link"}"></i>${esc(c.name)}</span>
    <div class="select"><select data-ch="${esc(key)}">${opts(c.preset)}</select></div></div>`).join("");
  $("prChanList").querySelectorAll("select").forEach((s) => s.onchange = async () => {
    await loadPresets(await api("preset_bind", s.dataset.ch, s.value));
    toast(s.value ? "Канал будет нарезаться с этим пресетом" : "Канал берёт настройки", "ti-link");
  });
}
function fillPresetSelect() {
  const sel = $("optPreset"), cur = sel.value;
  sel.innerHTML = `<option value="">Текущие настройки</option>` + PR.list.map((p) => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("");
  sel.value = PR.list.some((p) => p.id === cur) ? cur : "";
}
$("optPreset").addEventListener("change", () => {
  const p = PR.list.find((x) => x.id === $("optPreset").value);
  $("optClips").value = (p && p.values.clips) || S.clips;
});
function afterLook(r, text, icon) {
  S = r.settings; INIT.settings = S; fillSettings(); drawPresets(); $("optClips").value = S.clips;
  toast(text, icon, 6000, { label: "Отменить", fn: async () => {
    S = await api("preset_restore", r.before); INIT.settings = S; fillSettings(); drawPresets(); $("optClips").value = S.clips;
    toast("Вернул как было", "ti-arrow-back-up");
  } });
}
async function applyPreset(id) {
  const r = await api("preset_apply", id);
  if (r.error) { toast(r.error, "ti-alert-triangle"); return; }
  afterLook(r, "Пресет «" + (PR.list.find((p) => p.id === id) || {}).name + "» применён", "ti-check");
}
async function presetAct(act, id) {
  const p = PR.list.find((x) => x.id === id);
  if (act === "copy") { await loadPresets(await api("preset_duplicate", id)); toast("Копия создана", "ti-copy"); }
  if (act === "rename") {
    const name = await ask("Переименовать пресет", "", "Сохранить", false, p.name);
    if (name) await loadPresets(await api("preset_rename", id, name));
  }
  if (act === "save") {
    if (!(await ask("Записать текущие настройки в «" + p.name + "»?", "Раскладка, формат, субтитры и длина клипов из настроек ниже заменят то, что было в пресете.", "Записать"))) return;
    await loadPresets(await api("preset_save", p.name, id)); toast("Пресет обновлён", "ti-device-floppy");
  }
  if (act === "export") { const f = await api("preset_export", id); if (f) toast("Сохранено в " + f.split("\\").pop(), "ti-file-export"); }
  if (act === "delete") {
    if (!(await ask("Удалить пресет «" + p.name + "»?", "Каналы, которые его брали, перейдут на настройки.", "Удалить", true))) return;
    await loadPresets(await api("preset_delete", id)); S.preset = PR.current; toast("Пресет удалён", "ti-trash");
  }
}
$("prSave").onclick = async () => {
  const name = await ask("Новый пресет", "Сохранит раскладку, формат, субтитры и длину клипов из настроек.", "Сохранить", false, "Мой пресет");
  if (!name) return;
  const r = await api("preset_save", name, null);
  S.preset = r.current; await loadPresets(r); toast("Пресет «" + name + "» сохранён", "ti-device-floppy");
};
$("prRandom").onclick = async () => afterLook(await api("preset_random"), "Новый случайный вид", "ti-dice-5");
$("prImport").onclick = async () => {
  const r = await api("preset_import");
  if (!r) return;
  if (r.error) { toast(r.error, "ti-alert-triangle"); return; }
  await loadPresets(r); toast("Пресет добавлен", "ti-file-import");
};

// the background video of the split layout: a file or a folder
function showSplitSetting() {
  const p = S.split_video || "";
  $("splitInfo").textContent = p ? p : "Для раскладки «стрим + фоновое видео»: файл или папка (каждый клип возьмёт своё)";
  $("splitClear").classList.toggle("hidden", !p);
}
async function setSplitVideo(p) {
  S.split_video = p;
  await api("save_settings", { split_video: p });
  showSplitSetting();
  if (p) toast("Фоновое видео выбрано", "ti-movie", 1400);
}
$("splitFile").onclick = async () => { const p = await api("pick_split_video", false); if (p) setSplitVideo(p); };
$("splitDir").onclick = async () => { const p = await api("pick_split_video", true); if (p) setSplitVideo(p); };
$("splitClear").onclick = () => setSplitVideo("");

// ---------- updates: GitHub release → app.zip (code only) → ClipForge.exe swaps it on restart ----------
const UPD = { st: null, timer: null };
function mb(n) { return n ? (n / 1048576).toFixed(n > 10485760 ? 0 : 1) + " МБ" : ""; }
function showUpdate(st) {
  UPD.st = st;
  const card = $("updCard"), show = ["available", "downloading", "ready"].includes(st.state);
  card.classList.toggle("hidden", !show);
  $("updBarBox").classList.toggle("hidden", st.state !== "downloading");
  $("updBar").style.width = ((st.progress || 0) * 100) + "%";
  if (st.state === "available") {
    $("updTitle").textContent = "Доступна версия " + st.latest;
    $("updSub").textContent = st.error ? "Не скачалось: " + st.error : st.can_install ? "Скачать " + mb(st.size) + ": только код программы" : "Обнови папку программы (git pull)";
  } else if (st.state === "downloading") {
    $("updTitle").textContent = "Скачиваю " + st.latest;
    $("updSub").textContent = Math.round((st.progress || 0) * 100) + "%";
  } else if (st.state === "ready") {
    $("updTitle").textContent = "Версия " + st.latest + " готова";
    $("updSub").textContent = "Нажми, чтобы перезапустить";
  }
  const s = $("updStatus");
  if (s) s.textContent = {
    checking: "Проверяю…",
    latest: "Это последняя версия",
    error: "Не получилось проверить: " + (st.error || ""),
    available: "Доступна версия " + st.latest,
    downloading: "Скачиваю версию " + st.latest + "…",
    ready: "Версия " + st.latest + " скачана, перезапусти программу",
  }[st.state] || s.textContent;
  clearTimeout(UPD.timer);
  if (st.state === "checking" || st.state === "downloading") UPD.timer = setTimeout(pollUpdate, 600);
}
async function pollUpdate() { showUpdate(await api("update_state")); }
$("updCard").onclick = async () => {
  const st = UPD.st;
  if (!st) return;
  if (st.state === "available") {
    if (!st.can_install) { if (st.url) api("open_path", st.url); return; }
    $("dlgText").classList.add("upd-notes");
    const go = await ask("ClipForge " + st.latest, st.notes || "Исправления и улучшения.", "Скачать " + mb(st.size));
    $("dlgText").classList.remove("upd-notes");
    if (go) showUpdate(await api("update_download"));
  } else if (st.state === "ready") {
    if (!(await ask("Перезапустить ClipForge?", "Программа закроется и откроется уже версией " + st.latest + ". Клипы и настройки останутся.", "Перезапустить"))) return;
    const r = await api("update_restart");
    if (!r.ok) toast(r.error, "ti-alert-triangle", 4000);
  }
};
$("updCheck").onclick = async () => {
  showUpdate({ ...(UPD.st || {}), state: "checking" });
  const st = await api("update_check");
  showUpdate(st);
  if (st.state === "latest") toast("Установлена последняя версия");
};

$("pickOut").onclick = async () => {
  const p = await api("pick_folder");
  if (!p) return;
  const r = await api("save_settings", { output_dir: p });
  INIT.output = r.output; showOutput(); toast("Клипы будут сохраняться в " + r.output, "ti-folder");
};
$("resetSettings").onclick = async () => {
  if (!(await ask("Вернуть настройки по умолчанию?", "Папка для клипов и запомненные вебки каналов останутся.", "Вернуть"))) return;
  S = await api("reset_settings"); INIT.settings = S; fillSettings(); $("optClips").value = S.clips; toast("Настройки сброшены");
};

// subtitles in the settings: the designer and a phone playing a sample sentence in that style
const SAMPLE = (() => {
  const text = "Ты видел что сейчас было? Это просто невероятно, я в шоке", out = [];
  let t = 0.3;
  for (const w of text.split(" ")) { const d = 0.16 + w.length * 0.035; out.push({ w, s: +t.toFixed(2), e: +(t + d).toFixed(2) }); t += d + (/[?.!]$/.test(w) ? 0.5 : 0.06); }
  return { words: out, length: t + 0.9 };
})();
let setDesigner = null, setPv = null, setCtx = { layout: "blur", cam_share: 0.36 }, subSaveTimer = null, subPending = {};
function saveSubs(ch) {
  Object.assign(subPending, ch);
  clearTimeout(subSaveTimer);
  subSaveTimer = setTimeout(() => { const c = subPending; subPending = {}; api("save_settings", c); }, 350);
}
function openSubStudio() {
  if (!setDesigner) {
    setPv = new SubPreview($("setSubs"));
    setPv.setWords(SAMPLE.words, 0, SAMPLE.length);
    setDesigner = buildDesigner($("sdSettings"), () => S, (ch) => { Object.assign(S, ch); saveSubs(ch); setPv.setLook(lookOf(S), setCtx); });
    dragPosition($("setSubs"), (y) => { S.sub_pos = y; saveSubs({ sub_pos: y }); setPv.setLook(lookOf(S), setCtx); setDesigner.sync(); });
    (function tick() {
      if ($("page-settings").classList.contains("on")) setPv.draw((performance.now() / 1000) % SAMPLE.length);
      requestAnimationFrame(tick);
    })();
  }
  setCtx = { ...S, layout: ["facecam", "split"].includes(S.layout) ? S.layout : "blur" };
  $("setPhone").style.aspectRatio = "1080 / " + frameH(setCtx);
  setDesigner.sync(); setPv.setLook(lookOf(S), setCtx);
  api("sample_still").then((r) => {
    if (!r) return;
    $("setStill").src = r.url;
    setCtx = r; $("setPhone").style.aspectRatio = "1080 / " + frameH(r);
    setPv.setLook(lookOf(S), setCtx);
  });
}

// ---------- editor ----------
let ED = null, edDesigner = null;
const SUBKEYS = ["subtitles", "sub_style", ...SUB_KEYS.map((k) => "sub_" + k)];

document.querySelectorAll("#edTabs button").forEach((b) => b.onclick = () => {
  document.querySelectorAll("#edTabs button").forEach((x) => x.classList.toggle("on", x === b));
  document.querySelectorAll(".et").forEach((x) => x.classList.toggle("on", x.id === "et-" + b.dataset.et));
  if (b.dataset.et === "look") loadFrame();
  if (b.dataset.et !== "cut") $("edSrc").pause();
});
function dirty(v = true) {
  if (!ED) return;
  ED.dirty = v; $("edDirty").classList.toggle("hidden", !v);
  if (v) { if (PV.mode !== "live") pvMode("live"); else pvRefresh(); }   // a change: show it at once
}

async function openEditor(folder, id) {
  let c;
  try { c = await api("get_clip", folder, id); } catch (e) { toast("Клип не найден", "ti-alert-triangle"); return; }
  // the clip's own subtitle choices; one edited before looks had colours keeps its preset's values
  const cs = c.subs || {}, old = cs.sub_style && !("sub_effect" in cs) && INIT.presets[cs.sub_style];
  const subs = {};
  for (const k of SUBKEYS) {
    const bare = k.slice(4);
    subs[k] = k in cs ? cs[k] : (old && bare in old && bare !== "pos" ? old[bare] : S[k]);
  }
  const L = c.look || {};   // the clip's look resolved over the settings
  ED = { folder, c, start: c.start, end: c.end, layout: c.layout || "blur",
         facecam: c.facecam ? { ...c.facecam } : null, face_x: c.face_x ?? 0.5, game_x: c.game_x ?? 0.5,
         cam_share: c.cam_share ?? S.cam_share, game_zoom: c.game_zoom ?? 1, subs,
         format: L.format || "9:16", cam_pos: L.cam_pos || "top", cam_width: +(L.cam_width ?? 1),
         sep: +(L.sep || 0), sep_color: L.sep_color || "#FFFFFF", split_share: +(L.split_share ?? 0.6),
         split_zoom: +(L.split_zoom ?? 1), split_x: +(L.split_x ?? 0.5), split_file: c.split_file || null,
         split_url: L.split_url || "", split_offset: +(c.split_offset || 0),
         ret_scene: c.ret_scene || null, ret_seed: c.ret_seed || null, ret_params: c.ret_params || null,
         ret_volume: +(L.ret_volume ?? 0.25),
         words: JSON.parse(JSON.stringify(c.words || [])), wordsEdited: false, frameFor: null, dirty: false };
  $("edTitle").value = c.title || "";
  $("edOut").src = c.url; $("edSrc").src = c.seg_url;
  $("edErr").classList.add("hidden"); $("edBusy").classList.add("hidden"); $("edSave").disabled = false;
  document.querySelector('#edTabs button[data-et="cut"]').click();
  for (const [k, v] of [["lkCam", ED.cam_share], ["lkGameX", ED.game_x], ["lkFaceX", ED.face_x], ["lkCamW", ED.cam_width], ["lkRetVol", ED.ret_volume],
                        ["lkSplit", ED.split_share], ["lkSplitX", ED.split_x], ["lkSep", ED.sep]]) { $(k).value = v; paintRange($(k)); }
  $("pvSplit").src = ED.split_url || "";
  if (!ED.split_url) $("pvSplit").removeAttribute("src");
  showSplitName();
  setLayout(ED.layout);
  if (!edDesigner) edDesigner = buildDesigner($("sdEditor"), () => ED.subs, (ch) => {
    Object.assign(ED.subs, ch);
    if ("sub_words" in ch) renderLines();
    dirty();
  });
  $("sbOn").checked = !!subs.subtitles; edDesigner.sync();
  fillInfo(c);
  $("tlWords").dataset.for = "";
  $("pvSrc").src = c.seg_url;
  pvMode("final");
  drawTimeline(); renderLines(); dirty(false);
  $("editor").classList.remove("hidden");
}
async function closeEditor() {
  if (ED && ED.dirty && !(await ask("Выйти без перемонтажа?", "Изменения этого клипа не сохранятся.", "Выйти"))) return false;
  for (const v of [$("edSrc"), $("edOut"), $("pvSrc"), $("pvSplit")]) { v.pause(); v.removeAttribute("src"); v.load(); }
  $("editor").classList.add("hidden"); ED = null;
  return true;
}
$("edClose").onclick = closeEditor;
document.addEventListener("keydown", (e) => {
  if (!ED || !$("dialog").classList.contains("hidden")) return;
  if (e.key === "Escape") closeEditor();
  if (e.key === " " && !/INPUT|SELECT|TEXTAREA|BUTTON/.test(document.activeElement.tagName)) { e.preventDefault(); playPreview(); }
});
$("edTitle").addEventListener("input", () => dirty());

// preview player: «Готовый клип» plays the rendered file; «Превью» builds the picture live from the source
// piece (canvas) with the subtitles on top, so every change is visible before re-rendering
function togglePlay(v) { v.paused ? v.play().catch(() => {}) : v.pause(); }
const PV = { mode: "final", sub: new SubPreview($("pvSubs")), raf: 0 };
function pvMode(m) {
  PV.mode = m;
  const live = m === "live";
  document.querySelectorAll("#pvMode button").forEach((b) => b.classList.toggle("on", b.dataset.m === m));
  $("edOut").classList.toggle("hidden", live); $("pvCanvas").classList.toggle("hidden", !live);
  (live ? $("edOut") : $("pvSrc")).pause();
  $("edPhone").classList.remove("playing");
  if (live) pvRefresh(); else pvTime();
}
document.querySelectorAll("#pvMode button").forEach((b) => b.onclick = () => ED && pvMode(b.dataset.m));
function pvRefresh() {
  if (!ED) return;
  PV.sub.setLook(lookOf(ED.subs), lookChanges());
  PV.sub.setWords(ED.words, ED.start, ED.end);
  $("pvSubs").classList.toggle("hidden", PV.mode !== "live" || !$("sbOn").checked);
  pvDraw();
}
function pvDraw() {
  if (!ED || PV.mode !== "live") return;
  const v = $("pvSrc");
  const t = v.currentTime + ED.c.seg_start - ED.start;
  if (ED.layout === "split") syncSplit(t, !v.paused);
  const bg = ED.layout === "retention" ? syncRet(t) : $("pvSplit");
  drawLayout($("pvCanvas"), v, ED.layout, lookChanges(), bg);
  PV.sub.draw(t);
  pvTime();
}
function pvTime() {
  if (!ED) return;
  if (PV.mode === "live") { const t = $("pvSrc").currentTime + ED.c.seg_start - ED.start; $("pvTime").textContent = fmt(Math.max(0, t)) + " / " + fmt(ED.end - ED.start); }
  else { const v = $("edOut"); $("pvTime").textContent = fmt(v.currentTime) + " / " + fmt(v.duration || 0); }
}
function pvLoop() {
  const v = $("pvSrc");
  if (!ED || PV.mode !== "live" || v.paused) { PV.raf = 0; return; }
  if (v.currentTime + ED.c.seg_start >= ED.end) v.currentTime = ED.start - ED.c.seg_start;
  pvDraw();
  PV.raf = requestAnimationFrame(pvLoop);
}
function playPreview() {
  if (!ED) return;
  if (PV.mode !== "live") { togglePlay($("edOut")); return; }
  const v = $("pvSrc"), t = v.currentTime + ED.c.seg_start;
  if (v.paused && (t < ED.start || t >= ED.end - 0.05)) v.currentTime = ED.start - ED.c.seg_start;
  togglePlay(v);
}
$("pvSrc").addEventListener("loadeddata", () => { if (ED) { $("pvSrc").currentTime = ED.start - ED.c.seg_start; } });
$("pvSrc").addEventListener("seeked", pvDraw);
$("pvSrc").addEventListener("play", () => { $("edPhone").classList.add("playing"); if (!PV.raf) PV.raf = requestAnimationFrame(pvLoop); });
$("pvSrc").addEventListener("pause", () => { $("edPhone").classList.remove("playing"); $("pvSplit").pause(); });
// the split background follows the clip: render.py starts it at split_offset and loops it
function syncSplit(t, playing) {
  const b = $("pvSplit");
  if (!b.duration || !isFinite(b.duration)) return;
  const want = (ED.split_offset + Math.max(0, t)) % b.duration;
  if (Math.abs(b.currentTime - want) > (playing ? 0.35 : 0.05)) b.currentTime = want;
  if (playing && b.paused) b.play().catch(() => {});
  if (!playing && !b.paused) b.pause();
}
$("pvSplit").addEventListener("loadeddata", () => pvDraw());
$("pvSplit").addEventListener("seeked", () => { if ($("pvSrc").paused) pvDraw(); });
$("pvCanvas").onclick = playPreview;
$("edOut").onclick = () => togglePlay($("edOut"));
$("edPlay").onclick = playPreview;
$("edOut").addEventListener("play", () => $("edPhone").classList.add("playing"));
$("edOut").addEventListener("pause", () => $("edPhone").classList.remove("playing"));
$("edOut").addEventListener("timeupdate", pvTime);
$("edOut").addEventListener("loadedmetadata", pvTime);
dragPosition($("pvSubs"), (y) => { if (!ED) return; ED.subs.sub_pos = y; edDesigner.sync(); dirty(); });

// timeline (seg_start..seg_end in stream seconds)
function tlX(t) { const c = ED.c; return (t - c.seg_start) / (c.seg_end - c.seg_start) * 100; }
function tlT(px) { const r = $("tl").getBoundingClientRect(); const c = ED.c; return c.seg_start + Math.min(1, Math.max(0, (px - r.left) / r.width)) * (c.seg_end - c.seg_start); }
function drawTimeline() {
  const a = tlX(ED.start), b = tlX(ED.end);
  $("tlA").style.left = a + "%"; $("tlB").style.left = b + "%";
  $("tlSel").style.left = a + "%"; $("tlSel").style.width = (b - a) + "%";
  $("cutA").textContent = fmt(ED.start - ED.c.seg_start);
  $("cutB").textContent = fmt(ED.end - ED.c.seg_start);
  $("cutLen").textContent = (ED.end - ED.start).toFixed(1) + " с";
  const w = $("tlWords"), key = ED.c.id + ":" + ED.words.length;
  if (w.dataset.for !== key) {
    w.dataset.for = key;
    w.innerHTML = ED.words.map((x) => `<i style="left:${tlX(x.s)}%;width:${Math.max(0.25, tlX(x.e) - tlX(x.s))}%"></i>`).join("");
  }
}
function dragHandle(h, which) {
  h.addEventListener("mousedown", (e) => {
    e.stopPropagation(); e.preventDefault();
    const move = (ev) => {
      const t = tlT(ev.clientX);
      if (which === "a") ED.start = Math.max(ED.c.seg_start, Math.min(t, ED.end - 2));
      else ED.end = Math.min(ED.c.seg_end, Math.max(t, ED.start + 2));
      drawTimeline(); dirty();
      $("edSrc").currentTime = (which === "a" ? ED.start : ED.end) - ED.c.seg_start;
    };
    const up = () => { window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up); renderLines(); };
    window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
  });
}
dragHandle($("tlA"), "a"); dragHandle($("tlB"), "b");
$("tl").addEventListener("mousedown", (e) => { $("edSrc").currentTime = tlT(e.clientX) - ED.c.seg_start; });
$("edSrc").addEventListener("timeupdate", () => {
  if (!ED) return;
  const v = $("edSrc"), t = v.currentTime + ED.c.seg_start;
  $("tlPlay").style.left = tlX(t) + "%";
  $("srcTime").textContent = fmt(v.currentTime);
  if (ED.playSel && t >= ED.end) { v.pause(); ED.playSel = false; }
});
$("edSrc").addEventListener("play", () => { $("srcPlay").innerHTML = '<i class="ti ti-player-pause"></i>'; });
$("edSrc").addEventListener("pause", () => { $("srcPlay").innerHTML = '<i class="ti ti-player-play"></i>'; });
$("edSrc").onclick = () => togglePlay($("edSrc"));
$("srcPlay").onclick = () => togglePlay($("edSrc"));
$("cutPlay").onclick = () => { const v = $("edSrc"); v.currentTime = ED.start - ED.c.seg_start; ED.playSel = true; v.play(); };
$("cutSetA").onclick = () => { ED.start = Math.min($("edSrc").currentTime + ED.c.seg_start, ED.end - 2); drawTimeline(); renderLines(); dirty(); };
$("cutSetB").onclick = () => { ED.end = Math.max($("edSrc").currentTime + ED.c.seg_start, ED.start + 2); drawTimeline(); renderLines(); dirty(); };

// look
document.querySelectorAll("#layoutSeg button").forEach((b) => b.onclick = () => { setLayout(b.dataset.l); dirty(); });
function setLayout(l) {
  ED.layout = l;
  document.querySelectorAll("#layoutSeg button").forEach((b) => b.classList.toggle("on", b.dataset.l === l));
  if (l === "facecam" && !ED.facecam) ED.facecam = { x: 0, y: 0, w: 0.25, h: 0.25 };
  $("lookHint").textContent = {
    facecam: "Обведи вебку рамкой: тяни рамку за середину, размер — за кружок в углу. Можно нарисовать заново мышкой.",
    blur: "Весь кадр по центру, сверху и снизу его размытая копия.",
    crop: "В клип попадает выделенная полоса. Двигай её ползунком «Сдвиг обрезки».",
    full: "Весь кадр по центру, сверху и снизу чёрные поля.",
    split: "Стрим сверху, снизу фоновое видео (паркур, мыло, игра). Папку с видео выбирают в настройках: каждый клип берёт своё.",
    retention: "Стрим сверху, снизу залипалка: физика с неоновым свечением, к концу клипа доходит до развязки. Сцену и звук выбирай ниже.",
  }[l];
  lookControls();
  drawLook();
}
// which controls the layout has, and their state
function lookControls() {
  const l = ED.layout, seams = l === "facecam" || l === "split" || l === "retention";
  document.querySelectorAll(".only-facecam").forEach((x) => x.classList.toggle("hidden", l !== "facecam"));
  document.querySelectorAll(".only-crop").forEach((x) => x.classList.toggle("hidden", l !== "crop"));
  const splitLike = l === "split" || l === "retention";
  document.querySelectorAll(".only-split").forEach((x) => x.classList.toggle("hidden", !splitLike));
  document.querySelectorAll(".only-splitvid").forEach((x) => x.classList.toggle("hidden", l !== "split"));
  document.querySelectorAll(".only-ret").forEach((x) => x.classList.toggle("hidden", l !== "retention"));
  document.querySelectorAll(".only-seams").forEach((x) => x.classList.toggle("hidden", !seams));
  if (l === "retention") { if (!ED.ret_scene) pickRet(S.ret_scene); $("lkRetScene").value = ED.ret_scene; }
  $("lkSepColorRow").classList.toggle("hidden", !seams || !ED.sep);
  $("lkZoom").value = l === "split" ? ED.split_zoom : ED.game_zoom; paintRange($("lkZoom"));
  document.querySelectorAll("#lkFormat .chip").forEach((b) => b.classList.toggle("on", b.dataset.v === ED.format));
  document.querySelectorAll("#lkCamPos .chip").forEach((b) => b.classList.toggle("on", b.dataset.v === ED.cam_pos));
  document.querySelectorAll("#lkSepColor .sw").forEach((b) => b.classList.toggle("on", b.dataset.c === ED.sep_color));
  $("edPhone").style.aspectRatio = "1080 / " + frameH(ED);
}
function showSplitName() {
  const f = ED.split_file || "";
  $("lkSplitName").textContent = f ? f.split(/[\\/]/).pop() : (ED.split_url ? "Из настроек" : "Фон не выбран — выбери видео");
}
async function loadFrame() {
  if (ED.frameFor === ED.c.id) return;
  ED.frameFor = ED.c.id;
  $("frameImg").src = await api("source_frame", ED.folder, ED.c.id, (ED.start + ED.end) / 2 - ED.c.seg_start);
  drawLook();
}
function drawLook() {
  const r = $("camRect"), cr = $("cropRect");
  r.classList.toggle("hidden", ED.layout !== "facecam");
  cr.classList.toggle("hidden", ED.layout !== "crop");
  if (ED.layout === "facecam" && ED.facecam) {
    const f = ED.facecam;
    Object.assign(r.style, { left: f.x * 100 + "%", top: f.y * 100 + "%", width: f.w * 100 + "%", height: f.h * 100 + "%" });
  }
  cr.classList.toggle("hidden", ED.layout !== "crop" && ED.layout !== "split");
  if (ED.layout === "crop" || ED.layout === "split") {
    // the part of the source that goes into the clip (compose: crop / _game_crop of the split's top)
    const img = $("frameImg"), W = img.naturalWidth || 1920, H = img.naturalHeight || 1080, OH = frameH(ED);
    const split = ED.layout === "split" || ED.layout === "retention";
    const bandH = split ? evenPx(OH * clampN(ED.split_share, 0.3, 0.8)) : OH;
    const z = split ? ED.split_zoom : ED.game_zoom, xc = split ? ED.split_x : ED.face_x;
    const [cw, ch, cx, cy] = gameCrop(W, H, Math.max(1, z), xc, 1080, bandH);
    Object.assign(cr.style, { left: cx / W * 100 + "%", width: cw / W * 100 + "%", top: cy / H * 100 + "%", bottom: (1 - (cy + ch) / H) * 100 + "%" });
  }
}
(function camDrag() {
  const wrap = $("frameWrap"), rect = $("camRect"), grip = rect.querySelector(".grip");
  const pos = (e) => { const b = wrap.getBoundingClientRect(); return [Math.min(1, Math.max(0, (e.clientX - b.left) / b.width)), Math.min(1, Math.max(0, (e.clientY - b.top) / b.height))]; };
  const track = (onMove) => {
    const up = () => { window.removeEventListener("mousemove", onMove); window.removeEventListener("mouseup", up); };
    window.addEventListener("mousemove", onMove); window.addEventListener("mouseup", up); dirty();
  };
  rect.addEventListener("mousedown", (e) => {
    if (e.target === grip) return;
    e.stopPropagation(); e.preventDefault();
    const [x0, y0] = pos(e), f0 = { ...ED.facecam };
    track((ev) => { const [x, y] = pos(ev); ED.facecam.x = Math.min(1 - f0.w, Math.max(0, f0.x + x - x0)); ED.facecam.y = Math.min(1 - f0.h, Math.max(0, f0.y + y - y0)); drawLook(); });
  });
  grip.addEventListener("mousedown", (e) => {
    e.stopPropagation(); e.preventDefault();
    track((ev) => { const [x, y] = pos(ev); ED.facecam.w = Math.max(0.04, x - ED.facecam.x); ED.facecam.h = Math.max(0.04, y - ED.facecam.y); drawLook(); });
  });
  wrap.addEventListener("mousedown", (e) => {
    if (ED.layout !== "facecam") return;
    e.preventDefault();
    const [x0, y0] = pos(e);
    track((ev) => { const [x, y] = pos(ev); ED.facecam = { x: Math.min(x, x0), y: Math.min(y, y0), w: Math.max(0.04, Math.abs(x - x0)), h: Math.max(0.04, Math.abs(y - y0)) }; drawLook(); });
  });
})();
$("lkCam").addEventListener("input", (e) => { ED.cam_share = +e.target.value; dirty(); });
// the satisfying animation of the clip: the same scene, seed and parameters as core/retention renders
function sceneName(id) { return (RetentionPreview.scenes.find((s) => s.id === id) || {}).name || id; }
function pickRet(scene, fresh = false) {
  const ids = RetentionPreview.scenes.map((s) => s.id);
  if (!ids.length) return;
  if (!ids.includes(scene)) scene = ids[Math.floor(Math.random() * ids.length)];
  ED.ret_scene = scene;
  ED.ret_seed = fresh || !ED.ret_seed ? 1 + Math.floor(Math.random() * 2e9) : ED.ret_seed;
  ED.ret_params = RetentionPreview.resolveParams(scene, S.ret_random_params !== false || fresh ? RetentionPreview.randomize(scene, ED.ret_seed)
                                                                                         : ((S.ret_params || {})[scene] || {}));
}
const RET = { pv: null, key: "", canvas: document.createElement("canvas") };
function syncRet(t) {
  if (!ED.ret_scene || !RetentionPreview.scenes.length) return null;
  const botH = 1080 * frameH(ED) / 1080 - evenPx(frameH(ED) * clampN(ED.split_share, 0.3, 0.8));
  const w = 432, h = Math.round(w * botH / 1080), dur = ED.end - ED.start;
  const key = [ED.ret_scene, ED.ret_seed, JSON.stringify(ED.ret_params), w, h, dur.toFixed(2)].join("|");
  if (key !== RET.key || !RET.pv) {
    RET.key = key;
    try { RET.pv = new RetentionPreview(RET.canvas, ED.ret_scene, ED.ret_params, ED.ret_seed, { width: w, height: h, duration: dur }); }
    catch (e) { RET.pv = null; return null; }
  }
  const pv = RET.pv;
  t = Math.max(0, Math.min(dur - 0.01, t));
  if (pv.time > t + 0.05) pv.restart();
  for (let guard = 0; pv.time < t - 0.001 && guard < 2000; guard++) pv.advance(Math.min(0.1, t - pv.time));
  return RET.canvas;
}
function fillRetSelect(sel, withRandom) {
  sel.innerHTML = (withRandom ? `<option value="random">Случайная для каждого клипа</option>` : "") +
    RetentionPreview.scenes.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join("");
}
$("lkRetScene").onchange = () => { pickRet($("lkRetScene").value, true); dirty(); };
$("lkRetNew").onclick = () => { if (ED) { pickRet(ED.ret_scene, true); dirty(); } };
$("lkRetVol").addEventListener("input", (e) => { ED.ret_volume = +e.target.value; dirty(); });

// the gallery in the settings: every scene live on hover, click to choose
const GAL = { cards: [], built: false };
function buildRetGallery() {
  if (GAL.built || !RetentionPreview.scenes.length) return;
  GAL.built = true;
  fillRetSelect($("retSceneSel"), true); $("retSceneSel").value = S.ret_scene || "random";
  const g = $("retGallery");
  const rand = el("div", "ret-card rand", '<i class="ti ti-dice-5"></i>Случайная');
  rand.dataset.id = "random"; g.appendChild(rand);
  for (const sc of RetentionPreview.scenes) {
    const card = el("div", "ret-card", `<canvas></canvas><span>${esc(sc.name)}</span>`);
    card.dataset.id = sc.id; card.title = sc.description || "";
    g.appendChild(card);
    const cv = card.querySelector("canvas"), seed = 7 + GAL.cards.length;
    let pv = null;
    const make = () => { if (!pv) { pv = new RetentionPreview(cv, sc.id, RetentionPreview.randomize(sc.id, seed), seed, { width: 270, height: 240, duration: 12, reseed: true }); for (let i = 0; i < 30; i++) pv.advance(0.1); } };
    GAL.cards.push({ card, make: () => make(), play: () => { make(); pv.play(); }, stop: () => pv && pv.stop() });
    card.onmouseenter = () => GAL.cards.find((x) => x.card === card).play();
    card.onmouseleave = () => { if (card.dataset.id !== S.ret_scene) GAL.cards.find((x) => x.card === card).stop(); };
  }
  // the first frames appear one by one, not all at once
  GAL.cards.forEach((c, i) => setTimeout(() => c.make(), 60 * i));
  g.querySelectorAll(".ret-card").forEach((c) => c.onclick = async () => {
    S.ret_scene = c.dataset.id; $("retSceneSel").value = S.ret_scene;
    await api("save_settings", { ret_scene: S.ret_scene }); markRetGallery();
    toast(c.dataset.id === "random" ? "Каждый клип возьмёт свою залипалку" : "Залипалка: " + sceneName(c.dataset.id), "ti-check", 1500);
  });
  $("retSceneSel").addEventListener("change", () => setTimeout(markRetGallery, 0));
  markRetGallery();
}
function markRetGallery() {
  document.querySelectorAll("#retGallery .ret-card").forEach((c) => c.classList.toggle("on", c.dataset.id === (S.ret_scene || "random")));
  for (const c of GAL.cards) { if (c.card.dataset.id === S.ret_scene && $("page-settings").classList.contains("on")) c.play(); else c.stop(); }
}

$("lkZoom").addEventListener("input", (e) => { ED[ED.layout === "split" ? "split_zoom" : "game_zoom"] = +e.target.value; drawLook(); dirty(); });
$("lkCamW").addEventListener("input", (e) => { ED.cam_width = +e.target.value; dirty(); });
$("lkSplit").addEventListener("input", (e) => { ED.split_share = +e.target.value; drawLook(); dirty(); });
$("lkSplitX").addEventListener("input", (e) => { ED.split_x = +e.target.value; drawLook(); dirty(); });
$("lkSep").addEventListener("input", (e) => { ED.sep = +e.target.value; lookControls(); dirty(); });
document.querySelectorAll("#lkFormat .chip").forEach((b) => b.onclick = () => { ED.format = b.dataset.v; lookControls(); drawLook(); dirty(); });
document.querySelectorAll("#lkCamPos .chip").forEach((b) => b.onclick = () => { ED.cam_pos = b.dataset.v; lookControls(); dirty(); });
$("lkSepColor").innerHTML = ["#FFFFFF", "#FFE500", "#FF3B3B", "#39E6FF", "#5AFF40", "#000000"].map((c) =>
  `<button class="sw" data-c="${c}" style="--c:${c}" title="${c}"></button>`).join("");
document.querySelectorAll("#lkSepColor .sw").forEach((b) => b.onclick = () => { ED.sep_color = b.dataset.c; lookControls(); dirty(); });
$("lkSplitPick").onclick = async () => {
  const p = await api("pick_split_video", false);
  if (!p || !ED) return;
  ED.split_file = p; ED.split_offset = 0; ED.split_url = await api("split_url", p);
  $("pvSplit").src = ED.split_url; showSplitName(); dirty();
};
$("lkGameX").addEventListener("input", (e) => { ED.game_x = +e.target.value; dirty(); });
$("lkFaceX").addEventListener("input", (e) => { ED.face_x = +e.target.value; drawLook(); dirty(); });
const ED_LOOK = ["layout", "facecam", "face_x", "game_x", "cam_share", "game_zoom", "format", "cam_pos", "cam_width",
                 "sep", "sep_color", "split_share", "split_zoom", "split_x", "split_file", "ret_scene", "ret_seed",
                 "ret_params", "ret_volume"];
function lookChanges() {
  const o = {};
  for (const k of ED_LOOK) if (ED[k] !== null && ED[k] !== undefined) o[k] = ED[k];
  return o;
}
$("lookRemember").onclick = async () => {
  if (ED.dirty) await save();
  if (!ED) return;
  const r = await api("remember_look", ED.folder, ED.c.id, false);
  toast(r.channel ? "Кадр запомнен для канала " + r.channel : "У этого видео нет канала: кадр сохранён только в клипе", "ti-bookmark");
};
$("lookAll").onclick = async () => {
  if (!(await ask("Применить кадр ко всем клипам?", "Остальные клипы этой нарезки перемонтируются с такой же раскладкой и рамкой вебки.", "Применить"))) return;
  if (ED.dirty) await save();
  if (!ED) return;
  await api("remember_look", ED.folder, ED.c.id, true);
  toast("Остальные клипы перемонтируются по очереди", "ti-refresh");
  watchOthers(ED.folder);
};
async function watchOthers(folder) {
  for (let i = 0; i < 900; i++) {
    await new Promise((r) => setTimeout(r, 1500));
    if (!(await api("busy_edits", folder))) {
      if (curProject === folder) openProject(folder);
      toast("Все клипы перемонтированы"); return;
    }
  }
}

// subtitles
$("sbOn").addEventListener("change", () => { ED.subs.subtitles = $("sbOn").checked; dirty(); });
$("sbDefault").onclick = async () => {
  if (!ED) return;
  const ch = {};
  for (const k of SUBKEYS) if (k !== "subtitles") ch[k] = ED.subs[k];
  Object.assign(S, ch);
  await api("save_settings", ch);
  toast("Новые нарезки будут с этим стилем субтитров", "ti-star");
};
function chunksOf(words, max) {
  const out = []; let cur = [];
  for (const w of words) {
    if (cur.length) {
      const gap = w.s - cur[cur.length - 1].e;
      const chars = cur.reduce((n, x) => n + x.w.length + 1, 0) + w.w.length;
      if (cur.length >= max || chars > (max > 2 ? 22 : 16) || gap > 0.45 || /[.!?…]$/.test(cur[cur.length - 1].w)) { out.push(cur); cur = []; }
    }
    cur.push(w);
  }
  if (cur.length) out.push(cur);
  return out;
}
function renderLines() {
  const box = $("sbLines"); box.innerHTML = "";
  const inside = ED.words.filter((w) => w.e > ED.start && w.s < ED.end);
  const groups = chunksOf(inside, parseInt(ED.subs.sub_words) || 3);
  if (!groups.length) box.innerHTML = '<p class="note">В этом куске нет речи.</p>';
  for (const g of groups) {
    const row = el("div", "line");
    const rel = Math.max(0, g[0].s - ED.start);
    const tm = el("span", "tm", fmt(rel) + "." + Math.floor((rel % 1) * 10));
    tm.title = "Проиграть с этого места";
    tm.onclick = () => { $("edOut").currentTime = rel; $("edOut").play(); };
    const inp = el("input"); inp.type = "text"; inp.value = g.map((w) => w.w).join(" "); inp.spellcheck = false;
    inp.onchange = () => {
      const toks = inp.value.trim().split(/\s+/).filter(Boolean);
      const a = g[0].s, b = g[g.length - 1].e, step = (b - a) / Math.max(1, toks.length);
      const repl = toks.map((t, i) => ({ w: t, s: +(a + i * step).toFixed(3), e: +(a + (i + 1) * step).toFixed(3), p: 1 }));
      ED.words.splice(ED.words.indexOf(g[0]), g.length, ...repl);
      ED.wordsEdited = true; dirty();
      $("tlWords").dataset.for = ""; drawTimeline(); renderLines();
    };
    row.append(tm, inp); box.appendChild(row);
  }
}
function subChanges() {
  return { ...ED.subs, subtitles: $("sbOn").checked };
}

// save = re-render
async function save() {
  if (!ED) return;
  const ch = { start: +ED.start.toFixed(2), end: +ED.end.toFixed(2), title: $("edTitle").value.trim(), subs: subChanges(), ...lookChanges() };
  if (ED.wordsEdited) ch.words = ED.words;
  const r = await api("rerender", ED.folder, ED.c.id, ch);
  if (r.error) { showEdErr(r.error); return; }
  $("edOut").pause();
  $("edBusy").classList.remove("hidden"); $("edErr").classList.add("hidden"); $("edSave").disabled = true;
  const folder = ED.folder, id = ED.c.id;
  for (;;) {
    await new Promise((res) => setTimeout(res, 400));
    const st = await api("edit_state", folder, id);
    if (!st) break;
    $("edBusyText").textContent = st.queued ? "В очереди на монтаж…" : "Монтирую… " + Math.round(st.progress * 100) + "%";
    if (st.running || st.queued) continue;
    $("edBusy").classList.add("hidden"); $("edSave").disabled = false;
    if (st.error) { showEdErr(st.error); return; }
    if (ED && ED.c.id === id) {
      ED.c = st.clip; ED.words = JSON.parse(JSON.stringify(st.clip.words || [])); ED.wordsEdited = false;
      $("edOut").src = st.clip.url;
      $("tlWords").dataset.for = ""; drawTimeline(); renderLines(); dirty(false);
      pvMode("final"); $("edOut").play().catch(() => {});
    }
    if (curProject === folder) openProject(folder);
    toast("Клип перемонтирован");
    return;
  }
}
function showEdErr(t) { $("edErr").textContent = "Не получилось: " + t; $("edErr").classList.remove("hidden"); }
$("edSave").onclick = save;
$("edOpen").onclick = () => ED && api("open_path", ED.c.file);
$("edReveal").onclick = () => ED && api("reveal", ED.c.file);
$("edDelete").onclick = async () => {
  if (!ED || !(await ask("Удалить клип?", "Файл клипа и его исходный кусок будут удалены с диска.", "Удалить", true))) return;
  const folder = ED.folder, id = ED.c.id;
  await api("delete_clip", folder, id);
  ED.dirty = false; await closeEditor();
  if (curProject === folder) openProject(folder);
  document.querySelectorAll(`#liveGrid .clip[data-id="${id}"]`).forEach((x) => x.remove());
  toast("Клип удалён", "ti-trash");
};
