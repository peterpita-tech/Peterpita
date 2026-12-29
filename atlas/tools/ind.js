// 把供應鏈導覽的公司名單（industry.js、parts.js、us_ind.js）寫成 src/ind.json、src/ind_us.json（輪動用）與 src/seg.json（強勢股儀表板的族群用，只有台股）。名單改過後重跑：node atlas/tools/ind.js
const fs=require('fs'),path=require('path'),vm=require('vm'),A=path.join(__dirname,'..');
const el=()=>({style:{},addEventListener(){},setAttribute(){},classList:{add(){},remove(){},toggle(){}}});
const c={console,M:{s:[],n:[],k:[],ch:[]},byCode:new Map,matchMedia:()=>({matches:false}),innerWidth:1200,navigator:{},document:{addEventListener(){},body:el(),createElement:el,documentElement:el()},addEventListener(){}};c.window=c;vm.createContext(c);
for(const f of['parts.js','us_ind.js','industry.js'])vm.runInContext(fs.readFileSync(path.join(A,f),'utf8'),c);
const o={};for(const x of c.EA_IND)o[x.id]=x.D.map(([a,,L])=>[a,[...new Set(L.flatMap(s=>s[2].map(v=>v[0])))]]);
fs.writeFileSync(path.join(A,'src/ind.json'),JSON.stringify(o));fs.writeFileSync(path.join(A,'src/seg.json'),JSON.stringify(c.EA_IND.map(x=>({id:x.id,n:x.n,g:x.g,D:x.D.map(([a,b,L])=>[a,b,L.map(s=>[s[0],s[1],s[2]])])}))));const u={};for(const x of c.EA_USI)u[x.id]=x.d.map(([a,,L])=>[a,[...new Set(L.flatMap(s=>s[2].map(v=>v[0])))]]);fs.writeFileSync(path.join(A,'src/ind_us.json'),JSON.stringify(u));console.log('美股',Object.keys(u).length,'條',new Set(Object.values(u).flatMap(s=>s.flatMap(v=>v[1]))).size,'家');
console.log(Object.keys(o).length,'條供應鏈',new Set(Object.values(o).flatMap(s=>s.flatMap(v=>v[1]))).size,'家公司');
