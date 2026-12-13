import { useEffect, useState } from "react"
import { Camera, LoaderCircle, RefreshCw, Smartphone, WifiOff } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"

export type CaptureResult = { index: number; name: string; status: string; message: string; candidates: { code: string; score: number; corrected: boolean }[]; selected_code: string; original_preview: string | null; roi_preview: string | null }
export type CaptureStatus = { state: string; url: string; qr_data_url?: string; expires_in: number; received: number; processed: number; max_photos: number; results: CaptureResult[] }
export type CaptureBridge = { start_capture(): Promise<CaptureStatus>; get_capture_status(): Promise<CaptureStatus>; refresh_capture(): Promise<CaptureStatus>; reset_capture_photos(): Promise<CaptureStatus>; cancel_capture(): Promise<CaptureStatus> }

const CODE_RE = /^C[0-9]{5}(0[1-9]|1[0-2])(?!000)[0-9]{3}$/
const stateText: Record<string, string> = { waiting_connection: "等待手機連線", waiting_upload: "等待照片上傳", uploading: "照片傳輸中", ocr: "OCR 辨識中", validating: "合約號碼驗證中", complete: "辨識完成", needs_review: "請確認辨識結果", failed: "辨識失敗，請重新拍攝或手動修正", expired: "QR Code 已逾期", closed: "已關閉" }

export function MobileCaptureDialog({ open, api, onClose, onConfirm }: { open: boolean; api?: CaptureBridge; onClose: () => void; onConfirm: (codes: string[]) => void }) {
  const [status, setStatus] = useState<CaptureStatus | null>(null)
  const [qr, setQr] = useState("")
  const [edited, setEdited] = useState<Record<number, string>>({})
  const [error, setError] = useState("")

  useEffect(() => {
    if (!open) return
    let active = true
    if (!api) return
    api.start_capture().then(result => {
      if (!active) { api.cancel_capture().catch(() => undefined); return }
      setStatus(result); setQr(result.qr_data_url || "")
    }).catch(reason => { if (active) setError(`無法啟動照片接收服務：${String(reason)}。請確認區域網路與 Windows 防火牆設定。`) })
    const poller = setInterval(() => { if (active) api.get_capture_status().then(result => { if (active) setStatus(result) }).catch(() => { if (active) setError("手機連線已中斷，請確認電腦與手機在同一區域網路。") }) }, 550)
    return () => { active = false; clearInterval(poller); api.cancel_capture().catch(() => undefined) }
  }, [open, api])

  async function refresh() {
    if (!api) return
    try { const result = await api.refresh_capture(); setStatus(result); setQr(result.qr_data_url || ""); setError("") }
    catch (reason) { setError(String(reason)) }
  }
  async function retry() {
    if (!api) return
    try { const result = await api.reset_capture_photos(); setStatus(result); setEdited({}); setError("") }
    catch (reason) { setError(String(reason)) }
  }
  function confirm() {
    if (!status || !status.received || status.processed !== status.received) return
    const values = status.results.map(result => (edited[result.index] ?? result.selected_code).trim().toUpperCase())
    if (values.some(value => !CODE_RE.test(value))) { setError("每張照片都需要一組有效的 11 碼合約號碼；請先手動修正。") ; return }
    if (new Set(values).size !== values.length) { setError("多張照片出現重複合約號碼，請先確認。") ; return }
    onConfirm(values)
    onClose()
  }
  const ready = !!status && status.received > 0 && status.processed === status.received

  return <Dialog open={open} onOpenChange={value => { if (!value) onClose() }}><DialogContent className="capture-dialog">
    <DialogHeader><DialogTitle><Smartphone size={19} /> 手機掃碼拍照辨識</DialogTitle><DialogDescription>同一區域網路傳輸，本機 OCR 辨識。照片僅在記憶體中處理，確認或關閉後清除。</DialogDescription></DialogHeader>
    <div className="capture-layout"><div className="capture-connection">
      <div className="capture-status"><span className="dashboard-live-dot" />{!api ? "桌面程式限定預覽" : stateText[status?.state || ""] || "啟動接收服務中"}{["ocr", "validating", "uploading"].includes(status?.state || "") && <LoaderCircle className="spin" size={15} />}</div>
      {qr ? <img className="capture-qr" src={qr} alt="手機上傳照片 QR Code" /> : <div className="capture-qr-placeholder"><Camera size={35} /></div>}
      <p className="capture-url">{status?.url || (api ? "正在產生 QR Code…" : "請在 Windows 桌面程式中產生 QR Code。")}</p>
      <p>有效時間：{Math.floor((status?.expires_in || 0) / 60)}:{String((status?.expires_in || 0) % 60).padStart(2, "0")} · 已收到 {status?.received || 0}/{status?.max_photos || 10} 張</p>
      <Button type="button" variant="outline" onClick={refresh} disabled={!api}><RefreshCw size={15} />重新產生 QR Code</Button>
      <p className="capture-help"><WifiOff size={15} />手機無法連線時，請確認同一 Wi-Fi、電腦的區域網路位址，以及 Windows 防火牆是否允許此程式接收連線。</p>
    </div><div className="capture-results">
      {status?.results.length ? status.results.map(result => <div className="capture-result" key={result.index}>
        <div className="capture-result-heading"><strong>照片 {result.index} · {result.name}</strong><span>{result.message}</span></div>
        <div className="capture-images"><figure>{result.original_preview ? <img src={result.original_preview} alt={`照片 ${result.index} 原始預覽`} /> : <div>照片格式無法預覽</div>}<figcaption>原始照片</figcaption></figure><figure>{result.roi_preview ? <img src={result.roi_preview} alt={`照片 ${result.index} 辨識區域`} /> : <div>未定位到欄位</div>}<figcaption>ROI 辨識區域</figcaption></figure></div>
        <div className="capture-code-heading"><label htmlFor={`capture-code-${result.index}`}>合約號碼（請核對後確認）</label><button type="button" onClick={() => document.getElementById(`capture-code-${result.index}`)?.focus()}>手動修正</button></div><Input id={`capture-code-${result.index}`} value={edited[result.index] ?? result.selected_code} onChange={event => setEdited(current => ({ ...current, [result.index]: event.target.value }))} placeholder="C0012612001" autoComplete="off" />
        {result.candidates.length > 1 && <div className="capture-candidates">候選：{result.candidates.map(item => <button type="button" key={item.code} onClick={() => setEdited(current => ({ ...current, [result.index]: item.code }))}>{item.code}</button>)}</div>}
      </div>) : <div className="capture-empty">掃描 QR Code 後，可在手機拍照或一次選取多張相簿照片。</div>}
    </div></div>
    {(error || !api) && <p className="capture-error" role="alert">{error || "QR 掃碼功能須在 Windows 桌面程式中使用。"}</p>}
    <div className="capture-actions"><Button type="button" variant="outline" onClick={retry} disabled={!status || !status.received}><Camera size={15} />重新拍攝</Button><Button type="button" variant="outline" onClick={onClose}>取消</Button><Button type="button" onClick={confirm} disabled={!ready}>確認帶入</Button></div>
  </DialogContent></Dialog>
}
