"""美債儀表板（#/macro/bond）要用、FRED 以外的公開資料。每小時跟著新聞一起跑，每個來源自己決定隔多久抓一次。

時間序列存成 news_out/fred/<代號>.json（和 FRED 圖表共用格式，總經圖表也查得到），表格存成 news_out/bond.json：
    acm    期限溢價與預期短率（紐約聯準會 ACM 模型，每日）
    yh     MOVE、VXN、美元指數、黃金與七檔美債 ETF 的價格與含息指數（Yahoo Finance）
    tff    資產管理機構的美債期貨淨部位（CFTC，每週）
    pd     一級交易商美債淨部位（紐約聯準會，每週）
    auc    公債標售結果與接下來的標售（TreasuryDirect）、買回（財政部）
    mts    每月財政收支（財政部 MTS 表 9）
    tic    海外持有人（財政部 TIC 表 5）
    soma   聯準會持有美債的期限結構（紐約聯準會 SOMA）
    z1     各部門持有美債（聯準會金融帳 Z.1，每季）
    now    GDPNow 與紐約聯準會 Nowcast 的修正過程、成長風險中位數、專業預測者調查
    talk   聯準會理事演說（聯準會 RSS）
    cbo    國會預算辦公室的報告（CBO RSS）
哪個來源抓不到就沿用上次，錯誤寫在 err。
"""
import csv
import datetime as dt
import io
import json
import re
import sys
import traceback
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import NEWS  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0"}
TODAY = dt.date.today()
VER = 1
EVERY = {"acm": 6, "yh": 2, "tff": 6, "pd": 6, "auc": 1, "mts": 12, "tic": 12, "soma": 12, "z1": 24, "now": 6, "talk": 3, "cbo": 6}   # 幾小時抓一次
NYF, FD, TD = "https://www.newyorkfed.org/medialibrary/", "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/", "https://www.treasurydirect.gov/TA_WS/securities/"
SER = {}     # 代號 → (名稱, 分類, 單位, 頻率, [[日期, 值]…])


def get(u, **k):
    r = requests.get(u, headers=UA, timeout=120, **k); r.raise_for_status(); return r


def num(v):
    try: v = float(str(v).replace(",", "").replace("%", "").strip())
    except ValueError: return None
    return v if v == v else None


def iso(s, f): return dt.datetime.strptime(s, f).date().isoformat()


def add(k, n, u, f, R, c="美債"):
    R = [r for r in sorted(R) if r[1] is not None]
    if len(R) < 5: raise RuntimeError(f"{k} 只有 {len(R)} 筆")
    SER[k] = (n, c, u, f, R); return R[-1][0]


def thin(R, y=3):   # 三年以前每週留一筆，檔案才不會太大
    cut = (TODAY - dt.timedelta(days=365 * y)).isoformat(); w = {}
    for r in R:
        if r[0] < cut: w[dt.date.fromisoformat(r[0]).isocalendar()[:2]] = r
    return sorted(w.values()) + [r for r in R if r[0] >= cut]


def acm(_):
    import xlrd
    s = xlrd.open_workbook(file_contents=get(NYF + "media/research/data_indicators/ACMTermPremium.xls").content).sheet_by_name("ACM Daily"); H = s.row_values(0); D = [(iso(r[0], "%d-%b-%Y"), r) for r in (s.row_values(i) for i in range(1, s.nrows)) if r[0]]; up = ""
    for c, n in (("ACMTP02", "2 年期期限溢價（ACM）"), ("ACMTP05", "5 年期期限溢價（ACM）"), ("ACMTP07", "7 年期期限溢價（ACM）"), ("ACMTP10", "10 年期期限溢價（ACM）"), ("ACMRNY10", "10 年平均預期短率（ACM）")):
        i = H.index(c); up = add(c, n, "%", "日", thin([[d, round(r[i], 4)] for d, r in D if d >= "1990" and isinstance(r[i], float)]))
    return {"up": up}


ETF = [("SHV", "0 到 1 年"), ("SHY", "1 到 3 年"), ("IEI", "3 到 7 年"), ("IEF", "7 到 10 年"), ("TLH", "10 到 20 年"), ("TLT", "20 年以上"), ("TIP", "抗通膨")]


def yh(_):
    DV = {}
    def q(s, r="10y"):
        j = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{s}", params={"range": r, "interval": "1d", "events": "div"}).json()["chart"]["result"][0]; DV[s] = {dt.datetime.fromtimestamp(v["date"], dt.timezone.utc).date().isoformat() for v in ((j.get("events") or {}).get("dividends") or {}).values()}; z = j["indicators"]; C = z["quote"][0]["close"]; A = (z.get("adjclose") or [{}])[0].get("adjclose") or C; g = j["meta"]["gmtoffset"]; o = {}
        for t, c, a in zip(j["timestamp"], C, A):
            if c: o[dt.datetime.fromtimestamp(t + g, dt.timezone.utc).date().isoformat()] = (c, a or c)
        return sorted(o.items())
    up = ""
    for s, k, n, u in (("^MOVE", "MOVE", "美債波動率指數 MOVE", "指數"), ("^VXN", "VXN", "那斯達克 100 波動率 VXN", "指數"), ("DX-Y.NYB", "DXY", "美元指數 DXY", "指數"), ("GC=F", "GOLDF", "COMEX 黃金期貨", "美元／盎司")):
        up = max(up, add(k, n, u, "日", thin([[d, round(c, 2)] for d, (c, _a) in q(s)])))
    E, now = [], TODAY.year
    for s, n in ETF:
        R = q(s, "5y"); add("E_" + s, f"{s} 價格（{n}美債 ETF）", "美元", "日", [[d, round(c, 3)] for d, (c, _a) in R]); add("T_" + s, f"{s} 含息指數（{n}美債 ETF）", "指數", "日", [[d, round(a, 4)] for d, (_c, a) in R])
        def chg(d0, i): b = [x for x in R if x[0] <= d0]; return round((R[-1][1][i] / b[-1][1][i] - 1) * 100, 2) if b else None
        L = dt.date.fromisoformat(R[-1][0]); E.append([s, n, round(R[-1][1][0], 2)] + [chg(x, i) for i in (0, 1) for x in ((L - dt.timedelta(7)).isoformat(), (L - dt.timedelta(30)).isoformat(), f"{L.year - 1}-12-31", (L - dt.timedelta(365)).isoformat())])
    K = [s for s, _n in ETF]; D = max((d for s in K for d in DV[s] if sum(d in DV[x] for x in K) >= 4), default=None); miss = [s for s in K if D and D not in DV[s]]   # 多數 ETF 都配息的那一天，來源還沒有補上的先標出來
    return {"up": R[-1][0], "etf": E, "miss": [D, miss] if miss else None}


TFF = [("042601", "TU", "2 年"), ("044601", "FV", "5 年"), ("043602", "TY", "10 年"), ("043607", "TN", "超長 10 年"), ("020601", "US", "長天期"), ("020604", "UB", "超長天期")]


def tff(_):
    R = get("https://publicreporting.cftc.gov/resource/gpe5-46if.json", params={"$select": "cftc_contract_market_code as c,report_date_as_yyyy_mm_dd as d,asset_mgr_positions_long as l,asset_mgr_positions_short as s,lev_money_positions_long as ll,lev_money_positions_short as ls,open_interest_all as o", "$where": "cftc_contract_market_code in (" + ",".join(f"'{c}'" for c, *_ in TFF) + ") and report_date_as_yyyy_mm_dd>'2012-01-01'", "$limit": "20000", "$order": "report_date_as_yyyy_mm_dd"}).json(); T = []
    for c, k, n in TFF:
        X = sorted({r["d"][:10]: r for r in R if r["c"] == c}.items()); f = lambda r, a: float(r.get(a) or 0)
        up = add("AM_" + k, f"資產管理機構淨多頭：{n}美債期貨", "萬口", "週", [[d, round((f(r, "l") - f(r, "s")) / 1e4, 2)] for d, r in X]); P = [[d, round((f(r, "l") - f(r, "s")) / f(r, "o") * 100, 2)] for d, r in X if f(r, "o")]; add("AMP_" + k, f"資產管理機構淨多頭占未平倉：{n}美債期貨", "%", "週", P)
        v = [x[1] for x in P][-156:]; z = X[-1][1]; T.append([n, k, round((f(z, "l") - f(z, "s")) / 1e4, 1), round((f(z, "l") - f(z, "s") - f(X[-2][1], "l") + f(X[-2][1], "s")) / 1e4, 1), P[-1][1], round(sum(x <= v[-1] for x in v) / len(v) * 100), round((f(z, "ll") - f(z, "ls")) / 1e4, 1)])
    return {"up": up, "t": T}


PD = [("PDPOSGST-TOT", "PD_ALL", "合計（不含 TIPS）"), ("PDPOSGS-B", "PD_B", "國庫券"), ("PDPOSGSC-L2", "PD_2", "2 年以內"), ("PDPOSGSC-G2L3", "PD_3", "2 到 3 年"), ("PDPOSGSC-G3L6", "PD_6", "3 到 6 年"), ("PDPOSGSC-G6L7", "PD_7", "6 到 7 年"), ("PDPOSGSC-G7L11", "PD_11", "7 到 11 年"), ("PDPOSGSC-G11L21", "PD_21", "11 到 21 年"), ("PDPOSGSC-G21", "PD_30", "21 年以上")]


def pd_(_):
    T = []
    for q, k, n in PD:
        R = [[r["asofdate"], num(r["value"])] for r in get(f"https://markets.newyorkfed.org/api/pd/get/{q}.json").json()["pd"]["timeseries"]]; R = [[d, round(v / 1e3, 2)] for d, v in R if v is not None]; up = add(k, f"一級交易商美債淨部位：{n}", "十億美元", "週", R); R = sorted(SER[k][4]); v = [x[1] for x in R][-156:]; T.append([n, k, v[-1], round(v[-1] - v[-2], 1), round(v[-1] - v[-5], 1), round(sum(x <= v[-1] for x in v) / len(v) * 100)])
    return {"up": up, "t": T}


def auc(_):
    def f(j, k): v = num(j.get(k) or ""); return v
    J = []; O = {}
    for t in ("Note", "Bond"): J += get(TD + "auctioned", params={"format": "json", "days": "800", "type": t}).json()
    for j in J:
        c, hy = f(j, "subtotalCompetitiveParAwardedInsideOfOfferingAmount"), f(j, "highYield"); d = (j.get("auctionDate") or j.get("competitiveAuctionCloseDate") or "")[:10]; tp = "TIPS" if j.get("inflationProtected") == "Yes" or j.get("tips") == "Yes" else "F"
        if j.get("floatingRate") == "Yes" or not c or hy is None or not d: continue
        sh = lambda k: round((f(j, k) or 0) / c * 100, 1); yr = re.match(r"(\d+)", j.get("originalSecurityTerm") or j["securityTerm"]); q = f(j, "medianYield") or f(j, "averageMedianYield")
        O[d + j["cusip"]] = [d, int(yr[1]), tp, 1 if j.get("reopening") == "Yes" else 0, hy, f(j, "bidToCoverRatio"), sh("indirectBiddersCompetitiveParAwarded"), sh("directBiddersCompetitiveParAwarded"), sh("primaryDealersCompetitiveParAwarded"), round((f(j, "offeringAmount") or 0) / 1e9), round((hy - q) * 100, 1) if q else None]
    A = sorted(O.values(), key=lambda r: r[0])
    if len(A) < 60: raise RuntimeError(f"標售只有 {len(A)} 筆")
    N = [[(j.get("competitiveAuctionCloseDate") or "")[:10], j.get("securityTerm"), j.get("type") or j["securityType"], round((f(j, "offeringAmount") or 0) / 1e9)] for j in get(TD + "upcoming", params={"format": "json"}).json()]
    B = get(FD + "accounting/od/buybacks_operations", params={"sort": "-operation_date", "page[size]": "16"}).json()["data"]
    return {"up": A[-1][0], "a": A, "n": sorted(x for x in N if x[0] >= TODAY.isoformat()), "b": [[b["operation_date"], b["operation_type"], b["security_type"], b["maturity_bucket"], round((num(b["total_par_amt_offered"]) or 0) / 1e9, 2), round((num(b["total_par_amt_accepted"]) or 0) / 1e9, 2), round((num(b["max_par_amt_redeemed"]) or 0) / 1e9, 1)] for b in B]}


MT = {"20": "個人所得稅", "30": "公司所得稅", "40": "", "50": "社會保險稅", "60": "社會保險稅", "70": "社會保險稅", "80": "其他", "90": "其他", "100": "關稅", "110": "其他", "120": "收入", "140": "國防", "240": "醫療", "250": "聯邦醫療保險", "260": "所得保障", "270": "社會安全", "280": "退伍軍人", "320": "淨利息", "340": "支出"}


def mts(_):
    R, p = [], 1
    while True:
        j = get(FD + "accounting/mts/mts_table_9", params={"fields": "record_date,line_code_nbr,current_month_rcpt_outly_amt", "filter": "record_date:gte:2015-10-01", "page[size]": "5000", "page[number]": str(p)}).json(); R += j["data"]
        if p >= j["meta"]["total-pages"]: break
        p += 1
    M = {}
    for r in R:
        v = num(r["current_month_rcpt_outly_amt"]); n = MT.get(r["line_code_nbr"])
        if v is not None and n: m = M.setdefault(r["record_date"][:7], {}); m[n] = round(m.get(n, 0) + v / 1e9, 2)
    ms = sorted(m for m in M if "收入" in M[m] and "支出" in M[m])
    if len(ms) < 60: raise RuntimeError(f"財政月報只有 {len(ms)} 個月")
    for k, n in (("收入", "MTS_R"), ("支出", "MTS_O"), ("淨利息", "MTS_I"), ("關稅", "MTS_C")): add(n, f"聯邦{k}（當月）", "十億美元", "月", [[m + "-01", M[m].get(k)] for m in ms])
    add("MTS_IP", "淨利息占聯邦支出（近 12 個月）", "%", "月", [[ms[i] + "-01", round(sum(M[x].get("淨利息", 0) for x in ms[i - 11:i + 1]) / sum(M[x]["支出"] for x in ms[i - 11:i + 1]) * 100, 2)] for i in range(11, len(ms))]); add("MTS_CP", "關稅占聯邦收入（近 12 個月）", "%", "月", [[ms[i] + "-01", round(sum(M[x].get("關稅", 0) for x in ms[i - 11:i + 1]) / sum(M[x]["收入"] for x in ms[i - 11:i + 1]) * 100, 2)] for i in range(11, len(ms))])
    return {"up": ms[-1], "m": {m: M[m] for m in ms[-62:]}}


CN = {"Japan": "日本", "United Kingdom": "英國", "China, Mainland": "中國", "Belgium": "比利時", "Cayman Islands": "開曼群島", "Luxembourg": "盧森堡", "Canada": "加拿大", "Ireland": "愛爾蘭", "France": "法國", "Switzerland": "瑞士", "Taiwan": "台灣", "Singapore": "新加坡", "Hong Kong": "香港", "Norway": "挪威", "India": "印度", "Brazil": "巴西", "Korea, South": "南韓", "Saudi Arabia": "沙烏地阿拉伯", "Grand Total": "合計", "Of Which: Foreign Official": "其中外國官方"}


def tic(old):
    L = [x.split("\t") for x in get("https://ticdata.treasury.gov/resource-center/data-chart-center/tic/Documents/slt_table5.txt").text.splitlines()]; h = next(r for r in L if r[0].strip() == "Country"); M = [x.strip() for x in h[1:] if x.strip()]; o = {}
    for r in L:
        n = CN.get(r[0].strip())
        if n: o[n] = {**((old or {}).get("c", {}).get(n) or {}), **{m: num(v) for m, v in zip(M, r[1:]) if num(v) is not None}}
    if "合計" not in o or len(o) < 15: raise RuntimeError("TIC 表格格式變了")
    return {"up": M[0], "c": {n: dict(sorted(v.items())[-60:]) for n, v in o.items()}}


BK = [("1 年以內", 0, 1), ("1 到 5 年", 1, 5), ("5 到 10 年", 5, 10), ("10 年以上", 10, 99)]


def soma(old):
    """每檔持有金額 ÷ 占流通比 = 流通在外金額，分期限加總就是聯準會在各期限的占比。歷史用每月最後一個週三，抓過的不重抓"""
    H = dict((old or {}).get("h") or {}); w = TODAY - dt.timedelta((TODAY.weekday() - 2) % 7); D = []
    for k in range(0, 14):
        y, m = divmod(TODAY.year * 12 + TODAY.month - 1 - k, 12); e = (dt.date(y + (m + 1) // 12, (m + 1) % 12 + 1, 1) - dt.timedelta(1)); D.append(min(w, e - dt.timedelta((e.weekday() - 2) % 7)))
    got = 0
    for d in sorted(set(D)):
        if d.isoformat() in H and (w - d).days > 10: continue
        j = []
        for b in (d, d - dt.timedelta(7)):
            r = requests.get(f"https://markets.newyorkfed.org/api/soma/tsy/get/all/asof/{b.isoformat()}.json", headers=UA, timeout=90); j = r.json()["soma"]["holdings"] if r.ok else []
            if j: break
        if not j: continue
        a = dt.date.fromisoformat(j[0]["asOfDate"]); S = [[0, 0] for _ in BK]
        for x in j:
            p, q, y = num(x["parValue"]) or 0, num(x["percentOutstanding"]), (dt.date.fromisoformat(x["maturityDate"]) - a).days / 365.25
            i = next(i for i, (_n, lo, hi) in enumerate(BK) if y <= hi); S[i][0] += p / 1e9; S[i][1] += p / q / 1e9 if q else 0
        H[a.isoformat()] = [[round(u, 1), round(v, 1)] for u, v in S]; got += 1
    if not H: raise RuntimeError("SOMA 抓不到")
    H = dict(sorted(H.items())[-26:]); return {"up": max(H), "h": H, "b": [b[0] for b in BK]}


ZH = [("外國", "LM263061105", "LM263061110"), ("聯準會", "LM713061103", "LM713061113"), ("貨幣市場基金", "FL633061105", "FL633061110"), ("共同基金與 ETF", "LM653061105+LM563061103+LM553061103", "LM653061113"), ("銀行", "LM763061100+LM753061103+LM743061103+LM473061105", ""), ("退休基金", "LM573061105+LM343061105+LM223061143", ""), ("保險公司", "LM513061105+LM543061105", "LM513061115+LM543061115"), ("家戶", "LM153061105", ""), ("避險基金（美國註冊）", "LM623061103", ""), ("州與地方政府", "LM213061103", "")]


def z1(_):
    """聯準會金融帳 F3.2.s：每季誰持有美債。國庫券只有部分持有人有拆分"""
    import zipfile
    R = list(csv.DictReader(io.StringIO(zipfile.ZipFile(io.BytesIO(get("https://www.federalreserve.gov/releases/z1/current/z1_csv_files.zip").content)).read("csv/F3_2_s.csv").decode()))); g = lambda r, ks: sum(num(r.get(k + ".Q")) or 0 for k in ks.split("+")) / 1e6 if ks else None; o = []
    for r in R:
        if r["date"] < "2000": continue
        T = g(r, "LM893061105" if "LM893061105.Q" in r else "FL893061105"); V = [round(g(r, a), 4) for _n, a, _b in ZH]; o.append([r["date"].replace(":", ""), round(T, 4), V + [round(T - sum(V), 4)], [round(g(r, b), 4) if b else None for _n, _a, b in ZH], round(g(r, "FL313161110"), 4)])
    if len(o) < 60 or not 5 < o[-1][1] < 90: raise RuntimeError("Z.1 表格格式變了")
    return {"up": o[-1][0], "n": [z[0] for z in ZH] + ["其他"], "r": o}


def now_(_):
    import openpyxl
    w = openpyxl.load_workbook(io.BytesIO(get("https://www.atlantafed.org/-/media/Project/Atlanta/FRBA/Documents/research-and-data/data/gdpnow/GDPTrackingModelDataAndForecasts.xlsx").content), read_only=True, data_only=True); G = []
    for r in w["Contributions"].iter_rows(min_row=3, max_col=12, values_only=True):
        if isinstance(r[0], dt.datetime) and isinstance(r[1], dt.datetime) and num(r[9]) is not None: G.append([r[0].date().isoformat(), f"{r[1].year}Q{(r[1].month + 2) // 3}", [round(num(x) or 0, 2) for x in r[2:8]], round(num(r[9]), 2), str(r[11] or "")[:120]])
    G.sort(); qs = sorted({g[1] for g in G})[-2:]; N = {}
    for q in qs + [f"{int(qs[-1][:4]) + (qs[-1][5] == '4')}Q{int(qs[-1][5]) % 4 + 1}"]:
        r = requests.get(NYF + f"Research/Interactives/Data/NowCast/data/{q}.csv", headers=UA, timeout=60)
        if r.ok and "html" not in r.headers.get("content-type", ""): N[q] = r.text
    def nc(t, q):   # 每次更新的最後一筆就是當天的估計；影響最大的幾項資料另外列
        U = {}
        for r in csv.DictReader(io.StringIO(t)):
            if not num(r["Nowcast"]) or not r["Year"]: continue
            U.setdefault(iso(r["Update"] + "-" + r["Year"], "%d-%b-%Y"), []).append(r)
        R = [[d, round(num(x[-1]["Nowcast"]), 2), num(x[-1]["50_lb"]), num(x[-1]["50_ub"])] for d, x in sorted(U.items())]; L = U[R[-1][0]] if R else []
        return {"r": R, "w": [[x["Data Series"], round(num(x["Impact"]) or 0, 2)] for x in sorted(L, key=lambda x: -abs(num(x["Impact"]) or 0))[:5]]}
    o = {"up": G[-1][0], "g": [g for g in G if g[1] in qs], "n": {q: nc(t, q) for q, t in N.items()}}
    R = [[iso(r["Date"], "%d-%b-%y"), num(r["p50"])] for r in csv.DictReader(io.StringIO(get(NYF + "Research/Interactives/Data/outlook-at-risk/oar-growth-time.csv").text))]; add("OARG", "未來四季 GDP 成長中位數（紐約聯準會）", "%", "月", [[d, v] for d, v in R if v is not None])
    s = openpyxl.load_workbook(io.BytesIO(get("https://www.philadelphiafed.org/-/media/FRBP/Assets/Surveys-And-Data/survey-of-professional-forecasters/historical-data/medianGrowth.xlsx").content), read_only=True, data_only=True)["RGDP"]
    add("SPFG", "專業預測者：未來四季 GDP 成長（費城聯準會調查）", "%", "季", [[f"{int(r[0])}-{int(r[1]) * 3 - 1:02d}-15", round(sum(r[3:7]) / 4, 2)] for r in s.iter_rows(min_row=2, values_only=True) if r[0] and r[0] >= 1990 and all(isinstance(x, (int, float)) for x in r[3:7])])
    return o


def talk(_):
    X = ET.fromstring(get("https://www.federalreserve.gov/feeds/speeches.xml").content); R = []
    for i in X.iter("item"):
        t = (i.findtext("title") or "").strip(); d = dt.datetime.strptime((i.findtext("pubDate") or "")[5:16], "%d %b %Y").date().isoformat(); R.append([d, t.split(",", 1)[0].strip(), t.split(",", 1)[-1].strip(), (i.findtext("link") or "").strip()])
    R.sort(reverse=True); return {"up": R[0][0], "r": R[:10]}


def cbo(_):
    X = ET.fromstring(get("https://www.cbo.gov/publications/all/rss.xml").content); R = []
    for i in X.iter("item"):
        t = re.sub(r"\s+", " ", (i.findtext("title") or "")).strip()
        if re.search(r"Speaking|Presentation|Director|Visiting|Work in Progress", t): continue
        if not re.search(r"Budget|Deficit|Debt|Tariff|Revenue|Econom|Outlook|Tax|Interest|Social Security|Medicare|Medicaid|Fiscal|Financ|Spending|Shutdown", t): continue
        R.append([dt.datetime.strptime((i.findtext("pubDate") or "")[5:16], "%d %b %Y").date().isoformat(), t, (i.findtext("link") or "").strip()])
    if not R: raise RuntimeError("CBO 沒有資料")
    return {"up": R[0][0], "r": R[:8]}


def pack(R):
    D = [(dt.date.fromisoformat(r[0]) - dt.date(1970, 1, 1)).days for r in R]; return {"d": [D[0]] + [b - a for a, b in zip(D, D[1:])], "v": [r[1] for r in R]}


def main():
    p = NEWS / "bond.json"; o = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}; now = dt.datetime.now(dt.timezone.utc); T = o.setdefault("t", {}); E = {}; force = "--all" in sys.argv or o.get("ver") != VER; o["ver"] = VER; only = [a for a in sys.argv[1:] if a in EVERY]
    for k, f in (("acm", acm), ("yh", yh), ("tff", tff), ("pd", pd_), ("auc", auc), ("mts", mts), ("tic", tic), ("soma", soma), ("z1", z1), ("now", now_), ("talk", talk), ("cbo", cbo)):
        if (only and k not in only) or (not only and not force and k in o and k in T and (now - dt.datetime.fromisoformat(T[k])).total_seconds() < EVERY[k] * 3600 - 600): continue
        try: o[k] = f(o.get(k)); T[k] = now.isoformat(timespec="seconds"); print("[bond]", k, o[k]["up"], flush=True)
        except Exception as e: traceback.print_exc(); E[k] = f"{type(e).__name__} {str(e)[:120]}"  # noqa: BLE001
    F = NEWS / "fred"; F.mkdir(parents=True, exist_ok=True); i = F / "i.json"; I = json.loads(i.read_text(encoding="utf-8")) if i.exists() else {"up": "", "s": []}; J = lambda q, x: q.write_text(json.dumps(x, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for k, (n, c, u, f, R) in SER.items(): J(F / f"{k}.json", pack(R)); I["s"] = [x for x in I["s"] if x[0] != k] + [[k, n, c, u, f, R[-1][0], float(f"{R[-1][1]:.6g}")]]
    if SER: J(i, I)
    o["err"] = E; J(p, o); print(f"[bond] 序列 {len(SER)}，失敗 {list(E)}")


if __name__ == "__main__": main()
