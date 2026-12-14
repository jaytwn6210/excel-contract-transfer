# 深色儀表板與手機拍照辨識

`dashboard_app.py` 是獨立桌面入口；Excel 查詢／寫入直接沿用 `desktop/ui_bridge.py` 和 `desktop/excel_transfer.py`。設定與憑證使用 Dashboard 專屬名稱。原版程式不載入此目錄。

多列案件寫入目標 Excel 時，A–D 欄各自縱向合併，E 欄保留逐列資料；若同一案件的 Client、Product、Model 值不一致，查詢時會停止該案件寫入並提示人工檢查。
同一案件的 E 欄有超過一筆非空白資料時，寫入的每列要求列高 20.3 點；Excel 會將此值量化為 20.25 點。只有一筆 E 欄資料時沿用目標模板列高。
來源五個對應欄位的儲存格若有舊式註解或新式討論註解，會擷取文字並寫成目標 Excel 的儲存格註解。來源中多列的 A–D 欄註解會附上來源筆次後彙整於合併儲存格；E 欄註解各自保留在對應列。註解文字只在查詢／寫入期間保留於記憶體，不會另外儲存來源檔。

`mobile_capture.py` 在按下「手機掃碼辨識」時，於目前區域網路 IPv4 位址啟動暫時 HTTP 服務，建立隨機 256 位元等級的 URL Token，10 分鐘後失效。重新產生 QR Code 會立即撤銷舊 Token；取消、關閉視窗或離開桌面程式會停止服務。每次最多接收 10 張、單張 12 MB、合計 60 MB。照片和預覽只保存在記憶體，沒有暫存照片檔。

手機頁面提供拍照與相簿多選，使用瀏覽器檔案輸入而非攝影機權限 API。接受 JPG、JPEG、PNG、HEIC。照片透過同一區域網路傳送到電腦，於 `contract_ocr.py` 以隨安裝包提供的 RapidOCR／ONNX 模型離線辨識。會先校正方向、透視、輕微傾斜與明暗，定位「合約號碼／合約編號」標籤及右側 ROI，失敗時使用全圖辨識。所有候選值及手動修正都要經桌面端「確認帶入」才會加入原有多行輸入框；此步驟不會執行 Excel 查詢或寫入。

本機區域網路 HTTP 不會對照片加密；請在可信任的 Wi-Fi 使用。Windows 防火牆或網路隔離可能阻擋手機連線，介面會提示檢查。尚須以實際 iOS、Android 裝置及真實工作委託單照片進行現場驗收。

儀表板版使用獨立的 `dashboard-win` Velopack 更新頻道，在啟動時從 GitHub Release 檢查、下載並套用新版；原版維持 `win` 頻道。v1.1.5 及更早的儀表板版本尚未啟用自動更新，須手動安裝一次 v1.1.6。未來發佈時，必須一併上傳 `releases.dashboard-win.json` 和完整 `.nupkg` 更新套件。

建置前在專案 `.venv` 執行 `pip install -r dashboard/requirements-ocr.txt`，再執行 `build-dashboard.ps1`。唯一的使用者安裝檔為 `ExcelContractTransfer-QR code-win.msi`，只在專案的 `Releases/dashboard/` 下產出；圖示取自 `installer/ExcelContractTransferDashboard_QR.ico`。

每次新版成功建置並驗證後，`scripts/prune_dashboard_releases.ps1` 會自動清理本機 `Releases/dashboard/`，只保留最新版與上一版的版本資料夾。獨立執行清理腳本時預設只預演；不會刪除名稱或內容不符預期的資料夾。GitHub 上已發佈的舊版本不受本機清理影響。
