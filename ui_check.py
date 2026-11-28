"""Browser smoke test for the Next.js + shadcn/ui map (shared Playwright, see ~/PLAYWRIGHT.md):
    playwright python ui_check.py [URL]
Prints checks, writes screenshots to .shots/."""
import os
import sys
from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8095/"
os.makedirs(".shots", exist_ok=True)
os.chdir(".shots")
errs = []

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1400, "height": 900})
    pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    pg.on("console", lambda m: m.type == "error" and errs.append("console: " + m.text))
    pg.goto(URL)
    pg.wait_for_selector(".card", timeout=15000)
    pg.wait_for_timeout(2000)

    print("chips:", [pg.text_content(f"#k-{k}") for k in ("count", "rent", "eps")])
    pg.screenshot(path="01-default.png")

    for mode in ("count", "eps", "cafe", "soft"):
        pg.click(f'[data-heat="{mode}"]')
        pg.wait_for_timeout(900)
        legend = (pg.text_content("#hlegend") or "").strip()
        print(f"heat={mode}: legend={legend[:100]!r}")
        if mode == "eps":
            pg.screenshot(path="02-heat-eps.png")
        if mode == "cafe":
            pg.screenshot(path="03-heat-cafe.png")

    pg.click('[data-heat="off"]')
    pg.wait_for_timeout(400)

    # Open inspector via first card
    pg.click("#list .card >> nth=0")
    pg.wait_for_timeout(1200)
    has_inspector = bool(pg.query_selector("text=Café-Mietentscheidung"))
    print("inspector opened:", has_inspector)
    pg.screenshot(path="04-inspector.png")

    # Switch to Planung tab inside inspector
    pg.click('button[role="tab"]:has-text("Planung")')
    pg.wait_for_timeout(400)
    print("planning tab visible:", bool(pg.query_selector("text=Planungslage")))

    # Open District Benchmarks dialog
    pg.click('button:has-text("Bezirks-Benchmarks")')
    pg.wait_for_timeout(500)
    print("benchmarks dialog:", bool(pg.query_selector("text=Berliner Ortsteil-Benchmarks")))
    pg.screenshot(path="05-benchmarks.png")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)

    # Dark mode screenshot
    pg.click('button[aria-label="Hell/Dunkel umschalten"]')
    pg.wait_for_timeout(800)
    pg.screenshot(path="06-dark.png")

    # Mobile viewport
    m = b.new_page(**p.devices["iPhone 13"])
    m.on("pageerror", lambda e: errs.append("mobile pageerror: " + str(e)))
    m.goto(URL)
    m.wait_for_selector(".card", timeout=15000)
    m.wait_for_timeout(2000)
    m.screenshot(path="07-mobile.png")

    print("errors:", [e for e in errs if "Failed to load resource" not in e][:10])
    b.close()
