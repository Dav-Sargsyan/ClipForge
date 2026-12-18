"use strict";
// The main screen and the editor of one clip are the same thing: a preview at the side and a few rows, one open at a
// time, each saying in words what is chosen. Here: the rows, the styles, the link, the undo, the run.

// ---------- the rows ----------
let ROW = "";
function openRow(name) {
  ROW = name || "";
  document.querySelectorAll("#rows .row").forEach((r) => r.classList.toggle("open", r.dataset.row === ROW));
  document.querySelectorAll("#rows .et").forEach((x) => x.classList.toggle("on", x.id === "et-" + ROW));
  if (!ED) return;
  if (ROW === "look") { loadFrame(); buildRetGallery(); }
  if (["layers", "ad", "title", "fx"].includes(ROW) && PV.mode !== "live") pvMode("live");
  if (ROW === "layers") { ovList(); ovForm(); }
  if (ROW === "sound") markSound();
  if (ROW === "ad") loadZoneFrame();
  if (ROW === "info" && !ED.setup) postFill(ED.c);
  markRetGallery();
  if (ROW !== "cut") $("edSrc").pause();
}
document.querySelectorAll("#rows .row-h").forEach((h) => h.onclick = () => {
  const r = h.parentElement, name = r.dataset.row, up = ROW === name;
  openRow(up ? "" : name);
  if (!up) setTimeout(() => r.scrollIntoView({ block: "nearest", behavior: "smooth" }), 30);
});
const LAYOUT_NAME = { auto: "Сам решит", facecam: "Вебка и игра", blur: "Размытый фон", crop: "Обрезка", full: "Чёрные поля", split: "Своё видео снизу", retention: "Залипалка" };
const low = (s) => s.charAt(0).toLowerCase() + s.slice(1);
function rowsSync() {
  if (!ED) return;
  const v = SU.v || {}, set = (k, t) => { $("rv-" + k).textContent = t; };
  const list = (a, none) => { const t = a.filter(Boolean).join(", "); return t ? t.charAt(0).toUpperCase() + t.slice(1) : none; };
  set("moments", (SU.mode === "live" ? plural(+v.live_rate, "клип", "клипа", "клипов") + " в час" : plural(+v.clips, "клип", "клипа", "клипов")) + ` по ${v.min_len}–${v.max_len} секунд`);
  set("cut", fmtDur(ED.end - ED.start));
  const ret = effLayout() === "retention" ? ": " + (ED.setup && SU.retChoice === "random" ? "случайная" : low(sceneName(ED.ret_scene))) : "";
  set("look", (ED.layout === "auto" ? "Сам решит: " + low(LAYOUT_NAME[effLayout()]) : LAYOUT_NAME[ED.layout] || "") + ret + (ED.format !== "9:16" ? ", " + ED.format : ""));
  const st = INIT.presets[ED.subs.sub_style], mask = lookOf(ED.subs).censor;
  set("subs", !$("sbOn").checked ? "Выключены" : list([st ? "«" + st.name + "»" : "свой стиль", mask && mask !== "off" && "мат скрыт"], ""));
  set("title", list([{ start: "первые 4 секунды", all: "весь клип" }[ED.hook], ED.part && "номер части"], "Нет"));
  set("fx", list([ED.teaser && "яркое начало", ED.pauses !== "off" && "без пауз", ED.zoom !== "off" && "зум", ED.shake && "тряска", ED.bar && "полоса",
                  ED.tone !== "none" && "цвет", ED.vignette && "тёмные края", ED.particles !== "none" && low(MONT.PARTICLES[ED.particles] || "")], "Без эффектов"));
  set("layers", ED.overlays.length ? plural(ED.overlays.length, "слой", "слоя", "слоёв") : "Нет");
  const z = (ED.zones || []).length;
  set("ad", list([MONT.adOf(ED) && "своя, " + ED.ad.len + " с", z && "чужая закрыта"], "Нет"));
  const bl = lookOf(ED.subs).bleep;
  set("sound", list([{ quiet: "тише", loud: "громче" }[ED.loudness] || "обычная громкость", bl === "beep" && "мат запикан", bl === "mute" && "мат заглушён", ED.music && "музыка"], ""));
  if (!ED.setup) set("info", (ED.c.posts || []).length ? "Отправлен" : "Не опубликован");
}

// ---------- the simple controls: data-mk="<key>" of a chip row, a switch, a slider, a colour or a text ----------
const MT_KEYS = ["hook", "hook_style", "hook_y", "hook_size", "part", "follow", "teaser", "zoom", "shake", "pauses", "bar", "bar_color", "tone",
                 "vignette", "particles", "music", "music_vol", "ad", "zones", "ret_text", "ret_icon"];
const mkGet = (k) => k.startsWith("ad.") ? { ...MONT.AD, ...(ED.ad || {}) }[k.slice(3)] : k === "hook_y" ? MONT.hookY({ ...ED, layout: effLayout() }) : ED[k];
function mkSet(k, v) { if (k.startsWith("ad.")) ED.ad = { ...MONT.AD, ...(ED.ad || {}), [k.slice(3)]: v }; else ED[k] = v; mkSync(); dirty(); }
document.querySelectorAll("[data-mk]").forEach((x) => {
  const k = x.dataset.mk;
  if (x.dataset.colors) x.innerHTML = x.dataset.colors.split(",").map((c) => `<button class="sw" data-v="${c}" style="--c:${c}" title="${c}"></button>`).join("");
  if (x.tagName === "DIV") x.addEventListener("click", (e) => { const b = e.target.closest("[data-v]"); if (b) mkSet(k, b.dataset.v); });
  else x.addEventListener(x.type === "checkbox" || x.tagName === "SELECT" ? "change" : "input", () =>
    mkSet(k, x.type === "checkbox" ? x.checked : x.type === "range" ? +x.value : x.value));
});
function mkSync() {
  if (!ED) return;
  document.querySelectorAll("[data-mk]").forEach((x) => {
    const v = mkGet(x.dataset.mk);
    if (x.tagName === "DIV") x.querySelectorAll("[data-v]").forEach((b) => b.classList.toggle("on", b.dataset.v === String(v)));
    else if (x.type === "checkbox") x.checked = !!v;
    else { if (document.activeElement !== x || x.type === "range") x.value = v ?? ""; if (x.type === "range") paintRange(x); }
  });
  document.querySelectorAll(".hook-on").forEach((x) => x.classList.toggle("off", ED.hook === "off"));
  const ad = MONT.adOf(ED);
  document.querySelectorAll(".ad-on").forEach((x) => x.classList.toggle("hidden", !ad));
  document.querySelectorAll(".ad-off").forEach((x) => x.classList.toggle("hidden", !!ad));
  $("adName").textContent = ad ? ad.file.split(/[\\/]/).pop() : "Рекламы нет";
  $("adPick").innerHTML = '<i class="ti ti-photo-plus"></i>' + (ad ? "Заменить" : "Выбрать"); $("adClear").classList.toggle("hidden", !ad);
  document.querySelectorAll(".mus-on").forEach((x) => x.classList.toggle("hidden", !ED.music));
  $("musName").textContent = ED.music ? ED.music.split(/[\\/]/).pop() + (/\.\w{2,4}$/.test(ED.music) ? "" : " (папка: каждому клипу своя)") : "Музыки нет";
  $("musClear").classList.toggle("hidden", !ED.music);
  if (!ED.setup && document.activeElement !== $("hookText")) $("hookText").value = ED.hook_text || "";
  $("hookText").placeholder = ED.c.publish && ED.c.publish.hook || ED.c.title || "";
  document.querySelectorAll("#hookStyles button").forEach((b) => b.classList.toggle("on", b.dataset.v === ED.hook_style));
  $("fxNote").textContent = ED.setup && SU.smp && SU.smp.demo && (ED.teaser || ED.zoom !== "off" || ED.shake) ? "В примере реакции условные. В клипах эффекты встанут на настоящий смех, крики и выстрелы." : "";
  zonesDraw();
}
$("hookStyles").innerHTML = Object.entries(MONT.HOOK_STYLES).map(([k, s]) => `<button data-v="${k}"><span style="color:${s.color};background:${s.box ? s.box_color : "transparent"};${s.outline_w ? "-webkit-text-stroke:3px #000;paint-order:stroke fill" : ""}">Он это сделал</span></button>`).join("");
$("hookStyles").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b && ED) mkSet("hook_style", b.dataset.v); });
$("hookText").addEventListener("input", (e) => { if (ED && !ED.setup) { ED.hook_text = e.target.value; dirty(); } });
$("adKey").innerHTML = Object.entries(OV_KEY_NAMES).filter(([k]) => k !== "custom").map(([k, n]) => `<option value="${k}">${esc(n)}</option>`).join("");
$("adPick").onclick = async () => {
  const r = await api("pick_overlay_file");
  if (!r || !ED) return;
  OV.urls[r.path] = r.url;
  ED.ad = { ...MONT.AD, ...(ED.ad || {}), on: true, file: r.path };
  mkSync(); dirty();
  if (PV.plan.ad) pvSeek(PV.plan.ad[0] + 0.6);
};
$("adClear").onclick = () => { ED.ad = { ...ED.ad, on: false }; mkSync(); dirty(); };
async function pickMusic(folder) { const p = await api("pick_music", folder); if (p && ED) { ED.music = p; mkSync(); dirty(); } }
$("musPick").onclick = () => pickMusic(false);
$("musDir").onclick = () => pickMusic(true);
$("musClear").onclick = () => { ED.music = ""; mkSync(); dirty(); };

// ---------- somebody else's ads on the stream: rectangles on a frame of the source ----------
const ZO = { mode: "blur", at: null };
async function loadZoneFrame() {
  const key = ED.c.id + "|" + ED.c.seg_start;
  if (ZO.at === key && $("zoneImg").getAttribute("src")) { zonesDraw(); return; }
  ZO.at = key;
  const at = (ED.start + ED.end) / 2 - ED.c.seg_start;
  const u = ED.setup ? await api("setup_frame", at) : await api("source_frame", ED.folder, ED.c.id, at);
  if (u) $("zoneImg").src = u + "&k=" + Date.now();
  zonesDraw();
}
function zonesDraw() {
  if (!ED) return;
  const zs = ED.zones || [];
  $("zoneBoxes").innerHTML = zs.map((z, i) => `<div class="zone ${z.mode}" data-i="${i}" style="left:${z.x * 100}%;top:${z.y * 100}%;width:${z.w * 100}%;height:${z.h * 100}%"><button title="Убрать"><i class="ti ti-x"></i></button></div>`).join("");
  $("zoneClear").classList.toggle("hidden", !zs.length);
  document.querySelectorAll("#zoneMode .chip").forEach((b) => b.classList.toggle("on", b.dataset.v === ZO.mode));
}
function zonesSet(z) {
  ED.zones = z; zonesDraw(); dirty();
  if (ED.setup && SU.st && SU.st.channel) api("channel_zones", SU.st.channel.key, z);
}
$("zoneBoxes").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { const i = +b.parentElement.dataset.i; zonesSet(ED.zones.filter((_, j) => j !== i)); } });
$("zoneClear").onclick = () => zonesSet([]);
$("zoneMode").addEventListener("click", (e) => { const b = e.target.closest(".chip"); if (!b) return; ZO.mode = b.dataset.v; zonesSet((ED.zones || []).map((z) => ({ ...z, mode: ZO.mode }))); });
$("zoneWrap").addEventListener("mousedown", (e) => {
  if (!ED || e.target.closest("button")) return;
  e.preventDefault();
  const r = $("zoneWrap").getBoundingClientRect(), pos = (ev) => [Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (ev.clientY - r.top) / r.height))];
  const [x0, y0] = pos(e), d = el("div", "zone new"); $("zoneBoxes").appendChild(d);
  let z = null;
  const move = (ev) => { const [x, y] = pos(ev); z = { x: Math.min(x, x0), y: Math.min(y, y0), w: Math.abs(x - x0), h: Math.abs(y - y0), mode: ZO.mode };
    Object.assign(d.style, { left: z.x * 100 + "%", top: z.y * 100 + "%", width: z.w * 100 + "%", height: z.h * 100 + "%" }); };
  const up = () => { window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up); d.remove();
    if (z && z.w > 0.015 && z.h > 0.015) zonesSet([...(ED.zones || []), z]); };
  window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
});
$("zoneFind").onclick = async () => {
  const b = $("zoneFind"), was = b.innerHTML, ed = ED;
  b.disabled = true; b.innerHTML = '<i class="ti ti-loader-2 spin"></i>Ищу…';
  let z = null;
  try { z = await api("find_zones", ED.setup ? "" : ED.folder, ED.c.id); } catch (e) { z = null; }
  b.disabled = false; b.innerHTML = was;
  if (ED !== ed) return;
  if (!z || !z.length) { toast("Баннеров не нашёл: обведи рамкой сам", "ti-info-circle"); return; }
  zonesSet(z.map((x) => ({ ...x, mode: ZO.mode })));
  toast("Нашёл мест: " + z.length + ". Лишние убери крестиком", "ti-scan", 4500);
};

// ---------- undo ----------
const HIST = { list: [], i: -1, timer: 0, lock: false };
const histKeys = () => [...ED_LOOK, "start", "end", "subs", "words", "split_url", "split_offset", "camHand", "wordsEdited"];
function histNow() {
  const o = {}; for (const k of histKeys()) o[k] = ED[k] ?? null;
  return JSON.stringify({ ed: o, v: ED.setup ? SU.v : null, ret: SU.retChoice, style: SU.style, on: $("sbOn").checked });
}
function histReset() { clearTimeout(HIST.timer); HIST.list = ED ? [histNow()] : []; HIST.i = HIST.list.length - 1; histButtons(); }
function histPush(soon = true) {
  if (HIST.lock || !ED) return;
  clearTimeout(HIST.timer);
  const put = () => {
    const s = histNow();
    if (s === HIST.list[HIST.i]) return;
    HIST.list = HIST.list.slice(Math.max(0, HIST.i - 60), HIST.i + 1); HIST.list.push(s); HIST.i = HIST.list.length - 1; histButtons();
  };
  if (soon) HIST.timer = setTimeout(put, 350); else put();
}
function histButtons() { $("undo").disabled = HIST.i < 1; $("redo").disabled = HIST.i >= HIST.list.length - 1; }
function histGo(d) {
  if (!ED) return;
  histPush(false);
  const n = HIST.i + d;
  if (n < 0 || n >= HIST.list.length) return;
  HIST.i = n; HIST.lock = true;
  const s = JSON.parse(HIST.list[n]);
  Object.assign(ED, s.ed);
  if (ED.setup) { SU.v = s.v; SU.retChoice = s.ret; SU.style = s.style; }
  $("sbOn").checked = s.on;
  syncAll(); dirty(n > 0);
  HIST.lock = false; histButtons();
}
$("undo").onclick = () => histGo(-1);
$("redo").onclick = () => histGo(1);
// every control shows what ED holds
function syncAll() {
  lookInputs(); mkSync(); markSound(); ovList(); ovForm();
  if (edDesigner) edDesigner.sync();
  if (ED.setup) fillMoments(); else { $("tlWords").dataset.for = ""; drawTimeline(); renderLines(); }
}
// something changed
function dirty(v = true) {
  if (!ED) return;
  histPush();
  rowsSync();
  if (ED.setup) { if (TEST.on) { testEnd(); api("test_stop"); } if (PV.mode !== "live") { testEnd(); pvMode("live"); } else pvRefresh(); styleMark(); keepLater(); return; }
  ED.dirty = v; $("edDirty").classList.toggle("hidden", !v);
  if (v) { if (PV.mode !== "live") pvMode("live"); else pvRefresh(); }
}

// ---------- the editor of one clip: the preview and the rows move into it ----------
const HOME = { ed: null, row: "", hist: null };
function mount(where) { $("side" + where).prepend($("preview")); $("rows" + where).append($("rows")); }
function edMode(setup) {
  document.body.classList.toggle("setup", setup);
  document.body.classList.toggle("live", setup && SU.mode === "live");
  $("edBusy").classList.toggle("soft", setup);
}
function designer() {
  if (!edDesigner) edDesigner = buildDesigner($("sdEditor"), () => ED.subs, (ch) => { Object.assign(ED.subs, ch); if ("sub_words" in ch && !ED.setup) renderLines(); dirty(); });
}
function edBase(L, d) {   // the fields of the look, from values L over the defaults
  const o = { face_x: L.face_x ?? 0.5, game_x: L.game_x ?? 0.5, cam_share: +(L.cam_share ?? d.cam_share), game_zoom: +(L.game_zoom ?? 1),
    format: L.format || "9:16", cam_pos: L.cam_pos || "top", cam_width: +(L.cam_width ?? 1), sep: +(L.sep || 0), sep_color: L.sep_color || "#FFFFFF",
    split_share: +(L.split_share ?? 0.6), split_zoom: +(L.split_zoom ?? 1), split_x: +(L.split_x ?? 0.5), split_url: L.split_url || "",
    loudness: L.loudness || "normal", overlays: clone(L.overlays || []), wordsEdited: false, frameFor: null, dirty: false, camHand: false };
  for (const k of MT_KEYS) o[k] = clone(L[k] ?? d[k] ?? INIT.defaults[k]);
  return o;
}
async function openEditor(folder, id) {
  let c;
  try { c = await api("get_clip", folder, id); } catch (e) { toast("Клип не найден", "ti-alert-triangle"); return; }
  pvStop();
  if (ED && ED.setup) HOME.ed = { ed: ED, row: ROW, hist: { list: HIST.list, i: HIST.i } };
  // the clip's own subtitle choices; one edited before looks had colours keeps its preset's values
  const cs = c.subs || {}, old = cs.sub_style && !("sub_effect" in cs) && INIT.presets[cs.sub_style], subs = {};
  for (const k of SUBKEYS) {
    const bare = k.slice(4);
    subs[k] = k in cs ? cs[k] : (old && bare in old && bare !== "pos" ? old[bare] : S[k]);
  }
  OV.sel = -1; ZO.at = null;
  const L = c.look || {};
  ED = { folder, c, start: c.start, end: c.end, ...edBase({ ...L, face_x: c.face_x ?? L.face_x, game_x: c.game_x ?? L.game_x }, S), layout: c.layout || "blur", facecam: c.facecam ? { ...c.facecam } : null, subs,
         split_file: c.split_file || null, split_offset: +(c.split_offset || 0), ret_scene: c.ret_scene || null, ret_seed: c.ret_seed || null,
         ret_params: c.ret_params || null, hook_text: c.hook_text || "", words: clone(c.words || []), camHand: true };
  edMode(false); mount("Editor");
  $("editor").classList.remove("hidden");
  $("edTitle").value = c.title || "";
  $("edOut").src = c.url; $("edSrc").src = c.seg_url;
  $("edErr").classList.add("hidden"); $("edBusy").classList.add("hidden"); $("edSave").disabled = false;
  PV.t = 0; $("pvSrc").src = c.seg_url; delete $("pvSrc").dataset.src;
  designer(); $("sbOn").checked = !!subs.subtitles;
  fillInfo(c); openRow(""); syncAll();
  pvMode("final"); histReset(); dirty(false);
}
async function closeEditor() {
  if (!ED || ED.setup) return true;
  if (ED.dirty && !(await ask("Выйти без перемонтажа?", "Изменения этого клипа не сохранятся.", "Выйти"))) return false;
  pvStop();
  for (const v of [$("edSrc"), $("edOut")]) { v.pause(); v.removeAttribute("src"); v.load(); }
  $("editor").classList.add("hidden");
  mount("Home"); edMode(true);
  const h = HOME.ed; HOME.ed = null; ED = h ? h.ed : null; ZO.at = null;
  if (!ED) { await initHome(); return true; }
  ED.frameFor = null; PV.t = 0; OV.sel = -1;
  sampleSrc(); $("sbOn").checked = ED.subs.subtitles !== false;
  openRow(h.row); syncAll(); pvMode("live"); rowsSync();
  HIST.list = h.hist.list; HIST.i = h.hist.i; histButtons();
  return true;
}
$("edClose").onclick = closeEditor;
document.addEventListener("keydown", (e) => {
  if (!ED || !$("dialog").classList.contains("hidden")) return;
  const typing = /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName) && document.activeElement.type !== "range" && document.activeElement.type !== "checkbox";
  const here = !ED.setup || $("page-new").classList.contains("on");
  if (e.key === "Escape" && !ED.setup) closeEditor();
  if (!here || typing) return;
  if (e.ctrlKey && e.code === "KeyZ") { e.preventDefault(); histGo(e.shiftKey ? 1 : -1); }
  if (e.ctrlKey && e.code === "KeyY") { e.preventDefault(); histGo(1); }
  if (e.key === " " && document.activeElement.tagName !== "BUTTON") { e.preventDefault(); playPreview(); }
});
$("edTitle").addEventListener("input", () => dirty());
$("edAll").onclick = async () => {
  if (!(await ask("Так же во всех клипах?", "Остальные клипы этой нарезки перемонтируются с таким же кадром, субтитрами, эффектами, рекламой и звуком. Тексты заголовков останутся свои.", "Применить"))) return;
  if (ED.dirty) await save();
  if (!ED || ED.setup || ED.dirty) return;
  await api("style_all", ED.folder, ED.c.id);
  toast("Остальные клипы перемонтируются по очереди", "ti-refresh");
  watchOthers(ED.folder);
};

// ---------- the main screen: the values of the next run ----------
const SU = { mode: "vod", text: "", v: null, st: null, smp: null, timer: 0, retChoice: "random", style: "", keepT: 0, srcT: 0 };
const W_KEYS = ["w_laugh", "w_scream", "w_words", "w_loud", "w_gun", "w_hype", "w_chat", "w_music", "w_semantic"];
const MO_KEYS = ["clips", "min_len", "target_len", "max_len", "min_gap", "skip_start", "skip_end", "language", "focus", "skip_casino",
                 ...W_KEYS, "live_rate", "live_every", "split_video", "ret_params", "ret_pool"];
const FOCUS_NOTE = { balanced: "Смех, крики, выстрелы, чат: всё понемногу", funny: "Смех стримера и чата, шутки", emotion: "Крики, возгласы, мат, «что?!»",
                     action: "Выстрелы, взрывы, резкие звуки", talk: "Истории и разговоры, без музыки", custom: "Веса выставлены вручную" };
const LENGTHS = [["Короткие", 15, 24, 35], ["Средние", 18, 32, 55], ["Длинные", 45, 75, 120]];

async function initHome() {
  SU.style = S.preset || "";
  if (!SU.smp) {
    let h = null;
    try { h = await api("home_sample"); } catch (e) { console.warn("sample", e); }
    const len = 12;
    SU.smp = h ? { url: h.seg_url, seg_start: h.seg_start, seg_end: h.seg_end, start: h.start, end: Math.min(h.end, h.start + 30), words: h.words || [], heard: h.heard, track: h.track, title: h.title, publish: h.publish, auto: h.auto }
               : { url: "example.mp4", seg_start: 0, seg_end: len, start: 0, end: len, words: sampleWords(len), heard: null, title: "Он реально это сделал", publish: {}, demo: true,
                   auto: { layout: "facecam", facecam: { x: 0.02, y: 0.04, w: 0.24, h: 0.3 }, face_x: 0.5 } };
  }
  demoHeard(SU.smp);
  edMode(true);
  setupValues(clone(S));
  openRow("");
  histReset(); onSrc(); introDraw();
}
// reactions to show the effects on, when the piece has none of its own
function demoHeard(s) {
  const mid = s.start + (s.end - s.start) * 0.62, h = s.heard || { quiet: [], peak: null, hits: [] };
  if (!(h.hits || []).length) { s.heard = { ...h, hits: [[mid, "laugh", 0.9], [mid + 2.6, "gun", 0.8]] }; s.demo = true; }
  if (s.heard.peak == null) s.heard.peak = mid;
}
function sampleSrc() {
  const v = $("pvSrc"), s = SU.smp;
  if (v.dataset.src !== s.url) { v.dataset.src = s.url; v.src = s.url; }
}
// build ED (what the rows and the preview work on) from a full set of values
function setupValues(v) {
  const s = SU.smp, subs = {}, keep = ED && ED.setup ? ED.zones : [];
  SU.v = v; SU.retChoice = v.ret_scene || "random";
  for (const k of SUBKEYS) subs[k] = v[k];
  OV.sel = -1;
  ED = { setup: true, folder: "", c: { id: "setup", n: 1, seg_start: s.seg_start, seg_end: s.seg_end, title: s.title, heard: s.heard, track: s.track, publish: s.publish }, start: s.start, end: s.end,
         ...edBase(v, INIT.defaults), layout: v.layout || "auto", facecam: null, subs, split_file: null, split_offset: 0,
         ret_scene: null, ret_seed: null, ret_params: null, words: clone(s.words) };
  ED.zones = keep;
  if (SU.retChoice !== "random") pickRet(SU.retChoice);
  designer(); $("sbOn").checked = v.subtitles !== false;
  if (v.split_video) api("split_url", v.split_video).then((u) => { if (ED && ED.setup) { ED.split_url = u; $("pvSplit").src = u || ""; showSplitName(); pvRefresh(); } });
  sampleSrc(); syncAll(); pvMode("live"); rowsSync(); styleMark();
}
function setupCollect() {
  const v = SU.v, o = {};
  for (const k of MO_KEYS) if (v[k] !== undefined) o[k] = clone(v[k]);
  for (const k of ED_LOOK) if (!["split_file", "ret_seed", "ret_params", "hook_text"].includes(k)) o[k] = clone(ED[k]);
  for (const k of SUBKEYS) o[k] = ED.subs[k];
  o.subtitles = $("sbOn").checked;
  o.ret_scene = SU.retChoice || "random";
  if (o.layout !== "facecam" || !ED.camHand) o.facecam = null;   // not drawn by hand: found in every video anew
  if (!ED.camHand) delete o.face_x;
  return o;
}
// what is chosen here stays for the next time by itself (the place of the webcam goes to the channel instead)
const NOT_KEPT = ["facecam", "face_x", "game_x", "zones"];
function keepLater() { clearTimeout(SU.keepT); SU.keepT = setTimeout(keepNow, 700); }
async function keepNow() {
  clearTimeout(SU.keepT);
  if (!ED || !ED.setup) return;
  const o = { ...setupCollect(), preset: SU.style };
  for (const k of NOT_KEPT) delete o[k];
  Object.assign(S, o);
  await api("save_settings", o);
}

// ---------- styles: the whole look in one picture ----------
let PR = { list: [], current: "", channels: {} };
async function loadPresets(r) { PR = r || await api("presets"); drawStyles(); }
const sameVal = (a, b) => typeof a === "number" || typeof b === "number" ? Math.abs(+a - +b) < 0.006 : JSON.stringify(a ?? "") === JSON.stringify(b ?? "");
function presetWord(v) {
  const look = lookOf(v), w = look.upper ? "ВОТ ЭТО" : "Вот это";
  const k = 11 / (+look.size * ((FONT_INFO[look.font] || {}).scale || 0.8));
  return `<div class="sp-line static">${lineHTML(look, w.split(" "), 1, 0.6, k, { noScale: true })}</div>`;
}
function drawStyles() {
  if (!INIT) return;
  $("styGrid").innerHTML = PR.list.map((p) => {
    const v = { ...S, ...p.values }, h = MONT.HOOK_STYLES[v.hook_style] || MONT.HOOK_STYLES.white;
    const y = Math.min(0.86, +v.sub_pos || subDefaultY(v.layout === "auto" ? "facecam" : v.layout, v));
    return `<div class="sty" data-id="${esc(p.id)}" role="button" tabindex="0" title="${esc(p.note || p.name)}"><div class="sty-pv"><canvas width="216" height="384"></canvas>
      ${v.hook !== "off" ? `<span class="sty-hook" style="top:${MONT.hookY(v) * 100}%;color:${h.color};background:${h.box ? h.box_color : "transparent"}">Заголовок</span>` : ""}
      ${v.subtitles === false ? "" : `<div class="sty-sub" style="top:${y * 100}%">${presetWord(v)}</div>`}</div>
      <div class="sty-n"><span>${esc(p.name)}</span>${p.builtin ? "" : '<button data-act="menu" title="Ещё"><i class="ti ti-dots"></i></button>'}</div></div>`;
  }).join("");
  stylePics(); styleMark();
}
const STY = { ret: null };
function stylePics() {
  const v = $("pvSrc");
  if (!ED || !ED.setup || !v.videoWidth) return;
  const a = autoLook();
  document.querySelectorAll("#styGrid .sty").forEach((c) => {
    const p = PR.list.find((x) => x.id === c.dataset.id);
    if (!p) return;
    const o = { ...S, ...p.values }, cv = c.querySelector("canvas");
    let lay = o.layout === "auto" ? a.layout : o.layout;
    if (lay === "retention" && !STY.ret && RetentionPreview.scenes.length) {
      const cvs = document.createElement("canvas"), sc = RetentionPreview.scenes[0].id;
      try { const r = new RetentionPreview(cvs, sc, RetentionPreview.resolveParams(sc, {}), 11, { width: 216, height: 160, duration: 20 }); for (let i = 0; i < 40; i++) r.advance(0.1); STY.ret = cvs; } catch (e) { /* no picture */ }
    }
    if (lay === "facecam" && !a.facecam) lay = "blur";
    const hk = c.querySelector(".sty-hook");
    if (hk) hk.style.top = MONT.hookY({ ...o, layout: lay }) * 100 + "%";
    const look = { ...o, facecam: a.facecam, face_x: a.face_x ?? 0.5, sep: 0 };
    drawLayout(cv, v, lay, look, lay === "retention" ? STY.ret : $("pvSplit"));
    cv.style.filter = (MONT.TONES[o.tone] || MONT.TONES.none)[1];
  });
}
function styleMark() {
  if (!ED || !ED.setup || !PR.list.length) return;
  const cur = setupCollect(), fits = (p) => Object.entries(p.values).every(([k, v]) => k === "ad" || k === "zones" || sameVal(cur[k], v));
  const hit = PR.list.find((p) => p.id === SU.style && fits(p)) || PR.list.find(fits);
  SU.style = hit ? hit.id : "";
  document.querySelectorAll("#styGrid .sty").forEach((c) => c.classList.toggle("on", !!hit && c.dataset.id === hit.id));
  $("stySave").classList.toggle("hidden", !!hit);
}
function styleTake(id, quiet) {
  const p = PR.list.find((x) => x.id === id);
  if (!p || !ED.setup) return;
  const cur = { ...SU.v, ...setupCollect() }, hand = ED.camHand && ED.facecam ? { ...ED.facecam } : null, fx = ED.face_x;
  SU.style = id;
  setupValues({ ...cur, ...clone(p.values), zones: undefined });
  if (hand) { ED.facecam = hand; ED.camHand = true; ED.face_x = fx; lookInputs(); }
  dirty();
  if (!quiet) { pvSeek(0); pvPlay(); }
}
$("styGrid").addEventListener("click", (e) => {
  const c = e.target.closest(".sty");
  if (!c) return;
  if (e.target.closest("[data-act]")) { styleMenu(e.target.closest("button"), c.dataset.id); return; }
  styleTake(c.dataset.id);
});
$("styGrid").addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.classList.contains("sty")) styleTake(e.target.dataset.id); });
async function styleSave() {
  const name = await ask("Сохранить свой стиль", "Кадр, субтитры, заголовок, монтаж, звук, длина и число клипов.", "Сохранить", false, "Мой стиль");
  if (!name) return;
  const r = await api("preset_save", name, null, { ...setupCollect(), zones: [] });
  SU.style = r.saved; await loadPresets(r); keepNow();
  toast("Стиль «" + name + "» сохранён", "ti-device-floppy");
}
$("stySave").onclick = styleSave;
$("styMenu").onclick = (e) => menu(e.currentTarget, [
  ["ti-dice-5", "Случайный вид", async () => {
    const cur = { ...SU.v, ...setupCollect() }, keep = {}, rnd = await api("random_look", cur);
    for (const k of MO_KEYS) keep[k] = cur[k];
    SU.style = ""; setupValues({ ...cur, ...rnd, ...keep }); dirty(); pvSeek(0); pvPlay();
  }],
  ["ti-device-floppy", "Сохранить как свой стиль", styleSave],
  ["ti-file-import", "Добавить стиль из файла", async () => {
    const r = await api("preset_import");
    if (!r) return;
    if (r.error) { toast(r.error, "ti-alert-triangle"); return; }
    await loadPresets(r); toast("Стиль добавлен", "ti-file-import");
  }],
]);
function styleMenu(at, id) {
  const p = PR.list.find((x) => x.id === id);
  menu(at, [
    ["ti-device-floppy", "Записать текущие настройки", async () => { await loadPresets(await api("preset_save", p.name, id, { ...setupCollect(), zones: [] })); SU.style = id; styleMark(); toast("Стиль обновлён", "ti-device-floppy"); }],
    ["ti-pencil", "Переименовать", async () => { const n = await ask("Переименовать стиль", "", "Сохранить", false, p.name); if (n) loadPresets(await api("preset_rename", id, n)); }],
    ["ti-copy", "Сделать копию", async () => loadPresets(await api("preset_duplicate", id))],
    ["ti-file-export", "Сохранить в файл", async () => { const f = await api("preset_export", id); if (f) toast("Сохранено в " + f.split("\\").pop(), "ti-file-export"); }],
    ["ti-trash", "Удалить", async () => { if (await ask("Удалить стиль «" + p.name + "»?", "Каналы, которые его брали, перейдут на обычные настройки.", "Удалить", true)) loadPresets(await api("preset_delete", id)); }],
  ]);
}
// a small menu at a button: [[icon, text, fn], …]
function menu(at, items) {
  const m = $("menu"), r = at.getBoundingClientRect();
  m.innerHTML = items.map(([i, t], k) => `<button data-i="${k}"><i class="ti ${i}"></i>${esc(t)}</button>`).join("");
  m.classList.remove("hidden");
  m.style.left = Math.max(8, Math.min(innerWidth - m.offsetWidth - 12, r.right - m.offsetWidth)) + "px";
  m.style.top = (r.bottom + m.offsetHeight + 12 > innerHeight ? r.top - m.offsetHeight - 6 : r.bottom + 6) + "px";
  m.querySelectorAll("button").forEach((b) => b.onclick = () => { m.classList.add("hidden"); items[+b.dataset.i][2](); });
  setTimeout(() => document.addEventListener("click", () => m.classList.add("hidden"), { once: true }), 0);
}

// ---------- the link ----------
// a channel → its stream while it is on; anything else → a recording
function modeOf(text) {
  const t = text.trim().replace(/[?#].*$/, "").replace(/\/+$/, "");
  if (/twitch\.tv\/[A-Za-z0-9_]+$/i.test(t) && !/twitch\.tv\/(videos|directory|settings)$/i.test(t)) return "live";
  if (/kick\.com\/[\w-]+$/i.test(t) || /youtube\.com\/(@[^/]+|c\/[^/]+|channel\/[^/]+)(\/live|\/streams)?$/i.test(t)) return "live";
  return "vod";
}
const linkReady = (t) => kindOf(t) === "local" || /^(https?:\/\/)?[\w.-]+\.[a-z]{2,}\/\S{2,}/i.test(t.trim());
function onSrc() {
  const t = $("src").value.trim(), k = kindOf(t);
  $("srcIcon").className = "src-icon" + (k ? " k-" + k : "");
  $("srcIcon").innerHTML = `<i class="ti ${KIND_ICON[k] || "ti-link"}"></i>`;
  $("srcClear").classList.toggle("hidden", !t);
  clearTimeout(SU.srcT);
  if (!t) { if (SU.text) sourceClose(); srcState(); return; }
  if (t !== SU.text && linkReady(t)) SU.srcT = setTimeout(() => openSource(t), k === "local" ? 50 : 500);
}
$("src").addEventListener("input", onSrc);
$("src").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); $("go").click(); } });
$("srcClear").onclick = () => { $("src").value = ""; onSrc(); $("src").focus(); };
function setMode(m) { SU.mode = m; document.body.classList.toggle("live", m === "live" && document.body.classList.contains("setup")); goLabel(); rowsSync(); }
async function openSource(text, mode) {
  SU.text = text; SU.st = { stage: "resolve" };
  $("suFrom").value = ""; $("suTo").value = "";
  if (ED && ED.setup) { ED.zones = []; ED.camHand = false; }
  setMode(mode || modeOf(text)); srcState();
  await api("setup_open", text, SU.mode);
  clearTimeout(SU.timer); setupPoll();
}
function sourceClose() {
  clearTimeout(SU.timer); SU.text = ""; SU.st = null; setupBusy(""); setMode("vod");
  api("setup_close");
}
function setupBusy(text) {
  $("edBusy").classList.toggle("hidden", !text);
  if (text) $("edBusyText").textContent = text;
}
async function setupPoll() {
  if (!SU.text) return;
  const st = await api("setup_state");
  if (!SU.text || !st) return;
  const prev = SU.st || {};
  if (st.stage === "error" && SU.mode === "vod" && /ещё идёт/.test(st.error || "")) { openSource(SU.text, "live"); return; }
  SU.st = st;
  const ed = ED && ED.setup;
  if (ed && st.channel && !prev.channel) {
    if (st.channel.preset && st.channel.preset !== SU.style && PR.list.some((p) => p.id === st.channel.preset)) { styleTake(st.channel.preset, true); toast("У канала " + st.channel.name + " свой стиль: взял его", "ti-link", 3200); }
    if ((st.channel.look.zones || []).length) { ED.zones = clone(st.channel.look.zones); zonesDraw(); }
  }
  if (st.src && st.src.duration) $("suRangeNote").textContent = "Во всём видео, " + fmtDur(st.src.duration) + ". Можно задать часть: 1:20:00 — 2:00:00";
  if (ed && st.sample && !prev.sample) {
    const s = st.sample;
    SU.smp = { url: s.url, seg_start: 0, seg_end: s.len, start: 0, end: s.len, words: s.words || sampleWords(s.len), heard: s.heard || null, title: "Он реально это сделал", publish: {}, auto: st.auto };
    demoHeard(SU.smp);
    const cur = { ...SU.v, ...setupCollect() }, z = ED.zones;
    setupValues(cur); ED.zones = z; ED.frameFor = null; ZO.at = null; PV.t = 0;
    histReset(); openRow(ROW);
  }
  if (ed && st.auto && !prev.auto) { SU.smp.auto = st.auto; setLayout(ED.layout); ED.frameFor = null; pvRefresh(); stylePics(); rowsSync(); }
  srcState();
  if (ed) setupBusy({ resolve: "Открываю видео…", sample: SU.mode === "live" ? "Записываю кусок эфира для превью…" : "Скачиваю кусок для превью…" }[st.stage] || "");
  if (st.stage !== "ready" && st.stage !== "error") SU.timer = setTimeout(setupPoll, 500);
}
// one line under the link: what it is and what will happen
function srcState() {
  const st = SU.st, box = $("srcNote");
  box.className = "src-note" + (st && st.stage === "error" ? " bad" : "");
  if (!st) { box.textContent = "Twitch, YouTube, Kick, VK или файл: его можно перетащить сюда. По ссылке на канал нарежу стрим прямо во время эфира."; return; }
  if (st.stage === "error") { box.innerHTML = `<b>Видео не открылось.</b> ${esc(st.error)}`; return; }
  const s = st.src;
  if (!s) { box.innerHTML = st.note ? esc(st.note) + followLink() : "Открываю ссылку…"; bindFollow(); return; }
  box.innerHTML = `<b>${esc(s.title)}</b><span>${esc([s.channel, s.duration ? fmtDur(s.duration) : SU.mode === "live" ? "эфир идёт, клипы появятся во время стрима" : ""].filter(Boolean).join(", "))}</span>` + (st.note ? " " + esc(st.note) : "");
}
const followLink = () => SU.mode === "live" ? ' <button class="link" id="follow">Следить за каналом всегда</button>' : "";
function bindFollow() { const b = $("follow"); if (b) b.onclick = async () => { const t = SU.text; $("src").value = ""; onSrc(); showPage("streamers"); $("strUrl").value = t; $("strAdd").click(); }; }

// ---------- «Клипы» ----------
function fillMoments() {
  const v = SU.v;
  document.querySelectorAll("#et-moments [data-sk]").forEach((inp) => {
    const k = inp.dataset.sk;
    let val = v[k];
    if (inp.type === "checkbox") { inp.checked = !!val; return; }
    if (k === "live_every") val = String([3, 5, 10, 20].reduce((a, b) => Math.abs(b - (val || 5)) < Math.abs(a - (val || 5)) ? b : a));
    inp.value = val ?? "";
    if (inp.type === "range") paintRange(inp);
  });
  const cur = v.focus || "balanced";
  $("suFocus").innerHTML = Object.entries(INIT.focus).map(([k, f]) => `<button class="chip${k === cur ? " on" : ""}" data-f="${k}">${esc(f.name)}</button>`).join("") + (cur === "custom" ? '<button class="chip on">Своё</button>' : "");
  $("suFocusNote").textContent = FOCUS_NOTE[cur] || "";
  const hit = LENGTHS.findIndex(([, a, , b]) => a === +v.min_len && b === +v.max_len);
  $("suLen").innerHTML = LENGTHS.map(([n, a, , b], i) => `<button class="chip${i === hit ? " on" : ""}" data-i="${i}" title="${a}–${b} секунд">${n}</button>`).join("") + (hit < 0 ? `<button class="chip on">${v.min_len}–${v.max_len} с</button>` : "");
}
$("suFocus").addEventListener("click", (e) => {
  const b = e.target.closest("[data-f]");
  if (!b) return;
  SU.v.focus = b.dataset.f;
  for (const [k, val] of Object.entries(INIT.focus[b.dataset.f])) if (k !== "name") SU.v[k] = val;
  fillMoments(); dirty();
});
$("suLen").addEventListener("click", (e) => {
  const b = e.target.closest("[data-i]");
  if (!b) return;
  const [, a, t, m] = LENGTHS[+b.dataset.i];
  Object.assign(SU.v, { min_len: a, target_len: t, max_len: m }); fillMoments(); dirty();
});
document.querySelectorAll("#et-moments [data-sk]").forEach((inp) => inp.addEventListener("change", () => {
  const k = inp.dataset.sk;
  let val = inp.type === "checkbox" ? inp.checked : inp.value;
  if (inp.type === "number" || inp.type === "range" || k === "live_every") {
    val = parseFloat(val);
    if (isNaN(val)) { inp.value = SU.v[k]; return; }
    if (inp.min !== "" && inp.min !== undefined) val = Math.max(+inp.min, val);
    if (inp.max !== "" && inp.max !== undefined) val = Math.min(+inp.max, val);
  }
  SU.v[k] = val;
  if (W_KEYS.includes(k)) SU.v.focus = "custom";
  fillMoments(); dirty();
}));

// ---------- «Звук» ----------
function markSound() {
  if (!ED) return;
  $("sndLoud").innerHTML = Object.entries(INIT.loudness || {}).map(([k, n]) => `<button class="chip${k === (ED.loudness || "normal") ? " on" : ""}" data-v="${k}">${esc(n)}</button>`).join("");
  const bl = lookOf(ED.subs).bleep || "off";
  $("sndBleep").innerHTML = Object.entries(INIT.bleeps || {}).map(([k, n]) => `<button class="chip${k === bl ? " on" : ""}" data-v="${k}">${esc(n)}</button>`).join("");
}
$("sndLoud").addEventListener("click", (e) => { const b = e.target.closest(".chip"); if (b && ED) { ED.loudness = b.dataset.v; markSound(); dirty(); } });
$("sndBleep").addEventListener("click", (e) => { const b = e.target.closest(".chip"); if (b && ED) { ED.subs.sub_bleep = b.dataset.v; markSound(); edDesigner.sync(); dirty(); } });

// ---------- «Нарезать» ----------
function setupCheck(o) {
  const a = +o.min_len, t = +o.target_len, b = +o.max_len;
  if (!(a >= 5) || !(b <= 180) || !(a < b)) return "Длина клипа: от 5 до 180 секунд, минимум меньше максимума";
  if (!(t >= a && t <= b)) o.target_len = Math.round((a + b) / 2);
  return "";
}
function goLabel() {
  $("go").innerHTML = SU.mode === "live" ? '<i class="ti ti-broadcast"></i>Нарезать эфир'
    : QRUN ? '<i class="ti ti-playlist-add"></i>Добавить в очередь' : '<i class="ti ti-scissors"></i>Нарезать';
}
$("go").onclick = async () => {
  const text = $("src").value.trim();
  if (!text) { $("src").focus(); $("sourceBar").classList.add("need"); setTimeout(() => $("sourceBar").classList.remove("need"), 900); toast("Сначала вставь ссылку или выбери файл", "ti-link"); return; }
  if (text !== SU.text) SU.mode = modeOf(text);
  const o = setupCollect(), err = setupCheck(o);
  if (err) { toast(err, "ti-alert-triangle"); openRow("moments"); return; }
  const b = $("go"), live = SU.mode === "live", known = SU.st && SU.st.channel;
  // the webcam drawn by hand belongs to the channel: the next stream takes it by itself
  if (ED.camHand && known && o.layout !== "auto") {
    const look = {};
    for (const k of ["layout", "facecam", "face_x", "cam_share", "cam_pos", "cam_width", "game_zoom", "sep", "sep_color", "format", "split_share", "split_zoom", "split_x", "zones"]) look[k] = o[k];
    await api("setup_remember", look);
  }
  let r;
  b.disabled = true;
  try {
    if (live) r = await api("live_start", text, { preset: "", over: o });
    else {
      const from = parseTime($("suFrom").value), to = parseTime($("suTo").value);
      if (($("suFrom").value && from === null) || ($("suTo").value && to === null)) { toast("Время пиши так: 1:20:00", "ti-alert-triangle"); openRow("moments"); return; }
      r = await api("start", text, { clips: o.clips, chat: chatFile, from: from || 0, to: to || null, preset: "", over: o });
    }
  } finally { b.disabled = false; }
  if (r && r.error) { toast(r.error, "ti-alert-triangle"); return; }
  await keepNow(); pvStop(); introDone();
  $("src").value = ""; onSrc(); $("clearChat").click();
  $("scroll").scrollTo({ top: 0, behavior: "smooth" });
  if (live) { LIVE.clips = -1; showLive({ running: true, label: "Ищу эфир", recorded: 0, clips: 0 }); pollLive(); return; }
  if (r.queued) { toast("Добавлено в очередь", "ti-list-check"); renderQueue(await api("queue")); return; }
  startPolling();
};

// the first minutes: three steps under the link, until «Понятно» or the first run
function introDraw() { $("intro").classList.toggle("hidden", !S.intro); }
function introDone() { if (!S.intro) return; S.intro = false; introDraw(); api("save_settings", { intro: false }); }
$("introOk").onclick = introDone;
