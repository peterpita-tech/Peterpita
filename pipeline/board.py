"""總經儀表板（#/macro）要用、FRED 以外的公開資料，存成 news_out/board.json。每小時跟著新聞一起跑，每個來源各自決定隔多久抓一次。

    cot   期貨大型投機人淨部位（美國期貨管理委員會，每週五公布到週二的部位）
    ff    聯準會升降息機率（聯邦基金期貨，Yahoo Finance）
    tw    台灣景氣燈號、領先指標與同時指標構成項目（國發會，每月 27 日前後）
    ct    六個經濟體的 GDP、物價、失業率、政策利率、領先指標
    mv    這週變動最大的指標：網站上每日與每週的 FRED 序列，和自己過去兩年的一週變動比
    cal   會議與數據公布日（聯準會、歐洲央行、日本央行、美國經濟分析局、FRED）

哪一個來源抓不到，就沿用上一次的內容，錯誤寫在 err，前端會標資料日期。
"""
import csv
import datetime as dt
import io
import json
import os
import re
import sys
import traceback
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import NEWS  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"}
TODAY = dt.date.today()
VER = 3      # 解析方式改了就加一，下一輪會全部重抓
EVERY = {"cot": 6, "ff": 1, "tw": 12, "ct": 12, "cal": 24, "mv": 6}      # 幾小時抓一次


def get(u, **k):
    r = requests.get(u, headers=UA, timeout=90, **k); r.raise_for_status(); return r


def num(v):
    try: v = float(str(v).replace(",", "").strip())
    except ValueError: return None
    return v if v == v else None


# ---------------------------------------------------------------- 期貨多空部位
COT = [("13874+", "S&P 500", "股市"), ("20974+", "那斯達克 100", "股市"), ("12460+", "道瓊工業", "股市"), ("239742", "羅素 2000", "股市"), ("1170E1", "VIX", "股市"), ("042601", "美債 2 年", "債券"), ("043602", "美債 10 年", "債券"), ("098662", "美元指數", "匯率"), ("099741", "歐元", "匯率"), ("097741", "日圓", "匯率"),
       ("096742", "英鎊", "匯率"), ("232741", "澳幣", "匯率"), ("090741", "加幣", "匯率"), ("092741", "瑞士法郎", "匯率"), ("088691", "黃金", "商品"), ("084691", "白銀", "商品"), ("085692", "銅", "商品"), ("067651", "西德州原油", "商品"), ("133741", "比特幣", "商品")]


def cot(_):
    since = (TODAY - dt.timedelta(days=365 * 4 + 30)).isoformat(); codes = ",".join(f"'{c}'" for c, *_ in COT)
    R = get("https://publicreporting.cftc.gov/resource/6dca-aqww.json", params={"$select": "cftc_contract_market_code as c,report_date_as_yyyy_mm_dd as d,noncomm_positions_long_all as l,noncomm_positions_short_all as s", "$where": f"cftc_contract_market_code in({codes}) and report_date_as_yyyy_mm_dd>'{since}'", "$order": "report_date_as_yyyy_mm_dd", "$limit": 20000}).json(); by = {}
    for r in R: by.setdefault(r["c"], {})[r["d"][:10]] = int(float(r["l"])) - int(float(r["s"]))
    out = []
    for c, n, g in COT:
        z = sorted(by.get(c, {}).items())
        if len(z) < 156: continue
        v = [x for _, x in z]; pos = lambda i: round((v[i] - min(v[i - 155:i + 1])) / ((max(v[i - 155:i + 1]) - min(v[i - 155:i + 1])) or 1) * 100); k = len(v) - 1; h = [pos(i) for i in range(max(155, k - 51), k + 1)]
        out.append({"n": n, "g": g, "net": v[-1], "w1": v[-1] - v[-2], "ix": h[-1], "p1": h[-2] if len(h) > 1 else None, "p13": h[-14] if len(h) > 13 else None, "h": h, "d": z[-1][0]})
    if len(out) < 12: raise RuntimeError(f"期貨部位只有 {len(out)} 種")
    return {"up": max(x["d"] for x in out), "r": out}


# ---------------------------------------------------------------- 聯準會升降息機率
MO = {m: i + 1 for i, m in enumerate("January February March April May June July August September October November December".split())}


def fomc():
    """回傳每次會議的決議日（第二天）"""
    t = get("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm").text; out = []
    P = [(m.start(), int(m[1])) for m in re.finditer(r"(\d{4}) FOMC Meetings", t)]
    for i, (a, y) in enumerate(sorted(P)):
        s = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t[a:sorted(P)[i + 1][0] if i + 1 < len(P) else a + 12000])).split(" Note:")[0]
        for m in re.finditer(r"\b([A-Z][a-z]+)(?:/([A-Z][a-z]+))? (\d{1,2})-(\d{1,2})\*?", s):
            mo = MO.get(m[2] or m[1]) or next((v for k, v in MO.items() if k.startswith(m[2] or m[1])), None)
            if mo and y >= TODAY.year:
                try: out.append(dt.date(y, mo, int(m[4])))
                except ValueError: pass
    out = sorted(set(out))
    if not out or out[-1] < TODAY: raise RuntimeError("聯準會會議日程讀不到")
    return out


def implied(M, px, cur, A=()):
    """M：之後每次會議的日子；px：{(年, 月): 期貨隱含的當月平均利率}；cur：現在的有效利率。回傳每次會議前後的利率。
    A：所有會議日，剛開完會的月份平均利率混了會前與會後，不能當定錨。沒有開會的月份整月利率不變，當作定錨；相鄰月份都有會議時，用上一次會後的利率往下推。"""
    has = {(d.year, d.month) for d in (*M, *A)}; nxt = lambda y, m: (y + m // 12, m % 12 + 1); prv = lambda y, m: (y - (m == 1), (m - 2) % 12 + 1); out = []; last = cur
    for d in M:
        k = (d.year, d.month); a = px.get(k)
        if a is None: break
        n = ((dt.date(*nxt(*k), 1)) - dt.date(*k, 1)).days; w = d.day / n; before = px.get(prv(*k)) if prv(*k) not in has and prv(*k) in px and prv(*k) >= (TODAY.year, TODAY.month) else None; after = px.get(nxt(*k)) if nxt(*k) not in has else None
        s = before if before is not None else last
        if after is not None: e = after; s = s if before is not None or last is not None else (a - (1 - w) * e) / w
        elif w < .93: e = (a - w * s) / (1 - w)
        else: break
        out.append((d, s, e)); last = e
    return out


def split(c):
    """利率變動（百分點）拆成各種結果的機率，一次 0.25 個百分點"""
    k = c / .25; lo = int(k // 1); f = k - lo; o = {}
    for i, p in ((lo, 1 - f), (lo + 1, f)):
        if p > .0005: o[i] = round(p, 4)
    return o


def ff(_):
    fomc_all = fomc(); M = [d for d in fomc_all if d >= TODAY]; y, m = TODAY.year, TODAY.month; S = {}
    def one(i):
        yy, mm = y + (m - 1 + i) // 12, (m - 1 + i) % 12 + 1
        try: r = get(f"https://query1.finance.yahoo.com/v8/finance/chart/ZQ{'FGHJKMNQUVXZ'[mm - 1]}{yy % 100}.CBT", params={"range": "6mo", "interval": "1d"}).json()["chart"]["result"][0]
        except Exception: return  # noqa: BLE001  遠月合約可能還沒有報價
        S[yy, mm] = {dt.datetime.fromtimestamp(t, dt.timezone.utc).date(): 100 - c for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c}
    with ThreadPoolExecutor(4) as x: list(x.map(one, range(14)))
    try: eff = {dt.date.fromisoformat(d): v for d, v in local("DFF")[-200:]}
    except Exception: eff = {}  # noqa: BLE001
    if not eff:
        j = get("https://markets.newyorkfed.org/api/rates/unsecured/effr/last/90.json").json()["refRates"]; eff = {dt.date.fromisoformat(r["effectiveDate"]): r["percentRate"] for r in j}
    first = M[0]; key = (first.year, first.month); days = sorted(S.get(key, {})); asof = days[-1]
    def at(day):
        px = {k: v[max(q for q in v if q <= day)] for k, v in S.items() if any(q <= day for q in v)}; e = eff[max(q for q in eff if q <= day)] if any(q <= day for q in eff) else None; mt = [d for d in fomc_all if d >= day]; return {d: (s, z) for d, s, z in implied(mt, px, e, fomc_all)}
    cur = at(asof); s, e = cur[first]; tgt = eff[max(eff)]
    def prob(day):
        z = at(day).get(first) if day else None; return None if not z else {str(k): v for k, v in split(z[1] - s).items()}   # 一律和現在的利率比，中間開過會也不會混進去
    back = lambda n: max((q for q in days if q <= asof - dt.timedelta(n)), default=None)
    return {"up": asof.isoformat(), "eff": tgt, "next": first.isoformat(), "p": prob(asof), "h": [["前一交易日", prob(days[-2])], ["一週前", prob(back(7))], ["一個月前", prob(back(30))]], "path": [[d.isoformat(), round(z, 3)] for d, (_, z) in cur.items()]}


# ---------------------------------------------------------------- 台灣
def tw(_):
    u = get("https://data.gov.tw/api/v2/rest/dataset/6099").json()["result"]["distribution"][0]["resourceDownloadUrl"]; z = zipfile.ZipFile(io.BytesIO(get(u).content)); T = {}
    for n in z.namelist():
        s = z.read(n).decode("utf-8-sig", "ignore")
        if not s.startswith('"Date"'): continue
        R = list(csv.reader(io.StringIO(s))); H = [h.split("(")[0] for h in R[0]]
        for r in R[1:]:
            for h, v in zip(H[1:], r[1:]):
                if v.strip(): T.setdefault(h, {})[f"{r[0][:4]}-{r[0][4:6]}"] = num(v) if h != "景氣對策信號" else v.strip()
    g = lambda k, n=61: [[m, v] for m, v in sorted(T.get(k, {}).items()) if v is not None][-n:]
    def yoy(k): d = T.get(k, {}); return [[m, round((v / d[p] - 1) * 100, 2)] for m, v in sorted(d.items()) if (p := f"{int(m[:4]) - 1}{m[4:]}") in d and v is not None and d[p]][-61:]
    s = g("景氣對策信號綜合分數"); lt = T["景氣對策信號"][s[-1][0]]
    if not 9 <= s[-1][1] <= 45: raise RuntimeError("景氣燈號分數不合理")
    return {"up": s[-1][0], "light": lt, "s": s, "lead": g("領先指標不含趨勢指數"), "un": g("失業率"), "ip": yoy("工業生產指數"), "ex": yoy("海關出口值"), "semi": yoy("名目半導體設備進口"), "m1b": yoy("貨幣總計數M1B"), "ord": g("外銷訂單動向指數")}


# ---------------------------------------------------------------- 各國比較
def oecd(p):
    t = get(f"https://sdmx.oecd.org/public/rest/data/{p}&format=csvfile").text; R = csv.DictReader(io.StringIO(t)); o = {}
    for r in R:
        v = num(r["OBS_VALUE"])
        if v is not None: o.setdefault(r["REF_AREA"], {})[r["TIME_PERIOD"]] = v
    return o


def estat(ds, p):
    """歐盟統計局：回傳最後一個有數字的期別與數值"""
    j = get(f"https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/{ds}?{p}&lastTimePeriod=4").json(); T = list(j["dimension"]["time"]["category"]["index"]); v = {int(k): x for k, x in j["value"].items()}; i = max(v); return [T[i], v[i]]


def dgbas(f, cyc):
    t = get(f"https://nstatdb.dgbas.gov.tw/dgbasAll/webMain.aspx?sys=220&ym={TODAY.year - 1913}01&ymt={TODAY.year - 1911}12&kind=21&type=1&funid={f}&cycle={cyc}&outmode=12&compmode=00&outkind=1&fld0=1&fld1=1&fld2=1").text; return list(csv.reader(io.StringIO(t)))


def bis():
    z = zipfile.ZipFile(io.BytesIO(get("https://data.bis.org/static/bulk/WS_CBPOL_csv_flat.zip").content)); f = io.TextIOWrapper(z.open(z.namelist()[0]), "utf-8"); R = csv.reader(f); h = next(R); ix = lambda k: next(i for i, x in enumerate(h) if x.startswith(k)); a, b, t, v = ix("REF_AREA"), ix("FREQ"), ix("TIME_PERIOD"), ix("OBS_VALUE"); o = {}
    for r in R:
        k = r[a][:2]
        if k in ("US", "JP", "CN", "XM", "KR") and r[b][:1] == "D" and num(r[v]) is not None and r[t] > o.get(k, ("",))[0]: o[k] = (r[t], num(r[v]))
    return o


def local(k):
    """網站已經抓好的 FRED 序列（news.py 存的），[(日期, 數值)]"""
    j = json.loads((NEWS / f"fred/{k}.json").read_text(encoding="utf-8")); d, o = 0, []
    for a, v in zip(j["d"], j["v"]): d += a; o.append(((dt.date(1970, 1, 1) + dt.timedelta(d)).isoformat(), v))
    return [x for x in o if x[1] is not None]


def fred(k, yoy=False):
    R = local(k); m, v = R[-1][0][:7], R[-1][1]
    return [m, round((v / next(x for d, x in R if d[:7] == f"{int(m[:4]) - 1}{m[4:]}") - 1) * 100, 2) if yoy else v]


NAME = {"US": "美國", "TW": "台灣", "EA": "歐元區", "JP": "日本", "CN": "中國", "KR": "韓國"}


def ct(prev):
    old = {r["k"]: r for r in (prev or {}).get("r", [])}; O = {k: {} for k in NAME}; err = []; last = lambda d: [max(d), round(d[max(d)], 2)]
    def do(n, f):
        try: f()
        except Exception as e: err.append(f"{n} {type(e).__name__} {str(e)[:60]}")  # noqa: BLE001
    y0 = TODAY.year - 1; O3 = {"USA": "US", "JPN": "JP", "CHN": "CN", "KOR": "KR"}
    def gdp():
        for a, d in oecd(f"OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_GROWTH_OECD,1.1/Q..CHN+JPN+USA+KOR.S1..B1GQ......GY.?startPeriod={y0}-Q1").items(): O[O3[a]]["gdp"] = last(d)
    def cpi():
        for a, d in oecd(f"OECD.SDD.TPS,DSD_PRICES@DF_PRICES_ALL,1.0/CHN+KOR.M.N.CPI.PA._T.N.GY?startPeriod={y0}-01").items(): O[O3[a]]["cpi"] = last(d)
    def cli():
        for a, d in oecd(f"OECD.SDD.STES,DSD_STES@DF_CLI,/USA+JPN+CHN+KOR+G4E.M.LI...AA...H?startPeriod={y0}-01").items(): m = sorted(d); O["EA" if a == "G4E" else O3[a]]["cli"] = [m[-1], round(d[m[-1]], 2), round(d[m[-1]] - d[m[-4]], 2) if len(m) > 3 else None]
    def jp():
        j = get("https://dashboard.e-stat.go.jp/api/1.0/Json/getData", params={"Lang": "JP", "IndicatorCode": "0703010501010030000", "RegionCode": "00000", "Cycle": "1", "TimeFrom": f"{y0}0100"}).json(); L = j["GET_STATS"]["STATISTICAL_DATA"]["DATA_INF"]["DATA_OBJ"]; d = {x["VALUE"]["@time"][:4] + "-" + x["VALUE"]["@time"][4:6]: num(x["VALUE"]["$"]) for x in L if x["VALUE"].get("@isSeasonal", "1") == "1"}; O["JP"]["cpi"] = last({k: v for k, v in d.items() if v is not None})
    def roc(s): m = re.match(r"(\d+)年第?(\d+)([月季])", s); return f"{int(m[1]) + 1911}-" + (f"Q{m[2]}" if m[3] == "季" else f"{int(m[2]):02d}") if m else None
    def ty(R, c): d = {k: num(r[c]) for r in R[1:] if len(r) > c and (k := roc(r[0])) and num(r[c])}; m = max(d); return [m, round((d[m] / d[f"{int(m[:4]) - 1}{m[4:]}"] - 1) * 100, 2)]
    def twg(): R = dgbas("A018201010", 2); O["TW"]["gdp"] = ty(R, next(i for i, h in enumerate(R[0]) if "連鎖" in h))
    def twc(): O["TW"]["cpi"] = ty(dgbas("A030101015", 1), 1)
    def twr(): z = get("https://cpx.cbc.gov.tw/API/DataAPI/Get?FileName=EG2AM01").json()["data"]["dataSets"][-1]; O["TW"]["rate"] = [z[0].replace("M", "-"), num(z[1])]
    def rate():
        for k, v in bis().items(): O["EA" if k == "XM" else k]["rate"] = list(v)
    def cn(): z = get("https://api.db.nomics.world/v22/series/NBS/M_A0E01/A0E0101?observations=1").json()["series"]["docs"][0]; L = [(p, v) for p, v in zip(z["period"], z["value"]) if num(v) is not None]; O["CN"]["un"] = list(L[-1])
    J = [("GDP", gdp), ("物價", cpi), ("領先指標", cli), ("日本物價", jp), ("台灣 GDP", twg), ("台灣物價", twc), ("台灣利率", twr), ("政策利率", rate), ("中國失業率", cn),
         ("歐元區 GDP", lambda: O["EA"].update(gdp=estat("namq_10_gdp", "geo=EA21&s_adj=SCA&unit=CLV_PCH_SM&na_item=B1GQ"))), ("歐元區物價", lambda: O["EA"].update(cpi=estat("prc_hicp_minr", "geo=EA&coicop18=TOTAL&unit=RCH_A"))), ("歐元區失業率", lambda: O["EA"].update(un=estat("une_rt_m", "geo=EA21&s_adj=SA&age=TOTAL&unit=PC_ACT&sex=T"))),
         ("美國物價", lambda: O["US"].update(cpi=fred("CPIAUCSL", True))), ("美國失業率", lambda: O["US"].update(un=fred("UNRATE"))), ("日本失業率", lambda: O["JP"].update(un=fred("LRHUTTTTJPM156S"))), ("韓國失業率", lambda: O["KR"].update(un=fred("LRHUTTTTKRM156S")))]
    with ThreadPoolExecutor(4) as x: list(x.map(lambda j: do(*j), J))
    try: t = json.loads((NEWS / "board.json").read_text(encoding="utf-8"))["tw"]; O["TW"]["un"] = t["un"][-1]; L = t["lead"]; O["TW"]["cli"] = [L[-1][0], round(L[-1][1], 2), round(L[-1][1] - L[-4][1], 2)]
    except Exception: pass  # noqa: BLE001  第一次執行時台灣資料還沒存檔
    R = [{"k": k, "n": n, **{q: O[k].get(q) or old.get(k, {}).get(q) for q in ("gdp", "cpi", "un", "rate", "cli")}} for k, n in NAME.items()]
    if sum(r[q] is not None for r in R for q in ("gdp", "cpi", "un", "rate", "cli")) < 15: raise RuntimeError("各國資料太少：" + "；".join(err))
    return {"up": TODAY.isoformat(), "r": R, "err": err}


# ---------------------------------------------------------------- 會議與公布日
REL = {"Consumer Price Index": "美國消費者物價（CPI）", "Producer Price Index": "美國生產者物價（PPI）", "Employment Situation": "美國就業報告", "JOLTS": "美國職缺（JOLTS）", "Industrial Production": "美國工業生產", "Michigan Consumer Survey": "密西根大學消費者信心", "ISM Manufacturing": "ISM 製造業", "ISM Non-Manufacturing": "ISM 服務業", "ISM Services": "ISM 服務業", "Empire State Manufacturing": "紐約聯準會製造業調查", "Philadelphia Fed Manufacturing": "費城聯準會製造業調查"}

CEN = {"Advance Monthly Sales for Retail": "美國零售銷售", "New Residential Construction": "美國新屋開工", "Advance Report on Durable Goods": "美國耐久財訂單"}
# 勞工統計局不開放程式讀取，紐約聯準會的日曆又常到當月才補齊，先照勞工統計局公布的 2027 年日程手動列出；日曆有同月同項時以日曆為準
BLS = (("2027-01-05", "美國職缺（JOLTS）"), ("2027-01-08", "美國就業報告"), ("2027-01-13", "美國消費者物價（CPI）"), ("2027-01-14", "美國生產者物價（PPI）"), ("2027-02-05", "美國就業報告"), ("2027-02-11", "美國消費者物價（CPI）"), ("2027-02-12", "美國生產者物價（PPI）"))


def cal(prev):
    out, err = [], []; add = lambda d, n, s, k: out.append([d.isoformat(), n, s, k]) if TODAY <= d <= TODAY + dt.timedelta(120) else None
    def do(n, f):
        try: f()
        except Exception as e: err.append(f"{n} {type(e).__name__} {str(e)[:60]}")  # noqa: BLE001
    def ecb(): [add(dt.datetime.strptime(d, "%d/%m/%Y").date(), "歐洲央行利率決議", "歐洲央行", 1) for d in re.findall(r"<dt>\s*(\d\d/\d\d/\d{4})\s*</dt>\s*<dd>[^<]*monetary policy meeting[^<]*Day 2", get("https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html").text)]
    def boj():
        t = get("https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm").text
        for cap, body in re.findall(r"<caption[^>]*>([\s\S]*?)</caption>([\s\S]*?)</table>", t):
            y = re.search(r"20\d\d", cap)
            for row in re.findall(r"<tr[^>]*>([\s\S]*?)</tr>", body):
                c = re.sub(r"<[^>]+>", " ", (re.findall(r"<t[dh][^>]*>([\s\S]*?)</t[dh]>", row) or [""])[0]); m = re.search(r"([A-Z][a-z]+)\.?\s+\d+\s*\([^)]*\),?\s*(?:([A-Z][a-z]+)\.?\s+)?(\d+)", c)
                if y and m and (mo := next((v for k, v in MO.items() if k.startswith((m[2] or m[1])[:3])), None)): add(dt.date(int(y[0]), mo, int(m[3])), "日本央行利率決議", "日本央行", 1)
    def bea():
        W = {"GDP (": "美國 GDP", "Personal Income and Outlays": "美國個人所得與 PCE 物價", "U.S. International Trade in Goods": "美國貿易收支"}
        for e in get("https://www.bea.gov/news/schedule/ics/online-calendar-subscription.ics").text.split("BEGIN:VEVENT")[1:]:
            d, s = re.search(r"DTSTART[^:]*:(\d{8})", e), re.search(r"SUMMARY:([^\r\n]+)", e)     # 欄位順序不固定，一筆一筆拆
            if not d or not s: continue
            d, s = d[1], s[1]
            n = next((v for k, v in W.items() if s.startswith(k)), None)
            if n: add(dt.datetime.strptime(d, "%Y%m%d").date(), n, "美國經濟分析局", 0)
    def nyf():  # 紐約聯準會整理的美國數據公布日曆，一個月一頁，下個月的頁面還沒出來時沒有格子
        n = 0
        for k in range(3):
            y, m = divmod(TODAY.year * 12 + TODAY.month - 1 + k, 12); a = dt.date(y, m + 1, 1); r = requests.get(f"https://www.newyorkfed.org/research/calendars/i-{a.strftime('%b%y').lower()}.html", headers=UA, timeout=60)
            if a.strftime("%B %Y") not in r.text: continue
            for d, c in re.findall(r"<div>\s*(\d\d)\s*<br\s*/?>([\s\S]*?)</div>", r.text):
                for t in re.findall(r"<a [^>]*>([^<]+)</a>", c):
                    z = next((v for q, v in REL.items() if t.strip().startswith(q)), None)
                    if z: add(a.replace(day=int(d)), z, "紐約聯準會", 0); n += 1
        if not n: raise RuntimeError("日曆沒有內容")
    def cen():
        for n, d in re.findall(r"<tr[^>]*>\s*<td[^>]*>\s*(?:<a[^>]*>)?([^<]+)[\s\S]{0,60}?<td sorttable_customkey=\"(\d{8})", get("https://www.census.gov/economic-indicators/calendar-listview.html").text):
            z = next((v for k, v in CEN.items() if " ".join(n.split()).startswith(k)), None)
            if z: add(dt.datetime.strptime(d, "%Y%m%d").date(), z, "普查局", 0)
    def fed(): [add(d, "聯準會利率決議", "聯準會", 1) for d in fomc()]
    for j in (("聯準會", fed), ("歐洲央行", ecb), ("日本央行", boj), ("經濟分析局", bea), ("紐約聯準會", nyf), ("普查局", cen)): do(*j)
    for d, n in BLS:
        if not any(x[1] == n and x[0][:7] == d[:7] for x in out): add(dt.date.fromisoformat(d), n, "勞工統計局", 0)
    if not out: raise RuntimeError("；".join(err))
    bad = {e.split(" ")[0] for e in err}; out += [x for x in (prev or {}).get("r", []) if x[2].replace("美國", "") in bad and x[0] >= TODAY.isoformat()]
    return {"up": TODAY.isoformat(), "r": sorted({tuple(x) for x in out}), "err": err}


# ---------------------------------------------------------------- 這週變動最大的指標
SKIP = ("DFEDTAR", "IORB", "DPRIME", "SOFR30", "SOFR90", "WALCL_")


def mv(_):
    I = json.loads((NEWS / "fred/i.json").read_text(encoding="utf-8"))["s"]; out = []
    for k, n, cat, u, f, *_x in I:
        if f not in ("日", "週") or cat == "美債" or k.startswith(SKIP): continue
        R = [x for x in local(k) if x[0] >= (TODAY - dt.timedelta(800)).isoformat()]; w = 5 if f == "日" else 1
        if len(R) < 60 or (TODAY - dt.date.fromisoformat(R[-1][0])).days > 14: continue
        v = [x[1] for x in R]; pct = u not in ("%", "百分點", "口") and k != "WEI" and min(v) > max(v) * .25; D = [(v[i] / v[i - w] - 1) * 100 if pct else v[i] - v[i - w] for i in range(w, len(v))]; m = sum(D) / len(D); sd = (sum((x - m) ** 2 for x in D) / (len(D) - 1)) ** .5
        if sd > 0 and D[-1]: out.append({"k": k, "n": n, "c": cat, "u": u, "v": v[-1], "x": round(D[-1], 3), "p": int(pct), "z": round(D[-1] / sd, 2), "d": R[-1][0]})
    out.sort(key=lambda r: -abs(r["z"])); n, keep = {}, []
    for r in out:
        n[r["c"]] = n.get(r["c"], 0) + 1
        if n[r["c"]] <= 6: keep.append(r)
    if len(out) < 30: raise RuntimeError(f"每日與每週序列只有 {len(out)} 條")
    return {"up": max(r["d"] for r in keep), "n": len(out), "r": keep[:40]}


def main():
    p = NEWS / "board.json"; o = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}; now = dt.datetime.now(dt.timezone.utc); T = o.setdefault("t", {}); E = {}; force = "--all" in sys.argv or o.get("ver") != VER; o["ver"] = VER
    for k, f in (("cot", cot), ("ff", ff), ("tw", tw), ("ct", ct), ("cal", cal), ("mv", mv)):
        if not force and k in o and k in T and (now - dt.datetime.fromisoformat(T[k])).total_seconds() < EVERY[k] * 3600 - 600: continue
        try: o[k] = f(o.get(k)); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8"); T[k] = now.isoformat(timespec="seconds"); print("[board]", k, o[k]["up"], o[k].get("err") or "")
        except Exception as e: traceback.print_exc(); E[k] = f"{type(e).__name__} {str(e)[:120]}"  # noqa: BLE001
    try:  # GDPNow 只留最新一季的現值，自己記每天的數字，才能和上週比
        g = local("GDPNOW")[-1]; G = [x for x in o.get("gn", []) if x[0] != TODAY.isoformat()][-30:]; o["gn"] = G + [[TODAY.isoformat(), g[1]]]
    except Exception as e: print("[board] GDPNow", e)  # noqa: BLE001
    o["err"] = E; NEWS.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(o, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__": main()
