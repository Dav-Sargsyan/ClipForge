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
    case "vol": return v ? Math.round(v * 100) + "%" : "выкл";
    case "w": return v <= 0.05 ? "не важно" : v < 0.6 ? "слабо" : v < 1.3 ? "обычно" : v < 2.1 ? "сильно" : "очень сильно";
    case "music": return v <= -1.5 ? "избегать" : v < -0.3 ? "реже" : v < 0.3 ? "без разницы" : "чаще";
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
  if (name === "settings") fillSmart();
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
  RetentionPreview.load("retention/scenes.json").catch((e) => console.warn("scenes", e));
  setupWindow();
  fillSettings();
  loadPub();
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
  const ls = await api("live_state");
  if (ls) { showLive(ls); if (ls.running) { setMode("live"); pollLive(); } }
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
window.onFileDropped = (path) => { if (ED) return; $("src").value = path; onSrc(); showPage("new"); if (MODE !== "live") openSetup(); };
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
$("pickVideo").onclick = async () => { const p = await api("pick_video"); if (p) { $("src").value = p; onSrc(); openSetup(); } };
$("pickChat").onclick = async () => {
  const p = await api("pick_chat");
  if (!p) return;
  chatFile = p; $("chatName").textContent = p.split("\\").pop();
  $("pickChat").classList.add("has"); $("clearChat").classList.remove("hidden");
};
$("clearChat").onclick = () => { chatFile = ""; $("chatName").textContent = "Добавить файл чата"; $("pickChat").classList.remove("has"); $("clearChat").classList.add("hidden"); };

$("go").onclick = () => openSetup();
// a pasted link opens the setup window at once
$("src").addEventListener("paste", () => setTimeout(() => { if (kindOf($("src").value) && $("src").value.trim().length > 8) openSetup(); }, 30));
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
  QRUN = running; goLabel();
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
  drawMoments(p, folder);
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
  $("autoPub").classList.toggle("off", (S.auto_pub || "off") === "off");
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
  postFill(c);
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
  const opts = (sel) => `<option value="">Как обычно</option>` + PR.list.map((p) => `<option value="${esc(p.id)}" ${p.id === sel ? "selected" : ""}>${esc(p.name)}</option>`).join("");
  $("prChanList").innerHTML = chans.map(([key, c]) => `<div class="pr-chan"><span><i class="ti ${KIND_ICON[c.kind] || "ti-link"}"></i>${esc(c.name)}</span>
    <div class="select"><select data-ch="${esc(key)}">${opts(c.preset)}</select></div></div>`).join("");
  $("prChanList").querySelectorAll("select").forEach((s) => s.onchange = async () => {
    await loadPresets(await api("preset_bind", s.dataset.ch, s.value));
    toast(s.value ? "Канал будет нарезаться с этим пресетом" : "Канал нарезается как обычно", "ti-link");
  });
}
function fillPresetSelect() {
  const sel = $("suPreset"), cur = sel.value;
  sel.innerHTML = `<option value="">Как обычно</option>` + (SU.last ? `<option value="@last">Как в прошлый раз</option>` : "") +
    `<optgroup label="Пресеты">` + PR.list.map((p) => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("") + `</optgroup>`;
  sel.value = [...sel.options].some((o) => o.value === cur) ? cur : "";
}
function afterLook(r, text, icon) {
  S = r.settings; INIT.settings = S; fillSettings(); drawPresets();
  toast(text, icon, 6000, { label: "Отменить", fn: async () => {
    S = await api("preset_restore", r.before); INIT.settings = S; fillSettings(); drawPresets();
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
$("prImport").onclick = async () => {
  const r = await api("preset_import");
  if (!r) return;
  if (r.error) { toast(r.error, "ti-alert-triangle"); return; }
  await loadPresets(r); toast("Пресет добавлен", "ti-file-import");
};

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
  S = await api("reset_settings"); INIT.settings = S; fillSettings(); toast("Настройки сброшены");
};

// a sentence for the subtitle preview of the setup window, over and over along the piece
function sampleWords(len) {
  const text = "Ты видел, что сейчас было? Бля, это просто невероятно, я в шоке", out = [];
  for (let t = 0.3; t < len - 1;) {
    for (const w of text.split(" ")) {
      const d = 0.16 + w.length * 0.035;
      if (t + d > len - 0.3) break;
      out.push({ w, s: +t.toFixed(2), e: +(t + d).toFixed(2), p: 1 });
      t += d + (/[?.!]$/.test(w) ? 0.5 : 0.06);
    }
    t += 1.2;
  }
  return out;
}

// ---------- editor ----------
let ED = null, edDesigner = null;
const SUBKEYS = ["subtitles", "sub_style", ...SUB_KEYS.map((k) => "sub_" + k)];

document.querySelectorAll("#edTabs button").forEach((b) => b.onclick = () => {
  document.querySelectorAll("#edTabs button").forEach((x) => x.classList.toggle("on", x === b));
  document.querySelectorAll(".et").forEach((x) => x.classList.toggle("on", x.id === "et-" + b.dataset.et));
  if (b.dataset.et === "look" && ED) { loadFrame(); buildRetGallery(); }
  if (b.dataset.et === "layers" && ED) { if (PV.mode !== "live") pvMode("live"); ovList(); ovForm(); }
  if (b.dataset.et === "sound" && ED) markSound();
  markRetGallery();
  if (b.dataset.et !== "cut") $("edSrc").pause();
});
function dirty(v = true) {
  if (!ED) return;
  if (ED.setup) { pvRefresh(); return; }   // nothing to save: the run takes it all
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
  OV.sel = -1;
  ED = { folder, c, start: c.start, end: c.end, layout: c.layout || "blur",
         facecam: c.facecam ? { ...c.facecam } : null, face_x: c.face_x ?? 0.5, game_x: c.game_x ?? 0.5,
         cam_share: c.cam_share ?? S.cam_share, game_zoom: c.game_zoom ?? 1, subs,
         format: L.format || "9:16", cam_pos: L.cam_pos || "top", cam_width: +(L.cam_width ?? 1),
         sep: +(L.sep || 0), sep_color: L.sep_color || "#FFFFFF", split_share: +(L.split_share ?? 0.6),
         split_zoom: +(L.split_zoom ?? 1), split_x: +(L.split_x ?? 0.5), split_file: c.split_file || null,
         split_url: L.split_url || "", split_offset: +(c.split_offset || 0),
         ret_scene: c.ret_scene || null, ret_seed: c.ret_seed || null, ret_params: c.ret_params || null,
         ret_volume: +(L.ret_volume ?? 0), overlays: JSON.parse(JSON.stringify(L.overlays || [])),
         words: JSON.parse(JSON.stringify(c.words || [])), wordsEdited: false, frameFor: null, dirty: false };
  edMode(false);
  ED.loudness = L.loudness || "normal";
  $("edTitle").value = c.title || "";
  $("edOut").src = c.url; $("edSrc").src = c.seg_url;
  $("edErr").classList.add("hidden"); $("edBusy").classList.add("hidden"); $("edSave").disabled = false;
  document.querySelector('#edTabs button[data-et="cut"]').click();
  lookInputs();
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
// the look's sliders and the split background from ED (the editor and the setup window)
function lookInputs() {
  for (const [k, v] of [["lkCam", ED.cam_share], ["lkGameX", ED.game_x], ["lkFaceX", ED.face_x], ["lkCamW", ED.cam_width], ["lkRetVol", ED.ret_volume],
                        ["lkSplit", ED.split_share], ["lkSplitX", ED.split_x], ["lkSep", ED.sep]]) { $(k).value = v; paintRange($(k)); }
  $("pvSplit").src = ED.split_url || "";
  if (!ED.split_url) $("pvSplit").removeAttribute("src");
  showSplitName();
  setLayout(ED.layout);
}
function edMode(setup) {
  $("editor").classList.toggle("setup", setup);
  $("editor").classList.toggle("live", setup && SU.mode === "live");
  $("edSave").innerHTML = setup ? (SU.mode === "live" ? '<i class="ti ti-broadcast"></i>Начать эфир' : (QRUN ? '<i class="ti ti-playlist-add"></i>В очередь' : '<i class="ti ti-scissors"></i>Нарезать'))
                                : '<i class="ti ti-refresh"></i>Перемонтировать';
  $("sbOnLabel").textContent = setup ? "Субтитры в клипах" : "Субтитры в этом клипе";
  $("edBusy").classList.toggle("soft", setup);
}
async function closeEditor() {
  if (ED && ED.dirty && !(await ask("Выйти без перемонтажа?", "Изменения этого клипа не сохранятся.", "Выйти"))) return false;
  if (ED && ED.setup) setupClosed();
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
  $("pvOv").classList.toggle("hidden", !live);
  (live ? $("edOut") : $("pvSrc")).pause();
  $("edPhone").classList.remove("playing");
  if (live) pvRefresh(); else pvTime();
}
document.querySelectorAll("#pvMode button").forEach((b) => b.onclick = () => ED && pvMode(b.dataset.m));
// what the preview draws: «Сама» (setup window only) shows what the channel remembered or the piece showed
function autoLook() {
  const ch = SU.st && SU.st.channel && SU.st.channel.look;
  if (ch && ch.layout) return { face_x: 0.5, ...ch };
  const a = SU.st && SU.st.auto;
  return a && a.layout ? a : { layout: "blur", facecam: null, face_x: 0.5 };
}
const effLayout = () => ED.layout === "auto" ? autoLook().layout : ED.layout;
function drawnLook() {
  const o = lookChanges();
  if (ED.layout === "auto") { const a = autoLook(); o.layout = a.layout; o.facecam = a.facecam; o.face_x = a.face_x ?? 0.5; }
  return o;
}
// a change of the frame by hand turns «Сама» into what it showed
function adoptAuto() {
  if (ED.layout !== "auto") return;
  const a = autoLook();
  ED.facecam = a.facecam ? { ...a.facecam } : ED.facecam; ED.face_x = a.face_x ?? ED.face_x;
  setLayout(a.layout);
}
function pvRefresh() {
  if (!ED) return;
  PV.sub.setLook(lookOf(ED.subs), drawnLook());
  PV.sub.setWords(ED.words, ED.start, ED.end);
  $("pvSubs").classList.toggle("hidden", PV.mode !== "live" || !$("sbOn").checked);
  $("pvOv").classList.toggle("hidden", PV.mode !== "live");
  ovRender();
  pvDraw();
}
function pvDraw() {
  if (!ED || PV.mode !== "live") return;
  const v = $("pvSrc");
  const t = v.currentTime + ED.c.seg_start - ED.start;
  const lay = effLayout();
  if (lay === "split") syncSplit(t, !v.paused);
  const bg = lay === "retention" ? syncRet(t) : $("pvSplit");
  drawLayout($("pvCanvas"), v, lay, drawnLook(), bg);
  PV.sub.draw(t);
  ovTimes(t);
  bleepPreview(v, t);
  pvTime();
}
// «запикать мат»: the preview goes quiet on the swear words (the beep itself is in the made clip)
function bleepPreview(v, t) {
  const mode = lookOf(ED.subs || {}).bleep;
  if (!mode || mode === "off") { if (v.dataset.bleeped) { v.muted = false; delete v.dataset.bleeped; } return; }
  const abs = t + ED.start;
  const on = ED.words.some((w) => abs >= w.s - 0.04 && abs <= w.e + 0.04 && SWEAR.test(String(w.w).toLowerCase()));
  if (on !== !!v.dataset.bleeped) { v.muted = on; if (on) v.dataset.bleeped = 1; else delete v.dataset.bleeped; }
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
$("pvSrc").addEventListener("pause", () => {
  $("edPhone").classList.remove("playing"); $("pvSplit").pause();
  if (PV.raf) { cancelAnimationFrame(PV.raf); PV.raf = 0; }
  pvDraw();
});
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
  if (l === "facecam" && !ED.facecam) ED.facecam = ED.setup && autoLook().facecam ? { ...autoLook().facecam } : { x: 0, y: 0, w: 0.25, h: 0.25 };
  const found = { facecam: "вебка + игра", blur: "вебки нет, кадр на размытом фоне", crop: "обрезка по лицу" }[autoLook().layout] || autoLook().layout;
  $("lookHint").textContent = {
    auto: SU.st && SU.st.channel && SU.st.channel.look && SU.st.channel.look.layout
      ? "Возьму кадр, который запомнен для канала " + SU.st.channel.name + ": " + found + ". Потяни рамку, чтобы поправить."
      : "Программа сама найдёт вебку по кадрам всего видео. В этом куске: " + found + ". Потяни рамку, чтобы задать вручную.",
    facecam: "Обведи вебку рамкой: тяни рамку за середину, размер — за кружок в углу. Можно нарисовать заново мышкой.",
    blur: "Весь кадр по центру, сверху и снизу его размытая копия.",
    crop: "В клип попадает выделенная полоса. Двигай её ползунком «Сдвиг обрезки».",
    full: "Весь кадр по центру, сверху и снизу чёрные поля.",
    split: "Стрим сверху, снизу фоновое видео (паркур, мыло, игра). Если выбрать папку, каждый клип возьмёт своё видео.",
    retention: "Стрим сверху, снизу залипалка: физика с неоновым свечением, к концу клипа доходит до развязки. Сцену и звук выбирай ниже.",
  }[l];
  lookControls();
  drawLook();
}
// which controls the layout has, and their state
function lookControls() {
  const l = effLayout(), seams = l === "facecam" || l === "split" || l === "retention";
  document.querySelectorAll(".only-facecam").forEach((x) => x.classList.toggle("hidden", l !== "facecam"));
  document.querySelectorAll(".only-crop").forEach((x) => x.classList.toggle("hidden", l !== "crop"));
  const sl = isSplitLike(l);
  document.querySelectorAll(".only-split").forEach((x) => x.classList.toggle("hidden", !sl));
  document.querySelectorAll(".only-splitvid").forEach((x) => x.classList.toggle("hidden", l !== "split"));
  document.querySelectorAll(".only-ret").forEach((x) => x.classList.toggle("hidden", l !== "retention"));
  document.querySelectorAll(".only-seams").forEach((x) => x.classList.toggle("hidden", !seams));
  if (l === "retention") { if (!ED.ret_scene) pickRet(ED.setup ? SU.retChoice : S.ret_scene); markRetGallery(); }
  if (ED.setup) $("lkRetRand").checked = SU.v.ret_random_params !== false;
  $("lkSepColorRow").classList.toggle("hidden", !seams || !ED.sep);
  $("lkZoom").value = isSplitLike(l) ? ED.split_zoom : ED.game_zoom; paintRange($("lkZoom"));
  document.querySelectorAll("#lkFormat .chip").forEach((b) => b.classList.toggle("on", b.dataset.v === ED.format));
  document.querySelectorAll("#lkCamPos .chip").forEach((b) => b.classList.toggle("on", b.dataset.v === ED.cam_pos));
  document.querySelectorAll("#lkSepColor .sw").forEach((b) => b.classList.toggle("on", b.dataset.c === ED.sep_color));
  $("edPhone").style.aspectRatio = "1080 / " + frameH(ED);
}
function showSplitName() {
  const f = ED.setup ? SU.v.split_video || "" : ED.split_file || "";
  $("lkSplitName").textContent = f ? f.split(/[\\/]/).pop() + (ED.setup && !/\.\w{2,4}$/.test(f) ? " (папка: каждому клипу своё)" : "")
                                   : (ED.split_url ? "Из настроек" : "Фон не выбран — выбери видео или папку");
}
// the frame the look is marked on: any moment of the downloaded piece (the middle of the clip at first)
function frameLen() { return Math.max(1, (ED.c.seg_end ?? ED.end) - ED.c.seg_start); }
async function loadFrame(force) {
  if (ED.frameFor === ED.c.id && !force) return;
  if (ED.frameFor !== ED.c.id) ED.frameAt = (ED.start + ED.end) / 2 - ED.c.seg_start;
  ED.frameFor = ED.c.id;
  ED.frameAt = Math.min(frameLen() - 0.1, Math.max(0, ED.frameAt));
  const r = $("frAt"); r.max = frameLen().toFixed(1); r.value = ED.frameAt; paintRange(r);
  $("frTime").textContent = fmt(ED.frameAt + ED.c.seg_start - ED.start);
  const id = ED.c.id, at = ED.frameAt, url = ED.setup ? await api("setup_frame", at) : await api("source_frame", ED.folder, id, at);
  if (!url) { $("frameImg").removeAttribute("src"); return; }
  if (!ED || ED.c.id !== id || ED.frameAt !== at) return;   // a newer request is on its way
  $("frameImg").src = url + (url.includes("?") ? "&" : "?") + "k=" + Date.now();
  drawLook();
}
let frameTimer = 0;
function frameTo(at) {
  ED.frameAt = at;
  $("frTime").textContent = fmt(Math.max(0, at + ED.c.seg_start - ED.start));
  clearTimeout(frameTimer); frameTimer = setTimeout(() => loadFrame(true), 180);
}
$("frAt").addEventListener("input", (e) => { paintRange(e.target); frameTo(+e.target.value); });
$("frPrev").onclick = () => frameTo(Math.max(0, ED.frameAt - 1));
$("frNext").onclick = () => frameTo(Math.min(frameLen() - 0.1, ED.frameAt + 1));
$("frFromPlayer").onclick = () => frameTo($("pvSrc").currentTime);
const isSplitLike = (l) => l === "split" || l === "retention";
function drawLook() {
  const r = $("camRect"), cr = $("cropRect"), lay = effLayout(), dl = drawnLook();
  r.classList.toggle("hidden", lay !== "facecam");
  cr.classList.toggle("hidden", lay !== "crop");
  if (lay === "facecam" && dl.facecam) {
    const f = dl.facecam;
    Object.assign(r.style, { left: f.x * 100 + "%", top: f.y * 100 + "%", width: f.w * 100 + "%", height: f.h * 100 + "%" });
  }
  cr.classList.toggle("hidden", lay !== "crop" && !isSplitLike(lay));
  if (lay === "crop" || isSplitLike(lay)) {
    // the part of the source that goes into the clip (compose: crop / _game_crop of the split's top)
    const img = $("frameImg"), W = img.naturalWidth || 1920, H = img.naturalHeight || 1080, OH = frameH(ED);
    const split = isSplitLike(lay);
    const bandH = split ? evenPx(OH * clampN(ED.split_share, 0.3, 0.8)) : OH;
    const z = split ? ED.split_zoom : ED.game_zoom, xc = split ? ED.split_x : dl.face_x;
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
    e.stopPropagation(); e.preventDefault(); adoptAuto();
    const [x0, y0] = pos(e), f0 = { ...ED.facecam };
    track((ev) => { const [x, y] = pos(ev); ED.facecam.x = Math.min(1 - f0.w, Math.max(0, f0.x + x - x0)); ED.facecam.y = Math.min(1 - f0.h, Math.max(0, f0.y + y - y0)); drawLook(); });
  });
  grip.addEventListener("mousedown", (e) => {
    e.stopPropagation(); e.preventDefault(); adoptAuto();
    track((ev) => { const [x, y] = pos(ev); ED.facecam.w = Math.max(0.04, x - ED.facecam.x); ED.facecam.h = Math.max(0.04, y - ED.facecam.y); drawLook(); });
  });
  // the crop band: drag it sideways, the wheel zooms
  const crop = $("cropRect");
  crop.addEventListener("mousedown", (e) => {
    e.stopPropagation(); e.preventDefault(); adoptAuto();
    const key = isSplitLike(ED.layout) ? "split_x" : "face_x", [x0] = pos(e), v0 = ED[key];
    track((ev) => {
      const [x] = pos(ev);
      ED[key] = Math.round(Math.min(1, Math.max(0, v0 + x - x0)) * 100) / 100;
      const s = $(key === "split_x" ? "lkSplitX" : "lkFaceX"); s.value = ED[key]; paintRange(s);
      drawLook();
    });
  });
  wrap.addEventListener("wheel", (e) => {
    if (!ED || (effLayout() !== "crop" && !isSplitLike(effLayout()))) return;
    e.preventDefault(); adoptAuto();
    const key = isSplitLike(ED.layout) ? "split_zoom" : "game_zoom";
    ED[key] = Math.round(Math.min(2, Math.max(1, (ED[key] || 1) - Math.sign(e.deltaY) * 0.05)) * 100) / 100;
    $("lkZoom").value = ED[key]; paintRange($("lkZoom"));
    drawLook(); dirty();
  }, { passive: false });
  wrap.addEventListener("mousedown", (e) => {
    if (!ED || effLayout() !== "facecam") return;
    e.preventDefault(); adoptAuto();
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
  const R = ED.setup ? SU.v : S;
  ED.ret_params = RetentionPreview.resolveParams(scene, R.ret_random_params !== false || fresh ? RetentionPreview.randomize(scene, ED.ret_seed)
                                                                                         : ((R.ret_params || {})[scene] || {}));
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
$("lkRetNew").onclick = () => { if (ED) { pickRet(ED.ret_scene, true); dirty(); } };
$("lkRetRand").addEventListener("change", (e) => { if (ED && ED.setup) SU.v.ret_random_params = e.target.checked; });
$("lkRetVol").addEventListener("input", (e) => { ED.ret_volume = +e.target.value; dirty(); });

// the gallery of the look tab: every scene live on hover, click to choose
const GAL = { cards: [], built: false };
function buildRetGallery() {
  if (GAL.built || !RetentionPreview.scenes.length) return;
  GAL.built = true;
  const g = $("retGallery");
  const rand = el("div", "ret-card rand only-setup", '<i class="ti ti-dice-5"></i>Случайная');
  rand.dataset.id = "random"; rand.title = "Каждый клип возьмёт свою залипалку"; g.appendChild(rand);
  for (const sc of RetentionPreview.scenes) {
    const card = el("div", "ret-card", `<canvas></canvas><span>${esc(sc.name)}</span>`);
    card.dataset.id = sc.id; card.title = sc.description || "";
    g.appendChild(card);
    const cv = card.querySelector("canvas"), seed = 7 + GAL.cards.length;
    let pv = null;
    const make = () => { if (!pv) { pv = new RetentionPreview(cv, sc.id, RetentionPreview.randomize(sc.id, seed), seed, { width: 270, height: 240, duration: 12, reseed: true }); for (let i = 0; i < 30; i++) pv.advance(0.1); } };
    const c = { card, make, play: () => { make(); pv.play(); }, stop: () => pv && pv.stop() };
    GAL.cards.push(c);
    card.onmouseenter = c.play;
    card.onmouseleave = () => { if (card.dataset.id !== retChosen()) c.stop(); };
  }
  GAL.cards.forEach((c, i) => setTimeout(() => c.make(), 60 * i));   // the first frames one by one
  g.querySelectorAll(".ret-card").forEach((c) => c.onclick = () => chooseRet(c.dataset.id));
  markRetGallery();
}
const retChosen = () => !ED ? "" : ED.setup ? SU.retChoice : ED.ret_scene;
function chooseRet(id) {
  if (!ED) return;
  if (ED.setup) { SU.retChoice = id; pickRet(id === "random" ? "" : id, true); }
  else pickRet(id, true);
  markRetGallery(); dirty();
}
function markRetGallery() {
  const cur = retChosen(), vis = !!ED && $("et-look").classList.contains("on") && effLayout() === "retention";
  document.querySelectorAll("#retGallery .ret-card").forEach((c) => c.classList.toggle("on", c.dataset.id === cur));
  for (const c of GAL.cards) { if (vis && c.card.dataset.id === cur) c.play(); else c.stop(); }
}

$("lkZoom").addEventListener("input", (e) => { ED[isSplitLike(ED.layout) ? "split_zoom" : "game_zoom"] = +e.target.value; drawLook(); dirty(); });
$("lkCamW").addEventListener("input", (e) => { ED.cam_width = +e.target.value; dirty(); });
$("lkSplit").addEventListener("input", (e) => { ED.split_share = +e.target.value; drawLook(); dirty(); });
$("lkSplitX").addEventListener("input", (e) => { ED.split_x = +e.target.value; drawLook(); dirty(); });
$("lkSep").addEventListener("input", (e) => { ED.sep = +e.target.value; lookControls(); dirty(); });
document.querySelectorAll("#lkFormat .chip").forEach((b) => b.onclick = () => { ED.format = b.dataset.v; lookControls(); drawLook(); dirty(); });
document.querySelectorAll("#lkCamPos .chip").forEach((b) => b.onclick = () => { ED.cam_pos = b.dataset.v; lookControls(); dirty(); });
$("lkSepColor").innerHTML = ["#FFFFFF", "#FFE500", "#FF3B3B", "#39E6FF", "#5AFF40", "#000000"].map((c) =>
  `<button class="sw" data-c="${c}" style="--c:${c}" title="${c}"></button>`).join("");
document.querySelectorAll("#lkSepColor .sw").forEach((b) => b.onclick = () => { ED.sep_color = b.dataset.c; lookControls(); dirty(); });
async function pickSplit(folder) {
  const p = await api("pick_split_video", folder);
  if (!p || !ED) return;
  if (ED.setup) SU.v.split_video = p; else { ED.split_file = p; ED.split_offset = 0; }
  ED.split_url = await api("split_url", p);
  $("pvSplit").src = ED.split_url; showSplitName(); dirty();
}
$("lkSplitPick").onclick = () => pickSplit(false);
$("lkSplitDir").onclick = () => pickSplit(true);
$("lkGameX").addEventListener("input", (e) => { ED.game_x = +e.target.value; dirty(); });
$("lkFaceX").addEventListener("input", (e) => { ED.face_x = +e.target.value; drawLook(); dirty(); });
const ED_LOOK = ["layout", "facecam", "face_x", "game_x", "cam_share", "game_zoom", "format", "cam_pos", "cam_width",
                 "sep", "sep_color", "split_share", "split_zoom", "split_x", "split_file", "ret_scene", "ret_seed",
                 "ret_params", "ret_volume", "overlays", "loudness"];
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
$("edSave").onclick = () => ED && (ED.setup ? setupGo() : save());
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

// ---------- text and pictures over the clip (core/overlays.py): drawn over the live preview, draggable
const OV = { sel: -1, urls: {}, keyed: {} };
const OV_KEY_NAMES = { off: "Без хромакея", auto: "Авто (цвет по углам)", green: "Зелёный фон", blue: "Синий фон",
                       black: "Чёрный фон", white: "Белый фон", custom: "Свой цвет" };
const OV_KEY_RGB = { green: [0, 255, 0], blue: [0, 0, 255], black: [0, 0, 0], white: [255, 255, 255] };
const OV_ANIMS = { none: "Сразу", fade: "Плавно", pop: "Выпадает сверху" };
const OV_FONTS = ["RussoOne-Regular.ttf", "MontserratBlack.ttf", "RubikBlack.ttf", "Lobster-Regular.ttf", "PressStart2P-Regular.ttf"];
const OV_TEXT = { type: "text", x: 0.5, y: 0.15, rot: 0, opacity: 1, start: 0, end: 0, anim: "none", text: "Текст",
                  font: OV_FONTS[0], size: 72, color: "#FFFFFF", outline: "#000000", outline_w: 6, box: false, box_color: "#000000" };
const OV_IMAGE = { type: "image", x: 0.5, y: 0.5, rot: 0, opacity: 1, start: 0, end: 0, anim: "none", file: "", w: 0.5,
                   key: "off", key_color: "#00FF00", similarity: 0.25, blend: 0.08 };
const ovIsVideo = (p) => /\.(mp4|webm|mov|mkv|m4v)$/i.test(p || "");
const ovIsMotion = (p) => /\.(gif|mp4|webm|mov|mkv|m4v)$/i.test(p || "");
const ovName = (o) => o.type === "text" ? (o.text || "").split("\n")[0] : (o.file || "").split(/[\\/]/).pop();
function ovFont(file) {
  const f = (INIT.fonts || []).find((x) => x.file && x.file.replace(/\\/g, "/").endsWith("/" + file));
  return f ? { family: (FONT_INFO[f.name] || {}).family || f.name, name: f.name } : { family: "sans-serif", name: file };
}
const rgbOf = (h) => { h = (h || "#000000").replace("#", ""); return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) || 0); };
async function ovUrl(path) {
  if (!OV.urls[path]) OV.urls[path] = await api("overlay_url", path);
  return OV.urls[path];
}
// the chroma key the way ffmpeg does it: chromakey compares colour (U, V), colorkey (black, white) compares RGB
async function ovKeyed(o) {
  const url = await ovUrl(o.file);
  if (o.key === "off" || ovIsMotion(o.file) || !url) return url;
  const id = [o.file, o.key, o.key_color, o.similarity, o.blend].join("|");
  if (OV.keyed[id]) return OV.keyed[id];
  const img = new Image(); img.crossOrigin = "anonymous"; img.src = url;
  try { await img.decode(); } catch (e) { return url; }
  const k = Math.min(1, 1200 / Math.max(img.naturalWidth, img.naturalHeight));
  const c = document.createElement("canvas"); c.width = Math.round(img.naturalWidth * k); c.height = Math.round(img.naturalHeight * k);
  const x = c.getContext("2d"); x.drawImage(img, 0, 0, c.width, c.height);
  const im = x.getImageData(0, 0, c.width, c.height), d = im.data;
  let kc = o.key === "custom" ? rgbOf(o.key_color) : OV_KEY_RGB[o.key];
  if (o.key === "auto") {   // the corners (as core/overlays.auto_key): one plain colour, or a photo → nothing cut
    const n = Math.max(1, Math.floor(Math.min(c.width, c.height) / 20)), corners = [];
    for (const [x0, y0] of [[0, 0], [c.width - n, 0], [0, c.height - n], [c.width - n, c.height - n]]) {
      const px = [];
      for (let yy = y0; yy < y0 + n; yy++) for (let xx = x0; xx < x0 + n; xx++) { const j = (yy * c.width + xx) * 4; px.push([d[j], d[j + 1], d[j + 2]]); }
      corners.push(px);
    }
    const med = (rows) => [0, 1, 2].map((q) => { const a = rows.map((r) => r[q]).sort((p, z) => p - z); return a.length % 2 ? a[a.length >> 1] : (a[a.length / 2 - 1] + a[a.length / 2]) / 2; });
    const all = corners.flat();
    kc = med(all);
    const spread = med(all.map((p) => p.map((v, q) => Math.abs(v - kc[q])))).reduce((s, v) => s + v, 0) / 3;
    const apart = corners.map(med).reduce((s, m) => s + m.reduce((z, v, q) => z + Math.abs(v - kc[q]), 0) / 3, 0) / 4;
    if (spread > 18 || apart > 30) return (OV.keyed[id] = url);   // corners differ: a photo, keep it whole
  }
  const rgbKey = o.key === "black" || o.key === "white" || (kc && Math.max(...kc) - Math.min(...kc) <= 60 && o.key !== "green" && o.key !== "blue");
  const uv = (r, g, b) => [-0.169 * r - 0.331 * g + 0.5 * b + 128, 0.5 * r - 0.419 * g - 0.081 * b + 128];
  const [ku, kv] = uv(...kc), sim = +o.similarity, bl = +o.blend, blueKey = kc[2] > kc[1];
  for (let j = 0; j < d.length; j += 4) {
    const r = d[j], g = d[j + 1], b = d[j + 2];
    let diff;
    if (rgbKey) diff = Math.sqrt(((r - kc[0]) ** 2 + (g - kc[1]) ** 2 + (b - kc[2]) ** 2) / (255 * 255 * 3));
    else { const [u, v] = uv(r, g, b); diff = Math.sqrt(((u - ku) ** 2 + (v - kv) ** 2) / (255 * 255 * 2)); }
    const a = bl > 0.0001 ? Math.min(1, Math.max(0, (diff - sim) / bl)) : (diff > sim ? 1 : 0);
    d[j + 3] = d[j + 3] * a;
    if (!rgbKey) {   // despill: the key colour's tint leaves the edges
      if (blueKey) { const m = Math.max(r, g); if (b > m) d[j + 2] = b - (b - m) * 0.6; }
      else { const m = Math.max(r, b); if (g > m) d[j + 1] = g - (g - m) * 0.6; }
    }
  }
  x.putImageData(im, 0, 0);
  return (OV.keyed[id] = c.toDataURL("image/png"));
}
function ovRender() {
  const lay = $("pvOv");
  lay.innerHTML = "";
  if (!ED) return;
  const k = $("edPhone").clientWidth / 1080;
  ED.overlays.forEach((o, i) => {
    const d = el("div", "ov-item" + (i === OV.sel ? " sel" : ""));
    d.dataset.i = i;
    Object.assign(d.style, { left: o.x * 100 + "%", top: o.y * 100 + "%", opacity: o.opacity ?? 1,
                             transform: `translate(-50%, -50%) rotate(${+o.rot || 0}deg)` });
    if (o.type === "text") {
      d.textContent = o.text;
      const ow = +o.outline_w || 0;
      Object.assign(d.style, { fontFamily: `'${ovFont(o.font).family}'`, fontSize: o.size * k + "px", color: o.color,
        webkitTextStroke: ow ? `${ow * 2 * k}px ${o.outline}` : "", paintOrder: "stroke fill",
        background: o.box ? o.box_color + "E6" : "", padding: o.box ? `${o.size * 0.35 * k}px` : `${(ow + 2) * k}px`,
        borderRadius: o.box ? o.size * 0.25 * k + "px" : "" });
    } else {
      d.style.width = o.w * 100 + "%";
      const m = ovIsVideo(o.file) ? el("video") : el("img");
      if (m.tagName === "VIDEO") { m.muted = true; m.loop = true; m.autoplay = true; m.playsInline = true; }
      ovKeyed(o).then((u) => { m.src = u; });
      d.appendChild(m);
    }
    lay.appendChild(d);
  });
  ovTimes();
}
function ovTimes(t) {
  if (!ED) return;
  if (t === undefined) t = $("pvSrc").currentTime + ED.c.seg_start - ED.start;
  $("pvOv").querySelectorAll(".ov-item").forEach((d) => {
    const o = ED.overlays[+d.dataset.i];
    d.style.visibility = !o || t < (+o.start || 0) - 0.01 || (+o.end > +o.start && t > +o.end) ? "hidden" : "";
  });
}
function ovList() {
  if (!ED) return;
  $("ovList").innerHTML = ED.overlays.map((o, i) => `<div class="ov-row${i === OV.sel ? " on" : ""}" data-i="${i}">
    <i class="ti ${o.type === "text" ? "ti-typography" : "ti-photo"}"></i><span>${esc(ovName(o)) || "—"}</span>
    <button class="icon-btn" data-act="up" title="Поверх остальных"><i class="ti ti-arrow-bar-to-up"></i></button>
    <button class="icon-btn danger" data-act="del" title="Убрать"><i class="ti ti-trash"></i></button></div>`).join("")
    || `<p class="note">Пока ничего: добавь надпись или картинку (логотип, баннер, мем). У картинки на зелёном или чёрном фоне фон вырезается хромакеем.</p>`;
}
function ovSelect(i) {
  OV.sel = i;
  ovList(); ovForm();
  $("pvOv").querySelectorAll(".ov-item").forEach((d) => d.classList.toggle("sel", +d.dataset.i === i));
}
function ovChanged(rebuild = true) {
  if (rebuild) ovRender();
  ovList(); dirty();
}
function ovForm() {
  const box = $("ovEdit"), o = ED && ED.overlays[OV.sel];
  box.classList.toggle("hidden", !o);
  if (!o) { box.innerHTML = ""; return; }
  const range = (k, label, min, max, step, fmt = "") => `<label><span>${label}</span><div class="slider"><input data-k="${k}" type="range" min="${min}" max="${max}" step="${step}" ${fmt ? `data-fmt="${fmt}"` : ""}><output></output></div></label>`;
  const color = (k, label) => `<label><span>${label}</span><input data-k="${k}" type="color"></label>`;
  const select = (k, label, opts) => `<label><span>${label}</span><div class="select"><select data-k="${k}">${Object.entries(opts).map(([v, n]) => `<option value="${esc(v)}">${esc(n)}</option>`).join("")}</select></div></label>`;
  const num = (k, label) => `<label><span>${label}</span><input data-k="${k}" type="number" min="0" step="0.1"></label>`;
  let h = "";
  if (o.type === "text") {
    h += `<div class="wide"><textarea data-k="text" spellcheck="false" placeholder="Текст"></textarea></div>`;
    h += select("font", "Шрифт", Object.fromEntries(OV_FONTS.map((f) => [f, ovFont(f).name])));
    h += range("size", "Размер", 16, 240, 1);
    h += color("color", "Цвет");
    h += color("outline", "Цвет обводки");
    h += range("outline_w", "Обводка", 0, 20, 1, "px");
    h += `<label><span>Плашка</span><span class="switch"><input data-k="box" type="checkbox"><span></span></span></label>`;
    if (o.box) h += color("box_color", "Цвет плашки");
  } else {
    h += `<div class="wide split-src"><i class="ti ti-photo"></i><span>${esc(ovName(o))}</span><button class="btn quiet sm" data-act="file">Заменить</button></div>`;
    h += range("w", "Ширина", 0.05, 1.5, 0.01, "pct");
    h += select("key", "Хромакей", OV_KEY_NAMES);
    if (o.key === "custom") h += color("key_color", "Цвет фона");
    if (o.key !== "off") { h += range("similarity", "Сила вырезания", 0.01, 0.6, 0.01, "pct"); h += range("blend", "Мягкость края", 0, 0.5, 0.01, "pct"); }
    if (o.key !== "off" && ovIsMotion(o.file)) h += `<p class="note wide">У GIF и видео фон в превью не вырезается — увидишь после монтажа.</p>`;
  }
  h += range("opacity", "Прозрачность", 0.05, 1, 0.05, "pct");
  h += range("rot", "Поворот", -180, 180, 1);
  h += select("anim", "Появление", OV_ANIMS);
  h += num("start", "С секунды");
  h += num("end", "До секунды (0 = до конца)");
  box.innerHTML = h;
  box.querySelectorAll("[data-k]").forEach((inp) => {
    const k = inp.dataset.k;
    if (inp.type === "checkbox") inp.checked = !!o[k];
    else inp.value = k === "rot" && o.rot > 180 ? o.rot - 360 : o[k];
    if (inp.type === "range") paintRange(inp);
    const ev = inp.tagName === "SELECT" || inp.type === "checkbox" ? "change" : "input";
    inp.addEventListener(ev, () => {
      o[k] = inp.type === "checkbox" ? inp.checked : (inp.type === "range" || inp.type === "number") ? +inp.value : inp.value;
      if (k === "key" || k === "box") ovForm();
      ovChanged();
    });
  });
  const f = box.querySelector('[data-act="file"]');
  if (f) f.onclick = async () => { const r = await api("pick_overlay_file"); if (r) { OV.urls[r.path] = r.url; o.file = r.path; ovForm(); ovChanged(); } };
}
$("ovList").addEventListener("click", (e) => {
  const row = e.target.closest(".ov-row");
  if (!row) return;
  const i = +row.dataset.i, act = e.target.closest("[data-act]")?.dataset.act;
  if (act === "del") { ED.overlays.splice(i, 1); OV.sel = -1; ovForm(); ovChanged(); return; }
  if (act === "up") { const [o] = ED.overlays.splice(i, 1); ED.overlays.push(o); ovSelect(ED.overlays.length - 1); ovChanged(); return; }
  ovSelect(i);
});
function ovAdd(o) {
  ED.overlays.push({ ...o, id: "o" + Date.now().toString(36) });
  if (PV.mode !== "live") pvMode("live");
  ovChanged(); ovSelect(ED.overlays.length - 1);
}
$("ovAddText").onclick = () => ED && ovAdd({ ...OV_TEXT, start: 0 });
$("ovAddImage").onclick = async () => {
  if (!ED) return;
  const r = await api("pick_overlay_file");
  if (!r) return;
  OV.urls[r.path] = r.url;
  ovAdd({ ...OV_IMAGE, file: r.path, key: /\.(jpe?g|bmp)$/i.test(r.path) ? "auto" : "off" });
};
$("ovAll").onclick = async () => {
  if (!ED) return;
  if (!(await ask("Этот текст и картинки на все клипы?", "Остальные клипы этой нарезки перемонтируются с такими же надписями и картинками.", "Применить"))) return;
  if (ED.dirty) await save();
  await api("overlays_all", ED.folder, ED.c.id, ED.overlays);
  toast("Остальные клипы перемонтируются по очереди", "ti-refresh");
  watchOthers(ED.folder);
};
$("ovDefault").onclick = async () => {
  if (!ED) return;
  await api("overlays_default", ED.overlays);
  S.overlays = JSON.parse(JSON.stringify(ED.overlays));
  toast(ED.overlays.length ? "Новые клипы будут с этими надписями и картинками" : "У новых клипов не будет надписей и картинок", "ti-bookmark");
};
// drag in the preview; the wheel changes the size
$("pvOv").addEventListener("mousedown", (e) => {
  const d = e.target.closest(".ov-item");
  if (!d || !ED) return;
  e.preventDefault(); e.stopPropagation();
  const i = +d.dataset.i, o = ED.overlays[i], box = $("pvOv").getBoundingClientRect();
  if (OV.sel !== i) ovSelect(i);
  const x0 = e.clientX, y0 = e.clientY, ox = o.x, oy = o.y;
  const move = (ev) => {
    o.x = Math.round(Math.min(1.1, Math.max(-0.1, ox + (ev.clientX - x0) / box.width)) * 1000) / 1000;
    o.y = Math.round(Math.min(1.1, Math.max(-0.1, oy + (ev.clientY - y0) / box.height)) * 1000) / 1000;
    d.style.left = o.x * 100 + "%"; d.style.top = o.y * 100 + "%";
  };
  const up = () => { window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up); dirty(); };
  window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
});
$("pvOv").addEventListener("wheel", (e) => {
  const d = e.target.closest(".ov-item");
  if (!d || !ED) return;
  e.preventDefault();
  const o = ED.overlays[+d.dataset.i], up = e.deltaY < 0;
  if (o.type === "text") o.size = Math.min(240, Math.max(16, o.size + (up ? 4 : -4)));
  else o.w = Math.round(Math.min(1.5, Math.max(0.05, o.w * (up ? 1.06 : 1 / 1.06))) * 1000) / 1000;
  ovRender(); ovForm(); dirty();
}, { passive: false });
window.addEventListener("resize", () => { if (ED && PV.mode === "live") ovRender(); });


// ---------- the setup window before a run: the editor in «setup» mode ----------
// A link (or a file) opens it: the moments to look for, the frame, the subtitles, text and pictures, the sound, all
// over a live preview of a short piece of the video. «Нарезать» sends everything as this run's own choices (`over`),
// so the clips come out right the first time and need no re-rendering.
const SU = { mode: "vod", text: "", v: null, st: null, timer: 0, last: null, retChoice: "random", preset: "", touched: false };
const W_KEYS = ["w_laugh", "w_scream", "w_words", "w_loud", "w_gun", "w_hype", "w_chat", "w_music", "w_semantic"];
const MO_KEYS = ["clips", "min_len", "target_len", "max_len", "min_gap", "skip_start", "skip_end", "language", "focus",
                 ...W_KEYS, "live_rate", "live_every", "split_video", "ret_random_params", "ret_params"];
const FOCUS_NOTE = {
  balanced: "Смех, крики, выстрелы, чат: всё понемногу",
  funny: "Смех стримера и чата, шутки",
  emotion: "Крики, возгласы, мат, «что?!»",
  action: "Выстрелы, взрывы, резкие звуки",
  talk: "Истории и разговоры, без музыки",
};
const clone = (x) => JSON.parse(JSON.stringify(x ?? null));

// the values a choice of the preset menu stands for
function setupBase(choice) {
  if (choice === "@last" && SU.last) return clone(SU.last);
  const v = clone(S);
  const p = PR.list.find((x) => x.id === choice);
  if (p) Object.assign(v, clone(p.values));
  return v;
}
async function openSetup() {
  if (ED) return;
  const text = $("src").value.trim();
  if (!text) { $("src").focus(); toast(MODE === "live" ? "Вставь ссылку на канал" : "Вставь ссылку на запись или выбери файл", "ti-info-circle"); return; }
  SU.mode = MODE; SU.text = text; SU.st = null; SU.touched = false;
  SU.preset = SU.last ? "@last" : "";
  fillPresetSelect(); $("suPreset").value = SU.preset;
  const k = MODE === "live" ? (kindOf(text) || "twitch") : kindOf(text);
  $("suIcon").className = "src-icon" + (k ? " k-" + k : "");
  $("suIcon").innerHTML = `<i class="ti ${MODE === "live" ? "ti-broadcast" : KIND_ICON[k] || "ti-link"}"></i>`;
  $("suTitle").textContent = text.split(/[\\/]/).pop() || text; $("suSub").textContent = "открываю…";
  $("suFrom").value = ""; $("suTo").value = "";
  setupValues(setupBase(SU.preset));
  edMode(true);
  document.querySelector('#edTabs button[data-et="moments"]').click();
  $("editor").classList.remove("hidden");
  setupBusy("Открываю видео…");
  await api("setup_open", text, MODE);
  clearTimeout(SU.timer); setupPoll();
}
// build ED (what the editor works on) from a full set of values
function setupValues(v) {
  SU.v = v;
  SU.retChoice = v.ret_scene || "random";
  const len = SU.st && SU.st.sample ? SU.st.sample.len : 20;
  const subs = {};
  for (const k of SUBKEYS) subs[k] = v[k];
  OV.sel = -1;
  ED = { setup: true, folder: "", c: { id: "setup", seg_start: 0, seg_end: len, title: "" }, start: 0, end: len,
         layout: v.layout || "auto", facecam: v.facecam ? { ...v.facecam } : null, face_x: v.face_x ?? 0.5, game_x: v.game_x ?? 0.5,
         cam_share: +v.cam_share, game_zoom: +(v.game_zoom ?? 1), subs, format: v.format || "9:16", cam_pos: v.cam_pos || "top",
         cam_width: +(v.cam_width ?? 1), sep: +(v.sep || 0), sep_color: v.sep_color || "#FFFFFF", split_share: +(v.split_share ?? 0.6),
         split_zoom: +(v.split_zoom ?? 1), split_x: +(v.split_x ?? 0.5), split_file: null, split_url: "", split_offset: 0,
         ret_scene: null, ret_seed: null, ret_params: null, ret_volume: +(v.ret_volume || 0), loudness: v.loudness || "normal",
         overlays: clone(v.overlays || []), words: sampleWords(len), wordsEdited: false, frameFor: null, dirty: false };
  if (SU.retChoice !== "random") pickRet(SU.retChoice);
  lookInputs();
  if (v.split_video) api("split_url", v.split_video).then((u) => { if (ED && ED.setup) { ED.split_url = u; $("pvSplit").src = u || ""; showSplitName(); pvRefresh(); } });
  if (!edDesigner) edDesigner = buildDesigner($("sdEditor"), () => ED.subs, (ch) => { Object.assign(ED.subs, ch); dirty(); });
  $("sbOn").checked = v.subtitles !== false; edDesigner.sync();
  fillMoments(); markSound(); ovList(); ovForm();
  setupSample();
  pvMode("live");
}
function setupBusy(text) {
  $("edBusy").classList.toggle("hidden", !text);
  if (text) $("edBusyText").textContent = text;
}
// the piece for the preview: once it is downloaded the canvas plays it
function setupSample() {
  const s = SU.st && SU.st.sample, v = $("pvSrc");
  if (!s) { v.removeAttribute("src"); v.load(); return; }
  if (v.dataset.src !== s.url) { v.dataset.src = s.url; v.src = s.url; }
  ED.c.seg_end = ED.end = s.len;
  ED.words = sampleWords(s.len);
  ED.frameFor = null;
  if ($("et-look").classList.contains("on")) loadFrame();
}
async function setupPoll() {
  if (!ED || !ED.setup) return;
  const st = await api("setup_state");
  if (!ED || !ED.setup || !st) return;
  const prev = SU.st || {};
  SU.st = st;
  const src = st.src;
  if (src) {
    $("suTitle").textContent = src.title || SU.text;
    $("suSub").textContent = [KIND_NAME[src.kind] || src.kind, src.channel, src.duration ? fmtDur(src.duration) : (SU.mode === "live" ? "эфир" : "")].filter(Boolean).join(" · ");
    $("suRangeNote").textContent = src.duration ? "Во всём видео, " + fmtDur(src.duration) + ". Можно задать часть: 1:20:00 — 2:00:00" : "Во всём видео";
  }
  // a preset bound to the channel: the window starts with it (unless the menu was already touched)
  if (st.channel && !prev.channel && st.channel.preset && !SU.touched && PR.list.some((p) => p.id === st.channel.preset)) {
    SU.preset = st.channel.preset; $("suPreset").value = SU.preset;
    setupValues(setupBase(SU.preset));
    toast("У канала " + st.channel.name + " свой пресет: окно открыто с ним", "ti-link", 3200);
  }
  if (st.sample && !prev.sample) setupSample();
  if ((st.auto && !prev.auto) || (st.channel && !prev.channel)) { if (ED.layout === "auto") setLayout("auto"); pvRefresh(); }
  drawSuState();
  setupBusy({ resolve: "Открываю видео…", sample: SU.mode === "live" ? "Записываю кусок эфира для превью…" : "Скачиваю кусок видео для превью…" }[st.stage] || "");
  if (st.stage !== "ready" && st.stage !== "error") SU.timer = setTimeout(setupPoll, 500);
}
function drawSuState() {
  const st = SU.st || {}, box = $("suState");
  box.classList.toggle("bad", st.stage === "error");
  if (st.stage === "error") box.innerHTML = `<i class="ti ti-alert-triangle"></i><div><b>Видео не открылось.</b> ${esc(st.error)}<br>Проверь ссылку. Нарезку можно запустить всё равно: она попробует ещё раз.</div>`;
  else if (st.note) box.innerHTML = `<i class="ti ti-info-circle"></i><div>${esc(st.note)}</div>`;
  else if (st.channel && st.channel.look && st.channel.look.layout) box.innerHTML = `<i class="ti ti-bookmark"></i><div>Для канала <b>${esc(st.channel.name)}</b> запомнен кадр. В «Кадре» раскладка «Сама» возьмёт его.</div>`;
  else box.innerHTML = "";
}
function setupClosed() {
  clearTimeout(SU.timer); SU.st = null;
  api("setup_close");
  for (const c of GAL.cards) c.stop();
  delete $("pvSrc").dataset.src;
  setupBusy("");
}

// «Моменты»
function fillMoments() {
  const v = SU.v;
  document.querySelectorAll("#et-moments [data-sk]").forEach((inp) => {
    const k = inp.dataset.sk;
    let val = v[k];
    if (k === "live_every") val = String([3, 5, 10, 20].reduce((a, b) => Math.abs(b - (val || 5)) < Math.abs(a - (val || 5)) ? b : a));
    inp.value = val ?? "";
    if (inp.type === "range") paintRange(inp);
  });
  drawSuFocus(); drawLenBar();
}
function drawSuFocus() {
  const cur = SU.v.focus || "balanced";
  $("suFocus").innerHTML = Object.entries(INIT.focus).map(([k, f]) => `<button class="focus-card${k === cur ? " on" : ""}" data-f="${k}">
      <b>${esc(f.name)}</b><small>${esc(FOCUS_NOTE[k] || "")}</small></button>`).join("") +
    (cur === "custom" ? `<button class="focus-card on" data-f="custom"><b>Своя настройка</b><small>Ползунки ниже выставлены вручную</small></button>` : "");
}
$("suFocus").addEventListener("click", (e) => {
  const b = e.target.closest("[data-f]");
  if (!b || b.dataset.f === "custom") return;
  const f = INIT.focus[b.dataset.f];
  SU.v.focus = b.dataset.f;
  for (const [k, val] of Object.entries(f)) if (k !== "name") SU.v[k] = val;
  fillMoments();
});
document.querySelectorAll("#et-moments [data-sk]").forEach((inp) => inp.addEventListener("change", () => {
  const k = inp.dataset.sk;
  let val = inp.value;
  if (inp.type === "number" || inp.type === "range" || k === "live_every") {
    val = parseFloat(val);
    if (isNaN(val)) { inp.value = SU.v[k]; return; }
    if (inp.min !== "") val = Math.max(+inp.min, val);
    if (inp.max !== "") val = Math.min(+inp.max, val);
    if (inp.type === "number") inp.value = val;
  }
  SU.v[k] = val;
  if (W_KEYS.includes(k)) { SU.v.focus = "custom"; drawSuFocus(); }
  drawLenBar();
}));
// the clip length on a line from 0 to 3 minutes
function drawLenBar() {
  const v = SU.v, X = (s) => Math.min(100, Math.max(0, s / 180 * 100)) + "%";
  const bar = $("suLenBar");
  Object.assign(bar.querySelector("i").style, { left: X(v.min_len), width: `calc(${X(v.max_len)} - ${X(v.min_len)})` });
  bar.querySelector("b").style.left = X(v.target_len);
  bar.querySelector("span").textContent = `${v.min_len}–${v.max_len} с, чаще около ${v.target_len} с`;
}

// «Звук»
function markSound() {
  if (!ED) return;
  $("sndLoud").innerHTML = Object.entries(INIT.loudness || {}).map(([k, n]) => `<button class="chip${k === (ED.loudness || "normal") ? " on" : ""}" data-v="${k}">${esc(n)}</button>`).join("");
  const bl = lookOf(ED.subs).bleep || "off";
  $("sndBleep").innerHTML = Object.entries(INIT.bleeps || {}).map(([k, n]) => `<button class="chip${k === bl ? " on" : ""}" data-v="${k}">${esc(n)}</button>`).join("");
}
$("sndLoud").addEventListener("click", (e) => { const b = e.target.closest(".chip"); if (b && ED) { ED.loudness = b.dataset.v; markSound(); dirty(); } });
$("sndBleep").addEventListener("click", (e) => { const b = e.target.closest(".chip"); if (b && ED) { ED.subs.sub_bleep = b.dataset.v; markSound(); edDesigner.sync(); dirty(); } });

// the preset menu: «как обычно», «как в прошлый раз» or a preset — the whole window takes its values
$("suPreset").addEventListener("change", () => {
  if (!ED || !ED.setup) return;
  SU.touched = true; SU.preset = $("suPreset").value;
  setupValues(setupBase(SU.preset));
  if (SU.st && SU.st.sample) setupSample();
  toast(SU.preset ? "Взято: " + $("suPreset").selectedOptions[0].textContent : "Как обычно", "ti-check", 1400);
});

// everything the window holds, as the run's own choices
function setupCollect() {
  const v = SU.v, o = {};
  for (const k of MO_KEYS) if (v[k] !== undefined) o[k] = clone(v[k]);
  for (const k of ED_LOOK) if (!["split_file", "ret_seed", "ret_params"].includes(k)) o[k] = clone(ED[k]);
  for (const k of SUBKEYS) o[k] = ED.subs[k];
  o.subtitles = $("sbOn").checked;
  o.ret_scene = SU.retChoice || "random";
  if (o.ret_scene !== "random" && v.ret_random_params === false && ED.ret_params) o.ret_params = { ...(v.ret_params || {}), [o.ret_scene]: clone(ED.ret_params) };
  if (o.layout !== "facecam") o.facecam = null;
  return o;
}
function setupCheck(o) {
  const a = +o.min_len, t = +o.target_len, b = +o.max_len;
  if (!(a >= 5) || !(b <= 180) || !(a < b)) return "Длина клипа: от 5 до 180 секунд, минимум меньше максимума";
  if (!(t >= a && t <= b)) o.target_len = Math.round((a + b) / 2);
  return "";
}
async function setupGo() {
  const o = setupCollect(), err = setupCheck(o);
  if (err) { toast(err, "ti-alert-triangle"); document.querySelector('#edTabs button[data-et="moments"]').click(); return; }
  const text = SU.text;
  let r;
  if (SU.mode === "live") r = await api("live_start", text, { preset: "", over: o });
  else {
    const from = parseTime($("suFrom").value), to = parseTime($("suTo").value);
    if (($("suFrom").value && from === null) || ($("suTo").value && to === null)) { toast("Время пиши так: 1:20:00", "ti-alert-triangle"); return; }
    r = await api("start", text, { clips: o.clips, chat: chatFile, from: from || 0, to: to || null, preset: "", over: o });
  }
  if (r && r.error) { toast(r.error, "ti-alert-triangle"); return; }
  SU.last = clone({ ...SU.v, ...o });
  await closeEditor();
  $("src").value = ""; onSrc(); $("clearChat").click();
  if (SU.mode === "live") { LIVE.clips = -1; showLive({ running: true, label: "Ищу эфир", recorded: 0, clips: 0 }); pollLive(); return; }
  if (r.queued) { toast("Добавлено в очередь", "ti-list-check"); renderQueue(await api("queue")); return; }
  startPolling();
}
// «Сохранить как обычно»: the window opens with these next time; the frame goes to the channel
$("suKeep").onclick = async () => {
  if (!ED || !ED.setup) return;
  const o = setupCollect(), err = setupCheck(o);
  if (err) { toast(err, "ti-alert-triangle"); return; }
  const ch = { ...o };
  for (const k of ["facecam", "face_x", "game_x"]) delete ch[k];
  Object.assign(S, ch);
  await api("save_settings", ch);
  let note = "Окно будет открываться с этими настройками";
  if (o.layout !== "auto" && SU.st && SU.st.channel) {
    const look = {};
    for (const k of ["layout", "facecam", "face_x", "cam_share", "cam_pos", "cam_width", "game_zoom", "sep", "sep_color", "format"]) look[k] = o[k];
    const r = await api("setup_remember", look);
    if (r.ok) note += ", кадр запомнен для канала " + r.channel;
  }
  SU.preset = ""; $("suPreset").value = "";
  toast(note, "ti-bookmark", 3200);
};
// «Рандом»: a new look for this run in sensible bounds; the moments to look for stay
$("suRandom").onclick = async () => {
  if (!ED || !ED.setup) return;
  const cur = setupCollect(), before = { ...SU.v, ...cur };
  const rnd = await api("random_look", cur);
  const keep = {};
  for (const k of MO_KEYS) keep[k] = before[k];
  setupValues({ ...before, ...rnd, ...keep, overlays: before.overlays, facecam: before.facecam });
  toast("Новый случайный вид", "ti-dice-5", 5000, { label: "Вернуть", fn: () => setupValues(before) });
};
$("suPresetSave").onclick = async () => {
  if (!ED || !ED.setup) return;
  const name = await ask("Сохранить как пресет", "Кадр, субтитры, текст и картинки, звук, длина и число клипов.", "Сохранить", false, "Мой пресет");
  if (!name) return;
  const o = setupCollect();
  delete o.facecam;
  const r = await api("preset_save", name, null, o);
  await loadPresets(r);
  SU.preset = r.saved; $("suPreset").value = r.saved;
  toast("Пресет «" + name + "» сохранён", "ti-device-floppy");
};

// ---------- the project page: the map of the stream, the spare moments, a moment of your own ----------
const MOM = { p: null, folder: "" };
function drawMoments(p, folder) {
  MOM.p = p; MOM.folder = folder;
  $("ownAdd").disabled = false; $("ownAdd").innerHTML = '<i class="ti ti-plus"></i>Сделать клип';
  const dur = p.duration || 0;
  $("moments").classList.toggle("hidden", !dur);
  if (!dur) return;
  const has = p.curve && p.curve.length;
  $("smap").parentElement.classList.toggle("hidden", !has);
  if (has) paintMap();
  const gone = p.live === "done";   // a stream clipped live: its recording is removed when it ends
  document.querySelector(".own-moment").classList.toggle("hidden", gone);
  const sp = gone ? [] : (p.spare || []);
  $("spareList").innerHTML = sp.length ? sp.map((m, i) => `<div class="sp-row">
      <div class="t">${fmt(m.start)}<small>${Math.round(m.end - m.start)} сек</small></div>
      <div class="x"><b>${esc(m.title || "Момент")}</b><span>${esc(m.text || (m.reasons || []).join(", "))}</span></div>
      <button class="btn quiet sm" data-sp="${i}"><i class="ti ti-plus"></i>Сделать клип</button></div>`).join("")
    : `<p class="sec-note">${gone ? "Запись эфира удалена после его окончания: остались готовые клипы." : has ? "Запасных моментов нет: всё яркое уже в клипах." : "Нарезка из старой версии: запасных моментов нет, но свой момент добавить можно."}</p>`;
  $("spareList").querySelectorAll("[data-sp]").forEach((b) => b.onclick = () => {
    const m = sp[+b.dataset.sp];
    addMoment(m.start, m.end, b);
  });
}
function paintMap() {
  const c = $("smap"), p = MOM.p, dur = p.duration, curve = p.curve;
  const w = c.clientWidth || 600, h = 70, dpr = window.devicePixelRatio || 1;
  c.width = w * dpr; c.height = h * dpr;
  const x = c.getContext("2d"); x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, w, h);
  const css = getComputedStyle(document.body), gold = css.getPropertyValue("--gold").trim() || "#d4af37";
  const bw = w / curve.length;
  x.fillStyle = "rgba(255,255,255,.18)";
  curve.forEach((v, i) => { const bh = Math.max(1, v / 100 * (h - 8)); x.fillRect(i * bw, h - bh, Math.max(1, bw - (bw > 3 ? 1 : 0)), bh); });
  const span = (a, b, col) => { x.fillStyle = col; x.fillRect(a / dur * w, 0, Math.max(2, (b - a) / dur * w), h); };
  for (const m of p.spare || []) span(m.start, m.end, "rgba(255,255,255,.13)");
  for (const cl of p.clips) if (cl.file) span(cl.start, cl.end, gold + "55");
  x.fillStyle = gold;
  for (const cl of p.clips) if (cl.file) x.fillRect(cl.start / dur * w, 0, Math.max(2, (cl.end - cl.start) / dur * w), 3);
}
window.addEventListener("resize", () => { if (MOM.p && !$("moments").classList.contains("hidden")) paintMap(); });
$("smap").addEventListener("mousemove", (e) => {
  if (!MOM.p) return;
  const r = e.currentTarget.getBoundingClientRect(), t = (e.clientX - r.left) / r.width * MOM.p.duration;
  const tip = $("smapTip"); tip.classList.remove("hidden");
  tip.style.left = (e.clientX - r.left) + "px";
  const cl = MOM.p.clips.find((c) => c.file && t >= c.start && t <= c.end);
  tip.textContent = fmt(t) + (cl ? " — клип «" + (cl.title || "") + "»" : "");
});
$("smap").addEventListener("mouseleave", () => $("smapTip").classList.add("hidden"));
$("smap").addEventListener("click", (e) => {
  if (!MOM.p) return;
  const r = e.currentTarget.getBoundingClientRect(), t = (e.clientX - r.left) / r.width * MOM.p.duration;
  $("ownFrom").value = fmt(Math.max(0, t - 10));
  $("ownFrom").focus();
});
$("ownAdd").onclick = () => {
  const a = parseTime($("ownFrom").value), len = parseFloat($("ownLen").value);
  if (a === null || !$("ownFrom").value.trim()) { toast("Начало пиши так: 1:23:45", "ti-alert-triangle"); return; }
  if (!(len >= 3 && len <= 180)) { toast("Длина от 3 до 180 секунд", "ti-alert-triangle"); return; }
  const dur = MOM.p.duration || 0;
  if (dur && a >= dur - 1) { toast("Видео короче: " + fmt(dur), "ti-alert-triangle"); return; }
  addMoment(a, dur ? Math.min(dur, a + len) : a + len, $("ownAdd"));
};
async function addMoment(a, b, btn) {
  const folder = MOM.folder, r = await api("add_clip", folder, a, b);
  if (r && r.error) { toast(r.error, "ti-alert-triangle"); return; }
  if (r.live) { toast("Клип появится в эфирной нарезке через минуту-две", "ti-broadcast", 4000); return; }
  if (btn) { btn.disabled = true; btn.innerHTML = '<i class="ti ti-loader-2 spin"></i>Делаю…'; }
  toast("Делаю клип с " + fmt(a) + ": скачаю кусок, распознаю речь, смонтирую", "ti-scissors", 4000);
  const key = "add" + Math.floor(a);
  for (let i = 0; i < 1200; i++) {
    await new Promise((r) => setTimeout(r, 1500));
    const st = await api("edit_state", folder, key);
    if (st && (st.running || st.queued)) continue;
    if (st && st.error) { toast("Клип не получился: " + st.error, "ti-alert-triangle", 8000); if (btn) { btn.disabled = false; btn.innerHTML = '<i class="ti ti-plus"></i>Сделать клип'; } return; }
    if (curProject === folder) openProject(folder);
    refreshCount();
    toast("Клип готов", "ti-check");
    return;
  }
}


// ---------- a live stream: recorded and clipped while it is on (core/live.py) ----------
let MODE = "vod", QRUN = false, LIVE = { timer: null, st: null, clips: -1 };
function goLabel() {
  $("go").innerHTML = MODE === "live" ? '<i class="ti ti-broadcast"></i>Нарезать эфир'
    : QRUN ? '<i class="ti ti-playlist-add"></i>В очередь' : '<i class="ti ti-scissors"></i>Нарезать';
}
function setMode(m) {
  MODE = m;
  document.querySelectorAll("#modeTabs button").forEach((b) => b.classList.toggle("on", b.dataset.mode === m));
  const live = m === "live";
  $("pickVideo").classList.toggle("hidden", live);
  $("srcHead").textContent = live ? "Чей эфир нарезаем?" : "Что нарезаем?";
  $("srcNote").textContent = live ? "Ссылка на канал, который сейчас в эфире. Если эфир ещё не начался, подожду. Клипы появятся во время стрима."
                                  : "Ссылка на запись стрима или видео. Можно просто перетащить файл в окно. Дальше откроется настройка нарезки с превью.";
  $("src").placeholder = live ? "twitch.tv/имя, kick.com/имя, youtube.com/@канал/live" : "twitch.tv/videos/…, kick.com/…, youtube.com/watch?v=…";
  goLabel();
}
document.querySelectorAll("#modeTabs button").forEach((b) => b.onclick = () => setMode(b.dataset.mode));
function pollLive() {
  clearInterval(LIVE.timer);
  LIVE.timer = setInterval(async () => {
    const st = await api("live_state");
    if (!st) return;
    showLive(st);
    if (!st.running) clearInterval(LIVE.timer);
  }, 1500);
}
function showLive(st) {
  LIVE.st = st;
  $("livePanel").classList.remove("hidden");
  const on = !!st.running;
  $("lpDot").classList.toggle("on", on && st.phase !== "wait" && st.phase !== "start");
  $("lpTitle").textContent = st.title ? st.title : "Эфир";
  let label = st.label || "";
  if (st.stopping && on) label = "Останавливаю: доделываю найденные клипы";
  if (!on) label = st.error && st.error !== "Остановлено" ? "Ошибка: " + st.error : (st.error === "Остановлено" ? "Остановлено" : "Эфир закончен") +
               " · " + plural(st.clips || 0, "клип", "клипа", "клипов");
  $("lpLabel").textContent = label;
  $("lpRec").textContent = fmt(st.recorded || 0);
  $("lpClips").textContent = st.clips || 0;
  $("lpNext").textContent = on && st.next != null && st.phase === "rec" ? fmt(st.next) : on && st.phase === "look" ? "ищу" : "—";
  $("lpChat").textContent = st.chat ? "читаю" : st.kind === "twitch" && on ? "подключаюсь" : "нет";
  $("lpDetail").textContent = (st.detail || "") + (st.last ? (st.detail ? " · " : "") + "последний клип: «" + st.last + "»" : "");
  $("lpStop").classList.toggle("hidden", !on || !!st.stopping);
  $("lpOpen").classList.toggle("hidden", !st.project);
  // the project page follows the new clips
  if (st.project && LIVE.clips !== (st.clips || 0)) {
    LIVE.clips = st.clips || 0;
    if (curProject === st.project && $("page-library").classList.contains("on")) openProject(st.project);
    refreshCount();
  }
}
$("lpOpen").onclick = () => { if (LIVE.st && LIVE.st.project) { showPage("library"); openProject(LIVE.st.project); } };
$("lpStop").onclick = async () => {
  if (!(await ask("Остановить нарезку эфира?", "Запись прекратится. Моменты, которые уже найдены, домонтируются, на это уйдёт минута-две.", "Остановить"))) return;
  await api("live_stop", false);
  toast("Останавливаю запись", "ti-player-stop");
};


// ---------- posting: YouTube directly, TikTok / Instagram through Upload-Post (core/publish.py) ----------
const PLAT = { youtube: ["YouTube", "ti-brand-youtube"], tiktok: ["TikTok", "ti-brand-tiktok"], instagram: ["Instagram", "ti-brand-instagram"] };
let PUB = null;
const pubReady = (p) => p === "youtube" ? PUB && PUB.youtube.connected
  : PUB && PUB.uploadpost.connected && (!PUB.uploadpost.user || !(PUB.uploadpost.accounts || {})[PUB.uploadpost.user]
                                        || (PUB.uploadpost.accounts[PUB.uploadpost.user] || []).includes(p));
async function loadPub(st) {
  PUB = st || await api("publish_status");
  const y = PUB.youtube, u = PUB.uploadpost;
  $("ytStatus").textContent = y.connected ? "Подключён: " + (y.channel || "канал") : y.client ? "Клиент сохранён, нужно разрешить доступ" : "Не подключён";
  $("ytOff").classList.toggle("hidden", !y.connected);
  $("ytConnect").innerHTML = '<i class="ti ti-brand-youtube"></i>' + (y.connected ? "Переподключить" : "Подключить");
  if (!y.connected && !y.client) $("ytHow").open = true;
  if (u.connected) {
    const acc = (u.accounts || {})[u.user] || [];
    $("upStatus").textContent = "Подключён" + (u.plan ? ", тариф " + u.plan : "") + (u.user ? "" : ": создай профиль на upload-post.com");
    $("upAccts").textContent = acc.length ? "Аккаунты: " + acc.join(", ") : "В этом профиле пока нет подключённых соцсетей";
    $("upUser").innerHTML = (u.profiles || []).map((x) => `<option ${x === u.user ? "selected" : ""}>${esc(x)}</option>`).join("");
  }
  $("upUserRow").classList.toggle("hidden", !u.connected || !(u.profiles || []).length);
  $("upKey").classList.toggle("hidden", u.connected); $("upConnect").classList.toggle("hidden", u.connected);
  $("upOff").classList.toggle("hidden", !u.connected);
  const tg = S.auto_pub_targets || ["youtube"];
  $("autoTargets").innerHTML = Object.entries(PLAT).map(([k, [n, i]]) =>
    `<button class="pub-t${tg.includes(k) ? " on" : ""}" data-at="${k}"><i class="ti ${i}"></i>${n}${pubReady(k) ? "" : " · не подключён"}</button>`).join("");
}
document.addEventListener("click", (e) => {
  const a = e.target.closest("[data-link]");
  if (a) { e.preventDefault(); api("open_link", a.dataset.link); }
});
$("autoTargets").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-at]");
  if (!b) return;
  const tg = new Set(S.auto_pub_targets || ["youtube"]);
  tg.has(b.dataset.at) ? tg.delete(b.dataset.at) : tg.add(b.dataset.at);
  S.auto_pub_targets = [...tg];
  await api("save_settings", { auto_pub_targets: S.auto_pub_targets });
  loadPub(PUB);
});
document.querySelector('[data-k="auto_pub"]').addEventListener("change", (e) => $("autoPub").classList.toggle("off", e.target.value === "off"));
$("ytConnect").onclick = async () => {
  const id = $("ytId").value.trim(), sec = $("ytSecret").value.trim();
  if ((!id || !sec) && !(PUB && PUB.youtube.client)) { $("ytHow").open = true; toast("Вставь Client ID и Client secret из Google Cloud", "ti-info-circle"); return; }
  const b = $("ytConnect"); b.disabled = true; b.innerHTML = '<i class="ti ti-loader-2 spin"></i>Жду браузер…';
  toast("Открыл браузер: выбери канал и разреши доступ", "ti-brand-youtube", 6000);
  const r = await api("yt_connect", id, sec);
  b.disabled = false;
  if (r.error) { toast(r.error, "ti-alert-triangle", 8000); loadPub(); return; }
  $("ytId").value = ""; $("ytSecret").value = "";
  loadPub(r); toast("YouTube подключён: " + (r.channel || "канал"), "ti-check");
};
$("ytOff").onclick = async () => {
  if (!(await ask("Отключить YouTube?", "ClipForge перестанет публиковать на канал. Подключить снова можно в любой момент.", "Отключить"))) return;
  loadPub(await api("yt_disconnect"));
};
$("upConnect").onclick = async () => {
  const k = $("upKey").value.trim();
  if (!k) { toast("Вставь API-ключ из upload-post.com", "ti-info-circle"); return; }
  const r = await api("up_connect", k);
  if (r.error) { toast(r.error, "ti-alert-triangle", 7000); return; }
  $("upKey").value = ""; loadPub(r); toast("Upload-Post подключён", "ti-check");
};
$("upOff").onclick = async () => { loadPub(await api("up_disconnect")); };
$("upUser").onchange = async () => loadPub(await api("up_set_user", $("upUser").value));

// the editor: «О клипе» → Опубликовать
const POST = { sel: new Set(JSON.parse(localStorage.getItem("postTargets") || '["youtube"]')), timer: null };
async function postFill(c) {
  if (!PUB) await loadPub();
  const any = Object.keys(PLAT).some(pubReady);
  $("postNoAcc").classList.toggle("hidden", any);
  $("postTargets").innerHTML = Object.entries(PLAT).map(([k, [n, i]]) => {
    const ok = pubReady(k);
    return `<button class="pub-t${ok && POST.sel.has(k) ? " on" : ""}" data-pt="${k}" ${ok ? "" : "disabled"} title="${ok ? "" : "Не подключён"}"><i class="ti ${i}"></i>${n}</button>`;
  }).join("");
  const t = await api("publish_texts", ED.folder, c.id);
  $("postTitle").value = t.youtube.title; $("postDesc").value = t.youtube.description; $("postCap").value = t.tiktok;
  $("postMode").value = "now"; $("postAt").classList.add("hidden");
  drawPosts(c.posts || []);
  pollPosts();
}
$("postTargets").addEventListener("click", (e) => {
  const b = e.target.closest("[data-pt]");
  if (!b || b.disabled) return;
  POST.sel.has(b.dataset.pt) ? POST.sel.delete(b.dataset.pt) : POST.sel.add(b.dataset.pt);
  localStorage.setItem("postTargets", JSON.stringify([...POST.sel]));
  b.classList.toggle("on", POST.sel.has(b.dataset.pt));
});
$("postToSettings").onclick = (e) => { e.preventDefault(); closeEditor && closeEditor(); showPage("settings"); setTimeout(() => $("pubSec").scrollIntoView({ block: "start" }), 200); };
$("postMode").onchange = () => {
  const at = $("postMode").value === "at";
  $("postAt").classList.toggle("hidden", !at);
  if (at && !$("postAt").value) {
    const d = new Date(Date.now() + 2 * 3600e3); d.setMinutes(0, 0, 0);
    $("postAt").value = new Date(d - d.getTimezoneOffset() * 60e3).toISOString().slice(0, 16);
  }
};
$("postGo").onclick = async () => {
  if (!ED) return;
  const targets = [...POST.sel].filter(pubReady);
  if (!targets.length) { toast("Выбери, куда публиковать", "ti-info-circle"); return; }
  const when = $("postMode").value === "at" ? $("postAt").value : "";
  if ($("postMode").value === "at" && !when) { toast("Укажи время", "ti-info-circle"); return; }
  const names = targets.map((t) => PLAT[t][0]).join(", ");
  if (!(await ask("Опубликовать клип?", `${names}${when ? ", " + new Date(when).toLocaleString("ru", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }) : ", сразу"}. Видео загрузится на площадки от твоего имени.`, "Опубликовать"))) return;
  const r = await api("publish_clip", ED.folder, ED.c.id, targets, { title: $("postTitle").value.trim(), description: $("postDesc").value,
    caption: $("postCap").value.trim(), when, privacy: $("postPrivacy").value });
  if (r.error) { toast(r.error, "ti-alert-triangle", 7000); return; }
  toast(when ? "Загружаю и ставлю в расписание" : "Загружаю на площадки", "ti-send");
  pollPosts(true);
};
const PST = { pending: "в очереди", uploading: "загружаю", done: "опубликовано", scheduled: "в расписании", sent: "отправлено", error: "ошибка" };
function drawPosts(posts) {
  $("postList").innerHTML = posts.map((p) => {
    const when = p.when ? new Date(p.when).toLocaleString("ru", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "сразу";
    const ts = Object.entries(p.targets).map(([k, v]) => {
      const n = (PLAT[k] || [k])[0], pr = v.state === "uploading" && v.progress ? " " + Math.round(v.progress * 100) + "%" : "";
      const txt = `${n}: ${PST[v.state] || v.state}${pr}`;
      return `<span class="pi-t ${v.state}" title="${esc(v.error || "")}">${v.url ? `<a href="#" data-link="${esc(v.url)}">${esc(txt)}</a>` : esc(txt)}</span>`;
    }).join("");
    const err = Object.values(p.targets).some((v) => v.state === "error");
    return `<div class="post-item"><span class="pi-when">${esc(when)}</span>${ts}<span class="pi-x">${err ? `<button class="icon-btn" data-pretry="${p.id}" title="Ещё раз"><i class="ti ti-refresh"></i></button>` : ""}<button class="icon-btn" data-prm="${p.id}" title="Убрать из списка"><i class="ti ti-x"></i></button></span></div>`;
  }).join("");
}
$("postList").addEventListener("click", async (e) => {
  const r = e.target.closest("[data-pretry]"), x = e.target.closest("[data-prm]");
  if (r) { await api("publish_retry", r.dataset.pretry); pollPosts(true); }
  if (x) { await api("publish_remove", x.dataset.prm); pollPosts(true); }
});
function pollPosts(now) {
  clearTimeout(POST.timer);
  const tick = async () => {
    if (!ED || !ED.c) return;
    const file = ED.c.file, all = await api("publish_list");
    const mine = all.filter((p) => p.file === file);
    drawPosts(mine);
    if (mine.some((p) => Object.values(p.targets).some((v) => v.state === "pending" || v.state === "uploading")))
      POST.timer = setTimeout(tick, 2000);
  };
  if (now) tick(); else POST.timer = setTimeout(tick, 1500);
}
