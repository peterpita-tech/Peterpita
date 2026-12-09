"""個股分析頁:抓 tickers.csv 每檔的價量、基本面、分析師預估、同業與新聞,存成 data/*.json。

用法
  python fetch_stock.py                       # 全部重抓
  python fetch_stock.py --add "CRWV, 2603 長榮" # 加進 tickers.csv,只抓新的那幾檔併入現有 data/
  python fetch_stock.py --only NVDA           # 只重抓某幾檔(併入現有 data/)
  python fetch_stock.py --mirror URL          # 不抓 Yahoo,從網站複製上一版
  python fetch_stock.py --dump CRWV           # 抓完把該檔 JSON 印到 log(除錯用)
  python fetch_stock.py --plan 20 --market all # 排全部美股(市值 ≥ 10 億美元)+台股上市櫃清單,分 20 份
  python fetch_stock.py --shard 3/20          # 抓第 3 份
  python fetch_stock.py --merge               # 重算同業、寫 index.json
資料來源:Yahoo Finance(yfinance)。僅供研究參考。
"""
import argparse
import datetime as dt
import json
import math
import os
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


def _tr_one(s):
    import requests
    for k in range(3):
        try:
            r = requests.post("https://translate.googleapis.com/translate_a/single",
                              params={"client": "gtx", "sl": "auto", "tl": "zh-TW", "dt": "t"},
                              data={"q": s}, timeout=25)
            if r.ok:
                return "".join(seg[0] for seg in r.json()[0] if seg and seg[0])
            time.sleep(2 + 3 * k)
        except Exception:  # noqa: BLE001
            time.sleep(2 + 3 * k)
    return None


def translate(texts):
    """Google 翻譯(免金鑰端點)英翻繁中;一檔的標題與摘要合成一次請求,對不齊才逐句翻。失敗回傳 None。"""
    texts = [re.sub(r"\s+", " ", t or "").strip() for t in texts]
    need = [s for s in dict.fromkeys(texts) if s and s not in _TR_CACHE and not re.search(r"[\u4e00-\u9fff]", s)]
    for k in range(0, len(need), 25):
        part = need[k:k + 25]
        res = _tr_one("\n".join(part))
        lines = [x.strip() for x in (res or "").split("\n") if x.strip()]
        if len(lines) == len(part):
            _TR_CACHE.update(zip(part, lines))
        else:
            for x in part:
                _TR_CACHE[x] = _tr_one(x)
                time.sleep(0.15)
        time.sleep(0.3)
    return [None if (not s or re.search(r"[\u4e00-\u9fff]", s)) else _TR_CACHE.get(s) for s in texts]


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
    for it in items[:15]:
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


def news_google(q):
    """Google News RSS(繁中):台股在 Yahoo 幾乎沒有新聞,用中文名搜尋近一個月的新聞。"""
    import email.utils
    import requests
    import xml.etree.ElementTree as ET
    out = []
    try:
        r = requests.get("https://news.google.com/rss/search", params={"q": f"{q} when:30d", "hl": "zh-TW", "gl": "TW", "ceid": "TW:zh-Hant"},
                         headers=UA, timeout=20)
        if not r.ok:
            return out
        for it in ET.fromstring(r.content).iter("item"):
            title = (it.findtext("title") or "").strip()
            src = (it.findtext("source") or "").strip()
            if src and title.endswith(" - " + src):
                title = title[: -len(src) - 3]
            try:
                ts = email.utils.parsedate_to_datetime(it.findtext("pubDate")).isoformat()
            except Exception:  # noqa: BLE001
                ts = None
            if title:
                out.append({"t": title, "pub": src, "url": it.findtext("link"), "ts": ts, "sum": ""})
            if len(out) >= 12:
                break
    except Exception as e:  # noqa: BLE001
        print(f"  Google 新聞失敗:{e}", flush=True)
    out.sort(key=lambda x: x["ts"] or "", reverse=True)
    return out


# ---------- 營運消息:官方月營收(台股)、評等變化與財報驚喜(Yahoo)
_REV_TW = None
_REV_LOCK = __import__("threading").Lock()


def _pick(row, *pats):
    """依欄名關鍵字取值(證交所與櫃買中心的欄名寫法不同)。"""
    for k, v in row.items():
        kk = str(k).replace(" ", "")
        if all(p in kk for p in pats):
            return v
    return None


def _f(v):
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def tw_revenue_all():
    """證交所 / 櫃買中心「每月營業收入彙總表」,一次抓全部公司最新月份(千元)。"""
    global _REV_TW
    with _REV_LOCK:
        if _REV_TW is not None:
            return _REV_TW
        out = {}
        for url in ("https://openapi.twse.com.tw/v1/opendata/t187ap05_L",
                    "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O"):
            r = _get(url)
            rows = []
            try:
                rows = r.json() if r is not None else []
            except Exception:  # noqa: BLE001
                rows = []
            if rows:
                print(f"[stock] 月營收 {url.split('/')[-1]} {len(rows)} 筆,欄位:{list(rows[0].keys())[:14]}", flush=True)
            for x in rows:
                code = str(_pick(x, "公司代號") or _pick(x, "CompanyCode") or _pick(x, "SecuritiesCompanyCode") or "").strip()
                ym = str(_pick(x, "資料年月") or _pick(x, "DataYearMonth") or "").strip()
                cur = _f(_pick(x, "當月營收") or _pick(x, "Revenue", "CurrentMonth"))
                if not code or cur is None:
                    continue
                y, m = (int(ym[:-2]), int(ym[-2:])) if re.fullmatch(r"\d{4,5}", ym) else (None, None)
                if y and y < 1911:
                    y += 1911
                out[code] = {
                    "ym": f"{y}-{m:02d}" if y else ym, "rev": cur,
                    "prev": _f(_pick(x, "上月營收")), "ly": _f(_pick(x, "去年當月營收")),
                    "mom": _f(_pick(x, "上月比較增減")), "yoy": _f(_pick(x, "去年同月增減")),
                    "cum": _f(_pick(x, "當月累計營收")), "cumYoy": _f(_pick(x, "前期比較增減")),
                    "note": (str(_pick(x, "備註") or "").strip() or None),
                }
        print(f"[stock] 月營收共 {len(out)} 家", flush=True)
        _REV_TW = out
        return out


def rating_changes(t, days=45):
    """近期分析師評等與目標價變化(只統計,不存券商名稱)。"""
    try:
        df = t.upgrades_downgrades
    except Exception:  # noqa: BLE001
        return {}
    if df is None or getattr(df, "empty", True):
        return {}
    try:
        df = df.copy()
        idx = df.index.tz_localize(None) if getattr(df.index, "tz", None) is not None else df.index
        df.index = idx
        df = df[df.index >= dt.datetime.now() - dt.timedelta(days=days)].sort_index(ascending=False)
    except Exception:  # noqa: BLE001
        return {}
    act = df["Action"].astype(str).str.lower() if "Action" in df else None
    pta = df["priceTargetAction"].astype(str).str.lower() if "priceTargetAction" in df else None
    out = {"days": days, "n": int(len(df)),
           "up": int((act == "up").sum()) if act is not None else 0,
           "down": int((act == "down").sum()) if act is not None else 0,
           "init": int((act == "init").sum()) if act is not None else 0,
           "ptUp": int(pta.str.startswith("raise").sum()) if pta is not None else 0,
           "ptDown": int(pta.str.startswith("lower").sum()) if pta is not None else 0}
    chg = []
    if {"currentPriceTarget", "priorPriceTarget"} <= set(df.columns):
        for c, p in zip(df["currentPriceTarget"], df["priorPriceTarget"]):
            c, p = num(c), num(p)
            if c and p and p > 0:
                chg.append(c / p - 1)
    out["ptChg"] = r4(sum(chg) / len(chg)) if chg else None
    out["items"] = [{"d": str(i.date()), "a": str(r.get("Action") or ""), "to": str(r.get("ToGrade") or ""),
                     "from": str(r.get("FromGrade") or ""), "pt": num(r.get("currentPriceTarget")),
                     "ptPrior": num(r.get("priorPriceTarget"))} for i, r in df.head(8).iterrows()]
    return out


def earnings_hist(t, fx=1.0):
    """最近幾季 EPS 實際 vs 預估(財報驚喜)。"""
    try:
        df = t.earnings_history
    except Exception:  # noqa: BLE001
        return []
    if df is None or getattr(df, "empty", True):
        return []
    out = []
    for i, r in df.tail(4).iterrows():
        a, e = num(r.get("epsActual")), num(r.get("epsEstimate"))
        out.append({"q": str(getattr(i, "date", lambda: i)()), "act": r4(a * fx if a is not None else None, 3),
                    "est": r4(e * fx if e is not None else None, 3), "surp": r4(num(r.get("surprisePercent")))})
    return out


# ---------- 新聞事件:把同一事件的新聞歸在一起,依重要性挑出前幾件
_KEY = re.compile(r"營收|財測|展望|法說|目標價|評等|調升|調降|EPS|每股|毛利|獲利|訂單|擴產|產能|漲價|併購|收購|裁員|罰|訴訟|調查|審查|禁令|關稅|"
                  r"earnings|revenue|guidance|outlook|forecast|target|upgrade|downgrade|margin|profit|orders?|capacity|"
                  r"acqui|merger|layoff|lawsuit|probe|investigation|tariff|ban|recall|beat|miss", re.I)
_TIER = re.compile(r"Reuters|Bloomberg|CNBC|Wall Street Journal|WSJ|Financial Times|Barron|MarketWatch|Associated Press|"
                   r"經濟日報|工商時報|中央社|聯合新聞網|自由時報|鉅亨|MoneyDJ|財訊|商業周刊|天下", re.I)


_FLUFF = re.compile(r"years? ago|\$1,000|\$10,000|should you buy|better buy|smarter buy|prediction:|is it (too late|a buy)|stocks? to buy|"
                    r"dividend.*stocks|millionaire|buy and hold|forever|here'?s why|top \d+ |\d+ (ai|tech|growth) stocks|"
                    r"年前的|值得買|更明智|穩賺|存股", re.I)
_LOW = re.compile(r"Motley Fool|24/7 Wall|TIKR|Simply Wall|Zacks|InvestorPlace|Benzinga|GuruFocus|Insider Monkey|Seeking Alpha", re.I)


def _grams(s):
    s = re.sub(r"[\s\W_]+", "", (s or "").lower())
    return {s[i:i + 2] for i in range(len(s) - 1)}


def news_events(items, names, k=3):
    if not items:
        return []
    now = dt.datetime.now(dt.timezone.utc)
    names = [n.lower() for n in names if n and len(n) >= 2]
    clusters = []
    for it in items:
        g = _grams(it.get("tz") or it.get("t"))
        for c in clusters:
            if g and len(g & c["g"]) / max(1, len(g | c["g"])) >= 0.3:
                c["items"].append(it)
                c["g"] |= g
                break
        else:
            clusters.append({"g": g, "items": [it]})
    out = []
    for c in clusters:
        lead = max(c["items"], key=lambda x: (bool(_TIER.search(x.get("pub") or "")), len(x.get("sz") or x.get("sum") or "")))
        title = lead.get("tz") or lead["t"]
        text = f"{lead['t']} {title} {lead.get('sum') or ''}"
        sc = 1.5 * (len(c["items"]) - 1)
        sc += 2 if _KEY.search(text) else 0
        sc += 1 if re.search(r"\d", title) else 0
        sc += 1 if any(_TIER.search(x.get("pub") or "") for x in c["items"]) else 0
        sc += 2 if any(n in text.lower() for n in names) else -1
        sc -= 4 if _FLUFF.search(f"{lead['t']} {title}") else 0
        sc -= 1 if _LOW.search(lead.get("pub") or "") else 0
        try:
            age = (now - dt.datetime.fromisoformat(str(lead.get("ts")).replace("Z", "+00:00"))).days
            sc += 2 if age <= 3 else 1 if age <= 7 else 0
        except Exception:  # noqa: BLE001
            pass
        s = re.split(r"(?<=[。！？!?])", (lead.get("sz") or "").strip())[0][:120]
        out.append({"t": title, "s": s, "pub": lead.get("pub"), "ts": lead.get("ts"), "url": lead.get("url"),
                    "n": len(c["items"]), "score": round(sc, 1)})
    out.sort(key=lambda x: (x["score"], str(x["ts"] or "")), reverse=True)
    return out[:k]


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


_IND_CACHE = {}
LITE = False  # 全市場模式:同業不逐檔查 Yahoo,改在 --merge 時從全市場資料自己算


def industry(info, self_sym):
    import yfinance as yf
    key = info.get("industryKey")
    out = {"key": key, "name": info.get("industry"), "sector": info.get("sector"), "peers": [], "custom": self_sym in PEER_OVERRIDE}
    if self_sym in PEER_OVERRIDE:
        out["peers"] = [peer_info(s) for s in PEER_OVERRIDE[self_sym]]
    if not key:
        return out
    try:
        if key not in _IND_CACHE:
            ind = yf.Industry(key)
            ov = ind.overview or {}
            top = None if LITE else ind.top_companies
            _IND_CACHE[key] = ({k: ov.get(k) for k in ("companies_count", "market_cap", "market_weight", "employee_count") if k in ov},
                               list(top.index) if top is not None else [])
        out["overview"], top = _IND_CACHE[key]
        if self_sym not in PEER_OVERRIDE and not LITE:
            syms = [s for s in top if s.upper() != self_sym.upper()][:PEERS]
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
    nws = news(t)
    if len(nws) < 3 and sym.endswith((".TW", ".TWO")):
        nm = re.sub(r"[-*]?(KY|DR)$", "", (name or info.get("shortName") or code_of(sym)).strip())
        g = news_google(f"{nm} {code_of(sym)}") or news_google(nm)
        nws = g or nws
    for x in nws:
        x.setdefault("tz", x["t"])
        x.setdefault("sz", x.get("sum") or "")
    ops = {"ratings": rating_changes(t), "surprise": earnings_hist(t, fx)}
    if sym.endswith((".TW", ".TWO")):
        ops["monthly"] = tw_revenue_all().get(code_of(sym))
    nm0 = name or info.get("shortName") or ""
    events = news_events(nws, [nm0, re.sub(r"[-*]?(KY|DR)$", "", nm0), code_of(sym), sym.split(".")[0],
                               (info.get("shortName") or "").split(" ")[0]])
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
        "industry": industry(info, sym), "news": nws, "events": events, "ops": ops, "ohlcv": px, "group": infer_group(sym, info),
    }


# ---------- 自選清單:用 Claude 讀新聞與營運數據,寫成報告用的重點摘要
AI_MODEL = os.environ.get("STOCK_AI_MODEL") or "claude-opus-5-5"
AI_SYSTEM = """你是台灣的股票研究員,替投資人撰寫個股評論的「近期新聞重點」與「營運消息」。
寫作規範:
- 繁體中文、書面語、研究評論口吻;主詞用「我們」,稱讀者為「投資人」。
- 內文不寫任何券商、投顧或研究機構名稱,改用「市場共識」「分析師」「外資」等中性主詞;公司本身與客戶、競爭者可以提名。
- 不用「看」「盯」表示觀察(改用「關注」「觀察」),不用「得」字、「很」、「不是…而是」、「必然」「勢必」。
- 區分「事件衝擊信心」與「實際衝擊基本面」;沒有證據的推論不寫。
- 只根據提供的新聞與數據撰寫,不補充外部資訊;數字照原資料,不自行推算未提供的數字。
- 預估與判讀結尾加註「(非預測或保證)」。"""

AI_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["headline", "tone", "events", "news", "ops", "view"],
    "properties": {
        "headline": {"type": "string", "description": "報告標題的論點,18–30 字,含一個數字"},
        "tone": {"type": "string", "enum": ["偏多", "中性", "偏空"]},
        "events": {"type": "array", "description": "近期最重要的 2–3 件事", "items": {
            "type": "object", "additionalProperties": False, "required": ["h", "p", "tone"],
            "properties": {"h": {"type": "string", "description": "事件標題,12–22 字"},
                           "p": {"type": "string", "description": "事件與影響,40–70 字"},
                           "tone": {"type": "string", "enum": ["利多", "中性", "利空"]}}}},
        "news": {"type": "string", "description": "近期新聞重點段落,70–95 字,最後一句為判斷"},
        "ops": {"type": "string", "description": "營運消息與目標價段落(月營收、財報、評等與預估修正、分析師目標價),70–95 字,最後一句為判斷"},
        "view": {"type": "string", "description": "一句話結論,30–50 字,結尾(非預測或保證)"},
    },
}


def _ai_input(d):
    q, t, est = d.get("quote") or {}, d.get("targets") or {}, d.get("est") or {}
    lines = [f"公司:{d['name']}({d['code']},{d['mkt']}),{(d.get('profile') or {}).get('industry') or ''}",
             f"資料時間:{d.get('updated')};收盤價 {q.get('price')} {d.get('ccy')};52 週高低 {q.get('hi52')} / {q.get('lo52')}",
             f"前瞻本益比 {q.get('fpe')};近四季 EPS {q.get('teps')};預估 EPS(下一年度){q.get('feps')}",
             f"分析師目標價:均值 {t.get('mean')}、中位數 {t.get('median')}、區間 {t.get('low')}–{t.get('high')}、{t.get('n')} 位;評等 {json.dumps(d.get('rec') or {}, ensure_ascii=False)}"]
    for p in est.get("epsTrend") or []:
        lines.append(f"EPS 預估修正({p['period']}):最新 {p.get('now')}、7 天前 {p.get('d7')}、30 天前 {p.get('d30')}、90 天前 {p.get('d90')}")
    for p in est.get("rev") or []:
        lines.append(f"營收預估({p['period']}):{p.get('avg')},成長 {p.get('growth')}")
    qs = (d.get("quarterly") or [])[-4:]
    for x in qs:
        gm = x["gp"] / x["rev"] if x.get("gp") and x.get("rev") else None
        lines.append(f"季報 {x['end']}:營收 {x.get('rev')}、毛利率 {round(gm * 100, 1) if gm else None}%、淨利 {x.get('ni')}")
    ops = d.get("ops") or {}
    if ops.get("monthly"):
        lines.append("官方月營收(千元):" + json.dumps(ops["monthly"], ensure_ascii=False))
    if ops.get("ratings"):
        r = {k: v for k, v in ops["ratings"].items() if k != "items"}
        lines.append("近 45 日評等與目標價變化:" + json.dumps(r, ensure_ascii=False))
    if ops.get("surprise"):
        lines.append("近幾季 EPS 實際 vs 預估:" + json.dumps(ops["surprise"], ensure_ascii=False))
    lines.append("\n近期新聞(新到舊):")
    for n in (d.get("news") or [])[:15]:
        lines.append(f"- [{(n.get('ts') or '')[:10]}|{n.get('pub')}] {n.get('t')}|{n.get('tz') or ''}|{n.get('sum') or ''}")
    return "\n".join(lines)


def ai_summaries(only=None):
    """自選清單裡今天更新過、還沒有今天摘要的個股,請 Claude 寫摘要存進 d['ai']。"""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("[stock] 沒有設定 ANTHROPIC_API_KEY,略過 AI 摘要", flush=True)
        return
    import anthropic
    client = anthropic.Anthropic()
    today = dt.datetime.now(TW).strftime("%Y-%m-%d")
    watch = [s for s, _ in read_list()] if not only else only
    done = 0
    for s in watch:
        f = OUT / file_name(s)
        if not f.exists():
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if not str(d.get("updated", "")).startswith(today) or (d.get("ai") or {}).get("date") == today:
            continue
        try:
            resp = client.beta.messages.create(
                model=AI_MODEL, max_tokens=4000,
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": AI_SCHEMA}},
                system=AI_SYSTEM,
                messages=[{"role": "user", "content": _ai_input(d)}],
            )
        except anthropic.RateLimitError:
            print(f"  {s} AI 摘要:超過速率限制,略過", flush=True)
            continue
        except anthropic.APIStatusError as e:
            print(f"  {s} AI 摘要失敗({e.status_code}):{str(e.message)[:120]}", flush=True)
            continue
        except anthropic.APIConnectionError as e:
            print(f"  {s} AI 摘要連線失敗:{e}", flush=True)
            continue
        if resp.stop_reason in ("refusal", "max_tokens"):
            print(f"  {s} AI 摘要未完成({resp.stop_reason})", flush=True)
            continue
        text = next((b.text for b in resp.content if b.type == "text"), "")
        try:
            out = json.loads(text)
        except json.JSONDecodeError:
            print(f"  {s} AI 摘要格式錯誤", flush=True)
            continue
        d["ai"] = out | {"date": today, "model": resp.model}
        f.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
        done += 1
        print(f"  {s} AI 摘要完成:{out['headline']}(輸入 {resp.usage.input_tokens}、輸出 {resp.usage.output_tokens} tokens)", flush=True)
    print(f"[stock] AI 摘要 {done} 檔", flush=True)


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
            "industry": d["industry"].get("name"), "sector": d["industry"].get("sector"),
            "nameEn": d.get("nameEn"), "pe": q.get("pe"), "pb": q.get("pb"), "evEbitda": q.get("evEbitda"),
            "evRev": q.get("evRev"), "opm": q.get("opm"), "gm": q.get("gm"), "revg": q.get("revg"),
            "ev": ev, "last": px[-1][0]}


def peer_rec(r):
    """index 列 → 個股頁同業表的一列(跟 peer_info 同欄位)。"""
    return {"sym": r["symbol"], "name": r["name"], "ccy": r["ccy"], "mcap": r.get("mcap"), "ev": r.get("ev"),
            "evEbit": r.get("evEbit"), "evEbitda": r.get("evEbitda"), "evRev": r.get("evRev"),
            "fpe": r.get("fpe1") or r.get("fpe"), "pe": r.get("pe"), "opm": r.get("opm"), "gm": r.get("gm"), "revg": r.get("revg")}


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
        for k in range(3):
            try:
                r = requests.get(url + f, timeout=30)
                r.raise_for_status()
                (OUT / f).write_bytes(r.content)
                return
            except Exception:  # noqa: BLE001
                time.sleep(2)
    with ThreadPoolExecutor(16) as ex:
        list(ex.map(one, [t["file"] for t in idx.json()["tickers"]]))
    print(f"[stock] 已從 {url} 複製 {len(idx.json()['tickers'])} 檔", flush=True)


# ---------------------------------------------------------------- 全市場清單
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
US_MIN_CAP = 1e9      # 美股:市值 10 億美元以上
_SUFFIX = re.compile(r"\s+(Common Stock|Ordinary Shares?|Class [A-C] (Common Stock|Ordinary Shares?|Shares?)|American Depositary Shares?.*|"
                     r"Depositary Shares?.*|Common Shares?|Shares of Beneficial Interest|New|Inc\.? Common Stock)$", re.I)


def _get(url, **kw):
    import requests
    for k in range(3):
        try:
            r = requests.get(url, headers={**UA, "Accept": "application/json, text/plain, */*"}, timeout=40, **kw)
            r.raise_for_status()
            return r
        except Exception as e:  # noqa: BLE001
            print(f"  {url} 失敗({e}),重試", flush=True)
            time.sleep(5 * (k + 1))
    return None


def universe_tw():
    out = []
    r = _get("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL")
    for x in (r.json() if r is not None else []):
        c, n = str(x.get("Code", "")).strip(), str(x.get("Name", "")).strip()
        if re.fullmatch(r"[1-9]\d{3}", c):
            out.append((c + ".TW", n))
    n1 = len(out)
    r = _get("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes")
    for x in (r.json() if r is not None else []):
        c, n = str(x.get("SecuritiesCompanyCode", "")).strip(), str(x.get("CompanyName", "")).strip()
        if re.fullmatch(r"[1-9]\d{3}", c):
            out.append((c + ".TWO", n))
    print(f"[stock] 台股 上市 {n1} 檔、上櫃 {len(out) - n1} 檔", flush=True)
    if n1 == 0:
        print("::warning::上市股票清單抓取失敗", flush=True)
    return out


def universe_us():
    out, seen = [], set()
    for ex in ("nasdaq", "nyse", "amex"):
        r = _get("https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=10000&offset=0"
                 f"&exchange={ex}&download=true")
        if r is None:
            print(f"::warning::Nasdaq screener({ex})抓取失敗", flush=True)
            continue
        n0 = len(out)
        for x in r.json()["data"]["rows"]:
            s, n = (x.get("symbol") or "").strip().upper().replace("/", "-"), (x.get("name") or "").strip()
            try:
                cap = float(x.get("marketCap") or 0)
            except ValueError:
                cap = 0
            if (cap >= US_MIN_CAP and re.fullmatch(r"[A-Z][A-Z0-9-]{0,6}", s) and s not in seen
                    and not re.search(r"warrant|right|unit|preferred|notes? due|debenture|%", n, re.I)):
                seen.add(s)
                out.append((s, _SUFFIX.sub("", _SUFFIX.sub("", n)).strip(" ,") or s, cap))
        print(f"[stock] 美股 {ex} 市值 ≥ {US_MIN_CAP / 1e9:.0f}B 共 {len(out) - n0} 檔", flush=True)
    out.sort(key=lambda x: -x[2])
    return [(s, n) for s, n, _ in out]


def plan(n, market):
    """排出這次要抓的清單,分成 n 份;寫 data/universe.json,並把 matrix 寫進 GITHUB_OUTPUT。"""
    rows = read_list()
    uni = list(rows)   # 自選清單一律抓(不分市場)
    if market in ("us", "all"):
        us = universe_us()
        if len(us) < 300:
            sys.exit("[stock] 美股清單太少,這次不更新")
        uni += us
    if market in ("tw", "all"):
        tw = universe_tw()
        if len(tw) < 300:
            sys.exit("[stock] 台股清單太少,這次不更新")
        uni += tw
    seen, items = set(), []
    for s, nm in uni:
        if s not in seen:
            seen.add(s)
            items.append({"s": s, "n": nm})
    OUT.mkdir(exist_ok=True)
    (OUT / "universe.json").write_text(json.dumps({"market": market, "n": n, "items": items}, ensure_ascii=False), encoding="utf-8")
    print(f"[stock] 這次共 {len(items)} 檔,分成 {n} 份", flush=True)
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a", encoding="utf-8") as f:
            f.write("shards=" + json.dumps(list(range(n))) + "\n")


WORKERS = 4          # 每台機器同時抓幾檔
ONE_TIMEOUT = 180    # 單檔超過幾秒就放棄(Yahoo 偶爾整個請求卡住)
STREAK_STOP = 12     # 連續幾檔失敗或逾時就停止整份


def _one(s, names, dumps):
    t0 = time.time()
    for attempt in range(2):
        try:
            d = fetch_one(s, names.get(s))
            (OUT / file_name(s)).write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
            if s in dumps or code_of(s) in dumps:
                print("DUMP_BEGIN" + json.dumps(d, ensure_ascii=False, default=str) + "DUMP_END", flush=True)
            return f"財報 {len(d['annual'])} 年、新聞 {len(d['news'])}、{time.time() - t0:.0f}s"
        except Exception as e:  # noqa: BLE001
            if attempt == 0 and re.search(r"Too Many|429|rate|timed out|Connection", str(e), re.I):
                time.sleep(30)
                continue
            raise


def run_list(todo, names, dumps=()):
    from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
    ok, fail, hung = [], [], 0
    t0 = time.time()
    pool = ThreadPoolExecutor(WORKERS + 8)
    queue, live, k, streak = list(todo), {}, 0, 0
    while queue or live:
        if streak >= STREAK_STOP and queue:   # 連續失敗:這台機器多半被 Yahoo 擋了,剩下的保留上一版
            print(f"[stock] 連續 {streak} 檔失敗,停止這份、其餘 {len(queue)} 檔保留上一版", flush=True)
            fail += queue
            queue = []
        while queue and len(live) < WORKERS:
            s = queue.pop(0)
            live[pool.submit(_one, s, names, dumps)] = (s, time.time())
        done, _ = wait(list(live), timeout=5, return_when=FIRST_COMPLETED)
        for f in done:
            s, _t = live.pop(f)
            k += 1
            try:
                msg = f.result()
                ok.append(s)
                streak = 0
                if k % 20 == 0 or len(todo) < 60 or "s" in msg and int(msg.rsplit("、", 1)[1][:-1]) > 60:
                    print(f"[stock] {k}/{len(todo)} {s} OK({msg}) 已用 {time.time() - t0:.0f}s", flush=True)
            except Exception as e:  # noqa: BLE001
                fail.append(s)
                streak += 1
                print(f"  {s} 失敗:{str(e)[:160]}", flush=True)
        for f, (s, ts) in list(live.items()):
            if time.time() - ts > ONE_TIMEOUT:   # 卡住:放棄這檔,執行緒留在背景
                live.pop(f)
                k += 1
                hung += 1
                streak += 1
                fail.append(s)
                print(f"  {s} 超過 {ONE_TIMEOUT}s 放棄", flush=True)
                if hung % 8 == 0:   # 卡住的執行緒占滿就換新的執行緒池
                    pool = ThreadPoolExecutor(WORKERS + 8)
    pool.shutdown(wait=False, cancel_futures=True)
    return ok, fail


def load_all():
    rows = {}
    for f in OUT.glob("*.json"):
        if f.name in ("index.json", "universe.json"):
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            rows[d["symbol"]] = summary_row(d)
        except Exception as e:  # noqa: BLE001
            print(f"  {f.name} 讀取失敗:{e}", flush=True)
    return rows


def merge(keep_watch):
    """把 data/*.json 整理成 index.json;同業從全市場資料依 Yahoo 產業挑市值最大的(同市場優先)。"""
    watch = {s for s, _ in keep_watch}
    rows = load_all()
    today = dt.date.today()
    stale = [s for s, r in rows.items() if s not in watch and (today - (EPOCH + dt.timedelta(days=r["last"]))).days > 30]
    for s in stale:   # 下市或停牌一個月以上就移除
        (OUT / file_name(s)).unlink(missing_ok=True)
        rows.pop(s)
    by_ind = {}
    for r in rows.values():
        if r.get("industry"):
            by_ind.setdefault(r["industry"], []).append(r)
    for lst in by_ind.values():
        lst.sort(key=lambda r: -(r.get("mcapUsd") or 0))
    n = 0
    for s, r in rows.items():
        f = OUT / file_name(s)
        d = json.loads(f.read_text(encoding="utf-8"))
        ind = d.get("industry") or {}
        if not ind.get("custom"):
            same = [x for x in by_ind.get(r.get("industry"), []) if x["symbol"] != s
                    and not (r.get("nameEn") and x.get("nameEn") == r.get("nameEn"))]   # 排除同一家公司的 ADR / 其他掛牌
            pick = [x for x in same if x["mkt"] == r["mkt"]][:5]
            pick += [x for x in same if x not in pick][:PEERS - len(pick)]
            ind["peers"] = [peer_rec(x) for x in pick]
            ind["count"] = len(same) + 1
            d["industry"] = ind
            f.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
            n += 1
        pe = sorted(p["evEbit"] for p in ind.get("peers", []) if p.get("evEbit") and 0 < p["evEbit"] < 200)
        r["peerEvEbit"] = pe[len(pe) // 2] if pe else None
    # 自選清單的名字優先(中文名)
    names = dict(keep_watch)
    tick = []
    for s, r in sorted(rows.items(), key=lambda kv: -(kv[1].get("mcapUsd") or 0)):
        if names.get(s):
            r["name"] = names[s]
        r["watch"] = 1 if s in watch else None
        r.pop("last", None)
        r.pop("ev", None)
        tick.append({k: v for k, v in r.items() if v is not None})
    (OUT / "index.json").write_text(json.dumps(
        {"updated": dt.datetime.now(TW).strftime("%Y-%m-%d %H:%M"), "groups": {k: list(v) for k, v in GROUPS.items()}, "tickers": tick},
        ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
    print(f"[stock] index.json 共 {len(tick)} 檔,重算同業 {n} 檔,移除過期 {len(stale)} 檔", flush=True)
    return tick


def main():
    global LITE, WORKERS
    ap = argparse.ArgumentParser()
    ap.add_argument("--add", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--mirror", default="")
    ap.add_argument("--prev", default="", help="本機沒有 data/ 就先從這個網址複製")
    ap.add_argument("--dump", default="")
    ap.add_argument("--plan", type=int, default=0, help="排全市場清單並分成 N 份")
    ap.add_argument("--market", default="all", choices=("all", "us", "tw"))
    ap.add_argument("--shard", default="", help="i/N:抓 universe.json 的第 i 份")
    ap.add_argument("--merge", action="store_true", help="整理 data/ 成 index.json(同業重算)")
    ap.add_argument("--ai", action="store_true", help="自選清單用 Claude 寫新聞與營運摘要(需要 ANTHROPIC_API_KEY)")
    ap.add_argument("--full-peers", action="store_true", help="同業逐檔查 Yahoo(舊作法,慢)")
    a = ap.parse_args()
    if a.mirror:
        return mirror(a.mirror)
    LITE = not a.full_peers
    rows = read_list()
    dumps = {s for s, _ in parse_items(a.dump)}
    if a.plan:
        return plan(a.plan, a.market)
    if a.ai:
        return ai_summaries([resolve(x) or x for x, _ in parse_items(a.only)] if a.only else None)
    if a.merge:
        merge(rows)
        if dumps:
            print("DUMPIDX_BEGIN" + (OUT / "index.json").read_text(encoding="utf-8")[:20000] + "DUMPIDX_END", flush=True)
        return
    if a.shard:
        i, n = (int(x) for x in a.shard.split("/"))
        uni = json.loads((OUT / "universe.json").read_text(encoding="utf-8"))["items"]
        mine = [x for k, x in enumerate(uni) if k % n == i]
        names = {x["s"]: x["n"] for x in mine} | {s: nm for s, nm in rows if nm}
        ok, fail = run_list([x["s"] for x in mine], names, dumps)
        if fail:   # 被限流的多半是一時的:等一下、放慢再補抓一次
            print(f"[stock] {len(fail)} 檔失敗,90 秒後以 2 檔並行補抓", flush=True)
            time.sleep(90)
            WORKERS = 2
            ok2, fail = run_list(fail, names, dumps)
            ok += ok2
        print(f"[stock] 第 {i}/{n} 份完成 {len(ok)}/{len(mine)}", flush=True)
        if fail:
            print(f"[stock] 失敗 {len(fail)} 檔:{' '.join(fail[:80])}", flush=True)
        if len(ok) < len(mine) * 0.5:
            print(f"::warning::第 {i} 份失敗過半", flush=True)
        return

    targets = None
    if a.add:
        have = {s for s, _ in rows}
        bad, targets = [], []
        for s, nm in parse_items(a.add):
            sym = resolve(s)
            if not sym:
                print(f"::error::{s} 在 Yahoo 找不到資料", flush=True)
                bad.append(s)
                continue
            if sym not in have:
                rows.append((sym, nm)); have.add(sym)
            elif nm:
                rows = [(x, nm if x == sym else y) for x, y in rows]
            targets.append(sym)
        if bad:
            sys.exit(f"[stock] 找不到:{', '.join(bad)}")
        write_list(rows)
    elif a.only:
        want = {s for s, _ in parse_items(a.only)}
        targets = [s for s, _ in rows if s in want or code_of(s) in want]
        targets += [s for s in want if s not in targets and (OUT / file_name(s)).exists()]
    if targets is not None and not (OUT / "index.json").exists() and a.prev:
        try:
            mirror(a.prev)
        except Exception as e:  # noqa: BLE001
            print(f"[stock] 無法複製上一版:{e}", flush=True)
    OUT.mkdir(exist_ok=True)
    todo = targets if targets is not None else [s for s, _ in rows]
    ok, fail = run_list(todo, dict(rows), dumps)
    if not ok and todo:
        sys.exit("[stock] 全部失敗,這次不更新")
    merge(rows)
    print(f"[stock] 完成 {len(ok)}/{len(todo)}", flush=True)
    if dumps:
        print("DUMPIDX_BEGIN" + (OUT / "index.json").read_text(encoding="utf-8")[:20000] + "DUMPIDX_END", flush=True)


if __name__ == "__main__":
    rc = 0
    try:
        main()
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else (0 if e.code is None else (print(e.code, flush=True) or 1))
    sys.stdout.flush()
    os._exit(rc)   # 不等背景中卡住的請求
