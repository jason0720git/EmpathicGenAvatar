"""Capture browser-composited 1x playback samples, no seeking."""

import base64
import json
import os
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

out = Path("artifacts/face03")
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome")
    p = b.new_page()
    errors = []
    if os.getenv("REVIEW_BUILD"):

        def local(route):
            from urllib.parse import urlparse

            base = Path("apps/web/public/face03").resolve()
            f = (
                base / urlparse(route.request.url).path.removeprefix("/face03/")
            ).resolve()
            if f.is_relative_to(base) and f.is_file():
                route.fulfill(path=f)
            else:
                route.abort()

        p.route("http://localhost:4173/face03/**", local)
    p.on("pageerror", lambda e: errors.append(str(e)))
    for name in sys.argv[1:]:
        if os.getenv("REVIEW_BUILD"):
            key = name.split("-")[0]
            deadline = time.monotonic() + 240
            while (
                key
                not in json.loads(
                    Path("apps/web/public/face03/media/index.json").read_bytes()
                )["rows"]
            ):
                if time.monotonic() > deadline:
                    raise TimeoutError(key)
                time.sleep(2)
            p.goto("http://localhost:4173/face03/index.html?clip=" + key)
        elif name.endswith(("raw", "soft", "wide", "repeat")):
            p.goto(
                "http://localhost:4173/face03/media/" + name + ".mp4",
                wait_until="domcontentloaded",
            )
        else:
            p.goto("http://localhost:4173/face03/index.html?clip=" + name.split("-")[0])
        video = p.locator("video")
        p.wait_for_function(
            'document.querySelector("video").readyState>=2', timeout=12000
        )
        frames = video.evaluate("""async v=>{
        v.pause();v.currentTime=0;v.muted=true;v.playbackRate=1;v.loop=false;
        const a=[],c=document.createElement('canvas');c.width=768;c.height=408;
        function frame(t,m){c.getContext('2d').drawImage(v,0,0,768,408);a.push([m.mediaTime,c.toDataURL('image/jpeg',.93).split(',')[1]]);if(!v.ended)v.requestVideoFrameCallback(frame)}
        v.requestVideoFrameCallback(frame);await v.play();await new Promise(r=>v.onended=r);return a}""")
        print(name, len(frames), flush=True)
        assert len(frames) > 145 and not errors
        path = out / (name + "-play")
        path.mkdir(exist_ok=True)
        for t, d in frames:
            (path / f"{round(t * 25)}.jpg").write_bytes(base64.b64decode(d))
    b.close()
