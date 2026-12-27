"""判斷哪個市場還沒更新：拿網站上的資料日期，和「應該已經收盤的最近一天」比。

    python pipeline/due.py            印出 ["tw"]、["us"]、["gann"]、["inst"]… 或 []
由「每小時」流程準時檢查；假日沒有新資料時，一天最多多跑幾次就停。
"""
import datetime as dt, json, os, sys
from zoneinfo import ZoneInfo

import requests

from common import SITE

READY = {"tw": ("Asia/Taipei", (14, 40), 7), "us": ("America/New_York", (16, 25), 7)}   # 收盤後可抓的時間、往後幾小時內要重試


def last_session(mk):
    z, (h, m), k = READY[mk]; n = dt.datetime.now(ZoneInfo(z)); d = n.date(); t = dt.datetime.combine(d, dt.time(h, m), n.tzinfo); inwin = d.weekday() < 5 and t <= n <= t + dt.timedelta(hours=k)
    if n < t: d -= dt.timedelta(days=1)
    while d.weekday() > 4: d -= dt.timedelta(days=1)
    return d.isoformat(), inwin


def due():
    try: p = requests.get(SITE + "/data/meta.json", timeout=20, headers={"Cache-Control": "no-cache"}).json()["parts"]
    except Exception as e: print("讀不到網站狀態，兩個市場都更新", str(e)[:80], file=sys.stderr); return ["tw", "us"]  # noqa: BLE001
    out = []; hr = dt.datetime.now(ZoneInfo("Asia/Taipei")).hour
    for mk in READY:
        want, inwin = last_session(mk); have = (p.get(mk) or {}).get("date", ""); gap = (dt.date.fromisoformat(want) - dt.date.fromisoformat(have)).days if have else 99
        if have < want and (inwin or gap > 3 or hr in (9, 21)): out.append(mk)   # 收盤後的時段每次都試；其餘時間只在 9 點與 21 點補
    d = lambda k: (p.get(k) or {}).get("date", ""); tw = d("tw")   # inst 會順便更新甘乃準，兩個不用同時跑
    if "tw" not in out and ((d("inst") < tw and hr in (16, 17, 18, 9)) or (d("mgn") < tw and hr in (21, 22, 9))): out.append("inst")
    elif "tw" not in out and d("gann") < tw and 15 <= hr <= 23: out.append("gann")
    return out


if __name__ == "__main__":
    L = due(); print(json.dumps(L))
    if os.environ.get("GITHUB_OUTPUT"): open(os.environ["GITHUB_OUTPUT"], "a").write(f"markets={json.dumps(L)}\n")
