"""A question bank with each question's text (and "checked" flag) put back, for the tagging tools.

The site's banks (assets/qbank/<bank>.json) don't carry question text: the site never shows it, and it was over a
third of every bank. tools/seo/build.js moves it to tools/qbank/text/<bank>.json whenever a bank is rebuilt.

    from banktext import load_with_text
    data = load_with_text("9fm0")          # items now have "text" and "checked" again
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))


def load_with_text(bank):
    d = json.load(open(os.path.join(ROOT, "assets", "qbank", bank + ".json")))
    sp = os.path.join(HERE, "text", bank + ".json")
    side = json.load(open(sp)) if os.path.exists(sp) else {}
    for it in d.get("items", []):
        it.update(side.get(it["id"], {}))
    return d
