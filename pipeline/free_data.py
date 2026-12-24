"""免費公開資料:Yahoo Finance 股價、公開資訊觀測站月營收與財報彙總表。

不需要任何帳號或憑證。觀測站的歷史資料不會變動,抓過就存在 .cache/,之後只補新的月份 / 季度。
所有基本面資料都以「公告期限」當作可用日期,避免回測偷看未來。
"""
import io
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import requests

import px

CACHE = Path(os.environ.get("MOPS_CACHE") or Path(__file__).resolve().parent / ".cache")

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"}
MOPS = "https://mopsov.twse.com.tw"
MKTS = {"上市": "sii", "上櫃": "otc"}
CODE = re.compile(r"^\d{4}$")


def _num(s):
    return pd.to_numeric(pd.Series(s).astype(str).str.replace(",", "").str.strip(), errors="coerce")


def _flat(cols):
    return [" ".join(str(x) for x in c if not str(x).startswith("Unnamed")) if isinstance(c, tuple) else str(c)
            for c in cols]


def _get(url, method="get", data=None, tries=4):
    """觀測站偶爾回「查詢過於頻繁」,遇到就等久一點重試。"""
    for i in range(tries):
        try:
            r = requests.request(method, url, data=data, headers=UA, timeout=60)
            if r.status_code == 200 and "頻繁" not in r.text[:3000]:
                return r
            if r.status_code == 404:                       # 頁面不存在(還沒公布):不用重試
                return None
            print(f"  [retry {i + 1}] HTTP {r.status_code}{' 查詢過於頻繁' if '頻繁' in r.text[:3000] else ''}", flush=True)
        except requests.RequestException as e:
            print(f"  [retry {i + 1}] {e}", flush=True)
        time.sleep(15 * (i + 1))
    return None


# ---------------------------------------------------------------- prices
def get_universe():
    """上市、上櫃普通股（4 碼）"""
    return [{"code": s.split(".")[0], "name": n, "mkt": "上市" if s.endswith(".TW") else "上櫃"} for s, n in px.names().items() if re.match(r"[1-9]\d{3}\.", s)]


def prices(sym, mk, start="2018-01-01"):
    """sym：{代碼: Yahoo 代號}。回傳原始收盤 close、還原後的 adj / open / high / low，以及成交量 volume，欄為代碼。"""
    S = px.load(mk); t0 = pd.Timestamp(start); F = {c: S[s][S[s].index >= t0] for c, s in sym.items() if s in S}; F = {c: f for c, f in F.items() if len(f)}
    idx = pd.DatetimeIndex(sorted(set().union(*(f.index for f in F.values())))); at = {c: idx.get_indexer(f.index) for c, f in F.items()}
    def wide(col):
        a = np.full((len(idx), len(F)), np.nan)
        for j, (c, f) in enumerate(F.items()): a[at[c], j] = f[col].to_numpy()
        return pd.DataFrame(a, index=idx, columns=list(F))
    close, adj = wide("Close"), wide("Adj Close"); k = (adj / close).where(close > 0)
    out = {"close": close, "adj": adj, "open": wide("Open") * k, "high": wide("High") * k, "low": wide("Low") * k, "volume": wide("Volume")}
    ok = complete_days(close); return {n: v[ok] for n, v in out.items()}


def complete_days(close):
    """Yahoo 偶爾整天缺資料(例:台股 2025/8/1),或收盤後數小時內最後一天只有少數股票有值。
    這種日子留著會讓 rolling(20/200/252) 整段變成空值、選股全部落空,所以整天剔除:
    平常日有值檔數 < 前後 61 天中位數的 50%;最後一天 < 90%。"""
    n = close.notna().sum(axis=1)
    med = n.rolling(61, center=True, min_periods=1).median()
    ok = n >= 0.5 * med
    ok.iloc[-1] = n.iloc[-1] >= 0.9 * med.iloc[-1]
    if (~ok).any():
        print("[price] 剔除資料不完整的日子:", ", ".join(d.strftime("%Y-%m-%d") for d in ok.index[~ok]), flush=True)
    return ok


# ---------------------------------------------------------------- monthly revenue
SEED = Path(__file__).resolve().parent / "rev_tw.parquet"      # 2017 年起的月營收（公開資訊觀測站），不用每次重抓


def _revenue_page(mkt, roc_y, m, kind=0):
    """kind 0 = 本國公司,1 = 外國公司來台上市(KY)"""
    path = CACHE / "rev2" / f"{mkt}{kind}_{roc_y}_{m:02d}.pkl"
    if path.exists():
        return pd.read_pickle(path)
    r = _get(f"{MOPS}/nas/t21/{mkt}/t21sc03_{roc_y}_{m}_{kind}.html")
    if r is None:
        return None
    r.encoding = "big5hkscs"
    try:
        tables = pd.read_html(io.StringIO(r.text))
    except ValueError:
        return None
    rows, industry = [], ""
    for t in tables:
        cols = _flat(t.columns)
        if t.shape[1] == 2 and cols[0].startswith("產業別"):
            industry = cols[0].split("：", 1)[-1]
            continue
        if t.shape[1] < 7 or not any("代號" in c for c in cols):
            continue
        t.columns = cols
        code_c = next(c for c in cols if "代號" in c)
        rev_c = next(c for c in cols if "當月營收" in c and "累計" not in c)
        ly_c = next(c for c in cols if "去年當月" in c)
        t = t[t[code_c].astype(str).str.match(r"^\d{4}$")]
        rows.append(pd.DataFrame({"code": t[code_c].astype(str), "rev": _num(t[rev_c]).values,
                                  "ly": _num(t[ly_c]).values, "industry": industry}))
    if not rows:
        return None
    df = pd.concat(rows, ignore_index=True).drop_duplicates("code")
    path.parent.mkdir(parents=True, exist_ok=True)
    today = pd.Timestamp.today()
    # 兩個月前以前的資料不會再變,才寫進快取
    if (today.year - (roc_y + 1911)) * 12 + today.month - m >= 2:
        df.to_pickle(path)
    return df


def monthly_revenue(start_year=2018):
    """回傳 (當月營收, 年增率%, 產業別);索引 = 次月 10 日(公告期限)。
    歷史資料用 rev_tw.parquet,之後的月份向觀測站抓;產業別取最近一個月的分類。"""
    f = pd.read_parquet(SEED); f["code"] = f["code"].astype(str); f = f[f["ym"] >= start_year * 100]
    last = int(f["ym"].max()); today = pd.Timestamp.today(); months, y, m = [], last // 100, last % 100     # 從種子檔的最後一個月開始,順便取得產業別
    while (y, m) < (today.year, today.month):
        months.append((y, m)); y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    jobs = [(mkt, y, m, k) for y, m in months for mkt in MKTS.values() for k in (0, 1)]
    print(f"[revenue] 種子檔到 {last},再抓 {len(months)} 個月", flush=True)
    with ThreadPoolExecutor(4) as ex:                      # 靜態頁面,4 條同時抓
        pages = dict(zip(jobs, ex.map(lambda j: _revenue_page(j[0], j[1] - 1911, j[2], j[3]), jobs)))
    industry, more = {}, []
    for (mkt, y, m, k), df in pages.items():
        if df is None: continue
        industry.update(df.set_index("code")["industry"].to_dict())
        if y * 100 + m > last: more.append(df.assign(ym=y * 100 + m)[["ym", "code", "rev", "ly"]])
    f = pd.concat([f, *more], ignore_index=True).drop_duplicates(["ym", "code"], keep="last")
    f["a"] = pd.to_datetime(f["ym"].astype(str), format="%Y%m") + pd.DateOffset(months=1) + pd.Timedelta(days=9)
    rev, ly = (f.pivot(index="a", columns="code", values=c).astype("float64").sort_index() for c in ("rev", "ly"))
    print(f"[revenue] {len(rev)} 個月,最近一期 {int(rev.iloc[-1].notna().sum())} 家", flush=True)
    return rev, (rev / ly.where(ly > 0) - 1) * 100, industry


# ---------------------------------------------------------------- financial statements
def _pick(cols, *patterns):
    for p in patterns:
        for c in cols:
            if re.search(p, c):
                return c
    return None


def _statement(mkt, roc_y, season, kind):
    """kind = sb04(綜合損益,累計值)/ sb05(資產負債)。"""
    path = CACHE / "fin" / f"{kind}_{mkt}_{roc_y}_{season}.pkl"
    if path.exists():
        return pd.read_pickle(path)
    form = dict(encodeURIComponent=1, step=1, firstin=1, off=1, isQuery="Y",
                TYPEK=mkt, year=str(roc_y), season=f"{season:02d}")
    r = _get(f"{MOPS}/mops/web/ajax_t163{kind}", "post", form)
    time.sleep(3)
    if r is None:
        return None
    try:
        tables = pd.read_html(io.StringIO(r.text))
    except ValueError:
        tables = []
    rows = []
    for t in tables:
        cols = _flat(t.columns)
        code_c = _pick(cols, r"代號")
        if code_c is None or t.shape[1] < 10:
            continue
        t.columns = cols
        t = t[t[code_c].astype(str).str.match(r"^\d{4}$")]
        if kind == "sb04":
            ni = _pick(cols, r"^淨利.*歸屬於母公司業主$")
            op = _pick(cols, r"^營業利益")
            eps = _pick(cols, r"基本每股盈餘")
            rows.append(pd.DataFrame({
                "code": t[code_c].astype(str).values,
                "ni": _num(t[ni]).values if ni else np.nan,
                "op": _num(t[op]).values if op else np.nan,
                "eps": _num(t[eps]).values if eps else np.nan}))
        else:
            eq = _pick(cols, r"歸屬於母公司業主.*權益", r"^權益總計$")
            rows.append(pd.DataFrame({"code": t[code_c].astype(str).values,
                                      "equity": _num(t[eq]).values if eq else np.nan}))
    if not rows:
        return None                                     # 還沒公告:不寫快取,下次再抓
    df = pd.concat(rows, ignore_index=True).drop_duplicates("code")
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_pickle(path)
    return df


DEADLINE = {1: (5, 15), 2: (8, 14), 3: (11, 14), 4: (3, 31)}   # 季報公告期限(Q4 = 隔年)


def _avail(year, season):
    mo, d = DEADLINE[season]
    return pd.Timestamp(year + (season == 4), mo, d)


def financials(start_year=2018):
    """回傳 dict 寬表(索引 = 公告期限):
    roe(近四季稅後淨利 ÷ 母公司權益,%)、op_growth(單季營業利益年增率,%)、eps_ttm(近四季 EPS)。"""
    today = pd.Timestamp.today()
    recs = []
    quarters = [(y, s) for y in range(start_year, today.year + 1) for s in (1, 2, 3, 4) if _avail(y, s) <= today]
    for n, (y, s) in enumerate(quarters, 1):
        print(f"[fin] {y}Q{s} ({n}/{len(quarters)})", flush=True)
        for mkt in MKTS.values():
            inc, bal = _statement(mkt, y - 1911, s, "sb04"), _statement(mkt, y - 1911, s, "sb05")
            if inc is None:
                print(f"  {mkt} 損益表沒抓到", flush=True)
                continue
            df = inc.merge(bal, on="code", how="left") if bal is not None else inc.assign(equity=np.nan)
            recs.append(df.assign(year=y, season=s))
    if not recs:
        raise RuntimeError("觀測站財報一筆都沒抓到")
    f = pd.concat(recs, ignore_index=True).drop_duplicates(["code", "year", "season"])
    f = f.sort_values(["code", "year", "season"])

    # 損益表是年初累計值 → 換算成單季
    for col in ("ni", "op", "eps"):
        prev = f.groupby(["code", "year"])[col].shift()
        f[col + "_q"] = np.where(f["season"] == 1, f[col], f[col] - prev)
    f["avail"] = [_avail(y, s) for y, s in zip(f["year"], f["season"])]
    f["qidx"] = f["year"] * 4 + f["season"]

    out = {}
    g = f.groupby("code")
    # 近四季合計:四季必須連續
    for col, name in (("ni_q", "ni_ttm"), ("eps_q", "eps_ttm")):
        roll = g[col].rolling(4).sum().reset_index(level=0, drop=True)
        f[name] = roll.where(f["qidx"] - g["qidx"].shift(3) == 3)
    f["roe"] = f["ni_ttm"] / f["equity"].where(f["equity"] > 0) * 100
    last_year = g["op_q"].shift(4)
    gap = f["qidx"] - g["qidx"].shift(4)
    f["op_growth"] = ((f["op_q"] - last_year) / last_year.abs() * 100).where(gap == 4)
    for col in ("roe", "op_growth", "eps_ttm"):
        w = f.pivot_table(index="avail", columns="code", values=col, aggfunc="last")
        out[col] = w.sort_index()
    print(f"[fin] {f['year'].min()}Q{f['season'].min()} ~ {f['year'].max()} 季,{f['code'].nunique()} 家")
    return out


def daily(frame, index):
    """把公告日索引的資料對齊到交易日(之後沿用到下一次公告)。"""
    full = frame.reindex(frame.index.union(index)).sort_index().ffill()
    return full.reindex(index)
