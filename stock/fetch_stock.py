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
FILLED = []           # 這份有幾檔的最後一天是補上的(印在 log)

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


def fill_last_bar(t, h):
    """Yahoo 收盤後數小時內,日 K 的最後一天可能還是空的,但報價欄位已有收盤價。
    報價日期比最後一根 K 棒新、且那天已收盤時:先重抓近 5 日;仍缺就用報價的高低收量加上當天 5 分 K 的開盤價補上。"""
    import pandas as pd
    try:
        m = t.get_history_metadata() or {}
        tz, ts, px = m.get("exchangeTimezoneName"), m.get("regularMarketTime"), num(m.get("regularMarketPrice"))
        if not (tz and ts and px):
            return h
        ts = pd.Timestamp(ts) if isinstance(ts, (pd.Timestamp, dt.datetime)) else pd.Timestamp(int(ts), unit="s", tz="UTC")
        day = ts.tz_convert(tz).date()
        if h.index[-1].date() >= day:
            return h
        done = dt.time(13, 35) if tz == "Asia/Taipei" else dt.time(16, 0)
        if pd.Timestamp.now(tz=tz) < pd.Timestamp.combine(day, done).tz_localize(tz):   # 盤中不補
            return h
        d = t.history(period="5d", interval="1d", auto_adjust=False).dropna(subset=["Close"])
        d = d[[x.date() > h.index[-1].date() for x in d.index]]
        if not d.empty and d.index[-1].date() >= day:
            FILLED.append("重抓")
            return pd.concat([h, d.reindex(columns=h.columns)])
        q = t.history(period="1d", interval="5m", auto_adjust=False).dropna(subset=["Close"])
        q = q[[x.date() == day for x in q.index]]
        hi, lo = num(m.get("regularMarketDayHigh")), num(m.get("regularMarketDayLow"))
        if q.empty or not (hi and lo):
            return h
        v = {c: 0.0 for c in h.columns} | {"Open": min(max(float(q["Open"].iloc[0]), lo), hi), "High": hi, "Low": lo, "Close": px,
                                         "Adj Close": px, "Volume": num(m.get("regularMarketVolume")) or float(q["Volume"].sum())}
        FILLED.append("報價補")
        return pd.concat([h, pd.DataFrame([v], index=pd.DatetimeIndex([pd.Timestamp(day).tz_localize(tz)])).reindex(columns=h.columns)])
    except Exception as e:  # noqa: BLE001
        print(f"  補最後一天失敗:{str(e)[:100]}", flush=True)
        return h


def history(t):
    """回傳 (近 3 年 K 線, 近 80 個交易日還原股利後的價量表);後者給籌碼結構用,兩者來自同一次下載。"""
    import pandas as pd
    h = t.history(period="3y", interval="1d", auto_adjust=False)
    if h is None or h.empty:
        return [], None
    h = h.dropna(subset=["Close"])
    if h.empty:
        return [], None
    h = fill_last_bar(t, h)
    idx = pd.DatetimeIndex(h.index).tz_localize(None).normalize()
    a = h.set_axis(idx)[~idx.duplicated(keep="last")].dropna(subset=["Open", "High", "Low"]).iloc[-80:]
    f = (a["Adj Close"] / a["Close"]).fillna(1.0) if "Adj Close" in a else 1.0
    adj = pd.DataFrame({k: a[k] * f for k in ("Open", "High", "Low", "Close")} | {"Volume": a["Volume"]})
    out = {}
    for d, (_, r) in zip(idx, h.iterrows()):
        out[(d.date() - EPOCH).days] = [r4(r["Open"]), r4(r["High"]), r4(r["Low"]), r4(r["Close"]), int(num(r["Volume"]) or 0)]
    return [[k] + v for k, v in sorted(out.items())], adj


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


# ---------- TradingView:年度 EPS(實際＋市場預估到 4~5 年後),一次連線批次查
TVDATA = {}


def tv_symbol(sym):
    if sym.endswith(".TW"):
        return "TWSE:" + code_of(sym)
    if sym.endswith(".TWO"):
        return "TPEX:" + code_of(sym)
    return sym.replace("-", ".")


def tv_batch(syms, chunk=150, wait=40):
    """回傳 {Yahoo 代碼: {"ccy": 財報幣別, "fy": [[年度, 實際, 預估], ...]}};連不上就回空,網頁改用 Yahoo 預估。"""
    import random
    import string
    try:
        import websocket
    except ImportError:
        return {}
    out, back = {}, {tv_symbol(s): s for s in syms}
    frame = lambda m, p: (lambda j: f"~m~{len(j)}~m~{j}")(json.dumps({"m": m, "p": p}, separators=(",", ":")))
    keys = list(back)
    for i in range(0, len(keys), chunk):
        part, done = keys[i:i + chunk], set()
        try:
            ws = websocket.create_connection("wss://data.tradingview.com/socket.io/websocket?from=symbols%2F&type=chart",
                                             header=["Origin: https://www.tradingview.com"], timeout=20)
            qs = "qs_" + "".join(random.choices(string.ascii_lowercase, k=12))
            for m, p in (("set_auth_token", ["unauthorized_user_token"]), ("quote_create_session", [qs]),
                         ("quote_set_fields", [qs, "earnings_fy_h", "fundamental_currency_code"]), ("quote_add_symbols", [qs] + part)):
                ws.send(frame(m, p))
            t0 = time.time()
            while time.time() - t0 < wait and len(done) < len(part):
                raw = ws.recv()
                for msg in re.split(r"~m~\d+~m~", raw):
                    if msg.startswith("~h~"):
                        ws.send(f"~m~{len(msg)}~m~{msg}")
                        continue
                    if not msg.startswith("{"):
                        continue
                    j = json.loads(msg)
                    if j.get("m") == "qsd":
                        x = j["p"][1]
                        v = x.get("v") or {}
                        o = out.setdefault(back.get(x.get("n"), x.get("n")), {"ccy": None, "fy": []})
                        if v.get("fundamental_currency_code"):
                            o["ccy"] = v["fundamental_currency_code"]
                        if v.get("earnings_fy_h"):
                            o["fy"] = [[int(e["FiscalPeriod"][:4]), r4(e.get("Actual")), r4(e.get("Estimate"))]
                                       for e in v["earnings_fy_h"] if str(e.get("FiscalPeriod", ""))[:4].isdigit()][-10:]
                    elif j.get("m") == "quote_completed":
                        done.add(j["p"][1])
            ws.close()
        except Exception as e:  # noqa: BLE001
            print(f"  TradingView 失敗:{str(e)[:120]}", flush=True)
    out = {k: v for k, v in out.items() if v["fy"]}
    print(f"[stock] TradingView 年度 EPS {len(out)}/{len(syms)} 檔", flush=True)
    return out


def tv_pack(sym, ccy):
    x = TVDATA.get(sym)
    if not x:
        return None
    f = fx_rate(x["ccy"], ccy) if x.get("ccy") and ccy and x["ccy"] != ccy else 1.0
    cv = lambda v: None if v is None else r4(v * f)
    return {"ccy": ccy or x.get("ccy"), "fy": [[y, cv(a), cv(e)] for y, a, e in x["fy"]]}


# ---------- 關鍵轉折:近一年漲跌超過 20% 的三段波段,搜尋轉折點前後的新聞(已搜過的轉折點沿用上一版)
TURN_MAX = int(os.environ.get("TURN_NEWS_MAX", "150"))   # 每次執行最多新搜幾個轉折點
_TURN_USED = [0]
_TURN_LOCK = __import__("threading").Lock()
MOVE_EN = re.compile(r"jump|surge|soar|climb|rall|rise|gain|spike|rebound|plunge|fall|drop|tumble|sink|slump|slide|crash|sell-?off|"
                     r"downgrad|upgrad|earnings|guidance|forecast|outlook|results|revenue|profit|loss|lawsuit|deal|acqui|buy|stake|"
                     r"tariff|ban|order|contract|approval|launch|layoff|ceo|probe|investig", re.I)
MOVE_ZH = re.compile(r"漲停|大漲|飆|噴|創高|新高|跳空|跌停|重挫|大跌|崩|暴跌|下殺|營收|財報|法說|財測|獲利|EPS|目標價|調升|調降|"
                     r"訂單|併購|入股|關稅|禁令|裁員|處分|利多|利空|股價")
GOOD_SRC = re.compile(r"Reuters|CNBC|Bloomberg|Barron|Wall Street Journal|WSJ|Yahoo Finance|MarketWatch|Financial Times|Investor's Business|"
                      r"中央社|經濟日報|工商時報|鉅亨|MoneyDJ|自由財經|聯合新聞網|Yahoo股市|財訊|商周|天下", re.I)
UP_W = re.compile(r"jump|surge|soar|climb|rall|rise|gain|spike|rebound|upgrad|beat|record|high|漲停|大漲|飆|噴|創高|新高|上修|利多|調升|強攻|旺", re.I)
DN_W = re.compile(r"plunge|fall|drop|tumble|sink|slump|slide|crash|sell-?off|downgrad|miss|cut|lawsuit|probe|fear|low|跌停|重挫|大跌|崩|暴跌|下殺|下修|利空|調降|賣壓|衰退|虧損", re.I)
FLUFF_EN = re.compile(r"\?$|should you|could |is it time|best stock|buy now|set you up|millionaire|forever|prediction|vs\.|motley", re.I)


def zigzag(rows, th):
    """與網頁 zigzag() 相同:rows 為 [日, 開, 高, 低, 收, 量]。"""
    P, mode, ext, hi, lo = [], 0, 0, 0, 0
    for i in range(1, len(rows)):
        h, l = rows[i][2], rows[i][3]
        if mode == 0:
            if h > rows[hi][2]:
                hi = i
            if l < rows[lo][3]:
                lo = i
            if lo < hi and rows[hi][2] >= rows[lo][3] * (1 + th):
                P.append((lo, rows[lo][3])); mode, ext = 1, hi
            elif hi < lo and rows[lo][3] <= rows[hi][2] * (1 - th):
                P.append((hi, rows[hi][2])); mode, ext = -1, lo
            continue
        if mode == 1:
            if h >= rows[ext][2]:
                ext = i
            elif l <= rows[ext][2] * (1 - th):
                P.append((ext, rows[ext][2])); mode, ext = -1, i
        else:
            if l <= rows[ext][3]:
                ext = i
            elif h >= rows[ext][3] * (1 + th):
                P.append((ext, rows[ext][3])); mode, ext = 1, i
    if mode:
        P.append((ext, rows[ext][2] if mode == 1 else rows[ext][3]))
    return P


def turn_legs(px, n=252, th=0.2, k=3):
    rows = px[-n:]
    P = zigzag(rows, th)
    legs = [(P[i - 1], P[i]) for i in range(1, len(P))]
    legs.sort(key=lambda L: -abs(math.log(L[1][1] / L[0][1])) if L[0][1] > 0 and L[1][1] > 0 else 0)
    return sorted([(rows[a[0]][0], a[1], rows[b[0]][0], b[1]) for a, b in legs[:k]])


def turn_news_one(q, day0, zh, names, up=True):
    """在轉折點前 3 天到後 10 天之間搜尋新聞,挑最能說明股價變化的兩則。"""
    import email.utils
    import requests
    import xml.etree.ElementTree as ET
    d0 = EPOCH + dt.timedelta(days=day0)
    a, b = d0 - dt.timedelta(days=3), d0 + dt.timedelta(days=10)
    p = {"q": f"{q} after:{a} before:{b}", "hl": "zh-TW" if zh else "en-US", "gl": "TW" if zh else "US", "ceid": "TW:zh-Hant" if zh else "US:en"}
    r = requests.get("https://news.google.com/rss/search", params=p, headers=UA, timeout=20)
    if not r.ok:
        raise RuntimeError(f"Google 新聞 {r.status_code}")
    cand = []
    for it in list(ET.fromstring(r.content).iter("item"))[:25]:
        t, src = (it.findtext("title") or "").strip(), (it.findtext("source") or "").strip()
        if src and t.endswith(" - " + src):
            t = t[: -len(src) - 3]
        try:
            ts = email.utils.parsedate_to_datetime(it.findtext("pubDate")).date()
        except Exception:  # noqa: BLE001
            continue
        low = t.lower()
        sc = 3 * any(n and n.lower() in low for n in names) + 2 * len((MOVE_ZH if zh else MOVE_EN).findall(t)[:3]) \
            + 2 * bool(GOOD_SRC.search(src)) - (2 * bool(re.search(r"[？?]", t)) if zh else 4 * bool(FLUFF_EN.search(t))) - 0.15 * abs((ts - d0).days) \
            + 3 * bool((UP_W if up else DN_W).search(t)) - 3 * bool((DN_W if up else UP_W).search(t)) + 0.5 * (ts >= d0)
        if not any(n and n.lower() in low for n in names):   # 標題要提到這家公司
            continue
        cand.append((sc, {"t": t, "pub": src, "url": it.findtext("link"), "ts": ts.isoformat()}))
    cand.sort(key=lambda x: -x[0])
    pick = []
    for sc, x in cand:
        if sc < 2 or any(x["t"].lower().split()[:4] == y["t"].lower().split()[:4] for y in pick):
            continue
        pick.append(x)
        if len(pick) >= 2:
            break
    if not zh and pick:
        zz = translate([x["t"] for x in pick])
        for x, z in zip(pick, zz):
            x["tz"] = z
    return pick


_PREV = {}


def prev_doc(sym):
    """上一版的資料檔:本機有檔案就讀,否則從網站讀(分片機器沒有上一版資料)。"""
    if sym in _PREV:
        return _PREV[sym]
    f, doc = OUT / file_name(sym), {}
    try:
        if f.exists():
            doc = json.loads(f.read_text(encoding="utf-8"))
        elif os.environ.get("SITE"):
            import requests
            r = requests.get(f"{os.environ['SITE'].rstrip('/')}/stock/data/{file_name(sym)}", timeout=15)
            if r.ok:
                doc = r.json()
    except Exception:  # noqa: BLE001
        pass
    _PREV[sym] = doc
    return doc


def prev_turns(sym):
    return prev_doc(sym).get("turns") or []


def news_names(sym, info, name):
    """搜尋新聞用的公司名稱:台股用中文名,美股去掉 Inc. 等字尾。回傳 (名稱, 標題比對用名稱, 是否中文)。"""
    zh = sym.endswith((".TW", ".TWO"))
    if zh:
        nm = re.sub(r"[-*]?(KY|DR)$", "", (name or info.get("shortName") or code_of(sym)).strip())
        return nm, [nm, code_of(sym)], True
    nm = re.sub(r"[,.]?\s+(Inc\.?|Incorporated|Corporation|Corp\.?|Holdings?|Ltd\.?|Limited|Co\.?|plc|N\.V\.|S\.A\.|Group|Company)$", "",
                (info.get("shortName") or info.get("longName") or sym).strip(), flags=re.I)
    nm = re.sub(r"[,.]?\s+(Inc\.?|Corporation|Corp\.?|Holdings?|Class [A-C])$", "", nm, flags=re.I).strip()
    return nm, [nm, sym.split(".")[0]], False


def turns(sym, px, info, name):
    legs = turn_legs(px)
    if not legs:
        return []
    old = {t["a"]: t for t in prev_turns(sym) if t.get("news") is not None}
    nm, names, zh = news_names(sym, info, name)
    q = nm if zh else f'"{nm}" stock'
    out = []
    for a, va, b, vb in legs:
        t = {"a": a, "va": va, "b": b, "vb": vb, "news": None}
        o = old.get(a) or next((v for k, v in old.items() if abs(k - a) <= 3), None)
        if o:
            t["news"] = o["news"]
        else:
            with _TURN_LOCK:
                ok = _TURN_USED[0] < TURN_MAX
                _TURN_USED[0] += ok
            if ok:
                try:
                    t["news"] = turn_news_one(q, a, zh, names, vb > va)
                except Exception as e:  # noqa: BLE001
                    print(f"  {sym} 轉折新聞失敗:{str(e)[:80]}", flush=True)
        out.append(t)
    return out


# ---------- 法說會管理層展望:最近一季財報公布後的新聞標題(財測、指引、展望)
GUIDE_MAX = int(os.environ.get("GUIDE_NEWS_MAX", "150"))   # 每次執行最多新搜幾檔
_GUIDE_USED = [0]
GUIDE_EN = re.compile(r"guidance|outlook|forecast|expects?|sees|projects?|guides?|predicts?", re.I)
GUIDE_ZH = re.compile(r"展望|財測|指引|上看|預估|預期|上修|下修|看旺|看淡|看增|看減|季增|季減|年增|年減|毛利率")
BROKER_RE = re.compile(r"花旗|摩根士丹利|大摩|小摩|摩根大通|高盛|美銀|瑞銀|麥格理|野村|里昂|匯豐|巴克萊|富國|傑富瑞|伯恩斯坦|瑞穗|"
                       r"元大|凱基|富邦|國泰|永豐|群益|統一|兆豐|第一金|華南永昌|台新|玉山|中信|康和|元富|"
                       r"Citi|Morgan Stanley|JPMorgan|J\.P\. Morgan|Goldman|BofA|Bank of America|UBS|Jefferies|Bernstein|Barclays|Mizuho|Wedbush")
GUIDE_BAD = re.compile(r"分析師|目標價|買點|能買|股民|網友|名師|存股|教你|ETF|[？?]|price target|analyst|should you|buy now|options|"
                       r"motley|prediction|millionaire|vs\.|chart|preview|ahead of|what to expect|^why |stock market today|圖表|技術面|法說前|登場|明開|前瞻|為什麼|為何", re.I)


def guide_news(sym, info, name, quarter):
    """最近一季(quarter 為季底日)財報公布後 7~60 天內,標題有公司名、展望字眼與數字的新聞,挑兩則。"""
    import email.utils
    import requests
    import xml.etree.ElementTree as ET
    nm, names, zh = news_names(sym, info, name)
    q0 = dt.date.fromisoformat(quarter[:10])
    a, b = q0 + dt.timedelta(days=7), min(dt.date.today() + dt.timedelta(days=1), q0 + dt.timedelta(days=60))
    q = f"{nm} 法說" if zh else f'"{nm}" (guidance OR outlook OR forecast)'
    p = {"q": f"{q} after:{a} before:{b}", "hl": "zh-TW" if zh else "en-US", "gl": "TW" if zh else "US", "ceid": "TW:zh-Hant" if zh else "US:en"}
    r = requests.get("https://news.google.com/rss/search", params=p, headers=UA, timeout=20)
    if not r.ok:
        raise RuntimeError(f"Google 新聞 {r.status_code}")
    cand = []
    for it in list(ET.fromstring(r.content).iter("item"))[:40]:
        t, src = (it.findtext("title") or "").strip(), (it.findtext("source") or "").strip()
        if src and t.endswith(" - " + src):
            t = t[: -len(src) - 3]
        try:
            ts = email.utils.parsedate_to_datetime(it.findtext("pubDate")).date()
        except Exception:  # noqa: BLE001
            continue
        low = t.lower()
        if not any(n and n.lower() in low for n in names) or GUIDE_BAD.search(t) or BROKER_RE.search(t):
            continue
        g = len((GUIDE_ZH if zh else GUIDE_EN).findall(t)[:2])
        t2 = re.sub(r"(plunge|soar|surge|tumble|sink|slump|fall|drop|rise|jump|gain|climb|slide|rall(y|ies)|down|up)[sd]?\s+(more than |over |nearly |about )?\d[\d.]*\s*%|"
                    r"(股價)?(暴跌|大跌|重挫|下跌|上漲|大漲|飆漲?|跌|漲)\s*(逾|超過|近)?\s*\d[\d.]*\s*[%％]", "", t, flags=re.I)   # 股價漲跌幅不算財測數字
        nums = len(re.findall(r"\d[\d,.]*\s*(%|％|億|兆|萬|元|美元|billion|million|bn|B\b)", t2, re.I)[:3])
        if not g:
            continue
        sc = 3 * g + 2 * nums + 2 * bool(GOOD_SRC.search(src)) + bool(re.search(r"法說|財報|earnings|Q[1-4]|quarter", t, re.I))
        sc -= 3 * (";" in t) + 2 * bool(re.search(r"plunge|nosedive|soar|surge|tumble|sink|slump|rall(y|ies)|shares (fall|drop|rise|jump)|stock (falls|drops|rises|jumps)|股價|大跌|大漲|重挫|飆", t, re.I))
        cand.append((sc, ts, {"t": t, "pub": src, "url": it.findtext("link"), "ts": ts.isoformat()}))
    if not cand:
        return []
    d0 = min(c[1] for c in cand if c[0] >= 5) if any(c[0] >= 5 for c in cand) else min(c[1] for c in cand)
    cand = [c for c in cand if (c[1] - d0).days <= 7]   # 只取法說後一週內的報導
    cand.sort(key=lambda x: -x[0])
    pick = []
    for sc, ts, x in cand:
        if any(x["t"][:12] == y["t"][:12] for y in pick):
            continue
        pick.append(x)
        if len(pick) >= 2:
            break
    if not zh and pick:
        for x, z in zip(pick, translate([x["t"] for x in pick])):
            x["tz"] = z
    return pick


def guide(sym, info, name, surprise):
    """回傳 {"q": 季底日, "news": [...]};同一季沿用上一版的結果。"""
    qs = [x.get("q") for x in surprise or [] if x.get("act") is not None and x.get("q")]
    if not qs:
        return None
    q = max(qs)[:10]
    old = prev_doc(sym).get("guide") or {}
    if old.get("q") == q and old.get("news") is not None:
        return old
    with _TURN_LOCK:
        ok = _GUIDE_USED[0] < GUIDE_MAX
        _GUIDE_USED[0] += ok
    if not ok:
        return old or None
    try:
        return {"q": q, "news": guide_news(sym, info, name, q)}
    except Exception as e:  # noqa: BLE001
        print(f"  {sym} 法說展望失敗:{str(e)[:80]}", flush=True)
        return old or None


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
    px, adj = history(t)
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
    d = {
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
        "tv": tv_pack(sym, ccy), "turns": turns(sym, px, info, name), "guide": guide(sym, info, name, ops.get("surprise")),
    }
    d["chip"] = chip_of(sym, adj, bar_done(d))
    return d


def bar_done(d):
    """抓資料當下,最後一根 K 棒是否已收盤(updated 為台灣時間;美股收盤以隔日 05:00 計)。與網頁 barDone() 相同。"""
    last = EPOCH + dt.timedelta(days=d["ohlcv"][-1][0])
    t = f"{last} 13:35" if d.get("mkt") == "台股" else f"{last + dt.timedelta(days=1)} 05:00"
    return str(d.get("updated") or "") >= t


def trend_state(d):
    """趨勢階段(與網頁 trendOf() 相同,直接用已抓好的收盤價):股價/月線、月線方向、股價/季線、月線/季線、季線方向
    五項全部為正轉多、全部為負轉空,其餘沿用前一天。回傳 (1 多方 / 0 空方 / None 無法判定, 第幾個交易日)。"""
    c = [r[4] for r in d["ohlcv"]]
    if not bar_done(d):   # 盤中抓到的 K 棒還沒走完,不列入
        c.pop()
    s, since, a, b, s20, s60 = None, None, None, None, 0.0, 0.0
    for i, x in enumerate(c):
        s20 += x - (c[i - 20] if i >= 20 else 0)
        s60 += x - (c[i - 60] if i >= 60 else 0)
        a0, b0, a, b = a, b, s20 / 20, s60 / 60
        if i < 60 or min(a0, b0, a, b) <= 0:
            continue
        v = (x / a - 1, a / a0 - 1, x / b - 1, a / b - 1, b / b0 - 1)
        t = 1 if min(v) > 1e-9 else 0 if max(v) < -1e-9 else s
        if t != s:
            s, since = t, i
    return s, (None if s is None else len(c) - since)


CHIP_COLS = ("score", "winPct", "biasW", "biasTR", "biasMA", "z", "conc", "volR", "park", "dv")   # index.json 的 chip 陣列;與網頁 CHIP_K 同順序


def _zsigma():
    """籌碼結構的公式只有掃描頁那一份(zsigma-us/fetch_zsigma_us.py),這裡直接拿來用。"""
    p = str(HERE.parent / "zsigma-us")
    if p not in sys.path:
        sys.path.append(p)
    import fetch_zsigma_us
    return fetch_zsigma_us


def chip_of(sym, adj, done):
    """籌碼結構:用已抓好的價量(還原股利)計算,盤中還沒走完的 K 棒不列入。
    dist 為近 60 日籌碼在各價位的占比(%):[最低價位, 每格寬度, [占比, ...]],現價一定落在格線上。"""
    try:
        z = _zsigma()
        df = adj if done else adj.iloc[:-1]
        m = z.metrics(df)
        if not m or m["winPct"] is None:
            return None
        out = {k: num(m[k]) for k in ("close", "ma20", "costW", "costTR") + CHIP_COLS[1:]}
        out["d"] = (m["_last"].date() - EPOCH).days
        t, c = df.iloc[-z.CHIP_WIN:], float(df["Close"].iloc[-1])
        lo, hi = float(t["Low"].min()), float(t["High"].max())
        w = (hi - lo) / 40
        if w > 0:
            a, b = math.floor((lo - c) / w), math.ceil((hi - c) / w)
            cdf = [z.chip_costs(df, c + k * w)[2] for k in range(a, b + 1)]
            out["dist"] = [round(c + a * w, 4), round(w, 6), [round(y - x, 2) for x, y in zip(cdf, cdf[1:])]]
        return out
    except Exception as e:  # noqa: BLE001
        print(f"  {sym} 籌碼結構失敗:{str(e)[:80]}", flush=True)
        return None


def rank_chips(rows):
    """強勢分數是同市場的百分位排名,要全部標的一起算;算完把 chip 壓成陣列(CHIP_COLS)存進 index.json。"""
    by = {}
    for r in rows:
        if r.get("chip"):
            by.setdefault(r["mkt"], []).append(r)
    for mkt, live in by.items():
        chips = [{**r["chip"], "dv": r4((r["chip"]["dv"] or 0) * r["usd"], 2)} for r in live]   # 均成交額換成百萬美元,台美股才能一起排
        if len(live) >= 100:   # 檔數太少的市場排名沒有意義
            _zsigma().add_scores(chips)
        for r, c in zip(live, chips):
            r["chip"] = [c.get(k) for k in CHIP_COLS]
        print(f"[stock] 籌碼結構 {mkt} {len(live)} 檔", flush=True)


def summary_row(d):
    q, px = d["quote"], d["ohlcv"]
    tr, tr_days = trend_state(d)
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
            "ev": ev, "last": px[-1][0], "tr": tr, "trD": tr_days, "chip": d.get("chip"), "usd": d.get("usd") or 1.0}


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


def universe_prev(mkt):
    """清單來源抓不到時,改用網站上一版的標的:價格照樣更新,只是這次不會有新標的。"""
    r = _get(f"{os.environ['SITE'].rstrip('/')}/stock/data/index.json") if os.environ.get("SITE") else None
    return [(t["symbol"], t["name"]) for t in (r.json()["tickers"] if r is not None else []) if t.get("mkt") == mkt]


_NOT_STOCK = re.compile(r"\b(warrants?|rights?|units?)\b|preferred|notes? due|debenture|%", re.I)   # 要整個字,否則 UnitedHealth、UPS、Unity 會被誤刪


def universe_yahoo():
    """美股清單的備援:Yahoo 篩選器,條件同樣是三大交易所、市值 US_MIN_CAP 以上。回傳 [(代碼, 名稱, 市值)]。"""
    import yfinance as yf
    Q, got = yf.EquityQuery, []
    q = Q("and", [Q("eq", ["region", "us"]), Q("gte", ["intradaymarketcap", US_MIN_CAP]),
                  Q("is-in", ["exchange", "NMS", "NGM", "NCM", "NYQ", "ASE"])])
    try:
        while len(got) < 9000:
            page = yf.screen(q, size=250, offset=len(got), sortField="intradaymarketcap", sortAsc=False).get("quotes") or []
            got += page
            if len(page) < 250:
                break
    except Exception as e:  # noqa: BLE001
        print(f"::warning::Yahoo 篩選器失敗:{str(e)[:120]}", flush=True)
    out = []
    for x in got:
        s, n, cap = x.get("symbol") or "", x.get("longName") or x.get("shortName") or "", num(x.get("marketCap")) or 0
        if (cap >= US_MIN_CAP and re.fullmatch(r"[A-Z][A-Z0-9-]{0,6}", s) and not re.search(r"-P[A-Z]?$", s)   # -PA、-PB 是特別股
                and not _NOT_STOCK.search(f"{n} {x.get('shortName') or ''}")):
            out.append((s, _SUFFIX.sub("", n).strip(" ,") or s, cap))
    return out


def universe_us():
    out, seen, miss = [], set(), False
    for ex in ("nasdaq", "nyse", "amex"):
        r = _get("https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=10000&offset=0"
                 f"&exchange={ex}&download=true")
        if r is None:
            print(f"::warning::Nasdaq screener({ex})抓取失敗", flush=True)
            miss = True
            continue
        n0 = len(out)
        for x in r.json()["data"]["rows"]:
            s, n = (x.get("symbol") or "").strip().upper().replace("/", "-"), (x.get("name") or "").strip()
            try:
                cap = float(x.get("marketCap") or 0)
            except ValueError:
                cap = 0
            if (cap >= US_MIN_CAP and re.fullmatch(r"[A-Z][A-Z0-9-]{0,6}", s) and s not in seen
                    and not _NOT_STOCK.search(n)):
                seen.add(s)
                out.append((s, _SUFFIX.sub("", _SUFFIX.sub("", n)).strip(" ,") or s, cap))
        print(f"[stock] 美股 {ex} 市值 ≥ {US_MIN_CAP / 1e9:.0f}B 共 {len(out) - n0} 檔", flush=True)
    if miss:   # Nasdaq 逾時或擋掉:改用 Yahoo 篩選器
        yh = [x for x in universe_yahoo() if x[0] not in seen]
        seen.update(x[0] for x in yh)
        out += yh
    out.sort(key=lambda x: -x[2])
    out = [(s, n) for s, n, _ in out]
    if miss:   # 再補上網站上一版有、這次兩邊都沒有的標的,不要停更
        prev = [x for x in universe_prev("美股") if x[0] not in seen]
        print(f"::warning::Nasdaq 清單不完整,改用 Yahoo 篩選器 {len(yh)} 檔,並補上網站上一版的美股 {len(prev)} 檔", flush=True)
        out += prev
    return out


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
TRIPPED = False      # 這台機器是否因連續失敗而停止(多半被 Yahoo 擋了)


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
            if attempt == 0 and re.search(r"Too Many|429|rate|timed out|Connection|locked", str(e), re.I):
                time.sleep(30)
                continue
            raise


def run_list(todo, names, dumps=()):
    global TRIPPED
    from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
    ok, fail, hung = [], [], 0
    try:   # yfinance 的快取資料庫第一次開啟時,多條執行緒同時搶會 database is locked,每份排最前面的大型股就抓不到;先在這裡開好
        import yfinance as yf
        yf.Ticker("SPY").history(period="5d")
    except Exception as e:  # noqa: BLE001
        print(f"  yfinance 快取初始化失敗:{str(e)[:120]}", flush=True)
    TVDATA.update(tv_batch([s for s in todo if s not in TVDATA]))
    t0 = time.time()
    pool = ThreadPoolExecutor(WORKERS + 8)
    queue, live, k, streak = list(todo), {}, 0, 0
    while queue or live:
        if streak >= STREAK_STOP and queue:   # 連續失敗:這台機器多半被 Yahoo 擋了,剩下的保留上一版
            print(f"[stock] 連續 {streak} 檔失敗,停止這份、其餘 {len(queue)} 檔保留上一版", flush=True)
            TRIPPED = True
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
    if FILLED:
        print(f"[stock] 最後一天日 K 原本缺漏、已補上:{len(FILLED)} 檔(重抓 {FILLED.count('重抓')}、報價補 {FILLED.count('報價補')})", flush=True)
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
    newest = {}
    for r in rows.values():
        newest[r["mkt"]] = max(newest.get(r["mkt"], 0), r["last"])
    behind = [r for r in rows.values() if newest[r["mkt"]] - r["last"] > 3]
    for r in behind:   # 沒跟上最新交易日的標的不寫趨勢與籌碼,避免把舊價當成最新訊號
        r["tr"] = r["trD"] = r["chip"] = None
    if behind:
        print(f"::warning::{len(behind)} 檔價格落後同市場超過 3 天,篩選表不顯示趨勢與籌碼", flush=True)
    for mk, last in newest.items():
        n1 = sum(1 for r in rows.values() if r["mkt"] == mk and r["last"] < last)
        print(f"[stock] {mk} 最新交易日 {EPOCH + dt.timedelta(days=last)},未跟上 {n1} 檔", flush=True)
    rank_chips(rows.values())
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
        for k in ("last", "ev", "usd"):
            r.pop(k, None)
        tick.append({k: v for k, v in r.items() if v is not None})
    (OUT / "index.json").write_text(json.dumps(
        {"updated": dt.datetime.now(TW).strftime("%Y-%m-%d %H:%M"), "groups": {k: list(v) for k, v in GROUPS.items()}, "tickers": tick},
        ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
    print(f"[stock] index.json 共 {len(tick)} 檔,重算同業 {n} 檔,移除過期 {len(stale)} 檔", flush=True)
    return tick


def main():
    global LITE, WORKERS, STREAK_STOP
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
    ap.add_argument("--full-peers", action="store_true", help="同業逐檔查 Yahoo(舊作法,慢)")
    a = ap.parse_args()
    if a.mirror:
        return mirror(a.mirror)
    LITE = not a.full_peers
    rows = read_list()
    dumps = {s for s, _ in parse_items(a.dump)}
    if a.plan:
        return plan(a.plan, a.market)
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
        if fail and TRIPPED:   # 整台被擋:補抓也會逐檔逾時,直接結束,這些保留上一版
            print(f"[stock] 這台機器被擋,不補抓,{len(fail)} 檔保留上一版", flush=True)
        elif fail:   # 零星限流多半是一時的:等一下、放慢再補抓一次
            print(f"[stock] {len(fail)} 檔失敗,90 秒後以 2 檔並行補抓", flush=True)
            time.sleep(90)
            WORKERS, STREAK_STOP = 2, 6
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
