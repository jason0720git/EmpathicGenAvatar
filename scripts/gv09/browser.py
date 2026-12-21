from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    page = b.new_page()
    page.goto("http://localhost:4173/gv09/index.html")
    for name, count in [("shift", 3), ("step", 4)]:
        page.click("#" + name)
        page.wait_for_function("document.querySelector('video').readyState>=2")
        assert page.locator("#labels span").count() == count
        assert page.eval_on_selector("video", "v=>v.videoWidth") == 432 * count
        page.click("#play")
        page.wait_for_function("document.querySelector('video').currentTime>.2")
        page.click("#zoom")
        page.select_option("select", ".5")
        page.eval_on_selector(
            "input", "el=>{el.value=85;el.dispatchEvent(new Event('input'))}"
        )
        page.click("#next")
        page.wait_for_function(
            "Math.abs(document.querySelector('video').currentTime-3.44)<.01"
        )
        page.click("#prev")
        page.wait_for_function(
            "Math.abs(document.querySelector('video').currentTime-3.4)<.01"
        )
        print(name, page.eval_on_selector("video", "v=>v.duration"))
        page.click("#zoom")
    b.close()
