"""Cut every question-bank question (and its mark-scheme rows) into pictures, packed one file per paper.

The site shows questions as these pictures instead of sending students whole papers. They are cut exactly the way
the worksheet builder cuts them (lines kept together with the working space between them; the paper's side rules,
the line under a question's total and the question's own number covered), because the plan comes from the site's
own code: app.js qbCutPlan, run in a browser signed in as the teacher (tools/qimg/plan.py writes plan-<bank>.json).

    python3 tools/qimg/cut.py PLAN_DIR            cut every paper the plans mention (only what changed)

Pictures: 220 dpi; 16 shades of grey, lossless WebP (printed papers look the same, at about a third of the size),
or colour (lossy WebP, quality 88) when a slice has real colour in it (photos, coloured diagrams).

Packs: qimg/<the paper's path under files/, .pdf -> .pk>, e.g. qimg/a-level/edexcel/further-maths/papers/9fm0-p1-qp-jun2019.pk
    "GQP1" · uint32 count · count x (uint32 offset, uint32 length, uint16 width, uint16 height) · the pictures
Served one picture at a time by functions/_middleware.js (/qi/<the same path without .pk>/<n>).

Each question-bank item gets (in assets/qbank/<bank>.json):
    pq  [[n, h], ...]   its question pictures in its paper's pack (h = height per 1000 of width)
    pa  [[n, h], ...]   its answer pictures in its mark scheme's pack
    ps  [[n, h], ...]   a whole question with parts: its opening lines
    pp  {"a": {"q": [...], "a": [...]}, ...}   ... and each part on its own (for part cards and worksheets)
"""
import glob, hashlib, io, json, os, struct, subprocess, sys, tempfile
from concurrent.futures import ProcessPoolExecutor
from PIL import Image
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DPI = 220          # at most; a picture is also kept to at most MAXW pixels wide (landscape mark scheme pages)
MAXW = 1500


def key(c):
    r = lambda v: round(v, 1)
    return (c["pn"], r(c["x0"]), r(c["x1"]), r(c["t"]), r(c["b"]), tuple(sorted((r(v["x0"]), r(v["x1"]), r(v["y0"]), r(v["y1"])) for v in c["covers"])))


def coloured(im):
    """real colour, not just anti-aliasing: enough pixels well away from grey"""
    a = np.asarray(im.resize((max(1, im.width // 4), max(1, im.height // 4))), dtype=np.int16)
    return float(((a.max(2) - a.min(2)) > 48).mean()) > 0.004


def encode(im):
    b = io.BytesIO()
    if coloured(im):
        im.save(b, "WEBP", quality=88, method=4)
    else:
        g = im.convert("L").point(lambda v: int(round(v / 255 * 15)) * 17)
        g.save(b, "WEBP", lossless=True, method=4)
    return b.getvalue()


def cut_pdf(job):
    """job: (pdf path on the site, crop offsets, [cut, ...]) -> (pack path, [(w, h), ...], bytes written)"""
    src, (cx, cy), cuts = job
    pdf = ROOT + src
    pack = os.path.join(ROOT, "qimg", src[len("/files/"):-len(".pdf")] + ".pk")
    pages = {}
    blobs = []
    with tempfile.TemporaryDirectory() as tmp:
        for c in cuts:
            pn = c["pn"]
            dpi = min(DPI, int(MAXW / max(1, c["x1"] - c["x0"]) * 72))
            S = dpi / 72
            if (pn, dpi) not in pages:
                if len(pages) > 6: pages.clear()
                out = os.path.join(tmp, f"p{pn}_{dpi}")
                subprocess.run(["pdftocairo", "-png", "-cropbox", "-r", str(dpi), "-f", str(pn), "-l", str(pn), "-singlefile", pdf, out], check=True, capture_output=True)
                pages[(pn, dpi)] = Image.open(out + ".png").convert("RGB")
            pg = pages[(pn, dpi)]
            X0, X1, T, B = c["x0"], c["x1"], c["t"], c["b"]
            box = (max(0, int((X0 - cx) * S)), max(0, int((T - cy) * S)), min(pg.width, int(round((X1 - cx) * S))), min(pg.height, int(round((B - cy) * S))))
            im = pg.crop(box)
            if im.width < 2 or im.height < 2:
                im = Image.new("RGB", (max(2, im.width), max(2, im.height)), "white")
            # covers, as the builder draws them: clipped to the band and 1 pt past its edges
            for v in c["covers"]:
                a0, a1 = max(X0 - 1, v["x0"]), min(X1 + 1, v["x1"])
                b0, b1 = max(T - 1, v["y0"]), min(B + 1, v["y1"])
                if a1 > a0 and b1 > b0:
                    im.paste((255, 255, 255), (int((a0 - cx) * S) - box[0], int((b0 - cy) * S) - box[1], int(round((a1 - cx) * S)) - box[0] + 1, int(round((b1 - cy) * S)) - box[1] + 1))
            blobs.append((im.width, im.height, encode(im)))
    os.makedirs(os.path.dirname(pack), exist_ok=True)
    head = b"GQP1" + struct.pack("<I", len(blobs))
    off = len(head) + 12 * len(blobs)
    index = b""
    for w, h, data in blobs:
        index += struct.pack("<IIHH", off, len(data), w, h); off += len(data)
    body = head + index + b"".join(d for _, _, d in blobs)
    with open(pack, "wb") as f:
        f.write(body)
    return pack, [(w, h) for w, h, _ in blobs], off, hashlib.sha1(body).hexdigest()[:8]


def main(plan_dir):
    plans = {os.path.basename(p)[5:-5]: json.load(open(p)) for p in sorted(glob.glob(os.path.join(plan_dir, "plan-*.json")))}
    banks = {b: json.load(open(os.path.join(ROOT, "assets", "qbank", b + ".json"))) for b in plans}
    # Only a whole question and its whole answer are cut. Its opening lines, its parts and their answers (and part
    # cards' answers) are crops of those pictures: [n, h, top, bottom], top and bottom per 1000 of the picture's height.
    # Anything that doesn't sit inside the whole question's pictures is cut on its own.
    per_pdf = {}      # src -> {key: (n, cut)}
    offsets = {}
    def add(src, c):
        d = per_pdf.setdefault(src, {}); k = key(c)
        if k not in d: d[k] = (len(d), c)
        return d[k][0]
    def inside(c, wholes):
        for w in wholes:
            if w["pn"] == c["pn"] and w["t"] <= c["t"] + 1.5 and w["b"] >= c["b"] - 1.5 and abs(w["x0"] - c["x0"]) < 2 and abs(w["x1"] - c["x1"]) < 2:
                return w
        return None
    links = {}        # (bank, item id) -> {field: [(src, cut, whole cut or None)]}
    for b, plan in plans.items():
        pdfs = banks[b].get("pdfs", {})
        items = {it["id"]: it for it in banks[b]["items"]}
        for iid, rec in plan["items"].items():
            m = pdfs.get(rec["src"], {})
            offsets.setdefault(rec["src"], (m.get("cx", 0), m.get("cy", 0)))
            if rec.get("ms"): offsets.setdefault(rec["ms"], (0, 0))
            for c in rec.get("q") or []: add(rec["src"], c)
            for c in rec.get("a") or []:
                if not items[iid].get("part"): add(rec["ms"], c)
    # what each piece is: its own picture, or a crop of a whole one
    def place(src, c, wholes):
        w = inside(c, wholes or [])
        if w is not None and key(w) in per_pdf.get(src, {}): return (src, c, w)
        add(src, c); return (src, c, None)
    for b, plan in plans.items():
        items = {it["id"]: it for it in banks[b]["items"]}
        for iid, rec in plan["items"].items():
            it = items[iid]; L = links[(b, iid)] = {}
            if not it.get("part"):
                wq, wa = rec.get("q") or [], rec.get("a") or []
                # its opening lines and parts: where they lie in the whole question (the bank says), as crops of it
                m = banks[b].get("pdfs", {}).get(it["src"], {}); W = m.get("W", 595.22)
                x0, x1 = m.get("x0", W * 0.092) - 4, m.get("x1", W * 0.905) + 6
                def bands(segs):
                    by = {}
                    for pn, y0, y1 in segs or []:
                        o = by.setdefault(pn, [pn, y0, y1]); o[1] = min(o[1], y0); o[2] = max(o[2], y1)
                    return [{"pn": pn, "x0": x0, "x1": x1, "t": t - 3, "b": bb + 6, "covers": []} for pn, t, bb in sorted(by.values())]
                if it.get("parts"):
                    L["ps"] = [place(rec["src"], c, wq) for c in bands(it.get("stem"))]
                    for p in it["parts"]:
                        L["pp_q_" + p["l"]] = [place(rec["src"], c, wq) for c in bands(p.get("s"))]
                for l, p in (rec.get("parts") or {}).items():
                    L["pp_a_" + l] = [place(rec["ms"], c, wa) for c in p.get("a") or []]
            else:
                w = next((x for x in banks[b]["items"] if x["src"] == it["src"] and x["q"] == it["q"] and not x.get("part")), None)
                wa = (plan["items"].get(w["id"]) or {}).get("a") if w else None
                L["pa"] = [place(rec["ms"], c, wa) for c in rec.get("a") or []]
                # a part its whole question doesn't list: its own region, framed in the whole question's pictures
                if w and it["part"] not in [p["l"] for p in w.get("parts") or []]:
                    wq = (plan["items"].get(w["id"]) or {}).get("q") or []
                    m = banks[b].get("pdfs", {}).get(it["src"], {}); W = m.get("W", 595.22)
                    x0, x1 = m.get("x0", W * 0.092) - 4, m.get("x1", W * 0.905) + 6
                    by = {}
                    for pn, y0, y1 in it.get("segs") or []:
                        o = by.setdefault(pn, [pn, y0, y1]); o[1] = min(o[1], y0); o[2] = max(o[2], y1)
                    L["pq"] = [place(it["src"], {"pn": pn, "x0": x0, "x1": x1, "t": t - 3, "b": bb + 6, "covers": []}, wq) for pn, t, bb in sorted(by.values())]
    jobs = [(src, offsets.get(src, (0, 0)), [c for _, c in sorted(d.values(), key=lambda x: x[0])]) for src, d in per_pdf.items()]
    # a paper whose cuts, and the paper itself, are unchanged since it was last cut keeps its pack
    MAN = os.path.join(ROOT, "tools", "qimg", "manifest.json")
    man = json.load(open(MAN)) if os.path.exists(MAN) else {}
    def sig(job):
        src, off, cuts = job
        h = hashlib.sha1(json.dumps([off, [key(c) for c in cuts]]).encode())
        h.update(str(os.path.getsize(ROOT + src)).encode()); h.update(str(int(os.path.getmtime(ROOT + src))).encode())
        return h.hexdigest()[:16]
    sizes, total, versions, todo = {}, 0, {}, []
    for job in jobs:
        src = job[0]; m = man.get(src)
        pk = os.path.join(ROOT, "qimg", src[len("/files/"):-len(".pdf")] + ".pk")
        if m and m["sig"] == sig(job) and os.path.exists(pk): sizes[src] = [tuple(d) for d in m["dims"]]; versions[src] = m["ver"]
        else: todo.append(job)
    print(len(jobs), "papers and mark schemes,", sum(len(j[2]) for j in jobs), "pictures;", len(todo), "papers to cut", flush=True)
    with ProcessPoolExecutor(max_workers=os.cpu_count() or 2) as ex:
        for k, (job, res) in enumerate(zip(todo, ex.map(cut_pdf, todo, chunksize=2))):
            src = job[0]; pack, dims, nbytes, ver = res; sizes[src] = dims; total += nbytes; versions[src] = ver
            man[src] = {"sig": sig(job), "ver": ver, "dims": dims}
            if k % 25 == 0:
                print(f"  {k}/{len(todo)} cut, {total/1e6:.0f} MB so far", flush=True)
                json.dump(man, open(MAN, "w"))
    json.dump(man, open(MAN, "w"))
    print(f"packs written: {total/1e6:.0f} MB", flush=True)
    # each item's pictures
    def ref(src, cuts):
        d = per_pdf.get(src, {}); out = []
        for c in cuts:
            n = d[key(c)][0]; w, h = sizes[src][n]
            out.append([n, round(1000 * h / w)])
        return out
    def ref2(pieces):
        out = []
        for src, c, w in pieces:
            if w is None: out += ref(src, [c]); continue
            n = per_pdf[src][key(w)][0]; pw, ph = sizes[src][n]
            span = max(1e-6, w["b"] - w["t"])
            top = max(0, min(1000, round(1000 * (c["t"] - w["t"]) / span))); bot = max(top + 1, min(1000, round(1000 * (c["b"] - w["t"]) / span)))
            out.append([n, round(1000 * ph / pw), top, bot])
        return out
    for b, plan in plans.items():
        data = banks[b]
        for it in data["items"]:
            rec = plan["items"].get(it["id"])
            for f in ("pq", "pa", "ps", "pp"): it.pop(f, None)
            if not rec: continue
            L = links.get((b, it["id"]), {})
            if not it.get("part"):
                if rec.get("q"): it["pq"] = ref(rec["src"], rec["q"])
                if rec.get("a"): it["pa"] = ref(rec["ms"], rec["a"])
                if it.get("parts"):
                    it["ps"] = ref2(L.get("ps", []))
                    it["pp"] = {}
                    for l in [p["l"] for p in it["parts"]]:
                        e = {k2: v2 for k2, v2 in (("q", ref2(L.get("pp_q_" + l, []))), ("a", ref2(L.get("pp_a_" + l, [])))) if v2}
                        if e: it["pp"][l] = e
            else:
                if L.get("pa"): it["pa"] = ref2(L["pa"])
                if L.get("pq"): it["pq"] = ref2(L["pq"])
        # each pack's version, so a browser keeps a picture until its paper is cut again
        data["packs"] = {src: versions[src] for src in sorted({x for it in data["items"] for x in (it["src"], it.get("ms")) if x in versions})}
        json.dump(data, open(os.path.join(ROOT, "assets", "qbank", b + ".json"), "w"), separators=(",", ":"))
    print("question banks updated:", ", ".join(plans))


if __name__ == "__main__":
    main(sys.argv[1])
