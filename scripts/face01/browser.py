"""Test the actual preview in a clean Chrome session and collect 1x playback samples."""

import base64
from pathlib import Path

from playwright.sync_api import sync_playwright

out = Path("artifacts/face01")
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    page = b.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto("http://localhost:4173/face01/index.html")
    page.wait_for_selector("#emotions button")
    assert page.locator("#emotions button").count() == 12
    for group in [0, 2, 1]:
        page.click(f'[data-set="{group}"]')
        for btn in page.locator("#emotions button").all():
            btn.click()
            page.wait_for_function(
                "document.querySelector('audio').duration>0 && document.querySelector('video').readyState>=1"
            )
            assert (
                abs(page.locator("video").first.evaluate("v=>v.duration") - 6.68) < 0.05
            )
    page.locator("#emotions button").nth(1).click()
    page.check("#plain")
    page.wait_for_function(
        "document.querySelector('video').currentSrc.endsWith('joy1_plain.mp4')"
    )
    page.uncheck("#plain")

    def capture(el, name):
        shots = el.evaluate(
            """async v=>{let c=document.createElement('canvas'),a=[];c.width=288;c.height=v.id?288:306;let ctx=c.getContext('2d');function draw(_,m){ctx.drawImage(v,0,0,c.width,c.height);a.push([m.mediaTime,c.toDataURL('image/jpeg',0.95).split(',')[1]]);if(!v.ended)v.requestVideoFrameCallback(draw)}v.requestVideoFrameCallback(draw);await v.play();await new Promise(r=>v.onended=r);return a}"""
        )
        print(name, len(shots), flush=True)
        for sec, data in shots:
            (out / f"{name}-{round(25 * sec)}.jpg").write_bytes(base64.b64decode(data))

    capture(page.locator("video").first, "joy")
    page.click("#rig")
    for mode in ["classic", "cog"]:
        page.click("#" + mode)
        for btn in page.locator("#channels button").all():
            btn.click()
            page.locator("#slider").press("End")
            page.wait_for_function(
                "document.querySelector('img').complete && document.querySelector('img').naturalWidth===512"
            )
    page.click("#seq summary")
    capture(page.locator("#sweep"), "sweep")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors, errors
    b.close()
