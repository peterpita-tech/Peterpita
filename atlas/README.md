# 網頁

所有頁面在同一份程式裡，由網址 `#/…` 切換。

- `index.html`、`app.css`、`app.js`：外殼、首頁、今日、個股、選股、策略與回測。首頁是 `#/`，每天的行情在 `#/today`。
- `parts.js`：首頁的拆解動畫與「拆解」頁。四個產品的零件、作用與對應的台股公司都寫在這個檔案最前面的表裡。
- `parts3d.js`：3D 引擎與模型，由 `src/3d/` 打包而成（Three.js，MIT 授權）。改模型後在該資料夾執行 `npm i && npm run build`。
- `tools.js`、`macro.js`、`sn.js`、`chain.js`：今日頁的指標與新聞、甘乃準、CMS 試算、總經圖表、SN 走勢圖、供應鏈。用到才載入。
- `sw.js`：看過的內容先用快取顯示，再到背景檢查新資料；新聞先走網路。
- `build.py`：把 `out/`、`stock/data`、`news_out/` 與共用股價整理成 `_site/`，舊網址會產生轉址頁。
- `chain.py`、`src/chain.json`：供應鏈文字與索引。底稿為 [My-TW-Coverage](https://github.com/peterpita-tech/semi_value_chain)（MIT 授權），由 `tools/chain.py` 轉出。
- `bt.json`：八十七組規則的回測結果（2026/12/25 計算）。台股策略與營收、法人的回測含 2024 年 4 月以前下市的公司。
- `../pipeline/rev_tw.parquet`：2017 年起的台股月營收（公開資訊觀測站），之後的月份由程式自動補抓。
- `fonts.css`、`serif-*.woff2`：Noto Serif TC，分成五包，常用的先下載，其餘畫面出現才下載。新增大量文字後執行 `tools/font.py` 重建。
- `tools/books.py`：把私人書籍筆記庫轉成網站上的 `books/`，會拿掉雲端硬碟連結。

拆解頁的公司對應取自供應鏈資料，由 AI 整理公開資訊而成，網頁上已註明引用前要查公司公告。模型為示意，不代表任何品牌的產品。

公開版不放合理價、估值位置、分析師目標價與評等、操作建議。`build.py` 會檢查輸出，發現這些欄位就停止發布。
