import base64
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

out = Path("artifacts/gv06")
out.mkdir(exist_ok=True, parents=True)
with sync_playwright() as p:
    b = p.chromium.launch(
        channel="chrome", args=["--autoplay-policy=no-user-gesture-required"]
    )
    page = b.new_page()
    page.goto("http://localhost:4173/?mode=wav_test")
    page.wait_for_timeout(2000)
    print(page.locator("body").inner_text()[:260], flush=True)
    page.evaluate(
        """()=>{window.frames6=[];let last=-1;function sample(){for(let c of document.querySelectorAll('canvas[data-pts-ms]')){let t=+c.dataset.ptsMs;if(t>last){frames6.push([t,performance.now(),c.toDataURL("image/jpeg",.97)]);last=t}}requestAnimationFrame(sample)}sample()}"""
    )
    page.locator(".wav-test-panel .primary-button").click(timeout=25000)
    page.evaluate("window.start6=performance.now()")
    for i in range(40):
        page.wait_for_timeout(500)
        if page.evaluate(
            "frames6.length>0 && performance.now()-frames6.at(-1)[1]>1300"
        ):
            break
    data = page.evaluate("frames6")
    print(len(data), page.locator("body").inner_text()[:220])
    for t, clock, s in data:
        (out / f"face{t}.jpg").write_bytes(base64.b64decode(s.split(",")[1]))
    (out / "capture.json").write_text(
        json.dumps(page.evaluate("frames6.map(([t,n])=>[t,n-start6])"))
    )
    b.close()
