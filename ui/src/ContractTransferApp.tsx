import { useEffect, useRef, useState } from "react"
import { ArrowRight, ChevronDown, ChevronRight, ChevronUp, Eye, EyeOff, FileSpreadsheet, FolderOpen, LoaderCircle, Moon, Search, ShieldCheck, Sun } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useTheme } from "@/components/theme-provider"
import { useAutoAdvance } from "@/hooks/use-auto-advance"
import { UpdateDialog, type UpdateStatus } from "@/components/update-dialog"

type Row = { client: string; product: string; model: string; service_item: string }
type Item = { code: string; month: string; status: "new" | "same" | "error"; detail: string; target_row: number | null; rows: Row[] }
type Plan = { can_write: boolean; duplicates: number; items: Item[] }
type Feedback = { kind: "success" | "error" | "info"; message: string }
type ExcelPicker = { folder: string; files: { name: string; path: string }[] }
type Bridge = { choose_excel_folder(kind: "source" | "target"): Promise<ExcelPicker | null>; load_settings(): Promise<{ source: string; target: string; password: string }>; save_settings(source: string, target: string, password: string): Promise<boolean>; open_target(target: string): Promise<boolean>; query(source: string, target: string, password: string, codes: string): Promise<Plan>; write(source: string, target: string, password: string, codes: string): Promise<Plan>; check_updates(): Promise<UpdateStatus>; get_update_status(): Promise<UpdateStatus>; cancel_update(): Promise<UpdateStatus> }
declare global { interface Window { pywebview?: { api: Bridge } } }
const VERSION = import.meta.env.VITE_APP_VERSION || "1.0.15"
const errorText = (value: unknown) => value instanceof Error ? value.message : String(value)
const validExcelPath = (value: string) => /\.(xlsx|xlsm|xls)$/i.test(value.trim())

function Heading({ step, title, help }: { step: string; title: string; help: string }) {
  return <div className="section-heading"><span className="step-number">{step}</span><div><h2>{title}</h2><p>{help}</p></div></div>
}

export default function ContractTransferApp() {
  const { theme, setTheme } = useTheme()
  const [source, setSource] = useState("")
  const [target, setTarget] = useState("")
  const [password, setPassword] = useState("")
  const [showPassword, setShowPassword] = useState(false)
  const [codes, setCodes] = useState("")
  const [plan, setPlan] = useState<Plan | null>(null)
  const [planKey, setPlanKey] = useState("")
  const [busy, setBusy] = useState(false)
  const [writing, setWriting] = useState(false)
  const [notice, setNotice] = useState("請選取來源與目標 Excel，輸入密碼和案件編號。")
  const [feedback, setFeedback] = useState<Feedback | null>(null)
  const [updateStatus, setUpdateStatus] = useState<UpdateStatus>({ state: "checking" })
  const [detail, setDetail] = useState<Item | null>(null)
  const [previewOpen, setPreviewOpen] = useState(false)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [excelPicker, setExcelPicker] = useState<(ExcelPicker & { kind: "source" | "target" }) | null>(null)
  const [excelFilter, setExcelFilter] = useState("")
  const [settingsReady, setSettingsReady] = useState(false)
  const [settingsExpanded, setSettingsExpanded] = useState(true)
  const settingsEditedRef = useRef(false)
  const codesRef = useRef<HTMLTextAreaElement>(null)
  const sourceRef = useRef<HTMLInputElement>(null)
  const targetRef = useRef<HTMLInputElement>(null)
  const passwordRef = useRef<HTMLInputElement>(null)
  const sourceAdvance = useAutoAdvance(source, sourceRef, targetRef, validExcelPath)
  const targetAdvance = useAutoAdvance(target, targetRef, passwordRef, validExcelPath)
  const passwordAdvance = useAutoAdvance(password, passwordRef, codesRef)
  const currentKey = JSON.stringify([source, target, password, codes])
  const currentPlan = !!plan && planKey === currentKey
  const pending = plan?.items.filter(item => item.status === "new") ?? []
  const updateState = updateStatus.state
  const updatePercent = updateStatus.percent
  const updateBusy = ["checking", "available", "downloading", "installing", "restarting"].includes(updateState)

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
    let started = false
    const restore = () => {
      const api = window.pywebview?.api
      if (started || typeof api?.load_settings !== "function") return
      started = true
      clearInterval(poller)
      clearTimeout(timeout)
      api.load_settings().then(saved => {
        if (closed) return
        if (!settingsEditedRef.current) {
          setSource(saved.source)
          setTarget(saved.target)
          setPassword(saved.password)
          if (saved.source && saved.target && saved.password) setSettingsExpanded(false)
        }
        setSettingsReady(true)
      }).catch(error => {
        if (closed) return
        setNotice(`讀取已儲存設定失敗：${errorText(error)}`)
      })
    }
    window.addEventListener("pywebviewready", restore)
    const poller = setInterval(restore, 200)
    const timeout = setTimeout(() => {
      if (!started) {
        clearInterval(poller)
        setSettingsReady(true)
      }
    }, 15000)
    restore()
    return () => { closed = true; clearInterval(poller); clearTimeout(timeout); window.removeEventListener("pywebviewready", restore) }
  }, [])

  useEffect(() => {
    if (!settingsReady || !window.pywebview?.api?.save_settings) return
    const timer = setTimeout(() => {
      window.pywebview?.api.save_settings(source, target, password).catch(error => setNotice(`儲存設定失敗：${errorText(error)}`))
    }, 600)
    return () => clearTimeout(timer)
  }, [settingsReady, source, target, password])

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
    settingsEditedRef.current = true
    if (excelPicker?.kind === "source") setSource(path)
    else if (excelPicker?.kind === "target") setTarget(path)
    setSettingsReady(true)
    setExcelPicker(null)
    setExcelFilter("")
    setNotice("已選取檔案；這一步只記錄路徑，按「查詢全部」才會讀取內容。")
    setFeedback(null)
  }
  async function search() {
    if (!window.pywebview?.api) { setNotice("目前是介面預覽，請啟動桌面程式操作 Excel。"); return }
    setBusy(true); setFeedback(null); setNotice("正在讀取 Excel，請稍候…")
    try {
      const result = await window.pywebview.api.query(source, target, password, codes)
      setPlan(result); setPlanKey(currentKey); setNotice("查詢完成。請核對每筆資料與目標位置。")
      if (result.items.length > 0 && result.items.every(item => item.status === "same")) setFeedback({ kind: "info", message: "所選案件已存在且內容相同，無需再次寫入。" })
      else if (result.items.some(item => item.status === "error")) setFeedback({ kind: "error", message: "案件有錯誤或目標內容不同，整批寫入已停用。請查看逐筆結果。" })
    } catch (error) { const message = `Excel 查詢失敗：${errorText(error)}`; setNotice(message); setFeedback({ kind: "error", message }) }
    finally { setBusy(false) }
  }
  async function writePlan() {
    setConfirmOpen(false)
    if (!currentPlan || !plan?.can_write || !window.pywebview?.api) { setNotice("請重新查詢後再寫入。"); return }
    setBusy(true); setWriting(true); setFeedback(null); setNotice("正在寫入目標 Excel，請稍候…")
    try {
      await window.pywebview.api.write(source, target, password, codes)
      setNotice("寫入指令已完成，正在重新查詢目標檔核對…")
      try {
        const verified = await window.pywebview.api.query(source, target, password, codes)
        setPlan(verified); setPlanKey(currentKey)
        const writtenCodes = new Set(pending.map(item => item.code))
        const checked = verified.items.filter(item => writtenCodes.has(item.code))
        const confirmed = checked.length === pending.length && checked.every(item => item.status === "same")
        if (confirmed) {
          try {
            await window.pywebview.api.open_target(target)
            const message = `已寫入 ${pending.length} 件案件，核對內容相同，並已開啟目標檔。`
            setNotice(message); setFeedback({ kind: "success", message })
          } catch (error) {
            const message = `已寫入 ${pending.length} 件案件並核對內容相同，但自動開啟目標檔失敗：${errorText(error)}`
            setNotice(message); setFeedback({ kind: "info", message })
          }
        } else {
          const message = "寫入指令已完成，但重新查詢未確認所有案件；請人工核對目標檔。"
          setNotice(message); setFeedback({ kind: "error", message })
        }
      } catch (error) {
        setPlan(null); setPlanKey("")
        const message = `寫入指令已完成，但重新查詢失敗：${errorText(error)}。請人工核對目標檔，勿直接重複寫入。`
        setNotice(message); setFeedback({ kind: "error", message })
      }
    } catch (error) { const message = `Excel 寫入失敗：${errorText(error)}`; setNotice(message); setFeedback({ kind: "error", message }) }
    finally { setBusy(false); setWriting(false) }
  }

  return <div className="app-shell">
    <header className="topbar"><div className="topbar-inner"><div className="brand"><div className="brand-mark"><FileSpreadsheet size={21} /></div><div><strong>案件資料批次轉填</strong><span>Contract transfer workspace</span></div></div><div className="top-actions"><span className="version">v{VERSION}</span><Button variant="outline" size="icon" className="theme-button" title={theme === "dark" ? "切換淺色模式" : "切換深色模式"} onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>{theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}</Button></div></div></header>
    <main className="workspace">
      <div className="page-intro"><span className="eyebrow">EXCEL WORKFLOW</span><h1>讓案件資料轉填更清楚</h1><p>選取檔案、查詢案件，核對五欄資料與目標列後，再一次確認寫入。</p></div>
      <div className="status-strip"><ShieldCheck size={18} /><span>{updateState === "checking" ? "正在檢查程式版本…" : updateState === "available" ? "發現新版本，準備下載…" : updateState === "downloading" ? `正在下載更新 ${updatePercent ?? 0}%` : updateState === "installing" ? "正在安裝更新…" : updateState === "restarting" ? "正在重新啟動…" : updateState === "warning" ? "更新檢查未完成" : updateState === "current" ? "已檢查：目前無更新" : updateState === "development" ? "開發模式：未檢查更新" : "介面預覽：未檢查更新"}</span><span className="status-divider" /><span className="status-text">{notice}</span>{updateState === "downloading" && <progress max={100} value={updatePercent ?? 0} aria-label="更新下載進度" />}</div>
      <Card className="workspace-card settings-card" data-collapsed={!settingsExpanded}>
        <CardHeader className="settings-card-header">
          <div><CardTitle className="card-title">目前使用設定</CardTitle><p className="card-subtitle">設定會保留供下次使用，仍可隨時修改</p></div>
          <Button type="button" variant="ghost" size="icon" className="settings-toggle" aria-label={settingsExpanded ? "收合目前使用設定" : "展開目前使用設定"} aria-expanded={settingsExpanded} aria-controls="settings-fields" onClick={() => setSettingsExpanded(value => !value)}>{settingsExpanded ? <ChevronUp size={19} /> : <ChevronDown size={19} />}</Button>
        </CardHeader>
        <CardContent id="settings-fields" className="settings-grid" hidden={!settingsExpanded}>
        <div className="field"><label htmlFor="source">來源 Excel</label><div className="input-with-action"><Input ref={sourceRef} id="source" value={source} onChange={e => { settingsEditedRef.current = true; setSource(e.target.value); setSettingsReady(true) }} {...sourceAdvance} placeholder="選擇每半年更新的來源檔案" disabled={busy || updateBusy} /><Button variant="outline" onClick={() => choose("source")} disabled={busy || updateBusy}><FolderOpen size={16} />選擇檔案</Button></div></div>
        <div className="field"><label htmlFor="target">目標 Excel</label><div className="input-with-action"><Input ref={targetRef} id="target" value={target} onChange={e => { settingsEditedRef.current = true; setTarget(e.target.value); setSettingsReady(true) }} {...targetAdvance} placeholder="選擇 Lab Project List.xlsx" disabled={busy || updateBusy} /><Button variant="outline" onClick={() => choose("target")} disabled={busy || updateBusy}><FolderOpen size={16} />選擇檔案</Button></div></div>
        <div className="field password-field"><label htmlFor="password">來源開啟密碼</label><div className="password-input-wrap"><Input ref={passwordRef} id="password" type={showPassword ? "text" : "password"} value={password} onChange={e => { settingsEditedRef.current = true; setPassword(e.target.value); setSettingsReady(true) }} {...passwordAdvance} placeholder="輸入來源檔案密碼" disabled={busy || updateBusy} autoComplete="off" /><button type="button" className="password-visibility" aria-label={showPassword ? "隱藏密碼" : "顯示密碼"} aria-pressed={showPassword} title={showPassword ? "隱藏密碼" : "顯示密碼"} onMouseDown={e => e.preventDefault()} onClick={() => setShowPassword(value => !value)} disabled={busy || updateBusy}>{showPassword ? <EyeOff size={18} strokeWidth={1.8} /> : <Eye size={18} strokeWidth={1.8} />}</button></div><span className="field-hint">密碼保存在 Windows 憑證保管區</span></div>
        </CardContent>
      </Card>
      <Card className="workspace-card"><CardContent className="section-content"><Heading step="01" title="輸入多個 Contract No" help="每行一筆；按 Enter 增加一列，也可直接貼上整欄。" /><Textarea ref={codesRef} value={codes} onChange={e => setCodes(e.target.value)} placeholder="例如：C1232612001" className="codes-input" rows={1} disabled={busy || updateBusy} onKeyDown={e => { if (e.key === "Tab" && !e.shiftKey) { e.preventDefault(); document.getElementById("search")?.focus() } }} /><div className="section-footer"><span>查詢只讀取來源，不會自動寫入。</span><Button id="search" className="primary-action" onClick={search} disabled={busy || updateBusy}>{busy ? <LoaderCircle className="spin" size={16} /> : <Search size={16} />}查詢全部<ArrowRight size={15} /></Button></div></CardContent></Card>
      <Card className="workspace-card"><CardContent className="section-content"><Heading step="02" title="預覽與確認" help="確認案件狀態、五欄資料與預計寫入位置。" /><div className="summary-line">{plan ? <><span>共 <b>{plan.items.length}</b> 件</span><span>待新增 <b>{pending.length}</b> 件 / {pending.reduce((sum, item) => sum + item.rows.length, 0)} 列</span><span>略過 <b>{plan.items.filter(item => item.status === "same").length}</b> 件</span><span>錯誤 <b>{plan.items.filter(item => item.status === "error").length}</b> 件</span>{plan.duplicates > 0 && <span>重複輸入 {plan.duplicates} 件</span>}</> : <span>尚未查詢案件</span>}</div>{feedback && <div className={`operation-feedback feedback-${feedback.kind}`} role="status">{feedback.message}</div>}<div className="section-footer right"><span>{plan && !currentPlan ? "輸入已變更，請重新查詢。" : plan && !plan.can_write && pending.length === 0 ? "目前沒有待新增案件。" : "寫入前會再次確認目標位置。"}</span><Button variant="outline" onClick={() => setPreviewOpen(true)} disabled={!plan?.items.length || busy || updateBusy}>預覽目標位置</Button><Button className="primary-action" onClick={() => setConfirmOpen(true)} disabled={!currentPlan || !plan?.can_write || busy || updateBusy}>{writing ? <><LoaderCircle className="spin" size={16} />正在寫入與核對…</> : <>確認批次寫入<ChevronRight size={16} /></>}</Button></div></CardContent></Card>
      <Card className="workspace-card results-card"><CardContent className="section-content"><Heading step="03" title="逐筆核對結果" help="點選案件可查看 Contract No、Client、Product、Model、Service item。" /><div className="table-frame"><Table><TableHeader><TableRow><TableHead>Contract No</TableHead><TableHead>來源月份</TableHead><TableHead>來源筆數</TableHead><TableHead>目標狀態</TableHead><TableHead>預計位置</TableHead><TableHead className="text-right">詳情</TableHead></TableRow></TableHeader><TableBody>{plan?.items.length ? plan.items.map((item, index) => <TableRow key={`${item.code}-${index}`} className="result-row" onClick={() => setDetail(item)}><TableCell className="code-cell">{item.code}</TableCell><TableCell>{item.month}</TableCell><TableCell>{item.rows.length || "—"}</TableCell><TableCell><Badge variant={item.status === "error" ? "destructive" : "secondary"} className={`state-badge state-${item.status}`}>{item.status === "new" ? "待新增" : item.status === "same" ? "已存在，略過" : "需人工處理"}</Badge><span className="row-detail">{item.detail}</span></TableCell><TableCell>{item.target_row ? `第 ${item.target_row} 列` : "—"}</TableCell><TableCell className="text-right"><ChevronRight size={16} /></TableCell></TableRow>) : <TableRow><TableCell colSpan={6} className="empty-table"><FileSpreadsheet size={27} /><strong>等待查詢結果</strong><span>輸入案件編號並按「查詢全部」，結果會顯示在這裡。</span></TableCell></TableRow>}</TableBody></Table></div><p className="table-note">已有相同資料會略過；若內容不同，整批寫入會停止並提示人工檢查。</p></CardContent></Card>
      <footer className="page-footer"><span>案件資料批次轉填</span><span>來源唯讀查詢 · 寫入前再次驗證</span></footer>
    </main>
    <UpdateDialog status={updateStatus} currentVersion={VERSION} />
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
    <Dialog open={previewOpen} onOpenChange={setPreviewOpen}><DialogContent className="detail-dialog"><DialogHeader><DialogTitle>目標位置預覽</DialogTitle><DialogDescription>逐筆確認狀態與預計列；點選案件查看五欄內容。</DialogDescription></DialogHeader><div className="preview-list">{plan?.items.map((item, index) => <button key={`${item.code}-${index}`} onClick={() => { setPreviewOpen(false); setDetail(item) }}><span><strong>{item.code}</strong><small>{item.detail || (item.status === "new" ? "待新增" : "—")}</small></span><span>{item.target_row ? `第 ${item.target_row} 列` : "—"} · {item.rows.length} 列 <ChevronRight size={15} /></span></button>)}</div></DialogContent></Dialog>
    <Dialog open={!!detail} onOpenChange={open => { if (!open) setDetail(null) }}><DialogContent className="detail-dialog"><DialogHeader><DialogTitle>五欄資料預覽</DialogTitle><DialogDescription>{detail?.code} · {detail?.detail || "待新增"}</DialogDescription></DialogHeader>{detail?.rows.map((row, index) => <div className="detail-grid" key={index}><strong>第 {index + 1} 列</strong><dl><dt>Contract No</dt><dd>{detail.code}</dd><dt>Client</dt><dd>{row.client}</dd><dt>Product</dt><dd>{row.product}</dd><dt>Model</dt><dd>{row.model}</dd><dt>Service item</dt><dd>{row.service_item}</dd></dl></div>)}</DialogContent></Dialog>
    <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}><AlertDialogContent><AlertDialogHeader><AlertDialogTitle>確認批次寫入</AlertDialogTitle><AlertDialogDescription>將下列案件寫入目標 Excel。請確認目標檔沒有其他人正在編輯。</AlertDialogDescription></AlertDialogHeader><div className="confirm-list">{pending.map(item => <div key={item.code}><span>{item.code}</span><span>第 {item.target_row} 列 · {item.rows.length} 列</span></div>)}</div><AlertDialogFooter><AlertDialogCancel>取消</AlertDialogCancel><AlertDialogAction onClick={writePlan}>確認寫入</AlertDialogAction></AlertDialogFooter></AlertDialogContent></AlertDialog>
  </div>
}
