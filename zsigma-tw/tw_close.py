"""台股官方當日收盤(證交所、櫃買中心 OpenAPI)。

Yahoo 過了台北午夜會暫時缺台股最新一個交易日的日線,早上才補回來。排程若拖到半夜才跑,
整個市場就會停在前一天;掃描用這裡的官方收盤,把缺的那一根補上。
"""
import json
import re
import sys
import time
from datetime import date

import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
      "Accept": "application/json, text/plain, */*"}
# 代碼、開、高、低、收、成交股數、漲跌
SRC = {
    ".TW": ("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL",
            ("Code", "OpeningPrice", "HighestPrice", "LowestPrice", "ClosingPrice", "TradeVolume", "Change")),
    ".TWO": ("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes",
             ("SecuritiesCompanyCode", "Open", "High", "Low", "Close", "TradingShares", "Change")),
}
COMMON = re.compile(r"[1-9]\d{3}")   # 4 碼普通股(排除 ETF / 權證 / 特別股)
_RAW = {}


def _num(v):
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        return None


def _json(url, limit=150):
    """下載並解析;櫃買的檔案有 5 MB,偶爾會慢到卡住,超過 limit 秒就放棄。"""
    t0, buf = time.time(), bytearray()
    with requests.get(url, headers=UA, timeout=40, stream=True) as r:
        r.raise_for_status()
        for part in r.iter_content(1 << 16):
            buf += part
            if time.time() - t0 > limit:
                raise TimeoutError(f"超過 {limit} 秒")
    return json.loads(buf)


def load(suffix):
    """某個市場的當日收盤原始資料;抓不到回傳空清單(掃描照常進行,只是不補)。"""
    if suffix not in _RAW:
        _RAW[suffix] = []
        for k in range(2):
            try:
                _RAW[suffix] = _json(SRC[suffix][0])
                break
            except Exception as e:  # noqa: BLE001
                print(f"  {SRC[suffix][0]} 失敗({str(e)[:120]})", file=sys.stderr, flush=True)
                time.sleep(5)
    return _RAW[suffix]


def bars():
    """{Yahoo 代碼: [日期, 開, 高, 低, 收, 量, 昨收]};當天沒有成交的不列。"""
    out = {}
    for suffix, (_, (kc, *ks)) in SRC.items():
        for x in load(suffix):
            code, d = str(x.get(kc, "")).strip(), re.fullmatch(r"(\d{3})(\d\d)(\d\d)", str(x.get("Date", "")).strip())
            o, h, l, c, v, chg = (_num(x.get(k)) for k in ks)
            if d and COMMON.fullmatch(code) and o and h and l and c and v:
                day = date(int(d[1]) + 1911, int(d[2]), int(d[3])).isoformat()   # 民國年
                out[code + suffix] = [day, o, h, l, c, v, None if chg is None else round(c - chg, 2)]
    return out
