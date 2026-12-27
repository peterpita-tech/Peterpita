"""隱含成長率（#/tools/g）：把股價拆成淨值、未來兩年超額利潤、其餘三層，反推市場假設兩年之後的永續成長率 g。

這裡只整理每檔的輸入，算式在 ig.js（瀏覽器裡算，可以自己改預估）；solve() 是同一套算式的 Python 版，組站時逐檔把 g 代回去驗算。
  超額利潤 = 本業利潤 − r × 期初營運資產；營運資產 = 淨值 − (現金 − 借款)
  股價 = 每股淨值 + E1/(1+r) + E2/(1+r)² + E2 × (1+g) / (r−g) / (1+r)²      （E 為每股超額利潤）
  本業利潤 = 預估 EPS × 換算係數。係數 = 近四季營業利益 × (1−稅率) ÷ 近四季 EPS，限制在 0.6 到 1.2（判讀）
  第二年的營運資產依第一年的營收預估成長率放大，限制在 0 到 40%（判讀）
"""
import datetime as dt
import math

TAX = {1: .20, 0: .21}
num = lambda v: isinstance(v, (int, float)) and math.isfinite(v)


def solve(px, bv, oa, e1, e2, k, gr, r=.09):
    """每股數字。回傳 (第二層, 第三層, 倍數, g)；g 算不出來時為 None"""
    x1, x2 = e1 * k - r * oa, e2 * k - r * oa * (1 + gr); l2 = x1 / (1 + r) + x2 / (1 + r) ** 2; l3 = px - bv - l2
    if x2 <= 0 or l3 <= 0: return l2, l3, None, None
    m = l3 * (1 + r) ** 2 / x2; return l2, l3, m, (m * r - 1) / (1 + m)


def price(bv, oa, e1, e2, k, gr, g, r=.09):
    x1, x2 = e1 * k - r * oa, e2 * k - r * oa * (1 + gr); return bv + x1 / (1 + r) + x2 / (1 + r) ** 2 * (1 + (1 + g) / (r - g))


def one(j, today):
    """回傳 [股價, 淨值, 營運資產, 第一年, EPS1, EPS2, 係數, 營運資產成長, 券商家數, 註記]，或不能算的原因"""
    q, b, a = j.get("q") or {}, j.get("bs") or {}, j.get("a") or {}; px = (j.get("px") or [None])[0]; tw = j["sym"].endswith((".TW", ".TWO")); ind = j.get("ind") or ""
    if not q: return "etf"
    if j.get("sec") in ("Financial Services", "Real Estate") and not (tw and j.get("sec") == "Real Estate") and "Financial Data" not in ind: return "fin"
    if not all(num(b.get(k)) for k in ("equity", "cash", "debt")) or not q.get("mcap") or not px or b["equity"] <= 0: return "bs"
    sh = q["mcap"] / px; bv = b["equity"] / sh; oa = bv - (b["cash"] - b["debt"]) / sh
    if b.get("shares") and not .7 < sh / b["shares"] < 1.43 and tw: return "bs"
    if oa <= 0: return "oa"
    fy = {y: e for y, _, e in j.get("fy") or []}; end = [e for e in a.get("e") or [] if e]; note = 0
    d = dt.date.fromisoformat(end[-1]) if end else dt.date(today.year - 1, 12, 31); lab = d.year if d.month >= 6 else d.year - 1; y1 = lab + 1   # 預估的年度標示：一到五月結束的會計年度算前一年
    while (dt.date(d.year + y1 - lab, d.month, min(d.day, 28)) - today).days < 183: y1 += 1   # 第一年：至少還有半年才結束的會計年度
    e1, e2 = fy.get(y1), fy.get(y1 + 1); t = j.get("qt") or {}; op = dict(zip(t.get("e") or [], t.get("opi") or [])); ep = {x[0]: x[1] for x in j.get("sp") or []}
    if tw or sum(num(ep.get(z)) and num(op.get(z)) for z in op) < 3: ep = dict(zip(t.get("e") or [], t.get("eps") or []))   # 美股優先用調整後 EPS，股票獎酬等費用才會反映在係數裡
    z = [x for x in op if num(op[x]) and num(ep.get(x))][-4:]; den = sum(ep[x] for x in z); k = sum(op[x] for x in z) / sh * (1 - TAX[tw]) / den if len(z) >= 3 and den > 0 else None
    if k is None: k, note = .95, 1
    elif not .6 <= k <= 1.2: k, note = min(1.2, max(.6, k)), 2
    p = {1: "0y", 2: "+1y"}.get(y1 - lab); row = lambda n: next((x for x in (j.get("est") or {}).get(n) or [] if x[0] == p), [None] * 6)
    gr = row("rev")[5]; gr = min(.4, max(0, gr)) if num(gr) else .1; n = row("eps")[4]
    s = lambda v: None if v is None else float(f"{v:.6g}")
    return [px, s(bv), s(oa), y1, s(e1), s(e2), round(k, 3), round(gr, 3), n, note]


def build(files, today):
    """files：代號 → 個股檔。回傳 (資料, 統計)"""
    R, X, st = {}, {}, {"g": 0, "bad": 0}
    for s, j in files.items():
        v = one(j, today)
        if isinstance(v, str): X[s] = v; continue
        px, bv, oa, y1, e1, e2, k, gr, n, note = v; R[s] = v
        if e1 is None or e2 is None: continue
        for r in (.09, .10):
            _, _, m, g = solve(px, bv, oa, e1, e2, k, gr, r)
            if g is None: continue
            if abs(price(bv, oa, e1, e2, k, gr, g, r) / px - 1) > 1e-6: st["bad"] += 1; R[s] = None
            elif r == .09: st["g"] += 1
    return {"d": today.isoformat(), "r": {s: v for s, v in R.items() if v}, "x": X}, st
