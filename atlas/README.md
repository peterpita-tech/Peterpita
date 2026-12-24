# 網頁

所有頁面在同一份程式裡，由網址 `#/…` 切換。

- `index.html`、`app.css`、`app.js`：外殼、今日、個股、選股、策略與回測。
- `tools.js`、`macro.js`、`sn.js`、`chain.js`：今日頁的指標與新聞、甘乃準、CMS 試算、總經圖表、SN 走勢圖、供應鏈。用到才載入。
- `sw.js`：看過的內容先用快取顯示，再到背景檢查新資料；新聞先走網路。
- `build.py`：把 `out/`、`stock/data`、`news_out/` 與共用股價整理成 `_site/`，舊網址會產生轉址頁。
- `chain.py`、`src/chain.json`：供應鏈文字與索引。底稿為 [My-TW-Coverage](https://github.com/peterpita-tech/semi_value_chain)（MIT 授權），由 `tools/chain.py` 轉出。
- `bt.json`：八十七組規則的回測結果（2026/12/25 計算）。台股策略與營收、法人的回測含 2024 年 4 月以前下市的公司。
- `../pipeline/rev_tw.parquet`：2017 年起的台股月營收（公開資訊觀測站），之後的月份由程式自動補抓。
- `serif.woff2`：標題用明體，只含用到的字。新增大量文字後執行 `tools/font.py` 重建。

公開版不放合理價、估值位置、分析師目標價與評等、操作建議。`build.py` 會檢查輸出，發現這些欄位就停止發布。
