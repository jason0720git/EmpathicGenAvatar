import {useEffect, useRef, useState} from 'react'
import {Download, RotateCcw, ScanEye} from 'lucide-react'
import type {Avatar} from './types'
import {RigReview} from './RigReview'
import './rig-studio.css'

const actions = {
  brow_inner_up:'눈썹 안쪽 올리기', brow_outer_up_left:'왼쪽 눈썹 끝', brow_outer_up_right:'오른쪽 눈썹 끝',
  brow_down:'눈썹 내리기', brow_compress:'미간 모으기', eye_wide:'눈 크게 뜨기', eye_squint:'눈 가늘게 뜨기',
  cheek_squint:'볼 올리기', mouth_smile:'입꼬리 올리기', mouth_frown:'입꼬리 내리기', mouth_dimple:'입꼬리 당기기',
}
const names:Record<string,string> = {
  PensivePondering:'생각 중', GentleReassurance:'안심', Neutral:'온화함', CompassionateConcern:'걱정',
  SharedJoy:'기쁨', SharedSurprise:'놀람', SharedSadness:'슬픔', SharedAnger:'화남', SharedFear:'두려움', SharedDisgust:'혐오',
}
type Muscle = keyof typeof actions
export type Muscles = Partial<Record<Muscle,number>>
export type RigTarget = {muscles:Muscles; head:{yaw_deg:number;pitch_deg:number;roll_deg:number}; gaze:{x:number;y:number}; closure:number}
export const rest:RigTarget = {muscles:{},head:{yaw_deg:0,pitch_deg:0,roll_deg:0},gaze:{x:0,y:0},closure:0}
const wait = (ms:number)=>new Promise(resolve=>setTimeout(resolve,ms))

export function RigSlider({label,value,onChange,min=0,max=1,step=.01}:{label:string;value:number;onChange:(v:number)=>void;min?:number;max?:number;step?:number}) {
  return <label className="rig-slider">{label}
    <input type="range" aria-label={label} value={value} min={min} max={max} step={step} onChange={e=>onChange(Number(e.target.value))}/>
    <output>{step===.5 ? value.toFixed(1)+'°' : value.toFixed(2)}</output>
  </label>
}

export function MuscleEditor({muscles,change}:{muscles:Muscles;change:(face:Muscles)=>void}) {
  const [poses,setPoses]=useState<Record<string,Muscles>>({})
  const [error,setError]=useState(false)
  const [selected,setSelected]=useState('')
  const [strength,setStrength]=useState(1)
  useEffect(()=>{
    const controller=new AbortController()
    fetch('/api/ditto/poses',{signal:controller.signal}).then(async r=>{
      if (!r.ok) throw new Error()
      setPoses(await r.json())
    }).catch(()=>{if(!controller.signal.aborted)setError(true)})
    return ()=>controller.abort()
  },[])
  const apply=(key:string,amount:number)=>{
    setSelected(key);setStrength(amount)
    change(Object.fromEntries(Object.entries(poses[key]).map(([action,v])=>[action,Number((v*amount).toFixed(3))])))
  }
  return <div className="rig-editor">
    <div className="rig-presets">
      {poses.Neutral && <button type="button" onClick={()=>apply('Neutral',.752)}
        aria-pressed={selected==='Neutral'&&strength===.752}>대기 미소</button>}
      {Object.keys(poses).map(key=>
      <button type="button" key={key} title={key} aria-pressed={selected===key&&!(key==='Neutral'&&strength===.752)} onClick={()=>apply(key,1)}>{names[key]??key}</button>)}</div>
    {error&&<small>시범 표정을 불러오지 못했습니다. TRT10 워커를 확인하세요.</small>}
    {selected&&poses[selected]&&<RigSlider label="시범 표정 강도" value={strength} onChange={v=>apply(selected,v)}/>}
    <div className="rig-section-title"><strong>얼굴 동작</strong>
      <button type="button" onClick={()=>{setSelected('');change({})}}>표정 지우기</button></div>
    {(Object.keys(actions) as Muscle[]).map(k=><RigSlider key={k} label={actions[k]} value={muscles[k]??0}
      onChange={v=>{setSelected('');change({...muscles,[k]:v})}}/>)}
  </div>
}

export function gestureFrames(base:RigTarget, kind:'blink'|'nod') {
  return Array.from({length:kind==='blink'?7:17},(_,i)=>{
    if(kind==='blink')return {...base,closure:Math.max(base.closure,1-Math.abs(i/3-1))}
    const t=Math.min(1,i*.04/.62)
    const pitch=base.head.pitch_deg+7*Math.sin(Math.PI*(.5-.5*Math.cos(Math.PI*t)))
    return {...base,head:{...base.head,pitch_deg:Math.min(10,pitch)}}
  })
}

type Calibration = {version:string; gaze:number[]; head:number[][]; blink:number[]}
async function preview(id:string, target:RigTarget, signal:AbortSignal, cog=false) {
  // A shared SDK can be temporarily occupied by a speaking turn or idle preparation.
  for(let retry=0;retry<60;retry++){
    const r=await fetch('/api/avatars/'+encodeURIComponent(id)+'/rig',{
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(cog?{...target,cog:true}:target),signal,
    })
    if (r.status===409){await wait(500);continue}
    if(cog&&r.status===422)throw new Error('이 얼굴의 눈과 눈썹을 측정하지 못했습니다. 다른 인물이나 기존 Ditto를 선택하세요.')
    if(!r.ok) throw new Error('렌더링에 실패했습니다. Ditto TRT10 워커를 확인하세요.')
    const url=URL.createObjectURL(await r.blob())
    try {
      const image=new Image()
      image.src=url
      await image.decode()
      const info=r.headers.get('X-Sera-Calibration')
      return {image, info: info ? JSON.parse(info) as Calibration : undefined}
    } finally {URL.revokeObjectURL(url)}
  }
  throw new Error('GPU 사용 중입니다. 발화나 대기 영상 생성이 끝나면 다시 시도하세요.')
}

export function RigStudio({avatar,initial,onWav,cog=false}:{cog?:boolean;avatar:Avatar;initial:RigTarget;onWav:(value:RigTarget)=>void}) {
  const [target,setTarget]=useState(initial)
  const [gesture,setGesture]=useState<'blink'|'nod'|null>(null)
  const [zoom,setZoom]=useState(false)
  const [status,setStatus]=useState('준비 중')
  const [error,setError]=useState('')
  const [retry,setRetry]=useState(0)
  const [resets,setResets]=useState(0)
  const baseline=useRef<HTMLCanvasElement>(null),current=useRef<HTMLCanvasElement>(null)
  const [compare,setCompare]=useState(true)
  const [profile,setProfile]=useState<Calibration>()
  const paired=cog&&compare
  const hasBase=useRef(false)
  useEffect(()=>{
    const controller=new AbortController(),signal=controller.signal
    const draw=(canvas:HTMLCanvasElement|null,image:HTMLImageElement)=>{
      // Keep the registration crop's uncovered border outside both previews.
      if(signal.aborted)return
      const inset=avatar.id==='demo-seoyeon'?26:0
      canvas?.getContext('2d')?.drawImage(image,inset,inset,512-2*inset,512-2*inset,0,0,512,512)
    }
    async function run(){
      setError('');setStatus(cog&&!profile?'인물별 자동 보정 중':'생성 중')
      if(!paired&&!hasBase.current){
        const base=await preview(avatar.id,rest,signal)
        if(signal.aborted)return
        draw(baseline.current,base.image)
        hasBase.current=true
      }
      async function render(value:RigTarget){
        const before=paired ? await preview(avatar.id,value,signal) : undefined
        const after=await preview(avatar.id,value,signal,cog)
        return {before,after}
      }
      function show(pair:Awaited<ReturnType<typeof render>>){
        if(signal.aborted)return
        if(pair.before){
          draw(baseline.current,pair.before.image)
          hasBase.current=false
        }
        draw(current.current,pair.after.image)
        if(pair.after.info)setProfile(pair.after.info)
      }
      if(gesture){
        const frames=[]
        for(const [i,frame] of gestureFrames(target,gesture).entries()){
          if(signal.aborted)return
          setStatus('동작 준비 중 · '+(i+1))
          frames.push(await render(frame))
        }
        if(signal.aborted)return
        setStatus('재생 중')
        const start=performance.now()
        for(const [i,image] of frames.entries()){
          await wait(Math.max(0,start+i*40-performance.now()))
          if(signal.aborted)return
          show(image)
        }
        setGesture(null)
      }else{
        show(await render(target))
        if(!signal.aborted)setStatus('반영 완료')
      }
    }
    const timer=setTimeout(()=>{void run().catch(e=>{if(!signal.aborted){setStatus('다시 시도');setError(e.message)}})},60)
    return ()=>{controller.abort();clearTimeout(timer)}
  },[avatar.id,target,gesture,retry,cog,paired])
  const update=(patch:Partial<RigTarget>)=>{setStatus('생성 중');setGesture(null);setTarget({...target,...patch})}
  const save=()=>{
    const link=document.createElement('a')
    link.download=avatar.id+(cog?'-cog.png':'-sera.png')
    link.href=current.current!.toDataURL('image/png')
    link.click()
  }
  return <div className="rig-studio">
    <div className="rig-stage">
      <div className="rig-title"><h2>{avatar.name}</h2><span role="status">{status}</span>
        <button type="button" aria-pressed={zoom} onClick={()=>setZoom(!zoom)}><ScanEye size={16}/>눈 확대</button>
        <button type="button" disabled={status!=='반영 완료'} onClick={save}><Download size={15}/>캡처</button>
      </div>
      {cog&&<div className="cog-comparison">
        <div><strong>CogPortrait 방식</strong><small>62개 눈·눈썹 기준점으로 인물별 움직임 보정</small></div>
        <RigReview/>
        <button aria-pressed={paired} onClick={()=>setCompare(!compare)}>{paired?'중립 얼굴과 비교':'기존 Ditto와 비교'}</button>
      </div>}
      <div className={'rig-pair'+(zoom?' rig-zoom':'')}>
        <figure><canvas width="512" height="512" ref={baseline} aria-label="기준 얼굴"/><figcaption>{paired?'기존 Ditto · 동일 입력':'기준 얼굴'}</figcaption></figure>
        <figure><canvas width="512" height="512" ref={current} aria-label="SERA 제어 결과"/><figcaption>{cog?'CogPortrait 방식 · 보정 후':'SERA 제어 결과'}</figcaption></figure>
      </div>
      {error&&<p role="alert">{error} <button onClick={()=>setRetry(retry+1)}>다시 시도</button></p>}
      <div className="rig-actions">
        <button disabled={!!gesture||target.closure===1} onClick={()=>setGesture('blink')}>한 번 깜빡이기</button>
        <button disabled={!!gesture||target.head.pitch_deg===10} onClick={()=>setGesture('nod')}>끄덕이기</button>
        <button onClick={()=>{setResets(n=>n+1);update(rest)}}><RotateCcw size={14}/>전체 초기화</button>
        <button className="rig-wav" onClick={()=>onWav(target)}>이 설정으로 WAV 테스트 →</button>
      </div>
      <div className="rig-axes">
        <section><h3>머리</h3>
          {([['yaw_deg','좌우 회전',12],['pitch_deg','위아래 회전',10],['roll_deg','기울기',6]] as const).map(([k,label,max])=>
            <RigSlider key={k} label={label} min={-max} max={max} step={.5} value={target.head[k]}
              onChange={v=>update({head:{...target.head,[k]:v}})}/>)}
        </section>
        <section><h3>시선과 눈꺼풀</h3>
          {([['x','좌우 시선'],['y','상하 시선']] as const).map(([k,label])=>
            <RigSlider key={k} label={label} min={-1} value={target.gaze[k]} onChange={v=>update({gaze:{...target.gaze,[k]:v}})}/>)}
          <RigSlider label="눈 감기" value={target.closure} onChange={closure=>update({closure})}/>
        </section>
      </div>
      <p>사진 한 장에서 음성 없이 생성한 두 프레임입니다. 각도는 입력값이며, 인물에 따라 여러 부위가 함께 움직일 수 있습니다.</p>
      {cog&&profile&&<details className="rig-gains"><summary>인물별 보정 계수 보기</summary>
        <p>최초 32회 측정 · 워커 메모리에 보관 · {profile.version}</p>
        <p>시선 배율 (왼쪽 / 오른쪽 / 아래 / 위) {profile.gaze.map(n=>n.toFixed(2)).join(' / ')}</p>
        <p>고개 배율 (좌우 / 상하 / 기울기) {profile.head.map(row=>row.map(n=>n.toFixed(2)).join(' · ')).join(' / ')}</p>
        <p>눈 감기 입력 0~1에 대응하는 값 {profile.blink.map(n=>n.toFixed(2)).join(' → ')}</p>
      </details>}
      <details><summary>제어값 JSON 보기</summary><pre>{JSON.stringify(cog?{...target,cog:true}:target,null,2)}</pre></details>
    </div>
    <aside><h2>SERA 시범 표정</h2><MuscleEditor key={resets} muscles={target.muscles} change={muscles=>update({muscles})}/></aside>
  </div>
}
