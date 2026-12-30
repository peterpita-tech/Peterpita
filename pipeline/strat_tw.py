"""策略選股儀表板(免費資料版):跑回測、取最新選股,輸出 data.json / 策略選股.html。

不需要 FinLab 或任何帳號:
- 股價:Yahoo Finance(還原權值)
- 月營收、財報(ROE、營業利益成長率、EPS):公開資訊觀測站
- 回測:backtest.py 自建引擎

用法:
    pip install -r requirements.txt
    python fetch_strategies.py    # 第一次約 20~30 分鐘(抓觀測站歷史),之後有快取會快很多
"""
import math
import traceback
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import backtest as bt
import events as ev
import free_data as fd
import vcp as V
from common import dump

FEE, TAX = 0.001425, 0.003
START = "2019-01-01"          # 回測起點(之前的資料當指標暖身)
TRACK = ("surprise", "revhigh", "vcp")   # 有實際紀錄的策略，另外算每一檔選出後的漲跌（events.py）


# ---------------------------------------------------------------- data
class Data:
    def __init__(self):
        uni = fd.get_universe()
        self.names = {u["code"]: u["name"] for u in uni}
        P = fd.prices({u["code"]: u["code"] + (".TW" if u["mkt"] == "上市" else ".TWO") for u in uni} | {"0050": "0050.TW"}, "tw")
        self.bench, self.bench_open = P["adj"].get("0050"), P["open"].get("0050")
        cols = [c for c in P["adj"].columns if c in self.names]
        self.close, self.adj, self.adj_open, self.high, self.low = (P[k][cols] for k in ("close", "adj", "open", "high", "low"))
        self.volume = P["volume"][cols]
        idx = self.adj.index
        self.rs = V.rs_rating(self.adj, universe(self))                   # 相對強度(0~99)

        self.rev, self.yoy_m, self.industry = fd.monthly_revenue(2017)
        self.rev = self.rev.reindex(columns=cols)
        self.yoy = fd.daily(self.yoy_m.reindex(columns=cols), idx)
        fin = fd.financials(2018)
        self.roe = fd.daily(fin["roe"].reindex(columns=cols), idx)
        self.op_growth = fd.daily(fin["op_growth"].reindex(columns=cols), idx)
        self.eps_ttm = fd.daily(fin["eps_ttm"].reindex(columns=cols), idx)
        print(f"[data] {len(cols)} 檔,{idx.min():%Y-%m-%d} ~ {idx.max():%Y-%m-%d}")


def rsi(close, n):
    """Wilder RSI(與 TA-Lib 相同的平滑方式)。"""
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return 100 - 100 / (1 + up / dn)


def largest(df, n):
    return df.rank(axis=1, ascending=False, method="first") <= n


def smallest(df, n):
    return df.rank(axis=1, ascending=True, method="first") <= n


def universe(D):
    return (D.volume.rolling(20).mean() > 100 * 1000) & D.adj.notna()     # 平均日成交 > 100 張


# ---------------------------------------------------------------- strategies
# 回傳 (position, 換股規則, 回測參數, 選股表指標 (名稱, DataFrame, 格式, 是否由小到大排)[, 觀察名單])
def money(D):
    return (D.close * D.volume).rolling(20).mean()                         # 近 20 日平均成交金額


def vcp_breakout(D):
    """Minervini VCP：趨勢樣板 + 波動收縮 + 量縮後在 52 週高點附近突破。"""
    r = D.rev.rolling(3, min_periods=3).sum()
    growth = ((r / r.shift(12) - 1) * 100).ffill(limit=2).iloc[-1]          # 近三個月營收合計的年增率
    return V.strategy(D, D.adj_open, universe(D) & (money(D) >= 1e7), START, growth, limit=0.1, fee=FEE, tax=TAX)


def rsi3(D):
    rsi20, rsi60, rsi120 = rsi(D.adj, 20), rsi(D.adj, 60), rsi(D.adj, 120)
    buy = ((rsi120 > 55)                                   # 長週期上漲
           & (rsi60 < 75)                                  # 中週期別過熱
           & (rsi20.pct_change(3) > 0.02)                  # 短週期 RSI 上漲
           & ((rsi20 > 75).rolling(3).sum() == 3)          # 短週期 RSI 高檔鈍化
           & (D.roe > 0))                                  # ROE 為正
    sell = buy.shift(60).fillna(False).astype(bool) | (D.close < D.close.rolling(60).mean())
    return bt.hold_until(buy, sell), "W", {}, ("RSI20", rsi20, "{:.1f}", False)


def _vol60(D):
    ret = D.adj.pct_change()
    return ret.rolling(60).std().where(universe(D))


def low_vol(D):
    v = _vol60(D)
    return v.rank(axis=1, ascending=True) <= 30, "M", {}, ("年化波動率", v * math.sqrt(252) * 100, "{:.1f}%", True)


def high_vol(D):
    v = _vol60(D)
    return v.rank(axis=1, ascending=False) <= 30, "M", {}, ("年化波動率", v * math.sqrt(252) * 100, "{:.1f}%", False)


def risk_adjusted(D):
    ret = D.adj.pct_change()
    ret6m, mom_3m = D.adj.pct_change(120), D.adj.pct_change(60)
    risk_adj = ret6m / ret.rolling(120).std()
    pool = universe(D) & (D.roe > 5) & (D.yoy > 0) & (mom_3m > 0) & (ret6m > 0)
    return largest(risk_adj.where(pool), 15), "Q", {}, ("報酬/波動", risk_adj, "{:.2f}", False)


def peg(D):
    pe = D.close / D.eps_ttm.where(D.eps_ttm > 0)
    peg_ = pe / D.op_growth
    cond_m = (D.rev.rolling(3).mean() / D.rev.rolling(12).mean() > 1.1) & (D.rev / D.rev.shift() > 0.9)
    cond = fd.daily(cond_m.astype(float), D.adj.index) > 0
    result = peg_.where(cond & (peg_ > 0))
    return smallest(result, 10), D.rev.index, dict(fee=1.425 / 1000 * 0.3, stop_loss=0.1), \
        ("PEG", peg_, "{:.2f}", True)


def rev_high(D):
    """營收創高動能:月營收創一年新高的公司裡,挑近半年漲幅最大的 20 檔。"""
    new = (D.rev >= D.rev.rolling(12, min_periods=12).max()) & (D.yoy_m.reindex_like(D.rev) > 0)
    ok = (fd.daily(new.astype(float), D.adj.index) > 0) & (D.adj > D.adj.rolling(60).mean()) & (money(D) >= 1e7) & D.adj.notna()
    up = D.adj.pct_change(120, fill_method=None)
    return largest(up.where(ok), 20), D.rev.index + pd.Timedelta(days=5), {"stop_loss": 0.1}, ("近半年漲幅", up * 100, "{:+.0f}%", False)


def surprise_high(D):
    """驚喜新高:營收比去年同月多出來的金額,放在自己過去 24 個月裡有多意外;再加上股價離一年高點有多近。
    兩個名次相加,取前 20 檔;每月 15 日檢查一次,名次掉出前 40 才換掉。"""
    idx = D.adj.index
    more = D.rev - D.rev / (1 + D.yoy_m.reindex_like(D.rev) / 100)         # 比去年同月多多少
    past = more.shift(1).rolling(24, min_periods=18)
    sd = past.std()
    z = fd.daily(((more - past.mean()) / sd.where(sd > 0)).clip(-10, 10), idx)
    near = D.adj.ffill(limit=5) / D.high.rolling(250, min_periods=120).max()
    days = D.rev.index + pd.Timedelta(days=5)
    check = bt.rebalance_dates(idx, days)
    pool = ((money(D) >= 1e7) & D.adj.notna()).loc[check]
    pct = lambda x: x.loc[check].where(pool).rank(axis=1, pct=True).fillna(0.5)  # noqa: E731  沒有營收資料的給中間名次
    order = (pct(z) + pct(near)).where(pool).rank(axis=1, ascending=False, method="first").to_numpy()
    held, out = np.zeros(order.shape[1], bool), np.zeros(order.shape, bool)
    for i, r in enumerate(order):
        keep = held & (r <= 40)
        fill = np.argsort(np.where(keep | np.isnan(r), np.inf, r))[:20 - keep.sum()]
        held = keep.copy()
        held[fill[np.isfinite(r[fill])]] = True
        out[i] = held
    pos = pd.DataFrame(out, check, D.adj.columns).reindex(idx).ffill().fillna(False).astype(bool)
    return pos, days, {"asof": check[-1]}, ("營收驚喜，標準差倍數", z, "{:.1f}", False)


STRATEGIES = [
    dict(id="surprise", fn=surprise_high, name="驚喜新高", rebalance="每月 15 日收盤後檢查，隔天開盤換股",
         rules=["近 20 日平均成交金額 1,000 萬元以上", "營收驚喜：當月營收比去年同月多出的金額，和自己過去 24 個月相比有多意外",
                "股價離近一年最高點有多近", "兩個名次相加，取前 20 檔，資金平均分配；名次掉出前 40 名才換掉"]),
    dict(id="revhigh", fn=rev_high, name="營收創高動能", rebalance="每月 15 日後換股,虧損 10% 先賣出",
         rules=["當月營收是近 12 個月最高,而且比去年同月成長", "股價在 60 日均線之上", "近 20 日平均成交金額 1,000 萬元以上",
                "依近半年漲幅排序,取前 20 檔"]),
    dict(id="vcp", fn=vcp_breakout, name="VCP 突破", rebalance="每日檢查；跌破 50 日均線或虧損 8% 出場；最多 10 檔，每檔 10% 資金",
         rules=V.RULES + ["近 20 日平均成交金額 1,000 萬元以上"]),
    dict(id="rsi3", fn=rsi3, name="三頻率 RSI", rebalance="每週檢查,持有 60 天或跌破季線出場",
         rules=["RSI120 > 55(長週期上漲)", "RSI60 < 75(中週期別過熱)", "RSI20 三日漲幅 > 2%",
                "RSI20 > 75 連續 3 天(高檔鈍化)", "ROE(近四季)> 0"]),
    dict(id="lowvol", fn=low_vol, name="低波動 30", rebalance="每月換股",
         rules=["平均日成交 > 100 張", "60 日報酬波動率最低的 30 檔"]),
    dict(id="riskadj", fn=risk_adjusted, name="風險調整報酬 前 15", rebalance="每季換股",
         rules=["平均日成交 > 100 張", "ROE(近四季)> 5%、營收年增 > 0", "3 個月與 6 個月報酬皆為正",
                "6 個月報酬 ÷ 120 日波動率 最高的 15 檔"]),
    dict(id="peg", fn=peg, name="本益成長比 PEG", rebalance="每月營收公告(10 日)後換股,停損 10%",
         rules=["近 3 月營收均值 ÷ 近 12 月均值 > 1.1", "當月營收 ÷ 上月 > 0.9",
                "PEG = 本益比(收盤 ÷ 近四季 EPS)÷ 單季營業利益年增率,取最低 10 檔"]),
    dict(id="highvol", fn=high_vol, name="高波動 30(對照組)", rebalance="每月換股",
         rules=["平均日成交 > 100 張", "60 日報酬波動率最高的 30 檔", "用來對照低波動異象,非建議策略"]),
]


# ---------------------------------------------------------------- helpers
def num(v, nd=4):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) or math.isinf(v) else round(v, nd)


def series_points(s, every="W"):
    s = s.dropna()
    if s.empty:
        return []
    s = s.resample(every).last().dropna()
    return [[d.strftime("%Y-%m-%d"), num(v)] for d, v in s.items()]


def latest_picks(D, position, metric, extra=None):
    when = position.index[-1]
    row = position.loc[when].fillna(False).astype(bool)
    codes = [str(c) for c in row[row].index]
    label, mframe, fmt, ascending = metric
    mrow = mframe.loc[when]
    chg = D.close.pct_change().iloc[-1] * 100
    picks = []
    for c in codes:
        m = num(mrow.get(c))
        picks.append({"code": c, "name": D.names.get(c, ""), "industry": D.industry.get(c, ""),
                      "close": num(D.close[c].iloc[-1], 2), "chg": num(chg.get(c), 2),
                      "metric": None if m is None else fmt(m) if callable(fmt) else fmt.format(m), "metricRaw": m})
        if extra:
            picks[-1]["extra"] = extra[1].get(c)
    sign = 1 if ascending else -1
    picks.sort(key=lambda p: (p["metricRaw"] is None, sign * (p["metricRaw"] or 0)))
    return when, label, picks


def run_one(D, spec):
    position, rule, kw, metric, *watch = spec["fn"](D)
    position = position.reindex(index=D.adj.index, columns=D.adj.columns).fillna(False).astype(bool)
    eq, stats = kw["result"] if "result" in kw else bt.run(
        position, D.adj_open, D.adj, rule, start=START, fee=kw.get("fee", FEE), tax=kw.get("tax", TAX),
        stop_loss=kw.get("stop_loss"), slots=kw.get("slots"))
    bench = D.bench.reindex(eq.index).ffill().dropna() if D.bench is not None else pd.Series(dtype=float)
    when, label, picks = latest_picks(D, position.loc[:kw["asof"]] if "asof" in kw else position, metric)
    out = {
        "id": spec["id"], "name": spec["name"], "rebalance": spec["rebalance"], "rules": spec["rules"],
        "stats": {k: num(stats.get(k)) for k in ("cagr", "max_drawdown", "daily_sharpe", "win_ratio", "avg_n_stock")},
        "start": eq.index[0].strftime("%Y-%m-%d"), "end": eq.index[-1].strftime("%Y-%m-%d"),
        "equity": series_points(eq), "bench": series_points(bench / bench.iloc[0]) if len(bench) else [],
        "signalDate": pd.Timestamp(when).strftime("%Y-%m-%d"), "metricLabel": label, "picks": picks, "note": kw.get("note"),
    }
    if spec["id"] in TRACK and D.bench is not None:
        try: out["pickStats"] = ev.history(position, None if isinstance(rule, str) else bt.rebalance_dates(D.adj.index, rule), D.adj_open, D.adj, D.bench_open, D.bench, START)
        except Exception: traceback.print_exc()  # noqa: BLE001  這張表算不出來時，其他結果照常
    if watch:
        w = watch[0]
        _, wlabel, wpicks = latest_picks(D, w["frame"], w["metric"], w["extra"])
        out["watch"] = {"title": "觀察名單：底部已完成、離樞紐點 5% 以內、還沒突破", "metricLabel": wlabel,
                        "extraLabel": w["extra"][0], "picks": wpicks}
    return out


def main():
    D = Data()
    out = []
    for spec in STRATEGIES:
        print(f"[run] {spec['name']}", flush=True)
        try:
            out.append(run_one(D, spec))
            s = out[-1]
            print(f"[ok]  {spec['name']}: 選 {len(s['picks'])} 檔,CAGR {s['stats']['cagr']},MDD {s['stats']['max_drawdown']}"
                  + (f",觀察 {len(s['watch']['picks'])} 檔" if "watch" in s else ""), flush=True)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            out.append({"id": spec["id"], "name": spec["name"], "rebalance": spec["rebalance"],
                        "rules": spec["rules"], "error": f"{type(e).__name__}: {e}"[:300]})
    if all("error" in s for s in out):
        raise SystemExit("所有策略都失敗")
    payload = {
        "generatedAt": int(datetime.now(timezone.utc).timestamp() * 1000),
        "dataDate": D.adj.index.max().strftime("%Y-%m-%d"),
        "strategies": out,
    }
    dump("strat_tw.json", payload)
    print(f"[done] 資料日期 {payload['dataDate']}")


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
