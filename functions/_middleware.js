/* The site is for the teacher's own students: everything but the sign-in and privacy pages needs signing in.

   Runs on Cloudflare in front of every request (Pages Functions middleware).
   · Open to anyone: /sign-in, /privacy, the site's code and styles (/assets, except the question banks and
     chapters), and /api (it checks sign-in itself).
   · The paper PDFs (/files) only for the teacher: students see questions as pictures cut from them (/qi).
   · The site's contents list (/assets/data.js: subjects, topics, chapters, papers) goes only to signed-in people;
     signed out, it comes back empty, enough to draw the sign-in page and nothing more.
   · Signed out: pages go to /sign-in (and come back after), the question banks and chapters answer 401.
   · Students: no past-papers pages (they go home); the teacher keeps them.
   · Question pictures (/qi/...) go to anyone signed in; the packs they come from (/qimg) are never served.
   · The repo's working files (/tools, /functions, README.md, _routes.json, _headers) answer 404, even signed in.
   · Every page is told who is looking (<meta name="gsh-role">: teacher, student or empty) so it can show the right
     things straight away, and is kept out of search engines (the site isn't meant to be found). */

const COOKIE = "gsh_s";

const isOpen = p =>
  p === "/sign-in" || p === "/privacy" || p === "/privacy.html" || p === "/robots.txt" || p === "/version.json" || p === "/favicon.ico" ||
  p.startsWith("/api/") ||
  (p.startsWith("/assets/") && !p.startsWith("/assets/qbank/") && !p.startsWith("/assets/learn/"));

/* the past-papers pages: /past-papers..., and a subject's /<level>/<board>/<subject>/past-papers */
const isPapersPage = p => /^\/past-papers(\/|\.html$|$)/.test(p) || /^\/[^/]+\/[^/]+\/[^/]+\/past-papers(\.html)?\/?$/.test(p);

/* the same as functions/api: SHA-256 of the session token, base64url */
async function sha256(s) {
  const d = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s)));
  return btoa(String.fromCharCode(...d)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
async function roleOf(req, env) {
  const m = (req.headers.get("cookie") || "").match(new RegExp(`(?:^|;\\s*)${COOKIE}=([A-Za-z0-9_-]+)`));
  if (!m || !env.DB) return "";
  try {
    const u = await env.DB.prepare(`SELECT u.role FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ? AND s.expires > ?`)
      .bind(await sha256(m[1]), Math.floor(Date.now() / 1000)).first();
    return u ? u.role : "";
  } catch (e) { return ""; }   /* tables not made yet: nobody is signed in */
}

const NOINDEX = "noindex, nofollow, noarchive";

/* the contents list as a signed-out visitor gets it: the site's name and nothing in it */
const EMPTY_DATA = `window.SITE = { name: "Ghelli Study Hub", subjects: {}, levels: [], resourceTypes: [], files: {}, papers: {}, years: [], learn: {}, qbanks: {}, formulaSheets: {} };\n`;

/* Questions as pictures (tools/qimg/cut.py): each paper's pictures are packed in one file, qimg/<path>.pk, and sent
   one at a time: /qi/<path>/<n> is picture n of that pack. Packs stay in memory for a while (a topic asks for many
   pictures from the same few papers), and each picture is kept in Cloudflare's cache, so a pack is rarely read. */
const packs = new Map();
async function pack(env, origin, path) {
  let pk = packs.get(path);
  if (!pk) {
    pk = env.ASSETS.fetch(new Request(origin + "/qimg/" + path + ".pk")).then(async r => {
      if (!r.ok) throw new Error("no pack");
      const buf = await r.arrayBuffer(), dv = new DataView(buf);
      if (dv.getUint32(0, true) !== 0x31505147) throw new Error("not a pack");   /* "GQP1" */
      return { buf, dv, n: dv.getUint32(4, true) };
    });
    packs.set(path, pk); pk.catch(() => packs.delete(path));
    while (packs.size > 12) packs.delete(packs.keys().next().value);
  }
  return pk;
}
async function picture(ctx, p) {
  const { request: req, env } = ctx;
  const m = p.match(/^\/qi\/((?:[\w.-]+\/)+[\w.-]+)\/(\d+)$/);
  if (!m) return new Response("Not found", { status: 404 });
  if (!(await roleOf(req, env))) return new Response("Sign in to see this.", { status: 401, headers: { "cache-control": "no-store" } });
  const cache = typeof caches !== "undefined" ? caches.default : null, key = new Request(req.url);
  const hit = cache && await cache.match(key);
  if (hit) return hit;
  try {
    const pk = await pack(env, new URL(req.url).origin, m[1]), n = +m[2];
    if (n >= pk.n) return new Response("Not found", { status: 404 });
    const off = pk.dv.getUint32(8 + 12 * n, true), len = pk.dv.getUint32(12 + 12 * n, true);
    const res = new Response(pk.buf.slice(off, off + len), { headers: {
      "content-type": "image/webp", "cache-control": "private, max-age=31536000, immutable", "x-robots-tag": NOINDEX } });
    if (cache) ctx.waitUntil?.(cache.put(key, new Response(res.clone().body, { headers: { "content-type": "image/webp", "cache-control": "public, max-age=31536000, immutable" } })));
    return res;
  } catch (e) {
    return new Response("Not found", { status: 404, headers: { "cache-control": "no-store" } });
  }
}

export async function onRequest(ctx) {
  const { request: req, env, next } = ctx;
  const url = new URL(req.url), p = url.pathname;
  if (p.startsWith("/api/")) return next();
  /* a question or mark-scheme picture, for anyone signed in */
  if (p.startsWith("/qi/")) return picture(ctx, p);
  /* the papers themselves: only the teacher (they stay in the repo; everyone else sees questions as pictures) */
  if (p.startsWith("/files/")) {
    if ((await roleOf(req, env)) !== "teacher") return new Response("Not found", { status: 404, headers: { "cache-control": "no-store", "x-robots-tag": NOINDEX } });
    const res = await next(), out = new Response(res.body, res);
    out.headers.set("x-robots-tag", NOINDEX); out.headers.set("cache-control", "private, max-age=86400");
    return out;
  }
  /* the repo's own working files (tools, server code, notes, Cloudflare settings, the picture packs themselves) are
     never served, to anyone */
  if (/^\/(tools|functions|qimg)\/|^\/(README\.md|_routes\.json|_headers)$/.test(p)) return new Response("Not found", { status: 404, headers: { "cache-control": "no-store", "x-robots-tag": NOINDEX } });
  const isData = p === "/assets/data.js";
  const role = isOpen(p) && !isData && !p.endsWith(".html") && p !== "/sign-in" && p !== "/privacy" ? null : await roleOf(req, env);
  if (isData && !role) return new Response(EMPTY_DATA, { status: 200, headers: { "content-type": "text/javascript; charset=utf-8", "cache-control": "no-store", "x-robots-tag": NOINDEX } });

  if (role === "") {
    if (!isOpen(p)) {
      if (p.startsWith("/assets/")) return new Response(JSON.stringify({ error: "signed_out", message: "Sign in to see this." }),
        { status: 401, headers: { "content-type": "application/json", "cache-control": "no-store" } });
      const back = p === "/" ? "" : `?next=${encodeURIComponent(p + url.search)}`;
      return new Response(null, { status: 302, headers: { location: `/sign-in${back}`, "cache-control": "no-store", "x-robots-tag": NOINDEX } });
    }
  } else if (role === "student" && isPapersPage(p)) {
    return new Response(null, { status: 302, headers: { location: "/", "cache-control": "no-store" } });
  }

  const res = await next();
  const type = res.headers.get("content-type") || "";
  if (!type.includes("text/html")) {
    const out = new Response(res.body, res);
    out.headers.set("x-robots-tag", NOINDEX);
    if (isData || p.startsWith("/assets/qbank/") || p.startsWith("/assets/learn/")) out.headers.set("cache-control", "private, no-cache");
    return out;
  }
  /* a page: say who is looking, and keep it out of search engines and shared caches */
  const html = (await res.text()).replace(/<head([^>]*)>/i, `<head$1><meta name="gsh-role" content="${role || ""}"><meta name="robots" content="${NOINDEX}">`);
  const headers = new Headers(res.headers);
  headers.delete("content-length"); headers.delete("etag");
  headers.set("cache-control", "private, no-store");
  headers.set("x-robots-tag", NOINDEX);
  return new Response(html, { status: res.status, statusText: res.statusText, headers });
}
