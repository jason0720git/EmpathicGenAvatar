"""Assemble synchronized local review. No generated media goes to Git."""
from pathlib import Path
import subprocess
import imageio_ffmpeg as ff

root = Path(__file__).resolve().parents[2]
out = root/"apps/web/public/gaussian-review-gs1"
files = [root/"data/gaussian/gs1/lam.mp4", root/"tmp/uika/outputs/gs1/video.mp4", root/"tmp/flex.mp4"]
for path in files:
    n, duration = ff.count_frames_and_secs(str(path))
    if n != 180 or abs(duration-7.2) > .02:
        raise ValueError((path,n,duration))
out.mkdir(exist_ok=True)
filters = []
for i, label in enumerate(["LAM   /   20K","UIKA","FlexAvatar   /   FLEX-1"]):
    filters.append(f"[{i}:v]settb=1/25,setpts=N,scale=512:512,pad=514:568:1:56:color=0x14212e,"
                   f"drawtext=fontfile=malgunbd.ttf:text='{label}':fontsize=23:fontcolor=white:x=22:y=14[v{i}]")
filters.append("[v0][v1][v2]hstack=inputs=3[v]")
filters.append("[3:a]adelay=2400:all=1,apad=whole_dur=7.2[a]")
cmd = [ff.get_ffmpeg_exe(),"-y","-loglevel","error"]
for path in files + [root/"tmp/track/speech.wav"]:
    cmd.extend(["-i",str(path)])
subprocess.run(cmd+["-filter_complex",";".join(filters),"-map","[v]","-map","[a]","-r","25","-fps_mode","cfr",
                    "-c:v","libx264","-crf","15","-pix_fmt","yuv420p","-c:a","aac","-movflags","+faststart",
                    str(out/"compare.mp4")],cwd="C:/Windows/Fonts",check=True)
(out/"index.html").write_text("""<!doctype html><html lang=ko><meta charset=utf-8>
<meta name=viewport content="width=device-width, initial-scale=1">
<title>GenAva-3DGS · 공식 모델 비교</title>
<style>
body{margin:0;background:#0a141d;color:#f7fbff;font:16px/1.55 system-ui}
main{max-width:1320px;margin:auto;padding:3vh 3vw}
header,nav{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
header{justify-content:space-between}b,output{color:#81e8cb;font-variant-numeric:tabular-nums}
h1{font-size:clamp(20px,2.2vw,34px);margin:5px 0}p{margin:6px 0 18px;color:#b4c7d7}
video{width:100%;display:block;border-radius:10px}nav{margin:15px 0}
button,a{border:1px solid #38556a;border-radius:7px;color:inherit;font:inherit;padding:7px 13px;background:#132330;cursor:pointer;text-decoration:none}
button:hover,button[aria-pressed=true]{color:#082820;background:#81e8cb}
input{width:100%;accent-color:#81e8cb}small{color:#9eb6c8}
</style><main><header><b>GenAva-3DGS　 /　01</b><small>DEMO　·　AI 합성 영상　·　25 fps</small></header>
<h1>같은 인물, 같은 한국어 음성</h1><p>처음 2.4초는 무음 경청입니다. 이어서 “와, 우리 드디어 해냈어요!”를 발화합니다.</p>
<video playsinline preload=auto controls loop src=compare.mp4></video>
<nav><output></output><button data-step=-1>← 이전 프레임</button><button data-step=1>다음 프레임 →</button>
<button data-rate=0.25>0.25×</button><button data-rate=0.5>0.5×</button><button data-rate=1 aria-pressed=true>1×</button>
<a href=compare.mp4 download>MP4 저장</a></nav>
<input type=range min=0 max=179 step=1 value=0 aria-label="프레임">
<nav id=marks></nav>
<p>FLEX-1 공식 예제 tobi5를 세 모델에 입력했습니다. 각 모델의 기본 카메라와 얼굴 크기가 다릅니다.
시점 버튼은 입력 명령 위치를 가리킵니다. 실제 눈꺼풀과 입술이 어떻게 반응했는지 확인하세요.</p>
<small>James v2.3.1 · 공통 발음과 표정 신호 · 모델별 관절 변환 · 사전 렌더링 · 경청은 지정 동작</small></main>
<script>
const v=document.querySelector('video'), slider=document.querySelector('input')
function seek(n){v.pause();v.currentTime=(Math.max(0,Math.min(179,n))+.1)/25}
function paint(){let i=Math.min(179,Math.floor(v.currentTime*25+.0001));slider.value=i
document.querySelector('output').textContent=(i<60?'경청':'발화')+'　'+(i/25).toFixed(2)+' s　·　'+(i+1)+' / 180'
requestAnimationFrame(paint)}
paint()
slider.oninput=()=>seek(+slider.value)
for(const b of document.querySelectorAll('[data-step]'))b.onclick=()=>seek(+slider.value+Number(b.dataset.step))
const rates=document.querySelectorAll('[data-rate]')
for(const b of rates)b.onclick=()=>{v.playbackRate=+b.dataset.rate;for(const t of rates)t.setAttribute('aria-pressed',String(t===b))}
for(const [n,name] of [[0,'시작'],[12,'시선 이동'],[18,'눈 감김'],[34,'반대 시선'],[43,'경청 끄덕임'],[60,'발화 시작'],[85,'미소'],[110,'발화 중 깜빡임'],[146,'발화 중 끄덕임']]){
let b=document.createElement('button'); b.textContent=name;b.onclick=()=>seek(n);document.querySelector('#marks').append(b)}
</script></html>""",encoding="utf8")
print(out, ff.count_frames_and_secs(str(out/"compare.mp4")))
