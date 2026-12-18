import json
import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

from . import converter, get_config_path

CONFIG_FILE = get_config_path()


MODE_LABELS = {
    "extract": "原文抽取",
    "rewrite": "模型改写",
}
LABEL_TO_MODE = {v: k for k, v in MODE_LABELS.items()}


def _fmt_eta(sec: float) -> str:
    sec = max(0, int(sec))
    if sec < 60:
        return f"{sec}s"
    m, s = divmod(sec, 60)
    if m < 60:
        return f"{m}m{s:02d}s"
    h, m = divmod(m, 60)
    return f"{h}h{m:02d}m"


def load_config() -> dict:
    defaults = {
        "input_path": "",
        "output_path": "",
        "api_mode": converter.DEFAULT_API_MODE,
        "endpoint": converter.DEFAULT_ENDPOINT,
        "model": converter.DEFAULT_MODEL,
        "api_key": "",
        "extract_mode": converter.DEFAULT_EXTRACT_MODE,
        "qa_count": str(converter.DEFAULT_QA_COUNT),
        "batch_size": str(converter.DEFAULT_BATCH_SIZE),
        "workers": str(converter.DEFAULT_WORKERS),
        "limit": "0",
        "adaptive": True,
        "disable_thinking": True,
        "resume": True,
    }
    if CONFIG_FILE.exists():
        try:
            saved = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            defaults.update({k: v for k, v in saved.items() if k in defaults})
            if str(defaults.get("output_path", "")).lower().endswith(".jsonl"):
                defaults["output_path"] = str(Path(defaults["output_path"]).with_suffix(""))
        except Exception:
            pass
    return defaults


def save_config(cfg: dict) -> None:
    try:
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


class QAConverterApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("JSONL 转问答对")
        self.root.geometry("880x690")
        self.root.minsize(780, 600)

        self.cfg = load_config()
        self.msg_queue: queue.Queue = queue.Queue()
        self.stop_event: threading.Event | None = None
        self.worker_thread: threading.Thread | None = None

        self._build_ui()
        self.root.after(150, self._poll_queue)

    def _build_ui(self):
        pad = {"padx": 8, "pady": 4}
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill=tk.BOTH, expand=True)
        main.columnconfigure(1, weight=1)

        # 输入/输出文件
        ttk.Label(main, text="输入 JSONL 文件:").grid(row=0, column=0, sticky="w", **pad)
        self.var_input = tk.StringVar(value=self.cfg["input_path"])
        ttk.Entry(main, textvariable=self.var_input).grid(row=0, column=1, sticky="ew", **pad)
        ttk.Button(main, text="浏览...", command=self._browse_input).grid(row=0, column=2, **pad)

        ttk.Label(main, text="输出目录:").grid(row=1, column=0, sticky="w", **pad)
        self.var_output = tk.StringVar(value=self.cfg["output_path"])
        ttk.Entry(main, textvariable=self.var_output).grid(row=1, column=1, sticky="ew", **pad)
        ttk.Button(main, text="选择目录...", command=self._browse_output).grid(row=1, column=2, **pad)

        # 模型配置区
        cfg_frame = ttk.LabelFrame(main, text="模型配置", padding=8)
        cfg_frame.grid(row=2, column=0, columnspan=3, sticky="ew", pady=5)
        cfg_frame.columnconfigure(1, weight=1)
        cfg_frame.columnconfigure(3, weight=1)

        ttk.Label(cfg_frame, text="接口协议:").grid(row=0, column=0, sticky="w", padx=6, pady=3)
        self.var_api_mode = tk.StringVar(value=self.cfg["api_mode"])
        ttk.Combobox(cfg_frame, textvariable=self.var_api_mode, values=["anthropic", "openai"], state="readonly", width=14).grid(row=0, column=1, sticky="w", padx=6, pady=3)

        ttk.Label(cfg_frame, text="模型名称:").grid(row=0, column=2, sticky="w", padx=6, pady=3)
        self.var_model = tk.StringVar(value=self.cfg["model"])
        ttk.Entry(cfg_frame, textvariable=self.var_model).grid(row=0, column=3, sticky="ew", padx=6, pady=3)

        ttk.Label(cfg_frame, text="接口地址:").grid(row=1, column=0, sticky="w", padx=6, pady=3)
        self.var_endpoint = tk.StringVar(value=self.cfg["endpoint"])
        ttk.Entry(cfg_frame, textvariable=self.var_endpoint).grid(row=1, column=1, columnspan=3, sticky="ew", padx=6, pady=3)

        ttk.Label(cfg_frame, text="API Key:").grid(row=2, column=0, sticky="w", padx=6, pady=3)
        self.var_api_key = tk.StringVar(value=self.cfg["api_key"])
        ttk.Entry(cfg_frame, textvariable=self.var_api_key, show="*").grid(row=2, column=1, sticky="ew", padx=6, pady=3)
        ttk.Label(cfg_frame, text="本地免 Key 可留空", foreground="#666").grid(row=2, column=2, columnspan=2, sticky="w", padx=6)

        # 4万条省Token与数量设置区
        opt_frame = ttk.LabelFrame(main, text="生成设置", padding=8)
        opt_frame.grid(row=3, column=0, columnspan=3, sticky="ew", pady=5)

        row1 = ttk.Frame(opt_frame)
        row1.pack(fill=tk.X, pady=2)
        ttk.Label(row1, text="生成模式:").pack(side=tk.LEFT, padx=(0, 4))
        cur_mode_label = MODE_LABELS.get(self.cfg["extract_mode"], MODE_LABELS["extract"])
        self.var_mode_label = tk.StringVar(value=cur_mode_label)
        ttk.Combobox(row1, textvariable=self.var_mode_label, values=list(MODE_LABELS.values()), state="readonly", width=30).pack(side=tk.LEFT, padx=(0, 14))

        ttk.Label(row1, text="每条问答数:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_qa_count = tk.StringVar(value=str(self.cfg["qa_count"]))
        ttk.Entry(row1, textvariable=self.var_qa_count, width=5).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(row1, text="打包条数:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_batch_size = tk.StringVar(value=str(self.cfg["batch_size"]))
        ttk.Entry(row1, textvariable=self.var_batch_size, width=5).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(row1, text="并发数:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_workers = tk.StringVar(value=str(self.cfg["workers"]))
        ttk.Entry(row1, textvariable=self.var_workers, width=5).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(row1, text="前 N 个 content (0=全部):").pack(side=tk.LEFT, padx=(0, 4))
        self.var_limit = tk.StringVar(value=str(self.cfg["limit"]))
        ttk.Entry(row1, textvariable=self.var_limit, width=7).pack(side=tk.LEFT)

        row2 = ttk.Frame(opt_frame)
        row2.pack(fill=tk.X, pady=(4, 0))
        self.var_adaptive = tk.BooleanVar(value=bool(self.cfg["adaptive"]))
        ttk.Checkbutton(row2, text="短文本自适应", variable=self.var_adaptive).pack(side=tk.LEFT, padx=(0, 16))

        self.var_disable_thinking = tk.BooleanVar(value=bool(self.cfg["disable_thinking"]))
        ttk.Checkbutton(row2, text="关闭思考链", variable=self.var_disable_thinking).pack(side=tk.LEFT, padx=(0, 16))

        self.var_resume = tk.BooleanVar(value=bool(self.cfg["resume"]))
        ttk.Checkbutton(row2, text="断点续传", variable=self.var_resume).pack(side=tk.LEFT)

        # 操作按钮
        btn_frame = ttk.Frame(main)
        btn_frame.grid(row=4, column=0, columnspan=3, sticky="ew", pady=6)

        self.btn_start = ttk.Button(btn_frame, text="▶ 开始转换", command=self._start)
        self.btn_start.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_stop = ttk.Button(btn_frame, text="■ 停止", command=self._stop, state=tk.DISABLED)
        self.btn_stop.pack(side=tk.LEFT, padx=(0, 16))

        ttk.Button(btn_frame, text="打开输出文件", command=self._open_output_file).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(btn_frame, text="打开输出目录", command=self._open_output_dir).pack(side=tk.LEFT)

        # 进度条与状态
        self.var_status = tk.StringVar(value="就绪")
        ttk.Label(main, textvariable=self.var_status).grid(row=5, column=0, columnspan=3, sticky="w", pady=(2, 2))

        self.progress = ttk.Progressbar(main, mode="determinate", maximum=100)
        self.progress.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(0, 6))

        # 日志预览框
        self.log_box = scrolledtext.ScrolledText(main, height=15, font=("Consolas", 9))
        self.log_box.grid(row=7, column=0, columnspan=3, sticky="nsew")
        main.rowconfigure(7, weight=1)

    def _browse_input(self):
        path = filedialog.askopenfilename(
            title="选择输入 JSONL/TXT 文件",
            filetypes=[("JSONL / 文本文件", "*.jsonl *.txt"), ("所有文件", "*.*")],
        )
        if path:
            self.var_input.set(path)
            p = Path(path)
            self.var_output.set(str(p.with_name(f"{p.stem}_qa")))

    def _browse_output(self):
        path = filedialog.askdirectory(title="选择输出目录")
        if path:
            self.var_output.set(path)

    def _open_output_file(self):
        out_dir = Path(self.var_output.get().strip())
        if out_dir.suffix.lower() == ".jsonl":
            out_dir = out_dir.with_suffix("")
        qa_file = out_dir / "qa.jsonl"
        if qa_file.exists():
            os.startfile(str(qa_file))
        else:
            messagebox.showinfo("提示", f"问答文件尚未生成：\n{qa_file}")

    def _open_output_dir(self):
        out_dir = Path(self.var_output.get().strip())
        if out_dir.suffix.lower() == ".jsonl":
            out_dir = out_dir.with_suffix("")
        target = out_dir if out_dir.exists() else (out_dir.parent if out_dir.parent.exists() else Path.home())
        os.startfile(str(target))

    def _append_log(self, text: str):
        self.log_box.insert(tk.END, text + "\n")
        self.log_box.see(tk.END)

    def _start(self):
        in_path = self.var_input.get().strip()
        out_path = self.var_output.get().strip()
        if not in_path or not Path(in_path).exists():
            messagebox.showerror("错误", "请选择有效的输入 JSONL/TXT 文件！")
            return
        if not out_path:
            p = Path(in_path)
            out_path = str(p.with_name(f"{p.stem}_qa"))
            self.var_output.set(out_path)
        elif Path(out_path).suffix.lower() == ".jsonl":
            out_path = str(Path(out_path).with_suffix(""))
            self.var_output.set(out_path)

        try:
            qa_count = max(1, int(self.var_qa_count.get().strip() or "3"))
            batch_size = max(1, int(self.var_batch_size.get().strip() or "4"))
            workers = max(1, int(self.var_workers.get().strip() or "6"))
            limit = max(0, int(self.var_limit.get().strip() or "0"))
        except ValueError:
            messagebox.showerror("错误", "问答数、打包条数、并发数、前 N 个 content 必须为整数！")
            return

        extract_mode = LABEL_TO_MODE.get(self.var_mode_label.get(), "extract")
        cfg = {
            "input_path": in_path,
            "output_path": out_path,
            "api_mode": self.var_api_mode.get().strip(),
            "endpoint": self.var_endpoint.get().strip(),
            "model": self.var_model.get().strip(),
            "api_key": self.var_api_key.get().strip(),
            "extract_mode": extract_mode,
            "qa_count": str(qa_count),
            "batch_size": str(batch_size),
            "workers": str(workers),
            "limit": str(limit),
            "adaptive": bool(self.var_adaptive.get()),
            "disable_thinking": bool(self.var_disable_thinking.get()),
            "resume": bool(self.var_resume.get()),
        }
        save_config(cfg)

        self.btn_start.config(state=tk.DISABLED)
        self.btn_stop.config(state=tk.NORMAL)
        self.progress["value"] = 0
        self.stop_event = threading.Event()
        self._append_log(f"=== 开始处理：{in_path} ===")

        def run_bg():
            try:
                def on_progress(stats, msg):
                    self.msg_queue.put(("progress", stats, msg))

                res = converter.run_conversion(
                    input_path=in_path,
                    output_path=out_path,
                    endpoint=cfg["endpoint"],
                    api_mode=cfg["api_mode"],
                    model=cfg["model"],
                    api_key=cfg["api_key"],
                    extract_mode=extract_mode,
                    qa_count=qa_count,
                    adaptive=cfg["adaptive"],
                    batch_size=batch_size,
                    workers=workers,
                    limit=limit,
                    resume=cfg["resume"],
                    disable_thinking=cfg["disable_thinking"],
                    stop_event=self.stop_event,
                    progress_callback=on_progress,
                )
                self.msg_queue.put(("done", res, ""))
            except Exception as e:
                self.msg_queue.put(("error", None, str(e)))

        self.worker_thread = threading.Thread(target=run_bg, daemon=True)
        self.worker_thread.start()

    def _stop(self):
        if self.stop_event:
            self.stop_event.set()
            self.var_status.set("正在停止，等待当前批次完成（进度已实时保存）...")
            self.btn_stop.config(state=tk.DISABLED)

    def _poll_queue(self):
        try:
            while True:
                kind, payload, msg = self.msg_queue.get_nowait()
                if kind == "progress":
                    total = max(1, payload.get("total", 1))
                    done = payload.get("processed", 0)
                    qa_cnt = payload.get("generated_qa", 0)
                    reqs = payload.get("requests", 0)
                    in_tok = payload.get("input_tokens", 0)
                    out_tok = payload.get("output_tokens", 0)
                    eta = _fmt_eta(payload.get("eta_sec", 0))
                    pct = min(100.0, (done / total) * 100.0)
                    self.progress["value"] = pct
                    self.var_status.set(
                        f"进度: {done}/{payload.get('total', 0)} 条 ({pct:.1f}%) | 问答: {qa_cnt} 条 | "
                        f"请求: {reqs} 次 | Token: 入 {in_tok} / 出 {out_tok} | 预计剩余: {eta}"
                    )
                    if msg:
                        self._append_log(msg)
                elif kind == "done":
                    self.btn_start.config(state=tk.NORMAL)
                    self.btn_stop.config(state=tk.DISABLED)
                    in_tok = payload.get("input_tokens", 0)
                    out_tok = payload.get("output_tokens", 0)
                    if payload.get("stopped"):
                        self.var_status.set(
                            f"已暂停：{payload['processed']}/{payload['total']} 条 | 问答: {payload['generated_qa']} 条 | "
                            f"Token: 入 {in_tok} / 出 {out_tok}（可随时续传）"
                        )
                        self._append_log("=== 任务已暂停，进度已保存 ===")
                    else:
                        self.progress["value"] = 100
                        self.var_status.set(
                            f"完成！{payload['processed']}/{payload['total']} 条 | 生成 {payload['generated_qa']} 条问答 | "
                            f"请求 {payload['requests']} 次 | Token: 入 {in_tok} / 出 {out_tok} | 耗时 {payload['elapsed_sec']:.1f}s"
                        )
                        self._append_log(f"=== 全部完成！共生成 {payload['generated_qa']} 条问答 ===")
                elif kind == "error":
                    self.btn_start.config(state=tk.NORMAL)
                    self.btn_stop.config(state=tk.DISABLED)
                    self.var_status.set(f"出错：{msg}")
                    self._append_log(f"[错误] {msg}")
                    messagebox.showerror("运行出错", msg)
        except queue.Empty:
            pass
        self.root.after(150, self._poll_queue)


def main():
    root = tk.Tk()
    QAConverterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()