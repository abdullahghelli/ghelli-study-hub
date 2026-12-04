/* Local test server, standing in for Cloudflare Pages: the static site, the login wall (functions/_middleware.js, with
   the routes in _routes.json), the /api function, Cloudflare's ASSETS binding, and SQLite standing in for D1.
   Sign-in without Google is allowed (DEV_LOGIN: POST /api/auth/dev with an email), so never expose this server to the
   internet; DEV_LOGIN must never be set on the live site.

   node --no-warnings tools/dev/server.mjs [port] [db file]
     TEACHER_EMAILS=you@example.com  sets the teacher accounts (default teacher@test.local) */
import http from "node:http"; import fs from "node:fs"; import path from "node:path"; import { DatabaseSync } from "node:sqlite";
import { fileURLToPath } from "node:url";
const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", ".."), PORT = +process.argv[2] || 8790;
const { onRequest } = await import(path.join(ROOT, "functions/api/[[path]].js") + "?t=" + Date.now());
const mwFile = path.join(ROOT, "functions/_middleware.js");
const mw = fs.existsSync(mwFile) ? (await import(mwFile + "?t=" + Date.now())).onRequest : null;
/* the routes Cloudflare sends past the functions (_routes.json exclude) */
const routes = fs.existsSync(path.join(ROOT, "_routes.json")) ? JSON.parse(fs.readFileSync(path.join(ROOT, "_routes.json"))) : { exclude: [] };
const excluded = p => routes.exclude.some(r => r.endsWith("/*") ? p.startsWith(r.slice(0, -1)) : p === r);
const sql = new DatabaseSync(process.argv[3] || ":memory:");
class Stmt {
  constructor(q, args = []) { this.q = q; this.args = args; }
  bind(...a) { return new Stmt(this.q, a); }
  async first() { return this.run_("get") ?? null; }
  async all() { return { results: this.run_("all") }; }
  async run() { const r = sql.prepare(this.q).run(...this.args); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; }
  run_(m) { const p = sql.prepare(this.q); const r = p[m](...this.args); return m === "all" ? r.map(x => ({ ...x })) : r ? { ...r } : r; }
}
const DB = { prepare: q => new Stmt(q), batch: async st => { const out = []; for (const s of st) out.push(await s.run()); return out; } };
const env = { DB, DEV_LOGIN: "1", TEACHER_EMAILS: process.env.TEACHER_EMAILS || "teacher@test.local" };
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".json": "application/json", ".pdf": "application/pdf", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".png": "image/png", ".xml": "text/xml", ".txt": "text/plain", ".mjs": "text/javascript", ".webp": "image/webp" };
function staticFile(u) {
  let f = path.join(ROOT, decodeURIComponent(u.pathname));
  if (fs.existsSync(f + ".html")) f += ".html";
  else if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) f = fs.existsSync(path.join(f, "index.html")) ? path.join(f, "index.html") : path.join(ROOT, "index.html");
  return new Response(fs.readFileSync(f), { status: 200, headers: { "content-type": TYPES[path.extname(f)] || "application/octet-stream" } });
}
env.ASSETS = { fetch: async r => staticFile(new URL(typeof r === "string" ? r : r.url)) };
http.createServer(async (rq, rs) => {
  const u = new URL(rq.url, "http://localhost:" + PORT);
  const chunks = []; for await (const c of rq) chunks.push(c);
  const req = new Request(u, { method: rq.method, headers: rq.headers, body: ["GET", "HEAD"].includes(rq.method) ? undefined : Buffer.concat(chunks) });
  const inner = async () => u.pathname.startsWith("/api/") ? onRequest({ request: req, env, params: { path: u.pathname.slice(5).split("/") } }) : staticFile(u);
  let res;
  try { res = mw && !excluded(u.pathname) ? await mw({ request: req, env, next: inner }) : await inner(); }
  catch (e) { console.error(e); res = new Response("server error: " + e.message, { status: 500 }); }
  const h = {}; res.headers.forEach((v, k) => h[k] = v); rs.writeHead(res.status, h); rs.end(Buffer.from(await res.arrayBuffer()));
}).listen(PORT, () => console.log("local site on", PORT));
