"""共用股價。每個市場一份檔案，每次只補最近幾天；所有流程都從這裡拿日線。

    python pipeline/px.py tw|us      更新，印出最後交易日與涵蓋率；資料不完整時以錯誤結束
    from px import yf                其他程式照原本的寫法用 yf.download(...)，改由共用檔回傳

三個保護：
1. 只收已收盤的交易日，盤中不會混進半天的 K 棒。
2. 台股最後一天以證交所、櫃買公布的收盤價為準（Yahoo 在午夜後常把最後一天的收盤價清空）；美股遇到同樣情形，用 TradingView 的收盤行情補。
3. 最後一天有價格的檔數不到九成，視為資料未到齊，不採用那一天。
"""
import csv, datetime as dt, io, json, os, re, sys, time
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import yfinance as _yf

STATE = Path(os.environ.get("PX_STATE") or Path(__file__).resolve().parent / ".state")
COL = ["Open", "High", "Low", "Close", "Adj Close", "Volume"]
START = "2018-01-01"
CLOSE = {"tw": ("Asia/Taipei", 13, 45), "us": ("America/New_York", 16, 15)}
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"}
TW = re.compile(r"(\d{4}|00\d{2,4}[A-Z]?)\.TWO?")   # 普通股 4 碼、ETF 00 開頭；排除權證與特別股
_S, NAME = {}, {}
mk_of = lambda s: "tw" if s.endswith((".TW", ".TWO")) or s == "^TWII" else "us"
say = lambda *a: print("[px]", *a, flush=True)


def cutoff(mk):
    """最近一個已收盤的日期（不管假日，假日本來就沒有 K 棒）"""
    z, h, m = CLOSE[mk]; n = dt.datetime.now(ZoneInfo(z)); d = n.date()
    return pd.Timestamp(d if (n.hour, n.minute) >= (h, m) else d - dt.timedelta(days=1))


def load(mk):
    if mk in _S: return _S[mk]
    p = STATE / f"px_{mk}.parquet"; _S[mk] = {}
    if p.exists():
        t = pd.read_parquet(p); idx = pd.DatetimeIndex(t["d"].to_numpy().astype("datetime64[D]")); v = t[COL].to_numpy("float64"); s = t["s"]
        code = s.cat.codes.to_numpy(); cut = np.flatnonzero(np.r_[True, code[1:] != code[:-1], True]); names = s.cat.categories
        for a, b in zip(cut[:-1], cut[1:]): _S[mk][names[code[a]]] = pd.DataFrame(v[a:b], index=idx[a:b], columns=COL)
    return _S[mk]


def save(mk):
    S = _S.get(mk)
    if not S: return
    k = sorted(S); n = [len(S[s]) for s in k]; STATE.mkdir(parents=True, exist_ok=True)
    t = pd.DataFrame(np.concatenate([S[s][COL].to_numpy("float32") for s in k]), columns=COL)
    t.insert(0, "d", np.concatenate([S[s].index.to_numpy().astype("datetime64[D]").astype("int32") for s in k])); t.insert(0, "s", pd.Categorical.from_codes(np.repeat(np.arange(len(k)), n), k))
    f = STATE / f"px_{mk}.tmp"; t.to_parquet(f, compression="zstd", index=False); f.replace(STATE / f"px_{mk}.parquet")
    say(mk, f"{len(k)} 檔 {len(t):,} 筆，{(STATE / f'px_{mk}.parquet').stat().st_size / 1e6:.0f} MB")


def fetch(syms, start, size=200):
    """向 Yahoo 抓日線；漏掉的補抓一次。最後一天收盤價可能是空的，先留著等官方行情補。"""
    out = {}
    def go(L, n):
        for i in range(0, len(L), n):
            part = L[i:i + n]
            for k in range(3):
                try: df = _yf.download(part, start=str(start)[:10], auto_adjust=False, group_by="ticker", threads=True, progress=False); break
                except Exception as e: say("重試", str(e)[:90]); time.sleep(4 * (k + 1))  # noqa: BLE001
            else: continue
            for t in part:
                try: f = df[t] if isinstance(df.columns, pd.MultiIndex) else df
                except KeyError: continue
                f = f.reindex(columns=COL).dropna(subset=["Open", "Close"], how="all").astype("float64")
                if len(f): f.index = pd.DatetimeIndex(f.index).tz_localize(None).normalize(); out[t] = f[~f.index.duplicated(keep="last")]
    go(syms, size); miss = [s for s in syms if s not in out]
    if miss: say(f"{len(miss)} 檔補抓"); time.sleep(15 if len(miss) > 20 else 2); go(miss, 50)
    return out


def official():
    """證交所與櫃買的當日收盤行情：{代號: (日期, 開, 高, 低, 收, 量)}，名稱另存 NAME。證交所的 OpenAPI 晚一天，改用當日檔。"""
    f = lambda x: float(str(x).replace(",", "")); day = lambda s: pd.Timestamp(int(s[:3]) + 1911, int(s[3:5]), int(s[5:7])); out = {}
    def twse():
        r = requests.get("https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY_ALL?response=open_data", headers=UA, timeout=40); r.raise_for_status()
        for x in csv.reader(io.StringIO(r.content.decode("utf-8-sig"))):
            if len(x) > 9 and x[0].isdigit(): yield x[1].strip() + ".TW", x[2], x[0], x[5], x[6], x[7], x[8], x[3]
    def tpex():
        r = requests.get("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes", headers=UA, timeout=60); r.raise_for_status()
        for x in r.json(): yield x["SecuritiesCompanyCode"].strip() + ".TWO", x["CompanyName"], x["Date"], x["Open"], x["High"], x["Low"], x["Close"], x["TradingShares"]
    for nm, g in (("上市", twse), ("上櫃", tpex)):
        for k in range(3):
            try:
                n = len(out)
                for s, nm_, d, o, h, l, c, v in g():
                    if not TW.fullmatch(s): continue
                    NAME[s] = nm_.strip()
                    try: out[s] = (day(d), f(o), f(h), f(l), f(c), f(v))
                    except ValueError: pass
                say(nm, "官方收盤行情", len(out) - n, "檔", max((x[0] for x in out.values()), default="")); break
            except Exception as e: say(nm, "官方行情失敗", str(e)[:120]); time.sleep(5)  # noqa: BLE001
    return out


def us_close(S, syms):
    """Yahoo 缺美股最後一天時，用 TradingView 的收盤行情補。Yahoo 已有九成就不用"""
    end = cutoff("us"); n = sum(s in S and len(S[s]) and S[s].index[-1] >= end and S[s]["Close"].iloc[-1] > 0 for s in syms)
    if end.dayofweek > 4 or n >= .9 * len(syms): return {}
    col, out = ["name", "close", "open", "high", "low", "volume", "time"], {}
    try:
        for q in ({"filter": [{"left": "market_cap_basic", "operation": "egreater", "right": 5e8}], "range": [0, 8000]}, {"symbols": {"tickers": ["AMEX:SPY"]}, "range": [0, 5]}):
            r = requests.post("https://scanner.tradingview.com/america/scan", json={"columns": col, "markets": ["america"], **q}, headers=UA, timeout=60); r.raise_for_status()
            for x in r.json()["data"]:
                c, p, o, h, l, v, t = x["d"]; s = c.replace(".", "-").replace("/", "-")
                if not all(k and k > 0 for k in (p, o, h, l, t)) or pd.Timestamp(t, unit="s", tz="America/New_York").tz_localize(None).normalize() != end: continue
                out.setdefault(s, (end, o, h, l, p, v or 0))
        say(f"Yahoo 只有 {n}/{len(syms)} 檔有 {end:%Y-%m-%d} 收盤價，TradingView 有 {sum(s in out for s in syms)} 檔")
    except Exception as e: say("美股收盤行情失敗", str(e)[:120])  # noqa: BLE001
    return out


def index_close(S):
    """加權指數最後幾天以證交所公布的收盤為準"""
    f = S.get("^TWII")
    if f is None: return
    try:
        r = requests.get("https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?response=json", headers=UA, timeout=30).json(); f = f.copy()
        for x in r["data"]:
            y, m, d = x[0].split("/"); t, c = pd.Timestamp(int(y) + 1911, int(m), int(d)), float(x[4].replace(",", ""))
            if t in f.index: f.loc[t, ["Close", "Adj Close"]] = c
            elif t > f.index[0]: f.loc[t] = [c, c, c, c, c, 0]
        S["^TWII"] = f.sort_index()
    except Exception as e: say("加權指數官方收盤抓取失敗", str(e)[:90])  # noqa: BLE001


def patch(S, off):
    """用官方收盤價補最後一天。開高低量若 Yahoo 已有就保留（成交量的統計口徑不同，混用會讓量比失真）"""
    fill = fix = 0
    for s, (d, o, h, l, c, v) in off.items():
        f = S.get(s)
        if f is None or not len(f) or d < f.index[-1]: continue
        if d in f.index:
            r = f.loc[d].copy()
            if not r["Close"] > 0: fill += 1
            elif abs(r["Close"] / c - 1) > 5e-4: fix += 1
            else: continue
            r["Open"], r["Volume"] = (r["Open"] if r["Open"] > 0 else o), (r["Volume"] if r["Volume"] > 0 else v)
            r["High"], r["Low"], r["Close"], r["Adj Close"] = max(x for x in (r["High"], h, c) if x == x), min(x for x in (r["Low"], l, c) if x == x), c, c
            S[s] = f = f.copy(); f.loc[d] = r
        else: S[s] = pd.concat([f, pd.DataFrame([[o, h, l, c, c, v]], index=[d], columns=COL)]); fill += 1
    say(f"官方收盤補上 {fill} 檔、修正 {fix} 檔")


def tidy(S, mk, syms):
    """去掉沒有收盤價與還沒收盤的 K 棒；最後一天不到九成就整天不用。回傳 (最後交易日, 涵蓋率)"""
    end = cutoff(mk)
    for s in syms:
        f = S.get(s)
        if f is None: continue
        ok = (f["Close"] > 0).to_numpy() & (f.index <= end)
        if not ok.all(): S[s] = f[ok]
    n = pd.Series([S[s].index[-1] for s in syms if s in S and len(S[s])]).value_counts().sort_index()
    if not len(n): return None, 0
    live = n[n.index >= n.index[-1] - pd.Timedelta(days=10)].sum(); d = n.index[-1]
    while n[d] < .9 * live and (n.index < d).any():
        p = n.index[n.index < d][-1]; say(f"{d:%Y-%m-%d} 只有 {n[d]}/{live} 檔有價格，不採用")
        for s in syms:
            if s in S and len(S[s]) and S[s].index[-1] == d: S[s] = S[s].iloc[:-1]
        n = pd.Series([S[s].index[-1] for s in syms if s in S and len(S[s])]).value_counts().sort_index(); d = n.index[-1]
        if p == d and n[d] >= .9 * live: break
    return d, n[d] / live


def symbols(mk):
    """這個市場要更新的標的。台股用官方行情的清單；美股用個股資料的清單（市值 10 億美元以上）加上基準 ETF"""
    if mk == "tw":
        f = STATE / "tw_names.json"; off = official(); old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        if sum(s.endswith(".TW") for s in NAME) < 900 or sum(s.endswith(".TWO") for s in NAME) < 700: NAME.update({k: v for k, v in old.items() if k not in NAME})   # 其中一邊抓不到，沿用上次的清單
        STATE.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(NAME, ensure_ascii=False), encoding="utf-8"); return ["^TWII", *NAME, *(s for s in extra() if mk_of(s) == "tw")], off
    ix = json.loads(Path(os.environ.get("STOCK_DATA") or Path(__file__).resolve().parents[1] / "stock/data").joinpath("index.json").read_text(encoding="utf-8"))
    return list(dict.fromkeys(["SPY", *(t["symbol"] for t in ix["tickers"] if t["mkt"] == "美股"), *(s for s in extra() if mk_of(s) == "us")])), {}


def names():
    """台股 {代號: 名稱}，上市 .TW、上櫃 .TWO"""
    return json.loads((STATE / "tw_names.json").read_text(encoding="utf-8"))


def extra():
    """自行新增的標的 {代號: 名稱}，見 pipeline/extra.csv（由網站的 SN 工具或手動加入）"""
    f = Path(__file__).resolve().parent / "extra.csv"
    return {x[0].strip().upper(): (x[1].strip() if len(x) > 1 else x[0].strip()) for x in (l.split(",", 1) for l in f.read_text(encoding="utf-8").splitlines() if l.strip() and l[0] != "#")} if f.exists() else {}


ccy = lambda s: {"TW": "TWD", "TWO": "TWD", "T": "JPY", "HK": "HKD", "L": "GBP", "KS": "KRW"}.get(s.partition(".")[2], "USD")


def update(mk, syms, off=None):
    S = load(mk); syms = list(dict.fromkeys(syms)); old = [s for s in syms if s in S and len(S[s]) > 5]; new = [s for s in syms if s not in set(old)]; t0 = time.time()
    if old:
        last = max(S[s].index[-1] for s in old); got = fetch(old, last - pd.Timedelta(days=14)); redo = []
        for s in old:
            a, b = S[s], got.get(s)
            if b is None: continue
            b = b[b["Close"] > 0] if not (b["Close"].iloc[-1] > 0) and len(b) > 1 else b; j = a.index.intersection(b.index[b["Close"] > 0])
            x, y = a.loc[j, ["Close", "Adj Close"]].to_numpy(), b.loc[j, ["Close", "Adj Close"]].to_numpy()
            if not len(j) or np.nanmax(np.abs(x / y - 1)) > 5e-4: redo.append(s); continue   # 除權息或分割，歷史價格會整段改變
            S[s] = pd.concat([a[a.index < b.index[0]], b, a[a.index > b.index[-1]]])   # Yahoo 有時把已收盤的最後一天清空，手上有的就留著
        if redo: say(f"{len(redo)} 檔還原價有變動，重抓歷史"); new += redo
    if new: S.update(fetch(new, START))
    end = cutoff(mk)
    for s in syms:   # 先拿掉盤中的 K 棒，不然補價時會以為最後一天已經有了
        if s in S and len(S[s]) and S[s].index[-1] > end: S[s] = S[s][S[s].index <= end]
    if mk == "tw": patch(S, off or official()); index_close(S)
    else: patch(S, us_close(S, syms))
    d, cov = tidy(S, mk, syms); save(mk)
    say(mk, f"最後交易日 {d:%Y-%m-%d}，涵蓋 {cov:.1%}，{time.time() - t0:.0f} 秒"); return d, cov


def download(tickers, start=None, end=None, period=None, auto_adjust=True, **_):
    one = isinstance(tickers, str); L = [tickers] if one else list(tickers); out = {}
    for mk in {mk_of(s) for s in L}:
        S = load(mk); need = [s for s in L if mk_of(s) == mk and s not in S]
        if need:
            S.update(fetch(need, START))
            if mk == "tw": patch(S, official())
            tidy(S, mk, need); save(mk)
    t0 = pd.Timestamp(start) if start else pd.Timestamp.now().normalize() - pd.DateOffset(months=int(period[:-2])) if str(period).endswith("mo") else pd.Timestamp.now().normalize() - pd.DateOffset(years=int((period or "3y")[:-1]))
    for s in L:
        f = _S[mk_of(s)].get(s)
        if f is None or not len(f): continue
        f = f[f.index >= t0]
        if auto_adjust:
            k = f["Adj Close"] / f["Close"]; f = pd.DataFrame({"Open": f["Open"] * k, "High": f["High"] * k, "Low": f["Low"] * k, "Close": f["Adj Close"], "Volume": f["Volume"]})
        if len(f): out[s] = f
    return (out.get(tickers, pd.DataFrame(columns=COL)) if one else pd.concat(out, axis=1) if out else pd.DataFrame())


class _Y:
    """其餘功能照用 yfinance"""
    download = staticmethod(download)
    def __getattr__(self, k): return getattr(_yf, k)


yf = _Y()

if __name__ == "__main__":
    mk = sys.argv[1]; d, cov = update(mk, *symbols(mk))
    (STATE / f"px_{mk}.json").write_text(json.dumps({"date": f"{d:%Y-%m-%d}", "cov": round(cov, 4)}))
    if cov < .9: sys.exit(f"::error::{mk} 股價不完整，沿用網站上一版")
