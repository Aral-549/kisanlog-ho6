"""UI smoke check (not in pytest): start the API on :8011, then run this. Needs `pip install playwright`."""
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width":1280,"height":900})
    errs=[]
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("http://127.0.0.1:8011/?judge=1")
    pg.wait_for_timeout(800)
    pg.click("#btn-start-voice-log")
    if pg.is_visible("#login"):  # sign-in sheet on current main: continue without a name
        pg.click("#ks-try")
        pg.wait_for_timeout(800)
    pg.wait_for_timeout(800)
    pg.fill("#text-fallback-input","wheat, 80 acres, yellow leaves for 3 days")
    pg.keyboard.press("Enter")
    pg.wait_for_timeout(2500)
    print("shaky cards:", pg.locator("#fields-grid .field-card.shaky").count())
    print("fix btn:", pg.locator("#fields-grid [data-fix-field]").count())
    print("judge visible:", pg.is_visible("#judge-panel"))
    print(pg.inner_text("#judge-body")[:700])
    pg.click("#fields-grid [data-fix-field='area_affected']")
    pg.wait_for_timeout(2000)
    print("after fix click, last msgs:", pg.inner_text("#chat-messages")[-200:])
    print("errors:", errs)
    pg.screenshot(path="/tmp/ui.png")
    b.close()
