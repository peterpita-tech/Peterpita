// 供應鏈導覽用的縮圖：把每個 3D 模型分別畫在黑底與白底上，相減得到透明背景。模型改過後重跑：node atlas/tools/pics.js
// 需要 playwright、Python 的 opencv 與 numpy
const {chromium}=require('playwright');const fs=require('fs'),path=require('path'),os=require('os'),{execFileSync}=require('child_process'),A=path.join(__dirname,'..'),TMP=fs.mkdtempSync(path.join(os.tmpdir(),'pic'));
const OPEN={accel:.8,cpo:.85,fw:1,phone:.75,pcb:.9};  /* 沒列出的用收合狀態 */
(async()=>{const b=await chromium.launch({channel:'chrome',args:['--no-sandbox','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']});const p=await b.newPage({viewport:{width:1440,height:960}});p.on('pageerror',e=>console.log('ERR',e.message));await p.setContent('<body style="margin:0"><canvas id=c></canvas>');await p.addScriptTag({path:path.join(A,'parts3d.js')});await p.evaluate(()=>{window.S=new EA3D.Stage(document.getElementById('c'),{keep:true});S.resize(1440,960,1);S.box=[.94,.92]});
await p.addScriptTag({path:path.join(A,'robot3d.js')});await p.evaluate(()=>EA3D.prep('robot'));
const ids=process.argv.length>2?process.argv.slice(2):await p.evaluate(()=>EA3D.ids);
for(const id of ids){for(const[k,c]of[['b','#000000'],['w','#ffffff']]){const u=await p.evaluate(([id,t,c])=>{S.show(id);S.setT(t,true);S.sel=null;S.dark=0;S.left=1;S.dots=0;S.palette({c0:c,c1:c,d0:c,d1:c});S.step(9,true);S.U.uDots.value=0;S.U.uD.value=0;S.render();return document.getElementById('c').toDataURL('image/png')},[id,OPEN[id]||0,c]);fs.writeFileSync(path.join(TMP,id+'_'+k+'.png'),Buffer.from(u.split(',')[1],'base64'))}
 console.log(id,execFileSync('python3',['-c',`
import cv2,numpy as np,os,sys
b=cv2.imread(sys.argv[1]).astype(np.float32);w=cv2.imread(sys.argv[2]).astype(np.float32)
a=np.clip(1-(w-b).mean(2)/255,0,1);a[a<.03]=0;c=np.where(a[...,None]>0,b/np.maximum(a[...,None],1e-3),0)
o=np.dstack([np.clip(c,0,255)*a[...,None],a*255]).astype(np.float32);o=cv2.resize(o,(720,480),interpolation=cv2.INTER_AREA);k=o[...,3:]/255
o[...,:3]=np.where(k>0,o[...,:3]/np.maximum(k,1e-3),0);cv2.imwrite(sys.argv[3],np.clip(o,0,255).astype(np.uint8),[cv2.IMWRITE_WEBP_QUALITY,80]);print(os.path.getsize(sys.argv[3])//1024,'KB')`,path.join(TMP,id+'_b.png'),path.join(TMP,id+'_w.png'),path.join(A,'pic',id+'.webp')]).toString().trim())}
await b.close()})();
