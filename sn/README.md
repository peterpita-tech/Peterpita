# SN 標的走勢圖

線上版:https://peterpita-tech.github.io/Peterpita/sn/

選 1~4 檔標的,輸入履約價 / 下限價 / KO / 配息率等條件,自動產生 SN(FCN 等)提案用的商品條件表與各標的走勢圖,可下載 PNG。版面參考「常用SN製作走勢圖.xlsm」。

## 股價資料

- 來源:Yahoo Finance 每日收盤價(未還原),近 3 年。僅供參考,正式文件請以 Bloomberg 為準。
- 更新:網站發布流程(`zsigma-us.yml`)在台股收盤後(台灣 15:30)與美股收盤後(台灣 06:30)重抓;其他時段沿用上一版。
- 內建標的:全部台股(上市、上櫃股票與 ETF,名稱取自證交所 / 櫃買中心 OpenAPI)+ 美股 S&P 500、Nasdaq 100 與市值 100 億美元以上的股票(含台積電等 ADR;清單取自 Wikipedia 與 Nasdaq 官方 API),網頁上直接打代碼或中文名稱即可,不用另外新增。這次沒抓到的標的沿用網站上一版。
- 常用標的清單:`tickers.csv`,每行「Yahoo 代碼,中文名稱」(會優先使用這裡的中文名稱,抓不到時會逐檔補抓)。美股 `NVDA`、台股上市 `2330.TW`、上櫃 `6488.TWO`、日股 `7203.T`、港股 `0700.HK`。

## 新增 / 移除標的

內建清單以外的標的(例如日股、港股、其他美股)才需要新增:

1. **在網頁的標的欄位直接打代碼**(美股 `NVDA`、台股 `2603`,也可打 `2603 長榮` 連名稱一起)。清單裡沒有的代碼會出現「＋ 新增並抓股價」,按下後網頁會觸發 `sn.yml`,約 2~4 分鐘自動帶入。
   第一次使用要在頁面「⚙ 新增標的設定」貼一組 GitHub fine-grained 權杖(只限本 repo、權限只開 **Actions: Read and write**),權杖只存在該瀏覽器的 localStorage,只送往 api.github.com。
2. 或 **Actions → SN 新增標的 → Run workflow**,輸入 `6488 環球晶, AAPL 蘋果`(台股打數字即可,會自動判斷上市 / 上櫃;Yahoo 查無資料的代碼不會加入,流程會顯示失敗)。
3. 或直接在 GitHub 編輯 `tickers.csv` 存檔,網站會自動重新發布。

## 本機執行

```
pip install -r requirements.txt
python fetch_sn.py                 # 只抓 tickers.csv,產生 data/*.json
python fetch_sn.py --universe      # 加上全部台股 + S&P 500 + Nasdaq 100(約 2,700 檔,幾分鐘)
python -m http.server              # 開 http://localhost:8000/ (直接雙擊 index.html 會讀不到 data)
```

頁面也保留「上傳 Bloomberg Excel」備用(`SN標的股價抓取.xlsx` 或原本的 SN Excel),上傳的標的只存在該瀏覽器。
