"""Check every question picture and crop (tools/qimg) for problems, so they can be looked at.

    python3 tools/qimg/scan.py OUT.json

Flags, per question-bank item and piece:
    cut-top / cut-bottom  the piece's edge runs through a line of text (ink on the edge row and the rows on both sides)
    blank                 almost no ink at all
    overlap               two crops shown one after the other on a card overlap (the same lines twice)
"""
import glob, io, json, os, struct, sys
from collections import defaultdict
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_packs = {}


def pic(src, n):
    pk = os.path.join(ROOT, "qimg", src[len("/files/"):-len(".pdf")] + ".pk")
    if pk not in _packs:
        if len(_packs) > 40: _packs.clear()
        _packs[pk] = open(pk, "rb").read()
    b = _packs[pk]
    off, ln, w, h = struct.unpack_from("<IIHH", b, 8 + 12 * n)
    return np.asarray(Image.open(io.BytesIO(b[off:off + ln])).convert("L"))


def edge_cut(a, y, crop):
    """the piece's edge at row y runs through a line of text. Vertical lines (table borders, margins) are left out:
    columns inked in most rows near the edge. Text is ink in five rows in a row across the edge (a horizontal rule is
    thinner); at a picture's own top or bottom (no rows beyond it), ink in the five rows next to the edge."""
    H, W = a.shape; m = max(2, int(W * 0.03))
    lo, hi = max(0, y - 20), min(H, y + 20)
    win = a[lo:hi, m:W - m] < 190
    if win.size == 0: return False
    vertical = win.mean(0) > 0.6
    rows = (win[:, ~vertical]).sum(1)          # ink per row, vertical lines left out
    yy = y - lo
    span = range(yy - 2, yy + 3) if crop else (range(yy, yy + 5) if yy < 5 else range(yy - 4, yy + 1))
    if any(i < 0 or i >= len(rows) for i in span): return False
    # an edge on a table's ruled line cuts no text (a rule is ink across most of the width in few long strokes)
    full = a[lo:hi] < 190; Wf = full.shape[1]
    rule = (full.mean(1) > 0.5) & ((full[:, 1:] != full[:, :-1]).sum(1) < max(12, 0.02 * Wf))
    if any(rule[i] for i in span): return False
    return all(rows[i] >= 3 for i in span)


def check(src, ref):
    n, h, *crop = ref
    a = pic(src, n); H = a.shape[0]
    w = a.shape[1]; mm = max(2, int(w * 0.03)); rows = (a[:, mm:w - mm] < 190).sum(1)
    y0, y1 = (0, H) if not crop else (int(round(H * crop[0] / 1000)), int(round(H * crop[1] / 1000)))
    y0, y1 = max(0, min(H - 1, y0)), max(1, min(H, y1))
    part = rows[y0:y1]
    out = []
    if part.size == 0 or part.sum() < 15: out.append("blank")
    else:
        if edge_cut(a, y0, bool(crop) and y0 > 0): out.append("cut-top")
        if edge_cut(a, y1 - 1, bool(crop) and y1 < H): out.append("cut-bottom")
        # content running off a side: ink in the outermost columns on many rows
        sl = a[y0:y1]
        if sl.shape[0] > 20:
            for side, cols in (("cut-right", sl[:, -3:]), ("cut-left", sl[:, :3])):
                if ((cols < 190).any(1)).mean() > 0.04: out.append(side)
    return out


def main(out):
    flags = defaultdict(list); counts = defaultdict(int)
    for f in sorted(glob.glob(os.path.join(ROOT, "assets", "qbank", "*.json"))):
        bank = os.path.basename(f)[:-5]; d = json.load(open(f))
        whole = {(i["src"], i["q"]): i for i in d["items"] if not i.get("part")}
        for it in d["items"]:
            pieces = []
            if it.get("pq"): pieces += [("question", it["src"], r) for r in it["pq"]]
            if it.get("pa"): pieces += [("answer", it["ms"], r) for r in it["pa"]]
            if it.get("ps"): pieces += [("opening lines", it["src"], r) for r in it["ps"]]
            for l, v in (it.get("pp") or {}).items():
                pieces += [(f"part ({l})", it["src"], r) for r in v.get("q", [])] + [(f"part ({l}) answer", it.get("ms"), r) for r in v.get("a", [])]
            for kind, src, r in pieces:
                if not src: continue
                counts["pieces"] += 1
                for fl in check(src, r):
                    flags[fl].append({"bank": bank, "id": it["id"], "piece": kind, "src": src, "ref": r}); counts[fl] += 1
            # a part card as shown: opening lines, earlier parts, the part itself; consecutive crops of the same picture
            if it.get("part") and not it.get("pq"):
                w = whole.get((it["src"], it["q"]))
                if w and (w.get("pp") or {}).get(it["part"]):
                    seq = list(w.get("ps") or []) + [r for l in (it.get("ctx") or {}).get("parts", []) for r in (w["pp"].get(l) or {}).get("q", [])] + w["pp"][it["part"]].get("q", [])
                    for a_, b_ in zip(seq, seq[1:]):
                        if a_[0] == b_[0] and len(a_) == 4 and len(b_) == 4 and b_[2] < a_[3] - 2:
                            flags["overlap"].append({"bank": bank, "id": it["id"], "piece": "part card", "src": it["src"], "ref": [a_, b_]}); counts["overlap"] += 1
    json.dump(flags, open(out, "w"))
    print(dict(counts))
    by = defaultdict(lambda: defaultdict(int))
    for fl, xs in flags.items():
        for x in xs: by[x["bank"]][fl] += 1
    for b in sorted(by): print(" ", b, dict(by[b]))


if __name__ == "__main__":
    main(sys.argv[1])
