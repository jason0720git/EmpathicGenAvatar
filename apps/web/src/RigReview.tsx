import {useEffect, useRef, useState} from 'react'

// These captures are only installed on the local evaluation workstation.
// Production builds never include avatar videos.
const clips = [
  ['Nala-SERA-Ditto','Nala · 기본 동작과 복합 표정'],
  ['Nala-Combined','Nala · 추가 검증'],
  ['Seoyeon-Combined','서연 · 이전 사진 검증'],
  ['Doyun-Combined','도윤 · 추가 검증'],
  ['Hana-Combined','하나 · 추가 검증'],
] as const
const dialogue = [
  ['Nala-Policy','Nala · 동일 인물'],
  ['Seoyeon-Policy','서연 · 이전 사진'],
  ['Doyun-Policy','도윤'],
  ['Hana-Policy','하나'],
] as const

export function RigReview(){
  return <>
    <ReviewPlayer speech={false}/>
    <ReviewPlayer speech/>
  </>
}

function ReviewPlayer({speech}:{speech:boolean}){
  const choices=speech?dialogue:clips
  const [available,setAvailable]=useState(false)
  const [clip,setClip]=useState<string>(choices[0][0])
  const [markers,setMarkers]=useState<number[]>([])
  const [hasCalibration,setHasCalibration]=useState(false)
  const [calibrated,setCalibrated]=useState(false)
  const [speed,setSpeed]=useState(1)
  const seek=useRef(0)
  const [frame,setFrame]=useState(0)
  const [failed,setFailed]=useState(false)
  const dialog=useRef<HTMLDialogElement>(null)
  const video=useRef<HTMLVideoElement>(null)
  useEffect(()=>{
    if(!['localhost','127.0.0.1'].includes(location.hostname))return
    const controller=new AbortController()
    const {signal}=controller
    fetch('/sera-comparison/'+choices[0][0]+'.mp4',{method:'HEAD',signal})
      .then(r=>setAvailable(r.ok&&Boolean(r.headers.get('content-type')?.startsWith('video/'))))
      .catch(()=>{})
    if(speech)fetch('/sera-comparison/speech.json',{signal}).then(r=>r.json()).then(data=>{
      if(Array.isArray(data.turns)&&data.turns.length===4&&data.turns.every(Number.isFinite))setMarkers(data.turns)
    }).catch(()=>{})
    if(speech)fetch('/sera-comparison/Nala-Calibration.mp4',{method:'HEAD',signal})
      .then(r=>setHasCalibration(r.ok&&Boolean(r.headers.get('content-type')?.startsWith('video/'))))
      .catch(()=>{})
    return ()=>controller.abort()
  },[speech,choices])
  useEffect(()=>{
    if(speech&&available&&new URLSearchParams(location.search).get('review')==='speech'){
      dialog.current?.showModal()
    }
  },[available,speech])
  function step(frames:number){
    const v=video.current
    if(!v||!Number.isFinite(v.duration))return
    v.pause()
    const k=Math.max(0,Math.min(Math.round(v.duration*25)-1,Math.floor(v.currentTime*25)+frames))
    v.currentTime=(k+.1)/25
  }
  if(!available)return null
  const label=speech?'GenAva-Video · SERA 발화 비교':'SERA 동작 비교'
  const source=calibrated?clip.replace('-Policy','-Calibration'):clip
  function rememberTime(){
    const player=video.current
    // A second switch can arrive before the first source has loaded its
    // metadata. At HAVE_NOTHING the browser reports 0, losing the anchor.
    if(!speech)seek.current=0
    else if(player&&player.readyState>=1)seek.current=player.currentTime
    player?.pause()
    setFailed(false)
    setFrame(Math.floor(seek.current*25))
  }
  return <>
    <button type="button" onClick={()=>dialog.current?.showModal()}>{speech?'발화 비교':'Unity 비교 영상'}</button>
    <dialog ref={dialog} className="rig-review" aria-label={label+' 영상'} onClose={()=>video.current?.pause()}>
      <header><h2>{label}</h2>
        <select aria-label="비교 영상 선택" value={clip} onChange={e=>{
          rememberTime();setClip(e.target.value)
        }}>
          {choices.map(([key,name])=><option key={key} value={key}>{name}</option>)}
        </select>
        {hasCalibration&&<select aria-label="발화 비교 방식" value={calibrated?'calibrated':'control'} onChange={e=>{
          rememberTime();setCalibrated(e.target.value==='calibrated')
        }}>
          <option value="control">SERA 정책 끔 / 켬</option>
          <option value="calibrated">인물별 보정 전후</option>
        </select>}
        {speech&&<select aria-label="재생 속도" value={speed} onChange={e=>{
          setSpeed(Number(e.target.value))
          if(video.current)video.current.playbackRate=Number(e.target.value)
        }}>
          {[1,.5,.25].map(n=><option key={n} value={n}>{n}배속</option>)}
        </select>}
        <button type="button" onClick={()=>dialog.current?.close()}>닫기</button>
      </header>
      <video ref={video} controls playsInline preload="metadata" muted={!speech} src={'/sera-comparison/'+source+'.mp4'}
        onLoadedMetadata={e=>{e.currentTarget.playbackRate=speed;e.currentTarget.currentTime=seek.current}}
        onError={()=>setFailed(true)} onTimeUpdate={e=>setFrame(Math.floor(e.currentTarget.currentTime*25))}/>
      {failed&&<p role="alert">이 비교 영상이 로컬 서버에 없습니다.</p>}
      <footer>
        <button type="button" onClick={()=>step(-1)}>이전 프레임</button>
        <button type="button" onClick={()=>step(1)}>다음 프레임</button>
        <span>{frame*40} ms</span>
        {markers.map((seconds,i)=><button type="button" key={i} onClick={()=>{
          seek.current=seconds
          if(video.current)video.current.currentTime=seconds
        }}>{!calibrated?'답변 '+(i+1):(i<2?'보정 ':'검증 ')+(i%2+1)}</button>)}
        <small>{calibrated?'앞 두 답변으로 눈과 머리를 보정했습니다. 두 영상 모두 Ditto 자체 립싱크를 사용합니다.':
          speech?'Ditto 자체 립싱크 · 이 발화에 독립 시선 이동은 없습니다. 시선은 Unity 비교 영상에서 확인하세요.':'동일 입력 · 25 fps · 녹화본이며 현재 슬라이더와 독립적으로 재생됩니다.'}</small>
      </footer>
    </dialog>
  </>
}
