"""把標題用的明體縮成只含本站用到的字，重跑：python atlas/tools/font.py <組好的 _site 目錄>
需要 Noto Serif CJK TC Bold（apt install fonts-noto-cjk）與 fonttools、brotli。"""
import json, re, subprocess, sys
from pathlib import Path
A = Path(__file__).resolve().parents[1]; D = Path(sys.argv[1]) / "data"
M = json.loads((D / "m.json").read_text(encoding="utf-8")); B = json.loads((D / "bt.json").read_text(encoding="utf-8")); S = json.loads((D / "strat.json").read_text(encoding="utf-8"))
t = "".join(M["n"]) + "".join(M["ind"]) + (A / "app.js").read_text(encoding="utf-8") + (A / "index.html").read_text(encoding="utf-8") + "".join(r[1] for r in B["rules"]) + "".join(s["name"] for k in S for s in S[k])
for f in A.glob("*.js"): t += f.read_text(encoding="utf-8")
t += "".join(chr(c) for c in range(32, 127)) + "　，。、；：「」『』（）！？％＋－×÷…—−·．"
if (D / "chain.json").exists(): C = json.loads((D / "chain.json").read_text(encoding="utf-8")); t += "".join(e[0] for e in C["e"]) + "".join(g for g, _ in C["themes"])
if (D / "mops.json").exists(): t += "".join(r[4] for r in json.loads((D / "mops.json").read_text(encoding="utf-8"))["r"])
Path("/tmp/atlas_chars.txt").write_text("".join(sorted({c for c in t if ord(c) >= 32 and not 0xD800 <= ord(c) <= 0xDFFF})), encoding="utf-8")
subprocess.run(["pyftsubset", "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc", "--font-number=3", "--text-file=/tmp/atlas_chars.txt", "--flavor=woff2", f"--output-file={A/'serif.woff2'}", "--layout-features=kern,palt,vert", "--no-hinting"], check=True)
print(len(Path("/tmp/atlas_chars.txt").read_text(encoding="utf-8")), (A / "serif.woff2").stat().st_size)
