"""Capture browser-composited 1x playback samples, no seeking."""

import base64
import json

import sys

from pathlib import Path

from playwright.sync_api import sync_playwright

cycle = "face05" if "--face05" in sys.argv else "face04"
out = Path("artifacts") / cycle
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome")
    p = b.new_page()
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    for name in sys.argv[1:]:
        if name == "--face05":
            continue
        p.goto(f"http://localhost:4173/{cycle}/index.html?clip=" + name)
        video = p.locator("video")
        p.wait_for_function(
            'document.querySelector("video").readyState>=2', timeout=12000
        )
        frames = video.evaluate(
            """async v=>{
        v.pause();v.currentTime=0;v.muted=true;v.playbackRate=1;v.loop=false;
        const a=[],c=document.createElement('canvas');c.width=768;c.height=480;
        function frame(t,m){c.getContext('2d').drawImage(v,0,0,768,480);a.push([m.mediaTime,c.toDataURL('image/jpeg',.93).split(',')[1]]);if(!v.ended)v.requestVideoFrameCallback(frame)}
        v.requestVideoFrameCallback(frame);await v.play();await new Promise(r=>v.onended=r);return a}"""
        )
        print(name, len(frames), flush=True)
        assert len(frames) > (1150 if name.endswith("long") else 145) and not errors
        path = out / (name + "-play")
        path.mkdir(exist_ok=True)
        for t, d in frames:
            (path / f"{round(t * 25)}.jpg").write_bytes(base64.b64decode(d))
    b.close()
