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


def dump(name, obj):
    p = OUT / name; p.parent.mkdir(parents=True, exist_ok=True); t = p.with_suffix(".tmp")
    t.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=str), encoding="utf-8"); t.replace(p); print(f"[out] {name} {p.stat().st_size / 1e3:,.0f} KB", flush=True)


NEWS = Path(os.environ.get("NEWS_DIR") or ROOT / "news_out")
