/* Where writing is kept, and how it is packed. Shared by question cards (cardink.js), the paper viewer (viewer.js)
   and the account (account.js).

   Packing: each stroke's points ([x, y] or [x, y, pressure], x and y kept to 5 decimals, pressure to 3) become its
   start point and then the small move to each next point, as whole numbers in variable-length bytes, base64'd into
   the stroke's "z"; the whole writing is then gzipped. About 6 times smaller than the plain text it replaces, and it
   unpacks to exactly the same numbers. pack() gives a string: "gc:" + base64 of gzip (or "cj:" + the compact JSON
   where the browser can't gzip). unpack() also reads the older forms: "gz:" (gzipped plain JSON), "js:" (plain
   JSON) and objects as they were kept before.

   Keeping: in the browser's larger store (IndexedDB, typically hundreds of MB where localStorage gives about 5 MB),
   with what has been read kept in memory, so a card or paper can be drawn at once (peek) once loaded (get).
   Writing saved in localStorage by earlier versions ("gsh-cink:…" on cards, "gsh-ann:…" on papers) is moved over
   the first time, then removed from there. If the larger store can't be opened (some private windows), localStorage
   is used as before, but packed. */
(() => {
  /* ---------- packing ---------- */
  const SX = 1e5, SP = 1e3;
  const b64 = u => { let s = ""; for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000)); return btoa(s); };
  const unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
  function encPoints(p) {
    const d = p[0] && p[0].length;
    if ((d !== 2 && d !== 3) || p.some(q => !Array.isArray(q) || q.length !== d || q.some(v => typeof v !== "number" || !isFinite(v)))) return null;
    const out = [d]; let px = 0, py = 0, pp = 0;
    const v = n => { n = n < 0 ? -2 * n - 1 : 2 * n; while (n > 127) { out.push((n % 128) + 128); n = Math.floor(n / 128); } out.push(n); };
    for (const q of p) {
      const x = Math.round(q[0] * SX), y = Math.round(q[1] * SX); v(x - px); v(y - py); px = x; py = y;
      if (d === 3) { const r = Math.round(q[2] * SP); v(r - pp); pp = r; }
    }
    return b64(Uint8Array.from(out));
  }
  function decPoints(str) {
    const b = unb64(str), d = b[0], p = []; let i = 1, x = 0, y = 0, r = 0;
    const v = () => { let n = 0, m = 1, c; do { c = b[i++]; n += (c & 127) * m; m *= 128; } while (c & 128); return n % 2 ? -(n + 1) / 2 : n / 2; };
    while (i < b.length) { x += v(); y += v(); const q = [x / SX, y / SX]; if (d === 3) { r += v(); q.push(r / SP); } p.push(q); }
    return p;
  }
  /* every stroke anywhere in the writing (cards: { s, x, n }; papers: { page: [items] }) */
  const isPts = p => Array.isArray(p) && p.length && Array.isArray(p[0]);
  function squeeze(o) {
    if (Array.isArray(o)) return o.map(squeeze);
    if (!o || typeof o !== "object") return o;
    const r = {};
    for (const [k, v] of Object.entries(o)) r[k] = v;
    if (isPts(o.p)) { const z = encPoints(o.p); if (z) { delete r.p; r.z = z; } }
    for (const k of Object.keys(r)) if (k !== "z" && r[k] && typeof r[k] === "object") r[k] = squeeze(r[k]);
    return r;
  }
  function expand(o) {
    if (Array.isArray(o)) return o.map(expand);
    if (!o || typeof o !== "object") return o;
    const r = {};
    for (const [k, v] of Object.entries(o)) r[k] = k !== "z" && v && typeof v === "object" ? expand(v) : v;
    if (typeof o.z === "string") { r.p = decPoints(o.z); delete r.z; }
    return r;
  }
  const gz = !!(window.CompressionStream && window.DecompressionStream);
  async function pack(obj) {
    if (obj == null) return "";
    const j = JSON.stringify(squeeze(obj));
    if (!gz) return "cj:" + j;
    return "gc:" + b64(new Uint8Array(await new Response(new Blob([j]).stream().pipeThrough(new CompressionStream("gzip"))).arrayBuffer()));
  }
  const gunzip = async s => new Response(new Blob([unb64(s)]).stream().pipeThrough(new DecompressionStream("gzip"))).text();
  async function unpack(d) {
    if (d == null || d === "") return null;
    if (typeof d === "object") return expand(d);
    if (d.startsWith("gc:")) return expand(JSON.parse(await gunzip(d.slice(3))));
    if (d.startsWith("cj:")) return expand(JSON.parse(d.slice(3)));
    if (d.startsWith("gz:")) return JSON.parse(await gunzip(d.slice(3)));
    if (d.startsWith("js:")) return JSON.parse(d.slice(3));
    return JSON.parse(d);
  }

  /* ---------- keeping ---------- */
  const cache = new Map();        /* key -> writing (unpacked), or null for none; only keys already read or written */
  const DB = "gsh-ink", OS = "ink";
  let dbp = null;
  const req = r => new Promise((ok, no) => { r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
  function db() {
    if (!dbp) dbp = new Promise(ok => {
      try {
        const r = indexedDB.open(DB, 1);
        r.onupgradeneeded = () => r.result.createObjectStore(OS);
        r.onsuccess = () => ok(r.result);
        r.onerror = r.onblocked = () => ok(null);
      } catch (e) { ok(null); }
    }).then(d => d ? migrate(d).then(() => d, () => d) : null);
    return dbp;
  }
  const tx = (d, mode) => d.transaction(OS, mode).objectStore(OS);
  const lsGet = k => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, v); return true; } catch (e) { return false; } };
  const lsDel = k => { try { localStorage.removeItem(k); } catch (e) {} };
  const OURS = k => k.startsWith("gsh-cink:") || k.startsWith("gsh-ann:");
  /* writing kept in localStorage by earlier versions: into the larger store, then out of localStorage */
  async function migrate(d) {
    let keys = []; try { keys = Object.keys(localStorage).filter(OURS); } catch (e) {}
    for (const k of keys) {
      const raw = lsGet(k); if (raw == null) continue;
      try {
        const have = await req(tx(d, "readonly").get(k));
        /* packed before the write is opened: a write left waiting closes itself */
        if (have == null) { const v = await unpack(raw); if (v != null) { const packed = await pack(v); await req(tx(d, "readwrite").put(packed, k)); } }
        lsDel(k);
      } catch (e) { /* left in localStorage; tried again next time */ }
    }
  }
  /* the latest write to each key wins, even if an earlier one finishes later */
  const seq = new Map();
  window.InkStore = {
    pack, unpack,
    /* the writing at key if it has been loaded (undefined if not yet) */
    peek: k => cache.has(k) ? cache.get(k) : undefined,
    async get(k) {
      if (cache.has(k)) return cache.get(k);
      const d = await db();
      let raw = null;
      try { raw = d ? await req(tx(d, "readonly").get(k)) : lsGet(k); } catch (e) {}
      let v = null; try { v = await unpack(raw); } catch (e) {}
      if (!cache.has(k)) cache.set(k, v);   /* a write while this was loading wins */
      return cache.get(k);
    },
    /* true once kept; false if the browser refused (storage full) */
    async set(k, v) {
      cache.set(k, v);
      const n = (seq.get(k) || 0) + 1; seq.set(k, n);
      try {
        const packed = await pack(v), d = await db();
        if (seq.get(k) !== n) return true;    /* a newer write is on its way */
        if (d) { await req(tx(d, "readwrite").put(packed, k)); return true; }
        return lsSet(k, packed);
      } catch (e) { return false; }
    },
    async del(k) {
      cache.set(k, null); seq.set(k, (seq.get(k) || 0) + 1);
      const d = await db();
      try { if (d) await req(tx(d, "readwrite").delete(k)); else lsDel(k); } catch (e) {}
    },
    ready: () => db().then(() => true),
    /* writing kept only on this device (not set work): on an iPhone or iPad in Safari, say once that adding the
       site to the Home Screen stops Safari clearing it after a week or so away (a Home Screen site is exempt) */
    deviceOnly() {
      const ios = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
      const app = navigator.standalone || matchMedia("(display-mode: standalone)").matches;
      if (!ios || app || lsGet("gsh-tip-home") || document.querySelector(".ink-tip")) return;
      lsSet("gsh-tip-home", "1");
      const t = document.createElement("div");
      t.className = "ink-tip"; t.setAttribute("role", "status");
      t.innerHTML = `<p><b>Keep your writing safe</b>Safari may clear writing saved on this iPad if you don't visit for a week or so. Add this site to your Home Screen (tap Share, then <b>Add to Home Screen</b>) and open it from there, and it won't. Work your teacher sets is saved to your account anyway.</p><button type="button" class="qb-btn primary">Got it</button>`;
      t.querySelector("button").onclick = () => t.remove();
      document.body.appendChild(t);
    },
  };
  db();
})();
