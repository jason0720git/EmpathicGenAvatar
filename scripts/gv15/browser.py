"""Observe 1x browser playback. Save chronological samples for local inspection."""

import base64
from pathlib import Path

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    page = b.new_page()
    page.goto("http://localhost:4173/gv15/index.html")
    page.wait_for_selector("nav button")
    assert page.locator("nav button").count() == 6
    for button in page.locator("nav button").all():
        button.click()
        key = button.get_attribute("data-key")
        page.wait_for_function(
            'document.querySelector("audio").duration>0 && document.querySelector("video").readyState>=2'
        )
        out = page.evaluate(
            """async()=>{let v=document.querySelector("video"),c=document.createElement('canvas'),a=[],t=performance.now();c.width=432;c.height=768;const ctx=c.getContext('2d');function draw(_,m){ctx.drawImage(v,0,0);a.push([m.mediaTime,c.toDataURL('image/jpeg',0.94).split(',')[1]]);if(!v.ended)v.requestVideoFrameCallback(draw)}v.requestVideoFrameCallback(draw);await v.play();await new Promise(r=>v.onended=r);return [performance.now()-t,v.getVideoPlaybackQuality().droppedVideoFrames,a]}"""
        )
        folder = Path("artifacts/gv15") / key / "play"
        folder.mkdir(exist_ok=True)
        for sec, s in out[2]:
            (folder / f"{round(sec * 25):03}.jpg").write_bytes(base64.b64decode(s))
        print(key, out[:2], len(out[2]), flush=True)
        assert len(out[2]) >= 150
        page.reload()
    page.set_viewport_size({"width": 390, "height": 840})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    b.close()
