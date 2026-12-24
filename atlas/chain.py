"""供應鏈：把 src/chain.json 的公司介紹併進每檔股票，並整理出「誰提到誰」的索引。"""
import json, re
from collections import defaultdict
from pathlib import Path
WL = re.compile(r"\[\[([^\[\]]+?)\]\]")
SIDE = {"上游": "b", "下游": "s"}  # b：從對方採購；s：供貨給對方；m：其他提到
# 太籠統的詞不做連結
DROP = set("AI 半導體 ODM OEM EMS CSP 伺服器 自動化 網通 水泥 汽車 紡織 營造 不動產 鋼筋 台灣 中國 美國 日本 台北 新竹 高雄 桃園 新北 台中 經濟部 財政部 金管會 工業 塑膠粒 POS IC設計 IC 設計 消費電子 消費性電子 電子 LINE UL RE100 IATF 16949".split()) | {"IC 設計", "IATF 16949"}
SAME = dict(x.split(":") for x in """聯華電子:聯電 中國鋼鐵:中鋼 台塑石化:台塑化 中華航空:華航 中華工程:中工 南亞電路板:南電 台南紡織:南紡 momo購物網:富邦媒 PChome:網家 台灣水泥:台泥 亞洲水泥:亞泥 統一超商:統一超 臻鼎:臻鼎-KY 光寶:光寶科 士林電機:士電 裕隆日產:裕日車 長榮國際儲運:榮運 台灣國際造船:台船 遠東百貨:遠百 玉山銀行:玉山金 國泰世華銀行:國泰金 國泰人壽:國泰金 富邦人壽:富邦金 元大證券:元大金 中國信託:中信金 三星科技:三星* Nvidia:NVIDIA adidas:Adidas Puma:PUMA TI:Texas_Instruments WD:Western_Digital 比亞迪:BYD Huawei:華為 三星:Samsung 三星電子:Samsung 中油:台灣中油 GAP:Gap 臺灣證券交易所:台灣證券交易所 ASICS:Asics 台達電子:台達電 中華電信:中華電 臺灣水泥:台泥 百和興業:百和興業-KY""".split())
SAME["SK 海力士"] = "SK Hynix"
SAME = {k: v.replace("_", " ") for k, v in SAME.items()}
NOT = {"聯合利華", "聯合航空", "聯合信用卡中心", "東洋油墨", "東森購物", "統一工業", "統一健身俱樂部", "中鋼鋁業", "中鋼運通", "華夏玻璃", "華新焦家", "長榮空廚", "長榮航勤", "中華民國空軍", "中華民國海軍", "中華民國國防部", "三商美邦人壽", "遠雄人壽", "聯合再生能源"}
SUF = "電子 科技 光電 半導體 鋼鐵 塑膠 建設 營造 工程 精密 工業 實業 企業 電腦 資訊 電機 金控 金融控股 投控 控股 紡織 食品 化學 石化 化工 造漆 海運 航運 電裝 電信 機械 精機 建材 國際 便利商店 開發 材料 生技 製藥 電業 電池 橡膠 輪胎 化科 資通 集成 設計 銀行 網路 通訊 數位 集團 汽車 建材實業 大哥大 新世紀 麗華 先進 旅遊 瓦斯 房屋 興業 化成 圓 磁電".split()
US = {k: v for k, v in (x.split(":") for x in """NVIDIA:NVDA|Dell:DELL|Apple:AAPL|HP:HPQ|Intel:INTC|Microsoft:MSFT|Microsoft Azure:MSFT|Google:GOOGL|Google Cloud:GOOGL|Amazon:AMZN|AWS:AMZN|AMD:AMD|Tesla:TSLA|Meta:META|Sony:SONY|Micron:MU|Broadcom:AVGO|Qualcomm:QCOM|Nike:NKE|Cisco:CSCO|Toyota:TM|Applied Materials:AMAT|Walmart:WMT|Ford:F|GM:GM|Mastercard:MA|Visa:V|ASML:ASML|Oracle:ORCL|Home Depot:HD|Lowe's:LOW|NXP:NXPI|Under Armour:UAA|Boeing:BA|Honda:HMC|Texas Instruments:TXN|GE:GE|GE Aerospace:GE|Seagate:STX|Lam Research:LRCX|Honeywell:HON|Costco:COST|3M:MMM|Arm:ARM|Philips:PHG|Microchip:MCHP|Synopsys:SNPS|Target:TGT|STMicroelectronics:STM|UPS:UPS|Nokia:NOK|Ericsson:ERIC|Palo Alto Networks:PANW|SAP:SAP|Columbia:COLM|Supermicro:SMCI|Garmin:GRMN|HPE:HPE|Skyworks:SWKS|Western Digital:WDC|Stanley Black & Decker:SWK|Cadence:CDNS|Stellantis:STLA|BorgWarner:BWA|Fortinet:FTNT|Logitech:LOGI|IBM:IBM|Teradyne:TER|Kohl's:KSS|LKQ:LKQ|Marvell:MRVL|DuPont:DD|KLA:KLAC|Amkor:AMKR|Vishay:VSH|Qorvo:QRVO|BHP:BHP|可口可樂:KO|MPS:MPWR|Lululemon:LULU|Lockheed Martin:LMT|Corning:GLW|AT&T:T|GE Healthcare:GEHC|Eaton:ETN|Peloton:PTON|奇景光電:HIMX|Corsair:CRSR|Polaris:PII|Starbucks:SBUX|Medtronic:MDT|Johnson & Johnson:JNJ|P&G:PG|Analog Devices:ADI|ADI:ADI|onsemi:ON|Lumentum:LITE|Coherent:COHR|Arista:ANET|Ciena:CIEN|Vertiv:VRT|Oracle Cloud:ORCL|Netflix:NFLX|Pfizer:PFE|Merck:MRK|Abbott:ABT|Caterpillar:CAT|John Deere:DE|Deere:DE|Best Buy:BBY|Gap:GAP|Skechers:SKX|Crocs:CROX|Deckers:DECK|Mattel:MAT|Hasbro:HAS|Motorola:MSI|Rockwell Automation:ROK|Emerson:EMR|Amphenol:APH|TE Connectivity:TEL|Aptiv:APTV|Rivian:RIVN|Lucid:LCID|First Solar:FSLR|Enphase:ENPH|CoreWeave:CRWV|Zebra:ZBRA|Illumina:ILMN|Dow:DOW|Cargill:|Marriott:MAR|Hilton:HLT|Uber:UBER|McDonald's:MCD""".split("|")) if v}


def build(src, rows):
    """rows：[{s 代號, c 代碼, n 名稱, k 0美股/1上市/2上櫃, cap, en}]；回傳 (每檔要加的內容, 索引)"""
    C = json.loads(re.sub(r"\[\[(?:[^\[\]|]*\|)([^\[\]|]+)\]\]", r"[[\1]]", Path(src).read_text(encoding="utf-8"))); R = C["r"]   # [[檔名|顯示名]] 只留顯示名
    tw = {r["n"].replace("*", "").strip(): r["s"] for r in rows if r["k"]}; sym = {r["s"]: r for r in rows}; code = {r["c"]: r for r in rows if r["k"]}
    norm = lambda s: re.sub(r"[\s.,&'-]+|\b(inc|corp|corporation|company|co|ltd|limited|plc|holdings?|group|nv|sa|ag|se|the|incorporated|technologies|technology)\b", "", s.lower().replace(".", ""))
    en = {}
    for r in rows:
        if not r["k"] and r.get("en"): en.setdefault(norm(r["en"]), r["s"])
    memo = {}

    def canon(e):
        """名稱 → (統一後的名稱, 個股代號或 None)"""
        if e in memo: return memo[e]
        x = re.sub(r"^\d{4}[_ ]", "", re.sub(r"\s*[（(][^）)]*[）)]\s*$", "", e)).strip(); x = SAME.get(x, x); s = None
        if x.endswith("*"): x = x[:-1]; s = tw.get(x)
        elif x in tw and x != "三星": s = tw[x]
        elif x in US: s = US[x] if US[x] in sym else None
        elif x not in NOT:
            b = max((x[:i] for i in range(2, len(x)) if x[:i] in tw and x[i:] in SUF), key=len, default=None)
            if b and b != "三星": x, s = b, tw[b]
            elif re.match(r"[A-Za-z]", x) and len(x) > 2 and norm(x) in en: s = en[norm(x)]
        memo[e] = (x, s); return memo[e]
    men = defaultdict(dict); rank = {"m": 0, "b": 1, "s": 2}
    for c, r in R.items():
        if c not in code: continue
        parts = [("m", r.get("d", []))] + [(next((v for k, v in SIDE.items() if t.startswith(k)), "m"), L) for t, L in r.get("p", [])] + [("s", r.get("c", [])), ("b", r.get("s", [])), ("m", r.get("k", []))]
        for side, L in parts:
            for t in L:
                for e in WL.findall(t):
                    x, s = canon(e.strip())
                    if x in DROP or s == code[c]["s"]: continue
                    if rank[side] >= rank.get(men[x].get(c), -1): men[x][c] = side
    keep = {x for x, v in men.items() if len(v) >= 2}

    def link(t, me):
        def f(m):
            x, s = canon(m[1].strip())
            if s and s != me: return f"[[{m[1]}|{s}]]"
            return f"[[{m[1]}|{'' if x == m[1] else '#' + x}]]" if x in keep and x not in DROP and s != me else m[1]
        return re.sub(r"\[\[|\]\](?!\])", lambda m: m[0], WL.sub(f, t))
    clean = lambda t: re.sub(r"\[\[(?![^\[\]]*\]\])", "", re.sub(r"(?<!\])\]\](?!\])", lambda m: m[0], t))
    add = {}
    for c, r in R.items():
        if c not in code: continue
        me = code[c]["s"]; L = lambda A: [clean(link(t, me)) for t in A]
        add[me] = {"sc": {k: ([[a, L(b)] for a, b in v] if k == "p" else L(v)) for k, v in r.items()}}
    by = {}
    for x, v in men.items():
        s = canon(x)[1]
        if s and v: by.setdefault(s, [x, {}])[1].update({c: k for c, k in v.items() if rank[k] >= rank.get(by.get(s, [0, {}])[1].get(c), -1)}); by[s][0] = x if len(v) > len(men.get(by[s][0], {})) else by[s][0]
    top = lambda v: sorted(v, key=lambda c: -(code[c].get("cap") or 0))
    for s, (x, v) in by.items(): add.setdefault(s, {})["by"] = [x, len(v), [[c, v[c]] for c in top(v)[:12]]]
    ent = sorted(((x, canon(x)[1] or "", v) for x, v in men.items() if x in keep), key=lambda t: -len(t[2]))
    idx = {"asof": C["asof"], "themes": [[g, [n for n in L if n in men]] for g, L in C["themes"]], "e": [[x, s, " ".join(v), "".join(v.values())] for x, s, v in ent]}
    return add, idx
