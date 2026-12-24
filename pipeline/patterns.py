"""台股 K 線型態：掃描全部上市櫃普通股近一年出現的陰陽線型態 → out/patterns.json

型態定義見 candles.py（依 Steve Nison《陰線陽線》），用還原權值的價格判斷，除權息日不會被誤認成缺口。
hits 為最近 5 個交易日（選股用），all 為近一年（個股走勢圖標註用）。
"""
import time

import numpy as np

import candles as cd
import free_data as fd
from common import dump

DAYS, YEAR = 5, 250


def main():
    t0 = time.time(); U = fd.get_universe(); P = fd.prices({u["code"]: u["code"] + (".TW" if u["mkt"] == "上市" else ".TWO") for u in U}, "tw")
    P = {k: v.iloc[-(YEAR + 80):] for k, v in P.items()}; ok = P["close"].notna().sum() >= 40; P = {k: v.loc[:, ok] for k, v in P.items()}
    k, hits = cd.detect(P["open"], P["high"], P["low"], P["adj"], P["volume"]); idx = k.c.index; last = len(idx) - 1; day = (idx - np.datetime64("1970-01-01")).days
    code = list(k.c.columns); c, bot, top = k.c.to_numpy(), k.bot.to_numpy(), k.top.to_numpy(); pid = [p[0] for p in cd.P]; conf = {p[0] for p in cd.P if p[7]}; A, H = {}, []
    for i, p in enumerate(pid):
        r, q = np.nonzero(np.nan_to_num(hits[p].to_numpy().astype(float)) > 0)
        for a, b in zip(r, q):
            if a < last - YEAR: continue
            f = None
            if p in conf and a < last: f = bool(c[a + 1, b] < bot[a, b]) if p == "hanging_man" else bool(c[a + 1, b] > top[a, b])   # 吊人、倒狀鎚子要看隔天
            A.setdefault(code[b], []).append([int(day[a]), i, f])
            if a > last - DAYS: H.append({"date": str(idx[a])[:10], "code": code[b], "p": p, "confirmed": f})
    for v in A.values(): v.sort(key=lambda x: x[0])
    dump("patterns.json", {"dataDate": str(idx[-1])[:10], "dates": [str(d)[:10] for d in idx[-DAYS:]], "total": len(code), "hits": H, "all": A,
                           "patterns": [{"id": p[0], "name": p[1], "bars": p[3], "side": p[4], "desc": p[9]} for p in cd.P]})
    print(f"[patterns] {idx[-1]:%Y-%m-%d} {len(code)} 檔，近 {DAYS} 日 {len(H)} 筆，近一年 {sum(map(len, A.values()))} 筆，{time.time() - t0:.1f} 秒")


if __name__ == "__main__": main()
