const assert=require('node:assert/strict')

module.exports=async function liveTests(browser, p, errors) {
  const button=(tab,key)=>tab.locator('[data-act="'+key+'"]').first()
  const click=(key)=>button(p,key).click()
  await click('home')
  await click('setup')
  await click('scan')
  const image=await p.evaluate(()=>{
    const c=document.createElement('canvas')
    c.width=1260;c.height=100
    const ctx=c.getContext('2d')
    ctx.fillStyle='white';ctx.fillRect(0,0,c.width,c.height)
    ctx.fillStyle='black';ctx.font='bold 46px Arial'
    Array.from('33445566778899JQK').forEach((v,i)=>ctx.fillText(v,20+72*i,68))
    return c.toDataURL().split(',')[1]
  })
  await p.setInputFiles('#file',{name:'ranks.png',mimeType:'image/png',buffer:Buffer.from(image,'base64')})
  await p.waitForFunction(()=>document.querySelector('#detected')?.value==='33445566778899JQK')
  await p.click('#applyScan')
  await p.fill('#quick input','A2D')
  await p.press('#quick input','Enter')
  await click('create')
  await p.waitForSelector('[data-act="suggest:0"]')
  await p.evaluate(()=>{
    const c=document.createElement('canvas')
    c.width=480;c.height=200
    const ctx=c.getContext('2d')
    window.testFrame=(s)=>{
      ctx.fillStyle='white';ctx.fillRect(0,0,c.width,c.height)
      ctx.fillStyle='black';ctx.font='bold 76px Arial'
      ctx.fillText(s,64,125)
    }
    window.testFrame('')
    navigator.mediaDevices.getUserMedia=async()=>{
      const media=c.captureStream(5)
      const timer=setInterval(()=>{
        if(!media.active)clearInterval(timer)
        else ctx.fillRect(0,0,1,1)
      },200)
      return media
    }
  })
  await click('scan')
  await p.click('#camera')
  await p.waitForTimeout(1000)
  console.log('camera',await p.innerText('#scanStatus'))
  await p.check('#auto')
  await p.waitForFunction(()=>document.querySelector('#scanStatus').textContent.includes('已就绪'))
  await p.evaluate(()=>window.testFrame('3'))
  await p.waitForFunction(()=>document.querySelector('#current').textContent.includes('地主下家'))
  await p.waitForTimeout(1800)
  assert((await p.innerText('#current')).includes('地主下家'))
  await p.click('#scanUndo')
  await p.waitForFunction(()=>document.querySelector('#current').textContent.includes('我'))
  await p.click('#exitScan')
  await click('home')
  console.log('photo, camera recognition, auto-update, duplicate suppression and undo OK')
  const others=[]
  for(let i=0;i<2;i++){
    const tab=await browser.newPage({viewport:{width:390,height:844}})
    tab.on('pageerror',e=>errors.push(e.message))
    await tab.goto(p.url())
    others.push(tab)
  }
  for(const count of [3,2,1]){
    const tabs=[p,...others].slice(0,count)
    await click(count===1?'rSolo':'rMulti')
    await click('rNew:'+count)
    if(count>1){
      const code=await p.innerText('.waiting strong')
      for(const tab of tabs.slice(1)){
        await button(tab,'rMulti').click()
        await tab.fill('#join input',code)
        await tab.press('#join input','Enter')
      }
    }
    for(const tab of tabs)await tab.waitForSelector('.match')
    await p.reload()
    await p.waitForSelector('.match')
    for(const tab of tabs)await tab.waitForFunction(()=>document.querySelector('#live')?.textContent==='已连接')
    for(let i=0;i<50;i++){
      let played=false
      for(const tab of tabs){
        if(await button(tab,'rBid:3').isVisible())await button(tab,'rBid:3').click()
        if(await button(tab,'rPick:0').isVisible()){
          await button(tab,'rPick:0').click()
          if(await button(tab,'rPass').isEnabled())await button(tab,'rPass').click()
          else await button(tab,'rPlay').click()
          played=true
          break
        }
      }
      if(played)break
      await p.waitForTimeout(150)
    }
    for(const tab of tabs){
      await tab.waitForFunction(()=>document.querySelector('.mine small')?.textContent.includes('最近一手'))
      assert(await tab.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
      await button(tab,'home').click()
    }
    console.log(count,'human(s), deal, live sync, reconnect and turns OK')
  }
}
