Smart Price Monitor V1.0 — 原型部署說明
1. 建立 GitHub repository（若使用免費 GitHub Pages，通常需公開；不要放私人資料）。上傳本資料夾全部檔案，包含 .github/workflows/monitor.yml。
2. Settings > Pages，選 Deploy from a branch，main / root。開啟 Pages 網址。
3. 網頁輸入關鍵字，按搜尋平台，確認商品規格，貼上商品網址，新增後匯出 watchlist.json 並覆蓋 repository 中同名檔案。
4. Actions > Price monitor > Run workflow。檢查 state.json 及網頁狀態。排程約每半小時，可能延遲；公開 repository 長期無活動可能停用排程。
5. LINE Developers 建立 Messaging API channel（先建立 LINE 官方帳號並啟用 Messaging API），取得 channel access token 及自己的 user ID，加入官方帳號好友。GitHub Settings > Secrets and variables > Actions 新增 LINE_TOKEN、LINE_USER_ID。不要把 token 放入網頁或公開檔案。免費訊息額度依 LINE 方案而定。
6. 網頁開啟時可啟用桌面通知；電腦關機時只有 LINE 可接收。桌面通知依瀏覽器權限。
限制：五平台僅共用公開商品 JSON-LD 解析器，尚未實測各站，遇到阻擋、缺少 TWD 價格或多規格會報錯，不會捏造價格。未支援自動關鍵字配對、折價券、會員價、運費及實體賣場。目標價或相較前次降幅達標即通知。清單變更需手動上傳。GitHub/LINE 尚未部署，免費服務不保證永久免費或準時。
