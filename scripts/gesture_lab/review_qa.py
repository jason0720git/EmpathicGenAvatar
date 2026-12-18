"""Local integration QA with Chrome. Run from repository root."""

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

out = Path("artifacts/gv06")
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome")
    page = b.new_page(viewport={"width": 1100, "height": 960})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto("http://localhost:4173/gv06/index.html")
    page.wait_for_timeout(500)
    print(page.title(), page.locator("nav").inner_text())
    rows = []
    for button in page.locator("nav button").all():
        button.click()
        page.locator("#play").click()
        page.wait_for_function(
            'document.querySelectorAll("video")[1].currentTime>1.8', timeout=5000
        )
        page.locator("#play").click()
        a, c = page.evaluate(
            'Array.from(document.querySelectorAll("video"),v=>[v.currentTime,v.videoWidth,v.duration,v.getVideoPlaybackQuality().droppedVideoFrames])'
        )
        assert abs(a[0] - c[0]) < 0.1 and a[1] == c[1] == 576
        rows.append([button.inner_text(), a, c])
        if len(rows) == 1:
            page.screenshot(path=str(out / "web.png"))
    print(rows, errors)
    assert not errors
    (out / "web.json").write_text(json.dumps(rows))
    b.close()
