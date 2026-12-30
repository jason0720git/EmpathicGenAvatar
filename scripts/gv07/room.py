"""Self-contained local conversation surface."""

HTML = r"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>07 · 유나와 대화하기</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#152e32;background:#f6f5ef;font:15px/1.55 'Malgun Gothic',sans-serif;word-break:keep-all}main{max-width:1020px;margin:auto;padding:0 30px 24px}header,footer,.line,form,.buttons{display:flex;align-items:center;gap:9px}header,footer,.line{justify-content:space-between}header{height:78px;border-bottom:1px solid #cccfc6;margin-bottom:25px}header b{font:700 22px Georgia;letter-spacing:-1px}small,output,footer{font:12px/1.6 Consolas,monospace;color:#516868}header i{display:inline-block;background:#db643d;height:14px;width:14px;border-radius:50%;box-shadow:6px 0 #efa785;margin-right:14px}
section{display:grid;grid-template-columns:46% 1fr;gap:5%}figure{position:relative;overflow:hidden;border-radius:27px;margin:0;align-self:start;background:#183739}canvas{width:100%;display:block}figcaption{position:absolute;top:17px;left:18px;color:white;background:#143130de;padding:7px 13px;border-radius:20px;font-size:13px}figcaption:before{content:'●';color:#8deaac;margin-right:7px}#sub{position:absolute;bottom:16px;padding:10px 16px;left:5%;width:90%;text-align:center;background:#0a2429ca;color:#fff;border-radius:12px}#sub:empty{display:none}article{min-width:0;display:flex;flex-direction:column;padding:7px 0}h1{margin:3px 0;font-size:29px;letter-spacing:-1.4px}p{margin:4px 0 12px;color:#526765;font-size:14px}button,input{font:inherit;border:1px solid #c8d1cc;color:inherit;border-radius:13px;padding:10px 14px;background:#fff}button{cursor:pointer;font-weight:600;font-size:14px}button:hover,button:focus-visible{border-color:#117462;background:#e6efe7}button:disabled{opacity:.46;cursor:default}button.dark{background:#15554d;color:white;border-color:transparent}button.dark:hover{background:#0e403a}#stop{color:#a23418;background:#ffede5;border-color:#f3c8b6}form input{min-width:0;flex:1}#chat{height:190px;flex:1 1 175px;overflow:auto;padding:5px 0;margin-bottom:13px}#chat div{background:#e3e9e3;width:fit-content;max-width:88%;padding:10px 14px;margin:6px 0;border-radius:17px 17px 17px 3px;overflow-wrap:anywhere}#chat .me{margin-left:auto;background:#204e49;color:white;border-radius:17px 17px 3px 17px}.buttons{flex-wrap:wrap;margin-top:10px}#quick button,#actions button{padding:6px 11px;border-radius:30px;font-size:13px;background:transparent}#quick button:hover,#actions button:hover{background:white}aside{border-top:1px solid #cccfc6;margin-top:18px;padding-top:15px}input[type=range]{flex:1;min-width:50px;padding:0;accent-color:#117462}footer{margin-top:21px;padding-top:12px;border-top:1px solid #cccfc6}#hint{color:#9e3a22;font-size:13px}#mic.on{background:#af421e;color:white}#actions{margin-top:12px}.line button{padding:4px 8px;font-size:12px}
@media(max-width:720px){main{padding:0 15px 24px}header{height:52px;margin-bottom:13px}section{display:block}figure{width:min(100%,39vh);margin:auto;border-radius:18px}h1{font-size:21px}article{padding-top:11px}article>small,article>p{display:none}#chat{flex:0 0 96px;font-size:14px;margin-bottom:6px}#chat div{padding:6px 10px}button{padding:8px 11px}#sub{font-size:13px;bottom:8px}#quick{gap:5px}#quick button{font-size:12px}footer{font-size:10px}}
</style>
<main><header><b><i></i>GenAva</b><small>MAIN　 /　 VIDEO LAB　 07</small></header>
<section><figure><canvas id="face" width="320" height="400"></canvas><figcaption id="state">07 준비 중</figcaption><div id="sub"></div></figure>
<article><small>SESSION 07　·　한국어</small><h1>유나와 대화하기</h1><p>짧게 말하거나 입력해 보세요. 대답 도중에 끼어들 수도 있어요.</p>
<div id="chat" role="log"></div><div id="hint" role="status"></div>
<form><input id="text" placeholder="메시지를 입력하세요" maxlength="160" aria-label="메시지" autocomplete="off"><button class="dark" id="send">보내기</button></form>
<div class="buttons"><button id="mic">마이크 켜기</button><button id="stop">■ 말 끊기</button><output id="meter"></output></div>
<div class="buttons" id="quick"><button>면접에 합격했어요!</button><button>내일 발표가 걱정돼요</button><button>반가워요</button></div>
<aside><div class="line"><b>고개 들기</b><input id="lift" type="range" min="0" max="14" value="10" aria-label="고개 들기"><output id="angle">10°</output><button id="orig">원본</button><button id="reset">추천</button></div>
<div class="buttons" id="actions"><button data-g="greeting">미소 인사</button><button data-g="ack">끄덕임</button><button data-g="welcome">환영</button><button data-g="celebrate">축하</button><button data-g="concern">걱정</button><button data-g="recall">회상</button></div></aside>
</article></section><footer><span>07　 /　 DITTO · TRT　 /　 25 FPS</span><span>로컬 대화 · 마이크는 켰을 때만 작동</span></footer></main>
<script>
const $=id=>document.getElementById(id), ws=new WebSocket('ws://'+location.host+'/live'), ctx=$('face').getContext('2d')
const labels={greeting:'미소 인사',ack:'끄덕임',celebrate:'축하',concern:'걱정',welcome:'환영',recall:'회상',consider:'생각',neutral:'경청'}
let audio,at=0,epoch=0,pending=false,sources=new Set(),frames=[],last='',count=0,waiting=false
function ready(){audio??=new AudioContext({sampleRate:16000});audio.resume()}
function post(data){if(ws.readyState===1)ws.send(JSON.stringify(data))}
function bubble(t,me=false){let d=document.createElement('div');d.textContent=t;if(me)d.className='me';$('chat').append(d);$('chat').scrollTop=$('chat').scrollHeight}
function clear(){for(let a of sources){try{a.stop()}catch{}}sources.clear();for(let f of frames){if(f.msg){f.img=f.alt;f.msg=''}}last='';$('sub').textContent='';$('state').textContent='경청'}
function command(data){if(ws.readyState!==1)return;ready();clear();pending=true;waiting=!!(data.text||data.pcm);$('hint').textContent='';if(data.text)bubble(data.text,true);post(data)}
$('stop').onclick=()=>command({stop:true})
document.querySelector('form').onsubmit=e=>{e.preventDefault();let t=$('text').value.trim();if(t){command({text:t});$('text').value=''}}
for(let b of $('quick').children)b.onclick=()=>command({text:b.textContent})
for(let b of $('actions').children)b.onclick=()=>post({gesture:b.dataset.g})
function lift(v){$('lift').value=v;$('angle').textContent=v+'°';post({lift:+v})}
$('lift').oninput=e=>lift(e.target.value);$('orig').onclick=()=>lift(0);$('reset').onclick=()=>lift(10)
const clock=()=>performance.now()/1000
ws.onmessage=e=>{
 const d=JSON.parse(e.data)
 if(d.error){$('hint').textContent=d.error;waiting=false;return}
 if(d.reset!==undefined){epoch=d.reset;pending=false;clear();return}
 if(!d.frames&&(pending||d.epoch!==epoch))return
 if(d.heard){bubble(d.heard,true);return}
 const now=clock()
 if(!at||at>now+1.25)at=now+.32;else if(at<now)at=now+.025
 const start=at
 let block=new Float32Array(d.frames.length*640)
 d.frames.forEach(([i,jpg,pcm,msg,g,closed,turn],k)=>{
  const img=new Image();img.src='data:image/jpeg;base64,'+jpg
  let alt=null
  if(closed===2)alt=img;else if(closed){alt=new Image();alt.src='data:image/jpeg;base64,'+closed}
  const drop=msg&&(pending||turn!==epoch)
  if(drop)msg=''
  frames.push({i,img:drop?alt:img,alt,msg,g,t:at});at+=.04
  if(msg){let bytes=Uint8Array.from(atob(pcm),x=>x.charCodeAt(0));block.set(Float32Array.from(new Int16Array(bytes.buffer),v=>v/32768),640*k)}
 })
 if(audio&&block.some(v=>v!==0)){
  const node=audio.createBufferSource();node.buffer=audio.createBuffer(1,block.length,16000);node.buffer.copyToChannel(block,0);node.connect(audio.destination);sources.add(node);node.onended=()=>sources.delete(node);node.start(audio.currentTime+Math.max(0,start-clock()))
 }
}
function show(){
 let f
 while(frames.length&&frames[0].t<=clock()&&(!frames[0].img||frames[0].img.complete)){let q=frames.shift();if(q.img)f=q}
 if(f){ctx.drawImage(f.img,0,0);$('face').dataset.frame=f.i
 if(f.msg&&f.msg!==last){bubble(f.msg);waiting=false}
 last=f.msg;$('sub').textContent=f.msg
 $('state').textContent=(f.msg?'발화 중':waiting?'답변 준비 중':'경청 중')+(f.g!=='neutral'?' · '+labels[f.g]:'')
 $('meter').textContent='연결됨';count++}
 requestAnimationFrame(show)
}
show()
window.addEventListener('pagehide',()=>{off();ws.close()});ws.onclose=()=>{clear();off();$('state').textContent='연결 종료';$('hint').textContent||='새로고침으로 다시 연결하세요.'}
let input,processor,stream,active=false,chunks=[],silence=0,loud=0
function off(){processor?.disconnect();input?.disconnect();stream?.getTracks().forEach(t=>t.stop());stream=null;active=false;chunks=[];loud=silence=0;$('mic').className='';$('mic').textContent='마이크 켜기'}
$('mic').onclick=async()=>{
 if(stream){off();return}
 ready()
 try{
 stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true}})
 input=audio.createMediaStreamSource(stream);processor=audio.createScriptProcessor(2048,1,1)
 $('mic').className='on';$('mic').textContent='마이크 끄기'
 processor.onaudioprocess=e=>{
  const a=e.inputBuffer.getChannelData(0),rms=Math.sqrt(a.reduce((s,x)=>s+x*x,0)/a.length)
  chunks.push(a.slice());loud=rms>.014?loud+1:0
  if(!active&&loud>=2){command({stop:true});active=true;silence=0}
  if(!active){while(chunks.length>3)chunks.shift();return}
  $('state').textContent='듣는 중';silence=rms<.009?silence+1:0
  if(silence>=5||chunks.length>=75){
   const pcm=Int16Array.from(chunks.flatMap(v=>Array.from(v)),x=>Math.max(-32768,Math.min(32767,x*32767)))
   let str='';for(let b of new Uint8Array(pcm.buffer))str+=String.fromCharCode(b)
   command({pcm:btoa(str)});active=false;chunks=[];loud=silence=0
  }
 }
 input.connect(processor);processor.connect(audio.destination)
 }catch{off();$('hint').textContent='마이크 권한이나 입력 장치를 확인해 주세요.'}
}
</script></html>"""
