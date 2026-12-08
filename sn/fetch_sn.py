"""SN 走勢圖:抓 tickers.csv 裡每個標的近 3 年的每日收盤價,存成 data/*.json 給 sn/index.html 讀。

用法
  python fetch_sn.py                         # 依 tickers.csv 抓全部
  python fetch_sn.py --add "6488 環球晶, AAPL 蘋果"   # 先加進 tickers.csv 再抓(純數字自動判斷 .TW / .TWO)
  python fetch_sn.py --remove "INTC"
  python fetch_sn.py --mirror https://.../sn/     # 不抓 Yahoo,從線上網站複製上一版資料(排程中途失敗時用)
  python fetch_sn.py --universe --prev https://.../sn/
      # 另外加入全部台股(上市 + 上櫃股票、ETF)與美股 S&P 500 + Nasdaq 100,網頁打代碼就能直接用;
      # 這次沒抓到的標的沿用 --prev 網站上的上一版
"""
import argparse
import csv
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIST = HERE / "tickers.csv"
OUT = HERE / "data"
YEARS = 3
BATCH = 150
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
EPOCH = dt.date(1970, 1, 1)


def read_list():
    rows = []
    for line in LIST.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        sym, _, name = line.partition(",")
        rows.append((sym.strip().upper(), name.strip()))
    return rows


def write_list(rows):
    head = [l for l in LIST.read_text(encoding="utf-8").splitlines() if l.lstrip().startswith("#")]
    LIST.write_text("\n".join(head + [f"{s},{n}" for s, n in rows]) + "\n", encoding="utf-8")


def file_name(sym):
    return re.sub(r"[^A-Za-z0-9._-]", "_", sym) + ".json"


def code_of(sym):
    """顯示用代碼:2330.TW / 6488.TWO / TSM → 2330 / 6488 / TSM;其他市場保留後綴。"""
    base, _, suf = sym.partition(".")
    return base if suf in ("", "TW", "TWO") else sym


def market_of(sym):
    suf = sym.partition(".")[2]
    return {"": "美股", "TW": "台股", "TWO": "台股"}.get(suf, "其他")


def currency_of(sym):
    suf = sym.partition(".")[2]
    return {"": "USD", "TW": "TWD", "TWO": "TWD", "T": "JPY", "HK": "HKD", "L": "GBP"}.get(suf, "")


def download(symbols, retry=None):
    """retry:只有這些代碼漏抓時逐檔補抓(None = 全部)。"""
    import pandas as pd
    import yfinance as yf
    start = (dt.date.today() - dt.timedelta(days=int(365.25 * YEARS) + 10)).isoformat()
    got = {}

    def once(part):
        try:
            df = yf.download(part, start=start, auto_adjust=False, group_by="ticker",
                             threads=True, progress=False)
        except Exception as e:  # noqa: BLE001
            print("  download error:", e, flush=True)
            return
        for s in part:
            try:
                sub = df[s] if isinstance(df.columns, pd.MultiIndex) else df
            except KeyError:
                continue
            c = sub["Close"].dropna()
            if len(c) >= 5:
                idx = pd.DatetimeIndex(c.index).tz_localize(None).normalize()
                px = sorted({(d.date() - EPOCH).days: round(float(v), 4) for d, v in zip(idx, c.values)}.items())
                got[s] = [list(p) for p in px]

    for k in range(0, len(symbols), BATCH):
        once(symbols[k:k + BATCH])
        if len(symbols) > BATCH:
            print(f"[sn] 下載 {min(k + BATCH, len(symbols))}/{len(symbols)},已取得 {len(got)}", flush=True)
    miss = [s for s in symbols if s not in got]
    if retry is not None:
        miss = [s for s in miss if s in retry]
    if miss:
        print(f"[sn] {len(miss)} 檔補抓:{miss}", flush=True)
        time.sleep(15)
        for s in miss:
            once([s])
    return got


def _get(url, **kw):
    import requests
    for k in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=40, **kw)
            r.raise_for_status()
            return r
        except Exception as e:  # noqa: BLE001
            print(f"  {url} 失敗({e}),重試", flush=True)
            time.sleep(5 * (k + 1))
    return None


TW_CODE = re.compile(r"(\d{4}|00\d{2,4}[A-Z]?)")   # 一般股票 4 碼、ETF 00 開頭;排除權證等 6 碼


def tw_universe():
    out = []
    r = _get("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL")
    if r is not None:
        n0 = len(out)
        for x in r.json():
            c, n = str(x.get("Code", "")).strip(), str(x.get("Name", "")).strip()
            if TW_CODE.fullmatch(c):
                out.append((c + ".TW", n))
        print(f"[sn] 上市 {len(out) - n0} 檔", flush=True)
    else:
        print("::warning::上市股票清單抓取失敗", flush=True)
    r = _get("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes")
    if r is not None:
        n0 = len(out)
        for x in r.json():
            c, n = str(x.get("SecuritiesCompanyCode", "")).strip(), str(x.get("CompanyName", "")).strip()
            if TW_CODE.fullmatch(c):
                out.append((c + ".TWO", n))
        print(f"[sn] 上櫃 {len(out) - n0} 檔", flush=True)
    else:
        print("::warning::上櫃股票清單抓取失敗", flush=True)
    return out


def us_universe():
    import io
    import pandas as pd
    out = []
    out += nasdaq_api()
    for url in ("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",):
        r = _get(url)
        if r is None:
            print(f"::warning::{url} 抓取失敗", flush=True)
            continue
        try:
            tabs = pd.read_html(io.StringIO(r.text))
            tab = sym_col = name_col = None
            for t in tabs:   # 欄名會改版:代碼欄 Symbol / Ticker,名稱欄 Security / Company / Name
                if isinstance(t.columns, pd.MultiIndex):
                    t.columns = [c[-1] for c in t.columns]
                cols = [str(c).strip() for c in t.columns]
                t.columns = cols
                s = next((c for c in cols if c in ("Symbol", "Ticker", "Ticker symbol")), None)
                n = next((c for c in cols if c in ("Security", "Company", "Name", "Company name")), None)
                if s and n and len(t) >= 90:
                    tab, sym_col, name_col = t, s, n
                    break
            if tab is None:
                raise ValueError("找不到成分股表格,表格欄位:" + " | ".join(",".join(map(str, t.columns))[:80] for t in tabs[:6]))
        except Exception as e:  # noqa: BLE001
            print(f"::warning::{url} 解析失敗:{e}", flush=True)
            continue
        for s, n in zip(tab[sym_col], tab[name_col]):
            s = str(s).strip().upper().replace(".", "-")
            if re.fullmatch(r"[A-Z][A-Z0-9-]{0,6}", s):
                out.append((s, str(n).strip()))
        print(f"[sn] {url.rsplit('/', 1)[1]} {len(tab)} 檔", flush=True)
    return out


def nasdaq_api():
    """Nasdaq 官方 API:Nasdaq-100 成分股 + 三大交易所市值 100 億美元以上的股票(含台積電等 ADR)。"""
    out = []
    h = {**UA, "Accept": "application/json, text/plain, */*"}
    import requests
    try:
        r = requests.get("https://api.nasdaq.com/api/quote/list-type/nasdaq100", headers=h, timeout=30)
        rows = r.json()["data"]["data"]["rows"]
        out += [(x["symbol"].strip().upper().replace("/", "-").replace(".", "-"), x.get("companyName", "").strip()) for x in rows]
        print(f"[sn] Nasdaq-100 {len(rows)} 檔", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"::warning::Nasdaq-100 清單抓取失敗:{e}", flush=True)
    n0 = len(out)
    for ex in ("nasdaq", "nyse", "amex"):
        try:
            r = requests.get("https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=10000&offset=0"
                             f"&exchange={ex}&download=true", headers=h, timeout=30)
            for x in r.json()["data"]["rows"]:
                s, n = (x.get("symbol") or "").strip().upper().replace("/", "-"), (x.get("name") or "").strip()
                try:
                    cap = float(x.get("marketCap") or 0)
                except ValueError:
                    cap = 0
                if cap >= 1e10 and re.fullmatch(r"[A-Z][A-Z0-9-]{0,6}", s) and "warrant" not in n.lower():
                    out.append((s, n))
        except Exception as e:  # noqa: BLE001
            print(f"::warning::Nasdaq screener({ex})抓取失敗:{e}", flush=True)
    print(f"[sn] 美股市值 100 億美元以上 {len(out) - n0} 檔", flush=True)
    return out


def load_prev(url, files):
    """從網站上一版補上這次沒抓到的標的(平行下載)。"""
    from concurrent.futures import ThreadPoolExecutor
    import requests
    url = url.rstrip("/") + "/data/"

    def one(f):
        try:
            r = requests.get(url + f, timeout=30)
            return f, (r.json()["px"] if r.ok else None)
        except Exception:  # noqa: BLE001
            return f, None
    with ThreadPoolExecutor(16) as ex:
        return {f: px for f, px in ex.map(one, files) if px}


def resolve(code):
    """純數字台股代碼 → 先試上市 .TW,沒資料再試上櫃 .TWO。"""
    code = code.strip().upper()
    if not re.fullmatch(r"\d{4,6}[A-Z]?", code):
        return code if download([code]) else None
    for suf in (".TW", ".TWO"):
        if download([code + suf]):
            return code + suf
    return None


def yahoo_name(sym):
    """沒給名稱時用 Yahoo 的簡稱(英文)。"""
    try:
        import yfinance as yf
        info = yf.Ticker(sym).info
        return (info.get("shortName") or info.get("longName") or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def parse_items(text):
    out = []
    for part in re.split(r"[,,;;\n]+", text or ""):
        part = part.strip()
        if not part:
            continue
        sym, _, name = part.partition(" ")
        out.append((sym.strip(), name.strip()))
    return out


def mirror(url):
    import requests
    url = url.rstrip("/") + "/data/"
    idx = requests.get(url + "index.json", timeout=30)
    idx.raise_for_status()
    OUT.mkdir(exist_ok=True)
    (OUT / "index.json").write_bytes(idx.content)
    from concurrent.futures import ThreadPoolExecutor

    def one(f):
        r = requests.get(url + f, timeout=30)
        r.raise_for_status()
        (OUT / f).write_bytes(r.content)
    with ThreadPoolExecutor(16) as ex:
        list(ex.map(one, [t["file"] for t in idx.json()["tickers"]]))
    print(f"[sn] 已從 {url} 複製 {len(idx.json()['tickers'])} 檔", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--add", default="")
    ap.add_argument("--remove", default="")
    ap.add_argument("--mirror", default="")
    ap.add_argument("--universe", action="store_true")
    ap.add_argument("--prev", default="")
    a = ap.parse_args()
    if a.mirror:
        return mirror(a.mirror)

    rows = read_list()
    if a.add or a.remove:
        rm = {s.upper() for s, _ in parse_items(a.remove)}
        rows = [r for r in rows if r[0] not in rm and code_of(r[0]) not in rm]
        have = {s for s, _ in rows}
        bad = []
        for s, n in parse_items(a.add):
            sym = resolve(s)
            if not sym:
                print(f"::error::{s} 在 Yahoo 找不到資料,沒有加入(台股請用數字代碼,美股用英文代碼)", flush=True)
                bad.append(s)
                continue
            n = n or yahoo_name(sym)
            if sym in have:
                rows = [(x, n or y) if x == sym else (x, y) for x, y in rows]
            else:
                rows.append((sym, n)); have.add(sym)
            print(f"[sn] 加入 {sym} {n}", flush=True)
        if bad:
            sys.exit(f"[sn] 找不到:{', '.join(bad)};清單沒有變更")
        write_list(rows)

    core = [s for s, _ in rows]
    names = dict(rows)
    if a.universe:
        have = set(core)
        for s, n in tw_universe() + us_universe():
            if s not in have:
                rows.append((s, n)); have.add(s); names[s] = n
            elif not names.get(s):
                names[s] = n
        print(f"[sn] 共 {len(rows)} 檔(清單 {len(core)} + 全市場)", flush=True)
    px = download([s for s, _ in rows], retry=set(core))
    if a.prev:
        miss = [s for s, _ in rows if s not in px]
        if miss:
            old = load_prev(a.prev, [file_name(s) for s in miss])
            for s in miss:
                if file_name(s) in old:
                    px[s] = old[file_name(s)]
            print(f"[sn] {len(miss)} 檔這次沒抓到,沿用上一版 {sum(file_name(s) in old for s in miss)} 檔", flush=True)
    OUT.mkdir(exist_ok=True)
    for f in OUT.glob("*.json"):
        f.unlink()
    index = []
    for s, _ in rows:
        if s not in px:
            if s in core:
                print(f"::warning::{s} 抓不到資料(代碼錯誤或已下市?)", flush=True)
            continue
        name = names.get(s) or code_of(s)
        rec = {"symbol": s, "code": code_of(s), "name": name, "mkt": market_of(s), "ccy": currency_of(s), "px": px[s]}
        (OUT / file_name(s)).write_text(json.dumps(rec, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        index.append({k: rec[k] for k in ("symbol", "code", "name", "mkt", "ccy")} |
                     {"file": file_name(s), "first": px[s][0][0], "last": px[s][-1][0], "n": len(px[s])})
    if not index or sum(r["symbol"] in core for r in index) < len(core) * 0.8:
        sys.exit("[sn] 清單內的標的大多沒抓到資料,這次不更新")
    tw = dt.timezone(dt.timedelta(hours=8))
    (OUT / "index.json").write_text(json.dumps(
        {"updated": dt.datetime.now(tw).strftime("%Y-%m-%d %H:%M"), "tickers": index},
        ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"[sn] 完成 {len(index)}/{len(rows)} 檔", flush=True)


if __name__ == "__main__":
    main()
