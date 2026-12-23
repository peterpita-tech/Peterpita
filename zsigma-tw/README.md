# 籌碼結構掃描 · 全台股

線上版(盤中(09:00~13:30)每 30 分鐘、收盤後 15:30 自動更新):https://peterpita-tech.github.io/Peterpita/tw/

- 介面沿用原版;代號清單來自 TWSE / TPEx OpenAPI,日線來自 Yahoo Finance(`.TW` / `.TWO`)
- Yahoo 過了台北午夜會暫時缺最新一個交易日,清晨才補回;`tw_close.py` 用 TWSE / TPEx 當日收盤補上那一天。頁面日期以多數股票的日期為準
- 指標計算和美股版共用 `../zsigma-us/fetch_zsigma_us.py`(強勢分數公式見美股版 README)
- 原文三檔標的(加捷 4109 / 佶優 5452 / 鈦昇 8027)的真實 Buy_Gini 寫在 `fetch_zsigma_tw.py` 的 `ARTICLES`

本機執行:

```bash
pip install -r ../zsigma-us/requirements.txt
python fetch_zsigma_tw.py
```
