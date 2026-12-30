"""台股強勢股儀表板（#/strategy/strong）的資料。每次組站時計算，全部用當天以前已公布的數字。

總分 100 ＝ 基本面 60 ＋ 技術面 20 ＋ 籌碼面 20，門檻是自訂的（判讀），寫在 src/win.json 的 how。
兩個版本：含市場預估（預設；查不到預估的公司，基本面打五折）與只用公開財報（回測用這一版）。
位階 ＝（股價 ÷ 今年預估 EPS − 過去 60 個月的平均）÷ 標準差。過去的市場預估沒有公開資料，用前一年與當年的實際 EPS 加權代替。
每月第一個 16 日以後的交易日收盤選出前 10 檔，選股名單與每月分數沿用網站上一版，只往後加。

輸入：共用股價、OUT_DIR 的 inst.parquet／mgn.json／rev_add.json（pipeline/inst.py）、pipeline/rev_tw.parquet、個股檔。
輸出：win.json（總表與族群）、win_i.json（個股頁小卡）、win_h.json（每月分數）、win_r.json（規則與回測，固定檔）、wd/ 個股走勢、wg/ 族群走勢。
"""
import json
import zlib
from pathlib import Path

import numpy as np
import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
PIPE = HERE.parent / "pipeline"
F3, T4, C3 = ["營收成長", "獲利成長", "預估上修"], ["站上季線", "站上年線", "均線多頭", "離高點"], ["外資買超", "投信買超", "券資比"]
FULL = [20, 20, 20, 5, 4, 4, 7, 8, 6, 6]
TOP = 10                                      # 每月名單檔數；2026 年 12 月以前是前 5 檔，舊名單照原樣保留
CAP = .5                                      # 沒有市場預估的公司，基本面最高 30 分
W0, GROW, WEND = .2, 1.15, 8                  # 歷史預估的代替：年初八成看前一年乘 1.15，八月以後全看當年
LV = ["便宜", "偏低", "合理", "偏高", "昂貴"]
sel = np.select
nn = lambda v: v is not None and v == v
r_ = lambda v, n=2: None if v is None or v != v or abs(v) == float("inf") else (int(round(float(v))) if n == 0 else round(float(v), n))


# ---------------------------------------------------------------- 市場預估
def ch(a, b):
    """a 相對 b 的變化；b 為負時用絕對值當分母"""
    return (a - b) / abs(b) if nn(a) and nn(b) and abs(b) >= .05 else np.nan


def dirn(a, b):
    if not (nn(a) and nn(b)): return ""
    if b > 0 and a > 0: return "獲利擴大" if a > b * 1.0005 else "獲利下修" if a < b * .9995 else "持平"
    if b <= 0 < a: return "由虧轉盈"
    if b > 0 >= a: return "由盈轉虧"
    return "虧損縮小" if a > b else "虧損擴大" if a < b else "持平"


def annual(v):
    """從每月的近四季 EPS 取出各年度實際值（隔年四月，年報已公布）"""
    e = pd.Series(v["e"], pd.period_range("2018-01", periods=len(v["e"]), freq="M"), dtype=float); A = {}
    for y in range(2017, e.index[-1].year):
        q = pd.Period(f"{y + 1}-04", "M"); x = e.get(q, np.nan); A[y] = x if x == x else e.get(q + 1, np.nan)
    return e, A


def estimates(J, Y, wait):
    """J：代號 → 個股檔。今年＝Y。wait：去年年報還沒公布（四月以前），這時才用去年的預估當基期。回傳成長、上修、動能方向"""
    o = {}
    for c, j in J.items():
        fy = {y: (a, b) for y, a, b in j.get("fy") or []}; act = lambda y: (fy.get(y) or (None, None))[0]; est = lambda y: (fy.get(y) or (None, None))[1]
        a0 = act(Y - 1); a0 = annual(j["v"])[1].get(Y - 1) if a0 is None and j.get("v") else a0; a0 = a0 if nn(a0) else est(Y - 1) if wait else None
        e1, e2 = est(Y) if est(Y) is not None else act(Y), est(Y + 1); z = lambda v: v or None; tr = {x[0]: [z(v) for v in x[1:]] for x in j.get("tr") or []}
        end = ((j.get("a") or {}).get("e") or [None])[-1]; late = bool(end) and int(end[:4]) + 1 == Y - 1   # 年初還沒公布去年年報時，Yahoo 的「今年」是去年
        p1, p2 = ("+1y", None) if late else ("0y", "+1y"); none = [None] * 3; y0, y1 = tr.get(p1, none), tr.get(p2, none); q0, q1 = tr.get("0y", none), tr.get("+1y", none)
        E = j.get("est") or {}; an = [x for x in E.get("eps") or [] if x[0] == p1]; na = an[0][4] if an and len(an[0]) > 4 else None
        e1 = y0[0] if e1 is None else e1; e2 = y1[0] if e2 is None else e2; m = lambda k: [v for v in (ch(q0[0], q0[k]), ch(q1[0], q1[k])) if v == v]; u30, u90 = m(1), m(2); b = y0[1] if y0[1] is not None else y0[2]
        rv = {x[0]: x for x in E.get("rev") or []}; last = ((j.get("a") or {}).get("rev") or [None])[-1]; g = lambda p, base: None if not p or p not in rv else rv[p][5] if rv[p][5] is not None else ch(rv[p][1] or None, base)
        r0, r1 = g(p1, (rv.get("0y") or [0, None])[1] or None if late else last), g(p2, (rv.get(p1) or [0, None])[1] or None)
        if p1 not in rv or not (rv[p1][1] or 0) > 0: r0 = r1 = None
        o[c] = dict(rg1=r0, rg2=r1, e1=e1, e2=e2, g1=ch(e1, a0), g2=ch(e2, e1), u30=np.mean(u30) if u30 else np.nan, u90=np.mean(u90) if u90 else np.nan, mo=ch(y0[0], b), md=dirn(y0[0], b), na=na, src=est(Y) is not None)
    d = pd.DataFrame(o).T
    for k in ("rg1", "rg2", "e1", "e2", "g1", "g2", "u30", "u90", "mo", "na"): d[k] = pd.to_numeric(d[k], errors="coerce")
    return d


# ---------------------------------------------------------------- 給分
def parts(x, est=None):
    o = pd.DataFrame(index=x.index)
    A = sel([x.yo > .5, x.yo > .2, x.yo > .1, x.yo > 0], [8, 7, 5, 3], 0) + sel([x.acc > .1, x.acc > 0], [7, 4], 0) + sel([x.hi12 >= .999, x.hi12 > .9], [5, 3], 0)
    B = sel([x.dq > .5, x.dq > .2, x.dq > 0], [20, 14, 7], 0); D = sel([x.up1 > .1, x.up1 > .03, x.up1 > 0], [20, 14, 7], 0); src = pd.Series(0, x.index)
    if est is not None:
        e = est.reindex(x.index); h = e.g1.notna() | e.g2.notna(); src = h.astype(int); g = lambda v: sel([v > .3, v > .15, v > .05], [10, 7, 3], 0); r = lambda v: sel([v > .2, v > .1, v > .05], [6, 4, 2], 0)
        A2 = sel([x.yo > .2, x.yo > 0], [4, 2], 0) + sel([x.acc > 0], [4], 0) + r(e.rg1) + r(e.rg2); B2 = g(e.g1) + g(e.g2)
        D2 = sel([e.u90 > .1, e.u90 > .03, e.u90 > 0], [12, 8, 4], 0) + sel([e.u30 > .05, e.u30 > .01, e.u30 > 0], [8, 5, 2], 0)
        A, B, D = np.where(h, A2, A * CAP), np.where(h, B2, B * CAP), np.where(h & (e.u90.notna() | e.u30.notna()), D2, D * CAP)
    o["營收成長"], o["獲利成長"], o["預估上修"] = A, B, D
    o["站上季線"], o["站上年線"], o["均線多頭"], o["離高點"] = (x.m60 > 0) * 5, (x.m240 > 0) * 4, (x.al >= 2) * 4, sel([x.hi > .95, x.hi > .9], [7, 4], 0)
    o["外資買超"], o["投信買超"], o["券資比"] = sel([x.fi > .05, x.fi > 0], [8, 5], 0), sel([x["it"] > .01, x["it"] > 0], [6, 4], 0), (x.sr > .05) * 6
    return o.astype(float), src


# ---------------------------------------------------------------- 位階
def band(v, fy, Y, wait):
    """回傳 (60 個月的本益比, 今年 EPS, 有沒有市場預估)。沒有預估時，用最近的變化推估今年。去年虧損的公司沒有實際值，也就沒有位階"""
    e, A = annual(v); f = {y: (b if b is not None else a) for y, a, b in fy or []}; t = e.dropna(); has = f.get(Y) is not None
    if wait and not nn(A.get(Y - 1)): A[Y - 1] = f[Y - 1] if f.get(Y - 1) is not None else np.nan
    if has: E = f[Y]
    elif not len(t) or e.iloc[-1] != e.iloc[-1]: E = np.nan
    else: d = e.iloc[-1] - e.iloc[-4] if len(e) > 4 and e.iloc[-4] == e.iloc[-4] else 0; E = float(np.clip(e.iloc[-1] + d, min(.6 * e.iloc[-1], 1.8 * e.iloc[-1]), max(.6 * e.iloc[-1], 1.8 * e.iloc[-1])))
    A[Y] = E; o = []
    for q in e.index:
        a, b = A.get(q.year, np.nan), A.get(q.year - 1, np.nan); w = min(1, W0 + (1 - W0) * (q.month - 1) / (WEND - 1)); o.append(w * a + (1 - w) * b * GROW if b == b else a)
    return pd.Series(v["p"], e.index, dtype=float) / pd.Series(o, e.index), E, has


# ---------------------------------------------------------------- 月營收
def revenue(OUT, y0, col=None):
    """回傳 (當月營收, 去年同月, 新抓到的產業別)。索引是可以用的日子（次月 10 日）"""
    f = pd.read_parquet(PIPE / "rev_tw.parquet"); f["code"] = f["code"].astype(str); f = f[f.ym >= y0 * 100]; p = OUT / "rev_add.json"; add = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"r": {}, "ind": {}}; last = f.ym.max()
    m = [[int(k), c, v, v / (1 + y / 100) if y is not None and y > -100 else None] for k, z in add["r"].items() if int(k) > last for c, (v, y) in z.items()]
    if m: f = pd.concat([f, pd.DataFrame(m, columns=["ym", "code", "rev", "ly"])], ignore_index=True)
    f["a"] = pd.to_datetime(f["ym"].astype(int).astype(str), format="%Y%m") + pd.DateOffset(months=1) + pd.Timedelta(days=9); a, b = (f.pivot_table(index="a", columns="code", values=k, aggfunc="last").astype("float64") for k in ("rev", "ly"))
    if col is not None: a, b = a.reindex(columns=col), b.reindex(columns=col)
    return a, b.where(b > 0), add["ind"]


# ---------------------------------------------------------------- 高息低波成長：每天列出目前符合的股票
def divlow(rows, P, OUT):
    """殖利率在成交前 500 大的配息股裡排前 40%、120 日波動在較低的一半、站上 200 日線、最近一個月營收年增為正"""
    R = {r["s"]: r for r in rows if r["k"] and len(r["c"]) == 4 and r["cap"] and r["s"] in P}; I = P["^TWII"]["Close"].dropna().index[-260:]; g = lambda k: pd.DataFrame({c: P[c][k] for c in R}).reindex(I)
    C, amt = g("Adj Close"), (g("Close").ffill(limit=5) * g("Volume")).rolling(20, min_periods=10).mean().iloc[-1]; a = C.ffill(limit=5); dy = pd.Series({c: r["dy"] for c, r in R.items()}, dtype=float); big = amt.rank(ascending=False) <= 500
    vol = a.pct_change(fill_method=None).rolling(120, min_periods=80).std().iloc[-1].rank(pct=True); up = a.iloc[-1] > a.rolling(200, min_periods=180).mean().iloc[-1]; REV, LY, _ = revenue(OUT, I[-1].year - 2); y = (REV.iloc[-1] / LY.iloc[-1] - 1).to_dict(); yo = pd.Series({c: y.get(r["c"], np.nan) for c, r in R.items()})
    ok = (dy.where((dy > 0) & big).rank(pct=True) > .6) & (vol < .5) & up & (yo > 0); L = sorted(ok[ok].index, key=lambda c: -dy[c])
    return {"id": "divlow", "name": "高息低波成長", "reb": "每季換股一次，各檔金額相同", "rules": ["過去一年現金殖利率，在成交金額前 500 大的配息股裡排前 40%", "過去 120 天的波動，在全市場較低的一半", "股價高於 200 日均線", "最近一個月營收比去年同月多"], "st": None, "sig": f"{I[-1]:%Y-%m-%d}", "ml": "殖利率", "d": [], "eq": None, "bm": None, "pk": [[R[c]["c"], f"{dy[c]:.1f}%"] for c in L], "wt": [], "wl": "", "nt": ""}


# ---------------------------------------------------------------- 主程式
def build(D, rows, files, X, PE, OUT, dump, site, fx_):
    """fx_：一元台幣換多少美元（全市場表的市值是百萬美元）"""
    seed = json.loads((HERE / "src/win.json").read_text(encoding="utf-8")); SEG = json.loads((HERE / "src/seg.json").read_text(encoding="utf-8")); warn = []
    def old(f):
        try: return requests.get(f"{site}/data/{f}", timeout=30).json()
        except Exception: return None  # noqa: BLE001  第一次發布，或網站暫時連不上
    P = X["tw"]; tx = P["^TWII"]["Close"].dropna(); R = {r["c"]: r for r in rows if r["k"] and len(r["c"]) == 4 and r["cap"] and r["s"] in P}; J = {c: files[r["s"]][1] for c, r in R.items()}
    I = tx.index[-560:]; T = I[-1]; Y = T.year; col = list(R); g = lambda k: pd.DataFrame({c: P[R[c]["s"]][k] for c in col}).reindex(I)
    C, raw, V = g("Adj Close"), g("Close"), g("Volume"); adj = C / raw; O, H, L = g("Open") * adj, g("High") * adj, g("Low") * adj; a = C.ffill(limit=5); rf = raw.ffill(limit=5)
    ma = {n: a.rolling(n, min_periods=int(n * .8)).mean() for n in (5, 20, 60, 120, 240)}; amt = (rf * V).rolling(20, min_periods=10).mean(); top = a.rolling(250, min_periods=120).max(); v20 = V.rolling(20, min_periods=10).mean()

    REV, LY, newind = revenue(OUT, Y - 3, col)
    yo = REV / LY - 1; r3 = REV.rolling(3).sum() / LY.rolling(3).sum() - 1; r12 = REV.rolling(12).sum() / LY.rolling(12).sum() - 1; h12 = REV / REV.rolling(12, min_periods=10).max(); G = 1 + (r3 - r12).clip(-.3, .5)

    # 每月的近四季 EPS：個股檔為主，缺的用官方本益比反推
    ix = pd.period_range("2018-01", pd.Period(T, "M"), freq="M"); E = pd.DataFrame({c: pd.Series(j["v"]["e"], pd.period_range("2018-01", periods=len(j["v"]["e"]), freq="M"), dtype=float) for c, j in J.items() if j.get("v")}).reindex(index=ix, columns=col)
    pt = PE.reindex(columns=col); pt = pt.where(pt > 0); pt.index = [pd.Period("2018-01", "M") + int(z) for z in pt.index]; mp = rf.groupby(rf.index.to_period("M")).last(); E = E.where(E.notna(), (mp.reindex(ix) / pt.reindex(ix)))

    # 法人與融資券
    q = pd.read_parquet(OUT / "inst.parquet") if (OUT / "inst.parquet").exists() else pd.DataFrame(columns=["d", "c", "fi", "it"]); q["d"] = pd.to_datetime(q["d"]); FI, IT = (q.pivot(index="d", columns="c", values=k).astype("float64").reindex(columns=col) for k in ("fi", "it")); FI, IT = FI[FI.index.isin(I)], IT[IT.index.isin(I)]
    MG = {pd.Timestamp(k): v for k, v in (json.loads((OUT / "mgn.json").read_text(encoding="utf-8")) if (OUT / "mgn.json").exists() else {}).items()}
    if len(FI) < 10: warn.append("法人資料不到 10 天，強勢股的籌碼分數偏低")

    def feat(d):
        k = I.get_loc(d); p = pd.Period(d, "M"); pm = p if p.month in (5, 8, 11) else p - 1; e = E.loc[pm]; e3 = E.loc[:pm].iloc[-4]; j = REV.index.searchsorted(d, side="right") - 1; jm = REV.index.searchsorted(d - pd.Timedelta(days=30), side="right") - 1
        en, ep = e * G.iloc[j], E.loc[:pm].iloc[-2] * G.iloc[jm]; w = FI.index[FI.index <= d][-10:]; it = IT.loc[w].fillna(0).where(FI.loc[w].notna())
        x = pd.DataFrame(dict(amt=amt.iloc[k], yo=yo.iloc[j], r3=r3.iloc[j], r12=r12.iloc[j], acc=r3.iloc[j] - r12.iloc[j], hi12=h12.iloc[j], e=e, dq=(e - e3) / e3.abs(), up1=(en - ep) / ep.abs(), m60=a.iloc[k] / ma[60].iloc[k] - 1, m240=a.iloc[k] / ma[240].iloc[k] - 1,
             al=(ma[5].iloc[k] > ma[20].iloc[k]).astype(float) + (ma[20].iloc[k] > ma[60].iloc[k]) + (ma[60].iloc[k] > ma[120].iloc[k]), hi=a.iloc[k] / top.iloc[k], r20=a.iloc[k] / a.iloc[k - 20] - 1, r60=a.iloc[k] / a.iloc[k - 60] - 1, fi=FI.loc[w].mean() / v20.iloc[k], it=it.mean() / v20.iloc[k]))
        g_ = [t for t in MG if t <= d and (d - t).days < 8]; z = MG[max(g_)] if g_ else {}; x["sr"] = [z[c][1] / z[c][0] if c in z and z[c][0] else np.nan for c in x.index]
        return x[rf.iloc[k].notna() & V.iloc[k].gt(0)]

    x = feat(T); wait = T.month < 4; ES = estimates(J, Y, wait); A, src = parts(x, ES); B, _ = parts(x); segc = {v[0] for s in SEG for d in s["D"] for t in d[2] for v in t[2]}
    keep = sorted(c for c in x.index if x.amt[c] >= 1e7 or c in segc or (src[c] and x.amt[c] >= 3e6))
    if len(keep) < 700: raise SystemExit(f"::error::強勢股只有 {len(keep)} 檔，不發布")
    IND = json.loads((HERE / "src/twind.json").read_text(encoding="utf-8")); IND.update({c: v for c, v in newind.items() if v}); ind = lambda c: (IND.get(c) or "").split("（")[0]

    days = I[-120:]; w20 = I[-20:]; fa, ia = (FI.reindex(w20) * rf.loc[w20]), (IT.reindex(w20).fillna(0).where(FI.reindex(w20).notna()) * rf.loc[w20]); w10 = FI.index[-10:]; K = "c n k px ch amt cap s s0 p p0 z z27 pe m sd e26 e27 g1 g2 mo md ms u90 yo r3 r12 r20 r60 hi m60 m240 fi it sr dy na src ind".split(); S = {k: [] for k in K}
    cents = lambda s: [None if v != v else int(round(v * 100)) for v in s]
    for c in keep:
        j, r = J[c], R[c]; last = rf[c].iloc[-1]; b = dict(z=np.nan, z2=np.nan, pe=np.nan, m=np.nan, sd=np.nan, e=np.nan, h=None); e2 = np.nan
        if j.get("v"):
            s, e, has = band(j["v"], j.get("fy"), Y, wait); q = s.iloc[-60:].where(s > 0); ok = q.notna().sum() >= 54 and e == e and e > 0; m, sd = q.mean(), q.std(); e2 = ES.e2.get(c, np.nan) if has else np.nan
            b = dict(z=(last / e - m) / sd if ok else np.nan, z2=(last / e2 - m) / sd if ok and e2 > 0 else np.nan, pe=last / e if e > 0 else np.nan, m=m, sd=sd, e=e, h=[r_(v, 1) if v == v and 0 < v < 999 else None for v in s.iloc[-60:]] if ok else None)
        mo, md, ms = (ES.mo[c], ES.md[c], 1) if c in ES.index and ES.mo[c] == ES.mo[c] else (x.up1[c], ("獲利擴大" if x.up1[c] > .0005 else "獲利下修" if x.up1[c] < -.0005 else "持平") if x.up1[c] == x.up1[c] else "", 0)
        es = lambda k, n: r_(ES[k].get(c, np.nan), n); f10 = lambda M_: r_((M_.reindex(w10)[c] * rf[c].reindex(w10)).sum() / 1e6, 0) if len(w10) else None
        v = dict(c=c, n=r["n"], k=r["k"], px=r_(last), ch=r_((C[c].iloc[-1] / C[c].iloc[-2] - 1) * 100), amt=r_(x.amt[c] / 1e8), cap=r_(r["cap"] / fx_ / 100, 0), s=r_(A.loc[c].sum(), 0), s0=r_(B.loc[c].sum(), 0), p=[r_(t, 1) for t in A.loc[c]], p0=[r_(t, 1) for t in B.loc[c]], z=r_(b["z"]), z27=r_(b["z2"]), pe=r_(b["pe"], 1), m=r_(b["m"], 1), sd=r_(b["sd"], 1), e26=r_(b["e"]), e27=r_(e2),
                 g1=es("g1", 3), g2=es("g2", 3), mo=r_(mo, 3), md=md, ms=ms, u90=es("u90", 3), **{k: r_(x[k][c], 3) for k in ("yo", "r3", "r12", "r20", "r60", "hi", "m60", "m240", "sr")}, fi=f10(FI), it=f10(IT), dy=r["dy"], na=es("na", 0), src=int(src[c]), ind=ind(c))
        for k in K: S[k].append(v[k])
        fx = raw[c].ffill().iloc[-1] / C[c].ffill().iloc[-1]; qt = j.get("qt") or {}; rv, ly = REV[c].iloc[-24:], LY[c].iloc[-24:]; cut = lambda M_: cents(M_[c].iloc[-120:] * fx)
        dump(D / "wd" / f"{c}.json", dict(o=cut(O), h=cut(H), l=cut(L), c=cut(C), v=[None if t != t else int(t / 1000) for t in V[c].iloc[-120:]], pe=b["h"], rv=[None if t != t else int(t / 1000) for t in rv], ry=[r_(t, 3) for t in rv / ly - 1],
             q=[[t[:7], r_(z)] for t, z in zip(qt.get("e") or [], qt.get("eps") or []) if z is not None], fy=[[y, r_(p), r_(e)] for y, p, e in j.get("fy") or [] if Y - 6 <= y <= Y + 2], f=[r_(t / 1e6, 1) for t in fa[c]], t=[r_(t / 1e6, 1) for t in ia[c]]))
    s = pd.DataFrame(S).set_index("c"); tw = round(float(tx.iloc[-1] / tx.iloc[-2] - 1) * 100, 2)

    # ---- 族群：供應鏈、細分、交易所產業
    GR = []; am = rf * V
    def grp(id_, n, kind, par, codes, desc=""):
        m = [c for c in dict.fromkeys(codes) if c in s.index]
        if len(m) < 3: return
        z = s.loc[m]; w = slice(-120, None); cl = C[m].iloc[w].ffill().bfill(); W = pd.Series({c: (z.cap[c] or 0) / z.px[c] for c in m}) * pd.Series({c: raw[c].ffill().iloc[-1] / C[c].ffill().iloc[-1] for c in m}); base = (cl.iloc[0] * W).sum()
        idx = lambda Q: ((Q[m].iloc[w].where(Q[m].iloc[w] > 0).fillna(cl) * W).sum(axis=1) / base * 1000).round(1).tolist(); kc = idx(C); num = lambda k: pd.to_numeric(z[k], errors="coerce"); c1 = r_(num("ch").mean())
        i = f"{zlib.crc32(id_.encode()):08x}"; dump(D / "wg" / f"{i}.json", [idx(O), idx(H), idx(L), kc, (am[m].iloc[w].sum(axis=1) / 1e8).round(2).tolist()])
        GR.append(dict(id=id_, i=i, n=n, kd=kind, par=par, d=desc, L=m, s=r_(z.s.mean(), 1), s0=r_(z.s0.mean(), 1), ch=c1, rel=r_(c1 - tw), z=r_(num("z").clip(-4, 6).mean()), r20=r_(kc[-1] / kc[-21] - 1, 3), mo=r_(num("mo")[z.ms == 1].clip(-1, 1).mean(), 3), g1=r_(num("g1").clip(-1, 2).median(), 3), g2=r_(num("g2").clip(-1, 2).median(), 3), yo=r_(num("yo").median(), 3), up=int((num("ch") > 0).sum()), dn=int((num("ch") < 0).sum()), fi=r_(num("fi").sum(), 0), it=r_(num("it").sum(), 0)))
    for g_ in SEG:
        grp(g_["id"], g_["n"], "c", g_["g"], [v[0] for d in g_["D"] for t in d[2] for v in t[2]])
        for st, _d, L_ in g_["D"]:
            for k, (n, ds, V_) in enumerate(L_): grp(f"{g_['id']}.{st}.{k}", n, "s", f"{g_['n']}　{st}", [v[0] for v in V_], ds)
    for t, m in s.groupby("ind", sort=False).groups.items():
        if t: grp("i." + t, t.replace("業", "") if len(t) > 3 else t, "i", "交易所產業分類", list(m))

    # ---- 大盤位階：證交所月報的本益比，最後一點依指數換算
    pj = json.loads((D / "pe.json").read_text(encoding="utf-8"))["tw"]["r"]; px = round(float(tx.iloc[-1]), 2); now = pj[-1][2] * px / pj[-1][1]; h = [z[2] for z in pj[-60:]]; m, sd = np.mean(h), np.std(h, ddof=1); al = x[x.amt >= 1e7]
    mk = dict(pe=[[z[0], z[2], z[1]] for z in pj[-60:]], now=r_(now), px=px, ch=tw, m=r_(m), sd=r_(sd), z=r_((now - m) / sd), up=int((s.ch > 0).sum()), dn=int((s.ch < 0).sum()), a60=r_((al.m60 > 0).mean(), 3), a240=r_((al.m240 > 0).mean(), 3), nh=int((al.hi > .999).sum()), n=len(al))

    # ---- 每月名單與每月分數：沿用網站上一版，新的選股日才加
    o1, o2 = old("win.json") or {}, old("win_h.json") or {}; ml = o1.get("ml") or seed["ml"]; hs, sh = (o2["hs"], o2["sh"]) if o2.get("hs") else (seed["hs"], seed["sh"])
    if ml[-1][0] < seed["ml"][-1][0]: ml = seed["ml"]
    day = lambda q: next((d for d in I if d >= pd.Timestamp(f"{q}-16")), None); q = pd.Period(ml[-1][0], "M") + 1; ret = lambda c, d1, d2: r_(a[c].loc[d2] / a[c].loc[d1] - 1, 3) if c in a.columns and d1 in a.index and a[c].loc[d1] == a[c].loc[d1] else None
    def settle(e, d2):   # 用目前的還原價重算這一期到 d2 的報酬
        d1 = pd.Timestamp(e[0]); t = [[c, n, v, ret(c, d1, d2)] for c, n, v, _ in e[2]]; z = [v[3] for v in t if v[3] is not None]
        return [e[0], f"{d2:%Y-%m-%d}", t, r_(np.mean(z), 3) if z else None, r_(tx.loc[d2] / tx.loc[d1] - 1, 3)] if d1 in tx.index else e
    ml = [list(e) for e in ml]
    while q <= pd.Period(T, "M"):
        d = day(q); q += 1
        if d is None: break
        xd = feat(d); pd_, _ = parts(xd); y = xd[xd.amt >= 2e7].assign(s=pd_.sum(axis=1)).sort_values(["s", "hi"], ascending=False).index[:TOP]; ml[-1] = settle(ml[-1], d); ml.append([f"{d:%Y-%m-%d}", "", [[c, R[c]["n"], int(pd_.loc[c].sum()), 0] for c in y], 0, 0])
        if f"{d:%Y-%m-%d}" not in hs:
            hs = [*hs, f"{d:%Y-%m-%d}"][-13:]; sh = {c: ([None] * (len(hs) - 1) + (sh.get(c) or []))[-(len(hs) - 1):] + [[int(pd_.loc[c][k].sum()) for k in (F3, T4, C3)] if c in pd_.index else None] for c in {*sh, *keep}}
    ml[-1] = settle(ml[-1], T); ml = ml[-13:]; hs_n = len(hs); sh = {c: v for c, v in sh.items() if c in s.index and len(v) == hs_n}

    od = s.assign(i=range(len(s))).sort_values("s", ascending=False, kind="stable"); rk = {c: i + 1 for i, c in enumerate(od.index)}; up = f"{T:%Y-%m-%d}"; spark = {c: cents((C[c].iloc[-20:] * raw[c].ffill().iloc[-1] / C[c].ffill().iloc[-1])) for c, *_ in ml[-1][2] if c in C.columns}
    dump(D / "win.json", dict(up=up, inst=f"{FI.index[-1]:%Y-%m-%d}" if len(FI) else None, days=[f"{d:%Y-%m-%d}" for d in days], rm=[f"{d - pd.Timedelta(days=20):%Y-%m}" for d in REV.index[-24:]], pm=[str(p) for p in pd.period_range(end=pd.Period(T, "M"), periods=60, freq="M")], full=FULL, s=S, g=GR, mk=mk, ml=ml, sp=spark))
    dump(D / "win_i.json", dict(up=up, n=len(s), l=LV, s={c: [int(s.s[c]), None if s.z[c] != s.z[c] else s.z[c], rk[c]] for c in s.index})); dump(D / "win_h.json", dict(hs=hs, sh=sh)); dump(D / "win_r.json", {k: seed[k] for k in ("bt", "how", "nt", "src")})
    part = {"inst": {"date": f"{FI.index[-1]:%Y-%m-%d}" if len(FI) else "", "n": len(FI)}, "mgn": {"date": f"{max(MG):%Y-%m-%d}" if MG else "", "n": len(MG)}, "win": {"date": up, "n": len(s)}}
    return part, warn, s


def keep_old(D, site):
    """計算失敗時沿用網站上的整份資料"""
    from concurrent.futures import ThreadPoolExecutor
    S = requests.Session()
    def get(f):
        r = S.get(f"{site}/data/{f}", timeout=30); r.raise_for_status(); p = D / f; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(r.content); return r
    w = get("win.json").json(); [get(f) for f in ("win_i.json", "win_h.json", "win_r.json")]
    with ThreadPoolExecutor(12) as x: list(x.map(get, [*(f"wd/{c}.json" for c in w["s"]["c"]), *(f"wg/{g['i']}.json" for g in w["g"])]))
    return {"win": {"date": w["up"], "n": len(w["s"]["c"])}, "inst": {"date": w.get("inst") or "", "n": 0}}
