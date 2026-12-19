import {icon, hero, portrait} from './art.js'
import {roomUI} from './rooms.js'
import {scanner} from './scanner.js'

const $ = s => document.querySelector(s)
const app = $('#app'), panel = $('#panel')
const ranks = '3456789TJQKA2XD', order = [...ranks].reverse()
const lord = 'landlord', seats = [lord,'landlord_down','landlord_up']
const role = {landlord:'地主',landlord_down:'地主下家',landlord_up:'地主上家'}
const nick = p => role[p]+(p===game?.my_position?' · 我':'')
const face = c => ({X:'小王', D:'大王', T:'10'}[c]||c)
const display = cards => [...cards].map(face).join(' ')||'不出'
const esc = s => String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const randomId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),i=>i.toString(16).padStart(2,'0')).join('')
const client = localStorage.douClient ||= randomId()
const date = t => new Date(t).toLocaleString('zh-CN',{hour12:false})
const sorted = s => [...s].sort((a,b)=>ranks.indexOf(a)-ranks.indexOf(b)).join('')
const count = (s,c) => s.split(c).length-1
const max = c => 'XD'.includes(c)?1:4
let game, model={}, draft, field, selected=[], entry='', prediction, busy=false, notice, serial=0
let flip = localStorage.douFlip==='1', page='home', passing=false
const myTurn = () => game.current_player===game.my_position

function toast(message) {
  clearTimeout(notice)
  if(panel.open) {
    let err=panel.querySelector('.error')
    if(!err){err=document.createElement('p');err.className='error';panel.append(err)}
    err.textContent=message
    return
  }
  $('#toast').textContent=message
  $('#toast').classList.add('show')
  notice=setTimeout(()=>$('#toast').classList.remove('show'),3400)
}
async function api(url,body) {
  const resp=await fetch('/api/'+url,{method:body?'POST':'GET',cache:'no-store',
    headers:{'Content-Type':'application/json','X-Client':client},body:JSON.stringify(body)})
  const data=await resp.json()
  if(!resp.ok) {
    const err=new Error(typeof data.detail==='string'?data.detail:'输入有误，请检查牌面和身份')
    err.status=resp.status
    err.detail=data.detail
    throw err
  }
  return data
}
const btn = (act,label,cls='',disabled=false) => `<button type="button" data-act="${act}" class="${cls}" ${disabled?'disabled':''}>${label}</button>`
function header(tools='') {
  return `<header>${btn('home','<span class="logo">♠</span>Dou<span>AI</span>','brand')}
    ${tools||btn('status',`<i class="dot ${model.ready?'':'off'}"></i>${model.ready?'模型在线 · '+model.device.toUpperCase():'模型未就绪'}`,'status')}
    ${btn('help',icon('help')+'<span>使用指南</span>','help')}</header>`
}
function modal(title,html) {
  panel.innerHTML=`<div class="line"><h2>${title}</h2>${btn('close',icon('close'),'square')}</div>${html}`
  if(!panel.open)panel.showModal()
  panel.scrollTop=0
}
function home() {
  rooms.stop()
  panel.close()
  ++serial
  page='home'
  localStorage.douPage=page
  const active=localStorage.douGame
  app.innerHTML=header()+`<div class="lobby">
    <section class="hero"><div class="pitch">
    <div class="kicker"><b>♠</b> DOUZERO RESNET 2.0</div>
    <h1>线下 <em>AI</em> 出牌助手</h1>
    <p>录入手牌与牌桌动态，实时获取出牌推荐。</p>
    <div class="buttons">${btn('setup','新建牌局'+icon('arrow'),'gold big')}${active?btn('resume','继续牌局','outline big'):''}</div>
    </div>${hero()}</section>
    <section class="modes">
    ${[['archive','history','历史牌局','查看与恢复'],['rSolo','bot','人机对战','单人挑战双 AI'],['rMulti','people','多人对战','双人或三人联机']].map(([a,i,name,hint])=>btn(a,`<b>${icon(i)}</b><span>${name}<small>${hint}</small></span>${a==='archive'?icon('arrow'):''}`,'mode '+a)).join('')}
    </section>
    <footer><span>♠　♥　♣　♦</span> DouAI　/　V3.0</footer></div>`
}
function card(c,i,act='',picked=false) {
  const joker='XD'.includes(c)
  const suit=joker?'★':['♠','♥','♣','♦'][(ranks.indexOf(c)+i)%4]
  const cls='card '+('♥♦'.includes(suit)||c==='D'?'red ':'')+(joker?'joker ':'')+(picked?'picked':'')
  const inside=`<strong>${face(c)}</strong><small>${suit}</small><b>${suit}</b>`
  return act?btn(act,inside,cls):`<span class="${cls}">${inside}</span>`
}
function fan(s,act='',size='') {
  return `<div class="fan ${size}" style="--n:${s.length}">${[...s].map((c,i)=>card(c,i,act?act+':'+i:'',act==='pick'&&selected.includes(i))).join('')}</div>`
}
function parse(text) {
  const s=text.toUpperCase().replace(/[\s,，、]/g,'').replaceAll('10','T').replaceAll('小王','X').replaceAll('大王','D')
  if([...s].some(c=>!ranks.includes(c))) throw Error('可输入 3–9、10/T、JQKA、2、X 小王、D 大王')
  return sorted(s)
}
function keyboard(available,full) {
  return `<div class="keys">${[...ranks].map(c=>{
    const n=available(c)
    return btn('add:'+c,`<strong>${face(c)}</strong><small>×${n}</small>`,('XD'.includes(c)?'wild ':'')+('4 6 8 T Q A D'.includes(c)?'red':''),!n||full)
  }).join('')}</div>`
}
const input = (hint, value='')=>`<form id="quick"><input maxlength="120" placeholder="${hint}" aria-label="牌面文本" autocomplete="off" value="${value}"><button>录入</button></form>`
function setup() {
  panel.close()
  ++serial
  page='setup'
  localStorage.douPage=page
  const {my_position:p,hand,bottom,mode}=draft
  const boxes=[['hand','我的手牌',mode],['bottom',mode===20?'标记底牌':'地主底牌',3]]
  app.innerHTML=header()+`<section class="setup">
    <div class="line"><h2>新建牌局</h2>${btn('home',icon('back')+'返回')}</div>
    <div class="line choices"><b>我的身份</b><div class="tabs">${seats.map((s,i)=>btn('seat:'+s,role[s]+`<small>地主在${['自己','上家','下家'][i]}</small>`,p===s?'on':'')).join('')}</div></div>
    <div class="line sub"><span>${p===lord?(mode===17?'17 张手牌 + 3 张底牌自动合并':'直接录入 20 张，再从中标记 3 张'):'底牌归地主，不加入你的手牌'}</span>
    ${p===lord?btn('mode',icon('swap')+'切换为 '+(37-mode)+' 张','link'):''}</div>
    <div class="zones">${boxes.map(([key,title,n])=>`<div class="zone ${field===key?'focus':''}" data-act="field:${key}">
      <div class="line"><b>${title}　${draft[key].length}/${n}</b>${btn('clear:'+key,'清空','link')}</div>
      ${draft[key]?fan(draft[key],'del'+key):'<small>点击此处，选择下方牌面</small>'}</div>`).join('')}</div>
    <div class="line sub"><b>正在录入 · ${field==='hand'?'我的手牌':'地主底牌'}　${btn('scan','拍照识牌','link')}</b>${input('快速输入，如 33 10 JQ 小王')}</div>
    ${keyboard(available,draft[field].length===(field==='hand'?mode:3))}
    <div class="line submit"><small>点击已选牌可删除 · 花色仅作装饰</small>${btn('create','开始牌局'+icon('arrow'),'gold',hand.length!==mode||bottom.length!==3)}</div>
    </section>`
}
function available(c) {
  if(page==='table') {
    const n=count(game.unseen_cards,c)
    const reserved=game.my_position!==lord&&game.current_player!==lord?count(game.known_bottom,c):0
    return n-reserved-count(entry,c)
  }
  const {hand,bottom,mode}=draft
  if(mode===20)return field==='hand'?max(c)-count(hand,c):count(hand,c)-count(bottom,c)
  return max(c)-count(hand+bottom,c)
}
function fill(s) {
  const table=page==='table'
  if(table) {
    if(s.length>game.remaining_cards[game.current_player])throw Error('超过剩余手牌数')
  } else if(s.length>(field==='hand'?draft.mode:3))throw Error('超过录入张数，请检查手牌模式')
  const old=table?entry:draft[field]
  for(const c of s)if(count(s,c)>available(c)+count(old,c))throw Error(face(c)+' 数量超限或与已知底牌冲突')
  if(table){entry=sorted(s); opponent();return}
  draft[field]=sorted(s)
  if(draft.mode===20&&field==='hand') draft.bottom=[...ranks].map(c=>c.repeat(Math.min(count(s,c),count(draft.bottom,c)))).join('')
  if(field==='hand'&&s.length===draft.mode&&draft.bottom.length<3)field='bottom'
  else if(field==='bottom'&&s.length===3&&draft.hand.length<draft.mode)field='hand'
  setup()
}
function player(p,side) {
  const last=game.action_history.findLast(e=>e.player===p)
  return `<div class="player ${side} ${game.current_player===p?'active':''}">
  <div class="person">${portrait(p===lord,p===seats[1])}<div><b>${p===lord?'♛ ':''}${nick(p)}</b>
  <small>${side==='left'?(flip?'下家':'上家'):(flip?'上家':'下家')} · 剩 ${game.remaining_cards[p]} 张</small></div></div>
  <div class="last">${last?(last.cards?fan(last.cards,'','tiny'):'不出'):'尚未出牌'}</div></div>`
}
function counter(rows=game.counter) {
  return `<div class="counter">${[['rank','记牌器'],['others','两家余牌'],['mine','我持有'],['played','已打出'],['total','初始']].map(([k,t])=>`<div><b>${t}</b>${rows.map(r=>`<span class="${!r.others?'dim':''}">${k==='rank'?face(r.rank):r[k]}</span>`).join('')}</div>`).join('')}</div>`
}
function table() {
  panel.close()
  page='table'
  localStorage.douPage=page
  ++serial
  selected=[]; prediction=null; entry=''; passing=false
  localStorage.douGame=game.game_id
  if(game.winner)delete localStorage.douGame
  const i=seats.indexOf(game.my_position), hist=game.action_history
  const recent=hist.findLast(e=>e.player===game.my_position)
  app.innerHTML=header(`<div class="bottom">底牌 ${fan(game.landlord_cards,'','mini')}</div><nav>
    ${btn('undo',icon('undo')+'撤销','',!hist.length)}${btn('history',icon('history')+'记录')}${btn('settings',icon('settings')+'<span>设置</span>')}</nav>`)+`
    <section class="table"><div class="felt">
    ${player(seats[(i+(flip?1:2))%3],'left')}${player(seats[(i+(flip?2:1))%3],'right')}
    <div class="turn"><small>第 ${hist.length+1} 手　·　炸弹 ${game.bomb_count}</small>
    <h2>${game.winner?game.winning_side+'获胜':myTurn()?'轮到我出牌':'轮到'+role[game.current_player]}</h2>
    <div>${game.winner?nick(game.winner)+' 已出完':game.target?'需压过 '+display(game.target):'自由出牌'}</div></div>
    </div>
    <div class="mine"><div class="line"><b>${game.my_position===lord?'♛ ':''}我 · ${role[game.my_position]}　${game.current_hand.length} 张</b>${game.winner?'':btn('scan','桌面识牌','link')}<small>上次出牌　${recent?display(recent.cards):'—'}</small></div>
    ${fan(game.current_hand,myTurn()?'pick':'','hand')}</div>
    <div id="controls"></div>${counter()}
    <div class="line meta">${btn('status',model.name+' · '+(model.ready?model.device.toUpperCase():'未就绪'),'link')}<span>地主已知至少持有　${game.known_bottom?display(game.known_bottom):'—'}</span></div>
    </section>`
  if(game.winner)$('#controls').innerHTML=`<div class="buttons">${btn('history','查看复盘')}${btn('setup','下一局','gold')}</div>`
  else if(myTurn()){myControls(); analyze()}
  else opponent()
}
function opponent() {
  const p=game.current_player
  $('#controls').innerHTML=`<div class="entry">
  <div class="line"><b>记录 · ${role[p]}</b>${input('输入本手牌面')}</div>
  ${keyboard(available,entry.length===game.remaining_cards[p])}
  <div class="line"><span class="record">${entry?fan(entry,'remove','mini'):'点击牌面添加'}</span>
  <div class="buttons">${btn('clear','重选')}${btn('pass','不出','outline',!game.target)}${btn('submit','确认记录','gold',!entry)}</div></div></div>`
}
function myControls() {
  const chosen=sorted(selected.map(i=>game.current_hand[i]).join(''))
  const choices=prediction?.options
  $('#controls').innerHTML=`<div class="analysis">
    <div class="line"><b>${icon('spark')} AI 推荐 <small>${choices?prediction.elapsed_ms+' ms · 原始评分':''}</small></b>${btn('analyze',icon('refresh')+'重新分析','link',!prediction)}</div>
    <div class="suggestions">${choices?choices.map((a,i)=>btn('suggest:'+i,`
    <small>0${i+1}　${a.kind}</small><strong>${display(a.cards)}</strong><small>${a.score.toFixed(4)}</small>`,
    (a.cards===chosen&&(chosen||passing))?'selected':'')).join(''):esc(prediction?.error||'正在计算合法动作…')}</div></div>
    <div class="buttons">${btn('pass','不出','outline',!game.target)}${btn('clear','重选')}${btn('submit',passing?'确认不出':'确认出牌','gold',!chosen&&!passing)}</div>`
  document.querySelectorAll('.hand .card').forEach((el,i)=>el.classList.toggle('picked',selected.includes(i)))
}
async function analyze() {
  const run=++serial
  prediction=null
  myControls()
  try {
    const r=await api('game/'+game.game_id+'/recommend?version='+game.state_version)
    if(run!==serial||game.game_id!==r.game_id||game.state_version!==r.state_version)return
    prediction=r
    model.device=r.device
  } catch(e) {
    if(run!==serial)return
    if(e.status===409)return load(game.game_id)
    prediction={error:e.message}
  }
  myControls()
}

async function load(id) {
  const run=++serial
  try {
    const next=await api('game/'+id)
    if(run===serial){game=next;table()}
  } catch(e) {
    if(e.status===404&&localStorage.douGame===id)delete localStorage.douGame
    toast(e.message)
    if(!game)home()
  }
}
async function change(op,data={}) {
  if(busy)return
  busy=true
  app.inert=true
  panel.inert=true
  try {
    const create=op==='create'
    const url=create?'game/create':'game/'+game.game_id+'/'+op
    game=await api(url,create?data:{version:game.state_version,...data})
    table()
  } catch(e) {
    if(e.detail?.conflict){
      if(confirm('第 '+e.detail.conflict+' 手冲突，'+e.detail.message+'。保留本次修改并清除其后所有记录，重新录入？')){
        busy=false
        return await change(op,{...data,truncate:true})
      }
    } else {
      if(e.status===409&&game)await load(game.game_id)
      toast(e.message)
    }
  } finally {
    busy=false
    app.inert=false
    panel.inert=false
  }
}
function history() {
  modal('出牌记录',`<p>初始手牌　${display(game.initial_hand)}</p>`+
    (game.action_history.map(e=>`<div class="item"><small>#${e.seq}</small><div><b>${nick(e.player)}　${display(e.cards)}</b><small>${e.kind} · 余 ${e.remaining} 张 · ${date(e.time)}</small></div>${btn('edit:'+e.seq,'修改','link')}</div>`).join('')||'<p>还没有出牌</p>'))
}
async function archive(offset=0) {
  const rows=await api('games?offset='+offset)
  modal('历史牌局',`<p>仅显示当前浏览器保存的牌局</p>`+(rows.map(r=>`<div class="item"><div><b>${role[r.my_position]}　·　${r.winner?(r.winner===lord?'地主胜':'农民胜'):'进行中'}</b><small>${date(r.updated_at)}</small></div>${btn('open:'+r.game_id,r.winner?'复盘':'继续','link')}</div>`).join('')||'<p>暂无更多牌局</p>')+
    (offset?btn('archive:'+(offset-30),'上一页'):'')+(rows.length===30?btn('archive:'+(offset+30),'下一页'):''))
}
function choose(action) {
  const needed=[...action]
  selected=[]
  ;[...game.current_hand].forEach((c,i)=>{
    if(c===needed[0]){selected.push(i);needed.shift()}
  })
  passing=!action
  myControls()
}
async function click(el) {
  const [a,k]=el.dataset.act.split(':'), i=Number(k)
  if(a==='home')home()
  if(a==='scan')scanner({
    title:page==='table'?'桌面识牌':field==='hand'?'识别手牌':'识别地主底牌',
    table:page==='table',display,
    apply(text){const s=parse(text);if(!s)throw Error('请检查牌面');fill(s)},
    state:()=>({...game,label:game.winner?game.winning_side+'胜':'轮到'+nick(game.current_player),
      advice:myTurn()&&prediction?.options?'AI 推荐　'+prediction.options.map(a=>display(a.cards)).join('　/　'):''}),
    async record(op,text,version){
      if(game.state_version!==version)throw Error('回合已经变化')
      const data={version}
      if(op!=='undo')data.player=game.current_player
      if(op==='action')data.cards=parse(text)
      try{
        game=await api('game/'+game.game_id+'/'+op,data)
        table()
      }catch(e){
        if(e.status===409)await load(game.game_id)
        throw e
      }
    }
  })
  if(a==='close')panel.close()
  if(a==='resume')await load(localStorage.douGame)
  if(/^r[A-Z]/.test(a))return rooms.click(a,k)
  if(a==='archive')await archive(i||0)
  if(a==='open'){await load(k);if(game?.winner)history()}
  if(a==='help')modal('使用指南',`<h3>01　确定身份和手牌</h3><p>地主先出，依次到地主下家、地主上家。录入 17 张，再录入底牌。地主也可选 20 张模式，从手中标记底牌。</p>
  <h3>拍照与桌面识别</h3><p>框选白底牌角上的一排点数。开启自动记录后，先清空出牌区一秒，再逐手放牌。不出需要手动点击。</p>
  <h3>人机与多人对战</h3><p>在首页选对战模式。联机时由房主创建房间，其他人从同一局域网访问，输入六位房间号。叫分最高者当地主，三分直接确定，炸弹翻倍。点击退出可从最近房间返回。</p>
  <h3>02　快速录入</h3><p>点牌添加，点已选牌删除。文本录入会替换当前区域，支持 10 或 T、小王 X、大王 D，例如 33445566778899JQK。花色仅作装饰。</p>
  <h3>03　跟随线下牌桌</h3><p>按实际顺序记录出牌。“不出”直接提交。轮到自己时可点推荐或手选，再确认出牌。评分越高排名越靠前，不能解读为胜率。</p><p>点记录可改错，点设置可交换左右、重置或新建牌局。</p>`)
  if(a==='status'){
    model=await api('model/status')
    modal('模型状态',`<h3>${esc(model.name)}</h3><p>${model.ready?'已就绪 · '+model.device.toUpperCase():'未就绪'}　${esc(model.source)}</p><p>${esc(model.error||model.warning||'三个身份的权重均已加载。')}</p><p>仅根据手牌和公开信息评分，未读取其他玩家各自的手牌。</p>`)
  }
  if(a==='setup'){
    draft={my_position:lord,hand:'',bottom:'',mode:17,id:randomId()}
    field='hand'
    setup()
  }
  if(a==='seat'||a==='mode'){
    if(a==='seat'&&draft.my_position===k)return
    draft.my_position=a==='seat'?k:lord
    draft.mode=a==='mode'?37-draft.mode:17
    if(draft.hand.length>17)draft.hand=''
    draft.bottom=''
    field='hand'
    setup()
  }
  if(a==='field'){field=k;setup()}
  if(a==='add')fill((page==='setup'?draft[field]:entry)+k)
  if(a==='delhand'||a==='delbottom'){
    field=a.slice(3)
    fill(draft[field].slice(0,i)+draft[field].slice(i+1))
  }
  if(a==='remove')fill(entry.slice(0,i)+entry.slice(i+1))
  if(a==='clear') {
    if(page==='setup'){field=k;fill('')}
    else if(myTurn()){selected=[];passing=false;myControls()}
    else fill('')
  }
  if(a==='create'){
    const {id,my_position,hand,bottom}=draft
    await change('create',{game_id:id,my_position,hand,bottom})
  }
  if(a==='pick'){
    if(selected.includes(i))selected=selected.filter(j=>j!==i)
    else selected.push(i)
    passing=false
    myControls()
  }
  if(a==='suggest')choose(prediction.options[i].cards)
  if(a==='analyze')await analyze()
  if(a==='history')history()
  if(a==='edit'){
    const e=game.action_history[i-1]
    modal('修改第 '+i+' 手',`<p>${nick(e.player)} · 输入新牌面或“不出”</p><form id="correction" data-seq="${i}"><input required maxlength="120" value="${e.cards||'不出'}"><button class="gold">保存并复算</button></form>`)
  }
  if(a==='pass'||a==='submit'){
    const cards=myTurn()?selected.map(j=>game.current_hand[j]).join(''):entry
    const player=game.current_player
    if(a==='pass'||passing)await change('pass',{player})
    else if(cards)await change('action',{player,cards})
  }
  if(a==='settings')modal('牌局设置',`<div class="settings">${btn('flip',icon('swap')+'交换左右座位')}${btn('reset',icon('refresh')+'重置本局')}${btn('setup',icon('plus')+'新建牌局')}${btn('home','返回首页')}</div>`)
  if(a==='undo')await change('undo')
  if(a==='reset'&&confirm('清除本局所有记录，保留初始手牌？'))await change('reset')
  if(a==='flip'){
    flip=!flip
    localStorage.douFlip=flip?'1':'0'
    table()
  }
}
let lastCommit=0
document.addEventListener('click',e=>{
  const el=e.target.closest('[data-act]')
  if(!el||busy||el.disabled)return
  if(['pass','submit','create'].includes(el.dataset.act)){
    if(Date.now()-lastCommit<350)return
    lastCommit=Date.now()
  }
  click(el).catch(e=>toast(e.message))
})
document.addEventListener('submit',e=>{
  e.preventDefault()
  if(busy)return
  const val=e.target.querySelector('input').value.trim()
  if(e.target.id==='join')return rooms.join(val).catch(e=>toast(e.message))
  try {
    if(e.target.id==='quick')fill(parse(val))
    else {
      const seq=Number(e.target.dataset.seq)
      const cards=val==='不出'?'':parse(val)
      if(!cards&&val!=='不出')throw Error('请输入牌面或“不出”')
      change('edit',{player:game.action_history[seq-1].player,cards,seq})
    }
  }catch(e){toast(e.message)}
})
panel.addEventListener('click',e=>{
  if(e.target===panel&&!panel.matches(':hover'))panel.close()
})
const rooms=roomUI({app,panel,modal,btn,header,api,client,toast,fan,display,counter,
  onEnter(){++serial;page='room';localStorage.douPage=page}})
model=await api('model/status').catch(()=>({ready:false,name:'连接失败'}))
if(localStorage.douRoom&&localStorage.douPage==='room')await rooms.restore(localStorage.douRoom).catch(e=>{home();toast(e.message)})
else if(localStorage.douGame&&localStorage.douPage==='table')await load(localStorage.douGame)
else home()
