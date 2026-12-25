// 把供應鏈導覽的公司名單（industry.js、parts.js）寫成 src/ind.json，給組站時計算輪動用。名單改過後重跑：node atlas/tools/ind.js
const fs=require('fs'),path=require('path'),vm=require('vm'),A=path.join(__dirname,'..');
const el=()=>({style:{},addEventListener(){},setAttribute(){},classList:{add(){},remove(){},toggle(){}}});
const c={console,M:{s:[],n:[],k:[],ch:[]},byCode:new Map,matchMedia:()=>({matches:false}),innerWidth:1200,navigator:{},document:{addEventListener(){},body:el(),createElement:el,documentElement:el()},addEventListener(){}};c.window=c;vm.createContext(c);
for(const f of['parts.js','industry.js'])vm.runInContext(fs.readFileSync(path.join(A,f),'utf8'),c);
const o={};for(const x of c.EA_IND)o[x.id]=x.D.map(([a,,L])=>[a,[...new Set(L.flatMap(s=>s[2].map(v=>v[0])))]]);
fs.writeFileSync(path.join(A,'src/ind.json'),JSON.stringify(o));console.log(Object.keys(o).length,'條供應鏈',new Set(Object.values(o).flatMap(s=>s.flatMap(v=>v[1]))).size,'家公司');
