# SN 標的走勢圖

線上版:https://peterpita-tech.github.io/Peterpita/sn/

選 1~4 檔標的,輸入履約價 / 下限價 / KO / 配息率等條件,自動產生 SN(FCN 等)提案用的商品條件表與各標的走勢圖,可下載 PNG。版面參考「常用SN製作走勢圖.xlsm」。

## 股價資料

- 來源:Yahoo Finance 每日收盤價(未還原),近 3 年。僅供參考,正式文件請以 Bloomberg 為準。
- 更新:網站發布流程(`zsigma-us.yml`)在台股收盤後(台灣 15:30)與美股收盤後(台灣 06:30)重抓;其他時段沿用上一版。
- 標的清單:`tickers.csv`,每行「Yahoo 代碼,中文名稱」。美股 `NVDA`、台股上市 `2330.TW`、上櫃 `6488.TWO`、日股 `7203.T`、港股 `0700.HK`。

## 新增 / 移除標的

1. **Actions → SN 新增標的 → Run workflow**,輸入 `6488 環球晶, AAPL 蘋果`(台股打數字即可,會自動判斷上市 / 上櫃;Yahoo 查無資料的代碼不會加入)。約 2~3 分鐘後網頁更新。
2. 或直接在 GitHub 編輯 `tickers.csv` 存檔,網站會自動重新發布。

## 本機執行

```
pip install -r requirements.txt
python fetch_sn.py                 # 產生 data/*.json
python -m http.server              # 開 http://localhost:8000/ (直接雙擊 index.html 會讀不到 data)
```

頁面也保留「上傳 Bloomberg Excel」備用(`SN標的股價抓取.xlsx` 或原本的 SN Excel),上傳的標的只存在該瀏覽器。
