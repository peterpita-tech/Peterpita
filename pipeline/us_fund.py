"""美股強勢股儀表板要用的兩份資料，存進 OUT_DIR：
    usq.parquet     每季營收與淨利（SEC 財報，sec_data.panel）
    short.parquet   空單餘額（FINRA，每月 15 日與月底結算，約七個交易日後公布），留最近 14 個月
哪一份抓不到，就沿用上一次的檔案。
"""
import datetime as dt
import io
import os
import sys
import traceback
from pathlib import Path

import pandas as pd
import requests

OUT = Path(os.environ.get("OUT_DIR") or "out")
URL = "https://cdn.finra.org/equity/otcmarket/biweekly/shrt{}.csv"
KEEP = 28                               # 期數


def short_read(b, name=""):
    """FINRA 的檔案整理成 s、d、sh 股數、chg 變動比率、dtc 回補天數。分割過的那一期不算變動"""
    f = pd.read_csv(io.StringIO(b.decode("utf-8", "replace").replace('"', "")), sep="|", dtype=str, quoting=3, on_bad_lines="skip", keep_default_na=False, na_values=[""]); f = f[f.symbolCode.notna() & ~f.marketClassCode.astype(str).str.startswith("OTC")]
    n = lambda c: pd.to_numeric(f[c], errors="coerce"); p, q = n("currentShortPositionQuantity"), n("previousShortPositionQuantity"); chg = (p / q - 1).where((q > 0) & f.stockSplitFlag.isna())
    return pd.DataFrame({"s": f.symbolCode.str.replace(r"[^A-Z0-9]", "", regex=True), "d": pd.to_datetime(f.settlementDate), "sh": p, "chg": chg, "dtc": n("daysToCoverQuantity")}).drop_duplicates("s", keep="last").reset_index(drop=True)


def short():
    p = OUT / "short.parquet"; o = pd.read_parquet(p) if p.exists() else None; have = [] if o is None else sorted(o.d.dt.date.unique()); L = [] if o is None else [o]; t = dt.date.today(); y, m, want = t.year, t.month, []
    while len(want) < KEEP + 2:
        e = dt.date(y + m // 12, m % 12 + 1, 1) - dt.timedelta(1); want += [x for x in (e, dt.date(y, m, 15)) if x < t]; y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    for w in want[:KEEP]:
        if any(0 <= (w - h).days <= 5 for h in have): continue
        for k in range(6):                                          # 結算日遇假日往前移
            r = requests.get(URL.format(f"{w - dt.timedelta(k):%Y%m%d}"), timeout=60)
            if r.status_code == 200: L.append(short_read(r.content)); print("空單", w - dt.timedelta(k), len(L[-1])); break
    f = pd.concat(L).drop_duplicates(["s", "d"], keep="last"); d = sorted(f.d.unique())[-KEEP:]; f = f[f.d.isin(d)].copy(); f["a"] = f.d; f.to_parquet(p, compression="zstd", index=False); print(f"空單餘額到 {pd.Timestamp(d[-1]):%Y-%m-%d}，{len(d)} 期")


def quarters():
    import sec_data
    q = sec_data.panel(pd.Timestamp.today().year - 4)
    if q.s.nunique() < 3000: raise RuntimeError(f"季報只有 {q.s.nunique()} 檔")
    q.to_parquet(OUT / "usq.parquet", compression="zstd", index=False)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True); bad = 0
    for f in (quarters, short):
        try: f()
        except Exception: traceback.print_exc(); bad += 1  # noqa: BLE001
    sys.exit(bad == 2)
