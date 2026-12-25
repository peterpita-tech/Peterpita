/* 產品拆解：3D 模型的每個零件，對應到做這個零件的台股公司。畫面引擎在 parts3d.js。 */
(()=>{
/* 零件：[模型裡的代號, 名稱, 作用, [[股票代號, 做什麼]…], 補充] */
const PD={
accel:{n:'AI 加速器',en:'AI Accelerator',s:'先進封裝模組',c:['CoWoS','HBM','ABF 載板'],p:[
 ['cold','水冷板','貼著晶片帶走熱量，冷卻液從兩個接頭進出。',[['3017','水冷板與液冷系統'],['3324','水冷板與液冷模組'],['3483','水冷板與散熱模組']]],
 ['lid','均熱片','蓋住晶片，把熱平均傳到上方的水冷板。',[['3653','GPU 與 CPU 用的均熱片'],['2486','均熱片，另有導線架']]],
 ['die','運算晶粒','負責運算的核心，用最先進的製程製造。',[['2330','晶圓代工'],['3661','客製化晶片設計服務'],['3443','客製化晶片設計服務'],['2454','客製化 AI 晶片設計']]],
 ['hbm','高頻寬記憶體','多層記憶體直立堆疊，緊貼運算晶粒。',[['6239','布局 HBM 封裝']],'記憶體本身由 SK 海力士、三星與美光生產，台灣沒有主要製造商。'],
 ['inter','矽中介層','讓運算晶粒與記憶體在同一片矽上高速互連。',[['2330','CoWoS 先進封裝'],['3711','2.5D 與 3D 先進封裝']]],
 ['abf','ABF 載板','把晶片的細微線路放大，接到下方電路板。',[['3037','ABF 載板'],['8046','ABF 載板'],['3189','ABF 與 BT 載板']]],
 ['ball','錫球','載板與電路板之間的焊接點。',[['3305','錫球與錫膏']]],
 ['board','加速器電路板','供電、傳輸訊號，承載整個模組。',[['2368','高層數電路板'],['2383','高速銅箔基板'],['6274','高速銅箔基板'],['6213','高速銅箔基板']]]],
 x:['不在產品裡，生產時會用到',[['6187','點膠與散熱貼合設備'],['3131','濕製程設備'],['3583','濕製程設備'],['6515','晶片測試座'],['6223','晶圓探針卡'],['6510','探針卡與測試板'],['2449','晶圓與成品測試']]]},
rack:{n:'AI 伺服器機櫃',en:'AI Server Rack',s:'液冷整機櫃',c:['AI 伺服器','液冷','BBU'],p:[
 ['frame','機櫃','整櫃的骨架，承重並固定所有設備。',[['3693','機櫃、機殼與準系統'],['6669','整機櫃伺服器']]],
 ['power','電源架','把交流電轉成機櫃用的直流電。',[['2308','伺服器電源'],['2301','伺服器電源與電源櫃']]],
 ['tray','運算托盤','每一層是一台伺服器，裝著 CPU 與 GPU。',[['2317','AI 伺服器代工'],['2382','AI 伺服器代工'],['3231','AI 伺服器與 GPU 基板'],['2356','AI 伺服器代工']]],
 ['mobo','主機板','連接處理器、記憶體與網路。',[['2368','高層數主機板'],['3044','伺服器電路板'],['2383','高速銅箔基板'],['5274','遠端管理晶片 BMC'],['3533','處理器插槽與水冷快接頭']]],
 ['plate','水冷板','壓在 GPU 與 CPU 上，用液體帶走熱量。',[['3017','水冷板與液冷系統'],['3324','水冷板與液冷模組'],['2421','水冷板與伺服器風扇'],['3483','水冷板']]],
 ['case','托盤機殼','保護每一層的零件，正面留通風孔。',[['8210','伺服器機殼'],['3013','伺服器機殼與組裝']]],
 ['rail','滑軌','讓很重的托盤可以拉出來維修。',[['2059','伺服器滑軌'],['6584','高負重伺服器滑軌']]],
 ['switch','交換器托盤','讓所有 GPU 互相交換資料。',[['2345','資料中心交換器'],['4977','光收發模組'],['3163','光纖被動元件'],['3450','雷射元件封測']]],
 ['bbu','備援電池','停電時先撐住，讓資料來得及保存。',[['3211','伺服器備援電池'],['6781','伺服器備援電池'],['4931','備援電池系統']]],
 ['manifold','分歧管','把冷卻液分送到每一層托盤。',[['3338','冷卻分配歧管'],['8996','液冷零組件，供應散熱模組廠']]],
 ['cdu','冷卻液分配單元','用幫浦推動冷卻液，再把熱交換出去。',[['3017','CDU 冷卻系統'],['3338','CDU'],['2421','機櫃內 CDU'],['6125','機櫃內 CDU']]],
 ['cable','背板線束','在機櫃背面連接各層，傳送訊號與電力。',[['3665','高速線束與電力連接器']]]]},
phone:{n:'智慧型手機',en:'Smartphone',s:'旗艦機型的典型結構',c:['智慧型手機','Apple','MLCC'],p:[
 ['disp','螢幕與觸控','玻璃、觸控層與面板貼合成一片。',[['3673','觸控模組'],['6456','觸控與顯示模組貼合'],['3034','AMOLED 驅動 IC'],['4961','AMOLED 驅動 IC']]],
 ['frame','中框與背蓋','決定強度與外觀，也是天線的一部分。',[['2354','鎂鋁合金機殼'],['2474','金屬機殼，以筆電為主']]],
 ['vc','均溫板','把處理器的熱攤開到整個機身。',[['3483','手機超薄均溫板'],['6230','均熱板與散熱模組']]],
 ['board','主機板','高密度電路板，放得下上千顆元件。',[['4958','類載板與 HDI'],['2313','高階 HDI 板'],['3037','HDI 板與軟硬結合板']]],
 ['soc','處理器','整支手機的運算核心。',[['2454','手機系統單晶片'],['2330','晶圓代工']]],
 ['rf','射頻元件','放大並切換無線訊號。',[['3105','功率放大器代工'],['8086','功率放大器代工'],['2455','砷化鎵磊晶片']]],
 ['mlcc','被動元件','穩定電壓、過濾雜訊，一支手機用上千顆。',[['2327','MLCC、電阻與電感'],['2492','MLCC 與電阻']]],
 ['batt','電池模組','電芯加上保護電路。',[['6121','電池模組']]],
 ['fpc','軟板','可以彎折的電路，連接各個模組。',[['4958','軟性電路板'],['6269','軟板與天線軟板'],['6153','軟性電路板']]],
 ['cam','相機鏡頭','多片鏡片疊成一組，鏡片越多越難做。',[['3008','高階塑膠鏡頭'],['3406','塑膠鏡頭'],['3019','潛望式鏡頭用稜鏡']]],
 ['spk','揚聲器與麥克風','把電訊號變成聲音，也負責收音。',[['2439','揚聲器、受話器與麥克風']]]],
 x:['組裝與摺疊機',[['2317','整機組裝'],['4938','整機組裝'],['3376','轉軸'],['3548','摺疊手機轉軸'],['6805','摺疊手機轉軸']]]},
ev:{n:'電動車',en:'Electric Vehicle',s:'雙馬達四輪驅動的典型結構',c:['電動車','車用電子'],p:[
 ['body','車身與底盤','外殼、保險桿與承重骨架。',[['1319','保險桿與車身外觀件']]],
 ['lamp','車燈','LED 頭燈與貫穿式尾燈。',[['3346','車用 LED 燈模組']]],
 ['hud','座艙顯示','儀表、中控螢幕與抬頭顯示。',[['2497','抬頭顯示器'],['2409','車用面板']]],
 ['sense','鏡頭與雷達','看見周圍，提供輔助駕駛判斷。',[['3019','車載鏡頭'],['6209','車載鏡頭'],['3362','車用鏡頭'],['2231','毫米波雷達'],['3552','超音波感測器與環景影像'],['6271','車用影像感測器封裝']]],
 ['ecu','車用電腦','處理感測資料，控制全車。',[['2355','車用電路板'],['3044','車用電路板'],['2454','車用晶片']]],
 ['batt','電池包','全車最重、成本最高的部分。',[['4739','正極材料的前驅物'],['4721','正極材料的前驅物'],['3665','電池管理系統線束']]],
 ['inv','逆變器與功率元件','把電池的直流電轉成馬達用的交流電。',[['2481','功率半導體'],['5425','車用功率元件'],['2351','功率元件導線架'],['5285','功率模組導線架']]],
 ['motor','驅動馬達','定子的銅線通電後帶動轉子。',[['1504','電動車動力系統']]],
 ['gear','減速齒輪','降低轉速、放大扭力，再傳到車輪。',[['1536','電動車減速齒輪'],['4551','變速與轉向的精密件']]],
 ['obc','車載充電器','把插座的交流電轉成直流電，充進電池。',[['6282','車載充電器'],['2308','電動車充電與電源']]],
 ['port','充電口','高壓連接器與充電線路。',[['3003','高壓連接器與充電槍'],['2457','充電樁']]],
 ['wheel','輪圈、輪胎與煞車','車子唯一接觸地面的零件。',[['1563','鍛造鋁圈'],['2105','輪胎'],['2101','輪胎，有電動車專用胎'],['4557','煞車總泵與分泵']]]],
 x:['整車與平台',[['2201','整車組裝，與鴻海合資電動車'],['2317','電動車平台與代工']]]}};
const O=['accel','rack','phone','ev'];
const RM=matchMedia('(prefers-reduced-motion:reduce)'),wide=()=>innerWidth>900,cl=(x,a=0,b=1)=>Math.min(b,Math.max(a,x)),sm=x=>{x=cl(x);return x*x*(3-2*x)};
const ix=c=>byCode.get('tw:'+c),co=([c,w])=>{const i=ix(c);return i==null?'':`<a href="#/stock/${esc(M.s[i])}"><b>${esc(M.n[i])}<small>${c}</small></b><span class="num">${px(M.px[i])}</span><span class="num ${ud(M.ch[i])}">${P(M.ch[i]==null?null:M.ch[i]/100,2)}</span><em>${esc(w)}</em></a>`},nm=c=>{const i=ix(c);return i==null?c:M.n[i].replace(/\*$/,'')};
const firms=d=>new Set(d.p.flatMap(p=>p[3].map(x=>x[0])).concat((d.x?.[1]||[]).map(x=>x[0])).filter(c=>ix(c)!=null));
/* ---------- 畫布：整站只有一個，換頁時搬過去 ---------- */
let S=null,cv=null,bad=false,raf=0,loop=null,last=0,slow=0,cnt=0;
async function stage(box){await load('parts3d.js');if(!S&&!bad){try{cv=document.createElement('canvas');cv.className='gl';cv.setAttribute('role','img');S=new EA3D.Stage(cv,{lite:!wide()||(navigator.hardwareConcurrency||8)<=4});window.EA_S=S}catch(e){bad=true;console.warn('WebGL',e)}}
  if(bad){box.insertAdjacentHTML('afterbegin','<p class="nogl">這個瀏覽器沒有開啟 3D 繪圖（WebGL），零件與公司清單仍可使用。</p>');return null}box.prepend(cv);theme();return S}
const theme=()=>{if(!S)return;const l=root.dataset.theme==='light';S.palette(l?{c0:'#a9b2ba',c1:'#eaecee',d0:'#26272a',d1:'#46484d'}:{c0:'#1b1c1e',c1:'#3b3d41',d0:'#1f2022',d1:'#414347'})};
const run=f=>{cancelAnimationFrame(raf);loop=f;last=0;const tick=t=>{if(loop!==f)return;raf=requestAnimationFrame(tick);if(document.hidden)return;const dt=last?Math.min(.05,(t-last)/1000):.016;if(f(dt,t)===false)return;
  /* 跑不動時先降解析度，再停掉背景波動 */if(last){const g=t-last;slow=slow*.94+g*.06;if(++cnt>50&&slow>42&&!S.eco){S.eco=1;S.o.lite=true;S.resize(S.W,S.H,1);cnt=0;slow=20}else if(cnt>90&&slow>60&&S.eco===1)S.eco=2}last=t};raf=requestAnimationFrame(tick)};
const stop=()=>{cancelAnimationFrame(raf);loop=null};
/* 指標拖曳旋轉；左右拖才旋轉，手機上下滑保留給捲動 */
function drag(el,on){let p=null,mv=0;el.addEventListener('pointerdown',e=>{if(e.button||e.target.closest('a,button,input'))return;p=[e.clientX,e.clientY];mv=0;if(S){S.held=true;S.vy=0}el.setPointerCapture?.(e.pointerId);el.classList.add('grab')});
  el.addEventListener('pointermove',e=>{if(!p||!S)return;const dx=e.clientX-p[0],dy=e.clientY-p[1];p=[e.clientX,e.clientY];mv+=Math.abs(dx)+Math.abs(dy);S.drag(-dx,e.pointerType==='touch'?0:dy);on.move?.()});
  const up=e=>{if(!p)return;p=null;if(S){S.held=false;if(performance.now()-S.dt0>90)S.vy=0}el.classList.remove('grab');if(mv<6&&e.type==='pointerup'){const r=cv.getBoundingClientRect();on.tap?.(e.clientX-r.left,e.clientY-r.top)}};el.addEventListener('pointerup',up);el.addEventListener('pointercancel',up)}
/* ---------- 標籤與引線 ---------- */
function labels(box,d,href){box.innerHTML=`<svg aria-hidden="true"></svg>${d.p.map((p,i)=>`<a class="lb" href="${href(p[0])}" data-pt="${p[0]}"><b>${p[1]}</b><small>${p[3].slice(0,2).map(x=>esc(nm(x[0]))).join('、')}${p[3].length>2?` 等 ${p[3].length} 家`:''}</small></a>`).join('')}`;
  const A=[...box.querySelectorAll('.lb')],svg=box.querySelector('svg');let side={},ck='';return{A,draw(op,sel,m={l:44,r:44,t:92,b:104}){const k=op<.02;box.style.opacity=op;box.style.visibility=k?'hidden':'visible';if(k)return;const W=S.W,H=S.H,Q=S.points(),L=d.p.map(p=>[p[0],...Q[p[0]]]);
    const s=[...L].sort((a,b)=>a[1]-b[1]),h=Math.ceil(L.length/2);s.forEach((x,i)=>{const w=i<h?0:1;if(side[x[0]]==null||Math.abs(i-h+.5)>1.2)side[x[0]]=w});let out='';
    for(const w of[0,1]){const G=L.filter(x=>side[x[0]]===w).sort((a,b)=>a[2]-b[2]),n=G.length,gap=Math.min(64,(H-m.t-m.b)/Math.max(1,n));let y=G.map(g=>cl(g[2],m.t,H-m.b));for(let r=0;r<40;r++)for(let i=1;i<n;i++){const o=gap-(y[i]-y[i-1]);if(o>0){y[i-1]-=o/2;y[i]+=o/2}}const lo=m.t-Math.min(...y);if(lo>0)y=y.map(v=>v+lo);const hi=Math.max(...y)-(H-m.b);if(hi>0)y=y.map(v=>v-hi);
      G.forEach((g,i)=>{const a=A.find(e=>e.dataset.pt===g[0]),wd=a._w||(a._w=a.offsetWidth),x=w?W-m.r-wd:m.l;a.style.transform=`translate(${x.toFixed(1)}px,${(y[i]-22).toFixed(1)}px)`;a.classList.toggle('rt',!!w);const dim=sel&&sel!==g[0];a.classList.toggle('dim',!!dim);const x0=w?x-10:x+wd+10,e=w?x0-26:x0+26;out+=`<path d="M${x0.toFixed(1)},${y[i].toFixed(1)}H${e.toFixed(1)}L${g[1].toFixed(1)},${g[2].toFixed(1)}" opacity="${dim?.18:.75}"/><circle cx="${g[1].toFixed(1)}" cy="${g[2].toFixed(1)}" r="${sel===g[0]?5:3}" opacity="${dim?.25:1}"/>`})}svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.innerHTML=out}}}
/* ---------- 首頁 ---------- */
window.EA_home=async el=>{const br=tw=>{let n=0,u=0,d=0;for(let i=0;i<M.N;i++)if(isTW(i)===tw&&M.cap[i]!=null&&M.ch[i]!=null){n++;M.ch[i]>0?u++:M.ch[i]<0&&d++}return{n,u,d}},a=br(true),b=br(false),d=PD.accel,F0=new Set(O.flatMap(k=>[...firms(PD[k])])).size;
  el.innerHTML=`<section class="tale" id="tale"><div class="pin" id="pin">
    <div class="copy" id="c0"><h1>拆開產品，<br>看見台灣供應鏈。</h1><p>AI 加速器有八組零件，每一組都找得到台灣公司。背後的圖案是兩個波源互相干涉，左邊是台股，右邊是美股，強弱跟著最近一個交易日的上漲家數比例。</p><div class="act"><button type="button" class="btn" id="go">看它拆開</button><a class="btn ol" href="#/today">今天的市場</a></div></div>
    <div class="lbs" id="lbs"></div><div class="cap" id="c1"><p id="ct"></p></div>
    <div class="copy" id="c2"><h2>換一個產品拆開看</h2><div class="pk">${O.map(k=>`<a href="#/parts/${k}"><b>${PD[k].n}</b><small>${PD[k].p.length} 組零件，${firms(PD[k]).size} 家台灣公司</small></a>`).join('')}</div></div></div></section>
  <div class="w home"><div class="sec">${sh('',`台股 ${Math.round(a.u/a.n*100)}% 上漲，美股 ${Math.round(b.u/b.n*100)}% 上漲`,`台股為 ${cl_('tw')}，美股為 ${cl_('us')}。`,`<a class="btn ol" href="#/today">看完整行情</a>`)}<div class="g2">${[['tw','台股漲幅前五',true],['us','美股漲幅前五',false]].map(([k,t,w])=>`<div class="card"><h3>${t}</h3><ul class="rk">${top5(w)}</ul></div>`).join('')}</div></div>
  <div class="sec">${sh('','從這裡開始')}<div class="pls go4">${[['#/stock','查一檔股票','價格、籌碼、財務、預估與供應鏈，四千九百多檔台股與美股放在同一頁看。'],['#/screen','用條件找股票','每個條件都附上過去的回測結果，先知道有沒有用再選。'],['#/strategy','看策略名單',`${ST?ST.tw.length+ST.us.length:14} 個策略目前符合的股票，以及 2011 年以來的績效。`],['#/library','讀筆記與供應鏈','一千七百多家台股公司的上下游，以及 54 本書的筆記。']].map(([u,t,p])=>`<a href="${u}"><h3>${t}</h3><span>${p}</span></a>`).join('')}</div></div></div>`;
  const at=location.hash,tale=$('#tale'),pin=$('#pin');document.body.classList.add('over');
  $('#go').onclick=()=>scrollTo({top:tale.offsetTop+(tale.offsetHeight-innerHeight)*.5,behavior:RM.matches?'auto':'smooth'});
  if(!await stage(pin)){tale.classList.add('flat');return}if(location.hash!==at)return;const L=labels($('#lbs'),d,k=>'#/parts/accel/'+k);S.show('accel');S.sel=null;S.focus=false;S.fz=0;S.home(true);S.floatAmp=RM.matches?0:.012;S.U.uAmp.value.set(.35+a.u/a.n,.35+b.u/b.n);S.U.uD.value=root.dataset.theme==='light'?0:.0;S.dark=0;S.left=1;S.dots=1;S.setT(0,true);S.oy=0;S.op=0;
  const size=()=>{const r=pin.getBoundingClientRect();S.resize(r.width,r.height)};size();S.ro?.disconnect();S.ro=new ResizeObserver(()=>{size();S.render()});S.ro.observe(pin);drag(pin,{tap:(x,y)=>{if(S.t<.5)return;const k=S.pick(x,y);if(k)location.hash='#/parts/accel/'+k}});
  const c0=$('#c0'),c1=$('#c1'),c2=$('#c2'),ct=$('#ct'),seq=d.p,show=(e,o,y=0)=>{e.style.opacity=o;e.style.visibility=o<.02?'hidden':'visible';e.style.transform=y?`translateY(${y}px)`:''};let tone='',cur=-1,cv2=true;
  const io=new IntersectionObserver(e=>{cv2=e[0].isIntersecting;if(pin.isConnected)document.body.classList.toggle('past',!cv2)},{rootMargin:'-62px 0px 0px 0px'});io.observe(pin);
  run((dt,t)=>{if(!pin.isConnected){io.disconnect();return false}if(!cv2)return;document.body.classList.toggle('past',tale.getBoundingClientRect().bottom<innerHeight-4);const q=cl((scrollY-tale.offsetTop)/(tale.offsetHeight-innerHeight)),lt=root.dataset.theme==='light',big=wide();
    const ex=q<.5?sm((q-.08)/.34):1-sm((q-.74)/.2),dk=q<.5?sm((q-.06)/.2):1-sm((q-.8)/.16);S.setT(ex,RM.matches);S.dark=dk;S.left=1-dk;
    const k0=1-sm((q-.02)/.09),k2=sm((q-.93)/.06);S.U.uV.value=big?0:1-dk;S.shift=big?[.4*(1-dk),(.03+.09*k2)*(1-dk)]:[0,.2*(1-dk)+.06];S.box=big?[mix(.55,.6,dk),mix(.78,.8,dk)]:[.92,mix(.5,.62,dk)];S.oy=(q-.5)*1.5*dk+(RM.matches?0:Math.sin(t/4200)*.05);S.op=Math.sin(cl((q-.42)/.34)*Math.PI)*.22;
    show(c0,k0,-(1-k0)*40);show(c2,k2,(1-k2)*30);L.draw(big?sm((ex-.82)/.16)*(q>.3?1:0):0,null);
    /* 手機放不下引線，改成一次介紹一個零件 */const s=big?0:sm((ex-.7)/.2);show(c1,s);if(s>.02){const i=Math.min(seq.length-1,Math.floor(cl((q-.34)/.44)*seq.length));if(i!==cur){cur=i;const p=seq[i];ct.innerHTML=`<b>${p[1]}</b>${p[3].map(x=>esc(nm(x[0]))).join('、')}`;S.sel=p[0]}}else if(cur>=0){cur=-1;S.sel=null}
    const n=!lt||dk>.5?'on-dark':'on-light';if(n!==tone){document.body.classList.remove('on-dark','on-light');document.body.classList.add(tone=n)}
    if(S.eco===2&&!S.moving()&&S._q===q)return;S._q=q;S.step(dt,RM.matches||S.eco===2);if(RM.matches){S.yaw=S.ty;S.pitch=S.tp}S.render()})};
const mix=(a,b,t)=>a+(b-a)*t,cl_=k=>`${md(M.date[k])} ${M.live?.[k]?'盤中':'收盤'}`;
const top5=tw=>{const L=[];for(let i=0;i<M.N;i++)if(isTW(i)===tw&&M.cap[i]>=(tw?309:300)&&M.ch[i]!=null)L.push(i);return L.sort((a,b)=>M.ch[b]-M.ch[a]).slice(0,5).map(i=>row(M.s[i])).join('')};
/* ---------- 拆解頁 ---------- */
let lastT=null;
window.EA_parts=async(el,a)=>{let[k,part]=(a||'').split('/');if(!PD[k])k='accel';const d=PD[k];if(!d.p.some(p=>p[0]===part))part='';const same=$('#ptp')&&S&&S.id===k&&$('#ptp').dataset.k===k;
  const panel=()=>{const p=d.p.find(x=>x[0]===part);$('#pb').innerHTML=p?`<p><a class="bk" href="#/parts/${k}">全部零件</a></p><h2>${p[1]}</h2><p class="ds">${p[2]}</p><h3>台灣公司</h3><div class="fm">${p[3].map(co).join('')}</div>${p[4]?`<p class="nt">${p[4]}</p>`:''}<div class="nx">${(i=>[[d.p[(i+d.p.length-1)%d.p.length],'上一個'],[d.p[(i+1)%d.p.length],'下一個']])(d.p.indexOf(p)).map(([q,t],i)=>`<a class="btn${i?'':' ol'}" href="#/parts/${k}/${q[0]}">${t}：${q[1]}</a>`).join('')}</div>`
    :`<h3>零件</h3><div class="pl">${d.p.map((p,i)=>`<a href="#/parts/${k}/${p[0]}" data-hv="${p[0]}"><i class="num">${i+1}</i><b>${p[1]}</b><small>${p[3].map(x=>esc(nm(x[0]))).join('、')}</small></a>`).join('')}</div>${d.x?`<h3>${d.x[0]}</h3><div class="fm">${d.x[1].map(co).join('')}</div>`:''}<h3>相關供應鏈</h3><div class="chs">${d.c.map(c=>`<a class="pill" href="#/chain/${encodeURIComponent(c)}">${c}</a>`).join('')}</div><p class="nt">模型為示意，比例與排列經過簡化，不代表任何品牌的實際產品。公司與零件的對應來自本站供應鏈資料，由 AI 整理公開資訊而成，引用前請查公司公告。</p>`;
    $('#ptp').classList.toggle('one',!!p);if(S){S.sel=p?part:null;S.focus=!!p;for(const e of $$('#lbs .lb'))e.classList.toggle('on',e.dataset.pt===part)}};
  if(same){panel();$('#ptp').scrollTop=0;if(!wide()&&part)$('#pb').scrollIntoView({block:'start',behavior:RM.matches?'auto':'smooth'});return}
  el.innerHTML=`<div class="pt"><div class="stg on" id="stg"><div class="lbs" id="lbs"></div><div class="dts" id="dts"></div><div class="ctl"><span class="hs">拖動旋轉</span><label>拆解<input type="range" id="ex" min="0" max="100" value="0" aria-label="拆解程度"></label><button type="button" id="rs">復位視角</button></div></div>
   <aside class="ptp" id="ptp" data-k="${k}"><h1>${d.n}</h1><p class="sb">${d.s}</p><p class="ds">${d.p.length} 組零件，對應 ${firms(d).size} 家台灣公司。</p><div class="sw" role="group" aria-label="產品">${O.map(o=>`<a class="pill" href="#/parts/${o}"${o===k?' aria-current="true"':''}>${PD[o].n}</a>`).join('')}</div><div id="pb"></div></aside></div>`;
  document.body.classList.add('over','split');panel();const at=location.hash,stg=$('#stg'),ex=$('#ex');if(!await stage(stg))return;if(!stg.isConnected)return;
  S.show(k);S.sel=part||null;S.focus=!!part;S.fz=0;S.U.uV.value=0;S.floatAmp=0;S.shift=[0,0];S.oy=S.op=0;S.dark=1;S.left=0;S.dots=.8;S.U.uD.value=1;S.U.uL.value=0;S.home(true);S.setT(RM.matches?1:0,true);let auto=RM.matches?0:1,at0=0;ex.value=RM.matches?100:0;cv.setAttribute('aria-label',`${d.n} 3D 拆解圖`);
  const size=()=>{const r=stg.getBoundingClientRect();S.resize(r.width,r.height);S.box=wide()?[r.width>1180?.62:.54,.8]:[.9,.78]};size();S.ro?.disconnect();S.ro=new ResizeObserver(()=>{size();S.render()});S.ro.observe(stg);
  const L=labels($('#lbs'),d,q=>`#/parts/${k}/${q}`),D=$('#dts');D.innerHTML=d.p.map((p,i)=>`<a href="#/parts/${k}/${p[0]}" data-pt="${p[0]}" aria-label="${p[1]}">${i+1}</a>`).join('');const DA=[...D.children];
  const setX=v=>{auto=0;S.setT(v/100);ex.style.setProperty('--v',v+'%')};ex.oninput=()=>setX(+ex.value);$('#rs').onclick=()=>{S.home();S.setT(1);ex.value=100;setX(100);if(part)location.hash='#/parts/'+k};
  drag(stg,{tap:(x,y)=>{const q=S.pick(x,y);location.hash='#/parts/'+k+(q&&q!==part&&(q!==S.sel)?'/'+q:'')}});
  stg.addEventListener('wheel',e=>{if(!wide())return;e.preventDefault();ex.value=cl(+ex.value-e.deltaY*.06,0,100);setX(+ex.value)},{passive:false});
  el.onpointerover=e=>{const h=e.target.closest('[data-hv]');if(S&&!location.hash.split('/')[3])S.sel=h?h.dataset.hv:null};
  run((dt,t)=>{if(!stg.isConnected)return false;if(auto){at0=at0||t;const v=sm((t-at0-400)/2400);S.setT(v,true);ex.value=v*100;ex.style.setProperty('--v',v*100+'%');if(v>=1)auto=0}if(!wide()&&scrollY>stg.offsetHeight)return;S.step(dt,RM.matches||S.eco===2);if(RM.matches){S.yaw=S.ty;S.pitch=S.tp}S.render();const o=sm((S.t-.72)/.24);L.draw(wide()?o:0,S.sel);
    if(!wide()){const Q=S.points();for(const a of DA){const p=Q[a.dataset.pt];a.style.transform=`translate(${p[0]-13}px,${p[1]-13}px)`;const ot=p[1]<64||p[1]>S.H-62;a.style.opacity=ot?0:S.sel&&S.sel!==a.dataset.pt?.25:o;a.style.pointerEvents=ot||o<.5?'none':'';a.classList.toggle('on',S.sel===a.dataset.pt)}}})};
window.EA_leave=()=>{stop();document.body.classList.remove('over','past','split','on-dark','on-light');if(S){S.ro?.disconnect();cv.remove()}};
window.EA_theme=theme;window.EA_PD=PD;
})();
