"""Capture isolated SERA-policy turns through the existing local API container."""

import json
import subprocess
from pathlib import Path

api = "empathic-avatar-api-1"
import sys

study = "face01" if "--face01" in sys.argv else "gv15" if "--gv15" in sys.argv else "gv14" if "--gv14" in sys.argv else "gv13" if "--gv13" in sys.argv else "gv12" if "--gv12" in sys.argv else "gv11" if "--gv11" in sys.argv else "gv07"
root = Path("artifacts") / study
cases = json.loads((Path("scripts") / study / "cases.json").read_bytes())
if study == "face01":
    for k in ("joy1","sad1","shock1","anger1"):
        alt=k+"_plain"
        folder=root/alt
        folder.mkdir(exist_ok=True)
        (folder/"voice.wav").write_bytes((root/k/"voice.wav").read_bytes())
        cases[alt]=[cases[k][0],"plain","neutral",""]
script = r"""
import asyncio,os,httpx,websockets,struct,json,uuid
from pathlib import Path
async def run():
    base=os.environ["TRT10_AVATAR_RENDERER_URL"]
    headers={"X-Worker-Token":os.environ.get("WORKER_SHARED_TOKEN","")}
    avatar="gv07-sera"
    async with httpx.AsyncClient(headers=headers,timeout=160) as client:
        r=await client.post(base+"/v1/avatars/prepare",json=dict(avatar_id=avatar,source_path="/data/uploads/default-sera-counselor.png",avatar_version=1))
        if not r.is_success:raise ValueError(r.text[:180])
        for k,(txt,stance,exp,_) in cases.items():
            d=Path("/data/test-audio/gv07")/k
            tid="gv07-"+uuid.uuid4().hex
            plan=dict(temporal_policy="sera",stance=stance,expression=exp,intensity=.50,cog=True,expression_render_mode="speech_safe")
            r=await client.post(base+"/v1/turns/render",json=dict(avatar_id=avatar,turn_id=tid,text=txt,audio_path=str(d/"voice.wav"),motion_plan=plan))
            if not r.is_success:raise ValueError(r.text[:180])
            async with websockets.connect(base.replace("http:","ws:")+"/v1/live/"+tid,additional_headers=headers) as ws:
                pts=[]
                async for pkt in ws:
                    if isinstance(pkt,str):continue
                    kind,t=struct.unpack(">BI",pkt[:5])
                    if kind==3:break
                    if kind==2:
                        (d/f"{t}.jpg").write_bytes(pkt[5:])
                        pts.append(t)
                        if t%160==0:await ws.send(json.dumps(dict(type="playback",pts_ms=t)))
                print(k,len(pts),pts[:2],pts[-2:],flush=True)
                assert pts==list(range(0,6680,40))
                (d/"ok.json").write_text(json.dumps(plan))
asyncio.run(run())
"""
script = script.replace("gv07", study)
todo = {k: v for k, v in cases.items() if not k.startswith("guest_") and not (root / k / "ok.json").exists()}
if todo:
    for k in todo:
        path = f"/data/test-audio/{study}/" + k
        subprocess.run(["docker", "exec", api, "mkdir", "-p", path], check=True)
        subprocess.run(
            [
                "docker",
                "cp",
                str(root / k / "voice.wav"),
                api + ":" + path + "/voice.wav",
            ],
            check=True,
        )
    subprocess.run(
        ["docker", "exec", "-i", api, "python", "-"],
        input=("cases=" + repr(todo) + "\n" + script).encode(),
        check=True,
    )
    for k in todo:
        subprocess.run(
            [
                "docker",
                "cp",
                api + f":/data/test-audio/{study}/" + k + "/.",
                str(root / k),
            ],
            check=True,
        )
