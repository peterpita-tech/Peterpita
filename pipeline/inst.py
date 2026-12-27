"""強勢股儀表板要用的三份台股資料：三大法人買賣超、融資融券餘額、月營收。

    python pipeline/inst.py      補上缺的日子，寫到 OUT_DIR

輸出：inst.parquet（d 日期、c 代號、fi 外資買賣超股數、it 投信買賣超股數，留 90 個交易日）、
mgn.json（{日期: {代號: [融資餘額, 融券餘額]}}，留 10 個日期）、rev_add.json（rev_tw.parquet 之後的月營收與產業別）。
來源：證交所 T86 與 MI_MARGN、櫃買 dailyTrade 與 margin/balance、公開資訊觀測站。法人約 16 點公布，融資券約 21 點公布，還沒公布的日子下次再補。
證交所短時間連續請求會暫時擋下來，每次間隔 6 秒。
"""
import datetime as dt
import json
import sys
import time

import pandas as pd
import requests

import px as P
from common import OUT, dump

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"}
TWSE, TPEX = "https://www.twse.com.tw/rwd/zh/", "https://www.tpex.org.tw/www/zh-tw/"
KEEP, BACK, MAXN = 90, 30, 34     # 留幾天、往回補幾天、一次最多補幾天
S = requests.Session()
n_ = lambda s: float(str(s).replace(",", "").strip() or 0)


def js(url, gap):
    for k in range(3):
        try:
            r = S.get(url, headers=UA, timeout=60); time.sleep(gap)
            if r.status_code == 200: return r.json()
        except Exception as e:  # noqa: BLE001
            print("  重試", url.split("?")[0].rsplit("/", 1)[-1], str(e)[:80], flush=True)
        time.sleep(20 * (k + 1))
    return {}


def day_inst(d):
    """一天的外資、投信買賣超。兩個市場都要有才算數"""
    a = js(f"{TWSE}fund/T86?date={d:%Y%m%d}&selectType=ALLBUT0999&response=json", 6); o = {}
    if a.get("stat") != "OK" or len(a.get("data") or []) < 500: return None
    for r in a["data"]: o[r[0].strip()] = (n_(r[4]) + n_(r[7]), n_(r[10]))
    b = js(f"{TPEX}insti/dailyTrade?type=Daily&sect=EW&date={d:%Y/%m/%d}&response=json", 2); t = ((b.get("tables") or [{}])[0].get("data")) or []
    if len(t) < 300: return None
    for r in t: o[r[0].strip()] = (n_(r[10]), n_(r[13]))
    return {c: v for c, v in o.items() if len(c) == 4}


def day_mgn(d):
    """一天的融資餘額與融券餘額（張）"""
    a = js(f"{TWSE}marginTrading/MI_MARGN?date={d:%Y%m%d}&selectType=ALL&response=json", 6); o = {}
    t = (a.get("tables") or [{}])[-1].get("data") or []
    if len(t) < 500: return None
    b = js(f"{TPEX}margin/balance?date={d:%Y/%m/%d}&response=json", 2); u = ((b.get("tables") or [{}])[0].get("data")) or []
    if len(u) < 300: return None
    for r, i, j in [*((r, 6, 12) for r in t), *((r, 6, 14) for r in u)]:
        try: o[str(r[0]).strip()] = [int(n_(r[i])), int(n_(r[j]))]
        except (ValueError, IndexError): pass
    return {c: v for c, v in o.items() if len(c) == 4}


def main():
    days = [x for x in P.load("tw")["^TWII"].index][-KEEP:]; f = OUT / "inst.parquet"
    old = pd.read_parquet(f) if f.exists() else pd.DataFrame(columns=["d", "c", "fi", "it"]); have = set(pd.to_datetime(old["d"])); new = []
    for d in [x for x in days[-BACK:] if x not in have][::-1][:MAXN]:   # 新的先補
        r = day_inst(d)
        if r is None: print(f"[inst] {d:%Y-%m-%d} 還沒公布或抓不到", flush=True); continue
        new.append(pd.DataFrame([[d, c, *v] for c, v in r.items()], columns=["d", "c", "fi", "it"]))
    if new:
        t = pd.concat([old, *new], ignore_index=True) if len(old) else pd.concat(new, ignore_index=True); t["d"] = pd.to_datetime(t["d"]); t = t[t.d.isin(days)].sort_values(["d", "c"]); t[["fi", "it"]] = t[["fi", "it"]].astype("float32"); t.to_parquet(f, compression="zstd", index=False)
    print("[inst] 法人", len(new), "天，最新", pd.read_parquet(f)["d"].max() if f.exists() else "無", flush=True)

    g = OUT / "mgn.json"; M = json.loads(g.read_text(encoding="utf-8")) if g.exists() else {}
    pick = next((x for x in days if (x.year, x.month) == (days[-1].year, days[-1].month) and x.day >= 16), None)   # 每月選股日也要留
    for d in dict.fromkeys([days[-1], days[-2], *([pick] if pick is not None else [])]):
        if f"{d:%Y-%m-%d}" in M: continue
        r = day_mgn(d); print(f"[inst] 融資券 {d:%Y-%m-%d}", len(r or {}), flush=True)
        if r: M[f"{d:%Y-%m-%d}"] = r
    dump("mgn.json", dict(sorted(M.items())[-10:]))

    import free_data as F
    rev, yo, ind = F.monthly_revenue(2025); last = int(pd.read_parquet(F.SEED, columns=["ym"])["ym"].max()); R = {}
    for a in rev.index:
        ym = (a - pd.DateOffset(months=1)); k = ym.year * 100 + ym.month
        if k > last: R[str(k)] = {c: [int(v), None if y != y else round(float(y), 2)] for c, v, y in zip(rev.columns, rev.loc[a], yo.loc[a]) if v == v}
    dump("rev_add.json", {"up": dt.date.today().isoformat(), "r": R, "ind": ind}); print("[inst] 月營收", {k: len(v) for k, v in R.items()}, "產業別", len(ind), flush=True)


if __name__ == "__main__":
    sys.exit(main())
