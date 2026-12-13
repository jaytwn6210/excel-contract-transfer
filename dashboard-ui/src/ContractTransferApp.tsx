import { useCallback, useEffect, useRef, useState } from "react"
import { ArrowRight, ChevronDown, ChevronRight, ChevronUp, Eye, EyeOff, FileSpreadsheet, FolderOpen, LayoutDashboard, LoaderCircle, QrCode, Search } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useAutoAdvance } from "@/hooks/use-auto-advance"
import { UpdateDialog, type UpdateStatus } from "@/components/update-dialog"
import { TransferProgressDialog, type TransferProgress } from "@/components/transfer-progress-dialog"
import { MobileCaptureDialog, type CaptureBridge } from "@/components/mobile-capture-dialog"

type Row = { client: string; product: string; model: string; service_item: string }
type Item = { code: string; month: string; status: "new" | "same" | "error"; detail: string; target_row: number | null; rows: Row[] }
type Plan = { can_write: boolean; duplicates: number; items: Item[] }
type Feedback = { kind: "success" | "error" | "info"; message: string }
type ExcelPicker = { folder: string; files: { name: string; path: string }[] }
type Bridge = CaptureBridge & { choose_excel_folder(kind: "source" | "target"): Promise<ExcelPicker | null>; load_settings(): Promise<{ source: string; target: string; password: string }>; save_settings(source: string, target: string, password: string, updatePassword: boolean): Promise<boolean>; open_target(target: string): Promise<boolean>; query(source: string, target: string, password: string, codes: string): Promise<Plan>; write(source: string, target: string, password: string, codes: string): Promise<Plan>; check_updates(): Promise<UpdateStatus>; get_update_status(): Promise<UpdateStatus>; cancel_update(): Promise<UpdateStatus> }
declare global { interface Window { pywebview?: { api: Bridge } } }
const VERSION = import.meta.env.VITE_APP_VERSION || "0.1.0"
const errorText = (value: unknown) => value instanceof Error ? value.message : String(value)
const validExcelPath = (value: string) => /\.(xlsx|xlsm|xls)$/i.test(value.trim())

function Heading({ step, title, help }: { step: string; title: string; help: string }) {
  return <div className="section-heading"><span className="step-number">{step}</span><div><h2>{title}</h2><p>{help}</p></div></div>
}

export default function ContractTransferApp() {
  const [source, setSource] = useState("")
  const [target, setTarget] = useState("")
  const [password, setPassword] = useState("")
  const [showPassword, setShowPassword] = useState(false)
  const [codes, setCodes] = useState("")
  const [captureOpen, setCaptureOpen] = useState(false)
  const [plan, setPlan] = useState<Plan | null>(null)
  const [writtenCodes, setWrittenCodes] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState("請選取來源與目標 Excel，輸入密碼和案件編號。")
  const [feedback, setFeedback] = useState<Feedback | null>(null)
  const [progress, setProgress] = useState<TransferProgress | null>(null)
  const closeProgress = useCallback(() => setProgress(null), [])
  const [updateStatus, setUpdateStatus] = useState<UpdateStatus>({ state: "checking" })
  const [detail, setDetail] = useState<Item | null>(null)
  const [excelPicker, setExcelPicker] = useState<(ExcelPicker & { kind: "source" | "target" }) | null>(null)
  const [excelFilter, setExcelFilter] = useState("")
  const [settingsReady, setSettingsReady] = useState(false)
  const [settingsDirty, setSettingsDirty] = useState(false)
  const [settingsExpanded, setSettingsExpanded] = useState(true)
  const settingsEditedRef = useRef({ source: false, target: false, password: false })
  const codesRef = useRef<HTMLTextAreaElement>(null)
  const sourceRef = useRef<HTMLInputElement>(null)
  const targetRef = useRef<HTMLInputElement>(null)
  const passwordRef = useRef<HTMLInputElement>(null)
  const sourceAdvance = useAutoAdvance(source, sourceRef, targetRef, validExcelPath)
  const targetAdvance = useAutoAdvance(target, targetRef, passwordRef, validExcelPath)
  const passwordAdvance = useAutoAdvance(password, passwordRef, codesRef)
  const updateState = updateStatus.state
  const updateBusy = ["checking", "available", "downloading", "installing", "restarting"].includes(updateState)
  const persistSettings = useCallback((nextSource: string, nextTarget: string, nextPassword: string) => {
    if (!settingsReady || !Object.values(settingsEditedRef.current).some(Boolean)) return
    window.pywebview?.api?.save_settings(nextSource, nextTarget, nextPassword, settingsEditedRef.current.password)
      .catch(error => setNotice(`設定未完整儲存：${errorText(error)}`))
  }, [settingsReady])

  useEffect(() => {
    let poller: ReturnType<typeof setInterval> | undefined
    let checkTimer: ReturnType<typeof setTimeout> | undefined
    let finished = false
    let started = false
    let lastActivity = Date.now()
    let lastKey = ""
    const stopWaiting = () => {
      if (finished) return
      finished = true
      clearInterval(poller)
      clearTimeout(checkTimer)
      setUpdateStatus({ state: "warning" })
      setNotice("更新伺服器暫時沒有回應；目前版本可繼續使用。")
      window.pywebview?.api?.cancel_update?.().catch(() => undefined)
    }
    const showStatus = (result: UpdateStatus) => {
      if (finished) return
      const key = `${result.state}:${result.percent ?? ""}`
      if (key !== lastKey) { lastKey = key; lastActivity = Date.now() }
      setUpdateStatus(result)
      if (result.message) setNotice(result.message)
      if (result.state !== "checking") clearTimeout(checkTimer)
      if (["current", "development", "warning", "restarting"].includes(result.state)) {
        finished = true
        clearInterval(poller)
        clearTimeout(checkTimer)
      }
    }
    const fallback = setTimeout(() => { if (!window.pywebview) setUpdateStatus({ state: "preview" }) }, 1200)
    const ready = () => {
      if (started) return
      if (typeof window.pywebview?.api?.check_updates !== "function") return
      started = true
      clearTimeout(fallback)
      clearTimeout(bridgeTimer)
      clearInterval(bridgePoller)
      poller = setInterval(() => {
        window.pywebview?.api?.get_update_status?.().then(showStatus).catch(() => undefined)
        if (lastKey.startsWith("downloading:") && Date.now() - lastActivity > 120000) stopWaiting()
      }, 400)
      checkTimer = setTimeout(stopWaiting, 15000)
      window.pywebview.api.check_updates().then(showStatus).catch(error => { if (!finished) { finished = true; clearInterval(poller); clearTimeout(checkTimer); setUpdateStatus({ state: "warning" }); setNotice(`更新檢查未完成：${errorText(error)}`) } })
    }
    window.addEventListener("pywebviewready", ready)
    const bridgePoller = setInterval(ready, 200)
    const bridgeTimer = setTimeout(() => {
      if (!started && window.pywebview) {
        clearInterval(bridgePoller)
        setUpdateStatus({ state: "warning" })
        setNotice("桌面程式介面未完成連線；請重新開啟程式。")
      }
    }, 15000)
    ready()
    return () => { finished = true; clearTimeout(fallback); clearTimeout(checkTimer); clearTimeout(bridgeTimer); clearInterval(poller); clearInterval(bridgePoller); window.removeEventListener("pywebviewready", ready) }
  }, [])

  useEffect(() => {
    let closed = false
    let loading = false
    let finished = false
    let failures = 0
    const restore = () => {
      const api = window.pywebview?.api
      if (finished || loading || typeof api?.load_settings !== "function") return
      loading = true
      api.load_settings().then(saved => {
        if (closed) return
        finished = true
        clearInterval(poller)
        clearTimeout(timeout)
        const edited = settingsEditedRef.current
        if (!edited.source) setSource(saved.source)
        if (!edited.target) setTarget(saved.target)
        if (!edited.password) setPassword(saved.password)
        if (saved.source && saved.target && saved.password && !edited.source && !edited.target && !edited.password) setSettingsExpanded(false)
        if (saved.source && saved.target && !saved.password && !edited.password) setNotice("已還原來源與目標檔案；來源密碼未能還原，請重新輸入。")
        setSettingsReady(true)
      }).catch(error => {
        if (closed) return
        loading = false
        failures += 1
        setNotice(`讀取已儲存設定失敗：${errorText(error)}`)
        if (failures >= 3) { finished = true; clearInterval(poller); clearTimeout(timeout); setSettingsReady(true) }
      })
    }
    window.addEventListener("pywebviewready", restore)
    const poller = setInterval(restore, 500)
    const timeout = setTimeout(() => {
      if (!finished) setNotice("仍在等待桌面程式載入已儲存設定；設定不會被空白內容覆寫。")
    }, 15000)
    restore()
    return () => { closed = true; clearInterval(poller); clearTimeout(timeout); window.removeEventListener("pywebviewready", restore) }
  }, [])

  useEffect(() => {
    if (!settingsReady || !settingsDirty || !window.pywebview?.api?.save_settings) return
    const timer = setTimeout(() => {
      persistSettings(source, target, password)
    }, 600)
    return () => clearTimeout(timer)
  }, [settingsReady, settingsDirty, source, target, password, persistSettings])

  useEffect(() => {
    if (codesRef.current) {
      codesRef.current.style.height = "auto"
      codesRef.current.style.height = `${Math.max(46, codesRef.current.scrollHeight)}px`
    }
  }, [codes])

  async function choose(kind: "source" | "target") {
    try {
      const result = await window.pywebview?.api.choose_excel_folder(kind)
      if (result) { setExcelPicker({ ...result, kind }); setExcelFilter("") }
    } catch (error) { setNotice(`選擇資料夾失敗：${errorText(error)}`) }
  }
  function selectExcel(path: string) {
    if (excelPicker?.kind === "source") { settingsEditedRef.current.source = true; setSource(path); persistSettings(path, target, password) }
    else if (excelPicker?.kind === "target") { settingsEditedRef.current.target = true; setTarget(path); persistSettings(source, path, password) }
    setSettingsDirty(true)
    setExcelPicker(null)
    setExcelFilter("")
    setNotice("已選取檔案；按「查詢並寫入」才會讀取與處理案件。")
    setFeedback(null)
  }
  async function transfer() {
    const api = window.pywebview?.api
    if (!api) {
      const message = "目前是介面預覽，請啟動桌面程式操作 Excel。"
      setNotice(message); setProgress({ phase: "error", completed: 0, message }); return
    }
    setBusy(true); setFeedback(null); setPlan(null); setWrittenCodes([]); setNotice("正在查詢來源與目標 Excel，請稍候…")
    setProgress({ phase: "querying", completed: 0, message: "正在讀取來源案件與目標位置，請稍候。" })
    let completed = 0
    let pendingCount: number | undefined
    let skippedCount: number | undefined
    try {
      const snapshot = { source, target, password, codes }
      const result = await api.query(snapshot.source, snapshot.target, snapshot.password, snapshot.codes)
      setPlan(result)
      const pending = result.items.filter(item => item.status === "new")
      completed = 1
      pendingCount = pending.length
      skippedCount = result.items.filter(item => item.status === "same").length
      if (!result.can_write || pending.length === 0) {
        const hasError = result.items.some(item => item.status === "error")
        const message = hasError ? "案件有錯誤或目標內容不同，整批未寫入。請查看逐筆結果。" : "所選案件已存在且內容相同，無需再次寫入。"
        setNotice(message); setFeedback({ kind: hasError ? "error" : "info", message })
        setProgress({ phase: hasError ? "error" : "skipped", completed, message, pending: pendingCount, skipped: skippedCount })
        return
      }
      setNotice("查詢完成，正在寫入目標 Excel…")
      setProgress({ phase: "writing", completed, message: `找到 ${pending.length} 件待新增案件，正在寫入目標檔。`, pending: pendingCount, skipped: skippedCount })
      await api.write(snapshot.source, snapshot.target, snapshot.password, snapshot.codes)
      completed = 2
      setNotice("寫入指令已完成，正在重新查詢目標檔核對…")
      setProgress({ phase: "verifying", completed, message: "寫入指令已完成，正在重新查詢目標檔核對。", pending: pendingCount, skipped: skippedCount })
      try {
        const verified = await api.query(snapshot.source, snapshot.target, snapshot.password, snapshot.codes)
        setPlan(verified)
        const writtenCodes = new Set(pending.map(item => item.code))
        const checked = verified.items.filter(item => writtenCodes.has(item.code))
        const confirmed = checked.length === pending.length && checked.every(item => item.status === "same")
        if (!confirmed) {
          const message = "寫入指令已完成，但重新查詢未確認所有案件；請人工核對目標檔。"
          setNotice(message); setFeedback({ kind: "error", message }); setProgress({ phase: "error", completed, message, pending: pendingCount, skipped: skippedCount }); return
        }
        completed = 3
        setWrittenCodes(pending.map(item => item.code))
        setProgress({ phase: "opening", completed, message: "已核對新增資料，正在開啟目標檔。", pending: pendingCount, skipped: skippedCount })
        try {
          await api.open_target(snapshot.target)
          const message = `已寫入 ${pending.length} 件案件，核對內容相同，並已開啟目標檔。`
          setNotice(message); setFeedback({ kind: "success", message }); setProgress({ phase: "complete", completed: 4, message, pending: pendingCount, skipped: skippedCount })
        } catch (error) {
          const message = `已寫入 ${pending.length} 件案件並核對內容相同，但自動開啟目標檔失敗：${errorText(error)}`
          setNotice(message); setFeedback({ kind: "info", message }); setProgress({ phase: "partial", completed, message, pending: pendingCount, skipped: skippedCount })
        }
      } catch (error) {
        const message = `寫入指令已完成，但重新查詢失敗：${errorText(error)}。請人工核對目標檔，勿直接重複寫入。`
        setNotice(message); setFeedback({ kind: "error", message }); setProgress({ phase: "error", completed, message, pending: pendingCount, skipped: skippedCount })
      }
    } catch (error) {
      const message = completed > 0
        ? `Excel 寫入未確認完成：${errorText(error)}。請先人工核對目標檔，勿直接重複寫入。`
        : `Excel 查詢失敗：${errorText(error)}`
      setNotice(message); setFeedback({ kind: "error", message }); setProgress({ phase: "error", completed, message, pending: pendingCount, skipped: skippedCount })
    } finally { setBusy(false) }
  }

  return <div className="app-shell dashboard-shell">
    <div className="dashboard-main-column">
    <header className="topbar"><div className="topbar-inner"><div className="brand"><div className="brand-mark"><LayoutDashboard size={21} /></div><div><strong>案件處理儀表板</strong><span>Contract transfer dashboard</span></div></div><div className="top-actions"><span className="dashboard-edition">DASHBOARD EDITION</span><span className="version">v{VERSION}</span></div></div></header>
    <main className="workspace" id="dashboard-overview">
      <section className="dashboard-hero"><div><span className="dashboard-kicker">EXCEL OPERATIONS / DASHBOARD</span><h1>案件處理總覽</h1></div><span className="dashboard-hero-state"><span className="dashboard-live-dot" />{busy ? "正在處理" : "準備就緒"}</span></section>
      <div className="dashboard-work-grid">
      <Card className="workspace-card settings-card" id="dashboard-settings" data-collapsed={!settingsExpanded}>
        <CardHeader className="settings-card-header">
          <div><CardTitle className="card-title">目前使用設定</CardTitle><p className="card-subtitle">設定會保留供下次使用，仍可隨時修改</p></div>
          <Button type="button" variant="ghost" size="icon" className="settings-toggle" aria-label={settingsExpanded ? "收合目前使用設定" : "展開目前使用設定"} aria-expanded={settingsExpanded} aria-controls="settings-fields" onClick={() => setSettingsExpanded(value => !value)}>{settingsExpanded ? <ChevronUp size={19} /> : <ChevronDown size={19} />}</Button>
        </CardHeader>
        <CardContent id="settings-fields" className="settings-grid" hidden={!settingsExpanded}>
        <div className="field"><label htmlFor="source">來源 Excel</label><div className="input-with-action"><Input ref={sourceRef} id="source" value={source} onChange={e => { settingsEditedRef.current.source = true; setSource(e.target.value); setSettingsDirty(true) }} {...sourceAdvance} onBlur={() => { sourceAdvance.onBlur(); persistSettings(source, target, password) }} placeholder="選擇每半年更新的來源檔案" disabled={busy || updateBusy} /><Button variant="outline" onClick={() => choose("source")} disabled={busy || updateBusy}><FolderOpen size={16} />選擇檔案</Button></div></div>
        <div className="field"><label htmlFor="target">目標 Excel</label><div className="input-with-action"><Input ref={targetRef} id="target" value={target} onChange={e => { settingsEditedRef.current.target = true; setTarget(e.target.value); setSettingsDirty(true) }} {...targetAdvance} onBlur={() => { targetAdvance.onBlur(); persistSettings(source, target, password) }} placeholder="選擇 Lab Project List.xlsx" disabled={busy || updateBusy} /><Button variant="outline" onClick={() => choose("target")} disabled={busy || updateBusy}><FolderOpen size={16} />選擇檔案</Button></div></div>
        <div className="field password-field"><label htmlFor="password">來源開啟密碼</label><div className="password-input-wrap"><Input ref={passwordRef} id="password" type={showPassword ? "text" : "password"} value={password} onChange={e => { settingsEditedRef.current.password = true; setPassword(e.target.value); setSettingsDirty(true) }} {...passwordAdvance} onBlur={() => { passwordAdvance.onBlur(); persistSettings(source, target, password) }} placeholder="輸入來源檔案密碼" disabled={busy || updateBusy} autoComplete="off" /><button type="button" className="password-visibility" aria-label={showPassword ? "隱藏密碼" : "顯示密碼"} aria-pressed={showPassword} title={showPassword ? "隱藏密碼" : "顯示密碼"} onMouseDown={e => e.preventDefault()} onClick={() => setShowPassword(value => !value)} disabled={busy || updateBusy}>{showPassword ? <EyeOff size={18} strokeWidth={1.8} /> : <Eye size={18} strokeWidth={1.8} />}</button></div><span className="field-hint">密碼存於 Windows 憑證保管區；不可用時改用 Windows 加密備援</span></div>
        </CardContent>
      </Card>
      <Card className="workspace-card dashboard-input-card" id="dashboard-input"><CardContent className="section-content"><Heading step="01" title="輸入多個 Contract No" help="每行一筆；按 Enter 增加一列，也可直接貼上整欄。" /><div className="capture-entry"><Textarea ref={codesRef} value={codes} onChange={e => setCodes(e.target.value)} placeholder="例如：C1232612001" className="codes-input" data-empty={!codes.trim()} rows={1} disabled={busy || updateBusy} onKeyDown={e => { if (e.key === "Tab" && !e.shiftKey) { e.preventDefault(); document.getElementById("capture-open")?.focus() } }} /><Button id="capture-open" type="button" variant="outline" onClick={() => setCaptureOpen(true)} disabled={busy || updateBusy}><QrCode size={17} />手機掃碼辨識</Button></div><div className="section-footer"><span>按下後會查詢並寫入可新增案件；相同案件會略過。</span><Button id="search" className="primary-action" onClick={transfer} disabled={busy || updateBusy}>{busy ? <LoaderCircle className="spin" size={16} /> : <Search size={16} />}{busy ? "處理中…" : "查詢並寫入"}<ArrowRight size={15} /></Button></div><p className="operation-notice" role="status">{notice}</p>{feedback && <div className={`operation-feedback feedback-${feedback.kind}`} role="alert">{feedback.message}</div>}</CardContent></Card>
      </div>
      <Card className="workspace-card results-card" id="dashboard-results"><CardContent className="section-content"><Heading step="02" title="逐筆處理結果" help="點選案件可查看 Contract No、Client、Product、Model、Service item。" /><div className="table-frame"><Table><TableHeader><TableRow><TableHead>Contract No</TableHead><TableHead>來源月份</TableHead><TableHead>來源筆數</TableHead><TableHead>目標狀態</TableHead><TableHead>預計位置</TableHead><TableHead className="text-right">詳情</TableHead></TableRow></TableHeader><TableBody>{plan?.items.length ? plan.items.map((item, index) => <TableRow key={`${item.code}-${index}`} className="result-row" onClick={() => setDetail(item)}><TableCell className="code-cell">{item.code}</TableCell><TableCell>{item.month}</TableCell><TableCell>{item.rows.length || "—"}</TableCell><TableCell><Badge variant={item.status === "error" ? "destructive" : "secondary"} className={`state-badge state-${item.status}`}>{item.status === "new" ? "待新增" : item.status === "same" ? writtenCodes.includes(item.code) ? "已寫入" : "已存在，略過" : "需人工處理"}</Badge><span className="row-detail">{item.detail}</span></TableCell><TableCell>{item.target_row ? `第 ${item.target_row} 列` : "—"}</TableCell><TableCell className="text-right"><ChevronRight size={16} /></TableCell></TableRow>) : <TableRow><TableCell colSpan={6} className="empty-table"><FileSpreadsheet size={27} /><strong>等待處理結果</strong><span>輸入案件編號並按「查詢並寫入」，結果會顯示在這裡。</span></TableCell></TableRow>}</TableBody></Table></div><p className="table-note">已有相同資料會略過；若內容不同，整批寫入會停止並提示人工檢查。</p></CardContent></Card>
      <footer className="page-footer"><span>案件資料批次轉填 Dashboard</span><span>來源唯讀查詢 · 寫入前再次驗證</span></footer>
    </main>
    </div>
    <UpdateDialog status={updateStatus} currentVersion={VERSION} />
    <MobileCaptureDialog key={captureOpen ? "capture-open" : "capture-closed"} open={captureOpen} api={window.pywebview?.api} onClose={() => setCaptureOpen(false)} onConfirm={recognized => { setCodes(current => [current.trimEnd(), ...recognized].filter(Boolean).join("\n")); setNotice(`已帶入 ${recognized.length} 組合約號碼，請核對後再執行查詢。`); setFeedback(null) }} />
    <TransferProgressDialog progress={progress} onClose={closeProgress} />
    <Dialog open={!!excelPicker} onOpenChange={open => { if (!open) { setExcelPicker(null); setExcelFilter("") } }}>
      <DialogContent className="detail-dialog">
        <DialogHeader>
          <DialogTitle>選擇{excelPicker?.kind === "target" ? "目標" : "來源"} Excel</DialogTitle>
          <DialogDescription>選擇資料夾中的檔名後只記錄路徑，不會開啟 Excel。</DialogDescription>
        </DialogHeader>
        <p className="excel-folder-path">{excelPicker?.folder}</p>
        <Input value={excelFilter} onChange={e => setExcelFilter(e.target.value)} placeholder="搜尋檔名" aria-label="搜尋 Excel 檔名" />
        <div className="excel-file-list">
          {excelPicker?.files.filter(file => file.name.toLocaleLowerCase().includes(excelFilter.toLocaleLowerCase())).map(file =>
            <button type="button" key={file.path} onClick={() => selectExcel(file.path)}><FileSpreadsheet size={17} /><span>{file.name}</span><ChevronRight size={16} /></button>)}
          {excelPicker?.files.length === 0 && <p>此資料夾沒有 Excel 檔案，請關閉後選擇其他資料夾。</p>}
          {!!excelPicker?.files.length && !excelPicker.files.some(file => file.name.toLocaleLowerCase().includes(excelFilter.toLocaleLowerCase())) && <p>沒有符合的檔名。</p>}
        </div>
      </DialogContent>
    </Dialog>
    <Dialog open={!!detail} onOpenChange={open => { if (!open) setDetail(null) }}><DialogContent className="detail-dialog"><DialogHeader><DialogTitle>五欄資料預覽</DialogTitle><DialogDescription>{detail?.code} · {detail?.detail || "待新增"}</DialogDescription></DialogHeader>{detail?.rows.map((row, index) => <div className="detail-grid" key={index}><strong>第 {index + 1} 列</strong><dl><dt>Contract No</dt><dd>{detail.code}</dd><dt>Client</dt><dd>{row.client}</dd><dt>Product</dt><dd>{row.product}</dd><dt>Model</dt><dd>{row.model}</dd><dt>Service item</dt><dd>{row.service_item}</dd></dl></div>)}</DialogContent></Dialog>
  </div>
}
