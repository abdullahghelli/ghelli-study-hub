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


@lru_cache(maxsize=256)
def page_lines(src, pn):
    """a page's text lines, top to bottom: (top, bottom, left, right, text) in points from its top left"""
    pdf = os.path.join(ROOT, src.lstrip("/"))
    x = subprocess.run(["pdftotext", "-f", str(pn), "-l", str(pn), "-bbox-layout", pdf, "-"], capture_output=True, text=True).stdout
    out = []
    for m in re.finditer(r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</line>', x, re.S):
        words = re.findall(r"<word[^>]*>(.*?)</word>", m.group(5))
        out.append((float(m.group(2)), float(m.group(4)), float(m.group(1)), float(m.group(3)), html.unescape(" ".join(words)).strip()))
    return sorted(out)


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
