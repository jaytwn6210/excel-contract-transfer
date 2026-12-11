"""Windows desktop interface for guarded Excel contract transfers."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

from excel_transfer import Plan, TransferError, query, write


VERSION = "1.0.2"
RELEASES_URL = "https://github.com/jaytwn6210/excel-contract-transfer/releases"
AUTO_ADVANCE_MS = 1000
PALETTES = {
    "light": {"bg": "#edf3f7", "card": "#ffffff", "ink": "#183650", "muted": "#657e91", "line": "#d8e3eb", "accent": "#287caf", "glow": "#b5def4", "input": "#ffffff"},
    "dark": {"bg": "#101923", "card": "#1a2936", "ink": "#ebf3f9", "muted": "#acc1cf", "line": "#354b5b", "accent": "#6dbbec", "glow": "#355c75", "input": "#213442"},
}


def blend(start: str, end: str, t: float) -> str:
    parts = []
    for offset in (1, 3, 5):
        a = int(start[offset : offset + 2], 16)
        b = int(end[offset : offset + 2], 16)
        parts.append(round(a + (b - a) * t))
    return "#" + "".join(f"{part:02x}" for part in parts)


class GlowBox(tk.Frame):
    """Fixed size border and soft outer color, animated over 200 ms."""

    def __init__(self, parent: tk.Misc, palette: dict[str, str], **kwargs):
        super().__init__(parent, bg=palette["card"], highlightthickness=3, highlightbackground=palette["bg"], **kwargs)
        self.palette = palette
        self.inner = tk.Frame(self, bg=palette["card"], highlightthickness=1, highlightbackground=palette["line"])
        self.inner.pack(fill="both", expand=True)
        self._level = 0.0
        self._job: str | None = None
        self.bind("<Enter>", lambda _event: self._animate(1.0))
        self.bind("<Leave>", lambda _event: self._animate(0.0))
        self.inner.bind("<Enter>", lambda _event: self._animate(1.0))
        self.inner.bind("<Leave>", lambda _event: self._animate(0.0))

    def set_palette(self, palette: dict[str, str]) -> None:
        self.palette = palette
        self.configure(bg=palette["card"])
        self.inner.configure(bg=palette["card"])
        self._paint()

    def _paint(self) -> None:
        p = self.palette
        self.configure(highlightbackground=blend(p["bg"], p["glow"], self._level))
        self.inner.configure(highlightbackground=blend(p["line"], p["accent"], self._level))

    def _animate(self, target: float) -> None:
        if self._job:
            self.after_cancel(self._job)
        start = self._level

        def step(index: int) -> None:
            self._level = start + (target - start) * index / 5
            self._paint()
            self._job = self.after(40, step, index + 1) if index < 5 else None

        step(1)


class AutoAdvance:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.pending: dict[tk.Widget, str] = {}

    def attach(self, widget: tk.Entry, valid, next_widget: tk.Widget) -> None:
        def cancel(_event=None):
            job = self.pending.pop(widget, None)
            if job:
                self.root.after_cancel(job)

        def changed(*_args):
            cancel()
            if widget.focus_get() is widget and valid() and not getattr(widget, "ime_composing", False):
                self.pending[widget] = self.root.after(AUTO_ADVANCE_MS, advance)

        def advance():
            self.pending.pop(widget, None)
            if widget.focus_get() is widget and valid():
                next_widget.focus_set()

        widget.bind("<FocusOut>", cancel, add="+")
        widget.bind("<Return>", lambda _event: (cancel(), advance(), "break")[-1])
        widget.bind("<Tab>", lambda _event: (cancel(), next_widget.focus_set(), "break")[-1])
        widget.bind("<Shift-Tab>", cancel)
        widget.bind("<KeyPress>", lambda event: setattr(widget, "ime_composing", event.keysym in {"Multi_key", "Henkan", "Muhenkan"}), add="+")
        widget.bind("<KeyRelease>", lambda _event: setattr(widget, "ime_composing", False), add="+")
        widget._auto_changed = changed  # keep callback alive


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"案件資料批次轉填 v{VERSION}")
        self.geometry("1160x820")
        self.minsize(880, 620)
        self.theme = "light"
        self.palette = PALETTES[self.theme]
        self.glow_boxes: list[GlowBox] = []
        self.labels: list[tuple[tk.Label, str]] = []
        self.buttons: list[tk.Button] = []
        self.path_entries: list[tk.Entry] = []
        self.source_var = tk.StringVar()
        self.target_var = tk.StringVar()
        self.password_var = tk.StringVar()
        self.status_var = tk.StringVar(value="請選取來源與目標 Excel，輸入密碼和案件編號。")
        self.plan: Plan | None = None
        self.plan_input: tuple[str, str, str, str] | None = None
        self.messages: queue.Queue = queue.Queue()
        self.busy = False
        self._build()
        self._set_theme()
        self.after(100, self._poll)
        self.protocol("WM_DELETE_WINDOW", self._close)

    def _label(self, parent, text, role="ink", **kwargs):
        font = kwargs.pop("font", ("Microsoft JhengHei UI", 10))
        label = tk.Label(parent, text=text, bg=self.palette["card"], fg=self.palette[role], font=font, **kwargs)
        self.labels.append((label, role))
        return label

    def _card(self, parent):
        box = GlowBox(parent, self.palette)
        self.glow_boxes.append(box)
        return box

    def _button(self, parent, text, command, primary=False):
        button = tk.Button(parent, text=text, command=command, font=("Microsoft JhengHei UI", 10, "bold"), relief="flat", bd=0, padx=15, pady=8, cursor="hand2", highlightthickness=2)
        button._primary = primary
        button._glow_level = 0.0
        button._glow_job = None
        button.bind("<Enter>", lambda _event: self._button_glow(button, 1.0))
        button.bind("<Leave>", lambda _event: self._button_glow(button, 0.0))
        self.buttons.append(button)
        return button

    def _button_glow(self, button, target):
        if button._glow_job:
            button.after_cancel(button._glow_job)
        start = button._glow_level

        def step(index):
            button._glow_level = start + (target - start) * index / 5
            button.configure(highlightbackground=blend(self.palette["card"], self.palette["accent"], button._glow_level))
            button._glow_job = button.after(40, step, index + 1) if index < 5 else None

        step(1)

    def _build(self):
        self.configure(bg=self.palette["bg"])
        header = tk.Frame(self, bg="#17324d", padx=23, pady=16)
        header.pack(fill="x")
        tk.Label(header, text="案件資料批次轉填", bg="#17324d", fg="white", font=("Microsoft JhengHei UI", 17, "bold")).pack(side="left")
        self.theme_button = self._button(header, "深色模式", self._toggle_theme)
        self.theme_button.pack(side="right", padx=(8, 0))
        self.update_button = self._button(header, "查看更新", lambda: webbrowser.open(RELEASES_URL))
        self.update_button.pack(side="right")

        outer = tk.Frame(self, bg=self.palette["bg"])
        outer.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(outer, bg=self.palette["bg"], highlightthickness=0)
        scrollbar = tk.Scrollbar(outer, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.content = tk.Frame(self.canvas, bg=self.palette["bg"], padx=17, pady=17)
        self.canvas_window = self.canvas.create_window((0, 0), window=self.content, anchor="nw")
        self.content.bind("<Configure>", lambda _event: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda event: self.canvas.itemconfigure(self.canvas_window, width=event.width))

        settings = self._card(self.content)
        settings.pack(fill="x", pady=(0, 12))
        body = tk.Frame(settings.inner, bg=self.palette["card"], padx=17, pady=15)
        body.pack(fill="x")
        self._label(body, "目前使用設定", font=("Microsoft JhengHei UI", 12, "bold")).pack(anchor="w", pady=(0, 10))
        self._path_row(body, "來源 Excel", self.source_var, self._choose_source)
        self._path_row(body, "目標 Excel", self.target_var, self._choose_target)
        pwd_row = tk.Frame(body, bg=self.palette["card"])
        pwd_row.pack(fill="x", pady=(7, 0))
        self._label(pwd_row, "來源開啟密碼", width=14, anchor="w").pack(side="left")
        self.password_entry = tk.Entry(pwd_row, textvariable=self.password_var, show="●", width=24, font=("Microsoft JhengHei UI", 10))
        self.password_entry.pack(side="left")
        self._label(pwd_row, "只在本次開啟期間保留", "muted").pack(side="left", padx=12)

        input_card = self._card(self.content)
        input_card.pack(fill="x", pady=(0, 12))
        body = tk.Frame(input_card.inner, bg=self.palette["card"], padx=17, pady=15)
        body.pack(fill="x")
        self._label(body, "1　輸入多個 Contract No", font=("Microsoft JhengHei UI", 12, "bold")).pack(anchor="w")
        self._label(body, "每行一筆；按 Enter 增加一列。也可貼上整欄，支援逗號、分號或空格分隔。", "muted").pack(anchor="w", pady=(4, 9))
        self.codes = tk.Text(body, height=1, wrap="none", font=("Consolas", 12), padx=10, pady=9, undo=True)
        self.codes.pack(fill="x")
        self.codes.bind("<KeyRelease>", lambda _event: self.after_idle(self._codes_changed))
        self.codes.bind("<<Paste>>", lambda _event: self.after_idle(self._codes_changed))
        self.codes.bind("<Tab>", lambda _event: (self.search_button.focus_set(), "break")[-1])
        self.codes.bind("<Shift-Tab>", lambda _event: (self.password_entry.focus_set(), "break")[-1])
        actions = tk.Frame(body, bg=self.palette["card"])
        actions.pack(fill="x", pady=(11, 0))
        self._label(actions, "查詢只讀取來源；不會自動寫入。", "muted").pack(side="left")
        self.search_button = self._button(actions, "查詢全部", self._query, True)
        self.search_button.pack(side="right")

        result_card = self._card(self.content)
        result_card.pack(fill="both", expand=True, pady=(0, 12))
        body = tk.Frame(result_card.inner, bg=self.palette["card"], padx=17, pady=15)
        body.pack(fill="both", expand=True)
        self._label(body, "3　逐筆核對結果", font=("Microsoft JhengHei UI", 12, "bold")).pack(anchor="w", pady=(0, 8))
        table_wrap = tk.Frame(body, bg=self.palette["card"])
        table_wrap.pack(fill="both", expand=True)
        cols = ("code", "month", "rows", "status", "position")
        self.table = ttk.Treeview(table_wrap, columns=cols, show="headings", height=9, selectmode="browse")
        for key, title, width in (("code", "Contract No", 155), ("month", "來源月份", 110), ("rows", "來源筆數", 80), ("status", "目標狀態", 310), ("position", "預計位置", 160)):
            self.table.heading(key, text=title)
            self.table.column(key, width=width, anchor="w")
        table_scroll = ttk.Scrollbar(table_wrap, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=table_scroll.set)
        table_scroll.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)
        self.table.bind("<Double-1>", lambda _event: self._show_row_detail())
        self._label(body, "雙擊案件可查看五欄內容。若已有相同資料將略過；內容不同時停止整批寫入。", "muted").pack(anchor="w", pady=(9, 0))

        confirm = self._card(self.content)
        confirm.pack(fill="x", before=result_card, pady=(0, 12))
        body = tk.Frame(confirm.inner, bg=self.palette["card"], padx=17, pady=15)
        body.pack(fill="x")
        self._label(body, "2　預覽與確認", font=("Microsoft JhengHei UI", 12, "bold")).pack(anchor="w")
        self.summary_label = self._label(body, "尚未查詢案件", "muted")
        self.summary_label.pack(side="left", pady=(7, 0))
        self.write_button = self._button(body, "確認批次寫入", self._write, True)
        self.write_button.pack(side="right")
        self.preview_button = self._button(body, "預覽五欄資料", self._preview)
        self.preview_button.pack(side="right", padx=9)
        self.write_button.configure(state="disabled")
        self.preview_button.configure(state="disabled")
        footer = tk.Label(self, textvariable=self.status_var, anchor="w", padx=16, pady=8, bg=self.palette["bg"], fg=self.palette["muted"], font=("Microsoft JhengHei UI", 9))
        footer.pack(fill="x")
        self.footer = footer

        auto = AutoAdvance(self)
        auto.attach(self.password_entry, lambda: bool(self.password_var.get()), self.codes)
        self.password_var.trace_add("write", lambda *_: (self._invalidate(), self.password_entry._auto_changed()))
        self.source_var.trace_add("write", lambda *_: self._invalidate())
        self.target_var.trace_add("write", lambda *_: self._invalidate())

    def _path_row(self, parent, label, variable, callback):
        row = tk.Frame(parent, bg=self.palette["card"])
        row.pack(fill="x", pady=3)
        self._label(row, label, width=14, anchor="w").pack(side="left")
        entry = tk.Entry(row, textvariable=variable, state="readonly", font=("Microsoft JhengHei UI", 10))
        self.path_entries.append(entry)
        entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self._button(row, "瀏覽…", callback).pack(side="right")

    def _choose_source(self):
        path = filedialog.askopenfilename(title="選擇半年度來源 Excel", filetypes=[("Excel 檔案", "*.xlsx *.xlsm *.xls"), ("所有檔案", "*.*")])
        if path:
            self.source_var.set(path)

    def _choose_target(self):
        path = filedialog.askopenfilename(title="選擇 Lab Project List", filetypes=[("Excel 檔案", "*.xlsx *.xlsm"), ("所有檔案", "*.*")])
        if path:
            self.target_var.set(path)

    def _codes_changed(self):
        text = self.codes.get("1.0", "end-1c")
        self.codes.configure(height=text.count("\n") + 1)
        self._invalidate()

    def _invalidate(self):
        self.write_button.configure(state="disabled")
        if self.plan is not None:
            self.status_var.set("輸入已變更；請重新查詢後再寫入。")

    def _snapshot(self):
        return (self.source_var.get(), self.target_var.get(), self.password_var.get(), self.codes.get("1.0", "end-1c"))

    def _start(self, operation, *args):
        if self.busy:
            return
        self.busy = True
        self.search_button.configure(state="disabled")
        self.write_button.configure(state="disabled")
        self.status_var.set("正在處理 Excel，請稍候…")

        def worker():
            try:
                result = operation(*args)
                self.messages.put((operation.__name__, result, None, args))
            except Exception as exc:
                self.messages.put((operation.__name__, None, exc, args))

        threading.Thread(target=worker, daemon=True).start()

    def _query(self):
        self._start(query, *self._snapshot())

    def _write(self):
        if not self.plan or not self.plan.can_write or self.plan_input != self._snapshot():
            messagebox.showwarning("請重新查詢", "輸入或檔案狀態可能已改變，請重新查詢。")
            return
        additions = [item for item in self.plan.items if item.status == "new"]
        description = "\n".join(f"{item.code} → 第 {item.target_row} 列（{len(item.rows)} 列）" for item in additions)
        if not messagebox.askyesno("確認批次寫入", f"將寫入目標 Excel：\n\n{description}\n\n請確認目標檔沒有其他人正在編輯。是否繼續？"):
            return
        self._start(write, *self.plan_input, self.plan)

    def _poll(self):
        try:
            while True:
                operation, plan, error, args = self.messages.get_nowait()
                self.busy = False
                self.search_button.configure(state="normal")
                if error:
                    messagebox.showerror("Excel 作業失敗", str(error))
                    self.status_var.set(str(error))
                    continue
                if operation == "query":
                    self.plan = plan
                    self.plan_input = args
                    self._render_plan(plan)
                    self.status_var.set("查詢完成。請核對每筆資料與目標位置。")
                else:
                    self.plan = None
                    self.plan_input = None
                    self.write_button.configure(state="disabled")
                    self.status_var.set("整批寫入完成。請重新查詢以確認目標內容。")
                    messagebox.showinfo("寫入完成", "已將所有待新增案件寫入目標 Excel。")
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _render_plan(self, plan: Plan):
        self.table.delete(*self.table.get_children())
        for index, item in enumerate(plan.items):
            status = {"new": "待新增", "same": "已存在，略過", "error": "需人工處理"}[item.status]
            self.table.insert("", "end", iid=str(index), values=(item.code, item.month, len(item.rows) or "—", f"{status}｜{item.detail}", item.target_row or "—"))
        pending = [item for item in plan.items if item.status == "new"]
        skipped = sum(item.status == "same" for item in plan.items)
        errors = sum(item.status == "error" for item in plan.items)
        self.summary_label.configure(text=f"共 {len(plan.items)} 件・待新增 {len(pending)} 件／{sum(len(x.rows) for x in pending)} 列・略過 {skipped} 件・錯誤 {errors} 件")
        self.preview_button.configure(state="normal" if plan.items else "disabled")
        self.write_button.configure(state="normal" if plan.can_write and self.plan_input == self._snapshot() else "disabled")

    def _show_row_detail(self):
        if not self.plan or not self.table.selection():
            return
        item = self.plan.items[int(self.table.selection()[0])]
        lines = [f"{item.code}　{item.detail}"]
        for index, row in enumerate(item.rows, 1):
            lines.append(f"\n第 {index} 列\nClient：{row.client}\nProduct：{row.product}\nModel：{row.model}\nService item：{row.service_item}")
        messagebox.showinfo("五欄資料預覽", "\n".join(lines))

    def _preview(self):
        if not self.plan:
            return
        lines = [f"{item.code}｜{item.detail}｜{len(item.rows)} 列" for item in self.plan.items]
        messagebox.showinfo("目標位置預覽", "\n".join(lines))

    def _toggle_theme(self):
        self.theme = "dark" if self.theme == "light" else "light"
        self.palette = PALETTES[self.theme]
        self._set_theme()
        self.theme_button.configure(text="淺色模式" if self.theme == "dark" else "深色模式")

    def _set_theme(self):
        p = self.palette
        self.configure(bg=p["bg"])
        for widget in (self.canvas, self.content, self.footer):
            widget.configure(bg=p["bg"])
        self.footer.configure(fg=p["muted"])
        for box in self.glow_boxes:
            box.set_palette(p)
        for widget in self.content.winfo_children():
            if isinstance(widget, GlowBox):
                for child in widget.inner.winfo_children():
                    if isinstance(child, tk.Frame):
                        self._theme_frame(child, p)
        for label, role in self.labels:
            label.configure(bg=p["card"], fg=p[role])
        for button in self.buttons:
            primary = button._primary
            button.configure(bg=p["accent"] if primary else p["input"], fg="white" if primary else p["ink"], activebackground=p["glow"], activeforeground=p["ink"], highlightbackground=blend(p["card"], p["accent"], button._glow_level))
        self.password_entry.configure(bg=p["input"], fg=p["ink"], insertbackground=p["ink"])
        for entry in self.path_entries:
            entry.configure(readonlybackground=p["input"], fg=p["ink"], disabledforeground=p["ink"])
        self.codes.configure(bg=p["input"], fg=p["ink"], insertbackground=p["ink"])
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Treeview", background=p["card"], foreground=p["ink"], fieldbackground=p["card"], bordercolor=p["line"], rowheight=29)
        style.configure("Treeview.Heading", background=p["input"], foreground=p["ink"], font=("Microsoft JhengHei UI", 10, "bold"))

    def _theme_frame(self, frame, p):
        frame.configure(bg=p["card"])
        for child in frame.winfo_children():
            if isinstance(child, tk.Frame):
                self._theme_frame(child, p)

    def _close(self):
        if self.busy:
            messagebox.showwarning("Excel 作業進行中", "請等待目前的 Excel 作業完成後再關閉程式。")
            return
        self.password_var.set("")
        self.plan = None
        self.destroy()


def main():
    # Velopack launch hooks must run before the UI starts.
    try:
        import velopack

        velopack.App().run()
    except ImportError:
        pass
    App().mainloop()


if __name__ == "__main__":
    main()
