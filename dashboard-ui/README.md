# 案件資料批次轉填 UI

React + TypeScript + Vite + Shadcn UI + Lucide Icons。由 `desktop/modern_app.py` 透過 pywebview 載入建置後的 `dist/index.html`。

## 開發

在本目錄執行：

```bash
npm ci
npm run build
npm run lint
```

`src/components/ui/` 是 Shadcn 共用元件，`src/index.css` 是明暗主題 Design Tokens，`src/hooks/use-auto-advance.ts` 集中管理 1000 ms 輸入跳欄。此 UI 不使用 localStorage 保存 Excel 資料或密碼。

直接在瀏覽器開啟時僅可預覽；Excel 操作需要 pywebview 的本機橋接 API。
