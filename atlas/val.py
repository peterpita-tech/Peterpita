"""估值：個股與大盤的本益比河流圖、族群本益比。這裡只算倍數；市場法（同業倍數換算每股價格）由 val.js 在瀏覽器裡算。

個股檔多一個 v（stock()），大盤與族群放 data/pe.json（build()）。

台股：本益比、股價淨值比是證交所與櫃買每天公布的數字（pipeline/pe.py），每股盈餘 = 收盤價 ÷ 本益比。
美股：沒有官方的歷史本益比。用市場預估採用的調整後年度每股盈餘，放在各年度財報公布的時間點，中間按時間內插。
預估：TradingView 的年度市場預估，沒有的才用 Yahoo Finance。FWD="yahoo" 可以整站改用 Yahoo。
"""
import csv
import datetime as dt
import io
import json
import re
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
PIPE = HERE.parent / "pipeline"
FWD = "tradingview"
EPOCH = dt.date(1970, 1, 1)
Y0 = 2018                                   # 個股從 2018 年 1 月開始，和共用股價一致
LAG = {"tw": 90, "us": 45}                  # 年度結束後幾天公布財報
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
SRC = ("Yahoo Finance", "TradingView")
KEYS = ("pe", "fp", "pb", "ev", "ps")       # 本益比、預估本益比、股價淨值比、EV/EBITDA、股價營收比


def sig(x, n=4):
    return None if x is None or x != x or x in (float("inf"), float("-inf")) else float(f"{float(x):.{n}g}")


mi = lambda d: (d.year - Y0) * 12 + d.month - 1
day = lambda d: (d - EPOCH).days


# ---------------------------------------------------------------- 台股官方本益比
def panel(OUT):
    """回傳 (本益比, 股價淨值比)：列是月份、欄是代號；ends 是每個月用的日期"""
    f = OUT / "pe_add.json"; add = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    b = pd.concat([pd.read_parquet(PIPE / "pe_tw.parquet"), *(pd.DataFrame([[int(k), c, *x] for c, x in v["r"].items()], columns=["m", "c", "pe", "pb"]) for k, v in add.items())]).drop_duplicates(["m", "c"], keep="last")
    return (*(b.pivot(index="m", columns="c", values=k).astype("float64").sort_index() for k in ("pe", "pb")), {int(k): pd.Timestamp(v["d"]) for k, v in add.items()})


# ---------------------------------------------------------------- 年度預估
def same(j, fy, off, err):
    """美股代號有時會對到同代號的外國公司（DTE 能源變成德國電信）。今年、明年預估和 Yahoo 都差一倍以上，歷年實際值也對不上，就不採用。ADR 的 Yahoo 預估常是當地貨幣，換算後相符也算對。"""
    E = {x["period"]: x.get("avg") for x in (j.get("est") or {}).get("eps") or []}; F = {y: e for y, a, e in fy if e is not None}; an = [x["end"] for x in j.get("annual") or [] if x.get("end")]
    if not an: return True
    y = int(an[-1][:4]) - off; P = [(F.get(y + k), E.get(p)) for k, p in ((1, "0y"), (2, "+1y"))]; P = [(a, b) for a, b in P if a is not None and b]
    ok = lambda a, b: a * b > 0 and .5 < a / b < 2 or abs(a - b) < .1
    q = j.get("quote") or {}
    if len(P) < 2: return err < .85 or err == 9
    if P[1][0] > 0 and 0 < (q.get("fpe") or 0) < 100 and (q.get("price") or 0) / P[1][0] > 20 * q["fpe"]: return False   # 每股單位不同，例如一張 ADR 等於兩百股
    return err < .25 or any(ok(a, b * f) for a, b in P for f in {1, j.get("fx") or 1})


def fy_nodes(j, mk):
    """回傳 [(年度結束日, 每股盈餘, 是否實際值, 年度名稱, 來源)]"""
    an = [x for x in j.get("annual") or [] if x.get("end")]; end = pd.Timestamp(an[-1]["end"]).date() if an else dt.date(2025, 12, 31); fy = (j.get("tv") or {}).get("fy") if FWD == "tradingview" else None
    last = lambda y: (pd.Timestamp(y, end.month, 1) + pd.offsets.MonthEnd(0)).date()
    if fy:
        off = 1 if end.month <= 5 else 0; a = {y: v for y, v, _ in fy if v is not None}   # 一到五月結束的年度，算在前一年
        gap = lambda o, f: np.median(e) if len(e := [abs(a[int(x["end"][:4]) - o] - x["eps"] * f) / max(abs(x["eps"] * f), .01) for x in an if x.get("eps") is not None and int(x["end"][:4]) - o in a]) > 2 else 9
        err = [min(gap(o, f) for f in {1, j.get("fx") or 1}) for o in (0, 1)]   # 和 Yahoo 歷年每股盈餘的差距，用來判斷年度怎麼對
        if err[1 - off] < .02 and err[off] > .1: off = 1 - off
    if fy and (mk == "tw" or j["tv"].get("x") or same(j, fy, off, err[off])):   # 有指定交易所的不必再查
        return [(last(y + off), v if v is not None else e, v is not None, y, 1) for y, v, e in fy if (v if v is not None else e) is not None]
    f = j.get("fx") or 1; out = [(last(int(x["end"][:4])), x["eps"] * f, True, int(x["end"][:4]) - (end.month <= 5), 0) for x in an if x.get("eps") is not None]; E = {x["period"]: x.get("avg") for x in (j.get("est") or {}).get("eps") or []}
    if out:
        y = out[-1][0].year; n = out[-1][3]; a = max(abs(out[-1][1]), .05); E = {k: v for k, v in E.items() if v is not None}
        if mk == "us":   # Yahoo 的預估有時是當地貨幣：換算後比較接近去年獲利就換算，差六倍以上的不用
            E = {k: v * f if abs(v * f - out[-1][1]) < abs(v - out[-1][1]) else v for k, v in E.items()}; E = {k: v for k, v in E.items() if abs(v) < 6 * a}
        out += [(last(y + k), E[p], False, n + k, 0) for k, p in ((1, "0y"), (2, "+1y")) if E.get(p) is not None]
    return out


def ntm(N, t):
    """未來十二個月的預估每股盈餘：今年度剩下的比例乘上今年預估，加上其餘比例乘上明年預估"""
    F = [x for x in N if x[0] > t]
    if not F or F[0][2] or (F[0][0] - t).days > 370: return None
    w = max(0, min(1, (F[0][0] - t).days / 365))
    return F[0][1] if w > .97 else w * F[0][1] + (1 - w) * F[1][1] if len(F) > 1 and (F[1][0] - F[0][0]).days < 380 else None


# ---------------------------------------------------------------- 個股
def tidy(s):
    """減資或分割後，股價先換算、每股數字要等下一次財報，中間一到三個月會突然跳動又跳回來；這種月份改用前後兩個月內插"""
    if s is None: return None
    v = s.to_numpy(float).copy(); n = len(v)
    for L in (1, 2, 3):
        for i in range(1, n - L):
            a, b, g = v[i - 1], v[i + L], v[i:i + L]
            if a > 0 and b > 0 and .7 < b / a < 1.43 and np.isfinite(g).all() and ((g / a < .65).all() and (g / b < .65).all() or (g / a > 1.55).all() and (g / b > 1.55).all()): v[i:i + L] = np.linspace(a, b, L + 2)[1:-1]
    return pd.Series(v, index=s.index)


def stock(j, mk, f, pe=None, pb=None, ends=None):
    """m 起始月、p 月底收盤、e 近四季每股盈餘、b 每股淨值、w [第一個週五, 每週收盤]、
    f 往後的預估 [日, 每股盈餘, 年度]、n 未來十二個月預估每股盈餘、y 年度每股盈餘 [年度, 數字, 是否實際]、src 預估來源"""
    c = f["Close"].dropna()
    if len(c) < 40: return None
    t = c.index[-1].date(); g = c.groupby((c.index.year - Y0) * 12 + c.index.month - 1); p = g.last(); p = p[p.index >= 0]; N = fy_nodes(j, mk); lag = dt.timedelta(LAG[mk]); m1 = int(p.index[-1]); e = b = None
    if mk == "tw":
        if pe is None: return None
        q = p.copy()
        for k, d in (ends or {}).items():   # 那個月公布本益比的那一天收盤價
            if k in q.index and (x := c[:d]).size: q[k] = x.iloc[-1]
        e = (q / pe.reindex(p.index)).where(lambda x: np.isfinite(x)); b = (q / pb.reindex(p.index)).where(lambda x: np.isfinite(x)) if pb is not None else None
        e, b = tidy(e), tidy(b)
        if not e.notna().any() and (b is None or not b.notna().any()): return None
        z = e.last_valid_index(); m0 = int(min(x.first_valid_index() for x in (e, b) if x is not None and x.notna().any()))
        if z is not None and m1 - z == 1: e[m1] = e[z]                                       # 今天的還沒公布，先沿用上個月
    else:
        A = sorted((x[0] + lag, x[1]) for x in N if x[2] and x[0] + lag <= t + dt.timedelta(20)); S = [x for x in (j.get("ops") or {}).get("surprise") or [] if x.get("act") is not None and x.get("q")]
        if len(S) == 4 and (pd.Timestamp(S[-1]["q"]) - pd.Timestamp(S[0]["q"])).days < 300:  # 最近四季合計
            d = pd.Timestamp(S[-1]["q"]).date() + lag
            s = sum(x["act"] for x in S); q = j.get("quote") or {}; s = min((s, s / (j.get("fx") or 1)), key=lambda x: abs(x - q["teps"])) if q.get("teps") else s   # ADR 的季報 EPS 可能多換了一次匯率
            if (not A or d > A[-1][0]) and abs(s) < 4 * max([abs(x[1]) for x in N[-9:]] or [0]) + .5: A.append((min(d, t), s))   # 差太多代表幣別或股數沒有對齊，不用
        if len(A) < 3: return None
        T = p.index.map(lambda k: day((pd.Timestamp(Y0 + k // 12, k % 12 + 1, 1) + pd.offsets.MonthEnd(0)).date())).to_numpy(float); T[-1] = day(t)
        y = np.interp(T, [day(x[0]) for x in A], [x[1] for x in A]); y[T < day(A[0][0]) - 20] = np.nan; e = pd.Series(y, index=p.index); m0 = int(e.first_valid_index() if e.notna().any() else m1)
    idx = range(m0, m1 + 1); arr = lambda s: None if s is None else [sig(x) for x in s.reindex(idx)]; F = [x for x in N if not x[2] and x[0] + lag > t][:3]; n = ntm(N, t); E = arr(e)
    if not any(x is not None for x in E or []) and not (b is not None and b.notna().any()): return None
    w = c[c.index >= pd.Timestamp(Y0 + m0 // 12, m0 % 12 + 1, 1)].resample("W-FRI").last().ffill()
    return {"m": m0, "d": day(t), "p": arr(p), "e": E, "b": arr(b), "w": [day(w.index[0].date()), [sig(x) for x in w]], "f": [[day(x[0] + lag), sig(x[1]), x[3]] for x in F], "n": sig(n), "y": [[x[3], sig(x[1]), int(x[2])] for x in N[-9:]], "src": SRC[len(N) and N[0][4]]}


# ---------------------------------------------------------------- 族群
def dist(L):
    v = sorted(x for x in L if x is not None and 0 < x <= 300)
    return [len(v), *(sig(float(np.quantile(v, q)), 3) for q in (.25, .5, .75))] if len(v) >= 5 else None


def groups(rows, ind, PE):
    """rows 每列要有 s、c、k、i（產業名稱）與 KEYS；回傳產業與供應鏈的倍數分布，供應鏈另外附上每個月的中位數"""
    by = {}
    for r in rows:
        if r.get("i") and r["i"] != "ETF" and r.get("cap"): by.setdefault(("t:" if r["k"] else "u:") + r["i"], []).append(r)
    pack = lambda L: [dist([r[k] for r in L]) for k in KEYS]; S = {k: pack(L) for k, L in by.items() if len(L) >= 5}; code = {r["c"]: r for r in rows if r["k"]}; C = {}
    for k, st in ind.items():
        m = [c for c in dict.fromkeys(c for _, L in st for c in L) if c in code]; L = [code[c] for c in m]; h = PE.reindex(columns=[c for c in m if c in PE.columns]); h = h.where((h > 0) & (h <= 300))
        md = h.median(axis=1).where(h.notna().sum(axis=1) >= 4); C[k] = {"n": len(m), "k": pack(L), "h": [sig(x, 3) for x in md.reindex(range(0, int(PE.index[-1]) + 1))]}
    return S, C


# ---------------------------------------------------------------- 大盤
def report(ym):
    """證交所月報「本益比、殖利率及股價淨值比」：大盤與各產業 {名稱: [本益比, 殖利率, 股價淨值比]}"""
    r = requests.get(f"https://www.twse.com.tw/staticFiles/inspection/inspection/04/001/{ym}_C04001.zip", headers=UA, timeout=40, allow_redirects=False)
    if r.status_code != 200 or r.content[:2] != b"PK": return None
    return parse(r.content)


def cell(x):
    x = str(x).replace(",", "").strip(); return round(float(x), 2) if re.fullmatch(r"\d+(\.\d+)?", x) else None


def parse(z):
    z = zipfile.ZipFile(io.BytesIO(z)); d = pd.read_excel(io.BytesIO(z.read(z.infolist()[0])), sheet_name=0, header=None, dtype=object); out = {}
    for r in d.itertuples(index=False):
        n = str(r[0]).replace(" ", "").replace("\u3000", "")
        if not (n == "大盤" or n.endswith("類") or n.endswith("業") or n in ("其他", "綠能環保", "運動休閒", "居家生活")): continue
        v = [cell(r[i]) for i in (5, 7, 9)]   # 本益比、殖利率、股價淨值比；虧損的產業沒有本益比
        if n not in out and v[2]: out[n] = v
    return out if "大盤" in out else None


def shiller():
    """S&P 500 每月平均指數與近四季每股盈餘（財報口徑），Robert Shiller 資料"""
    r = requests.get("https://raw.githubusercontent.com/datasets/s-and-p-500/main/data/data.csv", timeout=40); r.raise_for_status()
    return [[x["Date"][:7], round(float(x["SP500"]), 1), round(float(x["Earnings"]), 2) if x["Earnings"] and float(x["Earnings"]) > 0 else None] for x in csv.DictReader(io.StringIO(r.text)) if x["Date"] >= "2000"]


def forward(rows, ok):
    """由下往上：有預估的公司，市值合計 ÷ 預估獲利合計。回傳 [倍數, 市值涵蓋率 %, 檔數]"""
    L = [r for r in rows if ok(r) and r.get("cap")]; A = [r for r in L if r.get("fn")]; E = sum(r["cap"] / r["fn"] for r in A)
    return [round(sum(r["cap"] for r in A) / E, 1), round(sum(r["cap"] for r in A) / sum(r["cap"] for r in L) * 100), len(A)] if len(A) > 50 and E > 0 else None


def build(rows, ind, PE, ix, spx, fwd, old):
    """data/pe.json。rows 的 fn 是「市值 ÷ 未來十二個月預估獲利」（虧損為負）；ix 加權指數收盤價；spx S&P 500 [日期, 點位]；fwd S&P 500 預估本益比 [倍數, 日期]（FactSet 每週公布，沿用新聞流程的指標）；old 上一版"""
    warn = []; B = json.loads((PIPE / "pe_mkt.json").read_text(encoding="utf-8")); tw = {x[0]: x for x in B["tw"]}; K = B["ind"]
    if old:   # 固定檔之後的月份、以及後來補到的公布值，沿用網站上的版本
        for x in old["tw"]["r"]:
            if x[0] not in tw or len(tw[x[0]]) > 5 and len(x) == 5: tw[x[0]] = x
        for k, L in old["k"].items():
            have = {x[0] for x in K.setdefault(k, [])}; K[k] += [x for x in L if x[0] not in have]
    t = ix.index[-1]; m = (t.to_period("M") - 1); ym = f"{m}"
    for k in [k for k in sorted(tw, reverse=True) if len(tw[k]) > 5 and int(k[5:]) in (3, 5, 8, 11)][:2]:   # 還在推算的季報月份，每次組站補抓兩份月報，抓不到就等下次
        try: z = report(k.replace("-", ""))
        except Exception as e: z = None; print(f"[val] 月報 {k}：{str(e)[:80]}", flush=True)  # noqa: BLE001
        if not z: break
        tw[k] = [k, tw[k][1], *z["大盤"]]; time.sleep(5)
        for n, v in z.items(): n != "大盤" and K.setdefault(n, []).append([k, v[0], v[2]])
    e = None
    for k in sorted(tw):   # 拿到公布值之後，同一季的其他月份改用公布的每股盈餘
        x = tw[k]; e = x[1] / x[2] if len(x) == 5 and x[2] else None if int(k[5:]) in (3, 5, 8, 11) else e
        if len(x) > 5 and e: tw[k] = [k, x[1], round(x[1] / e, 2), None, None]
    if ym not in tw and t.day >= 6:   # 上個月的月報，每月初公布
        try: z = report(ym.replace("-", ""))
        except Exception as e: z = None; print(f"[val] 月報 {ym}：{str(e)[:80]}", flush=True)  # noqa: BLE001
        if z:
            tw[ym] = [ym, round(float(ix[ix.index.to_period("M") == m].iloc[-1]), 1), *z["大盤"]]
            for k, v in z.items(): k != "大盤" and K.setdefault(k, []).append([ym, v[0], v[2]])
        elif t.day >= 15: warn.append(f"證交所 {ym} 本益比月報還沒拿到")
    R = [tw[k] for k in sorted(tw)]; T = {"r": R, "now": [f"{t:%Y-%m-%d}", round(float(ix.iloc[-1]), 1)], "f": forward(rows, lambda r: r["k"] == 1)}
    try: U = shiller()
    except Exception as e: U = (old or {}).get("us", {}).get("r") or B["us"]; print(f"[val] S&P 500 每股盈餘：{str(e)[:80]}", flush=True)  # noqa: BLE001
    for L in K.values(): L.sort(key=lambda x: x[0])
    S, C = groups(rows, ind, PE[PE.index >= B.get("from", 0)])   # 上市股票的公布檔從哪個月開始齊全，供應鏈中位數就從那個月算
    return {"up": f"{t:%Y-%m-%d}", "tw": T, "us": {"r": U, "now": spx or [U[-1][0] + "-28", U[-1][1]], "f": fwd}, "k": K, "s": S, "c": C, "all": dist([r["pe"] for r in rows if r["k"]]), "m0": f"{Y0}-01"}, warn
