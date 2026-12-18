"use strict";
// The live preview: the clip is played right from the source piece, cut, zoomed and titled the way ffmpeg will do it
// (montage.js has the plan). PV.t is the clip's own clock; the source video jumps between the plan's pieces and
// stands still while an ad is shown.
const PV = { mode: "live", sub: new SubPreview($("pvSubs")), raf: 0, on: false, t: 0, i: 0, last: 0, words: [], mv: [], titles: [],
             look: {}, plan: { pieces: [{ a: 0, b: 1, t: 0 }], dur: 1, teaser: 0, ad: null } };
function togglePlay(v) { v.paused ? v.play().catch(() => {}) : v.pause(); }

function pvMode(m) {
  pvStop();
  PV.mode = m;
  const live = m === "live";
  document.querySelectorAll("#pvMode button").forEach((b) => b.classList.toggle("on", b.dataset.m === m));
  $("edOut").classList.toggle("hidden", live); $("edOut").pause();
  for (const id of ["pvCanvas", "pvFx", "pvOv", "pvTitles"]) $(id).classList.toggle("hidden", !live);
  $("edPhone").classList.remove("playing");
  if (live) pvRefresh(); else { $("pvSubs").classList.add("hidden"); pvTime(); }
}
// «Проверить на 8 секундах»: the real montage of a short piece; any change of the settings brings the live preview back
const TEST = { on: false, timer: 0 };
function testLabel(t) { $("test8").querySelector("span").textContent = t; }
function testEnd(label) { clearTimeout(TEST.timer); TEST.on = false; testLabel(label || "Проверить на 8 секундах"); }
async function testRun() {
  if (TEST.on) { testEnd(); await api("test_stop"); return; }
  if (PV.mode === "final") { testEnd(); pvMode("live"); return; }
  pvStop();
  const c = edClip(), look = { ...setupCollect(), ...drawnLook() }, peak = c.heard && c.heard.peak, len = 8;
  // around the brightest moment, so that the effects are seen
  const a = Math.max(c.start, Math.min(c.end - len, (peak ?? (c.start + c.end) / 2) - len * 0.6));
  if (look.ret_scene === "random" || !look.ret_scene) look.ret_scene = ED.ret_scene;
  look.ret_seed = ED.ret_seed; look.ret_params = null;
  for (const k of Object.keys(look)) if (look[k] === null || k === "camX") delete look[k];
  const r = await api("test_start", { ...c, start: a, end: Math.min(c.end, a + len) }, look);
  if (r.error) { toast(r.error, "ti-alert-triangle"); return; }
  TEST.on = true; testLabel("Собираю… 0%");
  const tick = async () => {
    if (!TEST.on) return;
    const s = await api("test_state");
    if (!TEST.on) return;
    if (!s.done) { testLabel("Собираю… " + Math.round((s.progress || 0) * 100) + "%"); TEST.timer = setTimeout(tick, 500); return; }
    if (s.error) { testEnd(); toast("Не собралось: " + s.error, "ti-alert-triangle", 6000); return; }
    testEnd("Вернуться к настройке");
    if (!ED || !ED.setup) return;
    $("edOut").src = s.url; pvMode("final"); $("edOut").play().catch(() => {});
  };
  tick();
}
$("test8").onclick = testRun;
document.querySelectorAll("#pvMode button").forEach((b) => b.onclick = () => ED && pvMode(b.dataset.m));

// what the preview draws: «Сам решит» shows what the channel remembered or what was found in the piece
function autoLook() {
  const ch = SU.st && SU.st.channel && SU.st.channel.look;
  if (ch && ch.layout) return { face_x: 0.5, ...ch };
  const a = SU.smp && SU.smp.auto;
  return a && a.layout ? a : { layout: "blur", facecam: null, face_x: 0.5 };
}
const effLayout = () => ED.layout === "auto" ? autoLook().layout : ED.layout;
function drawnLook() {
  const o = lookChanges();
  if (ED.layout === "auto") { const a = autoLook(); o.layout = a.layout; o.facecam = a.facecam; o.face_x = a.face_x ?? 0.5; }
  return o;
}
// a change of the frame by hand turns «Сам решит» into what it showed
function adoptAuto() {
  ED.camHand = true;
  if (ED.layout !== "auto") return;
  const a = autoLook();
  ED.facecam = a.facecam ? { ...a.facecam } : ED.facecam; ED.face_x = a.face_x ?? ED.face_x;
  setLayout(a.layout);
}

// the clip as montage.js needs it
function edClip() {
  return { ...ED.c, start: ED.start, end: ED.end, words: ED.words, title: ED.setup ? ED.c.title : $("edTitle").value.trim() || ED.c.title };
}
const srcNow = () => $("pvSrc").currentTime + ED.c.seg_start;
function pvRefresh() {
  if (!ED) return;
  const c = edClip(), look = drawnLook(), mode = lookOf(ED.subs).censor || "off", src = srcNow(), was = PV.plan.pieces[PV.i];
  PV.look = look;
  PV.plan = MONT.plan(c, ED);
  PV.words = MONT.words(ED.words, PV.plan);
  PV.mv = MONT.moves(c, ED, PV.plan);
  PV.titles = MONT.titles(c, { ...ED, layout: effLayout() }, PV.plan, frameH(ED), (t) => mode === "off" ? t : t.split(" ").map((w) => censorWord(w, mode)).join(" "));
  // the edit changed: stay at the same second of the source
  const t = MONT.toOut(PV.plan, src, !!(was && was.teaser)) ?? MONT.toOut(PV.plan, src);
  PV.t = Math.min(PV.plan.dur - 0.01, Math.max(0, t ?? PV.t));
  PV.i = MONT.pieceAt(PV.plan, PV.t);
  $("pvSeek").max = PV.plan.dur.toFixed(2);
  PV.sub.setLook(lookOf(ED.subs), look);
  PV.sub.setWords(PV.words, 0, PV.plan.dur);
  const live = PV.mode === "live";
  $("pvSubs").classList.toggle("hidden", !live || !$("sbOn").checked);
  ovRender();
  pvDraw();
  if (live && t === null) pvSeek(PV.t);
}

// casino banners and the like, hidden on the source before the frame is put together (montage.zones)
const ZN = { c: document.createElement("canvas"), s: document.createElement("canvas") };
function zoned(v) {
  const zs = ED.zones || [], W = v.videoWidth, H = v.videoHeight;
  if (!zs.length || !W) return v;
  const k = Math.min(1, 1280 / W), c = ZN.c, s = ZN.s;
  if (c.width !== Math.round(W * k)) { c.width = Math.round(W * k); c.height = Math.round(H * k); }
  const x = c.getContext("2d");
  x.drawImage(v, 0, 0, c.width, c.height);
  for (const z of zs) {
    const r = [z.x * c.width, z.y * c.height, z.w * c.width, z.h * c.height];
    if (z.mode === "black") { x.fillStyle = "#000"; x.fillRect(...r); continue; }
    const sw = Math.max(2, Math.min(16, z.w * W / 24 | 0)), sh = Math.max(2, Math.min(16, z.h * H / 24 | 0));
    s.width = sw; s.height = sh;
    const q = s.getContext("2d"); q.imageSmoothingQuality = "high";
    q.drawImage(v, z.x * W, z.y * H, z.w * W, z.h * H, 0, 0, sw, sh);
    x.imageSmoothingQuality = "high"; x.drawImage(s, 0, 0, sw, sh, ...r);
  }
  return c;
}

function pvDraw() {
  if (!ED || PV.mode !== "live") return;
  const v = $("pvSrc"), t = PV.t, lay = effLayout(), cv = $("pvCanvas"), fx = $("pvFx");
  if (lay === "split") syncSplit(t, PV.on); else if (!$("pvSplit").paused) $("pvSplit").pause();
  const bg = lay === "retention" ? syncRet(t) : $("pvSplit");
  const path = ED.follow && ED.c.track && ED.c.track.p;
  PV.look.camX = path && path.length ? trackAt(path, srcNow()) : undefined;
  drawLayout(cv, zoned(v), lay, PV.look, bg, MONT.moveAt(PV.mv, t));
  if (fx.height !== cv.height) fx.height = cv.height;
  cv.style.filter = MONT.drawFx(fx, ED, PV.plan, t);
  PV.sub.draw(t);
  ovTimes(t);
  bleepPreview(v);
  musicPreview(t);
  pvTime();
}
// «запикать мат»: the preview goes quiet on the swear words (the beep itself is in the made clip)
function bleepPreview(v) {
  const mode = lookOf(ED.subs || {}).bleep;
  if (!mode || mode === "off") { if (v.dataset.bleeped) { v.muted = false; delete v.dataset.bleeped; } return; }
  const abs = srcNow();
  const on = ED.words.some((w) => abs >= w.s - 0.04 && abs <= w.e + 0.04 && SWEAR.test(String(w.w).toLowerCase()));
  if (on !== !!v.dataset.bleeped) { v.muted = on; if (on) v.dataset.bleeped = 1; else delete v.dataset.bleeped; }
}
async function musicLoad() {
  const m = $("pvMusic"), p = ED && ED.music || "";
  if (m.dataset.for === p) return;
  m.dataset.for = p; m.pause();
  if (!p) { m.removeAttribute("src"); return; }
  const u = await api("music_url", p);
  if (m.dataset.for === p && u) { m.src = u; pvDraw(); }
}
function musicPreview(t) {
  const m = $("pvMusic");
  if ((m.dataset.for || "") !== (ED.music || "")) musicLoad();
  if (!ED.music || !m.getAttribute("src")) return;
  const talk = PV.words.some((w) => t >= w.s - 0.1 && t <= w.e + 0.25);
  m.volume = Math.min(1, ED.music_vol * (talk ? 0.45 : 1));
  if (PV.on && m.paused) { m.currentTime = m.duration ? t % m.duration : 0; m.play().catch(() => {}); }
  if (!PV.on && !m.paused) m.pause();
}
function pvTime() {
  if (!ED) return;
  const s = $("pvSeek"), live = PV.mode === "live", v = $("edOut");
  const t = live ? PV.t : v.currentTime, d = live ? PV.plan.dur : v.duration || 0;
  $("pvTime").textContent = fmt(t) + " / " + fmt(d);
  if (!live) s.max = d || 1;
  if (document.activeElement !== s || PV.on || !v.paused) s.value = t;
  s.style.setProperty("--p", (d ? t / d * 100 : 0) + "%");
}

// the main screen at rest shows a moment with words: the style of the subtitles is seen without playing
function restT() { const w = ED.setup && PV.words.find((x) => x.s >= 0 && x.e - x.s > 0.1); return w ? (w.s + w.e) / 2 : 0; }
function pvSeek(t) {
  PV.t = Math.min(PV.plan.dur - 0.01, Math.max(0, t));
  PV.i = MONT.pieceAt(PV.plan, PV.t);
  const p = PV.plan.pieces[PV.i], v = $("pvSrc");
  const want = p.a - ED.c.seg_start + ("len" in p ? 0 : PV.t - p.t);
  if (Math.abs(v.currentTime - want) > 0.03) v.currentTime = Math.max(0, want); else if (!PV.on) pvDraw();
  if (PV.on) { if ("len" in p) v.pause(); else if (v.paused) v.play().catch(() => {}); }
}
function pvPlay() {
  if (!ED || PV.on) return;
  PV.on = true; PV.last = performance.now();
  $("edPhone").classList.add("playing");
  pvSeek(PV.t >= PV.plan.dur - 0.05 ? 0 : PV.t);
  if (!PV.raf) PV.raf = requestAnimationFrame(pvLoop);
}
function pvStop() {
  if (!PV.on) return;
  PV.on = false;
  $("edPhone").classList.remove("playing");
  for (const id of ["pvSrc", "pvSplit", "pvMusic"]) $(id).pause();
  document.querySelectorAll("#edPhone .ov-item video").forEach((x) => x.pause());
  if (PV.raf) { cancelAnimationFrame(PV.raf); PV.raf = 0; }
  if (ED) pvDraw();
}
function pvLoop(now) {
  PV.raf = 0;
  if (!ED || !PV.on || PV.mode !== "live") return;
  const v = $("pvSrc"), p = PV.plan.pieces[PV.i], dt = Math.min(0.2, (now - PV.last) / 1000);
  PV.last = now;
  let next = false;
  if ("len" in p) { PV.t += dt; next = PV.t >= p.t + p.len; }
  else if (!v.seeking) { const s = srcNow(); PV.t = Math.max(p.t, p.t + s - p.a); next = s >= p.b - 0.012 || v.ended; }
  if (next) {
    const n = PV.plan.pieces[PV.i + 1];
    if (!n) { if (ED.setup) pvSeek(0); else { PV.t = PV.plan.dur - 0.01; pvStop(); pvSeek(0); return; } }
    else {
      PV.i++; PV.t = n.t;
      const want = n.a - ED.c.seg_start;
      if (Math.abs(v.currentTime - want) > 0.04) v.currentTime = want;
      if ("len" in n) v.pause(); else if (v.paused) v.play().catch(() => {});
    }
  }
  if (!v.seeking || "len" in p) pvDraw();
  PV.raf = requestAnimationFrame(pvLoop);
}
function playPreview() {
  if (!ED) return;
  if (PV.mode !== "live") { togglePlay($("edOut")); return; }
  PV.on ? pvStop() : pvPlay();
}
$("pvSrc").addEventListener("loadeddata", () => { if (ED) { pvSeek(PV.t || restT()); pvDraw(); stylePics(); } });
$("pvSrc").addEventListener("seeked", () => { if (!PV.on) pvDraw(); });
$("pvSplit").addEventListener("loadeddata", pvDraw);
$("pvSplit").addEventListener("seeked", () => { if (!PV.on) pvDraw(); });
$("pvCanvas").onclick = $("pvFx").onclick = $("edPlay").onclick = playPreview;
$("edOut").onclick = () => togglePlay($("edOut"));
$("edOut").addEventListener("play", () => $("edPhone").classList.add("playing"));
$("edOut").addEventListener("pause", () => $("edPhone").classList.remove("playing"));
$("edOut").addEventListener("timeupdate", pvTime);
$("edOut").addEventListener("loadedmetadata", pvTime);
$("pvSeek").addEventListener("input", (e) => { if (PV.mode === "live") pvSeek(+e.target.value); else $("edOut").currentTime = +e.target.value; });
$("pvSeek").addEventListener("change", (e) => e.target.blur());
dragPosition($("pvSubs"), (y) => { if (!ED) return; ED.subs.sub_pos = y; edDesigner.sync(); dirty(); });
$("safeBtn").onclick = () => { $("safeBtn").classList.toggle("on", !$("pvSafe").classList.toggle("hidden")); };

// the split background follows the clip: render.py starts it at split_offset and loops it
function syncSplit(t, playing) {
  const b = $("pvSplit");
  if (!b.duration || !isFinite(b.duration)) return;
  const want = (ED.split_offset + Math.max(0, t)) % b.duration;
  if (Math.abs(b.currentTime - want) > (playing ? 0.35 : 0.05)) b.currentTime = want;
  if (playing && b.paused) b.play().catch(() => {});
  if (!playing && !b.paused) b.pause();
}

// ---------- what lies over the picture: the user's text and pictures, the title, «Часть N», the ad
function ovItem(o, k) {
  const d = el("div", "ov-item");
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
    if (m.tagName === "VIDEO") { m.muted = o.id !== "ad" || !MONT.adOf(ED)?.sound; m.loop = true; m.playsInline = true; m.preload = "auto"; }
    ovKeyed(o).then((u) => { m.src = u; });
    d.appendChild(m);
  }
  return d;
}
function ovRender() {
  if (!ED) return;
  const k = $("edPhone").clientWidth / 1080;
  for (const [id, list] of [["pvOv", ED.overlays], ["pvTitles", PV.titles]]) {
    const lay = $(id), key = JSON.stringify([list, k]);
    if (lay.dataset.key === key) { lay.querySelectorAll(".ov-item").forEach((d) => d.classList.toggle("sel", id === "pvOv" && +d.dataset.i === OV.sel)); continue; }
    lay.dataset.key = key; lay.innerHTML = "";
    list.forEach((o, i) => {
      const d = ovItem(o, k);
      d.dataset.i = i;
      if (id === "pvOv") d.classList.toggle("sel", i === OV.sel); else if (["part", "mark", "ask"].includes(o.id)) d.style.pointerEvents = "none";
      lay.appendChild(d);
    });
  }
  ovTimes();
}
function ovTimes(t = PV.t) {
  if (!ED) return;
  for (const [id, list] of [["pvOv", ED.overlays], ["pvTitles", PV.titles]]) $(id).querySelectorAll(".ov-item").forEach((d) => {
    const o = list[+d.dataset.i], off = !o || t < (+o.start || 0) - 0.01 || (+o.end > +o.start && t > +o.end), v = d.querySelector("video");
    d.style.visibility = off ? "hidden" : "";
    if (!v) return;
    if (off || !PV.on) { if (!v.paused) v.pause(); if (off && v.currentTime) v.currentTime = 0; }
    else if (v.paused) v.play().catch(() => {});
  });
}
// the title and the ad are moved right in the preview too
$("pvTitles").addEventListener("mousedown", (e) => {
  const d = e.target.closest(".ov-item"), o = d && PV.titles[+d.dataset.i];
  if (!o || !ED) return;
  e.preventDefault(); e.stopPropagation();
  const box = $("pvTitles").getBoundingClientRect(), y0 = e.clientY, oy = o.y;
  let y = oy;
  const move = (ev) => { y = Math.round(Math.min(0.94, Math.max(0.04, oy + (ev.clientY - y0) / box.height)) * 100) / 100; d.style.top = y * 100 + "%"; };
  const up = () => {
    window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up);
    if (y === oy) return;
    if (o.id === "hook") ED.hook_y = y; else ED.ad = { ...ED.ad, y };
    mkSync(); dirty();
  };
  window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
});
$("pvTitles").addEventListener("wheel", (e) => {
  const d = e.target.closest(".ov-item"), o = d && PV.titles[+d.dataset.i];
  if (!o || !ED) return;
  e.preventDefault();
  const s = e.deltaY < 0 ? 1 : -1;
  if (o.id === "hook") ED.hook_size = Math.min(110, Math.max(36, ED.hook_size + 2 * s));
  else ED.ad = { ...ED.ad, w: Math.round(Math.min(1.2, Math.max(0.2, o.w + 0.02 * s)) * 100) / 100 };
  mkSync(); dirty();
}, { passive: false });
window.addEventListener("resize", () => { if (ED && PV.mode === "live") { ovRender(); pvDraw(); } });
