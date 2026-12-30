"""相對估值的歷史統計（台股），寫到 src/rv.json。美股的歷史每股盈餘是用後來的年報內插，拿來測會偷看未來，所以不測。
用法：python atlas/tools/bt_rv.py 個股檔資料夾（每檔是網站 data/s/ 的 json）"""
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(HERE)); import rv  # noqa: E402
warnings.filterwarnings("ignore"); H = 12
F = {p.name[:-5]: json.loads(p.read_text(encoding="utf-8")) for p in Path(sys.argv[1]).glob("*.TW*.json")}; F = {s: d for s, d in F.items() if d and d.get("v")}
N = max(d["v"]["m"] + len(d["v"]["p"]) for d in F.values()); S = list(F); fr = lambda k: np.column_stack([np.array([np.nan] * F[s]["v"]["m"] + [np.nan if x is None else x for x in F[s]["v"].get(k) or [None] * len(F[s]["v"]["p"])] + [np.nan] * (N - F[s]["v"]["m"] - len(F[s]["v"]["p"])), float) for s in S])
P, E = fr("p"), fr("e"); I0 = json.loads((HERE / "src/industry.json").read_text(encoding="utf-8")); ind = pd.Series([F[s].get("ind") or (I0["n"][I0["s"][s]] if s in I0["s"] else s) for s in S]); T = N - 1 - H   # 最後一個月還沒走完，不用
med = lambda x: pd.Series(x).groupby(ind).transform("median").to_numpy(); R = []
for t in range(rv.NEED - 1, T):
    a, b = max(0, t - rv.W + 1), t + 1; r, ok, _ = rv.clean(P[a:b], E[a:b]); L = np.log(r); n = np.isfinite(L).sum(0); I = pd.DataFrame(L.T).groupby(ind); c = I.transform("count").T.to_numpy(); pr = np.where(c >= 8, L - I.transform("median").T.to_numpy(), np.nan)
    pc = lambda X: np.where(np.isfinite(X[-1]), ((X < X[-1]).sum(0) + (X == X[-1]).sum(0) / 2) / np.isfinite(X).sum(0) * 100, np.nan); zs, zp = pc(L), pc(pr); y = np.log(P[t + H] / P[t]); x = y - med(y); list_ = (P[a:b] > 0).sum(0)
    e1 = E[t + H]; k = np.isfinite(zs) & np.isfinite(zp) & (n >= rv.NEED) & (np.isfinite(pr).sum(0) >= rv.NEED) & np.isfinite(x)
    R.append(pd.DataFrame({"t": t, "s": np.arange(len(S)), "zs": zs, "zp": zp, "x": x, "dn": ~(e1 >= E[t]), "ls": ~(e1 > 0), "bad": list_ - ok.sum(0) >= 3})[k])
A = pd.concat(R); lo, hi = A.zs <= 20, A.zs >= 80; pl, ph = A.zp <= 20, A.zp >= 80
Q = [("all", "全部", A.x == A.x), ("sl", "比自己歷史便宜", lo), ("sh", "比自己歷史貴", hi), ("pl", "比同業便宜的程度少見", pl), ("ph", "比同業貴的程度少見", ph), ("po", "只有和同業比便宜", pl & ~lo), ("both", "兩種都便宜", pl & lo), ("bad", "五年內曾虧損", A.bad), ("ok", "五年內沒虧損", ~A.bad)]
ym = lambda k: f"{2018 + k // 12}/{k % 12 + 1:02d}"; out = {"a": ym(int(A.t.min())), "b": ym(int(A.t.max())), "n": len(S), "r": []}
for k, n, m in Q:
    z = A[m]; mo = z.groupby("t").x.apply(lambda v: (v > 0).mean()); out["r"].append([k, n, len(z), int(z.s.nunique()), round((z.x > 0).mean() * 100), round(z.dn.mean() * 100), round(z.ls.mean() * 100)]); print(out["r"][-1], "各月贏過同業的比率，前半", round(mo[mo.index < mo.index.min() + len(mo) // 2].mean() * 100), "後半", round(mo[mo.index >= mo.index.min() + len(mo) // 2].mean() * 100))
(HERE / "src/rv.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"); print(out["a"], out["b"], out["n"])
