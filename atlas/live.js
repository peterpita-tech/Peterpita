/* 台股盤中即時報價：每位使用者用自己的富果行情金鑰，瀏覽器直接連富果。金鑰只存在這台裝置，網站不保存也不轉送報價。
   目前這一檔與畫面上看得到的股票優先走 WebSocket（成交就更新）；超過方案的檔數改用查詢輪流更新。 */
'use strict';
(()=>{
const WS='wss://api.fugle.tw/marketdata/v1.0/stock/streaming',API='https://api.fugle.tw/marketdata/v1.0/stock/intraday/quote/',PLAN={5:['基本用戶（免費）',5,1100],300:['開發者',300,150]};
const Q=new Map,sub=new Map,wait=new Set,asked=new Map;let ws=null,ok=false,st='off',tries=0,again=0,rest=true,busy=false,rT=0,hid=0,lastC=0,msg='';
const cfg=()=>LS.g('ea:fugle',null),plan=()=>PLAN[cfg()?.p]||PLAN[5];
const now=()=>{const p=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Taipei',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',weekday:'short',hourCycle:'h23'}).formatToParts(new Date).map(x=>[x.type,x.value]));return{d:`${p.year}-${p.month}-${p.day}`,m:p.hour*60+ +p.minute,w:!/Sat|Sun/.test(p.weekday)}};
/* 開盤前 5 分鐘連線，到盤後資料更新為止（最晚 16:00）；假日沒有當天的報價，畫面維持上一個收盤價 */
const open=()=>{const t=now();return t.w&&t.m>=535&&t.m<960&&M.date.tw<t.d},hm=u=>new Intl.DateTimeFormat('zh-TW',{timeZone:'Asia/Taipei',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).format(new Date(u/1e3));
const tw=s=>{const i=idx.get(s);return i!=null&&isTW(i)};
function want(){const o=new Set;if(cur&&tw(cur))o.add(cur);const seen=e=>{const r=e.getBoundingClientRect();return r.width&&r.bottom>0&&r.top<innerHeight};
  for(const e of $$('[data-lp],[data-lc]')){const s=e.dataset.lp||e.dataset.lc;if(!o.has(s)&&tw(s)&&seen(e))o.add(s)}
  if($('#vb'))for(const p of PL)if(p.i>=0&&isTW(p.i)&&seen(p.el))o.add(M.s[p.i]);return[...o]}
const send=(event,data)=>ws.send(JSON.stringify({event,data}));
function state(s,t=''){st=s;msg=t;const e=$('#lvs');if(e)e.textContent=say2();label()}
const say2=()=>!cfg()?'還沒有設定金鑰':({off:open()?'準備連線':'現在不是盤中，開盤前 5 分鐘會自動連線',on:'已連線',wait:'連線中',bad:msg||'金鑰無法使用，請重新確認',retry:'連線中斷，稍後自動重連'})[st];
function start(){if(ws||!cfg()?.k||st==='bad'||Date.now()<again)return;state('wait');const w=ws=new WebSocket(WS);
  w.onopen=()=>send('auth',{apikey:cfg().k});
  w.onmessage=e=>{let m;try{m=JSON.parse(e.data)}catch{return}const d=m.data;
    if(m.event==='authenticated'){ok=true;tries=0;state('on');sync()}
    else if(m.event==='subscribed')for(const x of[].concat(d)){const s=sym(x.symbol);if(s){wait.delete(s);sub.set(s,x.id)}}
    else if(m.event==='unsubscribed')for(const x of[].concat(d))for(const[s,id]of sub)if(id===x.id)sub.delete(s);
    if((m.event==='data'||m.event==='snapshot')&&d?.symbol)take(d);
    else if(m.event==='error'){if(!ok){state('bad','金鑰無法使用，請重新確認');w.close()}else{wait.clear();cap=Math.max(1,sub.size)}}};
  w.onclose=()=>{if(ws!==w)return;ws=null;ok=false;sub.clear();wait.clear();cap=1/0;if(st!=='bad'){again=Date.now()+Math.min(6e4,2e3*2**tries++);state(open()&&!document.hidden?'retry':'off')}};w.onerror=()=>w.close()}
let cap=1/0;const stop=()=>{if(ws){const w=ws;ws=null;ok=false;sub.clear();wait.clear();cap=1/0;w.close()}if(st!=='bad')state('off')};
const sym=c=>{const i=byCode.get('tw:'+c);return i==null?null:M.s[i]};
function sync(){if(!ok)return;const L=want().slice(0,Math.min(plan()[1],cap)),W=new Set(L),bye=[...sub].filter(([s])=>!W.has(s));
  if(bye.length)return send('unsubscribe',{ids:bye.map(x=>x[1])});   // 先退訂，下一輪再補，檔數才不會超過方案
  const add=L.filter(s=>!sub.has(s)&&!wait.has(s)).slice(0,Math.max(0,plan()[1]-sub.size-wait.size));if(add.length){add.forEach(s=>wait.add(s));send('subscribe',{channel:'aggregates',symbols:add.map(s=>code(idx.get(s)))})}}
/* 超過訂閱檔數的部分輪流查詢，不超過方案的每分鐘次數；瀏覽器若被擋下就停用，只留 WebSocket */
async function poll(){if(!ok||!rest||busy||Date.now()-rT<plan()[2])return;const L=want().filter(s=>!sub.has(s)&&!wait.has(s)&&Date.now()-(asked.get(s)||0)>15e3).sort((a,b)=>(asked.get(a)||0)-(asked.get(b)||0));if(!L.length)return;
  busy=true;rT=Date.now();asked.set(L[0],rT);try{const r=await fetch(API+encodeURIComponent(code(idx.get(L[0]))),{headers:{'X-API-KEY':cfg().k},cache:'no-store'});if(r.status===429)rT=Date.now()+3e4;else if(r.status===401||r.status===403)rest=false;else if(r.ok)take(await r.json())}catch{rest=false}busy=false}
function take(d){const s=sym(d.symbol),i=idx.get(s),c=d.lastTrade?.price??d.closePrice,r=d.referencePrice||d.previousClose;if(i==null||!(c>0)||!(r>0)||!d.date||d.date<=M.date.tw)return;   // 試撮沒有成交價，不採用
  Q.set(s,{c,ch:(c/r-1)*100,o:d.openPrice??c,h:Math.max(d.highPrice??c,c),l:Math.min(d.lowPrice??c,c),v:(d.total?.tradeVolume||0)*1e3,d:Math.round(Date.parse(d.date)/864e5),t:d.lastTrade?.time||d.lastUpdated,end:!!d.isClose});paint(s)}
const set=(e,v,k,x)=>{if(e.textContent!==v)e.textContent=v;e.classList.toggle('lv',!!x);if(k!=null&&!e.classList.contains(k||'_')){e.classList.remove('up','dn');if(k)e.classList.add(k)}else if(k==='')e.classList.remove('up','dn')};
function paint(s){const q=Q.get(s),i=idx.get(s);if(!q||i==null)return;M.px[i]=q.c;M.ch[i]=Math.round(q.ch*100);const k=CSS.escape(s);
  for(const e of $$(`[data-lp="${k}"]`))set(e,px(q.c),null,1);for(const e of $$(`[data-lc="${k}"]`))set(e,P(q.ch,2),ud(M.ch[i]),0);
  if($('#vb')&&PL.some(p=>p.i===i)){ver++;rows()}if(cur===s){label();bar(q,i)}}
function label(){const e=$('#pd'),q=cur&&Q.get(cur);if(!e||!cur||!tw(cur))return;if(q)e.textContent=`TWD　${dt(q.d).replaceAll('-','/')} ${hm(q.t)}　${q.end?'收盤':st==='on'?'盤中即時':'連線中斷，價格停在這個時間'}`}
/* 走勢圖補上今天這一根 */
function bar(q,i){if(!CH||CH.i!==i)return;const X=CH.X,n=X.n-1;if(X.d[n]>q.d)return;
  if(X.d[n]<q.d){const g=(a,v)=>{const r=new Float64Array(X.n+1);r.set(a);r[X.n]=v;return r};X.d=g(X.d,q.d);X.c=g(X.c,q.c);if(X.o){X.o=g(X.o,q.o);X.h=g(X.h,q.h);X.l=g(X.l,q.l);X.v=g(X.v,q.v)}X.n++;X.ma=w=>{const r=new Float64Array(X.n).fill(NaN);let t=0;for(let k=0;k<X.n;k++){t+=X.c[k];if(k>=w)t-=X.c[k-w];if(k>=w-1)r[k]=t/w}return r}}
  else if(X.c[n]===q.c&&(!X.v||X.v[n]===q.v))return;else{X.c[n]=q.c;if(X.o){X.o[n]=q.o;X.h[n]=q.h;X.l[n]=q.l;X.v[n]=q.v}}
  X.m20=X.m60=X.m200=null;const t=Date.now();if(t-lastC>900){lastC=t;chart()}else{clearTimeout(bar.t);bar.t=setTimeout(()=>{if(CH&&$('#c0')){lastC=Date.now();chart()}},900)}}
/* 每秒檢查一次：該不該連線、畫面上換了哪些股票 */
let tick0=0;function tick(){if(!M||Date.now()-tick0<900)return;tick0=Date.now();if(document.hidden){hid=hid||Date.now();if(ws&&Date.now()-hid>6e4)stop();return}hid=0;if(!cfg()?.k||!open()){if(ws)stop();return}start();if(cur&&Q.has(cur))paint(cur);if(ok&&ws.readyState===1){sync();poll()}}
setInterval(tick,1000);document.addEventListener('visibilitychange',tick);addEventListener('hashchange',()=>setTimeout(()=>{for(const s of Q.keys())paint(s)},0));
/* ---------- 設定頁 ---------- */
globalThis.EA_live=el=>{const c=cfg();el.innerHTML=`<div class="w"><div class="hero" style="padding-bottom:0"><div><h1>台股盤中即時報價</h1><p>填入自己的富果行情金鑰，開盤期間股價、漲跌與走勢圖會自動更新。</p></div></div><div class="g2" style="padding-top:26px;align-items:start"><div class="card"><h3>設定</h3><p>狀態：<b id="lvs" role="status"></b></p>
  <form id="lvf" class="lvf"><label>行情金鑰<input id="lvk" type="password" autocomplete="off" spellcheck="false" value="${esc(c?.k||'')}" required></label><label>方案<select id="lvp">${Object.entries(PLAN).map(([k,p])=>`<option value="${k}"${+k===(c?.p||5)?' selected':''}>${p[0]}，即時推送 ${p[1]} 檔</option>`).join('')}</select></label><div class="act2"><button class="btn" type="submit">儲存並連線</button>${c?'<button class="btn ol" type="button" id="lvx">移除金鑰</button>':''}</div></form></div>
  <div class="card"><h3>怎麼拿到金鑰</h3><ol class="lvo"><li>登入<a href="https://developer.fugle.tw/" target="_blank" rel="noopener">富果開發者網站</a>，註冊會員就能免費使用基本方案。</li><li>在金鑰管理頁申請「行情 API」的金鑰，貼到左邊。</li><li>免費方案同時推送 5 檔，正在看的那一檔優先。其餘畫面上的股票會輪流更新。</li></ol><p>金鑰只存在這台裝置的瀏覽器，只會傳給富果。請不要在共用電腦上儲存。</p><p>價格前有圓點的才是盤中報價。本益比、籌碼、選股與策略仍以前一個收盤日計算。</p></div></div></div>`;
  $('#lvs').textContent=say2();$('#lvf').onsubmit=e=>{e.preventDefault();const k=$('#lvk').value.trim();if(!k)return;LS.s('ea:fugle',{k,p:+$('#lvp').value});stop();st='off';again=tries=0;rest=true;tick0=0;tick();EA_live(el);say('已儲存')};
  const x=$('#lvx');if(x)x.onclick=()=>{LS.raw('ea:fugle',null);stop();st='off';Q.clear();EA_live(el);say('已移除金鑰')}};
globalThis.EA_lv=(p,i,k)=>k>=0&&p.cells[k].parentNode.classList.toggle('lv',Q.has(M.s[i]));tick()
})();
