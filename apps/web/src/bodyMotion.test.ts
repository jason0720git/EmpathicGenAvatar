import {expect,it} from 'vitest'
import {GestureAudio,GestureClock,chooseTake,pcmLevel,speechLevel} from './bodyMotion'
import {gestureProfile} from './bodyInference'

it('waits for speech, respects active gestures, avoids repeats and keeps the tail quiet',()=>{
  expect(chooseTake(['a','b'],'a',()=>0)).toBe('b')
  expect(pcmLevel(new Float32Array(2))).toBe(0)
  const clock={turn:1,pts:0,levels:new Map([[1000,1],[1240,.8],[5200,.8]]),end:5680}
  const timer=new GestureClock()
  const step=(pts:number,busy=false)=>{
    clock.pts=pts
    return timer.update('random',clock,true,.04,['a','b'],busy).begin
  }
  expect(step(720)).toBeUndefined()
  const first=step(800)
  expect(first).toBeTruthy()
  expect(speechLevel(clock)).toBe(1)
  expect(step(1040,true)).toBeUndefined()
  expect(step(1240)).toBeUndefined()
  expect(step(5200)).toBeUndefined()
  clock.turn++
  expect(step(800)).not.toBe(first)
})

it('keeps inference windows bounded, PTS-aligned and flushes a partial last packet',()=>{
  const audio=new GestureAudio()
  audio.append(1000,new Int16Array(6400).fill(22))
  const w=audio.window(1000)!
  expect(w.offset).toBe(1)
  expect(w.pcm.length).toBe(6400)
  expect(audio.window(1000)).toBeUndefined()
  audio.append(1400,new Int16Array([31,11]))
  expect(audio.window(1000)).toBeUndefined()
  audio.ended=true
  expect(audio.window(1000)!.pcm.at(-1)).toBe(11)
  audio.append(1600,new Int16Array(160000))
  expect(audio.window(11600)!.pcm.length).toBe(9*16000)
})

it('extracts motion from arms only and rejects malformed model output',()=>{
  const row=Array(66).fill(0)
  const arm=row.slice(),camera=row.slice()
  arm[16*3]=1
  camera[0]=1
  const p=gestureProfile({fps:25,poses:[row,camera,arm]},1,2)
  expect(p.energy).toEqual([0,0,1])
  expect(()=>gestureProfile({fps:25,poses:[[1]]},1,2)).toThrow()
})

it('ignores stale predictions, falls back to beats and leaves listening in idle',()=>{
  const timer=new GestureClock()
  const clock={turn:7,pts:1000,levels:new Map([[1000,.8],[1320,.5]])}
  const step=()=>timer.update('learned',clock,true,.04,['a'],false,{turn:6,offset:1,energy:[1]})
  expect(step().begin).toBeUndefined()
  clock.pts=1320
  expect(step()).toMatchObject({predicted:false,begin:'a'})
  clock.turn++
  expect(timer.update('idle',clock,true,.04,['a'],false).begin).toBeUndefined()
})

it('keeps comforting turns gentle and never plays an extra gesture in the tail',()=>{
  const clock={turn:1,pts:1000,stance:'comfort' as const,end:6400,levels:new Map([[1000,.8],[5840,.9]])}
  const timer=new GestureClock()
  const step=()=>timer.update('beat',clock,true,.04,['both','palm','heart'],false)
  expect(step().begin).toBe('heart')
  clock.pts=5840
  expect(step().begin).toBeUndefined()
})
