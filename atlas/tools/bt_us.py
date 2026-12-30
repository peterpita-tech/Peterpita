"""美股強勢股的回測，產生 src/winu.json。資料不進版本庫，重跑時自行準備：
    python atlas/tools/bt_us.py 股價.parquet usq.parquet 空單資料夾 名稱.json
股價：s、d、Open…Volume 的長表；usq：pipeline/us_fund.py 的季報；名稱：{代號: 公司名稱}，只放要收錄的公司；空單資料夾：FINRA 的 shrtYYYYMMDD 檔。
規則寫在 win_us.py，這裡只負責用當時看得到的資料重跑：季報是季底加 45 天（年報 90 天），空單是結算日加 12 天。
"""
import glob
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / "pipeline")]
import events as ev  # noqa: E402
import us_fund  # noqa: E402
import win_us as W  # noqa: E402

START, FEE = "2020-01-01", .0005


def load(px, q, si, nm):
    f = pd.read_parquet(px); f["s"] = f.s.astype(str); P = {s: g.drop(columns="s").set_index("d") for s, g in f.groupby("s", sort=False)}; I = P["SPY"].index; codes = [s for s in P if s != "SPY" and s in nm and len(P[s]) > 60]
    S = pd.concat([us_fund.short_read(open(p, "rb").read(), p) for p in sorted(glob.glob(si + "/*.csv"))]); S["a"] = S.d + pd.Timedelta(days=12)
    return P, I, codes, W.Core(P, codes, pd.read_parquet(q), S, I)


def main():
    P, I, codes, K = load(*sys.argv[1:4], nm := json.loads(Path(sys.argv[4]).read_text())); spy = P["SPY"].reindex(I); so, sc = spy.Open * spy["Adj Close"] / spy.Close, spy["Adj Close"]; O, a = K.O.to_numpy(), K.a.to_numpy(); col = {c: i for i, c in enumerate(K.C.columns)}; F, S0 = {}, {}
    days = [d for d in I if d >= pd.Timestamp(START)]
    for n, d in enumerate(days):
        x = K.feat(d); p, _ = W.parts(x); F[d] = (x, p) if d.day >= 16 and d.day < 27 else None; S0[d] = p.sum(axis=1).where(x.amt >= W.MIN)
        if n % 250 == 0: print(d.date(), len(x), int((S0[d] >= 80).sum()), flush=True)
    sel = [d for m in pd.period_range(START[:7], I[-1], freq="M") if (d := next((d for d in I if d >= pd.Timestamp(f"{m}-16")), None)) is not None]; sel = [d for d in sel if d in F]
    def pick(n, key=None, lo=W.MIN, drop=None):
        def f(d):
            x, p = F[d]; p = p.drop(columns=drop) if drop else p; y = x[x.amt >= lo].assign(s=p.sum(axis=1)); y = y[y[key].notna()] if key else y
            return list(y.sort_values([key or "s", "hi"], ascending=False).index[:n])
        return f
    WAY = {"總分前 10 檔": pick(10), "總分前 5 檔": pick(5), "獲利動能前 10 檔": pick(10, "up1"), "同池全部買": lambda d: list(F[d][0].index[F[d][0].amt >= W.MIN]), "總分前 3 檔": pick(3), "總分前 20 檔": pick(20), "總分前 10 檔，成交 1 億美元以上": pick(10, lo=1e8), "總分前 10 檔，不看籌碼": pick(10, drop=W.C3), "總分前 10 檔，不看基本面": pick(10, drop=W.F3)}
    def run(f):
        eq, w, R, win, tot = [1.0], {}, [], 0, 0
        for k, d in enumerate(sel):
            i = I.get_loc(d) + 1; j = I.get_loc(sel[k + 1]) + 1 if k + 1 < len(sel) else len(I) - 1
            if i >= len(I) or j <= i: break
            L = [c for c in f(d) if O[i, col[c]] > 0]; t = {c: 1 / len(L) for c in L}; cost = FEE * sum(abs(t.get(c, 0) - w.get(c, 0)) for c in {*t, *w}); g = {}
            for c in L: e = O[j, col[c]] if k + 1 < len(sel) and O[j, col[c]] > 0 else a[j, col[c]]; g[c] = e / O[i, col[c]]
            r = sum(g[c] * t[c] for c in L) * (1 - cost) if L else 1; win += sum(v > 1 for v in g.values()); tot += len(g); w = {c: g[c] * t[c] / max(sum(g[z] * t[z] for z in L), 1e-9) for c in L}; R.append(r - 1); eq.append(eq[-1] * r)
        return np.array(eq), np.array(R), win / tot
    Z = {k: run(f) for k, f in WAY.items()}; pool = Z["同池全部買"][1]; D = [f"{d:%Y-%m-%d}" for d in sel] + [f"{I[-1]:%Y-%m-%d}"]; n = len(pool); yr = (I[-1] - sel[0]).days / 365.25; ix = [1.0]
    for k in range(n): i = I.get_loc(sel[k]) + 1; j = I.get_loc(sel[k + 1]) + 1 if k + 1 < len(sel) else len(I) - 1; ix.append(ix[-1] * ((so.iloc[j] if k + 1 < len(sel) else sc.iloc[j]) / so.iloc[i]))
    cut = [0, *(next(i for i, d in enumerate(D) if d >= x) for x in ("2022-01", "2024-01", "2025-07")), n]; T = []
    def row(k, e, R, hit): x = R - pool; return [k, round((e[-1] - 1) * 100), round((e[-1] ** (1 / yr) - 1) * 100, 1), round((e / np.maximum.accumulate(e) - 1).min() * 100), round((R > 0).mean() * 100), None if hit is None else round(hit * 100), None if k == "同池全部買" else round(float(x.mean() / x.std(ddof=1) * np.sqrt(len(x))), 2), [round((e[cut[i + 1]] / e[cut[i]] - 1) * 100) for i in range(4)]]
    T = [row(k, *z) for k, z in Z.items()]; ix = np.array(ix); T.append(row("SPY（含股利）", ix, ix[1:] / ix[:-1] - 1, None)); [print(t) for t in T]
    pos = pd.DataFrame(S0).T.reindex(index=I) >= 80; ev.NET, ev.LIMIT, ev.JUMP = (1 - FEE) ** 2, 9, 9; E = ev.history(pos.reindex(columns=K.C.columns), None, K.O, K.a, so, sc, START); print("80 分", E); mp = pd.DataFrame(False, I, K.C.columns)
    for d in sel: mp.loc[d, WAY["總分前 10 檔"](d)] = True
    M = ev.history(mp, sel, K.O, K.a, so, sc, START); print("前 10", M)
    L = sel[-13:]; ml = []
    for k, d in enumerate(L):
        e = L[k + 1] if k + 1 < len(L) else I[-1]; p = F[d][1]; t = [[c, W.short(nm.get(c, c)), int(p.loc[c].sum()), round(float(K.a[c].loc[e] / K.a[c].loc[d] - 1), 3)] for c in WAY["總分前 10 檔"](d)]; ml.append([f"{d:%Y-%m-%d}", f"{e:%Y-%m-%d}", t, round(float(np.mean([v[3] for v in t])), 3), round(float(sc[e] / sc[d] - 1), 3)])
    sh = {c: [[int(F[d][1].loc[c][k].sum()) for k in (W.F3, W.T4, W.C3)] if c in F[d][1].index else None for d in L] for c in K.C.columns}
    f = HERE / "src/winu.json"; o = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}; r3 = lambda v: [round(float(x), 3) for x in v]
    o.update(ml=ml, hs=[f"{d:%Y-%m-%d}" for d in L], sh={c: v for c, v in sh.items() if any(v)}, ev={"d": E, "m": M}, bt={"d": D[:n + 1], "c": {k: r3(Z[k][0]) for k in list(WAY)[:4]}, "ix": r3(ix), "t": T}); f.write_text(json.dumps(o, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"); [print(m[0], m[3], m[4], [t[0] for t in m[2]]) for m in ml]


if __name__ == "__main__": main()
