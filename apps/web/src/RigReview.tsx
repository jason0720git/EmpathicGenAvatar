import {useEffect, useRef, useState} from 'react'

// These captures are only installed on the local evaluation workstation.
// Production builds never include avatar videos.
const clips = [
  ['Nala-SERA-Ditto','Nala · 기본 동작과 복합 표정'],
  ['Nala-Combined','Nala · 추가 검증'],
  ['Seoyeon-Combined','서연 · 추가 검증'],
  ['Doyun-Combined','도윤 · 추가 검증'],
  ['Hana-Combined','하나 · 추가 검증'],
] as const

export function RigReview(){
  const [available,setAvailable]=useState(false)
  const [clip,setClip]=useState<string>(clips[0][0])
  const [frame,setFrame]=useState(0)
  const [failed,setFailed]=useState(false)
  const dialog=useRef<HTMLDialogElement>(null)
  const video=useRef<HTMLVideoElement>(null)
  useEffect(()=>{
    if(!['localhost','127.0.0.1'].includes(location.hostname))return
    const controller=new AbortController()
    fetch('/sera-comparison/Nala-SERA-Ditto.mp4',{method:'HEAD',signal:controller.signal})
      .then(r=>setAvailable(r.ok&&Boolean(r.headers.get('content-type')?.startsWith('video/'))))
      .catch(()=>{})
    return ()=>controller.abort()
  },[])
  function step(frames:number){
    const v=video.current
    if(!v||!Number.isFinite(v.duration))return
    v.pause()
    const k=Math.max(0,Math.min(Math.round(v.duration*25)-1,Math.floor(v.currentTime*25)+frames))
    v.currentTime=(k+.1)/25
  }
  if(!available)return null
  return <>
    <button type="button" onClick={()=>dialog.current?.showModal()}>Unity 비교 영상</button>
    <dialog ref={dialog} className="rig-review" aria-label="SERA 동작 비교 영상" onClose={()=>video.current?.pause()}>
      <header><h2>SERA 동작 비교</h2>
        <select aria-label="비교 영상 선택" value={clip} onChange={e=>{setFailed(false);setFrame(0);setClip(e.target.value)}}>
          {clips.map(([key,name])=><option key={key} value={key}>{name}</option>)}
        </select>
        <button type="button" onClick={()=>dialog.current?.close()}>닫기</button>
      </header>
      <video ref={video} controls playsInline preload="metadata" muted src={'/sera-comparison/'+clip+'.mp4'}
        onError={()=>setFailed(true)} onTimeUpdate={e=>setFrame(Math.floor(e.currentTarget.currentTime*25))}/>
      {failed&&<p role="alert">이 비교 영상이 로컬 서버에 없습니다.</p>}
      <footer>
        <button type="button" onClick={()=>step(-1)}>이전 프레임</button>
        <button type="button" onClick={()=>step(1)}>다음 프레임</button>
        <span>{frame*40} ms</span>
        <small>동일 입력 · 25 fps · 녹화본이며 현재 슬라이더와 독립적으로 재생됩니다.</small>
      </footer>
    </dialog>
  </>
}
