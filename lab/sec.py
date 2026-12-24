"""一次性研究用：抓美股每季 EPS、營收（SEC 公開資料），用來驗證 VCP 的成長條件。跑完就刪掉這個分支。"""
import sys
sys.path.insert(0, "pipeline")
import pandas as pd
import sec_data as S

F = {"eps": ["EarningsPerShareDiluted", "EarningsPerShareBasic"],
     "rev": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"]}
sec = S.SEC()
today = pd.Timestamp.today()
Q = [(y, q) for y in range(2009, today.year + 1) for q in (1, 2, 3, 4) if S._q_end(y, q) < today]
rec = {}
for y, q in Q:
    for k, cs in F.items():
        unit, vals = S.UNIT.get(k, "USD"), {}
        for c in cs:
            for cik, v in sec.frame(c, unit, f"CY{y}Q{q}", True).items():
                vals.setdefault(cik, v)
        if q == 4:
            ann = {}
            for c in cs:
                for cik, v in sec.frame(c, unit, f"CY{y}", True).items():
                    ann.setdefault(cik, v)
            prev = [rec.get((y, i, k), {}) for i in (1, 2, 3)]
            for cik, v in ann.items():
                if cik not in vals and all(cik in p for p in prev):
                    vals[cik] = v - sum(p[cik] for p in prev)
        rec[(y, q, k)] = vals
    print(y, q, {k: len(rec[(y, q, k)]) for k in F}, sec.calls, flush=True)
R = [(cik, y, q, rec[(y, q, "eps")].get(cik), rec[(y, q, "rev")].get(cik)) for y, q in Q
     for cik in set(rec[(y, q, "eps")]) | set(rec[(y, q, "rev")])]
d = pd.DataFrame(R, columns=["cik", "y", "q", "eps", "rev"]).astype({"eps": "float32", "rev": "float64"})
tk = pd.DataFrame([(c, t) for c, v in sec.tickers().items() for t in v], columns=["cik", "tk"])
d.to_parquet("lab/q.parquet", index=False)
tk.to_parquet("lab/tk.parquet", index=False)
print(d.shape, tk.shape)
