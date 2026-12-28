"""Local DEMO validation set with official example identities."""
import os, sys, subprocess, wave, json, io
from pathlib import Path
import numpy as np
import imageio_ffmpeg as ff

root = Path(__file__).resolve().parents[2]
os.chdir(root)
work = root/'tmp/gs02'
work.mkdir(exist_ok=True)
cases = [
    ('기쁨','와, 진짜 됐다! 우리 드디어 해냈어!','벅찬 기쁨에 웃음이 터지는 밝은 목소리'),
    ('걱정','많이 힘들었지? 혼자서 얼마나 걱정했을까.','낮고 부드럽게, 안타까움과 걱정을 담아'),
    ('놀람','뭐라고? 그걸 하루 만에 다 끝냈다고?','깜짝 놀라 첫마디를 높이고 되묻기'),
    ('안도','휴, 정말 다행이다. 이제 좀 마음이 놓이네.','숨을 내쉬고 긴장이 풀리며 따뜻하게 미소 짓기'),
]

def run(*args, **opts):
    subprocess.run(args,check=True,**opts)

def voice():
    import httpx
    from dotenv import dotenv_values
    for i,(_,line,style) in enumerate(cases):
        dest = work/f'{i}.wav'
        if not dest.exists():
            r=httpx.post('https://api.openai.com/v1/audio/speech',
                headers={'Authorization':'Bearer '+dotenv_values('.env')['OPENAI_API_KEY']},
                json=dict(model='gpt-4o-mini-tts',voice='ash',input=line,response_format='wav',
                          instructions='한국어 성인 남성의 자연스러운 대화체로 4초 정도 말한다. '+style),timeout=75)
            r.raise_for_status()
            with wave.open(io.BytesIO(r.content)) as f:
                assert (f.getframerate(),f.getnchannels(),f.getsampwidth())==(24000,1,2)
            dest.write_bytes(r.content)
        with wave.open(str(dest)) as f:
            print(i,len(f.readframes(f.getnframes()))/48000,flush=True)


def track():
    import asyncio
    asyncio.run(prepare())

async def prepare():
    from scipy.spatial.transform import Rotation
    from urllib.request import urlopen
    sys.path.insert(0,str(root/'apps/api'))
    from app.gaussian_a2f import A2FClient
    sdk=json.load(urlopen("http://127.0.0.1:8030/gaussian-api/health"))["a2f"]
    assert sdk["ready"] and "James" in sdk["provider"]
    fit=np.load('tmp/map.npz')
    source=root/'tmp/uika/assets/motion/0001'
    meta=json.loads((source/'transforms.json').read_text())
    base=meta['frames'][0]
    pose=dict(np.load(source/base['flame_param_path']))
    meta['frames']=[]
    live,lam,flex=[],[],[]
    def rot(v):
        return Rotation.from_rotvec(v).as_matrix()[:2].flatten()
    with wave.open(str(work/'speech.wav'),'wb') as wav:
        wav.setparams((1,2,24000,0,'NONE',''))
        for c in range(4):
            with wave.open(str(work/f'{c}.wav')) as f:
                pcm=bytes(60000)+f.readframes(f.getnframes())
            assert len(pcm)<=345600
            pcm=pcm.ljust(345600,b'\0')
            wav.writeframes(pcm)
            async def chunks():
                for j in range(0,len(pcm),12000):
                    yield pcm[j:j+12000]
            frames=[m async for m in A2FClient(sdk['endpoint']).stream(chunks())]
            print(c,len(frames),flush=True)
            assert len(frames)>410
            for j in range(180):
                i=180*c+j
                t=j/25
                def pulse(center,width):
                    return float(np.cos(min(1,abs(t-center)/width)*np.pi/2)**2)
                m=min(frames,key=lambda x:abs(x.time_seconds-t))
                w={k:v for k,v in m.weights.items() if k.startswith(('jaw','mouth')) and j>=31}
                a=pulse(2.7,1.7)+.8*pulse(5.2,1.4)
                blink=max(pulse(b,.16) for b in (.72,4.4,6.92))
                gaze=.19*(pulse(.32,.3)-pulse(1.1,.35)+pulse(5.25,.5))
                head=[.15*(pulse(.95,.33)+pulse(5.85,.4)),.18*(pulse(.92,.72)-pulse(3.74,.85)),0]
                w['browInnerUp']=.35*pulse(.5,.5)+[0,.65,.82,.14][c]*a
                for side in ('Left','Right'):
                    w['mouthSmile'+side]=[.63,0,.06,.35][c]*a
                    w['mouthFrown'+side]=.42*a*(c==1)
                    w['cheekSquint'+side]=.4*w['mouthSmile'+side]
                    w['eyeWide'+side]=.65*a*(c==2)*(1-blink)
                    w['browOuterUp'+side]=.65*a*(c==2)
                def mapped():
                    return fit['mat']@np.array([w.get(k,0) for k in fit['names']])
                coeff=mapped()
                jaw=coeff[100:].clip(-.1,.55)
                jaw[0]=max(0,jaw[0])
                eye=[0,gaze,0]
                flex.append(np.r_[coeff[:100],rot(eye),rot(eye),blink,blink,rot(head),rot(jaw),rot([0,0,0]),np.zeros(3)])
                w.update(eyeBlinkLeft=blink,eyeBlinkRight=blink)
                live.append(dict(weights=w.copy(),gaze=dict(x=gaze/.2),head=dict(zip(('pitch','yaw','roll'),
                            Rotation.from_rotvec(head).as_euler('xyz',degrees=True).tolist()))))
                w.update(eyeBlinkLeft=blink*1.65,eyeBlinkRight=blink*1.65)
                params=dict(expr=mapped()[:100],jaw_pose=jaw,eyes_pose=eye*2,neck_pose=head)
                lam.append({k:np.asarray(v).tolist() for k,v in params.items()})
                for k,v in params.items():
                    pose[k]=np.asarray(v,dtype='float32').reshape(pose[k].shape)
                name=f'{i:04}.npz'
                np.savez(work/name,**pose)
                meta['frames'].append(dict(base,flame_param_path=name,timestep_index=i,timestep_id=f'{i:08}'))
    for name,value in [('transforms',meta),('live',live),('lam',lam)]:
        (work/f'{name}.json').write_text(json.dumps(value))
    np.save(work/'flex.npy',np.array(flex,dtype='float32'))



def render():
    import shlex
    def cmd(s):
        print(s,flush=True)
        run(*shlex.split(s))
    if 'lam' in sys.argv or len(sys.argv)==2:
        Path('data/gaussian/gs02').mkdir(exist_ok=True)
        (work/'native_baseline.py').write_text(Path('tmp/native_baseline.py').read_text().replace('/gs1/','/gs02/'))
        worker='gaussian-gaussian-worker-1'
        cmd(f'docker exec {worker} mkdir -p /tmp/gs02')
        cmd(f'docker exec {worker} cp /tmp/gen.py /tmp/gs02/gen.py')
        cmd(f'docker cp tmp/gs02/native_baseline.py {worker}:/tmp/gs02/native_baseline.py')
        cmd(f'docker cp tmp/gs02/lam.json {worker}:/tmp/lam.json')
        cmd('docker exec -e PYTHONPATH=/gaussian-worker gaussian-gaussian-worker-1 python /tmp/gs02/gen.py --image /opt/lam/assets/sample_input/status.png --output /gaussian-data/gs02/rerender --job-dir /gaussian-data/gs02/rejob --upstream-baseline')
    if 'uika' in sys.argv or len(sys.argv)==2:
        cmd('docker exec -w /lab/uika -e PYTHONPATH=/lab/compat:. genava-lab1 python -m uika.launch infer.uika --config configs/infer_uika.yaml inference.image_input=/lab/uika/assets/ref/felix/felix_01.png inference.motion_dir=/lab/gs02 inference.output_dir=outputs/gs02 inference.render_chunk_size=30')
    if 'flex' in sys.argv or len(sys.argv)==2:
        (work/'fr.py').write_text(Path('tmp/fr.py').read_text(encoding='utf8').replace('/lab/track/','/lab/gs02/').replace('/lab/flex.mp4','/lab/gs02/flex.mp4'),encoding='utf8')
        cmd('docker exec -w /lab/flex -e PYTHONPATH=/lab/compat:/lab/gsm/src:/lab/gsflex/src:/lab/stylegs/src:src genava-lab1 python -u /lab/gs02/fr.py tobi5 --no-run-fitting')
    if '306' in sys.argv or len(sys.argv)==2:
        (work/'live.py').write_text("""import official_live as o, json, io
import imageio.v2 as im
with im.get_writer('/workspace/tmp/gs02/306.mp4',fps=25,quality=9) as writer:
    for f in json.load(open('/workspace/tmp/gs02/live.json')):
        writer.append_data(im.imread(io.BytesIO(o.renderer.render(f)[0])))
""")
        cmd('docker exec -w /workspace/vendor/GaussianAvatars -e PYTHONPATH=/workspace/workers/gaussian:. gaussian-official-live python /workspace/tmp/gs02/live.py')


def check_inputs():
    with wave.open(str(work/'speech.wav')) as f:
        assert (f.getnframes(),f.getframerate())==(691200,24000)
        joined=f.readframes(f.getnframes())
    live=json.loads((work/'live.json').read_text())
    assert len(live)==720 and np.isfinite(np.load(work/'flex.npy')).all()
    for c in range(4):
        with wave.open(str(work/f'{c}.wav')) as f:
            raw=f.readframes(f.getnframes())
        assert len(raw)>0 and len(raw)<=285600
        assert joined[c*345600:(c+1)*345600]==(bytes(60000)+raw).ljust(345600,b'\0')
        section=live[c*180:(c+1)*180]
        assert max(x['weights'].get('jawOpen',0) for x in section)>0
        assert min(x['gaze']['x'] for x in section)<0<max(x['gaze']['x'] for x in section)
        assert sum(x['weights']['eyeBlinkLeft']>.99 for x in section)==3

def review():
    check_inputs()
    import zipfile
    out=root/'apps/web/public/gaussian-review-gs2'
    out.mkdir(exist_ok=True)
    files=[root/'data/gaussian/gs02/lam.mp4',root/'tmp/uika/outputs/gs02/video.mp4',work/'flex.mp4',work/'306.mp4']
    labels=['LAM    /    status','UIKA    /    felix_01','FLEX-1    /    tobi5','GaussianAvatars    /    306']
    def verify(p):
        n,d=ff.count_frames_and_secs(str(p))
        print(p,n,d)
        if n!=720 or abs(d-28.8)>.02:
            raise ValueError(p)
    args=[ff.get_ffmpeg_exe(),'-loglevel','error','-y']
    filters=[]
    for i,p in enumerate(files):
        verify(p)
        args.extend(['-i',p])
        filters.append(f"[{i}:v]settb=1/25,setpts=N,scale=512:512,pad=516:568:2:56:color=0x14212e,drawtext=fontfile=malgunbd.ttf:text='{labels[i]}':fontsize=23:fontcolor=white:x=20:y=14[v{i}]")
    filters.append('[v0][v1][v2][v3]hstack=inputs=4[v]')
    run(*args,'-i',work/'speech.wav','-filter_complex',';'.join(filters),'-map','[v]','-map','4:a','-r','25','-c:v','libx264','-pix_fmt','yuv420p','-crf','15','-c:a','aac','-movflags','+faststart',out/'compare.mp4',cwd='C:/Windows/Fonts')
    verify(out/'compare.mp4')
    with zipfile.ZipFile(out/'validation.zip','w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('cases.json',json.dumps(dict(fps=25,frames_per_case=180,speech_offset=1.25,voice='ash',cases=cases),ensure_ascii=False,indent=2))
        for name in ['0.wav','1.wav','2.wav','3.wav','speech.wav','live.json']:
            z.write(work/name,name)
    page="""<!doctype html><html lang=ko><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>GenAva-3DGS · 남성 음성 검증</title>
<style>
body{background:#091520;color:#e5eef8;font:16px/1.6 system-ui;margin:3vw auto;width:94%;max-width:1700px}
header,nav{display:flex;align-items:center;gap:10px;flex-wrap:wrap}header{justify-content:space-between}
button,a{font:inherit;cursor:pointer;color:inherit;background:#152a3b;border:1px solid #335067;border-radius:9px;padding:7px 15px;text-decoration:none}
button:hover,[aria-pressed=true]{background:#91eed0;color:#092522}
h1{font-size:clamp(21px,2.4vw,36px);margin:12px 0}
video,input{width:100%;accent-color:#91eed0}video{margin-top:16px}input{margin:15px 0}
small,p{color:#a5bbce}strong{color:#91eed0}output{font-variant-numeric:tabular-nums}
</style><header><strong>GenAva-3DGS　/　01–02</strong><small>AI 합성 음성 · Ash　 /　25 fps　 /　28.8초</small></header>
<h1>공식 예제 4종 · 한국어 남성 음성</h1>
<nav id=cases></nav><video playsinline controls loop preload=auto src=compare.mp4></video>
<header><b id=line></b><output></output></header>
<input type=range min=0 max=719 step=1 value=0 aria-label="프레임">
<nav id=actions></nav>
<p>각 문장 앞 1.25초는 지정된 경청 동작입니다. 시점 버튼으로 해당 동작의 입력 순간을 확인하세요. LAM은 공식 석상 예제입니다. 인물·구도와 관절 변환이 달라 외형 점수로 비교할 수 없습니다.</p>
<nav><a href=compare.mp4 download>영상 저장</a><a href=validation.zip download>검증 세트 · WAV + JSON</a><a href=../gaussian-review-gs1/index.html>이전 동일 인물 비교</a></nav>
<script>
const data=DATA, v=document.querySelector('video'),s=document.querySelector('input'),q=x=>document.querySelector(x)
function seek(f,play=false){v.pause();v.currentTime=(Math.min(719,Math.max(0,f))+.1)/25;if(play)v.play()}
function add(id,text,fn){let b=document.createElement('button');b.textContent=text;b.onclick=fn;q(id).append(b);return b}
const tabs=data.map(([name],i)=>add('#cases',(i+1)+'　'+name,()=>seek(i*180,true)))
const frame=()=>Math.min(719,Math.floor(v.currentTime*25+.0001))
const group=()=>Math.floor(frame()/180)
for(const [n,t] of [[8,'시선'],[18,'눈 감김'],[24,'끄덕임'],[31,'발화 직전'],[68,'감정 표현'],[110,'발화 중 깜빡임']])add('#actions',t,()=>seek(group()*180+n))
for(const n of [-1,1])add('#actions',n<0?'← 1장':'1장 →',()=>seek(frame()+n))
const rates=[.25,.5,1].map(r=>add('#actions',r+'×',()=>v.playbackRate=r))
function paint(){
 const f=frame(),g=group();s.value=f
 q('#line').textContent=data[g][0]+'　“'+data[g][1]+'”'
 q('output').textContent=(f%180<32?'경청':'발화 · 여운')+'　'+(f/25).toFixed(2)+' s　 /　'+(f+1)+' of 720'
 tabs.forEach((b,i)=>b.setAttribute('aria-pressed',i===g))
 rates.forEach((b,i)=>b.setAttribute('aria-pressed',v.playbackRate===[.25,.5,1][i]))
}
s.oninput=()=>seek(+s.value)
for(const ev of ['timeupdate','seeked','ratechange','loadedmetadata'])v.addEventListener(ev,paint)
paint()
</script></html>"""
    (out/'index.html').write_text(page.replace('DATA',json.dumps(cases,ensure_ascii=False)),encoding='utf8')

if __name__=='__main__':
    run(sys.executable,'scripts/face02/policy.py','guard')
    {'voice':voice,'track':track,'render':render,'review':review,'check':check_inputs}[sys.argv[1]]()
