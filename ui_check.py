"""Browser smoke test for the Next.js + shadcn/ui Founder Map (shared Playwright):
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
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    pg.on("console", lambda m: m.type == "error" and errs.append("console: " + m.text))
    pg.goto(URL)
    pg.wait_for_selector(".card", timeout=15000)
    pg.wait_for_timeout(2000)

    print("chips:", [pg.text_content(f"#k-{k}") for k in ("count", "rent", "eps")])
    pg.screenshot(path="01-cafe-founder.png")

    # Switch founder preset to Fitnessstudio
    pg.click('button:has-text("Fitness")')
    pg.wait_for_timeout(800)
    pg.screenshot(path="02-fitness-founder.png")

    # Switch back to Café and activate 542 Kieze layer
    pg.click('button:has-text("Café")')
    pg.wait_for_timeout(500)
    pg.click('[data-heat="kieze"]')
    pg.wait_for_timeout(1800)
    print("kieze legend:", (pg.text_content("#hlegend") or "").strip()[:110])
    pg.screenshot(path="03-kieze-542.png")

    # Hexbin €/m² mode
    pg.click('[data-heat="eps"]')
    pg.wait_for_timeout(900)
    pg.screenshot(path="04-heat-eps.png")
    pg.click('[data-heat="off"]')
    pg.wait_for_timeout(400)

    # Open Founder Inspector via second card
    pg.click("#list .card >> nth=1")
    pg.wait_for_timeout(1200)
    has_inspector = bool(pg.query_selector("text=Eignung für:"))
    print("founder inspector opened:", has_inspector)
    pg.screenshot(path="05-founder-inspector.png")

    # Market tab: works with and without data/insights/
    pg.click('[role="tab"]:has-text("Markt")')
    pg.wait_for_selector("text=/Erstmals gesehen am|Seit .* online/", timeout=8000)
    pg.wait_for_timeout(500)
    print("market tab:", (pg.text_content('[role="tabpanel"][data-state="active"]') or "")[:160])
    pg.screenshot(path="08-market.png")

    # Saved search: stored in this browser, shown as a chip
    pg.click('button:has-text("Suche speichern")')
    pg.wait_for_timeout(300)
    print("saved search:", pg.evaluate("JSON.parse(localStorage['gewerbe-map:searches']).map(s => s.name)"))

    # Star 2 listings and test Side-by-Side Compare Dialog
    pg.click('#list .card >> nth=0 >> button[aria-label="Auf die Merkliste"]')
    pg.click('#list .card >> nth=1 >> button[aria-label="Auf die Merkliste"]')
    pg.wait_for_timeout(400)
    pg.click('button:has-text("Vergleichen")')
    pg.wait_for_timeout(600)
    print("compare dialog opened:", bool(pg.query_selector("text=Standort-Vergleich für:")))
    pg.screenshot(path="06-compare-dialog.png")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)

    # Mobile viewport
    m = b.new_page(**p.devices["iPhone 13"])
    m.on("pageerror", lambda e: errs.append("mobile pageerror: " + str(e)))
    m.goto(URL)
    m.wait_for_selector(".card", timeout=15000)
    m.wait_for_timeout(1800)
    m.screenshot(path="07-mobile.png")

    print("errors:", [e for e in errs if "Failed to load resource" not in e][:10])
    b.close()
