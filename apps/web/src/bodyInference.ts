export type GestureProfile={turn:number;offset:number;energy:number[]}

// GestureLSM estimates SMPL-X joints, not pixels. Use movement of both arms
// to time an entire generated take. Never reshape hands or faces in 2D.
export function gestureProfile({poses,fps}:{poses:number[][];fps:number},offset:number,turn:number):GestureProfile {
  if(fps!==25||!Array.isArray(poses)||!poses.length||poses.length>225)throw new Error('motion length')
  const energy=poses.map((row,i)=>{
    if(!Array.isArray(row)||row.length!==66||!row.every(Number.isFinite))throw new Error('motion pose')
    if(!i)return 0
    let radians=0
    for(const joint of [16,17,18,19,20,21]){
      const p=3*joint,prev=poses[i-1]
      radians+=Math.hypot(row[p]-prev[p],row[p+1]-prev[p+1],row[p+2]-prev[p+2])
    }
    return Math.min(1,radians*fps/12)
  })
  return {energy,offset,turn}
}

export async function inferMotion(input:{offset:number;pcm:Int16Array},turn:number,signal:AbortSignal){
  const resp=await fetch('http://127.0.0.1:8766/motion',{
    method:'POST',body:input.pcm,headers:{'Content-Type':'application/octet-stream'},
    signal:AbortSignal.any([signal,AbortSignal.timeout(4000)]),credentials:'omit',redirect:'error',
  })
  if(!resp.ok)throw new Error('motion unavailable')
  const clip=gestureProfile(await resp.json(),input.offset,turn)
  if(clip.energy.length!==Math.ceil(input.pcm.length/640))throw new Error('motion timing')
  return clip
}

// The test fixture is known in advance. Send the same 16 kHz mono waveform
// in one request, independently of the Ditto video packet arrival times.
export async function referenceMotion(signal:AbortSignal){
  const response=await fetch('/api/test-audio',{signal})
  if(!response.ok)throw new Error('missing fixture')
  const ctx=new OfflineAudioContext(1,1,16000)
  const decoded=await ctx.decodeAudioData(await response.arrayBuffer())
  const pcm=Int16Array.from(decoded.getChannelData(0),v=>Math.round(v*32768))
  return inferMotion({pcm,offset:1},-1,signal)
}
