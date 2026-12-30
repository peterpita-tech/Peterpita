"""選股之後漲跌多少：每檔被選出的股票，隔天開盤買進，持有 5、20、60 個交易日（買進那天算第一天），收盤賣出，扣 0.585% 成本。
strat_tw.py 用它算 2019 年起的回測，atlas/track.py 用同一套算法算實際紀錄，兩張表才能對照。
"""
import numpy as np
import pandas as pd

H = (5, 20, 60)
FEE, TAX = 0.001425, 0.003
NET = (1 - FEE) * (1 - FEE - TAX)     # 買進手續費、賣出手續費加交易稅
GAP = 60                              # 同一檔在這麼多個交易日內只算一次
LIMIT = 0.095                         # 開盤就漲停視為買不到
JUMP = 0.15                           # 台股一天最多漲跌 10%，還原價超過這個幅度就是減資或除權沒有還原，不能用


def outcome(o, c, e, h, prev=None, net=None, limit=None):
    """o、c：一檔股票的還原開盤與收盤（ndarray）；e：買進那天的位置。回傳 (報酬, 途中收盤最深)，買不到回 None。net、limit 不給就用台股的"""
    if e >= len(o) or not np.isfinite(o[e]) or o[e] <= 0: return None
    p = c[e - 1] if prev is None and e else prev
    if p and np.isfinite(p) and o[e] / p - 1 >= (LIMIT if limit is None else limit): return None
    w = c[e:e + h]; w = w[np.isfinite(w)]     # 途中下市或停牌時，用最後一個收盤價
    if not len(w): return None
    return w[-1] / o[e] * (NET if net is None else net) - 1, min(0.0, w.min() / o[e] - 1)


def broken(c, e, h, jump=None):
    """持有期間（含買進前一天）的收盤價有沒有不可能的跳動"""
    w = c[max(e - 1, 0):e + h]; w = w[np.isfinite(w)]
    return len(w) > 1 and np.abs(w[1:] / w[:-1] - 1).max() > (JUMP if jump is None else jump)


def summary(R):
    """R：[(報酬, 同期大盤)]。回傳 [檔次, 上漲比率, 上漲平均, 下跌平均, 全部平均, 中位數, 最差, 贏過大盤比率, 平均贏多少]"""
    R = [(r, b) for r, b in R if r is not None and np.isfinite(r) and b is not None and np.isfinite(b)]
    if not R: return None
    r, b = np.array(R, float).T; u, d = r[r > 0], r[r <= 0]; f = lambda x: None if not len(x) else round(float(np.mean(x)), 4)
    return [len(r), f(r > 0), f(u), f(d), f(r), round(float(np.median(r)), 4), round(float(r.min()), 4), f(r > b), f(r - b)]


def history(position, check, O, C, bo, bc, start):
    """回測：check 是 None 時，每天看有沒有新進名單；給日期時，只看那幾天的名單。同一檔 60 個交易日內不重複計算"""
    I = C.index; pos = position.reindex(index=I, columns=C.columns).fillna(False).to_numpy(bool); o, c = O.reindex(index=I, columns=C.columns).to_numpy(float), C.to_numpy(float)
    bo, bc = bo.reindex(I).to_numpy(float), bc.reindex(I).ffill().to_numpy(float); i0 = I.searchsorted(pd.Timestamp(start))
    if check is None: new = pos & ~np.vstack([np.zeros((1, pos.shape[1]), bool), pos[:-1]]); days = range(max(i0, 1), len(I))
    else: new = pos; days = [I.get_loc(d) for d in check if d in I and I.get_loc(d) >= i0]
    last, R, miss, bad = {}, {h: [] for h in H}, 0, 0
    for t in days:
        for j in np.flatnonzero(new[t]):
            if t - last.get(j, -10**6) < GAP: continue
            last[j] = t; e = t + 1
            if e >= len(I): continue
            if outcome(o[:, j], c[:, j], e, 1) is None: miss += 1; continue
            for h in H:
                if e + h <= len(I) and broken(c[:, j], e, h): bad += h == H[-1]
                elif e + h <= len(I): R[h].append((outcome(o[:, j], c[:, j], e, h)[0], bc[e + h - 1] / bo[e] - 1))
    return {"from": f"{pd.Timestamp(start):%Y-%m}", "to": f"{I[-1]:%Y-%m-%d}", "miss": miss, "bad": bad, **{str(h): summary(R[h]) for h in H}}
