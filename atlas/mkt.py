"""大盤策略（#/strategy/market）的資料：歷史統計是固定檔 src/mkt.json，燈號、目前成立的訊號與持股比重每次組站時重算。

固定檔 2026/12/24 計算：二十條進場條件的勝率、每次結果、隨機平移檢定，八種持股調整方法的年化、回落與淨值，書中方法對照表。
這裡更新：指數位置、五盞環境燈、每條訊號現在是否成立與最近一次日期、三種以上訊號的組成、各方法現在的持股比重、總經狀態落在哪一格。
資料：台股用共用股價；標普 500、費半由 Yahoo Finance；利率、信用、流動性由 news_out/fred（實際公布日之後才使用）；景氣分數由國發會開放資料；含息指數由證交所。
任何一個來源失敗就沿用網站上一版的那一項，並在 warn 註明。
"""
import csv
import io
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"}
crs = lambda b: b & ~b.shift(1, fill_value=False)
rol = lambda b, n: b.astype(float).rolling(n, min_periods=1).max().fillna(0) > 0
neg = lambda s: s.replace("-", "−")


def fred(F, k):
    x = json.loads((F / f"{k}.json").read_text(encoding="utf-8")); return pd.Series(x["v"], pd.to_datetime(np.cumsum(x["d"]), unit="D"), dtype=float).dropna()


def al(x, I, lag=0):
    """資料日期加上公布延遲，對齊到交易日，只用已經公布的"""
    x = x.copy(); x.index = x.index + pd.Timedelta(days=lag); x = x[~x.index.duplicated(keep="last")]; return x.reindex(x.index.union(I)).ffill().reindex(I)


def chg(x, days, pct=False):
    p = x.index - pd.Timedelta(days=days); y = x.reindex(x.index.union(p)).ffill().reindex(p).to_numpy(); return (x / y - 1) * 100 if pct else x - y


def swing(h, l, k=2):
    """波動圖：連續 k 根創高翻上、k 根創低翻下；突破前一波頭部轉多、跌破前一波底部轉空"""
    H, L = h.to_numpy(), l.to_numpy(); d = 1; up = dn = t = 0; top, bot, ct, cb = H[0], L[0], H[0], L[0]; tr = np.zeros(len(H))
    for i in range(1, len(H)):
        up = up + 1 if H[i] > H[i - 1] else (0 if L[i] < L[i - 1] else up); dn = dn + 1 if L[i] < L[i - 1] else (0 if H[i] > H[i - 1] else dn)
        if d == 1:
            ct = max(ct, H[i])
            if dn >= k: top, d, cb = ct, -1, L[i]
        else:
            cb = min(cb, L[i])
            if up >= k: bot, d, ct = cb, 1, H[i]
        if H[i] > top > 0: t = 1
        if L[i] < bot: t = -1
        tr[i] = t
    return pd.Series(tr, h.index)


def ndc():
    """國發會景氣對策信號綜合分數（政府資料開放平臺 6099）"""
    j = requests.get("https://data.gov.tw/api/v2/rest/dataset/6099", headers=UA, timeout=40).json(); u = next(d["resourceDownloadUrl"] for d in j["result"]["distribution"] if d.get("resourceDownloadUrl"))
    z = zipfile.ZipFile(io.BytesIO(requests.get(u, headers=UA, timeout=60).content)); f = next(n for n in z.namelist() if "景氣指標與燈號" in (n if n.isascii() else n) and "schema" not in n) if any("景氣指標與燈號" in n for n in z.namelist()) else None
    for n in [f] if f else [n for n in z.namelist() if n.lower().endswith(".csv")]:
        t = z.read(n).decode("utf-8-sig", "ignore"); r = list(csv.reader(io.StringIO(t))); k = next((i for i, h in enumerate(r[0]) if "綜合分數" in h), None)
        if k is not None and len(r) > 100:
            s = pd.Series({pd.Timestamp(int(x[0][:4]), int(x[0][4:6]), 1) + pd.offsets.MonthEnd(0): x[k] for x in r[1:] if x and x[0][:6].isdigit()}); return pd.to_numeric(s, errors="coerce").dropna()
    raise ValueError("找不到綜合分數欄位")


def tr_month(d):
    """證交所發行量加權股價報酬指數，某個月的最後一筆"""
    r = requests.get(f"https://www.twse.com.tw/rwd/zh/TAIEX/MFI94U?date={d:%Y%m}01&response=json", headers=UA, timeout=40).json(); return float(r["data"][-1][1].replace(",", ""))


def feats(c, h, l, vol, R, SX, lx):
    """lx：市場收盤時，美國的每日資料晚幾天可用（美股 0、台股 1）"""
    I = c.index; G = dict(vix=al(R["VIXCLS"], I, lx), vx40=al(R["VIXCLS"].rolling("40D").max(), I, lx), nf=al(R["NFCI"], I, 6), nfd=al(chg(R["NFCI"], 28), I, 6), nl=al(chg(R["NETLIQ"], 91), I, 2), oil=al(chg(R["DCOILBRENTEU"], 91, True), I, 7), d10=al(R["DGS10"], I, 2))
    ic = R["ICSA"].rolling(4).mean(); G["icx"] = al(ic / ic.rolling(26).max(), I, 6); G["sox"] = al((SX > SX.rolling(200).mean()).astype(float), I, lx) > 0; s = R["DRTSCILM"]; G["sl"], G["sld"] = al(s, I, 40), al(s - s.shift(2), I, 40)
    d = c.diff(); rs = lambda n: 100 - 100 / (1 + d.clip(lower=0).ewm(alpha=1 / n, min_periods=n).mean() / (-d.clip(upper=0)).ewm(alpha=1 / n, min_periods=n).mean())
    G["ma200"], G["ma50"], G["dd"], G["rsi2"], G["v"] = c.rolling(200).mean(), c.rolling(50).mean(), (c / c.rolling(250, min_periods=60).max() - 1) * 100, rs(2), vol / vol.rolling(60).mean()
    G["k"] = ((c - l.rolling(9).min()) / (h.rolling(9).max() - l.rolling(9).min()) * 100).ewm(alpha=1 / 3).mean(); return G


def month_end(I):
    """每月最後一個交易日。最後一列要看下一個平日是不是已經換月"""
    m = pd.Series(I.to_period("M"), I); e = m != m.shift(-1); e.iloc[-1] = (I[-1] + pd.offsets.BDay(1)).month != I[-1].month; return e


def signals(c, h, l, G):
    I = c.index; last = month_end(I); mo, yr = pd.Series(I.month, I), pd.Series(I.year, I); w = pd.DataFrame(dict(h=h.resample("W-FRI").max(), l=l.resample("W-FRI").min())).dropna(); t = swing(w.h, w.l); t.index = [I[I.searchsorted(x, side="right") - 1] for x in t.index]; t = t[~t.index.duplicated(keep="last")].reindex(I).ffill()
    return dict(relief=(G["vx40"] > 25) & (G["vix"] < G["vx40"] * .8) & (G["nfd"] < 0) & (G["icx"] < .9), pull=(G["k"] < 20) & (G["nl"] > 0) & (G["nfd"] < 0), fear=G["sox"] & (G["vix"] > 25), oil=G["oil"] < -20, sloos=(G["sl"] > 0) & (G["sld"] < -10), mid=last & (mo == 10) & (yr % 4 == 2), nov=last & (mo == 10), may=last & (mo == 4),
                high=c >= c.rolling(250).max(), dd20=G["dd"] < -20, vix30=G["vix"] > 30, ten=G["d10"] >= 5, cross=crs(G["ma50"] > G["ma200"]), rsi2=(G["rsi2"] < 10) & (c > G["ma200"]), vol=(G["v"] > 1.3) & (c <= c.rolling(20).min()), swing=crs(t == 1))


def build(P, F, old):
    """P：px 模組；F：news_out/fred；old：網站上一版。回傳 (資料, 警告)"""
    K = json.loads((HERE / "src/mkt.json").read_text(encoding="utf-8")); warn = []; keep = old if old and old.get("day") else None
    if keep:   # 先放上一版的每日項目，算得出來的再蓋掉
        for q in ("d", "idx", "lamps", "ndc"): K[q] = keep.get(q, K[q])
        for a in ("ev", "ex"):
            o = {x["id"]: x for x in keep[a]}
            for x in K[a]:
                for q in ("tw", "us"):
                    if q in x and q in o.get(x["id"], {}): x[q].update({k: o[x["id"]][q][k] for k in ("now", "last", "op") if k in o[x["id"]][q]})
    try: S = ndc(); K["ndc"] = [[f"{d:%Y-%m}", int(v)] for d, v in S.iloc[-14:].items()]
    except Exception as e: warn.append(f"景氣分數沿用上一版（{str(e)[:40]}）")  # noqa: BLE001
    S = pd.Series({pd.Period(m, "M").to_timestamp("M").normalize(): float(v) for m, v in K["ndc"]})
    R = {k: fred(F, k) for k in ("NETLIQ", "NFCI", "VIXCLS", "ICSA", "DCOILBRENTEU", "DRTSCILM", "DGS10", "DFII10", "T10Y3M", "CPIAUCSL", "DFEDTARU", "DFF")}
    D = P.load("tw"); t = D["^TWII"].dropna(subset=["Close"]).iloc[-900:]; I = t.index; cut = pd.Timestamp.now() - pd.Timedelta(days=1300); U = P.fetch(["^GSPC", "^SOX", "^SP500TR"], cut.strftime("%Y-%m-%d")); end = P.cutoff("us")
    U = {k: v[(v["Close"] > 0) & (v.index <= end)] for k, v in U.items()}; g, sx, tr = U["^GSPC"], U["^SOX"]["Close"], U["^SP500TR"]["Close"]
    if min(len(g), len(sx)) < 500: raise ValueError("標普 500 或費半的歷史太短")
    A = pd.DataFrame({s: f["Adj Close"] for s, f in D.items() if len(s.split(".")[0]) == 4 and s.split(".")[0].isdigit()}).reindex(I[-460:]); m2 = A.rolling(200, min_periods=160).mean(); ok = A.notna() & m2.notna(); ab = ((A > m2) & ok).sum(axis=1) / ok.sum(axis=1) * 100
    to = pd.DataFrame({s: f["Close"] * f["Volume"] for s, f in D.items() if len(s.split(".")[0]) == 4 and s.split(".")[0].isdigit()}).reindex(I[-460:]).sum(axis=1).reindex(I)
    px = dict(tw=(t["Close"], t["High"].fillna(t["Close"]), t["Low"].fillna(t["Close"])), us=(g["Close"], g["High"], g["Low"])); G = dict(tw=feats(*px["tw"], to, R, sx, 1), us=feats(*px["us"], g["Volume"], R, sx, 0)); M = {q: signals(*px[q], G[q]) for q in px}
    c = px["tw"][0]; M["tw"]["strong"] = (ab.reindex(I) >= 60) & (c < c.rolling(20).mean() - 2 * c.rolling(20).std()); sc = al(S, I, 29); M["tw"]["_score"] = (sc <= 22) & (al(S - S.shift(3), I, 29) > 0)

    # ---- 三種以上訊號：最近 20 個交易日成立過幾種
    six = ["pull", "fear", "relief", "oil", "sloos", "dd20"]; Q = dict(tw=[*six, "_score", "strong"], us=six); ST = {q: sum(rol(M[q][k].fillna(False), 20).astype(int) for k in Q[q]) for q in Q}; NM = {e["id"]: e["n"] for e in K["ev"]}; NM["_score"] = NM["score"]
    def put(d, m, H, idx):
        m = m.fillna(False).astype(bool); w = np.flatnonzero(m.to_numpy()); d["now"] = int(m.iloc[-1])
        if len(w): d["last"] = max(d["last"], f"{idx[w[-1]]:%Y-%m-%d}")
        i = idx.get_indexer([pd.Timestamp(d["last"])])[0]; d["op"] = int(i >= 0 and len(idx) - 1 - i < H)
    z = S.round(); lab = lambda m: f"{m[m].index[-1] + pd.Timedelta(days=29):%Y-%m-%d}" if m.any() else None
    for e in K["ev"]:
        if e["id"] in ("score", "hot"):
            m = (z <= 22) & (z > z.shift(3)) if e["id"] == "score" else z >= 32; e["tw"]["now"] = int(m.iloc[-1]); e["tw"]["last"] = max(e["tw"]["last"], lab(m) or ""); continue
        for q in ("tw", "us"):
            if q in e: put(e[q], ST[q] >= 3 if e["id"] == "stack" else M[q][e["id"]], e["H"], px[q][0].index)
    e = K["ev"][0]; e["who"] = {q: [NM[k] for k in Q[q] if bool(M[q][k].fillna(False).tail(20).any())] for q in Q}; s0, d0 = float(sc.iloc[-1]), float(G["tw"]["d10"].iloc[-1]); x = K["ctx"]; hot, ten = s0 >= 32, d0 >= 5
    e["ctx"] = "現在的環境和過去多數時候不同。" + (f"{x['a']}，現在是 {s0:.0f} 分。" if hot else "") + (f"十年期殖利率{'也' if hot else ''}有 {d0:.2f}%。" if ten else "") + "；".join([*([x["h"]] if hot else []), *([x["t"]] if ten else [])]) + f"。次數都太少，{e['tw']['w'] + .5:.0f}% 的勝率不能直接套用。" if hot or ten else ""

    # ---- 指數與五盞燈
    sm = sx.rolling(200).mean().iloc[-1]; nl, nf, nd = (G["us"][k].iloc[-1] for k in ("nl", "nf", "nfd")); L4 = [["聯準會淨流動性比 91 天前多", f"{'多' if nl > 0 else '少'} {abs(nl) * 1e4:,.0f} 億美元", int(nl > 0)], ["金融情勢寬鬆（NFCI 低於 0）", neg(f"{nf:.3f}"), int(nf < 0)], ["金融壓力在下降（NFCI 比 28 天前低）", f"{'少' if nd < 0 else '多'} {abs(nd):.3f}", int(nd < 0)], ["費城半導體在 200 日線之上", f"{sx.iloc[-1]:,.0f}，均線 {sm:,.0f}", int(sx.iloc[-1] > sm)]]
    gc, gm = g["Close"], G["us"]["ma200"]; K["lamps"] = dict(tw=L4 + [["過半台股在 200 日線之上", f"{ab.iloc[-1]:.0f}% 站上", int(ab.iloc[-1] > 50)]], us=L4 + [["標普 500 在 200 日線之上", f"{gc.iloc[-1]:,.0f}，均線 {gm.iloc[-1]:,.0f}", int(gc.iloc[-1] > gm.iloc[-1])]])
    for q, n in (("tw", "加權指數"), ("us", "標普 500")):
        v = px[q][0]; h = v.iloc[-250:]; K["idx"][q] = dict(n=n, px=round(float(v.iloc[-1]), 2), ch=round(float(v.iloc[-1] / v.iloc[-2] - 1) * 100, 2), dd=round(float(v.iloc[-1] / h.max() - 1) * 100, 1), hd=f"{h.idxmax():%Y-%m-%d}", ma=round(float(v.iloc[-1] / v.rolling(200).mean().iloc[-1] - 1) * 100, 1)); K["d"][q] = f"{v.index[-1]:%Y-%m-%d}"

    # ---- 各方法現在的持股比重。月調整的方法看最近一個月底
    X = {x["id"]: x for x in K["ex"]}
    for q in px:
        v = px[q][0]; J = v.index; me = v[month_end(J)]; lamp = sum(x[2] for x in K["lamps"][q]) / 5; vt = (.15 / (v.pct_change().rolling(20).std() * 252 ** .5)).clip(upper=1)[me.index[-1]]
        o = dict(lamp=lamp, lampk=max(lamp, float((ST[q] >= 3).tail(60).any())), faber=float(me.iloc[-1] > me.iloc[-10:].mean()), vol=float(vt), gold=float(G[q]["ma50"].iloc[-1] > G[q]["ma200"].iloc[-1]), ma200=float(v.iloc[-1] > G[q]["ma200"].iloc[-1]), hallo=float(J[-1].month in (11, 12, 1, 2, 3, 4) if not month_end(J).iloc[-1] else J[-1].month in (10, 11, 12, 1, 2, 3)))
        try:
            a, b = me.index[-1], me.index[-13]; ca = (1 + al(R["DFF"], J)[b:a] / 100 / 252).prod() if q == "us" else 1; o["mom12"] = float((tr[:a].iloc[-1] / tr[:b].iloc[-1] if q == "us" else tr_month(a) / tr_month(b)) > ca)
        except Exception as err: warn.append(f"{'標普' if q == 'us' else '台股'} 12 個月動能沿用上一版（{str(err)[:40]}）")  # noqa: BLE001
        for k, w in o.items(): X[k][q]["now"] = int(round(w * 100))

    # ---- 總經狀態現在落在哪一格
    J = gc.index; last = lambda s, lag: float(al(s, J, lag).iloc[-1]); cp = R["CPIAUCSL"]; cp = cp.reindex(pd.date_range(cp.index[0], cp.index[-1], freq="MS")).interpolate(); y = (cp / cp.shift(12) - 1) * 100; ff = R["DFEDTARU"]; b = lambda v, lo, hi: 0 if v < lo else 1 if v < hi else 2
    now = dict(d10=b(last(R["DGS10"], 2), 4, 5), r10=b(last(R["DFII10"], 2), 1, 2), ff=b(last(ff - ff.shift(182), 1), -.1, .1001), cpi=int(last((y - y.shift(3)).dropna(), 46) >= 0), cv=int(last(R["T10Y3M"], 2) < 0), nf=int(last(R["NFCI"], 6) >= 0))
    for k, _, rows in K["st"]["r"]:
        for i, r in enumerate(rows): r[5] = int(i == now[k])
    del K["ctx"]; K["day"] = 1; return K, warn


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(HERE.parent / "pipeline")); import px as P; from common import NEWS  # noqa: E402,E401
    k, w = build(P, NEWS / "fred", None); print(w); print(json.dumps({"d": k["d"], "idx": k["idx"], "lamps": k["lamps"], "ndc": k["ndc"][-4:], "ev": {e["id"]: {q: [e[q][z] for z in ("now", "last", "op")] for q in ("tw", "us") if q in e and "op" in e[q]} for e in k["ev"]}, "ex": {x["id"]: [x["tw"]["now"], x["us"]["now"]] for x in k["ex"]}, "who": k["ev"][0]["who"], "ctx": k["ev"][0]["ctx"], "st": {r[0]: [x[5] for x in r[2]] for r in k["st"]["r"]}}, ensure_ascii=False, indent=0))
