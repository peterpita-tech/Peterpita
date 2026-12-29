/* 台股盤中報價：每分鐘讀一次 live 分支的 live.json（pipeline/live.py 從 Yahoo Finance 抓，延遲約 20 分鐘）。 */
'use strict';
(()=>{
const U='https://raw.githubusercontent.com/peterpita-tech/Peterpita/live/live.json';
let J=null,O=null,busy=false,next=0,lastC=0;LS.raw('ea:fugle',null);
const now=()=>{const p=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Taipei',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',weekday:'short',hourCycle:'h23'}).formatToParts(new Date).map(x=>[x.type,x.value]));return{d:`${p.year}-${p.month}-${p.day}`,m:p.hour*60+ +p.minute,w:!/Sat|Sun/.test(p.weekday)}};
const hm=t=>new Intl.DateTimeFormat('zh-TW',{timeZone:'Asia/Taipei',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(t*1e3));
/* 盤後資料更新到同一天之後，就改用收盤資料 */
const on=()=>J&&J.d>M.date.tw,dn=()=>Math.round(Date.parse(J.d)/864e5);
async function pull(){if(busy)return;busy=true;try{const r=await fetch(U+'?t='+Math.floor(Date.now()/3e4),{cache:'no-store'});if(r.ok){const j=await r.json();if(j?.d&&j.q&&(!J||j.m!==J.m)){J=j;apply()}}}catch{}busy=false}
function apply(){O=M;if(!on())return;for(const s in J.q){const i=idx.get(s),q=J.q[s];if(i==null||!(q[0]>0))continue;M.px[i]=M.num.px[i]=q[0];M.ch[i]=M.num.ch[i]=q[1]}
  delete ORD.px;delete ORD.ch;paint();if($('#vb')){ver++;rows()}
  $('#fd').textContent=`台股報價 ${md(J.d)} ${hm(J.m)}（Yahoo Finance，延遲約 20 分鐘），美股 ${cl('us')}，財務資料 ${M.up}。價格前有圓點的是盤中報價，籌碼、本益比與策略仍以前一個收盤日計算。`}
const set=(e,v,k)=>{if(e.textContent!==v)e.textContent=v;if(k!=null){e.classList.remove('up','dn');if(k)e.classList.add(k)}};
function paint(){if(!on())return;const at=e=>{const s=e.dataset.lp||e.dataset.lc,i=idx.get(s);return i!=null&&J.q[s]?i:-1};
  for(const e of $$('[data-lp]')){const i=at(e);if(i>=0){set(e,px(M.px[i]));e.classList.add('lv')}}
  for(const e of $$('[data-lc]')){const i=at(e);if(i>=0)set(e,P(M.ch[i]/100,2),ud(M.ch[i]))}
  const q=cur&&J.q[cur],p=$('#pd');if(q&&p){const t=`TWD　${J.d.replaceAll('-','/')} ${hm(q[6])}　${J.m*1e3>=Date.parse(J.d+'T13:30:00+08:00')?'收盤':'盤中，延遲約 20 分鐘'}`;if(p.textContent!==t)p.textContent=t;bar(q,idx.get(cur))}}
/* 走勢圖補上今天這一根 */
function bar(q,i){if(!CH||CH.i!==i)return;const[c,,o,h,l,v]=q,d=dn(),X=CH.X,n=X.n-1;if(X.d[n]>d)return;
  if(X.d[n]<d){const g=(a,v)=>{const r=new Float64Array(X.n+1);r.set(a);r[X.n]=v;return r};X.d=g(X.d,d);X.c=g(X.c,c);if(X.o){X.o=g(X.o,o);X.h=g(X.h,h);X.l=g(X.l,l);X.v=g(X.v,v)}X.n++;X.ma=w=>{const r=new Float64Array(X.n).fill(NaN);let t=0;for(let k=0;k<X.n;k++){t+=X.c[k];if(k>=w)t-=X.c[k-w];if(k>=w-1)r[k]=t/w}return r}}
  else if(X.c[n]===c&&(!X.v||X.v[n]===v))return;else{X.c[n]=c;if(X.o){X.o[n]=o;X.h[n]=h;X.l[n]=l;X.v[n]=v}}
  X.m20=X.m60=X.m200=null;const t=Date.now();if(t-lastC>900){lastC=t;chart()}else{clearTimeout(bar.t);bar.t=setTimeout(()=>{if(CH&&$('#c0')){lastC=Date.now();chart()}},900)}}
/* 開盤日 9 點到盤後資料更新前讀取；沒開著的分頁不讀 */
function tick(){if(!M||document.hidden)return;if(O&&O!==M)apply();if(on())paint();const t=now();if(t.w&&t.m>=540&&M.date.tw<t.d&&Date.now()>=next){next=Date.now()+(t.m<845?6e4:3e5);pull()}}
setInterval(tick,1000);document.addEventListener('visibilitychange',tick);addEventListener('hashchange',()=>setTimeout(()=>on()&&paint(),0));
globalThis.EA_lv=(p,i,k)=>k>=0&&p.cells[k].parentNode.classList.toggle('lv',!!(on()&&J.q[M.s[i]]));tick()
})();
