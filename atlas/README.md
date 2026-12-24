# Equity Atlas

把籌碼掃描、K 線型態、策略、個股分析、甘乃準、SN 標的與重大訊息整合成一個站，網址 `/Peterpita/atlas/`。

- `index.html`、`app.css`、`app.js`：畫面。所有頁面在同一份程式裡，由網址 `#/…` 切換。
- `sw.js`：看過的內容先用快取顯示，再到背景檢查新資料。
- `build.py`：在 `zsigma-us.yml` 發布前執行，把各頁輸出整理成 `data/`。檔數低於門檻時會失敗，網站維持前一版。
- `bt.json`：七十二組規則的回測結果（2026/12/24 計算）。
- `serif.woff2`：標題用明體，只含用到的字。新增大量文字後執行 `tools/font.py` 重建。

公開版不放合理價、估值位置、分析師目標價與評等、操作建議。`build.py` 會檢查輸出，發現這些欄位就停止發布。

本機測試：`python atlas/build.py --site <組好的 _site> --stock <stock/data>`，再用任一靜態伺服器開啟 `<_site>/atlas/`。
