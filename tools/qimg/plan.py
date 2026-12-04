"""The cutting plan for tools/qimg/cut.py: every question's slices and what to cover in each, worked out by the
site's own code (app.js qbCutPlan, the worksheet builder's rules) in a browser signed in as the teacher.

    node --no-warnings tools/dev/server.mjs 8790 &          # the local test server (teacher@test.local)
    python3 tools/qimg/plan.py OUT_DIR [bank ...]            # writes OUT_DIR/plan-<bank>.json (all banks if none named)
    python3 tools/qimg/cut.py OUT_DIR                        # cuts what changed and updates the banks
    node tools/seo/build.js

Needs Playwright (pip install playwright; playwright install chromium). A bank already planned in OUT_DIR is skipped.
"""
import asyncio, json, os, sys, time
from playwright.async_api import async_playwright

B = os.environ.get("SITE", "http://localhost:8790")
ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "assets", "qbank")


async def main(out_dir, banks):
    os.makedirs(out_dir, exist_ok=True)
    async with async_playwright() as p:
        br = await p.chromium.launch(); pg = await (await br.new_context(viewport={"width": 1200, "height": 900})).new_page()
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(B + "/sign-in"); await pg.wait_for_timeout(600)
        await pg.evaluate("() => fetch('/api/auth/dev', {method:'POST', headers:{'content-type':'application/json'}, body: JSON.stringify({email:'teacher@test.local'})})")
        for f in sorted(os.listdir(ROOT)):
            bank = f[:-5]; out = os.path.join(out_dir, f"plan-{bank}.json")
            if (banks and bank not in banks) or os.path.exists(out): continue
            t = time.time()
            await pg.goto(B + "/"); await pg.wait_for_timeout(1500)   # a fresh page per bank: memory starts clean
            res = await pg.evaluate("s => window.GSHCut.plan(s)", f"/assets/qbank/{f}")
            json.dump(res, open(out, "w"))
            print(bank, len(res["items"]), "items, %.0fs" % (time.time() - t), "errors:", errs[-2:], flush=True)
        await br.close()

if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2:]))
