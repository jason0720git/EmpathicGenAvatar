"""Assemble unmodified renderer captures side by side, with a common 25 fps clock."""
import argparse
from functools import lru_cache
import json
from pathlib import Path
import subprocess

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

LABELS = {
    "rest":"중립", "SharedJoy":"기쁨", "SharedSadness":"슬픔", "SharedAnger":"화남",
    "SharedSurprise":"놀람", "CompassionateConcern":"걱정", "blink":"연속 깜빡임",
    "gaze":"상하좌우 시선", "yaw":"고개와 시선 분리", "pitch_roll":"고개 상하와 기울기",
    "nod":"끄덕임", "wonder":"한쪽 눈썹과 놀람", "thinking":"생각 중",
    "sympathy":"공감", "relief":"안도", "GentleReassurance":"안심", "SharedFear":"두려움",
    "PensivePondering":"생각 중", "SharedDisgust":"혐오", "Neutral":"온화함"
}
WIDTH, HEIGHT = 1600, 730
WHITE, SUB, AQUA = "#f1f4ff", "#a6b6d1", "#65e4d2"


@lru_cache
def font(size, bold=False):
    return ImageFont.truetype("malgunbd.ttf" if bold else "malgun.ttf", size)


def panel(paths, i, row, person, order, count):
    canvas = Image.new("RGB", (WIDTH,HEIGHT), "#0e1526")
    draw = ImageDraw.Draw(canvas)
    draw.text((24,15), f"SERA   /   {LABELS[row['label']]}", fill=WHITE, font=font(28,True))
    draw.text((1576,26),f"{order/25:05.2f} s     /     {count/25:05.2f} s      ·      25 fps",fill=SUB,
              font=font(19), anchor="ra")
    columns = ("Unity HDRP   ·   Nala", f"기존 Ditto   ·   {person}",f"CogPortrait 방식 + 자동 보정   ·   {person}")
    for col,(path,label) in enumerate(zip(paths,columns)):
        x = 20+524*col
        with Image.open(path/f"{i:04d}.png") as rgb:
            if rgb.size != (512,512):
                raise ValueError("Unexpected capture size")
            canvas.paste(rgb,(x,105))
        draw.text((x+256,63),label,fill=AQUA if col==2 else SUB,font=font(21,True),anchor="ma")
    draw.text((24,635),f"공통 입력    |    고개 좌우 {row['yaw']:+.1f}°    상하 {row['pitch']:+.1f}°    기울기 {row['roll']:+.1f}°"
              f"       |       시선 X {row['x']:+.2f}    Y {row['y']:+.2f}       |       눈 감기 {row['closure']*100:.0f}%",
              fill=WHITE,font=font(21))
    draw.text((24,674),"동일한 제어값으로 렌더링한 무음 영상입니다. 원본 카메라와 Ditto의 얼굴 크롭은 서로 다릅니다.",
              fill=SUB,font=font(17))
    draw.rectangle([20,712,1580,715],fill="#263655")
    draw.rectangle([20,712,20+1560*(order+1)/count,715],fill=AQUA)
    return canvas


def create(paths, who, name, output):
    schedule = json.loads((paths[0]/"clip.json").read_text(encoding="utf8"))
    rows = schedule["frames"]
    start = schedule["start"]
    count = len(rows)-start
    for directory in paths[1:]:
        data = json.loads((directory/"clip.json").read_text(encoding="utf8"))
        canonical = lambda obj: json.loads(json.dumps(obj),parse_float=lambda x:round(float(x),10))
        if canonical(data) != canonical(schedule):
            raise ValueError("Inputs differ")
    sources = [paths[0], paths[1]/who, paths[2]/who]
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel","error","-y","-f","rawvideo","-pix_fmt","rgb24",
           "-s", f"{WIDTH}x{HEIGHT}", "-framerate","25","-i","-", "-an","-vcodec","libx264",
           "-pix_fmt","yuv420p","-crf","16","-preset","fast","-movflags","+faststart",str(output)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        for i,row in enumerate(rows[start:],start):
            proc.stdin.write(panel(sources,i,row,name,i-start,count).tobytes())
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("Video encoder failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths",type=Path,nargs=3,help="Unity / original Ditto / calibrated Ditto")
    parser.add_argument("output",type=Path)
    parser.add_argument("--subject",default="nala")
    parser.add_argument("--name",default="Nala")
    args = parser.parse_args()
    create(args.paths,args.subject,args.name,args.output)
