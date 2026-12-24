"""新增個股資料以外的標的（日股、港股、ETF 等）： python pipeline/add.py "7203.T 豐田, 6488 環球晶"
台股打數字即可，會自動判斷上市或上櫃。結果寫進 pipeline/extra.csv。"""
import re, sys
from pathlib import Path

import px

F = Path(__file__).resolve().parent / "extra.csv"; have = px.extra(); mks = set()
for part in re.split(r"[,，;；\n]+", sys.argv[1]):
    code, _, name = part.strip().partition(" "); code = code.strip().upper()
    if not code: continue
    if not re.fullmatch(r"[A-Z0-9.\-^=]{1,15}", code): sys.exit(f"::error::{code} 的格式不對")
    for s in ([code + ".TW", code + ".TWO"] if re.fullmatch(r"\d{4,6}[A-Z]?", code) else [code]):
        if len(px.yf.download(s, period="3y", auto_adjust=False)) >= 5: break
    else: sys.exit(f"::error::{code} 在 Yahoo 找不到資料")
    if s not in have:
        nm = name.strip()
        if not nm:
            try: i = px.yf.Ticker(s).info; nm = (i.get("shortName") or i.get("longName") or s).replace(",", " ")
            except Exception: nm = s  # noqa: BLE001
        F.write_text(F.read_text(encoding="utf-8").rstrip("\n") + f"\n{s},{nm}\n", encoding="utf-8"); have[s] = nm
    mks.add(px.mk_of(s)); print("已加入", s, have[s])
print("markets=" + " ".join(sorted(mks)))
