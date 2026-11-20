"""Browser smoke test for the map (shared Playwright, see ~/PLAYWRIGHT.md):
    playwright python ui_check.py [URL]
Prints checks, writes screenshots to .shots/."""
import json
from playwright.sync_api import sync_playwright

import os, sys
URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8095/"
os.makedirs(".shots", exist_ok=True); os.chdir(".shots")
errs = []
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1400, "height": 900})
    pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    pg.on("console", lambda m: m.type == "error" and errs.append("console: " + m.text))
    pg.goto(URL); pg.wait_for_selector(".card"); pg.wait_for_timeout(2500)
    print("stats:", pg.text_content("#stats"))
    print("chips:", [pg.text_content(f"#k-{k}") for k in ("count", "rent", "eps", "new")])
    pg.screenshot(path="01-default.png")
    for mode in ("count", "eps", "score", "soft"):
        pg.click(f'[data-heat="{mode}"]'); pg.wait_for_timeout(1200)
        n = pg.evaluate("hexLayer.getLayers().length")
        legend = pg.text_content("#hlegend")
        print(f"heat={mode}: hexes={n} legend={legend[:110]!r}")
        if mode in ("eps",):
            # hover the centre of the densest hex -> tooltip
            c = pg.evaluate("""(() => { const ls = hexLayer.getLayers(); const l = ls.sort((a,b)=>0)[Math.floor(ls.length/2)];
                 const pt = map.latLngToContainerPoint(l.getBounds().getCenter()); const r = document.getElementById('map').getBoundingClientRect();
                 return [pt.x + r.left, pt.y + r.top]; })()""")
            pg.mouse.move(c[0], c[1]); pg.mouse.move(c[0]+2, c[1]+2); pg.wait_for_timeout(500)
            print("  tooltip:", (pg.text_content(".hex-tt") or "").strip()[:160])
            pg.screenshot(path="02-heat-eps.png")
        if mode == "soft": pg.screenshot(path="03-heat-soft.png")
    print("hash:", pg.evaluate("location.hash"))
    # zoom in: hexes rebuild smaller, POIs appear
    pg.click('[data-heat="count"]'); pg.evaluate("map.setView([52.5244, 13.4105], 14, {animate:false})"); pg.wait_for_timeout(1500)
    print("z14 hexes:", pg.evaluate("hexLayer.getLayers().length"), "poi pane:", pg.evaluate("map.getPane('poi').style.display || 'visible'"))
    pg.click('[data-heat="off"]')
    # popup via card
    pg.click("#list .card >> nth=0"); pg.wait_for_timeout(1500)
    print("popup:", bool(pg.query_selector(".leaflet-popup .popup")))
    pg.screenshot(path="04-popup.png")
    # coworking filter
    pg.click("#filters summary"); pg.check('[data-type="cowork"]'); pg.wait_for_timeout(500)
    print("with coworking:", pg.text_content("#k-count"))
    # dark
    d = b.new_page(viewport={"width": 1400, "height": 900}, color_scheme="dark")
    d.on("pageerror", lambda e: errs.append("dark pageerror: " + str(e)))
    d.goto(URL + "#heat=eps"); d.wait_for_selector(".card"); d.wait_for_timeout(3000)
    d.screenshot(path="05-dark-eps.png")
    # mobile
    m = b.new_page(**p.devices["iPhone 13"])
    m.on("pageerror", lambda e: errs.append("mobile pageerror: " + str(e)))
    m.goto(URL + "#heat=eps"); m.wait_for_selector(".card"); m.wait_for_timeout(3000)
    m.screenshot(path="06-mobile.png")
    print("errors:", [e for e in errs if "Failed to load resource" not in e][:10])
    b.close()
