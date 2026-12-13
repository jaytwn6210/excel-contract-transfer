import { useEffect } from "react"
import { Check, FileSpreadsheet, LoaderCircle, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"

export type TransferProgress = {
  phase: "querying" | "writing" | "verifying" | "opening" | "complete" | "skipped" | "error" | "partial"
  completed: number
  message: string
  pending?: number
  skipped?: number
}

const steps = ["查詢案件", "寫入目標", "核對資料", "開啟目標檔"]
const terminal = new Set<TransferProgress["phase"]>(["complete", "skipped", "error", "partial"])

export function TransferProgressDialog({ progress, onClose }: { progress: TransferProgress | null; onClose: () => void }) {
  const phase = progress?.phase
  useEffect(() => {
    if (!phase || !terminal.has(phase)) return
    const timer = window.setTimeout(onClose, 2500)
    return () => window.clearTimeout(timer)
  }, [phase, onClose])
  if (!progress) return null
  const finished = terminal.has(progress.phase)
  const percent = Math.round(progress.completed / steps.length * 100)
  const title = progress.phase === "complete" ? "處理完成" : progress.phase === "skipped" ? "無需寫入" : progress.phase === "error" ? "處理未完成" : progress.phase === "partial" ? "已寫入，開檔未完成" : "正在處理案件資料"

  return <Dialog open onOpenChange={open => { if (!open && finished) onClose() }}>
    <DialogContent className="transfer-progress-dialog sm:max-w-[570px]" showCloseButton={false}>
      <DialogHeader className="transfer-progress-heading">
        <div className="transfer-progress-top"><span className="transfer-progress-label"><FileSpreadsheet size={15} /> 案件資料批次轉填</span><span className="transfer-progress-kind">EXCEL WORKFLOW</span></div>
        <div className="transfer-progress-icon">{finished ? progress.phase === "error" ? <X size={25} /> : <Check size={25} /> : <LoaderCircle className="spin" size={25} />}</div>
        <DialogTitle>{title}</DialogTitle>
        <DialogDescription>{progress.message}</DialogDescription>
      </DialogHeader>
      <div className="transfer-progress-row"><span>已完成階段</span><strong>{percent}%</strong></div>
      <progress className="transfer-progress-bar" max={steps.length} value={progress.completed} aria-label="案件處理進度" />
      <div className="transfer-progress-metrics">
        <div><span>處理階段</span><strong>{progress.completed} / {steps.length}</strong></div>
        <div><span>待新增案件</span><strong>{progress.pending ?? "—"}</strong></div>
        <div><span>已略過案件</span><strong>{progress.skipped ?? "—"}</strong></div>
      </div>
      <ol className="transfer-progress-steps">{steps.map((step, index) => <li key={step} data-state={index < progress.completed ? "done" : !finished && index === progress.completed ? "current" : "waiting"}><span className="transfer-step-dot">{index < progress.completed ? <Check size={11} /> : null}</span>{step}</li>)}</ol>
      <div className="transfer-progress-footer"><span>{finished ? "結果也會保留在主畫面供核對。" : "請保持程式開啟，處理期間不要編輯目標檔。"}</span>{finished && <Button type="button" onClick={onClose}>關閉</Button>}</div>
    </DialogContent>
  </Dialog>
}
