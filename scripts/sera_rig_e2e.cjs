// Real browser + existing TRT10 worker, fixed WAV only. No live input or Realtime API.
const {chromium} = require('playwright')
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const cog = process.env.RIG_METHOD === 'cog'
const output = path.resolve(process.env.RIG_OUTPUT || 'artifacts/ditto-rig-browser')
fs.mkdirSync(output,{recursive:true})

;(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true,args:['--autoplay-policy=no-user-gesture-required']})
  const page=await browser.newPage({viewport:{width:1440,height:950}})
  const errors=[],sent=[],events=[],timing=[],turns=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.on('request',r=>{
    if(r.method()==='POST'&&r.url().endsWith('/turns'))turns.push(Boolean(r.postDataJSON()?.cog))
    if(r.method()==='POST'&&r.url().includes('/api/telemetry/turn'))timing.push(r.postDataJSON())
  })
  await page.addInitScript(()=>{
    window.rigCommands=[]
    const send=WebSocket.prototype.send
    WebSocket.prototype.send=function(payload){
      if(typeof payload==='string'&&payload.includes('control')){
        window.rigCommands.push({seq:JSON.parse(payload).seq,at:performance.now(),
          pts:Number(document.querySelector('canvas.rendered-avatar-video')?.dataset.ptsMs??-1)})
      }
      return send.call(this,payload)
    }
  })
  page.on('websocket',ws=>{
    ws.on('framesent',({payload})=>{if(typeof payload==='string'&&payload.includes('control'))sent.push(JSON.parse(payload))})
    ws.on('framereceived',({payload})=>{if(typeof payload==='string')events.push(JSON.parse(payload))})
  })
  const button=name=>page.getByRole('button',{name,exact:true})
  const shot=name=>page.screenshot({path:path.join(output,name+'.png'),fullPage:true})
  const ready=()=>page.getByText('반영 완료',{exact:true}).waitFor()
  const slide=async(name,key)=>{
    const response=page.waitForResponse(r=>r.url().endsWith('/rig')&&r.ok())
    await page.getByRole('slider',{name,exact:true}).press(key)
    await response
    await ready()
  }
  try{
    await page.goto((process.env.TEST_URL||'http://localhost:4173')+'/?mode=rig'+(cog?'&rig=cog':''))
    await ready()
    if(cog){
      await page.getByText('인물별 보정 계수 보기',{exact:true}).waitFor()
      await page.getByText('기존 Ditto · 동일 입력',{exact:true}).waitFor()
      if (process.env.RIG_REVIEW === '1') {
        await button('Unity 비교 영상').click()
        const modal=page.getByRole('dialog')
        for (const clip of ['Nala-SERA-Ditto','Nala-Combined','Seoyeon-Combined','Doyun-Combined','Hana-Combined']){
          await modal.getByRole('combobox').selectOption(clip)
          await page.waitForFunction(key=>{
            const video=document.querySelector('dialog video')
            return video.currentSrc.endsWith(key+'.mp4') && video.readyState>=2
          },clip)
          await button('다음 프레임').click()
          await page.waitForFunction(()=>document.querySelector('dialog video').currentTime>=.04)
          await button('이전 프레임').click()
          await page.waitForFunction(()=>document.querySelector('dialog video').currentTime<.04)
        }
        await shot('review')
        await button('닫기').click()
        if(process.env.RIG_SPEECH==='1'){
          await button('발화 비교').click()
          const speech=page.getByRole('dialog',{name:'GenAva-Video · SERA 발화 비교 영상'})
          await speech.getByLabel('재생 속도').selectOption('0.5')
          await button('답변 3').click()
          const player=speech.locator('video')
          await page.waitForFunction(()=>document.querySelector('dialog[open] video')?.currentTime>1)
          const anchor=await player.evaluate(v=>v.currentTime)
          for(const mode of ['control','calibrated']){
            await speech.getByLabel('발화 비교 방식').selectOption(mode)
            for(const actor of ['Nala','Seoyeon','Doyun','Hana']){
              const clip=actor+(mode==='control'?'-Policy':'-Calibration')
              await speech.getByLabel('비교 영상 선택').selectOption(actor+'-Policy')
              await page.waitForFunction(({clip,anchor})=>{
                const v=document.querySelector('dialog[open] video')
                return v.currentSrc.endsWith(clip+'.mp4')&&v.readyState>=2&&v.paused&&!v.muted&&
                  Math.abs(v.currentTime-anchor)<.04&&v.playbackRate===.5
              },{clip,anchor})
            }
          }
          await player.evaluate(async v=>{v.muted=true;await v.play()})
          await page.waitForFunction(anchor=>document.querySelector('dialog[open] video').currentTime>anchor+.2,anchor)
          await button('다음 프레임').click()
          await shot('speech')
          await button('닫기').click()
        }
      }
    }
    await button('기쁨').click()
    await ready()
    await shot('joy')
    await slide('좌우 시선','Home')
    await slide('눈 감기','End')
    await shot('closed')
    await slide('눈 감기','Home')
    await button('눈 확대').click()
    await shot('left')
    await button('눈 확대').click()
    await button('한 번 깜빡이기').click()
    await page.getByText(/동작 준비 중|재생 중/).first().waitFor()
    await ready()
    await button('이 설정으로 WAV 테스트 →').click()
    await page.locator('.live-controls summary').first().click()
    await button('SERA 설정으로 생성·재생').click({timeout:90000})
    // A fresh motion revision rebuilds all six local idle clips before the first WAV.
    await page.waitForFunction(()=>Number(document.querySelector('canvas.rendered-avatar-video')?.dataset.ptsMs)>200,
      undefined,{timeout:90000})
    await page.evaluate(()=>{
      window.rigFrames=[]
      const canvas=document.querySelector('canvas.rendered-avatar-video')
      const read=()=>{
        if(!canvas.isConnected)return
        const pts=Number(canvas.dataset.ptsMs)
        if(pts>=0&&window.rigFrames.at(-1)?.pts!==pts)
          window.rigFrames.push({pts,src:canvas.toDataURL('image/jpeg',.94).split(',')[1],at:performance.now()})
        requestAnimationFrame(read)
      }
      read()
    })
    const at=pts=>page.waitForFunction(p=>Number(document.querySelector('canvas.rendered-avatar-video')?.dataset.ptsMs)>=p,pts)
    await at(1200)
    await button('한 번 깜빡이기').click()
    await at(2200)
    await button('한 번 끄덕이기').click()
    await at(3200)
    await page.getByRole('slider',{name:'시선 좌우',exact:true}).press('End')
    await at(4400)
    await button('자동 동작으로 복귀').click()
    await page.locator('canvas.rendered-avatar-video').waitFor({state:'detached',timeout:60000})
    const frames=await page.evaluate(()=>window.rigFrames)
    for(const frame of frames){
      fs.writeFileSync(path.join(output,frame.pts+'.jpg'),Buffer.from(frame.src,'base64'))
      delete frame.src
    }
    fs.writeFileSync(path.join(output,'frames.json'),JSON.stringify(frames))
    const commands=await page.evaluate(()=>window.rigCommands)
    for (const c of commands){
      const start=events.find(e=>e.type==='control.applied'&&e.seq===c.seq)?.pts_ms
      const frame=frames.find(f=>f.pts>=start)
      if(c.pts>=0&&frame)c.displayMs=Math.round(frame.at-c.at)
    }
    fs.writeFileSync(path.join(output,'commands.json'),JSON.stringify(commands))
    assert.deepEqual(turns,[cog])
    assert(sent[0]?.lock_head)
    assert(sent[0]?.muscles?.mouth_smile>0 && sent[0]?.gaze?.x===-1)
    assert(sent.length>=5 && sent.every(c=>events.some(e=>e.type==='control.applied'&&e.seq===c.seq)))
    assert(!events.some(e=>e.type==='control.error'))
    assert(!errors.length)
    console.log('Displayed',frames.length,'commands',sent.length)
  }catch(e){
    await shot('failure')
    throw e
  }finally{
    fs.writeFileSync(path.join(output,'report.json'),JSON.stringify({errors,sent,events,timing},null,2))
    await browser.close()
  }
})().catch(e=>{console.error(e);process.exitCode=1})
