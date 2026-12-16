import { describe, expect, it } from 'vitest'
import { companionState, type CompanionMove, type CompanionStance } from './companionFace'
import { NaturalMotion } from './naturalMotion'
import { SeraPolicy } from './seraPolicy'
import type { MotionFrame } from './types'

const base: MotionFrame = {turn_id:'turn-1',pts_ms:0,weights:{jawOpen:.37,mouthPucker:.7,tongueOut:.18,mouthSmileLeft:.9},
  head:{pitch:0,yaw:0,roll:0},speech_energy:.4}

function semantic(move: CompanionMove, stance: CompanionStance, confidence=.9): MotionFrame {
  return {...base,behavior:{source:'llm_tool_call',move,stance,confidence,intensity:1,emotion:'happy'}}
}

describe('SERA captured-voice and reply nods', () => {
  it('requires real captured voice and elapsed pause, then runs one bounded neck stroke', () => {
    const policy = new SeraPolicy()
    const sample = (t: number) => policy.sample(base,t,false,true,0,0).diagnostics
    for (let i=0; i<50; i++) policy.observeVoice(i/20,.05,false)
    expect(sample(2.5).nod_grants).toBe(0)
    for (let i=50; i<64; i++) policy.observeVoice(i/20,.05,true)
    for (let i=64; i<70; i++) policy.observeVoice(i/20,.05,false)
    expect(sample(3.45).nod_grants).toBe(0)
    policy.observeVoice(3.5,.05,false)
    expect(sample(3.5)).toMatchObject({nod_cue:'short_pause',nod_cycles:1,nod_pitch_deg:0})
    expect(sample(3.625).nod_pitch_deg).toBeCloseTo(2.5,5)
    expect(sample(3.76).nod_pitch_deg).toBe(0)
    expect(policy.drainEvents().map(event=>event.event)).toEqual(expect.arrayContaining(['nod_gate','nod_requested','nod_motion_start','nod_motion_end']))
    expect(policy.drainEvents()).toEqual([])
  })

  it('uses 1.6 s and 6 s for continuers, uses a soft double each time, and shares the cooldown with receipts', () => {
    const policy=new SeraPolicy()
    const sample=(t:number)=>policy.sample(base,t,false,true,0,0).diagnostics
    for(let i=0;i<31;i++) policy.observeVoice(i*.05,.05,true)
    expect(sample(1.5).nod_grants).toBe(0)
    policy.observeVoice(1.55,.05,true)
    expect(sample(1.75)).toMatchObject({nod_cue:'speech_continuer',nod_cycles:2})
    expect(sample(1.75).nod_pitch_deg).toBeCloseTo(5)
    expect(sample(1.98).nod_pitch_deg).toBe(0)
    expect(sample(2.21).nod_pitch_deg).toBeCloseTo(4.1)
    expect(policy.requestNod(2.51,'spoken_receipt')).toBe(false)
    for(let i=32;i<151;i++) policy.observeVoice(i*.05,.05,true)
    expect(sample(7.5).nod_grants).toBe(1)
    for(let i=151;i<154;i++) policy.observeVoice(i*.05,.05,true)
    expect(sample(7.65)).toMatchObject({nod_cycles:2,nod_grants:2})
    policy.endListeningTurn()
    expect(policy.requestNod(9,'spoken_receipt')).toBe(false)
    expect(policy.requestNod(10,'spoken_receipt')).toBe(true)
    expect(sample(10.2)).toMatchObject({nod_cue:'spoken_receipt',nod_cycles:1,nod_grants:3})
  })

  it('forgets voice on gaps and invalid chunk sizes, and never treats an old pause as a new turn', () => {
    const policy=new SeraPolicy()
    for(let i=0;i<15;i++) policy.observeVoice(i/20,.05,true)
    for(let i=0;i<50;i++) policy.observeVoice(2+i/20,.05,false)
    expect(policy.sample(base,4.5,false,true,0,0).diagnostics).toMatchObject({nod_grants:0,voiced_s:0})
    policy.observeVoice(5,.4,true)
    expect(policy.sample(base,5,false,true,0,0).diagnostics.pause_s).toBe(0)
  })

  it('applies manual nod even with dynamics off, restores exact pose, ignores the same LLM cue after receipt', () => {
    const motion = new NaturalMotion()
    motion.requestNod(1,'manual')
    const peak=motion.apply(base,1.55,false,false)
    expect(peak.head).toEqual({pitch:15,yaw:0,roll:0})
    expect(peak.weights).toBe(base.weights)
    expect(motion.apply(base,2.11,false,false)).toBe(base)
    motion.resetPolicy()
    motion.requestNod(3,'spoken_receipt')
    const f = {...semantic('acknowledge','comfort'),pts_ms:600}
    f.behavior!.nod=true
    motion.apply(f,3.6,true)
    expect(motion.apply(f,6,true).natural_motion?.policy?.nod_grants).toBe(1)
  })

  it('cancels a running gesture on interruption and preserves the inter-gesture interval', () => {
    const motion=new NaturalMotion()
    motion.requestNod(1,'manual')
    motion.apply(base,1.3,false)
    motion.cancelTurn()
    expect(motion.apply(base,1.4,false).natural_motion?.policy?.nod_phase).toBe('idle')
    expect(motion.drainPolicyEvents().some(row=>row.event==='nod_cancelled')).toBe(true)
    expect(motion.requestNod(1.5,'spoken_receipt')).toBe(false)
    expect(motion.requestNod(3.2,'spoken_receipt')).toBe(true)
  })
})

describe('SERA semantic trajectories', () => {
  it('resolves the 4 plain moves and 5 colored stances, prioritizing boundaries and repairs', () => {
    expect((['acknowledge','answer','clarify','reflect'] as const).map(m=>companionState(m,'plain')))
      .toEqual(['AttunedListening','RoutineInformation','ExploratoryInquiry','PerspectiveReflection'])
    expect((['comfort','steady','encourage','celebrate','surprise'] as const).map(s=>companionState('answer',s)))
      .toEqual(['CompassionateComfort','GroundingSupport','CollaborativeEmpowerment','SharedPositive','SharedSurprise'])
    expect(companionState('protect','celebrate')).toBe('SafetyBoundary')
    expect(companionState('repair','surprise')).toBe('RelationshipRepair')
  })

  it('attacks and releases per turn, responds to prosody, and carries the same resting style through listening', () => {
    const policy=new SeraPolicy()
    const f=semantic('clarify','comfort')
    expect(policy.sample(f,10,true,true,0,0).weights?.browInnerUp).toBe(0)
    const peak=policy.sample(f,10.75,true,true,0,0)
    expect(peak.weights!.browInnerUp).toBeGreaterThan(.1)
    const rest=policy.sample(f,13,true,true,0,0)
    expect(rest.weights!.browInnerUp).toBeLessThan(peak.weights!.browInnerUp)
    expect(policy.sample(f,13,true,true,1,0).weights!.browInnerUp).toBeGreaterThan(rest.weights!.browInnerUp)
    expect(policy.sample(f,13,true,true,0,1).weights!.browInnerUp).toBeLessThan(rest.weights!.browInnerUp)
    const last = policy.sample(f,13.1,true,true,0,0)
    const idle=policy.sample({...base,turn_id:'idle'},13.5,false,true,1,0)
    expect(idle.weights).toEqual(last.weights)
    expect(policy.sample({...base,turn_id:'idle'},14,false,true,1,0).weights!.browInnerUp).toBeLessThan(last.weights!.browInnerUp)
    expect(policy.sample({...base,turn_id:'idle'},15.3,false,true,1,0).weights).toBeNull()
    expect(idle.diagnostics.seed).toBe(peak.diagnostics.seed)
    expect(policy.sample({...f,turn_id:'next'},16,true,true,0,0).diagnostics.seed).not.toBe(peak.diagnostics.seed)
    const replay=new SeraPolicy()
    expect(replay.sample(f,40,true,true,0,0).diagnostics.seed).toBe(peak.diagnostics.seed)
    expect(replay.sample(f,40.75,true,true,0,0).weights).toEqual(peak.weights)
  })

  it('guards smiles for care, safety and low confidence while preserving A2F, manual emotion and eyelids', () => {
    for(const [move,stance,confidence,state] of [
      ['clarify','comfort',.9,'CompassionateComfort'],['repair','celebrate',.9,'RelationshipRepair'],
      ['protect','celebrate',.9,'SafetyBoundary'],['answer','celebrate',.61,'LowConfidence'],
    ] as const) {
      const motion=new NaturalMotion()
      const f=semantic(move,stance,confidence)
      motion.apply(f,0,true)
      const r=motion.apply(f,.65,true)
      expect(r.natural_motion!.policy!.state).toBe(state)
      expect(r.weights.mouthSmileLeft).toBe(0)
      expect(r.weights.jawOpen).toBe(.37)
      expect(r.weights.mouthPucker).toBe(.7)
      expect(r.weights.tongueOut).toBe(.18)
      const lids = Array.from({length:150}, (_,i)=>motion.apply(f,.65+i/100,true).weights)
      expect(Math.max(...lids.map(w=>w.eyeBlinkLeft))).toBeGreaterThan(.9)
      expect(lids.every(w=>!w.eyeBlinkLeft || w.eyeWideLeft<=1-w.eyeBlinkLeft)).toBe(true)
      const manual=motion.apply({...base,source:'nvidia_a2f+manual_expression',behavior:{emotion:'happy'}},2.9,true)
      expect(manual.natural_motion!.policy!.state).toBe('ManualEmotion')
      expect(manual.weights.mouthSmileLeft).toBeGreaterThan(0)
    }
  })

  it('uses inclusive .62 confidence threshold and logs once per decision', () => {
    const policy=new SeraPolicy()
    const f=semantic('answer','celebrate',.62)
    for(let i=0;i<50;i++) policy.sample(f,i/25,true,true,0,0)
    expect(policy.drainEvents().map(e=>e.event)).toEqual(['semantic_gate','expression_start'])
    expect(policy.sample(f,2,true,true,0,0).weights!.mouthSmileLeft).toBeGreaterThan(0)
    expect(policy.sample({...f,behavior:{...f.behavior,intensity:0}},2,true,true,0,0).weights!.mouthSmileLeft).toBe(0)
  })
})

it('reserves one receipt only for eligible openings, suppresses late nod flags', () => {
  for (const [move,stance,allowed] of [
    ['answer','plain',false],['acknowledge','steady',false],['repair','celebrate',false],
    ['protect','plain',false],['acknowledge','plain',true],['reflect','encourage',true],
  ] as const) {
    const policy = new SeraPolicy()
    const f = semantic(move,stance)
    f.behavior!.nod = true
    expect(policy.receiveReply(1,f)).toBe(allowed)
    expect(policy.sample(f,1.31,true,true,0,0).diagnostics.nod_pitch_deg).toBeCloseTo(allowed?7:0)
    expect(policy.sample({...f,pts_ms:3000},4,true,true,0,0).diagnostics.nod_grants).toBe(allowed?1:0)
  }
})

it('releases surprise once and reuses a style when the same turn changes stance', () => {
  const policy = new SeraPolicy()
  const f = semantic('reflect','surprise')
  const first = policy.sample(f,0,true,true,0,0)
  expect(policy.sample(f,.35,true,true,0,0).weights!.eyeWideLeft).toBeGreaterThan(.3)
  expect(policy.sample(f,1.5,true,true,1,0).weights!.eyeWideLeft).toBe(0)
  const next = policy.sample(semantic('answer','celebrate'),1.6,true,true,0,0)
  expect(next.diagnostics.seed).toBe(first.diagnostics.seed)
  expect(policy.sample(semantic('answer','celebrate'),2.3,true,true,0,0).weights!.mouthSmileLeft).toBeGreaterThan(.75)
  policy.observeVoice(2.31,.02,true)
  expect(policy.sample({...base,turn_id:'idle'},2.32,false,true,0,0).weights).toBeNull()
})
