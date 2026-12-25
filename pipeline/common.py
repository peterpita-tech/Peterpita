"""各流程共用的路徑與小工具。輸出一律放在 out/，由 atlas/build.py 組成網站。"""
import json, math, os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ.get("OUT_DIR") or ROOT / "out")
STOCK = Path(os.environ.get("STOCK_DATA") or ROOT / "stock" / "data")
SITE = (os.environ.get("SITE") or "https://peterpita-tech.github.io/Peterpita").rstrip("/")


def num(v, nd=2):
    try: v = float(v)
    except (TypeError, ValueError): return None
    if math.isnan(v) or math.isinf(v): return None
    return int(round(v)) if nd == 0 else round(v, nd)


def repair(d):
    """在美股掛牌的外國公司，Yahoo 的幣別與股數常對不上，統一成股價幣別。重複執行結果不變。

    1. 報表其實已經是股價幣別（淡水河谷、巴西石油、慧洋），抓的時候又乘了一次匯率 → 除回去
    2. 市值用普通股數乘 ADR 價格，放大好幾倍（可口可樂 FEMSA）→ 本益比與股價淨值比都算出同一個倍數才修正
    3. 股價淨值比、股價營收比、EV 的分子分母是兩種幣別 → 用換算後的財報重算
    """
    q, fx, b, A, Q = d.get("quote") or {}, d.get("fx") or 1, d.get("bs") or {}, d.get("annual") or [], d.get("quarterly") or []
    m, lg = q.get("mcap"), lambda x: abs(math.log(x)); us = (d.get("profile") or {}).get("country") in (None, "United States") or str(d.get("symbol")).endswith((".TW", ".TWO"))
    if d.get("fix") or not m or (fx == 1 and us): return d
    d["fix"] = 1; last = lambda k: next((x[k] for x in reversed(A) if x.get(k)), None)
    def ttm(k):
        L = [x.get(k) for x in Q[-4:]]; return sum(L) if len(L) == 4 and None not in L and (int(Q[-1]["end"][:4]) - int(Q[-4]["end"][:4])) * 12 + int(Q[-1]["end"][5:7]) - int(Q[-4]["end"][5:7]) < 11 else None
    raw = q["ev"] / q["evRev"] if q.get("ev") and q.get("evRev") else m / q["ps"] if q.get("ps") else None; rev = ttm("rev") or last("rev"); ebitda = q["ev"] / q["evEbitda"] * fx if q.get("ev") and q.get("evEbitda") else None
    if fx != 1 and raw and rev and raw * rev > 0 and lg(raw * fx / rev) > 1 and lg(raw * fx * fx / rev) < .4:
        for x in A + Q: x.update({k: round(x[k] / fx) for k in ("rev", "gp", "opi", "ebit", "ni", "ocf", "capex", "fcf") if x.get(k) is not None})
        b.update({k: round(b[k] / fx) for k in ("debt", "cash", "equity", "leases") if b.get(k) is not None}); rev /= fx; y = last("rev"); d["fxs"] = 1
        for x in (d.get("est") or {}).get("rev") or []:
            if x.get("avg") and y: f = min((1, fx, 1 / fx), key=lambda f: lg(x["avg"] * f / y)); x.update({k: round(x[k] * f) for k in ("avg", "low", "high") if x.get(k)})
    ni, eq = ttm("ni") or last("ni"), b.get("equity"); a = m / q["pe"] / ni if q.get("pe") and ni else 0; c = m / q["pb"] / eq if q.get("pb") and eq else 0
    if not us and a > 2.5 and c > 2.5 and lg(a / c) < .25:
        n = min((3, 4, 5, 6, 8, 10, 15, 20, 25, 30, 50, 100), key=lambda n: lg(math.sqrt(a * c) / n)); z = m / n
        if q.get("ps"): q["ps"] = round(q["ps"] / n, 2)
        q["mcap"] = m = z
    if fx != 1:
        ev = m + b["debt"] - b["cash"] if b.get("debt") is not None and b.get("cash") is not None else None
        q.update({"pb": num(m / eq) if (eq or 0) > 0 else q.get("pb"), "ps": num(m / rev) if (rev or 0) > 0 else None, "ev": ev, "evEbitda": num(ev / ebitda) if ev and ebitda else None, "evRev": num(ev / rev) if ev and rev else None})
    return d


def dump(name, obj):
    p = OUT / name; p.parent.mkdir(parents=True, exist_ok=True); t = p.with_suffix(".tmp")
    t.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=str), encoding="utf-8"); t.replace(p); print(f"[out] {name} {p.stat().st_size / 1e3:,.0f} KB", flush=True)


NEWS = Path(os.environ.get("NEWS_DIR") or ROOT / "news_out")
