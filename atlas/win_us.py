"""美股強勢股儀表板（#/strategy/strong-us）。架構和 win.py 相同，資料換成美股有的。

總分 100 ＝ 基本面 60 ＋ 技術面 20 ＋ 籌碼面 20。配分照台股，2026-12-30 先訂好才跑回測，沒有為了回測結果調整。
和台股不同的地方：
- 沒有月營收，用每季營收（SEC 財報，抓不到的用 Yahoo Finance）。加速 ＝ 這一季年增率減上一季年增率。
- 沒有每天的法人買賣超，籌碼改成空單變化 5 分、回補天數 5 分、量能 10 分。空單是 FINRA 每月公布兩次的餘額。
- 位階用未來 12 個月的預估 EPS，會計年度不同的公司才比得起來。過去的預估沒有公開資料，用後來 12 個月實際賺到的代替。

輸入：共用股價、OUT_DIR 的 usq.parquet、short.parquet（pipeline/us_fund.py）、個股檔。Core 同時給回測用（tools/bt_us.py）。
輸出：winu.json、winu_i.json、winu_h.json、winu_r.json（規則與回測，固定檔 src/winu.json）、uwd/ 個股走勢、uwg/ 族群走勢。
"""
import json
import re
import zlib
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from win import CAP, LV, dirn, nn, r_, sel

HERE = Path(__file__).resolve().parent
FUL = [20, 20, 20, 5, 4, 4, 7, 5, 5, 10]
F3, T4, C3 = ["營收成長", "獲利成長", "預估上修"], ["站上季線", "站上年線", "均線多頭", "離高點"], ["空單減少", "回補天數", "量能"]
short = lambda n: re.sub(r"(,? (Inc|Incorporated|Corp|Corporation|Company|Co|Ltd|Limited|plc|PLC|N\.?V|S\.?A|SE|AG|L\.?P|LLC|Holdings?|Group|& Co)\.?)+$", "", n or "") or n   # 公司名稱去掉 Inc. 之類的字尾，表格才放得下
company = lambda j: bool(j.get("ind")) or any(v is not None for v in (j.get("qt") or {}).get("rev") or [])   # 封閉型基金與信託沒有產業也沒有營收，不收
TOP, MIN = 10, 2e7                            # 每月名單檔數；名單只收近 20 日平均成交 2,000 萬美元以上


# ---------------------------------------------------------------- 每季財報與空單
def quarters(q):
    """每檔每季算好年增率、加速與近四季淨利，按可用日期排好"""
    q = q.sort_values(["s", "i"]).drop_duplicates(["s", "i"], keep="last").copy(); g = q.groupby("s", sort=False); lag = lambda c, n: g[c].shift(n).where(q.i - g.i.shift(n) == n); d = lambda a, b: ((a - b) / b.abs()).where(b.abs() > 0)
    q["yo"] = (q.rev / lag("rev", 4) - 1).where(lag("rev", 4) > 0); q["yp"] = g.yo.shift(1).where(q.i - g.i.shift(1) == 1); q["acc"] = q.yo - q.yp; q["hi4"] = q.rev / pd.concat([q.rev, *(lag("rev", k) for k in (1, 2, 3))], axis=1).max(axis=1, skipna=False)
    q["nt"] = q.ni + lag("ni", 1) + lag("ni", 2) + lag("ni", 3); g = q.groupby("s", sort=False); one = q.i - g.i.shift(1) == 1; np_ = g.nt.shift(1).where(one); q["dq"] = d(q.nt, np_)
    q["en"] = q.nt * (1 + q.acc.clip(-.3, .5)); q["up1"] = d(q.en, q.groupby("s", sort=False).en.shift(1).where(one)); q["avail"] = q.groupby("s").avail.cummax()
    return q.sort_values("avail", kind="stable")


class Core:
    """P：代號 → 日線。q：每季財報。si：空單（s、d 結算日、sh 股數、chg 變動比率、dtc 回補天數、a 可以使用的日期）"""
    def __init__(s, P, codes, q, si, I):
        g = lambda k: pd.DataFrame({c: P[c][k] for c in codes}).reindex(I).astype("float64"); s.I = I
        s.C, s.raw, s.V = g("Adj Close"), g("Close"), g("Volume"); k = s.C / s.raw; s.O, s.H, s.L = g("Open") * k, g("High") * k, g("Low") * k; s.a, s.rf = s.C.ffill(limit=5), s.raw.ffill(limit=5)
        s.ma = {n: s.a.rolling(n, min_periods=int(n * .8)).mean() for n in (5, 20, 60, 120, 240)}; s.amt = (s.rf * s.V).rolling(20, min_periods=10).mean(); s.top = s.a.rolling(250, min_periods=120).max()
        r = s.a.diff(); up, dn = (s.V.where(m, 0).rolling(50, min_periods=40).sum() for m in (r > 0, r < 0)); s.uv = up / (up + dn); s.q = quarters(q[q.s.isin(codes)])
        si = si.assign(s=si.s.map({c.replace("-", ""): c for c in codes})); s.si = si[si.s.notna()].sort_values(["a", "d"])   # FINRA 的代號沒有分隔符號，BRK-B 寫成 BRKB

    def feat(s, d):
        k = s.I.get_loc(d); a = s.a.iloc[k]; q = s.q[s.q.avail <= d].groupby("s").last(); q = q[(d - q.end).dt.days <= 230].reindex(s.C.columns); z = s.si[s.si.a <= d].groupby("s").last(); z = z[(d - z.d).dt.days <= 50].reindex(s.C.columns); m = {n: v.iloc[k] for n, v in s.ma.items()}
        x = pd.DataFrame(dict(amt=s.amt.iloc[k], yo=q.yo, yp=q.yp, acc=q.acc, hi4=q.hi4, dq=q.dq, up1=q.up1, m60=a / m[60] - 1, m240=a / m[240] - 1, al=(m[5] > m[20]).astype(float) + (m[20] > m[60]) + (m[60] > m[120]), hi=a / s.top.iloc[k], r20=a / s.a.iloc[k - 20] - 1, r60=a / s.a.iloc[k - 60] - 1, chg=z.chg, dtc=z.dtc, sh=z.sh, uv=s.uv.iloc[k]))
        return x[s.rf.iloc[k].notna() & s.V.iloc[k].gt(0)]


# ---------------------------------------------------------------- 給分
def parts(x, est=None):
    o = pd.DataFrame(index=x.index); g3 = lambda v, a, b, p: sel([v > a, v > b, v > 0], p, 0)
    A = sel([x.yo > .5, x.yo > .2, x.yo > .1, x.yo > 0], [8, 7, 5, 3], 0) + sel([x.acc > .1, x.acc > 0], [7, 4], 0) + sel([x.hi4 >= .999, x.hi4 > .9], [5, 3], 0); B, D = g3(x.dq, .5, .2, [20, 14, 7]), g3(x.up1, .1, .03, [20, 14, 7]); src = pd.Series(0, x.index)
    if est is not None:
        e = est.reindex(x.index); h = e.g1.notna() | e.g2.notna(); src = h.astype(int); g = lambda v: sel([v > .3, v > .15, v > .05], [10, 7, 3], 0); r = lambda v: sel([v > .2, v > .1, v > .05], [6, 4, 2], 0)
        A2 = sel([x.yo > .2, x.yo > 0], [4, 2], 0) + sel([x.acc > 0], [4], 0) + r(e.rg1) + r(e.rg2); D2 = g3(e.u90, .1, .03, [12, 8, 4]) + g3(e.u30, .05, .01, [8, 5, 2])
        A, B, D = np.where(h, A2, A * CAP), np.where(h, g(e.g1) + g(e.g2), B * CAP), np.where(h & (e.u90.notna() | e.u30.notna()), D2, D * CAP)
    o["營收成長"], o["獲利成長"], o["預估上修"] = A, B, D
    o["站上季線"], o["站上年線"], o["均線多頭"], o["離高點"] = (x.m60 > 0) * 5, (x.m240 > 0) * 4, (x.al >= 2) * 4, sel([x.hi > .95, x.hi > .9], [7, 4], 0)
    o["空單減少"], o["回補天數"], o["量能"] = sel([x.chg <= -.05, x.chg < 0], [5, 3], 0), sel([x.dtc < 3, x.dtc < 5], [5, 3], 0), sel([x.uv > .55, x.uv > .5], [10, 6], 0)
    return o.astype(float), src


# ---------------------------------------------------------------- 市場預估與位階
def estimates(J):
    """今年＝還沒公布的這個會計年度，明年＝再下一個年度"""
    o = {}; ch = lambda a, b: (a - b) / abs(b) if nn(a) and nn(b) and abs(b) >= .05 else np.nan; z = lambda v: v or None
    for c, j in J.items():
        fy = {y: (a, b) for y, a, b in j.get("fy") or []}; act = [y for y, (a, _) in fy.items() if a is not None]; y1 = min((y for y, (a, b) in fy.items() if a is None and b is not None and (not act or y > max(act))), default=None)
        a0, e1, e2 = (fy.get(y1 - 1) or (None,))[0] if y1 else None, fy[y1][1] if y1 else None, (fy.get(y1 + 1) or (None, None))[1] if y1 else None
        tr = {x[0]: [z(v) for v in x[1:]] for x in j.get("tr") or []}; q0, q1 = tr.get("0y", [None] * 3), tr.get("+1y", [None] * 3); m = lambda k: [v for v in (ch(q0[0], q0[k]), ch(q1[0], q1[k])) if v == v]; u30, u90 = m(1), m(2); E = j.get("est") or {}; rv = {x[0]: x for x in E.get("rev") or []}; na = next((x[4] for x in E.get("eps") or [] if x[0] == "0y" and len(x) > 4), None)
        g = lambda p: rv[p][5] if p in rv and (rv["0y"][1] if "0y" in rv else 0) else None; b = q0[1] if q0[1] is not None else q0[2]
        o[c] = dict(rg1=g("0y"), rg2=g("+1y"), e1=e1, g1=ch(e1, a0), g2=ch(e2, e1), u30=np.mean(u30) if u30 else np.nan, u90=np.mean(u90) if u90 else np.nan, mo=ch(q0[0], b), md=dirn(q0[0], b), na=na, src=e1 is not None)
    d = pd.DataFrame(o).T
    for k in ("rg1", "rg2", "e1", "g1", "g2", "u30", "u90", "mo", "na"): d[k] = pd.to_numeric(d[k], errors="coerce")
    return d


def band(v):
    """回傳 (最近 60 個月的本益比, 未來 12 個月 EPS)。過去每個月的分母是接下來 12 個月實際賺到的，最近一年用現在的預估內插"""
    e, n = pd.Series(v["e"], dtype=float), v.get("n"); p = pd.Series(v["p"], dtype=float)
    if n is None or len(e) < 48 or e.iloc[-1] != e.iloc[-1]: return None, None
    f = pd.concat([e, pd.Series(np.linspace(e.iloc[-1], n, 13)[1:])], ignore_index=True).shift(-12).iloc[:len(e)]; h = (p / f).where(f > 0); h = h.where(h < 300).iloc[-60:]
    return h, n


# ---------------------------------------------------------------- 主程式
def build(D, rows, files, X, OUT, dump, site):
    seed = json.loads((HERE / "src/winu.json").read_text(encoding="utf-8")); NM = json.loads((HERE / "src/segu.json").read_text(encoding="utf-8")); CH = json.loads((HERE / "src/ind_us.json").read_text(encoding="utf-8")); warn = []
    def old(f):
        try: return requests.get(f"{site}/data/{f}", timeout=30).json()
        except Exception: return None  # noqa: BLE001  第一次發布，或網站暫時連不上
    P = X["us"]; spy = P["SPY"]; R = {r["s"]: r for r in rows if not r["k"] and r["cap"] and r["s"] != "SPY" and r["s"] in P and r["s"] in files and company(files[r["s"]][1])}; J = {c: files[c][1] for c in R}; I = spy["Close"].dropna().index[-560:]; T = I[-1]
    q = pd.read_parquet(OUT / "usq.parquet"); si = pd.read_parquet(OUT / "short.parquet"); K_ = Core(P, list(R), fresh(q, J, T), si, I); C, raw, V, a, rf = K_.C, K_.raw, K_.V, K_.a, K_.rf
    x = K_.feat(T); ES = estimates(J); A, src = parts(x, ES); B, _ = parts(x); keep = sorted(x.index[x.amt.notna()]); IND = lambda c: NM["i"].get(J[c].get("ind"), J[c].get("ind") or "")
    if len(keep) < 1500: raise SystemExit(f"美股強勢股只有 {len(keep)} 檔")
    days = I[-120:]; S = {k: [] for k in "c n k px ch amt cap s s0 p p0 z z27 pe m sd e26 e27 g1 g2 mo md ms u90 yo r3 r12 r20 r60 hi m60 m240 fi it sr dy na src ind".split()}; cents = lambda s: [None if v != v else int(round(v * 100)) for v in s]; SI = {c: z.tail(12) for c, z in K_.si.groupby("s")}; QT = {c: z.tail(12) for c, z in K_.q.sort_values("i").groupby("s")}; es = lambda c, k, n: r_(ES[k].get(c, np.nan), n)
    for c in keep:
        j, r = J[c], R[c]; last = rf[c].iloc[-1]; b = dict.fromkeys(("z", "pe", "m", "sd", "e"), np.nan); h = None
        if j.get("v"):
            h, e = band(j["v"])
            if h is not None:
                h.iloc[-1] = last / e if e > 0 else np.nan; b.update(e=e, pe=last / e if e > 0 else np.nan)
                if h.notna().sum() >= 48 and e > 0: b.update(m=h.mean(), sd=h.std()); b["z"] = (b["pe"] - b["m"]) / b["sd"]
                else: h = None
        mo, md, ms = (ES.mo[c], ES.md[c], 1) if c in ES.index and ES.mo[c] == ES.mo[c] else (x.up1[c], ("獲利擴大" if x.up1[c] > .0005 else "獲利下修" if x.up1[c] < -.0005 else "持平") if x.up1[c] == x.up1[c] else "", 0)
        v = dict(c=c, n=short(r["n"]), k=0, px=r_(last), ch=r_((C[c].iloc[-1] / C[c].iloc[-2] - 1) * 100), amt=r_(x.amt[c] / 1e8), cap=r_(r["cap"] / 100, 0), s=r_(A.loc[c].sum(), 0), s0=r_(B.loc[c].sum(), 0), p=[r_(t, 1) for t in A.loc[c]], p0=[r_(t, 1) for t in B.loc[c]], z=r_(b["z"]), z27=None, pe=r_(b["pe"], 1), m=r_(b["m"], 1), sd=r_(b["sd"], 1), e26=r_(b["e"]), e27=None,
                 g1=es(c, "g1", 3), g2=es(c, "g2", 3), mo=r_(mo, 3), md=md, ms=ms, u90=es(c, "u90", 3), yo=r_(x.yo[c], 3), r3=r_(x.yo[c], 3), r12=r_(x.yp[c], 3), **{k: r_(x[k][c], 3) for k in ("r20", "r60", "hi", "m60", "m240")}, fi=r_(x.chg[c], 3), it=r_(x.dtc[c], 1), sr=r_(x.uv[c], 3), dy=r["dy"], na=es(c, "na", 0), src=int(src[c]), ind=IND(c))
        for k in S: S[k].append(v[k])
        fx = raw[c].ffill().iloc[-1] / C[c].ffill().iloc[-1]; qt = j.get("qt") or {}; cut = lambda M_: cents(M_[c].iloc[-120:] * fx); w, u = QT.get(c), SI.get(c)
        dump(D / "uwd" / f"{c}.json", dict(o=cut(K_.O), h=cut(K_.H), l=cut(K_.L), c=cut(C), v=[None if t != t else int(t / 1000) for t in V[c].iloc[-120:]], pe=None if h is None else [None] * (60 - len(h)) + [r_(t, 1) for t in h], rm=[] if w is None else [f"{t:%Y-%m}" for t in w.end], rv=[] if w is None else [r_(t / 1e6, 0) for t in w.rev], ry=[] if w is None else [r_(t, 3) for t in w.yo],
             q=[[t[:7], r_(z)] for t, z in zip(qt.get("e") or [], qt.get("eps") or []) if z is not None], fy=[[y, r_(p), r_(e)] for y, p, e in j.get("fy") or [] if T.year - 6 <= y <= T.year + 2], si=[] if u is None else [[f"{t:%Y-%m-%d}", r_(n / 1e6, 2), r_(dd, 1)] for t, n, dd in zip(u.d, u.sh, u.dtc)]))
    s = pd.DataFrame(S).set_index("c"); mc = r_((spy["Adj Close"].loc[T] / spy["Adj Close"].loc[I[-2]] - 1) * 100)

    # ---- 族群：26 條供應鏈、各條的上中下游、產業分類
    GR = []; am = rf * V
    def grp(id_, n, kind, par, codes, desc=""):
        m = [c for c in dict.fromkeys(codes) if c in s.index]
        if len(m) < 3: return
        z = s.loc[m]; w = slice(-120, None); cl = C[m].iloc[w].ffill().bfill(); W = pd.Series({c: (z.cap[c] or 0) / z.px[c] for c in m}) * pd.Series({c: raw[c].ffill().iloc[-1] / C[c].ffill().iloc[-1] for c in m}); base = (cl.iloc[0] * W).sum(); num = lambda k: pd.to_numeric(z[k], errors="coerce"); c1 = r_(num("ch").mean())
        idx = lambda Q: ((Q[m].iloc[w].where(Q[m].iloc[w] > 0).fillna(cl) * W).sum(axis=1) / base * 1000).round(1).tolist(); kc = idx(C); i = f"{zlib.crc32(id_.encode()):08x}"; dump(D / "uwg" / f"{i}.json", [idx(K_.O), idx(K_.H), idx(K_.L), kc, (am[m].iloc[w].sum(axis=1) / 1e8).round(2).tolist()])
        GR.append(dict(id=id_, i=i, n=n, kd=kind, par=par, d=desc, L=m, s=r_(z.s.mean(), 1), s0=r_(z.s0.mean(), 1), ch=c1, rel=r_(c1 - mc), z=r_(num("z").clip(-4, 6).mean()), r20=r_(kc[-1] / kc[-21] - 1, 3), mo=r_(num("mo")[z.ms == 1].clip(-1, 1).mean(), 3), g1=r_(num("g1").clip(-1, 2).median(), 3), g2=r_(num("g2").clip(-1, 2).median(), 3), yo=r_(num("yo").clip(-1, 3).median(), 3), up=int((num("ch") > 0).sum()), dn=int((num("ch") < 0).sum()), fi=r_(num("fi").median(), 3), it=r_(num("it").median(), 1)))
    for k, st in CH.items():
        n, g_ = NM["c"][k]; grp(k, n, "c", g_, [c for _, L in st for c in L])
        for t, L in st: grp(f"{k}.{t}", f"{n}{t}" if t in ("上游", "中游", "下游") else t, "s", n, L)
    for t, m in s.groupby("ind", sort=False).groups.items():
        if t: grp("i." + t, t, "i", "產業分類", list(m))

    # ---- 大盤位階：S&P 500 指數除以近四季每股盈餘（Shiller），最近幾個月盈餘還沒公布時沿用最後一次
    pj = json.loads((D / "pe.json").read_text(encoding="utf-8"))["us"]; z = pd.DataFrame(pj["r"], columns=["m", "p", "e"]); had = z.m[z.e.notna()].iloc[-1]; z["e"] = z.e.astype(float).ffill(); z["pe"] = z.p / z.e; now = pj["now"][1] / z.e.iloc[-1]; h = z.pe.iloc[-60:]; m, sd = h.mean(), h.std(); al = x[x.amt >= 1e7]
    mk = dict(pe=[[t, r_(b), r_(p, 1)] for t, p, b in zip(z.m.iloc[-60:], z.p.iloc[-60:], h)], now=r_(now), px=pj["now"][1], ch=mc, m=r_(m), sd=r_(sd), z=r_((now - m) / sd), up=int((s.ch > 0).sum()), dn=int((s.ch < 0).sum()), a60=r_((al.m60 > 0).mean(), 3), a240=r_((al.m240 > 0).mean(), 3), nh=int((al.hi > .999).sum()), n=len(al), had=had)

    # ---- 每月名單與每月分數：沿用網站上一版，新的選股日才加
    o1, o2 = old("winu.json") or {}, old("winu_h.json") or {}; ml = o1.get("ml") or seed["ml"]; hs, sh = (o2["hs"], o2["sh"]) if o2.get("hs") else (seed["hs"], seed["sh"]); sa = spy["Adj Close"].reindex(I).ffill()
    if ml[-1][0] < seed["ml"][-1][0]: ml = seed["ml"]
    q_ = pd.Period(ml[-1][0], "M") + 1; ret = lambda c, d1, d2: r_(a[c].loc[d2] / a[c].loc[d1] - 1, 3) if c in a.columns and d1 in a.index and a[c].loc[d1] == a[c].loc[d1] else None
    def settle(e, d2):
        d1 = pd.Timestamp(e[0]); t = [[c, n, v, ret(c, d1, d2)] for c, n, v, _ in e[2]]; z = [v[3] for v in t if v[3] is not None]; return [e[0], f"{d2:%Y-%m-%d}", t, r_(np.mean(z), 3) if z else None, r_(sa.loc[d2] / sa.loc[d1] - 1, 3)] if d1 in I else e
    ml = [list(e) for e in ml]
    while q_ <= pd.Period(T, "M"):
        d = next((d for d in I if d >= pd.Timestamp(f"{q_}-16")), None); q_ += 1
        if d is None: break
        xd = K_.feat(d); pd_, _ = parts(xd); y = rank(xd, pd_)[:TOP]; ml[-1] = settle(ml[-1], d); ml.append([f"{d:%Y-%m-%d}", "", [[c, short(R[c]["n"]), int(pd_.loc[c].sum()), 0] for c in y], 0, 0])
        if f"{d:%Y-%m-%d}" not in hs: hs = [*hs, f"{d:%Y-%m-%d}"][-13:]; sh = {c: ([None] * (len(hs) - 1) + (sh.get(c) or []))[-(len(hs) - 1):] + [[int(pd_.loc[c][k].sum()) for k in (F3, T4, C3)] if c in pd_.index else None] for c in {*sh, *keep}}
    ml[-1] = settle(ml[-1], T); ml = ml[-13:]; sh = {c: v for c, v in sh.items() if c in s.index and len(v) == len(hs)}
    od = s.assign(i=range(len(s))).sort_values("s", ascending=False, kind="stable"); rk = {c: i + 1 for i, c in enumerate(od.index)}; up = f"{T:%Y-%m-%d}"; spark = {c: cents((C[c].iloc[-20:] * raw[c].ffill().iloc[-1] / C[c].ffill().iloc[-1])) for c, *_ in ml[-1][2] if c in C.columns}; sd_ = f"{K_.si.d.max():%Y-%m-%d}"
    dump(D / "winu.json", dict(up=up, inst=sd_, days=[f"{d:%Y-%m-%d}" for d in days], rm=[], pm=[str(p) for p in pd.period_range(end=pd.Period(T, "M"), periods=60, freq="M")], full=FUL, s=S, g=GR, mk=mk, ml=ml, sp=spark))
    dump(D / "winu_i.json", dict(up=up, n=len(s), l=LV, s={c: [int(s.s[c]), None if s.z[c] != s.z[c] else s.z[c], rk[c]] for c in s.index})); dump(D / "winu_h.json", dict(hs=hs, sh=sh)); dump(D / "winu_r.json", {k: seed[k] for k in ("bt", "how", "nt", "src", "ev")})
    if (T - K_.si.d.max()).days > 40: warn.append(f"美股空單餘額停在 {sd_}")
    return {"winu": {"date": up, "n": len(s)}, "short": {"date": sd_, "n": int(K_.si.s.nunique())}}, warn, s


rank = lambda x, p: list(x[x.amt >= MIN].assign(s=p.sum(axis=1)).sort_values(["s", "hi"], ascending=False).index)


def fresh(q, J, T):
    """SEC 的資料要等申報，剛公布的那一季先用 Yahoo Finance 補；沒有 SEC 季報的外國公司整段用 Yahoo Finance"""
    have = {(s, i) for s, i in zip(q.s, q.i)}; last = q.groupby("s").i.max().to_dict(); add = []
    for c, j in J.items():
        t = j.get("qt") or {}
        for e, rv, ni in zip(t.get("e") or [], t.get("rev") or [], t.get("ni") or []):
            if rv is None and ni is None: continue
            d = pd.Timestamp(e); m = d - pd.Timedelta(days=45); i = m.year * 4 + m.quarter
            if (c, i) not in have and i > last.get(c, 0): add.append((c, i, d, rv, ni, False, min(d + pd.Timedelta(days=45), T)))
    q = q.assign(avail=q.avail.where(q.avail <= T, T)) if len(q) else q      # 已經抓到的就是已經申報的
    return pd.concat([q, pd.DataFrame(add, columns=["s", "i", "end", "rev", "ni", "fy", "avail"])], ignore_index=True) if add else q


def keep_old(D, site):
    """計算失敗時沿用網站上的整份資料"""
    from concurrent.futures import ThreadPoolExecutor
    S = requests.Session()
    def get(f):
        r = S.get(f"{site}/data/{f}", timeout=30); r.raise_for_status(); p = D / f; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(r.content); return r
    w = get("winu.json").json(); [get(f) for f in ("winu_i.json", "winu_h.json", "winu_r.json")]
    with ThreadPoolExecutor(12) as x: list(x.map(get, [*(f"uwd/{c}.json" for c in w["s"]["c"]), *(f"uwg/{g['i']}.json" for g in w["g"])]))
    return {"winu": {"date": w["up"], "n": len(w["s"]["c"])}, "short": {"date": w.get("inst") or "", "n": 0}}
