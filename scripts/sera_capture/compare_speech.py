"""Create synchronized local review movies, muxing the original SERA playout once."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import wave

import imageio_ffmpeg
from PIL import Image, ImageDraw

from compare_video import font, WHITE, SUB, AQUA

PEOPLE = {"nala":"Nala","seoyeon":"서연","doyun":"도윤","hana":"하나"}
STANCE = {"comfort":"위로","celebrate":"축하","surprise":"놀람","plain":"일반","encourage":"응원"}
BARS = (("눈썹 안쪽","Brow_Raise_Inner"),("눈썹 바깥","Brow_Raise_Outer"),
        ("눈 가늘게","Eye_Squint"),("눈 감기","Eye_Blink"),("입꼬리","Mouth_Smile"),("볼 올림","Cheek_Raise"))
SIZE = (1600,784)


def panel(paths, data, i, who, calibrated=False):
    rows = data["frames"]
    row = rows[i]
    actor = PEOPLE[who]
    frame = Image.new("RGB",SIZE,"#0e1526")
    d = ImageDraw.Draw(frame)
    turn = row["turn"]
    phase = ("보정" if turn<=2 else "검증")+f" {(turn-1)%2+1}" if turn else "대기"
    if not calibrated:
        phase = f"정책 비교   ·   답변 {turn}" if turn else "정책 비교   ·   대기"
    state = STANCE.get(row["stance"],"")
    d.text((22,13),f"SERA    /    {phase}    {state}",font=font(26,True),fill=WHITE)
    d.text((1576,19),f"실제 대화 음성    ·    {i/25:05.2f} / {len(rows)/25:05.2f} s    ·    25 fps",
           anchor="ra",fill=SUB,font=font(19))
    labels = (["Unity HDRP   ·   Nala",f"Ditto   ·   {actor}   /   SERA 적용",f"Ditto   ·   {actor}   /   인물별 보정"]
              if calibrated else ["Unity HDRP   ·   Nala",f"Ditto   ·   {actor}   /   정책 끔",f"Ditto   ·   {actor}   /   SERA 적용"])
    for j, (root, label) in enumerate(zip(paths,labels)):
        x = 20+524*j
        path = root/(f"{row['source_index']:05d}.jpg" if j==0 else f"{i:04d}.jpg")
        with Image.open(path) as face:
            if face.size != (512,512):
                raise ValueError("Unexpected review frame")
            frame.paste(face,(x,96))
        d.text((x+256,57),label,fill=AQUA if j==2 else SUB,font=font(21,True),anchor="ma")
    weights = dict(zip(data["names"],row["weights"],strict=True))
    for j,(name,key) in enumerate(BARS):
        x = 24+262*j
        v = (weights[key+"_L"]+weights[key+"_R"])/2 if key+"_L" in weights else weights[key]
        d.text((x,627),name,font=font(19),fill=WHITE)
        d.text((x+233,627),f"{v:.1f}",font=font(19,True),fill=AQUA,anchor="ra")
        d.rectangle((x,663,x+233,668),fill="#2d3950")
        if v>0:
            d.rectangle((x,663,x+233*min(1,v/100),668),fill=AQUA)
    head = row["head"]
    d.text((24,696),f"SERA 표정   ·   양쪽 평균 0–100         머리   좌우 {head['y']:+.1f}°   상하 {head['x']:+.1f}°   기울기 {head['z']:+.1f}°",fill=SUB,font=font(18))
    d.text((1574,696),f"원본 프레임   {row['frame']}     ·     입력 시차   {row['error_ms']:+.1f} ms",fill=SUB,font=font(18),anchor="ra")
    d.rectangle((20,754,1580,758),fill="#2d3950")
    d.rectangle((20,754,20+1560*(i+1)/len(rows),758),fill=AQUA)
    return frame


def render(args,who):
    paths = [args.unity,args.baseline/who,args.final/who]
    expected = ("on","fit") if args.calibrated else ("off","on")
    for folder, variant in zip(paths[1:],expected):
        info = json.loads((folder/"receipt.json").read_text())
        if (info["protocol"] != "genava-policy-v1" or info["variant"] != variant or
                info["clip_sha256"]!=hashlib.sha256(args.clip.read_bytes()).hexdigest() or
                info["pcm_sha256"]!=args.data["pcm_sha256"] or info["frames"]!=len(args.data["frames"])):
            raise ValueError("Replay source mismatch")
    stem = who.title()+("-Calibration" if args.calibrated else "-Policy")
    output = args.destination/(stem+".mp4")
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(),"-loglevel","error","-y","-f","rawvideo","-pix_fmt","rgb24",
           "-s",f"{SIZE[0]}x{SIZE[1]}","-framerate","25","-i","-","-i",str(args.clip.parent/"original.wav"),
           "-map","0:v","-map","1:a","-vcodec","libx264","-pix_fmt","yuv420p","-threads","4",
           "-crf","16","-preset","veryfast","-c:a","aac","-b:a","160k","-movflags","+faststart",str(output)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        for i in range(len(args.data["frames"])):
            frame = panel(paths,args.data,i,who,args.calibrated)
            if i in args.highlights:
                frame.save(args.destination/f"{stem}-{i}.png")
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("Encoding failed")
    print(output,flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calibrated",action="store_true")
    for key in ["clip","unity","baseline","final","destination"]:
        parser.add_argument(key,type=Path)
    args = parser.parse_args()
    args.destination.mkdir(exist_ok=True,parents=True)
    args.data = json.loads(args.clip.read_text())
    rows = args.data["frames"]
    with wave.open(str(args.clip.parent/"original.wav")) as track:
        if track.getnframes()*25!=len(rows)*track.getframerate():
            raise ValueError("Audio duration mismatch")
    turns = []
    args.highlights = []
    for turn, channel in enumerate(["Mouth_Smile_L","Brow_Raise_Inner_L","Eye_Blink_L","Brow_Raise_Outer_L"],1):
        active = [i for i,r in enumerate(rows) if r["turn"]==turn and r["level"]>=.005]
        turns.append(max(0,(min(active)-6)/25))
        args.highlights.append(max(active,key=lambda i:rows[i]["weights"][args.data["names"].index(channel)]))
    print("Markers",turns,"highlights",args.highlights,flush=True)
    with ProcessPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(render,args,who) for who in PEOPLE]
        for job in jobs:
            job.result()
    if not args.calibrated:
        (args.destination/"speech.json").write_text(json.dumps(dict(turns=turns)))
