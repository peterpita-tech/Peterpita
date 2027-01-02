/* 3D 拆解引擎：一個畫布，背景是兩個波源的網點，前景是可以拆開的模型。 */
import {T,Part,materials,AO,unpack,fromBlender} from './kit.js';
import {MODELS} from './models.js';
import {walk,lineup,rotary,linear,hand} from './models5.js';
import ANCHOR from './anchors.json';
T.ShaderChunk.tonemapping_pars_fragment=T.ShaderChunk.tonemapping_pars_fragment.replace('vec3 CustomToneMapping( vec3 color ) { return color; }','vec3 CustomToneMapping( vec3 color ) { color*=toneMappingExposure; return clamp((color*(2.51*color+.03))/(color*(2.43*color+.59)+.14),0.,1.); }');
const cl=(x,a=0,b=1)=>Math.min(b,Math.max(a,x)),sm=x=>x*x*x*(x*(x*6-15)+10),mix=(a,b,t)=>a+(b-a)*t,V=new T.Vector3,O3=[0,0,0];
const BG={vertexShader:'varying vec2 v;void main(){v=uv;gl_Position=vec4(position.xy,.999,1.);}',fragmentShader:`
precision highp float;varying vec2 v;uniform vec2 uR,uA,uB,uAmp;uniform float uT,uS,uD,uK,uDots,uL,uV;uniform vec3 c0,c1,d0,d1;
float h(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
float field(vec2 p){float a=length(p-uA*uR),b=length(p-uB*uR),m=min(uR.x,uR.y);float k=uK/m;
  float w=uAmp.x*cos(a*k-uT*1.1)+uAmp.y*cos(b*k*1.08-uT*.93);float q=w/(uAmp.x+uAmp.y);
  float slow=.5+.5*sin(p.x*3.1/m+uT*.11)*cos(p.y*2.3/m-uT*.07);return clamp(q*.62+.32,0.,1.)*mix(.45,1.,slow);}
void main(){vec2 p=gl_FragCoord.xy;float s=uS;vec2 g=vec2(s,s*.866);
  /* 交錯排列的點 */float r=floor(p.y/g.y);float ox=mod(r,2.)*.5*s;vec2 c=vec2((floor((p.x-ox)/s)+.5)*s+ox,(r+.5)*g.y);
  float f=field(c),fade=smoothstep(.02,.62,c.x/uR.x+.10*sin(c.y/uR.y*5.));fade=mix(1.,fade,uL);fade*=mix(1.,smoothstep(.12,.62,c.y/uR.y),uV);fade*=mix(1.,mix(smoothstep(.36,.62,c.x/uR.x),1.,smoothstep(.34,.78,c.y/uR.y)),uL*(1.-uV));float R=s*.40*sqrt(f*fade);
  float d=length(p-c),e=smoothstep(R+.75,R-.75,d)*step(.6,R);
  vec2 q=v;vec3 lt=mix(c0,c1,smoothstep(0.,1.,q.x*.85+q.y*.25));vec3 dk=mix(d0,d1,1.-smoothstep(.0,.95,length((q-vec2(.5,.52))*vec2(1.05,1.2))));
  vec3 bg=mix(lt,dk,uD);vec3 dot=mix(mix(vec3(.50,.54,.58),vec3(.13,.15,.18),f),vec3(.46,.48,.51),uD);
  float a=e*uDots*mix(.20+.72*f,.16+.12*f,uD);bg=mix(bg,dot,a);bg+=(h(p)-.5)/255.;gl_FragColor=vec4(bg,1.);}`};
function studio(R){const s=new T.Scene,box=(w,h,x,y,z,c,i)=>{const m=new T.Mesh(new T.PlaneGeometry(w,h),new T.MeshBasicMaterial({color:new T.Color(c).multiplyScalar(i),side:T.DoubleSide}));m.position.set(x,y,z);m.lookAt(0,0,0);s.add(m)};
  const c=document.createElement('canvas');c.width=8;c.height=256;const g=c.getContext('2d'),G=g.createLinearGradient(0,0,0,256);for(const[p,k]of[[0,'#c9ced6'],[.3,'#8d939c'],[.5,'#6b7078'],[.56,'#4a4e55'],[1,'#2b2d32']])G.addColorStop(p,k);g.fillStyle=G;g.fillRect(0,0,8,256);const t0=new T.CanvasTexture(c);t0.colorSpace=T.SRGBColorSpace;
  s.add(new T.Mesh(new T.SphereGeometry(30,32,32),new T.MeshBasicMaterial({side:T.BackSide,map:t0})));
  box(13,8,-3,14,1,'#ffffff',3.6);box(4,16,-15,3,4,'#eef4ff',4.6);box(3,14,14,4,-7,'#ffffff',6);box(8,3.5,7,4,15,'#fff4ec',2.6);box(2.5,12,-9,3,-14,'#dfe9ff',5);box(3,9,12,1,11,'#ffffff',1.8);
  const P=new T.PMREMGenerator(R),t=P.fromScene(s,.035).texture;P.dispose();return t}
/* 用 Blender 建的模型檔案比較大，看到時才下載 */
const BIG={robot:{file:'robot3d.js',v:{pitch:.13,yaw:-.5,fov:20,roll:0}},
  /* 人形機器人專頁：同一份網格，去掉旁邊的協作手臂；walk 是會走路的版本 */
  hum:{from:'robot',file:'robot3d.js',build:(H,p)=>{fromBlender(H,p,'arm');return{pitch:.1,yaw:-.55,fov:20,roll:0,an:'robot'}}},walk:{from:'robot',file:'robot3d.js',build:walk},hand:{file:'hand3d.js',build:hand}},DATA={};
Object.assign(MODELS,{rotary,linear});
const prep=async(id,load)=>{const b=BIG[id];if(!b)return;const k=b.from||id;if(DATA[k])return;if(!window.EA3D_BIN?.[k])await load(b.file);DATA[k]=await unpack(EA3D_BIN[k]);delete EA3D_BIN[k]};
/* 選取可以是一個零件代號，也可以是一組 */
const lit=(s,id)=>!s||(s.has?s.has(id):s===id);
export class Stage{
  constructor(canvas,o={}){this.o=o;const R=this.R=new T.WebGLRenderer({canvas,antialias:true,alpha:false,powerPreference:'high-performance',preserveDrawingBuffer:!!o.keep});R.toneMapping=T.CustomToneMapping;R.toneMappingExposure=.74;R.shadowMap.enabled=true;R.shadowMap.type=T.PCFSoftShadowMap;R.autoClear=false;R.shadowMap.autoUpdate=false;
    this.sc=new T.Scene;this.sc.environment=studio(R);this.sc.environmentIntensity=.82;this.cam=new T.PerspectiveCamera(24,1,.1,200);
    const k=this.key=new T.DirectionalLight('#ffffff',2.1);k.castShadow=true;k.shadow.mapSize.set(o.lite?1024:2048,o.lite?1024:2048);k.shadow.bias=-.0006;k.shadow.normalBias=.03;k.shadow.radius=5;this.sc.add(k,k.target);const f=this.rim=new T.DirectionalLight('#cfe0ff',1.0);this.sc.add(f,f.target);
    this.bgS=new T.Scene;this.bgC=new T.Camera;const C=c=>{const x=new T.Color(c);x.convertLinearToSRGB();return new T.Vector3(x.r,x.g,x.b)};this.C=C;
    this.U={uR:{value:new T.Vector2},uA:{value:new T.Vector2(.44,.3)},uB:{value:new T.Vector2(.93,.62)},uAmp:{value:new T.Vector2(1,1)},uT:{value:0},uS:{value:9},uD:{value:0},uK:{value:34},uDots:{value:1},uL:{value:1},uV:{value:0},c0:{value:C('#a9b2ba')},c1:{value:C('#eaecee')},d0:{value:C('#26272a')},d1:{value:C('#46484d')}};
    this.bgS.add(new T.Mesh(new T.PlaneGeometry(2,2),new T.ShaderMaterial({...BG,uniforms:this.U,depthTest:false,depthWrite:false,toneMapped:false})));
    this.MT=materials();this.cache={};this.t=0;this.tt=0;this.yaw=0;this.pitch=.3;this.dy=0;this.dp=0;this.zoom=1;this.dark=0;this.sel=null;this.shift=[0,0];this.box=[1,1];this.spin=0;this.fl=0;this.ray=new T.Raycaster}
  /* 模型 */
  show(id){if(this.id===id)return;if(this.m)this.sc.remove(this.m.root);let m=this.cache[id];if(!m){const root=new T.Group,parts=new Map,p=k=>parts.get(k)||(parts.set(k,new Part(k,root,this.MT)),parts.get(k));const b=BIG[id],v=b?b.build?b.build(DATA[b.from||id],p):(fromBlender(DATA[id],p),b.v):MODELS[id](p);m={root,parts,v,tm:0};if(v.rot)root.rotation.set(...v.rot);for(const P of parts.values())for(const n of P.nodes)n.bake();this.fitBoxes(m);this.cache[id]=m}
    this.id=id;this.m=m;this.sc.add(m.root);this.cam.fov=m.v.fov;this.home(true);for(const P of m.parts.values())P.op=1;this.sel=null;this.pose(this.t)}
  fitBoxes(m){this.m=m;const all=[];for(const P of m.parts.values())for(const n of P.nodes)all.push(n);m.nodes=all;m.bx=[0,.25,.5,.75,1].map(t=>{this.pose(t);m.root.updateMatrixWorld(true);const b=new T.Box3,L=[];for(const n of all)for(const o of n.g.children)if(o.isMesh){if(!o.geometry.boundingBox)o.geometry.computeBoundingBox();const x=o.geometry.boundingBox.clone().applyMatrix4(o.matrixWorld);b.union(x);L.push(x)}const c=b.getCenter(new T.Vector3);return{c,L,s:b.getSize(new T.Vector3).length()/2}});
    this.pose(1);m.root.updateMatrixWorld(true);for(const P of m.parts.values()){const b=new T.Box3;P.nodes[0].g.children.forEach(o=>o.isMesh&&b.union(o.geometry.boundingBox.clone()));P.anchor=b.isEmpty()?new T.Vector3:b.getCenter(new T.Vector3)}}
  pose(t){AO.value=sm(cl((t-.05)/.6));for(const n of this.m.nodes||[...this.m.parts.values()].flatMap(p=>p.nodes)){const[a,b]=n.win,k=sm(cl((t-a)/(b-a)));const q=n.pv||O3;n.g.position.set(q[0]+n.ex[0]*k,q[1]+n.ex[1]*k,q[2]+n.ex[2]*k)}this.m.v?.tick?.(this.m.tm||0,t)}
  home(hard){const v=this.m.v;this.ty=v.yaw;this.tp=v.pitch;this.vy=0;this.zoomT=1;if(hard){this.yaw=v.yaw;this.pitch=v.pitch;this.zoom=1}}
  setT(t,hard){this.tt=cl(t);if(hard)this.t=this.tt}
  drag(dx,dy){const n=performance.now(),d=cl((n-(this.dt0||0))/1000,.008,.1);this.dt0=n;this.ty+=dx*.0065;this.tp=cl(this.tp+dy*.005,-.5,1.35);this.vy=cl(mix(this.vy||0,dx*.0065/d,.5),-3,3)}
  dirs(y,p,o=0){const f=V.set(Math.sin(y)*Math.cos(p),Math.sin(p),Math.cos(y)*Math.cos(p)).clone(),r=new T.Vector3(Math.cos(y),0,-Math.sin(y)),u=new T.Vector3().crossVectors(f,r);if(o){const a=r.clone(),c=Math.cos(o),s=Math.sin(o);r.multiplyScalar(c).addScaledVector(u,s);u.multiplyScalar(c).addScaledVector(a,-s)}return{f,r,u}}
  yawAt(t){const v=this.m.v;return v.yaw0==null?0:(v.yaw0-v.yaw)*(1-sm(cl(t)))}
  rollAt(t){return(this.m.v.roll||0)*sm(t)*cl((this.W*this.box[0]/this.H/this.box[1]-.75)/.4)}
  need(k,y,p){/* 讓整個模型剛好放進 box 比例所需的距離與中心 */const q=this.m.bx[k],{f,r,u}=this.dirs(y,p,this.rollAt(k/4)),th=Math.tan(this.cam.fov*Math.PI/360),A=this.W/this.H,hx=th*A*this.box[0],hy=th*this.box[1];let x0=1e9,x1=-1e9,y0=1e9,y1=-1e9,P=[];for(const b of q.L)for(let i=0;i<8;i++){const v=new T.Vector3(i&1?b.max.x:b.min.x,i&2?b.max.y:b.min.y,i&4?b.max.z:b.min.z).sub(q.c),a=v.dot(r),c=v.dot(u),d=v.dot(f);P.push([a,c,d]);x0=Math.min(x0,a);x1=Math.max(x1,a);y0=Math.min(y0,c);y1=Math.max(y1,c)}const cx=(x0+x1)/2,cy=(y0+y1)/2;let D=0;for(const[a,c,d]of P)D=Math.max(D,Math.abs(a-cx)/hx+d,Math.abs(c-cy)/hy+d);return{D,c:q.c.clone().addScaledVector(r,cx).addScaledVector(u,cy)}}
  layout(){const v=this.m.v,B=this.box;this.key0=[this.id,this.W,this.H,B[0],B[1]].join();this.fit=this.m.bx.map((_,k)=>this.need(k,v.yaw+this.yawAt(k/4),v.pitch))}
  resize(w,h,dpr){this.W=w;this.H=h;const d=Math.min(dpr||devicePixelRatio||1,this.o.lite?1.75:2);this.R.setPixelRatio(d);this.R.setSize(w,h,false);this.U.uR.value.set(w*d,h*d);this.U.uS.value=(w<700?8:9.5)*d;this.cam.aspect=w/h;this.key0=''}
  /* 一格：dt 為秒；still 表示不做閒置動作 */
  step(dt,still){const e=1-Math.exp(-dt*7);this.t+=(this.tt-this.t)*(1-Math.exp(-dt*9));if(Math.abs(this.tt-this.t)<1e-4)this.t=this.tt;if(!still){this.U.uT.value+=dt;this.fl+=dt;this.m.tm+=dt*(this.speed??1)}
    if(!this.held&&Math.abs(this.vy)>1e-4){this.ty+=this.vy*dt;this.vy*=Math.exp(-dt*4.5)}this.yaw+=(this.ty-this.yaw)*e;this.pitch+=(this.tp-this.pitch)*e;this.zoom+=((this.zoomT||1)-this.zoom)*e;const fz=this.focus&&this.sel?1:0;this.fz=(this.fz||0)+(fz-(this.fz||0))*(1-Math.exp(-dt*5));if(Math.abs(fz-this.fz)<.002)this.fz=fz;if(fz)this.fc=this.center(this.sel);
    for(const P of this.m.parts.values()){const g=P.keep||lit(this.sel,P.id)?1:.1;P.op+=(g-P.op)*(1-Math.exp(-dt*10));if(Math.abs(g-P.op)<.004)P.op=g}
    for(const[k,v]of[['uD','dark'],['uDots','dots'],['uL','left']])if(this[v]!=null)this.U[k].value+=(this[v]-this.U[k].value)*(still?1:e)}
  center(id){const b=new T.Box3;this.m.root.updateMatrixWorld();for(const P of this.m.parts.values())if(lit(id,P.id)&&!P.keep)for(const n of P.nodes)for(const o of n.g.children)if(o.isMesh)b.union(o.geometry.boundingBox.clone().applyMatrix4(o.matrixWorld));return b.getCenter(new T.Vector3)}
  moving(){return Math.abs(this.tt-this.t)>1e-4||Math.abs(this.ty-this.yaw)>1e-4||Math.abs(this.tp-this.pitch)>1e-4||[...this.m.parts.values()].some(P=>P.op!==(P.keep||lit(this.sel,P.id)?1:.1))||!!this.m.v.live}
  render(){const m=this.m;if(!m||!this.W)return;const B=this.box;if(this.key0!==[this.id,this.W,this.H,B[0],B[1]].join())this.layout();
    this.pose(this.t);for(const P of m.parts.values())for(const k in P.mats){const x=P.mats[k],u=x.userData,g=P.op<.995;x.opacity=u.o*P.op;if(P.glow!==undefined&&x.emissive&&!/led/.test(k)){x.emissive.set(P.glow||'#000000');x.emissiveIntensity=P.glow?.6:0}x.depthWrite=g?P.op>.5:u.w;if(x.transparent!==(g||u.t)){x.transparent=g||u.t;x.needsUpdate=true}}
    for(const P of m.parts.values())P.g.traverse(o=>{if(o.isMesh)o.castShadow=P.op>.6&&!/glass|led|tint/.test(o.material.type)});
    const s=this.t*4,i=Math.min(3,s|0),q=s-i,a=this.fit[i],b=this.fit[i+1],D=mix(a.D,b.D,q)*this.zoom*(1-(this.fz||0)*.34),c=a.c.clone().lerp(b.c,q);if(this.fz&&this.fc)c.lerp(this.fc,this.fz*.72);if(this.floatAmp)c.y-=Math.sin(this.fl*.9)*this.floatAmp*this.m.bx[0].s;
    const y=this.yaw+this.yawAt(this.t)+(this.oy||0),p=this.pitch+(this.op||0),{f,r,u}=this.dirs(y,p,this.rollAt(this.t));this.cam.position.copy(c).addScaledVector(f,D);this.cam.up.copy(u);this.cam.lookAt(c);this.cam.near=D*.02;this.cam.far=D*4;this.cam.updateProjectionMatrix();this.cam.projectionMatrix.elements[8]-=this.shift[0];this.cam.projectionMatrix.elements[9]-=this.shift[1];this.cam.projectionMatrixInverse.copy(this.cam.projectionMatrix).invert();this.cam.updateMatrixWorld();
    /* 燈光跟著產品的預設角度，轉動視角時陰影不用重算 */const sk=[this.id,this.t.toFixed(4),m.v.live&&this.eco!==2?(m.tm*30|0):0,this.sel&&this.sel.has?[...this.sel].join():this.sel,[...m.parts.values()].map(P=>P.op>.6?1:0).join('')].join();if(sk!==this.sk){this.sk=sk;const d=this.dirs(m.v.yaw+this.yawAt(this.t),m.v.pitch,this.rollAt(this.t)),S=Math.max(a.c?m.bx[i].s:0,m.bx[i+1].s),k=this.key;const cc=m.bx[i].c.clone().lerp(m.bx[i+1].c,q);k.position.copy(cc).addScaledVector(d.u,S*1.7).addScaledVector(d.r,-S*.75).addScaledVector(d.f,S*.9);k.target.position.copy(cc);this.rim.position.copy(cc).addScaledVector(d.u,S*.5).addScaledVector(d.r,S*1.2).addScaledVector(d.f,-S);this.rim.target.position.copy(cc);this.rim.target.updateMatrixWorld();k.target.updateMatrixWorld();const sc=k.shadow.camera;sc.left=sc.bottom=-S;sc.right=sc.top=S;sc.near=.1;sc.far=S*4.5;sc.updateProjectionMatrix();this.R.shadowMap.needsUpdate=true}
    this.R.clear();this.R.render(this.bgS,this.bgC);this.R.render(this.sc,this.cam)}
  /* 零件在畫面上的位置（像素） */
  points(){const o={};this.m.root.updateMatrixWorld();for(const P of this.m.parts.values()){if(P.top){V.set(...P.top).project(this.cam);o[P.id]=[(V.x*.5+.5)*this.W,(.5-V.y*.5)*this.H];continue}const a=ANCHOR[this.m.v.an||this.id]?.[this.W/this.H>1?'w':'n']?.[P.id];(a?V.set(a[1],a[2],a[3]).applyMatrix4(P.nodes[a[0]].g.matrixWorld):V.copy(P.anchor).applyMatrix4(P.nodes[0].g.matrixWorld)).project(this.cam);o[P.id]=[(V.x*.5+.5)*this.W,(.5-V.y*.5)*this.H]}return o}
  pick(x,y){this.ray.setFromCamera({x:x/this.W*2-1,y:1-y/this.H*2},this.cam);const L=[];for(const P of this.m.parts.values())P.g.traverse(o=>o.isMesh&&L.push(o));const h=this.ray.intersectObjects(L,false)[0];return h?h.object.userData.part:null}
  /* 量測用：游標處的零件、節點與節點內座標 */
  probe(x,y){this.ray.setFromCamera({x:x/this.W*2-1,y:1-y/this.H*2},this.cam);const L=[];this.m.root.traverse(o=>o.isMesh&&L.push(o));const h=this.ray.intersectObjects(L,false)[0];if(!h)return null;const P=this.m.parts.get(h.object.userData.part),i=P.nodes.findIndex(n=>n.g===h.object.parent),q=P.nodes[i].g.worldToLocal(h.point.clone());return[P.id,i,q.x,q.y,q.z]}
  palette(p){for(const k in p)this.U[k].value=this.C(p[k])}
  dispose(){this.R.dispose();this.R.forceContextLoss?.()}
}
/* 身高比較的組合由頁面決定 */
const line=L=>{const id='line:'+L.map(x=>[x.h,x.w,x.c].join()).join(';');MODELS[id]=MODELS[id]||lineup(L);return id};
window.EA3D={Stage,prep,line,ids:Object.keys(MODELS).filter(k=>!/rotary|linear/.test(k))};
