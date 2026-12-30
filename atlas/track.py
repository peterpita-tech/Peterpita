"""選股實際紀錄（#/strategy/record）。每個交易日把當天名單寫成一行，只往後加；隔天開盤買進，持有 5、20、60 個交易日，看漲跌多少。

tracklog/picks.jsonl    每天一行：d 收盤日、t 寫入時間、p 前一行的雜湊值，以及各策略當天的名單
tracklog/results.jsonl  每檔到期後一行：報酬、同期大盤、途中最深。寫入後不再重算
兩個檔案存在 GitHub 的 track 分支（track.sh 負責讀寫），每一次寫入都是一次公開的提交。

買進日：寫入時間之後第一個開盤日。資料晚到、紀錄晚寫，買進日就往後延，不會用到還不知道的價格。
美股另存 picks_us.jsonl 與 results_us.jsonl，時間寫紐約時間，只記強勢股的三份名單，來回成本 0.1%，大盤用 SPY。
同一檔 60 個交易日內只算一次。第一天已經在名單裡的不算，因為不是在紀錄開始後才被選出來。
"""
import datetime as dt
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

import events as ev   # pipeline/events.py，和回測同一套算法

HERE = Path(__file__).resolve().parent
TZ = ZoneInfo("Asia/Taipei")
# 市場: (檔名尾巴, 時區, 開盤時間, 指數, 大盤, 買賣成本後剩多少, 開盤漲多少算買不到, 一天漲跌多少算資料有錯)
MK = {"tw": ("", TZ, "09:00", "^TWII", "0050.TW", None, None, None), "us": ("_us", ZoneInfo("America/New_York"), "09:30", "SPY", "SPY", .9995 ** 2, 9, 1.5)}
# 代號: (名稱, 說明, 每月幾日檢查；None 是每天)
S = {"pub80": ("強勢股 80 分（公開財報）", "只用已公布的財報、營收、股價與籌碼，和回測同一套", None),
     "est80": ("強勢股 80 分（含市場預估）", "加入券商預估，這個版本沒有回測過", None),
     "top10": ("強勢股每月前 10 檔", "每月 16 日後第一個交易日選出，只用公開財報", 16),
     "surprise": ("驚喜新高", "每月 15 日後第一個交易日的 20 檔", 15),
     "revhigh": ("營收創高動能", "每月 15 日後第一個交易日的名單", 15),
     "vcp": ("VCP 突破", "每天檢查，記錄新買進的股票", None)}
SU = {"pub80": ("強勢股 80 分（公開財報）", "只用已公布的財報、股價與空單，和回測同一套", None),
      "est80": ("強勢股 80 分（含市場預估）", "加入券商預估，這個版本沒有回測過", None),
      "top10": ("強勢股每月前 10 檔", "每月 16 日後第一個交易日選出，只用公開財報", 16)}
STOP = {"m": 12, "n": 60, "dd": -.35}     # 停用條件，2026-12-30 訂定，中途不改


# ---------------------------------------------------------------- 只能往後加的檔案
dig = lambda s: hashlib.sha256(s.encode()).hexdigest()[:16]
def read(p):
    L = [x for x in p.read_text(encoding="utf-8").split("\n") if x]; h = ""
    for i, x in enumerate(L):
        if json.loads(x)["p"] != h: raise ValueError(f"{p.name} 第 {i + 1} 行和前一行接不起來")
        h = dig(x)
    return [json.loads(x) for x in L], h


def add(p, rows, h):
    with p.open("a", encoding="utf-8") as f:
        for r in rows: x = json.dumps({**r, "p": h}, ensure_ascii=False, separators=(",", ":")); f.write(x + "\n"); h = dig(x)


# ---------------------------------------------------------------- 今天的名單
def ready(T, now, parts, hot, mk="tw"):
    """分數算得出來、法人與融資券都到齊才記；過了當天半夜還沒到，就用現有的資料記"""
    if mk == "us": return hot is not None and parts.get("winu", {}).get("date") == T
    return (hot is not None and parts.get("inst", {}).get("date") == T and parts.get("mgn", {}).get("date") == T) or now.date().isoformat() > T


def today(T, now, hot, parts, strat, old, mk="tw"):
    o = {"d": T, "t": now.isoformat(timespec="minutes")}; k = pd.Timestamp(T); first = lambda s: S[s][2] <= k.day <= S[s][2] + 10 and not any(s in x and x["d"][:7] == T[:7] for x in old)
    if hot is not None and parts.get("win" if mk == "tw" else "winu", {}).get("date") == T:
        z = hot[pd.to_numeric(hot.amt).ge(.2)]; pick = lambda q, c: [[i, int(v)] for i, v in q[c].items()]
        o["pub80"], o["est80"] = pick(z[z.s0 >= 80].sort_values("s0", ascending=False), "s0"), pick(z[z.s >= 80].sort_values("s", ascending=False), "s")
        if first("top10"): o["top10"] = pick(z.assign(hi=pd.to_numeric(z.hi)).sort_values(["s0", "hi"], ascending=False).head(10), "s0")
    if mk == "tw" and parts.get("strat_tw", {}).get("date") == T:
        for s in strat:
            if s["id"] in S and s.get("st") and (S[s["id"]][2] is None or first(s["id"])): o[s["id"]] = [[c, None] for c, _ in s["pk"]]
    return o


# ---------------------------------------------------------------- 誰算被選出來
buy = lambda x, I, at: int(I.searchsorted(pd.Timestamp(x["t"][:10]), side="left" if x["t"][11:16] < at else "right"))   # 寫入之後第一個開盤日


def signals(L, I, S=S, at="09:00"):
    """回傳 [(策略, 代號, 收盤日, 分數, 買進位置)]。I 是交易日，買進位置可能還沒到（等於 len(I)）"""
    out = []
    for s, (_, _, day) in S.items():
        prev, last = None, {}
        for x in L:
            if s not in x: continue
            now = {c: v for c, v in x[s]}; e = buy(x, I, at)
            for c, v in now.items():
                if day is None and (prev is None or c in prev): continue
                if e - last.get(c, -10**6) < ev.GAP: continue
                last[c] = e; out.append((s, c, x["d"], v, e))
            prev = now
    return out


def curve(L, I, O, C, at="09:00", net=ev.NET, lim=None):
    """每月前 10 檔：每檔金額相同，下一次名單的隔天開盤換股。回傳各期與每日淨值"""
    M = [(x, buy(x, I, at)) for x in L if "top10" in x]; V, eq, P = 1.0, [], []
    for i, (x, e) in enumerate(M):
        if e >= len(I): break
        n = M[i + 1][1] if i + 1 < len(M) else len(I); z = [c for c, _ in x["top10"] if c in C and ev.outcome(O[c], C[c], e, 1, limit=lim)]
        if not z: continue
        w = np.array([pd.Series(C[c][e:n]).ffill().to_numpy() / O[c][e] for c in z]); eq += [(f"{I[e + k]:%Y-%m-%d}", V * float(v)) for k, v in enumerate(np.nanmean(w, axis=0))]
        end = n < len(I); g = float(np.nanmean([O[c][n] / O[c][e] if end and np.isfinite(O[c][n]) else w[j][-1] for j, c in enumerate(z)])) * (net if end else 1); P.append([x["d"], f"{I[e]:%Y-%m-%d}", round(g - 1, 4), len(z), end]); V *= g
    pk, dd = 1.0, 0.0
    for _, v in eq: pk = max(pk, v); dd = min(dd, v / pk - 1)
    return P, eq, round(dd, 4)


# ---------------------------------------------------------------- 主程式
def build(dir_, P, R, hot, parts, strat, now=None, mk="tw"):
    tail, tz, at, ix, bn, net, lim, jump = MK[mk]; now = now or dt.datetime.now(tz); warn = []; f1, f2 = dir_ / f"picks{tail}.jsonl", dir_ / f"results{tail}.jsonl"; Q = S if mk == "tw" else SU
    if not f1.exists() or not f2.exists(): raise FileNotFoundError("沒有讀到 track 分支的紀錄")
    L, h1 = read(f1); D, h2 = read(f2); bn = bn if bn in P else ix; I = P[ix]["Close"].dropna().index; T = f"{I[-1]:%Y-%m-%d}"
    if (not L or L[-1]["d"] < T) and ready(T, now, parts, hot, mk):
        o = today(T, now, hot, parts, strat, L, mk)
        if len(o) > 2: add(f1, [o], h1); L.append(o)
        else: warn.append(("" if mk == "tw" else "美股") + "今天的選股名單沒有記錄，因為分數與策略都還沒更新")
    G = signals(L, I, Q, at); need = {g[1] for g in G} | {c for x in L for c, _ in x.get("top10", [])}
    def px(s):
        f = P[s].reindex(I); k = (f["Adj Close"] / f["Close"]).ffill(); return (f["Open"] * k).to_numpy(float), f["Adj Close"].to_numpy(float)
    O, C = {}, {}
    for c in need:
        s = R[c]["s"] if c in R else c if mk == "us" else next((c + x for x in (".TW", ".TWO") if c + x in P), None)
        if s in P: O[c], C[c] = px(s)
    bo, bc = px(bn) if bn in P and "Adj Close" in P[bn] else (P[bn]["Open"].reindex(I).to_numpy(float), P[bn]["Close"].reindex(I).to_numpy(float)); bc = pd.Series(bc).ffill().to_numpy()

    bm = lambda i, j: round(float(bc[j] / bo[i] - 1), 4) if np.isfinite(bc[j] / bo[i]) else None
    done = {(r["s"], r["c"], r["d"], r["h"]): r for r in D}; new, E = [], []
    for s, c, d, v, e in G:
        row = [s, d, c, v, f"{I[e]:%Y-%m-%d}" if e < len(I) else None, None, None, None, None]     # 5、20、60 日報酬與至今
        for j, h in enumerate(ev.H):
            r = done.get((s, c, d, h))
            if r is None and e + h <= len(I) and not (c in C and ev.broken(C[c], e, h, jump) and len(I) - e - h < 10):   # 還原價有異常跳動時，先等十個交易日讓來源修正
                y = ev.outcome(O[c], C[c], e, h, net=net, limit=lim) if c in O else None; r = {"s": s, "c": c, "d": d, "h": h, "e": row[4], "r": None if y is None else round(y[0], 4), "b": bm(e, e + h - 1), "m": None if y is None else round(y[1], 4)}; new.append(r); done[s, c, d, h] = r
            if r is not None: row[5 + j] = r["r"] if r["r"] is not None else "x"
        if e < len(I) and c in O: y = ev.outcome(O[c], C[c], e, len(I) - e, net=net, limit=lim); row[8] = "x" if y is None else round(y[0], 4)
        E.append(row)
    if new: add(f2, new, h2)
    per, eq, dd = curve(L, I, O, C, at, net or ev.NET, lim); d0 = L[0]["t"][:10] if L else T; old = (pd.Timestamp(T) - pd.Timestamp(d0)).days >= 365 * STOP["m"] / 12; A = {}
    for s, (n, ds, day) in Q.items():
        K = [g for g in G if g[0] == s]; st = {h: ev.summary([(r["r"], r["b"]) for r in (done.get((s, c, d, h)) for _, c, d, _, _ in K) if r is not None]) for h in ev.H}; z = st[60]
        bad = [t for t, q in (("60 日平均報酬輸給大盤", old and z and z[0] >= STOP["n"] and z[8] < 0), ("淨值回落超過 35%", s == "top10" and dd <= STOP["dd"])) if q]
        A[s] = {"n": n, "ds": ds, "k": len(K), "st": {str(h): v for h, v in st.items()}, "bad": bad, "base": 0 if day else len(next((x[s] for x in L if s in x), []))}
    names = {c: R[c]["n"] for c in need if c in R}; src = json.loads((HERE / "src" / ("win.json" if mk == "tw" else "winu.json")).read_text(encoding="utf-8"))
    seed = src["ml"][:-1]; back = [[x[3], m[4]] for m in seed for x in m[2] if x[3] is not None]
    return {"up": T, "from": d0, "days": len(L), "bench": "SPY（含股利）" if mk == "us" else "0050（含股利）" if bn == "0050.TW" else "加權指數", "a": A, "ev": sorted(E, key=lambda x: x[1], reverse=True), "nm": names, "stop": STOP, "top": {"p": per, "dd": dd, "eq": [[a, round(b, 4)] for a, b in eq]},
            "back": {"from": seed[0][0], "to": seed[-1][1], "m": len(seed), "st": ev.summary(back)}, "bt": {"pub80": src["ev"]["d"], "top10": src["ev"]["m"]} if mk == "us" else {s["id"]: s["ps"] for s in strat if s.get("ps")}, "hash": h1 if not L else dig(f1.read_text(encoding="utf-8").strip().split("\n")[-1])}, warn
