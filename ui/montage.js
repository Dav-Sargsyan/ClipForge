"use strict";
// The edit of a clip for the live preview: the same plan of the time, zooms, titles and particles as
// core/montage.py makes for ffmpeg. Change both together (tests/test_montage.py compares them).
const MONT = (() => {
  const GRID = 30;
  const ZOOM = { off: 0, soft: 0.10, strong: 0.20 };
  const PAUSES = { off: null, soft: [0.85, 0.16], hard: [0.45, 0.09] };
  const TEASER = [1.1, 0.9];
  const TONES = {   // the same names as montage.TONES, as CSS filters
    none: ["Как есть", ""],
    bright: ["Ярче", "contrast(1.06) saturate(1.28) brightness(1.02)"],
    warm: ["Теплее", "sepia(.16) saturate(1.2) hue-rotate(-6deg)"],
    cold: ["Холоднее", "saturate(1.05) hue-rotate(8deg) brightness(1.01)"],
    bw: ["Чёрно-белое", "grayscale(1) contrast(1.08)"],
  };
  const PARTICLES = { none: "Нет", snow: "Снег", sparks: "Искры", confetti: "Конфетти" };
  const HOOK_STYLES = {
    white: { color: "#101114", box: true, box_color: "#FFFFFF", outline_w: 0 },
    dark: { color: "#FFFFFF", box: true, box_color: "#101114", outline_w: 0 },
    yellow: { color: "#101114", box: true, box_color: "#FFD83D", outline_w: 0 },
    plain: { color: "#FFFFFF", box: false, outline: "#000000", outline_w: 7 },
  };
  const HOOK_FONT = "MontserratBlack.ttf";
  const AD = { len: 4, at: 0, freeze: true, bg: "dim", w: 0.9, y: 0.45, key: "off", key_color: "#00FF00", similarity: 0.25,
               blend: 0.08, mark: "", sound: true };
  const r = (v, n = 3) => Math.floor(v * 10 ** n + 0.5) / 10 ** n;
  const adOf = (o) => o.ad && o.ad.on && o.ad.file ? { ...AD, ...o.ad } : null;

  function adPlace(words, a, b) {
    const want = a + (b - a) * 0.45, ws = words.filter((w) => a < w.e && w.e < b);
    let best = want, bestV = -1e9;
    ws.forEach((w, i) => {
      if (!(a + (b - a) * 0.25 <= w.e && w.e <= a + (b - a) * 0.7)) return;
      const gap = (i + 1 < ws.length ? ws[i + 1].s : b) - w.e;
      const v = Math.min(gap, 1.2) * 2 + (/[.!?…]$/.test(w.w) ? 1 : 0) - Math.abs(w.e - want) / (b - a) * 3;
      if (gap >= 0.08 && v > bestV) { best = w.e + Math.min(0.12, gap / 2); bestV = v; }
    });
    return best;
  }

  // clip: {seg_start, start, end, words, heard, n, title, publish}; o: the look
  function plan(clip, o) {
    const s0 = +clip.seg_start, q = (t) => s0 + Math.floor((t - s0) * GRID + 0.5) / GRID;
    const a = q(+clip.start), b = q(+clip.end), snd = clip.heard || {}, ws = clip.words || [];
    const main = [[a, b]], least = PAUSES[o.pauses || "off"];
    if (least) {
      for (const [qa, qb] of snd.quiet || []) {
        let x = Math.max(a, qa) + least[1], y = Math.min(b, qb) - least[1];
        for (const w of ws) if (w.e > x && w.s < y) { if (w.s - x >= y - w.e) y = w.s - least[1]; else x = w.e + least[1]; }
        if (y - x < least[0] - 2 * least[1]) continue;
        x = q(x); y = q(y);
        const last = main[main.length - 1];
        if (x - last[0] >= 0.3 && last[1] - y >= 0.3) main.splice(-1, 1, [last[0], x], [y, last[1]]);
      }
    }
    const pieces = main.map(([x, y]) => ({ a: x, b: y }));
    const ad = adOf(o);
    let adAt = null;
    if (ad) {
      const t = +ad.at || 0;
      let src = q(t > 0 ? a + t : adPlace(ws, a, b));
      src = Math.min(Math.max(src, a + 1 / GRID), b - 1 / GRID);
      const len = Math.floor(Math.min(30, Math.max(1, +ad.len)) * GRID + 0.5) / GRID;
      for (let i = 0; i < pieces.length; i++) {
        const p = pieces[i];
        if (src < p.b || i === pieces.length - 1) {
          src = Math.max(src, p.a);
          if (ad.freeze) {
            const put = [];
            if (src - p.a > 0.01) put.push({ a: p.a, b: src });
            put.push({ a: src, len });
            if (p.b - src > 0.01) put.push({ a: src, b: p.b });
            pieces.splice(i, 1, ...put);
          }
          adAt = src;
          break;
        }
      }
    }
    let teaser = 0;
    const pk = snd.peak;
    if (o.teaser && pk != null && b - a >= 9 && a + 4.5 <= pk && pk <= b) {
      let ta = Math.max(a, pk - TEASER[0]), tb = Math.min(b, pk + TEASER[1]);
      for (const w of ws) if (w.s < ta && ta < w.e && ta - w.s < 0.5) { ta = Math.max(a, w.s - 0.05); break; }
      ta = q(ta); tb = q(tb);
      if (tb - ta >= 0.8) { pieces.unshift({ a: ta, b: tb, teaser: true }); teaser = tb - ta; }
    }
    let t = 0, adOut = null;
    for (const p of pieces) {
      p.t = r(t);
      const d = "len" in p ? p.len : p.b - p.a;
      if ("len" in p) adOut = [t, t + d];
      else if (adAt !== null && !ad.freeze && !p.teaser && p.a <= adAt && adAt < p.b) adOut = [t + adAt - p.a, t + adAt - p.a + +ad.len];
      t += d;
      for (const k of ["a", "b", "len"]) if (k in p) p[k] = r(p[k], 4);
    }
    if (adOut) adOut = [r(adOut[0]), r(Math.min(adOut[1], t))];
    return { pieces, dur: r(t), teaser: r(teaser), ad: adOut };
  }
  const pieceDur = (p) => "len" in p ? p.len : p.b - p.a;
  // the piece that plays at second t of the clip
  function pieceAt(pl, t) {
    let i = 0;
    while (i + 1 < pl.pieces.length && pl.pieces[i + 1].t <= t + 1e-4) i++;
    return i;
  }
  function toOut(pl, t, teaser = false) {
    for (const p of pl.pieces) {
      if ("len" in p || !!p.teaser !== teaser) continue;
      if (p.a - 1e-6 <= t && t <= p.b + 1e-6) return p.t + t - p.a;
    }
    return null;
  }
  function words(ws, pl) {
    const out = [];
    for (const p of pl.pieces) {
      if ("len" in p) continue;
      const end = p.t + p.b - p.a;
      for (const w of ws || []) {
        const mid = (w.s + w.e) / 2;
        if (mid < p.a || mid > p.b) continue;
        out.push({ ...w, s: r(Math.max(p.t, p.t + w.s - p.a)), e: r(Math.min(end, p.t + w.e - p.a)) });
      }
    }
    return out;
  }
  function moves(clip, o, pl) {
    const amount = ZOOM[o.zoom || "off"] || 0, out = [];
    for (const [t, kind, v] of (clip.heard || {}).hits || []) {
      for (const teaser of [true, false]) {
        const x = toOut(pl, t, teaser);
        if (x === null) continue;
        if (kind === "gun") { if (o.shake) out.push([r(x), r(x + 0.45), 0.05, r(0.4 + 0.6 * v)]); }
        else if (amount || (o.shake && kind === "scream")) {
          const shake = o.shake && kind === "scream" ? r(0.35 * v) : 0;
          out.push([r(Math.max(0, x - 0.05)), r(Math.min(pl.dur, x + (kind === "laugh" ? 1.9 : 1.4))),
                    r(Math.max(amount * (0.6 + 0.4 * v), shake ? 0.03 : 0)), shake]);
        }
      }
    }
    return out.sort((p, q) => p[0] - q[0] || p[1] - q[1]).slice(0, 24);
  }
  // the zoom and the shift (parts of the frame) at second t
  function moveAt(mv, t) {
    let z = 1, s = 0;
    for (const [a, b, zoom, shake] of mv || []) {
      const e = Math.min(1, Math.max(0, (t - a) / 0.12)) * Math.min(1, Math.max(0, (b - t) / 0.3));
      z += zoom * e; s += shake * e;
    }
    return { z, dx: 0.012 * s * Math.sin(t * 71), dy: 0.012 * s * Math.cos(t * 57) };
  }

  function wrap(text, size, width = 920, lines = 3) {
    const per = Math.max(6, Math.trunc(width / (size * 0.66)));
    let out = [], cur = "";
    for (const w of String(text).split(/\s+/).filter(Boolean)) {
      if (cur && cur.length + 1 + w.length > per) { out.push(cur); cur = w; } else cur = cur ? cur + " " + w : w;
    }
    if (cur) out.push(cur);
    if (out.length > lines) { out = out.slice(0, lines); out[lines - 1] = out[lines - 1].replace(/[.,;:!?…]+$/, "") + "…"; }
    return out.join("\n");
  }
  function hookText(clip, o) {
    const t = String(o.hook_text ?? "").trim();
    return t || String((clip.publish || {}).hook || clip.title || "").trim();
  }
  // where the title stands by itself: at the top, but never over the streamer's face
  const hookY = (o) => +o.hook_y || (o.layout === "facecam" && o.cam_pos !== "bottom" ? 0.74 : 0.13);
  // as overlays: the page draws them like the user's own text and pictures
  function titles(clip, o, pl, frameH = 1920, mask = (t) => t) {
    const out = [], when = o.hook || "off", size = +(o.hook_size || 62), y = hookY(o);
    const style = HOOK_STYLES[o.hook_style] || HOOK_STYLES.white;
    const text = when !== "off" ? mask(hookText(clip, o)) : "";
    if (text) out.push({ outline: "#000000", opacity: 1, rot: 0, ...style, type: "text", id: "hook", text: wrap(text, size), font: HOOK_FONT, size,
                         x: 0.5, y, start: 0, end: when === "start" ? Math.min(4, pl.dur) : 0, anim: when === "start" ? "fade" : "none" });
    if (o.part && clip.n) {
      const rows = out.length ? out[0].text.split("\n").length : 0;
      const py = rows ? y + (rows * size * 0.59 + (style.box ? size * 0.35 : 6) + 50) / frameH : y;
      out.push({ outline: "#000000", opacity: 1, rot: 0, ...HOOK_STYLES[o.hook_style === "dark" ? "white" : "dark"], type: "text", id: "part",
                 text: "Часть " + clip.n, font: HOOK_FONT, size: 38, x: 0.5, y: r(py, 4), start: 0, end: 0, anim: "none" });
    }
    if (o.layout === "retention" && String(o.ret_text || "").trim())
      out.push({ type: "text", id: "ask", text: wrap(o.ret_text, 44, 960, 2), font: HOOK_FONT, size: 44, color: "#FFFFFF", outline: "#000000", outline_w: 4,
                 box: false, opacity: 1, rot: 0, x: 0.5, y: r(+(o.split_share || 0.6) + 130 / frameH, 4), start: 0, end: 0, anim: "none" });
    const ad = adOf(o);
    if (ad && pl.ad) {
      const [a, b] = pl.ad;
      out.push({ type: "image", id: "ad", file: ad.file, x: 0.5, y: ad.y, w: ad.w, key: ad.key, key_color: ad.key_color,
                 similarity: ad.similarity, blend: ad.blend, opacity: 1, rot: 0, start: a, end: b, anim: "fade" });
      if (String(ad.mark || "").trim()) out.push({ type: "text", id: "mark", text: wrap(ad.mark, 26, 900, 2), font: "RubikBlack.ttf", size: 26,
        color: "#FFFFFF", outline: "#000000", outline_w: 3, box: false, opacity: 0.85, rot: 0, x: 0.5, y: 0.79, start: a, end: b, anim: "none" });
    }
    return out;
  }

  const LOOP = 6, SPARK = ["#FFB347", "#FF7A2F", "#FFE08A"], CONFETTI = ["#FF4D6D", "#FFD83D", "#4CC9F0", "#80ED99", "#B388FF", "#FFFFFF"];
  const rnd = (i, k) => { const x = Math.sin(i * 127.1 + k * 311.7) * 43758.5453; return x - Math.floor(x); };
  function drawParticles(ctx, kind, t, W, H) {
    const n = { snow: 70, sparks: 46, confetti: 54 }[kind];
    if (!n) return;
    t = ((t % LOOP) + LOOP) % LOOP;
    const top = (H - W * 16 / 9) / 2, h = W * 16 / 9;   // the loop is 9:16, centred in other formats
    for (let i = 0; i < n; i++) {
      const ph = (t / LOOP * (1 + (i % 3 === 0 ? 1 : 0)) + rnd(i, 1)) % 1;
      const x = rnd(i, 2) + 0.03 * Math.sin(2 * Math.PI * (t / LOOP * (1 + i % 2) + rnd(i, 3)));
      let y, size, alpha, col, turn = 0;
      if (kind === "sparks") { y = 1.04 - ph * (0.5 + 0.5 * rnd(i, 5)); size = 0.0022 + 0.003 * rnd(i, 4); alpha = (1 - ph) ** 1.4; col = SPARK[i % 3]; }
      else {
        y = -0.04 + ph * 1.08; alpha = 0.35 + 0.55 * rnd(i, 6);
        size = kind === "snow" ? 0.0028 + 0.0052 * rnd(i, 4) : 0.008 + 0.007 * rnd(i, 4);
        col = kind === "snow" ? "#FFFFFF" : CONFETTI[i % 6];
        turn = 2 * Math.PI * (t / LOOP * (2 + i % 3) + rnd(i, 7));
      }
      const px = x * W, py = top + y * h, rr = size * W;
      ctx.globalAlpha = alpha; ctx.fillStyle = col;
      if (kind === "confetti") {
        const e = 0.6 * (0.25 + 0.75 * Math.abs(Math.cos(turn * 0.5)));
        ctx.save(); ctx.translate(px, py); ctx.rotate(turn); ctx.fillRect(-rr, -rr * e, 2 * rr, 2 * rr * e); ctx.restore();
      } else { ctx.beginPath(); ctx.arc(px, py, rr, 0, 7); ctx.fill(); }
    }
    ctx.globalAlpha = 1;
  }
  // what lies over the picture and under the text (montage.finish, montage.bar)
  function drawFx(canvas, o, pl, t) {
    const ctx = canvas.getContext("2d"), W = canvas.width, H = canvas.height;
    ctx.clearRect(0, 0, W, H);
    if (o.vignette) {
      const g = ctx.createRadialGradient(W / 2, H / 2, Math.min(W, H) * 0.35, W / 2, H / 2, Math.hypot(W, H) / 2);
      g.addColorStop(0, "rgba(0,0,0,0)"); g.addColorStop(1, "rgba(0,0,0,.62)");
      ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    }
    if (pl.teaser && t >= pl.teaser && t < pl.teaser + 0.3) { ctx.fillStyle = `rgba(255,255,255,${1 - (t - pl.teaser) / 0.3})`; ctx.fillRect(0, 0, W, H); }
    const ad = adOf(o), inAd = ad && pl.ad && t >= pl.ad[0] && t <= pl.ad[1];
    if (inAd && ad.bg !== "none") { ctx.fillStyle = `rgba(0,0,0,${ad.bg === "dim" ? 0.6 : 0.25})`; ctx.fillRect(0, 0, W, H); }
    if (o.particles && o.particles !== "none") drawParticles(ctx, o.particles, t, W, H);
    if (o.bar) { ctx.fillStyle = o.bar_color || "#FFE500"; const h = 10 * W / 1080; ctx.fillRect(0, H - h, W * Math.min(1, t / pl.dur), h); }
    return (TONES[o.tone] || TONES.none)[1] + (inAd && ad.bg === "blur" ? ` blur(${Math.round(canvas.clientWidth / 30)}px)` : "");
  }
  return { TONES, PARTICLES, HOOK_STYLES, AD, adOf, plan, pieceAt, pieceDur, toOut, words, moves, moveAt, wrap, hookText, titles, hookY, drawFx };
})();
if (typeof module !== "undefined") module.exports = MONT;
