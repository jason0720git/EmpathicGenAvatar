"""Temporary Chrome context. Never record scores in a real user profile."""

import sys

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome")
    page = browser.new_page()
    page.goto(
        sys.argv[1] if len(sys.argv) > 1 else "http://localhost:4173/gv08/index.html"
    )
    page.wait_for_selector("nav button")
    assert page.locator("nav button").count() == 6
    for button in page.locator("nav button").all():
        button.click()
        page.wait_for_function("document.querySelector('video').readyState>=2")
        elapsed = page.eval_on_selector(
            "video",
            "async v=>{let t=performance.now(); await v.play();return performance.now()-t}",
        )
        page.wait_for_function("document.querySelector('video').currentTime>0.15")
        assert abs(page.eval_on_selector("video", "v=>v.duration") - 6.68) < 0.05
        page.click(".choice button:first-child")
        page.click("#reveal")
        assert "⑧ 일상 + 문맥" in page.inner_text("#labels")
        print(button.inner_text(), round(elapsed, 1))
    assert "6 / 6" in page.inner_text("#status")
    browser.close()
