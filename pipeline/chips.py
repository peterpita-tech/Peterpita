"""籌碼指標與趨勢階段，全部由收盤價與成交量推算。 python pipeline/chips.py tw|us → out/chips_tw.json

持有成本：近 60 日每天的成交量平均攤在當天的低點到高點，越久以前的權重越低（半衰期 20 日）。
現價以下是帳面獲利的籌碼，以上是虧損的籌碼；獲利比例是前者的占比。
"""
import math, sys, time

import numpy as np
import pandas as pd

import px
from common import dump, num

WIN, CHIP_WIN, HALF_LIFE, PTS, GRID = 20, 60, 20, 12, 40
FRAC = (np.arange(PTS) + .5) / PTS


def gini(x):
    x = np.sort(x); n, s = len(x), x.sum()
    return float((2 * np.arange(1, n + 1) - n - 1).dot(x) / (n * s)) if n and s > 0 else None


def trend(c):
    """股價對月線、月線方向、股價對季線、月線對季線、季線方向，五項全部為正轉多方、全部為負轉空方，其餘沿用前一天。回傳 (1/0/None, 第幾天)"""
    if len(c) < 62: return None, None
    k = np.cumsum(np.r_[0.0, c]); a = np.full(len(c), np.nan); b = a.copy(); a[19:] = (k[20:] - k[:-20]) / 20; b[59:] = (k[60:] - k[:-60]) / 60
    a0, b0 = np.r_[np.nan, a[:-1]], np.r_[np.nan, b[:-1]]; v = np.stack([c / a, a / a0, c / b, a / b, b / b0]) - 1
    with np.errstate(invalid="ignore"): up, dn = (v > 1e-9).all(0), (v < -1e-9).all(0)
    s = pd.Series(np.where(up, 1.0, np.where(dn, 0.0, np.nan))).ffill().to_numpy()
    if s[-1] != s[-1]: return None, None
    j = np.flatnonzero(s != s[-1]); f = np.flatnonzero(s == s[-1]); return int(s[-1]), int(len(s) - (j[-1] + 1 if len(j) else f[0]))


def one(f):
    """f：近一年的日線（還原股利）"""
    if len(f) < WIN + 5: return None
    o, h, l, c, v = (f[k].to_numpy() for k in ("Open", "High", "Low", "Close", "Volume")); v = np.nan_to_num(v); x = c[-1]
    ma, sd = c[-WIN:].mean(), c[-WIN:].std(ddof=1)
    n = min(len(c), CHIP_WIN); w = np.repeat(v[-n:] * .5 ** (np.arange(n)[::-1] / HALF_LIFE) / PTS, PTS); p = (l[-n:, None] + (h - l)[-n:, None] * FRAC).ravel(); tot = w.sum()
    if not tot > 0: return None
    g = p <= x; ww, wt = w[g].sum(), w[~g].sum(); cw, ct = (float((p[g] * w[g]).sum() / ww) if ww > 0 else None), (float((p[~g] * w[~g]).sum() / wt) if wt > 0 else None)
    rng = (h - l)[-WIN:]; clv = np.clip(np.where(rng > 0, (c[-WIN:] - l[-WIN:]) / np.where(rng > 0, rng, 1), .5), 0, 1); va = v[-WIN:-1].mean()
    r = {"close": num(x, 4), "chg": num((x / c[-2] - 1) * 100), "costW": num(cw), "costTR": num(ct), "biasMA": num((x / ma - 1) * 100), "biasW": num((x / cw - 1) * 100) if cw else None,
         "win": num(ww / tot * 100, 1), "z": num((x - ma) / sd, 4) if sd > 0 else 0.0, "conc": num(gini(c[-WIN:] * v[-WIN:] * clv), 4), "volR": num(v[-1] / va) if va > 0 else None}
    lo, hi = float(l[-n:].min()), float(h[-n:].max()); s = (hi - lo) / GRID   # 籌碼在各價位的占比，現價落在格線上
    if s > 0:
        a, b = math.floor((lo - x) / s), math.ceil((hi - x) / s); q = np.sort(p); k = np.r_[0.0, np.cumsum(w[np.argsort(p)])] / tot * 100
        d = np.diff(k[np.searchsorted(q, x + np.arange(a, b + 1) * s * (1 + 1e-12), side="right")]); r["dist"] = [num(x + a * s, 4), num(s, 6), [num(y) for y in d]]
    return r


def score(rows):
    """強勢分數：Z 30%、月線乖離 20%、獲利者成本乖離 20%、集中度 20% 的同市場百分位，加上獲利比例 10%"""
    d = pd.DataFrame(rows); p = lambda k: d[k].astype(float).rank(pct=True).fillna(0)  # noqa: E731
    for r, x in zip(rows, 100 * (.3 * p("z") + .2 * p("biasMA") + .2 * p("biasW") + .2 * p("conc") + .1 * d["win"].astype(float).fillna(0) / 100)): r["score"] = num(x, 1); r.pop("biasW")


def main(mk):
    t0 = time.time(); S = px.load(mk); last = max(f.index[-1] for f in S.values()); R = {}
    for s, f in S.items():
        if s.startswith("^") or f.index[-1] < last - pd.offsets.BDay(3): continue
        f = f.iloc[-260:]; k = (f["Adj Close"] / f["Close"]).to_numpy(); a = pd.DataFrame({x: f[x].to_numpy() * k for x in ("Open", "High", "Low", "Close")} | {"Volume": f["Volume"].to_numpy()}).dropna(subset=["Open", "High", "Low", "Close"])
        r = one(a)
        if not r: continue
        c = f["Close"].to_numpy(); r["tr"], r["trD"] = trend(c); r["hi"], r["lo"] = num(np.nanmax(f["High"].to_numpy()[-252:]), 4), num(np.nanmin(f["Low"].to_numpy()[-252:]), 4)
        r["raw"], r["rch"], r["d"] = num(c[-1], 4), num((c[-1] / c[-2] - 1) * 100), str(f.index[-1])[:10]; R[s] = r
    if len(R) < {"tw": 1800, "us": 2000}[mk]: raise SystemExit(f"::error::{mk} 只算出 {len(R)} 檔")
    stock = [r for s, r in R.items() if not (mk == "tw" and s.startswith("00"))]; score(stock); [r.pop("biasW", None) for r in R.values()]
    dump(f"chips_{mk}.json", {"date": str(last)[:10], "r": R}); print(f"[chips] {mk} {last:%Y-%m-%d} {len(R)} 檔 {time.time() - t0:.1f} 秒", flush=True)


if __name__ == "__main__": main(sys.argv[1])
