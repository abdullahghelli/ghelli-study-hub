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


def rule_rows(ink):
    """rows that are a table's ruled line: ink across at least half the width in few, long strokes (a line of text
    breaks up between letters)"""
    W = ink.shape[1]
    breaks = (ink[:, 1:] != ink[:, :-1]).sum(1)
    return (ink.mean(1) > 0.5) & (breaks < max(12, 0.02 * W))


INK = 190          # darker than this is text (grey print too: many papers print mark counts and answer lines in grey)
CUTVER = 10         # bump when the way pictures are cut changes: every paper is cut again


def snap_edges(g, t_px, b_px, S, trim=False):
    """a slice's top and bottom moved off text: where an edge runs through a line (ink on both sides of it), it moves
    outward past that line, to the blank gap or the table's ruled line beyond it (at most 22 pt). trim: blank space
    below the last ink is cut back to 8 pt (mark schemes; questions keep their working space).
    g: greyscale with covers applied; rows t_px..b_px is the slice."""
    ink = g < INK
    band = ink[max(0, t_px):max(t_px + 1, b_px)]
    vert = band.mean(0) > 0.6 if band.size else np.zeros(g.shape[1], bool)   # table borders, margins
    rows = ink[:, ~vert].sum(1); n = len(rows)
    rules = rule_rows(ink)
    blank = lambda y: 0 <= y < n and rows[y] <= 1
    rule = lambda y: 0 <= y < n and bool(rules[y])
    T, B = t_px, b_px
    if 0 < t_px < n and rows[t_px] > 1 and rows[t_px - 1] > 1 and not rule(t_px):
        y, lim = t_px - 1, max(0, t_px - int(22 * S))
        while y > lim and not rule(y) and not (blank(y) and blank(y - 1) and blank(y - 2)): y -= 1
        if y > lim: T = y
    if 0 < b_px < n and rows[b_px - 1] > 1 and rows[b_px] > 1 and not rule(b_px - 1):
        y, lim = b_px, min(n - 1, b_px + int(22 * S))
        while y < lim and not rule(y) and not (blank(y) and blank(y + 1) and blank(y + 2)): y += 1
        if y < lim: B = y + 1
    if trim and T == t_px and 0 <= t_px < n - 3 and all(rows[t_px + k] > 1 for k in range(3)) and not rule(t_px):
        # a mark scheme's slice that starts partway through a line it couldn't move above (most often the table's
        # "Question Number | Scheme | Marks" header row, cut in half): it starts at the ruled line below that line
        y, lim = t_px, min(n - 1, t_px + int(30 * S))
        while y < lim and not rule(y): y += 1
        if y < lim and y < B - int(10 * S): T = y
    if trim and B == b_px and 3 <= b_px <= n and all(rows[b_px - 1 - k] > 1 for k in range(3)) and not rule(b_px - 1):
        # the same at the bottom: a slice that ends partway through a line (most often the top of the next table's
        # header) ends at the ruled line above that line
        y, lim = b_px - 1, max(0, b_px - int(30 * S))
        while y > lim and not rule(y): y -= 1
        if y > lim and y > T + int(10 * S): B = y + 1
    if trim:
        inked = np.where(rows[T:B] > 1)[0]
        if len(inked): B = min(B, T + int(inked.max()) + 1 + int(8 * S))
    return T, B, int(rows[T:B].sum())


def frame_lines(pg):
    """long vertical lines down a page (a frame round the questions, the edges of "DO NOT WRITE IN THIS AREA" strips):
    their x positions in pixels"""
    g = np.asarray(pg.convert("L")); H, W = g.shape
    body = g[int(H * 0.15):int(H * 0.85)] < INK
    cols = np.where(body.mean(0) > 0.6)[0]
    out = []
    for x in cols:
        if out and x - out[-1][-1] <= 2: out[-1].append(int(x))
        else: out.append([int(x)])
    return [(r[0], r[-1]) for r in out]


def leave_blank_x(pg):
    """older IAL papers: a "Leave blank" column at the right of every page, behind a grey line down the page.
    Returns the line's x on the page (pixels), or None."""
    g = np.asarray(pg.convert("L")); H, W = g.shape
    body = g[int(H * 0.1):int(H * 0.9), int(W * 0.8):int(W * 0.97)]
    cand = np.where((body < 215).mean(0) > 0.8)[0]
    return int(W * 0.8) + int(cand.min()) if len(cand) else None


def cut_pdf(job):
    """job: (pdf path on the site, crop offsets, [cut, ...]) -> (pack path, [(w, h, top, bottom, empty)], bytes, version)"""
    src, (cx, cy), cuts, is_ms = job
    pdf = ROOT + src
    pack = os.path.join(ROOT, "qimg", src[len("/files/"):-len(".pdf")] + ".pk")
    pages = {}
    blobs, dims = [], []
    M = 16                      # points around a slice that its edges may move into
    with tempfile.TemporaryDirectory() as tmp:
        for c in cuts:
            pn = c["pn"]
            dpi = min(DPI, int(MAXW / max(1, c["x1"] - c["x0"]) * 72))
            S = dpi / 72
            if (pn, dpi) not in pages:
                if len(pages) > 12: pages.clear()
                out = os.path.join(tmp, f"p{pn}_{dpi}")
                subprocess.run(["pdftocairo", "-png", "-cropbox", "-r", str(dpi), "-f", str(pn), "-l", str(pn), "-singlefile", pdf, out], check=True, capture_output=True)
                pages[(pn, dpi)] = Image.open(out + ".png").convert("RGB")
            pg = pages[(pn, dpi)]
            if (pn, dpi, "lb") not in pages: pages[(pn, dpi, "lb")] = leave_blank_x(pg); pages[(pn, dpi, "fr")] = frame_lines(pg)
            lbx = pages[(pn, dpi, "lb")]
            X0, X1, T, B = c["x0"], c["x1"], c["t"], c["b"]
            # the page's own frame: where a long vertical line runs just outside (or just inside) the slice's sides, the
            # slice reaches to it (papers whose odd and even pages are framed differently, or print wider than the margins
            # the bank assumes); the line itself is whitened
            lines = [((a / S) + cx, (z / S) + cx) for a, z in pages[(pn, dpi, "fr")]]
            oX0, oX1 = X0, X1
            lefts = [z for a, z in lines if X0 - 40 <= z <= X0 + 15]
            rights = [a for a, z in lines if X1 - 15 <= a <= X1 + 60]
            if lefts: X0 = max(lefts) + 1.5
            if rights: X1 = min(rights) - 1.5
            if not lines and lbx is None:
                # no frame: where the slice's text touches a side, it reaches out to the first clear margin (at most 40 pt);
                # some papers print long lines past the margins the bank assumes
                gp = np.asarray(pg.convert("L"))
                ys, ye = max(0, int((T - cy) * S)), min(gp.shape[0], int((B - cy) * S))
                if ye - ys > 4:
                    col = lambda xpt: (gp[ys:ye, max(0, min(gp.shape[1] - 1, int((xpt - cx) * S)))] < INK).mean()
                    def reach(x, step):
                        clear = 0; k = 0
                        while k < 40 * S:
                            xp = x + step * k / S
                            if xp - cx < 0 or (xp - cx) * S >= gp.shape[1] - 1: break
                            clear = clear + 1 if col(xp) < 0.002 else 0
                            if clear >= 3 * S: return xp - step * (clear / S) + step * 1.5
                            k += 1
                        return x
                    if col(X1 - 1) > 0.01 or col(X1) > 0.01: X1 = max(X1, reach(X1, 1))
                    if col(X0 + 1) > 0.01 or col(X0) > 0.01: X0 = min(X0, reach(X0, -1))
            box = (max(0, int((X0 - cx) * S)), max(0, int((T - M - cy) * S)), min(pg.width, int(round((X1 - cx) * S))), min(pg.height, int(round((B + M - cy) * S))))
            im = pg.crop(box)
            if im.width < 2 or im.height < 2:
                im = Image.new("RGB", (max(2, im.width), max(2, im.height)), "white")
            t_px = max(0, int((T - cy) * S) - box[1]); b_px = min(im.height, max(t_px + 1, int(round((B - cy) * S)) - box[1]))
            # covers, as the builder draws them (clipped to the slice, 1 pt past its edges); a rule running the whole
            # slice is covered over the margins too, in case an edge moves
            for v in c["covers"]:
                v = dict(v)
                if v["x1"] >= oX1 - 2: v["x1"] = max(v["x1"], X1 + 1)      # a cover reaching the old side reaches the new one
                if v["x0"] <= oX0 + 2: v["x0"] = min(v["x0"], X0 - 1)
                a0, a1 = max(X0 - 1, v["x0"]), min(X1 + 1, v["x1"])
                b0, b1 = max(T - 1, v["y0"]), min(B + 1, v["y1"])
                if v["y0"] <= T + 1 and v["y1"] >= B - 1 and (a1 - a0) < 20: b0, b1 = T - M, B + M
                if a1 > a0 and b1 > b0:
                    im.paste((255, 255, 255), (int((a0 - cx) * S) - box[0], int((b0 - cy) * S) - box[1], int(round((a1 - cx) * S)) - box[0] + 1, int(round((b1 - cy) * S)) - box[1] + 1))
            if lbx is not None and lbx - 3 - box[0] < im.width:          # the Leave blank column: whitened
                im.paste((255, 255, 255), (max(0, lbx - 3 - box[0]), 0, im.width, im.height))
            g = np.asarray(im.convert("L")).copy()
            T2, B2, ink = snap_edges(g, t_px, b_px, S, trim=is_ms)
            out = im.crop((0, T2, im.width, B2))
            blobs.append((out.width, out.height, encode(out)))
            dims.append((out.width, out.height, round(T + (T2 - t_px) / S, 2), round(B + (B2 - b_px) / S, 2), ink < 15))
    os.makedirs(os.path.dirname(pack), exist_ok=True)
    head = b"GQP1" + struct.pack("<I", len(blobs))
    off = len(head) + 12 * len(blobs)
    index = b""
    for w, h, data in blobs:
        index += struct.pack("<IIHH", off, len(data), w, h); off += len(data)
    body = head + index + b"".join(d for _, _, d in blobs)
    with open(pack, "wb") as f:
        f.write(body)
    return pack, dims, off, hashlib.sha1(body).hexdigest()[:8]


_pics = {}
def vertical_runs(ink, L=20):
    """ink that is part of a vertical line (a run at least L pixels tall): table borders and column lines, which run
    through rows without being text"""
    H = ink.shape[0]; up = np.zeros(ink.shape, np.int32); dn = np.zeros(ink.shape, np.int32)
    for y in range(H):
        up[y] = (up[y - 1] + 1) * ink[y] if y else ink[y]
    for y in range(H - 1, -1, -1):
        dn[y] = (dn[y + 1] + 1) * ink[y] if y < H - 1 else ink[y]
    return (up + dn - 1) >= L


def pic_rows(src, n):
    """a picture's ink per row (table borders and other vertical lines left out), and its rule rows"""
    k = (src, n)
    if k not in _pics:
        if len(_pics) > 64: _pics.clear()
        pk = os.path.join(ROOT, "qimg", src[len("/files/"):-len(".pdf")] + ".pk")
        with open(pk, "rb") as f:
            head = f.read(8 + 12 * (n + 1)); off, ln, w, h = struct.unpack_from("<IIHH", head, 8 + 12 * n); f.seek(off); data = f.read(ln)
        g = np.asarray(Image.open(io.BytesIO(data)).convert("L"))
        ink = g < INK
        rows = (ink & ~vertical_runs(ink)).sum(1)
        _pics[k] = (rows, rule_rows(ink))
    return _pics[k]


STRAY = []


def _widen_job(j):
    """one bank's plan: every answer that carries over a page break keeps the lines near the page's top and foot"""
    from notes import widen, page_size
    b, plan = j; n = 0
    def follow(ms, cuts, whole):
        """a part's pieces keep to its whole answer's page edges, so they stay crops of its pictures: one that starts
        at the planner's page top (or ends at its page foot) takes the whole answer's edge on that page"""
        by = {c["pn"]: c for c in whole}
        for c in cuts:
            w = by.get(c["pn"])
            if not w: continue
            W, H = page_size(ms, c["pn"])
            if abs(c["t"] - 0.09 * H) < 2 or c["t"] < w["t"]: c["t"] = w["t"]
            if abs(c["b"] - 0.92 * H) < 2 or c["b"] > w["b"]: c["b"] = w["b"]
            if c["b"] - c["t"] < 2: c["b"] = c["t"] + 2
    wholes = {}
    for iid, rec in plan["items"].items():
        if rec.get("ms") and len(rec.get("a") or []) > 1:
            try: n += widen(rec["ms"], rec["a"])
            except Exception: pass
        wholes[(rec.get("src"), iid)] = rec
    for iid, rec in plan["items"].items():
        if not rec.get("ms"): continue
        for p in (rec.get("parts") or {}).values():
            if p.get("a"):
                try: follow(rec["ms"], p["a"], rec.get("a") or [])
                except Exception: pass
    # part cards: their whole question is the item without the trailing letter
    for iid, rec in plan["items"].items():
        if rec.get("ms") and iid[-1].isalpha() and rec.get("a"):
            w = plan["items"].get(iid.rstrip("abcdefghijklmnopqrstuvwxyz"))
            if w and w.get("a"):
                try: follow(rec["ms"], rec["a"], w["a"])
                except Exception: pass
    return b, plan, n


def _notes_job(j):
    from notes import part_notes
    b, iid, ms, wa, letters = j
    try: return (b, iid, part_notes(ms, wa, letters))
    except Exception: return (b, iid, None)


def with_notes(pieces, wa, start, extra, src, place):
    """a part's answer pieces (src, cut, whole) ending where the question's notes begin, then its own notes"""
    idx = {c["pn"]: k for k, c in enumerate(wa)}; sk, sy = start; out = []
    for src_, c, w in pieces:
        k = idx.get(c["pn"])
        if k is None or k < sk: out.append((src_, c, w)); continue
        if k > sk or c["t"] >= sy - 4: continue
        if c["b"] > sy:
            c = dict(c, b=sy)
            if w is None: out.append(place(src_, c, wa)); continue
        out.append((src_, c, w))
    for j, t, bt in extra:
        c = wa[j]; out.append(place(src, {"pn": c["pn"], "x0": c["x0"], "x1": c["x1"], "t": t, "b": bt, "covers": []}, wa))
    return out


def stray_mark(src, n, y0, y1):
    """a part's crop that starts beside the part above's mark count ("(3)" at the far right, level with this part's
    first line): the box to cover it, [x0, top, x1, bottom] per 1000 of the picture's width and height, else None.
    Only when the crop has a mark of its own further down (so the top one isn't its own) and the top one stands
    alone (clear space to its left), is short and narrow like a mark count."""
    k = (src, n, "g")
    if k not in _pics:
        pk = os.path.join(ROOT, "qimg", src[len("/files/"):-len(".pdf")] + ".pk")
        with open(pk, "rb") as f:
            head = f.read(8 + 12 * (n + 1)); off, ln, w, h = struct.unpack_from("<IIHH", head, 8 + 12 * n); f.seek(off); data = f.read(ln)
        _pics[k] = np.asarray(Image.open(io.BytesIO(data)).convert("L"))
    a = _pics[k]; H, W = a.shape; S = W / 540; ink = a[y0:y1] < INK
    if ink.shape[0] < 30 * S: return None
    def marks():
        r = ink[:, int(W * 0.85):W - 2].any(1); out = []; s = None
        for i, v in enumerate(list(r) + [False]):
            if v and s is None: s = i
            if not v and s is not None:
                cols = ink[s:i].any(0); xs = np.where(cols)[0]; right = xs[xs > W * 0.85]
                if len(right) and 5 * S <= i - s <= 14 * S:
                    x0 = int(right.min())
                    while True:
                        prev = xs[(xs < x0) & (xs >= x0 - 3 * S)]
                        if not len(prev): break
                        x0 = int(prev.min())
                    if x0 > W * 0.85 and 8 * S <= right.max() - x0 < 18 * S and not cols[max(0, int(x0 - 20 * S)):x0].any():
                        out.append((s, i, x0, int(right.max())))
                s = None
        return out
    m = marks()
    if len(m) < 2 or m[0][0] > 16 * S: return None
    s, e, x0, x1 = m[0]; pad = int(2 * S)
    return [round(1000 * max(0, x0 - pad) / W), round(1000 * max(0, y0 + s - pad) / H), round(1000 * min(W, x1 + pad) / W), round(1000 * min(H, y0 + e + pad) / H)]


def snap_row(rows, rule, y, reach):
    """a boundary moved to where it cuts no text: the nearest table rule within reach, else the nearest real gap
    (three blank rows); the same answer for both crops that meet there"""
    n = len(rows)
    if y <= 0 or y >= n: return max(0, min(n, y))
    for d in range(0, reach):
        for r in (y - d, y + d):
            if 0 <= r < n and rule[r]: return r
    gap = lambda r: all(0 <= k < n and rows[k] <= 1 for k in (r - 1, r, r + 1))
    if gap(y): return y
    # the bank's edge is the top of the next text, and tall maths (fractions, powers) rises above it: the gap above
    # is preferred unless the one below is much nearer
    far = int(reach * 24 / 14)
    up = next((d for d in range(1, far) if gap(y - d)), None)
    dn = next((d for d in range(1, far) if gap(y + d)), None)
    if up is not None and (dn is None or up <= 2 * dn + 3): return y - up
    if dn is not None and dn < reach: return y + dn
    if up is not None: return y - up
    return y


def main(plan_dir):
    plans = {os.path.basename(p)[5:-5]: json.load(open(p)) for p in sorted(glob.glob(os.path.join(plan_dir, "plan-*.json")))}
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    with ProcessPoolExecutor(max_workers=os.cpu_count() or 2) as ex:
        moved = 0
        for b, plan, n in ex.map(_widen_job, list(plans.items())): plans[b] = plan; moved += n
    print(moved, "answer page edges moved to the page's real first or last line", flush=True)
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
                # each region (opening lines, then each part) per page; where two regions meet, the crop stops at the
                # line between them; a margin (3 pt above, 6 below, as the builder) only reaches into a real gap, and
                # at most halfway across it, so no crop shows a sliver of its neighbour
                regions = [("stem", it.get("stem") or [])] + [(p["l"], p.get("s") or []) for p in it.get("parts") or []]
                flat = []
                for name, segs in regions:
                    by = {}
                    for pn, y0, y1 in segs:
                        o = by.setdefault(pn, [pn, y0, y1]); o[1] = min(o[1], y0); o[2] = max(o[2], y1)
                    flat += [(name, pn, t, bb) for pn, t, bb in by.values()]
                flat.sort(key=lambda r: (r[1], r[2]))
                crops = {}
                for k, (name, pn, t, bb) in enumerate(flat):
                    prev = flat[k - 1] if k and flat[k - 1][1] == pn else None
                    nxt = flat[k + 1] if k + 1 < len(flat) and flat[k + 1][1] == pn else None
                    top = t - 3 if not prev else max(t - 3, min(t, (prev[3] + t) / 2))
                    bot = bb + 6 if not nxt else min(bb + 6, max(bb, (bb + nxt[2]) / 2))
                    crops.setdefault(name, []).append({"pn": pn, "x0": x0, "x1": x1, "t": top, "b": bot, "covers": []})
                if it.get("parts"):
                    L["ps"] = [place(rec["src"], c, wq) for c in crops.get("stem", [])]
                    for p in it["parts"]:
                        L["pp_q_" + p["l"]] = [place(rec["src"], c, wq) for c in crops.get(p["l"], [])]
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
    # examiners' notes after a question's table (tools/qimg/notes.py): each part's answer is its rows, then its notes
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    nj = []
    for b, plan in plans.items():
        items = {it["id"]: it for it in banks[b]["items"]}
        for iid, rec in plan["items"].items():
            it = items[iid]
            if not it.get("part") and it.get("parts") and rec.get("a") and rec.get("ms"):
                nj.append((b, iid, rec["ms"], rec["a"], [p["l"] for p in it["parts"]]))
    with ProcessPoolExecutor(max_workers=os.cpu_count() or 2) as ex:
        found = [r for r in ex.map(_notes_job, nj, chunksize=8) if r[2]]
    nparts = 0
    for b, wid, (start, notes) in found:
        plan = plans[b]; rec = plan["items"][wid]; wa = rec["a"]; w = next(x for x in banks[b]["items"] if x["id"] == wid)
        L = links[(b, wid)]
        for l in [p["l"] for p in w["parts"]]:
            if ("pp_a_" + l) in L or notes.get(l):
                L["pp_a_" + l] = with_notes(L.get("pp_a_" + l, []), wa, start, notes.get(l, []), rec["ms"], place)
                nparts += bool(notes.get(l))
        for x in banks[b]["items"]:
            if x.get("part") and x["src"] == w["src"] and x["q"] == w["q"] and (b, x["id"]) in links and "pa" in links[(b, x["id"])]:
                Lx = links[(b, x["id"])]
                Lx["pa"] = with_notes(Lx["pa"], wa, start, notes.get(x["part"], []), rec["ms"], place)
    print(len(found), "questions with examiners' notes;", nparts, "parts given their own", flush=True)
    ms_srcs = {rec.get("ms") for plan in plans.values() for rec in plan["items"].values() if rec.get("ms")}
    jobs = [(src, offsets.get(src, (0, 0)), [c for _, c in sorted(d.values(), key=lambda x: x[0])], src in ms_srcs) for src, d in per_pdf.items()]
    # a paper whose cuts, and the paper itself, are unchanged since it was last cut keeps its pack
    MAN = os.path.join(ROOT, "tools", "qimg", "manifest.json")
    man = json.load(open(MAN)) if os.path.exists(MAN) else {}
    def sig(job):
        src, off, cuts, is_ms = job
        h = hashlib.sha1(json.dumps([CUTVER, off, [key(c) for c in cuts]]).encode())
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
            src = job[0]; pack, dims, nbytes, ver = res; sizes[src] = [tuple(d) for d in dims]; total += nbytes; versions[src] = ver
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
            n = d[key(c)][0]; w, h, t, b, empty = sizes[src][n]
            if not empty: out.append([n, round(1000 * h / w)])
        return out
    def ref2(pieces, cover=False):
        out = []
        for src, c, w in pieces:
            if w is None: out += ref(src, [c]); continue
            n = per_pdf[src][key(w)][0]; pw, ph, wt, wb, empty = sizes[src][n]
            if empty: continue
            rows, rule = pic_rows(src, n); H = len(rows); S = H / max(1e-6, wb - wt)
            y0 = snap_row(rows, rule, int(round((c["t"] - wt) * S)), int(14 * S))
            y1 = snap_row(rows, rule, int(round((c["b"] - wt) * S)), int(14 * S))
            y0, y1 = max(0, min(H, y0)), max(0, min(H, y1))
            if y1 - y0 < 4 or rows[y0:y1].sum() < 15: continue          # nothing there
            r = [n, round(1000 * ph / pw), round(1000 * y0 / H), round(1000 * y1 / H)]
            if cover and not out:
                box = stray_mark(src, n, y0, y1)
                if box: r.append([box]); STRAY.append((src, n, box))
            out.append(r)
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
                    for k3, l in enumerate([p["l"] for p in it["parts"]]):
                        e = {k2: v2 for k2, v2 in (("q", ref2(L.get("pp_q_" + l, []), cover=k3 > 0)), ("a", ref2(L.get("pp_a_" + l, [])))) if v2}
                        if e: it["pp"][l] = e
            else:
                if L.get("pa"): it["pa"] = ref2(L["pa"])
                if L.get("pq"): it["pq"] = ref2(L["pq"])
        # each pack's version, so a browser keeps a picture until its paper is cut again
        data["packs"] = {src: versions[src] for src in sorted({x for it in data["items"] for x in (it["src"], it.get("ms")) if x in versions})}
        json.dump(data, open(os.path.join(ROOT, "assets", "qbank", b + ".json"), "w"), separators=(",", ":"))
    print("question banks updated:", ", ".join(plans))
    print(len(STRAY), "parts start beside the part above's mark count: covered")


if __name__ == "__main__":
    main(sys.argv[1])
