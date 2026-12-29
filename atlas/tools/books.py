"""把私人書籍筆記庫（index.html、notes.json、reader.js）轉成網站上的 books/。
重跑：python atlas/tools/books.py <私人版資料夾> [圖解頁資料夾]
圖解頁（FAST 圖解筆記）一本一個檔，檔名是筆記編號去掉 b-；會轉成 books/<檔名>.html。
拿掉雲端硬碟連結；網頁上的編輯與閱讀狀態只存在讀者自己的瀏覽器。
"""
import json, re, shutil, sys
from pathlib import Path
HEX = {"#8fc1f5": "#c3c7cc", "#ff7a5f": "#f2696c", "#ff6a1f": "#f2696c", "#ff9a66": "#f58a8c", "#aeb2ba": "#a0a6ad", "#c3c5ca": "#c3c7cc"}

# 圖說提到的顏色，跟著新配色改
WORD = {"綠色是終極因": "藍色是終極因", "橘色是原料": "紅色是原料", "橘色是快變": "紅色是快變", "藍色長條是成交量最大": "紅色長條是成交量最大", "深色是書中認為": "藍色是書中認為"}


def skin(t):
    """圖解頁換成網站的字型與配色：拿掉 Google 字型，掛上 fonts.css 與 fast.css。重複執行結果不變。"""
    t = re.sub(r'\n?<link[^>]*(?:fonts\.googleapis|fonts\.gstatic|\.\./fonts\.css|fast\.css)[^>]*>', "", t)
    b = [m.end() for m in re.finditer("</style>", t)][-1]; head, body = t[:b], t[b:]
    for x, y in {**HEX, **WORD}.items(): body = body.replace(x, y)
    return head + '\n<link rel="stylesheet" href="../fonts.css">\n<link rel="stylesheet" href="fast.css?v=1">' + body


def fast(h, N):
    """書架最上方的「FAST 圖解筆記」：有圖解頁的書各放一張卡片。重跑會換掉舊的那一區。"""
    esc = lambda t: t.replace("&", "&amp;").replace("<", "&lt;"); L = []
    for n in N:
        m = re.search(r"^圖解版：\[[^\]]*\]\([^)]*/books/([\w-]+)\.html\)(?:（(.*?)）)?", n.get("body", ""), re.M)
        if m: L.append(f'<a href="{m[1]}.html" target="_top"><strong>{esc(re.split("：", n["title"])[0])}</strong><span>{esc((m[2] or "").split("；")[-1].removeprefix("含"))}</span></a>')
    x = ('<!--fast--><style>.fa{max-width:1340px;margin:0 auto;padding:0 24px 26px}.fa h2{font-size:22px;margin:0 0 12px}.fa h2 small{font:500 14px/1.4 var(--sans);color:var(--mut);margin-left:12px}.fa>div{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(300px,100%),1fr));gap:12px}.fa a{display:grid;gap:4px;align-content:start;padding:14px 18px;border-radius:14px;background:var(--panel);text-decoration:none}.fa a:hover{background:var(--raise)}.fa strong{font:700 18px/1.45 var(--serif)}.fa span{font-size:14px;line-height:1.6;color:var(--mut)}@media(max-width:700px){.fa{padding:0 16px 20px}.fa h2 small{display:block;margin:4px 0 0}}</style>'
         f'<section class="fa" aria-label="FAST 圖解筆記"><h2>FAST 圖解筆記<small>{len(L)} 本，用圖表讀懂一本書</small></h2><div>{"".join(L)}</div></section><!--/fast-->\n  ') if L else ""
    # 左側的裝飾直線不用：章節目錄的目前位置改用底色
    h = h.replace("border:0;border-left:3px solid transparent;border-radius:0;min-height:40px", "border:0;border-radius:10px;min-height:40px").replace(".cnav button[aria-current]{border-color:var(--c);", ".cnav button[aria-current]{background:var(--raise);")
    h = re.sub(r"<!--fast-->.*?<!--/fast-->\s*", "", h, flags=re.S); k = '<div class="shelf" id="shelf">'; assert h.count(k) == 1; return h.replace(k, x + k)


R = Path(__file__).resolve().parents[2]; S = Path(sys.argv[1]); rd = lambda p: Path(p).read_text(encoding="utf-8")
h = rd(S / "index.html"); N = json.loads(rd(S / "notes.json"))
for n in N: n.pop("drive", None)
# 圖解頁：私人連結換成網站上的頁面；沒有圖解頁的書，拿掉那一行
SITE = "https://peterpita-tech.github.io/Peterpita/books/"; PG = {}
for f in sorted(Path(sys.argv[2]).glob("*.html")) if len(sys.argv) > 2 else []: PG[f.stem] = rd(f)
ART = {}   # 私人頁面代號 → 檔名
for n in N:
    m = re.search(r"^圖解版：\[[^\]]*\]\(https://claude\.ai/artifact/(\w+)\)", n.get("body", ""), re.M); k = n["id"][2:]
    if not m: continue
    if k in PG or (R / f"books/{k}.html").exists(): ART[m[1]] = k; n["body"] = n["body"].replace(f"https://claude.ai/artifact/{m[1]}", f"{SITE}{k}.html").replace("（關鍵詞、概念圖", "（概念圖")
    else: n["body"] = re.sub(r"^圖解版：.*\n+", "", n["body"], count=1, flags=re.M)
for k, t in PG.items():
    t = re.sub(r"<h3>列出關鍵詞</h3><ul class=\"kw\">.*?</ul>\s*", "", t, flags=re.S)
    for a, b in (("先認得詞，再分輕重，最後決定要學到什麼程度。", "先分輕重，再決定要學到什麼程度。"), ("認得下面這些詞，就抓得到主線。", "")): t = t.replace(a, b)
    t = re.sub(r"https://claude\.ai/artifact/(\w+)", lambda m: ART[m[1]] + ".html" if m[1] in ART else "./", t)
    t = t.replace('name="claude:search"', 'name="description"').replace("</title>", "</title><script>try{document.documentElement.dataset.theme=new URLSearchParams(location.search).get('theme')||localStorage.getItem('ea:theme')||'light'}catch{}</script>", 1)
    assert "claude.ai" not in t and "要先認得哪些詞" not in t and "列出關鍵詞" not in t, k; (R / f"books/{k}.html").write_text(skin(t), encoding="utf-8")
cn = lambda n: (lambda d: d[n] if n < 10 else ("" if n < 20 else d[n // 10]) + "十" + (d[n % 10] if n % 10 else ""))("零一二三四五六七八九")
books = sum(n["type"] == "source" for n in N) - 1


def sub(a, b):
    global h
    assert a in h, a[:80]; h = h.replace(a, b, 1)


h = re.sub(r'<link rel="(preconnect|stylesheet)"[^>]*>\s*', "", h); h = re.sub(r'<meta name="claude:search"[^>]*>\s*', "", h)
h = re.sub(r"<html[^>]*>", '<html lang="zh-Hant" data-theme="light">', h, count=1)
sub("</title>", f"""</title>
<meta name="description" content="{cn(books)}本投資、決策、經營與政經書籍和一期雜誌的康乃爾式讀書筆記：書架、觀念卡、關聯圖、書與書的分歧與檢查表，也可以直接閱讀自己的 EPUB。">
<script>try{{document.documentElement.dataset.theme=new URLSearchParams(location.search).get('theme')||localStorage.getItem('ea:theme')||'light'}}catch{{}}if(window.top!==window)document.documentElement.classList.add('in')</script>
<link rel="stylesheet" href="../fonts.css">""")
a = h.index("/* 白底配書脊色塊"); b = h.index(":root[data-theme=light]{color-scheme:light}")
F = '"Atlas Serif","Noto Serif TC","Songti TC","PMingLiU",serif'
h = h[:a] + f"""/* 跟網站同一套銀灰與墨黑；書背維持分類的顏色 */
:root{{color-scheme:light;--bg:light-dark(#dde1e5,#1d1e20);--panel:light-dark(#eff1f3,#28292c);--raise:light-dark(#e4e7ea,#313337);--line:light-dark(#c3cad0,#3a3c41);--ink:light-dark(#101214,#f0f1f3);--mut:light-dark(#525a62,#a0a6ad);--acc:light-dark(#101214,#f6f7f8);--on:light-dark(#f4f5f6,#141517);
--invest:light-dark(#33587f,#41698f);--uncertain:light-dark(#8e2f36,#a2454b);--company:light-dark(#80601f,#8f6d2a);--ai:light-dark(#57508a,#69619d);--self:light-dark(#2f6464,#3b7676);--world:light-dark(#4b545e,#606b76);
--card:light-dark(#30343a,#cfd3d8);--conflict:light-dark(#c5282f,#f2696c);--tool:light-dark(#80601f,#d9a04a);--hub:var(--mut);
--band:light-dark(#26282b,#28292c);--bandi:light-dark(#f4f5f6,#eef0f2);--board:light-dark(#26282b,#7d828a);
--serif:{F};--sans:{F}}}
""" + h[b:]
sub("</head>", """<style>h1,h2,h3{font-weight:700!important}body{font-weight:500}button,.btn{border-radius:22px}input,select,textarea{border:0;border-radius:12px;background:light-dark(#fbfcfc,#2f3135)}.seg button:first-child{border-radius:22px 0 0 22px}.seg button:last-child{border-radius:0 22px 22px 0}.top{background:color-mix(in srgb,var(--bg) 90%,transparent);backdrop-filter:blur(12px);border:0}.top nav a[aria-current]{background:none!important;border-radius:0;box-shadow:inset 0 -1.5px 0 var(--ink)}.rt li a{border-radius:18px}.site{font:700 17px/1 var(--serif);letter-spacing:.2em;text-decoration:none;padding:14px 0;white-space:nowrap}.in .site{display:none}@media(max-width:480px){html:not(.in) #bExp{display:none}.site{font-size:14px;letter-spacing:.12em}}</style>
</head>""")
sub('<a class="brand"', '<a class="site" href="../">PETERPITA</a><a class="brand"')
i = h.index("<script", h.index("<body"))
h = h[:i] + '<script type="application/json" id="notes-data">' + json.dumps(N, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/").replace("<!--", "\\u003c!--") + """</script>
<script>
{ // 筆記內嵌於本檔，修改只存在這個瀏覽器的 localStorage
const K='bookkb:',raw=document.getElementById('notes-data').textContent,f0=globalThis.fetch;
globalThis.fetch=(u,...a)=>u==='notes.json'?Promise.resolve({ok:true,json:async()=>JSON.parse(raw)}):f0(u,...a);
let ok=false;try{localStorage.setItem(K+'test','1');localStorage.removeItem(K+'test');ok=true}catch{}
const subs={};
const load=c=>{const s=localStorage.getItem(K+c);return s?JSON.parse(s):{}};
const fire=c=>(subs[c]||[]).forEach(f=>f({docs:Object.entries(load(c)).map(([id,d])=>({id,exists:true,data:()=>d}))}));
const save=(c,o)=>{try{localStorage.setItem(K+c,JSON.stringify(o))}catch{throw{code:'quota_exceeded'}}setTimeout(()=>fire(c),0)};
const db={collection:c=>({onSnapshot:f=>{(subs[c]=subs[c]||[]).push(f);setTimeout(()=>fire(c),0);return()=>{}}}),
 doc:p=>{const i=p.indexOf('/'),c=p.slice(0,i),id=p.slice(i+1);return{set:async d=>{const o=load(c);o[id]=d;save(c,o)},delete:async()=>{const o=load(c);delete o[id];save(c,o)}}}};
const dl={save:async({filename,data})=>{const a=document.createElement('a'),b=data instanceof Blob?data:new Blob([data]);a.href=URL.createObjectURL(b);a.download=filename;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),60000);return{status:'saved'}}};
globalThis.claude={use:async n=>n==='db'?(ok?db:null):n==='downloads'?dl:null};
addEventListener('storage',e=>{if(e.key&&e.key.startsWith(K))fire(e.key.slice(K.length))});
}
</script>
""" + h[i:]
h = re.sub(r'n\.drive&&/\^\[\\w-\]\+\$/\.test\(n\.drive\)\?`.*?`:', "false?'':", h, count=1)
assert "drive.google" not in h, "還有雲端硬碟連結"
h = fast(h, N)
(R / "books/index.html").write_text(h, encoding="utf-8"); shutil.copy(S / "reader.js", R / "books/reader.js")
print("圖解頁", sorted(PG)); print("books/index.html", len(h.encode()), "筆記", len(N), "本書", books)
