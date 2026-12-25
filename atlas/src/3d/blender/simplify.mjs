// 第二步：先稍微減面給烘焙用；烘焙後再執行一次（參數 .0022 ao），把環境遮蔽也算進誤差。都寫成 /tmp/robot_low.bin
import fs from 'fs';import {MeshoptSimplifier as S} from 'meshoptimizer';await S.ready;
// 面的方向和頂點法向量相反，代表減面時翻面了，數量極少，直接記下來
let flip=0;const clean=(r,p,n)=>{for(let t=0;t<r.length;t+=3){const[a,b,c]=[r[t]*3,r[t+1]*3,r[t+2]*3],u=[0,1,2].map(k=>p[b+k]-p[a+k]),w=[0,1,2].map(k=>p[c+k]-p[a+k]),x=[u[1]*w[2]-u[2]*w[1],u[2]*w[0]-u[0]*w[2],u[0]*w[1]-u[1]*w[0]],l=Math.hypot(...x);if(l>1e-4&&[0,1,2].reduce((s,k)=>s+x[k]*(n[a+k]+n[b+k]+n[c+k]),0)/l/3<.3)flip++}return r};
const IN=process.argv[3]?'/tmp/robot_low':'/tmp/robot_raw',J=JSON.parse(fs.readFileSync(IN+'.json')),B=fs.readFileSync(IN+'.bin'),X=process.argv[3]&&fs.readFileSync('/tmp/robot_ao.bin'),outA=[],out=[];let xo=0,o=0,T=0,V=0;const err=+(process.argv[2]||.0022);
for(const g of J.g){const v=new Float32Array(B.buffer.slice(B.byteOffset+g.o,B.byteOffset+g.o+g.v*24)),i=new Uint32Array(B.buffer.slice(B.byteOffset+g.o+g.v*24,B.byteOffset+g.o+g.v*24+g.i*4));
 const p=new Float32Array(g.v*3),n=new Float32Array(g.v*3);for(let k=0;k<g.v;k++)for(let c=0;c<3;c++){p[k*3+c]=v[k*6+c];n[k*3+c]=v[k*6+3+c]}
 const ao=process.argv[3]?new Float32Array(X.buffer.slice(X.byteOffset+xo,X.byteOffset+(xo+=g.v*8))):new Float32Array(g.v*2),at=new Float32Array(g.v*5);for(let k=0;k<g.v;k++){at.set(n.subarray(k*3,k*3+3),k*5);at.set(ao.subarray(k*2,k*2+2),k*5+3)}
 const small=/chrome|steel|nickel|gold|copper/.test(g.mat)?1.5:1;let[r]=S.simplifyWithAttributes(i,p,3,at,5,[.012,.012,.012,.02,.02],null,0,err*small,['ErrorAbsolute']);
 r=clean(r,p,n);const re=new Uint32Array(g.v).fill(0xffffffff);let cnt=0;for(let k=0;k<r.length;k++){if(re[r[k]]===0xffffffff)re[r[k]]=cnt++;r[k]=re[r[k]]}const w=new Float32Array(cnt*6),x=new Float32Array(cnt*2);for(let k=0;k<g.v;k++)if(re[k]!==0xffffffff){w.set(v.subarray(k*6,k*6+6),re[k]*6);x.set(ao.subarray(k*2,k*2+2),re[k]*2)}outA.push(Buffer.from(x.buffer));
 g.v=cnt;g.i=r.length;g.o=o;const a=Buffer.concat([Buffer.from(w.buffer),Buffer.from(r.buffer,r.byteOffset,r.byteLength)]);out.push(a);o+=a.length;T+=r.length/3;V+=cnt}
fs.writeFileSync('/tmp/robot_ao.bin',Buffer.concat(outA));fs.writeFileSync('/tmp/robot_low.bin',Buffer.concat(out));fs.writeFileSync('/tmp/robot_low.json',JSON.stringify(J));console.log('三角面',T,'頂點',V,'翻面',flip);
