/* ClipForge retention backgrounds ("залипалки") — live canvas preview.
 *
 * A JS port of core/retention (Python): the same seeded generator (mulberry32), the same scenes,
 * parameters and "climax at the end" planner, drawn on a <canvas> with a neon glow. The video itself
 * is rendered by Python; this is for choosing a scene and its parameters.
 *
 *   await RetentionPreview.load('retention/scenes.json');   // or RetentionPreview.setScenes(data)
 *   const pv = new RetentionPreview(canvas, 'escape', {rings: 10}, 42, {duration: 15});
 *   pv.play(); pv.stop(); pv.setParams({...}); pv.setSeed(7); pv.restart();
 *   RetentionPreview.randomize('escape', seed) -> params;  RetentionPreview.scenes -> metadata
 */
(function (global) {
  'use strict';

  const TAU = Math.PI * 2;
  const WHITE = [255, 255, 255];
  const GREY = [150, 150, 165];
  let DATA = null;

  // ------------------------------------------------------------------ helpers
  class Rng {
    constructor(seed) { this.s = seed >>> 0; }
    random() {
      this.s = (this.s + 0x6D2B79F5) >>> 0;
      let t = this.s;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    }
    uniform(a, b) { return a + (b - a) * this.random(); }
    randint(a, b) { return a + Math.trunc(this.random() * (b - a + 1)); }
    sign() { return this.random() < 0.5 ? 1 : -1; }
    choice(a) { return a[Math.trunc(this.random() * a.length)]; }
    shuffle(a) {
      for (let i = a.length - 1; i > 0; i--) {
        const j = Math.trunc(this.random() * (i + 1));
        const t = a[i]; a[i] = a[j]; a[j] = t;
      }
      return a;
    }
  }

  const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
  const mod = (a, n) => ((a % n) + n) % n;
  const wrap = (a) => mod(a + Math.PI, TAU) - Math.PI;
  const dim = (c, k) => [clamp(c[0] * k, 0, 255), clamp(c[1] * k, 0, 255), clamp(c[2] * k, 0, 255)];
  const mix = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
  const css = (c) => `rgb(${c[0] | 0},${c[1] | 0},${c[2] | 0})`;
  const hypot = Math.hypot;

  function hexRgb(h) {
    h = String(h).replace('#', '');
    if (h.length === 3) h = h.split('').map((c) => c + c).join('');
    const v = [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
    return v.some(isNaN) ? [214, 182, 117] : v;
  }
  const rgbHex = (c) => '#' + c.map((v) => clamp(Math.trunc(v), 0, 255).toString(16).padStart(2, '0')).join('').toUpperCase();

  // colorsys (Python) HLS
  function rgbToHls(r, g, b) {
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
    const l = (mn + mx) / 2;
    if (mn === mx) return [0, l, 0];
    const s = l <= 0.5 ? (mx - mn) / (mx + mn) : (mx - mn) / (2 - mx - mn);
    const rc = (mx - r) / (mx - mn), gc = (mx - g) / (mx - mn), bc = (mx - b) / (mx - mn);
    let h = r === mx ? bc - gc : g === mx ? 2 + rc - bc : 4 + gc - rc;
    return [mod(h / 6, 1), l, s];
  }
  function hlsToRgb(h, l, s) {
    if (s === 0) return [l, l, l];
    const m2 = l <= 0.5 ? l * (1 + s) : l + s - l * s, m1 = 2 * l - m2;
    const v = (hue) => {
      hue = mod(hue, 1);
      if (hue < 1 / 6) return m1 + (m2 - m1) * hue * 6;
      if (hue < 0.5) return m2;
      if (hue < 2 / 3) return m1 + (m2 - m1) * (2 / 3 - hue) * 6;
      return m1;
    };
    return [v(h + 1 / 3), v(h), v(h - 1 / 3)];
  }
  function hsvToRgb(h, s, v) {
    const i = Math.trunc(h * 6), f = h * 6 - i, p = v * (1 - s), q = v * (1 - s * f), t = v * (1 - s * (1 - f));
    return [[v, t, p], [q, v, p], [p, v, t], [p, q, v], [t, p, v], [v, p, q]][mod(i, 6)];
  }

  function paletteColors(p) {
    const name = p.palette || 'neon';
    if (name === 'custom') {
      const c = hexRgb(p.color || '#D6B675');
      const [h, l, s] = rgbToHls(c[0] / 255, c[1] / 255, c[2] / 255);
      return [[0, 0], [0.04, 0.12], [-0.04, -0.08], [0.08, 0.2], [-0.08, 0.05], [0.02, -0.15]].map(([dh, dl]) =>
        hlsToRgb(mod(h + dh, 1), Math.max(0.15, Math.min(0.9, l + dl)), s).map((v) => Math.trunc(v * 255)));
    }
    return (DATA.palettes[name] || DATA.palettes.neon).map(hexRgb);
  }

  function meta(id) {
    const m = DATA && DATA.scenes.find((s) => s.id === id);
    if (!m) throw new Error('unknown retention scene: ' + id);
    return m;
  }

  function resolveParams(id, params) {
    params = params || {};
    const out = {};
    for (const d of meta(id).params) {
      let v = params[d.key] !== undefined ? params[d.key] : d.default;
      if (d.type === 'range') {
        v = Number(v);
        if (isNaN(v)) v = d.default;
        v = clamp(v, d.min, d.max);
        if (Number.isInteger(d.step) && Number.isInteger(d.min)) v = Math.round(v);
      } else if (d.type === 'bool') {
        v = typeof v === 'boolean' ? v : ['1', 'true', 'yes', 'on'].includes(String(v).toLowerCase());
      } else if (d.type === 'select') {
        if (!d.options.some((o) => o.value === v)) v = d.default;
      } else if (d.type === 'color') {
        v = rgbHex(hexRgb(v));
      }
      out[d.key] = v;
    }
    return out;
  }

  function randomize(id, rng) {
    if (rng === undefined || rng === null) rng = new Rng((Date.now() * 2654435761) >>> 0);
    else if (typeof rng === 'number') rng = new Rng(rng);
    const out = {};
    for (const d of meta(id).params) {
      if (d.rand === false) { out[d.key] = d.default; continue; }
      if (d.type === 'range') {
        const [lo, hi] = d.rand || [d.min, d.max];
        let v = lo + (hi - lo) * rng.random();
        v = Math.round(v / d.step) * d.step;
        v = clamp(Math.round(v * 1e6) / 1e6, d.min, d.max);
        if (Number.isInteger(d.step)) v = Math.round(v);
        out[d.key] = v;
      } else if (d.type === 'bool') out[d.key] = rng.random() < 0.5;
      else if (d.type === 'select') out[d.key] = rng.choice(d.options).value;
      else if (d.type === 'color') out[d.key] = rgbHex(hlsToRgb(rng.random(), 0.6, 0.9).map((v) => v * 255));
    }
    if ('bg_color' in out) out.bg_color = rgbHex(hlsToRgb(rng.random(), 0.04, 0.5).map((v) => v * 255));
    if (out.palette === 'custom' && rng.random() < 0.7) out.palette = 'neon';
    return out;
  }

  // ------------------------------------------------------------------ drawing
  class Canvas {
    constructor(el, W, H, p, pal, seed) {
      this.el = el; this.W = W; this.H = H;
      el.width = W; el.height = H;
      this.ctx = el.getContext('2d');
      this.s = Math.min(W / 1080, H / 960);
      this.trail = Number(p.trail || 0);
      this.glow = Number(p.glow === undefined ? 1 : p.glow);
      const mk = (w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; return c; };
      this.layer = mk(W, H);
      this.l = this.layer.getContext('2d');
      this.l.lineCap = 'round'; this.l.lineJoin = 'round';
      this.l.fillStyle = '#000'; this.l.fillRect(0, 0, W, H);
      this.small = mk(Math.max(1, W >> 2), Math.max(1, H >> 2));
      this.sc = this.small.getContext('2d');
      this.bg = mk(W, H);
      this.paintBackground(p, pal, seed);
      this.pix = mk(1, 1);
    }

    paintBackground(p, pal, seed) {
      const g = this.bg.getContext('2d'), W = this.W, H = this.H;
      const base = hexRgb(p.bg_color || '#07070C'), tint = pal[0];
      const kind = p.background || 'gradient';
      g.fillStyle = css(base); g.fillRect(0, 0, W, H);
      if (kind === 'gradient') {
        const lg = g.createLinearGradient(0, 0, 0, H);
        lg.addColorStop(0, css(base.map((v, i) => clamp(v * 1.5 + tint[i] * 0.07, 0, 255))));
        lg.addColorStop(1, css(base.map((v) => v * 0.6)));
        g.fillStyle = lg; g.fillRect(0, 0, W, H);
        const rg = g.createRadialGradient(W / 2, H / 2, 0, W / 2, H / 2, Math.hypot(W, H) / 2);
        rg.addColorStop(0, 'rgba(0,0,0,0)'); rg.addColorStop(1, 'rgba(0,0,0,0.55)');
        g.fillStyle = rg; g.fillRect(0, 0, W, H);
      } else if (kind === 'grid') {
        const step = Math.max(8, Math.trunc(60 * this.s));
        g.fillStyle = css(base.map((v, i) => clamp(v * 1.6 + tint[i] * 0.1 + 6, 0, 255)));
        for (let y = 0; y < H; y += step) g.fillRect(0, y, W, 1);
        for (let x = 0; x < W; x += step) g.fillRect(x, 0, 1, H);
      } else if (kind === 'stars') {
        const r = new Rng((seed ^ 0x9E3779B9) >>> 0);
        const n = Math.trunc(160 * W * H / (1080 * 960)) + 20;
        for (let i = 0; i < n; i++) {
          const x = Math.trunc(r.random() * W), y = Math.trunc(r.random() * H), b = 60 + 140 * r.random();
          const rad = r.random() < 0.85 ? 1 : 2;
          g.fillStyle = css([b * 1.05, b, b]);
          g.beginPath(); g.arc(x, y, rad * Math.max(0.6, this.s * 1.4), 0, TAU); g.fill();
        }
      } else if (kind === 'city') {   // haze low over the horizon and the dark outline of a city in front of it
        g.globalCompositeOperation = 'lighter';
        g.fillStyle = css(tint.map((v) => v * 0.04)); g.fillRect(0, 0, W, H);
        const lg = g.createLinearGradient(0, H * 0.45, 0, H);
        lg.addColorStop(0, 'rgb(0,0,0)'); lg.addColorStop(1, 'rgb(34,34,34)');
        g.fillStyle = lg; g.fillRect(0, H * 0.45, W, H * 0.55);
        g.globalCompositeOperation = 'source-over';
        const r = new Rng((seed ^ 0x51ED270B) >>> 0), s = this.s;
        g.fillStyle = css(base.map((v) => v * 0.5));
        let x = -r.random() * 40 * s;
        while (x < W) {
          const w = (22 + 50 * r.random()) * s, h = H * (0.07 + 0.26 * r.random() ** 1.6);
          g.fillRect(Math.trunc(x), Math.trunc(H - h), Math.trunc(x + w) - Math.trunc(x), H - Math.trunc(H - h));
          if (r.random() < 0.22) {   // a spire
            const sx = x + w / 2;
            g.beginPath(); g.moveTo(sx - w * 0.18, H - h); g.lineTo(sx + w * 0.18, H - h); g.lineTo(sx, H - h - h * 0.35); g.closePath(); g.fill();
          }
          x += w + r.random() * 6 * s;
        }
      }
    }

    begin() {
      const l = this.l;
      l.globalAlpha = 1;
      l.fillStyle = this.trail > 0.01 ? `rgba(0,0,0,${1 - this.trail})` : '#000';
      l.fillRect(0, 0, this.W, this.H);
    }

    end() {
      const c = this.ctx;
      c.globalCompositeOperation = 'source-over'; c.globalAlpha = 1;
      c.drawImage(this.bg, 0, 0);
      c.globalCompositeOperation = 'lighter';
      c.drawImage(this.layer, 0, 0);
      if (this.glow > 0.01) {
        const sc = this.sc, sw = this.small.width, sh = this.small.height;
        sc.filter = 'none'; sc.globalCompositeOperation = 'source-over';
        sc.fillStyle = '#000'; sc.fillRect(0, 0, sw, sh);
        sc.filter = `blur(${Math.max(1, 5 * this.s * 0.5)}px)`;
        sc.drawImage(this.layer, 0, 0, sw, sh);
        sc.filter = 'none';
        let a = 1.6 * this.glow;
        while (a > 0.01) {
          c.globalAlpha = Math.min(1, a);
          c.drawImage(this.small, 0, 0, this.W, this.H);
          a -= 1;
        }
      }
      c.globalCompositeOperation = 'source-over'; c.globalAlpha = 1;
    }

    circle(x, y, r, col, th = -1) {
      if (r <= 0) return;
      const l = this.l;
      l.beginPath(); l.arc(x, y, r, 0, TAU);
      if (th < 0) { l.fillStyle = css(col); l.fill(); } else { l.strokeStyle = css(col); l.lineWidth = Math.max(1, th); l.stroke(); }
    }
    arc(x, y, r, a0, a1, col, th = 2) {
      if (r <= 0 || a1 <= a0) return;
      const l = this.l;
      l.beginPath(); l.arc(x, y, r, a0, a1);
      l.strokeStyle = css(col); l.lineWidth = Math.max(1, th); l.stroke();
    }
    pie(x, y, r, a0, a1, col) {
      const l = this.l;
      l.beginPath(); l.moveTo(x, y); l.arc(x, y, r, a0, a1); l.closePath();
      l.fillStyle = css(col); l.fill();
    }
    line(x0, y0, x1, y1, col, th = 2) {
      const l = this.l;
      l.beginPath(); l.moveTo(x0, y0); l.lineTo(x1, y1);
      l.strokeStyle = css(col); l.lineWidth = Math.max(1, th); l.stroke();
    }
    poly(pts, col, fill = true, th = 2, closed = true) {
      const l = this.l;
      l.beginPath(); l.moveTo(pts[0][0], pts[0][1]);
      for (let i = 1; i < pts.length; i++) l.lineTo(pts[i][0], pts[i][1]);
      if (closed) l.closePath();
      if (fill) { l.fillStyle = css(col); l.fill(); } else { l.strokeStyle = css(col); l.lineWidth = Math.max(1, th); l.stroke(); }
    }
    polys(list, col, fill = true, th = 1) {   // many polygons of one colour at once
      if (!list.length) return;
      const l = this.l;
      l.beginPath();
      for (const pts of list) {
        l.moveTo(pts[0][0], pts[0][1]);
        for (let i = 1; i < pts.length; i++) l.lineTo(pts[i][0], pts[i][1]);
        l.closePath();
      }
      if (fill) { l.fillStyle = css(col); l.fill(); } else { l.strokeStyle = css(col); l.lineWidth = Math.max(1, th); l.stroke(); }
    }
    rect(x0, y0, x1, y1, col, fill = true, th = 2) { this.poly([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], col, fill, th); }
    text(s, x, y, size, col, align = 'center') {
      const l = this.l;
      l.font = `${Math.max(6, size / 0.72)}px "Russo One", "Montserrat", Arial, sans-serif`;
      l.textAlign = align; l.textBaseline = 'middle';
      l.fillStyle = css(col);
      l.fillText(String(s), x, y + size * 0.05);
    }
    image(rgb, cols, rows, x, y, scale) {
      if (this.pix.width !== cols || this.pix.height !== rows) { this.pix.width = cols; this.pix.height = rows; this.pixData = null; }
      const pc = this.pix.getContext('2d');
      if (!this.pixData) this.pixData = pc.createImageData(cols, rows);
      const d = this.pixData.data;
      for (let i = 0, j = 0; i < rows * cols; i++, j += 3) {
        d[i * 4] = rgb[j]; d[i * 4 + 1] = rgb[j + 1]; d[i * 4 + 2] = rgb[j + 2];
        d[i * 4 + 3] = (rgb[j] | rgb[j + 1] | rgb[j + 2]) ? 255 : 0;
      }
      pc.putImageData(this.pixData, 0, 0);
      const l = this.l;
      l.imageSmoothingEnabled = false;
      l.drawImage(this.pix, Math.round(x), Math.round(y), cols * scale, rows * scale);
      l.imageSmoothingEnabled = true;
    }
  }

  // ------------------------------------------------------------------ scene base
  class Debris {
    constructor(g) { this.g = g; this.items = []; }
    add(t, x, y, vx, vy, life, size, color, kind = 0, ang = 0, spin = 0) {
      this.items.push([t, x, y, vx, vy, life, size, color, kind, ang, spin]);
    }
    prune(t) { this.items = this.items.filter((it) => t - it[0] < it[5]); }
    draw(cv, t, cam = 0) {
      const g = this.g;
      for (const [t0, x, y, vx, vy, life, size, color, kind, ang, spin] of this.items) {
        const tau = t - t0;
        if (tau < 0 || tau >= life) continue;
        const a = 1 - tau / life;
        const px = x + vx * tau, py = y + vy * tau + 0.5 * g * tau * tau - cam;
        const c = dim(color, 0.35 + 0.65 * a);
        if (kind === 0) cv.circle(px, py, size * (0.35 + 0.65 * a), c);
        else if (kind === 2) {   // a glass shard
          const an = ang + spin * tau;
          cv.poly([[px + Math.cos(an) * size * 0.6, py + Math.sin(an) * size * 0.6],
            [px + Math.cos(an + 2.3) * size * 0.35, py + Math.sin(an + 2.3) * size * 0.35],
            [px + Math.cos(an + 3.9) * size * 0.45, py + Math.sin(an + 3.9) * size * 0.45]],
          mix(c, WHITE, 0.35 * (0.5 + 0.5 * Math.sin(an * 2)) * a));
        } else {   // 1: a piece, 3: a thin thread
          const an = ang + spin * tau, dx = Math.cos(an) * size * 0.5, dy = Math.sin(an) * size * 0.5;
          cv.line(px - dx, py - dy, px + dx, py + dy, c, kind === 1 ? Math.max(1.5, size * 0.22) : 1.5);
        }
      }
    }
  }

  class Scene {
    constructor(p, rng, W, H, deadline) {
      this.p = p; this.rng = rng; this.W = W; this.H = H;
      this.s = Math.min(W / 1080, H / 960);
      this.cx = W / 2; this.cy = H / 2;
      this.t = 0; this.steps = 0;
      this.deadline = deadline === undefined ? null : deadline;
      this.ease = 1; this.easeI = 1;
      this.doneT = null;
      this.events = [];
      this.pal = paletteColors(p);
      this.fx = new Debris(700 * this.s);
      this.setup();
    }
    static get MAX_TRAIL() { return 0.95; }
    col(i) { const n = this.pal.length; return this.pal[mod(Math.trunc(i), n)]; }
    emit(kind, strength = 1) { this.events.push([this.t, kind, clamp(Number(strength), 0, 1)]); }
    get done() { return this.doneT !== null; }
    climax() { if (this.doneT === null) { this.doneT = this.t; this.emit('finish', 1); this.onClimax(); } }
    onClimax() {}
    burst(x, y, n, speed, color, life = 0.9, size = 4, kind = 0, a0 = 0, a1 = TAU, vx = 0, vy = 0) {
      const r = this.rng;
      for (let i = 0; i < Math.trunc(n); i++) {
        const a = a0 + (a1 - a0) * r.random();
        const v = speed * (0.35 + 0.65 * r.random());
        this.fx.add(this.t, x, y, vx + Math.cos(a) * v, vy + Math.sin(a) * v, life * (0.6 + 0.4 * r.random()),
          size * (0.7 + 0.6 * r.random()), color, kind, r.random() * TAU, (r.random() - 0.5) * 12);
      }
    }
    shatterArc(x, y, R, a0, a1, color, th, speed, w = 0) {
      const r = this.rng;
      const n = Math.trunc(clamp((a1 - a0) * R / (22 * this.s), 4, 70));
      for (let i = 0; i < n; i++) {
        const a = a0 + (a1 - a0) * (i + 0.5) / n;
        const px = x + Math.cos(a) * R, py = y + Math.sin(a) * R;
        const v = speed * (0.4 + 0.6 * r.random());
        const vx = Math.cos(a) * v - Math.sin(a) * R * w, vy = Math.sin(a) * v + Math.cos(a) * R * w;
        this.fx.add(this.t, px, py, vx, vy, 0.9 + 0.8 * r.random(), (a1 - a0) * R / n * 0.9, color, 1,
          a + Math.PI / 2, (r.random() - 0.5) * 10);
      }
      for (let i = 0; i < Math.trunc(n / 2); i++) {
        const a = a0 + (a1 - a0) * r.random();
        const sx = Math.cos(a) * speed * 1.4 * r.random();
        const sy = Math.sin(a) * speed * 1.4 * r.random();
        this.fx.add(this.t, x + Math.cos(a) * R, y + Math.sin(a) * R, sx, sy, 0.5 + 0.5 * r.random(), th * 0.6, WHITE, 0);
      }
    }
    shatterGlass(x, y, R, a0, a1, color, th, speed, w = 0) {
      const r = this.rng, n = Math.trunc(clamp((a1 - a0) * R / (16 * this.s), 6, 90));
      for (let i = 0; i < n; i++) {
        const a = a0 + (a1 - a0) * (i + r.random()) / n;
        const rr = R + (r.random() - 0.5) * th;
        const px = x + Math.cos(a) * rr, py = y + Math.sin(a) * rr;
        const v = speed * (0.3 + 0.7 * r.random());
        const vx = Math.cos(a) * v - Math.sin(a) * R * w;
        const vy = Math.sin(a) * v + Math.cos(a) * R * w - speed * 0.3 * r.random();
        this.fx.add(this.t, px, py, vx, vy, 1.0 + 0.9 * r.random(), Math.max(th * 1.4, 10 * this.s) * (0.6 + 0.8 * r.random()),
          color, 2, r.random() * TAU, (r.random() - 0.5) * 14);
      }
      for (let i = 0; i < Math.trunc(n / 2); i++) {
        const a = a0 + (a1 - a0) * r.random(), v = speed * 1.5 * r.random();
        this.fx.add(this.t, x + Math.cos(a) * R, y + Math.sin(a) * R, Math.cos(a) * v, Math.sin(a) * v,
          0.4 + 0.5 * r.random(), Math.max(1.5, th * 0.35), WHITE, 0);
      }
    }
    update(dt) {
      this.govern(dt);
      this.step(dt);
      this.t += dt;
      this.steps += 1;
      if (this.steps % 60 === 0) this.fx.prune(this.t);
    }
    govern(dt) {
      if (this.deadline === null || this.doneT !== null) return;
      const err = Math.min(1, this.t / this.deadline) - this.progress();
      this.easeI = clamp(this.easeI * Math.exp(2.5 * err * dt), 0.35, 3);
      this.ease = clamp(this.easeI * (1 + 1.5 * err), 0.35, 3);
    }
    progress() { return 0; }
    forceFinish() { this.climax(); }
  }

  function fitRings(n, inner, spacing, limit) {
    const outer = inner + (n - 1) * spacing;
    if (outer > limit) { const k = limit / outer; inner *= k; spacing *= k; }
    const R = [];
    for (let i = 0; i < n; i++) R.push(inner + i * spacing);
    return R;
  }

  // ------------------------------------------------------------------ scenes: round arenas
  class Escape extends Scene {
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.n = Math.trunc(p.rings);
      this.R = fitRings(this.n, p.inner * s, p.spacing * s, Math.min(this.W, this.H) / 2 - 24 * s);
      this.th = Math.max(2, p.thick * s);
      this.k = 0;
      this.phase = r.random() * TAU;
      this.spin = p.spin * Math.PI / 180; this.shift = p.shift * Math.PI / 180;
      this.g = p.gravity * s; this.v0 = p.speed * s;
      const sp = this.n > 1 ? this.R[1] - this.R[0] : this.R[0];
      this.rmax = Math.min(60 * s, this.R[0] * 0.5, (sp - this.th) * 0.45);   // a ball never spans two rings
      this.balls = [];
      for (let i = 0; i < Math.trunc(p.balls); i++) {
        const a = r.random() * TAU, off = r.random() * this.R[0] * 0.3;
        this.balls.push([this.cx + Math.cos(a) * off, this.cy + Math.sin(a) * off,
          Math.cos(a + 1.3) * this.v0, Math.sin(a + 1.3) * this.v0, Math.min(p.ball * s, this.rmax), i]);
      }
    }
    ringColor(i) { return this.p.gradient && this.n > 1 ? mix(this.col(0), this.col(1), i / (this.n - 1)) : this.col(i); }
    ringDir(i) { return (this.p.alt && i % 2) ? -1 : 1; }
    ringAngle(i) { return this.phase + i * this.shift + this.ringDir(i) * this.spin * this.t; }
    gap() {
      const e = this.ease >= 0.5 ? this.ease : 0.5 - (0.5 - this.ease) * 3;   // far ahead: the gaps close
      return clamp(this.p.gap * Math.PI / 180 * clamp(e, 0.05, 1.6), 0.05, 5.0);
    }
    progress() { return this.k / this.n; }
    step(dt) {
      const gap = this.gap();
      for (const b of this.balls) {
        const before = hypot(b[0] - this.cx, b[1] - this.cy);
        b[3] += this.g * dt; b[0] += b[2] * dt; b[1] += b[3] * dt;
        if (this.k < this.n) this.collide(b, gap, before);
      }
    }
    collide(b, gap, before) {
      const R = this.R[this.k], th = this.th, r = b[4];
      const dx = b[0] - this.cx, dy = b[1] - this.cy, d = hypot(dx, dy) || 1e-9;
      if (d + r < R - th / 2) return;
      if (d - r > R + th / 2) { this.breakRing(this.k); return; }
      const rel = wrap(Math.atan2(dy, dx) - this.ringAngle(this.k));
      if (Math.abs(rel) < gap / 2 - Math.asin(Math.min(1, r / R))) return;
      const nx = dx / d, ny = dy / d, vn = b[2] * nx + b[3] * ny;
      if (before < R) {   // the side it came from: a fast ball must not tunnel through a closed wall
        b[0] = this.cx + nx * (R - th / 2 - r); b[1] = this.cy + ny * (R - th / 2 - r);
        if (vn > 0) this.bounce(b, nx, ny, vn);
      } else {
        b[0] = this.cx + nx * (R + th / 2 + r); b[1] = this.cy + ny * (R + th / 2 + r);
        if (vn < 0) this.bounce(b, nx, ny, vn);
      }
    }
    bounce(b, nx, ny, vn) {
      b[2] -= 2 * vn * nx; b[3] -= 2 * vn * ny;
      const sp = hypot(b[2], b[3]);
      if (sp < this.v0 * 0.6) { const k = this.v0 / Math.max(sp, 1e-6); b[2] *= k; b[3] *= k; }
      b[4] = Math.min(b[4] + this.p.grow * this.s, this.rmax);
      this.emit('bounce', Math.abs(vn) / (this.v0 * 1.5));
    }
    breakRing(i) {
      const a = this.ringAngle(i), gap = this.gap();
      this.shatterArc(this.cx, this.cy, this.R[i], a + gap / 2, a + TAU - gap / 2, this.ringColor(i), this.th, 260 * this.s,
        this.ringDir(i) * this.spin);
      this.emit('break', 0.55 + 0.45 * (i + 1) / this.n);
      this.k += 1;
      if (this.k >= this.n) this.climax();
    }
    onClimax() { for (const b of this.balls) this.burst(b[0], b[1], 40, 700 * this.s, this.col(b[5] + 2), 1.4, 5 * this.s); }
    forceFinish() { while (this.k < this.n) this.breakRing(this.k); }
    draw(cv) {
      const gap = this.gap();
      for (let i = this.k; i < this.n; i++) {
        const a = this.ringAngle(i);
        cv.arc(this.cx, this.cy, this.R[i], a + gap / 2, a + TAU - gap / 2, this.ringColor(i), this.th);
      }
      for (const b of this.balls) {
        const c = this.p.gradient ? WHITE : this.col(b[5] + 2);
        cv.circle(b[0], b[1], b[4], c);
        cv.circle(b[0], b[1], b[4] * 0.55, mix(c, WHITE, 0.7));
      }
      this.fx.draw(cv, this.t);
    }
  }

  class Comet extends Scene {
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.n = Math.trunc(p.rings); this.m = Math.trunc(p.segments);
      this.R = fitRings(this.n, p.inner * s, p.spacing * s, Math.min(this.W, this.H) / 2 - 24 * s);
      this.th = Math.max(2, p.thick * s);
      this.hp0 = Number(p.hp);
      this.hp = []; for (let i = 0; i < this.n; i++) this.hp.push(new Float64Array(this.m).fill(this.hp0));
      this.k = 0;
      this.spin = p.spin * Math.PI / 180;
      this.phase = r.random() * TAU;
      this.v0 = p.speed * s; this.pull = p.pull * s; this.r = p.ball * s;
      const a = r.random() * TAU, off = this.R[0] * 0.45;
      this.x = this.cx + Math.cos(a) * off; this.y = this.cy + Math.sin(a) * off;
      const d = a + Math.PI / 2 * r.sign() + (r.random() - 0.5) * 0.6;
      this.vx = Math.cos(d) * this.v0; this.vy = Math.sin(d) * this.v0;
      this.tail = []; this.tailN = Math.trunc(p.tail);
    }
    ringAngle(i) { return this.phase + i * 0.7 + (i % 2 ? -1 : 1) * this.spin * this.t; }
    alive(k) { let c = 0; for (const v of this.hp[k]) if (v > 0) c++; return c; }
    progress() {
      if (this.k >= this.n) return 1;
      const part = 1 - this.alive(this.k) / this.m;
      return (this.k + Math.min(1, part * 3) * 0.6) / this.n;
    }
    step(dt) {
      const dx = this.cx - this.x, dy = this.cy - this.y, d = hypot(dx, dy) || 1e-9;
      this.vx += this.pull * dx / d * dt; this.vy += this.pull * dy / d * dt;
      const sp = hypot(this.vx, this.vy) || 1e-9;
      this.vx = this.vx / sp * this.v0; this.vy = this.vy / sp * this.v0;
      const nsub = Math.max(1, Math.ceil(this.v0 * dt / (0.5 * this.r)));
      for (let q = 0; q < nsub; q++) {
        this.x += this.vx * dt / nsub; this.y += this.vy * dt / nsub;
        if (this.k < this.n) this.collide();
      }
      if (this.steps % 2 === 0) {
        this.tail.push([this.x, this.y]);
        if (this.tail.length > this.tailN) this.tail.shift();
      }
    }
    collide() {
      const k = this.k, R = this.R[k], th = this.th, r = this.r, m = this.m, hp = this.hp[k];
      const dx = this.x - this.cx, dy = this.y - this.cy, d = hypot(dx, dy) || 1e-9;
      if (d + r < R - th / 2) return;
      if (d - r > R + th / 2) { this.crumble(k); return; }
      const rot = this.ringAngle(k), local = mod(Math.atan2(dy, dx) - rot, TAU), seg = TAU / m;
      const ah = Math.asin(Math.min(1, r / R));
      const i0 = Math.floor((local - ah) / seg), i1 = Math.floor((local + ah) / seg);
      const hit = [];
      for (let i = i0; i <= i1; i++) if (hp[mod(i, m)] > 0) hit.push(mod(i, m));
      if (!hit.length) return;
      const nx = dx / d, ny = dy / d, vn = this.vx * nx + this.vy * ny, side = d < R ? -1 : 1;
      this.x = this.cx + nx * (R + side * (th / 2 + r)); this.y = this.cy + ny * (R + side * (th / 2 + r));
      if (vn * side < 0) {
        this.vx -= 2 * vn * nx; this.vy -= 2 * vn * ny;
        const jit = (this.rng.random() - 0.5) * 0.3, c = Math.cos(jit), sn = Math.sin(jit);
        const vx = this.vx * c - this.vy * sn, vy = this.vx * sn + this.vy * c;
        this.vx = vx; this.vy = vy;
      }
      let i = mod(Math.trunc(local / seg), m);
      if (hp[i] <= 0) i = hit[0];
      const span = Math.trunc(Math.max(0, this.ease - 1) * 1.5);
      let broke = false;
      for (let j0 = i - span; j0 <= i + span; j0++) {
        const j = mod(j0, m);
        if (hp[j] <= 0) continue;
        hp[j] -= this.ease;
        if (hp[j] <= 0) {
          const a = rot + (j + 0.5) * seg;
          this.shatterArc(this.cx, this.cy, R, a - seg / 2, a + seg / 2, this.col(k), th, 300 * this.s);
          broke = true;
        }
      }
      this.emit(broke ? 'break' : 'bounce', broke ? 0.35 : 0.6);
    }
    crumble(k) {
      const rot = this.ringAngle(k), seg = TAU / this.m;
      for (let i = 0; i < this.m; i++) {
        if (this.hp[k][i] > 0) {
          const a = rot + i * seg;
          this.shatterArc(this.cx, this.cy, this.R[k], a, a + seg, this.col(k), this.th, 220 * this.s, (k % 2 ? -1 : 1) * this.spin);
          this.hp[k][i] = 0;
        }
      }
      this.emit('break', 0.6 + 0.4 * (k + 1) / this.n);
      this.k += 1;
      if (this.k >= this.n) this.climax();
    }
    onClimax() { this.burst(this.x, this.y, 50, 800 * this.s, this.col(this.n), 1.5, 5 * this.s); }
    forceFinish() { while (this.k < this.n) this.crumble(this.k); }
    draw(cv) {
      const seg = TAU / this.m;
      for (let k = this.k; k < this.n; k++) {
        const rot = this.ringAngle(k), c = this.col(k), hp = this.hp[k];
        let i = 0;
        while (i < this.m) {
          if (hp[i] <= 0) { i++; continue; }
          const full = hp[i] >= this.hp0;
          let j = i;
          while (j + 1 < this.m && hp[j + 1] > 0 && (hp[j + 1] >= this.hp0) === full) j++;
          cv.arc(this.cx, this.cy, this.R[k], rot + i * seg + 0.01, rot + (j + 1) * seg - 0.01, full ? c : dim(c, 0.5), this.th);
          i = j + 1;
        }
      }
      const n = this.tail.length, head = this.col(this.n + 1);
      for (let i = 1; i < n; i++) {
        const f = i / n, [x0, y0] = this.tail[i - 1], [x1, y1] = this.tail[i];
        cv.line(x0, y0, x1, y1, dim(mix(head, WHITE, f * 0.4), 0.15 + 0.85 * f), Math.max(1, this.r * 1.8 * f));
      }
      cv.circle(this.x, this.y, this.r, head);
      cv.circle(this.x, this.y, this.r * 0.6, WHITE);
      this.fx.draw(cv, this.t);
    }
  }

  class Duplicator extends Scene {
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.A = Math.min(this.W, this.H) / 2 - 16 * s;
      this.T = Math.min(p.trap * s, this.A * 0.8);
      this.span = p.span * Math.PI / 180; this.w = p.spin * Math.PI / 180;
      this.a0 = r.random() * TAU;
      this.th = p.thick * s; this.goal = Math.trunc(p.goal);
      this.r = p.ball * s; this.v0 = p.speed * s; this.g = p.gravity * s;
      const a = r.random() * TAU;
      this.balls = [{ x: this.cx, y: this.cy, vx: Math.cos(a) * this.v0, vy: Math.sin(a) * this.v0, cool: 0, ci: 0 }];
      this.traps = true; this.flash = -9;
    }
    trapAngles() { return [this.a0 + this.w * this.t, this.a0 + Math.PI - this.w * this.t]; }
    progress() { return Math.min(1, Math.log(this.balls.length) / Math.log(this.goal)); }
    step(dt) {
      const bs = this.balls;
      let wallHit = false;
      const D = [], NX = [], NY = [];
      for (const b of bs) {
        b.vy += this.g * dt; b.x += b.vx * dt; b.y += b.vy * dt;
        const d = hypot(b.x - this.cx, b.y - this.cy) + 1e-9, nx = (b.x - this.cx) / d, ny = (b.y - this.cy) / d;
        if (d + this.r > this.A) {
          const vn = b.vx * nx + b.vy * ny;
          if (vn > 0) { b.vx -= 2 * vn * nx; b.vy -= 2 * vn * ny; wallHit = true; }
          b.x = this.cx + nx * (this.A - this.r); b.y = this.cy + ny * (this.A - this.r);
        }
        D.push(d); NX.push(nx); NY.push(ny);
      }
      if (wallHit) this.emit('tick', 0.3);
      if (!this.traps) return;
      const n0 = bs.length, half = this.span / 2 + this.r / this.T;
      for (const ta of this.trapAngles()) {
        for (let i = 0; i < n0; i++) {
          if (Math.abs(D[i] - this.T) >= this.r + this.th / 2) continue;
          if (Math.abs(wrap(Math.atan2(NY[i], NX[i]) - ta)) < half) this.hitTrap(i, D[i], NX[i], NY[i]);
          if (!this.traps) return;
        }
      }
    }
    hitTrap(i, d, nx, ny) {
      const b = this.balls[i], side = d < this.T ? -1 : 1, rr = this.T + side * (this.th / 2 + this.r);
      b.x = this.cx + nx * rr; b.y = this.cy + ny * rr;
      const vn = b.vx * nx + b.vy * ny;
      if (vn * side < 0) { b.vx -= 2 * vn * nx; b.vy -= 2 * vn * ny; }
      this.emit('bounce', 0.4);
      const n = this.balls.length;
      if (n >= this.goal || b.cool > this.t) return;
      b.cool = this.t + 0.2;
      if (this.rng.random() >= Math.min(1, this.p.chance / 100 * this.ease)) return;
      const rot = (0.35 + 0.5 * this.rng.random()) * this.rng.sign(), c = Math.cos(rot), sn = Math.sin(rot);
      this.balls.push({ x: b.x, y: b.y, vx: b.vx * c - b.vy * sn, vy: b.vx * sn + b.vy * c, cool: this.t + 0.2, ci: n % 6 });
      this.emit('pop', 0.3 + 0.7 * n / this.goal);
      if (n + 1 >= this.goal) this.climax();
    }
    onClimax() {
      this.traps = false; this.flash = this.t;
      for (const ta of this.trapAngles())
        this.shatterArc(this.cx, this.cy, this.T, ta - this.span / 2, ta + this.span / 2, this.col(0), this.th, 420 * this.s);
    }
    draw(cv) {
      cv.circle(this.cx, this.cy, this.A, dim(this.col(4), 0.5), 2 * this.s);
      if (this.traps) this.trapAngles().forEach((ta, j) => cv.arc(this.cx, this.cy, this.T, ta - this.span / 2, ta + this.span / 2, this.col(j), this.th));
      for (const b of this.balls) {
        const c = this.col(b.ci + 2);
        cv.circle(b.x, b.y, this.r, c);
        cv.circle(b.x, b.y, this.r * 0.45, mix(c, WHITE, 0.7));
      }
      cv.text(this.balls.length, this.cx, this.cy, 46 * this.s, this.t - this.flash > 0.4 ? WHITE : this.col(1));
      this.fx.draw(cv, this.t);
    }
  }

  class Lasers extends Scene {
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.n = Math.trunc(p.teams);
      this.A = Math.min(this.W, this.H) / 2 - 16 * s;
      this.Rc = this.A * 0.56;
      this.cr = Math.min(p.core * s, this.Rc * Math.sin(Math.PI / this.n) * 0.8);
      this.hp0 = Number(p.hp);
      this.phase = r.random() * TAU;
      this.orbit = p.orbit * Math.PI / 180;
      this.m = Math.trunc(p.beams);
      this.cores = [];
      for (let i = 0; i < this.n; i++) {
        const ang = r.random() * TAU, sg = r.sign(), k = 0.7 + 0.6 * r.random();
        this.cores.push({ base: this.phase + TAU * i / this.n, ang, w: sg * p.spin * Math.PI / 180 * k, hp: this.hp0, alive: true, zap: 0, hit: -9, by: i });
      }
      this.owner = []; for (let i = 0; i < this.n; i++) this.owner.push(i);
      this.beams = []; this.aliveN = this.n;
    }
    corePos(i) { const a = this.cores[i].base + this.orbit * this.t; return [this.cx + Math.cos(a) * this.Rc, this.cy + Math.sin(a) * this.Rc]; }
    progress() {
      let lost = 0; for (const c of this.cores) lost += this.hp0 - Math.max(0, c.hp);
      return Math.min(1, lost / this.hp0 / (this.n - 1));
    }
    step(dt) {
      const pos = this.cores.map((_, i) => this.corePos(i));
      this.beams = [];
      this.cores.forEach((c, i) => {
        if (!c.alive) return;
        c.ang += c.w * dt;
        const [x0, y0] = pos[i];
        for (let j = 0; j < this.m; j++) {
          const th = c.ang + TAU * j / this.m, ux = Math.cos(th), uy = Math.sin(th);
          const bx = x0 - this.cx, by = y0 - this.cy, bb = bx * ux + by * uy;
          let L = -bb + Math.sqrt(Math.max(0, bb * bb - (bx * bx + by * by - this.A * this.A)));
          let hit = -1;
          this.cores.forEach((o, k) => {
            if (k === i || !o.alive) return;
            const vx = pos[k][0] - x0, vy = pos[k][1] - y0, tp = vx * ux + vy * uy;
            if (tp <= 0) return;
            const perp2 = vx * vx + vy * vy - tp * tp;
            if (perp2 < this.cr * this.cr) {
              const tHit = tp - Math.sqrt(this.cr * this.cr - perp2);
              if (tHit < L) { L = tHit; hit = k; }
            }
          });
          this.beams.push([x0, y0, x0 + ux * L, y0 + uy * L, i]);
          if (hit >= 0) {
            const o = this.cores[hit];
            o.hp -= dt * this.ease; o.hit = this.t; o.by = i;
            c.zap -= dt;
            if (c.zap <= 0) {
              c.zap = 0.12;
              this.emit('zap', 0.5);
              this.burst(x0 + ux * L, y0 + uy * L, 3, 300 * this.s, this.col(i), 0.4, 3 * this.s);
            }
          }
        }
      });
      this.cores.forEach((o, k) => {
        if (!(o.alive && o.hp <= 0)) return;
        o.alive = false; this.aliveN -= 1;
        const [x, y] = pos[k];
        this.burst(x, y, 40, 600 * this.s, this.col(k), 1.2, 5 * this.s, 1);
        this.shatterArc(x, y, this.cr, 0, TAU, this.col(k), 4 * this.s, 300 * this.s);
        this.emit('break', 1);
        this.owner = this.owner.map((w) => (w === k ? o.by : w));
      });
      if (this.aliveN <= 1) this.climax();
    }
    onClimax() {
      this.cores.forEach((c, i) => {
        if (c.alive) { const [x, y] = this.corePos(i); this.burst(x, y, 60, 900 * this.s, this.col(i), 1.6, 5 * this.s); }
      });
    }
    forceFinish() {
      let best = 0;
      this.cores.forEach((c, i) => {
        const b = this.cores[best];
        if ((c.alive && !b.alive) || (c.alive === b.alive && c.hp > b.hp)) best = i;
      });
      this.cores.forEach((c, i) => { if (i !== best && c.alive) { c.hp = 0; c.by = best; } });
      this.step(0);
    }
    draw(cv) {
      const sec = TAU / this.n, s = this.s;
      for (let i = 0; i < this.n; i++) {
        const a = this.cores[i].base + this.orbit * this.t;
        cv.pie(this.cx, this.cy, this.A, a - sec / 2, a + sec / 2, dim(this.col(this.owner[i]), 0.16));
      }
      for (let i = 0; i < this.n; i++) {
        const a = this.cores[i].base + this.orbit * this.t - sec / 2;
        cv.line(this.cx, this.cy, this.cx + Math.cos(a) * this.A, this.cy + Math.sin(a) * this.A, dim(this.col(this.owner[i]), 0.45), 1.5 * s);
      }
      cv.circle(this.cx, this.cy, this.A, dim(this.col(0), 0.6), 2 * s);
      const bw = this.p.beam * s;
      for (const [x0, y0, x1, y1, i] of this.beams) {
        cv.line(x0, y0, x1, y1, this.col(i), bw);
        cv.line(x0, y0, x1, y1, mix(this.col(i), WHITE, 0.7), Math.max(1, bw * 0.35));
      }
      this.cores.forEach((c, i) => {
        if (!c.alive) return;
        const [x, y] = this.corePos(i), col = this.col(i), hot = this.t - c.hit < 0.08;
        cv.circle(x, y, this.cr, hot ? mix(dim(col, 0.35), WHITE, 0.4) : dim(col, 0.3));
        cv.circle(x, y, this.cr, col, 2 * s);
        const f = Math.max(0, c.hp) / this.hp0;
        cv.arc(x, y, this.cr + 7 * s, -Math.PI / 2, -Math.PI / 2 + TAU * f, mix(col, WHITE, 0.3), 4 * s);
        cv.circle(x, y, this.cr * 0.35, mix(col, WHITE, 0.6));
      });
      this.fx.draw(cv, this.t);
    }
  }

  class Snake extends Scene {
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.A = (Math.min(this.W, this.H) / 2 - 12 * s) * p.arena / 100;
      this.size = p.size * s; this.gap = this.size * 0.8;
      this.v = p.speed * s; this.turn = p.turn * Math.PI / 180;
      this.x = this.cx; this.y = this.cy;
      this.head = r.random() * TAU;
      this.len0 = 6; this.length = this.len0; this.goal = Math.trunc(p.goal);
      this.path = [[this.x, this.y]];
      this.food = []; for (let i = 0; i < Math.trunc(p.food); i++) this.food.push(this.place());
      this.wob = r.random() * TAU;
      this.alive = true;
    }
    place() {
      const r = this.rng, a = r.random() * TAU, d = Math.sqrt(r.random()) * (this.A - this.size * 2);
      return [this.cx + Math.cos(a) * d, this.cy + Math.sin(a) * d, this.t];
    }
    progress() { return Math.min(1, (this.length - this.len0) / (this.goal - this.len0)); }
    step(dt) {
      if (!this.alive) return;
      if (this.food.length) {
        let best = null, bd = Infinity;
        for (const f of this.food) { const d = (f[0] - this.x) ** 2 + (f[1] - this.y) ** 2; if (d < bd) { bd = d; best = f; } }
        const want = Math.atan2(best[1] - this.y, best[0] - this.x);
        this.head += clamp(wrap(want - this.head), -this.turn * dt, this.turn * dt);
      }
      this.head += Math.sin(this.t * 5 + this.wob) * 0.9 * dt;
      const v = this.v * clamp(0.8 + 0.2 * this.ease, 0.8, 1.3);
      this.x += Math.cos(this.head) * v * dt; this.y += Math.sin(this.head) * v * dt;
      const dx = this.x - this.cx, dy = this.y - this.cy, d = hypot(dx, dy);
      if (d > this.A - this.size) {
        const nx = dx / d, ny = dy / d, ux = Math.cos(this.head), uy = Math.sin(this.head), vn = ux * nx + uy * ny;
        if (vn > 0) { this.head = Math.atan2(uy - 2 * vn * ny, ux - 2 * vn * nx); this.emit('bounce', 0.5); }
        this.x = this.cx + nx * (this.A - this.size); this.y = this.cy + ny * (this.A - this.size);
      }
      const last = this.path[this.path.length - 1];
      if (hypot(this.x - last[0], this.y - last[1]) >= this.gap * 0.5) {
        this.path.push([this.x, this.y]);
        const keep = Math.trunc(this.length * 2) + 4;
        if (this.path.length > keep) this.path.splice(0, this.path.length - keep);
      }
      for (const f of this.food) {
        if ((f[0] - this.x) ** 2 + (f[1] - this.y) ** 2 < (this.size * 1.6) ** 2) {
          this.burst(f[0], f[1], 12, 300 * this.s, this.col(Math.trunc(this.length)), 0.6, 3 * this.s);
          this.length += this.p.growth * clamp(this.ease, 0.35, 3);
          this.emit('pop', 0.3 + 0.7 * this.progress());
          const nf = this.place(); f[0] = nf[0]; f[1] = nf[1]; f[2] = nf[2];
          if (this.length >= this.goal) { this.climax(); break; }
        }
      }
    }
    body() {
      const n = Math.trunc(this.length), pts = this.path.slice().reverse(), out = [];
      for (let i = 0; i < Math.min(2 * n, pts.length); i += 2) out.push(pts[i]);
      return out;
    }
    segColor(i, n) {
      if (this.p.rainbow) {
        const k = (i / Math.max(1, n)) * (this.pal.length - 1), a = Math.trunc(k);
        return mix(this.col(a), this.col(a + 1), k - a);
      }
      return i % 2 === 0 ? this.col(0) : mix(this.col(0), WHITE, 0.25);
    }
    onClimax() {
      this.alive = false;
      const pts = this.body();
      pts.forEach(([x, y], i) => this.burst(x, y, 3, 500 * this.s, this.segColor(i, pts.length), 1.4, 4 * this.s));
      for (const f of this.food) this.burst(f[0], f[1], 6, 300 * this.s, WHITE, 0.8, 3 * this.s);
      this.food = [];
    }
    draw(cv) {
      const s = this.s;
      cv.circle(this.cx, this.cy, this.A, dim(this.col(1), 0.55), 3 * s);
      for (const [x, y, t0] of this.food) {
        const k = Math.min(1, (this.t - t0) * 4), pulse = 1 + 0.15 * Math.sin(this.t * 8 + x);
        cv.circle(x, y, this.size * 0.55 * k * pulse, WHITE);
        cv.circle(x, y, this.size * 0.9 * k * pulse, this.col(3), 2 * s);
      }
      if (this.alive) {
        const pts = this.body(), n = pts.length;
        for (let i = n - 1; i >= 0; i--) cv.circle(pts[i][0], pts[i][1], this.size * (1 - 0.35 * i / Math.max(1, n)), this.segColor(i, n));
        const ex = Math.cos(this.head), ey = Math.sin(this.head);
        for (const side of [-1, 1]) {
          cv.circle(this.x + ex * this.size * 0.35 - ey * side * this.size * 0.45,
            this.y + ey * this.size * 0.35 + ex * side * this.size * 0.45, this.size * 0.22, WHITE);
        }
      }
      cv.text(Math.trunc(this.length), this.cx, this.cy - this.A + 40 * s, 30 * s, dim(WHITE, 0.8));
      this.fx.draw(cv, this.t);
    }
  }

  // ------------------------------------------------------------------ scenes: machines
  const SQ3 = Math.sqrt(3);

  class Breaker extends Scene {
    setup() {
      const p = this.p, s = this.s, r = this.rng, L = Math.trunc(p.layers);
      this.A = Math.min(this.W, this.H) / 2 - 16 * s;
      const h = this.h = Math.min(p.hex * s, this.A * 0.62 / (SQ3 * L + 1));
      this.cells = [];
      for (let q = -L; q <= L; q++)
        for (let rr = Math.max(-L, -q - L); rr <= Math.min(L, -q + L); rr++)
          this.cells.push({ x: this.cx + h * SQ3 * (q + rr / 2), y: this.cy + h * 1.5 * rr, ring: Math.max(Math.abs(q), Math.abs(rr), Math.abs(-q - rr)), hp: Number(p.hp), flash: -9 });
      this.hp0 = Number(p.hp);
      this.cr = h * 0.93; this.v0 = p.speed * s; this.g = p.gravity * s;
      this.balls = [];
      for (let i = 0; i < Math.trunc(p.balls); i++) {
        const a = r.random() * TAU, br = p.ball * s, d = this.A - br - 4 * s, aim = a + Math.PI + (r.random() - 0.5) * 1.2;
        this.balls.push([this.cx + Math.cos(a) * d, this.cy + Math.sin(a) * d, Math.cos(aim) * this.v0, Math.sin(aim) * this.v0, br, i]);
      }
      this.total = this.cells.length * this.hp0;
    }
    progress() { let left = 0; for (const c of this.cells) left += Math.max(0, c.hp); return 1 - left / this.total; }
    step(dt) {
      for (const b of this.balls) {
        b[3] += this.g * dt;
        const sp = hypot(b[2], b[3]), nsub = Math.max(1, Math.ceil(sp * dt / (0.5 * Math.min(b[4], this.cr)))), h = dt / nsub;
        for (let q = 0; q < nsub; q++) { b[0] += b[2] * h; b[1] += b[3] * h; this.walls(b); this.hitCells(b); }
      }
    }
    walls(b) {
      const dx = b[0] - this.cx, dy = b[1] - this.cy, d = hypot(dx, dy) || 1e-9;
      if (d + b[4] > this.A) {
        const nx = dx / d, ny = dy / d;
        b[0] = this.cx + nx * (this.A - b[4]); b[1] = this.cy + ny * (this.A - b[4]);
        const vn = b[2] * nx + b[3] * ny;
        if (vn > 0) { b[2] -= 2 * vn * nx; b[3] -= 2 * vn * ny; this.emit('tick', 0.4); }
        const sp = hypot(b[2], b[3]);
        if (sp < this.v0 * 0.5) { b[2] = b[2] / sp * this.v0; b[3] = b[3] / sp * this.v0; }
      }
    }
    hitCells(b) {
      let best = -1, bd = Infinity;
      const rr = (this.cr + b[4]) ** 2;
      this.cells.forEach((c, i) => {
        if (c.hp <= 0) return;
        const d2 = (b[0] - c.x) ** 2 + (b[1] - c.y) ** 2;
        if (d2 < rr && d2 < bd) { bd = d2; best = i; }
      });
      if (best < 0) return;
      const c = this.cells[best], d = Math.sqrt(bd) || 1e-9, nx = (b[0] - c.x) / d, ny = (b[1] - c.y) / d;
      b[0] = c.x + nx * (this.cr + b[4]); b[1] = c.y + ny * (this.cr + b[4]);
      const vn = b[2] * nx + b[3] * ny;
      if (vn >= 0) return;
      b[2] -= 2 * vn * nx; b[3] -= 2 * vn * ny;
      const sp = hypot(b[2], b[3]), k = Math.min(1 + this.p.speedup / 100, this.v0 * 3 / Math.max(sp, 1e-6));
      b[2] *= k; b[3] *= k;
      c.hp -= this.ease; c.flash = this.t;
      if (c.hp <= 0) this.smash(c); else this.emit('bounce', 0.6);
    }
    smash(c) {
      this.burst(c.x, c.y, 7, 380 * this.s, this.col(c.ring), 1.0, this.h * 0.7, 1);
      this.burst(c.x, c.y, 5, 250 * this.s, WHITE, 0.5, 3 * this.s);
      this.emit('break', 0.5 + 0.5 * this.progress());
      if (!this.cells.some((q) => q.hp > 0)) this.climax();
    }
    forceFinish() {
      for (const c of this.cells) if (c.hp > 0) { c.hp = 0; this.burst(c.x, c.y, 3, 500 * this.s, this.col(c.ring), 1.2, this.h * 0.7, 1); }
      this.emit('break', 1); this.climax();
    }
    onClimax() { this.burst(this.cx, this.cy, 60, 900 * this.s, WHITE, 1.4, 4 * this.s); }
    draw(cv) {
      cv.circle(this.cx, this.cy, this.A, dim(this.col(1), 0.5), 2 * this.s);
      const off = []; for (let k = 0; k < 6; k++) { const a = (30 + 60 * k) * Math.PI / 180; off.push([Math.cos(a) * this.h * 0.92, Math.sin(a) * this.h * 0.92]); }
      for (const c of this.cells) {
        if (c.hp <= 0) continue;
        const col = this.col(c.ring), pts = off.map(([ox, oy]) => [c.x + ox, c.y + oy]), f = c.hp / this.hp0;
        cv.poly(pts, this.t - c.flash < 0.1 ? mix(col, WHITE, 0.6) : dim(col, 0.15 + 0.3 * f));
        cv.poly(pts, f > 0.99 ? col : dim(col, 0.6), false, 2 * this.s);
      }
      for (const b of this.balls) { const c = this.col(b[5] + 3); cv.circle(b[0], b[1], b[4], c); cv.circle(b[0], b[1], b[4] * 0.5, mix(c, WHITE, 0.75)); }
      this.fx.draw(cv, this.t);
    }
  }

  class Spiral extends Scene {
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.turns = Math.trunc(p.turns);
      this.br = p.ball * s; this.th = p.thick * s;
      let r0 = p.inner * s, b = Math.max(p.groove * s, 2.6 * this.br + this.th);
      const lim = Math.min(this.W, this.H) / 2 - 14 * s;
      if (r0 + b * this.turns > lim) { const k = lim / (r0 + b * this.turns); r0 *= k; b *= k; }
      this.r0 = r0; this.b = b;
      this.br = Math.min(this.br, (b - this.th) / 2.6);
      this.Ro = r0 + b * this.turns;
      this.rot = r.random() * TAU;
      this.g = p.gravity * s;
      let total = Math.trunc(p.balls);
      const pts = [];
      for (let tries = 0; tries < total * 60 && pts.length < total; tries++) {
        const a = r.random() * TAU, d = r0 + b + (this.Ro - r0 - b) * Math.sqrt(r.random());
        const lt = mod(a - this.rot, TAU) / TAU, u = (d - r0) / b - lt, fr = u - Math.floor(u), k = Math.floor(u);
        const room = this.th / 2 + this.br * 1.05, outer = r0 + b * (k + 1 + lt);
        if (k < 0 || fr * b < room || (k + 1 < this.turns && (1 - fr) * b < room) ||
            d + this.br > Math.min(outer, this.Ro) - (k + 1 < this.turns ? this.th / 2 : 0)) continue;
        const x = this.cx + Math.cos(a) * d, y = this.cy + Math.sin(a) * d;
        if (pts.some((q) => (x - q[0]) ** 2 + (y - q[1]) ** 2 < (2.1 * this.br) ** 2)) continue;
        pts.push([x, y]);
      }
      this.total = pts.length;
      this.balls = pts.map(([x, y], i) => ({ x, y, vx: 0, vy: 0, ci: i % 6 }));
      this.collected = 0;
      this.w = p.spin * Math.PI / 180;
    }
    progress() { return this.collected / Math.max(1, this.total); }
    step(dt) {
      if (!this.balls.length) return;
      const w = this.w * clamp(this.ease, 0.4, 3.0);
      this.rot += w * dt;
      for (const b of this.balls) { b.vy += this.g * dt; b.x += b.vx * dt; b.y += b.vy * dt; }
      this.pairs();
      const keep = [];
      for (const b of this.balls) {
        const dx = b.x - this.cx, dy = b.y - this.cy, phi = Math.atan2(dy, dx), thb = mod(phi - this.rot, TAU);
        const d = hypot(dx, dy) + 1e-9, k = Math.floor((d - this.r0) / this.b - thb / TAU);
        if (k < 0) {
          this.burst(b.x, b.y, 8, 260 * this.s, this.col(b.ci), 0.6, 3 * this.s);
          this.collected += 1;
          this.emit('pop', 0.4 + 0.6 * this.collected / this.total);
          continue;
        }
        keep.push(b);
        b._ = [dx, dy, d, phi, thb, k];
      }
      this.balls = keep;
      if (this.collected >= this.total) { this.climax(); return; }
      const rp = this.b / TAU, half = this.th / 2 + this.br;
      let maxImp = 0;
      for (const b of this.balls) {
        const [dx, dy, d, phi, thb, k] = b._;
        const cp = Math.cos(phi), sp = Math.sin(phi);
        let nx = d * cp + rp * sp, ny = d * sp - rp * cp;
        const nn = hypot(nx, ny); nx /= nn; ny /= nn;
        const wvx = -w * dy, wvy = w * dx;
        const rIn = this.r0 + this.b * (thb / TAU + k), penIn = rIn + half - d;
        if (k <= this.turns - 1 && penIn > 0) maxImp = Math.max(maxImp, this.contact(b, penIn, nx, ny, cp, sp, wvx, wvy, 1));
        const arm = k + 1 <= this.turns - 1;
        const rOut = this.r0 + this.b * (thb / TAU + k + 1);
        const penOut = arm ? d - (rOut - half) : d - (this.Ro - this.br);
        if (penOut > 0) {
          if (arm) maxImp = Math.max(maxImp, this.contact(b, penOut, nx, ny, cp, sp, wvx, wvy, -1));
          else maxImp = Math.max(maxImp, this.contact(b, penOut, cp, sp, cp, sp, 0, 0, -1));
        }
      }
      if (maxImp > 250 * this.s) this.emit('tick', Math.min(1, maxImp / (900 * this.s)));
    }
    contact(b, pen, nx, ny, cp, sp, wvx, wvy, sign) {
      b.x += sign * cp * pen; b.y += sign * sp * pen;
      const n_x = sign * nx, n_y = sign * ny;
      let rvx = b.vx - wvx, rvy = b.vy - wvy;
      const vn = rvx * n_x + rvy * n_y, imp = vn < 0 ? -1.25 * vn : 0;
      rvx += imp * n_x; rvy += imp * n_y;
      const vn2 = rvx * n_x + rvy * n_y, tx = rvx - vn2 * n_x, ty = rvy - vn2 * n_y;
      rvx -= 0.003 * tx; rvy -= 0.003 * ty;
      b.vx = rvx + wvx; b.vy = rvy + wvy;
      return imp;
    }
    pairs() {
      const bs = this.balls, n = bs.length, lim = 2 * this.br;
      for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
        const a = bs[i], c = bs[j], dx = a.x - c.x, dy = a.y - c.y, d2 = dx * dx + dy * dy;
        if (d2 >= lim * lim) continue;
        const d = Math.sqrt(d2) + 1e-9, nx = dx / d, ny = dy / d, ov = (lim - d) * 0.5;
        a.x += nx * ov; a.y += ny * ov; c.x -= nx * ov; c.y -= ny * ov;
        const vn = (a.vx - c.vx) * nx + (a.vy - c.vy) * ny;
        if (vn < 0) { const imp = -0.6 * vn; a.vx += nx * imp; a.vy += ny * imp; c.vx -= nx * imp; c.vy -= ny * imp; }
      }
    }
    forceFinish() {
      for (const b of this.balls) this.burst(b.x, b.y, 6, 300 * this.s, this.col(b.ci), 0.7, 3 * this.s);
      this.collected = this.total; this.balls = [];
      this.emit('pop', 1); this.climax();
    }
    onClimax() { this.burst(this.cx, this.cy, 60, 800 * this.s, WHITE, 1.4, 4 * this.s); }
    draw(cv) {
      const flash = this.done && this.t - this.doneT < 0.6, n = 48 * this.turns, pts = [];
      for (let i = 0; i <= n; i++) {
        const th = TAU * this.turns * i / n, rr = this.r0 + this.b * th / TAU, a = th + this.rot;
        pts.push([this.cx + Math.cos(a) * rr, this.cy + Math.sin(a) * rr]);
      }
      cv.poly(pts, flash ? mix(this.col(0), WHITE, 0.6) : this.col(0), false, this.th, false);
      cv.circle(this.cx, this.cy, this.Ro, dim(this.col(1), 0.9), this.th);
      cv.circle(this.cx, this.cy, this.r0 * 0.75, dim(this.col(2), 0.35));
      for (const b of this.balls) { const c = this.col(b.ci + 1); cv.circle(b.x, b.y, this.br, c); cv.circle(b.x, b.y, this.br * 0.45, mix(c, WHITE, 0.7)); }
      cv.text(this.collected, this.cx, this.cy, Math.max(14, this.r0 * 0.55), WHITE);
      this.fx.draw(cv, this.t);
    }
  }

  // ------------------------------------------------------------------ scenes: gravity
  class Multiply extends Scene {
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.g = p.gravity * s; this.br = p.ball * s; this.goal = Math.trunc(p.goal);
      const maxm = Math.trunc(p.maxmul), n = Math.trunc(p.rows), top = this.H * 0.28, bot = this.H * 0.84, span = this.W * 0.84;
      this.rows = [];
      for (let j = 0; j < n; j++) {
        const ng = 2 + (r.random() < 0.5 ? 1 : 0), cell = span / ng, gw = cell * (0.62 + 0.2 * r.random());
        const muls = []; for (let i = 0; i < ng; i++) muls.push(r.random() < 0.2 ? 1 : r.randint(2, maxm));
        if (Math.max(...muls) < 2) muls[r.randint(0, ng - 1)] = maxm;
        const phase = r.random() * TAU, sp = p.gate_speed * (0.6 + 0.8 * r.random()) * r.sign();
        this.rows.push({ y: top + (bot - top) * (j + 0.5) / n, n: ng, w: gw, cell, muls, phase, amp: (cell - gw) / 2 + this.W * 0.03, speed: sp });
      }
      this.balls = []; this.count = 0; this.acc = 0; this.flash = -9;
    }
    gateX(row, i) { return this.cx - this.W * 0.42 + row.cell * (i + 0.5) + row.amp * Math.sin(row.phase + row.speed * this.t); }
    progress() { return Math.min(1, this.count / this.goal); }
    step(dt) {
      const r = this.rng, s = this.s;
      if (!this.done) {
        this.acc += dt * this.p.rate * clamp(this.ease, 0.35, 3);
        while (this.acc >= 1) {
          this.acc -= 1;
          if (this.balls.length < 320) {
            const x = this.cx + (r.random() - 0.5) * 40 * s, vx = (r.random() - 0.5) * 260 * s;
            this.balls.push({ x, y: this.H * 0.07, vx, vy: 80 * s, used: 0, ci: 0 });
            this.emit('tick', 0.25);
          }
        }
      }
      const bs = this.balls;
      const gx = this.rows.map((row) => { const a = []; for (let i = 0; i < row.n; i++) a.push(this.gateX(row, i)); return a; });
      const n0 = bs.length, born = [];
      for (let q = 0; q < n0; q++) {
        const b = bs[q], py = b.y;
        b.vy += this.g * dt; b.x += b.vx * dt; b.y += b.vy * dt;
        if (b.x < this.br) { b.x = this.br; b.vx = Math.abs(b.vx); }
        if (b.x > this.W - this.br) { b.x = this.W - this.br; b.vx = -Math.abs(b.vx); }
        this.rows.forEach((row, j) => {
          if (!(py < row.y && b.y >= row.y) || (b.used >> j) & 1) return;
          for (let gi = 0; gi < row.n; gi++) {
            if (Math.abs(b.x - gx[j][gi]) >= row.w / 2) continue;
            const m = row.muls[gi];
            b.used |= 1 << j; b.ci = m;
            for (let k = 1; k < m; k++) {
              const off = (k % 2 ? 1 : -1) * Math.trunc((k + 1) / 2) * 90 * s;
              if (bs.length + born.length < 320) born.push({ x: b.x, y: b.y, vx: b.vx + off, vy: b.vy, used: b.used, ci: m });
              else this.count += 1;
            }
            if (m > 1) this.emit('pop', 0.3 + 0.2 * m);
            break;
          }
        });
      }
      for (const b of born) bs.push(b);
      const before = bs.length;
      this.balls = bs.filter((b) => b.y <= this.H + this.br);
      if (this.balls.length < before) { this.count += before - this.balls.length; this.emit('tick', 0.4); }
      if (!this.done && this.count >= this.goal) this.climax();
    }
    forceFinish() { this.count = Math.max(this.count, this.goal); this.climax(); }
    onClimax() { this.flash = this.t; this.burst(this.cx, this.H * 0.12, 70, 900 * this.s, this.col(3), 1.5, 5 * this.s); }
    gateColor(m) { return m <= 1 ? GREY : this.col(m - 2); }
    draw(cv) {
      const s = this.s;
      for (const row of this.rows) for (let gi = 0; gi < row.n; gi++) {
        const x = this.gateX(row, gi), m = row.muls[gi], c = this.gateColor(m);
        cv.rect(x - row.w / 2, row.y - 10 * s, x + row.w / 2, row.y + 10 * s, dim(c, 0.3));
        cv.rect(x - row.w / 2, row.y - 10 * s, x + row.w / 2, row.y + 10 * s, c, false, 2 * s);
        cv.text('x' + m, x, row.y - 30 * s, 26 * s, c);
      }
      cv.circle(this.cx, this.H * 0.07, 22 * s, dim(this.col(1), 0.5));
      cv.circle(this.cx, this.H * 0.07, 22 * s, this.col(1), 3 * s);
      for (const b of this.balls) cv.circle(b.x, b.y, this.br, b.ci > 1 ? this.gateColor(b.ci) : WHITE);
      const hot = this.done && this.t - this.flash < 0.6;
      cv.text(Math.min(this.count, 999999), 40 * s, 60 * s, 46 * s, hot ? this.col(3) : WHITE, 'left');
      cv.text('/ ' + this.goal, 40 * s, 112 * s, 22 * s, dim(WHITE, 0.6), 'left');
      this.fx.draw(cv, this.t);
    }
  }

  class Plinko extends Scene {
    setup() {
      const p = this.p, s = this.s, R = this.R = Math.trunc(p.rows);
      this.br = p.ball * s; this.pr = p.peg * s;
      this.dx = Math.min(this.W * 0.9 / (R + 2), (this.H * 0.62) / Math.max(1, R - 1) / 0.87);
      this.dx = Math.max(this.dx, 2.4 * (this.br + this.pr));
      this.dy = this.dx * 0.87;
      this.y0 = this.H * 0.1; this.ylast = this.y0 + (R - 1) * this.dy;
      this.binTop = this.ylast + this.dy * 0.6; this.floor = this.H - 6 * s;
      const half = (R + 2) / 2 * this.dx;
      this.bounds = [this.cx - half];
      for (let i = 0; i < R + 2; i++) this.bounds.push(this.cx + (i - (R + 1) / 2) * this.dx);
      this.bounds.push(this.cx + half);
      this.nb = this.bounds.length - 1;
      this.counts = new Array(this.nb).fill(0);
      const mid = (this.nb - 1) / 2, vals = ['0.5', '1', '2', '3', '5', '10', '25', '50', '100'];
      this.labels = []; for (let i = 0; i < this.nb; i++) this.labels.push(vals[Math.min(vals.length - 1, Math.trunc(Math.abs(i - mid)))]);
      this.flash = []; for (let j = 0; j < R; j++) this.flash.push(new Float64Array(R + 2).fill(-9));
      this.total = Math.trunc(p.balls); this.spawned = 0; this.landed = 0; this.acc = 1;
      this.balls = []; this.hot = new Array(this.nb).fill(-9);
    }
    progress() { return this.landed / this.total; }
    halfWidth(y) { const j = clamp((y - this.y0) / this.dy, -1, this.R - 1); return (j + 2) / 2 * this.dx + 0.5 * this.dx; }
    perRow(k) { return Math.max(1, Math.trunc((this.bounds[k + 1] - this.bounds[k]) / (2 * this.br))); }
    stackTop(k) { const rows = Math.ceil(this.counts[k] / this.perRow(k)); return Math.max(this.binTop + this.br, this.floor - rows * 2 * this.br); }
    step(dt) {
      const r = this.rng, s = this.s, e = this.p.bounce;
      if (this.spawned < this.total) {
        this.acc += dt * this.p.rate * clamp(this.ease, 0.35, 3);
        while (this.acc >= 1 && this.spawned < this.total) {
          this.acc -= 1; this.spawned += 1;
          const x = this.cx + (r.random() - 0.5) * this.dx * 0.6, vx = (r.random() - 0.5) * 40 * s;
          this.balls.push({ x, y: this.y0 - this.dy * 1.2, vx, vy: 0, bi: -1 });
        }
      }
      const g = this.p.gravity * s;
      let maxImp = 0, landedNow = 0;
      for (const b of this.balls) {
        b.vy += g * dt; b.x += b.vx * dt; b.y += b.vy * dt;
        if (b.bi < 0) {
          const j = clamp(Math.round((b.y - this.y0) / this.dy), 0, this.R - 1), py = this.y0 + j * this.dy;
          if (Math.abs(b.y - py) < this.pr + this.br) {
            const base = Math.round((b.x - this.cx) / this.dx + (j + 1) / 2);
            for (const di of [-1, 0, 1]) {
              const i = base + di;
              if (i < 0 || i > j + 1) continue;
              const px = this.cx + (i - (j + 1) / 2) * this.dx, ddx = b.x - px, ddy = b.y - py, d = hypot(ddx, ddy) + 1e-9;
              if (d >= this.pr + this.br) continue;
              let nx = ddx / d; const ny = ddy / d;
              if (Math.abs(nx) < 0.08) nx = this.balls.indexOf(b) % 2 === 0 ? 0.08 : -0.08;
              b.x = px + nx * (this.pr + this.br); b.y = py + ny * (this.pr + this.br);
              const vn = b.vx * nx + b.vy * ny, imp = vn < 0 ? -(1 + e) * vn : 0;
              b.vx += imp * nx; b.vy += imp * ny;
              this.flash[j][i] = this.t;
              maxImp = Math.max(maxImp, imp);
            }
          }
          const hw = this.halfWidth(b.y) - this.br;
          if (Math.abs(b.x - this.cx) > hw) { const sg = Math.sign(b.x - this.cx); b.x = this.cx + sg * hw; b.vx = -sg * Math.abs(b.vx) * e; }
          if (b.y > this.binTop) {
            let k = 0; while (k < this.nb - 1 && this.bounds[k + 1] < b.x) k++;
            b.bi = k;
          }
        }
        if (b.bi >= 0) {
          const lo = this.bounds[b.bi] + this.br, hi = Math.max(lo, this.bounds[b.bi + 1] - this.br);
          if (b.x < lo || b.x > hi) b.vx = -b.vx * 0.5;
          b.x = clamp(b.x, lo, hi);
          if (b.y + this.br >= this.stackTop(b.bi)) { b.landed = true; }
        }
      }
      if (maxImp > 0) this.emit('tick', Math.min(1, maxImp / (700 * s)));
      this.balls = this.balls.filter((b) => {
        if (!b.landed) return true;
        this.counts[b.bi] += 1; this.hot[b.bi] = this.t; landedNow += 1;
        return false;
      });
      if (landedNow) { this.landed += landedNow; this.emit('pop', 0.35); }
      if (this.landed >= this.total) this.climax();
    }
    forceFinish() {
      const r = this.rng;
      while (this.landed < this.total) {
        const k = Math.min(this.nb - 1, Math.max(0, Math.trunc(this.nb / 2 + (r.random() + r.random() + r.random() - 1.5) * this.nb / 3)));
        this.counts[k] += 1; this.landed += 1;
      }
      this.balls = []; this.spawned = this.total; this.climax();
    }
    onClimax() {
      let best = 0; for (let k = 0; k < this.nb; k++) if (this.counts[k] > this.counts[best]) best = k;
      this.burst((this.bounds[best] + this.bounds[best + 1]) / 2, this.floor - 60 * this.s, 60, 900 * this.s, this.col(2), 1.4, 5 * this.s);
    }
    draw(cv) {
      const s = this.s;
      for (const side of [-1, 1])
        cv.line(this.cx + side * 1.5 * this.dx, this.y0 - this.dy, this.cx + side * this.halfWidth(this.ylast), this.ylast, dim(this.col(1), 0.6), 2 * s);
      for (let j = 0; j < this.R; j++) for (let i = 0; i < j + 2; i++) {
        const hot = this.t - this.flash[j][i] < 0.15;
        cv.circle(this.cx + (i - (j + 1) / 2) * this.dx, this.y0 + j * this.dy, this.pr * (hot ? 1.35 : 1), hot ? WHITE : this.col(1));
      }
      for (let k = 0; k < this.nb; k++) {
        const x0 = this.bounds[k], x1 = this.bounds[k + 1], c = this.col(Math.abs(k - Math.trunc((this.nb - 1) / 2)) + 2);
        cv.line(x0, this.binTop, x0, this.floor, dim(c, 0.7), 2 * s);
        const per = this.perRow(k), rowsVis = Math.trunc((this.floor - this.binTop) / (2 * this.br)), shown = Math.min(this.counts[k], rowsVis * per);
        for (let q = 0; q < shown; q++) {
          const rr = Math.trunc(q / per), cc = q % per;
          cv.circle(x0 + (cc + 0.5) * (x1 - x0) / per, this.floor - this.br - rr * 2 * this.br, this.br * 0.92, c);
        }
        cv.text(this.labels[k], (x0 + x1) / 2, this.binTop - 2 * s, Math.max(9, Math.min(18 * s, (x1 - x0) * 0.32)), this.t - this.hot[k] < 0.12 ? WHITE : dim(c, 0.9));
      }
      cv.line(this.bounds[this.nb], this.binTop, this.bounds[this.nb], this.floor, dim(this.col(2), 0.7), 2 * s);
      for (const b of this.balls) cv.circle(b.x, b.y, this.br, this.col(0));
      cv.text(`${this.landed}/${this.total}`, 24 * s, 40 * s, 26 * s, dim(WHITE, 0.85), 'left');
      this.fx.draw(cv, this.t);
    }
  }

  class Spikes extends Scene {
    static get MAX_TRAIL() { return 0.25; }
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.n = Math.trunc(p.plats); this.sp = p.spacing * s;
      const ws = this.W * p.width / 100;
      this.xl = this.cx - ws / 2; this.xr = this.cx + ws / 2;
      this.br = p.ball * s; this.gw = clamp(p.gap * s, this.br * 2.4, ws * 0.7);
      this.g = p.gravity * s; this.pt = 14 * s; this.hp0 = Number(p.hp);
      this.plats = [];
      for (let i = 0; i < this.n; i++) {
        const phase = r.random() * TAU, speed = p.gap_speed * (0.7 + 0.6 * r.random()) * r.sign();
        this.plats.push({ y: (i + 1) * this.sp, hp: this.hp0, alive: true, phase, speed, hit: -9 });
      }
      this.amp = (ws - this.gw) / 2 - 8 * s;
      this.floorY = (this.n + 1) * this.sp;
      this.x = this.cx + (r.random() - 0.5) * ws * 0.3; this.y = this.sp * 0.3;
      this.vx = (r.random() - 0.5) * 200 * s; this.vy = 0;
      this.kick = Math.sqrt(2 * this.g * this.sp * 0.55);
      this.k = 0; this.cam = this.y - this.H * 0.38;
    }
    gapX(pl) { return this.cx + this.amp * Math.sin(pl.phase + pl.speed * this.t); }
    progress() {
      if (this.k >= this.n) return 1;
      return (this.k + (1 - Math.max(0, this.plats[this.k].hp) / this.hp0) * 0.6) / this.n;
    }
    step(dt) {
      const s = this.s, py = this.y;
      this.vy += this.g * dt; this.x += this.vx * dt; this.y += this.vy * dt;
      if (this.x < this.xl + this.br || this.x > this.xr - this.br) {
        const side = this.x < this.cx ? -1 : 1;
        this.x = this.cx + side * ((this.xr - this.xl) / 2 - this.br);
        this.vx = -side * Math.max(Math.abs(this.vx), 150 * s);
        this.emit('tick', 0.5);
      }
      while (this.k < this.n && (!this.plats[this.k].alive || this.y - this.br > this.plats[this.k].y + this.pt / 2)) this.k++;
      if (this.k < this.n && this.vy > 0) {
        const pl = this.plats[this.k], top = pl.y - this.pt / 2;
        if ((py + this.br <= top + 1e-6 && top + 1e-6 < this.y + this.br) || (top < this.y + this.br && this.y + this.br < pl.y + this.pt / 2)) {
          if (Math.abs(this.x - this.gapX(pl)) >= this.gw / 2 - this.br * 0.8) this.land(pl, top);
        }
      }
      if (this.y + this.br >= this.floorY && this.vy > 0) {
        this.y = this.floorY - this.br; this.vy = -Math.max(this.vy * 0.6, this.kick * 0.8);
        this.emit('bounce', 0.8); this.climax();
      }
      this.cam += (this.y - this.H * 0.38 - this.cam) * Math.min(1, dt * 5);
    }
    land(pl, top) {
      const s = this.s, r = this.rng;
      this.y = top - this.br;
      this.vy = -Math.max(this.vy * 0.75, this.kick);
      this.vx = clamp(this.vx + (r.random() - 0.5) * 300 * s, -520 * s, 520 * s);
      pl.hp -= this.ease; pl.hit = this.t;
      if (pl.hp <= 0) { pl.alive = false; this.shatterPlat(pl); this.vy = -this.kick * 0.35; } else this.emit('bounce', 0.7);
    }
    shatterPlat(pl) {
      const c = this.col(this.plats.indexOf(pl)), gx = this.gapX(pl), r = this.rng;
      for (const [a, b] of [[this.xl, gx - this.gw / 2], [gx + this.gw / 2, this.xr]]) {
        const n = Math.max(2, Math.trunc((b - a) / (30 * this.s)));
        for (let i = 0; i < n; i++) {
          const x = a + (b - a) * (i + 0.5) / n, vx = (r.random() - 0.5) * 500 * this.s, vy = -r.random() * 400 * this.s;
          const life = 0.9 + 0.5 * r.random();
          this.fx.add(this.t, x, pl.y, vx, vy, life, (b - a) / n, c, 1, 0, (r.random() - 0.5) * 8);
        }
      }
      this.emit('break', 0.5 + 0.5 * this.progress());
    }
    forceFinish() {
      for (const pl of this.plats.slice(this.k)) if (pl.alive) { pl.alive = false; if (pl.y - this.cam < this.H + 50 * this.s) this.shatterPlat(pl); }
      this.k = this.n; this.climax();
    }
    onClimax() { this.burst(this.x, this.y, 60, 900 * this.s, this.col(3), 1.5, 5 * this.s); }
    draw(cv) {
      const s = this.s, cam = this.cam, wall = dim(this.col(4), 0.8);
      cv.line(this.xl, 0, this.xl, this.H, wall, 3 * s); cv.line(this.xr, 0, this.xr, this.H, wall, 3 * s);
      const st = 46 * s;
      for (let y = Math.floor(cam / st) * st; y < cam + this.H + st; y += st) {
        const sy = y - cam;
        cv.poly([[this.xl, sy], [this.xl + 18 * s, sy + st / 2], [this.xl, sy + st]], dim(this.col(4), 0.55));
        cv.poly([[this.xr, sy], [this.xr - 18 * s, sy + st / 2], [this.xr, sy + st]], dim(this.col(4), 0.55));
      }
      this.plats.forEach((pl, i) => {
        if (!pl.alive) return;
        const sy = pl.y - cam;
        if (sy < -40 * s || sy > this.H + 40 * s) return;
        const c = this.col(i), f = pl.hp / this.hp0, fill = this.t - pl.hit < 0.08 ? mix(c, WHITE, 0.6) : dim(c, 0.3 + 0.7 * f), gx = this.gapX(pl);
        for (const [a, b] of [[this.xl + 2 * s, gx - this.gw / 2], [gx + this.gw / 2, this.xr - 2 * s]]) if (b > a) cv.rect(a, sy - this.pt / 2, b, sy + this.pt / 2, fill);
        if (f < 0.99) for (let q = 0; q < Math.trunc((1 - f) * 4) + 1; q++) {
          const x = this.xl + (q + 1) * (this.xr - this.xl) / 6;
          if (Math.abs(x - gx) > this.gw / 2) cv.line(x - 6 * s, sy - this.pt / 2, x + 4 * s, sy + this.pt / 2, [10, 10, 14], 2 * s);
        }
      });
      const fy = this.floorY - cam;
      if (fy < this.H + 30 * s) checker(cv, this.xl, this.xr, fy, 24 * s, WHITE);
      const c = this.col(3);
      cv.circle(this.x, this.y - cam, this.br, c); cv.circle(this.x, this.y - cam, this.br * 0.5, mix(c, WHITE, 0.75));
      cv.text(`${Math.min(this.k, this.n)}/${this.n}`, 24 * s, 40 * s, 26 * s, dim(WHITE, 0.85), 'left');
      this.fx.draw(cv, this.t, cam);
    }
  }

  function checker(cv, xl, xr, fy, sq, col) {
    const n = Math.trunc((xr - xl) / sq) + 1;
    for (let q = 0; q < n; q++) for (let rr = 0; rr < 2; rr++)
      if ((q + rr) % 2 === 0) { const x = xl + q * sq; cv.rect(x, fy + rr * sq, Math.min(x + sq, xr), fy + (rr + 1) * sq, col); }
  }

  function segHit(px, py, r, x0, y0, x1, y1, th) {
    const ex = x1 - x0, ey = y1 - y0, L2 = ex * ex + ey * ey || 1e-9;
    const t = clamp(((px - x0) * ex + (py - y0) * ey) / L2, 0, 1), qx = x0 + ex * t, qy = y0 + ey * t;
    const dx = px - qx, dy = py - qy, d = hypot(dx, dy), pen = r + th / 2 - d;
    if (pen <= 0) return null;
    if (d < 1e-9) return [pen, -ey / Math.sqrt(L2), ex / Math.sqrt(L2), qx, qy];
    return [pen, dx / d, dy / d, qx, qy];
  }

  class Race extends Scene {
    static get MAX_TRAIL() { return 0.25; }
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.L = p.length * s; this.xl = this.W * 0.1; this.xr = this.W * 0.9;
      const tw = this.xr - this.xl;
      this.br = p.ball * s; this.e = p.bounce;
      this.segs = []; this.spins = []; this.pegs = [];
      this.sec = 480 * s;
      let y = 260 * s; const th = 10 * s;
      while (y < this.L - 300 * s) {
        const u = r.random();
        if (u < p.spinners / 100 * 0.6) {
          const count = r.random() < 0.5 ? 1 : 2;
          for (let k = 0; k < count; k++) {
            const x = count === 1 ? this.cx + (r.random() - 0.5) * tw * 0.3 : this.xl + tw * (0.27 + 0.46 * k);
            const L = tw * (0.2 + 0.08 * r.random()), a0 = r.random() * TAU, w = r.sign() * (1.6 + 1.6 * r.random());
            this.spins.push([x, y + this.sec * 0.4, L, a0, w]);
          }
        } else if (u < p.spinners / 100 * 0.6 + p.pegs / 100 * 0.6) {
          const gap = 78 * s;
          for (let j = 0; j < 4; j++) {
            const n = Math.trunc(tw / gap);
            for (let i = 0; i < n + (j % 2); i++) {
              const x = this.xl + gap * (i + (j % 2 === 0 ? 0.5 : 0)) + gap * 0.25;
              if (this.xl + 12 * s < x && x < this.xr - 12 * s) this.pegs.push([x, y + j * gap * 0.85, 8 * s]);
            }
          }
        } else if (r.random() < 0.5) {
          const gapw = this.br * 4.2;
          this.segs.push([this.xl, y, this.cx - gapw / 2, y + tw * 0.2, th]);
          this.segs.push([this.xr, y, this.cx + gapw / 2, y + tw * 0.2, th]);
        } else {
          const drop = tw * 0.3;
          if (r.random() < 0.5) this.segs.push([this.xl, y, this.xr - this.br * 4.5, y + drop, th]);
          else this.segs.push([this.xr, y, this.xl + this.br * 4.5, y + drop, th]);
        }
        y += this.sec;
      }
      this.floor = this.L + 220 * s;
      this.segs.push([this.xl, this.floor, this.xr, this.floor, th]);
      this.balls = [];
      const n = Math.trunc(p.racers);
      for (let i = 0; i < n; i++) {
        const yy = 80 * s + r.random() * 30 * s, vx = (r.random() - 0.5) * 80 * s;
        this.balls.push({ x: this.xl + tw * (i + 0.5) / n, y: yy, vx, vy: 0, i, still: 0, place: 0 });
      }
      this.cols = []; for (let i = 0; i < n; i++) this.cols.push(i < this.pal.length ? this.col(i) : hsvToRgb(mod(i * 0.137, 1), 0.75, 1).map((v) => Math.trunc(v * 255)));
      this.order = []; this.cam = 0;
    }
    progress() { return clamp(Math.max(...this.balls.map((b) => b.y)) / this.L, 0, 1); }
    spinSeg(sp) {
      const [cx, cy, L, a0, w] = sp, a = a0 + w * this.t, dx = Math.cos(a) * L / 2, dy = Math.sin(a) * L / 2;
      return [cx - dx, cy - dy, cx + dx, cy + dy, w];
    }
    step(dt) {
      const s = this.s, r = this.rng, g = this.p.gravity * s * clamp(this.ease, 0.45, 1.6);
      for (const b of this.balls) {
        b.vy += g * dt; b.x += b.vx * dt; b.y += b.vy * dt;
        if (b.x < this.xl + this.br) { b.x = this.xl + this.br; b.vx = Math.abs(b.vx) * this.e; }
        else if (b.x > this.xr - this.br) { b.x = this.xr - this.br; b.vx = -Math.abs(b.vx) * this.e; }
        const y0 = b.y - this.sec, y1 = b.y + this.sec;
        for (const [ax, ay, bx, by, th] of this.segs) {
          if (Math.max(ay, by) < y0 || Math.min(ay, by) > y1) continue;
          const h = segHit(b.x, b.y, this.br, ax, ay, bx, by, th);
          if (h) this.resolve(b, h, 0, 0);
        }
        for (const sp of this.spins) {
          if (Math.abs(sp[1] - b.y) > sp[2]) continue;
          const [ax, ay, bx, by, w] = this.spinSeg(sp), h = segHit(b.x, b.y, this.br, ax, ay, bx, by, 10 * s);
          if (h) this.resolve(b, h, -w * (h[4] - sp[1]), w * (h[3] - sp[0]));
        }
        for (const [px, py, pr] of this.pegs) {
          if (Math.abs(py - b.y) > 40 * s) continue;
          const dx = b.x - px, dy = b.y - py, d = hypot(dx, dy);
          if (d < pr + this.br && d > 1e-9) this.resolve(b, [pr + this.br - d, dx / d, dy / d, px, py], 0, 0);
        }
        b.still = hypot(b.vx, b.vy) < 30 * s ? b.still + dt : 0;
        if (b.still > 0.6) { b.vx = r.sign() * 260 * s; b.vy = -200 * s; b.still = 0; }
        if (!b.place && b.y >= this.L) {
          this.order.push(b.i); b.place = this.order.length;
          if (this.order.length === 1) this.climax(); else this.emit('pop', 0.8);
        }
      }
      const bs = this.balls;
      for (let i = 0; i < bs.length; i++) for (let j = i + 1; j < bs.length; j++) {
        const a = bs[i], c = bs[j], dx = a.x - c.x, dy = a.y - c.y, d = hypot(dx, dy);
        if (d > 1e-9 && d < 2 * this.br) {
          const nx = dx / d, ny = dy / d, ov = (2 * this.br - d) / 2;
          a.x += nx * ov; a.y += ny * ov; c.x -= nx * ov; c.y -= ny * ov;
          const vn = (a.vx - c.vx) * nx + (a.vy - c.vy) * ny;
          if (vn < 0) { const imp = -vn * 0.9; a.vx += nx * imp; a.vy += ny * imp; c.vx -= nx * imp; c.vy -= ny * imp; }
        }
      }
      const lead = Math.max(...bs.map((b) => b.y));
      const target = clamp(lead - this.H * 0.6, -60 * s, this.floor + 60 * s - this.H);
      this.cam += (target - this.cam) * Math.min(1, dt * 4);
    }
    resolve(b, h, wx, wy) {
      const [pen, nx, ny] = h;
      b.x += nx * pen; b.y += ny * pen;
      let rvx = b.vx - wx, rvy = b.vy - wy;
      const vn = rvx * nx + rvy * ny;
      if (vn < 0) {
        rvx -= (1 + this.e) * vn * nx; rvy -= (1 + this.e) * vn * ny;
        if (vn < -250 * this.s) this.emit('bounce', Math.min(1, -vn / (1200 * this.s)));
      }
      b.vx = rvx + wx; b.vy = rvy + wy;
    }
    forceFinish() {
      let lead = this.balls[0]; for (const b of this.balls) if (b.y > lead.y) lead = b;
      if (!lead.place) { this.order.push(lead.i); lead.place = 1; }
      this.climax();
    }
    onClimax() {
      for (let k = 0; k < 5; k++)
        this.burst(this.xl + (this.xr - this.xl) * (k + 0.5) / 5, this.L, 16, 900 * this.s, this.col(k), 1.6, 5 * this.s, 1, -Math.PI * 0.95, -Math.PI * 0.05);
    }
    draw(cv) {
      const s = this.s, cam = this.cam, wall = dim(this.col(5), 0.7);
      cv.line(this.xl, 0, this.xl, this.H, wall, 3 * s); cv.line(this.xr, 0, this.xr, this.H, wall, 3 * s);
      const lo = cam - 60 * s, hi = cam + this.H + 60 * s;
      for (const [ax, ay, bx, by, th] of this.segs) if (!(Math.max(ay, by) < lo || Math.min(ay, by) > hi)) cv.line(ax, ay - cam, bx, by - cam, this.col(1), th);
      for (const sp of this.spins) {
        if (sp[1] < lo - sp[2] || sp[1] > hi + sp[2]) continue;
        const [ax, ay, bx, by] = this.spinSeg(sp);
        cv.line(ax, ay - cam, bx, by - cam, this.col(3), 10 * s);
        cv.circle(sp[0], sp[1] - cam, 7 * s, WHITE);
      }
      for (const [px, py, pr] of this.pegs) if (lo < py && py < hi) cv.circle(px, py - cam, pr, this.col(2));
      const fy = this.L - cam;
      if (-40 * s < fy && fy < this.H + 40 * s) checker(cv, this.xl, this.xr, fy, 20 * s, dim(WHITE, 0.9));
      for (const b of this.balls.slice().sort((a, c) => a.y - c.y)) {
        const c = this.cols[b.i], y = b.y - cam;
        cv.circle(b.x, y, this.br, c); cv.circle(b.x, y, this.br * 0.62, dim(c, 0.35));
        cv.text(b.i + 1, b.x, y, this.br * 0.8, WHITE);
      }
      const x = this.W - 30 * s, y0 = 40 * s, y1 = this.H - 40 * s;
      cv.line(x, y0, x, y1, dim(WHITE, 0.35), 2 * s);
      for (const b of this.balls) cv.circle(x, y0 + (y1 - y0) * clamp(b.y / this.L, 0, 1), 8 * s, this.cols[b.i]);
      if (this.order.length) cv.text('#' + (this.order[0] + 1), 40 * s, 44 * s, 34 * s, this.cols[this.order[0]], 'left');
      this.fx.draw(cv, this.t, cam);
    }
  }

  class Hourglass extends Scene {
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      const c = this.c = Math.max(2, Math.round(p.cell * s));
      this.rows = Math.trunc(this.H * 0.44 / c);
      this.Hh = this.rows * c;
      const wb = Math.min(this.W * p.width / 100, this.Hh * 2.4);
      this.cols = Math.trunc(wb / c) | 1;
      this.mid = this.cols >> 1;
      this.nw = Math.trunc(p.neck) * c; this.wb = this.cols * c; this.g = p.gravity * s;
      const rows = this.rows, cols = this.cols, xoff = [];
      for (let i = 0; i < cols; i++) xoff.push(Math.abs(i - this.mid) * c);
      this.cap = []; this.floorT = [];
      for (let i = 0; i < cols; i++) {
        let n = 0; for (let k = 0; k < rows; k++) if (xoff[i] <= this.w(this.Hh - (k + 0.5) * c) - c * 0.5) n++;
        this.cap.push(n);
        let f = rows; for (let k = 0; k < rows; k++) if (xoff[i] <= this.w((k + 0.5) * c) - c * 0.5) { f = k; break; }
        this.floorT.push(f);
      }
      const level = Math.trunc(rows * p.fill / 100);
      this.topH = this.floorT.map((f) => Math.max(0, level - f));
      this.botH = new Array(cols).fill(0);
      this.top = new Uint8Array(rows * cols * 3); this.bot = new Uint8Array(rows * cols * 3);
      const nst = Math.trunc(p.stripes);
      for (let i = 0; i < cols; i++) for (let k = this.floorT[i]; k < this.floorT[i] + this.topH[i]; k++) {
        const base = this.col(Math.trunc(k / Math.max(1, level) * nst)), jj = 0.6 + 0.2 * r.random();
        this.set(this.top, rows - 1 - k, i, dim(base, jj).map(Math.trunc));
      }
      this.total = this.topH.reduce((a, b) => a + b, 0);
      this.left = this.total; this.landed = 0; this.grains = []; this.acc = 0;
    }
    idx(row, col) { return (row * this.cols + col) * 3; }
    get(img, row, col) { const j = this.idx(row, col); return [img[j], img[j + 1], img[j + 2]]; }
    set(img, row, col, c) { const j = this.idx(row, col); img[j] = c[0]; img[j + 1] = c[1]; img[j + 2] = c[2]; }
    w(u) {
      const f = Math.pow(Math.sin(Math.PI / 2 * Math.min(1, Math.max(0, u) / (this.Hh * 0.8))), 0.75);
      return this.nw / 2 + (this.wb / 2 - this.nw / 2) * f;
    }
    progress() { return this.landed / Math.max(1, this.total); }
    takeGrain() {
      const i = this.mid;
      if (this.topH[i] === 0) {
        this.settleTop(1);
        if (this.topH[i] === 0) this.settleTop(0);
        if (this.topH[i] === 0) return null;
      }
      const rows = this.rows, k = this.floorT[i] + this.topH[i] - 1;
      const color = this.get(this.top, rows - 1 - k, i);
      this.set(this.top, rows - 1 - k, i, [0, 0, 0]);
      this.topH[i] -= 1; this.left -= 1;
      this.settleTop(1);
      return color;
    }
    settleTop(thr) {
      const rows = this.rows, mid = this.mid;
      let moved = true;
      while (moved) {
        moved = false;
        for (let d = 1; d <= mid; d++) for (const i of [mid - d, mid + d]) {
          if (i < 0 || i >= this.cols || this.topH[i] === 0) continue;
          const j = i < mid ? i + 1 : i - 1;
          const li = this.floorT[i] + this.topH[i], lj = this.floorT[j] + this.topH[j];
          if (li > lj + thr) {
            this.set(this.top, rows - lj - 1, j, this.get(this.top, rows - li, i));
            this.set(this.top, rows - li, i, [0, 0, 0]);
            this.topH[i] -= 1; this.topH[j] += 1; moved = true;
          }
        }
      }
    }
    deposit(i, color) {
      const cols = this.cols;
      i = Math.trunc(clamp(i, 0, cols - 1));
      if (this.botH[i] >= this.cap[i]) {
        let found = -1;
        for (let d = 1; d < cols && found < 0; d++) for (const j of [i - d, i + d]) if (j >= 0 && j < cols && this.botH[j] < this.cap[j]) { found = j; break; }
        if (found < 0) return;
        i = found;
      }
      for (;;) {
        let opts = [i - 1, i + 1].filter((j) => j >= 0 && j < cols && this.botH[j] < this.cap[j] && this.botH[i] - this.botH[j] >= 1);
        if (!opts.length) break;
        if (opts.length === 2) { const lo = Math.min(...opts.map((j) => this.botH[j])); opts = opts.filter((j) => this.botH[j] === lo); }
        i = opts.length === 1 ? opts[0] : opts[Math.trunc(this.rng.random() * 2)];
      }
      this.set(this.bot, this.rows - 1 - this.botH[i], i, color);
      this.botH[i] += 1; this.landed += 1;
    }
    step(dt) {
      const s = this.s, r = this.rng;
      if (this.left > 0) {
        this.acc += dt * this.p.flow * clamp(this.ease, 0.35, 3);
        while (this.acc >= 1 && this.left > 0) {
          this.acc -= 1;
          const color = this.takeGrain();
          if (color === null) break;
          const x = this.cx + (r.random() - 0.5) * this.nw * 0.6, vx = (r.random() - 0.5) * 30 * s;
          this.grains.push([x, this.cy, vx, 60 * s, color]);
        }
      }
      const floor = this.cy + this.Hh, keep = [];
      for (const gr of this.grains) {
        gr[3] += this.g * dt; gr[0] += gr[2] * dt; gr[1] += gr[3] * dt;
        const i = Math.trunc(clamp(Math.round((gr[0] - this.cx) / this.c) + this.mid, 0, this.cols - 1));
        if (gr[1] >= floor - this.botH[i] * this.c) { this.deposit(i, gr[4]); if (this.landed % 4 === 0) this.emit('tick', 0.15); }
        else keep.push(gr);
      }
      this.grains = keep;
      if (this.left <= 0 && !this.grains.length && !this.done) this.climax();
    }
    forceFinish() {
      for (const gr of this.grains) this.deposit(Math.round((gr[0] - this.cx) / this.c) + this.mid, gr[4]);
      this.grains = [];
      while (this.left > 0) {
        const color = this.takeGrain();
        if (color === null) break;
        this.deposit(this.mid + Math.trunc((this.rng.random() - 0.5) * 4), color);
      }
      this.left = 0; this.climax();
    }
    onClimax() { this.burst(this.cx, this.cy + this.Hh * 0.6, 70, 800 * this.s, this.col(0), 1.5, 4 * this.s); }
    draw(cv) {
      const s = this.s, c = this.c, x0 = this.cx - (this.mid + 0.5) * c;
      cv.image(this.top, this.cols, this.rows, x0, this.cy - this.Hh, c);
      cv.image(this.bot, this.cols, this.rows, x0, this.cy, c);
      for (const gr of this.grains) cv.circle(gr[0], gr[1], c * 0.45, gr[4]);
      const glass = mix(this.col(1), WHITE, 0.3), n = 40;
      for (const side of [-1, 1]) for (const top of [-1, 1]) {
        const pts = []; for (let k = 0; k <= n; k++) pts.push([this.cx + side * (this.w(this.Hh * k / n) + c * 0.6), this.cy + top * this.Hh * k / n]);
        cv.poly(pts, glass, false, 3 * s, false);
      }
      const cap = this.wb / 2 + c * 2;
      for (const top of [-1, 1]) { const y = this.cy + top * (this.Hh + 6 * s); cv.rect(this.cx - cap, y - 5 * s, this.cx + cap, y + 5 * s, dim(this.col(0), 0.8)); }
      this.fx.draw(cv, this.t);
    }
  }

  class ColorSort extends Scene {
    setup() {
      const p = this.p, s = this.s, r = this.rng, K = this.K = Math.trunc(p.colors), M = this.M = Math.trunc(p.per);
      this.cols = K <= this.pal.length ? this.pal.slice(0, K) : Array.from({ length: K }, (_, i) => hsvToRgb(i / K, 0.75, 1).map((v) => Math.trunc(v * 255)));
      const sp = this.W * 0.88 / K;
      this.br = Math.min(p.ball * s, sp / 3.2, (this.H * 0.52) / (2 * M + 3));
      this.tw = this.br * 2.5;
      this.bottom = this.H - 24 * s; this.top = this.bottom - (2 * M + 2.5) * this.br;
      this.tx = []; for (let i = 0; i < K; i++) this.tx.push(this.cx + (i - (K - 1) / 2) * sp);
      this.seq = []; for (let i = 0; i < K; i++) for (let j = 0; j < M; j++) this.seq.push(i);
      r.shuffle(this.seq);
      this.qi = 0; this.g = p.gravity * s;
      this.lx = this.cx; this.ly = this.H * 0.2; this.barrel = 48 * s; this.aim = Math.PI / 2; this.timer = 0.4;
      this.flying = []; this.tubes = Array.from({ length: K }, () => []);
      this.settled = 0; this.total = K * M;
    }
    progress() { return this.settled / this.total; }
    launch(tb) {
      const T = this.p.flight + 0.25 * Math.abs(this.tx[tb] - this.lx) / this.W;
      const dx = this.tx[tb] - this.lx, dy = (this.top - this.br) - this.ly;
      return [dx / T, (dy - 0.5 * this.g * T * T) / T];
    }
    step(dt) {
      const s = this.s;
      if (this.qi < this.seq.length) {
        const tb = this.seq[this.qi], [vx, vy] = this.launch(tb), want = Math.atan2(vy, vx), turn = this.p.turn * Math.PI / 180 * dt;
        this.aim += clamp(wrap(want - this.aim), -turn, turn);
        this.timer -= dt * clamp(this.ease, 0.35, 3);
        if (this.timer <= 0 && Math.abs(wrap(want - this.aim)) < 0.03) {
          this.flying.push([this.lx, this.ly, vx, vy, tb]); this.qi += 1; this.timer = this.p.interval; this.emit('pop', 0.5);
        }
      }
      const keep = [];
      for (const f of this.flying) {
        f[3] += this.g * dt; f[0] += f[2] * dt; f[1] += f[3] * dt;
        if (f[3] > 0 && f[1] >= this.top - this.br) this.tubes[f[4]].push([f[1], f[3] * 0.7, false]); else keep.push(f);
      }
      this.flying = keep;
      this.tubes.forEach((balls, tb) => balls.forEach((b, k) => {
        if (b[2]) return;
        const rest = this.bottom - this.br - k * 2 * this.br;
        b[1] += this.g * dt; b[0] += b[1] * dt;
        if (b[0] >= rest) {
          b[0] = rest;
          if (b[1] > 160 * s) { this.emit('bounce', Math.min(1, b[1] / (1500 * s))); b[1] = -b[1] * 0.35; }
          else {
            b[1] = 0; b[2] = true; this.settled += 1;
            if (balls.length === this.M && balls.every((q) => q[2])) { this.burst(this.tx[tb], this.top, 20, 400 * s, this.cols[tb], 0.9, 4 * s); this.emit('break', 0.6); }
          }
        }
      }));
      if (this.settled >= this.total) this.climax();
    }
    forceFinish() {
      this.flying = [];
      for (let tb = 0; tb < this.K; tb++) {
        const n = this.seq.filter((q) => q === tb).length;
        this.tubes[tb] = Array.from({ length: n }, (_, k) => [this.bottom - this.br - k * 2 * this.br, 0, true]);
      }
      this.qi = this.seq.length; this.settled = this.total; this.climax();
    }
    onClimax() { for (let tb = 0; tb < this.K; tb++) this.burst(this.tx[tb], this.top, 18, 700 * this.s, this.cols[tb], 1.3, 4 * this.s); }
    draw(cv) {
      const s = this.s, br = this.br;
      for (let tb = 0; tb < this.K; tb++) {
        const x = this.tx[tb], c = this.cols[tb], full = this.tubes[tb].length === this.M && this.tubes[tb].every((q) => q[2]), hw = this.tw / 2;
        cv.poly([[x - hw, this.top], [x - hw, this.bottom], [x + hw, this.bottom], [x + hw, this.top]], full ? c : dim(c, 0.55), false, (full ? 4 : 2.5) * s, false);
        for (const b of this.tubes[tb]) { cv.circle(x, b[0], br * 0.94, c); cv.circle(x - br * 0.3, b[0] - br * 0.3, br * 0.3, mix(c, WHITE, 0.6)); }
      }
      const pw = br * 1.25;
      cv.poly([[this.lx - pw, 0], [this.lx - pw, this.ly - 8 * s]], dim(WHITE, 0.4), false, 2 * s, false);
      cv.poly([[this.lx + pw, 0], [this.lx + pw, this.ly - 8 * s]], dim(WHITE, 0.4), false, 2 * s, false);
      for (let k = 0; k < 6; k++) {
        const q = this.qi + k;
        if (q >= this.seq.length) break;
        const y = this.ly - 30 * s - k * 2.1 * br;
        if (y < -br) break;
        cv.circle(this.lx, y, br * 0.9, this.cols[this.seq[q]]);
      }
      cv.line(this.lx, this.ly, this.lx + Math.cos(this.aim) * this.barrel, this.ly + Math.sin(this.aim) * this.barrel, mix(this.col(0), WHITE, 0.3), 16 * s);
      cv.circle(this.lx, this.ly, 26 * s, dim(WHITE, 0.25)); cv.circle(this.lx, this.ly, 26 * s, dim(WHITE, 0.8), 3 * s);
      for (const f of this.flying) cv.circle(f[0], f[1], br, this.cols[f[4]]);
      cv.text(`${this.settled}/${this.total}`, 24 * s, 40 * s, 26 * s, dim(WHITE, 0.85), 'left');
      this.fx.draw(cv, this.t);
    }
  }

  // ------------------------------------------------------------------ scenes: glass, strings, multipliers (core/retention/glass.py)
  const RED = [255, 48, 64];
  function wideningRings(n, inner, spacing, widen, limit) {
    let R = [], r = inner;
    for (let i = 0; i < n; i++) { R.push(r); r += spacing * (1 + widen * i); }
    if (R[R.length - 1] > limit) { const k = limit / R[R.length - 1]; R = R.map((x) => x * k); }
    return R;
  }
  function crackPts(rng, s, th) {
    const pts = [];
    for (const side of [-1, 1]) {
      let a = 0, rr = 0;
      const branch = [[0, 0]];
      const m = 2 + Math.trunc(rng.random() * 3);
      for (let i = 0; i < m; i++) {
        a += side * (0.03 + 0.07 * rng.random());
        rr = clamp(rr + (rng.random() - 0.5) * th * 0.9, -th * 0.6, th * 0.6);
        branch.push([a, rr]);
      }
      pts.push(branch);
    }
    return pts;
  }
  const opText = (op, k) => (op === '+' ? '+' : 'x') + k;

  class Glass extends Scene {
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.n = Math.trunc(p.rings);
      this.R = wideningRings(this.n, p.inner * s, p.spacing * s, p.widen, Math.min(this.W, this.H) / 2 - 24 * s);
      this.th = Math.max(2, p.thick * s);
      this.k = 0;
      this.phase = r.random() * TAU;
      this.spin = p.spin * Math.PI / 180 * r.sign();
      this.g = p.gravity * s; this.v0 = p.speed * s; this.v = this.v0;
      this.dmg = new Array(this.n).fill(0);
      this.cracks = Array.from({ length: this.n }, () => []);
      const a = r.random() * TAU, r0 = Math.min(p.ball * s, this.cap(0));
      this.ball = [this.cx, this.cy, Math.cos(a) * this.v0, Math.sin(a) * this.v0, r0];
      this.target = r0;
    }
    cap(k) {
      const room = k + 1 < this.n ? (this.R[k + 1] - this.R[k] - this.th) * 0.45 : this.R[k] * 0.35;
      return Math.max(3 * this.s, Math.min(room, this.R[Math.min(k, this.n - 1)] * 0.6));
    }
    ringColor(i) { return this.p.gradient && this.n > 1 ? mix(this.col(0), this.col(1), i / (this.n - 1)) : this.col(i); }
    ringAngle() { return this.phase + this.spin * this.t; }
    gap() {
      if (this.p.gap <= 0) return 0;
      const e = this.ease >= 0.5 ? this.ease : 0.5 - (0.5 - this.ease) * 3;
      return clamp(this.p.gap * Math.PI / 180 * clamp(e, 0.05, 1.6), 0.04, 4.0);
    }
    need() { const h = this.p.hits; return h > 0 ? Math.max(1, Math.round(h / clamp(this.ease, 0.35, 3))) : 1e9; }
    progress() {
      if (this.k >= this.n) return 1;
      const part = this.p.hits > 0 ? Math.min(0.9, this.dmg[this.k] / this.need()) : 0;
      return (this.k + part) / this.n;
    }
    step(dt) {
      const b = this.ball;
      b[4] += (this.target - b[4]) * Math.min(1, dt * 6);
      const before = hypot(b[0] - this.cx, b[1] - this.cy);
      b[3] += this.g * dt; b[0] += b[2] * dt; b[1] += b[3] * dt;
      if (this.k < this.n) this.collide(before);
    }
    collide(before) {
      const b = this.ball, R = this.R[this.k], th = this.th, r = b[4];
      const dx = b[0] - this.cx, dy = b[1] - this.cy, d = hypot(dx, dy) || 1e-9;
      if (d + r < R - th / 2) return;
      if (d - r > R + th / 2) { this.breakRing(); return; }
      const gap = this.gap(), rel = wrap(Math.atan2(dy, dx) - this.ringAngle());
      if (gap > 0 && Math.abs(rel) < gap / 2 - Math.asin(Math.min(1, r / R))) return;
      const nx = dx / d, ny = dy / d, vn = b[2] * nx + b[3] * ny;
      if (before < R) {
        b[0] = this.cx + nx * (R - th / 2 - r); b[1] = this.cy + ny * (R - th / 2 - r);
        if (vn > 0) this.hit(nx, ny, vn, rel);
      } else {
        b[0] = this.cx + nx * (R + th / 2 + r); b[1] = this.cy + ny * (R + th / 2 + r);
        if (vn < 0) this.hit(nx, ny, vn, rel);
      }
    }
    hit(nx, ny, vn, rel) {
      const b = this.ball;
      b[2] -= 2 * vn * nx; b[3] -= 2 * vn * ny;
      const sp = hypot(b[2], b[3]);
      if (sp < this.v * 0.6) { const k = this.v / Math.max(sp, 1e-6); b[2] *= k; b[3] *= k; }
      const k = this.k;
      this.dmg[k] += 1;
      if (this.cracks[k].length < 40) this.cracks[k].push([rel, crackPts(this.rng, this.s, this.th)]);
      this.emit('tick', 0.35 + 0.5 * Math.min(1, this.dmg[k] / this.need()));
      this.emit('bounce', Math.abs(vn) / (this.v * 1.5));
      if (this.p.hits > 0 && this.dmg[k] >= this.need()) this.breakRing();
    }
    breakRing() {
      const k = this.k, a = this.ringAngle(), gap = this.gap();
      const [a0, a1] = gap > 0 ? [a + gap / 2, a + TAU - gap / 2] : [a, a + TAU];
      this.shatterGlass(this.cx, this.cy, this.R[k], a0, a1, this.ringColor(k), this.th, 320 * this.s, this.spin);
      this.emit('break', 0.6 + 0.4 * (k + 1) / this.n);
      this.k += 1;
      if (this.k >= this.n) { this.climax(); return; }
      this.v = this.v0 * Math.pow(1 + this.p.accel / 100, this.k);
      const sp = hypot(this.ball[2], this.ball[3]) || 1e-6;
      this.ball[2] *= this.v / sp; this.ball[3] *= this.v / sp;
      this.target = Math.min(this.target + this.p.grow * this.s, this.cap(this.k));
    }
    onClimax() {
      const b = this.ball;
      this.burst(b[0], b[1], 50, 800 * this.s, mix(this.ringColor(this.n - 1), WHITE, 0.4), 1.5, 5 * this.s);
    }
    forceFinish() { while (this.k < this.n) this.breakRing(); }
    draw(cv) {
      const a = this.ringAngle(), gap = this.gap(), th = this.th;
      for (let i = this.k; i < this.n; i++) {
        const R = this.R[i], c = this.ringColor(i);
        const [a0, a1] = gap > 0 ? [a + gap / 2, a + TAU - gap / 2] : [a, a + TAU];
        cv.arc(this.cx, this.cy, R, a0, a1, dim(c, 0.75), th);
        cv.arc(this.cx, this.cy, R - th * 0.22, a0, a1, mix(c, WHITE, 0.65), Math.max(1, th * 0.18));
        const crk = mix(c, WHITE, 0.85);
        for (const [rel, branches] of this.cracks[i]) {
          for (const br of branches) {
            const pts = br.map(([da, dr]) => [this.cx + Math.cos(a + rel + da) * (R + dr), this.cy + Math.sin(a + rel + da) * (R + dr)]);
            cv.poly(pts, crk, false, Math.max(1, th * 0.2), false);
          }
        }
      }
      const b = this.ball, c = mix(this.ringColor(Math.min(this.k, this.n - 1)), WHITE, 0.35);
      cv.circle(b[0], b[1], b[4], c);
      cv.circle(b[0], b[1], b[4] * 0.5, mix(c, WHITE, 0.75));
      this.fx.draw(cv, this.t);
    }
  }

  class Strings extends Scene {
    static get BINS() { return 72; }
    static get MAX_LINES() { return 160; }
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.A = Math.min(p.radius * s, Math.min(this.W, this.H) / 2 - 12 * s);
      this.r = p.ball * s; this.v0 = p.speed * s; this.g = p.gravity * s;
      this.goal = Math.trunc(p.goal);
      this.hits = 0; this.anchors = [];
      const a = r.random() * TAU;
      this.b = [this.cx + Math.cos(a) * this.A * 0.3, this.cy + Math.sin(a) * this.A * 0.3,
        Math.cos(a + 1.9) * this.v0, Math.sin(a + 1.9) * this.v0];
      this.spPhase = r.random() * TAU;
      this.spW = p.spike_spin * Math.PI / 180 * r.sign();
      this.spHalf = 0.085;
      this.heap = new Array(Strings.BINS).fill(0);
      this.grain = 5 * s;
      this.falling = [];
      this.cutT = -9;
    }
    spikeAngles() {
      const n = Math.trunc(this.p.spikes), out = [];
      for (let i = 0; i < n; i++) out.push(this.spPhase + i * TAU / n + this.spW * this.t);
      return out;
    }
    progress() { return Math.min(1, this.hits / this.goal); }
    floorY(x) {
      const B = Strings.BINS;
      const i = Math.trunc(clamp((x - (this.cx - this.A)) / (2 * this.A) * B, 0, B - 1));
      const u = (i + 0.5) / B * 2 - 1;
      return [i, this.cy + this.A * Math.sqrt(Math.max(0, 1 - u * u)) - this.grain * (this.heap[i] + 0.5)];
    }
    drop(i) {
      const B = Strings.BINS;
      for (let n = 0; n < B; n++) {
        let lo = i;
        for (const j of [i - 1, i + 1]) if (j >= 0 && j < B && this.heap[j] + 1 < this.heap[lo]) lo = j;
        if (lo === i) break;
        i = lo;
      }
      this.heap[i] += 1;
    }
    step(dt) {
      const b = this.b;
      b[3] += this.g * dt; b[0] += b[2] * dt; b[1] += b[3] * dt;
      const dx = b[0] - this.cx, dy = b[1] - this.cy, d = hypot(dx, dy) || 1e-9;
      if (d + this.r > this.A && !this.done) {
        const nx = dx / d, ny = dy / d;
        b[0] = this.cx + nx * (this.A - this.r); b[1] = this.cy + ny * (this.A - this.r);
        const vn = b[2] * nx + b[3] * ny;
        if (vn > 0) {
          b[2] -= 2 * vn * nx; b[3] -= 2 * vn * ny;
          const want = this.v0 * clamp(this.ease, 0.7, 1.8), sp = hypot(b[2], b[3]) || 1e-6;
          if (sp < want) { b[2] *= want / sp; b[3] *= want / sp; }
          this.touch(Math.atan2(ny, nx));
        }
      }
      if (this.falling.length) {
        const keep = [];
        for (const f of this.falling) {
          f[2] += this.g * dt; f[1] += f[2] * dt;
          const [i, fy] = this.floorY(f[0]);
          if (f[1] >= fy) this.drop(i); else keep.push(f);
        }
        this.falling = keep;
      }
    }
    touch(ang) {
      this.hits += 1;
      const onSpike = this.spikeAngles().some((sa) => Math.abs(wrap(ang - sa)) < this.spHalf);
      if (onSpike) this.cut();
      else {
        this.anchors.push(ang);
        if (this.anchors.length > Strings.MAX_LINES) this.anchors.shift();
        this.emit('bounce', 0.4 + 0.4 * Math.min(1, this.anchors.length / 40));
      }
      if (this.p.pile) this.falling.push([this.cx + Math.cos(ang) * (this.A - this.grain), this.cy + Math.sin(ang) * (this.A - this.grain) - this.grain, 0]);
      if (this.hits >= this.goal) this.climax();
    }
    cut() {
      const b = this.b, r = this.rng;
      for (const a of this.anchors.slice(-60)) {
        const x = this.cx + Math.cos(a) * this.A, y = this.cy + Math.sin(a) * this.A;
        const mx = (x + b[0]) / 2, my = (y + b[1]) / 2;
        this.fx.add(this.t, mx, my, (r.random() - 0.5) * 300 * this.s, -r.random() * 260 * this.s, 0.7 + 0.5 * r.random(),
          hypot(x - b[0], y - b[1]) * 0.5, this.lineColor(), 3, Math.atan2(y - b[1], x - b[0]), (r.random() - 0.5) * 6);
      }
      this.anchors = []; this.cutT = this.t;
      this.emit('break', 0.7);
    }
    lineColor() { return this.p.white ? [235, 235, 240] : this.col(0); }
    onClimax() {
      this.cut();
      this.shatterGlass(this.cx, this.cy, this.A, 0, TAU, [240, 240, 245], 4 * this.s, 380 * this.s);
      this.burst(this.b[0], this.b[1], 40, 700 * this.s, WHITE, 1.3, 5 * this.s);
    }
    forceFinish() { this.hits = Math.max(this.hits, this.goal); this.climax(); }
    draw(cv) {
      const s = this.s, b = this.b, A = this.A;
      if (!this.done) {
        cv.circle(this.cx, this.cy, A, [240, 240, 245], 3 * s);
        for (const sa of this.spikeAngles()) {
          const h = this.spHalf;
          cv.poly([[this.cx + Math.cos(sa - h) * A, this.cy + Math.sin(sa - h) * A],
            [this.cx + Math.cos(sa) * (A - 34 * s), this.cy + Math.sin(sa) * (A - 34 * s)],
            [this.cx + Math.cos(sa + h) * A, this.cy + Math.sin(sa + h) * A]], RED);
        }
      }
      const lc = dim(this.lineColor(), 0.8);
      for (const a of this.anchors) cv.line(this.cx + Math.cos(a) * A, this.cy + Math.sin(a) * A, b[0], b[1], lc, Math.max(1, 1.4 * s));
      const gc = [225, 225, 232], B = Strings.BINS;
      this.heap.forEach((h, i) => {
        if (!h) return;
        const u = (i + 0.5) / B * 2 - 1, x = this.cx + u * A, y0 = this.cy + A * Math.sqrt(Math.max(0, 1 - u * u));
        for (let j = 0; j < h; j++) cv.circle(x, y0 - this.grain * (j + 0.5), this.grain * 0.5, gc);
      });
      for (const f of this.falling) cv.circle(f[0], f[1], this.grain * 0.5, gc);
      if (!this.done) cv.circle(b[0], b[1], this.r, WHITE);
      this.fx.draw(cv, this.t);
    }
  }

  class MultiRim extends Scene {
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.A = Math.min(this.W, this.H) / 2 - 30 * s;
      this.r = p.ball * s; this.v0 = p.speed * s; this.g = p.gravity * s;
      this.goal = Math.trunc(p.goal);
      this.w = p.spin * Math.PI / 180 * r.sign();
      this.phase = r.random() * TAU;
      const n = Math.trunc(p.sectors);
      this.ops = [];
      for (let i = 0; i < n; i++) {
        if (r.random() < 0.45) this.ops.push(['+', r.randint(1, 3)]);
        else this.ops.push(['x', r.randint(2, Math.trunc(p.maxmul))]);
      }
      const a = r.random() * TAU;
      this.balls = [[this.cx, this.cy, Math.cos(a) * this.v0, Math.sin(a) * this.v0, 0, 0]];
      this.flash = -9;
      this.lit = new Array(n).fill(-9);
    }
    sectorAt(ang) { const n = this.ops.length; return Math.trunc(mod(ang - this.phase - this.w * this.t, TAU) / TAU * n) % n; }
    progress() { return Math.min(1, Math.log(this.balls.length) / Math.log(this.goal)); }
    step(dt) {
      const nw = [];
      for (const b of this.balls) {
        b[3] += this.g * dt; b[0] += b[2] * dt; b[1] += b[3] * dt;
        const dx = b[0] - this.cx, dy = b[1] - this.cy, d = hypot(dx, dy) || 1e-9;
        if (d + this.r <= this.A) continue;
        const nx = dx / d, ny = dy / d;
        b[0] = this.cx + nx * (this.A - this.r); b[1] = this.cy + ny * (this.A - this.r);
        const vn = b[2] * nx + b[3] * ny;
        if (vn <= 0) continue;
        b[2] -= 2 * vn * nx; b[3] -= 2 * vn * ny;
        const sp = hypot(b[2], b[3]) || 1e-6;
        if (sp < this.v0 * 0.7) { b[2] *= this.v0 / sp; b[3] *= this.v0 / sp; }
        if (this.done || b[4] > this.t) continue;
        b[4] = this.t + 0.25;
        const i = this.sectorAt(Math.atan2(ny, nx));
        if (this.rng.random() >= Math.min(1, 0.55 * this.ease)) { this.emit('tick', 0.25); continue; }
        const [op, k] = this.ops[i], add = op === '+' ? k : k - 1;
        const room = this.goal - this.balls.length - nw.length;
        for (let j = 0; j < Math.min(add, room); j++) {
          const rot = (0.3 + 0.6 * this.rng.random()) * this.rng.sign(), c = Math.cos(rot), sn = Math.sin(rot);
          nw.push([b[0], b[1], b[2] * c - b[3] * sn, b[2] * sn + b[3] * c, this.t + 0.25, i]);
        }
        this.lit[i] = this.t;
        this.emit('pop', 0.3 + 0.6 * Math.min(1, this.balls.length / this.goal));
      }
      if (nw.length) this.balls.push(...nw);
      if (!this.done && this.balls.length >= this.goal) this.climax();
    }
    onClimax() {
      this.flash = this.t;
      const n = this.ops.length, a = this.phase + this.w * this.t;
      for (let i = 0; i < n; i++)
        this.shatterGlass(this.cx, this.cy, this.A + 8 * this.s, a + i * TAU / n, a + (i + 1) * TAU / n, this.col(i), 14 * this.s, 420 * this.s, this.w);
      for (const b of this.balls) { b[2] *= 1.6; b[3] *= 1.6; }
    }
    forceFinish() { this.climax(); }
    draw(cv) {
      const s = this.s, n = this.ops.length, a = this.phase + this.w * this.t;
      if (!this.done) {
        this.ops.forEach(([op, k], i) => {
          const a0 = a + i * TAU / n + 0.03, a1 = a + (i + 1) * TAU / n - 0.03, c = this.col(i);
          const lit = this.t - this.lit[i] < 0.15;
          cv.arc(this.cx, this.cy, this.A + 8 * s, a0, a1, lit ? mix(c, WHITE, 0.6) : c, 14 * s);
          const am = (a0 + a1) / 2;
          cv.text(opText(op, k), this.cx + Math.cos(am) * (this.A - 34 * s), this.cy + Math.sin(am) * (this.A - 34 * s), 22 * s, c);
        });
      }
      for (const b of this.balls) {
        const c = this.col(b[5] + 1);
        cv.circle(b[0], b[1], this.r, c);
        cv.circle(b[0], b[1], this.r * 0.45, mix(c, WHITE, 0.7));
      }
      cv.text(this.balls.length, this.cx, this.cy, 54 * s, this.t - this.flash > 0.4 ? WHITE : this.col(2));
      this.fx.draw(cv, this.t);
    }
  }

  class Grow extends Scene {
    static get MAX_MARKS() { return 240; }
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.A = Math.min(p.radius * s, Math.min(this.W, this.H) / 2 - 12 * s);
      this.r0 = Math.min(p.ball * s, this.A * 0.3);
      this.rmax = this.A * 0.94;
      this.v0 = p.speed * s; this.g = p.gravity * s;
      const a = r.random() * TAU;
      this.b = [this.cx, this.cy - this.A * 0.2, Math.cos(a) * this.v0, Math.sin(a) * this.v0, this.r0];
      this.hits = 0; this.marks = [];
    }
    progress() { return Math.min(1, (this.b[4] - this.r0) / (this.rmax - this.r0)); }
    step(dt) {
      if (this.done) return;
      const b = this.b;
      b[3] += this.g * dt; b[0] += b[2] * dt; b[1] += b[3] * dt;
      const dx = b[0] - this.cx, dy = b[1] - this.cy, d = hypot(dx, dy) || 1e-9;
      if (d + b[4] <= this.A) return;
      const nx = dx / d, ny = dy / d;
      b[0] = this.cx + nx * (this.A - b[4]); b[1] = this.cy + ny * (this.A - b[4]);
      const vn = b[2] * nx + b[3] * ny;
      if (vn <= 0) return;
      b[2] -= 2 * vn * nx; b[3] -= 2 * vn * ny;
      const sp = hypot(b[2], b[3]) || 1e-6;
      if (sp < this.v0 * 0.8) { b[2] *= this.v0 * 0.8 / sp; b[3] *= this.v0 * 0.8 / sp; }
      this.hits += 1;
      const stepR = (this.rmax - this.r0) / this.p.bounces * clamp(this.ease, 0.35, 3);
      b[4] = Math.min(this.rmax, b[4] + stepR);
      if (this.p.marks) {
        this.marks.push([Math.atan2(ny, nx), this.hits]);
        if (this.marks.length > Grow.MAX_MARKS) this.marks.shift();
      }
      this.emit('bounce', 0.3 + 0.6 * this.progress());
      if (b[4] >= this.rmax) this.climax();
    }
    onClimax() {
      const b = this.b;
      this.shatterGlass(this.cx, this.cy, this.A, 0, TAU, mix(this.col(this.hits), WHITE, 0.4), 5 * this.s, 420 * this.s);
      this.burst(b[0], b[1], 70, 900 * this.s, this.col(this.hits), 1.6, 6 * this.s);
    }
    forceFinish() { this.b[4] = this.rmax; this.climax(); }
    draw(cv) {
      const s = this.s, b = this.b;
      if (!this.done) {
        cv.circle(this.cx, this.cy, this.A, [235, 235, 242], 3 * s);
        for (const [ang, ci] of this.marks) cv.arc(this.cx, this.cy, this.A + 7 * s, ang - 0.03, ang + 0.03, this.col(ci), 8 * s);
        const c = this.col(this.hits);
        cv.circle(b[0], b[1], b[4], c);
        cv.circle(b[0], b[1], b[4] * 0.86, dim(c, 0.55));
        cv.text(this.hits, b[0], b[1], Math.max(14 * s, b[4] * 0.42), WHITE);
      }
      this.fx.draw(cv, this.t);
    }
  }

  class GlassGates extends Scene {
    static get MAXB() { return 260; }
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.g = p.gravity * s; this.br = p.ball * s;
      this.goal = Math.trunc(p.goal); this.hp = Math.trunc(p.hp);
      const n = Math.trunc(p.rows), top = this.H * 0.3, bot = this.H * 0.82;
      this.gates = [];
      for (let j = 0; j < n; j++) {
        const ng = r.random() < 0.6 ? 2 : 3;
        for (let i = 0; i < ng; i++) {
          this.gates.push({ row: j, y: top + (bot - top) * (j + 0.5) / n, x: this.W * (0.08 + 0.84 * (i + 0.5) / ng),
            w: this.W * 0.84 / ng * 0.78, op: this.newOp(), dmg: 0, cracks: [], back: 0,
            amp: this.W * 0.04 * r.random(), ph: r.random() * TAU, sp: (0.4 + 0.8 * r.random()) * r.sign() });
        }
      }
      this.balls = []; this.count = 0; this.acc = 0; this.flash = -9;
    }
    newOp() {
      const r = this.rng;
      if (r.random() < 0.3) return ['+', r.randint(2, 5)];
      return ['x', r.randint(2, Math.trunc(this.p.maxmul))];
    }
    gx(gt) { return gt.x + gt.amp * Math.sin(gt.ph + gt.sp * this.t); }
    progress() { return Math.min(1, this.count / this.goal); }
    step(dt) {
      const r = this.rng, s = this.s;
      if (!this.done) {
        this.acc += dt * this.p.rate * clamp(this.ease, 0.35, 3);
        while (this.acc >= 1) {
          this.acc -= 1;
          if (this.balls.length < GlassGates.MAXB) {
            this.balls.push([this.cx + (r.random() - 0.5) * 40 * s, this.H * 0.08, (r.random() - 0.5) * 240 * s, 60 * s, 0, 0]);
            this.emit('tick', 0.2);
          }
        }
      }
      for (const gt of this.gates) {
        if (gt.back && this.t >= gt.back) { gt.back = 0; gt.dmg = 0; gt.cracks = []; gt.op = this.newOp(); }
      }
      const nw = [], keep = [];
      for (const b of this.balls) {
        const py = b[1];
        b[3] += this.g * dt; b[0] += b[2] * dt; b[1] += b[3] * dt;
        if (b[0] < this.br) { b[0] = this.br; b[2] = Math.abs(b[2]); }
        else if (b[0] > this.W - this.br) { b[0] = this.W - this.br; b[2] = -Math.abs(b[2]); }
        for (const gt of this.gates) {
          const bit = 1 << gt.row;
          if (gt.back || (b[4] & bit) || !(py < gt.y && gt.y <= b[1])) continue;
          if (Math.abs(b[0] - this.gx(gt)) > gt.w / 2) continue;
          b[4] |= bit;
          const [op, k] = gt.op;
          b[5] = k;
          const add = op === '+' ? k : k - 1, room = GlassGates.MAXB - this.balls.length - nw.length;
          for (let j = 0; j < add; j++) {
            if (j >= room) { this.count += 1; continue; }
            const off = (j % 2 ? 1 : -1) * Math.trunc((j + 2) / 2) * 70 * s;
            nw.push([b[0], b[1], b[2] + off, b[3] * 0.9, b[4], k]);
          }
          this.hitGate(gt);
        }
        if (b[1] > this.H + this.br) this.count += 1; else keep.push(b);
      }
      this.balls = keep.concat(nw);
      if (!this.done && this.count >= this.goal) this.climax();
    }
    hitGate(gt) {
      gt.dmg += 1;
      const r = this.rng, s = this.s;
      if (gt.cracks.length < 14 && r.random() < 0.6) {
        const x0 = (r.random() - 0.5) * gt.w * 0.9;
        let y = -9 * s;
        const pts = [[x0, y]];
        for (let i = 0; i < 3; i++) { y += 6 * s; pts.push([x0 + (r.random() - 0.5) * 16 * s, y]); }
        gt.cracks.push(pts);
      }
      this.emit('pop', 0.25 + 0.3 * Math.min(1, gt.dmg / this.hp));
      if (gt.dmg >= this.hp) this.smash(gt);
    }
    smash(gt) {
      const x = this.gx(gt), y = gt.y, w = gt.w, r = this.rng, n = Math.trunc(clamp(w / (16 * this.s), 6, 30));
      for (let i = 0; i < n; i++) {
        this.fx.add(this.t, x - w / 2 + w * (i + 0.5) / n, y, (r.random() - 0.5) * 300 * this.s, -r.random() * 260 * this.s,
          0.9 + 0.7 * r.random(), 14 * this.s * (0.6 + 0.8 * r.random()), this.gateColor(gt), 2, r.random() * TAU, (r.random() - 0.5) * 12);
      }
      gt.back = this.t + 1.2;
      this.emit('break', 0.6);
    }
    gateColor(gt) { const [op, k] = gt.op; return this.col(k + (op === '+' ? 3 : 0)); }
    forceFinish() { this.count = Math.max(this.count, this.goal); this.climax(); }
    onClimax() {
      this.flash = this.t;
      for (const gt of this.gates) if (!gt.back) this.smash(gt);
      this.burst(this.cx, this.H * 0.1, 60, 900 * this.s, this.col(2), 1.5, 5 * this.s);
    }
    draw(cv) {
      const s = this.s;
      for (const gt of this.gates) {
        if (gt.back) continue;
        const x = this.gx(gt), y = gt.y, w = gt.w, c = this.gateColor(gt);
        cv.rect(x - w / 2, y - 9 * s, x + w / 2, y + 9 * s, dim(c, 0.28));
        cv.rect(x - w / 2, y - 9 * s, x + w / 2, y + 9 * s, mix(c, WHITE, 0.3), false, 2 * s);
        cv.line(x - w / 2 + 6 * s, y - 5 * s, x - w / 6, y - 5 * s, mix(c, WHITE, 0.7), Math.max(1, 1.5 * s));
        for (const pts of gt.cracks) cv.poly(pts.map(([px, py]) => [x + px, y + py]), mix(c, WHITE, 0.85), false, Math.max(1, 1.3 * s), false);
        cv.text(opText(gt.op[0], gt.op[1]), x, y - 28 * s, 26 * s, c);
      }
      cv.circle(this.cx, this.H * 0.08, 20 * s, this.col(1), 3 * s);
      for (const b of this.balls) cv.circle(b[0], b[1], this.br, b[5] ? this.col(b[5]) : WHITE);
      cv.text(Math.min(this.count, this.goal), this.cx, this.H - 40 * s, 34 * s, this.t - this.flash > 0.4 ? WHITE : this.col(2));
      this.fx.draw(cv, this.t);
    }
  }

  // ------------------------------------------------------------------ scenes: core/retention/arena.py
  const len2 = (x, y) => Math.sqrt(x * x + y * y);   // not Math.hypot: the same bits as the Python twin

  class Duel extends Scene {
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.Ra = Math.min(this.W, this.H) / 2 - 26 * s;
      this.br = Math.min(p.ball * s, this.Ra * 0.2);
      this.v0 = p.speed * s;
      this.fan = p.fan * Math.PI / 180; this.sweep = p.sweep * Math.PI / 180;
      this.hp0 = Number(p.hp);
      const n = Math.trunc(p.teams), base = r.random() * TAU;
      this.f = [];
      for (let i = 0; i < n; i++) {
        const a = base + i * TAU / n, d = this.Ra * 0.5, va = r.random() * TAU;
        this.f.push({ x: this.cx + Math.cos(a) * d, y: this.cy + Math.sin(a) * d,
          vx: Math.cos(va) * this.v0, vy: Math.sin(va) * this.v0,
          la: r.random() * TAU, dir: i % 2 === 0 ? 1 : -1, wm: 0.8 + 0.4 * r.random(),
          flip: 1.5 + 3 * r.random(), hp: this.hp0, alive: true, ci: i, hit: -9 });
      }
      this.lost = 0; this.need = (n - 1) * this.hp0;
    }
    progress() { return Math.min(1, this.lost / this.need); }
    rayEnd(x, y, ang) {
      const ux = Math.cos(ang), uy = Math.sin(ang), ox = x - this.cx, oy = y - this.cy;
      const b = ox * ux + oy * uy, c = ox * ox + oy * oy - this.Ra * this.Ra;
      const t = -b + Math.sqrt(Math.max(0, b * b - c));
      return [x + ux * t, y + uy * t];
    }
    step(dt) {
      const r = this.rng, e = clamp(this.ease, 0.35, 3), br = this.br;
      const fs = this.f.filter((f) => f.alive), lim = this.Ra - br;
      for (const f of fs) {
        f.x += f.vx * dt; f.y += f.vy * dt;
        const dx = f.x - this.cx, dy = f.y - this.cy, d = len2(dx, dy) || 1e-9;
        if (d > lim) {
          const nx = dx / d, ny = dy / d;
          f.x = this.cx + nx * lim; f.y = this.cy + ny * lim;
          const vn = f.vx * nx + f.vy * ny;
          if (vn > 0) { f.vx -= 2 * vn * nx; f.vy -= 2 * vn * ny; this.emit('bounce', 0.35); }
        }
      }
      for (let i = 0; i < fs.length; i++) for (let j = i + 1; j < fs.length; j++) {
        const a = fs[i], b = fs[j], dx = a.x - b.x, dy = a.y - b.y, d2 = dx * dx + dy * dy;
        if (d2 >= (2 * br) ** 2) continue;
        const d = Math.sqrt(d2) + 1e-9, nx = dx / d, ny = dy / d, ov = (2 * br - d) * 0.5;
        a.x += nx * ov; a.y += ny * ov; b.x -= nx * ov; b.y -= ny * ov;
        const vn = (a.vx - b.vx) * nx + (a.vy - b.vy) * ny;
        if (vn < 0) { a.vx -= vn * nx; a.vy -= vn * ny; b.vx += vn * nx; b.vy += vn * ny; this.emit('bounce', 0.6); }
      }
      for (const f of fs) {
        const sp = len2(f.vx, f.vy) || 1e-9;
        f.vx *= this.v0 / sp; f.vy *= this.v0 / sp;
        f.la += f.dir * f.wm * this.sweep * dt;
        if (this.t >= f.flip) { f.dir = -f.dir; f.flip = this.t + 1.5 + 3 * r.random(); }
      }
      let zap = false;
      for (const A of fs) for (const B of fs) {
        if (A === B || !A.alive || !B.alive) continue;
        const dx = B.x - A.x, dy = B.y - A.y, dist = len2(dx, dy) || 1e-9;
        const hw = Math.asin(Math.min(1, br / dist)), ab = Math.atan2(dy, dx), c = A.la - A.dir * this.fan / 2;
        if (Math.abs(wrap(ab - c)) >= this.fan / 2 + hw) continue;
        const dmg = Math.min(B.hp, this.p.dps * e * dt);
        B.hp -= dmg; this.lost += dmg; B.hit = this.t; zap = true;
        if (this.steps % 5 === 0) {
          this.burst(B.x - Math.cos(ab) * br, B.y - Math.sin(ab) * br, 2, 380 * this.s, this.col(A.ci), 0.55, 3.5 * this.s,
            0, ab + Math.PI - 1, ab + Math.PI + 1);
        }
        if (B.hp <= 1e-9) this.kill(B);
      }
      if (zap && this.steps % 10 === 0) this.emit('zap', 0.6);
      if (!this.done && this.f.filter((f) => f.alive).length <= 1) this.climax();
    }
    kill(f) {
      f.alive = false; f.hp = 0;
      this.burst(f.x, f.y, 45, 650 * this.s, this.col(f.ci), 1.2, 5 * this.s);
      this.burst(f.x, f.y, 16, 420 * this.s, WHITE, 0.9, 14 * this.s, 1);
      this.emit('break', 1);
    }
    forceFinish() {
      const alive = this.f.filter((f) => f.alive);
      if (alive.length > 1) {
        let best = alive[0];
        for (const f of alive.slice(1)) if (f.hp > best.hp) best = f;
        for (const f of alive) if (f !== best) { this.lost += f.hp; this.kill(f); }
      }
      this.climax();
    }
    onClimax() {
      for (const f of this.f) if (f.alive) this.burst(f.x, f.y, 60, 800 * this.s, mix(this.col(f.ci), WHITE, 0.4), 1.5, 5 * this.s);
    }
    draw(cv) {
      const s = this.s, fs = this.f.filter((f) => f.alive), m = Math.trunc(this.p.rays);
      cv.circle(this.cx, this.cy, this.Ra, [225, 225, 235], Math.max(2, 3 * s));
      for (const A of fs) {
        const c = this.col(A.ci);
        for (let j = m - 1; j >= 0; j--) {
          const k = m > 1 ? j / (m - 1) : 0, [ex, ey] = this.rayEnd(A.x, A.y, A.la - A.dir * this.fan * k);
          cv.line(A.x, A.y, ex, ey, dim(c, 0.85 - 0.6 * k), Math.max(1, 1.3 * s));
        }
        const [ex, ey] = this.rayEnd(A.x, A.y, A.la);
        cv.line(A.x, A.y, ex, ey, mix(c, WHITE, 0.55), Math.max(1.5, 3 * s));
      }
      for (const A of fs) {
        const c = this.col(A.ci), hit = this.t - A.hit < 0.07;
        cv.circle(A.x, A.y, this.br, dim(c, 0.3));
        cv.circle(A.x, A.y, this.br, hit ? mix(c, WHITE, 0.6) : c, Math.max(2, 3.5 * s));
        const frac = A.hp / this.hp0;
        if (frac > 0) cv.arc(A.x, A.y, this.br + 7 * s, -Math.PI / 2, -Math.PI / 2 + TAU * frac, c, Math.max(2, 3 * s));
        cv.text(Math.ceil(A.hp), A.x, A.y, this.br * 0.62, WHITE);
      }
      this.fx.draw(cv, this.t);
    }
  }

  class Erode extends Scene {
    static get MAX_BALLS() { return 30; }
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.Ra = Math.min(this.W, this.H) / 2 - 24 * s;
      this.th = Math.max(2, 4 * s);
      const c = this.c = Math.max(3, Math.round(p.cell * s));
      const n = this.n = Math.trunc(2 * this.Ra / c) + 1;
      this.x0 = Math.round(this.cx - n * c / 2); this.y0 = Math.round(this.cy - n * c / 2);
      const ang = r.random() * TAU;
      this.ux = Math.cos(ang); this.uy = Math.sin(ang);
      const cut = this.Ra * (1 - 2 * p.mass);
      this.alive = new Uint8Array(n * n); this.shade = new Float64Array(n * n);
      let total = 0;
      for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
        const dx = this.x0 + (i + 0.5) * c - this.cx, dy = this.y0 + (j + 0.5) * c - this.cy, proj = dx * this.ux + dy * this.uy;
        if (Math.sqrt(dx * dx + dy * dy) < this.Ra - c * 0.7 && proj > cut) { this.alive[j * n + i] = 1; total++; }
        this.shade[j * n + i] = 0.34 - 0.16 * clamp((proj - cut) / Math.max(1e-9, this.Ra - cut), 0, 1);
      }
      this.total = total; this.removed = 0;
      const k = Math.trunc(p.arcs);
      this.arcs = [];
      for (let j = 0; j < k; j++) this.arcs.push(this.Ra * (0.22 + 0.7 * (j + 1) / (k + 1)));
      this.br = Math.min(p.ball * s, this.Ra * 0.08);
      this.tr = 15 * s;
      this.tokens = [];
      const m = Math.trunc(p.tokens);
      for (let q = 0; q < m * 40 && this.tokens.length < m; q++) {
        const i = Math.trunc(r.random() * n), j = Math.trunc(r.random() * n);
        if (!this.alive[j * n + i]) continue;
        const px = this.x0 + (i + 0.5) * c, py = this.y0 + (j + 0.5) * c, ddx = px - this.cx, ddy = py - this.cy;
        if (ddx * this.ux + ddy * this.uy - cut < this.tr * 1.5 || len2(ddx, ddy) > this.Ra - this.tr * 2) continue;
        if (this.tokens.some((t) => len2(px - t[0], py - t[1]) < this.tr * 3.2)) continue;
        this.tokens.push([px, py, r.randint(2, Math.trunc(p.maxmul)), true]);
      }
      this.v0 = p.speed * s; this.g = p.gravity * s;
      const a = r.random() * TAU;
      this.balls = [[this.cx - this.ux * this.Ra * 0.55, this.cy - this.uy * this.Ra * 0.55,
        Math.cos(a) * this.v0, Math.sin(a) * this.v0, []]];
    }
    progress() { return this.total ? this.removed / this.total : 1; }
    step(dt) {
      const e = clamp(this.ease, 0.4, 3), chip = this.br * this.p.chip * e, dots = Math.trunc(this.p.dots), add = [];
      const h = dt * clamp(this.ease, 0.6, 2);   // "climax at the end" also speeds the balls up
      for (const b of this.balls) {
        b[3] += this.g * h; b[0] += b[2] * h; b[1] += b[3] * h;
        this.walls(b); this.arcHit(b); this.massHit(b, chip); this.tokenHit(b, add);
        const sp = len2(b[2], b[3]) || 1e-9;
        const k = (this.g === 0 ? this.v0 : clamp(sp, 0.7 * this.v0, 1.6 * this.v0)) / sp;
        b[2] *= k; b[3] *= k;
        if (this.steps % 3 === 0 && dots) { b[4].push([b[0], b[1]]); if (b[4].length > dots) b[4].shift(); }
      }
      this.balls.push(...add);
      if (!this.done && this.removed >= this.total - Math.max(2, this.total * 0.03)) this.clearRest();
    }
    walls(b) {
      const dx = b[0] - this.cx, dy = b[1] - this.cy, d = len2(dx, dy) || 1e-9, lim = this.Ra - this.br - this.th / 2;
      if (d > lim) {
        const nx = dx / d, ny = dy / d;
        b[0] = this.cx + nx * lim; b[1] = this.cy + ny * lim;
        const vn = b[2] * nx + b[3] * ny;
        if (vn > 0) { b[2] -= 2 * vn * nx; b[3] -= 2 * vn * ny; this.emit('bounce', 0.4); }
      }
    }
    arcHit(b) {
      const half = this.br + this.th / 2;
      for (const R of this.arcs) {
        const dx = b[0] - this.cx, dy = b[1] - this.cy;
        if (dy < 0) {   // the arcs are the lower halves: their two ends are round caps
          for (const ex of [this.cx - R, this.cx + R]) {
            const ox = b[0] - ex, oy = b[1] - this.cy, dd = len2(ox, oy);
            if (dd > 1e-9 && dd < half) {
              const nx = ox / dd, ny = oy / dd;
              b[0] = ex + nx * half; b[1] = this.cy + ny * half;
              const vn = b[2] * nx + b[3] * ny;
              if (vn < 0) { b[2] -= 2 * vn * nx; b[3] -= 2 * vn * ny; this.emit('bounce', 0.3); }
            }
          }
          continue;
        }
        const d = len2(dx, dy) || 1e-9;
        if (Math.abs(d - R) >= half) continue;
        const nx = dx / d, ny = dy / d, inside = d < R, to = inside ? R - half : R + half;
        b[0] = this.cx + nx * to; b[1] = this.cy + ny * to;
        const vn = b[2] * nx + b[3] * ny;
        if ((inside && vn > 0) || (!inside && vn < 0)) { b[2] -= 2 * vn * nx; b[3] -= 2 * vn * ny; this.emit('bounce', 0.3); }
      }
    }
    span(x, y, rad) {
      const c = this.c, n = this.n;
      return [Math.max(0, Math.floor((x - rad - this.x0) / c)), Math.min(n - 1, Math.floor((x + rad - this.x0) / c)),
        Math.max(0, Math.floor((y - rad - this.y0) / c)), Math.min(n - 1, Math.floor((y + rad - this.y0) / c))];
    }
    massHit(b, chip) {
      const c = this.c, n = this.n, al = this.alive, reach = (this.br + c * 0.5) ** 2;
      let [i0, i1, j0, j1] = this.span(b[0], b[1], this.br + c);
      let hit = 0, sx = 0, sy = 0;
      for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
        if (!al[j * n + i]) continue;
        const px = this.x0 + (i + 0.5) * c, py = this.y0 + (j + 0.5) * c;
        if ((px - b[0]) ** 2 + (py - b[1]) ** 2 < reach) { hit++; sx += px; sy += py; }
      }
      if (!hit) return;
      let nx = b[0] - sx / hit, ny = b[1] - sy / hit;
      const nn = len2(nx, ny) || 1e-9; nx /= nn; ny /= nn;
      const vn = b[2] * nx + b[3] * ny;
      if (vn < 0) { b[2] -= 2 * vn * nx; b[3] -= 2 * vn * ny; }
      const qx = b[0] - nx * this.br, qy = b[1] - ny * this.br;
      [i0, i1, j0, j1] = this.span(qx, qy, chip);
      let cnt = 0;
      const col = this.col(1);
      for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
        if (!al[j * n + i]) continue;
        const px = this.x0 + (i + 0.5) * c, py = this.y0 + (j + 0.5) * c;
        if ((px - qx) ** 2 + (py - qy) ** 2 < chip * chip) {
          al[j * n + i] = 0; this.removed++; cnt++;
          if (cnt <= 8) this.burst(px, py, 1, 260 * this.s, dim(col, 0.8), 0.8, c * 0.55);
        }
      }
      if (cnt) this.emit('tick', Math.min(1, 0.25 + cnt / 30));
    }
    tokenHit(b, add) {
      for (const tk of this.tokens) {
        if (!tk[3] || len2(b[0] - tk[0], b[1] - tk[1]) >= this.br + this.tr) continue;
        tk[3] = false;
        this.burst(tk[0], tk[1], 30, 500 * this.s, this.tokColor(tk), 1.0, 4 * this.s);
        this.emit('pop', 0.9);
        const more = Math.min(tk[2] - 1, Erode.MAX_BALLS - this.balls.length - add.length);
        for (let q = 0; q < Math.max(0, more); q++) {
          const a = this.rng.random() * TAU;
          add.push([tk[0], tk[1], Math.cos(a) * this.v0, Math.sin(a) * this.v0, []]);
        }
      }
    }
    tokColor(tk) { return this.col(2 + tk[2] % 4); }
    clearRest() {
      const n = this.n, col = this.col(1), idx = [];
      for (let q = 0; q < n * n; q++) if (this.alive[q]) idx.push(q);
      for (let q = 0; q < idx.length; q += 3) {
        const i = idx[q] % n, j = Math.trunc(idx[q] / n);
        this.burst(this.x0 + (i + 0.5) * this.c, this.y0 + (j + 0.5) * this.c, 1, 420 * this.s, dim(col, 0.85), 1.1, this.c * 0.6);
      }
      this.alive.fill(0); this.removed = this.total;
      this.emit('break', 1); this.climax();
    }
    onClimax() { for (const b of this.balls) this.burst(b[0], b[1], 20, 600 * this.s, this.col(0), 1.2, 4 * this.s); }
    forceFinish() { this.clearRest(); }
    draw(cv) {
      const s = this.s, mc = this.col(1), n = this.n, a = this.alive;
      cv.circle(this.cx, this.cy, this.Ra, mc, this.th);
      for (const R of this.arcs) cv.arc(this.cx, this.cy, R, 0, Math.PI, mc, this.th);
      if (this.removed < this.total) {
        if (!this.img || this.img.length !== n * n * 3) this.img = new Uint8ClampedArray(n * n * 3);
        const img = this.img, ec = dim(mix(mc, WHITE, 0.25), 0.55);
        img.fill(0);
        for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
          const q = j * n + i;
          if (!a[q]) continue;
          const edge = !(j > 0 && a[q - n]) || !(j < n - 1 && a[q + n]) || !(i > 0 && a[q - 1]) || !(i < n - 1 && a[q + 1]);
          const k = this.shade[q];
          if (edge) { img[q * 3] = ec[0]; img[q * 3 + 1] = ec[1]; img[q * 3 + 2] = ec[2]; } else { img[q * 3] = mc[0] * k; img[q * 3 + 1] = mc[1] * k; img[q * 3 + 2] = mc[2] * k; }
        }
        cv.image(img, n, n, this.x0, this.y0, this.c);
      }
      for (const tk of this.tokens) {
        if (!tk[3]) continue;
        const tc = this.tokColor(tk);
        cv.circle(tk[0], tk[1], this.tr, dim(tc, 0.45));
        cv.circle(tk[0], tk[1], this.tr, tc, Math.max(1.5, 2.5 * s));
        cv.text('x' + tk[2], tk[0], tk[1], this.tr * 0.75, WHITE);
      }
      const bc = this.col(0);
      for (const b of this.balls) {
        const h = b[4];
        h.forEach(([hx, hy], q) => { const k = (q + 1) / (h.length + 1); cv.circle(hx, hy, this.br * (0.5 + 0.4 * k), dim(bc, 0.35 + 0.5 * k)); });
      }
      for (const b of this.balls) { cv.circle(b[0], b[1], this.br, bc); cv.circle(b[0], b[1], this.br * 0.45, mix(bc, WHITE, 0.6)); }
      this.fx.draw(cv, this.t);
    }
  }

  class Bricks extends Scene {
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.L = Math.trunc(p.layers); this.per = Math.trunc(p.per);
      const Rout = Math.min(p.radius * s, Math.min(this.W, this.H) / 2 - 12 * s);
      let dep = p.depth * s;
      const gl = Math.max(2, 6 * s);
      if (Rout - this.L * (dep + gl) < Rout * 0.38) dep = Rout * 0.62 / this.L - gl;
      this.dep = dep;
      this.e0 = []; this.e1 = [];
      for (let l = 0; l < this.L; l++) { this.e0.push(Rout - (this.L - l) * (dep + gl)); this.e1.push(this.e0[l] + dep); }
      this.slot = TAU / this.per;
      this.bw = this.e0.map((e) => Math.min(p.bar * s, this.slot * e * 0.8));   // a brick's width, per row
      this.alive = this.e0.map(() => new Array(this.per).fill(true));
      this.total = this.L * this.per; this.goal = Math.ceil(this.total * 0.9); this.knocked = 0;
      this.rot0 = r.random() * TAU;
      this.spin = p.spin * Math.PI / 180 * r.sign();
      this.Rw = Math.min(this.W, this.H) / 2 - 4 * s;
      this.br = Math.min(p.ball * s, this.e0[0] * 0.25);
      this.v0 = this.v = p.speed * s;
      this.gf = 1100 * s; this.fall = []; this.balls = [];
      for (let i = 0; i < Math.trunc(p.balls); i++) {
        const a = r.random() * TAU, off = r.random() * this.e0[0] * 0.3, va = r.random() * TAU;
        this.balls.push([this.cx + Math.cos(a) * off, this.cy + Math.sin(a) * off, Math.cos(va) * this.v0, Math.sin(va) * this.v0, i]);
      }
    }
    rot() { return this.rot0 + this.spin * this.t; }
    brickColor(l, i) { return this.p.white ? [132, 132, 140] : dim(this.col(l + 2 * (i % 2)), 0.6); }
    progress() { return Math.min(1, this.knocked / this.goal); }
    step(dt) {
      const h = dt * clamp(this.ease, 0.45, 2.4);
      for (const b of this.balls) {
        b[0] += b[2] * h; b[1] += b[3] * h;
        this.collide(b);
        const dx = b[0] - this.cx, dy = b[1] - this.cy, d = len2(dx, dy) || 1e-9, lim = this.Rw - this.br;
        if (d > lim) {
          const nx = dx / d, ny = dy / d;
          b[0] = this.cx + nx * lim; b[1] = this.cy + ny * lim;
          const vn = b[2] * nx + b[3] * ny;
          if (vn > 0) { b[2] -= 2 * vn * nx; b[3] -= 2 * vn * ny; this.emit('bounce', 0.3); }
        }
        const sp = len2(b[2], b[3]) || 1e-9;
        b[2] *= this.v / sp; b[3] *= this.v / sp;
      }
      if (this.steps % 60 === 0) this.fall = this.fall.filter((f) => this.t - f[0] < 3.5);
      if (!this.done && this.knocked >= this.goal) this.collapse();
    }
    collide(b) {
      const dx = b[0] - this.cx, dy = b[1] - this.cy, d = len2(dx, dy) || 1e-9, phi = Math.atan2(dy, dx), rot = this.rot();
      for (let l = 0; l < this.L; l++) {
        const e0 = this.e0[l], e1 = this.e1[l];
        if (d + this.br <= e0 || d - this.br >= e1) continue;
        const dl = this.br / d;
        let hit = -1;
        for (const off of [0, -dl, dl]) {   // the slot under the ball first, then the ones its edges touch
          const i = mod(Math.floor(mod(phi + off - rot - l * this.slot / 2, TAU) / this.slot), this.per);
          if (this.alive[l][i]) { hit = i; break; }
        }
        if (hit < 0) continue;
        this.knock(l, hit, true);
        const nx = dx / d, ny = dy / d, vn = b[2] * nx + b[3] * ny;
        let to;
        if (d < (e0 + e1) / 2) { to = e0 - this.br; if (vn > 0) { b[2] -= 2 * vn * nx; b[3] -= 2 * vn * ny; } }
        else { to = e1 + this.br; if (vn < 0) { b[2] -= 2 * vn * nx; b[3] -= 2 * vn * ny; } }
        b[0] = this.cx + nx * to; b[1] = this.cy + ny * to;
        b[4] += 1;
        this.v = Math.min(this.v * (1 + this.p.speedup / 100), 2.2 * this.v0);
        return;
      }
    }
    knock(l, i, sparks) {
      const r = this.rng, s = this.s;
      this.alive[l][i] = false; this.knocked++;
      const a = this.rot() + (i + 0.5 + l * 0.5) * this.slot, rm = (this.e0[l] + this.e1[l]) / 2;   // every other row sits half a brick over
      const x = this.cx + Math.cos(a) * rm, y = this.cy + Math.sin(a) * rm;
      const vout = (120 + 200 * r.random()) * s, wv = this.spin * rm;
      const vx = Math.cos(a) * vout - Math.sin(a) * wv;
      const vy = Math.sin(a) * vout + Math.cos(a) * wv - 160 * s * r.random();
      this.fall.push([this.t, x, y, vx, vy, a, (r.random() - 0.5) * 9, this.brickColor(l, i), this.bw[l]]);
      if (sparks) { this.burst(x, y, 5, 250 * s, WHITE, 0.4, 2.5 * s); this.emit('break', 0.5); }
    }
    collapse() {
      for (let l = 0; l < this.L; l++) for (let i = 0; i < this.per; i++) if (this.alive[l][i]) this.knock(l, i, false);
      this.emit('break', 1); this.climax();
    }
    onClimax() { for (const b of this.balls) this.burst(b[0], b[1], 40, 700 * this.s, this.col(b[4]), 1.3, 5 * this.s); }
    forceFinish() { this.collapse(); }
    draw(cv) {
      const s = this.s, rot = this.rot(), cx = this.cx, cy = this.cy;
      if (this.p.moon) cv.circle(cx, cy - this.e0[0] * 0.55, Math.min(this.e0[0] * 0.12, 26 * s), [110, 110, 118]);
      for (let l = 0; l < this.L; l++) {
        const e0 = this.e0[l], e1 = this.e1[l], w = this.bw[l], h0 = w / (2 * e0), h1 = w / (2 * e1);
        for (let i = 0; i < this.per; i++) {
          if (!this.alive[l][i]) continue;
          const ac = rot + (i + 0.5 + l * 0.5) * this.slot;
          cv.poly([[cx + Math.cos(ac - h0) * e0, cy + Math.sin(ac - h0) * e0], [cx + Math.cos(ac + h0) * e0, cy + Math.sin(ac + h0) * e0],
            [cx + Math.cos(ac + h1) * e1, cy + Math.sin(ac + h1) * e1], [cx + Math.cos(ac - h1) * e1, cy + Math.sin(ac - h1) * e1]],
          this.brickColor(l, i));
        }
      }
      const hl = this.dep / 2;
      for (const [t0, x, y, vx, vy, ang, spin, c, w] of this.fall) {
        const tau = this.t - t0, px = x + vx * tau, py = y + vy * tau + 0.5 * this.gf * tau * tau;
        if (py > this.H + 2 * hl) continue;
        const an = ang + spin * tau, ux = Math.cos(an), uy = Math.sin(an), wx = -uy * w / 2, wy = ux * w / 2;
        cv.poly([[px - ux * hl - wx, py - uy * hl - wy], [px + ux * hl - wx, py + uy * hl - wy],
          [px + ux * hl + wx, py + uy * hl + wy], [px - ux * hl + wx, py - uy * hl + wy]], dim(c, 0.55));
      }
      for (const b of this.balls) { const c = this.col(b[4]); cv.circle(b[0], b[1], this.br, c); cv.circle(b[0], b[1], this.br * 0.5, mix(c, WHITE, 0.6)); }
      this.fx.draw(cv, this.t);
    }
  }

  class HexSpiral extends Spiral {
    setup() {
      const p = this.p, s = this.s, r = this.rng;
      this.turns = Math.trunc(p.turns);
      this.br = p.ball * s; this.th = p.thick * s;
      let r0 = p.inner * s, b = Math.max(p.groove * s, 2.6 * this.br + this.th);
      const lim = Math.min(this.W, this.H) / 2 - 14 * s;
      if (r0 + b * this.turns > lim) { const k = lim / (r0 + b * this.turns); r0 *= k; b *= k; }
      this.r0 = r0; this.b = b;
      this.br = Math.min(this.br, (b - this.th) / 2.6);
      this.Ro = r0 + b * this.turns;
      this.rot = r.random() * TAU;
      this.g = p.gravity * s;
      this.w = p.spin * Math.PI / 180;
      const hc = this.hc = Math.max(1.5, Math.min(p.hex * s, (b - this.th) / 4));
      const room = this.th / 2 + hc * 0.85, sx = Math.sqrt(3) * hc, sy = 1.5 * hc;
      const J = Math.ceil(this.Ro / sy), I = Math.ceil(this.Ro / sx) + 1;
      this.cl = [];
      for (let j = -J; j <= J; j++) for (let i = -I; i <= I; i++) {
        const x = i * sx + mod(j, 2) * sx / 2, y = j * sy;
        const lt = mod(Math.atan2(y, x), TAU) / TAU, u = (len2(x, y) - r0) / b - lt, k = Math.floor(u), fr = u - k;
        if (k >= 0 && k + lt < this.turns - 1.5 && fr * b > room && (1 - fr) * b > room) this.cl.push([x, y]);
      }
      this.calive = new Uint8Array(this.cl.length).fill(1);
      this.hs = 2 * hc;
      this.buckets = new Map();
      this.cl.forEach(([x, y], q) => {
        const key = Math.floor(x / this.hs) + ',' + Math.floor(y / this.hs);
        if (!this.buckets.has(key)) this.buckets.set(key, []);
        this.buckets.get(key).push(q);
      });
      this.broken = 0;
      const pts = [], nb = Math.trunc(p.balls);
      for (let q = 0; q < nb * 80 && pts.length < nb; q++) {
        const a = r.random() * TAU, lt = mod(a - this.rot, TAU) / TAU;
        if (!(lt >= 0.55 && lt <= 0.95)) continue;   // the free half turn before the cells: groove turns-2, its outer half
        const rin = r0 + b * (this.turns - 2 + lt), rm = this.th / 2 + this.br * 1.05;
        const d = rin + rm + (b - 2 * rm) * r.random();
        const x = this.cx + Math.cos(a) * d, y = this.cy + Math.sin(a) * d;
        if (pts.some((t) => (x - t[0]) ** 2 + (y - t[1]) ** 2 < (2.1 * this.br) ** 2)) continue;
        pts.push([x, y]);
      }
      this.total = pts.length;
      this.balls = pts.map(([x, y]) => ({ x, y, vx: 0, vy: 0, ci: 0 }));
      this.collected = 0; this.deep = 0;
      this.L0 = this.turns - 1.05;   // how far along the groove the balls start at most (0 is the centre)
      this.gemHit = -9;
    }
    progress() { return this.done ? 1 : this.deep; }
    step(dt) {
      if (!this.balls.length) return;
      const w = this.w * clamp(this.ease, 0.4, 3);
      this.rot += w * dt;
      for (const b of this.balls) { b.vy += this.g * dt; b.x += b.vx * dt; b.y += b.vy * dt; }
      this.pairs();
      this.cellsHit(w);
      let minAlong = Infinity;
      for (const b of this.balls) {
        const dx = b.x - this.cx, dy = b.y - this.cy, phi = Math.atan2(dy, dx), thb = mod(phi - this.rot, TAU);
        const d = len2(dx, dy) + 1e-9, k = Math.floor((d - this.r0) / this.b - thb / TAU);
        b._ = [dx, dy, d, phi, thb, k];
        minAlong = Math.min(minAlong, k + thb / TAU);   // how far along the groove, from the centre (0) to the mouth
      }
      this.deep = Math.max(this.deep, clamp(1 - minAlong / this.L0, 0, 0.999));
      const keep = [];
      let gone = false;
      for (const b of this.balls) {
        if (b._[5] < 0) {
          this.burst(b.x, b.y, 10, 300 * this.s, WHITE, 0.6, 3 * this.s);
          this.collected++; this.gemHit = this.t; this.emit('pop', 0.8); gone = true;
          continue;
        }
        keep.push(b);
      }
      this.balls = keep;
      if (gone && !this.done) this.climax();
      if (!this.balls.length) return;
      const rp = this.b / TAU, half = this.th / 2 + this.br;
      let maxImp = 0;
      for (const b of this.balls) {
        const [dx, dy, d, phi, thb, k] = b._;
        const cp = Math.cos(phi), sp = Math.sin(phi);
        let nx = d * cp + rp * sp, ny = d * sp - rp * cp;
        const nn = len2(nx, ny); nx /= nn; ny /= nn;
        const wvx = -w * dy, wvy = w * dx;
        const rIn = this.r0 + this.b * (thb / TAU + k), penIn = rIn + half - d;
        if (k <= this.turns - 1 && penIn > 0) maxImp = Math.max(maxImp, this.contact(b, penIn, nx, ny, cp, sp, wvx, wvy, 1));
        const arm = k + 1 <= this.turns - 1, rOut = this.r0 + this.b * (thb / TAU + k + 1);
        const penOut = arm ? d - (rOut - half) : d - (this.Ro - this.br);
        if (penOut > 0) {
          if (arm) maxImp = Math.max(maxImp, this.contact(b, penOut, nx, ny, cp, sp, wvx, wvy, -1));
          else maxImp = Math.max(maxImp, this.contact(b, penOut, cp, sp, cp, sp, 0, 0, -1));
        }
      }
      if (maxImp > 250 * this.s) this.emit('tick', Math.min(1, maxImp / (900 * this.s)));
    }
    cellsHit(w) {
      const cr = Math.cos(this.rot), sr = Math.sin(this.rot), reach = this.br * 1.5 + this.hc * 0.85, hs = this.hs;
      const cc = dim(this.cellColor(), 0.9);
      let tick = false;
      for (const b of this.balls) {
        const dx = b.x - this.cx, dy = b.y - this.cy, lx = dx * cr + dy * sr, ly = -dx * sr + dy * cr;
        let best = -1;
        for (let gy = Math.floor((ly - reach) / hs); gy <= Math.floor((ly + reach) / hs); gy++) {
          for (let gx = Math.floor((lx - reach) / hs); gx <= Math.floor((lx + reach) / hs); gx++) {
            const bucket = this.buckets.get(gx + ',' + gy);
            if (!bucket) continue;
            for (const q of bucket) {
              if (!this.calive[q]) continue;
              const [cx_, cy_] = this.cl[q], d2 = (lx - cx_) ** 2 + (ly - cy_) ** 2;
              if (d2 >= reach * reach) continue;
              this.calive[q] = 0; this.broken++; best = q;
              const wx = this.cx + cx_ * cr - cy_ * sr, wy = this.cy + cx_ * sr + cy_ * cr;
              this.burst(wx, wy, 1, 160 * this.s, cc, 0.7, this.hc * 0.5, 0, 0, TAU, -w * (wy - this.cy), w * (wx - this.cx));
            }
          }
        }
        if (best < 0) continue;
        tick = true;
        b.vx *= 0.97; b.vy *= 0.97;   // the cells crumble under the ball: they only slow it a little
      }
      if (tick && this.steps % 3 === 0) this.emit('tick', 0.35);
    }
    cellColor() { return mix(this.col(1), [40, 90, 200], 0.45); }
    forceFinish() { this.climax(); }
    onClimax() {
      const s = this.s, cr = Math.cos(this.rot), sr = Math.sin(this.rot), cc = dim(this.cellColor(), 0.9);
      this.burst(this.cx, this.cy, 70, 900 * s, this.col(2), 1.6, 12 * s, 2);
      this.burst(this.cx, this.cy, 40, 700 * s, WHITE, 1.2, 4 * s);
      let n = 0;
      for (let q = 0; q < this.cl.length; q++) {
        if (!this.calive[q]) continue;
        if (n++ % 2 === 0) {
          const [x, y] = this.cl[q];
          this.burst(this.cx + x * cr - y * sr, this.cy + x * sr + y * cr, 1, 380 * s, cc, 1.1, this.hc * 0.6);
        }
      }
      this.calive.fill(0); this.broken = this.cl.length;
      this.emit('break', 1);
    }
    draw(cv) {
      const s = this.s, n = 48 * this.turns, pts = [];
      for (let i = 0; i <= n; i++) {
        const th = TAU * this.turns * i / n, rr = this.r0 + this.b * th / TAU, a = th + this.rot;
        pts.push([this.cx + Math.cos(a) * rr, this.cy + Math.sin(a) * rr]);
      }
      cv.poly(pts, this.col(1), false, this.th, false);
      cv.circle(this.cx, this.cy, this.Ro, dim(this.col(1), 0.3), Math.max(1, this.th * 0.6));
      const cr = Math.cos(this.rot), sr = Math.sin(this.rot), hexes = [], off = [];
      for (let k = 0; k < 6; k++) {
        const a = this.rot - Math.PI / 2 + k * Math.PI / 3;
        off.push([Math.cos(a) * this.hc * 0.9, Math.sin(a) * this.hc * 0.9]);
      }
      for (let q = 0; q < this.cl.length; q++) {
        if (!this.calive[q]) continue;
        const [x, y] = this.cl[q], wx = this.cx + x * cr - y * sr, wy = this.cy + x * sr + y * cr;
        hexes.push(off.map(([ox, oy]) => [wx + ox, wy + oy]));
      }
      if (hexes.length) {
        const hc = this.cellColor();
        cv.polys(hexes, dim(hc, 0.13));
        cv.polys(hexes, dim(hc, 0.42), false, Math.max(1, 1.2 * s));
      }
      if (!this.done) this.drawGem(cv);
      for (const b of this.balls) cv.circle(b.x, b.y, this.br, WHITE);
      this.fx.draw(cv, this.t);
    }
    drawGem(cv) {
      const gr = Math.min(this.r0 * 0.7, 34 * this.s), ga = this.t * 1.3;
      const top = [this.cx, this.cy - gr], bot = [this.cx, this.cy + gr], eq = [];
      for (let q = 0; q < 4; q++) eq.push([this.cx + Math.cos(ga + q * Math.PI / 2) * gr * 0.75, this.cy + Math.sin(ga + q * Math.PI / 2) * gr * 0.3]);
      const flash = this.t - this.gemHit < 0.15, faces = [];
      for (let q = 0; q < 4; q++) faces.push([Math.sin(ga + (q + 0.5) * Math.PI / 2), q]);
      faces.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
      for (const [depth, q] of faces) {
        let c = this.col(2 + q);
        const k = 0.45 + 0.4 * (depth + 1) / 2;
        if (flash) c = mix(c, WHITE, 0.7);
        const a = eq[q], b = eq[(q + 1) % 4];
        cv.poly([top, a, b], dim(c, k + 0.15));
        cv.poly([bot, a, b], dim(c, k));
      }
    }
  }

  const CLASSES = {
    escape: Escape, multiply: Multiply, breaker: Breaker, lasers: Lasers, comet: Comet, duplicator: Duplicator,
    spikes: Spikes, spiral: Spiral, plinko: Plinko, race: Race, snake: Snake, hourglass: Hourglass, colorsort: ColorSort,
    glass: Glass, strings: Strings, multirim: MultiRim, grow: Grow, glassgates: GlassGates,
    duel: Duel, erode: Erode, bricks: Bricks, hexspiral: HexSpiral,
  };

  // ------------------------------------------------------------------ engine
  const physHz = () => (DATA && DATA.phys_hz) || 120;
  const endMargin = (d) => Math.min(0.8, Math.max(0.25, d * 0.08));

  function scaleContent(id, p, k) {
    const m = meta(id), key = m.fill;
    if (!key) return null;
    const d = m.params.find((x) => x.key === key);
    let v = clamp(p[key] * k, d.min, d.max);
    if (Number.isInteger(d.step)) v = Math.round(v);
    if (v === p[key]) return null;
    return Object.assign({}, p, { [key]: v });
  }

  function makeScene(id, p, seed, W, H, deadline = null) {
    const C = CLASSES[id];
    if (!C) throw new Error('unknown retention scene: ' + id);
    return new C(p, new Rng(seed), W, H, deadline);
  }

  /** Same planner as core/retention/engine.plan_finish: {rate, deadline, forceAt, params}. */
  function planFinish(id, params, seed, duration, W, H) {
    const RMIN = DATA.rate_min, RMAX = DATA.rate_max, hz = physHz();
    let p = resolveParams(id, params);
    const target = Math.max(0.5, duration - endMargin(duration));
    let deadline = target, best = null;
    for (let a = 0; a < 6; a++) {
      const sc = makeScene(id, p, seed, W, H, deadline), limit = Math.trunc(target * RMAX * hz) + 1;
      for (let i = 0; i < limit && !sc.done; i++) sc.update(1 / hz);
      const tc = sc.doneT;
      let cand, q;
      if (tc === null) { cand = [RMAX, deadline, target, 99, p]; q = scaleContent(id, p, 0.6); }
      else {
        const rate = tc / target;
        if (rate >= RMIN && rate <= RMAX) return { rate, deadline, forceAt: null, params: p };
        cand = [clamp(rate, RMIN, RMAX), deadline, rate > RMAX ? target : null, Math.abs(rate - 1), p];
        q = scaleContent(id, p, 1 / rate);
      }
      if (!best || cand[3] < best[3]) best = cand;
      if (q) { p = q; deadline = target; } else deadline *= tc === null ? 0.7 : target / tc;
    }
    return { rate: best[0], deadline: best[1], forceAt: best[2], params: best[4] };
  }

  // ------------------------------------------------------------------ sound (WebAudio clicks)
  const MIN_GAP = { bounce: 0.035, tick: 0.045, pop: 0.04, break: 0.06, zap: 0.1, finish: 0.5 };
  const GAIN = { bounce: 0.55, tick: 0.25, pop: 0.5, break: 0.75, zap: 0.22, finish: 0.9 };
  let audioCtx = null;
  function playSound(kind, strength, i) {
    if (!audioCtx) audioCtx = new (global.AudioContext || global.webkitAudioContext)();
    const ac = audioCtx, t = ac.currentTime, out = ac.createGain();
    out.gain.value = 0.35 * GAIN[kind] * (0.25 + 0.75 * strength);
    out.connect(ac.destination);
    const noise = (dur) => {
      const b = ac.createBuffer(1, Math.max(1, Math.trunc(ac.sampleRate * dur)), ac.sampleRate), d = b.getChannelData(0);
      for (let k = 0; k < d.length; k++) d[k] = (Math.random() * 2 - 1) * Math.exp(-k / (ac.sampleRate * dur * 0.25));
      const src = ac.createBufferSource(); src.buffer = b; return src;
    };
    const tone = (type, f0, f1, dur, g = 1) => {
      const o = ac.createOscillator(), e = ac.createGain();
      o.type = type; o.frequency.setValueAtTime(f0, t); o.frequency.exponentialRampToValueAtTime(f1, t + dur);
      e.gain.setValueAtTime(g, t); e.gain.exponentialRampToValueAtTime(0.001, t + dur);
      o.connect(e).connect(out); o.start(t); o.stop(t + dur);
    };
    if (kind === 'bounce') tone('sine', [1800, 2300, 2900][i % 3], 1500, 0.05);
    else if (kind === 'tick') { const n = noise(0.015); n.connect(out); n.start(t); }
    else if (kind === 'pop') tone('sine', [900, 1150, 1400][i % 3], 300, 0.09);
    else if (kind === 'zap') tone('sawtooth', 1300, 900, 0.08, 0.5);
    else if (kind === 'break') {
      const n = noise(0.25), f = ac.createBiquadFilter(); f.type = 'lowpass'; f.frequency.value = 1400 + 500 * (i % 3);
      n.connect(f).connect(out); n.start(t); tone('sine', 130, 60, 0.2, 0.8);
    } else if (kind === 'finish') {
      [523.25, 659.25, 783.99, 1046.5].forEach((f, k) => {
        const o = ac.createOscillator(), e = ac.createGain(), t0 = t + k * 0.07;
        o.frequency.value = f; e.gain.setValueAtTime(0.4, t0); e.gain.exponentialRampToValueAtTime(0.001, t0 + 1.3);
        o.connect(e).connect(out); o.start(t0); o.stop(t0 + 1.4);
      });
    }
  }

  // ------------------------------------------------------------------ the preview
  class RetentionPreview {
    /**
     * canvas: a <canvas>; its CSS size is kept, the drawing buffer is opts.width x opts.height
     * (default: canvas.clientWidth*devicePixelRatio, height by the 1080x960 aspect).
     * opts: {duration: seconds (loops that long; with finish the climax lands at its end),
     *        finishAtEnd: true|false (default: params.finish_at_end), sound: false,
     *        reseed: false (a new seed on each loop), hold: 2.5 (seconds after the climax before looping
     *        when there is no duration), onEvent(t, kind, strength), onLoop(seed)}
     */
    constructor(canvas, sceneId, params = {}, seed = 1, opts = {}) {
      if (!DATA) throw new Error('RetentionPreview: call RetentionPreview.load() or setScenes() first');
      this.canvas = canvas; this.opts = Object.assign({ sound: false, reseed: false, hold: 2.5 }, opts);
      this.sceneId = sceneId; this.params = params || {}; this.seed = seed >>> 0;
      this.playing = false; this._raf = null;
      this.restart();
    }

    _size() {
      if (this.opts.width && this.opts.height) return [this.opts.width, this.opts.height];
      const dpr = Math.min(2, global.devicePixelRatio || 1);
      const w = Math.max(64, Math.round((this.canvas.clientWidth || 540) * dpr));
      return [w, Math.round(w * 960 / 1080)];
    }

    restart() {
      const [W, H] = this._size();
      let p = resolveParams(this.sceneId, this.params);
      const fin = this.opts.finishAtEnd !== undefined ? this.opts.finishAtEnd : p.finish_at_end;
      this.rate = 1; this.deadline = null; this.forceAt = null;
      if (fin && this.opts.duration) {
        const plan = planFinish(this.sceneId, p, this.seed, this.opts.duration, W, H);
        this.rate = plan.rate; this.deadline = plan.deadline; this.forceAt = plan.forceAt; p = plan.params;
      }
      this.resolved = p;
      this.scene = makeScene(this.sceneId, p, this.seed, W, H, this.deadline);
      this.cv = new Canvas(this.canvas, W, H, p, this.scene.pal, this.seed);
      this.cv.trail = Math.min(this.cv.trail, this.scene.constructor.MAX_TRAIL);
      this.time = 0; this.steps = 0; this.seen = 0; this.lastSound = {};
      this.cv.begin(); this.scene.draw(this.cv); this.cv.end();
    }

    setScene(sceneId, params, seed) {
      this.sceneId = sceneId;
      if (params !== undefined) this.params = params || {};
      if (seed !== undefined) this.seed = seed >>> 0;
      this.restart();
    }
    setParams(params) { this.params = params || {}; this.restart(); }
    setSeed(seed) { this.seed = seed >>> 0; this.restart(); }
    setOptions(opts) { Object.assign(this.opts, opts); this.restart(); }

    play() {
      if (this.playing) return;
      this.playing = true;
      let last = performance.now();
      const tick = (now) => {
        if (!this.playing) return;
        const dt = Math.min(0.1, (now - last) / 1000); last = now;
        this.advance(dt);
        this._raf = requestAnimationFrame(tick);
      };
      this._raf = requestAnimationFrame(tick);
    }
    stop() { this.playing = false; if (this._raf) cancelAnimationFrame(this._raf); this._raf = null; }

    advance(dt) {
      const sc = this.scene, hz = physHz();
      this.time += dt;
      const dur = this.opts.duration;
      if ((dur && this.time >= dur) || (!dur && sc.done && this.time - sc.doneT / this.rate > this.opts.hold)) {
        if (this.opts.reseed) this.seed = (this.seed + 1) >>> 0;
        this.restart();
        if (this.opts.onLoop) this.opts.onLoop(this.seed);
        return;
      }
      if (this.forceAt !== null && this.time >= this.forceAt && !sc.done) sc.forceFinish();
      const want = Math.round(this.rate * this.time * hz);
      let guard = 0;
      while (this.steps < want && guard++ < hz) { sc.update(1 / hz); this.steps++; }
      for (let i = this.seen; i < sc.events.length; i++) {
        const [t, kind, strength] = sc.events[i], tp = t / this.rate;
        if (this.opts.onEvent) this.opts.onEvent(tp, kind, strength);
        if (this.opts.sound && MIN_GAP[kind] !== undefined && tp - (this.lastSound[kind] ?? -9) >= MIN_GAP[kind]) {
          this.lastSound[kind] = tp;
          try { playSound(kind, strength, i); } catch (e) { /* no audio */ }
        }
      }
      this.seen = sc.events.length;
      this.cv.begin(); sc.draw(this.cv); this.cv.end();
    }

    // ---- static API
    static async load(url = 'scenes.json') {
      const r = await fetch(url);
      if (!r.ok) throw new Error('scenes.json: HTTP ' + r.status);
      RetentionPreview.setScenes(await r.json());
      return DATA;
    }
    static setScenes(data) { DATA = data; }
    static get scenes() { return DATA ? DATA.scenes : []; }
    static get palettes() { return DATA ? DATA.palettes : {}; }
    static randomize(id, seed) { return randomize(id, seed); }
    static resolveParams(id, params) { return resolveParams(id, params); }
    static planFinish(id, params, seed, duration, W = 1080, H = 960) { return planFinish(id, params, seed, duration, W, H); }
  }

  RetentionPreview.Rng = Rng;
  RetentionPreview._internals = { makeScene, resolveParams, CLASSES };
  global.RetentionPreview = RetentionPreview;
  if (typeof module !== 'undefined' && module.exports) module.exports = RetentionPreview;
})(typeof window !== 'undefined' ? window : globalThis);
