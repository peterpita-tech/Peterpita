"""供應鏈輪動：每條供應鏈最近一週、一個月、三個月，比同一市場全部股票強多少。台股與美股各跑一次。

名單來自 src/ind.json 與 src/ind_us.json（由 tools/ind.js 產生）。強弱一律取公司漲跌幅的中位數，單一飆股不會帶偏結果。
數字用還原股價計算，單位是千分之一（12 代表 1.2%）。
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

H, WEEKS, LINE = (5, 20, 60), 12, 120
t10 = lambda x: None if x is None or x != x else int(round(float(x) * 1000))


def build(src, P, bench=None):
    """P：代號 → 還原收盤價（Series）；bench：大盤收盤價（台股用加權指數，美股用 SPY）"""
    ind = json.loads(Path(src).read_text(encoding="utf-8")); D = pd.DataFrame(P).sort_index()
    D = D[D.notna().mean(axis=1) > .5].ffill(limit=5).iloc[-(LINE + 1):]; last = D.index[-1]
    r = {n: D.iloc[-1] / D.iloc[-1 - n] - 1 for n in H}; wk = [D.iloc[-1 - 5 * k] / D.iloc[-6 - 5 * k] - 1 for k in range(WEEKS)][::-1]
    med = lambda s, m=None: float(np.nanmedian(s.reindex(m) if m is not None else s)) if (m is None or s.reindex(m).notna().any()) else None
    base = [med(x) for x in wk]; line = lambda m: [int(round(v * 1000)) for v in (D[m] / D[m].bfill().iloc[0]).mean(axis=1)]; out = {}
    for k, st in ind.items():
        m = [c for c in dict.fromkeys(c for _, L in st for c in L) if c in D.columns and pd.notna(D[c].iloc[-1])]
        if len(m) < 4: continue
        out[k] = {"n": len(m), "r": [t10(med(r[n], m)) for n in H], "s": [[a, *(t10(med(r[n], [c for c in L if c in D.columns])) for n in H)] for a, L in st], "w": [t10(med(x, m) - b) for x, b in zip(wk, base)], "l": line(m)}
    o = {"date": f"{last:%Y-%m-%d}", "h": list(H), "all": [t10(med(r[n])) for n in H], "wk": [f"{D.index[-1 - 5 * k]:%Y-%m-%d}" for k in range(WEEKS)][::-1], "d": [f"{x:%Y-%m-%d}" for x in D.index], "la": line(list(D.columns)), "c": out}
    if bench is not None:
        b = bench.reindex(D.index).ffill().bfill(); o["tx"] = [t10(b.iloc[-1] / b.iloc[-1 - n] - 1) for n in H]; o["lt"] = [int(round(v * 1000)) for v in b / b.iloc[0]]
        o["ix"] = [round(float(b.iloc[-1]), 2), round(float(b.iloc[-1] / b.iloc[-2] - 1) * 100, 2)]
    return o
