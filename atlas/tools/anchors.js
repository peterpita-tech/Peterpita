// 每個零件在預設視角下，找出露出面積最深處的一點，當成引線的落點。模型改過後重跑：node atlas/tools/anchors.js，再重建 parts3d.js
// 需要 playwright、Python 的 opencv 與 numpy
const {chromium}=require('playwright');const fs=require('fs'),path=require('path'),{execFileSync}=require('child_process'),A=path.join(__dirname,'..'),TMP=path.join(require('os').tmpdir(),'atlas_id.png');
(async()=>{const b=await chromium.launch({channel:'chrome',args:['--no-sandbox','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']});const p=await b.newPage({viewport:{width:1040,height:810}});p.on('pageerror',e=>console.log('ERR',e.message));await p.setContent('<body style="margin:0"><canvas id=c></canvas>');await p.addScriptTag({path:path.join(A,'parts3d.js')});await p.evaluate(()=>{window.S=new EA3D.Stage(document.getElementById('c'),{keep:true,lite:true})});const out={};
await p.addScriptTag({path:path.join(A,'robot3d.js')});await p.evaluate(()=>EA3D.prep('robot'));
for(const id of await p.evaluate(()=>EA3D.ids))for(const[k,w,h,box]of[['w',1040,810,[.6,.8]],['n',390,420,[.9,.78]]]){const n=await p.evaluate(([id,w,h,box])=>{S.resize(w,h,1);S.box=box;S.show(id);S.sel=null;S.setT(1,true);S.step(9,true);S.render();const ids=[...S.m.parts.keys()];S.m.root.traverse(o=>{if(!o.isMesh)return;if(!o.userData.m0)o.userData.m0=o.material;const i=ids.indexOf(o.userData.part)+1;const B=o.userData.m0.clone();B.onBeforeCompile=s=>{s.fragmentShader=s.fragmentShader.replace(/#include <(opaque_fragment|output_fragment)>/,`gl_FragColor=vec4(${(i/255).toFixed(5)},0.,0.,1.);`).replace('#include <tonemapping_fragment>','').replace('#include <colorspace_fragment>','')};B.customProgramCacheKey=()=>'id'+i+o.userData.m0.type;B.transparent=false;B.opacity=1;B.depthWrite=true;o.material=B});S.R.setClearColor(0,1);S.R.clear();S.R.render(S.sc,S.cam);window.U=document.getElementById('c').toDataURL('image/png');S.m.root.traverse(o=>{if(o.isMesh)o.material=o.userData.m0});return ids},[id,w,h,box]);
 fs.writeFileSync(TMP,Buffer.from((await p.evaluate(()=>U)).split(',')[1],'base64'));const pts=JSON.parse(execFileSync('python3',['-c',`
import cv2,json,numpy as np
a=cv2.imread('${TMP}')[:,:,2];o={}
for i in range(1,${n.length}+1):
    m=(a==i).astype('uint8')
    if m.sum()<4: continue
    d=cv2.distanceTransform(cv2.copyMakeBorder(m,1,1,1,1,cv2.BORDER_CONSTANT),cv2.DIST_L2,5);y,x=np.unravel_index(d.argmax(),d.shape);o[i-1]=[int(x)-1,int(y)-1,int(m.sum())]
print(json.dumps(o))`]).toString());
 (out[id]||(out[id]={}))[k]=await p.evaluate(([ids,pts])=>{const o={};for(const i in pts){const r=S.probe(pts[i][0]+.5,pts[i][1]+.5);if(r&&r[0]===ids[i])o[ids[i]]=r.slice(1).map((v,j)=>j?+v.toFixed(3):v)}return o},[n,pts]);console.log(id,k,n.length,Object.keys(out[id][k]).length,n.filter(q=>!out[id][k][q]))}
fs.writeFileSync(path.join(A,'src/3d/anchors.json'),JSON.stringify(out));await b.close()})();
