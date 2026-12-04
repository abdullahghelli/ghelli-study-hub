/* The site is for the teacher's own students: everything but the sign-in and privacy pages needs signing in.

   Runs on Cloudflare in front of every request (Pages Functions middleware).
   · Open to anyone: /sign-in, /privacy, the site's code and styles (/assets, except the question banks and
     chapters), /api (it checks sign-in itself), and the paper PDFs (/files): the papers are the exam boards' own and
     stay freely available at their addresses. Only the site's own features sit behind the sign-in.
   · The site's contents list (/assets/data.js: subjects, topics, chapters, papers) goes only to signed-in people;
     signed out, it comes back empty, enough to draw the sign-in page and nothing more.
   · Signed out: pages go to /sign-in (and come back after), the question banks and chapters answer 401.
   · Students: no past-papers pages (they go home); the teacher keeps them.
   · The repo's working files (/tools, /functions, README.md, _routes.json, _headers) answer 404, even signed in.
   · Every page is told who is looking (<meta name="gsh-role">: teacher, student or empty) so it can show the right
     things straight away, and is kept out of search engines (the site isn't meant to be found). */

const COOKIE = "gsh_s";

const isOpen = p =>
  p === "/sign-in" || p === "/privacy" || p === "/privacy.html" || p === "/robots.txt" || p === "/version.json" || p === "/favicon.ico" ||
  p.startsWith("/api/") || p.startsWith("/files/") ||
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

export async function onRequest(ctx) {
  const { request: req, env, next } = ctx;
  const url = new URL(req.url), p = url.pathname;
  if (p.startsWith("/api/")) return next();
  /* the repo's own working files (tools, server code, notes, Cloudflare settings) are never served, to anyone */
  if (/^\/(tools|functions)\/|^\/(README\.md|_routes\.json|_headers)$/.test(p)) return new Response("Not found", { status: 404, headers: { "cache-control": "no-store", "x-robots-tag": NOINDEX } });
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
