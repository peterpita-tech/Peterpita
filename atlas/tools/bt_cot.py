"""期貨擁擠之後的實際走勢，寫到 src/cot.json。位置算法和 pipeline/board.py 的 cot() 相同（156 週範圍）。
進場價是公布後的下一個星期一，看 13 週；同一方向相隔 13 週以上才算新的一次。平常是每週都進場的平均。價格用指數、即期匯率或近月期貨，沒有扣轉倉成本。
用法：python atlas/tools/bt_cot.py"""
import datetime as dt
import json
import sys
from bisect import bisect_left
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(HERE.parent / "pipeline")); import board  # noqa: E402
PX = {"S&P 500": "^GSPC", "那斯達克 100": "^NDX", "道瓊工業": "^DJI", "羅素 2000": "^RUT", "VIX": "^VIX", "美債 2 年": "ZT=F", "美債 5 年": "ZF=F", "美債 10 年": "ZN=F", "美債 30 年": "ZB=F", "美元指數": "DX-Y.NYB", "歐元": "EURUSD=X", "日圓": "-JPY=X", "英鎊": "GBPUSD=X", "澳幣": "AUDUSD=X",
      "加幣": "-CAD=X", "瑞士法郎": "-CHF=X", "黃金": "GC=F", "白銀": "SI=F", "銅": "HG=F", "西德州原油": "CL=F", "比特幣": "BTC-USD"}; W, H = 156, 13
out = {}
for c, n, _ in board.COT:
    if n not in PX: print("沒有價格", n); continue
    R = board.get("https://publicreporting.cftc.gov/resource/6dca-aqww.json", params={"$select": "report_date_as_yyyy_mm_dd as d,noncomm_positions_long_all as l,noncomm_positions_short_all as s", "$where": f"cftc_contract_market_code='{c}' and report_date_as_yyyy_mm_dd>'2003-01-01'", "$limit": 5000, "$order": "report_date_as_yyyy_mm_dd"}).json()
    z = sorted({r["d"][:10]: float(r["l"]) - float(r["s"]) for r in R}.items()); inv = PX[n][0] == "-"; r = board.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{PX[n].lstrip('-')}", params={"period1": 1041379200, "period2": int(dt.datetime.now().timestamp()), "interval": "1d"}).json()["chart"]["result"][0]
    P = [(dt.datetime.fromtimestamp(a, dt.timezone.utc).date().isoformat(), 1 / b if inv else b) for a, b in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if b and b > 0]; D = [p[0] for p in P]; A, last = {"hi": [], "lo": [], "all": []}, {"hi": -99, "lo": -99}; f0 = f1 = None
    for i in range(W - 1, len(z)):
        w = [x[1] for x in z[i - W + 1:i + 1]]; ix = round((w[-1] - min(w)) / ((max(w) - min(w)) or 1) * 100); a = dt.date.fromisoformat(z[i][0]) + dt.timedelta(6); k, e = bisect_left(D, a.isoformat()), bisect_left(D, (a + dt.timedelta(7 * H)).isoformat())
        if a.isoformat() < D[0] or e >= len(P): continue
        g = (P[e][1] / P[k][1] - 1) * 100; A["all"].append(g); f0 = f0 or z[i][0]; f1 = z[i][0]; t = "hi" if ix > 80 else "lo" if ix < 20 else None
        if t and i - last[t] >= H: A[t].append(g); last[t] = i
    s = lambda L: [len(L), round(sum(L) / len(L), 1), round(sum(x > 0 for x in L) / len(L) * 100)] if L else [0, None, None]
    out[n] = {"a": f0[:4], **{k: s(v) for k, v in A.items()}}; print(n, len(z), out[n])
(HERE / "src/cot.json").write_text(json.dumps({"up": dt.date.today().isoformat(), "r": out}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
