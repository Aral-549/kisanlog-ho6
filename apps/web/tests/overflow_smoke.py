"""Phone-width overflow check: landing and chat view must not scroll sideways.

Run manually with the API up:  KISANLOG_URL=http://127.0.0.1:8011 python overflow_smoke.py
"""
import os
import sys

from playwright.sync_api import sync_playwright

URL = os.environ.get("KISANLOG_URL", "http://127.0.0.1:8011")
SCENARIO = (
    "Paddy, sowing date 1 November 2026, tillering stage, yellow leaves, "
    "affected area 2 acres, symptoms since 2 weeks."
)
SCROLL_W = "() => document.documentElement.scrollWidth"


def main() -> int:
    bad = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width in (390, 375, 360, 320):
            page = browser.new_context(
                viewport={"width": width, "height": 900}, service_workers="block"
            ).new_page()
            page.goto(URL)
            page.wait_for_timeout(800)
            if page.evaluate(SCROLL_W) > width:
                bad.append(f"landing {width}px: scrollWidth {page.evaluate(SCROLL_W)}")
            page.click("#btn-start-voice-log")
            if page.is_visible("#login"):  # sign-in sheet on current main: continue without a name
                page.click("#ks-try")
                page.wait_for_timeout(800)
            page.wait_for_function("()=>!document.querySelector('#send-text-btn').disabled")
            page.fill("#text-fallback-input", SCENARIO)
            page.click("#send-text-btn")
            page.wait_for_function("()=>document.querySelector('#report-count').textContent==='6'")
            page.wait_for_timeout(600)
            if page.evaluate(SCROLL_W) > width:
                bad.append(f"chat {width}px: scrollWidth {page.evaluate(SCROLL_W)}")
        browser.close()
    print("OVERFLOW FAIL: " + "; ".join(bad) if bad else "overflow ok (landing + chat at 390/375/360/320)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
