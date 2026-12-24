"""Minervini《超級績效》的趨勢樣板與 VCP（價格波動收縮型態），台股、美股共用。

每天收盤後判定（只用當天以前的資料）：

底部（detect）
1. 起點 = 近 65 週最高價那天，底部長度 3~65 週
2. 從起點往右切收縮：高點 H1 → 之後最低 L1 → 之後最高 H2 → 之後最低 L2 …
   每段幅度（H − L）÷ H，小於 2% 當作雜訊。照這個切法，後一次一定不大於前一次
3. 收縮 2~6 次（書中通常 2~4 次，也可能到 5、6 次）
4. 總深度（第一次收縮）10~35%
5. 最後一次收縮（從最後高點到今天）的平均量 < 50 日均量
樞紐點 = 最後一次收縮的高點

突破（breakout）：前一天底部已完成，今天
6. 收盤站上樞紐點，但不超過 5%（書中：貼近樞紐點買，不追價）
7. 成交量 > 50 日均量
8. 收盤離 52 週高點 5% 以內（書中：樞紐點常落在創新高的位置，上檔沒有套牢賣壓）
9. 是這一波的第 1~3 個底部（書中：第 1、2 個最好，第 4、5 個經常失敗）

大盤（market）：10 日平均，創 52 週新高的家數多於創新低的家數，才開新倉

2~5 與 9 是書上的數字；7 的倍數、8 的 5%、大盤的 10 日平均是自訂門檻（判讀），回測見 atlas/bt.json。
"""
import numpy as np
import pandas as pd

import backtest as bt

MIN_BASE, MAX_BASE = 15, 325          # 底部 3~65 週（交易日）
MIN_CONTRACTIONS, MAX_CONTRACTIONS = 2, 6
DEPTH_RANGE = (0.10, 0.35)            # 總深度
NOISE = 0.02                          # 小於 2% 的回檔不算收縮
BREAKOUT_VOL = 1.0                    # 突破日量 > 50 日均量 × 1.0
NEAR_HIGH = 0.05                      # 突破日收盤離 52 週高點 5% 以內
MAX_CHASE = 0.05                      # 收盤超過樞紐點 5% 就不追
MAX_BASE_NO = 3                       # 只做這一波的前 3 個底部
SLOTS, STOP = 10, 0.08                # 最多 10 檔，每檔 10%；虧損 8% 出場
RULES = ["符合趨勢樣板 8 條件：均線多頭排列、200 日均線上升、離 52 週高點 25% 以內、相對強度（RS）70 以上",
         "底部 3~65 週，第一次回檔 10~35%，收縮 2~6 次，一次比一次小",
         "最後一次收縮的平均量低於 50 日均量",
         "收盤突破樞紐點（最後一次收縮的高點），成交量高於 50 日均量，而且沒有超過樞紐點 5%",
         "突破時離 52 週高點 5% 以內",
         "這一波的第 1~3 個底部，從最近一次跌破 200 日均線算起",
         "大盤：創 52 週新高的家數多於新低（10 日平均）才進場"]


def rs_rating(adj, liquid):
    """IBD 式相對強度：近 3/6/9/12 月報酬加權，換算成全市場百分位（0~99）。"""
    raw = 0.4 * adj.pct_change(63) + 0.2 * adj.pct_change(126) + 0.2 * adj.pct_change(189) + 0.2 * adj.pct_change(252)
    return (raw.where(liquid).rank(axis=1, pct=True) * 99).round()


def trend_template(adj, high, low, rs):
    """趨勢樣板（第二階段上升趨勢）8 條件。"""
    ma50, ma150, ma200 = adj.rolling(50).mean(), adj.rolling(150).mean(), adj.rolling(200).mean()
    hi52, lo52 = high.rolling(252).max(), low.rolling(252).min()
    return ((adj > ma150) & (adj > ma200)                  # 1. 股價在 150、200 日均線之上
            & (ma150 > ma200)                              # 2. 150 日均線 > 200 日均線
            & (ma200 > ma200.shift(21))                    # 3. 200 日均線至少上升 1 個月
            & (ma50 > ma150) & (ma50 > ma200)              # 4. 50 日均線在 150、200 之上
            & (adj > ma50)                                 # 5. 股價在 50 日均線之上
            & (adj >= lo52 * 1.30)                         # 6. 比 52 週低點高 30% 以上
            & (adj >= hi52 * 0.75)                         # 7. 距 52 週高點 25% 以內
            & (rs >= 70))                                  # 8. 相對強度 ≥ 70


def market(high, low, liquid):
    """創 52 週新高、新低的家數（10 日平均）。"""
    hi = ((high >= high.rolling(252).max()) & liquid).sum(axis=1)
    lo = ((low <= low.rolling(252).min()) & liquid).sum(axis=1)
    return hi.rolling(10).mean(), lo.rolling(10).mean()


def contractions(h, l, t):
    """回傳第 t 天的（底部起點, [（高點位置, 幅度）, ...]）；底部太短或資料有缺回傳 None。"""
    s0 = max(0, t - MAX_BASE + 1)
    seg = h[s0:t + 1]
    if np.isnan(seg).any() or np.isnan(l[s0:t + 1]).any():
        return None
    pos = s0 + int(np.argmax(seg))
    if t - pos < MIN_BASE:
        return None
    start, out = pos, []
    while pos < t:
        j = pos + 1 + int(np.argmin(l[pos + 1:t + 1]))
        d = 1 - l[j] / h[pos]
        if d < NOISE:
            break
        out.append((pos, d))
        if len(out) > MAX_CONTRACTIONS or j >= t:
            break
        pos = j + 1 + int(np.argmax(h[j + 1:t + 1]))
    return start, out


def detect(high, low, volume, candidates):
    """在 candidates 為 True 的日子判定底部。

    回傳 dict：setup（bool）、pivot（樞紐點）、vol50、desc（最後一天的收縮描述，Series），
    以及不論條件是否齊全、只要有底部就記錄的 start（底部起點的位置）與 line（當時的樞紐點），用來數第幾個底部。
    """
    vol50 = volume.rolling(50).mean()
    shape = high.shape
    setup = np.zeros(shape, bool)
    pivot, start, line = (np.full(shape, np.nan) for _ in range(3))
    # Yahoo 偶爾缺幾天（台股常見）：高低價沿用前值，避免整段底部因一天缺資料被跳過
    H, L = (x.ffill(limit=10).to_numpy(float) for x in (high, low))
    V, V50 = volume.to_numpy(float), vol50.to_numpy(float)
    C = candidates.reindex_like(high).fillna(False).to_numpy(bool)
    desc, last_t = {}, shape[0] - 1
    steps = ["趨勢樣板", "底部 3~65 週", "收縮 2~6 次", "總深度 10~35%", "最後收縮量縮"]
    funnel = dict.fromkeys(steps, 0)
    for k in range(shape[1]):
        h, l, v, v50 = H[:, k], L[:, k], V[:, k], V50[:, k]
        for t in np.flatnonzero(C[:, k]):
            r = contractions(h, l, t)
            cs = r[1] if r else []
            n = len(cs)
            if n:
                start[t, k], line[t, k] = r[0], h[cs[-1][0]]
            ok = [True, r is not None, MIN_CONTRACTIONS <= n <= MAX_CONTRACTIONS,
                  n > 0 and DEPTH_RANGE[0] <= cs[0][1] <= DEPTH_RANGE[1],
                  n > 0 and bool(np.nanmean(v[cs[-1][0]:t + 1]) < v50[t])]
            done = ok.index(False) if False in ok else len(ok)
            if t == last_t:
                for s in steps[:done]:
                    funnel[s] += 1
            if done < len(ok):
                continue
            setup[t, k], pivot[t, k] = True, h[cs[-1][0]]
            if t == last_t:
                desc[high.columns[k]] = "→".join(f"{d * 100:.0f}%" for _, d in cs) + f"，{(t - r[0]) / 5:.0f} 週"
    print("[vcp] 最新一天：" + " → ".join(f"{k} {n}" for k, n in funnel.items()), flush=True)
    frame = lambda a: pd.DataFrame(a, high.index, high.columns)  # noqa: E731
    return {"setup": frame(setup), "pivot": frame(pivot), "start": frame(start), "line": frame(line), "vol50": vol50,
            "desc": pd.Series(desc, dtype=object)}


def base_number(adj, candidates, v):
    """每次突破是這一波的第幾個底部：從最近一次收盤跌破 200 日均線算起，突破過幾個不同起點的底部。

    回傳（每天突破時的次序, 最後一天若突破會是第幾個）。
    """
    cross = (candidates & (adj > v["line"].shift(1))).to_numpy(bool)
    start, today = v["start"].shift(1).to_numpy(float), v["start"].iloc[-1].to_numpy(float)
    below = (adj < adj.rolling(200).mean()).to_numpy(bool)
    stage = np.maximum.accumulate(np.where(below, np.arange(len(adj))[:, None], -1), axis=0)
    no, nxt = np.zeros(adj.shape, int), np.ones(adj.shape[1], int)
    for k in np.flatnonzero(cross.any(axis=0)):
        n, prev, st = 0, None, None
        for t in np.flatnonzero(cross[:, k]):
            if stage[t, k] != st:
                n, prev, st = 0, None, stage[t, k]
            if start[t, k] != prev:
                n, prev = n + 1, start[t, k]
            no[t, k] = n
        if stage[-1, k] == st:
            nxt[k] = n + (today[k] != prev)
    return pd.DataFrame(no, adj.index, adj.columns), pd.Series(nxt, adj.columns)


def breakout(adj, high, volume, v):
    """前一天底部已完成，今天收盤突破樞紐點、量大於均量、接近或創下 52 週新高，而且沒有離樞紐點太遠。"""
    pivot, hi52 = v["pivot"].shift(1), high.rolling(252).max().shift(1)
    return (v["setup"].shift(1).fillna(False).astype(bool)
            & (adj > pivot) & (adj < pivot * (1 + MAX_CHASE))
            & (volume > BREAKOUT_VOL * v["vol50"].shift(1))
            & (adj > hi52 * (1 - NEAR_HIGH)))


def strategy(D, adj_open, liquid, start, growth=None, limit=None, fee=0.0, tax=0.0):
    """VCP 突破策略，回傳格式同其他策略。growth：最新的營收年增率（%），只顯示、不篩選。"""
    tt = trend_template(D.adj, D.high, D.low, D.rs) & liquid
    v = detect(D.high, D.low, D.volume, tt)
    hi, lo = market(D.high, D.low, liquid)
    no, nxt = base_number(D.adj, tt, v)
    eq, stats, position, since = bt.run_slots(
        tt & breakout(D.adj, D.high, D.volume, v) & (no <= MAX_BASE_NO), D.adj < D.adj.rolling(50).mean(), D.rs, adj_open, D.adj,
        start=start, slots=SLOTS, stop=STOP, gate=hi > lo, limit=limit, fee=fee, tax=tax)
    # 觀察名單：底部已完成、離樞紐點 5% 以內、樞紐點本身就在 52 週高點附近，而且是前 3 個底部
    gap = D.adj / v["pivot"] - 1
    watch = v["setup"] & (gap > -0.05) & (v["pivot"] > D.high.rolling(252).max() * (1 - NEAR_HIGH)) & (nxt <= MAX_BASE_NO)
    a, b = hi.iloc[-1], lo.iloc[-1]
    note = f"近 10 日平均每天有 {a:.0f} 家創 52 週新高、{b:.0f} 家創新低，" + ("大盤條件符合。" if a > b else "大盤條件不符合，這套規則暫時不進場。")
    day = pd.DataFrame([since.map(pd.Timestamp.toordinal)], index=position.index[-1:]).reindex(columns=position.columns)
    grow = lambda c: f"，營收年增 {growth[c]:+.0f}%" if growth is not None and np.isfinite(growth.get(c, np.nan)) else ""  # noqa: E731
    more = pd.Series({c: f"{d}，第 {nxt[c]} 個底部{grow(c)}" for c, d in v["desc"].items()}, dtype=object)
    return position, "D", {"result": (eq, stats), "note": note}, \
        ("突破日", day, lambda x: f"{pd.Timestamp.fromordinal(int(x)):%m/%d}", False), \
        {"frame": watch, "metric": ("距樞紐點", gap * 100, "{:+.1f}%", False), "extra": ("收縮", more)}
