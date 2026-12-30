"""每小時：全球新聞、市場概況、26 項總經指標、FRED 序列與台股重大訊息 → NEWS_DIR/（預設 news_out/）

輸出 ns.json（新聞、指標、市場）、fred/i.json 與 fred/<代號>.json（圖表用）、mops_raw.json（公告，累積 90 天）。
只輸出數值、門檻與狀態；建議動作與推薦商品不輸出。
"""
import json, re, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from common import NEWS, ROOT
from macro import autofill, charts, fetchers, fred_catalog, fred_ext, indicators, news, screener
from macro.universe import META, OVERVIEW, UNIVERSE

TPE = timezone(timedelta(hours=8))


def many(keys, get, errors, tag, n):
    def one(k):
        try: return k, get(k)
        except Exception as e: errors.append(f"{tag} {k}：{str(e)[:90]}"); return k, None  # noqa: BLE001
    with ThreadPoolExecutor(n) as ex: return {k: v for k, v in ex.map(one, keys) if v}


def put(p, o):
    p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(o, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")


def days(s): return (datetime.strptime(s, "%Y-%m-%d") - datetime(1970, 1, 1)).days


def pack(rows):
    """[[日期, 值]…] → 日期用差值存，檔案小一半"""
    d = [days(r[0]) for r in rows]; return {"d": [d[0]] + [b - a for a, b in zip(d, d[1:])], "v": [float(f"{r[1]:.6g}") for r in rows]}


def main():
    t0 = time.time(); err = []; F = NEWS / "fred"; ids = list(dict.fromkeys(["EFFR", "DGS1", "DGS2", "DGS10", "CPIAUCSL", "T5YIE", "SAHMREALTIME", "T10Y2Y", "BAMLH0A0HYM2", "NCBEILQ027S", "GDP", "WALCL", "WTREGEN", "RRPONTSYD"]))
    with ThreadPoolExecutor(4) as ex:
        a, b, c, d = ex.submit(many, [u[0] for u in UNIVERSE], fetchers.yahoo_history, err, "行情", 10), ex.submit(many, ids, fetchers.fred_series, err, "FRED", 6), ex.submit(news.collect), ex.submit(fred_catalog.build, err)
        yh, fred, (items, _, e2), cat = a.result(), b.result(), c.result(), d.result()
    err += e2
    if len(yh) < len(UNIVERSE) * .5: raise SystemExit(f"::error::行情只抓到 {len(yh)}/{len(UNIVERSE)}，這次不更新")
    if "DGS10" not in fred and "^TNX" in yh: fred["DGS10"] = list(zip(yh["^TNX"]["dates"], yh["^TNX"]["close"]))
    try: man = json.loads((ROOT / "pipeline/macro/config/manual_indicators.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): man = {}
    man = autofill.merge(man, autofill.collect(yh, err))
    try: q = json.loads((NEWS / "board.json").read_text(encoding="utf-8"))["tw"]; man["ndc_signal"] = {"value": q["s"][-1][1], "asof": q["up"] + "-01", "note": "國發會景氣指標開放資料"}
    except Exception: pass  # noqa: BLE001  還沒有資料時用手動數字
    rows = [{"symbol": s, **META[s], **screener.metrics(h)} for s, h in yh.items() if len(h["close"]) >= 30]
    ind = indicators.build(indicators.Ctx(yh, fred, man)); ind.append(indicators.breadth_row(rows)); by = {r["symbol"]: r for r in rows}; now = datetime.now(TPE)
    wk = lambda h, s: (lambda c, n: float(f"{(c[-1] / c[-1 - n] - 1) * 100:.6g}") if len(c) > n else None)([x for x in h["close"] if x], 7 if s == "BTC-USD" else 5)
    rnd = lambda v: None if v is None else float(f"{v:.6g}")
    put(NEWS / "ns.json", {"generated_at_tpe": now.strftime("%Y-%m-%d %H:%M"), "groups": indicators.GROUPS,
        "overview": [{"symbol": s, "name": by[s]["name"], "last": rnd(by[s]["last"]), "chg1d": rnd(by[s]["chg1d"]), "chg1w": wk(yh[s], s), "spark": [rnd(x) for x in by[s]["spark"]]} for s in OVERVIEW if s in by],
        "indicators": [{**{k: r[k] for k in ("key", "label", "display", "asof", "level", "status")}, "grp": r["group"], "value": r["value"], "threshold": re.sub(r"（[^）]*(布局|停利|加碼|減碼|配置)[^）]*）", "", r["threshold"] or ""), "source": r["source"], "spark": [rnd(x) for x in r["spark"]]} for r in ind],
        "news": [{k: n.get(k) for k in ("title", "link", "time", "source", "lang", "cats")} for n in items if n.get("cats") and str(n.get("link") or "").startswith("http")]})
    # FRED：核心序列每次更新，擴充序列一天一次
    val = {}
    try: val = charts.shiller_valuation(yh.get("^GSPC"))
    except Exception as e:  # noqa: BLE001
        err.append(f"Shiller 估值：{str(e)[:90]}")
        for k, p in (("pe", "s-p-500-pe-ratio"), ("cape", "shiller-pe")):
            try: val[k] = charts.multpl_table(p)
            except Exception as e3: err.append(f"multpl {p}：{str(e3)[:90]}")  # noqa: BLE001
    S = {k: (v["name"], v["cat"], v["unit"], v["freq"], v["data"]) for k, v in cat["series"].items()}
    for k, n in (("pe", "S&P 500 本益比（近四季）"), ("cape", "S&P 500 席勒本益比 CAPE")):
        if val.get(k): S["SPX_" + k.upper()] = (n, "市場", "倍", "月", [[x[0], x[1]] for x in val[k] if x[0] >= "1990"])
    if all(fred.get(k) for k in ("WALCL", "WTREGEN", "RRPONTSYD")):   # 淨流動性 = Fed 總資產 − TGA − ON RRP，單位兆美元
        T, R = sorted(fred["WTREGEN"]), sorted(fred["RRPONTSYD"]); k = 1e6 if max(v for _, v in T) > 1e4 else 1e3; out = []   # TGA 的單位是百萬或十億，看數值大小判斷
        for q, w in fred["WALCL"]:
            t, r = next((v for x, v in reversed(T) if x <= q), None), next((v for x, v in reversed(R) if x <= q), None)
            if t is not None and r is not None and q >= "2014": out.append([q, w / 1e6 - t / k - r / 1e3])
        S["NETLIQ"] = ("Fed 淨流動性（總資產減 TGA 與 ON RRP）", "流動性", "兆美元", "週", out)
    raw = NEWS / "fred_x"
    try: x = fred_ext.build(err, (lambda fn: (raw / fn).read_bytes()) if (raw / "index.json").exists() else None)
    except Exception as e: err.append(f"FRED 擴充：{str(e)[:90]}"); x = None  # noqa: BLE001
    if x:
        put(raw / "index.json", x["index"]); [put(raw / fn, v) for fn, v in x["files"].items()]; al = {k: v for f in x["files"].values() for k, v in f.items()}
        for k, v in x["series"].items(): S.setdefault(k, (v["name"], v["cat"], v["unit"], v["freq"], al[k]))
    old = {r[0]: r for r in json.loads((F / "i.json").read_text(encoding="utf-8"))["s"]} if (F / "i.json").exists() else {}; I = []
    for k, (n, c, u, f, rows_) in S.items():
        rows_ = [r for r in rows_ if r[1] is not None]
        if rows_: put(F / f"{k}.json", pack(rows_)); I.append([k, n, c, u, f, rows_[-1][0], float(f"{rows_[-1][1]:.6g}")])
    I += [r for k, r in old.items() if k not in S and (F / f"{k}.json").exists()]   # 這次沒抓到的沿用上次
    if I: put(F / "i.json", {"up": now.strftime("%Y-%m-%d %H:%M"), "s": I})
    print(f"[news] 行情 {len(yh)}/{len(UNIVERSE)}，新聞 {len(items)}，指標 {sum(r['value'] is not None for r in ind)}/{len(ind)}，FRED {len(I)}，錯誤 {len(err)}，{time.time() - t0:.0f} 秒", flush=True)
    for e in err[:15]: print("  -", e)


if __name__ == "__main__": main()
