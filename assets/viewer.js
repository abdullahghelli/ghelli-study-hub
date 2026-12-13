(() => {
  /* Palm rejection, shared by the paper viewer and writing on question cards. While the stylus is on the screen,
     hovering near it, or just lifted, other touches are taken to be the hand resting on the screen: they don't
     scroll, pinch or draw.
     A hand that lands just before the pen (lifted and put straight back down) looks like a finger at first, so
     whatever it scrolled or zoomed is undone the moment the pen touches down while it's still on the screen,
     as Android does for stylus apps. A finger that scrolled and lifted before the pen came down is left alone. */
  const PALM_MS = 700, LIFT_MS = 250;
  let penDown = 0, penLast = 0, penNoted = false;
  const busy = () => penDown > 0 || Date.now() - penLast < PALM_MS;
  const writing = () => document.querySelector(".qb-card.writing") ||
    [...document.querySelectorAll(".vw-pane[data-tool]")].some(el => el.offsetParent && el.dataset.tool !== "hand");
  window.GSHPalm = {
    busy,
    /* a hand, going by timing only: iPads report a fingertip as wide as 40-60 px, so contact size can't tell a
       finger from a palm (a size test stopped fingers scrolling). A hand that lands just before the pen is undone below. */
    palmy: e => e.pointerType === "touch" && busy(),
    /* this device has a Pencil: remembered for 60 days, so fingers scroll from the first touch after a reload */
    seen: (() => { try { return Date.now() - (+localStorage.getItem("gsh-pen") || 0) < 60 * 864e5; } catch (e) { return false; } })(),
    SLOP: 10,    /* px a finger moves before it scrolls, so a resting hand's drift doesn't nudge the page */
    /* "Write with finger" (off unless chosen): otherwise only a stylus (or a mouse) writes and fingers scroll and
       zoom. Remembered on this device, and shared by the paper viewer and question cards. */
    get fingerWrite() { try { return localStorage.getItem("gsh-finger-write") === "1"; } catch (e) { return false; } },
    setFingerWrite(on) { try { localStorage.setItem("gsh-finger-write", on ? "1" : "0"); } catch (e) {} document.documentElement.classList.toggle("finger-write", !!on); },
    touchScreen: navigator.maxTouchPoints > 0,
  };
  /* where everything was scrolled to when each touch landed */
  const touches = new Map(), lifted = [];
  const snap = () => ({ x: scrollX, y: scrollY,
    panes: [...document.querySelectorAll(".vw-pane")].filter(el => el.offsetParent).map(el => [el, el.scrollLeft, el.scrollTop]) });
  const undoHand = () => {
    const now = Date.now();
    const hand = [...touches.values(), ...lifted.filter(t => now - t.end < LIFT_MS)];
    touches.clear(); lifted.length = 0;
    if (!hand.length) return;
    const s = hand.sort((a, b) => a.t - b.t)[0].s;
    window.dispatchEvent(new Event("gsh-palm"));    /* the viewer drops a pinch in progress */
    window.scrollTo(s.x, s.y);
    s.panes.forEach(([el, l, t]) => { el.scrollLeft = l; el.scrollTop = t; });
  };
  document.addEventListener("pointerdown", e => {
    if (e.pointerType === "pen") {
      penDown++; penLast = Date.now();
      if (!window.GSHPalm.seen || !penNoted) { penNoted = true; try { localStorage.setItem("gsh-pen", Date.now()); } catch (err) {} }
      window.GSHPalm.seen = true;
      if (writing()) undoHand();
    } else if (e.pointerType === "touch" && writing()) touches.set(e.pointerId, { t: Date.now(), s: snap() });
  }, true);
  const up = e => {
    if (e.pointerType === "pen") { penDown = Math.max(0, penDown - 1); penLast = Date.now(); return; }
    const t = touches.get(e.pointerId);
    if (t) { touches.delete(e.pointerId); t.end = Date.now(); lifted.push(t); if (lifted.length > 8) lifted.shift(); }
  };
  document.addEventListener("pointerup", up, true);
  /* and if a Pencil tap on a button still doesn't arrive as a click, click it (once). Every control on the site:
     buttons, links, labels, summaries. Safari can deliver the real click late (after its double-tap wait), so a late
     real click after ours is dropped: otherwise toggles (Show answer, Write) opened and shut again, and Next skipped
     two questions. A tap Safari cancels (it read the Pencil's small drift as the start of a scroll) still counts. */
  const TAPPABLE = "button, [role=button], a[href], label, summary";
  /* the real click comes after pointerup, so the tap is watched (watch) until then: it used to be forgotten at
     pointerup, its click went unseen, and every Pencil tap was clicked twice */
  let penTap = null, ours = null, watch = null;
  const fire = tap => setTimeout(() => {
    if (watch === tap) watch = null;
    if (tap.clicked || !tap.b.isConnected || tap.b.disabled) return;
    ours = { b: tap.b, t: Date.now() }; tap.b.click();
  }, 350);
  document.addEventListener("pointerdown", e => {
    if (e.pointerType !== "pen") return;
    const b = e.target.nodeType === 1 && e.target.closest(TAPPABLE);
    penTap = b && !b.disabled ? { b, x: e.clientX, y: e.clientY, mx: e.clientX, my: e.clientY, t: Date.now(), clicked: false } : null;
  }, true);
  document.addEventListener("click", e => {
    if (ours && e.isTrusted && Date.now() - ours.t < 1200 && e.target.nodeType === 1 && ours.b.contains(e.target)) {
      ours = null; e.preventDefault(); e.stopImmediatePropagation(); return;
    }
    for (const t of [penTap, watch]) if (t && e.target.nodeType === 1 && t.b.contains(e.target)) t.clicked = true;
  }, true);
  document.addEventListener("pointermove", e => { if (e.pointerType === "pen" && penTap) { penTap.mx = e.clientX; penTap.my = e.clientY; } }, true);
  document.addEventListener("pointerup", e => {
    if (e.pointerType !== "pen" || !penTap) return;
    const tap = penTap; penTap = null;
    const b = e.target.nodeType === 1 && e.target.closest(TAPPABLE);
    if (b !== tap.b || Math.hypot(e.clientX - tap.x, e.clientY - tap.y) > 12) return;
    watch = tap; fire(tap);
  }, true);
  document.addEventListener("pointercancel", e => {
    if (e.pointerType !== "pen" || !penTap) return;
    const tap = penTap; penTap = null;
    if (Date.now() - tap.t < 600 && Math.hypot(tap.mx - tap.x, tap.my - tap.y) <= 12) { watch = tap; fire(tap); }
  }, true);
  document.addEventListener("pointercancel", up, true);
  document.addEventListener("pointermove", e => { if (e.pointerType === "pen") penLast = Date.now(); }, true);
  /* question cards let the browser scroll and zoom under a finger (see style.css), unless fingers write */
  document.documentElement.classList.toggle("finger-write", window.GSHPalm.fingerWrite);
  /* iPad: while writing, the Pencil never scrolls the page, and neither does a resting palm
     (Pencil touches are "stylus", the hand "direct") */
  /* buttons and other controls: a Pencil tap there is a tap, never writing. Stopping its small drift (touchmove)
     would stop iPad Safari turning it into a click, so controls are left alone */
  const CONTROL = "button, a, input, select, textarea, label, summary, [role=button], [data-k], .qb-inkbar, .qb-xbot, .vw-bar";
  const onControl = t => t && t.nodeType === 1 && !!t.closest(CONTROL);
  document.addEventListener("touchmove", e => {
    if (!writing()) return;
    if (onControl(e.target)) return;
    if ([...e.touches].some(t => t.touchType === "stylus")) { e.preventDefault(); return; }
    if (!window.GSHPalm.seen) return;
    const direct = [...e.touches].some(t => t.touchType !== "stylus");
    if (direct && (busy() || [...e.touches].some(t => t.touchType === "stylus"))) e.preventDefault();
  }, { passive: false, capture: true });
})();

/* Pop-up PDF viewer: page controls, bookmarks, search, annotate (pen, highlighter,
   text, eraser, undo/redo), zoom, mark scheme side by side, autosave, annotated download. */
(() => {
  /* Bundled libraries (pdf.js 6.2.108 Apache-2.0, pdf-lib 1.17.1 MIT), served from this site. */
  const PDFJS = "/assets/vendor/pdf.min.mjs";
  const COMPAT = "/assets/vendor/pdf-compat.mjs";            /* fills in new built-ins older browsers (Safari 17) lack */
  const WORKER = "/assets/vendor/pdf.worker.compat.mjs";     /* compat + pdf.worker.min.mjs */
  const PDFLIB = "/assets/vendor/pdf-lib.min.js";

  const scripts = {};
  const loadScript = src => scripts[src] ||= new Promise((res, rej) => {
    const s = document.createElement("script"); s.src = src; s.onload = res;
    s.onerror = () => rej(new Error("Couldn't load " + src)); document.head.appendChild(s);
  });
  let lib = null;
  async function pdfjs() {
    if (lib) return lib;
    /* Safari can't loop over a ReadableStream with "for await" yet; pdf.js reads a page's text that way */
    if (window.ReadableStream && !ReadableStream.prototype[Symbol.asyncIterator]) {
      ReadableStream.prototype[Symbol.asyncIterator] = async function* () {
        const r = this.getReader();
        try { for (;;) { const { done, value } = await r.read(); if (done) return; yield value; } } finally { r.releaseLock(); }
      };
    }
    await import(COMPAT);
    lib = await import(PDFJS);
    lib.GlobalWorkerOptions.workerSrc = WORKER;
    return lib;
  }
  /* One PDF worker for the whole site. Without it pdf.js starts a new worker (a whole copy of its engine on
     another thread) for every PDF opened; the question bank opens many, and iPads ran out of memory. */
  let sharedWorker = null;
  const worker = L => {
    if (!sharedWorker || sharedWorker.destroyed) sharedWorker = new L.PDFWorker();
    return sharedWorker;
  };

  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const store = {
    get(k) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : null; } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch (e) { return false; } },
  };

  /* Pen colours: chalk white, pale yellow and mint green (from the house notes style).
     Each has a version for dark pages (true chalk colour) and a deeper one so it reads on white paper. */
  const PALETTE = {
    green:  { name: "Green",  dark: "#6ee7af", light: "#11905d" },
    coral:  { name: "Coral",  dark: "#f19d90", light: "#d2533c" },
    yellow: { name: "Yellow", dark: "#e0e582", light: "#9a8a00" },
    purple: { name: "Purple", dark: "#c3a4e6", light: "#7a4fd0" },
    ink:    { name: "White",  dark: "#f3f3ef", light: "#1b1f1e" },
  };
  const LEGACY = { red: "#d93025", blue: "#1a64d6" };
  const colorOf = (c, dark) => PALETTE[c] ? PALETTE[c][dark ? "dark" : "light"] : (LEGACY[c] || (/^#[0-9a-f]{6}$/i.test(c || "") ? c : PALETTE.ink[dark ? "dark" : "light"]));
  const RECENT_KEY = "gsh-pv-colors";
  const WIDTH = { pen: 0.0025, highlighter: 0.016 };
  /* Scribble to rub out, shared by the paper viewer and question cards. P: the pen stroke; items: strokes as point
     lists ({ p, w }, or null to skip); x and y in the same unit (fractions of the width). Returns the indexes of the
     strokes the scribble rubs out — none if it isn't a scribble.
     Any size or shape counts — one word, a whole line, several lines — as long as:
     · it swings back and forth at least 4 times, each swing a good part of its own size, so the wobble of a line or
       an underline never counts;
     · most of it is drawn over writing that's already there. Joined-up handwriting swings back and forth too, but
       it goes on empty paper (or just brushes the line above), so it is never taken for a scribble;
     · it rubs out only strokes it covers: most of each stroke has the scribble on both sides of it, up and down
       and left and right, so writing it only grazes (the line above or below) stays.
     Students can switch it off (scratchOn), and Undo brings back anything rubbed out. */
  const SCRATCH_KEY = "gsh-scratch";
  const scratchOn = () => { try { return localStorage.getItem(SCRATCH_KEY) !== "off"; } catch (e) { return true; } };
  const setScratch = on => { try { on ? localStorage.removeItem(SCRATCH_KEY) : localStorage.setItem(SCRATCH_KEY, "off"); } catch (e) {} };
  /* points along a stroke, at most `step` apart */
  const resample = (pts, step) => {
    const out = [];
    pts.forEach((q, k) => {
      if (k) { const [x0, y0] = pts[k - 1], n = Math.ceil(Math.hypot(q[0] - x0, q[1] - y0) / step); for (let j = 1; j < n; j++) out.push([x0 + (q[0] - x0) * j / n, y0 + (q[1] - y0) * j / n]); }
      out.push([q[0], q[1]]);
    });
    return out;
  };
  /* a grid of points, to find the ones near a spot quickly */
  const grid = (pts, cell) => {
    const g = new Map();
    pts.forEach(q => { const k = Math.floor(q[0] / cell) + "," + Math.floor(q[1] / cell); (g.get(k) || g.set(k, []).get(k)).push(q); });
    return (x, y, r, fn) => {
      for (let i = Math.floor((x - r) / cell); i <= Math.floor((x + r) / cell); i++)
        for (let j = Math.floor((y - r) / cell); j <= Math.floor((y + r) / cell); j++) { const c = g.get(i + "," + j); if (c) for (const q of c) if (fn(q) === false) return; }
    };
  };
  function scribbleHits(P, items) {
    if (!scratchOn() || P.length < 14 || !items.length) return [];
    let len = 0, b = [Infinity, Infinity, -Infinity, -Infinity];
    P.forEach(([x, y], k) => {
      b = [Math.min(b[0], x), Math.min(b[1], y), Math.max(b[2], x), Math.max(b[3], y)];
      if (k) len += Math.hypot(x - P[k - 1][0], y - P[k - 1][1]);
    });
    const turns = ax => {
      const min = Math.max(0.35 * (b[ax + 2] - b[ax]), 0.008);
      let dir = 0, hi = P[0][ax], lo = P[0][ax], n = 0;
      for (const q of P) {
        const v = q[ax];
        if (dir >= 0) hi = Math.max(hi, v);
        if (dir <= 0) lo = Math.min(lo, v);
        if (dir >= 0 && hi - v >= min) { if (dir) n++; dir = -1; lo = v; }
        else if (dir <= 0 && v - lo >= min) { if (dir) n++; dir = 1; hi = v; }
      }
      return n;
    };
    if (Math.max(turns(0), turns(1)) < 4 || len < Math.hypot(b[2] - b[0], b[3] - b[1]) * 1.3) return [];
    /* how far apart its swings are: the area it covers shared out along its length */
    const gap = Math.max((b[2] - b[0]) * (b[3] - b[1]) / len, 0.002);
    const S = resample(P, 0.0015);
    /* the writing near it */
    const near = items.map((it, i) => it && it.p && it.p.length && it.p.some(([x, y]) => x > b[0] - 0.02 && x < b[2] + 0.02 && y > b[1] - 0.02 && y < b[3] + 0.02) ? i : -1).filter(i => i >= 0);
    if (!near.length) return [];
    /* the size of the writing there: how far the pen goes up or down before turning, the middle of all of them
       (the height of its small letters; whole strokes are no good: a joined-up word with an l or a g is three times taller) */
    const hs = [];
    near.forEach(i => {
      const ys = items[i].p.map(q => q[1]); let lo = ys[0], hi = ys[0], dir = 0, n = 0;
      ys.forEach(y => { lo = Math.min(lo, y); hi = Math.max(hi, y); });
      const tiny = Math.max((hi - lo) * 0.15, 0.001);
      let h = ys[0], l = ys[0], last = ys[0];
      ys.forEach(y => {
        if (dir >= 0) h = Math.max(h, y);
        if (dir <= 0) l = Math.min(l, y);
        if (dir >= 0 && h - y >= tiny) { if (dir) { hs.push(h - last); n++; } last = h; dir = -1; l = y; }
        else if (dir <= 0 && y - l >= tiny) { if (dir) { hs.push(last - l); n++; } last = l; dir = 1; h = y; }
      });
      if (!n) hs.push(hi - lo);
    });
    hs.sort((x, y) => x - y);
    const size = Math.max(hs[hs.length >> 1] || 0, 0.006);
    /* 1. drawn over writing: most of the scribble runs over the ink it would rub out */
    const ink = near.flatMap(i => resample(items[i].p, 0.0015)), reach = Math.min(Math.max(size * 0.5, 0.003), 0.015);
    const inkNear = grid(ink, reach);
    let over = 0;
    S.forEach(([x, y]) => { let hit = false; inkNear(x, y, reach, q => { if ((q[0] - x) ** 2 + (q[1] - y) ** 2 <= reach * reach) { hit = true; return false; } }); if (hit) over++; });
    if (over < S.length * 0.5) return [];
    /* 2. what it covers: strokes with the scribble on all four sides of most of their points */
    const R = Math.max(gap * 2.5, size * 1.5), sNear = grid(S, R);
    const covered = (x, y, t) => {
      let l = false, r = false, u = false, d = false;
      sNear(x, y, R, q => {
        const dx = q[0] - x, dy = q[1] - y; if (dx * dx + dy * dy > R * R) return;
        if (dx <= t) l = true; if (dx >= -t) r = true; if (dy <= t) u = true; if (dy >= -t) d = true;
        if (l && r && u && d && Math.abs(dx) > t && Math.abs(dy) > t) return false;
      });
      if (!(l && r && u && d)) return false;
      /* and a pass of the scribble goes close by it */
      const D = Math.max(gap * 1, t * 2), D2 = D * D; let hit = false;
      sNear(x, y, D, q => { if ((q[0] - x) ** 2 + (q[1] - y) ** 2 <= D2) { hit = true; return false; } });
      return hit;
    };
    const gone = near.filter(i => {
      const it = items[i], t = Math.max((it.w || 0) / 2, 0.002), pts = resample(it.p, 0.002);
      return pts.filter(([x, y]) => covered(x, y, t)).length >= pts.length * 0.6;
    });
    if (!gone.length) return [];
    /* 3. and most of the scribble lies over what it rubs out (new writing that clips an old word mostly isn't on it) */
    const goneNear = grid(gone.flatMap(i => resample(items[i].p, 0.0015)), reach);
    let on = 0;
    S.forEach(([x, y]) => { let hit = false; goneNear(x, y, reach, q => { if ((q[0] - x) ** 2 + (q[1] - y) ** 2 <= reach * reach) { hit = true; return false; } }); if (hit) on++; });
    return on >= S.length * 0.5 ? gone : [];
  }

  /* thickness choices (times the normal width), remembered separately for the pen and the highlighter */
  const SIZES = [[0.6, "Thin"], [1, "Medium"], [1.6, "Thick"], [2.4, "Extra thick"]];
  const SIZE_KEY = "gsh-pen-size", SIZE_DOT = [3, 5, 8, 12];
  /* eraser sizes: the circle's diameter as a fraction of the page width (the same choices as on question cards) */
  const ESIZES = [[0.012, "Small eraser"], [0.024, "Medium eraser"], [0.048, "Large eraser"]], ESIZE_KEY = "gsh-eraser-size", EDOT = [8, 13, 20];
  /* the eraser, drawn as a circle of its size where the pen or mouse is */
  let ecur = null;
  /* placed inside the writing area, relative to the canvas, so it sits under the pen whatever the zoom
     (Safari measures the pen against the zoomed view but places fixed elements against the unzoomed page) */
  const placeEraser = (el, target, e, d) => {
    const host = target.offsetParent || document.body;
    if (el.parentNode !== host) host.appendChild(el);
    const r = target.getBoundingClientRect(), k = target.offsetWidth ? r.width / target.offsetWidth : 1, s = d / k;
    Object.assign(el.style, { position: "absolute", width: s + "px", height: s + "px",
      left: target.offsetLeft + (e.clientX - r.left) / k - s / 2 + "px", top: target.offsetTop + (e.clientY - r.top) / k - s / 2 + "px" });
    el.hidden = false;
  };
  const showEraser = (e, d) => {
    if (!ecur) { ecur = document.createElement("div"); ecur.className = "qb-ecursor"; }
    placeEraser(ecur, e.currentTarget && e.currentTarget.getBoundingClientRect ? e.currentTarget : e.target, e, d);
  };
  const hideEraser = () => { if (ecur) ecur.hidden = true; };
  const inPoly = ([x, y], poly) => {
    let c = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const [xi, yi] = poly[i], [xj, yj] = poly[j];
      if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c;
    }
    return c;
  };
  const TEXT_SIZE = 0.02;

  /* ---------- Bookmarks (shared with the sidebar) ---------- */
  const BM_KEY = "gsh-bookmarks";
  const Bookmarks = {
    all() { return store.get(BM_KEY) || []; },
    has(src, page) { return this.all().some(b => b.src === src && b.page === page); },
    toggle(info, page) {
      let list = this.all();
      if (this.has(info.src, page)) list = list.filter(b => !(b.src === info.src && b.page === page));
      else list.unshift({ src: info.src, title: info.title, desc: info.desc || "", ms: info.ms || "", page, at: Date.now() });
      store.set(BM_KEY, list.slice(0, 50));
      window.dispatchEvent(new Event("gsh-bookmarks"));
    },
    remove(src, page) {
      store.set(BM_KEY, this.all().filter(b => !(b.src === src && b.page === page)));
      window.dispatchEvent(new Event("gsh-bookmarks"));
    },
  };

  /* Apple Pencil stroke, drawn the way note-taking apps do: one solid shape whose width flows with pressure.
     The Pencil's points are first joined by a smooth curve and sampled densely; each short step between two
     samples is the hull of two circles (radius from pressure). All the hulls go in one path and are filled once,
     so the ink is a single union: smooth edges, no seams, specks or width steps, and round joins at any angle.
     Ends taper over a set length, so the stroke looks the same however fast it was written.
     pts: [[x, y, pressure], ...] in CSS pixels; width: the stroke's normal width; live: still being written */
  function inkGeom(pts, width, live = false, nRaw) {
    const n = pts.length;
    /* 0. iron out the tiny wobble in the Pencil's positions (it showed as short flat facets on curves): each
          point moves onto a smooth curve fitted to the points around it along the stroke (a weighted
          least-squares parabola, in x and in y against distance along the stroke, using points up to W behind
          and, once they exist, up to W ahead). A parabola follows a real curve, so turns keep their shape, and
          the point nearest the Pencil is already smoothed when it first appears: as more is written it barely
          moves (plain averaging left the newest ink raw and then pulled it into place, so the end of the stroke
          seemed elastic). Only the real points are smoothed: predicted points (nRaw onwards) never pull on the
          ink. A point only changes until the stroke has gone W past it, which is what lets the live stroke
          draw its settled part once. */
    const W = width * 4, sl = [0];
    for (let k = 1; k < n; k++) sl.push(sl[k - 1] + Math.hypot(pts[k][0] - pts[k - 1][0], pts[k][1] - pts[k - 1][1]));
    const m = Math.min(n, nRaw ?? n);
    if (m > 2 && W > 0) {
      const S = sl[m - 1], out = [pts[0]];
      for (let k = 1, a = 0, b = 0; k < m; k++) {
        const hb = Math.min(W, sl[k]), hf = Math.min(W, S - sl[k]), h = W, s2 = 2 * (h / 2) * (h / 2);
        while (sl[a] < sl[k] - hb - 1e-9) a++;
        while (b + 1 < m && sl[b + 1] <= sl[k] + hf + 1e-9) b++;
        let w0 = 0, w1 = 0, w2 = 0, w3 = 0, w4 = 0, x0 = 0, x1 = 0, x2 = 0, y0 = 0, y1 = 0, y2 = 0;
        for (let j = a; j <= b; j++) {
          const u = sl[j] - sl[k], wt = Math.exp(-u * u / s2), X = pts[j][0], Y = pts[j][1];
          w0 += wt; w1 += wt * u; w2 += wt * u * u; w3 += wt * u * u * u; w4 += wt * u * u * u * u;
          x0 += wt * X; x1 += wt * X * u; x2 += wt * X * u * u; y0 += wt * Y; y1 += wt * Y * u; y2 += wt * Y * u * u;
        }
        /* value at u = 0 of the fitted parabola (Cramer's rule); too few points for a parabola: keep the point */
        const det = w0 * (w2 * w4 - w3 * w3) - w1 * (w1 * w4 - w2 * w3) + w2 * (w1 * w3 - w2 * w2);
        const at0 = (v0, v1, v2) => (v0 * (w2 * w4 - w3 * w3) - w1 * (v1 * w4 - v2 * w3) + w2 * (v1 * w3 - v2 * w2)) / det;
        if (b - a >= 3 && Math.abs(det) > 1e-9 * (w0 * w2 * w4 + 1e-12)) out.push([at0(x0, x1, x2), at0(y0, y1, y2), pts[k][2]]);
        else out.push(pts[k]);
      }
      for (let k = m; k < n; k++) out.push(pts[k]);
      pts = out;
    }
    const pr = pts.map((q, k) => (pts[Math.max(0, k - 1)][2] + 2 * q[2] + pts[Math.min(n - 1, k + 1)][2]) / 4);
    /* 1. dense samples along a centripetal Catmull-Rom curve, which passes through every point and bends
          round each turn like a pen does (a curve through the midpoints instead cut each turn short and left
          the parts between as straight lines, so changes of direction looked angular).
          starts[k] = first sample of piece k, which runs from point k to point k + 1 */
    const d = [], starts = [];
    const add = (x, y, p) => { const l = d[d.length - 1]; if (!l || Math.hypot(x - l[0], y - l[1]) > 0.25) d.push([x, y, p]); };
    add(pts[0][0], pts[0][1], pr[0]);
    const P = k => k < 0 ? [2 * pts[0][0] - pts[1][0], 2 * pts[0][1] - pts[1][1]]
      : k >= n ? [2 * pts[n - 1][0] - pts[n - 2][0], 2 * pts[n - 1][1] - pts[n - 2][1]] : pts[k];
    for (let k = 0; k < n - 1; k++) {
      starts.push(d.length);
      const p0 = P(k - 1), p1 = pts[k], p2 = pts[k + 1], p3 = P(k + 2);
      const kn = (a, b) => Math.max(1e-4, Math.sqrt(Math.hypot(b[0] - a[0], b[1] - a[1])));
      const t1 = kn(p0, p1), t2 = t1 + kn(p1, p2), t3 = t2 + kn(p2, p3);
      const len = Math.hypot(p2[0] - p1[0], p2[1] - p1[1]), m = Math.max(1, Math.ceil(len * 1.4 / 0.9));
      for (let i = 1; i <= m; i++) {
        const t = t1 + (t2 - t1) * i / m, q = [0, 0];
        for (const c of [0, 1]) {
          const a1 = ((t1 - t) * p0[c] + t * p1[c]) / t1, a2 = ((t2 - t) * p1[c] + (t - t1) * p2[c]) / (t2 - t1),
            a3 = ((t3 - t) * p2[c] + (t - t2) * p3[c]) / (t3 - t2),
            b1 = ((t2 - t) * a1 + t * a2) / t2, b2 = ((t3 - t) * a2 + (t - t1) * a3) / (t3 - t1);
          q[c] = ((t2 - t) * b1 + (t - t1) * b2) / (t2 - t1);
        }
        add(q[0], q[1], pr[k] + (pr[k + 1] - pr[k]) * i / m);
      }
    }
    /* 2. radius at each sample: pressure (gentle curve), with tapered ends measured by length */
    const dist = [0]; for (let i = 1; i < d.length; i++) dist.push(dist[i - 1] + Math.hypot(d[i][0] - d[i - 1][0], d[i][1] - d[i - 1][1]));
    const total = dist[dist.length - 1], tIn = width * 3, tOut = width * 2.5;
    /* dots and very short marks keep their full size; tapering grows in as the stroke gets longer.
       While writing, the start taper uses a fixed length so finished parts of the stroke never change. */
    const tw = live ? 1 : Math.max(0, Math.min(1, (total - width) / (width * 4)));
    /* width from pressure, averaged along the stroke: the Pencil's pressure flickers slightly from sample to
       sample, which made the edge wobble (a grainy outline); averaging over a few pen-widths keeps real
       pressure changes but irons out the flicker */
    const base = d.map(q => width / 2 * (0.5 + 0.95 * Math.pow(Math.max(0, Math.min(1, q[2])), 0.85)));
    const K = Math.max(2, Math.round(width * 2.5 / 1.2)), N = d.length, pre = [0];
    for (let i = 0; i < N; i++) pre.push(pre[i] + base[i]);
    const rad = d.map((q, i) => {
      const a = Math.max(0, i - K), b = Math.min(N - 1, i + K);
      let r = (pre[b + 1] - pre[a]) / (b - a + 1);
      r *= 1 - tw * (1 - Math.min(1, 0.5 + 0.5 * dist[i] / tIn));
      if (!live) r *= 1 - tw * (1 - Math.min(1, 0.45 + 0.55 * (total - dist[i]) / tOut));
      return Math.max(0.3, r);
    });
    return { d, rad, starts, K, sl, W };
  }
  /* 3. hulls i0..i1-1 (hull i joins samples i-1 and i) added to the current path, all wound the same way */
  function inkHulls(ctx, g, i0, i1) {
    const { d, rad } = g;
    if (d.length === 1 && i0 <= 0) { ctx.moveTo(d[0][0] + rad[0], d[0][1]); ctx.arc(d[0][0], d[0][1], rad[0], 0, Math.PI * 2); return; }
    for (let i = Math.max(1, i0); i < i1; i++) {
      const [ax, ay] = d[i - 1], [bx, by] = d[i], ra = rad[i - 1], rb = rad[i];
      const dx = bx - ax, dy = by - ay, L = Math.hypot(dx, dy);
      if (L <= Math.abs(ra - rb) + 1e-6) {   /* one circle holds the other */
        const [cx, cy, r] = ra > rb ? [ax, ay, ra] : [bx, by, rb];
        ctx.moveTo(cx + r, cy); ctx.arc(cx, cy, r, 0, Math.PI * 2); continue;
      }
      const th = Math.atan2(dy, dx), ph = Math.asin((ra - rb) / L), H = Math.PI / 2;
      ctx.moveTo(ax + ra * Math.cos(th + H + ph), ay + ra * Math.sin(th + H + ph));
      ctx.arc(ax, ay, ra, th + H + ph, th + 3 * H - ph);
      ctx.arc(bx, by, rb, th + 3 * H - ph, th + 5 * H + ph);
      ctx.closePath();
    }
  }
  /* The stroke's outline as one closed shape: down the left edge, round the end, back up the right edge and
     round the start. Browsers smooth the edge of one clean shape properly; a union of hundreds of small
     overlapping pieces gets coarse, stepped edge smoothing (a grainy outline). Sharp turns get round joins. */
  function inkOutline(ctx, g) {
    const { d, rad } = g, N = d.length;
    if (N < 2) return;
    const nx = [], ny = [];
    for (let i = 0; i < N; i++) {
      const a = d[Math.max(0, i - 1)], b = d[Math.min(N - 1, i + 1)];
      let tx = b[0] - a[0], ty = b[1] - a[1]; const L = Math.hypot(tx, ty) || 1; tx /= L; ty /= L;
      nx.push(-ty); ny.push(tx);
    }
    const L = [], R = [];
    for (let i = 0; i < N; i++) {
      const [x, y] = d[i], r = rad[i];
      if (i > 0) {
        /* sharp turn: fill the outer corner with a round join */
        const a0 = Math.atan2(ny[i - 1], nx[i - 1]), a1 = Math.atan2(ny[i], nx[i]);
        let da = a1 - a0; while (da > Math.PI) da -= 2 * Math.PI; while (da < -Math.PI) da += 2 * Math.PI;
        if (Math.abs(da) > 0.3) {
          const steps = Math.ceil(Math.abs(da) / 0.25);
          for (let k = 1; k < steps; k++) {
            const t = a0 + da * k / steps;
            L.push([x + Math.cos(t) * r, y + Math.sin(t) * r]); R.push([x - Math.cos(t) * r, y - Math.sin(t) * r]);
          }
        }
      }
      L.push([x + nx[i] * r, y + ny[i] * r]); R.push([x - nx[i] * r, y - ny[i] * r]);
    }
    const [ex, ey] = d[N - 1], [sx, sy] = d[0];
    ctx.moveTo(L[0][0], L[0][1]);
    for (let i = 1; i < L.length; i++) ctx.lineTo(L[i][0], L[i][1]);
    const ea = Math.atan2(ny[N - 1], nx[N - 1]);
    ctx.arc(ex, ey, rad[N - 1], ea, ea + Math.PI, true);        /* round end */
    for (let i = R.length - 1; i >= 0; i--) ctx.lineTo(R[i][0], R[i][1]);
    const sa = Math.atan2(ny[0], nx[0]);
    ctx.arc(sx, sy, rad[0], sa + Math.PI, sa + 2 * Math.PI, true); /* round start */
    ctx.closePath();
  }
  function drawPressure(ctx, pts, width, live = false, nRaw) {
    if (!pts.length) return;
    const g = inkGeom(pts, width, live, nRaw);
    if (g.d.length < 2) { ctx.beginPath(); inkHulls(ctx, g, 0, 1); ctx.fill(); return; }
    /* 1. the outline, with smooth edges */
    ctx.beginPath(); inkOutline(ctx, g); ctx.fill("nonzero");
    /* 2. the same stroke a little thinner, filling any gap the outline leaves where it folds on a very tight
          turn; it sits inside the outline, so its rougher edges never show */
    const inset = { d: g.d, rad: g.rad.map(r => Math.max(0.15, r - 0.75)) };
    ctx.beginPath(); inkHulls(ctx, inset, 0, inset.d.length); ctx.fill("nonzero");
  }
  const LIVE = new WeakMap();   /* drawing state of the stroke being written */
  const hullBox = (g, i, m) => {   /* bounding box of hull i (samples i-1 and i) */
    const a = g.d[Math.max(0, i - 1)], b = g.d[i], r = Math.max(g.rad[Math.max(0, i - 1)], g.rad[i]) + m;
    return [Math.min(a[0], b[0]) - r, Math.min(a[1], b[1]) - r, Math.max(a[0], b[0]) + r, Math.max(a[1], b[1]) + r];
  };

  /* The paper viewer's screens (the scrolling PDF and the pop-up) are in viewer-ui.js, loaded the first time a paper
     opens: only the teacher opens papers, so students never download them. They borrow what they need from here. */
  const UI_SRC = "/assets/viewer-ui.js?v=" + (document.querySelector('meta[name="gsh-version"]')?.content || "");
  const ui = () => window.ViewerUI ? Promise.resolve(window.ViewerUI) : loadScript(UI_SRC).then(() => window.ViewerUI);

  /* the ink drawing, shared by the viewer's pages and the question cards */
  function drawItems(ctx, items, w, h, dark) {
    for (const it of items || []) {
      if (it.t === "text") {
        ctx.globalAlpha = 1; ctx.fillStyle = colorOf(it.c, dark);
        const size = it.s * w; ctx.font = `500 ${size}px Geist, system-ui, sans-serif`; ctx.textBaseline = "top";
        it.v.split("\n").forEach((line, k) => ctx.fillText(line, it.x * w, it.y * h + k * size * 1.25));
        continue;
      }
      const hl = it.t === "highlighter";
      ctx.globalAlpha = hl ? (dark ? 0.36 : 0.5) : 1;   /* ink blends into the page, so text under a highlight stays crisp */
      const col = colorOf(it.c, dark);
      ctx.strokeStyle = hl && PALETTE[it.c] && !dark ? PALETTE[it.c].dark.replace("#f3f3ef", "#ffe14d") : col;
      ctx.fillStyle = col;
      ctx.lineCap = hl ? "butt" : "round"; ctx.lineJoin = "round";
      const pts = it.p, n = pts.length, X = k => pts[k][0] * w, Y = k => pts[k][1] * h;
      const hasP = !hl && n > 2 && pts[0].length > 2;
      if (n < 3) {
        ctx.lineWidth = it.w * w; ctx.beginPath(); ctx.moveTo(X(0), Y(0));
        if (n === 1) ctx.lineTo(X(0) + 0.1, Y(0)); else ctx.lineTo(X(1), Y(1));
        ctx.stroke();
      } else if (!hasP) {
        /* the same smooth curve through the points as Pencil ink, at a fixed width */
        const g = inkGeom(pts.map((q, k) => [X(k), Y(k), 0.5]), it.w * w, true);
        ctx.lineWidth = it.w * w; ctx.beginPath(); ctx.moveTo(g.d[0][0], g.d[0][1]);
        for (let k = 1; k < g.d.length; k++) ctx.lineTo(g.d[k][0], g.d[k][1]);
        ctx.stroke();
      } else {
        /* Apple Pencil: width follows pressure */
        const pp = pts.map(q => [q[0] * w, q[1] * h, q[2]]);
        /* while writing, also draw where the Pencil is about to be (if the browser predicts it), so ink keeps up with the tip */
        if (it._pred) for (const q of it._pred) pp.push([q[0] * w, q[1] * h, q[2]]);
        drawPressure(ctx, pp, it.w * w, !!it._live, pts.length);
      }
    }
    ctx.globalAlpha = 1;
  }
  /* Shared PDF loading for other parts of the site (question bank snips).
     Only the few most recently used papers stay open: a long topic can draw on dozens of papers, and keeping
     them all open runs a phone out of memory (Safari then reloads the tab, "A problem repeatedly occurred"). */
  const docs = new Map(), KEEP_DOCS = 6;
  function trimDocs(keep) {
    const idle = [...docs.entries()].filter(([, d]) => !d.busy).sort((a, b) => a[1].t - b[1].t);
    let n = docs.size;
    for (const [src, d] of idle) {
      if (n <= keep) break;
      docs.delete(src); n--;
      try { d.ac?.abort(); } catch (e) {}   /* a paper still downloading for the question bank stops, so it doesn't slow the one being opened */
      d.p.then(doc => doc.destroy()).catch(() => {});
    }
  }
  async function withDoc(src, fn) {
    let d = docs.get(src);
    if (!d) {
      /* fetch the whole paper in one request (papers are ~1 MB): one round trip instead of many small range
         requests, and the browser keeps the file, so reopening it (or opening it in full) is quick */
      const ac = new AbortController();
      d = { p: Promise.all([pdfjs(), fetch(src, { signal: ac.signal }).then(r => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })])
              .then(([L, buf]) => L.getDocument({ data: new Uint8Array(buf), worker: worker(L) }).promise), busy: 0, t: 0, ac };
      docs.set(src, d);
      d.p.catch(() => docs.get(src) === d && docs.delete(src));
    }
    d.t = performance.now(); d.busy++;
    try { return await fn(await d.p); }
    finally { d.busy--; trimDocs(window.ViewerUI?.isOpen() ? 0 : KEEP_DOCS); }
  }

  /* the ink drawing, for writing on question cards (cardink.js) */
  const Ink = { draw: (ctx, items, w, h, dark) => drawItems(ctx, items, w, h, dark), colorOf, PALETTE, scribbleHits, scratchOn, setScratch };
  window.Viewer = {
    Ink, Bookmarks, withDoc, openDocs: () => docs.size, loadPdfLib: () => loadScript(PDFLIB),
    open: info => ui().then(U => { const r = U.open(info); window.dispatchEvent(new Event("gsh-viewer-open")); trimDocs(0); return r; }),
    close: () => window.ViewerUI?.close(),
    isOpen: () => !!window.ViewerUI?.isOpen(),
    _k: { drawItems, Bookmarks, EDOT, ESIZES, ESIZE_KEY, LIVE, PALETTE, PDFLIB, RECENT_KEY, SIZES, SIZE_DOT, SIZE_KEY, TEXT_SIZE, WIDTH, colorOf, esc, hideEraser, hullBox, inPoly, inkGeom, inkHulls, loadScript, pdfjs, scratchOn, scribbleHits, setScratch, showEraser, store, worker },
  };
})();
