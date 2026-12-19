"""Apply the part-by-part spec mapping (parts_<code>.json) to a built maths bank (9MA0 or 8MA0).

parts_<code>.json maps each question part ("9ma0-p1-qp-jun2018-q2a") or whole question with no parts ("...-q1") to
  spec:  9MA0 spec points, prefixed P (pure), S (statistics) or M (mechanics), main point first
  needs: earlier parts whose text a student needs to see with this part
Both 8MA0 and 9MA0 use the 9MA0 numbering. The mapping was made from each part's question and mark scheme by two
independent taggers, with every disagreement settled against the specification.

In the bank:
  - a point from the question's own section (pure, statistics or mechanics) is written without its prefix ("7.3");
    one from another section keeps it ("P10.2" in a mechanics question)
  - a whole question lists every point its parts cover, and partSpec gives each part's points
  - it sits under the latest topic (in spec order) of its parts' main points; a part whose main point is in an
    earlier topic is also listed under that topic, shown with the question's opening lines and any earlier parts
    it needs (faded, labelled), as ctx
  - Statistics 2.5 and Mechanics 6.2 (not in the specification) are folded into 2.4 and 6.1

4MA1 (International GCSE, Higher) uses the specification's lettered outcomes ("F1.6G", "H2.7B": Foundation or
Higher statement, section 1.6 or 2.7, letter). The bank shows the section ("1.6"); topic is the first number.

8FM0 codes are <section>:<point> (cp:2.7, fs1:2.4); each section of spec_fm8.py is its own group.

Sub-outcomes: a part's "sub" in parts_<code>.json (P7.3b, cp:2.7a) is its main sub-outcome, named in subs_ma.json
(9MA0 and 8MA0 share one list) or subs_<code>.json. The bank keeps "sub" and "partSub" on its items and the names in
data.subs, keyed by the point with its section's prefix ("P7.3", "cp:2.7"); data.subPre gives each group's prefix.
4MA1 keeps its own form (subs keyed "1.6", no prefix).

Usage: python3 tools/qbank/apply_parts.py <9ma0|8ma0|4ma1|8fm0>
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
GROUP = {"P": "pure", "S": "stats", "M": "mech"}


def main(code):
    path = os.path.join(ROOT, "assets", "qbank", code + ".json")
    d = json.load(open(path))
    tags = json.load(open(os.path.join(HERE, f"parts_{code}.json")))
    if code in ("9701", "9ch0", "8ch0"):   # topics numbered 1, 2, …; spec points "5.1"
        return main_9701(d, tags, path, code)
    for g, pt in (("stats", "2.5"), ("mech", "6.2")):
        d["points"].get(g, {}).pop(pt, None)
    order = {t["id"]: k for k, t in enumerate(d["topics"])}
    topic_of = {(t["group"], t["num"]): t["id"] for t in d["topics"]}
    if code in ("8fm0", "9fm0", "yma01"):   # cp:2.7, p3:4.2: section or unit id, then the point
        return main_fm8(d, tags, path, code)
    ig = code == "4ma1"
    sub = {k: t["sub"] for k, t in tags.items() if t.get("sub")}
    if ig:  # F1.6G or F1.6Eb -> section 1.6, one group; each part's main sub-outcome kept as "sub" (subs_4ma1.json)
        for k, t in tags.items():
            sub[k] = t["spec"][0]
            t["spec"] = list(dict.fromkeys("I" + re.match(r"[FH](\d+\.\d+)", c).group(1) for c in t["spec"]))
        GROUP["I"] = "ig"
    tid = lambda c: topic_of.get((GROUP[c[0]], int(c[1:].split(".")[0])))
    wholes = [it for it in d["items"] if not it.get("part")]
    # part cards keep the answer pictures tools/qimg/cut.py gave them (a part card new to the bank has none yet)
    old_pa = {it["id"]: it["pa"] for it in d["items"] if it.get("part") and it.get("pa")}
    items, missing = [], []
    for w in wholes:
        labs = [p["l"] for p in w.get("parts") or []]
        keys = [w["id"] + l for l in labs] if labs else [w["id"]]
        if any(k not in tags for k in keys):
            missing.append(w["id"]); items.append(w); continue
        main = [tags[k]["spec"][0] for k in keys]
        grp = max(GROUP.values(), key=lambda g: sum(GROUP[c[0]] == g for c in main))
        own = lambda c: GROUP[c[0]] == grp
        show = lambda c: c[1:] if own(c) else c
        allc = []
        for k in keys:
            for c in tags[k]["spec"]:
                if c not in allc: allc.append(c)
        # placed by each part's main point (a supporting point, like the algebra in a proof, doesn't move it)
        top = max((tid(c) for c in main if own(c) and tid(c)), key=order.get, default=None) or \
            max((tid(c) for c in allc if own(c) and tid(c)), key=order.get)
        for k in ("partSpec", "partTopics", "checked"):
            w.pop(k, None)
        w.update(topic=top, spec=[show(c) for c in allc], checked=True)
        if labs:
            w["partSpec"] = {l: [show(c) for c in tags[w["id"] + l]["spec"]] for l in labs}
        for k in ("sub", "partSub"):
            w.pop(k, None)
        if sub:
            w["sub"] = list(dict.fromkeys(sub[k] for k in keys))
            if labs:
                w["partSub"] = {l: sub[w["id"] + l] for l in labs}
        items.append(w)
        # parts whose main point is in an earlier topic, listed there too
        segs = {p["l"]: p for p in w.get("parts") or []}
        for l in labs:
            t = tags[w["id"] + l]
            m = next((c for c in t["spec"] if own(c) and tid(c)), None)
            if not m or order[tid(m)] >= order[top]:
                continue
            p = segs[l]
            need = [n for n in t["needs"] if n in segs and n < l]
            ctx = [sg for n in need for sg in segs[n]["s"]]
            pi = {k: w[k] for k in ("series", "year", "paper", "ptype", "q", "src", "ms") if k in w}
            pi.update(id=w["id"] + l, part=l, topic=tid(m), spec=[show(c) for c in t["spec"]], marks=p.get("m"),
                      segs=(w.get("stem") or []) + ctx + p["s"], text=(w.get("text") or "")[:400], checked=True)
            if need:
                pi["ctx"] = dict(start=len(w.get("stem") or []), n=len(ctx), parts=need)
            mp = p.get("mp") or ([w["msPage"], w["msY"]] if "msPage" in w else None)
            if mp:
                pi.update(msPage=mp[0], msY=mp[1])
            if sub:
                pi["sub"] = [sub[w["id"] + l]]
            # its answer pictures: as cut before, else its own part of the whole question's answer, else the whole
            # question's answer (until tools/qimg/cut.py next cuts the bank)
            pa = old_pa.get(pi["id"]) or ((w.get("pp") or {}).get(l) or {}).get("a") or w.get("pa")
            if pa:
                pi["pa"] = pa
            items.append(pi)
    d["items"] = items
    if sub and ig:   # sub-outcome names by section: {"1.6": [["F1.6Ea", short name, statement], ...]}
        names = json.load(open(os.path.join(HERE, f"subs_{code}.json")))
        used = {c for it in items for c in it.get("sub") or []}
        subs = {}
        for c in sorted(used, key=lambda c: (tuple(int(x) for x in re.match(r"[FH](\d+)\.(\d+)", c).groups()), c[0] != "F", c)):
            subs.setdefault(re.match(r"[FH](\d+\.\d+)", c).group(1), []).append([c] + names[c])
        d["subs"] = subs
    elif sub:
        put_subs(d, items, json.load(open(os.path.join(HERE, "subs_ma.json"))), {v: k for k, v in GROUP.items() if k != "I"})
    json.dump(d, open(path, "w"), ensure_ascii=False, separators=(",", ":"))
    n_parts = sum(1 for it in items if it.get("part"))
    print(f"{code}: {len(items)} items ({len(items) - n_parts} questions, {n_parts} parts listed under earlier topics),"
          f" {sum(1 for it in items if it.get('ctx'))} with earlier parts shown; untagged: {missing}")


def main_fm8(d, tags, path, code="8fm0"):
    """8FM0, 9FM0 and YMA01: every section (unit) is its own group; codes are "<group>:<point>". Same placement as
    main(). 9FM0 parts that only use A level Maths have codes "A:S4.1"; they sit in their paper's own section.
    YMA01 (spec_ial.py): the groups are the units p1-p4, m1, s1; a paper's own unit comes from its code (wma13 -> p3)."""
    # papers with no published mark scheme yet (June 2024 Papers 21 to 28) stay out of the bank for now;
    # their tags are kept in parts_8fm0.json, so rebuilding brings them back once the mark schemes are out
    d["items"] = [it for it in d["items"] if it.get("ms")]
    # questions the build reads as one block though the paper splits them into (i)/(ii) or (a)/(b):
    # splits_<code>.json gives their opening lines and parts, found from the paper's part labels and mark scheme rows
    sp = os.path.join(HERE, f"splits_{code}.json")
    splits = json.load(open(sp)) if os.path.exists(sp) else {}
    for w in d["items"]:
        cut = splits.get(w["id"]) if not w.get("part") else None
        if cut and w.get("parts") and not cut.get("replace"):   # the build has found its parts since
            cut = None
        if cut:
            w["stem"], w["parts"] = cut["stem"], cut["parts"]
    S = __import__({"8fm0": "spec_fm8", "9fm0": "spec_fm", "yma01": "spec_ial"}[code])
    IAL = {"wma11": "p1", "wma12": "p2", "wma12r": "p2", "wma13": "p3", "wma14": "p4", "wme01": "m1", "wst01": "s1"}
    order = {t["id"]: k for k, t in enumerate(d["topics"])}
    topic_of = {(t["group"], t["num"]): t["id"] for t in d["topics"]}
    grp = lambda c: c.split(":")[0]
    tid = lambda c: topic_of.get((grp(c), int(c.split(":")[1].split(".")[0])))
    items, missing = [], []
    for w in [it for it in d["items"] if not it.get("part")]:
        labs = [p["l"] for p in w.get("parts") or []]
        keys = [w["id"] + l for l in labs] if labs else [w["id"]]
        if any(k not in tags for k in keys):
            missing.append(w["id"]); items.append(w); continue
        main = [tags[k]["spec"][0] for k in keys]
        g = IAL[w["ptype"]] if code == "yma01" else w["ptype"]   # the paper's own section (spec_fm8.PAPER_GROUP)
        own = lambda c: grp(c) == g
        show = lambda c: c.split(":")[1] if own(c) else c
        allc = []
        for k in keys:
            for c in tags[k]["spec"]:
                if c not in allc and grp(c) != "A": allc.append(c)   # A level codes stay in the tags only
        top = max((tid(c) for c in main if own(c) and tid(c)), key=order.get, default=None) or \
            max((tid(c) for c in allc if own(c) and tid(c)), key=order.get, default=None) or w["topic"]
        for k in ("partSpec", "partTopics", "checked"):
            w.pop(k, None)
        w.update(topic=top, spec=[show(c) for c in allc], checked=True)
        if labs:
            w["partSpec"] = {l: [show(c) for c in tags[w["id"] + l]["spec"] if grp(c) != "A"] for l in labs}
        for k in ("sub", "partSub"):
            w.pop(k, None)
        if all(tags[k].get("sub") for k in keys):
            w["sub"] = list(dict.fromkeys(tags[k]["sub"] for k in keys))
            if labs:
                w["partSub"] = {l: tags[w["id"] + l]["sub"] for l in labs}
        items.append(w)
        segs = {p["l"]: p for p in w.get("parts") or []}
        for l in labs:
            t = tags[w["id"] + l]
            m = next((c for c in t["spec"] if own(c) and tid(c)), None)
            if not m or order[tid(m)] >= order[top]:
                continue
            p = segs[l]
            need = [n for n in t["needs"] if n in segs and n < l]
            ctx = [sg for n in need for sg in segs[n]["s"]]
            pi = {k: w[k] for k in ("series", "year", "paper", "ptype", "q", "src", "ms") if k in w}
            pi.update(id=w["id"] + l, part=l, topic=tid(m), spec=[show(c) for c in t["spec"] if grp(c) != "A"], marks=p.get("m"),
                      segs=(w.get("stem") or []) + ctx + p["s"], text=(w.get("text") or "")[:400], checked=True)
            if need:
                pi["ctx"] = dict(start=len(w.get("stem") or []), n=len(ctx), parts=need)
            mp = p.get("mp") or ([w["msPage"], w["msY"]] if "msPage" in w else None)
            if mp:
                pi.update(msPage=mp[0], msY=mp[1])
            if t.get("sub"):
                pi["sub"] = [t["sub"]]
            # answer pictures until tools/qimg/cut.py next cuts the bank: its own part of the whole question's answer
            pa = ((w.get("pp") or {}).get(l) or {}).get("a") or w.get("pa")
            if pa:
                pi["pa"] = pa
            items.append(pi)
    d["items"] = items
    put_subs(d, items, json.load(open(os.path.join(HERE, f"subs_{code}.json"))), {g: g + ":" for g, _ in S.GROUPS})
    # the points list: every point some question uses, with its name
    used = {}
    for it in items:
        g0 = next(t["group"] for t in d["topics"] if t["id"] == it["topic"])
        for c in it["spec"]:
            g, k = (c.split(":") if ":" in c else (g0, c))
            used.setdefault(g, set()).add(k)
    d["points"] = {g: {k: n for k, n in S.NAMES[g].items() if k in used.get(g, ())} for g, _ in S.GROUPS}
    json.dump(d, open(path, "w"), ensure_ascii=False, separators=(",", ":"))
    n_parts = sum(1 for it in items if it.get("part"))
    print(f"{code}: {len(items)} items ({len(items) - n_parts} questions, {n_parts} parts listed under earlier topics),"
          f" {sum(1 for it in items if it.get('ctx'))} with earlier parts shown; untagged: {missing}")


def main_9701(d, tags, path, code="9701"):
    """CAIE 9701 Chemistry, from the part-by-part mapping in the 9701 LO Mapping sheet (parts_9701.json, made from its
    "AS P1 & P2 Parts" and "P4 Parts" tabs). Spec points are the syllabus subtopics ("5.1"); each part's sub-outcome is
    its main learning outcome ("5.1.3a"), named from lo_names_9701.json. A question goes under the latest topic among its
    parts' main points; a part whose main point is in an earlier topic also gets its own card there.
    Edexcel Chemistry (9CH0, 8CH0) goes the same way from parts_<code>.json, without sub-outcomes: its spec points are
    already single learning outcomes ("13.15 Total entropy change")."""
    sp = os.path.join(HERE, f"splits_{code}.json")
    splits = json.load(open(sp)) if os.path.exists(sp) else {}
    for w in d["items"]:
        cut = splits.get(w["id"]) if not w.get("part") and not w.get("parts") else None
        if cut:
            w["stem"], w["parts"] = cut["stem"], cut["parts"]
    order = {t["id"]: k for k, t in enumerate(d["topics"])}
    topic_of = {t["num"]: t["id"] for t in d["topics"]}
    tid = lambda c: topic_of.get(int(c.split(".")[0]))
    items, missing = [], []
    for w in [it for it in d["items"] if not it.get("part")]:
        labs = [p["l"] for p in w.get("parts") or []]
        keys = [w["id"] + l for l in labs] if labs else [w["id"]]
        if any(k not in tags for k in keys):
            missing.append(w["id"]); items.append(w); continue
        main = [tags[k]["spec"][0] for k in keys]
        allc = list(dict.fromkeys(c for k in keys for c in tags[k]["spec"]))
        # a Paper 4 question stays with the A Level topics (the sheet files every Paper 4 part in an A Level folder),
        # even where a part only uses AS content
        a2 = lambda c: code != "9701" or w["ptype"] != "p4" or int(c.split(".")[0]) >= 23
        top = max((tid(c) for c in main if tid(c) and a2(c)), key=order.get, default=None) or \
            max((tid(c) for c in allc if tid(c) and a2(c)), key=order.get, default=None) or w["topic"]
        for k in ("partSpec", "partTopics", "checked", "sub", "partSub"):
            w.pop(k, None)
        w.update(topic=top, spec=allc, checked=True)
        if all(tags[k].get("sub") for k in keys):
            w["sub"] = list(dict.fromkeys(tags[k]["sub"] for k in keys))
        if labs:
            w["partSpec"] = {l: tags[w["id"] + l]["spec"] for l in labs}
            if all(tags[w["id"] + l].get("sub") for l in labs):
                w["partSub"] = {l: tags[w["id"] + l]["sub"] for l in labs}
        items.append(w)
        segs = {p["l"]: p for p in w.get("parts") or []}
        for l in labs:
            t = tags[w["id"] + l]
            m = tid(t["spec"][0])
            if not m or not a2(t["spec"][0]) or order[m] >= order[top]:
                continue
            p = segs[l]
            pi = {k: w[k] for k in ("series", "year", "paper", "ptype", "q", "src", "ms") if k in w}
            pi.update(id=w["id"] + l, part=l, topic=m, spec=t["spec"], marks=p.get("m"),
                      segs=(w.get("stem") or []) + p["s"], text=(w.get("text") or "")[:400], checked=True)
            if t.get("sub"):
                pi["sub"] = [t["sub"]]
            mp = p.get("mp") or ([w["msPage"], w["msY"]] if "msPage" in w else None)
            if mp:
                pi.update(msPage=mp[0], msY=mp[1])
            pa = ((w.get("pp") or {}).get(l) or {}).get("a") or w.get("pa")
            if pa:
                pi["pa"] = pa
            items.append(pi)
    d["items"] = items
    if code == "9701":
        names = json.load(open(os.path.join(HERE, "lo_names_9701.json")))
        put_subs(d, items, names, {g: "" for g, _ in d["groups"]})
    json.dump(d, open(path, "w"), ensure_ascii=False, separators=(",", ":"))
    n_parts = sum(1 for it in items if it.get("part"))
    print(f"{code}: {len(items)} items ({len(items) - n_parts} questions, {n_parts} parts listed under earlier topics); untagged: {missing}")


def put_subs(d, items, names, pre):
    """data.subs: the sub-outcomes some item uses, by point with its prefix ({"P7.3": [["P7.3b", short, statement]]});
    data.subPre: each group's prefix ({"pure": "P"} or {"cp": "cp:"})."""
    used = {c for it in items for c in it.get("sub") or []}
    point = lambda c: re.match(r"^(.*?\d+\.\d+)", c).group(1)
    nat = lambda c: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", c)]
    subs = {}
    for c in sorted(used, key=nat):
        subs.setdefault(point(c), []).append([c] + names[c])
    d["subs"] = subs
    d["subPre"] = pre


if __name__ == "__main__":
    main(sys.argv[1])
