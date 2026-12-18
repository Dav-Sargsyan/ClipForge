"use strict";
// Live preview of the clip: the frame in its layout (canvas, from the video itself) and the subtitles
// drawn the way core/subtitles.py writes them for ffmpeg (same sizes, colours, outline, box, effects).
// Plus the subtitle designer: presets, font, colours, background, effects, position.

const SUB_KEYS = ["font", "size", "upper", "words", "color", "hl", "outline_color", "outline", "shadow",
                  "box", "box_color", "box_alpha", "effect", "anim", "pos", "censor", "bleep"];
const NOT_STYLE = ["pos", "censor", "bleep"];   // the user's own: a ready-made style does not change them
// swear words: the same list as core/censor.py
const SWEAR = new RegExp("(х[уy][йёеяюи]|пизд|п[иі]зж|(?:^|[^а-яё])(?:за|на|по|у|вы|от|об|до|раз|роз|про|пере|под|недо|при|из|с[ъь]|въ|взъ|подъ|отъ|объ|разъ|изъ)?[её]б(?:а|л|н|у|ы|и|ё|е|о|ит|к)" +
  "|долбо[её]б|(?:^|[^а-яё])у[её]б(?:ок|ищ|ан)|(?:^|[^а-яё])бля|(?:^|[^а-яё])сук(?:а|и|у|ой|ам|ами|ах|ин|ен)?(?:$|[^а-яё])|(?:^|[^а-яё])суч(?:к|ар|ий|ь)|(?:^|[^а-яё])муд(?:ак|ил|оз|оёб|оеб|ень|ач)" +
  "|(?:^|[^а-яё])п[еи]д(?:[оа]р|ик|ри)|(?:^|[^а-яё])г[ао]нд[оа]н|залуп|шлюх|дроч|(?:^|[^а-яё])манд(?:а|ой|у|ы)(?:$|[^а-яё])" +
  "|fuck|shit|bitch|cunt|motherf|asshole|\\bdick(?:head)?\\b|\\bniggae?r?)", "i");
function censorWord(w, mode) {
  if ((mode !== "first" && mode !== "stars") || !SWEAR.test(String(w).toLowerCase())) return w;
  const m = String(w).match(/^([^\p{L}\p{N}]*)(.*?)([^\p{L}\p{N}]*)$/su);
  if (!m || !m[2]) return w;
  const core = [...m[2]];
  return m[1] + (mode === "first" ? core[0] + "*".repeat(core.length - 1) : "*".repeat(core.length)) + m[3];
}
const SWATCHES = ["#FFFFFF", "#FFE500", "#FFD400", "#FF8A00", "#FF3B3B", "#FF4FA3", "#F05CFF", "#7C4DFF",
                  "#39E6FF", "#5AFF40", "#1A1A1A", "#000000"];
let FONT_INFO = {};      // name → {family, scale}

function loadSubFonts(fonts) {
  const css = [];
  for (const f of fonts) {
    const family = f.url ? "CF " + f.name : f.name;
    FONT_INFO[f.name] = { family, scale: f.scale || 0.8 };
    if (f.url) css.push(`@font-face{font-family:"${family}";src:url("${f.url}");font-display:block}`);
  }
  const st = document.createElement("style"); st.textContent = css.join("\n"); document.head.appendChild(st);
}

// the look of a settings / clip object ("sub_" keys) as plain values
function lookOf(o) {
  const p = (INIT.presets[o.sub_style] || INIT.presets.pop);
  const v = {};
  for (const k of SUB_KEYS) v[k] = (o["sub_" + k] !== undefined && o["sub_" + k] !== null && o["sub_" + k] !== "") ? o["sub_" + k] : p[k];
  return v;
}

function cleanWord(w, upper, censor) {
  let t = String(w).trim().replace(/^[,.;:…"«»]+|[,.;:…"«»]+$/g, "");
  t = censorWord(t, censor);
  return upper ? t.toUpperCase() : t;
}
function subChunks(words, max) {   // the same grouping as subtitles.chunks
  const maxChars = max > 2 ? 22 : 16, out = []; let cur = [];
  for (const w of words) {
    if (cur.length) {
      const gap = w.s - cur[cur.length - 1].e;
      const chars = cur.reduce((n, x) => n + x.w.length + 1, 0) + w.w.length;
      if (cur.length >= max || chars > maxChars || gap > 0.45 || /[.!?…]$/.test(cur[cur.length - 1].w)) { out.push(cur); cur = []; }
    }
    cur.push(w);
  }
  if (cur.length) out.push(cur);
  return out;
}
function hexA(hex, a) {
  const h = (hex || "#000000").replace("#", "");
  const n = parseInt(h.length === 6 ? h : "000000", 16);
  return `rgba(${n >> 16 & 255},${n >> 8 & 255},${n & 255},${a})`;
}

// one line of subtitles as HTML. tokens: words; j: the spoken one; fill: 0..1 of it (karaoke); k: px per 1080-px unit
function lineHTML(v, tokens, j, fill, k, opts = {}) {
  const fi = FONT_INFO[v.font] || { family: v.font, scale: 0.8 };
  const size = +v.size, bord = +v.outline, eff = v.effect, box = v.box;
  const pad = Math.max(6, Math.round(size * 0.16)) * k;
  const boxBg = hexA(v.box_color, +v.box_alpha);
  const sep = box === "word" ? "  " : " ";
  const parts = tokens.map((t, i) => {
    const cls = ["w"];
    let st = "";
    const act = i === j;
    if (eff === "reveal" && i > j) cls.push("hid");
    if (act) {
      cls.push("act");
      if ((eff === "pop" || eff === "bounce") && !opts.noScale) cls.push("fx-" + eff);
      if (eff === "glow") {
        const gb = (Math.max(bord, 4) + 3) * 2 * k;
        st += `color:${v.color};-webkit-text-stroke:${gb}px ${v.hl};text-shadow:0 0 ${7 * k}px ${v.hl},0 0 ${14 * k}px ${v.hl};`;
      } else if (eff !== "karaoke") st += `color:${v.hl};`;
    }
    let top = "";
    if (eff === "karaoke") {
      // the word in the highlight colour on top, cut to the part already said
      const p = i < j ? 100 : i > j ? 0 : Math.round(fill * 100);
      cls.push("kf");
      top = `<span class="kf-top" style="color:${v.hl};clip-path:inset(-20% ${100 - p}% -20% -20%)">${esc(t)}</span>`;
    }
    if ((box === "line" && !cls.includes("hid")) || (box === "word" && act))
      st += `background-color:${boxBg};box-shadow:0 0 0 ${pad}px ${boxBg};`;
    return `<span class="${cls.join(" ")}" style="${st}">${esc(t)}${top}</span>`;
  });
  const shadow = +v.shadow;
  const base = `font-family:'${fi.family}';font-size:${size * fi.scale * k}px;line-height:${size * k}px;` +
    `letter-spacing:${k}px;color:${v.color};-webkit-text-stroke:${2 * bord * k}px ${v.outline_color};`;
  const inner = parts.join(sep);
  // the shadow: the same words (fill and outline), moved down-right, half-transparent black
  const shInner = inner.replace(/<span class="kf-top"[^>]*>[^<]*<\/span>/g, "")
    .replace(/background[^;]*;|box-shadow[^;]*;|text-shadow[^;]*;|color:[^;]*;|-webkit-text-stroke:[^;]*;/g, "");
  const sh = shadow > 0 ? `<div class="sp-sh" style="${base}color:rgba(0,0,0,.5);-webkit-text-stroke-color:rgba(0,0,0,.5);transform:translate(${shadow * k}px,${shadow * k}px)">${shInner}</div>` : "";
  return `${sh}<div class="sp-tx" style="${base}">${inner}</div>`;
}

class SubPreview {
  constructor(layer) {
    this.layer = layer; this.look = null; this.groups = []; this.length = 0;
    this.key = ""; this.lineEl = null; this.y = 0.68; this.ctx = { layout: "blur", cam_share: 0.36 };
  }
  setLook(v, ctx) { this.look = v; if (ctx) this.ctx = ctx; this.rebuild(); }
  setWords(words, start, end) {
    this.words = words; this.start = start; this.end = end; this.rebuild();
  }
  rebuild() {
    if (!this.look || !this.words) return;
    const v = this.look, up = !!v.upper;
    const ws = this.words.filter((w) => w.e > this.start + 0.05 && w.s < this.end - 0.05)
      .map((w) => ({ w: w.w, s: w.s - this.start, e: w.e - this.start, t: cleanWord(w.w, up, v.censor) })).filter((w) => w.t);
    this.length = this.end - this.start;
    this.groups = subChunks(ws, +v.words || 3).map((g, gi, all) => {
      const nxt = gi + 1 < all.length ? all[gi + 1][0].s : this.length;
      return { g, a: Math.max(0, g[0].s), b: Math.min(nxt, g[g.length - 1].e + 0.35, this.length) };
    });
    this.y = +v.pos || subDefaultY(this.ctx.layout, this.ctx);
    this.ver = (this.ver || 0) + 1; this.key = ""; this.draw(this.t || 0);
  }
  draw(t) {
    this.t = t;
    if (!this.look) return;
    const k = this.layer.clientWidth / 1080;
    if (!k) return;
    const gi = this.groups.findIndex((x) => t >= x.a && t < x.b);
    if (gi < 0) { if (this.key !== "none") { this.layer.innerHTML = ""; this.lineEl = null; this.key = "none"; } return; }
    if (this.key === "none") this.key = "";
    const { g, a } = this.groups[gi];
    let j = 0;
    for (let i = 0; i < g.length; i++) if ((i === 0 ? a : g[i].s) <= t) j = i;
    const v = this.look, kar = v.effect === "karaoke";
    let fill = 0;
    if (kar) {
      const s0 = g[j].s, s1 = j + 1 < g.length ? g[j + 1].s : Math.max(g[j].e, g[j].s + 0.1);
      fill = Math.min(1, Math.max(0, (t - s0) / Math.max(0.01, s1 - s0)));
    }
    const lineKey = gi + "|" + k + "|" + this.ver;
    if (lineKey !== this.key || !this.lineEl) {
      // a new line: its container (with the coming-in animation)
      this.layer.innerHTML = "";
      const line = document.createElement("div");
      line.className = "sp-line" + (v.anim !== "none" ? " an-" + v.anim : "");
      line.style.top = this.y * 100 + "%";
      line.style.width = 960 * k + "px";
      line.style.setProperty("--rise", (+v.size * 0.7 * k) + "px");
      this.layer.appendChild(line); this.lineEl = line; this.key = lineKey; this.wordKey = "";
    }
    const wordKey = kar ? "k" + j + ":" + Math.round(fill * 40) : String(j);
    if (wordKey !== this.wordKey) {
      // the spoken word changed: new word spans (their effect animation starts again)
      const zoomNow = j === 0 && v.anim === "zoom";
      this.lineEl.innerHTML = lineHTML(v, g.map((x) => x.t), j, fill, k, { noScale: zoomNow });
      this.wordKey = wordKey;
    }
  }
}

// ---------- the frame in its layout, on a canvas (the same geometry as core/compose.py) ----------
const FORMAT_H = { "9:16": 1920, "4:5": 1350, "1:1": 1080 };
function frameH(o) { return FORMAT_H[(o && o.format) || "9:16"] || 1920; }
function evenPx(v) { return Math.max(2, Math.round(v / 2) * 2); }
function clampN(v, a, b, d) { v = +v; return Math.min(b, Math.max(a, isNaN(v) || v === 0 && d ? d : v)); }
function fitRect(x, y, w, h, aspect, W, H) {
  let nw, nh;
  if (w / h > aspect) { nw = h * aspect; nh = h; } else { nw = w; nh = w / aspect; }
  const cx = x + w / 2, cy = y + h / 2;
  const nx = Math.min(Math.max(cx - nw / 2, 0), W - nw), ny = Math.min(Math.max(cy - nh / 2, 0), H - nh);
  return [evenPx(nw), evenPx(nh), evenPx(nx), evenPx(ny)];
}
function gameCrop(W, H, z, xc, ow, oh) {   // compose._game_crop
  let gw = H / z * ow / oh, gh = H / z;
  if (gw > W) { gw = W; gh = W * oh / ow; }
  return fitRect(xc * W - gw / 2, (H - gh) / 2, gw, gh, ow / oh, W, H);
}
// where the subtitles go when the look says «auto» (compose.subtitle_y)
function subDefaultY(layout, o = {}) {
  if (layout === "facecam") {
    const cs = +o.cam_share || 0.36;
    return o.cam_pos === "bottom" ? 1 - cs - 0.07 : cs + 0.09;
  }
  if (layout === "split" || layout === "retention") return +o.split_share || 0.6;
  return 0.68;
}
// → {OH, ops: [{s: [src x,y,w,h], d: [dst x,y,w,h], blur?, split?}], bg, black, seams} in the 1080 x OH picture
// the middle of the frame at a second of the source: it goes after the face (core/follow.py)
function trackAt(p, t) {
  if (t <= p[0][0]) return p[0][1];
  for (let i = 1; i < p.length; i++) if (t < p[i][0]) return p[i - 1][1] + (p[i][1] - p[i - 1][1]) * (t - p[i - 1][0]) / (p[i][0] - p[i - 1][0]);
  return p[p.length - 1][1];
}
function layoutOps(layout, W, H, o) {
  const OW = 1080, OH = frameH(o), z = Math.max(1, +o.game_zoom || 1);
  if (layout === "facecam" && o.facecam) {
    const camH = evenPx(OH * (+o.cam_share || 0.36)), gameH = OH - camH, r = o.facecam;
    const camW = evenPx(OW * clampN(o.cam_width ?? 1, 0.3, 1));
    const top = o.cam_pos !== "bottom", camY = top ? 0 : gameH, gameY = top ? camH : 0;
    const [gw, gh, gx, gy] = gameCrop(W, H, z, o.game_x ?? 0.5, OW, gameH);
    const band = fitRect(r.x * W, r.y * H, r.w * W, r.h * H, OW / camH, W, H);
    const ops = [{ s: [gx, gy, gw, gh], d: [0, gameY, OW, gameH] }];
    if (camW >= OW) ops.push({ s: [band[2], band[3], band[0], band[1]], d: [0, camY, OW, camH] });
    else {
      const [cw, ch, cx, cy] = fitRect(r.x * W, r.y * H, r.w * W, r.h * H, camW / camH, W, H);
      ops.push({ s: [band[2], band[3], band[0], band[1]], d: [0, camY, OW, camH], blur: true });
      ops.push({ s: [cx, cy, cw, ch], d: [(OW - camW) / 2, camY, camW, camH] });
    }
    return { OH, ops, seams: [top ? camH : gameH] };
  }
  if (layout === "split" || layout === "retention") {
    const topH = evenPx(OH * clampN(o.split_share ?? 0.6, 0.3, 0.8)), botH = OH - topH;
    const [tw, th, tx, ty] = gameCrop(W, H, Math.max(1, +o.split_zoom || 1), o.camX ?? o.split_x ?? 0.5, OW, topH);
    return { OH, ops: [{ s: [tx, ty, tw, th], d: [0, 0, OW, topH] }, { split: true, d: [0, topH, OW, botH] }], seams: [topH] };
  }
  if (layout === "crop") {
    const ch = H / z, cw = ch * OW / OH, cx0 = (o.camX ?? o.face_x ?? 0.5) * W - cw / 2;
    const [w2, h2, x, y] = fitRect(cx0, (H - ch) / 2, cw, ch, OW / OH, W, H);
    return { OH, ops: [{ s: [x, y, w2, h2], d: [0, 0, OW, OH] }], seams: [] };
  }
  if (layout === "full") {
    const s = Math.min(OW / W, OH / H), dw = W * s, dh = H * s;
    return { OH, ops: [{ s: [0, 0, W, H], d: [(OW - dw) / 2, (OH - dh) / 2, dw, dh] }], black: true, seams: [] };
  }
  // blur: the whole picture in the middle over a blurred, darker copy
  const fw = evenPx(OW * z), fh = fw * H / W;
  const fg = z > 1 ? { s: [(W - W * OW / fw) / 2, 0, W * OW / fw, H], d: [0, (OH - fh) / 2, OW, fh] }
                   : { s: [0, 0, W, H], d: [(OW - fw) / 2, (OH - fh) / 2, fw, fh] };
  const a = OW / OH;
  const bg = W / H > a ? [(W - H * a) / 2, 0, H * a, H] : [0, (H - W / a) / 2, W, W / a];
  return { OH, ops: [fg], bg, seams: [] };
}
// the picture on the canvas; split: the background <video> of the split layout (or null)
// a blurred copy, cheap enough for every video frame: blurred at 1/8 size, then scaled up
const BLUR = document.createElement("canvas");
function drawBlurred(ctx, src, s, d, radius, filter) {
  const w = Math.max(2, Math.round(d[2] / 8)), h = Math.max(2, Math.round(d[3] / 8));
  if (BLUR.width !== w + 8 || BLUR.height !== h + 8) { BLUR.width = w + 8; BLUR.height = h + 8; }
  const b = BLUR.getContext("2d");
  b.filter = `blur(${Math.max(1, radius / 8).toFixed(1)}px) ${filter}`;
  b.drawImage(src, s[0], s[1], s[2], s[3], 0, 0, w + 8, h + 8);
  ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = "high";
  ctx.drawImage(BLUR, 4, 4, w, h, d[0], d[1], d[2], d[3]);
}
function drawLayout(canvas, src, layout, o, split, mv) {
  const OH = frameH(o);
  const want = Math.round(canvas.width * OH / 1080);
  if (canvas.height !== want) canvas.height = want;
  const ctx = canvas.getContext("2d"), k = canvas.width / 1080;
  const W = src.videoWidth || src.naturalWidth || (src.tagName === "CANVAS" ? src.width : 0), H = src.videoHeight || src.naturalHeight || (src.tagName === "CANVAS" ? src.height : 0);
  ctx.fillStyle = "#000"; ctx.fillRect(0, 0, canvas.width, canvas.height);
  if (!W || !H) return;
  const L = layoutOps(layout, W, H, o);
  // punch-in zooms (montage.motion): the webcam of «вебка и игра», the stream over the animation, or the whole picture
  const part = layout === "facecam" && o.facecam, two = layout === "split" || layout === "retention";
  const area = part ? L.ops[1].d : two ? L.ops[0].d : [0, 0, 1080, OH];
  const moving = mv && (mv.z !== 1 || mv.dx || mv.dy);
  const enter = () => {
    const [ax, ay, aw, ah] = area.map((v) => v * k);
    ctx.save(); ctx.beginPath(); ctx.rect(ax, ay, aw, ah); ctx.clip();
    ctx.translate(ax + aw / 2, ay + ah / 2); ctx.scale(mv.z, mv.z); ctx.translate(-ax - aw / 2 - mv.dx * aw, -ay - ah / 2 - mv.dy * ah);
  };
  const whole = moving && !part && !two;
  if (whole) enter();
  if (L.bg) {
    drawBlurred(ctx, src, L.bg, [-40 * k, -40 * k, canvas.width + 80 * k, canvas.height + 80 * k], 36 * k,
                "brightness(0.86) saturate(1.2)");
  }
  for (const [n, op] of L.ops.entries()) {
    const [dx, dy, dw, dh] = op.d.map((v) => v * k);
    const mine = moving && !whole && (part ? n > 0 : n === 0);
    if (mine) enter();
    if (op.split) {
      // the background: a <video> (split) or a <canvas> (the satisfying animation)
      const sw = split && (split.videoWidth || (split.tagName === "CANVAS" ? split.width : 0));
      const sh = split && (split.videoHeight || (split.tagName === "CANVAS" ? split.height : 0));
      if (!sw || !sh) { ctx.fillStyle = "#15181E"; ctx.fillRect(dx, dy, dw, dh); continue; }
      const s = Math.max(dw / sw, dh / sh), cw = dw / s, ch = dh / s;   // cover, centred
      ctx.drawImage(split, (sw - cw) / 2, (sh - ch) / 2, cw, ch, dx, dy, dw, dh);
      continue;
    }
    const [sx, sy, sw, sh] = op.s;
    if (op.blur) {
      ctx.save(); ctx.beginPath(); ctx.rect(dx, dy, dw, dh); ctx.clip();
      drawBlurred(ctx, src, [sx, sy, sw, sh], [dx - 20 * k, dy - 20 * k, dw + 40 * k, dh + 40 * k], 34 * k, "brightness(0.86)");
      ctx.restore();
    } else ctx.drawImage(src, sx, sy, sw, sh, dx, dy, dw, dh);
    if (mine) ctx.restore();
  }
  if (whole) ctx.restore();
  const t = +o.sep || 0;
  if (t > 0) {
    ctx.fillStyle = o.sep_color || "#FFFFFF";
    for (const y of L.seams) ctx.fillRect(0, Math.max(0, y - Math.floor(t / 2)) * k, canvas.width, t * k);
  }
}

// ---------- the designer ----------
// root: an element to fill; get(): the object with "sub_" keys; set(changes): called on every change
function buildDesigner(root, get, set) {
  const P = INIT.presets;
  const chip = (group, val, label, extra = "") => `<button class="chip" data-g="${group}" data-v="${val}" ${extra}>${label}</button>`;
  const swatchRow = (key) => `<div class="swatches" data-key="${key}">${SWATCHES.map((c) =>
    `<button class="sw" data-c="${c}" style="--c:${c}" title="${c}"></button>`).join("")}<label class="sw custom" title="Свой цвет"><input type="color"><i class="ti ti-plus"></i></label></div>`;
  root.innerHTML = `
    <div class="sd-block">
      <div class="sd-h">Стиль</div>
      <div class="presets">${Object.entries(P).map(([id, p]) => `<button class="preset" data-p="${id}"><div class="pz"></div><span>${esc(p.name)}</span></button>`).join("")}</div>
    </div>
    <div class="sd-block">
      <div class="sd-h">Место на экране</div>
      <div class="chips">${chip("pos", "0", "Авто")}${chip("pos", "0.22", "Сверху")}${chip("pos", "0.5", "По центру")}${chip("pos", "0.78", "Снизу")}</div>
      <div class="sd-grid"><label><span>Точно</span><div class="slider"><input data-key="pos" data-fmt="pos" type="range" min="0" max="0.92" step="0.01"><output></output></div></label></div>
    </div>
    <div class="sd-block">
      <div class="sd-h">Мат в тексте</div>
      <div class="chips">${Object.entries(INIT.censor || {}).map(([k, n]) => chip("censor", k, n)).join("")}</div>
      <p class="note">Запикать мат в голосе можно в «Звуке».</p>
    </div>
    <details class="more"><summary>Шрифт, цвета, эффекты</summary>
    <div class="sd-block">
      <div class="sd-h">Шрифт</div>
      <div class="chips fonts">${INIT.fonts.map((f) => `<button class="chip font" data-g="font" data-v="${esc(f.name)}" style="font-family:'${(FONT_INFO[f.name] || {}).family || f.name}'">${esc(f.name)}</button>`).join("")}</div>
      <div class="sd-grid">
        <label><span>Размер</span><div class="slider"><input data-key="size" type="range" min="44" max="140" step="1"><output></output></div></label>
        <label><span>Слов на экране</span><div class="stepper"><button data-step="-1"><i class="ti ti-minus"></i></button><input data-key="words" type="number" min="1" max="6"><button data-step="1"><i class="ti ti-plus"></i></button></div></label>
        <label><span>Заглавными</span><span class="switch"><input data-key="upper" type="checkbox"><span></span></span></label>
      </div>
    </div>
    <div class="sd-block">
      <div class="sd-h">Цвета</div>
      <div class="sd-colors">
        <div><span>Текст</span>${swatchRow("color")}</div>
        <div><span>Слово, которое звучит</span>${swatchRow("hl")}</div>
        <div><span>Контур</span>${swatchRow("outline_color")}</div>
      </div>
      <div class="sd-grid">
        <label><span>Толщина контура</span><div class="slider"><input data-key="outline" type="range" min="0" max="14" step="1"><output></output></div></label>
        <label><span>Тень</span><div class="slider"><input data-key="shadow" type="range" min="0" max="10" step="1"><output></output></div></label>
      </div>
    </div>
    <div class="sd-block">
      <div class="sd-h">Фон под текстом</div>
      <div class="chips">${Object.entries(INIT.boxes).map(([k, n]) => chip("box", k, n)).join("")}</div>
      <div class="sd-box-opts">
        <div class="sd-colors"><div><span>Цвет фона</span>${swatchRow("box_color")}</div></div>
        <div class="sd-grid"><label><span>Плотность</span><div class="slider"><input data-key="box_alpha" data-fmt="pct" type="range" min="0.2" max="1" step="0.05"><output></output></div></label></div>
      </div>
    </div>
    <div class="sd-block">
      <div class="sd-h">Эффекты</div>
      <div class="sd-sub">Слово, которое звучит</div>
      <div class="chips">${Object.entries(INIT.effects).map(([k, n]) => chip("effect", k, n)).join("")}</div>
      <div class="sd-sub">Новая строка появляется</div>
      <div class="chips">${Object.entries(INIT.anims).map(([k, n]) => chip("anim", k, n)).join("")}</div>
    </div>
    </details>`;

  const val = (k) => get()["sub_" + k];
  const change = (ch) => { set(ch); sync(); };
  function sync() {
    const o = get();
    const v = lookOf(o);
    root.querySelectorAll(".preset").forEach((b) => b.classList.toggle("on", b.dataset.p === o.sub_style && matchesPreset(v, P[b.dataset.p])));
    root.querySelectorAll(".chip").forEach((b) => {
      const g = b.dataset.g, cur = g === "pos" ? String(+v.pos || 0) : String(v[g]);
      b.classList.toggle("on", g === "pos" ? Math.abs((+v.pos || 0) - +b.dataset.v) < 0.005 : cur === b.dataset.v);
    });
    root.querySelectorAll("[data-key]").forEach((inp) => {
      if (inp.classList.contains("swatches")) {
        const c = String(v[inp.dataset.key] || "").toUpperCase();
        let hit = false;
        inp.querySelectorAll(".sw[data-c]").forEach((s) => { const on = s.dataset.c === c; s.classList.toggle("on", on); hit = hit || on; });
        const cu = inp.querySelector(".custom"); cu.classList.toggle("on", !hit); if (!hit) cu.style.setProperty("--c", c);
        cu.querySelector("input").value = /^#[0-9A-F]{6}$/.test(c) ? c.toLowerCase() : "#ffffff";
        return;
      }
      const k = inp.dataset.key;
      if (inp.type === "checkbox") inp.checked = !!v[k]; else if (document.activeElement !== inp) inp.value = v[k];
      if (inp.type === "range") paintRange(inp);
    });
    root.querySelector(".sd-box-opts").classList.toggle("off", v.box === "none");
  }
  // preset tiles: each shows its own look
  root.querySelectorAll(".preset").forEach((b) => {
    const p = P[b.dataset.p], pz = b.querySelector(".pz");
    const toks = ["ВОТ", "ЭТО"].map((t) => p.upper ? t : t[0] + t.slice(1).toLowerCase());
    // 17px text, smaller for very wide fonts, so that two words fit the tile
    const px = Math.min(17, 96 / (7 * (p.font === "Press Start 2P" ? 1.0 : 0.62)));
    const k = px / (p.size * ((FONT_INFO[p.font] || {}).scale || 0.8));
    pz.innerHTML = `<div class="sp-line static" style="width:100%">${lineHTML(p, toks, 1, 0.6, k, { noScale: true })}</div>`;
    b.onclick = () => {
      const ch = { sub_style: b.dataset.p };
      for (const key of SUB_KEYS) if (!NOT_STYLE.includes(key)) ch["sub_" + key] = p[key];
      change(ch);
    };
  });
  root.querySelectorAll(".chip").forEach((b) => b.onclick = () => {
    const g = b.dataset.g;
    change({ ["sub_" + g]: g === "pos" ? +b.dataset.v : b.dataset.v });
  });
  root.querySelectorAll(".swatches").forEach((row) => {
    const key = row.dataset.key;
    row.querySelectorAll(".sw[data-c]").forEach((s) => s.onclick = () => change({ ["sub_" + key]: s.dataset.c }));
    row.querySelector("input[type=color]").addEventListener("input", (e) => change({ ["sub_" + key]: e.target.value.toUpperCase() }));
  });
  root.querySelectorAll("input[data-key]").forEach((inp) => {
    const k = inp.dataset.key;
    const read = () => inp.type === "checkbox" ? inp.checked : (inp.type === "number" ? Math.min(+inp.max, Math.max(+inp.min, parseInt(inp.value) || +inp.min)) : +inp.value);
    inp.addEventListener(inp.type === "range" ? "input" : "change", () => change({ ["sub_" + k]: read() }));
  });
  sync();
  return { sync };
}
function matchesPreset(v, p) {
  return SUB_KEYS.every((k) => NOT_STYLE.includes(k) || String(v[k]).toUpperCase() === String(p[k]).toUpperCase());
}

// drag the subtitles up and down in a preview
function dragPosition(layer, onPos) {
  layer.addEventListener("mousedown", (e) => {
    e.preventDefault();
    const r = layer.getBoundingClientRect();
    layer.classList.add("dragging");
    const move = (ev) => onPos(Math.round(Math.min(0.92, Math.max(0.08, (ev.clientY - r.top) / r.height)) * 100) / 100);
    const up = () => { layer.classList.remove("dragging"); window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up); };
    window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
    move(e);
  });
}
