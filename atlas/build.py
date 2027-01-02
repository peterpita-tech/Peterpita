"""把各流程的輸出組成網站。

    python atlas/build.py --dst _site           完整組站
    python atlas/build.py --dst _site --news    只換新聞、指標與公告（每小時）

供應鏈輪動在 rot.py，行事曆在 cal.py，本益比河流圖在 val.py，強勢股儀表板在 win.py 與 win_us.py（美股），大盤策略在 mkt.py，選股實際紀錄在 track.py；昨晚美股對台股的統計是固定檔 lead.json，做法寫在 README。

輸入（路徑可用環境變數改）：共用股價 pipeline/.state、out/（籌碼、型態、策略、甘乃準）、stock/data（基本面）、news_out/（新聞、指標、公告）。
1. 檔數不足，或日期比網站上的還舊，就直接失敗、不發布，網站維持前一版。
2. 公開版放資料、回測與市場法（同業倍數換算，在瀏覽器裡算）。舊系統的合理價與估值位置、分析師目標價與評等、操作建議一律不輸出，發現就停止。
"""
import argparse, bisect, datetime as dt, hashlib, json, re, shutil, sys, traceback
from collections import defaultdict
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "pipeline")]
import cal  # noqa: E402
import chain  # noqa: E402
import mkt  # noqa: E402
import rot  # noqa: E402
import rv  # noqa: E402
import track  # noqa: E402
import val  # noqa: E402
import ig  # noqa: E402
import win  # noqa: E402
import win_us  # noqa: E402
from common import NEWS, OUT, ROOT, SITE, STOCK, num, repair  # noqa: E402

BAN = {"targets", "rec", "recKey", "group", "ratings", "fairLo", "fairHi", "pos", "tgt", "upside", "buyPct", "actions", "products", "signal_action"}
MIN = {"tw": 1800, "us": 2000, "stock": 3800}
TPE = dt.timezone(dt.timedelta(hours=8))
EPOCH = dt.date(1970, 1, 1)
load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
stamp = lambda: dt.datetime.now(TPE).strftime("%Y-%m-%d %H:%M")


def dump(p, o):
    p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(o, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")


def delta(a): return [a[0]] + [b - x for x, b in zip(a, a[1:])] if a else []


def ohlcv(f):
    """日線轉成差值整數，檔案約剩四成"""
    f = f.dropna(subset=["Open", "High", "Low", "Close"]).iloc[-760:]
    if len(f) < 2: return None
    o, h, l, c, v = (f[k].to_numpy() for k in ("Open", "High", "Low", "Close", "Volume")); top = h.max(); k = 10000 if top < 5 else 100 if top < 20000 else 1; g = lambda x: [int(round(y * k)) for y in x]
    O, H, L, C = g(o), g(h), g(l), g(c); V = [0 if x != x else x for x in v]; vf = 1000 if max(V) > 5e6 else 1; d = [(x.date() - EPOCH).days for x in f.index]
    return {"f": k, "vf": vf, "d": delta(d), "c": delta(C), "o": [a - b for a, b in zip(O, C)], "h": [a - max(b, x) for a, b, x in zip(H, C, O)], "l": [min(b, x) - a for a, b, x in zip(L, C, O)], "v": [int(round(x / vf)) for x in V]}


FIN = ["rev", "gp", "opi", "ni", "eps", "ocf", "capex", "fcf"]
Q = ["mcap", "ev", "beta", "pe", "fpe", "pb", "ps", "evEbitda", "div", "roe", "roa", "gm", "opm", "npm", "revg", "epsg", "de", "cr", "teps", "feps", "earnDate"]


def reprice(q, p):
    """估值倍數以抓取當天的股價計算，換成最新收盤價"""
    r = p / q["price"] if q.get("price") and p else 1
    if not .2 < r < 5: r = 1   # 期間有分割，等下次更新基本面
    q = {**q, **{k: q[k] * r for k in ("mcap", "pe", "fpe", "pb", "ps") if q.get(k) is not None}}
    if q.get("div"): q["div"] /= r
    if q.get("ev") and q.get("mcap"): e = q["ev"] + q["mcap"] * (1 - 1 / r); q["evEbitda"] = q["evEbitda"] * e / q["ev"] if q.get("evEbitda") and e > 0 else q.get("evEbitda"); q["ev"] = e
    return q


def stock_file(s, use, q, c, f, pt):
    pf, ops, est = s.get("profile") or {}, s.get("ops") or {}, s.get("est") or {}
    fin = lambda L: {"e": [x.get("end") for x in L], **{k: [num(x.get(k), 2 if k == "eps" else 0) for x in L] for k in FIN}} if L else None
    news = lambda L, n: [[x.get("t") or "", x.get("url") or "", (x.get("ts") or "")[:10], x.get("pub") or ""] for x in (L or [])[:n] if x.get("t")]
    e = {k: [[x.get("period"), *(num(x.get(z), 2 if k == "eps" else 0) for z in ("avg", "low", "high")), num(x.get("n"), 0), num(x.get("growth"), 4)] for x in est.get(k) or []] for k in ("rev", "eps")}
    return {"sym": s["symbol"], "code": s["code"], "name": s["name"], "en": s.get("nameEn"), "mk": s["mkt"], "ccy": s["ccy"], "fcy": s["ccy"] if s.get("fxs") else s.get("finCcy"), "up": s.get("updated"),
            "px": use, "ind": pf.get("industry"), "sec": pf.get("sector"), "emp": pf.get("employees"), "web": pf.get("website") if str(pf.get("website") or "").startswith("http") else None,
            "q": {k: num(q.get(k), 4) for k in Q}, "bs": {k: (num(v, 0) if k != "asOf" else v) for k, v in (s.get("bs") or {}).items()},
            "a": fin(s.get("annual") or []), "qt": fin(s.get("quarterly") or []), "est": e,
            "tr": [[x.get("period"), num(x.get("now")), num(x.get("d30")), num(x.get("d90"))] for x in est.get("epsTrend") or []],
            "sp": [[x.get("q"), num(x.get("act")), num(x.get("est")), num(x.get("surp"), 4)] for x in ops.get("surprise") or []],
            "mo": ops.get("monthly") or None, "fy": (s.get("tv") or {}).get("fy") or None,
            "peer": [[p.get("sym"), p.get("name"), p.get("ccy"), num(p.get("mcap"), 0), num(p.get("pe"), 1), num(p.get("fpe"), 1), num(p.get("evEbitda"), 1), num(p.get("gm"), 4), num(p.get("opm"), 4), num(p.get("revg"), 4)] for p in ((s.get("industry") or {}).get("peers") or [])],
            "ev": news(s.get("events"), 4), "nw": news(s.get("news"), 8), "tn": [[x.get("a"), num(x.get("va")), x.get("b"), num(x.get("vb")), news(x.get("news"), 1)] for x in s.get("turns") or []],
            "chip": {k: c.get(k) for k in ("costW", "costTR", "dist")} if c.get("win") is not None else None, "o": ohlcv(f), "pt": pt}


def rank(vals):
    """同業百分位：贏過多少比例的同業"""
    v = sorted(x for x in vals if x is not None); n = len(v)
    return lambda x: None if x is None or n < 5 else int(round((bisect.bisect_left(v, x) + bisect.bisect_right(v, x)) / 2 / n * 100))


def news_part(D, meta):
    if (NEWS / "ns.json").exists(): shutil.copy(NEWS / "ns.json", D / "ns.json"); n = load(D / "ns.json"); meta["parts"]["news"] = {"date": n["generated_at_tpe"][:10], "time": n["generated_at_tpe"], "n": len(n["news"])}
    if (NEWS / "fred/i.json").exists():
        shutil.rmtree(D / "fred", ignore_errors=True); shutil.copytree(NEWS / "fred", D / "fred"); z = load(D / "fred/i.json"); meta["parts"]["fred"] = {"date": z["up"][:10], "n": len(z["s"])}
    shutil.copy(HERE / "src/cot.json", D / "cot.json")
    if (NEWS / "board.json").exists(): b = load(NEWS / "board.json"); dump(D / "board.json", {k: v for k, v in b.items() if k != "ver"}); meta["parts"]["board"] = {"date": max((b[k]["up"] for k in ("ff", "mv", "cal") if k in b), default=""), "n": sum(k in b for k in ("cot", "ff", "tw", "ct", "cal", "mv"))}
    if (NEWS / "robot.json").exists(): b = load(NEWS / "robot.json"); dump(D / "robot.json", {k: v for k, v in b.items() if k != "ver"}); meta["parts"]["robot"] = {"date": b.get("co", {}).get("up", ""), "n": sum(len(v.get("r", [])) for v in b.values() if isinstance(v, dict))}
    if (NEWS / "bond.json").exists(): b = load(NEWS / "bond.json"); dump(D / "bond.json", {k: v for k, v in b.items() if k not in ("ver", "only")}); meta["parts"]["bond"] = {"date": b.get("yh", {}).get("up", ""), "n": sum(isinstance(v, dict) and "up" in v for v in b.values())}
    if (NEWS / "mops_raw.json").exists():
        z = load(NEWS / "mops_raw.json"); by, L = defaultdict(list), []
        for r in z["rows"]: by[r["date"]].append(r.get("desc") or ""); L.append([r["date"], (r.get("time") or "")[:5], r["code"], r["name"], r["subject"], r.get("clause") or "", len(by[r["date"]]) - 1])
        shutil.rmtree(D / "mops", ignore_errors=True); dump(D / "mops.json", {"up": z["latest"], "r": L}); [dump(D / "mops" / f"{k}.json", v) for k, v in by.items()]; meta["parts"]["mops"] = {"date": z["latest"], "n": len(L)}
    meta["news"] = stamp()


def guard(meta):
    """跟網站上的版本比日期，資料倒退就不發布"""
    try: old = requests.get(SITE + "/data/meta.json", timeout=20).json()["parts"]
    except Exception: return  # noqa: BLE001  第一次發布，或網站暫時連不上
    for k in ("tw", "us", "gann"):
        a, b = meta["parts"].get(k), old.get(k)
        if a and b and not b.get("live") and a["date"] < b["date"]: raise SystemExit(f"::error::{k} 的資料是 {a['date']}，比網站上的 {b['date']} 還舊，不發布")


# 舊網址 → 新位置
def zh(t):
    """中文句子裡的半形標點改成全形"""
    C = "\u4e00-\u9fff"
    t = re.sub(rf"(?<=[{C}）]),\s*|(?<=[\d%]),(?=[{C}])", "，", t); t = re.sub(rf"(?<=[{C}]);\s*", "；", t)
    return re.sub(rf"\(([^()]*[{C}][^()]*)\)|(?<=[{C}])\(([^()]*)\)", lambda m: f"（{m[1] or m[2]}）", t)


MOVED = {"tw": "/screen", "patterns": "/screen", "strategies": "/strategy", "strategies-us": "/strategy", "gann": "/tools/gann", "sn": "/tools/sn", "news": "/news", "stock": "/stock", "atlas": ""}


def moved(url, stock=False):
    js = "const h=decodeURIComponent(location.hash.slice(1));" + ("location.replace('../#/stock'+(/^[\\w.^-]+$/.test(h)&&!/^s\\d$/.test(h)?'/'+h:''))" if stock else f"location.replace('../#'+({'h||' if not url else ''}'{url or '/'}'))")
    return f'<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8"><title>已移到新網站</title><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><link rel="canonical" href="{SITE}/"><script>{js}</script></head><body><p style="font:18px/1.7 sans-serif;padding:24px"><a href="../#{url or "/"}">這一頁已移到新網站，請按這裡。</a></p></body></html>'


def static(dst, D):
    for f in HERE.iterdir():
        if f.is_file() and f.suffix not in (".py", ".md"): shutil.copy(f, dst / f.name)
    shutil.copytree(HERE / "pic", dst / "pic", dirs_exist_ok=True); [shutil.move(dst / f, D / f) for f in ("bt.json", "lead.json")]; shutil.copytree(HERE / "note", D / "note", dirs_exist_ok=True)
    fp = lambda f: hashlib.sha1((dst / f).read_bytes()).hexdigest()[:8]; h = (dst / "index.html").read_text(encoding="utf-8")   # 檔名帶內容指紋，新舊版本不會混用
    for f in ("fonts.css", "app.css", "app.js"): h = h.replace(f'"{f}"', f'"{f}?v={fp(f)}"')
    v = {f.name: fp(f.name) for f in sorted(HERE.glob("*.js")) if f.name not in ("app.js", "sw.js")}
    (dst / "index.html").write_text(h.replace('<script src="app.js', f"<script>window.EA_V={json.dumps(v)}</script>\n<script src=\"app.js", 1), encoding="utf-8")
    for k, u in MOVED.items(): (dst / k).mkdir(exist_ok=True); (dst / k / "index.html").write_text(moved(u, k == "stock"), encoding="utf-8")
    # 新站第一版放在 atlas/，它的離線快取要清掉
    (dst / "atlas/sw.js").write_text("self.addEventListener('install',()=>self.skipWaiting());self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x.startsWith('atlas-')).map(x=>caches.delete(x)))).then(()=>self.registration.unregister())));", encoding="utf-8")
    for k in ("books", "portfolio", "broker"):
        if (ROOT / k).exists(): shutil.copytree(ROOT / k, dst / k, dirs_exist_ok=True, ignore=shutil.ignore_patterns("README.md"))
    (dst / ".nojekyll").touch(); (dst / "404.html").write_text(f'<!DOCTYPE html><html lang="zh-Hant"><meta charset="utf-8"><title>找不到這一頁</title><meta http-equiv="refresh" content="3;url={SITE}/"><p style="font:18px/1.7 sans-serif;padding:24px">找不到這一頁，3 秒後回到<a href="{SITE}/">首頁</a>。</p></html>', encoding="utf-8")


def main():
    a = argparse.ArgumentParser(); a.add_argument("--dst", required=True); a.add_argument("--news", action="store_true"); a = a.parse_args(); dst = Path(a.dst); D = dst / "data"
    if a.news:
        meta = load(D / "meta.json"); news_part(D, meta); old = load(D / "cal.json") if (D / "cal.json").exists() else None
        if old: ca, _ = cal.build(D, None, old); dump(D / "cal.json", ca); meta["parts"]["cal"] = {"date": ca["up"], "n": len(ca["e"])}   # 只換法說會，其他每天更新一次
        dump(D / "meta.json", meta); print("[build] 新聞更新", meta["news"]); return
    import px as P
    if dst.exists(): shutil.rmtree(dst)
    D.mkdir(parents=True); warn = []; meta = {"built": stamp(), "parts": {}}
    X = {k: P.load(k) for k in ("tw", "us")}; CP = {}
    for mk in ("us", "tw"):
        z = load(OUT / f"chips_{mk}.json"); CP[mk] = z["r"]; meta["parts"][mk] = {"date": z["date"], "n": len(z["r"])}
        if len(z["r"]) < MIN[mk]: raise SystemExit(f"::error::{mk} 籌碼只有 {len(z['r'])} 檔，不發布")

    # ---- K 線型態：最近 5 日供選股，近一年放進個股檔
    z = load(OUT / "patterns.json"); pid = {p["id"]: i for i, p in enumerate(z["patterns"])}; hit = defaultdict(list); PT = z["all"]
    for r in z["hits"]: hit[r["code"]].append([z["dates"].index(r["date"]), pid[r["p"]], r.get("confirmed")])
    dump(D / "pat.json", {"dates": z["dates"], "p": [[p["name"], p["side"], p["desc"], p["bars"]] for p in z["patterns"]], "h": hit}); meta["parts"]["pat"] = {"date": z["dataDate"], "n": z["total"]}

    # ---- 策略
    strat, member = {}, {"tw": defaultdict(int), "us": defaultdict(int)}
    for mk in ("tw", "us"):
        z = load(OUT / f"strat_{mk}.json"); L = strat[mk] = []; empty = 0
        for i, s in enumerate(z["strategies"]):
            eq = [round(x[1], 3) for x in s.get("equity") or []]; flat = len(set(eq)) < 3; pk = s.get("picks") or []; empty += not pk
            for p in pk: member[mk][p["code"]] |= 1 << i
            L.append({"id": s["id"], "name": zh(s["name"]), "reb": zh(s["rebalance"]), "rules": [zh(x) for x in s["rules"]], "st": None if flat else s["stats"], "sig": s.get("signalDate"), "ml": s.get("metricLabel") or "", "d": [x[0] for x in s.get("equity") or []], "eq": None if flat else eq,
                      "bm": [round(x[1], 3) for x in s.get("bench") or []], "pk": [[p["code"], p["metric"]] for p in pk], "wt": [[p["code"], p["metric"], p.get("extra")] for p in (s.get("watch") or {}).get("picks") or []], "wl": (s.get("watch") or {}).get("metricLabel"), "nt": s.get("note"), **({"ps": s["pickStats"]} if s.get("pickStats") else {})})
        meta["parts"]["strat_" + mk] = {"date": z["dataDate"], "n": len(L), "empty": empty}
        if empty >= 4: warn.append(f"{'台股' if mk == 'tw' else '美股'}策略有 {empty} 個沒有符合條件的股票")
    dump(D / "strat.json", strat)

    # ---- 個股
    I0 = load(HERE / "src/industry.json"); ix = load(STOCK / "index.json"); rows, files, bad, fx = [], {}, [], []; PE, PB, ends = val.panel(OUT); VR, EVX = [], {}
    for t in ix["tickers"]:
        s = t["symbol"]; mk = "tw" if t["mkt"] == "台股" else "us"; c = CP[mk].get(s); f = X[mk].get(s); p = STOCK / t["file"]
        if c is None or f is None or not p.exists(): bad.append(s); continue
        j = repair(load(p))
        if not (j.get("profile") or {}).get("industry") and s in I0["s"]: j["profile"] = {**(j.get("profile") or {}), "industry": I0["n"][I0["s"][s]]}   # 來源偶爾抓不到產業，用固定表補
        use = [num(c["raw"], 4), c["chg" if mk == "tw" else "rch"], c["d"]]; q = reprice(j.get("quote") or {}, c["raw"]); EVX[s] = q.get("evEbitda"); files[s] = (t["file"], stock_file(j, use, q, c, f, PT.get(j["code"]) if mk == "tw" else None))
        if mk == "tw" and j.get("usd"): fx.append(j["usd"])
        v = val.stock(j, mk, f, PE.get(j["code"]), PB.get(j["code"]), ends); a = use[0]; ps = q.get("ps"); ev = q.get("evEbitda")
        if not v and val.FWD != "tradingview": files[s][1]["fy"] = None
        if v:   # 台股的本益比、股價淨值比改用證交所與櫃買公布的，預估本益比兩個市場都用未來十二個月
            files[s][1]["v"] = v; files[s][1]["fy"] = [[y, x, None] if a_ else [y, None, x] for y, x, a_ in v["y"]] or None; g = lambda k: (v[k] or [None])[-1]; d = lambda x: a / x if x and x > 0 else None
            if mk == "tw": q["pe"], q["pb"] = d(g("e")), d(g("b")) or q.get("pb")
            if v["n"] is not None: q["fpe"] = d(v["n"])
            files[s][1]["q"].update({k: num(q.get(k), 4) for k in ("pe", "pb", "fpe")})
        g = lambda k, d=0: num(None if q.get(k) is None else q[k] * 1000, d); hi, lo, k = c["hi"], c["lo"], q["mcap"] * (j.get("usd") or 1) / 1e6 if q.get("mcap") else 0
        rows.append({"s": s, "c": j["code"], "n": j["name"], "en": j.get("nameEn"), "k": 0 if mk == "us" else 1 if s.endswith(".TW") else 2, "i": files[s][1]["ind"] or "", "px": use[0], "ch": num(use[1] * 100, 0) if use[1] is not None else None, "cap": num(k, 0),
                     "pe": num(q.get("pe"), 1), "fp": num(q.get("fpe"), 1), "pb": num(q.get("pb"), 1), "dy": num(q.get("div"), 2), "roe": g("roe"), "gm": g("gm"), "om": g("opm"), "rg": g("revg"), "eg": g("epsg"),
                     "p52": num((use[0] - lo) / (hi - lo) * 100, 0) if hi and lo and hi > lo else None, "tr": (1 if c["tr"] else -1) * c["trD"] if c["tr"] is not None else None, "win": num(c["win"], 0), "z": num(c["z"]), "con": num(c["conc"]), "sc": num(c.get("score"), 0),
                     "vr": num(c["volR"]), "bm": num(c["biasMA"], 1), "st": member[mk].get(j["code"], 0), "f": t["file"] if t["file"] != s + ".json" else 0})
        w = rows[-1]; VR.append({**{k: w[k] for k in ("s", "c", "k", "i", "cap", "pe", "fp", "pb")}, "ev": ev, "ps": ps, "fn": a / v["n"] if v and v["n"] else None})
    if len(rows) < MIN["stock"]: raise SystemExit(f"::error::個股只有 {len(rows)} 檔（缺 {len(bad)}），不發布")
    meta["parts"]["stock"] = {"date": ix["updated"][:10], "time": ix["updated"], "n": len(rows)}
    old_ = sum((files[r["s"]][1].get("up") or "")[:10] < (dt.date.today() - dt.timedelta(4)).isoformat() for r in rows)
    if old_ >= 20: warn.append(f"有 {old_} 檔個股的財報與預估超過 4 天沒有更新")

    # ---- 只有價格的標的：台股 ETF、基準 ETF 與自行新增的代號
    have = {r["s"] for r in rows}; NM = {**P.names(), **P.extra(), "SPY": "SPDR 標普 500 ETF"}; ex = 0
    for mk in ("tw", "us"):
        for s, c in CP[mk].items():
            if s in have or s not in NM or (mk == "tw" and not s.startswith("00") and s not in P.extra()): continue
            tw = mk == "tw"; code = s.split(".")[0] if tw else s; etf = tw or s == "SPY"; fn = re.sub(r"[^A-Za-z0-9._-]", "_", s) + ".json"; ex += 1
            files[s] = (fn, {"sym": s, "code": code, "name": NM[s], "mk": "台股" if tw else "美股", "ccy": P.ccy(s), "px": [num(c["raw"], 4), c["chg" if tw else "rch"], c["d"]], "ind": "ETF" if etf else None, "o": ohlcv(X[mk][s])})
            r = dict.fromkeys(rows[0]); r.update({"s": s, "c": code, "n": NM[s], "k": (1 if s.endswith(".TW") else 2) if tw else 0, "i": "ETF" if etf else "其他", "px": num(c["raw"], 4), "ch": num((c["chg" if tw else "rch"] or 0) * 100, 0), "p52": num((c["raw"] - c["lo"]) / (c["hi"] - c["lo"]) * 100, 0) if c["hi"] > c["lo"] else None, "st": 0, "f": fn if fn != s + ".json" else 0}); rows.append(r)

    # ---- 高息低波成長：名單用全市場表算，放在台股策略的最後一個，選股頁的策略篩選才對得上
    try:
        s = win.divlow(rows, X["tw"], OUT); k = len(strat["tw"]); strat["tw"].append(s); on = {c for c, _ in s["pk"]}; dump(D / "strat.json", strat); meta["parts"]["strat_tw"]["n"] = k + 1
        for r in rows:
            if r["k"] and r["c"] in on: r["st"] |= 1 << k
    except Exception as e: warn.append(f"高息低波成長的名單沒有更新（{type(e).__name__}）"); traceback.print_exc()  # noqa: BLE001

    # ---- 供應鏈
    add, ch = chain.build(HERE / "src/chain.json", rows); dump(D / "chain.json", ch); meta["parts"]["chain"] = {"date": ch["asof"], "n": sum("sc" in v for v in add.values())}
    for s, (fn, d) in files.items():
        d.update(add.get(s, {}))
        for p in d.get("peer") or []: p[6] = num(EVX[p[0]], 1) if p[0] in EVX else p[6]
        dump(D / "s" / fn, d)

    # ---- 全市場表
    rows.sort(key=lambda r: -(r["cap"] or 0)); inds = sorted({r["i"] for r in rows}); I = {k: i for i, k in enumerate(inds)}; G = defaultdict(list)
    for r in rows: r["i"] = I[r["i"]]; G[(min(r["k"], 1), r["i"])].append(r)
    for L in G.values():   # 同市場、同產業的百分位
        for k, o in (("roe", "r1"), ("om", "r2"), ("rg", "r3"), ("pe", "r4")):
            v = [x[k] if k != "pe" or (x[k] or 0) > 0 else None for x in L]; f = rank(v)
            for x, y in zip(L, v): x[o] = f(y)
        for x in L: x["gn"] = len(L)
    M = {"built": meta["built"], "fx": sorted(fx)[len(fx) // 2] if fx else None, "up": ix["updated"], "ind": inds, "date": {k: meta["parts"][k]["date"] for k in ("us", "tw")}, "file": {r["s"]: r["f"] for r in rows if r["f"]}}
    for k in "s c n k i px ch cap pe fp pb dy roe gm om rg eg p52 tr win z con sc vr bm st r1 r2 r3 r4 gn".split(): M[k] = [r[k] for r in rows]
    M["c"] = [0 if r["c"] == r["s"] or r["s"].split(".")[0] == r["c"] else r["c"] for r in rows]; dump(D / "m.json", M)

    # ---- 供應鏈輪動
    ix2 = X["tw"].get("^TWII"); rt = rot.build(HERE / "src/ind.json", {r["c"]: X["tw"][r["s"]]["Adj Close"] for r in rows if r["k"] and r["cap"] and r["s"] in X["tw"]}, None if ix2 is None else ix2["Close"])
    dump(D / "rot.json", rt); meta["parts"]["rot"] = {"date": rt["date"], "n": len(rt["c"])}
    # 美股版：名單在 src/ind_us.json，大盤用 SPY（含股利）；算不出來時頁面只少輪動，其餘照常
    try:
        spy = X["us"].get("SPY"); ru = rot.build(HERE / "src/ind_us.json", {r["s"]: X["us"][r["s"]]["Adj Close"] for r in rows if not r["k"] and r["cap"] and r["s"] != "SPY" and r["s"] in X["us"]}, None if spy is None else spy["Adj Close"])
        dump(D / "rot_us.json", ru); meta["parts"]["rot_us"] = {"date": ru["date"], "n": len(ru["c"])}
    except Exception as e:  # noqa: BLE001
        warn.append(f"美股供應鏈輪動沒有更新：{type(e).__name__} {e}")

    # ---- 甘乃準
    g = load(OUT / "gann.json"); R = g["rows"]; dump(D / "gann.json", {"up": g["updated"], "d": [r["d"] for r in R], **{k: [num(r.get(k), 0) for r in R] for k in ("fi", "it", "b5", "s5", "oi")}, "ix": [num(r.get("twii")) for r in R]}); meta["parts"]["gann"] = {"date": R[-1]["d"], "n": len(R)}

    news_part(D, meta)

    # ---- 大盤與族群本益比
    try: old = requests.get(SITE + "/data/pe.json", timeout=20).json()
    except Exception: old = None  # noqa: BLE001  第一次發布時還沒有
    try: n = load(D / "ns.json"); spx = [meta["parts"]["us"]["date"], round(next(o["last"] for o in n["overview"] if o["symbol"] == "^GSPC"), 1)]; fwd = next(([x["value"], x["asof"]] for x in n["indicators"] if x["key"] == "spx_pe" and x["value"]), None)
    except Exception: spx = fwd = None  # noqa: BLE001  沒有指數時用月平均
    z, w = val.build(VR, load(HERE / "src/ind.json"), PE, X["tw"]["^TWII"]["Close"].dropna(), spx, fwd, old); warn += w; dump(D / "pe.json", z); meta["parts"]["val"] = {"date": z["up"], "n": sum("v" in d for _, d in files.values())}

    # ---- 相對估值：近五年的本益比，和自己、和同業比；市場預估另外記一份流水帳
    try:
        n = rv.build(D, rows, files, inds, dump); meta["parts"]["rv"] = {"date": meta["parts"]["tw"]["date"], "n": n}; shutil.copy(HERE / "src/rv.json", D / "rv.json")
    except Exception as e: traceback.print_exc(); warn.append(f"相對估值沒有更新（{type(e).__name__}）")  # noqa: BLE001
    try: print("[rv] 市場預估流水帳", rv.fwd(ROOT / "tracklog", files, dt.date.today().isoformat()), "天")
    except Exception as e: traceback.print_exc(); warn.append(f"市場預估沒有記到（{type(e).__name__}）")  # noqa: BLE001

    # ---- 強勢股儀表板與大盤策略：算不出來就沿用網站上一版，不影響其他頁面
    hot = None
    try: p, w, hot = win.build(D, rows, files, X, PE, OUT, dump, SITE, M["fx"]); meta["parts"].update(p); warn += w
    except Exception as e:  # noqa: BLE001
        traceback.print_exc(); warn.append(f"強勢股儀表板沿用上一版（{type(e).__name__}）"); [shutil.rmtree(D / k, ignore_errors=True) for k in ("wd", "wg")]; meta["parts"].update(win.keep_old(D, SITE))
    hotu = None
    try: p, w, hotu = win_us.build(D, rows, files, X, OUT, dump, SITE); meta["parts"].update(p); warn += w
    except (Exception, SystemExit) as e:  # noqa: BLE001
        traceback.print_exc(); warn.append(f"美股強勢股儀表板沿用上一版（{type(e).__name__}）"); [shutil.rmtree(D / k, ignore_errors=True) for k in ("uwd", "uwg")]
        try: meta["parts"].update(win_us.keep_old(D, SITE))
        except Exception: traceback.print_exc()  # noqa: BLE001  第一次發布時還沒有
    try: old = requests.get(SITE + "/data/mkt.json", timeout=20).json()
    except Exception: old = None  # noqa: BLE001  第一次發布時還沒有
    try: z, w = mkt.build(P, D / "fred", old); dump(D / "mkt.json", z); warn += w; meta["parts"]["mkt"] = {"date": min(z["d"].values()), "n": len(z["ev"])}
    except Exception as e:  # noqa: BLE001
        traceback.print_exc(); warn.append(f"大盤策略沿用上一版（{type(e).__name__}）")
        if not old: raise
        dump(D / "mkt.json", old)

    # ---- 選股實際紀錄：當天名單只往後加，讀不到舊紀錄時沿用網站上一版，不會重新開始
    try: z, w = track.build(ROOT / "tracklog", X["tw"], {r["c"]: r for r in rows if r["k"]}, hot, meta["parts"], strat["tw"]); dump(D / "track.json", z); warn += w; meta["parts"]["track"] = {"date": z["up"], "n": z["days"]}
    except Exception as e:  # noqa: BLE001
        traceback.print_exc(); warn.append(f"選股實際紀錄沿用上一版（{type(e).__name__}）")
        try: dump(D / "track.json", requests.get(SITE + "/data/track.json", timeout=20).json())
        except Exception: pass  # noqa: BLE001  第一次發布時還沒有

    try: z, w = track.build(ROOT / "tracklog", X["us"], {r["s"]: r for r in rows if not r["k"]}, hotu, meta["parts"], [], mk="us"); dump(D / "track_us.json", z); warn += w; meta["parts"]["track_us"] = {"date": z["up"], "n": z["days"]}
    except Exception as e:  # noqa: BLE001
        traceback.print_exc(); warn.append(f"美股選股紀錄沿用上一版（{type(e).__name__}）")
        try: dump(D / "track_us.json", requests.get(SITE + "/data/track_us.json", timeout=20).json())
        except Exception: pass  # noqa: BLE001  第一次發布時還沒有

    # ---- 隱含成長率：每檔把 g 代回去還原不了股價的不列；算不出來就沿用網站上一版
    try:
        z, n = ig.build({k: d for k, (_, d) in files.items()}, dt.date.today())
        if n["g"] < 600: raise ValueError(f"只有 {n['g']} 檔")
        if n["bad"]: warn.append(f"隱含成長率有 {n['bad']} 檔驗算不符，沒有列出")
    except Exception as e:  # noqa: BLE001
        traceback.print_exc(); warn.append(f"隱含成長率沿用上一版（{type(e).__name__}）"); z = requests.get(SITE + "/data/ig.json", timeout=20).json(); n = {"g": len(z["r"])}
    dump(D / "ig.json", z); meta["parts"]["ig"] = {"date": z["d"], "n": n["g"]}

    lim = (dt.date.today() + dt.timedelta(days=75)).isoformat(); earn = []
    for r in rows:   # 美股財報日：Yahoo 給的是時間戳記，換成美東日期
        v = None if r["k"] else (files[r["s"]][1].get("q") or {}).get("earnDate")
        if v: d = (dt.datetime.fromtimestamp(v, dt.timezone.utc) - dt.timedelta(hours=5)).date().isoformat(); d <= lim and earn.append((r["s"], d))
    try: old = requests.get(SITE + "/data/cal.json", timeout=20).json()
    except Exception: old = None  # noqa: BLE001  第一次發布時還沒有
    ca, w = cal.build(D, earn, old); warn += w; dump(D / "cal.json", ca); meta["parts"]["cal"] = {"date": ca["up"], "n": len(ca["e"])}
    meta["warn"] = warn; static(dst, D); dump(D / "meta.json", meta); guard(meta)

    def scan(o, p):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in BAN: raise SystemExit(f"::error::公開版出現不該有的欄位 {p}/{k}")
                scan(v, f"{p}/{k}")
        elif isinstance(o, list) and o and isinstance(o[0], dict): [scan(x, p) for x in o]
    for f in [D / "m.json", D / "win.json", D / "mkt.json", *([D / "ns.json"] if (D / "ns.json").exists() else []), *sorted((D / "s").iterdir())[::20]]: scan(load(f), f.name)
    print(json.dumps(meta, ensure_ascii=False)); print(f"[build] {len(rows)} 檔（只有價格 {ex}），缺 {len(bad)}：{bad[:12]}")


if __name__ == "__main__": main()
