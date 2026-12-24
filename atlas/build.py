"""把各流程的輸出整理成新站共用的一份資料。

輸入：組好的 _site（籌碼、K 線型態、策略頁）、stock/data、gann/data.json、sn/data、mops-news/data.json
輸出：<site>/atlas/data/ 底下的 m.json（全市場）、s/（每檔一個檔）、pat.json、strat.json、gann.json、mops.json、sn/、meta.json

原則：
1. 檔數或日期不合格就直接失敗，不發布，網站維持前一版。
2. 公開版只放資料與回測：合理價、估值位置、分析師目標價與評等、操作建議一律不輸出。
"""
import argparse, datetime as dt, hashlib, json, math, re, shutil, sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BAN = {"targets", "rec", "recKey", "group", "ratings", "fairLo", "fairHi", "pos", "tgt", "upside", "buyPct"}  # 不得出現在輸出
MIN = {"tw": 1500, "us": 3000, "stock": 3800}


def num(v, k=2):
    if v is None or isinstance(v, str): return None
    v = float(v)
    if math.isnan(v) or math.isinf(v): return None
    return int(round(v)) if k == 0 else round(v, k)


def dump(p, o):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(o, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")


def embedded(path, var):
    """從頁面內嵌的 window.XXX = {...} 取出 JSON"""
    h = Path(path).read_text(encoding="utf-8")
    m = re.search(var + r"\s*=\s*", h)
    if not m: raise ValueError(f"{path} 找不到 {var}")
    return json.JSONDecoder().raw_decode(h[m.end():])[0]


def day(n): return (dt.date(1970, 1, 1) + dt.timedelta(days=int(n))).isoformat()


def delta(a): return [a[0]] + [a[i] - a[i - 1] for i in range(1, len(a))] if a else []


def ohlcv(rows):
    """[日, 開, 高, 低, 收, 量] 轉成差值整數，檔案約剩四成"""
    rows = [r for r in rows if r and all(x is not None for x in r[:5])]
    if not rows: return None
    top = max(r[2] for r in rows); f = 100 if top < 20000 else 1
    if top < 5: f = 10000
    g = lambda i: [int(round(r[i] * f)) for r in rows]
    c = g(4); o, h, l = g(1), g(2), g(3)
    vm = max((r[5] or 0) for r in rows); vf = 1000 if vm > 5e6 else 1
    return {"f": f, "vf": vf, "d": delta([int(r[0]) for r in rows]), "c": delta(c), "o": [a - b for a, b in zip(o, c)],
            "h": [a - max(b, x) for a, b, x in zip(h, c, o)], "l": [min(b, x) - a for a, b, x in zip(l, c, o)], "v": [int(round((r[5] or 0) / vf)) for r in rows]}


FIN = ["rev", "gp", "opi", "ni", "eps", "ocf", "capex", "fcf"]
Q = ["mcap", "ev", "beta", "pe", "fpe", "pb", "ps", "evEbitda", "div", "roe", "roa", "gm", "opm", "npm", "revg", "epsg", "de", "cr", "hi52", "lo52", "teps", "feps", "earnDate"]


def stock_file(s, px):
    q = s.get("quote") or {}; pf = s.get("profile") or {}; ops = s.get("ops") or {}; est = s.get("est") or {}
    fin = lambda L: {"e": [x.get("end") for x in L], **{k: [num(x.get(k), 2 if k == "eps" else 0) for x in L] for k in FIN}} if L else None
    news = lambda L, n: [[x.get("t") or "", x.get("url") or "", (x.get("ts") or "")[:10], x.get("pub") or ""] for x in (L or [])[:n] if x.get("t")]
    e = {k: [[x.get("period"), num(x.get("avg"), 2 if k == "eps" else 0), num(x.get("low"), 2 if k == "eps" else 0), num(x.get("high"), 2 if k == "eps" else 0), num(x.get("n"), 0), num(x.get("growth"), 4)] for x in est.get(k) or []] for k in ("rev", "eps")}
    c = s.get("chip") or None
    return {
        "sym": s["symbol"], "code": s["code"], "name": s["name"], "en": s.get("nameEn"), "mk": s["mkt"], "ccy": s["ccy"], "fcy": s.get("finCcy"), "up": s.get("updated"),
        "px": px, "ind": pf.get("industry"), "sec": pf.get("sector"), "emp": pf.get("employees"), "web": pf.get("website") if str(pf.get("website") or "").startswith("http") else None,
        "q": {k: num(q.get(k), 4) for k in Q}, "bs": {k: (num(v, 0) if k != "asOf" else v) for k, v in (s.get("bs") or {}).items()},
        "a": fin(s.get("annual") or []), "qt": fin(s.get("quarterly") or []), "est": e,
        "tr": [[x.get("period"), num(x.get("now")), num(x.get("d30")), num(x.get("d90"))] for x in est.get("epsTrend") or []],
        "sp": [[x.get("q"), num(x.get("act")), num(x.get("est")), num(x.get("surp"), 4)] for x in ops.get("surprise") or []],
        "mo": ops.get("monthly") or None, "fy": (s.get("tv") or {}).get("fy") or None,
        "peer": [[p.get("sym"), p.get("name"), p.get("ccy"), num(p.get("mcap"), 0), num(p.get("pe"), 1), num(p.get("fpe"), 1), num(p.get("evEbitda"), 1), num(p.get("gm"), 4), num(p.get("opm"), 4), num(p.get("revg"), 4)] for p in ((s.get("industry") or {}).get("peers") or [])],
        "ev": news(s.get("events"), 4), "nw": news(s.get("news"), 8),
        "tn": [[x.get("a"), num(x.get("va")), x.get("b"), num(x.get("vb")), news(x.get("news"), 1)] for x in s.get("turns") or []],
        "chip": {k: v for k, v in c.items()} if c else None, "o": ohlcv(s.get("ohlcv") or []),
    }


def rank(vals):
    """同業百分位：贏過多少比例的同業"""
    v = sorted(x for x in vals if x is not None); n = len(v)
    import bisect
    return (lambda x: None if x is None or n < 5 else int(round((bisect.bisect_left(v, x) + bisect.bisect_right(v, x)) / 2 / n * 100)))


def main():
    a = argparse.ArgumentParser(); a.add_argument("--site", required=True); a.add_argument("--stock", required=True); a.add_argument("--gann"); a.add_argument("--sn"); a.add_argument("--mops"); a.add_argument("--dst")
    a = a.parse_args(); S = Path(a.site); SD = Path(a.stock); OUT = Path(a.dst) if a.dst else S / "atlas"; D = OUT / "data"
    if D.exists(): shutil.rmtree(D)
    D.mkdir(parents=True); warn = []; meta = {"built": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M"), "parts": {}}

    # ---- 籌碼（每日最新價以這裡為準）
    chip = {}
    for mk, f in (("us", S / "index.html"), ("tw", S / "tw/index.html")):
        z = embedded(f, "ZS_DATA"); rows = z["rows"]
        if len(rows) < MIN[mk]: raise SystemExit(f"::error::{mk} 籌碼只有 {len(rows)} 檔，不更新新站")
        for r in rows: chip[(mk, r["code"])] = r
        meta["parts"][mk] = {"date": z["date"], "n": len(rows), "live": bool(z.get("intraday"))}

    # ---- K 線型態
    P = embedded(S / "patterns/index.html", "PAT_DATA"); pid = {p["id"]: i for i, p in enumerate(P["patterns"])}; hit = defaultdict(list)
    for r in P["hits"]: hit[r["code"]].append([P["dates"].index(r["date"]), pid[r["p"]], r.get("confirmed")])
    dump(D / "pat.json", {"dates": P["dates"], "p": [[p["name"], p["side"], p["desc"], p["bars"]] for p in P["patterns"]], "h": hit}); meta["parts"]["pat"] = {"date": P["dataDate"], "n": P["total"]}

    # ---- 策略
    strat = {"tw": [], "us": []}; member = {"tw": defaultdict(int), "us": defaultdict(int)}
    for mk, f in (("tw", "strategies"), ("us", "strategies-us")):
        z = embedded(S / f / "index.html", "STRAT_DATA"); empty = 0
        for i, s in enumerate(z["strategies"]):
            eq = [round(x[1], 3) for x in s["equity"]]; flat = len(set(eq)) < 3; empty += not s["picks"]
            for p in s["picks"]: member[mk][p["code"]] |= 1 << i
            strat[mk].append({"id": s["id"], "name": s["name"], "reb": s["rebalance"], "rules": s["rules"], "st": None if flat else s["stats"], "sig": s["signalDate"], "ml": s["metricLabel"],
                              "d": [x[0] for x in s["equity"]], "eq": None if flat else eq, "bm": [round(x[1], 3) for x in s["bench"]], "pk": [[p["code"], p["metric"]] for p in s["picks"]], "wt": [p["code"] for p in s.get("watch") or [] if isinstance(p, dict) and p.get("code")]})
        meta["parts"]["strat_" + mk] = {"date": z["dataDate"], "n": len(z["strategies"]), "empty": empty}
        if empty >= 4: warn.append(f"{'台股' if mk == 'tw' else '美股'}策略有 {empty} 個沒有符合條件的股票")
    dump(D / "strat.json", strat)

    # ---- 個股
    idx = json.loads((SD / "index.json").read_text(encoding="utf-8")); T = idx["tickers"]; rows = []; bad = 0; fx = []
    for t in T:
        p = SD / t["file"]
        if not p.exists(): bad += 1; continue
        s = json.loads(p.read_text(encoding="utf-8")); mk = "tw" if s["mkt"] == "台股" else "us"; c = chip.get((mk, s["code"])); q = s.get("quote") or {}; pd_, use = meta["parts"][mk]["date"], None
        # 價格一律用收盤：籌碼頁的收盤日為準，之後的盤中 K 棒不收
        s["ohlcv"] = o = [r for r in s.get("ohlcv") or [] if r and day(r[0]) <= pd_]
        if c:
            use = [num(c["close"]), num(c["chg"], 2), pd_]
            if o and day(o[-1][0]) == pd_ and o[-1][4]: o[-1] = [*o[-1][:2], max(o[-1][2] or 0, c["close"]), min(o[-1][3] or c["close"], c["close"]), c["close"], o[-1][5]]
        elif len(o) > 1 and o[-1][4] and o[-2][4]: use = [num(o[-1][4]), num((o[-1][4] / o[-2][4] - 1) * 100), day(o[-1][0])]
        if mk == "tw" and s.get("usd"): fx.append(s["usd"])
        if not use: bad += 1; continue
        f = stock_file(s, use); dump(D / "s" / t["file"], f)
        hi, lo = q.get("hi52"), q.get("lo52"); g = lambda k, d=0: num(None if q.get(k) is None else q[k] * 1000, d); cc = t.get("chip") or [None] * 10
        rows.append({"s": s["symbol"], "c": s["code"], "n": s["name"], "k": 0 if mk == "us" else 1 if s["symbol"].endswith(".TW") else 2, "i": f["ind"] or "", "px": use[0], "ch": num(use[1] * 100, 0) if use[1] is not None else None,
                     "cap": num((t.get("mcapUsd") or 0) / 1e6, 0), "pe": num(q.get("pe"), 1), "fp": num(q.get("fpe"), 1), "pb": num(q.get("pb"), 1), "dy": num(q.get("div"), 2), "roe": g("roe"), "gm": g("gm"), "om": g("opm"), "rg": g("revg"), "eg": g("epsg"),
                     "p52": num((use[0] - lo) / (hi - lo) * 100, 0) if hi and lo and hi > lo else None, "tr": (1 if t.get("tr") else -1) * int(t.get("trD") or 0) if t.get("tr") is not None else None,
                     "win": num(c["winPct"] if c else cc[1], 0), "z": num(c["z"] if c else cc[5]), "con": num(c["conc"] if c else cc[6]), "sc": num(c["score"] if c else cc[0], 0), "vr": num((c or {}).get("volR", cc[7]), 2), "bm": num(c["biasMA"] if c else cc[4], 1),
                     "st": member[mk].get(s["code"], 0), "f": t["file"] if t["file"] != s["symbol"] + ".json" else 0})
    # ---- ETF 等只有價格的標的（SN 清單裡、個股資料沒有的）
    have = {r["s"] for r in rows}; ex = 0
    if a.sn and (Path(a.sn) / "index.json").exists():
        z = json.loads((Path(a.sn) / "index.json").read_text(encoding="utf-8")); meta["parts"]["sn"] = {"date": z["updated"][:10], "n": len(z["tickers"])}
        for t in z["tickers"]:
            p = Path(a.sn) / t["file"]
            if t["symbol"] in have or not p.exists(): continue
            px = [x for x in json.loads(p.read_text(encoding="utf-8"))["px"] if x[1]]
            if len(px) < 2: continue
            y, x = px[-2][1], px[-1][1]; fc = 100 if x < 20000 else 1; tw = t["mkt"] == "台股"; etf = tw and t["code"].startswith("00")
            dump(D / "s" / t["file"], {"sym": t["symbol"], "code": t["code"], "name": t["name"], "mk": t["mkt"], "ccy": t["ccy"], "px": [num(x), num((x / y - 1) * 100), day(px[-1][0])], "ind": "ETF" if etf else None,
                                       "o": {"f": fc, "d": delta([int(v[0]) for v in px]), "c": delta([int(round(v[1] * fc)) for v in px])}})
            hi, lo = max(v[1] for v in px[-252:]), min(v[1] for v in px[-252:]); r = dict.fromkeys(rows[0]); ex += 1
            r.update({"s": t["symbol"], "c": t["code"], "n": t["name"], "k": (1 if t["symbol"].endswith(".TW") else 2) if tw else 0, "i": "ETF" if etf else "其他", "px": num(x), "ch": num((x / y - 1) * 1e4, 0), "p52": num((x - lo) / (hi - lo) * 100, 0) if hi > lo else None, "st": 0, "f": t["file"] if t["file"] != t["symbol"] + ".json" else 0})
            rows.append(r)
    if len(rows) - ex < MIN["stock"]: raise SystemExit(f"::error::個股只有 {len(rows)} 檔（缺 {bad}），不更新新站")
    rows.sort(key=lambda r: -(r["cap"] or 0)); inds = sorted({r["i"] for r in rows}); I = {k: i for i, k in enumerate(inds)}
    for r in rows: r["i"] = I[r["i"]]
    # 同業百分位（同市場、同產業）
    G = defaultdict(list)
    for r in rows: G[(min(r["k"], 1), r["i"])].append(r)
    for L in G.values():
        for k, o in (("roe", "r1"), ("om", "r2"), ("rg", "r3"), ("pe", "r4")):
            f = rank([x[k] if k != "pe" or (x[k] or 0) > 0 else None for x in L])
            for x in L: x[o] = f(x[k] if k != "pe" or (x[k] or 0) > 0 else None)
        for x in L: x["gn"] = len(L)
    cols = ["s", "c", "n", "k", "i", "px", "ch", "cap", "pe", "fp", "pb", "dy", "roe", "gm", "om", "rg", "eg", "p52", "tr", "win", "z", "con", "sc", "vr", "bm", "st", "r1", "r2", "r3", "r4", "gn"]
    M = {"built": meta["built"], "fx": sorted(fx)[len(fx) // 2] if fx else None, "up": idx["updated"], "ind": inds, "date": {k: meta["parts"][k]["date"] for k in ("us", "tw")}, "live": {k: meta["parts"][k]["live"] for k in ("us", "tw")}, "file": {r["s"]: r["f"] for r in rows if r["f"]}}
    for k in cols: M[k] = [r[k] for r in rows]
    # 代號多數等於 s，去掉重複以縮小檔案
    M["c"] = [0 if r["c"] == r["s"] or r["s"].split(".")[0] == r["c"] else r["c"] for r in rows]
    dump(D / "m.json", M); meta["parts"]["stock"] = {"date": idx["updated"][:10], "time": idx["updated"], "n": len(rows) - ex}

    # ---- 甘乃準、重大訊息
    if a.gann and Path(a.gann).exists():
        g = json.loads(Path(a.gann).read_text(encoding="utf-8")); R = g["rows"]
        dump(D / "gann.json", {"up": g["updated"], "d": [r["d"] for r in R], **{k: [num(r.get(k), 0) for r in R] for k in ("fi", "it", "b5", "s5", "oi")}, "ix": [num(r.get("twii")) for r in R]}); meta["parts"]["gann"] = {"date": R[-1]["d"], "n": len(R)}
    else: warn.append("甘乃準資料不存在")
    if a.mops and Path(a.mops).exists():
        z = json.loads(Path(a.mops).read_text(encoding="utf-8")); by = defaultdict(list); L = []
        for r in z["rows"]:
            by[r["date"]].append(r.get("desc") or ""); L.append([r["date"], (r.get("time") or "")[:5], r["code"], r["name"], r["subject"], r.get("clause") or "", len(by[r["date"]]) - 1])
        dump(D / "mops.json", {"up": z["latest"], "r": L}); [dump(D / "mops" / f"{k}.json", v) for k, v in by.items()]; meta["parts"]["mops"] = {"date": z["latest"], "n": len(L)}
    meta["warn"] = warn; dump(D / "meta.json", meta)

    # ---- 靜態檔與檢查：公開版不得出現被排除的欄位
    for f in HERE.iterdir():
        if f.name not in ("build.py", "README.md", "__pycache__", "tools") and f.is_file(): shutil.copy(f, OUT / f.name)
    if (HERE / "bt.json").exists(): shutil.move(OUT / "bt.json", D / "bt.json")
    # 檔名帶內容指紋，避免瀏覽器混用新舊版本
    h = (OUT / "index.html").read_text(encoding="utf-8")
    for f in ("app.css", "app.js"): h = h.replace(f'"{f}"', f'"{f}?v={hashlib.sha1((OUT / f).read_bytes()).hexdigest()[:8]}"')
    v = {f: hashlib.sha1((OUT / f).read_bytes()).hexdigest()[:8] for f in ("sn.js", "tools.js")}
    h = h.replace('<script src="app.js', f"<script>window.EA_V={json.dumps(v)}</script>\n<script src=\"app.js", 1)
    (OUT / "index.html").write_text(h, encoding="utf-8")
    def scan(o, p):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in BAN: raise SystemExit(f"::error::公開版出現不該有的欄位 {p}/{k}")
                scan(v, p + "/" + str(k))
    for f in [D / "m.json", *list((D / "s").iterdir())[:200]]: scan(json.loads(f.read_text(encoding="utf-8")), f.name)
    print(json.dumps(meta, ensure_ascii=False)); print("個股", len(rows), "缺檔", bad)


if __name__ == "__main__":
    main()
