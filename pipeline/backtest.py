"""精簡回測引擎:等權重、定期換股、隔日開盤成交、可選停損(run);固定格數的突破策略(run_slots)。

規則:
- 在換股日收盤後算訊號,下一個交易日以「還原開盤價」買進 / 賣出
- 換股日之間買進持有(不再平衡權重);沒選到股票就空手
- 成本:買進收手續費,賣出收手續費 + 交易稅
- 停損:持股收盤價跌破進場價 ×(1 − 停損%),隔天開盤出場,到下一個換股日才再進場
"""
import math

import numpy as np
import pandas as pd


def hold_until(entry, exit_):
    """entry 為 True 時進場,之後 exit 為 True 時出場(與 FinLab hold_until 相同語意)。"""
    e = entry.fillna(False).to_numpy(bool)
    x = exit_.reindex(index=entry.index, columns=entry.columns).fillna(False).to_numpy(bool)
    out = np.zeros_like(e)
    state = np.zeros(e.shape[1], bool)
    for t in range(len(e)):
        state = np.where(state, ~x[t], e[t] & ~x[t])
        out[t] = state
    return pd.DataFrame(out, entry.index, entry.columns)


def rebalance_dates(index, rule):
    """'D' → 每個交易日;'W' / 'M' / 'Q' → 該週 / 月 / 季最後一個交易日;日期序列 → 當天或之後第一個交易日。"""
    s = index.to_series()
    if isinstance(rule, str) and rule == "D":
        return pd.DatetimeIndex(index)
    if isinstance(rule, str):
        freq = {"W": "W", "M": "M", "Q": "Q"}[rule]
        return pd.DatetimeIndex(s.groupby(index.to_period(freq)).last().values)
    pos = index.searchsorted(pd.DatetimeIndex(rule))
    return pd.DatetimeIndex(sorted({index[p] for p in pos if p < len(index)}))


def run(signal, adj_open, adj_close, rebalance, start="2019-01-01",
        fee=0.001425, tax=0.003, stop_loss=None, slots=None):
    """slots:固定格數(每檔最多 1/slots 資金,其餘放現金);None = 資金平均分給所有選到的股票。"""
    idx = adj_close.index[adj_close.index >= pd.Timestamp(start)]
    cols = signal.columns.intersection(adj_close.columns)
    sig = signal.reindex(index=idx, columns=cols).fillna(False).to_numpy(bool)
    O = adj_open.reindex(index=idx, columns=cols).to_numpy(float)
    C = adj_close.reindex(index=idx, columns=cols).ffill().to_numpy(float)

    rpos = idx.get_indexer(rebalance_dates(idx, rebalance))
    entries = sorted({p + 1 for p in rpos if 0 <= p and p + 1 < len(idx)})
    sig_at = {p + 1: p for p in rpos}

    equity = np.ones(len(idx))
    held = np.zeros(len(idx))
    V = 1.0
    prev = {}                 # 上一期出場時各股的市值(貨幣)
    open_trade = {}           # 股票 → 累積報酬倍數(連續持有視為同一筆交易)
    trades = []

    for k, e in enumerate(entries):
        nxt = entries[k + 1] if k + 1 < len(entries) else len(idx)
        if k == 0:
            equity[:e] = 1.0
        p = sig_at[e]
        cand = np.where(sig[p])[0]
        sel = cand[np.isfinite(O[e, cand]) & (O[e, cand] > 0) & np.isfinite(C[e, cand])]

        # 換股成本:賣掉不再持有的、把留下的與新買的調成等權重
        new = set(sel.tolist())
        target = V / max(len(sel), slots or 0) if len(sel) else 0.0
        sells = sum(v for c, v in prev.items() if c not in new)
        buys = 0.0
        for c in new:
            d = target - prev.get(c, 0.0)
            if d > 0:
                buys += d
            else:
                sells -= d
        V -= buys * fee + sells * (fee + tax)
        for c in list(open_trade):
            if c not in new:
                trades.append(open_trade.pop(c) - 1)

        if not len(sel):
            equity[e:nxt] = V
            prev = {}
            continue

        a = V / max(len(sel), slots or 0)                  # 每檔投入金額
        cash = V - a * len(sel)                            # 固定格數時沒用到的資金
        entry = O[e, sel]
        rel = C[e:nxt, sel] / entry                        # 期間每日收盤 ÷ 進場價
        stopped = np.zeros(len(sel), bool)
        if stop_loss:
            hit = np.maximum.accumulate(rel <= 1 - stop_loss, axis=0)
            if hit.any():
                first = np.argmax(hit, axis=0); j = np.arange(len(sel)); at = np.minimum(first + 1, len(rel) - 1)
                frozen = np.where(first + 1 < len(rel), O[e + at, sel] / entry, rel[-1])   # 收盤確認停損，隔天開盤賣出
                frozen = np.where(np.isfinite(frozen), frozen, rel[first, j])
                rel = np.where(hit, frozen * (1 - fee - tax), rel)   # 停損賣出(扣稅費)後變現金
                stopped = hit[-1]
        equity[e:nxt] = cash + a * np.nansum(np.where(np.isfinite(rel), rel, 1.0), axis=1)
        held[e:nxt] = len(sel)

        if nxt < len(idx):                                 # 下一期第一天開盤出場
            ex = np.where(stopped, rel[-1], O[nxt, sel] / entry)
            ex = np.where(np.isfinite(ex), ex, rel[-1])
        else:
            ex = rel[-1]
        ex = np.where(np.isfinite(ex), ex, 1.0)
        V = cash + a * float(ex.sum())
        prev = {}
        for c, m, s in zip(sel, ex, stopped):
            open_trade[c] = open_trade.get(c, 1.0) * m
            if s:                                          # 停損那天已賣出:結算交易
                trades.append(open_trade.pop(c) - 1)
            else:
                prev[c] = a * m
    trades += [m - 1 for m in open_trade.values()]

    eq = pd.Series(equity, idx)
    return eq, _stats(eq, trades, held)


def run_slots(entry, exit_, rank, adj_open, adj_close, start="2019-01-01", slots=10, stop=0.08,
              gate=None, limit=None, fee=0.001425, tax=0.003):
    """固定格數的突破策略：每檔投入總資產的 1/slots，買進後不再調整比重，直到出場。

    - 收盤後算訊號，隔天開盤成交；同一天訊號太多時，rank 大的優先
    - 出場：exit_ 為 True，或收盤跌破進場價 ×（1 − stop），隔天開盤賣出
    - gate（每日一個 True / False）為 False 的那天，隔天不開新倉
    - limit：漲跌幅限制（台股 0.1）。開盤就漲停視為買不到，放棄；開盤就跌停視為賣不掉，隔天再賣
    回傳（淨值, 統計, position, since）：position[t] 是 t 日收盤後決定、隔天會持有的股票；
    since 是最後一天每檔持股的突破日。
    """
    idx = adj_close.index[adj_close.index >= pd.Timestamp(start)]
    cols = entry.columns.intersection(adj_close.columns)
    grid = lambda x: x.reindex(index=idx, columns=cols)  # noqa: E731
    E, X = (grid(x).fillna(False).to_numpy(bool) for x in (entry, exit_))
    R = grid(rank).fillna(-np.inf).to_numpy(float)
    O, C = grid(adj_open).to_numpy(float), grid(adj_close).ffill().to_numpy(float)
    G = np.ones(len(idx), bool) if gate is None else gate.reindex(idx).fillna(False).to_numpy(bool)
    near = None if limit is None else limit - 0.006           # 差 0.6% 以內就當作漲跌停
    ranked = lambda t: (lambda c: c[np.argsort(-R[t, c], kind="stable")])(np.flatnonzero(E[t]))  # noqa: E731

    cash, book, trades = 1.0, {}, []
    equity, held, pos = np.ones(len(idx)), np.zeros(len(idx)), np.zeros(E.shape, bool)
    for t in range(len(idx)):
        if t:
            for j in [j for j, b in book.items() if b["out"]]:
                p = O[t, j]
                if not p > 0 or (near and p <= C[t - 1, j] * (1 - near)):
                    continue
                b, got = book.pop(j), p * (1 - fee - tax)
                cash += b["q"] * got
                trades.append(got / b["cost"] - 1)
            if G[t - 1] and len(book) < slots:
                size = (cash + sum(b["q"] * b["last"] for b in book.values())) / slots
                for j in ranked(t - 1):
                    p, money = O[t, j], min(size, cash)
                    if len(book) >= slots or money < size * 0.2:
                        break
                    if j in book or not p > 0 or (near and p >= C[t - 1, j] * (1 + near)):
                        continue
                    cost = p * (1 + fee)
                    book[j] = {"q": money / cost, "cost": cost, "stop": p * (1 - stop), "last": p, "out": False, "day": t - 1}
                    cash -= money
        for j, b in book.items():
            b["last"] = C[t, j] if C[t, j] > 0 else b["last"]
            b["out"] = b["out"] or b["last"] <= b["stop"] or X[t, j]
        equity[t], held[t] = cash + sum(b["q"] * b["last"] for b in book.values()), len(book)
        want = [j for j, b in book.items() if not b["out"]]
        want += [j for j in ranked(t) if j not in book][:max(slots - len(want), 0)] if G[t] else []
        pos[t, want] = True
    trades += [b["last"] * (1 - fee - tax) / b["cost"] - 1 for b in book.values()]
    eq = pd.Series(equity, idx)
    since = {cols[j]: idx[book[j]["day"]] if j in book else idx[-1] for j in np.flatnonzero(pos[-1])}
    return eq, _stats(eq, trades, held), pd.DataFrame(pos, idx, cols), pd.Series(since, dtype="datetime64[ns]")


def _stats(eq, trades, held):
    r = eq.pct_change().dropna()
    years = max((eq.index[-1] - eq.index[0]).days / 365.25, 1e-9)
    active = held[held > 0]
    return {
        "cagr": eq.iloc[-1] ** (1 / years) - 1,
        "max_drawdown": float((eq / eq.cummax() - 1).min()),
        "daily_sharpe": float(r.mean() / r.std() * math.sqrt(252)) if r.std() > 0 else None,
        "win_ratio": float(np.mean(np.array(trades) > 0)) if trades else None,
        "avg_n_stock": float(active.mean()) if len(active) else 0.0,
        "trades": len(trades),
    }
