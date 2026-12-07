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
function toast(text, icon = "ti-circle-check", ms = 2800) {
  const t = $("toast");
  t.querySelector("span").textContent = text;
  t.querySelector(".ti").className = "ti " + icon;
  t.classList.remove("hidden"); t.style.animation = "none"; void t.offsetWidth; t.style.animation = "";
  clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.add("hidden"), ms);
}
function ask(title, text, okLabel = "OK", danger = false) {
  return new Promise((resolve) => {
    $("dlgTitle").textContent = title; $("dlgText").textContent = text;
    const ok = $("dlgOk"), cancel = $("dlgCancel"), d = $("dialog");
    ok.textContent = okLabel; ok.classList.toggle("danger", danger);
    d.classList.remove("hidden"); ok.focus();
    const done = (v) => { d.classList.add("hidden"); ok.onclick = cancel.onclick = d.onclick = null; document.removeEventListener("keydown", key, true); resolve(v); };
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
  if (name === "settings") openSubStudio();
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
  $("optClips").value = S.clips;
  setupWindow();
  fillSettings();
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
  if (st && st.running) startPolling();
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
  const r = await api("start", text, { clips: parseInt($("optClips").value) || S.clips, chat: chatFile, from: from || 0, to: to || null });
  if (r && r.error) { toast(r.error, "ti-alert-triangle"); return; }
  liveKey = ""; $("liveGrid").innerHTML = ""; $("liveBlock").classList.add("hidden");
  const k = kindOf(text);
  $("jobKind").innerHTML = `<i class="ti ${KIND_ICON[k] || "ti-link"}"></i>`;
  $("jobTitle").textContent = k === "local" ? text.split("\\").pop() : "Открываю видео…";
  $("jobSub").textContent = "";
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
  $("job").classList.remove("hidden", "done");
  $("jobErr").classList.add("hidden");
  stopping = false;
  $("stop").classList.remove("hidden"); $("stop").disabled = false;
  $("stop").innerHTML = '<i class="ti ti-player-stop"></i>Остановить';
  $("go").disabled = true;
  $("how").classList.add("hidden");
  clearInterval(polling);
  polling = setInterval(poll, 600);
  poll();
}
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
  if (!st) return;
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
    clearInterval(polling); polling = null;
    $("go").disabled = false; $("stop").classList.add("hidden");
    $("railJob").classList.add("hidden");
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
    <div class="tags">${tags.map((s) => `<span>${s}</span>`).join("")}<span>${fmt(c.start)}</span></div>`;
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
  setCtx = { layout: S.layout === "facecam" ? "facecam" : "blur", cam_share: +S.cam_share || 0.36 };
  setDesigner.sync(); setPv.setLook(lookOf(S), setCtx);
  api("sample_still").then((r) => {
    if (!r) return;
    $("setStill").src = r.url;
    setCtx = { layout: r.layout, cam_share: +r.cam_share || 0.36 }; setPv.setLook(lookOf(S), setCtx);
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
  ED = { folder, c, start: c.start, end: c.end, layout: c.layout || "blur",
         facecam: c.facecam ? { ...c.facecam } : null, face_x: c.face_x ?? 0.5, game_x: c.game_x ?? 0.5,
         cam_share: c.cam_share ?? S.cam_share, game_zoom: c.game_zoom ?? 1, subs,
         words: JSON.parse(JSON.stringify(c.words || [])), wordsEdited: false, frameFor: null, dirty: false };
  $("edTitle").value = c.title || "";
  $("edOut").src = c.url; $("edSrc").src = c.seg_url;
  $("edErr").classList.add("hidden"); $("edBusy").classList.add("hidden"); $("edSave").disabled = false;
  document.querySelector('#edTabs button[data-et="cut"]').click();
  for (const [k, v] of [["lkCam", ED.cam_share], ["lkZoom", ED.game_zoom], ["lkGameX", ED.game_x], ["lkFaceX", ED.face_x]]) { $(k).value = v; paintRange($(k)); }
  setLayout(ED.layout);
  if (!edDesigner) edDesigner = buildDesigner($("sdEditor"), () => ED.subs, (ch) => {
    Object.assign(ED.subs, ch);
    if ("sub_words" in ch) renderLines();
    dirty();
  });
  $("sbOn").checked = !!subs.subtitles; edDesigner.sync();
  $("tlWords").dataset.for = "";
  $("pvSrc").src = c.seg_url;
  pvMode("final");
  drawTimeline(); renderLines(); dirty(false);
  $("editor").classList.remove("hidden");
}
async function closeEditor() {
  if (ED && ED.dirty && !(await ask("Выйти без перемонтажа?", "Изменения этого клипа не сохранятся.", "Выйти"))) return false;
  for (const v of [$("edSrc"), $("edOut"), $("pvSrc")]) { v.pause(); v.removeAttribute("src"); v.load(); }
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
  PV.sub.setLook(lookOf(ED.subs), { layout: ED.layout, cam_share: +ED.cam_share });
  PV.sub.setWords(ED.words, ED.start, ED.end);
  $("pvSubs").classList.toggle("hidden", PV.mode !== "live" || !$("sbOn").checked);
  pvDraw();
}
function pvDraw() {
  if (!ED || PV.mode !== "live") return;
  const v = $("pvSrc");
  drawLayout($("pvCanvas"), v, ED.layout, lookChanges());
  PV.sub.draw(v.currentTime + ED.c.seg_start - ED.start);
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
$("pvSrc").addEventListener("pause", () => $("edPhone").classList.remove("playing"));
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
  document.querySelectorAll(".only-facecam").forEach((x) => x.classList.toggle("hidden", l !== "facecam"));
  document.querySelectorAll(".only-crop").forEach((x) => x.classList.toggle("hidden", l !== "crop"));
  if (l === "facecam" && !ED.facecam) ED.facecam = { x: 0, y: 0, w: 0.25, h: 0.25 };
  $("lookHint").textContent = {
    facecam: "Обведи вебку рамкой: тяни рамку за середину, размер — за кружок в углу. Можно нарисовать заново мышкой.",
    blur: "Весь кадр по центру, сверху и снизу его размытая копия.",
    crop: "В клип попадает выделенная полоса. Двигай её ползунком «Сдвиг обрезки».",
    full: "Весь кадр по центру, сверху и снизу чёрные поля.",
  }[l];
  drawLook();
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
  if (ED.layout === "crop") {
    const w = 0.3164 / ED.game_zoom, x = Math.min(1 - w, Math.max(0, ED.face_x - w / 2));
    Object.assign(cr.style, { left: x * 100 + "%", width: w * 100 + "%" });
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
$("lkZoom").addEventListener("input", (e) => { ED.game_zoom = +e.target.value; drawLook(); dirty(); });
$("lkGameX").addEventListener("input", (e) => { ED.game_x = +e.target.value; dirty(); });
$("lkFaceX").addEventListener("input", (e) => { ED.face_x = +e.target.value; drawLook(); dirty(); });
function lookChanges() {
  return { layout: ED.layout, facecam: ED.facecam, face_x: ED.face_x, game_x: ED.game_x, cam_share: ED.cam_share, game_zoom: ED.game_zoom };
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
