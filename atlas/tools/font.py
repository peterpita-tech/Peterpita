"""把 Noto Serif TC 縮成網站用的五個字型檔，並產生 fonts.css。
重跑：python atlas/tools/font.py <組好的 _site 目錄>
需要 Noto Serif CJK TC 的 Medium 與 Bold（apt install fonts-noto-cjk-extra）、fonttools、brotli。

serif-m1、serif-b1：介面、股票名稱、新聞標題、書名等一定會用到的字，進站就下載。
serif-m2：個股、公告、筆記內文裡較少見的字。serif-m3、serif-b2：其餘常用字。這三個等畫面出現才下載。
"""
import json, re, subprocess, sys, tempfile
from collections import Counter
from pathlib import Path
A = Path(__file__).resolve().parents[1]; R = A.parent; S = Path(sys.argv[1]); D = S / "data"
rd = lambda p: Path(p).read_text(encoding="utf-8"); js = lambda p: json.loads(rd(p))
ok = lambda t: {c for c in t if ord(c) >= 32 and not 0xD800 <= ord(c) <= 0xF8FF}
M = js(D / "m.json"); book = rd(R / "books/index.html"); i = book.index('id="notes-data">') + 16; notes = book[i:book.index("</script>", i)]; N = json.loads(notes); page = book[:i] + book[i + len(notes):]
ui = "".join(rd(f) for f in A.glob("*.js") if f.name != "parts3d.js") + rd(A / "index.html") + "".join(chr(c) for c in range(32, 256)) + "　，。、；：「」『』《》（）！？％＋－×÷…—–−·．→↓↑★～｜〈〉"
ui += "".join(M["n"]) + "".join(M["ind"]) + rd(D / "bt.json") + rd(D / "strat.json") + "".join(e[0] for e in js(D / "chain.json")["e"])
if (D / "ns.json").exists(): ui += json.dumps(js(D / "ns.json")["indicators"], ensure_ascii=False)
head = ui + page
for x in N:
    b = x.get("body") or ""; head += x.get("title", "") + (x.get("author") or "") + (x.get("short") or "") + "".join(re.findall(r"^#+ .*$", b, re.M)) + "".join(re.findall(r"\*\*(.+?)\*\*", b)) + "".join(re.findall(r"^\|[^|]*\|", b, re.M))
cnt = Counter(c for f in (D / "s").glob("*.json") for c in ok(rd(f)))
m1 = ok(ui + page + "".join(rd(D / f) for f in ("ns.json", "mops.json") if (D / f).exists())) | {c for c, k in cnt.items() if k >= 20}; used = ok(notes + "".join(rd(f) for f in D.rglob("*.json") if f.parent.name != "fred" or f.name == "i.json"))
big5 = set()
for hi in range(0xA4, 0xC7):
    for lo in [*range(0x40, 0x7F), *range(0xA1, 0xFF)]:
        try: big5.add(bytes([hi, lo]).decode("big5"))
        except UnicodeDecodeError: pass
b1 = ok(head); SETS = [("serif-m3", "Medium", big5 - used - m1), ("serif-m2", "Medium", used - m1), ("serif-m1", "Medium", m1), ("serif-b2", "Bold", (big5 | used) - b1), ("serif-b1", "Bold", b1)]


def rng(s):
    c = sorted(map(ord, s)); o = []; a = p = c[0]
    for x in [*c[1:], None]:
        if x != p + 1 if x is not None else True: o.append(f"U+{a:X}" if a == p else f"U+{a:X}-{p:X}"); a = x
        p = x
    return ",".join(o)


css = "/* 由 tools/font.py 產生 */\n"
for name, w, s in SETS:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as f: f.write("".join(sorted(s)))
    subprocess.run(["pyftsubset", f"/usr/share/fonts/opentype/noto/NotoSerifCJK-{w}.ttc", "--font-number=3", f"--text-file={f.name}", "--flavor=woff2", f"--output-file={A / (name + '.woff2')}", "--layout-features=kern,palt,vert", "--no-hinting"], check=True)
    # 範圍重疊時，後面宣告的優先：先放「其餘的字」，再放清單明確的，清單就不用列第三包
    r = "U+100-FFFF" if name in ("serif-m3", "serif-b2") else rng(s)
    css += f'@font-face{{font-family:"Atlas Serif";font-weight:{"100 500" if w == "Medium" else "600 900"};font-display:swap;src:url({name}.woff2) format("woff2");unicode-range:{r}}}\n'
    print(name, len(s), "字", (A / (name + ".woff2")).stat().st_size)
(A / "fonts.css").write_text(css, encoding="utf-8"); print("fonts.css", len(css))
