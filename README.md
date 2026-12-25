# Equity Atlas

台股與美股的資料與回測網站：https://peterpita-tech.github.io/Peterpita/

放資料、歷史回測與市場法（同業倍數換算每股價格），不放目標價、評等與操作建議。內容不構成投資建議。

## 怎麼更新

| 流程 | 時間 | 做什麼 |
|---|---|---|
| `daily.yml` 每日盤後 | 台股收盤後 15:05 起、美股收盤後 | 股價抓一次，算籌碼、K 線型態、策略、甘乃準，組站發布 |
| `fund.yml` 基本面 | 每個交易日一次 | 財報、估值倍數、市場預估、月營收、個股新聞 |
| `hourly.yml` 每小時 | 每小時 05 分 | 新聞、總經指標、重大訊息；同時檢查盤後資料，準時觸發 `daily.yml` |

GitHub 的排程常晚好幾個小時，所以 `hourly.yml` 每一輪結束後會等到下一個整點，自己觸發下一輪。鏈斷掉時，每 3 小時的備援排程會接上。

保護措施：檔數不足、日期比網站上的舊、或出現不該公開的欄位，就不發布，網站維持前一版。任何一步失敗，那一步沿用上一次的結果。

## 檔案

- `pipeline/`：抓資料與計算。`px.py` 是共用股價，其他程式都從這裡拿；台股最後一天以證交所、櫃買公布的收盤價為準。
- `atlas/`：網頁與組站程式 `build.py`。說明見 `atlas/README.md`。
- `books/`、`portfolio/`、`broker/`：書籍筆記、報告作品集、券商觀點對照（整頁加密）。
- `finlab-broker/`：分點資料的手動示範，和網站無關。

## 本機執行

```bash
pip install -r pipeline/requirements.txt
python pipeline/px.py tw && python pipeline/chips.py tw && python pipeline/patterns.py && python pipeline/gann.py
python atlas/build.py --dst _site
```
