import {portrait,icon} from './art.js'

export function roomUI({app,panel,modal,btn,header,api,client,toast,fan,display,counter,onEnter}) {
  let room, socket, retry, pending=false, picks=[], generation=0
  const who=i=>i===room.seat?'我':i>=room.humans?'AI '+(i+1):'玩家 '+(i+1)
  const roles=['地主','地主下家','地主上家']
  const position=i=>roles[(3+i-room.lord)%3]
  const signed=n=>n>0?'+'+n:String(n)
  const recent=()=>JSON.parse(localStorage.douRooms||'[]')
  function menu(solo){
    const previous=recent().filter(r=>solo===(r.humans===1))
    modal(solo?'人机对战':'局域网对战',`<p>${solo?'自动发牌，和两名 DouZero AI 对战。':'所有玩家打开同一台电脑的局域网网址，输入房主提供的房间号。每位玩家使用独立浏览器或设备。'}</p>
    <div class="settings">${solo?btn('rNew:1','开始单人对战','gold'):btn('rNew:2','创建双人房 · 1 名 AI','gold')+btn('rNew:3','创建三人房 · 纯真人','outline')}</div>
    ${solo?'':'<form id="join"><input aria-label="房间号" placeholder="六位房间号" required inputmode="numeric" pattern="[0-9]{6}" maxlength="6"><button>加入房间</button></form>'}
    ${previous.length?'<h3>最近房间</h3>':''}
    ${previous.map(r=>`<div class="item">房间 ${r.code} · ${r.humans} 人${btn('rOpen:'+r.code,'返回房间','link')}</div>`).join('')}`)
  }
  function stop(){
    ++generation
    clearTimeout(retry)
    socket?.close()
    room=null
  }
  function connect(id){
    if(id!==generation||!room)return
    const code=room.code
    const ws=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/api/rooms/'+code+'/live')
    socket=ws
    ws.onopen=()=>ws.send(client)
    ws.onmessage=e=>{
      if(id!==generation)return
      const data=JSON.parse(e.data)
      if(!data.ping)update(data)
      const node=document.querySelector('#live')
      if(node)node.textContent='已连接'
    }
    ws.onclose=()=>{
      if(id!==generation)return
      const node=document.querySelector('#live')
      if(node)node.textContent='重连中'
      retry=setTimeout(async()=>{
        if(id!==generation)return
        try {const data=await api('rooms/'+code);if(id===generation)update(data)}catch{}
        connect(id)
      },1600)
    }
  }
  async function enter(path,body){
    if(pending)return
    pending=true
    const id=generation
    try {
      const r=await api(path,body)
      if(id!==generation)return
      onEnter()
      panel.close()
      localStorage.douRoom=r.code
      localStorage.douRooms=JSON.stringify([{code:r.code,humans:r.humans},...recent().filter(x=>x.code!==r.code)].slice(0,24))
      update(r)
      connect(++generation)
    } finally {pending=false}
  }
  function player(i,side){
    const r=room, bid=r.bids.find(b=>b[0]===i)
    const event=r.history?.findLast(e=>e.player===['landlord','landlord_down','landlord_up'][(3+i-r.lord)%3])
    return `<div class="player ${side} ${r.turn===i?'active':''}">
    <div class="person">${portrait(r.lord===i,i===1)}<div><b>${who(i)}</b><small>${r.lord===null?'待定':position(i)} · ${r.counts?.[i]??17} 张</small></div></div>
    <div class="last">${event?(event.cards?fan(event.cards,'','tiny'):'不出'):bid?(bid[1]?bid[1]+' 分':'不叫'):'等待出牌'}</div></div>`
  }
  function update(r) {
    if(room&&r.version<=room.version)return
    room=r
    picks=[]
    const mine=r.turn===r.seat, bid=r.stage==='bid', end=r.stage==='finished'
    const top=header(`<div class="bottom">房间 ${r.code} <small id="live">${socket?.readyState===1?'已连接':'连接中'}</small></div><nav>${btn('rLog',icon('history')+'战绩')}${btn('home','退出')}</nav>`)
    if(r.stage==='waiting'){
      app.innerHTML=top+`<section class="waiting"><div class="kicker">DOUAI　/　局域网牌桌</div><h2>邀请好友加入</h2>
      <strong>${r.code}</strong><p>已加入 ${r.joined} / ${r.humans} 人 · 满员后自动发牌</p>
      <p>好友在同一网络打开本服务，选择「多人对战」，输入上方房间号。</p>${btn('home','返回大厅','outline')}</section>`
      return
    }
    const high=Math.max(0,...r.bids.map(b=>b[1]))
    let controls=''
    if(r.error)controls=r.error+btn('rRetry','重试')
    else if(end)controls=`<div class="buttons">${btn('rLog','本局记录')}${r.seat===0?btn('rAgain','再来一局','gold'):'等待房主开下一局'}</div>`
    else if(mine&&bid)controls=`<div class="buttons">${btn('rBid:0','不叫')}${[1,2,3].filter(n=>n>high).map(n=>btn('rBid:'+n,(high?'抢 ':'叫 ')+n+' 分','gold')).join('')}</div>`
    else if(mine)controls=`<div class="buttons">${btn('rPass','不出','outline',!r.target)}${btn('rClear','重选')}${btn('rPlay','确认出牌','gold',true)}</div>`
    else controls=`<p>等待 ${who(r.turn)}${bid?'叫分':'出牌'}…</p>`
    app.innerHTML=top+`<section class="table match">
      <div class="roomKit">${bid?'地主底牌　▧ ▧ ▧':fan(r.bottom,'','mini')+'底分 '+r.base+'　炸弹 '+r.bombs}</div>
      <div class="felt">${player((r.seat+2)%3,'left')}${player((r.seat+1)%3,'right')}
      <div class="turn"><small>第 ${r.results.length+(end?0:1)} 局</small><h2>${end?(r.winner===r.lord?'地主胜':'农民胜')+'　'+signed(r.delta[r.seat]):'轮到'+who(r.turn)+(bid?'叫分':'出牌')}</h2>
      <div>${bid?'最高叫分 '+high:end?'累计 '+signed(r.points[r.seat]):r.target?'需压过 '+display(r.target):'自由出牌'}</div></div></div>
      <div class="mine"><div class="line"><b>我 · ${bid?'待定':position(r.seat)}　${r.hand.length} 张</b>
      <small>${r.history?.length?'最近一手　'+display(r.history.at(-1).cards):bid?'三分直接成为地主':'地主先出'}</small></div>
      ${fan(r.hand,mine&&!bid?'rPick':'','hand')}</div>
      <div id="controls">${controls}</div>
      ${r.counter?counter(r.counter):'<p>每人叫分一次，必须高于前一位。全员不叫则重新发牌。</p>'}
      <div class="line meta">${[0,1,2].map(i=>'<span>'+who(i)+'　'+signed(r.points[i])+' 分</span>').join('')}</div></section>`
  }
  async function act(op,data={}){
    if(pending||!room)return
    const id=generation, code=room.code
    pending=true
    try{
      const result=await api('rooms/'+code+'/act',{op,version:room.version,...data})
      if(id===generation)update(result)
    }catch(e){
      if(e.status===409){
        const current=await api('rooms/'+code)
        if(id===generation)update(current)
      }
      toast(e.message)
    }finally{pending=false}
  }
  async function click(a,k){
    if(a==='rSolo'||a==='rMulti')return menu(a==='rSolo')
    if(a==='rNew')return enter('rooms',{humans:+k})
    if(a==='rOpen')return enter('rooms/'+k)
    if(a==='rLog')return modal('房间战绩',`<p>每局按最高叫分计分，每个炸弹翻倍，地主输赢双倍。</p>`+
      room.results.map((v,i)=>`<p>第 ${i+1} 局 · ${v.winner===v.lord?'地主胜':'农民胜'} · 我 ${signed(v.delta[room.seat])}</p>`).join('')+
      '<h3>本局记录</h3>'+room.bids.map(([s,n])=>`<p>${who(s)}　${n?n+' 分':'不叫'}</p>`).join('')+
      (room.history||[]).map(e=>`<div class="item">#${e.seq}　${roles[['landlord','landlord_down','landlord_up'].indexOf(e.player)]}　${display(e.cards)}</div>`).join(''))
    if(a==='rPick'||a==='rClear'){
      picks=a==='rClear'?[]:picks.includes(+k)?picks.filter(i=>i!==+k):[...picks,+k]
      app.querySelectorAll('.hand button').forEach((el,i)=>el.classList.toggle('picked',picks.includes(i)))
      app.querySelector('[data-act="rPlay"]').disabled=!picks.length
    }
    if(a==='rBid')await act('bid',{bid:+k})
    if(a==='rPlay')await act('play',{cards:picks.map(i=>room.hand[i]).join('')})
    if(a==='rPass')await act('pass')
    if(a==='rRetry')await act('retry')
    if(a==='rAgain')await act('again')
  }
  return {stop,click,join:code=>enter('rooms/'+code+'/join',{}),restore:code=>enter('rooms/'+code)}
}
