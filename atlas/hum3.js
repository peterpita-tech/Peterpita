/* 人形機器人專頁的 3D 動畫。畫布與引擎和拆解頁共用（parts.js 的 EA_3），模型在 src/3d/models5.js 與 blender/。
   EA_h3(外框, 場景群, 資料) 會放進一個舞台與說明欄；離開分頁時呼叫 EA_h3.stop()。 */
(()=>{
const U=(a,b)=>a===b?N0(a):`${N0(a)} 到 ${N0(b)}`,cl=(x,a=0,b=1)=>Math.min(b,Math.max(a,x)),sm=x=>{x=cl(x);return x*x*(3-2*x)},hex=k=>getComputedStyle(document.querySelector('.ust0')||document.body).getPropertyValue('--'+k).trim();
/* 成本的三個部分，顏色和下面的長條圖一致 */
const BN=[['act','致動器','s1',[22,58],'關節裡的馬達、減速機與螺桿。全身有 14 個負責轉動，14 個負責伸縮。'],['hand','靈巧手','s3',[15,47],'兩隻手就占三分之一。零件小、數量多，每隻約 20 到 25 個自由度。'],['rest','其他','s4',[9,26],'足部、晶片、鏡頭、電路板、電池與線材。']],TT=[46,131];
const pr=i=>D=>{const p=D.P[i];return `單價 ${U(...p[3])} 美元，非中國零件 ${U(...p[4])} 美元。`};
const SC={
money:{id:'walk',t:'錢花在哪裡',h:'一台機器人的錢花在哪裡',box:[.86,.92]},
rotary:{id:'rotary',t:'旋轉致動器',h:'旋轉致動器：讓關節轉動',x:1,lead:'圖中的機器人裝在肩、肘、髖、膝。馬達轉得快、力氣小，經過減速機變成轉得慢、力氣大。圖中兩組齒輪差 2 齒，馬達轉 29 圈，輸出端才轉 1 圈；實際產品多在 50 到 160 圈。',
 p:[['enc','編碼器','讀取圓盤上的刻度，知道關節轉到幾度。',pr(1)],['motor','馬達','銅線圈通電後推動磁鐵，帶動中間的軸高速旋轉。',pr(0)],['gear','諧波減速機','橢圓形的凸輪把薄齒圈撐開，每轉一圈只前進兩齒。圖中的變形畫得比較誇張。',pr(2)],['bear','交叉滾柱軸承','滾柱一正一反交錯排列，一個軸承就能承受各方向的力。',pr(4)],['sens','力矩感測器','四根橫樑受力會微微變形，上面的應變片換算成力矩。六軸的版本最貴，只裝在關鍵關節。',pr(5)],['out','輸出端','接到下一節手臂或腿。'],['case','外殼','固定所有零件，也負責散熱。']]},
linear:{id:'linear',t:'線性致動器',h:'線性致動器：把旋轉變成推拉',x:1,lead:'圖中的機器人裝在前臂、大腿與小腿，作用像肌肉。馬達帶動螺帽旋轉，中間的螺桿不轉，只會前進或後退。',
 p:[['enc','編碼器','讀取馬達轉了幾圈，換算成推桿伸出多長。',pr(1)],['motor','馬達','中空設計，螺桿從中間穿過去。',pr(0)],['screw','行星滾柱螺桿','螺桿外圍有一圈帶螺紋的滾柱，接觸面多，能承受走路時的衝擊。加工難度高。',pr(3)],['bear','軸承','撐住螺帽，讓它只轉動、不前後移動。',pr(4)],['sens','力感測器','裝在推桿上，量測推拉的力量。'],['out','推桿接頭','接到下一節的骨架。'],['case','外殼','固定零件，兩端連接骨架。']]},
hand:{id:'hand',t:'靈巧手',h:'靈巧手：占成本三分之一',x:2,lead:'手指要能彎曲、張開，還要感覺到力道。一雙手用中國零件約 1.5 萬美元，非中國零件約 4.7 萬美元。',
 p:[['finger','手指','每根手指三節，每一節都有自己的關節。'],['tendon','腱繩','像肌腱一樣的細繩，馬達拉動繩子，手指就彎曲。1X 的新手也用這種方式；有的廠商改用連桿或齒輪。'],['touch','觸覺感測器','裝在指腹與掌心，知道有沒有碰到東西、用了多少力。'],['motor','馬達','放在前臂，手掌才能做得薄。也有廠商把馬達放進手掌或手指。'],['board','電路板','處理感測訊號，控制每一顆馬達。'],['frame','骨架','手掌與手腕的結構。']]},
hum:{id:'hum',t:'整台拆開',h:'把一台機器人拆開',x:1,lab:1,lead:'點一個零件，看台灣有哪些公司做。',
 p:[['eye','視覺',0,['X',0]],['brain','運算電腦',0,['X',1]],['ctrl','控制器與驅動器',0,['X',1]],['motor','馬達',0,['P',0]],['gear','減速機',0,['P',2]],['screw','螺桿',0,['P',3]]]},
line:{t:'身高比一比',h:'站在一起有多高'}};
let T3=null,io=null,tok=0;
const fm=(c,w)=>{const i=idx.get(c)??byCode.get('tw:'+c);return i==null?'':`<a href="#/stock/${esc(M.s[i])}"><b>${esc(M.n[i].replace(/\*/g,''))}<small>${esc(c)}</small></b><span class="num">${px(M.px[i])}</span><span class="num ${ud(M.ch[i])}">${P(M.ch[i]==null?null:M.ch[i]/100,2)}</span><em>${esc(w)}</em></a>`};
/* 身高比較可以選的機型：雙足、身高與體重都有公布 */
const num=v=>{const m=String(v).match(/\d+(\.\d+)?/g);return m?Math.max(...m.map(Number)):0},walkers=D=>D.M.map((m,i)=>({i,n:m[1],c:D.C[m[0]][1],co:D.C[m[0]][0],h:num(m[3]),w:num(m[4]),f:m[2]})).filter(x=>x.f==='b'&&x.h&&x.w),DEF=['Bumi','G1','NEO','Figure 03','H2','Atlas'],DEFS=['Bumi','G1','H2','Atlas'];
window.EA_h3=async(el,ks,D)=>{stop();const me=++tok;if(!el)return;let k=ks[0],E3,S,sel=null,pin=false,cn=0,auto=0,at0=0,lastC=-1,L=null;
 el.innerHTML=`${ks.length>1?`<div class="seg" role="group" aria-label="3D 場景">${ks.map(x=>`<button type="button" data-h3k="${x}" aria-pressed="${x===k}">${SC[x].t}</button>`).join('')}</div>`:''}<div class="rbg"><div class="rbst" id="rbst"><p class="rbld">3D 載入中</p><div class="rbtg" aria-hidden="true"></div><div class="lbs"></div><div class="rbct"><label>拆開<input type="range" min="0" max="100" value="0" aria-label="拆開程度"></label><span>拖動可以旋轉</span></div></div><div class="rbsd" id="rbsd"></div></div>`;
 const st=el.querySelector('#rbst'),sd=el.querySelector('#rbsd'),tg=el.querySelector('.rbtg'),ex=el.querySelector('input[type=range]'),ct=el.querySelector('.rbct label'),lb=el.querySelector('.lbs'),RM=matchMedia('(prefers-reduced-motion:reduce)').matches,wide=()=>st.clientWidth>620;
 const W=walkers(D);let pick=(innerWidth>700?DEF:DEFS).map(n=>W.find(x=>x.n===n)).filter(Boolean);
 const list=()=>[...pick,{n:'170 公分的人',h:170,w:65,c:'hum'}].sort((a,b)=>a.h-b.h);
 /* 說明欄 */
 const side=()=>{const c=SC[k];if(k==='money'){const i=BN.findIndex(b=>b[0]===sel);sd.innerHTML=`<h3>${c.h}</h3><div class="seg" role="group" aria-label="零件來源">${['中國零件','非中國零件'].map((t,j)=>`<button type="button" data-h3c="${j}" aria-pressed="${cn===j}">${t}</button>`).join('')}</div><p class="rbsum">一台約 <b class="num">${(TT[cn]/10).toFixed(1)}</b> 萬美元</p><div class="rbk3">${BN.map(b=>`<button type="button" data-h3p="${b[0]}" aria-pressed="${sel===b[0]}" style="--c:${hex(b[2])}"><i></i><span>${b[1]}</span><b class="num">${Math.round(b[3][cn]/TT[cn]*100)}%</b><small class="num">${(b[3][cn]/10).toFixed(1)} 萬美元</small></button>`).join('')}</div><p class="rd">${i>=0?BN[i][4]:'整台機器人，逐一看三個部分。'}</p><p class="mut sm usr">摩根士丹利 2026 年 12 月估計，以 Optimus 規格推算。</p>`;return}
  if(k==='line'){sd.innerHTML=`<h3>${c.h}</h3><p class="rd" style="margin-top:0">依官網公布的身高與體重縮放，外型是統一的示意人偶。點名稱可以加入或拿掉，最多 ${wide()?7:5} 款。</p><div class="chs rbpk">${W.sort((a,b)=>a.h-b.h).map(x=>`<button type="button" class="pill" data-h3w="${x.i}" aria-pressed="${pick.includes(x)}">${esc(x.n)}<small>${x.h}</small></button>`).join('')}</div>`;return}
  const p=c.p.find(x=>x[0]===sel);if(c.lab){const r=p&&D[p[3][0]][p[3][1]],f=r&&(p[3][0]==='P'?r[7]:r[2]),d=r&&r[1],q=p&&p[3][0]==='P'?r:null;sd.innerHTML=`<h3>${c.h}</h3><p class="rd" style="margin-top:0">${p?`<b>${p[1]}</b>　${d}${q?`單價 ${U(...q[3])} 美元，非中國零件 ${U(...q[4])} 美元。`:''}`:c.lead}</p><div class="chs">${c.p.map(x=>`<button type="button" class="pill" data-h3p="${x[0]}" aria-pressed="${sel===x[0]}">${x[1]}</button>`).join('')}</div>${f?`<div class="fm rbk" style="margin-top:10px">${f.slice(0,5).map(x=>fm(...x)).join('')}</div>`:''}`;return}
  sd.innerHTML=`<h3>${c.h}</h3><p class="rd" style="margin-top:0">${p?`<b>${p[1]}</b>　${p[2]}${p[3]?p[3](D):''}`:c.lead}</p><div class="chs">${c.p.map(x=>`<button type="button" class="pill" data-h3p="${x[0]}" aria-pressed="${sel===x[0]}">${x[1]}</button>`).join('')}</div>`};
 const light=()=>{if(!S?.m)return;if(k==='money'){S.sel=sel;for(const Q of S.m.parts.values()){const b=BN.find(b=>b[0]===Q.id);Q.glow=b&&sel===Q.id?hex(b[2]):null}}else{S.sel=sel;for(const Q of S.m.parts.values())Q.glow=k==='hum'&&sel===Q.id?hex('s1'):null}};
 const set=v=>{sel=v;light();side()};
 const scene=async n=>{k=n;const c=SC[k];sel=null;pin=false;auto=0;at0=0;lastC=-1;tg.innerHTML='';L=null;lb.style.opacity=0;st.classList.add('wait');for(const b of el.querySelectorAll('[data-h3k]'))b.setAttribute('aria-pressed',b.dataset.h3k===k);ct.hidden=!c.x;side();
  try{const id=k==='line'?EA3D.line(list()):c.id;await EA3D.prep(id,load);if(me!==tok||!st.isConnected)return;S.show(id)}catch(e){console.warn('3D',e);st.querySelector('.rbld').textContent='3D 沒有載入成功，重新整理可以再試一次。';return}
  st.classList.remove('wait');Object.assign(S,{focus:false,fz:0,dark:0,left:0,dots:.35,floatAmp:0,oy:0,op:0,shift:[0,0],speed:RM?0:1});S.U.uD.value=0;S.U.uL.value=0;S.U.uV.value=0;S.U.uDots.value=.35;S.setT(0,true);S.home(true);light();ex.value=0;ex.style.setProperty('--v','0%');fit();
  if(c.x===1){auto=RM?0:1;if(RM){S.setT(1,true);ex.value=100;ex.style.setProperty('--v','100%')}}
  if(k==='line'){const Q=list();tg.innerHTML=Q.map((x,i)=>`<span data-i="f${i}"><b>${esc(x.n)}</b><small class="num">${x.h}</small></span>`).join('')+[.5,1,1.5,2].map(y=>`<em data-i="y${y}">${y*100}</em>`).join('')}
  else if(c.p&&!c.lab&&k!=='hand')tg.innerHTML=`<svg></svg>`+c.p.filter(x=>x[0]!=='case').map(x=>`<span data-i="${x[0]}"><b>${x[1]}</b></span>`).join('');
  else if(c.p)L=E3.labels(lb,{p:c.p.map(x=>[x[0],x[1],'',[]])},()=>'#'+location.hash.slice(1))};
 const fit=()=>{const r=st.getBoundingClientRect(),w=wide(),n=w?'w':'n';S.resize(r.width,r.height);S.box=k==='line'?[.9,w?.72:.66]:k==='money'?[.9,.94]:k==='hum'||k==='hand'?(w?[.58,.84]:[.9,.8]):[w?.88:.94,w?.62:.56];S.shift=k==='line'?[0,-.05]:k==='rotary'||k==='linear'?[0,-.06]:[0,.02];S.key0=''};
 /* 標籤：致動器的零件排成一列，名稱放在上方；身高比較放在頭頂 */
 const tags=()=>{const Q=S.points();if(k==='line'){let px0=-99,r=0;for(const e of tg.children){const q=Q[e.dataset.i];if(!q)continue;if(e.tagName==='EM'){e.style.transform=`translate(${Math.max(4,q[0]-34)}px,${q[1]-9}px)`;continue}e.style.transform=`translate(${q[0]}px,${q[1]}px) translate(-50%,-100%)`}return}
  const o=sm((S.t-.55)/.35),A=[...tg.querySelectorAll('span')].map(e=>[e,Q[e.dataset.i]]).filter(x=>x[1]).sort((a,b)=>a[1][0]-b[1][0]),sv=tg.querySelector('svg');if(!sv)return;tg.style.opacity=o;let h='';const E=[-99,-99,-99];A.forEach(([e,q])=>{const w=e._w||(e._w=e.offsetWidth),x0=cl(q[0]-w/2,6,S.W-w-6);let r=0;while(r<2&&x0<E[r]+8)r++;E[r]=x0+w;const y=14+r*24;e.style.transform=`translate(${x0}px,${y}px)`;e.classList.toggle('on',sel===e.dataset.i);e.style.opacity=sel&&sel!==e.dataset.i?.35:1;h+=`<path d="M${q[0].toFixed(1)},${y+23}V${Math.max(y+26,q[1]-S.H*.13).toFixed(1)}" opacity="${sel&&sel!==e.dataset.i?.15:.6}"/>`});sv.setAttribute('viewBox',`0 0 ${S.W} ${S.H}`);sv.innerHTML=h};
 el.onclick=e=>{const g=n=>e.target.closest(`[data-h3${n}]`)?.dataset['h3'+n];let v;if((v=g('k'))!=null){e.stopPropagation();if(S)scene(v)}else if((v=g('p'))!=null){/* 自動輪播時點到同一項，是要停在這裡，不是取消 */const au=k==='money'&&!pin;pin=true;set(!au&&sel===v?null:v)}else if((v=g('c'))!=null){cn=+v;side()}
  else if((v=g('w'))!=null){const x=W.find(q=>q.i===+v),mx=wide()?7:5;if(pick.includes(x)){if(pick.length>1)pick=pick.filter(q=>q!==x)}else{if(pick.length>=mx)pick.shift();pick=[...pick,x]}scene('line')}
  else{const a=e.target.closest('.lbs a');if(a){e.preventDefault();e.stopPropagation();set(sel===a.dataset.pt?null:a.dataset.pt)}}};
 ex.oninput=()=>{auto=0;S?.setT(ex.value/100);ex.style.setProperty('--v',ex.value+'%')};
 const go=async()=>{E3=window.EA_3||(await load('parts.js'),window.EA_3);if(me!==tok||!st.isConnected)return;S=await E3.stage(st);if(!S||me!==tok||!st.isConnected)return;T3={S,E3};S.ro?.disconnect();S.ro=new ResizeObserver(()=>{if(S.m){fit();S.render()}});await scene(k);if(me!==tok)return;S.ro.observe(st);
  E3.drag(st,{tap:(x,y)=>{if(k==='line')return;const q=S.pick(x,y);if(k==='money'){if(!BN.some(b=>b[0]===q))return;const au=!pin;pin=true;if(au)return set(q)}set(q&&q!==sel&&(SC[k].p?SC[k].p.some(p=>p[0]===q):1)?q:null)}});let vis=true;io=new IntersectionObserver(a=>vis=a[0].isIntersecting);io.observe(st);
  E3.run((dt,t)=>{if(!st.isConnected||me!==tok)return false;if(!vis||st.classList.contains('wait'))return;at0=at0||t;const s=Math.max(0,t-at0)/1000;
   if(auto){const v=sm((s-1.6)/1.9);S.setT(v,true);ex.value=v*100;ex.style.setProperty('--v',v*100+'%');if(v>=1)auto=0}
   if(k==='money'&&!pin&&!RM){const i=Math.floor(s/3.2)%4;if(i!==lastC){lastC=i;set(i?BN[i-1][0]:null)}}
   if(!RM)S.oy=Math.sin(s*.35)*(k==='line'?.05:.14);S.step(dt,RM);if(RM){S.yaw=S.ty;S.pitch=S.tp}S.render();if(tg.firstChild)tags();if(L)L.draw(wide()?k==='hand'?sm((s-.8)/.8):sm((S.t-.72)/.24):0,sel,{l:16,r:16,t:30,b:70})})};
 side();/* 進到畫面才下載模型 */const w=new IntersectionObserver(a=>{if(a[0].isIntersecting){w.disconnect();go().catch(e=>console.warn('3D',e))}},{rootMargin:'200px'});w.observe(st)};
function stop(){tok++;io?.disconnect();io=null;if(T3){T3.E3.stop();T3.S.ro?.disconnect();for(const Q of T3.S.m?.parts.values()||[])Q.glow=null;T3.S.sel=null;T3.S.speed=1;document.querySelector('.rbst .gl')?.remove();T3=null}}
EA_h3.stop=stop;
})();
