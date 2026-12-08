"""個股分析頁:抓 tickers.csv 每檔的價量、基本面、分析師預估、同業與新聞,存成 data/*.json。

用法
  python fetch_stock.py                       # 全部重抓
  python fetch_stock.py --add "CRWV, 2603 長榮" # 加進 tickers.csv,只抓新的那幾檔併入現有 data/
  python fetch_stock.py --only NVDA           # 只重抓某幾檔(併入現有 data/)
  python fetch_stock.py --mirror URL          # 不抓 Yahoo,從網站複製上一版
  python fetch_stock.py --dump CRWV           # 抓完把該檔 JSON 印到 log(除錯用)
資料來源:Yahoo Finance(yfinance)。僅供研究參考。
"""
import argparse
import datetime as dt
import json
import math
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIST = HERE / "tickers.csv"
OUT = HERE / "data"
EPOCH = dt.date(1970, 1, 1)
TW = dt.timezone(dt.timedelta(hours=8))
PEERS = 8
_PEER_CACHE = {}
PEER_OVERRIDE = {}   # tickers.csv 第三欄:自訂同業(以 | 分隔)
GROUP_OVERRIDE = {}  # tickers.csv 第四欄:族群代號(見 GROUPS)
_TR_CACHE = {}

# 各族群常態合理前瞻本益比(Forward P/E)區間;網頁 index.html 有同一份表與說明
GROUPS = {
    "saas": ("IC 設計 / 矽智財 / 軟體 SaaS", 25, 45),
    "foundry": ("先進晶圓代工 / 半導體設備與耗材", 18, 30),
    "ai": ("AI 伺服器 / 關鍵零組件", 15, 28),
    "mature": ("成熟電子代工 / PC 週邊 / 成熟製程", 10, 16),
    "staples": ("必需消費 / 食品 / 零售通路", 15, 22),
    "util": ("公用事業 / 電信", 12, 18),
    "fin": ("金融保險", 8, 15),
    "cyc": ("景氣循環股", 8, 15),
    "const": ("建材營造 / 資產股", 6, 15),
    "med": ("醫材 / 醫療通路", 15, 25),
    "bio": ("新藥研發", None, None),
    "platform": ("大型科技平台 / 網路服務(補充)", 20, 30),
}
IND_GROUP = [  # Yahoo 產業 → 族群(由上往下找第一個符合)
    (r"Software|Information Technology Services", "saas"),
    (r"Semiconductor Equipment|Semiconductor Materials", "foundry"),
    (r"Memory|Steel|Marine Shipping|Chemicals|Aluminum|Copper|Oil & Gas|Coal|Paper|Lumber|Airlines|Agricultural Inputs|Other Industrial Metals", "cyc"),
    (r"Semiconductors", "saas"),
    (r"Computer Hardware|Electronic Components|Communication Equipment|Electrical Equipment|Scientific & Technical", "ai"),
    (r"Consumer Electronics|Electronics & Computer Distribution|Auto Parts", "mature"),
    (r"Grocery|Packaged Foods|Beverages|Discount Stores|Household|Tobacco|Confectioners|Farm Products|Food Distribution|Pharmaceutical Retailers", "staples"),
    (r"Utilities|Telecom", "util"),
    (r"Bank|Insurance|Capital Markets|Credit Services|Asset Management|Financial", "fin"),
    (r"Building|Construction|Real Estate|REIT|Engineering", "const"),
    (r"Biotechnology|Drug Manufacturers - Specialty", "bio"),
    (r"Medical|Diagnostics|Health|Drug Manufacturers", "med"),
    (r"Internet|Entertainment|Auto Manufacturers|Advertising|Specialty Retail|Travel|Restaurants", "platform"),
]


def infer_group(sym, info):
    if sym in GROUP_OVERRIDE and GROUP_OVERRIDE[sym] in GROUPS:
        return GROUP_OVERRIDE[sym]
    ind = info.get("industry") or ""
    for pat, g in IND_GROUP:
        if re.search(pat, ind, re.I):
            return g
    return "mature" if info.get("sector") == "Technology" else "platform"


def translate(texts):
    """Google 翻譯(免金鑰端點)英翻繁中;失敗就回傳 None。已是中文的不翻。"""
    import requests
    out = []
    for s in texts:
        s = (s or "").strip()
        if not s or re.search(r"[\u4e00-\u9fff]", s):
            out.append(None)
            continue
        if s in _TR_CACHE:
            out.append(_TR_CACHE[s])
            continue
        zh = None
        for k in range(2):
            try:
                r = requests.post("https://translate.googleapis.com/translate_a/single",
                                  params={"client": "gtx", "sl": "auto", "tl": "zh-TW", "dt": "t"},
                                  data={"q": s}, timeout=20)
                if r.ok:
                    zh = "".join(seg[0] for seg in r.json()[0] if seg and seg[0])
                    break
            except Exception:  # noqa: BLE001
                time.sleep(2)
        _TR_CACHE[s] = zh
        out.append(zh)
        time.sleep(0.15)
    return out


# ---------------------------------------------------------------- 清單
def read_list():
    rows = []
    for line in LIST.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = [x.strip() for x in line.split(",")]
        rows.append((parts[0].upper(), parts[1] if len(parts) > 1 else ""))
        if len(parts) > 2 and parts[2]:
            PEER_OVERRIDE[parts[0].upper()] = [x.strip().upper() for x in parts[2].split("|") if x.strip()]
        if len(parts) > 3 and parts[3]:
            GROUP_OVERRIDE[parts[0].upper()] = parts[3].lower()
    return rows


def write_list(rows):
    head = [l for l in LIST.read_text(encoding="utf-8").splitlines() if l.lstrip().startswith("#")]
    def line(s, n):
        extra = ["|".join(PEER_OVERRIDE.get(s, [])), GROUP_OVERRIDE.get(s, "")]
        while extra and not extra[-1]:
            extra.pop()
        return ",".join([s, n] + extra)
    body = [line(s, n) for s, n in rows]
    LIST.write_text("\n".join(head + body) + "\n", encoding="utf-8")


def file_name(sym):
    return re.sub(r"[^A-Za-z0-9._-]", "_", sym) + ".json"


def code_of(sym):
    base, _, suf = sym.partition(".")
    return base if suf in ("", "TW", "TWO") else sym


def market_of(sym):
    return {"": "美股", "TW": "台股", "TWO": "台股"}.get(sym.partition(".")[2], "其他")


def parse_items(text):
    out = []
    for part in re.split(r"[,,;;\n]+", text or ""):
        part = part.strip()
        if part:
            s, _, n = part.partition(" ")
            out.append((s.strip().upper(), n.strip()))
    return out


# ---------------------------------------------------------------- 工具
def num(v):
    try:
        v = float(v)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


def r4(v, k=4):
    v = num(v)
    return None if v is None else round(v, k)


def row(df, *names):
    """從財報 DataFrame 取第一個存在的科目,回傳 {欄位日期: 值}。"""
    if df is None or getattr(df, "empty", True):
        return {}
    for n in names:
        if n in df.index:
            s = df.loc[n]
            return {c: num(v) for c, v in s.items()}
    return {}


def history(t):
    import pandas as pd
    h = t.history(period="3y", interval="1d", auto_adjust=False)
    if h is None or h.empty:
        return []
    h = h.dropna(subset=["Close"])
    idx = pd.DatetimeIndex(h.index).tz_localize(None).normalize()
    out = {}
    for d, (_, r) in zip(idx, h.iterrows()):
        out[(d.date() - EPOCH).days] = [r4(r["Open"]), r4(r["High"]), r4(r["Low"]), r4(r["Close"]), int(num(r["Volume"]) or 0)]
    return [[k] + v for k, v in sorted(out.items())]


def statements(t, quarterly, fx):
    inc = t.quarterly_income_stmt if quarterly else t.income_stmt
    cf = t.quarterly_cashflow if quarterly else t.cashflow
    items = {
        "rev": row(inc, "Total Revenue", "Operating Revenue"),
        "gp": row(inc, "Gross Profit"),
        "opi": row(inc, "Operating Income", "Total Operating Income As Reported"),
        "ebit": row(inc, "EBIT"),
        "ni": row(inc, "Net Income Common Stockholders", "Net Income"),
        "eps": row(inc, "Diluted EPS", "Basic EPS"),
        "ocf": row(cf, "Operating Cash Flow"),
        "capex": row(cf, "Capital Expenditure"),
        "fcf": row(cf, "Free Cash Flow"),
    }
    dates = sorted({d for v in items.values() for d in v}, reverse=True)
    out = []
    for d in dates[: (8 if quarterly else 5)]:
        rec = {"end": str(d)[:10]}
        for k, v in items.items():
            x = v.get(d)
            rec[k] = None if x is None else round(x * (1 if k == "eps" else fx), 4 if k == "eps" else 0)
        if rec["rev"] is None and rec["ni"] is None:
            continue
        out.append(rec)
    return sorted(out, key=lambda r: r["end"])


def balance(t, fx):
    bs = t.quarterly_balance_sheet
    if bs is None or bs.empty:
        bs = t.balance_sheet
    if bs is None or bs.empty:
        return {}
    col = bs.columns[0]
    get = lambda *n: next((num(bs.loc[x, col]) for x in n if x in bs.index and num(bs.loc[x, col]) is not None), None)
    out = {"asOf": str(col)[:10],
           "debt": get("Total Debt"),
           "cash": get("Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents"),
           "equity": get("Stockholders Equity", "Common Stock Equity"),
           "shares": get("Ordinary Shares Number", "Share Issued"),
           "leases": get("Capital Lease Obligations")}
    for k in ("debt", "cash", "equity", "leases"):
        if out[k] is not None:
            out[k] = round(out[k] * fx)
    return out


def estimates(t, fx_est):
    out = {}
    for key, attr in (("rev", "revenue_estimate"), ("eps", "earnings_estimate")):
        try:
            df = getattr(t, attr)
        except Exception:  # noqa: BLE001
            df = None
        if df is None or getattr(df, "empty", True):
            continue
        rows = []
        for per, r in df.iterrows():
            m = fx_est if key == "rev" else 1
            rows.append({"period": str(per), "avg": r4((num(r.get("avg")) or 0) * m, 2) if num(r.get("avg")) is not None else None,
                         "low": r4((num(r.get("low")) or 0) * m, 2) if num(r.get("low")) is not None else None,
                         "high": r4((num(r.get("high")) or 0) * m, 2) if num(r.get("high")) is not None else None,
                         "n": num(r.get("numberOfAnalysts")), "growth": r4(r.get("growth"))})
        out[key] = rows
    try:   # EPS 預估修正(現在 vs 7/30/90 天前)
        tr = t.eps_trend
        if tr is not None and not tr.empty:
            out["epsTrend"] = [{"period": str(p), "now": r4(r.get("current")), "d7": r4(r.get("7daysAgo")),
                                "d30": r4(r.get("30daysAgo")), "d90": r4(r.get("90daysAgo"))} for p, r in tr.iterrows()]
    except Exception:  # noqa: BLE001
        pass
    try:   # 長期成長率(LTG)
        ge = t.growth_estimates
        if ge is not None and "LTG" in ge.index:
            out["ltg"] = r4(ge.loc["LTG"].get("stockTrend"))
    except Exception:  # noqa: BLE001
        pass
    return out


def news(t):
    out = []
    try:
        items = t.news or []
    except Exception:  # noqa: BLE001
        items = []
    for it in items[:20]:
        c = it.get("content") or it
        title = c.get("title")
        if not title:
            continue
        url = (c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url") or c.get("link")
        pub = (c.get("provider") or {}).get("displayName") or c.get("publisher")
        ts = c.get("pubDate") or c.get("displayTime")
        if not ts and c.get("providerPublishTime"):
            ts = dt.datetime.fromtimestamp(c["providerPublishTime"], dt.timezone.utc).isoformat()
        out.append({"t": title, "pub": pub, "url": url, "ts": ts, "sum": re.sub(r"\s+", " ", c.get("summary") or "")[:400]})
    zh = translate([x["t"] for x in out] + [x["sum"] for x in out])
    for i, x in enumerate(out):
        x["tz"], x["sz"] = zh[i], zh[len(out) + i]
    return out


def peer_info(sym):
    import yfinance as yf
    if sym in _PEER_CACHE:
        return _PEER_CACHE[sym]
    try:
        i = yf.Ticker(sym).info or {}
    except Exception:  # noqa: BLE001
        i = {}
    rev, opm, ev = num(i.get("totalRevenue")), num(i.get("operatingMargins")), num(i.get("enterpriseValue"))
    ebit = rev * opm if rev and opm is not None else None
    rec = {"sym": sym, "name": i.get("shortName") or sym, "ccy": i.get("currency"),
           "mcap": num(i.get("marketCap")), "ev": ev,
           "evEbit": r4(ev / ebit, 2) if ev and ebit and ebit > 0 else None,
           "evEbitda": r4(i.get("enterpriseToEbitda"), 2), "evRev": r4(i.get("enterpriseToRevenue"), 2),
           "fpe": r4(i.get("forwardPE"), 2), "pe": r4(i.get("trailingPE"), 2),
           "opm": r4(opm), "gm": r4(i.get("grossMargins")), "revg": r4(i.get("revenueGrowth"))}
    _PEER_CACHE[sym] = rec
    time.sleep(0.3)
    return rec


def industry(info, self_sym):
    import yfinance as yf
    key = info.get("industryKey")
    out = {"key": key, "name": info.get("industry"), "sector": info.get("sector"), "peers": [], "custom": self_sym in PEER_OVERRIDE}
    if self_sym in PEER_OVERRIDE:
        out["peers"] = [peer_info(s) for s in PEER_OVERRIDE[self_sym]]
    if not key:
        return out
    try:
        ind = yf.Industry(key)
        ov = ind.overview or {}
        out["overview"] = {k: ov.get(k) for k in ("companies_count", "market_cap", "market_weight", "employee_count") if k in ov}
        if self_sym not in PEER_OVERRIDE:
            top = ind.top_companies
            syms = [s for s in (list(top.index) if top is not None else []) if s.upper() != self_sym.upper()][:PEERS]
            out["peers"] = [peer_info(s) for s in syms]
    except Exception as e:  # noqa: BLE001
        print(f"  [{self_sym}] 產業資料失敗:{e}", flush=True)
    return out


def fx_rate(frm, to):
    import yfinance as yf
    if not frm or not to or frm == to:
        return 1.0
    try:
        h = yf.Ticker(f"{frm}{to}=X").history(period="5d")
        return float(h["Close"].dropna().iloc[-1])
    except Exception:  # noqa: BLE001
        return 1.0


# ---------------------------------------------------------------- 單檔
def fetch_one(sym, name):
    import yfinance as yf
    t = yf.Ticker(sym)
    px = history(t)
    if len(px) < 30:
        raise RuntimeError("價量資料不足")
    try:
        info = t.info or {}
    except Exception:  # noqa: BLE001
        info = {}
    ccy, fin_ccy = info.get("currency") or "", info.get("financialCurrency") or info.get("currency") or ""
    fx = fx_rate(fin_ccy, ccy)          # 財報幣別 → 報價幣別(例:TSM 財報 TWD、股價 USD)
    annual = statements(t, False, fx)
    quarterly = statements(t, True, fx)
    bs = balance(t, fx)
    # 預估值的幣別:跟最近一年營收比,量級接近財報幣別就換算
    fx_est = 1.0
    try:
        re_df = t.revenue_estimate
        est0 = num(re_df.loc["0y", "avg"]) if re_df is not None and "0y" in re_df.index else None
        last = next((a["rev"] for a in reversed(annual) if a["rev"]), None)
        if est0 and last and fx != 1.0 and 0.4 < est0 / (last / fx) < 4:
            fx_est = fx
    except Exception:  # noqa: BLE001
        pass
    est = estimates(t, fx_est)
    try:
        pt = t.analyst_price_targets or {}
    except Exception:  # noqa: BLE001
        pt = {}
    rec = {}
    try:
        rs = t.recommendations_summary
        if rs is not None and not rs.empty:
            r0 = rs.iloc[0]
            rec = {k: int(num(r0.get(k)) or 0) for k in ("strongBuy", "buy", "hold", "sell", "strongSell")}
    except Exception:  # noqa: BLE001
        pass
    q = {
        "price": num(info.get("currentPrice") or info.get("regularMarketPrice")) or px[-1][4],
        "mcap": num(info.get("marketCap")), "ev": num(info.get("enterpriseValue")),
        "shares": num(info.get("sharesOutstanding")) or num(info.get("impliedSharesOutstanding")) or bs.get("shares"),
        "beta": r4(info.get("beta"), 2), "pe": r4(info.get("trailingPE"), 2), "fpe": r4(info.get("forwardPE"), 2),
        "pb": r4(info.get("priceToBook"), 2), "ps": r4(info.get("priceToSalesTrailing12Months"), 2),
        "evEbitda": r4(info.get("enterpriseToEbitda"), 2), "evRev": r4(info.get("enterpriseToRevenue"), 2),
        "div": r4(info.get("dividendYield")), "roe": r4(info.get("returnOnEquity")), "roa": r4(info.get("returnOnAssets")),
        "gm": r4(info.get("grossMargins")), "opm": r4(info.get("operatingMargins")), "npm": r4(info.get("profitMargins")),
        "revg": r4(info.get("revenueGrowth")), "epsg": r4(info.get("earningsGrowth")),
        "de": r4(info.get("debtToEquity"), 2), "cr": r4(info.get("currentRatio"), 2),
        "hi52": num(info.get("fiftyTwoWeekHigh")), "lo52": num(info.get("fiftyTwoWeekLow")),
        "inst": r4(info.get("heldPercentInstitutions")), "insider": r4(info.get("heldPercentInsiders")),
        "short": r4(info.get("shortPercentOfFloat")), "shortRatio": r4(info.get("shortRatio"), 2),
        "teps": r4(info.get("trailingEps"), 3), "feps": r4(info.get("forwardEps"), 3),
        "earnDate": info.get("earningsTimestamp"),
    }
    if q["shares"] and q["price"] and not q["mcap"]:
        q["mcap"] = q["shares"] * q["price"]
    return {
        "symbol": sym, "code": code_of(sym), "name": name or info.get("shortName") or sym,
        "nameEn": info.get("longName") or info.get("shortName"), "mkt": market_of(sym),
        "ccy": ccy, "finCcy": fin_ccy, "fx": round(fx, 6),
        "updated": dt.datetime.now(TW).strftime("%Y-%m-%d %H:%M"), "usd": round(fx_rate(ccy, "USD"), 6) if ccy else 1.0,
        "profile": {"sector": info.get("sector"), "industry": info.get("industry"), "country": info.get("country"),
                    "employees": info.get("fullTimeEmployees"), "website": info.get("website"),
                    "summary": (info.get("longBusinessSummary") or "")[:1500]},
        "quote": q, "bs": bs, "annual": annual, "quarterly": quarterly, "est": est,
        "targets": {k: num(pt.get(k)) for k in ("current", "mean", "median", "high", "low")} | {"n": num(info.get("numberOfAnalystOpinions"))},
        "rec": rec, "recKey": info.get("recommendationKey"),
        "industry": industry(info, sym), "news": news(t), "ohlcv": px, "group": infer_group(sym, info),
    }


def summary_row(d):
    q, px = d["quote"], d["ohlcv"]
    last, prev = px[-1][4], px[-2][4] if len(px) > 1 else None
    nd = (d["bs"].get("debt") or 0) - (d["bs"].get("cash") or 0) if d["bs"] else None
    ev = (q["mcap"] + nd) if q.get("mcap") is not None and nd is not None else q.get("ev")
    ebit_ttm = sum(x["opi"] for x in d["quarterly"][-4:] if x.get("opi") is not None) if len(d["quarterly"]) >= 4 else None
    peers = [p["evEbit"] for p in d["industry"].get("peers", []) if p.get("evEbit") and 0 < p["evEbit"] < 200]
    peers.sort()
    med = peers[len(peers) // 2] if peers else None
    rc = d["rec"]; tot = sum(rc.values()) if rc else 0
    tgt = d["targets"].get("mean")
    e1 = next((r["avg"] for r in d["est"].get("eps", []) if r["period"] == "+1y"), None)
    fpe1 = r4(last / e1, 2) if e1 and e1 > 0 else None
    g = GROUPS.get(d.get("group"), (None, None, None))
    pos = None if fpe1 is None or g[1] is None else ("低於" if fpe1 < g[1] else "高於" if fpe1 > g[2] else "區間內")
    return {"group": d.get("group"), "fpe1": fpe1, "fairLo": g[1], "fairHi": g[2], "pos": pos,"symbol": d["symbol"], "code": d["code"], "name": d["name"], "mkt": d["mkt"], "ccy": d["ccy"],
            "file": file_name(d["symbol"]), "price": last, "chg": r4(last / prev - 1) if prev else None,
            "mcap": q.get("mcap"), "mcapUsd": q["mcap"] * d.get("usd", 1.0) if q.get("mcap") else None, "evEbit": r4(ev / ebit_ttm, 2) if ev and ebit_ttm and ebit_ttm > 0 else None,
            "peerEvEbit": med, "fpe": q.get("fpe"), "tgt": tgt, "upside": r4(tgt / last - 1) if tgt and last else None,
            "buyPct": r4((rc.get("strongBuy", 0) + rc.get("buy", 0)) / tot) if tot else None,
            "industry": d["industry"].get("name"), "sector": d["industry"].get("sector")}


def resolve(code):
    import yfinance as yf
    code = code.strip().upper()
    cands = [code + ".TW", code + ".TWO"] if re.fullmatch(r"\d{4,6}[A-Z]?", code) else [code]
    for s in cands:
        try:
            if not yf.Ticker(s).history(period="1mo").empty:
                return s
        except Exception:  # noqa: BLE001
            pass
    return None


def mirror(url):
    import requests
    from concurrent.futures import ThreadPoolExecutor
    url = url.rstrip("/") + "/data/"
    idx = requests.get(url + "index.json", timeout=30)
    idx.raise_for_status()
    OUT.mkdir(exist_ok=True)
    (OUT / "index.json").write_bytes(idx.content)

    def one(f):
        r = requests.get(url + f, timeout=30)
        r.raise_for_status()
        (OUT / f).write_bytes(r.content)
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(one, [t["file"] for t in idx.json()["tickers"]]))
    print(f"[stock] 已從 {url} 複製 {len(idx.json()['tickers'])} 檔", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--add", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--mirror", default="")
    ap.add_argument("--prev", default="", help="--add / --only 時,本機沒有 data/ 就先從這個網址複製")
    ap.add_argument("--dump", default="")
    a = ap.parse_args()
    if a.mirror:
        return mirror(a.mirror)

    rows = read_list()
    targets = None
    if a.add:
        have = {s for s, _ in rows}
        bad, targets = [], []
        for s, n in parse_items(a.add):
            sym = resolve(s)
            if not sym:
                print(f"::error::{s} 在 Yahoo 找不到資料", flush=True)
                bad.append(s)
                continue
            if sym not in have:
                rows.append((sym, n)); have.add(sym)
            elif n:
                rows = [(x, n if x == sym else y) for x, y in rows]
            targets.append(sym)
        if bad:
            sys.exit(f"[stock] 找不到:{', '.join(bad)}")
        write_list(rows)
    elif a.only:
        want = {s for s, _ in parse_items(a.only)}
        targets = [s for s, _ in rows if s in want or code_of(s) in want]

    if targets is not None and not (OUT / "index.json").exists() and a.prev:
        try:
            mirror(a.prev)
        except Exception as e:  # noqa: BLE001
            print(f"[stock] 無法複製上一版:{e}", flush=True)

    OUT.mkdir(exist_ok=True)
    old = {}
    if (OUT / "index.json").exists():
        old = {t["symbol"]: t for t in json.loads((OUT / "index.json").read_text(encoding="utf-8"))["tickers"]}
    names = dict(rows)
    todo = targets if targets is not None else [s for s, _ in rows]
    index, fail = dict(old), []
    dumps = {s for s, _ in parse_items(a.dump)}
    for k, s in enumerate(todo, 1):
        try:
            d = fetch_one(s, names.get(s))
            (OUT / file_name(s)).write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
            index[s] = summary_row(d)
            print(f"[stock] {k}/{len(todo)} {s} OK(財報 {len(d['annual'])} 年、同業 {len(d['industry']['peers'])}、新聞 {len(d['news'])})", flush=True)
            if s in dumps or code_of(s) in dumps:
                print("DUMP_BEGIN" + json.dumps(d, ensure_ascii=False, default=str) + "DUMP_END", flush=True)
        except Exception as e:  # noqa: BLE001
            fail.append(s)
            print(f"::warning::{s} 失敗:{e}", flush=True)
        time.sleep(0.5)
    keep = {s for s, _ in rows}
    tickers = [index[s] for s, _ in rows if s in index and s in keep]
    if not tickers or (targets is None and len(fail) > len(todo) * 0.5):
        sys.exit("[stock] 大多數標的失敗,這次不更新")
    (OUT / "index.json").write_text(json.dumps(
        {"updated": dt.datetime.now(TW).strftime("%Y-%m-%d %H:%M"), "tickers": tickers},
        ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
    print(f"[stock] 完成 {len(todo) - len(fail)}/{len(todo)},清單共 {len(tickers)} 檔", flush=True)
    if dumps:
        print("DUMPIDX_BEGIN" + (OUT / "index.json").read_text(encoding="utf-8") + "DUMPIDX_END", flush=True)


if __name__ == "__main__":
    main()
