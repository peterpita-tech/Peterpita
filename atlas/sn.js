/* 瀏覽器儲存空間：被擋住時照常運作，只是不記住 */
const snStore={getItem(k){try{return localStorage.getItem(k)}catch{return null}},setItem(k,v){try{localStorage.setItem(k,v)}catch{}},removeItem(k){try{localStorage.removeItem(k)}catch{}}};
/* SN 走勢圖：圖表版型沿用原本的 SN 頁，資料改用全站共用的個股檔 */
(()=>{
const $ = id => document.getElementById(id);
const DAY = 86400000;
const toDay = s => Math.round(Date.parse(s + "T00:00:00Z") / DAY);
const fromDay = d => new Date(d * DAY);
const iso = d => fromDay(d).toISOString().slice(0,10);
const ymd = d => { const t = fromDay(d); return `${t.getUTCFullYear()}/${t.getUTCMonth()+1}/${t.getUTCDate()}`; };
const md = d => { const t = fromDay(d); return `${t.getUTCMonth()+1}/${t.getUTCDate()}`; };
const num = (v, dp) => Number(v).toLocaleString("en-US",{minimumFractionDigits:dp,maximumFractionDigits:dp});
const pct = v => (v*100).toFixed(1) + "%";
const trimNum = v => String(+Number(v).toFixed(3));
const fmtLvl = v => String(+Number(v).toFixed(4));
function lastIdxLE(arr, d){ let lo=0, hi=arr.length-1, r=-1; while(lo<=hi){const m=(lo+hi)>>1; if(arr[m][0]<=d){r=m;lo=m+1}else hi=m-1} return r; }


function loadScript(src){ return new Promise((ok,ng)=>{ const s=document.createElement("script"); s.src=src; s.onload=ok; s.onerror=ng; document.head.appendChild(s); }); }
// ======================= SN 標的走勢 =======================
const SN_DEFAULTS = { type:"FCN", ccy:"USD", strike:85, ki:"", coupon:14.65, tenor:12, ko:120, showKO:false,
  koText:"120%(每日)|保證配息1m", date:"", years:2, slots:[["TSM","台積電"],["AMD","超微"],["ASML","艾斯摩爾"],["MRVL","麥威爾"]] };
let SNLIB = {};
function snLoadLib(){   // 標的清單直接用全站的共用資料，價格用個股檔
  SNLIB = {};
  for(let i=0;i<M.N;i++){ const c = code(i); if(!SNLIB[c]) SNLIB[c] = {name:M.n[i], mkt:isTW(i)?"台股":"美股", sym:M.s[i], px:null}; }
  try{ const u = JSON.parse(snStore.getItem("sn_lib")||"{}"); for(const [k,v] of Object.entries(u)) if(!SNLIB[k]) SNLIB[k] = {...v, mkt:v.mkt||"上傳"}; }catch(_){}
}
function snSlotsUI(){
  const box = $("snSlots"); box.innerHTML = "";
  box.insertAdjacentHTML("beforeend", `<datalist id="snList"></datalist><p class="hint">打代碼或名稱，例如 NVDA、2330、台積電。清單外的代碼（例如日股、港股）可以按「新增」。</p>`);
  for(let i=0;i<4;i++){
    box.insertAdjacentHTML("beforeend", `<div class="fr"><label>標的 ${i+1}<input type="text" id="snT${i}" list="snList" placeholder="代碼" autocomplete="off" style="text-transform:uppercase"></label><label>名稱<input type="text" id="snN${i}"></label></div><p class="hint" id="snM${i}"></p>`);
  }
  for(let i=0;i<4;i++){
    const onCode = () => {
      let raw = $(`snT${i}`).value.trim(), k = snNorm(raw), nm = raw.split(/\s+/).slice(1).join(" ");
      if(k && !SNLIB[k]){ const c = snByName(raw); if(c){ $(`snT${i}`).value = raw = c; k = c; nm = ""; } }
      if(SNLIB[k] && $(`snT${i}`).value !== k && !raw.includes(" ")) $(`snT${i}`).value = k;
      if(raw.includes(" ")){ $(`snT${i}`).value = k; if(nm){ $(`snN${i}`).value = nm; $(`snN${i}`).dataset.auto="0"; } }
      if(!SNLIB[k] && !nm && $(`snN${i}`).dataset.auto==="1"){ $(`snN${i}`).value = ""; }
      if(SNLIB[k] && !nm && (!$(`snN${i}`).value || $(`snN${i}`).dataset.auto==="1")){ $(`snN${i}`).value = SNLIB[k].name||k; $(`snN${i}`).dataset.auto="1"; }
      snSlotMsg(i); snRender();
    };
    $(`snT${i}`).addEventListener("change", onCode);
    $(`snT${i}`).addEventListener("input", ()=>{ const q = $(`snT${i}`).value; $("snList").innerHTML = q.trim() ? find(q).map(k=>`<option value="${esc(code(k))}">${esc(M.n[k])}</option>`).join("") : ""; const k=snNorm($(`snT${i}`).value); if(!k || SNLIB[k]) onCode(); else snMsgSet(i, ""); });   // 打字途中不跳「新增」,離開欄位 / 按 Enter 才判斷
    $(`snN${i}`).addEventListener("input", ()=>{ $(`snN${i}`).dataset.auto="0"; snRender(); });
  }
}
function snMsgSet(i, h){ const m = $(`snM${i}`); m.dataset.h = h; m.innerHTML = h; }
const snNorm = v => String(v||"").trim().split(/\s+/)[0].toUpperCase().replace(/\.(TW|TWO)$/,"").replace(/^([A-Z]{1,5})\.([A-Z])$/,"$1-$2");
function snByName(raw){   // 打中文名稱(台積電)→ 代碼;完全相同優先,其次唯一開頭相同
  const q = String(raw||"").trim().toUpperCase(); if(!q || /^[A-Z0-9.\-^=]+$/.test(q)) return null;
  const ks = Object.keys(SNLIB), eq = ks.filter(k=>(SNLIB[k].name||"").toUpperCase()===q);
  if(eq.length) return eq.sort((a,b)=>a.length-b.length)[0];
  const st = ks.filter(k=>(SNLIB[k].name||"").toUpperCase().startsWith(q));
  return st.length===1 ? st[0] : null;
}
const SN_REPO = "peterpita-tech/Peterpita";
let SN_PENDING = JSON.parse(snStore.getItem("sn_pending")||"{}");   // code -> {t, name}
function snSlotMsg(i){
  const k = snNorm($(`snT${i}`).value), m = $(`snM${i}`);
  let h = "";
  if(!k || SNLIB[k]) h = "";
  else if(SN_PENDING[k]) h = SN_PENDING[k].err ? `<span class="dn">${esc(SN_PENDING[k].err)}</span> <a href="#" data-add="${i}">重試</a>` : `${esc(k)} 抓取中…（約 2～4 分鐘，完成會自動帶入）`;
  else if(!/^[A-Z0-9.\-^=]{1,15}$/.test(k)) h = `<span class="dn">找不到「${esc($(`snT${i}`).value.trim())}」，請打代碼（例如 2330、NVDA）</span>`;
  else h = `清單裡沒有 <b>${esc(k)}</b>　<button class="pill" data-add="${i}" >新增並抓股價</button>`;
  if(m.dataset.h === h) return;          // 內容沒變就不重畫,避免按鈕在點擊瞬間被換掉
  m.dataset.h = h; m.innerHTML = h;
  m.querySelectorAll("[data-add]").forEach(b=>b.onclick = ev => { ev.preventDefault(); snAddTicker(i); });
}
async function snGH(path, opt={}){
  const tok = snStore.getItem("sn_gh_token");
  if(!tok) throw new Error("NO_TOKEN");
  const r = await fetch("https://api.github.com/repos/" + SN_REPO + path, {...opt, headers:{Accept:"application/vnd.github+json", Authorization:"Bearer "+tok, ...(opt.headers||{})}});
  if(r.status===401) throw new Error("權杖無效或已過期，請重新設定");
  if(r.status===403 || r.status===404) throw new Error("權杖沒有這個 repo 的 Actions 讀寫權限");
  if(!r.ok) throw new Error("GitHub 回應 " + r.status);
  return r.status===204 ? null : r.json();
}
async function snAddTicker(i){
  const k = snNorm($(`snT${i}`).value), name = $(`snN${i}`).dataset.auto==="1" ? "" : $(`snN${i}`).value.trim();
  if(!k) return;
  if(!/^[A-Z0-9.\-^=]{1,15}$/.test(k)){ snMsgSet(i, '<span class="dn">代碼格式不對</span>'); return; }
  if(!snStore.getItem("sn_gh_token")){ snWantAdd = i; $("snTokBox").open = true; $("snTokBox").scrollIntoView({behavior:"smooth"}); snMsgSet(i, '<span class="dn">請先在下方設定 GitHub 權杖（只需一次）</span>'); return; }
  try{
    snMsgSet(i, "送出中…");
    const repo = await snGH("");
    const t = Date.now();
    await snGH("/actions/workflows/daily.yml/dispatches", {method:"POST", body: JSON.stringify({ref: repo.default_branch, inputs:{add: name ? `${k} ${name}` : k}})});
    SN_PENDING[k] = {t, name}; snStore.setItem("sn_pending", JSON.stringify(SN_PENDING));
    snSlotMsg(i); snPoll();
  }catch(e){ snMsgSet(i, `<span class="dn">${esc(e.message==="NO_TOKEN"?"請先設定 GitHub 權杖":e.message)}</span>`); }
}
let snPollTimer = null, snWantAdd = null;
function snPoll(){ if(!snPollTimer) snPollTimer = setTimeout(snPollOnce, 15000); }
async function snPollOnce(){
  snPollTimer = null;
  const codes = Object.keys(SN_PENDING).filter(k=>!SN_PENDING[k].err);
  if(!codes.length) return;
  try{
    const nm = await (await fetch("data/m.json", {cache:"no-store"})).json();
    const have = new Set(nm.s.flatMap((x,i)=>[nm.c[i] || x.split(".")[0], x]));
    const done = codes.filter(k=>have.has(k));
    if(done.length){
      M = nm; prep(); const old = SNLIB; snLoadLib(); for(const k in old) if(old[k].px && SNLIB[k]) SNLIB[k].px = old[k].px;
      done.forEach(k=>delete SN_PENDING[k]);
      const st = snRead(); snSlotsUI(); snWrite(st);
      for(let i=0;i<4;i++){ const k=snNorm($(`snT${i}`).value); if(done.includes(k)){ if(!$(`snN${i}`).value){ $(`snN${i}`).value = SNLIB[k].name; $(`snN${i}`).dataset.auto="1"; } snMsgSet(i, `${esc(k)} 已加入`); } }
      snRender();
    }
  }catch(_){}
  // 失敗偵測:看「SN 新增標的」最近的執行結果
  try{
    const runs = await snGH("/actions/workflows/daily.yml/runs?event=workflow_dispatch&per_page=10");
    for(const k of Object.keys(SN_PENDING)){
      const p = SN_PENDING[k]; if(p.err) continue;
      const r = runs.workflow_runs.find(r => Date.parse(r.created_at) >= p.t - 60000 && (r.display_title||"").toUpperCase().includes(k));
      if(r && r.status==="completed" && r.conclusion!=="success") p.err = `Yahoo 找不到「${k}」（台股打數字、美股打英文代碼）`;
      if(Date.now() - p.t > 15*60000) p.err = `「${k}」等太久沒完成，請到 GitHub Actions 查看`;
    }
  }catch(_){}
  snStore.setItem("sn_pending", JSON.stringify(SN_PENDING));
  for(let i=0;i<4;i++) if(SN_PENDING[snNorm($(`snT${i}`).value)]) snSlotMsg(i);
  snPoll();
}
function snRead(){
  return { type:$("snType").value, ccy:$("snCcy").value, strike:parseFloat($("snStrike").value), ki:$("snKI").value,
    coupon:$("snCoupon").value, tenor:$("snTenor").value, ko:$("snKO").value, showKO:$("snShowKO").checked,
    koText:$("snKOText").value, date:$("snDate").value, years:parseFloat($("snYears").value)||2,
    slots:[0,1,2,3].map(i=>[snNorm($(`snT${i}`).value), $(`snN${i}`).value]) };
}
function snWrite(s){
  $("snType").value=s.type; $("snCcy").value=s.ccy; $("snStrike").value=s.strike; $("snKI").value=s.ki;
  $("snCoupon").value=s.coupon; $("snTenor").value=s.tenor; $("snKO").value=s.ko; $("snShowKO").checked=s.showKO;
  $("snKOText").value=s.koText; $("snDate").value=s.date; $("snYears").value=s.years;
  s.slots.forEach(([t,n],i)=>{ $(`snT${i}`).value = t||""; $(`snN${i}`).value = n||""; $(`snN${i}`).dataset.auto = (SNLIB[t] && n===SNLIB[t].name) ? "1" : "0"; snSlotMsg(i); });
}
function niceStep(range, n){ const raw = range/n, p = Math.pow(10, Math.floor(Math.log10(raw))), f = raw/p;
  return (f<=1?1:f<=2?2:f<=2.5?2.5:f<=5?5:10)*p; }
const fmtPx = v => v>=1000 ? v.toFixed(1) : v>=100 ? v.toFixed(1) : v.toFixed(2);

async function snEnsure(codes){
  await Promise.all(codes.filter(c=>SNLIB[c] && !SNLIB[c].px && SNLIB[c].sym).map(async c=>{ const X = un((await get(file(SNLIB[c].sym))).o); SNLIB[c].px = Array.from(X.d, (d,i)=>[d, X.c[i]]); }));
}
async function snRender(){
  const st0 = snRead();
  try{ await snEnsure(st0.slots.map(s=>s[0]).filter(Boolean)); }catch(e){ $("snFigure").innerHTML = '<p class="dn">股價資料讀取失敗，請重新整理。</p>'; return; }
  const st = snRead(), fig = $("snFigure");
  const und = st.slots.filter(([t])=>t && SNLIB[t]).map(([t,n])=>({code:t, name:n||SNLIB[t].name||t, px:SNLIB[t].px}));
  snStore.setItem("sn_state", JSON.stringify(st));
  if(!und.length){ fig.innerHTML = '<p class="dn">請至少輸入一檔標的代碼。</p>'; return; }
  if(!(st.strike>0)){ fig.innerHTML = '<p class="dn">請輸入履約價 %。</p>'; return; }
  const autoDate = Math.min(...und.map(u=>u.px[u.px.length-1][0]));
  const cd = st.date ? toDay(st.date) : autoDate;
  const from = Math.round(Date.UTC(fromDay(cd).getUTCFullYear(), fromDay(cd).getUTCMonth(), fromDay(cd).getUTCDate()) / DAY - st.years*365.25);
  const ki = parseFloat(st.ki), ko = parseFloat(st.ko);
  const hasKI = isFinite(ki) && ki>0, hasKO = isFinite(ko) && ko>0;
  for(const u of und){
    const i = lastIdxLE(u.px, cd);
    u.close = i>=0 ? u.px[i][1] : NaN; u.closeDay = i>=0 ? u.px[i][0] : null;
    u.k = u.close*st.strike/100; u.ki = hasKI ? u.close*ki/100 : null; u.ko = hasKO ? u.close*ko/100 : null;
    u.win = u.px.filter(p=>p[0]>=from && p[0]<=cd);
  }
  const n = und.length;
  const W = 1100, out = [];
  // ---- table ----
  const cols = [["架構",90],["標的代碼",110],["標的名稱",130],["收盤價",120],["履約價",110]];
  if(hasKI) cols.push(["下限價",110]);
  cols.push(["年化\n配息率",100],["期限\n(月)",80],["幣別",80],["KO提前出場",0]);
  const fixed = cols.reduce((a,c)=>a+c[1],0); cols[cols.length-1][1] = W - 20 - fixed;
  const koLines = st.koText.split("|").length;
  const tx = 10, hH = 58, rH = Math.max(36, Math.ceil((koLines*20 + 14)/n)), tH = hH + rH*n;
  const xs = []; let acc = tx; for(const c of cols){ xs.push(acc); acc += c[1]; }
  const G = "#16745A", LG = "#E8F3DA", BL = "#0000CC";
  const txt = (x,y,s,o={}) => out.push(`<text x="${x}" y="${y}" font-size="${o.fs||16}" text-anchor="${o.a||"middle"}" fill="${o.c||"#000"}" font-weight="${o.w||"bold"}">${esc(s)}</text>`);
  out.push(`<rect x="${tx}" y="10" width="${W-20}" height="${hH}" fill="${G}"/>`);
  out.push(`<rect x="${tx}" y="${10+hH}" width="${W-20}" height="${rH*n}" fill="${LG}"/>`);
  const sub = { "收盤價": md2(cd), "履約價": st.strike+"%", "下限價": hasKI ? ki+"%" : "" };
  cols.forEach(([h,w],i)=>{
    const cx = xs[i]+w/2, lines = h.split("\n");
    if(sub[h]){ txt(cx, 10+25, h, {c:"#fff"}); txt(cx, 10+47, sub[h], {c:"#FFFF00"}); }
    else if(lines.length>1){ txt(cx, 10+25, lines[0], {c:"#fff"}); txt(cx, 10+46, lines[1], {c:"#fff"}); }
    else txt(cx, 10+hH/2+6, h, {c:"#fff"});
    if(i) out.push(`<line x1="${xs[i]}" x2="${xs[i]}" y1="10" y2="${10+tH}" stroke="#fff" stroke-width="2"/>`);
  });
  for(let r=1;r<n;r++){
    const y = 10+hH+rH*r, perRow = ["標的代碼","標的名稱","收盤價","履約價","下限價"];
    cols.forEach(([h,w],i)=>{ if(perRow.includes(h)) out.push(`<line x1="${xs[i]}" x2="${xs[i]+w}" y1="${y}" y2="${y}" stroke="#fff" stroke-width="2"/>`); });
  }
  const mid = 10+hH+rH*n/2;
  cols.forEach(([h,w],i)=>{
    const cx = xs[i]+w/2;
    und.forEach((u,r)=>{
      const y = 10+hH+rH*r+rH/2+6;
      if(h==="標的代碼") txt(cx,y,u.code,{c:BL});
      if(h==="標的名稱") txt(cx,y,u.name,{c:BL});
      if(h==="收盤價") txt(xs[i]+w-12,y,fmtPx(u.close),{a:"end"});
      if(h==="履約價") txt(xs[i]+w-12,y,fmtPx(u.k),{a:"end"});
      if(h==="下限價") txt(xs[i]+w-12,y,fmtPx(u.ki),{a:"end"});
    });
    const merged = {"架構":st.type, "年化\n配息率": st.coupon!=="" ? (+st.coupon).toFixed(2)+"%" : "", "期限\n(月)":st.tenor, "幣別":st.ccy};
    if(h in merged) txt(cx, mid+6, merged[h]);
    if(h==="KO提前出場"){ const L = st.koText.split("|"); L.forEach((s,k)=>txt(cx, mid+6+(k-(L.length-1)/2)*20, s)); }
  });
  // ---- charts ----
  const top = 10 + tH + 24;
  const colsN = n===1 ? 1 : 2, rowsN = Math.ceil(n/colsN);
  const cw = (W-20 - (colsN-1)*16)/colsN, chH = n===1 ? 470 : n===2 ? 420 : 360;
  und.forEach((u,i)=>{
    const ox = 10 + (i%colsN)*(cw+16), oy = top + Math.floor(i/colsN)*(chH+16);
    snChart(out, u, ox, oy, cw, chH, from, cd, st, hasKI, hasKO && st.showKO);
  });
  const H = top + rowsN*(chH+16) + 4;
  fig.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" font-family='"Microsoft JhengHei","PingFang TC","Noto Sans TC",sans-serif'><rect width="${W}" height="${H}" fill="#fff"/>${out.join("")}</svg>`;
  $("snStatus").innerHTML = und.map(u=>`${esc(u.code)}：${ymd(u.px[0][0])} ~ ${ymd(u.px[u.px.length-1][0])}`).join("<br>")
    + (st.date ? "" : `<br>收盤日（自動）：<b>${ymd(cd)}</b>`)
    + und.filter(u=>u.closeDay!==cd).map(u=>`<br><span class="dn">${esc(u.code)} 在 ${ymd(cd)} 無報價，改用 ${u.closeDay?ymd(u.closeDay):"-"}</span>`).join("");
}
function md2(d){ const t=fromDay(d); return `${t.getUTCMonth()+1}/${t.getUTCDate()}/${t.getUTCFullYear()}`; }
function snChart(out, u, ox, oy, w, h, from, to, st, hasKI, drawKO){
  out.push(`<rect x="${ox}" y="${oy}" width="${w}" height="${h}" fill="#fff" stroke="#BFBFBF"/>`);
  out.push(`<text x="${ox+w/2}" y="${oy+30}" font-size="19" text-anchor="middle" fill="#595959">${esc(u.name)} (${esc(u.code)})</text>`);
  const pl = ox+62, pr = ox+w-62, pt = oy+50, pb = oy+h-52;
  const pts = u.win; if(pts.length<2){ out.push(`<text x="${ox+w/2}" y="${oy+h/2}" text-anchor="middle" fill="#c00">此期間無資料</text>`); return; }
  const vals = pts.map(p=>p[1]).concat([u.k]); if(hasKI) vals.push(u.ki); if(drawKO) vals.push(u.ko);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const step = niceStep(hi-lo, 5); lo = Math.floor((lo - (hi-lo)*0.03)/step)*step; hi = Math.ceil((hi + (hi-lo)*0.03)/step)*step;
  const X = d => pl + (d-from)/(to-from)*(pr-pl), Y = v => pb - (v-lo)/(hi-lo)*(pb-pt);
  for(let v=lo; v<=hi+step*1e-6; v+=step){
    out.push(`<line x1="${pl}" x2="${pr}" y1="${Y(v)}" y2="${Y(v)}" stroke="#E7E6E6"/>`);
    out.push(`<text x="${pl-8}" y="${Y(v)+5}" font-size="14" text-anchor="end" fill="#595959">${+v.toFixed(2)}</text>`);
  }
  // x ticks: month starts, every k months
  const span = (to-from)/30.44, k = span>30 ? 6 : span>14 ? 3 : span>6 ? 2 : 1;
  const f0 = fromDay(from);
  for(let mi = f0.getUTCMonth()+1; ; mi++){
    const d = Math.round(Date.UTC(f0.getUTCFullYear(), mi, 1)/DAY); if(d>to) break;
    const t = fromDay(d), mm = t.getUTCMonth()+1;
    if((mm-1)%k===0){ const x = X(d);
      out.push(`<line x1="${x}" x2="${x}" y1="${pt}" y2="${pb}" stroke="#F2F2F2"/>`);
      out.push(`<text x="${x}" y="${pb+20}" font-size="13" text-anchor="middle" fill="#595959">${String(t.getUTCFullYear()%100).padStart(2,"0")}/${mm}</text>`); }
  }
  out.push(`<line x1="${pl}" x2="${pr}" y1="${pb}" y2="${pb}" stroke="#BFBFBF"/>`);
  out.push(`<path d="${pts.map((p,i)=>(i?"L":"M")+X(p[0]).toFixed(1)+","+Y(p[1]).toFixed(1)).join("")}" fill="none" stroke="#4472C4" stroke-width="2.2" stroke-linejoin="round"/>`);
  const level = (v, col, label, dash) => {
    out.push(`<line x1="${pl}" x2="${pr}" y1="${Y(v)}" y2="${Y(v)}" stroke="${col}" stroke-width="2" stroke-dasharray="${dash}"/>`);
    out.push(`<text x="${pl+8}" y="${Y(v)-7}" font-size="16" font-weight="bold" fill="${col}" stroke="#fff" stroke-width="4" paint-order="stroke">${esc(label)} ${fmtPx(v)}</text>`);
  };
  level(u.k, "#FF0000", "履約價", "8,5");
  if(hasKI) level(u.ki, "#FF0000", "下限價", "3,4");
  if(drawKO) level(u.ko, "#00B050", "KO", "8,5");
  const L = pts[pts.length-1];
  out.push(`<circle cx="${X(L[0])}" cy="${Y(L[1])}" r="4.5" fill="#fff" stroke="#4472C4" stroke-width="2"/>`);
  out.push(`<text x="${X(L[0])+7}" y="${Y(L[1])+5}" font-size="14" font-weight="bold" fill="#1F3864">${fmtPx(L[1])}</text>`);
}
async function snLoadExcel(file){
  $("snStatus").innerHTML = "讀取中…";
  try{
    if(!window.XLSX) await loadScript("https://cdn.sheetjs.com/xlsx-0.20.3/package/dist/xlsx.full.min.js");
    const wb = XLSX.read(await file.arrayBuffer(), {type:"array", cellDates:true});
    const ws = wb.Sheets["DATA"] || wb.Sheets[wb.SheetNames[0]];
    const rows = XLSX.utils.sheet_to_json(ws, {header:1, raw:true});
    const toD = v => v instanceof Date ? Math.round(Date.UTC(v.getFullYear(),v.getMonth(),v.getDate())/DAY) : typeof v==="number" ? Math.round(v-25569) : null;
    // names table: a cell equal to the code, next cell a text name
    const names = {};
    for(const r of rows) for(let c=0;c<(r?.length||0)-1;c++) if(typeof r[c]==="string" && typeof r[c+1]==="string" && /^[A-Z0-9.\/ ]{1,12}$/.test(r[c].trim()) && r[c+1].trim()) names[r[c].trim()] = names[r[c].trim()] || r[c+1].trim();
    let added = [];
    const hdrRow = rows.findIndex(r => r && r.some(v => typeof v==="string" && /\s(EQUITY|INDEX|CURNCY|COMDTY)\s*$/i.test(v)));
    if(hdrRow<0) throw new Error("DATA 工作表找不到「代碼 US EQUITY」標題列");
    const lib = JSON.parse(snStore.getItem("sn_lib")||"{}");
    rows[hdrRow].forEach((v,c)=>{
      if(typeof v!=="string" || !/\s(EQUITY|INDEX|CURNCY|COMDTY)\s*$/i.test(v)) return;
      const tk = v.trim().split(/\s+/), mkt = (tk[1]||"").toUpperCase();
      const code = (["US","TT",""].includes(mkt) || tk.length<3) ? tk[0].toUpperCase() : (tk[0]+" "+mkt).toUpperCase();
      const above = hdrRow>0 ? rows[hdrRow-1]?.[c] : null;
      const nm = (above!=null && String(above).trim() && String(above).trim()!==tk[0]) ? String(above).trim() : null;
      const px = [];
      for(let r=hdrRow+1;r<rows.length;r++){ const d = toD(rows[r]?.[c]), p = rows[r]?.[c+1]; if(d!=null && d>3000 && typeof p==="number") px.push([d, +p.toFixed(4)]); }
      if(px.length<5) return;
      px.sort((a,b)=>a[0]-b[0]);
      const ent = {name: nm || names[code] || SNLIB[code]?.name || code, mkt, px};
      SNLIB[code] = ent; lib[code] = ent; added.push(code);
    });
    if(!added.length) throw new Error("沒有讀到任何價格資料");
    try{ snStore.setItem("sn_lib", JSON.stringify(lib)); }catch(_){}
    const st = snRead(); snSlotsUI();
    // put the uploaded tickers into the slots
    st.slots = added.slice(0,4).map(c=>[c, SNLIB[c].name]); while(st.slots.length<4) st.slots.push(["",""]);
    st.date = ""; snWrite(st); snRender();
    $("snStatus").innerHTML = `已載入：<b>${added.map(esc).join(", ")}</b><br>` + $("snStatus").innerHTML;
  }catch(err){ $("snStatus").innerHTML = `<span class="dn">載入失敗：${esc(err.message||err)}</span>`; }
}
function svgToPng(svg, name){
  const vb = svg.viewBox.baseVal, scale = 2, xml = new XMLSerializer().serializeToString(svg), img = new Image();
  img.onload = () => { const cv = document.createElement("canvas"); cv.width = vb.width*scale; cv.height = vb.height*scale;
    const ctx = cv.getContext("2d"); ctx.fillStyle="#fff"; ctx.fillRect(0,0,cv.width,cv.height); ctx.drawImage(img,0,0,cv.width,cv.height);
    const a = document.createElement("a"); a.download = name; a.href = cv.toDataURL("image/png"); a.click(); };
  img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(xml);
}
async function snInit(){
  snLoadLib(); snSlotsUI();
  $("snTok").value = snStore.getItem("sn_gh_token") || "";
  $("snTokSave").onclick = async () => {
    const v = $("snTok").value.trim(); if(!v) return;
    snStore.setItem("sn_gh_token", v); $("snTokMsg").textContent = "測試中…";
    try{ await snGH("/actions/workflows/sn.yml"); $("snTokMsg").innerHTML = "權杖可用，已存在這台瀏覽器。";
      if(snWantAdd!==null){ const i = snWantAdd; snWantAdd = null; snAddTicker(i); } }
    catch(e){ $("snTokMsg").innerHTML = `<span class="dn">${esc(e.message)}</span>`; }
  };
  $("snTokClear").onclick = () => { snStore.removeItem("sn_gh_token"); $("snTok").value = ""; $("snTokMsg").textContent = "已清除。"; };
  if(Object.keys(SN_PENDING).length) snPoll();
  let st = {...SN_DEFAULTS};
  try{ const s = JSON.parse(snStore.getItem("sn_state")||"null"); if(s) st = {...st, ...s}; }catch(_){}
  snWrite(st); snRender();
  document.querySelectorAll("#snControls input:not([type=file]):not([id^=snN]):not([id^=snT]):not(#snTok)").forEach(el=>el.addEventListener("input", snRender));
  $("snPng").onclick = () => { const s = $("snFigure").querySelector("svg"); if(s) svgToPng(s, `SN_${snRead().slots.filter(x=>x[0]).map(x=>x[0]).join("_")}.png`); };
  $("snReset").onclick = () => { snWrite(SN_DEFAULTS); snRender(); };
  $("snFile").onchange = ev => { const f = ev.target.files[0]; if(f) snLoadExcel(f); };
}
window.EA_sn = el => { el.innerHTML = `<div class="w"><div class="hero" style="padding-bottom:8px"><div><p><a href="#/tools">工具</a></p><h1>SN 走勢圖</h1><p>選標的，改履約價、下限價與 KO，表格和走勢圖會自動重畫，可以下載成圖檔貼進簡報。</p></div></div>
<div class="tl"><form class="tf" id="snControls" onsubmit="return false"><h2>商品條件</h2><div class="fr"><label>架構<input type="text" id="snType"></label><label>幣別<input type="text" id="snCcy"></label></div><div class="fr"><label>履約價（%）<input type="number" id="snStrike" step="1" min="1" max="200"></label><label>下限價（%）<input type="number" id="snKI" step="1" min="0" max="200" placeholder="無"></label></div><div class="fr"><label>年化配息率（%）<input type="number" id="snCoupon" step="0.01" min="0"></label><label>期限（月）<input type="number" id="snTenor" step="1" min="1"></label></div><div class="fr"><label>KO（%）<input type="number" id="snKO" step="1" min="0" placeholder="無"></label><label class="ck"><input type="checkbox" id="snShowKO">圖上畫 KO 線</label></div><label>KO 提前出場說明<input type="text" id="snKOText"></label><p class="hint">用「|」換行，例如 120%(每日)|保證配息1m</p>
<h2>標的與期間</h2><div class="fr"><label>收盤日<input type="date" id="snDate"></label><label>走勢期間（年）<input type="number" id="snYears" step="0.5" min="0.5" max="3"></label></div><p class="hint">收盤日留空時，用所有標的都有資料的最新一天。</p><div id="snSlots"></div>
<div class="ct" style="margin-top:14px"><button type="button" class="pill" id="snPng" aria-pressed="true">下載圖檔</button><button type="button" class="pill" id="snReset">恢復預設值</button></div><p class="hint" id="snStatus"></p>
<details id="snTokBox"><summary>新增清單外的標的</summary><p class="hint">打出清單裡沒有的代碼並按「新增」時，會請 GitHub 去抓股價，需要一組權杖。到 <a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noopener">GitHub 權杖頁</a>建立，只選 peterpita-tech/Peterpita，權限開 Actions 的 Read and write。權杖只存在這台裝置的瀏覽器，只會送到 api.github.com。</p><label>權杖<input type="password" id="snTok" autocomplete="off"></label><div class="ct" style="margin-top:8px"><button type="button" class="pill" id="snTokSave">儲存並測試</button><button type="button" class="pill" id="snTokClear">清除</button></div><p class="hint" id="snTokMsg"></p></details>
<details><summary>上傳 Bloomberg Excel</summary><p class="hint">上傳「SN標的股價抓取.xlsx」或「常用SN製作走勢圖」，標的只存在這台裝置。</p><input type="file" id="snFile" accept=".xlsx,.xlsm,.xls"></details></form><div class="card fig" id="snFigure"></div></div></div>`; snInit(); };
})();
