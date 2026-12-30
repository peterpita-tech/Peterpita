"""相對估值：每檔股票近 60 個月的本益比（台股另有股價淨值比），依市場與產業分檔放在 data/rv/，由 rv.js 在瀏覽器裡和自己、和同業比。

只用有獲利的月份。獲利不到自己平常三成（這 60 個月獲利中位數的 30%）的月份也不用，因為本益比會衝到幾百倍；300 倍以上同樣不用。
有獲利的月份至少要 24 個月才算位置。美股的歷史每股盈餘是兩次年報之間內插（見 val.py），台股是當月公布值。
歷史統計放在 src/rv.json，由 tools/bt_rv.py 產生，和這裡用同一個 clean()。
"""
import datetime as dt
import json
import re
from collections import defaultdict

import numpy as np

W, THIN, CAP, NEED = 60, .3, 300, 24
slug = lambda k, i: ("t-" if k else "u-") + (re.sub(r"[^A-Za-z0-9]+", "-", i or "").strip("-") or "x")
r3 = lambda x: float(f"{x:.3g}") if x == x else 0


def clean(p, e):
    """p、e 是 (月, 檔) 或 (月,) 的陣列，回傳可用的本益比（其餘 nan）、有獲利、獲利太薄"""
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore"); m = np.nanmedian(np.where(e > 0, e, np.nan), axis=0)
        ok = (e > 0) & (p > 0); thin = ok & (e < THIN * m); r = np.where(ok & ~thin, p / e, np.nan)
        return np.where(r <= CAP, r, np.nan), ok, thin | (ok & ~thin & ~(r <= CAP))


def tail(v, k):
    a = np.array([np.nan if x is None else x for x in v.get(k) or []], float); a = a[-W:]; return np.concatenate([np.full(W - len(a), np.nan), a])


def build(D, rows, files, inds, dump):
    """data/rv/{市場-產業}.json：{m 最後一個月的編號, c {代號: [本益比 60 個月（0 表示不用）, 股價淨值比 60 個月, 有股價的月數, 有獲利的月數, 太薄的月數, 近四季每股盈餘, 未來十二個月預估每股盈餘]}}"""
    G = defaultdict(dict); end = {}; n = 0
    for r in rows:
        v = files[r["s"]][1].get("v")
        if not v: continue
        m = v["m"] + len(v["p"]) - 1; k = min(r["k"], 1); end[k] = max(end.get(k, 0), m); p, e, b = tail(v, "p"), tail(v, "e"), tail(v, "b"); a, ok, thin = clean(p, e)
        G[slug(k, inds[r["i"]])][r["s"]] = (m, k, [[r3(x) for x in a], [r3(x) for x in np.where(b > 0, p / b, np.nan)] if v.get("b") else 0, int((p > 0).sum()), int(ok.sum()), int(thin.sum()), v["e"][-1] if v.get("e") else None, v.get("n")]); n += 1
    for g, L in G.items():   # 停止交易的股票最後一個月比別人早，整條往前移
        k = next(iter(L.values()))[1]; o = {}
        for s, (m, _, x) in L.items():
            d = end[k] - m
            if d >= W: continue
            if d: x[0] = x[0][d:] + [0] * d; x[1] = x[1] and x[1][d:] + [0] * d
            o[s] = x
        dump(D / "rv" / f"{g}.json", {"m": end[k], "c": o})
    return n


def fwd(dir_, files, d):
    """市場預估的流水帳 tracklog/fwd.jsonl：每天一行，只記和上次差 0.5% 以上的公司 {d 日期, t 寫入時間, r {代號: [[財報日, 每股盈餘], 今年與明年]}}。
    免費來源查不到過去的預估，從 2026/12/30 起自己存，累積夠久才能畫預估本益比的歷史"""
    f = dir_ / "fwd.jsonl"; L = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x] if f.exists() else []; last = {}
    if not f.exists(): return 0
    for x in L: last.update(x["r"])
    if L and L[-1]["d"] >= d: return len(L)
    near = lambda a, b: len(a) == len(b) and all(x[0] == y[0] and abs(x[1] - y[1]) <= .005 * max(abs(x[1]), .01) for x, y in zip(a, b)); now = {s: [[x[0], x[1]] for x in (v.get("f") or [])[:2]] for s, (_, j) in files.items() if (v := j.get("v"))}
    r = {s: x for s, x in now.items() if (x or s in last) and not near(x, last.get(s, []))}
    if len(now) < 3000: raise ValueError(f"只有 {len(now)} 檔")
    with f.open("a", encoding="utf-8") as o: o.write(json.dumps({"d": d, "t": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "r": r}, ensure_ascii=False, separators=(",", ":")) + "\n")
    return len(L) + 1
