/* 造型工具：幾何、材質、貼圖。所有模型都由程式產生，沒有外部檔案。 */
import * as T from 'three';
import {RoundedBoxGeometry} from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import {mergeGeometries} from 'three/examples/jsm/utils/BufferGeometryUtils.js';
export {T};
export const rnd=s=>()=>{s|=0;s=s+0x6D2B79F5|0;let t=Math.imul(s^s>>>15,1|s);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296};
/* ---------- 幾何 ---------- */
export const rb=(w,h,d,r=.04,s=2)=>new RoundedBoxGeometry(w,h,d,s,Math.min(r,w/2.01,h/2.01,d/2.01));
export const bx=(w,h,d)=>new T.BoxGeometry(w,h,d);
export const cy=(r,h,n=32,r2=r)=>new T.CylinderGeometry(r2,r,h,n);
export const sp=(r,a=16,b=12)=>new T.SphereGeometry(r,a,b);
export const to=(R,r,a=48,b=12,arc=Math.PI*2)=>new T.TorusGeometry(R,r,b,a,arc);
export const rrect=(w,d,r,x=0,y=0,o=new T.Shape())=>{const a=x-w/2,b=y-d/2,c=x+w/2,e=y+d/2;r=Math.min(r,w/2-.001,d/2-.001);o.moveTo(a+r,b);o.lineTo(c-r,b);o.absarc(c-r,b+r,r,-Math.PI/2,0);o.lineTo(c,e-r);o.absarc(c-r,e-r,r,0,Math.PI/2);o.lineTo(a+r,e);o.absarc(a+r,e-r,r,Math.PI/2,Math.PI);o.lineTo(a,b+r);o.absarc(a+r,b+r,r,Math.PI,Math.PI*1.5);return o};
/* 平躺的板：w 為 x、d 為 z、h 為 y；holes 為 [x,z,半徑] 或 [x,z,寬,深,圓角] */
export const slab=(w,d,h,r=.1,o={})=>{const s=o.shape||rrect(w,d,r);for(const q of o.holes||[])s.holes.push(q.length===3?new T.Path().absarc(q[0],-q[1],q[2],0,Math.PI*2):rrect(q[2],q[3],q[4]||.02,q[0],-q[1],new T.Path()));const b=Math.min(o.b??.02,h*.45),g=new T.ExtrudeGeometry(s,{depth:h-2*b,bevelEnabled:b>0,bevelThickness:b,bevelSize:b,bevelOffset:-b,bevelSegments:o.bs||2,curveSegments:o.cs||10});g.rotateX(-Math.PI/2);g.translate(0,b,0);
  /* 平面貼圖座標改成 0 到 1 */const p=g.attributes.position,u=g.attributes.uv;for(let i=0;i<p.count;i++)u.setXY(i,p.getX(i)/w+.5,.5-p.getZ(i)/d);return g};
/* 車削件：每段獨立，邊緣才會銳利 */
export const turn=(P,n=64,smooth=false)=>{const V=P.map(p=>new T.Vector2(p[0],p[1]));if(smooth)return new T.LatheGeometry(V,n);const G=[];for(let i=1;i<V.length;i++)if(V[i].distanceTo(V[i-1])>1e-5)G.push(new T.LatheGeometry([V[i-1],V[i]],n));return mergeGeometries(G)};
export const puck=(r,h,b=.02,n=48)=>turn([[0,0],[r-b,0],[r,b],[r,h-b],[r-b,h],[0,h]],n);
export const ring=(R,r,h,b=.02,n=64)=>turn([[r,b],[r+b,0],[R-b,0],[R,b],[R,h-b],[R-b,h],[r+b,h],[r,h-b],[r,b]],n);
export const tube=(P,r,n=40,k=12,closed=false)=>new T.TubeGeometry(new T.CatmullRomCurve3(P.map(p=>new T.Vector3(...p)),closed,'catmullrom',.35),n,r,k,closed);
export const gear=(R,h,n,bore=.12,tw=0)=>{const s=new T.Shape(),m=R/n*2;for(let i=0;i<n;i++){const a=i/n*Math.PI*2,q=Math.PI/n,pt=(r,t)=>[Math.cos(a+t)*r,Math.sin(a+t)*r];const L=[[R-m*1.1,-q*.62],[R,-q*.28],[R,q*.28],[R-m*1.1,q*.62]];L.forEach(([r,t],k)=>{const p=pt(r,t);i||k?s.lineTo(...p):s.moveTo(...p)})}s.closePath();s.holes.push(new T.Path().absarc(0,0,bore,0,Math.PI*2));if(R>.3)for(let i=0;i<5;i++){const a=i/5*Math.PI*2;s.holes.push(new T.Path().absarc(Math.cos(a)*R*.58,Math.sin(a)*R*.58,R*.16,0,Math.PI*2))}
  const g=new T.ExtrudeGeometry(s,{depth:h,bevelEnabled:true,bevelThickness:.012,bevelSize:.012,bevelSegments:1,curveSegments:8,steps:tw?6:1});if(tw){const p=g.attributes.position;for(let i=0;i<p.count;i++){const a=p.getZ(i)/h*tw,x=p.getX(i),y=p.getY(i);p.setXY(i,x*Math.cos(a)-y*Math.sin(a),x*Math.sin(a)+y*Math.cos(a))}g.computeVertexNormals()}g.translate(0,0,-h/2);return g};
export const extr=(s,h,b=.02,cs=12)=>{const g=new T.ExtrudeGeometry(s,{depth:h-2*b,bevelEnabled:b>0,bevelThickness:b,bevelSize:b,bevelOffset:-b,bevelSegments:2,curveSegments:cs});g.translate(0,0,b-h/2);return g};
/* 由剖面放樣出曲面：f(i,j) 回傳 [x,y,z] */
export const loft=(nu,nv,f)=>{const P=new Float32Array((nu+1)*(nv+1)*3),U=new Float32Array((nu+1)*(nv+1)*2),I=[];for(let i=0,k=0,q=0;i<=nu;i++)for(let j=0;j<=nv;j++){const p=f(i/nu,j/nv);P[k++]=p[0];P[k++]=p[1];P[k++]=p[2];U[q++]=i/nu;U[q++]=j/nv}for(let i=0;i<nu;i++)for(let j=0;j<nv;j++){const a=i*(nv+1)+j,b=a+nv+1;I.push(a,b,a+1,b,b+1,a+1)}const g=new T.BufferGeometry();g.setAttribute('position',new T.BufferAttribute(P,3));g.setAttribute('uv',new T.BufferAttribute(U,2));g.setIndex(I);g.computeVertexNormals();return g};
/* ---------- 貼圖 ---------- */
const cv=(w,h,f)=>{const c=document.createElement('canvas');c.width=w;c.height=h;f(c.getContext('2d'),w,h);return c},tex=(c,srgb=true,rep)=>{const t=new T.CanvasTexture(c);t.anisotropy=8;if(srgb)t.colorSpace=T.SRGBColorSpace;if(rep){t.wrapS=t.wrapT=T.RepeatWrapping;t.repeat.set(...rep)}return t};
const brushed=()=>cv(512,512,(g,w,h)=>{g.fillStyle='#9a9a9a';g.fillRect(0,0,w,h);const r=rnd(7);for(let i=0;i<2600;i++){const v=110+r()*110|0;g.fillStyle=`rgba(${v},${v},${v},.28)`;g.fillRect(r()*w-120,r()*h,120+r()*360,1)}});
const pcb=(base,line,pad,seed)=>cv(1024,1024,(g,w,h)=>{g.fillStyle=base;g.fillRect(0,0,w,h);const r=rnd(seed);g.lineCap='round';g.lineJoin='round';for(let b=0;b<64;b++){const n=3+r()*9|0,x=r()*w,y=r()*h,dx=r()<.5?1:-1,dy=r()<.5?1:-1,a=40+r()*170,c=30+r()*110,v=r()<.5;g.strokeStyle=line;g.lineWidth=1.6;g.globalAlpha=.35+r()*.4;for(let i=0;i<n;i++){const o=i*5;g.beginPath();if(v){g.moveTo(x+o,y);g.lineTo(x+o,y+dy*a);g.lineTo(x+o+dx*c,y+dy*(a+c));g.lineTo(x+o+dx*c,y+dy*(a*2+c))}else{g.moveTo(x,y+o);g.lineTo(x+dx*a,y+o);g.lineTo(x+dx*(a+c),y+o+dy*c);g.lineTo(x+dx*(a*2+c),y+o+dy*c)}g.stroke()}}g.globalAlpha=1;for(let i=0;i<900;i++){g.fillStyle=pad;g.globalAlpha=.4+r()*.5;g.beginPath();g.arc(r()*w,r()*h,1.4+r()*1.6,0,7);g.fill()}g.globalAlpha=1});
const die=()=>cv(512,512,(g,w,h)=>{g.fillStyle='#59616e';g.fillRect(0,0,w,h);const r=rnd(21);for(let i=0;i<8;i++)for(let j=0;j<8;j++){const x=18+i*60,y=18+j*60;g.fillStyle=`hsl(${205+r()*45},${12+r()*20}%,${40+r()*22}%)`;g.fillRect(x,y,54,54);for(let k=0;k<7;k++){g.fillStyle=`hsla(${200+r()*50},30%,${58+r()*28}%,.6)`;g.fillRect(x+3+r()*30,y+3+r()*42,6+r()*18,3+r()*7)}}g.fillStyle='#9aa6ba';g.fillRect(0,250,w,12);g.fillRect(250,0,12,h)});
const vent=()=>cv(256,256,(g,w,h)=>{g.fillStyle='#fff';g.fillRect(0,0,w,h);g.fillStyle='#000';for(let y=0;y<16;y++)for(let x=0;x<16;x++){g.beginPath();const X=x*16+(y%2?8:0)+4,Y=y*16+8;for(let k=0;k<6;k++)g.lineTo(X+Math.cos(k*Math.PI/3+.52)*6,Y+Math.sin(k*Math.PI/3+.52)*6);g.fill()}});
const screen=()=>cv(720,1520,(g,w,h)=>{const G=g.createLinearGradient(0,0,w,h);G.addColorStop(0,'#0c0e12');G.addColorStop(1,'#1d222a');g.fillStyle=G;g.fillRect(0,0,w,h);for(let y=0;y<h;y+=17)for(let x=0;x<w;x+=17){const X=x+((y/17|0)%2?8.5:0),a=Math.hypot(X-90,y-1250),b=Math.hypot(X-660,y-250),q=Math.cos(a/62)+Math.cos(b/62),s=Math.max(0,q/2);if(s<.05)continue;g.fillStyle=s>.8?'#ff5a36':`rgba(214,222,232,${.2+s*.75})`;g.beginPath();g.arc(X,y,s*7.4,0,7);g.fill()}});
const tread=()=>cv(512,128,(g,w,h)=>{g.fillStyle='#8a8a8a';g.fillRect(0,0,w,h);g.fillStyle='#111';for(const y of[30,62,94])g.fillRect(0,y,w,6);for(let x=0;x<w;x+=16){g.fillRect(x,0,4,26);g.fillRect(x+6,100,4,28);g.save();g.translate(x,40);g.rotate(.5);g.fillRect(0,0,3,20);g.restore();g.save();g.translate(x+8,72);g.rotate(-.5);g.fillRect(0,0,3,20);g.restore()}});
const knit=()=>cv(64,64,(g,w,h)=>{g.fillStyle='#777';g.fillRect(0,0,w,h);for(let y=0;y<4;y++)for(let x=0;x<4;x++){const X=x*16+(y%2?8:0);g.fillStyle='#fff';g.beginPath();g.ellipse(X+8,y*16+8,6.4,4.2,.5,0,7);g.fill();g.fillStyle='#1a1a1a';g.beginPath();g.ellipse(X,y*16+8,2.6,2.6,0,0,7);g.fill()}});
/* ---------- 材質 ---------- */
export function materials(){const S=(o)=>new T.MeshStandardMaterial(o),H=o=>new T.MeshPhysicalMaterial(o),br=tex(brushed(),false,[2,2]);
  return{
    alu:S({color:'#c3c9d1',metalness:1,roughness:.5,roughnessMap:br}),
    chrome:S({color:'#e4e7eb',metalness:1,roughness:.12}),
    steel:S({color:'#777e88',metalness:.85,roughness:.62,roughnessMap:br}),
    gun:S({color:'#4a5059',metalness:.85,roughness:.52,roughnessMap:br}),
    black:S({color:'#25282d',metalness:.55,roughness:.5}),
    ink:S({color:'#17181b',metalness:.1,roughness:.46,side:T.DoubleSide}),
    rubber:S({color:'#101113',metalness:0,roughness:.86}),
    navy:H({color:'#343d4b',metalness:.8,roughness:.36,clearcoat:.6,clearcoatRoughness:.2}),
    paint:H({color:'#1b2129',metalness:.7,roughness:.3,clearcoat:1,clearcoatRoughness:.06,side:T.DoubleSide}),
    copper:S({color:'#ee9a68',metalness:1,roughness:.26}),
    gold:S({color:'#e2b765',metalness:1,roughness:.3}),
    nickel:S({color:'#b9bfc7',metalness:1,roughness:.24}),
    red:H({color:'#e23a1a',metalness:.1,roughness:.34,clearcoat:.8,clearcoatRoughness:.2}),
    wire:S({color:'#f0622a',metalness:0,roughness:.5}),
    cer:H({color:'#dcdfe3',metalness:0,roughness:.3,clearcoat:1,clearcoatRoughness:.1}),
    gra:S({color:'#292c31',metalness:.4,roughness:.44}),
    white:S({color:'#dfe3e8',metalness:0,roughness:.5}),
    skin:H({color:'#e4e8ec',metalness:.12,roughness:.34,clearcoat:.7,clearcoatRoughness:.15,side:T.DoubleSide}),
    near0:S({color:'#d39a3c',metalness:.25,roughness:.5}),
    kraft:S({color:'#b58f5e',metalness:0,roughness:.8,side:T.DoubleSide}),
    cream:S({color:'#eadfc8',metalness:0,roughness:.6,side:T.DoubleSide}),
    leaf:S({color:'#3f7f5c',metalness:.05,roughness:.5}),
    bluef:H({color:'#3f74c8',metalness:.1,roughness:.35,clearcoat:.5}),
    amber:H({color:'#d08a22',metalness:0,roughness:.08,transparent:true,opacity:.72,clearcoat:1,side:T.DoubleSide}),
    fabric:S({color:'#aab4be',metalness:0,roughness:.85,side:T.DoubleSide,bumpMap:tex(knit(),false,[34,24]),bumpScale:1.2}),
    ceram:H({color:'#8a4a33',metalness:.05,roughness:.28,clearcoat:.8,clearcoatRoughness:.12}),
    grey:S({color:'#6d747e',metalness:.2,roughness:.6}),
    pcb:S({map:tex(pcb('#1b2227','#5d6d78','#caa05a',3)),metalness:.25,roughness:.5}),
    pcbg:S({map:tex(pcb('#17332c','#4d9480','#d8b36a',9)),metalness:.25,roughness:.48}),
    abf:S({map:tex(pcb('#314a3c','#76a189','#d8b36a',15)),metalness:.2,roughness:.44}),
    inter:H({map:tex(pcb('#5a6280','#aab4dc','#e8ecfa',27)),metalness:.85,roughness:.2,iridescence:.7,iridescenceIOR:1.6}),
    die:H({map:tex(die()),metalness:.55,roughness:.2,iridescence:1,iridescenceIOR:1.9,iridescenceThicknessRange:[180,420],clearcoat:.6}),
    si:H({color:'#7d8798',metalness:.9,roughness:.2,iridescence:.8,iridescenceIOR:1.7}),
    glass:H({color:'#aeb9c6',metalness:0,roughness:.05,transparent:true,opacity:.15,clearcoat:1,side:T.DoubleSide,depthWrite:false}),
    glaz:H({color:'#7fa3bd',metalness:.25,roughness:.05,transparent:true,opacity:.42,clearcoat:1,side:T.DoubleSide}),
    tint:H({color:'#0c0f13',metalness:.2,roughness:.06,transparent:true,opacity:.72,clearcoat:1,side:T.DoubleSide}),
    lens:H({color:'#131a2e',metalness:.3,roughness:.03,clearcoat:1,iridescence:1,iridescenceIOR:1.9,transparent:true,opacity:.82}),
    vent:S({color:'#30343b',metalness:.9,roughness:.45,alphaMap:tex(vent(),false,[1,1]),alphaTest:.5,side:T.DoubleSide}),
    screen:S({map:tex(screen()),emissiveMap:tex(screen()),emissive:'#ffffff',emissiveIntensity:.75,metalness:.1,roughness:.2}),
    tread:S({color:'#17181a',roughness:.9,bumpMap:tex(tread(),false,[10,1]),bumpScale:2}),
    led:S({color:'#dff3ff',emissive:'#cfeaff',emissiveIntensity:1.6}),
    ledr:S({color:'#ff3a22',emissive:'#ff2a12',emissiveIntensity:1.7}),
    ledg:S({color:'#8dffcf',emissive:'#4dffb0',emissiveIntensity:1.2})}}
/* ---------- 節點：同材質自動合併，展開時整組位移 ---------- */
const M4=new T.Matrix4,E3=new T.Euler,Q=new T.Quaternion,V3=new T.Vector3,ONE=new T.Vector3(1,1,1),clean=g=>{g=g.index?g.toNonIndexed():g;for(const k in g.attributes)if(!/^(position|normal|uv)$/.test(k))g.deleteAttribute(k);g.morphAttributes={};return g};
export class Node{constructor(part,parent,ex=[0,0,0],win=[0,1],rot){this.part=part;this.g=new T.Group;parent.add(this.g);this.ex=ex;this.win=win;this.rot=rot;this.b={};this.kids=[]}
  add(m,g,x=0,y=0,z=0,rx=0,ry=0,rz=0,s=1){g=clean(g.clone());E3.set(rx,ry,rz);M4.compose(V3.set(x,y,z),Q.setFromEuler(E3),Array.isArray(s)?new T.Vector3(...s):ONE.clone().multiplyScalar(s));g.applyMatrix4(M4);if(M4.determinant()<0){const p=g.attributes.position,n=g.attributes.normal,u=g.attributes.uv;for(const[a,k]of[[p,3],[n,3],[u,2]])for(let i=0;i<a.count;i+=3)for(let c=0;c<k;c++){const t=a.array[(i+1)*k+c];a.array[(i+1)*k+c]=a.array[(i+2)*k+c];a.array[(i+2)*k+c]=t}}(this.b[m]||(this.b[m]=[])).push(g);return this}
  sub(ex,win,rot){const n=new Node(this.part,this.g,ex,win,rot);this.kids.push(n);this.part.nodes.push(n);return n}
  bake(){for(const m in this.b){const g=mergeGeometries(this.b[m]);this.b[m].forEach(x=>x.dispose());const o=new T.Mesh(g,this.part.mat(m));o.castShadow=!/glass|led/.test(m);o.receiveShadow=true;o.userData.part=this.part.id;this.g.add(o)}this.b={}}}
/* 名稱結尾是 ~ 的材質帶有預先烘焙的環境遮蔽：第一組是組合時、第二組是拆開時，跟著拆解程度混合 */
export const AO={value:0};
const occl=c=>{c.onBeforeCompile=s=>{s.uniforms.uAO=AO;s.vertexShader='attribute vec2 ao;varying vec2 vAO;\n'+s.vertexShader.replace('#include <begin_vertex>','#include <begin_vertex>\nvAO=ao;');s.fragmentShader='uniform float uAO;varying vec2 vAO;\n'+s.fragmentShader.replace('#include <aomap_fragment>',`#include <aomap_fragment>
  float oc=mix(vAO.x,vAO.y,uAO);oc*=oc*.35+.65;reflectedLight.indirectDiffuse*=oc;reflectedLight.indirectSpecular*=mix(oc,1.,.2);reflectedLight.directDiffuse*=mix(oc,1.,.65);
  #ifdef USE_CLEARCOAT
  clearcoatSpecularIndirect*=mix(oc,1.,.2);
  #endif`)};c.customProgramCacheKey=()=>'ao'};
/* 讀 Blender 匯出的網格（blender/bake.py 的格式），建成和程式模型一樣的零件與節點 */
export async function unpack(b64){const u=Uint8Array.from(atob(b64),c=>c.charCodeAt(0)),b=new Uint8Array(await new Response(new Blob([u]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()),hl=new DataView(b.buffer).getUint32(0,true),H=JSON.parse(new TextDecoder().decode(b.subarray(4,4+hl)));let o=4+hl;
  const zz=(n,k)=>{const r=new Int32Array(n);for(let q=0;q<k;q++,o+=n)for(let i=0;i<n;i++)r[i]|=b[o+i]<<(8*q);for(let i=0;i<n;i++)r[i]=(r[i]>>>1)^-(r[i]&1);return r};
  H.g=H.g.map(([node,mat,nv,ni,x,y,z,s])=>{const d=zz(nv*3,2),P=new Float32Array(nv*3),N=new Int8Array(nv*4),A=new Uint8Array(nv*2),lo=[x,y,z];for(let c=0;c<3;c++)for(let i=0,v=0;i<nv;i++){v+=d[c*nv+i];P[i*3+c]=lo[c]+v*s/16383}
    for(let c=0;c<3;c++,o+=nv)for(let i=0;i<nv;i++)N[i*4+c]=b[o+i]<<24>>24;for(let c=0;c<2;c++,o+=nv)for(let i=0;i<nv;i++)A[i*2+c]=b[o+i];
    const I=zz(ni,3);for(let i=1;i<ni;i++)I[i]+=I[i-1];const g=new T.BufferGeometry;g.setAttribute('position',new T.BufferAttribute(P,3));g.setAttribute('normal',new T.BufferAttribute(N,4,true));g.setAttribute('ao',new T.BufferAttribute(A,2,true));g.setIndex(new T.BufferAttribute(new Uint32Array(I.buffer),1));g.computeBoundingBox();
    const q=g.boundingBox,w=Math.max(q.max.x-q.min.x,q.max.y-q.min.y)||1,U=new Float32Array(nv*2);for(let i=0;i<nv;i++){U[i*2]=(P[i*3]-q.min.x)/w;U[i*2+1]=(P[i*3+1]-q.min.y)/w}g.setAttribute('uv',new T.BufferAttribute(U,2));return{node,mat,g}});return H}
export const fromBlender=(H,p,no)=>{const L=[];for(const[part,ex,win,pa]of H.n)L.push(part===no?null:pa<0?p(part).at(ex,win):L[pa].sub(ex,win));for(const{node,mat,g}of H.g){const n=L[node];if(!n)continue;const m=new T.Mesh(g,n.part.mat(mat+'~'));m.castShadow=!/tint|led/.test(mat);m.receiveShadow=true;m.userData.part=n.part.id;n.g.add(m)}};
export class Part{constructor(id,root,MT){this.id=id;this.MT=MT;this.mats={};this.nodes=[];this.g=new T.Group;root.add(this.g);this.root=null;this.op=1}
  mat(m){if(this.mats[m])return this.mats[m];const s=this.MT[m.replace('~','')],c=this.mats[m]=Object.assign(s.clone(),{userData:{o:s.opacity,t:s.transparent,w:s.depthWrite}});if(m.endsWith('~'))occl(c);return c}
  at(ex,win,rot){const n=new Node(this,this.g,ex,win,rot);this.nodes.push(n);return n}}
/* 在板子上撒元件 */
export function chips(n,w,d,y,k,seed,no=[]){const r=rnd(seed);for(let i=0,t=0;i<k&&t<k*8;t++){const x=(r()-.5)*w,z=(r()-.5)*d;if(no.some(q=>Math.abs(x-q[0])<q[2]/2+.12&&Math.abs(z-q[1])<q[3]/2+.12))continue;const u=r();if(u<.16){const s=.14+r()*.2;n.add('ink',rb(s,.05,s*(.7+r()*.5),.01,1),x,y+.025,z)}else if(u<.24)n.add('grey',cy(.055,.13,14),x,y+.065,z);else if(u<.36)n.add('gun',rb(.17,.09,.17,.02,1),x,y+.045,z);else n.add(u<.7?'gold':'white',bx(.075,.03,.036),x,y+.015,z,0,r()<.5?0:Math.PI/2);i++}}
