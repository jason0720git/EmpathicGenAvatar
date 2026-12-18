import {useEffect,useRef,useState,type RefObject} from 'react'
import {GestureClock,type BodyClock,type BodyMode} from './bodyMotion'
import {inferMotion,referenceMotion,type GestureProfile} from './bodyInference'

const root='/sera-body/'
type Anchor=[number,number,number,number]
type Take={fps:number;anchors:Anchor[]}
type Assets={portrait:Anchor;master:Anchor;clips:Record<string,Take>}
type Player={video:HTMLVideoElement;track:Take;key:string}

function anchorAt({track,video}:Player):Anchor {
  const {fps,anchors}=track
  const i=Math.max(0,Math.min(anchors.length-1,Math.floor(video.currentTime*fps)))
  return anchors[i]
}

function mix(a:Anchor,b:Anchor,t:number):Anchor {
  return a.map((v,i)=>v+(b[i]-v)*t) as Anchor
}

function smooth(t:number){
  const x=Math.max(0,Math.min(1,t))
  return x*x*(3-2*x)
}

// Render the actual Ditto output over the matching generated take, registered
// in the eye coordinate frame. Keep the portrait's own head motion, blink,
// gaze and speech. Only position, rotation and uniform camera scale change.
function faceLayer(registration:Anchor) {
  const face=document.createElement('canvas')
  face.width=512
  face.height=640
  const c=face.getContext('2d')!
  const [x,y,width,angle]=registration
  const mask=c.createRadialGradient(257,222,0,257,222,242)
  mask.addColorStop(0,'black')
  mask.addColorStop(.68,'black')
  mask.addColorStop(.98,'transparent')
  return (ctx:CanvasRenderingContext2D,frame:HTMLCanvasElement,anchor:Anchor,w:number,h:number)=>{
    c.globalCompositeOperation='copy'
    c.drawImage(frame,0,0,512,640)
    c.globalCompositeOperation='destination-in'
    c.fillStyle=mask
    c.fillRect(0,0,512,640)
    const scale=anchor[2]*w/(width*512)
    ctx.save()
    ctx.translate(w*anchor[0],h*anchor[1])
    ctx.rotate(anchor[3]-angle)
    ctx.scale(scale,scale)
    ctx.drawImage(face,-512*x,-640*y)
    ctx.restore()
  }
}

export default function BodyStage({mode,clock,idle,live,wavTest}:{
  wavTest:boolean;mode:BodyMode;clock:RefObject<BodyClock>
  idle:RefObject<HTMLCanvasElement|null>;live:RefObject<HTMLCanvasElement|null>
}) {
  const canvas=useRef<HTMLCanvasElement>(null)
  const [note,setNote]=useState('')
  const [ready,setReady]=useState(false)
  useEffect(()=>{
    const output=canvas.current!
    const abort=new AbortController()
    const signal=abort.signal
    const players:Player[]=[]
    let raf=0
    const play=(p:Player)=>p.video.play().catch(()=>{
      if(!signal.aborted)setNote('동작 영상을 재생할 수 없어 기본 자세를 유지합니다.')
    })

    async function start(){
      setReady(false)
      setNote('')
      const master=new Image()
      master.src=root+'sera.png'
      const response=await fetch(root+'anchors.json',{signal})
      if(!response.ok)throw new Error('missing registration')
      const assets:Assets=await response.json()
      await master.decode()
      if(signal.aborted)return
      for(const [key,track] of Object.entries(assets.clips)){
        if(mode==='idle'&&key!=='idle')continue
        const video=document.createElement('video')
        video.muted=true
        video.playsInline=true
        video.loop=key==='idle'
        video.preload='auto'
        video.src=root+key+'.mp4'
        video.onerror=()=>{if(!signal.aborted)setNote('일부 동작 영상을 불러오지 못했습니다.')}
        players.push({video,track,key})
      }
      const breathing=players.find(p=>p.key==='idle')
      if(breathing)void play(breathing)
      const drawFace=faceLayer(assets.portrait)
      const ctx=output.getContext('2d',{alpha:false})!
      const edges=document.createElement('canvas')
      edges.width=2
      edges.height=24
      const edgeCtx=edges.getContext('2d')!
      const gesture=new GestureClock()
      let busy=false,failedTurn=-1,profile:GestureProfile|undefined
      const fallback='동작 예측 서버 연결 실패 · 음성 강세로 재생 중'
      if(mode==='learned'&&wavTest){
        setNote('고정 음성의 동작 예측 중')
        void referenceMotion(signal).then(result=>{
          if(signal.aborted)return
          profile=result
          setNote('GestureLSM · 동작 속도 제어')
        }).catch(()=>{if(!signal.aborted)setNote(fallback)})
      }
      function requestMotion(){
        const {audio,pts,turn}=clock.current
        if(wavTest){
          if(profile)profile.turn=turn
          return
        }
        if(busy||!audio||failedTurn===turn)return
        const input=audio.window(pts)
        if(!input)return
        busy=true
        if(profile?.turn!==turn)setNote('음성 동작 예측 중')
        const current=()=>!signal.aborted&&clock.current.audio===audio&&clock.current.turn===turn
        void inferMotion(input,turn,signal).then(result=>{
          if(!current())return
          profile=result
          setNote('GestureLSM · 동작 속도 제어')
        }).catch(()=>{
          if(!current())return
          failedTurn=turn
          profile=undefined
          setNote(fallback)
        }).finally(()=>{busy=false})
      }

      const h=1280,w=Math.round(h*master.width/master.height)
      output.height=h
      let prev=0,action:Player|undefined
      function tick(now:number){
        if(signal.aborted)return
        raf=requestAnimationFrame(tick)
        const playing=live.current?.classList.contains('visible')??false
        const frame=playing?live.current:idle.current
        if(!frame||(!playing&&!frame.dataset.painted)||now-prev<30)return
        const dt=Math.min(.10,(now-prev)/1000)
        if(!prev)setReady(true)
        prev=now
        if(mode==='learned')requestMotion()
        if(action?.video.ended||action?.video.error)action=undefined
        const available=players.filter(p=>p!==breathing&&p.video.readyState>=2&&!p.video.error)
        const {begin,speed,predicted}=gesture.update(mode,clock.current,playing,dt,available.map(p=>p.key),!!action,profile)
        if(begin){
          const selected=available.find(p=>p.key===begin)!
          action=selected
          selected.video.currentTime=0
          void play(selected).then(()=>{
            if(selected.video.paused&&action===selected)action=undefined
          })
        }
        // The studio extends to the sides of wide screens. Never stretch
        // the person, even when the control panel changes viewport height.
        const target=Math.max(w,Math.min(2400,Math.round(h*output.clientWidth/(output.clientHeight||h))))
        if(output.width!==target)output.width=target
        const side=(target-w)/2
        ctx.save()
        ctx.translate(side,0)
        let anchor=assets.master
        function paint(source:HTMLVideoElement|HTMLImageElement,alpha:number){
          ctx.globalAlpha=alpha
          const width=source instanceof HTMLVideoElement?source.videoWidth:source.naturalWidth
          const height=source instanceof HTMLVideoElement?source.videoHeight:source.naturalHeight
          if(side>0){
            edgeCtx.drawImage(source,0,0,24,height,0,0,1,24)
            edgeCtx.drawImage(source,width-24,0,24,height,1,0,1,24)
            ctx.drawImage(edges,0,0,1,24,-side,0,side+1,h)
            ctx.drawImage(edges,1,0,1,24,w-1,0,side+1,h)
          }
          ctx.drawImage(source,0,0,w,h)
        }
        if(breathing&&breathing.video.readyState>=2){
          paint(breathing.video,1)
          anchor=anchorAt(breathing)
        }else paint(master,1)
        let weight=0
        if(action&&action.video.readyState>=2){
          const {video}=action
          if(Math.abs(video.playbackRate-speed)>.025)video.playbackRate=speed
          // Generated takes start/end at rest. Finish the actual gesture
          // even when the last phoneme or a user interruption comes early.
          weight=smooth(Math.min(video.currentTime,video.duration-video.currentTime)/.23)
          paint(video,weight)
          anchor=mix(anchor,anchorAt(action),weight)
        }
        ctx.globalAlpha=1
        drawFace(ctx,frame,anchor,w,h)
        ctx.restore()
        output.dataset.clip=action?.key??'idle'
        output.dataset.weight=weight.toFixed(3)
        output.dataset.predicting=String(predicted)
      }
      raf=requestAnimationFrame(tick)
    }
    void start().catch(()=>{if(!signal.aborted)setNote('전신 자료를 불러오지 못해 얼굴 모드로 표시합니다.')})
    return ()=>{
      abort.abort()
      cancelAnimationFrame(raf)
      for(const {video} of players){
        video.pause()
        video.removeAttribute('src')
        video.load()
      }
    }
  },[mode,clock,idle,live,wavTest])
  return <>
    <canvas ref={canvas} className={'body-stage'+(ready?' active':'')} aria-label="세라 실사 전신"/>
    {note&&<div className="body-note" role="status">{note}</div>}
  </>
}
