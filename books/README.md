# 書籍筆記庫

線上版:https://peterpita-tech.github.io/Peterpita/books/

61 本投資、決策、經營與政經書籍和一期雜誌的康乃爾式讀書筆記(左欄提問、右欄筆記、底部總結),另有 54 張跨書觀念卡、14 項書與書的分歧、8 份檢查表與關聯圖,也可以直接閱讀自己的 EPUB(檔案只存在讀者的瀏覽器)。

- `index.html` 內嵌所有筆記,由 `atlas/tools/books.py` 產生;`reader.js` 是 EPUB 閱讀器。字型用上一層的 `fonts.css`。
- `guns.html`、`geo.html`、`munger.html`、`kostolany.html`、`yen.html`、`compute.html`：六本書的 FAST 圖解筆記，同樣由 `books.py` 轉出。
- `fast.css`：六頁圖解共用的字型與配色，跟網站一致。卡片與區塊不用左側或上方的裝飾直線。
- 網頁上的編輯、採用與閱讀狀態只存在讀者自己的瀏覽器(localStorage),不會改到這個檔案。
- 筆記為重新整理的摘要與判讀,頁碼指向各書版本,無法取代原書。
- 發布由 `.github/workflows/daily.yml` 負責,推送 `books/**` 到預設分支就會更新。
