"use strict";
// The pages beside the main screen: watched channels, the plan of publishing, the animations, the search in the
// settings, marking several clips in the library.

async function pagesCount() {
  const [s, p] = await Promise.all([api("streamers"), api("publish_plan")]);
  $("strCount").textContent = s.list.filter((x) => x.on).length || "";
  const ask = new Set(p.posts.filter((x) => x.hold).map((x) => x.file)).size;
  $("pubCount").textContent = ask || ""; $("pubCount").classList.toggle("hot", !!ask);
}

// ---------- «Стримеры» ----------
const STR = { data: null, timer: 0, open: "" };
async function loadStreamers() { drawStreamers(await api("streamers")); pollStreamers(); }
function pollStreamers() {
  clearTimeout(STR.timer);
  STR.timer = setTimeout(async () => {
    if (!$("page-streamers").classList.contains("on")) return;
    if (!$("strList").contains(document.activeElement)) drawStreamers(await api("streamers"));
    pollStreamers();
  }, 2500);
}
const ago = (t) => { const m = Math.round((Date.now() / 1000 - t) / 60); return !t ? "" : m < 1 ? "только что" : m < 60 ? plural(m, "минуту", "минуты", "минут") + " назад" : plural(Math.round(m / 60), "час", "часа", "часов") + " назад"; };
function drawStreamers(d) {
  STR.data = d;
  $("strAutostart").checked = d.autostart;
  $("strOpts").classList.toggle("hidden", !d.list.length);
  $("strCount").textContent = d.list.filter((x) => x.on).length || "";
  const key = JSON.stringify([d.list, STR.open]);
  if ($("strList").dataset.key === key) return;
  $("strList").dataset.key = key;
  const opt = (list, v) => list.map(([k, n]) => `<option value="${esc(k)}"${String(k) === String(v) ? " selected" : ""}>${esc(n)}</option>`).join("");
  $("strList").innerHTML = d.list.map((s) => {
    const open = STR.open === s.id, style = d.presets.find((p) => p.id === s.preset);
    return `<div class="str${s.on ? "" : " off"}${open ? " open" : ""}" data-id="${s.id}">
      <div class="str-h"><span class="src-icon k-${s.kind}"><i class="ti ${KIND_ICON[s.kind]}"></i></span>
        <button class="str-n" data-a="open"><b>${esc(s.name)}</b><span class="${s.error ? "bad" : ""}">${esc(s.error || s.status)}${s.busy ? "" : s.checked && s.on ? ", смотрел " + ago(s.checked) : ""}</span></button>
        <span class="str-v">${s.mode === "live" ? "во время эфира" : "после стрима"}, ${style ? "«" + esc(style.name) + "»" : "обычный стиль"}</span>
        <label class="switch" title="${s.on ? "Следит" : "Выключен"}"><input type="checkbox" data-k2="on"${s.on ? " checked" : ""}><span></span></label>
        <button class="icon-btn" data-a="open" title="Настроить"><i class="ti ti-chevron-down chev"></i></button></div>
      ${open ? `<div class="str-b">
        <div class="row-s"><div><b>Когда резать</b><small>${s.kind === "kick" ? "Kick не отдаёт список записей, поэтому только во время эфира" : "После стрима клипы выбираются из всей записи, во время эфира выходят раньше всех"}</small></div>
          <div class="chips">${s.kind === "kick" ? "" : `<button class="chip${s.mode === "vod" ? " on" : ""}" data-mode="vod">После стрима</button>`}<button class="chip${s.mode === "live" ? " on" : ""}" data-mode="live">Во время эфира</button></div></div>
        <div class="row-s"><div><b>Стиль клипов</b></div><div class="select"><select data-k2="preset">${opt([["", "Как на главном экране"], ...d.presets.map((p) => [p.id, p.name])], s.preset)}</select></div></div>
        ${s.mode === "vod" ? `<div class="row-s"><div><b>Клипов с одного стрима</b></div><div class="select"><select data-k2="clips">${opt([[0, "Как в стиле"], ...[3, 5, 8, 10, 15, 20].map((n) => [n, n])], s.clips)}</select></div></div>` : ""}
        <div class="row-s"><div><b>Когда клипы готовы</b></div><div class="select"><select data-k2="publish">${opt([["", "Как на странице «Публикация»"], ["off", "Ничего не делать"], ["ask", "Предложить мне"], ["auto", "Выложить самому"]], s.publish)}</select></div></div>
        <div class="row-btns"><button class="btn quiet sm" data-a="check"><i class="ti ti-refresh"></i>Проверить сейчас</button><button class="btn quiet sm" data-a="del"><i class="ti ti-trash"></i>Убрать канал</button></div>
      </div>` : ""}</div>`;
  }).join("") || `<div class="empty small"><i class="ti ti-broadcast"></i><h3>Пока ни одного канала</h3><p>Вставь ссылку выше. Старые стримы не трону: начну со следующего.</p></div>`;
}
async function strSet(id, ch) { drawStreamers(await api("streamer_set", id, ch)); }
$("strList").addEventListener("click", async (e) => {
  const row = e.target.closest(".str"), a = e.target.closest("[data-a]"), m = e.target.closest("[data-mode]");
  if (!row) return;
  const id = row.dataset.id, s = STR.data.list.find((x) => x.id === id);
  if (m) { strSet(id, { mode: m.dataset.mode }); return; }
  if (!a) return;
  if (a.dataset.a === "open") { STR.open = STR.open === id ? "" : id; drawStreamers(STR.data); }
  if (a.dataset.a === "check") { await api("streamer_check", id); toast("Проверяю канал", "ti-refresh"); loadStreamers(); }
  if (a.dataset.a === "del" && await ask("Убрать канал «" + s.name + "»?", "ClipForge перестанет за ним следить. Готовые клипы останутся.", "Убрать")) drawStreamers(await api("streamer_remove", id));
});
$("strList").addEventListener("change", (e) => {
  const k = e.target.dataset.k2, row = e.target.closest(".str");
  if (!k) return;
  e.target.blur();
  strSet(row.dataset.id, { [k]: k === "on" ? e.target.checked : k === "clips" ? +e.target.value : e.target.value });
});
async function strAdd() {
  const t = $("strUrl").value.trim();
  if (!t) { $("strUrl").focus(); return; }
  const r = await api("streamer_add", t);
  if (r.error) { toast(r.error, "ti-alert-triangle", 5000); return; }
  $("strUrl").value = ""; strIcon(); STR.open = r.list[r.list.length - 1].id; drawStreamers(r); pollStreamers();
}
const strIcon = () => { const k = kindOf($("strUrl").value); $("strIcon").className = "src-icon" + (k ? " k-" + k : ""); $("strIcon").innerHTML = `<i class="ti ${KIND_ICON[k] || "ti-link"}"></i>`; };
$("strAdd").onclick = strAdd;
$("strUrl").addEventListener("input", strIcon);
$("strUrl").addEventListener("keydown", (e) => { if (e.key === "Enter") strAdd(); });
$("strAutostart").addEventListener("change", async (e) => { e.target.checked = await api("autostart", e.target.checked); toast(e.target.checked ? "Буду запускаться вместе с Windows" : "Автозапуск выключен", "ti-check"); });

// ---------- «Публикация» ----------
const CAL = { mode: "week", at: new Date(), posts: [], timer: 0 };
const PUB_NOTE = { off: "Клипы просто лежат в «Клипах»", ask: "Лучшие клипы появятся здесь: посмотришь и одним нажатием отправишь в план", auto: "Лучшие клипы сразу уходят в план, без вопросов" };
function pubTab(name) {
  document.querySelectorAll("#pubTabs button").forEach((b) => b.classList.toggle("on", b.dataset.pt === name));
  $("pub-plan").classList.toggle("on", name === "plan"); $("pub-acc").classList.toggle("on", name === "acc");
}
document.querySelectorAll("#pubTabs button").forEach((b) => b.onclick = () => pubTab(b.dataset.pt));
document.querySelectorAll("[data-pubtab]").forEach((b) => b.onclick = () => pubTab(b.dataset.pubtab));
async function loadPublish(d) {
  clearTimeout(CAL.timer);
  if (!d) { await loadPub(); tgDraw(await api("tg_status")); }
  d = d || await api("publish_plan");
  CAL.posts = d.posts;
  const mode = S.pub_mode || "off", any = Object.keys(PLAT).some(pubReady) || (TG.st && TG.st.connected);
  $("pubNoAcc").classList.toggle("hidden", any);
  document.querySelectorAll("#pubMode .chip").forEach((b) => b.classList.toggle("on", b.dataset.v === mode));
  $("pubModeNote").textContent = PUB_NOTE[mode];
  $("pubRulesSum").textContent = `Сколько и когда: ${S.auto_pub === "all" ? "все клипы" : "лучшие " + S.auto_pub_count} с нарезки, ${paceWord()} в день, с ${S.pub_from}:00 до ${S.pub_to}:00`;
  $("autoCount").classList.toggle("hidden", S.auto_pub === "all");
  const hold = d.posts.filter((p) => p.hold).sort((a, b) => (a.when || "") < (b.when || "") ? -1 : 1);
  $("pubAskBlock").classList.toggle("hidden", !hold.length);
  const files = [...new Set(hold.map((p) => p.file))], askCard = (list) => { const p = list[0]; return `<div class="pcard" data-id="${p.id}"><div class="media" data-a="play"><img src="${p.thumb}" alt=""><i class="ti ti-player-play-filled"></i></div>
    <b title="${esc(p.title)}">${esc(p.title)}</b>${list.map((x) => `<button class="p-when" data-id="${x.id}" data-a="when" title="Изменить время"><i class="ti ${list.length > 1 ? (PLAT[Object.keys(x.targets)[0]] || [])[1] : "ti-clock"}"></i>${esc(dayTime(x.when))}</button>`).join("")}
    <div class="row-btns"><button class="btn gold sm" data-a="yes">Выложить</button><button class="icon-btn" data-a="edit" title="Поправить клип и тексты"><i class="ti ti-adjustments-horizontal"></i></button><button class="icon-btn" data-a="no" title="Не публиковать"><i class="ti ti-x"></i></button></div></div>`; };
  $("pubAsk").innerHTML = files.map((f) => askCard(hold.filter((p) => p.file === f))).join("");
  const bad = d.posts.filter((p) => Object.values(p.targets).some((t) => t.state === "error"));
  $("pubErrBlock").classList.toggle("hidden", !bad.length);
  $("pubErr").innerHTML = bad.map((p) => `<div class="post-item" data-id="${p.id}"><b>${esc(p.title)}</b>${Object.entries(p.targets).filter(([, t]) => t.state === "error").map(([k, t]) => `<span class="pi-t error">${(PLAT[k] || [k])[0]}: ${esc(t.error)}</span>`).join("")}<span class="pi-x"><button class="btn quiet sm" data-a="retry">Ещё раз</button><button class="icon-btn" data-a="no" title="Убрать"><i class="ti ti-x"></i></button></span></div>`).join("");
  $("pubCount").textContent = files.length || ""; $("pubCount").classList.toggle("hot", !!hold.length);
  drawCal();
  if (d.posts.some((p) => !p.hold && Object.values(p.targets).some((t) => t.state === "pending" || t.state === "uploading")))
    CAL.timer = setTimeout(async () => { if ($("page-publish").classList.contains("on") && !CAL.drag) loadPublish(await api("publish_plan")); }, 2500);
}
// posts a day: one number, or one for each platform
function paceWord() {
  const tg = (S.auto_pub_targets || ["youtube"]).filter((k) => PLAT[k]), n = tg.map((k) => tg.length > 1 && (S.pub_pace || {})[k] || S.pub_per_day);
  return new Set(n).size < 2 ? n[0] || S.pub_per_day : tg.map((k, i) => PLAT[k][0] + " " + n[i]).join(", ");
}
const dayTime = (w) => w ? new Date(w).toLocaleString("ru", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "сразу";
const dayKey = (d) => d.getFullYear() + "-" + (d.getMonth() + 1) + "-" + d.getDate();
function drawCal() {
  const now = new Date(), first = new Date(CAL.at), week = CAL.mode === "week";
  first.setHours(0, 0, 0, 0);
  if (!week) first.setDate(1);
  first.setDate(first.getDate() - (first.getDay() + 6) % 7);
  const last = new Date(CAL.at.getFullYear(), CAL.at.getMonth() + 1, 0), n = week ? 7 : Math.ceil((Math.round((last - first) / 864e5) + 1) / 7) * 7;
  const days = [...Array(n)].map((_, i) => { const d = new Date(first); d.setDate(d.getDate() + i); return d; });
  const end = days[n - 1], mon = (d) => d.toLocaleString("ru", { month: "long" });
  $("calTitle").textContent = week ? (first.getMonth() === end.getMonth() ? `${first.getDate()}–${end.getDate()} ${end.toLocaleString("ru", { day: "numeric", month: "long" }).split(" ")[1]}` : first.toLocaleString("ru", { day: "numeric", month: "long" }) + " – " + end.toLocaleString("ru", { day: "numeric", month: "long" }))
    : mon(CAL.at).replace(/^./, (c) => c.toUpperCase()) + " " + CAL.at.getFullYear();
  const by = {};
  for (const p of CAL.posts) { const d = new Date(p.when || p.created * 1000); (by[dayKey(d)] = by[dayKey(d)] || []).push({ ...p, d }); }
  document.querySelectorAll("#calMode button").forEach((b) => b.classList.toggle("on", b.dataset.m === CAL.mode));
  $("cal").className = "cal " + CAL.mode;
  $("cal").innerHTML = days.map((d) => {
    const list = (by[dayKey(d)] || []).sort((a, b) => a.d - b.d);
    return `<div class="day${dayKey(d) === dayKey(now) ? " today" : ""}${d < now && dayKey(d) !== dayKey(now) ? " past" : ""}${!week && d.getMonth() !== CAL.at.getMonth() ? " other" : ""}" data-d="${d.getTime()}">
      <span class="dh">${week ? d.toLocaleString("ru", { weekday: "short" }) + " " : ""}${d.getDate()}</span>${list.map((p) => {
        const st = Object.values(p.targets).map((t) => t.state), cls = p.hold ? "hold" : st.includes("error") ? "error" : st.some((x) => x === "pending" || x === "uploading") ? "wait" : "ok";
        return `<button class="ev ${cls}" data-id="${p.id}" ${p.hold ? 'draggable="true"' : ""} title="${esc(p.title)}&#10;${p.hold ? "Ждёт твоего решения, можно перетащить" : Object.entries(p.targets).map(([k, t]) => (PLAT[k] || [k])[0] + ": " + (PST[t.state] || t.state)).join(", ")}">${p.thumb ? `<img src="${p.thumb}" alt="">` : ""}<span><i>${p.d.toLocaleTimeString("ru", { hour: "2-digit", minute: "2-digit" })}</i>${esc(p.title)}</span></button>`;
      }).join("")}</div>`;
  }).join("");
}
const calStep = (k) => { const d = new Date(CAL.at); if (CAL.mode === "week") d.setDate(d.getDate() + 7 * k); else { d.setDate(1); d.setMonth(d.getMonth() + k); } CAL.at = d; drawCal(); };
$("calPrev").onclick = () => calStep(-1);
$("calNext").onclick = () => calStep(1);
$("calNow").onclick = () => { CAL.at = new Date(); drawCal(); };
document.querySelectorAll("#calMode button").forEach((b) => b.onclick = () => { CAL.mode = b.dataset.m; drawCal(); });
async function pubDo(r) { r = await r; if (r && r.error) { toast(r.error, "ti-alert-triangle", 5000); return false; } await loadPublish(r); return true; }
$("cal").addEventListener("dragstart", (e) => { const b = e.target.closest(".ev"); if (b) { CAL.drag = b.dataset.id; e.dataTransfer.setData("text/plain", b.dataset.id); } });
$("cal").addEventListener("dragend", () => { CAL.drag = null; document.querySelectorAll(".day.over").forEach((x) => x.classList.remove("over")); });
$("cal").addEventListener("dragover", (e) => { const d = e.target.closest(".day"); if (!CAL.drag) return; document.querySelectorAll(".day.over").forEach((x) => x !== d && x.classList.remove("over")); if (d) d.classList.add("over"); });
$("cal").addEventListener("drop", (e) => {
  const day = e.target.closest(".day"), p = CAL.posts.find((x) => x.id === CAL.drag);
  if (!day || !p) return;
  const t = new Date(p.when || Date.now() + 36e5), d = new Date(+day.dataset.d);
  d.setHours(t.getHours(), t.getMinutes(), 0, 0);
  CAL.drag = null; pubDo(api("publish_move", p.id, d.toISOString()));
});
$("cal").addEventListener("click", (e) => {
  const b = e.target.closest(".ev"), p = b && CAL.posts.find((x) => x.id === b.dataset.id);
  if (!p) return;
  const url = Object.values(p.targets).map((t) => t.url).find(Boolean);
  menu(b, [p.url && ["ti-adjustments-horizontal", "Открыть клип", () => openEditor(p.folder, p.clip_id)], url && ["ti-external-link", "Посмотреть на площадке", () => api("open_link", url)],
    p.hold && ["ti-check", "Выложить по плану", () => pubDo(api("publish_approve", [p.id]))], p.hold && ["ti-clock", "Изменить время", () => pubWhen(p)],
    ["ti-x", p.hold ? "Не публиковать" : "Убрать из списка", () => pubDo(api("publish_reject", [p.id]))]].filter(Boolean));
});
async function pubWhen(p) {
  const d = new Date(p.when || Date.now() + 36e5), v = await ask("Когда выложить?", p.title, "Готово", false, new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 16), "datetime-local");
  if (v) pubDo(api("publish_move", p.id, new Date(v).toISOString()));
}
for (const id of ["pubAsk", "pubErr"]) $(id).addEventListener("click", (e) => {
  const a = e.target.closest("[data-a]"), row = e.target.closest("[data-id]"), p = row && CAL.posts.find((x) => x.id === row.dataset.id);
  if (!a || !p) return;
  const k = a.dataset.a, all = p.hold ? CAL.posts.filter((x) => x.hold && x.file === p.file).map((x) => x.id) : [p.id];   // one clip, all its platforms
  if (k === "yes") pubDo(api("publish_approve", all)).then((ok) => ok && toast("В плане: " + dayTime(p.when), "ti-check"));
  if (k === "no") pubDo(api("publish_reject", all));
  if (k === "retry") api("publish_retry", p.id).then(() => loadPublish());
  if (k === "edit") openEditor(p.folder, p.clip_id);
  if (k === "when") pubWhen(p);
  if (k === "play") { const v = a.querySelector("video"); if (v) { togglePlay(v); return; } const n = el("video"); n.src = p.url; n.loop = true; a.appendChild(n); a.classList.add("on"); n.play(); }
});
$("pubAskAll").onclick = async () => { const hold = CAL.posts.filter((p) => p.hold); if (await pubDo(api("publish_approve", hold.map((p) => p.id)))) toast("Все в плане: " + new Set(hold.map((p) => p.file)).size, "ti-check"); };
$("pubAskNone").onclick = async () => { if (await ask("Не публиковать ни один?", "Клипы останутся в «Клипах».", "Убрать все")) pubDo(api("publish_reject", CAL.posts.filter((p) => p.hold).map((p) => p.id))); };
$("pubMode").addEventListener("click", async (e) => {
  const b = e.target.closest(".chip");
  if (!b) return;
  S.pub_mode = b.dataset.v;
  await api("save_settings", { pub_mode: S.pub_mode }); loadPublish();
});
$("pubRules").addEventListener("change", () => setTimeout(() => loadPublish(), 60));

// the user's Telegram bot
const TG = { st: null, timer: 0 };
function tgDraw(st) {
  TG.st = st;
  $("tgStatus").textContent = st.connected ? `Подключён: @${st.bot}, чат ${st.chat}` : st.token ? "Осталось отправить боту код" : "Готовые клипы приходят в чат, а ссылку на стрим можно прислать боту";
  if (st.error) $("tgStatus").textContent = st.error;
  $("tgPair").classList.toggle("hidden", !st.code); $("tgCode").textContent = st.code;
  $("tgLink").textContent = "@" + st.bot; $("tgLink").dataset.link = "https://t.me/" + st.bot;
  for (const id of ["tgToken", "tgConnect"]) $(id).classList.toggle("hidden", st.token);
  $("tgOff").classList.toggle("hidden", !st.token); $("tgHow").classList.toggle("hidden", st.token);
  document.querySelector(".tg-on").classList.toggle("hidden", !st.connected);
  clearTimeout(TG.timer);
  if (st.code) TG.timer = setTimeout(async () => { const n = await api("tg_status"); if (n.connected) toast("Телеграм подключён", "ti-brand-telegram"); tgDraw(n); }, 1500);
}
$("tgConnect").onclick = async () => {
  const t = $("tgToken").value.trim();
  if (!t) { $("tgHow").open = true; $("tgToken").focus(); return; }
  $("tgConnect").disabled = true;
  const r = await api("tg_connect", t);
  $("tgConnect").disabled = false;
  if (r.error) { toast(r.error, "ti-alert-triangle", 6000); return; }
  $("tgToken").value = ""; tgDraw(r);
};
$("tgOff").onclick = async () => { if (await ask("Отключить Телеграм?", "Бот перестанет отвечать и присылать клипы.", "Отключить")) tgDraw(await api("tg_disconnect")); };

// ---------- «Клипы»: several at once ----------
const SEL = { on: false, ids: new Set(), folder: "", clips: [] };
function selStart(folder, clips) { if (SEL.folder !== folder) selEnd(); SEL.folder = folder; SEL.clips = clips; SEL.ids = new Set([...SEL.ids].filter((i) => clips.some((c) => c.id === i))); selDraw(); }
function selEnd() { SEL.on = false; SEL.ids.clear(); selDraw(); }
function selDraw() {
  $("selBar").classList.toggle("hidden", !SEL.on); $("projGrid").classList.toggle("selecting", SEL.on); $("selMode").classList.toggle("hidden", SEL.on);
  $("selTg").classList.toggle("hidden", !(TG.st && TG.st.connected));
  $("selCount").textContent = SEL.ids.size ? "Выбрано: " + SEL.ids.size : "Нажимай на клипы";
  document.querySelectorAll("#projGrid .clip").forEach((c) => c.classList.toggle("picked", SEL.ids.has(c.dataset.id)));
  for (const id of ["selPublish", "selStyle", "selTg", "selDelete"]) $(id).disabled = !SEL.ids.size;
}
function selToggle(card, id) { SEL.ids.has(id) ? SEL.ids.delete(id) : SEL.ids.add(id); selDraw(); }
$("selMode").onclick = async () => { SEL.on = true; selDraw(); if (!TG.st) { TG.st = await api("tg_status"); selDraw(); } };
$("selNone").onclick = selEnd;
$("selAll").onclick = () => { SEL.ids = new Set(SEL.clips.map((c) => c.id)); selDraw(); };
$("selPublish").onclick = async () => {
  const n = SEL.ids.size;
  if (!(await ask("Опубликовать " + plural(n, "клип", "клипа", "клипов") + "?", `Выйдут по плану: ${paceWord()} в день, с ${S.pub_from}:00 до ${S.pub_to}:00. Видео загрузятся на площадки от твоего имени.`, "Опубликовать"))) return;
  const r = await api("publish_many", SEL.folder, [...SEL.ids]);
  if (r.error) { toast(r.error, "ti-alert-triangle", 6000, { label: "Подключить", fn: () => { showPage("publish"); pubTab("acc"); } }); return; }
  toast(r.n ? "В плане публикации: " + r.n : "Эти клипы уже в плане", "ti-calendar"); selEnd(); pagesCount();
};
$("selTg").onclick = async () => { const r = await api("tg_send", SEL.folder, [...SEL.ids]); toast(r.error || "Отправляю в Телеграм", r.error ? "ti-alert-triangle" : "ti-brand-telegram", 4000); if (!r.error) selEnd(); };
$("selStyle").onclick = (e) => menu(e.currentTarget, PR.list.map((p) => ["ti-palette", p.name, async () => {
  for (const id of SEL.ids) await api("restyle", SEL.folder, id, p.id);
  toast("Перемонтирую в стиле «" + p.name + "»", "ti-refresh"); watchOthers(SEL.folder); selEnd();
}]));
$("selDelete").onclick = async () => {
  if (!(await ask("Удалить " + plural(SEL.ids.size, "клип", "клипа", "клипов") + "?", "Файлы удалятся с диска, вернуть их нельзя.", "Удалить", true))) return;
  for (const id of SEL.ids) await api("delete_clip", SEL.folder, id);
  selEnd(); openProject(SEL.folder); toast("Удалено", "ti-trash");
};

// ---------- «Залипалки» ----------
const SC = { id: "", params: {}, seed: 1, pv: null, cards: [], timer: 0 };
const ASKS = ["Сможет выбраться?", "Досмотри до конца", "Кто победит?", "Угадай, сколько отскоков", "Успеет или нет?"];
function scenesStop() { if (SC.pv) SC.pv.stop(); SC.cards.forEach((c) => c.pv && c.pv.stop()); }
function loadScenes() {
  const list = RetentionPreview.scenes;
  if (!list.length) return;
  if (!SC.cards.length) {
    $("scGrid").innerHTML = list.map((s) => `<button class="sc" data-id="${esc(s.id)}" title="${esc(s.description || "")}"><canvas></canvas><span>${esc(s.name)}</span><i class="ti ti-star-filled" title="Настроена тобой"></i></button>`).join("");
    SC.cards = [...$("scGrid").children].map((b, i) => {
      const c = { b, id: b.dataset.id, pv: null };
      b.onclick = () => scOpen(c.id);
      b.onmouseenter = () => c.pv && c.pv.play(); b.onmouseleave = () => c.pv && c.pv.stop();
      setTimeout(() => scThumb(c), 50 * i);
      return c;
    });
  }
  scOpen(SC.id || (SU.retChoice !== "random" && SU.retChoice) || list[0].id);
}
function scThumb(c) {
  try {
    c.pv = new RetentionPreview(c.b.querySelector("canvas"), c.id, RetentionPreview.resolveParams(c.id, (S.ret_params || {})[c.id] || {}), 11, { width: 324, height: 288, duration: 14 });
    for (let i = 0; i < 40; i++) c.pv.advance(0.1);
  } catch (e) { console.warn("scene", c.id, e); }
}
function scOpen(id) {
  const s = RetentionPreview.scenes.find((x) => x.id === id);
  SC.id = id; SC.params = RetentionPreview.resolveParams(id, (S.ret_params || {})[id] || {});
  $("scName").textContent = s.name; $("scNote").textContent = s.description || "";
  $("scText").value = S.ret_text || "";
  $("scAsk").innerHTML = ASKS.map((t) => `<button class="chip${t === S.ret_text ? " on" : ""}">${t}</button>`).join("");
  scParams(s); scPlay(); scMarks();
}
function scMarks() {
  const pool = S.ret_pool || [];
  SC.cards.forEach((c) => { c.b.classList.toggle("on", c.id === SC.id); c.b.classList.toggle("mine", !!(S.ret_params || {})[c.id]); c.b.classList.toggle("out", !!pool.length && !pool.includes(c.id)); });
  $("scPool").checked = !pool.length || pool.includes(SC.id);
  $("scReset").disabled = !(S.ret_params || {})[SC.id];
  $("scIconName").textContent = S.ret_icon ? S.ret_icon.split(/[\\/]/).pop() : "Обычный шарик";
  $("scIconClear").classList.toggle("hidden", !S.ret_icon);
  const used = SU.retChoice === SC.id && ED && ED.layout === "retention";
  $("scUse").innerHTML = `<i class="ti ti-check"></i>${used ? "Выбрана для нарезки" : "Взять в нарезку"}`; $("scUse").disabled = used;
}
async function scPlay() {
  const img = await retIcon(S.ret_icon);
  if (!$("page-scenes").classList.contains("on")) return;
  if (SC.pv) SC.pv.stop();
  SC.pv = new RetentionPreview($("scCanvas"), SC.id, SC.params, SC.seed, { width: 648, height: 576, duration: 20, icon: img });
  SC.pv.play();
}
function scParams(s) {
  const rows = s.params.filter((d) => !d.lock && d.key !== "finish_at_end"), box = $("scParams");
  box.innerHTML = rows.map((d) => {
    const v = SC.params[d.key];
    const ctl = d.type === "range" ? `<div class="slider"><input type="range" data-p="${d.key}" min="${d.min}" max="${d.max}" step="${d.step}" value="${v}"><output></output></div>`
      : d.type === "bool" ? `<label class="switch"><input type="checkbox" data-p="${d.key}"${v ? " checked" : ""}><span></span></label>`
        : d.type === "color" ? `<input type="color" data-p="${d.key}" value="${v}">`
          : `<div class="select"><select data-p="${d.key}">${d.options.map((o) => `<option value="${esc(o.value)}"${o.value === v ? " selected" : ""}>${esc(o.label)}</option>`).join("")}</select></div>`;
    return `<div class="sc-p" data-for="${d.key}"><span>${esc(d.label)}</span>${ctl}</div>`;
  }).join("");
  box.querySelectorAll("[data-p]").forEach((x) => {
    if (x.type === "range") paintRange(x);
    x.addEventListener("input", () => {
      SC.params[x.dataset.p] = x.type === "range" ? +x.value : x.type === "checkbox" ? x.checked : x.value;
      scShow(); clearTimeout(SC.timer); SC.timer = setTimeout(() => { scSave(); scPlay(); }, 160);
    });
  });
  scShow();
}
const scShow = () => { const c = $("scParams").querySelector('[data-for="color"]'); if (c) c.classList.toggle("hidden", SC.params.palette !== "custom"); };
// what is tuned here is used every time this scene is in a clip
async function scSave(drop) {
  S.ret_params = { ...(S.ret_params || {}) };
  if (drop) delete S.ret_params[SC.id]; else S.ret_params[SC.id] = clone(SC.params);
  if (SU.v) SU.v.ret_params = clone(S.ret_params);
  scMarks();
  await api("save_settings", { ret_params: S.ret_params });
  const c = SC.cards.find((x) => x.id === SC.id); if (c) scThumb(c);
  if (ED && ED.setup && ED.ret_scene === SC.id) { pickRet(SC.id); pvRefresh(); }
}
$("scRand").onclick = () => { SC.seed = 1 + Math.floor(Math.random() * 2e9); SC.params = RetentionPreview.resolveParams(SC.id, RetentionPreview.randomize(SC.id, SC.seed)); scParams(RetentionPreview.scenes.find((x) => x.id === SC.id)); scSave(); scPlay(); };
$("scReset").onclick = async () => { await scSave(true); scOpen(SC.id); };
$("scUse").onclick = () => {
  if (ED && ED.setup) { SU.retChoice = SC.id; ED.layout = "retention"; pickRet(SC.id); ED.ret_text = S.ret_text; ED.ret_icon = S.ret_icon; lookInputs(); dirty(); }
  scMarks(); toast("Готово: клипы выйдут с этой залипалкой", "ti-check", 4000, { label: "К нарезке", fn: () => showPage("new") });
};
async function scCommon(ch) { Object.assign(S, ch); if (SU.v) Object.assign(SU.v, ch); if (ED && ED.setup) { Object.assign(ED, ch); pvRefresh(); } scMarks(); await api("save_settings", ch); }
$("scPool").addEventListener("change", (e) => {
  const all = RetentionPreview.scenes.map((s) => s.id), cur = new Set((S.ret_pool || []).length ? S.ret_pool : all);
  e.target.checked ? cur.add(SC.id) : cur.delete(SC.id);
  if (!cur.size) { toast("Должна остаться хотя бы одна", "ti-info-circle"); e.target.checked = true; return; }
  scCommon({ ret_pool: cur.size === all.length ? [] : all.filter((i) => cur.has(i)) });
});
$("scText").addEventListener("input", (e) => { clearTimeout(SC.txt); SC.txt = setTimeout(() => scCommon({ ret_text: e.target.value.trim() }), 300); document.querySelectorAll("#scAsk .chip").forEach((b) => b.classList.toggle("on", b.textContent === e.target.value)); });
$("scAsk").addEventListener("click", (e) => { const b = e.target.closest(".chip"); if (!b) return; $("scText").value = b.classList.contains("on") ? "" : b.textContent; $("scText").dispatchEvent(new Event("input")); });
$("scIconPick").onclick = async () => { const r = await api("pick_overlay_file"); if (!r) return; if (!/\.(png|jpe?g|webp|bmp)$/i.test(r.path)) { toast("Нужна картинка: PNG или JPG", "ti-info-circle"); return; } OV.urls[r.path] = r.url; await scCommon({ ret_icon: r.path }); scPlay(); };
$("scIconClear").onclick = async () => { await scCommon({ ret_icon: "" }); scPlay(); };

// ---------- the search in the settings: every control of the program, by its name ----------
let FIND = null;
function findIndex() {
  const out = [], add = (text, where, go, node) => { text = text.replace(/\s+/g, " ").trim(); if (text) out.push({ text, where, go, node }); };
  const label = (n) => { const b = n.querySelector("b, span"); return b ? b.textContent : ""; };
  document.querySelectorAll("#rows .row").forEach((r) => {
    if (r.classList.contains("no-setup")) return;
    const name = r.querySelector(".row-h b").textContent, go = () => { showPage("new"); openRow(r.dataset.row); };
    add(name, "Нарезать", go, r);
    r.querySelectorAll(".row-s, .look-sliders label, .sd-grid label, .sd-h, .layouts button").forEach((x) => { if (!x.closest(".no-setup")) add(x.matches(".row-s, label") ? label(x) : x.textContent, "Нарезать, " + name, go, x); });
  });
  for (const [page, name] of [["settings", "Настройки"], ["publish", "Публикация"], ["streamers", "Стримеры"]])
    document.querySelectorAll("#page-" + page + " .row-s").forEach((x) => add(label(x), name, () => { showPage(page); const p = x.closest(".pub-pane"); if (p) pubTab(p.id.slice(4)); }, x));
  return out;
}
function setFind() {
  const q = $("setFind").value.trim().toLowerCase(), box = $("findList");
  document.querySelectorAll("#settingsForm > .set-sec, #settingsForm > .set-foot").forEach((x) => x.classList.toggle("hidden", !!q));
  box.classList.toggle("hidden", !q);
  if (!q) return;
  FIND = FIND || findIndex();
  const words = q.split(/\s+/), hit = FIND.filter((f) => words.every((w) => (f.text + " " + f.where).toLowerCase().includes(w) || (!f.node.matches(".row") && f.node.textContent.toLowerCase().includes(w))))
    .sort((a, b) => b.text.toLowerCase().includes(q) - a.text.toLowerCase().includes(q)).slice(0, 14);
  box.innerHTML = hit.map((f, i) => `<button data-i="${i}"><b>${esc(f.text)}</b><span>${esc(f.where)}</span><i class="ti ti-chevron-right"></i></button>`).join("") || '<p class="note">Ничего не нашлось. Попробуй короче: «шрифт», «чат», «мат».</p>';
  box.querySelectorAll("button").forEach((b) => b.onclick = () => {
    const f = hit[+b.dataset.i];
    f.go();
    const d = f.node.closest("details"); if (d) d.open = true;
    setTimeout(() => { f.node.scrollIntoView({ block: "center", behavior: "smooth" }); f.node.classList.add("flash"); setTimeout(() => f.node.classList.remove("flash"), 1600); }, 60);
  });
}
$("setFind").addEventListener("input", setFind);
