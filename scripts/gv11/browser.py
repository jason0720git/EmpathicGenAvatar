"""Exercise switching time, lower body view and all 12 chapters in a fresh profile."""

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome")
    page = browser.new_page()
    page.goto("http://localhost:4173/gv11/index.html")
    page.wait_for_selector("#chapters button")
    assert page.locator("#chapters button").count() == 12
    for mode in ("final", "old", "raw", "fixed", "step", "final"):
        page.click(f'[data-key="{mode}"]')
        page.wait_for_function(
            "k=>{const v=document.querySelector('video');return v.currentSrc.endsWith(k+'.mp4')&&v.readyState>=2&&!v.seeking}",
            arg=mode,
        )
        length = page.eval_on_selector("video", "v=>v.duration")
        assert abs(length - (6.68 if mode == "step" else 52.96)) < 0.04
        page.click("#play")
        page.wait_for_function(
            "document.querySelector('video').currentTime>.15 && !document.querySelector('video').paused"
        )
        page.click("#play")
        page.click("#zoom")
        page.click("#next")
        page.click("#prev")
        page.click("#zoom")
        print(mode, length)
    for btn in page.locator("#chapters button").all():
        btn.click()
        page.wait_for_function("!document.querySelector('video').seeking")
        assert btn.get_attribute("aria-pressed") == "true"
    page.set_viewport_size({"width": 390, "height": 840})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    browser.close()
