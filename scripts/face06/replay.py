from playwright.sync_api import sync_playwright
from pathlib import Path
import cv2, numpy as np

with sync_playwright() as tool:
    browser = tool.chromium.launch(channel="chrome", args=["--mute-audio"])
    page = browser.new_page(viewport={"width": 1120, "height": 740})
    for k in ["K04", "K06"]:
        for s in ["sad1", "joy1", "doubt1", "shock1", "anger0", "anger1"]:
            url = f"http://localhost:4173/face06/index.html?k={k}&s={s}"
            page.goto(url)
            page.locator("video").evaluate("v=>v.loop=false")
            page.get_by_text("처음부터 재생").click()
            shots = []
            for t in [0.52, 1.65, 2.54, 3.63]:
                page.wait_for_function(
                    "t=>document.querySelector('video').currentTime>=t",
                    arg=t,
                    timeout=8000,
                )
                a = cv2.imdecode(
                    np.frombuffer(page.locator("video").screenshot(), np.uint8), 1
                )
                y = 22 if k == "K04" else 52
                shots.append(
                    np.hstack(
                        [a[y : y + 155, i * 269 + 63 : i * 269 + 207] for i in range(4)]
                    )
                )
            page.wait_for_function(
                "document.querySelector('video').ended", timeout=7000
            )
            print(
                k,
                s,
                page.locator("video").evaluate(
                    "v=>[v.duration,v.getVideoPlaybackQuality().droppedVideoFrames,v.getVideoPlaybackQuality().totalVideoFrames]"
                ),
                flush=True,
            )
            cv2.imwrite("artifacts/face06/" + k + s + ".jpg", np.vstack(shots))
    browser.close()
