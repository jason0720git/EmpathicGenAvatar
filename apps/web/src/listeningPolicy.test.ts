import { expect, it } from 'vitest'
import { ListeningPolicy } from './listeningPolicy'

it('does not nod to silence; acknowledges accumulated speech and short pauses',()=>{
  const p=new ListeningPolicy()
  for(let t=0;t<5;t+=.04)expect(p.observe(t,0)).toBeNull()
  p.reset()
  for(let t=0;t<.8;t+=.04)expect(p.observe(t,.04)).toBeNull()
  const cues=[]
  for(let t=.8;t<1.3;t+=.04)cues.push(p.observe(t,0))
  expect(cues.filter(Boolean)).toEqual(['nod'])
})
it('spaces cues, emits at most one glance, resets stale input',()=>{
  const p=new ListeningPolicy(),events:{time:number;cue:string}[]=[]
  for(let t=0;t<20;t+=.04){const cue=p.observe(t,.04);if(cue)events.push({time:t,cue})}
  expect(events[0].cue).toBe('continuer')
  expect(events.filter(e=>e.cue==='glance')).toHaveLength(1)
  for(let i=1;i<events.length;i++)expect(events[i].time-events[i-1].time).toBeGreaterThanOrEqual(3.2)
  expect(p.observe(100,.04)).toBeNull()
  p.reset();expect(p.observe(101,.04)).toBeNull()
})

it('detects a brief pause only when speech resumes after at least 150 ms',()=>{
  for (const count of [2,4]) {
    const p=new ListeningPolicy()
    for (let i=0;i<=16;i++) expect(p.observe(i*.05,.04)).toBeNull()
    for (let i=1;i<=count;i++) expect(p.observe((16+i)*.05,0)).toBeNull()
    expect(p.observe((17+count)*.05,.04)).toBe(count===4?'nod':null)
  }
})

it('reports a busy head without queuing stale cues or alternating SERA continuers',()=>{
  const policy=new ListeningPolicy()
  const events=[]
  for(let t=0;t<10;t+=.04){
    const decision=policy.decide(t,.04,t<2)
    if(decision?.trigger==='speech_continuer')events.push([decision.kind,decision.gate])
  }
  expect(events).toEqual([['continuer','head_busy'],['continuer','allow']])
})

it('preserves a painted nod across turn reset and expires it at the SERA interval',()=>{
  const p=new ListeningPolicy()
  p.markNod(5)
  p.reset()
  expect(p.recentNodMs(5.6)).toBe(600)
  for(let t=5.2;t<7.2;t+=.04)expect(p.observe(t,.04)).toBeNull()
  expect(p.recentNodMs(7.2)).toBeUndefined()
})
