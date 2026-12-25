"""行事曆：法說會、除權息、股東會、美股財報與休市日。

法說會取自重大訊息第 12 款的公告內文；除權息、股東會與休市日取自證交所與櫃買的公開資料；美股財報日取自個股檔。
事件格式 [日期, 種類, 代號, 說明]；種類 c 法說會、d 除權息、m 股東會、u 美股財報。
"""
import datetime as dt
import json
import re
import time
from pathlib import Path

import requests

UA = {"User-Agent": "Mozilla/5.0"}
TWSE, TPEX = "https://openapi.twse.com.tw/v1/", "https://www.tpex.org.tw/openapi/v1/"
load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))


def roc(s):
    """民國日期 1160107 或 115/12/28 → 2027-01-07"""
    m = re.fullmatch(r"\s*(\d{3})[/.年]?(\d{1,2})[/.月]?(\d{1,2})日?\s*", str(s or ""))
    try: return dt.date(int(m[1]) + 1911, int(m[2]), int(m[3])).isoformat() if m else None
    except ValueError: return None


def api(u, n=3):
    for i in range(n):
        try: r = requests.get(u, headers=UA, timeout=40); r.raise_for_status(); return r.json()
        except Exception:  # noqa: BLE001
            if i == n - 1: raise
            time.sleep(4)


def confs(D, today):
    """重大訊息裡的法說會。同一家同一天只留最後一則公告；連開多天的寫成起訖日"""
    z = load(D / "mops.json"); txt, out = {}, {}
    for r in reversed(z["r"]):
        if "12" not in r[5] or "說明會" not in r[4] + r[5] and "法說" not in r[4]: continue
        fix = lambda s: re.sub(r"[\ue000-\uf8ff]", "", re.sub(r"證[\ue000-\uf8ff]", "證券", s)); t = fix(txt.setdefault(r[0], load(D / f"mops/{r[0]}.json"))[r[6]]); g = lambda k: (re.search(rf"{k}[：:]\s*(.+?)(?=\n\d\.|\n[^\n]*[：:]|$)", t, re.S) or [None, ""])[1]
        ds = [x for x in (roc(m) for m in re.findall(r"\d{3}/\d{1,2}/\d{1,2}", g("召開法人說明會之日期"))) if x]
        if not ds or ds[-1] < today: continue
        h = re.search(r"(\d{1,2})\s*時\s*(\d{1,2})\s*分", g("召開法人說明會之時間")); tm = f"{int(h[1]):02d}:{int(h[2]):02d}" if h and int(h[1]) else ""
        w = re.sub(r"\s+", "", re.sub(r"[（(].*", "", g("召開法人說明會之地點"), flags=re.S)); host = re.search(r"參加\s*(.{2,14}?)\s*(?:股份有限公司)?(?:所)?(?:舉辦|舉行|主辦|召開)", fix(r[4])); host = re.sub(r"公司$", "", re.sub(r"交易$", "交易所", host[1])) if host else ""
        w = "線上" if re.search(r"線上|視訊|直播|webcast|online|https?:", w + t[:0], re.I) else w[:22]
        end = f"，到 {int(ds[-1][5:7])}/{int(ds[-1][8:])}" if ds[-1] != ds[0] else ""
        out[(r[2], ds[0])] = [max(ds[0], today), "c", r[2], "　".join(x for x in (tm + end if tm or end else "", f"{host}主辦" if host else "", w) if x)]
    return list(out.values())


def exdiv(today):
    out = []
    n = lambda v: f"{float(v):.4f}".rstrip("0").rstrip(".") if re.fullmatch(r"\s*\d+(\.\d+)?\s*", str(v or "")) and float(v) > 0 else ""   # 還沒決定時會寫「尚未公告」
    for r in api(TWSE + "exchangeReport/TWT48U_ALL"): out.append((roc(r["Date"]), r["Code"].strip(), r["Exdividend"], n(r.get("CashDividend")), n(r.get("StockDividendRatio"))))
    for r in api(TPEX + "tpex_exright_prepost"): out.append((roc(r["ExRrightsExDividendDate"]), r["SecuritiesCompanyCode"].strip(), r["ExRrightsExDividend"].replace("除", ""), n(r.get("CashDividend")), n(r.get("StockDividendRatio"))))
    return [[d, "d", c, "除" + k + (f"　現金 {a} 元" if a else "") + (f"　配股 {b}" if b else "")] for d, c, k, a, b in out if d and d >= today]


def meetings(today):
    out = {}
    for u in (TWSE + "opendata/t187ap41_L", TPEX + "t187ap41_O"):
        for r in api(u):
            d = roc(r["開會日期"]); c = r["公司代號"].strip()
            if d and d >= today: out[(c, d)] = [d, "m", c, "股東" + r["股東常(臨時)會"].strip()]
    return list(out.values())


def holidays(today):
    out = []
    for r in api(TWSE + "holidaySchedule/holidaySchedule"):
        d = roc(r["Date"]); nm = r["Name"].strip()
        if d and d >= today and not re.search(r"交易日|開始交易|最後交易", nm) and dt.date.fromisoformat(d).weekday() < 5: out.append([d, re.sub(r"。$", "", nm)])
    return out


def build(D, earn=None, old=None):
    """earn：美股 [(代號, 財報日)]；只更新公告時 earn 留空，其他種類沿用 old"""
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date().isoformat(); warn, keep = [], [e for e in (old or {}).get("e", []) if e[0] >= today]
    def get(k, f):
        try: return f()
        except Exception as x:  # noqa: BLE001  單一來源失敗就沿用上一版
            print(f"[cal] {k}讀取失敗：{x}"); warn.append(f"行事曆的{k}讀取失敗，沿用上一版"); return None
    E = []
    for k, nm, f in (("c", "法說會", lambda: confs(D, today)), ("d", "除權息", lambda: exdiv(today)), ("m", "股東會", lambda: meetings(today)), ("u", "美股財報", lambda: [[d, "u", s, "公布財報"] for s, d in earn or [] if d >= today])):
        v = get(nm, f) if earn is not None or k == "c" else None; E += v if v is not None else [e for e in keep if e[1] == k]
    h = get("休市日", lambda: holidays(today)) if earn is not None else None
    return {"up": today, "h": h if h is not None else [x for x in (old or {}).get("h", []) if x[0] >= today], "e": sorted(E)}, warn
