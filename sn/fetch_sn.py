"""SN 走勢圖:抓 tickers.csv 裡每個標的近 3 年的每日收盤價,存成 data/*.json 給 sn/index.html 讀。

用法
  python fetch_sn.py                         # 依 tickers.csv 抓全部
  python fetch_sn.py --add "6488 環球晶, AAPL 蘋果"   # 先加進 tickers.csv 再抓(純數字自動判斷 .TW / .TWO)
  python fetch_sn.py --remove "INTC"
  python fetch_sn.py --mirror https://.../sn/     # 不抓 Yahoo,從線上網站複製上一版資料(排程中途失敗時用)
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


def download(symbols):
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

    once(symbols)
    miss = [s for s in symbols if s not in got]
    if miss:
        print(f"[sn] {len(miss)} 檔補抓:{miss}", flush=True)
        time.sleep(15)
        for s in miss:
            once([s])
    return got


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
    for t in idx.json()["tickers"]:
        r = requests.get(url + t["file"], timeout=30)
        r.raise_for_status()
        (OUT / t["file"]).write_bytes(r.content)
    print(f"[sn] 已從 {url} 複製 {len(idx.json()['tickers'])} 檔", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--add", default="")
    ap.add_argument("--remove", default="")
    ap.add_argument("--mirror", default="")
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

    names = dict(rows)
    px = download([s for s, _ in rows])
    OUT.mkdir(exist_ok=True)
    for f in OUT.glob("*.json"):
        f.unlink()
    index = []
    for s, _ in rows:
        if s not in px:
            print(f"::warning::{s} 抓不到資料(代碼錯誤或已下市?)", flush=True)
            continue
        name = names.get(s) or code_of(s)
        rec = {"symbol": s, "code": code_of(s), "name": name, "mkt": market_of(s), "ccy": currency_of(s), "px": px[s]}
        (OUT / file_name(s)).write_text(json.dumps(rec, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        index.append({k: rec[k] for k in ("symbol", "code", "name", "mkt", "ccy")} |
                     {"file": file_name(s), "first": px[s][0][0], "last": px[s][-1][0], "n": len(px[s])})
    if not index:
        sys.exit("[sn] 沒有任何標的抓到資料")
    tw = dt.timezone(dt.timedelta(hours=8))
    (OUT / "index.json").write_text(json.dumps(
        {"updated": dt.datetime.now(tw).strftime("%Y-%m-%d %H:%M"), "tickers": index},
        ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"[sn] 完成 {len(index)}/{len(rows)} 檔", flush=True)


if __name__ == "__main__":
    main()
