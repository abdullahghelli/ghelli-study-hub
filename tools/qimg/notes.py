"""Examiners' notes for each part of a question, from its mark scheme.

Many mark schemes put notes after a question's answer table: a "Notes" heading, then a subheading per part
("(a)", "(b)(i)", "(ii)" ...) with that part's notes under it. part_notes() finds them inside a question's answer
region, so a part's answer can be its own rows of the table followed by its own notes.
"""
import html, os, re, subprocess
from functools import lru_cache

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HEAD = re.compile(r"^(notes?|guidance|examiner'?s? notes?|general notes?)\s*:?\s*$", re.I)
SUB = re.compile(r"^\(([a-z])\)\s*(\((?:i|ii|iii|iv|v|vi|vii|viii|ix|x)\))?\s*:?\s*$|^\(((?:i|ii|iii|iv|v|vi|vii|viii|ix|x))\)\s*:?\s*$")


@lru_cache(maxsize=512)
def _page(src, pn):
    pdf = os.path.join(ROOT, src.lstrip("/"))
    x = subprocess.run(["pdftotext", "-f", str(pn), "-l", str(pn), "-bbox-layout", pdf, "-"], capture_output=True, text=True).stdout
    m = re.search(r'<page width="([\d.]+)" height="([\d.]+)"', x)
    size = (float(m.group(1)), float(m.group(2))) if m else (595.0, 842.0)
    out = []
    for m in re.finditer(r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</line>', x, re.S):
        words = re.findall(r"<word[^>]*>(.*?)</word>", m.group(5))
        out.append((float(m.group(2)), float(m.group(4)), float(m.group(1)), float(m.group(3)), html.unescape(" ".join(words)).strip()))
    return size, sorted(out)


def page_lines(src, pn):
    """a page's text lines, top to bottom: (top, bottom, left, right, text) in points from its top left"""
    return _page(src, pn)[1]


def part_notes(src, region, letters):
    """region: the question's answer cuts [{pn, t, b, x0, x1}], in order. letters: its parts' letters.
    Returns (start, notes): start = (index of the region piece, y) where the notes begin (the table above it is the
    parts' rows), and notes = {letter: [(index, top, bottom)]}, each part's notes as bands of the region's pieces.
    None when the question has no notes laid out this way."""
    found = None; subs = []
    for k, c in enumerate(region):
        left = c["x0"] + 0.22 * (c["x1"] - c["x0"])
        for t, b, x0, x1, s in page_lines(src, c["pn"]):
            if t < c["t"] - 1 or b > c["b"] + 1 or x0 > left: continue
            if found is None:
                if HEAD.match(s): found = (k, t)
                continue
            m = SUB.match(s)
            if m: subs.append((k, t, m.group(1), m.group(3)))
    if found is None or not subs: return None
    notes = {}; cur = None; marks = []
    for k, t, l, roman in subs:
        # "(i)", "(v)", "(x)" alone are roman numerals, unless the question has that part straight after the one before
        if l in ("i", "v", "x") and not roman and not (l in letters and cur == chr(ord(l) - 1)): l, roman = None, l
        if l:
            cur = l if l in letters else None
            marks.append((k, t, cur))
        elif cur is None and roman:
            marks.append((k, t, None))
    if not any(m[2] for m in marks): return None
    end = (len(region) - 1, region[-1]["b"])
    for i, (k, t, l) in enumerate(marks):
        if not l: continue
        nk, nt = (marks[i + 1][0], marks[i + 1][1]) if i + 1 < len(marks) else (end[0], end[1] + 3)
        # the same letter again straight after (a subheading split by a page break): one block
        bands = []
        for j in range(k, nk + 1):
            top = t - 3 if j == k else region[j]["t"]
            bot = nt - 3 if j == nk else region[j]["b"]
            if bot - top > 6: bands.append((j, top, bot))
        notes.setdefault(l, []).extend(bands)
    return (found[0], found[1] - 3), notes


@lru_cache(maxsize=64)
def _rots(src):
    """each page's rotation (pdftotext gives lines as the page is seen, but the size before turning)"""
    pdf = os.path.join(ROOT, src.lstrip("/"))
    info = subprocess.run(["pdfinfo", "-f", "1", "-l", "9999", pdf], capture_output=True, text=True).stdout
    return {int(m.group(1)): int(m.group(2)) for m in re.finditer(r"Page\s+(\d+)\s+rot:\s+(\d+)", info)}


def page_size(src, pn):
    """the page's width and height as it is seen"""
    W, H = _page(src, pn)[0]
    return (H, W) if _rots(src).get(pn, 0) % 180 == 90 else (W, H)


def _norm(s):
    """a line's words with its numbers blanked, so "Page 4 of 20" matches "Page 5 of 20"; a page number alone: "<n>" """
    if re.fullmatch(r"\s*(page\s*)?\d+(\s*(of|/)\s*\d+)?\s*", s, re.I): return "<n>"
    return re.sub(r"[\d\s]+", "#", s.lower()).strip("#")


COLWORDS = {"question", "questions", "number", "answer", "answers", "marks", "mark", "scheme", "guidance", "additional",
            "aos", "ao", "working", "acceptable", "reject", "indicative", "content", "max", "part",
            "total", "qu", "q", "mark scheme"}


def colhead(s):
    """a line of a table's column headings ("Question  Answer  Marks", "Question Number  Scheme  Marks  AOs")"""
    w = re.findall(r"[a-z]+", s.lower())
    return len(w) >= 2 and all(x in COLWORDS for x in w) and any(x in ("answer", "answers", "scheme", "marks", "mark", "guidance") for x in w)


@lru_cache(maxsize=64)
def furniture(src):
    """a paper's running header and footer: text near the top or bottom of the page that repeats on most pages
    (e.g. "9701/22 Cambridge ... Mark Scheme", "Page 5 of 20", the copyright line). Returns {page: (header bottom,
    footer top)} in points; header bottom 0 / footer top = page height where there is none."""
    pdf = os.path.join(ROOT, src.lstrip("/"))
    info = subprocess.run(["pdfinfo", pdf], capture_output=True, text=True).stdout
    n = int(re.search(r"Pages:\s+(\d+)", info).group(1))
    pages = {}; seen = {}
    for pn in range(1, n + 1):
        W, H = page_size(src, pn); ls = page_lines(src, pn); pages[pn] = (H, ls)
        for t, b, x0, x1, s in ls:
            if t < 0.13 * H or b > 0.88 * H:
                k = ("t" if t < 0.13 * H else "b", _norm(s), round(t / 6))     # the same words at the same height
                if len(k[1]) >= 3: seen.setdefault(k, set()).add(pn)
    # a running header or footer: on many pages; positions a step apart (rounding) count together
    tot = {}
    for (z, w, y), v in seen.items(): tot.setdefault((z, w), {}).setdefault(y, set()).update(v)
    rep = set()
    for (z, w), ys in tot.items():
        for y in ys:
            pages_ = set().union(*(ys.get(y + d, set()) for d in (-1, 0, 1)))
            if len(pages_) >= max(2, 0.4 * n): rep.add((z, w, y))
    out = {}
    for pn, (H, ls) in pages.items():
        hb, ft = 0.0, H
        for t, b, x0, x1, s in ls:
            hit = lambda z: any((z, _norm(s), round(t / 6) + d) in rep for d in (-1, 0, 1))
            if t < 0.13 * H and hit("t"): hb = max(hb, b)
            if b > 0.88 * H and hit("b"): ft = min(ft, t)
        # the table's column headings, when they are the first thing under the header (one-word lines, maybe at a few
        # heights, as "Question / Number  Answer  Mark")
        words = lambda s: re.findall(r"[a-z]+", s.lower())
        head = []
        for t, b, x0, x1, s in ls:
            if b <= hb + 0.5: continue
            if t > 0.3 * H or not words(s) or not all(w in COLWORDS for w in words(s)): break
            head.append((t, b, s))
        if head and colhead(" ".join(s for _, _, s in head)): hb = max(hb, max(b for _, b, _ in head))
        out[pn] = (hb, ft)
    return out


def lost_lines(src, pn, t, b):
    """text lines a page piece [t, b] leaves out at its top and bottom that aren't the running header or footer"""
    hb, ft = furniture(src)[pn]
    up = [l for l in page_lines(src, pn) if hb + 0.5 < l[0] and l[1] <= t + 2 and l[1] > hb]
    dn = [l for l in page_lines(src, pn) if l[0] >= b - 2 and l[1] < ft - 0.5]
    return up, dn


def widen(src, cuts):
    """a question's (or part's) answer cuts, page by page: where one carries on from the page before (it starts at the
    planner's fixed 9% down) it starts instead just above the page's first line under the running header; where it
    carries on to the next page (it ends at 92% down) it ends just below the page's last line above the footer.
    Changes the cuts in place; returns how many moved."""
    moved = 0
    for k, c in enumerate(cuts):
        W, H = page_size(src, c["pn"])
        top = k > 0 and abs(c["t"] - 0.09 * H) < 2
        bot = k < len(cuts) - 1 and abs(c["b"] - 0.92 * H) < 2
        if not (top or bot): continue
        hb, ft = furniture(src)[c["pn"]]
        if hb >= c["b"] - 4 or ft <= c["t"] + 4: continue          # the piece lies within the header or footer: leave it
        up, dn = lost_lines(src, c["pn"], c["t"], c["b"])
        if top and up: c["t"] = max(hb + 1, min(l[0] for l in up) - 3); moved += 1
        elif top and hb > c["t"] + 1: c["t"] = hb + 1; moved += 1        # past a repeated header that runs lower
        if bot and dn: c["b"] = min(ft - 1, max(l[1] for l in dn) + 3); moved += 1
    return moved
