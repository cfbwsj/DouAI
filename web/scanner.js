// Only the selected crop leaves the browser, to the local DouAI process.
export function scanner({title,apply,table,state,record,display}){
  const d=document.createElement('dialog')
  d.className='scanner'
  document.body.append(d)
  d.innerHTML=`<div class="line"><h2>${title}</h2><button id="exitScan">关闭</button></div>
    <p>把点数朝上排成一行，拖动框选点数，避开花色和其他牌。黑 / 红竖排 JOKER 请人工复核。</p>
    <div class="buttons">
      <label>拍照<input id="photo" type="file" capture="environment" accept="image/*"></label>
      <label>选图片<input id="file" type="file" accept="image/*"></label>
      <button id="camera">实时相机</button>
    </div>
    <video playsinline muted hidden></video>
    <canvas id="preview" hidden></canvas>
    <div class="line"><small id="cameraHint">照片只在本机服务分析，不存盘。</small><button id="full" class="link">重置选区</button></div>
    <div id="readout" aria-live="polite"></div>
    <div class="line"><input id="detected" aria-label="修正点数" placeholder="检查或手动修正点数" maxlength="60"><button class="gold" id="applyScan">${table?'确认出牌':'填入牌面'}</button></div>
    ${table?`<div class="line scanOps"><b id="current"></b><button id="scanUndo">撤销</button><button id="scanPass">不出</button></div>
      <div id="scanAI"></div>
      <label class="check"><input type="checkbox" id="auto" disabled> 稳定后自动记录当前玩家出牌</label>
      <small>每手先清空固定区域，再放一手牌。连续 3 帧高分且合法才提交。“不出”需手动点。请核对轮次。</small>`:''}
    <p id="scanStatus" role="status"></p>`
  const $=s=>d.querySelector(s), canvas=$('canvas'), video=$('video'), input=$('#detected')
  const ctx=canvas.getContext('2d'), output=document.createElement('canvas')
  let source,stream,frame,timer,drag,box,version=0,active=false,submitting=false,manual=false
  let previous='',stable=0,blank=0,armed=false,last='',lastVersion
  const status=s=>{$('#scanStatus').textContent=s}
  function reset(){
    ++version
    armed=false;blank=stable=0;previous=last='';input.value='';manual=false
    $('#readout').textContent=''
    if(table)lastVersion=state().state_version
  }
  function sync(){
    if(!table)return
    const s=state()
    $('#current').textContent=s.label
    $('#scanPass').disabled=!s.target||!!s.winner
    $('#scanUndo').disabled=!s.action_history.length
    $('#applyScan').disabled=!!s.winner
    if(s.winner)stop()
  }
  function stop(){
    cancelAnimationFrame(frame)
    clearTimeout(timer)
    stream?.getTracks().forEach(t=>t.stop())
    source?.close?.()
    $('#camera').textContent='实时相机'
    stream=null
    video.srcObject=null
    source=null
    box=drag=null
    if(table){$('#auto').checked=false;$('#auto').disabled=true}
    reset()
  }
  async function submit(op){
    if(submitting)return
    submitting=true
    const cards=input.value.trim()
    try{
      if(op==='action'&&!cards)throw Error('请先识别或输入点数')
      if(!table){apply(cards); d.close();return}
      await record(op,cards,lastVersion)
      reset()
      sync()
      if(!stream)d.close()
      else status('已更新 · '+state().label+'，请先清空识别区域')
    }catch(e){
      if(table)$('#auto').checked=false
      manual=true
      status(e.message+'，请核对后手动确认')
    }finally{submitting=false}
  }
  function draw(){
    if(!source)return
    ctx.drawImage(source,0,0,canvas.width,canvas.height)
    if(box){
      ctx.strokeStyle='#ffce71'
      ctx.lineWidth=Math.max(2,canvas.width/300)
      ctx.strokeRect(...box)
    }
    if(stream)frame=requestAnimationFrame(draw)
  }
  function show(src,w,h){
    source=src
    const scale=Math.min(1,1920/w,1280/h)
    canvas.width=Math.round(w*scale)
    canvas.height=Math.round(h*scale)
    canvas.hidden=false
    draw()
    scan()
  }
  async function scan(){
    clearTimeout(timer)
    if(!d.open||!source||active)return
    if(drag||submitting||manual||document.hidden){timer=setTimeout(scan,350);return}
    const turn=version
    active=true
    try{
      const crop=box||[0,0,canvas.width,canvas.height]
      output.width=crop[2];output.height=crop[3]
      // Read directly from the source, without the gold selection outline.
      const w=source.videoWidth||source.width,h=source.videoHeight||source.height
      output.getContext('2d').drawImage(source,crop[0]*w/canvas.width,crop[1]*h/canvas.height,
        crop[2]*w/canvas.width,crop[3]*h/canvas.height,0,0,output.width,output.height)
      const body=await new Promise(resolve=>output.toBlob(resolve,'image/jpeg',.92))
      const res=await fetch('/api/vision/scan',{method:'POST',body})
      const r=await res.json()
      if(turn!==version||!d.open||manual||drag||submitting)return
      if(!res.ok)throw Error(r.detail||'识别失败')
      if(r.cards!==last){
        last=r.cards
        input.value=r.cards
        if(table)lastVersion=state().state_version
      }
      $('#readout').textContent=r.detections.map(a=>display(a.label)+' '+Math.round(100*a.score)+'%').join('  ·  ')
      const auto=table&&$('#auto').checked
      blank=r.empty?blank+1:0
      if(blank>=2)armed=true
      stable=r.cards&&r.safe&&armed?(previous===r.cards?stable+1:1):0
      previous=r.cards
      if(auto&&stable>=3){
        armed=false
        await submit('action')
      } else if(auto&&!armed)status('请先清空出牌区，保持约 1 秒')
      else if(!r.cards)status(auto?'已就绪 · 请放牌':'未读到牌面，请框选清晰的点数区域')
      else status(auto&&r.safe?'核对中 '+stable+' / 3':'识别 '+r.cards.length+' 张 · '+(r.safe?'请核对后确认':'有疑点，请手动检查与修正'))
    }catch(e){
      stable=0
      status(e.message)
    }finally{
      active=false
      if(d.open&&source&&(stream||version!==turn))timer=setTimeout(scan,370)
    }
  }
  function point(e){
    const b=canvas.getBoundingClientRect()
    return [Math.max(0,Math.min(canvas.width,(e.clientX-b.left)*canvas.width/b.width)),
            Math.max(0,Math.min(canvas.height,(e.clientY-b.top)*canvas.height/b.height))]
  }
  canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);drag=point(e);reset()}
  canvas.onpointermove=e=>{
    if(!drag)return
    const [x,y]=point(e)
    box=[Math.min(x,drag[0]),Math.min(y,drag[1]),Math.abs(x-drag[0]),Math.abs(y-drag[1])].map(Math.round)
    if(!stream)draw()
  }
  canvas.onpointerup=canvas.onpointercancel=()=>{
    drag=null
    if(box&&(box[2]<14||box[3]<14))box=null
    reset()
    if(!stream)draw()
    scan()
  }
  $('#full').onclick=()=>{box=null;reset();if(!stream)draw();scan()}
  for(const file of d.querySelectorAll('input[type=file]'))file.onchange=async()=>{
    if(!file.files.length)return
    stop()
    const id=version
    try{
      const img=await createImageBitmap(file.files[0])
      if(id!==version||!d.open){img.close();return}
      show(img,img.width,img.height)
    }catch{status('请尝试 JPG、PNG 或 WebP 图片')}
    file.value=''
  }
  $('#camera').onclick=async()=>{
    if(stream){stop();canvas.hidden=true;$('#camera').textContent='实时相机';return}
    if(!navigator.mediaDevices?.getUserMedia){
      status('实时相机需要 localhost 或受信任的 HTTPS。普通局域网 HTTP 仍可用“拍照”。')
      return
    }
    stop()
    const id=version
    try{
      const media=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'},width:{ideal:1920}},audio:false})
      if(id!==version||!d.open){media.getTracks().forEach(t=>t.stop());return}
      stream=media
      video.srcObject=stream
      await video.play()
      if(!stream)return
      $('#camera').textContent='停止相机'
      if(table)$('#auto').disabled=false
      show(video,video.videoWidth,video.videoHeight)
    }catch{stop();status('无法打开相机，请检查权限或上传图片')}
  }
  input.oninput=()=>{manual=true;if(table)$('#auto').checked=false;status('已暂停更新，确认修正或重置选区')}
  $('#applyScan').onclick=()=>submit('action')
  if(table){
    const advice=()=>{
      $('#scanAI').textContent=state().advice
    }
    const observer=new MutationObserver(advice)
    observer.observe(document.querySelector('#app'),{subtree:true,childList:true})
    d.addEventListener('close',()=>observer.disconnect(),{once:true})
    advice()
    $('#scanPass').onclick=()=>submit('pass')
    $('#scanUndo').onclick=()=>submit('undo')
    $('#auto').onchange=()=>{reset();scan()}
  }
  $('#exitScan').onclick=()=>d.close()
  d.onclose=()=>{stop();d.remove()}
  window.addEventListener('pagehide',()=>d.close(),{once:true,signal:cleanupSignal(d)})
  reset()
  sync()
  d.showModal()
}

function cleanupSignal(dialog){
  const controller=new AbortController()
  dialog.addEventListener('close',()=>controller.abort(),{once:true})
  return controller.signal
}
