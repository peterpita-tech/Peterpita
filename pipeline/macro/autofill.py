"""自動補值：原本需手動輸入的指標，改由定期搜尋取得。
- 新聞搜尋：Google News RSS 標題中以正則擷取數值（景氣燈號、ISM、預估本益比、融資維持率、外資期貨、外銷訂單、CDS）
- 財報：Yahoo Finance 季度資本支出（台積電、四大 CSP 近四季合計年增率）
- 代理：CoreWeave 股價 1 個月跌幅
回傳 {key: {"value","asof","note","auto": True}}；抓不到的就不回傳，維持手動值或「待輸入」。
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

from . import fetchers


def _search(q: str, lang: str, days: int) -> list[dict]:
    qq = urllib.parse.quote(f"{q} when:{days}d")
    if lang == "zh":
        url = f"https://news.google.com/rss/search?q={qq}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    else:
        url = f"https://news.google.com/rss/search?q={qq}&hl=en-US&gl=US&ceid=US:en"
    items = fetchers.rss_items(url, "Google News", lang)
    items.sort(key=lambda x: x["time"] or "", reverse=True)
    return items


def _num(s: str) -> float:
    return float(s.replace(",", ""))


# key: (查詢字串, 語言, 回溯天數, 標題必須包含的字（任一組全部包含）, 擷取函式)
def _ndc(t):
    m = re.search(r"(\d{1,2})\s*分", t)
    v = _num(m.group(1)) if m else None
    return v if v and 9 <= v <= 45 else None


def _pct_in(lo, hi):
    def f(t):
        for m in re.finditer(r"(\d{2,3}(?:\.\d+)?)\s*%", t):
            v = _num(m.group(1))
            after = t[m.end():m.end() + 4]
            # 「逼近130%警戒線」「跌破130%關卡」是門檻描述，不是實際數值
            if re.match(r"\s*(警戒|防線|關卡|大關|斷頭|生死|保衛)", after):
                continue
            if lo <= v <= hi:
                return v
        return None
    return f


def _ism(t):
    for m in re.finditer(r"(\d{2}\.\d)", t):
        v = _num(m.group(1))
        if 35 <= v <= 65:
            return v
    return None


def _fwd_pe(t):
    for m in re.finditer(r"(\d{2}\.\d)\s*(?:x|times)?", t):
        v = _num(m.group(1))
        if 12 <= v <= 30:
            return v
    return None


def _fut_oi(t):
    m = re.search(r"淨空單?[^\d]{0,6}([\d,]{4,7})\s*口", t)
    if m:
        return -_num(m.group(1))
    m = re.search(r"淨多單?[^\d]{0,6}([\d,]{4,7})\s*口", t)
    return _num(m.group(1)) if m else None


def _export(t):
    m = re.search(r"年(增|減)\s*([\d.]+)\s*%", t)
    if not m:
        return None
    v = _num(m.group(2))
    return v if m.group(1) == "增" else -v


def _cds(t):
    m = re.search(r"(\d{2,3}(?:\.\d+)?)\s*(?:個)?基點", t) or re.search(r"(\d{2,3})\s*bp", t, re.I)
    return _num(m.group(1)) if m else None


SEARCH = {
    # key: ([查詢字串…], 語言, 回溯天數, 標題必含字組, 排除字, 擷取函式, 需檢查資料月份)
    "ndc_signal": (["景氣燈號 分", "景氣對策信號 分"], "zh", 45, [["燈"], ["信號"]], [], _ndc, True),
    "ism_pmi": (["ISM manufacturing PMI", "ISM manufacturing index"], "en", 40, [["ISM", "manufactur"]],
                ["non-manufacturing", "services", "nonmanufacturing"], _ism, False),
    "spx_fwd_pe": (["S&P 500 forward P/E ratio", "forward 12-month P/E ratio S&P 500", "S&P 500 forward PE FactSet"],
                   "en", 30, [["s&p 500", "forward"], ["s&p500", "forward"]],
                   ["staples", "sector", "technology", " tech", "energy", "financials", "utilities", "health", "industrials",
                    "materials", "discretionary", "communication", "real estate", "nasdaq", "russell", "equal-weight",
                    "equal weight", "small-cap", "stoxx", "nikkei", "msci", "magnificent", "ex-"], _fwd_pe, False),
    "margin_ratio": (["大盤融資維持率", "融資維持率 大盤", "整體融資維持率"], "zh", 14, [["維持率"]], [], _pct_in(100, 220), False),
    "foreign_futures_net_oi": (["外資 台指期 淨空單 口", "外資 期貨 淨空單", "外資台指期 空單 口數", "外資 淨多單 台指期"],
                               "zh", 7, [["外資"]], [], _fut_oi, False),
    "export_orders_yoy": (["外銷訂單 年增", "外銷訂單 年減"], "zh", 45, [["外銷訂單"]], [], _export, True),
}


def _month_ok(title: str, published: str) -> bool:
    """標題提到「N月」時，須為發布日前 1～2 個月的資料，避免抓到舊月份的回顧報導。"""
    m = re.search(r"(\d{1,2})\s*月", title)
    if not m:
        return True
    try:
        pub = datetime.strptime(published[:10], "%Y-%m-%d") if published else datetime.now()
    except ValueError:
        pub = datetime.now()
    month = int(m.group(1))
    ok = {((pub.month - k - 1) % 12) + 1 for k in (0, 1, 2)}  # 當月、前 1、前 2 個月
    return month in ok


def _match_title(t: str, must: list[list[str]]) -> bool:
    tl = t.lower()
    return any(all(w.lower() in tl for w in grp) for grp in must)


def search_values(errors: list[str]) -> dict:
    out = {}
    for key, (queries, lang, days, must, exclude, fn, check_month) in SEARCH.items():
        try:
            seen, items = set(), []
            for q in queries:
                for it in _search(q, lang, days):
                    if it["title"] not in seen:
                        seen.add(it["title"]); items.append(it)
                if any(_match_title(i["title"], must) for i in items):
                    break
            items.sort(key=lambda x: x["time"] or "", reverse=True)
            for it in items:
                t = it["title"]
                if not _match_title(t, must) or any(x.lower() in t.lower() for x in exclude):
                    continue
                if check_month and not _month_ok(t, it["time"]):
                    continue
                v = fn(t)
                if v is None:
                    continue
                out[key] = {"value": v, "asof": (it["time"] or "")[:10] or None, "auto": True,
                            "note": f"自動搜尋：{t}（{it['source']}）", "link": it["link"]}
                break
        except Exception as e:  # noqa: BLE001
            errors.append(f"自動搜尋 {key}：{str(e)[:100]}")
    return out


# ---------------------------------------------------------------- 期交所 / 證交所官方資料
TAIFEX_URL = "https://openapi.taifex.com.tw/v1/MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate"
TWSE = "https://www.twse.com.tw/rwd/zh/"


def foreign_futures() -> dict:
    """外資及陸資臺股期貨（大台）未平倉淨額。"""
    for r in json.loads(fetchers.http_get(TAIFEX_URL, timeout=25)):
        if r.get("ContractCode") == "臺股期貨" and "外資" in r.get("Item", ""):
            d = datetime.strptime(r["Date"], "%Y%m%d").strftime("%Y-%m-%d")
            net, lo, sh = (int(r[k]) for k in ("OpenInterest(Net)", "OpenInterest(Long)", "OpenInterest(Short)"))
            return {"value": net, "asof": d, "auto": True, "official": True,
                    "note": f"自動：期交所三大法人，臺股期貨外資多單 {lo:,} 口、空單 {sh:,} 口"}
    raise ValueError("期交所資料中找不到外資臺股期貨")


def _twse(path: str, day: str, extra: str) -> list[dict]:
    d = json.loads(fetchers.http_get(f"{TWSE}{path}?date={day}&{extra}&response=json", timeout=40, retries=1))
    return d.get("tables") or [] if d.get("stat") == "OK" and str(d.get("date")) == day else []


def _tw_num(s) -> float | None:
    try:
        return float(str(s).replace(",", ""))
    except ValueError:
        return None


def margin_ratio(today: datetime | None = None) -> dict:
    """上市融資維持率 = Σ(融資餘額股數 × 收盤價) ÷ 融資金額。融資餘額約 21 時後公布，故由今天往回找最近一個有資料的交易日。"""
    today = today or datetime.now(timezone(timedelta(hours=8)))
    for k in range(12):
        t = today - timedelta(days=k)
        if t.weekday() >= 5:
            continue
        day = t.strftime("%Y%m%d")
        tables = _twse("marginTrading/MI_MARGN", day, "selectType=ALL")
        if len(tables) < 2 or not tables[1].get("data"):
            continue
        amt = next((_tw_num(r[5]) for r in tables[0]["data"] if r[0].startswith("融資金額")), None)
        px = {}
        for tb in _twse("afterTrading/MI_INDEX", day, "type=ALLBUT0999"):
            f = tb.get("fields") or []
            if "證券代號" in f and "收盤價" in f:
                i, j = f.index("證券代號"), f.index("收盤價")
                px.update({r[i].strip(): _tw_num(r[j]) for r in tb["data"]})
        lots = {r[0].strip(): _tw_num(r[6]) or 0 for r in tables[1]["data"]}
        covered = sum(v for c, v in lots.items() if px.get(c))
        if not amt or covered < sum(lots.values()) * 0.98:
            raise ValueError(f"證交所 {day} 融資金額或收盤價不完整")
        v = sum(n * 1000 * px[c] for c, n in lots.items() if px.get(c)) / (amt * 1000) * 100
        if not 100 < v < 300:
            raise ValueError(f"融資維持率計算結果異常：{v:.1f}")
        return {"value": round(v, 1), "asof": t.strftime("%Y-%m-%d"), "auto": True, "official": True,
                "note": f"自動：依證交所融資餘額 × 收盤價計算（上市），融資金額 {amt / 1e5:,.0f} 億元"}
    raise ValueError("證交所近 12 日無融資資料")


def tw_official(errors: list[str]) -> dict:
    out = {}
    for key, name, fn in (("foreign_futures_net_oi", "期交所外資期貨", foreign_futures), ("margin_ratio", "證交所融資維持率", margin_ratio)):
        try:
            out[key] = fn()
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}：{str(e)[:100]}")
    return out


# ---------------------------------------------------------------- 資本支出（Yahoo 財報）
def _quarterly_capex(sym: str) -> list[tuple[str, float]]:
    now = int(time.time())
    url = ("https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/"
           f"{urllib.parse.quote(sym)}?type=quarterlyCapitalExpenditure&period1={now - 4 * 366 * 86400}&period2={now}")
    data = json.loads(fetchers.http_get(url, retries=1))
    pts = []
    for res in data.get("timeseries", {}).get("result", []):
        for p in res.get("quarterlyCapitalExpenditure") or []:
            if p and p.get("reportedValue"):
                pts.append((p["asOfDate"], abs(float(p["reportedValue"]["raw"]))))
    pts.sort()
    if len(pts) < 5:
        raise ValueError(f"{sym} 季度資本支出不足 5 季（取得 {len(pts)} 季）")
    return pts


def _ttm_yoy(pts):
    """有 8 季取近四季合計年增率；Yahoo 常只給 5 季，則取最新一季對去年同季。回傳 (yoy, 日期, 基準值, 說明)。"""
    if len(pts) >= 8:
        cur, prev = sum(v for _, v in pts[-4:]), sum(v for _, v in pts[-8:-4])
        return (cur / prev - 1) * 100, pts[-1][0], cur, "近四季合計"
    cur, prev = pts[-1][1], pts[-5][1]
    return (cur / prev - 1) * 100, pts[-1][0], cur, "最新一季對去年同季"


def capex_values(errors: list[str]) -> dict:
    out = {}
    try:
        yoy, d, base, how = _ttm_yoy(_quarterly_capex("TSM"))
        out["tsmc_capex_yoy"] = {"value": round(yoy, 1), "asof": d, "auto": True,
                                 "note": f"自動：台積電實際資本支出年增率（{how}，{base / 1e9:,.1f}B，Yahoo 財報）"}
    except Exception as e:  # noqa: BLE001
        errors.append(f"台積電資本支出：{str(e)[:100]}")
    try:
        cur = prev = 0.0
        dates, hows = [], set()
        for s in ("MSFT", "GOOGL", "AMZN", "META"):
            pts = _quarterly_capex(s)
            n = 4 if len(pts) >= 8 else 1
            cur += sum(v for _, v in pts[-n:])
            prev += sum(v for _, v in pts[-2 * n:-n]) if n == 4 else pts[-5][1]
            dates.append(pts[-1][0])
            hows.add("近四季合計" if n == 4 else "最新一季對去年同季")
        out["csp_capex_revision"] = {"value": round((cur / prev - 1) * 100, 1), "asof": max(dates), "auto": True,
                                     "note": f"自動：四大 CSP 實際資本支出合計年增率（{'／'.join(sorted(hows))}，{cur / 1e9:,.0f}B，Yahoo 財報）"}
    except Exception as e:  # noqa: BLE001
        errors.append(f"CSP 資本支出：{str(e)[:100]}")
    return out


def proxy_values(yahoo: dict) -> dict:
    """CoreWeave CDS 無公開來源 → 以 CRWV 股價距 3 個月高點跌幅換算代理分數（跌 20% ≈ +150bp、跌 40% ≈ +350bp）。"""
    out = {}
    h = yahoo.get("CRWV")
    if h and len(h["close"]) > 63:
        c = h["close"]
        dd = (c[-1] / max(c[-63:]) - 1) * 100
        proxy = max(0.0, -dd) * 8.75  # 40% 跌幅 → 350
        out["coreweave_cds_bp"] = {"value": round(proxy), "asof": h["dates"][-1], "auto": True,
                                   "note": f"代理：CRWV 距 3 個月高點 {dd:+.1f}%，換算信用壓力分數（非真實 CDS）"}
    return out


def collect(yahoo: dict, errors: list[str]) -> dict:
    out = {}
    out.update(proxy_values(yahoo))
    out.update(capex_values(errors))
    out.update(search_values(errors))
    out.update(tw_official(errors))  # 官方資料優先於新聞標題
    return out


def merge(manual: dict, auto: dict) -> dict:
    """手動值與自動值取資料日期較新者；手動未填則用自動值。"""
    merged = dict(manual)
    for k, a in auto.items():
        m = manual.get(k) or {}
        if m.get("value") is None or (a.get("asof") or "") > (m.get("asof") or "") or (
                a.get("official") and a.get("asof") == m.get("asof")):
            merged[k] = {**a, "note": a["note"]}
    return merged
