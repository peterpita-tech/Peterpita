"""台股盤中報價：每兩分鐘向 Yahoo Finance 抓一次全部台股，寫成一個檔，放到 live 分支給網頁讀。

    python pipeline/live.py          盤中迴圈（08:55 到 13:58，假日自動結束）
    python pipeline/live.py --once   只抓一次就結束
Yahoo 的台股報價延遲約 20 分鐘。live 分支只留最新一次提交，不會累積歷史。
"""
import datetime as dt, http.cookiejar, json, os, subprocess, sys, tempfile, time, urllib.parse, urllib.request
from zoneinfo import ZoneInfo

from common import SITE, num

TZ = ZoneInfo("Asia/Taipei"); EVERY = 120
F = "regularMarketPrice,regularMarketPreviousClose,regularMarketOpen,regularMarketDayHigh,regularMarketDayLow,regularMarketVolume,regularMarketTime"
now = lambda: dt.datetime.now(TZ)


class Yahoo:
    def __init__(self):
        self.o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())); self.o.addheaders = [("User-Agent", "Mozilla/5.0"), ("Accept", "*/*")]
        try: self.o.open("https://fc.yahoo.com", timeout=15).read()
        except Exception: pass  # noqa: BLE001 - 常回 404，但會寫入 cookie
        self.c = self.o.open("https://query2.finance.yahoo.com/v1/test/getcrumb", timeout=15).read().decode().strip()
        if not self.c or "<" in self.c: raise RuntimeError("取得 Yahoo crumb 失敗")

    def quotes(self, S):
        out = []
        for i in range(0, len(S), 200):
            u = "https://query2.finance.yahoo.com/v7/finance/quote?" + urllib.parse.urlencode({"symbols": ",".join(S[i:i + 200]), "fields": F, "crumb": self.c}); out += json.loads(self.o.open(u, timeout=25).read())["quoteResponse"]["result"]
        return out


def pack(Q):
    """最新交易日有成交的才留。每檔：[股價, 漲跌（萬分之一）, 開, 高, 低, 量（股）, 成交時間（秒）]"""
    day = lambda t: dt.datetime.fromtimestamp(t, TZ).date().isoformat()
    Q = [q for q in Q if q.get("regularMarketPrice") and q.get("regularMarketPreviousClose") and q.get("regularMarketTime")]
    if not Q: raise RuntimeError("Yahoo 沒有回傳報價")
    d = max(day(q["regularMarketTime"]) for q in Q); out = {}
    for q in Q:
        if day(q["regularMarketTime"]) != d: continue
        c, p = q["regularMarketPrice"], q["regularMarketPreviousClose"]; g = lambda k: num(q.get("regularMarket" + k) or c)
        out[q["symbol"]] = [num(c), round((c / p - 1) * 1e4), g("Open"), max(g("DayHigh"), num(c)), min(g("DayLow"), num(c)), int(q.get("regularMarketVolume") or 0), q["regularMarketTime"]]
    return {"d": d, "t": int(time.time()), "m": max(q[6] for q in out.values()), "q": out}


def push(x):
    """整個分支只有一個提交，每次覆蓋"""
    repo = os.environ["GITHUB_REPOSITORY"]; url = f"https://x-access-token:{os.environ['GH_TOKEN']}@github.com/{repo}.git"
    with tempfile.TemporaryDirectory() as t:
        open(f"{t}/live.json", "w").write(json.dumps(x, separators=(",", ":")))
        for a in (["init", "-q", "-b", "live"], ["add", "live.json"], ["-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com", "commit", "-q", "-m", f"盤中報價 {x['d']}"], ["push", "-q", "-f", url, "live"]):
            r = subprocess.run(["git", "-C", t, *a], capture_output=True, text=True, timeout=60)
            if r.returncode: raise RuntimeError(f"git {a[0]} 失敗：" + r.stderr.replace(os.environ["GH_TOKEN"], "***")[-200:])


def main():
    once = "--once" in sys.argv; hm = lambda: now().hour * 60 + now().minute
    if not once and (now().weekday() > 4 or hm() >= 838): return print("現在不是盤中")
    if not once and hm() < 535: time.sleep((535 - hm()) * 60)
    S = [s for s in json.loads(urllib.request.urlopen(SITE + "/data/m.json", timeout=60).read())["s"] if s.endswith((".TW", ".TWO"))]; y = None; bad = 0; last = 0
    while True:
        t0 = time.time()
        try:
            y = y or Yahoo(); x = pack(y.quotes(S)); bad = 0
            if once or x["d"] == now().date().isoformat():
                if x["m"] != last: push(x); last = x["m"]; print(f"{now():%H:%M:%S} {len(x['q'])} 檔，報價到 {dt.datetime.fromtimestamp(last, TZ):%H:%M:%S}", flush=True)
            elif hm() >= 575: return print("今天沒有報價，應該是休市")   # 09:35 還沒有當天的報價
        except Exception as e:  # noqa: BLE001
            y = None; bad += 1; print(f"::warning::{now():%H:%M} {str(e)[:200]}", flush=True)
            if once or bad >= 12: sys.exit("連續失敗，結束")
        if once or hm() >= 838: return
        time.sleep(max(5, EVERY * min(1 + bad, 4) - (time.time() - t0)))


if __name__ == "__main__": main()
