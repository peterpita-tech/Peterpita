"""台股本益比與股價淨值比：證交所、櫃買每天公布的數字，每月留最後一天，給本益比河流圖用。

    python pe.py            補上 pe_tw.parquet 之後缺的月份，並更新本月，寫到 OUT_DIR/pe_add.json

pe_tw.parquet 是固定檔（到 2026 年 11 月，每月底一筆；上櫃從 2018 年 1 月開始，上市的起始月在 pe_mkt.json 的 from）：m 是從 2018 年 1 月起算的月數、c 代號、pe 本益比（虧損為空值）、pb 股價淨值比。
證交所短時間連續請求會暫時擋下來，所以補歷史月份時每次間隔 8 秒，一次最多補 6 個月。
"""
import datetime as dt
import json
import time
from pathlib import Path

import requests

from common import OUT

HERE = Path(__file__).resolve().parent
BASE = HERE / "pe_tw.parquet"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
TWSE, TPEX = "https://www.twse.com.tw/rwd/zh/afterTrading/", "https://www.tpex.org.tw/www/zh-tw/afterTrading/"
mi = lambda d: (d.year - 2018) * 12 + d.month - 1


def num(x):
    try: v = float(str(x).replace(",", ""))
    except ValueError: return None
    return v if v > 0 else None


def js(url):
    for i in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=45); r.raise_for_status(); return r.json()
        except Exception as e:  # noqa: BLE001
            print(f"  {url.split('?')[0].rsplit('/', 1)[-1]} 第 {i + 1} 次失敗：{str(e)[:90]}", flush=True); time.sleep(8 * (i + 1))
    return None


def latest():
    """最新一個交易日，全市場各一次請求。回傳 (日期, {代號: [本益比, 股價淨值比]})"""
    out, day = {}, []
    for url, c, p, b in (("https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL", "Code", "PEratio", "PBratio"),
                         ("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_peratio_analysis", "SecuritiesCompanyCode", "PriceEarningRatio", "PriceBookRatio")):
        rows = js(url) or []
        if len(rows) < 300: raise SystemExit(f"::warning::{url.rsplit('/', 1)[-1]} 只有 {len(rows)} 筆，這次不更新本益比")
        x = rows[0]["Date"]; day.append(dt.date(int(x[:-4]) + 1911, int(x[-4:-2]), int(x[-2:])))
        out.update({r[c].strip(): [num(r[p]), num(r[b])] for r in rows})
    return min(day), out


def month_end(y, m):
    """某個月最後一個交易日：從月底往前找，最多 9 天"""
    d = (dt.date(y + m // 12, m % 12 + 1, 1) - dt.timedelta(days=1))
    for _ in range(9):
        if d.weekday() < 5:
            j = js(f"{TWSE}BWIBBU_d?date={d:%Y%m%d}&selectType=ALL&response=json"); time.sleep(8)
            if j and j.get("stat") == "OK" and len(j.get("data") or []) > 300:
                k = {n: i for i, n in enumerate(j["fields"])}; out = {r[k["證券代號"]].strip(): [num(r[k["本益比"]]), num(r[k["股價淨值比"]])] for r in j["data"]}
                t = (js(f"{TPEX}peQryDate?date={d:%Y/%m/%d}&cate=&response=json") or {"tables": [{}]})["tables"][0]; k = {n: i for i, n in enumerate(t.get("fields") or [])}
                if len(t.get("data") or []) < 300: return None
                out.update({r[k["股票代號"]].strip(): [num(r[k["本益比"]]), num(r[k["股價淨值比"]])] for r in t["data"]}); return d, out
        d -= dt.timedelta(days=1)
    return None


def main():
    import pandas as pd
    f = OUT / "pe_add.json"; add = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}; last = int(pd.read_parquet(BASE, columns=["m"]).m.max())
    day, now = latest(); add[str(mi(day))] = {"d": f"{day}", "r": now}; n = 0
    for k in range(last + 1, mi(day)):
        # 之前每天更新時已經留下那個月最後一天的就不用補
        got = add.get(str(k)); y, m = 2018 + k // 12, k % 12 + 1; end = pd.Timestamp(y, m, 1) + pd.offsets.BMonthEnd(0)
        if got and (end - pd.Timestamp(got["d"])).days <= 3 or n >= 6: continue
        n += 1; r = month_end(y, m)
        if r: add[str(k)] = {"d": f"{r[0]}", "r": r[1]}
    add = {k: v for k, v in sorted(add.items(), key=lambda x: int(x[0])) if int(k) > last}
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(add, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"[pe] {day} 本益比 {sum(v[0] is not None for v in now.values())}/{len(now)} 檔，補歷史 {n} 個月，共 {len(add)} 個月", flush=True)


if __name__ == "__main__": main()
