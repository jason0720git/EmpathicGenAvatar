import {act} from 'react'
import {createRoot} from 'react-dom/client'
import {expect, it, vi} from 'vitest'
import {gestureFrames,rest} from './RigStudio'
import {LiveControls} from './LiveControls'

it('samples gestures on the frame clock without replacing the expression or gaze',()=>{
  const start={...rest,muscles:{eye_wide:1},gaze:{x:1,y:-1}}
  const blink=gestureFrames(start,'blink'),nod=gestureFrames(start,'nod')
  expect(blink).toHaveLength(7)
  expect(blink[3].closure).toBe(1)
  expect(blink[6]).toEqual(start)
  expect(nod).toHaveLength(17)
  expect(nod[8].head.pitch_deg).toBeGreaterThan(6.9)
  expect(nod[8].muscles).toEqual(start.muscles)
  expect(nod[8].gaze).toEqual(start.gaze)
  expect(start.head.pitch_deg).toBe(0)
})

it('hands the full calibrated target to a new WAV socket and sends gestures as one-shot events',async()=>{
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT',true)
  vi.stubGlobal('fetch',vi.fn(()=>new Promise(()=>{})))
  const host=document.createElement('div'),root=createRoot(host)
  const socket=Object.assign(new EventTarget(),{readyState:1,send:vi.fn()})
  const value={...rest,muscles:{brow_inner_up:.8}}
  try{
    await act(async()=>root.render(<LiveControls socket={socket as unknown as WebSocket} displayedPts={()=>0} rig={value}/>))
    const click=async(label:string)=>act(async()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent===label)!.click())
    await click('한 번 깜빡이기')
    await click('한 번 끄덕이기')
    await click('자동 동작으로 복귀')
    expect(socket.send.mock.calls.map(([x])=>JSON.parse(x))).toEqual([
      {type:'control',seq:1,head:value.head,gaze:value.gaze,muscles:value.muscles,lock_head:true},
      {type:'control',seq:2,gesture:'blink'},
      {type:'control',seq:3,gesture:'nod'},
      {type:'control.reset',seq:4}
    ])
  }finally{await act(async()=>root.unmount());vi.unstubAllGlobals()}
})
