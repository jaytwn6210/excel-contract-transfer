import { Download, LoaderCircle, ShieldCheck } from "lucide-react"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"

export type UpdateStatus = {
  state: string
  version?: string
  percent?: number
  message?: string
  target_version?: string
  downloaded_bytes?: number
  total_bytes?: number
  speed_bytes_per_second?: number
  eta_seconds?: number
}

const sizeText = (bytes?: number) => bytes == null ? "—" : `${(bytes / 1_048_576).toFixed(1)} MiB`
const speedText = (bytes?: number) => bytes && bytes > 0 ? `${(bytes / 1_048_576).toFixed(1)} MiB/秒` : "—"
const etaText = (seconds?: number) => seconds && seconds > 0 ? `${seconds} 秒` : "—"

export function UpdateDialog({ status, currentVersion }: {
  status: UpdateStatus
  currentVersion: string
}) {
  const { state, target_version: targetVersion } = status
  const open = (state === "checking" && !!status.version) || ["available", "downloading", "installing", "restarting"].includes(state)
  const percent = Math.max(0, Math.min(100, status.percent ?? 0))

  return <Dialog open={open} onOpenChange={() => undefined}>
    <DialogContent className="update-dialog sm:max-w-[550px]" showCloseButton={false}>
      <DialogHeader className="update-heading">
        <div className="update-heading-top"><span className="update-label"><ShieldCheck size={15} /> 安全更新 · 案件資料批次轉填</span><span className="update-version">{state === "checking" ? "檢查中" : `v${targetVersion || "—"}`}</span></div>
        <div className="update-icon">{state === "checking" ? <LoaderCircle className="spin" size={22} /> : <Download size={22} />}</div>
        <DialogTitle>{state === "checking" ? "正在檢查新版本" : state === "available" ? `發現新版本 ${targetVersion}` : state === "downloading" ? "正在下載更新" : state === "installing" ? "正在安裝更新" : "正在重新啟動"}</DialogTitle>
        <DialogDescription>目前版本 v{currentVersion}{state === "checking" ? "" : ` · 目標版本 v${targetVersion || "—"}`}</DialogDescription>
      </DialogHeader>

      {state === "checking" && <p className="update-intro">正在確認是否有可用更新，請稍候。</p>}
      {state === "available" && <p className="update-intro">即將自動下載並安裝新版，完成後程式會重新啟動。</p>}
      {state === "downloading" && <>
        <p className="update-intro">正在取得更新套件，請保持網路連線。</p>
        <div className="update-progress-heading"><span>正在接收更新檔案</span><strong>{percent}%</strong></div>
        <progress className="update-progress" max={100} value={percent} aria-label="更新下載進度" />
        <div className="update-metrics">
          <div><span>已下載／總容量</span><strong>{sizeText(status.downloaded_bytes)} / {sizeText(status.total_bytes)}</strong></div>
          <div><span>下載速度</span><strong>{speedText(status.speed_bytes_per_second)}</strong></div>
          <div><span>預估剩餘</span><strong>{etaText(status.eta_seconds)}</strong></div>
        </div>
      </>}
      {state === "installing" && <p className="update-intro">下載已完成，正在驗證並安裝新版。</p>}
      {state === "restarting" && <p className="update-intro">更新已準備完成，程式正在重新啟動。</p>}
    </DialogContent>
  </Dialog>
}
