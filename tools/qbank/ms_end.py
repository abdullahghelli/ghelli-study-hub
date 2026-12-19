"""Where the paper's last question's mark scheme ends.

The answer picture of a paper's last question has no next question to stop at, so the site guessed two pages past
its last part's rows; long last questions (a levels-of-response table, an indicative-content list) run further.
For each last question this finds the "Total for Question n" line in the mark scheme and stores it as
msEnd = [page, y as a fraction of the page height] when it lies beyond that guess.
Usage: python3 tools/qbank/ms_end.py <bank> [<bank> …]"""
import json, os, re, subprocess, sys, html

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def lines(pdf, pn):
    out = subprocess.run(["pdftotext", "-f", str(pn), "-l", str(pn), "-bbox-layout", pdf, "-"], capture_output=True, text=True).stdout
    m = re.search(r'<page width="([\d.]+)" height="([\d.]+)"', out)
    if not m: return 1, []
    pw, ph = float(m.group(1)), float(m.group(2)); L = []
    info = subprocess.run(["pdfinfo", "-f", str(pn), "-l", str(pn), pdf], capture_output=True, text=True).stdout
    r = re.search(r"Page\s+%d rot:\s+(\d+)" % pn, info)
    if r and int(r.group(1)) % 180 == 90: ph = pw   # a landscape mark-scheme page: text is laid out in its turned frame
    for l in re.finditer(r'<line xMin="[\d.]+" yMin="([\d.]+)" xMax="[\d.]+" yMax="([\d.]+)">(.*?)</line>', out, re.S):
        L.append((float(l.group(1)), float(l.group(2)), html.unescape(" ".join(re.findall(r">([^<]*)</word>", l.group(3))))))
    return ph, L


def npages(pdf):
    out = subprocess.run(["pdfinfo", pdf], capture_output=True, text=True).stdout
    return int(re.search(r"Pages:\s+(\d+)", out).group(1))


def main(bank):
    path = os.path.join(ROOT, "assets", "qbank", bank + ".json")
    d = json.load(open(path))
    W = [i for i in d["items"] if not i.get("part") and i.get("ms") and i.get("msPage") and not i.get("mcq")]
    done = 0
    for i in W:
        i.pop("msEnd", None)
        if any(x["ms"] == i["ms"] and x["q"] > i["q"] for x in W): continue
        pdf = ROOT + i["ms"]
        if not os.path.exists(pdf): continue
        n = npages(pdf)
        last = max([0] + [p["mp"][0] + 1 for p in i.get("parts") or [] if p.get("mp")])
        guess = min(n, max(i["msPage"] + 2, last))
        hit = None
        for pn in range(i["msPage"], min(n, i["msPage"] + 8) + 1):
            ph, L = lines(pdf, pn)
            for y0, y1, t in L:
                if re.search(r"Total for Question\s*%d\b" % i["q"], t, re.I): hit = [pn, round((y1 + 4) / ph, 4)]
        if hit and hit[0] > guess:
            i["msEnd"] = hit; done += 1
    json.dump(d, open(path, "w"), separators=(",", ":"))
    print(f"{bank}: {done} last questions get msEnd")


if __name__ == "__main__":
    for b in sys.argv[1:]: main(b)
