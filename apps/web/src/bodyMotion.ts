import type {MotionPlan} from './types'
import type {GestureProfile} from './bodyInference'

export type BodyMode = 'portrait' | 'idle' | 'random' | 'beat' | 'learned'
export const modes = {portrait:'얼굴', idle:'전신 · 대기만', random:'전신 · 무작위 설명', beat:'전신 · 음성 강세', learned:'전신 · 동작 예측 (실험)'}
export type BodyClock = Partial<Pick<MotionPlan,'stance'|'expression'>> & {pts:number;levels:Map<number,number>;turn:number;end?:number;audio?:GestureAudio}

export function pcmLevel(samples:Float32Array){
  let energy=0
  for (const sample of samples) energy+=sample*sample
  return Math.min(1,Math.sqrt(energy/Math.max(samples.length,1))*9)
}

// 16 kHz mono PCM from the avatar playback socket only. Keep the latest
// nine seconds, limited to the time about to be played in the browser.
export class GestureAudio {
  private chunks:{start:number;pcm:Int16Array}[]=[]
  private used=-1
  ended=false

  append(pts:number,pcm:Int16Array){
    this.chunks.push({start:pts*16,pcm})
    while(this.chunks.length>1&&this.chunks[1].start<pts*16-16000*15)this.chunks.shift()
  }

  window(pts:number){
    if(!this.chunks.length)return
    // Don't let a fast server push the model past the current playhead.
    const last=this.chunks[this.chunks.length-1]
    const tail=last.start+last.pcm.length
    const end=Math.min(tail,Math.max(1000,pts)*16+96000)
    const done=this.ended&&end===tail
    const start=Math.max(this.chunks[0].start,end-144000)
    if(end<=start||end<=this.used||(!done&&end-Math.max(start,this.used)<6400))return
    this.used=end
    const pcm=new Int16Array(end-start)
    for(const chunk of this.chunks){
      const a=Math.max(start,chunk.start),b=Math.min(end,chunk.start+chunk.pcm.length)
      if(b>a)pcm.set(chunk.pcm.subarray(a-chunk.start,b-chunk.start),a-start)
    }
    this.chunks=this.chunks.filter(c=>c.start+c.pcm.length>start)
    return {offset:start/1000/16,pcm}
  }
}


export function chooseTake(available:string[],previous:string,random=Math.random){
  const pool=available.length>1?available.filter(key=>key!==previous):available
  return pool[Math.floor(random()*pool.length)]
}

function selectGesture(clock:BodyClock,takes:string[],previous:string,energetic:boolean){
  // Explain softly in ordinary conversation. Don't point at someone who
  // needs reassurance, or repeatedly make the same emphatic gesture.
  const gentle=clock.stance==='comfort'||clock.stance==='steady'||clock.expression==='sad'||clock.expression==='fear'
  const lively=clock.stance==='celebrate'||clock.stance==='surprise'||energetic
  const priority=gentle?['heart','welcome']:lively?['both','welcome','heart']:['welcome','heart','both']
  return priority.find(key=>takes.includes(key)&&key!==previous)??chooseTake(takes,previous)
}

export function speechLevel({pts,levels}:BodyClock){
  let peak=0
  for(let t=pts;t<=pts+200;t+=40)peak=Math.max(peak,levels.get(t)??0)
  return peak
}

// Wait for actual audible media before gesturing. Never restart an unfinished
// take at every syllable. Keep time to reach the natural resting pose.
export class GestureClock {
  private turn=-1
  private next=0
  private previous=''
  private speed=1

  update(mode:BodyMode,clock:BodyClock,playing:boolean,dt:number,takes:string[],busy:boolean,
         profile?:GestureProfile) {
    if(clock.turn!==this.turn){
      this.turn=clock.turn
      this.next=800
    }
    const {pts,turn}=clock
    const volume=playing?speechLevel(clock):0
    const predicted=mode==='learned'&&profile?.turn===turn
    const i=predicted?Math.max(0,Math.round((pts*.001-profile.offset)*25)):0
    const level=predicted?Math.max(0,...profile.energy.slice(i,i+8)):volume
    const target=mode==='random'?1:.85+level*.20
    this.speed+=(target-this.speed)*(1-Math.exp(-dt/.35))
    const waiting=mode==='learned'&&!predicted&&pts<1250
    let begin:string|undefined
    const finishing=clock.end!==undefined&&clock.end-pts<1450
    if(!busy&&!finishing&&mode!=='idle'&&volume>.085&&pts>=this.next&&!waiting&&takes.length){
      begin=this.previous=mode==='random'?chooseTake(takes,this.previous)
        :selectGesture(clock,takes,this.previous,predicted&&level>.7)
      this.next=pts+4800
    }
    return {begin,speed:this.speed,predicted}
  }
}
