"""甘乃準指標(小外資台指期籌碼)資料抓取。

資料來源(期交所,每個交易日下午公布):
  1. 三大法人-區分各期貨契約:外資、投信在臺股期貨 / 小型臺指 / 微型臺指的未平倉淨口數
  2. 大額交易人未沖銷部位:臺股期貨(所有月份)前五大「特定法人」買方 / 賣方口數
  3. 加權指數收盤價(Yahoo ^TWII),畫圖對照用

計算(大台等值口數:臺股期貨 + 小型臺指 / 4 + 微型臺指 / 20)
  外資淨部位 F = 外資未平倉淨口數
  投信淨部位 T = 投信未平倉淨口數
  五大特法淨 L = 前五大特定法人買方 - 賣方(所有月份)
  大外資 = L - T
  小外資(甘乃準)= F - 大外資

接續上一版 out/gann.json(沒有就用網站上的版本),只補最近幾天。
期交所三大法人資料只開放查詢近 3 年;資料會一直累積,不刪舊的。只存原始數字,指標在網頁上計算。
"""
import argparse
import csv
import datetime as dt
import io
import json
import re
import sys
import time

import requests

from common import OUT as DIR, SITE

OUT = DIR / "gann.json"
TW = dt.timezone(dt.timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
      "Referer": "https://www.taifex.com.tw/cht/3/futContractsDate"}
INST_URL = "https://www.taifex.com.tw/cht/3/futContractsDateDown"
LARGE_URL = "https://www.taifex.com.tw/cht/3/largeTraderFutDown"
# 商品名稱 → 換算成大台的倍數
WEIGHT = [("臺股期貨", 1.0), ("小型臺指", 0.25), ("微型臺指", 0.05)]
S = requests.Session()
S.headers.update(UA)


def post_csv(url, start, end, extra=None, tries=4):
    data = {"queryStartDate": start.strftime("%Y/%m/%d"), "queryEndDate": end.strftime("%Y/%m/%d")}
    data.update(extra or {})
    for k in range(tries):
        try:
            r = S.post(url, data=data, timeout=60)
            r.raise_for_status()
            txt = r.content.decode("cp950", errors="replace")
            if "<html" in txt[:500].lower():          # 查無資料或錯誤時回傳網頁
                return []
            rows = [row for row in csv.reader(io.StringIO(txt)) if any(c.strip() for c in row)]
            return rows
        except Exception as e:  # noqa: BLE001
            print(f"  {url.rsplit('/', 1)[1]} {data['queryStartDate']} 失敗({e}),重試 {k + 1}", flush=True)
            time.sleep(5 * (k + 1))
    raise RuntimeError(f"期交所下載失敗:{url}")


def num(s):
    m = re.search(r"-?[\d,]+(?:\.\d+)?", str(s))
    return float(m.group().replace(",", "")) if m else None


def col(head, *keys, avoid=()):
    for i, h in enumerate(head):
        h2 = h.strip().replace(" ", "")
        if all(k in h2 for k in keys) and not any(a in h2 for a in avoid):
            return i
    raise KeyError(f"找不到欄位 {keys};表頭 = {head}")


def pdate(s):
    s = s.strip()
    for f in ("%Y/%m/%d", "%Y-%m-%d", "%Y%m%d"):
        try:
            return dt.datetime.strptime(s, f).date()
        except ValueError:
            pass
    return None


def institutional(start, end, debug=False):
    """{date: {"fi": 外資淨, "it": 投信淨}}(大台等值)。"""
    rows = post_csv(INST_URL, start, end, {"commodityId": ""})
    if debug and rows:
        print("  [三大法人] 表頭:", rows[0], flush=True)
        print("  [三大法人] 第一列:", rows[1] if len(rows) > 1 else None, flush=True)
    if not rows:
        return {}
    h = rows[0]
    rows = [h] + [r for r in rows[1:] if len(r) >= len(h)]
    ci, cn, cw, cnet = col(h, "日期"), col(h, "商品"), col(h, "身份"), col(h, "未平倉", "口數", "淨額")
    out = {}
    for r in rows[1:]:
        d = pdate(r[ci])
        if not d:
            continue
        name, who = r[cn].strip(), r[cw].strip()
        w = next((w for k, w in WEIGHT if k in name), None)
        key = "fi" if "外資" in who else "it" if "投信" in who else None
        if w is None or key is None:
            continue
        v = num(r[cnet])
        if v is None:
            continue
        rec = out.setdefault(d, {"fi": 0.0, "it": 0.0, "_n": set()})
        rec[key] += v * w
        rec["_n"].add(name)
    for d, rec in list(out.items()):
        if not any("臺股期貨" in n for n in rec.pop("_n")):
            del out[d]                      # 沒有臺股期貨列 → 資料不完整
    return out


def large(start, end, debug=False):
    """{date: {"b5": 前五大特法買, "s5": 前五大特法賣, "oi": 全市場未沖銷}}(臺股期貨、所有月份)。"""
    rows = post_csv(LARGE_URL, start, end)
    if debug and rows:
        print("  [大額交易人] 表頭:", rows[0], flush=True)
        for r in rows[1:6]:
            print("  [大額交易人] 範例:", r, flush=True)
    if not rows:
        return {}
    h = rows[0]
    rows = [h] + [r for r in rows[1:] if len(r) >= len(h)]
    ci = col(h, "日期")
    cc = col(h, "商品", avoid=("名稱",))
    cm = col(h, "到期")
    ct = col(h, "交易人", "類別")
    cb5 = col(h, "前五大", "買")
    cs5 = col(h, "前五大", "賣")
    coi = col(h, "全市場")
    best = {}
    for r in rows[1:]:
        d = pdate(r[ci])
        if not d or r[cc].strip().upper() != "TX":
            continue
        t = r[ct].strip()
        if not (t == "1" or "特定" in t):
            continue
        oi = num(r[coi]) or 0
        # 「所有月份」那一列的全市場未沖銷部位最大
        if d not in best or oi > best[d]["oi"]:
            best[d] = {"b5": num(r[cb5]), "s5": num(r[cs5]), "oi": oi, "m": r[cm].strip()}
    if debug:
        codes = sorted({(r[cc].strip(), r[cc + 1].strip()) for r in rows[1:] if "臺" in r[cc + 1] or "指" in r[cc + 1]})
        print("  [大額交易人] 指數類商品:", codes, flush=True)
    if debug and best:
        d = max(best)
        print(f"  [大額交易人] {d} 選用到期月份欄 = {best[d]['m']}", flush=True)
    return {d: {k: v for k, v in x.items() if k != "m"} for d, x in best.items()}


def twii(start):
    """加權指數收盤價,讀共用股價"""
    import px
    f = px.load("tw").get("^TWII")
    return {} if f is None else {i.date(): round(float(v), 2) for i, v in f["Close"].items() if i.date() >= start}


def months(start, end):
    a = start
    while a <= end:
        b = min((a.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1), end)
        yield a, b
        a = b + dt.timedelta(days=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=float, default=0, help="只保留近幾年(0 = 全部保留)")
    a = ap.parse_args()
    today = dt.datetime.now(TW).date()
    keep_from = today - dt.timedelta(days=int(365.25 * a.years)) if a.years else dt.date(1990, 1, 1)
    try:   # 期交所三大法人只能查詢近 3 年(含當天往前 3 年的同一天)
        floor = today.replace(year=today.year - 3)
    except ValueError:
        floor = today.replace(year=today.year - 3, day=28)

    old = {}
    try:
        if OUT.exists(): L = json.loads(OUT.read_text(encoding="utf-8"))["rows"]
        else:
            r = requests.get(SITE + "/gann/data.json", timeout=30)
            if r.ok: L = r.json()["rows"]
            else:
                j = requests.get(SITE + "/data/gann.json", timeout=30).json(); L = [{"d": d, **{k: j[k][i] for k in ("fi", "it", "b5", "s5", "oi")}, "twii": j["ix"][i]} for i, d in enumerate(j["d"])]
        old = {r["d"]: r for r in L}; print(f"[gann] 接續上一版 {len(old)} 天(到 {max(old)})", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"[gann] 讀不到上一版({e}),從頭抓", flush=True)
    gap = old and min(old) > (floor + dt.timedelta(days=7)).isoformat()   # 舊資料不到 3 年 → 往前補
    if old and max(old) >= today.isoformat() and not gap:
        print(f"[gann] 今天 {today} 的資料已經有了,不用再抓", flush=True)
        return keep(old)
    start = (dt.date.fromisoformat(max(old)) - dt.timedelta(days=10)) if old else max(floor, keep_from)
    spans = ([(floor, dt.date.fromisoformat(min(old)))] if gap else []) + [(start, today)]
    if gap:
        print(f"[gann] 往前補 {floor} ~ {min(old)}", flush=True)

    inst, lg = {}, {}
    first = True
    try:
        for s, e in (m for a0, b0 in spans for m in months(a0, b0)):
            print(f"[gann] 期交所 {s} ~ {e}", flush=True)
            inst.update(institutional(s, e, debug=first))
            lg.update(large(s, e, debug=first))
            first = False
            time.sleep(1.5)
    except Exception as e:  # noqa: BLE001
        if not old:
            raise
        print(f"::warning::期交所這次抓不到({str(e)[:120]}),網站保留上一版,等下一次排程", flush=True)
        return keep(old)
    idx = twii(min(x for x, _ in spans) - dt.timedelta(days=5))

    rows = dict(old)
    for d in sorted(set(inst) & set(lg)):
        rows[d.isoformat()] = {"d": d.isoformat(), "fi": round(inst[d]["fi"], 2), "it": round(inst[d]["it"], 2),
                               "b5": lg[d]["b5"], "s5": lg[d]["s5"], "oi": lg[d]["oi"], "twii": idx.get(d)}
    for d, v in idx.items():                      # 補上之前缺的指數
        if d.isoformat() in rows and rows[d.isoformat()].get("twii") is None:
            rows[d.isoformat()]["twii"] = v
    only_inst = sorted(set(inst) - set(lg))
    if only_inst:
        print(f"::notice::{only_inst[-1]} 起大額交易人資料尚未公布,先略過", flush=True)
    rows = [rows[k] for k in sorted(rows) if k >= keep_from.isoformat()]
    if not rows:
        sys.exit("[gann] 沒有任何資料")
    if old and rows[-1]["d"] <= max(old) and not gap:
        print(f"[gann] 期交所還沒公布 {rows[-1]['d']} 之後的資料,等下一次排程", flush=True)
        return keep(old)
    save(rows)
    last = rows[-1]
    big = last["b5"] - last["s5"] - last["it"]
    print(f"[gann] 完成 {len(rows)} 天,最新 {last['d']}:外資 {last['fi']:.0f} 投信 {last['it']:.0f} "
          f"五大特法淨 {last['b5'] - last['s5']:.0f} → 大外資 {big:.0f} 小外資 {last['fi'] - big:.0f}", flush=True)


def save(rows):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"updated": dt.datetime.now(TW).strftime("%Y-%m-%d %H:%M"), "rows": rows}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def keep(old):
    """沒有新資料：補上缺的加權指數，本機沒有檔案時把上一版存下來"""
    n = 0; ix = twii(dt.date.fromisoformat(max(old)) - dt.timedelta(days=40)) if old else {}
    for d, v in ix.items():
        r = old.get(d.isoformat())
        if r and r.get("twii") != v: r["twii"] = v; n += 1
    if old and (n or not OUT.exists()): save([old[k] for k in sorted(old)])
    print(f"[gann] 沒有新的籌碼資料{f'，更新 {n} 天指數' if n else ''}", flush=True)


if __name__ == "__main__":
    main()
