/* 書籍筆記庫的 EPUB 閱讀器。檔案只在這台裝置的瀏覽器裡讀取，不會上傳。 */
(()=>{
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const LS={get(k,d){try{const v=localStorage.getItem(k);return v==null?d:JSON.parse(v)}catch{return d}},set(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch{}}};
const calm=()=>matchMedia('(prefers-reduced-motion:reduce)').matches;

/* ---------- 解壓縮：只讀需要的檔案，不把整本載入記憶體 ---------- */
async function unzip(blob){
  const n=blob.size,t0=Math.max(0,n-65557),T=new DataView(await blob.slice(t0).arrayBuffer());let p=T.byteLength-22;while(p>=0&&T.getUint32(p,true)!==0x06054b50)p--;
  if(p<0)throw new Error('檔案不完整，或不是 EPUB');
  const cs=T.getUint32(p+12,true),co=T.getUint32(p+16,true),buf=await blob.slice(co,co+cs).arrayBuffer(),C=new DataView(buf),dec=new TextDecoder,E=new Map,low=new Map;
  for(let o=0;o+46<=cs&&C.getUint32(o,true)===0x02014b50;){const nl=C.getUint16(o+28,true),xl=C.getUint16(o+30,true),cl=C.getUint16(o+32,true),name=dec.decode(new Uint8Array(buf,o+46,nl)),e={m:C.getUint16(o+10,true),c:C.getUint32(o+20,true),h:C.getUint32(o+42,true)};E.set(name,e);low.set(name.toLowerCase(),e);o+=46+nl+xl+cl}
  const get=k=>E.get(k)||low.get(k.toLowerCase())||null;
  const bytes=async k=>{const e=get(k);if(!e)throw new Error('找不到 '+k);const h=new DataView(await blob.slice(e.h,e.h+30).arrayBuffer()),s=e.h+30+h.getUint16(26,true)+h.getUint16(28,true),d=blob.slice(s,s+e.c);
    if(e.m===0)return d.arrayBuffer();if(e.m!==8)throw new Error('不支援的壓縮方式');return new Response(d.stream().pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer()};
  return{has:k=>!!get(k),bytes,text:async k=>dec.decode(await bytes(k))}}

/* ---------- 讀書目資料 ---------- */
function resolve(base,rel){try{const u=new URL(rel,'https://z/'+encodeURI(base));return{path:decodeURIComponent(u.pathname.slice(1)),frag:decodeURIComponent(u.hash.slice(1))}}catch{return{path:rel,frag:''}}}
const xml=t=>new DOMParser().parseFromString(t.replace(/^\uFEFF/,''),'application/xml'),tags=(el,n)=>[...el.getElementsByTagNameNS('*',n)],kids=(el,n)=>[...el.children].filter(c=>c.localName===n);
const MIME={jpg:'image/jpeg',jpeg:'image/jpeg',png:'image/png',gif:'image/gif',svg:'image/svg+xml',webp:'image/webp',ttf:'font/ttf',otf:'font/otf',woff:'font/woff',woff2:'font/woff2'},mimeOf=p=>MIME[p.split('.').pop().toLowerCase()]||'application/octet-stream';
async function parse(blob){
  const z=await unzip(blob);if(z.has('META-INF/rights.xml'))throw new Error('這本書有 DRM 保護，無法開啟');
  const rf=tags(xml(await z.text('META-INF/container.xml')),'rootfile')[0];if(!rf)throw new Error('不是有效的 EPUB');
  const op=rf.getAttribute('full-path'),opf=xml(await z.text(op)),man={},byPath={};
  for(const it of tags(opf,'item')){const m={path:resolve(op,it.getAttribute('href')||'').path,type:it.getAttribute('media-type')||'',props:it.getAttribute('properties')||'',id:it.getAttribute('id')};man[m.id]=m;byPath[m.path]=m}
  const sp=tags(opf,'spine')[0],spine=tags(opf,'itemref').map(r=>man[r.getAttribute('idref')]).filter(m=>m&&/html|xml/.test(m.type)&&z.has(m.path));if(!spine.length)throw new Error('書裡沒有可閱讀的內容');
  const md=tags(opf,'metadata')[0]||opf,title=(tags(md,'title')[0]?.textContent||'').trim()||'未命名',author=tags(md,'creator').map(e=>e.textContent.trim()).filter(Boolean).join('、'),all=Object.values(man);
  let cover=all.find(m=>/cover-image/.test(m.props));if(!cover){const c=tags(md,'meta').find(m=>m.getAttribute('name')==='cover');if(c)cover=man[c.getAttribute('content')]}
  if(!cover||!/^image/.test(cover.type))cover=all.find(m=>/^image\//.test(m.type)&&/cover/i.test(m.id+m.path))||all.find(m=>/^image\/(jpeg|png)/.test(m.type));
  let toc=[];const nav=all.find(m=>/\bnav\b/.test(m.props));
  try{if(nav){const N=tags(xml(await z.text(nav.path)),'nav'),tn=N.find(n=>(n.getAttribute('epub:type')||n.getAttributeNS('http://www.idpf.org/2007/ops','type')||'').includes('toc'))||N[0];
    const walk=(ol,d)=>{for(const li of kids(ol,'li')){const a=[...li.children].find(c=>/^(a|span)$/.test(c.localName)),h=a&&a.getAttribute('href');if(a){const r=h?resolve(nav.path,h):{path:'',frag:''};toc.push({label:a.textContent.replace(/\s+/g,' ').trim(),...r,dep:d})}for(const o of kids(li,'ol'))walk(o,d+1)}};const ol=tn&&kids(tn,'ol')[0];if(ol)walk(ol,0)}}catch{toc=[]}
  if(!toc.length){const nx=man[sp?.getAttribute('toc')]||all.find(m=>/ncx/.test(m.type));try{if(nx){const walk=(el,d)=>{for(const p of kids(el,'navPoint')){toc.push({label:(tags(p,'text')[0]?.textContent||'').trim(),...resolve(nx.path,tags(p,'content')[0]?.getAttribute('src')||''),dep:d});walk(p,d+1)}},nm=tags(xml(await z.text(nx.path)),'navMap')[0];if(nm)walk(nm,0)}}catch{toc=[]}}
  if(!toc.length)toc=spine.map((s,i)=>({label:`第 ${i+1} 節`,path:s.path,frag:'',dep:0}));for(const e of toc)e.idx=spine.findIndex(s=>s.path===e.path);
  return{z,title,author,byPath,spine,toc,cover}}
async function thumb(b){if(!b.cover)return'';try{const u=URL.createObjectURL(new Blob([await b.z.bytes(b.cover.path)],{type:b.cover.type||mimeOf(b.cover.path)})),im=new Image;await new Promise((r,j)=>{im.onload=r;im.onerror=j;im.src=u});const c=document.createElement('canvas'),w=240;c.width=w;c.height=Math.min(400,Math.round(w*(im.naturalHeight||360)/(im.naturalWidth||240)));c.getContext('2d').drawImage(im,0,0,w,Math.round(w*(im.naturalHeight||360)/(im.naturalWidth||240)));URL.revokeObjectURL(u);return c.toDataURL('image/jpeg',.8)}catch{return''}}

/* ---------- 介面 ---------- */
const CSS_UI=`
#er{position:fixed;inset:0;z-index:40;background:var(--bg);color:var(--ink);display:grid;grid-template-rows:auto minmax(0,1fr)}
.er-on,.er-on body{overflow:hidden}
#er .eb{display:flex;align-items:center;gap:2px;padding:6px max(10px,env(safe-area-inset-right,0px)) 6px max(10px,env(safe-area-inset-left,0px));border-bottom:1px solid var(--line);background:var(--bg);position:relative;z-index:3}
#er button{white-space:nowrap}#er .ib{border-color:transparent;background:none;padding:0 11px}#er .ib:hover{background:var(--raise)}#er .ib[aria-pressed=true]{background:var(--raise);color:var(--acc);font-weight:700}
#er .et{flex:1;font:700 16px/1.3 var(--serif);text-align:center;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;padding:0 8px}
#er .ew{position:relative;display:grid;grid-template-columns:minmax(0,1fr);min-height:0}
#er .es{display:none;flex-direction:column;border-right:1px solid var(--line);background:var(--bg);min-height:0}
#er[data-p] .ew{grid-template-columns:320px minmax(0,1fr)}#er[data-p] .es{display:flex}
#er .tb{display:flex;gap:2px;padding:8px;border-bottom:1px solid var(--line)}#er .tb button{flex:1;border-color:transparent;padding:0 6px}#er .tb button[aria-selected=true]{background:var(--raise);font-weight:700}
#er .pa{display:none;overflow:auto;flex:1;padding:8px}#er[data-p=toc] .p-toc,#er[data-p=mark] .p-mark,#er[data-p=find] .p-find{display:block}
#er .li{display:block;width:100%;text-align:left;white-space:normal;border-color:transparent;background:none;padding:9px 10px;line-height:1.45;min-height:40px}#er .li:hover{background:var(--panel)}#er .li[aria-current=true]{color:var(--acc);font-weight:700;background:var(--panel)}
#er .li small{display:block;color:var(--mut);font-size:14px}#er .mk{display:flex;border-bottom:1px solid var(--line)}#er .mk .li{flex:1}#er .mk button+button{border-color:transparent;padding:0 12px;color:var(--mut)}
#er .fm{display:flex;gap:6px;margin-bottom:8px}#er .fm input{flex:1;min-width:0}#er .hd{font-size:14px;color:var(--mut);margin:12px 10px 2px}#er mark{background:light-dark(#ffe58a,#6b5a1c);color:inherit}
#er .st{position:relative;min-height:0;background:var(--paper);color:var(--rt);--paper:light-dark(#fff,#16171a);--rt:light-dark(#1b1b1b,#d8d5ce);--hl:light-dark(#ffe58a,#6b5a12)}
#er .st[data-t=white]{--paper:#fff;--rt:#1b1b1b;--hl:#ffe58a;color-scheme:light}#er .st[data-t=sepia]{--paper:#f3ead7;--rt:#3a2e1d;--hl:#f2c96b;color-scheme:light}#er .st[data-t=green]{--paper:#e2eee5;--rt:#1d2b22;--hl:#f6dd7a;color-scheme:light}#er .st[data-t=night]{--paper:#121315;--rt:#bdb9b0;--hl:#5e4f12;color-scheme:dark}
#er .pg0{position:absolute;inset:0 0 54px;overflow:hidden;outline:0}#er .pg0.sc{overflow-y:auto}#er .pg0.v{writing-mode:vertical-rl}#er .pg0.v.sc{overflow-y:hidden;overflow-x:auto}
#er .ft{position:absolute;left:0;right:0;bottom:0;height:54px;display:flex;align-items:center;gap:8px;padding:0 8px;border-top:1px solid color-mix(in srgb,var(--rt) 14%,transparent);font-size:14px;color:color-mix(in srgb,var(--rt) 78%,transparent)}
#er .ft button{border-color:transparent;background:none;color:inherit}#er .ch0{max-width:36%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}#er .ft input{flex:1;min-width:60px;min-height:0;padding:0;accent-color:var(--acc);height:30px}#er .pc{width:3.2em;text-align:right;font-variant-numeric:tabular-nums}
#er .ld{position:absolute;inset:0;display:grid;place-items:center;background:var(--bg);color:var(--mut);z-index:2}
#er .sx{position:absolute;top:8px;right:10px;width:min(360px,calc(100% - 20px));max-height:calc(100% - 20px);overflow:auto;z-index:4;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:14px 16px 18px;box-shadow:0 18px 50px -12px #0006}
#er .rw0{display:grid;grid-template-columns:3em minmax(0,1fr) 2.4em;align-items:center;gap:10px;min-height:44px}#er .rw0 input{min-height:0;padding:0;accent-color:var(--acc)}#er .rw0 output{text-align:right;color:var(--mut);font-variant-numeric:tabular-nums}
#er fieldset{border:0;padding:0;margin:12px 0 0}#er legend{font-size:14px;color:var(--mut);padding:0;margin-bottom:6px}#er .sx .seg{display:flex}#er .sx .seg button{flex:1;padding:0 4px;font-size:15px}
#er .cv0{display:none}
@media(max-width:999px){#er[data-p] .ew{grid-template-columns:minmax(0,1fr)}#er .es{position:absolute;inset:0 auto 0 0;width:min(340px,88%);z-index:5;box-shadow:0 0 40px #0005}#er[data-p] .cv0{display:block;position:absolute;inset:0;z-index:4;border:0;border-radius:0;background:#0006;min-height:0}}
@media(max-width:760px){#er .et{display:none}#er .eb{justify-content:space-between}#er .ib{padding:0 8px;font-size:15px}#er .ch0{max-width:32%}}
@media(max-width:400px){#er .ib{padding:0 5px;font-size:14px}}
@media(min-width:1000px){.er-split #er{right:min(47vw,800px)}.er-split #rd{left:auto;width:min(47vw,800px);z-index:41;box-shadow:none}.er-split .scrim{display:none}}
`;
const BASE=`
.book{position:relative!important;box-sizing:border-box!important;padding:var(--pad)!important;margin:0 auto!important;border:0!important;text-indent:0;font-size:var(--fs)!important;line-height:var(--lh);color:var(--rt);overflow-wrap:break-word;text-align:start}
.book,.book :is(div,section,article,p,h1,h2,h3,h4,h5,h6,ul,ol,li,blockquote){writing-mode:inherit!important}
.book.ff,.book.ff :is(p,div,span,li,td,blockquote){font-family:var(--ff)!important}
.book :is(p,li){font-size:1em!important;line-height:var(--lh)!important}
.book :not(a,mark){color:inherit!important;background-color:transparent!important}
.book a{color:var(--acc)}.book :is(img,svg,video){max-width:100%;height:auto}.book mark{background:var(--hl);color:inherit;border-radius:2px}.book :is(h1,h2,h3,h4){line-height:1.35!important}
:host(.sc) .book{width:auto!important;height:auto!important;max-width:calc(40em + var(--pad)*2)!important;min-height:100%!important;columns:auto!important}
:host(.pp) .book{height:100%!important;width:100%!important;max-width:none!important;min-height:0!important;column-width:auto!important;column-count:var(--cols)!important;column-gap:calc(var(--pad)*2)!important;column-fill:auto!important}
:host(.pp) .book :is(img,svg){max-height:var(--ph);object-fit:contain}:host(.pp) .book :is(img,figure,svg,table){break-inside:avoid}
:host(.v) .book{height:100%!important;width:auto!important;min-width:100%!important;max-width:none!important;column-count:auto!important}:host(.v) .book :is(img,svg){max-height:var(--ph);max-width:none;width:auto}:host(.v.pp) .book :is(p,li){margin-block:0!important}
.end{position:absolute;top:0;width:1px;height:1px;display:none}`;
const FF={serif:'"Noto Serif TC","Songti TC","PMingLiU",serif',sans:'"Noto Sans TC","PingFang TC","Microsoft JhengHei",sans-serif',kai:'"LXGW WenKai TC","Kaiti TC","BiauKai","DFKai-SB",serif',orig:'inherit'};
const SEG=[['ff','字型',[['serif','明體'],['sans','黑體'],['kai','楷體'],['orig','原書']]],['th','底色',[['auto','自動'],['white','白'],['sepia','米黃'],['green','淡綠'],['night','夜間']]],['mode','翻閱',[['page','翻頁'],['scroll','捲動']]],['dir','排版',[['h','橫排'],['v','直排']]]];
const S=Object.assign({fs:19,lh:1.8,pad:36,ff:'serif',th:'auto',mode:'page',dir:'h'},LS.get('bn:set',{}));
let R=null,pg,sh,B=null,O={},cur=0,blobs={},ctext={},tok=0,stok=0,lastF=0,drag=false,tid=0;
const $=s=>R.querySelector(s),font=(u,i)=>{if(document.getElementById(i))return;const l=document.createElement('link');l.id=i;l.rel='stylesheet';l.href='https://fonts.googleapis.com/css2?family='+u+'&display=swap';document.head.append(l)};
const toast=m=>O.say?O.say(m):0;
function build(){
  const st=document.createElement('style');st.textContent=CSS_UI;const bf=document.createElement('style');bf.id='er-fonts';document.head.append(st,bf);
  R=document.createElement('div');R.id='er';R.hidden=true;R.setAttribute('role','dialog');R.setAttribute('aria-label','電子書閱讀器');
  R.innerHTML=`<div class="eb"><button type="button" class="ib" data-e="close">返回</button><div class="et"></div><button type="button" class="ib" data-e="toc">目錄</button><button type="button" class="ib" data-e="find">搜尋</button><button type="button" class="ib" data-e="mark">書籤</button><button type="button" class="ib" data-e="note">對照筆記</button><button type="button" class="ib" data-e="set" aria-pressed="false">設定</button></div>
  <div class="ew"><button type="button" class="cv0" data-e="hide" aria-label="關閉側欄"></button><aside class="es" aria-label="側欄"><div class="tb" role="tablist"><button type="button" role="tab" data-tab="toc">目錄</button><button type="button" role="tab" data-tab="mark">書籤</button><button type="button" role="tab" data-tab="find">搜尋</button></div>
  <div class="pa p-toc"></div><div class="pa p-mark"><button type="button" data-e="add" style="width:100%;margin-bottom:8px">在目前位置加書籤</button><div class="ml"></div></div><div class="pa p-find"><form class="fm"><input type="search" placeholder="搜尋全書" aria-label="搜尋全書" autocomplete="off"><button>搜尋</button></form><div class="fr0"></div></div></aside>
  <section class="st"><div class="pg0" tabindex="-1"></div><div class="ld" role="status">正在開啟…</div><div class="sx" hidden></div>
  <div class="ft"><button type="button" data-e="prev" aria-label="上一頁">上一頁</button><span class="ch0"></span><input type="range" min="0" max="1000" value="0" aria-label="全書進度"><span class="pc">0%</span><button type="button" data-e="next" aria-label="下一頁">下一頁</button></div></section></div>`;
  document.body.append(R);pg=$('.pg0');sh=pg.attachShadow({mode:'open'});
  $('.sx').innerHTML=`<div class="rw0"><label for="er-fs">字級</label><input id="er-fs" type="range" data-k="fs" min="14" max="34" step="1"><output></output></div><div class="rw0"><label for="er-lh">行距</label><input id="er-lh" type="range" data-k="lh" min="1.3" max="2.4" step="0.1"><output></output></div><div class="rw0"><label for="er-pad">邊距</label><input id="er-pad" type="range" data-k="pad" min="12" max="110" step="4"><output></output></div>`+SEG.map(([k,l,o])=>`<fieldset><legend>${l}</legend><div class="seg">${o.map(([v,t])=>`<button type="button" data-s="${k}" data-v="${v}">${t}</button>`).join('')}</div></fieldset>`).join('');
  bind();sync()}

async function resURL(p){if(blobs[p])return blobs[p];if(!B.z.has(p))return'';return blobs[p]=URL.createObjectURL(new Blob([await B.z.bytes(p)],{type:B.byPath[p]?.type||mimeOf(p)}))}
async function procCSS(css,base){css=css.replace(/@import[^;]+;/g,'').replace(/(-webkit-|-epub-|-ms-)?writing-mode\s*:[^;}]+;?/gi,'');
  for(const u of new Set([...css.matchAll(/url\(\s*(['"]?)([^'")]+)\1\s*\)/g)].map(m=>m[2]))){if(/^(data|blob|https?):/i.test(u))continue;const b=await resURL(resolve(base,u).path).catch(()=>'');if(b)css=css.split(u).join(b)}
  let fonts='';css=css.replace(/@font-face\s*{[^}]*}/g,m=>{fonts+=m+'\n';return''}).replace(/(^|[\s,{}>+~(])(html|body)(?=[\s,{.#:\[>+~)])/gi,'$1.book');return{css,fonts}}
const tn=root=>{const o=[],w=document.createTreeWalker(root,NodeFilter.SHOW_TEXT,{acceptNode:n=>/^(script|style)$/i.test(n.parentNode?.localName||'')?2:1});let n;while(n=w.nextNode())o.push(n);return o};
async function chapDoc(i){const t=(await B.z.text(B.spine[i].path)).replace(/^\uFEFF/,'');let d=new DOMParser().parseFromString(t,'application/xhtml+xml');if(d.getElementsByTagName('parsererror').length)d=new DOMParser().parseFromString(t,'text/html');return d}
async function render(i,at){
  i=Math.max(0,Math.min(B.spine.length-1,i));const k=++tok,p=B.spine[i].path;let d;try{d=await chapDoc(i)}catch{toast('這一章無法讀取');return}
  let css='',fonts='';for(const el of [...d.querySelectorAll('link,style')]){if(el.localName==='link'){if(/stylesheet/i.test(el.getAttribute('rel')||'')){const r=resolve(p,el.getAttribute('href')||'');try{const o=await procCSS(await B.z.text(r.path),r.path);css+=o.css;fonts+=o.fonts}catch{}}}else{const o=await procCSS(el.textContent,p);css+=o.css;fonts+=o.fonts}el.remove()}
  const body=d.body||tags(d,'body')[0],box=document.createElement('div');
  if(body){for(const el of body.querySelectorAll('script,iframe,object,embed,form,input,button,textarea,select,meta,base'))el.remove();
    for(const el of body.querySelectorAll('*'))for(const a of [...el.attributes])if(/^on/i.test(a.name))el.removeAttribute(a.name);
    for(const el of body.querySelectorAll('img,image,video,audio,source'))for(const an of ['src','href','xlink:href','poster']){const v=el.getAttribute(an);if(!v||/^(data|blob):/i.test(v))continue;if(/^https?:/i.test(v)){el.removeAttribute(an);continue}const u=await resURL(resolve(p,v).path).catch(()=>'');if(an==='xlink:href')el.setAttributeNS('http://www.w3.org/1999/xlink','xlink:href',u);else el.setAttribute(an,u)}
    for(const a of body.querySelectorAll('a[href]')){const h=a.getAttribute('href');if(/^https?:/i.test(h)){a.setAttribute('target','_blank');a.setAttribute('rel','noopener')}else if(/^[a-z][a-z0-9+.-]*:/i.test(h))a.removeAttribute('href');else{const r=resolve(p,h);a.setAttribute('data-go',r.path+'#'+r.frag);a.setAttribute('href','#')}}
    for(const c of [...body.childNodes])box.appendChild(document.importNode(c,true))}
  if(k!==tok||!B)return;box.className='book '+(body?.getAttribute('class')||'');const end=document.createElement('div');end.className='end';box.appendChild(end);
  const F=document.getElementById('er-fonts');if(fonts&&!F.textContent.includes(fonts))F.textContent+=fonts;
  const s1=document.createElement('style'),s0=document.createElement('style');s1.textContent=css;s0.textContent=BASE;sh.replaceChildren(s1,s0,box);cur=i;layout();
  await Promise.race([Promise.all([...box.querySelectorAll('img')].filter(m=>!m.complete).map(m=>new Promise(r=>{m.onload=m.onerror=r}))),new Promise(r=>setTimeout(r,1500))]);
  if(k!==tok||!B)return;layout();place(at);$('.ld').hidden=true;
  for(const b of R.querySelectorAll('.p-toc button'))b.setAttribute('aria-current',B.toc[+b.dataset.i].idx===cur);const a=R.querySelector('.p-toc [aria-current=true]');if(a&&R.dataset.p==='toc')a.scrollIntoView({block:'nearest'});upd();save()}

/* ---------- 版面與翻頁 ---------- */
const isX=()=>S.mode==='page'||S.dir==='v',sgn=()=>S.dir==='v'?-1:1,maxS=()=>Math.max(0,isX()?pg.scrollWidth-pg.clientWidth:pg.scrollHeight-pg.clientHeight),getS=()=>isX()?Math.abs(pg.scrollLeft):pg.scrollTop;
function setS(v,sm){v=Math.max(0,Math.min(maxS(),v));pg.scrollTo({...(isX()?{left:sgn()*v}:{top:v}),behavior:sm&&!calm()?'smooth':'instant'})}
const padPx=()=>parseFloat(pg.style.getPropertyValue('--pad'))||24;
function step(){if(S.dir==='v'){const a=S.fs*S.lh,w=pg.clientWidth-2*padPx();return S.mode==='page'?Math.max(a,Math.floor(w/a)*a):pg.clientWidth*.9}return S.mode==='page'?pg.clientWidth:pg.clientHeight*.9}
const snap=v=>S.mode==='page'?Math.round(v/step())*step():v;
function layout(){const W=pg.clientWidth,H=pg.clientHeight,v=S.dir==='v',paged=S.mode==='page',two=paged&&!v&&W>=980,pad=Math.round(Math.min(S.pad*(W>=700?1.35:1),W*.06+10)),st=pg.style;
  pg.className='pg0 '+(paged?'pp':'sc')+(v?' v':'');st.setProperty('--pad',pad+'px');st.setProperty('--cols',two?2:1);st.setProperty('--ph',Math.max(120,H-2*pad)+'px');st.setProperty('--fs',S.fs+'px');st.setProperty('--lh',S.lh);st.setProperty('--ff',FF[S.ff]||'inherit');st.maskImage=st.webkitMaskImage='';
  const box=sh.querySelector('.book'),end=sh.querySelector('.end');if(!box)return;box.classList.toggle('ff',S.ff!=='orig');end.style.left=end.style.right='';end.style.display='none';if(!paged)return;const s=step();end.style.display='block';
  if(v){const N=Math.max(1,Math.ceil((pg.scrollWidth-W)/s-.01)+1);end.style.right=((N-1)*s+W-1)+'px';const a=S.fs*S.lh,cut=Math.max(0,W-pad-Math.floor((W-2*pad)/a)*a);st.maskImage=st.webkitMaskImage=`linear-gradient(90deg,transparent ${cut}px,#000 ${cut}px)`}
  else end.style.left=(Math.max(1,Math.ceil((pg.scrollWidth-2)/W))*W-1)+'px'}
function toEl(el){if(S.mode!=='page'){el.scrollIntoView({block:'center',inline:'center'});return}const r=el.getBoundingClientRect(),q=pg.getBoundingClientRect(),s=step(),v=S.dir==='v'?getS()+(q.right-r.right):getS()+(r.left-q.left);setS(Math.floor((v+2)/s)*s)}
function place(at){if(!at||at==='start')return setS(0);if(at==='end')return setS(snap(maxS()));if(at.frac!=null)return setS(snap(at.frac*maxS()));
  if(at.frag){const el=sh.getElementById(at.frag)||sh.querySelector(`[name="${CSS.escape(at.frag)}"]`);return el?toEl(el):setS(0)}
  if(at.q){const q=at.q.toLowerCase();let k=0;for(const n of tn(sh.querySelector('.book'))){const l=n.data.toLowerCase();let j=l.indexOf(q);while(j>=0){if(k===at.k){const r=document.createRange();r.setStart(n,j);r.setEnd(n,j+at.q.length);const m=document.createElement('mark');try{r.surroundContents(m);toEl(m)}catch{toEl(n.parentElement)}return}k++;j=l.indexOf(q,j+q.length)}}setS(0)}}
function next(){const s=step(),v=getS(),m=maxS();if(v>=m-2){if(cur<B.spine.length-1)render(cur+1,'start');else toast('已經是最後一頁');return}setS(S.mode==='page'?(Math.round(v/s)+1)*s:v+s,true)}
function prev(){const s=step(),v=getS();if(v<=2){if(cur>0)render(cur-1,'end');else toast('已經是第一頁');return}setS(S.mode==='page'?(Math.round(v/s)-1)*s:v-s,true)}
const chapT=i=>{let b=null;for(const e of B.toc)if(e.idx>=0&&e.idx<=i&&(!b||e.idx>b.idx))b=e;return b?b.label:B.title};
const frac=()=>{const m=maxS();return m>0?getS()/m:0},pct=()=>(cur+frac())/B.spine.length;
function upd(){if(!B)return;const p=pct();$('.pc').textContent=Math.round(p*100)+'%';if(!drag)$('.ft input').value=Math.round(p*1000);let c='';if(S.mode==='page'){const s=step(),n=Math.round(maxS()/s)+1;c=`　${Math.min(n,Math.round(getS()/s)+1)}／${n}`}$('.ch0').textContent=chapT(cur)+c}
function save(){if(B&&$('.ld').hidden)LS.set('bn:pos:'+O.id,{ch:cur,frac:+frac().toFixed(4),pct:+pct().toFixed(4),t:Date.now()})}

/* ---------- 目錄、書籤、搜尋 ---------- */
function panel(p){if(p)R.dataset.p=p;else delete R.dataset.p;for(const b of R.querySelectorAll('[data-tab]'))b.setAttribute('aria-selected',b.dataset.tab===p);for(const k of['toc','find','mark'])$(`.eb [data-e=${k}]`).setAttribute('aria-pressed',k===p);if(p==='find')setTimeout(()=>$('.fm input').focus(),30)}
const small=()=>innerWidth<1000,marks=()=>LS.get('bn:bm:'+O.id,[]);
function drawMarks(){const L=marks();$('.ml').innerHTML=L.length?L.map((m,k)=>`<div class="mk"><button type="button" class="li" data-bm="${k}">${esc(chapT(m.ch))}　${Math.round(m.pct*100)}%<small>${esc(m.txt)}</small></button><button type="button" data-bx="${k}">刪除</button></div>`).join(''):'<p class="hd">讀到想留下的地方，按上面的按鈕。</p>'}
function visText(){const p=pg.getBoundingClientRect();for(const n of tn(sh.querySelector('.book'))){if(!n.data.trim())continue;const r=document.createRange();r.selectNodeContents(n);for(const q of r.getClientRects())if(q.width>0&&q.right>p.left+2&&q.left<p.right-2&&q.bottom>p.top&&q.top<p.bottom)return n.data.trim().replace(/\s+/g,' ').slice(0,60)}return''}
async function search(q){q=q.trim();const o=$('.fr0');if(!q){o.innerHTML='';return}const k=++stok,l=q.toLowerCase(),res=[];o.innerHTML='<p class="hd">搜尋中…</p>';
  for(let i=0;i<B.spine.length&&res.length<300;i++){if(!ctext[i]){try{const d=await chapDoc(i),b=d.body||tags(d,'body')[0];ctext[i]=b?tn(b).map(n=>n.data):[]}catch{ctext[i]=[]}}if(k!==stok||!B)return;
    let c=0;for(const s of ctext[i]){const t=s.toLowerCase();let j=t.indexOf(l);while(j>=0&&res.length<300){res.push({i,k:c,a:s.slice(Math.max(0,j-18),j),h:s.slice(j,j+q.length),b:s.slice(j+q.length,j+q.length+32)});c++;j=t.indexOf(l,j+l.length)}}}
  let last=-1;o.innerHTML=`<p class="hd">找到 ${res.length}${res.length>=300?' 處以上':' 處'}</p>`+res.map((r,n)=>{const g=r.i!==last?`<p class="hd">${esc(chapT(r.i))}</p>`:'';last=r.i;return g+`<button type="button" class="li" data-hit="${n}">…${esc(r.a)}<mark>${esc(r.h)}</mark>${esc(r.b)}…</button>`}).join('');o.onclick=e=>{const b=e.target.closest('[data-hit]');if(!b)return;const r=res[+b.dataset.hit];render(r.i,{q,k:r.k});if(small())panel('')}}

/* ---------- 設定 ---------- */
function sync(){for(const i of R.querySelectorAll('.sx input')){i.value=S[i.dataset.k];i.nextElementSibling.textContent=i.dataset.k==='lh'?(+S.lh).toFixed(1):S[i.dataset.k]}for(const b of R.querySelectorAll('[data-s]'))b.setAttribute('aria-pressed',S[b.dataset.s]===b.dataset.v);$('.st').dataset.t=S.th;if(S.ff==='kai')font('LXGW+WenKai+TC','f-kai')}
function apply(){LS.set('bn:set',S);sync();if(!B)return;const f=lastF,go=()=>{if(B){layout();setS(snap(f*maxS()));upd()}};go();document.fonts?.ready.then(go)}

/* ---------- 事件 ---------- */
function bind(){
  R.addEventListener('click',e=>{const q=s=>e.target.closest(s);let b;
    if(b=q('[data-e]')){const k=b.dataset.e;if(k==='close')O.close();else if(k==='toc'||k==='find'||k==='mark')panel(R.dataset.p===k?'':k);else if(k==='hide')panel('');else if(k==='prev')prev();else if(k==='next')next();else if(k==='note')O.note();
      else if(k==='set'){const s=$('.sx');s.hidden=!s.hidden;b.setAttribute('aria-pressed',!s.hidden)}
      else if(k==='add'){const L=marks();L.unshift({ch:cur,frac:frac(),pct:pct(),txt:visText(),t:Date.now()});LS.set('bn:bm:'+O.id,L);drawMarks();toast('已加入書籤')}return}
    if(b=q('[data-tab]'))return panel(b.dataset.tab);
    if(b=q('.p-toc [data-i]')){const t=B.toc[+b.dataset.i];if(t.idx<0)return toast('目錄連到的頁面不在書裡');render(t.idx,t.frag?{frag:t.frag}:'start');if(small())panel('');return}
    if(b=q('[data-bm]')){const m=marks()[+b.dataset.bm];m.ch===cur?setS(snap(m.frac*maxS())):render(m.ch,{frac:m.frac});if(small())panel('');return}
    if(b=q('[data-bx]')){const L=marks();L.splice(+b.dataset.bx,1);LS.set('bn:bm:'+O.id,L);return drawMarks()}
    if(b=q('[data-s]')){S[b.dataset.s]=b.dataset.v;return apply()}
    if(!$('.sx').hidden&&!q('.sx')){$('.sx').hidden=true;$('[data-e=set]').setAttribute('aria-pressed','false')}});
  $('.sx').addEventListener('input',e=>{if(e.target.dataset.k){S[e.target.dataset.k]=+e.target.value;apply()}});
  $('.fm').addEventListener('submit',e=>{e.preventDefault();e.stopPropagation();search($('.fm input').value)});
  const pr=$('.ft input');pr.addEventListener('input',()=>{drag=true;const N=B.spine.length;$('.pc').textContent=Math.round(pr.value/10)+'%';$('.ch0').textContent=chapT(Math.min(N-1,Math.floor(pr.value/1000*N)))});
  pr.addEventListener('change',()=>{drag=false;const N=B.spine.length,v=pr.value/1000*N,i=Math.min(N-1,Math.floor(v)),f=Math.min(1,v-i);i===cur?(setS(snap(f*maxS())),upd()):render(i,{frac:f})});
  let raf=0;pg.addEventListener('scroll',()=>{if(raf)return;raf=requestAnimationFrame(()=>{raf=0;if(!B)return;lastF=frac();upd()});clearTimeout(tid);tid=setTimeout(save,400)});
  pg.addEventListener('click',e=>{const a=e.composedPath().find(n=>n.localName==='a');if(a){const g=a.getAttribute('data-go');if(g==null)return;e.preventDefault();const k=g.lastIndexOf('#'),p=g.slice(0,k),f=g.slice(k+1),i=B.spine.findIndex(s=>s.path===p);if(i<0)return toast('連結的頁面不在書裡');if(i===cur&&f){const el=sh.getElementById(f);if(el)toEl(el)}else render(i,f?{frag:f}:'start');return}
    if(S.mode!=='page'||String(getSelection()||'')||!$('.sx').hidden)return;const r=pg.getBoundingClientRect(),x=(e.clientX-r.left)/r.width;if(x<.3)(S.dir==='v'?next:prev)();else if(x>.7)(S.dir==='v'?prev:next)()});
  let wt=0;pg.addEventListener('wheel',e=>{if(S.mode==='page'){e.preventDefault();const d=Math.abs(e.deltaY)>Math.abs(e.deltaX)?e.deltaY:e.deltaX*sgn();if(Math.abs(d)<20||Date.now()-wt<380)return;wt=Date.now();d>0?next():prev()}else if(S.dir==='v'&&Math.abs(e.deltaY)>Math.abs(e.deltaX)){e.preventDefault();pg.scrollLeft-=e.deltaY}},{passive:false});
  let x0=0,y0=0;pg.addEventListener('touchstart',e=>{x0=e.touches[0].clientX;y0=e.touches[0].clientY},{passive:true});pg.addEventListener('touchend',e=>{if(S.mode!=='page'||String(getSelection()||''))return;const dx=e.changedTouches[0].clientX-x0,dy=e.changedTouches[0].clientY-y0;if(Math.abs(dx)<40||Math.abs(dx)<Math.abs(dy))return;(S.dir==='v'?dx>0:dx<0)?next():prev()});
  addEventListener('keydown',e=>{if(!B)return;if(e.key==='Escape'){e.preventDefault();if(!$('.sx').hidden){$('.sx').hidden=true;$('[data-e=set]').setAttribute('aria-pressed','false')}else if(R.dataset.p)panel('');else O.close();return}
    if(e.target.closest?.('input,textarea,select')||e.metaKey||e.ctrlKey||e.altKey)return;const k=e.key,v=S.dir==='v',p=S.mode==='page';let f=null;if(k==='ArrowRight')f=v?prev:next;else if(k==='ArrowLeft')f=v?next:prev;else if(p&&(k==='PageDown'||k==='ArrowDown'||k===' '&&!e.target.closest?.('button')))f=next;else if(p&&(k==='PageUp'||k==='ArrowUp'))f=prev;if(f){e.preventDefault();f()}});
  let rz=0;new ResizeObserver(()=>{if(!B)return;clearTimeout(rz);const f=lastF;rz=setTimeout(()=>{if(B){layout();setS(snap(f*maxS()));upd()}},120)}).observe(pg);
  addEventListener('pagehide',save);document.addEventListener('visibilitychange',()=>{if(document.hidden)save()})}

window.EpubReader={get on(){return !!B||!!(R&&!R.hidden)},parse,thumb,
  /* o: {id, blob, title, pos, say, close, note} */
  async open(o){if(!R)build();font('Noto+Serif+TC:wght@400;700','f-serif');for(const u of Object.values(blobs))URL.revokeObjectURL(u);O=o;B=null;blobs={};ctext={};sh.replaceChildren();document.getElementById('er-fonts').textContent='';$('.fr0').innerHTML='';$('.fm input').value='';
    $('.et').textContent=o.title||'';$('.ld').hidden=false;$('.ld').textContent='正在開啟…';$('.sx').hidden=true;panel('');$('[data-e=note]').hidden=!o.note;R.hidden=false;document.documentElement.classList.add('er-on');
    try{const b=await parse(o.blob);if(O!==o)return;B=b;if(!o.title)$('.et').textContent=b.title;$('.p-toc').innerHTML=b.toc.map((e,k)=>`<button type="button" class="li" data-i="${k}" style="padding-left:${10+e.dep*16}px">${esc(e.label||'未命名')}</button>`).join('');drawMarks();
      const l=LS.get('bn:pos:'+o.id,null),p=l&&o.pos?(l.t>=(o.pos.t||0)?l:o.pos):l||o.pos;lastF=p?.frac||0;await render(p?p.ch:0,p?{frac:p.frac}:'start');pg.focus({preventScroll:true})}
    catch(e){if(O===o){$('.ld').hidden=false;$('.ld').textContent='無法開啟：'+(e.message||'檔案格式不符')}}},
  close(){if(!R||R.hidden)return null;save();const r=B?{ch:cur,frac:+frac().toFixed(4),pct:+pct().toFixed(4),t:Date.now()}:null;tok++;stok++;B=null;R.hidden=true;document.documentElement.classList.remove('er-on','er-split');sh.replaceChildren();return r},
  split(on){document.documentElement.classList.toggle('er-split',on);$('[data-e=note]').setAttribute('aria-pressed',on)},pos:id=>LS.get('bn:pos:'+id,null),forget(id){try{localStorage.removeItem('bn:pos:'+id);localStorage.removeItem('bn:bm:'+id)}catch{}}};
})();
